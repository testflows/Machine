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
"""Explore a program's choices: one branch per list of picks, new coverage kept.

The program chooses at a site, `fuzz_choose_id` of the library the machine
serves, and registers its coverage. The root runs to its first choice and
stops there, before the answer. Each branch is forked at that decision and
given a choice rule: the indexes it picks, one a choice. A branch that hits
an edge no branch before it hit is marked `%new-N` and kept; the others are
deleted.

    python explore_choices.py --disk app --program /usr/bin/app --site ui.action
"""

import argparse
import itertools

import testflows.machine.v1 as machine

parser = argparse.ArgumentParser()
parser.add_argument("--disk", required=True, help="Disk to boot, by name")
parser.add_argument("--program", required=True, help="Program that chooses, by path")
parser.add_argument("--site", required=True, help="The site it chooses at")
parser.add_argument("--options", type=int, default=4, help="Options at the site")
parser.add_argument("--depth", type=int, default=2, help="Choices a branch picks")
args = parser.parse_args()

client = machine.Client()

with client.sessions.create(cpus=2) as session:
    client.sessions.use(session)
    # Not in a `with` block: the root holds the kept branches.
    root = client.create(disk=args.disk)
    # Stops at the first decision, before its answer.
    root.run(until="decisions=+1", timeout=300)

    seen: set[tuple[int, int]] = set()
    picks_of = itertools.product(range(args.options), repeat=args.depth)
    for n, picks in enumerate(picks_of):
        branch = root.fork(at="decisions:1", name=f"picks-{n}")
        branch.focus.add(args.program)
        # Any options: the site has offered none yet at its first choice.
        branch.decisions.add("choice", values=list(picks), site=args.site, options="any")
        branch.run(until=f"{args.program}:exit", timeout=600)
        edges = {
            (module.module, edge)
            for module in branch.coverage().modules
            for edge in branch.coverage.edges(module.module)
        }
        new = edges - seen
        seen |= edges
        if new:
            branch.marks.add(f"new-{n}")
            branch.stop()
            print(f"picks {list(picks)}: {len(new)} new edges, kept as %new-{n}")
        else:
            branch.delete(stop=True)
            print(f"picks {list(picks)}: nothing new")

    root.stop()
    print("kept:", [m.run_name for m in root.marks.list()])
    print(f"delete them with client.runs[{root.name!r}].delete(recursive=True)")
