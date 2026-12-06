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
import '../../platform/notifications/local_notifications.dart';
import '../market/market_kit.dart';
import '../settings/settings_common.dart';
import 'page_app_shortcut.dart';
import 'page_host.dart';
import 'pages_api.dart';
import 'pages_strings.dart';
import 'sandboxed_web_view.dart';

class PageScreen extends StatefulWidget {
  const PageScreen({
    super.key,
    required this.pageId,
    this.threadId,
    this.appId,
    this.surface,
  });

  final String pageId;
  final String? threadId;

  /// The home-screen app it was opened from: the page opens in app mode.
  final String? appId;

  /// The WebView in the app; a fake in tests.
  final PageSurface Function()? surface;

  @override
  State<PageScreen> createState() => _PageScreenState();
}

class _PageScreenState extends State<PageScreen> with WidgetsBindingObserver {
  late final PageHost _host = PageHost(
    pageId: widget.pageId,
    threadId: widget.threadId,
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
      ..onNotify = _notify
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
    unawaited(_start());
  }

  Future<void> _start() async {
    final appId = widget.appId;
    if (appId != null) {
      _host.appToken = await PageApps.token(appId, widget.pageId);
    }
    if (!mounted) return;
    await _host.open(_look());
    // The server no longer knows the app (removed, or never opened within the hour).
    if (appId != null &&
        _host.appToken != null &&
        _host.status == PageStatus.ready &&
        !_host.offline &&
        !_host.appMode) {
      _host.appToken = null;
      await PageApps.forget(appId);
    }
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

  void _notify(String title, String body) {
    final appId = widget.appId;
    if (appId == null || !mounted) return;
    unawaited(
      LnNotifications.showPage(
        pageId: widget.pageId,
        appId: appId,
        title: title,
        body: body,
        l10n: context.l10n,
      ),
    );
  }

  Future<void> _menu(PageDetail page) async {
    final l10n = context.l10n;
    final installed = _host.appMode && widget.appId != null;
    final action = await showLnActionMenu<String>(
      context,
      title: page.title,
      actions: [
        LnMenuAction(
          label: l10n.t('pg_share'),
          icon: FIcons.share2,
          value: 'share',
        ),
        if (installed)
          LnMenuAction(
            label: l10n.t('pg_removeFromHome'),
            icon: FIcons.squareMinus,
            value: 'remove',
          )
        else
          LnMenuAction(
            label: l10n.t('pg_addToHome'),
            icon: FIcons.squarePlus,
            value: 'add',
          ),
      ],
    );
    if (!mounted || action == null) return;
    switch (action) {
      case 'share':
        unawaited(context.push(Routes.pageShare(page.id)));
      case 'add':
        await _addToHome(page);
      case 'remove':
        await _removeFromHome(widget.appId!);
    }
  }

  Future<void> _addToHome(PageDetail page) async {
    final l10n = context.l10n;
    try {
      final pinned = await PageApps.add(page);
      if (!mounted) return;
      LnToast.show(
        context,
        l10n.t(pinned ? 'pg_addedToHome' : 'pg_cannotPin'),
        kind: pinned ? LnToastKind.positive : LnToastKind.notice,
      );
    } catch (e) {
      if (mounted) showErrorToast(context, e);
    }
  }

  Future<void> _removeFromHome(String appId) async {
    final l10n = context.l10n;
    try {
      await PageApps.remove(appId);
      _host.appToken = null;
      await _host.reload();
      if (mounted) LnToast.show(context, l10n.t('pg_removedFromHome'));
    } catch (e) {
      if (mounted) showErrorToast(context, e);
    }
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
              icon: const Icon(FIcons.ellipsis),
              semanticLabel: l10n.t('actions'),
              onTap: () => unawaited(_menu(page)),
            ),
        ],
      ],
      body: body,
    );
  }
}
