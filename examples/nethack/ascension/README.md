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

# First ascension · Valkyrie

On December 23, 2026, a lawful dwarven Valkyrie offered the Amulet of
Yendor to Tyr on turn 20,675. She was blind and levitating, with 29 of
145 HP, AC −14 and experience level 18. NetHack confirmed the outcome.

> You offer the Amulet of Yendor to Tyr...
> An invisible choir sings, and you are bathed in radiance...
> The voice of Tyr thunders: "Mortal, thou hast done well!"
> "In return for thy service, I grant thee the gift of Immortality!"
> You ascend to the status of Demigoddess...

[The winning path](p30431.tsv) follows the saved parent steps of
`p30431` back to character creation. The campaign used AI play, human
intervention, strategy changes and TestFlows Machine rewinds. Only the
retained line of play appears here. Discarded attempts and work on
other branches are excluded.

## Watch the winning path

From `examples/nethack`, use an 80×24 or larger terminal with
[asciinema](https://docs.asciinema.org/) installed. Choose the
85-second highlights or the 10-minute 20-second recording.

```bash
gzip -dc ascension/highlights.cast.gz | asciinema play -
gzip -dc ascension/full.cast.gz | asciinema play -
```

The recordings show terminal output only. The longer one keeps distinct
screens after commands and compresses pauses. Both play offline without
a Machine account. To fork or resume play you need the original Machine
run. The [example license](../../LICENSE) covers our contributions.
NetHack retains its own copyright and [license](https://www.nethack.org/common/license.html).

## Read the trace

Each tab-separated row records one harness command. The game clock can
stay still or advance several turns per command. Location, HP and XL
come from the recorded status. Location uses the named area when
available and otherwise the displayed dungeon depth prefixed with D.
The keys column is a JSON array of input strings, including prompt
answers. Plane coordinates are x,y when recorded and `-` otherwise.

Inspect the finish from the Machine repository root with
`tail -n 15 examples/nethack/ascension/p30431.tsv`. The trace can be studied
offline. Exact replay requires the original Machine state and run
history. A fresh game generates a different dungeon.

| Step | Turn | Milestone |
| ---: | ---: | --- |
| 2,882 | 9,396 | Bell of Opening and Orb of Fate |
| 7,465 | 14,953 | Candelabrum of Invocation |
| 8,325 | 15,616 | Vibrating square located |
| 9,122 | 16,129 | Book of the Dead |
| 9,413 | 16,310 | Invocation on D46 |
| 9,826 | 16,541 | Amulet confirmed in inventory on D47 |
| 16,195 | 20,472 | Earth |
| 16,261 | 20,493 | Air |
| 16,332 | 20,529 | Fire |
| 16,402 | 20,561 | Water |
| 16,511 | 20,611 | Astral Plane |
| 16,639 | 20,675 | Ascension |

## How the west gate opened

At (14,10), three southwest commands left the hero in place. The open
door at (13,11) blocked diagonal entry. The first attempt to close it
failed. The second succeeded. At step 16,630 the hero zapped a wand of
digging southwest, then entered diagonally with just 20 HP. The shrine
greeting confirmed entry even while blind.

The first westward attack inside the shrine hit a monster. Three more
westward moves reached (9,11). The hero immediately offered item
`F`, the genuine Amulet. Tyr accepted it. The west altar's alignment
was specific to this game. On a new layout, preserve the run before
offering and test the altar on a fork. If a rival god accepts the
Amulet, return to the saved position and try another temple.

See the [Astral tactics](../STRATEGY.md#astral-plane) or [start a new campaign](../HARNESS.md#unattended-campaigns).
