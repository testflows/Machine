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

# Run Bombadil's nano example and show what it finds of Antithesis: the
# library it loaded and the variable it reads. The argument is the time limit.
limit="${1:-30s}"
out="${MACHINE_OUTPUT_DIR:-/tmp}/bombadil"
mkdir -p "$out"

# Bombadil loads libvoidstar.so when it starts and, with ANTITHESIS_OUTPUT_DIR
# set, says whether it could.
bombadil --version 2>&1 | sed 's/^/=== bombadil: /'

bombadil terminal test \
  --specification /bombadil/nano.ts \
  --time-limit "$limit" \
  --output-path "$out/nano.bin" --output-path-overwrite \
  nano > "$out/nano.screen.log" 2>&1 &
pid=$!

# Bombadil opens the library when it starts.
sleep 5
echo "=== bombadil: ANTITHESIS_OUTPUT_DIR=$(tr '\0' '\n' < /proc/$pid/environ | sed -n 's/^ANTITHESIS_OUTPUT_DIR=//p')"
echo "=== bombadil: loaded $(grep -o '/[^ ]*libvoidstar[^ ]*' /proc/$pid/maps | sort -u)"

wait $pid
echo "=== bombadil: nano exited $?"
