// A recording ApiClient for tests: answers from routes, keeps what was sent.
import 'dart:convert';

import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/core/api/api_error.dart';

/// Records every request; answers from [routes] (`METHOD path` → value, a Future of one,
/// or ApiError).
class FakeApi extends ApiClient {
  FakeApi(this.routes) : super(userAgent: 'test');

  final Map<String, Object? Function(Object? body)> routes;
  final List<String> calls = [];

  /// A copy of each body as it was sent.
  final List<Object?> bodies = [];

  /// The body objects themselves (a caller that clears its map after sending shows here).
  final List<Object?> sentBodies = [];

  Future<dynamic> _answer(String key, Object? body) async {
    calls.add(key);
    bodies.add(body == null ? null : jsonDecode(jsonEncode(body)));
    sentBodies.add(body);
    final route = routes[key];
    if (route == null) throw ApiError(status: 404, code: 'endpoint_not_found');
    final value = await Future<Object?>.value(route(body));
    if (value is ApiError) throw value;
    return value;
  }

  @override
  Future<dynamic> get(
    String path, {
    Map<String, Object?>? query,
    Duration? timeout,
  }) {
    final q = query == null || query.isEmpty
        ? ''
        : '?${query.entries.map((e) => '${e.key}=${e.value}').join('&')}';
    return _answer('GET $path$q', null);
  }

  @override
  Future<dynamic> post(String path, [Object? body]) =>
      _answer('POST $path', body);

  @override
  Future<dynamic> patch(String path, [Object? body]) =>
      _answer('PATCH $path', body);

  @override
  Future<dynamic> put(String path, [Object? body]) =>
      _answer('PUT $path', body);
}
