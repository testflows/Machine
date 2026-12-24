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

"""The driver: NetHack inside the machine, played at the machine's speed.

NetHack runs under a pseudo-terminal of the driver's. Everything it draws is
mirrored to ttyS1, so the screens a run keeps of ttyS1 are the game's, and
keys that arrive on ttyS1 go to the game as before: a program outside can
play key by key, as without the driver.

A line on ttyS2 is a task, as JSON; see actions/tasks.py. The driver plays
it with the same library the program outside plays with, and writes one line
on ttyS2 for each command it plays, then one when the task ends:

    task
    step <the command's Done, msgspec JSON, zlib, base64>
    done {"stopped": "...", "played": N, "error": ""}

The entry that wrote a step line is where that command ended, so a path can
branch at any command of a task. A line "stop" on ttyS2 between two commands
stops the task: a branch made in the middle of a task sends it.

A line "reload" unpacks /opt/driver/actions.zip into the actions package and
reloads its modules, so a program outside updates the library a game plays
with and the game goes on. The driver answers "reloaded <hash>" with the
hash of the zip.

Every wait is the machine's time, so a replay plays the same commands.
"""

import base64
import fcntl
import hashlib
import importlib
import io
import json
import os
import pty
import select
import struct
import sys
import termios
import traceback
import tty
import zipfile
import zlib

import msgspec
import pyte

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from actions import library  # noqa: E402
from actions import screen as screens  # noqa: E402
from actions import tasks  # noqa: E402

SCREEN = "/dev/ttyS1"
TASKS = "/dev/ttyS2"
ROWS, COLS = screens.ROWS, 80
NETHACK = [
    "setpriv",
    "--reuid=player",
    "--regid=player",
    "--init-groups",
    "env",
    "HOME=/home/player",
    "USER=player",
    "LOGNAME=player",
    "TERM=xterm",
    # A pause while the game draws reads as the game waiting for a key: a
    # travel is drawn at its end alone, and an animation such as a thrown
    # dagger is padded with output instead of sleeping 50ms a square. The
    # pet in reverse video: the explorer tells it from a monster to fight.
    "NETHACKOPTIONS=runmode:teleport,!timed_delay,hilite_pet",
    "/opt/nethack/games/nethack",
]
# The game has drawn when it writes nothing for this long, in machine time.
QUIET = 0.1
# The most a key waits for the game to draw.
DRAW_MAX = 5.0
# How long the driver looks for a stop after each command.
STOP_WAIT = 0.001
READ_SIZE = 65536
STOP = "stop"
READY = b"ready"
TASK = b"task"
RELOAD = "reload"
RELOADED = b"reloaded"
# The sources a program outside puts in, and the package they go to.
CODE_ZIP = "/opt/driver/actions.zip"
CODE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "actions")
# The actions modules in the order they import each other: a module is
# reloaded after the ones it imports.
CODE_MODULES = ("screen", "library", "choose", "strategy", "tasks")


class Found:
    """A screen as the library reads one: its rows and when it changed."""

    def __init__(self, rows, update):
        self.rows = rows
        self.entry_id = 0
        self.last_update_entry_id = update


class Driver:
    """The game under the driver's terminal, and the two serial ports."""

    def __init__(self):
        self.screen_port = os.open(SCREEN, os.O_RDWR | os.O_NOCTTY)
        self.task_port = os.open(TASKS, os.O_RDWR | os.O_NOCTTY)
        tty.setraw(self.screen_port)
        tty.setraw(self.task_port)
        self.start_game()

    def start_game(self, argv=NETHACK):
        self.terminal = pyte.Screen(COLS, ROWS)
        self.stream = pyte.ByteStream(self.terminal)
        self.updates = 0
        self.pending = b""
        self.screen = None
        self.wished = []
        self.over = False
        self.pid, self.game = self.start(argv)

    def start(self, argv):
        pid, fd = pty.fork()
        if pid == 0:
            os.execvp(argv[0], argv)
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
        return pid, fd

    # The game, as the library plays it.

    def output(self):
        """Take what the game wrote: into the screen, and onto ttyS1."""
        try:
            data = os.read(self.game, READ_SIZE)
        except OSError:
            data = b""
        if not data:
            self.over = True
            return
        self.stream.feed(data)
        if self.screen_port is not None:
            os.write(self.screen_port, data)
        self.updates += 1

    def drain(self):
        """Take the game's output until it is quiet."""
        waited = 0.0
        while not self.over and waited < DRAW_MAX:
            ready, _, _ = select.select([self.game], [], [], QUIET)
            if not ready:
                return
            self.output()
            waited += QUIET

    def read(self):
        self.screen = screens.read(Found(list(self.terminal.display), self.updates))
        self.screen.pets = self.pets()
        return self.screen

    def pets(self):
        """The squares the game shows in reverse video on the map: with
        hilite_pet, the pet's."""
        return [
            (column, row)
            for row in screens.MAP_ROWS
            for column, cell in self.terminal.buffer[row].items()
            if cell.reverse and cell.data.strip()
        ]

    def settle(self):
        self.drain()
        return self.read()

    def settle_again(self):
        """Read the screen at a task's start. A prompt the last command
        answered silently still shows its line, which reads as open; the
        last screen knew it as the map, and a screen that did not change
        since is the map still."""
        before = self.screen
        screen = self.settle()
        if before is not None and before.mode == screens.MAP and screen.rows == before.rows:
            screen.mode = screens.MAP
        return screen

    def keys(self, keys):
        os.write(self.game, keys.encode())
        return self.settle()

    # Tasks.

    def report(self, done):
        """Write a command's line, and say whether to stop: anything that
        came on ttyS2 stops the task, a stop or the next task, which the
        main loop then reads."""
        encoded = base64.b64encode(zlib.compress(msgspec.json.encode(done)))
        os.write(self.task_port, b"step " + encoded + b"\n")
        ready, _, _ = select.select([self.task_port], [], [], STOP_WAIT)
        if not ready:
            return False
        self.pending += os.read(self.task_port, READ_SIZE)
        return True

    def run_task(self, line):
        # The lines of this task follow this one: what a task stopped by
        # this one wrote comes before it.
        os.write(self.task_port, TASK + b"\n")
        stopped, played, error = "", 0, ""
        try:
            request = json.loads(line)
            self.wished = list(request.get("wished", self.wished))
            self.settle_again()
            stopped, played = tasks.run(self, request, self.report)
        except library.GameError as failure:
            error = str(failure)
        except Exception:
            error = traceback.format_exc()
        answer = {"stopped": stopped, "played": played, "error": error}
        os.write(self.task_port, b"done " + json.dumps(answer).encode() + b"\n")

    def play_pending(self):
        """Play every whole line that came on ttyS2, a task each, in order.
        A task reads what comes while it plays into `pending` too, so a
        request that stopped one is played next. A stop with no task
        playing has nothing to stop."""
        while True:
            text = self.pending.replace(b"\r", b"\n")
            line, newline, rest = text.partition(b"\n")
            if not newline:
                return
            self.pending = rest
            line = line.decode(errors="replace").strip()
            if line == RELOAD:
                self.reload()
            elif line and line != STOP:
                self.run_task(line)

    def reload(self):
        """Unpack the sources put in and reload the actions modules: the
        next task plays with them. Answer with the zip's hash, or the
        error."""
        try:
            with open(CODE_ZIP, "rb") as f:
                data = f.read()
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                archive.extractall(CODE_DIR)
            for name in CODE_MODULES:
                importlib.reload(sys.modules[f"actions.{name}"])
            answer = hashlib.sha256(data).hexdigest()
        except Exception:
            answer = "error " + traceback.format_exc().replace("\n", " | ")
        os.write(self.task_port, RELOADED + b" " + answer.encode() + b"\n")

    def loop(self):
        # A program outside tells a disk with the driver by this line.
        os.write(self.task_port, READY + b"\n")
        while not self.over:
            self.play_pending()
            ports = [self.game, self.screen_port, self.task_port]
            ready, _, _ = select.select(ports, [], [])
            if self.game in ready:
                self.output()
            if self.screen_port in ready:
                os.write(self.game, os.read(self.screen_port, READ_SIZE))
            if self.task_port in ready:
                self.pending += os.read(self.task_port, READ_SIZE)
        os.waitpid(self.pid, 0)


if __name__ == "__main__":
    Driver().loop()
