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

# NetHack 3.6.7, built from its official source on GitHub, unmodified:
# https://github.com/NetHack/NetHack. NetHack is distributed under the
# NetHack General Public License, in the source tree as dat/license.
#
# The tag is pinned by its commit, so the build is the same if the tag
# moves. The source stays in the image at the path it was built in, so the
# debugger's files and lines name it.
ARG NETHACK_TAG=NetHack-3.6.7_Released
ARG NETHACK_COMMIT=ed600d9f0f3c37677418f0150f59363ca641f3dc
ARG SRC=/usr/src/nethack
ARG PREFIX=/opt/nethack

FROM ubuntu:24.04 AS build
ARG NETHACK_TAG
ARG NETHACK_COMMIT
ARG SRC
ARG PREFIX
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      build-essential git ca-certificates libncurses-dev \
      groff-base bsdextrautils bison flex \
 && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 --branch "${NETHACK_TAG}" \
      https://github.com/NetHack/NetHack.git "${SRC}" \
 && test "$(git -C "${SRC}" rev-parse HEAD)" = "${NETHACK_COMMIT}"
WORKDIR ${SRC}
# The Linux hints, as NetHack's own build documents them, installed under
# PREFIX in place of the builder's home. They compile with -g.
RUN sh sys/unix/setup.sh sys/unix/hints/linux \
 && make PREFIX="${PREFIX}" all \
 && make PREFIX="${PREFIX}" install

FROM ubuntu:24.04
ARG SRC
ARG PREFIX
RUN apt-get update \
 && apt-get install -y --no-install-recommends libncurses6 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=build ${PREFIX} ${PREFIX}
COPY --from=build ${SRC} ${SRC}
# The player's account. The game writes its saves, scores and bones in its
# own directory, so the player owns it.
RUN useradd --create-home --shell /bin/bash player \
 && chown -R player:player "${PREFIX}/games/lib/nethackdir"
COPY --chmod=755 play /usr/local/bin/play
WORKDIR /home/player
ENV TERM=xterm
# On a computer, play it in a terminal as the player:
#   docker run --rm -it --user player --entrypoint /opt/nethack/games/nethack <image>
ENTRYPOINT ["/usr/local/bin/play"]
