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

"""Evidence from a single branch's last complete top-level inventory."""

import re
from functools import lru_cache

from . import screen, library

ENTRY = re.compile(r"(?:^|\s)([a-zA-Z$#]) - (.+)")
WORN = re.compile(
    r"\((?:being worn|on (?:right|left) hand|weapon in hand|wielded[^)]*)\)"
)
PROTECTION = {
    "Excalibur": r"\bExcalibur\b",
    "reflection": r"shield of reflection|polished silver shield|amulet of reflection|silver dragon scale",
    "magic resistance": r"gray dragon scale|cloak of magic resistance",
    "free action": r"ring of free action",
    "poison resistance": r"ring of poison resistance|green dragon scale",
    "fire resistance": r"ring of fire resistance|red dragon scale",
    "speed boots": r"speed boots",
    "life saving": r"amulet of life saving",
}
SUPPLIES = {
    "water crossing": r"levitation|wand of cold|water walking boots",
    "blindfold/towel": r"blindfold|towel",
    "stoning cure": r"lizard corpse",
    "sickness cure": r"unicorn horn|eucalyptus leaf",
    "digging": r"wand of digging|pick-axe|dwarvish mattock",
    "bag of holding": r"bag of holding",
    "levitation": r"levitation",
    "wand of wishing": r"\bwand of wishing\b",
    "food source": r"food ration|cram ration|horn of plenty|K-ration|C-ration|lembas wafer",
}
QUEST = (
    "Bell of Opening",
    "Candelabrum of Invocation",
    "Book of the Dead",
    "Amulet of Yendor",
)


def inventory(windows):
    items = []
    for number, rows in enumerate(windows, 1):
        end = next((m for row in rows if (m := screen.MENU_END.search(row))), None)
        if not end or int(end.group(2) or 1) != number:
            return None
        for row in rows:
            if match := ENTRY.search(row):
                items.append(match.group(1) + " - " + match.group(2).strip())
        if int(end.group(3) or 1) == number:
            return items or None
    return None


def evidence(items):
    """Reuse identical inventories without sharing mutable gear sets between paths."""
    equipped, carried = _inventory_evidence(tuple(items or ()))
    return equipped.copy(), carried.copy()


@lru_cache(maxsize=4096)
def _inventory_evidence(items):
    equipped, carried = set(), set()
    for row in items or ():
        item = re.split(r" named | called ", row)[0]
        if "cheap plastic imitation" in item.lower():
            continue
        for name, pattern in PROTECTION.items():
            if re.search(pattern, item, re.I):
                (equipped if WORN.search(row) else carried).add(name)
        for name, pattern in SUPPLIES.items():
            if re.search(pattern, item, re.I):
                carried.add(name)
        if re.search(r"\bsilver bell\b", item, re.I):
            carried.add("Bell of Opening")
        if re.search(r"\bOrb of Fate\b", item) or re.search(
            r"\b(?:glass orb|crystal ball) named The Orb of Fate\b", row
        ):
            carried.add("Orb of Fate")
        if re.search(r"\bcandelabrum\b", item, re.I):
            carried.add("Candelabrum of Invocation")
        if re.search(r"\bpapyrus spellbook\b", item, re.I):
            carried.add("Book of the Dead")
        for name in QUEST:
            if name in item:
                carried.add(name)
    return equipped, carried - equipped


def welded_digger(items):
    """Distinguish a cursed digging tool in hand from one in the pack."""
    return any(
        re.search(r"\bcursed\b.*\b(?:pick-axe|mattock)\b", row, re.I)
        and WORN.search(row)
        for row in items or ()
    )


def ring_access(items):
    """What a complete inventory proves about wearing the levitation ring."""
    ring = gloves = None
    for row in items or ():
        entry = ENTRY.match(row)
        if not entry:
            continue
        item = re.split(r" named | called ", row)[0]
        if "ring of levitation" in item and not re.search(r"\bcursed\b", item):
            if WORN.search(row):
                return "worn", entry[1]
            ring = entry[1]
        if "(being worn)" in row and re.search(r"\b(gloves|gauntlets)\b", item):
            gloves = ("blocked" if re.search(r"\bcursed\b", item) else "test", entry[1])
    if ring:
        return gloves or ("free", ring)
    return "", None


def blocked_ring(steps, items):
    """Recognize a failed removal in older histories, matching the item letter."""
    if steps[-1].ring_test:
        return steps[-1].ring_test == "blocked"
    access, letter = ring_access(items)
    if access != "worn":
        return False
    for step in reversed(steps):
        if step.ring_test or step.command in {"puton", "read", "dip", "pray"}:
            return step.ring_test == "blocked"
        if not step.status or "Lev" not in step.status.conditions:
            return False
        if step.command == "remove" and step.args.get("item") == letter:
            return any("it is cursed" in m.lower() for m in step.messages)
    return False


def juiblex_cleared(steps):
    """A kill and a healthy carrier on this visit, never a sibling's kill."""
    status = steps[-1].status
    if not status or "TermIll" in status.conditions:
        return False
    for step in reversed(steps):
        if not step.status or step.status.area or step.status.dlvl != status.dlvl:
            break
        if any("you kill juiblex" in m.lower() for m in step.messages):
            return True
    return False


def worn_curses(items):
    return {
        row.split(" - ", 1)[0]
        for row in items or ()
        if WORN.search(row) and re.search(r"\bcursed\b", row)
    }


def glove_history(steps):
    """Bracket the current blockage by inventory observations on this lineage."""
    first = None
    for step in reversed(steps):
        if step.inventory is None or not step.status:
            continue
        access, _ = ring_access(step.inventory)
        if access == "blocked":
            first = step.status.turn
        elif first is None:
            return None
        elif access:
            return dict(last_without_label=step.status.turn, first_confirmed=first)
    if first is not None:
        return dict(last_without_label=None, first_confirmed=first)


def ring_plan(items, status):
    """Give one verified next action, using this branch's inventory letters."""
    access, letter = ring_access(items)
    if access == "test":
        return (
            f"On safe dry ground test takeoff {letter} (gloves) now. Unknown curse status. "
            "Check inventory after removal. If cursed, do not repeat. Keep Excalibur wielded."
        )
    if access == "free":
        return (
            f"On safe dry ground puton {letter} (levitation ring) alone. "
            "Verify the worn ring and Lev before crossing water. Avoid touching corpses barehanded. Restore safe gloves after removing the ring."
        )
    if access == "worn" and status and "Lev" in status.conditions:
        return "Lev confirmed. Keep the ring on through the swamp. Race upstairs with Excalibur. Recheck after every level change."
    if access == "blocked":
        return "Gloves confirmed cursed. Stop retrying removal. Seek remove curse or use a dry route."
    return "Check inventory and Lev. Do not enter water without verified levitation."


def stuck_levitation(items):
    """A confirmed cursed source prevents landing to collect the Book."""
    return any(
        re.search(r"\bcursed\b.*\b(?:ring|boots) of levitation\b", row, re.I)
        and re.search(r"\((?:on (?:left|right) hand|being worn)\)", row)
        for row in items or ()
    )


def attached_candles(items):
    """Read the tool's actual count, even when lit. Loose candles do not count."""
    for row in items or ():
        if not re.search(
            r"\bcandelabrum\b", re.split(r" named | called ", row)[0], re.I
        ):
            continue
        match = re.search(r"\((no|[1-7]) candles?(?: attached|, lit)\)", row)
        if match:
            return 0 if match[1] == "no" else int(match[1])
    return None


ASTRAL_SUPPLIES = {
    "teleportation": r"wand of teleportation",
    "healing": r"potions? of (?:extra |full )?healing",
    "conflict": r"ring of conflict",
    "free action": r"ring of free action",
    "life saving": r"amulet of life saving",
    "jumping": r"jumping boots",
    "taming": r"scrolls? of taming",
}
ASTRAL_ITEM = re.compile("|".join(ASTRAL_SUPPLIES.values()), re.I)


def astral_supplies(items, identified=None, spent=()):
    """Return item letters for usable candidates, never borrowing another branch's gear."""
    found = {}
    for row in items or ():
        if not identified and not ASTRAL_ITEM.search(row):
            continue
        match = ENTRY.match(row)
        if not match or match[1] in spent:
            continue
        item = re.split(r" named | called ", match[2])[0]
        if re.search(r"\(\d+:(?:0|-\d+)\)", item):
            continue
        if identified and not ASTRAL_ITEM.search(item):
            appearance = re.sub(
                r"^(?:a |an |the |\d+ )?(?:(?:un)?cursed |blessed )?", "", item
            ).split(" (")[0]
            identity = identified.get(appearance) or identified.get(
                appearance.removesuffix(" wand")
            )
            if identity and identity.split(" of ")[0] in appearance.split():
                item = identity
        if ASTRAL_ITEM.search(item):
            for name, pattern in ASTRAL_SUPPLIES.items():
                if re.search(pattern, item, re.I):
                    found.setdefault(name, match[1])
    return found


def astral_report(steps, identified=None, spent=None):
    items = latest(steps)[1]
    supplies = astral_supplies(
        items, identified, spent if spent is not None else spent_wands(steps)
    )
    have = ", ".join(f"{name} {letter}" for name, letter in supplies.items())
    missing = ", ".join(name for name in ASTRAL_SUPPLIES if name not in supplies)
    return f"Astral reserves: {have or 'none seen'}. Seek: {missing or 'none'}. Verify charges before relying on a wand."


def milestones(items):
    """Protections in use and quest items held in a complete inventory."""
    equipped, carried = evidence(items)
    return frozenset(
        (equipped & {"reflection", "magic resistance"})
        | ({"seven candles attached"} if attached_candles(items) == 7 else set())
        | (carried & (set(QUEST) | {"Orb of Fate", "wand of wishing"}))
    )


def latest(steps):
    for age, step in enumerate(reversed(steps)):
        if step.inventory is not None:
            return age, step.inventory
    return None, None


def spent_wands(steps):
    """Infer charges only along the current path, including its saved prefix."""
    _, items = latest(steps)
    pending = {}
    spent = {}
    for row in items or ():
        match = ENTRY.match(row)
        if not match or not re.search(r"\bwand\b", row):
            continue
        letter, item = match.groups()
        pending[letter] = item
    dry = set()
    for step in reversed(steps):
        if not pending:
            break
        if step.inventory is not None:
            rows = {m[1]: m[2] for line in step.inventory if (m := ENTRY.match(line))}
            for letter in list(pending):
                row = rows.get(letter, "")
                if row != pending[letter]:
                    del pending[letter]
                elif letter in dry:
                    spent[letter] = pending.pop(letter)
                elif charge := re.search(r"\(\d+:(-?\d+)\)", row):
                    if int(charge[1]) <= 0:
                        spent[letter] = row
                    del pending[letter]
        cmd = getattr(step, "command", "")
        if cmd in ("adjust", "read", "invoke", "loot") or any(
            re.search(r"stole|steals|recharg|turns to dust|wand .*explodes", m, re.I)
            for m in getattr(step, "messages", ())
        ):
            break
        if cmd == "zap":
            letter = step.args.get("item")
            if letter in pending:
                if library.dry_zap(step):
                    dry.add(letter)
                elif letter not in dry:
                    del pending[letter]
        elif cmd in ("drop", "throw", "apply", "engrave"):
            pending.pop(step.args.get("item"), None)
    return spent


def report(steps, identified=None):
    age, items = latest(steps)
    if items is None:
        return "Kit unknown. Read inventory before relying on any item."
    spent = spent_wands(steps)
    equipped, carried = evidence(
        [row for row in items if not ((m := ENTRY.match(row)) and m[1] in spent)]
    )
    warning = ""
    if spent:
        warning = (
            "Spent wands "
            + ", ".join(f"{k} {v}" for k, v in spent.items())
            + ". Replace or recharge. "
        )
    missing = [
        name for name in (*PROTECTION, *SUPPLIES) if name not in equipped | carried
    ]

    def fmt(names):
        return ", ".join(sorted(names)) or "none"

    ritual = (
        "Amulet carried. Verify authenticity and protect it. No need to recover spent ritual items."
        if "Amulet of Yendor" in carried
        else f"Attached candles: {count if (count := attached_candles(items)) is not None else 'unknown'}/7. "
        f"Ritual items not seen: {fmt(set(QUEST[:3]) - carried)}."
    )
    reserves = ""
    if "Amulet of Yendor" in carried or "Bell of Opening" in carried:
        reserves = " " + astral_report(steps, identified, spent)
    return (
        f"{warning}Kit snapshot {age} commands ago. Equipped: {fmt(equipped)}. "
        f"Carried: {fmt(carried)}. Unconfirmed: {fmt(missing)}. "
        f"{ritual} Check intrinsics separately. Verify charges and curses.{reserves}"
    )


def returning(steps):
    # Even a possible Amulet is reason to hand control back to the agent.
    _, items = latest(steps)
    return "Amulet of Yendor" in evidence(items)[1]


def depth_limit(status):
    """Extra depth is worthwhile only after improving armor."""
    return status.xl + (4 if status.ac > 3 else 6)


def ready_after_quest(status, active, carried, *, crossing=False):
    """A protected hero may attempt one deliberate descent beyond the XL limit."""
    return (
        status.dlvl >= 17
        and not status.area
        and status.xl >= 14
        and status.ac <= -5
        and status.hp * 4 >= 3 * status.hpmax
        and status.hp > 0
        and status.hunger in ("", "Satiated")
        and (not status.conditions or (crossing and status.conditions == ["Lev"]))
        and {"magic resistance", "reflection"} <= active
        and {"Bell of Opening", "Orb of Fate", "water crossing"} <= carried
        and "Amulet of Yendor" not in carried
    )


def prepare(steps):
    status = steps[-1].status
    if not status:
        return True
    if status.dlvl < 17:
        return status.dlvl >= depth_limit(status)
    _, items = latest(steps)
    active, carried = evidence(items)
    if ready_after_quest(status, active, carried):
        return False
    return (
        status.dlvl >= depth_limit(status)
        or not {"reflection", "magic resistance"} <= active
        or not {"water crossing", "blindfold/towel"} <= carried
        or status.ac > 0
        or status.xl < 14
    )


def wish(items, wished, status=None, *, identified=None):
    """Use a fresh inventory to skip redundant wishes on single-command actions."""
    equipped, carried = evidence(items)
    owned = equipped | carried
    if (
        status
        and not status.area
        and status.dlvl >= 1
        and ("Amulet of Yendor" in carried or "Bell of Opening" in carried)
        and {"reflection", "magic resistance", "speed boots"} <= equipped
        and "teleportation" not in astral_supplies(items, identified)
        and not any("wand of teleportation" in item for item in wished)
    ):
        return "blessed wand of teleportation"
    if status and {"reflection", "magic resistance"} <= equipped:
        if status.xl < 14 and not any("gain level" in row.lower() for row in items):
            return "3 blessed potions of gain level"
        if status.ac > -10 and not any("cloak" in row.lower() for row in items):
            return "blessed greased fireproof +3 cloak of protection"
        if "speed boots" in equipped and "water crossing" not in owned:
            ring = "blessed greased ring of levitation"
            if ring not in wished:
                return ring
    for target, index in (
        ("magic resistance", 0),
        ("reflection", 3),
        ("speed boots", 1),
        ("life saving", 2),
        ("sickness cure", 4),
    ):
        item = library.KIT[index]
        if target not in owned and item not in wished:
            return item
    return next(
        (item for item in library.KIT[5:] if item not in wished), library.KIT_AFTER
    )
