// Lonora · the agents' discussion on its own page (Ahmed, 2 Dec).
//
//   ‹            ◉ ◉                  (the two agents' faces, side by side)
//          نقاش بين علي ونور
//        رسالتان · للاطّلاع فقط
//   ─────────────────────────────────
//   علي
//   ( نور، شو آخر دعم ومقاومة عندك؟ )
//                               نور
//            ( دعم ٢٣٠٥ ومقاومة ٢٣٤٠ )
//   ─────────────────────────────────
//   نقاش بين الوكلاء للاطّلاع فقط، ولا يمكن الرد فيه.
//
// The chat keeps the folded row (AgentDiscussionRow); tapping it no longer opens the exchange in
// place: it pushes this page, growing out of the row exactly like a task's page grows out of its
// strip (TaskPageRoute: 220 ms open, predictive back collapses it into the row). Read-only: no
// composer, nothing to answer, react to or long-press. The text itself can be selected.
//
// Live: the page reads the discussion from [feed], which conversation_screen.dart updates every
// time it re-folds the timeline, so a discussion still going on fills in while it's open. While
// the helper is still answering, its face works and the status line says «يتناقشون».
//
// The faces are the agents' own (LonoraGroupAvatar.row): their state shows in the face alone,
// nothing drawn on them. What the agents wrote stays exactly as they wrote it; only the page's
// own words (title, status, note) are system text.

import 'package:flutter/foundation.dart' show ValueListenable;
import 'package:flutter/material.dart' show Scaffold, SelectableText;
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../avatar/avatar.dart';
import '../../core/json.dart';
import '../../core/models/models.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../cards/peer_card.dart' show peerOutcome;
import '../tasks/ui/task_page_route.dart' show openTaskPage;
import 'conversation_timeline.dart' show DiscussionItem;
import 'message_widgets.dart' show MessageBubble, SenderRow;

/// Pushes the discussion page, growing out of [originKey]'s widget (the folded row).
/// [focusMessageId]: a message to rest on, centred (a jump from chat search).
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

extension DiscussionLive on DiscussionItem {
  /// The agent still answering: the last message is a request whose result hasn't come back.
  String? get answering {
    if (messages.isEmpty) return null;
    if (peerOutcome(messages.last.content).status != null) return null;
    final p = asJson(peers.last['payload']);
    final status = asString(p['status']) ?? 'queued';
    if (!const ['queued', 'running', 'leased'].contains(status)) return null;
    return asString(p['target_agent_id']);
  }
}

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
  late int _count = widget.feed.value.messages.length;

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

  /// A new message while the page is open: follow it if the reader was at the bottom.
  void _changed() {
    final n = widget.feed.value.messages.length;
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

  String _name(String id, String fallback) =>
      widget.agents[id]?.name ?? (fallback.isEmpty ? '…' : fallback);

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final item = widget.feed.value;
    final asker = item.asker, helper = item.helper;
    final answering = item.answering;
    final bottom = MediaQuery.paddingOf(context).bottom;
    final count = discussionMessagesWord(
      context.l10n.lang,
      item.messages.length,
    );
    final status = [count, context.t('conv_viewOnly')].join(' · ');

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
                center: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    LonoraGroupAvatar.row(
                      members: [face(asker.id), face(helper.id)],
                    ),
                    const SizedBox(height: LnSpace.xxs),
                    Text(
                      context.l10n.t('conv_discussion', [
                        _name(asker.id, asker.name),
                        _name(helper.id, helper.name),
                      ]),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: ln.text.title.copyWith(color: c.fg),
                    ),
                    Text(
                      answering != null ? context.t('conv_discussionLive') : status,
                      style: ln.text.small.copyWith(color: c.fgMuted),
                    ),
                  ],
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
          // Where a composer would be: why there is none, over the same shade.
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
                    context.t('conv_discussionNote'),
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
    final askerId = item.asker.id;
    final out = <Widget>[];
    String? previous;

    Widget line({
      required String speaker,
      required Widget body,
      Key? key,
    }) {
      final mine = speaker == askerId;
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
                    padding: const EdgeInsetsDirectional.symmetric(
                      horizontal: 4,
                    ),
                    child: Text(
                      _name(speaker, ''),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: ln.text.footnote.copyWith(
                        color: SenderRow.inkFor(widget.agents[speaker], c.fg),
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

    for (final m in item.messages) {
      out.add(
        line(
          key: m.id == widget.focusMessageId ? _focus : ValueKey(m.id),
          speaker: m.agentId ?? '',
          // The agent's own words, untouched.
          body: SelectableText(
            peerOutcome(m.content).body,
            style: ln.text.body.copyWith(color: c.fgWarm),
          ),
        ),
      );
    }
    if (answering != null) {
      final other = answering == askerId ? item.helper : item.asker;
      out.add(
        line(
          key: const ValueKey('writing'),
          speaker: answering,
          body: Text(
            context.l10n.t('conv_discussionWriting', [_name(other.id, other.name)]),
            style: ln.text.body.copyWith(color: c.fgMuted),
          ),
        ),
      );
    }
    return out;
  }
}
