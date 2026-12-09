"""Validated purchase and refund events."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from loyalty.models.enums import MerchantCategory, Tier, TransactionType


@dataclass(frozen=True)
class Transaction:
    transaction_id: str
    member_id: str
    transaction_date: date
    amount: Decimal
    category: MerchantCategory = MerchantCategory.BASE
    transaction_type: TransactionType = TransactionType.PURCHASE
    reference_transaction_id: str | None = None

    def __post_init__(self) -> None:
        for field_name in ("transaction_id", "member_id"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")
            object.__setattr__(self, field_name, value.strip())
        if not isinstance(self.transaction_date, date):
            raise ValueError("transaction_date must be a date")
        if isinstance(self.amount, float):
            raise ValueError("amount must not be a float; use Decimal or an exact string")
        try:
            normalized_amount = Decimal(self.amount)
        except (InvalidOperation, TypeError, ValueError) as error:
            raise ValueError("amount must be a valid decimal number") from error
        if not normalized_amount.is_finite() or normalized_amount <= 0:
            raise ValueError("amount must be a finite positive amount")
        object.__setattr__(self, "amount", normalized_amount)
        if not isinstance(self.category, MerchantCategory):
            raise ValueError("category must be a MerchantCategory")
        if not isinstance(self.transaction_type, TransactionType):
            raise ValueError("transaction_type must be a TransactionType")
        if self.transaction_type is TransactionType.REFUND:
            if not isinstance(self.reference_transaction_id, str) or not self.reference_transaction_id.strip():
                raise ValueError("refunds require a reference_transaction_id")
            object.__setattr__(self, "reference_transaction_id", self.reference_transaction_id.strip())
        elif self.reference_transaction_id is not None:
            raise ValueError("purchases cannot reference another transaction")


@dataclass(frozen=True)
class ProcessedTransaction:
    transaction: Transaction
    tier_used: Tier
    base_points: int
    accelerated_points: int
    awarded_points: int
    reversed_points: int = 0
    lot_id: str | None = None