// Pages other people of this installation shared with the person (11 §11.6.2, port of
// apps/mobile app/shared-pages.tsx): newest first; a row opens the page's review.
import 'dart:async';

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

class SharedPagesScreen extends StatefulWidget {
  const SharedPagesScreen({super.key});

  @override
  State<SharedPagesScreen> createState() => _SharedPagesScreenState();
}

class _SharedPagesScreenState extends State<SharedPagesScreen> {
  List<SharedPage>? _pages;
  Object? _error;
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
      final pages = await fetchSharedPages();
      if (mounted) {
        setState(() {
          _pages = pages;
          _error = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  @override
  Widget build(BuildContext context) {
    registerPagesStrings(context.l10n);
    final l10n = context.l10n;
    final pages = _pages;
    final title = l10n.t('pg_sharedWithYou');
    if (pages == null) {
      return SettingsPageScaffold(
        title: title,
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
        onRefresh: _load,
        body: EmptyState(icon: FIcons.users, title: l10n.t('pg_sharedEmpty')),
      );
    }
    return SettingsPageScaffold(
      title: title,
      onRefresh: _load,
      children: [
        LnSection(
          children: [
            for (final page in pages)
              LnListTile(
                icon: FIcons.fileText,
                title: page.title,
                subtitle: [
                  l10n.t('pg_sharedBy', [page.ownerName]),
                  if (page.updatedAt != null)
                    isolate(listTime(page.updatedAt!, l10n.lang)),
                ].join(dotSeparator),
                onTap: () =>
                    unawaited(context.push(Routes.pageReview(page.id))),
              ),
          ],
        ),
      ],
    );
  }
}
