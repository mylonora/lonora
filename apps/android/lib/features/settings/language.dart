// The interface language choice: one of Lonora's fifteen languages, or following the phone.
// Shared by the Settings page's Language row, the Appearance page and the sign-in screens.
import 'dart:async';

import 'package:async_redux/async_redux.dart';
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FTileGroup;

import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../../state/actions/base.dart';
import '../../state/actions/prefs_actions.dart';
import 'settings_common.dart';
import 'settings_core_data.dart' show syncPushLanguage;

/// The choice that follows the phone (its language when it is one of the fifteen, else English,
/// the rule of `LoadPrefsAction`).
const String followPhone = 'system';

/// [followPhone], then the fifteen languages in the picker's order.
const List<String> languageChoices = [followPhone, ...appLanguages];

/// The owner's choice: [followPhone] when no language is stored, else the language's tag.
String currentLanguageChoice(String locale) {
  try {
    if (localeFollowsSystem) return followPhone;
  } catch (_) {
    // No device prefs registered (previews): show the effective language.
  }
  return appLanguage(locale);
}

/// The language's own name («العربية», "Deutsch"), or «حسب النظام» for [followPhone].
String languageChoiceLabel(BuildContext context, String choice) =>
    choice == followPhone
    ? context.t('set_followSystem')
    : languageNames[choice] ?? choice;

/// Applies [choice]: a fixed language through [SetLocaleAction], or the phone's language; a
/// signed-in owner's pushes follow it.
Future<void> applyLanguageChoice(BuildContext context, String choice) async {
  await (choice == followPhone
      ? context.dispatchAndWait(FollowSystemLocaleAction())
      : context.dispatchAndWait(SetLocaleAction(choice)));
  if (!context.mounted) return;
  final state = context.read();
  if (state.session.signedIn) unawaited(syncPushLanguage(state.prefs.locale));
}

/// The language picker: a sheet with every choice and, under them, what «Follow system» means
/// (the Appearance page's footer); a choice applies at once.
Future<void> pickLanguage(BuildContext context) async {
  final locale = context.read().prefs.locale;
  final current = currentLanguageChoice(locale);
  final chosen = await showLnSheet<String>(
    context,
    title: context.t('language'),
    builder: (sheet) => SingleChildScrollView(
      child: FTileGroup(
        description: Text(sheet.t('set_languageHint')),
        children: [
          for (final choice in languageChoices)
            ChoiceTile(
              title: languageChoiceLabel(sheet, choice),
              selected: choice == current,
              onSelect: () => Navigator.of(sheet).pop(choice),
            ),
        ],
      ),
    ),
  );
  if (chosen == null || chosen == current || !context.mounted) return;
  await applyLanguageChoice(context, chosen);
}
