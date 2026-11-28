"""The chart renderer is served from its own directory, every file revalidated."""

from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from lonora_api.chart_renderer import install_chart_renderer
from lonora_api.errors import install_errors


@pytest.mark.asyncio
async def test_renderer_files_and_strict_assets(tmp_path: Path):
    root = tmp_path / "chart-renderer"
    (root / "chart-runtime" / "vendor").mkdir(parents=True)
    (root / "chart-runtime" / "index.html").write_text("<html>Shared chart</html>")
    (root / "chart-runtime" / "renderer.js").write_text("/* renderer */")
    (root / "chart-runtime" / "vendor" / "klinecharts.min.js").write_text("/* vendor */")
    (tmp_path / "private.txt").write_text("private")
    (root / "chart-runtime" / "escape").symlink_to(tmp_path / "private.txt")
    app = FastAPI()
    install_errors(app)
    install_chart_renderer(app, root)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="https://lonora.test"
    ) as client:
        frame = await client.get("/charts/render?locale=ar")
        assert frame.status_code == 200 and "Shared chart" in frame.text
        assert frame.headers["cache-control"] == "no-cache"
        assert frame.headers["x-content-type-options"] == "nosniff"
        for path, body in (
            ("/chart-runtime/renderer.js", "/* renderer */"),
            ("/chart-runtime/vendor/klinecharts.min.js", "/* vendor */"),
        ):
            asset = await client.get(path)
            assert asset.text == body and asset.headers["cache-control"] == "no-cache"
        missing = await client.get("/chart-runtime/missing.js")
        assert missing.status_code == 404 and missing.json()["code"] == "asset_not_found"
        escaped = await client.get("/chart-runtime/escape")
        assert escaped.status_code == 403
        assert "private" not in escaped.text


@pytest.mark.asyncio
async def test_missing_renderer_is_explicit(tmp_path: Path):
    app = FastAPI()
    install_errors(app)
    install_chart_renderer(app, tmp_path / "not-built")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="https://lonora.test"
    ) as client:
        response = await client.get("/charts/render")
        assert response.status_code == 404
        assert response.json()["code"] == "chart_renderer_unavailable"


def test_the_shipped_renderer_is_klinecharts():
    runtime = Path(__file__).resolve().parents[1] / "apps/chart-renderer/chart-runtime"
    page = (runtime / "index.html").read_text("utf-8")
    assert 'data-renderer="klinecharts"' in page and 'class="chart-renderer"' in page
    assert (
        (runtime / "vendor" / "klinecharts.min.js")
        .read_text("utf-8")
        .startswith("/**\n     * @license\n     * KLineChart v10.1.1")
    )
    assert (runtime / "vendor" / "LICENSE").is_file() and (runtime / "vendor" / "NOTICE").is_file()
