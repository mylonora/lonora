"""Page links (09 §9.4.4): a page shared by link carries a fresh 43-character token. The row
keeps only its hash; the token itself is sealed in ln_secrets so the owner can copy the link
again. Changing visibility swaps the token in the caller's transaction."""

import hashlib
import secrets
import uuid

from lonora_contracts.pages import SHARE_TOKEN_RE, PageVisibility
from lonora_security.secrets import SecretBox
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def clear_share(session: AsyncSession, page_id: str) -> None:
    secret_id = await session.scalar(
        text("SELECT share_secret_id FROM ln_pages WHERE id = :id"), {"id": page_id}
    )
    await session.execute(
        text("""UPDATE ln_pages SET share_token_hash = NULL, share_secret_id = NULL
            WHERE id = :id"""),
        {"id": page_id},
    )
    if secret_id is not None:
        await session.execute(text("DELETE FROM ln_secrets WHERE id = :id"), {"id": secret_id})


async def set_share(
    session: AsyncSession, box: SecretBox, page_id: str, space_id: str, visibility: PageVisibility
) -> str | None:
    """Sets the visibility; a link always gets a new token, any other choice drops the old."""
    await clear_share(session, page_id)
    token = None
    if visibility == "link":
        token, secret_id = secrets.token_urlsafe(32), str(uuid.uuid4())
        await session.execute(
            text("""INSERT INTO ln_secrets (id, owner_id, space_id, kind, name, ciphertext,
                    cipher_version, updated_at)
                SELECT :id, id, :space, 'page_share', :page, :sealed, 2, now() FROM ln_owners"""),
            {
                "id": secret_id,
                "space": space_id,
                "page": page_id,
                "sealed": box.seal(secret_id, token.encode()),
            },
        )
        await session.execute(
            text("""UPDATE ln_pages SET share_token_hash = :hash, share_secret_id = :secret
                WHERE id = :id"""),
            {"id": page_id, "hash": token_hash(token), "secret": secret_id},
        )
    await session.execute(
        text("UPDATE ln_pages SET visibility = :visibility, updated_at = now() WHERE id = :id"),
        {"id": page_id, "visibility": visibility},
    )
    return token


async def open_share(session: AsyncSession, box: SecretBox, secret_id: str) -> str | None:
    sealed = await session.scalar(
        text("SELECT ciphertext FROM ln_secrets WHERE id = :id"), {"id": secret_id}
    )
    return None if sealed is None else box.open(secret_id, sealed).decode()


async def shared_page_id(session: AsyncSession, token: str) -> str | None:
    """The page a link token opens, while the page is still shared by link."""
    if not SHARE_TOKEN_RE.match(token):
        return None
    return await session.scalar(
        text("SELECT id FROM ln_pages WHERE share_token_hash = :hash AND visibility = 'link'"),
        {"hash": token_hash(token)},
    )
