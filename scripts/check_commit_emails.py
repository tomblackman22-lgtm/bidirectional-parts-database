"""Fail if any commit's author or committer email is not on the allow-list in config.yaml.

The allow-list is the owner's GitHub no-reply address, plus GitHub's own committer address
for merges made on the website. Checks every commit reachable from HEAD. Co-author lines in
commit messages are not identities and are not checked here; the personal-data scan allows
the Anthropic no-reply address in them.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def load_rules() -> tuple[set[str], set[str]]:
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))["git_identity"]
    return set(cfg["allowed_author_emails"]), set(cfg["allowed_committer_emails"])


def commits() -> list[tuple[str, str, str]]:
    out = subprocess.run(
        ["git", "log", "HEAD", "--format=%H%x09%ae%x09%ce"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [tuple(line.split("\t")) for line in out.splitlines() if line]  # type: ignore[misc]


def check(rows, authors: set[str], committers: set[str]) -> list[str]:
    problems = []
    for sha, author, committer in rows:
        if author.lower() not in {a.lower() for a in authors}:
            problems.append(f"{sha[:8]}: author email is not the no-reply address")
        if committer.lower() not in {c.lower() for c in committers}:
            problems.append(f"{sha[:8]}: committer email is not an allowed address")
    return problems


def main() -> int:
    authors, committers = load_rules()
    rows = commits()
    problems = check(rows, authors, committers)
    for p in problems:
        print(p)
    if problems:
        print(f"FAIL: {len(problems)} identity problems across {len(rows)} commits.")
        return 1
    print(f"OK: all {len(rows)} commits use allowed author and committer emails.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
