// One FCM data message as this phone shows it (11 §8.4 `fcm_message`, §11.7). Pure: the data
// carries only strings, the title and body come already worded from the server, and a tap opens
// the conversation (or the Billing screen for `billing`), never an action.
import '../background/poll_logic.dart'
    show NoteLine, PlannedKind, PlannedNotification;
import '../notifications/notification_payload.dart';

class PushNotice {
  const PushNotice({
    required this.kind,
    required this.title,
    required this.body,
    this.threadId,
    this.deliveryId,
  });

  final String kind;
  final String title;
  final String body;
  final String? threadId;
  final String? deliveryId;

  static const kinds = {
    'completion',
    'failure',
    'help',
    'takeover',
    'incoming_call',
    'billing',
  };

  /// Null for anything that is not a Lonora notice: an unknown kind, no title, or a conversation
  /// kind without a usable thread id.
  static PushNotice? fromData(Map<String, Object?> data) {
    final kind = data['kind'];
    final title = data['title'];
    if (kind is! String || !kinds.contains(kind)) return null;
    if (title is! String || title.isEmpty) return null;
    final thread = data['thread_id'];
    final threadId = thread is String && safeNotificationId(thread)
        ? thread
        : null;
    if (kind != 'billing' && threadId == null) return null;
    final body = data['body'];
    final delivery = data['delivery_id'];
    return PushNotice(
      kind: kind,
      title: title,
      body: body is String ? body : '',
      threadId: threadId,
      deliveryId: delivery is String ? delivery : null,
    );
  }

  /// One notification per conversation (a newer one replaces it) and one for billing; answers
  /// in «الرسائل», billing in its own channel, whatever else waits on the owner in the high-importance channel. With
  /// «معاينة النص» off ([preview] false) an answer shows [hiddenBody] instead of its words.
  PlannedNotification planned({
    required String hiddenBody,
    bool preview = true,
  }) {
    final message = kind == 'completion';
    final text = body.isEmpty || (message && !preview) ? hiddenBody : body;
    return PlannedNotification(
      kind: message ? PlannedKind.message : PlannedKind.attention,
      id: threadId == null
          ? notificationIdFor('billing')
          : threadNotificationId(threadId!),
      channel: kind == 'billing'
          ? LnChannels.billing
          : message || kind == 'failure'
          ? LnChannels.messages
          : LnChannels.attention,
      title: title,
      lines: [NoteLine(text)],
      payload: threadId == null
          ? const NotificationPayload.billing()
          : NotificationPayload.thread(threadId!),
      threadId: threadId,
    );
  }
}
