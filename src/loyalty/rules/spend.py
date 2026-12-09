"""Spend aggregation shared by tier and milestone rules."""

from datetime import date
from decimal import Decimal
from typing import Iterable

from loyalty.models.enums import TransactionType
from loyalty.models.transaction import Transaction


def net_spend(
    transactions: Iterable[Transaction], member_id: str, start: date, end: date
) -> Decimal:
    """Return purchase spend less refunds attributed to purchases in [start, end)."""
    member_transactions = [tx for tx in transactions if tx.member_id == member_id]
    purchases = {
        tx.transaction_id: tx
        for tx in member_transactions
        if tx.transaction_type is TransactionType.PURCHASE and start <= tx.transaction_date < end
    }
    gross = sum((tx.amount for tx in purchases.values()), Decimal("0"))
    refund_totals: dict[str, Decimal] = {}
    for transaction in member_transactions:
        if transaction.transaction_type is TransactionType.REFUND:
            reference = transaction.reference_transaction_id
            if reference in purchases:
                refund_totals[reference] = refund_totals.get(reference, Decimal("0")) + transaction.amount
    refunded = sum(
        (min(purchases[transaction_id].amount, amount) for transaction_id, amount in refund_totals.items()),
        Decimal("0"),
    )
    return max(Decimal("0"), gross - refunded)