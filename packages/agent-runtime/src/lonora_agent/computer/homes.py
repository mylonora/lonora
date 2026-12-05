# Derived from Rakazo (Apache-2.0): packages/runtime/src/storage/home-object-store.ts
"""Agent homes (09 §5.5): sealed checkpoints of a computer's home folder.

A checkpoint streams the home archive from the supervisor, seals it in 64 KiB AES-256-GCM
segments bound to (storage id, revision, index, last), stores it under
`homes/<storage_id>/<revision>` and advances `ln_agent_homes.revision` with a compare and
swap. The three earlier revisions are kept. The computer never sees the key, the store or
its credentials: only this process does.
"""

import asyncio
import base64
import hashlib
import hmac
import io
import os
import shutil
import struct
import tarfile
import tempfile
from collections.abc import AsyncIterator, Callable, Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Protocol
from urllib.parse import quote, unquote, urlsplit

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from lonora_db.client import Database
from sqlalchemy import text

from .client import SupervisorClient

SEGMENT = 64 * 2**10
KEPT_REVISIONS = 3
MAGIC = b"LNHOME1\n"
EMPTY = "empty"


class HomeSaveConflict(Exception):
    """Another checkpoint advanced the revision first."""


class HomeTooLarge(Exception):
    """The home is larger than LONORA_HOME_SAVE_MAX_GB; nothing was saved."""


class HomeSealBroken(Exception):
    """A stored archive was altered, truncated or belongs to another revision."""


def home_key(encryption_key: str) -> bytes:
    """The sealing key, derived from LONORA_ENCRYPTION_KEY (a Fernet key)."""
    raw = base64.urlsafe_b64decode(encryption_key)
    return HKDF(SHA256(), 32, None, b"lonora-agent-home").derive(raw)


def _aad(storage_id: str, revision: str, index: int, last: bool) -> bytes:
    return f"{storage_id}\0{revision}\0{index}\0{int(last)}".encode()


class Sealer:
    """Writes `MAGIC` then segments of: length, last flag, nonce, ciphertext and tag."""

    def __init__(self, key: bytes, storage_id: str, revision: str, out: IO[bytes]):
        self.aead, self.storage_id, self.revision, self.out = AESGCM(key), storage_id, revision, out
        self.pending, self.index, self.size = bytearray(), 0, 0
        out.write(MAGIC)

    def _segment(self, plain: bytes, last: bool) -> None:
        nonce = os.urandom(12)
        aad = _aad(self.storage_id, self.revision, self.index, last)
        sealed = self.aead.encrypt(nonce, plain, aad)
        self.out.write(struct.pack("!I?", len(sealed), last) + nonce + sealed)
        self.index += 1

    def feed(self, data: bytes) -> None:
        self.size += len(data)
        self.pending.extend(data)
        while len(self.pending) > SEGMENT:
            self._segment(bytes(self.pending[:SEGMENT]), False)
            del self.pending[:SEGMENT]

    def close(self) -> None:
        self._segment(bytes(self.pending), True)
        self.pending.clear()


def unseal(key: bytes, storage_id: str, revision: str, sealed: IO[bytes]) -> Iterator[bytes]:
    aead = AESGCM(key)
    if sealed.read(len(MAGIC)) != MAGIC:
        raise HomeSealBroken("home_seal_broken")
    index = 0
    while len(header := sealed.read(5)) == 5:
        size, last = struct.unpack("!I?", header)
        nonce, body = sealed.read(12), sealed.read(size)
        try:
            yield aead.decrypt(nonce, body, _aad(storage_id, revision, index, last))
        except (InvalidTag, ValueError):
            raise HomeSealBroken("home_seal_broken") from None
        if last:
            if sealed.read(1):
                raise HomeSealBroken("home_seal_broken")
            return
        index += 1
    raise HomeSealBroken("home_seal_broken")  # truncated before the last segment


def _blocks(file: IO[bytes]) -> Iterator[bytes]:
    while chunk := file.read(2**20):
        yield chunk


async def file_chunks(
    path: Path, segments: Callable[[IO[bytes]], Iterator[bytes]] = _blocks
) -> AsyncIterator[bytes]:
    """The file's contents (through `segments`), read off the event loop."""
    file = await asyncio.to_thread(path.open, "rb")
    try:
        chunks = segments(file)
        while (chunk := await asyncio.to_thread(next, chunks, None)) is not None:
            yield chunk
    finally:
        file.close()


def empty_archive() -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz"):
        pass
    return buffer.getvalue()


class AgentHomeStore(Protocol):
    async def put(self, key: str, source: Path) -> None: ...
    async def get(self, key: str, dest: Path) -> None: ...
    async def delete(self, key: str) -> None: ...


class LocalAgentHomeStore:
    def __init__(self, root: Path):
        self.root = root

    async def put(self, key: str, source: Path) -> None:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, path)

    async def get(self, key: str, dest: Path) -> None:
        await asyncio.to_thread(shutil.copyfile, self.root / key, dest)

    async def delete(self, key: str) -> None:
        (self.root / key).unlink(missing_ok=True)


class ObjectAgentHomeStore:
    """An S3-compatible bucket, named by LONORA_OBJECT_STORE_URL as
    `https://ACCESS_KEY:SECRET@host/bucket?region=REGION` (path-style, SigV4)."""

    def __init__(self, url: str, *, transport: httpx.AsyncBaseTransport | None = None):
        parts = urlsplit(url)
        if parts.scheme not in ("https", "http") or not parts.username or not parts.password:
            raise ValueError("object_store_url_invalid")
        self.access, self.secret = unquote(parts.username), unquote(parts.password)
        if not parts.hostname:
            raise ValueError("object_store_url_invalid")
        self.host = parts.hostname + (f":{parts.port}" if parts.port else "")
        self.bucket = parts.path.strip("/")
        query = dict(p.split("=", 1) for p in parts.query.split("&") if "=" in p)
        self.region = query.get("region", "us-east-1")
        self.http = httpx.AsyncClient(
            base_url=f"{parts.scheme}://{self.host}",
            transport=transport,
            timeout=httpx.Timeout(60.0, read=None, write=None),
        )

    def signed(
        self, method: str, key: str, now: datetime | None = None
    ) -> tuple[str, dict[str, str]]:
        stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
        path = quote(f"/{self.bucket}/{key}", safe="/-_.~")
        headers = f"host:{self.host}\nx-amz-content-sha256:UNSIGNED-PAYLOAD\nx-amz-date:{stamp}\n"
        names = "host;x-amz-content-sha256;x-amz-date"
        request = "\n".join([method, path, "", headers, names, "UNSIGNED-PAYLOAD"])
        scope = f"{stamp[:8]}/{self.region}/s3/aws4_request"
        to_sign = "\n".join(
            ["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(request.encode()).hexdigest()]
        )
        signing = f"AWS4{self.secret}".encode()
        for part in (stamp[:8], self.region, "s3", "aws4_request"):
            signing = hmac.new(signing, part.encode(), hashlib.sha256).digest()
        signature = hmac.new(signing, to_sign.encode(), hashlib.sha256).hexdigest()
        return path, {
            "x-amz-content-sha256": "UNSIGNED-PAYLOAD",
            "x-amz-date": stamp,
            "Authorization": f"AWS4-HMAC-SHA256 Credential={self.access}/{scope}, "
            f"SignedHeaders={names}, Signature={signature}",
        }

    async def put(self, key: str, source: Path) -> None:
        path, headers = self.signed("PUT", key)
        headers["Content-Length"] = str(await asyncio.to_thread(os.path.getsize, source))
        response = await self.http.put(path, content=file_chunks(source), headers=headers)
        response.raise_for_status()

    async def get(self, key: str, dest: Path) -> None:
        path, headers = self.signed("GET", key)
        async with self.http.stream("GET", path, headers=headers) as response:
            response.raise_for_status()
            with dest.open("wb") as out:
                async for chunk in response.aiter_bytes():
                    out.write(chunk)

    async def delete(self, key: str) -> None:
        path, headers = self.signed("DELETE", key)
        response = await self.http.delete(path, headers=headers)
        if response.status_code != 404:
            response.raise_for_status()


def home_store(environ: Mapping[str, str] = os.environ) -> AgentHomeStore:
    url = environ.get("LONORA_OBJECT_STORE_URL")
    if url:
        return ObjectAgentHomeStore(url)
    return LocalAgentHomeStore(Path(environ.get("LONORA_DATA_DIR", ".runtime")) / "home-archives")


def object_key(storage_id: str, revision: str) -> str:
    return f"homes/{storage_id}/{revision}"


class AgentHomes:
    def __init__(
        self,
        db: Database,
        client: SupervisorClient,
        store: AgentHomeStore,
        key: bytes,
        *,
        max_bytes: int = 5 * 2**30,
    ):
        self.db, self.client, self.store, self.key, self.max_bytes = (
            db,
            client,
            store,
            key,
            max_bytes,
        )

    async def _row(self, agent_id: str) -> tuple[str, str]:
        async with self.db.sessions() as session:
            row = (
                await session.execute(
                    text("SELECT storage_id, revision FROM ln_agent_homes WHERE agent_id = :a"),
                    {"a": agent_id},
                )
            ).one()
        return row[0], row[1]

    async def checkpoint(self, agent_id: str) -> str:
        """Save the home as the next revision; the new revision's name."""
        storage_id, revision = await self._row(agent_id)
        new = str(int(revision) + 1) if revision.isdigit() else "1"
        with tempfile.NamedTemporaryFile(delete=False) as spool:
            try:
                sealer = Sealer(self.key, storage_id, new, spool)
                async with self.client.home_archive(agent_id) as chunks:
                    async for chunk in chunks:
                        sealer.feed(chunk)
                        if sealer.size > self.max_bytes:
                            raise HomeTooLarge("home_too_large")
                sealer.close()
                spool.close()
                await self.store.put(object_key(storage_id, new), Path(spool.name))
            finally:
                await asyncio.to_thread(Path(spool.name).unlink, missing_ok=True)
        async with self.db.sessions.begin() as session:
            saved = await session.scalar(
                text("""UPDATE ln_agent_homes SET revision = :new, revision_at = now(), bytes = :bytes
                        WHERE agent_id = :agent AND revision = :old RETURNING agent_id"""),
                dict(new=new, bytes=sealer.size, agent=agent_id, old=revision),
            )
        if saved is None:
            await self.store.delete(object_key(storage_id, new))
            raise HomeSaveConflict("home_save_conflict")
        if int(new) > KEPT_REVISIONS + 1:
            await self.store.delete(object_key(storage_id, str(int(new) - KEPT_REVISIONS - 1)))
        return new

    async def hydrate(self, agent_id: str) -> bool:
        """Replace the live home with the latest revision; False when nothing is saved."""
        storage_id, revision = await self._row(agent_id)
        if revision == EMPTY:
            return False
        with tempfile.TemporaryDirectory() as folder:
            sealed = Path(folder, "sealed")
            await self.store.get(object_key(storage_id, revision), sealed)

            await self.client.restore_home(
                agent_id, file_chunks(sealed, lambda f: unseal(self.key, storage_id, revision, f))
            )
        return True

    async def discard(self, agent_id: str) -> None:
        """Empty the live home and forget its saved revisions (reset)."""
        storage_id, revision = await self._row(agent_id)

        async def empty() -> AsyncIterator[bytes]:
            yield empty_archive()

        await self.client.restore_home(agent_id, empty())
        async with self.db.sessions.begin() as session:
            await session.execute(
                text("""UPDATE ln_agent_homes SET revision = 'empty', revision_at = now(), bytes = 0
                        WHERE agent_id = :agent"""),
                {"agent": agent_id},
            )
        if revision.isdigit():
            for old in range(max(1, int(revision) - KEPT_REVISIONS), int(revision) + 1):
                await self.store.delete(object_key(storage_id, str(old)))
