// Protocol 2 events: a message arrives as blocks, an edit re-reads them, progress and
// thinking move the run's live row, and the run's message or end removes it.
import 'package:async_redux/async_redux.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/json.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/core/realtime/lonora_event.dart';
import 'package:lonora/state/app_state.dart';
import 'package:lonora/state/realtime.dart';

LonoraEvent v2(String kind, {Json payload = const {}, String? runId = 'r1'}) =>
    LonoraEvent(
      cursor: 1,
      kind: kind,
      protocol: 2,
      threadId: 't1',
      runId: runId,
      payload: payload,
    );

void main() {
  test(
    'blocks parse by kind; unknown kinds and hidden ones read as nothing',
    () {
      final blocks = MessageBlock.listFromJson([
        {'kind': 'text', 'text': 'Hello'},
        {
          'kind': 'ask',
          'text': 'Allow sending?',
          'detail': 'to Sam',
          'approval_effect_id': 'e1',
          'actions': [
            {'id': 'allow', 'label': 'Allow'},
          ],
        },
        {'kind': 'delivery', 'channel': 'push'},
        {'kind': 'future_kind'},
      ]);
      expect(blocks[0], isA<TextBlock>());
      final ask = blocks[1] as AskBlock;
      expect(ask.type, AskType.approval);
      expect(ask.pending, isTrue);
      expect(ask.actions.single.id, 'allow');
      expect(blocks[2], isA<HiddenBlock>());
      expect(blocks[3], isA<UnknownBlock>());
      expect(blocksPlainText(blocks), 'Hello\n\nAllow sending?\n\nto Sam');

      final m = Message.fromJson({
        'id': 'm1',
        'role': 'agent',
        'blocks': [
          {'kind': 'text', 'text': 'Done'},
        ],
      });
      expect(m.content, 'Done');
      expect(m.fromAgent, isTrue);
    },
  );

  test('a message page carries whether older messages exist', () {
    final page = messagePage({
      'messages': [
        {'id': 'm1', 'role': 'user', 'content': 'hi'},
      ],
      'older_seq': 4,
    });
    expect(page.messages.single.id, 'm1');
    expect(page.hasOlder, isTrue);
    expect(messagePage([]).hasOlder, isNull);
  });

  testWidgets('live row follows the run until its message arrives', (
    tester,
  ) async {
    final store = Store<AppState>(
      initialState: const AppState(
        threads: {'t1': ThreadState(threadId: 't1', loaded: true)},
      ),
    );
    LiveRow? live() => store.state.threads['t1']!.liveRows['r1'];

    store.dispatch(
      ApplyEventAction(
        v2(
          'thread.meta',
          payload: {
            'activity': {'thinking': true},
          },
        ),
      ),
    );
    await tester.pump();
    expect(live()!.thinking, isTrue);

    store.dispatch(
      ApplyEventAction(v2('thread.progress', payload: {'text': 'Reading'})),
    );
    await tester.pump();
    expect(live()!.text, 'Reading');
    expect(live()!.thinking, isFalse);

    store.dispatch(
      ApplyEventAction(
        v2(
          'thread.message.created',
          payload: {
            'message_id': 'm2',
            'seq': 2,
            'role': 'agent',
            'author_kind': 'agent',
            'blocks': [
              {'kind': 'text', 'text': 'First draft'},
            ],
          },
        ),
      ),
    );
    await tester.pump();
    expect(live(), isNull);
    expect(store.state.threads['t1']!.messages.single.content, 'First draft');

    store.dispatch(
      ApplyEventAction(
        v2(
          'thread.message.updated',
          payload: {
            'message_id': 'm2',
            'blocks': [
              {'kind': 'text', 'text': 'Final'},
            ],
          },
        ),
      ),
    );
    await tester.pump();
    expect(store.state.threads['t1']!.messages.single.content, 'Final');
    await tester.pump(const Duration(seconds: 1));
  });

  testWidgets('a run that ends drops its live row', (tester) async {
    final store = Store<AppState>(
      initialState: const AppState(
        threads: {
          't1': ThreadState(
            threadId: 't1',
            loaded: true,
            liveRows: {'r1': LiveRow(runId: 'r1', busy: true)},
          ),
        },
      ),
    );
    store.dispatch(ApplyEventAction(v2('run.failed')));
    await tester.pump();
    expect(store.state.threads['t1']!.liveRows, isEmpty);
    await tester.pump(const Duration(seconds: 1));
  });
}
