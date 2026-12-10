// Lonora: the face that flies from a chat row into the conversation header.
//
// The moving companion avatar is not shown on the chat lists (the side drawer and «كل المحادثات»):
// each row shows its own agent's face in its state. When a row is tapped, its face grows and flies
// up on a short arc to where the companion sits in the conversation's header; the companion takes
// over there as the flying face fades.
//
// The header marks its avatar slot with [FaceFlight.headerSlot] (wrap the header's GlassAnchor
// 'top' in a KeyedSubtree with that key). The target is read after the new conversation has been
// built, so the face lands where the avatar really is.

import 'dart:math' as math;

import 'package:flutter/services.dart' show HapticFeedback;
import 'package:flutter/widgets.dart';

abstract final class FaceFlight {
  /// The conversation header's avatar slot.
  static final headerSlot = GlobalKey(debugLabel: 'chat header face');

  static const duration = Duration(milliseconds: 540);
  static const curve = Cubic(0.33, 0.8, 0.25, 1);

  /// The rect of [context]'s render box on the screen, or null before layout.
  static Rect? rectOf(BuildContext? context) {
    final box = context?.findRenderObject() as RenderBox?;
    if (box == null || !box.hasSize || !box.attached) return null;
    return box.localToGlobal(Offset.zero) & box.size;
  }

  /// Flies [face] (drawn at [from]'s size) from [from] to the header slot.
  /// [onLand] runs as it arrives: dock the companion back on the header there.
  /// Does nothing (but still lands) when animations are off or no overlay is found.
  static void fly(
    BuildContext context, {
    required Rect from,
    required Widget face,
    VoidCallback? onLand,
  }) {
    final overlay = Overlay.maybeOf(context, rootOverlay: true);
    if (overlay == null || MediaQuery.disableAnimationsOf(context)) {
      WidgetsBinding.instance.addPostFrameCallback((_) => onLand?.call());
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
    late final OverlayEntry entry;
    final controller = AnimationController(
      vsync: overlay,
      duration: duration,
    );
    final fade = ValueNotifier<double>(1);
    Rect? to;
    entry = OverlayEntry(
      builder: (_) => IgnorePointer(
        child: AnimatedBuilder(
          animation: Listenable.merge([controller, fade]),
          builder: (context, _) {
            final target = to ??= rectOf(headerSlot.currentContext) ?? fallback;
            final t = curve.transform(controller.value);
            final arc = math.sin(math.pi * controller.value);
            final size =
                (from.width + (target.width - from.width) * t) * (1 + 0.18 * arc);
            final c = Offset.lerp(from.center, target.center, t)! -
                Offset(0, 24 * arc);
            return Positioned(
              left: c.dx - size / 2,
              top: c.dy - size / 2,
              width: size,
              height: size,
              child: Opacity(
                opacity: fade.value,
                child: FittedBox(
                  child: SizedBox.fromSize(size: from.size, child: face),
                ),
              ),
            );
          },
        ),
      ),
    );
    overlay.insert(entry);
    // Read the target once the new conversation has laid out.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      to = rectOf(headerSlot.currentContext);
      controller.forward().whenComplete(() async {
        HapticFeedback.selectionClick();
        onLand?.call();
        for (var i = 1; i <= 6; i++) {
          await Future<void>.delayed(const Duration(milliseconds: 36));
          fade.value = 1 - i / 6;
        }
        entry.remove();
        controller.dispose();
        fade.dispose();
      });
    });
  }
}
