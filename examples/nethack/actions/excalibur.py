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

"""Excalibur: a lawful hero of XL 5 or more who dips a long sword into a
fountain gets Excalibur 1 time in 6. The player does it as soon as it can:
with a fountain in sight, it travels there and dips until the sword is
Excalibur, the fountain dries up, or a dip costs hit points.

See STRATEGY.md, Fountains."""

import re

from . import library
from . import screen as screens

FOUNTAIN = "{"
# Experience level the dip needs.
XL_MIN = 5
# The share of the most hit points the hero needs to risk a water moccasin
# or a water demon.
HP_SHARE = 0.6
# Hunger that makes any risk a bad one.
HUNGRY = ("Weak", "Fainting", "Fainted")
# Dips in one go: at 1 in 6 each, 8 dips give Excalibur 3 times in 4.
DIPS = 8
# Travels toward the fountain before giving up: a travel stops where the
# known map ends, and an explore between two travels grows it.
TRAVELS = 8
# Commands of each explore between travels.
EXPLORE_LIMIT = 20
# The wielded weapon, as the `)` command shows it.
LONG_SWORD = re.compile(r"\b([a-zA-Z]) - .*\blong sword\b.*\(weapon in hands?\)")
# The game's message when the sword becomes Excalibur, and when the
# fountain is gone.
GOT = re.compile(r"Excalibur|From the murky depths, a hand reaches up")
DRIED = re.compile(r"fountain dries up|dries up!")
HERE = re.compile(r"There is a fountain here")
# Minetown's guards, by a glance or by what they yell at a dip.
WATCH = re.compile(r"watch(man|men| captain)|Hey, stop using that fountain")
# Monsters glanced at before a dip: the town's guards are rarely farther.
GLANCES = 8


def has_it(steps):
    """Whether the path already got Excalibur."""
    return any(GOT.search(message) for step in steps for message in step.messages)


def ready(screen, steps):
    """Whether to dip now: a fountain in sight, XL 5 or more, the hit points
    and food to risk it, and no Excalibur yet."""
    status = screen.status
    if screen.mode != screens.MAP or status is None or has_it(steps):
        return False
    if status.xl < XL_MIN or status.hp < HP_SHARE * status.hpmax:
        return False
    if status.hunger in HUNGRY:
        return False
    return bool(screen.find(FOUNTAIN))


def sword(messages):
    """The long sword's letter, from what `)` showed, or None."""
    for message in messages:
        found = LONG_SWORD.search(message)
        if found:
            return found.group(1)
    return None


def travel():
    """The travel command to a fountain: the position prompt moves its
    cursor to a map symbol typed, as to < and _, so the hero's square is not
    needed. Minetown shows a watchman, a priest and shopkeepers as @ too."""
    return {"command": "travel", "position": FOUNTAIN + library.PICK}


def explore(seed):
    """A short explore: travel goes only as far as the known map leads, so
    the map grows between travels that stop short."""
    return {"task": "explore", "limit": EXPLORE_LIMIT, "seed": seed, "style": "cautious"}


def glance(nth):
    """The glance at the nth nearest monster in sight: the position prompt's
    m moves its cursor from monster to monster, nearest first."""
    return {"command": "glance", "position": "m" * nth + library.PICK}


def watched(descriptions):
    """Whether a glance saw the Watch: a fountain in its town, which turns
    the Watch hostile when it disappears for Excalibur."""
    return any(WATCH.search(text) for text in descriptions)


def look():
    """The look here, whose message says whether the hero is on the fountain."""
    return {"command": "look"}


def on_fountain(messages):
    return any(HERE.search(message) for message in messages)


def dip(letter):
    """The dip of the sword, answering yes to dip it into the fountain."""
    return {"command": "dip", "item": letter, "yes": True}
