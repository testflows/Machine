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

"""Upgrade a legacy NetHack container on an isolated Machine fork."""

import fcntl
from pathlib import Path
import re
import time

from testflows.core import TestScenario, Given, When, Then, note

from . import game as games, kit, library, paths, screen

DRIVER = Path(__file__).resolve().parents[1] / "disk" / "driver.py"


def verify(original, restored, before, after):
    """Refuse to publish a partial restoration or an unverified inventory."""
    if restored.mode != screen.MAP or restored.status != original.status:
        raise library.GameError("restored hero status differs from the parent")
    if any(original.rows[i] != restored.rows[i] for i in screen.MAP_ROWS):
        raise library.GameError("restored map differs from the parent")
    if not before or before != after:
        raise library.GameError("restored inventory differs from the parent")


def restart_policy(run, name, policy):
    result = run.exec(["docker", "update", "--restart=" + policy, name])
    if result.exit_code != 0:
        raise library.GameError("could not set the game container restart policy")


def restore(game, player):
    """NetHack saves by exiting. Restart the same container once with the new driver."""
    run = game.run
    name = next(c.name for c in run.containers() if c.service == games.CODE_CONTAINER)
    installed = run.put(
        DRIVER.read_bytes(), "/opt/driver/driver.py", container=games.CODE_CONTAINER
    )
    if installed.exit_code != 0:
        raise library.GameError("could not install the driver")
    restart_policy(run, name, "always")
    prompt = game.keys("S")
    if prompt.mode != screen.YN or not prompt.top.startswith("Really save?"):
        raise library.GameError("NetHack did not offer to save")
    run.send("y", device=game.source, newline=False)
    game.drive(within="4s")
    if screen.NAME_PROMPT not in game.read().text:
        raise library.GameError("expected the restarted game's name prompt")
    restart_policy(run, name, "no")
    game.code = ""
    game.next_entry = None
    game.update_code()
    if game.code != games.CODE_HASH:
        raise library.GameError("new driver failed to load the current library")
    welcome = game.keys(player + library.ENTER)
    if "Restoring save file" not in welcome.text:
        raise library.GameError("the game did not restore the save")
    for _ in range(5):
        if game.screen.mode != screen.MORE:
            break
        game.keys(" ")


def migrate(game, parent, player):
    """Return the first verified, forkable step handled by the current driver."""
    original = game.read()
    if (
        original.mode != screen.MAP
        or not original.status
        or original.status != parent.status
        or not re.fullmatch(r"[A-Za-z0-9_]+", player)
        or not original.status.title.startswith(player + " the ")
    ):
        raise library.GameError("the fork does not show the saved player on a map")
    before = kit.inventory(library.play(game, "inventory").windows)
    if not before or game.screen.status != original.status:
        raise library.GameError("could not verify the original inventory")
    restore(game, player)
    if game.screen.mode != screen.MAP or game.screen.status != original.status:
        raise library.GameError("restore did not return to the same turn")
    game.overview_dlvl = original.status.dlvl
    played, answer = game.task({"task": "act", "commands": [{"command": "inventory"}]})
    if answer["error"] or len(played) != 1 or played[0].command != "inventory":
        raise library.GameError("new driver failed the inventory task")
    done = played[0]
    after = kit.inventory(done.windows)
    verify(original, done.screen, before, after)
    terminal = game.read()
    verify(original, terminal, before, after)
    done.screen = terminal
    game.checkpoint()
    note(
        f"Restored {player} at turn {terminal.status.turn} with {len(before)} inventory entries"
    )
    return done


@TestScenario
def upgrade(self, session, paths_file, path_id, player):
    """Append one verified descendant. Never edit or save inside the source run."""
    if not path_id:
        raise ValueError("upgrade requires --path")
    filename = str(Path(paths_file).resolve())
    with open(filename + ".campaign.lock", "a") as lease:
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Stop the campaign before upgrading its pool") from None
        pool = paths.Paths.load(filename)
        parent = pool.get(path_id)
        if not parent.steps or parent.dead or parent.steps[-1].code != games.BUILT_IN:
            raise ValueError("choose a live path with a legacy built-in driver")
        with Given("a disposable fork at the saved map"):
            client = games.connect(session=session)
            new_id = pool.new_id()
            tip = parent.steps[-1]
            branch = games.fork_parent(client, parent.run, tip.point, new_id, None)
            game = games.Game(
                client, branch, wished=paths.wished(parent.steps), code=tip.code
            )
        try:
            with When("restoring the hero with the updated driver"):
                done = migrate(game, parent, player)
        finally:
            game.stop(wait=True)
        with Then("publishing the verified continuation"):
            steps = paths.extend(parent.steps.copy(), done)
            steps[-1].source_run = game.name
            steps[-1].reason = "Restored the saved game using the updated driver."
            pool.paths.append(
                paths.Path(
                    new_id, game.name, steps, parent=path_id, created=time.time()
                )
            )
            pool.save(filename)
            note(f"Upgraded {path_id} to {new_id}. Resume with --from-path {new_id}")
