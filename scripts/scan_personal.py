"""Fail if personal details appear in the repository.

Checks every tracked file, or with --history every file version and commit message in the
git history. Built-in checks: email addresses outside an allow-list, Windows user paths and
UK postcode patterns. Extra literal strings (the owner's personal email address and
employer names) come from the PII_PATTERNS environment variable, one per line, or from a
local, git-ignored `.personal-patterns` file, so they are never written into the repo.

Matched text is never printed for the extra strings, so CI logs do not leak them.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
ALLOWED_EMAIL = re.compile(
    r"(@users\.noreply\.github\.com|^noreply@github\.com|^noreply@anthropic\.com"
    r"|@example\.(com|org|net)|\.test|\.invalid)$",
    re.IGNORECASE,
)
WINDOWS_USER_PATH = re.compile(r"(?:\b[A-Za-z]:[\\/]{1,2}|/[a-z]/)Users[\\/]{1,2}(?![<%$])\w+")
# Royal Mail format: outward code (area + district) then inward code (sector + unit).
UK_POSTCODE = re.compile(r"\b(?:[A-PR-UWYZ][A-HK-Y]?\d[A-Z\d]?) ?\d[ABD-HJLNP-UW-Z]{2}\b")

MAX_BYTES = 5_000_000


@dataclass(frozen=True)
class Finding:
    where: str
    line: int
    check: str
    shown: str  # what to print; masked for the extra strings


def load_extra_patterns() -> list[str]:
    raw = os.environ.get("PII_PATTERNS", "")
    local = ROOT / ".personal-patterns"
    if local.exists():
        raw += "\n" + local.read_text(encoding="utf-8")
    return [p.strip() for p in raw.splitlines() if p.strip() and not p.startswith("#")]


def scan_text(where: str, text: str, extras: Iterable[str]) -> Iterator[Finding]:
    # Whole-word, case-insensitive, so a name inside a longer word does not count.
    extra_res = [re.compile(rf"(?<!\w){re.escape(e)}(?!\w)", re.IGNORECASE) for e in extras]
    for n, line in enumerate(text.splitlines(), start=1):
        for m in EMAIL.finditer(line):
            if not ALLOWED_EMAIL.search(m.group()):
                yield Finding(where, n, "email address", m.group())
        for m in WINDOWS_USER_PATH.finditer(line):
            yield Finding(where, n, "Windows user path", m.group())
        for m in UK_POSTCODE.finditer(line):
            yield Finding(where, n, "UK postcode pattern", m.group())
        for i, pattern in enumerate(extra_res, start=1):
            if pattern.search(line):
                yield Finding(where, n, f"personal string #{i}", "(hidden)")


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout


def decode(blob: bytes) -> str | None:
    if len(blob) > MAX_BYTES or b"\0" in blob[:8000]:
        return None
    return blob.decode("utf-8", errors="replace")


def tracked_files() -> Iterator[tuple[str, str]]:
    for name in git("ls-files", "-z").decode().split("\0"):
        if not name:
            continue
        path = ROOT / name
        if path.is_file() and (text := decode(path.read_bytes())) is not None:
            yield name, text


def history() -> Iterator[tuple[str, str]]:
    seen: set[str] = set()
    for row in git("rev-list", "--objects", "--all").decode().splitlines():
        sha, _, name = row.partition(" ")
        if not name or sha in seen:
            continue
        seen.add(sha)
        if git("cat-file", "-t", sha).strip() != b"blob":
            continue
        if (text := decode(git("cat-file", "blob", sha))) is not None:
            yield f"{name} @ blob {sha[:8]}", text
    log = git("log", "--all", "--format=%H%x00%B%x01").decode("utf-8", errors="replace")
    for entry in log.split("\x01"):
        sha, _, body = entry.strip().partition("\0")
        if sha:
            yield f"commit message {sha[:8]}", body


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--history", action="store_true", help="scan the whole git history")
    ap.add_argument(
        "--require-extra",
        action="store_true",
        help="fail if no extra personal strings are configured (CI sets this)",
    )
    args = ap.parse_args(argv)

    extras = load_extra_patterns()
    if args.require_extra and not extras:
        print("FAIL: PII_PATTERNS is empty. Set the repository secret of that name.")
        return 1

    sources = history() if args.history else tracked_files()
    findings = [f for where, text in sources for f in scan_text(where, text, extras)]
    for f in findings:
        print(f"{f.where}:{f.line}: {f.check}: {f.shown}")
    scope = "history" if args.history else "tracked files"
    extra_note = f"{len(extras)} extra strings" if extras else "no extra strings configured"
    if findings:
        print(f"FAIL: {len(findings)} personal-detail findings in {scope} ({extra_note}).")
        return 1
    print(f"OK: no personal details found in {scope} ({extra_note}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
