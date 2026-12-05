import '../json.dart';

/// One envelope of the owner's durable event feed (`/api/ws/events`).
///
/// Protocol 1 sends the envelope itself as a frame; protocol 2 sends
/// `{type: event, event: <envelope>}` and adds `seq` and `space_id`.
class LonoraEvent {
  const LonoraEvent({
    required this.cursor,
    required this.kind,
    this.protocol = 1,
    this.seq,
    this.spaceId,
    this.threadId,
    this.agentId,
    this.runId,
    this.payload = const {},
    this.createdAt,
  });

  final int cursor;
  final String kind;

  /// The feed protocol that delivered it; protocol 2 kinds are the v2 engine's.
  final int protocol;
  final int? seq;
  final String? spaceId;
  final String? threadId;
  final String? agentId;
  final String? runId;
  final Json payload;
  final DateTime? createdAt;

  static LonoraEvent? fromJson(Json json, {int protocol = 1}) {
    final cursor = asInt(json['cursor']);
    final kind = asString(json['kind']);
    if (cursor == null || kind == null) return null;
    return LonoraEvent(
      cursor: cursor,
      kind: kind,
      protocol: protocol,
      seq: asInt(json['seq']),
      spaceId: asString(json['space_id']),
      threadId: asString(json['thread_id']),
      agentId: asString(json['agent_id']),
      runId: asString(json['run_id']),
      payload: asJson(json['payload']),
      createdAt: asDate(json['created_at']),
    );
  }

  /// High-frequency kinds that never need a snapshot refetch (apps/mobile/app/thread.tsx:575-660).
  bool get isStreamChunk =>
      kind == 'run.delta' ||
      kind == 'run.rich_partial' ||
      kind == 'run.reply_started' ||
      kind == 'run.progress' ||
      kind.startsWith('tool.');

  @override
  String toString() =>
      'LonoraEvent($cursor, $kind, thread=$threadId, run=$runId)';
}

enum StreamStatus { idle, connecting, connected, reconnecting, offline }
