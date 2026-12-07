// An MCP server's view of one tool call in the chat (11 §1272, port of Rakazo's mcp-app-card):
// the server's name above the view, which runs in the sandboxed host (mcp_app_host.dart) at the
// height it reports, 80 to 560. A view that cannot be read or does not start draws nothing.
import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../app/deep_links.dart' show SharedPayload, pendingShare;
import '../../../core/models/models.dart';
import '../../../design/design.dart';
import '../../../l10n/l10n.dart';
import '../../../platform/platform_bridge.dart';
import '../../pages/mcp_app_host.dart';
import '../../pages/pages_strings.dart';
import '../../pages/sandboxed_web_view.dart';

class AppCard extends StatefulWidget {
  const AppCard({
    super.key,
    required this.block,
    required this.threadId,
    this.surface,
  });

  final AppBlock block;
  final String threadId;

  /// The WebView in the app; a fake in tests.
  final PageSurface Function()? surface;

  @override
  State<AppCard> createState() => _AppCardState();
}

class _AppCardState extends State<AppCard> {
  late final _host = McpAppHost(block: widget.block, surface: widget.surface)
    ..addListener(_changed)
    ..confirmLink = _confirmLink
    ..openLink = _openLink
    ..onMessage = _message;
  bool _opened = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    registerPagesStrings(context.l10n);
    if (_opened) return;
    _opened = true;
    unawaited(_open());
  }

  Future<void> _open() async {
    String? zone;
    try {
      zone = await PlatformBridge.timeZone();
    } catch (_) {
      // No platform channel (previews and tests).
    }
    if (!mounted) return;
    final c = context.ln.colors;
    await _host.open((
      theme: c.isDark ? 'dark' : 'light',
      locale: context.l10n.lang,
      timeZone: zone ?? 'UTC',
      background: c.bg,
    ));
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  Future<bool> _confirmLink(String url) async {
    if (!mounted) return false;
    final l10n = context.l10n;
    return showLnConfirm(
      context,
      title: l10n.t('pg_openLinkQ'),
      message: url,
      confirmLabel: l10n.t('pg_openLink'),
      cancelLabel: l10n.t('cancelAction'),
    );
  }

  Future<void> _openLink(String url) async {
    try {
      await launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication);
    } catch (_) {
      // No app on this phone opens it.
    }
  }

  void _message(String text) =>
      pendingShare.value = SharedPayload(text: text)
          .withTarget(widget.threadId);

  @override
  void dispose() {
    _host
      ..removeListener(_changed)
      ..dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (_host.failed) return const SizedBox.shrink();
    final ln = context.ln;
    final view = SizedBox(
      height: _host.height,
      child: Stack(
        children: [
          Positioned.fill(
            child: LnSandboxedWebView(surface: _host.surface, taps: _host.taps),
          ),
          if (!_host.started) const Center(child: LnSpinner(size: 22)),
        ],
      ),
    );
    return SizedBox(
      width: ActionCard.widthFor(MediaQuery.sizeOf(context).width),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Padding(
            padding: const EdgeInsetsDirectional.only(
              start: LnSpace.xs,
              bottom: LnSpace.xs,
            ),
            child: Text(
              widget.block.server,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: ln.text.caption.copyWith(color: ln.colors.fgMuted),
            ),
          ),
          if (widget.block.prefersBorder)
            LnCardSurface(child: view)
          else
            ClipRRect(
              borderRadius: const BorderRadius.all(
                Radius.circular(LnRadius.card),
              ),
              child: view,
            ),
        ],
      ),
    );
  }
}
