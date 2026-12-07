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

"""Find the lock's code one letter at a time, without being told it.

    python3 search.py lock12

RUN is a run of the lock page stopped at Bombadil's first pick by a
catchpoint at the pick site, as the README shows. At each letter, the script
forks three branches from where the run stopped, one for each button, and
answers each one's pick with that button. A branch keeps the catchpoint, so
it stops at its own next pick, one action later. The three branches share
all their history, so the script compares the sets of new edges each one
reported after its press: the two wrong presses fall into the same `else`
and reach the same new edges, and the right press reaches different ones.
That branch is where the next letter is searched from. The search ends when
noConsoleErrors fails with the message `unlocked`.

What the script knows is the lock's structure, three buttons and which pick
values press them, not its code. Set MACHINE to the command to run, such as
`machine -s bombadil`, when the default session is not the one to use.
"""

import json
import os
import shlex
import subprocess
import sys

#: Where Bombadil picks its next action.
SITE = "antithesis/bombadil+0xad6acc/5473517a0bc6e308"

#: A pick that presses each button when a reload is on offer, as it is after
#: a click: Bombadil splits the click's share of the range among the buttons,
#: C below 0.300, B below 0.601 and A below 0.901, as a fraction of 2^64.
PICK = {"C": int(0.15 * 2**64), "B": int(0.45 * 2**64), "A": int(0.75 * 2**64)}

#: The most letters to search for before giving up.
MOST_LETTERS = 64

MACHINE = shlex.split(os.environ.get("MACHINE", "machine"))


def machine(*args: str) -> dict:
    """Run a machine command and return its JSON result."""
    done = subprocess.run(
        MACHINE + ["-o", "json", *args], capture_output=True, text=True
    )
    if done.returncode != 0:
        raise SystemExit(f"machine {' '.join(args)}: {done.stderr.strip()}")
    return json.loads(done.stdout)["result"] if done.stdout.strip() else {}


def tip(run: str) -> int:
    """The entry a stopped run stands at."""
    return int(machine("state", run)["entry_id"])


def new_edges(run: str, after: int) -> frozenset:
    """The edges a run reported as new after entry AFTER, by their module and
    edge id, never by the coverage record's number, which counts in order."""
    out = machine("output", run, "--source", "coverage", "-n", ":")
    records = (json.loads(line) for line, (entry, _) in zip(out["lines"], out["entry_ranges"]) if entry > after)
    return frozenset((r["module"], r["edge"]) for r in records)


def unlocked(run: str) -> bool:
    """Whether noConsoleErrors failed with the message the lock writes."""
    return "unlocked" in json.dumps(machine("events", run, "--outcome", "failed"))


def press(parent: str, at: int, name: str, button: str) -> tuple[str, frozenset, bool]:
    """Fork PARENT at entry AT, press BUTTON, and return the branch, its new
    edges and whether the lock opened."""
    root = parent.split("/")[0]
    branch = f"{root}/{name}"
    machine("fork", parent, "--at", f"#{at}", "--name", name)
    machine("decisions", branch, "add", "random", SITE, "--values", str(PICK[button]))
    machine("run", branch, "--within", "30s")
    edges = new_edges(branch, at)
    opened = unlocked(branch)
    machine("stop", branch)
    return branch, edges, opened


def odd_one_out(tries: dict) -> str:
    """The button whose new edges differ from the other two's."""
    odd = [b for b in tries if sum(tries[b][1] == tries[o][1] for o in tries) == 1]
    if len(odd) != 1:
        raise SystemExit(f"no single press differs from the others: { {b: sorted(e for _, e in t[1]) for b, t in tries.items()} }")
    return odd[0]


def search(run: str) -> str:
    """Search the code from RUN, stopped at the first pick, and return it."""
    code = ""
    parent = run
    for letter in range(1, MOST_LETTERS + 1):
        at = tip(parent)
        tries = {b: press(parent, at, f"{letter}{b.lower()}", b) for b in "CBA"}
        right = odd_one_out(tries)
        code += right
        branch, edges, opened = tries[right]
        print(f"letter {letter}: {right}, new edges {sorted(e for _, e in edges)}", flush=True)
        if opened:
            return code
        parent = branch
    raise SystemExit(f"no opening after {MOST_LETTERS} letters: {code}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    print("code:", search(sys.argv[1]))
