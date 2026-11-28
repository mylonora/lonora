"""The server's version, shown in the app's settings."""

from fastapi import APIRouter

router = APIRouter(prefix="/version")

APP_VERSION = "0.2.0"


@router.get("")
async def version() -> dict[str, str]:
    return {"version": APP_VERSION}
