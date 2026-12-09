# Design

## Architecture

The project separates domain data, pure rules, application services, and I/O:

- `models/` defines members, tiers, transactions, point lots, and ledger entries.
- `rules/` contains deterministic points, date, and spend calculations.
- `services/` coordinates member registration, transaction processing, refunds,
  milestones, and monthly tier evaluations.
- `ledger/` records every points balance change as an append-only entry while
  keeping one lot per earning event.
- `commands/` provides a thin standard-library interactive CLI.
- `services/monthly.py` executes the required tier, expiry, statement batch and
  produces deterministic statement data.
- `services/operations.py` contains redemption, dispute, and transfer workflows.

The current registry and ledger are in-memory. Service methods accept explicit
dates; there is no hidden system-clock dependency. The CLI accepts interactive
input or `--input` / `--output` command files.

## Processing Flow

Member registration validates identifiers and dates and records initial tier
history. A purchase is validated, calculated using the member's current tier,
limited by that calendar month's remaining accelerated-points cap, and recorded
as a point lot plus an earning ledger entry. Card-year spend is then evaluated
for milestones. A refund must reference a purchase by the same member; it
reduces that purchase's net spend, reverses the proportional unspent ordinary
points where possible, and may reverse a qualifying unpaid milestone.

Monthly tier evaluations are explicit operations and must run on the first day
of the month before transactions intended to use that month's tier. Each
processed transaction stores its tier in `ProcessedTransaction.tier_used`.

## Business Rules

- Base earn is one point per completed ₹100. Partner transactions earn five
  points per completed ₹100 total; online transactions earn two total.
- Partner and online acceleration is the total category earn less base earn.
  The tier multiplier applies before flooring; the integer base component is
  uncapped, and accelerated points consume the 10,000-point monthly cap in
  processing order. Refunds do not restore consumed cap.
- Fuel, rent, wallet loads, EMI conversions, and government payments earn zero
  points. All purchase categories count as spend for milestones and tiers.
- Milestones are ₹1 lakh for 2,000 points and ₹3 lakh for an additional 5,000.
  Spend is net of refunds and attributed to the purchase's card year. A milestone
  is awarded once per card year. Within 30 days, a refund can reverse it only
  while its lot is unsettled and completely available.
- Tier spend is net spend in the half-open trailing window `[date - 12 months,
  date)`. Promotions apply immediately at evaluation. Demotion to the tier
  implied by spend waits for three consecutive monthly evaluations below the
  current tier's threshold; skipped months restart the streak.
- Earned lots expire in first-of-month batches after 36 months. Platinum lots
  are held while the member is Platinum; demotion resets their 36-month clock.
  Frozen amounts are held out of both expiry and redemption.
- Redemptions and transfers consume settled, unexpired, unfrozen lots FIFO by
  expiry/earning date. Current-month lots are unsettled.
- Refunds within 90 days reverse original earned points; missing points become a
  clawback debt, so balances can be negative and later earnings offset it.
- The monthly job always evaluates tiers, expires points, then creates
  statements. Transfer fees are a separate ledger entry deducted from sender
  lots after the transferred points are allocated.

## External Design Review

The referenced public repositories were reviewed for high-level design ideas:

- [Loyalty-Points-Engine](https://github.com/vaishnavikundur/Loyalty-Points-Engine)
  highlights idempotent event handling and compensating ledger entries.
- [loyalty-points](https://github.com/afrogers/loyalty-points) documents exact
  decimal arithmetic, explicit timestamps, and FIFO lot consumption.
- [loyaltyflow](https://github.com/hdp01/loyaltyflow) illustrates separation of
  models, business operations, and tests.

These are architectural observations only. No source code was copied; the
assignment's rules control this implementation.
