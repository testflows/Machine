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

"""The strategy topics of STRATEGY.md, and the ones a screen calls for.

Each `###` heading of STRATEGY.md is a topic, named by its heading in lower
case with dashes: "Die next turn" is `die-next-turn`. A situation is a test
of the screen and the topics it calls for; `topics(screen)` gives every
topic the screen calls for, in the order of SITUATIONS.
"""

import os
import re

from . import screen as screens

FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "STRATEGY.md")
TOPIC_HEADING = re.compile(r"^### (.+)$")
SECTION_HEADING = re.compile(r"^## ")

# HP that calls for prayer or an escape: below 1/7 of the maximum or below
# 6, the game's own test for major trouble.
LOW_HP_FRACTION = 7
LOW_HP = 6
# The map glyph of the cockatrice class: cockatrices and chickatrices.
COCKATRICE = "c"
# The levels the Gnomish Mines branch from, and Sokoban's entrance.
MINES_BRANCH = range(2, 5)
SOKOBAN_ENTRANCE = range(6, 10)


def slug(heading):
    return re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")


# Keep one authoritative entry for an interaction, regardless of which
# participant the player names. Only match complete names.
OBJECT_TOPICS = {
    slug(name): topic
    for topic, names in {
        "doors-and-digging-tools": (
            "door",
            "locked door",
            "pick-axe",
            "axe",
            "skeleton key",
            "lock pick",
            "credit card",
            "wand of opening",
            "wand of striking",
            "wand of digging",
        ),
        "equipment-obstructions": (
            "gloves",
            "gauntlets of power",
            "ring of levitation",
            "welded weapon",
            "scroll of remove curse",
            "malignant aura",
        ),
        "amulet-movement": (
            "Amulet of Yendor",
            "Orb of Fate",
            "mysterious force",
            "potion of gain level",
        ),
        "the-invocation": (
            "Bell of Opening",
            "Candelabrum of Invocation",
            "Book of the Dead",
        ),
        "portal-detectors": (
            "magic portal",
            "crystal ball",
            "scroll of gold detection",
        ),
        "sickness": (
            "unicorn horn",
            "holy water",
            "potion of healing",
            "potion of extra healing",
            "potion of full healing",
        ),
        "stash": ("bag of holding", "bag of tricks"),
        "wishing": ("wand of wishing", "scroll of charging"),
        "astral-plane": ("high altar", "Death", "Famine", "Pestilence", "Riders"),
        "cockatrices-and-stoning": ("lizard corpse", "cockatrice"),
        "fountains": ("long sword", "Excalibur", "fountain"),
        "thrones": ("throne",),
        "quest": ("Norn", "Lord Surtur"),
        "lower-gehennom": ("Juiblex", "Asmodeus"),
    }.items()
    for name in names
}


def lookup(topics, name):
    """Resolve a strategy topic or the name of an object on screen."""
    key = slug(name)
    return topics.get(key) or topics.get(OBJECT_TOPICS.get(key))


def load(filename=FILE):
    """Every topic of the file: its name and its text, heading included."""
    topics, name, lines = {}, None, []
    with open(filename) as f:
        for line in f.read().splitlines():
            heading = TOPIC_HEADING.match(line)
            if heading or SECTION_HEADING.match(line):
                if name:
                    topics[name] = "\n".join(lines).strip()
                name, lines = (
                    (slug(heading.group(1)), [line]) if heading else (None, [])
                )
                continue
            if name:
                lines.append(line)
    if name:
        topics[name] = "\n".join(lines).strip()
    return topics


def low_hp(status):
    return status.hp < LOW_HP or status.hp * LOW_HP_FRACTION < status.hpmax


# Each test takes the screen and the text of every message the command
# showed, the --More-- ones included, which the last screen no longer has.


def has(*flags):
    return lambda s, text: s.status is not None and (
        s.status.hunger in flags or any(f in s.status.conditions for f in flags)
    )


def says(pattern):
    found = re.compile(pattern)
    return lambda s, text: bool(found.search(text))


def shows(glyph):
    return lambda s, text: s.mode == screens.MAP and bool(s.find(glyph))


def on_level(levels):
    return lambda s, text: s.status is not None and s.status.dlvl in levels


# What the screen shows, and the topics that apply. A topic may come from
# several situations; it is given once.
SITUATIONS = (
    (
        "HP low",
        lambda s, text: s.status is not None and low_hp(s.status),
        ("die-next-turn", "religion", "elbereth"),
    ),
    (
        "the game is over",
        lambda s, text: s.mode == screens.DEAD and not screens.VICTORY.search(text),
        ("why-the-character-dies",),
    ),
    (
        "the game cannot be won",
        lambda s, text: bool(s.doom()),
        ("doomed-paths", "religion"),
    ),
    (
        "prepare for the lower dungeon",
        on_level(range(15, 30)),
        ("ascension-kit", "quest"),
    ),
    ("the water crossing", on_level(range(21, 29)), ("medusa",)),
    ("the Castle", on_level(range(25, 30)), ("castle",)),
    ("Vlad", says(r"heat and smoke are gone|Vlad the Impaler"), ("vlad",)),
    ("Gehennom", on_level(range(30, 54)), ("lower-gehennom",)),
    (
        "Elemental Planes",
        lambda s, text: bool(s.status and s.status.area in screens.PLANES[:4]),
        ("elemental-planes", "portal-detectors"),
    ),
    (
        "the Quest",
        lambda s, text: bool(s.status and s.status.area.startswith("Home")),
        ("quest",),
    ),
    (
        "the invocation",
        says(
            r"strange vibration|Bell of Opening|Candelabrum of Invocation|Book of the Dead"
        ),
        ("the-invocation",),
    ),
    (
        "Astral",
        lambda s, text: bool(s.status and s.status.area.startswith("Astral")),
        ("astral-plane",),
    ),
    ("a wish", says(r"For what do you wish\?"), ("wishing", "ascension-kit")),
    ("Hungry", has("Hungry"), ("nutrition", "corpses-and-intrinsics")),
    ("Weak or Fainting", has("Weak", "Fainting", "Fainted"), ("nutrition", "religion")),
    ("Satiated", has("Satiated"), ("nutrition",)),
    ("sick", has("FoodPois", "Ill", "TermIll"), ("sickness", "religion")),
    (
        "tainted food",
        says(r"was tainted|deathly sick|food poisoning"),
        ("sickness", "religion"),
    ),
    (
        "stoning",
        has("Stone"),
        ("cockatrices-and-stoning", "religion", "die-next-turn"),
    ),
    (
        "stoning begins",
        says(r"You are slowing down|Your limbs are stiffening|hissing"),
        ("cockatrices-and-stoning", "die-next-turn"),
    ),
    ("sliming or strangling", has("Slime", "Strngl"), ("religion", "die-next-turn")),
    ("a cockatrice", shows(COCKATRICE), ("cockatrices-and-stoning",)),
    ("a corpse to eat", says(r"You see here .* corpse"), ("corpses-and-intrinsics",)),
    (
        "the vibrating square",
        says(r"strange vibration (?:under|beneath)"),
        ("the-invocation",),
    ),
    (
        "door obstruction",
        says(
            r"(?i)door is locked|nothing to brace|chopping at the door|break through the door"
        ),
        ("doors-and-digging-tools",),
    ),
    (
        "blocked equipment",
        says(
            r"(?i)malignant aura|welded to|to remove the ring|cannot take off|it is cursed|they are cursed|black glow"
        ),
        ("equipment-obstructions", "curse-status"),
    ),
    (
        "Amulet travel",
        says(r"(?i)mysterious force|very disoriented|Amulet of Yendor"),
        ("amulet-movement",),
    ),
    ("portal hint", says(r"(?i)amulet.*(?:warm|hot)"), ("portal-detectors",)),
    (
        "wand exhausted",
        says(r"(?i)wrest one last charge|wand turns to dust"),
        ("wands",),
    ),
    (
        "Burdened or worse",
        has("Burdened", "Stressed", "Strained", "Overtaxed"),
        ("movement", "stash"),
    ),
    ("Blind", has("Blind"), ("curse-status", "elbereth")),
    ("Confused or Stunned", has("Conf", "Stun"), ("scrolls", "spellcasting")),
    ("a fountain", shows(screens.FOUNTAIN), ("fountains",)),
    ("a throne", shows(screens.THRONE), ("thrones", "other-timelines")),
    ("an altar", shows("_"), ("religion", "sacrifice", "curse-status")),
    ("a sink nearby", says(r"slow drip|gurgling noise"), ("sinks",)),
    ("a sound", says(r"You hear|unnaturally quiet"), ("level-sounds",)),
    (
        "a wand engraved",
        says(
            r"Gravel flies up|You hear drilling|Flames fly from the wand"
            r"|Lightning arcs from the wand|unsuccessfully fights your attempt"
            r"|The bugs on the .* (?:slow down|speed up|stop moving)"
            r"|ice cubes drop from the wand|riddled by bullet holes"
            r"|engraving on the .* vanishes|engraving now reads"
        ),
        ("engrave-identification", "wands"),
    ),
    (
        "an intrinsic gained",
        says(
            r"momentary chill|full of hot air|feel wide awake"
            r"|health currently feels amplified|You feel (?:especially )?healthy"
            r"|feel very firm|feel very jumpy|in control of yourself"
            r"|strange mental acuity"
        ),
        ("corpses-and-intrinsics",),
    ),
    (
        "a special room",
        says(
            r"opulent throne room|David's treasure zoo|giant beehive|disgusting nest"
            r"|an anthole|military barracks|leprechaun hall|rather (?:muddy|humid)"
            r"|Run away!|uncanny feeling|Delphi"
        ),
        ("special-rooms",),
    ),
    ("a cockatrice nest", says(r"disgusting nest"), ("cockatrices-and-stoning",)),
    (
        "a temple's alignment",
        says(r"sense of peace|forbidding feeling"),
        ("special-rooms", "sacrifice", "protection-racket"),
    ),
    (
        "an altar's verdict",
        says(r"flash as .* the altar|lands? on the altar"),
        ("curse-status",),
    ),
    ("lycanthropy", says(r"You feel feverish"), ("lycanthropy", "religion")),
    ("the pet died", says(r"sad feeling for a moment"), ("pets",)),
    ("a teleport resisted", says(r"wrenching sensation"), ("teleportation",)),
    (
        "a shop price",
        says(r"offers(?: only)? \d+ gold piece|For you, |will cost you \d+"),
        ("price-identification",),
    ),
    (
        "a dwarf digging",
        says(r"crashing rock"),
        ("level-sounds", "digging-for-victory"),
    ),
    (
        "a fountain heard",
        says(r"bubbling water|water falling on coins"),
        ("fountains",),
    ),
    (
        "a throne room heard",
        says(r"courtly conversation|sceptre pounded"),
        ("thrones",),
    ),
    ("a boulder", says(r"boulder"), ("boulders",)),
    (
        "a shop",
        says(r"Welcome to .*'s|closed for inventory"),
        ("price-identification", "stealing-from-shops"),
    ),
    ("a temple priest", says(r"temple of|priest"), ("religion", "protection-racket")),
    (
        "prayer too soon",
        says(r"is displeased|You feel that .* is displeased"),
        ("religion",),
    ),
    ("a skill can advance", says(r"more confident in your"), ("skills",)),
    ("amnesia", says(r"sense of deja vu"), ("amnesia",)),
    (
        "no teleport",
        says(r"mysterious force prevents you from teleporting"),
        ("teleportation",),
    ),
    ("the Mines branch levels", on_level(MINES_BRANCH), ("gnomish-mines",)),
    ("Sokoban's entrance levels", on_level(SOKOBAN_ENTRANCE), ("sokoban",)),
)


def topics(screen, messages=()):
    """The topics the screen calls for, each once, most urgent first, from
    the screen and every message the command showed on the way."""
    text = "\n".join([screen.top, screen.message, *messages])
    found = []
    for _, test, names in SITUATIONS:
        if test(screen, text):
            found += [name for name in names if name not in found]
    return found
