"""Pure points calculation for one purchase transaction."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_FLOOR

from loyalty.models.enums import MerchantCategory, Tier, TransactionType
from loyalty.models.transaction import Transaction


TIER_MULTIPLIERS = {
    Tier.SILVER: Decimal("1.0"),
    Tier.GOLD: Decimal("1.25"),
    Tier.PLATINUM: Decimal("1.5"),
}
POINTS_PER_HUNDRED = {
    MerchantCategory.BASE: 1,
    MerchantCategory.PARTNER: 5,
    MerchantCategory.ONLINE: 2,
}
EXCLUDED_CATEGORIES = frozenset(
    {
        MerchantCategory.FUEL,
        MerchantCategory.RENT,
        MerchantCategory.WALLET_LOAD,
        MerchantCategory.EMI_CONVERSION,
        MerchantCategory.GOVERNMENT,
    }
)


@dataclass(frozen=True)
class EarnBreakdown:
    base_points: int
    accelerated_points: int

    @property
    def total_points(self) -> int:
        return self.base_points + self.accelerated_points


def calculate_earn(transaction: Transaction, tier: Tier) -> EarnBreakdown:
    """Calculate uncapped base and category-accelerated points for one purchase."""
    if transaction.category in EXCLUDED_CATEGORIES:
        return EarnBreakdown(0, 0)
    if transaction.transaction_type is not TransactionType.PURCHASE:
        return EarnBreakdown(0, 0)

    spend_units = int((transaction.amount / Decimal("100")).to_integral_value(rounding=ROUND_FLOOR))
    multiplier = TIER_MULTIPLIERS[tier]
    base_points = int(
        (Decimal(spend_units) * multiplier).to_integral_value(rounding=ROUND_FLOOR)
    )
    total_rate = POINTS_PER_HUNDRED.get(transaction.category, 1)
    total_points = int(
        (Decimal(spend_units * total_rate) * multiplier).to_integral_value(rounding=ROUND_FLOOR)
    )
    return EarnBreakdown(base_points, max(0, total_points - base_points))