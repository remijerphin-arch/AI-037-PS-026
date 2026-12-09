# AI-037-PS-026 — Co-Brand Card Loyalty Points Engine

**Problem Statement:** PS-026 · Co-Brand Card Loyalty Points with Tiers, Expiry and Partner Redemption  
**Domain:** BFSI — Cards / Loyalty · **Language:** Python 3.10+  
**Team ID:** AI-037 (Section: 6BTCSAIML A)

## Team & Module Ownership

| Member | Register No. | Owned Modules |
| --- | --- | --- |
| **Priyavarseinee Anthiyur Somasundaram** | 2462127 | Merchant-Category Mapping & CSV Ingestion (`services/merchants.py`), Statement & Tier-History Formatters (`statements/formatter.py`, `services/monthly.py`), Expiry/Clawback/Dispute/Transfer Hardening (`services/operations.py`, `tiers.py`, `transactions.py`), Batch CLI & Dispute UI (`commands/cli.py`, `app.py`), `BR-01`–`BR-12` & `EC-01`–`EC-08` Test Suites, 40-Month Sample Dataset (`data/`), Design Document PDF & Decision Log (`docs/`) |
| **R Jerphin** | 2462130 | Domain Models & Enums (`models/`), Pure Points/Spend/Date Rules (`rules/`), Append-Only Lot Ledger & FIFO Engine (`ledger/ledger.py`), Member Registry, Core Spend/Cap/Milestone & Rolling Tier Evaluation (`services/members.py`, `transactions.py`, `tiers.py`), Streamlit Workspace Foundation (`app.py`, `web_state.py`), Core Unit Tests |

---

## Overview

A deterministic, command-file-driven co-branded credit card loyalty ledger written in Python 3.10+. It implements all 12 assignment business rules (`BR-01` through `BR-12`) and all 8 mandatory edge cases (`EC-01` through `EC-08`):

- **Member & Merchant Management:** Register members with initial tier, partner ID, card variant, and card-year start; map merchants to categories (`BASE`, `PARTNER`, `ONLINE`, and zero-earn exclusions `FUEL`, `RENT`, `WALLET_LOAD`, `EMI_CONVERSION`, `GOVERNMENT`) with partner-flag overrides.
- **Points Accrual (`BR-01`–`BR-04`):** Exact `Decimal` spend handling, per-transaction flooring, tier multipliers (`SILVER` 1.0×, `GOLD` 1.25×, `PLATINUM` 1.5×), 10,000-point monthly accelerated cap, and ₹1L (+2,000) / ₹3L (+5,000) card-year milestones with 30-day unpaid revocation.
- **Tiers & Lot-Based Expiry (`BR-05`–`BR-06`):** 1st-of-month trailing 12-month net-spend evaluation with immediate promotion, 3-consecutive-month demotion grace period, 36-month batch lot expiry, `PLATINUM` expiry protection, and fresh 36-month clock reset upon `PLATINUM` demotion.
- **Redemptions, Refunds, Disputes & Transfers (`BR-07`–`BR-11`):** FIFO settled-lot consumption (blocking current-month unsettled points and <90-day miles redemptions), 90-day historical-tier refund clawbacks with negative-balance debt offset, dispute point freezing/resolution, and peer transfers (20,000/card-year limit, 2% ceiling fee, original expiry preserved).
- **Monthly Batch & Statements (`BR-12`):** Fixed `Tier Evaluation → Point Expiry → Statement Generation` pipeline outputting both deterministic JSON (`statement`) and formatted reports (`statement_report`, `tier_history`).

---

## Installation

From the repository root, install the package with test dependencies:

```powershell
python -m pip install -e ".[test]"
```

---

## Running the Program

### 1. Batch Command-File Execution (with Members & Merchant-Map CSVs)

Run the included 15-member, 16-merchant, 40-month (471-command) simulation:

```powershell
python main.py --members data/members.csv --merchants data/merchant_map.csv --input data/commands_40m.txt --output result.txt
```

### 2. 5-Minute Demo Walkthrough (Main Flow + 2 Mandatory Edge Cases)

```powershell
python main.py --input data/demo_5min_commands.txt
```

### 3. Interactive CLI

```powershell
python main.py
```

Type `help` to inspect supported commands:

```text
register <member_id> <join_date> <tier> <partner_id> <card_variant> <card_year_start>
merchant <merchant_id> <category> <is_partner:true|false> [name]
spend <transaction_id> <member_id> <amount> <category_or_merchant> <date> [partner_flag]
refund <transaction_id> <member_id> <amount> <purchase_id> <date>
redeem <member_id> <AIRLINE_MILES|VOUCHER|STATEMENT_CREDIT> <points> <redemption_id> <date>
dispute <dispute_id> <member_id> <purchase_id> <date>
resolve <dispute_id> <FOR_MEMBER|AGAINST_MEMBER> <date>
transfer <transfer_id> <sender_id> <recipient_id> <points> <date>
monthly <first_of_month>
statement <member_id> <first_of_month>
statement_report <member_id> <first_of_month>
tier_history <member_id>
```

### 4. Streamlit Web Interface (Optional Visual Explorer)

```powershell
streamlit run app.py
```

---

## Running the Test Suite

Execute the complete 71-test `pytest` suite with a single command:

```powershell
python -m pytest -q
```

---

## Project Documentation & Submission Deliverables

- **Design Document (PDF):** [`docs/AI-037-PS-026_Design_Document.pdf`](docs/AI-037-PS-026_Design_Document.pdf)
- **Design Document (Markdown + Mermaid Diagrams):** [`docs/design.md`](docs/design.md)
- **Decision Log (16 Architectural & Rule Choices):** [`docs/decision-log.md`](docs/decision-log.md)
- **5-Minute Demo & Viva Guide:** [`docs/viva-and-demo-guide.md`](docs/viva-and-demo-guide.md)
- **Sample Data & Golden Fixtures:** [`data/README.md`](data/README.md)
