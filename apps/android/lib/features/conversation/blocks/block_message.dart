// A protocol 2 message with more than text: its text blocks share one bubble, and every other
// block draws its own widget in order (11 §11.5). Hidden and unknown kinds draw nothing.
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:go_router/go_router.dart';

import '../../../app/routes.dart';
import '../../../core/json.dart';
import '../../../core/models/models.dart';
import '../../../design/design.dart';
import '../../../l10n/l10n.dart';
import '../../cards/card_parts.dart';
import '../../pages/page_card.dart';
import '../../voice/call_request_card.dart';
import '../conversation_timeline.dart' show plainLine;
import '../message_widgets.dart';
import 'app_card.dart';
import 'ask_card.dart';
import 'blocks_strings.dart';
import 'helper_card.dart';

/// True when [m] has a block that is not drawn as bubble text.
bool hasOwnBlockViews(Message m) =>
    m.blocks.any((b) => b is! TextBlock && b is! StepsBlock);

class BlockMessage extends StatelessWidget {
  const BlockMessage({
    super.key,
    required this.message,
    required this.threadId,
    required this.textBubble,
    this.artifacts = const {},
    this.newestPages = const {},
  });

  final Message message;
  final String threadId;

  /// The message's text blocks drawn as its usual bubble.
  final Widget Function(Message textOnly) textBubble;
  final Map<String, Json> artifacts;

  /// Each page's newest card in the thread (`newestPageCards`); an older one is its title alone.
  final Map<String, String> newestPages;

  @override
  Widget build(BuildContext context) {
    registerBlockStrings(context.l10n);
    final children = <Widget>[];
    final text = <MessageBlock>[];
    void flushText() {
      if (text.isEmpty) return;
      children.add(
        textBubble(
          Message.fromJson({
            ...message.raw,
            'blocks': [for (final b in text) b.raw],
          }),
        ),
      );
      text.clear();
    }

    for (final block in message.blocks) {
      if (block is TextBlock) {
        text.add(block);
        continue;
      }
      flushText();
      final view = _view(context, block);
      if (view != null) children.add(view);
    }
    flushText();
    return Column(
      crossAxisAlignment: message.fromOwner
          ? CrossAxisAlignment.end
          : CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        for (final (i, child) in children.indexed)
          Padding(
            padding: EdgeInsets.only(top: i == 0 ? 0 : LnSpace.sameSenderGap),
            child: child,
          ),
      ],
    );
  }

  Widget? _view(BuildContext context, MessageBlock block) {
    final l10n = context.l10n;
    Widget row(IconData icon, String label) => InlineEventRow(
      icon: Icon(icon),
      label: plainLine(label),
      alignment: InlineEventAlignment.start,
      showChevron: false,
      maxLines: 3,
    );
    return switch (block) {
      AskBlock() => Align(
        alignment: AlignmentDirectional.centerStart,
        child: AskCard(
          block: block,
          threadId: threadId,
          messageId: message.id,
          runId: message.runId,
        ),
      ),
      CardBlock() => ActionCard(
        body: FactRows(rows: [for (final l in block.lines) FactRow(l.k, l.v)]),
      ),
      FileBlock() => AttachmentView(
        artifactId: block.artifactId,
        artifact: artifacts[block.artifactId],
      ),
      TradeReceiptBlock() => ActionCard(
        body: FactRows(
          rows: [
            FactRow(l10n.t('blk_account'), asStr(block.raw['account_label'])),
            FactRow(
              l10n.t('blk_symbol'),
              asStr(block.raw['symbol']),
              ltr: true,
            ),
            for (final (key, label) in const [
              ('volume', 'blk_volume'),
              ('price', 'blk_price'),
              ('stop_loss', 'blk_stopLoss'),
              ('take_profit', 'blk_takeProfit'),
              ('broker_ticket', 'blk_ticket'),
            ])
              if (block.raw[key] != null)
                FactRow(l10n.t(label), '${block.raw[key]}', ltr: true),
          ],
        ),
      ),
      BillingNoticeBlock() => BillingNoticeRow(block: block),
      PageBlock() => PageCard(
        block: block,
        threadId: threadId,
        superseded:
            (newestPages[block.pageId] ?? '${message.id}:${block.version}') !=
            '${message.id}:${block.version}',
      ),
      AppBlock() =>
        block.artifactId.isEmpty
            ? row(FIcons.appWindow, block.server)
            : AppCard(block: block, threadId: threadId),
      ChartBlock() => row(FIcons.chartLine, block.name),
      MetaBlock() => row(FIcons.info, block.text),
      RowBlock() when block.kind == 'subagent' => Align(
        alignment: AlignmentDirectional.centerStart,
        child: HelperCard(block: block),
      ),
      RowBlock() when block.kind == 'voice_call' => row(
        FIcons.phone,
        voiceCallLine(l10n, block.raw),
      ),
      RowBlock() =>
        block.text.isEmpty ? null : row(FIcons.circleDot, block.text),
      CallRequestBlock() => Align(
        alignment: AlignmentDirectional.centerStart,
        child: CallRequestCard(
          block: block,
          threadId: threadId,
          agentId: message.agentId,
        ),
      ),
      GenericCardBlock() ||
      HiddenBlock() ||
      StepsBlock() ||
      UnknownBlock() ||
      TextBlock() => null,
    };
  }
}

/// A billing hold's notice in the chat: the catalog sentence and one way out.
class BillingNoticeRow extends StatelessWidget {
  const BillingNoticeRow({super.key, required this.block});
  final BillingNoticeBlock block;

  @override
  Widget build(BuildContext context) {
    registerBlockStrings(context.l10n);
    final l10n = context.l10n;
    final c = context.ln.colors;
    final subscription = block.reason == 'subscription';
    return ActionCard(
      semanticLabel: l10n.t(billingNoticeKey(block.reason, block.stopped)),
      body: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(FIcons.triangleAlert, size: 18, color: c.warning),
          const SizedBox(width: LnSpace.sm),
          Expanded(
            child: Text(l10n.t(billingNoticeKey(block.reason, block.stopped))),
          ),
        ],
      ),
      actions: [
        BlockButton(
          label: l10n.t(subscription ? 'blk_renew' : 'blk_topUp'),
          variant: BlockButtonVariant.secondary,
          onPressed: () => context.push(Routes.billing),
        ),
      ],
    );
  }
}
