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

"""Run from the NetHack directory with python3 -m tests.run."""

from testflows.core import Feature, Scenario, TE, TestModule, loads, main

from . import agents, campaign, strategy, history, tactics, maintenance


@TestModule
def regression(self):
    """Exercise the harness without a Machine session or model credentials."""
    for suite in (agents, campaign, strategy, history, tactics, maintenance):
        with Feature(name=suite.__name__.split(".")[-1], flags=TE):
            for scenario in loads(suite, Scenario):
                Scenario(run=scenario, flags=TE)


if main():
    regression()
