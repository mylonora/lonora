// Voice, built from forui tile groups: Expo's note on where calls start (its last sentence told
// as Android runs calls: on in the background) and the microphone permission calls need.
import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:permission_handler/permission_handler.dart';

import '../../app/routes.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import 'settings_common.dart';

class VoiceSettingsScreen extends StatefulWidget {
  const VoiceSettingsScreen({super.key});

  @override
  State<VoiceSettingsScreen> createState() => _VoiceSettingsScreenState();
}

class _VoiceSettingsScreenState extends State<VoiceSettingsScreen>
    with WidgetsBindingObserver {
  PermissionStatus? _mic;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    unawaited(_readMic());
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) unawaited(_readMic());
  }

  Future<void> _readMic() async {
    try {
      final status = await Permission.microphone.status;
      if (mounted) setState(() => _mic = status);
    } catch (_) {
      // No permission plugin on this host.
    }
  }

  Future<void> _microphone() async {
    final status = _mic;
    if (status != null && status.isDenied) {
      final next = await Permission.microphone.request();
      if (mounted) setState(() => _mic = next);
      return;
    }
    await openAppSettings();
  }

  @override
  Widget build(BuildContext context) {
    ensureCoreSettingsStrings(context);
    final mic = _mic;
    final micAllowed = mic != null && mic.isGranted;
    return SettingsPageScaffold(
      title: context.t('voice'),
      fallback: Routes.settings,
      onRefresh: _readMic,
      children: [
        SettingsNote(context.t('set_callHint')),
        LnSection(
          title: context.t('set_thisPhone'),
          footer: context.t('set_micNote'),
          children: [
            LnListTile(
              icon: FIcons.mic,
              title: context.t('set_microphone'),
              subtitle: mic == null
                  ? null
                  : context.t(micAllowed ? 'set_micAllowed' : 'set_micBlocked'),
              value: mic == null || micAllowed
                  ? null
                  : context.t(
                      mic.isDenied ? 'set_allow' : 'set_openPhoneSettings',
                    ),
              onTap: micAllowed ? null : _microphone,
            ),
          ],
        ),
      ],
    );
  }
}
