"""Phase 5: lookup in both directions, on a small hand-worked world.

All names and numbers here are invented. The expected answers were worked out by hand
from the drawing below, not by running the code.

    Brimlox 1 ──► Vexmora 100 (OEM brake disc; vehicles 1, 2)
    Toskarn 2 ──► Brimlox 1
    Quorrin 3 ──► Vexmora 100            rejected: passes on nothing
    Zentriq 4 ──► Vexmora 100 and Ulvaro 200 (OEM brake disc; vehicle 3)
    Toskarn 5 ──► Vexmora 300 (OEM arm, L) and Vexmora 301 (OEM arm, R)   side conflict
    Quorrin 6 ──► Vexmora 300 and Vexmora 100                             type conflict
"""

from __future__ import annotations

import sqlite3

import pytest

from partsdb.database import SCHEMA
from partsdb.fitment import derive, listed_parts, oem_fitment
from partsdb.lookup import build_index, find, lookup, traced_by, traced_oem
from partsdb.validator import Decision, validated_edges

BRANDS = [(1, "VEX", "Vexmora", "oem"), (2, "ULV", "Ulvaro", "oem"),
          (3, "BRI", "Brimlox", "aftermarket"), (4, "TOS", "Toskarn", "aftermarket"),
          (5, "QUO", "Quorrin", "aftermarket"), (6, "ZEN", "Zentriq", "performance")]  # fmt: skip
PARTS = [  # key, brand_id, number, type, side, listed
    ("VEXMORA|100", 1, "100", "Brake disc", None, 0),
    ("ULVARO|200", 2, "200", "Brake disc", None, 0),
    ("VEXMORA|300", 1, "300", "Control arm", "L", 0),
    ("VEXMORA|301", 1, "301", "Control arm", "R", 0),
    ("BRIMLOX|1", 3, "1", "Brake disc", None, 1),
    ("TOSKARN|2", 4, "2", "Brake disc", None, 1),
    ("QUORRIN|3", 5, "3", "Brake disc", None, 1),
    ("ZENTRIQ|4", 6, "4", "Brake disc", None, 1),
    ("TOSKARN|5", 4, "5", "Control arm", "L", 1),
    ("QUORRIN|6", 5, "6", "Control arm", "L", 1),
    ("BRIMLOX|100", 3, "100", "Brake disc", None, 1),  # same number as the OEM disc
]
FITS = [("VEXMORA|100", 1), ("VEXMORA|100", 2), ("ULVARO|200", 3),
        ("VEXMORA|300", 4), ("VEXMORA|301", 5)]  # fmt: skip
OK, NO = Decision("validated", 100), Decision("rejected", 20, {"failed": "dim_a disagrees"})
DECISIONS = {
    ("BRIMLOX|1", "VEXMORA|100"): OK,
    ("TOSKARN|2", "BRIMLOX|1"): OK,
    ("QUORRIN|3", "VEXMORA|100"): NO,
    ("ZENTRIQ|4", "VEXMORA|100"): OK,
    ("ZENTRIQ|4", "ULVARO|200"): OK,
    ("TOSKARN|5", "VEXMORA|300"): OK,
    ("TOSKARN|5", "VEXMORA|301"): OK,
    ("QUORRIN|6", "VEXMORA|300"): OK,
    ("QUORRIN|6", "VEXMORA|100"): OK,
}


@pytest.fixture(scope="module")
def con():
    c = sqlite3.connect(":memory:")
    c.executescript(SCHEMA)
    c.executemany("INSERT INTO make VALUES (?,?,?)", [(1, "Vexmora", "x"), (2, "Ulvaro", "x")])
    c.executemany("INSERT INTO model VALUES (?,?,?,?,?)",
                  [(1, 1, "Pellin", 2010, 2016), (2, 2, "Durro", 2012, 2019)])  # fmt: skip
    c.executemany("INSERT INTO vehicle VALUES (?,?,?,?)",
                  [(1, 1, "VP1", "P"), (2, 1, "VP2", "P"), (3, 2, "UD1", "D"),
                   (4, 1, "VP1", "P"), (5, 1, "VP2", "P")])  # fmt: skip
    c.executemany("INSERT INTO brand VALUES (?,?,?,?)", BRANDS)
    c.executemany(
        "INSERT INTO part VALUES (?,?,?,?,?,?,?,?,?,?)",
        [(k, b, n, n, t, s, None, None, None, listed) for k, b, n, t, s, listed in PARTS],
    )
    c.executemany("INSERT INTO oem_fitment VALUES (?,?)", FITS)
    return c


@pytest.fixture(scope="module")
def index(con):
    return build_index(con, DECISIONS)


def keys(items):
    return [x["key"] for x in items]


def test_from_the_oem_part_out(index):
    r = lookup(index, "VEXMORA|100")
    assert [v["vehicle_id"] for v in r["vehicles"]] == [1, 2]
    assert keys(r["equivalents"]) == ["BRIMLOX|1", "QUORRIN|6", "ZENTRIQ|4", "TOSKARN|2"]
    two_hops = r["equivalents"][-1]
    assert two_hops["hops"] == 2
    assert two_hops["trail"] == ["TOSKARN|2", "BRIMLOX|1", "VEXMORA|100"]


def test_rejected_link_is_shown_but_passes_on_nothing(index):
    r = lookup(index, "QUORRIN|3")
    assert r["traced_oem"] == [] and r["vehicles"] == [] and r["equivalents"] == []
    assert r["other_links"][0]["status"] == "rejected"
    assert r["other_links"][0]["reason"] == "dim_a disagrees"
    assert "QUORRIN|3" not in keys(lookup(index, "VEXMORA|100")["equivalents"])


def test_back_along_a_chain_to_the_oem_part(index):
    r = lookup(index, "TOSKARN|2")
    assert [(t["key"], t["hops"]) for t in r["traced_oem"]] == [("VEXMORA|100", 2)]
    assert [v["vehicle_id"] for v in r["vehicles"]] == [1, 2]
    assert keys(r["equivalents"]) == ["BRIMLOX|1", "QUORRIN|6", "ZENTRIQ|4"]
    assert r["conflicts"] == []


def test_two_oem_parts_of_the_same_type_are_not_a_conflict(index):
    r = lookup(index, "ZENTRIQ|4")
    assert keys(r["traced_oem"]) == ["ULVARO|200", "VEXMORA|100"]
    assert [(v["vehicle_id"], v["via"]) for v in r["vehicles"]] == [
        (1, "VEXMORA|100"), (2, "VEXMORA|100"), (3, "ULVARO|200")]  # fmt: skip
    assert r["conflicts"] == []


def test_opposite_sides_are_a_conflict_with_both_trails(index):
    (c,) = lookup(index, "TOSKARN|5")["conflicts"]
    assert c["oem"] == ["VEXMORA|300", "VEXMORA|301"]
    assert c["why"] == ["side: L against R"]
    assert c["trails"] == [["TOSKARN|5", "VEXMORA|300"], ["TOSKARN|5", "VEXMORA|301"]]


def test_different_part_types_are_a_conflict(index):
    (c,) = lookup(index, "QUORRIN|6")["conflicts"]
    assert c["oem"] == ["VEXMORA|100", "VEXMORA|300"]
    assert c["why"] == ["part type: Brake disc against Control arm"]


def test_typed_number_without_brand_lists_every_brand(index):
    assert find(index, "1-00") == ["BRIMLOX|100", "VEXMORA|100"]
    assert find(index, "100", brand="vexmora") == ["VEXMORA|100"]
    assert lookup(index, "NOBRAND|9") == {"key": "NOBRAND|9", "found": False}


def test_both_directions_agree(index):
    for key in [k for k, *_ in PARTS]:
        for oem in traced_oem(index, key):
            assert key in traced_by(index, oem)
    for oem in ("VEXMORA|100", "ULVARO|200", "VEXMORA|300", "VEXMORA|301"):
        for key in traced_by(index, oem):
            assert oem in traced_oem(index, key)


def test_lookup_fitment_matches_derived_fitment(con, index):
    derived = derive(validated_edges(DECISIONS), oem_fitment(con), listed_parts(con))
    for key, pairs in derived.items():
        assert {v["vehicle_id"] for v in lookup(index, key)["vehicles"]} == set(pairs)
