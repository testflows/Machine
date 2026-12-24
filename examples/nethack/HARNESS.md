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
-->

# NetHack in a TestFlows Machine

A [TestFlows](https://testflows.com) program that plays
[NetHack](https://github.com/NetHack/NetHack) 3.6.7 in a
[TestFlows Machine](https://testflows.com/machine/) through the Python SDK. It
has a step for every command the game gives a player, and it explores the game
from a pool of paths, as the [SuperMario](https://github.com/testflows/Examples/tree/main/SuperMario) example does.

The game runs in a machine, and every key the program sends is recorded in the
machine's run. Any point of a game can be returned to: a branch forked there
starts with the same dungeon, the same monsters and the same random numbers.
A path is continued by forking its run at one of its steps, with nothing
played again by the program.

See the [winning path](ascension/) and the [strategy guide](STRATEGY.md).

## Quick start

For offline viewing, go straight to [the first ascension](ascension/).
To play a new game, work in `examples/nethack` in a checkout of
[Machine](https://github.com/testflows/Machine). The steps below assume
a POSIX shell, Python 3.11 or later, Docker with Compose, and the
[Machine client](https://testflows.com/machine/download/). The client
installs the runtime required by the [Python SDK](../../sdk/python/).
Use a fresh pool and unused run and session names for this example.

### Install and test

```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 -m tests.run
```

The tests run without a Machine session or model credentials.
The default installation includes both provider adapters. For Codex,
also install the Codex CLI and sign in. For Claude, authenticate the
Claude Agent SDK. The following example uses Codex.

### The driver

The base image runs the [terminal game](README.md). Build it first.
The second image adds a driver that can play a sequence of commands
inside the machine. The game draws on `ttyS1`, and the driver accepts
tasks on `ttyS2`. Only the driver disk is needed for automated play.

```bash
docker compose build
docker build -f disk/Dockerfile -t testflows/examples-nethack-driver:1 .
```

### Play a short trial

A live trial uses Machine credits and your chosen provider. Sign in,
create a one-vCPU session, build the driver disk and run one bounded
trial. If you already have a session, select it and substitute its name
for `nethack` below.

```bash
machine login
machine sessions create nethack
machine disks build --compose disk nethack-driver
./run.py play --session nethack --disk nethack-driver --agent codex \
    --plays 1 --tries 1 --actions 5 --agent-turns 2
./run.py paths list
```

Repeat the play command to continue from the saved pool. For a longer
run, see [one agent across branches](#one-agent-across-branches) and
[unattended campaigns](#unattended-campaigns). Eight simultaneous
one-vCPU branches need a session with eight free vCPUs. When finished,
use `machine sessions delete nethack` only for the dedicated session
you created, after all trials have ended and all useful runs have
been published and saved. Deleting a session loses unpublished branches.

A fork inherits its parent's disk. To start over with a different disk,
supply both an unused `--run` name and a new `--paths-file` under
`pools/`. Changing `--disk` alone leaves a saved pool on its old disk.

### Optional source lookup

To enable offline rule lookup, run `python3 -m actions.source` once.
It downloads the official NetHack 3.6.7 release archive, verifies its
SHA-256 digest and caches it under the ignored `pools/` directory.
Both providers can then search game messages, identifiers and map
definitions with `source`, or read a short excerpt by file and line.
The tool uses only the cached game archive. It has no shell or network
access. The game can still run with the strategy guide alone.

### Upgrading a saved game on an older driver

When a built-in driver fails to recognize a Quest map, the host handles
commands through the terminal. To restore in-machine tasks, stop the
campaign, wait for it to finish and choose a saved path on a normal map
screen. Use a running session with one free CPU and the original pool.

```bash
python3 run.py upgrade --session nethack --paths-file pools/paths.json --path p7
```

The command forks the path and installs the current driver in that fork's
NetHack container. It uses NetHack's save command and temporarily enables
container restart to restore the same character. Specify `--player` for
names other than `Hero`. The pool gains a new path only after the status,
map and complete inventory match and the new driver handles an inventory
task. A failure leaves the original path available. An ordinary game
restore may change future random outcomes. Resume with the new ID printed
by the command as the campaign's `--from-path`. Descendants inherit the
updated container even though Machine still lists the original disk.

### Running tasks

NetHack runs under the driver's terminal, mirrored to `ttyS1`, so screens,
recordings and key-by-key play work as on the plain disk. A task is a line of
JSON on `ttyS2`. The driver plays it and writes one line per command, so each
command is a step of the path with its own entry, and a path can branch at
any of them. A task is the agent's exact commands, `act`, or a stretch the
explorer plays on its own: `explore`, `descend` or `fuzz`. Each runs in a
style, cautious, balanced, aggressive or adventurous, and stops at death,
danger, a stuck map, a limit, or a condition the agent names, such as a
strategy topic coming up. `actions/tasks.py` lists them all.

The agent gets a `task` tool on a disk with the driver, and plays its own
actions through the driver too. Random play draws tasks there. On the plain
disk both play command by command as before.

## One agent across branches

Agent play requires Python 3.11 or later. Authenticate the provider you choose.
Claude uses the Claude Agent SDK. Codex uses the signed-in `codex` CLI on
your PATH and its experimental app-server dynamic tools (tested for startup
with CLI 0.177.4). No provider runs inside the NetHack disk.

With a running Machine session called `nethack` and a driver disk, choose one
of these commands.

```bash
./run.py play --agent codex --disk nethack-driver --plays 5 --tries 2 --agent-turns 10
./run.py play --agent claude --disk nethack-driver --plays 5 --tries 2 --agent-turns 10
```

Bare `--agent` selects Claude. Omit the flag for random play. Use `--model`
and `--effort` to override provider settings. To continue a saved pool, add
`--paths-file pools/paths.json` and select a running session with `--session`.
A saved pool supplies the runs to fork, regardless of the disk argument.

One coordinator uses one conversation at a time. Parallel play refreshes
the conversation after six model turns using current branch screens,
inventories and shared knowledge. The global turn budget stays in effect. By default the agent plays
one branch at a time. With eight available vCPUs, the following command
gives one Codex conversation eight concurrent branches of the saved game.

```bash
./run.py play --session nethack --paths-file pools/paths.json \
    --agent codex --plays 8 --plays-parallel 8 --tries 1 --best --full \
    --actions 4 --actions-per-turn 2 --agent-turns 2
```

The agent sees the active screens together, with progress, branch names,
rewind limits and action budgets. Each `batch` call can issue one order
per branch. Those orders run concurrently. While the agent thinks, healthy branches on a driver disk explore
in the background in stretches of up to 100 commands. These tasks count
against the action budget and reserve one action per branch for the model.
Use at least two actions per turn to enable background play. Use
`--no-background` to run a comparison with explicit agent orders only.
Each agent try records the `background` setting separately from
`background_actions`, the number of automatic tasks attempted. Match
`parent` and `fork_entry` across modes. Compare `deepest` and `defenses`
with `start_depth` and `start_defenses`, and check deaths and rewinds.
Use elapsed batch time for throughput since parallel tries overlap.
Check the run summary for failures. New tries record the exception class in
`error` if play failed before cleanup. Older records with no mode label
cannot establish a baseline.

During parallel play, if Codex takes more than 90 seconds to issue a tool
request or finish a turn, the controller saves completed orders and rebuilds
the conversation from live branch screens. Time spent executing tools is
excluded. The event log records each interruption as `controller_timeout`.
The runner retries a stalled Codex startup once.

Orders for a branch that moved in the background return its updated screen first.
The agent uses `observe` to collect results and can then send new orders.
Danger, low HP, level changes and other decision points pause exploration.
Use `--best` to favor the highest-ranked paths that are free.

The pool's shared discoveries live in `<paths-file>.knowledge.json`.
The runner merges new discoveries and dungeon overviews at shared turn
boundaries and at the end of each try. The agent sees the combined information
on the next turn. Items identified in this game apply across its branches.
Level features retain their source paths because maps can differ after a
fork. Inventory, health, prayer timing and rewind history remain local to
each branch. A later invocation starts a fresh conversation with the saved
pool and knowledge file.

* `--agent-turns` caps model turns across the invocation. The default is
  unlimited. Each turn can involve several requests and tool calls, so
  this does not cap tokens or billing. Longer conversations can cost more.
* `--actions` limits actions per try. `--actions-per-turn` limits actions
  per model turn. The old `--checkpoint-every` spelling still works.
  An agent can send up to 24 commands in one `act`. The guest stops early
  on damage, danger or blocked movement. For clear lanes, `task` accepts
  a route such as `{"task":"route","path":"llllkk","limit":6,"reason":"Reach the door"}`.
  The guest rechecks each step and stops before obstacles or water without
  levitation. Every command retains its own replay entry.
* For a contested lane, use one `advance` task. Each key describes a square
  to reach. For example, this order takes up to 40 commands to cross four
  squares west and two north, fighting through blockers along the way.

  ```json
  {"task":"advance","path":"hhhhkk","limit":40,"hp_below":0.7,"reason":"Reach the north passage"}
  ```

  The guest opens doors and repeats ordinary attacks while the hero stays
  in place. Kicking a locked door requires `kick_locked: true` and a grounded
  hero. The guest returns control for dangerous encounters, unexpected
  movement, a new level, a hit costing at least 20% of maximum HP or the
  selected HP floor (70% by default, minimum 50%). The agent then decides
  whether to retreat, rewind or issue a new order. An advance covers up to
  32 squares and 64 commands, with at most 16 attempts at any one square.
* Inside the NetHack 3.6 Castle, use the assigned tower or specify one.

  ```json
  {"task":"castle","tower":"NW","limit":64,"reason":"Inspect the northwest chest square"}
  ```

  The guest recalculates a route through the interior after each square,
  with the same combat limits as `advance`. It can kick locked doors by
  default. At a dry gallery entrance it can remove a levitation ring after
  checking the current inventory. Set `kick_locked` to false to disable
  both actions. The task stops for an inspection at the target. The agent
  decides how to open the chest and verifies the loot in inventory.
* Claude reports cost in dollars. The Codex adapter has no dollar estimate.
  Its recorded zero means unavailable. Parallel tries split each reported
  turn cost evenly among participating branches. This is an allocation,
  not a measurement of individual usage. Older logs charged the first branch.
* On a verified throne, `throne` spends one action on up to 89 sits by
  default. Set `attempts` from 1 to 178. In parallel play the hunt reserves
  that branch across turns while the coordinator plays the others.
  A completed hunt rejoins after inventory verification.
  When only one worker remains, an optional post-Quest hunt ends after
  the next restored miss so another batch can start. A successful wish
  is kept. A stop request also drains hunts at restored checkpoints.
  A miss discards even beneficial effects. Use `sit` to keep those outcomes.
* Independent timelines use `fork`. Strategic rewinds use `Run.go()` to
  keep alternative histories. A failed throne sit or an unsafe search uses
  `Run.rewind()` on the same run, discarding only that attempt.
  Each hunt takes one checkpoint after verifying the throne. Each miss
  returns to that same checkpoint. The next attempt uses a longer counted
  search. If a later fork prevents rewind,
  the hunt switches to the checkpoint with `Run.go()` and yields control.
* Commands accept an explicit `wish` string. A single command with fresh
  inventory defaults to missing equipment when no wish is specified.

### Offline tests

From the NetHack directory, run the TestFlows suite or select a feature.

```bash
python3 -m tests.run
python3 -m tests.run --only "/regression/agents/*"
```

The features under `tests/` cover agents, campaign orchestration and strategy.
The integration scenarios use the PTY provided by `testflows.connect.Shell`
to run the gameplay CLI with a simulated Machine and model provider. They use temporary pools and require
no live session or provider credentials.

## Unattended campaigns

Start with a saved pool, an authenticated provider and a running Machine
session with enough capacity for the requested parallelism. On a POSIX host,
choose a live saved path as the ancestor. Replace `p1` with its ID. Preview
the selection and worker command without connecting or writing files.

```bash
python3 campaign.py --session nethack --paths-file pools/paths.json --from-path p1 --dry-run
```

Run the same command without `--dry-run` to play. To keep it running
after disconnecting from the terminal, use a persistent host and redirect
its output. Use `--batches 1` for a bounded first run.

```bash
nohup python3 -u campaign.py --session nethack --paths-file pools/paths.json \
    --from-path p1 --agent codex --parallel 8 --tries 3 --actions 15 \
    >>pools/campaign.log 2>&1 </dev/null &
cat pools/paths.json.campaign.json
cat pools/paths.json.progress.json
tail -f pools/campaign.log
```

Add `--unpublished` to keep trials local to the session until each try
ends. The worker rewinds in place and publishes surviving milestones,
score gains, level changes and advances of at least 30 turns. Only entries
confirmed in shared storage enter the pool. Losing the session can lose
an unfinished trial. Omit the flag to save progress during play.

Each batch runs one coordinator with up to eight branches by default.
Each worker gets three tries and can start another while a peer is hunting
for a wish. A new try selects a saved continuation within the chosen
lineage. The ancestor is protected during cleanup. The agent uses each
branch's map, messages and inventory to locate the Quest portal, pursue
the Bell and Orb, then retrace the Quest stairs with both items. It shares
discoveries through the pool's knowledge file. Background exploration
pauses on Quest leads, in special areas and on the Amulet return.

Background exploration pauses from dungeon level 20 onward. An equipped,
healthy post-Quest hero can attempt a cautious agent-directed descent
of one level beyond the usual experience limit. For the final climb, the
agent must inspect inventory and issue a separate `up` with `yes=true`.
An apparent Amulet still needs verification. The harness rejects known
imitations. Only NetHack's explicit ascension message counts as victory.

Campaigns save a playable path after every model turn, before the next
inventory check or checkpoint. Wishes, the approach to Surtur, his defeat,
confirmed equipment gains and ascension can also save a path within a turn.
The file `pools/paths.json.milestones.jsonl` records these events. A saved
prefix stays on its original run when the player changes timelines.

The campaign keeps separate Wizard's Tower positions by floor, approach
to the first ladder and known cursed levitation. It checks the arrival
square on each floor before offering coordinates. A fresh campaign needs
no saved game from an earlier attempt.

After invocation, the campaign checks the descent and stair position before
using the Sanctum route. Task `sanctum` takes a `north`, `center` or `south`
approach to the temple perimeter. It stops for hazards and leaves the
variable entrance to the agent. The pool retains positions by region,
including the graveyard, courtyard and temple. The return reverses
priority once the Amulet appears in inventory.

The first worker in a parallel wave takes the leader. Other selections
have a 5% chance to try a lower-ranked route, rising by 9 percentage
points per plateau to 50% after five batches. A breakthrough resets it.
In the Sanctum, progress means reaching a new section. Gaining XP in the
same room does not count. The selector weights distinct groups by rank,
discounts recently used parents and favors independent nearby runs. Most
Sanctum exploration stays on that floor, with a 20% chance of opening
the draw to earlier positions. An Amulet carrier only competes with other
carriers. The `--pace` report compares ranked and exploratory selections
and their saved milestones.

The `reserves` score counts distinct identified Astral supplies in the
latest inventory. It ranks otherwise comparable heroes ahead of XP.
The live kit report also uses shared item identifications and excludes
known spent wands. During Astral play a spare worker can continue an
earlier Amulet path that still has a teleportation wand. It shares the
same controller and worker limit.

To retain a manual equipment pickup, publish its fork first. Save a
JSON record matching `actions.paths.Recovery` beside the pool with the
suffix `.recovery.json`. Use the original step ID for `anchor`, its
`parent_run` and `parent_entry`, the published fork name for `run`,
and the publication result for `durable_through`. Supply the recorded
`library.Done` objects in order under `commands`, ending with a full
inventory showing the Amulet. Campaign mode reads the record at startup,
checks the anchor and publication range, and pins the recovered path.
The ordinary fork check verifies the live game when selected. Remove
the recovery file after the path has been saved to release its pin.

When cursed gloves block the return, campaign startup scans the saved
lineages for an earlier fork with the Amulet, Excalibur wielded and a
worn levitation ring confirmed by the Lev status. It can restore a
pruned parent from its original run when the child try records the same
fork entry. The normal fork check verifies the restored game before play.
The original Machine run must still exist.

For recovery, an optional `<paths-file>.pins.json` holds a list of saved
path records from the same pool. A campaign worker can restore a pruned
record if its live journal entry still matches the source run. It protects
the record during cleanup and prefers it when progress and load are tied.
Remove the record from this file to release that protection next batch.

A model turn saves log entries independently of Machine checkpoints.
A branch can resume at any saved entry. Machine replays from a preceding
checkpoint when needed. Agent play takes an additional checkpoint at a
turn boundary after 500 game turns on the current try or since its last
checkpoint. A throne hunt still uses one fixed checkpoint for all retries.

Castle observations are grouped by the first recorded step on that level.
Only branches sharing that arrival see each other's room visits, chest
sightings and blocked directions. Each observation names the saved path
that produced it. The coordinator spreads scouts among the four towers,
skips squares explicitly observed empty and prioritizes a confirmed chest.
A visit alone cannot establish that a room is empty.

During parallel play the coordinator keeps taking orders for ready branches
while others synchronize. New forks can join at the next tool response.
Each worker keeps its connection across tries. Session setup and reads
retry transient failures twice. An uncertain command or fork is never
automatically repeated by the connection retry logic.
When a kit check is due, the driver can collect inventory, discoveries
and the overview in one guest action. Older drivers that cannot reload use terminal paging.
A level change supplies the overview for both depth tracking and sharing.
Inventory checks run independently of discovery checks, which follow
possible identifications such as a monster using a wand. Rewinds invalidate
the cached observations. Repeated stalls retire the try so its worker can
fork again within its budget.

The supervisor reloads the pool between batches and checks for ascension.
The status file records the batch, seed, selected path and worker arguments
during play. Parallel batches update `pools/paths.json.progress.json` every
20 seconds and at turn boundaries. It shows branch turns and HP, rewinds,
turns per minute above each branch's previous maximum and the count of
branches advancing in the last two minutes. Model time excludes tool calls.
Synchronization time sums branch work and can exceed wall time.
Each branch reports elapsed time in its current synchronization phase
as `phase_seconds`. The batch totals in `sync_phase_seconds` separate kit
checks, path saves, checkpoints and knowledge sharing. The knowledge log
also shows collection time, lock wait and local merge time.
A new launch resumes from saved paths. The seed starts at `--seed` and increases per batch.
Model choices and worker timing can vary across runs.

To stop after in-flight tries, run `touch pools/paths.json.stop`.
Remove that file when ready to resume. Only one campaign can own a
pool. Keep other pool writers, including standalone play, stopped.
A successful batch with game turns continues even if the leading path
stays unchanged. Near Vlad’s Tower the workers rotate among saved positions
in the entrance range, favoring paths used less in the last 48 tries.
A failed batch or a batch with no recorded play or improvement gets up to
three retries with backoff by default.
When a worker records its end but hangs during shutdown for 90 seconds,
the supervisor reaps that worker group and rechecks the saved pool.
The watchdog stops the local worker group after `--batch-timeout` seconds
without progress (default 3600). New game turns and throne attempts extend
the parallel deadline. Repeated monitor updates alone do not. Single-worker
play uses the last saved step. Check for unfinished Machine runs
before restarting after a forced exit. The supervisor does not provision
or restart sessions. Preview verifies local data only.

### Adapting strategy during parallel play

The agent can change one live branch's control mode with a batch order
such as `{"branch":"p1","mode":"manual"}`. A running guest task finishes
before the handoff. The response includes the latest state. A mode switch
uses no action, so follow it with a game order in the same model turn.

- **Autonomous** allows background exploration when the safety checks pass.
- **Tactical** runs only explicitly ordered actions and tasks. This is the
  default with `--no-background`, which also disables autonomous mode.
- **Manual** accepts one NetHack command per `act`, plus observe and rewind.
  Routes, repeated movement and throne hunts are disabled. A single game
  command can still take multiple game turns.

Heavy damage, repeated stalls or a movement warning put that branch in
manual mode. Inspect the map and messages after each command. Once clear,
select tactical or autonomous explicitly. Control persists across model
turns and rewinds for that live branch. Other branches keep their modes.
Inventory checks, progress saves and death recovery remain active.
Look for `control_mode` events to trace each change and its cause.

### Reuse the descent map

Each saved branch adds observed terrain to `maps` in the pool knowledge
file. A layout is identified by its area, depth and first saved visit.
Branches forked before that visit do not share its map. Stair coordinates
include a witness path. A remembered route is a suggestion. Background
movement uses only the prefix verified on the current screen.

To backfill an older pool, stop its writers and read the saved paths
from Machine. Substitute the session, pool and saved path IDs.

```sh
python3 recover_maps.py --session my-session --paths-file pools/paths.json p1 p2
```

The default samples the last clear view of each visit, descent commands
and explicit upstairs observations. Add `--interval 50` for additional
views or `--interval 1` for every clear frame. Each sample reads one
historical terminal screen, so dense sampling can take a long time.
The importer checks the entry, area, depth and game turn and fills gaps
without replacing existing terrain. No new Machine runs are needed.

During parallel campaigns, the coordinator keeps the last 128 movement
warnings in `<pool>.lessons.json`. Nearby sightings carry their original
branch ID. Verify terrain and inventory before acting on them. Rewinding
the game leaves this evidence intact. Repeated stationary movement, short
loops and heavy damage trigger strategic review. For low or medium Codex
effort the same conversation uses high effort for that turn, then returns
to its previous setting. A blocked direction requires a changed approach
or a single retry via `replan` with evidence, an alternative and a cutoff.
The events log records lessons, reviews and retries.

The same agent reviews the campaign and plays the branches. It sees
a summary of the last 48 tries, including repeated parents, deaths,
rewinds, the stall count and up to two recent experiment results.
It can compare up to eight saved positions, including injured heroes
that ordinary ranking would pass over.

Use `revise_strategy` to set, replace or retire an in-game tactic for an
active branch's current objective and level. For a local detour, choose
region scope. That requires the same saved arrival and the same 16 by 7
map sector. The agent records the evidence, action and cutoff. Matching
branches see the rule alongside their next screen. Rules live in the
pool's knowledge file across restarts. The journal records each change.

On Air, once a branch knows the exit, the selector keeps a healthy lead
and initially assigns two workers to closer injured or blind heroes with
controlled movement and at least one third HP. It compares distance to
the portal after rewinds with distance at the fork. After three trials,
the last six recovery results determine future allocation. No gains
reduce the target to one. Three gains of at least three squares raise it
to four. The controller can override this for the batch with `focus`
from zero through seven and explicitly test riskier saves with `adapt`.

When the best Fire arrival is below half health or has adverse conditions,
the default shifts to six healthy Air approaches and two Fire scouts in
an eight-worker campaign. The agent can adjust the Air target from zero
through seven with `focus`. The special allocation ends once a healthy
Fire arrival leads or the campaign reaches Water.

When a route keeps failing, the agent can call `adapt` with a listed
parent, a short reason and a tactic with a measurable goal. For example,
it can try to recover to half health behind cover near a temple entrance.
One available worker after the leader can test a tactic at a time.
The agent can revise the tactic after each result within the same batch.
The other branches continue normally. The assigned worker follows the
agent's orders without automatic background exploration.

A busy source must become free first, except on the Amulet return
where workers may share the leading run or a healthy armed approach
to Asmodeus from the floor below. One can test an earlier
entry in that run without adding a worker. A request expires if the parent
is pruned, Amulet possession changes, or the batch ends before assignment.
When the leading carrier has a welded digging tool in Asmodeus's lair,
the coordinator can use `focus` to adjust the number of workers approaching
from one level below. It gives a brief reason and a target from zero to
five. This affects future starts, leaves active games alone and resets
when the approach no longer applies or the batch ends. The journal
records each adjustment.

The selection event identifies the experiment. The tries file records
its start, tactic and outcome. The pace report counts experiments
separately and checks for saved milestones. A future coordinator can
repeat or revise the tactic. Permanent rules still require a code change.

### Example of a strategy change in the Sanctum

In one campaign, healthy heroes kept retrying the courtyard while
injured heroes had reached the temple perimeter. The selector required
half health for both preferred and random starts. Raising the exploration
probability could never bring those advanced saves into the draw.

A human asked for a progress review and approved a strategy change.
A coding assistant identified the cutoff and changed the selector.
The playing agent could already rewind fights and vary its tactics,
but at that point it could neither inspect rejected starts nor request
one. This experience motivated the later addition of `adapt`.

The revised strategy allowed a fed hero without adverse conditions
to retry the perimeter with at least one third of maximum health.
A healthy fallback continued in parallel. Several branches recovered.
On one of them the player regenerated while moving, changed course
after encountering fire traps, used the Bell near the temple wall
and petrified the hostile high priestess with a cockatrice corpse.
It rewound a missed pickup and verified the Amulet in inventory.
That demonstrated a successful recovery and pickup. It left open
whether the player could discover the same strategy unaided.

## Running

```bash
./run.py new --starts 100 --starts-parallel 8   # 100 starts, 8 at a time
./run.py coverage                  # play every command once
./run.py play --plays 10           # explore from the pool of paths
./run.py paths list                # the paths, best first
./run.py paths show p7             # the steps of a path
./run.py paths progress p7         # the score's parts at each step
./run.py paths screen p7 --step 12 # the screen at a step
./run.py paths record p7           # p7.frames.jsonl and p7.cast
./run.py paths delete p7           # remove a path from the pool
./run.py strategy                  # the situations and the strategy topics
./run.py strategy thrones          # one topic of STRATEGY.md
```

`--session` names the session, `--disk` the disk and `--paths-file` the file
the pool is kept in, `pools/paths.json` in this directory by default, which
git ignores: a pool points at runs in your own account. The character is a lawful
dwarven Valkyrie unless `--role`, `--race`, `--gender` and `--alignment` say
otherwise.

### Exporting and removing paths

`paths progress` and `paths record` write under
`pools/paths.json.exports/` for the default pool, or beside a custom pool
in `<pool>.exports/`. The reports can include game input and screen text.
Review them before sharing. Keep pools, exports and logs outside version
control. `paths delete` removes a local path record and leaves its run
in Machine.

Stop all workers using the pool before pruning. The following commands
only preview eligible stopped runs. Both leave the pool and runs intact.

```bash
./run.py paths prune
./run.py paths prune --keep-starts 5 --dead --dry-run
```

Pruning considers starts outside the best ten by default. Use `--dead`
to include runs of dead paths. Live paths, the root, retained starts,
campaign pins and recovery runs are protected. Unknown siblings are
never selected. A run with children cannot be deleted. Check that no
other pool uses the run. To delete **one** eligible run and its history,
repeat the preview with the same selection flags, omit `--dry-run`, and
add `--delete-run` followed by the full run ID from the preview. Other
`run.py` commands reject `--dry-run`.

## Progress

Every step of a path records the path's progress, part by part, in the order
the parts count:

| Part | What |
|---|---|
| `won` | explicit ascension message |
| `ritual` | Bell, Candelabrum and Book in the last complete inventory |
| `wishes` | wishes recorded |
| `excalibur` | obtained Excalibur from a fountain |
| `defenses` | reflection and magic resistance from worn gear at the last check |
| `ready` | deepest level capped at XL + 4 with AC above 3, otherwise XL + 6 |
| `xl` | experience level |
| `fed` | 2 when fed, 1 when Hungry, 0 when Weak or worse |
| `armor` | 20 minus AC |
| `exp` | experience points |
| `deepest` | deepest level reached |
| `sources` | thrones and fountains on the map: places that grant wishes |
| `strength` | Strength, 18/03 as 1803 and 18/** as 1900 |
| `hpmax`, `hp` | maximum hit points, and hit points left per mille |

`progress.score` is the parts as one number, and the pool ranks paths by it.
A start is a path's first step, so the same score chooses the best start.

### Checking readiness and progress

```bash
./run.py paths kit p7 --paths-file pools/paths.json
./run.py strategy the-branch-plan
```

Use a path ID from the latest pool. Omit IDs to list all current paths.
Old recordings without a complete inventory show unknown until a new fork
checks them. Snapshots include the top-level inventory only. An item in a
container, a worn but unidentified item or an intrinsic may supply an
unconfirmed ability. A wish request supplies no evidence that its item
survived. Check the age of a snapshot before relying on it.

During parallel play a progress report lists the live run names every 20
seconds while the coordinator plays. It flags two map stalls or 45 seconds
without a recorded turn. A long task reports its commands when it finishes.
Use `machine runs --running` to find new names after rewinds and
`machine output RUN screen --source ttyS1 -f` to follow a screen.

Background exploration pauses for decisions at low health, hunger or
special areas. It favors local exploration when underprepared and hands
navigation to the agent from level 20. The highest priorities are in
[the branch plan](STRATEGY.md#the-branch-plan).

## Starts and levels

NetHack reads `/dev/urandom` when it starts and when it creates or loads a
level, and nowhere else. In a machine `/dev/urandom` comes from the run's RNG
seed. The game is checkpointed as `boot` before it starts, and
`new --starts 20` forks `boot` with 20 seeds: 20 games with their own stats,
object appearances, dungeon layout and first level. The one with the best
progress becomes the root. A branch forked before a staircase with another
seed arrives on another level.

Each start is a run of 1 vCPU, so a session of 8 vCPUs and 16G runs 8
starts at once with `--starts-parallel 8`: 100 starts take about 20
minutes. A start is reproduced by its seed, its disk and its vtime rate,
`--vtime-rate`, 1 ns of machine time per retired branch by default. The rate
hardly changes the time a command takes, about 4.5 seconds, which is spent
in the calls to the session; a rate of 100 or more slows the boot.

## Wishes

A wish is never cancelled: the library answers "For what do you wish?" with
the next item of `KIT` in `actions/library.py`. For a single driver command
with a fresh inventory, the agent prioritizes missing magic resistance
and reflection and skips redundant gear. The paths keep requests separately
from verified inventory.

## Strategy

[STRATEGY.md](STRATEGY.md) has a topic for every entry of the NetHackWiki
Strategy page, the dungeon's phases and the techniques a machine adds.
`actions/strategy.py` names the topics a screen calls for, from the status
line, the message and the map, and every step of a path keeps them:
`paths show` lists them, and a model choosing the next command reads them.

## The pool and its analytics

The pool is two files, in `pools/` by default. `paths.steps.jsonl` holds every step ever played, one
JSON object a line, each stored once with its `id` and its `parent`: the steps
form a tree, and a line is never rewritten. `paths.json` is small: the root,
the starts, and each path's id, run and last step, `leaf`.

ClickHouse reads the steps as they are, nested fields included:

```bash
# the commands played, and the hit points they left
clickhouse local -q "SELECT command, count() AS n, avg(status.hp) AS hp
    FROM file('pools/paths.steps.jsonl', JSONEachRow) GROUP BY command ORDER BY n DESC"

# the steps that ended a path: deaths and dooms
clickhouse local -q "SELECT id, command, messages, doom
    FROM file('pools/paths.steps.jsonl', JSONEachRow) WHERE mode = 'dead' OR doom != ''"

# one path, from its first step to its leaf, here step 31
clickhouse local -q "
WITH RECURSIVE line AS (
  SELECT id, parent, command, reason, 0 AS depth
    FROM file('pools/paths.steps.jsonl', JSONEachRow) WHERE id = 31
  UNION ALL
  SELECT s.id, s.parent, s.command, s.reason, line.depth + 1
    FROM file('pools/paths.steps.jsonl', JSONEachRow) AS s JOIN line ON s.id = line.parent)
SELECT id, command, reason FROM line ORDER BY depth DESC"
```

A step an agent played carries its `reason`. New recordings include
`source_run`, the Machine run when the command executed, which can change
on rewind. For a completed model turn, `agent_session` and `agent_message`
identify the supervising conversation and reply for auditing. Play resumes
at the selected Machine log entry. Shared identifications track their first recorded
witness path, and level features list the paths that saw them.
Every step also carries its
timing: `at`, when it ended; `seconds`, the time the command took to play;
and on the first command of an agent's action, `think`, the time the model
thought before it. Each play ends with a note of its speed.

```bash
# speed per hour of play: commands, game seconds and model seconds
clickhouse local -q "SELECT toStartOfHour(toDateTime(at)) AS hour, count() AS commands,
    round(sum(seconds)) AS game_s, round(sum(think)) AS model_s
    FROM file('pools/paths.steps.jsonl', JSONEachRow) WHERE at > 0
    GROUP BY hour ORDER BY hour"

# the slowest commands
clickhouse local -q "SELECT command, count() AS n, round(avg(seconds), 2) AS avg_s,
    round(max(seconds), 2) AS max_s FROM file('pools/paths.steps.jsonl', JSONEachRow)
    WHERE seconds > 0 GROUP BY command ORDER BY avg_s DESC LIMIT 10"
```

## How it works

* `actions/screen.py` reads a screen: what the game waits for, the status
  lines, the menu on display and the choices a prompt offers.
* `actions/game.py` is one game in a machine: keys sent to `ttyS1`, the machine
  run until the game has drawn, and the screen read back.
* `actions/commands.py` has a step for every command of `dat/hh` and the
  extended commands of `src/cmd.c`, without wizard mode. A command starts on
  the map, answers the prompts it raises from its arguments, and ends on the
  map. Every key it sends is recorded.
* `actions/choose.py` chooses the next command and its arguments, at random by
  weight from the commands the screen allows.
* `actions/paths.py` keeps the pool of paths: the steps in a JSON lines file,
  each with its keys, the run entry where it ended and its progress, and the
  paths in a small JSON file.
* `actions/strategy.py` reads STRATEGY.md and names the topics a screen calls
  for.
* `actions/agent.py` owns the shared session and the game tools. Each
  branch has a fresh player state. Both providers can use `act` and
  `strategy`, plus `task`, `throne` and `rewind` on a driver disk.
* `actions/parallel_agent.py` gathers the branches of a round group and
  dispatches the same game tools through a shared batch.
* `actions/providers.py` adapts each provider to the same conversation
  interface. Each adapter opens once, dispatches tool calls to the active
  branch, and returns a reply per turn.
* `autonomous_play.py` picks a path, forks its run at a step near its end,
  checks the branch shows what the path recorded, and plays new commands. A
  path that ends in death is not kept, but the best part of it before the
  death is.

## Preserving exploration history

Agent play writes an append-only journal beside the pool as
`paths.json.events.jsonl`. Each play records its settings and a content hash
for a copy of the harness, tools and strategy in `paths.json.sources/`.
The journal links a branch to its parent and entry. It keeps tool requests,
action reasons, commands and outcomes before a rewind can remove them.
Successful rewinds identify the restored entry and distinguish deaths from
other unwinnable states. Progress samples retain slow periods and idle workers.

```bash
python3 history_report.py --paths-file pools/paths.json --campaign-log pools/campaign.log
python3 history_report.py --paths-file pools/paths.json --pace
python3 history_report.py --paths-file pools/paths.json --decisions p7
python3 history_report.py --paths-file pools/paths.json --intervention "Paused play to change strategy"
```

During the Amulet return, compare `lair_turns` in the `--pace` report
with `new_lair_stages`. The first counts turns on the recognized Asmodeus
level, including turns later rewound. The second lists only new highs
saved in that window. Repeating a doorway does not count again.
Older records without this measurement contribute to `unclassified_turns`.

Use `--decisions winner` after ascension to see up to eight milestone reasons
and results from that path alone. Reasons can come from the agent or the
harness. A wish request alone does not establish what was received.

Use the optional log argument with a log dedicated to this pool. Its count
of successful death or doom recoveries overlaps the journal. Operator notes
are manual. Record who intervened, what changed and why. A missing note
cannot establish that a run was autonomous.

* The saved tree counts each step once using its parent. Terminal paths
  are leaves, including old paths removed from the active shortlist.
* The separate attempt count combines legacy try records and journaled
  worker forks. Its turn count includes observable turns later discarded
  by a rewind in journaled play. Legacy summaries omit discarded turns.
  Do not add the tree and attempt totals.
* Active time merges overlapping intervals. Worker time sums them.
  Elapsed span includes gaps. The provider turn duration includes tool
  execution. Parallel progress samples also measure waiting for the model.
* Tokens are counted once per shared reply. Cached input and reasoning
  are included in input and output respectively. Missing usage stays
  unknown. The report gives the number of turns covered.

Keep the entire pool directory private, including raw logs and source copies.
Back it up along with retained Machine runs. A journal preserves evidence
of discarded attempts but cannot restore a discarded Machine state.
Review any report for private notes before sharing it.

## Local play with Codex

With NetHack 3.6.7 console installed, run `python3 -m pip install pyte msgspec`
and `python3 local_play.py`. This starts or resumes the local character Codex.
Keep the terminal open and send one line at a time. For example,

```text
inventory
search
{"task":"explore","style":"cautious","limit":3}
save
```

A task limit counts commands. Travel can take many game turns per command.
The console prints the map and relevant strategy topics after each task.
See `actions/tasks.py` for task options. For prompts outside tasks, use
`key " "` for More or `key "y"` to confirm. Raw keys bypass command checks.
Use `save` from the map before closing. Local games use NetHack saves and
have no Machine checkpoints, rewinds or pool scoring.
