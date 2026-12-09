"""Monthly tier evaluation based on trailing twelve-month net spend."""

from datetime import date
from decimal import Decimal
from typing import Iterable

from loyalty.models.enums import Tier, TransactionType
from loyalty.models.member import Member, TierHistoryEntry
from loyalty.models.transaction import Transaction
from loyalty.rules.dates import add_months
from loyalty.rules.spend import net_spend


TIER_THRESHOLDS = {
    Tier.SILVER: Decimal("0"),
    Tier.GOLD: Decimal("250000"),
    Tier.PLATINUM: Decimal("600000"),
}


class TierManager:
    def __init__(self, ledger=None) -> None:
        self._last_evaluation: dict[str, date] = {}
        self.ledger = ledger

    def evaluate(self, member: Member, evaluation_date: date, transactions: Iterable[Transaction]) -> Tier:
        if evaluation_date.day != 1:
            raise ValueError("tier evaluations must occur on the first day of a month")
        if evaluation_date < member.join_date:
            raise ValueError("tier evaluation cannot precede member registration")
        last_date = self._last_evaluation.get(member.member_id)
        if last_date == evaluation_date:
            return member.tier
        if last_date and evaluation_date < last_date:
            raise ValueError("tier evaluations must be chronological")
        if last_date and evaluation_date != add_months(last_date, 1):
            member.demotion_streak = 0

        window_start = add_months(evaluation_date, -12)
        spend = net_spend(transactions, member.member_id, window_start, evaluation_date)
        target_tier = self._tier_for_spend(spend)
        previous_tier = member.tier
        tier_order = {Tier.SILVER: 0, Tier.GOLD: 1, Tier.PLATINUM: 2}
        if tier_order[target_tier] > tier_order[member.tier]:
            member.tier = target_tier
            member.demotion_streak = 0
            reason = "spend promotion"
        elif tier_order[target_tier] < tier_order[member.tier]:
            member.demotion_streak += 1
            if member.demotion_streak >= 3:
                member.tier = target_tier
                member.demotion_streak = 0
                reason = "three consecutive evaluations below threshold"
            else:
                reason = "demotion grace period"
        else:
            member.demotion_streak = 0
            reason = "threshold maintained"

        if member.tier is not previous_tier:
            member.tier_history.append(TierHistoryEntry(evaluation_date, member.tier, reason))
            if previous_tier is Tier.PLATINUM and member.tier is not Tier.PLATINUM and self.ledger:
                # Platinum-earned, still-held points get a new 36-month clock.
                for lot in self.ledger.lots.values():
                    if lot.member_id == member.member_id and lot.tier_at_earning is Tier.PLATINUM and lot.remaining_points:
                        lot.expiry_date = add_months(evaluation_date, 36)
        self._last_evaluation[member.member_id] = evaluation_date
        return member.tier

    @staticmethod
    def _tier_for_spend(spend: Decimal) -> Tier:
        if spend >= TIER_THRESHOLDS[Tier.PLATINUM]:
            return Tier.PLATINUM
        if spend >= TIER_THRESHOLDS[Tier.GOLD]:
            return Tier.GOLD
        return Tier.SILVER
