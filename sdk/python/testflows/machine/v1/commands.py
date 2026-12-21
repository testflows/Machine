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
"""Commands of one run, built first and executed in order as one request."""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from . import results

if TYPE_CHECKING:
    from .runs import Run


@dataclass(frozen=True)
class _Command:
    """One command: the method of `Run` it is and the arguments it takes."""

    name: str
    args: tuple[Any, ...]
    options: tuple[tuple[str, Any], ...]


class Commands:
    """Commands of one run, executed in order by `execute`.

    Each method returns new commands with one more command, and changes
    nothing: build a sequence once and execute it as often as needed. Only
    `execute` does any work.

    Example:
        trial = run.commands().rewind("^ready").send("attack").run(within="20ms")
        for _ in range(100):
            rewound, sent, ran = trial.execute()

    Args:
        run (Run): The run the commands act on. Use `Run.commands` to make
            them.
        commands (tuple): The commands so far, in order; empty for none.
    """

    def __init__(self, run: "Run", commands: tuple[_Command, ...] = ()) -> None:
        self._run = run
        self._commands = commands

    def rewind(self, to: Any) -> "Commands":
        """Add a rewind, as `Run.rewind` takes it.

        Args:
            to (Any): The point, as `Run.rewind` takes it.

        Returns:
            Commands: These commands and the rewind.

        Raises:
            TypeError: The arguments do not fit `Run.rewind`.
        """
        return self._with("rewind", (to,), {})

    def send(self, data: "str | bytes", **options: Any) -> "Commands":
        """Add input for a device of the run, as `Run.send` takes it.

        Args:
            data (str | bytes): The input, as `Run.send` takes it.
            **options: The options of `Run.send`, such as `device`.

        Returns:
            Commands: These commands and the input.

        Raises:
            TypeError: The arguments do not fit `Run.send`.
        """
        return self._with("send", (data,), options)

    def run(self, **options: Any) -> "Commands":
        """Add a run, as `Run.run` takes it.

        Args:
            **options: The options of `Run.run`, such as `within`.

        Returns:
            Commands: These commands and the run.

        Raises:
            TypeError: The arguments do not fit `Run.run`.
        """
        return self._with("run", (), options)

    def execute(self) -> results.Executed:
        """Execute the commands in order, and return what each did.

        The commands go to the session as one request when each is a rewind,
        input or a run bounded from now, and one after another otherwise.
        The result is the same either way. Each command runs once the one
        before it has finished and succeeded. A command that fails stops
        the sequence, and the machine stays where the failure left it.

        Returns:
            Executed: One step for each command, in order.

        Raises:
            InvalidArgument: A command refused an argument it checks without
                the session. Nothing ran. A refusal that depends on the
                machine is that command's step error.
            ServiceUnavailable: The session cannot be reached.
        """
        run = self._run
        if not self._commands:
            return results.Executed(steps=())
        calls = [
            _call(run, command.name, command.args, dict(command.options))
            for command in self._commands
        ]
        done = run._client._execute(calls)
        failed = next(
            (i for i, d in enumerate(done) if isinstance(d, Exception)), len(done)
        )
        return results.Executed(
            steps=tuple(
                _step(command.name, i, failed, done[i])
                for i, command in enumerate(self._commands)
            )
        )

    def _with(
        self, name: str, args: tuple[Any, ...], options: dict[str, Any]
    ) -> "Commands":
        """These commands and one more, its arguments checked against the
        method of `Run` it is."""
        method = getattr(type(self._run), name)
        inspect.signature(method).bind(self._run, *args, **options)
        command = _Command(name, args, tuple(options.items()))
        return Commands(self._run, (*self._commands, command))

    def __repr__(self) -> str:
        names = ".".join(command.name for command in self._commands)
        return f"Commands({self._run!r}{'.' if names else ''}{names})"


def _call(run: "Run", name: str, args: tuple[Any, ...], options: dict[str, Any]) -> Any:
    """The call of `run`'s method `name` with its arguments."""
    method = getattr(run, name)
    return lambda: method(*args, **options)


def _step(name: str, at: int, failed: int, done: Any) -> results.Step:
    """Command `at`'s step: ran up to the first that failed, `failed`."""
    if at > failed:
        return results.Step(command=name, ran=False)
    if isinstance(done, Exception):
        return results.Step(command=name, ran=True, error=done)
    return results.Step(command=name, ran=True, result=done)
