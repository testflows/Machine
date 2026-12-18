#!/bin/sh
# Copyright 2026 Katteli Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

# The basics of a CAS disk, from any of the three servers:
#   machine put <run> scripts/basics.sh /tmp/basics.sh --container clickhouse1
#   machine exec <run> run --container clickhouse1 -- sh /tmp/basics.sh
#
# A replicated table on cas_policy, an insert, the objects it made in RustFS
# and their sizes, the same rows inserted again, a merge, then the table
# dropped and its blobs collected. Each step prints what it checks.
set -e

TABLE=${TABLE:-cas_basics}
ROWS=${ROWS:-100000}
CLUSTER=replicated_cluster
POOL="s3('http://minio:9000/warehouse/cas/data/shared/**', 'admin', 'password', 'One')"

q() { clickhouse client --format PrettyCompactMonoBlock -q "$1"; }
step() { printf '\n== %s\n' "$*"; }

# Objects in the pool by kind: blobs hold part data, one per distinct part;
# manifests and ns hold each server's refs; gc holds each server's GC root.
objects() {
    q "SELECT multiIf(_path LIKE '%/blobs/%', 'blobs',
                      _path LIKE '%/manifests/%', 'manifests',
                      _path LIKE '%/cas/ns/%', 'ns',
                      _path LIKE '%/gc/%', 'gc', 'other') AS kind,
              count() AS objects, sum(_size) AS bytes, formatReadableSize(bytes) AS size
       FROM $POOL GROUP BY kind ORDER BY kind"
}

blobs() {
    q "SELECT replaceRegexpOne(_path, '.*/blobs/', 'blobs/') AS blob, _size AS bytes
       FROM $POOL WHERE _path LIKE '%/blobs/%' ORDER BY blob"
}

# Rows and a checksum of every replica: they agree once replication is done.
replicas() {
    q "SYSTEM SYNC REPLICA ON CLUSTER $CLUSTER $TABLE" >/dev/null
    q "SELECT hostName() AS replica, count() AS rows, sum(cityHash64(*)) AS checksum
       FROM clusterAllReplicas($CLUSTER, default.$TABLE) GROUP BY replica ORDER BY replica"
}

parts() {
    q "SELECT hostName() AS replica, name, rows, bytes_on_disk, data_compressed_bytes AS compressed,
              data_uncompressed_bytes AS uncompressed, disk_name AS disk
       FROM clusterAllReplicas($CLUSTER, system.parts)
       WHERE database = 'default' AND table = '$TABLE' AND active ORDER BY replica, name"
}

step "cas_disk on every server"
q "SELECT hostName() AS server, name, type, object_storage_type, metadata_type, path
   FROM clusterAllReplicas($CLUSTER, system.disks) WHERE name = 'cas_disk' ORDER BY server"
q "SELECT server_root_id, hostname, state, lifecycle, is_leader, gc_fenced
   FROM system.cas_mounts ORDER BY server_root_id"

step "the pool before the table"
q "DROP TABLE IF EXISTS $TABLE ON CLUSTER $CLUSTER SYNC" >/dev/null
objects

step "create $TABLE on cas_policy, on the three replicas"
q "CREATE TABLE $TABLE ON CLUSTER $CLUSTER (id UInt64, s String)
   ENGINE = ReplicatedMergeTree('/clickhouse/tables/{shard}/$TABLE', '{replica}')
   ORDER BY id SETTINGS storage_policy = 'cas_policy'" >/dev/null
q "SELECT name, engine, storage_policy FROM system.tables WHERE name = '$TABLE'"

step "insert $ROWS rows on clickhouse1"
q "INSERT INTO $TABLE SELECT number, toString(number) FROM numbers($ROWS)"
replicas

step "parts: one part on each replica, on cas_disk"
parts

step "objects in RustFS: one blob for the three replicas' parts"
objects
blobs

step "sizes: the blob against the part"
q "SELECT (SELECT sum(_size) FROM $POOL WHERE _path LIKE '%/blobs/%') AS blob_bytes,
          (SELECT sum(data_compressed_bytes) FROM system.parts
           WHERE table = '$TABLE' AND active) AS part_compressed_bytes,
          (SELECT sum(bytes_on_disk) FROM system.parts
           WHERE table = '$TABLE' AND active) AS part_bytes_on_disk"

step "the same rows again, as a new part: no new blob"
q "INSERT INTO $TABLE SETTINGS insert_deduplicate = 0
   SELECT number, toString(number) FROM numbers($ROWS)"
replicas
q "SELECT count() AS active_parts FROM system.parts WHERE table = '$TABLE' AND active"
blobs
q "SELECT name, value FROM system.events
   WHERE name IN ('CASBlobPut', 'CASBlobBodyPutAvoided') ORDER BY name"

step "merge the two parts: a new blob; the old one stays while the outdated part holds it"
q "OPTIMIZE TABLE $TABLE ON CLUSTER $CLUSTER FINAL" >/dev/null
replicas
parts
blobs

step "fsck: what the pool holds and what refers to it"
clickhouse client --format Vertical -q "SYSTEM CAS FSCK 'cas_disk'" \
    | grep -E '^(disk|reachable|dangling|unreachable|pending_gc|awaiting_gc|unaccounted|physical_bytes|referenced_logical_bytes|distinct_blobs|total_blob_refs):'

step "drop $TABLE and collect its blobs"
q "DROP TABLE $TABLE ON CLUSTER $CLUSTER SYNC" >/dev/null
# A round condemns what nothing refers to and a later one deletes it, and
# only the server holding the GC lease collects: run rounds on all three.
for round in 1 2 3 4; do
    q "SYSTEM CAS GC RUN ON CLUSTER $CLUSTER 'cas_disk'" >/dev/null
    echo "round $round: $(clickhouse client -q "SELECT count() FROM $POOL WHERE _path LIKE '%/blobs/%'") blobs"
done
objects

step "fsck after GC"
clickhouse client --format Vertical -q "SYSTEM CAS FSCK 'cas_disk'" \
    | grep -E '^(disk|reachable|dangling|unreachable|pending_gc|awaiting_gc|unaccounted|physical_bytes|distinct_blobs):'

echo
echo CAS-BASICS-DONE
