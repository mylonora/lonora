// «The owner opened the app» (`POST /app-opens`): the phone's IANA zone, at most once per
// foreground and once per owner day (from 04:00 on the phone's clock, as the server files
// it); a failed post is ignored and the day's next foreground posts again; nothing without a
// zone (the background isolate has no channel) or a signed-in owner. Fakes only.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/core/api/api_error.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/platform/heads_up.dart';
import 'package:lonora/state/app_state.dart';

import '../features/voice/voice_fakes.dart';

const _owner = SessionState(
  status: SessionStatus.signedIn,
  server: 'https://lonora.example.com',
  owner: Owner(id: 'owner-1', email: 'o@example.com'),
);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late FakeApi api;
  var now = DateTime(2026, 11, 27, 8, 30);

  List<Object?> posts() => [
    for (final c in api.calls)
      if (c.method == 'POST' && c.path == '/app-opens') c.body,
  ];

  setUp(() {
    api = FakeApi();
    if (sl.isRegistered<ApiClient>()) sl.unregister<ApiClient>();
    sl.registerSingleton<ApiClient>(api);
    AppOpens.resetForTest();
    now = DateTime(2026, 11, 27, 8, 30);
    AppOpens.clock = () => now;
    AppOpens.zone = () async => 'Asia/Riyadh';
  });
  tearDown(AppOpens.resetForTest);

  test('the owner day starts at 04:00 on the phone\'s clock', () {
    expect(AppOpens.ownerDay(DateTime(2026, 11, 27, 4)), '2026-11-27');
    expect(AppOpens.ownerDay(DateTime(2026, 11, 27, 3, 59)), '2026-11-26');
    expect(AppOpens.ownerDay(DateTime(2026, 3, 1, 0, 30)), '2026-02-28');
    expect(AppOpens.ownerDay(DateTime(2027, 1, 1, 1)), '2026-12-31');
  });

  test('the phone\'s zone, once per owner day', () async {
    await AppOpens.report(_owner);
    expect(posts(), [
      {'timezone': 'Asia/Riyadh'},
    ]);

    // The notification shade closing (no background in between) is not an open.
    await AppOpens.report(_owner);
    // Back from the background the same owner day (before 04:00 the next morning).
    AppOpens.left();
    now = DateTime(2026, 11, 28, 3, 50);
    await AppOpens.report(_owner);
    expect(posts(), hasLength(1));

    AppOpens.left();
    now = DateTime(2026, 11, 28, 4, 5);
    await AppOpens.report(_owner);
    expect(posts(), hasLength(2));
  });

  test(
    'a failed post is ignored; the day\'s next foreground posts again',
    () async {
      api.on('POST /app-opens', (_) => ApiError.network());
      await AppOpens.report(_owner);
      expect(posts(), hasLength(1));
      // At most once per foreground, even after a failure.
      await AppOpens.report(_owner);
      expect(posts(), hasLength(1));

      api.routes.remove('POST /app-opens');
      AppOpens.left();
      await AppOpens.report(_owner);
      expect(posts(), hasLength(2));
    },
  );

  test(
    'no zone channel (the background isolate, tests): nothing is posted',
    () async {
      AppOpens.resetForTest();
      await AppOpens.report(_owner);
      AppOpens.zone = () async => null;
      AppOpens.left();
      await AppOpens.report(_owner);
      expect(api.calls, isEmpty);
    },
  );

  test(
    'only for a signed-in owner; another owner the same day is new',
    () async {
      await AppOpens.report(
        const SessionState(status: SessionStatus.signedOut),
      );
      expect(api.calls, isEmpty);
      await AppOpens.report(_owner);
      AppOpens.left();
      await AppOpens.report(
        const SessionState(
          status: SessionStatus.signedIn,
          server: 'https://lonora.example.com',
          owner: Owner(id: 'owner-2', email: 'p@example.com'),
        ),
      );
      expect(posts(), hasLength(2));
    },
  );

  test('one place posts an open, and no background entry point reaches it', () {
    final named = [
      for (final f in Directory('lib').listSync(recursive: true))
        if (f is File &&
            f.path.endsWith('.dart') &&
            f.readAsStringSync().contains("post('/app-opens'"))
          f.path,
    ];
    expect(named, ['lib/platform/heads_up.dart']);
    // Everything the background isolates can load: the background check's and the
    // notification actions' `@pragma('vm:entry-point')` handlers and what they import.
    const entries = [
      'lib/platform/background/background_sync.dart',
      'lib/platform/notifications/local_notifications.dart',
    ];
    for (final entry in entries) {
      expect(
        File(entry).readAsStringSync(),
        contains("@pragma('vm:entry-point')"),
        reason: entry,
      );
    }
    final reachable = _imports(entries);
    expect(reachable, contains('lib/platform/background/poll_logic.dart'));
    expect(reachable, isNot(contains('lib/platform/heads_up.dart')));
    for (final path in reachable) {
      expect(
        File(path).readAsStringSync().contains('AppOpens'),
        isFalse,
        reason: path,
      );
    }
  });
}

/// The app's own files [entries] reach through imports and exports (relative and
/// `package:lonora/`), [entries] included.
Set<String> _imports(List<String> entries) {
  final directive = RegExp(
    r'''^\s*(?:import|export)\s+['"]([^'"]+)['"]''',
    multiLine: true,
  );
  final seen = <String>{};
  final queue = [...entries];
  while (queue.isNotEmpty) {
    final path = queue.removeLast();
    if (!seen.add(path)) continue;
    final source = File(path).readAsStringSync();
    for (final m in directive.allMatches(source)) {
      final uri = m.group(1)!;
      final String target;
      if (uri.startsWith('package:lonora/')) {
        target = 'lib/${uri.substring('package:lonora/'.length)}';
      } else if (uri.contains(':')) {
        continue; // dart: and other packages
      } else {
        target = File(path).parent.uri.resolve(uri).toFilePath();
      }
      final normal = Uri.file(target).normalizePath().toFilePath();
      if (File(normal).existsSync()) queue.add(normal);
    }
  }
  return seen;
}
