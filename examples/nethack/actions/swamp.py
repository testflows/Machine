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

"""Return through Juiblex's swamp in NetHack 3.6.7."""

from . import kit, screen as screens, tasks

ROLES = ("north", "express", "center", "combat", "south", "express", "east", "supplies")


def key(steps, depth):
    """Only descendants of the same saved first visit share a generated map."""
    for step in steps:
        if step.status and not step.status.area and step.status.dlvl == depth:
            return f"{depth}/{step.id}" if step.id else None
    return None


def eligible(status):
    return status and not status.area and 29 <= status.dlvl <= 36


def sighting(screen, steps, known):
    """Record the staircase separately from a possible retreat near it."""
    status = screen.status
    if not eligible(status) or screen.mode != screens.MAP or not kit.returning(steps):
        return None
    if "Hallu" in status.conditions:
        return None
    recent = []
    for s in reversed(steps[-24:]):
        if not s.status or s.status.area or s.status.dlvl != status.dlvl:
            break
        recent.extend(s.messages)
    if not known and not any("Juiblex" in m for m in recent):
        return None
    stairs = [p for p in screen.find("<") if 69 <= p[0] <= 79]
    if len(stairs) == 1:
        return "stairs", stairs[0]
    hero = tasks.hero_of(screen)
    if hero and 69 <= hero[0] <= 79:
        if any("staircase up here" in m for m in steps[-1].messages):
            return "stairs", hero
        if any("Juiblex engulfs you" in m for m in recent):
            return "lead", hero
    return "swamp", None


def goal(status, notes, role):
    """A risky scout can contribute a location even if it must rewind."""
    if not eligible(status) or not notes:
        return ""
    hint = "Juiblex swamp. Upstairs in east columns 69–79. No ordinary teleport. Recheck the Amulet after theft. "
    if "TermIll" in status.conditions and role not in ("combat", "express"):
        return hint + "Cure now or rewind to before engulfment."

    if "stairs" in notes:
        return (
            hint
            + f"Upstairs seen at {notes['stairs']}. Confirm locally, cross with levitation and climb immediately. Rewind uncured TermIll."
        )
    if "lead" in notes:
        hint += f"Check near {notes['lead']} first, an unconfirmed retreat location. "
    if role == "express":
        return hint + (
            "Juiblex Express scout. Wield Excalibur, let Juiblex engulf you, strike from inside until he retreats toward the upstairs. "
            "Inspect the new position. Without a verified sickness cure rewind before infection after scouting. Never continue the return sick."
        )
    if role == "combat":
        return hint + (
            "Combat trial. Only with a sickness cure, zap charged digging while inside Juiblex to leave him at 1 HP. "
            "Cure immediately, finish with Excalibur and check illness again. Avoid expulsion over water. "
            "Death and stoning fail. If digging is empty or no cure, switch to eastward evasion."
        )
    if role == "supplies":
        return (
            hint
            + "Check reachable potions for a verified cure. Avoid combat, stay on dry land without Lev or Fly. If none are available, scout east."
        )

    return hint + (
        f"Take the {role if role in ('north','south','center') else 'direct'} eastward route. "
        "Verify Lev or Fly before crossing water. Skip combat and loot. Rewind engulfment without a cure."
    )


CURES = (
    "For TermIll use holy water while lawful, blessed healing, non-cursed extra/full healing "
    "or eucalyptus, or try a non-cursed unicorn horn. A plain horn is not a unicorn horn. "
    "Verify TermIll clears. Do not pray in Gehennom."
)
