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

"""Recover terrain from read-only Machine output for saved NetHack paths."""

import argparse
import fcntl
from itertools import groupby

from actions import game, knowledge, navigation, paths, screen, tasks


def samples(steps, interval):
    """Read the last clear screen of each visit and important stair transitions."""
    result = set()
    for _, group in groupby(
        (i for i, s in enumerate(steps) if s.status),
        lambda i: (steps[i].status.area, steps[i].status.dlvl),
    ):
        visit = [
            i
            for i in group
            if steps[i].mode == screen.MAP
            and not set(steps[i].status.conditions) & {"Blind", "Hallu"}
        ]
        if not visit:
            continue
        result.add(visit[-1])
        if interval:
            result.update(visit[::interval])
        for i in visit:
            if steps[i].command == "down" or any(
                "staircase up here" in m.lower() for m in steps[i].messages
            ):
                result.add(i)
    return sorted(result)


def collect(maps, steps, i, frame, witness):
    """Validate Machine output against the exact step before sharing observations."""
    step = steps[i]
    s = step.status
    t = frame.status
    if (
        not s
        or not t
        or (s.area, s.dlvl, s.turn) != (t.area, t.dlvl, t.turn)
        or frame.entry != step.entry
    ):
        raise ValueError(f"Screen does not match {witness} {step.point}")
    view = navigation.observations(frame, step, steps[i - 1].status if i else None)
    if not view or not (layout := navigation.key(steps, s)):
        return
    board = maps.setdefault(layout, navigation.Level())
    hero = tasks.hero_of(frame)
    if hero and i + 1 < len(steps) and navigation.climbed(s, steps[i + 1]):
        view[hero] = "<"
    if hero and view.get(hero) == "<" and step.command == "down":
        board.landing = hero
    board.update([(x, y, c) for (x, y), c in view.items()], witness)


def install(filename, maps):
    """Only fill gaps in the live survey. Never replace newer observations."""
    known = knowledge.load(filename)
    for layout, board in maps.items():
        saved = known.maps.setdefault(layout, navigation.Level())
        old = saved.cells()
        for (x, y), c in board.cells().items():
            if (x, y) not in old:
                saved.update([(x, y, c)], board.stairs.get(f"{x},{y}", ""))
        if (
            not saved.landing
            and board.landing
            and saved.cells().get(board.landing) == "<"
        ):
            saved.landing = board.landing
    knowledge.save(known, filename)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paths-file", required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument(
        "--interval",
        type=int,
        default=0,
        help="Also sample every N clear steps of each visit",
    )
    parser.add_argument("path", nargs="+")
    args = parser.parse_args()
    if args.interval < 0:
        parser.error("interval must be nonnegative")
    pool = paths.Paths.load(args.paths_file)
    client = game.machine.Client(session=args.session)
    maps = {}
    seen = set()
    for name in args.path:
        path = pool.get(name)
        run = client.runs.get(path.run)
        for i in samples(path.steps, args.interval):
            step = path.steps[i]
            if step.id in seen:
                continue
            frame = screen.read(run.output.screen(source=game.SOURCE, at=step.point))
            collect(maps, path.steps, i, frame, name)
            seen.add(step.id)
    with open(args.paths_file + ".campaign.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        install(args.paths_file, maps)
    print(f"Read {len(seen)} screens, recovered {len(maps)} layouts.")


if __name__ == "__main__":
    main()
