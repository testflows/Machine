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

"""List, show and delete the paths of the pool.

run.py paths list               every path, best first, then the dead
run.py paths show p7            the steps of a path
run.py paths screen p7          the screen at the end of a path
run.py paths screen p7 --step 12
run.py paths progress p7        the score's parts at each step
run.py paths record p7          p7.frames.jsonl and p7.cast, from its runs
run.py paths delete p7 p9       remove paths from the pool
run.py paths clean              keep the best paths of each level
run.py paths best               the best path
run.py paths prune              preview unused starts in this pool
"""

import fcntl
import json
import os
import re

import msgspec
import testflows.machine.v1 as machine

from testflows.core import *

import actions.paths as paths
import actions.strategy as strategy
from actions.game import SOURCE

# A recording plays at the machine's clock; a wait longer than this, such as
# the boot before the game's first byte, plays as this many seconds.
IDLE_TIME_LIMIT = 2.0
NANOSECONDS = 10**9


PROGRESS_PARTS = tuple(name for name, _ in paths.PARTS)


def status_state(status):
    """The game state the progress comes from, as one cell."""
    if status is None:
        return "-"
    state = (
        f"Dlvl {status.dlvl} HP {status.hp}/{status.hpmax} AC {status.ac}"
        f" ${status.gold} T {status.turn}"
    )
    return " ".join([state, status.hunger] + status.conditions).strip()


def status_text(status):
    if status is None:
        return "-"
    hunger = f" {status.hunger}" if status.hunger else ""
    return (
        f"Dlvl {status.dlvl} XL {status.xl} HP {status.hp}/{status.hpmax}"
        f" T {status.turn}{hunger}"
    )


def table(rows, header):
    widths = [max(len(str(v)) for v in column) for column in zip(header, *rows)]
    lines = [
        "  ".join(str(v).ljust(w) for v, w in zip(row, widths))
        for row in [header] + rows
    ]
    return "\n".join(line.rstrip() for line in lines)


def path_row(path, state):
    return [
        path.id,
        state,
        path.run,
        len(path.steps),
        path.score,
        status_text(path.status),
        path.parent or "-",
    ]


@TestStep(When)
def list_paths(self):
    """Every path, best first, then the dead."""
    pool = self.context.pool
    pool.sort()
    rows = [path_row(p, "alive") for p in pool.paths]
    rows += [path_row(p, "dead") for p in pool.dead]
    header = ["PATH", "STATE", "RUN", "STEPS", "SCORE", "STATUS", "PARENT"]
    starts = [
        [start.run, start.seed, start.progress.score, str(start.progress)]
        for start in pool.starts
    ]
    message(
        f"game {pool.root} from #{pool.start}\n"
        + table(starts, ["START", "SEED", "SCORE", "PROGRESS"])
        + "\n\n"
        + table(rows, header)
    )


@TestStep(When)
def show_path(self, id):
    """The steps of a path."""
    path = self.context.pool.get(id)
    rows = []
    for number, step in enumerate(path.steps, start=1):
        args = " ".join(f"{k}={v}" for k, v in step.args.items())
        rows.append(
            [
                number,
                step.point,
                f"{step.command} {args}".strip(),
                repr("".join(step.keys)),
                status_text(step.status),
                " ".join(step.topics) or "-",
                " | ".join(step.messages)[:80],
            ]
        )
    header = ["STEP", "ENTRY", "COMMAND", "KEYS", "STATUS", "STRATEGY", "MESSAGES"]
    message(f"{path.id} on {path.run}, score {path.score}\n" + table(rows, header))


@TestStep(When)
def show_strategy(self, names):
    """The situations and their topics, or the text of the topics named."""
    topics = strategy.load()
    if not names:
        rows = [[situation, " ".join(t)] for situation, _, t in strategy.SITUATIONS]
        message(
            table(rows, ["SITUATION", "TOPICS"]) + "\n\ntopics: " + " ".join(topics)
        )
        return
    for name in names:
        if name not in topics:
            fail(f"no topic {name}; the topics are {' '.join(topics)}")
        message(topics[name])


@TestStep(When)
def show_screen(self, id, step=None):
    """The screen at a step of a path, read from its run."""
    path = self.context.pool.get(id)
    at = path.steps[(step or len(path.steps)) - 1]
    run = self.context.client.runs.get(path.run)
    found = run.output.screen(source=SOURCE, at=at.point)
    message(f"{path.id} step {step or len(path.steps)} at {at.point}\n{found.text}")


def changes(before, now):
    """The parts of the progress a step changed."""
    return [
        f"{name} {getattr(before, name)}->{getattr(now, name)}"
        for name in PROGRESS_PARTS
        if getattr(before, name) != getattr(now, name)
    ]


def export_file(filename, path_id, suffix):
    """Keep reports beside the pool, including when run from another directory."""
    if not re.fullmatch(r"p[0-9]+", path_id):
        raise ValueError("Expected a path ID such as p7")
    folder = os.path.abspath(filename) + ".exports"
    os.makedirs(folder, mode=0o700, exist_ok=True)
    return os.path.join(folder, f"{path_id}.{suffix}")


@TestStep(When)
def show_progress(self, id):
    """The progress at each step of a path: its score, the parts of the
    score, the game state they come from, and what the step changed. The
    same is written to <id>.progress.jsonl, a JSON object a line."""
    path = self.context.pool.get(id)
    rows, before = [], paths.Progress()
    filename = export_file(self.context.paths_file, path.id, "progress.jsonl")
    with open(filename, "w") as f:
        for number, step in enumerate(path.steps, start=1):
            now, status = step.progress, step.status
            changed = changes(before, now)
            f.write(
                json.dumps(
                    {
                        "step": number,
                        "entry": step.entry,
                        "command": step.command,
                        "score": step.score,
                        "progress": msgspec.to_builtins(now),
                        "changed": changed,
                        "state": msgspec.to_builtins(status),
                        "mode": step.mode,
                    }
                )
                + "\n"
            )
            rows.append(
                [number, step.point, step.command, step.score]
                + [getattr(now, name) for name in PROGRESS_PARTS]
                + [
                    status_state(status),
                    ", ".join(changed) + (" DEAD" if step.dead else ""),
                ]
            )
            before = now
    header = (
        ["STEP", "ENTRY", "COMMAND", "SCORE"]
        + [name.upper() for name in PROGRESS_PARTS]
        + ["STATE", "CHANGED"]
    )
    best = max(range(len(path.steps)), key=lambda i: path.steps[i].score) + 1
    message(
        f"{path.id} on {path.run}: score {path.score}, best {path.steps[best - 1].score}"
        f" at step {best}, written to {filename}\n" + table(rows, header)
    )


class Times:
    """The machine time of each entry of a run, read once each."""

    def __init__(self, run):
        self.run = run
        self.times = {}

    def __call__(self, entry):
        if entry not in self.times:
            self.times[entry] = self.run.place(f"#{entry}").point.vtime
        return self.times[entry]


@TestStep(When)
def record_frames(self, id, filename):
    """Write the screen at each step of a path, a JSON object a line, with
    the step's command, keys, messages and status."""
    path = self.context.pool.get(id)
    run = self.context.client.runs.get(path.run)
    with open(filename, "w") as f:
        for number, step in enumerate(path.steps, start=1):
            found = run.output.screen(source=SOURCE, at=step.point)
            frame = {
                "step": number,
                "entry": step.entry,
                "command": step.command,
                "args": step.args,
                "keys": step.keys,
                "messages": step.messages,
                "status": msgspec.to_builtins(step.status),
                "score": step.score,
                "progress": msgspec.to_builtins(step.progress),
                "rows": [row.rstrip() for row in found.rows],
            }
            f.write(json.dumps(frame) + "\n")
    message(f"{len(path.steps)} screens in {filename}")


@TestStep(When)
def record_cast(self, id, filename):
    """Write every byte the game wrote, from its first to the path's last
    step, as an asciinema v2 recording timed by the machine's clock, with a
    marker at each step."""
    path = self.context.pool.get(id)
    run = self.context.client.runs.get(path.run)
    times = Times(run)
    last = path.steps[-1]
    writes = list(run.output.writes(source=SOURCE, to=last.point))
    if not writes:
        fail(f"{path.run} has no output on {SOURCE}")
    first = times(writes[0].entry_id)
    events = [
        (
            (times(w.entry_id) - first) / NANOSECONDS,
            "o",
            w.data.decode("utf-8", "replace"),
        )
        for w in writes
    ]
    events += [
        ((times(step.entry) - first) / NANOSECONDS, "m", f"{number} {step.command}")
        for number, step in enumerate(path.steps, start=1)
    ]
    events.sort(key=lambda event: event[0])
    header = {
        "version": 2,
        "width": 80,
        "height": 24,
        "title": f"NetHack, path {path.id}",
        "idle_time_limit": IDLE_TIME_LIMIT,
    }
    with open(filename, "w") as f:
        f.write(json.dumps(header) + "\n")
        for event in events:
            f.write(json.dumps(list(event)) + "\n")
    message(
        f"{len(writes)} writes over {events[-1][0]:.1f}s of machine time in {filename}"
    )


@TestStep(When)
def record_path(self, id):
    """Write a path's screens and its recording from the runs it lives in."""
    pool = self.context.paths_file
    record_frames(id=id, filename=export_file(pool, id, "frames.jsonl"))
    record_cast(id=id, filename=export_file(pool, id, "cast"))


@TestStep(When)
def delete_paths(self, ids):
    """Remove paths from the pool. Their runs stay in the session."""
    for id in ids:
        path = self.context.pool.delete(id)
        message(f"deleted {path.id}; its run {path.run} stays in the session")


def prune_candidates(client, pool, filename, keep_starts, dead):
    """Only consider runs explicitly listed in this pool, never unknown siblings."""
    if not pool.root or keep_starts < 0:
        raise ValueError("Expected a saved game and a nonnegative start count")
    starts = sorted(pool.starts, key=lambda s: s.progress.score, reverse=True)
    protected = {pool.root, *(p.run for p in pool.paths)}
    protected.update(s.run for s in starts[:keep_starts])
    candidates = {s.run for s in starts[keep_starts:]}
    if dead:
        candidates.update(p.run for p in pool.dead)
    else:
        protected.update(p.run for p in pool.dead)

    # Campaign pins and equipment recovery may outlive the live path list.
    pins = f"{filename}.pins.json"
    if os.path.exists(pins):
        with open(pins) as source:
            protected.update(pin["run"] for pin in json.load(source))
    recovery = f"{filename}.recovery.json"
    if os.path.exists(recovery):
        with open(recovery) as source:
            record = json.load(source)
        protected.update((record["run"], record["parent_run"]))

    names = candidates - protected
    if not names:
        return []
    eligible = []
    for run in client.runs.get(pool.root).branches():
        if run.name not in names or run.state().state != "stopped":
            continue
        # A branch outside this pool may still depend on this run.
        try:
            preview = run.delete(dry_run=True)
        except machine.errors.Conflict:
            continue
        if [item.id for item in preview] == [run.id]:
            eligible.append(run)
    return eligible


@TestStep(When)
def prune_runs(self, filename, keep_starts, dead, delete_run):
    """Preview eligible leaves. A full, current run ID selects one for removal."""
    with open(f"{filename}.campaign.lock", "a") as lease:
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            fail("Stop the campaign before pruning its pool")
        pool = paths.Paths.load(filename)
        runs = prune_candidates(self.context.client, pool, filename, keep_starts, dead)
        if delete_run is None:
            message(f"{len(runs)} eligible runs. No changes made.")
            for run in runs:
                message(f"{run.name}  {run.id}")
            return
        run = next((r for r in runs if r.id == delete_run), None)
        if run is None:
            fail("Run ID is not eligible. Preview paths prune again.")
        run.delete(recursive=False, stop=False)
        pool.starts = [s for s in pool.starts if s.run != run.name]
        pool.dead = [p for p in pool.dead if p.run != run.name]
        pool.save(filename)
        message(f"Deleted {run.name}")


@TestStep(When)
def clean_paths(self):
    """Keep the best paths of each depth and experience level."""
    pool = self.context.pool
    before = len(pool.paths)
    pool.clean()
    message(f"kept {len(pool.paths)} of {before} paths")


@TestStep(When)
def best_path(self):
    """The best path."""
    path = self.context.pool.best()
    if path is None:
        message("the pool has no paths")
        return
    message(
        table(
            [path_row(path, "alive")],
            ["PATH", "STATE", "RUN", "STEPS", "SCORE", "STATUS", "PARENT"],
        )
    )
