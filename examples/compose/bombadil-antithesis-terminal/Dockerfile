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

# The five terminal examples of examples/compose/bombadil, run by the
# dynamically linked Bombadil from Antithesis's image, which loads
# /usr/lib/libvoidstar.so: the binary and the three Nix store directories it
# links, as examples/compose/bombadil-antithesis takes them.
ARG BOMBADIL_IMAGE=antithesishq/bombadil@sha256:daa04aafb866caa325a5485cf7297dc201cc410211a209d552349770c66c9a6a
ARG BOMBADIL_STORE=/nix/store/ii9fkhfwc1ac6ws0phz4sl5hnsgg5ckq-bombadil-0.8.0
ARG GLIBC_STORE=/nix/store/0d8g8n0a11v6f5m2h416ajyxmnkwc3md-glibc-2.42-67
ARG GCC_LIB_STORE=/nix/store/r48746qznwqxxl9qzd8f08ny8mg1dg2y-gcc-15.3.0-lib
ARG LIBGCC_STORE=/nix/store/cjgm8gv32xdrjgzbgc0zk2fypiys9ylf-gcc-15.3.0-libgcc
ARG BOMBADIL_VERSION=0.8.0
ARG TIGERBEETLE_VERSION=0.17.9
ARG TIGERBEETLE_SHA256=af71f2c0057e3b409bf79940fa94894b738187b0d4f1e711097bca15df5d8cd4

FROM ${BOMBADIL_IMAGE} AS bombadil

FROM ubuntu:24.04 AS fetch
ARG BOMBADIL_VERSION
ARG TIGERBEETLE_VERSION
ARG TIGERBEETLE_SHA256
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl ca-certificates unzip patch \
 && rm -rf /var/lib/apt/lists/*
COPY specs.sha256 /specs.sha256
RUN mkdir /examples \
 && for spec in cat nano btop tetris tb; do \
      curl -fsSL -o "/examples/${spec}.ts" \
        "https://raw.githubusercontent.com/antithesishq/bombadil/v${BOMBADIL_VERSION}/examples/${spec}.ts"; \
    done \
 && cd /examples && sha256sum -c /specs.sha256
COPY nano-eventually.patch /nano-eventually.patch
RUN cp /examples/nano.ts /examples/nano-eventually.ts \
 && patch /examples/nano-eventually.ts /nano-eventually.patch
RUN curl -fsSL -o /tigerbeetle.zip \
      "https://github.com/tigerbeetle/tigerbeetle/releases/download/${TIGERBEETLE_VERSION}/tigerbeetle-x86_64-linux.zip" \
 && echo "${TIGERBEETLE_SHA256}  /tigerbeetle.zip" | sha256sum -c - \
 && unzip -q /tigerbeetle.zip -d / \
 && chmod +x /tigerbeetle

FROM ubuntu:24.04
ARG BOMBADIL_STORE
ARG GLIBC_STORE
ARG GCC_LIB_STORE
ARG LIBGCC_STORE
ENV LANG=C.UTF-8 LC_ALL=C.UTF-8
RUN apt-get update \
 && apt-get install -y --no-install-recommends nano btop bastet \
 && rm -rf /var/lib/apt/lists/*
COPY --from=bombadil ${GLIBC_STORE} ${GLIBC_STORE}
COPY --from=bombadil ${GCC_LIB_STORE} ${GCC_LIB_STORE}
COPY --from=bombadil ${LIBGCC_STORE} ${LIBGCC_STORE}
COPY --from=bombadil ${BOMBADIL_STORE}/bin/bombadil /usr/local/bin/bombadil
COPY --from=fetch /tigerbeetle /usr/local/bin/tigerbeetle
COPY --from=fetch /examples /bombadil/examples
COPY run.sh /bombadil/run.sh
WORKDIR /root
ENTRYPOINT ["/bin/sh", "/bombadil/run.sh"]
