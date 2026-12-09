// The companion: one glass avatar that lives at a place on the screen and hops between places.
//
// Each place is a [GlassAnchor] that draws its own avatar while the companion sits there. When
// the dock changes, [GlassCompanionLayer] flies the avatar from the old place to the new one on a
// short arc (the design's hop: 0.34–0.7 s by distance, easeInOutCubic, lifted up to 70 dp), the
// anchors staying empty until it lands. Dock 'none' fades it out (the chat lists).
//
// The conversation's places are 'top' (the header), 'composer' and 'pull' (the pull-up ring); any
// other anchor id (market, me) is a place on a surface of its own and holds the companion whenever
// that surface is on screen.

import 'dart:math' as math;

import 'package:flutter/widgets.dart';

import '../tokens.dart';

class GlassCompanionController extends ChangeNotifier {
  String _place = 'top';
  bool _away = false;
  bool _disposed = false;

  /// Where the companion is: 'top', 'composer', 'none' or a named anchor.
  String get dock => _away ? 'none' : _place;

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
    super.dispose();
  }

  /// Back from the lists to the conversation's place.
  void back() => dockTo(_place);

  /// The conversation sets its place; while away the companion stays hidden.
  void rest(String id) {
    if (_place == id) return;
    _place = id;
    if (!_away) notifyListeners();
  }

  /// The conversation's places; the companion sits at one of them at a time.
  static const conversationPlaces = {'top', 'composer', 'pull'};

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
        setState(() => _flight = null);
      }
    });
  late String _dock;
  ({Rect from, Rect to, Widget face})? _flight;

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
    final origin = (context.findRenderObject() as RenderBox?)?.localToGlobal(
      Offset.zero,
    );
    if (origin == null) return;
    _hop
      ..duration = GlassCompanionLayer.hopDuration(
        (b.center - a.center).distance,
      )
      ..forward(from: 0);
    flying.value = true;
    setState(
      () => _flight = (
        from: a.shift(-origin),
        to: b.shift(-origin),
        face: from.widget.child,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final flight = _flight;
    return _GlassScope(
      layer: this,
      child: Stack(
        fit: StackFit.passthrough,
        children: [
          widget.child,
          if (flight != null)
            Positioned.fill(
              child: IgnorePointer(
                child: AnimatedBuilder(
                  animation: _hop,
                  builder: (context, _) {
                    final p = _hop.value;
                    final e = Curves.easeInOutCubic.transform(p);
                    final dist =
                        (flight.to.center - flight.from.center).distance;
                    final lift = math.min(70.0, 18 + dist * 0.18);
                    final size =
                        flight.from.width +
                        (flight.to.width - flight.from.width) * e;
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
                              child: flight.face,
                            ),
                          ),
                        ),
                      ],
                    );
                  },
                ),
              ),
            ),
        ],
      ),
    );
  }
}

class _GlassScope extends InheritedWidget {
  const _GlassScope({required this.layer, required super.child});

  final _GlassCompanionLayerState layer;

  @override
  bool updateShouldNotify(_GlassScope old) => old.layer != layer;
}

/// A place the companion can sit: a [size] box that draws [child] (the avatar, at [size]) while
/// the companion is here. Without a [GlassCompanionLayer] above it, it always draws [child].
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
              child: here || c._left(widget.id) ? widget.child : null,
            ),
          ),
        );
      },
    );
  }
}
