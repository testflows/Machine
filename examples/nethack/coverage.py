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

"""Play every command of the library once on a game in a machine.

The safe commands play one after another on one branch of the game's start,
each from the map and back to it. A command that leaves the game somewhere
else, or a death, starts a new branch for the commands after it. The
commands that end or abandon the game each play on their own branch, up to
the confirmation they ask, which is cancelled.
"""

import time

from testflows.core import *

import actions.game as games
import actions.commands as commands
import actions.choose as choose
import actions.screen as screens
import actions.tasks as tasks

# On a disk with the driver, every task in every style, this many commands.
TASK_KINDS = ("act", "explore", "descend", "fuzz")
TASK_LIMIT = 15

# Commands that leave the game's terminal to another program: a shell, or a
# stopped process. Nothing on the screen would bring the game back.
LEAVES_TERMINAL = {
    "shell": "starts a shell on the game's terminal",
    "suspend": "stops the game's process",
}


@TestStep(Given)
def branch(self, command):
    """A new branch at the start of the game, named for the command it
    starts with and the time, since every branch forks at the same entry."""
    pool = self.context.pool
    name = f"coverage-{command}-{time.strftime('%Y%m%d%H%M%S')}"
    return games.fork(
        client=self.context.client,
        run_name=pool.root,
        at=f"#{pool.start}",
        name=name,
    )


@TestScenario
def command(self, game, command):
    """Play one command and check the game waits for a command again."""
    rng = self.context.random
    args = choose.arguments(command, rng)
    if not command.safe:
        # Its confirmation is cancelled: the command plays up to it.
        args["yn_default"] = None
    with When(f"playing {command.name}"):
        done = getattr(commands, command.name)(
            game=game, unsafe=not command.safe, **args
        )
    with Then("the game waits for a command again"):
        assert done.screen.mode == screens.MAP, error()
    note(f"keys {done.keys!r}")
    for message in done.messages:
        note(f"message: {message}")
    for window in done.windows:
        note("window:\n" + "\n".join(window[:6]))
    return done


@TestScenario
def task(self, game, kind, style):
    """Play a task of the driver and check every command it reported."""
    request = {"task": kind, "style": style, "limit": TASK_LIMIT, "seed": 1}
    if kind == "act":
        request["commands"] = [{"command": "search", "count": 2}, {"command": "look"}]
    with When(f"playing {kind} {style}"):
        played, stopped = commands.task(game=game, request=request)
    with Then("it played and said why it stopped"):
        assert played and stopped, error()
    with And("each command ended at a later entry"):
        entries = [done.screen.entry for done in played]
        assert entries == sorted(set(entries)), error()
    with And("the game waits for a command or is over"):
        assert played[-1].screen.mode in (screens.MAP, screens.DEAD), error()


@TestScenario
def skipped(self, reason):
    """A command the library has but does not play."""
    skip(reason)


@TestFeature
def coverage(self, only=None):
    """Play every command of the library."""
    chosen = [c for c in commands.COMMANDS if not only or c.name in only]
    game = None

    for c in chosen:
        if c.name in LEAVES_TERMINAL:
            Scenario(name=c.name, test=skipped)(reason=LEAVES_TERMINAL[c.name])
            continue
        if not c.safe or game is None or game.screen.mode != screens.MAP:
            if game is not None:
                with By(f"stopping {game.name}, done with"):
                    game.stop()
            with Given(f"a branch at the start of the game for {c.name}"):
                game = branch(command=c.name)
        Scenario(name=c.name, test=command, flags=TE)(game=game, command=c)

    if only or game is None or not game.driven():
        return
    for kind in TASK_KINDS:
        for style in sorted(tasks.STYLES):
            if game.screen.mode != screens.MAP:
                with By(f"stopping {game.name}, done with"):
                    game.stop()
                with Given(f"a branch at the start of the game for {kind}"):
                    game = branch(command=kind)
            Scenario(name=f"task {kind} {style}", test=task, flags=TE)(
                game=game, kind=kind, style=style
            )
