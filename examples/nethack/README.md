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

# NetHack

NetHack 3.6.7, built from its official source on GitHub, unmodified, played
in a TestFlows Machine. Every key you send is recorded, so a game can be
replayed exactly, and you can go back to any point of it, a moment before
your character died included, and try another move.

The game plays on the machine's second serial port, `ttyS1`: you type with
`machine send --device ttyS1` and see the screen with `machine output
screen --source ttyS1`. The run keeps the screen of `ttyS1`, so a read at
any point is quick. Every screen names the point it was read at and the
point it last changed at, and you can fork at either.

## Watch the first ascension

On December 23, 2026, a lawful dwarven Valkyrie offered the Amulet of
Yendor to Tyr on turn 20,675. [Watch the highlights or the full winning
path](ascension/) and inspect the 16,639 recorded commands, including
the last six from inside the west temple. Both recordings work offline.

## Play a new game

- **With an agent.** Follow the [harness quick start](HARNESS.md#quick-start)
  to run the offline tests, build the driver and start a bounded trial
  with Codex or Claude. One agent can direct several branches. The
  [strategy guide](STRATEGY.md) covers the descent, the return with
  the Amulet and the final offering.
- **By hand.** Follow the instructions below to build the base game
  disk and play through the terminal.

## Build the disk

```bash
git clone https://github.com/testflows/Machine.git
cd Machine/examples/nethack
docker compose build
machine sessions create nethack
machine disks build --compose . nethack
```

The image builds NetHack from a pinned commit of
https://github.com/NetHack/NetHack, and keeps the source in the image at
the path it was built at, `/usr/src/nethack`.

## Play

Create a run that keeps the screen of `ttyS1`, and run it until the game
asks its first question:

```bash
machine create nh1 --disk nethack --screen ttyS1
machine run nh1 --until 'ttyS1~Who are you' --within 2m
machine output nh1 screen --source ttyS1
```

Answer as you would at a terminal. `send` types a line and Enter; `-n`
types the keys alone:

```bash
machine send nh1 Hero --device ttyS1
machine run nh1 --until 'ttyS1~\[ynaq\]' --within 1m
machine send -n nh1 y --device ttyS1
machine run nh1 --until 'ttyS1~Is this ok' --within 1m
machine send -n nh1 y --device ttyS1
machine run nh1 --until 'ttyS1~More' --within 1m
machine send -n nh1 $'\r' --device ttyS1
machine run nh1 --until 'ttyS1~Dlvl' --within 1m
machine checkpoint nh1 in-dungeon
machine output nh1 screen --source ttyS1
```

A move is a key: `h` `j` `k` `l` `y` `u` `b` `n` walk, `i` shows the
inventory. Send it, run the machine for a second of its time, which the game
needs to draw the move and wait for the next key, and look:

```bash
machine send -n nh1 l --device ttyS1
machine run nh1 --within 1s
machine output nh1 screen --source ttyS1
```

The game redraws only what a move changes, so a wait for text that is
already on the screen, such as `Dlvl`, waits until its bound.

Checkpoint before a move you are unsure of.

## Go back and try another move

Every screen names two points: where it was read, and its last update, the
last entry that changed it:

```
ttyS1 at #32083, last updated at #32081
```

Fork a branch at either, or at a checkpoint, and play the other move on it.
The run you came from stays as it was:

```bash
machine fork nh1 --at ^in-dungeon --name nh1-again
machine send -n nh1-again k --device ttyS1
machine run nh1-again --within 1s
machine output nh1-again screen --source ttyS1
```

`machine rewind nh1 to ^in-dungeon` puts the run itself back there instead,
and discards what came after.

## The screen and the bytes

`machine output nh1 screen --source ttyS1 --at ^in-dungeon` shows the screen
at a point. `-f` prints each new screen as the game draws it, and `-o json`
gives the rows and the entry for a program to read.

The bytes the game wrote are there too, unchanged, for a terminal or a
program of your own:

```bash
machine output nh1 bytes --source ttyS1 --to ^in-dungeon > screen.bin
```

A screen starts at the first byte the game wrote. `machine screen nh1 reset
--source ttyS1` starts it fresh from the run's next entry, and `--from` a
point preloads it with what the game drew from there.

## On your computer

```bash
docker run --rm -it --user player --entrypoint /opt/nethack/games/nethack \
  testflows/machine-examples-nethack:3.6.7
```
