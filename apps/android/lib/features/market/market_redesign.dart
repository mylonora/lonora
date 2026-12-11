// Lonora · Market, redesigned (preview: the السوق tab). Replaces the large title and the
// sideways tile strip at the top of MarketScreen._content (PATCHES §13):
//
//   حساب تجريبي ⌄                                    (avatar)   ← no «السوق» title: the bar says it
//   [ 🔍 ابحث في رموز الوسيط                                  ]
//   ┌ brand card ───────────────────────────────────────────┐
//   │ 👛 حساب تجريبي · المحاكاة                              │
//   │ 10,482.60 USD                                         │
//   │ الرصيد 10,000.00 · الربح +482.60                       │
//   │ الهامش 312.40 │ الهامش المتاح 10,170.20 │ …             │
//   └───────────────────────────────────────────────────────┘
//   [ الرسوم البيانية ] [ المراقبات ] [ التقويم الاقتصادي ]   ← three equal chips, no sideways scroll
//   الأسواق المتابَعة
//   ┌ XAUUSD ┐ ┌ EURUSD ┐                                    ← 2-column grid, no sideways scroll
//   └────────┘ └────────┘                                       (a sideways swipe moves between
//                                                                 the app's sections)
//
// Only the data MarketScreen already loads: account snapshot, quotes and the day's change. The
// preview's small price lines are illustration: this screen loads no candle history, so the
// tiles show no line (add one only once the screen loads candles).

import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../charts/sparkline.dart' show PriceSparkline;
import 'market_data.dart';
import 'market_kit.dart';

/// The account chip that takes the title's place at the top start (same tap as the old
/// trailing selector: _pickAccount).
class MarketAccountChip extends StatelessWidget {
  const MarketAccountChip({super.key, required this.label, this.onTap});

  final String label;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    return LnTappable(
      onTap: onTap,
      haptic: true,
      semanticLabel: '${context.t('mk_accountMenu')}: $label',
      excludeChildSemantics: true,
      child: Container(
        height: 48,
        alignment: AlignmentDirectional.centerStart,
        child: Container(
          height: 36,
          padding: const EdgeInsetsDirectional.only(start: 14, end: 10),
          decoration: ShapeDecoration(
            color: c.chromeCircle,
            shape: StadiumBorder(side: ln.chromeRim),
            shadows: ln.chromeShadow,
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Flexible(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 200),
                  child: Text(
                    label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    textDirection: readingDirection(label),
                    style: ln.text.captionStrong.copyWith(color: c.fg),
                  ),
                ),
              ),
              const SizedBox(width: 6),
              Icon(FIcons.chevronDown, size: 16, color: c.fgMuted),
            ],
          ),
        ),
      ),
    );
  }
}

/// The account at a glance: equity large, balance and open profit under it, then margin facts.
class MarketHeroCard extends StatelessWidget {
  const MarketHeroCard({
    super.key,
    required this.label,
    required this.simulation,
    this.snapshot,
    this.error,
    this.onTap,
  });

  final String label;
  final bool simulation;
  final AccountSnapshot? snapshot;
  final String? error;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    const white = LnPalette.inkWhite;
    final s = snapshot;
    final cur = s?.currency ?? '';
    final equity = s?.equity;
    final balance = s?.balance;
    final profit = s?.openProfit;
    final base = simulation ? c.brand : c.selection;
    final soft = white.withValues(alpha: 0.78);

    Widget fact(String key, double? v) => Expanded(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            context.t(key),
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: ln.text.small.copyWith(color: soft),
          ),
          const SizedBox(height: 2),
          Text(
            v == null ? '—' : money(v),
            maxLines: 1,
            textDirection: TextDirection.ltr,
            style: ln.text.footnoteStrong.copyWith(color: white),
          ),
        ],
      ),
    );

    return LnTappable(
      onTap: onTap,
      haptic: true,
      semanticLabel: [
        label,
        if (equity != null) '${context.t('mk_equity')} ${money(equity)} $cur',
      ].join('. '),
      excludeChildSemantics: true,
      child: Container(
        padding: const EdgeInsets.fromLTRB(18, 16, 18, 16),
        decoration: BoxDecoration(
          borderRadius: const BorderRadius.all(Radius.circular(LnRadius.card)),
          gradient: LinearGradient(
            begin: AlignmentDirectional.topStart,
            end: AlignmentDirectional.bottomEnd,
            colors: [base, Color.lerp(base, const Color(0xFF000000), 0.28)!],
          ),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(FIcons.wallet, size: 18, color: white),
                const SizedBox(width: 8),
                Flexible(
                  child: Text(
                    label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    textDirection: readingDirection(label),
                    style: ln.text.footnoteStrong.copyWith(color: white),
                  ),
                ),
                const SizedBox(width: 8),
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 2,
                  ),
                  decoration: BoxDecoration(
                    // Darkened, as ma:C0 asks: white on a lighter pill falls under 3:1.
                    color: const Color(0x40000000),
                    borderRadius: const BorderRadius.all(
                      Radius.circular(LnRadius.stadium),
                    ),
                  ),
                  child: Text(
                    context.t(simulation ? 'simulation' : 'brokerAccount'),
                    style: ln.text.small.copyWith(color: white),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 14),
            if (error != null)
              Text(error!, style: ln.text.caption.copyWith(color: white))
            else ...[
              Text.rich(
                TextSpan(
                  children: [
                    TextSpan(text: equity == null ? '—' : money(equity)),
                    if (cur.isNotEmpty)
                      TextSpan(
                        text: ' $cur',
                        style: ln.text.footnote.copyWith(color: soft),
                      ),
                  ],
                ),
                textDirection: TextDirection.ltr,
                style: ln.text.largeTitle.copyWith(
                  color: white,
                  fontSize: 30,
                  height: 1.15,
                  fontFeatures: const [FontFeature.tabularFigures()],
                ),
              ),
              const SizedBox(height: 4),
              Text(
                [
                  if (balance != null)
                    '${context.t('mk_balance')} ${ltr(money(balance))}',
                  if (profit != null)
                    '${context.t('mk_profit')} ${ltr(signedMoney(profit))}',
                ].join('  ·  '),
                // Solid white (ma:C0): the softer white is for the small labels only.
                style: ln.text.footnote.copyWith(color: white),
              ),
              const SizedBox(height: 14),
              Container(height: 1, color: white.withValues(alpha: 0.16)),
              const SizedBox(height: 12),
              Row(
                children: [
                  fact('mk_margin', s?.margin),
                  fact('mk_freeMargin', s?.freeMargin),
                  fact('mk_equity', equity),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// Three equal shortcuts under the card (charts, watches, calendar), in one row.
class MarketLinkRow extends StatelessWidget {
  const MarketLinkRow({super.key, required this.links});

  /// (label, icon, colour, onTap)
  final List<(String, IconData, Color, VoidCallback)> links;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    return Row(
      children: [
        for (final (i, l) in links.indexed) ...[
          if (i > 0) const SizedBox(width: 8),
          Expanded(
            child: LnTappable(
              onTap: l.$4,
              haptic: true,
              semanticLabel: l.$1,
              excludeChildSemantics: true,
              child: Container(
                height: 64,
                padding: const EdgeInsets.symmetric(horizontal: 8),
                decoration: BoxDecoration(
                  color: ln.opaque(c.fill2),
                  borderRadius: const BorderRadius.all(Radius.circular(18)),
                ),
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Icon(l.$2, size: 20, color: l.$3),
                    const SizedBox(height: 4),
                    Text(
                      l.$1,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: ln.text.small.copyWith(color: c.fg),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ],
      ],
    );
  }
}

/// The followed markets in two columns (no sideways scroll).
class MarketWatchGrid extends StatelessWidget {
  const MarketWatchGrid({
    super.key,
    required this.symbols,
    required this.quotes,
    required this.candles,
    required this.onOpen,
  });

  final List<String> symbols;
  final Map<String, MarketQuote> quotes;
  final Map<String, List<MarketCandle>> candles;
  final ValueChanged<String> onOpen;

  @override
  Widget build(BuildContext context) {
    final rows = <Widget>[];
    for (var i = 0; i < symbols.length; i += 2) {
      rows.add(
        Padding(
          padding: EdgeInsets.only(top: i == 0 ? 0 : 8),
          child: Row(
            children: [
              Expanded(child: _tile(context, symbols[i])),
              const SizedBox(width: 8),
              Expanded(
                child: i + 1 < symbols.length
                    ? _tile(context, symbols[i + 1])
                    : const SizedBox.shrink(),
              ),
            ],
          ),
        ),
      );
    }
    return Column(children: rows);
  }

  Widget _tile(BuildContext context, String s) {
    final ln = context.ln;
    final c = ln.colors;
    final q = quotes[s];
    final closes = candles[s] ?? const <MarketCandle>[];
    final ch = closeChange(closes);
    final up = ch != null && ch >= 0;
    final tone = ch == null ? c.fgMuted : (up ? c.positiveText : c.negative);
    return LnTappable(
      onTap: () => onOpen(s),
      haptic: true,
      semanticLabel: [
        s,
        if (q != null) '${context.t('bid')} ${q.bid}',
        if (ch != null) '${context.t('mk_dayChange')} ${signedPercent(ch)}',
      ].join('. '),
      excludeChildSemantics: true,
      child: Container(
        padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
        decoration: BoxDecoration(
          color: c.agentBubble,
          borderRadius: const BorderRadius.all(Radius.circular(18)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              textDirection: TextDirection.ltr,
              children: [
                Expanded(
                  child: Text(
                    s,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    textDirection: TextDirection.ltr,
                    style: ln.text.captionStrong.copyWith(color: c.fg),
                  ),
                ),
                if (ch != null)
                  Flexible(
                    child: Container(
                      decoration: BoxDecoration(
                        color: tone.withValues(alpha: 0.12),
                        borderRadius: BorderRadius.circular(6),
                      ),
                      padding: const EdgeInsets.symmetric(horizontal: 6),
                      child: Text(
                        signedPercent(ch),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        textDirection: TextDirection.ltr,
                        style: ln.text.footnoteStrong.copyWith(color: tone),
                      ),
                    ),
                  ),
              ],
            ),
            const SizedBox(height: 2),
            Align(
              alignment: Alignment.centerLeft,
              child: Text(
                q == null ? '—' : marketNumber(q.bid),
                maxLines: 1,
                textDirection: TextDirection.ltr,
                style: ln.text.headline.copyWith(
                  color: c.fg,
                  fontFeatures: const [FontFeature.tabularFigures()],
                ),
              ),
            ),
            const SizedBox(height: 4),
            PriceSparkline(candles: closes, height: 30, shadeUnder: false),
          ],
        ),
      ),
    );
  }
}
