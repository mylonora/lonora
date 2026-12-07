// The face that flies from a chat row to the conversation header's avatar.
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/features/chats/face_flight.dart';

void main() {
  testWidgets('a face flies to the header slot, lands there and fades', (
    tester,
  ) async {
    final row = GlobalKey();
    await tester.pumpWidget(
      Directionality(
        textDirection: TextDirection.ltr,
        child: Overlay(
          initialEntries: [
            OverlayEntry(
              builder: (_) => Stack(
                children: [
                  const Positioned(
                    left: 180,
                    top: 20,
                    child: FaceFlightSlot(
                      child: SizedBox(width: 40, height: 40),
                    ),
                  ),
                  Positioned(
                    left: 10,
                    top: 400,
                    child: SizedBox(key: row, width: 56, height: 56),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
    FaceFlight.flyFrom(
      row.currentContext,
      const ColoredBox(key: ValueKey('face'), color: Color(0xFF00FF00)),
    );
    await tester.pump();
    expect(find.byKey(const ValueKey('face')), findsOneWidget);

    await tester.pump(); // the flight starts
    await tester.pump(FaceFlight.duration);
    final landed = tester.getRect(find.byKey(const ValueKey('face')));
    expect(landed.center.dx, moreOrLessEquals(200, epsilon: 0.5));
    expect(landed.center.dy, moreOrLessEquals(40, epsilon: 0.5));
    expect(landed.width, moreOrLessEquals(40, epsilon: 0.5));

    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('face')), findsNothing);
  });
}
