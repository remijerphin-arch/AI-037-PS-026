# 5-Minute Demo Script & Viva Preparation Guide (`AI-037-PS-026`)

## Part 1 — Recording Your 5-Minute Demo Video

The brief requires: **"5-minute screen-recorded demo video showing the main flow and two edge cases"**.  
Everything is pre-scripted for you in `data/demo_5min_commands.txt`!

### Quick Recording Flow (PowerShell in Project Root)

1. **0:00 – 0:40 | Project Overview & Automated Tests**
   - Show the repo structure (`src/loyalty/`, `data/`, `docs/`, `tests/`).
   - Run the full 71-test suite in one command:
     ```powershell
     python -m pytest -q
     ```
2. **0:40 – 3:15 | Main Flow + 2 Mandatory Edge Cases via Command File**
   - Open `data/demo_5min_commands.txt` briefly on screen and run:
     ```powershell
     python main.py --input data/demo_5min_commands.txt
     ```
   - Point out on screen:
     - **Main Flow:** `DEMO-01` registers as `SILVER`, spends at mapped partner merchant `MER-SKYAIR` (5 pts/₹100 + ₹1L milestone bonus of 2,000 pts) and `ONLINE`, promotes to `GOLD` on `2025-02-01` (`tier_history`), redeems 1,500 `AIRLINE_MILES` after 90 days, transfers 1,010 points to `DEMO-02` (with 2% ceiling fee = 21 pts), and prints the formatted monthly statement (`statement_report`).
     - **Edge Case 1 (`BR-07` / `EC-05`):** Early miles redemption on `2025-02-10` is cleanly rejected (`error: members must be at least 90 days old to redeem miles`).
     - **Edge Case 2 (`BR-09` / `EC-08`):** `DEMO-CLAW` earns 500 pts, redeems all 500 pts in February, then receives a full refund within 90 days (`2025-03-31`) — balance drops to `-500` (`CLAWBACK_DEBT`), and a subsequent ₹20,000 spend (+200 pts) automatically offsets debt first so balance becomes `-300`!
3. **3:15 – 4:15 | 40-Month (471-Command) Full Batch Run**
   - Run the 15-member, 16-merchant, 40-month simulation:
     ```powershell
     python main.py --members data/members.csv --merchants data/merchant_map.csv --input data/commands_40m.txt --output result.txt
     ```
4. **4:15 – 5:00 | Optional Visual Walkthrough / Design Doc**
   - Briefly show `docs/AI-037-PS-026_Design_Document.pdf` (Class Diagram, State Diagram, `BR-01`–`BR-12` Register) or `streamlit run app.py`.

---

## Part 2 — Mandatory Viva Questions Highlighted in the Brief

The assignment brief explicitly notes:
> *"In viva the student must explain lot-based expiry with tier-dependent clocks and the clawback recomputation at historical tier."*

### 1. How does lot-based expiry with tier-dependent clocks work (`BR-06` / `EC-04`)?
- Every earning transaction creates a `PointLot` in `Ledger.lots` with `expiry_date = add_months(earned_date.replace(day=1), 36)` (1st of the month, 36 months after earning month).
- On the 1st of each month, `MonthlyJob.run(month)` runs **Tier Evaluation BEFORE Expiry** (`BR-12`).
- `Ledger.expire(month, platinum_member_ids)` skips any lot belonging to a member currently in `platinum_member_ids` (and skips `frozen_points` under active dispute).
- When `TierManager.evaluate()` demotes a member **out of `PLATINUM`** (after 3 consecutive monthly evaluations below ₹6,00,000), it iterates over **all remaining held lots** (`lot.remaining_points > 0`) for that member and resets `lot.expiry_date = add_months(evaluation_date, 36)` — giving even 40-month-old pre-Platinum lots a fresh 36-month clock from the demotion month!

### 2. How does refund clawback recomputation at historical tier work (`BR-09`)?
- When a purchase is processed, `ProcessedTransaction` records `tier_used` and `awarded_points` at the moment of spend (e.g., 150 points on ₹10,000 at `PLATINUM` 1.5×).
- When a refund arrives within `0 <= (refund_date - spend_date).days <= 90`, `TransactionProcessor._reverse_purchase_points()` computes cumulative points to reverse proportionally from `state.result.awarded_points * state.refunded_amount / original.amount` (floored), **not** the member's current tier.
- It first deducts available remaining points from the original earning lot (`REFUND_ADJUSTMENT`). If those points were already redeemed/transferred/expired, the shortfall is recorded via `Ledger.record_clawback_debt()` (`CLAWBACK_DEBT`), making `total_balance` negative.
- Whenever new points are earned later, `Ledger.record_earning()` checks `self._debt[member_id]` and immediately posts a `DEBT_OFFSET` entry reducing the new lot's `remaining_points` before any points can be redeemed.

---

## Part 3 — Live Code Modification Cheat-Sheet (Priyavarseinee's Owned Modules)

During the 15-minute viva, the panel will ask you to **modify one rule live** and run `python -m pytest -q`:

1. **Change Transfer Fee from 2% to 3% (or Annual Cap from 20,000 to 25,000):**
   - File: `src/loyalty/services/operations.py` → `TransferService.transfer()` (lines 166–170): change `20000` or `Decimal("0.02")`.
2. **Change Expiry Window from 36 Months to 24 Months:**
   - Files: `src/loyalty/services/transactions.py` (lines 78 & 186) and `src/loyalty/services/tiers.py` (line 66): change `36` to `24`.
3. **Add a New Merchant Category Rate or Partner Multiplier Override:**
   - File: `src/loyalty/services/merchants.py` → `MerchantProfile.effective_category` or `MerchantDirectory.resolve_category()`.
4. **Add a New Field (e.g., Net Points Change) to the Monthly Statement Report:**
   - File: `src/loyalty/statements/formatter.py` → `format_statement_report()`.
