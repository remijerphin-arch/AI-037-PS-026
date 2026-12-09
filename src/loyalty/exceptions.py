"""Domain-specific errors raised by loyalty services."""


class LoyaltyError(Exception):
    """Base class for expected business-rule failures."""


class DuplicateMemberError(LoyaltyError):
    pass


class DuplicateTransactionError(LoyaltyError):
    pass


class MemberNotFoundError(LoyaltyError):
    pass


class TransactionNotFoundError(LoyaltyError):
    pass


class InvalidTransactionError(LoyaltyError):
    pass


class InsufficientPointsError(LoyaltyError):
    pass


class InvalidRedemptionError(LoyaltyError):
    pass


class DisputeError(LoyaltyError):
    pass


class TransferError(LoyaltyError):
    pass


class DuplicateMerchantError(LoyaltyError):
    pass


class MerchantNotFoundError(LoyaltyError):
    pass

