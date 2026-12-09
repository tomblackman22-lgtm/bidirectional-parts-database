"""Lookup in both directions (docs/ARCHITECTURE.md, The lookup).

Enter any part number and get back:

- for an OEM part: the vehicles it fits, and every aftermarket or performance part that
  traces to it, each with the trail of links that leads there;
- for an aftermarket or performance part: the OEM parts it traces to, each with its trail,
  the vehicles those fit, and the equivalent parts from other brands.

Only validated links pass fitment on. Links that are unvalidated or rejected are listed
with their reason, but pass on nothing. A part whose validated links reach OEM parts of
different part types, or of opposite sides, is in conflict: every conflict is listed with
both trails and nothing is resolved silently.

The lookup reads only the database built from `world/` and the validator's decisions.
"""

from __future__ import annotations

import sqlite3
from collections import deque
from dataclasses import dataclass, field

from partsdb.identity import normalise
from partsdb.validator import Decision

OPPOSITE = {"L": "R", "R": "L"}


@dataclass
class Index:
    """Everything a lookup needs, loaded once per database."""

    parts: dict[str, dict]
    by_number: dict[str, list[str]]
    fits: dict[str, set[int]]
    vehicles: dict[int, dict]
    forward: dict[str, set[str]]  # validated links as stated: listed part -> cited part
    backward: dict[str, set[str]]  # the same links, followed the other way
    other: dict[str, list[dict]] = field(default_factory=dict)  # unvalidated and rejected


def build_index(con: sqlite3.Connection, decisions: dict[tuple[str, str], Decision]) -> Index:
    parts, by_number = {}, {}
    for r in con.execute(
        "SELECT p.part_key, p.number_raw, p.number_norm, p.part_type, p.side, p.dim_a, "
        "p.dim_b, b.name, b.kind FROM part p JOIN brand b USING(brand_id)"
    ):
        parts[r[0]] = {"key": r[0], "number": r[1], "part_type": r[3], "side": r[4] or "",
                       "dim_a": r[5], "dim_b": r[6], "brand": r[7], "kind": r[8]}  # fmt: skip
        by_number.setdefault(r[2], []).append(r[0])
    fits: dict[str, set[int]] = {}
    for key, vid in con.execute("SELECT part_key, vehicle_id FROM oem_fitment"):
        fits.setdefault(key, set()).add(vid)
    vehicles = {
        r[0]: {"make": r[1], "model": r[2], "years": f"{r[3]}-{r[4]}", "engine": r[5]}
        for r in con.execute(
            "SELECT v.vehicle_id, mk.name, m.name, m.year_from, m.year_to, v.engine_code "
            "FROM vehicle v JOIN model m USING(model_id) JOIN make mk USING(make_id)"
        )
    }
    forward: dict[str, set[str]] = {}
    backward: dict[str, set[str]] = {}
    other: dict[str, list[dict]] = {}
    for (a, b), d in sorted(decisions.items()):
        if a == b:
            continue
        if d.status == "validated":
            forward.setdefault(a, set()).add(b)
            backward.setdefault(b, set()).add(a)
        else:
            note = {"from": a, "to": b, "status": d.status, "confidence": d.confidence,
                    "reason": d.evidence.get("failed", "not enough support")}  # fmt: skip
            other.setdefault(a, []).append(note)
            other.setdefault(b, []).append(note)
    for keys in by_number.values():
        keys.sort()
    return Index(parts, by_number, fits, vehicles, forward, backward, other)


def find(index: Index, number: str, brand: str | None = None) -> list[str]:
    """The parts a typed number could mean. Without a brand, every brand that uses it."""
    keys = index.by_number.get(normalise(number), [])
    if brand is not None:
        keys = [k for k in keys if k.split("|", 1)[0] == normalise(brand)]
    return list(keys)


def _trails(start: str, edges: dict[str, set[str]]) -> dict[str, list[str]]:
    """Fewest-hop trail from start to every part reachable over edges (ties broken by key)."""
    parent: dict[str, str | None] = {start: None}
    queue = deque([start])
    while queue:
        x = queue.popleft()
        for y in sorted(edges.get(x, ())):
            if y not in parent:
                parent[y] = x
                queue.append(y)
    out = {}
    for node in parent:
        path, n = [], node
        while n is not None:
            path.append(n)
            n = parent[n]
        out[node] = path[::-1]
    return out


def _is_oem(index: Index, key: str) -> bool:
    return index.parts.get(key, {}).get("kind") == "oem"


def traced_oem(index: Index, key: str) -> dict[str, list[str]]:
    """OEM parts reached from a part over validated links as stated, with trails."""
    return {k: t for k, t in _trails(key, index.forward).items() if k != key and _is_oem(index, k)}


def traced_by(index: Index, oem_key: str) -> dict[str, list[str]]:
    """Parts that trace to an OEM part, with the trail from each part to it."""
    back = _trails(oem_key, index.backward)
    return {k: t[::-1] for k, t in back.items() if k != oem_key and not _is_oem(index, k)}


def conflicts(index: Index, traced: dict[str, list[str]]) -> list[dict]:
    """Pairs of reached OEM parts with different part types or opposite sides."""
    out = []
    keys = sorted(traced)
    for i, a in enumerate(keys):
        for b in keys[i + 1 :]:
            pa, pb = index.parts[a], index.parts[b]
            why = []
            if pa["part_type"] != pb["part_type"]:
                why.append(f"part type: {pa['part_type']} against {pb['part_type']}")
            if pa["side"] and OPPOSITE.get(pa["side"]) == pb["side"]:
                why.append(f"side: {pa['side']} against {pb['side']}")
            if why:
                out.append({"oem": [a, b], "why": why, "trails": [traced[a], traced[b]]})
    return out


def _vehicle_list(index: Index, ids: set[int]) -> list[dict]:
    return [dict(index.vehicles[v], vehicle_id=v) for v in sorted(ids)]


def lookup(index: Index, key: str) -> dict:
    """Everything known about one part, in whichever direction applies."""
    if key not in index.parts:
        return {"key": key, "found": False}
    part = index.parts[key]
    result = {"key": key, "found": True, "part": part,
              "other_links": index.other.get(key, [])}  # fmt: skip
    if part["kind"] == "oem":
        equivalents = traced_by(index, key)
        result["direction"] = "from the OEM part out to equivalent parts"
        result["vehicles"] = _vehicle_list(index, index.fits.get(key, set()))
        result["equivalents"] = [
            {
                "key": k,
                "brand": index.parts[k]["brand"],
                "kind": index.parts[k]["kind"],
                "hops": len(t) - 1,
                "trail": t,
            }  # fmt: skip
            for k, t in sorted(equivalents.items(), key=lambda kv: (len(kv[1]), kv[0]))
        ]
        result["conflicts"] = []
        return result
    traced = traced_oem(index, key)
    vehicles: dict[int, str] = {}
    for oem, _trail in sorted(traced.items(), key=lambda kv: (len(kv[1]), kv[0])):
        for v in index.fits.get(oem, ()):
            vehicles.setdefault(v, oem)
    equivalents: dict[str, list[str]] = {}
    for oem in traced:
        for k, t in traced_by(index, oem).items():
            if k != key and (k not in equivalents or len(t) < len(equivalents[k])):
                equivalents[k] = t
    result["direction"] = "from the part back to the OEM parts it traces to"
    result["traced_oem"] = [
        {"key": k, "brand": index.parts[k]["brand"], "hops": len(t) - 1, "trail": t}
        for k, t in sorted(traced.items(), key=lambda kv: (len(kv[1]), kv[0]))
    ]
    result["vehicles"] = [
        dict(index.vehicles[v], vehicle_id=v, via=vehicles[v]) for v in sorted(vehicles)
    ]
    result["equivalents"] = [
        {
            "key": k,
            "brand": index.parts[k]["brand"],
            "kind": index.parts[k]["kind"],
            "via_oem": t[-1],
            "trail": t,
        }  # fmt: skip
        for k, t in sorted(equivalents.items())
    ]
    result["conflicts"] = conflicts(index, traced)
    return result
