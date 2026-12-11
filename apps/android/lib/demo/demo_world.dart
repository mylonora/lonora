// The demo's one consistent world: the owner, four agents, a group, their conversations and
// runs. The API (demo_api.dart) reads and changes it; nothing here leaves the page.
import '../core/json.dart';

const ownerId = 'owner-demo';
const ownerName = 'أحمد';
const ownerEmail = 'owner@example.com';
const demoServer = 'https://demo.lonora.invalid';

const noor = 'ag-noor';
const ali = 'ag-ali';
const huda = 'ag-huda';
const sami = 'ag-sami';
const team = 'grp-team';

/// The conversation the demo opens on.
const homeThread = 'th-noor';

const _account = 'حساب المحاكاة ·5021';

Json text(String value) => {'kind': 'text', 'text': value};
Json steps(List<String> tools, int ms) => {
  'kind': 'steps',
  'steps': [
    for (final t in tools) {'name': t, 'status': 'ok'},
  ],
  'duration_ms': ms,
};

/// One conversation: its row's preferences and its messages, oldest first.
class DemoThread {
  DemoThread(
    this.id, {
    this.agentId,
    this.groupId,
    required this.createdAt,
    this.lastReadSeq = 0,
    this.pinnedOrder,
    this.muted = false,
  });

  final String id;
  final String? agentId;
  final String? groupId;
  final String createdAt;
  final List<Json> messages = [];
  int lastReadSeq;
  int? pinnedOrder;
  bool muted;
  bool markedUnread = false;
  bool archived = false;
  String? snoozedUntil;
  bool favourite = false;
  int hiddenBeforeSeq = 0;
  bool webSearch = false;

  int get nextSeq => messages.isEmpty ? 1 : asInt(messages.last['seq'])! + 1;

  Json get json => {
    'id': id,
    'agent_id': agentId,
    'group_id': groupId,
    'title': '',
    'options': {'web_search': webSearch},
    'created_at': createdAt,
  };

  Json get prefs => {
    'thread_id': id,
    'last_read_seq': lastReadSeq,
    'marked_unread': markedUnread,
    'muted': muted,
    'archived': archived,
    'snoozed_until': snoozedUntil,
    'favourite': favourite,
    'pinned_order': pinnedOrder,
    'hidden_before_seq': hiddenBeforeSeq,
  };

  bool get pendingAsk => messages.any(
    (m) =>
        asInt(m['seq'])! > hiddenBeforeSeq &&
        asJsonList(m['blocks'])
            .any((b) => b['kind'] == 'ask' && b['status'] == 'pending'),
  );

  Json? get inbox {
    final shown = messages
        .where((m) => asInt(m['seq'])! > hiddenBeforeSeq)
        .toList();
    if (shown.isEmpty) return null;
    final last = shown.last;
    final words = plainText(last);
    final unread = shown
        .where((m) => m['role'] != 'user' && asInt(m['seq'])! > lastReadSeq)
        .length;
    final files = asJsonList(last['blocks'])
        .where((b) => b['kind'] == 'image' || b['kind'] == 'file')
        .length;
    return {
      ...prefs,
      'agent_id': agentId,
      'group_id': groupId,
      'last_message': {
        'id': last['id'],
        'role': last['role'],
        'agent_id': last['agent_id'],
        'content': words,
        'preview': words.length > 160 ? words.substring(0, 160) : words,
        'kind': files > 0 ? 'file' : 'text',
        'seq': last['seq'],
        'created_at': last['created_at'],
        'attachments': {'count': files, 'kinds': []},
        'consumed': last['role'] == 'user' ? true : null,
      },
      'last_activity_at': last['created_at'],
      'unread_count': unread,
      'pending_ask': pendingAsk,
    };
  }
}

/// The words of a message for previews and search.
String plainText(Json m) {
  final lines = <String>[];
  for (final b in asJsonList(m['blocks'])) {
    final words = switch (b['kind']) {
      'text' ||
      'ask' ||
      'agent_message_sent' ||
      'agent_message_received' => asStr(b['text']),
      'image' || 'file' || 'chart' => asStr(b['name']),
      'page' => asStr(b['title']),
      'card' => [
        for (final l in asJsonList(b['lines'])) '${l['k']}: ${l['v']}',
      ].join('\n'),
      _ => '',
    };
    if (words.isNotEmpty) lines.add(words);
  }
  return lines.join('\n\n');
}

class DemoWorld {
  DemoWorld([DateTime? now]) : now = now ?? DateTime.now() {
    _seedChats();
  }

  final DateTime now;

  /// [ago] before the demo started, as the server writes times.
  String at(Duration ago) => now.subtract(ago).toUtc().toIso8601String();
  String get nowIso => DateTime.now().toUtc().toIso8601String();

  final List<Json> agents = [];
  final List<Json> groups = [];
  final Map<String, DemoThread> threads = {};
  final List<Json> runs = [];
  final List<Json> chatLists = [];
  final List<Json> artifacts = [];

  Json? agent(String id) => agents.where((a) => a['id'] == id).firstOrNull;
  Json? group(String id) => groups.where((g) => g['id'] == id).firstOrNull;
  Json? run(String id) => runs.where((r) => r['id'] == id).firstOrNull;

  Json message(
    DemoThread t,
    String role,
    Duration ago,
    List<Json> blocks, {
    String? agentId,
    String? runId,
    String? replyTo,
    bool automated = false,
    List<String> mentions = const [],
  }) {
    final seq = t.nextSeq;
    final m = {
      'id': 'm-${t.id}-$seq',
      'thread_id': t.id,
      'seq': seq,
      'role': role,
      'author_kind': role,
      'agent_id': agentId,
      'author_agent_id': agentId,
      'blocks': blocks,
      'created_at': at(ago),
      'run_id': runId,
      'reply_to': replyTo,
      'automated': automated,
      'reactions': <Json>[],
      if (mentions.isNotEmpty) 'mentions': {'agent_ids': mentions},
    };
    t.messages.add(m);
    return m;
  }

  Json addRun(
    String id,
    String threadId,
    String agentId,
    String status,
    Duration ago, {
    int? inputSeq,
  }) {
    final r = {
      'id': id,
      'thread_id': threadId,
      'agent_id': agentId,
      'status': status,
      'trigger': 'user',
      'background': false,
      'input_seq': inputSeq,
      'created_at': at(ago),
      'updated_at': at(ago),
    };
    runs.add(r);
    return r;
  }

  Json _agent(
    String id,
    String name,
    String title,
    String color,
    String face, {
    String role = 'general',
    bool paused = false,
    String description = '',
    String instructions = '',
    String? symbol,
  }) => {
    'id': id,
    'name': name,
    'title': title,
    'description': description,
    'avatar': face,
    'color': color,
    'instructions': instructions,
    'paused': paused,
    'trades_on_its_own': false,
    'role': role,
    'trading_account_id': symbol == null ? null : 'acct-sim',
    'trading_symbol': symbol,
    'created_at': at(const Duration(days: 40)),
  };

  void _seedChats() {
    agents.addAll([
      _agent(
        noor,
        'نور',
        'الرسوم والتنبيهات',
        '#787cfc',
        'face-smile',
        role: 'personal',
        description: 'تتابع الرسوم البيانية وترسل التنبيهات في وقتها.',
        instructions: 'تابعي إشارات الرسوم وأرسلي التنبيهات في وقتها.\nلا تفتحي صفقة دون موافقتي.',
        symbol: 'XAUUSD',
      ),
      _agent(
        ali,
        'علي',
        'محلل السوق',
        '#22b39e',
        'face-focused',
        description: 'يحلّل الذهب واليورو ويقترح الصفقات.',
        instructions: 'حلّل الذهب واليورو مرتين يوميًا.\nلا تفتح صفقة دون موافقتي.\nاذكر الوقف والهدف في كل اقتراح.',
        symbol: 'XAUUSD',
      ),
      _agent(
        huda,
        'هدى',
        'باحثة الأخبار',
        '#3e97f6',
        'face-thoughtful',
        description: 'تقرأ الأخبار الاقتصادية وتلخّصها.',
        instructions: 'لخّصي أخبار البنوك المركزية والبيانات المهمة.',
      ),
      _agent(
        sami,
        'سامي',
        'تقارير الأسبوع',
        '#f08a4b',
        'face-sleepy',
        paused: true,
        description: 'يكتب تقرير الأداء كل جمعة.',
        instructions: 'اكتب تقرير الأسبوع كل جمعة.',
        symbol: 'EURUSD',
      ),
    ]);
    groups.add({
      'id': team,
      'kind': 'groups',
      'version': 3,
      'payload': {
        'name': 'فريق التداول',
        'member_ids': [ali, noor, huda, sami],
        'participation': 'mentions_or_lead',
        'purpose': 'تنسيق خطط الذهب واليورو',
        'lead_agent_id': ali,
      },
      'state': {'thread_id': 'th-team'},
      'created_at': at(const Duration(days: 20)),
      'updated_at': at(const Duration(days: 2)),
    });
    _noorChat();
    _aliChat();
    _hudaChat();
    _samiChat();
    _teamChat();
    chatLists.add({
      'id': 'cl-market',
      'name': 'السوق',
      'position': 0,
      'thread_ids': ['th-ali', 'th-huda', 'th-team'],
    });
  }

  DemoThread _thread(
    String id, {
    String? agentId,
    String? groupId,
    int? pinnedOrder,
  }) => threads[id] = DemoThread(
    id,
    agentId: agentId,
    groupId: groupId,
    pinnedOrder: pinnedOrder,
    createdAt: at(const Duration(days: 30)),
  );

  void _noorChat() {
    final t = _thread(homeThread, agentId: noor, pinnedOrder: 0);
    message(t, 'user', const Duration(hours: 27), [
      text('صباح الخير يا نور. ذكّريني بمستويات الذهب قبل افتتاح لندن.'),
    ]);
    final levels = message(
      t,
      'agent',
      const Duration(hours: 26, minutes: 58),
      [
        steps(['market_quote', 'calendar_read'], 8400),
        text(
          'صباح النور يا أحمد. هذه المستويات التي أراقبها اليوم:\n\n'
          '- **المقاومة:** 2,412 ثم 2,425\n'
          '- **الدعم:** 2,388 ثم 2,371\n\n'
          'السيناريو الأرجح تداول عرضي حتى صدور بيانات الوظائف الأمريكية.',
        ),
      ],
      agentId: noor,
      runId: 'run-noor-1',
    );
    message(t, 'agent', const Duration(hours: 26, minutes: 50), [
      {
        'kind': 'agent_message_sent',
        'to_agent_id': ali,
        'to_name': 'علي',
        'intent': 'question',
        'text': 'علي، هل ترى كسرًا قريبًا لمستوى 2,400؟',
      },
    ], agentId: noor);
    message(t, 'agent', const Duration(hours: 26, minutes: 48), [
      {
        'kind': 'agent_message_received',
        'from_agent_id': ali,
        'from_name': 'علي',
        'intent': 'answer',
        'text': 'نعم، الزخم صاعد على إطار الساعة، وأتوقع اختبار 2,412 قبل نهاية الجلسة.',
      },
    ], agentId: noor);
    message(
      t,
      'agent',
      const Duration(hours: 26, minutes: 47),
      [
        text(
          'سألتُ علي عن الذهب، ويتوقع اختبار 2,412 قبل نهاية الجلسة. سأنبّهك إن حدث ذلك.',
        ),
      ],
      agentId: noor,
      runId: 'run-noor-1',
    );
    message(
      t,
      'agent',
      const Duration(hours: 20),
      [
        {
          'kind': 'ask',
          'status': 'answered',
          'answer': 'allow',
          'text': 'هل تسمح لي بإنشاء مراقبة سعرية على الذهب عند 2,412؟',
          'detail': 'watch.create · XAUUSD · cross_above 2412',
          'detail_format': 'code',
          'approval_effect_id': 'eff-watch-1',
          'actions': [
            {'id': 'allow', 'label': 'السماح'},
            {'id': 'deny', 'label': 'الرفض'},
          ],
        },
      ],
      agentId: noor,
      runId: 'run-noor-2',
    );
    message(t, 'user', const Duration(hours: 3, minutes: 10), [
      text('هل ما زال الدعم عند 2,388 صالحًا؟'),
    ], replyTo: levels['id'] as String);
    message(
      t,
      'agent',
      const Duration(hours: 3, minutes: 8),
      [
        {
          'kind': 'subagent',
          'name': 'مراجعة أخبار الصباح',
          'status': 'completed',
          'run_id': 'run-helper-1',
          'text': 'مراجعة أخبار الصباح',
        },
        text(
          'نعم، ما زال صالحًا. راجع مساعد صغير أخبار الصباح ولم يجد ما يغيّر الصورة. '
          'أي إغلاق تحت 2,388 على إطار الساعة يلغي هذا السيناريو.',
        ),
      ],
      agentId: noor,
      runId: 'run-noor-3',
    );
    artifacts.addAll([
      _artifact(
        'art-shot',
        'لقطة الرسم.png',
        'image/png',
        48210,
        homeThread,
        null,
        const Duration(hours: 2, minutes: 5),
      ),
      _artifact(
        'art-report',
        'تقرير الذهب الأسبوعي.pdf',
        'application/pdf',
        284310,
        homeThread,
        noor,
        const Duration(hours: 2),
      ),
    ]);
    message(t, 'user', const Duration(hours: 2, minutes: 5), [
      {
        'kind': 'image',
        'artifact_id': 'art-shot',
        'name': 'لقطة الرسم.png',
        'mime_type': 'image/png',
      },
      text('هذه لقطة من الرسم، ما رأيك؟'),
    ]);
    message(
      t,
      'agent',
      const Duration(hours: 2),
      [
        steps(['image_read', 'market_candles'], 6100),
        text(
          'اللقطة تؤكد القناة الصاعدة، والشمعة الأخيرة أغلقت فوق المتوسط. '
          'أرفقتُ لك التقرير الأسبوعي كاملًا.',
        ),
        {
          'kind': 'file',
          'artifact_id': 'art-report',
          'name': 'تقرير الذهب الأسبوعي.pdf',
          'mime_type': 'application/pdf',
        },
      ],
      agentId: noor,
      runId: 'run-noor-4',
    );
    message(
      t,
      'agent',
      const Duration(hours: 1, minutes: 5),
      [
        text('**الإحاطة الصباحية**'),
        {
          'kind': 'card',
          'lines': [
            {'k': 'الذهب', 'v': '2,401.7 (+0.6%)'},
            {'k': 'اليورو', 'v': '1.0806 (−0.2%)'},
            {'k': 'أهم حدث', 'v': 'بيانات الوظائف 16:30'},
          ],
        },
      ],
      agentId: noor,
      runId: 'run-noor-5',
      automated: true,
    );
    t.lastReadSeq = t.nextSeq - 1;
    message(
      t,
      'agent',
      const Duration(minutes: 40),
      [
        text('جهّزتُ لك لوحة أداء الحساب لهذا الأسبوع.'),
        {
          'kind': 'page',
          'page_id': 'pg-dash',
          'version': 2,
          'title': 'لوحة أداء الحساب',
        },
      ],
      agentId: noor,
      runId: 'run-noor-6',
    );
    message(
      t,
      'agent',
      const Duration(minutes: 9),
      [text('تنبيه: اقترب الذهب من 2,412. سأخبرك فور الاختراق.')],
      agentId: noor,
      runId: 'run-noor-7',
    );
    for (final (id, ago) in [
      ('run-noor-6', const Duration(minutes: 41)),
      ('run-noor-7', const Duration(minutes: 10)),
    ]) {
      addRun(id, homeThread, noor, 'completed', ago);
    }
  }

  void _aliChat() {
    final t = _thread('th-ali', agentId: ali);
    message(t, 'user', const Duration(days: 2, hours: 1), [
      text('علي، افتح صفقة بيع صغيرة على اليورو إذا كسر 1.0840.'),
    ]);
    message(
      t,
      'agent',
      const Duration(days: 2),
      [
        text('كسر اليورو 1.0840، ونُفِّذ أمر البيع كما طلبت.'),
        {
          'kind': 'trade_receipt',
          'action': 'sell',
          'symbol': 'EURUSD',
          'volume': '0.50',
          'price': '1.08420',
          'stop_loss': '1.08700',
          'take_profit': '1.07900',
          'broker_ticket': '48213',
          'account_label': _account,
          'simulation': true,
        },
      ],
      agentId: ali,
      runId: 'run-ali-0',
    );
    message(t, 'agent', const Duration(days: 1, hours: 4), [
      {
        'kind': 'ask',
        'status': 'answered',
        'answer': 'executed',
        'text':
            'انقطع الاتصال أثناء إرسال أمر إغلاق جزئي. هل نُفِّذ لدى الوسيط؟',
        'settle_operation': {
          'account_label': _account,
          'summary': 'إغلاق 0.20 من صفقة بيع EURUSD',
        },
        'actions': [
          {'id': 'executed', 'label': 'نُفِّذ'},
          {'id': 'not_executed', 'label': 'لم يُنفَّذ'},
        ],
      },
    ], agentId: ali);
    message(t, 'user', const Duration(minutes: 52), [
      text('راقب الذهب، وأخبرني إذا ظهرت فرصة شراء.'),
    ]);
    message(
      t,
      'agent',
      const Duration(minutes: 47),
      [
        steps(['market_candles', 'market_quote', 'chart_update'], 12800),
        text(
          'اخترق الذهب 2,400 بزخم واضح على إطار الساعة، والدعم القريب عند 2,388. '
          'رسمتُ المستويات على الرسم.',
        ),
        {'kind': 'chart', 'name': 'XAUUSD · ساعة'},
      ],
      agentId: ali,
      runId: 'run-ali-1',
    );
    t.lastReadSeq = t.nextSeq - 1;
    message(
      t,
      'agent',
      const Duration(minutes: 46),
      [
        {
          'kind': 'ask',
          'status': 'pending',
          'text': 'أطلب موافقتك على فتح هذا الأمر.',
          'detail': 'اختراق فوق 2,400 مع زخم صاعد؛ الوقف تحت الدعم القريب.',
          'approval_effect_id': 'eff-order-1',
          'trade_order': {
            'account_label': _account,
            'symbol': 'XAUUSD',
            'side': 'buy',
            'volume': '0.10',
            'entry': '2402.10',
            'stop_loss': '2388.00',
            'take_profit': '2425.00',
            'simulation': true,
          },
          'actions': [
            {'id': 'allow', 'label': 'موافقة'},
            {'id': 'deny', 'label': 'رفض'},
          ],
        },
      ],
      agentId: ali,
      runId: 'run-ali-2',
    );
    addRun(
      'run-ali-1',
      'th-ali',
      ali,
      'completed',
      const Duration(minutes: 47),
    );
    addRun(
      'run-ali-2',
      'th-ali',
      ali,
      'waiting_input',
      const Duration(minutes: 46),
    );
  }

  void _hudaChat() {
    final t = _thread('th-huda', agentId: huda);
    message(t, 'user', const Duration(minutes: 31), [
      text('هدى، لخّصي لي أخبار الفيدرالي لهذا الأسبوع.'),
    ]);
    message(
      t,
      'agent',
      const Duration(minutes: 30),
      [text('بدأتُ القراءة في ستة مصادر. سأرسل لك الملخص خلال دقائق.')],
      agentId: huda,
      runId: 'run-huda-1',
    );
    t.lastReadSeq = t.nextSeq - 1;
    addRun(
      'run-huda-1',
      'th-huda',
      huda,
      'running',
      const Duration(minutes: 30),
    );
  }

  void _samiChat() {
    final t = _thread('th-sami', agentId: sami);
    message(t, 'user', const Duration(days: 6, hours: 2), [
      text('سامي، اكتب تقرير الأسبوع كل جمعة.'),
    ]);
    message(t, 'agent', const Duration(days: 6, hours: 1), [
      text('حاضر. سأكتبه كل جمعة في السادسة مساءً وأرسله صفحةً.'),
    ], agentId: sami);
    message(
      t,
      'agent',
      const Duration(days: 5),
      [
        text('تقرير هذا الأسبوع جاهز: ربح 2.4% مع أربع صفقات رابحة من خمس.'),
        {
          'kind': 'page',
          'page_id': 'pg-weekly',
          'version': 1,
          'title': 'تقرير الأسبوع',
        },
      ],
      agentId: sami,
      automated: true,
    );
    t.lastReadSeq = t.nextSeq - 1;
  }

  void _teamChat() {
    final t = _thread('th-team', groupId: team);
    message(
      t,
      'user',
      const Duration(hours: 5, minutes: 20),
      [text('@علي @نور ما خطتكما للذهب اليوم؟')],
      mentions: [ali, noor],
    );
    message(
      t,
      'agent',
      const Duration(hours: 5, minutes: 18),
      [text('الشراء فوق 2,400 مع وقف تحت 2,388. سأطلب موافقتك قبل أي أمر.')],
      agentId: ali,
      runId: 'run-team-1',
    );
    message(
      t,
      'agent',
      const Duration(hours: 5, minutes: 16),
      [text('وأنا أراقب 2,412 وأنبّهك عند الاختراق.')],
      agentId: noor,
      runId: 'run-team-2',
    );
    t.lastReadSeq = t.nextSeq - 1;
    message(
      t,
      'agent',
      const Duration(hours: 4),
      [text('تنبيه: كلمة رئيس الفيدرالي الساعة 18:00 قد تحرّك الذهب بقوة.')],
      agentId: huda,
      runId: 'run-team-3',
    );
  }

  Json _artifact(
    String id,
    String name,
    String mediaType,
    int size,
    String? threadId,
    String? agentId,
    Duration ago,
  ) => {
    'id': id,
    'agent_id': agentId,
    'thread_id': threadId,
    'kind': 'artifacts',
    'version': 1,
    'payload': {
      'name': name,
      'key': '$id/$name',
      'size': size,
      'media_type': mediaType,
      'sha256': 'demo',
    },
    'state': {},
    'created_at': at(ago),
    'updated_at': at(ago),
  };
}
