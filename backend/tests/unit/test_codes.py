"""Unit tests for guest-facing booking codes (PRD FR-B5)."""

import re

from mcp_booking.codes import ALPHABET, generate_booking_code

PATTERN = re.compile(r"^ERB-[0-9A-HJ-NP-TV-Z]{6}$")


def test_code_format():
    for _ in range(100):
        assert PATTERN.match(generate_booking_code())


def test_no_ambiguous_characters():
    assert not (set("ILOU") & set(ALPHABET))


def test_codes_are_random_not_sequential():
    codes = {generate_booking_code() for _ in range(500)}
    # collision probability over 500 draws from 32^6 ≈ 0.0004 — allow slack
    assert len(codes) >= 490
