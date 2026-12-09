# Design Document — AI-037-PS-026

**Problem Statement:** PS-026 · Co-Brand Card Loyalty Points with Tiers, Expiry and Partner Redemption  
**Domain:** BFSI — Cards / Loyalty · **Language:** Python 3.10+  
**Team ID:** AI-037 · **Section:** 6BTCSAIML A

---

## 1. Team & Module Ownership

| Member | Register No. | Email | Owned Modules & Files | Owned Business Rules |
| --- | --- | --- | --- | --- |
| **Priyavarseinee Anthiyur Somasundaram** | 2462127 | `priyavarseinee.anthiyur@btech.christuniversity.in` | Merchant-Category Mapping & CSV Loaders (`src/loyalty/services/merchants.py`), Statement & Tier-History Reporting (`src/loyalty/statements/formatter.py`, `src/loyalty/services/monthly.py`), Expiry/Clawback/Dispute/Transfer Hardening (`src/loyalty/services/operations.py`, `tiers.py`, `transactions.py`), Batch CLI & Streamlit Dispute View (`src/loyalty/commands/cli.py`, `app.py`), Rule-ID & Edge-Case Verification Suites (`tests/test_business_rules_register.py`, `tests/test_edge_cases_matrix.py`, `tests/test_sample_dataset.py`), Sample 40-Month Dataset (`data/`), System Design & Decision Log (`docs/`) | `BR-06`, `BR-09`, `BR-10`, `BR-11`, `BR-12` + Edge-Case Verification (`EC-01`–`EC-08`) |
| **R Jerphin** | 2462130 | `r.jerphin@btech.christuniversity.in` | Domain Models & Enums (`src/loyalty/models/`), Pure Points/Date/Spend Rules (`src/loyalty/rules/`), Append-Only Lot Ledger & FIFO Engine (`src/loyalty/ledger/ledger.py`), Member Registry, Core Spend/Cap/Milestone & Rolling Tier Evaluation (`src/loyalty/services/members.py`, `transactions.py`, `tiers.py`), Streamlit Workspace Foundation (`app.py`, `src/loyalty/web_state.py`), Core Unit Tests (`tests/test_models.py`, `test_points_calculator.py`, `test_ledger.py`, `test_services.py`, `test_part2.py`) | `BR-01`, `BR-02`, `BR-03`, `BR-04`, `BR-05`, `BR-07`, `BR-08` |

---

## 2. Glossary of Domain Terms

| Term | Definition |
| --- | --- |
| **Member** | A registered co-brand credit cardholder tracked with join date, card variant, partner ID, card-year start date, current tier, and tier history. |
| **Co-Brand Programme** | A joint loyalty ledger shared between an issuing bank and an airline/retail partner (`programme_id`). |
| **Merchant Category** | Classification bucket governing base/accelerated earn (`BASE`, `PARTNER`, `ONLINE`) or zero-earn exclusions (`FUEL`, `RENT`, `WALLET_LOAD`, `EMI_CONVERSION`, `GOVERNMENT`). |
| **Partner Flag** | Boolean merchant/transaction indicator (`is_partner`) elevating eligible spend to the `PARTNER` rate (5 pts / ₹100) while respecting excluded categories. |
| **Base Earn** | Uncapped 1 point per completed ₹100 spent (multiplied by member tier and floored per transaction). |
| **Accelerated Earn** | Incremental category points above base earn (`total_points - base_points`), subject to the 10,000-point monthly cap per member. |
| **Tier & Multiplier** | Membership level evaluated monthly on trailing 12-month net spend: `SILVER` (1.0×), `GOLD` (1.25×, ≥ ₹2.5L), `PLATINUM` (1.5×, ≥ ₹6L). |
| **Card Year** | Rolling 12-month anniversary window anchored at `card_year_start_date`, governing spend milestones and the 20,000-point annual transfer cap. |
| **Milestone Bonus** | Card-year cumulative net-spend bonus: +2,000 pts at ₹1,00,000 and +5,000 pts at ₹3,00,000 (revocable within 30 days if unpaid/unspent). |
| **Point Lot (`PointLot`)** | Discrete accounting bucket created per earning/transfer event tracking `earned_points`, `remaining_points`, `frozen_points`, `settled`, and `expiry_date`. |
| **Append-Only Ledger** | Immutable audit log of `LedgerEntry` deltas recording every earn, redemption, refund adjustment, clawback debt, debt offset, freeze, transfer, fee, and expiry. |
| **Settlement** | Lifecycle transition occurring when the calendar month advances past `earned_date`; current-month lots are unsettled and ineligible for redemption or transfer. |
| **FIFO Consumption** | First-In-First-Out deduction ordering settled, unfrozen, unexpired lots by `(expiry_date, earned_date, lot_id)`. |
| **Clawback & Liability Debt** | Reversal of points on a refund within 90 days (or lost dispute) at historical spend tier; shortfalls create negative balance debt offset by future earnings first. |
| **Dispute Freeze** | Temporary lock on a contested purchase's point lot preventing both redemption and monthly batch expiry until resolved `FOR_MEMBER` or `AGAINST_MEMBER`. |
| **Monthly Batch Job** | Deterministic 1st-of-month pipeline executing strictly in `BR-12` order: **Tier Evaluation → Point Expiry → Statement Generation**. |

---

## 3. System Architecture

The engine enforces strict separation between domain models, pure calculation rules, stateful domain services, and thin CLI/UI adapters:

- `src/loyalty/models/` — Validated immutable/mutable domain entities (`Member`, `TierHistoryEntry`, `Transaction`, `ProcessedTransaction`, `PointLot`, `LedgerEntry`, `Enums`).
- `src/loyalty/rules/` — Pure deterministic functions (`calculate_earn`, `net_spend`, `add_months`, `card_year_start`) with zero I/O or system-clock reads.
- `src/loyalty/ledger/` — Append-only `Ledger` maintaining lot balances, FIFO redemption, freeze/unfreeze locks, batch expiry, and negative-balance clawback debt offsets.
- `src/loyalty/services/` — Coordinated workflows: `MemberRegistry`, `MerchantDirectory`, `TransactionProcessor`, `TierManager`, `RedemptionService`, `DisputeService`, `TransferService`, and `MonthlyJob`.
- `src/loyalty/statements/` — Deterministic statement report and chronological tier-history formatters (`format_statement_report`, `format_tier_history`, `format_batch_statements`).
- `src/loyalty/commands/` & `app.py` — File-driven / interactive CLI (`python main.py`) and optional Streamlit interface (`streamlit run app.py`).

---

## 4. Class Diagram

```mermaid
classDiagram
    class Member {
        +str member_id
        +date join_date
        +Tier initial_tier
        +Tier tier
        +str partner_membership_id
        +str card_variant
        +date card_year_start_date
        +str programme_id
        +int demotion_streak
        +list~TierHistoryEntry~ tier_history
    }

    class MerchantProfile {
        +str merchant_id
        +MerchantCategory category
        +bool is_partner
        +str name
        +effective_category() MerchantCategory
    }

    class Transaction {
        +str transaction_id
        +str member_id
        +date transaction_date
        +Decimal amount
        +MerchantCategory category
        +TransactionType transaction_type
        +str reference_transaction_id
    }

    class PointLot {
        +str lot_id
        +str member_id
        +str original_earning_transaction
        +int earned_points
        +int remaining_points
        +int frozen_points
        +date earned_date
        +date expiry_date
        +Tier tier_at_earning
        +bool settled
        +MerchantCategory source_category
    }

    class LedgerEntry {
        +str entry_id
        +str member_id
        +str lot_id
        +str transaction_id
        +date occurred_on
        +int points_delta
        +int frozen_delta
        +LedgerEntryType entry_type
    }

    class Ledger {
        +dict~str,PointLot~ lots
        +list~LedgerEntry~ entries
        +record_earning(PointLot) LedgerEntry
        +redeem(member_id, points, tx_id, date) list~LedgerEntry~
        +expire(as_of, platinum_ids) list~LedgerEntry~
        +freeze(lot_id, points, tx_id, date) LedgerEntry
        +unfreeze(lot_id, points, tx_id, date) LedgerEntry
        +settle_due(as_of) list~str~
        +record_clawback_debt(member_id, pts, tx_id, date)
    }

    class TransactionProcessor {
        +int monthly_category_cap
        +process(Transaction) ProcessedTransaction
        +net_spend(member_id, start, end) Decimal
    }

    class TierManager {
        +evaluate(Member, date, transactions) Tier
    }

    class MonthlyJob {
        +run(month) list~Statement~
        +generate_statement(member_id, month) Statement
    }

    class Operations {
        <<service-group>>
        +RedemptionService.redeem()
        +DisputeService.dispute()
        +DisputeService.resolve()
        +TransferService.transfer()
    }

    Member "1" --> "*" Transaction : initiates
    Member "1" --> "*" PointLot : owns
    MerchantProfile "*" <-- "1" TransactionProcessor : resolves via MerchantDirectory
    Transaction "1" --> "0..1" PointLot : creates
    Ledger "1" *-- "*" PointLot : tracks
    Ledger "1" *-- "*" LedgerEntry : appends
    TransactionProcessor --> Ledger : posts earn & clawback
    TierManager --> Member : promotes / demotes
    TierManager --> Ledger : re-clocks Platinum lots
    Operations --> Ledger : FIFO redeem / freeze / transfer
    MonthlyJob --> TierManager : 1. evaluate tiers
    MonthlyJob --> Ledger : 2. expire lots
```

---

## 5. State Diagrams

### 5.1 Main Entity Lifecycle — `PointLot` State Diagram

```mermaid
stateDiagram-v2
    [*] --> Unsettled : Spend / Milestone Earn (current month)
    Unsettled --> DebtOffset : Existing negative clawback balance > 0
    Unsettled --> Frozen : Dispute opened on purchase
    Unsettled --> ClawedBack : Refund within 90d / Milestone revoked <=30d
    Unsettled --> Settled : Month boundary passed (settle_due)

    Settled --> Frozen : Dispute opened on purchase
    Frozen --> Settled : Resolved FOR_MEMBER (unfreeze)
    Frozen --> ClawedBack : Resolved AGAINST_MEMBER (historical clawback)

    Settled --> PartiallyConsumed : Partial FIFO Redemption / Transfer / Refund
    PartiallyConsumed --> RedeemedOrTransferred : Remaining points consumed via FIFO
    Settled --> RedeemedOrTransferred : Full FIFO Redemption / Transfer

    Settled --> PlatinumProtected : Member is PLATINUM at 1st-of-month expiry batch
    PlatinumProtected --> Settled : Demoted from PLATINUM (fresh 36-month clock reset)

    Settled --> Expired : 1st of month >= expiry_date (non-PLATINUM, unfrozen)
    PartiallyConsumed --> Expired : 1st of month >= expiry_date (non-PLATINUM, unfrozen)

    ClawedBack --> [*]
    RedeemedOrTransferred --> [*]
    Expired --> [*]
```

### 5.2 `Member` Tier State Diagram

```mermaid
stateDiagram-v2
    [*] --> SILVER : Registered as SILVER
    [*] --> GOLD : Registered as GOLD
    [*] --> PLATINUM : Registered as PLATINUM

    SILVER --> GOLD : 1st-of-month 12m net spend >= Rs 2.5L (immediate)
    SILVER --> PLATINUM : 1st-of-month 12m net spend >= Rs 6.0L (immediate)
    GOLD --> PLATINUM : 1st-of-month 12m net spend >= Rs 6.0L (immediate)

    GOLD --> GOLD : Spend < Rs 2.5L for 1 or 2 consecutive months (grace streak 1..2)
    GOLD --> SILVER : Spend < Rs 2.5L for 3rd consecutive month (demote)

    PLATINUM --> PLATINUM : Spend < Rs 6.0L for 1 or 2 consecutive months (grace streak 1..2)
    PLATINUM --> GOLD : 3rd consecutive month < Rs 6.0L (spend >= Rs 2.5L) + reset 36m lot clocks
    PLATINUM --> SILVER : 3rd consecutive month < Rs 2.5L + reset 36m lot clocks
```

---

## 6. Business-Rule Register (`BR-01` to `BR-12`)

| Rule ID | Rule Name | Specification Implemented | Primary Module | Owner | Automated Tests |
| --- | --- | --- | --- | --- | --- |
| **BR-01** | Base, Category & Excluded Earn | Base 1 pt/₹100 (floored per txn); Partner 5 pts/₹100; Online 2 pts/₹100; Fuel, Rent, Wallet Load, EMI Conversion, and Government earn 0 pts. Merchant map + partner flag supported. | `rules/points.py`, `services/merchants.py` | R Jerphin & Priyavarseinee | `test_br01_*`, `test_ec01_*`, `test_points_calculator.py` |
| **BR-02** | Tier Multipliers | `SILVER` 1.0×, `GOLD` 1.25×, `PLATINUM` 1.5× applied to base and category earn, floored to integer per transaction. | `rules/points.py` | R Jerphin | `test_br02_*`, `test_category_rates_and_tier_multiplier` |
| **BR-03** | Monthly Accelerated Cap | 10,000 pts/month cap on accelerated earn (`PARTNER` + `ONLINE` increment over base); base earn uncapped; evaluated in transaction order; refunds do not restore cap. | `services/transactions.py` | R Jerphin | `test_br03_*`, `test_ec02_*`, `test_services.py` |
| **BR-04** | Card-Year Milestones | +2,000 bonus pts at ₹1,00,000 and +5,000 bonus pts at ₹3,00,000 cumulative net spend in a card year; refunds revoke unpaid/unspent milestone if credited ≤ 30 days earlier, never after 30 days. | `services/transactions.py` | R Jerphin & Priyavarseinee | `test_br04_*`, `test_ec03_*`, `test_services.py` |
| **BR-05** | Rolling 12-Month Tier Evaluation | Evaluated on 1st of month over `[eval_date - 12m, eval_date)` net spend: ≥ ₹6L `PLATINUM`, ≥ ₹2.5L `GOLD`, else `SILVER`. Promotion immediate; demotion only after 3 consecutive monthly evaluations below current tier threshold. | `services/tiers.py`, `rules/spend.py` | R Jerphin | `test_br05_*`, `test_ec06_*`, `test_services.py` |
| **BR-06** | Lot-Based 36-Month Expiry & Platinum Clock | Lots expire 36 months after earning month in 1st-of-month batches. `PLATINUM` members' points do not expire while `PLATINUM`; on demotion, all remaining held lots receive a fresh 36-month clock from the demotion month. | `ledger/ledger.py`, `services/tiers.py` | Priyavarseinee | `test_br06_*`, `test_ec04_*`, `test_part2.py` |
| **BR-07** | Partner & Credit Redemption Rates | Airline Miles: 1 pt = 1 mile (min 1,000, multiples of 500, blocked if member age < 90 days); Voucher: 1 pt = ₹0.35 (min 2,000); Statement Credit: 1 pt = ₹0.25 (min 500). | `services/operations.py` | R Jerphin | `test_br07_*`, `test_ec05_*` |
| **BR-08** | FIFO & Settlement Eligibility | Redemptions consume oldest eligible points first `(expiry_date, earned_date, lot_id)` and never consume unsettled current-month, frozen, or expired points. | `ledger/ledger.py` | R Jerphin | `test_br08_*`, `test_ec05_*`, `test_ledger.py` |
| **BR-09** | Refund Clawback & Negative Balance | Refund within 90 days reverses original earned points recomputed at historical spend tier; insufficient balance creates negative clawback liability offset by future earnings first. | `services/transactions.py`, `ledger/ledger.py` | Priyavarseinee | `test_br09_*`, `test_ec08_*`, `test_part2.py` |
| **BR-10** | Transaction Disputes & Freezing | Disputed purchase freezes associated points (non-redeemable, non-expiring). `FOR_MEMBER` unfreezes; `AGAINST_MEMBER` claws back as historical-tier refund and adjusts net spend. | `services/operations.py`, `ledger/ledger.py` | Priyavarseinee | `test_br10_*`, `test_part2.py` |
| **BR-11** | Member-to-Member Transfers | Same-programme transfer up to 20,000 pts per sender card year; 2% fee rounded up (`ROUND_CEILING`) deducted from eligible sender lots; recipient lots retain original `expiry_date`. | `services/operations.py` | Priyavarseinee | `test_br11_*`, `test_ec07_*`, `test_part2.py` |
| **BR-12** | Transaction & Monthly Job Precedence | Per transaction: Category → Tier Multiplier → Monthly Cap → Milestone Check. Monthly job on 1st: Tier Evaluation → Point Expiry → Statement Generation. | `services/monthly.py`, `statements/formatter.py` | Priyavarseinee | `test_br12_*`, `test_sample_dataset.py` |

---

## 7. Mandatory Edge-Case Verification Matrix

| ID | Brief Edge Case | Expected & Verified System Behavior | Verification Test |
| --- | --- | --- | --- |
| **EC-01** | Spend of ₹99 and ₹100 | ₹99 floors to 0 units → 0 pts (no lot created); ₹100 floors to 1 unit → 1 base pt. | `test_ec01_spend_of_rs_99_and_rs_100` |
| **EC-02** | Accelerated earn reaching exactly 10,000 mid-transaction | Accelerated increment is clipped cleanly to hit 10,000 monthly total while full base points on the entire transaction still credit. | `test_ec02_accelerated_earn_reaching_exactly_10000_mid_transaction` |
| **EC-03** | Milestone credited 30 days before refund dropping spend < ₹1L | Day-30 refund revokes unpaid/unspent 2,000-pt milestone (even across month boundary); day-31 refund leaves milestone intact. | `test_ec03_milestone_credited_30_days_before_refund_including_cross_month` |
| **EC-04** | Member demoted from PLATINUM with 40-month-old points | Held 40-month-old lots (including pre-Platinum lots) do not expire during Platinum tenure and receive `demotion_month + 36 months` upon demotion. | `test_ec04_member_demoted_from_platinum_with_40_month_old_points` |
| **EC-05** | Redeem 1,000 miles with 600 settled + 500 current-month pts | Rejected with `InsufficientPointsError` because 500 current-month points remain unsettled. | `test_ec05_redemption_of_1000_miles_with_600_settled_and_500_current_month_points` |
| **EC-06** | Trailing spend ₹2,50,000 for 2 months then ₹2,49,999 | `GOLD` maintained on months 1–2 (`streak=0`); month 3 at ₹2,49,999 records `streak=1` (remains `GOLD` unless below threshold for 3 consecutive months). | `test_ec06_trailing_spend_250000_for_two_months_then_249999` |
| **EC-07** | Transfer of 20,001 points across a card-year boundary | Single-year 20,001 transfer fails (`TransferError`); 20,000 on last day of Card Year 1 + 1 pt on first day of Card Year 2 succeeds. | `test_ec07_transfer_of_20001_points_across_card_year_boundary` |
| **EC-08** | Refund on day 90 after spend | Day-90 refund (`(refund_date - spend_date).days == 90`) succeeds and reverses historical-tier points; day-91 refund raises `InvalidTransactionError`. | `test_ec08_refund_on_day_90_succeeds_and_day_91_is_rejected` |

---

## 8. External Design Review

Public loyalty-engine repositories were reviewed strictly for high-level architectural patterns:

- [Loyalty-Points-Engine](https://github.com/vaishnavikundur/Loyalty-Points-Engine) — idempotent event handling and compensating ledger entries.
- [loyalty-points](https://github.com/afrogers/loyalty-points) — exact decimal arithmetic, explicit timestamps, and FIFO lot consumption.
- [loyaltyflow](https://github.com/hdp01/loyaltyflow) — clean separation of models, domain operations, and automated tests.

No source code was copied; all domain models, rules, and tests are original implementations tailored to `PS-026`.
