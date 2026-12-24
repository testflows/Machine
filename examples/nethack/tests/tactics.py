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

"""Exercise the guest's advance loop with scripted NetHack map transitions."""

import asyncio
import contextvars
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from testflows.core import TestScenario
import recover_maps

from actions import (
    agent,
    endgame,
    game,
    knowledge,
    library,
    lessons,
    navigation,
    parallel_agent,
    recovery,
    paths,
    screen,
    tasks,
    tactics,
)


def scene(x=4, glyph="T", hp=100, turn=1, conditions=()):
    rows = [""] * 24
    rows[7] = "." * x + "@" + glyph + "....."
    if glyph == "+":
        rows[6] = rows[8] = " " * (x + 1) + "|"
    status = screen.Status(
        26, 0, hp, 100, 20, 20, -15, 15, turn=turn, conditions=list(conditions), in_=10
    )
    return screen.Screen(rows, turn, turn, screen.MAP, "", status, hero_cursor=(x, 7))


def advance(first, frames, **kwargs):
    guest = SimpleNamespace(screen=first)
    played = []
    frames = iter(frames)

    def play(game, command, **args):
        game.screen, message = next(frames)
        return library.Done(
            command, args, [], [message] if message else [], [], game.screen
        )

    request = dict(task="advance", path="ll", limit=40) | kwargs
    with patch.object(library, "play", play):
        reason, count = tasks.run(guest, request, played.append)
    assert count == len(played)
    return reason, [done.command for done in played]


@TestScenario
def advance_through_defenders(self):
    frames = [
        (scene(hp=99, turn=2), "You hit the troll! The troll hits!"),
        (scene(glyph="@", hp=95, turn=3), "You kill the troll!"),
        (scene(glyph="%", hp=94, turn=4), "You kill the soldier!"),
        (scene(x=5, glyph=".", hp=94, turn=5), "You see here a corpse."),
        (scene(x=6, glyph=".", hp=94, turn=6), ""),
    ]
    reason, played = advance(scene(), frames)
    assert reason == "advance complete" and played == ["move"] * 5
    reason, played = advance(scene(), frames, limit=2)
    assert len(played) == 2 and "2 commands" in reason
    reason, played = advance(scene(), frames, hp_below=0.95)
    assert len(played) == 2 and "HP threshold" in reason


@TestScenario
def advance_hands_back_danger(self):
    for after, message in [
        (scene(hp=79), ""),
        (scene(x=11), ""),
        (scene(conditions=["Conf"]), ""),
        (scene(), "Really attack the watchman?"),
        (scene(), "The mind flayer hits!"),
        (scene(), "You see here a chest."),
        (scene(), "You feel feverish."),
    ]:
        reason, played = advance(scene(), [(after, message)])
        assert reason and played == ["move"]
    for glyph in ("}", "^", "c", "h", " ", "(", ">"):
        assert not advance(scene(glyph=glyph), [])[1]
    pet = scene()
    pet.pets = [(5, 7)]
    assert not advance(pet, [])[1]
    assert not advance(scene(hp=49), [], hp_below=0)[1]
    reason, played = advance(scene(glyph="}", conditions=["Lev"]), [(scene(x=5), "")])
    assert "changed" in reason and played == ["move"]


@TestScenario
def advance_locked_door(self):
    locked = (scene(glyph="+", turn=2), "This door is locked.")
    assert advance(scene(glyph="+"), [locked])[1] == ["open"]
    frames = [
        locked,
        (scene(glyph=".", turn=3), "As you kick the door, it crashes open!"),
        (scene(x=5, turn=4), ""),
    ]
    reason, played = advance(scene(glyph="+"), frames, kick_locked=True, path="l")
    assert reason == "advance complete" and played == ["open", "kick", "move"]
    flying = scene(glyph="+", conditions=["Lev"])
    assert advance(flying, [(flying, locked[1])], kick_locked=True)[1] == ["open"]


@TestScenario
def advance_bounds_stationary_combat(self):
    assert "advance" in agent.TASK_SCHEMA["properties"]["task"]["enum"]
    assert "advance" in agent.EXPLORER
    frames = [(scene(turn=i + 2), "You miss the troll.") for i in range(16)]
    reason, played = advance(scene(), frames)
    assert "no passage" in reason and len(played) == 16


@TestScenario
async def advance_spends_one_action_and_records_each_entry(self):
    first = scene()
    first.entry = 1
    g = game.Game(None, SimpleNamespace(name="guest"), code=game.CODE_HASH)
    g.driver_seen = True
    g.screen = first
    g.overview_dlvl = 26
    start = paths.extend([], library.Done("look", {}, [], [], [], first))
    player = agent.Player(g, start)
    player.budget = 2
    frames = iter(
        [
            scene(hp=96, turn=2),
            scene(glyph=".", hp=93, turn=3),
            scene(x=5, hp=93, turn=4),
        ]
    )

    def play(guest, command, **args):
        guest.screen = next(frames)
        guest.screen.entry = guest.screen.status.turn
        return library.Done(
            command, args, ["l"], ["You hit the troll!"], [], guest.screen
        )

    def once(request):
        played = []
        stopped, count = tasks.run(g, request, played.append)
        return played, dict(stopped=stopped, played=count, error="")

    g.task_once = once
    with patch.object(library, "play", play):
        result = await player.task(
            dict(task="advance", path="l", limit=12, reason="Cross the doorway")
        )
    assert not result.get("is_error") and player.budget == 1
    assert [s.entry for s in player.steps] == [1, 2, 3, 4]
    assert player.last_stop == "advance complete"


def interior(hero, turn=1, conditions=(), glyphs=None):
    board = scene(turn=turn, conditions=list(conditions))
    board.hero_cursor = hero
    cells = (glyphs or {}) | {hero: "@"}
    board.rows = [
        "".join(
            cells.get((x, y), "." if (x, y) in tasks.CASTLE_FLOOR else "|")
            for x in range(80)
        )
        for y in range(24)
    ]
    return board


@TestScenario
def all_tower_routes(self):
    for tower, target in tasks.TOWERS.items():
        path = tasks.castle_path(interior((40, 12)), (40, 12), target)
        vertical = "k" if tower[0] == "N" else "j"
        horizontal = "h" if tower[1] == "W" else "l"
        assert path.startswith(vertical * 5 + horizontal * 24)
        assert path.count(vertical) == 6 and path.count(horizontal) == abs(
            40 - target[0]
        )
        start = (target[0], 7 if tower[0] == "N" else 17)
        final = interior(target, 2)
        reason, commands = advance(
            interior(start, glyphs={target: "("}),
            [(final, ""), (final, "You see no objects here.")],
            task="castle",
            tower=tower,
            castle_depth=26,
        )
        assert tower in reason and commands == ["move", "look"]


@TestScenario
def castle_route_guards(self):
    request = dict(task="castle", tower="NW", castle_depth=26)
    for first in (
        interior((4, 12)),
        interior((48, 12)),
        interior((40, 9), conditions=["Blind"]),
        interior((40, 7), glyphs={(39, 7): "c"}),
    ):
        assert not advance(first, [], **request)[1]
    assert not advance(interior((40, 9)), [], **(request | dict(castle_depth=25)))[1]
    locked = interior((40, 9), glyphs={(40, 8): "+"})
    assert advance(
        locked, [(locked, "This door is locked.")], kick_locked=False, **request
    )[1] == ["open"]
    assert tasks.castle_path(
        interior((47, 12), conditions=["Lev"]), (47, 12), (12, 6)
    ).startswith("hh")


@TestScenario
def landing_requires_fresh_ring_and_dry_approach(self):
    for location, ring, expected in [
        ((40, 9), "a ring of levitation (on right hand)", ["inventory", "remove"]),
        ((40, 9), "a cursed ring of levitation (on right hand)", ["inventory"]),
        ((40, 9), "a ring of levitation", ["inventory"]),
        ((47, 12), "a ring of levitation (on right hand)", []),
    ]:
        board = interior(location, conditions=["Lev"])
        played = []
        guest = SimpleNamespace(screen=board)

        def play(g, command, **args):
            if command == "remove":
                assert args["item"] == "N"
                g.screen = interior(location)
            return library.Done(command, args, [], [], [[f"  N - {ring}"]], g.screen)

        task = tasks.Task(guest, dict(task="castle"), played.append)
        with patch.object(library, "play", play):
            result = tasks.castle_land(task, location)
        assert [d.command for d in played] == expected
        assert bool(result) == ("remove" not in expected)


@TestScenario
def tower_reports_need_evidence_and_common_arrival(self):
    shared = knowledge.Knowledge()
    shared.levels["The Dungeons of Doom, level 26"] = {"The castle.": ["test"]}
    arrival = paths.step_of(library.Done("move", {}, [], [], [], interior((40, 12))))
    arrival.id = 1
    look = paths.step_of(library.Done("look", {}, [], [], [], interior((12, 6))))
    look.id = 2
    look.castle_square = (12, 6)
    session = parallel_agent.ParallelSession("codex", None, None)
    for i in range(8):
        player = agent.Player(
            SimpleNamespace(
                name="test", screen=interior((40, 12)), driven=lambda: True
            ),
            [arrival],
            castle_depth=26,
        )
        session.active[i] = player
        session.assign_tower(player, shared)
    assert [p.tower for p in session.active.values()] == list(tasks.TOWERS) * 2
    shared.remember_castle("visited", [arrival, look], 1)
    assert len(shared.tower_choices("1")) == 4
    look.messages = ["You see no objects here."]
    shared.remember_castle("empty", [arrival, look], 1)
    assert "NW" not in shared.tower_choices("1")
    look.messages = ["Things that are here:", "a chest"]
    shared.remember_castle("found", [arrival, look], 1)
    assert shared.tower_choices("1") == ["NW"] and len(shared.tower_choices("3")) == 4
    for player in session.active.values():
        assert "NW" in session.assign_tower(player, shared)


@TestScenario
def settle_waits_for_cursor_or_prompt(self):
    cursor = SimpleNamespace(x=0, y=0)
    board = interior((40, 7))

    def settle():
        cursor.x, cursor.y = 40, 7
        return board

    guest = SimpleNamespace(terminal=SimpleNamespace(cursor=cursor), settle=settle)
    assert library.settle_motion(guest, interior((40, 8))) is board
    board.mode = screen.MORE
    assert library.settle_motion(guest, board) is board


@TestScenario
def chest_beats_an_unsearched_tower_until_wand_confirmed(self):
    def observation(square, message="", hp=100):
        board = interior(square)
        board.status.hp = hp
        return paths.extend([], library.Done("look", {}, [], [message], [], board), 26)[
            -1
        ]

    start = observation((40, 12))
    start.inventory = ["d - the Orb of Fate", "e - a silver bell"]
    root = paths.Path("root", "base", [start])
    visit = paths.Path("visit", "other", [start, observation((66, 18))])
    chest = paths.Path(
        "chest", "found", [start, observation((12, 6), "You see here a chest.", 85)]
    )
    pool = paths.Paths(paths=[root, visit, chest])
    assert pool.continuation(root, {"chest": 1}) is chest
    visit.steps[-1].inventory = start.inventory + ["h - a wand of wishing"]
    assert pool.continuation(root, {}) is visit
    visit.status.hp = 18
    assert pool.continuation(root, {}) is chest


@TestScenario
def look_retains_chest_on_a_pile(self):
    board = interior((12, 6))
    pile = interior((12, 6))
    pile.mode = screen.MORE
    pile.message = "Things that are here:"
    pile.rows[:5] = [
        pile.message,
        "  a chest",
        "  a scroll",
        "  --More--",
        "a second chest",
    ]
    frames = iter([pile, board])
    guest = SimpleNamespace(screen=board, keys=lambda keys: next(frames))
    done = library.play(guest, "look")
    assert done.messages == ["Things that are here:", "a chest", "a scroll"]


def sanctum_screen(hero, turn=1, glyphs=None):
    view = interior(hero, turn)
    view.status.dlvl = 47
    cells = (glyphs or {}) | {hero: "@"}
    view.rows = [
        "".join(
            cells.get((x, y), "." if (x, y) in tasks.SANCTUM_FLOOR else "|")
            for x in range(80)
        )
        for y in range(24)
    ]
    return view


@TestScenario
def sanctum_guest_routes_stop_before_traps(self):
    for approach, goal in tasks.SANCTUM_TARGETS.items():
        start = tasks.SANCTUM_STAIRS
        view = sanctum_screen(start)
        path = tasks.sanctum_path(view, start, goal)
        assert path
        points = [start]
        for direction in path:
            dx, dy = tasks.STEPS[direction]
            x, y = points[-1]
            points.append((x + dx, y + dy))
        assert tasks.SANCTUM_DOORS <= set(points) and points[-1] == goal
        assert min(x for x, y in points) == 26
        frames = [
            (sanctum_screen(point, i + 2), "") for i, point in enumerate(points[1:])
        ]
        stop, played = advance(
            view, frames, task="sanctum", sanctum_depth=47, limit=64, approach=approach
        )
        assert stop == "played 64 commands" and len(played) == 64
        stop, rest = advance(
            frames[63][0],
            frames[64:],
            task="sanctum",
            sanctum_depth=47,
            limit=64,
            approach=approach,
        )
        assert "fire traps" in stop and len(played) + len(rest) == len(path)
        assert points[-1] == goal and all(x > 26 for x, y in points[:-1])


@TestScenario
def sanctum_guest_search_and_danger_guards(self):
    req = dict(task="sanctum", sanctum_depth=47)
    first = sanctum_screen((37, 8), glyphs={(37, 9): "-"})
    assert not advance(first, [], task="sanctum", sanctum_depth=48)[1]
    assert advance(first, [(first, "")], **req)[1] == ["search"]
    risk = sanctum_screen((37, 8), glyphs={(37, 9): "^"})
    assert not advance(risk, [], **req)[1]
    clear = sanctum_screen((37, 8))
    assert advance(clear, [(clear, "Really attack the peaceful priest?")], **req)[
        1
    ] == ["move"]
    assert not advance(sanctum_screen((26, 10)), [], **req)[1]
    assert not advance(sanctum_screen((40, 9)), [], **req)[1]


@TestScenario
def advance_stops_on_the_first_equipment_or_status_warning(self):
    for message in (
        "You feel a malignant aura surround you.",
        "You notice a black glow surrounding you.",
        "The pick-axe welds itself to your hand!",
        "The nymph steals your cloak!",
    ):
        reason, played = advance(scene(), [(scene(turn=2), message)])
        assert played == ["move"] and "equipment warning" in reason
    for field, value in (("hpmax", 99), ("xl", 14), ("ac", -12), ("in_", 9)):
        after = scene(turn=2)
        setattr(after.status, field, value)
        reason, played = advance(scene(), [(after, "")])
        assert reason and played == ["move"]
    reason, played = advance(scene(), [(scene(hp=99, turn=2), "")], stop_on_damage=True)
    assert played == ["move"] and "hit points fell" in reason


@TestScenario
def return_routes_stop_at_danger_and_new_obstacles(self):
    start = scene(glyph=".")
    start.rows[7] = "....@..<"
    leaf = paths.step_of(library.Done("look", {}, [], [], [], start))
    leaf.inventory = ["F - the Amulet of Yendor"]
    p = SimpleNamespace(
        steps=[leaf], game=SimpleNamespace(screen=start, code="current")
    )
    assert parallel_agent.return_route(p) == "lll"
    for glyph in ("T", "+", "^", "}", " "):
        start.rows[7] = "....@" + glyph + ".<"
        assert not parallel_agent.return_route(p)
    start.rows[7] = "....@..<"
    start.status.hp = 58
    assert not parallel_agent.return_route(p)
    start.status.hp = 100
    for message in ("You feel a malignant aura surround you.", ""):
        after = scene(x=5, glyph=".", hp=100 if message else 99)
        reason, played = advance(
            start,
            [(after, message)],
            task="route",
            return_route=True,
            stop_on_damage=True,
        )
        assert len(played) == 1 and (
            "equipment warning" in reason or "hit points fell" in reason
        )
    reason, played = advance(
        start,
        [(scene(x=5, glyph="T"), "")],
        task="route",
        return_route=True,
        stop_on_damage=True,
    )
    assert len(played) == 1 and "obstacle" in reason


@TestScenario
async def compact_order_uses_bounded_guest_advance(self):
    session = parallel_agent.ParallelSession("codex", None, None)
    try:
        session.driven = True
        schema = session.instructions()[1][0]["inputSchema"]
        check = parallel_agent.jsonschema.Draft202012Validator(schema)

        def order(path):
            return {"orders": [{"branch": "p1", "go": path}]}

        assert check.is_valid(order("kll"))
        assert not check.is_valid(order("k" * 33))
        assert not check.is_valid(order("k>"))
        p = SimpleNamespace(task=AsyncMock(), last_stop="")
        session.active = {"p1": p}
        session.pending = {}
        session.paused = set()
        session.watches = {"p1": Mock(stalls=0, update=Mock(return_value=None))}
        await session.order("p1", "go", "kll")
        assert p.task.await_args.args[0]["path"] == "kll"
        assert p.task.await_args.args[0]["task"] == "advance"
    finally:
        session.runner.close()


@TestScenario
def resupply_interrupts_advance_and_survives_inventory(self):
    message = "You see here a wand of digging."
    reason, commands = advance(
        scene(glyph="."), [(scene(x=5, glyph=".", turn=2), message)], resupply=True
    )
    assert commands == ["move"] and "Supplies underfoot" in reason
    steps = [
        SimpleNamespace(command="move", messages=[message]),
        SimpleNamespace(command="inventory", messages=[]),
    ]
    assert agent.supply_here(steps)
    steps.append(SimpleNamespace(command="pickup", messages=[]))
    assert not agent.supply_here(steps)
    assert not tasks.SUPPLY.search("You see here a rock. The orc zaps a wand!")


@TestScenario
def western_maze_replans_beyond_the_exit(self):
    s = scene()
    s.status.dlvl = 29
    s.rows = [""] * 24
    s.rows[18] = " " * 54 + "@.."
    s.rows[17] = " " * 56 + "."
    s.rows[16] = " " * 52 + "....."
    s.hero_cursor = (54, 18)
    leaf = paths.step_of(library.Done("look", {}, [], [], [], s))
    leaf.inventory = ["F - the Amulet of Yendor"]
    leaf.asmodeus = 7
    player = SimpleNamespace(
        steps=[leaf], game=SimpleNamespace(screen=s, code="current")
    )
    assert tactics.maze_route(s) == (12, "llkkhhhh")
    assert "llkkhhhh" in tactics.lair_goal(s, 7)
    assert parallel_agent.return_route(player) == "llkkhhhh"
    after = paths.extend([leaf], library.Done("look", {}, [], [], [], s))[-1]
    assert after.maze_distance == 12
    s.rows[17] = " " * 56 + "5"
    assert parallel_agent.return_route(player) == "ll"
    s.rows[17] = " " * 56 + "-"
    assert parallel_agent.return_route(player) == ""


@TestScenario
def outer_maze_preserves_eastern_detours(self):
    s = scene()
    s.status.dlvl = 29
    s.rows = [""] * 24
    s.rows[12] = " " * 67 + "@..."
    s.rows[13] = " " * 70 + "."
    s.rows[14] = " " * 70 + "..."
    s.rows[15] = " " * 72 + "."
    s.rows[16] = " " * 64 + "........."
    s.hero_cursor = (67, 12)
    leaf = paths.step_of(library.Done("look", {}, [], [], [], s))
    leaf.inventory = ["F - the Amulet of Yendor"]
    leaf.asmodeus = 6
    player = SimpleNamespace(
        steps=[leaf], game=SimpleNamespace(screen=s, code="current")
    )
    assert parallel_agent.return_route(player) == "llljjlljjhhhhhhhh"
    for obstacle in ("L", "5", " ", "`", "^", "%"):
        s.rows[12] = " " * 67 + "@." + obstacle + "."
        assert parallel_agent.return_route(player) in ("l", "")
    s.rows[12] = " " * 67 + "...."
    s.hero_cursor = (72, 16)
    s.rows[16] = " " * 64 + "........@"
    assert tactics.maze_route(s) == (9, "hhhhhhhh")
    after = paths.extend([leaf], library.Done("look", {}, [], [], [], s))[-1]
    assert after.maze_distance == 9
    assert "hhhhhhhh" in tactics.lair_goal(s, 6)
    s.rows[16] = " " * 64 + "..<.....@"
    assert parallel_agent.return_route(player) == "hhhhhh"


@TestScenario
def route_recognizes_escape_supplies(self):
    for row in ("a copper ring", "2 yellow potions", "3 scrolls labeled ABC"):
        assert tasks.SUPPLY.search(f"You see here {row}.")


@TestScenario
async def costly_jelly_retry_requires_review_across_order_types(self):
    session = parallel_agent.ParallelSession("codex", None, "low")
    try:
        with TemporaryDirectory() as tmp:
            pool = tmp + "/paths"
            session.lessons = lessons.Lessons(pool)
            s = scene(hp=92)
            s.status.hpmax = 134
            p = SimpleNamespace(
                game=SimpleNamespace(screen=s),
                steps=[],
                budget=5,
                over=lambda: False,
                last_stop="",
            )

            async def hit(args):
                s.status.hp -= 8
                s.status.exp += 10
                s.rows[7] = s.rows[7][:-1] + "V"
                p.steps.append(
                    SimpleNamespace(
                        messages=["You are splashed by the ochre jelly's acid!"]
                    )
                )
                return agent.text("hit")

            p.task = AsyncMock(side_effect=hit)
            p.act = AsyncMock(side_effect=hit)
            session.active = {"p1": p}
            session.watches = {"p1": Mock(stalls=0, update=Mock(return_value=None))}
            session.pending = {}
            session.paused = set()
            order = dict(commands=[dict(command="move", direction="h")] * 3)
            await session.order("p1", "go", "hhh")
            await session.order("p1", "act", order)
            assert (await session.order("p1", "go", "hhh"))["is_error"]
            assert (await session.order("p1", "act", order))["is_error"]
            assert len(p.steps) == 2
            other = lessons.Lessons(pool)
            assert "ochre jelly" in other.hint(s) and "p1" in other.hint(s)
            assert not other.guard("p2", s, "h")
            assert not other.hint(scene(x=15))
            assert not session.lessons.guard("p1", s, "k")
            assert session.mode("p1") == "manual"
            await session.order("p1", "mode", "tactical")
            assert session.lessons.permit("p1", s, dict(direction="h"))
            await session.order("p1", "act", order)
            assert session.mode("p1") == "manual"
            assert session.lessons.blocked["p1"][1] == "h"
            assert len(p.act.await_args.args[0]["commands"]) == 1
            assert (await session.order("p1", "go", "h"))["is_error"]
    finally:
        session.runner.close()


@TestScenario
async def strategic_review_raises_effort_for_one_turn(self):
    session = parallel_agent.ParallelSession("codex", None, "low")
    try:
        with TemporaryDirectory() as tmp:
            session.lessons = lessons.Lessons(tmp + "/paths")
            session.lessons.alerts["p1"] = "acid damage"
            session.watches = {"p1": Mock(stalls=0, update=Mock(return_value=None))}
            session.client = SimpleNamespace(effort="low")
            observed = []

            async def respond(prompt):
                observed.append((session.client.effort, "acid damage" in prompt))

            session.turn = respond
            await session.decide("play", {"p1": 2})
            await session.decide("play", {"p1": 2})
            assert observed == [("high", True), ("low", False)]
    finally:
        session.runner.close()


@TestScenario
def stationary_and_circular_orders_trigger_review(self):
    with TemporaryDirectory() as tmp:
        book = lessons.Lessons(tmp + "/pool")
        player = SimpleNamespace(
            steps=[], game=SimpleNamespace(screen=scene()), last_stop="inspect terrain"
        )
        place = lessons.location(player.game.screen)
        assert not book.record("p1", player, place, 100, "h", 0)
        assert book.record("p1", player, place, 100, "h", 0)
        assert "inspect terrain" in book.hint(player.game.screen)
        for x in (5, 4, 5, 4):
            before = lessons.location(player.game.screen)
            player.game.screen = scene(x=x)
            book.record("p2", player, before, 100, "h" if x == 4 else "l", 0)
        assert "p2" in book.alerts
        player.game.screen.status.dlvl -= 1
        assert not book.hint(player.game.screen)


@TestScenario
async def branch_control_survives_orders_and_drains_pending_tasks(self):
    session = parallel_agent.ParallelSession("codex", None, None)
    try:
        session.driven = True
        schema = session.instructions()[1][0]["inputSchema"]
        check = parallel_agent.jsonschema.Draft202012Validator(schema)
        assert check.is_valid({"orders": [dict(branch="p1", mode="manual")]})
        assert not check.is_valid(
            {"orders": [dict(branch="p1", mode="manual", go="h")]}
        )
        session.pending = {}
        session.collecting = set()
        session.paused = set()
        session.watches = {}
        session.contexts = {}
        session.journal = Mock()
        for key in ("p1", "p2"):
            s = scene()
            player = SimpleNamespace(
                game=SimpleNamespace(name=key, screen=s),
                steps=[SimpleNamespace(status=s.status)],
                driven=True,
                over=lambda: False,
                budget=4,
                last_stop="",
                act=AsyncMock(return_value=agent.text("ok")),
                rewind=AsyncMock(return_value=agent.text("rewound")),
            )
            session.active[key] = player
            session.watches[key] = parallel_agent.BranchWatch(player)
            session.contexts[key] = contextvars.copy_context()
        session.pending["p1"] = asyncio.create_task(
            asyncio.sleep(0, result=agent.text("latest screen"))
        )
        reply = await session.dispatch("p1", "mode", "manual")
        assert "latest screen" in reply["content"][0]["text"]
        assert session.mode("p1") == "manual" and not session.pending
        for action, args in [
            ("go", "h"),
            ("task", dict(task="advance")),
            ("throne", {}),
            ("act", dict(commands=[dict(command="run")])),
            ("act", dict(commands=[dict(command="wait", count=3)])),
        ]:
            assert (await session.dispatch("p1", action, args))["is_error"]
        await session.dispatch("p1", "act", dict(commands=[dict(command="wait")]))
        await session.dispatch("p1", "rewind", dict(step=1))
        session.active["p1"].act.assert_awaited_once()
        assert session.mode("p1") == "manual"
        session.explore = AsyncMock(return_value=agent.text("moving"))
        with patch.object(agent, "supply_here", return_value=False), patch.object(
            parallel_agent, "return_route", return_value="h"
        ), patch.object(parallel_agent, "note"):
            session.launch(["p1", "p2"])
            assert set(session.pending) == {"p2"}
            await session.order("p2", "observe", True)
            await session.dispatch("p1", "mode", "tactical")
            assert not session.pending
            await session.dispatch("p1", "mode", "autonomous")
            assert set(session.pending) == {"p1"}
            await session.order("p1", "observe", True)
        session.active["p1"].game.screen.status.hp -= 12
        session.assess("p1")
        assert session.mode("p1") == "manual"
        session.active["p2"].last_stop = "map did not change"
        session.assess("p2")
        session.assess("p2")
        assert session.mode("p2") == "manual"
    finally:
        session.runner.close()


@TestScenario
def terrain_follows_the_first_saved_visit_and_survives_reload(self):
    s = scene(glyph=".")
    s.rows[7] = "....@..+..^"
    prior = paths.Step("move", {}, [], 0, "map", status=scene().status, id=1)
    prior.status.dlvl = 25
    arrival = paths.step_of(
        library.Done("down", {}, [], ["You descend the stairs."], [], s)
    )
    arrival.id = 2
    survey = navigation.Survey()
    survey.record(s, arrival, prior)
    assert arrival.landing == (4, 7)
    known = knowledge.Knowledge()
    assert navigation.merge(known.maps, [prior, arrival], 1, "p2")
    level = known.maps["D/26/2"]
    assert (
        level.cells()[4, 7] == "<"
        and level.cells()[7, 7] == "+"
        and level.cells()[10, 7] == "^"
    )
    s.rows[7] = "....@.....^"
    step = paths.step_of(library.Done("move", {}, [], [], [], s))
    step.id = 3
    survey.record(s, step, arrival)
    assert step.terrain == [(7, 7, ".")]
    assert navigation.merge(known.maps, [prior, arrival, step], 2, "p3")
    with TemporaryDirectory() as tmp:
        knowledge.save(known, tmp + "/pool")
        loaded = knowledge.load(tmp + "/pool")
        assert loaded.maps["D/26/2"].cells()[7, 7] == "."
    assert navigation.key([prior, arrival, step], s.status) == "D/26/2"
    assert navigation.key([prior, step], s.status) not in known.maps
    step.id = 0
    assert navigation.key([prior, step], s.status) is None


@TestScenario
def route_uses_memory_but_stops_at_unknown_or_danger(self):
    s = scene(x=2, glyph=".")
    step = paths.step_of(library.Done("move", {}, [], [], [], s))
    step.id = 7
    step.inventory = ["F - the Amulet of Yendor"]
    level = navigation.Level()
    level.update([(x, 7, ".") for x in range(3, 7)] + [(7, 7, "<")], "p1")
    maps = {"D/26/7": level}
    player = SimpleNamespace(
        game=SimpleNamespace(screen=s, code="current"), steps=[step], maps=maps
    )
    for glyph in [" ", "T", "^", "+", "|", "}"]:
        s.rows[7] = "..@.." + glyph
        hint, safe = navigation.plan(s, [step], maps)
        assert "(7, 7)" in hint and "p1" in hint
        assert safe == ("ll" if glyph in " T" else "")
        assert parallel_agent.return_route(player) == safe
    s.rows[7] = "..@....<"
    assert parallel_agent.return_route(player) == "lllll"
    s.pets = [(4, 7)]
    assert parallel_agent.return_route(player) == "l"
    s.pets = []
    s.rows[6] = "  ......"
    s.rows[7] = "..@T...<"
    hint, safe = navigation.plan(s, [step], maps)
    assert safe.startswith("k")
    s.rows[6] = ""
    s.rows[7] = "..<.@..<"
    s.hero_cursor = (4, 7)
    assert navigation.plan(s, [step], maps)[1] == ""
    level.landing = (7, 7)
    assert navigation.plan(s, [step], maps)[1] == "lll"


@TestScenario
def recovery_verifies_stair_transitions_not_falls(self):
    s = scene()
    s.rows[7] = "....@...+"
    prior = paths.Step("move", {}, [], 0, "map", status=scene().status, id=1)
    prior.status.dlvl = 25
    step = paths.step_of(
        library.Done("apply", {}, [], ["You fall through a hole."], [], s)
    )
    step.id = 2
    assert (4, 7) not in navigation.observations(s, step, prior.status)
    step.command = "down"
    step.messages = ["You fall through a trap door!"]
    assert (4, 7) not in navigation.observations(s, step, prior.status)
    up = paths.Step(
        "up",
        {},
        [],
        2,
        "map",
        status=prior.status,
        id=3,
        messages=["You float up the stairs."],
    )
    steps = [prior, step, up]
    maps = {}
    assert 1 in recover_maps.samples(steps, 0)
    recover_maps.collect(maps, steps, 1, s, "p3")
    assert maps["D/26/2"].cells()[4, 7] == "<"
    survey = navigation.Survey()
    survey.record(s, step, prior)
    target = scene()
    target.status.dlvl = 25
    survey.record(target, up, step)
    assert up.departure == (4, 7)
    new = {}
    assert navigation.merge(new, steps, 1, "p4")
    assert new["D/26/2"].cells()[4, 7] == "<"
    up.messages = ["A mysterious force momentarily surrounds you..."]
    assert not navigation.climbed(s.status, up)
    s.status.conditions = ["Hallu"]
    assert not navigation.observations(s, step, prior.status)


@TestScenario
def controlled_air_crossing_and_portal_evidence(self):
    def air(x, conditions=("Lev",), hp=100):
        s = scene(x=x, conditions=conditions, hp=hp)
        s.status.area = "Air"
        return paths.step_of(library.Done("move", {}, [], [], [], s))

    early = air(9)
    later = air(35)
    assert later.plane_square == (35, 7)
    assert (
        endgame.progress(later)
        > endgame.progress(early)
        > endgame.progress(air(40, ()))
    )
    assert endgame.progress(early) > endgame.progress(air(56, hp=29))
    later.messages = ["The Amulet of Yendor feels very warm."]
    assert endgame.observation(later) == "very-warm 35 7"
    points = endgame.targets("Air", ["hot 60 8", "very-warm 65 8"])
    assert (60, 8) in points and (63, 8) not in points and (55, 8) not in points
    assert endgame.targets("Air", ["hot 60 8", "portal 62 7"]) == [(62, 7)]
    later.status.area = "Water"
    later.portal = (34, 8)
    assert not endgame.observation(later)


@TestScenario
def astral_requires_current_inventory_and_matching_high_altar(self):
    s = scene()
    s.status.area = "Astral Plane"
    s.status.alignment = "Lawful"
    inv = paths.step_of(library.Done("inventory", {}, [], [], [], s))
    inv.inventory = ["F - the Amulet of Yendor (being worn)"]
    look = paths.step_of(
        library.Done(
            "look", {}, [], ["There is a high altar to Tyr (lawful) here."], [], s
        )
    )
    offer = {"command": "offer", "item": "F"}
    steps = [inv, look]
    assert not endgame.offer_error(steps, [offer])
    assert endgame.offer_error(steps, [dict(offer, item="f")])
    assert endgame.offer_error(steps, [{"command": "move"}, offer])
    assert endgame.offer_error([*steps, look], [offer])
    s.status.alignment = "Chaotic"
    assert endgame.offer_error(steps, [offer])
    s.status.alignment = "Lawful"
    inv.inventory = ["F - a cheap plastic imitation of the Amulet of Yendor"]
    assert endgame.offer_error(steps, [offer])


@TestScenario
def temporary_trap_browser_remembers_exit_after_redraw(self):
    view = scene()
    view.status.area = "Air"
    browser = scene()
    browser.status.area = "Air"
    browser.rows[0] = "You feel entrapped.  (For instructions type a '?')"
    browser.rows[11] = " " * 67 + "^"
    browser.mode = screen.mode(browser.rows, browser.status)
    assert browser.mode == screen.POSITION
    game = SimpleNamespace(screen=view, keys=Mock(side_effect=[browser, view]))
    result = library.play(game, "apply", item="b", text="^")
    assert result.keys == ["a", library.ESCAPE]
    step = paths.step_of(result)
    assert endgame.observation(step) == "portal 67 11"
    assert "67, 11" in endgame.guide(view, [step], "north", ["portal 67 11"])
    step.status.area = "Fire"
    assert not endgame.observation(step)


@TestScenario
def fire_browser_inspects_before_dismissal(self):
    view = scene()
    view.status.area = "Fire"

    def overlay(top):
        frame = scene()
        frame.status.area = "Fire"
        frame.rows = [""] * 24
        frame.rows[0] = top
        frame.rows[4] = "  ^ ^ @"
        frame.mode = screen.mode(frame.rows, frame.status)
        return frame

    browser = overlay("You feel entrapped.  (For instructions type a '?')")
    game = SimpleNamespace(
        screen=view,
        keys=Mock(
            side_effect=[browser, overlay("fire trap"), overlay("magic portal"), view]
        ),
        fire_scan=lambda squares: endgame.scan_order(squares, {}, "scan west"),
    )
    result = library.play(game, "apply", item="d", text="^")
    assert result.keys == ["a", "@hhhh", "@hh", library.ESCAPE]
    clues = list(endgame.inspected(result.messages))
    assert clues == ["fire 2 4", "portal 4 4"]
    assert endgame.targets("Fire", clues) == [(4, 4)]
    assert not endgame.scan_order([(2, 4)], clues, "scan east")
    assert endgame.scan_order([(2, 4), (4, 4), (8, 1)], clues[:1], "scan east") == [
        (8, 1),
        (4, 4),
    ]


@TestScenario
def fire_crossings_retain_injured_progress(self):
    view = scene()
    view.status.area = "Fire"
    view.status.hpmax = 145
    view.status.hp = 75
    step = paths.step_of(library.Done("move", {}, ["h"], [], [], view))
    step.plane_square = (72, 16)
    entry = endgame.progress(step)
    step.status.hp = 51
    step.plane_square = (59, 13)
    assert endgame.progress(step) > entry
    assert endgame.progress(step, (61, 12)) > endgame.progress(step, (30, 8))
    step.status.hp = 4
    assert endgame.progress(step) < entry


@TestScenario
def recovery_under_cover_and_in_moving_bubbles(self):
    view = scene(glyph=".", hp=18)
    assert recovery.order(view, []) == dict(command="wait")
    view.status.hunger = "Weak"
    assert not recovery.order(view, [])
    view.status.hunger = ""
    view.status.conditions = ["Blind"]
    assert not recovery.order(view, [])
    view.status.conditions = []
    hit = SimpleNamespace(command="move", messages=["It hits!"])
    assert not recovery.order(
        view, [hit, SimpleNamespace(command="inventory", messages=[])]
    )
    view.status.hp = 50
    assert not recovery.order(view, [])
    view = scene(glyph="E", hp=14, conditions=["Lev"])
    assert not recovery.order(view, [])
    view.status.area = "Water"
    view.rows[6] = view.rows[8] = "}}    }}}"
    view.rows[7] = "}}  @E}}}"
    moves = [recovery.order(view, [], lane) for lane in range(3)]
    assert len({m["direction"] for m in moves}) == 3
    assert all(m["command"] == "move" for m in moves)
    assert moves[0]["direction"] in "hyb"
    view.rows[6] = view.rows[8] = "}}}}}}}}}"
    view.rows[7] = "}}}}@E}}}"
    assert not recovery.order(view, [])
    view.rows[6] = view.rows[8] = "}}    }}}"
    view.rows[7] = "}}  @ }}}"
    assert recovery.order(view, []) == dict(command="wait")
    view.status.area = "Fire"
    assert not recovery.order(view, [])


@TestScenario
def water_healing_preserves_small_gains_and_spaces_checkpoints(self):
    def step(hp):
        frame = scene(hp=hp, conditions=["Lev"])
        frame.status.area = "Water"
        return paths.step_of(library.Done("wait", {}, ["."], [], [], frame))

    start, better, high = step(11), step(13), step(36)
    assert recovery.gained(start.status, better.status)
    assert endgame.progress(better) > endgame.progress(start)
    assert not recovery.gained(better.status, start.status)
    player = SimpleNamespace(over=lambda: False, steps=[start, better], replay_start=0)
    assert not agent.Player.checkpoint_due(player)
    player.steps.append(high)
    assert agent.Player.checkpoint_due(player)
    player.replay_start = 2
    assert not agent.Player.checkpoint_due(player)
    high.status.conditions.append("Stun")
    assert not recovery.gained(start.status, high.status)


@TestScenario
async def recovery_rewinds_a_damaging_probe_and_yields(self):
    view = scene(glyph=".", hp=19)
    start = paths.step_of(library.Done("move", {}, [], [], [], view))
    hit = paths.step_of(library.Done("wait", {}, ["."], ["It hits!"], [], scene(hp=8)))
    player = SimpleNamespace(
        steps=[start],
        rewound=0,
        rewinds=0,
        background_actions=0,
        recovery_misses=set(),
        over=lambda: False,
        rewind=AsyncMock(return_value="restored"),
    )

    async def act(args):
        player.steps.append(hit)
        return "hit"

    player.act = act
    session = SimpleNamespace(paused=set())
    order = {"command": "wait"}
    mark = recovery.key(player.steps, order)
    assert (
        await parallel_agent.ParallelSession.recover(session, "p", player, order)
        == "restored"
    )
    assert player.rewind.await_args.args[0]["step"] == 0
    assert mark in player.recovery_misses and "p" in session.paused


@TestScenario
def water_accepts_only_bounded_damage_for_a_clearer_exit(self):
    before = scene(hp=19, glyph="E")
    after = scene(x=3, hp=16, glyph=".")
    before.status.area = after.status.area = "Water"
    move = {"command": "move", "direction": "h"}
    assert recovery.improved_cover(before, after, move)
    assert not recovery.improved_cover(before, after, {"command": "wait"})
    after.status.hp = 9
    assert not recovery.improved_cover(before, after, move)
    after.status.hp = 17
    after.rows[7] = "...@E..."
    assert not recovery.improved_cover(before, after, move)


@TestScenario
def avoid_portal_recoil_and_detect_theft(self):
    view = scene(glyph=".", x=6)
    view.status.area = "Fire"
    clues = {"portal 2 7": "scout"}
    shot = dict(command="throw", direction="l")
    assert endgame.recoil_risk(view, [shot], clues)
    assert endgame.recoil_risk(view, [dict(command="fire", direction="l")], clues)
    assert not endgame.recoil_risk(view, [dict(command="move", direction="h")], clues)
    assert not endgame.recoil_risk(view, [dict(command="throw", direction="k")], clues)
    assert endgame.recoil_risk(view, [dict(command="move", direction="k"), shot], clues)
    view.status.area = "Water"
    assert endgame.recoil_risk(view, [shot], {})
    steps = [
        SimpleNamespace(status=view.status, messages=["It steals your food ration!"]),
        SimpleNamespace(
            status=view.status, messages=["It steals the blessed Orb", "of Fate (0:2)!"]
        ),
    ]
    assert endgame.orb_theft(steps, 0) == 1
    assert endgame.orb_theft(steps, 2) is None


@TestScenario
async def water_wait_compares_net_hp_on_the_healing_tick(self):
    def step(turn, hp):
        frame = scene(hp=hp, turn=turn, conditions=["Lev"])
        frame.status.area = "Water"
        return paths.step_of(library.Done("wait", {}, ["."], ["It hits!"], [], frame))

    for final in (40, 33, 19):
        player = SimpleNamespace(
            steps=[step(20551, 36)],
            budget=5,
            rewound=0,
            rewinds=0,
            background_actions=0,
            recovery_misses=set(),
            over=lambda: False,
            game=SimpleNamespace(screen=scene()),
            recovery_lane=None,
            rewind=AsyncMock(return_value="rewound"),
        )
        frames = iter(
            [
                step(20551, 35),
                step(20552, final if final == 19 else 34),
                step(20553, final),
            ]
        )

        async def act(args):
            player.budget -= 1
            player.steps.append(next(frames))
            return "played"

        player.act = act
        session = SimpleNamespace(
            paused=set(), mode=lambda key: "autonomous", assess=Mock()
        )
        await parallel_agent.ParallelSession.recover(
            session, "p", player, {"command": "wait"}
        )
        assert player.background_actions == (2 if final == 19 else 3)
        if final < 36:
            assert player.rewind.await_args.args[0]["step"] == 0
        else:
            player.rewind.assert_not_awaited()


@TestScenario
async def water_diagonals_and_summon_undo(self):
    view = scene(glyph="E", hp=41, conditions=["Lev"])
    view.status.area = "Water"
    view.rows[6] = view.rows[8] = "}}     }}"
    view.rows[7] = "}}  @E}}}"
    for direction in "nyub":
        assert recovery.order(view, [], diagonal=direction)["direction"] == direction
    view.rows[8] = "}}}}}}}}}"
    assert recovery.order(view, [], diagonal="n")["direction"] != "n"
    before = SimpleNamespace(mode=screen.MAP, status=view.status, messages=[])
    after = SimpleNamespace(
        status=view.status, messages=['It hits! "Destroy the thief,', 'my pets!"']
    )
    player = SimpleNamespace(
        try_altar=AsyncMock(return_value=None),
        steps=[before, after],
        first=1,
        rewinds=0,
        go_back=AsyncMock(),
        result=Mock(),
    )
    await agent.Player.result_or_undo(player, 1, 0, "")
    assert player.go_back.await_args.args[0] == 0 and player.rewinds == 1
    assert recovery.summon(player.steps, 2) is None
    view.status.area = "Fire"
    assert recovery.summon(player.steps, 1) is None


@TestScenario
def hidden_wizard_kill_needs_recent_probe_and_matching_xp(self):
    def frame(turn, command, msg, exp):
        view = scene(turn=turn)
        view.status.area = "Fire"
        view.status.exp = exp
        return paths.step_of(library.Done(command, {}, [], [msg], [], view))

    probe = frame(
        20542,
        "zap",
        "Status of the Wizard of Yendor (unaligned):  Level 31  HP 42(142)",
        1282007,
    )
    hit = frame(20543, "fight", "You hit it.", 1282007)
    kill = frame(20543, "fight", "You kill it!", 1283369)
    assert not endgame.wizard_kill([hit, kill])
    kill.milestone = endgame.wizard_kill([probe, hit, kill])
    assert kill.milestone == "Probable Wizard kill on Fire"
    assert endgame.after_wizard([probe, hit, kill])
    assert not endgame.after_wizard([probe, hit, kill, probe])
    kill.status.exp -= 1
    assert not endgame.wizard_kill([probe, hit, kill])
    assert "Wizard duel" in endgame.fire_plan("duel", {"portal 10 5": "seen"})


@TestScenario
def water_trap_sightings_are_transient_and_live_air_controls_routing(self):
    view = scene(hp=85, turn=20554, conditions=["Lev"])
    view.status.area = "Water"
    view.rows[7] = "}}  @  }    }"
    step = paths.step_of(
        library.Done("apply", {}, [], ["Detected trap at (72,5)"], [], view)
    )
    clue = endgame.water_sighting(step)
    assert clue == "drift-20554 72 5"
    assert not endgame.targets("Water", [clue])
    assert not endgame.portal_target([clue])
    hint = endgame.guide(view, [step], "north", {clue: "other"})
    assert "20554, 72, 5" in hint and "Try l once" in hint and "toward (6, 7)" in hint
    view.rows[7] = "}}  @}     }"
    assert "Try l once" not in endgame.guide(view, [step], "north", {})
    view.rows[7] = "}}  @^}    }"
    assert "Glance" in endgame.guide(view, [step], "north", {})
    step.portal = (5, 7)
    assert "Move l now" in endgame.guide(view, [step], "north", {})
    step.portal = None
    view.status.conditions.append("Blind")
    assert not endgame.water_sighting(step)
    assert "Glance" not in endgame.guide(view, [step], "north", {})
    view.status.conditions.clear()
    view.status.turn += 30
    view.hero_cursor = (39, 7)
    view.rows[7] = "}" * 38 + " @  }"
    hint = endgame.guide(view, [step], "center", {clue: "old"})
    assert "Reacquire" in hint and "scout" in hint
    step.plane_square = (39, 7)
    east = endgame.progress(step)
    step.plane_square = (9, 7)
    assert east > endgame.progress(step)


@TestScenario
def astral_gate_progress_and_amulet_identity(self):
    for temple, points in endgame.TEMPLES.items():
        for a, b in zip(points, points[1:]):
            waypoint, distance = endgame.astral_route(a, temple)
            assert waypoint == b, (a, b, waypoint)
            assert distance > endgame.astral_route(b, temple)[1]
    s = scene()
    s.status.area = "Astral Plane"
    s.status.alignment = "Lawful"

    def inventory(items):
        step = paths.step_of(library.Done("inventory", {}, [], [], [], s))
        step.inventory = items
        return step

    amulet = "F - the Amulet of Yendor (being worn)"
    original = inventory([amulet])
    both = inventory(["m - the Amulet of Yendor", amulet])
    look = paths.step_of(
        library.Done(
            "look", {}, [], ["There is a high altar to Tyr (lawful) here."], [], s
        )
    )
    offer = [dict(command="offer", item="F")]
    assert endgame.offer_error([both, look], offer)
    assert not endgame.offer_error([original, both, look], offer)
    assert endgame.offer_error(
        [original, both, look], [dict(command="offer", item="m")]
    )
    assert endgame.offer_error(
        [original, inventory(["F - the Amulet of Yendor"]), both, look], offer
    )


def astral_screen(x, y, hp=85, turn=1, conditions=(), cells=None):
    board = scene(hp=hp, turn=turn, conditions=conditions)
    board.status.area = "Astral Plane"
    board.status.dlvl = 0
    board.hero_cursor = (x, y)
    marks = (cells or {}) | {(x, y): "@"}
    board.rows = ["".join(marks.get((i, j), ".") for i in range(80)) for j in range(24)]
    return board


@TestScenario
def astral_guest_takes_door_and_stops_at_altar(self):
    start = astral_screen(39, 14, 19, cells={(39, 13): "A"})
    assert endgame.astral_path(start, "center") == "k"
    frames = [
        (astral_screen(39, 14, 17, 2), "You hit the Angel!"),
        (astral_screen(39, 14, 14, 3), "You kill the Angel!"),
        (astral_screen(39, 13, 13, 4), "There is an open door here."),
    ]
    why, played = advance(start, frames, path="k", astral=True, hp_below=0.09)
    assert (why, played) == ("advance complete", ["move"] * 3), (why, played)
    assert endgame.astral_path(frames[-1][0], "center") == "kkk"
    assert endgame.astral_path(astral_screen(39, 7), "center") == ""
    assert endgame.astral_path(astral_screen(38, 14), "center") == "lk"
    assert endgame.astral_path(astral_screen(53, 11), "east") == "llllll"
    assert endgame.astral_path(astral_screen(25, 11), "west") == "hhhhhh"
    assert advance(scene(hp=19), [], astral=True, hp_below=0.05)[1] == []


@TestScenario
def astral_guest_keeps_guards(self):
    start = astral_screen(39, 14)
    sick = astral_screen(39, 14, 72, 2, ["TermIll"])
    why, played = advance(
        start, [(sick, "You feel deathly sick.")], path="kk", astral=True
    )
    assert len(played) == 1
    assert not advance(astral_screen(38, 14), [], path="u", astral=True)[1]
    assert not advance(
        astral_screen(39, 14, conditions=["Stun"]), [], path="k", astral=True
    )[1]
    frames = [(astral_screen(39, 14, 84, t), "You hit it!") for t in range(2, 14)]
    assert len(advance(start, frames, path="k", astral=True)[1]) == 12


@TestScenario
async def astral_retry_preserves_gain_and_changes_direction(self):
    session = parallel_agent.ParallelSession("codex", None, None)
    session.paused = set()
    first = astral_screen(38, 16)
    g = SimpleNamespace(screen=first, name="p", driven=lambda: True)
    player = agent.Player(
        g, [paths.step_of(library.Done("look", {}, [], [], [], first))]
    )
    player.budget = 5

    def add(board, direction):
        g.screen = board
        player.steps.append(
            paths.step_of(
                library.Done("move", {"direction": direction}, [], [], [], board)
            )
        )

    good = astral_screen(39, 15, 75, 2)

    async def push(order):
        player.budget -= 1
        if len(player.steps) == 1:
            add(good, "u")
            add(astral_screen(39, 15, 60, 3, ["TermIll"]), "k")
        return agent.text("done")

    async def rewind(order):
        assert order["step"] == 1
        player.trim_steps(order["step"])
        g.screen = good
        player.rewound += 1
        return agent.text("restored")

    player.task = AsyncMock(side_effect=push)
    player.rewind = AsyncMock(side_effect=rewind)
    await session.push_temple("p", player, "center", "ukk")
    player.rewind.assert_awaited_once()
    assert player.task.await_count == 2
    assert player.task.await_args.args[0]["path"][0] != "k"
    assert player.steps[-1].plane_square == (39, 15)


@TestScenario
def astral_cursor_restored_only_on_matching_board(self):
    original = astral_screen(39, 13, cells={(39, 12): "@"})
    step = paths.step_of(library.Done("look", {}, [], [], [], original))
    game = SimpleNamespace(screen=original, name="trial", driven=lambda: True)
    original.hero_cursor = None
    assert tasks.hero_of(original) is None
    player = agent.Player(game, [step])
    assert tasks.hero_of(original) == (39, 13)
    game.screen = astral_screen(39, 13, turn=2, cells={(39, 12): "@"})
    game.screen.hero_cursor = None
    player.restore_astral_cursor()
    assert tasks.hero_of(game.screen) is None
    assert not library.hazard(
        None, None, ["The mace welds itself to the priestess of Odin's hand!"]
    )


@TestScenario
def astral_yields_to_priest_then_holds_ray_for_dragon(self):
    start = astral_screen(39, 13, cells={(39, 12): "@"})
    prompt = (start, "Really attack the priest of Tyr? [yn] (n)")
    clear = astral_screen(39, 13)
    frames = [
        prompt,
        (clear, ""),
        (astral_screen(39, 12), ""),
        (astral_screen(39, 11, cells={(39, 10): "D"}), "The red dragon bites!"),
    ]
    why, played = advance(start, frames, path="kkk", astral=True, reserve_ray=True)
    assert played == ["move", "wait", "move", "move"], (why, played)
    assert "adjacent dragon" in why
    for board in (
        start,
        astral_screen(39, 13, hp=65),
        astral_screen(39, 13, conditions=["Blind"]),
    ):
        why, played = advance(start, [prompt, (board, "")], path="k", astral=True)
        assert played == ["move", "wait"], (why, played)
    weak = astral_screen(39, 13, hp=15)
    assert advance(weak, [(weak, prompt[1])], path="k", astral=True, hp_below=0.05)[
        1
    ] == ["move"]


@TestScenario
def blind_astral_corridor_only(self):
    start = astral_screen(25, 14, conditions=["Blind"], cells={(25, 13): " "})
    assert endgame.astral_path(start, "west").startswith("k")
    inside = astral_screen(
        25, 13, conditions=["Blind"], cells={(25, 12): " ", (26, 13): " "}
    )
    assert advance(start, [(inside, "")], path="k", astral=True)[1] == ["move"]
    assert not advance(inside, [], path="l", astral=True)[1]
    blank = astral_screen(
        17, 11, conditions=["Blind"], cells={(16, 11): " ", (15, 11): " "}
    )
    assert endgame.astral_path(blank, "west").startswith("hh")
    start.status.conditions = []
    assert not advance(start, [], path="k", astral=True)[1]


@TestScenario
def blind_hero_feels_high_altar_after_landing(self):
    first = astral_screen(9, 11, turn=100, conditions=["Blind"])
    last = astral_screen(9, 11, turn=101, conditions=["Blind"])
    first.status.alignment = last.status.alignment = "Lawful"
    inv = paths.step_of(library.Done("inventory", {}, [], [], [], first))
    inv.inventory = ["F - the Amulet of Yendor (being worn)"]
    look = paths.step_of(
        library.Done(
            "look",
            {},
            [],
            [
                "You try to feel what is lying here on the altar.",
                "There is a high altar to Tyr (lawful) here.",
            ],
            [],
            last,
        )
    )
    order = [dict(command="offer", item="F")]
    assert not endgame.offer_error([inv, look], order)
    look.messages[-1] = "There is a high altar to Odin (neutral) here."
    assert endgame.offer_error([inv, look], order)
    look.messages[-1] = "There is a high altar to Tyr (lawful) here."
    look.plane_square = (10, 11)
    assert endgame.offer_error([inv, look], order)
    look.plane_square = (9, 11)
    look.messages[0] = "But you can't reach it!"
    assert endgame.offer_error([inv, look], order)
    assert endgame.astral_score(
        paths.step_of(
            library.Done(
                "look",
                {},
                [],
                [],
                [],
                astral_screen(19, 11, 81, conditions=["Blind", "Lev"]),
            )
        ),
        "west",
    ) > endgame.astral_score(
        paths.step_of(library.Done("look", {}, [], [], [], astral_screen(18, 11, 17))),
        "west",
    )


@TestScenario
def reversible_astral_offer(self):
    """Offer blind and levitating, preserving wins and sharing confirmed mismatches."""
    board = astral_screen(9, 11, hp=41, conditions=["Blind", "Lev"])
    board.status.alignment = "Lawful"
    inv = paths.step_of(library.Done("inventory", {}, [], [], [], board))
    inv.inventory = ["F - the Amulet of Yendor (being worn)"]
    inv.id = 42
    g = SimpleNamespace(
        screen=board, name="trial", driven=lambda: True, unpublished=False
    )
    player = agent.Player(g, [inv])
    player.report_plane = Mock()

    def offer(requests, reason):
        assert requests == [dict(command="offer", item="F")]
        player.steps.append(
            paths.step_of(library.Done("offer", {}, [], [message], [], board))
        )

    player.play_commands = AsyncMock(side_effect=offer)
    player.go_back = AsyncMock(side_effect=lambda i, reason: player.steps.pop())
    asyncio.run(player.try_altar())
    player.play_commands.assert_not_called()
    g.unpublished = True
    player.inventory_dirty = False
    message = "Never mind."
    asyncio.run(player.try_altar())
    player.go_back.assert_not_called()
    player.report_plane.assert_not_called()
    message = "Odin accepts your gift, and gains dominion over Tyr..."
    asyncio.run(player.try_altar())
    player.go_back.assert_awaited_once()
    assert player.go_back.call_args.args[0] == 1
    assert player.over()
    player.report_plane.assert_called_once_with(
        "Astral Plane/0/42", "not-lawful 9 11", "trial T1"
    )
    assert not endgame.rejected(
        player.plane_clues["Astral Plane/0/42"], "chaotic", 9, 11
    )
    player = agent.Player(g, [inv])
    player.play_commands = AsyncMock(side_effect=offer)
    player.go_back = AsyncMock()
    message = "You ascend to the status of Demigoddess..."
    assert asyncio.run(player.try_altar()) == "Ascended!"
    assert player.steps[-1].won
    player.go_back.assert_not_called()


@TestScenario
async def astral_rewinds_remember_all_failed_exits(self):
    board = astral_screen(54, 11, 11)

    def step(command, direction=""):
        return paths.step_of(
            library.Done(command, {"direction": direction}, [], [], [], board)
        )

    player = agent.Player(
        SimpleNamespace(screen=board, name="test", driven=lambda: True), [step("look")]
    )
    player.budget = 5
    player.ready = 0
    for direction in ("u", "l"):
        player.steps.append(step("move", direction))
        player.trim_steps(len(player.steps) - 2)
        player.steps.append(step("inventory"))
    assert player.failed_moves() == {"u", "l"}
    assert (
        await player.act(
            dict(commands=[dict(command="move", direction="u")], reason="retry")
        )
    )["is_error"]
    assert (await player.task(dict(task="advance", path="lk", reason="retry")))[
        "is_error"
    ]
    player.steps.append(step("wait"))
    assert not player.failed_moves()
    player.trim_steps(0)
    assert player.failed_moves() == {"u", "l"}
    # A diagonal open lane beats striking the occupied direct square.
    lane = astral_screen(55, 11, cells={(56, 11): "A"})
    assert endgame.astral_path(lane, "east")[0] in "un"


@TestScenario
def astral_retry_skips_empty_door_probe(self):
    board = astral_screen(25, 14, hp=87, turn=20622, conditions=["Blind", "Lev"])

    def step(command, messages):
        return paths.step_of(
            library.Done(command, {"direction": "k"}, [], messages, [], board)
        )

    for message, blocked in (
        ("This doorway has no door.", {"k"}),
        ("The door opens.", set()),
    ):
        player = agent.Player(
            SimpleNamespace(screen=board, name="west", driven=lambda: True),
            [
                step("inventory", []),
                step("open", [message]),
                step("move", ["You hit it."]),
            ],
        )
        player.trim_steps(0)
        assert player.failed_moves() == blocked
        player.steps.append(step("open", [message]))
        assert player.failed_moves() == blocked


@TestScenario
async def reuse_probe_only_after_exact_astral_rewind(self):
    board = astral_screen(39, 14)
    start = paths.step_of(library.Done("inventory", {}, [], [], [], board))
    start.inventory = ["T - a wand of probing"]
    p = agent.Player(
        SimpleNamespace(name="trial", screen=board, driven=lambda: True), [start]
    )
    p.budget = 3
    zap = dict(command="zap", item="T", direction="k")
    p.steps.append(
        paths.step_of(
            library.Done("zap", zap, [], ["Status of Famine: HP 42."], [], board)
        )
    )
    p.trim_steps(0)
    result = await p.act(dict(commands=[zap], reason="check"))
    assert "Famine" in result["content"][0]["text"] and p.budget == 3
    p.steps.append(paths.step_of(library.Done("wait", {}, [], [], [], board)))
    assert (p.astral_origin(1), "k") not in p.probes
