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

"""What the branches of one game found, kept beside the pool and given to
the agent of every branch.

The game shuffles what each object's appearance is at its start, so an
identification holds in every branch of the start. The dungeon's shape is
chosen at the start too: where the Gnomish Mines and Sokoban branch off,
the Oracle's level, the quest portal. A level is made when the hero first
arrives, from the random numbers drawn so far, so two branches that split
before arriving have different levels: what one branch saw on a level is
the same in another only if they split after it was made.
"""

import os
import re

import msgspec

from . import tactics, tasks, navigation

# A discovery made in the game: "potion of gain level (smoky)". One marked
# "* " the role knew from the start, as a Valkyrie's "* elven arrow (runed
# arrow)": its appearance is the same in every game, so it is left out.
# An inventory line such as "o - a shield (being worn)" can remain
# visible behind the discoveries window.
DISCOVERY = re.compile(
    r"^(?![a-z] - )(?P<identity>[a-z].*?) \((?P<appearance>[^()]+)\)$"
)
# A section of the overview: "The Dungeons of Doom: levels 1 to 10".
SECTION = re.compile(
    r"^(?P<name>The [A-Z][^:]+|[A-Z][^:]+): levels? (?P<levels>\d+(?: to \d+)?)"
)
# A level of the overview: "Level 9:", "Level 10: <- You are here.".
LEVEL = re.compile(r"^Level (?P<level>\d+):")
# A feature under a level: a sentence, as "Some fountains, a grave." or
# "Stairs down to The Gnomish Mines."; the map under a last page is not.
FEATURE = re.compile(r"^[A-Z][A-Za-z ,'-]*[.!]$")
# The most lines of each kind the agent reads.
SHOWN = 40


CHEST = re.compile(
    r"(?:you see here|you feel here|there is|you find here) [^.]*?\bchest\b", re.I
)


class Knowledge(msgspec.Struct):
    """Identified appearances, the dungeon's sections and what was seen on
    each level, by the paths that saw it."""

    identified: dict[str, str] = {}
    sections: dict[str, str] = {}
    # "The Dungeons of Doom, level 9" to each feature, to the paths that
    # saw it there.
    levels: dict[str, dict[str, list[str]]] = {}

    # First recorded witness for each current identification. Old files
    # have no witnesses until a branch observes the appearance again.
    witnesses: dict[str, str] = {}

    # First arrival step -> observation -> saved path that witnessed it.
    castle_routes: dict[str, dict[str, str]] = {}

    # Map generation -> observed feature -> location and first witness.
    swamp_routes: dict[str, dict[str, str]] = {}
    plane_clues: dict[str, dict[str, str]] = {}
    strategies: dict[str,str] = {}

    # First saved arrival identifies a generated level, not just a depth.
    maps: dict[str, navigation.Level] = {}

    def castle_key(self, steps):
        """A shared first arrival implies a common generated level, even after go."""
        depth = self.castle_depth
        if depth:
            for step in steps:
                if tactics.at_castle(step.status, depth):
                    return str(step.id) if step.id else None
        return None

    def remember_castle(self, path_id, steps, previous_id):
        """Merge only observations from newly committed steps, never predicted moves."""
        if not self.castle_depth:
            return False
        observations = []
        for step in reversed(steps):
            if step.id <= previous_id:
                break
            if not step.castle_square or not tactics.at_castle(
                step.status, self.castle_depth
            ):
                continue
            room = tactics.castle_room(step.castle_square)
            if room:
                observations.append("visited " + room)
            messages = " ".join(step.messages)
            if CHEST.search(messages) or (
                step.command == "look"
                and "Things that are here:" in messages
                and re.search(r"\bchest\b", messages, re.I)
            ):
                observations.append(f"chest at {step.castle_square}")
            if (
                step.command == "look"
                and step.castle_square in tasks.TOWERS.values()
                and "You see no objects here." in messages
                and not step.status.conditions
            ):
                observations.append(f"empty at {step.castle_square}")
            direction = step.args.get("direction")
            if direction in tasks.STEPS and tasks.BLOCKED.search(messages):
                observations.append(f"blocked {direction} from {step.castle_square}")
        if not observations or not (key := self.castle_key(steps)):
            return False
        routes = self.castle_routes.setdefault(key, {})
        size = len(routes)
        for observation in reversed(observations):
            routes.setdefault(observation, path_id)
        return len(routes) != size

    def tower_choices(self, layout):
        """A positive sighting beats a negative look. Never transfer loot between layouts."""
        seen = self.castle_routes.get(layout, {})
        found = [
            t for t, square in tasks.TOWERS.items() if f"chest at {square}" in seen
        ]
        return (
            found
            or [
                t
                for t, square in tasks.TOWERS.items()
                if f"empty at {square}" not in seen
            ]
            or list(tasks.TOWERS)
        )

    def castle_notes(self, steps):
        """Show only this layout's witnesses and a short list of failed approaches."""
        if not steps or not tactics.at_castle(steps[-1].status, self.castle_depth):
            return ""
        seen = self.castle_routes.get(self.castle_key(steps), {})
        if not seen:
            return ""
        rooms = [s for s in seen if s.startswith("visited ")]
        chests = [s for s in seen if s.startswith(("chest ", "empty "))]
        blocked = [s for s in seen if s.startswith("blocked ")][-6:]
        facts = ", ".join(f"{s} ({seen[s]})" for s in chests + rooms + blocked)
        return (
            "Same Castle layout. " + facts + ". "
            "Visits do not prove a tower was searched. Recheck doors and loot on this timeline. "
            "Try another approach after a repeated block."
        )

    @property
    def castle_depth(self):
        """Only the special level's depth is shared, never its explored map."""
        for level, features in self.levels.items():
            match = re.fullmatch(r"The Dungeons of Doom, level (2[5-9])", level)
            if match and "The castle." in features:
                return int(match[1])
        return None

    def learn(self, path_id, discoveries, overview):
        """Merge what one branch read: its discoveries and its overview."""
        for appearance, identity in identifications(discoveries).items():
            if self.identified.get(appearance) != identity:
                self.witnesses[appearance] = path_id
            self.identified[appearance] = identity
            self.witnesses.setdefault(appearance, path_id)
        for section, levels in sections(overview).items():
            # A shallower fork must not erase a deeper discovery.
            previous = self.sections.get(section)
            if previous and previous != levels:
                bounds = [
                    int(n) for span in (previous, levels) for n in span.split(" to ")
                ]
                levels = f"{min(bounds)} to {max(bounds)}"
            self.sections[section] = levels
        for level, features in level_features(overview).items():
            seen = self.levels.setdefault(level, {})
            for feature in features:
                paths = seen.setdefault(feature, [])
                if path_id not in paths:
                    paths.append(path_id)

    def text(self, path_id=None):
        """What the agent of a path reads: the identifications and the
        dungeon's shape, true for every branch, then the levels as each
        branch saw them."""
        if not (self.identified or self.sections or self.levels):
            return ""
        # A coordinator gets the complete set once for the whole group.
        limit = SHOWN if path_id is not None else None
        lines = ["What every branch of this game found so far."]
        if self.identified:
            lines.append("Identified, true in every branch:")
            for appearance, identity in sorted(self.identified.items())[:limit]:
                witness = self.witnesses.get(appearance)
                source = f" ({witness})" if witness else ""
                lines.append(f"  {appearance} = {identity}{source}")
        if self.sections:
            lines.append("The dungeon:")
            lines += [
                f"  {name}: levels {levels}" for name, levels in self.sections.items()
            ]
        if self.levels:
            lines.append(
                "Level features may differ if branches split before level creation."
                + (f" Your branch is {path_id}." if path_id else "")
            )
            rows = []
            for level, features in sorted(self.levels.items(), key=level_order):
                for feature, paths in features.items():
                    by = "you" if path_id in paths else ", ".join(paths[:3])
                    rows.append(f"  {level}: {feature} ({by})")
            lines += rows[:limit]
        return "\n".join(lines)


def level_order(item):
    section, _, number = item[0].rpartition(", level ")
    return section, int(number) if number.isdigit() else 0


def identifications(rows):
    """Appearance to identity, from the rows of the discoveries window."""
    found = {}
    for row in rows:
        match = (
            DISCOVERY.match(row.strip()) if not row.lstrip().startswith("*") else None
        )
        if match:
            found[match["appearance"]] = match["identity"]
    return found


def sections(rows):
    """Each section of the overview to the levels reached in it."""
    found = {}
    for row in rows:
        match = SECTION.match(row.strip())
        if match:
            found[match["name"]] = match["levels"]
    return found


def level_features(rows):
    """Each level of the overview to the lines under it: "Some fountains,
    a grave.", "Stairs down to The Gnomish Mines.", "Oracle of Delphi."."""
    found, section, level = {}, "", ""
    for row in rows:
        line = row.strip()
        if not line or "--More--" in line:
            continue
        if match := SECTION.match(line):
            section, level = match["name"], ""
        elif match := LEVEL.match(line):
            level = f"{section}, level {match['level']}"
            found.setdefault(level, [])
        elif level and FEATURE.match(line):
            found[level].append(line)
    return found


def knowledge_file(paths_file):
    return f"{paths_file}.knowledge.json"


def load(paths_file):
    name = knowledge_file(paths_file)
    if not os.path.exists(name):
        return Knowledge()
    with open(name, "rb") as f:
        return msgspec.json.decode(f.read(), type=Knowledge)


def save(knowledge, paths_file):
    name = knowledge_file(paths_file)
    temporary = f"{name}.tmp"
    with open(temporary, "wb") as f:
        f.write(msgspec.json.format(msgspec.json.encode(knowledge), indent=1))
    os.replace(temporary, name)
