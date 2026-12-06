// The MCP app's documents (09 §9.4.9), byte for byte as the server's mcp_app.py builds them
// (tests/fixtures/pages/mcp_app_documents.json): the app runs one frame down in a srcdoc frame
// with `sandbox="allow-scripts allow-forms"`, its CSP placed before anything it wrote. The shell
// only relays messages: the frame's go to the host through [mcpAppHostChannel], the host's go
// to the frame through `window.lonoraToApp`.

/// The shell's channel to the host.
const mcpAppHostChannel = 'LonoraHost';

const _shellScript =
    '(function(){var f=document.getElementById("app");\n'
    'window.addEventListener("message",function(e){if(e.source!==f.contentWindow)return;\n'
    'if(window.LonoraHost)window.LonoraHost.postMessage(JSON.stringify(e.data));});\n'
    'window.lonoraToApp=function(m){f.contentWindow.postMessage(JSON.parse(m),"*");};})();';

/// The app's policy; the shell carries the same one, since its frame inherits it.
String mcpAppCsp(List<String> connectDomains, List<String> resourceDomains) {
  final resources = resourceDomains.join(' ');
  final connect = connectDomains.isEmpty ? "'none'" : connectDomains.join(' ');
  final extra = resources.isEmpty ? '' : ' $resources';
  return "default-src 'none'; script-src 'unsafe-inline'$extra; "
      "style-src 'unsafe-inline'$extra; "
      'img-src data: blob:$extra; font-src data:$extra; media-src data: blob:$extra; '
      "connect-src $connect; form-action 'none'; base-uri 'none'";
}

/// Python's `html.escape(value, quote=True)`.
String _escape(String value) => value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#x27;');

/// The shell around the app's frame. The frame has no same-origin access.
String mcpAppShellDocument(
  String appHtml, {
  required List<String> connectDomains,
  required List<String> resourceDomains,
}) {
  final csp = mcpAppCsp(connectDomains, resourceDomains);
  final meta = '<meta http-equiv="Content-Security-Policy" content="$csp">';
  final srcdoc = _escape(meta + appHtml);
  return '<!doctype html><html><head><meta charset="utf-8">'
      '$meta'
      '<meta name="viewport" content="width=device-width, initial-scale=1">'
      '<style>html,body{margin:0;padding:0;background:transparent}'
      'iframe{display:block;width:100%;border:0}</style></head><body>'
      '<iframe id="app" sandbox="allow-scripts allow-forms" srcdoc="$srcdoc"></iframe>'
      '<script>$_shellScript</script></body></html>';
}
