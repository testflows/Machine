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

# Bombadil's nano example, with the dynamically linked Bombadil that loads
# libvoidstar.so. Bombadil's release download is statically linked and loads
# no library; the dynamically linked build is the one in Antithesis's image,
# pinned here by digest. This image takes that binary and the three Nix store
# directories it links: glibc, gcc's runtime libraries and libgcc.
ARG BOMBADIL_IMAGE=antithesishq/bombadil@sha256:daa04aafb866caa325a5485cf7297dc201cc410211a209d552349770c66c9a6a
ARG BOMBADIL_STORE=/nix/store/ii9fkhfwc1ac6ws0phz4sl5hnsgg5ckq-bombadil-0.8.0
ARG GLIBC_STORE=/nix/store/0d8g8n0a11v6f5m2h416ajyxmnkwc3md-glibc-2.42-67
ARG GCC_LIB_STORE=/nix/store/r48746qznwqxxl9qzd8f08ny8mg1dg2y-gcc-15.3.0-lib
ARG LIBGCC_STORE=/nix/store/cjgm8gv32xdrjgzbgc0zk2fypiys9ylf-gcc-15.3.0-libgcc
# The nano example's specification, from the same release, checked by SHA-256.
ARG NANO_SPEC_URL=https://raw.githubusercontent.com/antithesishq/bombadil/v0.8.0/examples/nano.ts
ARG NANO_SPEC_SHA256=1c8c7228030e3283ffb3e5c313d3c0d472f8b30afb525b5190fd57ad950bcd9a

FROM ${BOMBADIL_IMAGE} AS bombadil

FROM ubuntu:24.04
ARG BOMBADIL_STORE
ARG GLIBC_STORE
ARG GCC_LIB_STORE
ARG LIBGCC_STORE
ARG NANO_SPEC_URL
ARG NANO_SPEC_SHA256
RUN apt-get update \
 && apt-get install -y --no-install-recommends nano curl ca-certificates \
 && mkdir /bombadil \
 && curl -fsSL -o /bombadil/nano.ts "${NANO_SPEC_URL}" \
 && echo "${NANO_SPEC_SHA256}  /bombadil/nano.ts" | sha256sum -c - \
 && apt-get purge -y curl ca-certificates && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/*
COPY --from=bombadil ${GLIBC_STORE} ${GLIBC_STORE}
COPY --from=bombadil ${GCC_LIB_STORE} ${GCC_LIB_STORE}
COPY --from=bombadil ${LIBGCC_STORE} ${LIBGCC_STORE}
COPY --from=bombadil ${BOMBADIL_STORE}/bin/bombadil /usr/local/bin/bombadil
COPY run.sh /bombadil/run.sh
ENTRYPOINT ["/bin/sh", "/bombadil/run.sh"]
