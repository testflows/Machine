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

"""Heal in short intervals, checking the live map between commands."""

import re

from . import screen as screens, tasks


DANGER = re.compile(
    r"hits!|bites!|stings!|attacks!|misses!|casts a spell|engulfs|"
    r"wraps itself|steals|you feel weaker|you are being|poison|drown|"
    r"you are caught|you are trapped|you are stuck|chok|strangl",
    re.I,
)


def injured(status):
    return bool(status and 0 < status.hp * 2 < status.hpmax)


def stable(status):
    return bool(
        status
        and status.hunger in ("", "Satiated")
        and not set(status.conditions) - {"Fly", "Lev"}
    )


def danger(steps):
    """Inventory and other informational screens can hide the last attack."""
    for step in reversed(steps):
        if any(DANGER.search(m) for m in step.messages):
            return True
        if step.command not in {
            "look",
            "inventory",
            "attributes",
            "overview",
            "glance",
            "discoveries",
            "redraw",
        }:
            break
    return False


def hint(status):
    if not injured(status):
        return ""
    if not stable(status):
        return "Low HP. Resolve hunger, harmful conditions or burden before resting."
    goal = (status.hpmax + 1) // 2
    plan = (
        f"Recovery first. Reach {goal} HP before resuming travel. "
        "Move out of contact, break line of sight and wait only under cover. "
        "Recheck each step. Rewind dangerous losses and change direction. "
    )
    if status.xl >= 10:
        plan += "Natural healing ticks every third game turn. Count turns, not keys. "
    if status.area == "Water":
        return plan + (
            "Stay inside the moving air bubble. Recheck after each move or wait. "
            "Accept small hits through the next healing tick. Compare net HP, not one hit. "
            "Alternate diagonal dodges inside open air. Recheck each landing. "
            "Avoid eels, edges and optional fights. If the Wizard summons pets, "
            "rewind before the cast and vary the preceding move or timing. "
            "If surrounded, test distinct escape moves on siblings."
        )
    if status.area in screens.PLANES:
        return (
            plan + "Keep movement control, avoid vortices and gas. Elbereth fails here."
        )
    return plan + "Use corners or a closed door to separate pursuers."


def summon(steps, first):
    """Return the Water command that triggered the Wizard's summon."""
    for index in range(first, len(steps)):
        step = steps[index]
        if (
            step.status
            and step.status.area == "Water"
            and re.search(r"destroy the thief, my pets!", " ".join(step.messages), re.I)
        ):
            return index
    return None


def order(screen, steps, lane=0, *, diagonal=None):
    """Return one recovery command. Leave uncertain terrain to the controller."""
    s = screen.status
    if screen.mode != screens.MAP or not injured(s) or not stable(s):
        return
    hero = tasks.hero_of(screen)
    if not hero or s.area == "Astral Plane":
        return
    threats = tasks.monsters(screen, set())
    threats.extend(p for p in screen.find("@") if p != hero)
    threats.extend(screen.find("I"))
    threats.extend(screen.find("~"))
    threats.extend(screen.find("&"))
    if s.area in ("Fire", "Air"):
        return
    water = s.area == "Water"
    if water:
        threats.extend(screen.find("#"))

    def distance(p):
        return min((max(abs(p[0] - x), abs(p[1] - y)) for x, y in threats), default=99)

    def open_air(p):
        x, y = p
        return x < len(screen.rows[y]) and tasks.at(screen, p) in (" ", ".")

    def space(p):
        return sum(open_air(q) for q in tasks.neighbors(p))

    if distance(hero) > 3 and not danger(steps):
        if not water or space(hero) >= 4:
            return {"command": "wait"}
    # Only probe movement on reserved Water forks. The other workers
    # remain under direct model control, including all unknown terrain.
    if not water or lane is None:
        return
    choices = [p for p in tasks.neighbors(hero) if open_air(p) and space(p) >= 2]
    choices.sort(key=lambda p: (distance(p), space(p), p[0]), reverse=True)
    # The bubble moves between commands. Only reverse a diagonal when
    # the new destination is still air with room to step away.
    if diagonal:
        for p in choices:
            if tasks.direction_to(hero, p) == diagonal:
                return {"command": "move", "direction": diagonal}
    if choices and lane < len(choices):
        return {"command": "move", "direction": tasks.direction_to(hero, choices[lane])}


def gained(before, after):
    """Keep small gains on Water. Elsewhere use five-HP bands."""
    return bool(
        injured(before)
        and stable(after)
        and before.hpmax == after.hpmax
        and (before.area, before.dlvl) == (after.area, after.dlvl)
        and after.hp > before.hp
        and (
            after.area == "Water"
            or not injured(after)
            or after.hp // 5 > before.hp // 5
        )
    )


def key(steps, order):
    """Do not repeat an unsuccessful probe at the same restored entry."""
    return steps[-1].entry, order.get("direction", "wait")


def lost_item(steps):
    return any(
        re.search(r"steals|stole|disarmed|destroyed", m, re.I)
        for step in steps
        for m in step.messages
    )


INSPECTIONS = frozenset(
    {
        "overview",
        "inventory",
        "glance",
        "look",
        "attributes",
        "known",
        "spells",
        "redraw",
        "history",
        "discoveries",
        "seerings",
    }
)


def improved_cover(before, after, order):
    """Accept a small hit only when a Water move clearly opens an escape."""
    if order["command"] != "move" or before.status.area != "Water":
        return False
    loss = before.status.hp - after.status.hp
    if not (0 < loss <= min(5, before.status.hp // 4)):
        return False
    start, end = tasks.hero_of(before), tasks.hero_of(after)
    if not start or not end or start == end:
        return False

    def exits(view, hero):
        cells = [tasks.at(view, p) for p in tasks.neighbors(hero)]
        return (
            sum(c in tasks.MONSTERS or c in "@I~#" for c in cells),
            sum(c in (" ", ".") for c in cells),
        )

    enemies, room = exits(before, start)
    now, space = exits(after, end)
    return now < enemies and space >= max(2, room)
