"""Run from the NetHack directory with python3 -m tests.run."""

from testflows.core import Feature, Scenario, TE, TestModule, loads, main

from . import agents, campaign, strategy, history, tactics


@TestModule
def regression(self):
    """Exercise the harness without a Machine session or model credentials."""
    for suite in (agents, campaign, strategy, history, tactics):
        with Feature(name=suite.__name__.split(".")[-1], flags=TE):
            for scenario in loads(suite, Scenario):
                Scenario(run=scenario, flags=TE)


if main():
    regression()
