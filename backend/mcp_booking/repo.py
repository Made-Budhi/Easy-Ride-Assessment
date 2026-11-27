"""Booking persistence for MCP B — the ONLY writer of booking.bookings.

Guarantees (PRD §6.2):
  FR-B1  availability is re-validated server-side at insert time, inside a
         transaction, and a DB exclusion constraint is the final backstop;
  FR-B2  no buggy caller can double-book a car (SQLSTATE 23P01);
  FR-B3  the itemized quote is computed here and persisted;
  FR-B4  cancelling an already-cancelled booking is idempotent;
  FR-B5  codes are unique random ``ERB-XXXXXX`` (collision retry);
  FR-B6  the creating chat session id (opaque, no PII) is stored.
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import date, datetime
from typing import Any

import asyncpg

from common import dates
from common.db import get_pool
from mcp_booking.codes import generate_booking_code
from mcp_booking.quote import build_quote

log = logging.getLogger("mcp_booking")

SQLSTATE_EXCLUSION = "23P01"   # exclusion_violation → double-booking backstop

_BOOKING_SELECT = """
SELECT b.id, b.code, b.car_id, b.pickup_date, b.return_date, b.status,
       b.quote_breakdown, b.total_idr, b.created_at, b.cancelled_at,
       c.make, c.model, c.year, c.transmission, c.seats, c.image_emoji,
       l.code AS location_code, l.name AS location_name, l.delivery_fee_idr
FROM booking.bookings b
JOIN fleet.cars c      ON c.id = b.car_id
JOIN fleet.locations l ON l.code = b.pickup_location_code
WHERE b.code = $1
"""

_EXTRAS_SELECT = """
SELECT e.extra_id, e.price_idr_snapshot, e.price_type_snapshot, x.name
FROM booking.booking_extras e
JOIN fleet.extras x ON x.id = e.extra_id
WHERE e.booking_id = $1
ORDER BY x.name
"""

_OVERLAP_SELECT = """
SELECT code, pickup_date, return_date
FROM booking.bookings
WHERE car_id = $1
  AND status <> 'cancelled'
  AND pickup_date < $2
  AND return_date  > $3
LIMIT 1
"""

_INSERT_BOOKING = """
INSERT INTO booking.bookings
    (code, car_id, session_id, pickup_date, return_date,
     pickup_location_code, quote_breakdown, total_idr)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
ON CONFLICT (code) DO NOTHING
RETURNING id, code, status, total_idr, quote_breakdown
"""

_INSERT_EXTRA = """
INSERT INTO booking.booking_extras (booking_id, extra_id, price_idr_snapshot, price_type_snapshot)
VALUES ($1, $2, $3, $4)
"""

_CAR_SELECT = """
SELECT c.id, c.make, c.model, c.year, c.transmission, c.seats, c.image_emoji,
       c.daily_rate_idr, c.active,
       l.code AS location_code, l.name AS location_name, l.delivery_fee_idr
FROM fleet.cars c
JOIN fleet.locations l ON l.code = c.home_location_code
WHERE c.id = $1
"""

_LOCATION_SELECT = "SELECT code, name, delivery_fee_idr FROM fleet.locations WHERE code = $1"


class BookingError(Exception):
    """Structured, LLM-consumable booking failure (never escapes as a crash)."""

    def __init__(self, error_type: str, message: str, **details: Any):
        super().__init__(message)
        self.error_type = error_type
        self.message = message
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"type": self.error_type, "message": self.message}
        payload.update(self.details)
        return {"error": payload}


class BookingConflictError(BookingError):
    def __init__(self, message: str, **details: Any):
        super().__init__("car_unavailable", message, **details)


def _dsn() -> str:
    return os.environ["DATABASE_URL_BOOKING"]


async def create_booking(
    *,
    car_id: str,
    pickup_date_str: str,
    return_date_str: str,
    pickup_location_code: str,
    extra_ids: list[str],
    session_id: str,
) -> dict[str, Any]:
    try:
        pickup = dates.parse_date(pickup_date_str, "pickup_date")
        ret = dates.parse_date(return_date_str, "return_date")
        days = dates.ensure_valid_window(pickup, ret)
    except dates.DateValidationError as exc:
        raise BookingError("invalid_dates", str(exc)) from None

    try:
        session_uuid = uuid.UUID(str(session_id))
    except ValueError:
        raise BookingError("invalid_session", "A valid chat session is required to book.") from None

    pool = await get_pool(_dsn())
    async with pool.acquire() as conn:
        async with conn.transaction():
            car = await conn.fetchrow(_CAR_SELECT, car_id)
            if car is None or not car["active"]:
                raise BookingError(
                    "car_not_found",
                    f"No car with id {car_id!r}. Search availability first with fleet__search_available_cars.",
                )
            location = await conn.fetchrow(_LOCATION_SELECT, pickup_location_code)
            if location is None:
                known = await conn.fetch("SELECT code FROM fleet.locations ORDER BY code")
                raise BookingError(
                    "location_not_found",
                    f"Unknown pickup location {pickup_location_code!r}.",
                    known_locations=[row["code"] for row in known],
                )

            extras_rows: list[dict[str, Any]] = []
            if extra_ids:
                rows = await conn.fetch(
                    "SELECT id, name, description, price_type, price_idr "
                    "FROM fleet.extras WHERE active AND id = ANY($1)",
                    list(dict.fromkeys(extra_ids)),
                )
                found = {row["id"] for row in rows}
                missing = [eid for eid in dict.fromkeys(extra_ids) if eid not in found]
                if missing:
                    raise BookingError(
                        "extra_not_found",
                        f"Unknown or inactive extra id(s): {missing}. See fleet__get_extras_catalog.",
                        unknown_extras=missing,
                    )
                extras_rows = [dict(row) for row in rows]

            # FR-B1: friendly re-validation BEFORE insert; the exclusion
            # constraint below is the race-proof backstop (FR-B2).
            overlap = await conn.fetchrow(_OVERLAP_SELECT, car_id, ret, pickup)
            if overlap is not None:
                raise BookingConflictError(
                    f"The {car['make']} {car['model']} is already booked "
                    f"{overlap['pickup_date'].isoformat()} → {overlap['return_date'].isoformat()}. "
                    "Offer other cars or dates.",
                    conflicting_booking_code=overlap["code"],
                    conflicting_window={
                        "pickup_date": overlap["pickup_date"].isoformat(),
                        "return_date": overlap["return_date"].isoformat(),
                    },
                )

            car_label = f"{car['make']} {car['model']}"
            quote = build_quote(
                car_label=car_label,
                daily_rate_idr=car["daily_rate_idr"],
                days=days,
                extras=extras_rows,
                delivery_fee_idr=location["delivery_fee_idr"],
                location_name=location["name"],
            )

            # FR-B5: allocate a unique guest-facing code. `ON CONFLICT (code) DO
            # NOTHING` means a rare code collision does NOT abort the transaction —
            # we simply try the next code. Only the exclusion constraint (FR-B2)
            # can abort here, and that means a genuine double-booking race.
            inserted = None
            try:
                for _ in range(5):
                    code = generate_booking_code()
                    inserted = await conn.fetchrow(
                        _INSERT_BOOKING,
                        code,
                        car_id,
                        session_uuid,
                        pickup,
                        ret,
                        pickup_location_code,
                        quote,  # jsonb codec handles dict → JSONB
                        quote["total_idr"],
                    )
                    if inserted is not None:
                        break
            except asyncpg.PostgresError as exc:
                if getattr(exc, "sqlstate", None) == SQLSTATE_EXCLUSION:
                    raise BookingConflictError(
                        f"The {car_label} was just booked for that window (race detected). "
                        "Re-check availability and offer alternatives."
                    ) from exc
                raise
            if inserted is None:
                raise BookingError("internal", "Could not allocate a unique booking code, please retry.")

            booking_id = inserted["id"]
            if extras_rows:
                await conn.executemany(
                    _INSERT_EXTRA,
                    [
                        (booking_id, extra["id"], extra["price_idr"], extra["price_type"])
                        for extra in extras_rows
                    ],
                )

    log.info(
        "booking created: %s car=%s %s→%s total=%s",
        inserted["code"], car_id, pickup, ret, quote["total_idr"],
    )
    return await get_booking(inserted["code"])  # type: ignore[return-value]


async def get_booking(booking_code: str) -> dict[str, Any] | None:
    pool = await get_pool(_dsn())
    async with pool.acquire() as conn:
        row = await conn.fetchrow(_BOOKING_SELECT, booking_code.strip().upper())
        if row is None:
            return None
        extras = await conn.fetch(_EXTRAS_SELECT, row["id"])
    return _compose(row, extras)


async def cancel_booking(booking_code: str) -> dict[str, Any]:
    """Cancel a booking by code. Idempotent (FR-B4): cancelling twice is fine."""
    code = booking_code.strip().upper()
    pool = await get_pool(_dsn())
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "UPDATE booking.bookings SET status = 'cancelled', cancelled_at = now() "
                "WHERE code = $1 AND status <> 'cancelled' RETURNING code",
                code,
            )
        if row is None:
            existing = await get_booking(code)
            if existing is None:
                raise BookingError(
                    "booking_not_found",
                    f"No booking with code {code!r}. Codes look like ERB-XXXXXX.",
                )
            existing["note"] = "This booking was already cancelled."
            return existing
    booking = await get_booking(code)
    assert booking is not None
    booking["note"] = "Booking cancelled — the car's dates are free again."
    log.info("booking cancelled: %s", code)
    return booking


async def list_session_bookings(session_id: str) -> list[dict[str, Any]]:
    """Bookings created by this chat session (guest forgot their code)."""
    try:
        session_uuid = uuid.UUID(str(session_id))
    except ValueError:
        raise BookingError("invalid_session", "A valid chat session is required.") from None
    pool = await get_pool(_dsn())
    rows = await pool.fetch(
        """
        SELECT b.code, b.status, b.pickup_date, b.return_date, b.total_idr,
               c.make, c.model, c.image_emoji
        FROM booking.bookings b
        JOIN fleet.cars c ON c.id = b.car_id
        WHERE b.session_id = $1
        ORDER BY b.created_at DESC
        LIMIT 20
        """,
        session_uuid,
    )
    return [
        {
            "booking_code": row["code"],
            "status": row["status"],
            "car": f"{row['make']} {row['model']}",
            "image_emoji": row["image_emoji"],
            "pickup_date": row["pickup_date"].isoformat(),
            "return_date": row["return_date"].isoformat(),
            "total_idr": row["total_idr"],
        }
        for row in rows
    ]


def _compose(row: asyncpg.Record, extras: list[asyncpg.Record]) -> dict[str, Any]:
    """Shape a booking row into the LLM/UI-friendly contract."""
    pickup: date = row["pickup_date"]
    ret: date = row["return_date"]
    cancelled_at: datetime | None = row["cancelled_at"]
    return {
        "booking_code": row["code"],
        "status": row["status"],
        "car": {
            "id": row["car_id"],
            "make": row["make"],
            "model": row["model"],
            "year": row["year"],
            "transmission": row["transmission"],
            "seats": row["seats"],
            "image_emoji": row["image_emoji"],
        },
        "pickup_date": pickup.isoformat(),
        "return_date": ret.isoformat(),
        "days": (ret - pickup).days,
        "pickup_location": {
            "code": row["location_code"],
            "name": row["location_name"],
            "delivery_fee_idr": row["delivery_fee_idr"],
        },
        "extras": [
            {
                "extra_id": e["extra_id"],
                "name": e["name"],
                "price_idr_snapshot": e["price_idr_snapshot"],
                "price_type_snapshot": e["price_type_snapshot"],
            }
            for e in extras
        ],
        "quote": row["quote_breakdown"],
        "total_idr": row["total_idr"],
        "created_at": row["created_at"].isoformat(),
        "cancelled_at": cancelled_at.isoformat() if cancelled_at else None,
    }
