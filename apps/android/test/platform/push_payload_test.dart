// An FCM data message as this phone shows it, and the registration body (11 §8.4–8.5, §11.7).
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/routes.dart';
import 'package:lonora/platform/background/poll_logic.dart';
import 'package:lonora/platform/notifications/notification_payload.dart';
import 'package:lonora/platform/push/push.dart';
import 'package:lonora/platform/push/push_notice.dart';

void main() {
  test('a completion is one notification per chat that opens it', () {
    final notice = PushNotice.fromData({
      'kind': 'completion',
      'title': 'Ana finished',
      'body': 'Gold closed higher.',
      'thread_id': 't-1',
      'delivery_id': 'd-1',
      'badge': '2',
    })!;
    final note = notice.planned(hiddenBody: 'New message');
    expect(note.kind, PlannedKind.message);
    expect(note.channel, LnChannels.messages);
    expect(note.id, threadNotificationId('t-1'));
    expect(note.body, 'Gold closed higher.');
    expect(note.payload.location, Routes.thread('t-1'));
    expect(
      notice.planned(hiddenBody: 'New message', preview: false).body,
      'New message',
    );
  });

  test('help goes to the high-importance channel; billing opens Billing', () {
    final help = PushNotice.fromData({
      'kind': 'help',
      'title': 'Ana needs approval',
      'thread_id': 't-1',
    })!.planned(hiddenBody: 'x', preview: false);
    expect(help.channel, LnChannels.attention);
    expect(help.body, 'x');
    final billing = PushNotice.fromData({
      'kind': 'billing',
      'title': 'Lonora is paused',
      'body': 'Top up to continue.',
    })!.planned(hiddenBody: 'x');
    expect(billing.channel, LnChannels.billing);
    expect(billing.payload, const NotificationPayload.billing());
    expect(
      NotificationPayload.decode(billing.payload.encode()),
      const NotificationPayload.billing(),
    );
    expect(billing.payload.location, Routes.billing);
  });

  test('anything else is not a Lonora notice', () {
    expect(PushNotice.fromData({'kind': 'promo', 'title': 'x'}), isNull);
    expect(PushNotice.fromData({'kind': 'completion', 'title': 'x'}), isNull);
    expect(
      PushNotice.fromData({
        'kind': 'completion',
        'title': 'x',
        'thread_id': '../evil',
      }),
      isNull,
    );
  });

  test('the registration names FCM and this app', () {
    expect(pushRegistrationBody('tok', '1.2.3'), {
      'provider': 'fcm',
      'token': 'tok',
      'platform': 'android',
      'presentation': 'android_sender',
      'app_version': '1.2.3',
    });
    expect(fcmOptions, isNull);
  });

  test('a page notification reopens the page from its home-screen app', () {
    const page = NotificationPayload.page('p1', app: 'a1');
    expect(NotificationPayload.decode(page.encode()), page);
    expect(page.location, '/pages/p1?app=a1');
    expect(
      NotificationPayload.decode('{"t":"page","id":"p1","app":"a/1"}'),
      isNull,
    );
  });
}
