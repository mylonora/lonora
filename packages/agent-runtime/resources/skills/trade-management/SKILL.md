---
name: trade-management
description: Use when sending, changing or closing a broker order, to check the contract and price, keep its identity and verify the result (تنفيذ الأوامر والتحقق منها)
---

# Trade Management

## Steps

1. Recover the objective and the user's explicit parameters. Use the account in
   play or find it with list_accounts. Read account_read for the actual broker,
   login and server; saved configuration alone is not connectivity. Its
   unresolved_operations are orders still being reconciled: never send them again.
2. Inspect minimum, maximum and step volume, tick size, stops and fresh bid/ask.
   Read broker positions and orders, including manual tickets. Derive a proposal
   from evidence and the user's own constraints when asked to plan. Before
   choosing, you may read the trading skills this decision needs (structure,
   planning, risk, the instrument's family) with skill_read.
   For a money budget and an explicit stop, market_position_size with calculate
   size gives the volume in the exact account currency; do not convert cent-account
   units or invent tick economics. Its estimated loss excludes gaps, slippage,
   fees, carry and margin checks. Recheck the actual proposal after price movement.
   Choose direction, lot size, stops and targets yourself; do not ask for routine
   parameters. If a decision only the user can make blocks you, ask with ask_user;
   never ask for generic consent.
3. buy and sell are immediate entries. Pending orders use buy_limit, sell_limit,
   buy_stop or sell_stop with a valid explicit price on the correct quote side.
   Never substitute an immediate trade for a pending request.
4. Use trade_execute or trade_close_positions for the exact request and the current
   tickets. Every order passes Lonora's approval check and the user's trading
   limits, which you do not decide; the result says whether it was sent, held for
   the user or refused.
5. Preserve manual intervention. A changed proposal is a new request. A refusal is
   an answer, not something to work around.
6. Inspect the broker receipt and its independent verification. Distinguish not
   sent, rejected, accepted, placed, filled, partially closed and unverified.
   Never claim completion from an acknowledgment alone.
7. When the outcome is unknown, read it with trade_record_read or account_read
   before anything else. Never change the operation identity or send another order
   simply to retrieve a missing response.

## Management and historical questions

Preserve unchanged protection fields. Use actual position and order IDs. For a past
trade use trade_record_history then trade_record_read; today's quote is not
historical evidence. Missing evidence remains unknown.

## Output

- The independently verified outcome, real ticket and price/volume when known.
- A failure in plain words, with what did not happen, without internal IDs or
  diagnostic plumbing.
- No profit the account does not show.
