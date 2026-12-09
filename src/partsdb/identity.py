"""Part-number identity: normalisation and the brand + number key (docs/PLAN.md section 1).

A part number is normalised by upper-casing it and removing every character that is not a
letter or a digit, so `4K0 615 301 A`, `4k0-615-301a` and `4K0.615.301.A` are one number.
A part's identity is its normalised brand plus its normalised number, joined by `|`, so the
same number under two brands is two different parts.
"""

from __future__ import annotations

import re
import unicodedata

SEPARATOR = "|"
_NOT_ALNUM = re.compile(r"[^0-9A-Z]")


def normalise(text: str) -> str:
    """Upper-case and strip everything that is not A-Z or 0-9. Leading zeros are kept."""
    folded = unicodedata.normalize("NFKD", text)
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    return _NOT_ALNUM.sub("", folded.upper())


def part_key(brand: str, number: str) -> str:
    """The identity of a part: `BRAND|NUMBER`, both normalised."""
    b, n = normalise(brand), normalise(number)
    if not b or not n:
        raise ValueError(f"empty brand or number after normalising: {brand!r}, {number!r}")
    return f"{b}{SEPARATOR}{n}"


def split_key(key: str) -> tuple[str, str]:
    brand, sep, number = key.partition(SEPARATOR)
    if not sep:
        raise ValueError(f"not a part key: {key!r}")
    return brand, number
