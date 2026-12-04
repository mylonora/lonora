import math
from typing import Any

import httpx
from lonora_contracts.domain import Contract
from lonora_contracts.runs import Lease
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from lonora_db.events import emit
from lonora_db.runs import require_lease
from lonora_db.schema import SemanticMemoryRow
from lonora_db.transactions import SettingsRepository, owned_agent
from lonora_providers.credentials import ProviderCredentials
from lonora_session.idempotency import stable_id
from pydantic import ConfigDict, Field

from .conversation import ConversationRecallScope

AUTOMATIC_RECALL_SEMANTIC_TIMEOUT_SECONDS = 1.5
MAX_EXPERIENCE_LESSON_CHARS = 550


class Experience(Contract):
    model_config = ConfigDict(str_strip_whitespace=True)

    observation: str = Field(
        min_length=1,
        max_length=400,
        description="What you actually observed. Distinguish the record from your interpretation.",
    )
    evidence_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        description="A run, message, decision, operation, or artifact reference if available.",
    )
    applicability: str = Field(
        min_length=1,
        max_length=300,
        description="Where the lesson might apply and where it would not.",
    )
    uncertainty: str = Field(
        min_length=1,
        max_length=200,
        description="What remains uncertain or would disconfirm the lesson.",
    )

    def note(self, lesson: str) -> str:
        reference = f"\nEvidence: {self.evidence_ref}" if self.evidence_ref else ""
        return (
            f"Lesson: {lesson.strip()}\nObserved: {self.observation}{reference}\n"
            f"Applies when: {self.applicability}\nUncertainty: {self.uncertainty}"
        )


def cosine_similarity(first: list[float], second: list[float]) -> float:
    if not first or len(first) != len(second) or any(not math.isfinite(v) for v in first + second):
        raise LonoraError("invalid_embedding")
    first_norm, second_norm = math.hypot(*first), math.hypot(*second)
    if not math.isfinite(first_norm) or not math.isfinite(second_norm):
        raise LonoraError("invalid_embedding")
    if not first_norm or not second_norm:
        return 0.0
    return sum((a / first_norm) * (b / second_norm) for a, b in zip(first, second, strict=True))


async def embed_text(credentials: ProviderCredentials, model: str, text: str) -> list[float]:
    token = await credentials.resolve("openai")
    try:
        async with httpx.AsyncClient(timeout=45) as client:
            response = await client.post(
                "https://api.openai.com/v1/embeddings",
                headers={"Authorization": "Bearer " + token},
                json={"model": model, "input": text[:24000]},
            )
            response.raise_for_status()
            vector = [float(value) for value in response.json()["data"][0]["embedding"]]
        if not vector or len(vector) > 8192 or any(not math.isfinite(value) for value in vector):
            raise ValueError()
        return vector
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError, OverflowError):
        raise LonoraError("semantic_source_unavailable", 502) from None


async def retrieve_memory(
    db: Database,
    credentials: ProviderCredentials,
    owner_id: str,
    agent_id: str,
    query: str,
    *,
    conversation_scope: ConversationRecallScope | None = None,
) -> str:
    from .evidence import render_evidence, retrieve_evidence

    return render_evidence(
        await retrieve_evidence(
            db,
            credentials,
            owner_id,
            agent_id,
            query,
            conversation_scope=conversation_scope,
            semantic_timeout_seconds=AUTOMATIC_RECALL_SEMANTIC_TIMEOUT_SECONDS,
        )
    )


async def index_note(
    db: Database,
    credentials: ProviderCredentials,
    owner_id: str,
    agent_id: str,
    text: str,
    title: str | None = None,
    replaces: str | None = None,
    written_by: dict[str, str] | None = None,
    *,
    experience: Experience | None = None,
    lease: Lease | None = None,
) -> dict[str, Any]:
    """Index one note; ``replaces`` (the owner's edit) removes that note of the same agent in
    the same transaction, so an edit never leaves both notes or neither.

    With no embedding model configured the note is saved without a vector: recall finds it by
    its words, and embeddings only re-rank (mandate 13.1: no hidden switch). Experiences
    use local word recall. Their origin identifies the run that authored the lesson.
    The observation and any reference in the note are the agent's account of its evidence.
    """
    if not text.strip():
        raise LonoraError("memory_note_required")
    if len(text) > 24000:
        raise LonoraError("memory_too_large", 413)
    if experience is not None:
        if lease is None:
            raise LonoraError("experience_requires_run", 409)
        if len(text.strip()) > MAX_EXPERIENCE_LESSON_CHARS:
            raise LonoraError("experience_lesson_too_long", 422)
        text = experience.note(text)
    model = None
    if experience is None:
        async with db.sessions() as session:
            await owned_agent(session, owner_id, agent_id)
            config = await SettingsRepository().get(session, "semantic_memory")
            if config.get("enabled") and config.get("model"):
                model = str(config["model"])
    vector = await embed_text(credentials, model, text) if model else []
    document_id = (
        stable_id("experience:" + agent_id, text)
        if experience is not None
        else stable_id(agent_id, (model or "") + ":" + text)
    )
    async with db.sessions() as session, session.begin():
        origin = None
        if experience is not None and lease is not None:
            run = await require_lease(session, lease, lock=True)
            if run.agent_id != agent_id:
                raise LonoraError("experience_agent_mismatch", 403)
            written_by = {"agent_id": run.agent_id, "run_id": run.id}
            origin = {"trigger": run.trigger, "thread_id": run.thread_id}
        # Serialize duplicate creation even if the matching note does not exist yet.
        await owned_agent(session, owner_id, agent_id, lock=True)
        row = await session.get(SemanticMemoryRow, document_id, with_for_update=True)
        if row is None:
            row = SemanticMemoryRow(
                id=document_id,
                owner_id=owner_id,
                agent_id=agent_id,
                payload={
                    "text": text,
                    "embedding": vector,
                    "model": model,
                    **({"experience": origin} if origin is not None else {}),
                    **({"title": title} if title is not None else {}),
                    # Which agent and run wrote a note from chat; none for the owner's own.
                    **({"written_by": written_by} if written_by else {}),
                },
            )
            session.add(row)
            emit(
                session,
                owner_id,
                "knowledge_notes.updated" if replaces else "knowledge_notes.created",
                agent_id=agent_id,
                payload={"id": document_id, **({"written_by": written_by} if written_by else {})},
            )
        elif title is not None and row.payload.get("title") != title:
            # The owner's name for the note in «المعرفة»; recall reads the text only.
            row.payload = {**row.payload, "title": title}
            row.version += 1
        if replaces and replaces != document_id:
            old = await session.get(SemanticMemoryRow, replaces, with_for_update=True)
            if old is None or old.owner_id != owner_id or old.agent_id != agent_id:
                raise LonoraError("knowledge_note_not_found", 404)
            if experience is not None and not old.payload.get("experience"):
                raise LonoraError("experience_cannot_replace_knowledge_note", 409)
            await session.delete(old)
            # The replaced note leaves a trace, even when the new text matched a note that
            # already existed (then no created or updated event is written).
            emit(
                session,
                owner_id,
                "knowledge_notes.deleted",
                agent_id=agent_id,
                payload={
                    "id": replaces,
                    "text": str(old.payload.get("text", ""))[:8000],
                    "replaced_by": document_id,
                    **({"written_by": written_by} if written_by else {}),
                },
            )
        return {"id": document_id, "indexed": True}
