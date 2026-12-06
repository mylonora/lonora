# syntax=docker/dockerfile:1
# Derived from Rakazo (Apache-2.0): infra/sandboxes/computer/Dockerfile
# The agent's computer (09 §6.5): a small desktop (Xvfb, fluxbox) with Chromium, the controls
# the supervisor drives through exec, Python and Node. It runs as uid 1000 with no
# capabilities, inside its network guard's namespace; it holds no Lonora secret.
FROM debian:bookworm-slim
ENV DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates chromium curl fluxbox fonts-dejavu-core fonts-noto-core git \
      imagemagick jq less nodejs npm procps python3 python3-pip python3-venv \
      python3-websockets unzip x11-utils xauth xdg-utils xdotool xterm xvfb xz-utils \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 1000 lonora && useradd --uid 1000 --gid 1000 --home-dir /home/lonora \
       --no-create-home --shell /bin/bash lonora
COPY bin/ /opt/lonora/bin/
RUN chmod 0755 /opt/lonora/bin/* && ln -s /opt/lonora/bin/* /usr/local/bin/
USER 1000:1000
WORKDIR /home/lonora
ENTRYPOINT ["/opt/lonora/bin/lonora-desktop"]
