"""Generator settings: measured from real data where possible, otherwise assumed.

`calibration/measured.json` holds aggregate figures measured privately from the owner's own
business data (docs/PLAN.md section 3.1). Any setting it does not provide falls back to the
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
    # How many numbers one cross-reference cell holds (share of cells).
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
        measured = json.loads(path.read_text(encoding="utf-8")).get("generator_settings", {})
    values, source = {}, {}
    for key, default in ASSUMED.items():
        if key in measured:
            values[key], source[key] = measured[key], "measured"
        else:
            values[key], source[key] = default, "assumed"
    return Params(values, source)
