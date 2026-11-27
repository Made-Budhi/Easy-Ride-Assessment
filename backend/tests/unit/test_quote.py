"""Unit tests for the pure quote engine (PRD FR-B3)."""

from mcp_booking.quote import build_quote


def _extras():
    return [
        {"id": "driver", "name": "Driver", "price_type": "per_day", "price_idr": 150000},
        {"id": "fuel_prepay", "name": "Fuel prepay (full tank)", "price_type": "flat", "price_idr": 200000},
    ]


def test_itemized_quote_math():
    quote = build_quote(
        car_label="Toyota Avanza",
        daily_rate_idr=200000,
        days=3,
        extras=_extras(),
        delivery_fee_idr=100000,
        location_name="Ngurah Rai Airport (DPS)",
    )
    assert [line["amount_idr"] for line in quote["lines"]] == [600000, 450000, 200000, 100000]
    assert quote["total_idr"] == 1350000
    assert quote["currency"] == "IDR"
    assert any("Driver × 3 day(s)" in line["label"] for line in quote["lines"])
    assert any("DPS" in line["label"] for line in quote["lines"])


def test_zero_delivery_fee_omits_line():
    quote = build_quote(
        car_label="Honda Brio",
        daily_rate_idr=150000,
        days=2,
        extras=[],
        delivery_fee_idr=0,
        location_name="Kuta Hub",
    )
    assert len(quote["lines"]) == 1
    assert quote["total_idr"] == 300000


def test_flat_extra_not_multiplied_by_days():
    quote = build_quote(
        car_label="Honda Brio",
        daily_rate_idr=150000,
        days=5,
        extras=[
            {"id": "fuel_prepay", "name": "Fuel prepay (full tank)", "price_type": "flat", "price_idr": 200000}
        ],
        delivery_fee_idr=0,
        location_name="Kuta Hub",
    )
    assert quote["lines"][-1]["amount_idr"] == 200000
    assert quote["total_idr"] == 950000
