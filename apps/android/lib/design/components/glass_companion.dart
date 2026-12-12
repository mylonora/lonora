// The companion: one glass avatar that lives at a place on the screen and hops between places.
//
// Each place is a [GlassAnchor] that draws its own avatar while the companion sits there. When
// the dock changes, [GlassCompanionLayer] flies the avatar from the old place to the new one on a
// short arc (the design's hop: 0.34–0.7 s by distance, easeInOutCubic, lifted up to 70 dp), the
// anchors staying empty until it lands. Dock 'none' fades it out (the chat lists).
//
// Every place and the hop draw one engine per agent ([GlassCompanionController.motions], under
// an [AvatarMotionScope]), so a hop neither restarts the state nor cuts a reaction. At take-off
// the head gets a small kick and the eyes look at the destination; on landing a full kick and
// the eyes come back (the design's `place`).
//
// The conversation's places are 'top' (the header), 'composer', 'pull' (the pull-up ring),
// 'working' (the working line), 'reply' (the active reply), 'react' (a reaction) and 'empty'; a
// page over the chat borrows it at 'task' while open ([GlassCompanionController.visit]). Any other
// anchor id (market, me, tasks) is a place on a surface of its own and holds the companion
// whenever that surface is on screen. The hop is drawn on the root overlay, so it also flies over
// pages pushed above the shell.

import 'dart:math' as math;

import 'package:flutter/widgets.dart';

import '../../avatar/src/avatar_motion.dart' show AvatarMotionPool;
import '../../avatar/src/lonora_avatar.dart' show AvatarMotionScope;
import '../tokens.dart';

class GlassCompanionController extends ChangeNotifier {
  String _place = 'top';
  String? _visit;
  bool _away = false;
  bool _disposed = false;

  /// The companion's engines, one per agent, shared by every place and the hop.
  final AvatarMotionPool motions = AvatarMotionPool();

  /// Where the companion is: 'top', 'composer', 'none' or a named anchor.
  String get dock => _away ? 'none' : _visit ?? _place;

  /// The conversation's own place, kept while the companion is away on the lists.
  String get place => _place;

  /// Docks the companion at [id]; 'none' takes it off the screen and keeps its place.
  void dockTo(String id) {
    // A list closing after the app's shell left (its dock lands a frame later).
    if (_disposed) return;
    final before = dock;
    if (id == 'none') {
      _away = true;
    } else {
      _away = false;
      _place = id;
    }
    if (dock != before) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    motions.dispose();
    super.dispose();
  }

  /// Back from the lists to the conversation's place.
  void back() => dockTo(_place);

  /// A chat row's face landed in the header: back, with a kick and a wink.
  void land() {
    if (_disposed) return;
    back();
    motions.active?.greet();
  }

  /// The conversation sets its place; while away or visiting the companion stays where it is.
  void rest(String id) {
    final before = dock;
    _place = id;
    if (dock != before) notifyListeners();
  }

  /// A page over the chat borrows the companion at [id] while it is open; null gives it back.
  void visit(String? id) {
    if (_disposed) return;
    final before = dock;
    _visit = id;
    if (dock != before) notifyListeners();
  }

  /// The conversation's places; the companion sits at one of them at a time.
  static const conversationPlaces = {
    'top',
    'composer',
    'pull',
    'working',
    'reply',
    'react',
    'empty',
    'task',
    'hero',
  };

  /// Whether the anchor [id] holds the companion now.
  bool holds(String id) =>
      conversationPlaces.contains(id) ? dock == id : dock != 'none';

  /// Whether the anchor [id] is where the companion was before it went away.
  bool _left(String id) =>
      dock == 'none' && (!conversationPlaces.contains(id) || _place == id);
}

/// Hosts the companion over [child]: the anchors below find it, and the hop between two of
/// them is drawn here.
class GlassCompanionLayer extends StatefulWidget {
  const GlassCompanionLayer({
    super.key,
    required this.controller,
    required this.child,
  });

  final GlassCompanionController controller;
  final Widget child;

  /// The companion's controller above [context] (it never changes, so this adds no dependency).
  static GlassCompanionController? maybeOf(BuildContext context) => context
      .getInheritedWidgetOfExactType<_GlassScope>()
      ?.layer
      .widget
      .controller;

  /// Wraps a page pushed above the shell so it sees the companion of [from] and its places.
  static Widget Function(Widget page) share(BuildContext from) {
    final layer = from.getInheritedWidgetOfExactType<_GlassScope>()?.layer;
    return (page) => layer == null || !layer.mounted
        ? page
        : _GlassScope(layer: layer, child: page);
  }

  /// Whether a place [id] is laid out under the companion of [context] now.
  static bool placed(BuildContext context, String id) {
    final layer = context.getInheritedWidgetOfExactType<_GlassScope>()?.layer;
    return layer?._anchor(id)?.rect != null;
  }

  /// Where the place [id] is on the screen, if it is laid out.
  static Rect? placeRect(BuildContext context, String id) => context
      .getInheritedWidgetOfExactType<_GlassScope>()
      ?.layer
      ._anchor(id)
      ?.rect;

  /// Where the companion sits on the screen now, if it is laid out there.
  static Rect? companionRect(BuildContext context) {
    final layer = context.getInheritedWidgetOfExactType<_GlassScope>()?.layer;
    return layer?._anchor(layer.widget.controller.dock)?.rect;
  }

  /// The hop's length for a distance of [dist] dp (the design's `0.34 + dist / 1300`).
  static Duration hopDuration(double dist) => Duration(
    microseconds: (1e6 * (0.34 + dist / 1300).clamp(0.34, 0.7)).round(),
  );

  @override
  State<GlassCompanionLayer> createState() => _GlassCompanionLayerState();
}

class _GlassCompanionLayerState extends State<GlassCompanionLayer>
    with SingleTickerProviderStateMixin {
  final Map<String, List<_GlassAnchorState>> _anchors = {};
  final flying = ValueNotifier<bool>(false);
  late final _hop = AnimationController(vsync: this)
    ..addStatusListener((s) {
      if (s == AnimationStatus.completed) {
        flying.value = false;
        widget.controller.motions.active?.land();
        _entry?.remove();
        _entry = null;
        setState(() => _flight = null);
      }
    });
  late String _dock;
  ({Rect from, Rect to, Widget face})? _flight;

  /// The hop on the root overlay (above pushed pages), when there is one.
  OverlayEntry? _entry;

  @override
  void initState() {
    super.initState();
    _dock = widget.controller.dock;
    widget.controller.addListener(_moved);
  }

  @override
  void didUpdateWidget(GlassCompanionLayer old) {
    super.didUpdateWidget(old);
    if (old.controller != widget.controller) {
      old.controller.removeListener(_moved);
      widget.controller.addListener(_moved);
      _dock = widget.controller.dock;
    }
  }

  @override
  void dispose() {
    widget.controller.removeListener(_moved);
    _entry?.remove();
    _hop.dispose();
    flying.dispose();
    super.dispose();
  }

  _GlassAnchorState? _anchor(String id) {
    final list = _anchors[id];
    return list == null || list.isEmpty ? null : list.last;
  }

  void _moved() {
    final from = _anchor(_dock), to = _anchor(widget.controller.dock);
    _dock = widget.controller.dock;
    final a = from?.rect, b = to?.rect;
    if (from == null || a == null || b == null || !mounted) return;
    if (MediaQuery.maybeDisableAnimationsOf(context) ?? false) return;
    final overlay = Overlay.maybeOf(context, rootOverlay: true);
    final origin =
        ((overlay?.context ?? context).findRenderObject() as RenderBox?)
            ?.localToGlobal(Offset.zero);
    if (origin == null) return;
    final duration = GlassCompanionLayer.hopDuration(
      (b.center - a.center).distance,
    );
    _hop
      ..duration = duration
      ..forward(from: 0);
    flying.value = true;
    final towards = b.center - a.center;
    widget.controller.motions.active?.takeOff(
      (towards.dx / 150).clamp(-1.0, 1.0),
      (towards.dy / 150).clamp(-1.0, 1.0),
      duration.inMicroseconds / 1e6,
    );
    final flight = (
      from: a.shift(-origin),
      to: b.shift(-origin),
      face: from.widget.child,
    );
    if (overlay == null) {
      setState(() => _flight = flight);
      return;
    }
    _entry?.remove();
    overlay.insert(_entry = OverlayEntry(builder: (_) => _flown(flight)));
  }

  @override
  Widget build(BuildContext context) {
    final flight = _flight;
    return _GlassScope(
      layer: this,
      child: Stack(
        fit: StackFit.passthrough,
        children: [widget.child, if (flight != null) _flown(flight)],
      ),
    );
  }

  Widget _flown(({Rect from, Rect to, Widget face}) flight) => Positioned.fill(
    child: IgnorePointer(
      child: AnimatedBuilder(
        animation: _hop,
        builder: (context, _) {
          final p = _hop.value;
          final e = Curves.easeInOutCubic.transform(p);
          final dist = (flight.to.center - flight.from.center).distance;
          final lift = math.min(70.0, 18 + dist * 0.18);
          final size =
              flight.from.width + (flight.to.width - flight.from.width) * e;
          final c =
              Offset.lerp(flight.from.center, flight.to.center, e)! -
              Offset(0, lift * math.sin(math.pi * p));
          return Stack(
            children: [
              Positioned(
                left: c.dx - size / 2,
                top: c.dy - size / 2,
                width: size,
                height: size,
                child: FittedBox(
                  child: SizedBox.fromSize(
                    size: flight.from.size,
                    child: AvatarMotionScope(
                      pool: widget.controller.motions,
                      child: flight.face,
                    ),
                  ),
                ),
              ),
            ],
          );
        },
      ),
    ),
  );
}

class _GlassScope extends InheritedWidget {
  const _GlassScope({required this.layer, required super.child});

  final _GlassCompanionLayerState layer;

  @override
  bool updateShouldNotify(_GlassScope old) => old.layer != layer;
}

/// A place the companion can sit: a [size] box that draws [child] (the avatar, at [size]) while
/// the companion is here, with the companion's shared engine. Without a [GlassCompanionLayer]
/// above it, it always draws [child].
class GlassAnchor extends StatefulWidget {
  const GlassAnchor({
    super.key,
    required this.id,
    required this.size,
    required this.child,
  });

  final String id;
  final double size;
  final Widget child;

  @override
  State<GlassAnchor> createState() => _GlassAnchorState();
}

class _GlassAnchorState extends State<GlassAnchor> {
  _GlassCompanionLayerState? _layer;
  bool _away = false;

  Rect? get rect {
    final box = context.findRenderObject() as RenderBox?;
    if (box == null || !box.hasSize || !box.attached) return null;
    return box.localToGlobal(Offset.zero) & box.size;
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final layer = context
        .dependOnInheritedWidgetOfExactType<_GlassScope>()
        ?.layer;
    if (layer == _layer) return;
    _leave();
    _layer = layer;
    // The newest anchor of an id is the place (a pushed conversation over the home one).
    layer?._anchors.putIfAbsent(widget.id, () => []).add(this);
  }

  @override
  void didUpdateWidget(GlassAnchor old) {
    super.didUpdateWidget(old);
    if (old.id != widget.id) {
      _layer?._anchors[old.id]?.remove(this);
      _layer?._anchors.putIfAbsent(widget.id, () => []).add(this);
    }
  }

  void _leave() => _layer?._anchors[widget.id]?.remove(this);

  @override
  void dispose() {
    _leave();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final layer = _layer;
    if (layer == null) {
      return SizedBox.square(dimension: widget.size, child: widget.child);
    }
    final c = layer.widget.controller;
    return ListenableBuilder(
      listenable: Listenable.merge([c, layer.flying]),
      builder: (context, _) {
        final here = c.holds(widget.id) && !layer.flying.value;
        // It fades only off and onto the screen; a hop hands over at once.
        final fade = _away || c.dock == 'none';
        _away = c.dock == 'none';
        return AnimatedOpacity(
          opacity: here ? 1 : 0,
          duration: fade ? LnMotion.medium : Duration.zero,
          child: IgnorePointer(
            ignoring: !here,
            child: SizedBox.square(
              dimension: widget.size,
              child: here || c._left(widget.id)
                  ? AvatarMotionScope(pool: c.motions, child: widget.child)
                  : null,
            ),
          ),
        );
      },
    );
  }
}
