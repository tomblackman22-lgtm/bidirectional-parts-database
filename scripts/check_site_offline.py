"""Open the demo site from the file system in headless Chrome or Edge, with the network
blocked, and fail on any console error or on a page that does not render its content.

    uv run python scripts/check_site_offline.py

The network is blocked by sending every host name to nowhere and every request to a proxy
that does not exist. Each page is loaded in a fresh profile.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"

# (page and hash, text the rendered page must contain)
CHECKS = [
    ("index.html", "Look up a part number"),
    ("index.html#k=THIODRAEL%7C6190892", "Conflict"),
    ("index.html#q=61%20908%2092", "OEM parts it traces to"),
    ("index.html#k=BIOGRIOND%7C3143273", "Links that pass on nothing"),
    ("index.html#q=no-such-number", "No part numbered"),
    ("results.html", "H1: errors rise with chain length"),
]

CANDIDATES = [
    os.environ.get("BROWSER_BIN", ""),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "google-chrome",
    "chromium",
    "chromium-browser",
]


def browser() -> str | None:
    for c in CANDIDATES:
        if c and (Path(c).exists() or shutil.which(c)):
            return c
    return None


def load(binary: str, target: str) -> tuple[str, list[str]]:
    with tempfile.TemporaryDirectory() as profile:
        proc = subprocess.run(
            [
                binary,
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                f"--user-data-dir={profile}",
                "--enable-logging=stderr",
                "--v=0",
                "--host-resolver-rules=MAP * ~NOTFOUND",
                "--proxy-server=127.0.0.1:9",
                "--allow-file-access-from-files",
                "--virtual-time-budget=5000",
                "--dump-dom",
                target,
            ],  # fmt: skip
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
    console = [
        line for line in proc.stderr.splitlines()
        if "CONSOLE" in line and re.search(r"error|uncaught", line, re.I)
    ]  # fmt: skip
    return proc.stdout, console


def main() -> int:
    binary = browser()
    if binary is None:
        print("SKIP: no Chrome or Edge found (set BROWSER_BIN).")
        return 0
    failures = 0
    for page, must in CHECKS:
        target = (DOCS / page.split("#")[0]).as_uri() + (
            "#" + page.split("#")[1] if "#" in page else ""
        )
        dom, errors = load(binary, target)
        ok = must in dom and not errors
        failures += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {page}: {'found' if must in dom else 'missing'} {must!r}"
              + (f"; console errors: {errors}" if errors else ""))  # fmt: skip
    if failures:
        print(f"FAIL: {failures} page(s).")
        return 1
    print(f"OK: {len(CHECKS)} page loads from the file system, network blocked, no console errors.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
