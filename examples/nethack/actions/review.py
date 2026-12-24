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

"""Let the shared player adjust return attempts and test one tactic at a time."""

from collections import Counter
from threading import Lock

from . import endgame, kit, navigation, tasks

REVISE = dict(
    type="function",
    name="revise_strategy",
    description="Set, replace or retire a brief campaign tactic for the selected branch's current objective and level, optionally just its local region. Changes survive rewinds and restarts. Use observed evidence and a measurable cutoff.",
    inputSchema=dict(
        type="object",
        properties=dict(
            branch=dict(type="string"),
            scope=dict(type="string", enum=["level", "region"]),
            action=dict(type="string", enum=["set", "retire"]),
            evidence=dict(type="string", minLength=5, maxLength=140),
            tactic=dict(
                type="string",
                maxLength=220,
                description="Next action and stop condition. Empty to retire.",
            ),
        ),
        required=["branch", "scope", "action", "evidence", "tactic"],
        additionalProperties=False,
    ),
)


def strategy_keys(steps, screen):
    """Keep advice local to an objective. Regions also require a common saved map."""
    status = screen.status
    if not status or not steps:
        return {}
    phase = "return" if kit.returning(steps) else "descent"
    if not status.area and not status.dlvl:
        return {}
    if phase == "descent":
        _, held = kit.evidence(kit.latest(steps)[1])
        if "Book of the Dead" in held:
            phase = "invocation"
        elif "Candelabrum of Invocation" in held:
            phase = "book"
        elif "Bell of Opening" in held:
            phase = "post-quest"
    level = f"{phase}/{status.area or 'D'+str(status.dlvl)}"
    keys = {"level": level}
    hero = tasks.hero_of(screen)
    if hero and (layout := navigation.key(steps, status)):
        keys["region"] = f"{phase}/{layout}/sector {hero[0]//16},{(hero[1]-1)//7}"
    return keys


TOOL = dict(
    type="function",
    name="adapt",
    description="Reserve one future non-leading worker for a saved parent and a different game tactic. After a result, reassess and test another tactic if needed.",
    inputSchema=dict(
        type="object",
        properties=dict(
            parent=dict(type="string", pattern="^p[0-9]+$"),
            reason=dict(type="string", minLength=1, maxLength=150),
            tactic=dict(type="string", minLength=8, maxLength=160),
            first=dict(
                type="string",
                minLength=5,
                maxLength=90,
                description="Specific different opening action or route, not a desired result.",
            ),
            stop=dict(
                type="string",
                minLength=5,
                maxLength=90,
                description="Measurable failure or safety cutoff.",
            ),
        ),
        required=["parent", "reason", "tactic", "first", "stop"],
        additionalProperties=False,
    ),
)


FOCUS = dict(
    type="function",
    name="focus",
    description="Set 0–7 earlier Fire/Air starts while stalled on Water, 0–7 healthy Air retries for fragile Fire arrivals, 0–7 advanced Air recoveries while on Air, or 0–5 armed Asmodeus approaches for future starts. Existing workers keep playing.",
    inputSchema=dict(
        type="object",
        properties=dict(
            workers=dict(type="integer", minimum=0, maximum=7),
            reason=dict(type="string", minLength=1, maxLength=150),
        ),
        required=["workers", "reason"],
        additionalProperties=False,
    ),
)


def position(path, stage):
    """Describe a saved position without relying on another timeline's kit."""
    s = path.status
    area = s.area or f"D{s.dlvl}"
    room = tasks.SANCTUM_STAGES[stage] if stage else ""
    square = (
        path.steps[-1].plane_square
        or path.steps[-1].tower_square
        or path.steps[-1].castle_square
    )
    if s.conditions:
        area += " " + ",".join(s.conditions)
    items = kit.latest(path.steps)[1]
    equipped, carried = kit.evidence(items)
    if "Amulet of Yendor" in carried:
        if "Excalibur" in equipped:
            area += " Excalibur wielded"
        elif kit.welded_digger(items):
            area += " welded digger"
        if "food source" in carried:
            area += " food source"
        if path.steps[-1].asmodeus:
            area += f" lair stage {path.steps[-1].asmodeus}"
    return " ".join(
        filter(
            None, (area, room, str(square) if square else "", f"HP {s.hp}/{s.hpmax}")
        )
    )


class Review:
    """Share a bounded experiment between the model loop and worker threads."""

    def __init__(self, plateaus, recent, clues=None):
        self.clues = clues or {}
        self.astral_workers = {}
        self.identified = {}
        self.recovery_worker = None
        self.astral_wands = {}
        self.astral_layouts = {}
        self.astral_stalls = set()
        for row in recent:
            self.record_astral(
                row["parent"], row.get("rewinds", 0), row.get("turns", 0)
            )
        self.air = {}
        self.air_focus = None
        self.fire_routes = {}
        self.fire_retries = 6
        self.water_focus = 3
        self.on_water = False
        self.results = [r["crossing"] for r in recent if r.get("crossing")]
        self.strategies = {}
        self.save_strategy = None
        self.lock = Lock()
        self.options = {}
        self.offered = None
        self.focus = 4
        self.focus_reason = ""
        self.approach_depth = None
        self.recover_gloves = False
        self.blocked_gloves = {r["parent"] for r in recent if r.get("blocked_gloves")}
        self.ring_failures = Counter(
            r["parent"] for r in recent if r.get("blocked_ring")
        )
        self.plan = None
        self.result = ""
        self.counts = Counter(r["parent"] for r in recent)
        self.history = (
            f"{plateaus} stalled batches. Last {len(recent)} tries, "
            f"{len(self.counts)} parents, {sum(r.get('rewinds',0) for r in recent)} rewinds, "
            f"{sum(bool(r.get('died')) for r in recent)} deaths. "
            f"Most used {self.counts.most_common(3)}."
        )
        trials = [r["experiment"] for r in recent if r.get("experiment")]
        for t in trials[-2:]:
            self.history += f"\nPrior test {t['parent']} {t['start']} {t['tactic']} -> {t['outcome']}"

    def record_crossing(self, parent, steps):
        """Reward progress still present after rewinds. A crossing beats any distance gain."""
        with self.lock:
            if parent not in self.air or not steps:
                return
            start, target, injured = self.air[parent]
            last = steps[-1]
            if last.status and last.status.area == "Fire":
                gain = start
            elif (
                last.status
                and last.status.area == "Air"
                and last.plane_square
                and not last.dead
            ):
                gain = start - endgame.air_distance(last, target)
            else:
                gain = 0
            result = dict(parent=parent, gain=gain, injured=injured)
            self.results.append(result)
            self.results = self.results[-48:]
            return result

    def allocation(self):
        if self.air_focus is not None:
            return self.air_focus
        probes = [r["gain"] for r in self.results if r["injured"]][-6:]
        if len(probes) < 3:
            return 2
        return 1 if max(probes) <= 0 else 4 if sum(g >= 3 for g in probes) >= 3 else 2

    def air_start(self, candidates, busy, best):
        """Keep one healthy leader. Test advanced crossings on a subset of workers."""
        with self.lock:
            if not self.air or not busy:
                return
            active = sum(
                n for key, n in busy.items() if key in self.air and self.air[key][2]
            )
            rescue = active < self.allocation()
            recent = Counter(r["parent"] for r in self.results[-16:] if r["gain"] <= 0)

            def priority(p):
                distance, _, _ = self.air[p.id]
                return (busy.get(p.id, 0), distance + recent[p.id] * 4, -p.status.hp)

            # The healthy leader can belong to an unscouted layout. Compare
            # distances from each scouted map to its own portal only.
            nearest = min(
                (d for d, _, injured in self.air.values() if not injured), default=79
            )
            limit = nearest + (0 if rescue else 8)
            choices = [
                p
                for p in candidates
                if p.id in self.air
                and self.air[p.id][2] == rescue
                and self.air[p.id][0] <= limit
            ]
            if choices:
                choice = min(choices, key=priority)
                if (
                    not rescue
                    and best.id not in self.air
                    and busy.get(choice.id, 0) > busy.get(best.id, 0)
                ):
                    return best
                return choice

    def recovery_start(self, candidates, busy, ranks):
        """Use at most one spare worker to bring a teleport wand up with the Amulet."""
        if busy.get(self.recovery_worker):
            return
        equipped = []
        for p in candidates:
            if p.status.hp <= 0 or not kit.returning(p.steps):
                continue
            items = kit.latest(p.steps)[1]
            if "teleportation" not in kit.astral_supplies(items, self.identified):
                continue
            if "teleportation" not in kit.astral_supplies(
                items, self.identified, kit.spent_wands(p.steps)
            ):
                continue
            if p.status.area == "Astral Plane" or busy.get(p.id):
                return
            if not set(p.status.conditions) - {"Lev", "Fly", "Blind"}:
                equipped.append(p)
        if equipped:
            choice = max(equipped, key=lambda p: ranks[p.id])
            self.recovery_worker = choice.id
            return choice

    def record_astral(self, parent, rewinds, turns):
        """Rotate failed starts as replacements join the same batch."""
        if rewinds >= 2 and turns <= 2:
            self.astral_stalls.add(parent)
        elif turns > 2:
            self.astral_stalls.discard(parent)

    def astral_start(self, candidates, busy, decision):
        """Divide simultaneous attempts among temples on the appropriate map."""
        routes = []
        layouts = {}
        for p in candidates:
            s = p.status
            if (
                s.area != "Astral Plane"
                or not p.steps[-1].plane_square
                or not kit.returning(p.steps)
                or s.hp <= 0
            ):
                continue
            if p.id not in self.astral_layouts:
                self.astral_layouts[p.id] = navigation.key(p.steps, s)
            layout = self.astral_layouts[p.id]
            layouts[p.id] = layout
            clues = self.clues.get(layout, {})
            for temple, points in endgame.TEMPLES.items():
                x, y = points[-1]
                alignment = s.alignment.lower()
                if endgame.rejected(clues, alignment, x, y):
                    continue
                routes.append((f"{alignment} {x} {y}" in clues, temple, p))
        if not routes:
            return
        if any(match for match, _, _ in routes):
            routes = [r for r in routes if r[0]]
        available = [t for t in endgame.TEMPLES if any(r[1] == t for r in routes)]
        # Allocate the closest living position on each approach first. Rolling
        # replacements fill vacancies even if all other workers stay busy.
        self.astral_workers = {
            key: lane for key, lane in self.astral_workers.items() if busy.get(key)
        }
        occupied = Counter(self.astral_workers.values())
        temple = min(available, key=lambda lane: occupied[lane])
        decision["temple"] = temple
        choices = [p for _, t, p in routes if t == temple]
        # Give a new foothold one chance. Rotate away from stalled saves,
        # including other copies of the same low-health encounter.
        healthy = [
            p
            for p in choices
            if not busy.get(p.id)
            and p.status.hp * 3 >= p.status.hpmax
            and not set(p.status.conditions) - {"Lev", "Fly", "Blind"}
        ]
        if healthy:
            stalled = {
                (layouts[p.id], p.steps[-1].plane_square)
                for p in choices
                if p.id in self.astral_stalls and p.status.hp * 3 < p.status.hpmax
            }
            choices = [
                p
                for p in choices
                if p.steps[-1].plane_square == endgame.TEMPLES[temple][-1]
                or (
                    p.id not in self.astral_stalls
                    and (
                        p.status.hp * 3 >= p.status.hpmax
                        or (layouts[p.id], p.steps[-1].plane_square) not in stalled
                    )
                )
            ] or healthy
            if all(busy.get(p.id) for p in choices):
                choices = healthy
        free = [p for p in choices if not busy.get(p.id)] or choices
        closest = min(
            choices,
            key=lambda p: (
                endgame.astral_route(p.steps[-1].plane_square, temple)[1],
                -len(kit.astral_supplies(kit.latest(p.steps)[1], self.identified)),
                -p.status.hp,
                self.counts[p.id],
            ),
        )
        if not busy.get(closest.id):
            decision["frontier"] = True
            self.astral_workers[closest.id] = temple
            return closest
        # Give one alternate center approach a chance to carry a fresh
        # ray through the crowd instead of replaying a depleted doorway.
        if temple == "center" and occupied[temple] == 1:
            armed = []
            for p in free:
                if p.status.hp * 3 < p.status.hpmax or set(p.status.conditions) - {
                    "Lev",
                    "Fly",
                }:
                    continue
                if p.id not in self.astral_wands:
                    self.astral_wands[p.id] = endgame.astral_wand(p.steps)
                wand = self.astral_wands[p.id]
                if wand and wand[1] <= 3:
                    armed.append(p)
            if armed:
                free = armed
                decision["death_wand_trial"] = True
        # Keep a third simultaneous attempt from repeating the same
        # approach with a different save of the same encounter.
        if occupied[temple] >= 2:
            active = {
                layouts.get(key)
                for key, lane in self.astral_workers.items()
                if lane == temple
            }
            alternatives = [
                p
                for p in free
                if layouts[p.id]
                and layouts[p.id] not in active
                and p.status.hp * 2 >= p.status.hpmax
                and not set(p.status.conditions) - {"Lev", "Fly"}
            ]
            if alternatives:
                free = alternatives
                decision["alternate_arrival"] = True
        chosen = max(
            free,
            key=lambda p: (
                -busy.get(p.id, 0),
                endgame.astral_score(p.steps[-1], temple),
                -self.counts[p.id],
            ),
        )
        self.astral_workers[chosen.id] = temple
        return chosen

    def water_start(self, candidates, busy, leader, decision):
        """Re-cross Fire when the best Water arrival cannot survive pursuit."""
        if endgame.fit(leader.status):
            # Keep a healthy lead, but do not let every fork drift west
            # together in the same high-HP bubble.
            water = [
                p
                for p in candidates
                if p.status.area == "Water"
                and p.steps[-1].plane_square
                and kit.returning(p.steps)
                and p.status.hp * 3 >= p.status.hpmax
                and p.status.hunger in ("", "Satiated")
                and not set(p.status.conditions) - {"Lev", "Fly"}
            ]
            if not water:
                return
            active = sum(busy.get(p.id, 0) for p in water)
            if not active:
                decision["crossing_role"] = "east"
                return leader
            if active == 1:
                decision["crossing_role"] = "scout"
                return max(
                    water,
                    key=lambda p: (
                        p.steps[-1].plane_square[0],
                        p.status.hp,
                        -busy.get(p.id, 0),
                    ),
                )
            decision["crossing_role"] = "east"
            positions = Counter()
            for p in water:
                positions[p.steps[-1].plane_square] += busy.get(p.id, 0)
            return max(
                water,
                key=lambda p: (
                    -positions[p.steps[-1].plane_square],
                    -busy.get(p.id, 0),
                    endgame.progress(p.steps[-1]),
                    -self.counts[p.id],
                ),
            )
        if leader.status.hp * 2 >= leader.status.hpmax:
            return
        # Preserve a Water lead while changing the conditions of entry.
        # A dedicated worker tests the window immediately after a kill.
        if leader.status.hp >= 40:
            if not any(busy.get(p.id) for p in candidates if p.status.area == "Water"):
                decision["crossing_role"] = "wait"
                return leader
            earlier = [p for p in candidates if p.status.area in ("Air", "Fire")]
            active = sum(busy.get(p.id, 0) for p in earlier)
            if active >= self.water_focus:
                return
            options = {}
            occupied = Counter()
            for p in earlier:
                s = p.status
                if not p.steps[-1].plane_square or not kit.returning(p.steps):
                    continue
                if s.hunger not in ("", "Satiated") or set(s.conditions) - {
                    "Lev",
                    "Fly",
                }:
                    continue
                if s.area == "Air":
                    if not endgame.fit(s):
                        continue
                    role = "fresh Air"
                else:
                    worn, held = kit.evidence(kit.latest(p.steps)[1])
                    if "Orb of Fate" not in held or "Excalibur" not in worn:
                        continue
                    if endgame.after_wizard(p.steps):
                        role = "after Wizard"
                    elif s.hp >= 50:
                        role = "intercept"
                    else:
                        continue
                occupied[role] += busy.get(p.id, 0)
                options.setdefault(role, []).append(p)
            if options:
                roles = ("after Wizard", "intercept", "fresh Air")
                role = min(options, key=lambda r: (occupied[r], roles.index(r)))
                decision["crossing_role"] = role
                return max(
                    options[role],
                    key=lambda p: (-busy.get(p.id, 0), p.status.hp, -self.counts[p.id]),
                )
            return
        near, healthy, air, water = [], [], [], []
        arrivals = Counter()
        for p in candidates:
            s = p.status
            if s.area not in ("Air", "Fire", "Water") or not kit.returning(p.steps):
                continue
            if s.area == "Water":
                layout = navigation.key(p.steps, s)
                arrivals[layout] += busy.get(p.id, 0)
                if s.hp * 2 >= leader.status.hp and not set(s.conditions) - {
                    "Lev",
                    "Fly",
                }:
                    water.append((layout, p))
                continue
            leaf = p.steps[-1]
            if not leaf.plane_square or not set(s.conditions) & {"Lev", "Fly"}:
                continue
            if s.hunger not in ("", "Satiated") or set(s.conditions) - {"Lev", "Fly"}:
                continue
            if (
                s.hp < 40
                or "Orb of Fate" not in kit.evidence(kit.latest(p.steps)[1])[1]
            ):
                continue
            target = endgame.portal_target(
                self.clues.get(navigation.key(p.steps, s), {})
            )
            if not target:
                continue
            distance = endgame.air_distance(leaf, target)
            if s.area == "Air":
                if endgame.fit(s):
                    air.append((distance + (s.hpmax - s.hp) // 3, p))
            elif distance <= 12:
                near.append((distance, p))
            elif s.hp >= 50:
                healthy.append((distance, p))
        if not near and not healthy:
            return
        # First worker tests the current bubble. Try different arrivals
        # before retrying a descendant of the same entry.
        protected = [
            (layout, p)
            for layout, p in water
            if "Orb of Fate" in kit.evidence(kit.latest(p.steps)[1])[1]
        ]
        water = protected or water
        if water and not sum(arrivals.values()):
            decision["crossing_role"] = "wait"
            return max(
                water,
                key=lambda pair: (
                    pair[1].status.hp,
                    -self.counts[pair[1].id],
                    pair[1] is leader,
                ),
            )[1]
        duel = any(
            p.status.hp >= 30 and "Excalibur" in kit.evidence(kit.latest(p.steps)[1])[0]
            for _, p in protected
        )
        if duel and sum(arrivals.values()) == 1:
            decision["crossing_role"] = "duel"
            return max(
                (
                    (layout, p)
                    for layout, p in protected
                    if p.status.hp >= 30
                    and "Excalibur" in kit.evidence(kit.latest(p.steps)[1])[0]
                ),
                key=lambda pair: (
                    -arrivals[pair[0]],
                    pair[1].status.hp,
                    -busy.get(pair[1].id, 0),
                ),
            )[1]
        active = lambda group: sum(busy.get(p.id, 0) for _, p in group)
        if near and active(near) < (3 if duel else 4):
            decision["crossing_role"] = ("north", "south", "direct", "detour")[
                active(near)
            ]
            return max(
                near,
                key=lambda pair: (pair[1].status.hp >= 50, -pair[0], pair[1].status.hp),
            )[1]
        if healthy and active(healthy) < 2:
            occupied = {p.steps[-1].plane_square for _, p in healthy if busy.get(p.id)}
            decision["crossing_role"] = "wide north" if not occupied else "wide south"
            return max(
                healthy,
                key=lambda pair: (
                    pair[1].steps[-1].plane_square not in occupied,
                    pair[1].status.hp,
                    -pair[0],
                ),
            )[1]
        if air and not active(air):
            decision["crossing_role"] = "fresh Air"
            return min(air, key=lambda pair: pair[0])[1]
        if water:
            return max(
                water,
                key=lambda pair: (
                    -arrivals[pair[0]],
                    -busy.get(pair[1].id, 0),
                    pair[1].status.hp,
                ),
            )[1]

    def fire_start(self, candidates, busy):
        """Keep Fire scouts while retrying the crossing on distinct healthy routes."""
        with self.lock:
            if not self.fire_routes:
                return
            target = self.fire_retries if self.air_focus is None else self.air_focus
            active = Counter()
            for key, n in busy.items():
                if key in self.fire_routes:
                    active[self.fire_routes[key][0]] += n
            if sum(active.values()) >= target:
                return

            def priority(p):
                lane, distance = self.fire_routes[p.id]
                # Vary layout and lane before repeating an identical approach.
                return (
                    busy.get(p.id, 0),
                    active[lane],
                    distance + (p.status.hpmax - p.status.hp) // 3 + self.counts[p.id],
                    -p.status.hp,
                )

            return min(
                (p for p in candidates if p.id in self.fire_routes), key=priority
            )

    def record_blockage(self, parent):
        """Count a blocked removal once per try, even after multiple probes."""
        with self.lock:
            self.ring_failures[parent] += 1

    def offer(self, candidates, ranks, stages, returning):
        """Show distinct live starts, including injured positions below normal cutoffs."""
        signature = (returning, frozenset(p.id for p in candidates))
        if self.offered == signature:
            return
        leader = max(candidates, key=lambda p: ranks[p.id])
        crossing = returning and leader.status.area == "Air"
        retry_fire = returning and leader.status.area == "Fire"
        fire_routes = {}
        air = {}
        groups = {}
        alternatives = []
        for p in candidates:
            s = p.status
            if retry_fire:
                leaf = p.steps[-1]
                if (
                    s.area == "Air"
                    and endgame.air_candidate(leaf)
                    and endgame.fit(s)
                    and kit.returning(p.steps)
                ):
                    layout = navigation.key(p.steps, s)
                    target = endgame.portal_target(self.clues.get(layout, {}))
                    lane = (layout, (leaf.plane_square[1] - 1) // 7)
                    fire_routes[p.id] = (lane, endgame.air_distance(leaf, target))
                    alternatives.append(p)
                elif s.area == "Fire" and s.hp > 0 and kit.returning(p.steps):
                    alternatives.append(p)
                continue
            if crossing:
                if s.area != "Air" or not kit.returning(p.steps):
                    continue
                leaf = p.steps[-1]
                if endgame.air_candidate(leaf):
                    target = endgame.portal_target(
                        self.clues.get(navigation.key(p.steps, s), {})
                    )
                    if target:
                        air[p.id] = (
                            endgame.air_distance(leaf, target),
                            target,
                            not endgame.fit(s),
                        )
                # Explicit experiments may test even a desperate saved position.
                if s.hp > 0:
                    alternatives.append(p)
                continue
            items = kit.latest(p.steps)[1]
            equipped, carried = kit.evidence(items)
            if (
                ("Amulet of Yendor" in carried) != returning
                or s.hp * 4 < s.hpmax
                or min(s.hp, s.hpmax) <= 0
                or s.hunger not in ("", "Satiated")
                or set(s.conditions) - {"Lev"}
                or kit.stuck_levitation(items)
            ):
                continue
            stage = stages[p.id]
            key = (
                s.area,
                s.dlvl,
                stage,
                s.hp * 2 < s.hpmax,
                returning and "Excalibur" in equipped,
            )
            alternatives.append(p)
            priority = (s.hp / s.hpmax, -self.counts[p.id], ranks[p.id])
            if key not in groups or priority > groups[key][0]:
                groups[key] = (priority, p)

        # Include the furthest injured starts even when ordinary ranking hides them.
        def order(p):
            return (0 if returning else stages[p.id], ranks[p.id])

        options = {}
        distinct = sorted((p for _, p in groups.values()), key=order, reverse=True)
        for p in distinct + sorted(alternatives, key=order, reverse=True):
            options[p.id] = position(p, stages[p.id])
            if len(options) == 8:
                break
        if crossing:
            options = {
                p.id: position(p, 0)
                + (f" exit {air[p.id][0]} moves" if p.id in air else "")
                for p in sorted(alternatives, key=lambda p: air.get(p.id, (999,))[0])
            }
        if retry_fire:
            fresh = sorted(
                (p for p in alternatives if p.id in fire_routes),
                key=lambda p: (-p.status.hp, fire_routes[p.id][1]),
            )
            scouts = sorted(
                (p for p in alternatives if p.status.area == "Fire"),
                key=lambda p: -p.status.hp,
            )
            options = {p.id: position(p, 0) for p in fresh[:8] + scouts + fresh[8:]}
        with self.lock:
            if bool(self.air) != bool(air) or bool(self.fire_routes) != bool(
                fire_routes
            ):
                self.focus_reason = ""
                self.air_focus = None
            retries = (
                1
                if any(
                    p.status.area == "Fire" and endgame.fit(p.status)
                    for p in alternatives
                )
                else 6
            )
            if self.fire_retries != retries:
                self.air_focus = None
            self.on_water = (
                returning
                and leader.status.area == "Water"
                and 40 <= leader.status.hp < (leader.status.hpmax + 1) // 2
            )
            self.fire_retries = retries
            self.fire_routes = fire_routes
            self.air = air
            self.options = options
            self.offered = signature

    def target(self, depth, recover_gloves=False):
        """Expire the allocation once the leading path changes objectives."""
        with self.lock:
            if depth != self.approach_depth or recover_gloves != self.recover_gloves:
                self.approach_depth = depth
                self.recover_gloves = recover_gloves
                self.focus, self.focus_reason = (2 if recover_gloves else 4), ""
            return self.focus

    def adjust(self, workers, reason):
        with self.lock:
            if self.on_water and 0 <= workers <= 7:
                self.water_focus = workers
                self.focus_reason = reason
                return True
            if (self.air or self.fire_routes) and 0 <= workers <= 7:
                self.air_focus = workers
                self.focus_reason = reason
                return True
            if self.approach_depth is None or not 0 <= workers <= 5:
                return False
            self.focus, self.focus_reason = workers, reason
            return True

    def prompt(self):
        with self.lock:
            context = ""
            if self.on_water:
                context += f"Water recovery. Target {self.water_focus} earlier Fire/Air starts. Use focus (0–7) for future forks. Compare post-kill crossing, Wizard interception and fresh Air. {self.focus_reason}\n"
            if self.fire_routes:
                target = self.fire_retries if self.air_focus is None else self.air_focus
                context += f"Fire crossing. Target {target} fresh Air workers. Use focus (0–7) to adjust future starts. {self.focus_reason} Aim to enter Fire with at least half HP. Keep levitation, reflection, magic resistance and the Orb. Change lane or rewind before costly hits. Scout Fire on other workers. Compare HP and conditions on arrival.\n"
            if self.air:
                gains = [(r["parent"], r["gain"]) for r in self.results[-8:]]
                context += f"Air recovery target {self.allocation()}. Recent retained moves closer to exit {gains}. Use focus (0–7) to change future recovery starts. {self.focus_reason}\n"
            if self.approach_depth is not None:
                context = (
                    f"Armed D{self.approach_depth} approach target {self.focus}. {self.focus_reason} "
                    "Compare live HP, hunger, equipment, rewinds and actual climbs across siblings. "
                    "Vary timing and lanes now. Abandon a blocked tactic rather than repeating it. "
                    "Call focus (0–5) to reduce retries after repeated failures or increase them "
                    "when an armed route works. State what changed. Changes affect future starts.\n"
                )
            if self.recover_gloves:
                context += (
                    "All nearby armed carriers have cursed gloves. The other recovery slots "
                    "test earlier inventories. Compare ring access and actual climbs. "
                    "Lower focus to favor earlier starts, raise it for the swamp.\n"
                )
            if self.ring_failures:
                context += (
                    f"Recent starts with blocked ring outcomes {self.ring_failures.most_common(3)}. "
                    "These are risks, not proof about a sibling. Preserve removable rings. "
                    "If blocked, change route or seek a cure instead of repeating removal.\n"
                )
            if self.result:
                context += self.result + "\n"
            if not self.options:
                return context + self.history + " No eligible experiment starts."
            if self.plan:
                return (
                    context
                    + f"Pending experiment {self.plan['parent']} {self.plan['tactic']}"
                )
            choices = "\n".join(
                f"{key} {value} tries={self.counts[key]}"
                for key, value in list(self.options.items())[:12]
            )
            return (
                context
                + "Campaign strategy review. "
                + self.history
                + "\nCompare saved starts with active play. When progress stalls or the same route repeatedly fails, "
                "call adapt early to test a different parent and tactic on one future worker. "
                "State the observed obstacle and a measurable goal. Consider recovering advanced injured saves. "
                "Keep productive tactics when they work. These IDs are for adapt only.\n"
                + choices
            )

    def propose(self, plan):
        with self.lock:
            if self.plan or plan["parent"] not in self.options:
                return False
            self.result = ""
            if "first" in plan:
                plan = dict(
                    plan,
                    tactic=f"{plan['tactic']} First: {plan['first']}. Stop: {plan['stop']}.",
                )
            self.plan = dict(plan, start=self.options[plan["parent"]])
            return True

    def take(self, candidates, reserved, returning):
        """Revalidate after pruning, concurrent forks and changes of objective."""
        with self.lock:
            if not self.plan or self.result:
                return None
            for p in candidates:
                if p.id == self.plan["parent"] and p.id in self.options:
                    if p.run in reserved:
                        return None
                    if kit.returning(p.steps) == returning:
                        self.result = f"Experiment assigned to a fork of {p.id}."
                        return p
            self.result = "Experiment expired because the parent or objective changed."
            self.options.pop(self.plan["parent"], None)
            self.plan = None
            return None

    def finish(self, outcome):
        with self.lock:
            self.result = (
                f"Experiment {self.plan['parent']} {self.plan['tactic']} -> {outcome}"
            )
            self.plan = None
