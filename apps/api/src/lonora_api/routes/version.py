"""The server's version, shown in the app's settings, and what a protocol 2 app checks
before it connects (11 §10.4)."""

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request

from ..middleware.auth import runtime

router = APIRouter(prefix="/version")

APP_VERSION = "0.2.0"
# Baked into the server image from infra/release/compatibility.json.
RELEASE_MANIFEST = Path("/app/release.json")


def min_client_version(manifest: Path = RELEASE_MANIFEST) -> str | None:
    try:
        return str(json.loads(manifest.read_text())["min_client_version"])
    except (OSError, ValueError, KeyError):
        return None


@router.get("")
async def version(request: Request) -> dict[str, Any]:
    return {
        "version": APP_VERSION,
        "min_client_version": min_client_version(),
        "events_protocol": 2 if runtime(request).settings.engine == "v2" else 1,
    }
