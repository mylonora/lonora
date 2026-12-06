// One page, full screen (11 §11.6.2, port of apps/mobile app/page.tsx): the newest version in
// the sandboxed host, following the page: it reads it again when the screen comes back, when
// the `pages` change frame arrives and on Retry. A deleted or revoked page reads as gone. A page
// opened from a chat may put a line into that chat's composer; it never sends.
import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:go_router/go_router.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../app/deep_links.dart' show SharedPayload, pendingShare;
import '../../app/routes.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../../state/realtime.dart';
import '../market/market_kit.dart';
import 'page_host.dart';
import 'pages_strings.dart';
import 'sandboxed_web_view.dart';

class PageScreen extends StatefulWidget {
  const PageScreen({
    super.key,
    required this.pageId,
    this.threadId,
    this.appToken,
    this.surface,
  });

  final String pageId;
  final String? threadId;
  final String? appToken;

  /// The WebView in the app; a fake in tests.
  final PageSurface Function()? surface;

  @override
  State<PageScreen> createState() => _PageScreenState();
}

class _PageScreenState extends State<PageScreen> with WidgetsBindingObserver {
  late final PageHost _host = PageHost(
    pageId: widget.pageId,
    threadId: widget.threadId,
    appToken: widget.appToken,
    surface: widget.surface,
  );
  StreamSubscription<String>? _changes;
  bool _opened = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _host
      ..addListener(_changed)
      ..confirmLink = _confirmLink
      ..openLink = _openLink
      ..onAskFailed = _askFailed
      ..onReply = widget.threadId == null ? null : _reply;
    try {
      _changes = realtime.changes.listen((kind) {
        if (kind == 'pages') unawaited(_host.reload());
      });
    } catch (_) {
      // No realtime controller (previews and tests).
    }
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    registerPagesStrings(context.l10n);
    if (_opened) return;
    _opened = true;
    unawaited(_host.open(_look()));
  }

  PageLook _look() {
    final ln = context.ln;
    return (
      theme: ln.colors.isDark ? 'dark' : 'light',
      lang: context.l10n.lang,
      bottomInset: MediaQuery.paddingOf(context).bottom.round(),
      background: ln.colors.bg,
    );
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed) return;
    unawaited(_host.flushState());
    unawaited(_host.open(_look()));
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

  void _askFailed(String text) {
    if (mounted) LnToast.show(context, text, kind: LnToastKind.notice);
  }

  void _reply(String text) {
    final threadId = widget.threadId;
    if (threadId == null || !mounted) return;
    pendingShare.value = SharedPayload(text: text).withTarget(threadId);
    leaveTo(context, Routes.thread(threadId));
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    unawaited(_changes?.cancel());
    _host
      ..removeListener(_changed)
      ..dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    registerPagesStrings(context.l10n);
    final l10n = context.l10n;
    final page = _host.page;
    final Widget body = switch (_host.status) {
      PageStatus.gone => EmptyState(
        icon: FIcons.fileX,
        title: l10n.t('pg_gone'),
      ),
      PageStatus.failed => ErrorState(
        title: l10n.t('pg_failed'),
        retryLabel: l10n.t('retry'),
        onRetry: () => unawaited(_host.open(_look())),
      ),
      PageStatus.loading || PageStatus.ready => Stack(
        children: [
          Positioned.fill(
            child: LnSandboxedWebView(surface: _host.surface, taps: _host.taps),
          ),
          if (_host.status == PageStatus.loading)
            const Center(child: LnSpinner(size: 28)),
          if (_host.offline && _host.status == PageStatus.ready)
            PositionedDirectional(
              start: LnSpace.pageGutter,
              end: LnSpace.pageGutter,
              bottom: LnSpace.md + MediaQuery.paddingOf(context).bottom,
              child: Footnote(l10n.t('pg_offline'), icon: FIcons.wifiOff),
            ),
        ],
      ),
    };
    return PushedPage(
      title: page?.title ?? l10n.t('pg_page'),
      fallback: widget.threadId == null
          ? Routes.chats
          : Routes.thread(widget.threadId!),
      trailing: [
        if (page != null && _host.status == PageStatus.ready) ...[
          CircleIconButton(
            icon: const Icon(FIcons.messageSquare),
            semanticLabel: l10n.t('pg_review'),
            onTap: () => unawaited(context.push(Routes.pageReview(page.id))),
          ),
          if (page.owner)
            CircleIconButton(
              icon: const Icon(FIcons.share2),
              semanticLabel: l10n.t('pg_share'),
              onTap: () => unawaited(context.push(Routes.pageShare(page.id))),
            ),
        ],
      ],
      body: body,
    );
  }
}
