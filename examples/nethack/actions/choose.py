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

"""Choose the next command and its arguments.

This chooser draws at random, by weight, from the commands the screen
allows, and fills each prompt from what the prompt offers. It is the place a
model plugs in: a chooser is any function of the screen that returns a
command and its arguments.
"""

from . import library
from . import screen as screens

# Commands never chosen at random: they end the game, change how it is
# played, or wait for a key that is not a prompt answer.
NEVER = {"options", "whatdoes"}

COUNTS = (None, None, None, 5, 10, 20)
COUNTED = {"search", "wait"}

# Text for the commands that take a line of text.
TEXTS = {"engrave": "Elbereth", "annotate": "here"}


def weight(command):
    if not command.safe or command.name in NEVER:
        return 0.0
    return command.weight


def item(rng):
    return lambda screen: rng.choice(screen.choices) if screen.choices else None


def direction(rng):
    return lambda screen: rng.choice(library.PROMPT_DIRECTIONS)


def position(rng):
    return library.target(rng.choice(list(library.TARGETS)))


def menu(rng):
    """Pick up to three entries of each page, or none."""

    def pick(screen):
        letters = [entry.letter for entry in screen.menu]
        count = rng.randint(0, min(3, len(letters)))
        return "".join(rng.sample(letters, count))

    return pick


def yn(rng):
    """Any answer the question offers but q."""

    def answer(screen):
        offered = [choice for choice in screen.choices if choice != "q"]
        return rng.choice(offered) if offered else None

    return answer


def arguments(command, rng):
    """Random arguments for a command."""
    args = {"yn_default": yn(rng)}
    if command.direction == "key":
        args["direction"] = rng.choice(library.DIRECTIONS)
    if command.direction == "prompt":
        args["direction"] = direction(rng)
    if "item" in command.args:
        args["item"] = item(rng)
    if "position" in command.args:
        args["position"] = position(rng)
    if "menu" in command.args:
        args["menu"] = menu(rng)
    if "text" in command.args:
        args["text"] = TEXTS.get(command.name)
    if "klass" in command.args:
        args["klass"] = rng.choice(list(library.CLASSES))
    if command.name in COUNTED:
        args["count"] = rng.choice(COUNTS)
    return args


def random(rng, screen):
    """A command the screen allows, drawn by weight, and its arguments."""
    if screen.mode != screens.MAP:
        return None, {}
    choices = [c for c in library.COMMANDS if weight(c) > 0]
    command = rng.choices(choices, weights=[weight(c) for c in choices], k=1)[0]
    return command, arguments(command, rng)
