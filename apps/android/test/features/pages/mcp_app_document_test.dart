// The MCP app shell the app builds is byte-identical to the server's (mcp_app.py), read from the
// shared fixture tests/fixtures/pages/mcp_app_documents.json.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/features/pages/mcp_app_document.dart';

void main() {
  test('every fixture shell is built byte for byte', () {
    final cases = jsonDecode(
      File('../../tests/fixtures/pages/mcp_app_documents.json')
          .readAsStringSync(),
    ) as List;
    expect(cases, isNotEmpty);
    for (final c in cases.cast<Map<String, dynamic>>()) {
      final i = c['inputs'] as Map<String, dynamic>;
      final d = i['domains'] as Map<String, dynamic>;
      expect(
        mcpAppShellDocument(
          i['app_html'] as String,
          connectDomains: (d['connectDomains'] as List).cast<String>(),
          resourceDomains: (d['resourceDomains'] as List).cast<String>(),
        ),
        c['html'],
      );
    }
  });
}
