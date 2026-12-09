"""Generator settings: measured from real data where possible, otherwise assumed.

`calibration/measured.json` holds aggregate figures measured privately from the owner's own
business data (docs/DATA.md, Calibration). Any setting it does not provide falls back to the
assumed default below. Every setting records which of the two it came from, and the
generator writes that record next to the data it produces.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from partsdb.config import repo_path

MEASURED_FILE = "calibration/measured.json"

# Assumed defaults. Each is replaced by a measured value when calibration provides one.
ASSUMED: dict[str, object] = {
    # How many cross-references a listed part has in one catalogue (share of parts).
    "refs_per_part": {"1": 0.45, "2": 0.25, "3": 0.15, "4": 0.08, "5": 0.07},
    # How many of those numbers share one cell; the rest go on repeated rows for the part.
    "refs_per_cell": {"1": 0.45, "2": 0.25, "3": 0.15, "4": 0.08, "5": 0.07},
    # How numbers in one cell are separated (share of multi-number cells).
    "separators": {", ": 0.40, "; ": 0.20, " / ": 0.15, "\n": 0.10, " | ": 0.05, "  ": 0.10},
    # Share of numbers written with a label such as "OE:" in front.
    "label_rate": 0.15,
    # Share of OEM numbers written with the make's name in front.
    "oem_brand_prefix_rate": 0.40,
    # Share of OEM numbers written without the maker's grouping (spaces or nothing).
    "regroup_rate": 0.25,
    # Share of aftermarket numbers that also exist, normalised, under another brand.
    "cross_brand_reuse_rate": 0.02,
    # Share of cross-reference claims that are wrong, before copying spreads them.
    "claim_error_rate": 0.08,
    # Mix of planted error types among wrong claims.
    "error_mix": {"typo": 0.30, "side": 0.20, "engine": 0.25, "reuse": 0.15, "wrong_group": 0.10},
    # Share of a copier's rows taken word for word from the supplier it copies.
    "copy_share": 0.70,
    # Share of cells written as free-text notes that rules are not expected to parse.
    "free_text_rate": 0.03,
    # Share of attribute values a supplier leaves blank, and gets wrong.
    "attr_missing_rate": 0.20,
    "attr_wrong_rate": 0.03,
}


@dataclass
class Params:
    values: dict[str, object]
    source: dict[str, str] = field(default_factory=dict)  # "measured" or "assumed"

    def __getitem__(self, key: str):
        return self.values[key]


def load(path: Path | None = None) -> Params:
    path = path or repo_path(MEASURED_FILE)
    measured: dict[str, object] = {}
    if path.exists():
        doc = json.loads(path.read_text(encoding="utf-8"))
        measured = dict(doc.get("generator_settings", {}))
        observed = doc.get("observations", {}).get("references_per_listed_part")
        if "refs_per_part" not in measured and observed:
            folded: dict[str, float] = {}
            for k, v in observed.items():
                bucket = str(min(int(k), 5)) if k.isdigit() else "5"
                folded[bucket] = round(folded.get(bucket, 0) + v, 4)
            measured["refs_per_part"] = folded
    values, source = {}, {}
    for key, default in ASSUMED.items():
        value = measured.get(key)
        if key in ("refs_per_cell", "refs_per_part") and isinstance(value, dict):
            value = {k: v for k, v in value.items() if k.isdigit()} or None
        if value is not None:
            values[key], source[key] = value, "measured"
        else:
            values[key], source[key] = default, "assumed"
    return Params(values, source)
