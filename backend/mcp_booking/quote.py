"""Pure quote engine for MCP B — no I/O, fully unit-testable.

The quote is an itemized snapshot: rental line, one line per extra, optional
delivery fee, total. It is persisted on the booking (``quote_breakdown``
JSONB), so the record always shows exactly what the guest was quoted (PRD
FR-B3).
"""

from __future__ import annotations

from typing import Any


def build_quote(
    *,
    car_label: str,
    daily_rate_idr: int,
    days: int,
    extras: list[dict[str, Any]],
    delivery_fee_idr: int,
    location_name: str,
) -> dict[str, Any]:
    """Build the itemized quote. ``extras`` are catalog rows (price_type/price_idr)."""
    lines: list[dict[str, Any]] = [
        {"label": f"{car_label} rental × {days} day(s)", "amount_idr": daily_rate_idr * days}
    ]
    for extra in extras:
        if extra["price_type"] == "per_day":
            lines.append(
                {"label": f"{extra['name']} × {days} day(s)", "amount_idr": extra["price_idr"] * days}
            )
        else:
            lines.append({"label": extra["name"], "amount_idr": extra["price_idr"]})
    if delivery_fee_idr > 0:
        lines.append(
            {"label": f"Delivery / pickup at {location_name}", "amount_idr": delivery_fee_idr}
        )
    return {
        "currency": "IDR",
        "lines": lines,
        "total_idr": sum(line["amount_idr"] for line in lines),
    }
