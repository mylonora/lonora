// Pieces of the Market tab, composed from the kit's explore components
// (design/components/explore.dart: tile strips of a 296 × 128 wide card and 144 dp tiles, "… ›"
// section headers, full-width recommendation cards) and filled with Lonora's own market records.
// Colours are palette tokens; numbers read left to right in both languages.
import 'package:flutter/widgets.dart';

import '../../design/design.dart';
import '../../l10n/l10n.dart';
import 'market_data.dart';

/// A Lucide icon in the 32 dp illustration slot of a [RecommendationCard], tinted.
class CardIcon extends StatelessWidget {
  const CardIcon(this.icon, {super.key, this.color});

  final IconData icon;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final c = context.ln.colors;
    final tint = color ?? c.fgMuted;
    return Container(
      width: LnSize.recIllustration,
      height: LnSize.recIllustration,
      decoration: BoxDecoration(
        color: tint.withValues(alpha: 0.14),
        borderRadius: const BorderRadius.all(
          Radius.circular(LnRadius.iconTile),
        ),
      ),
      child: Icon(icon, size: 18, color: tint),
    );
  }
}

/// One label · value line of a facts list (quote, instrument, an order's review), the value left
/// to right; one semantics node per line.
class FactRow extends StatelessWidget {
  const FactRow({super.key, required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    return Semantics(
      container: true,
      label: '$label: $value',
      excludeSemantics: true,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        // The value's box ends at the card's end edge (the label's unused room goes between).
        child: Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Flexible(
              child: Text(
                label,
                style: ln.text.caption.copyWith(color: c.fgMuted),
              ),
            ),
            const SizedBox(width: 12),
            // The value hugs that edge whatever its own direction.
            Expanded(
              child: Align(
                alignment: AlignmentDirectional.centerEnd,
                child: Text(
                  value,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  textDirection: readingDirection(value) ?? TextDirection.ltr,
                  style: ln.text.captionStrong.copyWith(color: c.fg),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// A grouped block of [FactRow]s on the light fill (24 dp radius).
class FactsCard extends StatelessWidget {
  const FactsCard({super.key, required this.children, this.title});

  final String? title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    return Container(
      padding: const EdgeInsetsDirectional.fromSTEB(16, 10, 16, 10),
      decoration: BoxDecoration(
        color: c.fill1,
        borderRadius: const BorderRadius.all(Radius.circular(LnRadius.card)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (title != null)
            Padding(
              padding: const EdgeInsets.only(top: 4, bottom: 4),
              child: Text(
                title!,
                style: ln.text.footnoteStrong.copyWith(color: c.fgMuted),
              ),
            ),
          ...children,
        ],
      ),
    );
  }
}

/// The calendar event line: time, currency, event, actual or forecast; the impact as a dot.
class CalendarRow extends StatelessWidget {
  const CalendarRow({super.key, required this.event, required this.time});

  final CalendarEvent event;
  final String time;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final impact = event.impact.toLowerCase();
    final dot = impact.startsWith('high')
        ? c.negative
        : impact.startsWith('med')
        ? c.warning
        : c.fgSubtle;
    final value = event.actual ?? event.forecast ?? '—';
    return Padding(
      padding: const EdgeInsetsDirectional.fromSTEB(24, 8, 24, 8),
      child: Row(
        children: [
          Container(
            width: 8,
            height: 8,
            decoration: BoxDecoration(color: dot, shape: BoxShape.circle),
          ),
          const SizedBox(width: 12),
          // The time sits at the start of its column (beside the dot) in both directions.
          SizedBox(
            width: 92,
            child: Align(
              alignment: AlignmentDirectional.centerStart,
              child: Text(
                time,
                maxLines: 1,
                textDirection: TextDirection.ltr,
                style: ln.text.footnote.copyWith(color: c.fgMuted),
              ),
            ),
          ),
          Text(
            event.currency,
            textDirection: TextDirection.ltr,
            style: ln.text.footnoteStrong.copyWith(color: c.fg),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              event.name,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              textDirection: readingDirection(event.name),
              // Beside the currency in both directions: the name reads in its own direction
              // but sits at the row's start.
              textAlign: Directionality.of(context) == TextDirection.rtl
                  ? TextAlign.right
                  : TextAlign.left,
              style: ln.text.caption.copyWith(color: c.fg),
            ),
          ),
          const SizedBox(width: 8),
          Text(
            value,
            textDirection: TextDirection.ltr,
            style: ln.text.footnoteStrong.copyWith(color: c.fg),
          ),
        ],
      ),
    );
  }
}
