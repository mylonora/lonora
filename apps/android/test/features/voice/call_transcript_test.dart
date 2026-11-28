import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/features/voice/call_transcript.dart';

Map<String, Object?> fragment(String id, num start, String delta, [num? end]) =>
    {
      'event_id': id,
      'start_ms': start,
      'end_ms': end ?? start + 100,
      'delta': delta,
    };

void main() {
  test('fragments join by side in time order, each kept once', () {
    final t = CallTranscript();
    expect(t.add('input', fragment('i1', 0, 'What is ')), isTrue);
    expect(t.add('output', fragment('o1', 900, 'Gold is ')), isTrue);
    // Arrives late, but spoke before the agent: it joins the owner's first words.
    expect(t.add('input', fragment('i2', 300, 'gold at?')), isTrue);
    expect(t.add('output', fragment('o2', 1200, 'at 2,400.')), isTrue);
    // The same fragment again (the feed and the snapshot both bring it).
    expect(t.add('output', fragment('o2', 1200, 'at 2,400.')), isFalse);
    expect(t.exchanges, const [
      VoiceExchange(
        id: 'input:i1',
        side: VoiceSide.input,
        text: 'What is gold at?',
      ),
      VoiceExchange(
        id: 'output:o1',
        side: VoiceSide.output,
        text: 'Gold is at 2,400.',
      ),
    ]);
  });

  test('the same event id on the other side is its own fragment', () {
    final t = CallTranscript();
    expect(t.add('input', fragment('e1', 0, 'Hi')), isTrue);
    expect(t.add('output', fragment('e1', 10, 'Hello')), isTrue);
    expect(t.exchanges.map((e) => e.text), ['Hi', 'Hello']);
  });

  test('equal starts keep the end time, then the arrival order', () {
    final t = CallTranscript()
      ..add('output', fragment('b', 100, 'B', 300))
      ..add('output', fragment('a', 100, 'A', 200))
      ..add('output', fragment('c', 100, 'C', 300));
    expect(t.exchanges.single.text, 'ABC');
  });

  test('malformed fragments and other channels are refused', () {
    final t = CallTranscript();
    expect(t.add('system', fragment('x', 0, 'x')), isFalse);
    expect(t.add(null, fragment('x', 0, 'x')), isFalse);
    expect(
      t.add('input', {
        'event_id': '',
        'start_ms': 0,
        'end_ms': 1,
        'delta': 'x',
      }),
      isFalse,
    );
    expect(
      t.add('input', {
        'event_id': 'x',
        'start_ms': '0',
        'end_ms': 1,
        'delta': 'x',
      }),
      isFalse,
    );
    expect(
      t.add('input', {
        'event_id': 'x',
        'start_ms': 0,
        'end_ms': double.nan,
        'delta': 'x',
      }),
      isFalse,
    );
    expect(
      t.add('input', {'event_id': 'x', 'start_ms': 0, 'end_ms': 1, 'delta': 7}),
      isFalse,
    );
    expect(t.exchanges, isEmpty);
  });

  test('an exchange keeps its last 8000 characters; the last 16 exchanges are shown', () {
    final t = CallTranscript();
    t.add('output', fragment('a', 0, 'x' * 5000));
    t.add('output', fragment('b', 1, 'y' * 5000));
    final long = t.exchanges.single.text;
    expect(long.length, CallTranscript.maxExchangeLength);
    expect(long.endsWith('y' * 5000), isTrue);

    t.clear();
    for (var i = 0; i < 20; i++) {
      t.add(i.isEven ? 'input' : 'output', fragment('f$i', i * 10, '$i'));
    }
    final shown = t.exchanges;
    expect(shown, hasLength(CallTranscript.maxExchanges));
    expect(shown.first.text, '4');
    expect(shown.last.text, '19');
  });

  test('at most 2048 fragments are remembered, the oldest dropped', () {
    final t = CallTranscript();
    for (var i = 0; i <= CallTranscript.maxFragments; i++) {
      t.add('output', fragment('f$i', i, '.'));
    }
    // The first one was forgotten: it would be taken again.
    expect(t.add('output', fragment('f0', 0, '.')), isTrue);
    expect(t.add('output', fragment('f5', 5, '.')), isFalse);
  });
}
