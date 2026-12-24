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

"""Isolated TestFlows play with a simulated Machine and provider."""

import asyncio
import re
import shlex
import sys
import tempfile
import threading
from collections import Counter
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

from testflows.connect import Shell
from testflows.core import When

from actions import agent, game, library, paths, providers, screen


def play(*modes):
    """Run the real CLI in a separate process so its patches stay local."""
    command = shlex.join([sys.executable, "-m", "tests.simulation", *modes])
    with When("running simulated play in a terminal"), Shell() as shell:
        result = shell(command, timeout=5, total=40)
        assert result.exitcode == 0, result.output[-2500:]
        return result.output


def simulate(parallel):
    """Run TestFlows in a child process with only Machine and the model stubbed."""
    import run

    status = screen.Status(1, 0, 15, 15, 3, 3, 6, 1, st="16")

    def draw():
        return screen.Screen([" " * 80] * 24, 1, 1, "map", "", status)

    def done():
        return library.Done("search", {}, ["s"], [], [], draw())

    def fork(**kwargs):
        return SimpleNamespace(
            name=kwargs["name"],
            task=lambda request: task(kwargs["name"], request),
            screen=draw(),
            driven=lambda: True,
            inventory=lambda: [],
            checkpoint=lambda: print("CHECKPOINT_CREATED"),
            stopped=False,
            timings=Counter(),
        )

    rolling = "rolling" in sys.argv
    explicit = "explicit" in sys.argv
    barrier = threading.Barrier(parallel)
    thinking = threading.Barrier(parallel + 1)

    def task(name, request):
        if request["task"] == "descend":
            thinking.wait(timeout=5)
            print("BACKGROUND", name)
        elif parallel > 1:
            barrier.wait(timeout=5)
        print("ACTION", name)
        return [done()], dict(error="", played=1, stopped=agent.ACTED)

    @asynccontextmanager
    async def fake(system, tools, call, model, effort):
        print("OPEN_AGENT")

        async def turn(prompt):
            if "Test on this branch only" in prompt:
                print("REVIEW_ASSIGNED")
            if rolling and explicit and "Campaign strategy review" in prompt:
                reply = await call(
                    "adapt",
                    dict(
                        parent="p1",
                        reason="Repeated starts",
                        tactic="Search for a second exit",
                        first="Search the north wall",
                        stop="After five turns",
                    ),
                )
                if reply.get("is_error"):
                    raise AssertionError(reply)
                print("REVIEW_ACCEPTED")
            await call("strategy", {"topic": "nutrition"})
            action = {"reason": "search", "commands": [{"command": "search"}]}
            if parallel > 1:
                branches = re.findall(r"Branch (p[0-9]+), step", prompt)
                print("BATCH", len(branches))
                if not explicit:
                    await asyncio.to_thread(thinking.wait, 5)
                    # An order from an old screen must only return the refreshed state.
                    stale = await call(
                        "batch",
                        {"orders": [{"branch": b, "act": action} for b in branches]},
                    )
                    if stale["content"][0]["text"].count("Order skipped") != parallel:
                        raise AssertionError(stale)
                result = await call(
                    "batch",
                    {"orders": [{"branch": b, "act": action} for b in branches]},
                )
            else:
                print("BRANCH", prompt.split("Playing branch ")[1].split()[0])
                result = await call("act", action)
            if result.get("is_error"):
                raise RuntimeError(result)
            return providers.Reply("shared", "msg", "progress")

        try:
            yield SimpleNamespace(turn=turn)
        finally:
            print("CLOSE_AGENT")

    if explicit:
        agent.Player.dip_for_excalibur = AsyncMock(
            side_effect=AssertionError("unexpected auto dip")
        )
    if "refresh" in sys.argv:
        run.ParallelSession.context_limit = 1
    game.connect = lambda **kwargs: print("SESSION_OPEN")
    game.fork = fork
    agent.PROVIDERS["codex"] = fake
    with tempfile.TemporaryDirectory() as folder:
        file = folder + "/paths.json"
        root = paths.Path("p1", "root", paths.extend([], done()))
        paths.Paths(root="root", next_id=1, paths=[root]).save(file)
        sys.argv = [
            "run.py",
            "play",
            "--agent",
            "codex",
            "--paths-file",
            file,
            "--plays",
            "8",
            "--tries",
            "2",
            "--actions",
            "2" if parallel > 1 and not (rolling and explicit) else "1",
            "--full",
            "--plays-parallel",
            str(parallel),
            "--agent-turns",
            "3",
        ]
        if rolling:
            sys.argv.extend(["--campaign-root", "p1"])
        if explicit:
            sys.argv.append("--no-background")
        run.regression()


if __name__ == "__main__":
    simulate(8 if "parallel" in sys.argv else 1)
