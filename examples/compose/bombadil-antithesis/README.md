# Bombadil as it runs in Antithesis

[Bombadil](https://github.com/antithesishq/bombadil) is a property-based
tester for web and terminal UIs, built with the Antithesis SDK. In Antithesis,
it finds `/usr/lib/libvoidstar.so`, the library the Antithesis SDK calls, and
the variable `ANTITHESIS_OUTPUT_DIR`. This example runs Bombadil's nano
example in a machine, where the unmodified Bombadil finds both, as it does in
Antithesis.

Every machine serves the Machine SDK at `/usr/lib/libvoidstar.so` in every
container, whatever the image has at that path, and sets
`ANTITHESIS_OUTPUT_DIR` in each service of a disk built with `machine disks
build`. The Machine SDK is compatible with the Antithesis SDK, so a program
built with it needs no change to find them.

## Why this image

Bombadil's release download is statically linked, and a statically linked
program loads no library: in a machine, as in Antithesis, it runs as it would
on a laptop. The dynamically linked build is the one in Antithesis's
`antithesishq/bombadil` image. That image carries Chromium and is 4 GB, so
this image takes from it only the `bombadil` binary and the three Nix store
directories the binary links, glibc, gcc's runtime libraries and libgcc, and
adds nano. It is 211 MB. The Dockerfile pins Antithesis's image by digest and
checks the nano specification by its SHA-256.

## Running it

```bash
cd examples/compose/bombadil-antithesis
docker compose build
machine sessions create bombadil --cpus 2 --mem 4G
machine disks build --compose . bombadil-antithesis
machine create bombadil --disk bombadil-antithesis --cpus 2 --mem 2048
machine run bombadil --until 'console~nano exited' --within 10m
```

## What it shows

The console says what Bombadil found. In our run:

```text
app | === bombadil: libvoidstar dlopen successful!
app | === bombadil: bombadil 0.8.0
app | === bombadil: ANTITHESIS_OUTPUT_DIR=/.machine/output/drop
app | === bombadil: loaded /usr/lib/libvoidstar.so
app | === bombadil: nano exited 1
```

The first line is Bombadil's own. With `ANTITHESIS_OUTPUT_DIR` set, Bombadil
opens `/usr/lib/libvoidstar.so` when it starts and says whether it could:
`libvoidstar dlopen successful!` when the library is there with the calls
Bombadil needs, `libvoidstar dlopen failed` when it is not. The next two
lines are the example's: the variable Bombadil reads, and the library it
mapped. With the variable set, Bombadil also marks a state boundary at every
change of the screen, as it does in Antithesis.

`nano exited 1` is the nano example's result: it reports violations of its
property about nano's key bindings, which are not bugs in nano, as the
[bombadil](../bombadil/README.md) example explains.

The example's screen log and Bombadil's trace are output files of the run,
under `/output/keep/app/bombadil`:

```bash
machine output bombadil sources
```

## The log

[bombadil-antithesis.log](bombadil-antithesis.log) is the complete console of
one run, from `machine output bombadil --source console -n : --wide`: every
line, with the entries that printed it. The run took 34.4 seconds of machine
time and had 290,237 entries.
