// One agent's model (apps/mobile/components/agent-model-settings.tsx, apps/web PermissionMenu
// ModelPage): the model answering now and this agent's usage (the ported @lonora/core lines),
// the owner's choice among the connected providers' models, back to the default model, and
// the ChatGPT plan's usage page. Only the owner assigns a model; it never grants authority.
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../../core/json.dart';
import '../../../design/design.dart';
import '../../../l10n/l10n.dart';
import '../../settings/integrations/integrations_data.dart';
import '../../settings/integrations/provider_usage_view.dart';
import '../../settings/settings_common.dart';
import '../profile/agent_data.dart';
import '../profile/agent_page.dart';

class ModelSection extends StatefulWidget {
  const ModelSection({super.key, required this.agentId, this.onSaved});

  final String agentId;
  final VoidCallback? onSaved;

  @override
  State<ModelSection> createState() => _ModelSectionState();
}

class _ModelSectionState extends State<ModelSection> {
  Json? _summary;
  Object? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final summary = await fetchModelSummary(widget.agentId);
      if (mounted) setState(() => (_summary = summary, _error = null));
    } catch (error) {
      if (mounted) setState(() => _error = error);
    }
  }

  Future<void> _choose(
    Json? primary, {
    String? backupMode,
    List<Json>? fallbacks,
  }) async {
    final summary = _summary;
    if (summary == null || _busy) return;
    setState(() => _busy = true);
    try {
      await chooseAgentModel(
        widget.agentId,
        primary: primary,
        revision: asInt(asJson(summary['record'])['revision']) ?? 0,
        backupMode: backupMode,
        fallbacks: fallbacks,
      );
      if (mounted) widget.onSaved?.call();
      await _load();
    } catch (error) {
      if (mounted) showErrorToast(context, error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<String?> _pickOption(
    String title,
    Map<String, String> options, {
    String? selected,
  }) => showLnSheet<String>(
    context,
    title: title,
    builder: (sheet) => SingleChildScrollView(
      child: LnSection(
        children: [
          for (final option in options.entries)
            ChoiceTile(
              title: isolate(option.value),
              selected: option.key == selected,
              onSelect: () => Navigator.of(sheet).pop(option.key),
            ),
        ],
      ),
    ),
  );

  Json get _preference => asJson(asJson(_summary?['record'])['preference']);
  bool get _hasAccounts => _summary?.containsKey('accounts') == true;

  String _identity(Json model) =>
      '${model['provider']}/${model['account_id']}/${model['model']}';

  Future<Json?> _chooseFrom(List<Json> models, {bool free = false}) {
    final text = agentModelText(context.l10n.lang);
    final primary = asJson(_preference['primary']);
    return showLnSheet<Json>(
      context,
      title: text.chooseModel,
      builder: (sheet) => SingleChildScrollView(
        child: LnSection(
          padding: EdgeInsets.zero,
          footer: free ? sheet.t('providerFreeDetails') : text.ownerOnly,
          children: [
            for (final m in models)
              ChoiceTile(
                title: ltr(asStr(m['name'], asStr(m['model']))),
                subtitle: _hasAccounts
                    ? asString(m['account_name'])
                    : ltr(asStr(m['provider'])),
                selected: _identity(primary) == _identity(m),
                onSelect: () => Navigator.of(sheet).pop(m),
              ),
          ],
        ),
      ),
    );
  }

  Future<Json?> _pickModel({Set<String> exclude = const {}}) async {
    final all = asJsonList(_summary?['available'])
        .where((model) => !exclude.contains(_identity(model)))
        .toList();
    if (all.isEmpty) return null;
    if (!_hasAccounts) {
      final item = await _chooseFrom(all);
      if (item == null) return null;
      return {'provider': item['provider'], 'model': item['model']};
    }
    final providers = {
      for (final model in all)
        asStr(model['provider']): providerName(asStr(model['provider'])),
    };
    final provider = providers.length == 1
        ? providers.keys.first
        : await _pickOption(
            context.t('providerSelectProvider'),
            providers,
            selected: asString(asJson(_preference['primary'])['provider']),
          );
    if (!mounted || provider == null) return null;
    final matching = all
        .where((model) => model['provider'] == provider)
        .toList();
    final accounts = {
      for (final model in matching)
        asStr(model['account_id']): asStr(
          model['account_name'],
          context.t('providerDefaultAccount'),
        ),
    };
    final account = accounts.length == 1
        ? accounts.keys.first
        : await _pickOption(context.t('providerSelectAccount'), accounts);
    if (!mounted || account == null) return null;
    final models = matching
        .where((model) => asStr(model['account_id']) == account)
        .toList();
    final chosen = await _chooseFrom(models, free: provider == 'opencode');
    if (chosen == null || !mounted) return null;
    final levels = chosen['reasoning_levels'];
    String? effort;
    if (levels is List && levels.isNotEmpty) {
      effort = await _pickOption(context.t('providerReasoning'), {
        '': context.t('providerAutomatic'),
        for (final level in levels.whereType<String>())
          level: _effortLabel(context, level),
      });
      if (effort == null || !mounted) return null;
    }
    bool? fast;
    if (asJson(chosen['options'])['fast'] case final List settings
        when settings.contains(true)) {
      final speed = await _pickOption(context.t('providerSpeed'), {
        'normal': context.t('providerStandard'),
        'fast': context.t('providerFast'),
      });
      if (speed == null || !mounted) return null;
      fast = speed == 'fast';
    }
    return {
      'provider': provider,
      'model': chosen['model'],
      if (account.isNotEmpty) 'account_id': account,
      if (effort != null && effort.isNotEmpty) 'reasoning_effort': effort,
      if (fast != null) 'provider_options': {'fast': fast},
    };
  }

  String _effortLabel(BuildContext context, String level) {
    final key = 'providerEffort_$level';
    return context.l10n.has(key) ? context.t(key) : level;
  }

  Future<void> _pick() async {
    final model = await _pickModel();
    if (model != null) await _choose(model);
  }

  Future<void> _backups() async {
    final primary = asJson(_preference['primary']);
    final mode = asStr(_preference['backup_mode'], 'automatic');
    final choice = await _pickOption(context.t('providerBackups'), {
      'automatic': context.t('providerAutomatic'),
      'ordered': context.t('providerOrdered'),
    }, selected: mode);
    if (choice == null || !mounted) return;
    if (choice == 'automatic') {
      await _choose(
        primary.isEmpty ? null : primary,
        backupMode: choice,
        fallbacks: [],
      );
      return;
    }
    final backups = asJsonList(_preference['fallbacks']).toList();
    final saved = await showLnSheet<bool>(
      context,
      title: context.t('providerBackups'),
      builder: (sheet) => StatefulBuilder(
        builder: (local, update) => SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              LnSection(
                children: [
                  for (var index = 0; index < backups.length; index++)
                    WrapTile(
                      title: ltr(asStr(backups[index]['model'])),
                      subtitle: providerName(asStr(backups[index]['provider'])),
                      onTap: () async {
                        final operation = await _pickOption(
                          local.t('providerBackups'),
                          {
                            if (index > 0) 'up': local.t('providerMoveUp'),
                            'remove': local.t('providerRemoveBackup'),
                          },
                        );
                        if (!local.mounted ||
                            operation == null ||
                            index >= backups.length) {
                          return;
                        }
                        update(() {
                          final model = backups.removeAt(index);
                          if (operation == 'up') {
                            backups.insert(index - 1, model);
                          }
                        });
                      },
                    ),
                  if (backups.length < 3)
                    LnListTile(
                      icon: FIcons.plus,
                      title: local.t('providerAddBackup'),
                      onTap: () async {
                        final model = await _pickModel(
                          exclude: {
                            _identity(primary),
                            ...backups.map(_identity),
                          },
                        );
                        if (!local.mounted || model == null) return;
                        if (backups.length < 3 &&
                            !backups.any(
                              (item) => _identity(item) == _identity(model),
                            )) {
                          update(() => backups.add(model));
                        }
                      },
                    ),
                ],
              ),
              const SizedBox(height: LnSpace.md),
              BlockButton(
                label: local.t('ix_saved'),
                onPressed: () => Navigator.of(sheet).pop(true),
              ),
            ],
          ),
        ),
      ),
    );
    if (saved == true && mounted) {
      await _choose(
        primary.isEmpty ? null : primary,
        backupMode: choice,
        fallbacks: backups,
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final text = agentModelText(l10n.lang);
    final summary = _summary;
    if (summary == null) {
      final error = _error;
      return LnSection(
        title: text.title,
        children: [
          WrapTile(
            icon: FIcons.cpu,
            title: error == null
                ? l10n.t('sh_loading')
                : errorMessage(context, error) ?? l10n.t('request_failed'),
            trailing: error == null
                ? const LnSpinner(size: 18)
                : Icon(FIcons.rotateCw, color: context.ln.colors.fgMuted),
            onTap: error == null ? null : _load,
          ),
        ],
      );
    }
    final lines = agentModelLines(summary, l10n.lang);
    final available = asJsonList(summary['available']);
    final chosen = asJson(_preference['primary']);
    final selection = chosen.isEmpty ? asJson(summary['current']) : chosen;
    final provider = asStr(selection['provider']);
    final account =
        asString(selection['account_id']) ??
        (_hasAccounts && legacyUsageProviders.contains(provider)
            ? legacyProviderAccount
            : null);
    final limit = asJson(summary['provider_limit']);
    final backup = asString(asJson(limit['using'])['model']);
    final selectedModel = available
        .where((model) => _identity(model) == _identity(selection))
        .firstOrNull;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        LnSection(
          title: text.title,
          children: [
            WrapTile(
              icon: FIcons.cpu,
              title: lines.first,
              subtitle: lines.skip(1).join('\n'),
            ),
            if (_hasAccounts && selectedModel != null)
              WrapTile(
                icon: FIcons.settings,
                title: providerName(asStr(selection['provider'])),
                subtitle: [
                  if (selectedModel['account_name'] case final String name)
                    isolate(name),
                  if (selection['reasoning_effort'] case final String effort)
                    _effortLabel(context, effort),
                  if (asJson(selection['provider_options'])['fast'] == true)
                    context.t('providerFast'),
                ].join(dotSeparator),
              ),
            if (limit.isNotEmpty)
              WrapTile(
                icon: FIcons.clock,
                title: context.t('providerLimitReached', [
                  providerName(asStr(limit['provider'])),
                ]),
                subtitle: [
                  if (limit['reset_at'] != null)
                    context.t('providerUsageReset', [
                      providerReset(context, limit['reset_at']),
                    ]),
                  if (backup != null)
                    context.t('providerBackupInUse', [isolate(backup)]),
                ].join(dotSeparator),
              ),
            if (summary['applies_after_run'] == true)
              WrapTile(title: context.t('providerAppliesNextRun')),
            if (_hasAccounts)
              WrapTile(
                icon: FIcons.layers,
                title: context.t('providerBackups'),
                subtitle: context.t(
                  _preference['backup_mode'] == 'ordered'
                      ? 'providerOrdered'
                      : 'providerAutomatic',
                ),
                enabled: !_busy,
                onTap: _backups,
              ),
            if (provider == chatgptProvider || usesChatGptPlan(summary)) ...[
              if (provider == chatgptProvider && account == null)
                WrapTile(title: context.t('providerUsageUnreported')),
              WrapTile(
                icon: FIcons.externalLink,
                title: chatgptText(l10n.lang).manageUsage,
                onTap: () =>
                    openExternalUrl(context, Uri.parse(manageUsageUrl)),
              ),
            ],
            if (offersDefaultModel(summary))
              WrapTile(
                icon: FIcons.rotateCcw,
                title: text.backToDefault,
                enabled: !_busy,
                onTap: () {
                  HapticFeedback.selectionClick();
                  _choose(null);
                },
              ),
            WrapTile(
              icon: LnIcons.listChecks,
              title: text.chooseModel,
              subtitle: available.isEmpty ? text.noModels : text.ownerOnly,
              enabled: !_busy && available.isNotEmpty,
              trailing: _busy ? const LnSpinner(size: 18) : const TileChevron(),
              onTap: _pick,
            ),
          ],
        ),
        if (account != null)
          AccountUsageView(
            provider: provider,
            account: account,
            agentId: widget.agentId,
            backup: backup,
          ),
      ],
    );
  }
}
