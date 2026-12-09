from datetime import date

import pytest

from loyalty.exceptions import InsufficientPointsError
from loyalty.ledger.ledger import Ledger
from loyalty.models.enums import LedgerEntryType, MerchantCategory, Tier
from loyalty.models.ledger import PointLot


def lot(lot_id: str, points: int, earned: date, expiry: date) -> PointLot:
    return PointLot(
        lot_id,
        "member-1",
        f"tx-{lot_id}",
        points,
        0,
        earned,
        expiry,
        Tier.SILVER,
        True,
        0,
        MerchantCategory.BASE,
    )


def test_earning_and_redemption_are_recorded_in_ledger() -> None:
    ledger = Ledger()
    earned_lot = lot("lot-1", 100, date(2025, 1, 1), date(2026, 1, 1))
    ledger.record_earning(earned_lot)
    ledger.redeem("member-1", 30, "redeem-1", date(2025, 1, 2))

    assert earned_lot.remaining_points == 70
    assert ledger.available_balance("member-1") == 70
    assert [entry.entry_type for entry in ledger.entries] == [
        LedgerEntryType.EARN,
        LedgerEntryType.REDEMPTION,
    ]
    assert sum(entry.points_delta for entry in ledger.entries) == 70


def test_redemption_uses_earliest_expiring_lot_first() -> None:
    ledger = Ledger()
    later = lot("lot-later", 40, date(2025, 1, 1), date(2026, 2, 1))
    sooner = lot("lot-sooner", 40, date(2025, 1, 2), date(2026, 1, 1))
    ledger.record_earning(later)
    ledger.record_earning(sooner)

    ledger.redeem("member-1", 50, "redeem-1", date(2025, 1, 3))

    assert sooner.remaining_points == 0
    assert later.remaining_points == 30


def test_redemption_cannot_make_balance_negative() -> None:
    ledger = Ledger()
    ledger.record_earning(lot("lot-1", 10, date(2025, 1, 1), date(2026, 1, 1)))

    with pytest.raises(InsufficientPointsError):
        ledger.redeem("member-1", 11, "redeem-1", date(2025, 1, 2))


def test_expiry_is_a_compensating_ledger_entry() -> None:
    ledger = Ledger()
    earned_lot = lot("lot-1", 10, date(2024, 1, 1), date(2025, 1, 1))
    ledger.record_earning(earned_lot)

    entries = ledger.expire(date(2025, 1, 1))

    assert earned_lot.remaining_points == 0
    assert entries[0].entry_type is LedgerEntryType.EXPIRY
    assert sum(entry.points_delta for entry in ledger.entries) == 0