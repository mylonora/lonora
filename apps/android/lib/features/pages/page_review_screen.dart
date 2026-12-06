// A page's review (11 §11.6.2, port of apps/mobile app/page-review.tsx): the page with its
// headings marked, and «Comments» under it: each comment goes to its heading, can be resolved
// and can ask the page's agent for a revision (a billed run, refused during a hold). A ready
// draft is drawn in place of the page with «Publish revision» for the owner and «Back to
// latest». The `pages` change frame (a draft that became ready, a new version) reads it again.
import 'dart:async';

import 'package:flutter/services.dart' show TextInputAction;
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:uuid/uuid.dart';

import '../../app/routes.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../../state/realtime.dart';
import '../chats/chat_text.dart' show listTime;
import '../market/market_kit.dart';
import '../settings/settings_common.dart';
import 'page_host.dart';
import 'pages_api.dart';
import 'pages_strings.dart';
import 'sandboxed_web_view.dart';

class PageReviewScreen extends StatefulWidget {
  const PageReviewScreen({super.key, required this.pageId, this.surface});

  final String pageId;

  /// The WebView in the app; a fake in tests.
  final PageSurface Function()? surface;

  @override
  State<PageReviewScreen> createState() => _PageReviewScreenState();
}

class _PageReviewScreenState extends State<PageReviewScreen> {
  late final PageHost _host = PageHost(
    pageId: widget.pageId,
    review: true,
    surface: widget.surface,
  );
  final _body = TextEditingController();
  StreamSubscription<String>? _changes;
  List<PageComment> _comments = const [];
  bool _showComments = true;
  bool _busy = false;
  bool _opened = false;

  /// The revision whose draft is drawn.
  String? _draftId;

  /// The comment being written stays one submission until it is sent.
  String _submission = const Uuid().v4();

  @override
  void initState() {
    super.initState();
    _host.addListener(_changed);
    try {
      _changes = realtime.changes.listen((kind) {
        if (kind == 'pages') unawaited(_reload());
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
    unawaited(_loadComments());
  }

  PageLook _look() {
    final ln = context.ln;
    return (
      theme: ln.colors.isDark ? 'dark' : 'light',
      lang: context.l10n.lang,
      bottomInset: 0,
      background: ln.colors.bg,
    );
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  Future<void> _reload() async {
    await Future.wait([_host.reload(), _loadComments()]);
  }

  Future<void> _loadComments() async {
    try {
      final comments = await fetchPageComments(widget.pageId);
      if (mounted) setState(() => _comments = comments);
    } catch (_) {
      // The page's own state shows a gone or failed page.
    }
  }

  /// Runs a change; a failure shows its error. Either way the comments are read again.
  Future<void> _change(Future<void> Function() change) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      await change();
    } catch (e) {
      if (mounted) showErrorToast(context, e);
    }
    await _loadComments();
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _send() async {
    final text = _body.text.trim();
    final page = _host.page;
    if (text.isEmpty || page == null) return;
    final anchor =
        _host.anchor ??
        (_host.sections.isEmpty ? null : _host.sections.first) ??
        (section: page.title, occurrence: 0);
    await _change(() async {
      await addPageComment(
        widget.pageId,
        version: page.version,
        section: anchor.section,
        occurrence: anchor.occurrence,
        body: text,
        submissionId: _submission,
      );
      _body.clear();
      _submission = const Uuid().v4();
    });
  }

  Future<void> _pickSection() async {
    final sections = _host.sections;
    if (sections.isEmpty) return;
    final chosen = await showLnActionMenu<({String section, int occurrence})>(
      context,
      title: context.t('pg_section'),
      actions: [
        for (final s in sections) LnMenuAction(label: s.section, value: s),
      ],
    );
    if (chosen == null) return;
    _host.anchor = chosen;
    await _host.reload();
  }

  Future<void> _menu(PageComment comment) async {
    final l10n = context.l10n;
    final revision = comment.revision;
    final owner = _host.page?.owner ?? false;
    final canAsk =
        !comment.resolved &&
        comment.version == _host.page?.currentVersion &&
        (revision == null || revision.status == 'failed');
    final action = await showLnActionMenu<String>(
      context,
      title: comment.section,
      actions: [
        LnMenuAction(
          label: l10n.t('pg_goToSection'),
          icon: FIcons.textSearch,
          value: 'go',
        ),
        if (owner && revision?.status == 'ready')
          LnMenuAction(
            label: l10n.t('pg_draft'),
            icon: FIcons.filePen,
            value: 'draft',
          ),
        if (canAsk)
          LnMenuAction(
            label: l10n.t('pg_askRevision'),
            icon: FIcons.sparkles,
            value: 'revise',
          ),
        if (!comment.resolved)
          LnMenuAction(
            label: l10n.t('pg_resolve'),
            icon: FIcons.check,
            value: 'resolve',
          ),
      ],
    );
    if (!mounted || action == null) return;
    switch (action) {
      case 'go':
        _host.anchor = (
          section: comment.section,
          occurrence: comment.occurrence ?? 0,
        );
        await _host.reload();
      case 'draft':
        await _openDraft(revision!.id);
      case 'revise':
        await _change(() async {
          await askPageRevision(comment.id);
          if (mounted) {
            LnToast.show(context, l10n.t('pg_revisionAsked'));
          }
        });
      case 'resolve':
        await _change(() => resolvePageComment(comment.id));
    }
  }

  Future<void> _openDraft(String revisionId) async {
    try {
      final revision = await fetchPageRevision(revisionId);
      final draft = revision.draft;
      if (!mounted || revision.status != 'ready' || draft == null) return;
      _draftId = revisionId;
      _host.draft = draft;
      await _host.reload();
    } catch (e) {
      if (mounted) showErrorToast(context, e);
    }
  }

  Future<void> _latest() async {
    _draftId = null;
    _host.draft = null;
    await _host.reload();
  }

  Future<void> _publish() async {
    final id = _draftId;
    if (id == null) return;
    await _change(() async {
      await publishPageRevision(id);
      if (mounted) {
        LnToast.show(
          context,
          context.t('pg_published'),
          kind: LnToastKind.positive,
        );
      }
    });
    await _latest();
  }

  @override
  void dispose() {
    unawaited(_changes?.cancel());
    _body.dispose();
    _host
      ..removeListener(_changed)
      ..dispose();
    super.dispose();
  }

  String _subtitle(L10n l10n, PageComment c) {
    final at = c.createdAt;
    final status = switch (c.revision?.status) {
      'pending' => l10n.t('pg_revisionPending'),
      'ready' => l10n.t('pg_revisionReady'),
      'failed' => l10n.t('pg_revisionFailed'),
      _ => null,
    };
    return [
      isolate(c.section),
      if (at != null) isolate(listTime(at, l10n.lang)),
      ?status,
      if (c.resolved) l10n.t('pg_resolved'),
    ].join(dotSeparator);
  }

  Widget _commentsPanel(BuildContext context) {
    final l10n = context.l10n;
    final c = context.ln.colors;
    final anchor = _host.anchor;
    return Container(
      height: MediaQuery.sizeOf(context).height * 0.42,
      decoration: BoxDecoration(
        color: c.bg,
        border: Border(top: BorderSide(color: c.border)),
      ),
      child: Column(
        children: [
          Expanded(
            child: _comments.isEmpty
                ? Center(child: Footnote(l10n.t('pg_noComments')))
                : ListView(
                    padding: const EdgeInsets.only(top: LnSpace.sm),
                    children: [
                      LnSection(
                        children: [
                          for (final comment in _comments)
                            WrapTile(
                              icon: comment.resolved
                                  ? FIcons.circleCheck
                                  : FIcons.messageSquare,
                              title: comment.body,
                              subtitle: _subtitle(l10n, comment),
                              enabled: !_busy,
                              onTap: () => unawaited(_menu(comment)),
                            ),
                        ],
                      ),
                    ],
                  ),
          ),
          Padding(
            padding: EdgeInsets.fromLTRB(
              LnSpace.pageGutter,
              LnSpace.sm,
              LnSpace.pageGutter,
              LnSpace.sm + MediaQuery.paddingOf(context).bottom,
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (_host.sections.isNotEmpty)
                  LnTappable(
                    onTap: () => unawaited(_pickSection()),
                    child: Padding(
                      padding: const EdgeInsets.only(bottom: LnSpace.xs),
                      child: Footnote(
                        '${l10n.t('pg_section')}: '
                        '${isolate((anchor ?? _host.sections.first).section)}',
                        icon: FIcons.chevronsUpDown,
                      ),
                    ),
                  ),
                LnTextField(
                  controller: _body,
                  hint: l10n.t('pg_addComment'),
                  maxLines: 4,
                  minLines: 1,
                  maxLength: 4000,
                  textInputAction: TextInputAction.newline,
                  suffix: CircleIconButton(
                    icon: const Icon(FIcons.arrowUp),
                    semanticLabel: l10n.t('pg_addComment'),
                    size: LnSize.minTouch,
                    onTap: _busy ? null : () => unawaited(_send()),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    registerPagesStrings(context.l10n);
    final l10n = context.l10n;
    final page = _host.page;
    final drafting = _draftId != null;
    final Widget view = switch (_host.status) {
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
        ],
      ),
    };
    return PushedPage(
      title: drafting
          ? l10n.t('pg_draft')
          : (page?.title ?? l10n.t('pg_review')),
      fallback: Routes.page(widget.pageId),
      trailing: [
        CircleIconButton(
          icon: const Icon(FIcons.messageSquare),
          semanticLabel: l10n.t('pg_comments'),
          onTap: () => setState(() => _showComments = !_showComments),
        ),
      ],
      body: Column(
        children: [
          if (drafting)
            Padding(
              padding: const EdgeInsets.fromLTRB(
                LnSpace.pageGutter,
                LnSpace.xs,
                LnSpace.pageGutter,
                LnSpace.sm,
              ),
              child: Row(
                children: [
                  Expanded(
                    child: BlockButton(
                      label: l10n.t('pg_backToLatest'),
                      variant: BlockButtonVariant.secondary,
                      onPressed: () => unawaited(_latest()),
                    ),
                  ),
                  if (page?.owner ?? false) ...[
                    const SizedBox(width: LnSpace.sm),
                    Expanded(
                      child: BlockButton(
                        label: l10n.t('pg_publish'),
                        loading: _busy,
                        onPressed: () => unawaited(_publish()),
                      ),
                    ),
                  ],
                ],
              ),
            ),
          Expanded(child: view),
          if (_showComments && _host.status != PageStatus.gone)
            _commentsPanel(context),
        ],
      ),
    );
  }
}
