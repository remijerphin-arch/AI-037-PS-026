"""Required monthly batch order and deterministic member statements."""

from dataclasses import dataclass
from datetime import date

from loyalty.models.enums import LedgerEntryType, Tier


@dataclass(frozen=True)
class Statement:
    member_id: str
    statement_month: date
    opening_balance: int
    earned_points: int
    earned_points_by_bucket: tuple[tuple[str, int], ...]
    milestone_bonuses: int
    expired_points: int
    redeemed_points: int
    transferred_points: int
    transfer_fees: int
    clawed_back_points: int
    closing_balance: int
    tier: str
    tier_history: tuple[tuple[str, str, str], ...]
    transferred_in_points: int = 0
    milestone_reversals: int = 0

    def as_dict(self) -> dict[str, object]:
        return self.__dict__.copy()


class MonthlyJob:
    def __init__(self, members, ledger, processor, tiers) -> None:
        self.members, self.ledger, self.processor, self.tiers = members, ledger, processor, tiers
        self.statements: dict[tuple[str, date], Statement] = {}

    def run(self, month: date) -> list[Statement]:
        if month.day != 1:
            raise ValueError("monthly processing must run on the first day")
        transactions = [item.transaction for item in self.processor.transactions.values()]
        # The order here is a business rule (BR-12): tiers, then expiry, then statements.
        for member in self.members.all():
            self.tiers.evaluate(member, month, transactions)
        self.ledger.settle_due(month)
        platinum = {member.member_id for member in self.members.all() if member.tier is Tier.PLATINUM}
        self.ledger.expire(month, platinum)
        return [self.generate_statement(member.member_id, month) for member in self.members.all()]

    def generate_statement(self, member_id: str, month: date) -> Statement:
        member = self.members.get(member_id)
        if month.day != 1:
            raise ValueError("statement month must be the first day of the month")
        entries = [e for e in self.ledger.entries if e.member_id == member_id]
        in_month = [e for e in entries if e.occurred_on.year == month.year and e.occurred_on.month == month.month]
        prior = [e for e in entries if e.occurred_on < month]
        # DEBT_OFFSET only moves points into the clawback liability, so it is
        # excluded from the logical member balance shown on statements.
        logical = lambda rows: sum(e.points_delta for e in rows if e.entry_type is not LedgerEntryType.DEBT_OFFSET)
        opening = logical(prior)
        closing = opening + logical(in_month)
        total = lambda kind: sum(abs(e.points_delta) for e in in_month if e.entry_type is kind)
        buckets: dict[str, int] = {}
        for entry in in_month:
            if entry.entry_type is LedgerEntryType.EARN:
                bucket = self.ledger.lots[entry.lot_id].source_category.value
                buckets[bucket] = buckets.get(bucket, 0) + entry.points_delta
        statement = Statement(
            member_id,
            month,
            opening,
            total(LedgerEntryType.EARN),
            tuple(sorted(buckets.items())),
            total(LedgerEntryType.MILESTONE_EARN),
            total(LedgerEntryType.EXPIRY),
            total(LedgerEntryType.REDEMPTION),
            total(LedgerEntryType.TRANSFER_OUT),
            total(LedgerEntryType.TRANSFER_FEE),
            total(LedgerEntryType.REFUND_ADJUSTMENT) + total(LedgerEntryType.CLAWBACK_DEBT),
            closing,
            member.tier.value,
            tuple((h.effective_date.isoformat(), h.tier.value, h.reason) for h in member.tier_history),
            transferred_in_points=total(LedgerEntryType.TRANSFER_IN),
            milestone_reversals=total(LedgerEntryType.MILESTONE_REVERSAL),
        )
        self.statements[(member_id, month)] = statement
        return statement
