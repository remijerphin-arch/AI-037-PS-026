from datetime import date
from decimal import Decimal

import pytest

from loyalty.exceptions import DuplicateMemberError, DuplicateTransactionError, InvalidTransactionError
from loyalty.ledger.ledger import Ledger
from loyalty.models.enums import LedgerEntryType, MerchantCategory, Tier, TransactionType
from loyalty.models.member import Member
from loyalty.models.transaction import Transaction
from loyalty.services.members import MemberRegistry
from loyalty.services.tiers import TierManager
from loyalty.services.transactions import TransactionProcessor


def setup_program(
    *,
    tier: Tier = Tier.SILVER,
    join_date: date = date(2024, 1, 1),
    card_year_start: date = date(2024, 1, 1),
    cap: int = 10000,
) -> tuple[Member, MemberRegistry, Ledger, TransactionProcessor]:
    member = Member(
        "member-1", join_date, tier, "partner-1", "SIGNATURE", card_year_start
    )
    members = MemberRegistry()
    members.register(member)
    ledger = Ledger()
    processor = TransactionProcessor(members, ledger, monthly_category_cap=cap)
    return member, members, ledger, processor


def tx(
    transaction_id: str,
    amount: str,
    when: date,
    category: MerchantCategory = MerchantCategory.BASE,
    *,
    kind: TransactionType = TransactionType.PURCHASE,
    reference: str | None = None,
) -> Transaction:
    return Transaction(
        transaction_id,
        "member-1",
        when,
        Decimal(amount),
        category,
        kind,
        reference,
    )


def test_member_registry_rejects_duplicate_member_ids() -> None:
    member, members, _, _ = setup_program()

    with pytest.raises(DuplicateMemberError):
        members.register(member)


def test_monthly_category_cap_applies_only_to_accelerated_points() -> None:
    _, _, ledger, processor = setup_program(cap=5)

    first = processor.process(tx("partner-1", "100", date(2025, 1, 2), MerchantCategory.PARTNER))
    second = processor.process(tx("partner-2", "100", date(2025, 1, 3), MerchantCategory.PARTNER))
    base = processor.process(tx("base-1", "100", date(2025, 1, 4), MerchantCategory.BASE))

    assert (first.base_points, first.accelerated_points) == (1, 4)
    assert (second.base_points, second.accelerated_points) == (1, 1)
    assert (base.base_points, base.accelerated_points) == (1, 0)
    assert ledger.available_balance("member-1") == 8


def test_monthly_category_cap_resets_for_new_month() -> None:
    _, _, _, processor = setup_program(cap=4)

    january = processor.process(tx("jan", "100", date(2025, 1, 31), MerchantCategory.PARTNER))
    february = processor.process(tx("feb", "100", date(2025, 2, 1), MerchantCategory.PARTNER))

    assert january.accelerated_points == 4
    assert february.accelerated_points == 4


def test_milestone_requires_exact_card_year_spend_boundary() -> None:
    _, _, ledger, processor = setup_program()

    processor.process(tx("almost", "99999.99", date(2025, 1, 2)))
    assert not any(lot.lot_id.startswith("MILESTONE-") for lot in ledger.lots.values())
    processor.process(tx("cent", "0.01", date(2025, 1, 3)))

    milestone_lots = [lot for lot in ledger.lots.values() if lot.lot_id.startswith("MILESTONE-")]
    assert [(lot.earned_points, lot.settled) for lot in milestone_lots] == [(2000, False)]


def test_three_lakh_milestone_is_additional_and_awarded_once() -> None:
    _, _, ledger, processor = setup_program()

    processor.process(tx("first", "100000", date(2025, 1, 2)))
    processor.process(tx("next", "200000", date(2025, 1, 3)))
    milestone_points = sum(
        lot.earned_points for lot in ledger.lots.values() if lot.lot_id.startswith("MILESTONE-")
    )

    assert milestone_points == 7000


def test_recent_refund_revokes_unpaid_milestone_without_reawarding() -> None:
    _, _, ledger, processor = setup_program()
    processor.process(tx("purchase", "100000", date(2025, 1, 2)))
    refund = tx(
        "refund-1",
        "0.01",
        date(2025, 1, 3),
        kind=TransactionType.REFUND,
        reference="purchase",
    )

    processor.process(refund)
    processor.process(tx("restore-cent", "0.01", date(2025, 1, 4)))

    milestone_entries = [
        entry for entry in ledger.entries if entry.entry_type is LedgerEntryType.MILESTONE_REVERSAL
    ]
    milestone_lots = [lot for lot in ledger.lots.values() if lot.lot_id.startswith("MILESTONE-")]
    assert len(milestone_entries) == 1
    assert len(milestone_lots) == 1
    assert milestone_lots[0].remaining_points == 0


def test_refund_after_thirty_days_does_not_revoke_milestone() -> None:
    _, _, ledger, processor = setup_program()
    processor.process(tx("purchase", "100000", date(2025, 1, 1)))
    processor.process(
        tx(
            "refund-1",
            "0.01",
            date(2025, 2, 1),
            kind=TransactionType.REFUND,
            reference="purchase",
        )
    )

    assert not any(entry.entry_type is LedgerEntryType.MILESTONE_REVERSAL for entry in ledger.entries)


def test_refund_reverses_purchase_points_and_reduces_net_spend() -> None:
    _, _, ledger, processor = setup_program()
    processor.process(tx("purchase", "10000", date(2025, 1, 2)))
    refund_result = processor.process(
        tx(
            "refund-1",
            "5000",
            date(2025, 1, 3),
            kind=TransactionType.REFUND,
            reference="purchase",
        )
    )

    assert refund_result.reversed_points == 50
    assert processor.net_spend("member-1", date(2025, 1, 1), date(2025, 2, 1)) == Decimal("5000")
    assert ledger.available_balance("member-1") == 50


def test_balance_query_keeps_points_until_the_part_two_36_month_expiry() -> None:
    _, _, ledger, processor = setup_program()
    processor.process(tx("purchase", "100", date(2024, 1, 2)))

    assert processor.available_balance("member-1", date(2025, 1, 2)) == 1
    assert not any(entry.entry_type is LedgerEntryType.EXPIRY for entry in ledger.entries)


def test_duplicate_transaction_id_and_invalid_refund_are_rejected() -> None:
    _, _, _, processor = setup_program()
    purchase = tx("purchase", "100", date(2025, 1, 2))
    processor.process(purchase)
    with pytest.raises(DuplicateTransactionError):
        processor.process(purchase)
    with pytest.raises(InvalidTransactionError, match="exceeds"):
        processor.process(
            tx(
                "refund-1",
                "101",
                date(2025, 1, 3),
                kind=TransactionType.REFUND,
                reference="purchase",
            )
        )


def test_transaction_before_member_join_date_is_rejected() -> None:
    _, _, _, processor = setup_program(
        join_date=date(2025, 1, 2), card_year_start=date(2025, 1, 2)
    )

    with pytest.raises(InvalidTransactionError, match="precede"):
        processor.process(tx("too-early", "100", date(2025, 1, 1)))


def test_tier_promotion_and_three_month_demotion() -> None:
    member, _, _, processor = setup_program(tier=Tier.SILVER)
    processor.process(tx("promotion-spend", "600000", date(2024, 12, 1)))
    tiers = TierManager()

    assert tiers.evaluate(member, date(2025, 1, 1), [item.transaction for item in processor.transactions.values()]) is Tier.PLATINUM

    demoting_member, _, _, _ = setup_program(tier=Tier.PLATINUM)
    demotion_tiers = TierManager()
    assert demotion_tiers.evaluate(demoting_member, date(2025, 1, 1), []) is Tier.PLATINUM
    assert demotion_tiers.evaluate(demoting_member, date(2025, 2, 1), []) is Tier.PLATINUM
    assert demotion_tiers.evaluate(demoting_member, date(2025, 3, 1), []) is Tier.SILVER
    assert demoting_member.tier_history[-1].effective_date == date(2025, 3, 1)


def test_rolling_twelve_month_window_includes_boundary_day_only() -> None:
    member, _, _, _ = setup_program()
    tiers = TierManager()
    spend = [
        tx("included", "250000", date(2024, 1, 1)),
        tx("excluded", "500000", date(2023, 12, 31)),
    ]

    assert tiers.evaluate(member, date(2025, 1, 1), spend) is Tier.GOLD
