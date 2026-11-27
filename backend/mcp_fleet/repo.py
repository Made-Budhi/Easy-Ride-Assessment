"""Read-only data access for the Fleet Catalog (MCP A).

Every query runs under the ``catalog_ro`` role: SELECT on ``fleet.*`` plus a
narrow SELECT on ``booking.bookings`` to compute availability. There is no
write statement anywhere in this module — and the database role could not
execute one anyway (defense in depth, PRD §8.1).
"""

from __future__ import annotations

import os
from datetime import date
from typing import Any

from common.db import get_pool

CAR_SELECT = """
SELECT c.id, c.make, c.model, c.year, c.transmission, c.seats,
       c.daily_rate_idr, c.home_location_code, c.description, c.image_emoji,
       l.name AS home_location_name, l.delivery_fee_idr
FROM fleet.cars c
JOIN fleet.locations l ON l.code = c.home_location_code
"""

# Half-open [pickup, return) overlap — MUST mirror the `no_double_booking`
# exclusion constraint in db/init/02-schema.sql.
_FREE_CAR_PREDICATE = """
NOT EXISTS (
    SELECT 1 FROM booking.bookings b
    WHERE b.car_id = c.id
      AND b.status <> 'cancelled'
      AND b.pickup_date < $1
      AND b.return_date  > $2
)
"""


def _dsn() -> str:
    return os.environ["DATABASE_URL_CATALOG"]


async def search_available_cars(
    pickup: date,
    return_date: date,
    *,
    min_seats: int | None = None,
    transmission: str | None = None,
    max_daily_rate_idr: int | None = None,
    location_code: str | None = None,
) -> list[dict[str, Any]]:
    """Cars with no booking overlapping the requested window."""
    pool = await get_pool(_dsn())
    clauses = ["c.active", _FREE_CAR_PREDICATE]
    params: list[Any] = [return_date, pickup]  # $1, $2 — consumed by _FREE_CAR_PREDICATE
    if min_seats is not None:
        params.append(min_seats)
        clauses.append(f"c.seats >= ${len(params)}")
    if transmission is not None:
        params.append(transmission)
        clauses.append(f"c.transmission = ${len(params)}")
    if max_daily_rate_idr is not None:
        params.append(max_daily_rate_idr)
        clauses.append(f"c.daily_rate_idr <= ${len(params)}")
    if location_code is not None:
        params.append(location_code)
        clauses.append(f"c.home_location_code = ${len(params)}")
    sql = CAR_SELECT + " WHERE " + " AND ".join(clauses) + " ORDER BY c.daily_rate_idr, c.seats"
    rows = await pool.fetch(sql, *params)
    return [dict(row) for row in rows]


async def get_car(car_id: str) -> dict[str, Any] | None:
    pool = await get_pool(_dsn())
    row = await pool.fetchrow(CAR_SELECT + " WHERE c.id = $1", car_id)
    return dict(row) if row is not None else None


async def get_extras() -> list[dict[str, Any]]:
    pool = await get_pool(_dsn())
    rows = await pool.fetch(
        """
        SELECT id, name, description, price_type, price_idr
        FROM fleet.extras
        WHERE active
        ORDER BY price_idr, name
        """
    )
    return [dict(row) for row in rows]


async def get_locations() -> list[dict[str, Any]]:
    pool = await get_pool(_dsn())
    rows = await pool.fetch(
        """
        SELECT code, name, delivery_fee_idr, notes
        FROM fleet.locations
        ORDER BY delivery_fee_idr, name
        """
    )
    return [dict(row) for row in rows]
