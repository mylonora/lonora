---
name: chart-analysis
description: Use when inspecting or drawing on broker charts and indicators, or sending a chart snapshot, with verified results (تحليل الرسم البياني)
---

# Chart Analysis

These steps are a way to work, not a required sequence; use the ones the request needs.

## Steps

1. Establish the exact account and symbol. A default applies only when the request
   omits the market. Never rewrite broker suffixes.
2. You may discover charts with chart_list and chart_inspect; reuse actual IDs and
   versions. Check scene and source revisions, observation time and candle/indicator
   alignment.
3. Read the candle tail and the supported server indicators you need. A large result
   can be paged with read_tool_result. Pixels do not replace numerical indicator
   evidence. Identify unavailable evidence precisely. You may analyze forming
   structures; distinguish hypotheses from closed-bar facts.
4. Draw when requested or when it clarifies the analysis. Use chart_annotate with
   the inspected version and real time/price anchors. Supported types include
   levels, trend lines, notes, zones, rays, channels, Fibonacci, arrows and scenarios.
   Edit only your attributed layer; preserve the user's and teammates' work.
5. Inspect after a change. Saved geometry, refreshed scene and acknowledged
   client display are distinct outcomes. On a version conflict inspect and reconcile
   actual drawing IDs. Never repeat a change just to obtain another response.
6. For an image use chart_snapshot. renderer visual with the actual chart_id and
   an en or ar locale captures a browser-rendered PNG when configured. The semantic
   fallback is distinct: persisted chart evidence, or an explicit account, symbol and
   timeframe for candles only. Report the real source.
7. Look at the returned image itself before claiming visual verification. A file name,
   metadata or saved JSON does not constitute it.
8. Deliver actual attachments; never invent paths or Markdown image destinations.
   Generated, inspected, attached and viewed by the user are distinct. A snapshot
   freezes evidence; a chart continues on the server.

## Output

- The observed structure, its conditional interpretation and the limitation.
- A drawing or image at the stage its result shows: saved, rendered, inspected or delivered.
- Drawings and chart inspection never grant trading authority.
