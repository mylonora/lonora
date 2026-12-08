// What the server says about itself before this app talks to it (11 §10.4, `GET /version`).
// This app speaks protocol 2 only: a server still on protocol 1 is updating, so the app says so
// and asks again when it comes to the front (or on «Retry»); a server whose minimum client
// version is above this build needs the update flow of this folder. A read that fails decides
// nothing (offline use goes on), and there is no timer.
import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../app/services.dart';
import '../../design/design.dart';
import '../../features/settings/settings_core_data.dart'
    show ServerVersion, fetchServerVersion;
import '../../l10n/l10n.dart';
import '../platform_strings.dart';
import 'update_manifest.dart' show compareVersionNames;

enum ServerGate { open, updating, appOutdated }

/// What [server] means for this build ([appVersion]).
ServerGate serverGateFor(ServerVersion server, String appVersion) {
  if (server.eventsProtocol < 2) return ServerGate.updating;
  final minimum = server.minClientVersion;
  if (minimum != null && compareVersionNames(minimum, appVersion) > 0) {
    return ServerGate.appOutdated;
  }
  return ServerGate.open;
}

class ServerGateController extends ChangeNotifier {
  static final instance = ServerGateController();

  /// While the server accepts this app it is asked again at most this often.
  static const recheckAfter = Duration(hours: 6);

  ServerGate _gate = ServerGate.open;
  DateTime? _checkedAt;
  bool _checking = false;

  ServerGate get gate => _gate;

  @visibleForTesting
  Future<ServerVersion> Function() read = fetchServerVersion;
  @visibleForTesting
  String Function() appVersion = () => appInfo.version;
  @visibleForTesting
  DateTime Function() clock = DateTime.now;

  /// Asks the server: at start, on «Retry» ([force]), and when the app comes to the front while
  /// the gate is shut or the last answer is old. Returns the gate as it stands.
  Future<ServerGate> check({bool force = false}) async {
    final last = _checkedAt;
    final fresh =
        _gate == ServerGate.open &&
        last != null &&
        clock().difference(last) < recheckAfter;
    if (_checking || (!force && fresh)) return _gate;
    _checking = true;
    try {
      final next = serverGateFor(await read(), appVersion());
      _checkedAt = clock();
      if (next != _gate) {
        _gate = next;
        notifyListeners();
      }
    } catch (_) {
      // Offline, or the server is restarting: nothing is decided.
    } finally {
      _checking = false;
    }
    return _gate;
  }
}

/// «The server is updating» over the whole app, with «Retry».
class ServerGateLayer extends StatelessWidget {
  const ServerGateLayer({super.key, required this.controller});

  final ServerGateController controller;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: controller,
    builder: (context, _) {
      if (controller.gate != ServerGate.updating) {
        return const SizedBox.shrink();
      }
      registerPlatformStrings(context.l10n);
      return ColoredBox(
        color: context.ln.colors.bg,
        child: SafeArea(
          child: EmptyState(
            icon: FIcons.refreshCw,
            title: context.t('pf_serverUpdating'),
            body: context.t('pf_serverUpdatingBody'),
            actionLabel: context.t('retry'),
            onAction: () => unawaited(controller.check(force: true)),
          ),
        ),
      );
    },
  );
}
