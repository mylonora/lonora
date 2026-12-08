// Agents talking among themselves (one asks another, the answer comes back): the chat folds the
// exchange into one muted row, and tapping it opens the exchange on its own read-only page.
//
//   ‹              ◉◉                  (the two agents' faces, side by side)
//            نقاش بين علي ونور
//          رسالتان · للاطّلاع فقط
//   ─────────────────────────────────
//   علي
//   ( نور، ما آخر دعم ومقاومة لديك؟ )
//                                 نور
//              ( دعم ٢٣٠٥ ومقاومة ٢٣٤٠ )
//   ─────────────────────────────────
//   نقاش بين الوكلاء للاطّلاع فقط، ولا يمكن الرد فيه.
//
// The page grows out of the row and goes back into it like a task's page (openTaskPage,
// predictive back included). It reads the discussion from a feed the conversation updates each
// time it re-folds the timeline, so a discussion still going on fills in while it is open. What
// the agents wrote stays as they wrote it; only the title, status and note are the app's words.

import 'package:flutter/foundation.dart' show ValueListenable;
import 'package:flutter/material.dart' show Scaffold, SelectableText;
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../avatar/avatar.dart';
import '../../core/models/models.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../tasks/ui/task_page_route.dart' show openTaskPage;
import 'conversation_strings.dart';
import 'conversation_timeline.dart' show DiscussionItem;
import 'message_widgets.dart' show agentInk;

String _name(DiscussionItem item, Map<String, Agent> agents, String id) {
  final name = agents[id]?.name ?? item.fallbackName(id);
  return name.isEmpty ? '…' : name;
}

String _title(
  BuildContext context,
  DiscussionItem item,
  Map<String, Agent> agents,
) => context.l10n.t('conv_discussion', [
  _name(item, agents, item.askerId),
  _name(item, agents, item.helperId),
]);

/// The folded row in the chat: «نقاش بين علي ونور · رسالتان ›».
class AgentDiscussionRow extends StatelessWidget {
  const AgentDiscussionRow({
    super.key,
    required this.item,
    required this.agents,
    required this.originKey,
    required this.onOpen,
  });

  final DiscussionItem item;
  final Map<String, Agent> agents;

  /// The row the page grows out of and goes back into.
  final GlobalKey originKey;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    registerConversationStrings(context.l10n);
    final l10n = context.l10n;
    final detail = item.answering != null
        ? l10n.t('conv_discussionLive')
        : discussionMessagesWord(l10n.lang, item.lines.length);
    return Semantics(
      onTapHint: l10n.t('conv_discussionOpen'),
      child: KeyedSubtree(
        key: originKey,
        child: InlineEventRow(
          icon: const Icon(FIcons.arrowLeftRight),
          label: _title(context, item, agents),
          detail: '· $detail',
          alignment: InlineEventAlignment.start,
          onTap: onOpen,
        ),
      ),
    );
  }
}

/// Pushes the discussion's page, growing out of [originKey]'s row. [focusMessageId]: a message
/// to rest on, centred (a chat search hit).
Future<void> openAgentDiscussion(
  BuildContext context, {
  required GlobalKey originKey,
  required ValueListenable<DiscussionItem> feed,
  required Map<String, Agent> agents,
  String? focusMessageId,
}) => openTaskPage<void>(
  context,
  originKey: originKey,
  page: (_) => AgentDiscussionPage(
    feed: feed,
    agents: agents,
    focusMessageId: focusMessageId,
  ),
);

class AgentDiscussionPage extends StatefulWidget {
  const AgentDiscussionPage({
    super.key,
    required this.feed,
    required this.agents,
    this.focusMessageId,
  });

  final ValueListenable<DiscussionItem> feed;
  final Map<String, Agent> agents;
  final String? focusMessageId;

  @override
  State<AgentDiscussionPage> createState() => _AgentDiscussionPageState();
}

class _AgentDiscussionPageState extends State<AgentDiscussionPage> {
  final ScrollController _scroll = ScrollController();
  final GlobalKey _focus = GlobalKey();
  late int _count = widget.feed.value.lines.length;

  @override
  void initState() {
    super.initState();
    widget.feed.addListener(_changed);
    if (widget.focusMessageId != null) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        final ctx = _focus.currentContext;
        if (ctx != null) Scrollable.ensureVisible(ctx, alignment: 0.5);
      });
    }
  }

  @override
  void dispose() {
    widget.feed.removeListener(_changed);
    _scroll.dispose();
    super.dispose();
  }

  /// A new message while the page is open: follow it when the reader was at the bottom.
  void _changed() {
    final n = widget.feed.value.lines.length;
    final follow =
        n > _count &&
        _scroll.hasClients &&
        _scroll.position.maxScrollExtent - _scroll.offset < 40;
    _count = n;
    setState(() {});
    if (!follow) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !_scroll.hasClients) return;
      _scroll.animateTo(
        _scroll.position.maxScrollExtent,
        duration: LnMotion.fast,
        curve: Curves.easeOut,
      );
    });
  }

  @override
  Widget build(BuildContext context) {
    registerConversationStrings(context.l10n);
    final ln = context.ln;
    final c = ln.colors;
    final l10n = context.l10n;
    final item = widget.feed.value;
    final answering = item.answering;
    final bottom = MediaQuery.paddingOf(context).bottom;
    final status = answering != null
        ? l10n.t('conv_discussionLive')
        : '${discussionMessagesWord(l10n.lang, item.lines.length)} · '
              '${l10n.t('conv_viewOnly')}';

    LonoraAvatarMember face(String id) {
      final a = widget.agents[id];
      return LonoraAvatarMember(
        agentId: id,
        face: a?.avatar,
        color: a?.color,
        tradesOnItsOwn: a?.tradesOnItsOwn ?? false,
        state: answering == id
            ? LonoraAvatarState.working
            : LonoraAvatarState.idle,
      );
    }

    return Scaffold(
      backgroundColor: c.bg,
      body: Stack(
        children: [
          Column(
            children: [
              ScreenHeader(
                leading: CircleIconButton(
                  // Lucide chevrons mirror themselves in RTL.
                  icon: const Icon(FIcons.chevronLeft),
                  semanticLabel: context.t('back'),
                  onTap: () => Navigator.of(context).maybePop(),
                ),
                center: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 56),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      LonoraGroupAvatar.pair(
                        members: [face(item.askerId), face(item.helperId)],
                        size: 38,
                      ),
                      const SizedBox(height: LnSpace.xxs),
                      Text(
                        _title(context, item, widget.agents),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: ln.text.title.copyWith(color: c.fg),
                      ),
                      Text(
                        status,
                        style: ln.text.small.copyWith(color: c.fgMuted),
                      ),
                    ],
                  ),
                ),
              ),
              Expanded(
                child: ListView(
                  controller: _scroll,
                  padding: EdgeInsets.fromLTRB(
                    LnSpace.md,
                    LnSpace.sm,
                    LnSpace.md,
                    96 + bottom,
                  ),
                  children: _lines(context, item, answering),
                ),
              ),
            ],
          ),
          // Where a reply box would be: why there is none, over the same shade.
          Positioned(
            left: 0,
            right: 0,
            bottom: 0,
            child: IgnorePointer(
              child: DecoratedBox(
                decoration: BoxDecoration(
                  gradient: LinearGradient(
                    begin: Alignment.topCenter,
                    end: Alignment.bottomCenter,
                    colors: [c.bg.withValues(alpha: 0), c.bg, c.bg],
                    stops: const [0, 0.35, 1],
                  ),
                ),
                child: Padding(
                  padding: EdgeInsets.fromLTRB(
                    LnSpace.xl,
                    LnSpace.xxl,
                    LnSpace.xl,
                    LnSpace.lg + bottom,
                  ),
                  child: Text(
                    l10n.t('conv_discussionNote'),
                    textAlign: TextAlign.center,
                    style: ln.text.footnote.copyWith(color: c.fgMuted),
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// The asker's messages on the start side, the other agent's on the end side, each run under
  /// its speaker's name in its colour. A line for the agent still writing comes last.
  List<Widget> _lines(
    BuildContext context,
    DiscussionItem item,
    String? answering,
  ) {
    final ln = context.ln;
    final c = ln.colors;
    final width = MessageBubble.maxWidthFor(MediaQuery.sizeOf(context).width);
    final out = <Widget>[];
    String? previous;

    Widget line({required String speaker, required Widget body, Key? key}) {
      final mine = speaker == item.askerId;
      final named = speaker != previous;
      previous = speaker;
      return Padding(
        key: key,
        padding: EdgeInsets.only(top: named ? LnSpace.md : LnSpace.xxs),
        child: Align(
          alignment: mine
              ? AlignmentDirectional.centerStart
              : AlignmentDirectional.centerEnd,
          child: ConstrainedBox(
            constraints: BoxConstraints(maxWidth: width),
            child: Column(
              crossAxisAlignment: mine
                  ? CrossAxisAlignment.start
                  : CrossAxisAlignment.end,
              mainAxisSize: MainAxisSize.min,
              children: [
                if (named) ...[
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 4),
                    child: Text(
                      _name(item, widget.agents, speaker),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: ln.text.footnote.copyWith(
                        color: agentInk(widget.agents[speaker]) ?? c.fg,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                  const SizedBox(height: 4),
                ],
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 15,
                    vertical: 10,
                  ),
                  decoration: BoxDecoration(
                    color: c.fill1,
                    borderRadius: const BorderRadius.all(Radius.circular(18)),
                    border: Border.all(color: c.border),
                  ),
                  child: body,
                ),
              ],
            ),
          ),
        ),
      );
    }

    for (final l in item.lines) {
      final id = l.message.id;
      out.add(
        line(
          key: id == widget.focusMessageId ? _focus : ValueKey(id),
          speaker: l.speaker,
          // The agent's own words, untouched.
          body: SelectableText(
            l.text,
            style: ln.text.body.copyWith(color: c.fgWarm),
          ),
        ),
      );
    }
    if (answering != null) {
      final other = answering == item.askerId ? item.helperId : item.askerId;
      out.add(
        line(
          key: const ValueKey('writing'),
          speaker: answering,
          body: Text(
            context.l10n.t('conv_discussionWriting', [
              _name(item, widget.agents, other),
            ]),
            style: ln.text.body.copyWith(color: c.fgMuted),
          ),
        ),
      );
    }
    return out;
  }
}
