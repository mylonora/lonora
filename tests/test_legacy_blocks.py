"""Historical v1 messages, GenUI cards and visual documents included, become v2 blocks."""

from lonora_contracts.blocks import blocks_plain_text, validate_blocks
from lonora_db.migrations_support.legacy_blocks import legacy_blocks

ARTIFACTS = {
    "img-1": {"name": "chart.png", "media_type": "image/png"},
    "voice-1": {"name": "note.webm", "media_type": "audio/webm"},
    "doc-1": {"name": "report.pdf", "media_type": "application/pdf"},
}

CARD = {
    "v": 2,
    "kind": "trade",
    "title": "EURUSD buy",
    "sub": "Demo account",
    "fallback": "Buy 0.1 EURUSD at market.",
    "why": "Trend continues",
    "facts": {
        "price": {"value": 1.08, "source": "broker", "observed_at": "10:00"},
        "pending": {"value": None, "source": "broker"},
    },
    "state": {"lots": 0.1},
    "blocks": [{"type": "Slot", "card": "trade_approval", "record": "a1"}],
}

DOCUMENT = {
    "version": 1,
    "mode": "observed",
    "facts": {"equity": {"value": 1200, "source": "broker"}},
    "root": {
        "id": "root",
        "type": "column",
        "children": [
            {"id": "h", "type": "heading", "text": "Weekly"},
            {"id": "m", "type": "metric", "label": "Equity", "value": {"fact": "equity"}},
            {
                "id": "t",
                "type": "table",
                "fields": [{"key": "s", "label": "Symbol"}, {"key": "p", "label": "P/L"}],
                "rows": [{"s": "EURUSD", "p": 12}],
            },
            {
                "id": "l",
                "type": "chart",
                "label": "Balance",
                "chart_kind": "line",
                "points": [{"label": "Mon", "value": 1}, {"label": "Tue", "value": 2}],
            },
            {
                "id": "pie",
                "type": "chart",
                "label": "Mix",
                "chart_kind": "pie",
                "points": [{"label": "FX", "value": 70}],
            },
            {"id": "i", "type": "image", "artifact_id": "img-1"},
            {
                "id": "f",
                "type": "form",
                "children": [{"id": "b", "type": "button", "label": "Send"}],
            },
        ],
    },
}


def test_backfill_genui_v1_v2() -> None:
    rich = {
        "version": 1,
        "parts": [
            {"type": "ui", "document": CARD},
            {"type": "ui", "document": DOCUMENT},
            {"type": "call", "direction": "incoming", "duration_seconds": 125, "missed": False},
            {"type": "command", "name": "skill", "argument": "today", "skill_name": "brief"},
        ],
    }
    blocks = legacy_blocks(
        {"content": "Buy 0.1 EURUSD at market.", "rich_content": rich, "attachment_ids": []},
        ARTIFACTS,
    )
    validate_blocks(blocks, system=False)
    card, document, chart, image, call, command = blocks
    assert card["text"] == (
        "**EURUSD buy**\nDemo account\nBuy 0.1 EURUSD at market.\nTrend continues\n"
        "price: 1.08 (broker, 10:00)\n(card no longer available)"
    )
    assert document["kind"] == "text"
    assert "## Weekly" in document["text"] and "Equity: 1200" in document["text"]
    assert "| Symbol | P/L |" in document["text"] and "| EURUSD | 12 |" in document["text"]
    assert "| FX | 70 |" in document["text"]
    assert "Send" not in document["text"]  # controls carry no content
    assert chart == {
        "kind": "chart",
        "name": "Balance",
        "spec": {"marks": [{"type": "lineY", "x": "label", "y": "value"}]},
        "data": [{"label": "Mon", "value": 1}, {"label": "Tue", "value": 2}],
    }
    assert image == {
        "kind": "image",
        "artifact_id": "img-1",
        "name": "chart.png",
        "mime_type": "image/png",
    }
    assert call == {"kind": "meta", "text": "Incoming call, 2 min"}
    assert command == {"kind": "text", "text": "/skill brief today"}


def test_voice_note_keeps_its_transcript_and_attachments() -> None:
    rich = {
        "version": 1,
        "parts": [{"type": "voice", "artifact_id": "voice-1", "transcript_status": "done"}],
    }
    blocks = legacy_blocks(
        {"content": "Call me at five", "rich_content": rich, "attachment_ids": ["doc-1", "gone"]},
        ARTIFACTS,
    )
    assert [b["kind"] for b in blocks] == ["text", "file", "file"]
    assert blocks[0]["text"] == "Call me at five"
    assert blocks[1]["artifact_id"] == "voice-1" and blocks[2]["name"] == "report.pdf"


def test_plain_and_blank_messages() -> None:
    assert legacy_blocks({"content": "hi", "rich_content": None}, {}) == [
        {"kind": "text", "text": "hi"}
    ]
    assert legacy_blocks({"content": "  ", "rich_content": None}, {}) == []
    missed = {"version": 1, "parts": [{"type": "call", "missed": True}]}
    assert legacy_blocks({"content": "", "rich_content": missed}, {}) == [
        {"kind": "meta", "text": "Missed call"}
    ]


def test_an_oversized_chart_becomes_its_table() -> None:
    points = [{"label": str(i), "value": i} for i in range(5001)]
    node = {"id": "c", "type": "chart", "label": "Ticks", "points": points}
    document = {"version": 1, "mode": "observed", "root": node}
    rich = {"version": 1, "parts": [{"type": "ui", "document": document}]}
    blocks = legacy_blocks({"content": "", "rich_content": rich}, {})
    assert [b["kind"] for b in blocks] == ["text"]
    assert blocks[0]["text"].startswith("### Ticks\n| label | value |")


def test_every_word_of_content_is_kept() -> None:
    rich = {"version": 1, "parts": [{"type": "text", "text": "Part"}]}
    blocks = legacy_blocks({"content": "Fallback words", "rich_content": rich}, {})
    assert "Fallback words" in blocks_plain_text(blocks)
