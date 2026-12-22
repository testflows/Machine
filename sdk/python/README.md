# TestFlows Machine Python SDK

## Introduction

[TestFlows Machine] is a deterministic execution environment: record a run,
replay it exactly, and branch it from any point. The Python SDK does from
Python what the `machine` command does, so a test, a CI job or an exploration
program drives runs, branches and replays directly.

## Documentation

You can find the Python SDK's documentation at
https://testflows.com/docs/machine/#python-sdk.

## Supported environment

* Linux x86_64 or arm64, or macOS on Apple Silicon
* [Python 3] >= 3.11
* [TestFlows Machine client] 20261216-0108 or later, which installs the Python SDK Core

## Installation

The SDK depends on the Python SDK Core, a proprietary compiled
module licensed under the [Client EULA]. The Python SDK Core is not on PyPI and is
not part of this repository. It is installed with the [TestFlows Machine
client], so install the client first:

```bash
$ curl https://testflows.com/machine/install -fsS | bash
```

Then install the SDK using [pip3]

```bash
$ pip3 install testflows.machine
```

or from sources

```bash
$ git clone https://github.com/testflows/Machine.git
$ cd Machine/sdk/python
$ ./package && ./install
```

## Signing in

The SDK signs in with the API key in `TESTFLOWS_MACHINE_API_KEY`, for
automation and CI, or with the login the `machine login` command stored.

## Hello Machine

Save a program as `hello.py`:

```python
print("hello, world")
```

Then build a disk that runs it, boot a run from the disk in a new session, and
print what the machine printed:

```python
import testflows.machine.v1 as machine

client = machine.Client()
if "hello" not in {disk.name for disk in client.disks()}:
    client.disks.build(
        "hello", from_="python:3.12-slim", add=["hello.py"], command=["python", "hello.py"]
    )

with client.sessions.create(cpus=1) as session:
    client.sessions.use(session)
    with client.create(disk="hello") as run:
        run.run(until="console~hello, world", timeout=300)
        for line in run.output(lines=-5):
            print(line)
```

A run moves only when you drive it, and `until` names where to stop: here,
once the console shows `hello, world`. Leaving a `with` block deletes what it
created, so the session never outlives the program. You build a disk once and
create as many runs from it as you like.

More scripts are in [examples](https://github.com/testflows/Machine/tree/main/sdk/python/examples).

## Unpublished branches

Use `run.fork(at="^booted", unpublished=True)` or
`run.go("^booted", unpublished=True)` to explore from a checkpoint named
`booted`. A branch kept only in its session is lost when the session ends.

Call `branch.publish()` to keep a branch and its unpublished ancestors. It
returns once shared storage has the data, also for a running branch. If the
push is deferred, it raises `Conflict`: stop the branch and its running
ancestors, then call `branch.publish()` again. To go on exploring while it
publishes, use `branch.publish(wait=False)` and call `operation.wait()`
before the session ends.

## Commands as one request

Each call waits a round trip to the session. Use `run.commands()` to build a
rewind, input and a run, and `execute()` to send them as one request:

```python
trial = run.commands().rewind("^booted").send("attack").run(within="20ms")
for _ in range(100):
    done = trial.execute()
    rewound, sent, ran = done
    if not done.ok:
        print(done.error)
        break
```

Building the commands does nothing, so one sequence can be executed many
times. Each command runs only once the one before it succeeded. A command
that fails stops the sequence and leaves the machine where it is, so the run
that failed can be inspected. `execute` returns each command's step, with
its `result` or its `error`. Commands that cannot go as one request run one
after another, with the same result.

## Several branches at one point

Use `run.forks(8, at="^booted")` to fork eight branches at a checkpoint named
`booted` in one request. They are named `booted-1` to `booted-8`, or after
`name` when it is given, and returned in order. `forks` takes the options of
`fork`.

## Ancestors from shared storage

A branch reads the runs it was forked from. A session that does not hold
them downloads them before the branch starts, which takes long for a branch
of a deep tree. Use `run.fork(parents="remote")` to read them from shared
storage instead: the session downloads the run alone, and the branch reads
what it needs from the others. `run.start(parents="remote")` does the same
for a run that already exists.

## Want to know more?

Find more information about [TestFlows Machine] at https://testflows.com/machine.

## License

The SDK is licensed under the Apache License 2.0. The Python SDK Core it depends on is
proprietary and is not part of the SDK. It is licensed under the [Client EULA],
which is part of the TestFlows Machine [Terms of Service].

TestFlows is a registered trademark of Katteli Inc. in the United States.
The [Trademark Policy] says how the TestFlows name and logo may be used.

[TestFlows Machine]: https://testflows.com/machine
[TestFlows Machine client]: https://testflows.com/machine/download/
[Client EULA]: https://testflows.com/machine/legal/client-eula/
[Terms of Service]: https://testflows.com/machine/legal/terms-of-service/
[Trademark Policy]: https://testflows.com/legal/trademark-policy/
[pip3]: https://github.com/pypa/pip
[Python 3]: https://www.python.org/
