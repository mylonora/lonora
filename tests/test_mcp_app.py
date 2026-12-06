"""The `app` block's documents (09 §9.4.9, P-7): an MCP app reaches only the public domains it
declares, never a broker, an address or Lonora itself, and the shell offers it no tools."""

import html

from lonora_agent.pages.mcp_app import mcp_app_domains, mcp_app_shell_document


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
