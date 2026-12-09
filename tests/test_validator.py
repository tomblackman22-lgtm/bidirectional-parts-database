"""Phase 3: database loading, fitment along chains, the validator and logged runs."""

from __future__ import annotations

import json

import pytest

from partsdb.database import build, connect
from partsdb.fitment import baseline, derive, listed_parts, oem_fitment
from partsdb.validator import Settings, copy_groups, decide, validated_edges
from partsdb.world.generate import generate, write


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    out = tmp_path_factory.mktemp("db")
    write(generate(101), out)
    c = connect(build(out))
    yield c
    c.close()


def test_hand_worked_chain():
    """Brand part P cites Q, Q cites OEM part O1, and P also cites O2 directly."""
    edges = {"P": {"Q", "O2"}, "Q": {"O1"}}
    fit = {"O1": {1, 2}, "O2": {2, 3}}
    got = derive(edges, fit, ["P", "Q"])
    assert got["P"] == {2: 1, 3: 1, 1: 2}  # vehicle 2 is reached in one hop via O2
    assert got["Q"] == {1: 1, 2: 1}


def test_fitment_stops_where_links_stop():
    assert derive({"P": {"Q"}}, {"O": {1}}, ["P"]) == {"P": {}}


def test_database_holds_every_catalogue_row(con):
    rows = con.execute("SELECT count(*) FROM catalogue_row").fetchone()[0]
    read = con.execute("SELECT sum(extracted) FROM catalogue_row").fetchone()[0]
    assert rows > 10_000 and read / rows > 0.95
    oem = con.execute(
        "SELECT count(*) FROM part p JOIN brand b USING(brand_id) WHERE b.kind='oem'"
    ).fetchone()[0]
    assert oem == con.execute("SELECT count(DISTINCT part_key) FROM oem_fitment").fetchone()[0]


def test_aftermarket_fitment_is_never_stored(con):
    stored = con.execute(
        "SELECT count(*) FROM oem_fitment f JOIN part p USING(part_key) "
        "JOIN brand b USING(brand_id) WHERE b.kind != 'oem'"
    ).fetchone()[0]
    assert stored == 0


def test_the_copying_supplier_is_detected(con):
    groups = copy_groups(con, 0.5)
    assert len(set(groups.values())) == len(groups) - 1


def test_validated_fitment_is_a_subset_of_the_baseline(con):
    fit, parts = oem_fitment(con), listed_parts(con)
    base = baseline(con)
    checked = derive(validated_edges(decide(con, Settings())), fit, parts)
    for p in parts:
        assert set(checked[p]) <= set(base[p])


def test_number_only_key_merges_more(con):
    pairs = lambda d: sum(len(v) for v in d.values())  # noqa: E731
    assert pairs(baseline(con, "number")) > pairs(baseline(con))


def test_unknown_number_is_rejected_with_a_reason(con):
    a = listed_parts(con)[0]
    con.execute(
        "INSERT INTO claim(supplier_id, source_row, ref_index, raw_number, from_key, to_key,"
        " extraction_method) VALUES (0, 'X', 0, 'Z1', ?, 'KOBUND|NOSUCHNUMBER', 'rules')",
        (a,),
    )
    d = decide(con, Settings())[(a, "KOBUND|NOSUCHNUMBER")]
    assert d.status == "rejected" and d.evidence["failed"] == "unknown number"
    con.rollback()


def test_settings_come_from_config():
    s = Settings.from_config({"validator": {"dim_tolerance": 3}})
    assert s.dim_tolerance == 3 and s.min_independent == 2


def test_every_logged_run_has_a_results_file():
    from partsdb.config import repo_path

    runs = sorted(repo_path("results/validator/runs").glob("*.json"))
    assert runs, "no logged runs"
    for i, path in enumerate(runs):
        assert path.name.startswith(f"{i:02d}-")
        r = json.loads(path.read_text(encoding="utf-8"))
        assert r["fictional"] and r["change"] and len(r["seeds"]) == 5
        assert "+uncommitted" not in r["commit"], f"{path.name} ran on uncommitted code"
