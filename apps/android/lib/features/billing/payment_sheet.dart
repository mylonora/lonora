// The payment sheet (11 §11.6.3, 07 §4.10.4): what is paid, the wallet with Copy and its QR
// code on «TRON (TRC-20)», then the transfer id. The transfer id is the only payment input the
// app takes, and the only wallet it shows is the validated `payment.wallet` of `GET /billing`.
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:qr/qr.dart';

import '../../core/api/api_error.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import 'billing_api.dart';
import 'billing_strings.dart';

const tronNetwork = 'TRON (TRC-20)';

/// Opens the sheet for the subscription ([option] null) or a top-up [option]. Returns the
/// submitted payment.
Future<BillingPayment?> showPaymentSheet(
  BuildContext context,
  BillingState state, {
  TopUpOption? option,
}) {
  registerBillingStrings(context.l10n);
  return showLnSheet<BillingPayment>(
    context,
    title: context.t('bl_pay'),
    builder: (_) => PaymentSheet(state: state, option: option),
  );
}

class PaymentSheet extends StatefulWidget {
  const PaymentSheet({super.key, required this.state, this.option});

  final BillingState state;
  final TopUpOption? option;

  @override
  State<PaymentSheet> createState() => _PaymentSheetState();
}

class _PaymentSheetState extends State<PaymentSheet> {
  final _tx = TextEditingController();
  int _step = 0;
  bool _sending = false;
  String? _error;

  @override
  void dispose() {
    _tx.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final tx = normalizeTx(_tx.text);
    if (tx == null || _sending) return;
    setState(() {
      _sending = true;
      _error = null;
    });
    try {
      final option = widget.option;
      final payment = await submitPayment(
        kind: option == null ? 'subscription' : 'topup',
        optionId: option?.id,
        tx: tx,
      );
      if (mounted) Navigator.of(context).pop(payment);
    } catch (e) {
      if (!mounted) return;
      final l10n = context.l10n;
      setState(() {
        _sending = false;
        _error = e is ApiError && !e.isNetwork
            ? l10n.t(paymentErrorKey(e.code))
            : l10n.errorText(null);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final ln = context.ln;
    final c = ln.colors;
    final option = widget.option;
    final wallet = widget.state.wallet;
    final price = option?.priceUsd ?? widget.state.subscriptionPriceUsd;

    final Widget body = switch (_step) {
      0 => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            l10n.t(option == null ? 'bl_kindSubscription' : 'bl_kindTopUp'),
            style: ln.text.title.copyWith(color: c.fg),
          ),
          const SizedBox(height: LnSpace.xxs),
          Text(
            ltr(l10n.t('bl_payAmount', [money(price)])),
            style: ln.text.largeTitle.copyWith(color: c.fg),
          ),
          if (option != null)
            Text(
              l10n.t('bl_credit', [ltr(money(option.creditUsd))]),
              style: ln.text.footnote.copyWith(color: c.fgMuted),
            ),
          const SizedBox(height: LnSpace.lg),
          if (wallet == null)
            Text(
              l10n.t('bl_unavailable'),
              style: ln.text.body.copyWith(color: c.fgMuted),
            )
          else
            BlockButton(
              label: l10n.t('bl_next'),
              onPressed: () => setState(() => _step = 1),
            ),
        ],
      ),
      1 => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Center(child: WalletQr(data: wallet!, size: 184)),
          const SizedBox(height: LnSpace.md),
          Text(
            l10n.t('bl_wallet'),
            style: ln.text.footnote.copyWith(color: c.fgMuted),
          ),
          Text(
            wallet,
            textDirection: TextDirection.ltr,
            style: ln.text.body.copyWith(color: c.fg),
          ),
          const SizedBox(height: LnSpace.xs),
          BlockButton(
            label: l10n.t('bl_copy'),
            icon: FIcons.copy,
            variant: BlockButtonVariant.secondary,
            onPressed: () {
              Clipboard.setData(ClipboardData(text: wallet));
              LnToast.show(context, l10n.t('bl_walletCopied'));
            },
          ),
          const SizedBox(height: LnSpace.md),
          Text(
            '${l10n.t('bl_network')}: ${ltr(tronNetwork)}',
            style: ln.text.footnoteStrong.copyWith(color: c.fg),
          ),
          Text(
            l10n.t('bl_networkOnly'),
            style: ln.text.footnote.copyWith(color: c.warning),
          ),
          const SizedBox(height: LnSpace.lg),
          BlockButton(
            label: l10n.t('bl_next'),
            onPressed: () => setState(() => _step = 2),
          ),
        ],
      ),
      _ => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          LnTextField(
            controller: _tx,
            label: l10n.t('bl_tx'),
            hint: l10n.t('bl_txHint'),
            error: _error,
            enabled: !_sending,
            autocorrect: false,
            enableSuggestions: false,
            enableIMEPersonalizedLearning: false,
            textDirection: TextDirection.ltr,
            hintTextDirection: TextDirection.ltr,
            onChanged: (_) => setState(() => _error = null),
          ),
          const SizedBox(height: LnSpace.lg),
          BlockButton(
            label: l10n.t('bl_submit'),
            loading: _sending,
            onPressed: normalizeTx(_tx.text) == null || _sending
                ? null
                : _submit,
          ),
        ],
      ),
    };

    return SingleChildScrollView(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          body,
          if (_step > 0) ...[
            const SizedBox(height: LnSpace.xs),
            BlockButton(
              label: l10n.t('bl_back'),
              variant: BlockButtonVariant.secondary,
              onPressed: _sending ? null : () => setState(() => _step -= 1),
            ),
          ],
        ],
      ),
    );
  }
}

/// [data] as a QR code, dark modules on white so any wallet app can scan it in either theme.
class WalletQr extends StatelessWidget {
  const WalletQr({super.key, required this.data, required this.size});

  final String data;
  final double size;

  @override
  Widget build(BuildContext context) {
    final image = QrImage(
      QrCode(
        payload: QrPayload.fromString(data),
        errorCorrectLevel: QrErrorCorrectLevel.medium,
      ),
    );
    return Semantics(
      image: true,
      label: data,
      child: Container(
        padding: const EdgeInsets.all(LnSpace.sm),
        decoration: const BoxDecoration(
          color: Color(0xFFFFFFFF),
          borderRadius: BorderRadius.all(Radius.circular(LnRadius.card)),
        ),
        child: CustomPaint(size: Size.square(size), painter: _QrPainter(image)),
      ),
    );
  }
}

class _QrPainter extends CustomPainter {
  _QrPainter(this.image);

  final QrImage image;

  @override
  void paint(Canvas canvas, Size size) {
    final n = image.moduleCount;
    final cell = size.width / n;
    final paint = Paint()..color = const Color(0xFF000000);
    final path = Path();
    for (var r = 0; r < n; r++) {
      for (var col = 0; col < n; col++) {
        if (image.isDark(r, col)) {
          path.addRect(Rect.fromLTWH(col * cell, r * cell, cell, cell));
        }
      }
    }
    canvas.drawPath(path, paint);
  }

  @override
  bool shouldRepaint(_QrPainter old) => old.image != image;
}
