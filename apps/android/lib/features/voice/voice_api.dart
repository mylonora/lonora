// Voice calls with an agent: turns of the normal chat (11 §12.5; call_session.dart). Controls:
// Speaker · Mute · End call · Minimize; Calling… → connected timer → Call ended; error states.
// The words of both sides come from the session as transcript fragments.
//
// A call starts only from an explicit owner tap (header, profile, call-back row, an answered
// call request); it is provisional speech and never approves, settles or switches anything.
// While it runs: the screen stays awake, the microphone is held by a visible foreground
// service with «End call» on its notification, and it ends on sign-out, on «End call» and
// when the app is closed. On the earpiece (speaker off) the proximity sensor turns the screen
// off at the ear, as Expo's `InCallManager.start({auto: true})` does, so a cheek cannot tap
// End or Mute.
import 'dart:async';

import 'package:async_redux/async_redux.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:uuid/uuid.dart';
import 'package:wakelock_plus/wakelock_plus.dart';

import '../../app/services.dart';
import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import '../../core/realtime/lonora_event.dart';
import '../../l10n/l10n.dart';
import '../../platform/notifications/local_notifications.dart';
import '../../platform/platform_bridge.dart';
import '../../state/app_state.dart';
import '../../state/realtime.dart';
import 'call_session.dart';
import 'call_transcript.dart';
import 'voice_strings.dart';

enum CallPhase {
  idle,

  /// «Calling…»: checks, microphone, offer, `POST /voice/sessions`.
  calling,

  /// Media flows; the timer runs from [VoiceCallState.connectedAt].
  connected,

  /// «Ending call»: finalizing the server session.
  ending,

  /// «Call ended», shown briefly.
  ended,

  /// Could not start or dropped; [VoiceCallState.error] says why.
  failed,
}

@immutable
class VoiceCallState {
  const VoiceCallState({
    this.phase = CallPhase.idle,
    this.agentId,
    this.threadId,
    this.incomingCallId,
    this.startedAt,
    this.connectedAt,
    this.endedAfter,
    this.muted = false,
    this.speaker = true,
    this.minimized = false,
    this.speaking = false,
    this.level = 0,
    this.error,
    this.openSettings = false,
    this.transcript = const [],
  });

  final CallPhase phase;
  final String? agentId;
  final String? threadId;
  final String? incomingCallId;
  final DateTime? startedAt;
  final DateTime? connectedAt;

  /// The call's length when it ended (the «Call ended» line keeps it).
  final Duration? endedAfter;
  final bool muted;
  final bool speaker;
  final bool minimized;
  final bool speaking;
  final double level;

  /// An API error code (`voice_permission_denied`, `billing_hold`, …).
  final String? error;

  /// The microphone is refused for good: the error offers the phone's settings.
  final bool openSettings;

  /// What was said so far (the last 16 exchanges, oldest first).
  final List<VoiceExchange> transcript;

  /// Connecting, ringing or connected (the public [VoiceCalls.active]).
  bool get active =>
      phase == CallPhase.calling ||
      phase == CallPhase.connected ||
      phase == CallPhase.ending;

  /// Something to show (an active call, its end, or an error).
  bool get visible => phase != CallPhase.idle;

  /// The failure happened before any session existed: «Retry» can start again.
  bool get canRetry => phase == CallPhase.failed && agentId != null;

  VoiceCallState copyWith({
    CallPhase? phase,
    Object? connectedAt = _k,
    Object? endedAfter = _k,
    bool? muted,
    bool? speaker,
    bool? minimized,
    bool? speaking,
    double? level,
    Object? error = _k,
    bool? openSettings,
    List<VoiceExchange>? transcript,
  }) => VoiceCallState(
    phase: phase ?? this.phase,
    agentId: agentId,
    threadId: threadId,
    incomingCallId: incomingCallId,
    startedAt: startedAt,
    connectedAt: identical(connectedAt, _k)
        ? this.connectedAt
        : connectedAt as DateTime?,
    endedAfter: identical(endedAfter, _k)
        ? this.endedAfter
        : endedAfter as Duration?,
    muted: muted ?? this.muted,
    speaker: speaker ?? this.speaker,
    minimized: minimized ?? this.minimized,
    speaking: speaking ?? this.speaking,
    level: level ?? this.level,
    error: identical(error, _k) ? this.error : error as String?,
    openSettings: openSettings ?? this.openSettings,
    transcript: transcript ?? this.transcript,
  );
}

const _k = Object();

enum MicPermission { granted, denied, permanentlyDenied }

Future<MicPermission> _requestMicrophone() async {
  try {
    final status = await Permission.microphone.request();
    if (status.isGranted || status.isLimited) return MicPermission.granted;
    return status.isPermanentlyDenied || status.isRestricted
        ? MicPermission.permanentlyDenied
        : MicPermission.denied;
  } catch (_) {
    return MicPermission.denied;
  }
}

/// The one call of the app.
class VoiceCallController extends ChangeNotifier {
  VoiceCallController({
    ApiClient Function()? api,
    Store<AppState> Function()? store,
    VoiceTransportFactory? transport,
    Future<MicPermission> Function()? microphone,
    Future<void> Function(bool on)? keepAwake,
    Future<void> Function(VoiceCallState state)? showOngoing,
    Future<void> Function()? hideOngoing,
    Future<void> Function(bool on)? proximity,
    DateTime Function()? clock,
    this.endedLinger = const Duration(milliseconds: 1600),
  }) : _api = api ?? (() => sl<ApiClient>()),
       _store = store ?? (() => appStore),
       _transport = transport ?? _turnSession,
       _microphone = microphone ?? _requestMicrophone,
       _keepAwake = keepAwake ?? _wakelock,
       _showOngoing = showOngoing ?? _ongoingNotification,
       _hideOngoing = hideOngoing ?? LnNotifications.stopCall,
       _proximity = proximity ?? PlatformBridge.proximityScreenOff,
       _clock = clock ?? DateTime.now;

  final ApiClient Function() _api;
  final Store<AppState> Function() _store;
  final VoiceTransportFactory _transport;
  final Future<MicPermission> Function() _microphone;
  final Future<void> Function(bool on) _keepAwake;
  final Future<void> Function(VoiceCallState state) _showOngoing;
  final Future<void> Function() _hideOngoing;
  final Future<void> Function(bool on) _proximity;
  final DateTime Function() _clock;
  final Duration endedLinger;

  VoiceCallState _state = const VoiceCallState();
  VoiceCallState get state => _state;

  VoiceTransport? _join;
  int _generation = 0;
  bool _starting = false;
  bool _holding = false;
  bool _screenOffNear = false;
  Timer? _linger;
  final CallTranscript _transcript = CallTranscript();

  void _set(VoiceCallState next) {
    _state = next;
    VoiceCalls.active.value = next.active;
    final near =
        (next.phase == CallPhase.calling ||
            next.phase == CallPhase.connected) &&
        !next.speaker;
    if (near != _screenOffNear) {
      _screenOffNear = near;
      unawaited(_proximity(near));
    }
    notifyListeners();
  }

  /// Starts a call with [agentId] in [threadId], or brings back the call that runs.
  Future<void> start({
    required String agentId,
    required String threadId,
    String? incomingCallId,
  }) async {
    if (_state.active || _starting) {
      expand();
      return;
    }
    final store = _store();
    if (!store.state.session.signedIn) return;
    final ownerId = store.state.session.owner?.id;
    _linger?.cancel();
    final generation = ++_generation;
    _starting = true;
    _transcript.clear();
    _set(
      VoiceCallState(
        phase: CallPhase.calling,
        agentId: agentId,
        threadId: threadId,
        incomingCallId: incomingCallId,
        startedAt: _clock(),
      ),
    );
    bool stale() =>
        generation != _generation ||
        _store().state.session.owner?.id != ownerId;
    try {
      final mic = await _microphone();
      if (stale()) return;
      if (mic != MicPermission.granted) {
        _fail(
          'voice_permission_denied',
          openSettings: mic == MicPermission.permanentlyDenied,
        );
        return;
      }
      _holding = true;
      await _keepAwake(true);
      if (stale()) {
        _released();
        return;
      }
      unawaited(_showOngoing(_state));
      late final VoiceTransport join;
      join = _transport(
        VoiceTransportCallbacks(
          onConnected: () {
            if (_join != join || _state.phase != CallPhase.calling) return;
            _set(
              _state.copyWith(
                phase: CallPhase.connected,
                connectedAt: _clock(),
              ),
            );
            unawaited(_showOngoing(_state));
          },
          onError: (code) {
            if (_join != join) return;
            _fail(code);
          },
          onActivity: (activity) {
            if (_join != join || _state.phase != CallPhase.connected) return;
            _set(
              _state.copyWith(
                speaking: activity.speaking,
                level: activity.level,
              ),
            );
          },
          onClosed: () {
            if (_join != join) return;
            _join = null;
            _released();
            if (_state.active) _finish();
          },
          onFragment: (channel, fragment) {
            if (_join == join && _transcript.add(channel, fragment)) {
              _showTranscript();
            }
          },
          onScreen: () {
            if (_join == join) minimize();
          },
        ),
        _api(),
      );
      _join = join;
      await join.connect(
        agentId: agentId,
        threadId: threadId,
        incomingCallId: incomingCallId,
      );
    } on SessionRequestCancelled {
      if (!stale()) _finish();
    } on ApiError catch (e) {
      if (!stale()) _fail(e.code);
    } catch (_) {
      if (!stale()) _fail('voice_connection_failed');
    } finally {
      _starting = false;
    }
  }

  void _fail(String code, {bool openSettings = false}) {
    final join = _join;
    _join = null;
    _set(
      _state.copyWith(
        phase: CallPhase.failed,
        error: code,
        openSettings: openSettings,
        minimized: false,
        speaking: false,
        level: 0,
      ),
    );
    if (join != null) unawaited(join.close());
    _released();
  }

  /// Hangs up (the call's «End call», the notification's, sign-out, app closed). Without
  /// [finalize] the server is not told (the session's token is already gone).
  Future<void> end({bool finalize = true, bool showEnding = true}) async {
    if (!_state.active || _state.phase == CallPhase.ending) {
      if (!showEnding && _state.visible) {
        _linger?.cancel();
        _set(const VoiceCallState());
      }
      return;
    }
    _generation++;
    final join = _join;
    _join = null;
    _linger?.cancel();
    if (showEnding) {
      _set(_state.copyWith(phase: CallPhase.ending, speaking: false, level: 0));
      _linger = Timer(const Duration(milliseconds: 520), () {
        if (_state.phase == CallPhase.ending) _set(const VoiceCallState());
      });
    } else {
      _set(const VoiceCallState());
    }
    _released();
    try {
      await join?.close(finalize: finalize);
    } catch (_) {}
  }

  void _finish() {
    final connected = _state.connectedAt;
    _set(
      _state.copyWith(
        phase: CallPhase.ended,
        endedAfter: connected == null ? null : _clock().difference(connected),
        speaking: false,
        level: 0,
      ),
    );
    _linger?.cancel();
    _linger = Timer(endedLinger, () {
      if (_state.phase == CallPhase.ended) _set(const VoiceCallState());
    });
  }

  /// Lets the screen sleep and removes the call's foreground notification (once).
  void _released() {
    if (!_holding) return;
    _holding = false;
    unawaited(_keepAwake(false));
    unawaited(_hideOngoing());
  }

  /// Closes the error or «Call ended» state.
  void dismiss() {
    if (_state.active) return;
    _linger?.cancel();
    _set(const VoiceCallState());
  }

  Future<void> retry() async {
    final s = _state;
    if (!s.canRetry) return;
    _set(const VoiceCallState());
    await start(
      agentId: s.agentId!,
      threadId: s.threadId!,
      incomingCallId: s.incomingCallId,
    );
  }

  Future<void> toggleMute() async {
    if (_state.phase != CallPhase.connected &&
        _state.phase != CallPhase.calling) {
      return;
    }
    final muted = !_state.muted;
    _set(_state.copyWith(muted: muted));
    await _join?.setMuted(muted);
  }

  Future<void> toggleSpeaker() async {
    if (!_state.active) return;
    final on = !_state.speaker;
    _set(_state.copyWith(speaker: on));
    await _join?.setSpeaker(on);
  }

  void minimize() {
    if (_state.visible && !_state.minimized) {
      _set(_state.copyWith(minimized: true));
    }
  }

  /// The call page was left (back, or the router replaced the stack): a running call
  /// folds into the pill; an ended or failed one is closed.
  void leavePage() {
    if (_state.active) {
      minimize();
    } else {
      dismiss();
    }
  }

  void expand() {
    if (_state.visible && _state.minimized) {
      _set(_state.copyWith(minimized: false));
    }
  }

  void _showTranscript() {
    final exchanges = _transcript.exchanges;
    if (!listEquals(exchanges, _state.transcript)) {
      _set(_state.copyWith(transcript: exchanges));
    }
  }

  /// The owner event feed (lib/state/realtime.dart), once main() made it.
  static Stream<LonoraEvent> _feed() => realtime.events;

  static VoiceTransport _turnSession(
    VoiceTransportCallbacks callbacks,
    ApiClient api,
  ) => CallSession(callbacks, api, state: () => appStore.state, events: _feed);

  static Future<void> _wakelock(bool on) async {
    try {
      await (on ? WakelockPlus.enable() : WakelockPlus.disable());
    } catch (_) {}
  }

  static Future<void> _ongoingNotification(VoiceCallState state) async {
    final l10n = L10n.instance;
    registerVoiceStrings(l10n);
    final agent = appStore.state.shell.agents[state.agentId];
    final name = agent?.name ?? 'Lonora';
    await LnNotifications.startCall(
      title: l10n.t('vc_callWith', [name]),
      body: l10n.t(
        state.phase == CallPhase.connected ? 'vc_ongoing' : 'vc_calling',
      ),
      endLabel: l10n.t('endCall'),
      l10n: l10n,
      connectedAt: state.connectedAt,
    );
  }

  @override
  void dispose() {
    _linger?.cancel();
    super.dispose();
  }
}

/// Voice calls with an agent (turns of the chat, 11 §12.5).
abstract final class VoiceCalls {
  /// Whether a call is active (connecting, ringing or connected).
  static final ValueNotifier<bool> active = ValueNotifier(false);

  /// The app's call (replaced in tests).
  static VoiceCallController controller = VoiceCallController();

  /// Starts a call with [agentId] in [threadId]; shows the call UI. Errors are shown in-app.
  static Future<void> start(
    BuildContext context, {
    required String agentId,
    required String threadId,
  }) => controller.start(agentId: agentId, threadId: threadId);

  /// Answers an agent's `call_request` (11 §12.4): this phone takes the call with
  /// its own key, starts it (the agent's opening is spoken first), then confirms it; a call
  /// that could not start rings on for another device.
  static Future<void> answerRequest({
    required String callId,
    required String agentId,
    required String threadId,
    ApiClient? api,
  }) async {
    final client = api ?? sl<ApiClient>();
    final key = const Uuid().v4();
    final path = '/calls/${Uri.encodeComponent(callId)}';
    await client.post('$path/answer', {'answer_key': key});
    await controller.start(
      agentId: agentId,
      threadId: threadId,
      incomingCallId: callId,
    );
    final started = controller.state.active;
    try {
      await client.post(started ? '$path/confirm' : '$path/release', {
        'answer_key': key,
      });
    } on ApiError {
      // The call's own state says what happened; nothing more to show here.
    }
  }

  /// «رفض» on an agent's `call_request`.
  static Future<void> declineRequest(String callId, {ApiClient? api}) =>
      (api ?? sl<ApiClient>()).post(
        '/calls/${Uri.encodeComponent(callId)}/decline',
      );

  /// Hangs up whatever runs (sign-out, app closed, the notification's «End call»).
  static Future<void> end({bool finalize = true, bool showEnding = true}) =>
      controller.end(finalize: finalize, showEnding: showEnding);
}
