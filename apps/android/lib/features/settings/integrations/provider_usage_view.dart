import 'dart:async';

import 'package:flutter/material.dart'
    show CircularProgressIndicator, MaterialLocalizations;
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../../core/json.dart';
import '../../../design/design.dart';
import '../../../l10n/l10n.dart';
import '../settings_common.dart';
import 'integrations_data.dart';

double? leastProviderAllowance(Json data) {
  double? least;
  for (final window in asJsonList(data['windows'])) {
    final remaining = window['remaining'];
    if (remaining is num &&
        remaining.isFinite &&
        remaining >= 0 &&
        remaining <= 1) {
      final value = remaining.toDouble();
      if (least == null || value < least) least = value;
    }
  }
  return least;
}

String providerReset(BuildContext context, Object? value) {
  final date = value is String ? DateTime.tryParse(value)?.toLocal() : null;
  if (date == null) return '';
  final format = MaterialLocalizations.of(context);
  final time =
      '${date.hour.toString().padLeft(2, '0')}:${date.minute.toString().padLeft(2, '0')}';
  final now = DateTime.now();
  return date.year == now.year && date.month == now.month && date.day == now.day
      ? ltr(time)
      : isolate('${format.formatShortDate(date)} · $time');
}

/// A provider's own reading. Both the ring and the details use the same reported windows.
class ProviderUsageDetails extends StatelessWidget {
  const ProviderUsageDetails({super.key, required this.data, this.backup});

  final Json data;
  final String? backup;

  @override
  Widget build(BuildContext context) => LnSection(
    children: [
      if (data['kind'] == 'api_key')
        for (final period in ['today', 'month'])
          WrapTile(
            title: context.t(
              period == 'today' ? 'providerUsageToday' : 'providerUsageMonth',
            ),
            subtitle: _totals(context, asJson(data[period])),
          )
      else if (asJsonList(data['windows']).isEmpty)
        WrapTile(
          title: context.t(
            data['state'] == 'unavailable'
                ? 'providerUsageUnavailable'
                : 'providerUsageUnreported',
          ),
        )
      else
        for (final window in asJsonList(data['windows']))
          WrapTile(
            title: context.t(switch (window['kind']) {
              'weekly' => 'providerUsageWeekly',
              'monthly' => 'providerUsageMonthly',
              'included' => 'providerUsageIncluded',
              _ => 'providerUsageShort',
            }),
            subtitle: context.t('providerUsageReset', [
              providerReset(context, window['resets_at']),
            ]),
            trailing: Text(
              ltr(_remaining(window['remaining'])),
              style: context.ln.text.captionStrong,
            ),
          ),
      if (backup != null && backup!.isNotEmpty)
        WrapTile(title: context.t('providerBackupInUse', [isolate(backup!)])),
    ],
  );

  static String _remaining(Object? share) =>
      share is num ? '${(share * 100).round()}%' : '—';

  static String _totals(BuildContext context, Json usage) {
    final cost = usage['cost_usd'];
    return [
      context.t('providerUsageTotals', [
        ltr('${asInt(usage['requests']) ?? 0}'),
        ltr('${asInt(usage['tokens']) ?? 0}'),
      ]),
      if (cost is num &&
          (asInt(usage['unpriced_requests']) ?? 0) <
              (asInt(usage['requests']) ?? 0))
        context.t('providerUsageCost', [ltr('\$${cost.toStringAsFixed(4)}')]),
    ].join(dotSeparator);
  }
}

class ProviderUsageRing extends StatelessWidget {
  const ProviderUsageRing({super.key, required this.data, required this.onTap});

  final Json data;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final least = leastProviderAllowance(data);
    final palette = context.ln.colors;
    final color = least == null
        ? palette.fgMuted
        : least == 0
        ? palette.error
        : least < 0.2
        ? palette.warning
        : palette.success;
    return Semantics(
      button: true,
      label: context.t('providerUsage'),
      child: LnTappable(
        onTap: onTap,
        child: SizedBox.square(
          dimension: LnSize.minTouch,
          child: Center(
            child: SizedBox.square(
              dimension: LnSize.chipHeight,
              child: Stack(
                fit: StackFit.expand,
                children: [
                  if (least != null)
                    CircularProgressIndicator(
                      value: least == 0 ? 1 : least,
                      color: color,
                      backgroundColor: palette.fill3,
                      strokeWidth: LnSpace.xxs,
                    ),
                  Center(
                    child: Icon(
                      FIcons.cpu,
                      size: LnSize.toolIcon,
                      color: color,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class AccountUsageView extends StatefulWidget {
  const AccountUsageView({
    super.key,
    required this.provider,
    required this.account,
    this.agentId,
    this.backup,
    this.ring = false,
  });

  final String provider;
  final String account;
  final String? agentId;
  final String? backup;
  final bool ring;

  @override
  State<AccountUsageView> createState() => _AccountUsageViewState();
}

class _AccountUsageViewState extends State<AccountUsageView> {
  Json? _data;
  Timer? _timer;
  int _loadId = 0;

  @override
  void initState() {
    super.initState();
    _reload();
  }

  @override
  void didUpdateWidget(covariant AccountUsageView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.account != widget.account ||
        oldWidget.provider != widget.provider ||
        oldWidget.agentId != widget.agentId) {
      _data = null;
      _reload();
    }
  }

  Future<void> _reload() async {
    _timer?.cancel();
    final load = ++_loadId;
    try {
      final data = await fetchProviderUsage(
        widget.provider,
        widget.account,
        agentId: widget.agentId,
      );
      if (mounted && load == _loadId) setState(() => _data = data);
    } catch (_) {
      if (mounted &&
          load == _loadId &&
          (_data == null || _data?['state'] == 'checking')) {
        setState(() => _data = const {'state': 'unavailable'});
      }
    }
    if (mounted && load == _loadId) {
      // Another screen may have started the first read. Ask the server for its
      // cached result without waiting for the next regular refresh.
      _timer = Timer(
        _data?['state'] == 'checking'
            ? const Duration(seconds: 5)
            : const Duration(minutes: 5),
        _reload,
      );
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final data = _data;
    if (data == null || data['state'] == 'checking') {
      return const SizedBox.shrink();
    }
    if (!widget.ring) {
      return ProviderUsageDetails(data: data, backup: widget.backup);
    }
    return ProviderUsageRing(
      data: data,
      onTap: () => showLnSheet<void>(
        context,
        title: providerName(widget.provider),
        builder: (_) => SingleChildScrollView(
          child: ProviderUsageDetails(data: data, backup: widget.backup),
        ),
      ),
    );
  }
}
