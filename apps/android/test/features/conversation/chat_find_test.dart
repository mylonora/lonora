import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/features/conversation/chat_find.dart';
import 'package:lonora/features/conversation/conversation_timeline.dart';

import 'conversation_harness.dart';

void main() {
  test('Arabic folds: hamzas, ة, ى, diacritics and tatweel', () {
    expect(foldForFind('إِسـتراتيجيّة الأسعار'), 'استراتيجيه الاسعار');
    expect(foldForFind('على مسؤولية'), 'علي مسووليه');
    expect(foldForFind('Gold'), 'gold');
  });

  test('hits are the messages that hold the query, oldest first', () {
    final items = [
      MessageItem(message('m1', 1, 'user', 'كم سعر الذهب؟', at(1))),
      MessageItem(message('m2', 2, 'assistant', 'الذَّهب عند 2350', at(2))),
      MessageItem(message('m3', 3, 'user', 'شكراً', at(3))),
    ];
    expect(findHits(items, 'ذهب'), ['m:m1', 'm:m2']);
    expect(findHits(items, '  '), isEmpty);
    expect(findHits(items, 'فضة'), isEmpty);
  });

  test('ranges point at the letters as written', () {
    const text = 'الذَّهب ثم الذهب';
    final ranges = findRanges(text, 'ذهب');
    expect(
      [for (final (a, b) in ranges) text.substring(a, b)],
      ['ذَّهب', 'ذهب'],
    );
    expect(findRanges('Gold and gold', 'GOLD'), [(0, 4), (9, 13)]);
    expect(findRanges('شكراً', 'فضة'), isEmpty);
  });

  test('a marker marks every hit, and only the first as the current one', () {
    const tint = Color(0xFFFF6438);
    final marker = FindMarker('ab', tint: tint, current: true).fresh();
    final spans = marker.mark('xab ab', (run) => TextSpan(text: run))!;
    final texts = [for (final s in spans) (s as TextSpan).text];
    expect(texts, ['x', 'ab', ' ', 'ab']);
    expect(
      (spans[1] as TextSpan).style!.backgroundColor,
      tint.withValues(alpha: 0.62),
    );
    expect(
      (spans[3] as TextSpan).style!.backgroundColor,
      tint.withValues(alpha: 0.26),
    );
    expect(marker.mark('none here', (run) => TextSpan(text: run)), isNull);
  });
}
