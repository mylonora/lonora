---
name: market-watch
description: Persist event-driven market monitoring and resume analysis on meaningful changes without model calls per tick.
---

# Market Watch

## Steps

Keep the delegated objective in a continuous Task when the responsibility is ongoing.
Use the broker's exact account and symbol. Inspect watch_list before adding a watch.
Choose a meaningful condition from your analysis or the owner's request. When a
condition depends on a close, select candle-close evaluation for that timeframe.
A price touch and a forming candle are different observations.

A trigger brings evidence to your next review. Decide what to re-read, whether the
current plan still fits, and whether fresh opportunities deserve attention. Replace
obsolete monitoring as your plan changes. Save the current reasoning in task_review,
with relevant evidence and reasons to reassess.

Choose the next activation with task_wait based on the responsibility. Select one or
more relevant watches, broker recovery or a deliberate review time. An optional timed
review can back up a watch. The observer handles market updates between reviews.
Choose reply_to_owner only when the owner needs an update and use the accepted tool
result when confirming what was saved. Respect cancellations and health suspension.

## Output

- After watch_create succeeds, the saved condition and its level or time, briefly;
  before that result, nothing is watching.
- Monitoring grants no financial authority.
