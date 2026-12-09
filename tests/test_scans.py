"""The personal-detail scan, the commit identity check and the number-tracing check.

Sample personal details are assembled at run time so this file does not trip the scan itself.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


scan = load("scan_personal")
emails = load("check_commit_emails")
numbers = load("check_numbers")


def checks(text: str, extras=()) -> list[str]:
    return [f.check for f in scan.scan_text("x", text, extras)]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("contact " + "someone" + "@" + "gmail.com", "email address"),
        ("path " + "C:" + "\\Users\\" + "alice\\repo", "Windows user path"),
        ("path " + "/c/" + "Users/" + "alice/repo", "Windows user path"),
        ("site at " + "SW1A" + " 1AA", "UK postcode pattern"),
        ("site at " + "M1" + " 1AE", "UK postcode pattern"),
    ],
)
def test_scan_flags_personal_details(text, expected):
    assert expected in checks(text)


@pytest.mark.parametrize(
    "text",
    [
        "296997766+someone@users.noreply.github.com",
        "Co-Authored-By: Claude <noreply@anthropic.com>",
        "owner@example.com and ops@parts.test",
        "C:\\Users\\<you>\\repo and $env:USERPROFILE",
        "site S0042 in group G07, version 3.12, 14 days, SQL1 2AB3",
    ],
)
def test_scan_allows_safe_text(text):
    assert checks(text) == []


def test_extra_strings_are_case_insensitive_and_masked():
    found = list(scan.scan_text("x", "Worked at ACME Widgets Ltd", ["acme widgets"]))
    assert [f.check for f in found] == ["personal string #1"]
    assert found[0].shown == "(hidden)"
    assert checks("the acmewidgetsmith", ["acme widgets"]) == []


def test_scan_requires_extras_when_asked(monkeypatch, tmp_path):
    monkeypatch.delenv("PII_PATTERNS", raising=False)
    monkeypatch.setattr(scan, "ROOT", tmp_path)
    assert scan.main(["--require-extra"]) == 1


def test_commit_identity_check():
    good = "1+me@users.noreply.github.com"
    rows = [
        ("a" * 40, good, good),
        ("b" * 40, good, "noreply@github.com"),
        ("c" * 40, "me" + "@" + "gmail.com", good),
    ]
    problems = emails.check(rows, {good}, {good, "noreply@github.com"})
    assert problems == ["cccccccc: author email is not the no-reply address"]


def test_number_rounding():
    assert numbers.matches("81", 0.8123, pct=True)
    assert numbers.matches("81.2", 0.8123, pct=True)
    assert not numbers.matches("82", 0.8123, pct=True)
    assert numbers.matches("1,204", 1204, pct=False)
    assert numbers.matches("0.79", 0.79, pct=False)


def test_number_tags_and_untagged_figures(tmp_path, monkeypatch):
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "r.json").write_text(json.dumps({"h1": {"recall": 0.84}}))
    monkeypatch.setattr(numbers, "ROOT", tmp_path)
    good = "Caught 84%<!-- src: results/r.json#h1.recall pct --> of stalls."
    wrong = "Caught 90%<!-- src: results/r.json#h1.recall pct --> of stalls."
    untagged = "Caught 84% of stalls for £1.20."
    fenced = "```\n84% inside a code block\n```"
    assert numbers.check_file("README.md", good) == []
    assert (
        "but results/r.json#h1.recall is 0.84" in numbers.check_file("README.md", wrong)[0].message
    )
    assert len(numbers.check_file("README.md", untagged)) == 2
    assert numbers.check_file("docs/DECISIONS.md", untagged) == []
    assert numbers.check_file("README.md", fenced) == []
