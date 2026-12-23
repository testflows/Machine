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
