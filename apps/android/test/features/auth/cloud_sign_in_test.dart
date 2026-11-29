// A build bound to Lonora Cloud (VISION Amendment 8): sign-in shows no server field; email and
// password, Google and Telegram each find the installation through the site (a fake here) and sign
// in there with the proof and the secret only the app knows; an account that is not active says
// so; and the owner's ways to sign in in Settings.
import 'package:async_redux/async_redux.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/api/api_error.dart';
import 'package:lonora/core/json.dart';
import 'package:lonora/features/auth/cloud.dart';
import 'package:lonora/features/auth/sign_in_screen.dart';
import 'package:lonora/features/settings/sign_in_ways_page.dart';
import 'package:lonora/platform/google_identity.dart';
import 'package:lonora/state/app_state.dart';
import 'package:lonora/state/realtime.dart';

import '../../design/harness.dart';
import '../settings_core/feature_harness.dart';

class FakeCloud extends CloudApi {
  FakeCloud({this.state = 'active', this.refuse = false});

  String state;
  bool refuse;
  final List<Json> proofs = [];

  @override
  Future<CloudConfig> config() async => (
    googleClientId: '123-web.apps.googleusercontent.com',
    telegramBot: 'LonoraSignInBot',
  );

  @override
  Future<CloudPlace> locate(Json proof) async {
    proofs.add(proof);
    if (refuse) throw ApiError(status: 401, code: 'unauthorized');
    return (
      state: state,
      server: state == 'active' ? 'https://sara.lonora.test' : null,
      accountUrl: 'https://lonora.test/#account',
    );
  }
}

void main() {
  setUpAll(setUpFeatureTests);
  late FakeCloud cloud;
  late List<MethodCall> launches;

  setUp(() {
    Cloud.url = 'https://lonora.test';
    Cloud.api = cloud = FakeCloud();
    launches = [];
    final messenger =
        TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(GoogleIdentity.channel, (call) async {
      if (call.method == 'available') return true;
      expect(call.arguments, {
        'clientId': '123-web.apps.googleusercontent.com',
        'nonce': isA<String>(),
      });
      return 'google-id-token';
    });
    messenger.setMockMethodCallHandler(
      const MethodChannel('plugins.flutter.io/url_launcher'),
      (call) async {
        launches.add(call);
        // Telegram opens the Mini App, which hands its data back to the app.
        if ('${call.arguments}'.contains('t.me')) {
          pendingTelegramProof.value = 'user=%7B%22id%22%3A4242%7D&signature=s';
        }
        return true;
      },
    );
  });

  tearDown(() {
    Cloud.url = '';
    Cloud.api = CloudApi();
    final messenger =
        TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(GoogleIdentity.channel, null);
    messenger.setMockMethodCallHandler(
      const MethodChannel('plugins.flutter.io/url_launcher'),
      null,
    );
  });

  /// Signing in starts the realtime feed, which nothing here answers: stop it and let its
  /// connect timeout run out.
  Future<void> stopRealtime(WidgetTester tester) async {
    realtime.stop();
    await tester.pump(const Duration(seconds: 11));
  }

  Future<ScriptedApi> pump(
    WidgetTester tester, {
    String locale = 'en',
    AppThemeMode theme = AppThemeMode.light,
  }) async {
    final api = await setUpServices();
    for (final way in ['login', 'google', 'telegram']) {
      api.on(
        'POST /auth/mobile/$way',
        (_) => {
          'token': 'session-token',
          'owner': {'id': 'o1', 'email': 'sara@example.com'},
          'expires_in': 3600,
        },
      );
    }
    final Store<AppState> store = testStore(
      signedIn: false,
      locale: locale,
      theme: theme,
    );
    setFeatureViewport(tester);
    await tester.pumpWidget(
      featureApp(store, testRouter(const SignInScreen())),
    );
    await tester.pumpAndSettle();
    return api;
  }

  testWidgets(
    'a release build asks for no server: email, password, Google, Telegram',
    (tester) async {
      final api = await pump(tester);
      expect(find.byType(EditableText), findsNWidgets(2));
      expect(find.textContaining('Server'), findsNothing);
      expect(api.calls.where((c) => c.path == '/onboarding'), isEmpty);
      expect(find.text('Continue with Google'), findsOneWidget);
      expect(find.text('Continue with Telegram'), findsOneWidget);
      expect(
        find.textContaining('Create an account', findRichText: true),
        findsOneWidget,
      );
    },
  );

  testWidgets(
    'email and password: the site finds the installation, which signs in',
    (tester) async {
      final api = await pump(tester);
      final fields = find.byType(EditableText);
      await tester.enterText(fields.at(0), 'sara@example.com');
      await tester.enterText(fields.at(1), 'correct horse battery');
      await tester.pumpAndSettle();
      await tapAndSettle(tester, find.text('Sign in').last);
      expect(cloud.proofs.single, {
        'method': 'password',
        'email': 'sara@example.com',
        'password': 'correct horse battery',
      });
      expect(api.callsTo('POST', '/auth/mobile/login').single.body, {
        'email': 'sara@example.com',
        'password': 'correct horse battery',
      });
      await stopRealtime(tester);
    },
  );

  testWidgets(
    'Google: the site sees the token, the installation also gets the secret',
    (tester) async {
      final api = await pump(tester);
      await tapAndSettle(tester, find.text('Continue with Google'));
      expect(cloud.proofs.single, {
        'method': 'google',
        'id_token': 'google-id-token',
      });
      final body = asJson(
        api.callsTo('POST', '/auth/mobile/google').single.body,
      );
      expect(body['id_token'], 'google-id-token');
      expect(asStr(body['secret']), isNotEmpty);
      expect(cloud.proofs.single.containsKey('secret'), isFalse);
      await stopRealtime(tester);
    },
  );

  testWidgets(
    'Telegram: the Mini App link carries the commitment of the secret',
    (tester) async {
      final api = await pump(tester);
      await tapAndSettle(tester, find.text('Continue with Telegram'));
      final link = '${launches.single.arguments}';
      expect(link, contains('https://t.me/LonoraSignInBot?startapp='));
      final body = asJson(
        api.callsTo('POST', '/auth/mobile/telegram').single.body,
      );
      expect(link, contains(commitmentOf(asStr(body['secret']))));
      expect(cloud.proofs.single['init_data'], body['init_data']);
      await stopRealtime(tester);
    },
  );

  for (final (state, text) in [
    ('pending', 'waiting for approval'),
    ('suspended', 'is suspended'),
    ('rejected', 'was not approved'),
  ]) {
    testWidgets('an account that is $state says so, with the account link', (
      tester,
    ) async {
      cloud.state = state;
      final api = await pump(tester);
      await tapAndSettle(tester, find.text('Continue with Google'));
      expect(find.textContaining(text), findsOneWidget);
      expect(find.text('Account'), findsOneWidget);
      expect(api.callsTo('POST', '/auth/mobile/google'), isEmpty);
    });
  }

  testWidgets('a Google account the site does not know says how to link it', (
    tester,
  ) async {
    cloud.refuse = true;
    await pump(tester);
    await tapAndSettle(tester, find.text('Continue with Google'));
    expect(find.textContaining('not linked to Lonora'), findsOneWidget);
  });

  group('ways to sign in', () {
    Future<ScriptedApi> pumpWays(WidgetTester tester, Json ways) async {
      final api = await setUpServices();
      api
        ..on('GET /auth/ways', (_) => ways)
        ..on('POST /auth/ways/google', (_) => {...ways, 'google': true})
        ..on('DELETE /auth/ways/telegram', (_) => {...ways, 'telegram': false});
      setFeatureViewport(tester);
      await tester.pumpWidget(
        featureApp(testStore(locale: 'en'), testRouter(const SignInWaysPage())),
      );
      await tester.pumpAndSettle();
      return api;
    }

    const ways = {
      'password': true,
      'google': false,
      'telegram': true,
      'google_available': true,
      'telegram_available': true,
    };

    testWidgets('Google is added with its proof and the secret', (
      tester,
    ) async {
      final api = await pumpWays(tester, ways);
      await tapAndSettle(tester, find.text('Google'));
      final body = asJson(api.callsTo('POST', '/auth/ways/google').single.body);
      expect(body['id_token'], 'google-id-token');
      expect(asStr(body['secret']), isNotEmpty);
    });

    testWidgets('Telegram is removed after a confirmation', (tester) async {
      final api = await pumpWays(tester, ways);
      await tapAndSettle(tester, find.text('Telegram'));
      expect(api.callsTo('DELETE', '/auth/ways/telegram'), isEmpty);
      await tapAndSettle(tester, find.text('Remove'));
      expect(api.callsTo('DELETE', '/auth/ways/telegram'), hasLength(1));
    });
  });

  for (final v in [
    (name: 'light_ar', locale: 'ar', theme: AppThemeMode.light),
    (name: 'dark_en', locale: 'en', theme: AppThemeMode.dark),
  ]) {
    testWidgets('golden cloud sign-in ${v.name}', (tester) async {
      await withRealShadows(() async {
        await pump(tester, locale: v.locale, theme: v.theme);
        await expectLater(
          find.byType(WidgetsApp),
          matchesGoldenFile('goldens/cloud_sign_in_${v.name}.png'),
        );
      });
    });
  }
}
