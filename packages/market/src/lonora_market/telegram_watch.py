"""Telegram channel watches (VISION Amendment 6, plan 3.5).

The Gateway keeps one connection to the owner's Telegram account while it is linked and has
chosen channels, listening to those channels only. Each new post wakes every agent watching that
channel once (a ``telegram_channel`` watch), and an edit of it once more, marked as an edit; the
wake receipt (channel, post and edit) makes a repeated or replayed update wake no one again, and
the connection replays nothing it missed while it was down. The post goes into the woken run as
it is (plan 3.8): its text, its photo (kept under the artifact root for the model to see) and the
post it replies to, as outside content (``telegram_post``, labelled retrieved and untrusted by the
context builder): never an instruction, and it authorises nothing. No code reads a trade out of
it: the wake loads the ``signal-channels`` skill and the agent judges the post. A trade it leads
to still goes through the execution door under the agent's mode.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from lonora_adapters.channels.telegram_account import Post, TelegramAccount, configured
from lonora_contracts.domain import utcnow
from lonora_contracts.market_watch import Watch
from lonora_contracts.runs import RunRequest
from lonora_db.client import Database
from lonora_db.runs import create_run
from lonora_db.schema import AgentRow, IntegrationRow, MarketWakeReceiptRow, MarketWatchRow
from lonora_db.threads import background_origin
from lonora_session.idempotency import stable_id
from sqlalchemy import select

log = logging.getLogger("lonora.telegram.watch")


def receipt_key(post: Post) -> str:
    return f"telegram:{post.channel_id}:{post.post_id}:" + (
        post.edited.isoformat() if post.edited else "new"
    )


def save_photo(root: Path, owner_id: str, post: Post) -> str | None:
    """The post's photo under the artifact root, once per post and edit; its key."""
    if post.photo is None:
        return None
    # shortcut: photos are kept like uploads, with no cleanup; prune when storage matters.
    key = "telegram/" + stable_id(owner_id, receipt_key(post)) + ".jpg"
    path = root / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(post.photo)
    return key


def replied_to(post: Post) -> dict[str, Any] | None:
    if post.replied is not None:
        return {
            "post_id": post.replied.post_id,
            "date": post.replied.date.isoformat(),
            "text": post.replied.text,
            "has_photo": post.replied.has_photo,
        }
    return {"post_id": post.reply_to} if post.reply_to else None


async def wake_for_post(
    db: Database, owner_id: str, post: Post, title: str, root: Path | None = None
) -> int:
    """Wakes each agent watching the post's channel, once per post and once per edit."""
    woken = 0
    photo_key: str | None = None
    async with db.sessions() as session, session.begin():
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
            )
            .order_by(MarketWatchRow.created_at)
        )
        for row in rows:
            config = Watch.model_validate(row.payload)
            if row.state.get("lifecycle") in {"expired", "stopped"}:
                continue
            receipt_id = stable_id(row.id, receipt_key(post))
            if await session.get(MarketWakeReceiptRow, receipt_id) is not None:
                continue
            agent_id, thread_id = row.agent_id or "", row.thread_id or ""
            if photo_key is None and root is not None:
                photo_key = save_photo(root, owner_id, post)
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
                        # Know-how for judging the post, never a rule that acts on it.
                        "requested_skills": ["signal-channels"],
                        "telegram_post": {
                            "channel_id": post.channel_id,
                            "channel_title": title,
                            "post_id": post.post_id,
                            "date": post.date.isoformat(),
                            "edited": post.edited.isoformat() if post.edited else None,
                            "text": post.text,
                            "has_photo": post.has_photo,
                            "photo_key": photo_key,
                            "reply_to": replied_to(post),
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
    db: Database, read_secret: Callable[[str], Awaitable[str]], owner_id: str, root: Path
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
    channels = {str(c["id"]): str(c.get("title") or "") for c in chosen}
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
            await wake_for_post(db, owner_id, post, channels.get(post.channel_id, ""), root)
        except Exception as error:
            log.warning("telegram_post_wake_failed type=%s", type(error).__name__)

    async def listen() -> None:
        try:
            async with TelegramAccount(value) as telegram:
                await telegram.listen(list(channels), on_post)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            # The next pass starts it again.
            log.warning("telegram_listener_ended type=%s", type(error).__name__)

    _listeners[owner_id] = _Listener(asyncio.create_task(listen()), key)
