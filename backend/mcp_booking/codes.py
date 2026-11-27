"""Guest-facing booking codes: ``ERB-XXXXXX``.

Crockford base32 (no I/L/O/U) so codes can be read aloud or transcribed
from a screenshot without ambiguity.
"""

from __future__ import annotations

import secrets

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
CODE_LENGTH = 6


def generate_booking_code() -> str:
    body = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
    return f"ERB-{body}"
