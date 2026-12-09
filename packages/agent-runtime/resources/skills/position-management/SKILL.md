---
name: position-management
description: Use when managing open positions, manual ones included, to close, reduce or protect them while keeping the user's own changes (إدارة المراكز المفتوحة)
---

# Position Management

## Steps

1. Read fresh positions and account state. Use the exact broker ticket, symbol and
   volume; do not assume the position was opened by Lonora.
2. Recover the objective and the user's latest changes. Do not restore old
   protections or volume after the user changed them by hand.
3. Derive a valid partial or full close or protection edit from the actual
   instrument constraints. Choose protection and exit changes from fresh analysis,
   keeping parameters the user set explicitly.
4. Send the change as trade-management describes. Every order passes Lonora's
   approval check and the user's trading limits; you do not decide those.
5. Re-read if a position changes or disappears. Never resend an order because its
   response was lost.

## Output

- The verified remaining volume and protection change, from actual broker evidence only.
- A partial close reported as partial.
