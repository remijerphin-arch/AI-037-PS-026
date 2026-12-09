"""Transaction processing, category caps, refunds, and card-year milestones."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_FLOOR

from loyalty.exceptions import DuplicateTransactionError, InvalidTransactionError
from loyalty.ledger.ledger import Ledger
from loyalty.models.enums import LedgerEntryType, MerchantCategory, TransactionType
from loyalty.models.ledger import PointLot
from loyalty.models.member import Member
from loyalty.models.transaction import ProcessedTransaction, Transaction
from loyalty.rules.dates import add_months, card_year_start
from loyalty.rules.points import calculate_earn
from loyalty.rules.spend import net_spend
from loyalty.services.members import MemberRegistry


MILESTONES = ((Decimal("100000"), 2000), (Decimal("300000"), 5000))


@dataclass
class _PurchaseState:
    result: ProcessedTransaction
    refunded_amount: Decimal = Decimal("0")
    points_reversed: int = 0


@dataclass
class _MilestoneState:
    lot_id: str
    points: int
    credited_on: date
    revoked: bool = False


class TransactionProcessor:
    def __init__(self, members: MemberRegistry, ledger: Ledger, monthly_category_cap: int = 10000) -> None:
        if monthly_category_cap < 0:
            raise ValueError("monthly_category_cap cannot be negative")
        self.members = members
        self.ledger = ledger
        self.monthly_category_cap = monthly_category_cap
        self.transactions: dict[str, ProcessedTransaction] = {}
        self._category_points: dict[tuple[str, int, int], int] = {}
        self._purchases: dict[str, _PurchaseState] = {}
        self._milestones: dict[tuple[str, date, Decimal], _MilestoneState] = {}

    def process(self, transaction: Transaction) -> ProcessedTransaction:
        if transaction.transaction_id in self.transactions:
            raise DuplicateTransactionError(f"transaction already processed: {transaction.transaction_id}")
        member = self.members.get(transaction.member_id)
        if transaction.transaction_date < member.join_date:
            raise InvalidTransactionError("transaction date cannot precede member registration")
        if transaction.transaction_type is TransactionType.REFUND:
            return self._process_refund(member, transaction)
        return self._process_purchase(member, transaction)

    def _process_purchase(self, member: Member, transaction: Transaction) -> ProcessedTransaction:
        tier_used = member.tier
        breakdown = calculate_earn(transaction, tier_used)
        cap_key = (member.member_id, transaction.transaction_date.year, transaction.transaction_date.month)
        used_category_points = self._category_points.get(cap_key, 0)
        cap_room = max(0, self.monthly_category_cap - used_category_points)
        accelerated_points = min(breakdown.accelerated_points, cap_room)
        awarded_points = breakdown.base_points + accelerated_points
        lot_id: str | None = None
        if awarded_points:
            lot_id = f"LOT-{transaction.transaction_id}"
            self.ledger.record_earning(
                PointLot(
                    lot_id=lot_id,
                    member_id=member.member_id,
                    original_earning_transaction=transaction.transaction_id,
                    earned_points=awarded_points,
                    remaining_points=0,
                    earned_date=transaction.transaction_date,
                    expiry_date=add_months(transaction.transaction_date.replace(day=1), 36),
                    tier_at_earning=tier_used,
                    settled=False,
                    frozen_points=0,
                    source_category=transaction.category,
                )
            )
        if transaction.category in (MerchantCategory.PARTNER, MerchantCategory.ONLINE):
            self._category_points[cap_key] = used_category_points + accelerated_points
        result = ProcessedTransaction(
            transaction,
            tier_used,
            breakdown.base_points,
            accelerated_points,
            awarded_points,
            lot_id=lot_id,
        )
        self.transactions[transaction.transaction_id] = result
        self._purchases[transaction.transaction_id] = _PurchaseState(result)
        self.ledger.settle_due(transaction.transaction_date)
        self._update_milestones(member, transaction.transaction_date)
        return result

    def _process_refund(self, member: Member, transaction: Transaction) -> ProcessedTransaction:
        original_id = transaction.reference_transaction_id
        purchase_state = self._purchases.get(original_id or "")
        if purchase_state is None or purchase_state.result.transaction.member_id != member.member_id:
            raise InvalidTransactionError("refund must reference a purchase by the same member")
        original = purchase_state.result.transaction
        if not 0 <= (transaction.transaction_date - original.transaction_date).days <= 90:
            raise InvalidTransactionError("refund must be within 90 days of the original spend")
        if purchase_state.refunded_amount + transaction.amount > original.amount:
            raise InvalidTransactionError("refund amount exceeds the unrefunded purchase amount")

        purchase_state.refunded_amount += transaction.amount
        reversed_points = self._reverse_purchase_points(purchase_state, transaction)
        result = ProcessedTransaction(
            transaction,
            member.tier,
            0,
            0,
            0,
            reversed_points=reversed_points,
        )
        self.transactions[transaction.transaction_id] = result
        original_card_year = card_year_start(original.transaction_date, member.card_year_start_date)
        self._update_milestones(member, transaction.transaction_date, original_card_year)
        self.ledger.settle_due(transaction.transaction_date)
        return result

    def _reverse_purchase_points(self, state: _PurchaseState, refund: Transaction) -> int:
        lot_id = state.result.lot_id
        if lot_id is None:
            return 0
        target_reversal = int(
            (Decimal(state.result.awarded_points) * state.refunded_amount / state.result.transaction.amount)
            .to_integral_value(rounding=ROUND_FLOOR)
        )
        requested = max(0, target_reversal - state.points_reversed)
        lot = self.ledger.lots[lot_id]
        actual = min(requested, lot.remaining_points)
        if actual:
            frozen_released = min(lot.frozen_points, actual)
            self.ledger.adjust(
                lot_id,
                -actual,
                LedgerEntryType.REFUND_ADJUSTMENT,
                refund.transaction_id,
                refund.transaction_date,
                frozen_delta=-frozen_released,
                allow_frozen=True,
            )
            state.points_reversed += actual
        shortfall = requested - actual
        if shortfall:
            self.ledger.record_clawback_debt(
                state.result.transaction.member_id, shortfall, refund.transaction_id, refund.transaction_date
            )
        return requested

    def _update_milestones(
        self, member: Member, as_of: date, year_start: date | None = None
    ) -> None:
        year_start = year_start or card_year_start(as_of, member.card_year_start_date)
        spend = net_spend(
            (processed.transaction for processed in self.transactions.values()),
            member.member_id,
            year_start,
            add_months(year_start, 12),
        )
        for threshold, bonus_points in MILESTONES:
            key = (member.member_id, year_start, threshold)
            state = self._milestones.get(key)
            if state is None and spend >= threshold:
                trigger_id = next(
                    processed.transaction.transaction_id
                    for processed in reversed(tuple(self.transactions.values()))
                    if processed.transaction.member_id == member.member_id
                )
                lot_id = f"MILESTONE-{member.member_id}-{year_start.isoformat()}-{int(threshold)}"
                self.ledger.record_earning(
                    PointLot(
                        lot_id=lot_id,
                        member_id=member.member_id,
                        original_earning_transaction=trigger_id,
                        earned_points=bonus_points,
                        remaining_points=0,
                        earned_date=as_of,
                        expiry_date=add_months(as_of.replace(day=1), 36),
                        tier_at_earning=member.tier,
                        settled=False,
                        frozen_points=0,
                        source_category=MerchantCategory.BASE,
                    )
                )
                self._milestones[key] = _MilestoneState(lot_id, bonus_points, as_of)
            elif state is not None and not state.revoked and spend < threshold:
                lot = self.ledger.lots[state.lot_id]
                within_window = 0 <= (as_of - state.credited_on).days <= 30
                unpaid = not lot.settled and lot.remaining_points == state.points and lot.frozen_points == 0
                if within_window and unpaid:
                    self.ledger.adjust(
                        state.lot_id,
                        -state.points,
                        LedgerEntryType.MILESTONE_REVERSAL,
                        f"refund:{as_of.isoformat()}",
                        as_of,
                        allow_frozen=True,
                    )
                    state.revoked = True

    def net_spend(self, member_id: str, start: date, end: date) -> Decimal:
        return net_spend(
            (processed.transaction for processed in self.transactions.values()), member_id, start, end
        )

    def available_balance(self, member_id: str, as_of: date) -> int:
        self.members.get(member_id)
        self.ledger.settle_due(as_of)
        return self.ledger.available_balance(member_id)
