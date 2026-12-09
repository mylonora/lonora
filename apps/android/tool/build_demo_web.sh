#!/usr/bin/env bash
# Builds the web demo (lib/main_demo.dart: the real app on an in-memory world, no server) into
# build/web, ready to publish as a page that loads nothing but its own files:
#   - CanvasKit bundled (no CDN), no service worker, no source maps;
#   - the fonts the engine would download (Roboto, and Arabic when it meets Arabic text) copied
#     from the Flutter SDK into fonts/, where web/flutter_bootstrap.js points the engine;
#   - what the loader never fetches removed (the skwasm and web-paragraph renderers).
#
# Usage: tool/build_demo_web.sh   (from apps/android or anywhere; Flutter 3.47.9 on PATH)
set -euo pipefail

cd "$(dirname "$0")/.."
flutter build web -t lib/main_demo.dart --release --no-web-resources-cdn --csp

out=build/web
root="$(cd "$(dirname "$(command -v flutter)")/.." && pwd)"
engine="$root/bin/cache/flutter_web_sdk/lib/_engine/engine"

# The engine's own font paths, read from this SDK so they match its fallback table.
roboto="$(grep -o "roboto/v[0-9]*/[A-Za-z0-9_-]*\.woff2" "$engine/canvaskit/fonts.dart")"
arabic="$(grep -A1 "'Noto Sans Arabic'" "$engine/font_fallback_data.dart" |
  grep -o "notosansarabic/[^']*")"
install -D -m 644 "$root/bin/cache/artifacts/material_fonts/Roboto-Regular.ttf" \
  "$out/fonts/$roboto"
install -D -m 644 \
  "$root/engine/src/flutter/txt/third_party/fonts/NotoNaskhArabic-Regular.ttf" \
  "$out/fonts/$arabic"

rm -rf "$out"/canvaskit/skwasm* "$out/canvaskit/webparagraph" \
  "$out/flutter_service_worker.js" "$out/.last_build_id"

echo "build/web: $(find "$out" -type f | wc -l) files, $(du -sh "$out" | cut -f1)"
