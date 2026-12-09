// The Pages screens: an agent's list (pinned first, a change read again after it), its menu
// (delete asks first), the share screen (visibility, grants, the link), the shared list, the
// chat card (live preview, an older card as its title, a deleted page) and the newest card per
// page; goldens.
//
// Regenerate goldens with: flutter test --update-goldens test/features/pages
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:lonora/core/api/api_error.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/features/chats/chat_text.dart' show chatClock;
import 'package:lonora/features/pages/page_card.dart';
import 'package:lonora/features/pages/page_share_screen.dart';
import 'package:lonora/features/pages/pages_screen.dart';
import 'package:lonora/features/pages/pages_strings.dart';
import 'package:lonora/features/pages/sandboxed_web_view.dart';
import 'package:lonora/features/pages/shared_pages_screen.dart';

import '../../design/harness.dart';
import '../settings_core/feature_harness.dart';

/// Also answers the page runtime and pictures, which the card's preview reads.
class _Api extends ScriptedApi {
  @override
  Future<({String? body, String? etag})> revalidate(
    String path,
    String? etag,
  ) async => (body: 'window.LonoraPage={mount(){}}', etag: '"r1"');

  @override
  Future<Uint8List> bytes(
    String path, {
    Map<String, Object?>? query,
    void Function(int, int)? onProgress,
  }) async => Uint8List(0);
}

class _Surface implements PageSurface {
  final runs = <String>[];

  @override
  Future<void> load(
    String document, {
    required Color background,
    required ValueChanged<String> onMessage,
    required ValueChanged<String> onError,
  }) async {}

  @override
  Future<void> run(String javaScript) async => runs.add(javaScript);

  @override
  Widget build(BuildContext context) => const ColoredBox(
    color: Color(0xFFE8EEF4),
    child: Align(
      alignment: AlignmentDirectional.topStart,
      child: Padding(
        padding: EdgeInsets.all(12),
        child: SizedBox(
          width: 120,
          height: 14,
          child: ColoredBox(color: Color(0xFF9FB3C8)),
        ),
      ),
    ),
  );

  @override
  Future<void> dispose() async {}
}

Map<String, Object?> _summary(
  String id,
  String title, {
  String visibility = 'private',
  bool pinned = false,
}) => {
  'id': id,
  'title': title,
  'visibility': visibility,
  'version': 1,
  'pinned_at': pinned ? '2026-12-01T09:00:00Z' : null,
  'updated_at': '2026-12-01T09:00:00Z',
};

Map<String, Object?> _detail(String visibility) => {
  ..._summary('p1', 'Gold plan', visibility: visibility),
  'current_version': 1,
  'code': 'export default () => null',
  'images': <String, String>{},
  'abilities': <String>[],
  'owner': true,
  'share_url': visibility == 'link' ? '/p/gold-plan-abc' : null,
  'reader_state': <String, Object?>{},
};

late _Api _fake;

Future<void> _pump(
  WidgetTester tester,
  Widget screen, {
  String locale = 'en',
}) async {
  setFeatureViewport(tester);
  await tester.pumpWidget(
    featureApp(
      testStore(locale: locale),
      GoRouter(
        initialLocation: '/home',
        routes: [
          GoRoute(path: '/home', builder: (_, _) => screen),
          GoRoute(
            path: '/pages/:id',
            builder: (_, s) => StubPage(location: s.uri.toString()),
            routes: [
              GoRoute(
                path: 'share',
                builder: (_, s) => StubPage(location: s.uri.toString()),
              ),
              GoRoute(
                path: 'review',
                builder: (_, s) => StubPage(location: s.uri.toString()),
              ),
            ],
          ),
        ],
      ),
    ),
  );
  await tester.pumpAndSettle();
}

Message _message(String id, String pageId, int version) => Message.fromJson({
  'id': id,
  'thread_id': 't1',
  'role': 'assistant',
  'blocks': [
    {'kind': 'page', 'page_id': pageId, 'version': version, 'title': 'Plan'},
  ],
});

void main() {
  setUpAll(() async {
    await setUpFeatureTests();
    registerPagesStrings(testL10n);
  });

  setUp(() async {
    _fake = _Api();
    await setUpServices(scripted: _fake);
    // The list's times are relative to now: a fixed day keeps the goldens stable.
    chatClock = () => DateTime.utc(2026, 12, 4, 12);
  });
  tearDown(() => chatClock = DateTime.now);

  test(
    'the newest card of each page is its highest version, the later on a tie',
    () {
      final newest = newestPageCards([
        _message('m1', 'p1', 1),
        _message('m2', 'p1', 2),
        _message('m3', 'p2', 1),
        _message('m4', 'p1', 2),
      ]);
      expect(newest, {'p1': 'm4:2', 'p2': 'm3:1'});
    },
  );

  testWidgets(
    'the list shows pinned pages first and reads again after a delete',
    (tester) async {
      var pages = [
        _summary('p2', 'Weekly notes'),
        _summary('p1', 'Gold plan', pinned: true, visibility: 'link'),
      ];
      _fake
        ..on('GET /pages', (_) => {'pages': pages, 'next_cursor': null})
        ..on('DELETE /pages/p2', (_) {
          pages = [pages.last];
          return {};
        });
      await _pump(tester, const PagesScreen(agentId: 'agent-1'));
      expect(find.text('Pinned'), findsOneWidget);
      expect(
        tester.getTopLeft(find.text('Gold plan')).dy,
        lessThan(tester.getTopLeft(find.text('Weekly notes')).dy),
      );

      await tester.longPress(find.text('Weekly notes'));
      await tester.pumpAndSettle();
      expect(find.text('Copy link'), findsNothing);
      await tester.tap(find.text('Delete'));
      await tester.pumpAndSettle();
      expect(find.text('Delete Weekly notes?'), findsOneWidget);
      await tester.tap(find.text('Delete').last);
      await tester.pumpAndSettle();
      expect(_fake.callsTo('DELETE', '/pages/p2'), hasLength(1));
      expect(find.text('Weekly notes'), findsNothing);
    },
  );

  testWidgets('an empty list says where pages come from', (tester) async {
    _fake.on('GET /pages', (_) => {'pages': <Object>[], 'next_cursor': null});
    await _pump(tester, const PagesScreen(groupId: 'g1'));
    expect(
      find.text('Pages this agent builds for you appear here.'),
      findsOneWidget,
    );
  });

  testWidgets('sharing by link shows the address', (tester) async {
    var visibility = 'private';
    _fake
      ..configure(server: testServer, token: 'token')
      ..on('GET /pages/p1', (_) => _detail(visibility))
      ..on('PUT /pages/p1/visibility', (body) {
        visibility = (body! as Map)['visibility'] as String;
        return {'share_url': '/p/gold-plan-abc'};
      });
    await _pump(tester, const PageShareScreen(pageId: 'p1'));
    await tester.tap(find.text('Anyone with the link'));
    await tester.pumpAndSettle();
    expect(_fake.callsTo('PUT', '/pages/p1/visibility').single.body, {
      'visibility': 'link',
    });
    expect(find.textContaining('$testServer/p/gold-plan-abc'), findsOneWidget);
  });

  testWidgets('pages shared with you name who shared them', (tester) async {
    _fake.on(
      'GET /pages/shared',
      (_) => {
        'pages': [
          {..._summary('p9', 'Budget'), 'owner_name': 'Sara'},
        ],
      },
    );
    await _pump(tester, const SharedPagesScreen());
    expect(find.textContaining('From Sara'), findsOneWidget);
    await tester.tap(find.text('Budget'));
    await tester.pumpAndSettle();
    expect(find.text('stub:/pages/p9/review'), findsOneWidget);
  });

  testWidgets('a deleted page says so on its card', (tester) async {
    _fake.on(
      'GET /pages/p1',
      (_) => throw ApiError(status: 404, code: 'page_not_found'),
    );
    final block = _message('m1', 'p1', 1).blocks.single as PageBlock;
    await _pump(
      tester,
      PageCard(block: block, threadId: 't1', surface: _Surface.new),
    );
    expect(find.text('This page was deleted'), findsOneWidget);
  });

  for (final v in goldenVariants) {
    testWidgets('golden list ${v.name}', (tester) async {
      _fake.on(
        'GET /pages',
        (_) => {
          'pages': [
            _summary('p1', 'Gold plan', pinned: true, visibility: 'link'),
            _summary('p2', 'Weekly notes', visibility: 'people'),
            _summary('p3', 'Reading list'),
          ],
          'next_cursor': 'c2',
        },
      );
      await withRealShadows(() async {
        await _pump(
          tester,
          const PagesScreen(agentId: 'agent-1'),
          locale: v.locale,
        );
        await expectLater(
          find.byType(MaterialApp),
          matchesGoldenFile('goldens/pages_list_${v.name}.png'),
        );
      });
    });
  }

  testWidgets('golden share light_ar', (tester) async {
    _fake
      ..configure(server: testServer, token: 'token')
      ..on('GET /pages/p1', (_) => _detail('people'))
      ..on(
        'GET /pages/p1/grants',
        (_) => {
          'grants': [
            {'id': 'g1', 'email': 'sara@example.com'},
          ],
        },
      );
    await withRealShadows(() async {
      await _pump(tester, const PageShareScreen(pageId: 'p1'), locale: 'ar');
      await expectLater(
        find.byType(MaterialApp),
        matchesGoldenFile('goldens/page_share_light_ar.png'),
      );
    });
  });

  testWidgets('golden cards light_ar: ready, superseded, deleted', (
    tester,
  ) async {
    _fake
      ..on('GET /pages/p1', (_) => _detail('link'))
      ..on(
        'GET /pages/p2',
        (_) => throw ApiError(status: 404, code: 'page_not_found'),
      );
    final ready = _message('m2', 'p1', 2).blocks.single as PageBlock;
    final old = _message('m1', 'p1', 1).blocks.single as PageBlock;
    final gone = _message('m3', 'p2', 1).blocks.single as PageBlock;
    await withRealShadows(() async {
      await _pump(
        tester,
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 72, 16, 0),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              PageCard(block: old, threadId: 't1', superseded: true),
              const SizedBox(height: 12),
              PageCard(block: ready, threadId: 't1', surface: _Surface.new),
              const SizedBox(height: 12),
              PageCard(block: gone, threadId: 't1', surface: _Surface.new),
            ],
          ),
        ),
        locale: 'ar',
      );
      await expectLater(
        find.byType(MaterialApp),
        matchesGoldenFile('goldens/page_cards_light_ar.png'),
      );
    });
  });
}
