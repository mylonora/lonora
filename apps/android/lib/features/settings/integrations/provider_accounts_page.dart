import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:go_router/go_router.dart';

import '../../../app/routes.dart';
import '../../../core/json.dart';
import '../../../design/design.dart';
import '../../../l10n/l10n.dart';
import '../settings_common.dart';
import 'ext_common.dart';
import 'integrations_data.dart';
import 'provider_usage_view.dart';

String providerAccountState(BuildContext context, String status) =>
    context.t(switch (status) {
      'connected' => 'providerConnected',
      'needs_sign_in' => 'providerReconnect',
      _ => 'providerDisconnected',
    });

class ProviderAccountsPage extends StatefulWidget {
  const ProviderAccountsPage({
    super.key,
    required this.initial,
    this.openLegacyKey,
  });

  final ProviderStatus initial;
  final Future<bool?> Function(BuildContext)? openLegacyKey;

  @override
  State<ProviderAccountsPage> createState() => _ProviderAccountsPageState();
}

class _ProviderAccountsPageState extends State<ProviderAccountsPage> {
  late ProviderStatus _provider = widget.initial;
  bool _busy = false;

  Future<void> _reload() async {
    final list = await fetchProviders();
    if (mounted) {
      setState(
        () => _provider =
            list.where((row) => row.id == _provider.id).firstOrNull ??
            _provider,
      );
    }
  }

  Future<void> _perform(Future<void> Function() work) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      await work();
      if (mounted) await _reload();
    } catch (error) {
      if (mounted) showErrorToast(context, error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _connect(ProviderAccountInfo account) async {
    if (account.access == 'api_key' || _provider.id == chatgptProvider) {
      final card = await providerSecretCard(_provider.id, account.id);
      final conversation = asString(card['thread_id']);
      if (mounted && conversation != null) {
        GoRouter.of(
          context,
        ).go(Routes.thread(conversation, around: asInt(card['timeline_seq'])));
      }
      return;
    }
    if (account.access == 'free') {
      await providerLogin(_provider.id, account.id, 'start');
    } else if (mounted) {
      await pushSettingsPage<bool>(
        context,
        _ProgramSignInPage(provider: _provider.id, account: account),
      );
    }
  }

  Future<void> _add() async {
    final controller = TextEditingController();
    final opencode = _provider.id == 'opencode';
    var access = _provider.takesKey
        ? 'api_key'
        : opencode
        ? 'free'
        : 'subscription';
    final accepted = await showLnSheet<bool>(
      context,
      title: context.t('providerAddAccount'),
      builder: (sheet) => StatefulBuilder(
        builder: (local, change) => Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            LnTextField(
              controller: controller,
              label: local.t('providerAccountName'),
              onChanged: (_) => change(() {}),
            ),
            if (opencode) ...[
              const SizedBox(height: LnSpace.md),
              LnSection(
                children: [
                  ChoiceTile(
                    title: local.t('providerFree'),
                    selected: access == 'free',
                    onSelect: () => change(() => access = 'free'),
                  ),
                  ChoiceTile(
                    title: 'OpenCode Go',
                    selected: access == 'subscription',
                    onSelect: () => change(() => access = 'subscription'),
                  ),
                ],
              ),
            ],
            const SizedBox(height: LnSpace.md),
            BlockButton(
              label: local.t('providerConnect'),
              onPressed: controller.text.trim().isEmpty
                  ? null
                  : () => Navigator.of(sheet).pop(true),
            ),
          ],
        ),
      ),
    );
    final name = controller.text.trim();
    controller.dispose();
    if (accepted != true || !mounted || name.isEmpty) return;
    await _perform(() async {
      final account = await createProviderAccount(_provider.id, name, access);
      if (mounted) await _connect(account);
    });
  }

  Future<void> _signOut(ProviderAccountInfo account) async {
    final accepted = await showLnConfirm(
      context,
      title: context.t('providerSignOutQuestion', [isolate(account.name)]),
      confirmLabel: context.t('providerSignOut'),
      cancelLabel: context.t('sh_cancel'),
      destructive: true,
    );
    if (!accepted || !mounted) return;
    await _perform(() => disconnectProviderAccount(_provider.id, account));
  }

  Future<void> _signOutLegacyChatGpt() async {
    final accepted = await showLnConfirm(
      context,
      title: context.t('ix_signOutChatGptQ'),
      confirmLabel: context.t('providerSignOut'),
      cancelLabel: context.t('sh_cancel'),
      destructive: true,
    );
    if (!accepted || !mounted) return;
    await _perform(() async {
      final result = await signOutChatGpt();
      if (mounted) {
        LnToast.show(context, signOutLine(result, context.l10n.lang));
      }
    });
  }

  @override
  Widget build(BuildContext context) => SettingsPageScaffold(
    title: providerName(_provider.id),
    onRefresh: () => _perform(_reload),
    children: [
      if (_provider.id == chatgptProvider) ...[
        LnSection(
          children: [
            LnListTile(
              icon: FIcons.globe,
              title: chatgptText(context.l10n.lang).manageUsage,
              external: true,
              onTap: () => openExternalUrl(context, Uri.parse(manageUsageUrl)),
            ),
            if (_provider.signIn?['signed_in'] == true)
              LnListTile(
                icon: LnIcons.logOut,
                title: context.t('providerSignOut'),
                subtitle: asString(_provider.signIn?['email']),
                destructive: true,
                enabled: !_busy,
                onTap: _signOutLegacyChatGpt,
              ),
          ],
        ),
        if (_provider.legacyConfigured == true ||
            _provider.signIn?['signed_in'] == true)
          const AccountUsageView(
            provider: chatgptProvider,
            account: legacyProviderAccount,
          ),
      ],
      if (_provider.id == 'opencode')
        LnSection(
          footer: context.t('providerFreeDetails'),
          children: [
            WrapTile(icon: FIcons.cpu, title: context.t('providerFree')),
          ],
        ),
      for (final account in _provider.accounts) ...[
        const SectionGap(),
        LnSection(
          title: isolate(account.name),
          children: [
            WrapTile(
              icon: FIcons.circleCheck,
              title: providerAccountState(context, account.status),
              subtitle: account.programVersion == null
                  ? null
                  : ltr(account.programVersion!),
            ),
            LnListTile(
              icon: FIcons.logIn,
              title: context.t(
                account.connected ? 'providerReconnect' : 'providerConnect',
              ),
              enabled: !_busy,
              onTap: () => _perform(() => _connect(account)),
            ),
            if (_provider.approvedVersion != null)
              LnListTile(
                icon: FIcons.refreshCw,
                title: context.t('providerCheckUpdate'),
                enabled: !_busy && account.connected,
                onTap: () => _perform(
                  () => refreshProviderAccount(_provider.id, account.id),
                ),
              ),
            if (account.connected || account.status == 'needs_sign_in')
              LnListTile(
                icon: LnIcons.logOut,
                title: context.t('providerSignOut'),
                destructive: true,
                enabled: !_busy,
                onTap: () => _signOut(account),
              ),
          ],
        ),
        if (account.connected)
          AccountUsageView(
            key: ValueKey((account.id, account.connectionRevision)),
            provider: _provider.id,
            account: account.id,
          ),
      ],
      if (_provider.id != chatgptProvider &&
          _provider.legacyConfigured == true &&
          legacyUsageProviders.contains(_provider.id))
        AccountUsageView(
          provider: _provider.id,
          account: legacyProviderAccount,
        ),
      const SectionGap(),
      LnSection(
        children: [
          if (widget.openLegacyKey case final open?)
            LnListTile(
              icon: FIcons.lock,
              title: context.t('ix_keySaved'),
              enabled: !_busy,
              onTap: () => _perform(() async {
                await open(context);
              }),
            ),
          LnListTile(
            icon: FIcons.plus,
            title: context.t('providerAddAccount'),
            enabled: !_busy,
            onTap: _add,
          ),
        ],
      ),
    ],
  );
}

class _ProgramSignInPage extends StatefulWidget {
  const _ProgramSignInPage({required this.provider, required this.account});
  final String provider;
  final ProviderAccountInfo account;

  @override
  State<_ProgramSignInPage> createState() => _ProgramSignInPageState();
}

class _ProgramSignInPageState extends State<_ProgramSignInPage> {
  final _code = TextEditingController();
  Json? _login;
  Object? _error;
  Timer? _timer;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    unawaited(_call('start'));
  }

  Future<void> _call(String action) async {
    if (_busy) return;
    _timer?.cancel();
    setState(() => _busy = true);
    final code = action == 'input' ? _code.text.trim() : null;
    if (code != null) _code.clear();
    try {
      final result = await providerLogin(
        widget.provider,
        widget.account.id,
        action,
        attempt: asString(_login?['id']),
        code: code,
      );
      if (!mounted) return;
      if (result['status'] == 'connected') {
        Navigator.of(context).pop(true);
        return;
      }
      setState(() {
        _login = result;
        _error = null;
      });
      if (result['status'] == 'waiting') {
        _timer = Timer(const Duration(seconds: 2), () => _call('status'));
      }
    } catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    _code.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final link = Uri.tryParse(asStr(_login?['authorization_url']));
    final deviceCode = asString(_login?['user_code']);
    final needsInput = _login?['needs_input'] == true;
    return SettingsPageScaffold(
      title: providerName(widget.provider),
      children: [
        if (_error != null)
          LoadFailure(error: _error!, onRetry: () => _call('start'))
        else if (_login?['status'] == 'failed')
          BlockButton(
            label: context.t('providerReconnect'),
            onPressed: () => _call('start'),
          )
        else if (link == null || link.scheme != 'https')
          const PageLoading(groups: [2])
        else ...[
          LnSection(
            children: [
              LnListTile(
                icon: FIcons.externalLink,
                title: context.t('providerOpenSignIn'),
                external: true,
                onTap: () => openExternalUrl(context, link),
              ),
              if (deviceCode != null)
                LnListTile(
                  icon: FIcons.copy,
                  title: ltr(deviceCode),
                  onTap: () =>
                      Clipboard.setData(ClipboardData(text: deviceCode)),
                ),
            ],
          ),
          if (needsInput) ...[
            const SectionGap(),
            SecretField(
              controller: _code,
              label: context.t(
                widget.provider == 'opencode'
                    ? 'providerPlanKey'
                    : 'providerPasteCode',
              ),
              showToggle: false,
            ),
            const SizedBox(height: LnSpace.md),
            ValueListenableBuilder<TextEditingValue>(
              valueListenable: _code,
              builder: (context, value, _) => BlockButton(
                label: context.t('providerConnect'),
                onPressed: _busy || value.text.trim().isEmpty
                    ? null
                    : () => _call('input'),
              ),
            ),
          ],
        ],
      ],
    );
  }
}
