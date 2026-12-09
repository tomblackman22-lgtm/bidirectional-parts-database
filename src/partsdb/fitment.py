"""Aftermarket-level fitment, derived by following links to OEM parts (PLAN.md section 2).

Fitment is never stored for a non-OEM part. It is the union of the OEM-level fitment of
every OEM part reached by following accepted links, as stated, from the part. Each derived
(part, vehicle) pair keeps the fewest hops by which it was reached.
"""

from __future__ import annotations

import sqlite3
from collections import deque


def oem_fitment(con: sqlite3.Connection) -> dict[str, set[int]]:
    fit: dict[str, set[int]] = {}
    for key, vehicle in con.execute("SELECT part_key, vehicle_id FROM oem_fitment"):
        fit.setdefault(key, set()).add(vehicle)
    return fit


def listed_parts(con: sqlite3.Connection) -> list[str]:
    """Non-OEM parts that appear in a supplier catalogue: the parts whose fitment is derived."""
    return [
        r[0]
        for r in con.execute(
            "SELECT p.part_key FROM part p JOIN brand b ON b.brand_id = p.brand_id "
            "WHERE p.listed = 1 AND b.kind != 'oem' ORDER BY p.part_key"
        )
    ]


def derive(
    edges: dict[str, set[str]], fit: dict[str, set[int]], parts: list[str]
) -> dict[str, dict[int, int]]:
    """For each part, {vehicle: fewest hops} over accepted links."""
    out: dict[str, dict[int, int]] = {}
    for start in parts:
        pairs: dict[int, int] = {}
        seen = {start: 0}
        queue = deque([start])
        while queue:
            x = queue.popleft()
            d = seen[x]
            for v in fit.get(x, ()):
                if x != start and v not in pairs:
                    pairs[v] = d
            for y in sorted(edges.get(x, ())):
                if y not in seen:
                    seen[y] = d + 1
                    queue.append(y)
        out[start] = pairs
    return out


def all_claims(con: sqlite3.Connection) -> dict[str, set[str]]:
    edges: dict[str, set[str]] = {}
    for a, b in con.execute("SELECT from_key, to_key FROM claim"):
        if a != b:
            edges.setdefault(a, set()).add(b)
    return edges


def number_only(key: str) -> str:
    return key.split("|", 1)[1]


def baseline(con: sqlite3.Connection, key_rule: str = "brand+number") -> dict[str, dict[int, int]]:
    """Every claim trusted. With key_rule "number", identity is the number alone, so parts
    of different brands that share a number are merged (the proposed extra run)."""
    edges, fit, parts = all_claims(con), oem_fitment(con), listed_parts(con)
    if key_rule == "brand+number":
        return derive(edges, fit, parts)
    merged_edges: dict[str, set[str]] = {}
    for a, bs in edges.items():
        merged_edges.setdefault(number_only(a), set()).update(number_only(b) for b in bs)
    merged_fit: dict[str, set[int]] = {}
    for k, vs in fit.items():
        merged_fit.setdefault(number_only(k), set()).update(vs)
    by_number = derive(merged_edges, merged_fit, sorted({number_only(p) for p in parts}))
    return {p: by_number[number_only(p)] for p in parts}
