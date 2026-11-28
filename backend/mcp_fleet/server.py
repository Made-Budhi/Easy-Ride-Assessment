"""MCP A — Easy Rent Bali Fleet Catalog Server (read-only).

Exposes fleet, extras, locations and availability to the LLM over MCP
(Streamable HTTP). The FastAPI backend is the MCP host/client; this server
is read-only by design AND by database role.

Run:    python -m mcp_fleet.server
Env:    DATABASE_URL_CATALOG   (catalog_ro DSN)
        MCP_FLEET_PORT         (default 8001)
Tools:  fleet__search_available_cars / get_car_details /
        get_extras_catalog / get_pickup_locations   (prefixed by the host)
"""

from __future__ import annotations

import logging
import os
from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from common import dates
from common.log import setup_logging
from common.mcplog import SERVER_LABELS, ToolCallLoggingMiddleware
from mcp_fleet import repo

log = logging.getLogger("mcp_fleet")

mcp = FastMCP(
    name="easyrent-fleet-catalog",
    instructions=(
        "Read-only catalog of Easy Rent Bali vehicles, add-on extras and pickup "
        "locations. Always check availability with search_available_cars before "
        "telling the guest a car is free, and quote only prices these tools "
        "return — never invent cars, rates or availability."
    ),
)
# server-side ▶/◀ line for every tool call (complements the host gateway's)
mcp.add_middleware(ToolCallLoggingMiddleware(SERVER_LABELS["fleet"], log))


def _error(error_type: str, message: str) -> dict:
    """Structured error the host LLM can read and act on (never raises)."""
    return {"error": {"type": error_type, "message": message}}


@mcp.tool
async def search_available_cars(
    pickup_date: Annotated[str, Field(description="Pickup date, YYYY-MM-DD (Bali local)")],
    return_date: Annotated[str, Field(description="Return date, YYYY-MM-DD (Bali local)")],
    min_seats: Annotated[int | None, Field(description="Minimum seats required, e.g. 7 for a family")] = None,
    transmission: Annotated[str | None, Field(description="'auto' or 'manual'")] = None,
    max_daily_rate_idr: Annotated[int | None, Field(description="Budget cap for the DAILY rate, in IDR")] = None,
    location_code: Annotated[
        str | None, Field(description="Home location code, e.g. KUTA_HUB (see get_pickup_locations)")
    ] = None,
) -> dict:
    """Search cars available for the entire [pickup_date, return_date) window.

    Returns each matching car with its daily rate and an estimated rental
    total for the window (rental only — extras and delivery fees not included).
    """
    try:
        pickup = dates.parse_date(pickup_date, "pickup_date")
        ret = dates.parse_date(return_date, "return_date")
        days = dates.ensure_valid_window(pickup, ret)
    except dates.DateValidationError as exc:
        return _error("invalid_dates", str(exc))
    if transmission not in (None, "auto", "manual"):
        return _error("invalid_transmission", "transmission must be 'auto' or 'manual'")
    try:
        cars = await repo.search_available_cars(
            pickup,
            ret,
            min_seats=min_seats,
            transmission=transmission,
            max_daily_rate_idr=max_daily_rate_idr,
            location_code=location_code,
        )
    except Exception:
        log.exception("search_available_cars failed")
        return _error("catalog_unavailable", "The fleet catalog is temporarily unavailable, please retry.")
    for car in cars:
        car["estimated_total_idr"] = car["daily_rate_idr"] * days
    return {"days": days, "count": len(cars), "cars": cars}


@mcp.tool
async def get_car_details(
    car_id: Annotated[str, Field(description="Car id from search_available_cars, e.g. 'toyota-avanza-2022'")],
) -> dict:
    """Full details of one car (rate, seats, transmission, home location)."""
    try:
        car = await repo.get_car(car_id)
    except Exception:
        log.exception("get_car_details failed")
        return _error("catalog_unavailable", "The fleet catalog is temporarily unavailable, please retry.")
    if car is None:
        return _error("car_not_found", f"No car with id {car_id!r}. Use search_available_cars to list cars.")
    return {"car": car}


@mcp.tool
async def get_extras_catalog() -> dict:
    """List bookable add-on extras with pricing ('per_day' or 'flat', in IDR)."""
    try:
        return {"extras": await repo.get_extras()}
    except Exception:
        log.exception("get_extras_catalog failed")
        return _error("catalog_unavailable", "The fleet catalog is temporarily unavailable, please retry.")


@mcp.tool
async def get_pickup_locations() -> dict:
    """List pickup/delivery locations and their one-time delivery fees (IDR)."""
    try:
        return {"locations": await repo.get_locations()}
    except Exception:
        log.exception("get_pickup_locations failed")
        return _error("catalog_unavailable", "The fleet catalog is temporarily unavailable, please retry.")


def main() -> None:
    setup_logging(os.getenv("LOG_LEVEL", "INFO"))
    port = int(os.getenv("MCP_FLEET_PORT", "8001"))
    log.info(
        "MCP A (Fleet Catalog) starting on :%s/mcp · db role=catalog_ro (read-only) · "
        "tools: search_available_cars, get_car_details, get_extras_catalog, get_pickup_locations",
        port,
    )
    mcp.run(transport="http", host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
