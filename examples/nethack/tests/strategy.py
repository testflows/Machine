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

"""Offline regression checks for ascension, inventory, and branch-local scoring."""

import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from testflows.core import TestScenario

from actions import agent, kit, library, paths, screen, source, strategy, tasks
from actions.parallel_agent import BranchWatch


def view(message="", mode=screen.MAP, page=0, pages=0, rows=None):
    return screen.Screen(
        rows or [message] + [""] * 23,
        1,
        1,
        mode,
        message,
        screen.Status(17, 50, 83, 83, 17, 17, 8, 8, st="17"),
        page=page,
        pages=pages,
    )


def done(command="search", message="", windows=None, mode=screen.MAP):
    return library.Done(command, {}, [], [message], windows or [], view(message, mode))


@TestScenario
def depth_gate_matches_score(self):
    for ac, limit in [(4, 13), (3, 15)]:
        d = done()
        d.screen.status.ac = ac
        d.screen.status.xl = 9
        d.screen.status.dlvl = 14
        steps = paths.extend([], d)
        assert steps[-1].progress.ready == min(14, limit)
        assert kit.prepare(steps) == (14 >= limit)


@TestScenario
def legacy_map_after_victory(self):
    steps = paths.extend(
        [], done("offer", "You ascend to the status of Demigoddess...")
    )
    game = SimpleNamespace(name="p1", screen=view(), driven=lambda: True)
    assert agent.Player(game, steps).over()


@TestScenario
def inventory_pages(self):
    first = ["a - a shield of reflection (being worn)", "(1 of 2)"]
    last = ["b - an uncursed gray dragon scale mail", "(2 of 2)"]
    assert kit.inventory([first]) is None
    frames = iter(
        [
            view("", screen.MENU, 1, 2, first),
            view("", screen.MENU, 2, 2, last),
            view(),
        ]
    )
    game = SimpleNamespace(screen=view(), keys=lambda key: next(frames))
    played = library.play(game, "inventory")
    assert played.keys == ["i", " ", library.ESCAPE]
    steps = paths.extend([], played)
    assert steps[-1].progress.defenses == 1
    assert "magic resistance" in kit.evidence(steps[-1].inventory)[1]
    assert kit.prepare(steps)
    assert kit.latest(steps[:-1]) == (None, None)


@TestScenario
def branch_changes_and_rescore(self):
    base = paths.extend([], done())
    windows = [
        [
            "a - a shield of reflection (being worn)",
            "b - a cloak of magic resistance (being worn)",
            "c - the Bell of Opening",
            "(end)",
        ]
    ]
    first = paths.extend(base, done("inventory", windows=windows))
    assert first[-1].progress.ritual == 1
    assert first[-1].progress.defenses == 2
    assert base[-1].progress.defenses == 0
    later = paths.extend(first, done())
    assert later[-1].progress == paths.progress(later)
    later = paths.extend(later, done("inventory", windows=[["c - a towel", "(end)"]]))
    assert later[-1].progress.defenses == 0
    assert later[-1].progress.ritual == 0
    assert first[-1].progress.defenses == 2


@TestScenario
def quest_pickup_before_identification(self):
    items = ["Q - a glass orb named The Orb of Fate", "R - a silver bell"]
    assert kit.evidence(items)[1] == {"Orb of Fate", "Bell of Opening"}
    steps = paths.extend([], done("inventory", windows=[items + ["(end)"]]))
    assert steps[-1].progress.ritual == 1
    assert "Bell of Opening" not in kit.evidence(["R - a bell called silver bell"])[1]


@TestScenario
def endgame_status(self):
    for area in ("Home 3", "End Game", "Astral Plane", "Fort Ludios"):
        row = f"{area} $:30 HP:97(100) Pw:23(42) AC:-10 Xp:15/200000 T:40000"
        s = screen.status([row])
        assert s.area == area
        assert s.turn == 40000
        assert screen.mode([row], s) == screen.MAP


@TestScenario
def abbreviated_tty_conditions(self):
    line = "Astral Plane $:49 HP:106(145) Pw:33(38) AC:-14 Xp:18/1284936 T:20630"
    for tags, expected in (
        ("Bl St Lv", ["Blind", "Stun", "Lev"]),
        ("Ill Bl St", ["TermIll", "Blind", "Stun"]),
        ("Ston Slim Stngl", ["Stone", "Slime", "Strngl"]),
        ("Strs Poi Cf", ["FoodPois", "Conf", "Stressed"]),
        ("Blind Lev", ["Blind", "Lev"]),
    ):
        assert screen.status([line + " " + tags]).conditions == expected


@TestScenario
def winner_survives_save_and_load(self):
    steps = paths.extend([], done())
    message = "You ascend to the status of Demigoddess..."
    mode = screen.mode([message + "--More--"], None)
    won = paths.extend(steps, done("offer", message, mode=mode))
    assert won[-1].won
    assert not won[-1].dead
    assert paths.step_of(done("move", "You die...", mode=screen.DEAD)).dead
    assert not paths.step_of(done("up", "You ascend the stairs.")).won
    pool = paths.Paths(
        paths=[paths.Path("p1", "game", steps), paths.Path("p2", "game2", won)]
    )
    with tempfile.TemporaryDirectory() as folder:
        file = folder + "/pool.json"
        pool.save(file)
        saved = paths.Paths.load(file)
        assert saved.winner().id == "p2"
        assert saved.best().id == "p2"


@TestScenario
def recovery_keeps_new_progress_above_the_fork_floor(self):
    steps = paths.extend([], done())
    for i in range(10):
        d = done()
        d.screen.status.exp = 100 + i
        if i >= 5:
            d.screen.status.hp = 1
        steps = paths.extend(steps, d)
    steps = paths.extend(steps, done("move", "You die...", mode=screen.DEAD))
    assert agent.recovery_step(steps, 1, 0) == 5
    assert agent.recovery_step(steps, 10, 9) == 9


@TestScenario
def kit_avoids_duplicate_wishes_and_fakes(self):
    silver = "o - a +0 polished silver shield"
    assert "reflection" not in kit.evidence([silver])[0]
    assert "reflection" in kit.evidence([silver + " (being worn)"])[0]
    shield = ["o - a +0 shield of reflection (being worn)"]
    assert "gray dragon scale mail" in kit.wish(shield, [])
    assert "speed boots" in kit.wish(shield, [library.KIT[0]])
    assert (
        "Amulet of Yendor"
        not in kit.evidence(["s - a cheap plastic imitation of the Amulet of Yendor"])[
            1
        ]
    )
    assert (
        "magic resistance"
        not in kit.evidence(["s - a dagger named cloak of magic resistance"])[0]
    )
    assert kit.returning(
        paths.extend(
            [], done("inventory", windows=[["x - the Amulet of Yendor", "(end)"]])
        )
    )


@TestScenario
def strategy_topics_resolve(self):
    topics = strategy.load()
    for _, _, names in strategy.SITUATIONS:
        for name in names:
            assert name in list(topics)
    assert "ascension-kit" in strategy.topics(view())


@TestScenario
def stall_reset_after_rewind(self):
    p = SimpleNamespace(
        game=SimpleNamespace(name="p1", screen=view()),
        steps=paths.extend([], done()),
        last_stop="",
    )
    watch = BranchWatch(p)
    p.last_stop = "the map did not change in 10 commands"
    watch.update()
    watch.update()
    assert "STALLED" in watch.report()
    p.game.name = "p1r"
    p.last_stop = ""
    watch.update()
    assert "STALLED" not in watch.report()


def endgame_screen(area, message=""):
    row = f"{area} $:30 HP:97(100) Pw:23(42) AC:-10 Xp:15/200000 T:40000"
    return screen.read(
        SimpleNamespace(
            rows=[message] + [""] * 22 + [row], entry_id=1, last_update_entry_id=1
        )
    )


class ScriptedEndgame:
    """Use the driver's task loop with scripted NetHack terminal replies."""

    name = "endgame"

    def __init__(self):
        self.screen = endgame_screen("Dlvl:1")
        self.wished = []
        self.script = []

    def driven(self):
        return True

    def task(self, request):
        played = []
        stopped, count = tasks.run(self, request, played.append)
        return played, dict(stopped=stopped, played=count, error="")

    def keys(self, keys):
        expected, result = self.script.pop(0)
        assert keys == expected, (keys, expected)
        self.screen = result
        return result


CLIMB = "Beware, there will be no return!  Still climb? [yn] (n)"


@TestScenario
async def final_climb_is_explicit_and_branch_local(self):
    game = ScriptedEndgame()
    game.script = [("<", endgame_screen("Dlvl:1", CLIMB)), ("n", game.screen)]
    game.task(dict(task="act", commands=[dict(command="up", yes=True)]))
    assert not game.script
    held = done("inventory", windows=[["a - the Amulet of Yendor", "(end)"]])
    for steps in (
        paths.extend([], done()),
        paths.extend(
            [],
            done(
                "inventory",
                windows=[
                    ["a - a cheap plastic imitation of the Amulet of Yendor", "(end)"]
                ],
            ),
        ),
        paths.extend(paths.extend([], held), done("drop")),
    ):
        player = agent.Player(game, steps)
        player.budget = 1
        result = await player.act(
            dict(
                reason="ascend",
                commands=[dict(command="up", yes=True, enter_planes=True)],
            )
        )
        assert result["is_error"]
        assert player.budget == 1


@TestScenario
async def scripted_planes_to_offering(self):
    game = ScriptedEndgame()
    held = done("inventory", windows=[["a - the Amulet of Yendor", "(end)"]])
    held.screen = game.screen
    player = agent.Player(game, paths.extend([], held))
    player.budget = 8
    game.script = [
        ("<", endgame_screen("Dlvl:1", CLIMB)),
        ("y", endgame_screen("Earth")),
    ]
    await player.act(
        dict(reason="Enter the Planes", commands=[dict(command="up", yes=True)])
    )
    assert player.steps[-1].status.area == "Earth"
    for area in ("Air", "Fire", "Water", "Astral Plane"):
        game.script.append(("l", endgame_screen(area)))
        await player.act(
            dict(
                reason="Enter the portal",
                commands=[dict(command="move", direction="l")],
            )
        )
        assert player.steps[-1].status.area == area
    rejected = await player.act(
        dict(reason="Unverified altar", commands=[dict(command="offer", item="a")])
    )
    assert rejected["is_error"]
    held.screen = game.screen
    player.record([held], "Recheck inventory")
    altar = endgame_screen(
        "Astral Plane", "There is a high altar to Tyr (lawful) here."
    )
    altar.status.alignment = "Lawful"
    game.script.append((":", altar))
    await player.act(dict(reason="Check high altar", commands=[dict(command="look")]))
    game.script.extend(
        [
            (
                "#offer\r",
                endgame_screen(
                    "Astral Plane", "There is a corpse here; sacrifice it? [ynq] (n)"
                ),
            ),
            (
                "n",
                endgame_screen(
                    "Astral Plane", "What do you want to sacrifice? [a or ?*]"
                ),
            ),
            (
                "a",
                endgame_screen(
                    "Astral Plane", "You ascend to the status of Demigoddess...--More--"
                ),
            ),
        ]
    )
    await player.act(
        dict(
            reason="Offer the Amulet at the aligned high altar",
            commands=[dict(command="offer", item="a")],
        )
    )
    assert not game.script and player.steps[-1].won
    assert not player.steps[-1].dead and player.undone == 0


@TestScenario
async def equipped_quest_return_allows_one_cautious_descent(self):
    items = [
        "a - the blessed Orb of Fate",
        "b - a silver bell",
        "c - a shield of reflection (being worn)",
        "d - gray dragon scale mail (being worn)",
        "e - a ring of levitation",
    ]
    held = done("inventory", windows=[items + ["(end)"]])
    held.screen = endgame_screen("Dlvl:21")
    steps = paths.extend([], held)
    assert not kit.prepare(steps)
    for missing in items:
        steps[-1].inventory = [x for x in items if x != missing]
        assert kit.prepare(steps)
    steps[-1].inventory = items
    status = steps[-1].status
    status.hp = 30
    assert kit.prepare(steps)
    status.hp = 97
    game = ScriptedEndgame()
    game.screen = held.screen
    requests = []

    def run(request):
        requests.append(request)
        return [], dict(stopped="nothing to do", played=0, error="")

    game.task = run
    player = agent.Player(game, steps)
    player.budget = 3
    await player.task(
        dict(reason="Take one stair", task="descend", style="aggressive", limit=20)
    )
    assert requests[-1]["style"] == "cautious" and requests[-1]["until"] == ["level"]
    assert requests[-1]["hp_below"] >= 0.75
    await player.task(
        dict(reason="Search this floor", task="explore", style="adventurous", limit=20)
    )
    assert requests[-1]["descend"] is False
    steps[-1].inventory = items + ["f - the Amulet of Yendor"]
    result = await player.task(dict(reason="Go deeper", task="descend", limit=20))
    assert result["is_error"] and len(requests) == 2


@TestScenario
def object_rules_follow_game_messages(self):
    for message, topic in [
        ("This door is locked.", "doors-and-digging-tools"),
        ("You continue chopping at the door.", "doors-and-digging-tools"),
        (
            "You cannot take off your gauntlets to remove the ring.",
            "equipment-obstructions",
        ),
        ("You feel a malignant aura surround you.", "equipment-obstructions"),
        ("A mysterious force momentarily surrounds you...", "amulet-movement"),
        ("The Amulet of Yendor feels very warm.", "portal-detectors"),
        ("You wrest one last charge from the worn-out wand.", "wands"),
    ]:
        assert topic in strategy.topics(view(), [message])
        assert "Source:NetHack_3.6.7/src/" in strategy.load()[topic]


@TestScenario
def lookup_behavior_by_object_name(self):
    topics = strategy.load()
    for name, topic in strategy.OBJECT_TOPICS.items():
        assert strategy.lookup(topics, name) == topics[topic]
    assert "after interruptions" in strategy.lookup(topics, "Pick axe")
    assert "one or two selections" in strategy.lookup(topics, "ring of levitation")
    assert "Recharging again explodes" in strategy.lookup(topics, "wand of wishing")
    assert strategy.lookup(topics, "magic portal") == topics["portal-detectors"]
    assert strategy.lookup(topics, "unknown wand") is None


@TestScenario
async def read_only_source_is_shared_by_both_providers(self):
    files = {"src/example.c": ["rule"] * 40 + ["door state"] * 25}
    with patch.object(source, "files", return_value=files):
        assert len(source.lookup(query="door").splitlines()) == 12
        assert "41: door state" in source.lookup(file="src/example.c", line=41)
        assert "Unknown game file" in source.lookup(file="../README.md", line=1)
        assert "Choose a line" in source.lookup(file="src/example.c", line=400)
        for provider in ("codex", "claude"):
            session = agent.Session(provider, None, None)
            try:
                session.driven = True
                assert "source" in [t["name"] for t in session.instructions()[1]]
                result = await agent.Player.source(None, dict(query="DOOR"))
                assert "src/example.c:41" in result["content"][0]["text"]
            finally:
                session.runner.close()
    with patch.object(source, "files", side_effect=ValueError("checksum")):
        assert "unavailable" in source.lookup(query="door")


@TestScenario
def track_spent_wands_on_the_current_timeline(self):
    def inventory(item):
        return SimpleNamespace(inventory=[f"j - {item}"], messages=[])

    wand = inventory("a wand of digging")
    dry = SimpleNamespace(
        inventory=None,
        command="zap",
        args={"item": "j"},
        keys=["z", "j"],
        messages=["Nothing happens.  The warhorse misses!"],
    )
    assert kit.spent_wands([wand, dry, wand]) == {"j": "a wand of digging"}
    assert not kit.spent_wands([wand])
    assert not kit.spent_wands([wand, dry, inventory("a wand of death")])
    assert not kit.spent_wands([wand, dry, inventory("a wand of digging (1:4)")])
    assert kit.spent_wands([inventory("a wand of digging (0:0)")])
    dry.keys.extend(["\r", " "])
    assert kit.spent_wands([wand, dry]) == {"j": "a wand of digging"}
    dry.keys[2:] = ["h"]
    assert not kit.spent_wands([wand, dry])
    assert tasks.SUPPLY.search("Things that are here:")
    assert tasks.SUPPLY.search("You see here a wand of digging.")
    assert not tasks.SUPPLY.search("You see here a kobold corpse.")


@TestScenario
def multiple_item_prompts_and_floor_food(self):
    for name, verb, target in [
        ("read", "read", "charge"),
        ("apply", "use or apply", "grease"),
        ("dip", "dip", "dip the long sword into"),
    ]:
        frames = iter(
            [
                view(f"What do you want to {verb}? [a or ?*]", screen.ITEM),
                view(f"What do you want to {target}? [b or ?*]", screen.ITEM),
                view(),
            ]
        )
        game = SimpleNamespace(screen=view(), keys=lambda key: next(frames))
        result = library.run_request(
            game, dict(command=name, item="a", target_item="b")
        )
        assert result.keys[1:] == ["a", "b"] and result.args["target_item"] == "b"
    frames = iter(
        [
            view("There is a kobold corpse here; eat it? [ynq] (n)", screen.YN),
            view("What do you want to eat? [f or ?*]", screen.ITEM),
            view(),
        ]
    )
    game = SimpleNamespace(screen=view(), keys=lambda key: next(frames))
    assert library.play(game, "eat", item="f", yn_default="y").keys == ["e", "n", "f"]


@TestScenario
def skill_menu_uses_visible_choice_and_floor_list_keeps_supplies(self):
    rows = [
        " Pick a skill to advance:",
        "    #  dagger [Expert]",
        " f -   long sword         [Skilled]",
        " (1 of 2)",
    ]
    panel = view("", screen.MENU, 1, 2, rows)
    panel.menu, panel.page, panel.pages = screen.menu(rows)
    frames = iter([panel, view("You are now most skilled in long sword.")])
    game = SimpleNamespace(screen=view(), keys=lambda key: next(frames))
    played = library.play(game, "enhance", menu="long sword")
    assert played.keys == ["#enhance\r", "f"]
    rows = [
        "  Things that are here:",
        "| a wand of digging",
        "| a food ration",
        "  --More--",
        "  old map",
    ]
    frames = iter([view(rows[0], screen.MORE, rows=rows), view()])
    game = SimpleNamespace(screen=view(), keys=lambda key: next(frames))
    played = library.play(game, "look")
    assert played.messages[1:] == ["a wand of digging", "a food ration"]


@TestScenario
def teleport_selection_and_return_wish(self):
    frames = iter(
        [view("Where do you want to be teleported?", screen.POSITION), view()]
    )
    game = SimpleNamespace(screen=view(), keys=lambda key: next(frames))
    assert library.play(game, "teleport", position="<").keys == [
        "\x14",
        "<" + library.PICK,
    ]
    gear = [
        "a - a shield of reflection (being worn)",
        "b - gray dragon scale mail (being worn)",
        "c - speed boots (being worn)",
        "F - the Amulet of Yendor",
    ]
    status = endgame_screen("Dlvl:29").status
    wish = kit.wish(gear, [], status)
    assert wish == "blessed wand of teleportation"
    assert kit.wish(gear, [wish], status) != wish
