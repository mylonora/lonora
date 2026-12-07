import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../core/models/blocks.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import 'conversation_strings.dart';

/// A finished reply's steps, folded above it: «تم · 3 خطوات · 9 ث». A tap opens what the run
/// did in place (✓ or ✗ for each tool, repeats merged as ×N, the last six); only the tools'
/// names, never their arguments.
class FinishedSteps extends StatefulWidget {
  const FinishedSteps({super.key, required this.block});

  final StepsBlock block;

  @override
  State<FinishedSteps> createState() => _FinishedStepsState();
}

class _FinishedStepsState extends State<FinishedSteps> {
  bool _open = false;

  static const _shown = 6;

  @override
  Widget build(BuildContext context) {
    registerConversationStrings(context.l10n);
    final ln = context.ln;
    final c = ln.colors;
    final l10n = context.l10n;
    final steps = widget.block.steps;
    final secs = (widget.block.durationMs / 1000).round();
    final took = secs < 60
        ? l10n.t('conv_stepsSeconds', [secs])
        : l10n.t('conv_stepsMinutes', [(secs / 60).round()]);
    final line = [
      l10n.t('conv_stepsDone'),
      if (steps.isNotEmpty) l10n.stepsWord(steps.length),
      if (widget.block.durationMs > 0) took,
    ].join(' · ');
    final muted = ln.text.footnote.copyWith(color: c.fgMuted);
    final groups = groupSteps([
      for (final s in steps) (label: stepLabel(l10n, s.name), status: s.status),
    ]);
    final shown = groups.length > _shown
        ? groups.sublist(groups.length - _shown)
        : groups;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Semantics(
          button: true,
          expanded: _open,
          child: LnTappable(
            onTap: () => setState(() => _open = !_open),
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 4),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(FIcons.check, size: 14, color: c.success),
                  const SizedBox(width: 6),
                  Text(line, style: muted),
                  const SizedBox(width: 2),
                  AnimatedRotation(
                    turns: _open ? 0.5 : 0,
                    duration: LnMotion.medium,
                    child: Icon(FIcons.chevronDown, size: 14, color: c.fgMuted),
                  ),
                ],
              ),
            ),
          ),
        ),
        if (_open && shown.isNotEmpty)
          Container(
            margin: const EdgeInsetsDirectional.only(start: 12, bottom: 6),
            padding: const EdgeInsetsDirectional.only(start: 10),
            decoration: BoxDecoration(
              border: BorderDirectional(
                start: BorderSide(color: c.border, width: 1.5),
              ),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                if (groups.length > shown.length)
                  _row(
                    ln,
                    icon: FIcons.ellipsis,
                    iconColor: c.fgMuted,
                    label: l10n.t('conv_stepsEarlier', [
                      groups.length - shown.length,
                    ]),
                    labelColor: c.fgMuted,
                  ),
                for (final g in shown)
                  _row(
                    ln,
                    icon: g.status == 'failed' ? FIcons.x : FIcons.check,
                    iconColor: g.status == 'failed' ? c.error : c.success,
                    label: g.label,
                    labelColor: c.fgWarm,
                    note: [
                      if (g.count > 1) '×${g.count}',
                      if (g.status == 'failed')
                        '· ${l10n.t('conv_stepFailed')}',
                    ].join(' '),
                  ),
              ],
            ),
          ),
      ],
    );
  }

  Widget _row(
    LnThemeData ln, {
    required IconData icon,
    required Color iconColor,
    required String label,
    required Color labelColor,
    String note = '',
  }) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 3, horizontal: 4),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icon, size: 15, color: iconColor),
        const SizedBox(width: 8),
        Flexible(
          child: Text(
            label,
            style: ln.text.caption.copyWith(color: labelColor),
          ),
        ),
        if (note.isNotEmpty) ...[
          const SizedBox(width: 6),
          Text(note, style: ln.text.caption.copyWith(color: ln.colors.fgMuted)),
        ],
      ],
    ),
  );
}

/// Consecutive calls with the same label and status merged into one line with a count.
List<({String label, String status, int count})> groupSteps(
  List<({String label, String status})> calls,
) {
  final out = <({String label, String status, int count})>[];
  for (final call in calls) {
    final last = out.isEmpty ? null : out.last;
    if (last != null &&
        last.label == call.label &&
        last.status == call.status) {
      out[out.length - 1] = (
        label: last.label,
        status: last.status,
        count: last.count + 1,
      );
    } else {
      out.add((label: call.label, status: call.status, count: 1));
    }
  }
  return out;
}

/// The owner's words for a tool: its family's label, or its own name in plain words.
String stepLabel(L10n l10n, String name) {
  final key = switch (name) {
    'web_search' => 'conv_stepWebSearch',
    'web_fetch' => 'conv_stepWebFetch',
    'shell' => 'conv_stepShell',
    'ask_user' => 'conv_stepAsk',
    'market_quote' => 'conv_stepQuote',
    'market_candles' => 'conv_stepCandles',
    'market_snapshot' => 'conv_stepMarket',
    'account_read' || 'list_accounts' => 'conv_stepAccount',
    'trade_execute' => 'conv_stepTrade',
    'trade_close_positions' => 'conv_stepClose',
    'remember' || 'delete_shared_memory' => 'conv_stepMemory',
    'search_history' || 'read_history' => 'conv_stepHistory',
    'run_subagent' => 'conv_stepSubagent',
    'message_agent' ||
    'handoff_to_agent' ||
    'post_to_group' => 'conv_stepAgent',
    'board_tickets' => 'conv_stepTask',
    'create_child_routine' => 'conv_stepSchedule',
    _ when name.startsWith('browser_') => 'conv_stepBrowser',
    _ when name.startsWith('computer_') => 'conv_stepComputer',
    _ when name.endsWith('_file') || name == 'list_files' => 'conv_stepFiles',
    _ when name.startsWith('ticket_') || name.startsWith('scratchpad_') =>
      'conv_stepTask',
    _ when name.startsWith('schedule_') => 'conv_stepSchedule',
    _ => null,
  };
  if (key != null) return l10n.t(key);
  final words = name.replaceAll(RegExp(r'[_.\-]+'), ' ').trim();
  return words.isEmpty ? l10n.t('conv_stepTool') : words;
}
