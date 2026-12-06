import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from lonora_contracts.mcp import McpToolDeclaration
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="LONORA_", extra="ignore")
    database_url: str
    encryption_key: SecretStr
    bootstrap_token: SecretStr = Field(min_length=24)
    engine: Literal["v1", "v2"] = "v1"
    # dev-unmetered (development only, 07 §4.2.5): a config file instead of the site, no ledger.
    billing: Literal["credits", "dev-unmetered"] = "credits"
    dev_billing_config: Path | None = None
    env: str | None = None
    session_seconds: int = Field(default=86400, ge=300, le=2592000)
    cookie_secure: bool = True
    # POSTs per minute per client host and bucket: one bucket for every route that checks a
    # password or the bootstrap secret, and one for each device-enrollment route.
    auth_rate_limit_per_minute: int = Field(default=10, ge=1, le=100000)
    allowed_origin: str = "http://localhost:8000"
    passkey_android_fingerprints: list[str] = Field(default_factory=list[str])
    passkey_android_package: str = "ai.lonora.android"
    passkey_ios_app_ids: list[str] = Field(default_factory=list[str])

    @field_validator("passkey_android_fingerprints")
    @classmethod
    def valid_fingerprints(cls, values: list[str]) -> list[str]:
        import re

        if any(
            not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){31}[0-9a-fA-F]{2}", value) for value in values
        ):
            raise ValueError("invalid_passkey_certificate_fingerprint")
        return [value.upper() for value in values]

    chart_renderer_root: Path = Path("apps/chart-renderer")
    chart_renderer_url: str | None = None
    chart_browser_executable: Path | None = None
    chart_browser_sandbox: bool = True
    # The `lonora` CLI endpoint (7.3): served only on this Unix socket, never by Caddy.
    cli_socket: Path = Path(".runtime/cli/lonora.sock")
    searxng_url: str | None = None
    browser_url: str | None = None
    mcp_declarations: tuple[McpToolDeclaration, ...] = Field(default=(), max_length=128)
    # The owner's trusted MCP servers authorize their reviewed tools. False is the
    # operator's deny override: then only the declarations above authorize.
    mcp_owner_trust: bool = True
    # Push over FCM (11 §8): both set or push is off. The file is a mounted secret.
    fcm_project_id: str | None = None
    fcm_service_account_file: Path | None = None

    @field_validator("searxng_url", "browser_url")
    @classmethod
    def valid_research_endpoint(cls, value: str | None) -> str | None:
        # These are trusted deployment endpoints, never owner/model tool inputs.
        if value is None or not value.strip():
            return None
        if len(value) > 2048 or any(character.isspace() for character in value):
            raise ValueError("research_endpoint_invalid")
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("research_endpoint_invalid")
        try:
            port = parsed.port
        except ValueError:
            raise ValueError("research_endpoint_invalid") from None
        if port is not None and not 1 <= port <= 65535:
            raise ValueError("research_endpoint_invalid")
        return value.rstrip("/")

    @field_validator("mcp_declarations")
    @classmethod
    def unique_mcp_declarations(
        cls, values: tuple[McpToolDeclaration, ...]
    ) -> tuple[McpToolDeclaration, ...]:
        identities = {(v.owner_id, v.connection_id, v.tool_name) for v in values}
        if len(identities) != len(values):
            raise ValueError("mcp_declarations_duplicate")
        return values

    artifact_root: Path = Path(".runtime/artifacts")
    android_apk_path: Path = Path(".runtime/releases/android/lonora.apk")
    worker_poll_seconds: float = Field(default=0.5, ge=0.1)
    run_lease_seconds: int = Field(default=120, ge=30)
    maximum_tool_rounds: int = Field(default=24, ge=1, le=100)
    maximum_subagents: int = Field(default=4, ge=1, le=12)
    webhook_secret: SecretStr | None = None
    # Optional: the owner's Expo access token, when the Expo project requires one to push.
    expo_access_token: SecretStr | None = None
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue] -- BaseSettings reads required fields from environment.


def refuse_unsafe_billing(settings: Settings) -> None:
    """Unmetered model calls exist only in development; anywhere else the process stops."""
    if settings.billing == "dev-unmetered" and settings.env != "dev":
        sys.stderr.write("dev-unmetered billing is refused in production\n")
        raise SystemExit(78)
