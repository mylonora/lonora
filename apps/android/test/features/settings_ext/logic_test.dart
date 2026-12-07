// The non-trivial rules of the WP-A2 pages: broker bodies and identities, domain and feed checks, MCP
// tool counts, runs in progress.
import 'package:flutter/widgets.dart' show Locale;
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/features/settings/integrations/integrations_data.dart';
import 'package:lonora/features/settings/running/running_data.dart';

import 'ext_harness.dart';
import 'fixtures.dart';

void main() {
  setUpAll(() async {
    TestWidgetsFlutterBinding.ensureInitialized();
    await setUpExtTests();
  });

  group('integrations', () {
    test('broker bodies carry every field, empty ones as null', () {
      expect(
        brokerBody('metaapi', {'account_id': ' 7310 ', 'api_key': 'x' * 10}),
        {
          'provider': 'metaapi',
          'enabled': true,
          'account_id': '7310',
          'api_key': 'x' * 10,
          'region': null,
        },
      );
      expect(brokerBody('simulation', {'account_id': 'p1', 'api_key': 'k'}), {
        'provider': 'simulation',
        'enabled': true,
        'account_id': 'p1',
      });
    });

    test('a broker identity counts only for its connection version', () {
      final row = BrokerConnection.fromJson(connectionsJson.first);
      expect(row.identity?.login, '7310455');
      expect(row.number, '7310455');
      final stale = BrokerConnection.fromJson({
        ...connectionsJson.first,
        'version': 2,
      });
      expect(stale.identity, isNull);
      // A MetaApi provisioning id is never shown as an account number.
      expect(stale.number, isNull);
      final sim = BrokerConnection.fromJson(connectionsJson.last);
      expect(sim.isSimulation, isTrue);
      expect(sim.number, 'paper-01');
    });

    test('domains and feed links as the Web accepts them', () {
      expect(
        normalizeDomain('https://WWW.Reuters.com/markets'),
        'www.reuters.com',
      );
      expect(normalizeDomain('ft.com'), 'ft.com');
      expect(normalizeDomain('not a domain'), isNull);
      expect(normalizeDomain('localhost'), isNull);
      expect(isFeedUrl('https://feeds.reuters.com/x.xml'), isTrue);
      expect(isFeedUrl('ftp://feeds.example.com'), isFalse);
    });

    test('MCP tools by level in each language', () {
      final server = {
        'trusted_tools': ['a', 'b', 'c', 'd'],
        'write_tools': ['d'],
      };
      testL10n.setLocale(const Locale('en'));
      expect(
        mcpLevelText(testL10n, server),
        '3 read tools\u00a0· one non-financial write tool',
      );
      expect(
        mcpLevelText(testL10n, {
          'trusted_tools': [for (var i = 0; i < 13; i++) 't$i'],
          'write_tools': ['t0', 't1'],
        }),
        '11 read tools\u00a0· two non-financial write tools',
      );
      expect(mcpLevelText(testL10n, {'trusted_tools': []}), '');
      testL10n.setLocale(const Locale('ar'));
      expect(
        mcpLevelText(testL10n, server),
        '3 أدوات قراءة\u00a0· أداة كتابة غير مالية واحدة',
      );
      expect(
        mcpLevelText(testL10n, {
          'trusted_tools': [for (var i = 0; i < 13; i++) 't$i'],
          'write_tools': ['t0', 't1'],
        }),
        '11 أداة قراءة\u00a0· أداتا كتابة غير مالية',
      );
    });

    test('the capability report finds feeds, Telegram and the rest', () {
      final report = CapabilityReport(capabilitiesJson);
      expect(report.feedDomains.map((s) => s['identifier']), [
        'reuters.com',
        'ft.com',
      ]);
      expect(report.githubSources, hasLength(1));
      expect(report.telegram?['id'], 'i-telegram');
      expect(report.otherIntegrations.single['id'], 'i-calendar');
      expect(report.sourceOf(report.mcpServers.first)?['id'], 's-mcp');
    });
  });

  group('running', () {
    test('runs in progress: unfinished, parents only, newest first', () {
      final runs = runsInProgress(activeRuns());
      expect(runs.map((r) => r.id), ['r-1', 'r-2']);
    });

    test('a child whose parent finished is listed on its own', () {
      final runs = runsInProgress([
        Run.fromJson({
          'id': 'child',
          'thread_id': 't',
          'agent_id': 'a',
          'parent_run_id': 'done-parent',
          'status': 'running',
        }),
      ]);
      expect(runs.single.id, 'child');
    });

    test('processes group by agent in server order', () {
      final view = WorkspaceRunning.fromJson(runningJson);
      expect(view.byAgent.keys, ['a-gold', 'a-research']);
      expect(view.byAgent['a-gold'], hasLength(2));
      expect(view.processes[1].stopping, isTrue);
      expect(view.processes.first.key, 'a-gold:4121');
    });
  });
}
