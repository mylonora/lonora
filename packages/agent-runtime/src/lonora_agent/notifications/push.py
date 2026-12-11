# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/lifecycle/run-notifications.ts
"""Push notifications over FCM (11 §8): who is told, and the job that tells each phone.

Every notice is decided in the transaction that caused it and leaves one keyed job per phone
(``push:<delivery>:<token digest>``), so a retried transaction or a second call never pushes
twice and nothing waits on the send.
"""

import json
import logging
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

import httpx
import jwt
from lonora_contracts.agent_errors import sanitize_sensitive_text
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from lonora_security.secrets import SecretCipher
from pydantic import BaseModel, model_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..runs.jobs import enqueue_job
from ..runs.service import RunRecord

log = logging.getLogger(__name__)
COMPLETION_NOTIFICATION_MAX_CHARS = 180
TITLE_MAX = 100
DATA_MAX_BYTES = 4000
PUSH_JOB = "push_send"
# A notice older than this is no longer news: its job is dropped, not sent late.
PUSH_EXPIRES_S = 15 * 60
URGENT = frozenset({"help", "takeover", "incoming_call", "billing"})
# A run stopped by one of these ends without a failure push: the hold pushed once, and the
# others were replaced by newer work.
SILENT_FAILURES = frozenset({"billing_hold", "superseded", "routine_coalesced"})
PushKind = Literal["completion", "failure", "help", "takeover", "incoming_call", "billing"]
# English defaults by key; the app renders its own language from the key (11 §8.4).
TITLES = {
    "completion": "{agent} finished",
    "failure": "{agent} stopped",
    "help": "{agent} needs an answer",
    "help.approval": "{agent} needs approval",
    "help.secret": "{agent} needs a key",
    "help.settle": "{agent} needs to know if an order went through",
    "takeover": "{agent} needs you to take over",
}
FAILURE_BODY = "It stopped before it finished."
SECRET_BODY = "Open the chat to add it."
_PREFERENCE = {"completion": "finish", "failure": "finish", "help": "help", "takeover": "takeover"}
# completion: triggers whose reply is pushed to the space; agent_message to the run user only.
_COMPLETION = frozenset(
    {"user", "follow_up", "resume", "call_end", "reaction", "broker_event", "routine", "webhook"}
)
_NO_FAILURE = frozenset({"helper", "helper_result", "tickets"})
_MARKDOWN = re.compile(r"[*_`#>~]+|!?\[([^\]]*)\]\([^)]*\)")


class NotificationMessage(BaseModel):
    kind: PushKind
    key: str
    title: str
    body: str
    space_id: str | None = None
    agent_id: str | None = None
    agent_name: str | None = None
    thread_id: str | None = None
    run_id: str | None = None
    group_id: str | None = None
    hold_reason: str | None = None
    call_id: str | None = None
    delivery_id: str

    @model_validator(mode="after")
    def addressed(self) -> "NotificationMessage":
        if self.kind != "billing" and not (self.agent_id and self.thread_id):
            raise ValueError("A run notice names its agent and thread")
        return self


def preview(value: str, limit: int) -> str:
    plain = " ".join(_MARKDOWN.sub(lambda m: m.group(1) or "", value).split())
    plain = sanitize_sensitive_text(plain)
    return plain if len(plain) <= limit else plain[: limit - 1].rstrip() + "…"


async def notify_run(
    session: AsyncSession,
    run: RunRecord,
    kind: Literal["completion", "failure", "help", "takeover"],
    *,
    key: str | None = None,
    body: str = "",
    delivery_id: str,
) -> None:
    """Port of notifyRun: whether this run's notice goes out, to whom, filtered by each
    person's preferences, mute and snooze, as one job per phone."""
    if not _sends(run, kind):
        return
    agent = (
        await session.execute(
            text("SELECT name, settings FROM ln_agents WHERE id = :id"), {"id": run.agent_id}
        )
    ).one_or_none()
    if agent is None:
        return
    settings = cast(dict[str, Any], agent.settings or {})
    if kind in ("completion", "failure", "help") and settings.get("notifications_enabled") is False:
        return
    thread_id = run.thread_id
    if run.trigger in ("helper", "helper_result") and run.parent_run_id:
        # A helper's question is asked where its parent's person is.
        thread_id = (
            await session.scalar(
                text("SELECT thread_id FROM ln_runs WHERE id = :id"), {"id": run.parent_run_id}
            )
            or thread_id
        )
    thread = (
        await session.execute(
            text("SELECT kind, group_id FROM ln_threads WHERE id = :id"), {"id": thread_id}
        )
    ).one_or_none()
    if kind in ("completion", "failure") and not await _enabled(session, run, agent, thread):
        return
    if kind == "completion" and run.trigger != "agent_message":
        members = await session.scalars(
            text("SELECT user_id FROM ln_space_members WHERE space_id = :space ORDER BY user_id"),
            {"space": run.space_id},
        )
        recipients = list(members)
    else:
        recipients = [run.user_id]
    recipients = await _allowed(session, run.space_id, thread_id, kind, recipients)
    message = NotificationMessage(
        kind=kind,
        key=key or kind,
        title=TITLES[key or kind].format(agent=agent.name)[:TITLE_MAX],
        body=preview(body, COMPLETION_NOTIFICATION_MAX_CHARS),
        space_id=run.space_id,
        agent_id=run.agent_id,
        agent_name=agent.name,
        thread_id=thread_id,
        run_id=run.id,
        group_id=thread.group_id if thread is not None else None,
        delivery_id=delivery_id,
    )
    await deliver(session, recipients, message)


async def notify_owner(
    session: AsyncSession, owners: list[str], *, key: str, hold_reason: str | None, since: str
) -> None:
    """The ``billing`` push: once per hold transition, to the owners only, never filtered (it
    is how the owner learns that nothing runs). The app renders the text from the key."""
    message = NotificationMessage(
        kind="billing",
        key=key,
        title="",
        body="",
        hold_reason=hold_reason,
        delivery_id=f"billing:{key}:{since}",
    )
    await deliver(session, owners, message)


async def notify_call(
    session: AsyncSession,
    user_id: str,
    *,
    space_id: str,
    agent_id: str,
    thread_id: str,
    call_id: str,
    reason: str,
) -> None:
    """The ``incoming_call`` push of `call_user` (11 §12.4): high priority, data only, to the
    person the run serves; the phone rings with the agent's name and the reason."""
    name = await session.scalar(text("SELECT name FROM ln_agents WHERE id = :id"), {"id": agent_id})
    message = NotificationMessage(
        kind="incoming_call",
        key="incoming_call",
        title=str(name or "")[:TITLE_MAX],
        body=preview(reason, COMPLETION_NOTIFICATION_MAX_CHARS),
        space_id=space_id,
        agent_id=agent_id,
        agent_name=name,
        thread_id=thread_id,
        call_id=call_id,
        delivery_id=f"call:{call_id}",
    )
    await deliver(session, [user_id], message)


async def notify_settle(
    session: AsyncSession, owner_id: str, *, thread_id: str, operation_id: str, body: str
) -> None:
    """The ``help`` push of a Settle ask (11 §6.5): no run waits on it, so it is addressed by
    its conversation and keyed by its operation."""
    thread = (
        await session.execute(
            text("""SELECT t.space_id, t.agent_id, t.group_id, a.name FROM ln_threads t
                JOIN ln_agents a ON a.id = t.agent_id WHERE t.id = :id"""),
            {"id": thread_id},
        )
    ).one_or_none()
    if thread is None:
        return
    recipients = await _allowed(session, thread.space_id, thread_id, "help", [owner_id])
    message = NotificationMessage(
        kind="help",
        key="help.settle",
        title=TITLES["help.settle"].format(agent=thread.name)[:TITLE_MAX],
        body=preview(body, COMPLETION_NOTIFICATION_MAX_CHARS),
        space_id=thread.space_id,
        agent_id=thread.agent_id,
        agent_name=thread.name,
        thread_id=thread_id,
        group_id=thread.group_id,
        delivery_id=f"settle:{operation_id}",
    )
    await deliver(session, recipients, message)


async def deliver(
    session: AsyncSession, recipients: list[str], message: NotificationMessage
) -> None:
    """One keyed job per registered phone; the payload is final here, the job only sends."""
    if not recipients:
        return
    phones = (
        await session.execute(
            text("""SELECT d.id, d.token_hash, COALESCE(d.user_id, d.owner_id) AS user_id
                FROM ln_push_devices d
                JOIN ln_sessions s ON s.token_hash = d.session_hash
                WHERE COALESCE(d.user_id, d.owner_id) = ANY(:users) AND d.provider = 'fcm' AND NOT s.revoked
                ORDER BY d.created_at, d.id"""),
            {"users": recipients},
        )
    ).all()
    badges: dict[str, int] = {}
    for phone in phones:
        if phone.user_id not in badges:
            badges[phone.user_id] = int(
                await session.scalar(
                    text("SELECT count(*) FROM ln_thread_reads WHERE user_id = :u AND unread"),
                    {"u": phone.user_id},
                )
                or 0
            )
        await enqueue_job(
            session,
            f"push:{message.delivery_id}:{phone.token_hash}",
            PUSH_JOB,
            {
                "device_id": phone.id,
                "token_hash": phone.token_hash,
                "message": fcm_message(message, badges[phone.user_id]),
                "expires": time.time() + PUSH_EXPIRES_S,
            },
        )


def fcm_message(message: NotificationMessage, badge: int) -> dict[str, Any]:
    """The FCM v1 body without its token: data only (the app renders it), strings only."""
    data = {
        name: str(value)
        for name, value in message.model_dump(exclude_none=True).items()
        if value != ""
    }
    data["badge"] = str(badge)
    while len(json.dumps(data).encode()) > DATA_MAX_BYTES and data.get("body"):
        data["body"] = data["body"][: len(data["body"]) // 2]
    return {
        "data": data,
        "android": {
            "priority": "HIGH" if message.kind in URGENT else "NORMAL",
            "collapse_key": message.thread_id or "billing",
            "ttl": "86400s",
        },
    }


def _sends(run: RunRecord, kind: str) -> bool:
    if kind == "completion":
        return run.trigger in _COMPLETION or run.trigger == "agent_message"
    if kind == "failure":
        return run.trigger not in _NO_FAILURE and run.error_code not in SILENT_FAILURES
    return True


async def _enabled(session: AsyncSession, run: RunRecord, agent: Any, thread: Any) -> bool:
    if run.trigger == "routine" and run.routine_id:
        notify = await session.scalar(
            text("SELECT notify FROM ln_routines WHERE id = :id"), {"id": run.routine_id}
        )
        if notify is False:
            return False
    if thread is not None and (thread.kind == "group" or thread.group_id):
        return True
    settings = cast(dict[str, Any], agent.settings or {})
    return settings.get("notify_on_finish", True) is not False


async def _allowed(
    session: AsyncSession, space_id: str, thread_id: str, kind: str, users: list[str]
) -> list[str]:
    if not users:
        return []
    rows = (
        await session.execute(
            text(f"""SELECT u.id FROM unnest(CAST(:users AS varchar[])) AS u(id)
                LEFT JOIN ln_notification_prefs n ON n.space_id = :space AND n.user_id = u.id
                LEFT JOIN ln_thread_prefs p ON p.thread_id = :thread AND p.owner_id = u.id
                LEFT JOIN ln_thread_reads r ON r.thread_id = :thread AND r.user_id = u.id
                WHERE COALESCE(n.{_PREFERENCE[kind]}, true)
                  AND (CAST(:quiet AS boolean) IS NOT TRUE OR NOT COALESCE(p.muted, false))
                  AND (CAST(:snooze AS boolean) IS NOT TRUE OR r.snoozed_until IS NULL
                       OR r.snoozed_until <= now())"""),
            dict(
                users=users,
                space=space_id,
                thread=thread_id,
                quiet=kind in ("completion", "failure"),
                snooze=kind == "completion",
            ),
        )
    ).all()
    allowed = {row.id for row in rows}
    return [user for user in users if user in allowed]


class PushGone(Exception):
    """FCM no longer knows this token: the phone is removed."""


@dataclass
class FcmPushProvider:
    """FCM HTTP v1 with an OAuth2 token signed from the service account (11 §8.4)."""

    db: Database
    cipher: SecretCipher
    project_id: str
    service_account_file: Path
    client: httpx.AsyncClient | None = None
    _token: tuple[str, float] | None = None

    async def __call__(self, payload: Mapping[str, Any]) -> None:
        if time.time() > float(payload.get("expires", 0)):
            return
        async with self.db.sessions() as session:
            row = (
                await session.execute(
                    text("""SELECT d.token_ciphertext FROM ln_push_devices d
                        JOIN ln_sessions s ON s.token_hash = d.session_hash
                        WHERE d.id = :id AND d.token_hash = :hash AND NOT s.revoked"""),
                    {"id": payload["device_id"], "hash": payload["token_hash"]},
                )
            ).one_or_none()
        if row is None:
            return
        try:
            token = self.cipher.decrypt(row.token_ciphertext)
        except LonoraError:
            return
        message = {**dict(payload["message"]), "token": token}
        try:
            await self.send(message)
        except PushGone:
            async with self.db.sessions.begin() as session:
                await session.execute(
                    text("DELETE FROM ln_push_devices WHERE id = :id AND token_hash = :hash"),
                    {"id": payload["device_id"], "hash": payload["token_hash"]},
                )

    async def send(self, message: Mapping[str, Any]) -> None:
        client = self.client or httpx.AsyncClient(timeout=20)
        try:
            response = await client.post(
                f"https://fcm.googleapis.com/v1/projects/{self.project_id}/messages:send",
                headers={"Authorization": f"Bearer {await self._access_token(client)}"},
                json={"message": message},
            )
        finally:
            if client is not self.client:
                await client.aclose()
        if response.status_code == 429 or response.status_code >= 500:
            raise RuntimeError(f"fcm_retry_{response.status_code}")
        if response.status_code == 200:
            return
        if _unregistered(response):
            raise PushGone
        log.warning("push_dropped status=%s", response.status_code)

    async def _access_token(self, client: httpx.AsyncClient) -> str:
        if self._token is not None and self._token[1] > time.time() + 60:
            return self._token[0]
        account = json.loads(self.service_account_file.read_text())
        now = int(time.time())
        assertion = jwt.encode(
            {
                "iss": account["client_email"],
                "scope": "https://www.googleapis.com/auth/firebase.messaging",
                "aud": account["token_uri"],
                "iat": now,
                "exp": now + 3600,
            },
            account["private_key"],
            algorithm="RS256",
        )
        response = await client.post(
            account["token_uri"],
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            },
        )
        response.raise_for_status()
        grant = response.json()
        self._token = (str(grant["access_token"]), now + float(grant.get("expires_in", 3600)))
        return self._token[0]


def _unregistered(response: httpx.Response) -> bool:
    try:
        error = cast(dict[str, Any], response.json().get("error", {}))
    except ValueError:
        return False
    details = cast(list[Any], error.get("details", []))
    codes = {
        str(cast(Mapping[str, Any], detail).get("errorCode"))
        for detail in details
        if isinstance(detail, Mapping)
    }
    if "UNREGISTERED" in codes or response.status_code == 404:
        return True
    return error.get("status") == "INVALID_ARGUMENT" and "token" in str(error.get("message", ""))
