// Shared pieces of the conversation's cards, composed from the Lonora kit: the kicker,
// label/value fact rows and evidence lines.
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../design/design.dart';
import '../../l10n/l10n.dart';

/// A small heading line above a card's title (the card's kind, as the web kicker).
class CardKicker extends StatelessWidget {
  const CardKicker({super.key, required this.text, this.icon, this.trailing});

  final String text;
  final IconData? icon;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    return Row(
      children: [
        if (icon != null) ...[
          Icon(icon, size: 15, color: c.fgMuted),
          const SizedBox(width: 6),
        ],
        Expanded(
          child: Text(
            text,
            style: ln.text.footnoteStrong.copyWith(color: c.fgMuted),
          ),
        ),
        if (trailing != null) ...[const SizedBox(width: 8), trailing!],
      ],
    );
  }
}

/// One label / value row; a number, ticker or ticket reads left to right inside Arabic.
class FactRow {
  const FactRow(this.label, this.value, {this.ltr = false});
  final String label;
  final String value;
  final bool ltr;
}

class FactRows extends StatelessWidget {
  const FactRows({super.key, required this.rows});
  final List<FactRow> rows;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    return LayoutBuilder(
      builder: (context, constraints) =>
          _rows(context, ln, c, constraints.maxWidth),
    );
  }

  Widget _rows(
    BuildContext context,
    LnThemeData ln,
    LnPalette c,
    double width,
  ) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        for (var i = 0; i < rows.length; i++)
          MergeSemantics(
            child: Padding(
              padding: EdgeInsets.only(top: i == 0 ? 0 : 6),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: Text(
                      rows[i].label,
                      style: ln.text.caption.copyWith(color: c.fgMuted),
                    ),
                  ),
                  const SizedBox(width: LnSpace.sm),
                  // The value hugs the row's end and wraps past 60 % of it.
                  ConstrainedBox(
                    constraints: BoxConstraints(maxWidth: width * 0.6),
                    child: Text(
                      rows[i].ltr ? ltr(rows[i].value) : rows[i].value,
                      textAlign: TextAlign.end,
                      style: ln.text.captionStrong.copyWith(color: c.fg),
                    ),
                  ),
                ],
              ),
            ),
          ),
      ],
    );
  }
}

/// ok, wait, warn, bad or plain.
typedef EvidenceTone = String;

/// A status or evidence line: an icon in the tone's colour and the text.
class EvidenceLine extends StatelessWidget {
  const EvidenceLine({
    super.key,
    required this.tone,
    required this.icon,
    required this.child,
  });

  final EvidenceTone tone;
  final IconData icon;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final accent = switch (tone) {
      'ok' => c.success,
      'warn' => c.warning,
      'bad' => c.error,
      _ => c.fgMuted,
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: tone == 'plain' || tone == 'wait'
            ? c.fill1
            : accent.withValues(alpha: c.isDark ? 0.16 : 0.1),
        borderRadius: const BorderRadius.all(Radius.circular(LnRadius.field)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Icon(icon, size: 16, color: accent),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: DefaultTextStyle.merge(
              style: ln.text.footnote.copyWith(color: c.fg),
              child: child,
            ),
          ),
        ],
      ),
    );
  }
}

IconData toneIcon(EvidenceTone tone) => switch (tone) {
  'ok' => FIcons.check,
  'wait' => FIcons.hourglass,
  'warn' => FIcons.triangleAlert,
  _ => FIcons.x,
};
