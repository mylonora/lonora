// `rich_content` validation (fail closed, whole content) and the server-written voice / call /
// command parts. A retired `ui` card part is skipped: the message's content carries its words.
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/json.dart';
import 'package:lonora/core/models/message_parts.dart';

const _artifact = '0f8fad5b-d9cb-469f-a165-70867728950e';

void main() {
  test('a retired card part is skipped and the text parts stay', () {
    final parts = validateRichContent({
      'version': 1,
      'parts': [
        {'type': 'text', 'text': 'lead'},
        {
          'type': 'ui',
          'document': {'v': 2},
        },
      ],
    })!;
    expect(parts.map((p) => p.runtimeType), [TextPart]);
  });

  test('one malformed part rejects the whole rich content', () {
    expect(
      validateRichContent({
        'version': 1,
        'parts': [
          {'type': 'text', 'text': 'ok'},
          {'type': 'text', 'text': 'x', 'html': '<b>'},
        ],
      }),
      isNull,
    );
    expect(validateRichContent({'version': 2, 'parts': []}), isNull);
    expect(validateRichContent({'version': 1, 'parts': []}), isNull);
    expect(
      validateRichContent({
        'version': 1,
        'parts': [
          {'type': 'video', 'url': 'x'},
        ],
      }),
      isNull,
    );
  });

  test('voice parts need 44 integer peaks and a known transcript status', () {
    Json voice({
      List<int>? peaks,
      Object duration = 12.5,
      String status = 'done',
    }) => {
      'version': 1,
      'parts': [
        {
          'type': 'voice',
          'artifact_id': _artifact,
          'duration': duration,
          'peaks': peaks ?? List.filled(44, 50),
          'transcript_status': status,
        },
      ],
    };
    final ok = validateRichContent(voice())!.single as VoicePart;
    expect(ok.duration, 12.5);
    expect(ok.peaks, hasLength(44));
    expect(validateRichContent(voice(peaks: List.filled(43, 1))), isNull);
    expect(validateRichContent(voice(duration: 121)), isNull);
    expect(validateRichContent(voice(status: 'maybe')), isNull);
  });

  test('call and command parts', () {
    final call =
        validateRichContent({
              'version': 1,
              'parts': [
                {
                  'type': 'call',
                  'direction': 'incoming',
                  'duration_seconds': 75,
                  'missed': false,
                },
              ],
            })!.single
            as CallPart;
    expect(call.durationSeconds, 75);
    final command =
        validateRichContent({
              'version': 1,
              'parts': [
                {
                  'type': 'command',
                  'name': 'skill',
                  'argument': 'this file',
                  'skill_id': 's1',
                  'skill_name': 'Summarise',
                },
              ],
            })!.single
            as CommandPart;
    expect(command.skillName, 'Summarise');
    expect(
      validateRichContent({
        'version': 1,
        'parts': [
          {'type': 'command', 'name': 'delete', 'argument': ''},
        ],
      }),
      isNull,
    );
  });
}
