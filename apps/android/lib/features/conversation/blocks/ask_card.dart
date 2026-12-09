// A protocol 2 ask (11 §11.5): a question with choices, an approval (Allow once, Always allow,
// Deny), a trade approval with the order's facts, a settle card for an operation whose result
// is unknown, or a secret request. The server's text leads; the agent's own words appear only
// in the detail. A tap waits until the answered card arrives; a billing hold leaves it pending.
import 'package:async_redux/async_redux.dart';
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../../core/json.dart';
import '../../../core/models/models.dart';
import '../../../design/design.dart';
import '../../../l10n/l10n.dart';
import '../../cards/card_parts.dart';
import '../conversation_actions.dart';
import 'blocks_strings.dart';

class AskCard extends StatefulWidget {
  const AskCard({
    super.key,
    required this.block,
    required this.threadId,
    required this.messageId,
    required this.runId,
    this.ink,
  });

  final AskBlock block;
  final String threadId;
  final String messageId;
  final String? runId;

  /// The agent's colour for the mark on its words.
  final Color? ink;

  @override
  State<AskCard> createState() => _AskCardState();
}

class _AskCardState extends State<AskCard> {
  String? _sending;

  @override
  void didUpdateWidget(AskCard old) {
    super.didUpdateWidget(old);
    if (!widget.block.pending) _sending = null;
  }

  String _label(BuildContext context, ({String id, String label}) a) {
    final l10n = context.l10n;
    return switch ((widget.block.type, a.id)) {
      (AskType.approval || AskType.tradeApproval, 'allow') => l10n.t(
        'blk_allow',
      ),
      (AskType.approval || AskType.tradeApproval, 'always') => l10n.t(
        'blk_always',
      ),
      (AskType.approval || AskType.tradeApproval, 'deny') => l10n.t('blk_deny'),
      (AskType.settle, 'executed') => l10n.t('blk_executed'),
      (AskType.settle, 'not_executed') => l10n.t('blk_notExecuted'),
      (AskType.settle, 'unknown') => l10n.t('blk_unknown'),
      _ => a.label,
    };
  }

  Future<void> _answer(String answer) async {
    if (!_canAnswer || _sending != null) return;
    setState(() => _sending = answer);
    final action = AnswerAskAction(
      threadId: widget.threadId,
      runId: widget.runId,
      messageId: widget.messageId,
      answer: answer,
    );
    await context.dispatchAndWait(action);
    if (!mounted) return;
    final code = action.errorCode;
    if (code != null) {
      setState(() => _sending = null);
      LnToast.show(
        context,
        context.l10n.errorText(code),
        kind: code == 'billing_hold' ? LnToastKind.notice : LnToastKind.error,
      );
    } else if (answer == 'unknown') {
      // The server keeps a settle ask pending on «I don't know».
      setState(() => _sending = null);
      LnToast.show(
        context,
        context.t('blk_unknownKept'),
        kind: LnToastKind.notice,
      );
    }
  }

  /// A settle ask is answered without a run; every other ask needs the run it waits in.
  bool get _canAnswer =>
      widget.runId != null || widget.block.type == AskType.settle;

  Future<void> _secret() async {
    final runId = widget.runId;
    if (runId == null) return;
    final value = await showSecretSheet(context, title: widget.block.text);
    if (value == null || value.isEmpty || !mounted) return;
    setState(() => _sending = 'secret');
    final action = AnswerSecretAction(
      threadId: widget.threadId,
      runId: runId,
      messageId: widget.messageId,
      value: value,
    );
    await context.dispatchAndWait(action);
    if (!mounted) return;
    final code = action.errorCode;
    if (code != null) {
      setState(() => _sending = null);
      LnToast.show(
        context,
        context.l10n.errorText(code),
        kind: LnToastKind.error,
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    registerBlockStrings(context.l10n);
    final ln = context.ln;
    final c = ln.colors;
    final l10n = context.l10n;
    final block = widget.block;
    final open = block.pending && _sending == null && _canAnswer;
    final status = block.expired
        ? l10n.t('blk_expired')
        : block.dismissed
        ? l10n.t('blk_dismissed')
        : block.answered
        ? switch (block.answer) {
            'allow' || 'always' => l10n.t('blk_allowed'),
            'deny' => l10n.t('blk_denied'),
            'executed' => l10n.t('blk_executed'),
            'not_executed' => l10n.t('blk_notExecuted'),
            'settled_by_broker' => l10n.t('blk_settledByBroker'),
            final answer? when block.type != AskType.secret => l10n.t(
              'blk_answered',
              [answer],
            ),
            _ => l10n.t('blk_secretSent'),
          }
        : null;
    final detail = block.detail;
    final order = block.tradeOrder;
    final settle = block.settleOperation;
    final body = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        if (order != null) ...[
          _OrderFacts(order: order),
          const SizedBox(height: LnSpace.sm),
        ],
        if (settle != null) ...[
          FactRows(
            rows: [
              FactRow(l10n.t('blk_account'), asStr(settle['account_label'])),
            ],
          ),
          if (asString(settle['summary']) case final summary?) ...[
            const SizedBox(height: 6),
            Text(summary),
          ],
          const SizedBox(height: LnSpace.sm),
        ],
        Text(block.text),
        if (detail != null && detail.isNotEmpty) ...[
          const SizedBox(height: 6),
          if (order != null)
            Text(
              l10n.t('blk_agentWords'),
              style: ln.text.footnote.copyWith(color: c.fgMuted),
            ),
          // A trade's reason and a question's detail are the agent's own words and wear its
          // mark; an approval's arguments and a settle card's facts are the server's and stay
          // plain.
          if (!block.detailIsCode &&
              settle == null &&
              (order != null || block.approvalEffectId == null))
            AgentWords(detail, ink: widget.ink, style: ln.text.caption)
          else
            Text(
              detail,
              style: block.detailIsCode
                  ? ln.text.caption.copyWith(fontFamily: 'monospace')
                  : ln.text.caption.copyWith(color: c.fgMuted),
            ),
        ],
        if (status != null) ...[
          const SizedBox(height: 6),
          Semantics(
            liveRegion: true,
            child: Text(
              status,
              style: ln.text.footnote.copyWith(color: c.fgMuted),
            ),
          ),
        ],
      ],
    );
    final actions = block.type == AskType.secret
        ? [
            if (block.pending)
              BlockButton(
                label: l10n.t('blk_enterSecret'),
                icon: FIcons.keyRound,
                loading: _sending == 'secret',
                variant: BlockButtonVariant.secondary,
                onPressed: open ? _secret : null,
              ),
          ]
        : [
            for (final a in block.actions)
              if (block.pending || block.answer == a.id)
                BlockButton(
                  label: _label(context, a),
                  icon: block.answer == a.id ? FIcons.check : null,
                  loading: _sending == a.id,
                  variant: !block.pending
                      ? BlockButtonVariant.done
                      : a.id == 'deny'
                      ? BlockButtonVariant.secondary
                      : a.id == 'allow'
                      ? BlockButtonVariant.primary
                      : BlockButtonVariant.secondary,
                  // Deny always works, even while another answer is on its way.
                  onPressed: open || (a.id == 'deny' && block.pending)
                      ? () => _answer(a.id)
                      : null,
                ),
          ];
    return ActionCard(semanticLabel: block.text, body: body, actions: actions);
  }
}

class _OrderFacts extends StatelessWidget {
  const _OrderFacts({required this.order});
  final Json order;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    String? number(String key) =>
        asString(order[key]) ?? order[key]?.toString();
    final side = asStr(order['side']);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        if (order['simulation'] == true)
          CardKicker(text: l10n.t('blk_simulation'), icon: FIcons.flaskConical),
        FactRows(
          rows: [
            FactRow(l10n.t('blk_account'), asStr(order['account_label'])),
            FactRow(l10n.t('blk_symbol'), asStr(order['symbol']), ltr: true),
            FactRow(
              l10n.t('blk_side'),
              l10n.t(side == 'sell' ? 'blk_sell' : 'blk_buy'),
            ),
            FactRow(l10n.t('blk_volume'), number('volume') ?? '', ltr: true),
            if (number('entry') case final v?)
              FactRow(l10n.t('blk_entry'), v, ltr: true),
            if (number('stop_loss') case final v?)
              FactRow(l10n.t('blk_stopLoss'), v, ltr: true),
            if (number('take_profit') case final v?)
              FactRow(l10n.t('blk_takeProfit'), v, ltr: true),
          ],
        ),
      ],
    );
  }
}

/// A masked field for a secret ask; the value goes straight to the server and is not kept.
Future<String?> showSecretSheet(
  BuildContext context, {
  required String title,
}) => showLnSheet<String>(
  context,
  builder: (context) => _SecretSheet(title: title),
);

class _SecretSheet extends StatefulWidget {
  const _SecretSheet({required this.title});
  final String title;

  @override
  State<_SecretSheet> createState() => _SecretSheetState();
}

class _SecretSheetState extends State<_SecretSheet> {
  final _field = TextEditingController();

  @override
  void dispose() {
    _field.clear();
    _field.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return Padding(
      padding: const EdgeInsets.all(LnSpace.pageGutter),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(widget.title),
          const SizedBox(height: LnSpace.sm),
          LnTextField(
            controller: _field,
            label: l10n.t('blk_secretField'),
            obscureText: true,
            keyboardType: TextInputType.visiblePassword,
            autocorrect: false,
            enableSuggestions: false,
            enableIMEPersonalizedLearning: false,
            autofocus: true,
          ),
          const SizedBox(height: LnSpace.sm),
          BlockButton(
            label: l10n.t('blk_send'),
            onPressed: () => Navigator.of(context).pop(_field.text),
          ),
        ],
      ),
    );
  }
}
