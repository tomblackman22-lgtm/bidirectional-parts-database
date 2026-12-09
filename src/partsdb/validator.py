"""The validator: a link passes fitment on only with the evidence agreed in PLAN.md section 5.

Reads only the database built from `world/`. Settings come from `config.yaml` under
`validator:`, so each logged run changes one setting there, in its own commit.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field

from partsdb.world.numbers import OEM_STYLES


@dataclass(frozen=True)
class Settings:
    dim_tolerance: int = 0  # largest difference in a dimension still counted as agreeing
    copy_share: float = 0.5  # share of identical rows above which two suppliers are copies
    min_independent: int = 2  # independent suppliers needed for support
    threshold: int = 0  # least confidence for a validated link
    attributes_from: str = "part"  # part: most common value over all rows; row: claim's row
    # Also supported: one supplier, confidence at least this (None: off). DECISIONS.md.
    single_supplier_min_confidence: int | None = None

    @classmethod
    def from_config(cls, cfg: dict) -> Settings:
        return cls(**cfg.get("validator", {}))


@dataclass
class Decision:
    status: str  # validated | unvalidated | rejected
    confidence: int
    evidence: dict = field(default_factory=dict)


ATTRS = ("side", "dim_a", "dim_b")


def _parts(con: sqlite3.Connection) -> dict[str, dict]:
    rows = con.execute(
        "SELECT p.part_key, p.part_type, p.side, p.dim_a, p.dim_b, b.kind, b.name, "
        "m.number_style, p.number_raw FROM part p JOIN brand b ON b.brand_id = p.brand_id "
        "LEFT JOIN make m ON m.name = b.name"
    )
    return {
        r[0]: {
            "part_type": r[1],
            "side": r[2],
            "dim_a": r[3],
            "dim_b": r[4],
            "kind": r[5],
            "style": r[7],
            "number": r[8],
        }  # fmt: skip
        for r in rows
    }


def copy_groups(con: sqlite3.Connection, share: float) -> dict[int, int]:
    """Suppliers whose rows repeat another's word for word are treated as one source.
    Returns each supplier's source id."""
    texts: dict[int, set[tuple[str, str]]] = {}
    for sid, key, text in con.execute("SELECT supplier_id, part_key, raw_text FROM catalogue_row"):
        texts.setdefault(sid, set()).add((key, text))
    parent = {s: s for s in texts}

    def root(s: int) -> int:
        while parent[s] != s:
            s = parent[s]
        return s

    ids = sorted(texts)
    for i, a in enumerate(ids):
        for b in ids[i + 1 :]:
            common = len(texts[a] & texts[b])
            if common / min(len(texts[a]), len(texts[b])) > share:
                parent[root(b)] = root(a)
    return {s: root(s) for s in ids}


def _row_attrs(con: sqlite3.Connection) -> dict[tuple[int, str], dict]:
    return {
        (sid, row): {"side": side, "dim_a": a, "dim_b": b, "part_type": desc}
        for sid, row, desc, side, a, b in con.execute(
            "SELECT supplier_id, source_row, description, side, dim_a, dim_b FROM catalogue_row"
        )
    }


def decide(con: sqlite3.Connection, s: Settings) -> dict[tuple[str, str], Decision]:
    parts = _parts(con)
    source = copy_groups(con, s.copy_share)
    styles = {st.name: st for st in OEM_STYLES}
    rows = _row_attrs(con) if s.attributes_from == "row" else {}
    links: dict[tuple[str, str], list[tuple[int, str]]] = {}
    for sid, row, a, b in con.execute(
        "SELECT supplier_id, source_row, from_key, to_key FROM claim"
    ):
        if a != b:
            links.setdefault((a, b), []).append((sid, row))

    out = {}
    for (a, b), claims in sorted(links.items()):
        ev: dict = {"suppliers": sorted({sid for sid, _ in claims})}
        x, y = parts.get(a), parts.get(b)
        if s.attributes_from == "row":
            x = {**(x or {}), **rows[claims[0]]}
        # 1. Number integrity: the number is known, and an OEM number passes its check.
        if y is None:
            out[(a, b)] = Decision("rejected", 0, {**ev, "failed": "unknown number"})
            continue
        if y["kind"] == "oem" and not styles[y["style"]].is_valid(y["number"]):
            out[(a, b)] = Decision("rejected", 0, {**ev, "failed": "check character"})
            continue
        conf = 20
        # 2. Same part type (unknown if the target has no type).
        if y["part_type"] and x and x["part_type"] and x["part_type"] != y["part_type"]:
            out[(a, b)] = Decision("rejected", conf, {**ev, "failed": "part type"})
            continue
        conf += 20 if (y["part_type"] and x and x["part_type"]) else 0
        # 3. Attributes agree; a missing value is unknown, not agreeing.
        known = agree = 0
        failed = None
        for attr in ATTRS:
            u, v = (x or {}).get(attr), y.get(attr)
            if u is None or v is None:
                continue
            known += 1
            ok = u == v if attr == "side" else abs(int(u) - int(v)) <= s.dim_tolerance
            if ok:
                agree += 1
            else:
                failed = f"{attr} disagrees"
                break
        if failed:
            out[(a, b)] = Decision("rejected", conf, {**ev, "failed": failed})
            continue
        sided = y.get("side") is not None or (x or {}).get("side") is not None
        needed = 3 if sided else 2
        all_known = agree >= needed
        conf += round(30 * agree / needed)
        # 4. Support: independent suppliers, or every attribute known and agreeing.
        independent = len({source[sid] for sid, _ in claims})
        ev["independent_suppliers"] = independent
        conf += 30 if independent >= s.min_independent else 15
        single = s.single_supplier_min_confidence
        supported = (
            independent >= s.min_independent
            or all_known
            or (single is not None and min(conf, 100) >= single)
        )
        status = "validated" if supported and conf >= s.threshold else "unvalidated"
        out[(a, b)] = Decision(status, min(conf, 100), ev)
    return out


def validated_edges(decisions: dict[tuple[str, str], Decision]) -> dict[str, set[str]]:
    edges: dict[str, set[str]] = {}
    for (a, b), d in decisions.items():
        if d.status == "validated":
            edges.setdefault(a, set()).add(b)
    return edges


def save(con: sqlite3.Connection, run_id: str, decisions: dict[tuple[str, str], Decision]) -> None:
    con.execute("DELETE FROM link_decision WHERE run_id=?", (run_id,))
    con.executemany(
        "INSERT INTO link_decision VALUES (?,?,?,?,?,?)",
        [
            (run_id, a, b, d.status, d.confidence, json.dumps(d.evidence, sort_keys=True))
            for (a, b), d in decisions.items()
        ],  # fmt: skip
    )
    con.commit()
