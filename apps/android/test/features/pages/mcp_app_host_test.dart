// One MCP app view: the shell carries the app's HTML and declared domains; ui/initialize gets the
// host context and the call's arguments and result follow the app's initialized; a link or a
// message runs only after the reader's tap (a link once they confirm it); the app calls no tool;
// heights clamp to 80..560; a view that never starts, or cannot be read, is dropped; the card
// shows the server's name above the view (golden).
//
// Regenerate goldens with: flutter test --update-goldens test/features/pages/mcp_app_host_test.dart
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/features/conversation/blocks/app_card.dart';
import 'package:lonora/features/pages/mcp_app_host.dart';
import 'package:lonora/features/pages/pages_strings.dart';
import 'package:lonora/features/pages/sandboxed_web_view.dart';

import '../../design/harness.dart';
import '../settings_core/feature_harness.dart';

class _Api extends ScriptedApi {
  bool missing = false;

  @override
  Future<Uint8List> bytes(
    String path, {
    Map<String, Object?>? query,
    void Function(int, int)? onProgress,
  }) async {
    calls.add((method: 'BYTES', path: path, body: null));
    if (missing) throw StateError('gone');
    return Uint8List.fromList(utf8.encode('<p>chart</p>'));
  }
}

class _Surface implements PageSurface {
  String? document;
  final runs = <String>[];

  /// The messages the host sent the app.
  List<Map<String, Object?>> get sent => [
    for (final r in runs)
      jsonDecode(
        jsonDecode(r.substring('window.lonoraToApp('.length, r.length - 1))
            as String,
      ) as Map<String, Object?>,
  ];

  @override
  Future<void> load(
    String document, {
    required Color background,
    required ValueChanged<String> onMessage,
    required ValueChanged<String> onError,
  }) async => this.document = document;

  @override
  Future<void> run(String javaScript) async => runs.add(javaScript);

  @override
  Widget build(BuildContext context) => const ColoredBox(
    color: Color(0xFFE8EEF4),
    child: Center(
      child: SizedBox(
        width: 160,
        height: 40,
        child: ColoredBox(color: Color(0xFF9FB3C8)),
      ),
    ),
  );

  @override
  Future<void> dispose() async {}
}

final _block = MessageBlock.fromJson({
  'kind': 'app',
  'artifact_id': 'a1',
  'server': 'Charts',
  'tool': 'show_chart',
  'tool_arguments': {'symbol': 'XAUUSD'},
  'tool_result': {
    'structuredContent': {
      'points': [1, 2],
    },
  },
  'csp': {
    'connect_domains': ['https://api.example.com'],
    'resource_domains': <String>[],
  },
}) as AppBlock;

const _look = (
  theme: 'light',
  locale: 'ar',
  timeZone: 'Asia/Damascus',
  background: Color(0xFFFFFFFF),
);

String _rpc(Object? id, String method, [Map<String, Object?>? params]) =>
    jsonEncode({
      'jsonrpc': '2.0',
      'id': ?id,
      'method': method,
      'params': ?params,
    });

void _tap(McpAppHost host) => host.taps
  ..down(const PointerDownEvent(position: Offset(5, 5)))
  ..up(const PointerUpEvent(position: Offset(5, 5)));

late _Api _fake;

void main() {
  setUpAll(() async {
    await setUpFeatureTests();
    registerPagesStrings(testL10n);
  });

  setUp(() async {
    _fake = _Api();
    await setUpServices(scripted: _fake);
  });

  test(
    'the shell carries the app and its domains; initialize starts it',
    () async {
      final surface = _Surface();
      final host = McpAppHost(block: _block, surface: () => surface);
      await host.open(_look);
      expect(_fake.calls.single.path, '/artifacts/a1/file');
      expect(surface.document, contains('&lt;p&gt;chart&lt;/p&gt;'));
      expect(
        surface.document,
        contains('connect-src https://api.example.com;'),
      );

      host.receive(_rpc(1, 'ui/initialize', {'protocolVersion': '2025-11-21'}));
      await pumpEventQueue();
      expect(host.started, isTrue);
      final init = surface.sent.single;
      expect(init['id'], 1);
      final result = init['result']! as Map<String, Object?>;
      expect(result['protocolVersion'], '2025-11-21');
      expect(result['hostContext'], containsPair('displayMode', 'inline'));
      expect(result['hostContext'], containsPair('timeZone', 'Asia/Damascus'));
      expect(result['hostContext'], containsPair('platform', 'mobile'));

      host.receive(_rpc(null, 'ui/notifications/initialized'));
      await pumpEventQueue();
      expect(surface.sent[1], {
        'jsonrpc': '2.0',
        'method': 'ui/notifications/tool-input',
        'params': {
          'arguments': {'symbol': 'XAUUSD'},
        },
      });
      expect(surface.sent[2]['params'], {
        'structuredContent': {
          'points': [1, 2],
        },
      });

      host.receive(_rpc(2, 'tools/call', {'name': 'buy'}));
      host.receive(_rpc(3, 'ui/request-display-mode', {'mode': 'fullscreen'}));
      await pumpEventQueue();
      expect((surface.sent[3]['error']! as Map)['code'], -32601);
      expect(surface.sent[4]['result'], {'mode': 'inline'});

      host.receive(
        _rpc(null, 'ui/notifications/size-changed', {'height': 9000}),
      );
      expect(host.height, mcpAppMaxHeight);
      host.receive(_rpc(null, 'ui/notifications/size-changed', {'height': 10}));
      expect(host.height, mcpAppMinHeight);
      host.dispose();
    },
  );

  test('a link and a message run only after a tap', () async {
    final surface = _Surface();
    final opened = <String>[], composed = <String>[];
    var confirm = false;
    final host = McpAppHost(block: _block, surface: () => surface)
      ..confirmLink = ((_) async => confirm)
      ..openLink = ((url) async => opened.add(url))
      ..onMessage = composed.add;
    await host.open(_look);
    final link = _rpc(1, 'ui/open-link', {'url': 'https://example.com/a'});
    final message = _rpc(2, 'ui/message', {
      'role': 'user',
      'content': [
        {'type': 'text', 'text': ' Explain this '},
      ],
    });
    host
      ..receive(link)
      ..receive(message);
    await pumpEventQueue();
    expect(opened, isEmpty);
    expect(composed, isEmpty);

    _tap(host);
    host.receive(link);
    await pumpEventQueue();
    expect(opened, isEmpty, reason: 'declined');
    confirm = true;
    _tap(host);
    host.receive(link);
    _tap(host);
    host.receive(message);
    await pumpEventQueue();
    expect(opened, ['https://example.com/a']);
    expect(composed, ['Explain this']);

    _tap(host);
    host.receive(
      _rpc(3, 'ui/message', {
        'role': 'user',
        'content': {'type': 'text', 'text': 'x' * (mcpAppMessageMax + 1)},
      }),
    );
    await pumpEventQueue();
    expect(composed, hasLength(1));
    host.dispose();
  });

  test('a view that never starts, or cannot be read, is dropped', () async {
    final slow = McpAppHost(
      block: _block,
      surface: _Surface.new,
      startTimeout: const Duration(milliseconds: 10),
    );
    await slow.open(_look);
    await Future<void>.delayed(const Duration(milliseconds: 30));
    expect(slow.failed, isTrue);
    slow.dispose();

    _fake.missing = true;
    final gone = McpAppHost(block: _block, surface: _Surface.new);
    await gone.open(_look);
    expect(gone.failed, isTrue);
    gone.dispose();
  });

  testWidgets('golden card light_ar', (tester) async {
    setFeatureViewport(tester);
    await withRealShadows(() async {
      await tester.pumpWidget(
        featureApp(
          testStore(locale: 'ar'),
          GoRouter(
            routes: [
              GoRoute(
                path: '/',
                builder: (_, _) => Padding(
                  padding: const EdgeInsets.fromLTRB(16, 72, 16, 0),
                  child: Align(
                    alignment: AlignmentDirectional.topStart,
                    child: AppCard(
                      block: _block,
                      threadId: 't1',
                      surface: _Surface.new,
                    ),
                  ),
                ),
              ),
            ],
          ),
        ),
      );
      await tester.pump();
      await expectLater(
        find.byType(MaterialApp),
        matchesGoldenFile('goldens/mcp_app_card_light_ar.png'),
      );
      await tester.pumpWidget(const SizedBox());
      await tester.pump(mcpAppStartTimeout);
    });
  });
}
