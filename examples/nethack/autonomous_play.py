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

"""Play the game autonomously from a pool of paths.

Each play picks a path from the pool, cuts it at a step near its end, forks
the path's run there, checks the branch shows what the path recorded, and
plays new commands from the chooser. The new path goes into the pool, and
the pool is saved after every play.
"""

import collections
from collections import Counter, deque
import functools
import os
import re
import sys
import threading
import time

import msgspec
from testflows.core import *

import actions.game as games
import actions.knowledge as knowledge
import actions.navigation as navigation
import actions.commands as commands
import actions.choose as choose
import actions.library as library
import actions.agent as agents
import actions.paths as paths
import actions.screen as screens
import actions.tasks as tasks
import actions.tactics as tactics
import actions.review as review

# The tasks random play draws on a disk with the driver, and the range of
# the seed each task draws from.
RANDOM_TASKS = ("explore", "explore", "descend", "fuzz")
SEED_RANGE = 2**31


def same(recorded, read):
    """Whether a branch shows the status a path recorded at its fork."""
    if recorded is None or read is None:
        return recorded == read
    return (
        recorded.dlvl,
        recorded.area,
        recorded.hp,
        recorded.hpmax,
        recorded.turn,
    ) == (
        read.dlvl,
        read.area,
        read.hp,
        read.hpmax,
        read.turn,
    )


@TestStep(Given)
def begin(self, game, character):
    """Start the game on a run waiting before it: the character created and
    the play options set, checkpointed as start. The steps it took."""
    with By("waiting for the game's first question"):
        game.wait_for_name_prompt()
    with And("creating the character"):
        begun = commands.begin(game=game, **character)
    with And("setting the play options"):
        options = commands.set_options(game=game, **commands.PLAY_OPTIONS)
    with And("checkpointing the run at the start of the game"):
        game.checkpoint("start")
    return paths.extend(paths.extend([], begun), options)


@TestScenario
def start(self, session, base, seed, character):
    """One start: a branch of the boot checkpoint with its own RNG seed, so
    its own stats, dungeon and first level, started and stopped. Each start
    has its own connection, since starts run in parallel."""
    pool = self.context.pool
    with Given("a session"):
        client = games.connect(session=session)
    with And(f"a branch of {base} with RNG seed {seed}"):
        game = games.fork(
            client=client,
            run_name=base,
            at=f"^{games.BOOT}",
            name=f"start{seed}",
            rng_seed=seed,
        )
    with When("the game starts"):
        steps = begin(game=game, character=character)
    game.stop()
    record = paths.Start(run=game.name, seed=seed, entry=steps[-1].entry, steps=steps)
    pool.starts.append(record)
    note(f"start {game.name} seed {seed}: {record.progress}")


@TestFeature
def root(
    self,
    session,
    name,
    disk,
    character,
    starts=1,
    parallel=1,
    vtime_rate=None,
    cpus=None,
    mem=None,
):
    """The path every game starts from. The game is created once and booted
    to just before it starts, then `starts` branches of it start the game,
    each with its own RNG seed, `parallel` at a time. The start with the
    best progress becomes the root. The pool keeps the root and every
    start."""
    pool = self.context.pool
    with Given("creating the game"):
        base = games.create(
            client=self.context.client,
            name=name,
            disk=disk,
            cpus=cpus,
            mem=mem,
            vtime_rate=vtime_rate,
        )
        base.stop(wait=True)

    with Pool(parallel) as executor:
        for seed in range(1, starts + 1):
            Scenario(
                name=f"start {seed}",
                test=start,
                parallel=True,
                executor=executor,
                flags=TE,
            )(
                session=session,
                base=base.name,
                seed=seed,
                character=character,
            )
        join()

    if not pool.starts:
        fail("no start reached the game")
    best = max(pool.starts, key=lambda start: start.progress.score)
    pool.root, pool.start = best.run, best.entry
    path = paths.Path(id=pool.new_id(), run=best.run, steps=best.steps)
    pool.paths.append(path)
    note(f"the game starts from {pool.root} at #{pool.start}: {best.progress}")


@TestScenario
def play(self, path_id, stop, actions, checkpoint_every, backtrack, selection=None):
    """Continue a path from its step `stop` with new commands. The pool is
    the context's, and the path is named by its id: an argument is printed
    in the log, and the pool and a path's steps grow with every play."""
    client = self.context.client
    rng = self.context.random
    pool = self.context.pool
    lock = self.context.pool_lock
    with lock:
        path = pool.get(path_id)
        id = pool.new_id()
    if selection and self.context.agent.journal:
        self.context.agent.journal.write(
            "selection", branch=id, parent=path.id, **selection
        )
    at = path.steps[stop - 1]
    started = time.monotonic()

    trial = self.context.unpublished
    pending = []
    with Given(f"a branch of {path.run} at {at.point}"):
        game = games.fork(
            client=client,
            run_name=path.run,
            at=at.point,
            name=id,
            wished=paths.wished(path.steps[:stop]),
            code=at.code,
            unpublished=trial,
        )

    with Then("the branch shows what the path recorded there"):
        # A step that answered a prompt silently ended on the map with the
        # prompt's line still on the message row, which reads as open.
        if at.mode == screens.MAP and game.screen.mode in library.SILENT_PROMPTS:
            game.screen.mode = screens.MAP
        if game.screen.mode != at.mode or not same(at.status, game.screen.status):
            fail(
                f"the branch does not show the path's step {stop}:"
                f" recorded {at.mode} {at.status},"
                f" read {game.screen.mode} {game.screen.status}:\n{game.screen.text}"
            )

    steps = path.steps[:stop]
    player = None
    try:
        if self.context.agent:
            with self.context.pool_lock:
                known = knowledge.load(self.context.paths_file)
            player = agents.Player(
                game,
                steps,
                knowledge=known.text(id) + "\n" + known.castle_notes(steps),
                castle_depth=known.castle_depth,
                share=functools.partial(
                    share,
                    path_id=id,
                    paths_file=self.context.paths_file,
                    lock=self.context.pool_lock,
                ),
            )
            player.journal = self.context.agent.journal
            player.worker = id
            player.identified = known.identified
            player.equipment_recovery = bool(
                (selection or {}).get("equipment_recovery")
            )
            player.crossing_role = (selection or {}).get("crossing_role")
            player.wait_probe = player.crossing_role == "wait"
            if temple := (selection or {}).get("temple"):
                player.astral_temple = temple
                player.approach = {
                    "east": "south",
                    "west": "north",
                    "center": "center",
                }[temple]
            player.swamp_routes = known.swamp_routes
            player.maps = known.maps
            player.plane_clues = known.plane_clues
            player.report_plane = functools.partial(
                record_feature,
                self.context.paths_file,
                self.context.pool_lock,
                field="plane_clues",
            )
            player.report_swamp = functools.partial(
                record_feature, self.context.paths_file, self.context.pool_lock
            )
            player.can_replace = (selection or {}).get("can_replace", False)
            player.experiment = (selection or {}).get("experiment")
            player.glove_trace = (selection or {}).get("glove_trace")
            if player.journal:
                player.journal.write(
                    "branch",
                    branch=id,
                    run=game.name,
                    parent=path.id,
                    entry=at.entry,
                    started=time.time() - (time.monotonic() - started),
                )
            if self.context.campaign_root:
                player.publish = functools.partial(
                    save_branch, pool, lock, self.context.paths_file, path, id
                )
                if trial:
                    player.publish = functools.partial(stage_trial, pending)
            self.context.agent.play(player, actions, checkpoint_every or actions)
            if selection and getattr(player, "redirect", None):
                selection["next_route"] = player.redirect
        elif game.driven():
            # The explorer plays: tasks of a drawn kind and style, each
            # checkpoint_every commands at most, until the play's commands.
            while len(steps) - stop < actions:
                if game.screen.mode != screens.MAP or steps[-1].dead or steps[-1].won:
                    break
                request = {
                    "task": rng.choice(RANDOM_TASKS),
                    "style": rng.choice(sorted(tasks.STYLES)),
                    "limit": min(
                        checkpoint_every or actions, actions - len(steps) + stop
                    ),
                    "seed": rng.randrange(SEED_RANGE),
                }
                with When(f"task {request['task']}, {request['style']}"):
                    played, _ = commands.play_task(game, request)
                for done in played:
                    steps = paths.extend(steps, done)
                if not played:
                    break
                game.checkpoint()
        else:
            for number in range(actions):
                if game.screen.mode != screens.MAP or steps[-1].dead or steps[-1].won:
                    break
                command, args = choose.random(rng, game.screen)
                with When(f"#{number} {command.name}"):
                    done = getattr(commands, command.name)(game=game, **args)
                steps = paths.extend(steps, done)
                if (
                    checkpoint_every
                    and number % checkpoint_every == checkpoint_every - 1
                ):
                    game.checkpoint()
    finally:
        failure = sys.exception()
        played = player.game if player is not None else game
        if player is not None:
            steps = player.steps
        if player and player.publish:
            player.save_progress()
        with Finally(f"sharing what {id} found"):
            _, told = share(
                played,
                steps,
                id,
                self.context.paths_file,
                self.context.pool_lock,
                discoveries=not player or not player.publish or player.identify_dirty,
                overview=not player or not player.publish or player.level_dirty,
            )
            note(told)
        # A rewind plays on in a branch of the game: the path's run.
        if played is not game:
            with Finally(f"stopping run {played.name}"):
                played.stop()
            game = played
        if trial:
            save = functools.partial(
                save_branch, pool, lock, self.context.paths_file, path, id
            )
            finish_trial(game, steps, stop, pending, save)
        new = paths.Path(id=id, run=game.name, steps=steps, parent=path.id)
        wall = time.monotonic() - started
        record = try_record(
            new,
            path,
            stop,
            player,
            wall,
            game.timings,
            background=self.context.agent.background if player else None,
        )
        if failure is not None:
            record.error = type(failure).__name__
        if player and getattr(player, "blocked_gloves", False):
            record.blocked_gloves = True
            with lock:
                self.context.agent.review.blocked_gloves.add(path.id)
        if player and getattr(player, "blocked_ring", False):
            record.blocked_ring = True
            with lock:
                if board := getattr(self.context.agent, "review", None):
                    board.record_blockage(path.id)
        if player and not record.error and path.status and path.status.area == "Air":
            if board := getattr(self.context.agent, "review", None):
                record.crossing = board.record_crossing(path.id, new.steps)
        if selection and selection.get("experiment"):
            end = (
                review.position(new, tactics.sanctum_stage(new.steps))
                if new.status
                else "no status"
            )
            outcome = f"{id} {record.error or record.died or end}, {record.turns} turns, {record.rewinds} rewinds"
            record.experiment = dict(selection["experiment"], outcome=outcome)
            self.context.agent.review.finish(outcome)
        with lock:
            if not trial:
                pool.add(new, backtrack=backtrack, rng=rng)
            if (
                player
                and not record.error
                and path.status
                and path.status.area == "Astral Plane"
            ):
                if board := getattr(self.context.agent, "review", None):
                    board.record_astral(path.id, record.rewinds, record.turns)
            self.context.tries.append(record)
            with open(tries_file(self.context.paths_file), "ab") as f:
                f.write(msgspec.json.encode(record) + b"\n")
        note(f"{id}: {len(steps)} steps, score {new.score}, {new.status}")
        note(speed(steps[stop:], wall, game.timings))


def stage_trial(pending, game, steps, milestone):
    """Hold a reference to each candidate so a rewind invalidates its old tail."""
    leaf = steps[-1]
    if not leaf.dead and (leaf.won or (leaf.mode == screens.MAP and leaf.status)):
        pending.append((len(steps), leaf, milestone))


def finish_trial(game, steps, stop, pending, save):
    """Commit surviving progress only after Machine confirms durable entries."""
    game.stop(wait=True)
    start = steps[stop - 1]
    keep = []
    for size, leaf, milestone in pending:
        if size <= stop or size > len(steps) or steps[size - 1] is not leaf:
            continue
        before, now = start.status, leaf.status
        if (
            milestone
            or leaf.won
            or leaf.progress.score > start.progress.score
            or not before
            or (now.area, now.dlvl) != (before.area, before.dlvl)
            or now.turn >= before.turn + 30
        ):
            keep.append((size, milestone))
    # One durable run contains every command. Only index the strongest
    # ordinary arrival at each Astral square, retaining all named discoveries.
    arrivals = {}
    milestones = {}
    for size, milestone in keep:
        leaf = steps[size - 1]
        if (
            not leaf.won
            and leaf.status
            and leaf.status.area == "Astral Plane"
            and leaf.plane_square
            and (
                not milestone
                or milestone.startswith(
                    (
                        "Astral Plane (",
                        "Astral west (",
                        "Astral east (",
                        "Astral center (",
                    )
                )
            )
        ):
            prior = arrivals.get(leaf.plane_square)
            if prior is None or leaf.status.hp >= steps[prior[0] - 1].status.hp:
                arrivals[leaf.plane_square] = (size, milestone)
        elif milestone or size not in milestones:
            milestones[size] = milestone
    for size, milestone in arrivals.values():
        milestones.setdefault(size, milestone)
    keep = sorted(milestones.items())
    if not keep:
        try:
            game.run.delete(wait=True)
        except games.machine.errors.Conflict as error:
            if "run has branches" not in str(error).lower():
                raise
            # Never cascade deletion to descendants or retry an ambiguous write.
            note(f"Retained {game.name} because another branch depends on it")
        return
    try:
        publication = game.run.publish(wait=False)
    except games.machine.errors.InvalidArgument as error:
        if str(error) != "run is already published":
            raise
        # Reconcile the stopped run by ID before exposing any of its entries.
        state = game.run.sync().state()
        durable = state.entry_id if state.state == "stopped" else None
    else:
        durable = publication.wait(timeout=300).durable_through
    required = max(steps[size - 1].entry for size, _ in keep)
    if durable is None or durable < required:
        raise RuntimeError(f"{game.name} not durable through #{required}")
    for step in steps[stop:]:
        step.source_run = game.name
    for size, milestone in keep:
        save(game, steps[:size], milestone)


def save_branch(pool, lock, filename, parent, worker, game, steps, milestone):
    """Save immutable prefixes before further commands, synchronization or cleanup."""
    leaf = steps[-1]
    if leaf.dead or (not leaf.won and (leaf.mode != screens.MAP or not leaf.status)):
        return
    with lock:
        if leaf.id or len(steps) <= len(parent.steps):
            return
        leaf.milestone = milestone
        # A fresh ID lets siblings keep using this exact prefix after a rewind.
        snapshot = paths.Path(
            pool.new_id(),
            game.name,
            steps.copy(),
            parent=parent.id,
            created=time.time(),
        )
        pool.paths.append(snapshot)
        previous_id = pool.next_step
        pool.save(filename)
        remember_maps(filename, snapshot, previous_id)
        note(f"{worker} saved {snapshot.id} at {leaf.point} {milestone or 'turn'}")
        if milestone:
            with open(f"{filename}.milestones.jsonl", "ab") as log:
                log.write(
                    msgspec.json.encode(
                        dict(
                            at=time.time(),
                            worker=worker,
                            path=snapshot.id,
                            run=game.name,
                            entry=leaf.entry,
                            milestone=milestone,
                        )
                    )
                    + b"\n"
                )


def remember_maps(filename, path, previous_id):
    """Called with the pool lock held, after numbering committed steps."""
    known = knowledge.load(filename)
    changed = navigation.merge(known.maps, path.steps, previous_id, path.id)
    if path.steps[-1].progress.castle:
        changed |= known.remember_castle(path.id, path.steps, previous_id)
    if changed:
        knowledge.save(known, filename)


def save_strategy(paths_file, lock, key, value):
    with lock:
        known = knowledge.load(paths_file)
        if value:
            known.strategies[key] = value
        else:
            known.strategies.pop(key, None)
        knowledge.save(known, paths_file)


def record_feature(paths_file, lock, key, feature, witness, *, field="swamp_routes"):
    """Keep a scout's observation across rewinds without publishing the game tail."""
    with lock:
        known = knowledge.load(paths_file)
        route = getattr(known, field).setdefault(key, {})
        features = feature if isinstance(feature, tuple) else (feature,)
        missing = [item for item in features if item not in route]
        if missing:
            route.update(dict.fromkeys(missing, witness))
            knowledge.save(known, paths_file)


def share(game, steps, path_id, paths_file, lock, *, discoveries=True, overview=True):
    """Merge what the branch knows into the pool's knowledge, its
    discoveries and its overview, read from a game that still plays. What
    every branch knows now, as the agent of `path_id` reads it, and a line
    saying what was merged: it runs on a worker thread, where no note can
    be written."""
    if not discoveries and not overview:
        return "", "knowledge unchanged"
    if (
        game.stopped
        or not steps
        or steps[-1].dead
        or steps[-1].won
        or game.screen.mode != screens.MAP
        or not game.driven()
    ):
        return "", "knowledge: not read, the game is over or away from the map"
    started = time.monotonic()
    try:
        found, rows = game.knowledge_windows(discoveries, overview)
    except Exception as error:
        return "", f"knowledge: not read, {error}"
    collected = time.monotonic()
    with lock:
        acquired = time.monotonic()
        known = knowledge.load(paths_file)
        known.learn(path_id, found, rows)
        knowledge.save(known, paths_file)
    if discoveries:
        game.discovery_rows = None
    if overview:
        game.overview_rows = []
    fresh = known.text(path_id)
    told = (
        f"knowledge: {len(known.identified)} identified, {len(known.levels)} levels, "
        f"read {collected-started:.3f}s, lock {acquired-collected:.3f}s, "
        f"merge {time.monotonic()-acquired:.3f}s"
    )
    return fresh, told


class Try(msgspec.Struct):
    """One try of a play, as its summary and the tries file keep it."""

    id: str
    parent: str
    at: float
    commands: int
    turns: int
    died: str
    deepest: int
    xl: int
    excalibur: int
    rewinds: int
    cost: float
    wall: float
    timings: dict[str, float]
    error: str = ""
    background_actions: int = 0
    background: bool | None = None
    fork_entry: int | None = None
    start_depth: int | None = None
    start_defenses: int | None = None
    defenses: int | None = None
    play_id: str = ""
    experiment: dict | None = None
    blocked_gloves: bool = False
    blocked_ring: bool = False
    crossing: dict | None = None


# How a death reads in the game's messages: "killed by a soldier ant".
KILLED_BY = re.compile(r"killed by ([^,.!|]+)")


def death_cause(steps):
    """What killed the hero on the last steps, or "died" when no message
    says."""
    for step in reversed(steps[-DEATH_STEPS:]):
        for message in step.messages:
            found = KILLED_BY.search(message)
            if found:
                return found[1].strip()
    return "died"


# The last steps of a dead path whose messages name the killer.
DEATH_STEPS = 5


def try_record(new, path, stop, player, wall, timings, background=None):
    """The record of a try: what it played, how it ended, where the time
    went. Cost is the amount reported for this try."""
    played = new.steps[stop:]
    turns = [s.status.turn for s in new.steps[max(0, stop - 1) :] if s.status]
    progress = new.steps[-1].progress if new.steps else paths.Progress()
    return Try(
        id=new.id,
        play_id=player.journal.play if player and player.journal else "",
        parent=path.id,
        at=time.time(),
        commands=len(played),
        turns=turns[-1] - turns[0] if len(turns) > 1 else 0,
        died=death_cause(new.steps) if new.dead else "",
        deepest=progress.deepest,
        xl=progress.xl,
        excalibur=progress.excalibur,
        rewinds=player.rewound if player else 0,
        cost=player.cost if player else 0.0,
        background_actions=player.background_actions if player else 0,
        background=background,
        fork_entry=path.steps[stop - 1].entry,
        start_depth=path.steps[stop - 1].progress.deepest,
        start_defenses=path.steps[stop - 1].progress.defenses,
        defenses=progress.defenses,
        wall=round(wall, 1),
        timings={part: round(seconds, 1) for part, seconds in timings.items()},
    )


def path_line(path):
    """A path in one short line: id, Dlvl, XL, turn and its progress."""
    if not path:
        return "-"
    s = path.status
    where = ""
    if s:
        location = s.area or f"Dlvl {s.dlvl}"
        where = f"{location} XL {s.xl} AC {s.ac} T {s.turn}"
    return f"{path.id} {where}: {path.steps[-1].progress}"


def tries_file(paths_file):
    """Every try of every play of the pool, a line each: how plays go over
    time."""
    return f"{paths_file}.tries.jsonl"


@TestStep(Finally)
def summary(self, tries, best_before):
    """What the play did, in a few lines: tries and deaths by cause, the
    pool's best path before and after, rewinds, cost and where the time
    went."""
    pool = self.context.pool
    if not tries:
        note("summary: no try finished")
        return
    deaths = collections.Counter(t.died for t in tries if t.died)
    wall = sum(t.wall for t in tries)
    parts = collections.Counter()
    for t in tries:
        parts.update(t.timings)
    best = pool.best()
    note(
        f"summary: {len(tries)} tries, {sum(t.commands for t in tries)} commands,"
        f" {sum(t.turns for t in tries)} turns, {sum(t.rewinds for t in tries)} rewinds,"
        f" {sum(deaths.values())} deaths"
        + (
            ": " + ", ".join(f"{n} {cause}" for cause, n in deaths.most_common())
            if deaths
            else ""
        )
    )
    if winner := pool.winner():
        note(f"ASCENDED on {winner.id} at {winner.run} {winner.steps[-1].point}")
    note(f"summary: best before {best_before}")
    note(f"summary: best after  {path_line(best)}")
    note(
        f"summary: {wall / 60:.0f} try-minutes; "
        + ", ".join(
            f"{part} {100 * s / (wall or 1):.0f}%" for part, s in parts.most_common()
        )
        + f"; agent-reported cost ${sum(t.cost for t in tries):.2f}"
    )


def speed(played, wall, timings):
    """How fast a play went: commands, game turns and their rate, and where
    the wall time went, part by part: the model thinking before each
    action, then the game's timings, then what none of them covers."""
    if not played:
        return "speed: no command played"
    turns = [s.status.turn for s in played if s.status]
    gained = turns[-1] - turns[0] if len(turns) > 1 else 0
    actions = sum(1 for s in played if s.think) or len(played)
    parts = {"model": sum(s.think for s in played)} | dict(timings)
    parts["untimed"] = max(0.0, wall - sum(parts.values()))
    per_minute = 60 * len(played) / wall if wall else 0
    shares = ", ".join(
        f"{part} {seconds:.0f}s {100 * seconds / wall:.0f}%"
        for part, seconds in sorted(parts.items(), key=lambda item: -item[1])
        if seconds >= 0.5
    )
    return (
        f"speed: {len(played)} commands in {actions} actions, {gained} turns,"
        f" {wall:.0f}s, {per_minute:.1f} commands a minute; {shares}"
    )


@TestScenario
def play_round(
    self,
    round,
    tries,
    actions,
    checkpoint_every,
    backtrack,
    paths_file,
    best,
    full,
    path_id,
    session,
):
    """One round: pick a path no other round plays and extend it `tries`
    times, saving the pool after each. A round run beside others has its
    own connection. A stop file ends the play: a round or a try does not
    start once it is there."""
    if stop_asked(paths_file):
        return
    if session:
        with Given("a worker session shared across tries"):
            self.context.client = games.connect(session=session)
    if self.context.campaign_root:
        redirect = None
        for attempt in range(tries):
            if self.context.agent.finished or stop_asked(paths_file):
                return
            with self.context.pool_lock:
                if self.context.pool.winner():
                    return
            redirect = play_path(
                self,
                f"{round}.{attempt}",
                1,
                actions,
                checkpoint_every,
                backtrack,
                paths_file,
                best,
                full,
                path_id,
                redirect=redirect,
                can_replace=attempt + 1 < tries,
            )
    else:
        play_path(
            self,
            round,
            tries,
            actions,
            checkpoint_every,
            backtrack,
            paths_file,
            best,
            full,
            path_id,
        )


def exploration_chance(plateaus):
    """Increase exploration after each batch without a new best position."""
    return min(50, 5 + 9 * max(0, plateaus)) / 100


def play_path(
    self,
    round,
    tries,
    actions,
    checkpoint_every,
    backtrack,
    paths_file,
    best,
    full,
    path_id,
    redirect=None,
    can_replace=False,
):
    """Reserve a parent only for the duration of its tries."""
    pool = self.context.pool
    rng = self.context.random
    lock = self.context.pool_lock
    busy = self.context.busy_paths
    if stop_asked(paths_file):
        note(f"round {round}: not started, {stop_file(paths_file)} is there")
        return
    decision = None
    with lock:
        root = self.context.campaign_root
        if root:
            chance = exploration_chance(self.context.plateaus)
            # Always send the first worker of each parallel wave to the leader.
            if not busy and self.context.parallel_workers > 1:
                chance = 0.0
            decision = dict(
                exploratory=False, chance=chance, plateaus=self.context.plateaus
            )
            if redirect:
                decision["redirect"] = redirect
            decision["can_replace"] = can_replace
            board = getattr(self.context.agent, "review", None)
            if board is not None and board.astral_workers:
                # A sibling can identify a wrong altar mid-batch.
                board.clues = knowledge.load(self.context.paths_file).plane_clues
            path = pool.continuation(
                root,
                busy,
                castle_depth=self.context.castle_depth,
                recent=Counter(self.context.recent_paths),
                rng=rng,
                chance=chance,
                decision=decision,
                review=board,
            )
            self.context.recent_paths.append(path.id)
            decision.update(round=str(round), sanctum=tactics.sanctum_stage(path.steps))
        else:
            path = (
                pool.get(path_id) if path_id else pool.select(rng, best=best, busy=busy)
            )
        busy[path.id] = busy.get(path.id, 0) + 1
    note(f"round {round}: {path.id} on {path.run}, score {path.score}")
    try:
        for attempt in range(tries):
            with lock:
                won = pool.winner() is not None
            if (
                won
                or (self.context.agent and self.context.agent.finished)
                or stop_asked(paths_file)
            ):
                note(f"round {round}: try {attempt} not started, the play stops")
                break
            stop = len(path.steps) if full else path.select_stop_index(rng)
            Scenario(name=f"round {round}-{attempt}", test=play, flags=TE)(
                path_id=path.id,
                selection=decision,
                stop=stop,
                actions=actions,
                checkpoint_every=checkpoint_every,
                backtrack=backtrack,
            )
            with lock:
                previous_id = pool.next_step
                pool.save(paths_file)
                if not root and pool.next_step > previous_id:
                    for saved in pool.paths:
                        if saved.steps and saved.steps[-1].id > previous_id:
                            remember_maps(paths_file, saved, previous_id)
                if path not in pool.paths:
                    break
    finally:
        with lock:
            busy[path.id] -= 1
            if not busy[path.id]:
                del busy[path.id]
            pool.clean(root=root, busy=busy)
            pool.save(paths_file)
    return (decision or {}).get("next_route")


def stop_file(paths_file):
    """The file that stops a play of the pool once its rounds end."""
    return f"{paths_file}.stop"


def stop_asked(paths_file):
    return os.path.exists(stop_file(paths_file))


@TestScenario
def explore(
    self,
    plays,
    tries,
    actions,
    checkpoint_every,
    backtrack,
    paths_file,
    best=False,
    full=False,
    path_id=None,
    parallel=1,
    session=None,
):
    """Play `plays` rounds, `parallel` at a time. Each round picks its path
    when it starts, from the pool the rounds before it left. The rounds
    share the pool under a lock. Create the stop file to end the play once
    the rounds playing end; a stop file left from before is removed."""
    if stop_asked(paths_file) and not self.context.campaign_root:
        os.remove(stop_file(paths_file))
        note(f"removed {stop_file(paths_file)}, left from an earlier play")
    note(f"to stop once the rounds playing end: touch {stop_file(paths_file)}")
    self.context.pool_lock = threading.Lock()
    # The paths rounds play now, with how many rounds play each.
    self.context.busy_paths = {}
    self.context.tries = []
    if self.context.campaign_root:
        known = knowledge.load(paths_file)
        self.context.castle_depth = known.castle_depth
        self.context.parallel_workers = parallel
        self.context.plateaus = 0
        state_file = f"{paths_file}.campaign.json"
        if os.path.exists(state_file):
            with open(state_file, "rb") as state:
                batch = msgspec.json.decode(state.read())
            if batch.get("root") == self.context.campaign_root.id:
                self.context.plateaus = batch.get("plateaus", 0)
        self.context.recent_paths = deque(maxlen=48)
        recent = []
        if os.path.exists(tries_file(paths_file)):
            with open(tries_file(paths_file), "rb") as stream:
                records = [
                    msgspec.json.decode(line) for line in stream if line.endswith(b"\n")
                ]
                recent = records[-48:]
                self.context.recent_paths.extend(row["parent"] for row in recent)
                recovered = self.context.pool.restore_levitation(
                    self.context.campaign_root, records
                )
                if recovered:
                    note(
                        f"Restored {recovered.id} from {recovered.run} with levitation verified"
                    )
        if parallel > 1 and self.context.agent:
            board = review.Review(self.context.plateaus, recent, known.plane_clues)
            board.identified = known.identified
            board.strategies = known.strategies
            board.save_strategy = functools.partial(
                save_strategy, paths_file, self.context.pool_lock
            )
            self.context.agent.review = board
    self.context.paths_file = paths_file
    best_before = path_line(self.context.pool.best())
    try:
        play_rounds(
            plays,
            parallel,
            round_args=dict(
                tries=tries,
                actions=actions,
                checkpoint_every=checkpoint_every,
                backtrack=backtrack,
                paths_file=paths_file,
                best=best,
                full=full,
                path_id=path_id,
                session=session if parallel > 1 else None,
            ),
        )
    finally:
        if self.context.agent:
            self.context.agent.close()
        summary(tries=self.context.tries, best_before=best_before)


def play_rounds(plays, parallel, round_args):
    """Run the rounds, `parallel` at a time."""
    agent = current().context.agent
    if agent and parallel > 1:
        with Pool(parallel) as executor:
            for start in range(0, plays, parallel):
                if agent.finished or stop_asked(round_args["paths_file"]):
                    break
                rounds = range(start, min(start + parallel, plays))
                for number in rounds:
                    future = Scenario(
                        name=f"round {number}",
                        test=play_round,
                        flags=TE,
                        parallel=True,
                        executor=executor,
                    )(round=number, **round_args)
                    future.add_done_callback(agent.round_done)
                agent.coordinate(len(rounds), round_args["paths_file"])
                join()
        return
    if agent:
        for number in range(plays):
            if agent.finished or stop_asked(round_args["paths_file"]):
                break
            Scenario(name=f"round {number}", test=play_round, flags=TE)(
                round=number, **round_args
            )
        return
    with Pool(parallel) as executor:
        for round in range(plays):
            Scenario(
                name=f"round {round}",
                test=play_round,
                parallel=parallel > 1,
                executor=executor,
                flags=TE,
            )(round=round, **round_args)
        join()
