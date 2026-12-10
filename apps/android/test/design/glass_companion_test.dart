import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/avatar/avatar.dart';
import 'package:lonora/avatar/src/bloub_engine.dart' show BloubState;
import 'package:lonora/design/design.dart';

import 'harness.dart';

void main() {
  group('GlassCompanionController', () {
    test('the lists take it away and keep its place; back returns there', () {
      final c = GlassCompanionController();
      var notified = 0;
      c.addListener(() => notified++);
      expect(c.dock, 'top');
      c.rest('composer');
      expect((c.dock, notified), ('composer', 1));
      c.dockTo('none');
      expect((c.dock, c.place, notified), ('none', 'composer', 2));
      // The chat's place changes quietly while it is away.
      c.rest('top');
      expect((c.dock, notified), ('none', 2));
      c.back();
      expect((c.dock, notified), ('top', 3));
      c.dockTo('top');
      expect(notified, 3);
      c.dispose();
      // A list closing after the shell left does nothing.
      c.back();
    });

    test('the chat places hold it one at a time; a surface of its own holds '
        'it whenever it is on screen', () {
      final c = GlassCompanionController();
      expect(c.holds('top'), isTrue);
      expect(c.holds('composer'), isFalse);
      expect(c.holds('market'), isTrue);
      c.dockTo('pull');
      expect(
        (c.holds('top'), c.holds('pull'), c.holds('me')),
        (false, true, true),
      );
      c.dockTo('none');
      expect((c.holds('pull'), c.holds('me')), (false, false));
    });
  });

  test('a page borrows it while open; the chat moves it quietly meanwhile', () {
    final c = GlassCompanionController();
    var notified = 0;
    c.addListener(() => notified++);
    c.visit('task');
    expect((c.dock, c.holds('task'), c.holds('top')), ('task', true, false));
    c.rest('working');
    expect((c.dock, notified), ('task', 1));
    c.visit(null);
    expect((c.dock, notified), ('working', 2));
  });

  group('GlassAnchor', () {
    Widget app(GlassCompanionController c) => Directionality(
      textDirection: TextDirection.ltr,
      child: GlassCompanionLayer(
        controller: c,
        child: const Stack(
          children: [
            Positioned(
              top: 0,
              left: 0,
              child: GlassAnchor(id: 'top', size: 48, child: Text('T')),
            ),
            Positioned(
              bottom: 0,
              left: 0,
              child: GlassAnchor(id: 'composer', size: 36, child: Text('C')),
            ),
          ],
        ),
      ),
    );

    double opacityOf(WidgetTester tester, String id) => tester
        .widget<AnimatedOpacity>(
          find.descendant(
            of: find.byWidgetPredicate((w) => w is GlassAnchor && w.id == id),
            matching: find.byType(AnimatedOpacity),
          ),
        )
        .opacity;

    testWidgets('it hops from the header to the composer on an arc, the '
        'places empty until it lands', (tester) async {
      final c = GlassCompanionController();
      await tester.pumpWidget(app(c));
      expect(
        (opacityOf(tester, 'top'), opacityOf(tester, 'composer')),
        (1.0, 0.0),
      );
      c.rest('composer');
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
      expect(
        (opacityOf(tester, 'top'), opacityOf(tester, 'composer')),
        (0.0, 0.0),
      );
      // The flying face (the header's own) is drawn by the layer, above the start of its path.
      // The flying face (the header's own) is drawn by the layer.
      expect(
        find.descendant(
          of: find.byType(FittedBox),
          matching: find.text('T', skipOffstage: false),
        ),
        findsOneWidget,
      );
      await tester.pumpAndSettle();
      expect(
        (opacityOf(tester, 'top'), opacityOf(tester, 'composer')),
        (0.0, 1.0),
      );
      expect(find.byType(FittedBox), findsNothing);
      c.dockTo('none');
      await tester.pumpAndSettle();
      expect(opacityOf(tester, 'composer'), 0.0);
    });

    testWidgets('one engine across a hop: the state carries on and a reaction '
        'is not cut', (tester) async {
      final c = GlassCompanionController();
      addTearDown(c.dispose);
      Widget face(LonoraAvatarState state) =>
          LonoraAvatar(agentId: 'agent-1', state: state, size: 36);
      await tester.pumpWidget(
        Directionality(
          textDirection: TextDirection.ltr,
          child: GlassCompanionLayer(
            controller: c,
            child: Stack(
              children: [
                Positioned(
                  top: 0,
                  left: 0,
                  child: GlassAnchor(
                    id: 'top',
                    size: 48,
                    child: face(LonoraAvatarState.writing),
                  ),
                ),
                Positioned(
                  bottom: 0,
                  right: 0,
                  child: GlassAnchor(
                    id: 'composer',
                    size: 36,
                    child: face(LonoraAvatarState.writing),
                  ),
                ),
              ],
            ),
          ),
        ),
      );
      await tester.pump(const Duration(milliseconds: 40));
      final motion = c.motions.active!;
      motion.react();
      expect(motion.engine.state, BloubState.wink);
      c.rest('composer');
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
      // On the way the flying face draws the same engine, still winking.
      expect(c.motions.active, same(motion));
      expect(motion.engine.state, BloubState.wink);
      await tester.pump(const Duration(milliseconds: 700));
      expect(find.byType(FittedBox), findsNothing);
      expect(c.motions.active, same(motion));
      // The reaction ended in its own time, back to what the place shows.
      for (var i = 0; i < 90; i++) {
        await tester.pump(const Duration(milliseconds: 33));
      }
      expect(motion.engine.state, BloubState.write);
    });

    test('the hop takes 0.34–0.7 s by distance', () {
      expect(
        GlassCompanionLayer.hopDuration(0),
        const Duration(milliseconds: 340),
      );
      expect(
        GlassCompanionLayer.hopDuration(260),
        const Duration(milliseconds: 540),
      );
      expect(
        GlassCompanionLayer.hopDuration(2000),
        const Duration(milliseconds: 700),
      );
    });

    testWidgets('without a layer it draws its face', (tester) async {
      await tester.pumpWidget(
        const Directionality(
          textDirection: TextDirection.ltr,
          child: Center(
            child: GlassAnchor(id: 'me', size: 26, child: Text('M')),
          ),
        ),
      );
      expect(find.text('M'), findsOneWidget);
      expect(tester.getSize(find.byType(GlassAnchor)), const Size.square(26));
    });
  });

  testWidgets("the name pill rises into the avatar's place when lifted", (
    tester,
  ) async {
    Future<double> pillTop(bool lifted) async {
      await tester.pumpWidget(
        lnTestApp(
          child: Align(
            alignment: Alignment.topCenter,
            child: TitleCapsule(
              avatar: const SizedBox(),
              title: 'Atlas',
              lifted: lifted,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      return tester.getTopLeft(find.byType(AnimatedPositioned)).dy;
    }

    final down = await pillTop(false);
    final up = await pillTop(true);
    expect(down - up, TitleCapsule.liftBy);
  });
}
