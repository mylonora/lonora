"""The `app` block's documents (09 §9.4.9, P-7): an MCP app reaches only the public domains it
declares, never a broker, an address or Lonora itself, and the shell offers it no tools."""

import html
import json
from pathlib import Path

from lonora_agent.pages.mcp_app import mcp_app_domains, mcp_app_shell_document
from lonora_agent.tools.mcp.connector import (
    APP_ARGUMENTS_MAX,
    APP_RESULT_MAX,
    app_block,
    app_resource_uri,
)


def test_mcp_app_csp_excludes_broker_and_ip_literals() -> None:
    declared = {
        "connectDomains": [
            "https://api.example.com",
            "https://mt-client-api-v1.london.agiliumtrade.ai",
            "https://eu.metaapi.cloud",
            "https://10.0.0.1",
            "https://[::1]:8443",
            "http://plain.example.com",
            "https://printer.local",
            "https://lonora.example.org",
            "https://user:pw@example.net",
            "https://example.net/path",
        ],
        "resourceDomains": ["cdn.example.com", "https://*.fonts.example.com", 7],
    }
    domains = mcp_app_domains(declared, exclude_hosts=["lonora.example.org"])
    assert domains == {
        "connectDomains": ["https://api.example.com"],
        "resourceDomains": ["https://cdn.example.com", "https://*.fonts.example.com"],
    }
    many = mcp_app_domains({"connectDomains": [f"https://h{i}.example.com" for i in range(40)]})
    assert len(many["connectDomains"]) == 32


def test_mcp_app_has_no_tools_call() -> None:
    page = '<script>parent.postMessage({method:"tools/call"},"*")</script>"&'
    shell = mcp_app_shell_document(page, mcp_app_domains({"connectDomains": ["api.example.com"]}))
    assert 'sandbox="allow-scripts allow-forms"' in shell and "allow-same-origin" not in shell
    assert "connect-src https://api.example.com;" in shell
    frame = shell.split('srcdoc="', 1)[1].split('"></iframe>', 1)[0]
    assert html.unescape(frame).startswith('<meta http-equiv="Content-Security-Policy"')
    assert html.unescape(frame).endswith(page)
    # The shell relays messages to the host and back; it answers none itself.
    script = shell.rsplit("<script>", 1)[1]
    assert "tools/call" not in script and "method" not in script


def test_mcp_app_view_uri_and_oversized_call_left_out() -> None:
    assert app_resource_uri({"_meta": {"ui": {"resourceUri": "ui://a/b"}}}) == "ui://a/b"
    assert app_resource_uri({"_meta": {"ui/resourceUri": "ui://a/b"}}) == "ui://a/b"
    assert app_resource_uri({"_meta": {"ui": {"resourceUri": "https://a/b"}}}) is None
    assert app_resource_uri({"name": "t"}) is None
    big = {"content": [{"type": "text", "text": "x" * (APP_RESULT_MAX + 1)}]}
    assert app_block("S", "t", {}, big, {}) is None
    assert app_block("S", "t", {"x": "y" * (APP_ARGUMENTS_MAX + 1)}, {}, {}) is None


def test_shell_matches_the_fixture_the_app_builds_from() -> None:
    """The Android host builds the same bytes (mcp_app_document_test.dart reads this file)."""
    path = Path(__file__).parent / "fixtures/pages/mcp_app_documents.json"
    for case in json.loads(path.read_text()):
        inputs = case["inputs"]
        assert mcp_app_shell_document(inputs["app_html"], inputs["domains"]) == case["html"]
