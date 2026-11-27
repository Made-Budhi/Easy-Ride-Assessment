"""Unit tests for date parsing / validation / overlap semantics."""

from datetime import date

import pytest

from common.dates import DateValidationError, ensure_valid_window, parse_date, ranges_overlap


def test_parse_date_accepts_iso():
    assert parse_date("2026-12-20", "pickup_date") == date(2026, 12, 20)


@pytest.mark.parametrize("bad", ["20/12/2026", "tomorrow", "", "2026-13-40", None])
def test_parse_date_rejects_garbage(bad):
    with pytest.raises(DateValidationError):
        parse_date(bad, "pickup_date")


def test_valid_window_returns_days():
    assert ensure_valid_window(date(2026, 12, 20), date(2026, 12, 24)) == 4
    assert ensure_valid_window(date(2026, 12, 20), date(2026, 12, 21)) == 1


@pytest.mark.parametrize(
    "pickup,ret",
    [(date(2026, 12, 24), date(2026, 12, 20)), (date(2026, 12, 20), date(2026, 12, 20))],
)
def test_invalid_window_rejected(pickup, ret):
    with pytest.raises(DateValidationError):
        ensure_valid_window(pickup, ret)


def test_half_open_overlap_semantics():
    # [20, 24) vs [24, 26): touching edges do NOT overlap (same-day turnover OK)
    assert not ranges_overlap(date(2026, 12, 20), date(2026, 12, 24), date(2026, 12, 24), date(2026, 12, 26))
    assert ranges_overlap(date(2026, 12, 20), date(2026, 12, 24), date(2026, 12, 23), date(2026, 12, 26))
    assert ranges_overlap(date(2026, 12, 20), date(2026, 12, 24), date(2026, 12, 21), date(2026, 12, 23))
    assert ranges_overlap(date(2026, 12, 20), date(2026, 12, 24), date(2026, 12, 20), date(2026, 12, 24))
    assert not ranges_overlap(date(2026, 12, 1), date(2026, 12, 5), date(2026, 12, 20), date(2026, 12, 24))
