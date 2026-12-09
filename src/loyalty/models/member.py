"""Member profile and tier history."""

from dataclasses import dataclass, field
from datetime import date

from loyalty.models.enums import Tier


@dataclass(frozen=True)
class TierHistoryEntry:
    effective_date: date
    tier: Tier
    reason: str


@dataclass
class Member:
    member_id: str
    join_date: date
    initial_tier: Tier
    partner_membership_id: str
    card_variant: str
    card_year_start_date: date
    programme_id: str = "DEFAULT"
    tier: Tier = field(init=False)
    tier_history: list[TierHistoryEntry] = field(init=False)
    demotion_streak: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        for field_name in ("member_id", "partner_membership_id", "card_variant", "programme_id"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")
            setattr(self, field_name, value.strip())
        if not isinstance(self.join_date, date) or isinstance(self.join_date, type(None)):
            raise ValueError("join_date must be a date")
        if not isinstance(self.card_year_start_date, date):
            raise ValueError("card_year_start_date must be a date")
        if self.card_year_start_date < self.join_date:
            raise ValueError("card_year_start_date cannot be before join_date")
        if not isinstance(self.initial_tier, Tier):
            raise ValueError("initial_tier must be a Tier")
        self.tier = self.initial_tier
        self.tier_history = [TierHistoryEntry(self.join_date, self.tier, "registration")]
