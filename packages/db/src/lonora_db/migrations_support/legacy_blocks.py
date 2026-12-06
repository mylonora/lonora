"""Historical v1 messages as v2 blocks (11 §3.6.1), and the export of their v1 rich content.

The only v2 code that reads the v1 GenUI and visual shapes, as plain JSON, never through
their deleted contracts. Deleted with the contract release (9.7).
"""

import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import IO, Any, cast

from lonora_contracts.blocks import MAX_CHART_ROWS, blocks_plain_text, validate_blocks
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.engine import Connection

Json = dict[str, Any]
# A record kind a v2 card's Slot named that v2 deleted (approvals, Settle, mandates, secrets).
_DELETED_SLOTS = frozenset({"trade_approval", "settle", "mandate", "secret"})
_CONTAINERS = frozenset({"card", "column", "row", "grid", "container", "disclosure", "form"})
_TABLE_ROWS = 100
_SPACE = re.compile(r"\s+")


def _dicts(value: Any) -> list[Json]:
    """The objects of a stored JSON list."""
    items = cast(list[Any], value) if isinstance(value, list) else []
    return [cast(Json, item) for item in items if isinstance(item, dict)]


def _normalize(value: str) -> str:
    return _SPACE.sub(" ", value).strip()


def _text_block(value: str) -> Json:
    return {"kind": "text", "text": value}


def _file_block(artifact_id: str, artifacts: Mapping[str, Json]) -> Json | None:
    artifact = artifacts.get(artifact_id)
    if artifact is None:
        return None
    mime = str(artifact.get("media_type") or artifact.get("mime_type") or "")
    kind = "image" if mime.startswith("image/") else "file"
    name = str(artifact.get("name") or artifact_id)
    return {"kind": kind, "artifact_id": artifact_id, "name": name, "mime_type": mime}


def _scalar(value: Any, document: Json) -> str:
    """A v1 display value: a literal, or a reference to its document's facts or state."""
    if isinstance(value, dict):
        ref = cast(Json, value)
        if "fact" in ref:
            fact = cast(Json, document.get("facts") or {}).get(str(ref["fact"]))
            return _scalar(cast(Json, fact).get("value") if isinstance(fact, dict) else None, {})
        if "state" in ref:
            return _scalar(cast(Json, document.get("state") or {}).get(str(ref["state"])), {})
        if ref.get("op") == "concat":
            return "".join(_scalar(arg, document) for arg in cast(list[Any], ref.get("args", [])))
        return ""
    if value is None or isinstance(value, list):
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _cell(value: Any) -> str:
    return _scalar(value, {}).replace("|", "\\|").replace("\n", " ")


def _markdown_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "|" + "---|" * len(headers),
        *("| " + " | ".join(row) + " |" for row in rows),
    ]
    return "\n".join(lines)


@dataclass
class _Walk:
    document: Json
    lines: list[str] = field(default_factory=lambda: list[str]())
    extra: list[Json] = field(default_factory=lambda: list[Json]())


def _visual_node(raw: Any, walk: _Walk, artifacts: Mapping[str, Json]) -> None:
    if not isinstance(raw, dict):
        return
    node = cast(Json, raw)
    kind = node.get("type")
    label = str(node.get("label") or "")
    children = cast(list[Any], node.get("children") or [])
    value = _scalar(node.get("value"), walk.document)
    words = str(node.get("text") or "") or value
    if kind == "heading":
        walk.lines.append(f"## {words}")
    elif kind == "text":
        walk.lines.append(words)
    elif kind == "metric":
        walk.lines.append(f"{label}: {value}{_scalar(node.get('unit'), walk.document)}")
    elif kind == "badge":
        walk.lines.append(f"[{words or label}]")
    elif kind == "progress":
        walk.lines.append(f"{label}: {value} / {_scalar(node.get('maximum', 100), {})}")
    elif kind == "table":
        fields = [cast(Json, f) for f in cast(list[Any], node.get("fields") or [])]
        rows = [cast(Json, r) for r in cast(list[Any], node.get("rows") or [])][:_TABLE_ROWS]
        if label:
            walk.lines.append(f"### {label}")
        walk.lines.append(
            _markdown_table(
                [_cell(f.get("label")) for f in fields],
                [[_cell(row.get(str(f.get("key")))) for f in fields] for row in rows],
            )
        )
    elif kind == "list":
        if label:
            walk.lines.append(f"### {label}")
        for child in children:
            inner = _Walk(walk.document)
            _visual_node(child, inner, artifacts)
            walk.lines.append("- " + " ".join(inner.lines))
            walk.extra.extend(inner.extra)
    elif kind in ("timeline", "diagram"):
        if label:
            walk.lines.append(f"### {label}")
        names: dict[str, str] = {}
        for vertex in _dicts(node.get("vertices")):
            names[str(vertex.get("id"))] = str(vertex.get("label") or "")
            walk.lines.append(names[str(vertex.get("id"))])
        for edge in _dicts(node.get("edges")):
            source = names.get(str(edge.get("source")), str(edge.get("source")))
            target = names.get(str(edge.get("target")), str(edge.get("target")))
            walk.lines.append(f"{source} → {target}")
        for child in children:
            _visual_node(child, walk, artifacts)
    elif kind == "tabs":
        options = cast(list[Any], node.get("options") or [])
        for option, child in zip(options, children, strict=False):
            name = cast(Json, option).get("label") if isinstance(option, dict) else option
            walk.lines.append(f"### {_scalar(name, {})}")
            _visual_node(child, walk, artifacts)
    elif kind == "chart":
        points = [cast(Json, p) for p in cast(list[Any], node.get("points") or [])]
        if node.get("chart_kind", "line") == "pie":
            if label:
                walk.lines.append(f"### {label}")
            walk.lines.append(
                _markdown_table(
                    ["label", "value"],
                    [[_cell(p.get("label")), _cell(p.get("value"))] for p in points],
                )
            )
        else:
            mark = "barY" if node.get("chart_kind") == "bar" else "lineY"
            walk.extra.append(
                {
                    "kind": "chart",
                    "name": label or "Chart",
                    "spec": {"marks": [{"type": mark, "x": "label", "y": "value"}]},
                    "data": points,
                }
            )
    elif kind == "image":
        block = _file_block(str(node.get("artifact_id") or ""), artifacts)
        if block is not None:
            walk.extra.append(block)
    elif kind in _CONTAINERS:
        if label:
            walk.lines.append(f"### {label}")
        for child in children:
            _visual_node(child, walk, artifacts)
    # Controls (button, select, checkbox, slider, input, divider, icon) carry no content.


def _card_text(document: Json) -> str:
    """A v2 GenUI card: its title, subtitle, fallback, reason and resolved facts."""
    lines = [f"**{document['title']}**"] if document.get("title") else []
    lines += [str(document[key]) for key in ("sub", "fallback", "why") if document.get(key)]
    for key, raw in cast(Json, document.get("facts") or {}).items():
        if not isinstance(raw, dict) or cast(Json, raw).get("value") is None:
            continue
        fact = cast(Json, raw)
        line = f"{key}: {_scalar(fact['value'], {})}"
        where = [str(fact[k]) for k in ("source", "observed_at") if fact.get(k)]
        lines.append(f"{line} ({', '.join(where)})" if where else line)
    if any(
        b.get("type") == "Slot" and b.get("card") in _DELETED_SLOTS
        for b in _dicts(document.get("blocks"))
    ):
        lines.append("(card no longer available)")
    return "\n".join(lines)


def _call_text(part: Json) -> str:
    if part.get("missed"):
        return "Missed call"
    direction = "Incoming" if part.get("direction") == "incoming" else "Outgoing"
    seconds = part.get("duration_seconds")
    minutes = max(1, round(seconds / 60)) if isinstance(seconds, int | float) else 1
    return f"{direction} call, {minutes} min"


def _part_blocks(raw: Any, artifacts: Mapping[str, Json]) -> list[Json]:
    if not isinstance(raw, dict):
        return []
    part = cast(Json, raw)
    kind = part.get("type")
    if kind == "text":
        return [_text_block(str(part.get("text") or ""))]
    if kind == "voice":
        block = _file_block(str(part.get("artifact_id") or ""), artifacts)
        if block is not None:
            block["kind"] = "file"  # audio is a file, never an image
        return [block] if block else []
    if kind == "call":
        return [{"kind": "meta", "text": _call_text(part)}]
    if kind == "command":
        argument = str(part.get("argument") or "")
        name = f"skill {part.get('skill_name') or ''}" if part.get("name") == "skill" else ""
        command = name or str(part.get("name") or "")
        return [_text_block(f"/{command} {argument}".strip())]
    if kind == "ui":
        document = part.get("document")
        if not isinstance(document, dict):
            return []
        doc = cast(Json, document)
        if doc.get("v") == 2:
            return [_text_block(_card_text(doc))]
        walk = _Walk(doc)
        _visual_node(doc.get("root"), walk, artifacts)
        words = "\n\n".join(line for line in walk.lines if line)
        return [_text_block(words), *walk.extra]
    words = part.get("text")
    return [_text_block(words)] if isinstance(words, str) else []


def _valid(block: Json) -> Json:
    """The block, or its Markdown text form when it fails the strict v2 union."""
    try:
        validate_blocks([block], system=False)
        return block
    except (ValidationError, ValueError):
        if block.get("kind") == "chart":
            rows = cast(list[Json], block.get("data") or [])[:MAX_CHART_ROWS]
            body = [[_cell(r.get("label")), _cell(r.get("value"))] for r in rows]
            return _text_block(f"### {block['name']}\n" + _markdown_table(["label", "value"], body))
        return _text_block(blocks_plain_text([block]) or json.dumps(block, ensure_ascii=False))


def legacy_blocks(row: Mapping[str, Any], artifacts: Mapping[str, Json]) -> list[Json]:
    """The v2 blocks of one stored v1 message (``content``, ``rich_content``,
    ``attachment_ids``). [artifacts] maps an artifact id to its payload (name, media type)."""
    content = str(row.get("content") or "")
    rich = row.get("rich_content")
    parts = cast(Json, rich).get("parts") if isinstance(rich, dict) else None
    blocks: list[Json] = []
    if isinstance(parts, list):
        for part in cast(list[Any], parts):
            blocks += _part_blocks(part, artifacts)
    blocks = [b for b in blocks if b["kind"] != "text" or b["text"].strip()]
    if _normalize(content) and _normalize(content) not in _normalize(blocks_plain_text(blocks)):
        blocks.insert(0, _text_block(content))
    shown = {b.get("artifact_id") for b in blocks if b["kind"] in ("image", "file")}
    for artifact_id in cast(list[Any], row.get("attachment_ids") or []):
        if artifact_id not in shown:
            block = _file_block(str(artifact_id), artifacts)
            if block is not None:
                blocks.append(block)
    return [_valid(block) for block in blocks]


@dataclass
class BackfillReport:
    converted: int = 0
    # Messages whose text the blocks do not keep (P-8); ids only, never content.
    unpreserved: list[str] = field(default_factory=lambda: list[str]())


def _artifacts(connection: Connection, ids: set[str]) -> dict[str, Json]:
    if not ids:
        return {}
    rows = connection.execute(
        text("SELECT id, payload FROM ln_artifacts WHERE id = ANY(:ids)"), {"ids": list(ids)}
    )
    return {row.id: _json(row.payload) or {} for row in rows}


def _json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def backfill_message_blocks(connection: Connection, *, batch: int = 500) -> BackfillReport:
    """Gives every non-tool message without blocks its ``legacy_blocks`` and v2 author fields,
    in batches by id. Idempotent and resumable: rows that already have blocks are skipped.
    Content is never rewritten; a row whose text the blocks would lose is reported and kept
    without blocks."""
    report = BackfillReport()
    after = ""
    while True:
        rows = connection.execute(
            text(
                """SELECT id, role, content, rich_content, attachment_ids, agent_id, origin
                FROM ln_messages WHERE id > :after AND blocks IS NULL AND role <> 'tool'
                ORDER BY id LIMIT :batch"""
            ),
            {"after": after, "batch": batch},
        ).all()
        if not rows:
            return report
        after = rows[-1].id
        ids: set[str] = set()
        for row in rows:
            ids.update(str(a) for a in cast(list[Any], _json(row.attachment_ids) or []))
            rich = _json(row.rich_content)
            parts = _dicts(cast(Json, rich).get("parts")) if isinstance(rich, dict) else []
            ids.update(str(part["artifact_id"]) for part in parts if part.get("artifact_id"))
        artifacts = _artifacts(connection, ids)
        for row in rows:
            values = {
                "content": row.content,
                "rich_content": _json(row.rich_content),
                "attachment_ids": _json(row.attachment_ids),
            }
            blocks = legacy_blocks(values, artifacts)
            if _normalize(row.content) not in _normalize(blocks_plain_text(blocks)):
                report.unpreserved.append(row.id)
                continue
            author = {"user": "user", "assistant": "agent", "agent": "agent"}.get(
                row.role, "system"
            )
            connection.execute(
                text(
                    """UPDATE ln_messages SET blocks = CAST(:blocks AS JSONB),
                        role = CASE WHEN role = 'assistant' THEN 'agent' ELSE role END,
                        author_kind = :author,
                        author_agent_id = CASE WHEN :agent THEN agent_id END,
                        automated = automated OR origin IN ('ui_submit', 'ui_follow_up')
                    WHERE id = :id AND blocks IS NULL"""
                ),
                {
                    "blocks": json.dumps(blocks, ensure_ascii=False),
                    "author": author,
                    "agent": author == "agent",
                    "id": row.id,
                },
            )
            report.converted += 1


def legacy_rich_content(connection: Connection, *, space_id: str | None = None) -> Iterator[Json]:
    """The v1 rich content of every message that has any, for ``legacy_rich_content.jsonl``:
    the deployment backup (all spaces) or one account's data export ([space_id])."""
    where = "(m.rich_content IS NOT NULL OR m.ui_submit IS NOT NULL OR m.ui_state IS NOT NULL)"
    if space_id is not None:
        where += " AND m.space_id = :space"
    rows = connection.execute(
        text(
            f"""SELECT m.id, m.thread_id, m.created_at, m.rich_content, m.ui_submit, m.ui_state
            FROM ln_messages m WHERE {where} ORDER BY m.thread_id, m.seq"""
        ),
        {"space": space_id},
    )
    for row in rows:
        created: datetime = row.created_at
        yield {
            "message_id": row.id,
            "thread_id": row.thread_id,
            "created_at": created.isoformat(),
            "rich_content": _json(row.rich_content),
            "ui_submit": _json(row.ui_submit),
            "ui_state": _json(row.ui_state),
        }


def write_legacy_rich_content(
    connection: Connection, out: IO[str], *, space_id: str | None = None
) -> int:
    """Writes ``legacy_rich_content.jsonl`` to [out]; returns the number of rows."""
    count = 0
    for record in legacy_rich_content(connection, space_id=space_id):
        out.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        count += 1
    return count
