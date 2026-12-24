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

"""Supervise bounded, single-agent NetHack games against one durable pool."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from actions import paths, tactics, kit


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def options(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paths-file", type=Path, required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--from-path", required=True, help="live ancestor to preserve")
    parser.add_argument("--agent", choices=["claude", "codex"], default="codex")
    parser.add_argument("--model")
    parser.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"])
    parser.add_argument("--parallel", type=positive, default=8)
    parser.add_argument(
        "--tries", type=positive, default=3, help="tries per worker per batch"
    )
    parser.add_argument("--actions", type=positive, default=15)
    parser.add_argument(
        "--actions-per-turn",
        "--checkpoint-every",
        dest="checkpoint_every",
        type=positive,
        default=5,
        help="actions per model turn, independent of Machine checkpoints",
    )
    parser.add_argument(
        "--unpublished",
        action="store_true",
        help="publish campaign trials only after useful progress",
    )
    parser.add_argument("--no-background", action="store_true")
    parser.add_argument(
        "--batches", type=positive, help="default: continue until victory or stop"
    )
    parser.add_argument(
        "--batch-timeout",
        type=positive,
        default=3600,
        help="seconds without game progress before stopping",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=3,
        help="consecutive failed batches or batches without play to retry",
    )
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="preview saved selection and worker arguments offline",
    )
    args = parser.parse_args(argv)
    if args.retries < 0:
        parser.error("--retries cannot be negative")
    args.paths_file = args.paths_file.resolve()
    return args


def command(args, seed):
    """Each process owns one provider and a bounded TestFlows history."""
    cmd = [
        sys.executable,
        "-u",
        str(Path(__file__).with_name("run.py")),
        "play",
        "--session",
        args.session,
        "--paths-file",
        str(args.paths_file),
        "--campaign-root",
        args.from_path,
        "--agent",
        args.agent,
        "--plays",
        str(args.parallel),
        "--plays-parallel",
        str(args.parallel),
        "--tries",
        str(args.tries),
        "--actions",
        str(args.actions),
        "--actions-per-turn",
        str(args.checkpoint_every),
        "--seed",
        str(seed),
    ]
    if args.unpublished:
        cmd.append("--unpublished")
    if args.no_background:
        cmd.append("--no-background")
    if args.model:
        cmd.extend(["--model", args.model])
    if args.effort:
        cmd.extend(["--effort", args.effort])
    return cmd


def finished_worker(pool, pid, since):
    """Only a complete end record from this exact worker can shorten teardown."""
    try:
        with Path(f"{pool}.events.jsonl").open("rb") as stream:
            stream.seek(max(0, stream.seek(0, os.SEEK_END) - 4096))
            tail = stream.read()
        if not tail.endswith(b"\n"):
            return False
        event = json.loads(tail.splitlines()[-1])
        return (
            event.get("event") == "end"
            and event.get("pid") == pid
            and event.get("at", 0) >= since
        )
    except (OSError, ValueError, TypeError, IndexError, AttributeError):
        return False


def stop_worker(proc):
    """Reap only the process group created for this batch."""
    os.killpg(proc.pid, signal.SIGTERM)
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()


def wait_for_progress(proc, pool, timeout):
    """A monitor refresh alone never extends the deadline."""
    progress = Path(str(pool) + ".progress.json")
    started = last = time.time()
    ended = None
    deadline = time.monotonic() + timeout
    while True:
        try:
            return proc.wait(timeout=max(0, min(10, deadline - time.monotonic())))
        except subprocess.TimeoutExpired:
            if finished_worker(pool, proc.pid, started):
                if ended is None:
                    ended = time.monotonic()
                elif time.monotonic() - ended >= 90:
                    print(
                        f"Worker {proc.pid} hung after the end record. Reaping and rechecking the pool.",
                        flush=True,
                    )
                    stop_worker(proc)
                    return proc.returncode
            try:
                row = json.loads(progress.read_text())
                observed = row["last_progress"] if row["pid"] == proc.pid else 0
            except (OSError, KeyError, ValueError):
                observed = 0
            # Single-worker campaigns publish saved steps without a parallel monitor.
            if (
                "--plays-parallel" in proc.args
                and proc.args[proc.args.index("--plays-parallel") + 1] == "1"
            ):
                try:
                    observed = Path(paths.steps_file(str(pool))).stat().st_mtime
                except OSError:
                    pass
            if last < observed <= time.time():
                deadline = time.monotonic() + timeout - (time.time() - observed)
                last = observed
            if time.monotonic() >= deadline:
                raise


def launch(cmd, timeout, lock):
    """Keep the lease through a supervisor restart until the old worker exits."""
    with subprocess.Popen(
        cmd, start_new_session=True, pass_fds=(lock.fileno(),)
    ) as proc:
        try:
            return wait_for_progress(proc, cmd[cmd.index("--paths-file") + 1], timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            stop_worker(proc)
            raise


def supervise(args, lock, run=launch, sleep=time.sleep):
    """Reopen committed paths after each batch. Never infer a win from exit code."""
    pool = str(args.paths_file)
    stop = Path(pool + ".stop")
    state = Path(pool + ".campaign.json")
    started = time.time()
    batch = failures = plateaus = 0
    tries = Path(pool + ".tries.jsonl")
    seed = args.seed

    def report(phase, **details):
        record = dict(
            phase=phase,
            started=started,
            batch=batch,
            seed=seed,
            failures=failures,
            plateaus=plateaus,
            updated=time.time(),
            pid=os.getpid(),
            root=args.from_path,
            **details,
        )
        temporary = Path(str(state) + ".tmp")
        temporary.write_text(json.dumps(record, indent=2) + "\n")
        temporary.replace(state)
        print(json.dumps(record), flush=True)

    def snapshot():
        saved = paths.Paths.load(pool, campaign=True)
        winner = saved.winner()
        if winner:
            return winner.id, None, None
        root = saved.get(args.from_path)
        if root.dead or not root.steps or not any(p is root for p in saved.paths):
            raise ValueError("Campaign root must be a live, saved path")
        best = saved.continuation(root, {})
        # Do not hold a second copy of the entire step tree during play.
        return (
            None,
            saved.next_id,
            dict(
                path=best.id,
                sanctum=tactics.sanctum_stage(best.steps),
                amulet=kit.returning(best.steps),
                turn=best.status.turn,
                score=best.score,
                area=best.status.area or f"D{best.status.dlvl}",
                xl=best.status.xl,
                hp=best.status.hp,
                ac=best.status.ac,
            ),
        )

    winner, cursor, best = snapshot()
    furthest = best["sanctum"] if best else 0
    if args.dry_run:
        print(
            json.dumps(
                dict(
                    best=best,
                    winner=winner,
                    stopped=stop.exists(),
                    command=(
                        command(args, seed)
                        if not winner and not stop.exists()
                        else None
                    ),
                ),
                indent=2,
            )
        )
        return 0
    while True:
        if winner:
            report("ascended", winner=winner)
            return 0
        if stop.exists():
            report("stopped", best=best)
            return 0
        if args.batches and batch >= args.batches:
            report("limit", best=best)
            return 0
        batch += 1
        seed = args.seed + batch - 1
        cmd = command(args, seed)
        offset = tries.stat().st_size if tries.exists() else 0
        report("playing", best=best, command=cmd)
        try:
            code = run(cmd, args.batch_timeout, lock)
        except subprocess.TimeoutExpired:
            # The child may have left live forks. Never stack another batch on them.
            winner, _, best = snapshot()
            if winner:
                report("ascended", winner=winner)
                return 0
            report("timeout", best=best)
            return 1
        except KeyboardInterrupt:
            report("interrupted", best=best)
            return 130
        winner, updated, current = snapshot()
        if winner or stop.exists():
            best = current
            continue
        advanced = updated > cursor and any(
            current[k] != best[k]
            for k in ("turn", "score", "area", "sanctum", "amulet")
        )
        # A successful search can exhaust a route without improving the best path.
        played = False
        if not advanced and tries.exists():
            with tries.open("rb") as stream:
                stream.seek(offset)
                for line in stream:
                    if line.endswith(b"\n"):
                        attempt = json.loads(line)
                        if not attempt.get("error") and attempt.get("turns", 0) > 0:
                            played = True
                            break
        # Do not reset exploration for XP or turn count churn in the same room.
        breakthrough = advanced
        if (furthest or current["sanctum"]) and not current["amulet"]:
            breakthrough = current["sanctum"] > furthest
            furthest = max(furthest, current["sanctum"])
        plateaus = 0 if breakthrough else plateaus + 1
        failures = 0 if code == 0 and (advanced or played) else failures + 1
        cursor, best = updated, current
        if failures > args.retries or (failures and batch == args.batches):
            report("failed" if code else "stalled", best=best, exit_code=code)
            return 1
        if failures:
            delay = min(120, 5 * 2 ** (failures - 1))
            report("retrying", best=best, exit_code=code, delay=delay)
            for _ in range(delay):
                if stop.exists():
                    break
                sleep(1)


def main(argv=None):
    args = options(argv)
    if not args.paths_file.is_file():
        raise SystemExit("Create a pool first with run.py new")
    if args.dry_run:
        return supervise(args, None)
    with open(str(args.paths_file) + ".campaign.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another campaign owns this pool")
        return supervise(args, lock)


if __name__ == "__main__":
    sys.exit(main())
