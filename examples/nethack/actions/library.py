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

"""Every command NetHack 3.6.7 gives a player, and how to play it, with no
test framework: the same code plays the game from outside the machine,
through the Python SDK, and from inside it, in the driver.

The list is the game's own: the commands of `dat/hh` and the extended
commands of `extcmdlist` in `src/cmd.c`, without the wizard mode ones. Each
command is a `Command`: the keys that start it, the arguments it takes, and
whether it is safe to play, and `run` plays it. A command starts from the map
and ends there: the prompts it raises on the way are answered from its
arguments, and a prompt it has no answer for is cancelled with Escape.

Keys a command sends are recorded in the order sent, prompt answers
included, so a recorded command replays exactly.

A game is anything with `keys(keys)`, which sends keys and returns the screen
the game drew for them, `settle()`, `screen` and `wished`.
"""

import re
import time

import msgspec

from . import screen as screens

ESCAPE = "\x1b"
ENTER = "\r"

# The eight directions, with the hjklyubn keys of a game without number_pad.
DIRECTIONS = ("h", "j", "k", "l", "y", "u", "b", "n")
# A direction prompt also takes up, down and self.
PROMPT_DIRECTIONS = DIRECTIONS + ("<", ">", ".")
# Keys that move the cursor 8 squares at a position prompt.
FAR = {d: d.upper() for d in DIRECTIONS}

# Position prompt keys that jump the cursor to a kind of place.
TARGETS = {
    "<": "staircase up",
    ">": "staircase down",
    "_": "altar",
    "m": "next monster",
    "M": "previous monster",
    "o": "next object",
    "O": "previous object",
    "d": "next door or doorway",
    "D": "previous door or doorway",
    "x": "next unexplored place",
    "X": "previous unexplored place",
    "a": "next anything",
    "A": "previous anything",
    "@": "the hero",
}
# The key that picks the place under the cursor, and every key that does.
PICK = "."
PICK_KEYS = ".,;:"

# Object classes, as the inventory commands take them.
CLASSES = {
    ")": "weapons",
    "[": "armor",
    "=": "rings",
    '"': "amulets",
    "(": "tools",
    "%": "food",
    "!": "potions",
    "?": "scrolls",
    "+": "spellbooks",
    "/": "wands",
    "$": "gold",
    "*": "gems",
    "`": "boulders and statues",
}

# Questions answered the same way whatever the command, because the other
# answer ends the game, abandons it or angers a peaceful monster. An
# argument cannot override them: a command that wants the other answer is
# played with `unsafe=True`.
#
# The patterns are the game's own words, matched against the question with
# its spaces collapsed: the game puts two spaces between sentences.
FINAL_CLIMB = re.compile(r"there will be no return! Still climb\?")
GUARDED = (
    (re.compile(r"Really attack"), "n"),
    (FINAL_CLIMB, "n"),
    (re.compile(r"Really quit\?"), "n"),
    (re.compile(r"Really save\?"), "n"),
    (re.compile(r"Do you want to enter explore mode\?"), "n"),
    (re.compile(r"Do you want to keep the save file\?"), "n"),
)

# How many prompts one command may raise before it is called stuck.
PROMPTS_MAX = 64

# How many times one prompt may be asked with the same answer: a game that
# asks again refused the answer, such as an item the hero does not carry,
# and would ask until PROMPTS_MAX.
REPEATS_MAX = 3

# How many escapes return a failed command's prompt to the map: each closes
# one prompt or menu.
ESCAPES_MAX = 8

# The game's wish prompt, from a throne, a fountain's water demon, a wand of
# wishing, a magic lamp or a prayer.
WISH_PROMPT = re.compile(r"For what do you wish\?")

# What to wish for, in order: the ascension kit of a lawful Valkyrie who gets
# Excalibur from a fountain, so no weapon. Magic resistance first, then
# speed and life saving, then reflection; see STRATEGY.md. The text is the
# game's own wish syntax.
KIT = (
    "blessed fixed greased +2 gray dragon scale mail",
    "blessed fixed +2 speed boots",
    "blessed amulet of life saving",
    "blessed fixed greased +2 shield of reflection",
    "blessed unicorn horn",
    "blessed fixed +2 gauntlets of power",
    "blessed scroll of charging",
)
# Every wish after the kit.
KIT_AFTER = "2 blessed potions of full healing"

# The most commands one action plays, and the arguments one command takes.
ACTION_COMMANDS = 24
ARGUMENTS = (
    "direction",
    "item",
    "position",
    "text",
    "menu",
    "count",
    "klass",
    "target_item",
)


class GameError(Exception):
    """The game is somewhere the library cannot play from."""


def next_wish(game):
    """The first item of the kit not wished for yet in this game."""
    for item in KIT:
        if item not in game.wished:
            return item
    return KIT_AFTER


class Answers:
    """How a command answers the prompts it raises.

    Each answer is a string of keys, a function of the screen returning
    one, or None to cancel the prompt with Escape. `yn` is a list of
    (pattern, answer) pairs tried in order, then `yn_default`. A wish is
    never cancelled: `wish` names the item, and None takes the next item of
    the kit."""

    def __init__(
        self,
        item=None,
        direction=None,
        position=None,
        text=None,
        menu=None,
        yn=(),
        yn_default=None,
        more=ENTER,
        wish=None,
        target_item=None,
    ):
        self.item = item
        self.target_item = target_item
        self.direction = direction
        self.position = position
        self.text = text
        self.menu = menu
        self.yn = [(re.compile(p) if isinstance(p, str) else p, a) for p, a in yn]
        self.yn_default = yn_default
        self.more = more
        self.wish = wish


class Done(msgspec.Struct):
    """What a command did: the keys it sent, the messages the game showed
    and the windows it opened, and the screen it ended on."""

    command: str
    args: dict
    keys: list[str]
    messages: list[str]
    windows: list[list[str]]
    screen: screens.Screen
    wished: list[str] = []
    doom: str = ""
    # Wall time the command took to play: keys, the machine run, prompts.
    seconds: float = 0.0
    # The deepest level reached in the Dungeons of Doom, read from the
    # overview after the task; 0 when it was not read.
    depth: int = 0
    # The hash of the library the driver played the command with; see
    # actions/game.py update_code.
    code: str = ""


class Command(msgspec.Struct, frozen=True):
    """One command of the game.

    `keys` starts it. `direction` is "key" for a command that takes the
    direction as its next key, such as F, and "prompt" for one that asks
    In what direction?, such as zap. `args` names the other arguments it
    takes: item, position, text, menu, count, klass. `time` is whether it
    takes game time. A command that is not `safe` ends or abandons the game;
    it is never chosen at random and is refused unless asked for."""

    name: str
    keys: str
    help: str
    direction: str = ""
    args: tuple[str, ...] = ()
    time: bool = True
    safe: bool = True
    weight: float = 1.0


def extended(name):
    """The keys of an extended command: # and its name."""
    return f"#{name}{ENTER}"


def ctrl(letter):
    return chr(ord(letter.upper()) - ord("@"))


COMMANDS = [
    # Moving.
    Command("move", "", "Go one step", direction="key", args=("count",), weight=40),
    Command(
        "rush",
        "",
        "Go in a direction until something interesting",
        direction="key",
        weight=8,
    ),
    Command(
        "run",
        "G",
        "Go in a direction; a branching corridor is not interesting",
        direction="key",
        weight=4,
    ),
    Command(
        "go",
        "g",
        "Go in a direction until something interesting is seen",
        direction="key",
        weight=2,
    ),
    Command(
        "walk",
        "m",
        "Go one step without picking up objects or fighting",
        direction="key",
        weight=2,
    ),
    Command(
        "fight",
        "F",
        "Fight in a direction even with no monster sensed",
        direction="key",
        weight=3,
    ),
    Command(
        "travel",
        "_",
        "Travel to a place on the map by the shortest path",
        args=("position",),
        weight=6,
    ),
    Command("up", "<", "Go up the stairs", weight=1),
    Command("down", ">", "Go down the stairs", weight=4),
    Command("wait", ".", "Rest one move", args=("count",), weight=2),
    Command(
        "search",
        "s",
        "Search for secret doors, traps and monsters",
        args=("count",),
        weight=6,
    ),
    Command("jump", extended("jump"), "Jump to another place", args=("position",)),
    Command("teleport", ctrl("t"), "Teleport, if the hero can", args=("position",)),
    Command("ride", extended("ride"), "Mount or dismount a saddled steed"),
    Command("sit", extended("sit"), "Sit down"),
    # Doors, locks and traps.
    Command("open", "o", "Open a door", direction="prompt", weight=2),
    Command("close", "c", "Close a door", direction="prompt"),
    Command("kick", ctrl("d"), "Kick a door or something else", direction="prompt"),
    Command("force", extended("force"), "Force a lock with the wielded weapon"),
    Command(
        "untrap", extended("untrap"), "Disarm a trap or a door", direction="prompt"
    ),
    # Objects.
    Command("pickup", ",", "Pick up what lies here", args=("menu",), weight=3),
    Command("drop", "d", "Drop an object", args=("item", "count")),
    Command("droptype", "D", "Drop objects of chosen types", args=("menu",)),
    Command("eat", "e", "Eat something", args=("item",), weight=2),
    Command("quaff", "q", "Drink something", args=("item",)),
    Command("read", "r", "Read a scroll or a spellbook", args=("item",)),
    Command("wield", "w", "Wield a weapon; - wields nothing", args=("item",)),
    Command("swap", "x", "Swap the wielded and the secondary weapon"),
    Command("twoweapon", "X", "Toggle two-weapon combat"),
    Command("wear", "W", "Wear armor", args=("item",)),
    Command("takeoff", "T", "Take off armor", args=("item",)),
    Command("takeoffall", "A", "Take off several items at once", args=("menu",)),
    Command("puton", "P", "Put on a ring, an amulet or a blindfold", args=("item",)),
    Command("remove", "R", "Remove a ring, an amulet or a blindfold", args=("item",)),
    Command("quiver", "Q", "Choose the ammunition to fire", args=("item",)),
    Command("fire", "f", "Fire the quivered ammunition", direction="prompt"),
    Command(
        "throw", "t", "Throw or shoot an object", direction="prompt", args=("item",)
    ),
    Command(
        "apply",
        "a",
        "Apply a tool: a key, a pick-axe, a lamp",
        direction="prompt",
        args=("item", "position", "menu", "text"),
    ),
    Command("zap", "z", "Zap a wand", direction="prompt", args=("item",)),
    Command("cast", "Z", "Cast a spell", direction="prompt", args=("menu", "position")),
    Command(
        "engrave",
        "E",
        "Write on the floor; - writes with the fingers",
        args=("item", "text"),
    ),
    Command("dip", extended("dip"), "Dip an object into something", args=("item",)),
    Command("invoke", extended("invoke"), "Invoke an object's power", args=("item",)),
    Command("rub", extended("rub"), "Rub a lamp or a stone", args=("item",)),
    Command("tip", extended("tip"), "Empty a container", args=("item",)),
    Command("loot", extended("loot"), "Loot a box on the floor", args=("menu",)),
    Command(
        "adjust", extended("adjust"), "Change an object's letter", args=("item", "text")
    ),
    Command("call", "C", "Name a monster, an object or a type", args=("menu", "text")),
    Command("autopickup", "@", "Toggle automatic pickup", time=False),
    Command("pay", "p", "Pay the shopkeeper"),
    # Gods, monsters and the hero.
    Command("pray", extended("pray"), "Pray to the hero's god for help"),
    Command("offer", extended("offer"), "Offer a sacrifice", args=("item",)),
    Command("chat", extended("chat"), "Talk to someone", direction="prompt"),
    Command("turn", extended("turn"), "Turn undead"),
    Command("monster", extended("monster"), "Use a polymorphed form's ability"),
    Command("wipe", extended("wipe"), "Wipe the hero's face"),
    Command(
        "enhance",
        extended("enhance"),
        "Show skills and advance them",
        args=("menu",),
        time=False,
    ),
    # Information: no game time.
    Command("look", ":", "Look at what is here", time=False),
    Command(
        "glance",
        ";",
        "Look at a place on the map",
        args=("position",),
        time=False,
    ),
    Command(
        "whatis",
        "/",
        "Tell what a map symbol is",
        args=("menu", "position"),
        time=False,
    ),
    Command("whatdoes", "&", "Tell what a key does", args=("text",), time=False),
    Command("inventory", "i", "List the inventory", time=False, weight=1),
    Command(
        "inventtype",
        "I",
        "List the inventory of one class",
        args=("klass",),
        time=False,
    ),
    Command("known", "\\", "List the discovered objects", time=False),
    Command(
        "knownclass",
        "`",
        "List the discovered objects of one class",
        args=("klass",),
        time=False,
    ),
    Command("attributes", ctrl("x"), "Show the hero's attributes", time=False),
    Command("overview", ctrl("o"), "Show the levels visited", time=False),
    Command("conduct", extended("conduct"), "Show the conducts kept", time=False),
    Command("history", "V", "Show the game's history", time=False),
    Command("help", "?", "Show help", args=("menu",), time=False),
    Command("version", "v", "Show the game's version", time=False),
    Command("prevmsg", ctrl("p"), "Show the previous message", time=False),
    Command("redraw", ctrl("r"), "Redraw the screen", time=False),
    Command("spells", "+", "List the spells known", time=False),
    Command("seeall", "*", "Show all items in use", time=False),
    Command("seeweapon", ")", "Show the wielded weapon", time=False),
    Command("seearmor", "[", "Show the armor worn", time=False),
    Command("seerings", "=", "Show the rings worn", time=False),
    Command("seeamulet", '"', "Show the amulet worn", time=False),
    Command("seetools", "(", "Show the tools in use", time=False),
    Command("seegold", "$", "Count the gold", time=False),
    Command("seetrap", "^", "Identify a trap found", direction="prompt", time=False),
    Command(
        "terrain",
        extended("terrain"),
        "Show the map without monsters and objects",
        args=("menu",),
        time=False,
    ),
    Command(
        "annotate", extended("annotate"), "Name the level", args=("text",), time=False
    ),
    Command("again", ctrl("a"), "Repeat the previous command"),
    Command(
        "herecmdmenu",
        extended("herecmdmenu"),
        "Show the commands for here",
        args=("menu",),
    ),
    Command(
        "therecmdmenu",
        extended("therecmdmenu"),
        "Show the commands for a place next to the hero",
        direction="prompt",
        args=("menu",),
    ),
    Command("options", "O", "Set options", args=("menu",), time=False, safe=False),
    # Commands that end, leave or abandon the game.
    Command("save", "S", "Save the game and exit", safe=False),
    Command("quit", extended("quit"), "Quit without saving", safe=False),
    Command(
        "exploremode", extended("exploremode"), "Switch to explore mode", safe=False
    ),
    Command("shell", "!", "Escape to a shell", safe=False),
    Command("suspend", ctrl("z"), "Suspend the game", safe=False),
]

BY_NAME = {command.name: command for command in COMMANDS}


def resolve(answer, screen):
    """The keys an answer gives at a screen: Escape when there is none."""
    if answer is None:
        return ESCAPE
    if callable(answer):
        answer = answer(screen)
        if answer is None:
            return ESCAPE
    return answer


def answer_yn(answers, screen, unsafe):
    question = " ".join(screen.top.split())
    if not unsafe:
        for pattern, key in GUARDED:
            if pattern.search(question):
                return key
    for pattern, key in answers.yn:
        if pattern.search(question):
            return resolve(key, screen)
    return resolve(answers.yn_default, screen)


def answer_menu(answers, screen):
    """The keys for a menu: the answer's selection then the key that ends
    the page. A text window takes Escape."""
    if not screen.menu or answers.menu is None:
        return ESCAPE
    selection = resolve(answers.menu, screen)
    if selection == ESCAPE:
        return ESCAPE
    last = screen.page >= screen.pages
    return selection + (ENTER if last else ">")


def answer(answers, screen, unsafe):
    """The keys that answer the prompt on the screen."""
    if screen.mode == screens.MORE:
        return resolve(answers.more, screen)
    if screen.mode == screens.YN:
        return answer_yn(answers, screen, unsafe)
    if screen.mode == screens.DIRECTION:
        return resolve(answers.direction, screen)
    if screen.mode == screens.ITEM:
        # NetHack asks for a hand after the inventory letter when both are free.
        if "Which ring-finger" in screen.top and "[rl]" in screen.top:
            return "r"
        # These prompts choose a different object from the command's first
        # item. Never feed the scroll, grease can or dipped object back.
        if re.search(
            r"what do you want to (?:charge|grease|dip .+ into)\?", screen.top, re.I
        ):
            return resolve(answers.target_item, screen)
        return resolve(answers.item, screen)
    if screen.mode == screens.MENU:
        return answer_menu(answers, screen)
    if screen.mode == screens.POSITION:
        return picked(resolve(answers.position, screen))
    if screen.mode == screens.TEXT:
        text = resolve(answers.text, screen)
        # The crystal ball reads one symbol. A newline would be another input.
        if "What do you look for?" in screen.top:
            return text if len(text) == 1 else ESCAPE
        return text if text == ESCAPE else text + ENTER
    return ESCAPE


# Prompts whose line stays on the message row after their answer.
SILENT_PROMPTS = (screens.YN, screens.ITEM, screens.TEXT, screens.DIRECTION)


def answered_silently(asked, screen):
    """Whether the game took a prompt's answer and drew nothing for it.

    The answer is one the prompt offers, so the prompt took it. When the
    screen's text did not change, the game moved only the cursor, back to
    the hero, and is at its command loop with the prompt's line left on the
    message row, where it reads as open. The screen is then the map."""
    if asked.mode not in SILENT_PROMPTS or screen.rows != asked.rows:
        return False
    if screen.status is None:
        return False
    screen.mode = screens.MAP
    return True


def back_to_map(game, screen):
    """Escape a failed command's open prompts, so the next command starts on
    the map instead of answering a prompt it never asked for."""
    for _ in range(ESCAPES_MAX):
        if screen.mode in (screens.MAP, screens.DEAD):
            return
        asked = screen
        screen = game.keys(ESCAPE)
        if answered_silently(asked, screen):
            return


def wish_for(answers, game, screen):
    """The item to wish for: the answer's, else the next item of the kit.
    The game keeps the items wished for, so the kit goes on across commands
    and across the branches of a path."""
    item = resolve(answers.wish, screen) if answers.wish else next_wish(game)
    game.wished.append(item)
    return item


def unknown(game, screen):
    """A screen that shows no mode: the game may still be drawing. It is
    read again once; a game that still shows none is not one the library
    can answer, and a blind key could end it."""
    screen = game.settle()
    if screen.mode == screens.OTHER:
        raise GameError(f"the screen shows nothing the game waits for:\n{screen.text}")
    return screen


def picked(keys):
    """Position keys that end by picking the place: a position answer that
    only moves the cursor, such as > for the staircase down, leaves the
    prompt open, and every key after it moves the cursor instead of playing.
    Escape cancels and needs no pick."""
    if keys == ESCAPE or keys.endswith(tuple(PICK_KEYS)):
        return keys
    return keys + PICK


def window(screen):
    """The text of a window on display, without blank rows."""
    return [row for row in screen.rows if row.strip()]


def keys_of(command, direction=None, count=None, klass=None):
    """The keys that start a command with its arguments."""
    keys = command.keys
    if command.direction == "key":
        if direction not in DIRECTIONS:
            raise ValueError(f"{command.name} needs a direction, one of {DIRECTIONS}")
        if command.name == "rush":
            direction = FAR[direction]
        keys += direction
    if count:
        keys = f"{count}{keys}"
    if klass:
        keys += klass
    return keys


def settle_motion(game, screen):
    """Let projectiles finish drawing before treating a transient map as input-ready."""
    terminal = getattr(game, "terminal", None)
    if terminal is not None:
        for _ in range(6):
            if screen.mode != screens.MAP:
                break
            x, y = terminal.cursor.x, terminal.cursor.y
            if y in screens.MAP_ROWS and screen.rows[y][x : x + 1] == "@":
                break
            screen = game.settle()
    return screen


def inspect_fire(game, screen, keys, messages, squares):
    """Read autodescriptions inside NetHack's temporary trap browser."""
    # Only a confirmed getpos prompt accepts cursor movement. Never send
    # a selection or assume a trap kind from the glyph or its colour.
    for x, y in squares:
        if (x, y) not in screen.find("^"):
            continue
        heroes = screen.find("@")
        if len(heroes) != 1:
            break
        hx, hy = heroes[0]
        # Single-square keys also work with alternate fast cursor settings.
        cursor = "@" + ("h" if hx > x else "l") * abs(hx - x)
        cursor += ("k" if hy > y else "j") * abs(hy - y)
        keys.append(cursor)
        screen = game.keys(cursor)
        if (x, y) not in screen.find("^") or screen.find("@") != heroes:
            break
        match = re.search(r"\b(magic portal|fire trap)\b", screen.top, re.I)
        if not match:
            break
        kind = match[1].lower()
        messages.append(f"Inspected {kind} at ({x},{y})")
        if kind == "magic portal":
            break
    return screen


def run(
    game,
    command,
    direction=None,
    count=None,
    klass=None,
    answers=None,
    unsafe=False,
    args=None,
    enter_planes=False,
):
    """Play a command from the map and answer the prompts it raises until
    the game waits for a command again, or the game is over."""
    if isinstance(command, str):
        command = BY_NAME[command]
    if not command.safe and not unsafe:
        raise GameError(
            f"{command.name} ends or abandons the game; play it with unsafe=True"
        )
    if answers is None:
        answers = Answers()
    if command.direction == "prompt" and answers.direction is None:
        answers.direction = direction

    start = game.screen or game.read()
    if start.mode != screens.MAP:
        raise GameError(
            f"{command.name} needs the map, the game waits for {start.mode}"
        )
    started = time.monotonic()

    keys = [keys_of(command, direction, count, klass)]
    messages, windows, wished = [], [], []
    screen = game.keys(keys[0])
    doom = ""
    asked_before = {}
    for _ in range(PROMPTS_MAX):
        if command.name in ("move", "open", "kick", "remove"):
            screen = settle_motion(game, screen)
        doom = doom or screen.doom()
        if command.name in ("apply", "read") and "You feel entrapped" in screen.top:
            traps = screen.find("^")
            scan = getattr(game, "fire_scan", None)
            if (
                scan
                and screen.mode == screens.POSITION
                and start.status
                and start.status.area == "Fire"
                and not set(start.status.conditions) & {"Blind", "Hallu"}
            ):
                screen = inspect_fire(game, screen, keys, messages, scan(traps))
                # getpos replaces the prompt with a description. Escape
                # explicitly even if that row now looks like a normal map.
                keys.append(ESCAPE)
                screen = game.keys(ESCAPE)
            for x, y in traps:
                clue = f"Detected trap at ({x},{y})"
                if clue not in messages:
                    messages.append(clue)
            if scan and keys[-1] == ESCAPE:
                continue
        if screen.mode in (screens.MAP, screens.DEAD):
            break
        if screen.mode == screens.OTHER:
            screen = unknown(game, screen)
            continue
        if screen.mode in (screens.MORE, screens.YN, screens.ITEM, screens.TEXT):
            messages.append(screen.message)
            if (
                command.name == "look"
                and screen.mode == screens.MORE
                and any("Things that are here:" in row for row in screen.rows)
            ):
                # A floor list can follow an engraving or a terrain description.
                # Omit the underlying map both beside and below the list.
                for index, row in enumerate(screen.rows):
                    left = row.find("Things that are here:")
                    if left < 0:
                        continue
                    for line in screen.rows[index + 1 :]:
                        if screens.MORE_TEXT in line:
                            break
                        if line[left:].strip():
                            messages.append(line[left:].strip())
                    break
        if screen.mode == screens.MENU or (
            screen.mode == screens.MORE and command.name in ("known", "overview")
        ):
            # Text windows page with --More--. Preserve every page in the
            # existing compressed step report, including the last short page.
            windows.append(window(screen))
        if command.name == "inventory" and screen.mode == screens.MENU:
            sent = " " if screen.page < screen.pages else ESCAPE
        elif command.name == "enhance" and screen.mode == screens.MENU:
            # weapon.c uses PICK_ONE. A selection returns immediately.
            choice = resolve(answers.menu, screen)
            selected = next(
                (
                    entry.letter
                    for entry in screen.menu
                    if choice == entry.letter
                    or (
                        choice == "long sword"
                        and entry.text.split("[", 1)[0].strip() == choice
                    )
                ),
                None,
            )
            if selected:
                sent = selected
            elif choice != ESCAPE and screen.page < screen.pages:
                sent = ">"
            else:
                sent = ESCAPE
        elif (
            enter_planes
            and command.name == "up"
            and answers.yn_default == "y"
            and start.status
            and start.status.dlvl == 1
            and screen.mode == screens.YN
            and FINAL_CLIMB.search(" ".join(screen.top.split()))
        ):
            # Only the agent's checked, single-command ascent can authorize this.
            sent = "y"
        elif screen.mode == screens.TEXT and WISH_PROMPT.search(screen.top):
            item = wish_for(answers, game, screen)
            wished.append(item)
            sent = item + ENTER
        else:
            sent = answer(answers, screen, unsafe)
        asking = (screen.mode, screen.top, sent)
        asked_before[asking] = asked_before.get(asking, 0) + 1
        # A --More-- is never refused: the same message comes again when
        # the same thing happens again, as killer bees flee one by one.
        if screen.mode != screens.MORE and asked_before[asking] > REPEATS_MAX:
            back_to_map(game, screen)
            raise GameError(
                f"{command.name}: the game refused the answer {sent!r} and asked"
                f" again: {screen.top.strip()}; messages: {' | '.join(messages[-3:])}"
            )
        keys.append(sent)
        asked = screen
        screen = game.keys(sent)
        if answered_silently(asked, screen):
            break
    else:
        back_to_map(game, screen)
        raise GameError(f"{command.name} raised more than {PROMPTS_MAX} prompts")
    if screen.message:
        messages.append(screen.message)
    doom = doom or screen.doom()

    return Done(
        command=command.name,
        args=args or {},
        keys=keys,
        messages=messages,
        windows=windows,
        screen=screen,
        wished=wished,
        doom=doom,
        seconds=round(time.monotonic() - started, 3),
    )


def play(
    game,
    command,
    direction=None,
    item=None,
    position=None,
    text=None,
    menu=None,
    count=None,
    klass=None,
    yn=(),
    yn_default=None,
    wish=None,
    unsafe=False,
    enter_planes=False,
    target_item=None,
):
    """Play a command with its arguments. An answer may be a function of the
    screen; the arguments recorded are the ones that are data."""
    if isinstance(command, str):
        command = BY_NAME[command]
    if command.name == "eat" and item:
        # A carried ration must not pick a floor corpse, even with yes=true.
        yn = [(r"here; eat (?:it|one|them)\?", "n"), *yn]
    if command.name == "offer" and item:
        # Decline corpses on the altar when selecting an inventory item.
        yn = [(r"here; sacrifice (?:it|one)\?", "n"), *yn]
    answers = Answers(
        item=item,
        target_item=target_item,
        direction=direction if command.direction == "prompt" else None,
        position=position,
        text=text,
        menu=menu,
        yn=yn,
        yn_default=yn_default,
        wish=wish,
    )
    given = dict(
        zip(
            ARGUMENTS,
            (direction, item, position, text, menu, count, klass, target_item),
        )
    )
    args = {
        name: value
        for name, value in given.items()
        if value is not None and not callable(value)
    }
    return run(
        game,
        command,
        direction=direction,
        count=count,
        klass=klass,
        answers=answers,
        unsafe=unsafe,
        args=args,
        enter_planes=enter_planes,
    )


def run_request(game, request):
    """Play one command of an action, given as data: its name, its
    arguments, and `yes` to answer its questions yes."""
    return play(
        game,
        request["command"],
        yn_default="y" if request.get("yes") else None,
        wish=request.get("wish"),
        **{name: request[name] for name in ARGUMENTS if name in request},
    )


EQUIPMENT_WARNING = re.compile(
    r"malignant aura|black glow|glows? black|weld(?:s|ed) (?:itself |themselves )?to your"
    r"|(?:it is|they are|it's) cursed|you feel as if you need some help"
    r"|(?:steals?|stole) (?:your|the)|slips? off your|disintegrates?|turns? to dust"
    r"|(?:your|the) [^.]* (?:rusts|corrodes|burns|shatters|boils away|is destroyed)",
    re.I,
)


def hazard(before, after, messages, command=None):
    """First visible warning, even when an explorer would keep walking."""
    for message in messages:
        if EQUIPMENT_WARNING.search(message):
            return "equipment warning: " + message
    if not before or not after:
        return ""
    if before.hpmax > after.hpmax or before.xl > after.xl:
        return "maximum HP or experience level fell"
    if after.ac > before.ac:
        return "armor class worsened"
    for field in ("strength", "dx", "co", "in_", "wi", "ch"):
        old, new = getattr(before, field, 0), getattr(after, field, 0)
        if new and old and new < old:
            return f"{field.rstrip('_')} fell from {old} to {new}"
    gained = set(after.conditions) - set(before.conditions) - {"Lev", "Fly", "Ride"}
    if gained:
        return "new condition: " + ", ".join(sorted(gained))
    if (
        command != "remove"
        and "Lev" in before.conditions
        and "Lev" not in after.conditions
    ):
        return "levitation changed: ended"
    return ""


def dry_zap(done):
    """zap.c rejects a spent charge before asking for a direction."""
    return (
        done.command == "zap"
        and len(done.keys) >= 2
        and done.keys[0] == "z"
        # Combat messages after the failure can require several --More-- keys.
        and all(key in (ENTER, " ") for key in done.keys[2:])
        and any(m.startswith("Nothing happens.") for m in done.messages)
    )


def stop_reason(done, hp):
    """Why an action stops after a command, or "" to go on: the game is
    over or doomed, or the command cost hit points."""
    if done.screen.mode == screens.DEAD:
        return "the game is over"
    if done.doom:
        return f"the game is doomed: {done.doom}"
    if dry_zap(done):
        return "Spent wand. Change tools or recharge it."
    status = done.screen.status
    if hp is not None and status is not None and status.hp < hp:
        return f"hit points fell from {hp} to {status.hp}"
    return ""


def play_action(game, requests):
    """Play an action: its commands in order, stopping after the one that
    ends or dooms the game or costs hit points. Every command played, and
    why the action stopped, "" when it played them all."""
    played, stopped = [], ""
    for request in requests:
        screen = game.screen or game.read()
        hp = screen.status.hp if screen.status else None
        done = run_request(game, request)
        played.append(done)
        stopped = stop_reason(done, hp) or hazard(
            screen.status, done.screen.status, done.messages, request["command"]
        )
        if stopped:
            break
    return played, stopped


# Position prompts: keys that move the cursor from the hero to a place.


def position_of(column, row, hero):
    """The keys that move a position prompt's cursor from the hero to a
    place, then pick it: 8 squares a key while far, 1 a key after."""
    dx, dy = column - hero[0], row - hero[1]
    keys = ""
    while dx or dy:
        step_x = (dx > 0) - (dx < 0)
        step_y = (dy > 0) - (dy < 0)
        key = {
            (-1, 0): "h",
            (1, 0): "l",
            (0, -1): "k",
            (0, 1): "j",
            (-1, -1): "y",
            (1, -1): "u",
            (-1, 1): "b",
            (1, 1): "n",
        }[(step_x, step_y)]
        far = (step_x == 0 or abs(dx) >= 8) and (step_y == 0 or abs(dy) >= 8)
        distance = 8 if far else 1
        keys += FAR[key] if far else key
        dx -= step_x * distance
        dy -= step_y * distance
    # Travel remembers the previous destination. Start relative moves
    # from the hero even when an earlier trip was interrupted.
    return "@" + keys + PICK


def target(key):
    """A position answer that jumps the cursor to a kind of place, such as
    > for the staircase down, then picks it."""
    if key not in TARGETS:
        raise ValueError(f"not a target: {key}, one of {''.join(TARGETS)}")
    return key + PICK


# Options.

OPTION_ENTRY = re.compile(r"^(\S+)\s+\[(.*)\]$")


def toggle_options(values):
    """A menu answer for the options menu: the boolean options whose value
    is not the one wanted, on the page shown."""

    def toggle(screen):
        letters = ""
        for entry in screen.menu:
            found = OPTION_ENTRY.match(entry.text)
            if not found or found.group(1) not in values:
                continue
            now = found.group(2) == "true"
            if now != values[found.group(1)]:
                letters += entry.letter
        return letters

    return toggle


# Options a game is played with: the turn count and experience points on the
# status line, objects picked up only by the pickup command, and no
# description of the cursor's place at a position prompt, which replaces the
# prompt's question on the message row and hides that the prompt is open.
PLAY_OPTIONS = {
    "time": True,
    "showexp": True,
    "autopickup": False,
    "autodescribe": False,
}


# Character creation.

ROLES = (
    "Archeologist",
    "Barbarian",
    "Caveman",
    "Healer",
    "Knight",
    "Monk",
    "Priest",
    "Rogue",
    "Ranger",
    "Samurai",
    "Tourist",
    "Valkyrie",
    "Wizard",
)


# The character menus, by the words of their question, and the confirmation.
CHARACTER_MENUS = (
    ("role", re.compile(r"Pick a role")),
    ("race", re.compile(r"Pick a race|Pick the race")),
    ("gender", re.compile(r"Pick a gender|Pick the gender")),
    ("alignment", re.compile(r"Pick an alignment|Pick the alignment")),
)
CHARACTER_CONFIRM = "Is this ok?"
RANDOM_ENTRY = "*"


def pick_character(choices):
    """A menu answer for character creation: the entry the menu's question
    asks for, by its word, the random entry when the choice is None or not
    offered, and Yes at the confirmation."""

    def pick(screen):
        if CHARACTER_CONFIRM in screen.text:
            return "y"
        for kind, question in CHARACTER_MENUS:
            if not question.search(screen.text):
                continue
            wanted = (choices.get(kind) or "").lower()
            for entry in screen.menu:
                words = re.split(r"[/ ]", entry.text.lower())
                if wanted and wanted in words:
                    return entry.letter
            return RANDOM_ENTRY
        raise GameError(f"a menu character creation does not know:\n{screen.text}")

    return pick


def begin(game, choices, name):
    """Answer the game's first questions: the player's name, then the role,
    race, gender and alignment from the game's menus, then the
    introduction. A choice of None picks at random."""
    answers = Answers(
        text=name,
        yn=(
            ("Shall I pick", "n" if any(choices.values()) else "y"),
            ("Is this ok", "y"),
            ("Destroy old game", "y"),
        ),
        menu=pick_character(choices),
    )
    screen = game.screen or game.read()
    keys = []
    for _ in range(PROMPTS_MAX):
        if screen.mode in (screens.MAP, screens.DEAD):
            break
        if screen.mode == screens.OTHER:
            screen = unknown(game, screen)
            continue
        if screen.mode == screens.MENU:
            sent = resolve(answers.menu, screen)
        else:
            sent = answer(answers, screen, unsafe=False)
        keys.append(sent)
        screen = game.keys(sent)
    else:
        raise GameError(f"the game did not start: {screen.text}")
    return Done(
        command="begin",
        args=choices | {"name": name},
        keys=keys,
        messages=[],
        windows=[],
        screen=screen,
    )
