"""Telegram channel watches (VISION Amendment 6, plan 3.5).

The Gateway keeps one connection to the owner's Telegram account while it is linked and has
chosen channels, listening to those channels only. Each new post wakes every agent watching that
channel once (a ``telegram_channel`` watch), and an edit of it once more, marked as an edit; the
wake receipt (channel, post and edit) makes a repeated or replayed update wake no one again, and
the connection replays nothing it missed while it was down. The post goes into the woken run as
outside content (``telegram_post``, labelled retrieved and untrusted by the context builder):
never an instruction, and it authorises nothing. A trade it leads to still goes through the
execution door under the agent's mode.
"""

import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from lonora_adapters.channels.telegram_account import IMAGE_TYPES, Post, TelegramAccount, configured
from lonora_contracts.domain import utcnow
from lonora_contracts.market_watch import Watch
from lonora_contracts.runs import RunRequest
from lonora_core.attachments import MAX_OBSERVATION_BYTES, write_artifact_file
from lonora_db.client import Database
from lonora_db.item_failures import blocked
from lonora_db.market_watches import watch_active
from lonora_db.runs import create_run
from lonora_db.schema import (
    AgentRow,
    ArtifactRow,
    IntegrationRow,
    MarketWakeReceiptRow,
    MarketWatchRow,
)
from lonora_db.threads import background_origin
from lonora_session.idempotency import stable_id
from sqlalchemy import select

log = logging.getLogger("lonora.telegram.watch")


def receipt_key(post: Post) -> str:
    return f"telegram:{post.channel_id}:{post.post_id}:" + (
        post.edited.isoformat() if post.edited else "new"
    )


def _photo_artifact(
    root: Path, row: MarketWatchRow, post: Post, receipt_id: str
) -> ArtifactRow | None:
    image = post.image
    extension = IMAGE_TYPES.get(post.image_media_type)
    if not image or not extension or len(image) > MAX_OBSERVATION_BYTES:
        return None
    artifact_id = stable_id(receipt_id, "telegram-photo")
    name = f"telegram-{post.channel_id}-{post.post_id}.{extension}"
    key = f"{artifact_id}/photo.{extension}"
    digest = hashlib.sha256(image).hexdigest()
    try:
        write_artifact_file(root / key, image, digest)
    except OSError:
        log.warning("telegram_photo_store_failed")
        return None
    return ArtifactRow(
        id=artifact_id,
        owner_id=row.owner_id,
        agent_id=row.agent_id,
        thread_id=row.thread_id,
        payload={
            "name": name,
            "key": key,
            "media_type": post.image_media_type,
            "size": len(image),
            "sha256": digest,
        },
        state={"internal_tool_result": True},
    )


async def wake_for_post(
    db: Database, owner_id: str, post: Post, artifact_root: Path, *, secret_id: str | None = None
) -> int:
    """Wakes each agent watching the post's channel, once per post and once per edit."""
    woken = 0
    async with db.sessions() as session, session.begin():
        # A buffered update may arrive after the owner has unlinked or deselected its channel.
        integration = await session.scalar(
            select(IntegrationRow)
            .where(
                IntegrationRow.owner_id == owner_id,
                IntegrationRow.payload["type"].as_string() == "telegram_account",
            )
            .with_for_update()
        )
        if integration is None or (
            secret_id is not None and integration.payload.get("secret_id") != secret_id
        ):
            return 0
        channel = next(
            (
                item
                for item in integration.payload.get("channels", [])
                if str(item.get("id")) == post.channel_id
            ),
            None,
        )
        if channel is None:
            return 0
        rows = await session.scalars(
            select(MarketWatchRow)
            .join(AgentRow, AgentRow.id == MarketWatchRow.agent_id)
            .where(
                MarketWatchRow.owner_id == owner_id,
                AgentRow.paused.is_(False),
                MarketWatchRow.thread_id.is_not(None),
                MarketWatchRow.payload["kind"].as_string() == "telegram_channel",
                MarketWatchRow.payload["channel_id"].as_string() == post.channel_id,
                MarketWatchRow.payload["enabled"].as_boolean().is_not(False),
                ~blocked("watch", MarketWatchRow.id),
            )
            .order_by(MarketWatchRow.created_at)
        )
        for row in rows:
            if not watch_active(row) or row.state.get("lifecycle") == "stopped":
                continue
            config = Watch.model_validate(row.payload)
            receipt_id = stable_id(row.id, receipt_key(post))
            if await session.get(MarketWakeReceiptRow, receipt_id) is not None:
                continue
            photo = _photo_artifact(artifact_root, row, post, receipt_id)
            if photo is not None:
                session.add(photo)
            agent_id, thread_id = row.agent_id or "", row.thread_id or ""
            run = await create_run(
                session,
                owner_id,
                RunRequest(
                    thread_id=thread_id,
                    agent_id=agent_id,
                    trigger="watch",
                    prompt=config.prompt,
                    metadata={
                        "watch_id": row.id,
                        **await background_origin(session, owner_id, agent_id, thread_id),
                        "wake_receipt_id": receipt_id,
                        "telegram_post": {
                            "channel_id": post.channel_id,
                            "channel_title": channel.get("title", ""),
                            **post.evidence(),
                            **({"photo_artifact_id": photo.id} if photo is not None else {}),
                        },
                    },
                ),
            )
            session.add(
                MarketWakeReceiptRow(
                    id=receipt_id,
                    owner_id=owner_id,
                    agent_id=row.agent_id,
                    thread_id=row.thread_id,
                    payload={"watch_id": row.id, "run_id": run.id},
                )
            )
            row.state = {**row.state, "last_triggered": utcnow().isoformat()}
            row.version += 1
            woken += 1
    return woken


@dataclass
class _Listener:
    task: "asyncio.Task[None]"
    key: tuple[str, tuple[str, ...]]


_listeners: dict[str, _Listener] = {}


async def maintain_telegram_listener(
    db: Database, read_secret: Callable[[str], Awaitable[str]], owner_id: str, artifact_root: Path
) -> None:
    """One listener per owner while the account is linked with chosen channels; a change of
    the session or of the channels starts it again, unlinking stops it."""
    async with db.sessions() as session:
        row = await session.scalar(
            select(IntegrationRow).where(
                IntegrationRow.owner_id == owner_id,
                IntegrationRow.payload["type"].as_string() == "telegram_account",
            )
        )
    chosen: list[dict[str, Any]] = (
        cast(list[dict[str, Any]], row.payload.get("channels") or []) if row else []
    )
    channels = [str(c["id"]) for c in chosen]
    secret_id = str(row.payload.get("secret_id") or "") if row else ""
    current = _listeners.get(owner_id)
    key = (secret_id, tuple(sorted(channels)))
    if configured() is None or not secret_id or not channels:
        if current is not None:
            current.task.cancel()
            _listeners.pop(owner_id, None)
        return
    if current is not None and current.key == key and not current.task.done():
        return
    if current is not None:
        current.task.cancel()
    value = await read_secret(secret_id)

    async def on_post(post: Post) -> None:
        try:
            await wake_for_post(db, owner_id, post, artifact_root, secret_id=secret_id)
        except Exception as error:
            log.warning("telegram_post_wake_failed type=%s", type(error).__name__)

    async def listen() -> None:
        try:
            async with TelegramAccount(value) as telegram:
                await telegram.listen(channels, on_post)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            # The next pass starts it again.
            log.warning("telegram_listener_ended type=%s", type(error).__name__)

    _listeners[owner_id] = _Listener(asyncio.create_task(listen()), key)
