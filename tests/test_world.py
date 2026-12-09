"""Phase 1 acceptance tests for the fictional parts world."""

from __future__ import annotations

import csv
import hashlib
import re
from pathlib import Path

import pytest

from partsdb.identity import normalise, part_key
from partsdb.realnames import load_hashes, scan_text
from partsdb.world.generate import TRUTH_DIR, WORLD_DIR, generate, write
from partsdb.world.numbers import OEM_STYLES

ROOT = Path(__file__).resolve().parents[1]

# Modules allowed to name the ground-truth folder: the generator, which writes it, and the
# evaluation, which is the only reader.
TRUTH_READERS = {"src/partsdb/world/generate.py", "src/partsdb/evaluate.py"}


def digest(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    out = tmp_path_factory.mktemp("w101")
    w = generate(101)
    write(w, out)
    return w, out


def rows(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_same_seed_gives_identical_files(world, tmp_path):
    _, first = world
    write(generate(101), tmp_path)
    assert digest(tmp_path) == digest(first)


def test_rewriting_leaves_no_files_from_an_earlier_world(tmp_path):
    stale = tmp_path / WORLD_DIR / "catalogues" / "old.csv"
    stale.parent.mkdir(parents=True)
    stale.write_text("left over", encoding="utf-8")
    write(generate(101), tmp_path)
    assert not stale.exists()


def test_different_seeds_give_different_worlds(world, tmp_path):
    _, first = world
    write(generate(102), tmp_path)
    assert digest(tmp_path) != digest(first)


def test_sizes_match_the_brief(world):
    w, _ = world
    assert len(w.makes) == 6
    assert len(w.models) == 60
    assert 1500 <= len(w.oem) <= 2500
    assert len({o.part_type for o in w.oem}) == 15
    assert len(w.brands) == 10
    assert 5000 <= len(w.parts) <= 7000
    assert len(w.suppliers) == 8


def test_every_oem_number_passes_its_check_character(world):
    w, _ = world
    style = {m["make"]: s for m, s in zip(w.makes, OEM_STYLES, strict=True)}
    assert all(style[o.make].is_valid(o.number) for o in w.oem)


def test_part_keys_are_unique_and_use_brand_plus_normalised_number(world):
    w, _ = world
    keys = [o.key for o in w.oem] + [p.key for p in w.parts]
    assert len(keys) == len(set(keys))
    assert all(p.key == part_key(p.brand, p.number) for p in w.parts)


def test_planted_number_reuse_exists_across_brands(world):
    w, _ = world
    numbers: dict[str, set[str]] = {}
    for p in w.parts:
        numbers.setdefault(normalise(p.number), set()).add(p.brand)
    assert any(len(brands) > 1 for brands in numbers.values())
    assert any(p.reused for p in w.parts)


def test_claim_truth_agrees_with_the_groups(world):
    w, out = world
    group = {r["part_key"]: r["group"] for r in rows(out / TRUTH_DIR / "part_groups.csv")}
    for c in rows(out / TRUTH_DIR / "claims.csv"):
        written = part_key(c["written_brand"], c["written_number"])
        same_group = group.get(written) is not None and group.get(written) == group[c["from_key"]]
        assert same_group == (c["correct"] == "1"), c


def test_every_error_type_is_planted(world):
    w, _ = world
    planted = {c.error_type for c in w.claims if not c.correct}
    assert {"typo", "side", "engine", "reuse", "wrong_group"} <= planted


def test_copier_repeats_its_source_word_for_word(world):
    w, _ = world
    copier = w.suppliers[-1]
    source = {r["row_id"][3:]: r for r in w.rows[copier["copies"]]}
    copied = w.rows[copier["supplier"]]
    assert copied
    for r in copied:
        s = source[r["row_id"][3:]]
        assert {k: v for k, v in r.items() if k != "row_id"} == {
            k: v for k, v in s.items() if k != "row_id"
        }


def test_no_real_names_in_generated_files(world):
    _, out = world
    any_case, exact = load_hashes()
    found = [
        f
        for p in sorted(out.rglob("*"))
        if p.is_file()
        for f in scan_text(p.name, p.read_text(encoding="utf-8"), any_case, exact)
    ]
    assert found == []


def test_every_folder_says_the_data_is_fictional(world):
    _, out = world
    for folder in (WORLD_DIR, TRUTH_DIR):
        assert "fictional" in (out / folder / "README.txt").read_text(encoding="utf-8")


def test_only_the_evaluation_reads_the_ground_truth():
    pattern = re.compile(r"\bTRUTH_DIR\b|[\"']truth[\"/\\]")
    offenders = []
    for path in sorted((ROOT / "src").rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if rel not in TRUTH_READERS and pattern.search(path.read_text(encoding="utf-8")):
            offenders.append(rel)
    assert offenders == []
