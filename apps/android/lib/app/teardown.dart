import 'dart:async';

import '../features/conversation/conversation_composer.dart';
import '../features/rich/artifact_image.dart';
import '../features/voice/voice_api.dart';
import '../platform/push/push.dart';
import '../state/actions/session_actions.dart';

/// Owner-scoped data that must not survive a sign-out or a server change: unsent drafts and
/// the artifact bytes (with the voice notes' audio files). Platform teardown (notifications, voice,
/// background sync) registers its own hooks. A voice call closes on the server while the
/// session is still valid, alongside `POST /auth/logout`, and so does this phone's push
/// registration.
void registerSignOutHooks() {
  beforeSignOutHooks.add(_endVoiceCall);
  beforeSignOutHooks.add(Push.stop);
  signOutHooks.add(_clearOwnerMemory);
}

Future<void> _endVoiceCall() => VoiceCalls.end(showEnding: false);

Future<void> _clearOwnerMemory() async {
  // Not awaited: the wipe finishes in the background; writes started before it are dropped.
  unawaited(ConversationComposerState.clearDrafts());
  ArtifactBytesCache.clear();
}
