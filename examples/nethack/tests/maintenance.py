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

"""Pool maintenance with temporary files and simulated Machine runs."""

import csv
import gzip
import json
from pathlib import Path
import re
import shlex
import sys
import tempfile
from unittest.mock import Mock

from testflows.connect import Shell
from testflows.core import TestScenario

from actions import paths
import manage_paths


def sample_pool():
    step = paths.Step("move", {}, ["h"], 1, "map")
    return paths.Paths(
        root="game/start1",
        paths=[paths.Path("p7", "game/live", [step])],
        starts=[paths.Start(f"game/start{i}", i, 1, [step]) for i in (1, 2)],
        dead=[paths.Path("p8", "game/lost", [step])],
    )


def branch(name, state="stopped"):
    run = Mock()
    run.name, run.id = "game/" + name, "id-" + name
    run.state.return_value.state = state
    run.delete.return_value = [run]
    return run


@TestScenario
def invalid_maintenance_flags_do_not_change_the_pool(self):
    """Reject a misleading dry run before any edit or Machine connection."""
    with tempfile.TemporaryDirectory() as folder, Shell() as shell:
        filename = Path(folder) / "pool.json"
        sample_pool().save(str(filename))
        before = filename.read_bytes()
        for args in [
            "paths delete p7 --dry-run",
            "paths clean --dry-run",
            "paths delete p7 --delete-run id-lost",
            "paths prune --dry-run --delete-run id-lost",
            "paths prune --keep-starts -1",
            "play --dry-run",
        ]:
            cmd = [sys.executable, "run.py", *args.split(), "--paths-file", str(filename)]
            result = shell(shlex.join(cmd), timeout=15, total=40)
            assert result.exitcode != 0, args
            assert any(flag in result.output for flag in args.split() if flag.startswith("--"))
            assert filename.read_bytes() == before
        cmd = [sys.executable, "run.py", "paths", "progress", "p7", "--paths-file", str(filename)]
        result = shell(shlex.join(cmd), timeout=15, total=40)
        assert result.exitcode == 0, result.output[-500:]
        assert Path(str(filename) + ".exports/p7.progress.jsonl").is_file()


@TestScenario
def prune_excludes_siblings_and_retained_runs(self):
    pool = sample_pool()
    client = Mock()
    runs = [branch(name) for name in ("start1", "start2", "live", "lost", "other")]
    client.runs.get.return_value.branches.return_value = runs
    with tempfile.TemporaryDirectory() as folder:
        filename = Path(folder) / "pool.json"

        def selected(keep=1, dead=False):
            return manage_paths.prune_candidates(client, pool, filename, keep, dead)

        assert selected() == [runs[1]]
        assert selected(keep=0, dead=True) == [runs[1], runs[3]]
        assert selected(keep=2) == []
        runs[4].state.assert_not_called()
        runs[4].delete.assert_not_called()
        for run in runs:
            assert all(c.kwargs == {"dry_run": True} for c in run.delete.call_args_list)
        runs[1].delete.return_value = [runs[1], runs[4]]
        assert selected() == []
        runs[1].delete.return_value = [runs[1]]
        for state in ("running", "died", "paused"):
            runs[1].state.return_value.state = state
            assert selected() == []
        runs[1].state.return_value.state = "stopped"
        Path(str(filename) + ".pins.json").write_text('[{"run":"game/lost"}]')
        Path(str(filename) + ".recovery.json").write_text(
            '{"run":"game/start2","parent_run":"game/start1"}'
        )
        assert selected(keep=0, dead=True) == []


@TestScenario
def prune_requires_current_full_id(self):
    """Preview is inert and only the confirmed stopped leaf is removed."""
    client, lost = Mock(), branch("lost")
    client.runs.get.return_value.branches.return_value = [lost, branch("other")]
    with tempfile.TemporaryDirectory() as folder:
        filename = str(Path(folder) / "pool.json")
        sample_pool().save(filename)
        self.context.client = client
        manage_paths.prune_runs(filename=filename, keep_starts=1, dead=True, delete_run=None)
        assert paths.Paths.load(filename).dead
        lost.delete.assert_called_once_with(dry_run=True)
        manage_paths.prune_runs(filename=filename, keep_starts=1, dead=True, delete_run=lost.id)
        lost.delete.assert_called_with(recursive=False, stop=False)
        saved = paths.Paths.load(filename)
        assert not saved.dead and saved.get("p7").run == "game/live"


@TestScenario
def winning_path(self):
    """Check the retained command sequence and both offline recordings."""
    folder = Path(__file__).resolve().parents[1] / "ascension"
    with (folder / "p30431.tsv").open(newline="") as trace:
        rows = csv.DictReader(trace, delimiter="\t", quoting=csv.QUOTE_NONE)
        for step, row in enumerate(rows, 1):
            assert int(row["step"]) == step
            assert isinstance(json.loads(row["keys"]), list)
            if step == 1:
                assert row["command"] == "begin"
        assert step == 16639 and row["command"] == "offer"
        assert row["location"] == "Astral Plane" and row["turn"] == "20675"

    line = re.compile(r"\x1b\[(?:[1-9]|1[0-9]|2[0-4]);1H\x1b\[2K[ -~]{0,80}")
    for name, duration in (("full", 620.208), ("highlights", 84.75)):
        with gzip.open(folder / f"{name}.cast.gz", "rt") as cast:
            header = json.loads(next(cast))
            assert (header["version"], header["width"], header["height"]) == (2, 80, 24)
            previous = 0
            markers = []
            won = False
            for time, kind, data in map(json.loads, cast):
                assert previous <= time <= duration
                previous = time
                if kind == "m":
                    assert data.isprintable()
                    markers.append(data)
                else:
                    assert kind == "o"
                    assert not line.sub("", data) or data == "\r\n"
                    won |= "You ascend to the status of Demigoddess" in data
            assert previous == duration and won
            assert len(markers) == 19 and markers[-1] == "Ascension"
