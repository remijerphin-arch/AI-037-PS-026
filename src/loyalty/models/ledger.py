"""Ledger lot and append-only entry records."""

from dataclasses import dataclass
from datetime import date

from loyalty.models.enums import LedgerEntryType, MerchantCategory, Tier


@dataclass
class PointLot:
    lot_id: str
    member_id: str
    original_earning_transaction: str
    earned_points: int
    remaining_points: int
    earned_date: date
    expiry_date: date
    tier_at_earning: Tier
    settled: bool
    frozen_points: int
    source_category: MerchantCategory

    def __post_init__(self) -> None:
        if not self.lot_id or not self.member_id or not self.original_earning_transaction:
            raise ValueError("lot_id, member_id, and original earning transaction are required")
        if self.earned_points < 0 or self.remaining_points < 0:
            raise ValueError("lot point values cannot be negative")
        if self.remaining_points > self.earned_points:
            raise ValueError("remaining_points cannot exceed earned_points")
        if not 0 <= self.frozen_points <= self.remaining_points:
            raise ValueError("frozen_points must be between zero and remaining_points")
        if self.expiry_date <= self.earned_date:
            raise ValueError("expiry_date must be after earned_date")


@dataclass(frozen=True)
class LedgerEntry:
    entry_id: str
    member_id: str
    lot_id: str
    transaction_id: str
    occurred_on: date
    points_delta: int
    frozen_delta: int
    entry_type: LedgerEntryType

    def __post_init__(self) -> None:
        if not self.entry_id or not self.member_id or not self.lot_id:
            raise ValueError("entry_id, member_id, and lot_id are required")
        if self.points_delta == 0 and self.frozen_delta == 0:
            raise ValueError("ledger entries must change points or frozen points")
        if not isinstance(self.entry_type, LedgerEntryType):
            raise ValueError("entry_type must be a LedgerEntryType")