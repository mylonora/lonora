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

/// The page's share link: the server's path joined with its address.
String? pageShareUrl(String? path) {
  final server = api.server;
  return path == null || server == null ? null : '$server$path';
}

/// A page someone else shared with the person (`GET /pages/shared`).
@immutable
class SharedPage extends PageSummary {
  const SharedPage(super.raw);
  String get ownerName => asStr(raw['owner_name']);
}

Future<List<SharedPage>> fetchSharedPages() async => [
  for (final p in asJsonList(asJson(await api.get('/pages/shared'))['pages']))
    SharedPage(p),
];

typedef PageGrant = ({String id, String email});

Future<List<PageGrant>> fetchPageGrants(String id) async => [
  for (final g in asJsonList(
    asJson(await api.get('${_path(id)}/grants'))['grants'],
  ))
    (id: asStr(g['id']), email: asStr(g['email'])),
];

Future<void> grantPage(String id, String email) =>
    api.post('${_path(id)}/grants', {'email': email});

Future<void> revokePageGrant(String id, String grantId) =>
    api.delete('${_path(id)}/grants/${Uri.encodeComponent(grantId)}');

@immutable
class PageComment {
  const PageComment(this.raw);
  final Json raw;

  String get id => asStr(raw['id']);
  String get authorId => asStr(raw['author_id']);
  int get version => asInt(raw['version']) ?? 1;
  String get section => asStr(raw['section']);
  int? get occurrence => asInt(raw['section_occurrence']);
  String get body => asStr(raw['body']);
  DateTime? get createdAt => asDate(raw['created_at']);
  bool get resolved => raw['resolved_at'] != null;

  /// The newest revision asked from it that this reader may follow.
  ({String id, String status})? get revision {
    final r = asJson(raw['revision']);
    final id = asString(r['id']);
    return id == null ? null : (id: id, status: asStr(r['status']));
  }
}

Future<List<PageComment>> fetchPageComments(String id) async => [
  for (final c in asJsonList(
    asJson(await api.get('${_path(id)}/comments'))['comments'],
  ))
    PageComment(c),
];

Future<PageComment> addPageComment(
  String id, {
  required int version,
  required String section,
  required int? occurrence,
  required String body,
  required String submissionId,
}) async => PageComment(
  asJson(
    await api.post('${_path(id)}/comments', {
      'version': version,
      'section': section,
      'section_occurrence': ?occurrence,
      'body': body,
      'submission_id': submissionId,
    }),
  ),
);

Future<void> resolvePageComment(String commentId) =>
    api.post('/pages/comments/${Uri.encodeComponent(commentId)}/resolve');

/// Asks the page's agent for a draft; a billing hold refuses it.
Future<String> askPageRevision(String commentId) async => asStr(
  asJson(
    await api.post(
      '/pages/comments/${Uri.encodeComponent(commentId)}/revision',
    ),
  )['id'],
);

/// `pending`, `ready`, `failed` or `published`; the draft only for the owner.
typedef PageRevision = ({
  String id,
  String status,
  String? draft,
  int? version,
});

Future<PageRevision> fetchPageRevision(String revisionId) async {
  final r = asJson(
    await api.get('/pages/revisions/${Uri.encodeComponent(revisionId)}'),
  );
  return (
    id: asStr(r['id']),
    status: asStr(r['status']),
    draft: asString(r['draft_source']),
    version: asInt(r['result_version']),
  );
}

Future<int?> publishPageRevision(String revisionId) async => asInt(
  asJson(
    await api.post(
      '/pages/revisions/${Uri.encodeComponent(revisionId)}/publish',
    ),
  )['version'],
);
