import asyncio
import importlib
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from lonora_core.user_error import LonoraError

from .chart_renderer import install_chart_renderer
from .env import Settings, get_settings, refuse_unsafe_billing
from .errors import install_errors
from .health import router as health_router
from .health import watch_gateway
from .http_body import BodyLimitMiddleware
from .middleware.rate_limit import RateLimitMiddleware
from .middleware.request_id import RequestIdMiddleware
from .runtime import ApiRuntime

ROUTES = (
    "version",
    "auth",
    "device_authority",
    "device_connector",
    "push_devices",
    "notification_prefs",
    "app_opens",
    "account_authority",
    "agent_permissions",
    "agent_models",
    "onboarding",
    "agent_delivery",
    "agents",
    "agent_instructions",
    "agent_state",
    "performance",
    "attention",
    "workspace_running",
    "agent_secrets",
    "agent_skills",
    "threads",
    "chat_lists",
    "messages",
    "runs",
    "cancellation",
    "groups",
    "peer_messages",
    "routines",
    "memory",
    "knowledge",
    "agent_goals",
    "scratchpad",
    "artifacts",
    "boards",
    "tickets",
    "search",
    "connection_tests",
    "mcp",
    "integrations",
    "telegram_account",
    "trusted_sources",
    "capabilities",
    "providers",
    "model_router",
    "usage",
    "voice",
    "incoming_calls",
    "market",
    "charts",
    "trading",
    "trading_decisions",
    "opportunities",
    "owner_actions",
    "secret_cards",
    "chatgpt_sign_in",
    "tasks",
    "collaboration",
    "watches",
    "webhook",
    "events",
)
# Customers connect no provider and pick no model under v2: billing replaces these (07 §4.15).
# Nor does v2 open a realtime voice session or poll for incoming calls (11 §12).
V1_ONLY_ROUTES = frozenset(
    {
        "agent_models",
        "providers",
        "model_router",
        "usage",
        "chatgpt_sign_in",
        "voice",
        "incoming_calls",
    }
)
V2_ROUTES = ("billing", "board", "mcp_servers", "pages", "voice_calls")


def create_app(settings: Settings | None = None) -> FastAPI:
    configuration = settings or get_settings()
    refuse_unsafe_billing(configuration)
    rt = ApiRuntime.create(configuration)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        from lonora_agent.notifications.system_asks import install_system_messages
        from lonora_db.owner import get_owner
        from lonora_db.personal_agent import ensure_personal_agent

        if configuration.engine == "v2":
            # The owner's own orders and answers post their messages from this process.
            install_system_messages()
        async with rt.db.sessions() as session, session.begin():
            owner = await get_owner(session)
            if owner:
                await ensure_personal_agent(session, owner.id)
        watcher = asyncio.create_task(watch_gateway(rt))
        yield
        watcher.cancel()
        await asyncio.gather(watcher, return_exceptions=True)
        await rt.close()

    app = FastAPI(title="Lonora", version="0.2.0", lifespan=lifespan)

    @app.get("/.well-known/assetlinks.json", include_in_schema=False)
    async def android_app_links():
        from .device_metadata import asset_links

        return asset_links(configuration)

    @app.get("/.well-known/apple-app-site-association", include_in_schema=False)
    async def apple_app_links():
        return {"webcredentials": {"apps": configuration.passkey_ios_app_ids}}

    app.state.runtime = rt
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[configuration.allowed_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Authorization", "X-Request-Id"],
        expose_headers=["X-Request-Id", "Server-Timing"],
    )
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(RateLimitMiddleware, limit=configuration.auth_rate_limit_per_minute)
    app.add_middleware(RequestIdMiddleware)
    install_errors(app)
    app.include_router(health_router)
    v2 = configuration.engine == "v2"
    # The retired table goes first: FastAPI matches routes in declaration order.
    names = (
        (["retired"] if v2 else [])
        + [n for n in ROUTES if not (v2 and n in V1_ONLY_ROUTES)]
        + list(V2_ROUTES if v2 else ())
    )
    for name in names:
        module = importlib.import_module("lonora_api.routes." + name)
        app.include_router(module.router, prefix="/api")
    if v2:
        from .routes.pages import public_router as page_links

        app.include_router(page_links)
    for name in ["events", "market"] + ([] if v2 else ["voice"]):
        module = importlib.import_module("lonora_api.websocket." + name)
        app.include_router(module.router, prefix="/api")

    @app.api_route("/download/lonora.apk", methods=["GET", "HEAD"], include_in_schema=False)
    async def android_download() -> FileResponse:
        apk = configuration.android_apk_path
        try:
            if not apk.is_file():
                raise LonoraError("android_release_unavailable", 404)
            with apk.open("rb") as stream:
                if stream.read(4) != b"PK\x03\x04":
                    raise LonoraError("android_release_invalid", 503)
        except OSError:
            raise LonoraError("android_release_unavailable", 503) from None
        return FileResponse(
            apk,
            media_type="application/vnd.android.package-archive",
            filename="lonora.apk",
            headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"},
        )

    install_chart_renderer(app, configuration.chart_renderer_root)
    return app
