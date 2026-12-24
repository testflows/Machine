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

"""The game in a machine: keys sent to its serial port, the machine run until
the game has drawn, and the screen read back, through the Python SDK.

Every key the program sends is recorded in the run, so any point of a game
can be returned to: a branch forked there starts with the same dungeon, the
same monsters and the same random numbers.
"""

import base64
import collections
import functools
import hashlib
import io
import json
import os
import re
import threading
import time
import zipfile
import zlib

import msgspec
import testflows.machine.v1 as machine

from testflows.core import *

from . import kit, library, tasks
from . import screen as screens

# The game's terminal: the machine's second serial port.
SOURCE = "ttyS1"
# The driver's port, and its lines: see disk/driver.py.
TASKS = "ttyS2"
STOP = "stop"
STEP = "step"
DONE = "done"
TASK = "task"
TASK_DONE = r"done \{"
# The most machine time one task runs.
TASK_BOUND = "30m"
# The done lines a task waits through: a task it stopped, and its own.
TASK_ENDS = 2
# How a driver's error starts when the game is away from the map: see
# actions/tasks.py run.
NOT_ON_MAP = "a task starts on the map"
# How many names a fork tries: its own, then each with a suffix.
NAME_TRIES = 10
# A fork of a run still stopping is refused as busy: it tries this many
# times, this many seconds apart, about as long as a stop took under load.
BUSY_TRIES = 15
BUSY_WAIT = 2
# The game's redraw key: it clears a prompt's line from the message row.
REDRAW = "\x12"
# Pages of the dungeon overview read at most.
OVERVIEW_PAGES = 8
# Its heading of the main dungeon: "The Dungeons of Doom: levels 1 to 9",
# the levels reached in it, or "level 1" alone.
DOOM_LEVELS = re.compile(r"The Dungeons of Doom: levels? (\d+)(?: to (\d+))?")
# The library the driver plays with: these sources, zipped, are put into the
# game's container and reloaded, so a game recorded with older ones plays on
# with these. See disk/driver.py.
CODE_FILES = (
    "__init__.py",
    "screen.py",
    "library.py",
    "choose.py",
    "strategy.py",
    "tasks.py",
)
CODE_ZIP = "/opt/driver/actions.zip"
CODE_CONTAINER = "nethack"
RELOAD = "reload"
RELOADED = "reloaded"
# The code of a game whose driver cannot reload, on a disk built before it
# could: it answers a reload as a task it cannot read, and keeps the library
# it was built with. A step records it, so its branches do not ask again.
BUILT_IN = "built in"
# Hex digits of a library's hash a note shows.
CODE_SHOWN = 12
# A zip entry's date: fixed, so the same sources zip to the same hash.
ZIP_DATE = (2026, 1, 1, 0, 0, 0)


def code_zip():
    """The library's sources as a zip, the same bytes for the same sources."""
    folder = os.path.dirname(os.path.abspath(__file__))
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in CODE_FILES:
            with open(os.path.join(folder, name), "rb") as f:
                archive.writestr(zipfile.ZipInfo(name, ZIP_DATE), f.read())
    return data.getvalue()


CODE = code_zip()
CODE_HASH = hashlib.sha256(CODE).hexdigest()


def this_task(lines):
    """The lines after the last task line: a task stopped by the new one
    wrote the lines before it."""
    starts = [n for n, line in enumerate(lines) if line.text == TASK]
    return lines[starts[-1] + 1 :] if starts else []


def timed(part):
    """Add the wall time a method of a game takes to the game's timings
    under `part`: where a play's time goes, on the host. A part timed inside
    another counts in its own alone, so the parts add up to the whole."""

    def decorate(method):
        @functools.wraps(method)
        def wrapper(self, *args, **kwargs):
            outer = self.timing
            self.timing = part
            started = time.monotonic()
            try:
                return method(self, *args, **kwargs)
            finally:
                spent = time.monotonic() - started
                self.timings[part] += spent
                if outer:
                    self.timings[outer] -= spent
                self.timing = outer

        return wrapper

    return decorate


def window_rows(rows):
    """The rows of a text window on the screen, down to its --More--. A
    window drawn over the map starts each row at the column its first row
    starts at, and the map shows left of it."""
    first = next((row for row in rows if row.strip()), "")
    left = len(first) - len(first.lstrip())
    window = []
    for row in rows:
        text, marker, _ = row.partition("--More--")
        window.append(text[left:].rstrip())
        if marker:
            break
    return [row for row in window if row.strip()]


def doom_depth(rows):
    """The deepest level reached in the Dungeons of Doom, from the rows of
    the overview: 0 when they do not say."""
    for row in rows:
        found = DOOM_LEVELS.search(row)
        if found:
            return int(found[2] or found[1])
    return 0


# A key's drawing ends within this much machine time, the game's own delays
# included. The stop on the port's output usually comes much sooner.
DRAW_BOUND = "2s"
# The machine time a settled screen must stay the same for.
SETTLE_BOUND = "200ms"
# How many extra short runs a key may take to finish drawing.
SETTLE_TRIES = 5
# The boot, Docker and the game's first question.
BOOT_BOUND = "3m"
BOOT_PROMPT = screens.NAME_PROMPT.rstrip("?")
# The console line the disk prints before it starts the containers: the
# game's process does not exist yet, so it has not read /dev/urandom.
BEFORE_GAME = "docker compose up"
# The checkpoint there. A branch forked at it with another RNG seed starts a
# new game: other stats, object appearances, dungeon layout and first level.
BOOT = "boot"


class Game:
    """One game: a run whose machine plays NetHack on its serial port.
    `wished` is every item wished for in the game so far, and `code` the
    hash of the library the driver in the machine plays with, "" when not
    known: the step the game was forked at records it."""

    def __init__(self, client, run, source=SOURCE, wished=(), code=""):
        self.client = client
        self.run = run
        self.source = source
        self.screen = None
        self.task_progress = None
        self.stopped = False
        self.driver_seen = False
        self.wished = list(wished)
        self.code = code
        # The Dlvl the overview was last read on: None reads it after the
        # first task.
        self.overview_dlvl = None
        # The rows of the last overview read, for the pool's knowledge.
        self.overview_rows = []
        self.discovery_rows = None
        # Wall seconds by part of the play: the task, the overview, the
        # checkpoint, the fork, the stop. A rewind's game shares its dict.
        self.timings = collections.Counter()
        # The part being timed, for a part timed inside it.
        self.timing = None
        # A driver reply can finish after its last screen update.
        self.next_entry = None

    @property
    def name(self):
        return self.run.name

    @timed("screen")
    def read(self):
        """Read the screen at the run's last entry."""
        self.screen = screens.read(
            retry_read(lambda: self.run.output.screen(source=self.source))
        )
        return self.screen

    @timed("machine")
    def drive(self, until=None, within=DRAW_BOUND):
        self.run.run(until=until, within=within)

    def settle(self):
        """The screen once the game has drawn it and stopped drawing.

        A stop on the port's output comes at the first byte the game writes,
        so the machine runs on in short stretches until the screen shows
        what the game waits for and has not changed for one stretch."""
        current = self.read()
        for _ in range(SETTLE_TRIES):
            self.drive(within=SETTLE_BOUND)
            after = self.read()
            if after.last_update == current.last_update and screens.drawn(after):
                return after
            current = after
        return current

    def keys(self, keys):
        """Send keys and return the screen the game drew for them."""
        self.run.send(keys, device=self.source, newline=False)
        # Under load the service can time out searching for output that
        # was already drawn. Never send the key twice.
        before = self.screen.last_update if self.screen else None
        try:
            self.drive(until=f"{self.source}~.")
        except (machine.errors.InvalidArgument, machine.errors.Timeout) as error:
            if before is None or not str(error).startswith("Search took longer"):
                raise
            screen = self.settle()
            if screen.last_update <= before or not screens.drawn(screen):
                raise
            return screen
        return self.settle()

    def wait_for_name_prompt(self):
        """Run the machine until the game asks the player's name."""
        started = time.monotonic()
        self.drive(until=f"{self.source}~{BOOT_PROMPT}", within=BOOT_BOUND)
        self.settle()
        if BOOT_PROMPT not in self.screen.text:
            fail(f"the game did not start: {self.screen.text}")
        note(f"the game started in {time.monotonic() - started:.1f}s")
        return self.screen

    def driven(self):
        """Whether the disk has the driver: it says ready on its port."""
        if not self.driver_seen:
            self.driver_seen = any(
                s.name == TASKS for s in retry_read(self.run.output.sources)
            )
        return self.driver_seen

    def task(self, request, *, read_depth=True):
        """Play a task inside the machine, with the driver. Every command it
        played, at the entry that ended it, and why it stopped.

        A stop goes first: a branch forked in the middle of a task stops the
        rest of that task before this one starts.

        A driver that finds the game away from the map refuses the task: a
        failed command left a prompt open, or a silently answered prompt
        left its line. An escape closes the prompt and a redraw clears the
        line, and the task is sent again."""
        self.discovery_rows = None
        self.update_code()
        if (
            self.code == BUILT_IN
            and self.screen
            and self.screen.status
            and (
                self.screen.status.area
                or any(
                    order.get("command") == "puton"
                    or (order.get("command") == "apply" and order.get("text") == "^")
                    for order in request.get("commands", ())
                )
            )
        ):
            # Older disks lack special area parsing and some item prompts.
            # Use the host library for those tasks.
            played = []

            def report(done):
                played.append(done)
                self.task_progress = (len(played), done.screen.status)
                return False

            try:
                stopped, count = tasks.run(self, request, report)
                answer = dict(stopped=stopped, played=count, error="")
            except library.GameError as error:
                answer = dict(stopped="", played=len(played), error=str(error))
            finally:
                self.task_progress = None
            for done in played:
                done.code = self.code
            return played, answer
        before = self.screen.status if self.screen else None
        for _ in range(library.ESCAPES_MAX):
            played, answer = self.task_once(request)
            if (
                self.code == BUILT_IN
                and not played
                and before
                and not before.area
                and self.screen.status
                and self.screen.status.area
                and self.screen.mode == screens.MAP
            ):
                # The old driver can omit the move into Home. Record the
                # actual terminal at the new entry before any further input.
                arrival = library.play(self, "look")
                played = [arrival]
                answer = dict(
                    stopped="entered " + self.screen.status.area, played=1, error=""
                )
                break
            if not answer["error"].startswith(NOT_ON_MAP):
                break
            self.keys(library.ESCAPE + REDRAW)
        for done in played:
            done.code = self.code
        if read_depth:
            self.read_depth(played)
        return played, answer

    def inventory(self, *, discoveries=False, overview=False):
        """Stop any inherited task before inspecting the branch, without using a turn."""

        if not self.driven():
            return [library.play(self, "inventory")]
        # Put inventory last so its recorded entry follows all auxiliary reads.
        names = []
        if discoveries or overview:
            self.update_code()
            if self.code != BUILT_IN:
                if discoveries:
                    names.append("known")
                if overview and not self.overview_rows:
                    names.append("overview")
        names.append("inventory")
        if len(names) == 1:
            played, result = self.task(
                dict(task="act", commands=[dict(command="inventory")])
            )
            if result["error"]:
                raise library.GameError(result["error"])
        else:
            played, changed = self.window_action(names)
            if played[-1].screen.mode == screens.DEAD or played[-1].doom:
                return played
            pages = self.window_reports(played, names)
            if changed:
                # A delayed attack or level change surfaced during the read.
                # Record the actual entries and refresh knowledge at the next sync.
                pages = {}
                self.overview_rows = []
            self.discovery_rows = pages.get("known")
            if "overview" in pages:
                self.overview_rows = pages["overview"]
                depth = doom_depth(self.overview_rows)
                if depth and self.screen.status:
                    played[-1].depth = depth
                    self.overview_dlvl = self.screen.status.dlvl
            if not changed:
                played = played[-1:]
        # Old driver disks dismiss multipage menus at page one. Read all pages
        # through the mirrored game terminal with the current host library.
        if self.screen.mode == screens.MAP and (
            not played or kit.inventory(played[-1].windows) is None
        ):
            full = library.play(self, "inventory")
            full.code = self.code
            played.append(full)
        return played

    def read_depth(self, played):
        """Give the last command played the deepest level reached in the
        Dungeons of Doom, read from the overview when the Dlvl changed. The
        status line says Dlvl 13 at Mines' End too, a dead end."""
        if not played or played[-1].screen.mode != screens.MAP:
            return
        dlvl = played[-1].screen.status.dlvl
        if dlvl == self.overview_dlvl:
            return
        depth = doom_depth(self.overview())
        if depth:
            played[-1].depth = depth
            self.overview_dlvl = dlvl

    def overview(self):
        """Read the new level once for depth and the next knowledge merge."""
        self.overview_rows = []
        _, self.overview_rows = self.knowledge_windows(False, True)
        return self.overview_rows

    def window_action(self, names):
        """Finish only the unread suffix of an interrupted, read-only guest action.

        Each response must advance by at least one verified command. Never
        replay a command, continue a prompt or send gameplay through this loop.
        """
        if not names or any(
            name not in ("known", "overview", "inventory") for name in names
        ):
            raise ValueError("expected window commands")
        played = []
        before = self.screen.status if self.screen else None
        changed = False
        while len(played) < len(names):
            remaining = names[len(played) :]
            batch, answer = self.task(
                dict(task="act", commands=[dict(command=n) for n in remaining]),
                read_depth=False,
            )
            if answer["error"]:
                raise library.GameError(answer["error"])
            actual = [d.command for d in batch]
            if (
                not batch
                or actual != remaining[: len(batch)]
                or answer.get("played", len(batch)) != len(batch)
            ):
                raise library.GameError(
                    f"expected window prefix of {remaining}, received {actual}: {answer.get('stopped','')}"
                )
            for done in batch:
                played.append(done)
                if done.screen.mode == screens.DEAD or done.doom:
                    return played, True
                if done.screen.mode != screens.MAP or done.screen.status is None:
                    raise library.GameError(
                        f"{done.command} ended outside the map: {done.screen.mode}"
                    )
                changed |= before is not None and done.screen.status != before
            # Keep the intermediate reports even if the status was unchanged.
            changed |= len(batch) < len(remaining)
        return played, changed

    @staticmethod
    def window_reports(played, names):
        """Do not merge partial actions or treat an open prompt as a map."""
        if [d.command for d in played] != names or any(
            d.screen.mode != screens.MAP for d in played
        ):
            raise library.GameError("incomplete knowledge action")
        return {
            d.command: [row for page in d.windows for row in window_rows(page)]
            for d in played
            if d.command in ("known", "overview")
        }

    def knowledge_windows(self, discoveries, overview):
        """Collect requested windows in one guest action, without a depth probe."""
        cached = self.overview_rows if overview else []
        names = []
        if discoveries and self.discovery_rows is None:
            names.append("known")
        if overview and not cached:
            names.append("overview")
        rows = {
            "known": (self.discovery_rows or []) if discoveries else [],
            "overview": cached,
        }
        if names:
            self.update_code()
            if self.code == BUILT_IN:
                for name in names:
                    rows[name] = self.text_window(library.BY_NAME[name].keys)
            else:
                played, _ = self.window_action(names)
                if played[-1].doom or played[-1].screen.mode == screens.DEAD:
                    raise library.GameError("game ended during knowledge read")
                rows.update(self.window_reports(played, names))
        return rows["known"], rows["overview"]

    def text_window(self, key):
        """The rows of the text window a key opens, every page of it, without
        the map it is drawn over. It takes no game time: the keys go to the
        game between two tasks on legacy drivers without window capture."""
        rows = []
        screen = self.keys(key)
        for _ in range(OVERVIEW_PAGES):
            rows += window_rows(screen.rows)
            if screen.mode != screens.MORE:
                break
            screen = self.keys(" ")
        if screen.mode != screens.MAP:
            self.keys(library.ESCAPE)
        self.keys(REDRAW)
        return rows

    @timed("code")
    def update_code(self):
        """Give the driver this library when it plays with another: put the
        sources into the game's container and have the driver reload them.
        A disk whose driver cannot reload keeps the library it was built
        with."""
        if self.code in (CODE_HASH, BUILT_IN):
            return
        first = self.task_start()
        # A branch forked in the middle of a task: the stop ends that task
        # before the put runs the machine, or the task would play on into
        # what the parent recorded. Its done line comes before the reload's
        # answer.
        self.send_task(STOP)
        self.run.put(CODE, CODE_ZIP, container=CODE_CONTAINER)
        self.send_task(RELOAD)
        for _ in range(TASK_ENDS):
            self.drive(until=f"{TASKS}~({RELOADED} |{TASK_DONE})", within=TASK_BOUND)
            lines = self.task_lines(first)
            answer = [line.text for line in lines if line.text.startswith(RELOADED)]
            if answer:
                break
            # A driver that cannot reload plays the line as a task: a task
            # line of its own, then its done line.
            refused = this_task(lines)
            if refused and refused[-1].text.startswith(DONE):
                self.code = BUILT_IN
                note(f"the driver of {self.name} does not reload its library")
                return
        else:
            raise library.GameError(
                f"the driver of {self.name} did not answer {RELOAD}"
            )
        loaded = answer[-1].partition(" ")[2]
        if loaded != CODE_HASH:
            raise library.GameError(f"the driver could not reload: {loaded}")
        self.code = CODE_HASH
        note(f"{self.name} plays with library {CODE_HASH[:CODE_SHOWN]}")

    def task_start(self):
        """Start after the fork or rewind point and all previously consumed replies."""
        if self.next_entry is None:
            return (self.screen or self.read()).entry + 1
        return self.next_entry

    @timed("task output")
    def task_lines(self, first):
        """Read only the new entries. Line numbers are relative to the window."""
        lines = retry_read(
            lambda: self.run.output.lines(source=TASKS, entries=f"{first}:")
        )
        if lines:
            self.next_entry = lines[-1].last_entry_id + 1
        return lines

    @timed("task send")
    def send_task(self, text):
        self.run.send(text, device=TASKS)

    @timed("task")
    def task_once(self, request):
        first = self.task_start()
        # One send: each costs a round trip to the session.
        self.send_task(f"{STOP}\n{json.dumps(request | {'wished': self.wished})}")
        # A task stopped by this one ends with a done line of its own: the
        # machine runs on until this task's.
        for _ in range(TASK_ENDS):
            try:
                self.drive(until=f"{TASKS}~{TASK_DONE}", within=TASK_BOUND)
            except (machine.errors.InvalidArgument, machine.errors.Timeout) as error:
                if not str(error).startswith("Search took longer"):
                    raise
                # The driver may have finished before the output search timed
                # out. Accept only this request's complete response. Never resend.
                lines = self.task_lines(first)
                mine = this_task(lines)
                if not mine or not mine[-1].text.startswith(DONE):
                    raise
                break
            lines = self.task_lines(first)
            mine = this_task(lines)
            if mine and mine[-1].text.startswith(DONE):
                break
        else:
            raise library.GameError(f"the task did not end within {TASK_BOUND}")
        played = [self.step_of(line) for line in mine if line.text.startswith(STEP)]
        answer = json.loads(mine[-1].text.partition(" ")[2])
        self.screen = played[-1].screen if played else self.read()
        return played, answer

    @timed("task decode")
    def step_of(self, line):
        """The command a step line reports, its screen at the line's entry."""
        data = line.text.partition(" ")[2]
        done = msgspec.json.decode(
            zlib.decompress(base64.b64decode(data)), type=library.Done
        )
        done.screen.entry = line.last_entry_id
        done.screen.last_update = line.last_entry_id
        self.wished += done.wished
        return done

    @timed("rewind")
    def rewind_attempt(self, point):
        """Rewind in place. The discarded output lines may be reused."""
        self.run.rewind(to=point)
        self.next_entry = None
        self.discovery_rows = None
        self.overview_rows = []
        self.screen = None

    @timed("checkpoint")
    def checkpoint(self, name=None):
        return self.run.checkpoint(name)

    @timed("stop")
    def stop(self, wait=False):
        """Stop the machine, once: its memory goes back to the session. A
        play does not wait for the machine to go, since a stop took 20s and
        more under load. Wait when the run is forked next, as the game's
        base is by its starts."""
        if not self.stopped:
            self.run.stop(wait=wait)
            self.stopped = True


def retry_read(operation):
    """Retry only idempotent session setup or reads, never game input or forks."""
    for delay in (1, 3, None):
        try:
            return operation()
        except (
            machine.errors.ServiceUnavailable,
            machine.errors.Timeout,
            machine.errors.InvalidArgument,
            ConnectionError,
        ) as error:
            if isinstance(error, machine.errors.InvalidArgument) and not str(
                error
            ).startswith("Search took longer"):
                raise
            if delay is None:
                raise
            time.sleep(delay)


@TestStep(Given)
def connect(self, session):
    """Connect to the session the runs live in."""

    def open_session():
        client = machine.Client()
        client.sessions.use(session)
        return client

    client = retry_read(open_session)
    self.context.client = client
    return client


@TestStep(Given)
def create(
    self, client, name, disk, cpus=None, mem=None, rng_seed=None, vtime_rate=None
):
    """Create a run on the NetHack disk, run it until just before the game
    starts and checkpoint it there as boot. `vtime_rate` is the machine time
    each retired branch is worth, in ns; its branches keep it. The machine
    is stopped when the test ends."""
    with By(f"creating run {name} on disk {disk}"):
        run = client.create(
            name,
            disk=disk,
            screen=SOURCE,
            cpus=cpus,
            mem=mem,
            rng_seed=rng_seed,
            vtime_rate=vtime_rate,
        )
    game = Game(client, run)
    try:
        with And("running it until just before the game starts"):
            started = time.monotonic()
            game.drive(until=f"console~{BEFORE_GAME}", within=BOOT_BOUND)
            note(f"booted in {time.monotonic() - started:.1f}s")
        with And(f"checkpointing it as {BOOT}"):
            game.checkpoint(BOOT)
        yield game
    finally:
        with Finally(f"stopping run {game.name}"):
            game.stop()


def go_named(run, point, name):
    """Switch onto a new branch, retrying only a rejected name."""
    for taken in range(NAME_TRIES):
        candidate = f"{name}-{taken}" if taken else name
        try:
            return run.go(point, name=candidate)
        except machine.errors.AlreadyExists:
            continue
    raise machine.errors.AlreadyExists(f"No available branch name for {name}")


# A cold restore can take minutes. Queue siblings locally instead of spending
# their conflict retries while the first worker restores the same parent.
_parent_locks = {}
# Bound cold restores without limiting the number of running games.
_restore_slots = threading.BoundedSemaphore(2)


def fork_parent(client, run_name, at, name, rng_seed, unpublished=False):
    """Serialize creation from one parent. Independent games play concurrently."""
    with _parent_locks.setdefault(run_name, threading.Lock()), _restore_slots:
        parent = retry_read(lambda: client.runs.get(run_name))
        return fork_named(parent, at, name, rng_seed, unpublished)


def fork_named(run, at, name, rng_seed, unpublished=False):
    """Fork a run at a point under a free name. A play that was stopped
    before it saved the pool left branches under ids the pool gives out
    again, so a taken name gets a suffix: the pool keeps a path's run name
    beside its id."""
    for taken in range(NAME_TRIES):
        branch_name = f"{name}-{taken}" if taken and name else name
        try:
            return fork_when_free(run, at, branch_name, rng_seed, unpublished)
        except machine.errors.AlreadyExists:
            note(f"{branch_name} is taken")
    raise machine.errors.AlreadyExists(
        f"{name} and {NAME_TRIES - 1} suffixes are taken"
    )


def fork_when_free(run, at, name, rng_seed, unpublished=False):
    """Fork a run once another operation on it is done: a play stops its
    branches without waiting, and the next round may fork one at once."""
    options = {"unpublished": True} if unpublished else {}
    for attempt in range(BUSY_TRIES - 1):
        try:
            return run.fork(at=at, name=name, rng_seed=rng_seed, **options)
        except machine.errors.Conflict as error:
            if "fork in progress" in str(error).lower():
                time.sleep(min(5, BUSY_WAIT + attempt))
            else:
                time.sleep(BUSY_WAIT)
    return run.fork(at=at, name=name, rng_seed=rng_seed, **options)


@TestStep(Given)
def fork(
    self,
    client,
    run_name,
    at,
    name=None,
    rng_seed=None,
    wished=(),
    code="",
    unpublished=False,
):
    """Fork a branch of a run at a point and start it. With `rng_seed` the
    branch reads other random numbers from /dev/urandom from the fork on:
    the game reads them when it starts and when it changes level. `wished`
    is what the game wished for before the point, and `code` the library
    the driver played with there. Its machine is stopped when the test
    ends."""
    started = time.monotonic()
    with By(f"forking {run_name} at {at}"):
        branch = fork_parent(client, run_name, at, name, rng_seed, unpublished)
    game = Game(client, branch, wished=wished, code=code)
    game.unpublished = unpublished
    game.timings["fork"] += time.monotonic() - started
    try:
        game.read()
        note(f"forked {branch.name} from {run_name} at {at}")
        yield game
    finally:
        with Finally(f"stopping run {game.name}"):
            game.stop()
