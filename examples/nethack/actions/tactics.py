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

"""Decisions based only on evidence in the current timeline."""

from collections import deque
import re

from . import kit, library, tasks, screen as screens


CALL = re.compile(
    r"telepathic message from the Norn|your help is urgently needed", re.I
)
UP_LADDER = re.compile(r"\b(?:climb|float) up the ladder\b", re.I)
PORTAL = re.compile(r"\btrap \(magic portal\)", re.I)
RELICS = {"Bell of Opening", "Orb of Fate"}


SURTUR = re.compile(
    r"\b(?:you (?:kill|destroy|defeat) Lord Surtur|Lord Surtur (?:dies|is killed))\b",
    re.I,
)


def defeated(step):
    return any(SURTUR.search(message) for message in step.messages)


def portal_square(done):
    """Resolve a verified glance only when the cursor target is unambiguous."""
    if done.command != "glance" or not PORTAL.search(" ".join(done.messages)):
        return None
    hero = tasks.hero_of(done.screen)
    position = done.args.get("position", "")
    if hero and position:
        for square in done.screen.find("^"):
            if library.picked(position).lstrip("@") == library.position_of(
                *square, hero
            ).lstrip("@"):
                return square
    return None


def quest_lead(steps):
    """A call or verified portal on this level survives inventory and context resets."""
    if not steps or not (status := steps[-1].status) or not status.dlvl:
        return None
    for step in reversed(steps):
        if step.status and step.status.dlvl != status.dlvl:
            break
        if step.portal or any(CALL.search(m) for m in step.messages):
            if RELICS <= kit.evidence(kit.latest(steps)[1])[1]:
                break
            return step
    return None


def inventory_names(items, identified):
    """Match randomized appearances only to the same type in this inventory."""
    for row in items or ():
        letter, sep, name = row.partition(" - ")
        if not sep:
            continue
        name = re.split(r" named | called ", name)[0]
        if known := re.search(
            r"\b(ring|wand|potion|scroll)s? of (teleportation|conflict|scare monster|gain level)\b",
            name,
        ):
            yield letter, f"{known[1]} of {known[2]}", row
            continue
        for appearance, identity in identified.items():
            kind = identity.split(" of ")[0]
            if kind not in {"ring", "wand", "potion", "scroll", "amulet"}:
                continue
            if kind == "scroll":
                pattern = rf"\bscrolls? labeled {re.escape(appearance)}\b"
            else:
                base = appearance.removesuffix(" " + kind)
                pattern = rf"\b{re.escape(base)} {kind}s?\b"
            if re.search(pattern, name, re.I):
                yield letter, identity, row
                break


def inventory_hints(items, identified):
    matches = [
        f"{letter} = {identity}"
        for letter, identity, row in inventory_names(items, identified)
        if identity not in row
    ]
    if not matches:
        return ""
    return "Shared identifications for this inventory (verify before use) " + ", ".join(
        matches
    )


def book_diversion(steps):
    """Return the Book letter only with fresh inventory and a completed invocation."""
    age, items = kit.latest(steps)
    leaf = steps[-1]
    status = leaf.status
    if (
        not items
        or not status
        or status.area
        or leaf.asmodeus < 6
        or status.hp * 2 < status.hpmax
        or status.hunger not in ("", "Satiated")
        or set(status.conditions) - {"Lev"}
        or not kit.returning(steps)
    ):
        return ""
    for row in items:
        if not (
            match := re.fullmatch(
                r"([a-zA-Z]) - (?:the |an? )?(?:(?:un)?cursed )?Book of the Dead", row
            )
        ):
            continue
        if not any(
            s.command == "read"
            and landmark(s.command, s.messages, s.status) == "invocation"
            for s in reversed(steps)
        ):
            return ""
        return match[1] if not age else ""
    return ""


def escape_plan(steps, identified):
    """Use shared names but derive each action from the local pack and floor."""
    status = steps[-1].status
    _, items = kit.latest(steps)
    if not items or not status or status.area:
        return ""
    carried = kit.evidence(items)[1]
    if "Amulet of Yendor" not in carried:
        if status.dlvl >= 35 and "Book of the Dead" not in carried:
            return (
                "Before waking the Wizard, map the upstairs and clear shortcuts on the return path. "
                "Stock monster teleportation, conflict, remove curse, healing, food and a "
                "cursed gain level for a blocked lair. Save digging charges for the climb."
            )
        return ""
    if status.dlvl <= 1:
        return ""
    lair = steps[-1].asmodeus
    plan = [
        "Open one lane, then move immediately. Avoid trading blows with every summon."
    ]
    if lair:
        plan.append(
            "No self-teleport here. A teleportation wand can still move blockers."
        )
    spent = kit.spent_wands(steps)
    wanted = {
        "wand of teleportation",
        "ring of conflict",
        "scroll of scare monster",
        "potion of gain level",
    }
    for letter, name, row in inventory_names(items, identified):
        if letter not in spent:
            wanted.discard(name)
        if name == "wand of teleportation" and letter not in spent:
            plan.append(
                f"Zap {letter} along the blocked lane, then advance. Avoid Riders."
            )
        elif name == "ring of conflict":
            if kit.WORN.search(row):
                plan.append(
                    "Conflict active. Slip past fighting monsters and watch hunger."
                )
            else:
                plan.append(
                    f"Consider conflict {letter} after checking curses, gloves, ring slots and allies."
                )
        elif name == "scroll of scare monster":
            plan.append(
                f"Drop scare monster {letter} on dry ground for cover. Ranged spells still reach you."
            )
        elif name == "potion of gain level" and re.search(r"\bcursed\b", row):
            plan.append(
                f"Quaff cursed gain level {letter} to bypass a blocked floor. Verify landing."
            )
        elif (
            name == "ring of teleportation"
            and kit.WORN.search(row)
            and not lair
            and status.xl >= 12
            and status.pw >= 30
            and status.hunger in ("", "Satiated")
        ):
            plan.append(
                "On a teleportable floor, use teleport to escape a crowd (30 Pw, 100 nutrition). "
                "Only with verified teleport control target visible upstairs. Otherwise expect a random landing. "
                "The Amulet can block it. Check the result before retrying."
            )
    targets = [
        f"{appearance} = {kind}"
        for appearance, kind in identified.items()
        if kind in wanted
    ]
    if targets:
        plan.append(
            "Look for these on the route, verify identity and curse status before use: "
            + ", ".join(targets)
        )
    return " ".join(plan)


def wish_amulet(steps, items):
    """Match an unidentified wish result to the same branch's current inventory."""
    candidates = {
        row.split(" (", 1)[0]: row
        for row in items or ()
        if "amulet" in row and " of " not in row
    }
    if not candidates:
        return None
    for step in reversed(steps):
        if any("amulet of life saving" in wish.lower() for wish in step.wished):
            for message in step.messages:
                item = candidates.get(message.rstrip("."))
                if item:
                    return item
    return None


def advice(screen, steps):
    """Give the provider the current objective and executable map coordinates."""
    status = screen.status
    if not status or not steps:
        return []
    hints = []
    hero = tasks.hero_of(screen)
    if hero:
        hints.append(f"Hero at {hero} (column, row).")
    age, items = kit.latest(steps)
    equipped, carried = kit.evidence(items)
    if "Amulet of Yendor" in carried:
        return hints
    if candidate := wish_amulet(steps, items):
        hints.append(
            f"Life-saving wish produced {candidate}. Verify the amulet and wear it if safe. Skip duplicate wishes."
        )
    if "Orb of Fate" in carried:
        hints.append(
            "Keep the Orb of Fate in open inventory. It halves physical and spell damage while carried outside a bag."
        )
    if status.area.startswith("Home "):
        if "Orb of Fate" not in carried:
            hints.append(
                "Recover the Orb of Fate for half physical and half spell damage while carried in open inventory."
            )
        slain = any(
            defeated(s)
            for s in reversed(steps)
            if s.status and s.status.area == status.area
        )
        if not slain and not RELICS & carried and status.area != "Home 1":
            hints.append(
                "Lord Surtur takes extra damage from cold. Prefer magical cold if available, such as a charged wand of cold with a clear shot."
            )
        hints.append(
            "Before crossing lava, verify active levitation from the worn ring or attributes. Stop after puton and check the result. Stay on land if uncertain. Near lava, use the fight command to avoid stepping forward when a giant moves."
        )
        if RELICS <= carried:
            hints.append(
                "Bell and Orb confirmed. Return up the Quest stairs, speak to the Norn and exit via the portal."
            )
        elif "Bell of Opening" in carried or "Orb of Fate" in carried:
            missing = ", ".join(sorted(RELICS - carried))
            hints.append(
                f"Recover {missing} before leaving. Inspect the floor and pickup menu, then verify inventory."
            )
        elif slain:
            hints.append(
                "Surtur is dead on this path. Inspect his last square and nearby piles. Recover the Bell and Orb and check inventory before leaving."
            )
        elif status.area == "Home 6" or any(
            "rock palisade" in m for step in steps[-30:] for m in step.messages
        ):
            hints.append(
                "Quest goal. Find Lord Surtur inside the palisade. Verify fire resistance. Scout a safe crossing, preserve an escape route, and remove levitation on safe ground to pick up the Bell and Orb. Distinguish the named Orb of Fate from a plain crystal ball."
            )
        elif status.area == "Home 1":
            hints.append(
                "Reach the central hall, open its door and chat with the Norn. Avoid peaceful warriors. Verify permission by descending."
            )
        else:
            hints.append(
                "Seek the Quest stairs. Check fire resistance before Lord Surtur. After defeating him recover both the Bell and Orb, then verify inventory."
            )
        if status.hunger:
            hints.append(
                "Resolve hunger first. Finish interrupted meals only when safe. A strength gain does not confirm fire resistance."
            )
    elif lead := quest_lead(steps):
        if lead.portal:
            hints.append(
                f"Confirmed portal at {lead.portal} on this branch. Travel toward it, then step onto it. If blocked, use short waypoints or dig horizontally through rock."
            )
            if hero:
                hints.append(
                    f"Travel position {library.position_of(*lead.portal, hero)!r}."
                )
        else:
            hints.append(
                "The Norn called here. Stay on this level. Apply a charged crystal ball with text '^' or zap secret door detection. Glance at traps to identify the magic portal."
            )
            if hero:
                for square in screen.find("^")[:8]:
                    hints.append(
                        f"Glance at {square} with position {library.position_of(*square, hero)!r}."
                    )
    elif (
        not status.area
        and status.dlvl
        and not RELICS <= carried
        and "Amulet of Yendor" not in carried
    ):
        if status.xl < 5:
            hints.append(
                "Secure food and armor, keep the pet close and gain XL 5 before seeking Excalibur."
            )
        elif status.xl < 14:
            hints.append(
                "Build defenses and XL. Consider Minetown for supplies and Sokoban for reflection or storage. Mark the Quest portal."
            )
        else:
            hints.append(
                "Prioritize the Quest portal. Check alignment and visit the Norn for admission before pushing deeper."
            )
    if steps[-1].wished or (age and any(s.wished for s in steps[-age:])):
        hints.append(
            "Check the actual wish result and quantity in inventory. Verify what is worn and look for a surviving throne."
        )
    if (
        items
        and {"reflection", "magic resistance"} <= equipped
        and status.xl < 14
        and "Amulet of Yendor" not in carried
    ):
        hints.append(
            "For a safe throne wish request 3 blessed potions of gain level. Drink one at a time and verify XL after each."
        )
    return hints


def targeted(screen, orders):
    """Translate absolute coordinates only for the screen they came from."""
    if len(orders) != 1 or orders[0]["command"] not in ("travel", "glance", "teleport"):
        raise ValueError(
            "Use target only with a single travel, controlled teleport or glance."
        )
    order = orders[0].copy()
    column, row = order.pop("target")
    if "position" in order or not 1 <= column <= 79 or row not in screens.MAP_ROWS:
        raise ValueError("Use one in-map target and omit position.")
    hero = tasks.hero_of(screen)
    if hero is None:
        raise ValueError(
            "Hero location ambiguous. Use explicit position keys or short moves."
        )
    order["position"] = library.position_of(column, row, hero)
    return [order]


def at_castle(status, depth):
    """The overview fixes the Castle floor for this game, including sibling forks."""
    return bool(status and depth and not status.area and status.dlvl == depth)


def castle_room(square):
    """Approximate regions on the 3.6 Castle. Never infer contents from position."""
    x, y = square
    if 10 <= x <= 14 or 64 <= x <= 68:
        side = "west" if x < 40 else "east"
        if y in (6, 7):
            return "north" + side + " tower"
        if y in (17, 18):
            return "south" + side + " tower"
    if 16 <= x <= 62:
        if y == 7:
            return "north gallery"
        if y == 17:
            return "south gallery"
        if 9 <= y <= 15 and 35 <= x <= 45:
            return "throne room"
        if y == 12:
            return "east hall" if x > 45 else "west hall"
    return ""


def castle_stage(screen, depth):
    """Horizontal landmarks on the unmirrored NetHack 3.6 Castle map.

    A column measures eastward approach only. It cannot prove entry or loot.
    Avoid guessing which @ is the hero among soldiers.
    """
    if screen.mode != screens.MAP or not at_castle(screen.status, depth):
        return 0
    hero = tasks.hero_of(screen)
    if not hero:
        return 0
    if castle_room(hero).endswith(" tower"):
        return 5
    return 1 + sum(hero[0] >= x for x in (11, 16, 24))


def digging_item(items, tool):
    """Use an actual item letter, ignoring user-assigned names."""
    for row in items or ():
        letter, sep, name = row.partition(" - ")
        if sep and tool in re.split(r" named | called ", name)[0]:
            return letter
    return None


def digs_down(orders, items):
    """Distinguish downward digging from unrelated directional commands."""
    for order in orders:
        if order.get("direction") != ">" or not order.get("item"):
            continue
        for command, tool in (
            ("apply", "pick-axe"),
            ("apply", "dwarvish mattock"),
            ("zap", "wand of digging"),
        ):
            if order["command"] == command and order["item"] == digging_item(
                items, tool
            ):
                return True
    return False


def castle_advice(screen, items):
    """Choose the next objective using only this branch's map and inventory."""
    hints = [
        "CASTLE. No downstairs. Do not dig down or run descend. Use task castle inside, advance to reach the interior. Use route for clear lanes."
    ]
    if "wand of wishing" in kit.evidence(items)[1]:
        hints.append(
            "Wand of wishing in last inventory. Confirm charges and kit before wishing. "
            "Seek the eastern central corridor, glance at ^ to verify a trap door to the Valley. "
            "Land only on dry ground, then step onto the verified trap door when ready."
        )
        return hints
    hero = tasks.hero_of(screen)
    if hero in tasks.TOWERS.values():
        hints.append(
            "On a tower target. Check look and shared sightings. If empty, choose another tower. "
            "If a chest is here, stay and loot it. Land first. Unlock with a key or use force with yes=true and a suitable wielded blade. "
            "Avoid wielding cursed gear. Use loot with yes=true, verify the new wand in inventory and test it before leaving."
        )
        return hints
    if hero and hero[0] < 12 and hero not in tasks.CASTLE_FLOOR:
        wand = digging_item(items, "wand of digging")
        if wand:
            hints.append(
                f"Fast route if charged: zap item {wand} direction l (east) through the maze, then follow the tunnel."
            )
        hints.append(
            "West maze. Aim east toward the middle row (about 11). "
            "On dry land apply the pick-axe direction l through maze walls toward the moat. "
            "Continue interrupted digging, then wield Excalibur again. Castle walls resist digging."
        )
    if "Lev" in screen.status.conditions:
        hints.append(
            "Levitation active. Keep it over water. Land on verified dry floor before looting."
        )
    else:
        hints.append(
            "Before crossing water put on the levitation ring and verify Lev. Watch for eels."
        )
    hints.append(
        "Open the west drawbridge from a safe distance with opening, striking or the known passtune. "
        "Stay clear of the bridge and gate. If blocked, levitate around the outside to the east door. "
        "Keep Lev over the east hall trap doors. Fight from doorways."
    )
    hints.append(
        "Use task castle limit 64 to search corner towers via (40,8) or (40,16). If carrying object detection, locate the target first. At the east entry keep Lev through the trap corridor, search for the secret door at (46,12). "
        "Ignore the throne chest. "
        "Glance at possible chests, look on the chest square, unlock with a key or wield a spare dagger and force the lock, then loot and verify inventory. "
        "Identify any unknown wand from this chest before leaving. Record the tower checked in the action reason."
    )
    if hero:
        for square in screen.find("(")[:4]:
            hints.append(
                f"Glance at possible tool or chest with target {list(square)}."
            )
    return hints


def vlad_floor(steps):
    """Count tower floors from the confirmed entrance, independent of Dlvl."""
    if not steps or not (status := steps[-1].status) or not 31 <= status.dlvl <= 41:
        return 0
    # Walk back through adjacent ladder transitions only. A staircase out,
    # level teleport or unrelated arrival breaks the chain.
    depth = status.dlvl
    ladder = False
    for step in reversed(steps):
        if not step.status:
            continue
        if step.status.dlvl != depth:
            if not ladder or abs(step.status.dlvl - depth) != 1:
                break
            depth = step.status.dlvl
            ladder = False
        if step.command == "up" and "The heat and smoke are gone." in step.messages:
            floor = 1 + depth - status.dlvl
            return floor if 1 <= floor <= 3 else 0
        if any(
            UP_LADDER.search(m) or "climb down the ladder" in m for m in step.messages
        ):
            ladder = True
    return 0


def asmodeus_stage(screen, previous=None):
    """Recognize the fixed audience chamber, then track the route on this floor."""
    s = screen.status
    if not s or s.area or not 28 <= s.dlvl <= 36:
        return 0
    prior = (
        previous.asmodeus
        if previous
        and previous.status
        and not previous.status.area
        and previous.status.dlvl == s.dlvl
        else 0
    )
    if screen.mode != screens.MAP or "Hallu" in s.conditions:
        return prior

    def at(x, y):
        return tasks.at(screen, (x, y))

    hero = tasks.hero_of(screen)
    if not prior:
        walls = sum(at(x, y) == "|" for x in (20, 30) for y in range(10, 15))
        borders = sum(at(x, y) == "-" for y in (9, 15) for x in range(21, 30))
        if at(27, 13) not in (">", "@") or walls < 3 or borders < 4:
            return 0
    if not hero:
        return prior or 1
    x, y = hero
    if x < 14 or x > 66 or y < 6 or y > 17 or (x >= 35 and not 10 <= y <= 14):
        # The long hall exits east. Only reward westward movement outside
        # the fixed core, never a shortcut back through the audience room.
        if x < 14:
            return 10
        if x <= 34:
            return 9
        if x <= 50:
            return 8
        if x <= 65:
            return 7
        return 6
    if (x, y) in ((32, 10), (32, 14)) or (x >= 31 and 11 <= y <= 13):
        return 5
    if x >= 28 and y <= 9:
        return 4
    if (
        y <= 8
        or (x, y) == (17, 16)
        or (x <= 16 and y >= 10)
        or (y == 10 and x <= 19)
        or (x == 18 and y == 9)
    ):
        return 3
    if x <= 20 or y == 16:
        return 2
    return 1


LAIR_ROUTE = {
    1: "Ignore the east wall. Get to (21,12), avoiding the fire trap at (22,12). Search west for the secret door at (20,12), open it and move west.",
    2: "From (19,12) go south to (19,16), then west to (18,16). Search west for the secret door at (17,16) and enter the west corridor.",
    3: "From (17,16) step west, follow columns 15–16 north to row 10. Go east to (18,10), open north at (18,9). In the upper room avoid the pit at (19,8) via row 7. Go to (27,8), search east for the secret door at (28,8).",
    4: "Cross (28,8) east. Reach (32,9) or (33,9) beside the door at (32,10). Chop a locked door with a pick-axe even while levitating. Never kick while levitating. After the breach re-wield Excalibur if possible, clear the doorway and enter from (32,9).",
    5: "Cross the long hall east to (65,12), open the far east door (66,12) and enter the maze.",
    6: "Outside the fortress, circle west around the undiggable core. Cut horizontal shortcuts only in the outer maze. Upstairs are in the far west, columns 0–5.",
}


def door_chop(screen, steps):
    """Aim a carried pick at the closed hall door, including from a diagonal."""
    if not steps or screen.mode != screens.MAP or not screen.status:
        return None
    door = (32, 10)
    if (
        steps[-1].asmodeus != 4
        or asmodeus_stage(screen, steps[-1]) != 4
        or tasks.at(screen, door) != "+"
        or set(screen.status.conditions) - {"Lev"}
    ):
        return None
    hero = tasks.hero_of(screen)
    if not hero or hero[1] != 9:
        return None
    direction = tasks.direction_to(hero, door)
    if not direction or not kit.returning(steps):
        return None
    _, items = kit.latest(steps)
    for row in items:
        entry = kit.ENTRY.match(row)
        if entry and re.search(
            r"\bpick-axe\b", entry[2].split(" named ")[0].split(" called ")[0]
        ):
            if re.search(r"\bcursed\b", row) and not kit.WORN.search(row):
                continue
            return dict(command="apply", item=entry[1], direction=direction)
    return None


def maze_route(screen):
    """Return progress from the east door and directions to a western passage.

    Trace the maze from its entrance, so a temporary eastward turn still
    counts. Objects, warnings and monsters reveal passage geometry only.
    The caller must check every move against the current screen.
    """
    hero = tasks.hero_of(screen)
    if not hero or hero[0] < 14:
        return 0, ""
    # Past the exit, the old entrance can disappear from the map. Replan
    # from here and measure columns gained instead of distance from it.
    outside = hero[0] < 66
    entrance = hero if outside else (67, 12)
    # Maze cells are on even coordinates, joined by orthogonal passages.
    # A single gap in remembered terrain can inform the plan, never a move.
    mapped = tasks.WALKABLE | set("@012345")
    paths = {entrance: ""}
    queue = deque([entrance])
    edges = []
    while queue:
        x, y = here = queue.popleft()
        for direction, (dx, dy) in tasks.ORTHOGONAL.items():
            a, b = target = x + dx, y + dy
            if target in paths or not (2 <= a <= 76 and 2 <= b <= 20):
                continue
            if 14 <= a <= 66 and 6 <= b <= 17 and (a < 35 or 10 <= b <= 14):
                continue
            glyph = tasks.at(screen, target)
            if a % 2 and b % 2 and target != hero:
                continue
            if glyph == " ":
                # Only bridge a single obscured cell with known terrain
                # beyond it. A missing corridor also needs both side walls.
                if a % 2 or b % 2:
                    bridge = (
                        tasks.at(screen, (a + dx, b + dy)) in mapped
                        and tasks.at(screen, (a + dy, b + dx)) in tasks.WALLS
                        and tasks.at(screen, (a - dy, b - dx)) in tasks.WALLS
                    )
                else:
                    bridge = any(
                        (a + i, b + j) != here
                        and tasks.at(screen, (a + i, b + j)) in mapped
                        for i, j in tasks.ORTHOGONAL.values()
                    )
                if not bridge:
                    edges.append(here)
                    continue
            if glyph in mapped or glyph == " ":
                paths[target] = paths[here] + direction
                queue.append(target)
    if outside:
        goal = min(paths, key=lambda p: (p[0], len(paths[p])))
        return 66 - hero[0], paths[goal][:32]
    if hero not in paths:
        return 0, ""
    west = [p for p in paths if p[0] <= 65]
    if west:
        goal = min(west, key=lambda p: (p[0], len(paths[p])))
    elif edges:
        goal = max(edges, key=lambda p: len(paths[p]))
    else:
        return 0, ""
    start, end = paths[hero], paths[goal]
    common = 0
    for left, right in zip(start, end):
        if left != right:
            break
        common += 1
    back = start[common:][::-1].translate(str.maketrans("hjkl", "lkjh"))
    return common, (back + end[common:])[:32]


def lair_goal(screen, stage):
    route = LAIR_ROUTE[min(stage, 6)]
    if stage >= 6:
        route += (
            " Leave the east doorway via an open bend north or south. "
            "Stay outside the core. Follow connected passages west past columns "
            "65, 50, 34 and 14. Detour east if needed to turn a corner. "
            "In the west strip explore north and south for <. "
            "Skip unrelated fights. Never spend turns wrestling empty wands."
        )
    if 6 <= stage <= 9 and not screen.find("<"):
        distance, plan = maze_route(screen)
        if plan:
            units = "passage steps" if stage == 6 else "columns west"
            route = (
                f"Outer maze, {distance} {units} from the east exit. "
                f"Follow these bends toward the far west: {plan}. "
                "Use advance for the clear portion. This is a map estimate. "
                "Inspect unknowns, warnings, boulders and monsters before entering. "
                "A turn east or south can be essential. Do not retreat to the hall."
            )
        if stage >= 7:
            route += (
                " At a dead end, probe a dark lane or turn back to the nearest junction. "
                "For a one-wall shortcut to a visible passage outside the fortress, "
                "apply a usable pick-axe repeatedly in the same direction after interruptions. "
                "Stop on breakthrough, danger or refusal. Re-wield your sword. Rewind a weld."
            )
    if stage >= 6 and screen.find("<"):
        route = "Travel to the visible <, verify and climb immediately."
    return (
        "Asmodeus's lair. The fortress walls cannot be dug. "
        + route
        + " Use act with short moves and repeated search count 5 beside secret doors. "
        "While Hungry, advance stops immediately. Eat safe food when available and prioritize food if Weak. "
        "If carrying a confirmed cursed potion of gain level, quaff to skip the fortress."
    )


def return_goal(screen, steps, *, route=""):
    """Prefer visible stairs, then a previous stair landing on this timeline."""
    status = screen.status
    if stage := asmodeus_stage(screen, steps[-1] if steps else None):
        if order := door_chop(screen, steps):
            return (
                f"Asmodeus (32,10) closed. Apply pick-axe {order['item']} direction {order['direction']} now. "
                "Horizontal chopping works while levitating. Repeat the same apply after interruptions "
                "while the door is still + and HP permits. Never kick in Lev or retry an empty wand. "
                "After breakthrough re-wield Excalibur if possible, clear the opening and enter from (32,9)."
            )
        return lair_goal(screen, stage)
    goal = (
        "Amulet return. Verify it and ascend. Reach the upstairs fast. Collect useful supplies on the route. Skip XP and side fights. "
        "Bypass summons, break line of sight or disable a blocker. Fight only to escape or protect the Amulet. "
        "If travel stalls, change waypoint, dig a safe horizontal shortcut or rewind. "
        "Recheck inventory after theft and the level after mysterious force. "
    )
    if not status or status.area or not status.dlvl:
        return goal + "Check the overview for the route back to the main dungeon."
    if status.dlvl == 1:
        return (
            goal
            + "At the surface stairs check inventory then send a separate up with yes=true."
        )
    if route:
        return goal + route
    stairs = screen.find("<")
    if len(stairs) == 1:
        return (
            goal
            + f"Upstairs visible at {stairs[0]}. Travel to < and verify arrival before up."
        )
    if len(stairs) > 1:
        return goal + f"Upstairs at {stairs}. Verify the main route before climbing."
    if square := prior_landing(steps, status.dlvl):
        return (
            goal
            + f"Prior stair landing at {square}. Verify the stairs there before up."
        )
    return goal + "Check underfoot and use mapping or short scouting moves to locate <."


def prior_landing(steps, depth):
    """Find the last ordinary stair landing on this timeline."""
    for i in range(len(steps) - 1, 0, -1):
        step = steps[i]
        if step.command != "down" or not (step.landing or step.tower_square):
            continue
        before, after = steps[i - 1].status, step.status
        if (
            before
            and after
            and not before.area
            and not after.area
            and before.dlvl + 1 == after.dlvl == depth
            and any("descend the stairs" in m for m in step.messages)
        ):
            return step.landing or step.tower_square
    return None


PLANE_GOALS = {
    "Earth": "Dig out of the southeast cavern. Recover a digging wand from the minotaur or pick-axe from the Elvenking if needed. Detect before tunneling.",
    "Air": "Levitate or fly east. The portal to Fire is in the eastern strip (level x 57–78). Evade elementals.",
    "Fire": "Verify fire resistance and levitation or flight. Start southeast. Detect and glance to distinguish the portal from fire traps. Avoid lava.",
    "Water": "Follow air bubbles east. Reacquire the moving portal in the eastern third. Levitation alone cannot keep you safe.",
    "End Game": "Inspect the overview to identify the Plane before moving.",
}


def wizard_floor(steps):
    """Recognize an inward portal crossing and subsequent ladder travel."""
    if not steps or not (status := steps[-1].status) or not 34 <= status.dlvl <= 47:
        return 0
    depth = status.dlvl
    ladder = portal = False
    for step in reversed(steps):
        if not step.status:
            continue
        if step.status.dlvl != depth:
            if portal:
                floor = 1 + depth - status.dlvl
                return floor if step.status.dlvl > depth and 1 <= floor <= 3 else 0
            if not ladder or abs(step.status.dlvl - depth) != 1:
                break
            depth = step.status.dlvl
            ladder = False
        if any("activated a magic portal" in m.lower() for m in step.messages):
            portal = True
        if any(
            UP_LADDER.search(m) or "climb down the ladder" in m for m in step.messages
        ):
            ladder = True
    return 0


HIGH_PRIEST = re.compile(
    r"you (?:kill|destroy) the high priest(?:ess)?\b|the high priest(?:ess)? (?:dies|is killed)",
    re.I,
)


def sanctum_stage(steps):
    """Trust this level only after the ritual and a matching staircase landing."""
    if (
        not steps
        or not (status := steps[-1].status)
        or status.area
        or not 45 <= status.dlvl <= 53
    ):
        return 0
    arrival = None
    defeated = False
    for step in reversed(steps):
        if not step.status:
            continue
        if step.status.dlvl != status.dlvl:
            if not arrival or step.status.dlvl != status.dlvl - 1:
                return 0
            break
        if step.command == "down" and step.tower_square == tasks.SANCTUM_STAIRS:
            arrival = step
        if any(HIGH_PRIEST.search(m) for m in step.messages):
            defeated = True
    else:
        return 0
    invocation = evidence(steps).get("invocation")
    if not invocation or invocation.status.dlvl != status.dlvl - 1:
        return 0
    if defeated and not kit.returning(steps):
        return 11
    return tasks.sanctum_zone(steps[-1].tower_square) or 1


def sanctum_goal(stage):
    """Give one objective for the current position instead of repeating the ritual."""
    if stage == 11:
        return "High priest defeated. Check the drop square, pick up the Amulet of Yendor, verify inventory and retrace the route to (65,17). Never offer here."
    if stage >= 9:
        return "Enter the temple through its doorway. Confirm hostility after entering. Defeat the high priest, check the drop square and pick up the real Amulet. Never offer here."
    if stage == 8:
        return "Check the temple walls x16..24 y8..13 for the random entrance. Use charged secret door detection or the uncursed charged Bell from safe ground. Inspect each side if needed. Avoid the fire traps. Confirm the high priest turns hostile inside."
    return (
        f"Sanctum {tasks.SANCTUM_STAGES[stage]}. Use task sanctum limit 64. "
        "Route through (66,14), (63,12), (56,14), (48,14), graveyard exit (42,8), hidden door (37,9), then west from (37,10) into the courtyard. "
        "Avoid side rooms and prolonged battles. Stop before the fire traps. Save detection charges for the temple. No digging, teleport or magic mapping. Keep the ritual complete, do not relight candles for another invocation."
    )


def late_goal(steps, carried):
    """Give the next objective using this timeline's items and transitions."""
    clues = evidence(steps)
    if "invocation" in clues:
        if stage := sanctum_stage(steps):
            status = steps[-1].status
            if stage == 8 and status.hp * 2 < status.hpmax:
                return (
                    f"Sanctum perimeter. Recover to at least {(status.hpmax + 1) // 2} HP before searching for the door. "
                    "Check this inventory for healing. If threatened, use a verified healing potion or disable pursuers "
                    "and break line of sight behind a corner. Never pray in Gehennom. "
                    "Only in cover without attackers, use act wait count 10, rechecking HP, hunger and threats after each burst. "
                    "If attacked or losing HP, rewind and change cover. Then locate the entrance."
                )
            return sanctum_goal(stage)
        return (
            "Verify the new stairs and descend into Moloch's Sanctum. Search the fire-trap ring for a secret door. "
            "Enter the temple before fighting the hostile high priest. Recover the real Amulet and verify inventory."
        )
    candles = "Candelabrum of Invocation" in carried
    count = kit.attached_candles(kit.latest(steps)[1])
    floor = vlad_floor(steps)
    if candles and count is not None and count < 7:
        return f"Only {count}/7 candles attached. Apply loose candles to attach them. If short, return to the top floor of Vlad's Tower and loot the six side niches. Keep the Candelabrum unlit."
    if floor:
        if candles and count == 7:
            route = (
                "Take the down stairs back to Gehennom."
                if floor == 1
                else "Descend the ladders to the bottom floor, then take the stairs back to Gehennom."
            )
            return f"Seven candles attached. Keep them unlit. {route}"
        if candles:
            return "Check seven candles are attached or carried. Collect missing candles upstairs before descending the ladders and exiting to Gehennom."
        goal = (
            "Search for secret doors and take the up ladder. Avoid digging and teleport attempts."
            if floor < 3
            else "Defeat Vlad, recover the Candelabrum, open the candle chests and verify seven candles in inventory."
        )
        return f"Vlad's Tower floor {floor}/3. {goal}"
    if not candles:
        return ""
    tower = wizard_floor(steps)
    if tower:
        if "Book of the Dead" in carried:
            return "Book recovered. Descend the two ladders as needed, exit through the bottom portal and return to the vibrating square. Watch for theft."
        if tower == 3:
            return "Wizard's Tower top. Cross the moat safely, defeat the Wizard and pick up the papyrus spellbook. Verify the Book before leaving."
        return f"Wizard's Tower floor {tower}/3. Find the up ladder and climb. Preserve the portal for the return."
    if "Book of the Dead" not in carried:
        supplies = (
            "Reserve a charged digging wand for the inner wall or keep an uncursed pick-axe or mattock. "
            "Verify levitation can be removed on dry ground. "
        )
        if "vibrating square" in clues:
            return (
                supplies
                + "Vibrating square recorded. Backtrack to the two fake towers. Locate the portal inside one moat, enter it, climb two ladders and recover the papyrus spellbook."
            )
        return (
            supplies
            + "Locate the vibrating square and prepare the return route before confronting the Wizard. "
            "Find the portal in one of the two fake towers in lower Gehennom. "
            "Inside the real Wizard's Tower climb the ladders, recover the Book of the Dead and return through the portal."
        )
    if "vibrating square" in clues:
        return (
            "Return to the exact vibrating square. Verify seven attached candles, charged Bell and uncursed ritual items. "
            "Light the Candelabrum, ring the Bell, then immediately read the Book. Verify stairs appear."
        )
    return "Find the vibrating square on the lowest accessible level. Use confused gold detection and confirm the vibration on foot. Do not dig past it."


def landmark(command, messages, status):
    """Recognize game feedback, independently of the agent's intended action."""
    if not status:
        return ""
    text = " ".join(messages).lower()
    if CALL.search(text):
        return "Quest call"
    if command == "up" and status.dlvl >= 31 and "the heat and smoke are gone." in text:
        return "Vlad entrance"
    if status.dlvl >= 31 and "climb down the ladder" in text:
        return "descending ladder"
    if status.dlvl >= 31 and UP_LADDER.search(text):
        return "tower ladder"
    if status.dlvl >= 35 and "activated a magic portal" in text:
        return "deep portal"
    if status.dlvl >= 40 and "strange vibration" in text:
        return "vibrating square"
    if status.dlvl >= 40 and "floor shakes violently" in text and command == "read":
        return "invocation"
    return ""


def evidence(steps):
    """Latest direct observation of each landmark in this branch's surviving prefix."""
    clues = {}
    for step in reversed(steps):
        if not step.status:
            continue
        if step.status.dlvl < 30:
            break
        if step.messages and (
            name := landmark(step.command, step.messages, step.status)
        ):
            clues.setdefault(name, step)
    return clues


def evidence_text(steps):
    for name, step in evidence(steps).items():
        square = f" at {step.landmark_square}" if step.landmark_square else ""
        yield (
            f"Observed {name} on D{step.status.dlvl}{square}, turn {step.status.turn} "
            f"({step.source_run or 'this branch'} #{step.entry})."
        )


def ritual_stage(steps):
    """Prefer a proven ritual route over more exploration of an earlier stage."""
    clues = evidence(steps)
    if "invocation" in clues:
        return 3
    if "deep portal" in clues:
        return 2
    return int("vibrating square" in clues)


def tower_entry(steps, floor):
    """Check this floor's own arrival before using fixed map coordinates."""
    depth = steps[-1].status.dlvl
    for step in reversed(steps):
        if not step.status or step.status.dlvl != depth:
            continue
        for message in step.messages:
            text = message.lower()
            if "activated a magic portal" in text:
                return floor == 1 and step.landmark_square == (49, 17)
            if UP_LADDER.search(text):
                return step.landmark_square == {2: (38, 17), 3: (30, 11)}.get(
                    floor
                ) and floor in (2, 3)
            if "climb down the ladder" in text:
                return step.landmark_square == {1: (35, 13), 2: (36, 7)}.get(
                    floor
                ) and floor in (1, 2)
    return False


def tower_approach(steps, floor):
    """Rank the current bottom-floor position along the route to the ladder."""
    square = steps[-1].tower_square
    if floor != 1 or not square or not tower_entry(steps, floor):
        return 0
    x, y = square
    if square == (35, 13):
        return 6
    if 31 <= x <= 39 and 9 <= y <= 17:
        return 5
    if 25 <= x <= 30 and 14 <= y <= 17:
        return 4
    if 25 <= x <= 29 and 8 <= y <= 13:
        return 3
    if 28 <= x <= 48 and y == 7:
        return 2
    return int(41 <= x <= 50 and 8 <= y <= 11)


def wizard_route(screen, steps, carried):
    """Give waypoints only when a recorded inward portal fixes the tower layout."""
    floor = wizard_floor(steps)
    if not floor:
        return []
    hints = []
    items = kit.latest(steps)[1]
    if kit.stuck_levitation(items):
        hints.append(
            "Cursed levitation blocks floor pickup and descent. Eat carried food. Uncurse on dry land or rewind before the curse. Do not repeat removal."
        )
    elif "Lev" in screen.status.conditions:
        hints.append(
            "Levitation permits climbing up. Keep it across water. Test removal once on dry land. If stuck, refresh inventory. Land before picking up the Book or descending."
        )
    if not tower_entry(steps, floor):
        return hints + [
            "Verify the tower orientation with mapping or secret door detection before choosing a route."
        ]
    returning = "Book of the Dead" in carried
    hints.append(
        "Tower interior only. Ignore stairs outside the perimeter. Use short advance tasks between doors. Search adjacent to each hidden door or zap secret door detection. Do not dig the outer walls."
    )
    if returning:
        exit_route = {
            3: "Retrace the moat crossing and perimeter to the down ladder (30,11).",
            2: "Return via (32,7), (31,10), (28,10), (26,13), (30,16), (35,16), (39,8), (48,8), (49,11), (46,14), (43,14), (42,17) to the down ladder (38,17).",
            1: "Cross the moat west. Return via (30,16), (26,16), (27,10), (28,7), (40,7), (48,8) and the known entrance to portal (49,17).",
        }
        return hints + [exit_route[floor]]
    if floor == 1:
        hints.append(
            "At the inner wall use charged digging. If empty, apply an uncursed pick-axe or mattock horizontally while levitating. Resume after interruptions. If welded, uncurse or rewind instead of retrying wield. Do not land on water. Verify your square before up."
        )
        hints.append(
            "Bottom route from portal (49,17) to up ladder (35,13). Find the variable exit in the north or west wall of the arrival room. From a west exit go north through (42,11). From the north passage use hidden doors (48,8), (40,7), go west to (28,7), then (27,10), south to (26,16), east through (30,16). Cross the moat with Lev, breach only the central wall from (32,13) east and climb at (35,13)."
        )
    elif floor == 2:
        hints.append(
            "Middle route from down ladder (38,17) to up ladder (36,7). Use doors (42,17), (43,14), (46,14), (49,11), (48,8), (39,8) into the center. Leave south through (35,16), west to (30,16), then (26,13), (28,10), (31,10), (32,7). Climb at (36,7)."
        )
    else:
        hints.append(
            "Top route from down ladder (30,11). Go north through (29,9), west to (26,8), then south to (27,14) and east via (35,17), (47,16), (49,16), (49,9). Cross safely to the central chamber around (40,11). Check the Wizard's last square for the papyrus spellbook."
        )
    if floor < 3:
        hints.append(
            "If the Orb is ready, one scout may try invoking it for level teleport inside the tower. Aim two levels above the portal with control. Verify arrival, rewind an unfavorable jump."
        )
    return hints
