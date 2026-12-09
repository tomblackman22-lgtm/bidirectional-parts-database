"""The seeded generator of the fictional parts world (Phase 1).

`generate(seed)` builds the world in memory and `write(world, out_dir)` writes two folders:

- `world/`: what the database, baseline, validator and lookup may read. Vehicles, the OEM
  catalogue with OEM-level fitment, and eight supplier catalogues whose cross-reference
  text is messy and sometimes wrong.
- `truth/`: the answers, read only by the evaluation. The true equivalence group of every
  part, and for every planted cross-reference whether it is right and, if not, why.

The same seed always produces byte-identical files. Every random choice goes through one
`random.Random(seed)`, and every collection is iterated in a fixed order.
"""

from __future__ import annotations

import csv
import io
import json
import random
import shutil
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from partsdb.identity import normalise, part_key
from partsdb.world import names
from partsdb.world.numbers import BRAND_TEMPLATES, OEM_STYLES, make_brand_number, typo
from partsdb.world.params import Params
from partsdb.world.params import load as load_params

WORLD_DIR = "world"
TRUTH_DIR = "truth"  # read only by partsdb.evaluate (enforced by tests/test_world.py)

# Generic part types: (name, sided, dim_a range, dim_b range, dimension units)
PART_TYPES = [
    ("Brake disc", False, (240, 380), (10, 32), "mm"),
    ("Brake pad set", False, (90, 170), (14, 24), "mm"),
    ("Brake caliper", True, (30, 60), (90, 140), "mm"),
    ("Wheel bearing", False, (60, 120), (30, 60), "mm"),
    ("Shock absorber", True, (300, 560), (10, 30), "mm"),
    ("Coil spring", False, (220, 420), (9, 18), "mm"),
    ("Control arm", True, (280, 420), (14, 26), "mm"),
    ("Track rod end", True, (90, 180), (10, 20), "mm"),
    ("Drop link", False, (180, 320), (8, 14), "mm"),
    ("Oil filter", False, (60, 110), (70, 120), "mm"),
    ("Air filter", False, (180, 320), (40, 70), "mm"),
    ("Spark plug", False, (40, 90), (12, 21), "mm"),
    ("Water pump", False, (90, 160), (40, 80), "mm"),
    ("Exhaust back box", False, (400, 900), (60, 90), "mm"),
    ("Headlamp", True, (380, 620), (150, 260), "mm"),
]
PERFORMANCE_TYPES = {
    "Brake disc",
    "Brake pad set",
    "Shock absorber",
    "Coil spring",
    "Air filter",
    "Exhaust back box",
    "Control arm",
}
SIDES = ("L", "R")
AFTERMARKET_ONLY_SHARE = 0.20  # tier-0 rows that cite no OEM number (assumed)
LABELS = ["OE:", "OE No.", "Ref.", "OEM", "Orig. no.", "Comparison no.:"]
FREE_TEXT = [
    "as per {ref} but LH only",
    "replaces {ref} - check fitting",
    "use {ref} on later models",
    "equiv. to {ref} (old stock)",
    "fits as {ref}, see note",
]


@dataclass
class OemPart:
    key: str
    make: str
    number: str
    part_type: str
    side: str
    dim_a: int
    dim_b: int
    engine_family: str
    group: int
    vehicles: list[int]


@dataclass
class BrandPart:
    key: str
    brand: str
    number: str
    group: int
    reused: bool = False  # planted: number shared with an unrelated part of another brand


@dataclass
class Brand:
    name: str
    kind: str  # aftermarket | performance
    tier: int  # 0 cites OEM numbers; 1 cites tier 0; 2 cites tier 1 or tier 0
    template: str
    types: list[str]


@dataclass
class Claim:
    supplier: str
    row_id: str
    ref_index: int
    from_key: str
    intended_key: str
    written_brand: str
    written_number: str
    correct: bool
    error_type: str  # "" when correct
    looks_wrong: str  # why a correct claim looks suspicious, or ""
    copied_from: str  # supplier the row was copied from, or ""


@dataclass
class World:
    seed: int
    params: Params
    makes: list[dict] = field(default_factory=list)
    models: list[dict] = field(default_factory=list)
    vehicles: list[dict] = field(default_factory=list)
    oem: list[OemPart] = field(default_factory=list)
    brands: list[Brand] = field(default_factory=list)
    parts: list[BrandPart] = field(default_factory=list)
    groups: dict[int, dict] = field(default_factory=dict)
    suppliers: list[dict] = field(default_factory=list)
    rows: dict[str, list[dict]] = field(default_factory=dict)
    claims: list[Claim] = field(default_factory=list)


def _pick(rng: random.Random, weights: dict) -> str:
    keys = list(weights)
    return rng.choices(keys, weights=[float(weights[k]) for k in keys])[0]


def generate(seed: int, params: Params | None = None) -> World:
    rng = random.Random(seed)
    w = World(seed=seed, params=params or load_params())
    taken: set[str] = set()
    _vehicles(w, rng, taken)
    _oem_parts(w, rng)
    _brands(w, rng, taken)
    _brand_parts(w, rng)
    _suppliers(w, rng, taken)
    return w


# --- vehicles -------------------------------------------------------------------------


def _vehicles(w: World, rng: random.Random, taken: set[str]) -> None:
    vid = 0
    for m in range(6):
        make = names.invent(rng, taken, (2, 2))
        families = [f"{make[0]}{chr(65 + f)}" for f in range(4)]
        engines = {
            fam: [f"{fam}{rng.randint(10, 99)}", f"{fam}{rng.randint(10, 99)}"] for fam in families
        }
        w.makes.append({"make": make, "number_style": OEM_STYLES[m].name})
        for _ in range(10):
            model = names.invent(rng, taken, (1, 2))
            start = rng.randint(1998, 2018)
            end = start + rng.randint(4, 10)
            w.models.append({"make": make, "model": model, "year_from": start, "year_to": end})
            fams = rng.sample(families, rng.randint(1, 3))
            for fam in sorted(fams):
                for engine in engines[fam]:
                    w.vehicles.append(
                        {
                            "vehicle_id": vid,
                            "make": make,
                            "model": model,
                            "year_from": start,
                            "year_to": end,
                            "engine_code": engine,
                            "engine_family": fam,
                        }
                    )
                    vid += 1


# --- OEM parts ------------------------------------------------------------------------


def _oem_parts(w: World, rng: random.Random) -> None:
    used_numbers: set[str] = set()
    used_dims: set[tuple] = set()
    group = 0
    signatures: list[tuple] = []  # (part_type, side, dim_a, dim_b) of existing groups
    for m, make_row in enumerate(w.makes):
        make, style = make_row["make"], OEM_STYLES[m]
        make_vehicles = [v for v in w.vehicles if v["make"] == make]
        families = sorted({v["engine_family"] for v in make_vehicles})
        for ptype, sided, (a_lo, a_hi), (b_lo, b_hi), _ in PART_TYPES:
            for fam in families:
                fam_vehicles = [v for v in make_vehicles if v["engine_family"] == fam]
                models = sorted({v["model"] for v in fam_vehicles})
                n_variants = min(len(models), rng.randint(3, 6))
                rng.shuffle(models)
                splits = [models[i::n_variants] for i in range(n_variants)]
                for model_set in splits:
                    fits = [v["vehicle_id"] for v in fam_vehicles if v["model"] in model_set]
                    # Platform sharing: some parts copy the dimensions of an earlier part of
                    # another make, so one aftermarket part can fit both.
                    twin = None
                    candidates = [s for s in signatures if s[0] == ptype]
                    if candidates and rng.random() < 0.12:
                        twin = rng.choice(candidates)
                    if twin:
                        dim_a, dim_b = twin[2], twin[3]
                    else:
                        for _ in range(10_000):
                            dim_a, dim_b = rng.randint(a_lo, a_hi), rng.randint(b_lo, b_hi)
                            if (ptype, dim_a, dim_b) not in used_dims:
                                break
                        else:
                            raise RuntimeError(f"dimension range for {ptype} is exhausted")
                        used_dims.add((ptype, dim_a, dim_b))
                    for side in SIDES if sided else ("",):
                        sig = (ptype, side, dim_a, dim_b)
                        existing = next((g for g, d in w.groups.items() if d["sig"] == sig), None)
                        if existing is None:
                            group += 1
                            gid = group
                            w.groups[gid] = {"sig": sig, "oem": [], "parts": []}
                            signatures.append(sig)
                        else:
                            gid = existing
                        while True:
                            number = style.make(rng)
                            if normalise(number) not in used_numbers:
                                used_numbers.add(normalise(number))
                                break
                        part = OemPart(
                            key=part_key(make, number),
                            make=make,
                            number=number,
                            part_type=ptype,
                            side=side,
                            dim_a=dim_a,
                            dim_b=dim_b,
                            engine_family=fam,
                            group=gid,
                            vehicles=fits,
                        )
                        w.oem.append(part)
                        w.groups[gid]["oem"].append(part.key)


# --- aftermarket and performance brands -------------------------------------------------


def _brands(w: World, rng: random.Random, taken: set[str]) -> None:
    all_types = [t[0] for t in PART_TYPES]
    tiers = [0, 0, 0, 0, 0, 1, 1, 2, 2, 2]
    templates = BRAND_TEMPLATES[:]
    rng.shuffle(templates)
    for i, tier in enumerate(tiers):
        kind = "performance" if tier == 2 else "aftermarket"
        pool = sorted(PERFORMANCE_TYPES) if kind == "performance" else all_types
        types = sorted(rng.sample(pool, rng.randint(len(pool) // 2, len(pool))))
        w.brands.append(Brand(names.invent(rng, taken), kind, tier, templates[i], types))


def _brand_parts(w: World, rng: random.Random, target: int = 6000) -> None:
    offers = [
        (gid, b) for gid in sorted(w.groups) for b in w.brands if w.groups[gid]["sig"][0] in b.types
    ]
    q = min(1.0, target / max(1, len(offers)))
    used: dict[str, set[str]] = {b.name: set() for b in w.brands}
    for gid, brand in offers:
        if rng.random() >= q:
            continue
        while True:
            number = make_brand_number(brand.template, rng)
            if normalise(number) not in used[brand.name]:
                break
        used[brand.name].add(normalise(number))
        part = BrandPart(part_key(brand.name, number), brand.name, number, gid)
        w.parts.append(part)
        w.groups[gid]["parts"].append(part.key)
    # Planted reuse: some numbers are given, normalised, to an unrelated part of another
    # brand, so that a claim naming the wrong brand points at a real but wrong part.
    reuse = int(len(w.parts) * float(w.params["cross_brand_reuse_rate"]))
    for source in rng.sample(w.parts, reuse):
        others = [b for b in w.brands if b.name != source.brand]
        brand = rng.choice(others)
        if normalise(source.number) in used[brand.name]:
            continue
        unrelated = [
            g
            for g in sorted(w.groups)
            if g != source.group and w.groups[g]["sig"][0] in brand.types
        ]
        if not unrelated:
            continue
        gid = rng.choice(unrelated)
        used[brand.name].add(normalise(source.number))
        part = BrandPart(
            part_key(brand.name, source.number), brand.name, source.number, gid, reused=True
        )
        w.parts.append(part)
        w.groups[gid]["parts"].append(part.key)


# --- supplier catalogues ------------------------------------------------------------------


def _suppliers(w: World, rng: random.Random, taken: set[str]) -> None:
    by_tier = {t: [b for b in w.brands if b.tier == t] for t in (0, 1, 2)}
    # Eight suppliers: four list tier-0 parts against OEM numbers, one lists tier-1 parts
    # against tier-0 numbers, two list performance parts against aftermarket numbers, and
    # one copies most of its rows from another supplier, mistakes included.
    plan = [(0, 2), (0, 2), (0, 2), (0, 2), (1, 2), (2, 2), (2, 2)]
    for tier, n_brands in plan:
        pool = by_tier[tier]
        carried = sorted(rng.sample(pool, min(n_brands, len(pool))), key=lambda b: b.name)
        w.suppliers.append(
            {
                "supplier": names.invent(rng, taken),
                "lists_tier": tier,
                "brands": [b.name for b in carried],
                "copies": "",
            }
        )
    copier_source = w.suppliers[1]["supplier"]
    w.suppliers.append(
        {
            "supplier": names.invent(rng, taken),
            "lists_tier": 0,
            "brands": w.suppliers[1]["brands"],
            "copies": copier_source,
        }
    )
    for s in w.suppliers:
        if not s["copies"]:
            w.rows[s["supplier"]] = _catalogue(w, rng, s)
    copier = w.suppliers[-1]
    w.rows[copier["supplier"]] = _copy_catalogue(w, rng, copier)


def _part_index(w: World) -> dict[str, object]:
    idx: dict[str, object] = {p.key: p for p in w.parts}
    idx.update({p.key: p for p in w.oem})
    return idx


def _catalogue(w: World, rng: random.Random, supplier: dict) -> list[dict]:
    p = w.params
    rows = []
    listed = [part for part in w.parts if part.brand in supplier["brands"]]
    listed = rng.sample(listed, int(len(listed) * 0.85))
    listed.sort(key=lambda x: x.key)
    for n, part in enumerate(listed):
        group = w.groups[part.group]
        tier = supplier["lists_tier"]
        peers = [k for k in group["parts"] if k != part.key]
        if tier == 0:
            targets = list(group["oem"])
            extra = [k for k in peers if _tier_of(w, k) == 0]
            # Some rows cite only other aftermarket numbers, never the OEM number, which
            # makes the longer chains that H1 needs.
            if extra and rng.random() < AFTERMARKET_ONLY_SHARE:
                targets, extra = extra, []
        else:
            # Tier 1 cites tier 0; tier 2 cites tier 1 where it can, otherwise tier 0.
            targets = [k for k in peers if _tier_of(w, k) == tier - 1]
            if not targets and tier == 2:
                targets = [k for k in peers if _tier_of(w, k) == 0]
            extra = []
        if not targets:
            continue
        rng.shuffle(targets)
        k = int(_pick(rng, p["refs_per_part"]))
        refs = targets[:k]
        if len(refs) < k and extra:
            refs += rng.sample(extra, min(len(extra), k - len(refs)))
        # A part's references are spread over one or more rows, a few numbers per cell.
        line = 0
        while refs:
            size = max(1, int(_pick(rng, p["refs_per_cell"])))
            chunk, refs = refs[:size], refs[size:]
            row_id = f"{supplier['supplier'][:3].upper()}{n:05d}-{line}"
            rows.append(_render_row(w, rng, supplier["supplier"], row_id, part, chunk))
            line += 1
    return rows


def _tier_of(w: World, key: str) -> int:
    tiers = {normalise(b.name): b.tier for b in w.brands}
    return tiers.get(key.split("|")[0], -1)  # -1: OEM


def _render_row(
    w: World, rng: random.Random, supplier: str, row_id: str, part: BrandPart, refs: list[str]
) -> dict:
    p = w.params
    idx = _part_index_cached(w)
    sig = w.groups[part.group]["sig"]
    pieces = []
    for i, intended in enumerate(refs):
        written_brand, written_number, error, looks = _plant(w, rng, intended, part)
        target = idx.get(intended)
        is_oem = isinstance(target, OemPart)
        text = written_number
        if not error and is_oem and rng.random() < float(p["regroup_rate"]):
            style = OEM_STYLES[[m["make"] for m in w.makes].index(target.make)]
            text = style.regroup(written_number, rng)
            looks = looks or "unusual grouping"
        # Only a maker's own number may be written without its brand.
        written_is_oem = written_brand in {m["make"] for m in w.makes}
        if not written_is_oem or rng.random() < float(p["oem_brand_prefix_rate"]):
            text = f"{_brand_case(rng, written_brand)} {text}"
        if rng.random() < float(p["label_rate"]):
            text = f"{rng.choice(LABELS)} {text}"
        pieces.append(text)
        correct = not error
        w.claims.append(
            Claim(
                supplier,
                row_id,
                i,
                part.key,
                intended,
                written_brand,
                written_number,
                correct,
                error,
                looks if correct else "",
                "",
            )
        )
    if rng.random() < float(p["free_text_rate"]):
        cell = rng.choice(FREE_TEXT).format(ref=pieces[0])
        if len(pieces) > 1:
            cell += _pick(rng, p["separators"]) + _pick(rng, p["separators"]).join(pieces[1:])
    else:
        cell = _pick(rng, p["separators"]).join(pieces)
    side, dim_a, dim_b = sig[1], sig[2], sig[3]
    attrs = {"side": side, "dim_a": str(dim_a), "dim_b": str(dim_b)}
    for k in list(attrs):
        r = rng.random()
        if r < float(p["attr_missing_rate"]):
            attrs[k] = ""
        elif r < float(p["attr_missing_rate"]) + float(p["attr_wrong_rate"]) and attrs[k]:
            if k == "side":
                attrs[k] = {"L": "R", "R": "L"}[attrs[k]]
            else:
                attrs[k] = str(int(attrs[k]) + rng.choice([-2, -1, 1, 2]))
    return {
        "row_id": row_id,
        "brand": _brand_case(rng, part.brand),
        "part_number": part.number,
        "description": sig[0],
        "side": attrs["side"],
        "dim_a": attrs["dim_a"],
        "dim_b": attrs["dim_b"],
        "cross_reference": cell,
    }


_IDX_CACHE: dict[int, dict] = {}


def _part_index_cached(w: World) -> dict:
    key = id(w)
    if key not in _IDX_CACHE or len(_IDX_CACHE[key]) != len(w.parts) + len(w.oem):
        _IDX_CACHE[key] = _part_index(w)
    return _IDX_CACHE[key]


def _brand_case(rng: random.Random, name: str) -> str:
    return rng.choice([name, name, name.upper(), name.lower(), f" {name}"])


def _plant(
    w: World, rng: random.Random, intended: str, listed: BrandPart
) -> tuple[str, str, str, str]:
    """Decide whether this reference is written wrongly. Returns brand, number, error, looks."""
    idx = _part_index_cached(w)
    target = idx[intended]
    brand = target.make if isinstance(target, OemPart) else target.brand
    if rng.random() >= float(w.params["claim_error_rate"]):
        return brand, target.number, "", ""
    error = _pick(rng, w.params["error_mix"])
    if isinstance(target, OemPart):
        siblings = [
            o
            for o in w.oem
            if o.make == target.make and o.part_type == target.part_type and o.group != target.group
        ]
        if error == "side" and target.side:
            twin = next(
                (
                    o
                    for o in siblings
                    if o.engine_family == target.engine_family
                    and o.side != target.side
                    and (o.dim_a, o.dim_b) == (target.dim_a, target.dim_b)
                ),
                None,
            )
            if twin:
                return brand, twin.number, "side", ""
        if error == "engine":
            near = [
                o
                for o in siblings
                if o.engine_family != target.engine_family and o.side == target.side
            ]
            if near:
                return brand, rng.choice(near).number, "engine", ""
    if error == "reuse":
        reused = [
            x
            for x in w.parts
            if x.reused
            and x.group != listed.group
            and normalise(x.number) == normalise(getattr(target, "number", ""))
        ]
        if reused:
            return reused[0].brand, target.number, "reuse", ""
        others = [x for x in w.parts if x.reused and x.group != listed.group]
        if others:
            x = rng.choice(others)
            return x.brand, x.number, "reuse", ""
    if error == "wrong_group":
        pool = w.oem if isinstance(target, OemPart) else w.parts
        same_type = [
            o
            for o in pool
            if w.groups[o.group]["sig"][0] == w.groups[target.group]["sig"][0]
            and o.group != target.group
        ]
        if same_type:
            o = rng.choice(same_type)
            return (o.make if isinstance(o, OemPart) else o.brand), o.number, "wrong_group", ""
    return brand, typo(target.number, rng), "typo", ""


def _copy_catalogue(w: World, rng: random.Random, copier: dict) -> list[dict]:
    source = copier["copies"]
    rows = []
    for row in w.rows[source]:
        if rng.random() < float(w.params["copy_share"]):
            new_id = copier["supplier"][:3].upper() + row["row_id"][3:]
            rows.append({**row, "row_id": new_id})
            for c in [c for c in w.claims if c.supplier == source and c.row_id == row["row_id"]]:
                w.claims.append(
                    Claim(
                        copier["supplier"],
                        new_id,
                        c.ref_index,
                        c.from_key,
                        c.intended_key,
                        c.written_brand,
                        c.written_number,
                        c.correct,
                        c.error_type,
                        c.looks_wrong,
                        source,
                    )
                )
    return rows


# --- writing --------------------------------------------------------------------------------


def _csv(rows: list[dict], columns: list[str]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def _put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def write(w: World, out_dir: Path) -> None:
    """Write `world/` (inputs) and `truth/` (answers) under out_dir."""
    world, truth = out_dir / WORLD_DIR, out_dir / TRUTH_DIR
    for folder in (world, truth):  # leave nothing behind from an earlier world
        if folder.exists():
            shutil.rmtree(folder)
    notice = "All data in this folder is fictional. No real vehicle, brand or part number.\n"
    _put(world / "README.txt", notice)
    _put(truth / "README.txt", notice + "Answers. Read only by the evaluation.\n")
    _put(world / "makes.csv", _csv(w.makes, ["make", "number_style"]))
    _put(world / "models.csv", _csv(w.models, ["make", "model", "year_from", "year_to"]))
    _put(
        world / "vehicles.csv",
        _csv(
            w.vehicles,
            ["vehicle_id", "make", "model", "year_from", "year_to", "engine_code", "engine_family"],
        ),
    )
    _put(
        world / "part_types.csv",
        _csv(
            [{"part_type": t[0], "sided": int(t[1]), "units": t[4]} for t in PART_TYPES],
            ["part_type", "sided", "units"],
        ),
    )
    _put(
        world / "brands.csv",
        _csv(
            [{"brand": b.name, "kind": b.kind} for b in w.brands]
            + [{"brand": m["make"], "kind": "oem"} for m in w.makes],
            ["brand", "kind"],
        ),
    )
    oem_rows = [
        {
            "make": o.make,
            "part_number": o.number,
            "part_type": o.part_type,
            "side": o.side,
            "dim_a": o.dim_a,
            "dim_b": o.dim_b,
            "engine_family": o.engine_family,
        }
        for o in w.oem
    ]
    _put(
        world / "oem_parts.csv",
        _csv(
            oem_rows,
            ["make", "part_number", "part_type", "side", "dim_a", "dim_b", "engine_family"],
        ),
    )
    fit = [
        {"make": o.make, "part_number": o.number, "vehicle_id": v}
        for o in w.oem
        for v in o.vehicles
    ]
    _put(world / "oem_fitment.csv", _csv(fit, ["make", "part_number", "vehicle_id"]))
    _put(
        world / "suppliers.csv",
        _csv([{"supplier": s["supplier"]} for s in w.suppliers], ["supplier"]),
    )
    cat_cols = [
        "row_id",
        "brand",
        "part_number",
        "description",
        "side",
        "dim_a",
        "dim_b",
        "cross_reference",
    ]
    for s in w.suppliers:
        _put(
            world / "catalogues" / f"{s['supplier'].lower()}.csv",
            _csv(w.rows[s["supplier"]], cat_cols),
        )

    groups = [
        {"part_key": k, "group": gid, "kind": "oem" if k in w.groups[gid]["oem"] else "brand"}
        for gid in sorted(w.groups)
        for k in w.groups[gid]["oem"] + w.groups[gid]["parts"]
    ]
    _put(truth / "part_groups.csv", _csv(groups, ["part_key", "group", "kind"]))
    claim_cols = [
        "supplier", "row_id", "ref_index", "from_key", "intended_key", "written_brand",
        "written_number", "correct", "error_type", "looks_wrong", "copied_from",
    ]  # fmt: skip
    _put(
        truth / "claims.csv",
        _csv([{**c.__dict__, "correct": int(c.correct)} for c in w.claims], claim_cols),
    )
    supplier_roles = [{**s, "brands": ";".join(s["brands"])} for s in w.suppliers]
    _put(
        truth / "suppliers.csv",
        _csv(supplier_roles, ["supplier", "lists_tier", "brands", "copies"]),
    )
    meta = {
        "seed": w.seed,
        "fictional": True,
        "settings": w.params.values,
        "settings_source": w.params.source,
        "counts": {
            "makes": len(w.makes),
            "models": len(w.models),
            "vehicles": len(w.vehicles),
            "oem_parts": len(w.oem),
            "aftermarket_and_performance_parts": len(w.parts),
            "brands": len(w.brands),
            "suppliers": len(w.suppliers),
            "catalogue_rows": sum(len(r) for r in w.rows.values()),
            "claims": len(w.claims),
            "wrong_claims": sum(not c.correct for c in w.claims),
        },
        # The mix actually planted. Side and engine errors only apply to OEM references;
        # where one does not apply, a typo is planted instead.
        "planted_error_mix": dict(
            sorted(Counter(c.error_type for c in w.claims if not c.correct).items())
        ),
    }
    _put(truth / "generation.json", json.dumps(meta, indent=2, sort_keys=True) + "\n")


def chain_lengths(w: World) -> dict[str, int]:
    """For each listed part, the fewest cross-reference hops, as written, to an OEM part.

    Counted over all claims, right or wrong, because that is what a lookup would follow.
    """
    from collections import deque

    oem = {o.key for o in w.oem}
    adj: dict[str, set[str]] = {}
    for c in w.claims:
        adj.setdefault(c.from_key, set()).add(part_key(c.written_brand, c.written_number))
    counts: Counter = Counter()
    for start in sorted(adj):
        seen, queue, found = {start: 0}, deque([start]), None
        while queue:
            x = queue.popleft()
            if x in oem:
                found = seen[x]
                break
            for y in sorted(adj.get(x, ())):
                if y not in seen:
                    seen[y] = seen[x] + 1
                    queue.append(y)
        bucket = "none" if found is None else ("4+" if found >= 4 else str(found))
        counts[bucket] += 1
    return {k: counts[k] for k in ("1", "2", "3", "4+", "none")}


def summary(w: World) -> dict:
    return {
        "oem_parts": len(w.oem),
        "aftermarket_and_performance_parts": len(w.parts),
        "vehicles": len(w.vehicles),
        "catalogue_rows": sum(len(r) for r in w.rows.values()),
        "claims": len(w.claims),
        "wrong_claims": sum(not c.correct for c in w.claims),
        "wrong_claim_share": round(sum(not c.correct for c in w.claims) / len(w.claims), 4),
        "copied_claims": sum(bool(c.copied_from) for c in w.claims),
        "chain_lengths": chain_lengths(w),
    }
