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

"""Append-only evidence for one agent play, independent of the mutable path tree."""

import hashlib
import os
from pathlib import Path
import threading
import time
from uuid import uuid4
import zipfile

import msgspec

ROOT = Path(__file__).resolve().parents[1]


def preserve_source(pool):
    """Keep the actual harness and strategy, including uncommitted changes."""
    files = {}
    for pattern in (
        "*.py",
        "actions/*.py",
        "disk/*.py",
        "STRATEGY.md",
        "requirements.txt",
    ):
        for path in sorted(ROOT.glob(pattern)):
            files[str(path.relative_to(ROOT))] = path.read_bytes()
    key = hashlib.sha256(msgspec.msgpack.encode(files)).hexdigest()
    directory = Path(str(pool) + ".sources")
    directory.mkdir(exist_ok=True)
    target = directory / (key + ".zip")
    if not target.exists():
        tmp = directory / (uuid4().hex + ".tmp")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, data in files.items():
                archive.writestr(name, data)
        tmp.replace(target)
    return key


class Journal:
    """One writer shared by every worker and the single model conversation."""

    def __init__(self, pool):
        self.file = Path(str(pool) + ".events.jsonl")
        self.play = uuid4().hex
        self.lock = threading.Lock()

    def write(self, event, **fields):
        with self.lock:
            data = msgspec.json.encode(
                dict(event=event, play=self.play, at=time.time(), **fields)
            )
            with self.file.open("ab") as out:
                out.write(data + b"\n")
                out.flush()
                os.fsync(out.fileno())

    def action(self, branch, run, before, steps, reason):
        """Capture commands before an in-place rewind can discard them."""
        turns = lair_turns = 0
        previous = before
        commands = []
        for step in steps:
            if step.status:
                if previous:
                    elapsed = max(0, step.status.turn - previous.turn)
                    turns += elapsed
                    if getattr(step, "asmodeus", 0):
                        lair_turns += elapsed
                previous = step.status
            commands.append(
                dict(
                    command=step.command,
                    args=step.args,
                    keys=step.keys,
                    entry=step.entry,
                    messages=step.messages,
                    landmark_square=getattr(step, "landmark_square", None),
                    status=step.status,
                    mode=step.mode,
                    doom=step.doom,
                    topics=step.topics,
                    wished=step.wished,
                )
            )
        self.write(
            "action",
            branch=branch,
            run=run,
            reason=reason,
            turns=turns,
            lair_turns=lair_turns,
            commands=commands,
        )
