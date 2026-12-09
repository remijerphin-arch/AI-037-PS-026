"""Calendar operations used by card-year and points-expiry rules."""

import calendar
from datetime import date


def add_months(value: date, months: int) -> date:
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def card_year_start(as_of: date, first_card_year_start: date) -> date:
    if as_of < first_card_year_start:
        raise ValueError("date cannot be before the card-year start")
    years = as_of.year - first_card_year_start.year
    candidate = add_months(first_card_year_start, years * 12)
    if candidate > as_of:
        candidate = add_months(candidate, -12)
    return candidate