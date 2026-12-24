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

"""Plane navigation and final offering checks from NetHack 3.6.7."""

import re
from collections import deque

from . import kit, library, recovery, screen as screens, tasks


ALTAR = re.compile(r"high altar to [^()]+\((lawful|neutral|chaotic)\)", re.I)
HEAT = re.compile(r"amulet[^.!?]*?feels? (hot|very warm|warm)\b", re.I)
RADII = {"hot": (0, 9), "very warm": (10, 64), "warm": (65, 144)}
LANES = {"north": 5, "center": 11, "south": 17}


def rejected(clues, alignment, x, y):
    """A failed offer excludes only the alignment that was tested."""
    if f"not-{alignment} {x} {y}" in clues:
        return True
    known = {a for a in ("lawful", "neutral", "chaotic") if f"{a} {x} {y}" in clues}
    return bool(known and alignment not in known)


def genuine(items):
    """Exclude named objects and cheap imitations."""
    candidates = []
    for row in items or ():
        match = kit.ENTRY.match(row)
        if match and re.match(
            r"^(?:the )?(?:(?:un)?cursed |blessed )?Amulet of Yendor(?:$| \()", match[2]
        ):
            candidates.append(match[1])
    if len(candidates) == 1:
        return candidates[0]
    # A fake picked up on the run can have exactly the same displayed name.
    # Do not infer authenticity from alphabetical order or worn status.
    return None


def offer_error(steps, orders):
    """Require consecutive proof at the same altar, without a move or equipment change."""
    status = steps[-1].status
    if not status or not status.area.startswith("Astral"):
        return
    error = "On Astral use inventory, then look on the matching high altar, then offer the genuine Amulet alone."
    if len(orders) != 1 or len(steps) < 2 or "Hallu" in status.conditions:
        return error
    inv, look = steps[-2:]
    letter = genuine(inv.inventory)
    if not letter and inv.inventory:
        # On Astral a new imitation may look real. Require continuity
        # with the worn Amulet from an earlier unambiguous inventory.
        worn = None
        for frame in reversed(steps[:-1]):
            if not frame.inventory:
                continue
            current = {
                m[1]
                for row in frame.inventory
                if (m := kit.ENTRY.match(row))
                and "(being worn)" in row
                and genuine([row])
            }
            worn = current if worn is None else worn & current
            if not worn:
                break
            if original := genuine(frame.inventory):
                if original in worn:
                    letter = original
                break
    if (
        inv.command != "inventory"
        or look.command != "look"
        or not letter
        or orders[0].get("item") != letter
    ):
        return error
    if (
        not inv.status
        or inv.status.area != status.area
        or "Hallu" in inv.status.conditions
    ):
        return error
    if "Blind" in inv.status.conditions or "Blind" in status.conditions:
        # Feeling the floor can take a turn. Demand direct evidence on
        # the same square even if monsters acted during the look.
        if (
            not inv.plane_square
            or inv.plane_square != look.plane_square
            or look.plane_square not in {route[-1] for route in TEMPLES.values()}
            or inv.status.alignment != status.alignment
            or not 0 <= status.turn - inv.status.turn <= 1
            or not any("You try to feel" in m for m in look.messages)
            or any("can't reach" in m for m in look.messages)
        ):
            return error
    elif inv.status.turn != status.turn:
        return error
    if [a.lower() for a in ALTAR.findall(" ".join(look.messages))] != [
        status.alignment.lower()
    ]:
        return error


def fit(status):
    return (
        status.hp * 2 >= status.hpmax
        and status.hunger in ("", "Satiated")
        and not set(status.conditions) - {"Lev", "Fly"}
    )


FIRE_ROLES = ("scan west", "scan east", "duel", "intercept", "north", "west", "south")
INSPECTED = re.compile(r"Inspected (magic portal|fire trap) at \((\d+),(\d+)\)")


def inspected(messages):
    """Only trap descriptions can establish identity on Fire."""
    for message in messages:
        if match := INSPECTED.fullmatch(message):
            label = "portal" if match[1] == "magic portal" else "fire"
            yield f"{label} {match[2]} {match[3]}"


def scan_order(traps, clues, role):
    """Two scouts work from opposite ends, skipping confirmed fire traps."""
    if portal_target(clues):
        return []
    return sorted(
        ((x, y) for x, y in traps if f"fire {x} {y}" not in clues),
        reverse=role == "scan east",
    )


def wizard_kill(steps):
    """Preserve named kills and strong evidence for an unseen Wizard separately."""
    step = steps[-1]
    s = step.status
    if not s or s.area not in ("Fire", "Water"):
        return ""
    message = " ".join(step.messages)
    if re.search(r"you (?:kill|destroy) the wizard of yendor", message, re.I):
        return "Defeated Wizard on " + s.area
    if (
        len(steps) < 2
        or step.command != "fight"
        or not re.search(r"you kill it!", message, re.I)
        or not steps[-2].status
        or s.exp - steps[-2].status.exp != 1362
    ):
        return ""
    # Observed XP for the probed level 31 Wizard. A different monster
    # or a different Wizard level must not become a confirmed victory.
    for earlier in reversed(steps[-9:-1]):
        if (
            not earlier.status
            or earlier.status.area != s.area
            or s.turn - earlier.status.turn > 4
        ):
            break
        if earlier.command == "zap" and re.search(
            r"Status of the Wizard of Yendor.*?Level 31\b",
            " ".join(earlier.messages),
            re.I,
        ):
            return "Probable Wizard kill on " + s.area
    return ""


def after_wizard(steps):
    """A recent kill is a crossing opportunity, never permanent immunity."""
    area = steps[-1].status.area
    for step in reversed(steps[-24:]):
        if not step.status or step.status.area != area:
            break
        if step.milestone in (
            "Defeated Wizard on " + area,
            "Probable Wizard kill on " + area,
        ):
            return True
        if any("Status of the Wizard of Yendor" in m for m in step.messages):
            break
    return False


def fire_plan(role, clues):
    if role not in ("duel", "intercept") and portal_target(clues):
        return "Portal identified. Cross now. Skip detection."
    if role.startswith("scan"):
        return (
            f"Scout {role}. Apply the charged Orb with text ^ once on this "
            "disposable branch. Automatic cursor inspection shares trap types "
            "before rewind. If unavailable change role to crossing."
        )
    if role in ("duel", "intercept"):
        tactic = (
            "Attack the confirmed adjacent Wizard with Excalibur."
            if role == "duel"
            else "Change timing or approach. Probe the invisible attacker once if needed."
        )
        return (
            f"Wizard {role}. {tactic} Use a charged death wand if available. "
            "Nothing happens means spent. Try wrest only on a disposable branch. "
            "Keep a kill, rewind theft. Switch to crossing if clear."
        )
    return (
        f"Cross Fire via {role}. Levitate over lava, avoid gas and vortices. "
        "Use tactical act with 4-8 move commands, stopping on damage. "
        "Keep ground below half HP. Rewind theft, engulfment or lethal lines."
    )


# Screen coordinates for the fixed 3.6 Astral temples. The lower
# corridors have room variants, so these are waypoints, not keystrokes.
TEMPLES = {
    "east": ((53, 16), (53, 14), (53, 11), (59, 11), (65, 11), (69, 11)),
    "center": ((39, 20), (39, 19), (39, 13), (39, 10), (39, 7)),
    "west": ((25, 16), (25, 14), (25, 11), (19, 11), (13, 11), (9, 11)),
}


def astral_route(square, temple):
    """Return the next waypoint and remaining distance along this approach."""
    x, y = square
    points = TEMPLES[temple]
    if temple == "center":
        inside = 35 <= x <= 43 and y < 19
        if inside:
            points = TEMPLES[temple][2:]
        elif y == 19 and x == 39:
            points = TEMPLES[temple][2:]
        elif y >= 19:
            points = points[1:]
        elif y < 19 and x != 39:
            points = ((45 if x > 39 else 33, 20),) + points
    else:
        gate = points[0][0]
        if y >= 17 and (x - 39) * (gate - 39) <= 0:
            points = ((45 if gate > 39 else 33, 20),) + points
        elif y <= 16 and abs(x - gate) <= 2:
            points = points[1:]
        if y <= 14 and abs(x - gate) <= 5:
            points = TEMPLES[temple][2:]
        if y <= 13 and (x - gate) * (gate - 39) >= 0 and (x != gate or y == 11):
            points = (
                tuple(q for q in TEMPLES[temple][3:] if (q[0] - x) * (gate - 39) > 0)
                or points[-1:]
            )
    if temple == "center" and inside:
        points = tuple(q for q in points if y > q[1]) or points[-1:]
    path = (square,) + points
    distance = sum(
        max(abs(a - c), abs(b - d)) for (a, b), (c, d) in zip(path, path[1:])
    )
    return points[0], distance


def astral_path(screen, temple, avoid=""):
    """Plan up to six steps to the next waypoint, entering doors head-on."""
    hero = tasks.hero_of(screen)
    if not hero or any(hero == points[-1] for points in TEMPLES.values()):
        return ""
    goal, distance = astral_route(hero, temple)
    doors = tasks.ASTRAL_DOORS
    path = ""
    for _ in range(6):
        options = []
        for key, (dx, dy) in tasks.STEPS.items():
            point = hero[0] + dx, hero[1] + dy
            if not path and key in avoid:
                continue
            if point not in tasks.neighbors(hero):
                continue
            # Line up one square before a gate. Standing beside its frame
            # is not equivalent to having passed through it.
            if goal in doors and hero[0] != goal[0] and hero[1] != goal[1]:
                axis = 0 if goal[1] == 11 else 1
                if point[axis] == goal[axis]:
                    continue
            if dx and dy and (hero in doors or point in doors):
                continue
            glyph = tasks.at(screen, point)
            if point in screen.pets or glyph in "ch^}":
                continue
            if glyph == " " and not tasks.blind_temple_step(screen, hero, key):
                continue
            if glyph in "|-+" and point not in doors:
                continue
            if glyph == "+" and (path or dx and dy):
                continue
            _, left = astral_route(point, temple)
            offset = abs(goal[0] - point[0]) + abs(goal[1] - point[1])
            prior = abs(goal[0] - hero[0]) + abs(goal[1] - hero[1])
            if left > distance or (
                left == distance and offset >= prior and (path or not avoid)
            ):
                continue
            # Prefer an open step over fighting for the same distance gain.
            blocked = glyph not in ".%_ " and point not in doors
            options.append((left, int(blocked), offset, key, point))
        if not options:
            break
        distance, _, _, key, hero = min(options)
        path += key
        if hero == goal or hero in doors or tasks.at(screen, hero) == "+":
            break
    return path


def astral_landing(steps, start, temple):
    """Keep the nearest surviving entry before a lethal or crippling exchange."""
    valid = [
        i
        for i in range(start, len(steps) - 1)
        if steps[i].mode == screens.MAP
        and not steps[i].dead
        and steps[i].status
        and steps[i].status.area == "Astral Plane"
        and steps[i].plane_square
        and steps[i].status.hp > 0
        and not set(steps[i].status.conditions) & tasks.DANGER_CONDITIONS
    ]
    return min(
        valid,
        key=lambda i: (
            astral_route(steps[i].plane_square, temple)[1],
            -steps[i].status.hp,
            -i,
        ),
        default=None,
    )


def astral_wand(steps):
    """Find a death wand picked up on Astral and count uses since pickup."""
    _, items = kit.latest(steps)
    candidates = {
        m[1]: 0
        for row in items or ()
        if (m := kit.ENTRY.match(row)) and "wand of death" in m[2]
    }
    for step in reversed(steps):
        if not candidates or not step.status or step.status.area != "Astral Plane":
            break
        if step.command in ("adjust", "loot", "read"):
            break
        letter = step.args.get("item")
        if letter in candidates:
            if step.command == "zap" and not library.dry_zap(step):
                candidates[letter] += 1
            elif step.command in ("zap", "drop", "throw", "apply", "engrave"):
                del candidates[letter]
        if step.command == "pickup":
            for message in step.messages:
                match = kit.ENTRY.match(message)
                if match and match[1] in candidates and "wand of death" in match[2]:
                    return match[1], candidates[match[1]]
    return None


def astral_score(step, temple):
    """Prefer a surviving foothold near a door over XP earned at spawn."""
    s = step.status
    if not step.plane_square or not s or s.hp <= 0:
        return (0, 0, 0)
    _, distance = astral_route(step.plane_square, temple)
    healthy = s.hp * 4 >= s.hpmax and not set(s.conditions) - {"Lev", "Fly", "Blind"}
    return (
        int(step.plane_square == TEMPLES[temple][-1]),
        int(healthy),
        s.hp - 12 * distance,
    )


def progress(step, target=None):
    """Reward controlled crossings. Fire's portal can be on either side."""
    status = step.status
    if status and status.area == "Astral Plane":
        return max(astral_score(step, temple) for temple in TEMPLES)
    if status and status.area == "Water":
        if status.hp <= 0 or not recovery.stable(status):
            return (0, 0, 0)
        x = step.plane_square[0] if step.plane_square else 0
        # Preserve a health floor. Above it prefer crossing the map over
        # waiting for full health in the starting bubble.
        if status.hp * 4 < status.hpmax:
            return (0, 1, status.hp)
        return (
            2 if step.portal else 1,
            int(fit(status)),
            min(x, 60) // 3 * 6 + status.hp,
        )
    if status and status.area == "Fire" and step.plane_square and status.hp > 0:
        x, y = step.plane_square
        if set(status.conditions) - {"Lev", "Fly"} or status.hp < status.hpmax // 5:
            return (0, 0, 0)
        if target:
            gain = 80 - max(abs(target[0] - x), abs(target[1] - y))
        else:
            # Reward leaving the SE arrival zone in either direction.
            gain = max(0, 69 - x, 15 - y)
        return (2 if step.portal else 1, int(bool(target)), gain // 3)
    if not status or status.area not in screens.PLANES or not fit(status):
        return (0, 0, 0)
    air = status.area == "Air"
    controlled = bool(set(status.conditions) & {"Lev", "Fly"})
    x = step.plane_square[0] if step.plane_square else 0
    distance = min(x, 57 if air else 51) if status.area in ("Air", "Water") else 0
    return (2 if step.portal else 1, int(not air or controlled), distance // 5)


def observation(step):
    """Encode static evidence only. Water's bubble can carry the portal away."""
    s = step.status
    if (
        not s
        or s.area not in screens.PLANES
        or s.area == "Water"
        or set(s.conditions) & {"Blind", "Hallu"}
    ):
        return
    if s.area in ("Earth", "Air"):
        traps = {m for m in step.messages if m.startswith("Detected trap at ")}
        if len(traps) == 1:
            x, y = map(int, re.findall(r"\d+", traps.pop()))
            return f"portal {x} {y}"
    if step.portal:
        return "portal %d %d" % step.portal
    if not step.plane_square:
        return
    message = " ".join(step.messages)
    if s.area == "Astral Plane":
        if step.command == "look" and (altar := ALTAR.search(message)):
            return altar[1].lower() + " %d %d" % step.plane_square
    elif heat := HEAT.search(message):
        return heat[1].lower().replace(" ", "-") + " %d %d" % step.plane_square


def water_sighting(step):
    """A moving trap observed at this turn, never a static portal."""
    s = step.status
    if not s or s.area != "Water" or set(s.conditions) & {"Blind", "Hallu"}:
        return
    traps = {
        tuple(map(int, m.groups()))
        for line in step.messages
        if (m := re.fullmatch(r"Detected trap at \((\d+),(\d+)\)", line))
    }
    if step.portal:
        traps = {step.portal}
    if len(traps) == 1:
        x, y = traps.pop()
        if 0 <= x < screens.COLS and y in screens.MAP_ROWS:
            return f"drift-{s.turn} {x} {y}"


def water_guide(screen, hero, lane, clues, verified=None):
    """Use historical sightings for bearings and live air for a single step."""
    now = screen.status.turn
    sightings = []
    for key in clues:
        match = re.fullmatch(r"drift-(\d+) (\d+) (\d+)", key)
        if match:
            sightings.append(tuple(map(int, match.groups())))
    recent = sorted(sightings, key=lambda item: abs(item[0] - now))[:3]
    hint = f"Water {hero} T{now}. "
    if recent:
        hint += (
            "Moving trap sightings on this layout (turn,x,y) "
            + str(recent)
            + ". Recheck live. "
        )
    if not recovery.stable(screen.status) or screen.mode != screens.MAP:
        return hint + "Restore vision and control before moving."
    if verified and verified in screen.find("^"):
        direction = tasks.direction_to(hero, verified)
        if direction:
            return hint + f"Verified adjacent portal {verified}. Move {direction} now."
        hint += f"Verified portal {verified} on this screen. Approach in air. "
    elif screen.find("^"):
        return (
            hint
            + f"Glance at {screen.find('^')[:4]} now. Step onto a verified portal before it drifts."
        )
    x, y = hero
    if not verified and x >= 35:
        hint += "Reacquire the portal now. Check Amulet warmth. "
        if not recent or abs(recent[0][0] - now) > 8:
            hint += "Only the scout should try Orb ^ and rewind a misfire. "
    elif not verified:
        hint += (
            "Cross EAST toward the center (x 35–44) before spending detection charges. "
        )
    # A sibling or an earlier turn can suggest a sector, never a safe landing.
    goal = (70, LANES[lane])
    if verified:
        goal = verified
    elif recent and abs(recent[0][0] - now) <= 8:
        goal = recent[0][1:]
    first = {hero: None}
    queue = deque([hero])
    while queue:
        point = queue.popleft()
        for q in tasks.neighbors(point):
            if (
                q in first
                or q[0] >= len(screen.rows[q[1]])
                or tasks.at(screen, q) not in (" ", ".")
            ):
                continue
            first[q] = first[point] or tasks.direction_to(hero, q)
            queue.append(q)
    best = min(first, key=lambda p: (abs(p[0] - goal[0]), abs(p[1] - goal[1])))
    if first[best]:
        return (
            hint
            + f"Connected air toward {best}. Try {first[best]} once if clear, then recheck the bubble."
        )
    return (
        hint
        + "No better connected air. Ride the bubble and reassess after one safe turn. Never step into water."
    )


def targets(area, clues):
    """Intersect positive Amulet readings. Silence gives no information."""
    if area == "Water":
        return []
    points = None
    for clue in clues:
        label, x, y = clue.split()
        x, y = int(x), int(y)
        if label == "portal":
            return [(x, y)]
        if label == "fire":
            continue
        low, high = RADII[label.replace("-", " ")]
        if points is None:
            points = {
                (i, j)
                for i in range(56 if area == "Air" else 0, 79)
                for j in screens.MAP_ROWS
            }
        points = {p for p in points if low <= (p[0] - x) ** 2 + (p[1] - y) ** 2 <= high}
    return sorted((x, y) for x, y in points or () if f"fire {x} {y}" not in clues)


def guide(screen, steps, lane, clues):
    """Give the controller branch-specific equipment and a concrete search lane."""
    s = screen.status
    area = s.area
    _, items = kit.latest(steps)
    if not area and s.dlvl == 1:
        if not kit.returning(steps):
            return ""
        supplies = []
        spent = kit.spent_wands(steps)
        for label, pattern in (
            ("dig", "pick-axe|mattock|wand of digging"),
            ("flight", "levitation|flying"),
            ("fire", "fire resistance|red dragon"),
            ("heal", "healing"),
            ("speed", "speed"),
            ("detect", "gold detection|Orb of Fate|crystal ball"),
        ):
            letters = [
                m[1]
                for row in items or ()
                if (m := kit.ENTRY.match(row))
                and m[1] not in spent
                and re.search(pattern, m[2])
            ]
            supplies.append(label + "=" + ("".join(letters) or "unverified"))
        return (
            "Before leaving check intrinsics, charges and worn gear. Inventory candidates "
            + ", ".join(supplies)
            + ". Verify genuine Amulet with fresh inventory."
        )
    if area not in screens.PLANES:
        return ""
    if area == "Astral Plane":
        goal = {"north": "west", "center": "center", "south": "east"}[lane]
        hero = tasks.hero_of(screen)
        if not hero:
            return "Recheck hero position on Astral."
        for temple, route in TEMPLES.items():
            if hero == route[-1]:
                return (
                    "Private trials auto-offer here and rewind a mismatch. For manual offers, if blind and levitating, land first by removing the levitation ring. "
                    "Use inventory then look to feel the altar. Offer the genuine Amulet alone ONLY "
                    "on an explicit alignment match. Rewind mismatch."
                )
        next_point, _ = astral_route(hero, goal)
        wand = astral_wand(steps)
        attack = (
            f"Death wand {wand[0]} has {wand[1]} recorded zaps since pickup, charges unknown. "
            "Reserve a shot for a dragon at the inner door or Pestilence/Famine. "
            "Check the line and fire at the adjacent blocker, then advance immediately. "
            if wand
            else "After a kill enter the cleared square and check loot. Pick up death or teleport wands, healing, conflict, free action or life saving. "
        )
        return (
            f"Astral {goal} from {hero}. Next waypoint {next_point}. Route {TEMPLES[goal]}. "
            f"Altar evidence {list(clues)}. Use live openings through the lower hall. "
            f"{attack}Teleport ordinary blockers only with a clear line away from Riders and corpses. "
            "Avoid repeating a probe. Use its result to fight or bypass. Do not fire at reflectors or through peaceful priests. "
            "If a peaceful priest blocks the lane, wait once and recheck. "
            "If opening exposes you to paralysis or Death, rewind before opening, "
            "wait once behind the door or step back to draw the blocker out. "
            "When a purple worm digests you, zap digging inside, then finish the wounded worm. "
            "Inside a shrine bypass the high priest diagonally and step back onto the altar axis. "
            "Keep attacking a blocking hostile until it falls, "
            "then take the square before it fills. Use digging on closed doors only. "
            "Avoid Death and bypass Riders when clear. Do not retreat for routine damage. "
            "Private trials auto-offer at the altar. Otherwise use inventory, look, then offer alone on a match."
        )
    hero = tasks.hero_of(screen)
    if not hero:
        return "Locate the hero before moving."
    if area == "Water":
        # Only the current branch's last glance can authorize crossing.
        last = steps[-1] if steps else None
        verified = (
            last.portal
            if last
            and last.status
            and last.status.turn == s.turn
            and last.status.area == area
            and last.portal in screen.find("^")
            else None
        )
        return water_guide(screen, hero, lane, clues, verified)
    points = targets(area, clues)
    if points and any(c.startswith("portal ") for c in clues):
        target = points[0]
        advice = f"Portal target {target} on this map, hero {hero}. "
        if area == "Air":
            return advice + air_order(hero, target, lane, s)
        return advice + "Go directly there, verify and cross. Avoid optional fights."
    else:
        advice = f"From {hero}. "
    if points and not any(c.startswith("portal ") for c in clues):
        points.sort(key=lambda p: max(abs(p[0] - hero[0]), abs(p[1] - hero[1])))
        return f"From {hero}, portal candidates {len(points)}, nearest {points[:5]}. Verify ^ with glance. Cross the portal."
    if area == "Fire":
        ruled = sum(c.startswith("fire ") for c in clues)
        return (
            advice
            + f"{ruled} fire traps excluded on this layout. Keep the real Amulet worn."
        )
    if screen.find("^"):
        return f"Check visible ^ at {screen.find('^')[:6]} with glance. Enter only a verified portal."
    if area == "Air":
        if not set(s.conditions) & {"Lev", "Fly"}:
            return (
                advice
                + "Restore controlled movement FIRST. Check ring of levitation. "
                + str(kit.ring_access(items))
            )
        if hero[0] < 56:
            direction = (
                "u" if hero[1] > LANES[lane] else "n" if hero[1] < LANES[lane] else "l"
            )
            return (
                advice
                + f"Controlled. Head EAST toward row {LANES[lane]}, try move {direction} if clear. Blank air is traversable. Use tactical act strings of 4-8 individual moves. Dodge the Wizard, avoid melee. Rewind an engulfment and change lane."
            )
    return (
        advice
        + f"Search {lane} sector. Wear the real Amulet for warmth clues if safe. Try apply Orb of Fate with text ^ on a disposable attempt. Rewind failure and vary timing."
    )


def air_distance(step, target):
    """Minimum eight-direction moves to a known exit, or an eastward estimate."""
    x, y = step.plane_square
    return max(abs(target[0] - x), abs(target[1] - y)) if target else 79 - x


def air_candidate(step):
    """Blindness alone need not stop a controlled crossing to a known point."""
    s = step.status
    return bool(
        s
        and s.area == "Air"
        and step.plane_square
        and s.hp * 3 >= s.hpmax > 0
        and s.hunger in ("", "Satiated")
        and set(s.conditions) & {"Lev", "Fly"}
        and not set(s.conditions) - {"Blind", "Lev", "Fly"}
    )


def air_milestone(before, step, target):
    """Save viable crossings in bands, including closer injured approaches."""
    if not air_candidate(step) or (not target and not fit(step.status)):
        return ""
    distance = air_distance(step, target)
    width = 1 if distance < 5 else 4
    if (
        air_candidate(before)
        and air_distance(before, target) // width <= distance // width
    ):
        return ""
    return (
        f"Air {distance//width*width} moves remaining"
        if target
        else f"Air east {step.plane_square[0]//4*4}"
    )


def air_order(hero, target, lane, status):
    """Merge the three approaches near the exit. Give movement, not travel keys."""
    x, y = hero
    dx, dy = target[0] - x, target[1] - y
    distance = max(abs(dx), abs(dy))
    if not distance:
        return "Check the portal underfoot and confirm the Plane."
    if not set(status.conditions) & {"Lev", "Fly"}:
        return "Restore levitation or flight before moving. Verify the ring letter from inventory."
    aim = target[1] + {"north": -1, "center": 0, "south": 1}[lane] * min(
        5, max(0, abs(dx) - 10) // 3
    )
    aim = max(1, min(21, aim))
    if abs(dy) >= abs(dx):
        aim = target[1]
    direction = ("yku", "h.l", "bjn")[(aim > y) - (aim < y) + 1][
        (dx > 0) - (dx < 0) + 1
    ]
    caution = ""
    if "Blind" in status.conditions:
        caution = "Blind but controlled. Use coordinates. Do not wait for sight or use travel. "
    return f"{caution}Exit {distance} moves away. Try move {direction} toward row {aim}. Use short tactical strings of individual moves through open air. If blocked or engulfed change angle or rewind. Avoid fights. Recheck HP after damage."


def recoil_risk(screen, orders, clues):
    """Check recoil against the live origin before a throw on the Planes."""
    if not screen.status or screen.status.area not in screens.PLANES:
        return False
    for i, order in enumerate(orders):
        if order["command"] not in ("throw", "fire"):
            continue
        hero = tasks.hero_of(screen)
        direction = tasks.STEPS.get(order.get("direction"))
        # A moving bubble invalidates prior coordinates. Never launch
        # blindly or after earlier commands could have moved the hero.
        if i or not hero or not direction or screen.status.area == "Water":
            return True
        target = portal_target(clues)
        candidates = [target] if target else screen.find("^")
        for x, y in candidates:
            dx, dy = hero[0] - x, hero[1] - y
            distance = max(abs(dx), abs(dy))
            if (dx, dy) == (direction[0] * distance, direction[1] * distance):
                return True
    return False


def orb_theft(steps, first):
    """Find the last intact entry before a confirmed theft, including wrapped text."""
    for index in range(first, len(steps)):
        step = steps[index]
        if not step.status or step.status.area not in screens.PLANES:
            continue
        if re.search(
            r"\b(?:steals?|stole)\b[^.!?]*\bOrb of Fate\b",
            " ".join(step.messages),
            re.I,
        ):
            return index
    return None


def portal_target(clues):
    for clue in clues:
        if clue.startswith("portal "):
            _, x, y = clue.split()
            return int(x), int(y)
