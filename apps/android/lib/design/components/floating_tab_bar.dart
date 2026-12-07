// Lonora · bottom bar with labels — full replacement for design/components/floating_tab_bar.dart.
// Changes: a small label under each icon, the highlight is as wide as its tab with a thin
// outline, unselected tabs use fgMuted, the badge sits 1 dp higher. No size change on select.
// Press the bar and drag: the highlight rides under the finger (leaning toward the nearest tab,
// a tick as it crosses one) and the tab changes on release. With a [TabTrack], the highlight
// follows the pages while they are swiped (app/tab_slide.dart).

import 'dart:math' as math;
import 'dart:ui' show ImageFilter, lerpDouble;

import 'package:flutter/material.dart' show MaterialLocalizations;
import 'package:flutter/services.dart' show HapticFeedback;
import 'package:flutter/widgets.dart';

import '../theme.dart';
import '../tokens.dart';
import 'badges.dart';
import 'tappable.dart';

/// Where the bar's highlight sits, in tabs (0 = the first). The page pager drives it on every
/// frame of a move, so the highlight and the pages land together; [dragging] is true while a
/// finger moves the pages, and the tab nearest the highlight brightens meanwhile.
class TabTrack extends ChangeNotifier {
  TabTrack([double position = 0]) : _position = position;

  /// The one the home shell's bar and pager share.
  static final TabTrack main = TabTrack();

  double _position;
  bool _dragging = false;

  double get position => _position;
  bool get dragging => _dragging;

  void set(double position, {bool dragging = false}) {
    if (position == _position && dragging == _dragging) return;
    _position = position;
    _dragging = dragging;
    notifyListeners();
  }

  /// Sets the position without telling anyone (before the bar is first built).
  void reset(double position) {
    _position = position;
    _dragging = false;
  }

  /// A bar drag lets go at [position]: the pager's slide starts the highlight from there.
  void handOff(double position) => set(position);
}

/// One destination of the [FloatingTabBar].
@immutable
class LnTabItem {
  const LnTabItem({
    required this.icon,
    required this.label,
    this.selectedIcon,
    this.badgeCount,
    this.showDot = false,
  });

  /// Outline icon (unselected).
  final Widget icon;

  /// Filled icon shown while selected; falls back to [icon].
  final Widget? selectedIcon;

  /// The tab's name, drawn small under its icon and read by accessibility.
  final String label;

  /// Unread count shown as a pill at the icon's top-end corner.
  final int? badgeCount;

  /// Shows a dot instead of a count.
  final bool showDot;
}

/// Floating navigation: a 62 dp stadium whose 54 dp tabs each show an icon with its name under it
/// in small type, and a sliding highlight exactly as wide as its tab: a lighter stadium with a thin
/// outline. The chosen tab only brightens (filled icon, stronger label); nothing grows. A detached
/// Ø62 action circle sits 8 dp away (in Lonora: the owner's profile). Gutters are 21 dp;
/// the bottom offset is at least 12 dp. Mirrors in RTL. In dark both shapes are the opaque bar
/// surface without a rim; light keeps the hairline.
///
/// Place it at the bottom of a [Stack] (it applies its own gutters and bottom offset) and pad scrolling
/// content by [FloatingTabBar.totalHeight].
class FloatingTabBar extends StatelessWidget {
  const FloatingTabBar({
    super.key,
    required this.items,
    required this.selectedIndex,
    required this.onSelect,
    this.actionIcon,
    this.actionLabel,
    this.onAction,
    this.actionDot = false,
    this.actionSelected = false,
    this.actionSelectedIcon,
    this.track,
  }) : assert(items.length >= 2);

  /// When given, the highlight sits where the track says (the pager moves it); otherwise it
  /// animates to [selectedIndex] by itself.
  final TabTrack? track;

  final List<LnTabItem> items;
  final int selectedIndex;
  final ValueChanged<int> onSelect;

  /// Icon of the detached action circle (e.g. invite). No circle when null.
  final Widget? actionIcon;
  final String? actionLabel;
  final VoidCallback? onAction;
  final bool actionDot;

  /// Treats the action circle as a selected destination: highlighted inner disc and [actionSelectedIcon].
  /// Pass a [selectedIndex] outside `items` (e.g. -1) so no tab shows the indicator meanwhile.
  final bool actionSelected;

  /// Filled icon shown while [actionSelected]; falls back to [actionIcon].
  final Widget? actionSelectedIcon;

  /// Distance between the bar's bottom edge and the screen's bottom edge: the system navigation inset,
  /// at least 12 dp (`SafeArea.minimum`).
  static double bottomOffset(BuildContext context) =>
      math.max(LnSpace.chromeBottom, MediaQuery.viewPaddingOf(context).bottom);

  /// Vertical space the bar covers from the bottom of the screen, including its offset.
  static double totalHeight(BuildContext context) =>
      LnSize.tabBarHeight + bottomOffset(context);

  /// Vertical space the floating chrome occupies from the screen bottom: bar height plus its bottom
  /// offset, which already accounts for the bottom view padding (see [bottomOffset]). Pad scroll content
  /// by this and place the composer [LnSpace.composerToBar] above it.
  static double occupiedHeight(BuildContext context) => totalHeight(context);

  @override
  Widget build(BuildContext context) {
    final hasAction = actionIcon != null;
    return Padding(
      padding: EdgeInsetsDirectional.fromSTEB(
        LnSpace.tabBarGutter,
        0,
        LnSpace.tabBarGutter,
        bottomOffset(context),
      ),
      child: SizedBox(
        height: LnSize.tabBarHeight,
        child: Row(
          spacing: LnSpace.tabBarSpacing,
          children: [
            Expanded(
              child: _Bar(
                items: items,
                selectedIndex: selectedIndex,
                onSelect: onSelect,
                track: track,
              ),
            ),
            if (hasAction)
              _ActionCircle(
                icon: actionIcon!,
                selectedIcon: actionSelectedIcon,
                selected: actionSelected,
                label: actionLabel ?? '',
                onTap: onAction,
                dot: actionDot,
              ),
          ],
        ),
      ),
    );
  }
}

/// Shared material of the bar and the action circle: bar surface, hairline (light only), chrome
/// shadow. A backdrop blur is added only when the surface is translucent.
class _Glass extends StatelessWidget {
  const _Glass({required this.child, this.circle = false});

  final Widget child;
  final bool circle;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final shape = circle ? const CircleBorder() : const StadiumBorder();
    final surface = ln.colors.barSurface;
    final side = ln.isDark
        ? BorderSide.none
        : BorderSide(color: ln.colors.border);
    Widget body = DecoratedBox(
      decoration: ShapeDecoration(
        color: surface,
        shape: circle ? CircleBorder(side: side) : StadiumBorder(side: side),
      ),
      child: child,
    );
    if (surface.a < 1) {
      body = ClipPath(
        clipper: ShapeBorderClipper(shape: shape),
        child: BackdropFilter(
          filter: ImageFilter.blur(sigmaX: 16, sigmaY: 16),
          child: body,
        ),
      );
    }
    return DecoratedBox(
      decoration: ShapeDecoration(shape: shape, shadows: ln.chromeShadow),
      child: body,
    );
  }
}

class _Bar extends StatefulWidget {
  const _Bar({
    required this.items,
    required this.selectedIndex,
    required this.onSelect,
    this.track,
  });

  final List<LnTabItem> items;
  final int selectedIndex;
  final ValueChanged<int> onSelect;
  final TabTrack? track;

  @override
  State<_Bar> createState() => _BarState();
}

class _BarState extends State<_Bar> with SingleTickerProviderStateMixin {
  /// Where the finger holds the highlight, in tabs, while the bar is dragged.
  double? _drag;
  int _near = 0;

  /// Let go over the tab it started on: the highlight springs back onto it.
  late final AnimationController _settle = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 240),
  );
  double _settleFrom = 0;
  int _settleTo = 0;

  /// A small overshoot as the highlight lands back.
  static const _land = Cubic(0.3, 1.25, 0.5, 1);

  int get _n => widget.items.length;
  bool get _shown => widget.selectedIndex >= 0 && widget.selectedIndex < _n;

  @override
  void dispose() {
    _settle.dispose();
    super.dispose();
  }

  /// The finger's x (within the tabs' row) as a position in tabs: it resists past the ends, and
  /// between two tabs it leans a little toward the nearer one.
  double _at(double x, double width, bool rtl) {
    final raw = (rtl ? width - x : x) / (width / _n) - 0.5;
    final last = _n - 1.0;
    if (raw < 0) return -0.25 * (1 - math.exp(raw * 3));
    if (raw > last) return last + 0.25 * (1 - math.exp((last - raw) * 3));
    return raw + (raw.roundToDouble() - raw) * 0.22;
  }

  void _start(DragStartDetails d) {
    if (!_shown) return;
    _settle.stop();
    _near = widget.selectedIndex;
  }

  void _update(DragUpdateDetails d, double width, bool rtl) {
    if (!_shown) return;
    final f = _at(d.localPosition.dx, width, rtl);
    final near = f.round().clamp(0, _n - 1);
    if (near != _near) {
      _near = near;
      HapticFeedback.selectionClick();
    }
    setState(() => _drag = f);
  }

  void _end() {
    final f = _drag;
    if (f == null) return;
    if (_near == widget.selectedIndex) {
      _settleFrom = f;
      _settleTo = _near;
      setState(() => _drag = null);
      _settle.forward(from: 0);
      return;
    }
    widget.track?.handOff(f);
    setState(() => _drag = null);
    widget.onSelect(_near);
  }

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final rtl = Directionality.of(context) == TextDirection.rtl;
    return _Glass(
      child: Padding(
        padding: LnSize.tabBarPadding,
        child: LayoutBuilder(
          builder: (context, constraints) {
            final width = constraints.maxWidth;
            final tabWidth = width / _n;
            final dark = ln.isDark;
            return GestureDetector(
              behavior: HitTestBehavior.translucent,
              onHorizontalDragStart: _start,
              onHorizontalDragUpdate: (d) => _update(d, width, rtl),
              onHorizontalDragEnd: (_) => _end(),
              onHorizontalDragCancel: _end,
              child: ListenableBuilder(
                listenable: Listenable.merge([
                  _settle,
                  if (widget.track != null) widget.track!,
                ]),
                builder: (context, _) {
                  final track = widget.track;
                  final settling = _settle.isAnimating;
                  final double pos;
                  if (_drag != null) {
                    pos = _drag!;
                  } else if (settling) {
                    pos = lerpDouble(
                      _settleFrom,
                      _settleTo.toDouble(),
                      _land.transform(_settle.value),
                    )!;
                  } else if (track != null &&
                      (_shown || track.position < _n - 0.02)) {
                    // The track may run one past the bar's tabs: the page that belongs to the
                    // action circle (the profile). The highlight stops at the bar's end.
                    pos = track.position.clamp(-0.25, _n - 0.88);
                  } else {
                    pos = widget.selectedIndex.clamp(0, _n - 1).toDouble();
                  }
                  // While a finger moves the highlight or the pages, the nearest tab brightens.
                  final live = _drag != null || (track?.dragging ?? false);
                  final raw = track?.position ?? pos;
                  final selected = live
                      ? (raw.round() >= _n ? -1 : pos.round().clamp(0, _n - 1))
                      : widget.selectedIndex;
                  // Past the last tab, toward the circle's page, the highlight fades out; coming
                  // back it fades in. Without a track it simply hides while the circle is chosen.
                  final past = track == null
                      ? 0.0
                      : (track.position - (_n - 1)).clamp(0.0, 1.0);
                  final visible = track != null
                      ? (1 - past * 1.6).clamp(0.0, 1.0)
                      : (_shown ? 1.0 : 0.0);
                  // Driven by hand or by the track: follow exactly. Otherwise animate by itself.
                  final follow = _drag != null || settling || track != null;
                  return Stack(
                    clipBehavior: Clip.none,
                    children: [
                      AnimatedPositionedDirectional(
                        duration: follow
                            ? Duration.zero
                            : LnMotion.tabIndicator,
                        curve: LnMotion.emphasized,
                        start: tabWidth * pos,
                        top: 0,
                        height: LnSize.tabItemHeight,
                        width: tabWidth,
                        child: AnimatedOpacity(
                          duration: track != null
                              ? Duration.zero
                              : LnMotion.fast,
                          opacity: visible,
                          child: AnimatedContainer(
                            duration: LnMotion.fast,
                            decoration: BoxDecoration(
                              // Lighter than the bar, with a thin outline.
                              color: dark
                                  ? ln.colors.fg.withValues(alpha: 0.10)
                                  : ln.colors.tabHighlight,
                              border: Border.all(
                                color: ln.colors.fg.withValues(
                                  alpha: dark ? 0.42 : 0.18,
                                ),
                                width: 1.5,
                              ),
                              borderRadius: const BorderRadius.all(
                                Radius.circular(LnRadius.tabHighlight),
                              ),
                              // Held by the finger: it lifts a touch, it doesn't grow.
                              boxShadow: _drag != null
                                  ? const [
                                      BoxShadow(
                                        color: Color(0x1A000000),
                                        blurRadius: 10,
                                        offset: Offset(0, 2),
                                      ),
                                    ]
                                  : const [],
                            ),
                          ),
                        ),
                      ),
                      IgnorePointer(
                        ignoring: _drag != null,
                        child: Row(
                          children: [
                            for (var i = 0; i < _n; i++)
                              Expanded(
                                child: SizedBox(
                                  height: LnSize.tabItemHeight,
                                  child: _TabButton(
                                    item: widget.items[i],
                                    selected: i == selected,
                                    index: i,
                                    count: _n,
                                    onTap: () => widget.onSelect(i),
                                  ),
                                ),
                              ),
                          ],
                        ),
                      ),
                    ],
                  );
                },
              ),
            );
          },
        ),
      ),
    );
  }
}

class _TabButton extends StatelessWidget {
  const _TabButton({
    required this.item,
    required this.selected,
    required this.index,
    required this.count,
    required this.onTap,
  });

  final LnTabItem item;
  final bool selected;
  final int index;
  final int count;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final icon = selected ? (item.selectedIcon ?? item.icon) : item.icon;
    // One node: the label, the position hint (Material's localized «Tab N of M») and the group flag
    // sit on the tappable's own node, beside its tap and focus actions; the icon and badge are silent.
    return LnTappable(
      onTap: onTap,
      haptic: true,
      semanticLabel: item.label,
      semanticHint: MaterialLocalizations.of(context)
          .tabLabel(tabIndex: index + 1, tabCount: count),
      selected: selected,
      child: Semantics(
        inMutuallyExclusiveGroup: true,
        child: ExcludeSemantics(
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Stack(
                clipBehavior: Clip.none,
                children: [
                  IconTheme.merge(
                    data: IconThemeData(
                      size: LnSize.chromeIcon,
                      color: selected ? c.fgStrong : c.fgMuted,
                    ),
                    child: AnimatedSwitcher(
                      duration: LnMotion.fast,
                      switchInCurve: LnMotion.emphasized,
                      child: KeyedSubtree(key: ValueKey(selected), child: icon),
                    ),
                  ),
                  if (item.badgeCount != null && item.badgeCount! > 0)
                    PositionedDirectional(
                      top: -6,
                      start: 14,
                      child: UnreadPill(count: item.badgeCount!),
                    )
                  else if (item.showDot)
                    const PositionedDirectional(
                      top: -2,
                      end: -3,
                      child: DotBadge(),
                    ),
                ],
              ),
              const SizedBox(height: 2),
              // The tab's name, small, under the icon. Same size selected or not.
              AnimatedDefaultTextStyle(
                duration: LnMotion.fast,
                style: ln.text.micro.copyWith(
                  fontSize: 11,
                  color: selected ? c.fgStrong : c.fgMuted,
                  fontWeight: selected ? FontWeight.w600 : FontWeight.w500,
                  height: 14 / 11,
                ),
                child: Text(
                  item.label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  // Big text settings grow it a little, never out of the 54 dp tab.
                  textScaler: MediaQuery.textScalerOf(context)
                      .clamp(maxScaleFactor: 1.15),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _ActionCircle extends StatelessWidget {
  const _ActionCircle({
    required this.icon,
    required this.selectedIcon,
    required this.selected,
    required this.label,
    required this.onTap,
    required this.dot,
  });

  final Widget icon;
  final Widget? selectedIcon;
  final bool selected;
  final String label;
  final VoidCallback? onTap;
  final bool dot;

  @override
  Widget build(BuildContext context) {
    final c = context.ln.colors;
    return LnTappable(
      onTap: onTap,
      haptic: true,
      semanticLabel: label,
      selected: selected,
      excludeChildSemantics: true,
      child: SizedBox.square(
        dimension: LnSize.actionCircle,
        child: _Glass(
          circle: true,
          child: Padding(
            padding: const EdgeInsets.all(LnSize.actionCirclePadding),
            child: AnimatedContainer(
              duration: LnMotion.tabIndicator,
              curve: LnMotion.emphasized,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: selected
                    ? c.tabHighlight
                    : c.tabHighlight.withValues(alpha: 0),
                // Chosen, it wears the tab highlight's thin outline.
                border: Border.all(
                  color: selected
                      ? c.fg.withValues(alpha: context.ln.isDark ? 0.42 : 0.18)
                      : c.fg.withValues(alpha: 0),
                  width: 1.5,
                ),
              ),
              alignment: Alignment.center,
              child: Stack(
                clipBehavior: Clip.none,
                children: [
                  IconTheme.merge(
                    data: IconThemeData(
                      size: LnSize.chromeIcon,
                      color: selected ? c.fgStrong : c.fg,
                    ),
                    child: AnimatedSwitcher(
                      duration: LnMotion.fast,
                      child: KeyedSubtree(
                        key: ValueKey(selected),
                        child: selected ? (selectedIcon ?? icon) : icon,
                      ),
                    ),
                  ),
                  if (dot)
                    const PositionedDirectional(
                      top: -2,
                      end: -3,
                      child: DotBadge(),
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

/// Fades scrolling content into the canvas under the bottom chrome (tab bar, composer). Put it in the
/// same [Stack], below the chrome. [height] defaults to the tab bar's total height plus 24 dp.
class BottomChromeFade extends StatelessWidget {
  const BottomChromeFade({super.key, this.height});

  final double? height;

  @override
  Widget build(BuildContext context) {
    final bg = context.ln.colors.bg;
    final h = height ?? FloatingTabBar.totalHeight(context) + LnSpace.xl;
    return IgnorePointer(
      child: SizedBox(
        height: h,
        width: double.infinity,
        child: DecoratedBox(
          decoration: BoxDecoration(
            gradient: LinearGradient(
              begin: Alignment.topCenter,
              end: Alignment.bottomCenter,
              colors: [bg.withValues(alpha: 0), bg.withValues(alpha: 0.85), bg],
              stops: const [0, 0.55, 1],
            ),
          ),
        ),
      ),
    );
  }
}
