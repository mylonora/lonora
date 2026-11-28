// Labels of the automatic update of the lonora.io build (self_update.dart): the update sheet's
// line while Lonora installs it by itself, and the explanation shown once before Android's
// «install unknown apps» page («ليس الآن» is Lonora's own `connectCancel`).
import '../../l10n/l10n.dart';

L10n? _registeredFor;

/// Registers the labels once per catalog (idempotent).
void registerUpdateStrings([L10n? l10n]) {
  final target = l10n ?? L10n.instance;
  if (identical(_registeredFor, target)) return;
  _registeredFor = target;
  target.register(_strings);
}

const _strings = <String, List<String>>{
  'pf_updateAutoHint': [
    'يُنزِّل لونورا التحديث في الخلفية ويثبّته بنفسه عندما تغادر التطبيق.',
    'Lonora downloads the update in the background and installs it by itself when you leave the app.',
  ],
  'pf_autoUpdateTitle': ['التحديث التلقائي', 'Automatic updates'],
  'pf_autoUpdateBody': [
    'ليبقى لونورا محدَّثًا دون أن تنزّل شيئًا بنفسك، اسمح له بتثبيت تحديثاته. لا يثبّت لونورا إلا تحديثاته الموقّعة بمفتاحه، وعندما تغادر التطبيق فقط، لا أثناء مكالمة أو أمر تداول.',
    'To keep Lonora up to date without downloading anything yourself, allow it to install its updates. Lonora installs only its own updates, signed with its key, and only when you leave the app, never during a call or a trade order.',
  ],
  'pf_autoUpdateSteps': [
    'في الإعدادات، فعّل «السماح من هذا المصدر» ثم عُد إلى لونورا.',
    'In Settings, turn on «Allow from this source», then come back to Lonora.',
  ],
  'pf_autoUpdateAllow': ['فتح الإعدادات', 'Open settings'],
};
