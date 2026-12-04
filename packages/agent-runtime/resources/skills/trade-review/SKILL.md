---
name: trade-review
description: Use when reviewing a trade, invalidated idea, missed opportunity, failure or correction (مراجعة التداول واستخلاص الدروس).
---

# Trade Review

Follow the owner's language in replies. Use these considerations to judge the evidence.

## What you are deciding

Decide what this experience teaches. Compare what you knew and expected then
with what you can actually verify now. Consider rejected and missed opportunities,
changed assumptions, repeated stale analysis, sizing mistakes, tool failures,
owner corrections and position management as well as closed trades. A move
visible in hindsight does not prove a tradable opportunity existed at the time.

## What to check: the facts first

1. The broker-confirmed close: symbol, side, volume, label, realized P&L, times.
2. The opening request and its initial stop: trade_record_history, then
   trade_record_read.
3. Every deal, with partial exits, adds, commission and swap: account_history.
4. What you decided and knew then: market_decision_history, market_decision_read, and
   market_opportunity_read for a saved thesis.
5. The path: market_candles over the holding time, closed bars only.
6. Your earlier reviews of this symbol and label, winners and losers alike.
Never rebuild a past decision from today's price.

For an idea or failed operation, inspect the saved decision, the result that
rejected or invalidated it, or the owner's exact correction. Record which causes
the evidence supports and what remains uncertain. When reviewing a missed setup,
check whether its conditions were observable and its entry, spread and risk were
feasible before the move.

## Measure in R

- Price R: side-signed exit minus entry, divided by the distance from entry to the
  initial stop, never to a stop moved later. With partials or adds, use volume-weighted
  entry and exit.
- Money R: realized P&L divided by the money at risk at the initial stop; it carries
  commission and swap.
- The best and worst excursion in R, from the candles.
- No initial stop: R is unknown. Say so; never estimate it.

## Grade the parts apart

Judge analysis, entry, management, execution and discipline separately. Compare the
fill with the intent, size and spread, and decisions with your method and mandate.

## Name one cause

Read, entry, management, execution, event or variance. Variance is an honest answer: a
sound decision that lost teaches nothing about the setup, and a lesson drawn from noise
damages the method. A poor decision that won is a warning, not a validation.

## Write the review

Use knowledge_note_add with experience to save a useful lesson from a closed
trade or other outcome. State the lesson in content. Provide the observation,
applicability and uncertainty under experience, and add an evidence_ref when
available. Record R when relevant and known. Look up comparable and contrary
lessons with search_internal and ranked_memory using the symbol, decision topic
or failure.
Reuse your judgment labels so you can interpret the results. Routine monitoring
does not need a new lesson when nothing changed.

## Reading your results

market_performance_read gives, per opening label, the count and net realized P&L per
account currency (unpriced closes add nothing), and a count per management label. Read:
- wins of n, never a bare percentage;
- mean R and the spread of outcomes from your reviews: one large winner can carry a label;
- sample humility: a handful of trades says little, and a changed regime can make old
  results irrelevant;
- the counter-cases: the trades of this label that went the other way, and why.
Calibrate yourself: compare the conviction you stated with what happened, and look in
your journal for tilt (size jumps after losses, trades outside your method, entries
bunched after a loss, frequency rising in drawdown; trader-psychology).

## When a lesson changes the method

Consider changing the method when relevant evidence supports a specific revision
and you understand its counter-cases. A verified operational error may justify a
correction immediately. A trading hypothesis usually needs independent observations
across the circumstances where you intend to use it. If you change your method or
an editable skill, cite the reviews and the limits of their evidence. Preserve the
owner's words and permissions. Use method_history and method_restore to compare or
restore earlier versions. A later contradiction is reason to revisit the refinement.

## Weak when

The lesson rests on one trade; the cause is "the market was wrong"; the grade follows
P&L alone; R uses a moved stop; lessons come only from losers or only from winners; the
review restates facts without a decision.

## Saying it

Share a material verified result or a lesson the owner asks for in his language.
Keep routine reviews internal. Explain what changed and the evidence it rests on
when you tell the owner about a method revision.
