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

# TestFlows Machine Examples

Programs and Compose projects to run on [TestFlows Machine](https://testflows.com/machine/).

## Getting started

```bash
git clone https://github.com/testflows/Machine.git
cd Machine/examples
```

## NetHack

[Play NetHack](nethack/) through a terminal or let one AI agent explore
several branches of a game. [Watch the first ascension](nethack/ascension/)
offline, inspect the winning commands or [run the harness](nethack/HARNESS.md#quick-start).

## Programs

The programs are small and written to be run many times. Most hold a
concurrency bug with a known shape, and what they print depends on how their
threads interleaved, which is the thing a machine decides, records and can
replay. The two in `stress/` hold no bug at all: they drive the kernel hard
enough that a replay either matches or does not. So do `hello-world` and
`cpuid`, which only print what the machine shows a program.

| Example | What it does | The bug |
|---|---|---|
| [hello/hello-world.c](hello/hello-world.c) | Prints a greeting and the kernel it runs on | None. The smallest disk that boots and runs a program |
| [hello-random](hello-random/README.md) | Prints a greeting, the date and 256 bytes read from `/dev/random` | None. A replay prints the same random bytes and reaches the same state. Its disk is built from `ubuntu:24.04`, not from the examples image |
| [cpuid/cpuid.c](cpuid/cpuid.c) | Reads the hypervisor bit, the hypervisor vendor and the processor brand with the CPUID instruction, and prints each as the bytes returned | None. Shows what the machine tells a program about the processor it runs on |
| [races/data-race.c](races/data-race.c) | N threads increment one shared counter with no lock | Lost update. The read-add-write is three steps and another thread lands between two of them, so the total comes out short |
| [starvation/timeout-starve.c](starvation/timeout-starve.c) | Main arms a timeout and waits; the worker must publish before it fires | The worker is starved for the whole wait and the timeout expires with nothing published. It is the ONLY runnable thread while main sleeps, so no pick-next policy finds this |
| [starvation/pipe-wakeup.c](starvation/pipe-wakeup.c) | A reader blocks on a pipe, main writes one byte then waits | The reader is starved after becoming runnable and misses the timeout. Both threads are runnable after the write, so a scheduler can pick the reader |
| [starvation/futex-wakeup.c](starvation/futex-wakeup.c) | A waiter blocks on a locked mutex, main unlocks then waits | The waiter is starved after the unlock. Same shape as pipe-wakeup with a futex instead of a pipe |
| [starvation/narrow-window.c](starvation/narrow-window.c) | A producer raises a flag for a few iterations, then lowers it for a long gap | The consumer is starved through every window and never sees the flag up. Needs frequent short delays, not long ones |
| [starvation/missed-wakeup.c](starvation/missed-wakeup.c) | A waiter checks a predicate, then waits on it, with no loop around the check | Missed wakeup. Held between the check and the wait, the signaler signals into nobody and the waiter sleeps through it. The timeout expires with the predicate already true |
| [starvation/lease.c](starvation/lease.c) | Main waits on a lease long enough for the worker's fixed work | The lease expires before the worker publishes. Nobody is starved: virtual time jumps while the work is still running, so the timer fires early |
| [stress/memstress.c](stress/memstress.c) | Allocates close to the VM's memory limit across threads, with madvise, fork/COW and fault cycles | Not a bug of its own. It drives the kernel's memory management hard, which is the work a replay has to reproduce exactly |
| [stress/memswapstress.c](stress/memswapstress.c) | Allocates 150% of RAM against a swap file, forcing swap-out, swap-in and swap cache | Not a bug of its own. Same purpose one layer down, through swap |

## Run one from the image

Every program is in one image, `testflows/machine-examples`, at
`/examples/<name>`. `disks build` reads the image from the local Docker, so pull
it first. A machine is x86_64, so ask for `linux/amd64` even on an ARM computer:

```bash
docker pull --platform linux/amd64 testflows/machine-examples
```

Every example runs with the same five commands. Here they are for `data-race`,
eight threads incrementing the counter:

```bash
machine disks build --image testflows/machine-examples --entrypoint /examples/data-race data-race -- 8
machine create data-race --disk data-race --cpus 2
machine run data-race --until halted
machine output data-race | grep app-1
machine stop data-race
```

1. `disks build` builds a disk that runs the program. `--entrypoint` names it,
   and the words after `--` are its arguments.
2. `create` creates a run from the disk and waits for commands.
3. `run --until halted` drives the run until the program exits and the
   machine powers off.
4. `output` shows what the machine printed. The program's own lines start
   with `app-1`.
5. `stop` ends the machine, which holds its memory until it is stopped.

For another example, replace the name, the program's arguments and the options
of `create` with its row below. Each program's arguments and defaults are at
the top of its source.

| Example | Arguments after `--` | `create` options |
|---|---|---|
| hello-world | none | none |
| cpuid | none | none |
| data-race | `8`: threads | `--cpus 2` |
| timeout-starve | `200 20`: trials, timeout in ms | none |
| pipe-wakeup | `200 20`: trials, timeout in ms | none |
| futex-wakeup | `200 20`: trials, timeout in ms | none |
| narrow-window | `2000`: cycles | `--cpus 2`, so the consumer spins while the producer opens windows |
| missed-wakeup | `2000`: trials | none |
| lease | `50 200`: trials, lease in ms | none |
| memstress | `256 4 10`: MB, threads, iterations | `--mem 512` |
| memswapstress | `768 4 5`: MB, threads, iterations | `--mem 512`, less than the program allocates, so the kernel swaps |

## Build them yourself

`make` compiles every program static and x86_64, which is what a disk built
from a binary requires:

```bash
make            # every program, into bin/
make check      # and prove each one is static x86_64
make list       # what would be built
```

```bash
machine disks build --binary bin/data-race race -- 8
machine create --disk race
```

Or build the image itself, the same one `testflows/machine-examples` is:

```bash
docker build -t machine-examples .
machine disks build --image machine-examples --entrypoint /examples/data-race race -- 8
```

## Compose environments

`compose/` holds whole environments rather than programs: a docker compose
project that `machine disks build --compose` turns into a disk. The machine
runs the project with `--abort-on-container-exit`, so it ends when a service
exits.

| Environment | What it does | What it shows |
|---|---|---|
| [compose/two-services](compose/two-services/docker-compose.yml) | A busybox server and a client that fetches from it by service name | Services reach each other by name, over the network Docker gives the project, the same as on any host |
| [compose/clickhouse](compose/clickhouse/docker-compose.yml) | A ClickHouse® server and a client that queries it | A real database server in a machine. `config.xml` replaces the image's: IPv4 only, because the machine's kernel has no IPv6, and every background pool capped, because the defaults hang startup in a small VM without an error |
| [compose/postgres](compose/postgres/docker-compose.yml) | A PostgreSQL server and a client that runs `queries.sql` against it | Queries that run and end the machine. The client waits for a healthcheck over TCP, because the image first starts a temporary server on its socket alone, and `ON_ERROR_STOP` makes a failed query the machine's exit code |
| [compose/jepsen-etcd](compose/jepsen-etcd/README.md) | A Jepsen test of a three-node etcd cluster: a compare-and-set register checked for linearizability under random partitions | A distributed systems test framework in a machine. The control node drives the nodes over SSH and partitions them with iptables, and the images carry etcd and the test's dependencies, because a machine reaches no network |
| [compose/juicefs](compose/juicefs/README.md) | JuiceFS on RustFS and Redis: a file written in appends and read back cold, which 1.3.1 corrupts | A known data corruption bug reproduced, replayed exactly, and checked against the release that fixed it. The client mounts the volume with FUSE, which needs `/dev/fuse` and `SYS_ADMIN` |
| [compose/bombadil](compose/bombadil/README.md) | Antithesis's Bombadil terminal examples, cat, nano, the TigerBeetle REPL against a one-replica cluster, btop and a tetris, each driven with random input and checked against its TypeScript properties | A property-based tester's runs replayed exactly, and each violation a place in the run to fork at. TigerBeetle does its I/O with io_uring, which Docker's default seccomp profile refuses, so the service sets `seccomp:unconfined` |
| [compose/bombadil-antithesis](compose/bombadil-antithesis/README.md) | Bombadil's nano example, run by the dynamically linked Bombadil from Antithesis's image | An unmodified Antithesis SDK program finds `/usr/lib/libvoidstar.so` and `ANTITHESIS_OUTPUT_DIR` in a machine, as it does in Antithesis, and says `libvoidstar dlopen successful!` |
| [compose/bombadil-antithesis-terminal](compose/bombadil-antithesis-terminal/README.md) | The five terminal examples of compose/bombadil, run by the Bombadil that loads libvoidstar | Every random value Bombadil draws is a decision the run records at a site, and every state and property an event. The specifications are checked by SHA-256 |
| [compose/bombadil-antithesis-browser](compose/bombadil-antithesis-browser/README.md) | Bombadil's console-error test page, served by a web service and tested by Bombadil in Chromium | Decisions, events and coverage together, and a branch steered by answering two of Bombadil's decisions. Coverage needs the page served over HTTP, and the machine needs 3 GB for Chromium |
| [compose/bombadil-antithesis-lock](compose/bombadil-antithesis-lock/README.md) | A lock page of our own with three buttons that opens on A, B and C in that order, tested by Bombadil in Chromium | Coverage that shows how deep a run got: each step into the lock is a new edge, and `--until coverage=+1` follows the run from one to the next |
| [compose/clickhouse-cas](compose/clickhouse-cas/README.md) | Three ClickHouse® replicas on a content-addressed (CAS) disk in RustFS, with ZooKeeper and Keeper, and a script that shows a CAS table's blobs, their sizes, deduplication and garbage collection | The servers keep running after they start, for you to query, rather than a program that runs and exits. `all_services_ready` prints a line to run until and checkpoint at. A file cache larger than the machine's disk stops the server, so its size is capped |
| [compose/clickhouse-regression](compose/clickhouse-regression/README.md) | Altinity's ClickHouse regression suite, which brings up its own Compose project inside the machine | A test suite that drives Docker Compose itself. The runner binds the machine's Docker socket, the sources sit at one path both sides of it agree on, and `scale: 0` carries the images the suite starts but no service here names |

```
machine disks build --compose compose/clickhouse ch
machine create --disk ch
```

Each project is also runnable on the host, which is how to fix one without
waiting for a boot:

```
cd compose/clickhouse && docker compose up --abort-on-container-exit
```

## Debugging a database

[debug/](debug/README.md) has two database servers to debug in a machine,
each as it ships and with its debug information:
[ClickHouse](debug/clickhouse/README.md) and
[PostgreSQL](debug/postgresql/README.md). Machine's own debugger stops
a query's thread from outside the machine, prints its arguments and watches
its variables, and GDB in the image attaches from inside. The run records
every stop, so a rewind returns to it.

The images are on Docker Hub as tags of `testflows/machine-examples`, by name
and version:

```bash
docker pull --platform linux/amd64 testflows/machine-examples:postgresql-debug-17.11
machine disks build --image testflows/machine-examples:postgresql-debug-17.11 postgresql-debug
```

## Learn more

- **Website:** [testflows.com/machine](https://testflows.com/machine/)
- **Documentation:** [testflows.com/docs/machine](https://testflows.com/docs/machine/)
- **Download:** [testflows.com/machine/download](https://testflows.com/machine/download/)

## License

Apache 2.0; see [LICENSE](LICENSE).

ClickHouse is a registered trademark of ClickHouse, Inc. See [clickhouse.com](https://clickhouse.com).
