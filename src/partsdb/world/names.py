"""Invented names for makes, models, brands and suppliers.

Names are built from syllables, then checked against the real-name block-list; any name
that matches a real make or brand is discarded and another is drawn.
"""

from __future__ import annotations

import random

from partsdb.realnames import is_real

ONSETS = [
    "B",
    "D",
    "F",
    "K",
    "L",
    "M",
    "N",
    "P",
    "R",
    "S",
    "T",
    "V",
    "Z",
    "Br",
    "Dr",
    "Kr",
    "Tr",
    "Th",
    "St",
    "Gr",
    "Pl",
    "Vr",
]
VOWELS = ["a", "e", "i", "o", "u", "ae", "io"]
CODAS = ["", "n", "r", "l", "s", "x", "nd", "rk", "st", "ll", "th", "v"]


def _word(rng: random.Random, syllables: int) -> str:
    parts = [rng.choice(ONSETS) + rng.choice(VOWELS) for _ in range(syllables)]
    return ("".join(parts) + rng.choice(CODAS)).capitalize()


def invent(rng: random.Random, taken: set[str], syllables: tuple[int, int] = (2, 3)) -> str:
    """A new name not already taken and not a real make or brand."""
    for _ in range(10_000):
        name = _word(rng, rng.randint(*syllables))
        if 4 <= len(name) <= 10 and name.lower() not in taken and not is_real(name):
            taken.add(name.lower())
            return name
    raise RuntimeError("could not invent a free name")
