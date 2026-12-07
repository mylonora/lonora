"""Files a run posts with its reply (09 §7 `attach_file`, §9.4.9 `app`): an `ln_artifacts` row and
its file, plus the block the reply shows. The row's id comes from the run and the tool call, so a
replayed call finds its own row; the reply gets the run's blocks when the run completes."""

import hashlib
import uuid
from pathlib import Path
from typing import Any, cast

from lonora_core.attachments import safe_filename, write_artifact_file
from lonora_core.user_error import LonoraError
from lonora_db.artifacts import ArtifactRepository
from lonora_db.client import Database
from lonora_db.schema import ArtifactRow
from lonora_security.runtime_storage import confined_path
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

RUN_ARTIFACT_MAX_BYTES = 50 * 1024 * 1024
_NAMESPACE = uuid.UUID("6f1c7a52-5f2e-4d8e-9a43-1b0c4e7d2a90")


async def store_run_artifact(
    db: Database,
    root: Path,
    *,
    run_id: str,
    call_id: str,
    agent_id: str,
    thread_id: str,
    name: str,
    content: bytes,
    media_type: str,
    block: dict[str, Any],
    hidden: bool = False,
) -> str:
    """The artifact's id; `block` with `artifact_id` filled goes into the run's reply. A hidden
    artifact stays out of the Files list."""
    if len(content) > RUN_ARTIFACT_MAX_BYTES:
        raise LonoraError("attachment_too_large", 413)
    name = safe_filename(name)
    artifact_id = str(uuid.uuid5(_NAMESPACE, f"{run_id}:{call_id}"))
    key = f"{artifact_id}/{name}"
    digest = hashlib.sha256(content).hexdigest()
    payload = {
        "name": name,
        "key": key,
        "media_type": media_type,
        "size": len(content),
        "sha256": digest,
    }
    async with db.sessions.begin() as session:
        owner_id = await session.scalar(
            text("SELECT owner_id FROM ln_agents WHERE id = :id"), {"id": agent_id}
        )
        if owner_id is None:
            raise LonoraError("agent_not_found", 404)
        row = await session.get(ArtifactRow, artifact_id)
        if row is None:
            row = await ArtifactRepository().create(
                session,
                owner_id,
                payload,
                agent_id=agent_id,
                thread_id=thread_id,
                resource_id=artifact_id,
            )
        elif row.payload != payload:
            raise LonoraError("artifact_nonce_conflict", 409)
        row.state = {
            **row.state,
            "producer_run_id": run_id,
            "producer_call_id": call_id,
            "block": {**block, "artifact_id": artifact_id},
            **({"internal_tool_result": True} if hidden else {}),
        }
        write_artifact_file(confined_path(root, key), content, digest)
    return artifact_id


async def run_artifact_blocks(session: AsyncSession, run_id: str) -> list[dict[str, Any]]:
    """The blocks of the files the run posted, in the order it posted them."""
    rows = await session.scalars(
        select(ArtifactRow)
        .where(ArtifactRow.state["producer_run_id"].as_string() == run_id)
        .order_by(ArtifactRow.created_at, ArtifactRow.id)
    )
    return [
        cast(dict[str, Any], row.state["block"])
        for row in rows
        if isinstance(row.state.get("block"), dict)
    ]
