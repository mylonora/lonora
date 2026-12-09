import 'package:flutter/material.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../core/models/models.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import 'conversation_timeline.dart';

/// Arabic letters that read alike fold to one (hamzas on alif, ى/ي, ة/ه, ؤ/و, ئ/ي); diacritics
/// and tatweel drop out, and case folds.
const _fold = {
  'أ': 'ا',
  'إ': 'ا',
  'آ': 'ا',
  'ٱ': 'ا',
  'ى': 'ي',
  'ة': 'ه',
  'ؤ': 'و',
  'ئ': 'ي',
};
final _marks = RegExp('[ً-ٰٟۖ-ۭـ]');

String foldForFind(String s) {
  final out = StringBuffer();
  for (final ch in s.replaceAll(_marks, '').split('')) {
    out.write(_fold[ch] ?? ch);
  }
  return out.toString().toLowerCase();
}

/// Where [query] stands in [text], as [start, end) ranges of [text]: matched folded, as
/// [foldForFind] reads, and mapped back to the letters as written.
List<(int, int)> findRanges(String text, String query) {
  final q = foldForFind(query).trim();
  if (q.isEmpty || text.isEmpty) return const [];
  final folded = StringBuffer();
  final at = <int>[];
  for (var i = 0; i < text.length; i++) {
    final ch = text[i];
    if (_marks.hasMatch(ch)) continue;
    final f = (_fold[ch] ?? ch).toLowerCase();
    for (var k = 0; k < f.length; k++) {
      folded.write(f[k]);
      at.add(i);
    }
  }
  final hay = folded.toString();
  final out = <(int, int)>[];
  var from = 0;
  for (var i = hay.indexOf(q); i >= 0; i = hay.indexOf(q, from)) {
    out.add((at[i], at[i + q.length - 1] + 1));
    from = i + q.length;
  }
  return out;
}

/// The open find's query and the hit it rests on (a timeline key), for the bubbles below it.
class ChatFindScope extends InheritedWidget {
  const ChatFindScope({
    super.key,
    required this.query,
    required this.current,
    required super.child,
  });

  final String query;
  final String? current;

  static ChatFindScope? maybeOf(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<ChatFindScope>();

  /// The marker for message [id]'s text, or null when nothing is being found.
  static FindMarker? markerFor(BuildContext context, String? id) {
    final scope = maybeOf(context);
    if (scope == null || id == null || scope.query.trim().isEmpty) return null;
    return FindMarker(
      scope.query,
      tint: context.ln.colors.attention,
      current: scope.current == 'm:$id',
    );
  }

  @override
  bool updateShouldNotify(ChatFindScope old) =>
      query != old.query || current != old.current;
}

/// Marks a message's hits (`mark.hit`: the attention colour at 26%; the first hit of the
/// message the find rests on at 62%). A text view takes a [fresh] one for each build and
/// passes its plain runs in order.
class FindMarker {
  FindMarker(this.query, {required this.tint, required this.current})
    : _currentLeft = current;

  final String query;
  final Color tint;
  final bool current;
  bool _currentLeft;

  FindMarker fresh() => FindMarker(query, tint: tint, current: current);

  /// [text] split into hits and the runs between them ([plain] draws a run), or null when
  /// it holds no hit.
  List<InlineSpan>? mark(String text, InlineSpan Function(String run) plain) {
    final ranges = findRanges(text, query);
    if (ranges.isEmpty) return null;
    final spans = <InlineSpan>[];
    var last = 0;
    for (final (start, end) in ranges) {
      if (start > last) spans.add(plain(text.substring(last, start)));
      final current = _currentLeft;
      _currentLeft = false;
      spans.add(
        TextSpan(
          text: text.substring(start, end),
          style: TextStyle(
            backgroundColor: tint.withValues(alpha: current ? 0.62 : 0.26),
          ),
        ),
      );
      last = end;
    }
    if (last < text.length) spans.add(plain(text.substring(last)));
    return spans;
  }
}

/// The messages that hold [query], oldest first, as message keys (`m:<id>`): a message's text
/// and the text of its blocks, the messages of an agents' discussion included.
List<String> findHits(List<TimelineItem> items, String query) {
  final q = foldForFind(query).trim();
  if (q.isEmpty) return const [];
  return [
    for (final item in items)
      if (item is MessageItem && _matches(item.message, q))
        item.key
      else if (item is DiscussionItem)
        for (final l in item.lines)
          if (_matches(l.message, q)) 'm:${l.message.id}',
  ];
}

bool _matches(Message m, String q) {
  if (m.role == 'tool' || m.hidden) return false;
  if (foldForFind(m.content).contains(q)) return true;
  for (final b in m.blocks) {
    final text = b.raw['text'];
    if (text is String && foldForFind(text).contains(q)) return true;
  }
  return false;
}

/// «البحث في المحادثة» in the header's place: a pill with the field, «n من m», older and newer,
/// and a close circle. Enter steps to the older hit.
class ChatFindBar extends StatelessWidget {
  const ChatFindBar({
    super.key,
    required this.controller,
    required this.hits,
    required this.at,
    required this.onChanged,
    required this.onStep,
    required this.onClose,
  });

  final TextEditingController controller;
  final int hits;
  final int at;
  final ValueChanged<String> onChanged;

  /// -1 for the older hit, 1 for the newer.
  final ValueChanged<int> onStep;
  final VoidCallback onClose;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final l10n = context.l10n;
    final count = hits > 0
        ? l10n.t('conv_findCount', [at + 1, hits])
        : controller.text.trim().isEmpty
        ? ''
        : l10n.t('conv_findNone');
    Widget step(IconData icon, String label, int d) => LnTappable(
      onTap: hits > 1 ? () => onStep(d) : null,
      semanticLabel: label,
      child: SizedBox.square(
        dimension: 34,
        child: Icon(
          icon,
          size: 18,
          color: hits > 1 ? c.fg : c.fg.withValues(alpha: 0.35),
        ),
      ),
    );
    return Semantics(
      container: true,
      child: Row(
        children: [
          Expanded(
            child: Container(
              height: 44,
              padding: const EdgeInsetsDirectional.only(start: 14, end: 4),
              decoration: ShapeDecoration(
                color: c.chromeCircle,
                shape: StadiumBorder(side: ln.chromeRim),
                shadows: ln.chromeShadow,
              ),
              child: Row(
                children: [
                  Icon(FIcons.search, size: 18, color: c.fgMuted),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Material(
                      type: MaterialType.transparency,
                      child: TextField(
                        controller: controller,
                        autofocus: true,
                        onChanged: onChanged,
                        onSubmitted: (_) => onStep(-1),
                        style: ln.text.body.copyWith(color: c.fg),
                        cursorColor: c.brand,
                        textInputAction: TextInputAction.search,
                        maxLines: 1,
                        decoration: InputDecoration.collapsed(
                          hintText: l10n.t('conv_find'),
                          hintStyle: ln.text.body.copyWith(color: c.fgSubtle),
                        ),
                      ),
                    ),
                  ),
                  if (count.isNotEmpty)
                    Semantics(
                      liveRegion: true,
                      child: Text(
                        count,
                        style: ln.text.footnote.copyWith(color: c.fgMuted),
                      ),
                    ),
                  step(FIcons.chevronUp, l10n.t('conv_findOlder'), -1),
                  step(FIcons.chevronDown, l10n.t('conv_findNewer'), 1),
                ],
              ),
            ),
          ),
          const SizedBox(width: 2),
          CircleIconButton(
            icon: const Icon(FIcons.x),
            semanticLabel: l10n.t('conv_findClose'),
            onTap: onClose,
          ),
        ],
      ),
    );
  }
}
