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


# Bombadil, run against the lock page from Antithesis's own Bombadil image, which
# carries Chromium and the dynamically linked Bombadil.
FROM antithesishq/bombadil@sha256:daa04aafb866caa325a5485cf7297dc201cc410211a209d552349770c66c9a6a
COPY run.sh /bombadil/run.sh
ENTRYPOINT ["/bin/bash", "/bombadil/run.sh"]
