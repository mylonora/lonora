import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../design/design.dart';
import '../../l10n/l10n.dart';
import 'conversation_strings.dart';

class MemorySavedLine extends StatelessWidget {
  const MemorySavedLine({super.key, required this.entries});

  final List<({String key, String text})> entries;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    registerConversationStrings(l10n);
    final label = l10n.t('conv_memorySaved', [entries.length]);
    final ln = context.ln;
    final color = ln.colors.fgMuted;
    return LnTappable(
      onTap: () => _show(context, label),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: LnSpace.xs),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(FIcons.bookmark, size: 18, color: color),
            const SizedBox(width: 6),
            Flexible(
              child: Text(
                label,
                style: ln.text.footnote.copyWith(color: color),
              ),
            ),
            const SizedBox(width: 2),
            Icon(FIcons.chevronDown, size: 14, color: color),
          ],
        ),
      ),
    );
  }

  Future<void> _show(BuildContext context, String label) async {
    final l10n = context.l10n;
    await showLnSnapSheet<void>(
      context,
      rest: 0.76,
      builder: (context, scroll) {
        final ln = context.ln;
        final c = ln.colors;
        return ListView(
          controller: scroll,
          padding: const EdgeInsets.fromLTRB(20, 12, 20, 32),
          children: [
            Text(l10n.t('conv_memoryTitle'), style: ln.text.display),
            const SizedBox(height: LnSpace.lg),
            Text(label, style: ln.text.caption.copyWith(color: c.fgMuted)),
            const SizedBox(height: LnSpace.md),
            DecoratedBox(
              decoration: BoxDecoration(
                color: c.fill2,
                borderRadius: BorderRadius.circular(24),
              ),
              child: Column(
                children: [
                  for (final (i, entry) in entries.indexed) ...[
                    if (i > 0)
                      SizedBox(height: 1, child: ColoredBox(color: c.border)),
                    Padding(
                      padding: const EdgeInsets.fromLTRB(18, 16, 18, 18),
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Icon(FIcons.bookmarkPlus, size: 24, color: c.success),
                          const SizedBox(width: 14),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  l10n.t('conv_memoryEntrySaved'),
                                  style: ln.text.footnote.copyWith(
                                    color: c.success,
                                  ),
                                ),
                                const SizedBox(height: 6),
                                Text(entry.text, style: ln.text.body),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ],
        );
      },
    );
  }
}
