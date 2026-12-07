// Lonora · the Market desk (preview: السوق, under «الصفقات»). PATCHES §17.
//
// Pending orders, opportunities, watches and the economic calendar used to be four lists stacked
// one under the other. They now share one card:
//
//   [ الأوامر ٢ | الفرص ٢ | المراقبات ٢ | التقويم ]      ← a segmented bar; its pill follows the card
//   ┌──────────────────────────────────────────────┐
//   │ XAUUSD  بيع محدد 0.20               2,410.00 │      ← one page at a time; drag it sideways
//   │ ▓▓▓▓▓▓▓▓▓▓▓▓░░░░  سعر الأمر   على بُعد 0.57% │        or tap a name on the bar
//   │ EURUSD  شراء محدد 0.80                1.0820 │
//   └──────────────────────────────────────────────┘
//
// One progress (0 … pages − 1) drives everything: the pages slide, the one leaving shrinks to
// 96 % and fades to 55 %, the bar's pill rides between names, and the card's height glides
// between the pages' own heights, so a short page never leaves a hole and nothing piles up.
//
// The drag belongs to the desk only while there is a page to go to. At the first page a drag
// toward the previous page, and at the last page a drag toward the next, is refused here, so
// TabSlideStack's section swipe takes it (the same finger moves to Tasks or to Profile).
//
// Taps are the app's own (MarketScreen): an order opens _orderMenu, a watch opens _watchMenu,
// an opportunity opens its conversation, «عرض الكل» opens _showCalendar. Only data the screen
// already loads: the «على بُعد» line and bar need the symbol's quote and the order's price or the
// watch's level; without either, the row shows neither.
//
// Not compiled here: build it and run the app before relying on it.

import 'dart:math' as math;

import 'package:flutter/gestures.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/scheduler.dart';
import 'package:flutter/services.dart' show HapticFeedback;
import 'package:flutter/widgets.dart';

import '../../design/design.dart';
import '../../l10n/l10n.dart';
import 'market_data.dart';
import 'market_kit.dart';

/// One page of the desk: its name on the bar, the count beside it (0 hides it) and its body.
@immutable
class MarketDeskPage {
  const MarketDeskPage({
    required this.label,
    required this.child,
    this.count = 0,
  });

  final String label;
  final int count;
  final Widget child;
}

/// Lets the screen's shortcuts («المراقبات», «التقويم الاقتصادي») turn the desk to a page.
class MarketDeskController extends ChangeNotifier {
  int? _wanted;

  /// Turns the desk to [page] (the screen scrolls the desk into view itself).
  void show(int page) {
    _wanted = page;
    notifyListeners();
  }
}

class MarketDesk extends StatefulWidget {
  const MarketDesk({super.key, required this.pages, this.controller});

  final List<MarketDeskPage> pages;
  final MarketDeskController? controller;

  static const duration = Duration(milliseconds: 320);
  static const flingDuration = Duration(milliseconds: 240);
  static const curve = Curves.easeOutCubic;

  /// dp/s above which a release goes on to the next page whatever the distance.
  static const flingVelocity = 350.0;

  @override
  State<MarketDesk> createState() => _MarketDeskState();
}

class _MarketDeskState extends State<MarketDesk>
    with SingleTickerProviderStateMixin {
  // The progress, in pages. Unbounded so a pull past an end can lean a little.
  late final AnimationController _f = AnimationController.unbounded(vsync: this)
    ..addListener(_onProgress);
  late List<double> _heights = List.filled(widget.pages.length, 0);
  double _width = 1;
  double _from = 0;
  double _drag = 0;
  int _page = 0;

  int get _last => widget.pages.length - 1;
  bool get _rtl => Directionality.of(context) == TextDirection.rtl;

  @override
  void initState() {
    super.initState();
    widget.controller?.addListener(_onController);
  }

  @override
  void didUpdateWidget(MarketDesk old) {
    super.didUpdateWidget(old);
    if (old.controller != widget.controller) {
      old.controller?.removeListener(_onController);
      widget.controller?.addListener(_onController);
    }
    if (_heights.length != widget.pages.length) {
      _heights = List.filled(widget.pages.length, 0);
      if (_f.value > _last) _f.value = _last.toDouble();
    }
  }

  @override
  void dispose() {
    widget.controller?.removeListener(_onController);
    _f.dispose();
    super.dispose();
  }

  void _onController() {
    final p = widget.controller?._wanted;
    if (p != null) _go(p.clamp(0, _last));
  }

  void _onProgress() {
    final n = _f.value.clamp(0.0, _last.toDouble()).round();
    if (n != _page) {
      _page = n;
      HapticFeedback.selectionClick();
    }
    setState(() {});
  }

  void _go(int page, {Duration? duration}) {
    _f.animateTo(
      page.toDouble(),
      duration: MediaQuery.disableAnimationsOf(context)
          ? Duration.zero
          : duration ?? MarketDesk.duration,
      curve: MarketDesk.curve,
    );
  }

  // ── the drag ──

  /// The finger's way toward the next page: left in LTR, right in RTL.
  bool _towardNext(double dx) => _rtl ? dx > 0 : dx < 0;

  /// Whether the desk takes a drag that started moving by [dx]; otherwise the section swipe does.
  bool _wants(double dx) => _towardNext(dx) ? _page < _last : _page > 0;

  void _onStart(DragStartDetails d) {
    _f.stop();
    _from = _f.value;
    _drag = 0;
  }

  void _onUpdate(DragUpdateDetails d) {
    _drag += d.primaryDelta ?? 0;
    var f = _from + (_rtl ? 1 : -1) * _drag / _width;
    // Past an end it leans a little and no further.
    if (f < 0) f = -math.min(0.12, -f * 0.3);
    if (f > _last) f = _last + math.min(0.12, (f - _last) * 0.3);
    _f.value = f;
  }

  void _onEnd(DragEndDetails d) {
    final v =
        (d.primaryVelocity ?? 0) * (_rtl ? 1 : -1); // + toward the next page
    final moved = _f.value - _from;
    var to = _f.value.clamp(0.0, _last.toDouble()).round();
    final fling = v.abs() > MarketDesk.flingVelocity && v.sign == moved.sign;
    if (fling) to = (_from.round() + v.sign.toInt()).clamp(0, _last);
    _go(to, duration: fling ? MarketDesk.flingDuration : null);
  }

  // ── layout ──

  double get _height {
    final f = _f.value.clamp(0.0, _last.toDouble());
    final a = f.floor(), b = math.min(_last, a + 1);
    return _heights[a] + (_heights[b] - _heights[a]) * (f - a);
  }

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final f = _f.value;
    // The next page sits toward the reading end: to the left in RTL, to the right in LTR.
    final toEnd = _rtl ? -1.0 : 1.0;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _DeskBar(
          pages: widget.pages,
          progress: f.clamp(0.0, _last.toDouble()),
          selected: _page,
          onTap: _go,
        ),
        const SizedBox(height: 10),
        LayoutBuilder(
          builder: (context, box) {
            _width = math.max(1, box.maxWidth);
            return RawGestureDetector(
              gestures: {
                _DeskDrag: GestureRecognizerFactoryWithHandlers<_DeskDrag>(
                  () => _DeskDrag(wants: _wants, debugOwner: this),
                  (r) => r
                    ..dragStartBehavior = DragStartBehavior.start
                    ..onStart = _onStart
                    ..onUpdate = _onUpdate
                    ..onEnd = _onEnd
                    ..onCancel = () => _go(_page),
                ),
              },
              child: ClipRect(
                child: SizedBox(
                  height: _height,
                  child: Stack(
                    clipBehavior: Clip.none,
                    children: [
                      for (var i = 0; i < widget.pages.length; i++)
                        () {
                          final d = (i - f).abs().clamp(0.0, 1.0);
                          final near = (i - f).abs() < 1;
                          return PositionedDirectional(
                            top: 0,
                            start: 0,
                            width: _width,
                            child: Offstage(
                              offstage: !near && _heights[i] > 0,
                              child: Transform.translate(
                                // Page i sits (i − f) widths toward the reading end.
                                offset: Offset(toEnd * (i - f) * _width, 0),
                                child: Transform.scale(
                                  scale: 1 - 0.04 * d,
                                  alignment: Alignment.topCenter,
                                  child: Opacity(
                                    opacity: 1 - 0.45 * d,
                                    child: IgnorePointer(
                                      ignoring: i != _page,
                                      child: _Measure(
                                        onHeight: (h) {
                                          if (_heights[i] == h) return;
                                          SchedulerBinding.instance
                                              .addPostFrameCallback((_) {
                                                if (mounted) {
                                                  setState(
                                                    () => _heights[i] = h,
                                                  );
                                                }
                                              });
                                        },
                                        child: _PageCard(
                                          color: c.agentBubble,
                                          child: widget.pages[i].child,
                                        ),
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                            ),
                          );
                        }(),
                    ],
                  ),
                ),
              ),
            );
          },
        ),
      ],
    );
  }
}

/// A horizontal drag that only enters the arena when the desk has a page that way; otherwise it
/// steps aside at once and TabSlideStack's section swipe wins.
class _DeskDrag extends HorizontalDragGestureRecognizer {
  _DeskDrag({required this.wants, super.debugOwner});

  final bool Function(double dx) wants;
  final Map<int, Offset> _start = {};

  @override
  void addAllowedPointer(PointerDownEvent event) {
    _start[event.pointer] = event.position;
    super.addAllowedPointer(event);
  }

  @override
  void handleEvent(PointerEvent event) {
    final s = _start[event.pointer];
    if (s != null && event is PointerMoveEvent) {
      final d = event.position - s;
      final slop = computeHitSlop(event.kind, gestureSettings);
      if (d.dx.abs() > slop && d.dx.abs() > d.dy.abs() && !wants(d.dx)) {
        _start.remove(event.pointer);
        resolvePointer(event.pointer, GestureDisposition.rejected);
        stopTrackingPointer(event.pointer);
        return;
      }
    }
    if (event is PointerUpEvent || event is PointerCancelEvent) {
      _start.remove(event.pointer);
    }
    super.handleEvent(event);
  }
}

/// Reports its child's laid-out height.
class _Measure extends SingleChildRenderObjectWidget {
  const _Measure({required this.onHeight, super.child});

  final ValueChanged<double> onHeight;

  @override
  RenderObject createRenderObject(BuildContext context) =>
      _RenderMeasure(onHeight);

  @override
  void updateRenderObject(BuildContext context, _RenderMeasure r) =>
      r.onHeight = onHeight;
}

class _RenderMeasure extends RenderProxyBox {
  _RenderMeasure(this.onHeight);

  ValueChanged<double> onHeight;

  @override
  void performLayout() {
    super.performLayout();
    onHeight(size.height);
  }
}

class _PageCard extends StatelessWidget {
  const _PageCard({required this.color, required this.child});

  final Color color;
  final Widget child;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: ShapeDecoration(
      color: color,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(22)),
    ),
    child: Padding(padding: const EdgeInsets.all(6), child: child),
  );
}

/// The segmented bar: the track, a pill that rides with the progress, and the four names.
class _DeskBar extends StatelessWidget {
  const _DeskBar({
    required this.pages,
    required this.progress,
    required this.selected,
    required this.onTap,
  });

  final List<MarketDeskPage> pages;
  final double progress;
  final int selected;
  final ValueChanged<int> onTap;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final lang = context.l10n.lang;
    return Container(
      height: 40,
      padding: const EdgeInsets.all(3),
      decoration: ShapeDecoration(color: c.fill2, shape: const StadiumBorder()),
      child: LayoutBuilder(
        builder: (context, box) {
          final w = box.maxWidth / pages.length;
          return Stack(
            children: [
              PositionedDirectional(
                start: progress * w,
                top: 0,
                bottom: 0,
                width: w,
                child: DecoratedBox(
                  decoration: ShapeDecoration(
                    color: c.segmentedSelected,
                    shape: const StadiumBorder(),
                    shadows: const [
                      BoxShadow(
                        color: Color(0x1F000000),
                        blurRadius: 3,
                        offset: Offset(0, 1),
                      ),
                    ],
                  ),
                ),
              ),
              Row(
                children: [
                  for (final (i, p) in pages.indexed)
                    Expanded(
                      child: LnTappable(
                        onTap: () => onTap(i),
                        haptic: true,
                        selected: i == selected,
                        semanticLabel: p.count > 0
                            ? '${p.label} ${p.count}'
                            : p.label,
                        excludeChildSemantics: true,
                        child: Center(
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Flexible(
                                child: Text(
                                  p.label,
                                  maxLines: 1,
                                  overflow: TextOverflow.fade,
                                  softWrap: false,
                                  style: ln.text.footnoteStrong.copyWith(
                                    color: i == selected ? c.fg : c.fgMuted,
                                  ),
                                ),
                              ),
                              if (p.count > 0) ...[
                                const SizedBox(width: 5),
                                _Count(dateDigits('${p.count}', lang)),
                              ],
                            ],
                          ),
                        ),
                      ),
                    ),
                ],
              ),
            ],
          );
        },
      ),
    );
  }
}

class _Count extends StatelessWidget {
  const _Count(this.text);

  final String text;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    return Container(
      constraints: const BoxConstraints(minWidth: 16),
      height: 16,
      padding: const EdgeInsets.symmetric(horizontal: 4),
      alignment: Alignment.center,
      decoration: ShapeDecoration(
        color: c.fg.withValues(alpha: 0.08),
        shape: const StadiumBorder(),
      ),
      child: Text(text, style: ln.text.small.copyWith(color: c.fgMuted)),
    );
  }
}

// ── what the pages hold ──

/// How far, in %, the quote's mid price is from [target] (an order's price or a watch's level).
/// Null when either is missing or unreadable: the row then shows neither the line nor the bar.
double? awayPercent(String? target, MarketQuote? quote) {
  double? n(String? s) =>
      s == null ? null : double.tryParse(s.replaceAll(',', '').trim());
  final t = n(target), bid = n(quote?.bid), ask = n(quote?.ask);
  if (t == null || bid == null || ask == null) return null;
  final mid = (bid + ask) / 2;
  if (mid <= 0) return null;
  return (mid - t).abs() / mid * 100;
}

/// The bar's fill: how close the price is, on a 2 % scale (at 2 % or more it keeps a sliver).
double closeness(double away) => math.max(0.06, 1 - math.min(away, 2) / 2);

/// A thin bar in [color] filled to [value] (0 … 1), from the reading start.
class DeskBar extends StatelessWidget {
  const DeskBar({super.key, required this.value, required this.color});

  final double value;
  final Color color;

  @override
  Widget build(BuildContext context) {
    final c = context.ln.colors;
    return ClipRRect(
      borderRadius: BorderRadius.circular(3),
      child: SizedBox(
        height: 6,
        child: Stack(
          children: [
            Positioned.fill(
              child: ColoredBox(color: c.fg.withValues(alpha: 0.08)),
            ),
            FractionallySizedBox(
              alignment: AlignmentDirectional.centerStart,
              widthFactor: value.clamp(0.0, 1.0),
              heightFactor: 1,
              child: DecoratedBox(
                decoration: BoxDecoration(
                  color: color,
                  borderRadius: BorderRadius.circular(3),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// A row on the desk: padding, a hairline above every row but the first, and the tap.
class DeskRow extends StatelessWidget {
  const DeskRow({
    super.key,
    required this.first,
    required this.child,
    this.onTap,
    this.semanticLabel,
  });

  final bool first;
  final Widget child;
  final VoidCallback? onTap;
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final c = context.ln.colors;
    return LnTappable(
      onTap: onTap,
      semanticLabel: semanticLabel,
      child: DecoratedBox(
        decoration: BoxDecoration(
          border: first
              ? null
              : BorderDirectional(top: BorderSide(color: c.border)),
        ),
        child: Padding(
          padding: const EdgeInsetsDirectional.fromSTEB(12, 12, 12, 11),
          child: child,
        ),
      ),
    );
  }
}

/// «على بُعد 0.57%», or nothing.
String? awayText(BuildContext context, double? away) => away == null
    ? null
    : context
          .t('mk_away')
          .replaceAll('{p}', ltr('${away.toStringAsFixed(2)}%'));

/// A pending order: symbol, its kind in its side's colour, volume, the order's price; under it
/// how close the price is.
class DeskOrderRow extends StatelessWidget {
  const DeskOrderRow({
    super.key,
    required this.first,
    required this.order,
    required this.kind,
    this.away,
    this.outcome,
    this.onTap,
  });

  final bool first;
  final MarketOrder order;

  /// «بيع محدد», «شراء إيقاف»… (tradeActionText).
  final String kind;
  final double? away;

  /// A held cancel's result line (outcomeLine), when there is one.
  final String? outcome;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final tone = order.isSell ? c.negative : c.positive;
    final far = awayText(context, away);
    return DeskRow(
      first: first,
      onTap: onTap,
      semanticLabel: '${order.symbol} $kind ${order.volume}',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Text(
                ltr(order.symbol),
                style: ln.text.footnoteStrong.copyWith(color: c.fg),
              ),
              const SizedBox(width: 8),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 7),
                decoration: ShapeDecoration(
                  color: tone.withValues(alpha: 0.13),
                  shape: const StadiumBorder(),
                ),
                child: Text(kind, style: ln.text.small.copyWith(color: tone)),
              ),
              const SizedBox(width: 8),
              // The volume gives way on a narrow screen; the price keeps the end.
              Expanded(
                child: Text(
                  ltr(order.volume),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: ln.text.footnote.copyWith(color: c.fgMuted),
                ),
              ),
              Text(
                ltr(marketNumber(order.price)),
                style: ln.text.footnoteStrong.copyWith(color: c.fg),
              ),
            ],
          ),
          if (away != null) ...[
            const SizedBox(height: 8),
            DeskBar(value: closeness(away!), color: tone),
          ],
          const SizedBox(height: 8),
          Row(
            children: [
              Text(
                context.t('orderPrice'),
                style: ln.text.footnote.copyWith(color: c.fgMuted),
              ),
              const Spacer(),
              if (far != null)
                Text(far, style: ln.text.footnote.copyWith(color: c.fgMuted)),
            ],
          ),
          if (outcome != null) ...[
            const SizedBox(height: 4),
            Text(outcome!, style: ln.text.footnote.copyWith(color: c.fgMuted)),
          ],
        ],
      ),
    );
  }
}

/// Opportunities two to a row: symbol and timeframe, the status with its dot (green when
/// confirmed, the brand colour while forming, breathing), the agent's face and name.
class DeskOpportunityGrid extends StatelessWidget {
  const DeskOpportunityGrid({super.key, required this.tiles});

  final List<Widget> tiles;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final w = (box.maxWidth - 6) / 2;
      return Wrap(
        spacing: 6,
        runSpacing: 6,
        children: [for (final t in tiles) SizedBox(width: w, child: t)],
      );
    },
  );
}

class DeskOpportunityTile extends StatelessWidget {
  const DeskOpportunityTile({
    super.key,
    required this.opportunity,
    required this.status,
    this.agentFace,
    this.agentName = '',
    this.onTap,
  });

  final Opportunity opportunity;

  /// «مؤكدة», «قيد التكوّن», «ضعفت» (mk_opp_{status}).
  final String status;
  final Widget? agentFace;
  final String agentName;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final o = opportunity;
    final dot = o.status == 'confirmed'
        ? c.positive
        : o.status == 'degraded'
        ? c.warning
        : c.brand;
    return LnTappable(
      onTap: onTap,
      semanticLabel: '${o.symbol} ${o.timeframe} $status',
      excludeChildSemantics: true,
      child: Container(
        padding: const EdgeInsets.all(12),
        decoration: ShapeDecoration(
          color: c.fg.withValues(alpha: 0.03),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
          ),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              textDirection: TextDirection.ltr,
              children: [
                Text(
                  o.symbol,
                  style: ln.text.footnoteStrong.copyWith(color: c.fg),
                ),
                const Spacer(),
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 6,
                    vertical: 1,
                  ),
                  decoration: BoxDecoration(
                    color: c.fg.withValues(alpha: 0.08),
                    borderRadius: BorderRadius.circular(6),
                  ),
                  child: Text(
                    o.timeframe,
                    style: ln.text.small.copyWith(color: c.fgMuted),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Row(
              children: [
                _Dot(color: dot, breathe: o.status == 'forming'),
                const SizedBox(width: 6),
                Flexible(
                  child: Text(
                    status,
                    style: ln.text.footnote.copyWith(color: c.fg),
                  ),
                ),
              ],
            ),
            if (agentName.isNotEmpty) ...[
              const SizedBox(height: 10),
              Row(
                children: [
                  if (agentFace != null) ...[
                    SizedBox.square(dimension: 18, child: agentFace),
                    const SizedBox(width: 5),
                  ],
                  Flexible(
                    child: Text(
                      isolate(agentName),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: ln.text.small.copyWith(color: c.fgMuted),
                    ),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _Dot extends StatefulWidget {
  const _Dot({required this.color, this.breathe = false});

  final Color color;
  final bool breathe;

  @override
  State<_Dot> createState() => _DotState();
}

class _DotState extends State<_Dot> with SingleTickerProviderStateMixin {
  late final AnimationController _a = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 1600),
  );

  @override
  void initState() {
    super.initState();
    _sync();
  }

  @override
  void didUpdateWidget(_Dot old) {
    super.didUpdateWidget(old);
    _sync();
  }

  void _sync() {
    if (widget.breathe && !_a.isAnimating) {
      _a.repeat(reverse: true);
    } else if (!widget.breathe) {
      _a
        ..stop()
        ..value = 0;
    }
  }

  @override
  void dispose() {
    _a.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: _a,
    builder: (_, _) => Container(
      width: 8,
      height: 8,
      decoration: BoxDecoration(
        color: widget.color.withValues(alpha: 1 - 0.5 * _a.value),
        shape: BoxShape.circle,
      ),
    ),
  );
}

/// A watch: its condition, how close the price is to its level, its agent, and how long it runs
/// (or «متوقف مؤقتًا», greyed).
class DeskWatchRow extends StatelessWidget {
  const DeskWatchRow({
    super.key,
    required this.first,
    required this.condition,
    required this.paused,
    this.until = '',
    this.away,
    this.agentFace,
    this.agentName = '',
    this.onTap,
  });

  final bool first;

  /// watchCondition(w.summary, lang).
  final String condition;
  final bool paused;

  /// watchUntil(w.summary, lang, now).
  final String until;
  final double? away;
  final Widget? agentFace;
  final String agentName;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final far = paused ? context.t('live_paused') : awayText(context, away);
    return DeskRow(
      first: first,
      onTap: onTap,
      semanticLabel: condition,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            condition,
            style: ln.text.body.copyWith(color: paused ? c.fgMuted : c.fg),
          ),
          if (away != null) ...[
            const SizedBox(height: 8),
            DeskBar(
              value: closeness(away!),
              color: paused ? c.fgSubtle : c.attention,
            ),
          ],
          const SizedBox(height: 8),
          Row(
            children: [
              if (agentFace != null) ...[
                SizedBox.square(dimension: 18, child: agentFace),
                const SizedBox(width: 5),
              ],
              if (agentName.isNotEmpty)
                Flexible(
                  child: Text(
                    isolate(agentName),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: ln.text.footnote.copyWith(color: c.fgMuted),
                  ),
                ),
              const Spacer(),
              Text(
                [?far, if (until.isNotEmpty) until].join(dotSeparator),
                style: ln.text.footnote.copyWith(color: c.fgMuted),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// The calendar page: «الحدث التالي» (with «عرض الكل» when there are more), the next event
/// large, then the following three as CalendarRow-like lines.
class DeskCalendar extends StatelessWidget {
  const DeskCalendar({
    super.key,
    required this.events,
    required this.timeOf,
    this.onShowAll,
  });

  /// From _upcoming(): the next first.
  final List<CalendarEvent> events;
  final String Function(CalendarEvent) timeOf;

  /// _showCalendar, when the full list is longer than what shows here.
  final VoidCallback? onShowAll;

  static Color impactColor(LnPalette c, String impact) {
    final i = impact.toLowerCase();
    return i.startsWith('high')
        ? c.negative
        : i.startsWith('med')
        ? c.warning
        : c.fgSubtle;
  }

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final next = events.first;
    final value = next.actual ?? next.forecast;
    final rtl = Directionality.of(context) == TextDirection.rtl;
    Widget dot(CalendarEvent e) => Container(
      width: 8,
      height: 8,
      decoration: BoxDecoration(
        color: impactColor(c, e.impact),
        shape: BoxShape.circle,
      ),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsetsDirectional.fromSTEB(12, 8, 10, 4),
          child: Row(
            children: [
              Text(
                context.t('mk_nextEvent'),
                style: ln.text.footnote.copyWith(color: c.fgMuted),
              ),
              const Spacer(),
              if (onShowAll != null)
                LnTappable(
                  onTap: onShowAll,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 4,
                      vertical: 2,
                    ),
                    child: Text(
                      context.t('mk_showAll'),
                      style: ln.text.footnote.copyWith(color: c.brand),
                    ),
                  ),
                ),
            ],
          ),
        ),
        Container(
          margin: const EdgeInsets.fromLTRB(6, 4, 6, 6),
          padding: const EdgeInsets.all(12),
          decoration: ShapeDecoration(
            color: c.fg.withValues(alpha: 0.03),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(16),
            ),
          ),
          child: Row(
            children: [
              Text(
                timeOf(next),
                textDirection: TextDirection.ltr,
                style: ln.text.title.copyWith(color: c.fg),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        dot(next),
                        const SizedBox(width: 6),
                        Text(
                          next.currency,
                          textDirection: TextDirection.ltr,
                          style: ln.text.footnoteStrong.copyWith(color: c.fg),
                        ),
                        const SizedBox(width: 6),
                        Expanded(
                          child: Text(
                            next.name,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            textDirection: readingDirection(next.name),
                            // Beside the currency in both directions (as CalendarRow).
                            textAlign: rtl ? TextAlign.right : TextAlign.left,
                            style: ln.text.body.copyWith(color: c.fg),
                          ),
                        ),
                      ],
                    ),
                    // The actual once it is out, else «المتوقع» and the forecast.
                    if (value != null)
                      Text(
                        next.actual != null
                            ? ltr(value)
                            : '${context.t('mk_expected')} ${ltr(value)}',
                        style: ln.text.footnote.copyWith(color: c.fgMuted),
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
        for (final e in events.skip(1).take(3))
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
            child: Row(
              children: [
                dot(e),
                const SizedBox(width: 10),
                // At least the design's 44 dp, wider when the time carries its date.
                ConstrainedBox(
                  constraints: const BoxConstraints(minWidth: 44),
                  child: Text(
                    timeOf(e),
                    maxLines: 1,
                    textDirection: TextDirection.ltr,
                    style: ln.text.footnote.copyWith(color: c.fgMuted),
                  ),
                ),
                const SizedBox(width: 8),
                Text(
                  e.currency,
                  textDirection: TextDirection.ltr,
                  style: ln.text.footnoteStrong.copyWith(color: c.fg),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    e.name,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    textDirection: readingDirection(e.name),
                    // Beside the currency in both directions (as CalendarRow).
                    textAlign: rtl ? TextAlign.right : TextAlign.left,
                    style: ln.text.caption.copyWith(color: c.fg),
                  ),
                ),
                const SizedBox(width: 8),
                Text(
                  ltr(e.actual ?? e.forecast ?? '—'),
                  style: ln.text.footnote.copyWith(color: c.fgMuted),
                ),
              ],
            ),
          ),
      ],
    );
  }
}
