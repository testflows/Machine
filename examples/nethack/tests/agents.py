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

"""Offline tests. No Machine connection, CLI login or model tokens required."""

import asyncio
import contextvars
import json
import re
import tempfile
from collections import Counter
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from testflows.core import By, TestScenario
from testflows.asserts import raises

from actions import (
    agent,
    game,
    knowledge,
    library,
    parallel_agent,
    paths,
    providers,
    screen,
)
from .simulation import play


@TestScenario
def old_disk_quest_uses_terminal(self):
    status = screen.Status(0, 14, 133, 133, 32, 32, -14, 14, area="Home 1")
    current = screen.Screen([" " * 80] * 24, 1, 1, "map", "", status)
    g = game.Game(None, None, code=game.BUILT_IN)
    g.screen = current
    done = library.Done("look", {}, [":"], [], [], current)
    with patch.object(library, "play", return_value=done):
        played, answer = g.task(dict(task="act", commands=[dict(command="look")]))
    assert played == [done]
    assert answer["error"] == ""
    assert done.code == game.BUILT_IN


@TestScenario
def travel_resets_previous_destination(self):
    assert library.position_of(15, 5, (26, 14)) == "@Yyhh."


@TestScenario
def monitor_shows_live_quest_turn_before_batch_finishes(self):
    status = screen.Status(0, 14, 130, 133, 32, 32, -13, 14, area="Home 5", turn=13714)
    player = SimpleNamespace(
        steps=[SimpleNamespace(status=None)],
        game=SimpleNamespace(name="test", task_progress=(7, status)),
    )
    watch = parallel_agent.BranchWatch(player)
    assert "+7 commands T13714 Home 5" in watch.report()
    player.game.task_progress = None
    assert "+7" not in watch.report()


@TestScenario
def hunt_progress_across_rewinds(self):
    player = SimpleNamespace(
        steps=[SimpleNamespace(status=None)],
        game=SimpleNamespace(name="test"),
        throne_progress=(1, 89),
    )
    with patch.object(parallel_agent.time, "monotonic") as clock:
        clock.return_value = 0
        watch = parallel_agent.BranchWatch(player)
        watch.report(hunting=True)
        clock.return_value = 60
        assert "no new sit" in watch.report(hunting=True)
        player.throne_progress = (2, 89)
        assert "no new" not in watch.report(hunting=True)
        clock.return_value = 120
        assert "no new sit" in watch.report(hunting=True)


@TestScenario
def random_fork_keeps_wish_and_equipped_kit(self):
    rng = Mock()
    rng.triangular.return_value = 0
    worn = ["B - gray dragon scale mail (being worn)"]

    def step(items=None, wishes=None):
        return paths.Step(
            "inventory", {}, [], 1, "map", inventory=items, wished=wishes or []
        )

    path = paths.Path("p1", "run", [step(), step(wishes=["armor"]), step()])
    assert path.select_stop_index(rng) == 2
    path.steps.extend([step(worn), step(), step(worn)])
    assert path.select_stop_index(rng) == 4
    path.steps.extend([step(["B - gray dragon scale mail"]), step(worn)])
    assert path.select_stop_index(rng) == 8
    assert path.cut(1).steps == path.steps[:1]


@TestScenario
def clean_keeps_distinct_protections(self):
    pool = paths.Paths()
    for i, item in enumerate(["shield of reflection", "gray dragon scale mail"] * 2):
        step = paths.Step(
            "inventory", {}, [], 1, "map", inventory=[f"a - {item} (being worn)"]
        )
        pool.paths.append(paths.Path(str(i), "run", [step]))
    with patch.object(paths, "note"):
        pool.clean(keep=1)
    assert [p.id for p in pool.paths] == ["0", "1"]


@TestScenario
def search_timeout_never_sends_key_twice(self):
    for update in (1, 2):
        run = Mock()
        g = game.Game(None, run)
        g.screen = SimpleNamespace(last_update=1)
        g.drive = Mock(
            side_effect=game.machine.errors.InvalidArgument(
                "Search took longer than 10s: ."
            )
        )
        g.settle = Mock(
            return_value=SimpleNamespace(last_update=update, mode=screen.MENU)
        )
        if update == 2:
            assert g.keys("i").last_update == 2
        else:
            with raises(game.machine.errors.InvalidArgument):
                g.keys("i")
        run.send.assert_called_once()


@TestScenario
def background_waits_on_hidden_throne(self):
    status = screen.Status(10, 0, 61, 70, 3, 3, 6, 9, st="16")
    draw = screen.Screen([" " * 80] * 24, 1, 1, "map", "", status)
    p = SimpleNamespace(game=SimpleNamespace(screen=draw), steps=[])
    for cmd, messages in [
        ("look", ["There is an opulent throne here."]),
        ("inventory", []),
    ]:
        p.steps = paths.extend(p.steps, library.Done(cmd, {}, [], messages, [], draw))
        assert not parallel_agent.ParallelSession.safe_to_explore(p)
    p.steps = paths.extend(p.steps, library.Done("move", {}, ["h"], [], [], draw))
    assert parallel_agent.ParallelSession.safe_to_explore(p)


@TestScenario
async def hunt_across_turns(self):
    session = parallel_agent.ParallelSession("codex", None, None, 2)
    session.background = False
    session.errors = {}
    session.start = AsyncMock()
    session.save_turn = AsyncMock()
    release = asyncio.Event()
    players = []
    for i in range(8):
        status = screen.Status(10, 0, 61, 70, 3, 3, 6, 9, st="16")
        draw = screen.Screen([" " * 80] * 24, 1, 1, "map", "", status)
        g = SimpleNamespace(
            name=f"p{i}", screen=draw, driven=lambda: True, timings=Counter()
        )
        player = agent.Player(
            g, paths.extend([], library.Done("look", {}, [], [], [], draw))
        )
        player.branch_key = g.name
        player.audit = AsyncMock()

        async def act(args, p=player):
            p.budget -= 1
            return agent.text("played")

        player.act = AsyncMock(side_effect=act)
        players.append(player)

    async def hunt(args):
        await release.wait()
        players[0].budget -= 1
        return agent.text("finished")

    players[0].throne = hunt

    async def turn(prompt):
        if session.remaining == 1:
            await session.dispatch("p0", "throne", {})
        else:
            assert "Branch p0, step" not in prompt
            skipped = await session.dispatch("p0", "act", {})
            assert "skipped" in skipped["content"][0]["text"]
        await asyncio.gather(
            *(session.dispatch(p.branch_key, "act", {}) for p in players[1:])
        )
        if not session.remaining:
            assert not release.is_set()
            release.set()
        return providers.Reply("shared", "reply", "", 1)

    session.client = SimpleNamespace(turn=turn)
    group = [(p, contextvars.copy_context(), 2, 1, None) for p in players]
    with tempfile.TemporaryDirectory() as d, patch.object(parallel_agent, "note"):
        await asyncio.wait_for(session.play_group(group, d + "/pool.json"), 5)
    assert not session.errors
    assert not session.hunts
    players[0].act.assert_not_called()
    assert [p.act.await_count for p in players[1:]] == [2] * 7
    assert abs(sum((p.cost for p in players)) - 2) < 1e-07
    assert session.save_turn.await_count == 15


@TestScenario
def go_uses_existing_machine(self):
    run = Mock()
    retry = game.go_named(run, "#42", "retry")
    run.go.assert_called_once_with("#42", name="retry")
    run.fork.assert_not_called()
    run.stop.assert_not_called()
    assert retry is run.go.return_value


@TestScenario
def throne_rewind_resets_terminal_cursor(self):
    run = Mock()
    g = game.Game(None, run)
    g.next_entry = 98
    g.overview_rows = ["stale"]
    g.rewind_attempt("#42")
    run.rewind.assert_called_once_with(to="#42")
    run.go.assert_not_called()
    run.fork.assert_not_called()
    run.stop.assert_not_called()
    assert g.next_entry is None
    assert g.overview_rows == []


@TestScenario
async def throne_protects_later_branch(self):
    status = screen.Status(10, 0, 61, 70, 3, 3, 6, 9, st="16")
    draw = screen.Screen([" " * 80] * 24, 1, 1, "map", "", status)
    g = SimpleNamespace(name="p1", driven=lambda: True, screen=draw)
    player = agent.Player(g, [])
    player.record(
        [library.Done(c, {}, [], [], [], draw) for c in ("look", "sit")], "hunt"
    )
    player.go_back = AsyncMock()
    checkpoint = object()
    g.rewind_attempt = Mock(
        side_effect=game.machine.errors.Conflict("branches forked past entry 10")
    )
    assert not await player.rewind_throne(0, checkpoint)
    assert player.go_back.await_args.kwargs["checkpoint"] is checkpoint
    g.rewind_attempt.side_effect = game.machine.errors.Conflict("busy")
    with raises(game.machine.errors.Conflict):
        await player.rewind_throne(0, checkpoint)
    player.go_back.assert_awaited_once()
    player.steps[-1].wished = ["wish"]
    with raises(RuntimeError):
        await player.rewind_throne(0, checkpoint)
    assert g.rewind_attempt.call_count == 2


@TestScenario
async def repeated_sits_require_throne_tool(self):
    player = SimpleNamespace(budget=1, over=lambda: False)
    result = await agent.Player.act(
        player, {"reason": "wish", "commands": [{"command": "sit"}] * 8}
    )
    assert "throne tool" in result["content"][0]["text"]
    assert player.budget == 1


@TestScenario
async def throne_retries(self):
    for terrain, limit, wish, interruption, expected in [
        (False, 40, None, False, []),
        (True, 40, 3, False, [0, 1, 2]),
        (True, 3, None, False, [0, 1, 2]),
        (True, 40, None, "corpse", [0]),
        (True, 40, None, "damage", [0]),
        (True, 89, None, "last worker", [0, 1]),
        (True, 4, None, "duplicate", [0, 1, 2, 4]),
        (True, 40, None, "short search", [0, 1, 2]),
        (True, None, None, False, list(range(89))),
        (True, 178, None, False, list(range(178))),
    ]:
        async with By(
            f"terrain {terrain}, limit {limit}, wish {wish}, interruption {interruption}"
        ):

            def draw(turn):
                status = screen.Status(10, 0, 61, 70, 3, 3, 6, 9, st="16", turn=turn)
                return screen.Screen([" " * 80] * 24, 1, 1, "map", "", status)

            g = SimpleNamespace(name="p1", driven=lambda: True, screen=draw(0))
            start = library.Done("look", {}, [":"], [], [], g.screen)
            player = agent.Player(g, paths.extend([], start))
            player.budget = 1
            sits = []

            async def play(requests, reason):
                command = requests[0]["command"]
                turn = g.screen.status.turn
                messages, wished = [], []
                if command == "look" and terrain:
                    messages = ["There is an opulent throne here."]
                if command == "sit":
                    messages = ["You sit on the opulent throne."]
                    if interruption == "corpse":
                        messages = [
                            "You sit on the corpse.  It's not very comfortable..."
                        ]
                    sits.append(turn)
                    if len(sits) == wish:
                        assert requests[0]["wish"] == "4 blessed potions of gain level"
                        wished = [requests[0]["wish"]]
                g.screen = draw(
                    turn + (requests[0].get("count", 1) if command != "look" else 0)
                )
                if interruption == "duplicate" and requests[0].get("count") == 3:
                    g.screen.status.turn = 2
                if interruption == "short search" and command == "search":
                    g.screen.status.turn = min(g.screen.status.turn, 2)
                if interruption == "damage" and command == "search":
                    g.screen.status.hp = 15
                done = library.Done(
                    command, {}, [], messages, [], g.screen, wished=wished
                )
                player.record([done], reason)
                return [done], ""

            def read():
                g.screen = draw(player.steps[-1].status.turn)

            g.read = read
            g.rewind_attempt = Mock()
            g.checkpoint = Mock(side_effect=lambda: g.screen.status.turn)
            player.play_commands = play
            if interruption == "last worker":
                player.finish_hunt_early = lambda: len(sits) >= 2
            await player.throne(
                {
                    "reason": "wish",
                    **({"attempts": limit} if limit else {}),
                    **({"wish": "4 blessed potions of gain level"} if wish else {}),
                }
            )
            assert sits == expected
            if interruption == "corpse":
                assert "0 sits" in player.last_stop
                assert "clear the square" in player.last_stop
            assert g.checkpoint.call_count == int(terrain)
            targets = [call.args[0] for call in g.rewind_attempt.call_args_list]
            assert targets == [0] * len(targets)
            assert g.screen.status.turn == (wish if wish else 0)
            assert g.rewind_attempt.call_count == len(sits) - int(bool(wish)) + {
                "damage": 1,
                "short search": 3,
                "duplicate": 1,
            }.get(interruption, 0)
            assert player.budget == 0
            assert bool(player.steps[-1].wished) == bool(wish)


@TestScenario
def turn_attribution_across_rewind(self):
    status = screen.Status(1, 0, 15, 15, 3, 3, 6, 1, st="16")
    draw = screen.Screen([" " * 80] * 24, 1, 1, "map", "", status)
    machine = SimpleNamespace(name="p1", driven=lambda: True, timings=Counter())
    player = agent.Player(machine, [])
    command = library.Done("search", {}, ["s"], [], [], draw)
    player.record([command], "before rewind")
    machine.name = "p1r"
    player.record([command], "after rewind")
    player.record_turn(providers.Reply("thread", "turn", ""))
    assert [s.source_run for s in player.steps] == ["p1", "p1r"]
    assert [(s.agent_session, s.agent_message) for s in player.steps] == [
        ("thread", "turn")
    ] * 2


@TestScenario
def shared_knowledge(self):

    with tempfile.TemporaryDirectory() as folder:
        file = folder + "/paths.json"
        known = knowledge.Knowledge()
        known.learn(
            "p1",
            ["potion of speed (cyan)", "o - a shield (being worn)"],
            ["The Dungeons of Doom: levels 1 to 14", "Level 5:", "A fountain."],
        )
        knowledge.save(known, file)
        known = knowledge.load(file)
        known.learn(
            "p2",
            ["wand of make invisible (brass)", "potion of speed (cyan)"],
            ["The Dungeons of Doom: levels 1 to 6", "Level 5:", "A grave."],
        )
        knowledge.save(known, file)
        shared = knowledge.load(file).text()
        assert "being worn" not in shared
        for item in (
            "cyan = potion of speed (p1)",
            "brass = wand of make invisible (p2)",
            "levels 1 to 14",
            "A fountain. (p1)",
            "A grave. (p2)",
        ):
            assert item in shared


@TestScenario
def eight_branches(self):
    output = play("parallel")
    assert output.count("OPEN_AGENT") == 1
    assert output.count("CLOSE_AGENT") == 1
    assert "BATCH 8" in output
    assert output.count("BACKGROUND p") == 16
    assert output.count("ACTION p") == 32


@TestScenario
def explicit_orders_only(self):
    output = play("parallel", "explicit")
    assert "BACKGROUND p" not in output
    assert "ACTION p" in output
    assert output.count("OPEN_AGENT") == 1


@TestScenario
def context_refresh(self):
    output = play("parallel", "refresh")
    assert output.count("OPEN_AGENT") == 2
    assert output.count("CLOSE_AGENT") == 2
    assert output.count("ACTION p") == 32


@TestScenario
def shared_session(self):
    # The PTY can prepend a color reset to the first provider event.
    output = re.sub(r"\x1b\[[0-9;]*m", "", play("simulate"))
    events = [
        line
        for line in output.splitlines()
        if line.startswith(("OPEN_AGENT", "CLOSE_AGENT", "BRANCH ", "ACTION "))
    ]
    assert events == [
        "OPEN_AGENT",
        "BRANCH p2",
        "ACTION p2",
        "BRANCH p3",
        "ACTION p3",
        "BRANCH p4",
        "ACTION p4",
        "CLOSE_AGENT",
    ]


@TestScenario
async def claude_turns_share_client(self):
    import claude_agent_sdk as sdk

    totals = iter([0.25, 0.75])

    class Result:
        usage = dict(
            input_tokens=5,
            output_tokens=3,
            cache_read_input_tokens=2,
            cache_creation_input_tokens=1,
        )
        session_id = "shared"
        is_error = False

        def __init__(self):
            self.total_cost_usd = next(totals)

    async def response():
        yield Result()

    with patch.object(sdk, "ClaudeSDKClient") as factory, patch.object(
        sdk, "ResultMessage", Result
    ):
        connection = factory.return_value
        client = connection.__aenter__.return_value
        client.receive_response = response
        async with providers.claude(
            agent.SYSTEM, agent.TOOLS, AsyncMock(), None, "medium"
        ) as conversation:
            first = await conversation.turn("branch A")
            second = await conversation.turn("branch B")
        factory.assert_called_once()
        connection.__aexit__.assert_awaited_once()
        assert client.query.await_count == 2
        assert first.session == second.session
        assert first.usage == dict(input=8, output=3, cached=2, cache_write=1)
        assert (first.cost, second.cost) == (0.25, 0.5)


@TestScenario
async def codex_protocol(self):
    process = SimpleNamespace(
        stdin=SimpleNamespace(drain=AsyncMock()), stdout=AsyncMock()
    )
    sent = []
    process.stdin.write = lambda data: sent.append(json.loads(data))
    params = dict(
        threadId="thread",
        turnId="turn",
        tool="strategy",
        arguments={"topic": "nutrition"},
    )
    events = [
        {"id": 1, "result": {"turn": {"id": "turn"}}},
        {
            "id": 2,
            "method": "item/tool/call",
            "params": dict(params, turnId="stale"),
        },
        {"id": 3, "method": "item/tool/call", "params": params},
        *[
            dict(
                method="thread/tokenUsage/updated",
                params=dict(
                    params,
                    tokenUsage=dict(
                        total=dict(
                            inputTokens=i,
                            outputTokens=9,
                            cachedInputTokens=5,
                            reasoningOutputTokens=4,
                        )
                    ),
                ),
            )
            for i in (18, 21)
        ],
        {
            "method": "turn/completed",
            "params": {
                "threadId": "thread",
                "turn": {"id": "turn", "status": "completed"},
            },
        },
    ]
    process.stdout.readline.side_effect = [json.dumps(e).encode() for e in events]
    call = AsyncMock(return_value=agent.text("topic text"))
    client = providers.Codex(process, call, "medium")
    client.thread = "thread"
    client.usage = dict(
        inputTokens=10, outputTokens=3, cachedInputTokens=2, reasoningOutputTokens=1
    )
    reply = await client.turn("play")
    call.assert_awaited_once_with("strategy", {"topic": "nutrition"})
    assert "error" in sent[1]
    assert sent[2]["result"]["contentItems"][0]["text"] == "topic text"
    assert reply.session == "thread"
    assert reply.usage == dict(input=11, output=6, cached=3, reasoning=3)


@TestScenario
async def blocked_self_teleport_keeps_budget(self):
    player = SimpleNamespace(
        budget=1, over=lambda: False, steps=[SimpleNamespace(asmodeus=7)]
    )
    result = await agent.Player.act(
        player, {"reason": "escape", "commands": [{"command": "teleport"}]}
    )
    assert "blocks self-teleport" in result["content"][0]["text"]
    assert player.budget == 1


@TestScenario
async def codex_timeout_excludes_machine_work(self):
    """A long action finishes exactly once even if the next reply never arrives."""

    async def move(name, args):
        await asyncio.sleep(0.08)
        return agent.text("moved")

    call = AsyncMock(side_effect=move)
    client = providers.Codex(None, call, None)
    client.thread = "thread"
    client.idle_seconds = 0.04
    client.request = AsyncMock(return_value={"turn": {"id": "turn"}})
    client.send = AsyncMock()
    event = dict(
        id=1,
        method="item/tool/call",
        params=dict(threadId="thread", turnId="turn", tool="act", arguments={}),
    )

    async def receive():
        if call.await_count:
            await asyncio.Event().wait()
        return event

    client.receive = receive
    try:
        await asyncio.wait_for(client.turn("play"), 2)
    except providers.CodexStalled as error:
        assert error.reply.message == "turn"
    else:
        assert False, "expected a timeout after the completed move"
    call.assert_awaited_once()
    client.send.assert_awaited_once()
    call.side_effect = TimeoutError("Machine timeout")
    call.reset_mock()
    with raises(TimeoutError):
        await client.turn("play")


@TestScenario
async def controller_restarts_from_partial_turn(self):
    """Save a completed order, retain the untouched sibling and refresh live prompts."""
    session = parallel_agent.ParallelSession("codex", None, None, 2)
    session.background = False
    session.rolling = True
    session.errors = {}
    session.group = []
    session.start = AsyncMock()
    session.save_turn = AsyncMock()
    session.shutdown = AsyncMock()
    session.refill = AsyncMock()
    players = []
    for key in ("p1", "p2"):
        status = screen.Status(10, 0, 61, 70, 3, 3, 6, 9, st="16")
        draw = screen.Screen([" " * 80] * 24, 1, 1, "map", "", status)
        g = SimpleNamespace(
            name=key, screen=draw, driven=lambda: True, timings=Counter()
        )
        player = agent.Player(
            g, paths.extend([], library.Done("look", {}, [], [], [], draw))
        )
        player.branch_key = key
        player.audit = AsyncMock()
        player.save_progress = Mock()
        players.append(player)

    async def turn(prompt):
        if session.remaining:
            players[0].budget -= 1
            raise providers.CodexStalled(providers.Reply("old", "partial", ""))
        assert "Branch p2, step" in prompt
        players[1].budget -= 1
        return providers.Reply("new", "fresh", "")

    session.client = SimpleNamespace(turn=turn)
    group = [(p, contextvars.copy_context(), 2, 1, None) for p in players]
    with tempfile.TemporaryDirectory() as d, patch.object(parallel_agent, "note"):
        await asyncio.wait_for(session.play_group(group, d + "/pool.json"), 5)
    session.shutdown.assert_awaited_once()
    assert session.save_turn.await_count == 2
    for player in players:
        player.save_progress.assert_called_once()


@TestScenario
async def codex_retries_startup_only(self):
    """A stuck startup gets a new server. A timeout in the caller never retries."""
    first, second = AsyncMock(), AsyncMock()
    first.start.side_effect = TimeoutError()
    first.idle_seconds = second.idle_seconds = 1
    with patch.object(providers, "app_server") as server:
        server.return_value.__aenter__.side_effect = [first, second]
        with raises(TimeoutError):
            async with providers.codex("play", [], None, None, None) as client:
                assert client is second
                raise TimeoutError("caller")
        assert server.call_count == 2
        assert server.return_value.__aexit__.await_count == 2


@TestScenario
def driver_search_timeout_requires_a_complete_reply(self):
    for complete in (True, False):
        run = Mock()
        g = game.Game(None, run)
        g.next_entry = 8
        timeout = game.machine.errors.InvalidArgument(
            "Search took longer than 10s: (?!)"
        )
        run.run.side_effect = timeout
        lines = [SimpleNamespace(line=1, last_entry_id=8, text=game.TASK)]
        if complete:
            lines.append(
                SimpleNamespace(
                    line=2, last_entry_id=9, text='done {"played":0,"error":""}'
                )
            )
        run.output.lines.side_effect = [timeout, lines]
        g.read = Mock()
        with patch.object(game.time, "sleep"):
            if complete:
                assert g.task_once({"task": "act"})[1]["played"] == 0
                assert g.next_entry == 10
            else:
                with raises(game.machine.errors.InvalidArgument):
                    g.task_once({"task": "act"})
        run.send.assert_called_once()
        run.run.assert_called_once()


@TestScenario
def driver_reads_only_entries_after_the_last_reply(self):
    run = Mock()
    g = game.Game(None, run)
    g.screen = SimpleNamespace(entry=4000000)
    g.read = Mock()
    run.output.lines.side_effect = [
        [
            SimpleNamespace(line=1, last_entry_id=entry - 1, text=game.TASK),
            SimpleNamespace(
                line=2, last_entry_id=entry, text='done {"played":0,"error":""}'
            ),
        ]
        for entry in (4000100, 4000200, 4000300)
    ]
    for point in (4000000, 4000100, 4000050):
        if point == 4000050:
            g.rewind_attempt("#4000050")
            g.screen = SimpleNamespace(entry=point)
        g.task_once({"task": "act"})
        run.output.lines.assert_called_with(source=game.TASKS, entries=f"{point+1}:")
    assert run.send.call_count == 3
