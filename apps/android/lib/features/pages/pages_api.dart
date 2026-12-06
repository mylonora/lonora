// The owner's pages (09 §9.4.7, 11 §11.6): the list (`GET /pages`, optionally one agent's or
// group's), one page (`GET /pages/{id}`), its settings, the reader's state, its pictures and
// asks. Every call is made by Dart; the page's WebView never holds the session.
import 'dart:convert';

import 'package:dio/dio.dart' show CancelToken;
import 'package:flutter/foundation.dart';

import '../../app/services.dart';
import '../../core/json.dart';

const pageTitleMaxLength = 200;

/// `private`, `people` or `link`.
typedef PageVisibility = String;

@immutable
class PageSummary {
  const PageSummary(this.raw);
  final Json raw;

  String get id => asStr(raw['id']);
  String get title => asStr(raw['title']);
  String? get icon => asString(raw['icon']);
  String? get iconColor => asString(raw['icon_color']);
  PageVisibility get visibility => asStr(raw['visibility'], 'private');
  int get version => asInt(raw['version']) ?? 1;
  DateTime? get pinnedAt => asDate(raw['pinned_at']);
  DateTime? get updatedAt => asDate(raw['updated_at']);
}

@immutable
class PageDetail extends PageSummary {
  const PageDetail(super.raw);

  int get currentVersion => asInt(raw['current_version']) ?? version;
  String get code => asStr(raw['code']);

  /// Picture names to their digests.
  Map<String, String> get images => {
    for (final e in asJson(raw['images']).entries)
      if (e.value is String) e.key: e.value as String,
  };
  List<String> get abilities => asStringList(raw['abilities']);
  bool get owner => raw['owner'] == true;
  String? get sharePath => asString(raw['share_url']);
  Json get readerState => asJson(raw['reader_state']);

  /// The abilities of the home-screen app it was opened from, when it was.
  List<String>? get appAbilities =>
      raw['app_abilities'] is List ? asStringList(raw['app_abilities']) : null;
}

String _path(String id) => '/pages/${Uri.encodeComponent(id)}';

Future<(List<PageSummary>, String?)> fetchPages({
  String? agentId,
  String? groupId,
  String? cursor,
}) async {
  final body = asJson(
    await api.get(
      '/pages',
      query: {'agent_id': agentId, 'group_id': groupId, 'cursor': cursor},
    ),
  );
  return (
    [for (final p in asJsonList(body['pages'])) PageSummary(p)],
    asString(body['next_cursor']),
  );
}

Future<PageDetail> fetchPage(String id, {String? appToken}) async => PageDetail(
  asJson(
    appToken == null
        ? await api.get(_path(id))
        : await api.getWith(_path(id), {'X-Lonora-Page-App': appToken}),
  ),
);

/// The picture as a data: URI (pages have no network).
Future<String> fetchPageImage(String pageId, String digest) async {
  final bytes = await api.bytes(
    '${_path(pageId)}/images/${Uri.encodeComponent(digest)}',
  );
  return 'data:image/webp;base64,${base64Encode(bytes)}';
}

Future<void> savePageState(String id, Map<String, Object?> values) =>
    api.put('${_path(id)}/state', {'values': values});

/// The page's question sent to its chat; the stream's `answer` or `failed` text.
Future<({bool ok, String text})> askPage(
  String id,
  String text,
  String clientNonce, {
  CancelToken? cancel,
}) async {
  await for (final event in api.postLines('${_path(id)}/ask', {
    'text': text,
    'client_nonce': clientNonce,
  }, cancel: cancel)) {
    final e = asJson(event);
    switch (asStr(e['type'])) {
      case 'answer':
        return (ok: true, text: asStr(e['text']));
      case 'failed':
        return (ok: false, text: asStr(e['text']));
    }
  }
  return (ok: false, text: '');
}

Future<void> renamePage(String id, String title) =>
    api.patch(_path(id), {'title': title});

Future<String?> setPageVisibility(String id, PageVisibility visibility) async =>
    asString(
      asJson(
        await api.put('${_path(id)}/visibility', {'visibility': visibility}),
      )['share_url'],
    );

Future<void> pinPage(String id, bool pinned) =>
    api.put('${_path(id)}/pin', {'pinned': pinned});

Future<void> deletePage(String id) => api.delete(_path(id));
