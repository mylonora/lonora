// Lonora · a bottom sheet that follows the finger (preview: the steps, memory and task sheets).
//
//   drag up    → the sheet grows with the finger to almost full height, then the list scrolls
//   drag down  → it shrinks back to its resting height, then slides away and closes
//   let go     → it settles on the nearest stop (closed · resting · full), and a flick carries it
//                 one stop further; a light tick when it reaches full height
//   the scrim  → fades with the sheet, so a half-dragged sheet already shows the chat behind it
//
// Built on Flutter's DraggableScrollableSheet, so the handover between moving the sheet and
// scrolling its list is Flutter's own: the list scrolls only once the sheet is at full height, and
// a pull down at the list's top moves the sheet. The handle and any [header] drag it too.
//
// Use it for sheets with a list (task details, memory changes, a run's steps). Short sheets
// (attach, confirmations, menus) stay on showLnSheet.

import 'dart:ui' show ImageFilter;

import 'package:flutter/services.dart' show HapticFeedback;
import 'package:flutter/widgets.dart';

import '../theme.dart';
import '../tokens.dart';
import 'sheets.dart' show LnSheetHandle;

/// Opens a sheet at [rest] of the screen's height that the owner can drag up to [full] or down
/// to close. [builder] must put its scrolling content on the given controller (a ListView,
/// CustomScrollView or SingleChildScrollView), as with DraggableScrollableSheet.
Future<T?> showLnSnapSheet<T>(
  BuildContext context, {
  required Widget Function(BuildContext context, ScrollController scroll)
  builder,
  Widget? header,
  double rest = 0.56,
  double full = 0.94,
  bool useRootNavigator = true,
  String? barrierLabel,
}) {
  final ln = context.ln;
  return Navigator.of(context, rootNavigator: useRootNavigator).push<T>(
    _SnapSheetRoute<T>(
      ln: ln,
      builder: builder,
      header: header,
      rest: rest,
      full: full,
      label: barrierLabel,
    ),
  );
}

class _SnapSheetRoute<T> extends PopupRoute<T> {
  _SnapSheetRoute({
    required this.ln,
    required this.builder,
    required this.rest,
    required this.full,
    this.header,
    this.label,
  });

  final LnThemeData ln;
  final Widget Function(BuildContext, ScrollController) builder;
  final Widget? header;
  final double rest;
  final double full;
  final String? label;

  @override
  Color? get barrierColor => null; // the sheet draws its own scrim, tied to the drag

  @override
  bool get barrierDismissible => false;

  @override
  String? get barrierLabel => label;

  @override
  Duration get transitionDuration => const Duration(milliseconds: 380);

  @override
  Duration get reverseTransitionDuration => const Duration(milliseconds: 300);

  @override
  Widget buildPage(
    BuildContext context,
    Animation<double> animation,
    Animation<double> secondaryAnimation,
  ) => LnTheme(
    data: ln,
    child: _SnapSheet(
      route: animation,
      builder: builder,
      header: header,
      rest: rest,
      full: full,
    ),
  );
}

class _SnapSheet extends StatefulWidget {
  const _SnapSheet({
    required this.route,
    required this.builder,
    required this.rest,
    required this.full,
    this.header,
  });

  final Animation<double> route;
  final Widget Function(BuildContext, ScrollController) builder;
  final Widget? header;
  final double rest;
  final double full;

  @override
  State<_SnapSheet> createState() => _SnapSheetState();
}

class _SnapSheetState extends State<_SnapSheet> {
  final _sheet = DraggableScrollableController();
  bool _leaving = false;
  bool _wasFull = false;

  static const _settle = Duration(milliseconds: 340);

  @override
  void initState() {
    super.initState();
    _sheet.addListener(_watch);
  }

  @override
  void dispose() {
    _sheet.removeListener(_watch);
    _sheet.dispose();
    super.dispose();
  }

  double get _size => _sheet.isAttached ? _sheet.size : widget.rest;

  void _watch() {
    final size = _size;
    final full = size >= widget.full - 0.004;
    if (full && !_wasFull) HapticFeedback.selectionClick();
    _wasFull = full;
    // Dragged (or flung) all the way down: close. maybePop lets the content's PopScope hand back
    // its result, as the ✕ would.
    if (size <= 0.015 && !_leaving) {
      _leaving = true;
      Navigator.of(context).maybePop();
    }
  }

  // The handle and the header move the sheet directly.
  void _drag(DragUpdateDetails d, double height) {
    if (!_sheet.isAttached) return;
    _sheet.jumpTo(
      (_sheet.size - d.primaryDelta! / height).clamp(0.0, widget.full),
    );
  }

  void _release(DragEndDetails d, double height) {
    if (!_sheet.isAttached) return;
    // Where the sheet would come to rest after a quarter second at the release speed.
    final v =
        (d.primaryVelocity ?? 0) /
        height; // fractions per second, down positive
    final aim = _sheet.size - v * 0.25;
    final stops = [0.0, widget.rest, widget.full];
    var best = stops.first;
    for (final s in stops) {
      if ((s - aim).abs() < (best - aim).abs()) best = s;
    }
    _sheet.animateTo(best, duration: _settle, curve: LnMotion.emphasized);
  }

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final slide = CurvedAnimation(
      parent: widget.route,
      curve: LnMotion.emphasized,
      reverseCurve: Curves.easeInCubic,
    );
    return LayoutBuilder(
      builder: (context, box) {
        final height = box.maxHeight;
        Widget grip(Widget child) => GestureDetector(
          behavior: HitTestBehavior.opaque,
          onVerticalDragUpdate: (d) => _drag(d, height),
          onVerticalDragEnd: (d) => _release(d, height),
          child: child,
        );
        return Stack(
          children: [
            // Scrim: fades in with the route and out as the sheet is dragged below its rest.
            Positioned.fill(
              child: GestureDetector(
                onTap: () => Navigator.of(context).maybePop(),
                child: AnimatedBuilder(
                  animation: Listenable.merge([widget.route, _sheet]),
                  builder: (context, _) => ColoredBox(
                    color: c.scrim.withValues(
                      alpha:
                          c.scrim.a *
                          widget.route.value *
                          (_size / widget.rest).clamp(0.0, 1.0),
                    ),
                  ),
                ),
              ),
            ),
            SlideTransition(
              position: Tween(
                begin: const Offset(0, 1),
                end: Offset.zero,
              ).animate(slide),
              child: Padding(
                padding: EdgeInsets.only(
                  bottom: MediaQuery.viewInsetsOf(context).bottom,
                ),
                child: DraggableScrollableSheet(
                  controller: _sheet,
                  expand: true,
                  initialChildSize: widget.rest,
                  minChildSize: 0,
                  maxChildSize: widget.full,
                  snap: true,
                  snapSizes: [widget.rest],
                  snapAnimationDuration: _settle,
                  builder: (context, scroll) => _Material(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        grip(
                          Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              const LnSheetHandle(),
                              const SizedBox(height: 6),
                              ?widget.header,
                            ],
                          ),
                        ),
                        Expanded(child: widget.builder(context, scroll)),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ],
        );
      },
    );
  }
}

/// The same fill as showLnSheet: translucent sheet colour on a blur, 38 dp top corners.
class _Material extends StatelessWidget {
  const _Material({required this.child});

  final Widget child;

  static const _radius = BorderRadius.vertical(
    top: Radius.circular(LnRadius.sheet),
  );

  @override
  Widget build(BuildContext context) {
    final color = context.ln.colors.sheet;
    final body = DecoratedBox(
      decoration: BoxDecoration(color: color, borderRadius: _radius),
      child: SafeArea(top: false, child: child),
    );
    if (color.a == 1) return body;
    return ClipRRect(
      borderRadius: _radius,
      child: BackdropFilter(
        filter: ImageFilter.blur(sigmaX: 30, sigmaY: 30),
        child: body,
      ),
    );
  }
}
