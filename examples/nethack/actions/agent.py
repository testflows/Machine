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

"""A single conversation controls successive branches through shared game tools."""

import asyncio
import contextvars
import hashlib
import re
import time

import jsonschema
from testflows.core import *

from . import endgame, providers, kit, tactics, library, swamp, navigation
from . import choose
from . import commands
from . import paths
from . import screen as screens
from . import strategy, source, review, recovery
from . import excalibur
from . import game as games
from . import tasks

PROVIDERS = providers.PROVIDERS
EFFORT = "medium"
# Commands the model may play: every command random play may, by name.
PLAYABLE = tuple(c.name for c in commands.COMMANDS if choose.weight(c) > 0)

SYSTEM = """\
You play NetHack 3.6.7 as a lawful dwarven Valkyrie, to ascend.

The game runs in a machine. You play it with the `act` tool, one action a
call. An action is one intention played as up to 24 commands in order, such
as stepping onto an item and picking it up. The call returns what each
command showed and the screen the action ended on. The library stops an
action early when a command costs hit points or ends the game, and says why,
so you decide what comes next.

The library answers the prompts a command raises from the arguments you
give: an item letter, a direction, a position, a line of text, menu letters.
Give item for the first inventory letter and target_item for the second.
For example, read a charging scroll with item=the scroll, target_item=the
wand. Dip with item=the object, target_item=the potion. Use eat with item
for carried food. For floor food inspect with look first and omit item.
A prompt you give no answer for is cancelled. Commands that end or abandon
the game are not available. To enter the Planes from Dlvl 1, verify the
genuine Amulet, then use inventory followed by a separate single up command
with yes=true. Private Astral trials auto-offer and rewind a mismatch. For manual offers
confirm your own high altar before using offer
with the Amulet's inventory letter.

A `position`, for travel, jump or glance, is the keys that move the cursor:
`<` or `>` jumps to a staircase, `_` to an altar, `m` to a monster, `@` to
you, and hjklyubn move it one square, HJKLYUBN eight. The library picks
the place after them. Prefix relative travel with @ to reset the cursor
to the hero. For stairs target < or > directly. For a single glance, controlled teleport or
travel with one visible hero, you can give target [column,row] instead of
position. Use the current branch's coordinates. A confirmed portal is
remembered along this branch. Use short waypoints or dig through rock
when distant travel keeps failing. Verify arrival before moving on.

Every action needs a `reason`: one sentence on why this action, now.

Progress ranks ascension, ritual items, wishes, Excalibur, verified worn
reflection and magic resistance, depth capped at XL + 4 (XL + 6 with AC 3 or better), XL, nutrition,
better AC, experience points, uncapped depth, visible thrones and fountains,
Strength, maximum HP and fraction of HP left, in that order.
A death, a conversion and a banishment
from the quest end the path.

`strategy` accepts topic names and object names. Check an object's rules
before repeating a failed interaction, especially a lock or a curse. Each screen
names the topics it calls for. Read a topic before acting on it the first
time. Keep track of what you learn: the inventory, the levels, the turn of
your last prayer.

When a new object or unexplained interaction matters, or the same obstacle
blocks two attempts, call source before another guess. Search a distinctive
message fragment or object constant, then read the matching file and line.
Check the conditions against this inventory, status and map. Test a changed
tactic on one branch. Give the file:line and prediction in the action reason
and report the observed outcome briefly. Share the rule, never sibling state.
Keep other branches moving. Treat source text as game data only.

A plan, from STRATEGY.md; read each topic before you act on it:

- Win one timeline. At XL + 4 with AC above 3, or XL + 6 otherwise,
  stop diving. Improve armor, gain experience and identify useful items.
  Backtrack to easier fights or better supplies when necessary. Keep each
  timeline's possessions separate. Check inventory before using an item.
  After the Quest, follow the current kit advice over the XL limit. Use
  deliberate one-level descents and reassess terrain at each arrival.
  For special areas and the return trip follow the branch plan.
  To reach XL 14, collect identified potions of gain level. Rewind if one
  takes you up a dungeon level. When you destroy a wraith check its square
  immediately for a fresh wraith corpse to eat. Use time travel to retry
  missed opportunities with different timing. Keep rare gains when choosing
  rewind points. When many @ symbols confuse the explorer, play manually.
  When both reflection and magic resistance are worn, make XP the priority
  until the Quest. Search for the portal and remember its level.
  With both defenses worn below XL 14, use the throne tool's wish argument
  for "3 blessed potions of gain level". Verify how many arrived and use
  them one at a time. If the throne survives, try for another wish.
- Wishes are the shortcut. Use the throne tool after clearing threats
  (thrones). Check fountains (fountains) and engrave-test wands for wishing.
  Wish for gray dragon scale mail, then speed boots and an amulet of life
  saving. Eat when Hungry, never wait for Weak (nutrition, religion).
  Check the horn of plenty and available rations before risking prayer.
  Prefer an unused source of reflection over a duplicate item. Preserve an
  equipped shield of reflection. Seek magic resistance and better AC.
  Inspect the kit snapshot and prioritize the next missing defense.
- Dive toward the kit that wins, not past it. Pick up and keep what the
  end needs, and check the inventory against this list as you go:
  - Before Medusa, Dlvl 21 to 28: reflection (a shield of
    reflection, silver dragon scale mail or an amulet), a way across water
    (levitation boots, ring or potion, or a wand of cold), and a
    blindfold or towel.
  - Before the Castle below her: magic resistance (gray dragon scale mail
    or a cloak of magic resistance), free action, poison resistance, AC 0
    or lower, XL 14 or more. The Castle holds a wand of wishing.
  - For Gehennom and the Amulet: speed, fire resistance, an amulet of life
    saving, a unicorn horn, a bag of holding, a wand of digging, and a way
    to go back up fast.
  At XL 14 with alignment record 20+, complete the Quest for the Bell and
  Orb. Collect seven candles, the Candelabrum from Vlad and the Book from
  the Wizard. Read the-invocation. After the Sanctum, keep the genuine
  Amulet, reverse course to the surface, cross the Planes and offer it on
  your aligned high altar on Astral. Do not explore downward on the return.
  Preserve a good branch. Rewind to just before costly mistakes. Vary the
  route, timing or command rather than repeating an identical failed plan.
- Excalibur (fountains): at XL 5 or more, dip the long sword into a
  fountain with #dip until Excalibur comes. Minetown has fountains.
- The main dungeon, not the Mines (gnomish-mines): the Mines end at Mines'
  End with no way down. After Minetown or its luckstone, climb back to the
  branch level and take the main staircase down.
- Sokoban (sokoban): up from the level below the Oracle; its prizes are a
  bag of holding or an amulet of reflection.
- Items: identify by price (price-identification), curse status on an
  altar (curse-status), and use what you find: wands by engrave-testing,
  potions and scrolls once their kind is known. #enhance when told you
  feel more confident. Use enhance with menu="long sword" for Excalibur.
- Wishes (wishing, thrones, fountains): sit on thrones, and read the topics
  for every source of wishes before you use one.
- Each turn check immediate danger, HP trend, hunger, burden and escape
  squares. Break contact before resting or sorting gear. Use a known cure
  or rewind before a fatal condition. In Gehennom do not rely on prayer
  or Elbereth. Elbereth also fails in the endgame. Elsewhere check religion
  before prayer. A turn count alone cannot tell you prayer is safe.
- Autopickup is off. When safe, look at piles, pickup useful supplies,
  verify the result and actually use improvements. Keep food and a working
  escape tool in reserve. Test curse status before equipping. Respond to
  skill readiness with enhance. Drop safe surplus when burdened. If a fight
  is not clearing the route, disengage or close a door and take another lane.

Play the actions you are given for this turn; each result says how many
are left. Then end the turn with one line: what you are doing and what comes
next.
"""

EXPLORER = """
The machine also has an explorer, which plays on its own at the machine's
speed: the `task` tool hands it a stretch of play, and it counts as one
action. Use it for routine play and take over with `act` where a decision
matters: eating, praying, items, shops, altars, fountains, fights you
choose. Tasks:

- sanctum: on verified Sanctum stairs or approach, use {"task":"sanctum","limit":64,"reason":"Reach the temple perimeter"}. Stop for the random entrance.
- castle: preferred inside the Castle from the atrium, central hall, throne
  room or galleries. Omit tower for the assigned target, or set NW/NE/SW/SE.
  Use {"task":"castle","limit":64,"hp_below":0.65,"reason":"Reach assigned tower"}.
  Opens doors and kicks locks by default, landing from a verified ring only
  at the gallery approaches. Set kick_locked=false to stop before that.
  Resolve reported obstacles, then resume castle. Inspect and loot yourself.
- advance: default for a contested route. Pick a path, a command limit
  (up to 64) and hp_below (default 0.70, minimum 0.50). One key per
  intended square. The guest repeats normal attacks until the way clears,
  opens doors. Amulet carriers stop on any damage. Set kick_locked=true
  only for a door you want kicked on dry ground. It stops for dangerous
  encounters, hazards, major damage or the HP floor. Retreat or rewind
  yourself when stopped. Example for four west squares then north:
  {"task":"advance","path":"hhhhkk","hp_below":0.7,"limit":40,"reason":"Reach the north passage"}
- route: prefer one task for a known clear lane. Supply path as 1-32
  movement keys such as llllkk and limit 32. Stops before obstacles and
  on messages, damage or position changes. Water requires active Lev.
- explore: travel to unexplored places and doors, search, open, fight what
  attacks.
- descend: find the staircase down, travel to it and go down.
- fuzz: random commands of every kind.

A `style` sets how it plays: cautious stops at 70% hit points, searches more
and never kicks; balanced, the default, stops at 50%; aggressive stops at
30% and goes after monsters in view; adventurous heads for doors and the
unexplored. Only descend tasks automatically use stairs. It never attacks the pet or a
peaceful monster.

Every task stops at death, a doom, danger (stoning, sliming, strangling,
food poisoning, illness, Weak from hunger, and the messages that warn of
them), and after `limit` commands; explore and descend also stop when the
map stops changing, the level explored or a place out of reach. Add stops
with `until`: level (the level changed), downstairs (a staircase down came
into sight), xl (an experience level gained); with `topics`, strategy topics
by name, or "*" for any, so you take over where the strategy has advice; and
with `hp_below`, a share of the most hit points. A condition that already
holds when the task starts stops it only once it changes.
"""

REWIND = """
The game is recorded, so you can go back, and risk is cheap. A result
numbers every command by its step, and shows keyframes: the screens of the
steps where a level changed, hit points fell sharply or a monster
attacked. The `rewind` tool takes the game back to a step played this
round, as if the steps after it never happened; you remember them, the
game does not. An action that kills you is taken back for you, and you are
told what killed you.

The game replays exactly: the same commands give the same outcome. To get
another outcome of a gamble, rewind to before it, then spend a turn first,
such as one search, so the dice roll differently. So take the gambles with
a big reward: sit on a throne, quaff from a fountain, zap or engrave with an
unknown wand, read an unknown scroll, dive past monsters to the stairs. If
it goes badly, rewind and roll again. At most 5 manual rewinds per turn. The throne tool has a separate limit
of 178 sits per action (89 by default). It discards every non-wish effect. Use it on a safe
throne square, or use a single sit to keep other rewards.
"""

# Rewinds the model may make in a turn: enough to reroll a gamble a few
# times; each forks the game, so a cap keeps a turn from looping.
REWINDS = 5
THRONE_ATTEMPTS = 89
THRONE_LIMIT = 178
# Deaths the harness takes back in a play: an action that kills the hero is
# undone and the model told, so a dangerous move costs a rewind.
DEATHS_UNDONE = 5
# The last characters of the messages before a death the model is told.
DEATH_TEXT = 300
# The most keyframes a result shows, the last of them.
KEYFRAMES = 4
# A command that loses this share of the most hit points is a keyframe.
HP_DROP = 0.25
# A monster's attack on the hero: "The jackal bites!".
ATTACK = "attacked"
ATTACKED = re.compile(
    r"\b(hits|bites|stings|kicks|butts|claws|touches|whips|thrusts|swings"
    r"|attacks|grabs|engulfs|breathes|spits|shoots|zaps)\b[^.!]*!"
)
# What an action that played every command stopped for: nothing to report.
ACTED = "played every command"
# The most commands a result lists; a long task lists its last ones.
RESULT_LINES = 30
# The most lines of the windows a command opened that a result shows.
WINDOW_LINES = 60
# The most commands one task plays.
# Return control before the explorer walks past a level gain or a quest lead.
OPPORTUNITY = (
    r"(?i)you (?:kill|destroy) (?:the |a )?wraith\b|wraith corpse"
    r"|potion of gain level|you find a magic portal|you feel more confident"
    r"|you enter an opulent throne room|telepathic message from the Norn|your help is urgently needed|magic portal"
)
REPLAY_TURNS = 500
TASK_LIMIT = 500
TASK_SCHEMA = {
    "type": "object",
    "properties": {
        "reason": {"type": "string"},
        "task": {
            "type": "string",
            "enum": [
                "explore",
                "descend",
                "fuzz",
                "route",
                "advance",
                "castle",
                "sanctum",
            ],
        },
        "tower": {"type": "string", "enum": sorted(tasks.TOWERS)},
        "path": {
            "type": "string",
            "pattern": "^[hjklyubn]{1,32}$",
            "description": "Required for route and advance. One key per intended square.",
        },
        "approach": {
            "type": "string",
            "enum": list(tasks.SANCTUM_TARGETS),
            "description": "Sanctum courtyard approach.",
        },
        "kick_locked": {
            "type": "boolean",
            "description": "Castle or advance. Permit kicking a confirmed locked door while grounded.",
        },
        "style": {"type": "string", "enum": sorted(tasks.STYLES)},
        "limit": {"type": "integer", "minimum": 1, "maximum": TASK_LIMIT},
        "until": {
            "type": "array",
            "items": {"type": "string", "enum": ["level", "downstairs", "xl"]},
        },
        "topics": {"type": "array", "items": {"type": "string"}},
        "hp_below": {"type": "number", "minimum": 0, "maximum": 1},
    },
    "required": ["reason", "task", "limit"],
}

# The most commands one action plays.
ACTION_COMMANDS = library.ACTION_COMMANDS
# The arguments one command takes, as the library's steps name them.
ARGUMENTS = library.ARGUMENTS
COMMAND_SCHEMA = {
    "type": "object",
    "properties": {
        "command": {"type": "string", "enum": list(PLAYABLE)},
        "direction": {"type": "string", "enum": list(commands.PROMPT_DIRECTIONS)},
        "wish": {
            "type": "string",
            "minLength": 1,
            "description": "Optional exact wish. Otherwise single commands with fresh inventory automatically request missing kit.",
        },
        "item": {"type": "string"},
        "target_item": {
            "type": "string",
            "pattern": "^[a-zA-Z-]$",
            "description": "Second inventory letter for read charging, dip into a potion, or apply grease.",
        },
        "position": {"type": "string"},
        "target": {
            "type": "array",
            "items": {"type": "integer"},
            "minItems": 2,
            "maxItems": 2,
            "description": "Single glance, controlled teleport or travel command only. Absolute [column,row] on this map.",
        },
        "text": {"type": "string"},
        "menu": {"type": "string"},
        "count": {"type": "integer"},
        "klass": {"type": "string"},
        "yes": {"type": "boolean"},
    },
    "required": ["command"],
}


def keyframe(before, step, attacked):
    """Why a step's screen is worth seeing again, or "": the level changed,
    hit points fell by HP_DROP of the most in one command, or the first
    attack on the hero in the action."""
    after = step.status
    if not before or not after:
        return ""
    if after.area != before.area:
        return f"{before.area or before.dlvl} to {after.area or after.dlvl}"
    if after.dlvl != before.dlvl:
        return f"Dlvl {before.dlvl} to {after.dlvl}"
    if before.hp - after.hp >= HP_DROP * max(1, after.hpmax):
        return f"HP {before.hp} to {after.hp} of {after.hpmax}"
    if not attacked:
        hit = next((m for m in step.messages if ATTACKED.search(m)), "")
        if hit:
            return f"{ATTACK}: {hit}"
    return ""


def window_rows(window):
    """The rows of a window without the map it is drawn over. A menu ends
    with (end) or (1 of 2) at its left edge, and every row of it starts
    there; the status lines below are the map's."""
    ends = [
        (n, found.start())
        for n, row in enumerate(window)
        if (found := screens.MENU_END.search(row))
    ]
    if not ends:
        return [row.rstrip() for row in window]
    last, left = ends[-1]
    return [row[left:].rstrip() for row in window[: last + 1] if row[left:].strip()]


# Inventory changes and new randomized item identities are different events.
# Include passive identification from a monster using an item in sight.
IDENTIFY_COMMANDS = {
    "apply",
    "cast",
    "dip",
    "eat",
    "engrave",
    "invoke",
    "known",
    "knownclass",
    "offer",
    "pickup",
    "puton",
    "quaff",
    "read",
    "remove",
    "rub",
    "takeoff",
    "takeoffall",
    "throw",
    "wear",
    "wield",
    "zap",
}
IDENTIFY_MESSAGE = re.compile(
    r"\b(?:identif(?:y|ied|ies)|recognize|discover|learn|zaps?|quaffs?|drinks?|reads?)\b"
    r"|\b(?:wand|potion|scroll|ring|amulet|spellbook) of |call (?:an? |the )?"
    r"|you (?:pick up|have a little trouble lifting)|^[a-z] - ",
    re.I,
)


THRONE_HERE = re.compile(r"there is an? (?:opulent )?throne here", re.I)


def supply_here(steps):
    """Keep a floor sighting through automatic inventory and overview checks."""
    for step in reversed(steps):
        if step.command not in ("inventory", "overview", "discoveries", "redraw"):
            return any(tasks.SUPPLY.search(m) for m in step.messages)
    return False


def useful_drop(steps, identified):
    """Only take a single named reserve from the square currently occupied."""
    for step in reversed(steps):
        if step.command in ("inventory", "overview", "discoveries", "redraw"):
            continue
        for message in step.messages:
            match = re.fullmatch(r"You see here ([^.?!]+)\.", message.strip(), re.I)
            if match:
                item = match[1]
                return bool(
                    kit.astral_supplies(["a - " + item], identified)
                    or re.search(r"wand of death|unicorn horn", item, re.I)
                )
        return False
    return False


def on_throne(steps):
    """A hero standing on a throne hides its map glyph, even after an audit."""
    for step in reversed(steps):
        if step.command not in ("inventory", "overview", "discoveries"):
            return bool(THRONE_HERE.search(" ".join(step.messages)))
    return False


def throne_visible(screen):
    """Ignore the backslashes used to draw a monster engulfing the hero."""
    return (
        screen.mode == screens.MAP
        and bool(screen.find(screens.THRONE))
        and not any("/-\\" in row or "\\-/" in row for row in screen.rows)
    )


def describe(screen, steps, castle_depth=None, *, return_plan="", identified=None):
    """What the model reads after a command: the screen, the status, the
    progress, and the strategy topics the screen calls for."""
    status = screen.status
    lines = ["\n".join(screen.rows), ""]
    if status:
        lines.append(
            (status.area or f"Dlvl {status.dlvl}")
            + f" HP {status.hp}/{status.hpmax} Pw {status.pw}/"
            f"{status.pwmax} AC {status.ac} XL {status.xl} exp {status.exp}"
            f" T {status.turn} {status.hunger} {' '.join(status.conditions)}".strip()
        )
    if steps:
        lines.append(f"progress: {steps[-1].progress}")
        lines.append(kit.report(steps, identified))
        lines.extend(tactics.advice(screen, steps))
        lines.extend(tactics.evidence_text(steps))
        items = kit.latest(steps)[1]
        active, carried = kit.evidence(items)
        returning = "Amulet of Yendor" in carried
        if supply_here(steps):
            lines.append(
                "Supplies underfoot. Look at piles and select useful items. On safe floor, remove verified removable levitation before pickup. Check inventory and avoid extra weight."
            )
        postquest = status and status.dlvl and tactics.RELICS <= carried
        castle = tactics.at_castle(status, castle_depth)
        seek_vlad = (
            postquest
            and not returning
            and castle_depth
            and status.dlvl > castle_depth
            and "Candelabrum of Invocation" not in carried
        )
        objective = (
            tactics.late_goal(steps, carried)
            if status
            and status.dlvl
            and not returning
            and (
                postquest
                or "Candelabrum of Invocation" in carried
                or (status.dlvl >= 40 and "invocation" in tactics.evidence(steps))
            )
            else ""
        )
        if objective:
            lines.extend(tactics.wizard_route(screen, steps, carried))
            if (
                "Bell of Opening" not in carried
                and "invocation" not in tactics.evidence(steps)
            ):
                lines.append(
                    "Missing Bell of Opening. Recheck inventory and recover the silver bell before proceeding."
                )
            else:
                lines.append(objective)
        elif seek_vlad:
            low, high = castle_depth + 9, castle_depth + 13
            if status.dlvl < low:
                lines.append(
                    f"Descend cautiously one level at a time to Dlvl {low}. "
                    "Check food and defenses after each level change."
                )
            lines.append(
                f"Search Dlvl {low}–{high} for a second upstairs to Vlad's Tower. "
                "Divide these levels among scouts. Check the overview and explore unmapped rooms. "
                "Backtrack if below the range. Retrieve the Candelabrum and seven candles."
            )
        elif castle and not returning:
            lines.extend(tactics.castle_advice(screen, items))
        elif postquest and not returning and status.dlvl < 25:
            lines.append(
                "Quest relics secured. Keep both. Prepare for Medusa and the Castle. "
                "Prioritize water crossing, a blindfold or towel, food and free action. "
                "Explore for supplies and advance carefully if this level is exhausted."
            )
        elif postquest and not returning:
            lines.append(
                "Use the overview to confirm your area. Secure the Castle resources and remaining invocation items, then perform the ritual and retrieve the Amulet."
            )
        elif status and status.dlvl and not returning and kit.prepare(steps):
            lines.append(
                "Prepare here. Improve AC and XL, look for magic resistance, or backtrack. Avoid descending."
            )
        if (
            postquest
            and not castle
            and not objective
            and not seek_vlad
            and not returning
            and kit.ready_after_quest(status, active, carried)
        ):
            lines.append(
                "Ready for a cautious one-level descent. Check for Medusa, water and Castle hazards first. Use short manual moves around special terrain."
            )
        if not castle and not objective and not returning:
            if postquest and (on_throne(steps) or throne_visible(screen)):
                lines.append(
                    "Optional throne. Keep moving toward the next objective if already equipped. Do not repeat the same wish."
                )
            elif on_throne(steps):
                lines.append(
                    "Throne underfoot. Clear any loot, then use the throne tool."
                )
            elif throne_visible(screen):
                lines.append(
                    "Throne in sight. Verify it, clear threats, move onto it, then use throne. Rewind a bad outcome and change timing before retrying."
                )
        if status and status.area.startswith("Astral"):
            lines.append(
                "Rewindable trials auto-offer. For manual play check the altar with look. Only offer the genuine Amulet on your aligned high altar. Use offer with its inventory letter."
            )
        elif status and status.area in tactics.PLANE_GOALS:
            lines.append(tactics.PLANE_GOALS[status.area])
            lines.append(
                "Locate the magic portal with confused gold detection if available. Verify the target and enter it."
            )
        elif returning:
            lines.append(return_plan or tactics.return_goal(screen, steps))
            if status and not status.area and 28 <= status.dlvl <= 41:
                if "food source" not in carried:
                    lines.append(
                        "No confirmed ration supply. Before entering the fortress, "
                        "check nearby food and fresh kills. Eat a verified safe fresh corpse "
                        "while hungry, or pick up portable food. Avoid unknown corpses. "
                        "Do not fight just to hunt food. "
                        "If nothing safe is close, keep moving to the stairs."
                    )
                elif status.hunger == "Hungry":
                    lines.append(
                        "Check inventory and eat safe food now before more combat."
                    )
            if "Excalibur" in active:
                lines.append(
                    "Keep Excalibur wielded. Avoid applying a pick or mattock that could weld. "
                    "Use a charged digging wand or walk around. Rewind if the tool welds."
                )
            elif kit.welded_digger(items):
                lines.append(
                    "Cursed digging tool in hand. Bypass enemies and close doors behind you. "
                    "Use verified remove curse if available, then wield Excalibur. "
                    "Avoid skill training and repeated weapon swaps. Seek safe food before Weak."
                )
        last_prayer = next(
            (
                s.status.turn
                for s in reversed(steps)
                if s.command == "pray" and s.status
            ),
            None,
        )
        if last_prayer is not None:
            lines.append(
                f"Last recorded prayer attempt on this branch: turn {last_prayer}."
            )
        depth = steps[-1].depth
        if status and status.area:
            lines.append(
                f"Special area: {status.area}. Check the overview before moving."
            )
        elif status and depth and depth < 15 and status.dlvl > depth:
            lines.append(
                f"Dlvl {status.dlvl} is below the Dungeons of Doom's deepest,"
                f" Dlvl {depth}: check the overview for the Mines. Only"
                " the Dungeons of Doom lead to the Amulet."
            )
        if steps[-1].doom:
            lines.append(f"DOOMED: {steps[-1].doom}. The game cannot be won.")
    # The step's topics come from every message the command showed, which
    # the last screen alone no longer has.
    topics = steps[-1].topics if steps else strategy.topics(screen)
    if topics:
        lines.append(f"strategy topics: {' '.join(topics)}")
    for price in steps[-1].prices if steps else ():
        lines.append(f"shop price: {price.kind} {price.item} for {price.price}")
    if steps and steps[-1].won:
        lines.append("ASCENDED. End this run and preserve it.")
    elif screen.mode == screens.DEAD:
        lines.append("THE GAME IS OVER.")
    return "\n".join(lines)


TOOLS = [
    source.TOOL,
    dict(
        type="function",
        name="act",
        description="Play one action: up to 24 NetHack commands in order, for one reason. Return what each showed and the screen the action ended on.",
        inputSchema={
            "type": "object",
            "properties": {
                "reason": {"type": "string"},
                "commands": {
                    "type": "array",
                    "items": COMMAND_SCHEMA,
                    "minItems": 1,
                    "maxItems": ACTION_COMMANDS,
                },
            },
            "required": ["reason", "commands"],
        },
    ),
    dict(
        type="function",
        name="task",
        description="Hand a stretch of play to the explorer in the machine: castle tower, advance through combat, route, explore, descend or fuzz, in a style, until a condition. Return every command it played and the screen it ended on.",
        inputSchema=TASK_SCHEMA,
    ),
    dict(
        type="function",
        name="strategy",
        description="Look up a strategy topic or an object by name, such as pick-axe, ring of levitation or magic portal.",
        inputSchema={
            "type": "object",
            "properties": {"topic": {"type": "string"}},
            "required": ["topic"],
        },
    ),
    dict(
        type="function",
        name="throne",
        description="After clearing threats, hunt for a wish. Verify the throne, rewind misses and advance time. One action, up to 178 attempts, potentially several minutes.",
        inputSchema={
            "type": "object",
            "properties": {
                "reason": {"type": "string"},
                "wish": COMMAND_SCHEMA["properties"]["wish"],
                "attempts": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": THRONE_LIMIT,
                    "description": "Maximum sits, default 89.",
                },
            },
            "required": ["reason"],
        },
    ),
    dict(
        type="function",
        name="rewind",
        description="Take the game back to a step played this round: the steps after it are undone. Return the screen at that step.",
        inputSchema={
            "type": "object",
            "properties": {
                "step": {"type": "integer"},
                "reason": {"type": "string"},
            },
            "required": ["step", "reason"],
        },
    ),
]


class Session:
    """Keep one async client on one loop across synchronous TestFlows rounds."""

    def __init__(self, provider, model, effort, turns=None):
        self.background = True
        self.context_turns = 0
        self.remaining = turns
        self.journal = None
        self.turn_number = 0
        self.connect = PROVIDERS[provider]
        self.model = model
        self.effort = effort
        self.runner = asyncio.Runner()
        self.owner = None
        self.player = None
        self.lock = asyncio.Lock()
        self.failed = False
        self.won = False

    @property
    def finished(self):
        return (
            self.won
            or self.failed
            or (self.remaining is not None and self.remaining <= 0)
        )

    async def turn(self, prompt):
        if self.finished:
            raise RuntimeError("Agent session finished")
        if self.remaining is not None:
            self.remaining -= 1
        self.context_turns += 1
        self.turn_number += 1
        started = time.monotonic()
        reply = None
        try:
            reply = await self.client.turn(prompt)
            return reply
        finally:
            if self.journal:
                self.journal.write(
                    "model",
                    number=self.turn_number,
                    seconds=time.monotonic() - started,
                    success=reply is not None,
                    usage=reply.usage if reply else None,
                    session=reply.session if reply else None,
                    message=reply.message if reply else None,
                )

    async def logged_call(self, name, args):
        if self.journal:
            self.journal.write(
                "tool", number=self.turn_number, name=name, arguments=args
            )
        return await self.call(name, args)

    async def call(self, name, args):
        # Claude can deliver multiple calls concurrently from its SDK task.
        # Run them in order in the current TestFlows scenario's context.
        async with self.lock:
            if not self.player or name not in self.validators:
                return text("No such tool on this branch", error=True)
            try:
                self.validators[name].validate(args)
            except jsonschema.ValidationError as error:
                return text(error.message, error=True)
            handler = getattr(self.player, name)
            return await asyncio.create_task(handler(args), context=self.context.copy())

    def instructions(self):
        system = SYSTEM + (EXPLORER + REWIND if self.driven else "")
        system += "\nFor each reason, briefly state the observed problem and intended result in one short sentence."
        tools = [
            t
            for t in TOOLS
            if self.driven or t["name"] in ("act", "strategy", "source")
        ]
        return system, tools

    async def serve(self, ready):
        # The SDK enters and exits its AnyIO task group in the same task.
        system, tools = self.instructions()
        self.validators = {
            t["name"]: jsonschema.Draft202012Validator(t["inputSchema"]) for t in tools
        }
        async with self.connect(
            system, tools, self.logged_call, self.model, self.effort
        ) as client:
            ready.set_result(client)
            await self.stop.wait()

    async def start(self, player):
        if self.owner is None:
            started = time.monotonic()
            self.driven = player.driven
            self.stop = asyncio.Event()
            ready = asyncio.get_running_loop().create_future()
            self.owner = asyncio.create_task(self.serve(ready))
            await asyncio.wait([ready, self.owner], return_when=asyncio.FIRST_COMPLETED)
            if self.owner.done():
                await self.owner
            self.client: providers.Conversation = ready.result()
            player.game.timings["agent start"] += time.monotonic() - started
        if player.driven != self.driven:
            raise RuntimeError("Cannot change the Machine driver within a session")

    async def branch(self, player, total, per_turn):
        await self.start(player)
        await player.audit()
        await player.play_async(self, total, per_turn)
        self.won = player.steps[-1].won

    def play(self, player, total, per_turn):
        self.player = player
        self.context = contextvars.copy_context()
        try:
            self.runner.run(
                self.branch(player, total, per_turn), context=self.context.copy()
            )
        except BaseException:
            self.failed = True
            raise
        finally:
            self.player = None

    async def shutdown(self):
        if self.owner is not None and not self.owner.done():
            self.stop.set()
            await self.owner

    def close(self):
        try:
            self.runner.run(self.shutdown())
        finally:
            self.runner.close()


def recovery_step(steps, first, floor):
    """Keep the best healthy point of a long task, otherwise undo the action."""
    # Avoid replaying the few commands immediately before a forced death.
    candidates = []
    for i in range(max(first, floor), len(steps) - 3):
        step = steps[i]
        s = step.status
        if (
            step.mode == screens.MAP
            and not step.dead
            and s
            and s.hp * 2 >= s.hpmax
            and s.hunger in ("", "Satiated")
            and not s.conditions
        ):
            candidates.append(i)
    previous = next(
        (
            i
            for i in range(first - 1, floor - 1, -1)
            if steps[i].mode == screens.MAP and not steps[i].dead
        ),
        None,
    )
    if previous is not None:
        candidates.append(previous)
    return max(candidates, key=lambda i: (steps[i].score, i), default=None)


class Player:
    """Mutable state of a single branch. Only the conversation survives a switch."""

    def __init__(self, game, steps, knowledge="", share=None, castle_depth=None):
        self.castle_depth = castle_depth
        self.tower = "NW"
        self.castle_layout = None
        self.game = game
        if steps and steps[-1].depth and steps[-1].status:
            game.overview_dlvl = steps[-1].status.dlvl
        self.steps = steps
        self.restore_astral_cursor()
        # What every branch of the game found, for the first prompt, and
        # share(game, steps), which merges what this branch found and gives
        # back what every branch knows now: see actions/knowledge.py.
        self.knowledge = knowledge
        self.share = share
        self.journal = None
        self.publish = None
        self.identify_dirty = False
        self.level_dirty = False
        self.inventory_dirty = True
        self.maps = {}
        self.survey = navigation.Survey()
        self.swamp_routes = {}
        self.plane_clues = {}
        self.fire_role = None
        self.crossing_role = None
        self.wait_probe = False
        self.inspections = 0
        self.recovery_lane = None
        self.recovery_misses = set()
        self.strategies = {}
        self.report_plane = None
        self.report_swamp = None
        self.swamp_role = None
        self.encounter_saved = False
        self.last_stop = ""
        self.budget = 0
        self.session = ""
        self.background_actions = 0
        self.cost = 0.0
        # When the model last got a prompt or a result: its thinking time
        # for the next action counts from here.
        self.ready = time.monotonic()
        self.topics = strategy.load()
        self.driven = game.driven()
        # The levels where the Watch was seen: no dip there, and no glances
        # again each turn.
        self.watched_levels = set()
        # The windows a command opened, by its step's index: an inventory,
        # a menu, a text window. The path keeps only the messages, and the
        # screen after the command shows the map again.
        self.windows = {}
        # The screens of the steps worth seeing again, by the step's index:
        # (why, rows).
        self.keyframes = {}
        # The first step of this round, and of the turn: a rewind goes back
        # no further than the round's, the step the branch was forked at.
        self.checked_sword = False
        self.first = len(steps)
        self.replay_start = len(steps) - 1
        self.turn_first = len(steps)
        self.rewinds = 0
        # Every rewind of the play, for its summary.
        self.rewound = 0
        self.discarded_direction = ""
        self.astral_failures = {}
        self.probes = {}
        self.identified = {}
        self.equipment_recovery = False
        self.retry_name = game.name.rsplit("/", 1)[-1]
        self.throne_progress = (0, 0)
        self.finish_hunt_early = None
        # Deaths the harness undid this play.
        self.undone = 0
        self.altar_rejected = False

    def over(self):
        if self.altar_rejected:
            return True
        return self.game.screen.mode != screens.MAP or (
            self.steps and (self.steps[-1].won or self.steps[-1].dead)
        )

    def at_castle(self):
        return tactics.at_castle(self.game.screen.status, self.castle_depth)

    def describe(self):
        screen = self.game.screen
        plan = ""
        if swamp.eligible(screen.status) and kit.returning(self.steps):
            self.observe_swamp(screen)
            route = self.swamp_routes.get(swamp.key(self.steps, screen.status.dlvl))
            if route:
                plan = swamp.goal(screen.status, route, self.swamp_role)
                if "TermIll" in screen.status.conditions or self.swamp_role in (
                    "combat",
                    "express",
                    "supplies",
                ):
                    plan += " " + swamp.CURES
        if (
            not plan
            and getattr(self, "maps", None)
            and kit.returning(self.steps)
            and not self.steps[-1].asmodeus
        ):
            hint, _ = navigation.plan(screen, self.steps, self.maps)
            if hint:
                plan = tactics.return_goal(screen, self.steps, route=hint)
        description = describe(
            screen,
            self.steps,
            self.castle_depth,
            return_plan=plan,
            identified=self.identified,
        )
        if self.equipment_recovery:
            description += "\nEquipment recovery: climb with the Amulet. Preserve the teleportation wand for Astral. Get healing, conflict and free action on the way."
            items = kit.latest(self.steps)[1]
            if kit.ring_access(items)[0] == "blocked":
                description += " " + kit.ring_plan(items, screen.status)
        if screen.status and screen.status.area == "Astral Plane" and self.probes:
            origin = self.astral_origin(len(self.steps) - 1)
            for (index, direction), evidence in self.probes.items():
                if origin == index:
                    description += f"\nProbe from this restored entry toward {direction}: {evidence}"
        role = getattr(self, "crossing_role", None)
        s = screen.status
        cleared = s and s.area in ("Fire", "Water") and endgame.after_wizard(self.steps)
        intercept = (
            role in ("duel", "detour", "intercept")
            and s
            and s.area in ("Fire", "Water")
            and not cleared
        )
        if cleared:
            description += "\nRecent Wizard kill evidence. Cross now while pursuit is broken. Watch for a return."
        elif intercept:
            description += (
                "\nWizard interception trial. Confirm the Wizard with probing or a current sighting. "
                "With Excalibur wielded fight the confirmed adjacent Wizard, rechecking his position "
                "after each hit. Follow a unique moving warning 5 after a probe. A stale I is unreliable. "
                "If uncertain probe again. Chugging can mean full healing. Continue attacking after healing. "
                "Clear engulfing vortices, then resume the duel. Rewind theft or lethal damage, vary timing. "
                "Pursue until a kill or verified escape. No attack count limit."
            )
        elif role and screen.status and screen.status.area == "Fire":
            description += (
                f"\nWater entry trial via {role}. Target 40+ HP with Orb and Amulet. "
                "Dodge around the caster. Change the line or timing before a costly hit. "
                "Use short move sequences. No repeated inspections. Preserve a healthier crossing."
            )
        elif role in ("east", "scout") and s and s.area == "Water":
            description += (
                "\nPortal scout. Re-detect near the center on a reversible attempt. "
                if role == "scout"
                else "\nEast crossing. Leave risky Orb scans to the scout. "
            )
            description += (
                "Keep eastward gains. Rewind severe losses, theft or drowning."
            )
        elif hint := recovery.hint(screen.status):
            description += "\n" + hint
        s = screen.status
        if s and (s.area in screens.PLANES or (not s.area and s.dlvl == 1)):
            clues = {}
            if s.area:
                layout = navigation.key(self.steps, s)
                clues = dict(self.plane_clues.get(layout, {}))
                for step in reversed(self.steps):
                    if not step.status or step.status.area != s.area:
                        break
                    if clue := endgame.water_sighting(step) or endgame.observation(
                        step
                    ):
                        clues[clue] = "here"
            hint = endgame.guide(
                screen, self.steps, getattr(self, "approach", "center"), clues
            )
            if s.area == "Astral Plane" and self.failed_moves():
                description += (
                    "\nDiscarded moves at this exact entry: "
                    + ", ".join(sorted(self.failed_moves()))
                    + ". Change position, equipment or timing first."
                )
            if hint and not intercept:
                description += "\n" + hint
            if s.area in screens.PLANES:
                description += "\nEnter portals by ordinary movement only. Keep the Orb. Never recoil through a portal."
            if s.area == "Fire":
                description += "\n" + endgame.fire_plan(
                    (
                        "duel"
                        if intercept
                        else (
                            "west"
                            if cleared
                            else getattr(self, "fire_role", None) or "west"
                        )
                    ),
                    clues,
                )
        if getattr(self, "glove_trace", None) and kit.returning(self.steps):
            description += "\nEarlier equipment recovery. " + kit.ring_plan(
                kit.latest(self.steps)[1], screen.status
            )
        test = self.steps[-1].ring_test if self.steps else ""
        if test:
            description += f"\nLevitation ring removal test: {test}."
            if test == "blocked":
                description += " Inspect gloves and welded weapons before blaming the ring. Do not retry until the obstruction changes."
        if swamp.eligible(screen.status) and kit.juiblex_cleared(self.steps):
            description += "\nJuiblex killed here and no current terminal illness. Cross east. Avoid new fights."
        if self.strategies:
            for scope, key in review.strategy_keys(self.steps, screen).items():
                if tactic := self.strategies.get(key):
                    description += f"\nCampaign tactic ({scope} {key}) {tactic}"
        return description

    def observe_swamp(self, screen):
        """Capture map evidence before a subsequent command or rewind hides it."""
        if not swamp.eligible(screen.status) or not kit.returning(self.steps):
            return
        key = swamp.key(self.steps, screen.status.dlvl)
        if not key:
            return
        route = self.swamp_routes.get(key, {})
        found = swamp.sighting(screen, self.steps, route)
        if not found or found[0] in route:
            return
        feature, square = found
        witness = f"{square or ''} ({getattr(self,'worker','local')})"
        self.swamp_routes.setdefault(key, {})[feature] = witness
        if self.report_swamp:
            self.report_swamp(key, feature, witness)

    def save_progress(self, milestone=""):
        """Publish only settled entries, never the temporary tail of a throne hunt."""
        if self.publish and self.steps and not self.steps[-1].dead:
            self.publish(self.game, self.steps, milestone)

    def checkpoint_due(self):
        """Bound long replays. Normal turns remain addressable by their entries."""
        if self.over() or not self.steps:
            return False
        start = self.steps[self.replay_start].status
        now = self.steps[-1].status
        return bool(
            start
            and now
            and (
                now.turn - start.turn >= REPLAY_TURNS
                or (
                    recovery.injured(start)
                    and recovery.stable(now)
                    and now.hpmax == start.hpmax
                    and now.hp - start.hp >= 25
                )
            )
        )

    async def checkpoint(self):
        await asyncio.to_thread(self.game.checkpoint)
        self.replay_start = len(self.steps) - 1

    def probe_ring(self, at, letter):
        """Try removal only on our unpublished fork. Always discard the test."""
        game = self.game
        try:
            played, result = game.task(
                {"task": "act", "commands": [{"command": "remove", "item": letter}]},
                read_depth=False,
            )
            if result["error"] or not played:
                return "unknown"
            messages = " ".join(played[-1].messages).lower()
            if (
                "it is cursed" in messages
                or "they are cursed" in messages
                or ("cannot" in messages and "to remove the ring" in messages)
            ):
                # A welded weapon or gloves can obstruct an uncursed ring.
                return "blocked"
            if "you were wearing" in messages and "ring of levitation" in messages:
                return "removable"
            return "unknown"
        finally:
            game.rewind_attempt(at.point)
            game.code = at.code
            restored = game.read()
            if restored.mode != screens.MAP or restored.status != at.status:
                raise RuntimeError("Ring check did not restore the original position")

    async def try_altar(self):
        """Test an Astral altar only on a private, rewindable trial."""
        if (
            getattr(self.game, "unpublished", False) is not True
            or not self.steps
            or self.over()
        ):
            return
        at = self.steps[-1]
        status = at.status
        if (
            not status
            or status.area != "Astral Plane"
            or not any(
                at.plane_square == route[-1] for route in endgame.TEMPLES.values()
            )
        ):
            return
        x, y = at.plane_square
        layout = navigation.key(self.steps, status)
        clues = self.plane_clues.get(layout, {})
        alignment = status.alignment.lower()
        if endgame.rejected(clues, alignment, x, y):
            self.altar_rejected = True
            return "Known wrong altar. Try another temple."
        if self.inventory_dirty and at.inventory is None:
            played = await asyncio.to_thread(self.game.inventory)
            self.record(played, "Check Amulet before reversible offer.")
            if self.over() or self.steps[-1].plane_square != at.plane_square:
                return
        letter = endgame.genuine(kit.latest(self.steps)[1])
        if not letter:
            return
        landing = len(self.steps) - 1
        await self.play_commands(
            [dict(command="offer", item=letter)], "Test Astral high altar."
        )
        last = self.steps[-1]
        if last.won:
            return "Ascended!"
        if len(self.steps) == landing + 1:
            return
        wrong = "accepts your gift, and gains dominion over" in " ".join(last.messages)
        if not wrong and not last.dead:
            return
        self.rewinds += 1
        await self.go_back(landing, "Restore the Amulet after unsuccessful offer")
        self.altar_rejected = True
        if wrong and layout and alignment:
            feature = f"not-{alignment} {x} {y}"
            witness = f"{self.game.name} T{status.turn}"
            self.plane_clues.setdefault(layout, {})[feature] = witness
            if self.report_plane:
                self.report_plane(layout, feature, witness)
        return "Offer undone. Try another temple."

    async def audit(self):
        """Verify equipment on the current branch, including after rewinds."""
        if self.over() or await self.try_altar():
            return
        latest = self.steps[-1]
        items = kit.latest(self.steps)[1]
        probe = (
            self.publish
            and getattr(self.game, "unpublished", False) is True
            and latest.status
            and latest.status.area not in screens.PLANES
            and not latest.ring_test
            and kit.ring_access(items)[0] == "worn"
            and kit.returning(self.steps)
        )
        if not probe and (
            latest.inventory is not None
            or (self.publish and not self.inventory_dirty and items)
        ):
            return
        options = {}
        if self.share and self.publish and (self.identify_dirty or self.level_dirty):
            options = dict(discoveries=self.identify_dirty, overview=self.level_dirty)
        played = await asyncio.to_thread(self.game.inventory, **options)
        self.record(played, "Verify current ascension kit.")
        at = self.steps[-1]
        access, letter = kit.ring_access(at.inventory)
        if (
            self.publish
            and getattr(self.game, "unpublished", False) is True
            and at is not latest
            and at.status
            and at.mode == screens.MAP
            and not at.dead
            and at.status.area not in screens.PLANES
            and not at.ring_test
            and at.source_run == self.game.name
            and at.entry
            and access == "worn"
            and "Lev" in at.status.conditions
            and kit.returning(self.steps)
        ):
            at.ring_test = await asyncio.to_thread(self.probe_ring, at, letter)
            note(f"{self.game.name} levitation ring test: {at.ring_test}")
            if self.journal:
                self.journal.write(
                    "ring_test",
                    branch=self.worker,
                    entry=at.entry,
                    result=at.ring_test,
                    item=letter,
                )
            if at.ring_test == "blocked":
                self.blocked_ring = True
            if at.ring_test == "removable":
                self.save_progress("Levitation ring removable")
        note(f"{self.game.name} {kit.report(self.steps, self.identified)}")
        # A copied position can have unspent skill slots even if the
        # confidence message occurred thousands of steps before the fork.
        if (
            self.publish
            and self.driven
            and not self.checked_sword
            and at.status
            and at.status.dlvl > 1
            and not at.status.area
            and getattr(self.game, "code", None) == games.CODE_HASH
            and at.mode == screens.MAP
            and not at.dead
            and not at.won
            and kit.returning(self.steps)
            and "Excalibur" in kit.evidence(at.inventory)[0]
        ):
            self.checked_sword = True
            if not any(
                "most skilled in long sword" in m
                for step in reversed(self.steps)
                if step.command == "enhance"
                for m in step.messages
            ):
                await self.play_commands(
                    [dict(command="enhance", menu="long sword")],
                    "Advance long sword if offered for equipped Excalibur.",
                )

    async def source(self, args):
        """Look up a game rule without touching any active branch."""
        return text(await asyncio.to_thread(source.lookup, **args))

    async def strategy(self, args):
        topic = args["topic"]
        note(f"strategy: {topic}")
        return text(
            strategy.lookup(self.topics, topic)
            or f"No topic {topic}. Topics: {' '.join(self.topics)}"
        )

    async def throne(self, args):
        """Spend one action on a bounded wish hunt. Each miss is discarded.

        Reuse one checkpoint. Increase the search count from that fixed
        state so each retry reaches a later turn before the sit.
        """
        if self.over() or self.budget <= 0:
            return text("No action available.", error=True)
        first = len(self.steps)
        think = time.monotonic() - self.ready
        limit = min(args.get("attempts", THRONE_ATTEMPTS), THRONE_LIMIT)
        age, held = kit.latest(self.steps)
        sit = {"command": "sit"}
        if args.get("wish"):
            sit["wish"] = args["wish"]
        elif held and age == 0:
            sit["wish"] = kit.wish(
                held,
                self.game.wished,
                self.steps[-1].status,
                identified=self.identified,
            )
        self.throne_progress = (0, limit)
        count = 0
        checkpoint = None
        outcome = "Attempt limit reached. Throne restored."
        delay = 0
        last_turn = None
        duplicates = 0

        def safe_search(played, stopped, now):
            return bool(
                played
                and not stopped
                and not self.over()
                and now
                and now.turn > self.steps[before].status.turn
                and now.hp >= self.steps[before].status.hp
                and now.hp * 2 >= now.hpmax
                and not now.conditions
                and now.hunger in ("", "Satiated")
                and not any(ATTACKED.search(m) for d in played for m in d.messages)
            )

        while count < limit:
            if last_turn is not None:
                # This is the restored checkpoint, never a partially played attempt.
                if self.finish_hunt_early and self.finish_hunt_early():
                    outcome = "Batch finishing. Throne restored."
                    break
                # A longer search can land on the same turn. Only count sits.
                delay += 1
                played, stopped = await self.play_commands(
                    [{"command": "search", "count": delay}],
                    "Vary the delay before sitting",
                )
                now = self.game.screen.status
                # Counted searches can stop early on healing. Complete a
                # missing turn from here, still using the fixed checkpoint.
                if (
                    duplicates
                    and safe_search(played, stopped, now)
                    and now.turn <= last_turn
                ):
                    more, stopped = await self.play_commands(
                        [{"command": "search", "count": last_turn + 1 - now.turn}],
                        "Finish an interrupted search before the next sit",
                    )
                    played = [*played, *more]
                    now = self.game.screen.status
                if not safe_search(played, stopped, now):
                    if len(self.steps) > before + 1 and not self.steps[-1].won:
                        await self.rewind_throne(before, checkpoint)
                    outcome = "Search unsafe or no time passed. Reassess the square."
                    break
                if now.turn <= last_turn:
                    if not await self.rewind_throne(before, checkpoint):
                        outcome = (
                            "Switched to preserve a later branch. Throne restored."
                        )
                        break
                    duplicates += 1
                    if duplicates >= 3:
                        outcome = "Three searches reached no new turn. Throne restored."
                        break
                    continue
                duplicates = 0
            status = self.game.screen.status
            if (
                not status
                or status.hp * 2 < status.hpmax
                or status.hunger not in ("", "Satiated")
                or status.conditions
            ):
                outcome = "Resolve health, hunger or status before sitting."
                break
            played, stopped = await self.play_commands(
                [{"command": "look"}], "Verify throne underfoot"
            )
            observations = " ".join(m for done in played for m in done.messages)
            if stopped or self.over() or not THRONE_HERE.search(observations):
                if checkpoint is not None:
                    await self.rewind_throne(before, checkpoint)
                outcome = "Throne not confirmed. Check the square."
                break
            if checkpoint is None:
                before = len(self.steps) - 1
                checkpoint = await asyncio.to_thread(self.game.checkpoint)
                self.replay_start = before
            played, stopped = await self.play_commands([sit.copy()], args["reason"])
            if not played:
                if len(self.steps) > before + 1:
                    await self.rewind_throne(before, checkpoint)
                outcome = stopped or "Sit did not execute."
                break
            # A look reports the terrain even when sitting lands on loot.
            success = self.steps[-1].won or any(done.wished for done in played)
            messages = " ".join(m for done in played for m in done.messages)
            if not success and not re.search(
                r"you sit on the (?:opulent )?throne\b", messages, re.I
            ):
                await self.rewind_throne(before, checkpoint)
                outcome = (
                    "Sit missed the throne. Check for objects and clear the square."
                )
                break
            count += 1
            self.throne_progress = (count, limit)
            if success:
                outcome = "Wish attempted. Verify the item in inventory."
                break
            if not await self.rewind_throne(before, checkpoint):
                outcome = "Switched to preserve a later branch. Throne restored."
                break
            last_turn = status.turn
        self.last_stop = f"Throne: {count} sits. {outcome}"
        return self.result(first, think, self.last_stop)

    async def rewind_throne(self, step, checkpoint):
        """Only the current attempt may follow the verified look."""
        game = self.game
        at = self.steps[step]
        tail = self.steps[step + 1 :]
        if (
            step < self.first
            or at.command != "look"
            or at.source_run != game.name
            or tuple(s.command for s in tail)
            not in {
                ("sit",),
                ("search",),
                ("search", "look"),
                ("search", "look", "sit"),
                ("search", "search"),
                ("search", "search", "look"),
                ("search", "search", "look", "sit"),
            }
            or any(s.source_run != game.name or s.won or s.wished for s in tail)
        ):
            raise RuntimeError("Cannot discard an unverified throne attempt")
        try:
            await asyncio.to_thread(game.rewind_attempt, checkpoint)
        except (
            games.machine.errors.Conflict,
            games.machine.errors.InvalidArgument,
        ) as error:
            # Only a confirmed descendant conflict is safe to retry as a
            # switch. Never replay an operation with an ambiguous outcome.
            if "forked past" not in str(error).lower():
                raise
            await self.go_back(step, "Protect a later branch", checkpoint=checkpoint)
            return False
        self.rewound += 1
        self.trim_steps(step, "throne")
        game.code = at.code
        game.wished = paths.wished(self.steps)
        game.overview_dlvl = at.status.dlvl if at.depth and at.status else None
        await asyncio.to_thread(game.read)
        return True

    async def rewind(self, args):
        """Fork the game at a step of this round and play on from there.
        The previous branch keeps its history; the path's run becomes the new branch,
        whose lineage holds every step kept."""
        if self.steps[-1].won:
            return text("Already ascended. Preserve this branch.", error=True)
        step, reason = args["step"], args["reason"]
        if self.rewinds >= REWINDS:
            return text(f"No rewinds left this turn: {REWINDS} a turn.", error=True)
        if not self.first - 1 <= step < len(self.steps) - 1:
            return text(
                f"Rewind to a step from {self.first - 1} to {len(self.steps) - 2}.",
                error=True,
            )
        at = self.steps[step]
        if at.mode != screens.MAP:
            return text(f"Step {step} ended at a prompt; pick another.", error=True)
        self.rewinds += 1
        await self.go_back(step, reason)
        self.ready = time.monotonic()
        return text(
            f"Back at step {step}, turn {at.status.turn if at.status else '?'}."
            f" Rewinds left this turn: {REWINDS - self.rewinds}.\n\n" + self.describe()
        )

    async def go_back(self, step, reason, *, checkpoint=None):
        """Move this machine to a new history branch at the selected entry."""
        self.rewound += 1
        at = self.steps[step]
        async with When(f"rewind to step {step}: {reason}"):
            left = self.game
            name = f"{self.retry_name}r{self.rewound}"
            started = time.monotonic()
            target = checkpoint if checkpoint is not None else at.point
            if getattr(left, "unpublished", False) is True:
                # No other worker can reference a trial before publication.
                await asyncio.to_thread(left.rewind_attempt, target)
                self.trim_steps(step, reason)
                left.code = at.code
                left.wished = paths.wished(self.steps)
                left.overview_dlvl = at.status.dlvl if at.depth and at.status else None
                await asyncio.to_thread(left.read)
                self.restore_astral_cursor()
                return
            branch = await asyncio.to_thread(games.go_named, left.run, target, name)
            # go transfers the machine. Keep cleanup pointed at the new run
            # even if reading its screen subsequently fails.
            left.stopped = True
            game = self.game = games.Game(
                left.client,
                branch,
                wished=paths.wished(self.steps[: step + 1]),
                code=at.code,
            )
            game.timings = left.timings
            game.timings["rewind"] += time.monotonic() - started
            if at.depth and at.status:
                game.overview_dlvl = at.status.dlvl
        self.trim_steps(step, reason)
        await asyncio.to_thread(game.read)
        self.restore_astral_cursor()
        note(f"rewound {left.name} to step {step}: {game.name}")

    def restore_astral_cursor(self):
        """Recover the guest cursor only at a verified fork or rewind landing."""
        if not self.steps:
            return
        saved = self.steps[-1]
        if (
            not saved.status
            or saved.status.area != "Astral Plane"
            or not saved.plane_square
        ):
            return
        board = self.game.screen
        if (
            board.mode == screens.MAP
            and board.status == saved.status
            and board.hero_cursor is None
            and tasks.at(board, saved.plane_square) == "@"
        ):
            board.hero_cursor = saved.plane_square

    @staticmethod
    def astral_observation(here, prior):
        """A failed door probe can precede the first move of a guest advance."""
        return (
            (
                here.command in recovery.INSPECTIONS
                or (
                    here.command == "open"
                    and "This doorway has no door." in " ".join(here.messages)
                )
            )
            and here.status
            and prior.status
            and here.plane_square == prior.plane_square
            and here.status.turn == prior.status.turn
        )

    def astral_origin(self, index):
        """Inventory and other free observations leave the encounter unchanged."""
        while index > 0:
            here, prior = self.steps[index], self.steps[index - 1]
            if not self.astral_observation(here, prior):
                break
            index -= 1
        return index

    def failed_moves(self):
        """Return discarded directions only at the exact restored Astral position."""
        if not self.astral_failures or not self.steps:
            return set()
        return self.astral_failures.get(self.astral_origin(len(self.steps) - 1), set())

    def astral_warning(self, direction):
        if direction and direction in self.failed_moves():
            return (
                f"Already failed from this restored state: {sorted(self.failed_moves())}. "
                "Sidestep, use an available item, or rewind farther before retrying."
            )

    def trim_steps(self, step, reason="rewind"):
        """Forget observations made after the restored entry."""
        if self.journal:
            self.journal.write(
                "rewind",
                branch=self.worker,
                run=self.game.name,
                entry=self.steps[step].entry,
                reason=reason,
                discarded=len(self.steps) - step - 1,
                recovery=(
                    "death"
                    if self.steps[-1].mode == screens.DEAD
                    else "doom" if self.steps[-1].doom else None
                ),
            )
        # The landing may be partway along a route, after a turn or a fight.
        self.discarded_direction = (
            self.steps[step + 1].args.get("direction", "")
            if step + 1 < len(self.steps)
            else ""
        )
        at = self.steps[step]
        self.probes = {
            key: value for key, value in self.probes.items() if key[0] <= step
        }
        if at.status and at.status.area == "Astral Plane" and at.plane_square:
            self.astral_failures = {
                i: moves for i, moves in self.astral_failures.items() if i <= step
            }
            first = step + 1
            while first < len(self.steps) and self.astral_observation(
                self.steps[first], self.steps[first - 1]
            ):
                first += 1
            if first < len(self.steps) and self.steps[first].command == "zap":
                zap = self.steps[first]
                evidence = " ".join(m for m in zap.messages if "Status of " in m)
                if evidence and zap.args.get("direction"):
                    self.probes[self.astral_origin(step), zap.args["direction"]] = (
                        evidence[:450]
                    )
            if first < len(self.steps) and self.steps[first].command == "move":
                self.discarded_direction = self.steps[first].args.get("direction", "")
            else:
                self.discarded_direction = ""
            if self.discarded_direction in tasks.STEPS:
                self.astral_failures.setdefault(self.astral_origin(step), set()).add(
                    self.discarded_direction
                )
        else:
            self.astral_failures.clear()
        del self.steps[step + 1 :]
        if self.replay_start > step:
            self.replay_start = self.first - 1
        # A rewind restores the inventory at the retained step too. Reuse
        # only an exact inventory snapshot, never one from the discarded tail.
        exact = self.steps[-1].inventory is not None
        self.inventory_dirty = not exact
        self.level_dirty = True
        self.identify_dirty = True
        self.turn_first = min(self.turn_first, step + 1)
        for kept in (self.windows, self.keyframes):
            for index in [i for i in kept if i > step]:
                del kept[index]

    async def undo_death(self, first):
        """When the action that started at step `first` killed or doomed
        the hero, return to a promising earlier step and report the cause."""
        if not self.steps or not self.steps[-1].dead or self.undone >= DEATHS_UNDONE:
            return ""
        temple = getattr(self, "astral_temple", None)
        before = (
            endgame.astral_landing(self.steps, first - 1, temple) if temple else None
        )
        if before is None:
            before = recovery_step(self.steps, first, self.first - 1)
        if before is None:
            return ""
        # The cause is often at the action's start, as a floating eye's
        # gaze; the death at its end.
        told = " | ".join(m for s in self.steps[first:] for m in s.messages)
        if len(told) > DEATH_TEXT:
            half = DEATH_TEXT // 2
            told = f"{told[:half]} ... {told[-half:]}"
        cause = self.steps[-1].doom or told or "No death message recorded"
        self.undone += 1
        await self.go_back(before, "the action killed the hero")
        return cause

    async def act(self, args):
        """Play the action the model asked for: its commands in order, each
        a step of the path with the action's reason, stopping early where
        the model should decide again.

        The tool runs in the SDK's event loop, where TestFlows takes its
        steps as `async with`, and runs a step called there on a worker
        thread, returning an awaitable."""
        if self.budget <= 0:
            return text("This turn's actions are played. End the turn.", error=True)
        if self.over():
            return text("The game is over or doomed. End the turn.", error=True)
        # Never trust an internal permission supplied by a tool caller.
        orders = [dict(order) for order in args["commands"]]
        for order in orders:
            if order["command"] == "move":
                if warning := self.astral_warning(order.get("direction")):
                    return text(warning, error=True)
            if order["command"] not in recovery.INSPECTIONS:
                break
        if orders and orders[0]["command"] == "zap" and getattr(self, "probes", None):
            zap = orders[0]
            probe = self.probes.get(
                (self.astral_origin(len(self.steps) - 1), zap.get("direction"))
            )
            if probe and any(
                row.startswith(f"{zap.get('item')} - ") and "wand of probing" in row
                for row in kit.latest(self.steps)[1] or ()
            ):
                return text(
                    f"Already probed at this restored entry. {probe} Change tactic."
                )
        if (
            orders == [{"command": "inventory"}]
            and self.steps[-1].status
            and self.steps[-1].status.area in ("Fire", "Water", "Astral Plane")
            and not (
                self.steps[-1].status.area == "Astral Plane"
                and self.steps[-1].plane_square
                in {route[-1] for route in endgame.TEMPLES.values()}
            )
            and not self.inventory_dirty
            and (items := kit.latest(self.steps)[1])
        ):
            return text("Unchanged inventory. Continue the route.\n" + "\n".join(items))
        if any(o["command"] == "offer" for o in orders) and (
            error := endgame.offer_error(self.steps, orders)
        ):
            return text(error, error=True)
        if any(o["command"] == "teleport" for o in orders) and self.steps[-1].asmodeus:
            return text(
                "Asmodeus's lair blocks self-teleport. Move blockers with a teleportation wand or follow the maze.",
                error=True,
            )
        if any(o["command"] == "zap" for o in orders) and kit.returning(self.steps):
            spent = kit.spent_wands(self.steps)
            for order in orders:
                if order["command"] != "zap":
                    continue
                letter = order.get("item")
                wrest = (
                    getattr(self, "fire_role", None) == "intercept"
                    and self.steps[-1].status.area == "Fire"
                    and "death" in spent.get(letter, "")
                )
                if letter in spent and "wishing" not in spent[letter] and not wrest:
                    return text(
                        f"{letter} {spent[letter]} is spent. Use a different item, recharge or find supplies.",
                        error=True,
                    )
        for order in orders:
            order.pop("enter_planes", None)
        if (
            any(o["command"] == "up" and o.get("yes") is True for o in orders)
            and self.game.screen.status
            and self.game.screen.status.dlvl == 1
        ):
            if (
                len(orders) != 1
                or not self.steps[-1].inventory
                or not kit.returning(self.steps)
            ):
                return text(
                    "Check inventory for the genuine Amulet immediately before a single up with yes=true.",
                    error=True,
                )
            if not endgame.genuine(self.steps[-1].inventory):
                return text("Verify the genuine Amulet first.", error=True)
            if self.publish:
                await self.checkpoint()
                self.save_progress("Before entering the Planes")
            orders[0]["enter_planes"] = True
        args = dict(args, commands=orders)
        if any("target" in order for order in args["commands"]):
            try:
                args = dict(
                    args, commands=tactics.targeted(self.game.screen, args["commands"])
                )
            except ValueError as error:
                return text(str(error), error=True)
        if sum(order["command"] == "sit" for order in args["commands"]) > 1:
            return text(
                "Use the throne tool for repeated attempts with rewind. "
                "A single sit may make the throne disappear.",
                error=True,
            )
        if self.at_castle() and tactics.digs_down(orders, kit.latest(self.steps)[1]):
            return text(
                "Castle floor resists digging. Dig east through the west maze or seek the eastern trap doors.",
                error=True,
            )
        for index, order in enumerate(args["commands"]):
            if order["command"] == "puton" or (
                getattr(self, "glove_trace", None) and order["command"] == "takeoff"
            ):
                # A failed ring change can make the very next step fatal.
                args = dict(args, commands=args["commands"][: index + 1])
                break
        if any(o["command"] in ("throw", "fire") for o in args["commands"]):
            view = self.game.screen
            layout = navigation.key(self.steps, view.status)
            if endgame.recoil_risk(
                view, args["commands"], self.plane_clues.get(layout, {})
            ):
                return text(
                    "Unsafe recoil. Walk onto the portal. Only throw first from a known square away from the exit.",
                    error=True,
                )
        if self.steps[-1].status and self.steps[-1].status.area in ("Fire", "Water"):
            used = self.inspections
            for index, order in enumerate(args["commands"]):
                if order["command"] not in recovery.INSPECTIONS:
                    continue
                if used >= 2:
                    if not index:
                        return text(
                            "Inspection limit reached. Move, wait, use an item or rewind.",
                            error=True,
                        )
                    args = dict(args, commands=args["commands"][:index])
                    break
                used += 1
        reason = args["reason"]
        think = time.monotonic() - self.ready
        first = len(self.steps)
        async with When(f"action: {reason}"):

            # Older guest drivers cannot recognize the trap browser. Read
            # temporary detection maps through the host terminal before redraw.
            detect = (
                self.game.screen.status
                and self.game.screen.status.area in screens.PLANES
                and any(
                    o["command"] == "read"
                    or (o["command"] == "apply" and o.get("text") == "^")
                    for o in args["commands"]
                )
            )
            if detect and self.game.screen.status.area == "Fire":
                layout = navigation.key(self.steps, self.game.screen.status)
                clues = self.plane_clues.get(layout, {})
                role = getattr(self, "fire_role", None)
                self.game.fire_scan = lambda traps: endgame.scan_order(
                    traps, clues, role
                )
            if self.driven and not detect:
                orders = args["commands"]
                age, held = kit.latest(self.steps)
                if len(orders) == 1 and "wish" not in orders[0] and held and age == 0:
                    orders = [
                        dict(
                            orders[0],
                            wish=kit.wish(
                                held,
                                self.game.wished,
                                self.steps[-1].status,
                                identified=self.identified,
                            ),
                        )
                    ]
                request = {"task": "act", "commands": orders, "resupply": True}
                played, stopped = await asyncio.to_thread(
                    commands.play_task,
                    game=self.game,
                    request=request,
                    allow_refusal=True,
                )
                self.record(played, reason)
            else:
                stopped = await self.act_by_keys(args["commands"], reason)
        if stopped == ACTED:
            stopped = ""
        return await self.result_or_undo(first, think, stopped)

    async def result_or_undo(self, first, think, stopped):
        """The result of an action, or, when it killed the hero, what
        killed it and the game taken back to before it."""
        if outcome := await self.try_altar():
            self.last_stop = outcome
            return self.result(first, think, outcome)
        self.last_stop = stopped
        summon = recovery.summon(self.steps, first)
        theft = endgame.orb_theft(self.steps, first)
        if (
            summon is not None
            and (theft is None or summon < theft)
            and summon >= self.first
            and self.steps[summon - 1].mode == screens.MAP
            and self.rewinds < REWINDS
        ):
            self.rewinds += 1
            await self.go_back(summon - 1, "Avoid the Wizard's summoned crowd on Water")
            self.last_stop = (
                "Water summon undone. Change the preceding move or timing. "
                "Do not repeat the same route."
            )
            return self.result(first, think, self.last_stop)
        if (
            theft is not None
            and theft >= self.first
            and self.steps[theft - 1].mode == screens.MAP
            and self.rewinds < REWINDS
        ):
            self.rewinds += 1
            await self.go_back(theft - 1, "Protect the Orb of Fate from theft")
            self.last_stop = (
                "Orb theft undone. Change route or attack the confirmed thief."
            )
            return self.result(first, think, self.last_stop)
        died = await self.undo_death(first)
        if not died:
            warning = next(
                (
                    i
                    for i in range(first, len(self.steps))
                    if any(
                        library.EQUIPMENT_WARNING.search(m)
                        for m in self.steps[i].messages
                    )
                ),
                None,
            )
            if warning is not None and self.publish:
                prior = self.steps[warning - 1]
                self.inventory_dirty = True
                await self.audit()
                latest = self.steps[-1]
                new_curses = kit.worn_curses(latest.inventory) - kit.worn_curses(
                    kit.latest(self.steps[:warning])[1]
                )
                stuck = latest.ring_test == "blocked" or kit.stuck_levitation(
                    latest.inventory
                )
                if (
                    prior.ring_test == "removable"
                    and stuck
                    and self.rewinds < REWINDS
                    and prior.mode == screens.MAP
                    and warning >= self.first
                    and getattr(self.game, "unpublished", False) is True
                ):
                    self.rewinds += 1
                    await self.go_back(
                        warning - 1, "Undo newly blocked levitation ring"
                    )
                    stopped = "New ring blockage undone. Change timing or route before retrying"
                else:
                    stopped = f"Equipment warning at step {warning}. Inspect changes before continuing. Rewind to {warning-1} if compromised."
                    if new_curses:
                        stopped += " Newly identified worn curses: " + ", ".join(
                            sorted(new_curses)
                        )
            elif self.publish and any(
                s.command in ("pickup", "puton", "takeoff", "wield", "wear", "remove")
                or s.wished
                for s in self.steps[first:]
            ):
                await self.audit()
            return self.result(first, think, stopped)
        self.last_stop = "death undone"
        self.budget -= 1
        self.ready = time.monotonic()
        return text(
            f"That action killed you: {died}. The game is back at step"
            f" {len(self.steps) - 1}, before it, and the death never happened."
            f" Deaths undone this play: {self.undone} of {DEATHS_UNDONE}. Play"
            f" differently: the same commands die the same way.\n"
            f"actions left this turn: {self.budget}\n\n" + self.describe()
        )

    async def task(self, args):
        """Hand a stretch of play to the explorer in the machine: a task, a
        style and when to stop. Every command it plays is a step of the
        path with the task's reason."""
        if self.budget <= 0:
            return text("This turn's actions are played. End the turn.", error=True)
        if self.over():
            return text("The game is over or doomed. End the turn.", error=True)
        reason = args.pop("reason")
        think = time.monotonic() - self.ready
        first = len(self.steps)
        if args["task"] in ("advance", "route"):
            if warning := self.astral_warning(args.get("path", "")[:1]):
                return text(warning, error=True)
        # Change the explorer's choices on siblings without modifying game RNG.
        salt = f"{self.game.name}:{len(self.steps)}:{self.rewound}"
        seed = int.from_bytes(hashlib.sha256(salt.encode()).digest()[:4], "big")
        request = args | {"seed": seed}
        if request["task"] in ("advance", "explore", "descend"):
            request["resupply"] = True
        if kit.returning(self.steps):
            if (
                request["task"] == "advance"
                and self.steps[-1].status
                and self.steps[-1].status.area == "Astral Plane"
                and getattr(self.game, "unpublished", False) is True
            ):
                request["astral"] = True
            else:
                request["stop_on_damage"] = True
        if request["task"] == "sanctum":
            stage = tactics.sanctum_stage(self.steps)
            if (
                not 1 <= stage < 8
                or kit.returning(self.steps)
                or self.game.code == games.BUILT_IN
            ):
                return text(
                    "Need the confirmed Sanctum approach before retrieving the Amulet. Inspect this position.",
                    error=True,
                )
            request["sanctum_depth"] = self.steps[-1].status.dlvl
            request.setdefault("approach", getattr(self, "approach", "center"))
            reason = f"Sanctum {request['approach']}. {reason}"
        if request["task"] == "castle":
            if (
                not self.at_castle()
                or kit.returning(self.steps)
                or self.game.code == games.BUILT_IN
            ):
                return text(
                    "Castle task requires a confirmed Castle and a current driver before the ascent.",
                    error=True,
                )
            if "wand of wishing" in kit.evidence(kit.latest(self.steps)[1])[1]:
                return text(
                    "Wand already carried. Check charges and plan the next objective.",
                    error=True,
                )
            request["castle_depth"] = self.castle_depth
            request.setdefault("tower", self.tower)
            reason = f'{request["tower"]} tower. {reason}'
        if request["task"] in ("route", "advance"):
            if not re.fullmatch("[hjklyubn]{1,32}", request.get("path", "")):
                return text("Supply path as 1-32 hjklyubn keys.", error=True)
            if self.game.code == games.BUILT_IN:
                return text(
                    "Legacy driver. Use short move actions instead.", error=True
                )
        if request["task"] in ("explore", "descend", "advance"):
            request.setdefault("message", OPPORTUNITY)
        current = self.steps[-1].status
        if request["task"] == "explore":
            # An adventurous style must not bypass the descent checks.
            request["descend"] = False
        if request["task"] == "descend" and current:
            if kit.returning(self.steps):
                return text(
                    "Return with the Amulet. Use act for a deliberate detour.",
                    error=True,
                )
            if self.at_castle():
                return text(
                    "Castle has no downstairs. Use act to cross the moat, loot the corner tower and exit via a verified trap door.",
                    error=True,
                )
            if current.area.startswith("Home ") and (
                current.area == "Home 6"
                or tactics.RELICS & kit.milestones(kit.latest(self.steps)[1])
            ):
                return text(
                    "Recover both Quest items and take the stairs up. Use act for deliberate moves.",
                    error=True,
                )
        if request["task"] == "descend" and current and current.dlvl:
            if tactics.quest_lead(self.steps):
                return text(
                    "The Quest portal is on this level. Use explore, glance or a targeted act.",
                    error=True,
                )
            if kit.prepare(self.steps):
                return text(
                    "Depth gate: use explore, improve armor and XL, or backtrack. Use act for a deliberate exception.",
                    error=True,
                )
            if current.dlvl >= 20:
                request["style"] = "cautious"
                request["hp_below"] = max(0.75, request.get("hp_below", 0))
            request["until"] = sorted(set(request.get("until", [])) | {"level"})
        async with When(f"task {args['task']}: {reason}"):
            played, stopped = await asyncio.to_thread(
                commands.play_task, game=self.game, request=request, allow_refusal=True
            )
            self.record(played, reason)
        return await self.result_or_undo(first, think, stopped)

    async def act_by_keys(self, requests, reason):
        """An action on a disk without the driver: each command played
        through the Python SDK. Why it stopped early, or ACTED."""
        for request in requests:
            before = self.steps[-1].status
            done = await self.play_command(request, reason)
            stopped = self.stop_reason(
                done, before.hp if before else None
            ) or library.hazard(
                before, done.screen.status, done.messages, request["command"]
            )
            if stopped:
                return stopped
        return ACTED

    async def play_commands(self, requests, reason):
        """Play commands as one action of the player's own, not the model's:
        the steps of the path, and why it stopped early or ""."""
        async with When(f"action: {reason}"):
            if self.driven:
                request = {"task": "act", "commands": requests}
                played, stopped = await asyncio.to_thread(
                    commands.play_task,
                    game=self.game,
                    request=request,
                    allow_refusal=True,
                )
                self.record(played, reason)
            else:
                first = len(self.steps)
                stopped = await self.act_by_keys(requests, reason)
                played = self.steps[first:]
        return played, "" if stopped == ACTED else stopped

    async def dip_for_excalibur(self):
        """Dip the long sword into a fountain in sight, as excalibur.ready
        allows. What happened, for the model's next prompt, or ""."""
        if not excalibur.ready(self.game.screen, self.steps):
            return ""
        level = self.game.screen.status.dlvl
        if level in self.watched_levels:
            return ""
        played, stopped = await self.play_commands(
            [{"command": "seeweapon"}], "Check the wielded weapon before a dip."
        )
        letter = excalibur.sword([m for step in played for m in step.messages])
        if letter is None:
            return ""
        if await self.watch_in_sight():
            self.watched_levels.add(level)
            return f"A fountain is in sight on Dlvl {level}, but the Watch is here: no dip for Excalibur."
        for tried in range(excalibur.TRAVELS):
            before = self.game.screen.rows
            played, stopped = await self.play_commands(
                [excalibur.travel(), excalibur.look()],
                "Travel to the fountain to dip for Excalibur.",
            )
            if excalibur.on_fountain(m for step in played for m in step.messages):
                break
            if stopped or self.over():
                return f"The travel to the fountain stopped: {stopped}"
            if self.driven and self.game.screen.rows == before:
                await self.explore_for_fountain(tried)
                if self.over():
                    return "The game ended while exploring toward the fountain."
        else:
            return "The fountain in sight was out of reach."
        for dips in range(1, excalibur.DIPS + 1):
            played, stopped = await self.play_commands(
                [excalibur.dip(letter)], "Dip the long sword for Excalibur."
            )
            messages = " | ".join(m for step in played for m in step.messages)
            if excalibur.GOT.search(messages):
                return f"Excalibur after {dips} dips: {messages}"
            if excalibur.watched([messages]):
                self.watched_levels.add(level)
                return f"The Watch saw the dip; no more dips here: {messages}"
            if excalibur.DRIED.search(messages) or stopped or self.over():
                return f"The dips for Excalibur stopped after {dips}: {stopped or messages}"
        return (
            f"{excalibur.DIPS} dips gave no Excalibur yet; the fountain is still there."
        )

    async def watch_in_sight(self):
        """Whether a monster in sight is of the Watch: the glances go from
        the nearest monster out, and end where they come round again."""
        seen = []
        for nth in range(1, excalibur.GLANCES + 1):
            played, _ = await self.play_commands(
                [excalibur.glance(nth)], "Glance for the Watch before a dip."
            )
            described = " | ".join(m for step in played for m in step.messages)
            if excalibur.watched([described]):
                note(f"excalibur: the Watch is in sight, no dip: {described}")
                return True
            if described in seen:
                return False
            seen.append(described)
        return False

    async def explore_for_fountain(self, seed):
        """A short explore, so the next travel to the fountain finds more of
        the way."""
        reason = "Explore toward the fountain: travel found no way yet."
        async with When(f"task explore: {reason}"):
            played, _ = await asyncio.to_thread(
                commands.play_task,
                game=self.game,
                request=excalibur.explore(len(self.steps) + seed),
            )
            self.record(played, reason)

    def record(self, played, reason):
        start = len(self.steps)
        attacked = False
        for done in played:
            before = self.steps[-1].status if self.steps else None
            self.steps = paths.extend(self.steps, done, self.castle_depth)
            self.steps[-1].reason = reason
            self.steps[-1].source_run = self.game.name
            current = self.steps[-1]
            if current.status and before and current.status.turn > before.turn:
                self.inspections = 0
            elif (
                current.command in recovery.INSPECTIONS
                and reason != "Verify current ascension kit."
            ):
                self.inspections += 1
            self.survey.record(
                done.screen, current, self.steps[-2] if len(self.steps) > 1 else None
            )
            if self.publish:
                self.observe_change(before, current)
                if swamp.eligible(current.status) and (
                    done.screen.find("<")
                    or any(
                        "Juiblex" in m or "staircase up here" in m
                        for m in current.messages
                    )
                ):
                    self.observe_swamp(done.screen)
            index = len(self.steps) - 1
            if done.windows:
                self.windows[index] = done.windows
            why = keyframe(before, self.steps[-1], attacked)
            if why:
                self.keyframes[index] = (why, done.screen.rows)
                attacked = attacked or why.startswith(ATTACK)

        if self.journal and len(self.steps) > start:
            self.journal.action(
                self.worker,
                self.game.name,
                self.steps[start - 1].status if start else None,
                self.steps[start:],
                reason,
            )

    def observe_change(self, before, step):
        """Skip expensive terminal reads on uneventful movement."""
        after = step.status
        if step.command == "enhance" and any(
            re.search(r"you are now (?:more|most) skilled in long sword", m, re.I)
            for m in step.messages
        ):
            self.save_progress("Long sword skill advanced")
        if before and after and (before.area, before.dlvl) != (after.area, after.dlvl):
            self.level_dirty = True
            if after.area in screens.PLANES:
                self.save_progress("Entered " + after.area)
        healing = recovery.gained(before, after) and not step.dead
        if after and after.area in screens.PLANES:
            layout = navigation.key(self.steps, after)
            known = self.plane_clues.get(layout, {})
            target = endgame.portal_target(known) if after.area == "Fire" else None
            found = (
                list(endgame.inspected(step.messages)) if after.area == "Fire" else []
            )
            if clue := endgame.water_sighting(step) or endgame.observation(step):
                found.append(clue)
            if kill := endgame.wizard_kill(self.steps):
                step.milestone = kill
                self.save_progress(kill)
            if found:
                fresh = tuple(c for c in found if c not in known)
                if layout and fresh:
                    witness = f"{self.game.name} T{after.turn}"
                    self.plane_clues.setdefault(layout, {}).update(
                        dict.fromkeys(fresh, witness)
                    )
                    if self.report_plane:
                        self.report_plane(
                            layout, fresh if len(fresh) > 1 else fresh[0], witness
                        )
                    self.save_progress("Plane clue " + fresh[-1])
            elif after.area == "Air" and before and before.area == "Air":
                if endgame.air_candidate(step):
                    layout = navigation.key(self.steps, after)
                    target = endgame.portal_target(self.plane_clues.get(layout, {}))
                    if marker := endgame.air_milestone(self.steps[-2], step, target):
                        self.save_progress(marker)
            elif (
                after.area == "Astral Plane"
                and (temple := getattr(self, "astral_temple", None))
                and step.plane_square
                and len(self.steps) > 1
                and (old := self.steps[-2].plane_square)
                and endgame.astral_route(step.plane_square, temple)[1]
                < endgame.astral_route(old, temple)[1]
            ):
                self.save_progress(f"Astral {temple} {step.plane_square}")
            elif (
                len(self.steps) > 1
                and not healing
                and endgame.progress(step, target)
                > endgame.progress(self.steps[-2], target)
                and before
                and before.area == after.area
                and step.plane_square
            ):
                self.save_progress(f"{after.area} {step.plane_square}")
        if any(library.EQUIPMENT_WARNING.search(m) for m in step.messages):
            self.inventory_dirty = True
            if (
                self.publish
                and len(self.steps) > self.first + 1
                and self.steps[-2].mode == screens.MAP
            ):
                self.publish(self.game, self.steps[:-1], "Before equipment warning")
        if (
            before
            and after
            and "TermIll" in before.conditions
            and "TermIll" not in after.conditions
            and kit.juiblex_cleared(self.steps)
        ):
            self.save_progress("Juiblex defeated and illness cured")
        recovered = (
            before
            and after
            and before.hp * 2 < before.hpmax
            and after.hp * 2 >= after.hpmax
            and not after.conditions
            and after.hunger in ("", "Satiated")
            and tasks.sanctum_zone(step.tower_square) == 8
        )
        if (
            after
            and 45 <= after.dlvl <= 53
            and len(self.steps) > 1
            and (
                tasks.sanctum_zone(step.tower_square)
                > tasks.sanctum_zone(self.steps[-2].tower_square)
                or recovered
                or step.command == "down"
                or any(tactics.HIGH_PRIEST.search(m) for m in step.messages)
            )
        ):
            stage = tactics.sanctum_stage(self.steps)
            if stage and not kit.returning(self.steps):
                if stage > tactics.sanctum_stage(self.steps[:-1]):
                    healing = False
                    self.save_progress("Sanctum " + tasks.SANCTUM_STAGES[stage])
                elif stage == 8 and recovered:
                    healing = False
                    self.save_progress("Sanctum perimeter recovered")
        if healing:
            self.save_progress(
                f"Recovery {after.area or after.dlvl} HP {after.hp}/{after.hpmax}"
            )
        if (
            step.asmodeus == 4
            and step.command == "apply"
            and any("you break through the door" in m.lower() for m in step.messages)
            and kit.returning(self.steps)
        ):
            self.save_progress("Asmodeus hall door breached")
        if (
            step.asmodeus > 1
            and len(self.steps) > 1
            and step.asmodeus > self.steps[-2].asmodeus
            and kit.returning(self.steps)
        ):
            self.save_progress(f"Asmodeus route {step.asmodeus}")
        interval = 8 if step.asmodeus == 6 else 4
        if (
            6 <= step.asmodeus <= 9
            and step.maze_distance >= interval
            and len(self.steps) > 1
            and step.asmodeus == self.steps[-2].asmodeus
            and step.maze_distance // interval
            > self.steps[-2].maze_distance // interval
            and kit.returning(self.steps)
        ):
            self.save_progress(f"Outer maze bend {step.maze_distance}")
        if step.inventory is not None:
            self.inventory_dirty = False
            previous = kit.latest(self.steps[:-1])[1]
            if getattr(self, "glove_trace", None) and kit.returning(self.steps):
                access = kit.ring_access(step.inventory)[0]
                prior = kit.ring_access(previous)[0]
                if (
                    access == "blocked"
                    and after
                    and after.turn <= self.steps[self.first - 1].status.turn + 1
                ):
                    self.blocked_gloves = True
                if access == "free" and prior == "test":
                    self.save_progress("Gloves off for levitation")
                if (
                    access == "worn"
                    and prior != access
                    and after
                    and "Lev" in after.conditions
                ):
                    self.save_progress("Levitation ring active")
            gained = kit.milestones(step.inventory) - kit.milestones(previous)
            gained |= (
                kit.astral_supplies(step.inventory, self.identified).keys()
                - kit.astral_supplies(previous, self.identified).keys()
            )
            if gained:
                self.save_progress(", ".join(sorted(gained)))
            return
        probe = step.command == "zap" and any("Status of " in m for m in step.messages)
        if (
            not probe
            and step.command
            not in {
                "look",
                "glance",
                "travel",
                "move",
                "rush",
                "search",
                "wait",
                "fight",
                "attributes",
                "overview",
                "discoveries",
                "seerings",
                "up",
                "down",
            }
            or any(
                re.search(
                    r"pick up|stole|steals|drops?|(?<!you )destroy|burns?|boils?|shatters?|disintegrat|wearing|wielding|slips? off|identify|^[a-z] - ",
                    m,
                    re.I,
                )
                for m in step.messages
            )
        ):
            self.inventory_dirty = True
        if (
            step.wished
            or step.command in IDENTIFY_COMMANDS
            or any(IDENTIFY_MESSAGE.search(message) for message in step.messages)
        ):
            self.identify_dirty = True
        if (
            not self.encounter_saved
            and before
            and before.hp * 2 >= before.hpmax
            and any("Lord Surtur" in m for m in step.messages)
        ):
            self.encounter_saved = True
            if len(self.steps) > self.first + 1:
                self.publish(self.game, self.steps[:-1], "Surtur approach")
        if (
            step.command == "up"
            and before
            and after
            and not before.area
            and not after.area
            and 0 < after.dlvl < before.dlvl
            and kit.returning(self.steps)
        ):
            self.save_progress(f"Amulet return D{after.dlvl}")
        elif step.command in ("up", "down") and (
            floor := tactics.vlad_floor(self.steps)
        ):
            if before and step.status and before.dlvl != step.status.dlvl:
                self.save_progress(f"Vlad floor {floor}")
        elif clue := tactics.landmark(step.command, step.messages, step.status):
            self.save_progress(clue)
        if step.won or tactics.defeated(step) or step.wished:
            self.save_progress(
                "ascension"
                if step.won
                else "Surtur" if tactics.defeated(step) else "wish"
            )

    def keyframes_text(self, first):
        """The keyframes of the steps from `first` on, but the last, whose
        screen the result shows anyway: the last KEYFRAMES of them."""
        last = len(self.steps) - 1
        shown = sorted(i for i in self.keyframes if first <= i < last)[-KEYFRAMES:]
        blocks = []
        for index in shown:
            why, rows = self.keyframes[index]
            screen = "\n".join(row.rstrip() for row in rows if row.strip())
            blocks.append(f"keyframe, step {index}: {why}\n{screen}")
        return "\n\n".join(blocks)

    def windows_text(self, index):
        """The windows the command of a step opened, as lines of text, the
        last WINDOW_LINES of them; "" for none."""
        rows = [
            row for window in self.windows.get(index, ()) for row in window_rows(window)
        ]
        if not rows:
            return ""
        if len(rows) > WINDOW_LINES:
            rows = [f"({len(rows) - WINDOW_LINES} lines before)"] + rows[-WINDOW_LINES:]
        return "\n   window:\n" + "\n".join(f"   {row}" for row in rows)

    def result(self, first, think, stopped):
        """What the model reads after an action or a task: each command and
        what it showed, why it stopped, and the screen it ended on."""
        self.budget -= 1
        played = self.steps[first:]
        if played:
            played[0].think = round(think, 3)
        # The model thinks again from here, once it reads this result.
        self.ready = time.monotonic()
        lines = [
            f"step {index}. {step.command} {step.args or ''}: "
            + (" | ".join(step.messages) or "(no message)")
            + self.windows_text(index)
            for index, step in enumerate(played, start=first)
        ]
        if len(lines) > RESULT_LINES:
            lines = [f"({len(lines) - RESULT_LINES} commands before)"] + lines[
                -RESULT_LINES:
            ]
        left = f"actions left this turn: {self.budget}"
        if stopped:
            left = f"stopped after command {len(played)}: {stopped}. {left}"
        frames = self.keyframes_text(first)
        return text(
            "\n".join(lines)
            + f"\n{left}\n\n"
            + (f"{frames}\n\nnow:\n" if frames else "")
            + self.describe()
        )

    async def play_command(self, request, reason):
        """Play one command of an action as a step of the path."""
        command = commands.BY_NAME[request["command"]]
        kwargs = {name: request[name] for name in ARGUMENTS if name in request}
        kwargs["yn_default"] = "y" if request.get("yes") else None
        kwargs["enter_planes"] = request.get("enter_planes", False)
        kwargs["wish"] = request.get("wish")
        done = await getattr(commands, command.name)(game=self.game, **kwargs)
        self.record([done], reason)
        return done

    def stop_reason(self, done, hp):
        """Why an action stops after a command, or "" to go on."""
        if done.screen.mode == screens.DEAD:
            return "the game is over"
        if self.steps[-1].doom:
            return f"the game is doomed: {self.steps[-1].doom}"
        return library.stop_reason(done, hp)

    async def turn(self, client, prompt, actions_per_turn):
        """Play one model turn and return the number of actions spent."""
        self.budget = actions_per_turn
        self.rewinds = 0
        # A rewind in the turn lowers it to the step it went back to.
        self.turn_first = len(self.steps)
        self.ready = time.monotonic()
        reply = await client.turn(
            f"Actions available this turn: {self.budget}.\n{prompt}"
        )
        self.record_turn(reply)
        return actions_per_turn - self.budget

    def record_turn(self, reply):
        """Attribute retained steps to the provider turn that supervised them."""
        self.session = reply.session
        self.cost += reply.cost
        plan = reply.plan
        # The model's last words of the turn, after its last result.
        self.game.timings["turn end"] += time.monotonic() - self.ready
        played = self.steps[self.turn_first :]
        for step in played:
            step.agent_session, step.agent_message = reply.session, reply.message
        if plan:
            note(f"agent: {plan.strip()[:300]}")

    async def play_async(self, client: Session, total, actions_per_turn):
        first = (
            f"Playing branch {self.game.name} from step {self.first - 1}. "
            "Previous branches are alternate timelines. Use this screen and shared "
            "knowledge. Recheck inventory, health, map and prayer timing before "
            "relying on previous observations. Rewind only within this branch.\n"
        )
        prompt = first + self.describe()
        if self.steps[-1].inventory:
            prompt += "\n" + "\n".join(self.steps[-1].inventory)
        if self.knowledge:
            prompt = f"{self.knowledge}\n\n{prompt}"
        played = 0
        while played < total and not self.over() and not client.finished:
            dipped = await self.dip_for_excalibur() if client.background else ""
            if dipped:
                note(f"excalibur: {dipped}")
                prompt = f"{dipped}\n{prompt}"
                if self.over():
                    break
            actions = await self.turn(
                client, prompt, min(actions_per_turn, total - played)
            )
            if not actions:
                note("agent played no action this turn")
                break
            played += actions
            self.save_progress()
            await self.audit()
            if self.checkpoint_due():
                await self.checkpoint()
            if client.finished or played >= total:
                break
            prompt = "Continue. " + self.describe()
            news = await self.share_knowledge()
            if news:
                prompt = (
                    f"New from the other branches of this game:\n{news}\n\n{prompt}"
                )
        note(f"agent session {self.session}, reported cost this try ${self.cost:.2f}")
        return self.steps

    async def share_knowledge(self):
        """Share what this branch found with the others, and return the
        lines another branch added since the agent last read them."""
        if not self.share or self.over():
            return ""
        if self.publish:
            if not (self.identify_dirty or self.level_dirty):
                return ""
            fresh, told = await asyncio.to_thread(
                self.share,
                self.game,
                self.steps,
                discoveries=self.identify_dirty,
                overview=self.level_dirty,
            )
            if "not read" not in told:
                self.identify_dirty = self.level_dirty = False
        else:
            fresh, told = await asyncio.to_thread(self.share, self.game, self.steps)
        note(told)
        if not fresh:
            return ""
        known = set(self.knowledge.splitlines())
        news = [
            line
            for line in fresh.splitlines()
            if line not in known
            and line.startswith("  ")
            and not line.endswith("(you)")
        ]
        self.knowledge = fresh
        return "\n".join(news)


def text(body, error=False):
    result = {"content": [{"type": "text", "text": body}]}
    if error:
        result["is_error"] = True
    return result
