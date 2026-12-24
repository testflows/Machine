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

"""Every command NetHack 3.6.7 gives a player, as a TestFlows step.

The commands, their arguments and how a command answers its prompts are
`library`'s, which the driver inside the machine plays too. This module
makes each command a step, and notes what it did.

    import actions.commands as commands
    commands.eat(game=game, item="f")
    commands.travel(game=game, position=commands.target(">"))
    commands.engrave(game=game, item="-", text="Elbereth")
"""

from testflows.core import *

from . import library
from . import screen as screens

COMMANDS = library.COMMANDS
BY_NAME = library.BY_NAME
DIRECTIONS = library.DIRECTIONS
PROMPT_DIRECTIONS = library.PROMPT_DIRECTIONS
TARGETS = library.TARGETS
CLASSES = library.CLASSES
PLAY_OPTIONS = library.PLAY_OPTIONS
ROLES = library.ROLES
Answers = library.Answers
Done = library.Done
target = library.target
position_of = library.position_of


def noted(done):
    """Note what a command did, and return it."""
    note(f"{done.command} {done.keys!r}: {' | '.join(m for m in done.messages if m)}")
    for item in done.wished:
        note(f"wished for {item}")
    if done.doom:
        note(f"doomed: {done.doom}")
    return done


def played(action):
    """The command's result, or the step's failure when the library cannot
    play from where the game is."""
    try:
        return noted(action())
    except library.GameError as error:
        fail(str(error))


@TestStep(When)
def perform(self, game, command, **kwargs):
    """Play a command from the map and answer the prompts it raises until
    the game waits for a command again, or the game is over."""
    return played(lambda: library.run(game, command, **kwargs))


def step(command):
    """A step that plays one command with its arguments."""

    def play(self, game, **kwargs):
        return played(lambda: library.play(game, command, **kwargs))

    play.__name__ = command.name
    play.__qualname__ = command.name
    play.__doc__ = f"{command.help}."
    return TestStep(When)(play)


for _command in COMMANDS:
    globals()[_command.name] = step(_command)


@TestStep(When)
def task(self, game, request):
    """Play a task with the driver inside the machine: the commands it
    played and why it stopped. See actions/tasks.py for a request. Awaited
    in an agent's tool, the step gives its value; a test that is not
    async calls play_task inside a step of its own."""
    return play_task(game, request)


def play_task(game, request, *, allow_refusal=False):
    """The body of the task step: a step called outside async code gives
    its result, not its value."""
    try:
        played, answer = game.task(request)
    except library.GameError as error:
        fail(str(error))
    for done in played:
        noted(done)
    if allow_refusal and "the game refused the answer" in answer["error"]:
        # Retain earlier commands in the batch and let the agent correct the item.
        return played, answer["error"]
    if answer["error"]:
        fail(f"the driver could not play the task: {answer['error']}")
    note(f"{request['task']}: {answer['played']} commands, {answer['stopped']}")
    return played, answer["stopped"]


# Prompts on their own, for a game left waiting at one.


@TestStep(When)
def respond(self, game, keys):
    """Send keys to the prompt on display and return the screen after."""
    return game.keys(keys)


@TestStep(When)
def dismiss(self, game):
    """Dismiss every --More--, menu and prompt until the map shows."""
    screen = game.screen or game.read()
    for _ in range(library.PROMPTS_MAX):
        if screen.mode in (screens.MAP, screens.DEAD):
            return screen
        screen = game.keys(
            library.ENTER if screen.mode == screens.MORE else library.ESCAPE
        )
    fail(f"the game still waits for {screen.mode}")


@TestStep(When)
def set_options(self, game, **values):
    """Set boolean options with the options menu: time=True shows the turn
    count, autopickup=False leaves picking up to the pickup command."""
    return perform(
        game=game,
        command="options",
        answers=Answers(menu=library.toggle_options(values)),
        unsafe=True,
        args=values,
    )


@TestStep(When)
def begin(
    self,
    game,
    name="Hero",
    role="Valkyrie",
    race="human",
    gender="female",
    alignment="neutral",
):
    """Answer the game's first questions: the player's name, then the role,
    race, gender and alignment from the game's menus, then the introduction.
    None picks at random."""
    choices = {"role": role, "race": race, "gender": gender, "alignment": alignment}
    done = played(lambda: library.begin(game, choices, name))
    screen = done.screen
    note(f"{screen.status.title if screen.status else ''} at {screen.point}")
    return done
