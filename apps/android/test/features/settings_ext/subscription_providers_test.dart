import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/json.dart';
import 'package:lonora/features/agents/settings/model_section.dart';
import 'package:lonora/features/cards/owner_action_card.dart';
import 'package:lonora/features/settings/integrations/integrations_data.dart';
import 'package:lonora/features/settings/integrations/provider_accounts_page.dart';
import 'package:lonora/features/settings/integrations/provider_usage_view.dart';
import 'package:lonora/features/settings/integrations/providers_page.dart';
import 'package:lonora/features/settings/settings_common.dart';
import 'package:lonora/l10n/l10n.dart';

import '../../design/harness.dart';
import 'ext_harness.dart';
import 'fixtures.dart';

const reset = '2040-01-02T14:30:00Z';

Json window(String kind, double fraction) => {
  'kind': kind,
  'remaining': fraction,
  'resets_at': reset,
};

Json reading(List<Json> windows) => {
  'kind': 'subscription',
  'state': windows.isEmpty ? 'unreported' : 'reported',
  'windows': windows,
};

const providerId = 'claude_subscription';
const providerAccount = 'named-fixture';
const fixtureAgent = 'subscription-fixture';

void main() {
  setUpAll(setUpExtTests);

  test('the ring uses the least remaining reported window', () {
    expect(
      leastProviderAllowance(
        reading([window('short', .8), window('weekly', .15)]),
      ),
      .15,
    );
    expect(leastProviderAllowance(reading([])), isNull);
  });

  for (final account in ['legacy', 'named-chatgpt']) {
    testWidgets('ChatGPT shows unreported usage for $account', (tester) async {
      final legacy = account == legacyProviderAccount;
      final api = await setUpExtServices(
        (api) => api.on(
          'GET /providers/$chatgptProvider/accounts/$account/usage',
          (_) => reading([]),
        ),
      );
      await pumpExt(
        tester,
        extStore(),
        ProviderAccountsPage(
          initial: ProviderStatus(
            id: chatgptProvider,
            configured: true,
            supportsAccounts: true,
            legacyConfigured: legacy,
            signIn: legacy ? {'signed_in': true} : null,
            accounts: [
              if (!legacy)
                ProviderAccountInfo(
                  id: account,
                  name: 'ChatGPT at work',
                  access: 'subscription',
                  status: 'connected',
                ),
            ],
          ),
        ),
      );
      expect(
        api.callsTo(
          'GET',
          '/providers/$chatgptProvider/accounts/$account/usage',
        ),
        hasLength(1),
      );
      expect(find.text('Manage usage'), findsOneWidget);
      expect(find.text('This provider does not report usage.'), findsOneWidget);
    });
  }

  testWidgets('a concurrent first read waits for the shared usage result', (
    tester,
  ) async {
    var pending = true;
    await setUpExtServices(
      (api) => api.on(
        'GET /providers/$providerId/accounts/$providerAccount/usage',
        (_) => pending
            ? {'kind': 'subscription', 'state': 'checking', 'windows': []}
            : reading([window('short', .8)]),
      ),
    );
    await pumpExt(
      tester,
      extStore(),
      const SettingsPageScaffold(
        title: 'Lonora',
        children: [
          AccountUsageView(provider: providerId, account: providerAccount),
        ],
      ),
    );
    expect(find.text('This provider does not report usage.'), findsNothing);
    pending = false;
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    expect(find.textContaining('80%'), findsOneWidget);
  });

  final states = {
    'plenty': reading([window('short', .8), window('weekly', .65)]),
    'almost_out': reading([window('short', .8), window('weekly', .12)]),
    'exhausted': reading([window('short', .8), window('weekly', 0)]),
    'unreported': reading([]),
  };

  for (final entry in states.entries) {
    for (final variant in goldenVariants) {
      testWidgets('usage ${entry.key} ${variant.name}', (tester) async {
        await withRealShadows(() async {
          final data = entry.value;
          await setUpExtServices((_) {});
          final store = extStore(locale: variant.locale, theme: variant.theme);
          await pumpExt(
            tester,
            store,
            Builder(
              builder: (context) => SettingsPageScaffold(
                title: context.t('providerUsage'),
                children: [
                  Center(
                    child: ProviderUsageRing(data: data, onTap: () {}),
                  ),
                  ProviderUsageDetails(
                    data: data,
                    backup: entry.key == 'exhausted' ? 'GPT' : null,
                  ),
                ],
              ),
            ),
          );
          await expectLater(
            find.byType(WidgetsApp),
            matchesGoldenFile(
              'goldens/provider_usage_${entry.key}_${variant.name}.png',
            ),
          );
        });
      });
    }
  }

  for (final variant in goldenVariants) {
    testWidgets('chat model settings card ${variant.name}', (tester) async {
      await withRealShadows(() async {
        await setUpExtServices((_) {});
        await pumpExt(
          tester,
          extStore(locale: variant.locale, theme: variant.theme),
          const SettingsPageScaffold(
            title: 'Lonora',
            children: [
              OwnerActionCard(
                threadId: 'fixture-thread',
                row: {
                  'id': 'fixture-card',
                  'kind': 'model_settings',
                  'status': 'pending',
                  'facts': {
                    'agent': {'id': fixtureAgent, 'name': 'Lonora'},
                  },
                },
              ),
            ],
          ),
        );
        await expectLater(
          find.byType(WidgetsApp),
          matchesGoldenFile('goldens/model_settings_card_${variant.name}.png'),
        );
      });
    });

    testWidgets('named providers ${variant.name}', (tester) async {
      await withRealShadows(() async {
        await setUpExtServices(
          (api) => api.on(
            'GET /providers',
            (_) => [
              {'id': 'openai_chatgpt', 'configured': true, 'accounts': []},
              for (final id in [
                'claude_subscription',
                'gemini_subscription',
                'grok_subscription',
                'opencode',
              ])
                {
                  'id': id,
                  'approved_version': '1.0',
                  'configured': id == 'opencode',
                  'accounts': [],
                },
              {'id': 'openai', 'configured': true, 'accounts': []},
            ],
          ),
        );
        await pumpExt(
          tester,
          extStore(locale: variant.locale, theme: variant.theme),
          const ProvidersPage(),
        );
        expect(find.text('OpenCode'), findsOneWidget);
        await expectLater(
          find.byType(WidgetsApp),
          matchesGoldenFile(
            'goldens/subscription_providers_${variant.name}.png',
          ),
        );
      });
    });

    testWidgets('agent model profile ${variant.name}', (tester) async {
      await withRealShadows(() async {
        const selected = {
          'provider': providerId,
          'model': 'sonnet',
          'account_id': providerAccount,
          'reasoning_effort': 'high',
          'provider_options': {'fast': true},
        };
        await setUpExtServices((api) {
          integrationsRoutes(api);
          api.on(
            'GET /agents/$fixtureAgent/model/summary',
            (_) => {
              'record': {
                'revision': 1,
                'chosen_by': 'owner',
                'preference': {'primary': selected, 'backup_mode': 'automatic'},
              },
              'current': {...selected, 'name': 'Sonnet'},
              'accounts': [],
              'available': [
                {
                  ...selected,
                  'name': 'Sonnet',
                  'account_name': 'Work',
                  'reasoning_levels': ['low', 'high'],
                  'options': {
                    'fast': [false, true],
                  },
                },
              ],
              'usage': {
                'requests': 3,
                'input_tokens': 100,
                'output_tokens': 20,
                'days': 30,
              },
            },
          );
          api.on(
            'GET /providers/$providerId/accounts/$providerAccount/usage',
            (_) => states['plenty'],
          );
        });
        await pumpExt(
          tester,
          extStore(locale: variant.locale, theme: variant.theme),
          Builder(
            builder: (context) => SettingsPageScaffold(
              title: context.t('providerSelectProvider'),
              children: const [ModelSection(agentId: fixtureAgent)],
            ),
          ),
        );
        expect(find.byType(ProviderUsageDetails), findsOneWidget);
        await expectLater(
          find.byType(WidgetsApp),
          matchesGoldenFile('goldens/agent_model_profile_${variant.name}.png'),
        );
      });
    });
  }
}
