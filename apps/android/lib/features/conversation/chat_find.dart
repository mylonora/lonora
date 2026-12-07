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

/// The messages that hold [query], oldest first, as timeline keys: a message's text and the
/// text of its blocks.
List<String> findHits(List<TimelineItem> items, String query) {
  final q = foldForFind(query).trim();
  if (q.isEmpty) return const [];
  return [
    for (final item in items)
      if (item is MessageItem && _matches(item.message, q)) item.key,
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
