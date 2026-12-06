# syntax=docker/dockerfile:1
# A computer's network guard (09 §6.4, P-7): nftables and the guard, nothing else. The
# supervisor also runs the egress probe in it, as the computer's user, before the computer
# joins its namespace.
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends nftables \
    && rm -rf /var/lib/apt/lists/*
COPY packages/contracts /src/contracts
COPY packages/core /src/core
COPY packages/computer /src/computer
RUN --mount=type=secret,id=system_ca,required=false \
    if [ -f /run/secrets/system_ca ]; then export PIP_CERT=/run/secrets/system_ca; fi; \
    python -m pip install --no-cache-dir /src/contracts /src/core /src/computer && rm -rf /src
ENTRYPOINT ["python", "-m", "lonora_computer.netguard"]
