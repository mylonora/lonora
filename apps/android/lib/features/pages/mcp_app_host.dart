// The host of one MCP app view (11 §1272, port of Rakazo's createMcpAppHost): reads the app's
// HTML from its hidden artifact, loads it in the shell (mcp_app_document.dart) and answers the
// app's JSON-RPC: ui/initialize, ping, ui/request-display-mode (inline only), ui/open-link and
// ui/message (each after one tap of the reader, a link only once they confirm it, a message into
// the chat's composer and never sent), and its height reports. The app calls no tool. Without
// ui/initialize within 15 seconds the view is dropped.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart' show Color;

import '../../app/services.dart';
import '../../core/api/api_client.dart';
import '../../core/json.dart';
import '../../core/models/models.dart';
import 'mcp_app_document.dart';
import 'page_bridge.dart' show PageTapGate;
import 'page_viewer_document.dart' show pageLinkRequest;
import 'sandboxed_web_view.dart';

const mcpAppMinHeight = 80.0;
const mcpAppMaxHeight = 560.0;
const mcpAppStartTimeout = Duration(seconds: 15);
const mcpAppMessageMax = 2000;
const _protocolVersion = '2025-06-18';

/// What the view is told about where it runs.
typedef McpAppLook = ({
  String theme,
  String locale,
  String timeZone,
  Color background,
});

class McpAppHost extends ChangeNotifier {
  McpAppHost({
    required this.block,
    PageSurface Function()? surface,
    this.startTimeout = mcpAppStartTimeout,
  }) : _create = surface ?? (() => WebViewPageSurface(appShell: true));

  final AppBlock block;
  final PageSurface Function() _create;
  final Duration startTimeout;
  final taps = PageTapGate();

  /// Puts the app's message into the chat's composer.
  ValueChanged<String>? onMessage;

  /// Asks the reader whether to open the app's link (the whole address shown).
  Future<bool> Function(String url)? confirmLink;

  /// Opens a confirmed link outside the app.
  Future<void> Function(String url)? openLink;

  PageSurface? _surface;
  PageSurface get surface => _surface ??= _create();

  double height = mcpAppMinHeight;
  bool started = false;

  /// The view could not be read or did not start: the card draws nothing.
  bool failed = false;
  McpAppLook? _look;
  Timer? _timer;
  bool _disposed = false;

  Future<void> open(McpAppLook look) async {
    _look = look;
    _timer = Timer(startTimeout, () {
      if (!started) _fail();
    });
    try {
      final bytes = await sl<ApiClient>().bytes(
        '/artifacts/${block.artifactId}/file',
      );
      if (_disposed) return;
      await surface.load(
        mcpAppShellDocument(
          utf8.decode(bytes, allowMalformed: true),
          connectDomains: block.connectDomains,
          resourceDomains: block.resourceDomains,
        ),
        background: look.background,
        onMessage: receive,
        onError: (_) => _fail(),
      );
    } catch (_) {
      _fail();
    }
  }

  /// One message the app posted.
  void receive(String raw) {
    if (_disposed || failed) return;
    final Json message;
    try {
      message = asJson(jsonDecode(raw));
    } catch (_) {
      return;
    }
    final method = asString(message['method']);
    final id = message['id'];
    final params = asJson(message['params']);
    if (method == null) return;
    if (id == null) return _notification(method, params);
    if (id is! String && id is! num) return;
    unawaited(_request(id, method, params));
  }

  void _notification(String method, Json params) {
    switch (method) {
      case 'ui/notifications/initialized':
        unawaited(
          _send({
            'jsonrpc': '2.0',
            'method': 'ui/notifications/tool-input',
            'params': {'arguments': block.toolArguments},
          }),
        );
        unawaited(
          _send({
            'jsonrpc': '2.0',
            'method': 'ui/notifications/tool-result',
            'params': block.toolResult,
          }),
        );
      case 'ui/notifications/size-changed':
        final next = asDouble(params['height']);
        if (next == null) return;
        height = next.clamp(mcpAppMinHeight, mcpAppMaxHeight);
        notifyListeners();
    }
  }

  Future<void> _request(Object id, String method, Json params) async {
    switch (method) {
      case 'ui/initialize':
        started = true;
        _timer?.cancel();
        notifyListeners();
        return _result(id, {
          'protocolVersion':
              asString(params['protocolVersion']) ?? _protocolVersion,
          'hostInfo': {'name': 'Lonora', 'version': '2'},
          'hostCapabilities': {'openLinks': <String, Object?>{}},
          'hostContext': _context(),
        });
      case 'ping':
        return _result(id, {});
      case 'ui/request-display-mode':
        return _result(id, {'mode': 'inline'});
      case 'ui/open-link':
        final url = pageLinkRequest(params);
        final confirm = confirmLink, open = openLink;
        if (url == null || confirm == null || open == null || !taps.take()) {
          return _error(id, 'not_allowed');
        }
        if (!await confirm(url)) return _error(id, 'declined');
        await open(url);
        return _result(id, {});
      case 'ui/message':
        final text = _messageText(params['content'])?.trim() ?? '';
        final put = onMessage;
        if (text.isEmpty ||
            text.length > mcpAppMessageMax ||
            put == null ||
            !taps.take()) {
          return _error(id, 'not_allowed');
        }
        put(text);
        return _result(id, {});
      default:
        return _send({
          'jsonrpc': '2.0',
          'id': id,
          'error': {'code': -32601, 'message': 'method_not_found'},
        });
    }
  }

  Json _context() {
    final look = _look;
    return {
      if (look != null) ...{
        'theme': look.theme,
        'locale': look.locale,
        'timeZone': look.timeZone,
      },
      'displayMode': 'inline',
      'availableDisplayModes': ['inline'],
      'containerDimensions': {'maxHeight': mcpAppMaxHeight.round()},
      'platform': 'mobile',
      'deviceCapabilities': {'touch': true, 'hover': false},
    };
  }

  /// The text of a `ui/message`: one text content or a list of them.
  static String? _messageText(Object? content) {
    final parts = content is List ? content : [content];
    final texts = [
      for (final part in parts)
        if (asString(asJson(part)['type']) == 'text')
          asString(asJson(part)['text']) ?? '',
    ];
    return texts.isEmpty ? null : texts.join('\n');
  }

  Future<void> _result(Object id, Json result) =>
      _send({'jsonrpc': '2.0', 'id': id, 'result': result});

  Future<void> _error(Object id, String message) => _send({
    'jsonrpc': '2.0',
    'id': id,
    'error': {'code': -32000, 'message': message},
  });

  Future<void> _send(Json message) async {
    if (_disposed) return;
    try {
      await surface.run(
        'window.lonoraToApp(${jsonEncode(jsonEncode(message))})',
      );
    } catch (_) {
      // The view went away.
    }
  }

  void _fail() {
    if (failed || _disposed) return;
    failed = true;
    _timer?.cancel();
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _timer?.cancel();
    unawaited(_surface?.dispose().catchError((Object _) {}));
    super.dispose();
  }
}
