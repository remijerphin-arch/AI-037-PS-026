"""Closed vocabularies used by the loyalty domain."""

from enum import Enum


class Tier(str, Enum):
    SILVER = "SILVER"
    GOLD = "GOLD"
    PLATINUM = "PLATINUM"


class MerchantCategory(str, Enum):
    BASE = "BASE"
    PARTNER = "PARTNER"
    ONLINE = "ONLINE"
    FUEL = "FUEL"
    RENT = "RENT"
    WALLET_LOAD = "WALLET_LOAD"
    EMI_CONVERSION = "EMI_CONVERSION"
    GOVERNMENT = "GOVERNMENT"


class TransactionType(str, Enum):
    PURCHASE = "PURCHASE"
    REFUND = "REFUND"


class RedemptionType(str, Enum):
    AIRLINE_MILES = "AIRLINE_MILES"
    VOUCHER = "VOUCHER"
    STATEMENT_CREDIT = "STATEMENT_CREDIT"


class LedgerEntryType(str, Enum):
    EARN = "EARN"
    MILESTONE_EARN = "MILESTONE_EARN"
    REDEMPTION = "REDEMPTION"
    MILESTONE_REVERSAL = "MILESTONE_REVERSAL"
    REFUND_ADJUSTMENT = "REFUND_ADJUSTMENT"
    EXPIRY = "EXPIRY"
    FREEZE = "FREEZE"
    UNFREEZE = "UNFREEZE"
    TRANSFER_OUT = "TRANSFER_OUT"
    TRANSFER_IN = "TRANSFER_IN"
    TRANSFER_FEE = "TRANSFER_FEE"
    CLAWBACK_DEBT = "CLAWBACK_DEBT"
    DEBT_OFFSET = "DEBT_OFFSET"
