import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/features/tasks/tasks_data.dart';
import 'package:lonora/features/tasks/ui/task_strip.dart';

Message _m(String id, String role, [String? run]) => Message.fromJson({
  'id': id,
  'thread_id': 't1',
  'role': role,
  'content': id,
  'run_id': ?run,
});

TaskView _t(String ref, [String? run]) => TaskView.fromTicket({
  'ref': ref,
  'title': ref,
  'status': 'doing',
  'origin_thread_id': 't1',
  'origin_run_id': ?run,
});

void main() {
  test('a task sits under its run\'s last reply, or else the last reply', () {
    final messages = [
      _m('a1', 'agent', 'r1'),
      _m('a2', 'agent', 'r1'),
      _m('u1', 'user'),
      _m('a3', 'agent', 'r2'),
    ];
    final anchors = stripAnchors([
      _t('LON-1', 'r1'),
      _t('LON-2', 'gone'),
      _t('LON-3'),
    ], messages);
    expect(anchors.keys, unorderedEquals(['a2', 'a3']));
    expect(anchors['a2']!.map((t) => t.id), ['LON-1']);
    expect(anchors['a3']!.map((t) => t.id), ['LON-2', 'LON-3']);
    expect(_t('LON-1', 'r1').originThreadId, 't1');
    expect(stripAnchors([_t('LON-1')], [_m('u1', 'user')]), isEmpty);
  });
}
