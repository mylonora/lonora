// A helper the agent started for a side task (a `subagent` block, 11 §11.5): its name, how it
// stands, and Stop while it works. Its result comes back as the agent's next reply. The name is
// the job the agent gave it, in the agent's words, so it wears the agent's mark.
import 'package:async_redux/async_redux.dart';
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../../core/json.dart';
import '../../../core/models/models.dart';
import '../../../design/design.dart';
import '../../../l10n/l10n.dart';
import '../conversation_actions.dart';

class HelperCard extends StatelessWidget {
  const HelperCard({super.key, required this.block, this.ink});

  final RowBlock block;
  final Color? ink;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final raw = block.raw;
    final status = asStr(raw['status']);
    final runId = asStr(raw['run_id']);
    final error = asString(raw['error']);
    final running = status == 'running';
    final (label, tone) = switch (status) {
      'running' => (context.t('blk_helperRunning'), c.brand),
      'completed' => (context.t('blk_helperDone'), c.successText),
      _ => (context.t('blk_helperFailed'), c.error),
    };
    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 313),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
        decoration: ShapeDecoration(
          color: c.fg.withValues(alpha: 0.03),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(20),
            side: BorderSide(color: c.border),
          ),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            Row(
              children: [
                Icon(FIcons.bot, size: 16, color: c.fgMuted),
                const SizedBox(width: 8),
                Expanded(
                  child: AgentWords(
                    asStr(raw['name']),
                    ink: ink,
                    maxLines: 1,
                    style: ln.text.footnoteStrong,
                  ),
                ),
                const SizedBox(width: 8),
                _Badge(label: label, tone: tone),
                if (running && runId.isNotEmpty) ...[
                  const SizedBox(width: 6),
                  LnTappable(
                    onTap: () => context.dispatch(
                      ConversationRunControlAction(runId, 'cancel'),
                    ),
                    semanticLabel: context.t('blk_helperStop'),
                    excludeChildSemantics: true,
                    child: Container(
                      height: 30,
                      padding: const EdgeInsets.symmetric(horizontal: 12),
                      decoration: ShapeDecoration(
                        color: c.surface,
                        shape: StadiumBorder(side: BorderSide(color: c.border)),
                      ),
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Icon(FIcons.square, size: 12, color: c.fg),
                          const SizedBox(width: 6),
                          Text(
                            context.t('blk_helperStop'),
                            style: ln.text.footnote.copyWith(color: c.fg),
                          ),
                        ],
                      ),
                    ),
                  ),
                ],
              ],
            ),
            if (error != null && error.isNotEmpty && !running) ...[
              const SizedBox(height: 4),
              Text(error, style: ln.text.footnote.copyWith(color: c.fgMuted)),
            ],
          ],
        ),
      ),
    );
  }
}

class _Badge extends StatelessWidget {
  const _Badge({required this.label, required this.tone});

  final String label;
  final Color tone;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: ShapeDecoration(
        color: tone.withValues(alpha: 0.14),
        shape: const StadiumBorder(),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 6,
            height: 6,
            decoration: BoxDecoration(color: tone, shape: BoxShape.circle),
          ),
          const SizedBox(width: 6),
          Text(label, style: ln.text.small.copyWith(color: tone)),
        ],
      ),
    );
  }
}
