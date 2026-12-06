import 'package:flutter/foundation.dart';

/// What a protocol 2 run shows while it works (11 §4, §11.4): thinking, a status line, or the
/// reply as it grows. Tool names never reach the phone; a tool only turns on [busy].
@immutable
class LiveRow {
  const LiveRow({
    required this.runId,
    this.thinking = false,
    this.busy = false,
    this.text = '',
  });

  final String runId;
  final bool thinking;
  final bool busy;
  final String text;

  LiveRow copyWith({bool? thinking, bool? busy, String? text}) => LiveRow(
    runId: runId,
    thinking: thinking ?? this.thinking,
    busy: busy ?? this.busy,
    text: text ?? this.text,
  );
}
