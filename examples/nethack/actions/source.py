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

"""Bounded, read-only searches of a verified NetHack release archive."""

from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from zipfile import ZipFile

TAG = "NetHack-3.6.7_Released"
URL = f"https://codeload.github.com/NetHack/NetHack/zip/refs/tags/{TAG}"
ARCHIVE = Path(__file__).resolve().parents[1] / "pools" / "NetHack-3.6.7.zip"
SHA256 = "10847a07c9673c2dd538341c6ea7d57f653f740c30eef1e15a5040fc89ab03e7"

TOOL = dict(
    type="function",
    name="source",
    description=(
        "Read NetHack 3.6.7 rules. Search a literal message fragment or C symbol with query. "
        "Then request file and line for surrounding code. No game turns spent."
    ),
    inputSchema=dict(
        type="object",
        properties=dict(
            query=dict(type="string", minLength=3, maxLength=110),
            file=dict(type="string", maxLength=90),
            line=dict(type="integer", minimum=1),
        ),
        additionalProperties=False,
        anyOf=[dict(required=["query"]), dict(required=["file", "line"])],
    ),
)


def verify(data):
    if sha256(data).hexdigest() != SHA256:
        raise ValueError("NetHack source archive checksum mismatch")


def install():
    """Explicit setup only. Game tools never download files."""
    with urlopen(URL, timeout=45) as response:
        data = response.read(16 * 1024 * 1024)
    verify(data)
    ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=ARCHIVE.parent, delete=False) as tmp:
        tmp.write(data)
    Path(tmp.name).replace(ARCHIVE)


@lru_cache(maxsize=1)
def files():
    data = ARCHIVE.read_bytes()
    verify(data)
    prefix = f"NetHack-{TAG}/"
    result = {}
    with ZipFile(BytesIO(data)) as archive:
        for member in archive.namelist():
            name = member.removeprefix(prefix)
            if name.startswith(("src/", "include/", "dat/")) and name.endswith(
                (".c", ".h", ".des")
            ):
                result[name] = archive.read(member).decode("latin-1").splitlines()
    return result


def lookup(query="", file="", line=None):
    """Only address entries in the fixed in-memory game source index."""
    try:
        index = files()
    except (OSError, ValueError):
        return "Verified game source unavailable. Consult strategy and test on a reversible fork."
    if file and file not in index:
        return "Unknown game file. Search by query for an exact file name."
    if line is not None:
        if file not in index or not 1 <= line <= len(index[file]):
            return "Choose a line inside a listed game file."
        start = max(1, line - 12)
        return (
            file
            + "\n"
            + "\n".join(
                f"{n}: {row[:180]}"
                for n, row in enumerate(index[file][start - 1 : line + 12], start)
            )
        )
    query = query.strip().lower()
    if len(query) < 3:
        return "Use at least three non-space characters."
    found = []
    for name in [file] if file else index:
        for n, row in enumerate(index[name], 1):
            if query in row.lower():
                found.append(f"{name}:{n} {row.strip()[:150]}")
                if len(found) == 12:
                    return "\n".join(found)
    return (
        "\n".join(found)
        or "Try a shorter message fragment, object constant or function name."
    )


if __name__ == "__main__":
    install()
    print(f"Verified {TAG} at {ARCHIVE}")
