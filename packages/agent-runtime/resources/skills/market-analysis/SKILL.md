---
name: market-analysis
description: Use when analyzing a market from fresh quotes, candles and contract facts, keeping facts, interpretation and scenarios apart (تحليل السوق)
---

# Market Analysis

## When to use

For analysis, an entry plan, market review or continuation after a meaningful
change. Read existing intent and constraints; do the requested reversible review.
These steps are a way to work, not a required sequence; use the ones the question
needs.

## Steps

1. Use the market the request or your instructions name; a default applies only
   when the request omits the market. You may read related symbols on the same
   account (for example a dollar index beside gold) as evidence, and account_read
   shows account-wide exposure. Find accounts with list_accounts and symbols with
   market_symbols. Use account_id internally; the actual broker, login and server
   describe the account publicly. A MetaApi UUID is not the account number.
2. market_snapshot gives a compact multi-timeframe view; market_instrument,
   market_quote and market_candles give exact bars and contract facts. Use
   market_sessions for session timing and broker hours, economic_calendar_read
   for scheduled events, and market_candles with save_to when analysis on your
   computer needs many bars. Preserve suffixes and exact broker case. Use actual
   timeframes such as 15m or 1h. Never invent a pair or silently choose an
   unconfigured default market.
3. Check timestamps and closed versus developing candles. Quote, history and
   chart failures are distinct; inspect the failed boundary before declaring
   the entire account unavailable. Never manufacture missing observations.
4. You may read the trading skills this decision needs (structure, planning, risk,
   the instrument's family) and chart-analysis when charts or server indicators
   help. Derive levels, entry, invalidation and proposed size from real evidence
   and the user's constraints.
   market_structure gives confirmed swing anchors and alternative trendlines. Its
   strict left/right windows reject equal extrema, and a pivot becomes known only
   after the confirming right bars close. Keep pivot time distinct from
   confirmation time; a live candle cannot confirm a swing. Compare the returned
   alternatives and closed-close breaks using the declared absolute-price
   tolerance. They are measured hypotheses, not entry signals. Their anchors can
   feed chart annotations; inspect the resulting scene before claiming a drawing
   is present. Never imply the analyzer checked broker sessions, every formation,
   or strategy profitability.
5. Build the requested plan, remembering the chosen side and any explicit loss
   ceiling. Choose buy, sell or a conditional entry from your analysis. A forming
   pattern can inform your judgment without being a confirmed observation.
   Optional numerical helpers never choose the trade or require a named pattern.
6. A conditional entry states direction, condition, invalidation and what to do
   when it fires. Save a market watch or a timed routine (schedule_create) before
   promising monitoring. On a firing read fresh evidence and choose again; neither
   a plan nor a firing sends an order by itself.
   Cross-market claims use market_relationship_record and market_relationship_read
   over aligned closed bars and a baseline; association is not causation or a
   standalone entry rule.

## Output

- The finding, evidence time, decisive uncertainty and one useful next action.
- An unconfirmed entry with the condition that would confirm it.
- ask_user only for a decision that is genuinely the user's, with suitable
  choices; no resource IDs or narrated internal operations.
- Missing or stale evidence reported as unavailable, with a real recovery or review.
- Abstention only as a justified decision, never as a default or a prescribed quota.
- No invented prices, monitoring or returns.
