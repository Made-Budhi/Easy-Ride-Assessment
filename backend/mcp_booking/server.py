"""MCP B — Easy Rent Bali Booking Server (write/persist).

Everything the LLM can mutate goes through this server and its least-privilege
``booking_rw`` role — availability is re-validated server-side on every create,
so the LLM's earlier search result is never trusted (PRD FR-B1).

Run:    python -m mcp_booking.server
Env:    DATABASE_URL_BOOKING  (booking_rw DSN)
        MCP_BOOKING_PORT      (default 8002)
Tools:  booking__create_booking / booking__get_booking /
        booking__cancel_booking / booking__get_session_bookings (host-prefixed)

Note: the host injects ``session_id`` on create/get_session_bookings — the LLM
never sees or forges it (it is stripped from the schema the model receives).
"""

from __future__ import annotations

import logging
import os
from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from common.log import setup_logging
from common.mcplog import SERVER_LABELS, ToolCallLoggingMiddleware
from mcp_booking import repo
from mcp_booking.repo import BookingError

log = logging.getLogger("mcp_booking")

mcp = FastMCP(
    name="easyrent-booking",
    instructions=(
        "Write side of Easy Rent Bali: create, inspect and cancel bookings. "
        "Always verify availability with the fleet catalog first, present a "
        "complete summary (car, dates, location, extras, total) and get the "
        "guest's explicit confirmation in chat BEFORE calling create_booking. "
        "Bookings are anonymous — never ask for names, emails or phone numbers."
    ),
)
# server-side ▶/◀ line for every tool call (complements the host gateway's)
mcp.add_middleware(ToolCallLoggingMiddleware(SERVER_LABELS["booking"], log))


def _error(error_type: str, message: str) -> dict:
    return {"error": {"type": error_type, "message": message}}


@mcp.tool
async def create_booking(
    car_id: Annotated[str, Field(description="Car id from fleet__search_available_cars")],
    pickup_date: Annotated[str, Field(description="Pickup date, YYYY-MM-DD (Bali local)")],
    return_date: Annotated[str, Field(description="Return date, YYYY-MM-DD (Bali local)")],
    pickup_location_code: Annotated[
        str, Field(description="Pickup/delivery location code, e.g. KUTA_HUB or DPS_AIRPORT")
    ],
    extra_ids: Annotated[
        list[str] | None,
        Field(description="Add-on ids from fleet__get_extras_catalog, e.g. ['driver','child_seat']. Empty for none."),
    ] = None,
    session_id: Annotated[
        str, Field(description="[Injected by the chat host — do not fill in]")
    ] = "",
) -> dict:
    """Create and persist a confirmed booking; returns the guest-facing code + itemized quote.

    IMPORTANT: confirm the full booking summary with the guest in chat BEFORE
    calling this tool. Availability is re-checked here; a conflict returns a
    structured 'car_unavailable' error with alternatives guidance.
    """
    if not session_id:
        return _error("internal", "session context missing — call this tool only from the chat host")
    extra_ids = extra_ids or []
    try:
        return await repo.create_booking(
            car_id=car_id,
            pickup_date_str=pickup_date,
            return_date_str=return_date,
            pickup_location_code=pickup_location_code,
            extra_ids=extra_ids,
            session_id=session_id,
        )
    except BookingError as exc:
        return exc.to_dict()
    except Exception:
        log.exception("create_booking failed")
        return _error("booking_service_unavailable", "The booking service is temporarily unavailable, please retry.")


@mcp.tool
async def get_booking(
    booking_code: Annotated[str, Field(description="Guest booking code, e.g. ERB-7K3Q9Z")],
) -> dict:
    """Look up one booking (status, car, dates, itemized quote) by its code."""
    try:
        booking = await repo.get_booking(booking_code)
    except BookingError as exc:
        return exc.to_dict()
    except Exception:
        log.exception("get_booking failed")
        return _error("booking_service_unavailable", "The booking service is temporarily unavailable, please retry.")
    if booking is None:
        return _error(
            "booking_not_found",
            f"No booking with code {booking_code.strip().upper()!r}. Codes look like ERB-XXXXXX.",
        )
    return booking


@mcp.tool
async def cancel_booking(
    booking_code: Annotated[str, Field(description="Guest booking code, e.g. ERB-7K3Q9Z")],
) -> dict:
    """Cancel a booking by code (frees the car's dates). Idempotent.

    If the guest lost their code, try booking__get_session_bookings first.
    Ask for confirmation in chat before cancelling.
    """
    try:
        return await repo.cancel_booking(booking_code)
    except BookingError as exc:
        return exc.to_dict()
    except Exception:
        log.exception("cancel_booking failed")
        return _error("booking_service_unavailable", "The booking service is temporarily unavailable, please retry.")


@mcp.tool
async def get_session_bookings(
    session_id: Annotated[str, Field(description="[Injected by the chat host — do not fill in]")],
) -> dict:
    """List bookings created in this chat session (use when the guest lost their code)."""
    if not session_id:
        return _error("internal", "session context missing — call this tool only from the chat host")
    try:
        return {"bookings": await repo.list_session_bookings(session_id)}
    except BookingError as exc:
        return exc.to_dict()
    except Exception:
        log.exception("get_session_bookings failed")
        return _error("booking_service_unavailable", "The booking service is temporarily unavailable, please retry.")


def main() -> None:
    setup_logging(os.getenv("LOG_LEVEL", "INFO"))
    port = int(os.getenv("MCP_BOOKING_PORT", "8002"))
    log.info(
        "MCP B (Booking) starting on :%s/mcp · db role=booking_rw (write) · "
        "tools: create_booking, get_booking, cancel_booking, get_session_bookings",
        port,
    )
    mcp.run(transport="http", host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
