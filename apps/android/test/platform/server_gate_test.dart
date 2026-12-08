// The server's version answer (11 §10.4): below protocol 2 the app says «updating» and asks
// again on foreground or Retry; a minimum client version above this build opens the update flow.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/features/settings/settings_core_data.dart';
import 'package:lonora/platform/updates/server_gate.dart';

import 'platform_harness.dart';

ServerVersion _server({int protocol = 2, String? minimum}) => ServerVersion(
  version: '0.3.0',
  eventsProtocol: protocol,
  minClientVersion: minimum,
);

void main() {
  setUpAll(setUpPlatformTests);

  test('the gate follows the protocol, then the minimum client version', () {
    expect(serverGateFor(_server(protocol: 1), '0.2.0'), ServerGate.updating);
    expect(
      serverGateFor(_server(minimum: '0.2.1'), '0.2.0'),
      ServerGate.appOutdated,
    );
    expect(serverGateFor(_server(minimum: '0.2.0'), '0.2.0'), ServerGate.open);
    expect(serverGateFor(_server(), '0.2.0'), ServerGate.open);
    // A server that does not name its protocol is an old one.
    expect(ServerVersion.fromJson({'version': '0.1.0'}).eventsProtocol, 1);
  });

  testWidgets('«updating» shows over the app and Retry opens it again', (
    tester,
  ) async {
    setPlatformViewport(tester);
    var protocol = 1;
    final controller = ServerGateController()
      ..appVersion = (() => '0.2.0')
      ..read = (() async => _server(protocol: protocol));
    await tester.pumpWidget(
      MaterialApp(
        home: Stack(
          children: [
            const Text('app'),
            ServerGateLayer(controller: controller),
          ],
        ),
      ),
    );
    expect(await controller.check(), ServerGate.updating);
    await tester.pump();
    expect(find.byType(ServerGateLayer), findsOneWidget);
    expect(controller.gate, ServerGate.updating);

    protocol = 2;
    // A shut gate asks again at every foreground, not once per recheck window.
    expect(await controller.check(), ServerGate.open);
  });
}
