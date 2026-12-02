"""The owner's own Telegram account, read only (VISION Amendment 6).

A narrow client on Telethon (pinned in pyproject.toml). It offers exactly: start the sign-in,
submit the login code, submit the two-step password, sign out, list the owner's channels, read
the recent posts of one channel, and receive the new and edited posts of chosen channels. It
never sends, joins, leaves, deletes or marks anything read, and reads no private chat or group:
only broadcast channels are listed or read. tests/test_telegram_account.py holds it to that.
The session string is the owner's credential: the caller keeps it in the encrypted store, and
nothing here logs it, the phone number, the code or the password.

On when the operator's Telegram API id and hash are set (``LONORA_TELEGRAM_API_ID``,
``LONORA_TELEGRAM_API_HASH``); they identify the application, not the owner.
"""

import asyncio
import importlib
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from lonora_core.attachments import MAX_OBSERVATION_BYTES
from lonora_core.user_error import LonoraError

ID_ENV, HASH_ENV = "LONORA_TELEGRAM_API_ID", "LONORA_TELEGRAM_API_HASH"
POSTS_LIMIT = 50
IMAGE_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def configured() -> tuple[int, str] | None:
    api_id, api_hash = os.environ.get(ID_ENV, "").strip(), os.environ.get(HASH_ENV, "").strip()
    return (int(api_id), api_hash) if api_id.isdigit() and api_hash else None


@dataclass(frozen=True)
class Channel:
    id: str
    title: str
    username: str | None


@dataclass(frozen=True)
class Post:
    channel_id: str
    post_id: int
    date: datetime
    edited: datetime | None
    text: str
    has_photo: bool
    reply_to_post_id: int | None = None
    album_id: str | None = None
    image: bytes | None = None
    image_media_type: str = "image/jpeg"

    def evidence(self) -> dict[str, int | str | bool | None]:
        return {
            "post_id": self.post_id,
            "date": self.date.isoformat(),
            "edited": self.edited.isoformat() if self.edited else None,
            "text": self.text,
            "has_photo": self.has_photo,
            "reply_to_post_id": self.reply_to_post_id,
            "album_id": self.album_id,
        }


def _client(session: str) -> Any:
    """A Telethon client on ``session`` (empty: a new sign-in). Tests replace this."""
    telethon: Any = importlib.import_module("telethon")
    sessions: Any = importlib.import_module("telethon.sessions")
    settings = configured()
    if settings is None:
        raise LonoraError("telegram_account_unavailable", 409)
    return telethon.TelegramClient(
        sessions.StringSession(session), settings[0], settings[1], sequential_updates=True
    )


def _channel_id(entity: Any) -> str:
    return str(entity.id)


def _photo_size(size: Any) -> int:
    return int(
        getattr(size, "size", 0)
        or max(getattr(size, "sizes", ()), default=0)
        or len(getattr(size, "bytes", b""))
    )


def _failure(error: Exception) -> LonoraError:
    name = type(error).__name__
    codes = {
        "PhoneNumberInvalidError": "telegram_phone_invalid",
        "PhoneCodeInvalidError": "telegram_code_invalid",
        "PhoneCodeExpiredError": "telegram_code_expired",
        "PasswordHashInvalidError": "telegram_password_invalid",
        "FloodWaitError": "telegram_rate_limited",
        "AuthKeyUnregisteredError": "telegram_session_ended",
        "SessionRevokedError": "telegram_session_ended",
    }
    return LonoraError(codes.get(name, "telegram_unavailable"), 409 if name in codes else 502)


class TelegramAccount:
    """One connection on one session string; ``close`` ends it."""

    def __init__(self, session: str = ""):
        self._telegram = _client(session)

    async def __aenter__(self) -> "TelegramAccount":
        await self._telegram.connect()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    def session(self) -> str:
        return str(self._telegram.session.save())

    async def start(self, phone: str) -> str:
        """Sends the login code; returns Telegram's hash of that code request."""
        try:
            sent = await self._telegram.send_code_request(phone)
        except Exception as error:
            raise _failure(error) from None
        return str(sent.phone_code_hash)

    async def code(self, phone: str, code: str, code_hash: str) -> bool:
        """Signs in with the login code; False when the two-step password is still needed."""
        password_needed: Any = importlib.import_module("telethon.errors").SessionPasswordNeededError
        try:
            await self._telegram.sign_in(phone=phone, code=code, phone_code_hash=code_hash)
        except password_needed:
            return False
        except Exception as error:
            raise _failure(error) from None
        return True

    async def password(self, password: str) -> None:
        try:
            await self._telegram.sign_in(password=password)
        except Exception as error:
            raise _failure(error) from None

    async def sign_out(self) -> None:
        try:
            await self._telegram.log_out()
        except Exception as error:
            raise _failure(error) from None

    async def channels(self) -> list[Channel]:
        """The broadcast channels the owner follows; no chat or group."""
        found: list[Channel] = []
        try:
            async for dialog in self._telegram.iter_dialogs():
                if dialog.is_channel and not dialog.is_group:
                    username = getattr(dialog.entity, "username", None)
                    found.append(Channel(_channel_id(dialog.entity), str(dialog.title), username))
        except Exception as error:
            raise _failure(error) from None
        return found

    async def posts(
        self, channel_id: str, limit: int = 20, *, post_id: int | None = None
    ) -> list[Post]:
        """Recent posts in order, or one exact post with its image when available."""
        entity = await self._broadcast(channel_id)
        try:
            filters = (
                {"ids": post_id} if post_id is not None else {"limit": min(limit, POSTS_LIMIT)}
            )
            posts = [
                await self._post(message, channel_id, include_image=post_id is not None)
                async for message in self._telegram.iter_messages(entity, **filters)
                if message is not None
            ]
        except Exception as error:
            raise _failure(error) from None
        return list(reversed(posts))

    async def listen(
        self, channel_ids: list[str], on_post: Callable[[Post], Awaitable[None]]
    ) -> None:
        """Calls ``on_post`` for each new and edited post of these channels until the
        connection ends. Nothing missed while disconnected is replayed."""
        events: Any = importlib.import_module("telethon").events
        chats = [await self._broadcast(channel_id) for channel_id in channel_ids]

        async def handler(event: Any) -> None:
            # Telethon dispatches sequentially so downloads cannot reorder posts and edits.
            await on_post(
                await self._post(event.message, _channel_id(event.chat), include_image=True)
            )

        self._telegram.add_event_handler(handler, events.NewMessage(chats=chats))
        self._telegram.add_event_handler(handler, events.MessageEdited(chats=chats))
        await self._telegram.run_until_disconnected()

    async def _post(self, message: Any, channel_id: str, *, include_image: bool) -> Post:
        photo = message.photo
        document = getattr(message, "document", None)
        mime_type = "image/jpeg" if photo else str(getattr(document, "mime_type", ""))
        has_photo = bool(photo or mime_type in IMAGE_TYPES)
        image = await self._image(message, photo, document) if include_image and has_photo else None
        reply = getattr(message, "reply_to", None)
        peer = getattr(reply, "reply_to_peer_id", None)
        reply_id = (
            getattr(reply, "reply_to_msg_id", None)
            if peer is None or str(getattr(peer, "channel_id", "")) == channel_id
            else None
        )
        album_id = getattr(message, "grouped_id", None)
        return Post(
            channel_id=channel_id,
            post_id=int(message.id),
            date=message.date,
            edited=message.edit_date,
            text=str(message.message or ""),
            has_photo=has_photo,
            reply_to_post_id=reply_id,
            album_id=str(album_id) if album_id else None,
            image=image,
            image_media_type=mime_type,
        )

    async def _image(self, message: Any, photo: Any, document: Any) -> bytes | None:
        try:
            thumb = None
            if photo:
                sizes = [
                    size for size in photo.sizes if 0 < _photo_size(size) <= MAX_OBSERVATION_BYTES
                ]
                if not sizes:
                    return None
                thumb = max(sizes, key=_photo_size).type
            elif not 0 < document.size <= MAX_OBSERVATION_BYTES:
                return None
            async with asyncio.timeout(10):
                data = await self._telegram.download_media(message, file=bytes, thumb=thumb)
        except Exception:
            # A missing or expired Telegram file must not lose the caption or the wake.
            return None
        return data if isinstance(data, bytes) and 0 < len(data) <= MAX_OBSERVATION_BYTES else None

    async def _broadcast(self, channel_id: str) -> Any:
        """The channel among the owner's own dialogs; anything else is refused."""
        try:
            async for dialog in self._telegram.iter_dialogs():
                if (
                    dialog.is_channel
                    and not dialog.is_group
                    and _channel_id(dialog.entity) == channel_id
                ):
                    return dialog.entity
        except Exception as error:
            raise _failure(error) from None
        raise LonoraError("telegram_channel_not_followed", 404)

    async def close(self) -> None:
        await self._telegram.disconnect()
