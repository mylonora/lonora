// «الاشتراك والرصيد» (11 §11.6.3, D.6): one screen, three tabs. Overview: the subscription, the
// prepaid balance, the top-up options and the model (read-only). Usage: what was charged by
// day, agent and operation, for a date range, with the CSV. Payments: the transfers sent, with
// their review status. Pull-to-refresh asks the billing site for news; the `billing` change
// frame re-reads.
import 'dart:async';
import 'dart:io';

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FCalendar, FCalendarController, FIcons;
import 'package:path_provider/path_provider.dart';
import 'package:share_plus/share_plus.dart';

import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../../state/app_state.dart';
import '../../state/actions/base.dart';
import '../settings/settings_common.dart';
import 'billing_api.dart';
import 'billing_strings.dart';
import 'payment_sheet.dart';

enum BillingTab { overview, usage, payments }

BillingTab billingTabOf(String? name) => BillingTab.values.firstWhere(
  (t) => t.name == name,
  orElse: () => BillingTab.overview,
);

String _usd(num value) => ltr('\$${value.toStringAsFixed(2)}');

class BillingScreen extends StatefulWidget {
  const BillingScreen({super.key, this.tab = BillingTab.overview});

  final BillingTab tab;

  @override
  State<BillingScreen> createState() => _BillingScreenState();
}

class _BillingScreenState extends State<BillingScreen> {
  late BillingTab _tab = widget.tab;
  Object? _error;
  bool _siteDown = false;

  late DateTime _to = _today();
  late DateTime _from = _to.subtract(const Duration(days: 29));
  UsageReport? _usage;
  Object? _usageError;
  bool _exporting = false;

  static DateTime _today() {
    final now = DateTime.now().toUtc();
    return DateTime.utc(now.year, now.month, now.day);
  }

  @override
  void initState() {
    super.initState();
    billingStore.start();
    if (billingStore.state.value == null) unawaited(_read());
    if (_tab == BillingTab.usage) unawaited(_loadUsage());
  }

  Future<void> _read() async {
    try {
      billingStore.state.value = await fetchBilling();
      if (mounted) setState(() => _error = null);
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _refresh() async {
    try {
      final (state, unavailable) = await refreshBilling();
      billingStore.state.value = state;
      if (mounted) {
        setState(() {
          _error = null;
          _siteDown = unavailable;
        });
      }
    } catch (e) {
      if (!mounted) return;
      if (billingStore.state.value == null) {
        setState(() => _error = e);
      } else {
        showErrorToast(context, e);
      }
    }
    if (_tab == BillingTab.usage) await _loadUsage();
  }

  Future<void> _loadUsage() async {
    try {
      final usage = await fetchUsage(_from, _to);
      if (mounted) {
        setState(() {
          _usage = usage;
          _usageError = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _usageError = e);
    }
  }

  void _setTab(BillingTab tab) {
    setState(() => _tab = tab);
    if (tab == BillingTab.usage && _usage == null) unawaited(_loadUsage());
  }

  Future<void> _pay(BillingState state, {TopUpOption? option}) async {
    final payment = await showPaymentSheet(context, state, option: option);
    if (payment == null || !mounted) return;
    LnToast.show(context, context.t('bl_sent'));
    setState(() => _tab = BillingTab.payments);
    await billingStore.read();
  }

  Future<void> _topUp(BillingState state) async {
    final options = state.topups;
    if (options.length == 1) return _pay(state, option: options.single);
    final l10n = context.l10n;
    final chosen = await showLnActionMenu<TopUpOption>(
      context,
      title: l10n.t('bl_topUpOptions'),
      actions: [
        for (final o in options)
          LnMenuAction(label: _topUpLabel(l10n, o), value: o),
      ],
    );
    if (chosen != null && mounted) await _pay(state, option: chosen);
  }

  Future<void> _pickRange() async {
    final l10n = context.l10n;
    final today = _today();
    final controller = FCalendarController.range(
      initialSelection: (_from, _to),
    );
    final picked = await showLnSheet<bool>(
      context,
      title: l10n.t('bl_pickRange'),
      builder: (sheet) => Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          FCalendar(
            controller: controller,
            end: today,
            today: today,
            initialMonth: _to,
          ),
          const SizedBox(height: LnSpace.sm),
          BlockButton(
            label: l10n.t('bl_done'),
            onPressed: () => Navigator.of(sheet).pop(true),
          ),
        ],
      ),
    );
    final range = controller.value;
    controller.dispose();
    if (picked != true || range == null || !mounted) return;
    setState(() {
      _from = DateTime.utc(range.$1.year, range.$1.month, range.$1.day);
      _to = DateTime.utc(range.$2.year, range.$2.month, range.$2.day);
      _usage = null;
    });
    await _loadUsage();
  }

  Future<void> _export() async {
    if (_exporting) return;
    setState(() => _exporting = true);
    try {
      final dir = await getTemporaryDirectory();
      String day(DateTime d) => d.toIso8601String().substring(0, 10);
      final path =
          '${dir.path}${Platform.pathSeparator}lonora-usage-${day(_from)}-${day(_to)}.csv';
      await downloadUsageCsv(path, _from, _to);
      await SharePlus.instance.share(
        ShareParams(files: [XFile(path, mimeType: 'text/csv')]),
      );
    } catch (e) {
      if (mounted) showErrorToast(context, e);
    } finally {
      if (mounted) setState(() => _exporting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    registerBillingStrings(l10n);
    return SettingsPageScaffold(
      title: l10n.t('bl_title'),
      body: ValueListenableBuilder<BillingState?>(
        valueListenable: billingStore.state,
        builder: (context, state, _) {
          final tabs = Padding(
            padding: const EdgeInsetsDirectional.fromSTEB(
              LnSpace.pageGutter,
              LnSpace.xs,
              LnSpace.pageGutter,
              LnSpace.md,
            ),
            child: LnSegmented<BillingTab>(
              segments: [
                LnSegment(
                  value: BillingTab.overview,
                  label: l10n.t('bl_overview'),
                ),
                LnSegment(value: BillingTab.usage, label: l10n.t('bl_usage')),
                LnSegment(
                  value: BillingTab.payments,
                  label: l10n.t('bl_payments'),
                ),
              ],
              selected: _tab,
              onChanged: _setTab,
            ),
          );
          final List<Widget> children;
          if (state == null) {
            final error = _error;
            children = [
              if (error != null)
                ConstrainedBox(
                  constraints: const BoxConstraints(minHeight: 360),
                  child: LoadFailure(error: error, onRetry: _read),
                )
              else
                const SettingsSkeleton(groups: [2, 3, 2]),
            ];
          } else {
            children = [
              if (_siteDown)
                Padding(
                  padding: const EdgeInsets.fromLTRB(
                    LnSpace.pageGutter,
                    0,
                    LnSpace.pageGutter,
                    LnSpace.md,
                  ),
                  child: Text(
                    l10n.t('bl_siteDown'),
                    style: context.ln.text.footnote.copyWith(
                      color: context.ln.colors.fgMuted,
                    ),
                  ),
                ),
              ...switch (_tab) {
                BillingTab.overview => _overview(context, state),
                BillingTab.usage => _usageTab(context),
                BillingTab.payments => _paymentsTab(context, state),
              },
            ];
          }
          return LnRefresh(
            onRefresh: _refresh,
            child: ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: EdgeInsets.only(
                bottom: LnSpace.xxl + MediaQuery.paddingOf(context).bottom,
              ),
              children: [tabs, ...children],
            ),
          );
        },
      ),
    );
  }

  List<Widget> _overview(BuildContext context, BillingState state) {
    final l10n = context.l10n;
    final status = state.subscriptionStatus;
    final end = state.periodEnd;
    final price = state.subscriptionPriceUsd;
    final available = double.tryParse(state.availableUsd ?? '') ?? 0;
    final held = double.tryParse(state.heldUsd ?? '') ?? 0;
    final model = state.modelName;
    return [
      LnSection(
        title: l10n.t('bl_subscription'),
        children: [
          LnListTile(
            icon: FIcons.calendarCheck,
            title: l10n.t(switch (status) {
              'active' => 'bl_active',
              'expired' => 'bl_expired',
              'cancelled' => 'bl_cancelled',
              _ => 'bl_unknown',
            }),
            subtitle: end == null
                ? null
                : l10n.t(
                    end.isAfter(DateTime.now()) ? 'bl_endsOn' : 'bl_endedOn',
                    [formatDate('d MMMM y', l10n.lang, end)],
                  ),
            value: price == null
                ? null
                : l10n.t('bl_perMonth', [ltr(money(price))]),
          ),
          LnListTile(
            icon: FIcons.refreshCw,
            title: l10n.t('bl_renew'),
            onTap: () => _pay(state),
          ),
        ],
      ),
      const SectionGap(),
      LnSection(
        title: l10n.t('bl_balance'),
        children: [
          LnListTile(
            icon: FIcons.wallet,
            title: l10n.t('bl_available'),
            value: _usd(available),
          ),
          if (held > 0)
            LnListTile(
              icon: FIcons.lock,
              title: l10n.t('bl_held'),
              value: _usd(held),
            ),
          if (state.topups.isNotEmpty)
            LnListTile(
              icon: FIcons.plus,
              title: l10n.t('bl_topUp'),
              onTap: () => _topUp(state),
            ),
        ],
      ),
      if (state.topups.isNotEmpty) ...[
        const SectionGap(),
        LnSection(
          title: l10n.t('bl_topUpOptions'),
          children: [
            for (final o in state.topups)
              LnListTile(
                title: _topUpLabel(l10n, o),
                onTap: () => _pay(state, option: o),
              ),
          ],
        ),
      ],
      if (model != null) ...[
        const SectionGap(),
        LnSection(
          children: [
            LnListTile(
              icon: FIcons.sparkles,
              title: l10n.t('bl_model'),
              value: isolate(model),
            ),
          ],
        ),
      ],
    ];
  }

  List<Widget> _usageTab(BuildContext context) {
    final l10n = context.l10n;
    final ln = context.ln;
    final c = ln.colors;
    final agents = context.select((AppState s) => s.shell.agents);
    final usage = _usage;
    final range = LnSection(
      children: [
        LnListTile(
          icon: FIcons.calendarRange,
          title: l10n.t('bl_range'),
          value: [
            formatDate('d MMM', l10n.lang, _from),
            formatDate('d MMM y', l10n.lang, _to),
          ].join(' – '),
          onTap: _pickRange,
        ),
      ],
    );
    if (usage == null) {
      final error = _usageError;
      return [
        range,
        const SectionGap(),
        if (error != null)
          ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 280),
            child: LoadFailure(error: error, onRetry: _loadUsage),
          )
        else
          const SettingsSkeleton(groups: [3, 3]),
      ];
    }
    final days = usageDays(_from, _to);
    final byDay = usage.byDay(days);
    final pad = const EdgeInsets.symmetric(horizontal: LnSpace.pageGutter);
    return [
      range,
      const SectionGap(),
      Padding(
        padding: pad,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              l10n.t('bl_total'),
              style: ln.text.footnote.copyWith(color: c.fgMuted),
            ),
            Text(
              _usd(usage.totalUsd),
              style: ln.text.largeTitle.copyWith(color: c.fg),
            ),
          ],
        ),
      ),
      const SizedBox(height: LnSpace.md),
      if (usage.rows.isEmpty)
        Padding(
          padding: pad,
          child: Text(
            l10n.t('bl_noUsage'),
            style: ln.text.body.copyWith(color: c.fgMuted),
          ),
        )
      else ...[
        Padding(
          padding: pad,
          child: UsageBars(values: byDay, label: l10n.t('bl_byDay')),
        ),
        const SectionGap(),
        LnSection(
          title: l10n.t('bl_byAgent'),
          children: [
            for (final (id, cost) in usage.by((r) => r.agentId))
              LnListTile(
                title: id == null
                    ? l10n.t('bl_noAgent')
                    : isolate(agents[id]?.name ?? l10n.t('bl_otherAgent')),
                value: _usd(cost),
              ),
          ],
        ),
        const SectionGap(),
        LnSection(
          title: l10n.t('bl_byKind'),
          children: [
            for (final (kind, cost) in usage.by((r) => r.operationKind))
              LnListTile(
                title: operationKindKey(kind ?? '').isEmpty
                    ? ltr(kind ?? '')
                    : l10n.t(operationKindKey(kind!)),
                value: _usd(cost),
              ),
          ],
        ),
      ],
      const SectionGap(),
      Padding(
        padding: pad,
        child: BlockButton(
          label: l10n.t('bl_exportCsv'),
          icon: FIcons.download,
          variant: BlockButtonVariant.secondary,
          loading: _exporting,
          onPressed: _exporting ? null : _export,
        ),
      ),
    ];
  }

  List<Widget> _paymentsTab(BuildContext context, BillingState state) {
    final l10n = context.l10n;
    final payments = state.payments;
    if (payments.isEmpty) {
      return [EmptyState(icon: FIcons.receipt, title: l10n.t('bl_noPayments'))];
    }
    return [
      LnSection(
        children: [
          for (final p in payments)
            LnListTile(
              title: [
                l10n.t(
                  p.kind == 'subscription'
                      ? 'bl_kindSubscription'
                      : 'bl_kindTopUp',
                ),
                if (p.priceUsd != null)
                  ltr(l10n.t('bl_payAmount', [money(p.priceUsd)])),
              ].join(dotSeparator),
              subtitle: [
                ltr(shortTx(p.tx)),
                if (p.submittedAt != null)
                  l10n.t('bl_submittedOn', [
                    formatDate('d MMM y', l10n.lang, p.submittedAt!),
                  ]),
                if (p.decidedAt != null)
                  l10n.t('bl_decidedOn', [
                    formatDate('d MMM y', l10n.lang, p.decidedAt!),
                  ]),
                if (p.status == 'rejected' && p.reason != null)
                  isolate(p.reason!),
              ].join('\n'),
              trailing: StatusChip(
                label: l10n.t(switch (p.status) {
                  'verified' => 'bl_verified',
                  'rejected' => 'bl_rejected',
                  _ => 'bl_submitted',
                }),
                kind: switch (p.status) {
                  'verified' => StatusChipKind.success,
                  'rejected' => StatusChipKind.error,
                  _ => StatusChipKind.neutral,
                },
              ),
              onLongPress: () {
                Clipboard.setData(ClipboardData(text: p.tx));
                LnToast.show(context, l10n.t('bl_txCopied'));
              },
            ),
        ],
      ),
    ];
  }
}

String _topUpLabel(L10n l10n, TopUpOption o) =>
    l10n.t('bl_topUpRow', [ltr(money(o.priceUsd)), ltr(money(o.creditUsd))]);

/// The cost of each day of the range as bars.
class UsageBars extends StatelessWidget {
  const UsageBars({super.key, required this.values, required this.label});

  final List<double> values;
  final String label;

  @override
  Widget build(BuildContext context) {
    final c = context.ln.colors;
    final top = values.fold<double>(0, (a, b) => b > a ? b : a);
    final maxY = top <= 0 ? 1.0 : top * 1.1;
    final width = (240 / values.length).clamp(3.0, 18.0);
    return Semantics(
      label: label,
      child: SizedBox(
        height: 140,
        child: BarChart(
          duration: Duration.zero,
          BarChartData(
            minY: 0,
            maxY: maxY,
            alignment: BarChartAlignment.spaceBetween,
            barGroups: [
              for (var x = 0; x < values.length; x++)
                BarChartGroupData(
                  x: x,
                  barRods: [
                    BarChartRodData(
                      toY: values[x],
                      width: width,
                      color: c.selection,
                      borderRadius: const BorderRadius.vertical(
                        top: Radius.circular(3),
                      ),
                    ),
                  ],
                ),
            ],
            gridData: const FlGridData(show: false),
            borderData: FlBorderData(
              show: true,
              border: Border(bottom: BorderSide(color: c.fill4)),
            ),
            titlesData: const FlTitlesData(show: false),
            barTouchData: BarTouchData(
              enabled: true,
              touchTooltipData: BarTouchTooltipData(
                getTooltipColor: (_) => c.inverseSurface,
                getTooltipItem: (group, _, rod, _) => BarTooltipItem(
                  _usd(rod.toY),
                  TextStyle(color: c.onInverse, fontSize: 12),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
