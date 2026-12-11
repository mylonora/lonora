// Android's own words for server codes that read «The request failed. Try again.» before: each
// in both languages through errorText, after Lonora's tables and labels, before a caller's
// fallback; and the server's update page (Caddy's 503 {"error":"maintenance"}) read as such,
// also on an order send.
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/api/api_error.dart';
import 'package:lonora/features/trading/trade_text.dart';
import 'package:lonora/l10n/l10n.dart';

const _codes = [
  'billing_hold',
  'card_already_answered',
  'maintenance',
  'secret_entry_unavailable',
  'watch_already_scheduled',
  'watch_expired',
  'workspace_unavailable',
  'artifact_not_text',
  'agent_name_unavailable',
  'task_cannot_pause',
  'task_terminal',
  'run_not_retryable',
  'run_cannot_resume',
  'voice_call_already_active',
  'voice_not_configured',
  'voice_transcription_failed',
  'voice_note_empty',
  'call_answered_elsewhere',
  'call_not_ringing',
  'trusted_source_write_blocked',
  'secret_value_too_short',
  'mcp_url_invalid',
  'integration_source_invalid',
  'mcp_owner_trust_disabled',
  'mcp_tools_changed',
  'mcp_nothing_to_trust',
  'news_feed_url_invalid',
];

final _arabic = RegExp('[؀-ۿ]');

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late L10n l10n;

  setUp(() async {
    l10n = await L10n.load();
  });

  test('each code has its own words in Arabic and in English', () {
    expect(serverErrorTexts.keys, unorderedEquals(_codes));
    for (final code in _codes) {
      l10n.setLocale(const Locale('ar'));
      final ar = l10n.errorText(code);
      l10n.setLocale(const Locale('en'));
      final en = l10n.errorText(code);
      expect(ar, serverErrorTexts[code]![0], reason: code);
      expect(en, serverErrorTexts[code]![1], reason: code);
      expect(ar, isNot(l10n.translate('request_failed', 'ar')), reason: code);
      expect(en, isNot('The request failed. Try again.'), reason: code);
      expect(ar, contains(_arabic), reason: code);
      expect(en, isNot(contains(_arabic)), reason: code);
    }
  });

  test('a call already running is not «try the call again» blindly', () {
    l10n.setLocale(const Locale('en'));
    expect(
      l10n.errorText('voice_call_already_active'),
      'Another call is still active on your account. End it or wait a '
      'little, then try again.',
    );
    expect(
      l10n.errorText('agent_name_unavailable'),
      'This name is already taken. Choose another name.',
    );
  });

  test('a reply the server will not retry sends him to check first, not to '
      'ask again', () {
    l10n.setLocale(const Locale('ar'));
    expect(
      l10n.errorText('run_not_retryable'),
      'لا يمكن إعادة محاولة هذا الرد: ربما بدأ عملًا آخر، مثل صفقة. راجع '
      'المحادثة وصفقاتك قبل أن تطلبه مجددًا.',
    );
    l10n.setLocale(const Locale('en'));
    expect(
      l10n.errorText('run_not_retryable'),
      'This reply cannot be retried: it may already have started other work, '
      'such as a trade. Check the conversation and your trades before asking '
      'again.',
    );
  });

  test('Lonora\'s label with the same key comes first; then these words; '
      'then the caller\'s fallback', () {
    String text(String code, {bool labelled = false}) => errorTextFor(
      code,
      'en',
      label: (key) => 'LABEL:$key',
      hasLabel: (_) => labelled,
      fallback: 'FALLBACK',
    );
    expect(text('task_terminal', labelled: true), 'LABEL:task_terminal');
    expect(
      text('task_terminal'),
      'This task has already ended, so it cannot be changed.',
    );
    expect(text('nope'), 'FALLBACK');
  });

  group('the update page', () {
    final refused = ApiError.fromResponse(503, {
      'error': 'maintenance',
      'message':
          'يجري التحديث، حاول بعد دقائق. An update is in progress; try '
          'again in a few minutes.',
    }, retryAfterHeader: '120');

    test('reads as an update in progress, in both languages', () {
      expect(refused.code, 'maintenance');
      l10n.setLocale(const Locale('ar'));
      expect(
        l10n.errorText(refused.code),
        'يجري تحديث Lonora. حاول مجددًا بعد دقائق.',
      );
      l10n.setLocale(const Locale('en'));
      expect(
        l10n.errorText(refused.code),
        'Lonora is being updated. Try again in a few minutes.',
      );
    });

    test('an order send refused by it says so; it still counts as an '
        'answer, so the order stays held', () {
      l10n.setLocale(const Locale('en'));
      expect(refused.serverAnswered, isTrue);
      expect(
        tradeErrorText(l10n, refused),
        'Lonora is being updated. Try again in a few minutes.',
      );
    });

    test('a bare 502 while the API is down is not taken for it', () {
      final down = ApiError.fromResponse(502, '<html>Bad Gateway</html>');
      expect(down.code, 'request_failed');
      expect(down.serverAnswered, isFalse);
    });
  });
}
