"""Merchant-category mapping, partner-flag resolution, and batch CSV loaders."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TextIO

from loyalty.exceptions import DuplicateMerchantError, MerchantNotFoundError
from loyalty.models.enums import MerchantCategory, Tier
from loyalty.models.member import Member
from loyalty.rules.points import EXCLUDED_CATEGORIES
from loyalty.services.members import MemberRegistry


def parse_bool_flag(raw: str | bool) -> bool:
    """Parse explicit boolean partner flags from CLI tokens or CSV columns."""
    if isinstance(raw, bool):
        return raw
    normalized = raw.strip().lower()
    if normalized in {"true", "1", "yes", "y", "partner"}:
        return True
    if normalized in {"false", "0", "no", "n", "non_partner", ""}:
        return False
    raise ValueError(f"invalid boolean partner flag: {raw!r}")


@dataclass(frozen=True)
class MerchantProfile:
    """Maps a merchant identifier to its base category and co-brand partner status."""

    merchant_id: str
    category: MerchantCategory
    is_partner: bool = False
    name: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.merchant_id, str) or not self.merchant_id.strip():
            raise ValueError("merchant_id must be a non-empty string")
        cleaned_id = self.merchant_id.strip()
        object.__setattr__(self, "merchant_id", cleaned_id)
        if not isinstance(self.category, MerchantCategory):
            raise ValueError("category must be a MerchantCategory")
        if not isinstance(self.is_partner, bool):
            raise ValueError("is_partner must be a boolean")
        if self.category is MerchantCategory.PARTNER and not self.is_partner:
            object.__setattr__(self, "is_partner", True)
        cleaned_name = self.name.strip() if isinstance(self.name, str) and self.name.strip() else cleaned_id
        object.__setattr__(self, "name", cleaned_name)

    @property
    def effective_category(self) -> MerchantCategory:
        """Resolve BR-01 earning category, preserving zero-earn exclusions."""
        if self.category in EXCLUDED_CATEGORIES:
            return self.category
        if self.is_partner:
            return MerchantCategory.PARTNER
        return self.category


class MerchantDirectory:
    """In-memory merchant-category map used during spend ingestion."""

    def __init__(self) -> None:
        self._merchants: dict[str, MerchantProfile] = {}

    def register(self, merchant: MerchantProfile) -> MerchantProfile:
        key = merchant.merchant_id.upper()
        if key in self._merchants:
            raise DuplicateMerchantError(f"merchant already exists: {merchant.merchant_id}")
        self._merchants[key] = merchant
        return merchant

    def get(self, merchant_id: str) -> MerchantProfile:
        key = merchant_id.strip().upper()
        try:
            return self._merchants[key]
        except KeyError as error:
            raise MerchantNotFoundError(f"merchant not found: {merchant_id}") from error

    def all(self) -> tuple[MerchantProfile, ...]:
        return tuple(self._merchants.values())

    def resolve_category(
        self, category_or_merchant: str, *, partner_flag: bool | None = None
    ) -> MerchantCategory:
        """Resolve either a direct MerchantCategory name or a mapped merchant_id."""
        token = category_or_merchant.strip()
        if not token:
            raise ValueError("category or merchant_id cannot be empty")
        upper = token.upper()

        if upper in MerchantCategory.__members__:
            base_category = MerchantCategory(upper)
            if partner_flag and base_category not in EXCLUDED_CATEGORIES:
                return MerchantCategory.PARTNER
            return base_category

        merchant = self.get(token)
        effective = merchant.effective_category
        if partner_flag is True and effective not in EXCLUDED_CATEGORIES:
            return MerchantCategory.PARTNER
        if partner_flag is False and merchant.category is not MerchantCategory.PARTNER:
            return merchant.category
        return effective

    def load_csv(self, source: str | Path | TextIO) -> list[MerchantProfile]:
        """Load merchant mappings from CSV (`merchant_id,category,is_partner[,name]`)."""
        if isinstance(source, (str, Path)):
            with Path(source).open("r", encoding="utf-8", newline="") as handle:
                return self._read_csv_stream(handle)
        return self._read_csv_stream(source)

    def _read_csv_stream(self, stream: TextIO) -> list[MerchantProfile]:
        loaded: list[MerchantProfile] = []
        reader = csv.DictReader(
            line for line in stream if line.strip() and not line.lstrip().startswith("#")
        )
        for row in reader:
            merchant = MerchantProfile(
                merchant_id=row["merchant_id"],
                category=MerchantCategory(row["category"].strip().upper()),
                is_partner=parse_bool_flag(row.get("is_partner", "false")),
                name=row.get("name", "") or "",
            )
            self.register(merchant)
            loaded.append(merchant)
        return loaded


def load_members_csv(registry: MemberRegistry, source: str | Path | TextIO) -> list[Member]:
    """Load member registrations from a CSV file into ``registry``."""
    if isinstance(source, (str, Path)):
        with Path(source).open("r", encoding="utf-8", newline="") as handle:
            return _read_members_stream(registry, handle)
    return _read_members_stream(registry, source)


def _read_members_stream(registry: MemberRegistry, stream: TextIO) -> list[Member]:
    loaded: list[Member] = []
    reader = csv.DictReader(
        line for line in stream if line.strip() and not line.lstrip().startswith("#")
    )
    for row in reader:
        join_dt = date.fromisoformat(row["join_date"].strip())
        card_year_raw = (row.get("card_year_start") or row.get("card_year_start_date") or "").strip()
        card_year_dt = date.fromisoformat(card_year_raw) if card_year_raw else join_dt
        programme = (row.get("programme_id") or "DEFAULT").strip() or "DEFAULT"
        member = Member(
            member_id=row["member_id"].strip(),
            join_date=join_dt,
            initial_tier=Tier((row.get("initial_tier") or row["tier"]).strip().upper()),
            partner_membership_id=(
                row.get("partner_membership_id") or row["partner_id"]
            ).strip(),
            card_variant=row["card_variant"].strip(),
            card_year_start_date=card_year_dt,
            programme_id=programme,
        )
        registry.register(member)
        loaded.append(member)
    return loaded
