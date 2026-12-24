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

"""One model turn sees a group of live Machine forks and can act on all of them."""

import asyncio
import contextvars
from collections import Counter, deque
from contextlib import contextmanager
import json
import os
from pathlib import Path
import queue
import re
import time
from concurrent.futures import Future
from dataclasses import replace

import jsonschema
from testflows.core import note

from . import (
    agent,
    endgame,
    game,
    knowledge,
    tasks,
    kit,
    tactics,
    review,
    recovery,
    swamp,
    lessons,
    navigation,
    providers,
)


INSTRUCTIONS = """
You control all listed alternate timelines together. Aim to ascend on at least
one. Compare their progress, diversify risks and use discoveries from one to
guide the others. Use revise_strategy when repeated failures call for a new
tactic or a successful detour is worth reusing. Compare outcomes, replace
a failed rule or retire it. Level advice follows the current objective.
Region advice follows one map sector and overrides general tactics.
Keep each branch's location, inventory, prayer and HP separate.
Check the progress report on every response. If a branch stalls, inspect the
map and change tactics: target a door or unexplored passage, search at a
different wall, or rewind. Never keep repeating the same stalled task.
On Astral, observe guest advances first. Use go for a clear lane or a
fight through a blocker. Dig verified locked doors. After a rewind use
a different move or timing. Use manual control for special threats and
let private trials auto-offer at the high altar and rewind a mismatch.
In the Sanctum use task sanctum to reach the temple perimeter. Try the assigned approaches. Use act for the random entrance, the Amulet and the return.
At the Castle use task castle with the assigned tower once inside. Use advance outside. Give each branch a
route and HP floor. Each direction advances one square after clearing its
blockers. Use act for special risks and items. Prefer aggressive descend or explore tasks of 100-250 commands
for healthy branches. Try different routes. When branches start alike,
vary timing before stairs to generate different levels. If a branch is stuck
with peaceful monsters, move to another room or return to an earlier level.
Keep the most successful branch fed and avoid rewinding its gains. Use short act sequences to fix
urgent problems, then resume long tasks. Avoid single waits and redundant
inventory checks. Keep every viable branch advancing with each batch.
A throne order starts a branch-local hunt asynchronously. Leave it alone
until the next turn reporting completion. Continue playing the other branches.
Use short batch orders. For healthy movement prefer {"branch":"p1","go":"llkkh"}.
Use a whole route up to 32 steps. Give every ready worker an order together.
When movement stalls or causes heavy damage, read the game messages and source.
Do not just restate the destination. Bypass, use a verified item, or rewind
before the loss. For a flagged retry use replan with fresh evidence and
a cutoff. End the turn for strategic review if no safe option is clear.
If a required boss blocks progress, take manual control. Keep the kill objective
through healing, movement, rewinds and turn boundaries. Probe uncertain targets,
strike one command at a time and follow the updated screen. Never abandon a
required fight because of a hit count. Rewind lethal trades, change timing,
clear interference and re-engage. Verify the kill and recover required drops.
If two attempts fail the same way, change the setup immediately. Use adapt
to test another parent. On Water use focus for earlier Fire and Air starts.
On Water cross east in connected air, one step per live map. Use the reported
bubble route. Below half HP recover while moving east when safe. Near the
center dedicate one scout to re-detection. Historical trap positions drift.
Do not send every worker to scan or recover. Use the other lanes to advance.
Check each step. On Water evaluate net HP across the next healing tick.
Accept minor hits. Keep gains and clean Wizard kills. Use ordinary portal entry.
If a recovery probe failed, take a different route. Do not repeat failed prayers.
On Fire follow your assigned role. Include all ready branches in each batch.
Use go with 4-8 directions for clear lanes. Trust the supplied inventory
until theft, equipment change, use or destruction. Skip repeated overviews.
Keep other reasons under eight words. Use batch for all game actions. Its orders each name one branch and contain
exactly one of go, act, task, throne, rewind, observe or mode.
Use {"branch":"p1","mode":"manual"} to take control at the next task boundary.
Manual mode persists across turns and rewinds. Inspect the screen after each
single act command. No routes, counted moves or hunts. Observe and rewind
remain available. Use tactical for explicit tasks without automatic exploration.
Select autonomous to release control after clearing the danger. A mode change
costs no action. Follow it with a playable order this turn. Only autonomous
branches can explore in the background. For each marked exploring, send observe:true
to collect its new screen before giving orders. Each background task spends
one action. Prioritize urgent decisions on paused branches. They run at the
same time. Include every active branch in your first batch and avoid serial
calls when possible. Example: {"orders":[{"branch":"p1","act":{"reason":"Check
inventory","commands":[{"command":"inventory"}]}}]}. Use the separate strategy
tool for reference. End the turn once the branches have spent their budgets.
"""


def diversion_route(player):
    """Require a known safe first step and evidence of a pursuer on this floor."""
    leaf = player.steps[-1]
    status = leaf.status
    if (
        leaf.asmodeus < 6
        or not status
        or status.area
        or status.hp < status.hpmax * 0.7
        or status.hunger not in ("", "Satiated")
        or set(status.conditions) - {"Lev"}
        or getattr(player.game, "code", game.BUILT_IN) == game.BUILT_IN
        or not kit.returning(player.steps)
        or "Book of the Dead" not in kit.evidence(kit.latest(player.steps)[1])[1]
    ):
        return ""
    board = player.game.screen
    start = tasks.hero_of(board)
    if not start or board.find("<"):
        return ""
    # Invisible liches may only give a touch and spell message. Treat that
    # as grounds for a reversible test, not as a positive identification.
    seen = []
    for step in reversed(player.steps[-60:]):
        if not step.status or step.status.dlvl != status.dlvl or step.status.area:
            break
        if step.command == "drop" and any(
            "Book of the Dead" in m for m in step.messages
        ):
            return ""
        seen.extend(step.messages)
    if not (
        board.find("L")
        or re.search(
            r"master lich|arch-lich|touches you|covered in frost", " ".join(seen), re.I
        )
    ):
        return ""
    if route := return_route(player):
        return route[:4]
    # Beyond the east bends continue west only over visible dry terrain.
    west = (start[0] - 1, start[1])
    if leaf.asmodeus >= 7 and tasks.at(board, west) in ".#" and west not in board.pets:
        return "h"
    return ""


def return_route(player):
    """Walk a mapped, dry path to the upstairs or the next fortress waypoint."""
    screen = player.game.screen
    status = screen.status
    if (
        not status
        or status.area
        or status.dlvl <= 1
        or status.hp < 0.7 * status.hpmax
        or status.hunger not in ("", "Satiated")
        or set(status.conditions) - {"Lev"}
        or not kit.returning(player.steps)
        or getattr(player.game, "code", game.BUILT_IN) == game.BUILT_IN
    ):
        return ""
    start = tasks.hero_of(screen)
    stairs = screen.find("<")
    if not start:
        return ""
    if any("staircase up here" in m.lower() for m in player.steps[-1].messages):
        return ""
    stage = player.steps[-1].asmodeus
    goal = stairs[0] if stairs else None
    if not goal and 6 <= stage <= 9:
        _, plan = tactics.maze_route(screen)
        # Only the verified prefix may run unattended, even if the planned
        # passage continues beyond a monster, warning or dark square.
        x, y = start
        for index, direction in enumerate(plan):
            dx, dy = tasks.ORTHOGONAL[direction]
            x, y = x + dx, y + dy
            if (x, y) in screen.pets or tasks.at(screen, (x, y)) not in ".#":
                return plan[:index]
        return plan
    if not goal and stage:
        goal = {1: (21, 12), 2: (18, 16), 3: (27, 8), 4: (32, 9), 5: (65, 12)}.get(
            stage
        )
    if not goal and not stage and swamp.eligible(status):
        notes = player.swamp_routes.get(swamp.key(player.steps, status.dlvl), {})
        if notes.get("stairs"):
            goal = tuple(notes["stairs"])
    if not stage and getattr(player, "maps", None) and (goal is None or stairs):
        hint, safe = navigation.plan(screen, player.steps, player.maps)
        if hint:
            return safe
    if len(stairs) > 1:
        return ""
    if not goal and not stage:
        goal = tactics.prior_landing(player.steps, status.dlvl)
    if not goal or goal == start:
        return ""
    # Only use confirmed terrain. The guest rechecks every square, message,
    # condition and HP before moving again. Never guess at a door or monster.
    seen = {start}
    queue = deque([(start, "")])
    while queue:
        square, path = queue.popleft()
        for target in tasks.neighbors(square):
            if target in seen or target in screen.pets:
                continue
            if tasks.at(screen, target) not in ".#<":
                continue
            seen.add(target)
            route = path + tasks.direction_to(square, target)
            if target == goal:
                return route[:32]
            queue.append((target, route))
    return ""


def converging(players):
    """Find ready siblings at the same visible square or fortress stage."""
    groups = {}
    for key, player in players:
        screen = player.game.screen
        status = screen.status
        if not status or screen.mode != "map" or "Hallu" in status.conditions:
            continue
        stage = player.steps[-1].asmodeus if player.steps else 0
        square = tasks.hero_of(screen)
        if not stage and square is None:
            continue
        place = f"fortress stage {stage}" if stage else f"square {square}"
        location = f"{status.area or 'D'}{status.dlvl} {place}"
        groups.setdefault(location, []).append(key)
    return {place: keys for place, keys in groups.items() if len(keys) > 1}


def excess_routes(active, changed, settled):
    """Compare each worker's last settled turn, including asynchronous arrivals."""
    for key in set(settled) - active.keys():
        del settled[key]
    for key, player in changed.items():
        leaf = player.steps[-1]
        old, repeats, _ = settled.pop(key, (None, 0, 0))
        if (
            not leaf.status
            or not leaf.asmodeus
            or leaf.won
            or not kit.returning(player.steps)
        ):
            continue
        lane = (leaf.status.dlvl, leaf.asmodeus)
        start = player.steps[player.first - 1]
        if not old and start.status:
            old = (start.status.dlvl, start.asmodeus)
        health = leaf.status.hp / max(1, leaf.status.hpmax)
        settled[key] = (lane, repeats + 1 if lane == old else 0, health)

    groups = {}
    for key, (lane, repeats, health) in settled.items():
        groups.setdefault(lane, []).append((health, key))
    for lane, members in groups.items():
        # Always keep the healthiest pair. A new stage gets a full turn
        # before intervention. Only release settled, replaceable workers.
        for health, key in sorted(members, reverse=True)[2:]:
            if key not in changed or not getattr(changed[key], "can_replace", False):
                continue
            repeats = settled[key][1]
            if repeats >= 2 or (repeats and health < 0.5):
                yield key, lane


class BranchWatch:
    """Track meaningful progress independently of screen refreshes and rewinds."""

    def __init__(self, player):
        self.player = player
        self.last_turn = None
        self.last_hunt = None
        self.live_turn = None
        self.stalls = 0
        self.last_run = None
        self.hp = None
        self.update()

    def update(self):
        p = self.player
        status = p.steps[-1].status
        turn = status.turn if status else None
        if p.game.name != self.last_run:
            self.hp = None
            self.stalls = 0
            self.last_run = p.game.name
            self.last_turn = None
        if turn != self.last_turn or self.last_turn is None:
            self.advanced = time.monotonic()
            self.last_turn = turn
        if not status:
            return
        heavy_loss = self.hp is not None and self.hp - status.hp >= max(
            4, status.hpmax // 10
        )
        self.hp = status.hp
        position = lessons.location(p.game.screen)
        if "map did not change" in p.last_stop:
            self.stalls += 1
        elif position and position != getattr(self, "position", None):
            self.stalls = 0
        self.position = position
        if heavy_loss:
            return "heavy damage"
        if self.stalls >= 2:
            return "repeated stall"

    def report(self, hunting=False):
        p = self.player
        # One hunt can span many monitor ticks and replay the same turns.
        hunt = p.throne_progress if hunting else None
        if hunt != self.last_hunt:
            self.last_hunt = hunt
            self.advanced = time.monotonic()
        status = p.steps[-1].status
        state = f"{p.game.name} step {len(p.steps)-1}"
        # Host-side tasks report each command before the full batch is saved.
        live = getattr(p.game, "task_progress", None)
        if live:
            count, current = live
            state += f" +{count} commands"
            status = current or status
            if status and status.turn != self.live_turn:
                self.live_turn = status.turn
                self.advanced = time.monotonic()
        else:
            self.live_turn = None
        age = int(time.monotonic() - self.advanced)
        if status:
            where = status.area or f"D{status.dlvl}"
            state += (
                f" T{status.turn} {where} XL{status.xl}/{status.exp}"
                f" HP{status.hp}/{status.hpmax}"
            )
        if self.stalls >= 2:
            state += f" STALLED {self.stalls} times, change route or rewind"
        if age >= 45:
            event = "sit" if hunting else "turn"
            state += f" no new {event} recorded for {age}s"
        return state


class ParallelSession(agent.Session):
    """Workers retain ownership of their games until the shared turn loop ends."""

    context_limit = 6

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.review = None
        self.lessons = None
        self.reviewed = set()
        self.modes = {}
        self.rolling = False
        self.draining = False
        self.workers = 0
        self.arrivals = queue.Queue()
        self.active = {}
        self.book_trial = None
        self.hunts = {}
        self.hunt_results = {}
        self.syncing = {}
        self.started = time.monotonic()
        self.model_seconds = self.sync_seconds = 0.0
        self.last_progress = 0.0
        self.high_water = {}
        self.turns_played = self.rewinds = 0
        self.progress_file = None
        self.admissions = None
        self.model_since = None
        self.tool_depth = 0
        self.sync_started = {}
        self.phase_started = {}
        self.phase_seconds = Counter()

    def play(self, player, total, per_turn):
        player.branch_key = player.game.name.rsplit("/", 1)[-1]
        complete = Future()
        self.arrivals.put(
            (player, contextvars.copy_context(), total, per_turn, complete)
        )
        complete.result()

    def round_done(self, future):
        # A round may finish early, even before it forks its first branch.
        self.arrivals.put(None)

    def coordinate(self, workers, paths_file):
        """Wait for a try or an exit per worker. Only this thread runs the SDK."""
        while workers:
            group = []
            while len(group) < workers:
                try:
                    arrival = self.arrivals.get(
                        timeout=0.5 if self.rolling and group else None
                    )
                except queue.Empty:
                    break
                if arrival is None:
                    workers -= 1
                else:
                    group.append(arrival)
            if not group:
                break
            self.errors = {}
            self.group = group
            self.workers = workers
            try:
                if not self.finished:
                    self.runner.run(self.play_group(group, paths_file))
            except Exception as error:
                self.failed = True
                for *_, complete in group:
                    complete.set_exception(error)
            else:
                for player, *_, complete in group:
                    if player.branch_key in self.errors:
                        complete.set_exception(self.errors[player.branch_key])
                    else:
                        complete.set_result(None)
            finally:
                workers = self.workers
                self.active.clear()
                self.group = None

    def instructions(self):
        system, tools = super().instructions()
        properties = {
            t["name"]: t["inputSchema"]
            for t in tools
            if t["name"] not in ("strategy", "source")
        }
        properties["mode"] = dict(
            type="string", enum=["manual", "tactical", "autonomous"]
        )
        properties["observe"] = {"type": "boolean", "enum": [True]}
        if self.driven:
            properties["go"] = dict(
                type="string",
                pattern="^[hjklyubn]{1,32}$",
                description="Advance along this path, stopping for hazards. Use act for low HP, special terrain or stairs.",
            )
        properties["branch"] = {"type": "string"}
        order = dict(
            type="object",
            properties=properties,
            required=["branch"],
            additionalProperties=False,
            minProperties=2,
            maxProperties=2,
        )
        batch = dict(
            type="function",
            name="batch",
            description="Execute one order per branch concurrently. Branch names must be unique.",
            inputSchema=dict(
                type="object",
                properties={"orders": dict(type="array", items=order, minItems=1)},
                required=["orders"],
            ),
        )
        return system + INSTRUCTIONS, [
            batch,
            *(
                [review.TOOL, review.FOCUS, review.REVISE, lessons.REPLAN]
                if self.review
                else []
            ),
            *(t for t in tools if t["name"] in ("strategy", "source")),
        ]

    async def together(self, jobs):
        # Let all outstanding Machine operations finish before releasing any fork.
        jobs = list(jobs)
        keys = [key for key, _ in jobs]
        tasks = [
            asyncio.create_task(job, context=self.contexts[key].copy())
            for key, job in jobs
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for i, (key, result) in enumerate(zip(keys, results)):
            if isinstance(result, Exception):
                self.errors[key] = result
                self.active.pop(key, None)
                note(f"Branch {key} stopped: {result}")
                results[i] = agent.text(f"Branch stopped: {result}", error=True)
            elif isinstance(result, BaseException):
                raise result
        return results

    def progress(self):
        rows = []
        for key, player in self.active.items():
            phase = self.saving.get(key, self.phase)
            hunting = key in self.hunts and key not in self.saving
            if hunting:
                count, limit = player.throne_progress
                phase = f"throne {count}/{limit}"
            elif phase == "playing":
                if key in self.pending:
                    phase = "result ready" if self.pending[key].done() else "exploring"
                elif player.budget <= 0:
                    phase = "budget spent"
                elif key in self.paused:
                    phase = "needs decision"
                else:
                    phase = "agent control"
            if key in self.phase_started:
                phase += f" for {time.monotonic() - self.phase_started[key]:.1f}s"
            rows.append(
                f"{key}: {self.watches[key].report(hunting)} ({phase}, {self.mode(key)})"
            )
        return "\n".join(rows)

    def report_metrics(self):
        """Count each branch turn once, even across rewinds and monitor ticks."""
        if not self.progress_file:
            return
        now = time.time()
        branches = {}
        for key, player in self.active.items():
            live = getattr(player.game, "task_progress", None)
            status = (live and live[1]) or player.steps[-1].status
            if not status:
                continue
            base = player.steps[player.first - 1].status
            previous, rewinds, last, hunts = self.high_water.get(
                key, (base.turn if base else status.turn, 0, 0, None)
            )
            hunt = player.throne_progress if key in self.hunts else None
            if status.turn > previous or (hunt and hunt[0] > 0 and hunt != hunts):
                self.last_progress = last = now
            self.turns_played += max(0, status.turn - previous)
            self.rewinds += max(0, player.rewound - rewinds)
            self.high_water[key] = (
                max(previous, status.turn),
                player.rewound,
                last,
                hunt,
            )
            branches[key] = dict(
                run=player.game.name,
                turn=status.turn,
                area=status.area or f"D{status.dlvl}",
                hp=status.hp,
                phase=(
                    f"throne {hunt[0]}/{hunt[1]}"
                    if hunt and key not in self.saving
                    else self.saving.get(key, self.phase)
                ),
                phase_seconds=(
                    round(time.monotonic() - self.phase_started[key], 2)
                    if key in self.phase_started
                    else None
                ),
                last_progress=last,
            )
        clock = time.monotonic()
        elapsed = max(1, clock - self.started)
        model = self.model_seconds + (
            clock - self.model_since if self.model_since is not None else 0
        )
        syncing = self.sync_seconds + sum(
            clock - start for start in self.sync_started.values()
        )
        phases = self.phase_seconds.copy()
        for key, started in self.phase_started.items():
            phases[self.saving[key]] += clock - started
        report = dict(
            sync_phase_seconds={
                name: round(seconds, 3) for name, seconds in phases.items()
            },
            pid=os.getpid(),
            updated=now,
            last_progress=self.last_progress,
            turns=self.turns_played,
            turns_per_minute=round(60 * self.turns_played / elapsed, 2),
            productive=sum(now - b["last_progress"] <= 120 for b in branches.values()),
            rewinds=self.rewinds,
            model_seconds=round(model, 2),
            sync_branch_seconds=round(syncing, 2),
            branches=branches,
        )
        tmp = self.progress_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(report, indent=2) + "\n")
        tmp.replace(self.progress_file)
        if self.journal:
            self.journal.write("progress", **report)

    async def monitor(self):
        while True:
            await asyncio.sleep(20)
            self.report_metrics()
            note("Branch progress\n" + self.progress())

    @staticmethod
    def safe_to_explore(p):
        """Recheck the current branch after every explorer task, including rewinds."""
        status = p.game.screen.status
        return bool(
            status
            and not status.area
            and not tactics.quest_lead(p.steps)
            and not kit.returning(p.steps)
            and not agent.throne_visible(p.game.screen)
            and not agent.on_throne(p.steps)
            and 0 < status.dlvl < 20
            and status.hp >= 0.5 * status.hpmax
            and status.hunger not in ("Hungry", "Weak", "Fainting", "Fainted")
            and not set(status.conditions)
            & {"FoodPois", "TermIll", "Stone", "Slime", "Strngl"}
        )

    def mode(self, key):
        """Control belongs to a live branch, independent of model turns."""
        return self.modes.get(key, "autonomous" if self.background else "tactical")

    def set_mode(self, key, mode, reason):
        previous = self.mode(key)
        self.modes[key] = mode
        if previous != mode and self.journal:
            self.journal.write(
                "control_mode", branch=key, previous=previous, mode=mode, reason=reason
            )

    def assess(self, key):
        """Check the outcome of foreground and background actions alike."""
        reason = self.watches[key].update()
        if reason:
            self.set_mode(key, "manual", reason)

    def launch(self, keys):
        for key in keys:
            p = self.active[key]
            if (
                getattr(p, "wait_probe", False)
                and self.background
                and self.mode(key) == "autonomous"
                and key not in self.pending
                and key not in self.syncing
                and key not in self.hunts
                and not p.over()
                and p.budget >= 2
                and p.rewinds < agent.REWINDS
                and getattr(p.game, "unpublished", False) is True
                and p.game.screen.status
                and p.game.screen.status.area == "Water"
                and recovery.stable(p.game.screen.status)
                and recovery.injured(p.game.screen.status)
            ):
                # One reversible wait tests actual incoming damage, even
                # when a nearby glyph would otherwise prevent any rest.
                p.wait_probe = False
                self.pending[key] = asyncio.create_task(
                    self.recover(key, p, {"command": "wait"}),
                    context=self.contexts[key].copy(),
                )
                note(f"Testing one Water wait on {key}")
                continue
            if (
                not self.background
                or self.mode(key) != "autonomous"
                or getattr(p, "experiment", None)
                or key in self.hunts
                or key in self.syncing
                or key in self.pending
                or key in self.paused
                or (
                    self.lessons
                    and (key in self.lessons.blocked or key in self.lessons.alerts)
                )
                or not p.driven
                or p.over()
            ):
                continue
            if agent.supply_here(p.steps) and kit.returning(p.steps):
                status = p.game.screen.status
                if (
                    p.budget >= 2
                    and getattr(p.game, "unpublished", False) is True
                    and status.hp * 2 >= status.hpmax
                    and not set(status.conditions) - {"Fly"}
                    and agent.useful_drop(p.steps, p.identified)
                ):
                    p.background_actions += 1
                    self.pending[key] = asyncio.create_task(
                        p.act(
                            dict(
                                commands=[dict(command="pickup")],
                                reason="Collect a verified endgame supply before moving.",
                            )
                        ),
                        context=self.contexts[key].copy(),
                    )
                else:
                    self.paused.add(key)
                continue
            if (
                self.workers > 1
                and self.book_trial not in self.active
                and p.budget >= 3
                and p.rewinds < agent.REWINDS
                and getattr(p.game, "unpublished", False) is True
                and (path := diversion_route(p))
            ):
                self.book_trial = key
                self.pending[key] = asyncio.create_task(
                    self.divert(key, p, path), context=self.contexts[key].copy()
                )
                continue
            if (
                temple := getattr(p, "astral_temple", None)
            ) and p.game.screen.status.area == "Astral Plane":
                if (
                    p.budget >= 2
                    and getattr(p.game, "unpublished", False) is True
                    and p.rewinds < agent.REWINDS
                    and kit.returning(p.steps)
                    and not set(p.game.screen.status.conditions)
                    - {"Lev", "Fly", "Blind"}
                    and (
                        path := endgame.astral_path(
                            p.game.screen, temple, avoid=p.failed_moves()
                        )
                    )
                ):
                    self.pending[key] = asyncio.create_task(
                        self.push_temple(key, p, temple, path),
                        context=self.contexts[key].copy(),
                    )
                    note(f"Astral {key} toward {temple}: {path}")
                continue
            if p.budget < 2 or agent.supply_here(p.steps):
                continue
            screen = p.game.screen
            if recovery.injured(screen.status):
                if (
                    p.rewinds < agent.REWINDS
                    and (screen.status.area != "Water" or p.recovery_lane is not None)
                    and (order := recovery.order(screen, p.steps, p.recovery_lane))
                    and recovery.key(p.steps, order) not in p.recovery_misses
                ):
                    self.pending[key] = asyncio.create_task(
                        self.recover(key, p, order), context=self.contexts[key].copy()
                    )
                    note(f"Recovery on {key}: {order}")
                continue
            if (
                not p.last_stop
                and screen.status
                and "Lev" in screen.status.conditions
                and screen.status.hp * 2 >= screen.status.hpmax
                and screen.status.hunger in ("", "Satiated")
                and (chop := tactics.door_chop(screen, p.steps))
            ):
                self.pending[key] = asyncio.create_task(
                    self.chop_door(key, p, chop), context=self.contexts[key].copy()
                )
                continue
            path = return_route(p) if not p.last_stop else ""
            if not path and not self.safe_to_explore(p):
                continue
            self.pending[key] = asyncio.create_task(
                self.explore(key, p, path), context=self.contexts[key].copy()
            )
            note(f"Background exploration launched on {key}")

    async def push_temple(self, key, player, temple, path):
        """Hold the fork until the guest stops. Retry once from a live safe entry."""
        for attempt in range(2):
            start = len(player.steps) - 1
            before = player.steps[start]
            rewound = player.rewound
            player.background_actions += 1
            result = await player.task(
                dict(
                    task="advance",
                    path=path,
                    reserve_ray=bool(endgame.astral_wand(player.steps)),
                    limit=12,
                    hp_below=min(0.22, before.status.hp / (2 * before.status.hpmax)),
                    reason=f"Press {temple} via {path}, retain the nearest surviving square.",
                )
            )
            last = player.steps[-1]
            if player.over() or not last.status or last.status.area != "Astral Plane":
                break
            if last.plane_square == endgame.TEMPLES[temple][-1]:
                self.paused.add(key)
                break
            if player.rewound == rewound:
                danger = set(last.status.conditions) & tasks.DANGER_CONDITIONS
                costly = before.status.hp - last.status.hp >= before.status.hpmax // 4
                if not danger and not (
                    costly and last.plane_square == before.plane_square
                ):
                    if (
                        last.plane_square == before.plane_square
                        or player.last_stop != "advance complete"
                    ) and not agent.supply_here(player.steps):
                        self.paused.add(key)
                    break
                landing = endgame.astral_landing(player.steps, start, temple)
                if landing is None or player.rewinds >= agent.REWINDS:
                    self.paused.add(key)
                    break
                result = await player.rewind(
                    dict(
                        step=landing,
                        reason="Undo lethal or costly blocked Astral attack.",
                    )
                )
            self.paused.add(key)
            if attempt or player.budget < 2 or player.rewinds >= agent.REWINDS:
                break
            # A restored machine has the same dice. Change the actual first move.
            if player.discarded_direction not in tasks.STEPS:
                break
            path = endgame.astral_path(
                player.game.screen, temple, avoid=player.failed_moves()
            )
            if not path:
                break
        return result

    async def recover(self, key, player, order):
        """Evaluate one Water healing interval while checking immediate threats."""
        origin = len(player.steps) - 1
        start = player.steps[origin].status
        trial = start.area == "Water" and start.xl >= 10
        initial = recovery.key(player.steps, order)
        for attempt in range(5):
            index = len(player.steps) - 1
            before = player.steps[index].status
            prior = player.game.screen if order["command"] == "move" else None
            mark = recovery.key(player.steps, order)
            rewound = player.rewound
            player.background_actions += 1
            result = await player.act(
                dict(
                    commands=[order],
                    reason=(
                        "Test a healing interval."
                        if order["command"] == "wait"
                        else "Evade inside bubble to recover HP."
                    ),
                )
            )
            after = player.steps[-1].status
            if player.rewound != rewound or player.over() or not after:
                player.recovery_misses.add(mark)
                break
            if len(player.steps) <= index + 1 or (before.area, before.dlvl) != (
                after.area,
                after.dlvl,
            ):
                break
            if trial:
                unsafe = (
                    not recovery.stable(after)
                    or recovery.lost_item(player.steps[index + 1 :])
                    or start.hp - after.hp > min(8, start.hp // 4)
                    or any(
                        "engulf" in m.lower() or "wraps itself" in m.lower()
                        for step in player.steps[index + 1 :]
                        for m in step.messages
                    )
                )
                finished = (
                    after.turn // 3 > start.turn // 3
                    or player.budget <= 1
                    or attempt == 4
                    or self.mode(key) != "autonomous"
                )
                if not unsafe and not finished:
                    # A speed bonus can give more than one command per game turn.
                    # An inexpensive hit before a healing tick is not a failed trial.
                    diagonal = None
                    if getattr(player, "crossing_role", None) == "wait":
                        diagonal = {"n": "y", "y": "n", "u": "b", "b": "u"}.get(
                            order.get("direction"), "n"
                        )
                    next_order = recovery.order(
                        player.game.screen,
                        player.steps,
                        player.recovery_lane,
                        diagonal=diagonal,
                    )
                    if next_order or order["command"] == "wait":
                        order = next_order or {"command": "wait"}
                        continue
                better = prior and recovery.improved_cover(
                    prior, player.game.screen, order
                )
                if unsafe or (after.hp < start.hp and not better):
                    player.recovery_misses.add(initial)
                    if player.rewinds < agent.REWINDS:
                        result = await player.rewind(
                            dict(
                                step=origin,
                                reason="Water recovery lost ground. Change tactics.",
                            )
                        )
                else:
                    self.assess(key)
                break
            if (
                (
                    after.hp < before.hp
                    and not (
                        prior
                        and recovery.improved_cover(prior, player.game.screen, order)
                    )
                )
                or not recovery.stable(after)
                or recovery.lost_item(player.steps[index + 1 :])
            ):
                player.recovery_misses.add(mark)
                if player.rewinds < agent.REWINDS:
                    result = await player.rewind(
                        dict(step=index, reason="Recovery unsafe. Change route.")
                    )
                break
            self.assess(key)
            if (
                player.budget <= 1
                or key in self.collecting
                or self.mode(key) != "autonomous"
                or player.last_stop
                or after.hp > before.hp
                or not (
                    order := recovery.order(
                        player.game.screen, player.steps, player.recovery_lane
                    )
                )
                or recovery.key(player.steps, order) in player.recovery_misses
            ):
                break
        self.paused.add(key)
        return result

    async def divert(self, key, player, path):
        """Drop the Book on one fork and leave the square before returning control."""
        self.paused.add(key)
        if player.steps[-1].inventory is None:
            player.inventory_dirty = True
            await player.audit()
        letter = tactics.book_diversion(player.steps)
        if not letter or not diversion_route(player).startswith(path):
            self.book_trial = None
            return agent.text(
                "Book trial skipped after inventory or route changed.\n"
                + player.describe()
            )
        before = len(player.steps) - 1
        start = tasks.hero_of(player.game.screen)
        hp = player.steps[-1].status.hp
        player.background_actions += 1
        result = await player.act(
            dict(
                commands=[dict(command="drop", item=letter)],
                reason="Book diversion: leave the Book of the Dead behind for pursuing liches.",
            )
        )
        if len(player.steps) <= before + 1:
            return result  # death recovery has already rewound this fork
        dropped = player.steps[before + 1]
        if dropped.command != "drop" or not any(
            re.search(r"you drop .*book of the dead", m, re.I) for m in dropped.messages
        ):
            return result
        # The drop costs a turn. A monster may now occupy the intended path.
        if not player.over() and tasks.hero_of(player.game.screen) == start:
            player.background_actions += 1
            result = await player.task(
                dict(
                    task="route",
                    path=path,
                    return_route=True,
                    reason="Book diversion: step away along the verified passage.",
                )
            )
        if len(player.steps) <= before + 1:
            return result
        player.inventory_dirty = True
        await player.audit()
        end = tasks.hero_of(player.game.screen)
        leaf = player.steps[-1]
        kept = bool(
            end
            and end != start
            and not player.over()
            and leaf.status
            and leaf.status.hp >= max(hp * 0.85, leaf.status.hpmax * 0.7)
            and leaf.inventory
            and kit.returning(player.steps)
            and "Book of the Dead" not in kit.evidence(leaf.inventory)[1]
            and not set(leaf.status.conditions) - {"Lev"}
        )
        if self.journal:
            self.journal.write(
                "book_diversion",
                branch=key,
                start=start,
                end=end,
                hp_before=hp,
                hp_after=leaf.status.hp if leaf.status else None,
                kept=kept,
            )
        if kept:
            player.save_progress("Book diversion cleared a passage")
            result = agent.text(
                "Book left behind. Amulet verified. Continue the return.\n"
                + player.describe()
            )
        else:
            result = await player.rewind(
                dict(step=before, reason="Undo blocked or costly Book diversion.")
            )
        self.assess(key)
        return result

    async def chop_door(self, key, player, chop):
        """Try one swing and return the result for safety and equipment review."""
        player.background_actions += 1
        result = await player.act(
            dict(commands=[chop], reason="Chop the locked fortress door.")
        )
        self.assess(key)
        self.paused.add(key)
        return result

    async def explore(self, key, player, path=""):
        if path:
            player.background_actions += 1
            result = await player.task(
                dict(
                    task="route",
                    path=path,
                    return_route=True,
                    reason="Follow mapped return route while planning.",
                )
            )
            self.assess(key)
            self.paused.add(key)
            return result
        # Continue while the model plans, leaving one action for its decision.
        while player.budget > 1:
            player.background_actions += 1
            preparing = kit.prepare(player.steps)
            result = await player.task(
                dict(
                    reason=f"Explore {key} while the agent plans.",
                    task="explore" if preparing else "descend",
                    style="aggressive",
                    limit=100,
                    hp_below=0.5,
                    until=["level"],
                    topics=["thrones", "wishing"],
                )
            )
            self.assess(key)
            if (
                player.over()
                or self.mode(key) != "autonomous"
                or player.last_stop != "played 100 commands"
                or not self.safe_to_explore(player)
            ):
                self.paused.add(key)
                break
            if key in self.collecting:
                break
        return result

    async def order(self, key, action, args):
        if key in self.syncing:
            return agent.text("Branch still synchronizing. Order skipped.", error=True)
        if key in self.hunts:
            return agent.text(
                "Throne hunt reserved this branch. Order skipped. Continue with other branches."
            )
        if action == "mode":
            if args == "autonomous" and not self.background:
                return agent.text(
                    "Background disabled. Use tactical or manual.", error=True
                )
            self.set_mode(key, args, "controller request")
            if key in self.pending:
                # Drain the current guest task without cancelling a Machine write.
                return await self.order(key, "observe", True)
            if args == "autonomous":
                self.paused.discard(key)
            return agent.text(f"{key} now {args}. Continue this turn.")
        if key in self.pending:
            self.collecting.add(key)
            try:
                result = await self.pending.pop(key)
            finally:
                self.collecting.discard(key)
            if action != "observe":
                result["content"][0]["text"] = (
                    "State changed. Order skipped. Latest exploration:\n"
                    + result["content"][0]["text"]
                )
            return result
        player = self.active[key]
        if self.mode(key) == "manual" and action not in ("observe", "rewind"):
            commands = args.get("commands", []) if action == "act" else []
            if (
                len(commands) != 1
                or commands[0]["command"] in {"run", "rush", "go", "travel"}
                or commands[0].get("count", 1) != 1
            ):
                return agent.text(
                    "Manual control: send one act command without repeats, observe, rewind or change mode.",
                    error=True,
                )
        if action == "throne" and player.budget > 0 and not player.over():
            if (
                self.rolling
                and self.hunts
                and tactics.RELICS <= kit.milestones(kit.latest(player.steps)[1])
            ):
                return agent.text(
                    "Another branch is hunting for a wish. Advance this branch toward the next objective instead."
                )
            if self.rolling:
                optional = tactics.RELICS <= kit.milestones(kit.latest(player.steps)[1])
                if optional and self.workers == 1:
                    return agent.text(
                        "Last worker in this batch. Leave the optional throne and continue the route."
                    )
                player.finish_hunt_early = lambda: self.draining or (
                    optional and self.workers == 1
                )
            self.paused.add(key)
            player.throne_progress = (0, args.get("attempts", agent.THRONE_ATTEMPTS))
            self.hunts[key] = asyncio.create_task(
                player.throne(args), context=self.contexts[key].copy()
            )
            return agent.text("Throne hunt started. Continue with other branches.")
        if action == "observe":
            return agent.text(player.describe())
        if (
            action == "go"
            and getattr(player, "fire_role", None)
            and player.game.screen.status.area == "Fire"
        ):
            # Guest advance enforces a half-health floor on legacy disks.
            # Explicit moves still stop immediately on damage or a hazard.
            action, args = "act", dict(
                commands=[dict(command="move", direction=d) for d in args[:8]],
                reason=f"Cross Fire {args[:8]}.",
            )
        if action == "go":
            action, args = "task", dict(
                task="advance", path=args, reason=f"Advance {args}."
            )
        move = lessons.direction(action, args)
        tracking = self.lessons and move and player.budget > 0 and not player.over()
        if tracking:
            screen = player.game.screen
            place = lessons.location(screen)
            hp = screen.status.hp if place else None
            start = len(player.steps)
            retry = self.lessons.blocked.get(key) == (place, move)
            if warning := self.lessons.guard(key, screen, move):
                self.paused.add(key)
                return agent.text(warning, error=True)
            if retry:
                # Bound a reviewed retry to a single movement, preserving
                # any preceding item commands in an explicit sequence.
                if action == "task":
                    args = dict(args, path=move)
                else:
                    first = next(
                        i
                        for i, c in enumerate(args["commands"])
                        if c["command"] == "move"
                    )
                    args = dict(args, commands=args["commands"][: first + 1])
        if action == "task" and self.watches[key].stalls >= 2 and not tracking:
            return agent.text(
                "Repeated map stall. Read source for the obstacle, then change action or rewind.",
                error=True,
            )
        self.paused.discard(key)
        player.last_stop = ""
        result = await getattr(player, action)(args)
        self.assess(key)
        if tracking:
            row = self.lessons.record(key, player, place, hp, move, start)
            if retry and place == lessons.location(player.game.screen):
                self.set_mode(key, "manual", "reviewed retry failed to advance")
            if row:
                self.set_mode(key, "manual", "costly move or repeated blockage")
                if self.journal:
                    self.journal.write("lesson", **row)
                result["content"][0]["text"] += (
                    "\nReview now: "
                    + self.lessons.alerts[key]
                    + " Compare bypass, item or rewind. Call replan only for a justified retry."
                )
        if player.last_stop and not player.last_stop.startswith("played "):
            self.paused.add(key)
        return result

    async def dispatch(self, key, action, args):
        result = await self.order(key, action, args)
        # Resume this branch immediately, even if other orders are still running.
        self.launch([key])
        return result

    def pause_model_clock(self):
        if self.model_since is not None:
            self.model_seconds += time.monotonic() - self.model_since
            self.model_since = None

    async def call(self, name, args):
        self.pause_model_clock()
        self.tool_depth += 1
        try:
            return await self.handle_call(name, args)
        finally:
            self.tool_depth -= 1
            if not self.tool_depth:
                self.model_since = time.monotonic()

    async def handle_call(self, name, args):
        async with self.lock:
            if not self.active or name not in self.validators:
                return agent.text("No such active tool", error=True)
            try:
                self.validators[name].validate(args)
            except jsonschema.ValidationError as error:
                return agent.text(error.message, error=True)
            if name == "revise_strategy" and self.review:
                key = args["branch"]
                if (
                    key not in self.active
                    or key in self.pending
                    or key in self.syncing
                    or key in self.hunts
                ):
                    return agent.text("Choose a settled active branch.", error=True)
                player = self.active[key]
                scope = review.strategy_keys(player.steps, player.game.screen).get(
                    args["scope"]
                )
                if not scope:
                    return agent.text(
                        "No stable position for this scope. Try level scope after observing the map.",
                        error=True,
                    )
                tactic = args["tactic"].strip()
                if (args["action"] == "set" and len(tactic) < 8) or (
                    args["action"] == "retire" and tactic
                ):
                    return agent.text(
                        "Provide a tactic with cutoff to set, or an empty tactic to retire.",
                        error=True,
                    )
                value = f"{tactic} Evidence: {args['evidence']}" if tactic else ""
                if self.review.save_strategy:
                    await asyncio.to_thread(self.review.save_strategy, scope, value)
                if value:
                    self.review.strategies[scope] = value
                else:
                    self.review.strategies.pop(scope, None)
                if self.journal:
                    self.journal.write("strategy_revision", location=scope, **args)
                return agent.text(
                    f"Strategy {args['action']} for {scope}. Compare results on matching branches."
                )
            if name == "replan" and self.lessons:
                key = args["branch"]
                if (
                    key not in self.active
                    or key in self.pending
                    or key in self.syncing
                    or key in self.hunts
                ):
                    return agent.text("Choose an idle active branch.", error=True)
                if not self.lessons.permit(key, self.active[key].game.screen, args):
                    return agent.text(
                        "No matching blocked move or already approved.", error=True
                    )
                if self.journal:
                    self.journal.write("replan", **args)
                return agent.text(
                    "One retry allowed. Check the outcome before another move."
                )
            if name == "focus" and self.review:
                if self.review.adjust(**args):
                    if self.journal:
                        self.journal.write("focus", **args)
                    return agent.text(
                        f"Future worker target now {args['workers']} for future starts. Keep playing active branches."
                    )
                return agent.text(
                    "Use 0–7 for earlier starts from Water, healthy Air retries into Fire or active Air recovery or 0–5 for armed Asmodeus approaches.",
                    error=True,
                )
            if name == "adapt" and self.review:
                if self.review.propose(args):
                    return agent.text(
                        "Queued for one available non-leading worker this batch. Continue active branches."
                    )
                return agent.text(
                    "Choose a listed parent and wait for the current experiment to finish.",
                    error=True,
                )
            if name == "source":
                return await next(iter(self.active.values())).source(args)
            if name == "strategy":
                return await next(iter(self.active.values())).strategy(args)
            orders = args["orders"]
            keys = [order["branch"] for order in orders]
            if len(set(keys)) != len(keys) or not set(keys) <= self.active.keys():
                return agent.text(
                    "Use each active branch at most once: " + ", ".join(self.active),
                    error=True,
                )
            jobs = []
            for key, order in zip(keys, orders):
                action = next(k for k in order if k != "branch")
                jobs.append((key, self.dispatch(key, action, order[action])))
            note(f"Dispatching {len(jobs)} concurrent orders: {', '.join(keys)}")
            replies = await self.together(jobs)
            arrivals = await self.admit_ready()
            status = ", ".join(self.pending) or "none"
            return agent.text(
                f"Exploring now (use observe): {status}\n{self.progress()}\n"
                + "\n\n".join(
                    f"Branch {key}: " + reply["content"][0]["text"]
                    for key, reply in zip(keys, replies)
                )
                + arrivals
            )

    def assign_tower(self, player, shared):
        """Balance active scouts, retaining their objectives across model turns."""
        if not player.at_castle():
            return ""
        layout = shared.castle_key(player.steps)
        choices = shared.tower_choices(layout)
        if (
            not player.castle_layout
            or player.castle_layout != layout
            or player.tower not in choices
        ):
            counts = Counter(
                p.tower
                for p in self.active.values()
                if p is not player and p.castle_layout == layout and p.castle_layout
            )
            player.tower = min(choices, key=lambda t: counts[t])
            player.castle_layout = layout
        if "wand of wishing" in kit.evidence(kit.latest(player.steps)[1])[
            1
        ] or kit.returning(player.steps):
            return ""
        target = tasks.TOWERS[player.tower]
        if tasks.hero_of(player.game.screen) == target:
            return f"At {player.tower} target {target}. Inspect or loot here with act. "
        return f"Assigned tower {player.tower} at {target}. Use task castle inside. "

    def invite(self, key, player, budgets, remaining, per_turn, shared, prompt, dip=""):
        """Give a ready branch its budget and show the screen that orders apply to."""
        budgets[key] = player.budget = min(per_turn, remaining[key])
        player.rewinds = 0
        player.turn_first = len(player.steps)
        player.castle_depth = shared.castle_depth
        player.maps = shared.maps
        if self.review:
            player.strategies = self.review.strategies
        player.plane_clues = shared.plane_clues
        status = player.game.screen.status
        if (
            status
            and status.area == "Fire"
            and key not in self.modes
            and getattr(player, "crossing_role", None) in ("intercept", "after Wizard")
        ):
            self.set_mode(key, "manual", "Fire interception or post-kill crossing")
        if (
            status
            and status.area == "Water"
            and recovery.injured(status)
            and getattr(player, "crossing_role", None) not in ("duel", "east", "scout")
            and player.recovery_lane is None
            and recovery.order(player.game.screen, player.steps) is not None
        ):
            # Keep half the branches available for independent controller tactics.
            probes = [
                p
                for p in self.active.values()
                if getattr(p, "recovery_lane", None) is not None
            ]
            used = {
                p.recovery_lane
                for p in probes
                if p.steps[-1].plane_square == player.steps[-1].plane_square
            }
            player.recovery_lane = next(
                (
                    i
                    for i in range(4)
                    if i not in used
                    and len(probes) < min(4, max(1, self.workers // 2))
                    and recovery.order(player.game.screen, player.steps, i)
                ),
                None,
            )
        if status and status.area == "Fire" and not getattr(player, "fire_role", None):
            used = Counter(getattr(p, "fire_role", None) for p in self.active.values())
            player.fire_role = min(endgame.FIRE_ROLES, key=lambda role: used[role])
        if swamp.eligible(player.game.screen.status) and kit.returning(player.steps):
            player.swamp_routes.update(shared.swamp_routes)
            if player.swamp_role is None:
                used = Counter(
                    getattr(p, "swamp_role", None) for p in self.active.values()
                )
                slots = Counter(swamp.ROLES)
                player.swamp_role = min(
                    slots, key=lambda role: used[role] / slots[role]
                )
        if not hasattr(player, "approach"):
            counts = Counter(getattr(p, "approach", None) for p in self.active.values())
            player.approach = min(("center", "north", "south"), key=lambda a: counts[a])
        player.ready = time.monotonic()
        if self.lessons and (hint := self.lessons.hint(player.game.screen)):
            prompt.append(
                f"Branch {key} nearby risks from alternate timelines:\n{hint}"
            )
            # A nearby loss in another timeline is advice. Only this
            # worker's own blockage should stop a reversible temple push.
            if key not in self.reviewed and not getattr(player, "astral_temple", None):
                self.lessons.alerts.setdefault(key, hint)
                self.reviewed.add(key)
        prompt.append(
            f"Branch {key}, step {len(player.steps)-1}, rewind floor {player.first-1}, "
            f"{player.budget} actions. Control: {self.mode(key)}. {dip}\n"
            + (
                f"Test on this branch only: {player.experiment['tactic']}\n"
                if getattr(player, "experiment", None)
                else ""
            )
            + player.describe()
            + "\n"
            + (
                f"Assigned Sanctum approach {player.approach}. "
                if tactics.sanctum_stage(player.steps)
                and not kit.returning(player.steps)
                else ""
            )
            + self.assign_tower(player, shared)
            + shared.castle_notes(player.steps)
            + "\n"
            + "\n".join(kit.latest(player.steps)[1] or [])
            + "\n"
            + tactics.inventory_hints(kit.latest(player.steps)[1], shared.identified)
            + "\n"
            + tactics.escape_plan(player.steps, shared.identified)
            + (
                "\nPrepare here: gain XL, improve AC and secure missing kit."
                if not player.at_castle()
                and not tactics.wizard_floor(player.steps)
                and not tactics.sanctum_stage(player.steps)
                and not kit.returning(player.steps)
                and kit.prepare(player.steps)
                else ""
            )
        )

    async def admit_ready(self):
        """Offer late arrivals in the next tool response of the same model turn."""
        if not self.admissions:
            return ""
        budgets, remaining, per_turn, filename = self.admissions
        await self.refill(remaining)
        await asyncio.sleep(0)
        await self.collect_sync(remaining)
        ready = (
            self.active.keys()
            - budgets.keys()
            - self.syncing.keys()
            - self.hunts.keys()
        )
        if not ready:
            return ""
        prompt = ["New branches ready. Include these in your next batch."]
        shared = knowledge.load(filename)
        for key in sorted(ready):
            self.invite(
                key, self.active[key], budgets, remaining, per_turn, shared, prompt
            )
        self.launch(ready)
        note(f"Added ready branches during turn: {', '.join(sorted(ready))}")
        return "\n\n" + "\n\n".join(prompt)

    async def refill(self, remaining):
        """Release completed games and admit ready replacements between turns."""
        for arrival in self.group.copy():
            player, *_, complete = arrival
            key = player.branch_key
            if (
                key in self.active
                or key in self.hunts
                or key in self.syncing
                or (self.admissions and key in self.admissions[0])
            ):
                continue
            self.group.remove(arrival)
            self.modes.pop(key, None)
            if self.lessons:
                self.lessons.clear(key)
                self.reviewed.discard(key)
            for cache in (
                self.contexts,
                self.watches,
                remaining,
                self.hunt_results,
                self.saving,
            ):
                cache.pop(key, None)
            error = self.errors.pop(key, None)
            if error:
                complete.set_exception(error)
            else:
                complete.set_result(None)

        added = []
        while True:
            try:
                arrival = self.arrivals.get_nowait()
            except queue.Empty:
                break
            if arrival is None:
                self.workers -= 1
                continue
            self.group.append(arrival)
            player, context, total, _, _ = arrival
            key = player.branch_key
            self.active[key] = player
            self.contexts[key] = context
            remaining[key] = total
            self.watches[key] = BranchWatch(player)
            await self.start(player)
            added.append(key)
        if added:
            if self.rolling:
                for key in added:
                    self.queue_sync(key, self.active[key].audit())
            else:
                await self.together((k, self.active[k].audit()) for k in added)

    def queue_sync(self, key, work):
        """A busy branch stays reserved until its own terminal work finishes."""
        self.saving[key] = "checking kit"
        self.syncing[key] = asyncio.create_task(work, context=self.contexts[key].copy())

    async def collect_sync(self, remaining, drain=False):
        for key, job in list(self.syncing.items()):
            if not drain and not job.done():
                continue
            try:
                await job
                if remaining[key] <= 0 or self.active[key].over():
                    self.active.pop(key, None)
            except Exception as error:
                self.errors[key] = error
                self.active.pop(key, None)
                note(f"Branch {key} synchronization failed: {error}")
            finally:
                self.syncing.pop(key)
                self.saving.pop(key, None)

    async def play_group(self, group, paths_file):
        self.draining = False
        self.modes.clear()
        if self.review:
            self.lessons = lessons.Lessons(paths_file)
        self.paused = set()
        remaining = {}
        self.contexts = {}
        for player, context, total, per_turn, _ in group:
            key = player.branch_key
            self.active[key] = player
            self.contexts[key] = context
            remaining[key] = total
        for player in self.active.values():
            await self.start(player)
        if not self.rolling:
            await self.together((k, p.audit()) for k, p in self.active.items())
        self.watches = {key: BranchWatch(p) for key, p in self.active.items()}
        self.saving = {}
        self.phase = "preparing"
        if self.rolling:
            self.progress_file = Path(str(paths_file) + ".progress.json")
            for key, player in self.active.items():
                self.queue_sync(key, player.audit())
        monitor = asyncio.create_task(self.monitor())
        try:
            await self.turns(remaining, per_turn, paths_file)
        finally:
            # A Machine operation running in a worker thread must finish
            # before TestFlows releases its run, even on provider failure.
            self.draining = True
            await self.collect_hunts(all_jobs=True)
            await self.collect_sync(remaining, drain=True)
            self.report_metrics()
            self.hunt_results.clear()
            monitor.cancel()
            await asyncio.gather(monitor, return_exceptions=True)
            note("Final branch progress\n" + self.progress())
            self.watches.clear()
            self.contexts.clear()

    async def finish_hunt(self, key, job, player, reply, remaining, budget):
        result = await job
        remaining[key] -= budget - player.budget
        player.record_turn(reply)
        self.assess(key)
        player.save_progress()
        await self.save_turn(key, player, not self.finished)
        self.hunt_results[key] = (
            player.last_stop + "\n" + result["content"][0]["text"][-1800:]
        )

    async def collect_hunts(self, all_jobs=False):
        """Rejoin completed branches only between turns, never during an order."""
        if not self.hunts:
            return
        if (
            not all_jobs
            and not self.rolling
            and self.active.keys() <= self.hunts.keys()
        ):
            await asyncio.wait(self.hunts.values(), return_when=asyncio.FIRST_COMPLETED)
        keys = [k for k, job in self.hunts.items() if all_jobs or job.done()]

        async def join(job):
            return await job

        await self.together((key, join(self.hunts[key])) for key in keys)
        for key in keys:
            del self.hunts[key]
            self.saving.pop(key, None)

    async def decide(self, prompt, budgets):
        """Escalate one turn of the same conversation, preserving higher settings."""
        risks = {}
        if self.lessons:
            for key in budgets:
                if key in self.lessons.alerts:
                    risks[key] = self.lessons.alerts.pop(key)
                elif self.watches[key].stalls >= 2:
                    risks[key] = "Repeated stall at the same position."
        if not risks:
            return await self.turn(prompt)
        prompt += (
            "\nStrategic review before orders. Compare the actual obstacle, HP cost, "
            "map and usable inventory across these branches. Consult source for unfamiliar "
            "mechanics. Choose a different first move, tool or earlier fork. State the "
            "test and abort threshold briefly in the action reason. Replan only if justified. "
            "Give healthy siblings normal orders.\n"
            + "\n".join(f"{k}: {v}" for k, v in risks.items())
        )
        old = getattr(self.client, "effort", None)
        if old in ("low", "medium"):
            self.client.effort = "high"
        try:
            if self.journal:
                self.journal.write(
                    "strategic_review",
                    branches=list(risks),
                    effort=getattr(self.client, "effort", self.effort),
                )
            return await self.turn(prompt)
        finally:
            if old in ("low", "medium"):
                self.client.effort = old

    async def turns(self, remaining, per_turn, paths_file):
        settled = {}
        interruptions = 0
        while self.active and not self.finished:
            await self.collect_hunts()
            if self.rolling:
                if Path(str(paths_file) + ".stop").exists():
                    break
                await self.collect_sync(remaining)
                await self.refill(remaining)
                pending = self.hunts | self.syncing
                if self.active and self.active.keys() <= pending.keys():
                    await asyncio.wait(
                        pending.values(), timeout=1, return_when=asyncio.FIRST_COMPLETED
                    )
                    # Coalesce near-simultaneous completions without waiting for slow peers.
                    if any(job.done() for job in pending.values()):
                        await asyncio.sleep(0.05)
                    continue
            if not self.active:
                break
            # Refresh only between settled turns. Rebuild from each live fork
            # and shared facts, keeping the global usage budget intact.
            if self.context_turns >= self.context_limit:
                await self.shutdown()
                self.owner = None
                self.context_turns = 0
                await self.start(next(iter(self.active.values())))
            self.phase = "preparing"
            before = [
                (k, p)
                for k, p in self.active.items()
                if k not in self.hunts and k not in self.syncing
            ]
            auto = {
                k: p
                for k, p in before
                if self.background and self.mode(k) == "autonomous"
            }
            dips = dict(
                zip(
                    auto,
                    await self.together(
                        (k, p.dip_for_excalibur()) for k, p in auto.items()
                    ),
                )
            )
            shared = knowledge.load(paths_file)
            prompt = [shared.text()]
            if self.review:
                self.review.clues = shared.plane_clues
                prompt.append(self.review.prompt())
                if shared.swamp_routes and any(
                    swamp.eligible(p.game.screen.status)
                    and kit.returning(p.steps)
                    and swamp.key(p.steps, p.game.screen.status.dlvl)
                    in shared.swamp_routes
                    for _, p in before
                ):
                    prompt.append(
                        "Swamp roles are starting ideas. Change lanes or timing when blocked. "
                        "Compare siblings and use the safe route if one gets through. "
                        "When blocked by Juiblex, consider adapt for an earlier carrier to seek a sickness cure. "
                        + swamp.CURES
                    )
            if self.rolling:
                prompt.append(
                    "Only order branches listed with an action budget. Follow each branch’s current objective. Split Castle branches between the west bridge and east door, then search different tower passages. After the Quest, prepare for Medusa and the Castle, then complete the invocation and obtain the Amulet. With the Amulet, race to the upstairs, bypass fights and resupply on safe squares. Use look and pickup for useful piles, replacement wands, cures and food. Give one stalled sibling a short supply search. Split blocked routes between evasion and shortcuts. Cross the Planes to ascend. Reserve at most one branch for optional throne hunts."
                )
            if len(before) > 1:
                prompt.append(
                    "Diversify sibling orders. Keep a healthy route, test alternate timing or routes on others, and compare outcomes. After repeated stalls try a waypoint, clear a blocking monster or dig a short passage. Recheck coordinates on every different map."
                )
            budgets = {}
            for key, player in before:
                dip = dips.get(key, "")
                if key not in self.active:
                    continue
                if player.over() or remaining[key] <= 0:
                    del self.active[key]
                    continue
                if key in self.hunt_results:
                    prompt.append(
                        f"Throne result for {key}: " + self.hunt_results.pop(key)
                    )
                self.invite(
                    key, player, budgets, remaining, per_turn, shared, prompt, dip
                )
            for place, siblings in converging(
                (key, player) for key, player in before if key in budgets
            ).items():
                prompt.append(
                    f"Convergence at {place}. Check source for the blocker before repeating. Keep {siblings[0]} on the direct route. "
                    f"Give {siblings[1]} a different passable lane or bypass. "
                    "Other siblings in this group should change timing, lure the blocker away "
                    "or use a verified escape item. Avoid identical failed orders. "
                    f"Group {', '.join(siblings)}."
                )
                if self.journal:
                    self.journal.write("convergence", location=place, branches=siblings)
            if not budgets:
                if self.hunts or self.syncing:
                    continue
                break
            if self.hunts:
                prompt.append(
                    "Reserved until throne hunt completes: " + ", ".join(self.hunts)
                )
            note(f"One agent controlling {len(budgets)} branches: {', '.join(budgets)}")
            self.pending = {}
            self.collecting = set()
            self.phase = "playing"
            if not self.background:
                prompt.append(
                    "Background disabled. Give explicit orders to each branch."
                )
            if self.lessons:
                self.paused.update(self.lessons.alerts.keys() & budgets.keys())
            self.launch(budgets)
            prompt.append(
                "Exploring now (use observe): " + (", ".join(self.pending) or "none")
            )
            self.model_since = time.monotonic()
            initial = set(budgets)
            if self.rolling:
                self.admissions = (budgets, remaining, per_turn, paths_file)
            try:
                reply = await self.decide("\n\n".join(prompt), budgets)
                interruptions = 0
            except providers.CodexStalled as error:
                # Settle already executed orders normally. The next prompt must
                # come from live screens, never a replay of the old request.
                interruptions += 1
                reply = error.reply
                self.context_turns = self.context_limit
                note(
                    "Codex idle timeout. Rebuilding the controller from live branches."
                )
                if self.journal:
                    self.journal.write(
                        "controller_timeout",
                        session=reply.session,
                        message=reply.message,
                        consecutive=interruptions,
                        usage=reply.usage,
                    )
            finally:
                self.admissions = None
                self.pause_model_clock()
                await self.together(
                    (k, self.order(k, "observe", True)) for k in list(self.pending)
                )
            note(f"Shared agent session {reply.session}, turn {reply.message}")
            self.phase = "saving"
            self.won = any(p.steps[-1].won for p in self.active.values())
            changed = {}
            allocation = replace(reply, cost=reply.cost / len(budgets), plan="")
            started = False
            for key, budget in budgets.items():
                if key not in self.active:
                    continue
                player = self.active[key]
                if key in self.hunts:
                    started = True
                    # Debit the hunt after it completes, since it can finish
                    # on either side of the provider's reply.
                    self.hunts[key] = asyncio.create_task(
                        self.finish_hunt(
                            key,
                            self.hunts[key],
                            player,
                            allocation,
                            remaining,
                            budget,
                        ),
                        context=self.contexts[key].copy(),
                    )
                    continue
                player.record_turn(allocation)
                spent = budgets[key] - player.budget
                remaining[key] -= spent
                if spent:
                    player.save_progress()
                    changed[key] = player
            if self.rolling and not interruptions:
                # A skipped branch cannot occupy a slot indefinitely.
                for key in initial:
                    if (
                        key in self.active
                        and key not in changed
                        and key not in self.hunts
                    ):
                        self.active.pop(key)
            self.report_metrics()
            if interruptions and not changed and not started:
                if interruptions >= 3:
                    raise RuntimeError("Codex stalled on three consecutive turns")
                continue
            if self.rolling and not changed and not started:
                continue
            if not changed and not started and self.hunts:
                await asyncio.wait(
                    self.hunts.values(),
                    timeout=1 if self.rolling else None,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                continue
            if not changed and not started:
                note("No branch played an action this turn")
                break
            share = not self.finished and any(
                remaining[k] and not p.over()
                for k, p in self.active.items()
                if k not in self.hunts and k not in self.syncing
            )
            if self.rolling:
                if not self.won:
                    for key, lane in excess_routes(self.active, changed, settled):
                        changed[key].redirect = lane
                        remaining[key] = 0
                        note(
                            f"Saving {key} and redirecting its next try away from {lane}"
                        )
                        if self.journal:
                            self.journal.write("redirect", branch=key, lane=lane)
                for k, p in changed.items():
                    watch = self.watches[k]
                    turn = p.steps[-1].status.turn if p.steps[-1].status else None
                    watch.idle_turns = (
                        getattr(watch, "idle_turns", 0) + 1
                        if turn == getattr(watch, "settled", None)
                        else 0
                    )
                    watch.settled = turn
                    if watch.idle_turns >= 2 or watch.stalls >= 3:
                        note(f"Retiring stalled branch {k} for a fresh fork")
                        remaining[k] = 0
                    self.queue_sync(k, self.save_turn(k, p, share and remaining[k] > 0))
                continue
            await self.together(
                (k, self.save_turn(k, p, share)) for k, p in changed.items()
            )
            for k in changed:
                self.saving.pop(k, None)
            self.active = {
                k: p
                for k, p in self.active.items()
                if k in self.hunts or (remaining[k] and not p.over())
            }

    async def save_turn(self, key, player, share):
        """Keep each machine ordered without waiting for slower siblings between operations."""
        self.sync_started[key] = time.monotonic()
        try:
            await self.synchronize(key, player, share)
        finally:
            self.sync_seconds += time.monotonic() - self.sync_started.pop(key)

    @contextmanager
    def sync_phase(self, key, name):
        """Track elapsed branch seconds separately from the last game turn."""
        self.saving[key] = name
        self.phase_started[key] = time.monotonic()
        try:
            yield
        finally:
            self.phase_seconds[name] += time.monotonic() - self.phase_started.pop(key)

    async def synchronize(self, key, player, share):
        with self.sync_phase(key, "checking kit"):
            await player.audit()
        with self.sync_phase(key, "saving path"):
            player.save_progress()
        if player.checkpoint_due():
            with self.sync_phase(key, "checkpointing"):
                await player.checkpoint()
        if share:
            with self.sync_phase(key, "sharing knowledge"):
                await player.share_knowledge()
        self.saving[key] = "ready"
