"""MCP B integration tests — the full write path through a real FastMCP
in-memory client: create, quote math, lookup, idempotent cancel, conflict."""

import pytest
from fastmcp import Client

from mcp_booking.server import mcp as booking_mcp
from tests.integration.conftest import OTHER_SESSION, TEST_SESSION, tool_data

pytestmark = pytest.mark.integration

BOOK_ARGS = {
    "car_id": "mitsubishi-xpander-2023",
    "pickup_date": "2026-12-20",
    "return_date": "2026-12-24",
    "pickup_location_code": "KUTA_HUB",
    "extra_ids": ["driver"],
    "session_id": str(TEST_SESSION),
}


async def test_create_booking_persists_with_itemized_quote():
    async with Client(booking_mcp) as client:
        booking = tool_data(await client.call_tool("create_booking", dict(BOOK_ARGS)))
    assert booking["booking_code"].startswith("ERB-")
    assert booking["status"] == "confirmed"
    # 250k × 4 days + driver 150k × 4 days, KUTA_HUB delivery fee = 0 (FR-B3)
    assert booking["total_idr"] == 250000 * 4 + 150000 * 4
    assert any("Driver" in line["label"] for line in booking["quote"]["lines"])


async def test_get_booking_roundtrip_with_extra_snapshot():
    async with Client(booking_mcp) as client:
        created = tool_data(await client.call_tool("create_booking", dict(BOOK_ARGS)))
        fetched = tool_data(await client.call_tool("get_booking", {"booking_code": created["booking_code"]}))
    assert fetched["booking_code"] == created["booking_code"]
    assert fetched["extras"][0]["extra_id"] == "driver"
    assert fetched["extras"][0]["price_idr_snapshot"] == 150000
    assert fetched["quote"]["total_idr"] == 1600000


async def test_cancel_is_idempotent_and_frees_dates():
    async with Client(booking_mcp) as client:
        created = tool_data(await client.call_tool("create_booking", dict(BOOK_ARGS)))
        cancelled = tool_data(await client.call_tool("cancel_booking", {"booking_code": created["booking_code"]}))
        assert cancelled["status"] == "cancelled"
        assert "already" not in cancelled["note"]
        repeat = tool_data(await client.call_tool("cancel_booking", {"booking_code": created["booking_code"]}))
        assert "already cancelled" in repeat["note"]  # FR-B4
        # dates are free again → same window can be booked (FR-A/B interplay)
        rebooked = tool_data(await client.call_tool("create_booking", dict(BOOK_ARGS)))
        assert rebooked["booking_code"].startswith("ERB-")


async def test_double_booking_returns_structured_conflict():
    async with Client(booking_mcp) as client:
        first = tool_data(await client.call_tool("create_booking", dict(BOOK_ARGS)))
        second = tool_data(await client.call_tool("create_booking", dict(BOOK_ARGS)))
    assert first["status"] == "confirmed"
    assert second["error"]["type"] == "car_unavailable"
    assert second["error"]["conflicting_booking_code"] == first["booking_code"]


async def test_touching_windows_do_not_conflict():
    """Same-day turnover: [20,24) then [24,28) must both be bookable."""
    async with Client(booking_mcp) as client:
        first = tool_data(await client.call_tool("create_booking", dict(BOOK_ARGS)))
        second = tool_data(
            await client.call_tool(
                "create_booking",
                {**BOOK_ARGS, "pickup_date": "2026-12-24", "return_date": "2026-12-28", "extra_ids": []},
            )
        )
    assert "error" not in second
    assert first["booking_code"] != second["booking_code"]


async def test_unknown_references_are_structured_errors():
    async with Client(booking_mcp) as client:
        bad_car = tool_data(await client.call_tool("create_booking", {**BOOK_ARGS, "car_id": "ghost"}))
        bad_location = tool_data(
            await client.call_tool("create_booking", {**BOOK_ARGS, "pickup_location_code": "MOON"})
        )
        bad_extra = tool_data(await client.call_tool("create_booking", {**BOOK_ARGS, "extra_ids": ["jetpack"]}))
        bad_dates = tool_data(
            await client.call_tool(
                "create_booking", {**BOOK_ARGS, "pickup_date": "2026-12-24", "return_date": "2026-12-20"}
            )
        )
    assert bad_car["error"]["type"] == "car_not_found"
    assert bad_location["error"]["type"] == "location_not_found"
    assert bad_extra["error"]["type"] == "extra_not_found"
    assert bad_dates["error"]["type"] == "invalid_dates"


async def test_session_bookings_scoped_to_session():
    async with Client(booking_mcp) as client:
        created = tool_data(await client.call_tool("create_booking", dict(BOOK_ARGS)))
        mine = tool_data(await client.call_tool("get_session_bookings", {"session_id": str(TEST_SESSION)}))
        other = tool_data(await client.call_tool("get_session_bookings", {"session_id": str(OTHER_SESSION)}))
    assert created["booking_code"] in [b["booking_code"] for b in mine["bookings"]]
    assert other["bookings"] == []
