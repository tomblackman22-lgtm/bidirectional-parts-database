"""Fail if a figure in README.md, docs/ or the demo pages does not trace to a results file.

A traced figure carries a source tag straight after it:

    81%<!-- src: results/heldout.json#h1.recall_mean pct -->

The value shown must equal the source value rounded to the decimals shown. The `pct` flag
multiplies the source by 100 first. Sources can be .json or .yaml files; the key is a dotted
path, with integers for list positions.

Every percentage or money amount outside code must carry a tag, except in the documents
listed in UNTAGGED_OK (research notes and ideas). docs/COSTS.md is generated from the cost
ledger, so instead of tags it must match a fresh render of the ledger.
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
UNTAGGED_OK = {"docs/DECISIONS.md", "docs/IDEAS.md", "docs/COSTS.md"}

NUM = r"-?\d[\d,]*(?:\.\d+)?"
TAG = re.compile(
    rf"(?P<prefix>[£$])?(?P<num>{NUM})(?P<suffix>%|p)?\s*"
    r"<!--\s*src:\s*(?P<path>[^#\s]+)#(?P<key>[\w.\-+]+)(?P<flags>(?:\s+\w+)*)\s*-->"
)
FIGURE = re.compile(rf"(?:[£$]{NUM}|{NUM}\s?%)")
FENCE = re.compile(r"^\s*(```|~~~)")
INLINE_CODE = re.compile(r"`[^`]*`")
COMMENT = re.compile(r"<!--.*?-->")


@dataclass(frozen=True)
class Problem:
    where: str
    message: str


def lookup(path: str, key: str):
    file = ROOT / path
    if not file.exists():
        raise KeyError(f"source file {path} does not exist")
    text = file.read_text(encoding="utf-8")
    data = json.loads(text) if file.suffix == ".json" else yaml.safe_load(text)
    for part in key.split("."):
        data = data[int(part)] if isinstance(data, list) else data[part]
    return data


def matches(shown: str, source, pct: bool) -> bool:
    shown_clean = shown.replace(",", "")
    decimals = len(shown_clean.split(".")[1]) if "." in shown_clean else 0
    value = Decimal(str(source)) * (100 if pct else 1)
    rounded = value.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    return rounded == Decimal(shown_clean)


def check_file(rel: str, text: str) -> list[Problem]:
    problems: list[Problem] = []
    in_fence = False
    for n, line in enumerate(text.splitlines(), start=1):
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        where = f"{rel}:{n}"
        for m in TAG.finditer(line):
            try:
                source = lookup(m["path"], m["key"])
            except (KeyError, IndexError, ValueError, TypeError) as e:
                problems.append(Problem(where, f"cannot resolve {m['path']}#{m['key']}: {e}"))
                continue
            if not matches(m["num"], source, "pct" in m["flags"].split()):
                problems.append(
                    Problem(where, f"shows {m['num']} but {m['path']}#{m['key']} is {source}")
                )
        if rel not in UNTAGGED_OK:
            untagged = INLINE_CODE.sub("", TAG.sub("", line))
            untagged = COMMENT.sub("", untagged)
            for m in FIGURE.finditer(untagged):
                problems.append(Problem(where, f"figure {m.group().strip()} has no source tag"))
    return problems


def documents() -> list[Path]:
    docs = sorted((ROOT / "docs").glob("**/*.md")) if (ROOT / "docs").exists() else []
    docs += sorted((ROOT / "docs").glob("*.html"))  # the demo site's pages
    readme = ROOT / "README.md"
    return ([readme] if readme.exists() else []) + docs


def check_costs_doc() -> list[Problem]:
    sys.path.insert(0, str(ROOT / "src"))
    from partsdb.costs import render_costs_doc

    path = ROOT / "docs" / "COSTS.md"
    if not path.exists():
        return [Problem("docs/COSTS.md", "missing; run `partsdb costs`")]
    if path.read_text(encoding="utf-8") != render_costs_doc():
        return [Problem("docs/COSTS.md", "does not match the ledger; run `partsdb costs`")]
    return []


def main() -> int:
    problems = check_costs_doc()
    files = documents()
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        problems += check_file(rel, path.read_text(encoding="utf-8"))
    for p in problems:
        print(f"{p.where}: {p.message}")
    if problems:
        print(f"FAIL: {len(problems)} untraced or mismatched figures.")
        return 1
    print(f"OK: every figure in {len(files)} documents traces to its source.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
