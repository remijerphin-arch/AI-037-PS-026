from datetime import date
from decimal import Decimal

from loyalty.models.enums import MerchantCategory, Tier
from loyalty.models.member import Member
from loyalty.models.transaction import Transaction
from loyalty.web_state import create_program_state


def test_program_state_services_share_member_and_ledger_state() -> None:
    state = create_program_state()
    state.members.register(
        Member("member-1", date(2025, 1, 1), Tier.SILVER, "partner-1", "CLASSIC", date(2025, 1, 1))
    )

    result = state.processor.process(
        Transaction("purchase-1", "member-1", date(2025, 1, 2), Decimal("100"), MerchantCategory.BASE)
    )

    assert state.processor.ledger is state.ledger
    assert state.tiers.ledger is state.ledger
    assert result.awarded_points == 1
    assert state.ledger.available_balance("member-1") == 1