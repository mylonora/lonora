// What a page needs to draw, kept on this phone (09 §9.5.3): the page runtime
// (`GET /assets/page-runtime.js`, revalidated by its ETag) and the last opened version of each
// page with its pictures, so a page opened once stays readable offline. Both live in the
// owner's local store and go with the session.
import 'package:async_redux/async_redux.dart' show Store;

import '../../app/services.dart';
import '../../core/json.dart';
import '../../core/storage/local_store.dart';
import '../../state/app_state.dart';
import 'pages_api.dart';

const _runtimeName = 'page-runtime';

String? _scope() {
  if (!sl.isRegistered<Store<AppState>>()) return null;
  final session = appStore.state.session;
  final owner = session.owner, server = session.server;
  return owner == null || server == null
      ? null
      : LocalStore.scope(server, owner.id);
}

/// The runtime: the server's when it answers (304 keeps the kept copy), the kept copy when it
/// does not.
Future<String> pageRuntime() async {
  final scope = _scope();
  final kept = scope == null
      ? const <String, Object?>{}
      : asJson(await localStore.read(scope, _runtimeName));
  final keptSource = asString(kept['source']);
  try {
    final fresh = await api.revalidate(
      '/assets/page-runtime.js',
      keptSource == null ? null : asString(kept['etag']),
    );
    final body = fresh.body;
    if (body == null && keptSource != null) return keptSource;
    if (body == null) throw StateError('page_runtime_missing');
    if (scope != null) {
      await localStore.write(scope, _runtimeName, {
        'etag': fresh.etag,
        'source': body,
      });
    }
    return body;
  } catch (_) {
    if (keptSource != null) return keptSource;
    rethrow;
  }
}

/// A page as last opened: its record and its pictures as data: URIs.
typedef KeptPage = ({PageDetail page, Map<String, String> images});

String _pageName(String id) => 'page-$id';

Future<void> keepPage(KeptPage kept) async {
  final scope = _scope();
  if (scope == null) return;
  await localStore.write(scope, _pageName(kept.page.id), {
    'page': kept.page.raw,
    'images': kept.images,
  });
}

Future<KeptPage?> keptPage(String id) async {
  final scope = _scope();
  if (scope == null) return null;
  final j = asJson(await localStore.read(scope, _pageName(id)));
  if (j.isEmpty) return null;
  return (
    page: PageDetail(asJson(j['page'])),
    images: {
      for (final e in asJson(j['images']).entries)
        if (e.value is String) e.key: e.value as String,
    },
  );
}

/// A deleted or revoked page is not kept.
Future<void> forgetPage(String id) async {
  final scope = _scope();
  if (scope != null) await localStore.write(scope, _pageName(id), null);
}
