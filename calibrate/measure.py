"""Measure aggregate figures from the owner's own business data, privately (docs/DATA.md).

Reads supplier spreadsheets under the folder named in PARTSDB_CALIBRATION_SOURCE and writes
`calibration/measured.json`: aggregate shares and distributions only. No brand, make, part
number, file name or row is written. Any category seen fewer than MIN_GROUP times is
folded into "other" or dropped. The owner reviews the output before it is committed.

This script runs only on the owner's machine. It refuses to run in CI.

Usage:
    $env:PARTSDB_CALIBRATION_SOURCE = "<folder>"
    uv run --group calibrate python calibrate/measure.py
"""

from __future__ import annotations

import csv
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from partsdb.identity import normalise  # noqa: E402

OUT = ROOT / "calibration" / "measured.json"
MIN_GROUP = 20  # smallest group reported
MAX_ROWS = 20_000  # rows read per sheet or CSV file
MAX_XLSX_BYTES = 30_000_000
MAX_SHEETS = 6
HEADER_ROWS = 15

# Header words, in English and German, as such files use them.
PART_COL = re.compile(
    r"^(part\s*(no|number|nr|#)|art(icle|ikel)?\.?\s*(no|nr|number)|item\s*(no|number|code)"
    r"|product\s*(code|no)|mpn|sku|bestell\s*-?\s*nr|order\s*(no|number|code)|ref\s*no)\b",
    re.I,
)
XREF_COL = re.compile(
    r"\b(oe|oem|o\.e\.|cross[\s-]*ref|xref|comparison|vergleich|interchange|replaces"
    r"|equivalent|competitor|reference\s*numbers?|original\s*(no|number))",
    re.I,
)
LABEL = re.compile(r"^\s*(oe|oem|ref|orig|comparison|vgl|nr|no)\b[\s.:#-]*", re.I)
FREE_TEXT_WORDS = re.compile(r"\b(only|use|see|fits|as per|from|until|check|note|or|and)\b", re.I)
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .\-/]*[A-Za-z0-9]|[A-Za-z0-9]")
SEPARATORS = [("\n", "\n"), (";", "; "), ("|", " | "), (" / ", " / "), (",", ", "), ("  ", "  ")]


def refuse_in_ci() -> None:
    if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
        sys.exit("calibrate/measure.py reads private data and never runs in CI.")


def sheets(path: Path):
    """Yield lists of rows (lists of strings) for each sheet or CSV, capped in size."""
    ext = path.suffix.lower()
    if ext in (".csv", ".tsv"):
        with open(path, encoding="utf-8", errors="replace", newline="") as f:
            head = f.read(20_000)
            f.seek(0)
            delim = "\t" if ext == ".tsv" else (";" if head.count(";") > head.count(",") else ",")
            rows = []
            for i, row in enumerate(csv.reader(f, delimiter=delim)):
                if i >= MAX_ROWS:
                    break
                rows.append(row)
            yield rows
    elif ext == ".xlsx" and path.stat().st_size <= MAX_XLSX_BYTES:
        import openpyxl

        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            for ws in wb.worksheets[:MAX_SHEETS]:
                rows = []
                for i, row in enumerate(ws.iter_rows(values_only=True)):
                    if i >= MAX_ROWS:
                        break
                    rows.append(["" if c is None else str(c) for c in row])
                yield rows
        finally:
            wb.close()


def find_columns(rows: list[list[str]]) -> tuple[int, int | None, list[int]] | None:
    """The header row, the part-number column and the cross-reference columns, if any."""
    for h, row in enumerate(rows[:HEADER_ROWS]):
        cells = [c.strip() for c in row]
        xrefs = [i for i, c in enumerate(cells) if c and len(c) < 60 and XREF_COL.search(c)]
        if not xrefs:
            continue
        part = next((i for i, c in enumerate(cells) if PART_COL.search(c) and i not in xrefs), None)
        return h, part, xrefs
    return None


def split_cell(cell: str) -> tuple[list[str], str | None]:
    """The numbers in one cross-reference cell, and the separator used between them."""
    for raw, name in SEPARATORS:
        if raw in cell:
            parts = [p.strip() for p in cell.split(raw) if p.strip()]
            if len(parts) > 1:
                return parts, name
    return [cell.strip()], None


def shape(number: str) -> str:
    """The style family of a number, from its separators and letters, as an anonymous label."""
    seps = {c for c in number if not c.isalnum()}
    letters = any(c.isalpha() for c in number)
    if "." in seps:
        return "dotted"
    if "-" in seps:
        return "hyphenated"
    if " " in seps:
        return "spaced"
    if number[:2].isalpha():
        return "letter prefix"
    return "mixed" if letters else "plain digits"


def share(counter: Counter, total: int | None = None) -> dict[str, float]:
    total = total or sum(counter.values())
    kept = {k: v for k, v in counter.items() if v >= MIN_GROUP}
    other = sum(v for k, v in counter.items() if v < MIN_GROUP)
    out = {str(k): round(v / total, 4) for k, v in sorted(kept.items(), key=lambda kv: str(kv[0]))}
    if other >= MIN_GROUP:
        out["other"] = round(other / total, 4)
    return out


class Acc:
    """Running totals for one file, or merged across files."""

    def __init__(self) -> None:
        self.files_used = self.sheets_used = self.rows_used = 0
        self.cells = self.refs = self.labelled = self.prefixed = self.free_text = 0
        self.per_cell: Counter = Counter()
        self.separators: Counter = Counter()
        self.shapes: Counter = Counter()
        self.lengths: Counter = Counter()
        self.raw_forms: dict[str, set[str]] = defaultdict(set)
        self.own_numbers: dict[str, set[str]] = defaultdict(set)
        self.claims: dict[tuple[str, str], set[str]] = defaultdict(set)
        self.claim_sources: Counter = Counter()
        self.cited_by: dict[str, set[str]] = defaultdict(set)

    def merge(self, o: Acc) -> None:
        for name in ("files_used", "sheets_used", "rows_used", "cells", "refs", "labelled",
                     "prefixed", "free_text"):  # fmt: skip
            setattr(self, name, getattr(self, name) + getattr(o, name))
        for name in ("per_cell", "separators", "shapes", "lengths", "claim_sources"):
            getattr(self, name).update(getattr(o, name))
        for name in ("raw_forms", "own_numbers", "claims", "cited_by"):
            mine = getattr(self, name)
            for k, v in getattr(o, name).items():
                mine[k] |= v


def measure_file(task: tuple[str, str]) -> Acc:
    path, brand = Path(task[0]), task[1]  # brand: top folder, used for counting only
    a = Acc()
    try:
        for rows in sheets(path):
            found = find_columns(rows)
            if not found:
                continue
            h, part_col, xref_cols = found
            a.sheets_used += 1
            for row in rows[h + 1 :]:
                own = row[part_col].strip() if part_col is not None and part_col < len(row) else ""
                texts = [row[i] for i in xref_cols if i < len(row) and row[i].strip()]
                if not texts:
                    continue
                a.rows_used += 1
                if own:
                    a.own_numbers[normalise(own)].add(brand)
                    a.claim_sources[(brand, normalise(own))] += 1
                for text in texts:
                    a.cells += 1
                    if FREE_TEXT_WORDS.search(text) and len(text) > 25:
                        a.free_text += 1
                        continue
                    numbers, sep = split_cell(text)
                    a.per_cell[min(len(numbers), 5)] += 1
                    if sep:
                        a.separators[sep] += 1
                    for item in numbers:
                        a.refs += 1
                        if LABEL.match(item):
                            a.labelled += 1
                            item = LABEL.sub("", item)
                        words = item.split()
                        if len(words) > 1 and words[0].isalpha() and len(words[0]) > 2:
                            a.prefixed += 1
                            item = " ".join(words[1:])
                        n = normalise(item)
                        if len(n) < 4:
                            continue
                        a.shapes[shape(item)] += 1
                        a.lengths[min(len(n), 16)] += 1
                        a.raw_forms[n].add(re.sub(r"\s+", " ", item.strip().upper()))
                        a.cited_by[n].add(brand)
                        if own:
                            a.claims[(brand, normalise(own))].add(n)
    except Exception:  # unreadable or malformed file: skip it
        return Acc()
    a.files_used = int(a.sheets_used > 0)
    return a


def main() -> int:
    refuse_in_ci()
    source = os.environ.get("PARTSDB_CALIBRATION_SOURCE")
    if not source or not Path(source).is_dir():
        sys.exit("Set PARTSDB_CALIBRATION_SOURCE to the folder of the owner's own data.")
    root = Path(source)
    started = time.time()

    folders = sorted(p for p in root.iterdir() if p.is_dir())
    if len(sys.argv) > 2 and sys.argv[1] == "--trial":
        folders = folders[: int(sys.argv[2])]  # a quick trial on the first few folders
    paths = [
        p
        for folder in folders
        for p in sorted(folder.rglob("*"))
        if p.suffix.lower() in (".csv", ".tsv", ".xlsx") and p.is_file()
    ]
    tasks = [(str(p), p.relative_to(root).parts[0]) for p in paths]
    acc = Acc()
    workers = 6  # memory on this machine is shared with long-running scrapers
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, part in enumerate(pool.map(measure_file, tasks, chunksize=4), start=1):
            acc.merge(part)
            if i % 250 == 0:
                print(f"{i}/{len(tasks)} files", file=sys.stderr)
    files_seen, files_used, sheets_used = len(tasks), acc.files_used, acc.sheets_used
    rows_used, cells, refs = acc.rows_used, acc.cells, acc.refs
    labelled, prefixed, free_text = acc.labelled, acc.prefixed, acc.free_text
    per_cell, separators, shapes, lengths = acc.per_cell, acc.separators, acc.shapes, acc.lengths
    raw_forms, own_numbers, claims = acc.raw_forms, acc.own_numbers, acc.claims
    claim_sources, cited_by = acc.claim_sources, acc.cited_by

    numbers_seen = len(raw_forms)
    written_two_ways = sum(1 for forms in raw_forms.values() if len(forms) > 1)
    reused = sum(1 for brands in own_numbers.values() if len(brands) > 1)
    listed_more_than_once = [k for k, n in claim_sources.items() if n > 1]
    cited_by_many = Counter(min(len(b), 5) for b in cited_by.values())
    refs_per_part = Counter(min(len(v), 10) for v in claims.values())
    # Own numbers that are also cited as references by another brand: aftermarket numbers
    # used as cross-references, which is what makes chains.
    own_set = set(own_numbers)
    refs_to_listed = sum(1 for n in cited_by if n in own_set)

    result = {
        "fictional_generator_input": True,
        "measured_on": date.today().isoformat(),
        "method": "calibrate/measure.py; aggregates only, groups under "
        f"{MIN_GROUP} records folded into 'other' or dropped",
        "source_summary": {
            "files_seen": files_seen,
            "files_with_cross_references": files_used,
            "sheets_used": sheets_used,
            "rows_used": rows_used,
            "cross_reference_cells": cells,
            "numbers_read": refs,
            "brand_folders_counted": len({b for bs in own_numbers.values() for b in bs}),
            "run_seconds": round(time.time() - started),
        },
        "generator_settings": {
            "refs_per_cell": share(per_cell),
            "refs_per_part": share(Counter(min(len(v), 5) for v in claims.values())),
            "separators": share(separators),
            "label_rate": round(labelled / refs, 4) if refs else None,
            "oem_brand_prefix_rate": round(prefixed / refs, 4) if refs else None,
            "regroup_rate": round(written_two_ways / numbers_seen, 4) if numbers_seen else None,
            "cross_brand_reuse_rate": round(reused / len(own_numbers), 4) if own_numbers else None,
            "free_text_rate": round(free_text / cells, 4) if cells else None,
        },
        "observations": {
            "number_style_mix": share(shapes),
            "normalised_length_mix": share(lengths),
            "references_per_listed_part": share(refs_per_part),
            "brands_citing_the_same_number": share(cited_by_many),
            "share_of_cited_numbers_that_are_listed_parts": round(refs_to_listed / len(cited_by), 4)
            if cited_by
            else None,
            "listed_parts_appearing_in_more_than_one_row": len(listed_more_than_once),
        },
    }
    # Settings that could not be measured are left out, so the generator keeps its
    # assumed value for them.
    result["generator_settings"] = {
        k: v for k, v in result["generator_settings"].items() if v not in (None, {})
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes((json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    print(f"Wrote {OUT.relative_to(ROOT).as_posix()} from {files_used} files, {rows_used} rows.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
