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

"""Read a NetHack screen: what the game waits for, the status lines, the
message, the menu on display and the choices a prompt offers.

The screen is the one the run's terminal shows on the game's serial port, 24
rows of 80 columns. The game waits for exactly one kind of input at a time,
and the screen says which: that is the screen's mode.
"""

import re

import msgspec

# What the game waits for, in the order the screen is checked.
DEAD = "dead"  # the game is over
MORE = "more"  # a message waits for --More-- to be dismissed
MENU = "menu"  # a menu or a text window, ending in (end) or (1 of 2)
YN = "yn"  # a question with its answers in brackets: [ynq]
DIRECTION = "direction"  # In what direction?
ITEM = "item"  # an item prompt: What do you want to eat? [fg or ?*]
POSITION = "position"  # a position on the map: travel, look, jump
TEXT = "text"  # a line of text ended by Enter: a name, an engraving
MAP = "map"  # the game waits for a command
OTHER = "other"  # none of the above: still drawing, or not the game

MODES = (DEAD, MORE, MENU, YN, DIRECTION, ITEM, POSITION, TEXT, MAP, OTHER)

ROWS = 24
COLS = 80
MESSAGE_ROW = 0
MAP_ROWS = range(1, 22)
# Map glyphs of the places that can grant a wish: sitting on a throne, one
# time in 39, and quaffing from or dipping into a fountain, through a water
# demon.
THRONE = "\\"
FOUNTAIN = "{"
WISH_SOURCES = (THRONE, FOUNTAIN)

# The status line abbreviates "Plane of Earth" to "Earth" and so on.
PLANES = ("Earth", "Air", "Fire", "Water", "Astral Plane")
STATUS = re.compile(
    r"(?:Dlvl:(?P<dlvl>\d+)|(?P<area>Home \d+|Fort Ludios|Earth|Air|Fire|Water|Astral Plane|End Game|Astral|Knox)).*?[$*]:(?P<gold>\d+).*?HP:(?P<hp>-?\d+)\((?P<hpmax>\d+)\)"
    r".*?Pw:(?P<pw>\d+)\((?P<pwmax>\d+)\).*?AC:(?P<ac>-?\d+).*?(?:Xp|HD):(?P<xl>\d+)"
    r"(?:/(?P<exp>\d+))?(?:.*?T:(?P<turn>\d+))?"
)
HUNGER = ("Satiated", "Hungry", "Weak", "Fainting", "Fainted")
CONDITIONS = (
    "Stone",
    "Slime",
    "Strngl",
    "FoodPois",
    "TermIll",
    "Blind",
    "Deaf",
    "Stun",
    "Conf",
    "Hallu",
    "Lev",
    "Fly",
    "Ride",
    "Burdened",
    "Stressed",
    "Strained",
    "Overtaxed",
    "Overloaded",
)
# NetHack 3.6.7 win/tty/ conditions and encvals. Narrow status lines
# shorten every condition, including lethal illness and petrification.
SHORT_CONDITIONS = {
    "Ston": "Stone",
    "Sto": "Stone",
    "Slim": "Slime",
    "Slm": "Slime",
    "Stngl": "Strngl",
    "Str": "Strngl",
    "Fpois": "FoodPois",
    "Poi": "FoodPois",
    "Ill": "TermIll",
    "Blnd": "Blind",
    "Bl": "Blind",
    "Def": "Deaf",
    "Df": "Deaf",
    "St": "Stun",
    "Cnf": "Conf",
    "Cf": "Conf",
    "Hal": "Hallu",
    "Hl": "Hallu",
    "Lv": "Lev",
    "Fl": "Fly",
    "Rid": "Ride",
    "Rd": "Ride",
    "Burden": "Burdened",
    "Brd": "Burdened",
    "Stress": "Stressed",
    "Strs": "Stressed",
    "Strain": "Strained",
    "Strn": "Strained",
    "Overtax": "Overtaxed",
    "Ovtx": "Overtaxed",
    "Overload": "Overloaded",
    "Ovld": "Overloaded",
}

VICTORY = re.compile(r"You ascend to the status of Demigod(?:dess)?\b", re.I)
DEATH = re.compile(
    r"You die\.\.\.|Do you want your possessions identified\?|REST\s+IN\s+PEACE"
    r"|Goodbye \w+ the"
)
MORE_TEXT = "--More--"

# Screens after which the game cannot be won, though it goes on. The game
# never says so; these are its own words, from src/attrib.c and from the
# quest leader's texts in dat/quest.txt, matched with spaces collapsed. A
# converted hero is banished by the quest leader, and a banished one, or one
# turned away for the 7th time, loses the quest portal and with it the Bell
# of Opening the invocation needs.
DOOMS = (
    ("converted", re.compile(r"You have a (?:sudden )?sense of a new direction\.")),
    ("banished", re.compile(r"You are banished from")),
    (
        "quest refused",
        re.compile(
            r"Your tenure at this college has been revoked"  # Archeologist
            r"|Your failure to follow the true path has closed"  # Barbarian
            r"|You seem unable to reform yourself"  # Caveman
            r"|You are a quack! A charlatan!"  # Healer
            r"|Thy name shall be spoken no more"  # Knight
            r"|Begone from this temple\. You are no longer"  # Monk, Priest
            r"|You fairly radiate"  # Ranger
            r"|has forgotten who is the boss around here"  # Rogue
            r"|Hara-kiri is denied"  # Samurai
            r"|You are not even worthy to die amongst us"  # Tourist
            r"|Your fate is sealed"  # Valkyrie
            r"|Why did I waste all of those years teaching you"  # Wizard
        ),
    ),
)
# The game's first question, drawn below its banner rather than on the
# message row.
NAME_PROMPT = "Who are you?"
MENU_END = re.compile(r"\((end)\)|\((\d+) of (\d+)\)")
# A question is open while its answers end the line. The game echoes the
# answer after them, "[yn] (n) n", and leaves the line on the screen: a line
# that goes on past the brackets is a question already answered.
YN_CHOICES = re.compile(r"\[([ynaq#]+)\](?: \((\w)\))?\s*$")
# A pick-axe asks "In what direction do you want to dig? [hyb>]": a
# direction prompt with its choices in brackets, not an item prompt.
DIRECTION_TEXT = re.compile(
    r"in what direction(?: do you want to \w+)?\??\)?(?: \[[^\]]*\])?\s*$",
    re.IGNORECASE,
)
ITEM_CHOICES = re.compile(r"\[([^\]]*?)(?: or \?\*| or \?| or \*)?\]\s*$")
POSITION_TEXT = re.compile(
    r"Where do you want to travel to\?|\(For instructions type a '?\?'?\)"
    r"|Pick an object|Pick a monster|Where do you want to jump"
    r"|Where do you(?: and .+)? want to be teleported\?"
)
MENU_ENTRY = re.compile(r"(?:^|\s)([a-zA-Z$#*]) ([-+#])\s+(\S.*?)\s*$")
ATTRIBUTES = re.compile(
    r"St:(?P<st>\S+) Dx:(?P<dx>\d+) Co:(?P<co>\d+) In:(?P<in_>\d+)"
    r" Wi:(?P<wi>\d+) Ch:(?P<ch>\d+)\s+(?P<alignment>\w+)"
)
# Strength above 18 is written 18/01 to 18/99, then 18/**, then 19 to 25.
STRENGTH_PERCENT = 100
STRENGTH_TOP = 18


class Status(msgspec.Struct):
    """The two status lines at the bottom of the screen."""

    dlvl: int
    gold: int
    hp: int
    hpmax: int
    pw: int
    pwmax: int
    ac: int
    xl: int
    exp: int = 0
    turn: int = 0
    hunger: str = ""
    conditions: list[str] = []
    title: str = ""
    st: str = ""
    dx: int = 0
    co: int = 0
    in_: int = 0
    wi: int = 0
    ch: int = 0
    alignment: str = ""
    area: str = ""

    @property
    def strength(self):
        """Strength as one number that orders as the game does: 18/03 is
        1803, 18/** is 1900, 19 is 1901 and 25 is 1907."""
        if "/" in self.st:
            percent = self.st.split("/")[1]
            extra = STRENGTH_PERCENT if percent == "**" else int(percent)
            return STRENGTH_TOP * STRENGTH_PERCENT + extra
        value = int(self.st or 0)
        if value > STRENGTH_TOP:
            return (STRENGTH_TOP + 1) * STRENGTH_PERCENT + value - STRENGTH_TOP
        return value * STRENGTH_PERCENT


class MenuEntry(msgspec.Struct):
    """One entry of a menu: the letter that picks it and its text."""

    letter: str
    text: str
    selected: bool = False


class Screen(msgspec.Struct):
    """One screen of the game, read at one entry of a run."""

    rows: list[str]
    entry: int
    last_update: int
    mode: str
    message: str
    status: Status | None = None
    choices: list[str] = []
    menu: list[MenuEntry] = []
    page: int = 0
    pages: int = 0
    # The pet's squares, as (column, row): the driver sees the game's
    # hilite_pet in the terminal's attributes. A screen read through the
    # Python SDK has text alone, and no pets.
    pets: list[tuple[int, int]] = []
    # Available to guest tasks when NetHack returns the cursor to a visible @.
    hero_cursor: tuple[int, int] | None = None

    @property
    def point(self):
        """The entry the screen was read at, as a point of the run."""
        return f"#{self.entry}"

    @property
    def text(self):
        return "\n".join(self.rows)

    @property
    def top(self):
        """The line a prompt is on: the message row, or before the game
        starts, the last row with text."""
        if self.status is not None:
            return self.rows[MESSAGE_ROW] if self.rows else ""
        return prompt_line(self.rows)

    def find(self, glyph):
        """The map positions that show the glyph, as (column, row)."""
        return [
            (column, row)
            for row in MAP_ROWS
            if row < len(self.rows)
            for column, character in enumerate(self.rows[row])
            if character == glyph
        ]

    def doom(self):
        """The doom the screen shows, by name, or "" for none."""
        text = " ".join(" ".join(self.rows).split())
        return next((name for name, found in DOOMS if found.search(text)), "")

    def sources(self):
        """The wish sources the map shows: thrones and fountains. None count
        while a window covers the map."""
        if self.mode != MAP:
            return 0
        return sum(len(self.find(glyph)) for glyph in WISH_SOURCES)

    def __str__(self):
        return self.text


def status(rows):
    """The status lines, or None when the screen shows none."""
    for index in range(len(rows) - 1, -1, -1):
        found = STATUS.search(rows[index])
        if not found:
            continue
        fields = found.groupdict()
        area = fields.pop("area") or ""
        if area == "Astral":
            area = "Astral Plane"
        values = {k: int(v) for k, v in fields.items() if v is not None}
        values.setdefault("dlvl", 0)
        line = rows[index]
        tags = {SHORT_CONDITIONS.get(t, t) for t in line[found.end() :].split()}
        above = rows[index - 1] if index > 0 else ""
        return Status(
            **values,
            **attributes(above),
            area=area,
            hunger=next((h for h in HUNGER if h in line), ""),
            conditions=[c for c in CONDITIONS if c in tags],
            title=above.split(" St:")[0].strip(),
        )
    return None


def attributes(line):
    """The attributes and alignment on the first status line."""
    found = ATTRIBUTES.search(line)
    if not found:
        return {}
    values = found.groupdict()
    return {
        key: value if key in ("st", "alignment") else int(value)
        for key, value in values.items()
    }


def item_choices(prompt):
    """The letters an item prompt offers: "[- a-c f or ?*]" gives -, a, b,
    c and f."""
    found = ITEM_CHOICES.search(prompt)
    if not found:
        return []
    listed = found.group(1).strip()
    letters = []
    if listed.startswith("- ") or listed == "-":
        letters.append("-")
        listed = listed[1:].strip()
    index = 0
    while index < len(listed):
        first = listed[index]
        if index + 2 < len(listed) and listed[index + 1] == "-":
            last = listed[index + 2]
            letters += [chr(code) for code in range(ord(first), ord(last) + 1)]
            index += 3
            continue
        if first.isalpha() or first == "$":
            letters.append(first)
        index += 1
    return letters


def menu(rows):
    """The entries of the menu on display, the page shown and the count of
    pages. The page is 0 when no menu is on display."""
    page = pages = 0
    end_row = None
    for index, row in enumerate(rows):
        found = MENU_END.search(row)
        if found:
            end_row = index
            if found.group(1):
                page = pages = 1
            else:
                page, pages = int(found.group(2)), int(found.group(3))
    if end_row is None:
        return [], 0, 0
    entries = []
    for row in rows[:end_row]:
        found = MENU_ENTRY.search(row)
        if found:
            entries.append(
                MenuEntry(
                    letter=found.group(1),
                    text=found.group(3),
                    selected=found.group(2) in "+#",
                )
            )
    return entries, page, pages


def prompt_line(rows):
    """The line a prompt is on. In the game it is the message row. Before
    the game starts, the name and character questions are drawn below the
    banner, and the message row is blank: the prompt is the last row with
    text."""
    if not rows:
        return ""
    if rows[MESSAGE_ROW].strip():
        return rows[MESSAGE_ROW]
    return next((row for row in reversed(rows) if row.strip()), "")


def mode(rows, status_lines):
    """What the game waits for."""
    text = "\n".join(rows)
    top = prompt_line(rows) if status_lines is None else rows[MESSAGE_ROW]
    if DEATH.search(text) or VICTORY.search(" ".join(text.split())):
        return DEAD
    if MORE_TEXT in text:
        return MORE
    if MENU_END.search(text):
        return MENU
    if YN_CHOICES.search(top):
        return YN
    if DIRECTION_TEXT.search(top):
        return DIRECTION
    if ITEM_CHOICES.search(top) and "?" in top:
        return ITEM
    if POSITION_TEXT.search(text):
        return POSITION
    prompt = top.rstrip()
    if prompt.startswith("#") or prompt.endswith("?") or prompt.endswith(":"):
        return TEXT
    if status_lines is not None:
        return MAP
    return OTHER


def choices(rows, screen_mode):
    """The answers the prompt on display offers."""
    top = prompt_line(rows)
    if screen_mode == YN:
        return list(YN_CHOICES.search(top).group(1))
    if screen_mode == ITEM:
        return item_choices(top)
    return []


def read(found):
    """Read the screen the Python SDK returned."""
    rows = [row.rstrip() for row in found.rows]
    status_lines = status(rows)
    screen_mode = mode(rows, status_lines)
    entries, page, pages = menu(rows) if screen_mode == MENU else ([], 0, 0)
    message = rows[MESSAGE_ROW].replace(MORE_TEXT, "").strip() if rows else ""
    return Screen(
        rows=rows,
        entry=found.entry_id,
        last_update=found.last_update_entry_id,
        mode=screen_mode,
        message=message,
        status=status_lines,
        choices=choices(rows, screen_mode),
        menu=entries,
        page=page,
        pages=pages,
    )


def drawn(screen):
    """Whether the game is done drawing: it waits for a command, a key at a
    prompt, or the game is over."""
    return screen.mode != OTHER
