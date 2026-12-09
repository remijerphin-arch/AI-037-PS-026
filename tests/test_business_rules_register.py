"""Comprehensive rule-by-rule verification mapped to BR-01 through BR-12."""

from datetime import date
from decimal import Decimal
import io

import pytest

from loyalty.commands.cli import CommandLineApp
from loyalty.exceptions import (
    DisputeError,
    DuplicateMerchantError,
    InsufficientPointsError,
    InvalidRedemptionError,
    MerchantNotFoundError,
    TransferError,
)
from loyalty.ledger.ledger import Ledger
from loyalty.models.enums import MerchantCategory, RedemptionType, Tier, TransactionType
from loyalty.models.member import Member
from loyalty.models.transaction import Transaction
from loyalty.services.members import MemberRegistry
from loyalty.services.merchants import MerchantDirectory, MerchantProfile, load_members_csv
from loyalty.services.monthly import MonthlyJob
from loyalty.services.operations import DisputeService, RedemptionService, TransferService
from loyalty.services.tiers import TierManager
from loyalty.services.transactions import TransactionProcessor
from loyalty.statements import format_batch_statements, format_statement_report, format_tier_history


def _setup(initial_tier: Tier = Tier.SILVER, join_dt: date = date(2024, 1, 1)):
    members = MemberRegistry()
    m1 = Member("M-01", join_dt, initial_tier, "AIR-01", "INFINIA", join_dt, "COBRAND")
    m2 = Member("M-02", join_dt, Tier.SILVER, "AIR-02", "CLASSIC", join_dt, "COBRAND")
    members.register(m1)
    members.register(m2)
    ledger = Ledger()
    processor = TransactionProcessor(members, ledger)
    tiers = TierManager(ledger)
    redemptions = RedemptionService(members, ledger)
    disputes = DisputeService(processor)
    transfers = TransferService(members, ledger)
    monthly = MonthlyJob(members, ledger, processor, tiers)
    return members, m1, m2, ledger, processor, tiers, redemptions, disputes, transfers, monthly


def test_br01_base_partner_online_and_excluded_merchant_map_resolution() -> None:
    """BR-01: Base 1/100, Partner 5/100, Online 2/100, excluded 0; merchant map & partner flag."""
    directory = MerchantDirectory()
    directory.register(MerchantProfile("MER-GROCERY", MerchantCategory.BASE, is_partner=False, name="SuperMart"))
    directory.register(MerchantProfile("MER-AIRLINE", MerchantCategory.BASE, is_partner=True, name="SkyAir"))
    directory.register(MerchantProfile("MER-ECOMM", MerchantCategory.ONLINE, is_partner=False, name="ShopNow"))
    directory.register(MerchantProfile("MER-FUEL", MerchantCategory.FUEL, is_partner=True, name="FuelCo"))

    assert directory.resolve_category("MER-GROCERY") is MerchantCategory.BASE
    assert directory.resolve_category("MER-AIRLINE") is MerchantCategory.PARTNER
    assert directory.resolve_category("MER-ECOMM") is MerchantCategory.ONLINE
    assert directory.resolve_category("MER-ECOMM", partner_flag=True) is MerchantCategory.PARTNER
    # Excluded categories remain zero-earn even if flagged as partner
    assert directory.resolve_category("MER-FUEL") is MerchantCategory.FUEL

    with pytest.raises(DuplicateMerchantError):
        directory.register(MerchantProfile("mer-grocery", MerchantCategory.BASE))
    with pytest.raises(MerchantNotFoundError):
        directory.get("MER-UNKNOWN")


def test_br02_tier_multipliers_floor_per_transaction() -> None:
    """BR-02: SILVER 1.0x, GOLD 1.25x, PLATINUM 1.5x rounded down per transaction."""
    for tier, expected in ((Tier.SILVER, 3), (Tier.GOLD, 3), (Tier.PLATINUM, 4)):
        # Rs 300 BASE -> 3 units * 1.0 = 3; * 1.25 = 3.75 -> 3; * 1.5 = 4.5 -> 4
        _, _, _, _, processor, *_ = _setup(initial_tier=tier)
        res = processor.process(Transaction("T-1", "M-01", date(2024, 1, 5), Decimal("300"), MerchantCategory.BASE))
        assert res.awarded_points == expected


def test_br03_monthly_accelerated_cap_in_transaction_order() -> None:
    """BR-03: 10,000 monthly cap applies to accelerated increment (partner + online); base uncapped."""
    _, _, _, _, processor, *_ = _setup(initial_tier=Tier.SILVER)
    # Rs 2,00,000 PARTNER -> 2,000 base + 8,000 accelerated (remaining cap = 2,000)
    r1 = processor.process(Transaction("T-1", "M-01", date(2024, 1, 10), Decimal("200000"), MerchantCategory.PARTNER))
    # Rs 3,00,000 ONLINE -> 3,000 base + 3,000 raw accelerated -> capped at 2,000
    r2 = processor.process(Transaction("T-2", "M-01", date(2024, 1, 15), Decimal("300000"), MerchantCategory.ONLINE))
    assert (r1.base_points, r1.accelerated_points) == (2000, 8000)
    assert (r2.base_points, r2.accelerated_points, r2.awarded_points) == (3000, 2000, 5000)


def test_br04_milestones_at_1_lakh_and_3_lakh_per_card_year() -> None:
    """BR-04: 2,000 bonus at Rs 1L and 5,000 more at Rs 3L cumulative card-year spend."""
    _, _, _, ledger, processor, *_ = _setup()
    processor.process(Transaction("T-1", "M-01", date(2024, 2, 1), Decimal("100000"), MerchantCategory.FUEL))
    # Excluded categories earn 0 ordinary points, yet count toward card-year spend milestones
    assert ledger.total_balance("M-01") == 2000
    processor.process(Transaction("T-2", "M-01", date(2024, 3, 1), Decimal("200000"), MerchantCategory.RENT))
    assert ledger.total_balance("M-01") == 7000


def test_br05_tier_evaluation_immediate_promotion_and_3_month_demotion() -> None:
    """BR-05: 1st-of-month trailing 12m spend >= 6L PLATINUM, >= 2.5L GOLD; 3 consecutive below demotes."""
    _, m1, _, _, processor, tiers, *_ = _setup(initial_tier=Tier.SILVER)
    processor.process(Transaction("T-1", "M-01", date(2024, 1, 15), Decimal("260000"), MerchantCategory.BASE))
    txs = lambda: [p.transaction for p in processor.transactions.values()]
    assert tiers.evaluate(m1, date(2024, 2, 1), txs()) is Tier.GOLD
    # After 12 months pass (Jan 2025 window is [2024-02-01, 2025-02-01)), spend drops to 0
    assert tiers.evaluate(m1, date(2025, 2, 1), txs()) is Tier.GOLD  # strike 1
    assert tiers.evaluate(m1, date(2025, 3, 1), txs()) is Tier.GOLD  # strike 2
    assert tiers.evaluate(m1, date(2025, 4, 1), txs()) is Tier.SILVER  # strike 3 -> demoted


def test_br06_lot_expiry_36_months_and_platinum_protection() -> None:
    """BR-06: Points expire 36 months after earning month on 1st; Platinum lots protected while Platinum."""
    _, m1, _, ledger, processor, _, _, _, _, monthly = _setup(initial_tier=Tier.SILVER, join_dt=date(2022, 1, 1))
    processor.process(Transaction("T-1", "M-01", date(2022, 1, 20), Decimal("10000"), MerchantCategory.BASE))
    monthly.run(date(2024, 12, 1))
    assert ledger.total_balance("M-01") == 100
    monthly.run(date(2025, 1, 1))  # 36 months after 2022-01-01 -> expires
    assert ledger.total_balance("M-01") == 0
    assert m1.tier is Tier.SILVER


def test_br07_redemption_rates_minimums_multiples_and_90_day_miles_lock() -> None:
    """BR-07: Miles 1:1 (min 1000, mult 500, >=90d member), Voucher 0.35 (min 2000), Credit 0.25 (min 500)."""
    _, _, _, _, processor, _, redemptions, *_ = _setup(join_dt=date(2024, 1, 1))
    processor.process(Transaction("T-1", "M-01", date(2024, 1, 5), Decimal("500000"), MerchantCategory.BASE))
    # Day 89 (< 90 days) -> miles blocked
    with pytest.raises(InvalidRedemptionError, match="90 days"):
        redemptions.redeem("M-01", RedemptionType.AIRLINE_MILES, 1000, "R-EARLY", date(2024, 3, 30))
    # Day 90 -> miles allowed
    miles = redemptions.redeem("M-01", RedemptionType.AIRLINE_MILES, 1500, "R-MILES", date(2024, 3, 31))
    voucher = redemptions.redeem("M-01", RedemptionType.VOUCHER, 2000, "R-VOUCH", date(2024, 3, 31))
    credit = redemptions.redeem("M-01", RedemptionType.STATEMENT_CREDIT, 500, "R-CRED", date(2024, 3, 31))
    assert miles.value == 1500
    assert voucher.value == Decimal("700.00")
    assert credit.value == Decimal("125.00")


def test_br08_fifo_consumption_and_current_month_unsettled_restriction() -> None:
    """BR-08: Oldest eligible points consumed first; current-month unsettled points excluded."""
    _, _, _, ledger, processor, _, redemptions, *_ = _setup()
    processor.process(Transaction("JAN", "M-01", date(2024, 1, 10), Decimal("40000"), MerchantCategory.BASE))
    processor.process(Transaction("FEB", "M-01", date(2024, 2, 10), Decimal("40000"), MerchantCategory.BASE))
    processor.process(Transaction("MAR", "M-01", date(2024, 3, 5), Decimal("40000"), MerchantCategory.BASE))
    # Redeeming 500 in March consumes 400 from JAN first, 100 from FEB, and 0 from unsettled MAR
    redemptions.redeem("M-01", RedemptionType.STATEMENT_CREDIT, 500, "R-FIFO", date(2024, 3, 10))
    assert ledger.lots["LOT-JAN"].remaining_points == 0
    assert ledger.lots["LOT-FEB"].remaining_points == 300
    assert ledger.lots["LOT-MAR"].remaining_points == 400


def test_br09_refund_clawback_uses_historical_tier_and_negative_balance_offset() -> None:
    """BR-09: Refund within 90d recomputes at historical tier; shortfall creates negative balance offset first."""
    _, m1, _, ledger, processor, tiers, redemptions, *_ = _setup(initial_tier=Tier.PLATINUM)
    # Earned 150 pts at PLATINUM (1.5x on Rs 10,000)
    processor.process(Transaction("SP-1", "M-01", date(2024, 1, 2), Decimal("10000"), MerchantCategory.BASE))
    # Force demotion across 3 evaluations? Easier: even if tier changes later, historical tier (150 pts) is clawed back
    tiers.evaluate(m1, date(2024, 2, 1), [])
    tiers.evaluate(m1, date(2024, 3, 1), [])
    tiers.evaluate(m1, date(2024, 4, 1), [])
    assert m1.tier is Tier.SILVER
    # Spend another 400 pts so member can redeem 500 statement credit, draining SP-1 completely
    processor.process(Transaction("SP-2", "M-01", date(2024, 2, 10), Decimal("40000"), MerchantCategory.BASE))
    redemptions.redeem("M-01", RedemptionType.STATEMENT_CREDIT, 500, "RED-1", date(2024, 3, 15))
    # Now balance is 50; refund SP-1 on 2024-04-01 (day 90 in leap year 2024!) -> reverses full 150 historical pts -> -100
    ref = processor.process(
        Transaction("RF-1", "M-01", date(2024, 4, 1), Decimal("10000"), transaction_type=TransactionType.REFUND, reference_transaction_id="SP-1")
    )
    assert ref.reversed_points == 150
    assert ledger.total_balance("M-01") == -100
    # Future earn of 60 pts offsets debt first -> balance becomes -40, lot has 0 usable remaining points
    processor.process(Transaction("SP-3", "M-01", date(2024, 4, 10), Decimal("6000"), MerchantCategory.BASE))
    assert ledger.total_balance("M-01") == -40
    assert ledger.debt("M-01") == 40


def test_br10_dispute_freezes_from_redemption_and_expiry_and_resolves_cleanly() -> None:
    """BR-10: Disputed points neither redeem nor expire; FOR_MEMBER unfreezes, AGAINST_MEMBER claws back."""
    _, _, _, ledger, processor, _, _, disputes, _, monthly = _setup(join_dt=date(2021, 1, 1))
    processor.process(Transaction("SP-OLD", "M-01", date(2021, 1, 10), Decimal("50000"), MerchantCategory.BASE))
    disputes.dispute("DSP-1", "M-01", "SP-OLD", date(2023, 12, 15))
    # 36 months pass on 2024-01-01, but frozen points do not expire
    monthly.run(date(2024, 1, 1))
    assert ledger.total_balance("M-01") == 500
    # Resolving AGAINST_MEMBER claws back 500 points and zeroes net spend
    reversed_pts = disputes.resolve("DSP-1", False, date(2024, 1, 5))
    assert reversed_pts == 500
    assert ledger.total_balance("M-01") == 0
    assert processor.net_spend("M-01", date(2021, 1, 1), date(2022, 1, 1)) == Decimal("0")


def test_br11_transfer_annual_cap_ceiling_fee_and_original_expiry_retention() -> None:
    """BR-11: Max 20,000/card year, 2% fee rounded up, recipient lot keeps sender's original expiry."""
    _, _, _, ledger, processor, _, _, _, transfers, _ = _setup()
    processor.process(Transaction("SP-1", "M-01", date(2024, 1, 5), Decimal("100000"), MerchantCategory.BASE))
    # 1,000 base + 2,000 milestone = 3,000 pts; transfer 101 pts -> 2% = 2.02 -> ceiling = 3 fee
    fee = transfers.transfer("TR-1", "M-01", "M-02", 101, date(2024, 2, 5))
    assert fee == 3
    rec_lots = [lot for lot in ledger.lots.values() if lot.member_id == "M-02"]
    assert len(rec_lots) == 1
    assert rec_lots[0].expiry_date == date(2027, 1, 1)
    with pytest.raises(TransferError, match="distinct"):
        transfers.transfer("TR-SELF", "M-01", "M-01", 50, date(2024, 2, 6))


def test_br12_monthly_batch_order_and_statement_formatting() -> None:
    """BR-12: Monthly job runs tier evaluation -> expiry -> statement; statement reconciles and formats."""
    members_csv = io.StringIO(
        "member_id,join_date,tier,partner_id,card_variant,card_year_start\n"
        "MEM-A,2022-01-01,SILVER,AIR-A,SIGNATURE,2022-01-01\n"
        "MEM-B,2022-01-01,SILVER,AIR-B,CLASSIC,2022-01-01\n"
    )
    merchants_csv = io.StringIO(
        "merchant_id,category,is_partner,name\n"
        "MER-SKY,BASE,true,SkyAirlines\n"
    )
    app = CommandLineApp()
    load_members_csv(app.members, members_csv)
    app.merchants.load_csv(merchants_csv)

    # Spend Rs 6,00,000 in Dec 2024 so MEM-A promotes to PLATINUM on 2025-01-01 BEFORE Jan 2022 lot expires!
    app.execute("spend TX-2022 MEM-A 10000 BASE 2022-01-10")
    app.execute("spend TX-2024 MEM-A 600000 MER-SKY 2024-12-15")
    out = app.execute("monthly 2025-01-01")
    assert out == "monthly processed statements=2"
    # Because tier evaluation runs BEFORE expiry, MEM-A became PLATINUM on 2025-01-01 and TX-2022 did NOT expire!
    assert app.members.get("MEM-A").tier is Tier.PLATINUM
    assert app.ledger.lots["LOT-TX-2022"].remaining_points == 100

    report = app.execute("statement_report MEM-A 2024-12-01")
    assert report is not None and "=== MONTHLY STATEMENT | Member: MEM-A | Month: 2024-12 ===" in report
    history_text = format_tier_history(app.members.get("MEM-A"))
    assert "PLATINUM" in history_text
    batch_text = format_batch_statements(
        [app.monthly.generate_statement("MEM-A", date(2025, 1, 1)), app.monthly.generate_statement("MEM-B", date(2025, 1, 1))]
    )
    assert "Member: MEM-A" in batch_text and "Member: MEM-B" in batch_text
