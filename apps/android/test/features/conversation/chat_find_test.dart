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
}
