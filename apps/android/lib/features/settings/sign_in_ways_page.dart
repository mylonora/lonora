// «طرق تسجيل الدخول» (VISION Amendment 8): the owner's password, Google and Telegram, from the
// installation's `GET /auth/ways`. Adding one checks its proof on the installation
// (`POST /auth/ways/{google|telegram}`), removing one never removes the last way
// (`DELETE /auth/ways/…`), and a new password is `POST /auth/password`; on Lonora Cloud the
// installation makes each change on the website account in the same action. Kit tiles only.
import 'dart:async';

import 'package:flutter/widgets.dart';

import '../../app/services.dart';
import '../../core/api/api_error.dart';
import '../../core/json.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../../platform/google_identity.dart';
import '../auth/auth_widgets.dart' show AuthNotice, SecretField;
import '../auth/cloud.dart';
import 'integrations/ext_common.dart'
    show Gutter, PageLoading, pushSettingsPage;
import 'settings_common.dart';

class SignInWaysPage extends StatefulWidget {
  const SignInWaysPage({super.key});

  @override
  State<SignInWaysPage> createState() => _SignInWaysPageState();
}

class _SignInWaysPageState extends State<SignInWaysPage> {
  Json? _ways;
  Object? _error;
  CloudConfig? _config;
  bool _google = false;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    try {
      final ways = asJson(await api.get('/auth/ways'));
      if (mounted) setState(() => _ways = ways);
    } on SessionRequestCancelled {
      return;
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
    if (!Cloud.bound || _config != null) return;
    try {
      final config = await Cloud.api.config();
      final google =
          config.googleClientId != null && await GoogleIdentity.available();
      if (mounted) {
        setState(() {
          _config = config;
          _google = google;
        });
      }
    } catch (_) {
      // Without the public settings only removing a way is offered.
    }
  }

  Future<void> _run(Future<Object?> Function() change, String done) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      final ways = await change();
      if (!mounted || ways == null) return;
      setState(() => _ways = asJson(ways));
      LnToast.show(context, context.t(done), kind: LnToastKind.positive);
    } catch (e) {
      if (mounted) showErrorToast(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _addGoogle() {
    final clientId = _config?.googleClientId;
    if (clientId == null) return;
    final s = signInSecret();
    _run(() async {
      final token = await GoogleIdentity.idToken(
        clientId: clientId,
        nonce: s.commitment,
      );
      if (token == null) return null;
      return api.post('/auth/ways/google', {
        'id_token': token,
        'secret': s.secret,
      });
    }, 'auth_wayAdded');
  }

  void _addTelegram() {
    final bot = _config?.telegramBot;
    if (bot == null) return;
    final s = signInSecret();
    _run(() async {
      final answer = nextTelegramProof();
      await openExternalUrl(
        context,
        Uri.https('t.me', '/$bot', {'startapp': s.commitment}),
      );
      final data = await answer;
      if (data == null) {
        throw ApiError(status: 408, code: 'auth_telegramTimeout');
      }
      return api.post('/auth/ways/telegram', {
        'init_data': data,
        'secret': s.secret,
      });
    }, 'auth_wayAdded');
  }

  Future<void> _remove(String provider) async {
    final ok = await showLnConfirm(
      context,
      title: context.t('auth_wayRemoveTitle'),
      message: context.t('auth_wayRemoveBody'),
      confirmLabel: context.t('auth_wayRemove'),
      cancelLabel: context.t('sh_cancel'),
      destructive: true,
    );
    if (!ok || !mounted) return;
    await _run(() => api.delete('/auth/ways/$provider'), 'auth_wayRemoved');
  }

  LnListTile _way(
    String provider,
    String title,
    bool canAdd,
    VoidCallback add,
  ) {
    final on = asBool(_ways?[provider]);
    return LnListTile(
      title: context.t(title),
      value: context.t(on ? 'auth_wayOn' : 'auth_wayOff'),
      enabled: !_busy && (on || canAdd),
      onTap: on ? () => _remove(provider) : (canAdd ? add : null),
    );
  }

  @override
  Widget build(BuildContext context) {
    final ways = _ways;
    final title = context.t('auth_ways');
    if (ways == null) {
      return SettingsPageScaffold(
        title: title,
        body: _error != null
            ? LoadFailure(error: _error!, onRetry: _load)
            : const PageLoading(groups: [3]),
      );
    }
    final hasPassword = asBool(ways['password']);
    return SettingsPageScaffold(
      title: title,
      onRefresh: _load,
      children: [
        LnSection(
          children: [
            LnListTile(
              title: context.t('auth_wayPassword'),
              value: context.t(hasPassword ? 'auth_wayOn' : 'auth_wayOff'),
              onTap: _busy
                  ? null
                  : () async {
                      final changed = await pushSettingsPage<bool>(
                        context,
                        PasswordPage(hasPassword: hasPassword),
                      );
                      if (changed == true) unawaited(_load());
                    },
            ),
            _way(
              'google',
              'auth_wayGoogle',
              _google && asBool(ways['google_available']),
              _addGoogle,
            ),
            _way(
              'telegram',
              'auth_wayTelegram',
              _config?.telegramBot != null &&
                  asBool(ways['telegram_available']),
              _addTelegram,
            ),
          ],
        ),
      ],
    );
  }
}

/// A new password: the current one first when the owner has one.
class PasswordPage extends StatefulWidget {
  const PasswordPage({super.key, required this.hasPassword});

  final bool hasPassword;

  @override
  State<PasswordPage> createState() => _PasswordPageState();
}

class _PasswordPageState extends State<PasswordPage> {
  final _current = TextEditingController();
  final _new = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _current.dispose();
    _new.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await api.post('/auth/password', {
        if (widget.hasPassword) 'current': _current.text,
        'new': _new.text,
      });
      if (!mounted) return;
      LnToast.show(
        context,
        context.t('auth_passwordChanged'),
        kind: LnToastKind.positive,
      );
      Navigator.of(context).pop(true);
    } catch (e) {
      if (mounted) setState(() => _error = errorMessage(context, e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final ready =
        !_busy &&
        _new.text.length >= 12 &&
        (!widget.hasPassword || _current.text.isNotEmpty);
    return SettingsPageScaffold(
      title: context.t(
        widget.hasPassword ? 'auth_changePassword' : 'auth_setPassword',
      ),
      children: [
        Gutter(
          bottom: LnSpace.lg,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (widget.hasPassword) ...[
                SecretField(
                  controller: _current,
                  label: context.t('auth_currentPassword'),
                  enabled: !_busy,
                  ltr: true,
                  autofillHints: const [AutofillHints.password],
                  onChanged: (_) => setState(() {}),
                ),
                const SizedBox(height: LnSpace.md),
              ],
              SecretField(
                controller: _new,
                label: context.t('auth_newPassword'),
                enabled: !_busy,
                ltr: true,
                autofillHints: const [AutofillHints.newPassword],
                onChanged: (_) => setState(() {}),
              ),
              if (_error != null) ...[
                const SizedBox(height: LnSpace.md),
                AuthNotice(text: _error!),
              ],
              const SizedBox(height: LnSpace.xl),
              BlockButton(
                label: context.t('auth_save'),
                loading: _busy,
                onPressed: ready ? _save : null,
              ),
            ],
          ),
        ),
      ],
    );
  }
}
