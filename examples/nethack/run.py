#!/usr/bin/env python3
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

"""NetHack played in a TestFlows Machine.

run.py new                      create the game the paths start from
run.py coverage                 play every command once
run.py upgrade --path p7        restore a legacy game on a fork with the current driver
run.py play                     play from the pool of paths
run.py paths list               the paths, best first
run.py paths show p7            the steps of a path
run.py paths progress p7        the score's parts at each step
run.py paths screen p7          the screen at its end
run.py paths record p7          its screens and recording, from its runs
run.py paths delete p7 p9       remove paths from the pool
run.py paths clean              keep the best paths of each level
run.py paths best               the best path
run.py paths prune --dry-run    preview stopped runs eligible for removal
run.py strategy                 the situations and the strategy topics
run.py strategy nutrition       a topic of STRATEGY.md
"""

import os
import random
import sys

from testflows.core import *

append_path(sys.path, current_dir(), pos=0)

import actions.agent as agents
import actions.kit as kit
from actions.parallel_agent import ParallelSession
import actions.game as games
import actions.paths as paths
import actions.upgrade as upgrade
import actions.history as history
import autonomous_play
import coverage
import manage_paths

COMMANDS = ("new", "coverage", "play", "paths", "strategy", "upgrade")
PATHS_COMMANDS = (
    "list",
    "show",
    "kit",
    "progress",
    "screen",
    "record",
    "delete",
    "clean",
    "best",
    "prune",
)
PATHS_COMMANDS_ON_RUNS = ("screen", "record")
# The pool by default: beside the program, wherever it is run from, in a
# folder git ignores.
POOL = os.path.join(current_dir(), "pools", "paths.json")


def argparser(parser):
    parser.add_argument(
        "command",
        nargs="?",
        default="play",
        choices=COMMANDS,
        help="what to do, default: play",
    )
    parser.add_argument(
        "paths_command",
        nargs="?",
        default=None,
        help=f"for paths, what to do: {', '.join(PATHS_COMMANDS)}, default: list;"
        " for strategy, a topic",
    )
    parser.add_argument(
        "ids", nargs="*", default=[], help="path ids, such as p7, or more topics"
    )
    parser.add_argument(
        "--session",
        default=os.environ.get("TESTFLOWS_MACHINE_SESSION", "nethack"),
        help="session the runs live in, default: $TESTFLOWS_MACHINE_SESSION or nethack",
    )
    parser.add_argument(
        "--disk", default="nethack", help="disk the game runs on, default: nethack"
    )
    parser.add_argument(
        "--run", default="nethack", help="name of the game's run, default: nethack"
    )
    parser.add_argument(
        "--paths-file",
        default=POOL,
        help="file the pool of paths is kept in, with its steps beside it in"
        " <name>.steps.jsonl, default: pools/paths.json in this directory",
    )
    parser.add_argument("--player", default="Hero", help="player name, default: Hero")
    parser.add_argument("--role", default="Valkyrie", help="role, default: Valkyrie")
    parser.add_argument("--race", default="dwarf", help="race, default: dwarf")
    parser.add_argument("--gender", default="female", help="gender, default: female")
    parser.add_argument(
        "--alignment", default="lawful", help="alignment, default: lawful"
    )
    parser.add_argument(
        "--starts",
        type=int,
        default=1,
        help="starts of the game to try, each with its own RNG seed; the best"
        " becomes the root, default: 1",
    )
    parser.add_argument(
        "--starts-parallel",
        type=int,
        default=1,
        help="starts run at once, up to the session's vCPUs, default: 1",
    )
    parser.add_argument(
        "--vtime-rate",
        default="1",
        help="machine time each retired branch is worth, ns, default: 1",
    )
    parser.add_argument("--cpus", type=int, default=None, help="vCPUs of the machine")
    parser.add_argument(
        "--mem", type=int, default=None, help="memory of the machine, MB"
    )
    parser.add_argument(
        "--plays", type=int, default=10, help="rounds of play, default: 10"
    )
    parser.add_argument(
        "--tries", type=int, default=3, help="plays of each path picked, default: 3"
    )
    parser.add_argument(
        "--plays-parallel",
        type=int,
        default=1,
        help="concurrent branches, all controlled by one conversation in agent mode,"
        " default: 1",
    )
    parser.add_argument(
        "--actions",
        type=int,
        default=20,
        help="commands in each play; with --agent, actions of 1 to 8 commands,"
        " default: 20",
    )
    parser.add_argument(
        "--backtrack",
        type=int,
        default=5,
        help="most steps a dead path is stepped back, drawn from 1 to it, before"
        " its best part is kept, default: 5",
    )
    parser.add_argument(
        "--checkpoint-every",
        "--actions-per-turn",
        type=int,
        default=10,
        help="with an agent, actions per model turn (0 uses the try budget). "
        "Without an agent, checkpoint every N commands (0 disables periodic checkpoints)",
    )
    parser.add_argument(
        "--best", action="store_true", help="always continue the best path"
    )
    parser.add_argument(
        "--full", action="store_true", help="continue a path from its last step"
    )
    parser.add_argument(
        "--path",
        dest="path_id",
        default=None,
        help="the path every play continues, such as p7, instead of one chosen by"
        " weight",
    )
    parser.add_argument(
        "--unpublished",
        action="store_true",
        help="publish campaign trials only after useful progress",
    )
    parser.add_argument(
        "--campaign-root",
        help="select full paths descended from this saved step and refill workers",
    )
    parser.add_argument("--seed", type=int, default=None, help="seed of the choices")
    parser.add_argument(
        "--step", type=int, default=None, help="the step for paths screen"
    )
    parser.add_argument(
        "--only-commands",
        type=str,
        default=None,
        help="comma-separated commands for coverage, default: all",
    )
    parser.add_argument(
        "--keep-starts",
        type=int,
        default=10,
        help="for paths prune, the best starts whose runs stay, default: 10",
    )
    parser.add_argument(
        "--dead",
        action="store_true",
        help="for paths prune, include dead paths in the preview",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="for paths prune, preview eligible runs (the default)",
    )
    parser.add_argument(
        "--delete-run",
        help="for paths prune, delete one eligible run by its full ID from the preview",
    )
    parser.add_argument(
        "--agent",
        nargs="?",
        const="claude",
        choices=tuple(agents.PROVIDERS),
        help="one agent across all rounds and tries (default with --agent: claude)",
    )
    parser.add_argument(
        "--no-background", action="store_true", help="only play explicit agent orders"
    )
    parser.add_argument(
        "--agent-turns",
        type=int,
        default=None,
        help="maximum model turns across all agent rounds and tries (default unlimited)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="model override, defaults to the selected provider's model",
    )
    parser.add_argument(
        "--effort",
        default=None,
        choices=("low", "medium", "high", "xhigh", "max"),
        help=f"default low for parallel Codex campaigns, otherwise {agents.EFFORT}",
    )


@TestModule
@ArgumentParser(argparser)
@Name("nethack")
def regression(
    self,
    command,
    paths_command,
    ids,
    session,
    disk,
    run,
    paths_file,
    player,
    role,
    race,
    gender,
    alignment,
    starts,
    starts_parallel,
    vtime_rate,
    cpus,
    mem,
    plays,
    tries,
    plays_parallel,
    actions,
    backtrack,
    checkpoint_every,
    best,
    full,
    path_id,
    campaign_root,
    unpublished,
    seed,
    step,
    only_commands,
    keep_starts,
    dead,
    dry_run,
    delete_run,
    agent,
    agent_turns,
    no_background,
    model,
    effort,
):
    """NetHack played in a TestFlows Machine."""
    pruning = command == "paths" and paths_command == "prune"
    if dry_run and not pruning:
        fail("--dry-run only applies to paths prune")
    if delete_run is not None and (not pruning or dry_run or not delete_run):
        fail("--delete-run requires paths prune without --dry-run and a full run ID")
    if pruning and (ids or keep_starts < 0):
        fail("paths prune takes no path IDs and requires a nonnegative --keep-starts")
    seed = seed if seed is not None else random.randrange(2**32)
    note(f"seed {seed}")
    self.context.random = random.Random(seed)
    if effort is None:
        effort = (
            "low"
            if campaign_root and plays_parallel > 1 and agent == "codex"
            else agents.EFFORT
        )
    session_type = ParallelSession if plays_parallel > 1 else agents.Session
    self.context.agent = (
        session_type(agent, model, effort, agent_turns) if agent else None
    )
    if self.context.agent:
        self.context.agent.background = not no_background
    if command == "upgrade":
        Scenario(test=upgrade.upgrade)(
            session=session, paths_file=paths_file, path_id=path_id, player=player
        )
        return
    if pruning:
        if not os.path.isfile(paths_file):
            fail(f"No pool at {paths_file}")
        with Given("a session"):
            self.context.client = games.connect(session=session)
        manage_paths.prune_runs(
            filename=paths_file, keep_starts=keep_starts, dead=dead, delete_run=delete_run
        )
        return
    self.context.paths_file = paths_file
    self.context.pool = pool = paths.Paths.load(
        paths_file, campaign=bool(campaign_root)
    )

    if unpublished and not campaign_root:
        fail("--unpublished requires --campaign-root")
    self.context.unpublished = unpublished
    self.context.campaign_root = None
    if campaign_root:
        if command != "play" or not agent or path_id:
            fail("--campaign-root requires agent play without --path")
        root = pool.get(campaign_root)
        if not root.steps or root.dead or not any(p is root for p in pool.paths):
            fail("the campaign needs a live starting path")
        self.context.campaign_root = root
        self.context.agent.rolling = True
        full = True

    if command == "strategy":
        names = ([paths_command] if paths_command else []) + ids
        with When("strategy"):
            manage_paths.show_strategy(names=names)
        return

    if command == "paths":
        paths_command = paths_command or "list"
        if paths_command not in PATHS_COMMANDS:
            fail(f"paths {paths_command}: one of {', '.join(PATHS_COMMANDS)}")
        # Only these read the runs; the others read the pool's files alone.
        if paths_command in PATHS_COMMANDS_ON_RUNS:
            with Given("a session"):
                self.context.client = games.connect(session=session)
        with When(f"paths {paths_command}"):
            if paths_command == "list":
                manage_paths.list_paths()
            elif paths_command == "kit":
                for id in ids or [p.id for p in pool.paths]:
                    path = pool.get(id)
                    age, items = kit.latest(path.steps)
                    message(f"{id} {kit.report(path.steps)}")
                    if ids and items:
                        message("\n".join(items))
            elif paths_command == "show":
                for id in ids:
                    manage_paths.show_path(id=id)
            elif paths_command == "screen":
                for id in ids:
                    manage_paths.show_screen(id=id, step=step)
            elif paths_command == "record":
                for id in ids:
                    manage_paths.record_path(id=id)
            elif paths_command == "progress":
                for id in ids:
                    manage_paths.show_progress(id=id)
            elif paths_command == "delete":
                manage_paths.delete_paths(ids=ids)
                pool.save(paths_file)
            elif paths_command == "clean":
                manage_paths.clean_paths()
                pool.save(paths_file)
            elif paths_command == "best":
                manage_paths.best_path()
        return

    if command == "play" and (winner := pool.winner()):
        note(f"Already ascended on {winner.run} at {winner.steps[-1].point}")
        return
    with Given("a session"):
        self.context.client = games.connect(session=session)

    if pool.root:
        note(f"the game starts from {pool.root} at #{pool.start}")
    else:
        # The pool is saved whatever the starts did: a start that fails leaves
        # the others, and the root chosen from them, worth keeping.
        try:
            Feature(
                name="the game the paths start from",
                test=autonomous_play.root,
                flags=TE,
            )(
                session=session,
                name=run,
                disk=disk,
                starts=starts,
                parallel=starts_parallel,
                vtime_rate=vtime_rate,
                cpus=cpus,
                mem=mem,
                character={
                    "name": player,
                    "role": role,
                    "race": race,
                    "gender": gender,
                    "alignment": alignment,
                },
            )
        finally:
            pool.save(paths_file)
        if not pool.root:
            fail("no start reached the game")

    if command == "coverage":
        only = set(only_commands.split(",")) if only_commands else None
        Feature(test=coverage.coverage)(only=only)
    elif command == "play":
        journal = None
        if agent:
            journal = self.context.agent.journal = history.Journal(paths_file)
            journal.write(
                "play",
                source=history.preserve_source(paths_file),
                provider=agent,
                model=model,
                effort=effort,
                seed=seed,
                root=campaign_root or path_id,
                unpublished=unpublished,
                parallel=plays_parallel,
                tries=tries,
                actions=actions,
                background=not no_background,
            )
        try:
            Scenario(test=autonomous_play.explore)(
                plays=plays,
                tries=tries,
                actions=actions,
                checkpoint_every=checkpoint_every,
                backtrack=backtrack,
                paths_file=paths_file,
                best=best,
                full=full,
                path_id=path_id,
                parallel=plays_parallel,
                session=session,
            )
        finally:
            if journal:
                journal.write("end", pid=os.getpid())


if main():
    regression()
