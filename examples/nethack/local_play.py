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

"""Play the local console game through the same tasks as the Machine driver."""

import json
import os
import shutil

from disk.driver import Driver
from actions import library, strategy, tasks


class LocalGame(Driver):
    def __init__(self):
        self.screen_port = None
        executable = shutil.which("nethack-console") or "/usr/games/nethack-console"
        self.start_game(
            [
                "env",
                "TERM=xterm",
                "NETHACKOPTIONS=runmode:teleport,!timed_delay,hilite_pet,!legacy,time,"
                "role:Valkyrie,race:dwarf,align:lawful,gender:female",
                executable,
                "-u",
                "Codex",
            ]
        )


def report(done):
    for message in done.messages:
        print(message)
    for window in done.windows:
        print("\n".join(window))
    return False


def main():
    game = LocalGame()
    try:
        game.settle()
        while not game.over:
            print(game.screen.text)
            print(game.screen.mode, strategy.topics(game.screen))
            try:
                line = input("play> ").strip()
            except EOFError:
                return
            if line == "save":
                game.keys("S")
                if "Really save? [yn" in game.screen.text:
                    game.keys("y")
            elif line.startswith("key "):
                game.keys(json.loads(line[4:]))
            elif line:
                try:
                    request = (
                        json.loads(line)
                        if line.startswith("{")
                        else {"task": "act", "commands": [{"command": line}]}
                    )
                    print(tasks.run(game, request, report))
                except (ValueError, KeyError, TypeError, library.GameError) as error:
                    print(error)
            else:
                game.settle_again()
        print(game.screen.text)
    finally:
        os.close(game.game)
        os.waitpid(game.pid, 0)


if __name__ == "__main__":
    main()
