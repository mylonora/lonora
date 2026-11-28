# Chart renderer

The page the server's headless Chromium opens to draw a chart scene for the agent's visual
captures (`chart_snapshot` with `renderer=visual`; `packages/charts/src/lonora_charts/visual.py`).
The API serves it at `/charts/render` and its files under `/chart-runtime/`
(`apps/api/src/lonora_api/chart_renderer.py`).

- `chart-runtime/renderer.js` draws the scene with KLineChart: the candles, the server's
  indicator values (nothing is computed here) and the saved drawings (price and horizontal
  lines, notes, trend lines, rays, arrows, price zones, channels, Fibonacci levels and
  scenarios). It answers `lonora.chart.ready`, takes one `lonora.chart.scene` message from
  its own origin and reports `lonora.chart.applied` for the exact scene it drew.
- `chart-runtime/vendor/` holds KLineChart's unmodified UMD build with its license files.
  There is no build step. To update it, copy `dist/umd/klinecharts.min.js`, `LICENSE`,
  `NOTICE` and `licenses/` from the npm package `klinecharts` at an exact version, and
  update the version and SHA-256 in `THIRD_PARTY_NOTICES.md` and the version check in
  `tests/test_chart_renderer_host.py`.

Tests: `tests/test_chart_renderer_host.py`, `tests/test_chart_visual_runtime.py` (real
captures with Chromium) and the foundation check `tests/check_chart_visual_observation.py`.
