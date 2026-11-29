// «حساب Telegram» (VISION Amendment 6): the owner links their own Telegram account in fixed
// screens (phone number, login code, two-step password), chooses the channels agents may read and
// watch, and unlinks it (`/api/telegram-account`). The code and the password go to the server once
// and are never kept here; nothing of the account is shown in a conversation. Kit tiles only.
import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../../app/services.dart';
import '../../../core/api/api_error.dart';
import '../../../core/json.dart';
import '../../../design/design.dart';
import '../../../l10n/l10n.dart';
import '../../auth/auth_widgets.dart' show AuthNotice, LtrField, SecretField;
import '../settings_common.dart';
import 'ext_common.dart' show Gutter, PageLoading;

class TelegramAccountPage extends StatefulWidget {
  const TelegramAccountPage({super.key});

  @override
  State<TelegramAccountPage> createState() => _TelegramAccountPageState();
}

class _TelegramAccountPageState extends State<TelegramAccountPage> {
  final _input = TextEditingController();
  Json? _status;
  List<Json>? _channels;
  Object? _error;
  String? _formError;
  bool _busy = false;

  /// The sign-in step on screen: phone, code or password; null once linked.
  String _step = 'phone';

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void dispose() {
    _input.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final status = asJson(await api.get('/telegram-account'));
      final linked = asBool(status['linked']);
      final channels = linked
          ? asJsonList(await api.get('/telegram-account/channels'))
          : null;
      if (!mounted) return;
      setState(() {
        _status = status;
        _channels = channels;
        _step = asString(status['signing_in']) ?? 'phone';
        _error = null;
      });
    } on SessionRequestCancelled {
      return;
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _next() async {
    final value = _input.text.trim();
    if (_busy || value.isEmpty) return;
    setState(() {
      _busy = true;
      _formError = null;
    });
    try {
      final answer = asJson(
        await api.post(
          '/telegram-account/${_step == 'phone' ? 'start' : _step}',
          {
            switch (_step) {
              'phone' => 'phone',
              'code' => 'code',
              _ => 'password',
            }: value,
          },
        ),
      );
      _input.clear();
      if (asBool(answer['linked'])) {
        await _load();
      } else if (mounted) {
        setState(() => _step = asStr(answer['next'], 'code'));
      }
    } catch (e) {
      if (mounted) setState(() => _formError = errorMessage(context, e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _toggle(Json channel) async {
    if (_busy) return;
    final chosen = [
      for (final c in _channels ?? const <Json>[])
        if (asStr(c['id']) == asStr(channel['id'])
            ? !asBool(c['chosen'])
            : asBool(c['chosen']))
          asStr(c['id']),
    ];
    setState(() => _busy = true);
    try {
      await api.put('/telegram-account/channels', {'ids': chosen});
      await _load();
    } catch (e) {
      if (mounted) showErrorToast(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _unlink() async {
    final ok = await showLnConfirm(
      context,
      title: context.t('ix_tgUnlinkTitle'),
      message: context.t('ix_tgUnlinkBody'),
      confirmLabel: context.t('ix_unlink'),
      cancelLabel: context.t('sh_cancel'),
      destructive: true,
    );
    if (!ok || !mounted) return;
    setState(() => _busy = true);
    try {
      await api.delete('/telegram-account');
      if (mounted) {
        setState(() => _step = 'phone');
        await _load();
      }
    } catch (e) {
      if (mounted) showErrorToast(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _form(BuildContext context) {
    final label = context.t(switch (_step) {
      'code' => 'ix_tgCode',
      'password' => 'ix_tgPassword',
      _ => 'ix_tgPhone',
    });
    return Gutter(
      bottom: LnSpace.lg,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (_step == 'password')
            SecretField(
              controller: _input,
              label: label,
              enabled: !_busy,
              ltr: true,
              onChanged: (_) => setState(() {}),
              onSubmitted: (_) => _next(),
            )
          else
            LtrField(
              label: label,
              child: LnTextField(
                controller: _input,
                enabled: !_busy,
                keyboardType: _step == 'phone'
                    ? TextInputType.phone
                    : TextInputType.number,
                inputFormatters: [
                  FilteringTextInputFormatter.allow(RegExp(r'[0-9+]')),
                ],
                autofillHints: _step == 'phone'
                    ? const [AutofillHints.telephoneNumber]
                    : const [AutofillHints.oneTimeCode],
                onChanged: (_) => setState(() {}),
                onSubmitted: (_) => _next(),
              ),
            ),
          if (_formError != null) ...[
            const SizedBox(height: LnSpace.md),
            AuthNotice(text: _formError!),
          ],
          const SizedBox(height: LnSpace.lg),
          BlockButton(
            label: context.t('auth_continue'),
            loading: _busy,
            onPressed: _busy || _input.text.trim().isEmpty ? null : _next,
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final title = context.t('ix_tgAccount');
    final status = _status;
    if (status == null) {
      return SettingsPageScaffold(
        title: title,
        body: _error != null
            ? LoadFailure(error: _error!, onRetry: _load)
            : const PageLoading(groups: [2]),
      );
    }
    final c = context.ln.colors;
    if (!asBool(status['available'])) {
      return SettingsPageScaffold(
        title: title,
        children: [SettingsNote(context.t('ix_tgUnavailable'))],
      );
    }
    final linked = asBool(status['linked']);
    final channels = _channels ?? const <Json>[];
    return SettingsPageScaffold(
      title: title,
      onRefresh: _load,
      children: [
        SettingsNote(context.t('ix_tgNote')),
        if (!linked)
          _form(context)
        else ...[
          LnSection(
            title: context.t('ix_tgChannels'),
            children: [
              if (channels.isEmpty)
                LnListTile(title: context.t('ix_tgNoChannels'))
              else
                for (final channel in channels)
                  LnListTile(
                    title: asStr(channel['title']),
                    trailing: asBool(channel['chosen'])
                        ? Icon(FIcons.check, color: c.selection)
                        : null,
                    enabled: !_busy,
                    onTap: () => _toggle(channel),
                  ),
            ],
          ),
          const SectionGap(),
          LnSection(
            children: [
              LnListTile(
                title: context.t('ix_tgUnlink'),
                destructive: true,
                enabled: !_busy,
                onTap: _unlink,
              ),
            ],
          ),
        ],
      ],
    );
  }
}
