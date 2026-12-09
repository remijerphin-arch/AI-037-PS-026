from datetime import date
from decimal import Decimal

import pytest

from loyalty.models.enums import MerchantCategory, Tier, TransactionType
from loyalty.models.member import Member
from loyalty.models.transaction import Transaction


def test_member_registration_initializes_tier_history() -> None:
    member = Member(
        member_id=" member-1 ",
        join_date=date(2025, 1, 1),
        initial_tier=Tier.SILVER,
        partner_membership_id="partner-1",
        card_variant="CLASSIC",
        card_year_start_date=date(2025, 1, 1),
    )

    assert member.member_id == "member-1"
    assert member.tier is Tier.SILVER
    assert member.tier_history[0].reason == "registration"


@pytest.mark.parametrize("member_id", ["", "  "])
def test_member_rejects_empty_identifiers(member_id: str) -> None:
    with pytest.raises(ValueError):
        Member(member_id, date(2025, 1, 1), Tier.SILVER, "partner-1", "CLASSIC", date(2025, 1, 1))


def test_purchase_normalizes_exact_amount() -> None:
    transaction = Transaction("tx-1", "member-1", date(2025, 1, 2), "100.50")

    assert transaction.amount == Decimal("100.50")
    assert transaction.category is MerchantCategory.BASE


@pytest.mark.parametrize("amount", [0, -1, 1.25, "NaN", "Infinity"])
def test_transaction_rejects_invalid_amounts(amount: object) -> None:
    with pytest.raises(ValueError):
        Transaction("tx-1", "member-1", date(2025, 1, 2), amount)  # type: ignore[arg-type]


def test_refund_requires_original_transaction_reference() -> None:
    with pytest.raises(ValueError, match="reference_transaction_id"):
        Transaction(
            "refund-1",
            "member-1",
            date(2025, 1, 3),
            Decimal("25"),
            transaction_type=TransactionType.REFUND,
        )