// Behaviour of the message body: a retired card and malformed rich content fall back to the
// message text; voice, call and command parts.
import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/core/json.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/features/conversation/message_body.dart';
import 'package:lonora/l10n/l10n.dart';
import 'package:lonora/state/app_state.dart';

import '../../design/fonts.dart';
import '../cards/card_fixtures.dart' show FakeApi;
import '../rich/rich_harness.dart';

const _thread = 't-w';
const _agent = 'a-w';
const _artifact = '0f8fad5b-d9cb-469f-a165-70867728950e';

Message _msg(
  Json rich, {
  String role = 'assistant',
  String content = 'Alert',
}) => Message.fromJson({
  'id': 'card-msg',
  'thread_id': _thread,
  'role': role,
  'agent_id': role == 'assistant' ? _agent : null,
  'seq': 3,
  'content': content,
  'rich_content': rich,
  'created_at': '2026-11-27T10:00:00Z',
});

void main() {
  late L10n l10n;
  setUpAll(() async {
    await loadAppFonts();
    l10n = await loadTestL10n();
  });

  Store<AppState> storeWith(List<Message> messages) => Store<AppState>(
    initialState: signedInState(
      agents: {
        _agent: Agent.fromJson({'id': _agent, 'name': 'Lonora'}),
      },
      threads: {
        _thread: ThreadState(
          threadId: _thread,
          thread: const Thread(id: _thread, agentId: _agent),
          messages: messages,
          loaded: true,
        ),
      },
    ),
  );

  Future<FakeApi> withApi(Map<String, Object? Function(Object?)> routes) async {
    await sl.reset();
    final fake = FakeApi(routes);
    sl.registerSingleton<ApiClient>(fake);
    return fake;
  }

  Future<void> pump(
    WidgetTester tester,
    Store<AppState> store,
    Widget child,
  ) async {
    tester.view.physicalSize = const Size(393, 1200) * 2;
    tester.view.devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      richTestApp(
        l10n: l10n,
        store: store,
        locale: 'en',
        child: SingleChildScrollView(child: child),
      ),
    );
    await settle(tester);
  }

  testWidgets('a retired card shows the message words', (tester) async {
    await withApi({});
    final message = _msg({
      'version': 1,
      'parts': [
        {
          'type': 'ui',
          'document': {'v': 2},
        },
      ],
    }, content: 'Alert at 2400');
    await pump(
      tester,
      storeWith([message]),
      MessageBody(
        threadId: _thread,
        text: message.content,
        richContent: message.richContent,
        message: message,
      ),
    );
    expect(find.textContaining('Alert at 2400'), findsOneWidget);
  });

  testWidgets('malformed rich content falls back to the message text', (
    tester,
  ) async {
    await withApi({});
    final message = _msg({
      'version': 1,
      'parts': [
        {'type': 'text', 'text': 'x', 'unknown': true},
      ],
    }, content: 'The plain fallback');
    await pump(
      tester,
      storeWith([message]),
      MessageBody(
        threadId: _thread,
        text: message.content,
        richContent: message.richContent,
        message: message,
      ),
    );
    expect(find.textContaining('The plain fallback'), findsOneWidget);
  });

  testWidgets('voice, call and command parts', (tester) async {
    await withApi({});
    await pump(
      tester,
      storeWith(const []),
      Column(
        children: [
          MessageBody(
            threadId: _thread,
            text: 'Remind me at five',
            onUserBubble: true,
            richContent: {
              'version': 1,
              'parts': [
                {
                  'type': 'voice',
                  'artifact_id': _artifact,
                  'duration': 7.4,
                  'peaks': List.filled(44, 40),
                  'transcript_status': 'done',
                },
              ],
            },
          ),
          const MessageBody(
            threadId: _thread,
            text: '',
            richContent: {
              'version': 1,
              'parts': [
                {
                  'type': 'call',
                  'direction': 'outgoing',
                  'duration_seconds': 95,
                  'missed': false,
                },
              ],
            },
          ),
          const MessageBody(
            threadId: _thread,
            text: '/task Review the report',
            onUserBubble: true,
            richContent: {
              'version': 1,
              'parts': [
                {
                  'type': 'command',
                  'name': 'task',
                  'argument': 'Review the report',
                },
              ],
            },
          ),
        ],
      ),
    );
    expect(find.textContaining('0:07'), findsOneWidget);
    expect(find.text('Remind me at five'), findsOneWidget);
    expect(find.textContaining(l10n.t('voiceCall')), findsOneWidget);
    expect(find.text('/${l10n.t('cmdTask')}'), findsOneWidget);
    expect(find.text('Review the report'), findsOneWidget);
  });
}
