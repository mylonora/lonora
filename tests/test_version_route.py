from pathlib import Path

import httpx
import pytest
from lonora_api.app import create_app
from lonora_api.env import get_settings
from lonora_api.routes.version import min_client_version


@pytest.mark.asyncio
async def test_version_reports_the_server_version():
    app = create_app(get_settings())
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="https://lonora.test"
        ) as client:
            response = await client.get("/api/version")
            assert response.status_code == 200
            body = response.json()
            assert body["version"] == "0.2.0"
            assert body["events_protocol"] == (
                2 if app.state.runtime.settings.engine == "v2" else 1
            )
    finally:
        await app.state.runtime.close()


def test_min_client_version_comes_from_the_release_manifest(tmp_path: Path) -> None:
    manifest = tmp_path / "release.json"
    assert min_client_version(manifest) is None
    manifest.write_text('{"min_client_version": "0.2.8"}')
    assert min_client_version(manifest) == "0.2.8"
