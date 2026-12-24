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

"""Offline campaign and branch tests. No provider or Machine credentials needed."""

import asyncio
import contextvars
import json
import random
import subprocess
import tempfile
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from testflows.asserts import raises
from testflows.core import TestScenario

import campaign
import autonomous_play
from actions import knowledge, review, swamp, upgrade
from actions import agent, game, kit, library, parallel_agent, paths, screen, tactics
from .simulation import play


def draw(turn=1, area=""):
    status = screen.Status(
        0 if area else 15, 0, 100, 100, 20, 20, -12, 14, turn=turn, area=area
    )
    rows = [""] * 24
    rows[7] = "   @"
    rows[10] = " " * 32 + "^"
    return screen.Screen(rows, turn, turn, "map", "", status)


def step(turn=1, area=""):
    return paths.step_of(library.Done("search", {}, ["s"], [], [], draw(turn, area)))


def saved_pool(self):
    pool = SimpleNamespace()
    tmp = tempfile.TemporaryDirectory()
    self.context.cleanup(tmp.cleanup)
    pool.file = tmp.name + "/paths.json"
    pool.state = Path(pool.file + ".campaign.json")
    pool.stop = Path(pool.file + ".stop")
    root = paths.Path("p1", "test", [step()])
    paths.Paths(root="test", paths=[root], next_id=1).save(pool.file)
    pool.args = campaign.options(
        [
            "--paths-file",
            pool.file,
            "--from-path",
            "p1",
            "--session",
            "test",
            "--retries",
            "1",
        ]
    )
    return pool


def extend(fixture, won=False):
    pool = paths.Paths.load(fixture.file)
    parent = pool.paths[-1]
    leaf = step(pool.next_id + 1)
    leaf.won = won
    pool.paths.append(
        paths.Path(pool.new_id(), "child", [*parent.steps, leaf], parent=parent.id)
    )
    pool.save(fixture.file)


@TestScenario
def room_progress_at_the_same_turn_counts_as_progress(self):
    fixture = saved_pool(self)
    fixture.args.batches = 1

    def launch(cmd, timeout, lock):
        pool = paths.Paths.load(fixture.file)
        pool.new_id()
        pool.save(fixture.file)
        stage.return_value = 2
        return 0

    with patch.object(campaign.tactics, "sanctum_stage", return_value=1) as stage:
        assert campaign.supervise(fixture.args, None, launch) == 0
    assert json.loads(fixture.state.read_text())["plateaus"] == 0


@TestScenario
def recovery_reselection_win_and_restart(self):
    fixture = saved_pool(self)
    calls = []

    def launch(cmd, timeout, lock):
        calls.append(cmd)
        if len(calls) == 1:
            return 1
        extend(fixture, won=len(calls) == 3)
        return 0

    sleep = Mock()
    assert campaign.supervise(fixture.args, None, launch, sleep) == 0
    assert sleep.call_count == 5
    assert len(calls) == 3
    assert calls[0][calls[0].index("--plays-parallel") + 1] == "8"
    assert json.loads(fixture.state.read_text())["winner"] == "p3"
    assert campaign.supervise(fixture.args, None, launch) == 0
    assert len(calls) == 3


@TestScenario
def latched_stop_before_launch_and_during_retry(self):
    fixture = saved_pool(self)
    launch = Mock(return_value=1)
    fixture.stop.touch()
    assert campaign.supervise(fixture.args, None, launch) == 0
    launch.assert_not_called()
    fixture.stop.unlink()
    campaign.supervise(fixture.args, None, launch, lambda _: fixture.stop.touch())
    launch.assert_called_once()
    assert fixture.stop.exists()


@TestScenario
def bounded_stalls_and_timeout(self):
    fixture = saved_pool(self)
    launch = Mock(return_value=0)
    assert campaign.supervise(fixture.args, None, launch, Mock()) == 1
    assert launch.call_count == 2
    assert json.loads(fixture.state.read_text())["phase"] == "stalled"
    launch = Mock(side_effect=subprocess.TimeoutExpired("child", 10))
    assert campaign.supervise(fixture.args, None, launch) == 1
    launch.assert_called_once()
    assert json.loads(fixture.state.read_text())["phase"] == "timeout"


@TestScenario
def same_parent_waits_while_unrelated_parent_forks(self):
    started = threading.Event()
    release = threading.Event()
    client = Mock()

    def create(run, at, name, seed, unpublished=False):
        if name == "first":
            started.set()
            release.wait(5)
        return name

    with patch.object(game, "fork_named", side_effect=create), ThreadPoolExecutor(
        3
    ) as workers:
        first = workers.submit(game.fork_parent, client, "parent", 1, "first", None)
        try:
            assert started.wait(2)
            sibling = workers.submit(
                game.fork_parent, client, "parent", 1, "second", None
            )
            other = workers.submit(game.fork_parent, client, "other", 1, "third", None)
            assert other.result(2) == "third"
            assert not sibling.done()
        finally:
            release.set()
        assert first.result(2) == "first"
        assert sibling.result(2) == "second"


@TestScenario
def preview_and_single_owner(self):
    fixture = saved_pool(self)
    argv = ["--session", "test", "--paths-file", fixture.file, "--from-path", "p1"]
    with patch("campaign.launch") as launch:
        assert campaign.main(argv + ["--dry-run"]) == 0
        launch.assert_not_called()
    assert not fixture.state.exists()
    lease = Path(fixture.file + ".campaign.lock")
    assert not lease.exists()
    with lease.open("a") as owner:
        campaign.fcntl.flock(owner, campaign.fcntl.LOCK_EX)
        with raises(SystemExit) as caught:
            campaign.main(argv)
        assert "Another campaign" in str(caught.exception)


@TestScenario
def failed_last_batch_is_not_success(self):
    fixture = saved_pool(self)
    fixture.args.batches = 1
    sleep = Mock()
    assert campaign.supervise(fixture.args, None, Mock(return_value=1), sleep) == 1
    sleep.assert_not_called()


@TestScenario
def quest_return_requires_both_items(self):
    fixture = saved_pool(self)
    pool = paths.Paths.load(fixture.file)
    root = pool.get("p1")
    for index, area in enumerate(["Home 6", "Home 5", ""]):
        leaf = step(10 - index, area)
        leaf.inventory = [
            "a - a silver bell",
            "b - a crystal ball named The Orb of Fate",
        ]
        pool.paths.append(paths.Path(str(index), "test", [*root.steps, leaf]))
        assert pool.continuation(root, {}) is pool.paths[-1]
    pool.paths[-1].steps[-1].inventory.pop()
    assert pool.continuation(root, {}).id == "1"


@TestScenario
def pinned_lineage_survives_cleanup(self):
    fixture = saved_pool(self)
    pool = paths.Paths.load(fixture.file)
    root = pool.get("p1")
    other = paths.Path("old", "old", [step(300, "Home 6")])
    a = paths.Path("a", "a", [*root.steps, step(2, "Home 3")])
    b = paths.Path("b", "b", [*root.steps, step(3, "Home 3")])
    pool.paths.extend([other, a, b])
    assert pool.continuation(root, {}) is b
    assert pool.continuation(root, {"b": 1}) is a
    pool.clean(keep=1, root=root, busy={"a": 1})
    assert {p.id for p in pool.paths} == {"p1", "old", "a", "b"}


@TestScenario
def eight_workers_one_real_testflows_coordinator(self):
    output = play("parallel", "rolling")
    assert output.count("OPEN_AGENT") == 1
    assert output.count("BATCH 8") == 2
    assert "16 tries" in output
    # The coordinator and eight workers open one session each for two tries.
    assert output.count("SESSION_OPEN") == 9
    assert "CHECKPOINT_CREATED" not in output


@TestScenario
async def finish_one_worker_while_peer_hunts(self):
    session = parallel_agent.ParallelSession("codex", None, None)
    try:
        session.start = AsyncMock()
        session.contexts, session.errors, session.watches, session.saving = (
            {},
            {},
            {},
            {},
        )

        def arrival(name):
            player = SimpleNamespace(
                branch_key=name,
                steps=[step()],
                last_stop="",
                game=SimpleNamespace(name=name, screen=draw()),
                audit=AsyncMock(),
            )
            return player, contextvars.copy_context(), 10, 5, Future()

        old, hunt, new = map(arrival, ["old", "hunt", "new"])
        session.group = [old, hunt]
        session.active["hunt"] = hunt[0]
        session.hunts["hunt"] = asyncio.Future()
        remaining = {"old": 0, "hunt": 1}
        await session.refill(remaining)
        assert old[-1].done()
        assert not hunt[-1].done()
        session.arrivals.put(new)
        await session.refill(remaining)
        assert set(session.active) == {"new", "hunt"}
        assert remaining == {"new": 10, "hunt": 1}
        new[0].audit.assert_awaited_once()
    finally:
        session.runner.close()


@TestScenario
def quest_advice_before_and_after_recovering_relics(self):
    scene = draw(area="Home 6")
    goal = step(area="Home 6")
    goal.inventory = ["a - a crystal ball"]
    prompt = agent.describe(scene, [goal])
    assert "Prefer magical cold if available" in prompt
    assert "half physical and half spell damage" in prompt
    assert "Keep the Orb of Fate" not in prompt

    goal.inventory = ["b - a crystal ball named The Orb of Fate"]
    prompt = agent.describe(scene, [goal])
    assert "Recover Bell of Opening" in prompt
    assert "Keep the Orb of Fate in open inventory" in prompt
    goal.inventory.append("c - a silver bell")
    prompt = agent.describe(scene, [goal])
    assert "speak to the Norn" in prompt
    assert "Prefer magical cold" not in prompt
    assert "halves physical and spell damage" in agent.describe(draw(), [goal, step()])


@TestScenario
def ring_hand_is_not_an_inventory_letter(self):
    prompt = SimpleNamespace(
        mode=screen.ITEM, top="Which ring-finger, Right or Left? [rl]"
    )
    answers = library.Answers(item="N")
    assert library.answer(answers, prompt, False) == "r"
    prompt.top = "What do you want to put on? [inN or ?*]"
    assert library.answer(answers, prompt, False) == "N"
    assert "N = ring of levitation" in tactics.inventory_hints(
        ["N - a greased brass ring"], {"brass ring": "ring of levitation"}
    )


@TestScenario
def shared_identification_uses_local_letter_and_item_type(self):
    known = {
        "brass": "ring of levitation",
        "yellow": "potion of gain level",
        "JUYED AWK YACC": "scroll of teleportation",
    }
    items = [
        "d - a greased brass ring",
        "e - a brass wand",
        "f - 2 yellow potions",
        "g - a scroll labeled JUYED AWK YACC",
        "h - a bag named brass ring",
    ]
    hints = tactics.inventory_hints(items, known)
    for match in (
        "d = ring of levitation",
        "f = potion of gain level",
        "g = scroll of teleportation",
    ):
        assert match in hints
    assert "e =" not in hints
    assert "h =" not in hints
    assert tactics.inventory_hints(None, known) == ""


@TestScenario
def portal_evidence_follows_steps_and_rewinds(self):
    scene = draw()
    orders = tactics.targeted(scene, [{"command": "glance", "target": [32, 10]}])
    evidence = paths.step_of(
        library.Done("glance", orders[0], [";"], ["^ a trap (magic portal)"], [], scene)
    )
    assert evidence.portal == (32, 10)
    assert "Confirmed portal at (32, 10)" in agent.describe(scene, [evidence, step()])
    assert tactics.quest_lead([step()]) is None
    assert tactics.quest_lead([evidence, step(2, "Home 1")]) is None
    scene.rows[5] = " @"
    with raises(ValueError):
        tactics.targeted(scene, [{"command": "travel", "target": [32, 10]}])


@TestScenario
def call_blocks_automatic_descent(self):
    lead = step()
    lead.messages = ["You receive a faint telepathic message from the Norn:"]
    player = SimpleNamespace(steps=[lead, step()], game=SimpleNamespace(screen=draw()))
    assert not parallel_agent.ParallelSession.safe_to_explore(player)
    assert "crystal ball" in agent.describe(draw(), player.steps)


@TestScenario
def wishes_use_equipped_defenses_and_actual_level(self):
    items = [
        "o - a shield of reflection (being worn)",
        "B - gray dragon scale mail (being worn)",
    ]
    status = draw().status
    status.xl = 11
    assert kit.wish(items, [], status) == "3 blessed potions of gain level"
    status.xl = 14
    assert "speed boots" in kit.wish(items, [], status)
    items.append("M - speed boots (being worn)")
    assert "levitation" in kit.wish(items, [], status)


@TestScenario
def old_driver_area_transition_has_a_recorded_step(self):
    g = Mock(code=game.BUILT_IN, screen=draw())

    def arrive(request):
        g.screen = draw(2, "Home 1")
        return [], dict(error="")

    g.task_once.side_effect = arrive
    observed = library.Done("look", {}, [":"], [], [], draw(2, "Home 1"))
    with patch.object(library, "play", return_value=observed):
        played, answer = game.Game.task(
            g, dict(task="act", commands=[dict(command="move", direction="l")])
        )
    assert played[-1].screen.status.area == "Home 1"
    assert answer["played"] == 1


@TestScenario
def snapshot_survives_rewind_and_restart(self):
    fixture = saved_pool(self)
    pool = paths.Paths.load(fixture.file)
    root = pool.get("p1")
    lock = threading.Lock()
    g = SimpleNamespace(name="child", driven=lambda: True, screen=draw(2, "Home 6"))
    player = agent.Player(g, root.steps.copy())

    def publish(game, steps, milestone):
        autonomous_play.save_branch(
            pool, lock, fixture.file, root, "worker", game, steps, milestone
        )

    player.publish = publish
    player.record([library.Done("move", {}, ["k"], [], [], g.screen)], "approach")
    player.save_progress()
    first = paths.Paths.load(fixture.file)
    assert first.get("p2").status.turn == 2
    player.record(
        [
            library.Done(
                "fight", {}, ["Fk"], ["You kill Lord Surtur!"], [], draw(3, "Home 6")
            )
        ],
        "quest",
    )
    player.trim_steps(1)
    resumed = paths.Paths.load(fixture.file)
    assert resumed.get("p3").status.turn == 3
    assert resumed.continuation(resumed.get("p1"), {}).id == "p3"
    record = json.loads(Path(fixture.file + ".milestones.jsonl").read_text())
    assert record["milestone"] == "Surtur"
    assert record["path"] == "p3"


@TestScenario
async def skip_redundant_terminal_reads(self):
    g = Mock(screen=draw())
    g.name = "game"
    g.driven.return_value = True
    first = step()
    first.inventory = ["a - a food ration"]
    share = Mock(return_value=("", "knowledge unchanged"))
    player = agent.Player(g, [first], share=share)
    player.publish = Mock()
    player.inventory_dirty = False
    player.record([library.Done("move", {}, ["j"], [], [], draw(2))], "walk")
    await player.audit()
    await player.share_knowledge()
    g.inventory.assert_not_called()
    share.assert_not_called()
    player.record(
        [library.Done("move", {}, ["h"], [], [], draw(3, "Home 1"))], "portal"
    )
    await player.share_knowledge()
    assert share.call_args.kwargs == {"discoveries": False, "overview": True}
    player.record(
        [library.Done("pickup", {}, [","], [], [], draw(4, "Home 1"))], "loot"
    )
    await player.share_knowledge()
    assert player.inventory_dirty
    assert share.call_args.kwargs == {"discoveries": True, "overview": False}
    await player.share_knowledge()
    assert share.call_count == 2


@TestScenario
async def slow_synchronization_does_not_hold_ready_worker(self):
    session = parallel_agent.ParallelSession("codex", None, None)
    session.active = {
        "fast": SimpleNamespace(over=lambda: False),
        "slow": SimpleNamespace(over=lambda: False),
    }
    session.saving = {}
    session.contexts = {k: contextvars.copy_context() for k in session.active}
    release = asyncio.Event()
    remaining = {"fast": 1, "slow": 1}
    session.queue_sync("slow", release.wait())
    session.queue_sync("fast", asyncio.sleep(0))
    try:
        await session.syncing["fast"]
        await session.collect_sync(remaining)
        assert set(session.syncing) == {"slow"}
        assert "fast" in session.active
        assert (await session.order("slow", "observe", True))["is_error"]
    finally:
        release.set()
        await session.collect_sync(remaining, drain=True)
        session.runner.close()


@TestScenario
def progress_deadline_tracks_game_activity(self):
    fixture = saved_pool(self)
    live = Path(fixture.file + ".progress.json")
    proc = Mock(pid=12, args=[])

    def wait(timeout):
        live.write_text(json.dumps({"pid": 12, "last_progress": 105, "updated": 110}))
        raise subprocess.TimeoutExpired("child", timeout)

    proc.wait.side_effect = wait
    clock = SimpleNamespace(
        time=Mock(side_effect=[100, 110, 110]),
        monotonic=Mock(side_effect=[0, 0, 10, 10, 10, 15]),
    )
    with patch.object(campaign, "time", clock), raises(subprocess.TimeoutExpired):
        campaign.wait_for_progress(proc, fixture.file, 10)
    assert proc.wait.call_count == 2
    assert proc.wait.call_args.kwargs["timeout"] == 5


@TestScenario
def turn_metrics_exclude_replayed_turns(self):
    fixture = saved_pool(self)
    session = parallel_agent.ParallelSession("codex", None, None)
    self.context.cleanup(session.runner.close)
    session.saving = {}
    session.phase = "playing"
    session.progress_file = Path(fixture.file + ".progress.json")
    player = SimpleNamespace(
        first=1, steps=[step(1), step(6)], rewound=0, game=SimpleNamespace(name="test")
    )
    session.active = {"p1": player}
    session.report_metrics()
    player.steps.pop()
    player.rewound = 1
    session.report_metrics()
    player.steps.append(step(8))
    session.report_metrics()
    data = json.loads(session.progress_file.read_text())
    assert data["turns"] == 7 and data["rewinds"] == 1 and data["productive"] == 1


@TestScenario
async def late_worker_joins_current_model_turn(self):
    tmp = tempfile.TemporaryDirectory()
    fixture = SimpleNamespace(file=tmp.name + "/paths.json")
    session = parallel_agent.ParallelSession("codex", None, None)
    try:
        session.rolling = True
        session.background = False
        session.start = AsyncMock()
        session.group = []
        session.contexts = {}
        session.watches = {}
        session.saving = {}
        session.pending = {}
        session.paused = set()
        player = agent.Player(
            SimpleNamespace(name="new", driven=lambda: True, screen=draw()), [step()]
        )
        player.branch_key = "new"
        player.audit = AsyncMock()
        budgets = {"old": 2}
        session.admissions = budgets, {"old": 2}, 5, fixture.file
        session.arrivals.put((player, contextvars.copy_context(), 3, 5, Future()))
        reply = await session.admit_ready()
        assert "Branch new, step" in reply
        assert budgets == {"old": 2, "new": 3}
        assert await session.admit_ready() == ""
    finally:
        session.runner.close()
        tmp.cleanup()


@TestScenario
def upgrade_rejects_different_turn_inventory_or_map(self):
    original = draw(93, "Home 6")
    held = ["N - a brass ring"]
    upgrade.verify(original, draw(93, "Home 6"), held, held)
    for altered, inventory in [
        (draw(94, "Home 6"), held),
        (draw(93, "Home 5"), held),
        (draw(93, "Home 6"), []),
    ]:
        with raises(library.GameError):
            upgrade.verify(original, altered, held, inventory)
    altered = draw(93, "Home 6")
    altered.rows[10] = "   H"
    with raises(library.GameError):
        upgrade.verify(original, altered, held, held)


@TestScenario
def upgrade_requires_explicit_save_and_restore_prompts(self):
    g = Mock()
    g.run.containers.return_value = [
        SimpleNamespace(name="test", service=game.CODE_CONTAINER)
    ]
    g.run.exec.return_value.exit_code = g.run.put.return_value.exit_code = 0
    g.keys.return_value = SimpleNamespace(mode=screen.YN, top="Really quit?")
    with raises(library.GameError):
        upgrade.restore(g, "Hero")
    g.run.send.assert_not_called()
    g.read.return_value.text = screen.NAME_PROMPT
    g.keys.side_effect = [
        SimpleNamespace(mode=screen.YN, top="Really save? [yn] (n)"),
        SimpleNamespace(text="Shall I pick a character?"),
    ]
    g.update_code.side_effect = lambda: setattr(g, "code", game.CODE_HASH)
    with raises(library.GameError):
        upgrade.restore(g, "Hero")
    assert g.run.exec.call_args.args[0][2] == "--restart=no"


@TestScenario
def upgraded_quest_uses_guest_task(self):
    current = draw(93, "Home 6")
    g = game.Game(None, None, code=game.CODE_HASH)
    g.screen = current
    g.overview_dlvl = 0
    request = dict(task="act", commands=[dict(command="look")] * 4)
    results = [library.Done("look", {}, [":"], [], [], current) for _ in range(4)]
    g.task_once = Mock(return_value=(results, dict(error="", played=4)))
    with patch.object(game.tasks, "run", side_effect=AssertionError("host fallback")):
        played, _ = g.task(request)
    g.task_once.assert_called_once_with(request)
    assert len(played) == 4 and all(d.code == game.CODE_HASH for d in played)


@TestScenario
def postquest_routes_keep_both_relics(self):
    root = paths.Path("start", "start", [step(1, "Home 6")])
    kill = step(2, "Home 6")
    kill.messages = ["You kill Lord Surtur!"]
    home = step(3, "Home 1")
    home.inventory = ["d - a glass orb named The Orb of Fate", "e - a silver bell"]
    back = step(4)
    back.inventory = ["d - the blessed Orb of Fate (0:5)", "e - a silver bell"]
    back.status.dlvl = 16
    deeper = step(5)
    deeper.status.dlvl = 17
    quest = paths.Path("home", "a", root.steps + [kill, home])
    route = paths.Path("back", "b", quest.steps + [back])
    lead = paths.Path("lead", "c", route.steps + [deeper])
    pool = paths.Paths(paths=[root, quest, route, lead])
    assert pool.continuation(root, {}) is lead
    assert pool.continuation(root, {"lead": 1}) is route
    assert "Orb of Fate" not in kit.evidence(["a - a rock named Orb of Fate"])[1]
    assert "Avoid descending" not in agent.describe(draw(5), lead.steps)
    deeper.inventory = back.inventory + ["q - the Amulet of Yendor"]
    up = step(6)
    up.status.dlvl = 16
    returning = paths.Path("return", "d", lead.steps + [up])
    pool.paths.append(returning)
    assert pool.continuation(root, {}) is returning


@TestScenario
def wish_result_needs_matching_inventory(self):
    wish = step()
    wish.wished = ["blessed greased amulet of life saving"]
    wish.messages = ["g - a greased circular amulet."]
    item = "g - a greased circular amulet"
    assert tactics.wish_amulet([wish], [item]) == item
    assert tactics.wish_amulet([wish], ["g - a square amulet"]) is None
    assert tactics.wish_amulet([step()], [item]) is None


@TestScenario
async def castle_orders_follow_the_shared_overview(self):
    known = autonomous_play.knowledge.Knowledge()
    scene = draw()
    scene.status.dlvl = 26
    start = step()
    start.status = scene.status
    start.inventory = [
        "a - the Orb of Fate",
        "b - a silver bell",
        "h - a wand of digging",
        "r - a ring of levitation",
        "c - a shield of reflection (being worn)",
        "d - gray dragon scale mail (being worn)",
    ]
    assert "one-level descent" in agent.describe(scene, [start], known.castle_depth)
    known.levels["The Dungeons of Doom, level 26"] = {"The castle.": ["sibling"]}
    g = SimpleNamespace(name="test", screen=scene, driven=lambda: True)
    player = agent.Player(g, [start], castle_depth=known.castle_depth)
    player.budget = 3
    prompt = player.describe()
    assert "zap item h direction l" in prompt and "one-level descent" not in prompt
    result = await player.task(dict(task="descend", reason="Find stairs", limit=20))
    assert result["is_error"] and "no downstairs" in result["content"][0]["text"]
    start.inventory.append("z - a rock named wand of wishing")
    assert "corner towers" in player.describe()
    start.inventory.append("w - a wand of wishing (0:1)")
    assert "verified trap door" in player.describe()
    assert "wand of wishing" in kit.milestones(start.inventory)
    start.inventory.append("q - the Amulet of Yendor")
    assert (
        "Verify it and ascend" in player.describe()
        and "CASTLE." not in player.describe()
    )
    scene.status.area = "Home 6"
    assert not player.at_castle()


@TestScenario
def castle_landmarks_survive_scoring_and_rewinds(self):
    scene = draw()
    scene.status.dlvl = 26
    move = library.Done("move", {}, ["l"], [], [], scene)
    start = paths.extend([], move, 26)
    scene.rows[7] = " " * 16 + "@"
    east = paths.extend(start, move, 26)
    assert east[-1].score > start[-1].score
    assert paths.progress(east) == east[-1].progress
    assert start[-1].progress.castle == 1
    scene.rows[7] += " @"
    assert tactics.castle_stage(scene, 26) == 0
    assert tactics.castle_stage(scene, 25) == 0
    assert paths.extend(east, move, 26)[-1].progress.castle == 3


@TestScenario
def castle_digging_and_levitation(self):
    items = [
        "A - a pick-axe",
        "h - a wand of digging",
        "x - a wand called wand of digging",
    ]
    assert tactics.digs_down([dict(command="apply", item="A", direction=">")], items)
    assert not tactics.digs_down([dict(command="zap", item="h", direction="l")], items)
    assert not tactics.digs_down([dict(command="zap", item="x", direction=">")], items)
    root = paths.Path("start", "start", [step()])
    root.status.dlvl = 25
    root.steps[-1].inventory = items + [
        "o - a shield of reflection (being worn)",
        "B - gray dragon scale mail (being worn)",
        "d - the Orb of Fate",
        "e - a silver bell",
        "N - a ring of levitation",
    ]
    castle = paths.Path("east", "east", root.steps + [step(2)])
    castle.status.dlvl = 26
    castle.status.conditions = ["Lev"]
    pool = paths.Paths(paths=[root, castle])
    assert pool.continuation(root, {}) is castle
    castle.status.conditions.append("Blind")
    assert pool.continuation(root, {}) is root


@TestScenario
def guest_knowledge_pages_in_one_action(self):
    """Exercise the same request, paging and step reports as the guest driver."""
    g = game.Game(None, None, code=game.CODE_HASH)
    g.screen = draw()
    guest = SimpleNamespace(screen=draw())

    def page(*lines):
        result = draw()
        result.rows = list(lines) + [" --More--", "hidden map"]
        result.mode = screen.MORE
        return result

    frames = iter(
        [
            page("Discoveries", "  potion of speed (pink)"),
            page("  wand of digging (pine)"),
            draw(),
            page("The Dungeons of Doom: levels 1 to 26", "Level 26:"),
            page("  The castle."),
            draw(),
        ]
    )

    def keys(sent):
        guest.screen = next(frames)
        return guest.screen

    guest.keys = keys

    def once(request):
        played = []
        stopped, count = game.tasks.run(guest, request, played.append)
        g.screen = guest.screen
        return played, dict(stopped=stopped, played=count, error="")

    g.task_once = Mock(side_effect=once)
    g.keys = Mock(side_effect=AssertionError("host terminal read"))
    found, overview = g.knowledge_windows(True, True)
    g.task_once.assert_called_once()
    assert found == [
        "Discoveries",
        "  potion of speed (pink)",
        "wand of digging (pine)",
    ]
    assert game.doom_depth(overview) == 26 and "The castle." in overview
    assert g.screen.mode == screen.MAP and g.screen.status.turn == 1
    g.overview_rows = overview
    assert g.knowledge_windows(False, True) == ([], overview)
    g.task_once.assert_called_once()
    g.task_once.side_effect = None
    g.task_once.return_value = ([], dict(error="", played=0))
    with raises(library.GameError):
        g.knowledge_windows(True, False)


@TestScenario
def legacy_knowledge_uses_terminal(self):
    g = game.Game(None, None, code=game.BUILT_IN)
    g.text_window = Mock(side_effect=[["discovery"], ["level"]])
    assert g.knowledge_windows(True, True) == (["discovery"], ["level"])
    assert g.text_window.call_count == 2


@TestScenario
async def combat_does_not_trigger_discovery_paging(self):
    g = Mock(screen=draw())
    g.name = "game"
    share = Mock(return_value=("", "knowledge unchanged"))
    player = agent.Player(g, [step()], share=share)
    player.publish = Mock()
    player.record(
        [library.Done("kick", {}, [], ["You destroy the door!"], [], draw(2))], "open"
    )
    await player.share_knowledge()
    assert player.inventory_dirty and not player.identify_dirty
    share.assert_not_called()
    player.record(
        [library.Done("move", {}, [], ["The soldier zaps a wand!"], [], draw(3))],
        "fight",
    )
    await player.share_knowledge()
    assert share.call_args.kwargs == {"discoveries": True, "overview": False}


@TestScenario
async def synchronization_phase_clocks(self):
    session = parallel_agent.ParallelSession("codex", None, None)
    session.runner.close()
    session.saving = {}
    player = SimpleNamespace(
        audit=AsyncMock(),
        save_progress=Mock(),
        checkpoint_due=lambda: True,
        checkpoint=AsyncMock(),
        game=Mock(),
        share_knowledge=AsyncMock(),
    )
    await session.save_turn("branch", player, True)
    assert set(session.phase_seconds) == {
        "checking kit",
        "saving path",
        "checkpointing",
        "sharing knowledge",
    }
    assert not session.phase_started and session.saving["branch"] == "ready"


@TestScenario
async def strategic_checkpoints_keep_intermediate_entries(self):
    g = Mock(screen=draw())
    g.name = "worker"
    player = agent.Player(g, [step(1)])
    player.publish = Mock()
    player.audit = AsyncMock()
    session = parallel_agent.ParallelSession("codex", None, None)
    session.runner.close()
    session.saving = {}
    for turn in (5, 30, 500, 501, 502):
        player.steps.append(step(turn))
        await session.save_turn("worker", player, False)
    assert player.publish.call_count == 5
    g.checkpoint.assert_called_once()
    assert player.replay_start == 4
    assert player.steps[2].point == "#30"
    player.trim_steps(2)
    assert player.replay_start == 0
    assert not player.checkpoint_due()


@TestScenario
def one_guest_audit_includes_inventory_and_knowledge(self):
    g = game.Game(None, None, code=game.CODE_HASH)
    g.driver_seen = True
    g.screen = draw()
    result = [
        library.Done(command, {}, [], [], [rows], draw())
        for command, rows in [
            ("known", ["wand of digging (pine)", "--More--"]),
            ("overview", ["The Dungeons of Doom: levels 1 to 15", "--More--"]),
            ("inventory", ["a - a wand of digging", "(end)"]),
        ]
    ]
    g.task_once = Mock(return_value=(result, dict(error="")))
    inventory = g.inventory(discoveries=True, overview=True)
    assert inventory == result[-1:] and inventory[0].depth == 15
    assert kit.inventory(inventory[0].windows) == ["a - a wand of digging"]
    found, overview = g.knowledge_windows(True, True)
    assert found == ["wand of digging (pine)"] and game.doom_depth(overview) == 15
    g.task_once.assert_called_once_with(
        dict(task="act", commands=[dict(command=s.command) for s in result])
    )
    g.run = Mock()
    g.rewind_attempt("#1")
    assert g.discovery_rows is None and not g.overview_rows


@TestScenario
def retry_transient_reads_but_never_repeat_a_fork(self):
    operation = Mock(side_effect=[ConnectionError("lost"), "ok"])
    with patch.object(game.time, "sleep") as sleep:
        assert game.retry_read(operation) == "ok"
        sleep.assert_called_once_with(1)
        failure = Mock(side_effect=ConnectionError("lost"))
        with raises(ConnectionError):
            game.retry_read(failure)
        assert failure.call_count == 3
    parent = Mock()
    parent.fork.side_effect = ConnectionError("uncertain fork")
    with raises(ConnectionError):
        game.fork_named(parent, "#30", "run", None)
    parent.fork.assert_called_once()


@TestScenario
def guest_route_stops_at_obstacles_and_damage(self):
    def run(obstacle, damage):
        def frame(x):
            scene = draw(x)
            scene.rows[7] = "." * x + "@" + "." * (19 - x) + obstacle
            scene.status.hp = 99 if damage and x == 5 else 100
            return scene

        g = SimpleNamespace(screen=frame(1))

        def keys(sent):
            assert sent == "l"
            g.screen = frame(g.screen.status.turn + 1)
            return g.screen

        g.keys = keys
        played = []
        reason, count = game.tasks.run(
            g, dict(task="route", path="l" * 24, limit=24), played.append
        )
        assert len(played) == count
        return reason, count

    reason, count = run("}", False)
    assert count == 18 and "obstacle" in reason
    reason, count = run("^", True)
    assert count == 4 and "interrupted" in reason


@TestScenario
def castle_memory_follows_the_first_arrival(self):
    known = autonomous_play.knowledge.Knowledge()
    known.levels["The Dungeons of Doom, level 26"] = {"The castle.": ["first"]}
    arrival, later, other = step(), step(2), step(3)
    for i, s in enumerate((arrival, later, other), 1):
        s.id = i
        s.status.dlvl = 26
    later.castle_square = (12, 7)
    later.args = {"direction": "l"}
    later.messages = ["This door is locked."]
    assert known.remember_castle("p2", [arrival, later], 1)
    notes = known.castle_notes([arrival])
    assert "northwest tower" in notes and "blocked l" in notes and "p2" in notes
    assert "chest at" not in notes and not known.castle_notes([other])
    later.messages = ["You see here a chest."]
    assert known.remember_castle("p3", [arrival, later], 1)
    assert "chest at (12, 7) (p3)" in known.castle_notes([arrival])
    assert not known.remember_castle("p4", [arrival, later], 2)


@TestScenario
def trial_retains_only_durable_surviving_steps(self):
    trial, save = Mock(), Mock()
    pending = []
    steps = [step(), step(5)]
    autonomous_play.stage_trial(pending, trial, steps, "old")
    steps[-1] = step(50)
    steps[-1].entry = 123
    autonomous_play.stage_trial(pending, trial, steps, "")
    result = trial.run.publish.return_value.wait.return_value
    result.durable_through = 122
    with raises(RuntimeError):
        autonomous_play.finish_trial(trial, steps, 1, pending, save)
    save.assert_not_called()
    result.durable_through = 123
    autonomous_play.finish_trial(trial, steps, 1, pending, save)
    save.assert_called_once_with(trial, steps, "")
    trial.run.delete.assert_not_called()


@TestScenario
def trial_discards_rewound_milestone(self):
    trial, save = Mock(), Mock()
    pending = []
    steps = [step(), step(5)]
    autonomous_play.stage_trial(pending, trial, steps, "old")
    steps[-1] = step(2)
    autonomous_play.finish_trial(trial, steps, 1, pending, save)
    trial.run.delete.assert_called_once_with(wait=True)
    trial.run.publish.assert_not_called()
    save.assert_not_called()


@TestScenario
def gehennom_scouts_search_for_vlad_before_diving(self):
    position = step()
    view = draw()
    position.status.dlvl = view.status.dlvl = 39
    position.inventory = ["a - the Bell of Opening", "b - the Orb of Fate"]
    advice = agent.describe(view, [position], 26)
    assert "35–39" in advice and "second upstairs" in advice
    position.inventory.append("c - the Candelabrum of Invocation")
    assert "second upstairs" not in agent.describe(view, [position], 26)


@TestScenario
def previously_published_trial_requires_synced_stopped_tip(self):
    trial, save = Mock(), Mock()
    steps = [step(), step(50)]
    steps[-1].entry = 122
    pending = []
    autonomous_play.stage_trial(pending, trial, steps, "")
    trial.run.publish.side_effect = game.machine.errors.InvalidArgument(
        "run is already published"
    )
    state = trial.run.sync.return_value.state.return_value
    state.state, state.entry_id = "stopped", 121
    with raises(RuntimeError):
        autonomous_play.finish_trial(trial, steps, 1, pending, save)
    save.assert_not_called()
    state.entry_id = 122
    autonomous_play.finish_trial(trial, steps, 1, pending, save)
    save.assert_called_once_with(trial, steps, "")


@TestScenario
def playing_without_a_new_leader_continues(self):
    fixture = saved_pool(self)
    fixture.args.batches = 12

    def play_batch(cmd, timeout, lock):
        with open(f"{fixture.file}.tries.jsonl", "a") as stream:
            stream.write('{"turns": 10, "error": ""}\n')
        return 0

    launch = Mock(side_effect=play_batch)
    sleep = Mock()
    assert campaign.supervise(fixture.args, None, launch, sleep) == 0
    assert launch.call_count == 12
    sleep.assert_not_called()
    assert json.loads(fixture.state.read_text())["plateaus"] == 12
    fixture.args.batches = None
    launch = Mock(return_value=0)
    assert campaign.supervise(fixture.args, None, launch, sleep) == 1
    assert launch.call_count == 2


@TestScenario
def rotate_scouts_across_the_tower_entrance_range(self):
    root = paths.Path("root", "root", [step()])
    pool = paths.Paths(paths=[root])
    for depth in (34, 36, 38):
        leaf = step(depth)
        leaf.status.dlvl = depth
        leaf.inventory = ["a - the Bell of Opening", "b - the Orb of Fate"]
        pool.paths.append(paths.Path(str(depth), str(depth), root.steps + [leaf]))
    assert (
        pool.continuation(root, {}, castle_depth=26, recent={"38": 20, "36": 1}).id
        == "36"
    )
    assert (
        pool.continuation(root, {"36": 1}, castle_depth=26, recent={"38": 20}).id
        == "38"
    )


@TestScenario
def tower_climb_survives_cleanup_and_reverses_on_exit(self):
    start = step()
    start.inventory = ["a - the Bell of Opening", "b - the Orb of Fate"]
    start.status.dlvl = 36
    root = paths.Path("root", "root", [start])
    pool = paths.Paths(paths=[root])
    steps = [start]
    for floor, depth in [(1, 35), (2, 34), (3, 33), (2, 34), (1, 35), (0, 36)]:
        leaf = step(len(steps) + 1)
        leaf.status.dlvl = depth
        leaf.command = "up" if steps[-1].status.dlvl > depth else "down"
        if len(steps) == 1:
            leaf.messages = ["You climb up the stairs.", "The heat and smoke are gone."]
        else:
            leaf.messages = [
                f"You climb {leaf.command} the {'ladder' if floor else 'stairs'}."
            ]
        steps = steps + [leaf]
        assert tactics.vlad_floor(steps) == floor
        pool.paths.append(paths.Path(str(len(steps)), "run", steps))
    pool.clean(keep=1, root=root)
    best = pool.continuation(root, {}, castle_depth=26)
    assert tactics.vlad_floor(best.steps) == 3
    assert "Defeat Vlad" in tactics.late_goal(best.steps, set())
    assert "descending" in tactics.late_goal(best.steps, {"Candelabrum of Invocation"})


@TestScenario
def ritual_and_plane_objectives_follow_branch_evidence(self):
    held = ["a - a candelabrum (7 candles attached)", "b - a papyrus spellbook"]
    carried = kit.evidence(held)[1]
    assert {"Candelabrum of Invocation", "Book of the Dead"} <= carried
    assert not kit.evidence(["a - a rock named candelabrum"])[1]
    leaf = step()
    leaf.status.dlvl = 48
    leaf.command = "read"
    assert "vibrating square" in tactics.late_goal([leaf], carried)
    leaf.messages = ["You feel a strange vibration under your feet."]
    assert "ring the Bell" in tactics.late_goal([leaf], carried)
    leaf.messages = ["The floor shakes violently under you!"]
    assert "Sanctum" in tactics.late_goal([leaf], carried)
    for area in screen.PLANES[:4]:
        assert tactics.PLANE_GOALS[area] in agent.describe(
            draw(1, area), [step(1, area)]
        )


@TestScenario
def game_clues_are_local_and_disappear_on_rewind(self):
    previous, arrival = step(10), step(11)
    previous.status.dlvl = arrival.status.dlvl = 48
    previous.reason = "We think this is the vibrating square."
    arrival.source_run = "sibling"
    arrival.messages = ["You feel a strange vibration beneath you."]
    arrival.landmark_square = (41, 12)
    steps = [previous, arrival]
    assert tactics.ritual_stage(steps) == 1
    summary = " ".join(tactics.evidence_text(steps))
    assert "sibling" in summary and "D48" in summary and "(41, 12)" in summary
    assert not tactics.evidence(steps[:1])
    arrival.messages = ["The floor shakes violently under you!"]
    assert not tactics.evidence(steps)
    arrival.command = "read"
    assert tactics.ritual_stage(steps) == 3


@TestScenario
def prefer_complete_candelabrum_and_keep_the_count_when_lit(self):
    start = paths.Path("base", "base", [step()])
    pool = paths.Paths(paths=[start])
    for n, label in enumerate(
        [
            "7 candles attached",
            "no candles attached",
            "1 candle attached",
            "6 candles attached",
        ]
    ):
        leaf = step(n + 2)
        leaf.status.dlvl = 35 + n
        leaf.inventory = [
            "e - a silver bell",
            "d - the Orb of Fate",
            f"t - a candelabrum ({label})",
        ]
        pool.paths.append(paths.Path(label, "run", start.steps + [leaf]))
    assert pool.continuation(start, {}).id == "7 candles attached"
    assert "6/7" in tactics.late_goal(
        pool.paths[-1].steps, kit.evidence(leaf.inventory)[1]
    )
    assert (
        kit.attached_candles(["t - the Candelabrum of Invocation (7 candles, lit)"])
        == 7
    )
    assert (
        kit.attached_candles(
            ["a - 7 candles", "b - a rock named candelabrum (7 candles attached)"]
        )
        is None
    )


@TestScenario
def wizard_ladders_then_ritual_then_sanctum(self):
    steps = []

    def arrive(depth, command, message):
        s = step(len(steps) + 1)
        s.status.dlvl = depth
        s.command = command
        s.messages = [message]
        steps.append(s)

    held = {"Bell of Opening", "Candelabrum of Invocation"}
    arrive(48, "move", "You feel a strange vibration under your feet.")
    arrive(46, "up", "You climb up the stairs.")
    assert "Backtrack" in tactics.late_goal(steps, held)
    assert "charged digging" in tactics.late_goal(steps, held)
    arrive(40, "move", "You activated a magic portal!")
    for floor in (1, 2, 3):
        if floor > 1:
            verb = "float" if floor == 2 else "climb"
            arrive(41 - floor, "up", f"You {verb} up the ladder.")
            assert (
                tactics.landmark("up", steps[-1].messages, steps[-1].status)
                == "tower ladder"
            )
        assert tactics.wizard_floor(steps) == floor
        steps[-1].landmark_square = {1: (49, 17), 2: (38, 17), 3: (30, 11)}[floor]
        assert tactics.tower_entry(steps, floor)
        route = " ".join(
            tactics.wizard_route(draw(), steps, held | {"Book of the Dead"})
        )
        assert ("portal" if floor == 1 else "down ladder") in route
        assert "up ladder" not in route and "papyrus" not in route
        steps[-1].landmark_square = (1, 1)
        assert not tactics.tower_entry(steps, floor)
    assert "papyrus" in tactics.late_goal(steps, held)
    held.add("Book of the Dead")
    assert "exit" in tactics.late_goal(steps, held)
    for depth in (39, 40):
        arrive(depth, "down", "You climb down the ladder.")
    arrive(46, "move", "You activated a magic portal!")
    assert not tactics.wizard_floor(steps)
    assert "ring the Bell" in tactics.late_goal(steps, held)
    arrive(48, "read", "The floor shakes violently under you!")
    arrive(49, "down", "You climb down the stairs.")
    assert "Sanctum" in tactics.late_goal(steps, set())


@TestScenario
def healthy_tower_arrival_beats_deeper_maze_and_cursed_ring(self):
    start = step()
    start.status.dlvl = 45
    start.inventory = [
        "e - a silver bell",
        "d - the Orb of Fate",
        "t - a candelabrum (7 candles attached)",
    ]
    root = paths.Path("root", "start", [start])
    arrivals = []
    for i, curse in enumerate(("uncursed", "cursed")):
        arrival = step(10 + i)
        arrival.status.dlvl = 40
        arrival.status.conditions = ["Lev"]
        arrival.inventory = start.inventory + [
            f"N - a {curse} greased ring of levitation (on right hand)"
        ]
        arrival.messages = ["You activated a magic portal!"]
        arrival.progress = paths.Progress(ritual=2)
        arrival.landmark_square = (49, 17)
        arrivals.append(paths.Path(curse, curse, [start, arrival]))
    deeper = step(100)
    deeper.status.dlvl = 46
    deeper.messages = ["You feel a strange vibration under your feet."]
    deeper.progress = paths.Progress(ritual=2)
    maze = paths.Path("maze", "maze", [start, deeper])
    pool = paths.Paths(paths=[root, maze, *arrivals])
    assert pool.continuation(root, {}).id == "uncursed"
    # A fresh campaign without pins preserves viable routes under cleanup.
    arrivals[1].steps[-1].keys = ["l"]
    pool.paths = [root, maze, arrivals[1], arrivals[0]]
    pool.clean(keep=1, root=root)
    assert {p.id for p in pool.paths} >= {"uncursed", "cursed"}
    approach = step(12)
    approach.status.dlvl = 40
    approach.status.conditions = ["Lev"]
    approach.tower_square = (26, 16)
    approach.progress = paths.Progress(ritual=2)
    pool.paths.append(paths.Path("west", "west", [*arrivals[0].steps, approach]))
    assert pool.continuation(root, {}).id == "west"
    pool.paths = [root, maze, arrivals[1]]
    assert pool.continuation(root, {}).id == "maze"
    hints = " ".join(tactics.wizard_route(draw(), arrivals[1].steps, set()))
    assert "Cursed levitation" in hints and "(35,13)" in hints
    assert "horizontally while levitating" in hints
    arrivals[1].steps[-1].landmark_square = None
    assert "(35,13)" not in " ".join(
        tactics.wizard_route(draw(), arrivals[1].steps, set())
    )


@TestScenario
def campaign_pin_restores_a_saved_leaf_without_duplicating_history(self):
    fixture = saved_pool(self)
    pool = paths.Paths.load(fixture.file)
    root = pool.get("p1")
    leaf = step(2)
    leaf.source_run = "parent/branch"
    pin = paths.Path(
        pool.new_id(), leaf.source_run, root.steps + [leaf], parent=root.id
    )
    pool.paths.append(pin)
    pool.save(fixture.file)
    pool.paths.remove(pin)
    pool.save(fixture.file)
    manifest = Path(fixture.file + ".pins.json")
    row = dict(id=pin.id, run=pin.run, leaf=leaf.id, parent=root.id)
    manifest.write_text(json.dumps([row]))
    resumed = paths.Paths.load(fixture.file, campaign=True)
    assert resumed.get(pin.id).descends_from(resumed.get(root.id))
    resumed.clean(keep=0, root=resumed.get(root.id))
    resumed.save(fixture.file)
    assert len(paths.Paths.load(fixture.file, campaign=True).paths) == 2
    manifest.write_text(json.dumps([dict(row, run="wrong")]))
    with raises(ValueError):
        paths.Paths.load(fixture.file, campaign=True)


def sanctum_paths():
    invoked = step()
    invoked.command = "read"
    invoked.messages = ["The floor shakes violently under you!"]
    invoked.status.dlvl = 46
    invoked.inventory = [
        "a - the Book of the Dead",
        "b - a silver bell",
        "c - a candelabrum (7 candles attached)",
    ]
    invoked.progress = paths.Progress(ritual=3)
    root = paths.Path("root", "root", [invoked])
    stairs = step(2)
    stairs.command = "down"
    stairs.status.dlvl = 47
    stairs.tower_square = (65, 17)
    stairs.progress = paths.Progress(ritual=3)
    pool = paths.Paths(paths=[root])
    for index, square in enumerate(
        [(48, 16), (37, 8), (35, 10), (32, 10), (26, 10), (24, 10), (23, 10)]
    ):
        leaf = step(100 - index)
        leaf.status.dlvl = 47
        leaf.tower_square = square
        leaf.progress = paths.Progress(ritual=3)
        leaf.score = 100 - index
        pool.paths.append(paths.Path(str(index), str(index), [invoked, stairs, leaf]))
    return root, pool


@TestScenario
def sanctum_selection_keeps_westward_progress(self):
    root, pool = sanctum_paths()
    assert [tactics.sanctum_stage(p.steps) for p in pool.paths] == [
        0,
        3,
        5,
        6,
        7,
        8,
        9,
        10,
    ]
    pool.clean(keep=1, root=root)
    assert len(pool.paths) == 8
    assert pool.continuation(root, {}).id == "6"
    temple = pool.get("6")
    temple.status.hp = 5
    assert pool.continuation(root, {}).id == "5"
    temple.status.hp = 95
    temple.steps[-1].messages = ["You kill the high priest of Moloch!"]
    assert tactics.sanctum_stage(temple.steps) == 11
    assert "drop square" in tactics.late_goal(temple.steps, set())
    temple.steps[1].tower_square = None
    assert not tactics.sanctum_stage(temple.steps)
    temple.steps[1].tower_square = (65, 17)
    root.steps[-1].messages = []
    assert not tactics.sanctum_stage(temple.steps)


@TestScenario
def exploration_rises_on_plateaus_and_preserves_the_amulet(self):
    root, pool = sanctum_paths()
    rng = random.Random(7)
    pool.get("2").status.hp = 5
    pool.get("3").steps[-1].doom = "lost"
    for stalls, expected in [(0, 0.05), (5, 0.5), (40, 0.5)]:
        chance = autonomous_play.exploration_chance(stalls)
        assert chance == expected
        picks = [
            pool.continuation(root, {"4": 1}, rng=rng, chance=chance).id
            for _ in range(500)
        ]
        assert not {"2", "3", "4"}.intersection(picks)
        assert abs(picks.count("6") / 500 - (1 - chance)) < 0.08
        if stalls:
            assert "root" in picks
    pool.get("6").steps[-1].inventory = ["z - the Amulet of Yendor"]
    assert pool.continuation(root, {}, rng=rng, chance=1).id == "6"


@TestScenario
def recently_finished_worker_needs_matching_complete_end(self):
    fixture = saved_pool(self)
    events = Path(fixture.file + ".events.jsonl")
    events.write_text('{"event":"end","pid":12,"at":101}')
    assert not campaign.finished_worker(fixture.file, 12, 100)
    events.write_text(events.read_text() + "\n")
    assert not campaign.finished_worker(fixture.file, 13, 100)
    assert not campaign.finished_worker(fixture.file, 12, 102)
    assert campaign.finished_worker(fixture.file, 12, 100)
    proc = Mock(pid=12, args=[], returncode=-15)
    proc.wait.side_effect = subprocess.TimeoutExpired("child", 10)
    clock = SimpleNamespace(
        time=lambda: 100, monotonic=Mock(side_effect=[0, 0, 10, 10, 10, 100])
    )
    with patch.object(campaign, "time", clock), patch.object(
        campaign, "stop_worker"
    ) as stop:
        assert campaign.wait_for_progress(proc, fixture.file, 3600) == -15
        stop.assert_called_once_with(proc)


@TestScenario
def trial_cleanup_preserves_a_parent_with_descendants(self):
    trial, save = Mock(), Mock()
    trial.run.delete.side_effect = game.machine.errors.Conflict("run has branches")
    autonomous_play.finish_trial(trial, [step()], 1, [], save)
    trial.run.delete.assert_called_once_with(wait=True)
    save.assert_not_called()
    trial.run.delete.side_effect = game.machine.errors.Conflict("unknown conflict")
    with raises(game.machine.errors.Conflict):
        autonomous_play.finish_trial(trial, [step()], 1, [], save)


@TestScenario
def sanctum_divides_nearby_runs_and_saves_short_gains(self):
    root, pool = sanctum_paths()
    assert pool.continuation(root, {"6": 1}).id == "5"
    old = pool.get("2")
    new = step(99)
    new.status.dlvl = 47
    new.tower_square = (34, 10)
    new.entry = 789
    player = agent.Player(
        SimpleNamespace(name="trial", driven=lambda: True), old.steps.copy()
    )
    player.steps.append(new)
    player.publish = Mock()
    player.observe_change(old.status, new)
    player.publish.assert_called_once_with(
        player.game, player.steps, "Sanctum courtyard"
    )
    trial, save = Mock(), Mock()
    pending = []
    autonomous_play.stage_trial(pending, *player.publish.call_args.args)
    trial.run.publish.return_value.wait.return_value.durable_through = new.entry
    autonomous_play.finish_trial(trial, player.steps, len(old.steps), pending, save)
    save.assert_called_once_with(trial, player.steps, "Sanctum courtyard")


@TestScenario
def busy_fork_backoff_only_retries_explicit_conflicts(self):
    run = Mock()
    run.fork.side_effect = [
        game.machine.errors.Conflict("fork in progress"),
        game.machine.errors.Conflict("fork in progress"),
        "ok",
    ]
    with patch.object(game.time, "sleep") as delay:
        assert game.fork_when_free(run, "#1", "child", None, True) == "ok"
        assert [c.args[0] for c in delay.call_args_list] == [2, 3]
        assert run.fork.call_args.kwargs["unpublished"]


@TestScenario
def perimeter_recovery_keeps_a_healthy_fallback(self):
    root, pool = sanctum_paths()
    pool.paths = pool.paths[:-2]
    arrival = pool.get("4")
    courtyard = pool.get("3")
    arrival.status.hp = 33
    assert pool.continuation(root, {}) is courtyard
    arrival.status.hp = 34
    arrival.status.conditions = ["Blind"]
    assert pool.continuation(root, {}) is courtyard
    arrival.status.conditions = []
    arrival.status.hunger = "Hungry"
    assert pool.continuation(root, {}) is courtyard
    arrival.status.hunger = ""
    assert pool.continuation(root, {}) is arrival
    assert "Recover to at least 50 HP" in tactics.late_goal(arrival.steps, set())
    _, other = sanctum_paths()
    second = other.get("4")
    second.id = second.run = "second"
    second.steps[0] = root.steps[0]
    second.status.hp = 44
    pool.paths.append(second)
    assert pool.continuation(root, {}) is second
    assert (
        pool.continuation(root, {"second": 1}, rng=random.Random(7), chance=1)
        is courtyard
    )
    assert pool.continuation(root, {"second": 1, "3": 1}) is arrival
    recovered = step(101)
    recovered.status.dlvl = 47
    recovered.tower_square = arrival.steps[-1].tower_square
    recovered.status.hp = 50
    player = agent.Player(
        SimpleNamespace(name="trial", driven=lambda: True), arrival.steps.copy()
    )
    player.steps.append(recovered)
    player.publish = Mock()
    player.observe_change(arrival.status, recovered)
    player.publish.assert_called_once_with(
        player.game, player.steps, "Sanctum perimeter recovered"
    )
    assert "temple walls" in tactics.late_goal(player.steps, set())


@TestScenario
def strategist_can_retry_an_advanced_injured_save(self):
    root, pool = sanctum_paths()
    pool.paths = pool.paths[:-2]
    arrival = pool.get("4")
    arrival.id = "p4"
    arrival.status.hp = 30
    leader = pool.get("3")
    board = review.Review(5, [dict(parent="p7", rewinds=4)] * 3)
    assert pool.continuation(root, {}, review=board) is leader
    assert (
        "12 rewinds" in board.prompt() and "p4 D47 temple perimeter" in board.prompt()
    )
    plan = dict(
        parent="p4", reason="Blocked at courtyard", tactic="Reach 50 HP under cover"
    )
    assert not board.propose(dict(plan, parent="p999"))
    assert board.propose(plan)
    assert not board.propose(plan)
    assert pool.continuation(root, {}, review=board, decision={}) is leader
    assert board.take(pool.paths, {arrival.run}, False) is None
    decision = {}
    assert (
        pool.continuation(root, {leader.id: 1}, review=board, decision=decision)
        is arrival
    )
    assert decision["experiment"]["tactic"] == plan["tactic"]
    assert board.take(pool.paths, set(), False) is None
    board.finish("HP 52/100")
    assert "HP 52/100" in board.prompt()
    row = dict(
        parent="p4", experiment=dict(decision["experiment"], outcome="HP 52/100")
    )
    assert "HP 52/100" in review.Review(0, [row]).prompt()
    assert board.propose(dict(plan, tactic="Return to the gate at full HP"))
    assert board.take(pool.paths, set(), False) is arrival


@TestScenario
def strategist_expires_stale_or_pre_amulet_requests(self):
    for acquired in (True, False):
        root, pool = sanctum_paths()
        parent = pool.get("4")
        parent.id = "p4"
        board = review.Review(3, [])
        pool.continuation(root, {}, review=board)
        assert board.propose(dict(parent="p4", reason="Blocked", tactic="Try west"))
        if acquired:
            pool.get("6").steps[-1].inventory = ["F - the Amulet of Yendor"]
        else:
            pool.paths = [p for p in pool.paths if p is not parent]
        decision = {}
        chosen = pool.continuation(root, {"1": 1}, decision=decision, review=board)
        assert chosen is not parent and "experiment" not in decision
        assert "expired" in board.prompt()
        if acquired:
            assert kit.returning(chosen.steps)


@TestScenario
async def strategist_tool_available_only_with_campaign_review(self):
    session = parallel_agent.ParallelSession("codex", None, None)
    session.driven = True
    try:
        assert "adapt" not in [t["name"] for t in session.instructions()[1]]
        session.review = review.Review(1, [])
        session.review.options = {"p4": "test"}
        session.active = {"worker": Mock()}
        tools = session.instructions()[1]
        session.validators = {
            t["name"]: parallel_agent.jsonschema.Draft202012Validator(t["inputSchema"])
            for t in tools
        }
        plan = dict(parent="p4", reason="Repeated failure", tactic="Try cover")
        assert (await session.handle_call("adapt", plan))["is_error"]
        plan.update(first="Move north behind cover", stop="HP below 60")
        assert (await session.handle_call("adapt", dict(plan, extra=True)))["is_error"]
        assert not (await session.handle_call("adapt", plan)).get("is_error")
        assert "HP below 60" in session.review.plan["tactic"]
        assert (await session.handle_call("adapt", plan))["is_error"]
    finally:
        session.runner.close()


@TestScenario
def strategist_assigns_one_worker_in_a_later_wave(self):
    output = play("parallel", "rolling", "explicit")
    assert output.count("REVIEW_ACCEPTED") == 1
    assert output.count("REVIEW_ASSIGNED") == 1
    assert output.count("OPEN_AGENT") == 1
    assert "16 tries" in output


@TestScenario
def amulet_return_uses_stairs_and_saves_only_successful_climbs(self):
    before, arrival = step(), step(2)
    before.status.dlvl = 43
    arrival.status.dlvl = 44
    arrival.command = "down"
    arrival.tower_square = (31, 9)
    arrival.messages = ["You descend the stairs."]
    arrival.inventory = ["F - the Amulet of Yendor"]
    scene = draw()
    scene.status.dlvl = 44
    steps = [before, arrival]
    assert "Prior stair landing at (31, 9)" in agent.describe(scene, steps)
    arrival.messages = ["You fall through a trap door!"]
    assert "Prior stair landing" not in agent.describe(scene, steps)
    scene.rows[8] = "      <"
    prompt = agent.describe(scene, steps)
    assert (
        "Upstairs visible at (6, 8)" in prompt and "Collect useful supplies" in prompt
    )
    scene.status.dlvl = 1
    assert "separate up with yes=true" in agent.describe(scene, steps)
    player = agent.Player(
        SimpleNamespace(name="trial", driven=lambda: True), steps.copy()
    )
    player.publish = Mock()
    for depth in (44, 45, 43):
        climb = step(3)
        climb.command = "up"
        climb.status.dlvl = depth
        player.steps = [*steps, climb]
        player.observe_change(arrival.status, climb)
    player.publish.assert_called_once_with(
        player.game, player.steps, "Amulet return D43"
    )


@TestScenario
def amulet_experiment_can_retry_the_leading_runs_previous_level(self):
    root, pool = sanctum_paths()
    root.steps[0].inventory = ["F - the Amulet of Yendor"]
    prior, leader = pool.get("4"), pool.get("5")
    prior.id, leader.id = "p4", "p5"
    prior.run = leader.run = "shared"
    prior.status.dlvl, leader.status.dlvl = 31, 30
    board = review.Review(1, [])
    assert pool.continuation(root, {}, review=board) is leader
    assert board.propose(
        dict(parent="p4", reason="Blocked on arrival", tactic="Delay before climbing")
    )
    decision = {}
    assert pool.continuation(root, {}, review=board, decision=decision) is leader
    assert pool.continuation(root, {"p5": 1}, review=board, decision=decision) is prior
    assert decision["experiment"]["parent"] == "p4"
    assert pool.continuation(root, {"p5": 1}, review=board, decision={}) is leader


@TestScenario
def juiblex_scout_shares_evidence_across_rewind_only_on_same_map(self):
    scene = draw()
    scene.status.dlvl = 30
    scene.rows[7] = " " * 71 + "@"
    start = step()
    start.status = scene.status
    start.inventory = ["F - the Amulet of Yendor"]
    start.id = 17
    game_state = SimpleNamespace(screen=scene, driven=lambda: True, name="scout")
    player = agent.Player(game_state, [start])
    player.swamp_role = "express"
    player.worker = "scout"
    with tempfile.TemporaryDirectory() as tmp:
        pool = tmp + "/game.json"
        lock = threading.Lock()
        player.report_swamp = lambda *args: autonomous_play.record_feature(
            pool, lock, *args
        )
        assert "Juiblex Express" not in player.describe()
        attack = step(2)
        attack.status = scene.status
        attack.messages = ["Juiblex engulfs you!"]
        player.steps.append(attack)
        report = player.describe()
        assert "Juiblex Express" in report and "unconfirmed" in report
        assert "stairs" not in player.swamp_routes["30/17"]
        scene.rows[8] = " " * 72 + "<"
        assert "Upstairs seen at (72, 8)" in player.describe()
        player.steps.pop()
        scene.rows[8] = ""
        sibling = agent.Player(game_state, [start])
        sibling.swamp_routes = autonomous_play.knowledge.load(pool).swamp_routes
        assert "Upstairs seen at (72, 8)" in sibling.describe()
        start.id = 18
        assert "Upstairs seen" not in sibling.describe()
        start.id = 17
        start.inventory = []
        assert "Juiblex swamp" not in sibling.describe()


@TestScenario
def swamp_roles_and_cures(self):
    status = draw().status
    status.dlvl = 30
    roles = [swamp.goal(status, {"swamp": "scout"}, role) for role in swamp.ROLES]
    assert sum("Express" in s for s in roles) == 2
    assert sum("Only with a sickness cure" in s for s in roles) == 1
    assert sum("reachable potions" in s for s in roles) == 1
    assert all("69–79" in s for s in roles)
    assert "rewind" in roles[1]
    assert "plain horn" in swamp.CURES


@TestScenario
def asmodeus_return_tracks_the_three_secret_doors(self):
    scene = draw()
    scene.status.dlvl = 29
    scene.status.hunger = "Hungry"
    scene.rows[7] = ""
    scene.rows[9] = " " * 17 + "-+------------...|--"
    scene.rows[10] = " " * 20 + "|@5V......|-+----"
    scene.rows[11] = " " * 20 + "|LH&3. ...|...!.."
    scene.rows[12] = " " * 20 + "|!.....*..|......"
    scene.rows[13] = " " * 20 + "|..B...>..|......"
    scene.rows[14] = " " * 20 + "|.........|-+----"
    scene.rows[15] = " " * 20 + "-----------...|--"
    leaf = step()
    leaf.status = scene.status
    leaf.inventory = ["F - the Amulet of Yendor"]
    prompt = agent.describe(scene, [leaf])
    assert "(20,12)" in prompt and "advance stops" in prompt
    assert "horizontal shortcut" not in prompt
    leaf.asmodeus = tactics.asmodeus_stage(scene)
    assert leaf.asmodeus == 1
    for x, y, stage, goal in [
        (19, 12, 2, "(17,16)"),
        (17, 16, 3, "(28,8)"),
        (16, 15, 3, "(28,8)"),
        (29, 8, 4, "(32,10)"),
        (32, 10, 5, "(66,12)"),
        (35, 12, 5, "(66,12)"),
        (67, 12, 6, "far west"),
        (65, 8, 7, "far west"),
        (50, 16, 8, "far west"),
        (34, 4, 9, "far west"),
        (13, 12, 10, "far west"),
    ]:
        scene.rows[:] = [""] * 24
        scene.rows[y] = " " * x + "@"
        assert not tactics.asmodeus_stage(scene)
        assert tactics.asmodeus_stage(scene, leaf) == stage
        assert goal in tactics.return_goal(scene, [leaf])
    scene.status = draw().status
    scene.status.dlvl = 28
    assert not tactics.asmodeus_stage(scene, leaf)


@TestScenario
def amulet_return_prefers_safe_lair_progress_until_the_next_floor(self):
    root, pool = sanctum_paths()
    root.steps[0].inventory = ["F - the Amulet of Yendor"]
    chamber, hall = pool.get("4"), pool.get("5")
    chamber.status.dlvl = hall.status.dlvl = 29
    chamber.steps[-1].asmodeus = 1
    hall.steps[-1].asmodeus = 5
    hall.status.hunger = "Hungry"
    assert pool.continuation(root, {}) is hall
    hall.status.hunger = "Weak"
    assert pool.continuation(root, {}) is chamber
    hall.status.hunger = ""
    chamber.status.dlvl = 28
    chamber.steps[-1].asmodeus = 0
    assert pool.continuation(root, {}) is chamber


@TestScenario
def lair_keeps_one_armed_return_alongside_welded_leaders(self):
    root, pool = sanctum_paths()
    leader, sword = pool.get("4"), pool.get("5")
    amulet = "F - the Amulet of Yendor"
    pick = "A - a cursed thoroughly rusty pick-axe"
    blade = "a - the blessed +1 Excalibur"
    wielded = " (weapon in hand)"
    leader.status.dlvl = 29
    leader.steps[-1].asmodeus = 3
    leader.steps[-1].inventory = [amulet, pick + wielded, blade]
    sword.status.dlvl = 31
    sword.steps[-1].inventory = [amulet, blade + wielded, pick]
    assert not kit.welded_digger(sword.steps[-1].inventory)
    assert not kit.welded_digger(["A - an uncursed pick-axe" + wielded])
    assert pool.continuation(root, {}, decision={}) is leader
    busy = {leader.id: 2}
    decision = {}
    assert pool.continuation(root, busy, decision=decision) is sword
    assert decision["exploratory"]
    assert pool.continuation(root, {**busy, sword.id: 1}, decision={}) is leader
    sword.status.hunger = "Weak"
    assert pool.continuation(root, busy, decision={}) is leader
    sword.status.hunger = ""
    sword.status.dlvl = 32
    assert pool.continuation(root, busy, decision={}) is leader


@TestScenario
def stalled_lair_diversifies_armed_approaches_and_prioritizes_food(self):
    root, pool = sanctum_paths()
    leader, near, stocked, other = [pool.get(str(i)) for i in range(4)]
    amulet = "F - the Amulet of Yendor"
    leader.steps[-1].inventory = [amulet, "A - a cursed pick-axe (weapon in hand)"]
    leader.status.dlvl = 29
    leader.steps[-1].asmodeus = 3
    for path, depth in [(near, 31), (stocked, 34), (other, 32)]:
        path.steps[-1].inventory = [amulet, "a - Excalibur (weapon in hand)"]
        path.status.dlvl = depth
    stocked.steps[-1].inventory.append("f - a food ration")
    busy = {leader.id: 2}
    assert pool.continuation(root, busy, decision={"plateaus": 3}) is near
    busy[near.id] = 1
    assert pool.continuation(root, busy, decision={"plateaus": 0}) is leader
    assert pool.continuation(root, busy, decision={"plateaus": 1}) is other
    decision = {"plateaus": 3}
    assert pool.continuation(root, busy, decision=decision) is stocked
    assert decision["stocked"]
    stocked.status.dlvl = 29
    assert pool.continuation(root, {}) is stocked
    leader.status.dlvl = 28
    leader.steps[-1].asmodeus = 0
    assert pool.continuation(root, {}) is leader


@TestScenario
async def coordinator_adjusts_armed_siblings_after_live_feedback(self):
    root, pool = sanctum_paths()
    leader, sword, other = [pool.get(str(i)) for i in range(3)]
    amulet = "F - the Amulet of Yendor"
    leader.steps[-1].inventory = [amulet, "A - a cursed pick-axe (weapon in hand)"]
    leader.status.dlvl = 29
    leader.steps[-1].asmodeus = 3
    for path, depth in [(sword, 30), (other, 31)]:
        path.steps[-1].inventory = [amulet, "a - Excalibur (weapon in hand)"]
        path.status.dlvl = depth
    board = review.Review(1, [])
    busy = {leader.id: 2}

    def pick():
        return pool.continuation(root, busy, decision={"plateaus": 1}, review=board)

    for n in range(4):
        assert pick() is sword
        busy[sword.id] = n + 1
    # Two fortress siblings and four assault starts are already active.
    # Use the independent approach instead of a third fortress duplicate.
    assert pick() is other
    assert "D30 Excalibur wielded" in board.prompt()
    session = parallel_agent.ParallelSession("codex", None, None)
    session.driven = True
    try:
        session.review = board
        session.active = {"worker": Mock()}
        session.journal = Mock()
        session.validators = {
            t["name"]: parallel_agent.jsonschema.Draft202012Validator(t["inputSchema"])
            for t in session.instructions()[1]
        }
        change = dict(workers=1, reason="Repeated infection on the east route")
        assert (await session.handle_call("focus", dict(change, workers=6)))["is_error"]
        assert not (await session.handle_call("focus", change)).get("is_error")
        session.journal.write.assert_called_once_with("focus", **change)
        busy[sword.id] = 1
        assert pick() is other
        assert "Repeated infection" in board.prompt()
        assert board.adjust(5, "Safe northern lane found")
        assert pick() is sword
        sword.status.hunger = "Weak"
        assert pick() is other
        assert not board.adjust(4, "No eligible approach")
        leader.steps[-1].asmodeus = 0
        leader.status.dlvl = 28
        assert pick() is leader
    finally:
        session.runner.close()


@TestScenario
def equipment_recovery_traces_gloves_and_splits_returns(self):
    root, pool = sanctum_paths()
    leader, swamp_start, earlier, spare = pool.paths[1:5]
    base = ["F - the Amulet of Yendor", "N - a ring of levitation"]
    blade = "a - Excalibur (weapon in hand)"
    gloves = "i - a pair of riding gloves (being worn)"
    cursed = "i - a cursed pair of riding gloves (being worn)"
    leader.status.dlvl = 29
    leader.steps[-1].asmodeus = 3
    leader.steps[-1].inventory = base + [
        cursed,
        "A - a cursed pick-axe (weapon in hand)",
    ]
    swamp_start.status.dlvl = 30
    swamp_start.steps[-2].inventory = base + [gloves, blade]
    swamp_start.steps[-1].inventory = base + [cursed, blade]
    for path, depth in [(earlier, 38), (spare, 42)]:
        path.status.dlvl = depth
        path.steps[-1].inventory = base + [gloves, blade]
    board = review.Review(0, [])
    busy = {}

    def pick():
        decision = {}
        path = pool.continuation(root, busy, decision=decision, review=board)
        busy[path.id] = busy.get(path.id, 0) + 1
        return path, decision

    for _ in range(2):
        assert pick()[0] is leader
    for _ in range(4):
        path, d = pick()
        assert path is earlier
        assert d["glove_trace"] == dict(
            source=swamp_start.id, last_without_label=2, first_confirmed=99
        )
    for _ in range(2):
        assert pick()[0] is swamp_start
    board = review.Review(0, [dict(parent=earlier.id, blocked_gloves=True)])
    busy = {leader.id: 2}
    assert pick()[0] is spare
    swamp_start.steps[-1].inventory = base + [blade]
    assert pick()[0] is swamp_start
    assert not kit.glove_history(swamp_start.steps)


@TestScenario
def equipment_recovery_verifies_ring_before_crossing(self):
    scene = draw()
    scene.status.dlvl = 38
    start = step()
    start.status = scene.status
    items = ["F - the Amulet of Yendor", "a - Excalibur (weapon in hand)"]
    ring = "N - a ring of levitation"
    start.inventory = items + [ring, "i - an uncursed pair of gloves (being worn)"]
    player = agent.Player(
        SimpleNamespace(screen=scene, driven=lambda: True, name="test"), [start]
    )
    player.glove_trace = {"source": "p1"}
    player.publish = Mock()
    assert "takeoff i" in player.describe()
    free = step(2)
    free.inventory = items + [ring]
    player.steps.append(free)
    player.observe_change(start.status, free)
    assert "puton N" in player.describe()
    assert player.publish.call_args.args[-1] == "Gloves off for levitation"
    worn = step(3)
    worn.inventory = items + [ring + " (on left hand)"]
    assert "Lev confirmed" not in kit.ring_plan(worn.inventory, scene.status)
    worn.status.conditions = ["Lev"]
    player.steps.append(worn)
    player.observe_change(free.status, worn)
    assert player.publish.call_args.args[-1] == "Levitation ring active"
    assert "Lev confirmed" in kit.ring_plan(worn.inventory, worn.status)
    assert not kit.ring_access(["r - a cursed ring of levitation"])[0]


@TestScenario
def recover_verified_levitation_from_prior_fork(self):
    root = paths.Path("p1", "start", [step()])
    old = step(7)
    old.id, old.source_run, old.entry = 2, "game/p2", 701
    old.status.dlvl = 44
    old.status.conditions = ["Lev"]
    old.inventory = [
        "F - the Amulet of Yendor",
        "a - Excalibur (weapon in hand)",
        "N - a ring of levitation (on left hand)",
    ]
    now = step(8)
    now.id, now.source_run, now.entry = 3, "game/p4", 801
    now.inventory = old.inventory[:2] + [
        "N - a ring of levitation",
        "i - a cursed pair of gloves (being worn)",
    ]
    path = paths.Path("p5", "game/p4", root.steps + [old, now])
    pool = paths.Paths(paths=[root, path], next_id=5)
    record = dict(id="p4", parent="p3", fork_entry=701)
    assert pool.restore_levitation(root, [dict(record, fork_entry=700)]) is None
    old.status.conditions = []
    assert pool.restore_levitation(root, [record]) is None
    old.status.conditions = ["Lev"]
    recovered = pool.restore_levitation(root, [record])
    assert recovered.id == "p3" and recovered.run == "game/p2"
    assert recovered.steps[-1] is old
    assert recovered.id in pool.pinned
    assert pool.restore_levitation(root, [record]) is None


@TestScenario
def test_ring_on_discarded_tail_and_restore_even_on_error(self):
    scene = draw()
    scene.status.conditions = ["Lev"]
    at = step()
    at.status = scene.status
    at.entry = 37
    g = Mock(name="ring test")
    g.name = "trial"
    g.read.return_value = scene
    player = agent.Player(g, [at])
    for msg, expected in [
        ("You were wearing a ring of levitation (on left hand).", "removable"),
        ("You can't.  It is cursed.", "blocked"),
        ("You cannot take off your gloves to remove the ring.", "blocked"),
        ("You cannot free a weapon hand to remove the ring.", "blocked"),
        ("Never mind.", "unknown"),
    ]:
        g.task.return_value = ([SimpleNamespace(messages=[msg])], {"error": ""})
        assert player.probe_ring(at, "N") == expected
        g.rewind_attempt.assert_called_with("#37")
    g.task.side_effect = RuntimeError("interrupted")
    with raises(RuntimeError):
        player.probe_ring(at, "N")
    assert g.rewind_attempt.call_count == 6 and g.read.call_count == 6


@TestScenario
def ring_evidence_is_branch_local_and_uses_the_correct_item(self):
    items = ["F - the Amulet of Yendor", "N - a ring of levitation (on left hand)"]
    at = step()
    at.inventory = items
    at.status.conditions = ["Lev"]
    at.ring_test = "removable"
    scene = draw()
    scene.status.conditions = ["Lev"]
    move = library.Done("move", {}, [], [], [], scene)
    assert paths.extend([at], move)[-1].ring_test == "removable"
    move.messages = ["You feel a malignant aura surround you."]
    changed = paths.extend([at], move)
    assert not changed[-1].ring_test and at.ring_test == "removable"
    failed = step()
    failed.status.conditions = ["Lev"]
    failed.command = "remove"
    failed.messages = ["You can't.  It is cursed."]
    failed.args = {"item": "u"}
    assert not kit.blocked_ring(changed + [failed], items)
    failed.args = {"item": "N"}
    assert kit.blocked_ring(changed + [failed], items)


@TestScenario
async def confirmed_curse_rewinds_only_the_damaging_command(self):
    scene = draw()
    scene.status.conditions = ["Lev"]
    at = step()
    at.status = scene.status
    at.inventory = [
        "N - a ring of levitation (on right hand)",
        "F - the Amulet of Yendor",
    ]
    at.ring_test = "removable"
    player = agent.Player(
        SimpleNamespace(
            name="trial", unpublished=True, screen=scene, driven=lambda: True
        ),
        [at],
    )
    player.publish = Mock()
    safe = step(2)
    safe.ring_test = "removable"
    danger = step(3)
    danger.messages = ["You feel a malignant aura surround you."]
    player.steps = [at, safe, danger]
    player.observe_change(safe.status, danger)
    assert player.publish.call_args.args[1] == [at, safe]
    player.result = Mock()
    player.go_back = AsyncMock()

    async def inspect():
        tested = step(3)
        tested.inventory = at.inventory
        tested.ring_test = "blocked"
        player.steps.append(tested)

    player.audit = inspect
    await player.result_or_undo(1, 0, "")
    player.go_back.assert_awaited_once()
    assert player.go_back.call_args.args[0] == 1


@TestScenario
def key_actions_stop_at_the_first_curse_warning(self):
    player = object.__new__(agent.Player)
    player.steps = [step()]
    done = library.Done("move", {}, [], [], [], draw(2))
    done.messages = ["You feel a malignant aura surround you."]
    player.play_command = AsyncMock(return_value=done)
    commands = [{"command": "move"}, {"command": "wait"}]
    reason = asyncio.run(player.act_by_keys(commands, "Check the route"))
    assert "equipment warning" in reason
    player.play_command.assert_awaited_once_with(commands[0], "Check the route")


@TestScenario
def convergence_groups_squares_and_fortress_stages(self):
    def branch(key, shift, stage=0):
        scene = draw()
        scene.rows[7] = " " * shift + "@"
        leaf = step()
        leaf.asmodeus = stage
        return key, SimpleNamespace(game=SimpleNamespace(screen=scene), steps=[leaf])

    players = [
        branch("a", 3),
        branch("b", 3),
        branch("c", 4),
        branch("d", 7, 3),
        branch("e", 8, 3),
    ]
    assert list(parallel_agent.converging(players).values()) == [["a", "b"], ["d", "e"]]
    players[1][1].game.screen.status.dlvl += 1
    players[3][1].game.screen.status.conditions = ["Hallu"]
    assert not parallel_agent.converging(players)


@TestScenario
def crowded_fortress_keeps_verified_alternatives(self):
    root, pool = sanctum_paths()
    leader, sibling, near, first, second, third, stuck = pool.paths[1:]
    amulet = "F - the Amulet of Yendor"
    for p in (leader, sibling):
        p.status.dlvl = 29
        p.steps[-1].asmodeus = 3
        p.steps[-1].inventory = [amulet, "A - a cursed pick-axe (weapon in hand)"]
    armed = [amulet, "a - Excalibur (weapon in hand)"]
    near.status.dlvl = 30
    near.steps[-1].inventory = armed + ["N - a ring of levitation"]
    for p in (first, second, third, stuck):
        p.status.dlvl = 44
        p.status.conditions = ["Lev"]
        p.steps[-1].inventory = armed + ["N - a ring of levitation (on left hand)"]
        p.steps[-1].ring_test = "removable"
    stuck.steps[-1].ring_test = "blocked"
    board = review.Review(0, [dict(parent=near.id, blocked_ring=True)])
    busy = {leader.id: 1, sibling.id: 1}

    def pick():
        return pool.continuation(root, busy, decision={}, review=board)

    assert pool.continuation(root, {}) in (leader, sibling)
    for _ in range(2):
        choice = pick()
        assert choice in (first, second, third) and choice.id not in busy
        busy[choice.id] = 1
    assert pick() is near
    board.record_blockage(near.id)
    last = pick()
    assert last.id not in busy and last in (first, second, third)
    busy[last.id] = 1
    assert pick() is near
    busy[near.id] = 1
    assert pick() is not near
    del busy[near.id]
    for p in (first, second, third):
        p.status.hunger = "Weak"
    assert pick() is near


@TestScenario
def armed_fortress_starts_split_across_runs_and_stages(self):
    root, pool = sanctum_paths()
    leader, twin, west, swamp, ring = pool.paths[1:6]
    for p, depth, stage in [
        (leader, 29, 4),
        (twin, 29, 4),
        (west, 29, 3),
        (swamp, 30, 0),
        (ring, 44, 0),
    ]:
        p.status.dlvl = depth
        p.steps[-1].asmodeus = stage
        p.steps[-1].inventory = [
            "F - the Amulet of Yendor",
            "a - Excalibur (weapon in hand)",
        ]
    twin.run = leader.run
    ring.steps[-1].inventory.append("N - a ring of levitation (on left hand)")
    ring.status.conditions = ["Lev"]
    ring.steps[-1].ring_test = "removable"
    busy = {leader.id: 1, twin.id: 1}
    assert pool.continuation(root, busy, decision={}) is ring
    busy[ring.id] = 2
    assert pool.continuation(root, busy, decision={}) is west
    assert pool.continuation(root, {ring.id: 2}, decision={"redirect": (29, 4)}) is west


@TestScenario
def excess_routes_compare_asynchronous_workers_and_keep_new_progress(self):
    active, settled = {}, {}
    for name, hp in [("a", 90), ("b", 80), ("c", 70), ("d", 40)]:
        start, end = step(), step(2)
        start.asmodeus = end.asmodeus = 4
        end.inventory = ["F - the Amulet of Yendor"]
        end.status.hp = hp
        active[name] = SimpleNamespace(first=1, steps=[start, end], can_replace=True)

    def finish(name):
        return list(parallel_agent.excess_routes(active, {name: active[name]}, settled))

    assert not finish("a") and not finish("b") and not finish("c")
    assert finish("d") == [("d", (15, 4))]
    del active["d"]
    assert finish("c") == [("c", (15, 4))]
    active["c"].can_replace = False
    assert not finish("c")
    active["c"].can_replace = True
    active["c"].steps[-1].asmodeus = 5
    assert not finish("c")


@TestScenario
def stagger_cold_restores_without_serializing_play(self):
    entered = threading.Barrier(3)
    release = threading.Event()
    third = threading.Event()

    def restore(run, at, name, seed, unpublished=False):
        if name == "third":
            third.set()
        else:
            entered.wait(5)
            release.wait(5)
        return name

    with patch.object(game, "fork_named", side_effect=restore), ThreadPoolExecutor(
        3
    ) as workers:

        def submit(name):
            return workers.submit(game.fork_parent, Mock(), name, 1, name, None)

        one, two = submit("first"), submit("second")
        try:
            entered.wait(5)
            last = submit("third")
            assert not third.wait(0.1)
        finally:
            release.set()
        assert [job.result(2) for job in (one, two, last)] == [
            "first",
            "second",
            "third",
        ]


@TestScenario
def levitating_hero_chops_the_actual_hall_door(self):
    scene = draw()
    scene.status.dlvl = 29
    scene.status.conditions = ["Lev"]
    scene.rows[7] = ""
    scene.rows[10] = " " * 32 + "+"
    leaf = step()
    leaf.status = scene.status
    leaf.asmodeus = 4
    leaf.inventory = ["F - the Amulet of Yendor", "P - a thoroughly rusty pick-axe"]
    for x, direction in [(31, "n"), (32, "j"), (33, "b")]:
        scene.rows[9] = " " * x + "@"
        assert tactics.door_chop(scene, [leaf]) == dict(
            command="apply", item="P", direction=direction
        )
        assert f"pick-axe P direction {direction}" in tactics.return_goal(scene, [leaf])
    scene.rows[10] = " " * 32 + "q"
    assert not tactics.door_chop(scene, [leaf])
    scene.rows[10] = " " * 32 + "+"
    leaf.inventory[1] = "P - a cursed pick-axe"
    assert not tactics.door_chop(scene, [leaf])


@TestScenario
def book_decoy_needs_invocation_and_verified_inventory(self):
    ritual, hero = step(), step(2)
    ritual.command = "read"
    ritual.status.dlvl = 46
    ritual.messages = ["The floor shakes violently under you!"]
    hero.status.dlvl = 29
    hero.asmodeus = 7
    hero.inventory = ["F - the Amulet of Yendor", "q - the Book of the Dead"]
    assert not tactics.book_diversion([hero])
    assert tactics.book_diversion([ritual, hero]) == "q"
    hero.inventory[1] = "q - the blessed Book of the Dead"
    assert not tactics.book_diversion([ritual, hero])
    hero.inventory = ["q - the Book of the Dead"]
    assert not tactics.book_diversion([ritual, hero])
    hero.inventory = ["F - the Amulet of Yendor"]
    assert "Ritual items not seen" not in kit.report([hero])


@TestScenario
def escape_tools_use_local_letters_charges_and_floor(self):
    hero = step()
    hero.status.dlvl = 29
    hero.asmodeus = 6
    hero.inventory = [
        "f - the Amulet of Yendor",
        "z - a copper ring (on right hand)",
        "X - a crystal wand",
        "l - a wand of teleportation (0:0)",
        "m - 2 cursed yellow potions",
        "n - an uncursed yellow potion",
        "w - a ring of conflict",
        "r - a scroll of scare monster",
    ]
    names = {
        "yellow": "potion of gain level",
        "crystal": "wand of teleportation",
        "copper ring": "ring of teleportation",
    }
    plan = tactics.escape_plan([hero], names)
    assert "No self-teleport" in plan and "use teleport to escape" not in plan
    assert "Zap X" in plan and "Zap l" not in plan
    assert "gain level m" in plan and "gain level n" not in plan
    assert "conflict w" in plan and "scare monster r" in plan
    hero.asmodeus = 0
    assert "use teleport to escape" not in tactics.escape_plan([hero], names)
    hero.status.pw = 34
    assert "use teleport to escape" in tactics.escape_plan([hero], names)
    hero.inventory = []
    assert not tactics.escape_plan([hero], names)
    hero.inventory = ["z - a food ration"]
    hero.status.dlvl = 39
    assert "Before waking" in tactics.escape_plan([hero], names)


@TestScenario
def controlled_teleport_uses_position_prompt(self):
    scene = draw()
    scene.rows[0] = "Where do you want to be teleported?"
    assert screen.mode(scene.rows, None) == screen.POSITION
    order = tactics.targeted(scene, [{"command": "teleport", "target": [7, 7]}])[0]
    assert order["position"] == library.position_of(7, 7, (3, 7))


@TestScenario
async def scheduler_runs_one_book_trial_and_rewinds_a_blocked_exit(self):
    for blocked in (False, True):
        board = draw()
        board.status.dlvl = 29
        board.rows[7] = "   .@"
        ritual, hero = step(), step(2)
        ritual.command = "read"
        ritual.status.dlvl = 46
        ritual.messages = ["The floor shakes violently under you!"]
        hero.status = board.status
        hero.messages = ["The master lich touches you!"]
        hero.asmodeus = 7
        hero.inventory = ["F - the Amulet of Yendor", "q - the Book of the Dead"]
        session = parallel_agent.ParallelSession("codex", None, None, 2)
        session.workers = 2
        session.background = True
        session.pending = {}
        session.paused = set()
        session.journal = Mock()
        session.watches = {"trial": Mock(update=Mock(return_value=None))}
        session.contexts = {"trial": contextvars.copy_context()}
        player = SimpleNamespace(
            steps=[ritual, hero],
            game=SimpleNamespace(screen=board, code="current", unpublished=True),
            driven=True,
            over=lambda: False,
            budget=5,
            rewinds=0,
            last_stop="",
            background_actions=0,
            describe=lambda: "latest",
            rewind=AsyncMock(),
            save_progress=Mock(),
        )

        async def drop(order):
            assert order["commands"] == [dict(command="drop", item="q")]
            at = step(3)
            at.command = "drop"
            at.messages = ["You drop the Book of the Dead."]
            at.status = board.status
            player.steps.append(at)

        async def route(order):
            assert order["return_route"] and order["path"] == "h"
            if not blocked:
                board.rows[7] = "   @."

        async def audit():
            player.steps[-1].inventory = ["F - the Amulet of Yendor"]

        player.act, player.task, player.audit = drop, route, audit
        session.active = {"trial": player, "other": player}
        with patch.object(session, "safe_to_explore", return_value=False):
            session.launch(["trial", "other"])
        assert list(session.pending) == ["trial"]
        await session.pending["trial"]
        assert session.journal.write.call_args.kwargs["kept"] == (not blocked)
        if blocked:
            player.rewind.assert_awaited_once()
            assert player.rewind.call_args.args[0]["step"] == 1
            player.save_progress.assert_not_called()
        else:
            player.rewind.assert_not_awaited()
            player.save_progress.assert_called_once()


@TestScenario
def air_recovery_allocates_from_results_and_controller_focus(self):
    arrival = step(1, "Air")
    arrival.id = 12
    arrival.inventory = ["F - the Amulet of Yendor"]

    def path(i, x, hp, conditions):
        leaf = step(2, "Air")
        leaf.plane_square = (x, 10)
        leaf.status.conditions = conditions
        leaf.status.hp = hp
        return paths.Path(f"p{i}", f"run{i}", [arrival, leaf])

    root = paths.Path("p0", "start", [arrival])
    well = path(1, 43, 80, ["Lev"])
    blind = path(2, 55, 58, ["Blind", "Lev"])
    ill = path(3, 67, 70, ["TermIll", "Lev"])
    pool = paths.Paths(paths=[root, well, blind, ill])
    board = review.Review(3, [], {"Air/0/12": {"portal 72 18": "scout"}})
    assert pool.continuation(root, {}, review=board) is well
    assert "Blind" in board.prompt() and "(55, 10)" in board.prompt()
    assert pool.continuation(root, {"p1": 1}, review=board, decision={}) is blind
    assert board.allocation() == 2
    for _ in range(3):
        board.record_crossing("p2", blind.steps)
    assert board.allocation() == 1
    for _ in range(3):
        board.record_crossing("p2", path(4, 60, 51, ["Blind", "Lev"]).steps)
    assert board.allocation() == 4
    assert board.adjust(0, "Leave recovery to explicit experiments")
    assert pool.continuation(root, {"p1": 1}, review=board, decision={}) is well
    assert board.adjust(7, "Try more recoveries")
    assert "p3" not in board.air
    # A farther east leader on another map must not suppress this rescue.
    unknown = path(5, 50, 100, ["Lev"])
    new_map = step(1, "Air")
    new_map.id = 42
    new_map.inventory = arrival.inventory
    unknown.steps[0] = new_map
    pool.paths.append(unknown)
    common = step()
    for candidate in pool.paths:
        candidate.steps.insert(0, common)
    root = paths.Path("base", "base", [common])
    assert pool.continuation(root, {}, review=board) is unknown
    assert unknown.id not in board.air
    assert pool.continuation(root, {"p5": 1}, review=board, decision={}) is blind


@TestScenario
async def strategy_revisions_follow_the_objective_and_saved_region(self):
    session = parallel_agent.ParallelSession("codex", None, None)
    session.driven = True
    with tempfile.TemporaryDirectory() as directory:
        filename = directory + "/paths.json"
        try:
            board = session.review = review.Review(0, [])
            board.save_strategy = lambda key, value: autonomous_play.save_strategy(
                filename, threading.Lock(), key, value
            )
            first = step(1, "Air")
            first.id = 19
            first.inventory = ["F - the Amulet of Yendor"]
            view = draw(1, "Air")
            player = agent.Player(
                SimpleNamespace(name="trial", screen=view, driven=lambda: True), [first]
            )
            player.strategies = board.strategies
            session.active = {"worker": player}
            session.pending = {}
            session.validators = {
                t["name"]: parallel_agent.jsonschema.Draft202012Validator(
                    t["inputSchema"]
                )
                for t in session.instructions()[1]
            }
            args = dict(
                branch="worker",
                scope="region",
                action="set",
                evidence="Two collisions",
                tactic="Move south until HP drops",
            )
            assert not (await session.handle_call("revise_strategy", args)).get(
                "is_error"
            )
            assert args["tactic"] in player.describe()
            assert knowledge.load(filename).strategies == board.strategies
            view.rows[7] = " " * 34 + "@"
            assert args["tactic"] not in player.describe()
            view.rows[7] = "   @"
            view.status.area = "Fire"
            assert args["tactic"] not in player.describe()
            view.status.area = "Air"
            first.inventory = []
            assert args["tactic"] not in player.describe()
            first.inventory = ["F - the Amulet of Yendor"]
            assert not (
                await session.handle_call(
                    "revise_strategy", dict(args, action="retire", tactic="")
                )
            ).get("is_error")
            assert not knowledge.load(filename).strategies
        finally:
            session.runner.close()


@TestScenario
def fragile_fire_arrivals_retry_healthy_air_until_a_fit_crossing(self):
    base = step()
    base.inventory = ["F - the Amulet of Yendor"]
    root = paths.Path("root", "root", [base])

    def saved(i, area, hp, conditions):
        leaf = step(2, area)
        leaf.id = i
        leaf.plane_square = (40 + i, 5 + i)
        leaf.status.hp = hp
        leaf.status.conditions = conditions
        return paths.Path(f"p{i}", f"run{i}", [base, leaf])

    fresh = [saved(i, "Air", 95 - i, ["Lev"]) for i in range(1, 8)]
    fire = saved(8, "Fire", 23, ["Blind", "Lev"])
    weak = saved(9, "Fire", 11, ["Lev"])
    blind = saved(10, "Air", 96, ["Blind", "Lev"])
    pool = paths.Paths(paths=[root, weak, fire, blind, *fresh])
    board = review.Review(2, [])
    busy = {}

    def select():
        p = pool.continuation(root, busy, review=board, decision={})
        busy[p.id] = busy.get(p.id, 0) + 1
        return p

    assert select() is fire
    assert "6 fresh Air" in board.prompt()
    retries = [select() for _ in range(6)]
    assert len({p.id for p in retries}) == 6
    assert all(p.status.area == "Air" and p is not blind for p in retries)
    assert select().status.area == "Fire"
    assert board.adjust(0, "Test entry")
    busy.clear()
    assert select() is fire and select().status.area == "Fire"
    assert board.adjust(7, "Avoid entry")
    assert select().status.area == "Air"
    fit = saved(11, "Fire", 83, ["Lev"])
    pool.paths.append(fit)
    assert select() is fit
    assert board.fire_routes and board.fire_retries == 1
    assert board.adjust(1, "Keep a reserve")
    busy.clear()
    assert select() is fit and select().status.area == "Air"
    assert select().status.area == "Fire"
    water = saved(12, "Water", 14, ["Lev"])
    pool.paths.append(water)
    assert select() is water


@TestScenario
def damage_during_kit_audit_continues_only_missing_reads(self):
    """Reproduce the guest's damage stop after discoveries and after overview."""
    for hp, remaining in (
        ([121, 95, 95, 95], ["overview", "inventory"]),
        ([73, 73, 62, 62], ["inventory"]),
        ([67, 53, 50, 50], ["overview", "inventory"]),
    ):
        g = game.Game(None, None, code=game.CODE_HASH)
        g.driver_seen = True
        g.screen = draw(area="Air")
        g.screen.status.hp = hp[0]
        guest = SimpleNamespace(screen=g.screen)
        names = ["known", "overview", "inventory"]
        seen = []

        def once(request):
            seen.append([order["command"] for order in request["commands"]])
            played = []
            stopped, count = game.tasks.run(guest, request, played.append)
            g.screen = guest.screen
            return played, dict(stopped=stopped, played=count, error="")

        def read_window(game, command, **kwargs):
            n = names.index(command) + 1
            game.screen = draw(turn=n + 1, area="Air")
            game.screen.status.hp = hp[n]
            return library.Done(
                command, {}, [], [], [["a - a wand of digging", "(end)"]], game.screen
            )

        g.task_once = once
        with patch.object(library, "play", side_effect=read_window):
            played = g.inventory(discoveries=True, overview=True)
        assert seen[:2] == [names, remaining]
        assert [d.command for d in played] == names
        assert [d.screen.status.hp for d in played] == hp[1:]
        assert kit.inventory(played[-1].windows) == ["a - a wand of digging"]
        assert not g.overview_rows and g.discovery_rows is None


@TestScenario
def interrupted_windows_stop_at_death_and_reject_bad_reports(self):
    g = game.Game(None, None, code=game.CODE_HASH)
    g.driver_seen = True
    g.screen = draw()
    first = library.Done("known", {}, [], [], [["a discovery", "--More--"]], draw())
    second = library.Done("overview", {}, [], [], [["level", "--More--"]], draw())
    g.task_once = Mock(
        side_effect=[
            ([first], dict(error="", played=1)),
            ([second], dict(error="", played=1)),
        ]
    )
    assert g.knowledge_windows(True, True) == (["a discovery"], ["level"])
    assert g.task_once.call_count == 2
    for batch in ([], [second], [first, first]):
        g.task_once = Mock(return_value=(batch, dict(error="")))
        with raises(library.GameError):
            g.inventory(discoveries=True, overview=True)
        g.task_once.assert_called_once()
    first.screen.mode = screen.ITEM
    g.task_once = Mock(return_value=([first], dict(error="")))
    with raises(library.GameError):
        g.inventory(discoveries=True, overview=True)
    g.task_once.assert_called_once()
    first.screen.mode = screen.DEAD
    g.task_once = Mock(return_value=([first], dict(error="")))
    assert g.inventory(discoveries=True, overview=True) == [first]
    g.task_once.assert_called_once()


@TestScenario
def recovery_workers_spread_across_water_positions(self):
    base = step()
    base.inventory = ["F - the Amulet of Yendor"]
    root = paths.Path("root", "root", [base])
    pool = paths.Paths(paths=[root])
    for i, (hp, x) in enumerate([(11, 24), (16, 27), (15, 26), (15, 26), (3, 30)], 1):
        leaf = step(2, "Water")
        leaf.id = i
        leaf.status.hp = hp
        leaf.status.conditions = ["Lev"]
        leaf.plane_square = (x, 7)
        pool.paths.append(paths.Path(str(i), str(i), [base, leaf]))
    board = review.Review(0, [])
    busy = {}
    squares = []
    for _ in range(3):
        pick = pool.continuation(root, busy, review=board, decision={})
        busy[pick.id] = 1
        squares.append(pick.steps[-1].plane_square)
    assert squares == [(27, 7), (26, 7), (24, 7)]


@TestScenario
def fragile_water_revisits_the_last_healthy_portal_approach(self):
    base = step()
    base.inventory = ["F - the Amulet of Yendor", "d - the blessed Orb of Fate"]
    root = paths.Path("root", "root", [base])
    pool = paths.Paths(paths=[root])

    def saved(n, area, hp, x):
        leaf = step(2, area)
        leaf.id = n
        leaf.status.hpmax = 145
        leaf.status.hp = hp
        leaf.status.conditions = ["Lev"]
        leaf.plane_square = (x, 9)
        pool.paths.append(paths.Path(str(n), str(n), [base, leaf]))

    saved(1, "Water", 19, 24)
    saved(2, "Fire", 50, 61)
    saved(3, "Fire", 32, 55)
    saved(4, "Fire", 74, 72)
    saved(5, "Fire", 56, 70)
    saved(6, "Air", 95, 71)
    clues = {f"Fire/0/{i}": {"portal 50 9": "confirmed"} for i in range(2, 6)}
    clues["Air/0/6"] = {"portal 73 7": "confirmed"}
    board = review.Review(0, [], clues)
    busy = {}
    roles = []
    for _ in range(8):
        decision = {}
        p = pool.continuation(root, busy, review=board, decision=decision)
        roles.append(decision["crossing_role"])
        busy[p.id] = busy.get(p.id, 0) + 1
    assert busy == {"1": 1, "2": 4, "4": 1, "5": 1, "6": 1}
    assert len(set(roles)) == 8
    pool.get("1").status.hp = 45
    decision = {}
    assert pool.continuation(root, {}, review=board, decision=decision).id == "1"
    assert decision["crossing_role"] == "wait"
    assert pool.continuation(root, busy, review=board, decision={}).id == "1"
    saved(7, "Astral Plane", 12, 60)
    assert pool.continuation(root, busy, review=board, decision={}).id == "7"


@TestScenario
def water_keeps_a_post_kill_fire_route_and_an_interception(self):
    first = step()
    first.inventory = [
        "F - the Amulet of Yendor",
        "d - the blessed Orb of Fate",
        "a - the blessed +1 Excalibur (weapon in hand)",
    ]
    pool = paths.Paths()
    root = paths.Path("root", "root", [first])
    pool.paths.append(root)
    for n, (name, area, hp) in enumerate(
        [
            ("lead", "Water", 48),
            ("kill", "Fire", 39),
            ("duel", "Fire", 67),
            ("air", "Air", 100),
        ],
        1,
    ):
        leaf = step(2, area)
        leaf.status.hp = hp
        leaf.id = n
        leaf.status.conditions = ["Lev"]
        leaf.plane_square = (10, 9)
        if name == "kill":
            leaf.milestone = "Probable Wizard kill on Fire"
        pool.paths.append(paths.Path(name, name, [first, leaf]))
    board = review.Review(2, [])
    busy = {}
    for role in ("wait", "after Wizard", "intercept", "fresh Air"):
        decision = {}
        parent = pool.continuation(root, busy, review=board, decision=decision)
        assert decision.get("crossing_role") == role, (decision, parent.id)
        busy[parent.id] = 1
    assert board.adjust(0, "Keep progress on Water")
    assert board.water_start(pool.paths, {"lead": 1}, pool.get("lead"), {}) is None


@TestScenario
def healthy_water_reserves_an_eastern_scout(self):
    root = step()
    root.inventory = ["F - the Amulet of Yendor"]
    choices = []
    for x, hp in [(8, 95), (26, 57), (40, 9)]:
        s = step(2, "Water")
        s.status.hp = hp
        s.plane_square = (x, 8)
        choices.append(paths.Path(str(x), str(x), [root, s]))
    board = review.Review(0, [])
    decision = {}
    assert board.water_start(choices, {}, choices[0], decision) is choices[0]
    assert decision["crossing_role"] == "east"
    assert board.water_start(choices, {"8": 1}, choices[0], decision) is choices[1]
    assert decision["crossing_role"] == "scout"


@TestScenario
def astral_forks_keep_the_gate_and_split_temples(self):
    start = step()
    start.inventory = ["F - the Amulet of Yendor (being worn)"]
    pool = paths.Paths()
    root = paths.Path("root", "root", [start])
    pool.paths.append(root)
    for n, (point, hp) in enumerate(
        [((47, 17), 100), ((53, 14), 68), ((39, 19), 72), ((25, 15), 70)], 1
    ):
        leaf = step(2, "Astral Plane")
        leaf.id = n
        leaf.status.hp = hp
        leaf.status.alignment = "Lawful"
        leaf.plane_square = point
        pool.paths.append(paths.Path(str(n), str(n), [start, leaf]))
    board = review.Review(0, [])
    busy = {}
    for lane, target in [("east", "2"), ("center", "3"), ("west", "4")]:
        decision = {}
        pick = pool.continuation(root, busy, review=board, decision=decision)
        assert (decision["temple"], pick.id) == (lane, target), (decision, pick.id)
        busy[pick.id] = 1
    board.clues = {"Astral Plane/0/4": {"lawful 9 11": "seen"}}
    decision = {}
    assert pool.continuation(root, {}, review=board, decision=decision).id == "4"
    assert decision["temple"] == "west"


@TestScenario
def astral_frontier_survives_health_bias(self):
    root = step()
    root.inventory = ["F - the Amulet of Yendor (being worn)"]
    choices = []
    for key, x, y, hp in (
        ("gate", 39, 13, 19),
        ("healthy", 39, 14, 99),
        ("east", 53, 14, 65),
        ("west", 25, 14, 81),
    ):
        leaf = step(2, "Astral Plane")
        leaf.status.hp = hp
        leaf.status.alignment = "Lawful"
        leaf.plane_square = (x, y)
        choices.append(paths.Path(key, key, [root, leaf]))
    board = review.Review(0, [])
    busy = {}
    selected = []
    for _ in range(4):
        decision = {}
        chosen = board.astral_start(choices, busy, decision)
        selected.append(chosen.id)
        busy[chosen.id] = 1
    assert selected[:3] == ["east", "gate", "west"], selected
    del busy["gate"]
    decision = {}
    assert board.astral_start(choices, busy, decision).id == "gate"
    assert decision["frontier"]


@TestScenario
def astral_second_center_worker_keeps_a_fresh_ray(self):
    root = step()
    root.inventory = ["F - the Amulet of Yendor (being worn)"]
    choices = []
    for key, y, hp in (("front", 13, 28), ("other", 14, 99), ("armed", 17, 80)):
        leaf = step(2, "Astral Plane")
        leaf.status.hp = hp
        leaf.status.alignment = "Lawful"
        leaf.plane_square = (39, y)
        if key == "armed":
            leaf.command = "pickup"
            leaf.messages = ["h - a wand of death.  You hear a zap."]
            leaf.inventory = root.inventory + ["h - a wand of death"]
        choices.append(paths.Path(key, key, [root, leaf]))
    board = review.Review(0, [])
    board.astral_workers = {"front": "center", "e": "east", "e2": "east", "w": "west"}
    decision = {}
    picked = board.astral_start(
        choices, {"front": 1, "e": 1, "e2": 1, "w": 1}, decision
    )
    assert picked.id == "armed" and decision["death_wand_trial"], decision


@TestScenario
def third_astral_worker_tries_another_arrival(self):
    root = step()
    root.inventory = ["F - the Amulet of Yendor (being worn)"]
    choices = []
    for key, layout, x in (
        ("front", 1, 65),
        ("second", 1, 63),
        ("duplicate", 1, 62),
        ("new", 2, 53),
    ):
        leaf = step(2, "Astral Plane")
        leaf.id = layout
        leaf.status.hp = leaf.status.hpmax
        leaf.status.alignment = "Lawful"
        leaf.plane_square = (x, 11)
        choices.append(paths.Path(key, key, [root, leaf]))
    board = review.Review(0, [])
    board.astral_workers = {
        "front": "east",
        "second": "east",
        "c1": "center",
        "c2": "center",
        "w1": "west",
        "w2": "west",
    }
    busy = dict.fromkeys(board.astral_workers, 1)
    decision = {}
    assert board.astral_start(choices, busy, decision).id == "new"
    assert decision["alternate_arrival"]
    board.clues = {"Astral Plane/0/2": {"not-lawful 69 11": "tested"}}
    assert board.astral_start(choices, busy, {}).id == "duplicate"
    board.clues = {"Astral Plane/0/2": {"neutral 69 11": "seen"}}
    assert board.astral_start(choices, busy, {}).id == "duplicate"


@TestScenario
def astral_rotates_after_failed_frontier(self):
    root = step()
    root.inventory = ["F - the Amulet of Yendor (being worn)"]
    choices = []
    for name, x, hp in (("trap", 65, 11), ("same", 65, 11), ("strong", 58, 100)):
        leaf = step(2, "Astral Plane")
        leaf.status.hp = hp
        leaf.status.alignment = "Lawful"
        leaf.id = 42
        leaf.plane_square = (x, 11)
        choices.append(paths.Path(name, name, [root, leaf]))
    board = review.Review(0, [dict(parent="trap", rewinds=6, turns=0)])
    assert board.astral_start(choices, {}, {}).id == "strong"
    choices[0].steps[-1].plane_square = (69, 11)
    assert board.astral_start(choices, {}, {}).id == "trap"


@TestScenario
def published_equipment_rejoins_once(self):
    """Restore only a published prefix and share the original root object."""
    with tempfile.TemporaryDirectory() as directory:
        name = directory + "/pool.json"
        start = step()
        start.source_run = "parent"
        paths.Paths(
            root="parent", paths=[paths.Path("p1", "parent", [start])], next_id=1
        ).save(name)
        done = library.Done(
            "inventory",
            {},
            [],
            [],
            [["F - the Amulet of Yendor", "I - a crystal wand", "(end)"]],
            draw(2),
        )
        recovery = paths.Recovery(start.id, "parent", 1, "recovered", 2, [done])
        file = Path(name + ".recovery.json")
        file.write_bytes(paths.msgspec.json.encode(recovery))
        pool = paths.Paths.load(name, campaign=True)
        branch = pool.get("p2")
        assert branch.descends_from(pool.get("p1"))
        assert branch.id in pool.pinned and branch.run == "recovered"
        pool.save(name)
        assert len(paths.Paths.load(name, campaign=True).paths) == 2
        recovery.durable_through = 1
        file.write_bytes(paths.msgspec.json.encode(recovery))
        with raises(ValueError):
            paths.Paths.load(name, campaign=True)


@TestScenario
def one_spare_worker_brings_teleportation(self):
    board = review.Review(0, [])
    board.identified = {"crystal": "wand of teleportation"}
    gear = step()
    gear.inventory = ["F - the Amulet of Yendor", "I - a crystal wand"]
    source = paths.Path("p2", "recovered", [gear])
    assert board.recovery_start([source], {"p1": 1}, {"p2": 1}) is source
    assert not board.recovery_start([source], {"p2": 1}, {"p2": 1})
    gear.inventory[1] = "I - a wand of teleportation (0:0)"
    assert not board.recovery_start([source], {"p1": 1}, {"p2": 1})


@TestScenario
def astral_saves_keep_best_square_and_discoveries(self):
    trial, save = Mock(), Mock()
    trial.run.publish.return_value.wait.return_value.durable_through = 5
    steps = [step(t, "Astral Plane") for t in range(1, 6)]
    pending = []
    for t in range(2, 6):
        leaf = steps[t - 1]
        leaf.plane_square = (39, 14)
        leaf.status.hp = 100 - t
        autonomous_play.stage_trial(
            pending, trial, steps[:t], "healing" if t == 4 else "Astral center (39, 14)"
        )
    autonomous_play.finish_trial(trial, steps, 1, pending, save)
    assert [len(call.args[1]) for call in save.call_args_list] == [2, 4]


@TestScenario
def equipment_reserves_score_and_follow_inventory(self):
    initial = step()
    initial.inventory = [
        "I - a wand of teleportation",
        "Q - 2 potions of full healing",
        "d - a wand of teleportation (0:0)",
    ]
    assert paths.progress([initial]).reserves == 2
    assert paths.progress([initial, step(2)]).reserves == 2
    empty = step(3)
    empty.inventory = ["I - a wand of teleportation (0:0)"]
    assert not paths.progress([initial, empty]).reserves
    assert paths.progress([initial]).score > paths.progress([empty]).score
    sight = step()
    sight.messages = ["You see here a crystal wand."]
    assert agent.useful_drop([sight], {"crystal": "wand of teleportation"})
    assert not agent.useful_drop([sight], {})
    sight.messages = ["Things that are here:"]
    assert not agent.useful_drop([sight], {})


@TestScenario
async def safe_pickup_respects_manual_control_and_levitation(self):
    board = draw(1, "Astral Plane")
    leaf = step(1, "Astral Plane")
    leaf.inventory = ["F - the Amulet of Yendor"]
    leaf.messages = ["You see here a crystal wand."]
    player = agent.Player(
        SimpleNamespace(
            name="trial", screen=board, unpublished=True, driven=lambda: True
        ),
        [leaf],
    )
    player.identified = {"crystal": "wand of teleportation"}
    player.budget = 3
    player.act = AsyncMock()
    session = parallel_agent.ParallelSession("codex", None, None, 2)
    session.background = True
    session.active = {"trial": player}
    session.contexts = {"trial": contextvars.copy_context()}
    session.pending = {}
    session.paused = set()
    board.status.conditions = ["Lev"]
    session.launch(["trial"])
    assert not session.pending
    session.paused.clear()
    board.status.conditions = []
    with patch.object(session, "mode", return_value="manual"):
        session.launch(["trial"])
    assert not session.pending
    session.launch(["trial"])
    await session.pending["trial"]
    assert player.act.await_args.args[0]["commands"] == [{"command": "pickup"}]


@TestScenario
def inventory_cache_does_not_mix_siblings(self):
    rows = ["J - a wand of wishing"]
    _, carried = kit.evidence(rows)
    carried.clear()
    assert "wand of wishing" in kit.evidence(rows)[1]
    rows[0] = "J - a wand of digging"
    assert "wand of wishing" not in kit.evidence(rows)[1]


@TestScenario
def shared_wand_name_in_recovery_report(self):
    inv = step()
    inv.inventory = ["F - the Amulet of Yendor", "I - a crystal wand"]
    assert "teleportation I" in kit.report([inv], {"crystal": "wand of teleportation"})
    assert "teleportation I" not in kit.report([inv], {})
