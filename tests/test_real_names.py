"""The real-name block-list check, exercised with invented stand-in names.

Real names cannot appear in this repository, even in tests, so each test builds its own
hash file from made-up names and checks the matching rules against it.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "check_real_names", ROOT / "scripts" / "check_real_names.py"
)
names = importlib.util.module_from_spec(spec)
sys.modules["check_real_names"] = names
spec.loader.exec_module(names)


def hashes(tmp_path, listing: str):
    plain = tmp_path / "plain.txt"
    plain.write_text(listing, encoding="utf-8")
    out = tmp_path / "hashes.sha256"
    names.build(plain, out)
    return names.load_hashes(out)


def found(text: str, any_case, exact) -> list[str]:
    return [f.phrase for f in names.scan_text("x", text, any_case, exact)]


def test_any_case_names_match_whatever_the_case(tmp_path):
    a, e = hashes(tmp_path, "i Zorblax\n")
    assert found("fits the Zorblax Q7", a, e) == ["Zorblax"]
    assert found("ZORBLAX and zorblax", a, e) == ["ZORBLAX", "zorblax"]
    assert found("Zorblax's catalogue", a, e) == ["Zorblax"]
    assert found("unzorblaxed", a, e) == []


def test_word_names_match_only_title_or_upper_case(tmp_path):
    a, e = hashes(tmp_path, "c Kettle\n")
    assert found("Kettle brand pads", a, e) == ["Kettle"]
    assert found("KETTLE brand pads", a, e) == ["KETTLE"]
    assert found("put the kettle on", a, e) == []


def test_multi_word_names_with_hyphens_and_ampersands(tmp_path):
    a, e = hashes(tmp_path, "i Vorn-Pellux\ni Dab & Tel\ni Q&Z\n")
    assert found("a Vorn Pellux part", a, e) == ["Vorn Pellux"]
    assert found("a Vorn-Pellux part", a, e) == ["Vorn Pellux"]
    assert found("from Dab & Tel", a, e) == ["Dab Tel"]
    assert found("Q&Z filter", a, e) == ["Q&Z"]


def test_hash_file_holds_no_plain_names(tmp_path):
    hashes(tmp_path, "i Zorblax\nc Kettle\n")
    text = (tmp_path / "hashes.sha256").read_text(encoding="utf-8").lower()
    assert "zorblax" not in text and "kettle" not in text


def test_committed_hash_file_is_well_formed():
    a, e = names.load_hashes()
    assert len(a) + len(e) > 200
    assert all(len(h) == 64 for h in a | e)
