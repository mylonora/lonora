// The Settings page's «قفل التطبيق» rows (apps/web/src/shell/settings/DevicePages.tsx
// `PrivacyPage`): lock the app with a code; while it is on, unlock with fingerprint or face (where
// the phone has one), the auto-lock delay, change the code, and what to do if the code is
// forgotten.
import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../lock/app_lock.dart';
import '../lock/lock_strings.dart';
import 'settings_common.dart';

/// «فورًا» · «بعد دقيقة» · «بعد 15 دقيقة».
String lockAfterLabel(BuildContext context, int seconds) => switch (seconds) {
  0 => context.t('lk_immediately'),
  900 => context.t('lk_after15m'),
  _ => context.t('lk_after1m'),
};

class LockSettingsSection extends StatefulWidget {
  const LockSettingsSection({super.key});

  @override
  State<LockSettingsSection> createState() => _LockSettingsSectionState();
}

class _LockSettingsSectionState extends State<LockSettingsSection> {
  final _afterRow = GlobalKey();
  bool _biometricAvailable = false;
  bool _saving = false;

  AppLockController get _lock => AppLock.controller;

  // The lock is read by the gate over the whole app (AppLockGate), and the rows follow it.
  @override
  void initState() {
    super.initState();
    unawaited(_checkBiometrics());
  }

  Future<void> _checkBiometrics() async {
    final available = await _lock.biometrics.available();
    if (mounted) setState(() => _biometricAvailable = available);
  }

  Future<void> _chooseCode({required bool change}) async {
    bool saved;
    try {
      saved = await _lock.chooseCode();
    } catch (_) {
      if (mounted) {
        LnToast.show(
          context,
          context.l10n.errorText('request_failed'),
          kind: LnToastKind.error,
        );
      }
      return;
    }
    if (saved && mounted) {
      LnToast.show(
        context,
        context.t(change ? 'lk_changed' : 'lk_turnedOn'),
        kind: LnToastKind.positive,
      );
    }
  }

  Future<void> _turnOff() async {
    await _lock.turnOff();
    if (mounted) {
      LnToast.show(
        context,
        context.t('lk_turnedOff'),
        kind: LnToastKind.positive,
      );
    }
  }

  Future<void> _setBiometric(bool on) async {
    if (_saving) return;
    setState(() => _saving = true);
    final done = await _lock.setBiometric(on, context.l10n);
    if (!mounted) return;
    setState(() => _saving = false);
    if (!on) return;
    LnToast.show(
      context,
      context.t(done ? 'lk_bioOn' : 'lk_bioFailed'),
      kind: done ? LnToastKind.positive : LnToastKind.notice,
    );
  }

  Future<void> _pickAfter() async {
    final current = _lock.after;
    final chosen = await showRowPicker<int>(
      context,
      row: _afterRow,
      label: context.t('lk_autoLock'),
      selected: current,
      actions: [
        for (final seconds in lockAfterChoices)
          LnMenuAction(
            label: lockAfterLabel(context, seconds),
            icon: FIcons.timer,
            value: seconds,
          ),
      ],
    );
    if (chosen != null && chosen != current) await _lock.setAfter(chosen);
  }

  @override
  Widget build(BuildContext context) {
    registerLockStrings(context.l10n);
    return ListenableBuilder(
      listenable: _lock,
      builder: (context, _) {
        final on = _lock.enabled;
        return LnSection(
          footer: on ? context.t('lk_forgotNote') : null,
          children: [
            SwitchTile(
              icon: FIcons.lock,
              title: context.t('lk_lockWithCode'),
              subtitle: context.t(on ? 'lk_onSub' : 'lk_offSub'),
              value: on,
              onChanged: (value) =>
                  unawaited(value ? _chooseCode(change: false) : _turnOff()),
            ),
            if (on && _biometricAvailable)
              SwitchTile(
                icon: FIcons.fingerprint,
                title: context.t('lk_bio'),
                subtitle: context.t('lk_bioSub'),
                value: _lock.biometric,
                onChanged: _saving
                    ? null
                    : (value) => unawaited(_setBiometric(value)),
              ),
            if (on)
              LnListTile(
                key: _afterRow,
                icon: FIcons.timer,
                title: context.t('lk_autoLock'),
                value: lockAfterLabel(context, _lock.after),
                picker: true,
                onTap: _pickAfter,
              ),
            if (on)
              LnListTile(
                icon: FIcons.keyRound,
                title: context.t('lk_changeCode'),
                onTap: () => unawaited(_chooseCode(change: true)),
              ),
          ],
        );
      },
    );
  }
}
