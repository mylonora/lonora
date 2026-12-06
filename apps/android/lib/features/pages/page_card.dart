// A page saved by an agent, in its chat (11 §11.5, port of apps/mobile lib/pages/page-card.tsx):
// the top of the newest version drawn live in the sandboxed host at desktop width and scaled
// into the card (scale 0.6, aspect 630/1200), its title and who sees it. A tap opens the page. An
// older card of the same page in the thread (not the newest message:version) is its title row
// alone; a deleted page says so.
import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:go_router/go_router.dart';

import '../../app/routes.dart';
import '../../core/models/models.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../../state/realtime.dart';
import 'page_host.dart';
import 'pages_screen.dart' show pageSharingLabel;
import 'pages_strings.dart';
import 'sandboxed_web_view.dart';

const pagePreviewScale = 0.6;
const pagePreviewAspect = 630 / 1200;

/// Each page's newest card in [messages] (oldest first), as `message id:version`: the highest
/// version, the later message on a tie.
Map<String, String> newestPageCards(Iterable<Message> messages) {
  final newest = <String, ({int version, String key})>{};
  for (final m in messages) {
    for (final b in m.blocks) {
      if (b is! PageBlock) continue;
      final seen = newest[b.pageId];
      if (seen == null || b.version >= seen.version) {
        newest[b.pageId] = (version: b.version, key: '${m.id}:${b.version}');
      }
    }
  }
  return {for (final e in newest.entries) e.key: e.value.key};
}

class PageCard extends StatefulWidget {
  const PageCard({
    super.key,
    required this.block,
    required this.threadId,
    this.superseded = false,
    this.surface,
  });

  final PageBlock block;
  final String threadId;
  final bool superseded;

  /// The WebView in the app; a fake in tests.
  final PageSurface Function()? surface;

  @override
  State<PageCard> createState() => _PageCardState();
}

class _PageCardState extends State<PageCard> {
  PageHost? _host;
  StreamSubscription<String>? _changes;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    registerPagesStrings(context.l10n);
    if (widget.superseded || _host != null) return;
    final host = _host = PageHost(
      pageId: widget.block.pageId,
      surface: widget.surface,
    )..addListener(_changed);
    unawaited(_open(host));
    try {
      _changes = realtime.changes.listen((kind) {
        if (kind == 'pages') unawaited(_open(host));
      });
    } catch (_) {
      // No realtime controller (previews and tests).
    }
  }

  Future<void> _open(PageHost host) async {
    final c = context.ln.colors;
    await host.open((
      theme: c.isDark ? 'dark' : 'light',
      lang: context.l10n.lang,
      bottomInset: 0,
      background: c.bg,
    ));
    if (host.status != PageStatus.ready) return;
    // The page lays itself out wider than the card, as on a desktop, and is drawn smaller.
    try {
      await host.surface.run(
        'document.documentElement.style.zoom="$pagePreviewScale"',
      );
    } catch (_) {
      // The card went away.
    }
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    unawaited(_changes?.cancel());
    _host
      ?..removeListener(_changed)
      ..dispose();
    super.dispose();
  }

  void _openPage() => unawaited(
    context.push(Routes.page(widget.block.pageId, threadId: widget.threadId)),
  );

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final host = _host;
    if (host?.status == PageStatus.gone) {
      return InlineEventRow(
        icon: const Icon(FIcons.fileX),
        label: l10n.t('pg_deleted'),
        alignment: InlineEventAlignment.start,
        showChevron: false,
      );
    }
    final title = host?.page?.title ?? widget.block.title;
    if (host == null) {
      return InlineEventRow(
        icon: const Icon(FIcons.fileText),
        label: title,
        alignment: InlineEventAlignment.start,
        maxLines: 2,
        onTap: _openPage,
      );
    }
    final ln = context.ln;
    final width = ActionCard.widthFor(MediaQuery.sizeOf(context).width);
    final page = host.page;
    return LnTappable(
      onTap: _openPage,
      semanticLabel: title,
      child: ActionCard(
        width: width,
        headerHeight: width * pagePreviewAspect,
        header: IgnorePointer(
          child: ExcludeSemantics(
            child: Stack(
              children: [
                Positioned.fill(child: host.surface.build(context)),
                if (host.status != PageStatus.ready)
                  const Center(child: LnSpinner(size: 22)),
              ],
            ),
          ),
        ),
        body: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              title,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: ln.text.title.copyWith(color: ln.colors.fg),
            ),
            if (page != null)
              Text(
                pageSharingLabel(l10n, page.visibility),
                style: ln.text.caption.copyWith(color: ln.colors.fgMuted),
              ),
          ],
        ),
      ),
    );
  }
}
