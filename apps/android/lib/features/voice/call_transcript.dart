// The call's live transcript, built as Lonora's Web client builds it (apps/web/src/hooks/useVoice.ts
// `publish`): fragments `{event_id, start_ms, end_ms, delta}` of the owner's speech (`input`) and
// the agent's (`output`) arrive from the event feed's `voice.transcript` events and from the
// `GET /voice/sessions/{id}` snapshot; each is kept once per side and event id, all are ordered
// by start then end time, and consecutive fragments of one side join into one exchange (its last
// 8000 characters). The last 16 exchanges are shown.
import 'package:flutter/foundation.dart';

import '../../core/json.dart';

/// Who spoke: the owner (`input`) or the agent (`output`).
enum VoiceSide { input, output }

@immutable
class VoiceExchange {
  const VoiceExchange({
    required this.id,
    required this.side,
    required this.text,
  });

  /// `<side>:<event_id>` of the exchange's first fragment.
  final String id;
  final VoiceSide side;
  final String text;

  @override
  bool operator ==(Object other) =>
      other is VoiceExchange &&
      other.id == id &&
      other.side == side &&
      other.text == text;

  @override
  int get hashCode => Object.hash(id, side, text);
}

typedef _Fragment = ({
  VoiceSide side,
  String id,
  num start,
  num end,
  String delta,
  int order,
});

class CallTranscript {
  static const maxFragments = 2048;
  static const maxExchanges = 16;
  static const maxExchangeLength = 8000;

  final _fragments = <String, _Fragment>{};
  var _order = 0;

  /// Adds one fragment of [channel] (`input` / `output`); false when it is malformed, of another
  /// channel, or already known.
  bool add(String? channel, Json fragment) {
    final side = switch (channel) {
      'input' => VoiceSide.input,
      'output' => VoiceSide.output,
      _ => null,
    };
    final id = fragment['event_id'];
    final delta = fragment['delta'];
    final start = fragment['start_ms'];
    final end = fragment['end_ms'];
    if (side == null ||
        id is! String ||
        id.isEmpty ||
        delta is! String ||
        start is! num ||
        !start.isFinite ||
        end is! num ||
        !end.isFinite) {
      return false;
    }
    final key = '${side.name}:$id';
    if (_fragments.containsKey(key)) return false;
    _fragments[key] = (
      side: side,
      id: id,
      start: start,
      end: end,
      delta: delta,
      order: _order++,
    );
    if (_fragments.length > maxFragments) {
      _fragments.remove(_fragments.keys.first);
    }
    return true;
  }

  List<VoiceExchange> get exchanges {
    final ordered = _fragments.values.toList()
      ..sort((a, b) {
        final byStart = a.start.compareTo(b.start);
        if (byStart != 0) return byStart;
        final byEnd = a.end.compareTo(b.end);
        return byEnd != 0 ? byEnd : a.order.compareTo(b.order);
      });
    final out = <({VoiceSide side, String id, String text})>[];
    for (final f in ordered) {
      final last = out.lastOrNull;
      if (last != null && last.side == f.side) {
        final text = last.text + f.delta;
        out[out.length - 1] = (
          side: last.side,
          id: last.id,
          text: text.length > maxExchangeLength
              ? text.substring(text.length - maxExchangeLength)
              : text,
        );
      } else {
        out.add((side: f.side, id: '${f.side.name}:${f.id}', text: f.delta));
      }
    }
    final kept = out.length > maxExchanges
        ? out.sublist(out.length - maxExchanges)
        : out;
    return [
      for (final e in kept) VoiceExchange(id: e.id, side: e.side, text: e.text),
    ];
  }

  void clear() {
    _fragments.clear();
    _order = 0;
  }
}
