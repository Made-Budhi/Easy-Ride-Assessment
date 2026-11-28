"""Unit tests for the MCP logging vocabulary (common/mcplog.py) — pure functions.

These render the ▶ intent and ◀ output lines the gateway and both MCP servers
emit; the tests pin the human-readable phrasings that make the logs legible.
"""

import pytest

from common.mcplog import describe_tool_args, normalize_result, summarize_tool_payload

# ------------------------------------------------- intent descriptions ---

def test_describe_search_with_window_and_filters():
    intent = describe_tool_args(
        "fleet__search_available_cars",
        {
            "pickup_date": "2026-12-22",
            "return_date": "2026-12-23",
            "min_seats": 7,
            "transmission": "auto",
            "max_daily_rate_idr": 400000,
            "location_code": "KUTA_HUB",
        },
    )
    assert "searching available cars 2026-12-22 → 2026-12-23 (1 day)" in intent
    assert "min_seats=7" in intent
    assert "transmission=auto" in intent
    assert "max_daily_rate=IDR 400,000" in intent
    assert "location=KUTA_HUB" in intent


def test_describe_create_booking_mentions_car_dates_location_extras():
    intent = describe_tool_args(
        "booking__create_booking",
        {
            "car_id": "toyota-avanza-2022",
            "pickup_date": "2026-12-22",
            "return_date": "2026-12-24",
            "pickup_location_code": "DPS_AIRPORT",
            "extra_ids": ["driver", "child_seat"],
        },
    )
    assert "creating booking" in intent
    assert "toyota-avanza-2022" in intent
    assert "2026-12-22 → 2026-12-24 (2 days)" in intent
    assert "DPS_AIRPORT" in intent
    assert "['driver', 'child_seat']" in intent


def test_describe_simple_lookups():
    assert "looking up booking ERB-7K3Q9Z" in describe_tool_args(
        "booking__get_booking", {"booking_code": "ERB-7K3Q9Z"}
    )
    assert "cancelling booking ERB-7K3Q9Z" in describe_tool_args(
        "booking__cancel_booking", {"booking_code": "ERB-7K3Q9Z"}
    )
    assert "chat session" in describe_tool_args("booking__get_session_bookings", {})
    assert "extras catalog" in describe_tool_args("fleet__get_extras_catalog", {})
    assert "pickup locations" in describe_tool_args("fleet__get_pickup_locations", {})
    assert "toyota-avanza-2022" in describe_tool_args(
        "fleet__get_car_details", {"car_id": "toyota-avanza-2022"}
    )


def test_describe_fallback_for_unknown_tool():
    intent = describe_tool_args("other__do_thing", {"a": 1})
    assert "other__do_thing" in intent
    assert "a=1" in intent
    assert describe_tool_args("other__do_thing", None) == "calling tool other__do_thing"


# ------------------------------------------------- output descriptions ---

SEARCH_PAYLOAD = {
    "days": 2,
    "count": 2,
    "cars": [
        {
            "id": "toyota-avanza-2022",
            "make": "Toyota",
            "model": "Avanza",
            "year": 2022,
            "daily_rate_idr": 350000,
            "estimated_total_idr": 700000,
            "image_emoji": "🚐",
        },
        {
            "id": "suzuka-ertiga-2023",
            "make": "Suzuki",
            "model": "Ertiga",
            "year": 2023,
            "daily_rate_idr": 400000,
            "estimated_total_idr": 800000,
            "image_emoji": "🚗",
        },
    ],
}


def test_summarize_search_lists_cars_prices_and_totals():
    summary = summarize_tool_payload("fleet__search_available_cars", SEARCH_PAYLOAD)
    assert "2 day(s)" in summary
    assert "2 car(s) available" in summary
    assert "Toyota Avanza 2022 @ IDR 350,000/day (est. IDR 700,000)" in summary
    assert "Suzuki Ertiga 2023" in summary


def test_summarize_search_empty():
    assert "no cars available" in summarize_tool_payload(
        "fleet__search_available_cars", {"days": 3, "count": 0, "cars": []}
    )


def test_summarize_booking_confirmation():
    payload = {
        "booking_code": "ERB-7K3Q9Z",
        "status": "confirmed",
        "car": {"id": "toyota-avanza-2022", "make": "Toyota", "model": "Avanza"},
        "pickup_date": "2026-12-22",
        "return_date": "2026-12-24",
        "days": 2,
        "pickup_location": {"code": "DPS_AIRPORT", "name": "DPS Airport"},
        "extras": [{"extra_id": "driver"}],
        "total_idr": 950000,
    }
    summary = summarize_tool_payload("booking__create_booking", payload)
    assert "confirmed · ERB-7K3Q9Z" in summary
    assert "Toyota Avanza" in summary
    assert "2026-12-22 → 2026-12-24 (2 day(s))" in summary
    assert "@ DPS_AIRPORT" in summary
    assert "extras: driver" in summary
    assert "total IDR 950,000" in summary


def test_summarize_structured_error():
    summary = summarize_tool_payload(
        "booking__create_booking",
        {"error": {"type": "car_unavailable", "message": "already booked 2026-12-20 → 2026-12-24"}},
    )
    assert summary.startswith("ERROR[car_unavailable]")
    assert "already booked" in summary


def test_summarize_extras_and_locations():
    extras = summarize_tool_payload(
        "fleet__get_extras_catalog",
        {"extras": [{"name": "Driver", "price_type": "per_day", "price_idr": 150000}]},
    )
    assert "1 extra(s)" in extras
    assert "Driver (per_day IDR 150,000)" in extras

    locations = summarize_tool_payload(
        "fleet__get_pickup_locations",
        {"locations": [{"code": "KUTA_HUB", "name": "Kuta Hub", "delivery_fee_idr": 0}]},
    )
    assert "KUTA_HUB (Kuta Hub, fee IDR 0)" in locations


def test_summarize_session_bookings_empty():
    assert "no bookings" in summarize_tool_payload("booking__get_session_bookings", {"bookings": []})


# ------------------------------------------------- result normalization ---

class _FakeToolResult:
    """Duck-typed FastMCP CallToolResult stand-in."""

    def __init__(self, data=None, content=()):
        self.data = data
        self.content = content


class _Block:
    def __init__(self, text):
        self.text = text


def test_normalize_result_prefers_structured_data():
    assert normalize_result(_FakeToolResult(data={"days": 2})) == {"days": 2}


def test_normalize_result_parses_json_text_blocks():
    result = _FakeToolResult(data=None, content=[_Block('{"count": 0}')])
    assert normalize_result(result) == {"count": 0}


def test_normalize_result_wraps_non_dict_json():
    result = _FakeToolResult(data=None, content=[_Block("[1, 2]")])
    assert normalize_result(result) == {"result": [1, 2]}


def test_normalize_result_empty():
    assert normalize_result(_FakeToolResult()) == {}


@pytest.mark.parametrize(
    "prefixed", ["fleet__search_available_cars", "search_available_cars"]
)
def test_descriptions_accept_prefixed_and_raw_names(prefixed):
    # the gateway passes prefixed names, the server middleware raw ones —
    # both must render the same intent
    intent = describe_tool_args(
        prefixed, {"pickup_date": "2026-12-22", "return_date": "2026-12-23"}
    )
    assert "searching available cars" in intent
    assert "car(s) available" in summarize_tool_payload(prefixed, SEARCH_PAYLOAD)
