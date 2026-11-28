// The lock layer over the whole app (apps/web/src/shell/settings/AppLock.tsx): Lonora's mark, what
// to do, four dots, a left-to-right keypad (1–9, the fingerprint key when it is on, 0, delete),
// and «نسيت الرمز؟», which says what signing out does and signs out. Choosing a code (twice) uses
// the same page with a ✕. While the lock is on and Lonora is not in front, a plain cover with the
// mark hides the app (the recent-apps preview). Under the layer nothing takes a tap, focus or a
// screen reader's attention, and the pages are not on screen (tickers off); each page is a named
// route for the screen reader, as the web's dialog was. Back never moves the pages behind the
// lock: while the code is asked Android takes it (it leaves Lonora, as back on the first page
// does); while a new code is chosen or «نسيت الرمز؟» is open it cancels or returns to the keypad.
import 'dart:async';

import 'package:async_redux/async_redux.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../../state/actions/session_actions.dart';
import '../../state/app_state.dart';
import 'app_lock.dart';
import 'lock_code.dart';
import 'lock_strings.dart';

/// The lock page's line for [prompt].
String lockMessage(
  L10n l10n,
  LockPrompt prompt, {
  int triesLeft = 0,
  int coolDownSeconds = 0,
}) {
  registerLockStrings(l10n);
  if (coolDownSeconds > 0) return l10n.t('lk_cooldown', ['$coolDownSeconds']);
  return switch (prompt) {
    LockPrompt.enterCode => l10n.t('lk_enterCode'),
    LockPrompt.chooseCode => l10n.t('lk_chooseCode'),
    LockPrompt.enterAgain => l10n.t('lk_enterAgain'),
    LockPrompt.mismatch => l10n.t('lk_mismatch'),
    LockPrompt.verifying => l10n.t('lk_verifying'),
    LockPrompt.biometricsChanged => l10n.t('lk_bioChanged'),
    LockPrompt.wrong => switch (triesLeft) {
      1 => l10n.t('lk_wrongOneLeft'),
      2 => l10n.t('lk_wrongTwoLeft'),
      > 2 => l10n.t('lk_wrongLeft', ['$triesLeft']),
      _ => l10n.t('lk_wrong'),
    },
  };
}

/// The lock page's content (pure: goldens render it directly).
class LockView extends StatelessWidget {
  const LockView({
    super.key,
    required this.stage,
    required this.prompt,
    this.triesLeft = 0,
    this.entered = 0,
    this.bad = false,
    this.busy = false,
    this.coolDownSeconds = 0,
    this.biometric = false,
    this.onDigit,
    this.onBackspace,
    this.onBiometric,
    this.onCancel,
    this.onForgot,
  });

  final LockStage stage;
  final LockPrompt prompt;
  final int triesLeft;

  /// Digits typed so far (the dots).
  final int entered;
  final bool bad;
  final bool busy;
  final int coolDownSeconds;

  /// The fingerprint key (unlocking only).
  final bool biometric;
  final ValueChanged<String>? onDigit;
  final VoidCallback? onBackspace;
  final VoidCallback? onBiometric;

  /// The ✕ while a new code is chosen.
  final VoidCallback? onCancel;
  final VoidCallback? onForgot;

  static const double _key = 72;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final l10n = context.l10n;
    registerLockStrings(l10n);
    final choosing = stage == LockStage.choose || stage == LockStage.confirm;
    final keysOn = !busy && coolDownSeconds == 0;
    final padding = MediaQuery.paddingOf(context);
    Widget key(String digit) => _LockKey(
      semanticLabel: digit,
      onTap: keysOn && onDigit != null ? () => onDigit!(digit) : null,
      child: Text(
        digit,
        style: ln.text.largeTitle.copyWith(
          color: c.fg,
          fontWeight: FontWeight.w500,
          fontFeatures: const [FontFeature.tabularFigures()],
        ),
      ),
    );
    Widget row(List<Widget> keys) => Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        for (var i = 0; i < keys.length; i++) ...[
          if (i > 0) const SizedBox(width: LnSpace.xl),
          keys[i],
        ],
      ],
    );
    final content = Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Image.asset(
          'assets/brand/logo.png',
          width: 56,
          height: 56,
          excludeFromSemantics: true,
        ),
        const SizedBox(height: LnSpace.lg),
        ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 48, maxWidth: 300),
          child: Center(
            child: Semantics(
              liveRegion: true,
              child: Text(
                lockMessage(
                  l10n,
                  prompt,
                  triesLeft: triesLeft,
                  coolDownSeconds: coolDownSeconds,
                ),
                textAlign: TextAlign.center,
                style: ln.text.title.copyWith(
                  color: bad || coolDownSeconds > 0 ? c.error : c.fg,
                ),
              ),
            ),
          ),
        ),
        const SizedBox(height: LnSpace.md),
        Semantics(
          label: l10n.t('lk_entered', ['$entered']),
          child: ExcludeSemantics(
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                for (var i = 0; i < lockCodeLength; i++) ...[
                  if (i > 0) const SizedBox(width: LnSpace.md),
                  Container(
                    width: 14,
                    height: 14,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      color: i < entered
                          ? (bad ? c.error : c.fg)
                          : const Color(0x00000000),
                      border: Border.all(
                        color: bad ? c.error : c.fgMuted,
                        width: 1.5,
                      ),
                    ),
                  ),
                ],
              ],
            ),
          ),
        ),
        const SizedBox(height: LnSpace.xxl),
        // Digits read left to right in both languages, as on a phone's dialer.
        Directionality(
          textDirection: TextDirection.ltr,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              for (final digits in const [
                ['1', '2', '3'],
                ['4', '5', '6'],
                ['7', '8', '9'],
              ]) ...[
                row([for (final d in digits) key(d)]),
                const SizedBox(height: LnSpace.md),
              ],
              row([
                if (biometric && stage == LockStage.unlock)
                  _LockKey(
                    semanticLabel: l10n.t('lk_bio'),
                    onTap: keysOn ? onBiometric : null,
                    child: Icon(FIcons.fingerprint, size: 28, color: c.fg),
                  )
                else
                  const SizedBox.square(dimension: _key),
                key('0'),
                _LockKey(
                  semanticLabel: l10n.t('delete'),
                  plain: true,
                  onTap: !busy && entered > 0 ? onBackspace : null,
                  child: Icon(FIcons.delete, size: 26, color: c.fg),
                ),
              ]),
            ],
          ),
        ),
        const SizedBox(height: LnSpace.lg),
        if (stage == LockStage.unlock)
          LnTappable(
            onTap: onForgot,
            semanticLabel: l10n.t('lk_forgot'),
            excludeChildSemantics: true,
            child: ConstrainedBox(
              constraints: const BoxConstraints(minHeight: LnSize.minTouch),
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: LnSpace.md),
                child: Center(
                  widthFactor: 1,
                  child: Text(
                    l10n.t('lk_forgot'),
                    style: ln.text.captionStrong.copyWith(color: c.fgMuted),
                  ),
                ),
              ),
            ),
          )
        else
          const SizedBox(height: LnSize.minTouch),
      ],
    );
    return _LockPage(
      label: l10n.t('lk_title'),
      leading: choosing
          ? CircleIconButton(
              icon: const Icon(FIcons.x),
              semanticLabel: l10n.t('sh_cancel'),
              onTap: busy ? null : onCancel,
            )
          : null,
      padding: padding,
      child: content,
    );
  }
}

/// «نسيت الرمز؟»: what signing out does, «تسجيل الخروج» and back to the keypad.
class LockForgotView extends StatelessWidget {
  const LockForgotView({
    super.key,
    this.onSignOut,
    this.onBack,
    this.signingOut = false,
    this.error,
  });

  final VoidCallback? onSignOut;
  final VoidCallback? onBack;
  final bool signingOut;

  /// Why the last sign-out did not go through.
  final String? error;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final l10n = context.l10n;
    registerLockStrings(l10n);
    return _LockPage(
      label: l10n.t('lk_forgot'),
      leading: CircleIconButton(
        // Lucide chevrons mirror themselves in RTL (matchTextDirection).
        icon: const Icon(FIcons.chevronLeft),
        semanticLabel: l10n.t('back'),
        onTap: signingOut ? null : onBack,
      ),
      padding: MediaQuery.paddingOf(context),
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 360),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Center(
              child: Image.asset(
                'assets/brand/logo.png',
                width: 56,
                height: 56,
                excludeFromSemantics: true,
              ),
            ),
            const SizedBox(height: LnSpace.lg),
            Semantics(
              header: true,
              child: Text(
                l10n.t('lk_forgot'),
                textAlign: TextAlign.center,
                style: ln.text.display.copyWith(color: c.fg),
              ),
            ),
            const SizedBox(height: LnSpace.sm),
            Text(
              l10n.t('lk_forgotBody'),
              textAlign: TextAlign.center,
              style: ln.text.body.copyWith(color: c.fgMuted),
            ),
            if (error != null) ...[
              const SizedBox(height: LnSpace.md),
              Semantics(
                liveRegion: true,
                child: Text(
                  error!,
                  textAlign: TextAlign.center,
                  style: ln.text.captionStrong.copyWith(color: c.error),
                ),
              ),
            ],
            const SizedBox(height: LnSpace.xxl),
            BlockButton(
              label: l10n.t('logout'),
              variant: BlockButtonVariant.destructive,
              loading: signingOut,
              onPressed: onSignOut,
            ),
            const SizedBox(height: LnSpace.sm),
            BlockButton(
              label: l10n.t('sh_cancel'),
              variant: BlockButtonVariant.secondary,
              onPressed: signingOut ? null : onBack,
            ),
          ],
        ),
      ),
    );
  }
}

/// What hides the app while Lonora is not in front: the page with the mark alone.
class LockCover extends StatelessWidget {
  const LockCover({super.key});

  @override
  Widget build(BuildContext context) => ColoredBox(
    color: context.ln.colors.bg,
    child: Center(
      child: Image.asset(
        'assets/brand/logo.png',
        width: 96,
        height: 96,
        excludeFromSemantics: true,
      ),
    ),
  );
}

/// The lock's full-screen page: the canvas, an optional circle at the top start, and [child]
/// centred (scrolling when the screen is short or the text large). A route named [label] for the
/// screen reader, which announces it when it appears.
class _LockPage extends StatelessWidget {
  const _LockPage({
    required this.label,
    required this.child,
    required this.padding,
    this.leading,
  });

  final String label;
  final Widget child;
  final EdgeInsets padding;
  final Widget? leading;

  @override
  Widget build(BuildContext context) {
    final c = context.ln.colors;
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: c.isDark ? SystemUiOverlayStyle.light : SystemUiOverlayStyle.dark,
      child: Semantics(
        scopesRoute: true,
        namesRoute: true,
        explicitChildNodes: true,
        label: label,
        child: ColoredBox(
          color: c.bg,
          child: Padding(
            padding: EdgeInsets.only(top: padding.top, bottom: padding.bottom),
            child: Column(
              children: [
                SizedBox(
                  height: 10 + LnSize.minTouch,
                  child: Align(
                    alignment: AlignmentDirectional.bottomStart,
                    child: Padding(
                      padding: const EdgeInsetsDirectional.only(start: 14),
                      child: leading,
                    ),
                  ),
                ),
                Expanded(
                  child: LayoutBuilder(
                    builder: (context, box) => SingleChildScrollView(
                      padding: const EdgeInsets.symmetric(
                        horizontal: LnSpace.pageGutter,
                      ),
                      child: ConstrainedBox(
                        constraints: BoxConstraints(minHeight: box.maxHeight),
                        child: Center(child: child),
                      ),
                    ),
                  ),
                ),
                const SizedBox(height: LnSpace.xl),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// One Ø72 key of the keypad; [plain] keys have no disc (delete).
class _LockKey extends StatelessWidget {
  const _LockKey({
    required this.semanticLabel,
    required this.child,
    this.onTap,
    this.plain = false,
  });

  final String semanticLabel;
  final Widget child;
  final VoidCallback? onTap;
  final bool plain;

  @override
  Widget build(BuildContext context) {
    final c = context.ln.colors;
    return LnTappable(
      onTap: onTap,
      enabled: onTap != null,
      haptic: true,
      semanticLabel: semanticLabel,
      excludeChildSemantics: true,
      child: Opacity(
        opacity: onTap == null ? 0.5 : 1,
        child: Container(
          width: LockView._key,
          height: LockView._key,
          alignment: Alignment.center,
          decoration: plain
              ? null
              : BoxDecoration(color: c.fill4, shape: BoxShape.circle),
          child: child,
        ),
      ),
    );
  }
}

/// Lays the lock over [child] (the whole app, under the theme) for [controller], and drives it
/// from the app's lifecycle and the session in the store.
class AppLockGate extends StatefulWidget {
  const AppLockGate({super.key, required this.controller, required this.child});

  final AppLockController controller;
  final Widget child;

  /// Whether the lock or its cover is over [context]'s part of the app: what is there is not
  /// read out (a heads-up banner arriving under the lock).
  static bool hides(BuildContext context) {
    final gate = context.findAncestorStateOfType<_AppLockGateState>();
    return gate != null && gate._layer != LockLayer.none;
  }

  @override
  State<AppLockGate> createState() => _AppLockGateState();
}

class _AppLockGateState extends State<AppLockGate> with WidgetsBindingObserver {
  /// The pages' own answer to «can back go back?», restored when the lock goes.
  bool _pagesCanPop = false;
  bool _blocking = false;

  /// Back is the lock's own (a new code, «نسيت الرمز؟»), not Android's.
  bool _backOurs = false;
  bool _forgot = false;
  bool _signingOut = false;
  bool _signOutFailed = false;
  Timer? _coolDown;

  /// What the last build laid over the app.
  LockLayer _layer = LockLayer.none;

  AppLockController get _lock => widget.controller;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _lock.addListener(_changed);
    unawaited(_lock.load());
  }

  @override
  void didUpdateWidget(AppLockGate old) {
    super.didUpdateWidget(old);
    if (old.controller != widget.controller) {
      old.controller.removeListener(_changed);
      widget.controller.addListener(_changed);
      unawaited(widget.controller.load());
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _lock.removeListener(_changed);
    _coolDown?.cancel();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) =>
      _lock.lifecycle(state);

  /// Back while the keypad is up: «نسيت الرمز؟» returns to the keypad, a new code is cancelled;
  /// the pages behind never move.
  @override
  Future<bool> didPopRoute() async {
    if (_lock.layer != LockLayer.keypad) return false;
    if (_forgot) {
      if (!_signingOut) _showForgot(false);
    } else {
      _lock.cancelChoosing();
    }
    return true;
  }

  void _changed() {
    if (!mounted) return;
    if (_lock.layer != LockLayer.keypad) {
      _forgot = false;
      _signingOut = false;
      _signOutFailed = false;
    }
    _syncBack();
    _syncCoolDown();
    setState(() {});
  }

  void _showForgot(bool on) {
    setState(() {
      _forgot = on;
      _signOutFailed = false;
    });
    _syncBack();
  }

  /// Tells Android who takes back. While the code is asked Android does (back leaves Lonora, as
  /// on the first page); a new code or «نسيت الرمز؟» takes it here (didPopRoute); without the
  /// keypad, the pages' own answer.
  void _syncBack() {
    final blocking = _lock.layer == LockLayer.keypad;
    final ours = blocking && (_forgot || _lock.stage != LockStage.unlock);
    if (blocking == _blocking && ours == _backOurs) return;
    _blocking = blocking;
    _backOurs = ours;
    NavigationNotification(canHandlePop: blocking ? ours : _pagesCanPop)
        .dispatch(context);
  }

  /// Ticks once a second while the cool-down runs (its countdown, then the keys come back).
  void _syncCoolDown() {
    if (_lock.coolingUntil != null) {
      _coolDown ??= Timer.periodic(const Duration(seconds: 1), (_) {
        if (_lock.coolingUntil == null) {
          _coolDown?.cancel();
          _coolDown = null;
        }
        if (mounted) setState(() {});
      });
    } else {
      _coolDown?.cancel();
      _coolDown = null;
    }
  }

  Future<void> _signOut() async {
    if (_signingOut) return;
    setState(() {
      _signingOut = true;
      _signOutFailed = false;
    });
    try {
      // The lock stays over the app until the session is gone; the owner's sign-out then removes
      // it (AppLockController.session).
      await context.dispatchAndWait(SignOutAction());
    } catch (_) {
      // Told below: the session is still there.
    }
    // Signed out, the lock goes with the session (_changed).
    if (!mounted || !context.getRead<AppState>().session.signedIn) return;
    // Still signed in: «نسيت الرمز؟» stays, with a line saying so, to try again.
    setState(() {
      _signingOut = false;
      _signOutFailed = true;
    });
  }

  @override
  Widget build(BuildContext context) {
    final session = context.getSelect<AppState, SessionState>((s) => s.session);
    final server = session.server;
    final owner = session.owner;
    final key = session.signedIn && server != null && owner != null
        ? lockOwner(server, owner.id)
        : null;
    final signedOut = session.status == SessionStatus.signedOut;
    final expired = signedOut && session.expired;
    if (key != _lock.ownerSeen ||
        signedOut != _lock.signedOutSeen ||
        expired != _lock.expiredSeen) {
      // The store changed: tell the lock after this frame (it notifies its listeners).
      WidgetsBinding.instance.addPostFrameCallback(
        (_) =>
            _lock.session(owner: key, signedOut: signedOut, expired: expired),
      );
    }
    // Until the lock has heard of a new session, a signed-in frame is covered.
    final unheard = key != null && _lock.ownerSeen != key;
    final layer = unheard
        ? (_lock.loaded && _lock.settingsOwner != key
              ? LockLayer.none
              : LockLayer.cover)
        : _lock.layer;
    _layer = layer;
    final blocking = layer == LockLayer.keypad;
    // The pages are not on screen behind the keypad, nor behind the cover at launch, before the
    // lock is known: a conversation there marks nothing read and keeps its notification until
    // the code opens Lonora. Any other cover (a pulled-down shade, Lonora away or just back
    // while the boot clock answers) leaves them be: what is open stays open.
    final shown =
        !blocking && !(layer == LockLayer.cover && (unheard || !_lock.loaded));
    return Stack(
      fit: StackFit.expand,
      children: [
        NotificationListener<NavigationNotification>(
          onNotification: (n) {
            _pagesCanPop = n.canHandlePop;
            // While the lock is up the pages' answer waits.
            return _blocking;
          },
          // The cover alone keeps focus (a pulled-down shade does not close the keyboard).
          child: ExcludeFocus(
            excluding: blocking,
            child: ExcludeSemantics(
              excluding: blocking,
              child: TickerMode(enabled: shown, child: widget.child),
            ),
          ),
        ),
        if (layer == LockLayer.cover) const LockCover(),
        if (blocking && _forgot)
          LockForgotView(
            signingOut: _signingOut,
            error: _signOutFailed
                ? context.l10n.errorText('request_failed')
                : null,
            onBack: () => _showForgot(false),
            onSignOut: () => unawaited(_signOut()),
          ),
        if (blocking && !_forgot)
          LockView(
            stage: _lock.stage,
            prompt: _lock.prompt,
            triesLeft: _lock.triesLeft,
            entered: _lock.entered,
            bad: _lock.bad,
            busy: _lock.busy,
            coolDownSeconds: _lock.coolDownSeconds,
            biometric: _lock.offersBiometric,
            onDigit: _lock.press,
            onBackspace: _lock.backspace,
            onBiometric: () =>
                unawaited(_lock.unlockWithBiometrics(context.l10n)),
            onCancel: _lock.cancelChoosing,
            onForgot: () => _showForgot(true),
          ),
      ],
    );
  }
}
