// Lonora: the face that flies from a chat row into the conversation header.
//
// When a row in the side drawer or «كل المحادثات» is tapped, its face grows and flies up on a
// short arc to the conversation header's avatar, a light tick marks the landing (the companion
// there kicks and winks: GlassCompanionController.land), and the flying face fades over the
// header's own.
//
// The header marks its avatar with [FaceFlightSlot]. The newest slot built is the target, read
// once the new conversation has laid out, so the face lands where the avatar really is.

import 'dart:math' as math;

import 'package:flutter/services.dart' show HapticFeedback;
import 'package:flutter/widgets.dart';

/// Marks the conversation header's avatar as where a flying face lands.
class FaceFlightSlot extends StatefulWidget {
  const FaceFlightSlot({super.key, required this.child});

  final Widget child;

  @override
  State<FaceFlightSlot> createState() => _FaceFlightSlotState();
}

class _FaceFlightSlotState extends State<FaceFlightSlot> {
  @override
  void initState() {
    super.initState();
    FaceFlight._slot = this;
  }

  @override
  void dispose() {
    if (FaceFlight._slot == this) FaceFlight._slot = null;
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}

abstract final class FaceFlight {
  static _FaceFlightSlotState? _slot;

  static const duration = Duration(milliseconds: 540);
  static const curve = Cubic(0.33, 0.8, 0.25, 1);
  static const _fade = Duration(milliseconds: 216);

  /// A face is on its way to the header (the lists leave the companion away until it lands).
  static bool get inFlight => _flights > 0;
  static int _flights = 0;

  /// The rect of [context]'s render box on the screen, or null before layout.
  static Rect? rectOf(BuildContext? context) {
    final box = context?.findRenderObject() as RenderBox?;
    if (box == null || !box.hasSize || !box.attached) return null;
    return box.localToGlobal(Offset.zero) & box.size;
  }

  static Rect? get _target {
    final slot = _slot;
    return slot == null || !slot.mounted ? null : rectOf(slot.context);
  }

  /// Flies [face] from the box of [faceContext] (the row's avatar), if it is laid out.
  static void flyFrom(
    BuildContext? faceContext,
    Widget face, {
    VoidCallback? onLand,
  }) {
    final from = rectOf(faceContext);
    if (from != null) {
      fly(faceContext!, from: from, face: face, onLand: onLand);
    } else {
      onLand?.call();
    }
  }

  /// Flies [face] (drawn at [from]'s size) from [from] to the header's avatar.
  /// [onLand] runs as it lands (the companion takes over there), or at once when animations are
  /// off or no overlay is found.
  static void fly(
    BuildContext context, {
    required Rect from,
    required Widget face,
    VoidCallback? onLand,
  }) {
    final overlay = Overlay.maybeOf(context, rootOverlay: true);
    if (overlay == null || MediaQuery.disableAnimationsOf(context)) {
      onLand?.call();
      return;
    }
    final fallback = Rect.fromCenter(
      center: Offset(
        MediaQuery.sizeOf(context).width / 2,
        MediaQuery.paddingOf(context).top + 30,
      ),
      width: 48,
      height: 48,
    );
    // One run: the flight, then the fade over the header's own face.
    final controller = AnimationController(
      vsync: overlay,
      duration: duration + _fade,
    );
    final split = duration.inMicroseconds / (duration + _fade).inMicroseconds;
    Rect? to;
    final entry = OverlayEntry(
      builder: (_) => IgnorePointer(
        child: Stack(
          fit: StackFit.expand,
          children: [
            AnimatedBuilder(
              animation: controller,
              builder: (context, _) {
                final target = to ?? fallback;
                final v = math.min(1.0, controller.value / split);
                final t = curve.transform(v);
                final arc = math.sin(math.pi * v);
                final size =
                    (from.width + (target.width - from.width) * t) *
                    (1 + 0.18 * arc);
                final c =
                    Offset.lerp(from.center, target.center, t)! -
                    Offset(0, 24 * arc);
                final fade = controller.value <= split
                    ? 1.0
                    : 1 - (controller.value - split) / (1 - split);
                return Positioned(
                  left: c.dx - size / 2,
                  top: c.dy - size / 2,
                  width: size,
                  height: size,
                  child: Opacity(
                    opacity: fade.clamp(0.0, 1.0),
                    child: FittedBox(
                      child: SizedBox.fromSize(size: from.size, child: face),
                    ),
                  ),
                );
              },
            ),
          ],
        ),
      ),
    );
    var landed = false;
    controller.addListener(() {
      if (landed || controller.value < split) return;
      landed = true;
      _flights--;
      HapticFeedback.selectionClick();
      onLand?.call();
    });
    _flights++;
    overlay.insert(entry);
    // Read the target once the new conversation has laid out.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      to = _target;
      controller.forward().whenComplete(() {
        entry.remove();
        controller.dispose();
      });
    });
  }
}
