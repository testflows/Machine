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

# NetHack 3.6.7 with the driver: the game under the driver's terminal,
# mirrored to ttyS1, and tasks played inside the machine from ttyS2.
#
# Build from the NetHack directory, then the disk:
#
#   docker build -f disk/Dockerfile -t testflows/examples-nethack-driver:1 .
#   machine disks build --compose disk nethack-driver

FROM testflows/machine-examples-nethack:3.6.7

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-pyte python3-pip \
 && pip install --no-cache-dir --break-system-packages msgspec==0.23.0 \
 && apt-get purge -y python3-pip && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/*

COPY actions/__init__.py actions/library.py actions/screen.py actions/choose.py \
     actions/tasks.py actions/strategy.py /opt/driver/actions/
COPY disk/driver.py /opt/driver/driver.py

ENTRYPOINT ["python3", "/opt/driver/driver.py"]
