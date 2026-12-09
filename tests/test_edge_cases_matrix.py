"""Explicit test coverage for all eight mandatory brief edge cases (EC-01 to EC-08)."""

from datetime import date
from decimal import Decimal

import pytest

from loyalty.exceptions import InsufficientPointsError, InvalidTransactionError, TransferError
from loyalty.ledger.ledger import Ledger
from loyalty.models.enums import LedgerEntryType, MerchantCategory, RedemptionType, Tier, TransactionType
from loyalty.models.member import Member
from loyalty.models.transaction import Transaction
from loyalty.services.members import MemberRegistry
from loyalty.services.monthly import MonthlyJob
from loyalty.services.operations import RedemptionService, TransferService
from loyalty.services.tiers import TierManager
from loyalty.services.transactions import TransactionProcessor


def _build_env(tier: Tier = Tier.SILVER, join_date: date = date(2024, 1, 1)):
    members = MemberRegistry()
    m1 = Member("M1", join_date, tier, "P1", "SIGNATURE", join_date, "PROG")
    m2 = Member("M2", join_date, Tier.SILVER, "P2", "CLASSIC", join_date, "PROG")
    members.register(m1)
    members.register(m2)
    ledger = Ledger()
    processor = TransactionProcessor(members, ledger)
    tiers = TierManager(ledger)
    redemptions = RedemptionService(members, ledger)
    transfers = TransferService(members, ledger)
    monthly = MonthlyJob(members, ledger, processor, tiers)
    return members, m1, m2, ledger, processor, tiers, redemptions, transfers, monthly


def test_ec01_spend_of_rs_99_and_rs_100() -> None:
    """EC-01: Spend of Rs 99 earns 0 points; spend of Rs 100 earns 1 base point."""
    _, _, _, ledger, processor, *_ = _build_env()
    r99 = processor.process(Transaction("TX-99", "M1", date(2024, 1, 2), Decimal("99"), MerchantCategory.BASE))
    r100 = processor.process(Transaction("TX-100", "M1", date(2024, 1, 3), Decimal("100"), MerchantCategory.BASE))
    assert r99.awarded_points == 0 and r99.lot_id is None
    assert r100.awarded_points == 1 and ledger.total_balance("M1") == 1


def test_ec02_accelerated_earn_reaching_exactly_10000_mid_transaction() -> None:
    """EC-02: Accelerated earn hits 10,000 cap mid-transaction while base earn stays uncapped."""
    _, _, _, ledger, processor, *_ = _build_env()
    # First spend consumes 9,600 accelerated points (Rs 2,40,000 PARTNER -> 2,400 base + 9,600 accel)
    first = processor.process(Transaction("TX-1", "M1", date(2024, 1, 5), Decimal("240000"), MerchantCategory.PARTNER))
    assert (first.base_points, first.accelerated_points) == (2400, 9600)
    # Second spend of Rs 50,000 PARTNER wants 500 base + 2,000 accel -> capped to exactly 400 accel (total 10,000)
    second = processor.process(Transaction("TX-2", "M1", date(2024, 1, 6), Decimal("50000"), MerchantCategory.PARTNER))
    assert second.base_points == 500
    assert second.accelerated_points == 400
    assert second.awarded_points == 900
    # Total balance includes 2,400 + 9,600 + 500 + 400 + 2,000 (1L milestone) = 14,900
    assert ledger.total_balance("M1") == 14900


def test_ec03_milestone_credited_30_days_before_refund_including_cross_month() -> None:
    """EC-03: Refund exactly 30 days after milestone credit revokes unpaid milestone even across month end."""
    _, _, _, ledger, processor, *_ = _build_env()
    # Credited on Jan 15; 30 days later is Feb 14 (crosses month boundary!)
    processor.process(Transaction("TX-1L", "M1", date(2024, 1, 15), Decimal("100000"), MerchantCategory.BASE))
    assert any(e.entry_type is LedgerEntryType.MILESTONE_EARN for e in ledger.entries)

    processor.process(
        Transaction(
            "RF-DAY30",
            "M1",
            date(2024, 2, 14),
            Decimal("500"),
            transaction_type=TransactionType.REFUND,
            reference_transaction_id="TX-1L",
        )
    )
    assert any(e.entry_type is LedgerEntryType.MILESTONE_REVERSAL for e in ledger.entries)
    assert ledger.lots["MILESTONE-M1-2024-01-01-100000"].remaining_points == 0


def test_ec04_member_demoted_from_platinum_with_40_month_old_points() -> None:
    """EC-04: Platinum member holding 40-month-old points (including pre-Platinum lots) gets fresh 36m clock on demotion."""
    _, m1, _, ledger, processor, tiers, _, _, monthly = _build_env(tier=Tier.SILVER, join_date=date(2022, 1, 1))
    # Earned as SILVER in Jan 2022
    processor.process(Transaction("TX-SILVER-OLD", "M1", date(2022, 1, 10), Decimal("20000"), MerchantCategory.BASE))
    # Promoted to PLATINUM on 2024-05-01 via Rs 6L spend in April 2024
    processor.process(Transaction("TX-PROMO", "M1", date(2024, 4, 15), Decimal("600000"), MerchantCategory.FUEL))
    monthly.run(date(2024, 5, 1))
    assert m1.tier is Tier.PLATINUM
    # Fast-forward through 2025-01-01 (36m mark) while PLATINUM -> TX-SILVER-OLD does NOT expire!
    monthly.run(date(2025, 1, 1))
    assert ledger.lots["LOT-TX-SILVER-OLD"].remaining_points == 200
    # After April 2025, trailing 12m spend drops to 0: May 2025 (strike 1, 40m old!), Jun 2025 (strike 2), Jul 2025 (strike 3 -> demoted!)
    monthly.run(date(2025, 5, 1))
    monthly.run(date(2025, 6, 1))
    monthly.run(date(2025, 7, 1))
    assert m1.tier is Tier.SILVER
    # Fresh 36-month clock from demotion month 2025-07-01 -> expires 2028-07-01, NOT immediately on 2025-07-01!
    assert ledger.lots["LOT-TX-SILVER-OLD"].remaining_points == 200
    assert ledger.lots["LOT-TX-SILVER-OLD"].expiry_date == date(2028, 7, 1)


def test_ec05_redemption_of_1000_miles_with_600_settled_and_500_current_month_points() -> None:
    """EC-05: Redeeming 1,000 miles fails when only 600 settled + 500 unsettled current-month points exist."""
    _, _, _, _, processor, _, redemptions, *_ = _build_env(join_date=date(2024, 1, 1))
    processor.process(Transaction("TX-SETTLED", "M1", date(2024, 3, 10), Decimal("60000"), MerchantCategory.BASE))
    processor.process(Transaction("TX-CURRENT", "M1", date(2024, 4, 5), Decimal("50000"), MerchantCategory.BASE))
    # Member is >90 days old on 2024-04-10, has 1,100 total points, but only 600 settled -> 1,000 miles rejected
    with pytest.raises(InsufficientPointsError):
        redemptions.redeem("M1", RedemptionType.AIRLINE_MILES, 1000, "RED-MILES", date(2024, 4, 10))


def test_ec06_trailing_spend_250000_for_two_months_then_249999() -> None:
    """EC-06: Trailing spend Rs 2,50,000 for 2 months maintains GOLD, then Rs 2,49,999 is only strike 1 (stays GOLD)."""
    _, m1, _, _, processor, tiers, *_ = _build_env(tier=Tier.GOLD, join_date=date(2023, 1, 1))
    # Spend Rs 1 on 2023-02-15 and Rs 2,49,999 on 2023-12-15 -> total = 2,50,000 for Jan 1 & Feb 1 2024
    processor.process(Transaction("TX-ONE", "M1", date(2023, 2, 15), Decimal("1"), MerchantCategory.BASE))
    processor.process(Transaction("TX-MAIN", "M1", date(2023, 12, 15), Decimal("249999"), MerchantCategory.BASE))
    txs = [p.transaction for p in processor.transactions.values()]

    assert tiers.evaluate(m1, date(2024, 1, 1), txs) is Tier.GOLD  # trailing = 250,000 -> streak = 0
    assert tiers.evaluate(m1, date(2024, 2, 1), txs) is Tier.GOLD  # trailing = 250,000 -> streak = 0
    # On 2024-03-01, window [2023-03-01, 2024-03-01) drops TX-ONE -> trailing = 249,999 -> strike 1 (still GOLD)
    assert tiers.evaluate(m1, date(2024, 3, 1), txs) is Tier.GOLD
    assert m1.demotion_streak == 1
    assert tiers.evaluate(m1, date(2024, 4, 1), txs) is Tier.GOLD  # strike 2
    assert tiers.evaluate(m1, date(2024, 5, 1), txs) is Tier.SILVER  # strike 3 -> demoted


def test_ec07_transfer_of_20001_points_across_card_year_boundary() -> None:
    """EC-07: 20,001 transfer in same card year fails; splitting 20,000 + 1 across card-year boundary succeeds."""
    _, _, _, _, processor, _, _, transfers, _ = _build_env(join_date=date(2024, 4, 15))
    # Card year 1 is [2024-04-15, 2025-04-15); earn enough points in April 2024
    processor.process(Transaction("TX-BIG", "M1", date(2024, 4, 20), Decimal("2500000"), MerchantCategory.BASE))

    with pytest.raises(TransferError, match="20,000"):
        transfers.transfer("TR-OVER", "M1", "M2", 20001, date(2024, 6, 1))

    fee_y1 = transfers.transfer("TR-Y1", "M1", "M2", 20000, date(2025, 4, 14))
    assert fee_y1 == 400
    # Still in card year 1 on 2025-04-14 -> 1 extra point blocked
    with pytest.raises(TransferError):
        transfers.transfer("TR-STILL-Y1", "M1", "M2", 1, date(2025, 4, 14))
    # Card year 2 starts on 2025-04-15 -> transferring the 20,001st cumulative point succeeds!
    fee_y2 = transfers.transfer("TR-Y2", "M1", "M2", 1, date(2025, 4, 15))
    assert fee_y2 == 1


def test_ec08_refund_on_day_90_succeeds_and_day_91_is_rejected() -> None:
    """EC-08: Refund exactly 90 days after spend succeeds; day 91 is rejected."""
    _, _, _, _, processor, *_ = _build_env()
    processor.process(Transaction("TX-SPEND", "M1", date(2025, 1, 1), Decimal("20000"), MerchantCategory.BASE))
    # Non-leap year 2025: Jan (31) + Feb (28) + Mar (31) -> 2025-04-01 is exactly 90 days after 2025-01-01
    day90 = processor.process(
        Transaction(
            "RF-90",
            "M1",
            date(2025, 4, 1),
            Decimal("10000"),
            transaction_type=TransactionType.REFUND,
            reference_transaction_id="TX-SPEND",
        )
    )
    assert day90.reversed_points == 100

    # Day 91 (2025-04-02) is outside the 90-day refund window
    with pytest.raises(InvalidTransactionError, match="90 days"):
        processor.process(
            Transaction(
                "RF-91",
                "M1",
                date(2025, 4, 2),
                Decimal("5000"),
                transaction_type=TransactionType.REFUND,
                reference_transaction_id="TX-SPEND",
            )
        )
