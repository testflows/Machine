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
run.py paths prune              delete the runs no path uses
"""

import json

import msgspec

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


@TestStep(When)
def show_progress(self, id):
    """The progress at each step of a path: its score, the parts of the
    score, the game state they come from, and what the step changed. The
    same is written to <id>.progress.jsonl, a JSON object a line."""
    path = self.context.pool.get(id)
    rows, before = [], paths.Progress()
    filename = f"{path.id}.progress.jsonl"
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
    record_frames(id=id, filename=f"{id}.frames.jsonl")
    record_cast(id=id, filename=f"{id}.cast")


@TestStep(When)
def delete_paths(self, ids):
    """Remove paths from the pool. Their runs stay in the session."""
    for id in ids:
        path = self.context.pool.delete(id)
        message(f"deleted {path.id}; its run {path.run} stays in the session")


# A run the service says died is never pruned: nobody chose its ending, and
# it is the evidence of why.
DIED = "died"


def kept_runs(client, pool, keep_starts, dead):
    """The runs the pool uses, and every run they fork from: the root, each
    path's run, the best `keep_starts` starts, and with `dead` false the dead
    paths' runs."""
    best_starts = sorted(pool.starts, key=lambda s: s.progress.score, reverse=True)
    names = {pool.root}
    names |= {path.run for path in pool.paths}
    names |= {start.run for start in best_starts[:keep_starts]}
    if not dead:
        names |= {path.run for path in pool.dead}
    kept = set()
    for name in names:
        kept |= {run.name for run in client.runs.get(name).lineage()}
    return kept


@TestStep(When)
def prune_runs(self, keep_starts, dead, dry_run):
    """Delete the runs of the game's tree that the pool does not use, leaves
    first: a run with branches cannot be deleted before them. A run that
    died is kept. The starts and dead paths whose runs are deleted leave the
    pool."""
    client, pool = self.context.client, self.context.pool
    root = client.runs.get(pool.root)
    kept = kept_runs(client, pool, keep_starts, dead)
    tree = root.branches()
    unused = [run for run in tree if run.name not in kept]
    died = [run for run in unused if run.state().state == DIED]
    died_names = {run.name for run in died}
    unused = [run for run in unused if run.name not in died_names]
    depth = {run.name: len(run.lineage()) for run in unused}
    unused.sort(key=lambda run: depth[run.name], reverse=True)
    message(
        f"{len(tree)} runs in the tree: {len(kept)} used, {len(died)} died and kept,"
        f" {len(unused)} to delete"
    )
    for run in died:
        note(f"keeping {run.name}: it died")
    deleted = set()
    for run in unused:
        if dry_run:
            message(f"would delete {run.name}")
            continue
        run.delete()
        deleted.add(run.name)
        note(f"deleted {run.name}")
    pool.starts = [s for s in pool.starts if s.run not in deleted]
    pool.dead = [p for p in pool.dead if p.run not in deleted]
    if not dry_run:
        message(f"deleted {len(deleted)} runs")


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
