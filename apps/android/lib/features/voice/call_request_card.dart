// An agent's `call_request` in the chat (11 §12.4): the reason it rings, «رد» and «رفض» while it
// rings, then what became of it. The same answer as the top card ([VoiceCalls.answerRequest]).
import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../core/api/api_error.dart';
import '../../core/json.dart';
import '../../core/models/models.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import 'voice_api.dart';
import 'voice_strings.dart';

/// The words under a call that no longer rings.
String callOutcomeKey(String status) => switch (status) {
  'answered' => 'vc_answeredCall',
  'declined' => 'vc_declinedCall',
  _ => 'vc_missedCall',
};

class CallRequestCard extends StatefulWidget {
  const CallRequestCard({
    super.key,
    required this.block,
    required this.threadId,
    required this.agentId,
    this.now,
  });

  final CallRequestBlock block;
  final String threadId;
  final String? agentId;

  /// The clock (tests and goldens).
  final DateTime Function()? now;

  @override
  State<CallRequestCard> createState() => _CallRequestCardState();
}

class _CallRequestCardState extends State<CallRequestCard> {
  bool _busy = false;
  String? _error;
  Timer? _expiry;

  bool get _ringing {
    final expires = DateTime.tryParse('${widget.block.raw['expires_at']}');
    return widget.block.status == 'ringing' &&
        expires != null &&
        expires.isAfter((widget.now ?? DateTime.now)());
  }

  @override
  void initState() {
    super.initState();
    _arm();
  }

  @override
  void didUpdateWidget(CallRequestCard old) {
    super.didUpdateWidget(old);
    _arm();
  }

  /// A ring that ends while the card shows turns into a missed call without a server word.
  void _arm() {
    _expiry?.cancel();
    final expires = DateTime.tryParse('${widget.block.raw['expires_at']}');
    if (!_ringing || expires == null) return;
    _expiry = Timer(expires.difference((widget.now ?? DateTime.now)()), () {
      if (mounted) setState(() {});
    });
  }

  @override
  void dispose() {
    _expiry?.cancel();
    super.dispose();
  }

  Future<void> _act(Future<void> Function() action) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await action();
    } on SessionRequestCancelled {
      // Signed out meanwhile.
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.code);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    registerVoiceStrings(context.l10n);
    final l10n = context.l10n;
    final c = context.ln.colors;
    final ringing = _ringing;
    final status = ringing
        ? 'ringing'
        : widget.block.status == 'ringing'
        ? 'missed'
        : widget.block.status;
    final reason = '${widget.block.raw['reason'] ?? ''}';
    final agentId = widget.agentId;
    return ActionCard(
      semanticLabel: reason,
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            children: [
              Icon(
                switch (status) {
                  'ringing' => FIcons.phoneIncoming,
                  'answered' => FIcons.phone,
                  _ => FIcons.phoneMissed,
                },
                size: 18,
                color: status == 'missed' ? c.warning : c.fgMuted,
              ),
              const SizedBox(width: LnSpace.sm),
              Expanded(
                child: Text(
                  l10n.t(
                    status == 'ringing'
                        ? 'vc_incomingTitle'
                        : callOutcomeKey(status),
                  ),
                ),
              ),
            ],
          ),
          if (reason.isNotEmpty) ...[
            const SizedBox(height: LnSpace.xs),
            Text(
              reason,
              textDirection: textDirectionFor(
                reason,
                Directionality.of(context),
              ),
              style: TextStyle(color: c.fgMuted),
            ),
          ],
          if (_error != null) ...[
            const SizedBox(height: LnSpace.xs),
            Text(l10n.errorText(_error), style: TextStyle(color: c.error)),
          ],
        ],
      ),
      actions: [
        if (ringing && agentId != null) ...[
          BlockButton(
            label: l10n.t('vc_answer'),
            loading: _busy,
            onPressed: _busy
                ? null
                : () => _act(
                    () => VoiceCalls.answerRequest(
                      callId: widget.block.callId,
                      agentId: agentId,
                      threadId: widget.threadId,
                    ),
                  ),
          ),
          BlockButton(
            label: l10n.t('vc_decline'),
            variant: BlockButtonVariant.secondary,
            onPressed: _busy
                ? null
                : () => _act(
                    () => VoiceCalls.declineRequest(widget.block.callId),
                  ),
          ),
        ],
      ],
    );
  }
}

/// The line of a call the agent ended (`voice_call`): what it was about and how long it ran.
String voiceCallLine(L10n l10n, Json raw) {
  final title = '${raw['title'] ?? ''}';
  final seconds = raw['duration_seconds'];
  final length = seconds is int && seconds > 0
      ? ' · ${seconds ~/ 60}:${(seconds % 60).toString().padLeft(2, '0')}'
      : '';
  return '${l10n.t('vc_callAbout', [title])}$length';
}
