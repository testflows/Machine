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

"""Evidence accounting with shared prefixes, model calls and reversals."""

import json
from pathlib import Path
import tempfile
import warnings
from types import SimpleNamespace
from unittest.mock import AsyncMock

from testflows.core import TestScenario

from actions import agent, providers
from actions.history import Journal
from actions.screen import Status
from history_report import report, decisions, pace, records


@TestScenario
def saved_tree_counts_prefix_once(self):
    with tempfile.TemporaryDirectory() as tmp:
        pool = Path(tmp) / "game.json"
        with pool.with_suffix(".steps.jsonl").open("w") as out:
            for key, parent, turn in [
                (1, 0, 200),
                (2, 1, 210),
                (3, 2, 220),
                (4, 2, 211),
            ]:
                print(
                    json.dumps(
                        dict(
                            id=key,
                            parent=parent,
                            command="move",
                            mode="map",
                            status=dict(turn=turn),
                        )
                    ),
                    file=out,
                )
        tree = report(pool)["saved_tree"]
        assert tree["terminal_paths"] == 2
        assert tree["observed_turns"] == 21


@TestScenario
def overlapping_workers_and_discarded_actions(self):
    with tempfile.TemporaryDirectory() as tmp:
        pool = Path(tmp) / "game.json"
        journal = Journal(pool)
        journal.write("branch", branch="a", run="a")
        step = SimpleNamespace(
            command="search",
            args={},
            keys=["10s"],
            entry=9,
            messages=[],
            status=Status(1, 0, 0, 10, 5, 5, 4, 1, turn=28),
            mode="dead",
            doom="",
            topics=["quest"],
            wished=[],
        )
        journal.action("a", "a", SimpleNamespace(turn=18), [step], "test")
        journal.write("rewind", branch="a", run="ar1", recovery="death")
        journal.write("intervention", note="pause")
        with Path(str(pool) + ".tries.jsonl").open("w") as out:
            for at, turns, play in [(120, 7, ""), (125, 0, journal.play)]:
                print(
                    json.dumps(
                        dict(
                            at=at,
                            wall=10,
                            turns=turns,
                            play_id=play,
                            died="",
                            rewinds=0,
                        )
                    ),
                    file=out,
                )
        data = report(pool)
        assert data["recorded_branch_attempts"] == 2
        assert data["try_and_journal_turns"] == 17
        assert data["active_wall_seconds"] == 15
        assert data["journal"]["death_recoveries"] == data["journal"]["deaths"] == 1
        assert data["journal"]["reported_tokens"] is None
        assert data["manual_interventions"][0]["note"] == "pause"


@TestScenario
async def one_usage_record_per_model_turn(self):
    with tempfile.TemporaryDirectory() as tmp:
        pool = Path(tmp) / "game.json"
        session = agent.Session("codex", None, None)
        session.journal = Journal(pool)
        session.journal.write("play", provider="codex", source="version", parallel=8)
        session.client = SimpleNamespace(
            turn=AsyncMock(
                return_value=providers.Reply(
                    "session",
                    "message",
                    "",
                    usage=dict(input=50, cached=20, output=10, reasoning=4),
                )
            )
        )
        await session.turn("batch")
        session.runner.close()
        with session.journal.file.open("ab") as out:
            out.write(b'{"event":')
        summary = report(pool)["journal"]
        assert summary["reported_tokens"] == 60
        assert summary["model_turns"] == summary["model_turns_with_usage"] == 1


@TestScenario
def brief_milestones_keep_victory_and_order(self):
    steps = [
        SimpleNamespace(
            id=i,
            status=SimpleNamespace(turn=i),
            won=i == 20,
            wished=[f"{i} potions"],
            messages=[],
            milestone="",
            reason="Find speed" if i < 20 else "",
        )
        for i in range(1, 21)
    ]
    steps[0].wished = steps[18].wished
    trace = decisions(SimpleNamespace(steps=steps))
    assert len(trace) == 8
    assert trace[0].startswith("T13 ")
    assert trace[-1].endswith("No recorded reason → Ascended")


@TestScenario
def mixed_legacy_and_journal_clocks(self):
    with tempfile.TemporaryDirectory() as tmp:
        pool = Path(tmp) / "game.json"
        Path(str(pool) + ".tries.jsonl").write_text(
            json.dumps(dict(at=120, wall=10, turns=5, died="", rewinds=0)) + "\n"
        )
        with Path(str(pool) + ".events.jsonl").open("w") as events:
            for at, event in [(115, "play"), (130, "end")]:
                print(
                    json.dumps(
                        dict(
                            event=event,
                            play="new",
                            at=at,
                            provider="codex",
                            source="test",
                        )
                    ),
                    file=events,
                )
        assert report(pool)["active_wall_seconds"] == 20


@TestScenario
def pace_includes_retries_and_idle_time_across_batches(self):
    with tempfile.TemporaryDirectory() as tmp:
        pool = Path(tmp) / "game.json"
        Path(f"{pool}.campaign.json").write_text(
            json.dumps(
                dict(root="p1", seed=2, batch=2, phase="playing", best=dict(area="D27"))
            )
        )
        with Path(f"{pool}.events.jsonl").open("w") as log:
            for key, seed, at, turns in [
                ("old", 1, 1, 700),
                ("a", 1, 100, 60),
                ("b", 2, 500, 30),
            ]:
                print(
                    json.dumps(
                        dict(event="play", play=key, seed=seed, root="p1", at=at)
                    ),
                    file=log,
                )
                print(
                    json.dumps(
                        dict(
                            event="action",
                            play=key,
                            branch="p2",
                            at=at + 10,
                            turns=turns,
                            commands=[],
                        )
                    ),
                    file=log,
                )
            log.write('{"event":')
        result = pace(pool, 700)
        assert result["campaign"]["turns_per_minute"] == 9
        assert result["last_5m"]["turns_per_minute"] == 6
        assert result["seconds_since_turn"] == 190
        assert result["saved_at_batch_start"]["area"] == "D27"

        # The same supervisor arguments can be reused before a new worker writes.
        state = Path(f"{pool}.campaign.json")
        state.write_text(
            json.dumps(dict(root="p1", seed=2, batch=1, phase="playing", started=800))
        )
        assert "campaign" not in pace(pool, 801)


@TestScenario
def recover_complete_event_after_truncated_append(self):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "game.events.jsonl"
        event = dict(event="tool", play="a", at=10, name="move")
        path.write_text('{"event":"action","t' + json.dumps(event) + "\n")
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter("always")
            assert list(records(path)) == [event]
            assert len(seen) == 1 and "truncated event" in str(seen[0].message)


@TestScenario
def pace_counts_durable_sanctum_advances_by_selection(self):
    with tempfile.TemporaryDirectory() as tmp:
        pool = Path(tmp) / "sample.json"
        Path(f"{pool}.campaign.json").write_text(
            json.dumps(dict(root="root", batch=1, seed=7, phase="playing"))
        )
        events = [dict(event="play", play="a", root="root", seed=7, at=100)]
        for n in range(3):
            events.append(
                dict(
                    event="selection",
                    play="a",
                    branch=f"p{n}",
                    sanctum=6,
                    exploratory=bool(n),
                    experiment={"parent": "p1"} if n == 2 else None,
                    at=101,
                )
            )
        Path(f"{pool}.events.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in events)
        )
        with Path(f"{pool}.milestones.jsonl").open("w") as log:
            for n, stage in enumerate(("courtyard passage", "courtyard")):
                print(
                    json.dumps(
                        dict(at=110, worker=f"p{n}", milestone=f"Sanctum {stage}")
                    ),
                    file=log,
                )
        result = pace(pool, 130)
        assert result["selection"]["experiment"]["tries"] == 1
        assert result["selection"]["ranked"]["advanced_in_sanctum"] == 0
        assert result["selection"]["exploratory"]["advanced_in_sanctum"] == 1
        assert result["sanctum_milestones"]["Sanctum courtyard"] == 1


@TestScenario
def pace_separates_fortress_turns_from_new_saved_doors(self):
    with tempfile.TemporaryDirectory() as tmp:
        pool = Path(tmp) / "game.json"
        Path(f"{pool}.campaign.json").write_text(
            json.dumps(dict(root="p1", seed=1, batch=1, phase="playing"))
        )
        events = [
            dict(event="play", play="a", seed=1, root="p1", at=100),
            dict(event="action", play="a", branch="p2", at=110, turns=10, commands=[]),
            dict(
                event="action",
                play="a",
                branch="p3",
                at=510,
                turns=40,
                lair_turns=7,
                commands=[],
            ),
        ]
        Path(f"{pool}.events.jsonl").write_text(
            "".join(json.dumps(e) + "\n" for e in events)
        )
        Path(f"{pool}.milestones.jsonl").write_text(
            "".join(
                json.dumps(dict(worker="p3", at=t, milestone=f"Asmodeus route {n}"))
                + "\n"
                for t, n in [(110, 2), (510, 2), (550, 3), (580, 3)]
            )
        )
        result = pace(pool, 700)
        assert result["campaign"]["unclassified_turns"] == 10
        assert result["last_5m"]["lair_turns"] == 7
        assert result["last_5m"]["turns"] == 40
        assert result["last_5m"]["new_lair_stages"] == [3]
        assert result["best_saved_asmodeus_stage"] == 3
