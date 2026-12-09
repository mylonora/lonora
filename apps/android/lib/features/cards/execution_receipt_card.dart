// The Execution Receipt (apps/mobile/components/execution-receipt.tsx) as the `trade_receipt`
// block of a system message carries it (11 §3.5.1), laid out like the kit's ScheduleCard: a
// bordered icon tile, the kicker «إيصال التنفيذ · SYMBOL», the action as the title, a hairline
// divider, the broker's own facts as label / value rows and the broker-confirmed line. The server
// posts it only for an operation the broker confirmed and the block says nothing of a read-back,
// so the card never claims the account was verified. A receipt has no buttons.
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../core/json.dart';
import '../../core/models/blocks.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../conversation/blocks/blocks_strings.dart';
import 'card_parts.dart';

class ExecutionReceiptCard extends StatelessWidget {
  const ExecutionReceiptCard({super.key, required this.block, this.width});

  final TradeReceiptBlock block;
  final double? width;

  @override
  Widget build(BuildContext context) {
    registerBlockStrings(context.l10n);
    final ln = context.ln;
    final c = ln.colors;
    final l10n = context.l10n;
    final raw = block.raw;
    final account = [
      asStr(raw['account_label']),
      if (raw['simulation'] == true) l10n.t('blk_simulation'),
    ].where((part) => part.isNotEmpty).join(dotSeparator);
    final rows = <FactRow>[
      if (account.isNotEmpty) FactRow(l10n.t('blk_account'), account),
      for (final (key, label) in const [
        ('volume', 'blk_volume'),
        ('price', 'blk_price'),
        ('stop_loss', 'blk_stopLoss'),
        ('take_profit', 'blk_takeProfit'),
        ('broker_ticket', 'blk_ticket'),
      ])
        if (raw[key] != null) FactRow(l10n.t(label), '${raw[key]}', ltr: true),
    ];
    final title = orderLineAction({'action': raw['action']}, l10n.lang).label;
    final symbol = asStr(raw['symbol']);
    return SizedBox(
      width: width ?? ActionCard.widthFor(MediaQuery.sizeOf(context).width),
      child: Semantics(
        container: true,
        label: l10n.t('executionReceipt'),
        child: LnCardSurface(
          child: Padding(
            padding: const EdgeInsets.all(LnSpace.cardPadding),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              mainAxisSize: MainAxisSize.min,
              children: [
                Row(
                  children: [
                    Container(
                      width: LnSize.iconTile,
                      height: LnSize.iconTile,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(
                        color: c.surface,
                        borderRadius: const BorderRadius.all(
                          Radius.circular(LnRadius.iconTile),
                        ),
                        border: Border.all(color: c.border),
                      ),
                      child: Icon(
                        FIcons.receiptText,
                        size: LnSize.chromeIcon,
                        color: c.fg,
                      ),
                    ),
                    const SizedBox(width: LnSpace.sm),
                    Expanded(
                      child: Text(
                        symbol.isEmpty
                            ? l10n.t('executionReceipt')
                            // The dot never ends or starts a wrapped line.
                            : '${l10n.t('executionReceipt')} · ${ltr(symbol)}',
                        style: ln.text.footnoteStrong.copyWith(
                          color: c.fgMuted,
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                Text(title, style: ln.text.title.copyWith(color: c.fg)),
                const SizedBox(height: LnSpace.sm),
                Container(height: 1, color: c.border),
                if (rows.isNotEmpty) ...[
                  const SizedBox(height: LnSpace.sm),
                  FactRows(rows: rows),
                ],
                const SizedBox(height: LnSpace.sm),
                Semantics(
                  liveRegion: true,
                  child: EvidenceLine(
                    tone: 'ok',
                    icon: toneIcon('ok'),
                    child: Text(l10n.t('confirmedByBroker')),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
