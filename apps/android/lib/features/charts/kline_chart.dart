// The market chart: KLineChart 10.1.1 in a locked WebView, the page the server renders the agent's
// captures with (assets/chart, the same vendored build and the same scene mapping as
// apps/chart-renderer). The WebView loads that page from the app's assets and nothing else: no
// network, a strict CSP in the page, JavaScript for the page alone, no file or content access,
// every navigation refused. Flutter speaks to it through the versioned bridge (chart_bridge.dart).
// The chart itself always runs left to right; the screen around it follows the interface.
import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/widgets.dart';
import 'package:webview_flutter/webview_flutter.dart';

import '../../core/json.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import 'chart_bridge.dart';

/// The only page the chart's WebView may show.
final chartPageUrl = Uri.file('/android_asset/flutter_assets/$chartPageAsset')
    .toString();

/// Whether the chart's WebView may go to [url]: the page itself, nothing else.
bool chartNavigationAllowed(String url) => url == chartPageUrl;

/// The touches the chart's WebView takes. In the page it shares them with the list it lies in:
/// a vertical swipe scrolls the page; a horizontal drag, a pinch, a long press and a tap are the
/// chart's. In full screen, or while the owner places a drawing, [allTouches]: every touch.
Set<Factory<OneSequenceGestureRecognizer>> chartGestures({
  required bool allTouches,
}) => allTouches
    ? {Factory<EagerGestureRecognizer>(EagerGestureRecognizer.new)}
    // One factory of each type: the platform view keeps one recognizer per type.
    : {
        Factory<HorizontalDragGestureRecognizer>(
          HorizontalDragGestureRecognizer.new,
        ),
        Factory<ScaleGestureRecognizer>(ScaleGestureRecognizer.new),
        Factory<LongPressGestureRecognizer>(LongPressGestureRecognizer.new),
        Factory<TapGestureRecognizer>(TapGestureRecognizer.new),
      };

/// What the chart page needs of a WebView: [WebViewChartSurface] in the app, a fake in tests.
abstract class ChartSurface {
  /// Loads the page (again, on a retry). [onMessage] gets the page's messages; [onError] a
  /// failure to load it.
  Future<void> load({
    required Color background,
    required ValueChanged<String> onMessage,
    required ValueChanged<String> onError,
  });

  /// Runs [javaScript] in the page.
  Future<void> run(String javaScript);

  /// The page; it takes the touches [chartGestures] gives it.
  Widget build(BuildContext context, {required bool allTouches});
}

/// Makes the chart's surface: the WebView; the web demo (lib/demo) draws the chart in a frame.
ChartSurface Function() newChartSurface = WebViewChartSurface.new;

/// The chart page in a webview_flutter WebView, locked to the page.
class WebViewChartSurface implements ChartSurface {
  // The page asks for no camera, microphone or other device; were it to, the answer is no.
  final _web = WebViewController(
    onPermissionRequest: (request) => unawaited(request.deny()),
  );
  bool _set = false;

  /// Sets the WebView up once, then loads the page. A failed step fails the load before the page
  /// is loaded, and the next load (Retry) sets every step again (each is a setter, and a channel
  /// added again replaces the first).
  @override
  Future<void> load({
    required Color background,
    required ValueChanged<String> onMessage,
    required ValueChanged<String> onError,
  }) async {
    if (!_set) {
      await _lockAndroid(_web.platform);
      await _web.setJavaScriptMode(JavaScriptMode.unrestricted);
      await _web.enableZoom(false);
      await _web.setBackgroundColor(background);
      await _web.addJavaScriptChannel(
        chartChannel,
        onMessageReceived: (message) => onMessage(message.message),
      );
      await _web.setNavigationDelegate(
        NavigationDelegate(
          onNavigationRequest: (request) => chartNavigationAllowed(request.url)
              ? NavigationDecision.navigate
              : NavigationDecision.prevent,
          onWebResourceError: (error) {
            if (error.isForMainFrame ?? true) onError('chart_page_unavailable');
          },
        ),
      );
      _set = true;
    }
    await _web.loadFlutterAsset(chartPageAsset);
  }

  /// The Android WebView settings webview_flutter's shared API does not reach: no file or content
  /// URLs (the page is an asset, which stays readable) and no location. They are methods of
  /// webview_flutter_android's controller, which this app does not depend on directly, so they are
  /// called by name. On Android a failure fails the page (no chart rather than an open WebView).
  static Future<void> _lockAndroid(Object platform) async {
    if (defaultTargetPlatform != TargetPlatform.android) return;
    final dynamic android = platform;
    await android.setAllowFileAccess(false);
    await android.setAllowContentAccess(false);
    await android.setGeolocationEnabled(false);
  }

  @override
  Future<void> run(String javaScript) => _web.runJavaScript(javaScript);

  @override
  Widget build(BuildContext context, {required bool allTouches}) =>
      WebViewWidget(
        controller: _web,
        gestureRecognizers: chartGestures(allTouches: allTouches),
      );
}

enum ChartPageStatus { loading, ready, failed }

/// The chart page of one screen: loads it once, keeps what it should show, sends only what
/// changed, and hands the owner's placed drawings to [onDrawn]. The screen owns it, so the page
/// lives on while its view moves (full screen) or scrolls away. The page fails as a whole when it
/// does not load or answer ([status]); a scene it cannot draw fails that chart alone
/// ([failedChart]), and the next scene is sent as usual.
class ChartPageController extends ChangeNotifier {
  ChartPageController({
    ChartSurface Function()? surface,
    this.readyTimeout = const Duration(seconds: 15),
  }) : _create = surface ?? newChartSurface;

  final ChartSurface Function() _create;

  /// How long the page may take to say it is ready before it counts as failed.
  final Duration readyTimeout;

  /// The owner placed a drawing (its type and geometry, chart_bridge.dart).
  ValueChanged<Json>? onDrawn;

  /// The owner placed points the server would refuse (a code, chart_bridge.dart
  /// `chartUnplacedCodes`); the page has armed the tool again.
  ValueChanged<String>? onUnplaced;

  ChartSurface? _surface;
  Color _background = const Color(0xFF000000);
  Timer? _timer;
  bool _disposed = false;

  ChartPageStatus _status = ChartPageStatus.loading;
  ChartPageStatus get status => _status;

  /// Why the page, or the scene of [failedChart], failed (a code; the owner reads a sentence).
  String? failure;

  /// The chart the page last drew.
  String? appliedChart;

  /// The chart whose scene, the last one sent, the page could not draw (refused or failed).
  String? failedChart;

  // What the page should show, and what it was last sent (sent again after a reload).
  final _wanted = <String, String>{};
  final _sent = <String, String>{};

  // The scene last given, and what of it the page draws: one that differs only in its quote or
  // stamps (each live quote) is not sent, as the page would redraw the chart for nothing.
  (Json, String?, String)? _given;
  String? _drawable;
  String? _wantedChart;
  String? _sentChart;

  ChartSurface get surface => _surface ??= _start();

  ChartSurface _start() {
    final surface = _create();
    _surface = surface;
    _load(surface);
    return surface;
  }

  void _load(ChartSurface surface) {
    _timer?.cancel();
    _timer = Timer(readyTimeout, () => _fail('chart_page_timeout'));
    surface
        .load(background: _background, onMessage: _receive, onError: _fail)
        .catchError((Object _) => _fail('chart_page_unavailable'));
  }

  /// Loads the page again after a failure, of the page or of a scene.
  void retry() {
    _sent.clear();
    appliedChart = null;
    failedChart = null;
    _set(ChartPageStatus.loading);
    _load(surface);
  }

  /// What the page should show: its colours, the scene (null: none yet) and the drawing tool.
  /// Only what changed is sent, in that order, once the page is ready.
  void show({
    required ChartTheme theme,
    required Json? scene,
    required String? accountId,
    required String locale,
    required String? tool,
  }) {
    _background = theme.background;
    _wanted['theme'] = chartThemeMessage(theme);
    _wanted['tool'] = chartToolMessage(tool);
    if (scene == null) {
      _wanted.remove('scene');
      _given = _drawable = _wantedChart = null;
    } else if ((scene, accountId, locale) != _given) {
      _given = (scene, accountId, locale);
      final drawable = chartSceneDrawn(
        scene,
        accountId: accountId,
        locale: locale,
      );
      if (drawable != _drawable) {
        _drawable = drawable;
        _wantedChart = asString(scene['chart_id']);
        _wanted['scene'] = chartSceneMessage(
          scene,
          accountId: accountId,
          locale: locale,
        );
      }
    }
    _flush();
  }

  void _flush() {
    if (_status != ChartPageStatus.ready || _disposed) return;
    for (final key in const ['theme', 'tool', 'scene']) {
      final message = _wanted[key];
      if (message == null || _sent[key] == message) continue;
      _sent[key] = message;
      if (key == 'scene') {
        _sentChart = _wantedChart;
        if (failedChart != null) {
          failedChart = null;
          notifyListeners();
        }
      }
      surface
          .run(chartPageCall(message))
          .catchError((Object _) => _fail('chart_page_unavailable'));
    }
  }

  void _receive(String text) {
    if (_disposed) return;
    switch (parseChartPageMessage(text)) {
      case ChartPageReady():
        _timer?.cancel();
        _sent.clear();
        _set(ChartPageStatus.ready);
        _flush();
      case ChartPageApplied(:final chartId):
        if (appliedChart != chartId || failedChart == chartId) {
          appliedChart = chartId;
          if (failedChart == chartId) failedChart = null;
          notifyListeners();
        }
      case ChartPageFailed(:final chartId, :final code):
        // The scene last sent (a refusal names no chart when the scene had none).
        final sent = _sentChart;
        if (sent != null && (chartId == null || chartId == sent)) {
          failedChart = sent;
          failure = code;
          notifyListeners();
        }
      case ChartPageDrawn(:final drawing):
        onDrawn?.call(drawing);
      case ChartPageUnplaced(:final code):
        onUnplaced?.call(code);
      case null:
        break;
    }
  }

  void _fail(String code) {
    if (_disposed || _status == ChartPageStatus.failed) return;
    _timer?.cancel();
    failure = code;
    _set(ChartPageStatus.failed);
  }

  void _set(ChartPageStatus status) {
    if (_status == status) return;
    _status = status;
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _timer?.cancel();
    super.dispose();
  }
}

/// The chart of [scene] (the server's scene JSON) on [controller]'s page, with a loading veil
/// until the page has drawn this chart and a retry when it cannot. [tool] is the drawing type the
/// owner's taps place (null: none). Without a scene (the next one loads, or there is none) it
/// stays veiled, so the screen keeps it, and its WebView, in place.
class KLineChartView extends StatefulWidget {
  const KLineChartView({
    super.key,
    required this.controller,
    required this.scene,
    this.accountId,
    this.tool,
    this.allTouches = false,
    this.semanticLabel,
  });

  final ChartPageController controller;
  final Json? scene;
  final String? accountId;
  final String? tool;

  /// The chart takes every touch on it (full screen, placing a drawing); else a vertical swipe
  /// is the page's ([chartGestures]).
  final bool allTouches;
  final String? semanticLabel;

  @override
  State<KLineChartView> createState() => _KLineChartViewState();
}

class _KLineChartViewState extends State<KLineChartView>
    with AutomaticKeepAliveClientMixin {
  // Scrolled away in a list, the page keeps its place and zoom.
  @override
  bool get wantKeepAlive => true;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _show();
  }

  @override
  void didUpdateWidget(KLineChartView old) {
    super.didUpdateWidget(old);
    _show();
  }

  void _show() => widget.controller.show(
    theme: ChartTheme.of(context.ln.colors),
    scene: widget.scene,
    accountId: widget.accountId,
    locale: context.l10n.lang,
    tool: widget.tool,
  );

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final ln = context.ln;
    final c = ln.colors;
    final page = widget.controller;
    return ListenableBuilder(
      listenable: page,
      builder: (context, _) {
        final chart = widget.scene?['chart_id'];
        final failed =
            page.status == ChartPageStatus.failed ||
            (chart != null && page.failedChart == chart);
        final drawn =
            page.status == ChartPageStatus.ready &&
            chart != null &&
            page.appliedChart == chart;
        return Stack(
          fit: StackFit.expand,
          children: [
            Semantics(
              container: true,
              image: true,
              label: widget.semanticLabel,
              child: ExcludeSemantics(
                child: page.surface.build(
                  context,
                  allTouches: widget.allTouches,
                ),
              ),
            ),
            if (failed)
              ColoredBox(
                color: c.bg,
                child: SingleChildScrollView(
                  child: ErrorState(
                    title: context.t('chartRendererUnavailable'),
                    retryLabel: context.t('retry'),
                    onRetry: page.retry,
                  ),
                ),
              )
            else if (!drawn)
              Semantics(
                container: true,
                child: ColoredBox(
                  color: c.bg,
                  child: Center(
                    child: LnSpinner(
                      size: 24,
                      semanticLabel: context.t('sh_loading'),
                    ),
                  ),
                ),
              ),
          ],
        );
      },
    );
  }
}
