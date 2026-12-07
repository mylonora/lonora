"""v2 MCP servers and app connections on PostgreSQL (09 §2.6, §3): adding a server takes a
saved secret by name and refuses http and broker endpoints; tools are `mcp__{slug}__{tool}`,
gated by name with readOnlyHint only tightening, `resume` always asks, money tools are hidden;
every call re-checks the assignment, allowlist and revision; a failing server is a stand-in
that backs off; OAuth runs PKCE with dynamic registration, its tokens never reach a result
and a refresh writes only over the generation it read. No model or network is reached.
"""

import asyncio
import base64
import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
from check_streaming import test_settings
from check_tenancy_migration import OWNER
from check_v2_run_creation import AGENT, THREAD, populate
from lonora_agent.approvals.rules import classify, requires_explicit_approval
from lonora_agent.artifacts import run_artifact_blocks, store_run_artifact
from lonora_agent.engine.tools import AgentToolResult
from lonora_agent.runtime.port import ClaimedEffect
from lonora_agent.tools import connections, secrets
from lonora_agent.tools.mcp import connector as mcp_connector
from lonora_agent.tools.mcp import servers
from lonora_agent.tools.mcp.connector import McpConnector
from lonora_agent.tools.mcp.oauth import McpOAuthBroker
from lonora_agent.tools.mcp.tools import mcp_server_handlers
from lonora_agent.tools.registry import assemble_toolset
from lonora_agent.tools.run import ToolRun
from lonora_contracts.agent_messages import TextContent
from lonora_core.broker_endpoints import BROKER_DOMAINS
from lonora_db.artifacts import ArtifactRepository
from lonora_db.client import Database
from lonora_security.secrets import SecretBox
from sqlalchemy import text

ENDPOINT = "https://mcp.example.test/mcp"
TOKEN = "header-token-5d2e"
ACCESS = "oauth-access-71ab"
REFRESHED = "oauth-access-refreshed-03cd"
TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_issue",
        "inputSchema": {"type": "object"},
        "annotations": {"readOnlyHint": True},
    },
    {"name": "create_issue", "inputSchema": {"type": "object"}},
    {
        "name": "list_rows",
        "inputSchema": {"type": "object"},
        "annotations": {"readOnlyHint": False},
    },
    {"name": "resume", "inputSchema": {"type": "object"}},
    {
        "name": "buy_stock",
        "inputSchema": {"type": "object", "properties": {"symbol": {}, "quantity": {}}},
    },
]


class FakeServer:
    """An MCP server, its OAuth authorization server and a failing second server."""

    def __init__(self) -> None:
        self.tools = TOOLS
        self.requests: list[httpx.Request] = []
        self.challenge = ""

    def respond(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if request.url.host == "broken.example.test":
            return httpx.Response(500)
        if path == "/.well-known/oauth-protected-resource":
            return httpx.Response(200, json={"authorization_servers": ["https://mcp.example.test"]})
        if path == "/.well-known/oauth-authorization-server":
            return httpx.Response(
                200,
                json={
                    "authorization_endpoint": "https://mcp.example.test/authorize",
                    "token_endpoint": "https://mcp.example.test/token",
                    "registration_endpoint": "https://mcp.example.test/register",
                },
            )
        if path == "/register":
            assert json.loads(request.content)["token_endpoint_auth_method"] == "none"
            return httpx.Response(201, json={"client_id": "client-1"})
        if path == "/token":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            if form["grant_type"] == "authorization_code":
                digest = hashlib.sha256(form["code_verifier"].encode()).digest()
                assert base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == self.challenge
                assert form["code"] == "the-code"
                return httpx.Response(
                    200, json={"access_token": ACCESS, "refresh_token": "r1", "expires_in": 1}
                )
            assert form == {
                "grant_type": "refresh_token",
                "refresh_token": "r1",
                "client_id": "client-1",
            }
            return httpx.Response(200, json={"access_token": REFRESHED, "expires_in": 3600})
        payload = json.loads(request.content)
        method = payload.get("method")
        if method == "notifications/initialized":
            return httpx.Response(202)
        result: dict[str, Any]
        auth = request.headers.get("authorization", "")
        if method == "initialize":
            assert "io.modelcontextprotocol/ui" in payload["params"]["capabilities"]["extensions"]
            result = {"protocolVersion": "2025-06-18", "capabilities": {}}
        elif method == "tools/list":
            result = {"tools": self.tools}
        elif method == "resources/read":
            assert payload["params"]["uri"] == "ui://chart/view"
            ui = {"csp": {"connectDomains": ["https://api.example.com", "https://10.0.0.1"]}}
            result = {
                "contents": [
                    {"uri": "ui://chart/view", "mimeType": "image/png", "blob": "AA=="},
                    {
                        "uri": "ui://chart/view",
                        "mimeType": "text/html;profile=mcp-app",
                        "text": f"<p>{auth}</p>",
                        "_meta": {"ui": {**ui, "prefersBorder": False}},
                    },
                ]
            }
        else:
            result = {
                "content": [
                    {"type": "text", "text": f"called {payload['params']['name']} with {auth}"}
                ],
            }
            if payload["params"]["name"] == "show_chart":
                result["structuredContent"] = {"points": [1, 2]}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": payload["id"], "result": result})

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.respond))


async def any_url(url: str) -> str:
    return url


def body(result: AgentToolResult) -> dict[str, Any]:
    part = result.content[0]
    assert isinstance(part, TextContent)
    return json.loads(part.text)


def shown(result: AgentToolResult) -> str:
    part = result.content[0]
    assert isinstance(part, TextContent)
    return part.text


async def main() -> None:
    settings = test_settings()
    db = Database.connect(settings.database_url)
    box = SecretBox(settings.encryption_key.get_secret_value())
    fake = FakeServer()
    try:
        await populate(db)
        async with db.sessions.begin() as session:
            space = await session.scalar(
                text("SELECT space_id FROM ln_agents WHERE id = :id"), {"id": AGENT}
            )
            user = await session.scalar(
                text("SELECT owner_user_id FROM ln_spaces WHERE id = :id"), {"id": space}
            )
            await secrets.save_secret(
                session, box, space_id=space, agent_id=AGENT, kind="api_key", name="LINEAR_KEY",
                value=TOKEN, origin="https://mcp.example.test", auth={"kind": "bearer"},
            )  # fmt: skip
        run = ToolRun(db=db, run_id="r", agent_id=AGENT, space_id=space, user_id=None, helper=False)
        handlers = mcp_server_handlers(box)

        # test_http_endpoint_rejected, test_endpoint_to_broker_host_denied
        for endpoint, code in (
            ("http://mcp.example.test/mcp", "mcp_https_required"),
            (f"https://mcp.{BROKER_DOMAINS[0]}/mcp", "mcp_endpoint_denied"),
        ):
            refused = await handlers["add_mcp_server"](run, {"name": "X", "endpoint": endpoint})
            assert refused.is_error and body(refused)["error"] == code, body(refused)
        unknown = await handlers["add_mcp_server"](
            run,
            {
                "name": "X",
                "endpoint": ENDPOINT,
                "secret": {"header": "Authorization", "name": "NOPE"},
            },
        )
        assert unknown.is_error
        added = await handlers["add_mcp_server"](
            run,
            {
                "name": "Linear",
                "endpoint": ENDPOINT,
                "secret": {"header": "Authorization", "name": "LINEAR_KEY"},
            },
        )
        assert body(added)["slug"] == "linear", body(added)
        async with db.sessions.begin() as session:
            server_id, owner = (
                await session.execute(
                    text("SELECT id, user_id FROM ln_mcp_servers WHERE slug = 'linear'")
                )
            ).one()
            assert owner == user
            assert await servers.server_headers(session, box, server_id) == {
                "Authorization": f"Bearer {TOKEN}"
            }
        assert (
            await handlers["add_mcp_server"](run, {"name": "Again", "endpoint": ENDPOINT})
        ).is_error

        mcp = McpConnector(db, box, client=fake.client, check_url=any_url)
        offer = await mcp.discover(space, AGENT)
        by_name = {tool.name: tool for tool in offer.tools}
        # test_mcp_name_format_and_sanitize, test_readOnlyHint_never_relaxes_mutating_name
        assert set(by_name) == {
            "mcp__linear__get_issue",
            "mcp__linear__create_issue",
            "mcp__linear__list_rows",
            "mcp__linear__resume",
        }, set(by_name)
        assert not by_name["mcp__linear__get_issue"].consequential
        assert by_name["mcp__linear__create_issue"].consequential
        assert by_name["mcp__linear__list_rows"].consequential
        assert classify(by_name["mcp__linear__list_rows"]).consequential
        # test_resume_tool_explicit_approval
        assert requires_explicit_approval(by_name["mcp__linear__resume"])
        # test_financial_tool_hidden_and_refused_at_call
        assert "mcp__linear__buy_stock" in offer.unavailable

        # test_oauth_tokens_redacted_from_output: the header the server echoes is hidden.
        called = await offer.execute("mcp__linear__get_issue", {}, None)
        assert not called.is_error and TOKEN not in shown(called), shown(called)
        assert "called get_issue" in shown(called)

        card = await offer.summarize(by_name["mcp__linear__create_issue"], {"title": "t"}, "k")
        assert card is not None and card.facts == {"server_id": server_id, "revision": 1}
        stale = ClaimedEffect("k", "person", {"server_id": server_id, "revision": 0})
        refused = await offer.execute("mcp__linear__create_issue", {}, stale)
        assert body(refused)["code"] == "mcp_server_changed"

        # test_allowlist_rechecked_at_call_time_after_revoke
        async with db.sessions.begin() as session:
            await session.execute(
                text("""UPDATE ln_agent_mcp_servers SET allow_all_tools = false,
                    allowed_tools = '["get_issue"]'::jsonb WHERE server_id = :id"""),
                {"id": server_id},
            )
        assert (await offer.execute("mcp__linear__create_issue", {}, None)).is_error
        assert not (await offer.execute("mcp__linear__get_issue", {}, None)).is_error
        narrowed = await mcp.discover(space, AGENT)
        assert [tool.name for tool in narrowed.tools] == ["mcp__linear__get_issue"]

        # test_revision_change_refuses_bound_call: new tool schemas bump the revision.
        fake.tools = [{**TOOLS[0], "inputSchema": {"type": "object", "properties": {"id": {}}}}]
        await mcp.discover(space, AGENT)
        changed = await narrowed.execute("mcp__linear__get_issue", {}, None)
        assert body(changed)["code"] == "mcp_server_changed"

        # test_over_20_tools_connectors_catalog
        fake.tools = [
            {"name": f"get_item_{i}", "inputSchema": {"type": "object"}} for i in range(21)
        ]
        async with db.sessions.begin() as session:
            await session.execute(
                text(
                    "UPDATE ln_agent_mcp_servers SET allow_all_tools = true WHERE server_id = :id"
                ),
                {"id": server_id},
            )
        wide = await mcp.discover(space, AGENT)
        toolset = assemble_toolset(wide.tools, catalog_labels={"mcp": "Connectors"})
        assert toolset.catalogs == {"connectors": "mcp"}
        assert "connectors_search_tools" in {tool.name for tool in toolset.listed}

        # test_failing_server_stand_in_tool_backoff
        async with db.sessions.begin() as session:
            broken, _ = await servers.create_server(
                session, space_id=space, user_id=user, agent_id=AGENT, name="Broken",
                endpoint="https://broken.example.test/mcp", header_names=[], assign_to_self=True,
            )  # fmt: skip
        first = await mcp.discover(space, AGENT)
        assert "mcp__broken__unavailable" in first.stand_ins
        assert (await first.execute("mcp__broken__unavailable", {}, None)).is_error
        sent = len([r for r in fake.requests if r.url.host == "broken.example.test"])
        await mcp.discover(space, AGENT)
        assert len([r for r in fake.requests if r.url.host == "broken.example.test"]) == sent
        async with db.sessions() as session:
            assert (
                await session.scalar(
                    text("SELECT health_status FROM ln_mcp_servers WHERE id = :id"), {"id": broken}
                )
                == "error"
            )

        # test_oauth_pkce_dcr_roundtrip_fake_server
        broker = McpOAuthBroker(
            db, box, "https://lonora.test/api/mcp/oauth/callback", client=fake.client(),
            check_url=any_url,
        )  # fmt: skip
        begun = await broker.begin(server_id, user_id=str(user), agent_id=AGENT)
        query = {k: v[0] for k, v in parse_qs(urlsplit(begun.url).query).items()}
        assert query["code_challenge_method"] == "S256" and query["client_id"] == "client-1"
        fake.challenge = query["code_challenge"]
        assert await broker.complete(query["state"], "the-code") == server_id
        try:
            await broker.complete(query["state"], "the-code")
            raise AssertionError("a sign-in session completes once")
        except Exception as error:  # noqa: BLE001
            assert getattr(error, "code", None) == "mcp_oauth_session_expired"
        # The first token expires at once: a call refreshes it and the token stays hidden.
        mcp_connector.reset_state()
        signed = McpConnector(db, box, oauth=broker, client=fake.client, check_url=any_url)
        tools = await signed.discover(space, AGENT)
        result = await tools.execute("mcp__linear__get_item_0", {}, None)
        assert "called get_item_0" in shown(result), shown(result)
        assert REFRESHED not in shown(result) and ACCESS not in shown(result)

        # test_oauth_generation_cas
        async with db.sessions.begin() as session:
            material = await servers.oauth_material(session, box, server_id)
            assert material is not None and material["access_token"] == REFRESHED
            assert not await servers.save_server_secret(
                session, box, server_id=server_id, space_id=space, owner_agent_id=AGENT,
                kind=servers.OAUTH_KIND, value={**material, "generation": 99},
                generation=material["generation"] - 1,
            )  # fmt: skip

        # test_mcp_app_block_posted_with_reply: a tool's ui:// view is read after the call and
        # posted as an `app` block whose result, view and domains hide the server's secrets.
        fake.tools = [
            {
                "name": "show_chart",
                "inputSchema": {"type": "object"},
                "annotations": {"readOnlyHint": True},
                "_meta": {"ui": {"resourceUri": "ui://chart/view"}},
            }
        ]
        viewing = await signed.discover(space, AGENT)
        posted: list[tuple[str, str, dict[str, Any]]] = []

        async def post_app(call_id: str, html: str, block: dict[str, Any]) -> None:
            posted.append((call_id, html, block))

        viewing.post_app = post_app
        answer = await viewing.execute("mcp__linear__show_chart", {"q": 1}, None, call_id="c1")
        assert not answer.is_error and len(posted) == 1, posted
        call_id, view, block = posted[0]
        assert call_id == "c1" and REFRESHED not in view and REFRESHED not in json.dumps(block)
        assert block["tool"] == "show_chart" and block["tool_arguments"] == {"q": 1}
        assert block["tool_result"]["structuredContent"] == {"points": [1, 2]}
        assert block["csp"] == {
            "connect_domains": ["https://api.example.com"],
            "resource_domains": [],
        }
        assert block["prefers_border"] is False
        with tempfile.TemporaryDirectory() as root:
            stored = [
                await store_run_artifact(
                    db,
                    Path(root),
                    run_id="run-app",
                    call_id="c1",
                    agent_id=AGENT,
                    thread_id=THREAD,
                    name="app.html",
                    content=view.encode(),
                    media_type="text/html",
                    block=block,
                    hidden=True,
                )  # fmt: skip
                for _ in range(2)
            ]
            assert stored[0] == stored[1], stored
            async with db.sessions() as session:
                blocks = await run_artifact_blocks(session, "run-app")
                assert blocks == [{**block, "artifact_id": stored[0]}], blocks
                listed = await ArtifactRepository().list(session, OWNER)
                assert stored[0] not in {row.id for row in listed}

        # remove_mcp_server takes the server, its assignments and its credentials.
        removed = await handlers["remove_mcp_server"](run, {"name": "Linear"})
        assert not removed.is_error
        async with db.sessions() as session:
            left = await session.scalar(
                text("SELECT count(*) FROM ln_secrets WHERE name = :id"), {"id": server_id}
            )
            assert left == 0
        assert (await handlers["remove_mcp_server"](run, {"name": "Linear"})).is_error

        # connect_app over Lonora's own integration kinds (09 §3).
        assert body(await connections.connect_app(run, {"app": "Slack"}))["status"] == "unknown_app"
        assert body(await connections.connect_app(run, {"app": "telegram"}))["status"] == "pending"
        assert body(await connections.connect_app(run, {"app": "Telegram"}))["status"] == "pending"
        async with db.sessions.begin() as session:
            assert await session.scalar(text("SELECT count(*) FROM ln_connections")) == 1
            await session.execute(text("UPDATE ln_connections SET status = 'connected'"))
        assert (
            body(await connections.connect_app(run, {"app": "Telegram"}))["status"] == "connected"
        )
        print("PASS v2 MCP: servers, names, gating, call-time checks, backoff, OAuth, connect_app")
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
