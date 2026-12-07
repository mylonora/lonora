// Lonora · the agent's own words inside the app's chrome (Ahmed, 2 Dec).
//
// Two kinds of text share the screens: the app's own words (tab names, buttons, labels, states,
// empty states, menus: short, professional فصحى) and what the agent wrote (a task's next step,
// its steps and activity lines, a helper's job, a handoff brief, why it asks permission, what
// it saved to memory, a result's title). The agent's words keep its voice, exactly as written,
// and wear one mark so they never read as the app talking:
//
//   ▍ يتابع السعر كل ٥ دقائق        a thin line in the agent's colour at the start, warm ink
//
// • [AgentWords]: a block (a description, a brief, a reason, a memory line, a thought).
// • [agentWordsSpan]: inline, for one-line places (a task row's next step after its state word).
//
// [ink] is the agent's colour, the same one its face and its name use; null falls back to the
// brand colour. Never put the mark on the app's own words.

import 'package:flutter/material.dart' show SelectableText;
import 'package:flutter/widgets.dart';

import '../../l10n/bidi.dart' show isolate;
import '../theme.dart';

/// The mark's width and its gap to the words.
const double _bar = 2.5;
const double _gap = 7;

class AgentWords extends StatelessWidget {
  const AgentWords(
    this.text, {
    super.key,
    this.ink,
    this.style,
    this.maxLines,
    this.selectable = false,
  });

  final String text;
  final Color? ink;
  final TextStyle? style;
  final int? maxLines;

  /// For longer passages (a helper's result, a thought) the reader may want to copy.
  final bool selectable;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final s = (style ?? ln.text.caption).copyWith(color: c.fgWarm);
    return IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 2),
            child: DecoratedBox(
              decoration: BoxDecoration(
                color: ink ?? c.brand,
                borderRadius: const BorderRadius.all(Radius.circular(2)),
              ),
              child: const SizedBox(width: _bar),
            ),
          ),
          const SizedBox(width: _gap + 1.5),
          Expanded(
            child: selectable
                ? SelectableText(text, style: s, maxLines: maxLines)
                : Text(
                    text,
                    style: s,
                    maxLines: maxLines,
                    overflow: maxLines == null ? null : TextOverflow.ellipsis,
                  ),
          ),
        ],
      ),
    );
  }
}

/// The agent's words inline: a short bar in its colour, then the words in warm ink.
/// Put it after the app's own words in a [Text.rich], with a space before it, not « · ».
InlineSpan agentWordsSpan(
  BuildContext context,
  String text, {
  Color? ink,
  double height = 12,
}) {
  final c = context.ln.colors;
  return TextSpan(
    children: [
      WidgetSpan(
        alignment: PlaceholderAlignment.middle,
        child: Padding(
          padding: const EdgeInsetsDirectional.only(end: _gap),
          child: DecoratedBox(
            decoration: BoxDecoration(
              color: ink ?? c.brand,
              borderRadius: const BorderRadius.all(Radius.circular(2)),
            ),
            child: SizedBox(width: _bar, height: height),
          ),
        ),
      ),
      // Isolated: English words in an Arabic line keep their own order and punctuation.
      TextSpan(
        text: isolate(text),
        style: TextStyle(color: c.fgWarm),
      ),
    ],
  );
}
