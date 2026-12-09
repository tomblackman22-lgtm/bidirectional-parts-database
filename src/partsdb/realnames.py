"""Matching against the hashed real-name block-list (scripts/real_names.sha256).

Shared by the CI check (scripts/check_real_names.py) and the generator, which refuses to
invent a name that matches a real make or brand.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HASH_FILE = ROOT / "scripts" / "real_names.sha256"
MAX_WORDS = 3

WORD = re.compile(r"[^\W_](?:[\w&+]*[^\W_])?", re.UNICODE)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def words(phrase: str) -> list[str]:
    return WORD.findall(phrase.replace("_", " "))


def canonical(phrase: str) -> str:
    return " ".join(words(phrase))


def title_forms(phrase: str) -> set[str]:
    base = canonical(phrase)
    return {base, " ".join(w[:1].upper() + w[1:] for w in base.split()), base.upper()}


def load_hashes(path: Path = HASH_FILE) -> tuple[frozenset[str], frozenset[str]]:
    any_case: set[str] = set()
    exact: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        mode, digest = line.split()
        (any_case if mode == "i" else exact).add(digest)
    return frozenset(any_case), frozenset(exact)


@cache
def _default_hashes() -> tuple[frozenset[str], frozenset[str]]:
    return load_hashes()


@dataclass(frozen=True)
class Finding:
    where: str
    line: int
    phrase: str


def scan_text(where: str, text: str, any_case, exact) -> Iterator[Finding]:
    for n, line in enumerate(text.splitlines(), start=1):
        ws = words(line)
        for size in range(1, MAX_WORDS + 1):
            for i in range(len(ws) - size + 1):
                phrase = " ".join(ws[i : i + size])
                if sha(phrase.lower()) in any_case or sha(phrase) in exact:
                    yield Finding(where, n, phrase)


def is_real(name: str) -> bool:
    """True if any one-to-three-word run in `name`, in any of its cases, is a blocked name."""
    any_case, exact = _default_hashes()
    variants = {name, name.lower(), name.upper(), name.title()}
    return any(next(scan_text("", v, any_case, exact), None) for v in variants)
