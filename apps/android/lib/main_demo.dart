// The web demo's entry (tool/build_demo_web.sh): the real app on an in-memory world. The
// release app's entry is main.dart, which never imports lib/demo.
import 'package:flutter/widgets.dart';
import 'package:flutter_web_plugins/url_strategy.dart';

import 'app/app.dart';
import 'demo/demo.dart';

Future<void> main() async {
  // The page hosting the demo passes nothing through its URL: routes stay inside the app.
  setUrlStrategy(null);
  WidgetsFlutterBinding.ensureInitialized();
  final (store, _) = await bootDemo();
  runApp(LonoraApp(store: store));
}
