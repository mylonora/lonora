// The agents' scripted answers: a run plays through the events the server sends (run.queued,
// run.started, thread.meta thinking, agent.tool.called, thread.progress while the reply
// streams, thread.message.created, then run.completed or run.waiting_input), with the delays
// of a real turn. One reply asks the owner, one adds a task, one ends with a result card.
import 'dart:async';

import '../core/json.dart';
import 'demo_feed.dart';
import 'demo_world.dart';

enum _Script { task, ask, result }

class DemoAgents {
  DemoAgents(this.world, this.feed);

  final DemoWorld world;
  final DemoFeed feed;
  int _turn = 0;
  int _runs = 0;

  /// What the owner's asks are waiting on: the ask's message id → what follows the answer.
  final Map<String, void Function(String answer)> _onAnswer = {};

  /// `POST /threads/{id}/messages`: the owner's message, and the run that answers it.
  Json ownerWrote(DemoThread t, Json body) {
    final words = asStr(body['text'], asStr(body['content']));
    final nonce = asString(body['client_nonce']);
    final existing = t.messages
        .where((m) => nonce != null && m['client_nonce'] == nonce)
        .firstOrNull;
    if (existing != null) return {'message': existing, 'runs': const <Json>[]};
    final message = world.message(
      t,
      'user',
      Duration.zero,
      [text(words)],
      replyTo: asString(body['reply_to']),
      mentions: asStringList(body['mention_agent_ids']),
    );
    message['client_nonce'] = nonce;
    message['created_at'] = world.nowIso;
    t.lastReadSeq = asInt(message['seq'])!;
    _created(t, message);
    final agentId = _answerer(t, body);
    final agent = agentId == null ? null : world.agent(agentId);
    if (agent == null || agent['paused'] == true) {
      return {'message': message, 'runs': const <Json>[]};
    }
    final run = world.addRun(
      'run-demo-${++_runs}',
      t.id,
      agentId!,
      'queued',
      Duration.zero,
      inputSeq: asInt(message['seq']),
    );
    feed.event(
      'run.queued',
      threadId: t.id,
      agentId: agentId,
      runId: run['id'] as String,
    );
    unawaited(_play(t, run, _pick(words)));
    return {
      'message': message,
      'runs': [run],
    };
  }

  /// `POST /threads/{id}/answer`: the ask is answered, and its run goes on.
  Json ownerAnswered(DemoThread t, Json body) {
    final id = asStr(body['message_id']);
    final answer = asStr(body['answer']);
    final m = t.messages.where((m) => m['id'] == id).firstOrNull;
    if (m == null) return const {};
    for (final b in asJsonList(m['blocks'])) {
      if (b['kind'] == 'ask') {
        b['status'] = 'answered';
        b['answer'] = answer;
      }
    }
    feed.event(
      'thread.message.updated',
      threadId: t.id,
      agentId: asString(m['agent_id']),
      runId: asString(m['run_id']),
      payload: {'message_id': id, 'blocks': m['blocks']},
    );
    final next = _onAnswer.remove(id) ?? _approval(t, m);
    next(answer);
    return const {};
  }

  /// «إيقاف»: the conversation's active runs are cancelled.
  Json stop(DemoThread t) {
    for (final r in world.runs.where(
      (r) => r['thread_id'] == t.id && _active.contains(r['status']),
    )) {
      _status(r, 'cancelled');
      feed.event(
        'run.cancelled',
        threadId: t.id,
        agentId: asString(r['agent_id']),
        runId: asString(r['id']),
      );
    }
    return const {};
  }

  static const _active = {'queued', 'running', 'waiting_input'};

  String? _answerer(DemoThread t, Json body) {
    if (t.agentId != null) return t.agentId;
    final group = world.group(t.groupId ?? '');
    return asStringList(body['mention_agent_ids']).firstOrNull ??
        asString(asJson(group?['payload'])['lead_agent_id']);
  }

  _Script _pick(String words) {
    if (words.contains('مهمة') || words.toLowerCase().contains('task')) {
      return _Script.task;
    }
    if (words.contains('خيار') || words.toLowerCase().contains('option')) {
      return _Script.ask;
    }
    if (words.contains('تقرير') || words.toLowerCase().contains('report')) {
      return _Script.result;
    }
    return _Script.values[_turn++ % _Script.values.length];
  }

  void _created(DemoThread t, Json m) => feed.event(
    'thread.message.created',
    threadId: t.id,
    agentId: asString(m['agent_id']),
    runId: asString(m['run_id']),
    payload: {
      'message_id': m['id'],
      'seq': m['seq'],
      'role': m['role'],
      'author_kind': m['role'],
      'blocks': m['blocks'],
      'automated': m['automated'] ?? false,
    },
  );

  void _status(Json run, String status) {
    run['status'] = status;
    run['updated_at'] = world.nowIso;
  }

  Future<void> _wait(int ms) =>
      Future<void>.delayed(Duration(milliseconds: ms));

  /// The run's turn: thinking, tools, the reply streaming in, then the end the script names.
  Future<void> _play(DemoThread t, Json run, _Script script) async {
    final runId = run['id'] as String;
    final agentId = run['agent_id'] as String;
    void event(String kind, [Json payload = const {}]) => feed.event(
      kind,
      threadId: t.id,
      agentId: agentId,
      runId: runId,
      payload: payload,
    );
    await _wait(700);
    _status(run, 'running');
    event('run.started');
    await _wait(300);
    event('thread.meta', {
      'activity': {'thinking': true},
    });
    await _wait(1400);
    final tools = switch (script) {
      _Script.task => ['board_ticket_create', 'market_quote'],
      _Script.ask => ['market_quote'],
      _Script.result => ['market_candles', 'market_quote', 'calendar_read'],
    };
    for (final tool in tools) {
      event('agent.tool.called', {
        'name': tool,
        'execution_id': '$runId-$tool',
      });
      await _wait(800);
    }
    event('thread.meta', {
      'activity': {'thinking': false},
    });
    final reply = switch (script) {
      _Script.task =>
        'أضفتُ مهمة جديدة: «مراجعة مستويات الذهب قبل الإغلاق». '
            'سأعمل عليها الآن وأحدّثك بالنتيجة في صفحة المهمة.',
      _Script.ask => 'يمكنني متابعة الذهب بطريقتين. أيّهما تفضّل؟',
      _Script.result =>
        'انتهيت. هذه خلاصة اليوم: الذهب يتداول فوق 2,400، '
            'واليورو ضعيف قبل بيانات الوظائف. التفاصيل في البطاقة.',
    };
    // The reply streams in as the server's thread.progress does: the whole text so far.
    for (var end = 6; end < reply.length; end += 7) {
      event('thread.progress', {'text': reply.substring(0, end)});
      await _wait(110);
    }
    final blocks = [
      steps(tools, 3200 + tools.length * 800),
      text(reply),
      if (script == _Script.result)
        {
          'kind': 'card',
          'lines': [
            {'k': 'الذهب', 'v': '2,404.3 (+0.7%)'},
            {'k': 'اليورو', 'v': '1.0798 (−0.3%)'},
            {'k': 'المراكز المفتوحة', 'v': '2 · ربح 248.60 \$'},
            {'k': 'الحدث القادم', 'v': 'بيانات الوظائف 16:30'},
          ],
        },
    ];
    final reply0 = world.message(
      t,
      'agent',
      Duration.zero,
      blocks,
      agentId: agentId,
      runId: runId,
    )..['created_at'] = world.nowIso;
    _created(t, reply0);
    if (script == _Script.ask) {
      await _wait(400);
      final ask = world.message(
        t,
        'agent',
        Duration.zero,
        [
          {
            'kind': 'ask',
            'status': 'pending',
            'text': 'كيف أتابع الذهب اليوم؟',
            'detail': 'سأبدأ فور اختيارك.',
            'actions': [
              {'id': 'alerts', 'label': 'تنبيه عند 2,412'},
              {'id': 'report', 'label': 'تقرير كل ساعة'},
            ],
          },
        ],
        agentId: agentId,
        runId: runId,
      )..['created_at'] = world.nowIso;
      _created(t, ask);
      _status(run, 'waiting_input');
      event('run.waiting_input');
      _onAnswer[ask['id'] as String] = (answer) => unawaited(
        _resume(
          t,
          run,
          answer == 'alerts'
              ? 'حسنًا، سأنبّهك فور وصول الذهب إلى 2,412.'
              : 'حسنًا، سأرسل لك تقريرًا موجزًا كل ساعة حتى الإغلاق.',
        ),
      );
      return;
    }
    _status(run, 'completed');
    event('run.completed');
    if (script == _Script.task) {
      onTask?.call(t, run);
      feed.change('tickets');
    }
  }

  /// Adds the task a run created (the board lives with the tasks' data).
  void Function(DemoThread t, Json run)? onTask;

  /// An approval in the seeded history (the order card): allowed, the order is filled.
  void Function(String) _approval(DemoThread t, Json ask) {
    final block = asJsonList(ask['blocks']).first;
    final run = world.run(asStr(ask['run_id']));
    if (run == null) return (_) {};
    final order = asJson(block['trade_order']);
    return (answer) => unawaited(
      _resume(
        t,
        run,
        answer == 'deny'
            ? 'حسنًا، لن أفتح الأمر. سأبقى أراقب الذهب.'
            : 'نُفِّذ أمر الشراء. سأتابع الصفقة وأنبّهك عند الوقف أو الهدف.',
        receipt: answer == 'deny' || order.isEmpty
            ? null
            : {
                'kind': 'trade_receipt',
                'action': order['side'],
                'symbol': order['symbol'],
                'volume': order['volume'],
                'price': '2402.30',
                'stop_loss': order['stop_loss'],
                'take_profit': order['take_profit'],
                'broker_ticket': '48291',
                'account_label': order['account_label'],
                'simulation': true,
              },
      ),
    );
  }

  /// A run that waited goes on after the owner's answer and finishes with [reply].
  Future<void> _resume(
    DemoThread t,
    Json run,
    String reply, {
    Json? receipt,
  }) async {
    final runId = run['id'] as String;
    final agentId = run['agent_id'] as String;
    await _wait(500);
    _status(run, 'running');
    feed.event('run.started', threadId: t.id, agentId: agentId, runId: runId);
    feed.event(
      'thread.meta',
      threadId: t.id,
      agentId: agentId,
      runId: runId,
      payload: {
        'activity': {'thinking': true},
      },
    );
    await _wait(1500);
    if (receipt != null) {
      onOrder?.call(receipt);
    }
    final m = world.message(
      t,
      'agent',
      Duration.zero,
      [text(reply), ?receipt],
      agentId: agentId,
      runId: runId,
    )..['created_at'] = world.nowIso;
    _created(t, m);
    _status(run, 'completed');
    feed.event('run.completed', threadId: t.id, agentId: agentId, runId: runId);
  }

  /// An approved order joins the trading account.
  void Function(Json receipt)? onOrder;
}
