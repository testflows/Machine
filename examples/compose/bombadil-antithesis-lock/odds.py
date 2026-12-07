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

"""The expected number of actions Bombadil takes to open the lock on its own.

    python3 odds.py ABC
    python3 odds.py BCAACBBACABC

The model is Bombadil's default action weights on this page: each of the
three buttons 100/3, a reload 10, offered unless the last action was a reload
or a wait, and a wait 1, offered unless the last action was a wait. A right
press advances the lock, a wrong press or a reload starts it over, and a wait
changes nothing. The expected actions from every state, a step of the lock
and the last action taken, solve a set of linear equations, solved exactly.
"""

import sys
from fractions import Fraction

BUTTONS = "ABC"


def offered(last: str) -> dict:
    """The probability of each action after LAST, by Bombadil's weights."""
    weights = {b: Fraction(100, 3) for b in BUTTONS}
    if last not in ("reload", "wait"):
        weights["reload"] = Fraction(10)
    if last != "wait":
        weights["wait"] = Fraction(1)
    total = sum(weights.values())
    return {action: w / total for action, w in weights.items()}


def expected(code: str) -> dict:
    """The expected actions to open the lock from each (step, last action)."""
    states = [(step, last) for step in range(len(code)) for last in ("start", "click", "reload", "wait")]
    index = {state: i for i, state in enumerate(states)}
    n = len(states)
    # E[s] = 1 + sum over actions of p * E[next], the opening ending the sum.
    a = [[Fraction(0)] * n for _ in states]
    b = [Fraction(1)] * n
    for (step, last), i in index.items():
        a[i][i] += 1
        for action, p in offered(last).items():
            done = "click" if action in BUTTONS else action
            if action == "wait":
                a[i][index[(step, done)]] -= p
            elif action == code[step]:
                if step + 1 < len(code):
                    a[i][index[(step + 1, done)]] -= p
            else:
                a[i][index[(0, done)]] -= p
    for col in range(n):
        pivot = next(r for r in range(col, n) if a[r][col] != 0)
        a[col], a[pivot], b[col], b[pivot] = a[pivot], a[col], b[pivot], b[col]
        for r in range(n):
            if r != col and a[r][col] != 0:
                f = a[r][col] / a[col][col]
                a[r] = [x - f * y for x, y in zip(a[r], a[col])]
                b[r] -= f * b[col]
    return {state: float(b[i] / a[i][i]) for state, i in index.items()}


if __name__ == "__main__":
    code = sys.argv[1] if len(sys.argv) > 1 else "ABC"
    e = expected(code)
    print(f"code {code}: about {e[(0, 'start')]:,.1f} actions from the first page")
    if len(code) > 1:
        print(f"from step {len(code) - 1}, after a click: about {e[(len(code) - 1, 'click')]:,.1f}")
