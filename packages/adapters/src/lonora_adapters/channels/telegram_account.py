"""The owner's own Telegram account, read only (VISION Amendment 6).

A narrow client on Telethon (pinned in pyproject.toml). It offers exactly: start the sign-in,
submit the login code, submit the two-step password, sign out, list the owner's channels, read
the recent posts of one channel, and receive the new and edited posts of chosen channels, each
with its photo and the post it replies to. It never sends, joins, leaves, deletes or marks
anything read, and reads no private chat or group: only broadcast channels are listed or read. tests/test_telegram_account.py holds it to that.
The session string is the owner's credential: the caller keeps it in the encrypted store, and
nothing here logs it, the phone number, the code or the password.

On when the operator's Telegram API id and hash are set (``LONORA_TELEGRAM_API_ID``,
``LONORA_TELEGRAM_API_HASH``); they identify the application, not the owner.
"""

import importlib
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from lonora_core.user_error import LonoraError

ID_ENV, HASH_ENV = "LONORA_TELEGRAM_API_ID", "LONORA_TELEGRAM_API_HASH"
POSTS_LIMIT = 50
# The largest image a model provider takes; Telegram's own photos are far smaller.
PHOTO_BYTES = 5 * 1024 * 1024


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
    reply_to: int | None = None
    # A received post only: its photo, and the post of the channel it replies to.
    photo: bytes | None = None
    replied: "Post | None" = None


def _client(session: str) -> Any:
    """A Telethon client on ``session`` (empty: a new sign-in). Tests replace this."""
    telethon: Any = importlib.import_module("telethon")
    sessions: Any = importlib.import_module("telethon.sessions")
    settings = configured()
    if settings is None:
        raise LonoraError("telegram_account_unavailable", 409)
    return telethon.TelegramClient(sessions.StringSession(session), settings[0], settings[1])


def _channel_id(entity: Any) -> str:
    return str(entity.id)


def _post(message: Any, channel_id: str) -> Post:
    return Post(
        channel_id=channel_id,
        post_id=int(message.id),
        date=message.date,
        edited=message.edit_date,
        text=str(message.message or ""),
        has_photo=message.photo is not None,
        reply_to=message.reply_to_msg_id,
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

    async def posts(self, channel_id: str, limit: int = 20) -> list[Post]:
        """The latest posts of one channel the owner follows, newest first."""
        entity = await self._broadcast(channel_id)
        try:
            return [
                _post(message, channel_id)
                async for message in self._telegram.iter_messages(
                    entity, limit=min(limit, POSTS_LIMIT)
                )
            ]
        except Exception as error:
            raise _failure(error) from None

    async def listen(
        self, channel_ids: list[str], on_post: Callable[[Post], Awaitable[None]]
    ) -> None:
        """Calls ``on_post`` for each new and edited post of these channels until the
        connection ends. Nothing missed while disconnected is replayed."""
        events: Any = importlib.import_module("telethon").events
        chats = [await self._broadcast(channel_id) for channel_id in channel_ids]

        async def handler(event: Any) -> None:
            post = _post(event.message, _channel_id(event.chat))
            photo = await self._photo(event.message) if post.has_photo else None
            replied = await self._replied(event.chat, post) if post.reply_to else None
            await on_post(replace(post, photo=photo, replied=replied))

        self._telegram.add_event_handler(handler, events.NewMessage(chats=chats))
        self._telegram.add_event_handler(handler, events.MessageEdited(chats=chats))
        await self._telegram.run_until_disconnected()

    async def _photo(self, message: Any) -> bytes | None:
        """The post's photo, for the agent to see; None when it cannot be read, so the post
        still wakes the agent with its text."""
        try:
            data = await self._telegram.download_media(message, file=bytes)
        except Exception:
            return None
        return data if isinstance(data, bytes) and len(data) <= PHOTO_BYTES else None

    async def _replied(self, chat: Any, post: Post) -> Post | None:
        """The earlier post of the same channel that this one replies to, if it still exists."""
        try:
            async for message in self._telegram.iter_messages(chat, ids=[post.reply_to]):
                return _post(message, post.channel_id) if message is not None else None
        except Exception:
            return None
        return None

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
