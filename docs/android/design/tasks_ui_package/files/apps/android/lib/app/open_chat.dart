// Lonora · Tasks UI — which agent's conversation is open, so the Tasks tab can follow it.
//
// • A direct conversation registers its agent while it is mounted (ConversationScreen, see
//   PATCHES §11). A group conversation registers nothing.
// • The newest mounted conversation wins (the Chats tab keeps its home conversation mounted
//   under a pushed one).
// • The Tasks tab reads [OpenChat.instance]: an agent other than the main one (the first in the
//   owner's order) → only its tasks, and «أضف مهمة إلى {name}…» creates for it. The main agent,
//   a group or no open conversation → every agent's tasks.
// • Changes land after the current frame, so a conversation's build never rebuilds the Tasks
//   tab in the middle of a frame.

import 'package:flutter/widgets.dart';

class OpenChat extends ValueNotifier<String?> {
  OpenChat._() : super(null);

  static final OpenChat instance = OpenChat._();

  final List<(Object, String)> _open = [];
  bool _scheduled = false;

  /// [owner] (the conversation's State) shows [agentId]; null for a group or an unknown chat.
  void show(Object owner, String? agentId) {
    final i = _open.indexWhere((e) => identical(e.$1, owner));
    if (agentId == null) {
      if (i >= 0) _open.removeAt(i);
    } else if (i >= 0) {
      if (_open[i].$2 == agentId) return;
      _open[i] = (owner, agentId);
    } else {
      _open.add((owner, agentId));
    }
    _publish();
  }

  /// The conversation [owner] left (dispose).
  void hide(Object owner) {
    final before = _open.length;
    _open.removeWhere((e) => identical(e.$1, owner));
    if (_open.length != before) _publish();
  }

  void _publish() {
    if (_scheduled) return;
    _scheduled = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _scheduled = false;
      value = _open.isEmpty ? null : _open.last.$2;
    });
    WidgetsBinding.instance.ensureVisualUpdate();
  }
}
