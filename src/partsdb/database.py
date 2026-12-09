"""Load one fictional world into SQLite (PLAN.md section 2).

Reads only `world/`. Claims come from the extraction rules; a row the rules cannot read is
left out and counted (docs/DECISIONS.md, Phase 3).
"""

from __future__ import annotations

import csv
import sqlite3
from collections import Counter
from pathlib import Path

from partsdb.extract import World, by_rules
from partsdb.identity import normalise, part_key

SCHEMA = """
CREATE TABLE make(make_id INTEGER PRIMARY KEY, name TEXT UNIQUE, number_style TEXT);
CREATE TABLE model(model_id INTEGER PRIMARY KEY, make_id INTEGER, name TEXT,
                   year_from INTEGER, year_to INTEGER);
CREATE TABLE vehicle(vehicle_id INTEGER PRIMARY KEY, model_id INTEGER, engine_code TEXT,
                     engine_family TEXT);
CREATE TABLE brand(brand_id INTEGER PRIMARY KEY, code TEXT UNIQUE, name TEXT, kind TEXT);
CREATE TABLE part(part_key TEXT PRIMARY KEY, brand_id INTEGER, number_raw TEXT,
                  number_norm TEXT, part_type TEXT, side TEXT, dim_a INTEGER, dim_b INTEGER,
                  engine_family TEXT, listed INTEGER);
CREATE TABLE oem_fitment(part_key TEXT, vehicle_id INTEGER, PRIMARY KEY(part_key, vehicle_id));
CREATE TABLE supplier(supplier_id INTEGER PRIMARY KEY, name TEXT UNIQUE);
CREATE TABLE catalogue_row(supplier_id INTEGER, source_row TEXT, part_key TEXT,
                           description TEXT, side TEXT, dim_a INTEGER, dim_b INTEGER,
                           raw_text TEXT, extracted INTEGER,
                           PRIMARY KEY(supplier_id, source_row));
CREATE TABLE claim(claim_id INTEGER PRIMARY KEY, supplier_id INTEGER, source_row TEXT,
                   ref_index INTEGER, raw_number TEXT, from_key TEXT, to_key TEXT,
                   extraction_method TEXT);
CREATE TABLE link_decision(run_id TEXT, from_key TEXT, to_key TEXT, status TEXT,
                           confidence INTEGER, evidence_json TEXT);
CREATE INDEX claim_from ON claim(from_key);
CREATE INDEX claim_to ON claim(to_key);
CREATE INDEX row_part ON catalogue_row(part_key);
"""


def _rows(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _int(value: str) -> int | None:
    return int(value) if value.strip() else None


def build(seed_dir: Path, db_path: Path | None = None) -> Path:
    """Write `<seed_dir>/parts.sqlite` from `world/`. Returns its path."""
    world_dir = seed_dir / "world"
    db_path = db_path or seed_dir / "parts.sqlite"
    if db_path.exists():
        db_path.unlink()
    world = World(world_dir)
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)

    makes = _rows(world_dir / "makes.csv")
    make_id = {m["make"]: i for i, m in enumerate(makes)}
    con.executemany(
        "INSERT INTO make VALUES (?,?,?)",
        [(make_id[m["make"]], m["make"], m["number_style"]) for m in makes],
    )
    models = _rows(world_dir / "models.csv")
    model_id = {(m["make"], m["model"]): i for i, m in enumerate(models)}
    con.executemany(
        "INSERT INTO model VALUES (?,?,?,?,?)",
        [
            (
                model_id[(m["make"], m["model"])],
                make_id[m["make"]],
                m["model"],
                int(m["year_from"]),
                int(m["year_to"]),
            )
            for m in models
        ],  # fmt: skip
    )
    con.executemany(
        "INSERT INTO vehicle VALUES (?,?,?,?)",
        [
            (
                int(v["vehicle_id"]),
                model_id[(v["make"], v["model"])],
                v["engine_code"],
                v["engine_family"],
            )
            for v in _rows(world_dir / "vehicles.csv")
        ],  # fmt: skip
    )
    brands = _rows(world_dir / "brands.csv")
    brand_id = {normalise(b["brand"]): i for i, b in enumerate(brands)}
    con.executemany(
        "INSERT INTO brand VALUES (?,?,?,?)",
        [
            (brand_id[normalise(b["brand"])], normalise(b["brand"]), b["brand"], b["kind"])
            for b in brands
        ],  # fmt: skip
    )
    for o in _rows(world_dir / "oem_parts.csv"):
        con.execute(
            "INSERT INTO part VALUES (?,?,?,?,?,?,?,?,?,0)",
            (
                part_key(o["make"], o["part_number"]),
                brand_id[normalise(o["make"])],
                o["part_number"],
                normalise(o["part_number"]),
                o["part_type"],
                o["side"] or None,
                _int(o["dim_a"]),
                _int(o["dim_b"]),
                o["engine_family"],
            ),  # fmt: skip
        )
    con.executemany(
        "INSERT INTO oem_fitment VALUES (?,?)",
        [
            (part_key(f["make"], f["part_number"]), int(f["vehicle_id"]))
            for f in _rows(world_dir / "oem_fitment.csv")
        ],  # fmt: skip
    )

    suppliers = [s["supplier"] for s in _rows(world_dir / "suppliers.csv")]
    supplier_id = {normalise(s): i for i, s in enumerate(suppliers)}
    con.executemany("INSERT INTO supplier VALUES (?,?)", [(i, s) for i, s in enumerate(suppliers)])

    listed: dict[str, dict] = {}
    claims = []
    for path in sorted((world_dir / "catalogues").glob("*.csv")):
        sid = supplier_id[normalise(path.stem)]
        for r in _rows(path):
            key = part_key(r["brand"], r["part_number"])
            e = by_rules(r["cross_reference"], world)
            con.execute(
                "INSERT INTO catalogue_row VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    sid,
                    r["row_id"],
                    key,
                    r["description"],
                    r["side"] or None,
                    _int(r["dim_a"]),
                    _int(r["dim_b"]),
                    r["cross_reference"],
                    int(not e.problem),
                ),  # fmt: skip
            )
            listed.setdefault(key, {"brand": normalise(r["brand"]), "raw": r["part_number"],
                                    "rows": []})  # fmt: skip
            listed[key]["rows"].append(r)
            for i, ref in enumerate(e.refs):
                claims.append((sid, r["row_id"], i, ref.number, key,
                               part_key(ref.brand, ref.number), e.method))  # fmt: skip
    con.executemany(
        "INSERT INTO claim(supplier_id, source_row, ref_index, raw_number, from_key, to_key,"
        " extraction_method) VALUES (?,?,?,?,?,?,?)",
        claims,
    )
    # A listed part's attributes: the most common value its suppliers give (blanks ignored).
    for key, info in listed.items():
        if con.execute("SELECT 1 FROM part WHERE part_key=?", (key,)).fetchone():
            con.execute("UPDATE part SET listed=1 WHERE part_key=?", (key,))
            continue
        rows = info["rows"]
        con.execute(
            "INSERT INTO part VALUES (?,?,?,?,?,?,?,?,?,1)",
            (key, brand_id[info["brand"]], info["raw"], key.split("|")[1],
             _mode(r["description"] for r in rows), _mode(r["side"] for r in rows),
             _mode_int(r["dim_a"] for r in rows), _mode_int(r["dim_b"] for r in rows), None),
        )  # fmt: skip
    con.commit()
    con.close()
    return db_path


def _mode(values) -> str | None:
    counts = Counter(v for v in values if v)
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if counts else None


def _mode_int(values) -> int | None:
    m = _mode(values)
    return int(m) if m is not None else None


def connect(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    return con
