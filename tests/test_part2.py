from datetime import date
from decimal import Decimal

import pytest

from loyalty.exceptions import DisputeError, InsufficientPointsError, InvalidRedemptionError, TransferError
from loyalty.ledger.ledger import Ledger
from loyalty.models.enums import MerchantCategory, RedemptionType, Tier, TransactionType
from loyalty.models.member import Member
from loyalty.models.transaction import Transaction
from loyalty.services.members import MemberRegistry
from loyalty.services.monthly import MonthlyJob
from loyalty.services.operations import DisputeService, RedemptionService, TransferService
from loyalty.services.tiers import TierManager
from loyalty.services.transactions import TransactionProcessor
from loyalty.commands.cli import CommandLineApp


def program(tier=Tier.SILVER, join=date(2024, 1, 1)):
    members = MemberRegistry()
    member = Member("a", join, tier, "pa", "CARD", join, "P")
    other = Member("b", join, Tier.SILVER, "pb", "CARD", join, "P")
    members.register(member); members.register(other)
    ledger = Ledger(); processor = TransactionProcessor(members, ledger)
    return members, member, other, ledger, processor


def spend(processor, ident, amount, when, member="a"):
    return processor.process(Transaction(ident, member, when, Decimal(amount), MerchantCategory.BASE))


def test_expiry_is_monthly_36_months_and_platinum_demotion_reclocks():
    members, member, _, ledger, processor = program(Tier.PLATINUM, date(2022, 1, 1))
    spend(processor, "old", "10000", date(2023, 1, 2))
    tiers = TierManager(ledger)
    for month in (date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1)):
        tiers.evaluate(member, month, [])
    assert member.tier is Tier.SILVER
    assert ledger.lots["LOT-old"].expiry_date == date(2029, 3, 1)
    job = MonthlyJob(members, ledger, processor, tiers)
    job.run(date(2026, 4, 1))
    assert ledger.total_balance("a") == 150


def test_redemption_rules_and_current_month_points_are_ineligible():
    members, _, _, ledger, processor = program()
    spend(processor, "settled", "60000", date(2024, 1, 2))
    spend(processor, "current", "50000", date(2024, 2, 2))
    redemptions = RedemptionService(members, ledger)
    with pytest.raises(InsufficientPointsError):
        redemptions.redeem("a", RedemptionType.STATEMENT_CREDIT, 1000, "r", date(2024, 2, 3))
    with pytest.raises(InvalidRedemptionError):
        redemptions.redeem("a", RedemptionType.AIRLINE_MILES, 900, "bad", date(2024, 4, 1))


def test_refund_day_90_creates_debt_and_future_earnings_offset_it():
    _, _, _, ledger, processor = program()
    spend(processor, "p", "10000", date(2024, 1, 1))
    ledger.settle_due(date(2024, 2, 1))
    ledger.redeem("a", 100, "use", date(2024, 2, 1))
    result = processor.process(Transaction("r", "a", date(2024, 3, 31), Decimal("10000"), transaction_type=TransactionType.REFUND, reference_transaction_id="p"))
    assert result.reversed_points == 100 and ledger.total_balance("a") == -100
    spend(processor, "future", "5000", date(2024, 4, 2))
    assert ledger.total_balance("a") == -50 and ledger.debt("a") == 50


def test_disputes_freeze_points_and_prevent_duplicate_resolution():
    members, _, _, ledger, processor = program()
    spend(processor, "p", "100000", date(2024, 1, 2))
    disputes = DisputeService(processor)
    disputes.dispute("d", "a", "p", date(2024, 2, 1))
    with pytest.raises(InsufficientPointsError):
        ledger.redeem("a", 500, "x", date(2024, 2, 1))
    assert disputes.resolve("d", True, date(2024, 2, 2)) == 0
    with pytest.raises(DisputeError):
        disputes.resolve("d", True, date(2024, 2, 3))


def test_transfer_limit_fee_and_source_expiry_are_preserved():
    members, _, _, ledger, processor = program()
    spend(processor, "p", "2500000", date(2024, 1, 2))
    transfers = TransferService(members, ledger)
    assert transfers.transfer("t", "a", "b", 20000, date(2024, 2, 1)) == 400
    copied = [lot for lot in ledger.lots.values() if lot.member_id == "b"]
    assert copied and copied[0].expiry_date == ledger.lots["LOT-p"].expiry_date
    with pytest.raises(TransferError):
        transfers.transfer("too-much", "a", "b", 1, date(2024, 2, 2))


def test_monthly_job_order_and_statement_are_deterministic():
    members, _, _, ledger, processor = program()
    spend(processor, "p", "10000", date(2024, 1, 2))
    tiers = TierManager(ledger)
    job = MonthlyJob(members, ledger, processor, tiers)
    one = job.run(date(2024, 2, 1))[0]
    two = job.generate_statement("a", date(2024, 2, 1))
    assert one == two and one.member_id == "a"


def test_exact_cap_30_day_milestone_and_invalid_command():
    _, _, _, ledger, processor = program()
    capped = TransactionProcessor(processor.members, Ledger(), monthly_category_cap=10000)
    result = capped.process(Transaction("cap", "a", date(2024, 1, 2), Decimal("250000"), MerchantCategory.PARTNER))
    assert result.accelerated_points == 10000
    processor.process(Transaction("milestone", "a", date(2024, 1, 1), Decimal("100000")))
    processor.process(Transaction("refund", "a", date(2024, 1, 31), Decimal("0.01"), transaction_type=TransactionType.REFUND, reference_transaction_id="milestone"))
    assert any(e.entry_type.name == "MILESTONE_REVERSAL" for e in ledger.entries)
    assert CommandLineApp().execute("TRANSFER malformed") == "invalid command or arguments; enter 'help' for usage"
