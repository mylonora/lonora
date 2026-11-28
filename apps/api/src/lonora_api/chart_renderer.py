"""Serve the credential-free chart renderer (apps/chart-renderer, KLineChart).

The renderer's files are not content-hashed, so every response is revalidated: a new release
never paints a capture with an older renderer.
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from lonora_core.user_error import LonoraError
from lonora_security.runtime_storage import confined_path


def install_chart_renderer(app: FastAPI, root: Path) -> None:
    build = root.resolve()

    def response(path: Path, *, document: bool = False) -> FileResponse:
        if not path.is_file():
            raise LonoraError("chart_renderer_unavailable" if document else "asset_not_found", 404)
        # No scene, account or credentials are embedded into this public shell.
        # Scene data comes from its validated parent bridge after loading.
        return FileResponse(
            path,
            headers={
                "Cache-Control": "no-cache",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
            },
        )

    @app.get("/charts/render", include_in_schema=False)
    async def chart_renderer() -> FileResponse:
        return response(confined_path(build, "chart-runtime/index.html"), document=True)

    @app.get("/chart-runtime/{path:path}", include_in_schema=False)
    async def chart_runtime_asset(path: str) -> FileResponse:
        return response(confined_path(build / "chart-runtime", path))
