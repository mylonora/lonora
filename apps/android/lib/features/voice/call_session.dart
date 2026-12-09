// Derived from Rakazo (Apache-2.0): apps/mobile/lib/calls/call-session.ts
// A protocol 2 call is turns of the normal chat (11 §12.5): one utterance is recorded until
// 1.2 s of silence, `POST /voice/transcribe` turns it into words, [callTurn] decides where the
// words go, and the agent's text blocks of that run are spoken through `POST /voice/speak`,
// one clip fetched ahead. No audio reaches a model live, and a spoken yes approves nothing:
// approvals and one-time codes are answered on the screen.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:just_audio/just_audio.dart';
import 'package:path_provider/path_provider.dart';
import 'package:record/record.dart';
import 'package:uuid/uuid.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import '../../core/json.dart';
import '../../core/models/models.dart';
import '../../core/realtime/lonora_event.dart';
import '../../l10n/l10n.dart';
import '../../platform/platform_bridge.dart';
import '../../state/app_state.dart';
import 'voice_note_machine.dart' show levelFromDbfs;
import 'voice_strings.dart';

/// What the call reports while it runs.
class VoiceActivity {
  const VoiceActivity({this.speaking = false, this.level = 0});
  final bool speaking;
  final double level;
}

class VoiceTransportCallbacks {
  const VoiceTransportCallbacks({
    required this.onConnected,
    required this.onError,
    required this.onActivity,
    required this.onClosed,
    this.onFragment,
    this.onScreen,
  });

  final void Function() onConnected;

  /// An API error code (`billing_hold`, `voice_permission_denied`, …).
  final void Function(String code) onError;
  final void Function(VoiceActivity activity) onActivity;
  final void Function() onClosed;

  /// A call's words, as transcript fragments of `input` or `output`.
  final void Function(String channel, Json fragment)? onFragment;

  /// A turn needs the screen (an approval or a code is answered there).
  final void Function()? onScreen;
}

/// One call's audio and server session.
abstract class VoiceTransport {
  Future<void> connect({
    required String agentId,
    required String threadId,
    String? incomingCallId,
  });
  Future<void> setMuted(bool muted);
  Future<void> setSpeaker(bool on);

  /// Ends the call (idempotent); resolves once the server session is finalized. Without
  /// [finalize] only this phone's side closes (no token left to tell the server).
  Future<void> close({bool finalize = true});
}

typedef VoiceTransportFactory = VoiceTransport Function(
  VoiceTransportCallbacks callbacks,
  ApiClient api,
);

/// Where one utterance goes (Rakazo's `callTurn`).
enum CallTurn { enterCode, approveOnScreen, answer, followUp, send }

/// The pending ask a turn answers, if any.
typedef PendingAsk = ({Message message, AskBlock ask});

/// The newest pending ask of [thread] (an approval, a secret, a question or a settle ask).
/// A settle ask belongs to no run: it is answered on the screen, by its card.
PendingAsk? pendingAsk(ThreadState? thread) {
  for (final message in (thread?.messages ?? const <Message>[]).reversed) {
    for (final block in message.blocks.reversed) {
      if (block is AskBlock &&
          block.pending &&
          (message.runId != null || block.type == AskType.settle)) {
        return (message: message, ask: block);
      }
    }
  }
  return null;
}

CallTurn callTurn(ThreadState? thread) {
  final ask = pendingAsk(thread)?.ask;
  if (ask != null) {
    return switch (ask.type) {
      AskType.secret => CallTurn.enterCode,
      AskType.question => CallTurn.answer,
      _ => CallTurn.approveOnScreen,
    };
  }
  return (thread?.activeRuns.isNotEmpty ?? false)
      ? CallTurn.followUp
      : CallTurn.send;
}

/// One utterance from the microphone; behind an interface for tests.
abstract class CallMicrophone {
  Future<void> start(String path);
  Future<String?> stop();
  Stream<double> levels();
  Future<void> dispose();
}

class RecordCallMicrophone implements CallMicrophone {
  final AudioRecorder _recorder = AudioRecorder();

  @override
  Future<void> start(String path) => _recorder.start(
    const RecordConfig(
      encoder: AudioEncoder.aacLc,
      bitRate: 32000,
      sampleRate: 16000,
      numChannels: 1,
      echoCancel: true,
      noiseSuppress: true,
    ),
    path: path,
  );

  @override
  Future<String?> stop() => _recorder.stop();

  @override
  Stream<double> levels() => _recorder
      .onAmplitudeChanged(CallSession.sample)
      .map((a) => levelFromDbfs(a.current));

  @override
  Future<void> dispose() => _recorder.dispose();
}

/// Plays one clip to its end; behind an interface for tests.
abstract class CallSpeaker {
  Future<void> play(Uint8List audio);
  Future<void> stop();
  Future<void> dispose();
}

class JustAudioCallSpeaker implements CallSpeaker {
  final AudioPlayer _player = AudioPlayer();
  var _clip = 0;

  @override
  Future<void> play(Uint8List audio) async {
    final file = File(
      '${(await getTemporaryDirectory()).path}/call-${_clip++ % 4}.mp3',
    );
    await file.writeAsBytes(audio, flush: true);
    await _player.setFilePath(file.path);
    await _player.play();
  }

  @override
  Future<void> stop() => _player.stop();

  @override
  Future<void> dispose() => _player.dispose();
}

class CallSession implements VoiceTransport {
  CallSession(
    this._callbacks,
    this._api, {
    required AppState Function() state,
    required Stream<LonoraEvent> Function() events,
    CallMicrophone Function()? microphone,
    CallSpeaker Function()? speaker,
    Future<String> Function()? recordings,
    String Function()? id,
    this.silence = const Duration(milliseconds: 1200),
    this.longest = const Duration(seconds: 60),
  }) : _appState = state,
       _feedOf = events,
       _mic = (microphone ?? RecordCallMicrophone.new)(),
       _speaker = (speaker ?? JustAudioCallSpeaker.new)(),
       _recordings =
           recordings ?? (() async => (await getTemporaryDirectory()).path),
       _id = id ?? const Uuid().v4;

  static const sample = Duration(milliseconds: 100);

  /// A level above this is speech; the silence that ends an utterance is below it.
  static const speechLevel = 0.12;

  /// The farewell is spoken for at most this long (`CALL_FAREWELL_TIMEOUT_SECONDS`).
  static const farewellLimit = Duration(seconds: 20);

  final VoiceTransportCallbacks _callbacks;
  final ApiClient _api;
  final AppState Function() _appState;
  final Stream<LonoraEvent> Function() _feedOf;
  final CallMicrophone _mic;
  final CallSpeaker _speaker;
  final Future<String> Function() _recordings;
  final String Function() _id;
  final Duration silence;
  final Duration longest;

  late String _callId;
  late String _threadId;
  bool _answered = false;
  bool _closed = false;
  bool _muted = false;
  DateTime? _connectedAt;
  StreamSubscription<LonoraEvent>? _feed;
  Completer<String?>? _utterance;
  var _fragment = 0;

  /// The run whose words are spoken, and what it still has to say.
  String? _runId;
  Completer<void>? _turnDone;
  final List<Future<Uint8List?>> _queue = [];
  Future<void>? _speaking;
  String? _farewell;

  @override
  Future<void> connect({
    required String agentId,
    required String threadId,
    String? incomingCallId,
  }) async {
    _threadId = threadId;
    _callId = incomingCallId ?? _id();
    _answered = incomingCallId != null;
    _feed = _feedOf().listen(_onEvent);
    _connectedAt = DateTime.now();
    _callbacks.onConnected();
    if (_answered) {
      final opening = _openingOf(incomingCallId!);
      if (opening != null) await _say(opening);
    }
    unawaited(_loop());
  }

  String? _openingOf(String callId) {
    for (final message in _appState().thread(_threadId).messages) {
      for (final block in message.blocks) {
        if (block is CallRequestBlock && block.callId == callId) {
          return asString(block.raw['opening']);
        }
      }
    }
    return null;
  }

  Future<void> _loop() async {
    while (!_closed) {
      final words = await _listen();
      if (_closed) return;
      if (words == null || words.isEmpty) continue;
      _show('input', words);
      try {
        await _take(words);
      } on ApiError catch (e) {
        if (!_closed) _callbacks.onError(e.code);
        return;
      } on SessionRequestCancelled {
        return;
      }
    }
  }

  /// Records until [silence] after speech, or [longest]; the words, or null for nothing heard.
  Future<String?> _listen() async {
    while (_muted && !_closed) {
      await Future<void>.delayed(sample);
    }
    if (_closed) return null;
    final path = '${await _recordings()}/call-turn.m4a';
    final done = _utterance = Completer<String?>();
    var heard = false;
    DateTime? quietSince;
    final started = DateTime.now();
    await _mic.start(path);
    final levels = _mic.levels().listen((level) {
      final now = DateTime.now();
      _callbacks.onActivity(VoiceActivity(speaking: false, level: level));
      if (level >= speechLevel) {
        heard = true;
        quietSince = null;
      } else if (heard) {
        quietSince ??= now;
      }
      final quiet = quietSince;
      if ((quiet != null && now.difference(quiet) >= silence) ||
          now.difference(started) >= longest ||
          _muted) {
        if (!done.isCompleted) done.complete(heard && !_muted ? path : null);
      }
    });
    final recorded = await done.future;
    await levels.cancel();
    final file = await _mic.stop();
    _callbacks.onActivity(const VoiceActivity());
    if (recorded == null || file == null || _closed) return null;
    final audio = await File(file).readAsBytes();
    final ms = DateTime.now().difference(started).inMilliseconds;
    final read = asJson(
      await _api.post('/voice/transcribe', {
        'audio_base64': base64Encode(audio),
        'mime_type': 'audio/mp4',
        'language': L10n.instance.locale.languageCode,
        'call_id': _callId,
        'duration_ms': ms,
      }),
    );
    return asString(read['text'])?.trim();
  }

  /// Sends the words where [callTurn] says, then speaks the run's answer until it settles.
  Future<void> _take(String words) async {
    final thread = _appState().thread(_threadId);
    final pending = pendingAsk(thread);
    registerVoiceStrings();
    switch (callTurn(thread)) {
      case CallTurn.enterCode:
        _callbacks.onScreen?.call();
        await _say(L10n.instance.t('vc_enterCodeOnScreen'));
        return;
      case CallTurn.approveOnScreen:
        _callbacks.onScreen?.call();
        await _say(L10n.instance.t('vc_approveOnScreen'));
        return;
      case CallTurn.answer:
        _runId = pending!.message.runId;
        await _api.post('/threads/$_threadId/answer', {
          'run_id': _runId,
          'message_id': pending.message.id,
          'answer': words,
        });
      case CallTurn.followUp:
        _runId = thread.activeRuns.first.id;
        await _api.post('/threads/$_threadId/follow-up', {
          'text': words,
          'client_nonce': 'call:$_callId:${_id()}',
        });
      case CallTurn.send:
        final ack = asJson(
          await _api.post('/threads/$_threadId/messages', {
            'content': words,
            'client_nonce': 'call:$_callId:${_id()}',
          }),
        );
        _runId = asString(ack['run_id']);
    }
    if (_runId == null) return;
    final done = _turnDone = Completer<void>();
    await done.future;
    await _speaking;
  }

  void _onEvent(LonoraEvent e) {
    if (_closed || e.threadId != _threadId) return;
    if (e.kind == 'thread.call.ended' && e.payload['call_id'] == _callId) {
      unawaited(_end(asString(e.payload['farewell'])));
      return;
    }
    if (e.runId == null || e.runId != _runId) return;
    if (e.kind == 'thread.message.created' && e.payload['role'] == 'agent') {
      for (final block in MessageBlock.listFromJson(e.payload['blocks'])) {
        if (block is TextBlock && block.text.trim().isNotEmpty) {
          _enqueue(block.text);
        } else if (block is AskBlock && block.type == AskType.question) {
          _enqueue(block.text);
        } else if (block.kind == 'voice_call') {
          unawaited(_end(asString(block.raw['farewell'])));
        }
      }
    } else if (const {
      'run.completed',
      'run.failed',
      'run.cancelled',
      'run.waiting_input',
      'run.waiting_takeover',
    }.contains(e.kind)) {
      final done = _turnDone;
      if (done != null && !done.isCompleted) done.complete();
    }
  }

  /// Fetches the clip now, so the next one is ready while this one plays.
  void _enqueue(String text) {
    _show('output', text);
    _queue.add(_clip(text));
    _speaking ??= _drain();
  }

  Future<Uint8List?> _clip(String text) async {
    try {
      return await _api.postBytes('/voice/speak', {
        'text': text.length > 4000 ? text.substring(0, 4000) : text,
        'call_id': _callId,
      });
    } on ApiError catch (e) {
      if (e.code == 'billing_hold' && !_closed) _callbacks.onError(e.code);
      return null;
    } on SessionRequestCancelled {
      return null;
    }
  }

  Future<void> _drain() async {
    while (_queue.isNotEmpty && !_closed) {
      final audio = await _queue.removeAt(0);
      if (audio == null || _closed) continue;
      _callbacks.onActivity(const VoiceActivity(speaking: true, level: 0.6));
      try {
        await _speaker.play(audio);
      } catch (_) {}
      _callbacks.onActivity(const VoiceActivity());
    }
    _speaking = null;
  }

  Future<void> _say(String text) async {
    _enqueue(text);
    await _speaking;
  }

  void _show(String channel, String text) {
    final at = _fragment++;
    _callbacks.onFragment?.call(channel, {
      'event_id': 'turn-$at',
      'start_ms': at,
      'end_ms': at,
      'delta': text,
    });
  }

  /// The agent hung up: its farewell is spoken (for at most [farewellLimit]), then the call closes.
  Future<void> _end(String? farewell) async {
    if (_farewell != null || _closed) return;
    _farewell = farewell ?? '';
    final done = _utterance;
    if (done != null && !done.isCompleted) done.complete(null);
    if (_farewell!.isNotEmpty) {
      await _say(_farewell!).timeout(farewellLimit, onTimeout: () {});
    }
    await close();
  }

  @override
  Future<void> setMuted(bool muted) async {
    _muted = muted;
  }

  @override
  Future<void> setSpeaker(bool on) => PlatformBridge.speakerphone(on);

  @override
  Future<void> close({bool finalize = true}) async {
    if (_closed) return;
    _closed = true;
    final done = _utterance;
    if (done != null && !done.isCompleted) done.complete(null);
    final turn = _turnDone;
    if (turn != null && !turn.isCompleted) turn.complete();
    await _feed?.cancel();
    _queue.clear();
    try {
      await _speaker.stop();
      await _mic.stop();
    } catch (_) {}
    unawaited(_speaker.dispose());
    unawaited(_mic.dispose());
    final since = _connectedAt;
    if (finalize && _answered && since != null) {
      try {
        await _api.post('/calls/${Uri.encodeComponent(_callId)}/end', {
          'duration_seconds': DateTime.now().difference(since).inSeconds,
        });
      } catch (_) {}
    }
    _callbacks.onClosed();
  }
}
