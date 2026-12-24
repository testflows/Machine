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

"""Report recorded play without summing shared prefixes or overlapping clocks."""

import argparse
from collections import Counter
import json
import re
import time
import warnings
from pathlib import Path
from textwrap import shorten

import msgspec

from actions.history import Journal, preserve_source
from actions import paths, tactics, tasks


def records(filename):
    """An active writer may still be appending the final line."""
    path = Path(filename)
    if path.exists():
        with path.open("rb") as source:
            for number, line in enumerate(source, 1):
                if not line.endswith(b"\n"):
                    break
                try:
                    row = msgspec.json.decode(line)
                except msgspec.DecodeError:
                    # An interrupted append can leave the next event on the
                    # same line. Never reconstruct the missing action or
                    # silently skip damage in the saved step tree.
                    if not path.name.endswith(".events.jsonl"):
                        raise
                    start = line.find(b'{"event":', 1)
                    if start < 0:
                        raise
                    row = msgspec.json.decode(line[start:])
                    if not {"event", "play", "at"} <= row.keys():
                        raise
                    warnings.warn(
                        f"{path}:{number} has a truncated event before a complete one. "
                        "Only the complete event was counted.",
                        RuntimeWarning,
                    )
                yield row


def elapsed(intervals):
    """Wall time covered by one or more workers."""
    end = seconds = 0
    for start, stop in sorted(intervals, key=lambda span: span[0]):
        seconds += max(0, stop - max(start, end))
        end = max(end, stop)
    return round(seconds, 1)


def saved_tree(pool):
    """Visit each stored edge once, including branches that left the shortlist."""
    turns = {0: None}
    leaves = set()
    runs = set()
    counts = Counter()
    commands = Counter()
    topics = Counter()
    first = last = None
    for step in records(Path(pool).with_suffix(".steps.jsonl")):
        key, parent = step["id"], step["parent"]
        if key in turns or parent not in turns:
            raise ValueError(f"Broken history at step {key}, parent {parent}")
        leaves.discard(parent)
        leaves.add(key)
        before = turns[parent]
        after = (step.get("status") or {}).get("turn")
        turns[key] = before if after is None else after
        if before is not None and after is not None:
            counts["turns"] += max(0, after - before)
            counts["regressions"] += int(after < before)
        if step.get("source_run"):
            runs.add(step["source_run"])
        if step.get("at"):
            first = min(first or step["at"], step["at"])
            last = max(last or step["at"], step["at"])
        counts["deaths"] += int(step["mode"] == "dead")
        counts["reasons"] += int(bool(step.get("reason")))
        commands[step["command"]] += 1
        topics.update(step.get("topics", []))
    return dict(
        steps=len(turns) - 1,
        terminal_paths=len(leaves),
        known_run_names=len(runs),
        observed_turns=counts["turns"],
        counter_regressions=counts["regressions"],
        death_screens=counts["deaths"],
        steps_with_rationale=counts["reasons"],
        first_at=first,
        last_at=last,
        game_commands=commands,
        strategy_topics=topics,
    )


def report(pool):
    pool = str(pool)
    tries = list(records(pool + ".tries.jsonl"))
    legacy = [r for r in tries if not r.get("play_id")]
    intervals = [(r["at"] - r["wall"], r["at"]) for r in tries]
    branches = set()
    runs = set()
    commands, topics, tools, counts = Counter(), Counter(), Counter(), Counter()
    usage = Counter()
    providers = {}
    tokens = {}
    windows = {}
    interventions = []
    sources = set()
    latest = {}
    for row in records(pool + ".events.jsonl"):
        event = row["event"]
        play = row["play"]
        at = row["at"]
        if event == "intervention":
            interventions.append(dict(at=at, note=row["note"]))
            continue
        counts[event] += 1
        if event == "play":
            providers[play] = row["provider"]
            sources.add(row["source"])
            windows[play] = [at, at]
        if play in windows:
            windows[play][1] = at
        if event == "progress":
            latest[play] = row
        elif event == "branch":
            branches.add((play, row["branch"]))
            runs.add(row["run"])
        elif event == "rewind":
            runs.add(row["run"])
            if row["recovery"]:
                counts[row["recovery"] + "_recoveries"] += 1
        elif event == "action":
            counts["turns"] += row["turns"]
            for command in row["commands"]:
                commands[command["command"]] += 1
                topics.update(command["topics"])
                counts["deaths"] += int(command["mode"] == "dead")
        elif event == "tool":
            tools[row["name"]] += 1
        elif event == "model":
            if row["usage"] is not None:
                counts["with_usage"] += 1
                usage.update(row["usage"])
                tokens.setdefault(providers[play], Counter()).update(row["usage"])
            counts["failed"] += int(not row["success"])
            counts["model_seconds"] += row["seconds"]
    intervals.extend(windows.values())
    old_turns = sum(r["turns"] for r in legacy)
    return dict(
        saved_tree=saved_tree(pool),
        recorded_branch_attempts=len(legacy) + len(branches),
        try_and_journal_turns=old_turns + counts["turns"],
        active_wall_seconds=elapsed(intervals),
        elapsed_span_seconds=(
            round(max(b for a, b in intervals) - min(a for a, b in intervals), 1)
            if intervals
            else None
        ),
        completed_tries=dict(
            count=len(tries),
            retained_turns=sum(r["turns"] for r in tries),
            rewinds=sum(r["rewinds"] for r in tries),
            ended_dead_or_doomed=sum(bool(r["died"]) for r in tries),
            errors=sum(bool(r.get("error")) for r in tries),
            worker_seconds=round(sum(r["wall"] for r in tries), 1),
        ),
        legacy=dict(tries=len(legacy), retained_turns=old_turns),
        journal=dict(
            plays=counts["play"],
            model_wait_seconds=(
                round(sum(row["model_seconds"] for row in latest.values()), 2)
                if latest
                else None
            ),
            progress_samples=counts["progress"],
            ended=counts["end"],
            branches=len(branches),
            run_names=len(runs),
            attempted_turns=counts["turns"],
            commands=sum(commands.values()),
            rewinds=counts["rewind"],
            deaths=counts["deaths"],
            death_recoveries=counts["death_recoveries"],
            doom_recoveries=counts["doom_recoveries"],
            model_turns=counts["model"],
            failed_model_turns=counts["failed"],
            model_turns_with_usage=counts["with_usage"],
            reported_tokens=(
                usage["input"] + usage["output"] if counts["with_usage"] else None
            ),
            tokens_by_provider=tokens,
            model_turn_seconds_including_tools=round(counts["model_seconds"], 1),
            tool_requests=tools,
            game_commands=commands,
            strategy_topics=topics,
            source_versions=sorted(sources),
        ),
        manual_interventions=interventions,
        coverage="Saved tree and try/journal totals overlap. Do not add them. Legacy tries include only retained turns. Journal turns include discarded actions with observable turn counters. Saved prefixes are not additional attempts. Token counts cover reporting turns only. Interventions are self-reported.",
    )


def recoveries_in_log(filename):
    """Older versions used one recovery message for both death and doom."""
    successful = re.compile(
        r"\bOK\s+rewind to step \d+[:﹕] the action killed the hero"
    )
    with Path(filename).open(errors="replace") as log:
        return sum(
            bool(successful.search(re.sub(r"\x1b\[[0-9;]*m", "", line))) for line in log
        )


def decisions(path):
    """At most eight recorded choices, restricted to this path's exact ancestry."""
    events = {}
    for step in path.steps:
        if step.won:
            priority, result = 5, "Ascended"
        elif tactics.defeated(step):
            priority, result = 4, "Defeated Lord Surtur"
        elif any("the Norn rises and touches the Orb" in m for m in step.messages):
            priority, result = 4, "Returned to the Norn"
        elif step.wished:
            priority, result = 2, "Requested " + ", ".join(step.wished)
        elif step.milestone:
            priority, result = 3, step.milestone
        else:
            continue
        reason = shorten(step.reason, width=80, placeholder="…") or "No recorded reason"
        turn = f"T{step.status.turn}" if step.status else f"step {step.id}"
        # Repeated approaches to the same encounter should occupy one line.
        summary = shorten(result, width=64, placeholder="…")
        events[result] = (priority, step.id, f"{turn} · {reason} → {summary}")
    selected = sorted(events.values(), reverse=True)[:8]
    return [line for _, _, line in sorted(selected, key=lambda event: event[1])]


def pace(pool, now):
    """Measure completed actions across the current supervisor's play batches."""
    state = json.loads(Path(f"{pool}.campaign.json").read_text())
    batches = []
    actions = []
    selections = []
    current = None
    for row in records(f"{pool}.events.jsonl"):
        if row["event"] == "play":
            current = None
            if row["at"] < state.get("started", 0):
                continue
            if row.get("root") == state["root"]:
                current = row["play"]
                batches.append((current, row["at"], row["seed"]))
        elif current and row["play"] == current and row["event"] == "selection":
            selections.append(row)
        elif current and row["play"] == current and row["event"] == "action":
            actions.append(
                (
                    current,
                    row["at"],
                    row["branch"],
                    row["turns"],
                    len(row["commands"]),
                    row.get("lair_turns"),
                )
            )
    # During startup the supervisor may have announced the next seed before
    # the worker has opened its journal. Never borrow a previous launch.
    start_seed = state["seed"] - state["batch"] + 1
    selected = []
    expected = state["seed"]
    if batches and batches[-1][2] != expected:
        expected -= 1
    for item in reversed(batches):
        if expected < start_seed or item[2] != expected:
            break
        selected.append(item)
        expected -= 1
    batches = selected[::-1]
    result = dict(
        at=now,
        root=state["root"],
        batch=state["batch"],
        phase=state["phase"],
        saved_at_batch_start=state.get("best"),
        winner=state.get("winner"),
    )
    if not batches:
        return result
    plays = {key for key, _, _ in batches}
    actions = [a for a in actions if a[0] in plays]
    start = batches[0][1]
    by_play = {key: [] for key in plays}
    for action in actions:
        by_play[action[0]].append(action)

    milestones = [
        r for r in records(f"{pool}.milestones.jsonl") if start <= r["at"] <= now
    ]
    # Repeated saves at an already reached doorway are not new progress.
    gains = []
    best_stage = 0
    for r in milestones:
        match = re.fullmatch(r"Asmodeus route ([1-6])", r["milestone"])
        if match and int(match[1]) > best_stage:
            best_stage = int(match[1])
            gains.append((r["at"], best_stage))
    result["best_saved_asmodeus_stage"] = best_stage or None

    def window(since, until, play=None):
        seconds = until - since
        source = actions if play is None else by_play[play]
        rows = [a for a in source if since <= a[1] <= until]
        turns = sum(a[3] for a in rows)
        return dict(
            seconds=round(seconds, 1),
            turns=turns,
            lair_turns=(
                sum(a[5] or 0 for a in rows)
                if any(a[5] is not None for a in rows)
                else None
            ),
            unclassified_turns=sum(a[3] for a in rows if a[5] is None),
            new_lair_stages=[stage for at, stage in gains if since <= at <= until],
            turns_per_minute=round(turns * 60 / seconds, 1) if seconds > 0 else None,
            commands=sum(a[4] for a in rows),
            moving_branches=len({(a[0], a[2]) for a in rows if a[3]}),
        )

    result["campaign"] = window(start, now)
    result["last_5m"] = window(max(start, now - 300), now)
    result["last_15m"] = window(max(start, now - 900), now)
    result["batches"] = [
        dict(
            seed=seed,
            **window(at, batches[i + 1][1] if i + 1 < len(batches) else now, key),
        )
        for i, (key, at, seed) in enumerate(batches)
    ]
    last = max((a[1] for a in actions if a[3]), default=None)
    result["seconds_since_turn"] = round(now - last, 1) if last else None
    result["latest_milestone"] = milestones[-1] if milestones else None
    reached = Counter(
        r["milestone"] for r in milestones if r["milestone"].startswith("Sanctum ")
    )
    result["sanctum_milestones"] = dict(reached)
    # Only count durable gains, never positions lost in a rewind.
    earned = {}
    for r in milestones:
        earned.setdefault(r["worker"], set()).add(r["milestone"])
    groups = {}
    for row in selections:
        if row["play"] not in plays or row["at"] > now:
            continue
        label = (
            "experiment"
            if row.get("experiment")
            else "exploratory" if row["exploratory"] else "ranked"
        )
        summary = groups.setdefault(
            label, dict(tries=0, with_milestone=0, advanced_in_sanctum=0)
        )
        summary["tries"] += 1
        gains = earned.get(row.get("branch"), set())
        summary["with_milestone"] += int(bool(gains))
        summary["advanced_in_sanctum"] += int(
            any(
                "Sanctum " + name in gains
                for name in tasks.SANCTUM_STAGES[row.get("sanctum", 0) + 1 :]
            )
        )
    result["selection"] = groups
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paths-file", required=True, type=Path)
    parser.add_argument(
        "--campaign-log",
        type=Path,
        help="Count successful automatic recoveries separately in an existing TestFlows log",
    )
    parser.add_argument(
        "--decisions",
        metavar="PATH",
        help="Brief milestone trace for a path ID or winner",
    )
    parser.add_argument("--intervention", help="Append an operator note to this pool")
    parser.add_argument(
        "--preserve-source",
        action="store_true",
        help="Archive current harness and strategy",
    )
    parser.add_argument(
        "--pace",
        action="store_true",
        help="Campaign throughput and last saved batch position",
    )
    args = parser.parse_args()
    if not args.paths_file.is_file():
        parser.error("pool does not exist")
    if args.pace:
        print(json.dumps(pace(args.paths_file, time.time())))
        return
    if args.decisions:
        pool = paths.Paths.load(str(args.paths_file))
        try:
            path = (
                pool.winner()
                if args.decisions == "winner"
                else pool.get(args.decisions)
            )
        except KeyError:
            parser.error("unknown path")
        if path is None:
            parser.error("no saved ascension yet")
        print("\n".join(decisions(path)) or "No recorded milestones")
        return
    if args.intervention:
        Journal(args.paths_file).write("intervention", note=args.intervention)
    result = report(args.paths_file)
    if args.campaign_log:
        result["log_death_or_doom_recoveries"] = recoveries_in_log(args.campaign_log)
    if args.preserve_source:
        result["current_source"] = preserve_source(args.paths_file)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
