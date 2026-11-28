import httpx
import pytest
from lonora_api.app import create_app
from lonora_api.env import get_settings


@pytest.mark.asyncio
async def test_version_reports_the_server_version():
    app = create_app(get_settings())
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="https://lonora.test"
        ) as client:
            response = await client.get("/api/version")
            assert response.status_code == 200
            assert response.json() == {"version": "0.2.0"}
    finally:
        await app.state.runtime.close()
