// A chart snapshot for the demo's image files, drawn and encoded here: plain Dart, no codec, so
// it runs on the web and in tests alike (an uncompressed PNG).
import 'dart:math' as math;
import 'dart:typed_data';

/// A [w]×[h] candle chart: [seed] varies the series, [dark] the background.
Uint8List chartPng({
  int w = 360,
  int h = 220,
  int seed = 1,
  bool dark = false,
}) {
  final px = Uint8List(w * h * 3);
  void fill(int x0, int y0, int x1, int y1, List<int> rgb) {
    for (var y = math.max(0, y0); y < math.min(h, y1); y++) {
      for (var x = math.max(0, x0); x < math.min(w, x1); x++) {
        final i = (y * w + x) * 3;
        px[i] = rgb[0];
        px[i + 1] = rgb[1];
        px[i + 2] = rgb[2];
      }
    }
  }

  fill(0, 0, w, h, dark ? const [24, 26, 33] : const [247, 248, 251]);
  for (var y = h ~/ 5; y < h; y += h ~/ 5) {
    fill(0, y, w, y + 1, dark ? const [44, 47, 58] : const [228, 231, 238]);
  }
  final count = (w - 20) ~/ 12;
  var price = 0.5;
  final rnd = math.Random(seed);
  for (var i = 0; i < count; i++) {
    final open = price;
    price +=
        math.sin((i + seed) / 3) * 0.03 +
        0.006 +
        (rnd.nextDouble() - 0.5) * 0.03;
    final close = price;
    final top = math.max(open, close) + rnd.nextDouble() * 0.025;
    final bottom = math.min(open, close) - rnd.nextDouble() * 0.025;
    int y(double v) => (h - 16 - (v - 0.3) / 0.9 * (h - 32)).round();
    final x = 12 + i * 12;
    final up = close >= open;
    final color = up ? const [34, 179, 158] : const [240, 98, 88];
    fill(x + 3, y(top), x + 4, y(bottom), color);
    fill(
      x,
      y(math.max(open, close)),
      x + 7,
      y(math.min(open, close)) + 1,
      color,
    );
  }
  return _png(w, h, px);
}

Uint8List _png(int w, int h, Uint8List rgb) {
  final rows = BytesBuilder();
  for (var y = 0; y < h; y++) {
    rows.addByte(0);
    rows.add(Uint8List.sublistView(rgb, y * w * 3, (y + 1) * w * 3));
  }
  final raw = rows.takeBytes();
  final z = BytesBuilder()..add(const [0x78, 0x01]);
  for (var at = 0; at < raw.length; at += 0xFFFF) {
    final n = math.min(0xFFFF, raw.length - at);
    z
      ..addByte(at + n == raw.length ? 1 : 0)
      ..add([n & 0xFF, n >> 8, ~n & 0xFF, (~n >> 8) & 0xFF])
      ..add(Uint8List.sublistView(raw, at, at + n));
  }
  var a = 1, b = 0;
  for (final v in raw) {
    a = (a + v) % 65521;
    b = (b + a) % 65521;
  }
  z.add(_u32((b << 16) | a));
  final header = ByteData(13)
    ..setUint32(0, w)
    ..setUint32(4, h)
    ..setUint8(8, 8)
    ..setUint8(9, 2);
  return (BytesBuilder()
        ..add(const [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])
        ..add(_chunk('IHDR', header.buffer.asUint8List()))
        ..add(_chunk('IDAT', z.takeBytes()))
        ..add(_chunk('IEND', Uint8List(0))))
      .takeBytes();
}

Uint8List _u32(int v) => (ByteData(4)..setUint32(0, v)).buffer.asUint8List();

Uint8List _chunk(String type, Uint8List data) {
  final body = Uint8List.fromList([...type.codeUnits, ...data]);
  var c = 0xFFFFFFFF;
  for (final byte in body) {
    c ^= byte;
    for (var k = 0; k < 8; k++) {
      c = (c & 1) != 0 ? 0xEDB88320 ^ (c >> 1) : c >> 1;
    }
  }
  return Uint8List.fromList([
    ..._u32(data.length),
    ...body,
    ..._u32(c ^ 0xFFFFFFFF),
  ]);
}
