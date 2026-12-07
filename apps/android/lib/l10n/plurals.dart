/// The Expo app's hand-written count phrases, with its Arabic counts (one, two, 3–10, 11 and more),
/// and every added language's own plural forms (CLDR categories, from its file's `plurals`).
/// [locale] is the app's language tag.
library;

import 'package:intl/intl.dart';

import 'languages.dart';

/// The added languages' count phrases: tag → phrase id → plural category → text with `{count}`.
/// [L10n] fills a language's entry when it loads that language's file.
final Map<String, Map<String, Map<String, String>>> pluralTranslations = {};

/// [count]'s plural category in [locale]'s language (CLDR): zero, one, two, few, many or other.
String pluralCategory(String locale, num count) => Intl.pluralLogic(
  count,
  locale: intlLocale(appLanguage(locale)),
  zero: 'zero',
  one: 'one',
  two: 'two',
  few: 'few',
  many: 'many',
  other: 'other',
  useExplicitNumberCases: false,
);

/// The count phrases each added language's file writes in its `plurals` part, by id, with their
/// English forms for the translator. Every form carries `{count}`: in many languages the "one"
/// category also holds 21, 31 and the like.
const Map<String, Map<String, String>> pluralSources = {
  'chats': {'one': '{count} chat', 'other': '{count} chats'},
  'steps': {'one': '{count} step', 'other': '{count} steps'},
  'agents': {'one': '{count} agent', 'other': '{count} agents'},
  'waitingSent': {
    'one': '{count} waiting message was sent',
    'other': '{count} waiting messages were sent',
  },
  'networkWaiting': {
    'one': '{count} message waiting',
    'other': '{count} messages waiting',
  },
  'operationsAwaitingBroker': {
    'one': '{count} operation awaiting broker confirmation',
    'other': '{count} operations awaiting broker confirmation',
  },
  'onItsOwnAccounts': {
    'one': 'Trades on its own on {count} account',
    'other': 'Trades on its own on {count} accounts',
  },
  'uncertainOperations': {
    'one': '{count} unconfirmed operation',
    'other': '{count} unconfirmed operations',
  },
  'unpricedRequests': {
    'one': '{count} request has no list price',
    'other': '{count} requests have no list price',
  },
  'readTools': {'one': '{count} read tool', 'other': '{count} read tools'},
  'writeTools': {
    'one': '{count} non-financial write tool',
    'other': '{count} non-financial write tools',
  },
};

/// Phrase [id] for [count] in an added language, from its file; null in Arabic and English
/// (their phrases are written here) and when the file lacks it.
String? pluralIn(String locale, String id, num count) {
  final forms = pluralTranslations[appLanguage(locale)]?[id];
  if (forms == null) return null;
  final text = forms[pluralCategory(locale, count)] ?? forms['other'];
  return text?.replaceAll('{count}', '$count');
}

/// «محادثة واحدة» / "one chat" (apps/mobile/lib/i18n.ts:997-1004 `chatsWord`). English
/// writes 2 in digits like every other count (Arabic keeps its dual).
String chatsWord(String locale, int count) {
  final added = pluralIn(locale, 'chats', count);
  if (added != null) return added;
  if (locale != 'ar') return count == 1 ? 'one chat' : '$count chats';
  if (count == 1) return 'محادثة واحدة';
  if (count == 2) return 'محادثتان';
  return count <= 10 ? '$count محادثات' : '$count محادثة';
}

/// A finished reply's steps (the chat design's `stepWord`).
String stepsWord(String locale, int count) {
  final added = pluralIn(locale, 'steps', count);
  if (added != null) return added;
  if (locale != 'ar') return count == 1 ? 'one step' : '$count steps';
  if (count == 1) return 'خطوة واحدة';
  if (count == 2) return 'خطوتان';
  return count <= 10 ? '$count خطوات' : '$count خطوة';
}

/// The toast after the offline queue went out by itself (Q6), with Web's Arabic plural forms
/// (apps/mobile/lib/i18n.ts:1005-1016 `waitingSentText`).
String waitingSentText(String locale, int count) {
  final added = pluralIn(locale, 'waitingSent', count);
  if (added != null) return added;
  if (locale != 'ar') {
    return count == 1
        ? 'One waiting message was sent'
        : count == 2
        ? 'Two waiting messages were sent'
        : '$count waiting messages were sent';
  }
  if (count == 1) return 'أُرسلت رسالة واحدة كانت تنتظر';
  if (count == 2) return 'أُرسلت رسالتان كانت تنتظر';
  return count <= 10
      ? 'أُرسلت $count رسائل كانت تنتظر'
      : 'أُرسلت $count رسالة كانت تنتظر';
}

/// «وكيل واحد» / "one agent"; Arabic also has 11–99 «وكيلًا» and 100+ «وكيل»
/// (apps/mobile/lib/i18n.ts:1017-1023 `agentsWord`). English writes 2 in digits like every
/// other count (Arabic keeps its dual).
String agentsWord(String locale, int count) {
  final added = pluralIn(locale, 'agents', count);
  if (added != null) return added;
  if (locale != 'ar') return count == 1 ? 'one agent' : '$count agents';
  if (count == 1) return 'وكيل واحد';
  if (count == 2) return 'وكيلان';
  return count <= 10
      ? '$count وكلاء'
      : count <= 99
      ? '$count وكيلًا'
      : '$count وكيل';
}

/// The offline strip's queued count, '' when nothing waits
/// (apps/mobile/components/shell/network-strip.tsx:33-46).
String networkWaitingText(String locale, int queued) {
  if (queued <= 0) return '';
  final added = pluralIn(locale, 'networkWaiting', queued);
  if (added != null) return added;
  if (locale == 'ar') {
    return queued == 1
        ? 'رسالة واحدة تنتظر'
        : queued == 2
        ? 'رسالتان تنتظران'
        : queued <= 10
        ? '$queued رسائل تنتظر'
        : '$queued رسالة تنتظر';
  }
  return queued == 1 ? 'one message waiting' : '$queued messages waiting';
}

/// The Arabic plural category of a count: zero, one, two, few (3–10 of each hundred), many
/// (packages/core/src/genui/functions.ts:58-66 `arCount`).
String arCount(num count) {
  final n = count.truncate().abs();
  if (n == 0) return 'zero';
  if (n == 1) return 'one';
  if (n == 2) return 'two';
  final rest = n % 100;
  return rest >= 3 && rest <= 10 ? 'few' : 'many';
}

/// The form of [count] by [arCount]; zero falls back to [many] when it is empty
/// (packages/core/src/genui/functions.ts:283-290 `Plural`).
String plural(
  num count, {
  String one = '',
  String two = '',
  String few = '',
  String many = '',
  String zero = '',
}) => switch (arCount(count)) {
  'zero' => zero.isNotEmpty ? zero : many,
  'one' => one,
  'two' => two,
  'few' => few,
  _ => many,
};
