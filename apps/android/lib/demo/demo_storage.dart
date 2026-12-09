// In-memory stores for the web demo: the page it is hosted in may refuse localStorage and
// IndexedDB, so nothing touches the browser's storage.
import 'package:flutter_secure_storage_platform_interface/flutter_secure_storage_platform_interface.dart';
import 'package:shared_preferences_platform_interface/shared_preferences_platform_interface.dart';

import '../core/storage/local_store.dart';

/// Every secure-storage read and write of the app (session, lock, page shortcuts) in memory.
class MemorySecureStorage extends FlutterSecureStoragePlatform {
  MemorySecureStorage(Map<String, String> values) : _values = {...values};

  final Map<String, String> _values;

  @override
  Future<bool> containsKey({
    required String key,
    required Map<String, String> options,
  }) async => _values.containsKey(key);

  @override
  Future<void> delete({
    required String key,
    required Map<String, String> options,
  }) async => _values.remove(key);

  @override
  Future<void> deleteAll({required Map<String, String> options}) async =>
      _values.clear();

  @override
  Future<String?> read({
    required String key,
    required Map<String, String> options,
  }) async => _values[key];

  @override
  Future<Map<String, String>> readAll({
    required Map<String, String> options,
  }) async => {..._values};

  @override
  Future<void> write({
    required String key,
    required String value,
    required Map<String, String> options,
  }) async => _values[key] = value;
}

/// The app's JSON documents (shell and thread caches, outbox) in memory.
class MemoryLocalStore implements LocalStore {
  final Map<String, Object?> _docs = {};

  @override
  Future<Object?> read(String scope, String name) async =>
      _docs['$scope/$name'];

  @override
  Future<void> write(String scope, String name, Object? value) async {
    if (value == null) {
      _docs.remove('$scope/$name');
    } else {
      _docs['$scope/$name'] = value;
    }
  }

  @override
  Future<void> clearScope(String scope) async =>
      _docs.removeWhere((key, _) => key.startsWith('$scope/'));
}

/// Device preferences in memory, starting from [values] (keys as the app names them).
void useMemoryPrefs(Map<String, Object> values) {
  SharedPreferencesStorePlatform.instance =
      InMemorySharedPreferencesStore.withData({
        for (final e in values.entries) 'flutter.${e.key}': e.value,
      });
}
