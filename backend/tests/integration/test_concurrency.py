"""Concurrency test (PRD §11): a retry storm of 5 simultaneous creates for the
same car/window must yield EXACTLY 1 success and 4 graceful conflicts —
guaranteed by the `no_double_booking` exclusion constraint, not by luck."""

import asyncio

import pytest

from mcp_booking import repo as booking_repo
from mcp_booking.repo import BookingConflictError
from tests.integration.conftest import TEST_SESSION

pytestmark = pytest.mark.integration


async def test_five_parallel_creates_exactly_one_success():
    kwargs = dict(
        car_id="toyota-avanza-2022",
        pickup_date_str="2026-12-25",
        return_date_str="2026-12-28",
        pickup_location_code="KUTA_HUB",
        extra_ids=[],
        session_id=TEST_SESSION,
    )
    results = await asyncio.gather(
        *[booking_repo.create_booking(**kwargs) for _ in range(5)],
        return_exceptions=True,
    )
    successes = [r for r in results if isinstance(r, dict) and r.get("booking_code")]
    conflicts = [r for r in results if isinstance(r, BookingConflictError)]
    other_errors = [r for r in results if isinstance(r, BaseException) and not isinstance(r, BookingConflictError)]

    assert len(successes) == 1, f"expected exactly 1 success, got {len(successes)}"
    assert len(conflicts) == 4, f"expected 4 graceful conflicts, got {len(conflicts)}"
    assert not other_errors, f"unexpected non-conflict errors: {other_errors}"
    codes = {r["booking_code"] for r in successes}
    assert len(codes) == 1
