import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../../state/actions/base.dart';
import '../../state/app_state.dart';
import 'chat_commands.dart';
import 'chat_rows.dart';
import 'chat_widgets.dart';
import 'chats_actions.dart';
import 'chats_strings.dart';

class SnoozedScreen extends StatelessWidget {
  const SnoozedScreen({super.key});

  @override
  Widget build(BuildContext context) {
    registerChatsStrings();
    final shell = context.select((AppState s) => s.shell);
    final rows =
        chatRows(
          shell.orderedAgents,
          shell.groups.values,
          shell.inbox,
        ).where((row) => row.entry?.snoozed == true).toList()..sort(
          (a, b) => a.entry!.snoozedUntil!.compareTo(b.entry!.snoozedUntil!),
        );
    return ColoredBox(
      color: context.ln.colors.bg,
      child: Column(
        children: [
          PageHeader(title: context.t('chats_snoozed')),
          Expanded(
            child: rows.isEmpty
                ? EmptyState(
                    icon: FIcons.clock,
                    title: context.t('chats_noSnoozed'),
                  )
                : ListView(
                    padding: EdgeInsets.only(
                      top: LnSpace.xs,
                      bottom: FloatingTabBar.occupiedHeight(context),
                    ),
                    children: [
                      LnSection(
                        children: [
                          for (final row in rows)
                            LnListTile(
                              leading: ChatRowAvatar(
                                row: row,
                                agents: shell.agents,
                              ),
                              title: row.name,
                              subtitle: context.t('chats_snoozeReturns', [
                                isolate(
                                  formatDate(
                                    'd MMMM, H:mm',
                                    context.l10n.lang,
                                    row.entry!.snoozedUntil!.toLocal(),
                                  ),
                                ),
                              ]),
                              trailingIsAction: true,
                              trailing: LnTappable(
                                onTap: () => runChatsAction(
                                  context,
                                  SnoozeChatAction(row, null),
                                ),
                                child: ConstrainedBox(
                                  constraints: const BoxConstraints(
                                    minHeight: LnSize.minTouch,
                                  ),
                                  child: Center(
                                    widthFactor: 1,
                                    child: Text(context.t('chats_unsnooze')),
                                  ),
                                ),
                              ),
                            ),
                        ],
                      ),
                    ],
                  ),
          ),
        ],
      ),
    );
  }
}
