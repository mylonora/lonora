"""OAuth and MCP for the owner's program on another device."""

import asyncio
import json
import re
import secrets
from datetime import timedelta
from html import escape
from io import BytesIO
from time import monotonic
from typing import Any, cast
from urllib.parse import parse_qs, urlencode, urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from lonora_adapter_kit.types import ToolCall
from lonora_agent.skills.loader import resources_root
from lonora_agent.workspace_mcp import (
    describe_tools,
    dispatch_rpc,
    rpc_error,
    rpc_result,
)
from lonora_agent.workspace_package import workspace_package
from lonora_auth.account_security import DUMMY_HASH, normalize_email, verify_password
from lonora_auth.identity import OwnerIdentity
from lonora_auth.sessions import issue_session, read_session, token_hash
from lonora_contracts.domain import new_id, utcnow
from lonora_contracts.runs import DEVICE_CONNECTOR, DEVICE_TOOL_CALL, RunRequest
from lonora_core.user_error import LonoraError
from lonora_db.owner import get_owner
from lonora_db.runs import create_run
from lonora_db.schema import RunRow, SettingRow, TradeApprovalRow
from lonora_db.threads import conversation_thread
from lonora_db.transactions import owned_agent, owned_thread
from lonora_security.secrets import SecretScan
from lonora_session.idempotency import stable_id
from lonora_tools.loader import load_tools
from lonora_tools.runtime_control import REPLY_TOOL, OwnerReply
from lonora_tools.terminal import owner_scan
from pydantic import ValidationError
from sqlalchemy import delete, select

from ..cli.app import bearer
from ..middleware.auth import require_owner, runtime
from ..sign_in_ways import commitment

router = APIRouter()
OAUTH = "/api/device-connector/oauth"
MCP = "/api/device-connector/mcp/"
CLIENT_ID = "lonora-device"
COOKIE = "lonora_device_consent"
GRANTS = "device-connector-grant:"
CODE_SECONDS, TOKEN_SECONDS = 300, 3600
WAIT_SECONDS = 50
B64URL = re.compile(r"[A-Za-z0-9_-]{43}")
VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")
LOOPBACK = re.compile(r"http://127\.0\.0\.1:([1-9][0-9]{3,4})/callback")
NO_STORE = {"Cache-Control": "no-store"}
BROWSER_HEADERS = {
    **NO_STORE,
    "Content-Security-Policy": "default-src 'none'; form-action 'self'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
}
AUTHORIZATION_FIELDS = (
    "response_type",
    "client_id",
    "redirect_uri",
    "resource",
    "state",
    "code_challenge",
    "code_challenge_method",
)


def origin(request: Request) -> str:
    value = runtime(request).settings.allowed_origin.rstrip("/")
    url = urlsplit(value)
    if url.scheme != "https" or not url.netloc or url.path or url.query or url.fragment:
        raise LonoraError("device_connector_https_required", 409)
    return value


def grant_key(value: str) -> str:
    return GRANTS + token_hash(value)


def oauth_error(code: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status, headers=NO_STORE)


async def form(request: Request) -> dict[str, str]:
    body = await request.body()
    if len(body) > 16_384 or not request.headers.get("content-type", "").startswith(
        "application/x-www-form-urlencoded"
    ):
        raise LonoraError("invalid_request", 400)
    try:
        pairs = parse_qs(body.decode(), keep_blank_values=True, max_num_fields=16)
    except (UnicodeError, ValueError):
        raise LonoraError("invalid_request", 400) from None
    if any(len(values) != 1 for values in pairs.values()):
        raise LonoraError("invalid_request", 400)
    return {key: values[0] for key, values in pairs.items()}


def check_authorization(parameters: dict[str, str], base: str) -> str:
    redirect = LOOPBACK.fullmatch(parameters.get("redirect_uri", ""))
    resource = parameters.get("resource", "")
    prefix = base + MCP
    if (
        parameters.get("response_type") != "code"
        or parameters.get("client_id") != CLIENT_ID
        or parameters.get("code_challenge_method") != "S256"
        or not B64URL.fullmatch(parameters.get("code_challenge", ""))
        or not 1 <= len(parameters.get("state", "")) <= 256
        or not redirect
        or not 1024 <= int(redirect[1]) <= 65535
        or not resource.startswith(prefix)
        or not re.fullmatch(r"[0-9a-f-]{36}", resource[len(prefix) :])
    ):
        raise LonoraError("invalid_request", 400)
    return resource[len(prefix) :]


@router.api_route("/device-connector/oauth/authorize", methods=["GET", "POST"], response_model=None)
async def authorize(request: Request) -> Response:
    base, db = origin(request), runtime(request).db
    data = dict(request.query_params) if request.method == "GET" else await form(request)
    agent_id = check_authorization(data, base)
    parameters = {key: data[key] for key in AUTHORIZATION_FIELDS}
    proof = commitment(json.dumps(parameters, sort_keys=True))
    if request.method == "GET":
        hidden = "".join(
            f'<input type="hidden" name="{key}" value="{escape(value, quote=True)}">'
            for key, value in parameters.items()
        )
        ar = request.headers.get("accept-language", "ar").startswith("ar")
        title = "ربط جهاز بلونورا" if ar else "Connect a device to Lonora"
        text = (
            "يستطيع الجهاز استخدام أدوات الوكيل وطلب أوامر تداول. توافق على كل أمر في التطبيق."
            if ar
            else "The device can use the agent’s tools and request trades. You approve each order in the app."
        )
        email, password, allow = (
            ("البريد الإلكتروني", "كلمة المرور", "ربط الجهاز")
            if ar
            else ("Email", "Password", "Connect device")
        )
        async with db.sessions() as session:
            try:
                identity = await read_session(session, request.cookies.get("lonora_session"))
            except LonoraError:
                fields = (
                    f'<p><label>{email} <input name="email" type="email" autocomplete="username" required></label></p>'
                    f'<p><label>{password} <input name="password" type="password" autocomplete="current-password" required></label></p>'
                )
                allow = "تسجيل الدخول" if ar else "Sign in"
            else:
                agent = await owned_agent(session, identity.id, agent_id)
                fields = f"<p><bdi>{escape(agent.name)}</bdi></p><p>{text}</p>"
        response = HTMLResponse(
            f'<!doctype html><html lang="{"ar" if ar else "en"}" dir="{"rtl" if ar else "ltr"}">'
            f'<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{title}</title></head><body><main><h1>{title}</h1>"
            f'<form method="post" action="{OAUTH}/authorize">{hidden}{fields}<button>{allow}</button></form></main></body></html>',
            headers=BROWSER_HEADERS,
        )
        response.set_cookie(
            COOKIE,
            proof,
            max_age=CODE_SECONDS,
            secure=True,
            httponly=True,
            samesite="strict",
            path=OAUTH,
        )
        return response
    if request.headers.get("origin") != base or not secrets.compare_digest(
        request.cookies.get(COOKIE, "").encode(), proof.encode()
    ):
        raise LonoraError("invalid_request", 403)
    code = secrets.token_urlsafe(32)
    async with db.sessions() as session, session.begin():
        try:
            identity = await read_session(session, request.cookies.get("lonora_session"))
        except LonoraError:
            owner = await get_owner(session)
            valid = verify_password(
                data.get("password", "")[:4096], owner.password_hash if owner else DUMMY_HASH
            )
            if not valid or owner is None or owner.email != normalize_email(data.get("email", "")):
                raise LonoraError("unauthorized", 401) from None
            lifetime = CODE_SECONDS
            browser_session, _ = await issue_session(session, owner, lifetime)
            login = RedirectResponse(
                f"{OAUTH}/authorize?" + urlencode(parameters),
                status_code=303,
                headers=BROWSER_HEADERS,
            )
            login.set_cookie(
                "lonora_session",
                browser_session,
                max_age=lifetime,
                secure=True,
                httponly=True,
                samesite="strict",
                path=OAUTH,
            )
            return login
        await owned_agent(session, identity.id, agent_id, lock=True)
        await session.execute(
            delete(SettingRow).where(
                SettingRow.key.startswith(GRANTS),
                SettingRow.updated_at < utcnow() - timedelta(seconds=TOKEN_SECONDS),
            )
        )
        session.add(
            SettingRow(
                key=grant_key(code),
                payload={
                    "kind": "code",
                    "owner_id": identity.id,
                    "agent_id": agent_id,
                    "challenge": data["code_challenge"],
                    "redirect_uri": data["redirect_uri"],
                },
            )
        )
    response = RedirectResponse(
        data["redirect_uri"] + "?" + urlencode({"code": code, "state": data["state"]}),
        status_code=303,
        headers=BROWSER_HEADERS,
    )
    response.delete_cookie(COOKIE, path=OAUTH, secure=True, httponly=True, samesite="strict")
    response.delete_cookie(
        "lonora_session", path=OAUTH, secure=True, httponly=True, samesite="strict"
    )
    return response


@router.post("/device-connector/oauth/token")
async def token(request: Request) -> JSONResponse:
    base, data = origin(request), await form(request)
    verifier, code = data.get("code_verifier", ""), data.get("code", "")
    if data.get("grant_type") != "authorization_code" or data.get("client_id") != CLIENT_ID:
        return oauth_error("invalid_request")
    if not B64URL.fullmatch(code) or not VERIFIER.fullmatch(verifier):
        return oauth_error("invalid_grant")
    async with runtime(request).db.sessions() as session, session.begin():
        key = grant_key(code)
        row = await session.get(SettingRow, key)
        if row is None or row.payload.get("kind") != "code":
            return oauth_error("invalid_grant")
        await owned_agent(session, row.payload["owner_id"], row.payload["agent_id"], lock=True)
        row = await session.get(SettingRow, key, with_for_update=True, populate_existing=True)
        if (
            row is None
            or row.payload.get("kind") != "code"
            or row.updated_at + timedelta(seconds=CODE_SECONDS) <= utcnow()
            or row.payload["redirect_uri"] != data.get("redirect_uri")
            or data.get("resource") != base + MCP + row.payload["agent_id"]
            or not secrets.compare_digest(row.payload["challenge"], commitment(verifier))
        ):
            return oauth_error("invalid_grant")
        access = secrets.token_urlsafe(32)
        session.add(
            SettingRow(
                key=grant_key(access),
                payload={
                    "kind": "access",
                    "owner_id": row.payload["owner_id"],
                    "agent_id": row.payload["agent_id"],
                },
            )
        )
        await session.delete(row)
    return JSONResponse(
        {"access_token": access, "token_type": "Bearer", "expires_in": TOKEN_SECONDS},
        headers=NO_STORE,
    )


@router.get("/agents/{agent_id}/device-connector")
async def package(
    request: Request, agent_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> Response:
    base = origin(request)
    async with runtime(request).db.sessions() as session:
        await owned_agent(session, owner.id, agent_id)
    files = workspace_package()
    files["mcp.json"] = (
        json.dumps(
            {
                "mcpServers": {
                    "lonora": {
                        "command": "python3",
                        "args": ["/absolute/path/to/lonora-device.py", base, agent_id],
                    }
                }
            },
            indent=2,
        )
        + "\n"
    )
    resources = resources_root() / "device-connector"
    files["lonora-device.py"] = (resources / "lonora-device.py").read_text()
    files["README.md"] = (resources / "README.md").read_text()
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for path, content in files.items():
            archive.writestr(path, content)
    return Response(
        buffer.getvalue(),
        media_type="application/zip",
        headers={
            **NO_STORE,
            "Content-Disposition": 'attachment; filename="lonora-device.zip"',
        },
    )


@router.delete("/agents/{agent_id}/device-connector", status_code=204)
async def disconnect(
    request: Request, agent_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> Response:
    async with runtime(request).db.sessions() as session, session.begin():
        await owned_agent(session, owner.id, agent_id, lock=True)
        await session.execute(
            delete(SettingRow).where(
                SettingRow.key.startswith(GRANTS),
                SettingRow.payload["owner_id"].as_string() == owner.id,
                SettingRow.payload["agent_id"].as_string() == agent_id,
            )
        )
    return Response(status_code=204, headers=NO_STORE)


async def call_result(request: Request, run_id: str, call: ToolCall) -> dict[str, Any]:
    until = monotonic() + WAIT_SECONDS
    while True:
        async with runtime(request).db.sessions() as session:
            row = await session.get(RunRow, run_id)
            if row is None:
                return {"ok": False, "code": "run_not_found"}
            if row.status == "completed":
                for message in reversed(row.execution_state.get("messages", [])):
                    if message["role"] == "tool" and message.get("tool_call_id") == call.id:
                        return cast(dict[str, Any], json.loads(message["content"]))
                # Legacy device replies predate checkpointed tool results.
                return {
                    "ok": True,
                    "posted": call.name == REPLY_TOOL
                    and bool(row.model_metadata.get("result_message_id")),
                    "run_id": run_id,
                }
            if row.status in {"failed", "cancelled"}:
                return {"ok": False, "code": row.error_code or "run_cancelled", "run_id": run_id}
            if row.status == "waiting_input":
                approval = await session.scalar(
                    select(TradeApprovalRow.id).where(TradeApprovalRow.run_id == run_id)
                )
                return {
                    "ok": True,
                    "status": "waiting_for_owner",
                    "run_id": run_id,
                    "approval_id": approval,
                }
        if monotonic() >= until:
            return {"ok": True, "status": "queued", "run_id": run_id}
        await asyncio.sleep(0.25)


@router.post("/device-connector/mcp/{agent_id}")
async def mcp(request: Request, agent_id: str) -> Response:
    origin(request)
    if request.headers.get("origin") is not None:
        return Response(status_code=403)
    access = bearer(request)
    db = runtime(request).db
    owner_id = None
    if access and B64URL.fullmatch(access):
        async with db.sessions() as session:
            grant = await session.get(SettingRow, grant_key(access))
            if (
                grant is not None
                and grant.payload.get("kind") == "access"
                and grant.payload.get("agent_id") == agent_id
                and grant.updated_at + timedelta(seconds=TOKEN_SECONDS) > utcnow()
            ):
                owner_id = cast(str, grant.payload["owner_id"])
                await owned_agent(session, owner_id, agent_id)
    if owner_id is None:
        return Response(status_code=401, headers={**NO_STORE, "WWW-Authenticate": "Bearer"})
    registry = load_tools()
    allowed = registry.names("device")
    session_header = request.headers.get("mcp-session-id")
    session_id = session_header or new_id()
    if not re.fullmatch(r"[0-9a-f-]{36}", session_id):
        return Response(status_code=400)

    async def invoke(identity: int | str, params: dict[str, Any]) -> Response:
        name, arguments = params.get("name"), params.get("arguments", {})
        if not isinstance(name, str) or not isinstance(arguments, dict):
            return rpc_error(identity, -32602, "Invalid tool call")
        arguments = cast(dict[str, Any], arguments)
        if name not in allowed:
            return rpc_error(identity, -32602, "Tool unavailable on this device")
        if name == REPLY_TOOL:
            try:
                OwnerReply.model_validate(arguments)
            except ValidationError:
                return rpc_error(identity, -32602, "A reply requires text")
        if session_header is None:
            return rpc_error(identity, -32600, "Initialize the MCP session first")
        assert owner_id is not None and access is not None
        services = runtime(request).services(owner_id)
        scan = await owner_scan(services.secrets, services.given, services.cli_tokens)
        secret = SecretScan({"device_access": access})
        safe = cast(dict[str, Any], secret.data(scan.data(arguments)))
        run_id = stable_id(agent_id, "device:" + session_id + ":" + json.dumps(identity))
        call = ToolCall(id=stable_id(run_id, "call"), name=name, arguments=safe)
        async with db.sessions() as session, session.begin():
            thread = await conversation_thread(session, owner_id, agent_id)
            await owned_thread(session, owner_id, thread.id, lock=True)
            registration = await session.get(SettingRow, grant_key(access), with_for_update=True)
            if (
                registration is None
                or registration.updated_at + timedelta(seconds=TOKEN_SECONDS) <= utcnow()
            ):
                return Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})
            row = await session.get(RunRow, run_id)
            if row is None:
                await create_run(
                    session,
                    owner_id,
                    RunRequest(
                        agent_id=agent_id,
                        thread_id=thread.id,
                        trigger=DEVICE_CONNECTOR,
                    ),
                    run_id=run_id,
                    device_call=call.model_dump(mode="json"),
                )
            elif row.model_metadata.get(DEVICE_TOOL_CALL) != call.model_dump(mode="json"):
                return rpc_error(identity, -32600, "Request ID already in use")
        result = await call_result(request, run_id, call)
        return rpc_result(
            identity,
            [
                {
                    "type": "text",
                    "text": json.dumps(secret.data(scan.data(result)), ensure_ascii=False),
                }
            ],
            failed=result.get("ok") is False,
        )

    response = await dispatch_rpc(
        request, lambda: describe_tools(registry, registry.definitions("device")), invoke
    )
    response.headers.update({**NO_STORE, "Mcp-Session-Id": session_id})
    return response
