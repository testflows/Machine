# Bombadil in a browser, with libvoidstar

Bombadil's own `console-error` integration test page, tested by the
dynamically linked Bombadil in Antithesis's `antithesishq/bombadil` image,
which carries Chromium and loads `/usr/lib/libvoidstar.so`. The page has one
button, and its script writes `oh no you pressed too much` to the console on
the third click. Bombadil checks it with its default properties for 60
seconds, and `noConsoleErrors` fails.

This example has all three things Bombadil reports through the library:

- every random value it draws, to pick an action and to fill it, is a
  decision, at the site in Bombadil that drew it;
- every page it captures is the event `{"machine_state_boundary":{}}`, and
  every property it reports is an `antithesis_assert` event;
- every edge of the page's JavaScript new to Bombadil's map is a new edge of
  the coverage module `bombadil.tsv`.

## Coverage needs a served page with branches

Bombadil instruments a page's JavaScript as Chromium fetches it: it
intercepts each response through the DevTools protocol and rewrites the
scripts, files and inline scripts alike. Two things follow for any page tested
this way:

- The page must be served over HTTP. A `file://` page is never intercepted and
  reports no coverage. Here the `web` service serves it.
- Only code with branches has edges. Bombadil counts edges between branches,
  as AFL does, so a script with no `if` or loop reports none.

## The services

- `web` serves the page with Python's `http.server`. `Dockerfile.web` fetches
  it from Bombadil's v0.8.0 tag and checks it by its SHA-256.
- `app` runs `run.sh`, which waits for the page and runs
  `bombadil browser test --headless --no-sandbox` against
  `http://web:8000/index.html`. Bombadil's log and trace are output files of
  the run, under `/output/keep/app/bombadil`.

The `antithesishq/bombadil` image is 4 GB, pinned by digest.

## Session size

Chromium needs memory. The machine is given 3 GB, which takes 3.2 GB of the
session, so a session of 2 vCPUs and 4 GB, the largest on the Free plan, is
enough. It holds one such machine at a time: the steering below moves that
one machine from branch to branch with `machine go`.

## Running it

```bash
cd examples/compose/bombadil-antithesis-browser
docker compose build
machine sessions create bombadil --cpus 2 --mem 4G
machine disks build --compose . bombadil-antithesis-browser
machine create page --disk bombadil-antithesis-browser --cpus 2 --mem 3072
machine run page --until 'console~console-error exited' --within 10m
```

## What it shows

Bombadil finds the third click and exits 2 for the violation:

```text
app | === bombadil: console-error, 60s
app | === bombadil: console-error exited 2
```

In our run, the machine recorded 778 decisions, 281 events and 4 new edges:

```bash
machine decisions page          # the totals, the seed and the rules
machine decisions page sites    # where Bombadil draws
machine events page             # state boundaries and assertions
machine coverage page           # the module bombadil.tsv and its edges hit
machine output page --source coverage
```

Bombadil draws at three sites. `antithesis/bombadil+0xad6acc/5473517a0bc6e308`
draws once for every action, 274 times: it is the pick of the next action. The
other two draw once for every click, 252 times each. A reload or a wait draws
nothing more.

Every default property passes at the first page, and `noConsoleErrors` fails
at `events:10`, after the third click. Each new edge arrives with a state
boundary, since Bombadil reads the page's edge map when it captures a state.
The first four actions reach the four edges, and the other 270 reach none.

## Steering it

The pick is a value between 0 and 1, which Bombadil walks along the weights of
its actions. On this page, with Bombadil's default weights, a pick below 0.901
is a click, below 0.991 a reload, and above that a wait. The first three picks
of the run are 0.725, 0.753 and 0.677: three clicks.

`machine go` branches at a point and moves the machine onto the branch. Branch
at the first state boundary, and answer the third and fourth picks with a
reload and a wait:

```bash
machine go page events:2 --name steered
machine decisions steered add random antithesis/bombadil+0xad6acc/5473517a0bc6e308 \
    --after 2 --values 17524406870024073216,18354510353341003776
machine run steered --until 'console~console-error exited' --within 10m
```

Then branch at the same point again, with no rule, to compare. The rule was
added after `events:2`, so the new branch does not have it:

```bash
machine go steered events:2 --name again
machine run again --until 'console~console-error exited' --within 10m
```

Bombadil's log, `/output/keep/app/bombadil/console-error.log`, says what each
branch did. `again` clicks three times and fails at `events:10`, as the run
did. `steered` clicks twice, reloads, waits, and clicks three more times,
because the reload set the page's count back to 0. It fails at `events:14`:

```text
00:00.000 Clicking <button> (x: 24.5, y: 27.5, content: "A")
00:01.108 Clicking <button> (x: 24.5, y: 27.5, content: "A")
00:01.366 Reloading page
00:01.857 Waiting
00:01.954 Clicking <button> (x: 24.5, y: 27.5, content: "A")
00:02.176 Clicking <button> (x: 24.5, y: 27.5, content: "A")
00:02.321 Clicking <button> (x: 24.5, y: 27.5, content: "A")
noConsoleErrors was violated:
```

After the rule, `steered` takes 0.639, 0.100 and 0.813, the run's fifth, sixth
and seventh picks. A rule takes the place of the decisions it answers, so it
changes nothing else.
