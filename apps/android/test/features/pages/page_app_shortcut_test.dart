// A page on the home screen: the token stays on the phone under the app's id and only for its
// page, the shortcut opens the page from that app, and a phone that cannot pin removes the app.
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/features/pages/page_app_shortcut.dart';
import 'package:lonora/features/pages/pages_api.dart';

class _Api extends ApiClient {
  _Api() : super(userAgent: 'test');
  final calls = <String>[];

  @override
  Future<dynamic> post(String path, [Object? body]) async {
    calls.add('POST $path $body');
    return {'id': 'a1', 'token': 'lnpa_secret'};
  }

  @override
  Future<dynamic> delete(String path, {Map<String, Object?>? query}) async {
    calls.add('DELETE $path');
    return {'ok': true};
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late _Api api;
  late List<MethodCall> platform;
  var pins = true;
  const page = PageDetail({
    'id': 'p1',
    'title': 'Gold plan',
    'abilities': ['ask', 'notify'],
    'owner': true,
  });

  setUp(() async {
    await sl.reset();
    api = _Api();
    sl.registerSingleton<ApiClient>(api);
    FlutterSecureStorage.setMockInitialValues({});
    platform = [];
    pins = true;
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(PageApps.channel, (call) async {
          platform.add(call);
          return call.method == 'pinPageShortcut' ? pins : null;
        });
  });

  test('adding keeps the token for its page and pins the shortcut', () async {
    expect(await PageApps.add(page), isTrue);
    expect(api.calls, ['POST /pages/p1/app {abilities: [ask, notify]}']);
    expect(platform.single.method, 'pinPageShortcut');
    expect(platform.single.arguments, {
      'id': 'a1',
      'label': 'Gold plan',
      'uri': 'lonora://pages/p1?app=a1',
    });
    expect(await PageApps.token('a1', 'p1'), 'lnpa_secret');
    expect(await PageApps.token('a1', 'p2'), isNull);

    await PageApps.remove('a1');
    expect(api.calls.last, 'DELETE /pages/apps/a1');
    expect(platform.last.method, 'disablePageShortcut');
    expect(await PageApps.token('a1', 'p1'), isNull);
  });

  test('a phone that cannot pin removes the app again', () async {
    pins = false;
    expect(await PageApps.add(page), isFalse);
    expect(api.calls.last, 'DELETE /pages/apps/a1');
    expect(await PageApps.token('a1', 'p1'), isNull);
  });
}
