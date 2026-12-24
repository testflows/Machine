# Copyright 2026 Katteli Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Terrain remembered from saved visits. Only live screens authorize movement."""

from collections import deque
import msgspec

from . import screen as screens, tasks, tactics

TERRAIN = frozenset(".#<>|-+^{}~_")
DRY = frozenset(".#<>")


def key(steps, status):
    """Siblings can share a layout only after its first arrival was committed."""
    if status:
        for step in steps:
            s = step.status
            if s and (s.area, s.dlvl) == (status.area, status.dlvl):
                return f"{s.area or 'D'}/{s.dlvl}/{step.id}" if step.id else None


def climbed(before, step):
    """Confirm a normal ascent, excluding forced displacement and falls."""
    after = step.status
    return (
        step.command == "up"
        and before
        and after
        and not before.area
        and not after.area
        and before.dlvl == after.dlvl + 1
        and any("up the stairs" in m for m in step.messages)
    )


def observations(screen, step, previous=None):
    """Keep terrain, excluding overlays and transient occupants."""
    s = screen.status
    if (
        not s
        or screen.mode != screens.MAP
        or set(s.conditions) & {"Blind", "Hallu"}
        or len(screen.rows) <= max(screens.MAP_ROWS)
    ):
        return {}
    cells = {
        (x, y): c
        for y in screens.MAP_ROWS
        for x, c in enumerate(screen.rows[y][: screens.COLS])
        if c in TERRAIN
    }
    hero = tasks.hero_of(screen)
    if hero:
        messages = " ".join(step.messages).lower()
        if "staircase up here" in messages or (
            step.command == "down"
            and previous
            and not previous.area
            and not s.area
            and previous.dlvl + 1 == s.dlvl
            and "descend the stairs" in messages
        ):
            cells[hero] = "<"
        elif "staircase down here" in messages:
            cells[hero] = ">"
    return cells


class Level(msgspec.Struct):
    """Last observed terrain and the path that reported each staircase."""

    rows: list[str] = msgspec.field(default_factory=lambda: [""] * 22)
    stairs: dict[str, str] = {}
    landing: tuple[int, int] | None = None

    def update(self, changes, witness):
        lines = {}
        changed = False
        for x, y, c in changes:
            if (
                y not in screens.MAP_ROWS
                or not 0 <= x < screens.COLS
                or c not in TERRAIN
            ):
                continue
            if y not in lines:
                lines[y] = list(self.rows[y].ljust(screens.COLS))
            line = lines[y]
            if line[x] == c:
                continue
            changed = True
            line[x] = c
            label = f"{x},{y}"
            if c == "<":
                self.stairs[label] = witness
            else:
                self.stairs.pop(label, None)
        for y, row in lines.items():
            self.rows[y] = "".join(row).rstrip()
        return changed

    def cells(self):
        return {
            (x, y): c
            for y, row in enumerate(self.rows)
            for x, c in enumerate(row)
            if c != " "
        }


def merge(maps, steps, previous_id, witness):
    """Publish only terrain changes on newly saved prefixes, in order."""
    pending = []
    for step in reversed(steps):
        if step.id <= previous_id:
            break
        if step.terrain or step.departure:
            pending.append(step)
    changed = False
    keys = {}
    for step in reversed(pending):
        s = step.status
        if step.departure:
            previous = next(
                (
                    t.status
                    for t in steps
                    if t.status and not t.status.area and t.status.dlvl == s.dlvl + 1
                ),
                None,
            )
            if previous and (origin := key(steps, previous)):
                changed |= maps.setdefault(origin, Level()).update(
                    [(*step.departure, "<")], witness
                )
        level = (s.area, s.dlvl)
        if level not in keys:
            keys[level] = key(steps, s)
        if layout := keys[level]:
            board = maps.setdefault(layout, Level())
            changed |= board.update(step.terrain, witness)
            if (
                step.landing
                and (*step.landing, "<") in step.terrain
                and board.landing != step.landing
            ):
                board.landing = step.landing
                changed = True
    return changed


def reachable(cells, start, avoid):
    """Shortest known dry path. Avoid diagonal squeezes and closed doors."""
    queue = deque([(start, "")])
    seen = {start}
    while queue:
        here, path = queue.popleft()
        yield here, path
        x, y = here
        for target in tasks.neighbors(here):
            if target in seen or target in avoid or cells.get(target) not in DRY:
                continue
            a, b = target
            if (
                a != x
                and b != y
                and (
                    (x, b) in avoid
                    or (a, y) in avoid
                    or cells.get((x, b)) not in DRY
                    or cells.get((a, y)) not in DRY
                )
            ):
                continue
            seen.add(target)
            queue.append((target, path + tasks.direction_to(here, target)))


def route(cells, start, goal, avoid):
    return next((path for p, path in reachable(cells, start, avoid) if p == goal), "")


def plan(screen, steps, maps):
    """Return a compact route hint and a prefix confirmed on the live map."""
    s = screen.status
    if (
        not s
        or s.area
        or s.dlvl <= 1
        or screen.mode != screens.MAP
        or set(s.conditions) & {"Blind", "Hallu"}
    ):
        return "", ""
    start = tasks.hero_of(screen)
    if not start or not maps or not (level := maps.get(key(steps, s))):
        return "", ""
    cells = level.cells()
    cells.update(observations(screen, steps[-1]))
    if cells.get(start) != "<":
        cells[start] = "."
    goals = [p for p, c in cells.items() if c == "<"]
    if level.landing in goals:
        goals = [level.landing]
    if len(goals) > 1:
        return (
            f"Multiple possible upstairs {goals}. Verify the main branch before travel.",
            "",
        )
    occupied = set(screen.pets)
    for p in cells:
        glyph = tasks.at(screen, p)
        if glyph != " " and glyph not in DRY:
            occupied.add(p)
    if not goals:
        if tactics.prior_landing(steps, s.dlvl):
            return "", ""
        # Select a reachable edge of explored terrain, never infer a staircase.
        for p, path in reachable(cells, start, occupied):
            if path and any(
                (p[0] + dx, p[1] + dy) not in cells
                and 1 <= p[0] + dx < screens.COLS
                and p[1] + dy in screens.MAP_ROWS
                and tasks.at(screen, (p[0] + dx, p[1] + dy)) == " "
                for dx, dy in tasks.ORTHOGONAL.values()
            ):
                return (
                    f"No upstairs recorded. Scout the mapped edge {p} via {path[:24]}, then inspect beyond it.",
                    "",
                )
        return (
            "No known upstairs or reachable dry edge. Check for hidden doors, mapping or a safe crossing.",
            "",
        )
    goal = goals[0]
    witness = level.stairs.get(f"{goal[0]},{goal[1]}")
    hint = f"Upstairs {goal} " + (
        f"seen by {witness}. " if witness else "on current map. "
    )
    if start == goal:
        return hint + "Look underfoot and verify before climbing.", ""
    path = route(cells, start, goal, occupied)
    if not path:
        hint += "No clear dry route. Check blocked lanes and doors. "
        path = route(cells, start, goal, set())
    if not path:

        def distance(item):
            (x, y), _ = item
            return abs(x - goal[0]) + abs(y - goal[1])

        waypoint, approach = min(reachable(cells, start, occupied), key=distance)
        if approach:
            hint += f"Approach {waypoint} via {approach[:24]}, then inspect the gap."
        else:
            hint += "Scout toward it. Verify terrain and stairs."
        return hint, ""
    x, y = start
    safe = ""
    for d in path[:32]:
        dx, dy = tasks.STEPS[d]
        check = [(x + dx, y + dy)]
        if dx and dy:
            check.extend([(x + dx, y), (x, y + dy)])
        if any(p in occupied or tasks.at(screen, p) not in ".#<" for p in check):
            break
        safe += d
        x, y = x + dx, y + dy
    hint += f"Mapped route {path[:32]}. Recheck every obstruction and the destination."
    if len(path) > 1 and (
        alternate := route(
            cells,
            start,
            goal,
            occupied
            | {
                (start[0] + tasks.STEPS[path[0]][0], start[1] + tasks.STEPS[path[0]][1])
            },
        )
    ):
        hint += f" Alternate {alternate[:24]}."
    return hint, safe


class Survey:
    """Record a full first view and then only changed or newly seen terrain."""

    def __init__(self):
        self.last = None
        self.hero = None
        self.known = {}

    def record(self, screen, step, previous):
        before = previous.status if previous else None
        s = screen.status
        if (
            previous is not self.last
            or not before
            or not s
            or (before.area, before.dlvl) != (s.area, s.dlvl)
        ):
            self.known.clear()
        if self.last is previous and self.hero and climbed(before, step):
            step.departure = self.hero
        self.last = step
        self.hero = (
            tasks.hero_of(screen)
            if s
            and screen.mode == screens.MAP
            and not set(s.conditions) & {"Blind", "Hallu"}
            else None
        )
        view = observations(screen, step, before)
        step.terrain = [
            (x, y, c) for (x, y), c in view.items() if self.known.get((x, y)) != c
        ]
        self.known.update(view)
