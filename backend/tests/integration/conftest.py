"""Integration test fixtures: a dedicated booking pool + test-data cleanup.

Tests create bookings only under reserved session ids (00000000-…), and the
autouse fixture wipes exactly those afterwards — the seeded fleet and any real
data are never touched.
"""

from __future__ import annotations

import json
import os
import uuid

import asyncpg
import pytest

# Reserved, obviously-synthetic session ids for tests (never used by the app).
TEST_SESSION = uuid.UUID("00000000-0000-0000-0000-0000000000a1")
OTHER_SESSION = uuid.UUID("00000000-0000-0000-0000-0000000000b2")


@pytest.fixture
async def booking_pool():
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL_BOOKING"], min_size=1, max_size=10)
    yield pool
    await pool.close()


@pytest.fixture(autouse=True)
async def clean_test_bookings(booking_pool):
    yield
    await booking_pool.execute(
        "DELETE FROM booking.booking_extras WHERE booking_id IN "
        "(SELECT id FROM booking.bookings WHERE session_id::text LIKE '00000000-%')"
    )
    await booking_pool.execute(
        "DELETE FROM booking.bookings WHERE session_id::text LIKE '00000000-%'"
    )


def tool_data(result) -> dict:
    """Extract a dict payload from a fastmcp CallToolResult (in-memory or remote)."""
    data = getattr(result, "data", None)
    if isinstance(data, dict):
        return data
    texts = [getattr(block, "text", "") or "" for block in (getattr(result, "content", None) or [])]
    raw = "\n".join(texts).strip()
    return json.loads(raw) if raw else {}
