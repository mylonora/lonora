---
name: market-watch
description: Use when a market condition should wake you later, to save it as a watch that checks without the model and resumes analysis when it fires (مراقبة السوق)
---

# Market Watch

## Steps

1. Recover the objective and the exact market; read schedule_list before
   creating a routine that may already watch it.
2. Derive a meaningful condition from current evidence or the user's own
   threshold. Save it with schedule_create and a watch of kind market: the
   market object holds the account, symbol, condition and level; the prompt says
   what to do when it fires. Never invent a threshold just to fill a field.
3. A firing starts a run, never an order by itself. Read fresh market, account,
   positions and the objective before deciding the next step.
4. For a requested time or interval, schedule_create takes cron, every or runAt
   instead of a watch. Change or stop a watch with schedule_update or
   schedule_cancel. Memory is not a schedule.
5. Do not promise uninterrupted monitoring. On a firing with nothing new, end
   with an empty reply.

## Output

- After schedule_create succeeds, the saved condition and its level or time,
  briefly; before that result, nothing is watching.
- A watch grants nothing: every order still passes Lonora's approval check and
  the user's trading limits.
