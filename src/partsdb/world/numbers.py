"""Fictional part-number formats.

OEM numbers follow one invented style per make, and end in a check character computed over
the rest of the normalised number. Aftermarket and performance brands use simpler
invented formats with no check character. Templates use `D` for a digit, `L` for a letter
and `C` for the check character; every other character is a literal separator.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from partsdb.identity import normalise
from partsdb.realnames import is_real

LETTERS = "ABCDEFGHJKLMNPRSTUVWXYZ"  # no I or O, which read as 1 and 0
DIGITS = "0123456789"


def char_value(c: str) -> int:
    return int(c) if c.isdigit() else ord(c) - ord("A") + 10


def check_value(body: str) -> int:
    """Weighted mod-11 over the normalised body: weights 2..7, repeating, from the right."""
    total = sum(char_value(c) * (2 + i % 6) for i, c in enumerate(reversed(body)))
    return (11 - total % 11) % 11


@dataclass(frozen=True)
class OemStyle:
    name: str
    template: str
    check_alphabet: str  # 11 characters: the check character for values 0..10

    def make(self, rng: random.Random) -> str:
        """A new raw number in this style, with a valid check character."""
        return _clean(lambda: self._make(rng))

    def _make(self, rng: random.Random) -> str:
        body_template = self.template.replace("C", "")
        body = "".join(_fill(t, rng) for t in body_template if t in "DL")
        check = self.check_alphabet[check_value(body)]
        out, i = [], 0
        for t in self.template:
            if t in "DL":
                out.append(body[i])
                i += 1
            elif t == "C":
                out.append(check)
            else:
                out.append(t)
        return "".join(out)

    def is_valid(self, number: str) -> bool:
        n = normalise(number)
        slots = [t for t in self.template if t in "DLC"]
        if len(n) != len(slots):
            return False
        for c, t in zip(n, slots, strict=True):
            if (t == "D" and not c.isdigit()) or (t == "L" and not c.isalpha()):
                return False
        pos = slots.index("C")
        body = n[:pos] + n[pos + 1 :]
        return n[pos] == self.check_alphabet[check_value(body)]

    def regroup(self, number: str, rng: random.Random) -> str:
        """The same number written with this style's grouping replaced by spaces or nothing,
        as suppliers often do. Used for "looks wrong, is right" cases."""
        n = normalise(number)
        if rng.random() < 0.5:
            return n
        out, i = [], 0
        for t in self.template:
            if t in "DLC":
                out.append(n[i])
                i += 1
            else:
                out.append(" ")
        return "".join(out)


# One invented style per make. The shapes imitate common styles (dotted groups, plain
# digits, space-separated groups with a suffix, hyphenated, prefix letters, mixed) without
# copying any real maker's scheme.
OEM_STYLES = [
    OemStyle("dotted", "DD.DD.D DDD DDC", "0123456789X"),
    OemStyle("plain", "DDDDDDDDDC", "0123456789X"),
    OemStyle("spaced-suffix", "DLD DDD DDD C", "ABCDEFGHJKL"),
    OemStyle("hyphenated", "DDDDD-DLLDC", "ABCDEFGHJKL"),
    OemStyle("prefix", "LL-DDDDDDDC", "0123456789X"),
    OemStyle("mixed", "DDDD.LL.DDDC", "0123456789X"),
]

# Aftermarket and performance formats: no check character.
BRAND_TEMPLATES = [
    "DDDDD",
    "LL DDDD",
    "DDD-DDDD",
    "DD.DDDD-L",
    "LDDDDDD",
    "DDDDDD",
    "LLL-DDDD",
    "DD DDD DD",
    "DDDDDL",
    "L-DDDDD",
]


def _fill(token: str, rng: random.Random) -> str:
    return rng.choice(DIGITS) if token == "D" else rng.choice(LETTERS)


def _clean(make) -> str:
    """Draw until the number contains no letters that spell a real make or brand."""
    for _ in range(1000):
        number = make()
        if not is_real(number):
            return number
    raise RuntimeError("could not draw a number free of real names")


def make_brand_number(template: str, rng: random.Random) -> str:
    return _clean(lambda: "".join(_fill(t, rng) if t in "DL" else t for t in template))


def typo(number: str, rng: random.Random) -> str:
    """One character changed, or two neighbouring characters swapped, keeping separators."""
    return _clean(lambda: _typo(number, rng))


def _typo(number: str, rng: random.Random) -> str:
    idx = [i for i, c in enumerate(number) if c.isalnum()]
    chars = list(number)
    if rng.random() < 0.5 and len(idx) >= 2:
        k = rng.randrange(len(idx) - 1)
        a, b = idx[k], idx[k + 1]
        if chars[a] != chars[b]:
            chars[a], chars[b] = chars[b], chars[a]
            return "".join(chars)
    i = rng.choice(idx)
    pool = DIGITS if chars[i].isdigit() else LETTERS
    chars[i] = rng.choice([c for c in pool if c != chars[i]])
    return "".join(chars)
