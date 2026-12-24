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

"""Paths through the game, kept as a pool in two files.

A path is the commands played from the start of a game, each with the
entry of the run where its screen was read. The run holds the game, so a
path is continued by forking its run at one of its steps: the branch starts
in the exact state the step left, with nothing played again by the program.

The pool works as in the SuperMario example: a path is picked, best first by
weight, it is cut at a step drawn near its end, and new commands extend it.
A path that ends in death is not kept, but the best part of it before the
death is.

The steps form a tree, and each is stored once, in `<pool>.steps.jsonl`: one
step a line, with its `id` and its `parent`, appended as paths grow and never
rewritten. The pool file, `<pool>.json`, is small: the root, the starts, and
each path's id, run and last step. ClickHouse reads the steps as they are:

    clickhouse local -q "SELECT command, count() FROM file('paths.steps.jsonl')
        GROUP BY command ORDER BY count() DESC"
"""

from collections import Counter
import math
import os
import re
import time

import msgspec

from testflows.core import *

from . import screen as screens
from . import strategy
from . import endgame, excalibur, kit, library, navigation, tactics, tasks
from . import recovery as healing


# The parts of the progress in the order they count, each with the decimal
# digits it takes in the score. A part counts only between paths equal in
# every part before it.
PARTS = (
    ("won", 1),
    ("ritual", 1),
    ("castle", 1),  # best verified approach on the Castle map
    ("wishes", 2),  # wishes granted
    ("excalibur", 1),  # 1 once a fountain dip gave Excalibur
    ("defenses", 1),
    ("ready", 2),  # the deepest level, counted up to the level the hero is ready for
    ("xl", 2),  # experience level
    ("fed", 1),  # 2 not hungry, 1 Hungry, 0 Weak or worse
    ("armor", 2),  # 20 less the armor class: AC 10 is 10, AC -5 is 25
    ("reserves", 1),  # distinct identified Astral supplies in the last inventory
    ("exp", 8),  # experience points
    ("deepest", 2),  # the deepest level reached
    ("sources", 2),  # thrones and fountains seen on the current level
    ("strength", 4),  # 18/03 is 1803, 18/** is 1900
    ("hpmax", 3),  # maximum hit points
    ("hp", 3),  # hit points left per mille of the maximum, 0 once dead
)


# What the hunger on the status line is worth: Weak, Fainting and Fainted
# are 0.
FED = {"": 2, "Satiated": 2, "Hungry": 1}
# The armor class the armor part counts down from.
ARMOR_BASE = 20


class Progress(msgspec.Struct, frozen=True):
    """How far a path got and how well placed it is, part by part. A start
    is a path's first step, so the same parts choose the best start."""

    won: int = 0
    ritual: int = 0
    defenses: int = 0
    reserves: int = 0
    castle: int = 0
    wishes: int = 0
    excalibur: int = 0
    ready: int = 0
    xl: int = 0
    fed: int = 0
    armor: int = 0
    deepest: int = 0
    exp: int = 0
    sources: int = 0
    strength: int = 0
    hpmax: int = 0
    hp: int = 0

    @property
    def score(self):
        """The parts as one number, each in its digits, first part first."""
        score = 0
        for name, digits in PARTS:
            score = score * 10**digits + min(getattr(self, name), 10**digits - 1)
        return score

    def __str__(self):
        """The parts and the score: wishes 1 deepest 3 ... score 1030..."""
        parts = " ".join(f"{name} {getattr(self, name)}" for name, _ in PARTS)
        return f"{parts} score {self.score}"


class Price(msgspec.Struct, frozen=True):
    """A price a shopkeeper named: to sell an item to the shop or to buy it,
    the input of price identification."""

    kind: str  # "sell" or "buy"
    price: int
    item: str


# The shopkeepers' words, from src/shk.c: an offer for an item dropped in the
# shop, and the price quoted for an item picked up there.
SELL = re.compile(
    r"offers(?: only)? (?P<price>\d+) gold pieces? for (?:your )?(?P<item>.+?)\."
    r"\s+Sell (?:it|them)\?"
)
BUY = (
    re.compile(
        r"For you, [^;]*?;? ?only (?P<price>\d+) \w+ (?:per|for this|for the"
        r" contents of this) (?P<item>[^.\"]+)"
    ),
    re.compile(r"(?P<item>.+?) will cost you (?P<price>\d+) \w+"),
)


def prices(messages):
    """The prices the messages of a command name."""
    found = []
    for message in messages:
        for kind, patterns in (("sell", (SELL,)), ("buy", BUY)):
            for pattern in patterns:
                match = pattern.search(message)
                if match:
                    found.append(
                        Price(
                            kind=kind,
                            price=int(match["price"]),
                            item=match["item"].strip(),
                        )
                    )
    return found


class Step(msgspec.Struct):
    """One command of a path, the screen it ended on, and the path's
    progress and score after it."""

    command: str
    args: dict
    keys: list[str]
    entry: int
    mode: str
    messages: list[str] = []
    status: screens.Status | None = None
    wished: list[str] = []
    sources: int = 0
    topics: list[str] = []
    prices: list[Price] = []
    doom: str = ""
    inventory: list[str] | None = None
    terrain: list[tuple[int, int, str]] = []
    landing: tuple[int, int] | None = None
    departure: tuple[int, int] | None = None
    landmark_square: tuple[int, int] | None = None
    tower_square: tuple[int, int] | None = None
    castle_stage: int = 0
    asmodeus: int = 0
    maze_distance: int = 0
    ring_test: str = ""  # removable, blocked, or unknown on this timeline
    castle_square: tuple[int, int] | None = None
    plane_square: tuple[int, int] | None = None
    portal: tuple[int, int] | None = None
    won: bool = False
    # The deepest level reached in the Dungeons of Doom, from the overview,
    # kept from the step before when this step did not read it.
    depth: int = 0
    # The hash of the library the driver played the command with: a branch
    # at the step plays with it until the newest is put in.
    code: str = ""
    # Audit only. The Machine run can change after a rewind. For steps
    # with a source_run, the provider IDs identify the supervising turn
    # when available. No conversation is resumed from these fields.
    source_run: str = ""
    milestone: str = ""
    reason: str = ""
    agent_session: str = ""
    agent_message: str = ""
    # When the step ended, in Unix seconds; how long the command took to
    # play; and for an agent's action, the time the model thought before
    # it, on the action's first command.
    at: float = 0.0
    seconds: float = 0.0
    think: float = 0.0
    progress: Progress = Progress()
    score: int = 0
    # Its place in the tree of steps: given when the step is first saved; the
    # parent is the step before it, 0 for a path's first.
    id: int = 0
    parent: int = 0

    @property
    def point(self):
        return f"#{self.entry}"

    @property
    def dead(self):
        """Whether the game is over, or doomed: it goes on but cannot be
        won, as after a conversion or a banishment from the quest."""
        return not self.won and (self.mode == screens.DEAD or bool(self.doom))


class Path(msgspec.Struct):
    """A path: its steps and the run that recorded the last of them. The
    earlier steps are in that run or in the runs it was forked from, so the
    run can be forked at any of them."""

    id: str
    run: str
    steps: list[Step]
    parent: str = ""
    created: float = 0.0

    @property
    def score(self):
        return self.steps[-1].score if self.steps else 0

    @property
    def dead(self):
        return bool(self.steps) and self.steps[-1].dead

    @property
    def status(self):
        return next((s.status for s in reversed(self.steps) if s.status), None)

    @property
    def keys(self):
        return tuple(key for step in self.steps for key in step.keys)

    def __eq__(self, other):
        return isinstance(other, Path) and self.keys == other.keys

    def __hash__(self):
        return hash(self.keys)

    def descends_from(self, root):
        """Does this path include the exact saved step, even after parent cleanup?"""
        return (
            len(self.steps) >= len(root.steps)
            and self.steps[len(root.steps) - 1] is root.steps[-1]
        )

    def cut(self, length):
        """The first `length` steps of the path, on the same run."""
        return Path(
            id="",
            run=self.run,
            steps=self.steps[:length],
            parent=self.id,
            created=time.time(),
        )

    def select_stop_index(self, rng, low=0.6, high=1.0, mode=0.98):
        """Draw a fork point without undoing a wish or losing confirmed kit."""
        fraction = rng.triangular(low, high, mode)
        stop = max(1, min(len(self.steps), round(fraction * len(self.steps))))
        required = kit.milestones(kit.latest(self.steps)[1])
        # Keep the first inventory confirming the current kit since its last
        # loss. Repeated inventory checks should not force a fork at the tip.
        confirmed = stop
        for i in range(len(self.steps) - 1, -1, -1):
            step = self.steps[i]
            if required and step.inventory is not None:
                if not required <= kit.milestones(step.inventory):
                    break
                confirmed = max(stop, i + 1)
            if step.wished or (i < stop and confirmed == stop):
                return max(confirmed, i + 1)
        return confirmed


class Reach(msgspec.Struct, frozen=True):
    """What the steps of a path reached up to one of them, so a step's
    progress follows from the step before it alone."""

    won: int = 0
    ritual: int = 0
    defenses: int = 0
    reserves: int = 0
    castle: int = 0
    wishes: int = 0
    excalibur: bool = False
    # The deepest level of the Dungeons of Doom from the overview, and the
    # deepest Dlvl, which counts for a path recorded before the overview
    # was read. A Dlvl of the Gnomish Mines leads nowhere.
    depth: int = 0
    dlvl: int = 0
    status: screens.Status | None = None


def reach(before, step):
    """What the path reached once the step is played."""
    status = step.status
    ritual, defenses = before.ritual, before.defenses
    castle = max(before.castle, step.castle_stage)
    if step.inventory is not None:
        equipped, carried = kit.evidence(step.inventory)
        if castle and "wand of wishing" in carried:
            castle = 6
        ritual = len(set(kit.QUEST[:3]) & carried)
        defenses = len({"reflection", "magic resistance"} & equipped)
    return Reach(
        won=int(step.won or before.won),
        ritual=ritual,
        defenses=defenses,
        reserves=(
            len(kit.astral_supplies(step.inventory))
            if step.inventory is not None
            else before.reserves
        ),
        castle=castle,
        wishes=before.wishes + len(step.wished),
        excalibur=before.excalibur
        or any(excalibur.GOT.search(message) for message in step.messages),
        depth=max(before.depth, step.depth),
        dlvl=max(before.dlvl, status.dlvl if status else 0),
        status=status or before.status,
    )


def progress_at(reached, step):
    """The progress of a path that reached `reached` and ends on `step`."""
    last = reached.status
    if not last:
        return Progress(won=reached.won)
    deepest = reached.depth or reached.dlvl
    return Progress(
        won=reached.won,
        ritual=reached.ritual,
        defenses=reached.defenses,
        reserves=reached.reserves,
        castle=reached.castle,
        wishes=reached.wishes,
        excalibur=int(reached.excalibur),
        ready=min(deepest, kit.depth_limit(last)),
        xl=last.xl,
        fed=FED.get(last.hunger, 0),
        armor=max(0, ARMOR_BASE - last.ac),
        deepest=deepest,
        exp=last.exp,
        sources=step.sources,
        strength=last.strength,
        hpmax=last.hpmax,
        hp=0 if step.dead else 999 * max(0, last.hp) // max(1, last.hpmax),
    )


def progress(steps):
    """The progress of the path the steps make."""
    reached = Reach()
    for step in steps:
        reached = reach(reached, step)
    return progress_at(reached, steps[-1]) if steps else Progress()


def rescore(steps):
    """Score every step again, as the parts of the progress are now. Steps
    are numbered parent first, so a step's parent is scored before it."""
    reached = {0: Reach()}
    for step in sorted(steps, key=lambda step: step.id):
        reached[step.id] = reach(reached[step.parent], step)
        step.progress = progress_at(reached[step.id], step)
        step.score = step.progress.score


def wished(steps):
    """Every item wished for along the steps, in order."""
    return [item for step in steps for item in step.wished]


class Start(msgspec.Struct):
    """One start of the game: the run it is on, the RNG seed it was forked
    with, 0 for the run's own, and the steps that started it."""

    run: str
    seed: int
    entry: int
    steps: list[Step]

    @property
    def progress(self):
        return self.steps[-1].progress


class PathRecord(msgspec.Struct):
    """A path as the pool file keeps it: its last step stands for its steps."""

    id: str
    run: str
    leaf: int
    parent: str = ""
    created: float = 0.0


class StartRecord(msgspec.Struct):
    """A start as the pool file keeps it."""

    run: str
    seed: int
    entry: int
    leaf: int


class PoolFile(msgspec.Struct):
    """The pool file: everything but the steps."""

    root: str = ""
    start: int = 0
    next_id: int = 0
    next_step: int = 0
    paths: list[PathRecord] = []
    dead: list[PathRecord] = []
    starts: list[StartRecord] = []


def steps_file(filename):
    """The steps file of a pool file: paths.json keeps its steps in
    paths.steps.jsonl."""
    return f"{os.path.splitext(filename)[0]}.steps.jsonl"


class Recovery(msgspec.Struct):
    """Published manual fork with the commands recorded after its journal anchor."""

    anchor: int
    parent_run: str
    parent_entry: int
    run: str
    durable_through: int
    commands: list[library.Done]


class Paths(msgspec.Struct):
    """The pool of paths, the dead ones kept apart for reference, the starts
    tried and the one every path starts from."""

    root: str = ""
    start: int = 0
    next_id: int = 0
    next_step: int = 0
    paths: list[Path] = []
    dead: list[Path] = []
    starts: list[Start] = []
    pinned: set[str] = set()

    def new_id(self):
        self.next_id += 1
        return f"p{self.next_id}"

    def get(self, id):
        for path in self.paths + self.dead:
            if path.id == id:
                return path
        raise KeyError(f"no path {id}")

    def sort(self):
        """Best first; of two equal scores, the path that went further."""
        self.paths.sort(key=lambda path: (path.score, len(path.steps)), reverse=True)

    def winner(self):
        return next((p for p in self.paths if p.steps and p.steps[-1].won), None)

    def best(self):
        self.sort()
        return self.paths[0] if self.paths else None

    def split(self, path, steps):
        """The part of the path up to its best score, looked for before its
        last `steps` steps and before its doom: what is worth keeping of a
        path that died."""
        doomed_at = next(
            (i for i, step in enumerate(path.steps) if step.doom), len(path.steps)
        )
        usable = min(len(path.steps) - steps, doomed_at)
        if usable < 1:
            return None
        # The LAST step with the best score: scores are often flat for many
        # steps, and the first of them would throw the whole path away.
        scores = [step.score for step in path.steps[:usable]]
        best = usable - scores[::-1].index(max(scores))
        return path.cut(best)

    def add(self, path, backtrack, rng):
        """Add a path to the pool. A path that died goes to the dead, and
        the best part of it from before the death is added in its place:
        before its last 1 to `backtrack` steps, drawn at random, so deaths
        keep prefixes of different lengths and new plays try other steps."""
        if path in self.paths:
            note(f"path {path.id} is already in the pool")
            return
        if path.dead:
            note(f"path {path.id} died with score {path.score}")
            self.dead.append(path)
            back = rng.randint(1, max(1, backtrack))
            kept = self.split(path, back)
            if kept is not None and kept not in self.paths and not kept.dead:
                kept.id = self.new_id()
                note(f"keeping {kept.id}: {len(kept.steps)} steps of {path.id}")
                self.paths.append(kept)
            return
        note(f"adding path {path.id} with score {path.score}")
        self.paths.append(path)

    def delete(self, id):
        path = self.get(id)
        if path in self.paths:
            self.paths.remove(path)
        else:
            self.dead.remove(path)
        return path

    def clean(self, keep=3, root=None, busy=()):
        """Keep alternatives by kit, wishes, Excalibur, depth and level."""
        self.sort()
        # Retain the strategic leader even if XP would evict it within its group.
        leader = self.continuation(root, {}) if root and keep else None
        kept, groups = [], {}
        for path in self.paths:
            if (
                path is leader
                or path.id in self.pinned
                or path.id in busy
                or (root and (path is root or not path.descends_from(root)))
            ):
                kept.append(path)
                continue
            progress = path.steps[-1].progress
            tower = (
                tactics.wizard_floor(path.steps) if root and progress.ritual >= 2 else 0
            )
            sanctum = tactics.sanctum_stage(path.steps) if root else 0
            items = kit.latest(path.steps)[1]
            active, held = kit.evidence(items)
            group = (
                bool(root and "Amulet of Yendor" in held and "Excalibur" in active),
                bool(root and "Amulet of Yendor" in held and "food source" in held),
                tuple(sorted(kit.astral_supplies(items))) if root else (),
                path.steps[-1].ring_test if root else "",
                (
                    kit.ring_access(items)[0]
                    if root and "Amulet of Yendor" in held
                    else ""
                ),
                sanctum,
                bool(
                    sanctum
                    and not path.status.conditions
                    and path.status.hp * 4 >= 3 * path.status.hpmax
                    and path.status.hunger in ("", "Satiated")
                ),
                path.status.area if root and path.status else "",
                tactics.vlad_floor(path.steps) if root else 0,
                tower,
                bool(tower and kit.stuck_levitation(items)),
                tactics.tower_approach(path.steps, tower),
                (
                    tactics.ritual_stage(path.steps)
                    if root and progress.ritual >= 2
                    else 0
                ),
                progress.won,
                (
                    tactics.castle_room(path.steps[-1].castle_square)
                    if root and path.steps[-1].castle_square
                    else ""
                ),
                path.steps[-1].milestone if root else "",
                bool(
                    root
                    and path.status
                    and path.status.area.startswith("Home ")
                    and any(
                        tactics.defeated(s)
                        for s in reversed(path.steps[len(root.steps) - 1 :])
                    )
                ),
                kit.milestones(items),
                progress.wishes,
                progress.excalibur,
                progress.deepest,
                progress.xl,
            )
            if groups.get(group, 0) < keep:
                groups[group] = groups.get(group, 0) + 1
                kept.append(path)
        if len(kept) < len(self.paths):
            note(f"cleaned {len(self.paths) - len(kept)} paths")
        self.paths = kept

    def restore_levitation(self, root, tries):
        """Recover a verified ring-wearing ancestor from recorded forks.

        A child's first step and its try record must agree on the original
        fork entry. Reuse the recorded parent ID and original run only.
        """
        by_worker = {r["id"]: r for r in tries if r.get("fork_entry") and r.get("id")}
        existing = {p.id for p in self.paths + self.dead}
        seen = set()
        options = {}
        for path in self.paths:
            if not path.descends_from(root) or not kit.returning(path.steps):
                continue
            if kit.ring_access(kit.latest(path.steps)[1])[0] != "blocked":
                continue
            for i in range(len(path.steps) - 2, len(root.steps) - 1, -1):
                step, child = path.steps[i], path.steps[i + 1]
                if not child.id or child.id in seen:
                    break
                seen.add(child.id)
                status = step.status
                if (
                    not status
                    or step.ring_test == "blocked"
                    or status.conditions != ["Lev"]
                    or status.area
                    or not status.dlvl
                    or status.hp * 2 < status.hpmax
                    or status.hunger not in ("", "Satiated")
                    or step.mode != screens.MAP
                    or step.dead
                    or not step.inventory
                    or not step.source_run
                    or not child.source_run
                    or child.source_run == step.source_run
                ):
                    continue
                active, held = kit.evidence(step.inventory)
                if (
                    "Amulet of Yendor" not in held
                    or "Excalibur" not in active
                    or kit.ring_access(step.inventory)[0] != "worn"
                ):
                    continue
                record = by_worker.get(child.source_run.rsplit("/", 1)[-1])
                if not record or record["fork_entry"] != step.entry:
                    continue
                parent = record.get("parent", "")
                if (
                    not re.fullmatch(r"p[1-9][0-9]*", parent)
                    or int(parent[1:]) > self.next_id
                ):
                    continue
                options[parent] = (status.dlvl, -status.turn, path, i)
        if not options:
            return
        parent = min(options, key=lambda key: options[key][:2])
        if parent in existing:
            return
        _, _, source, i = options[parent]
        recovered = Path(parent, source.steps[i].source_run, source.steps[: i + 1])
        self.paths.append(recovered)
        self.pinned.add(parent)
        return recovered

    def continuation(
        self,
        root,
        busy,
        *,
        castle_depth=None,
        recent=None,
        rng=None,
        chance=0.0,
        decision=None,
        review=None,
    ):
        """Rank playable descendants by objective, then optionally sample a different route."""

        scouts_by_depth = {}
        if castle_depth:
            for path in self.paths:
                if path.id in busy and path.status:
                    depth = path.status.dlvl
                    scouts_by_depth[depth] = (
                        scouts_by_depth.get(depth, 0) + busy[path.id]
                    )

        # Remember eligible perimeter starts for parallel selection as well.
        recoverable = set()
        stages = {}
        armed = set()
        stocked = set()
        access = {}

        def rank(path):
            status = path.status
            progress = path.steps[-1].progress
            home = status.area.startswith("Home ")
            items = kit.latest(path.steps)[1]
            tower = tactics.wizard_floor(path.steps) if progress.ritual >= 2 else 0
            crossing = (
                status.conditions == ["Lev"]
                and (
                    25 <= status.dlvl <= 29
                    or (tower and not kit.stuck_levitation(items))
                )
                and not status.area
            )
            ready = (
                status.hp * 2 >= status.hpmax
                and (crossing or not status.conditions)
                and status.hunger in ("", "Satiated")
            )
            active, held = kit.evidence(items)
            relics = len(held & tactics.RELICS)
            floor = int(status.area.split()[1]) if home else 0
            # Surtur evidence matters until the relics are secured. A successful
            # return to Doom must outrank every intermediate Quest floor.
            returning = "Amulet of Yendor" in held
            if returning and "Excalibur" in active and not status.area and status.dlvl:
                armed.add(path.id)
                access[path.id] = kit.ring_access(items)[0]
                if kit.blocked_ring(path.steps, items) or kit.stuck_levitation(items):
                    access[path.id] = "stuck"
                if "food source" in held:
                    stocked.add(path.id)
            sanctum = tactics.sanctum_stage(path.steps)
            stages[path.id] = sanctum
            if (
                sanctum == 8
                and not returning
                and not ready
                and status.hp * 3 >= status.hpmax
                and not status.conditions
                and status.hunger in ("", "Satiated")
            ):
                recoverable.add(path.id)
            journey = 0
            if returning:
                area = "Astral Plane" if status.area == "Astral" else status.area
                if area in screens.PLANES:
                    journey = 1 + screens.PLANES.index(area)
                else:
                    journey = 1 if area == "End Game" else -status.dlvl
            elif relics == 2 and status.dlvl:
                journey = (
                    status.dlvl
                    if kit.ready_after_quest(status, active, held, crossing=crossing)
                    else min(status.dlvl, kit.depth_limit(status))
                )

            leaf = path.steps[-1]
            # Prefer a retained foothold over repeating the approach. Only
            # compare live positions, not a room visited before a retreat.
            foothold = 0
            if ready and relics == 2 and not returning and leaf.castle_square:
                room = tactics.castle_room(leaf.castle_square)
                foothold = 1
                if room == "throne room":
                    foothold = 2
                if room.endswith("gallery"):
                    foothold = 3
                if room.endswith("tower"):
                    foothold = 4
                if leaf.castle_square in tasks.TOWERS.values() and any(
                    "chest" in message.lower()
                    for step in path.steps[-5:]
                    if step.castle_square == leaf.castle_square
                    for message in step.messages
                ):
                    foothold = 5
                if "wand of wishing" in held:
                    foothold = 6
                journey = max(journey, status.dlvl)

            # Backtracking toward Vlad is useful even if it costs levels.
            # Spread scouts over healthy positions in the entrance range.
            scout = (
                castle_depth
                and relics == 2
                and not returning
                and "Candelabrum of Invocation" not in held
                and castle_depth + 9 <= status.dlvl <= castle_depth + 13
            )
            if scout:
                journey = castle_depth + 13
            return (
                progress.won,
                returning,
                journey if returning else 0,
                endgame.progress(
                    leaf,
                    (
                        endgame.portal_target(
                            review.clues.get(navigation.key(path.steps, status), {})
                        )
                        if review and status.area == "Fire"
                        else None
                    ),
                ),
                status.hp if returning and status.area == "Fire" else 0,
                # On the same floor, keep a fit sword carrier ahead of a
                # compromised approach. Never sacrifice an actual ascent.
                not returning
                or (leaf.ring_test != "blocked" and not kit.stuck_levitation(items)),
                returning and ready and path.id in armed,
                # Carry a healthy exit across batches even without spare food.
                returning and ready and path.id in armed and leaf.asmodeus >= 6,
                returning and ready and path.id in stocked and leaf.asmodeus < 6,
                (
                    leaf.asmodeus
                    if returning
                    and status.hp * 2 >= status.hpmax
                    and status.hunger in ("", "Satiated", "Hungry")
                    and not set(status.conditions) - {"Lev"}
                    else 0
                ),
                (
                    leaf.maze_distance
                    if returning and ready and 6 <= leaf.asmodeus <= 9
                    else 0
                ),
                returning and ready and path.id in stocked,
                # After the ritual a lit candle burning out is irrelevant.
                # Preserve progress through the courtyard over extra XP.
                (
                    (12 - sanctum if returning else sanctum)
                    if sanctum and (ready or path.id in recoverable)
                    else 0
                ),
                # Favor recovered positions over XP gained while taking damage.
                (
                    status.hp / max(1, status.hpmax)
                    if sanctum == 8
                    and not returning
                    and (ready or path.id in recoverable)
                    else 0
                ),
                progress.ritual if not returning else 0,
                kit.attached_candles(items) == 7 if not returning else False,
                relics,
                bool(
                    home
                    and relics < 2
                    and any(
                        tactics.defeated(s)
                        for s in reversed(path.steps[len(root.steps) - 1 :])
                    )
                ),
                ready,
                -floor if relics == 2 else floor,
                (
                    tactics.ritual_stage(path.steps)
                    if not returning and progress.ritual >= 2
                    else 0
                ),
                (
                    tactics.vlad_floor(path.steps)
                    if not returning and "Candelabrum of Invocation" not in held
                    else 0
                ),
                # Seek the upper floors until the Book is secured, then exit.
                (
                    (-1 if "Book of the Dead" in held else 1) * tower
                    if not returning and progress.ritual >= 2
                    else 0
                ),
                (
                    tactics.tower_approach(path.steps, tower)
                    if ready and not returning and "Book of the Dead" not in held
                    else 0
                ),
                # Let a sibling try a nearby geared alternative while the
                # leading branch is busy, without returning to Quest Home.
                journey
                - (
                    2 * busy.get(path.id, 0)
                    if relics == 2 and not returning and not progress.castle
                    else 0
                ),
                foothold,
                -busy.get(path.id, 0),
                path.id in self.pinned,
                -scouts_by_depth.get(status.dlvl, 0) if scout else 0,
                -recent.get(path.id, 0) if scout and recent else 0,
                path.score,
                status.turn,
            )

        candidates = [
            p
            for p in self.paths
            if p.descends_from(root)
            and p.status
            and not p.dead
            and p.steps[-1].mode == screens.MAP
        ]
        if not candidates:
            raise ValueError(f"No playable continuation of {root.id}")
        # With a surviving Astral carrier the first two rank fields already
        # rule out unfinished quests. Keep all Amulet routes for experiments
        # and equipment recovery, including branches below the Planes.
        if any(
            p.status.area == "Astral Plane" and kit.returning(p.steps)
            for p in candidates
        ):
            candidates = [
                p for p in candidates if p.steps[-1].won or kit.returning(p.steps)
            ]
        # Spread siblings among comparably advanced paths before falling back.
        # The supervisor always queries the deterministic leader. A worker
        # can sample a different route, but never rewind an Amulet return.
        ranks = {p.id: rank(p) for p in candidates}
        best = max(candidates, key=lambda p: ranks[p.id])
        reserved = {p.run for p in candidates if p.id in busy}
        returning = kit.returning(best.steps)
        # A fit carrier one floor below the fortress can support several
        # different attempts even when there is only one saved source run.
        blocked_lair = (
            returning
            and not best.steps[-1].won
            and best.steps[-1].asmodeus
            and kit.welded_digger(kit.latest(best.steps)[1])
        )
        nearby = (
            [
                p
                for p in candidates
                if p.id in armed
                and access[p.id] != "stuck"
                and p.status.dlvl == best.status.dlvl + 1
                and p.status.hp * 2 >= p.status.hpmax
                and (
                    not p.status.conditions
                    or (p.status.conditions == ["Lev"] and access[p.id] == "worn")
                )
                and p.status.hunger in ("", "Satiated")
            ]
            if blocked_lair
            else []
        )
        # If every close sword carrier has the same blockage, look for
        # saved alternatives from before it, including sibling histories.
        recovery = []
        trace = None
        if nearby and all(access[p.id] == "blocked" for p in nearby):
            source = max(nearby, key=lambda p: ranks[p.id])
            trace = kit.glove_history(source.steps)
            if trace:
                recovery = [
                    p
                    for p in candidates
                    if access.get(p.id) in ("test", "free", "worn")
                    and p.status.dlvl > source.status.dlvl
                    and p.status.hp * 2 >= p.status.hpmax
                    and p.status.hunger in ("", "Satiated")
                    and not set(p.status.conditions) - {"Lev"}
                    and not (review and p.id in review.blocked_gloves)
                ]
        target = 2 if recovery else 4
        if review is not None:
            target = review.target(
                best.status.dlvl + 1 if nearby else None, bool(recovery)
            )
        if review is not None and not best.steps[-1].won:
            review.offer(candidates, ranks, stages, returning)
            if busy and decision is not None:
                # Give a queued experiment priority over default retry roles.
                blocked = reserved - {best.run} if returning else reserved
                blocked = blocked.difference(p.run for p in nearby)
                experiment = review.take(candidates, blocked, returning)
                if experiment is not None:
                    decision["experiment"] = review.plan.copy()
                    return experiment
            if (
                returning
                and best.status.area == "Astral Plane"
                and decision is not None
            ):
                if busy and (supply := review.recovery_start(candidates, busy, ranks)):
                    decision.update(exploratory=True, equipment_recovery=True)
                    return supply
                route = review.astral_start(candidates, busy, decision)
                if route:
                    decision["exploratory"] = route is not best
                    return route
            if returning and best.status.area == "Water" and decision is not None:
                retry = review.water_start(candidates, busy, best, decision)
                if retry:
                    decision["exploratory"] = retry is not best
                    return retry
            if busy and decision is not None:
                if (
                    returning
                    and best.status.area == "Water"
                    and healing.injured(best.status)
                ):
                    # A few extra HP can come at the price of being trapped.
                    # Spread forks across distinct bubble positions before
                    # duplicating the healthiest survivor.
                    water = [
                        p
                        for p in candidates
                        if p.status.area == "Water"
                        and healing.stable(p.status)
                        and p.status.hp * 2 >= best.status.hp
                        and p.steps[-1].plane_square
                        and kit.returning(p.steps)
                    ]
                    if water:
                        counts = Counter()
                        for p in water:
                            counts[p.steps[-1].plane_square] += busy.get(p.id, 0)
                        choice = max(
                            water,
                            key=lambda p: (
                                -counts[p.steps[-1].plane_square],
                                -busy.get(p.id, 0),
                                ranks[p.id],
                            ),
                        )
                        decision["exploratory"] = choice is not best
                        return choice
                if best.status.area == "Fire" and (
                    fresh := review.fire_start(candidates, busy)
                ):
                    decision["exploratory"] = True
                    decision["fire_approach"] = True
                    return fresh
                if best.status.area == "Air" and (
                    air := review.air_start(candidates, busy, best)
                ):
                    decision["exploratory"] = air is not best
                    return air
        if nearby:
            # Only the allocation or an explicit experiment can start
            # these paths. Random exploration must respect a zero target.
            reserved.update(p.run for p in nearby)
        if decision is not None and blocked_lair and sum(busy.values()) >= 2:
            # A high score can hide eight retries of the same obstacle.
            # Count equivalent starts across saved IDs, including separate runs.
            active = [p for p in candidates if busy.get(p.id)]
            groups = Counter()
            for p in active:
                key = (
                    p.status.dlvl,
                    p.steps[-1].asmodeus,
                    access.get(p.id),
                    p.steps[-1].ring_test,
                )
                groups[key] += busy[p.id]
            crowded = max(groups.values(), default=0)
            verified = [
                p
                for p in candidates
                if access.get(p.id) == "worn"
                and p.steps[-1].ring_test == "removable"
                and p.status.conditions == ["Lev"]
                and p.status.hp * 2 >= p.status.hpmax
                and p.status.hunger in ("", "Satiated")
            ]
            # Keep the leader and close approaches alive. Reserve two starts
            # for proven equipment, three if the close route keeps failing.
            if verified and crowded >= 2:
                failures = review.ring_failures if review else {}
                repeated = any(failures.get(p.id, 0) >= 2 for p in nearby)
                quota = 3 if repeated or crowded >= 3 else 2
                if sum(busy.get(p.id, 0) for p in verified) < quota:
                    choice = max(
                        verified,
                        key=lambda p: (
                            p.run not in reserved,
                            -busy.get(p.id, 0),
                            -failures.get(p.id, 0),
                            ranks[p.id],
                        ),
                    )
                    decision.update(
                        exploratory=True,
                        recovery="verified removable ring",
                        converged_starts=crowded,
                        verified_target=quota,
                    )
                    return choice
            if recovery:
                # Shift the remaining six starts between the swamp and
                # earlier equipment recovery as the coordinator adjusts focus.
                count = sum(busy.get(p.id, 0) for p in recovery)
                if count < 6 - target:
                    choice = max(
                        recovery,
                        key=lambda p: (
                            p.steps[-1].ring_test == "removable",
                            p.id in self.pinned and access[p.id] == "worn",
                            access[p.id] == "worn" and "Lev" in p.status.conditions,
                            access[p.id] == "free",
                            ranks[p.id],
                        ),
                    )
                    decision.update(
                        exploratory=True,
                        recovery="glove check",
                        glove_trace=dict(source=source.id, **trace),
                        access=access[choice.id],
                        approach_target=target,
                    )
                    return choice
            if nearby:
                count = sum(busy.get(p.id, 0) for p in nearby)
                # Older tries record parent frequency but lack probe outcomes.
                # Leave one live retry for a changed tactic on a saturated start.
                available = [
                    p
                    for p in nearby
                    if not (
                        verified
                        and review
                        and busy.get(p.id)
                        and p.steps[-1].ring_test != "removable"
                        and (
                            review.ring_failures[p.id] >= 2 or review.counts[p.id] >= 4
                        )
                    )
                ]
                if count < target and available:
                    choice = max(
                        available,
                        key=lambda p: (
                            not review or review.ring_failures[p.id] < 2,
                            access[p.id] == "worn",
                            access[p.id] != "blocked",
                            kit.juiblex_cleared(p.steps),
                            -busy.get(p.id, 0),
                            ranks[p.id],
                        ),
                    )
                    decision.update(
                        exploratory=True,
                        recovery="Excalibur equipped",
                        stocked=choice.id in stocked,
                        approach_target=target,
                    )
                    return choice
            # Fill unused recovery slots from other floors after stalls.
            stalls = min(3, max(0, decision.get("plateaus", 0)))
            limit = 1 + stalls
            in_play = sum(busy[key] for key in armed.intersection(busy))
            alternatives = [
                p
                for p in candidates
                if p.id in armed
                and p.run not in reserved
                and access[p.id] != "stuck"
                and best.status.dlvl <= p.status.dlvl <= best.status.dlvl + 2 + stalls
                and p.status.hp * 2 >= p.status.hpmax
                and not p.status.conditions
                and p.status.hunger in ("", "Satiated")
            ]
            if alternatives and in_play < limit:
                # Keep the closest armed path, then prefer supplies, protection
                # and a different approach on subsequent attempts.
                def recovery_rank(path):
                    return (
                        path.id in stocked if in_play else False,
                        path.status.dlvl not in armed_depths,
                        ranks[path.id],
                    )

                armed_depths = {
                    p.status.dlvl for p in candidates if p.id in busy and p.id in armed
                }
                choice = max(alternatives, key=recovery_rank)
                decision.update(
                    exploratory=True,
                    recovery="Excalibur equipped",
                    stocked=choice.id in stocked,
                )
                return choice
        # A sword carrier can get trapped in exactly the same chamber as
        # a welded hero. Enforce the limit even after the equipment plan ends.
        if (
            decision is not None
            and returning
            and best.steps[-1].asmodeus
            and not best.steps[-1].won
            and (busy or decision.get("redirect"))
        ):
            lanes = Counter()
            runs = Counter()
            verified = 0
            for p in candidates:
                count = busy.get(p.id, 0)
                lanes[p.status.dlvl, p.steps[-1].asmodeus] += count
                runs[p.run] += count
                if p.steps[-1].ring_test == "removable":
                    verified += count
            lane = (best.status.dlvl, best.steps[-1].asmodeus)
            # Once outside, spend up to half the workers on independent
            # exits before splitting across earlier stages of the same floor.
            outside = lane[1] >= 6 and not blocked_lair
            if outside and not decision.get("redirect"):
                exits = [
                    p
                    for p in candidates
                    if p.status.dlvl == lane[0]
                    and p.steps[-1].asmodeus >= 6
                    and p.id in armed
                    and access[p.id] != "stuck"
                    and p.status.hp * 2 >= p.status.hpmax
                    and p.status.hunger in ("", "Satiated")
                    and not set(p.status.conditions) - {"Lev"}
                    and runs[p.run] < 2
                ]
                if (
                    exits
                    and sum(n for (d, s), n in lanes.items() if d == lane[0] and s >= 6)
                    < 4
                ):
                    choice = max(exits, key=lambda p: (not runs[p.run], ranks[p.id]))
                    decision.update(
                        recovery="outer maze",
                        start_depth=lane[0],
                        start_stage=choice.steps[-1].asmodeus,
                    )
                    return choice
            if (
                lanes[lane] >= 2
                or runs[best.run] >= 2
                or decision.get("redirect")
                or outside
            ):
                choices = [
                    p
                    for p in candidates
                    if p.id in armed
                    and access[p.id] != "stuck"
                    and p.status.hp * 2 >= p.status.hpmax
                    and not set(p.status.conditions) - {"Lev"}
                    and p.status.hunger in ("", "Satiated")
                    and runs[p.run] < 2
                    and (not outside or p.status.dlvl <= lane[0] + 1)
                    and lanes[p.status.dlvl, p.steps[-1].asmodeus] < 2
                    and (p.status.dlvl, p.steps[-1].asmodeus) != lane
                    and (p.status.dlvl, p.steps[-1].asmodeus)
                    != decision.get("redirect")
                    and (
                        not blocked_lair
                        or (
                            p.run not in reserved
                            and (
                                p.status.dlvl
                                <= best.status.dlvl + 2 + decision.get("plateaus", 0)
                                or p.steps[-1].ring_test == "removable"
                            )
                        )
                    )
                ]
                if choices:
                    choice = max(
                        choices,
                        key=lambda p: (
                            p.steps[-1].asmodeus >= 5 if outside else False,
                            verified < 2 and p.steps[-1].ring_test == "removable",
                            p.run not in reserved,
                            not lanes[p.status.dlvl, p.steps[-1].asmodeus],
                            -busy.get(p.id, 0),
                            -(recent or {}).get(p.id, 0),
                            ranks[p.id],
                        ),
                    )
                    decision.update(
                        exploratory=True,
                        recovery="split fortress routes",
                        avoided_stage=lane,
                        start_depth=choice.status.dlvl,
                        start_stage=choice.steps[-1].asmodeus,
                    )
                    return choice
        if busy and best.run in reserved and not returning:
            # Forking from one parent serializes all its siblings. Prefer
            # independent runs in the same or adjacent Sanctum section.
            stage = tactics.sanctum_stage(best.steps)
            if stage:
                nearby = [
                    p
                    for p in candidates
                    if p.run not in reserved
                    and (p.status.hp * 2 >= p.status.hpmax or p.id in recoverable)
                    and not p.status.conditions
                    and p.status.hunger in ("", "Satiated")
                    and tactics.sanctum_stage(p.steps) >= max(1, stage - 1)
                ]
                # Keep one healthy approach in play alongside recovery attempts.
                if best.id in recoverable and all(k in recoverable for k in busy):
                    fallback = [p for p in nearby if p.id not in recoverable]
                    if fallback:
                        return max(fallback, key=lambda p: ranks[p.id])
                if nearby:
                    best = max(nearby, key=lambda p: ranks[p.id])
        if not rng or not chance or best.steps[-1].won or rng.random() >= chance:
            return best
        groups = {}
        for p in candidates:
            if p is best or p.run in reserved or p.run == best.run:
                continue
            status = p.status
            if best.status.area in screens.PLANES and status.area != best.status.area:
                continue
            if (
                (status.hp * 2 < status.hpmax and p.id not in recoverable)
                or status.hunger not in ("", "Satiated")
                or set(status.conditions) - {"Lev"}
                or access.get(p.id) == "stuck"
                or kit.stuck_levitation(kit.latest(p.steps)[1])
                or kit.returning(p.steps) != returning
            ):
                continue
            leaf = p.steps[-1]
            # Distinct locations get one ticket each, no matter how many
            # adjacent inventory checks were saved on a particular run.
            key = (
                status.area,
                status.dlvl,
                leaf.progress.ritual,
                tactics.sanctum_stage(p.steps),
                tactics.wizard_floor(p.steps),
                tactics.vlad_floor(p.steps),
                tactics.castle_room(leaf.castle_square) if leaf.castle_square else "",
            )
            groups.setdefault(key, []).append(p)
        if not groups:
            return best
        # Most exploratory attempts stay near the current goal. A smaller
        # share may revisit any earlier viable path in the campaign lineage.
        if tactics.sanctum_stage(best.steps) and rng.random() < 0.8:
            local = {key: group for key, group in groups.items() if key[3]}
            if local:
                groups = local
        ranked = sorted(
            groups.values(),
            key=lambda group: max(ranks[p.id] for p in group),
            reverse=True,
        )
        # Flatten the distribution during a plateau. Every group keeps a
        # nonzero floor even if its raw score is orders of magnitude lower.
        slope = 4 * (1 - chance)
        weights = [
            0.05 + math.exp(-slope * i / max(1, len(ranked) - 1))
            for i in range(len(ranked))
        ]
        group = rng.choices(ranked, weights=weights, k=1)[0]
        chosen = rng.choices(
            group, weights=[1 / (1 + (recent or {}).get(p.id, 0)) for p in group], k=1
        )[0]
        if decision is not None:
            decision.update(exploratory=True, leader=best.id)
        return chosen

    def select(self, rng, best=False, busy=()):
        """Pick a path: the best about half of the time, the others by
        weights that grow exponentially with their score. A path whose id
        is in `busy` is played by another round: it is picked only when
        every path is."""
        self.sort()
        paths = [path for path in self.paths if path.id not in busy] or self.paths
        if best or len(paths) == 1:
            return paths[0]
        scores = [path.score for path in paths]
        low, high = min(scores), max(scores)
        if high == low:
            return rng.choice(paths)
        best_weight = 0.5
        exp = [math.exp(5.0 * (s - low) / (high - low)) for s in scores]
        total = sum(exp)
        weights = [(1 - best_weight) * w / total for w in exp]
        weights[0] += best_weight
        return rng.choices(paths, weights=weights, k=1)[0]

    @classmethod
    def load(cls, filename, *, campaign=False):
        """Read the pool file and its steps, and build each path from its
        last step up. Paths that share steps share the step objects."""
        if not os.path.exists(filename):
            return cls()
        with open(filename, "rb") as f:
            pool = msgspec.json.decode(f.read(), type=PoolFile)
        steps = {}
        if os.path.exists(steps_file(filename)):
            decoder = msgspec.json.Decoder(Step)
            with open(steps_file(filename), "rb") as f:
                for line in f:
                    if line.strip():
                        step = decoder.decode(line)
                        steps[step.id] = step
        # A step keeps the score it was saved with; a part added since
        # counts only once every step is scored again.
        rescore(steps.values())

        def chain(leaf):
            found = []
            while leaf:
                found.append(steps[leaf])
                leaf = steps[leaf].parent
            return found[::-1]

        def path(record):
            return Path(
                id=record.id,
                run=record.run,
                steps=chain(record.leaf),
                parent=record.parent,
                created=record.created,
            )

        pinned = set()
        pins_file = f"{filename}.pins.json"
        if campaign and os.path.exists(pins_file):
            # Restore only existing journal entries with the original source run.
            existing = {r.id: r for r in pool.paths + pool.dead}
            with open(pins_file, "rb") as source:
                pins = msgspec.json.decode(source.read(), type=list[PathRecord])
            for pin in pins:
                leaf = steps.get(pin.leaf)
                if (
                    not leaf
                    or leaf.dead
                    or not pin.run
                    or leaf.source_run != pin.run
                    or not re.fullmatch(r"p[1-9][0-9]*", pin.id)
                    or int(pin.id[1:]) > pool.next_id
                ):
                    raise ValueError(f"Invalid campaign pin {pin.id}")
                prior = existing.get(pin.id)
                if prior and (prior.run, prior.leaf) != (pin.run, pin.leaf):
                    raise ValueError(f"Conflicting campaign pin {pin.id}")
                if not prior:
                    pool.paths.append(pin)
                    existing[pin.id] = pin
                pinned.add(pin.id)

        result = cls(
            root=pool.root,
            pinned=pinned,
            start=pool.start,
            next_id=pool.next_id,
            next_step=pool.next_step,
            paths=[path(r) for r in pool.paths],
            dead=[path(r) for r in pool.dead],
            starts=[
                Start(run=r.run, seed=r.seed, entry=r.entry, steps=chain(r.leaf))
                for r in pool.starts
            ],
        )

        recovery_file = f"{filename}.recovery.json"
        if campaign and os.path.exists(recovery_file):
            with open(recovery_file, "rb") as source:
                recovery = msgspec.json.decode(source.read(), type=Recovery)
            result.restore_equipment(chain(recovery.anchor), recovery)
        return result

    def restore_equipment(self, prefix, recovery):
        """Attach an independently published pickup without writing to a live pool."""
        if (
            not prefix
            or prefix[-1].source_run != recovery.parent_run
            or prefix[-1].entry != recovery.parent_entry
            or prefix[-1].id != recovery.anchor
            or not recovery.run
            or recovery.run == recovery.parent_run
            or not recovery.commands
        ):
            raise ValueError("Equipment recovery needs an exact fork point")
        steps = prefix
        for command in recovery.commands:
            if not steps[-1].entry < command.screen.entry <= recovery.durable_through:
                raise ValueError("Unpublished or unordered equipment recovery")
            steps = extend(steps, command)
            steps[-1].source_run = recovery.run
            steps[-1].reason = "Manual equipment recovery"
        leaf = steps[-1]
        if (
            leaf.dead
            or leaf.mode != screens.MAP
            or not leaf.inventory
            or not kit.returning(steps)
        ):
            raise ValueError("Equipment recovery requires a live Amulet inventory")
        for path in self.paths:
            if path.run == recovery.run and path.steps[-1].entry == leaf.entry:
                self.pinned.add(path.id)
                return
        leaf.milestone = "Recovered equipment"
        path = Path(
            id=self.new_id(), run=recovery.run, steps=steps, created=time.time()
        )
        self.paths.append(path)
        self.pinned.add(path.id)

    def number_steps(self):
        """Give every step not saved yet its id and parent. The new steps,
        in order."""
        new = []
        lines = [p.steps for p in self.paths + self.dead]
        lines += [s.steps for s in self.starts]
        for steps in lines:
            # Committed prefixes are immutable. A shared prefix may already
            # have been numbered by an earlier sibling in this same save.
            start = len(steps)
            while start and not steps[start - 1].id:
                start -= 1
            parent = steps[start - 1].id if start else 0
            for step in steps[start:]:
                self.next_step += 1
                step.id, step.parent = self.next_step, parent
                new.append(step)
                parent = step.id
        return new

    def save(self, filename):
        """Append the new steps to the steps file, then rewrite the pool
        file: the pool file names only steps already written."""
        os.makedirs(os.path.dirname(os.path.abspath(filename)), exist_ok=True)
        new = self.number_steps()
        if new:
            encoder = msgspec.json.Encoder()
            with open(steps_file(filename), "ab") as f:
                for step in new:
                    f.write(encoder.encode(step) + b"\n")
                f.flush()
                os.fsync(f.fileno())
        leaf = lambda steps: steps[-1].id if steps else 0
        record = lambda p: PathRecord(
            id=p.id, run=p.run, leaf=leaf(p.steps), parent=p.parent, created=p.created
        )
        pool = PoolFile(
            root=self.root,
            start=self.start,
            next_id=self.next_id,
            next_step=self.next_step,
            paths=[record(p) for p in self.paths],
            dead=[record(p) for p in self.dead],
            starts=[
                StartRecord(run=s.run, seed=s.seed, entry=s.entry, leaf=leaf(s.steps))
                for s in self.starts
            ],
        )
        data = msgspec.json.format(msgspec.json.encode(pool), indent=1)
        temporary = f"{filename}.tmp"
        with open(temporary, "wb") as f:
            f.write(data)
        os.replace(temporary, filename)


def step_of(done):
    """The path step of a command played."""
    terminal = " ".join((" ".join(done.messages) + " " + done.screen.text).split())
    return Step(
        won=bool(screens.VICTORY.search(terminal)),
        inventory=kit.inventory(done.windows) if done.command == "inventory" else None,
        plane_square=(
            tasks.hero_of(done.screen)
            if done.screen.status
            and done.screen.status.area in screens.PLANES
            and done.screen.mode == screens.MAP
            and not any("/-\\" in row or "\\-/" in row for row in done.screen.rows)
            else None
        ),
        portal=tactics.portal_square(done),
        landing=(
            tasks.hero_of(done.screen)
            if done.command == "down"
            and done.screen.mode == screens.MAP
            and done.screen.status
            and not set(done.screen.status.conditions) & {"Blind", "Hallu"}
            else None
        ),
        tower_square=(
            tasks.hero_of(done.screen)
            if done.screen.mode == screens.MAP
            and done.screen.status
            and 34 <= done.screen.status.dlvl <= 53
            else None
        ),
        landmark_square=(
            tasks.hero_of(done.screen)
            if tactics.landmark(done.command, done.messages, done.screen.status)
            else None
        ),
        command=done.command,
        args=done.args,
        keys=done.keys,
        entry=done.screen.entry,
        mode=done.screen.mode,
        messages=[m for m in done.messages if m],
        status=done.screen.status,
        wished=done.wished,
        sources=done.screen.sources(),
        topics=strategy.topics(done.screen, done.messages),
        prices=prices(done.messages),
        doom=done.doom,
        depth=done.depth,
        code=done.code,
        at=time.time(),
        seconds=done.seconds,
    )


def extend(steps, done, castle_depth=None):
    """The steps with a command played appended, with the path's progress
    and score after it. A doom stays: every step after it is doomed too."""
    step = step_of(done)
    if (
        steps
        and step.command
        not in {"puton", "remove", "takeoff", "wear", "read", "dip", "pray"}
        and not any(library.EQUIPMENT_WARNING.search(m) for m in step.messages)
    ):
        step.ring_test = steps[-1].ring_test
    step.asmodeus = tactics.asmodeus_stage(done.screen, steps[-1] if steps else None)
    if done.screen.mode == screens.MAP:
        if step.asmodeus == 6:
            step.maze_distance, _ = tactics.maze_route(done.screen)
        elif 7 <= step.asmodeus <= 9 and (hero := tasks.hero_of(done.screen)):
            step.maze_distance = 66 - hero[0]
    step.castle_stage = tactics.castle_stage(done.screen, castle_depth)
    if step.castle_stage:
        step.castle_square = tasks.hero_of(done.screen)
    if steps and steps[-1].doom and not step.doom:
        step.doom = steps[-1].doom
    if steps and not step.depth:
        step.depth = steps[-1].depth
    # Each parent already has its cumulative score components. Replaying
    # thousands of ancestors per command makes a long explorer task quadratic.
    if steps and steps[-1].status and steps[-1].progress.xl:
        prev = steps[-1]
        old = prev.progress
        before = Reach(
            won=old.won,
            ritual=old.ritual,
            defenses=old.defenses,
            reserves=old.reserves,
            castle=old.castle,
            wishes=old.wishes,
            excalibur=bool(old.excalibur),
            depth=old.deepest if prev.depth else 0,
            dlvl=old.deepest,
            status=prev.status,
        )
        step.progress = progress_at(reach(before, step), step)
    else:
        step.progress = progress(steps + [step])
    step.score = step.progress.score
    return steps + [step]
