import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../core/models/blocks.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';

String stepDuration(L10n l10n, int milliseconds) {
  final seconds = (milliseconds / 1000).round();
  return seconds < 60
      ? l10n.t('conv_stepsSeconds', [seconds])
      : l10n.t('conv_stepsMinutes', [(seconds / 60).round()]);
}

IconData stepIcon(String status) => switch (status) {
  'failed' => FIcons.x,
  'called' => FIcons.square,
  _ => FIcons.check,
};

Color stepColor(LnPalette colors, String status) => switch (status) {
  'failed' => colors.error,
  'called' => colors.fgMuted,
  _ => colors.success,
};

Future<void> showRunDetailsSheet(
  BuildContext context,
  StepsBlock block, {
  required String? agentName,
  required int tools,
  required String Function(String) toolLabel,
}) async {
  final l10n = context.l10n;
  final steps = block.steps;
  final heading = block.durationMs > 0
      ? l10n.t('conv_stepsThoughtFor', [stepDuration(l10n, block.durationMs)])
      : l10n.t('conv_stepsSheet');
  final caption = [
    if (agentName != null && agentName.isNotEmpty) isolate(agentName),
    tools == 0 ? l10n.t('conv_stepsWithoutTools') : l10n.stepsWord(tools),
  ].join(' · ');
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
          Text(heading, style: ln.text.display),
          const SizedBox(height: LnSpace.lg),
          Text(caption, style: ln.text.footnote.copyWith(color: c.fgMuted)),
          const SizedBox(height: LnSpace.md),
          for (final (index, step) in steps.indexed)
            Stack(
              children: [
                if (index < steps.length - 1)
                  PositionedDirectional(
                    start: 8,
                    top: 21,
                    bottom: 0,
                    child: ColoredBox(
                      color: c.border,
                      child: const SizedBox(width: 1.5),
                    ),
                  ),
                PositionedDirectional(
                  start: 4,
                  top: 8,
                  child: Container(
                    width: 9,
                    height: 9,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      border: Border.all(color: c.link, width: 1.5),
                    ),
                  ),
                ),
                Padding(
                  padding: const EdgeInsetsDirectional.only(
                    start: 30,
                    bottom: 18,
                  ),
                  child: step.note != null
                      ? Text(
                          step.note!,
                          style: ln.text.body.copyWith(color: c.fgMuted),
                        )
                      : DecoratedBox(
                          decoration: BoxDecoration(
                            color: c.fill2,
                            borderRadius: BorderRadius.circular(10),
                          ),
                          child: Padding(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 10,
                              vertical: 6,
                            ),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Icon(
                                  step.name == 'remember'
                                      ? FIcons.bookmarkPlus
                                      : FIcons.wrench,
                                  size: 16,
                                  color: step.name == 'remember'
                                      ? c.success
                                      : c.fg,
                                ),
                                const SizedBox(width: 8),
                                Flexible(
                                  child: Text(
                                    toolLabel(step.name),
                                    style: ln.text.footnoteStrong.copyWith(
                                      fontFamily:
                                          ln.text.footnoteStrong.fontFamily ??
                                          'monospace',
                                    ),
                                  ),
                                ),
                                if (step.status != 'ok') ...[
                                  const SizedBox(width: 8),
                                  Icon(
                                    stepIcon(step.status),
                                    size: 14,
                                    color: stepColor(c, step.status),
                                  ),
                                ],
                              ],
                            ),
                          ),
                        ),
                ),
              ],
            ),
        ],
      );
    },
  );
}
