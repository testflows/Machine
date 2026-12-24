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

"""Tasks: a series of commands the driver plays on its own, inside the
machine, at the machine's speed, until a condition ends it.

The agent outside chooses the task and its limits; the task chooses each
command. Every command is reported as it is played, so each is a step of the
path with its own entry, and a path can branch at any of them.

A request is data:

    {"task": "explore", "limit": 200, "seed": 7,
     "until": ["level", "downstairs"], "hp_below": 0.5}

    act      the commands of `commands`, in order: an agent's action
    sanctum  reach the temple perimeter from the confirmed Sanctum stairs
    castle   follow the fixed interior passages to one tower chest square
    advance  fight through a path, opening doors and stopping at the HP floor
    explore  travel to unexplored places and doors, walk, search and open,
             drawn by weight
    fuzz     every command a player has, drawn by weight
    descend  find the staircase down, travel to it and go down

Every task ends at the end of the game, at a doom, after `limit` commands,
or when the report of a command asks to stop. `until` adds:

    level       the dungeon level changed
    downstairs  the staircase down is in sight
    xl          the hero gained an experience level
    message     a message matched this regular expression

and `topics` stops when a command calls for one of these STRATEGY.md
topics, by heading, or any with "*": the agent takes over where the
strategy has advice.

Every task also stops on danger, whatever the hit points: stoning, sliming,
strangling, food poisoning, illness, hunger at Weak, and the messages that
warn of them.

`style` is how a wandering task plays: cautious, balanced (the default),
aggressive or adventurous; see STYLES. A request overrides a style's
`hp_below`, `fight`, `weights` and `descend`. `hp_below` stops when hit
points fall below that share of the most, 0 never; act stops when a command
costs hit points instead. Exploring fights first: a monster next to the hero
is attacked before any draw, and an aggressive one goes after any monster in
view.

The draws come from `seed`, so a task played again plays the same commands.
"""

from collections import deque
import random
import re

from . import choose
from . import library
from . import screen as screens
from . import strategy

# A topics stop condition that takes any topic STRATEGY.md has.
ANY_TOPIC = "*"

# The most commands a task plays when the request does not say.
COMMANDS = 100
# The most commands the agent's action plays.
ACT_COMMANDS = library.ACTION_COMMANDS

# Explore: what each draw does, by weight. A position is the keys that move
# the cursor of a travel prompt: x jumps to the next place beside an
# unexplored square, d to the next door, and repeating the key goes on to
# the one after, so a draw takes one of the nearest three.
FRONTIER, DOOR = "x", "d"
FRONTIER_CHOICES = 3
EXPLORE = (
    ("frontier", 50),
    ("door", 10),
    ("rush", 15),
    ("search", 10),
    ("open", 5),
    ("kick", 2),
    ("move", 8),
)
SEARCH_COUNTS = (5, 10, 20)
# A monster next to the hero comes before any draw: moving into it attacks a
# hostile one, swaps places with the pet, and asks before attacking a
# peaceful one, which the library answers no.
MONSTERS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ&;:'")
HERO = "@"
STEPS = {
    "h": (-1, 0),
    "l": (1, 0),
    "k": (0, -1),
    "j": (0, 1),
    "y": (-1, -1),
    "u": (1, -1),
    "b": (-1, 1),
    "n": (1, 1),
}
# Danger: what kills unless the agent acts, whatever the hit points. The
# status conditions that end in death, hunger that does, and the messages
# that come before them.
DANGER_CONDITIONS = {"Stone", "Slime", "Strngl", "FoodPois", "TermIll"}
DANGER_HUNGER = {"Weak", "Fainting", "Fainted"}
DANGER_MESSAGES = re.compile(
    r"You are slowing down|Your limbs are stiffening|You feel feverish"
    r"|You don't feel very well|You are turning a little green"
    r"|You find it hard to breathe|You feel deathly sick|You feel very sick"
    r"|You feel weaker|You hear the shrieks of anguish"
)

# Styles: how a wandering task plays, as defaults a request overrides key
# by key. `fight` is "adjacent", a monster next to the hero, or "hunt", any
# monster in view, travelled to. `weights` replaces EXPLORE's weight of each
# kind it names.
STYLES = {
    "cautious": {
        "hp_below": 0.7,
        "fight": "adjacent",
        "weights": {"search": 20, "kick": 0, "rush": 5, "move": 10},
    },
    "balanced": {"hp_below": 0.5, "fight": "adjacent", "weights": {}},
    "aggressive": {
        "hp_below": 0.3,
        "fight": "hunt",
        "weights": {"search": 3, "rush": 20},
    },
    "adventurous": {
        "hp_below": 0.5,
        "fight": "adjacent",
        "weights": {"frontier": 60, "door": 20, "search": 4},
        "descend": True,
    },
}
STYLE = "balanced"
# A monster the game asked before attacking is peaceful: the explorer leaves
# its square alone for this many commands.
REALLY_ATTACK = re.compile(r"Really attack")
PEACEFUL_FOR = 20
# A wandering task that changes nothing on the map for this many commands in
# a row is stuck: the level is explored, or a place cannot be reached.
STALL = 10
EXPLORING = ("explore", "descend")

# Hidden passages. The game's frontier key x counts the rock beside every
# corridor as unexplored, so travel to it never runs out: a map that stops
# changing says exploring is done instead. Then the explorer searches where
# a hidden door or corridor is likeliest, and at every dead end it reaches.
HIDDEN_AFTER = 4
SEARCH_TURNS = 10
SEARCHES_PER_SPOT = 3
# A spot is worth searching with this much unexplored space behind its wall,
# measured this far; spots closer than SPOT_SPACING to a better one are
# covered by its search, which reaches the 8 squares around the hero.
SPOT_BLANK = 4
BEYOND = 30
SPOT_SPACING = 2
SPOTS = 8

# Closed doors: a + with a wall on both sides, in a row or a column, or at
# a corridor. A door is opened from the square straight in front of it; a
# locked one is kicked, never a shop's closed for inventory.
CLOSED_DOOR = "+"
DOOR_TRIES = 3
KICKS = 6
LOCKED = re.compile(r"This door is locked")
SHOP_CLOSED = re.compile(r"Closed for inventory")
# WHAMM is a kick the door withstood: kick again.
BROKEN = re.compile(r"crashes open|bursts open|shatter|You break open|breaks open")
ORTHOGONAL = {"h": (-1, 0), "l": (1, 0), "k": (0, -1), "j": (0, 1)}
FLOOR, CORRIDOR, BLANK = ".", "#", " "
WALLS = "|-"
# What the hero can step on, as far as the map shows: floor, corridor,
# stairs, fountains, altars, objects, open doors and monsters.
WALKABLE = set('.#<>{_)[%?/=!("*$`^') | MONSTERS
# A travel the game cuts short, by a monster coming into view, is repeated
# this many times at most.
TRAVEL_TRIES = 3


def draw(rng, weighted):
    names = [name for name, _ in weighted]
    return rng.choices(names, weights=[weight for _, weight in weighted], k=1)[0]


def travel_to(key, rng):
    """A travel position: the key one to three times, then pick."""
    return key * rng.randint(1, FRONTIER_CHOICES) + library.PICK


# What holds on a screen, as tokens a task compares with its start.
DANGER, TOPIC, DOWNSTAIRS = "danger:", "topic:", "downstairs"


def holding(screen, messages):
    """The conditions that hold after a command: each danger, each strategy
    topic, and the staircase down in sight. A message holds only for the
    command that showed it."""
    found = set()
    status = screen.status
    if status is not None:
        found |= {DANGER + c for c in DANGER_CONDITIONS.intersection(status.conditions)}
        if status.hunger in DANGER_HUNGER:
            found.add(DANGER + status.hunger)
    found |= {DANGER + m for m in messages if DANGER_MESSAGES.search(m)}
    found |= {TOPIC + t for t in strategy.topics(screen, messages)}
    if screen.mode == screens.MAP and screen.find(">"):
        found.add(DOWNSTAIRS)
    return found


def hero_of(screen):
    """Prefer the game cursor among soldiers. Never guess between multiple @s."""
    if screen.hero_cursor and at(screen, screen.hero_cursor) == HERO:
        return screen.hero_cursor
    heroes = screen.find(HERO)
    return heroes[0] if len(heroes) == 1 else None


def monsters(screen, spared):
    """The squares of monsters to fight on the map: not the pet, and not a
    square in `spared`."""
    return [
        (column, row)
        for row in screens.MAP_ROWS
        if row < len(screen.rows)
        for column, character in enumerate(screen.rows[row])
        if character in MONSTERS
        and (column, row) not in screen.pets
        and (column, row) not in spared
    ]


def nearest(hero, squares):
    return min(squares, key=lambda s: max(abs(s[0] - hero[0]), abs(s[1] - hero[1])))


def direction_to(hero, square):
    """The direction of a square next to the hero, or None."""
    step = (square[0] - hero[0], square[1] - hero[1])
    return next((d for d, delta in STEPS.items() if delta == step), None)


def neighbors(square):
    """The squares around a square that are on the map."""
    column, row = square
    for dx, dy in STEPS.values():
        x, y = column + dx, row + dy
        if y in screens.MAP_ROWS and 0 <= x < screens.COLS:
            yield x, y


def at(screen, square):
    """What the map shows at a square: blank past the end of a row."""
    column, row = square
    line = screen.rows[row] if row < len(screen.rows) else ""
    return line[column] if column < len(line) else BLANK


def at_dead_end(screen, hero):
    """The hero stands in a corridor with one way out: where a corridor
    stops, a hidden one goes on."""
    around = [at(screen, square) for square in neighbors(hero)]
    if FLOOR in around:
        return False
    return sum(c in WALKABLE for c in around) <= 1


def blank_behind(screen, square, step):
    """How many blank squares lie past a square, along a step."""
    (x, y), (dx, dy), count = square, step, 0
    for _ in range(BEYOND):
        x, y = x + dx, y + dy
        if y not in screens.MAP_ROWS or not 0 <= x < screens.COLS:
            break
        if at(screen, (x, y)) != BLANK:
            break
        count += 1
    return count


def spot_worth(screen, square):
    """How much unexplored space a search here may open: past a wall beside
    a floor square, or past the blank end of a corridor. 0 for none."""
    here = at(screen, square)
    if here == CORRIDOR and sum(at(screen, s) != BLANK for s in neighbors(square)) > 1:
        return 0
    best = 0
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        wall = (square[0] + dx, square[1] + dy)
        if wall[1] not in screens.MAP_ROWS or not 0 <= wall[0] < screens.COLS:
            continue
        beside = at(screen, wall)
        if (here == FLOOR and beside in WALLS) or (
            here == CORRIDOR and beside == BLANK
        ):
            best = max(best, blank_behind(screen, wall, (dx, dy)))
    return best if best >= SPOT_BLANK else 0


def search_spots(screen):
    """Where a hidden door or corridor is likeliest, best first."""
    scored = sorted(
        (
            (spot_worth(screen, (x, y)), (x, y))
            for y in screens.MAP_ROWS
            if y < len(screen.rows)
            for x, c in enumerate(screen.rows[y])
            if c in (FLOOR, CORRIDOR)
        ),
        reverse=True,
    )
    picked = []
    for worth, square in scored:
        if not worth or len(picked) == SPOTS:
            break
        if all(
            max(abs(square[0] - p[0]), abs(square[1] - p[1])) > SPOT_SPACING
            for p in picked
        ):
            picked.append(square)
    return picked


def closed_doors(screen):
    """The closed doors the map shows: a + set in a wall, or beside a
    corridor. A spellbook on the floor is a + among floor."""
    found = []
    for y in screens.MAP_ROWS:
        if y >= len(screen.rows):
            break
        for x, c in enumerate(screen.rows[y]):
            if c != CLOSED_DOOR:
                continue
            row = at(screen, (x - 1, y)) in WALLS and at(screen, (x + 1, y)) in WALLS
            column = at(screen, (x, y - 1)) in WALLS and at(screen, (x, y + 1)) in WALLS
            corridor = CORRIDOR in (at(screen, s) for s in neighbors((x, y)))
            if row or column or corridor:
                found.append((x, y))
    return found


def door_front(screen, door, hero):
    """The square straight in front of a door the hero can stand on, and
    the direction from it to the door, or None."""
    for direction, (dx, dy) in ORTHOGONAL.items():
        stand = (door[0] - dx, door[1] - dy)
        if stand == hero or at(screen, stand) in (FLOOR, CORRIDOR):
            return stand, direction
    return None


def map_of(screen):
    """What the map shows with the monsters taken out: what exploring
    changes."""
    return tuple(
        "".join(" " if c in MONSTERS else c for c in screen.rows[row])
        for row in screens.MAP_ROWS
        if row < len(screen.rows)
    )


def mark_cursor(game):
    """Record only a map cursor resting on @, never a menu or targeting cursor."""
    terminal = getattr(game, "terminal", None)
    if terminal is not None and game.screen.mode == screens.MAP:
        point = (terminal.cursor.x, terminal.cursor.y)
        if point[1] in screens.MAP_ROWS and at(game.screen, point) == HERO:
            game.screen.hero_cursor = point


class Task:
    """One task: its request, the game, and the report each command goes to.
    `report(done)` returns True when the task must stop."""

    def __init__(self, game, request, report):
        self.game = game
        self.request = request
        self.report = report
        self.rng = random.Random(request.get("seed", 0))
        self.budget = request.get("limit", COMMANDS)
        self.until = set(request.get("until", ()))
        name = request.get("style", STYLE)
        if name not in STYLES:
            raise library.GameError(f"no style {name!r}, one of {list(STYLES)}")
        style = STYLES[name]
        wanders = request.get("task") != "act"
        self.hp_below = request.get("hp_below", style["hp_below"] if wanders else None)
        self.fight = request.get("fight", style["fight"])
        weights = style["weights"] | request.get("weights", {})
        self.weights = tuple(
            (kind, weights.get(kind, weight)) for kind, weight in EXPLORE
        )
        self.descends = request.get("descend", style.get("descend", False))
        self.topics = {
            t if t == ANY_TOPIC else strategy.slug(t) for t in request.get("topics", ())
        }
        self.message = (
            re.compile(request["message"]) if request.get("message") else None
        )
        screen = game.screen or game.read()
        self.start = screen.status
        # Only a task that explores is stuck when the map stays the same:
        # fuzz plays commands that show things and change nothing.
        self.explores = request.get("task") in EXPLORING
        # What holds already when the task starts stops nothing: only a
        # change does, or the task would stop at its first command.
        self.baseline = holding(screen, ())
        self.peaceful = {}
        # The searches made at each square, and the doors tried, by level.
        self.searched = {}
        self.doors = {}
        self.last_map = map_of(screen)
        self.unchanged = 0
        self.played = 0
        self.stopped = ""

    def play(self, command, **kwargs):
        """Play a command, report it, and set why the task stops, "" to go
        on."""
        before = self.game.screen.status
        done = library.play(self.game, command, **kwargs)
        mark_cursor(self.game)
        self.played += 1
        if self.report(done):
            self.stopped = "asked to stop"
        else:
            self.stopped = (
                library.stop_reason(
                    done,
                    (
                        before.hp
                        if before and self.request.get("stop_on_damage")
                        else None
                    ),
                )
                or self.reached(done)
                or library.hazard(before, done.screen.status, done.messages, command)
            )
        if (
            not self.stopped
            and self.request.get("resupply")
            and done.command in ("move", "travel", "rush", "up", "down")
            and any(SUPPLY.search(m) for m in done.messages)
        ):
            self.stopped = "Supplies underfoot. If safe, look and pickup useful items before moving."
        if not self.stopped and self.explores:
            self.stopped = self.stalled(done)
        if not self.stopped and self.played >= self.budget:
            self.stopped = f"played {self.played} commands"
        return done

    def stalled(self, done):
        """Why a wandering task is stuck, or ""."""
        now = map_of(done.screen)
        self.unchanged = self.unchanged + 1 if now == self.last_map else 0
        self.last_map = now
        if self.unchanged >= STALL:
            return f"the map did not change in {STALL} commands"
        return ""

    def reached(self, done):
        """The condition of `until` the command reached, or ""."""
        status, start = done.screen.status, self.start
        if status is None or start is None:
            return ""
        new = holding(done.screen, done.messages) - self.baseline
        danger = sorted(t[len(DANGER) :] for t in new if t.startswith(DANGER))
        if danger:
            return f"danger: {', '.join(danger)}"
        if "level" in self.until and (status.dlvl, status.area) != (
            start.dlvl,
            start.area,
        ):
            return "reached " + (status.area or f"Dlvl {status.dlvl}")
        if "xl" in self.until and status.xl > start.xl:
            return f"reached XL {status.xl}"
        if "downstairs" in self.until and DOWNSTAIRS in new:
            return "the staircase down is in sight"
        if self.hp_below and status.hp < self.hp_below * status.hpmax:
            return f"hit points fell to {status.hp} of {status.hpmax}"
        if self.topics:
            found = [t[len(TOPIC) :] for t in new if t.startswith(TOPIC)]
            wanted = [t for t in found if ANY_TOPIC in self.topics or t in self.topics]
            if wanted:
                return f"strategy: {', '.join(sorted(wanted))}"
        if self.message:
            for message in done.messages:
                if self.message.search(message):
                    return f"message: {message}"
        return ""

    def explore_once(self):
        """Fight a monster next to the hero, else one draw of exploring."""
        screen = self.game.screen
        hero = hero_of(screen)
        spared = {
            s for s, at in self.peaceful.items() if self.played - at < PEACEFUL_FOR
        }
        foes = monsters(screen, spared) if hero else []
        beside = [foe for foe in foes if direction_to(hero, foe)]
        if beside:
            done = self.play("move", direction=direction_to(hero, beside[0]))
            if any(REALLY_ATTACK.search(m) for m in done.messages):
                self.peaceful[beside[0]] = self.played
            return done
        if self.fight == "hunt" and foes:
            column, row = nearest(hero, foes)
            return self.travel(library.position_of(column, row, hero))
        if self.descends and screen.find(">"):
            return self.go_down()
        if hero and self.unchanged >= HIDDEN_AFTER and self.open_door(hero):
            return
        if hero and (at_dead_end(screen, hero) or self.unchanged >= HIDDEN_AFTER):
            if self.search_hidden(hero):
                return
        kind = draw(self.rng, self.weights)
        if kind == "frontier":
            return self.travel(travel_to(FRONTIER, self.rng))
        if kind == "door":
            if hero and self.open_door(hero):
                return
            return self.travel(travel_to(DOOR, self.rng))
        if kind == "search":
            return self.play("search", count=self.rng.choice(SEARCH_COUNTS))
        return self.play(kind, direction=self.rng.choice(library.DIRECTIONS))

    def open_door(self, hero):
        """Open the nearest closed door not tried DOOR_TRIES times, from the
        square straight in front of it, and kick it while it is locked.
        Whether it played."""
        screen = self.game.screen
        level = screen.status.dlvl if screen.status else 0
        doors = sorted(
            closed_doors(screen),
            key=lambda d: max(abs(d[0] - hero[0]), abs(d[1] - hero[1])),
        )
        for door in doors:
            if self.doors.get((level, door), 0) >= DOOR_TRIES:
                continue
            front = door_front(screen, door, hero)
            if front is None:
                continue
            self.doors[(level, door)] = self.doors.get((level, door), 0) + 1
            stand, direction = front
            if stand != hero:
                self.travel(library.position_of(*stand, hero))
                if self.stopped or hero_of(self.game.screen) != stand:
                    return True
            done = self.play("open", direction=direction)
            for _ in range(KICKS):
                if self.stopped or not any(LOCKED.search(m) for m in done.messages):
                    break
                if any(SHOP_CLOSED.search(m) for m in done.messages):
                    break
                done = self.play("kick", direction=direction)
                if any(BROKEN.search(m) for m in done.messages):
                    break
            self.unchanged = 0
            return True
        return False

    def search_hidden(self, hero):
        """Search at a dead end the hero stands at, else at the best spot
        not searched out, travelled to. Whether it played: when every spot
        is searched out it plays nothing, and the stall stop may end the
        task."""
        screen = self.game.screen
        level = screen.status.dlvl if screen.status else 0
        here = [hero] if at_dead_end(screen, hero) else []
        for spot in here + search_spots(screen):
            if self.searched.get((level, spot), 0) >= SEARCHES_PER_SPOT:
                continue
            self.searched[(level, spot)] = self.searched.get((level, spot), 0) + 1
            if spot != hero:
                self.travel(library.position_of(*spot, hero))
                if self.stopped or hero_of(self.game.screen) != spot:
                    return True
            self.play("search", count=SEARCH_TURNS)
            # A search is progress while spots remain: not a stall.
            self.unchanged = 0
            return True
        return False

    def go_down(self):
        """Travel to the staircase down in sight and go down. Whether the
        hero is a level deeper."""
        dlvl = self.game.screen.status.dlvl if self.game.screen.status else 0
        self.travel(library.target(">"))
        if self.stopped:
            return False
        done = self.play("down")
        status = done.screen.status
        return bool(status and status.dlvl > dlvl)

    def travel(self, position):
        """Travel to a place, again while a monster cuts it short."""
        done = None
        for _ in range(TRAVEL_TRIES):
            before = self.game.screen.rows
            done = self.play("travel", position=position)
            if self.stopped or done.screen.rows == before:
                break
            if not any("You stop" in m or "interrupt" in m for m in done.messages):
                break
        return done


BLOCKED = re.compile(
    r"door is (?:locked|closed)|bump into|cannot move|can.t move|can.t go|"
    r"cannot pass|can.t pass|solid rock|too hard to dig|wall is too hard|"
    r"door holds firm|can.t get there|no way to get there",
    re.I,
)


SUPPLY = re.compile(
    r"things that are here|several objects here|many objects here|"
    r"you see here [^.!?]*?\b(?:wands?|scrolls?|potions?|rings?|ration|pancake|lembas|pick-axe|unicorn horn|lizard corpse|towel|blindfold|key|boots|cloak|shield|gloves|amulet|bag|stethoscope|lamp|tin opener|skeleton key)\b",
    re.I,
)


def act(task):
    """The agent's commands, in order. The action stops after the command
    that costs hit points, as well as when the task would."""
    if len(task.request.get("commands", [])) > 8:
        task.until.add("level")
    for request in task.request.get("commands", [])[:ACT_COMMANDS]:
        hp = task.game.screen.status.hp if task.game.screen.status else None
        done = task.play(
            request["command"],
            yn_default="y" if request.get("yes") else None,
            wish=request.get("wish"),
            enter_planes=request.get("enter_planes", False),
            **{n: request[n] for n in library.ARGUMENTS if n in request},
        )
        task.stopped = task.stopped or library.stop_reason(done, hp)
        if (
            not task.stopped
            and done.command == "move"
            and any(BLOCKED.search(m) for m in done.messages)
        ):
            task.stopped = "blocked movement, inspect the route"
        if task.stopped:
            return
    task.stopped = task.stopped or "played every command"


# A route describes squares, not attacks. Keep the same next square until
# the hero actually steps onto it. The guest reports every intervening command.
ADVANCE_LIMIT = 64
INTERRUPT = re.compile(
    r"really attack|peaceful|closed for inventory|cockatrice|chickatrice|"
    r"mind flayer|brain (?:is eaten|sucked)|wraps? (?:itself |its tentacles )?around|"
    r"engulfs? you|swallows? you|you are (?:grabbed|held)|you feel (?:weaker|less experienced)|"
    r"your life|your medallion|you return to life|you are saved|you are disarmed|you are being crushed|"
    r"you are empty.handed|you turn to stone|you feel a change|you polymorph|"
    r"you see here .*chest|you find .*trap|trap door|magic portal|wand of wishing",
    re.I,
)


# NetHack 3.6 castle.des, in terminal coordinates (map origin 8,4).
# Only traverse the interior, never the moat, storerooms or dragon chambers.
TOWERS = {"NW": (12, 6), "SE": (66, 18), "NE": (66, 6), "SW": (12, 18)}
CASTLE_DOORS = {(23, 12), (34, 12), (46, 12), (40, 8), (40, 16)} | {
    (x, y) for x in (15, 63) for y in (7, 17)
}
CASTLE_FLOOR = (
    {(x, 12) for x in range(15, 65)}
    | {(x, y) for x in range(10, 69) for y in (7, 17)}
    | {(x, y) for x in (*range(10, 15), *range(64, 69)) for y in (6, 18)}
    | {(x, y) for x in (*range(15, 23), *range(35, 46)) for y in range(9, 16)}
    | CASTLE_DOORS
)


def castle_path(screen, start, goal):
    """Shortest cardinal route on the fixed map, avoiding visible hazards."""
    flying = "Lev" in screen.status.conditions
    queue = deque([(start, "")])
    seen = {start}
    while queue:
        point, path = queue.popleft()
        if point == goal:
            return path
        for key in "kjhl":
            dx, dy = STEPS[key]
            target = point[0] + dx, point[1] + dy
            if target in seen or target not in CASTLE_FLOOR:
                continue
            seen.add(target)
            glyph = at(screen, target)
            if (
                target in screen.pets
                or glyph in "ch}0"
                or (glyph == "^" and not flying)
            ):
                continue
            if target[1] == 12 and target[0] > 46 and not flying:
                continue
            queue.append((target, path + key))
    return None


def castle_land(task, hero):
    """Remove only a freshly verified levitation ring on a dry approach."""
    if hero not in {(40, 9), (40, 15), (40, 7), (40, 17)}:
        return "land manually on confirmed dry floor"
    inventory = task.play("inventory")
    if task.stopped:
        return task.stopped
    rings = [
        match[1]
        for page in inventory.windows
        for line in page
        if (
            match := re.search(
                r"^\s*([a-zA-Z]) - [^()]*\bring of levitation (?:\(on (?:left|right) hand\))",
                line,
            )
        )
        and not re.search(r"\b(?:cursed|named|called)\b", line)
    ]
    if len(rings) != 1 or hero_of(task.game.screen) != hero:
        return "check levitation source before landing"
    before = task.game.screen.status
    done = task.play("remove", item=rings[0])
    after = done.screen.status
    if task.stopped:
        return task.stopped
    if (
        not after
        or after.conditions
        or after.hp < before.hp
        or after.hunger != before.hunger
        or hero_of(done.screen) != hero
        or INTERRUPT.search(" ".join(done.messages))
    ):
        return "check landing before proceeding"
    return ""


def castle(task):
    """Take one tower objective from a confirmed Castle interior position."""
    tower = task.request.get("tower")
    if tower not in TOWERS:
        raise library.GameError("castle needs NW, NE, SW or SE")
    if (
        not task.start
        or task.start.area
        or not 25 <= task.start.dlvl <= 29
        or task.start.dlvl != task.request.get("castle_depth")
    ):
        task.stopped = "Castle level unconfirmed"
        return
    task.until.update(("level", "xl"))
    task.budget = min(task.budget, ADVANCE_LIMIT)
    task.hp_below = max(0.5, task.request.get("hp_below", 0.7))
    task.request.setdefault("kick_locked", True)
    mark_cursor(task.game)
    if hero_of(task.game.screen) is None:
        task.play("redraw")
    while not task.stopped:
        screen = task.game.screen
        hero = hero_of(screen)
        if hero not in CASTLE_FLOOR:
            task.stopped = "reach the atrium or throne room first"
            return
        if hero == TOWERS[tower]:
            task.play("look")
            task.stopped = task.stopped or f"inspect {tower} chest square {hero}"
            return
        path = castle_path(screen, hero, TOWERS[tower])
        if not path:
            task.stopped = "check route for hazards or missing levitation"
            return
        task.stopped = advance_square(task, path[0])


# NetHack 3.6.7 dat/gehennom.des. Only follow the approach verified from
# the stairs. The temple door is random and the fire-trap ring is excluded.
SANCTUM_STAIRS = (65, 17)
SANCTUM_DOORS = {(66, 14), (63, 12), (56, 14), (48, 14), (42, 8), (37, 9)}
SANCTUM_TARGETS = {"north": (26, 8), "center": (26, 10), "south": (26, 13)}
SANCTUM_FLOOR = {
    (x, y)
    for left, right, top, bottom in (
        (65, 67, 15, 18),
        (63, 64, 17, 18),
        (66, 66, 11, 14),
        (62, 67, 11, 11),
        (63, 63, 12, 12),
        (52, 64, 13, 13),
        (56, 56, 14, 16),
        (53, 56, 15, 16),
        (47, 56, 17, 17),
        (47, 49, 15, 16),
        (48, 48, 14, 14),
        (44, 50, 8, 13),
        (43, 43, 8, 11),
        (36, 42, 8, 8),
        (37, 37, 9, 10),
        (26, 37, 10, 10),
        (26, 34, 8, 13),
        (26, 32, 6, 7),
        (26, 34, 14, 15),
    )
    for x in range(left, right + 1)
    for y in range(top, bottom + 1)
}
SANCTUM_STAGES = (
    "outside approach",
    "stairs",
    "eastern passage",
    "southern passage",
    "graveyard",
    "western passage",
    "courtyard passage",
    "courtyard",
    "temple perimeter",
    "temple entrance",
    "inside temple",
    "high priest defeated",
)


def sanctum_zone(square):
    """Rate the actual position, including backtracking through the southern loop."""
    if not square:
        return 0
    x, y = square
    if 17 <= x <= 23 and 9 <= y <= 12:
        return 10
    if 16 <= x <= 24 and 8 <= y <= 13:
        return 9
    if x <= 26:
        return 8
    if x <= 34:
        return 7
    if x <= 37 and y >= 9:
        return 6
    if x <= 42:
        return 5
    if x <= 51 and y <= 14:
        return 4
    if x <= 58 and y >= 14:
        return 3
    if y <= 14:
        return 2
    return 1


def sanctum_path(screen, start, goal):
    """Use only cardinal moves through known corridors, avoiding visible hazards."""
    if start not in SANCTUM_FLOOR:
        return None
    queue = deque([(start, "")])
    seen = {start}
    while queue:
        point, path = queue.popleft()
        if point == goal:
            return path
        # Turn toward the assigned lane before reaching the stopping column.
        for key in "kjhl" if point[0] <= 34 else "hkjl":
            dx, dy = STEPS[key]
            target = point[0] + dx, point[1] + dy
            if target in seen or target not in SANCTUM_FLOOR:
                continue
            seen.add(target)
            glyph = at(screen, target)
            if (
                target in screen.pets
                or glyph in "ch}0^"
                or (glyph in WALLS and target not in SANCTUM_DOORS)
            ):
                continue
            queue.append((target, path + key))
    return None


def sanctum(task):
    """Follow a verified Sanctum approach. Leave the variable temple to the agent."""
    if (
        not task.start
        or task.start.area
        or not 45 <= task.start.dlvl <= 53
        or task.start.dlvl != task.request.get("sanctum_depth")
    ):
        task.stopped = "Sanctum arrival unconfirmed"
        return
    goal = SANCTUM_TARGETS.get(task.request.get("approach", "center"))
    if not goal:
        raise library.GameError("sanctum needs a north, center or south approach")
    task.until.update(("level", "xl"))
    task.budget = min(task.budget, ADVANCE_LIMIT)
    task.hp_below = max(0.5, task.request.get("hp_below", 0.7))
    mark_cursor(task.game)
    if hero_of(task.game.screen) is None:
        task.play("redraw")
    searched = set()
    while not task.stopped:
        screen = task.game.screen
        hero = hero_of(screen)
        if hero and sanctum_zone(hero) >= 8:
            task.stopped = (
                "Inspect temple walls for a secret door from outside the fire traps"
            )
            return
        path = sanctum_path(screen, hero, goal)
        if not path:
            task.stopped = "Inspect Sanctum route for hazards or unexpected position"
            return
        dx, dy = STEPS[path[0]]
        target = hero[0] + dx, hero[1] + dy
        if target in SANCTUM_DOORS and at(screen, target) in WALLS:
            if (
                target in searched
                or screen.status.hp <= task.hp_below * screen.status.hpmax
                or set(screen.status.conditions) - {"Lev"}
                or screen.status.hunger not in ("", "Satiated")
            ):
                task.stopped = f"Inspect hidden passage at {target}"
                return
            searched.add(target)
            done = task.play("search", count=5)
            if not task.stopped and (
                done.messages
                or not done.screen.status
                or done.screen.status.hp < screen.status.hp
                or done.screen.status.conditions != screen.status.conditions
                or done.screen.status.hunger != screen.status.hunger
            ):
                task.stopped = "Check search result before continuing"
            continue
        task.stopped = advance_square(task, path[0])


# The upper bend in each wing is open floor. The gates are fixed.
ASTRAL_DOORS = {
    (39, 19),
    (39, 13),
    (39, 10),
    (25, 14),
    (53, 14),
    (13, 11),
    (19, 11),
    (59, 11),
    (65, 11),
}


def blind_temple_step(screen, hero, direction):
    """Follow only the straight passages shown on the Astral temple map."""
    if not hero or not screen.status or "Blind" not in screen.status.conditions:
        return False
    x, y = hero
    if x == 39 and 8 <= y <= 19 or x in (25, 53) and 12 <= y <= 14:
        return direction == "k"
    if y == 11 and (10 <= x <= 19 or 59 <= x <= 68):
        return direction == ("h" if x < 39 else "l")
    return False


def advance(task):
    """Carry out one bounded tactical objective without guessing a new route."""
    path = task.request.get("path", "")
    if not re.fullmatch("[hjklyubn]{1,32}", path):
        raise library.GameError("advance needs 1 to 32 movement directions")
    task.until.update(("level", "xl"))
    task.budget = min(task.budget, ADVANCE_LIMIT)
    task.astral = bool(
        task.request.get("astral")
        and task.game.screen.status
        and task.game.screen.status.area == "Astral Plane"
    )
    if task.astral:
        task.budget = min(task.budget, 12)
        task.hp_below = max(0.05, task.request.get("hp_below", 0.2))
    else:
        task.hp_below = max(0.5, task.request.get("hp_below", 0.7))
    mark_cursor(task.game)
    for direction in path:
        task.stopped = advance_square(task, direction)
        if task.stopped:
            return
    task.stopped = "advance complete"


def advance_square(task, direction):
    """Move normally so NetHack still asks before attacking a peaceful monster."""
    hero = hero_of(task.game.screen)
    if not hero:
        return "hero location uncertain"
    dx, dy = STEPS[direction]
    target = hero[0] + dx, hero[1] + dy
    if target not in neighbors(hero):
        return "map edge"
    astral = getattr(task, "astral", False)
    gate = astral and target in ASTRAL_DOORS
    if astral and direction not in ORTHOGONAL and (gate or hero in ASTRAL_DOORS):
        return "align with the temple door"
    castle_order = task.request["task"] == "castle"
    sanctum_order = task.request["task"] == "sanctum"
    locked = opened = yielded = False
    kicks = 0
    for _ in range(16):
        screen = task.game.screen
        status = screen.status
        if not status or status.hp <= task.hp_below * status.hpmax:
            return "HP threshold reached"
        allowed = {"Lev", "Fly", "Blind"} if astral else {"Lev"}
        if set(status.conditions) - allowed or status.hunger not in ("", "Satiated"):
            return "check health or hunger"
        glyph = at(screen, target)
        if target in screen.pets or glyph in "ch":
            return f"inspect creature at {target}"
        command = "move"
        if glyph == CLOSED_DOOR:
            if direction not in ORTHOGONAL or (
                target not in closed_doors(screen)
                and not gate
                and not (castle_order and target in CASTLE_DOORS)
                and not (sanctum_order and target in SANCTUM_DOORS)
            ):
                return f"inspect possible door at {target}"
            if locked:
                if (
                    castle_order
                    and "Lev" in status.conditions
                    and task.request["kick_locked"]
                ):
                    if reason := castle_land(task, hero):
                        return reason
                    continue
                if (
                    not task.request.get("kick_locked")
                    or "Lev" in status.conditions
                    or kicks >= KICKS
                ):
                    return f"locked door at {target}"
                command = "kick"
                kicks += 1
            else:
                command = "open"
        elif not (
            glyph in MONSTERS
            or glyph in '@.#%)[!$*?=/"'
            or (glyph == "}" and "Lev" in status.conditions)
            or (
                castle_order
                and (
                    (glyph in " 12345" and target not in CASTLE_DOORS)
                    or (
                        glyph in WALLS and target in CASTLE_DOORS and target != (46, 12)
                    )
                    or (glyph == "(" and target == TOWERS[task.request["tower"]])
                    or (
                        glyph == "^"
                        and "Lev" in status.conditions
                        and target[1] == 12
                        and target[0] > 46
                    )
                    or (glyph == "\\" and target == (44, 12))
                )
            )
            or (astral and glyph in "12345_")
            or (astral and glyph == " " and blind_temple_step(screen, hero, direction))
            or (gate and glyph in "-|")
            or (sanctum_order and target in SANCTUM_FLOOR and glyph in " 12345(<")
            or (opened and glyph in WALLS)
        ):
            return f"inspect terrain at {target}"
        if astral and glyph == "D" and task.request.get("reserve_ray"):
            return f"inspect adjacent dragon at {target} before using the death ray"
        done = task.play(command, direction=direction)
        if task.stopped:
            return task.stopped
        # Let a peaceful priest step out of a narrow lane. Never confirm
        # an attack or wait repeatedly while enemies surround the hero.
        if (
            astral
            and command == "move"
            and not yielded
            and status.hp * 3 >= status.hpmax
            and REALLY_ATTACK.search(" ".join(done.messages))
            and done.screen.status == status
            and hero_of(done.screen) == hero
        ):
            yielded = True
            done = task.play("wait")
            if task.stopped:
                return task.stopped
        after = done.screen.status
        if not after or done.screen.mode != screens.MAP:
            return "check screen"
        if after.hp <= task.hp_below * after.hpmax:
            return "HP threshold reached"
        if (status.hp - after.hp) * 5 >= status.hpmax:
            return "heavy damage"
        if (
            after.conditions != status.conditions
            or after.hunger != status.hunger
            or after.in_ < status.in_
            or after.xl < status.xl
            or after.hpmax < status.hpmax
        ):
            return "health or attributes changed"
        messages = " ".join(done.messages)
        if INTERRUPT.search(messages) or done.wished:
            return "inspect encounter"
        position = hero_of(done.screen)
        if (castle_order or sanctum_order or astral) and position is None:
            # A volley of --More-- messages can leave the cursor off the map.
            refreshed = task.play("redraw")
            if task.stopped:
                return task.stopped
            position = hero_of(refreshed.screen)
        if position == target and command == "move":
            return ""
        if position != hero:
            return "position changed unexpectedly"
        if done.command == "wait":
            if after.hp < status.hp or at(done.screen, target) not in ".#%_":
                return "inspect occupied lane after waiting"
            continue
        if command == "move" and (
            BLOCKED.search(messages) or after.turn == status.turn and not messages
        ):
            return f"blocked at {target}"
        if command in ("open", "kick"):
            locked = locked or bool(LOCKED.search(messages))
            opened = bool(BROKEN.search(messages) or "door opens" in messages.lower())
            if not locked and not opened and at(done.screen, target) == CLOSED_DOOR:
                return f"door resisted at {target}"
    return f"no passage after 16 commands toward {target}"


def route(task):
    """Follow a short explicit route, rechecking position and hazards every step."""
    directions = task.request.get("path", "")
    if not re.fullmatch("[hjklyubn]{1,32}", directions):
        raise library.GameError("route needs 1 to 32 movement directions")
    task.until.add("level")
    mark_cursor(task.game)
    for direction in directions:
        screen = task.game.screen
        status = screen.status
        hero = hero_of(screen)
        if (
            not hero
            or not status
            or status.hp < status.hpmax * max(task.hp_below or 0, 0.7)
            or (
                set(status.conditions) - {"Lev"}
                or status.hunger not in ("", "Satiated")
            )
        ):
            task.stopped = "check position or health before continuing"
            return
        dx, dy = STEPS[direction]
        target = (hero[0] + dx, hero[1] + dy)
        terrain = ".#" + ("}" if "Lev" in status.conditions else "")
        if task.request.get("return_route"):
            terrain = ".#<"
        if (
            target not in neighbors(hero)
            or at(screen, target) not in terrain
            or target in screen.pets
        ):
            task.stopped = f"inspect route obstacle at {target}"
            return
        done = task.play("move", direction=direction)
        if task.stopped:
            return
        after = done.screen.status
        if (
            not after
            or after.hp < status.hp
            or after.conditions != status.conditions
            or hero_of(done.screen) != target
            or any(done.messages)
        ):
            task.stopped = "route interrupted, inspect the screen"
            return
    task.stopped = "route complete"


def explore(task):
    while not task.stopped:
        task.explore_once()


def fuzz(task):
    while not task.stopped:
        command, args = choose.random(task.rng, task.game.screen)
        if command is None:
            task.stopped = f"the game waits for {task.game.screen.mode}"
            return
        task.play(command, **args)


def descend(task):
    """Go down a level: travel to the staircase down when it is in sight,
    and explore until it is."""
    while not task.stopped:
        if not task.game.screen.find(">"):
            task.explore_once()
        elif task.go_down():
            task.stopped = (
                task.stopped or f"reached Dlvl {task.game.screen.status.dlvl}"
            )
        elif not task.stopped:
            task.explore_once()


TASKS = {
    "act": act,
    "route": route,
    "advance": advance,
    "castle": castle,
    "sanctum": sanctum,
    "explore": explore,
    "fuzz": fuzz,
    "descend": descend,
}


def run(game, request, report):
    """Play the task a request names. Why it stopped, and how many commands
    it played."""
    task = Task(game, request, report)
    if request.get("task") not in TASKS:
        raise library.GameError(
            f"no task {request.get('task')!r}, one of {list(TASKS)}"
        )
    if game.screen.mode != screens.MAP:
        raise library.GameError(
            f"a task starts on the map, the game waits for {game.screen.mode}"
        )
    TASKS[request["task"]](task)
    return task.stopped, task.played
