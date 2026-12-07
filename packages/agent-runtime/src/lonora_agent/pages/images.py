"""Page pictures (09 §9.4.2): turned upright, scaled to at most 1600 px, stored once per
page as WebP under pages/<page id>/<hash>.webp."""

import asyncio
import hashlib
import io
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from lonora_contracts.pages import (
    PAGE_IMAGE_MAX_EDGE,
    PAGE_IMAGE_SOURCE_MAX_BYTES,
    PAGE_IMAGE_WEBP_QUALITY,
)
from lonora_core.user_error import LonoraError
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..computer.homes import AgentHomeStore

FORMATS = frozenset({"PNG", "JPEG", "GIF", "WEBP"})


@dataclass(frozen=True)
class PageImage:
    hash: str
    width: int
    height: int
    data: bytes


def page_image(raw: bytes) -> PageImage:
    if len(raw) > PAGE_IMAGE_SOURCE_MAX_BYTES:
        raise LonoraError("page_image_too_large", 413)
    try:
        with Image.open(io.BytesIO(raw)) as source:
            if source.format not in FORMATS:
                raise LonoraError("page_image_unsupported", 415)
            image = ImageOps.exif_transpose(source)
            image.thumbnail((PAGE_IMAGE_MAX_EDGE, PAGE_IMAGE_MAX_EDGE))
            if image.mode not in ("RGB", "RGBA"):
                image = image.convert("RGBA")
            out = io.BytesIO()
            image.save(out, "WEBP", quality=PAGE_IMAGE_WEBP_QUALITY)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise LonoraError("page_image_unsupported", 415) from None
    data = out.getvalue()
    return PageImage(hashlib.sha256(data).hexdigest(), image.width, image.height, data)


def _spill(data: bytes) -> Path:
    with tempfile.NamedTemporaryFile(delete=False, suffix=".webp") as temp:
        temp.write(data)
    return Path(temp.name)


def image_key(page_id: str, digest: str) -> str:
    return f"pages/{page_id}/{digest}.webp"


async def store_image(
    session: AsyncSession, objects: AgentHomeStore, page_id: str, space_id: str, image: PageImage
) -> str:
    """The stored picture's hash; the same picture on the same page is stored once."""
    key = image_key(page_id, image.hash)
    inserted = await session.scalar(
        text("""INSERT INTO ln_page_images (id, page_id, space_id, hash, mime_type, width,
                height, size, storage_key)
            VALUES (:id, :page, :space, :hash, 'image/webp', :width, :height, :size, :key)
            ON CONFLICT (page_id, hash) DO NOTHING RETURNING id"""),
        {
            "id": str(uuid.uuid4()),
            "page": page_id,
            "space": space_id,
            "hash": image.hash,
            "width": image.width,
            "height": image.height,
            "size": len(image.data),
            "key": key,
        },
    )
    if inserted is not None:
        spilled = await asyncio.to_thread(_spill, image.data)
        await objects.put(key, spilled)
        await asyncio.to_thread(spilled.unlink, missing_ok=True)
    return image.hash


def _read_spilled(path: Path) -> bytes:
    try:
        return path.read_bytes()
    finally:
        path.unlink(missing_ok=True)


async def read_image(
    session: AsyncSession, objects: AgentHomeStore, page_id: str, digest: str
) -> bytes | None:
    """A stored picture of the page, or None when the page has no picture with that hash."""
    key = await session.scalar(
        text("SELECT storage_key FROM ln_page_images WHERE page_id = :page AND hash = :hash"),
        {"page": page_id, "hash": digest},
    )
    if key is None:
        return None
    spilled = await asyncio.to_thread(_spill, b"")
    await objects.get(key, spilled)
    return await asyncio.to_thread(_read_spilled, spilled)
