"""The viewer document's flags and escaping, and the bridge parsers (09 §9.4.8)."""

import json
from pathlib import Path

from lonora_agent.pages.viewer import (
    page_ask_request,
    page_link_request,
    page_reply_text,
    page_review_sections,
    page_state_request,
    page_viewer_document,
)


def test_document_flags_inset_and_escaping() -> None:
    html = page_viewer_document(
        runtime_js="x='</SCRIPT>'",
        code="a</script>b",
        theme="dark",
        lang="ar-SY",
        images={},
        state={"tab": "b"},
        review=True,
        review_anchor="Plan",
        review_anchor_occurrence=1,
        touch=True,
        reply=False,
        ask=True,
        confirm_actions=False,
        bottom_inset_px=-5,
    )
    assert html.startswith('<!doctype html><html lang="ar" dir="rtl" data-theme="dark"')
    assert ' data-touch data-ask style="--ln-bottom-inset:0px"' in html
    assert "data-reply" not in html and "</SCRIPT>" not in html and "a</script>b" not in html
    assert '"reviewAnchorOccurrence":1' in html and '"state":{"tab":"b"}' in html


def test_document_matches_the_fixture_the_app_builds_from() -> None:
    """The Android host builds the same bytes (page_viewer_document_test.dart reads this file)."""
    cases = json.loads((Path(__file__).parent / "fixtures/pages/viewer_documents.json").read_text())
    for case in cases:
        assert page_viewer_document(**case["inputs"]) == case["html"]


def test_bridge_parsers_refuse_what_the_host_must_not_take() -> None:
    assert page_reply_text("  two \n words ") == "two words"
    assert page_reply_text(True) is None and page_reply_text("x" * 301) is None
    assert page_ask_request({"id": "a", "text": " why? "}) == ("a", "why?")
    assert page_ask_request({"id": "a" * 65, "text": "why"}) is None
    assert page_link_request({"url": "https://example.com/a"}) == "https://example.com/a"
    assert page_link_request({"url": "mailto:a@example.com"}) == "mailto:a@example.com"
    for bad in ("javascript:alert(1)", "https:///x", "file:///etc/passwd", "intent://x"):
        assert page_link_request({"url": bad}) is None, bad
    assert page_state_request({"values": {"tab": 1}}) == {"tab": 1}
    assert page_state_request({"values": [1]}) is None
    anchors = [{"section": "A", "sectionOccurrence": 0}, {"section": "", "sectionOccurrence": 0}]
    assert page_review_sections(
        {"anchors": anchors + [{"section": "B", "sectionOccurrence": True}]}
    ) == [{"section": "A", "sectionOccurrence": 0}]
