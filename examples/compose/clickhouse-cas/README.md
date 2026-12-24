# clickhouse-cas

Three ClickHouse® servers sharing a content-addressed (CAS) disk on RustFS, in
a machine. The servers keep running after they start, so you can connect to
them and run your own queries. CAS is a disk with
`metadata_type cas` in Altinity's Antalya builds: a part's data is stored once
as a blob named by its content, and every replica's part refers to the same
blob, so three replicas store one copy and identical data is stored once.

| Service | What it runs |
|---|---|
| `minio` | [RustFS](https://rustfs.com), the S3 object store, under the name the configs use. Its healthcheck makes the `warehouse` bucket |
| `zookeeper1` | ZooKeeper, the servers' coordinator |
| `keeper1` | ClickHouse Keeper, for trying Keeper instead |
| `clickhouse1`, `clickhouse2`, `clickhouse3` | ClickHouse `26.8.39.20001.altinityantalya`, with `cas_disk` on `http://minio:9000/warehouse/cas/data/shared/` and `cas_policy` on it. Three replicas of one shard in `replicated_cluster` |
| `all_services_ready` | Waits for the others, prints each server's `cas_disk` and `CAS-READY`, and stays up |

What it does for a machine:

- Every service stays up. The machine runs the project with
  `--abort-on-container-exit`, so a service that exits stops all of them.
- The healthcheck of `minio` makes the bucket with `curl --aws-sigv4`, so no
  client service is needed for it.
- `zz_machine.xml` listens on IPv4 only, caps the background pools, as
  [compose/clickhouse](../clickhouse/docker-compose.yml) does, and caps
  `cache_for_s3` at 1Gi. `s3_cache.xml` asks for 10Gi, and the server exits
  with code 36 when a cache is larger than the disk under it.
- `zz_cas_s3_cache.xml` points `cas_disk` at the pool, and `interserver.xml`
  gives each replica the name the others fetch from.

## Run it

The machine has 2 vCPUs and 6G of memory, and needs a session of 8G or more.
From `examples/`, pull the images, build the disk, and run until the servers
are up:

```bash
docker pull --platform linux/amd64 altinity/clickhouse-server:26.8.39.20001.altinityantalya-alpine
docker pull --platform linux/amd64 rustfs/rustfs:1.0.0-beta.12
docker pull --platform linux/amd64 zookeeper:3.8.4
machine sessions create cas --cpus 1 --mem 8G
machine disks build --compose compose/clickhouse-cas clickhouse-cas --size 6144
machine create cas --disk clickhouse-cas --cpus 2 --mem 6144
machine run cas --until 'console~CAS-READY' --within 15m
machine checkpoint cas ready
```

`--size 6144` leaves room for what the servers and RustFS write; left out, the
disk is 3GB.

In our run the servers were up after 56 seconds of machine time and 1m54s of
real time:

```text
all_services_ready | clickhouse1: 26.8.39.20001.altinityantalya cas_disk CAS
all_services_ready | clickhouse2: 26.8.39.20001.altinityantalya cas_disk CAS
all_services_ready | clickhouse3: 26.8.39.20001.altinityantalya cas_disk CAS
all_services_ready | CAS-READY
```

A branch from `^ready` starts with the servers up, which saves the boot:

```bash
machine fork cas --at ^ready --name try-1
```

## Work with it

Run a query in a server, or a shell, by its service name:

```bash
machine exec cas run --container clickhouse1 -- clickhouse client -q "SELECT * FROM system.cas_mounts"
machine control cas
```

[scripts/basics.sh](scripts/basics.sh) walks through CAS. It is not on the
disk: put it into a server and run it there, so a change to it needs no new
disk:

```bash
machine put cas compose/clickhouse-cas/scripts/basics.sh /tmp/basics.sh --container clickhouse1
machine exec cas run --container clickhouse1 -- sh /tmp/basics.sh
```

Part of what it printed in our run:

```text
== parts: one part on each replica, on cas_disk
   ┌─replica─────┬─name──────┬───rows─┬─bytes_on_disk─┬─compressed─┬─uncompressed─┬─disk─────┐
1. │ clickhouse1 │ all_0_0_0 │ 100000 │        879638 │     872531 │      2088890 │ cas_disk │
2. │ clickhouse2 │ all_0_0_0 │ 100000 │        879638 │     872531 │      2088890 │ cas_disk │
3. │ clickhouse3 │ all_0_0_0 │ 100000 │        879638 │     872531 │      2088890 │ cas_disk │
   └─────────────┴───────────┴────────┴───────────────┴────────────┴──────────────┴──────────┘

== objects in RustFS: one blob for the three replicas' parts
   ┌─kind──────┬─objects─┬──bytes─┬─size───────┐
1. │ blobs     │       1 │ 872787 │ 852.33 KiB │
2. │ gc        │      14 │   3081 │ 3.01 KiB   │
3. │ manifests │       3 │  18995 │ 18.55 KiB  │
4. │ ns        │      15 │   2438 │ 2.38 KiB   │
5. │ other     │       2 │    674 │ 674.00 B   │
   └───────────┴─────────┴────────┴────────────┘
   ┌─blob────────────────────────────────────────────┬──bytes─┐
1. │ blobs/ch128/9a/9a4ee66b8b8307b9cc2050705079a7e9 │ 872787 │
   └─────────────────────────────────────────────────┴────────┘

== sizes: the blob against the part
   ┌─blob_bytes─┬─part_compressed_bytes─┬─part_bytes_on_disk─┐
1. │     872787 │                872531 │             879638 │
   └────────────┴───────────────────────┴────────────────────┘

== the same rows again, as a new part: no new blob
   ┌─replica─────┬───rows─┬────────────checksum─┐
1. │ clickhouse1 │ 200000 │ 2814667647227380416 │
2. │ clickhouse2 │ 200000 │ 2814667647227380416 │
3. │ clickhouse3 │ 200000 │ 2814667647227380416 │
   └─────────────┴────────┴─────────────────────┘
   ┌─active_parts─┐
1. │            2 │
   └──────────────┘
   ┌─blob────────────────────────────────────────────┬──bytes─┐
1. │ blobs/ch128/9a/9a4ee66b8b8307b9cc2050705079a7e9 │ 872787 │
   └─────────────────────────────────────────────────┴────────┘
   ┌─name──────────────────┬─value─┐
1. │ CASBlobBodyPutAvoided │     1 │
2. │ CASBlobPut            │     1 │
   └───────────────────────┴───────┘

== fsck: what the pool holds and what refers to it
disk:                            cas_disk
reachable:                       2
dangling:                        0
unreachable:                     0
pending_gc:                      0
awaiting_gc:                     0
unaccounted:                     0
physical_bytes:                  2008263 -- 2.01 million
referenced_logical_bytes:        8640846 -- 8.64 million
distinct_blobs:                  2
total_blob_refs:                 9

== drop cas_basics and collect its blobs
round 1: 0 blobs
round 2: 0 blobs
round 3: 0 blobs
round 4: 0 blobs
   ┌─kind──┬─objects─┬─bytes─┬─size─────┐
1. │ gc    │      19 │  4877 │ 4.76 KiB │
2. │ other │       2 │   227 │ 227.00 B │
   └───────┴─────────┴───────┴──────────┘
```

What the steps show:

- One blob for three replicas. Each replica has the part, and RustFS has one
  object under `blobs/` for it. What is per server is small: a manifest under
  `manifests/cas-clickhouseN/`, its refs under `ns/` and its GC root under
  `gc/`.
- The blob is the part's compressed data: its size is the part's
  `data_compressed_bytes` and a little more, and `bytes_on_disk` adds the
  part's small files, which CAS keeps in the manifests.
- The same rows inserted again, with `insert_deduplicate = 0` so ClickHouse
  makes a second part, make no new blob. `CASBlobBodyPutAvoided` counts the
  upload skipped.
- A merge makes a part with new content and so a new blob. The old blob stays
  reachable while the outdated parts hold it.
- `SYSTEM CAS FSCK` counts the blobs and the references to them.
  `referenced_logical_bytes` against `physical_bytes` is what sharing saves.
- After `DROP TABLE`, `SYSTEM CAS GC RUN` deletes the blobs. A round condemns
  what nothing refers to and a later one deletes it, and only the server that
  holds the GC lease collects, so the script runs rounds on every server.

The pool itself, from any server:

```sql
SELECT _path, _size
FROM s3('http://minio:9000/warehouse/cas/**', 'admin', 'password', 'One')
ORDER BY _path;
```

The server logs are at trace level in `/var/log/clickhouse-server/log.log` of
each server, and not on the console.

## Faults and restarts

The machine runs the project with `--abort-on-container-exit`, and a
`restart:` policy does not change that: a container killed with `docker kill`
stops every service. Use `machine containers` instead. It stops, kills or
crashes one container and starts it again while the others keep running:

```bash
machine containers cas kill clickhouse1 --restart 0     # SIGKILL, back at once
machine containers cas crash minio --restart 5s         # a power cut, back in 5 s
machine containers cas pause clickhouse2                # frozen until resume
```

A container started again has a new network namespace: the packets a
`machine net` fault was holding or delaying for it are gone. To restart only
the server and keep them, kill the server inside its container. The services
set `CLICKHOUSE_WATCHDOG_RESTART=1`, so the watchdog starts it again:

```bash
machine exec cas run --container clickhouse1 -- \
    sh -c 'kill -9 $(pgrep -P $(pgrep -o -x ClickHouseWatch))'
```

The server is the child of the watchdog, the oldest `ClickHouseWatch`. A name
alone does not single it out: `clickhouse client` has the same name, and a
server the watchdog restarted is named `ClickHouseWatch` too.

The server takes about a minute to come back: before it claims the pool again,
it waits for the mount lease of the server that was killed to run out.

Breakpoints write into the server's code, which the server checks against a
checksum when it starts. `zz_machine.xml` sets `skip_binary_checksum_checks`,
so a server restarted with breakpoints set still starts.

## Locally

The project runs on the host too, which is the quick way to change it:

```bash
cd compose/clickhouse-cas
docker compose up -d --wait
docker compose exec -T clickhouse1 sh < scripts/basics.sh
docker compose down -v
```

ClickHouse is a registered trademark of ClickHouse, Inc. See [clickhouse.com](https://clickhouse.com).
