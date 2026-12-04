# Bombadil's terminal examples, with libvoidstar

The five terminal examples of the [bombadil](../bombadil/README.md) example,
`cat`, `nano`, `tb`, `btop` and `tetris`, run by the dynamically linked
Bombadil that loads `/usr/lib/libvoidstar.so`, as the
[bombadil-antithesis](../bombadil-antithesis/README.md) example takes it.
Bombadil runs unchanged and so do its specifications, 20 seconds each, one
after another.

With the library there, every call Bombadil makes into it is recorded by the
run:

- every random value it draws, to pick an action and to fill it, is a
  decision, at the site in Bombadil that drew it;
- every new screen it captures is the event `{"machine_state_boundary":{}}`;
- every property it reports is an `antithesis_assert` event, passed or
  failed.

The terminal examples report no coverage. Bombadil has coverage only for the
JavaScript of a page; see
[bombadil-antithesis-browser](../bombadil-antithesis-browser/README.md).

## Why this image

The image takes the `bombadil` binary and the three Nix store directories it
links from Antithesis's `antithesishq/bombadil` image, pinned by digest, as
`bombadil-antithesis` does, and adds the programs under test: nano, btop,
bastet and TigerBeetle 0.17.9. The Dockerfile checks TigerBeetle and the five
specifications by their SHA-256. It is 245 MB.

TigerBeetle does its I/O with io_uring, which Docker's default seccomp profile
refuses, so the service sets `seccomp:unconfined`.

## Running it

The machine needs 2 GB, so any session of 2 vCPUs and 4 GB holds it.

```bash
cd examples/compose/bombadil-antithesis-terminal
docker compose build
machine sessions create bombadil --cpus 2 --mem 4G
machine disks build --compose . bombadil-antithesis-terminal
machine create examples --disk bombadil-antithesis-terminal --cpus 2 --mem 2048
machine run examples --until 'console~tetris exited' --within 10m
```

## What it shows

The console marks each example:

```text
app | === bombadil: cat, 20s
app | === bombadil: cat exited 0
app | === bombadil: nano, 20s
app | === bombadil: nano exited 1
app | === bombadil: tb, 20s
app | === bombadil: tb exited 0
app | === bombadil: btop, 20s
app | === bombadil: btop exited 0
app | === bombadil: tetris, 20s
app | === bombadil: tetris exited 0
```

`nano exited 1` is its violation of `hasStandardBindings`, a race between
Bombadil's sampling and nano's repaint, not a bug in nano, as the
[bombadil](../bombadil/README.md) example explains. Here it is also an event,
`failed hasStandardBindings`.

In our run, counted per example by the Bombadil process that made them:

| Example | Decisions | Sites | State boundaries | Assertions | Events |
|---|--:|--:|--:|---|--:|
| `cat` | 2,160 | 3 | 914 | 3 passed | 918 |
| `nano` | 3,232 | 5 | 1,295 | 1 passed, 1 failed | 1,298 |
| `tb` | 993 | 1 | 994 | 2 passed | 997 |
| `btop` | 1,711 | 7 | 681 | 2 passed | 684 |
| `tetris` | 2,300 | 3 | 1,063 | 1 passed | 1,065 |
| All five | 10,396 | 7 | 4,947 | 9 passed, 1 failed | 4,962 |

In every example, one site draws once for every state but the last:
`antithesis/bombadil+0xad6acc/55b40a213b3bd4f4`, Bombadil's pick of the next
action. Every other decision is a value for the action it picked. `tb` draws
nothing but the pick: its specification has one action, typing one fixed
command. The SDK reports a property only at its first pass and its first
failure, so each example has a few assertions among many state boundaries.

## Reading it

```bash
machine decisions examples                  # the totals, the seed and the rules
machine decisions examples sites            # where Bombadil draws
machine events examples                     # state boundaries and assertions
machine events examples --key antithesis_assert
machine output examples --source decisions  # every decision with its value
```

Each example is its own Bombadil process, and every decision and event
carries the `tgid` of the process that made it. Use
`machine -o jsonl events examples -n :` and the decisions output in JSON to
count them per example.
