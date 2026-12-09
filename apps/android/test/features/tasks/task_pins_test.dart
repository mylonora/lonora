// Pins on a task's outputs live on its ticket; the device's old pins move up once.
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/features/tasks/tasks_data.dart';
import 'package:lonora/features/tasks/ui/task_results.dart';
import 'package:lonora/features/tasks/ui/tasks_cache.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../cards/card_fixtures.dart' show FakeApi;

void main() {
  test(
    'device pins move onto the ticket once; a tap pins on the server',
    () async {
      SharedPreferences.setMockInitialValues({
        'task_pins': ['LON-3/page-1', 'gone/x'],
      });
      final api = FakeApi({
        'PUT /board/tickets/LON-3/pins': (body) => {
          'ref': 'LON-3',
          'status': 'doing',
          'pinned_outputs': (body! as Map)['outputs'],
        },
      });
      await sl.reset();
      sl.registerSingleton<ApiClient>(api);
      TasksCache.instance
        ..loaded = true
        ..value = [
          TaskView.fromTicket({
            'ref': 'LON-3',
            'status': 'doing',
            'pinned_outputs': ['chart-2'],
          }),
        ];

      final pins = TaskPins.instance;
      await pumpEventQueue();
      expect(api.bodies, [
        {
          'outputs': ['chart-2', 'page-1'],
        },
      ]);
      expect(pins.has('LON-3', 'page-1'), isTrue);
      expect(
        (await SharedPreferences.getInstance()).getStringList('task_pins'),
        isNull,
      );

      await pins.toggle('LON-3', 'chart-2');
      expect(api.bodies.last, {
        'outputs': ['page-1'],
      });
      expect(
        (pins.has('LON-3', 'chart-2'), pins.has('LON-3', 'page-1')),
        (false, true),
      );
    },
  );
}
