// Boots the real app on the demo world: signed in, Arabic, the last chat open, every request
// answered in memory and the event feed played by the demo agents. Push, notifications,
// updates, the server gate and anything else a browser cannot run are never started.
import 'dart:async';
import 'dart:convert';

import 'package:async_redux/async_redux.dart';
import 'package:flutter_secure_storage_platform_interface/flutter_secure_storage_platform_interface.dart';

import '../app/app_strings.dart';
import '../app/services.dart';
import '../app/teardown.dart';
import '../core/storage/local_store.dart';
import '../core/storage/secure_store.dart';
import '../l10n/l10n.dart';
import '../state/actions/session_actions.dart';
import '../state/app_state.dart';
import '../state/realtime.dart';
import 'demo_api.dart';
import 'demo_feed.dart';
import 'demo_storage.dart';
import 'demo_world.dart';

/// Starts the demo and returns the app's store (and the API, for the test that guards it).
Future<(Store<AppState>, DemoApi)> bootDemo({DemoWorld? world}) async {
  final feed = DemoFeed();
  final api = DemoApi(world ?? DemoWorld(), feed);
  const session = StoredSession(
    server: demoServer,
    token: 'demo',
    ownerId: ownerId,
    email: ownerEmail,
  );
  FlutterSecureStoragePlatform.instance = MemorySecureStorage({
    'lonora.session': jsonEncode(session.toJson()),
    'lonora.server': demoServer,
    'lonora.email': ownerEmail,
  });
  useMemoryPrefs({
    'lonora.locale': 'ar',
    'lonora.lastThread.${LocalStore.scope(demoServer, ownerId)}': homeThread,
  });
  await registerServices(
    apiClient: api,
    local: MemoryLocalStore(),
    info: const AppInfo(
      version: '1.0.0',
      buildNumber: '1',
      packageName: 'ai.lonora.android',
    ),
  );
  await L10n.load();
  registerAllStrings();
  registerSignOutHooks();
  final store = Store<AppState>(
    initialState: const AppState(),
    defaultDistinct: true,
  );
  sl.registerSingleton<Store<AppState>>(store);
  realtime = RealtimeController(store, connect: feed.connect);
  api.onUnauthorized = () => handleUnauthorized(store);
  unawaited(store.dispatchAndWait(BootstrapAction()));
  return (store, api);
}
