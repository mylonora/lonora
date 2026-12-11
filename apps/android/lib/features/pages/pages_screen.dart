// An agent's or a group's pages (11 §11.6.2, port of apps/mobile app/pages.tsx): pinned first,
// then the newest, «Show more» for the next page of rows. A row opens the page; its long press
// holds Rename, Share, Copy link, Pin and Delete. A change that fails reads the list again: the
// change may have been made with only its answer lost.
import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:go_router/go_router.dart';

import '../../app/routes.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../../state/realtime.dart';
import '../chats/chat_text.dart' show listTime;
import '../settings/settings_common.dart';
import 'pages_api.dart';
import 'pages_strings.dart';

class PagesScreen extends StatefulWidget {
  const PagesScreen({super.key, this.agentId, this.groupId})
    : assert((agentId == null) != (groupId == null));

  final String? agentId;
  final String? groupId;

  @override
  State<PagesScreen> createState() => _PagesScreenState();
}

class _PagesScreenState extends State<PagesScreen> {
  List<PageSummary>? _pages;
  String? _next;
  Object? _error;
  bool _more = false;
  StreamSubscription<String>? _changes;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
    try {
      _changes = realtime.changes.listen((kind) {
        if (kind == 'pages') unawaited(_load());
      });
    } catch (_) {
      // No realtime controller (previews and tests).
    }
  }

  @override
  void dispose() {
    unawaited(_changes?.cancel());
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final (pages, next) = await fetchPages(
        agentId: widget.agentId,
        groupId: widget.groupId,
      );
      if (!mounted) return;
      setState(() {
        _pages = pages;
        _next = next;
        _error = null;
      });
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _loadMore() async {
    final cursor = _next;
    if (cursor == null || _more) return;
    setState(() => _more = true);
    try {
      final (pages, next) = await fetchPages(
        agentId: widget.agentId,
        groupId: widget.groupId,
        cursor: cursor,
      );
      if (!mounted) return;
      setState(() {
        _pages = [...?_pages, ...pages];
        _next = next;
      });
    } catch (e) {
      if (mounted) showErrorToast(context, e);
    } finally {
      if (mounted) setState(() => _more = false);
    }
  }

  /// Runs a change; a failure shows its error and reads the list again.
  Future<void> _change(Future<void> Function() change) async {
    try {
      await change();
    } catch (e) {
      if (mounted) showErrorToast(context, e);
    }
    await _load();
  }

  Future<void> _menu(PageSummary page) async {
    final l10n = context.l10n;
    final pinned = page.pinnedAt != null;
    final action = await showLnActionMenu<String>(
      context,
      title: page.title,
      actions: [
        LnMenuAction(
          label: l10n.t('pg_open'),
          icon: FIcons.fileText,
          value: 'open',
        ),
        LnMenuAction(
          label: l10n.t('pg_rename'),
          icon: FIcons.pencil,
          value: 'rename',
        ),
        LnMenuAction(
          label: l10n.t('pg_share'),
          icon: FIcons.share2,
          value: 'share',
        ),
        if (page.visibility == 'link')
          LnMenuAction(
            label: l10n.t('pg_copyLink'),
            icon: FIcons.link,
            value: 'copy',
          ),
        LnMenuAction(
          label: l10n.t(pinned ? 'pg_unpin' : 'pg_pin'),
          icon: pinned ? FIcons.pinOff : FIcons.pin,
          value: 'pin',
        ),
        LnMenuAction(
          label: l10n.t('pg_delete'),
          icon: FIcons.trash2,
          value: 'delete',
          destructive: true,
        ),
      ],
    );
    if (!mounted || action == null) return;
    switch (action) {
      case 'open':
        unawaited(context.push(Routes.page(page.id)));
      case 'rename':
        final title = await showPageTitleSheet(context, page.title);
        if (title == null || title.isEmpty || title == page.title) return;
        await _change(() => renamePage(page.id, title));
      case 'share':
        await context.push(Routes.pageShare(page.id));
        if (mounted) await _load();
      case 'copy':
        await _copyLink(page);
      case 'pin':
        await _change(() => pinPage(page.id, !pinned));
      case 'delete':
        final sure = await showLnConfirm(
          context,
          title: l10n.t('pg_deleteQ', [page.title]),
          confirmLabel: l10n.t('pg_delete'),
          cancelLabel: l10n.t('cancelAction'),
          destructive: true,
        );
        if (sure) await _change(() => deletePage(page.id));
    }
  }

  /// The list holds no link: read it from the page.
  Future<void> _copyLink(PageSummary page) async {
    try {
      final url = pageShareUrl((await fetchPage(page.id)).sharePath);
      if (url == null || !mounted) return;
      await Clipboard.setData(ClipboardData(text: url));
      if (mounted) {
        LnToast.show(
          context,
          context.t('pg_linkCopied'),
          kind: LnToastKind.positive,
        );
      }
    } catch (e) {
      if (mounted) showErrorToast(context, e);
    }
  }

  LnListTile _row(PageSummary page) {
    final l10n = context.l10n;
    final at = page.updatedAt;
    return LnListTile(
      icon: FIcons.fileText,
      title: page.title,
      subtitle: [
        pageSharingLabel(l10n, page.visibility),
        if (at != null) isolate(listTime(at, l10n.lang)),
      ].join(dotSeparator),
      onTap: () => unawaited(context.push(Routes.page(page.id))),
      onLongPress: () => unawaited(_menu(page)),
    );
  }

  @override
  Widget build(BuildContext context) {
    registerPagesStrings(context.l10n);
    final l10n = context.l10n;
    final pages = _pages;
    final title = l10n.t(widget.agentId == null ? 'pg_pages' : 'pg_agentWorks');
    final fallback = widget.agentId != null
        ? Routes.agent(widget.agentId!)
        : Routes.groupSettings(widget.groupId!);
    if (pages == null) {
      return SettingsPageScaffold(
        title: title,
        fallback: fallback,
        body: _error == null
            ? const Center(child: LnSpinner(size: 28))
            : ErrorState(
                title: l10n.errorText(null),
                retryLabel: l10n.t('retry'),
                onRetry: () => unawaited(_load()),
              ),
      );
    }
    if (pages.isEmpty) {
      return SettingsPageScaffold(
        title: title,
        fallback: fallback,
        onRefresh: _load,
        body: EmptyState(icon: FIcons.fileText, title: l10n.t('pg_empty')),
      );
    }
    final pinned = [
      for (final p in pages)
        if (p.pinnedAt != null) p,
    ];
    final rest = [
      for (final p in pages)
        if (p.pinnedAt == null) p,
    ];
    return SettingsPageScaffold(
      title: title,
      fallback: fallback,
      onRefresh: _load,
      children: [
        if (pinned.isNotEmpty)
          LnSection(
            title: l10n.t('pg_pinned'),
            children: [for (final p in pinned) _row(p)],
          ),
        if (pinned.isNotEmpty && rest.isNotEmpty)
          const SizedBox(height: LnSpace.lg),
        if (rest.isNotEmpty)
          LnSection(children: [for (final p in rest) _row(p)]),
        if (_next != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(
              LnSpace.pageGutter,
              LnSpace.md,
              LnSpace.pageGutter,
              0,
            ),
            child: BlockButton(
              label: l10n.t('pg_showMore'),
              variant: BlockButtonVariant.secondary,
              loading: _more,
              onPressed: () => unawaited(_loadMore()),
            ),
          ),
      ],
    );
  }
}

/// «Only you», «Specific people» or «Anyone with the link».
String pageSharingLabel(L10n l10n, PageVisibility visibility) =>
    l10n.t(switch (visibility) {
      'people' => 'pg_people',
      'link' => 'pg_link',
      _ => 'pg_private',
    });

/// The page's new title (at most [pageTitleMaxLength]); null when dismissed.
Future<String?> showPageTitleSheet(BuildContext context, String current) =>
    showLnSheet<String>(
      context,
      title: context.t('pg_rename'),
      builder: (_) => _TitleSheet(initial: current),
    );

class _TitleSheet extends StatefulWidget {
  const _TitleSheet({required this.initial});
  final String initial;

  @override
  State<_TitleSheet> createState() => _TitleSheetState();
}

class _TitleSheetState extends State<_TitleSheet> {
  late final _controller = TextEditingController(text: widget.initial);

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _done() => Navigator.of(context).pop(_controller.text.trim());

  @override
  Widget build(BuildContext context) => Column(
    mainAxisSize: MainAxisSize.min,
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      LnTextField(
        controller: _controller,
        label: context.t('pg_title'),
        autofocus: true,
        textInputAction: TextInputAction.done,
        inputFormatters: [
          LengthLimitingTextInputFormatter(pageTitleMaxLength),
          FilteringTextInputFormatter.deny(RegExp(r'[\n\r]')),
        ],
        onSubmitted: (_) => _done(),
      ),
      const SizedBox(height: LnSpace.md),
      BlockButton(label: context.t('save'), onPressed: _done),
    ],
  );
}
