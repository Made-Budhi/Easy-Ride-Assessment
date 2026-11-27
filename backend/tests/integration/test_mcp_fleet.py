"""MCP A integration tests — tools exercised through a real FastMCP in-memory
client against the real (seeded) database."""

import pytest
from fastmcp import Client

from mcp_booking import repo as booking_repo
from mcp_fleet.server import mcp as fleet_mcp
from tests.integration.conftest import TEST_SESSION, tool_data

pytestmark = pytest.mark.integration

# A window reserved for tests — far from any demo booking, so stray data in the
# shared dev database can never change these expectations.
FIND = {"pickup_date": "2027-06-01", "return_date": "2027-06-05"}


async def test_search_returns_seeded_cars():
    async with Client(fleet_mcp) as client:
        data = tool_data(await client.call_tool("search_available_cars", dict(FIND)))
    assert data["days"] == 4
    assert data["count"] >= 3
    ids = [car["id"] for car in data["cars"]]
    assert "toyota-avanza-2022" in ids


async def test_search_excludes_car_with_overlapping_booking():
    booking = await booking_repo.create_booking(
        car_id="mitsubishi-xpander-2023",
        pickup_date_str="2027-06-01",
        return_date_str="2027-06-05",
        pickup_location_code="KUTA_HUB",
        extra_ids=[],
        session_id=TEST_SESSION,
    )
    assert booking["booking_code"].startswith("ERB-")

    async with Client(fleet_mcp) as client:
        data = tool_data(await client.call_tool("search_available_cars", dict(FIND)))

    ids = [car["id"] for car in data["cars"]]
    assert "mitsubishi-xpander-2023" not in ids  # booked window → hidden
    assert "toyota-avanza-2022" in ids  # different car, same window → shown


async def test_estimated_total_is_rate_times_days():
    async with Client(fleet_mcp) as client:
        data = tool_data(await client.call_tool("search_available_cars", dict(FIND)))
    avanza = next(car for car in data["cars"] if car["id"] == "toyota-avanza-2022")
    assert avanza["estimated_total_idr"] == 200000 * 4


async def test_filters_seats_and_transmission():
    async with Client(fleet_mcp) as client:
        data = tool_data(
            await client.call_tool("search_available_cars", {**FIND, "min_seats": 7, "transmission": "auto"})
        )
    assert data["cars"], "expected at least one 7-seat auto"
    assert all(car["seats"] >= 7 and car["transmission"] == "auto" for car in data["cars"])


async def test_inverted_window_is_structured_error():
    async with Client(fleet_mcp) as client:
        data = tool_data(
            await client.call_tool("search_available_cars", {"pickup_date": "2026-12-24", "return_date": "2026-12-20"})
        )
    assert data["error"]["type"] == "invalid_dates"


async def test_garbage_date_is_structured_error():
    async with Client(fleet_mcp) as client:
        data = tool_data(
            await client.call_tool("search_available_cars", {"pickup_date": "tomorrow", "return_date": "2026-12-24"})
        )
    assert data["error"]["type"] == "invalid_dates"


async def test_extras_catalog_contents():
    async with Client(fleet_mcp) as client:
        data = tool_data(await client.call_tool("get_extras_catalog", {}))
    ids = {extra["id"] for extra in data["extras"]}
    assert {"driver", "child_seat", "surf_rack", "fuel_prepay"} <= ids
    driver = next(extra for extra in data["extras"] if extra["id"] == "driver")
    assert driver["price_type"] == "per_day" and driver["price_idr"] == 150000


async def test_get_car_details_and_not_found():
    async with Client(fleet_mcp) as client:
        found = tool_data(await client.call_tool("get_car_details", {"car_id": "toyota-avanza-2022"}))
        missing = tool_data(await client.call_tool("get_car_details", {"car_id": "ghost-car"}))
    assert found["car"]["make"] == "Toyota"
    assert missing["error"]["type"] == "car_not_found"
