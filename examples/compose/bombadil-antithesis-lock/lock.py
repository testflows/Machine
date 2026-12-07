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

"""Write the lock page for a code of A, B and C, such as ABCCBA.

    python3 lock.py ABCCBA > index.html

Each letter of the code gets a branch of its own in the page's script.
Bombadil numbers the blocks of the script as written, so one branch for
each step is what gives each step an edge of its own: a loop over the
steps would give every step the same edge.
"""

import sys

HEAD = """<!DOCTYPE html>
<!--
Copyright 2026 Katteli Inc.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.

A lock with three buttons. It unlocks when the code {code} is pressed in
order, and any other press starts over. The unlocking writes an error to the
console, so Bombadil's noConsoleErrors property fails when it gets there.
-->
<html>
<head>
    <title>Lock</title>
</head>
<body>
    <h1>Lock</h1>
    <button id="a">A</button>
    <button id="b">B</button>
    <button id="c">C</button>
    <script>
        let step = 0;
        function press(button) {{
"""

TAIL = """            }} else {{
                step = 0;
            }}
        }}
        for (const id of ["a", "b", "c"]) {{
            document.getElementById(id).addEventListener("click", () => press(id.toUpperCase()));
        }}
    </script>
</body>
</html>
"""


def page(code: str) -> str:
    """The page for the code: a branch for each letter, the last one unlocking."""
    lines = []
    for step, letter in enumerate(code):
        keyword = "if" if step == 0 else "} else if"
        lines.append(f'            {keyword} (button === "{letter}" && step === {step}) {{')
        if step == len(code) - 1:
            lines.append('                console.error("unlocked");')
            lines.append("                step = 0;")
        else:
            lines.append(f"                step = {step + 1};")
    return HEAD.format(code=code) + "\n".join(lines) + "\n" + TAIL.format()


def main(argv: list[str]) -> int:
    code = argv[1] if len(argv) > 1 else "ABC"
    if not code or set(code) - set("ABC"):
        print(f"lock.py: a code is letters A, B and C, not {code!r}", file=sys.stderr)
        return 2
    sys.stdout.write(page(code))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
