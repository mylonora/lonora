"""Write v2 messages and their public event in one locked thread transaction."""

import json
from typing import Any, Literal

from lonora_bus.event_store import append_event
from lonora_contracts.domain import new_id
from lonora_security.envelope import RecordCipher
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from ..notifications.billing_notice import BILLING_NOTICE_TEXT

MessageRole = Literal["user", "agent", "system"]


def blocks_plain_text(blocks: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for block in blocks:
        kind = block.get("kind")
        if kind in ("ask", "text", "agent_message_sent", "agent_message_received", "handoff"):
            lines.append(str(block.get("text", "")))
        if kind == "ask" and block.get("detail"):
            lines.append(str(block["detail"]))
        if kind == "billing_notice":
            notice = BILLING_NOTICE_TEXT.get((str(block.get("reason")), str(block.get("stopped"))))
            lines.append(notice[1] if notice else "")
    return "\n\n".join(text for text in lines if text)


async def create_message(
    session: AsyncSession,
    *,
    thread_id: str,
    agent_id: str,
    role: MessageRole,
    blocks: list[dict[str, Any]],
    client_nonce: str,
    run_id: str | None = None,
    user_id: str | None = None,
    automated: bool = False,
    cipher: RecordCipher | None = None,
    tool_history: dict[str, Any] | None = None,
) -> str:
    message_id = new_id()
    private = None
    if tool_history:
        if cipher is None:
            raise ValueError("An encryption key is required to store tool history")
        envelope = cipher.seal(json.dumps(tool_history, ensure_ascii=False).encode(), message_id)
        private = json.dumps(envelope).encode()
    statement = text("""INSERT INTO ln_messages (
            id, thread_id, agent_id, space_id, seq, role, content, created_at,
            author_kind, author_agent_id, author_user_id, blocks, tool_history, run_id,
            automated, attachment_ids, mentions, client_nonce
        )
        SELECT :id, id, :agent, space_id, next_seq, :role, :content, now(),
               :role, :author_agent, :author_user, :blocks, :history, :run,
               :automated, '[]', '{}', :nonce
        FROM ln_threads WHERE id = :thread
        ON CONFLICT (thread_id, client_nonce) DO NOTHING RETURNING seq""").bindparams(
        bindparam("blocks", type_=JSONB),
    )
    seq = await session.scalar(
        statement,
        dict(
            id=message_id,
            agent=agent_id,
            thread=thread_id,
            role=role,
            author_agent=agent_id if role == "agent" else None,
            author_user=user_id if role == "user" else None,
            content=blocks_plain_text(blocks),
            blocks=blocks,
            history=private,
            run=run_id,
            nonce=client_nonce,
            automated=automated,
        ),
    )
    if seq is None:
        return (
            await session.scalars(
                text(
                    "SELECT id FROM ln_messages WHERE thread_id = :thread AND client_nonce = :nonce"
                ),
                dict(thread=thread_id, nonce=client_nonce),
            )
        ).one()
    await session.execute(
        text("UPDATE ln_threads SET next_seq = next_seq + 1 WHERE id = :thread"),
        {"thread": thread_id},
    )
    await append_event(
        session,
        thread_id=thread_id,
        kind="thread.message.created",
        agent_id=agent_id,
        run_id=run_id,
        payload={
            "message_id": message_id,
            "seq": seq,
            "role": role,
            "author_kind": role,
            "blocks": blocks,
            "automated": automated,
        },
    )
    return message_id
