#!/bin/bash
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

# Runs Bombadil's console-error integration test page, served by the web
# service, with Bombadil's default specification, headless, for the time
# limit the command gives.
limit="${1:-60s}"
url="http://web:8000/index.html"
out="${MACHINE_OUTPUT_DIR:-/tmp}/bombadil"
mkdir -p "$out"
until (exec 3<>/dev/tcp/web/8000) 2>/dev/null; do sleep 0.2; done
echo "=== bombadil: console-error, $limit"
bombadil browser test --headless --no-sandbox \
  --time-limit "$limit" \
  --output-path "$out/console-error.bin" --output-path-overwrite \
  "$url" > "$out/console-error.log" 2>&1
echo "=== bombadil: console-error exited $?"
