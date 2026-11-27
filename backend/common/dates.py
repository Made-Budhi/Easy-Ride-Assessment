"""Date helpers.

Easy Rent Bali rentals are quoted in Bali local calendar dates (WITA, UTC+8).
All MCP tool boundaries accept ``YYYY-MM-DD`` strings (LLM-friendly) and
validate them here. Availability semantics are half-open ``[pickup, return)``
intervals, mirroring the SQL exclusion constraint that guards double-booking.
"""

from __future__ import annotations

from datetime import date, datetime

DATE_FMT = "%Y-%m-%d"


class DateValidationError(ValueError):
    """Raised when an input date or rental window is invalid."""


def parse_date(value: str, field: str = "date") -> date:
    try:
        return datetime.strptime(value, DATE_FMT).date()
    except (TypeError, ValueError):
        raise DateValidationError(
            f"{field} must be a date in YYYY-MM-DD format, got: {value!r}"
        ) from None


def ensure_valid_window(pickup: date, return_date: date) -> int:
    """Validate pickup < return and return the number of rental days."""
    days = (return_date - pickup).days
    if days <= 0:
        raise DateValidationError(
            f"return_date ({return_date.isoformat()}) must be after pickup_date ({pickup.isoformat()})"
        )
    return days


def ranges_overlap(a_start: date, a_end: date, b_start: date, b_end: date) -> bool:
    """Half-open [start, end) interval overlap test (pure, unit-tested)."""
    return a_start < b_end and a_end > b_start
