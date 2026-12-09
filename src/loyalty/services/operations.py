"""Part 2 operations built on the existing lot ledger."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_CEILING

from loyalty.exceptions import DisputeError, InsufficientPointsError, InvalidRedemptionError, TransferError
from loyalty.models.enums import LedgerEntryType, RedemptionType, TransactionType
from loyalty.models.ledger import PointLot
from loyalty.models.transaction import ProcessedTransaction, Transaction
from loyalty.rules.dates import card_year_start


@dataclass(frozen=True)
class Redemption:
    redemption_id: str
    member_id: str
    redemption_type: RedemptionType
    points: int
    occurred_on: date
    value: int | Decimal


class RedemptionService:
    def __init__(self, members, ledger) -> None:
        self.members, self.ledger = members, ledger
        self.redemptions: dict[str, Redemption] = {}

    def redeem(self, member_id: str, kind: RedemptionType, points: int, redemption_id: str, when: date) -> Redemption:
        if redemption_id in self.redemptions:
            raise InvalidRedemptionError(f"duplicate redemption id: {redemption_id}")
        member = self.members.get(member_id)
        if points <= 0:
            raise InvalidRedemptionError("redemption points must be positive")
        if kind is RedemptionType.AIRLINE_MILES:
            if (when - member.join_date).days < 90:
                raise InvalidRedemptionError("members must be at least 90 days old to redeem miles")
            if points < 1000 or points % 500:
                raise InvalidRedemptionError("miles require at least 1,000 points in multiples of 500")
            value: int | Decimal = points
        elif kind is RedemptionType.VOUCHER:
            if points < 2000:
                raise InvalidRedemptionError("vouchers require at least 2,000 points")
            value = Decimal(points) * Decimal("0.35")
        elif kind is RedemptionType.STATEMENT_CREDIT:
            if points < 500:
                raise InvalidRedemptionError("statement credit requires at least 500 points")
            value = Decimal(points) * Decimal("0.25")
        else:
            raise InvalidRedemptionError("unsupported redemption type")
        self.ledger.settle_due(when)
        self.ledger.redeem(member_id, points, redemption_id, when)
        result = Redemption(redemption_id, member_id, kind, points, when, value)
        self.redemptions[redemption_id] = result
        return result


@dataclass
class _Dispute:
    member_id: str
    transaction_id: str
    frozen: list[tuple[str, int]]
    disputed_on: date
    resolved: bool = False
    resolved_for_member: bool | None = None


class DisputeService:
    def __init__(self, processor) -> None:
        self.processor = processor
        self.disputes: dict[str, _Dispute] = {}

    def dispute(self, dispute_id: str, member_id: str, transaction_id: str, when: date) -> None:
        if dispute_id in self.disputes:
            raise DisputeError(f"duplicate dispute id: {dispute_id}")
        processed = self.processor.transactions.get(transaction_id)
        if (
            not processed
            or processed.transaction.member_id != member_id
            or processed.transaction.transaction_type is not TransactionType.PURCHASE
        ):
            raise DisputeError("dispute must reference a member purchase")
        if when < processed.transaction.transaction_date:
            raise DisputeError("dispute date cannot precede purchase date")
        for existing in self.disputes.values():
            if existing.transaction_id == transaction_id and (
                not existing.resolved or existing.resolved_for_member is False
            ):
                raise DisputeError("transaction already has an open or clawed-back dispute")

        frozen: list[tuple[str, int]] = []
        associated = [
            lot
            for lot in self.processor.ledger.lots.values()
            if lot.member_id == member_id and lot.original_earning_transaction == transaction_id
        ]
        for lot in associated:
            points = lot.remaining_points - lot.frozen_points
            if points:
                self.processor.ledger.freeze(lot.lot_id, points, dispute_id, when)
                frozen.append((lot.lot_id, points))
        self.disputes[dispute_id] = _Dispute(member_id, transaction_id, frozen, when)

    def resolve(self, dispute_id: str, for_member: bool, when: date) -> int:
        state = self.disputes.get(dispute_id)
        if not state:
            raise DisputeError("dispute not found")
        if state.resolved:
            raise DisputeError("dispute has already been resolved")
        if when < state.disputed_on:
            raise DisputeError("resolution date cannot precede dispute date")

        if for_member:
            for lot_id, points in state.frozen:
                lot = self.processor.ledger.lots[lot_id]
                if lot.frozen_points:
                    self.processor.ledger.unfreeze(lot_id, min(points, lot.frozen_points), dispute_id, when)
            reversed_points = 0
        else:
            purchase = self.processor._purchases[state.transaction_id]
            original = purchase.result.transaction
            remaining_amount = original.amount - purchase.refunded_amount
            if remaining_amount > Decimal("0"):
                # BR-10: Resolved against member applies refund clawback at historical tier
                # and reduces net spend for card-year milestones and rolling tier checks.
                refund = Transaction(
                    f"resolve:{dispute_id}",
                    state.member_id,
                    when,
                    remaining_amount,
                    transaction_type=TransactionType.REFUND,
                    reference_transaction_id=original.transaction_id,
                )
                purchase.refunded_amount = original.amount
                reversed_points = self.processor._reverse_purchase_points(purchase, refund)
                member = self.processor.members.get(state.member_id)
                self.processor.transactions[refund.transaction_id] = ProcessedTransaction(
                    refund,
                    member.tier,
                    0,
                    0,
                    0,
                    reversed_points=reversed_points,
                )
                original_card_year = card_year_start(
                    original.transaction_date, member.card_year_start_date
                )
                self.processor._update_milestones(member, when, original_card_year)
            else:
                reversed_points = 0
            # Release any residual frozen milestone lots tied to this purchase if still frozen.
            for lot_id, points in state.frozen:
                lot = self.processor.ledger.lots[lot_id]
                if lot.frozen_points:
                    self.processor.ledger.unfreeze(lot_id, min(points, lot.frozen_points), dispute_id, when)

        state.resolved = True
        state.resolved_for_member = for_member
        return reversed_points


class TransferService:
    def __init__(self, members, ledger) -> None:
        self.members, self.ledger = members, ledger
        self._annual_transfers: dict[tuple[str, date], int] = {}
        self.transfer_ids: set[str] = set()

    def transfer(self, transfer_id: str, sender_id: str, recipient_id: str, points: int, when: date) -> int:
        if transfer_id in self.transfer_ids:
            raise TransferError(f"duplicate transfer id: {transfer_id}")
        if sender_id == recipient_id:
            raise TransferError("sender and recipient must be distinct members")
        sender, recipient = self.members.get(sender_id), self.members.get(recipient_id)
        if sender.programme_id != recipient.programme_id:
            raise TransferError("members must belong to the same programme")
        if points <= 0:
            raise TransferError("transfer points must be positive")
        year = card_year_start(when, sender.card_year_start_date)
        used = self._annual_transfers.get((sender_id, year), 0)
        if used + points > 20000:
            raise TransferError("card-year transfer limit is 20,000 points")
        fee = int((Decimal(points) * Decimal("0.02")).to_integral_value(rounding=ROUND_CEILING))
        self.ledger.settle_due(when)
        candidates = sorted(
            (
                lot
                for lot in self.ledger.lots.values()
                if lot.member_id == sender_id
                and lot.settled
                and lot.expiry_date > when
                and lot.remaining_points > lot.frozen_points
            ),
            key=lambda lot: (lot.expiry_date, lot.earned_date, lot.lot_id),
        )
        if (
            sum(l.remaining_points - l.frozen_points for l in candidates) - self.ledger.debt(sender_id)
            < points + fee
        ):
            raise InsufficientPointsError("not enough eligible points for transfer and fee")
        left = points
        number = 0
        for lot in candidates:
            amount = min(left, lot.remaining_points - lot.frozen_points)
            if not amount:
                continue
            self.ledger.adjust(lot.lot_id, -amount, LedgerEntryType.TRANSFER_OUT, transfer_id, when)
            number += 1
            self.ledger.record_earning(
                PointLot(
                    f"TRANSFER-{transfer_id}-{number}",
                    recipient_id,
                    lot.original_earning_transaction,
                    amount,
                    0,
                    lot.earned_date,
                    lot.expiry_date,
                    lot.tier_at_earning,
                    True,
                    0,
                    lot.source_category,
                ),
                LedgerEntryType.TRANSFER_IN,
            )
            left -= amount
            if not left:
                break
        left = fee
        for lot in candidates:
            amount = min(left, lot.remaining_points - lot.frozen_points)
            if amount:
                self.ledger.adjust(lot.lot_id, -amount, LedgerEntryType.TRANSFER_FEE, transfer_id, when)
                left -= amount
            if not left:
                break
        self._annual_transfers[(sender_id, year)] = used + points
        self.transfer_ids.add(transfer_id)
        return fee
