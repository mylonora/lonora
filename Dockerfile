# syntax=docker/dockerfile:1
# Pages: the page runtime and the save-time page check (09 §9.4.1), built here so the server image
# ships two files and no node_modules.
FROM node:22-bookworm-slim AS page-kit
WORKDIR /build
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml tsconfig.base.json ./
COPY packages/page-kit ./packages/page-kit
RUN --mount=type=secret,id=system_ca,required=false \
    if [ -f /run/secrets/system_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/system_ca; fi; \
    corepack enable && pnpm install --frozen-lockfile --filter . --filter @lonora/page-kit && \
    pnpm --filter @lonora/page-kit build

FROM python:3.12-slim-bookworm AS server
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TIKTOKEN_CACHE_DIR=/opt/lonora-tokenizers
WORKDIR /app
# Chromium renders charts and is the workspace's headless browser; the rest is the workspace's
# command line (7.1.2): git, SSH, curl, compilers for pip, Node, and nftables for its guard.
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core chromium \
    build-essential curl git jq less nftables nodejs npm openssh-client procps unzip xz-utils \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml LICENSE THIRD_PARTY_NOTICES.md ./
COPY packages ./packages
COPY apps/api ./apps/api
COPY apps/worker ./apps/worker
COPY apps/chart-renderer ./apps/chart-renderer
RUN --mount=type=secret,id=system_ca,required=false \
    if [ -f /run/secrets/system_ca ]; then export PIP_CERT=/run/secrets/system_ca REQUESTS_CA_BUNDLE=/run/secrets/system_ca; fi; \
    python -m pip install --no-cache-dir . && \
    python -c 'import tiktoken; [tiktoken.get_encoding(n) for n in ("cl100k_base", "o200k_base")]' && \
    chmod -R a+rX /opt/lonora-tokenizers
COPY scripts ./scripts
COPY entrypoint.sh ./entrypoint.sh
COPY --from=page-kit /build/packages/page-kit/dist/ ./page-kit/
# The production deployment bundle ships inside the image it deploys: the installer
# and `lonora update` copy /app/deploy to the host, so a host needs no source checkout.
COPY infra/compose ./deploy/infra/compose
COPY infra/research ./deploy/infra/research
COPY infra/systemd ./deploy/infra/systemd
COPY infra/release ./infra/release
ARG LONORA_VERSION=""
ARG LONORA_GIT_SHA=unknown
ARG LONORA_BUILT_AT=unknown
RUN python scripts/release_manifest.py --version "$LONORA_VERSION" --git-sha "$LONORA_GIT_SHA" --built-at "$LONORA_BUILT_AT" >/app/release.json && cp /app/release.json /app/deploy/release.json
RUN groupadd --system --gid 10001 lonora && useradd --system --uid 10001 --gid 10001 --create-home lonora && mkdir -p /app/.runtime/artifacts /app/.runtime/cli && ln -s /app/packages/cli/lonora /usr/local/bin/lonora && chmod -R a+rX /app && chown -R lonora:lonora /app/.runtime && chmod +x /app/entrypoint.sh /app/scripts/*.sh /app/deploy/infra/compose/*.sh /app/deploy/infra/compose/lonora
USER lonora
EXPOSE 8000
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["api"]
