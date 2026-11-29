/// Port of packages/core/src/trading-readiness.ts: the agent's trading status line, its
/// sheet's labels and the short local time they show. [isolate] and [listSeparator] live in
/// ../bidi.dart.
library;

import '../bidi.dart';
import '../format.dart';
import '../languages.dart';
import '../plurals.dart' show pluralIn;
import 'core_tables.g.dart';
import 'text.dart';
import 'values.dart';

export '../bidi.dart' show isolate, listSeparator;

/// The trading-safety sheet's labels in [locale]'s language (trading-readiness.ts:73-75).
TradingSafetyText tradingSafetyText(String locale) =>
    tradingSafetyTextOf(locale);

/// A short local time today, otherwise day and time; isolated for Arabic text
/// (trading-readiness.ts:77-88: `toLocaleString(language, {hour, minute: "2-digit"})`, with
/// `day: "numeric", month: "short"` on another day).
String readinessTime(Object iso, String locale, DateTime now) {
  final when = parseDate(iso);
  if (when == null) return isolate('Invalid Date');
  final local = now.toLocal();
  final sameDay =
      when.year == local.year &&
      when.month == local.month &&
      when.day == local.day;
  final lang = appLanguage(locale);
  if (lang != 'ar' && lang != 'en') {
    // An added language: its own day and time forms.
    final time = formatDate('jm', lang, when);
    return isolate(sameDay ? time : '${formatDate('MMMd', lang, when)} $time');
  }
  final pattern = sameDay
      ? 'hh:mm a'
      : lang == 'ar'
      ? 'd MMM، hh:mm a'
      : 'MMM d, hh:mm a';
  return isolate(formatDate(pattern, lang, when));
}

/// The one line: whether the agent trades on its own or asks first, or the strongest thing
/// stopping it. [readiness] is the server's TradingReadiness JSON; [accountName] names the
/// grant's account when the owner has several (trading-readiness.ts:90-150).
String tradingReadinessLine(
  Map<String, Object?> readiness,
  String locale,
  DateTime now, [
  String? Function(String id)? accountName,
]) {
  final lang = language(locale);
  final ar = lang == 'ar';
  final params = obj(readiness['params']);
  String word(String key) => androidCoreTexts[key]!.pick(locale);
  String until(Object? iso) => truthy(iso)
      ? '${word('readiness.until')} ${readinessTime(iso!, locale, now)}'
      : word('readiness.untilStopped');
  switch (readiness['state']) {
    case 'no_trading':
      return '${word('readiness.noTrading')}$dotSeparator${word('readiness.analysisOnly')}';
    case 'agent_paused':
      return '${word('readiness.agentPaused')}$dotSeparator${word('readiness.noNewTrades')}';
    case 'uncertain':
      final count = number(params['count']) ?? 1;
      final head =
          pluralIn(locale, 'operationsAwaitingBroker', count) ??
          (ar
              ? count == 1
                    ? 'عملية بانتظار تأكيد الوسيط'
                    : 'عمليات بانتظار تأكيد الوسيط: ${isolate(jsString(count))}'
              : count == 1
              ? '1 operation awaiting broker confirmation'
              : '${jsString(count)} operations awaiting broker confirmation');
      final symbol = str(params['symbol']);
      final held = symbol != null && symbol.isNotEmpty
          ? dotSeparator +
                word('readiness.riskHeld')
                    .replaceAll('{symbol}', ar ? isolate(symbol) : symbol)
          : '';
      return head + held;
    case 'ask_me':
      return word('readiness.asksFirst');
    case 'on_its_own':
      // Full: every account and market, until the mode changes; no grant terms apply.
      if (readiness['trading_mode'] == 'full') {
        return word('readiness.onItsOwn');
      }
      final accounts = number(params['account_count']) ?? 1;
      if (accounts > 1) {
        return pluralIn(locale, 'onItsOwnAccounts', accounts) ??
            (ar
                ? 'يتداول باستقلال على ${isolate(jsString(accounts))} حسابات'
                : 'Trades on its own on ${jsString(accounts)} accounts');
      }
      final accountId = str(params['account_id']);
      final account = truthy(accountId) ? accountName?.call(accountId!) : null;
      final text = tradingSafetyTextOf(locale);
      final markets = truthy(params['full_delegation'])
          ? text.fullDelegation
          : params['symbol_scope'] == 'account'
          ? text.allPairs
          : strings(params['symbols']).map(isolate).join(listSeparator(locale));
      final end = until(params['valid_until']);
      final named = account != null && account.isNotEmpty
          ? '$dotSeparator${isolate(account)}'
          : '';
      final scope = markets.isNotEmpty ? '$dotSeparator$markets' : '';
      return '${word('readiness.onItsOwn')}$named$scope$dotSeparator$end';
  }
  return '';
}

/// One signed grant on the sheet's row of its account: which markets (full delegation, every
/// pair, or the pairs), until when, and whether the owner's own positions are included, from
/// the sheet's labels (trading-readiness.ts:29-69). [grant] is one `TradingReadiness.grants`
/// item. Android's own composition: the line counts several accounts' grants and the sheet
/// names each (lonora_db.trading_readiness `account_count`).
String readinessGrantLine(
  Map<String, Object?> grant,
  String locale,
  DateTime now,
) {
  final text = tradingSafetyText(locale);
  // Full delegation already says every pair, every action and the owner's positions.
  final full = truthy(grant['full_delegation']);
  final markets = full
      ? text.fullDelegation
      : grant['symbol_scope'] == 'account'
      ? text.allPairs
      : strings(grant['symbols']).map(isolate).join(listSeparator(locale));
  final validUntil = grant['valid_until'];
  final until = truthy(validUntil)
      ? '${text.until} ${readinessTime(validUntil!, locale, now)}'
      : text.untilStopped;
  final manual = full
      ? ''
      : truthy(grant['allow_manual_positions'])
      ? text.manualIncluded
      : text.manualExcluded;
  return [
    markets,
    until,
    manual,
  ].where((part) => part.isNotEmpty).join(dotSeparator);
}

/// The pill's tone: ready, asks, held or idle (trading-readiness.ts:152-166).
String tradingReadinessTone(Map<String, Object?> readiness) =>
    switch (readiness['state']) {
      'on_its_own' => 'ready',
      'ask_me' => 'asks',
      'no_trading' => 'idle',
      _ => 'held',
    };
