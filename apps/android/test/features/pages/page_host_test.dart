// One open page: the newest version drawn with its pictures as data: URIs; a page's ask runs only
// after the reader's tap and its answer goes back into the page; the reader's state is saved
// without a tap; a deleted page reads as gone.
import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart' show CancelToken;
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/core/api/api_error.dart';
import 'package:lonora/features/pages/page_host.dart';
import 'package:lonora/features/pages/sandboxed_web_view.dart';

class _Api extends ApiClient {
  _Api() : super(userAgent: 'test');

  bool gone = false;
  List<String>? appAbilities;
  final calls = <String>[];
  final bodies = <Object?>[];

  @override
  Future<dynamic> get(
    String path, {
    Map<String, Object?>? query,
    Duration? timeout,
  }) async {
    calls.add('GET $path');
    if (gone) throw ApiError(status: 404, code: 'page_not_found');
    return {
      'id': 'p1',
      'title': 'Plan',
      'version': 2,
      'code': 'export default () => <p>hi</p>',
      'images': {'chart': 'abc'},
      'abilities': ['ask'],
      'owner': true,
      'reader_state': {'tab': 'a'},
      'app_abilities': appAbilities,
    };
  }

  @override
  Future<dynamic> getWith(String path, Map<String, String> headers) async {
    calls.add('GET $path app=${headers['X-Lonora-Page-App']}');
    return get(path);
  }

  @override
  Future<Uint8List> bytes(
    String path, {
    Map<String, Object?>? query,
    void Function(int, int)? onProgress,
  }) async {
    calls.add('BYTES $path');
    return Uint8List.fromList([1, 2, 3]);
  }

  @override
  Future<({String? body, String? etag})> revalidate(
    String path,
    String? etag,
  ) async => (body: 'window.LonoraPage={mount(){}}', etag: '"r1"');

  @override
  Future<dynamic> put(String path, [Object? body]) async {
    calls.add('PUT $path');
    bodies.add(body);
    return {};
  }

  @override
  Stream<Object?> postLines(
    String path,
    Object body, {
    CancelToken? cancel,
  }) async* {
    calls.add('POST $path');
    bodies.add(body);
    yield {'type': 'working'};
    yield {'type': 'answer', 'text': 'Because.'};
  }
}

class _Surface implements PageSurface {
  String? document;
  final runs = <String>[];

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
  Widget build(BuildContext context) => const SizedBox();

  @override
  Future<void> dispose() async {}
}

const _look = (
  theme: 'light',
  lang: 'ar',
  bottomInset: 0,
  background: Color(0xFFFFFFFF),
);

void _tap(PageHost host) => host.taps
  ..down(const PointerDownEvent(position: Offset(5, 5)))
  ..up(const PointerUpEvent(position: Offset(5, 5)));

void main() {
  late _Api api;
  late _Surface surface;

  setUp(() async {
    await sl.reset();
    api = _Api();
    sl.registerSingleton<ApiClient>(api);
    surface = _Surface();
  });

  test('draws the newest version with its pictures and the ask flag', () async {
    final host = PageHost(pageId: 'p1', surface: () => surface);
    await host.open(_look);
    expect(host.status, PageStatus.ready);
    expect(api.calls, ['GET /pages/p1', 'BYTES /pages/p1/images/abc']);
    final doc = surface.document!;
    expect(doc, contains('data-ask'));
    expect(doc, isNot(contains('data-reply')));
    expect(doc, contains('"chart":"data:image/webp;base64,AQID"'));
    expect(doc, contains('"state":{"tab":"a"}'));
    expect(doc, contains('lang="ar" dir="rtl"'));
    host.dispose();
  });

  test('an ask runs only after a tap, and its answer goes back', () async {
    final host = PageHost(pageId: 'p1', surface: () => surface);
    await host.open(_look);
    final ask = jsonEncode({
      'type': 'lonora-page:ask',
      'id': 'q1',
      'text': 'why?',
    });
    host.receive(ask);
    await pumpEventQueue();
    expect(api.calls.where((c) => c.startsWith('POST')), isEmpty);

    _tap(host);
    host.receive(ask);
    await pumpEventQueue();
    expect(api.calls.last, 'POST /pages/p1/ask');
    expect((api.bodies.last! as Map)['text'], 'why?');
    expect(
      surface.runs.single,
      contains('"id":"q1","ok":true,"text":"Because."'),
    );

    host.receive(ask);
    await pumpEventQueue();
    expect(
      api.calls.where((c) => c.startsWith('POST')),
      hasLength(1),
      reason: 'one action per tap',
    );
    host.dispose();
  });

  test('the reader state is saved without a tap', () async {
    final host = PageHost(
      pageId: 'p1',
      surface: () => surface,
      stateDelay: Duration.zero,
    );
    await host.open(_look);
    host.receive(
      jsonEncode({
        'type': 'lonora-page:state',
        'values': {'tab': 'b'},
      }),
    );
    await Future<void>.delayed(const Duration(milliseconds: 10));
    expect(api.calls.last, 'PUT /pages/p1/state');
    expect(api.bodies.last, {
      'values': {'tab': 'b'},
    });
    host.dispose();
  });

  test(
    'a notification posts only in app mode with the notify ability',
    () async {
      final notify = jsonEncode({
        'type': 'lonora-page:notify',
        'title': 'Gold',
        'body': 'Above 2,400',
      });
      final posted = <String>[];
      void post(String title, String body) => posted.add('$title|$body');

      final plain = PageHost(pageId: 'p1', surface: () => surface)
        ..onNotify = post;
      await plain.open(_look);
      plain.receive(notify);
      expect(plain.appMode, isFalse);
      expect(posted, isEmpty);
      plain.dispose();

      api.appAbilities = ['ask'];
      final noAbility = PageHost(pageId: 'p1', surface: () => _Surface())
        ..appToken = 'lnpa_x'
        ..onNotify = post;
      await noAbility.open(_look);
      noAbility.receive(notify);
      expect(noAbility.appMode, isTrue);
      expect(posted, isEmpty);
      noAbility.dispose();

      api.appAbilities = ['notify'];
      final app = PageHost(pageId: 'p1', surface: () => _Surface())
        ..appToken = 'lnpa_x'
        ..onNotify = post;
      await app.open(_look);
      app.receive(notify);
      expect(api.calls, contains('GET /pages/p1 app=lnpa_x'));
      expect(posted, ['Gold|Above 2,400']);
      app.dispose();
    },
  );

  test('a deleted page reads as gone', () async {
    api.gone = true;
    final host = PageHost(pageId: 'p1', surface: () => surface);
    await host.open(_look);
    expect(host.status, PageStatus.gone);
    expect(surface.document, isNull);
    host.dispose();
  });
}
