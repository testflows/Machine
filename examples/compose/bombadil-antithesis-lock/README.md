# Bombadil and a lock, with libvoidstar

A page of our own with three buttons, tested by the dynamically linked Bombadil
in Antithesis's `antithesishq/bombadil` image, which carries Chromium and loads
`/usr/lib/libvoidstar.so`. Bombadil checks it with its default properties for
60 seconds.

The page is a lock. It unlocks when A, B and C are pressed in that order, and
any other press starts over:

```js
let step = 0;
function press(button) {
  if (button === "A" && step === 0) {
    step = 1;
  } else if (button === "B" && step === 1) {
    step = 2;
  } else if (button === "C" && step === 2) {
    console.error("unlocked");
    step = 0;
  } else {
    step = 0;
  }
}
```

Each branch of the `if`, taken for the first time, is a new edge of the
coverage module `bombadil.tsv`, and the deeper branches are taken only after
the right presses. So the new edges of a run show how far into the lock
Bombadil got. The unlocking writes to the console, so `noConsoleErrors` fails
when Bombadil finds it.

## The services

- `web` serves `index.html` with Python's `http.server`. Bombadil instruments a
  page's scripts as it intercepts their responses, so the page must be served
  over HTTP: a `file://` page reports no coverage.
- `app` runs `run.sh`, which waits for the page and runs
  `bombadil browser test --headless --no-sandbox` against
  `http://web:8000/index.html`. Bombadil's log and trace are output files of
  the run, under `/output/keep/app/bombadil`.

The `antithesishq/bombadil` image is 4 GB, pinned by digest.

## Session size

Chromium needs memory. The machine is given 3 GB, so a session of 2 vCPUs and
4 GB, the largest on the Free plan, holds one such machine at a time.

## Running it

```bash
cd examples/compose/bombadil-antithesis-lock
docker compose build
machine sessions create bombadil --cpus 2 --mem 4G
machine disks build --compose . bombadil-antithesis-lock
machine create lock --disk bombadil-antithesis-lock --cpus 2 --mem 3072
machine run lock --until 'console~lock exited' --within 10m
```

## Following the new edges

`--until coverage=+1` runs until the next new edge and stops there, so the run
can be followed one new edge at a time:

```bash
machine create lock --disk bombadil-antithesis-lock --cpus 2 --mem 3072
machine run lock --until coverage=+1 --within 10m
machine coverage lock                       # the module bombadil.tsv and its edges hit
machine output lock --source coverage       # each new edge, at the entry it came
machine events lock --outcome failed        # noConsoleErrors, once the lock is open
```

A point `coverage:N` is the Nth new edge of the run. `machine fork lock --at
coverage:N` starts a branch there, and `machine decisions <branch> seed N`
gives the branch's decision sites new default streams of random values, so
Bombadil explores on from that point with other choices.

## What it shows

In our run, Bombadil took 201 actions in its 60 seconds and opened the lock six
times, the first time at its 52nd action. The run reached 14 new edges:

- the first A at step 0 was edge 3, after the first action;
- the first B at step 1 was edge 8, after the eighth;
- the first opening was edge 11, after the 52nd.

The other edges came from wrong presses. Bombadil numbers an edge by the block
the script left and the block it entered, so the same branch reached from a
different place is a new edge too.

On this page, the pick of the next action also picks the button: Bombadil
splits the click's share of the range among the three buttons. After a click,
a pick below 0.300 presses C, below 0.601 B, and below 0.901 A.

Branches with new seeds from `coverage:8`, where the lock is at step 2, did not
open it sooner than branches from the beginning: any wrong press starts the
lock over. Choosing the next press does. Stop at the next pick and answer it
with a click on C, and the lock opens in one action:

```bash
machine fork lock --at coverage:8 --name open
machine catch lock/open add random antithesis/bombadil+0xad6acc/5473517a0bc6e308
machine run lock/open
machine decisions lock/open add random antithesis/bombadil+0xad6acc/5473517a0bc6e308 \
    --values 2767011611056432640
machine catch lock/open delete 1
machine run lock/open --until coverage=+1
```

## A longer code

`index.html` is the page for the code `ABC`. `lock.py` writes the page for any
code of A, B and C, with a branch of its own for each letter, and the code is
a build argument:

```bash
CODE=BCAACBBACABC docker compose build
CODE=BCAACBBACABC machine disks build --compose . bombadil-antithesis-lock-12
machine create lock12 --disk bombadil-antithesis-lock-12 --cpus 2 --mem 3072
```

Twelve letters are 3^12 = 531,441 ways to press twelve buttons, and with
Bombadil's weights about 1 in 1.9 million: Bombadil alone would need about
2.4 million actions on average to open it.

The code can be found one letter at a time instead. Stop the run at
Bombadil's first pick with a catchpoint, fork three branches from the entry
where it stopped, one for each button, and answer each one's pick with that
button. A branch keeps the catchpoint, so each stops at its next pick. The two
wrong presses reach the same new edges and the right one different ones: the
branch with the odd edges is where to search the next letter from. In our run,
36 one-action branches found `BCAACBBACABC`, and the last one failed
`noConsoleErrors` with `unlocked`.

`search.py` does the search with the `machine` command. It is not given the
code; it knows the three buttons and which pick values press them. Set
`MACHINE` to the command to run, such as `machine -s bombadil`:

```bash
python3 search.py lock12
```

```text
letter 1: B, new edges [33428]
letter 2: C, new edges [21386, 51912]
...
letter 12: C, new edges [4744, 6474, 63627]
code: BCAACBBACABC
```

`odds.py` computes how many actions Bombadil needs on average to open a lock
on its own, from its action weights on this page: about 50 for `ABC`, and
about 2.4 million for `BCAACBBACABC`.

```bash
python3 odds.py BCAACBBACABC
```

```bash
machine run lock12 --until tasks --within 60s
machine catch lock12 add random antithesis/bombadil+0xad6acc/5473517a0bc6e308
machine run lock12 --within 60s       # stops at the first pick
machine stop lock12
machine state lock12                  # the entry it stopped at, such as 103928
machine fork lock12 --at '#103928' --name 1c
machine decisions lock12/1c add random antithesis/bombadil+0xad6acc/5473517a0bc6e308 \
    --values 2767011611056432640      # 0.15: C; 0.45: B; 0.75: A
machine run lock12/1c --within 30s
machine output lock12/1c --source coverage
```
