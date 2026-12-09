"""Append-only entries and point-lot balance operations."""

from datetime import date

from loyalty.exceptions import InsufficientPointsError
from loyalty.models.enums import LedgerEntryType
from loyalty.models.ledger import LedgerEntry, PointLot


class Ledger:
    def __init__(self) -> None:
        self.lots: dict[str, PointLot] = {}
        self.entries: list[LedgerEntry] = []
        self._debt: dict[str, int] = {}

    def record_earning(self, lot: PointLot, entry_type: LedgerEntryType | None = None) -> LedgerEntry:
        if lot.lot_id in self.lots:
            raise ValueError(f"duplicate lot id: {lot.lot_id}")
        if lot.earned_points <= 0 or lot.remaining_points != 0:
            raise ValueError("new earning lots must have positive earned_points and zero remaining_points")
        self.lots[lot.lot_id] = lot
        entry = self._append(
            lot,
            lot.earned_points,
            0,
            entry_type or (LedgerEntryType.EARN if lot.settled else LedgerEntryType.MILESTONE_EARN),
            lot.original_earning_transaction,
            lot.earned_date,
            allow_frozen=True,
        )
        # A clawback shortfall is a member liability.  New points pay it down
        # before becoming usable, while the earning and offset remain auditable.
        debt = self._debt.get(lot.member_id, 0)
        if debt:
            offset = min(debt, lot.remaining_points)
            if offset:
                self._append(lot, -offset, 0, LedgerEntryType.DEBT_OFFSET,
                             f"debt-offset:{lot.lot_id}", lot.earned_date)
                self._debt[lot.member_id] = debt - offset
        return entry

    def adjust(
        self,
        lot_id: str,
        points_delta: int,
        entry_type: LedgerEntryType,
        transaction_id: str,
        occurred_on: date,
        *,
        allow_frozen: bool = False,
        frozen_delta: int = 0,
    ) -> LedgerEntry:
        lot = self.lots[lot_id]
        if points_delta < 0 and not allow_frozen:
            available = lot.remaining_points - lot.frozen_points
            if -points_delta > available:
                raise InsufficientPointsError("adjustment exceeds available points in the lot")
        return self._append(
            lot,
            points_delta,
            frozen_delta,
            entry_type,
            transaction_id,
            occurred_on,
            allow_frozen=allow_frozen,
        )

    def redeem(self, member_id: str, points: int, transaction_id: str, occurred_on: date) -> list[LedgerEntry]:
        if points <= 0:
            raise ValueError("redemption points must be positive")
        eligible_lots = sorted(
            (
                lot
                for lot in self.lots.values()
                if (lot.member_id == member_id and lot.settled and lot.expiry_date > occurred_on
                    and lot.remaining_points > lot.frozen_points)
            ),
            key=lambda lot: (lot.expiry_date, lot.earned_date, lot.lot_id),
        )
        if sum(lot.remaining_points - lot.frozen_points for lot in eligible_lots) - self._debt.get(member_id, 0) < points:
            raise InsufficientPointsError("member does not have enough eligible points")
        remaining_to_redeem = points
        entries: list[LedgerEntry] = []
        for lot in eligible_lots:
            claimed = min(remaining_to_redeem, lot.remaining_points - lot.frozen_points)
            if claimed:
                entries.append(
                    self._append(
                        lot,
                        -claimed,
                        0,
                        LedgerEntryType.REDEMPTION,
                        transaction_id,
                        occurred_on,
                    )
                )
                remaining_to_redeem -= claimed
            if remaining_to_redeem == 0:
                break
        return entries

    def expire(self, as_of: date, platinum_member_ids: set[str] | None = None) -> list[LedgerEntry]:
        if as_of.day != 1:
            raise ValueError("point expiry runs only in monthly batches on the first day")
        platinum_member_ids = platinum_member_ids or set()
        entries: list[LedgerEntry] = []
        for lot in self.lots.values():
            # Frozen points are expressly held out of expiry processing.
            if (lot.member_id not in platinum_member_ids and lot.expiry_date <= as_of
                    and lot.remaining_points > lot.frozen_points):
                expired = lot.remaining_points - lot.frozen_points
                entries.append(
                    self._append(
                        lot,
                        -expired,
                        0,
                        LedgerEntryType.EXPIRY,
                        f"expiry:{lot.lot_id}",
                        as_of,
                        allow_frozen=True,
                    )
                )
        return entries

    def freeze(self, lot_id: str, points: int, transaction_id: str, occurred_on: date) -> LedgerEntry:
        lot = self.lots[lot_id]
        available = lot.remaining_points - lot.frozen_points
        if points <= 0 or points > available:
            raise ValueError("frozen points must be positive and no greater than the available lot balance")
        return self._append(lot, 0, points, LedgerEntryType.FREEZE, transaction_id, occurred_on)

    def unfreeze(self, lot_id: str, points: int, transaction_id: str, occurred_on: date) -> LedgerEntry:
        lot = self.lots[lot_id]
        if points <= 0 or points > lot.frozen_points:
            raise ValueError("unfrozen points must be positive and no greater than frozen points")
        return self._append(lot, 0, -points, LedgerEntryType.UNFREEZE, transaction_id, occurred_on)

    def settle_due(self, as_of: date) -> list[str]:
        settled: list[str] = []
        for lot in self.lots.values():
            if not lot.settled and (as_of.year, as_of.month) > (lot.earned_date.year, lot.earned_date.month):
                lot.settled = True
                settled.append(lot.lot_id)
        return settled

    def available_balance(self, member_id: str) -> int:
        # This is the displayed balance.  Redemption/transfer eligibility also
        # enforces settlement; retaining unsettled points here preserves the
        # established Part 1 balance API.
        return sum(
            lot.remaining_points - lot.frozen_points
            for lot in self.lots.values()
            if lot.member_id == member_id
        ) - self._debt.get(member_id, 0)

    def total_balance(self, member_id: str) -> int:
        return (sum(lot.remaining_points for lot in self.lots.values() if lot.member_id == member_id)
                - self._debt.get(member_id, 0))

    def record_clawback_debt(self, member_id: str, points: int, transaction_id: str, occurred_on: date) -> None:
        if points <= 0:
            return
        self._debt[member_id] = self._debt.get(member_id, 0) + points
        self.entries.append(LedgerEntry(
            entry_id=f"LE-{len(self.entries) + 1:08d}", member_id=member_id,
            lot_id=f"DEBT-{member_id}", transaction_id=transaction_id, occurred_on=occurred_on,
            points_delta=-points, frozen_delta=0, entry_type=LedgerEntryType.CLAWBACK_DEBT,
        ))

    def debt(self, member_id: str) -> int:
        return self._debt.get(member_id, 0)

    def _append(
        self,
        lot: PointLot,
        points_delta: int,
        frozen_delta: int,
        entry_type: LedgerEntryType,
        transaction_id: str,
        occurred_on: date,
        *,
        allow_frozen: bool = False,
    ) -> LedgerEntry:
        next_remaining = lot.remaining_points + points_delta
        next_frozen = lot.frozen_points + frozen_delta
        if next_remaining < 0 or next_frozen < 0 or next_frozen > next_remaining:
            raise ValueError("ledger entry would result in an invalid lot balance")
        if not allow_frozen and points_delta < 0 and -points_delta > lot.remaining_points - lot.frozen_points:
            raise InsufficientPointsError("ledger entry exceeds available points")
        entry = LedgerEntry(
            entry_id=f"LE-{len(self.entries) + 1:08d}",
            member_id=lot.member_id,
            lot_id=lot.lot_id,
            transaction_id=transaction_id,
            occurred_on=occurred_on,
            points_delta=points_delta,
            frozen_delta=frozen_delta,
            entry_type=entry_type,
        )
        lot.remaining_points = next_remaining
        lot.frozen_points = next_frozen
        self.entries.append(entry)
        return entry
