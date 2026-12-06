// Who sees a page (11 §11.6.2, port of apps/mobile app/page-share.tsx), the owner's screen:
// Only you, Specific people (grants by email, each removable) or Anyone with the link (the
// installation's share address, copied or handed to the system share sheet).
import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:share_plus/share_plus.dart';

import '../../app/routes.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../settings/settings_common.dart';
import 'pages_api.dart';
import 'pages_strings.dart';

class PageShareScreen extends StatefulWidget {
  const PageShareScreen({super.key, required this.pageId});
  final String pageId;

  @override
  State<PageShareScreen> createState() => _PageShareScreenState();
}

class _PageShareScreenState extends State<PageShareScreen> {
  PageDetail? _page;
  List<PageGrant> _grants = const [];
  Object? _error;
  bool _busy = false;
  final _email = TextEditingController();

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void dispose() {
    _email.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final page = await fetchPage(widget.pageId);
      final grants = page.visibility == 'people'
          ? await fetchPageGrants(widget.pageId)
          : const <PageGrant>[];
      if (!mounted) return;
      setState(() {
        _page = page;
        _grants = grants;
        _error = null;
      });
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  /// Runs a change, then reads the page again (also after a failure: it may have been made).
  Future<void> _change(Future<void> Function() change) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      await change();
    } catch (e) {
      if (mounted) showErrorToast(context, e);
    }
    await _load();
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _grant() async {
    final email = _email.text.trim();
    if (email.isEmpty) return;
    await _change(() async {
      await grantPage(widget.pageId, email);
      _email.clear();
    });
  }

  Future<void> _copy(String url) async {
    await Clipboard.setData(ClipboardData(text: url));
    if (mounted) {
      LnToast.show(
        context,
        context.t('pg_linkCopied'),
        kind: LnToastKind.positive,
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    registerPagesStrings(context.l10n);
    final l10n = context.l10n;
    final page = _page;
    final fallback = Routes.page(widget.pageId);
    if (page == null) {
      return SettingsPageScaffold(
        title: l10n.t('pg_share'),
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
    final url = pageShareUrl(page.sharePath);
    return SettingsPageScaffold(
      title: l10n.t('pg_share'),
      fallback: fallback,
      onRefresh: _load,
      children: [
        LnSection(
          children: [
            for (final (value, key, icon) in const [
              ('private', 'pg_private', FIcons.lock),
              ('people', 'pg_people', FIcons.users),
              ('link', 'pg_link', FIcons.link),
            ])
              ChoiceTile(
                title: l10n.t(key),
                icon: icon,
                enabled: !_busy,
                selected: page.visibility == value,
                onSelect: () => unawaited(
                  _change(() => setPageVisibility(widget.pageId, value)),
                ),
              ),
          ],
        ),
        if (page.visibility == 'people') ...[
          const SizedBox(height: LnSpace.lg),
          if (_grants.isNotEmpty)
            LnSection(
              children: [
                for (final g in _grants)
                  LnListTile(
                    icon: FIcons.user,
                    title: ltr(g.email),
                    trailingIsAction: true,
                    trailing: CircleIconButton(
                      icon: const Icon(FIcons.x),
                      semanticLabel: l10n.t('pg_remove'),
                      size: LnSize.minTouch,
                      onTap: _busy
                          ? null
                          : () => unawaited(
                              _change(
                                () => revokePageGrant(widget.pageId, g.id),
                              ),
                            ),
                    ),
                  ),
              ],
            ),
          Padding(
            padding: const EdgeInsets.fromLTRB(
              LnSpace.pageGutter,
              LnSpace.md,
              LnSpace.pageGutter,
              0,
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                LnTextField(
                  controller: _email,
                  label: l10n.t('pg_email'),
                  keyboardType: TextInputType.emailAddress,
                  autocorrect: false,
                  textInputAction: TextInputAction.done,
                  textDirection: TextDirection.ltr,
                  onSubmitted: (_) => unawaited(_grant()),
                ),
                const SizedBox(height: LnSpace.sm),
                BlockButton(
                  label: l10n.t('pg_addPerson'),
                  variant: BlockButtonVariant.secondary,
                  loading: _busy,
                  onPressed: () => unawaited(_grant()),
                ),
              ],
            ),
          ),
        ],
        if (page.visibility == 'link' && url != null) ...[
          const SizedBox(height: LnSpace.lg),
          LnSection(
            children: [
              LnListTile(
                icon: FIcons.link,
                title: ltr(url),
                showChevron: false,
              ),
            ],
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(
              LnSpace.pageGutter,
              LnSpace.md,
              LnSpace.pageGutter,
              0,
            ),
            child: Row(
              children: [
                Expanded(
                  child: BlockButton(
                    label: l10n.t('pg_copyLink'),
                    variant: BlockButtonVariant.secondary,
                    onPressed: () => unawaited(_copy(url)),
                  ),
                ),
                const SizedBox(width: LnSpace.sm),
                Expanded(
                  child: BlockButton(
                    label: l10n.t('pg_shareLink'),
                    variant: BlockButtonVariant.secondary,
                    onPressed: () => unawaited(
                      SharePlus.instance.share(
                        ShareParams(uri: Uri.parse(url)),
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ],
    );
  }
}
