from datetime import date
from decimal import Decimal

import pytest

from loyalty.models.enums import MerchantCategory, Tier
from loyalty.models.transaction import Transaction
from loyalty.rules.points import calculate_earn


def purchase(amount: str, category: MerchantCategory = MerchantCategory.BASE) -> Transaction:
    return Transaction("tx-1", "member-1", date(2025, 1, 1), Decimal(amount), category)


@pytest.mark.parametrize(
    ("amount", "expected"),
    [("99", 0), ("100", 1), ("199.99", 1), ("200", 2)],
)
def test_base_earn_floors_each_transaction(amount: str, expected: int) -> None:
    assert calculate_earn(purchase(amount), Tier.SILVER).total_points == expected


@pytest.mark.parametrize(
    ("category", "tier", "expected"),
    [
        (MerchantCategory.PARTNER, Tier.SILVER, 5),
        (MerchantCategory.ONLINE, Tier.SILVER, 2),
        (MerchantCategory.PARTNER, Tier.GOLD, 6),
        (MerchantCategory.ONLINE, Tier.PLATINUM, 3),
    ],
)
def test_category_rates_and_tier_multiplier(
    category: MerchantCategory, tier: Tier, expected: int
) -> None:
    assert calculate_earn(purchase("100", category), tier).total_points == expected


@pytest.mark.parametrize(
    "category",
    [
        MerchantCategory.FUEL,
        MerchantCategory.RENT,
        MerchantCategory.WALLET_LOAD,
        MerchantCategory.EMI_CONVERSION,
        MerchantCategory.GOVERNMENT,
    ],
)
def test_excluded_categories_earn_no_points(category: MerchantCategory) -> None:
    assert calculate_earn(purchase("100000", category), Tier.PLATINUM).total_points == 0


def test_calculation_separates_uncapped_base_and_acceleration() -> None:
    result = calculate_earn(purchase("100", MerchantCategory.PARTNER), Tier.SILVER)

    assert result.base_points == 1
    assert result.accelerated_points == 4