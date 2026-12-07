// The billing-hold banner (11 §11.6.3, D.5): while Lonora is paused for an empty balance or an
// ended subscription, a strip that cannot be dismissed sits above the Chats, conversation and
// agent screens, with Top up or Renew. Everything else on those screens stays usable.
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:go_router/go_router.dart';

import '../../app/routes.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import 'billing_api.dart';
import 'billing_strings.dart';

/// [child] under the hold banner. The banner takes the top inset (status bar) while it shows,
/// so the child's own header starts under it.
class HoldBannerFrame extends StatefulWidget {
  const HoldBannerFrame({super.key, required this.child});

  final Widget child;

  @override
  State<HoldBannerFrame> createState() => _HoldBannerFrameState();
}

class _HoldBannerFrameState extends State<HoldBannerFrame> {
  @override
  void initState() {
    super.initState();
    billingStore.start();
  }

  @override
  Widget build(BuildContext context) => ValueListenableBuilder<BillingState?>(
    valueListenable: billingStore.state,
    builder: (context, state, child) {
      final reason = state?.holdReason;
      if (reason != 'balance' && reason != 'subscription') return child!;
      return Column(
        children: [
          HoldBanner(reason: reason!),
          Expanded(
            child: MediaQuery.removePadding(
              context: context,
              removeTop: true,
              child: child!,
            ),
          ),
        ],
      );
    },
    child: widget.child,
  );
}

class HoldBanner extends StatelessWidget {
  const HoldBanner({super.key, required this.reason});

  /// `balance` or `subscription`.
  final String reason;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    registerBillingStrings(l10n);
    final ln = context.ln;
    final c = ln.colors;
    final subscription = reason == 'subscription';
    final action = l10n.t(subscription ? 'bl_renew' : 'bl_topUp');
    return Container(
      width: double.infinity,
      color: c.inverseSurface,
      padding: EdgeInsetsDirectional.only(
        top: MediaQuery.paddingOf(context).top + LnSpace.xs,
        bottom: LnSpace.xs,
        start: LnSpace.md,
        end: LnSpace.xs,
      ),
      child: Semantics(
        liveRegion: true,
        child: Row(
          children: [
            Icon(FIcons.triangleAlert, size: 18, color: c.warning),
            const SizedBox(width: LnSpace.sm),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    l10n.t(
                      subscription ? 'bl_holdSubscription' : 'bl_holdBalance',
                    ),
                    style: ln.text.footnoteStrong.copyWith(color: c.onInverse),
                  ),
                  Text(
                    l10n.t('bl_holdKept'),
                    style: ln.text.small.copyWith(color: c.onInverseMuted),
                  ),
                ],
              ),
            ),
            LnTappable(
              onTap: () => context.push(Routes.billing),
              semanticLabel: action,
              child: ConstrainedBox(
                constraints: const BoxConstraints(minHeight: 44, minWidth: 44),
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: LnSpace.sm),
                  child: Center(
                    widthFactor: 1,
                    child: Text(
                      action,
                      style: ln.text.footnoteStrong.copyWith(color: c.warning),
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
