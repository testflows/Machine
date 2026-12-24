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

"""Remember costly movement across forks without treating sightings as facts."""

from collections import deque
import json
from pathlib import Path

from . import tasks


REPLAN = dict(
    type="function",
    name="replan",
    description="Authorize ONE retry of a flagged direction after checking the current map. Give concrete evidence, a changed tactic or why unavoidable, and an abort condition.",
    inputSchema=dict(
        type="object",
        properties={
            "branch": dict(type="string"),
            "direction": dict(type="string", pattern="^[hjklyubn]$"),
            **{
                k: dict(type="string", minLength=8, maxLength=160)
                for k in ("evidence", "alternative", "stop")
            },
        },
        required=["branch", "direction", "evidence", "alternative", "stop"],
        additionalProperties=False,
    ),
)


def direction(action, args):
    """Normalize short, guest and raw movement orders."""
    if action == "task" and args.get("task") in ("advance", "route"):
        return args.get("path", "")[:1]
    if action == "act":
        for cmd in args.get("commands", []):
            if cmd["command"] == "move":
                return cmd.get("direction", "")
    return ""


def location(screen):
    status = screen.status
    if status and (hero := tasks.hero_of(screen)):
        return (status.area, status.dlvl, *hero)


class Lessons:
    """The coordinator is the sole writer. Only a local repeat can block a move."""

    def __init__(self, pool):
        self.file = Path(str(pool) + ".lessons.json")
        self.rows = deque(
            json.loads(self.file.read_text()) if self.file.exists() else [], maxlen=128
        )
        self.blocked = {}
        self.alerts = {}
        self.retries = {}
        self.recent = {}

    def nearby(self, screen):
        here = location(screen)
        if not here:
            return []
        area, depth, x, y = here
        return [
            row
            for row in reversed(self.rows)
            if row["place"][:2] == [area, depth]
            and abs(row["place"][2] - x) + abs(row["place"][3] - y) <= 3
        ][:3]

    def hint(self, screen):
        return "\n".join(
            f"Prior attempt {r['branch']} at {r['place'][2:]} {r['direction']}: {r['result']}. Recheck here."
            for r in self.nearby(screen)
        )

    def permit(self, key, screen, args):
        token = (location(screen), args["direction"])
        if self.blocked.get(key) != token or self.retries.get(key) == token:
            return False
        self.retries[key] = token
        return True

    def guard(self, key, screen, move):
        token = (location(screen), move)
        if not move or self.blocked.get(key) != token:
            return ""
        if self.retries.pop(key, None) == token:
            return ""
        return f"Stopped repeated {move}. {self.alerts.get(key,'Costly or stalled move.')} Change direction, use an item, rewind or call replan before retrying."

    def record(self, key, player, place, hp, move, start):
        """Compare actual movement and HP, ignoring XP and moving monsters."""
        screen = player.game.screen
        end = location(screen)
        if not move or not place or not end or len(player.steps) < start:
            return
        if end[:2] != place[:2]:
            self.clear(key)
            return
        loss = hp - screen.status.hp
        recent = self.recent.setdefault(key, deque(maxlen=4))
        recent.append((place, end, loss))
        stuck = len(recent) >= 2 and all(
            a == b == place for a, b, _ in list(recent)[-2:]
        )
        loop = (
            len(recent) == 4
            and end == recent[0][0]
            and len({a for a, b, _ in recent}) <= 2
        )
        costly = loss >= max(4, screen.status.hpmax // 10) or (
            loss > 0
            and place == end
            and sum(d for _, _, d in recent) >= screen.status.hpmax // 10
        )
        if end != place:
            self.blocked.pop(key, None)
            self.retries.pop(key, None)
        if not (stuck or loop or costly):
            return
        messages = [m for step in player.steps[start:] for m in step.messages]
        evidence = (" ".join(messages) or player.last_stop or "No movement")[:160]
        result = f"HP {hp}->{screen.status.hp}, ended {end[2:]}. {evidence}"
        row = dict(branch=key, place=list(place), direction=move, result=result)
        self.rows.append(row)
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(list(self.rows)))
        tmp.replace(self.file)
        self.alerts[key] = f"{place[2:]} {move}: {result}"
        if place == end or loop:
            self.blocked[key] = (place, move)
        return row

    def clear(self, key):
        for store in (self.blocked, self.alerts, self.retries, self.recent):
            store.pop(key, None)
