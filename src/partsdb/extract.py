"""Turn supplier cross-reference text into structured claims.

Rules come first. A cell the rules cannot fully account for goes, whole, to the model.
This module reads only the `world/` folder: the makes and their number styles, the brand
list and the supplier catalogues. It never reads the ground truth.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from partsdb.identity import normalise
from partsdb.world.numbers import OEM_STYLES

SEPARATORS = ["\n", ";", "|", " / ", ",", "  "]
# Labels that suppliers put before a number. Removed before the number is read.
LABEL = re.compile(
    r"^(?:oe\s*no\.?|oem|oe:?|ref\.?|orig\.?\s*no\.?|comparison\s*no\.?:?|equiv\.?\s*to)"
    r"(?=[\s:.]|$)[\s:.]*",
    re.I,
)


@dataclass(frozen=True)
class Ref:
    brand: str  # canonical brand or make name
    number: str  # the number as written, label and brand removed


@dataclass
class Extraction:
    refs: list[Ref]
    method: str  # rules | model
    problem: str = ""  # why the rules gave up, if they did
    usd: float = 0.0
    raw_reply: str = ""
    extra: dict = field(default_factory=dict)


class World:
    """What the extractor knows: brand and make names, and each make's number style."""

    def __init__(self, world_dir: Path):
        with open(world_dir / "brands.csv", encoding="utf-8", newline="") as f:
            self.brands = {normalise(r["brand"]): r["brand"] for r in csv.DictReader(f)}
        with open(world_dir / "makes.csv", encoding="utf-8", newline="") as f:
            makes = list(csv.DictReader(f))
        styles = {s.name: s for s in OEM_STYLES}
        self.styles = {m["make"]: styles[m["number_style"]] for m in makes}
        self.patterns = {
            make: re.compile(
                "".join(
                    {"D": "[0-9]", "L": "[A-Z]", "C": "[0-9A-Z]"}[t]
                    for t in s.template
                    if t in "DLC"
                )
            )
            for make, s in self.styles.items()
        }

    def make_for(self, number: str) -> str | None:
        """The one make whose number style fits this number, ignoring the check character."""
        n = normalise(number)
        fits = [m for m, p in self.patterns.items() if p.fullmatch(n)]
        return fits[0] if len(fits) == 1 else None


def split_cell(cell: str) -> list[str]:
    pieces = [cell]
    for sep in SEPARATORS:
        pieces = [q for p in pieces for q in p.split(sep)]
    return [p.strip() for p in pieces if p.strip()]


def read_piece(piece: str, world: World) -> Ref | None:
    """One brand and number from one piece of text, or None if the rules cannot be sure."""
    text = LABEL.sub("", piece).strip()
    words = text.split()
    if not words:
        return None
    brand = world.brands.get(normalise(words[0]))
    if brand is not None and len(words) > 1:
        number = " ".join(words[1:])
        n = normalise(number)
        if 4 <= len(n) <= 16 and any(c.isdigit() for c in n) and _looks_like_number(number):
            return Ref(brand, number)
        return None
    make = world.make_for(text) if _looks_like_number(text) else None
    return Ref(make, text) if make else None


def _looks_like_number(text: str) -> bool:
    """Only letters, digits and number separators, with no word longer than three letters."""
    if re.search(r"[^0-9A-Za-z .\-/]", text):
        return False
    return not any(len(w) > 3 and w.isalpha() for w in re.split(r"[ .\-/]", text))


def join_orphans(pieces: list[str], world: World) -> list[str]:
    """Re-join a label or brand left on its own, which happens when padding spaces around
    it are read as the double-space separator."""
    out: list[str] = []
    carry = ""
    for piece in pieces:
        text = LABEL.sub("", piece).strip()
        if not text or (len(text.split()) == 1 and normalise(text) in world.brands):
            carry = f"{carry} {piece}".strip()
            continue
        out.append(f"{carry} {piece}".strip() if carry else piece)
        carry = ""
    if carry:
        out.append(carry)
    return out


def by_rules(cell: str, world: World) -> Extraction:
    pieces = join_orphans(split_cell(cell), world)
    refs = []
    for piece in pieces:
        ref = read_piece(piece, world)
        if ref is None:
            return Extraction([], "rules", problem=f"could not read {piece!r}")
        refs.append(ref)
    if not refs:
        return Extraction([], "rules", problem="empty cell")
    return Extraction(refs, "rules")


SCHEMA = {
    "type": "object",
    "properties": {
        "references": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"brand": {"type": "string"}, "number": {"type": "string"}},
                "required": ["brand", "number"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["references"],
    "additionalProperties": False,
}


def system_prompt(world: World) -> str:
    styles = "\n".join(f"- {make}: {s.template}" for make, s in sorted(world.styles.items()))
    brands = ", ".join(sorted(world.brands.values()))
    return f"""You read one cell of a parts supplier's catalogue. The cell lists the part \
numbers the supplier says are equivalent to the listed part (cross-references). All names \
and numbers are fictional.

List every part number the cell refers to, in the order written, each with its brand.
- Brand: one of these names, spelled exactly as here: {brands}.
- A number written without a brand is a vehicle maker's (OEM) number. Its maker is the one \
whose number style it fits. Styles use D for a digit, L for a letter and C for a check \
character (a digit, X or a letter); spaces, dots and hyphens may be written differently:
{styles}
- Number: copy it as written, without labels such as "OE:" or "Ref." and without the brand.
- Notes around a number (for example "only", "check fitting", "later models") are not \
numbers. The number they mention still counts.
- Copy a number even if it looks mistyped. Do not correct it."""


def by_model(cell: str, world: World, run: str, call=None) -> Extraction:
    """Ask the model for the references in a cell. `call` is injectable for tests."""
    if call is None:
        from partsdb.llm import call
    reply = call(run, system_prompt(world), cell, effort="low", max_tokens=1000, schema=SCHEMA)
    usd = reply.usage.usd
    try:
        items = json.loads(reply.text)["references"]
        refs = []
        for item in items:
            brand = world.brands.get(normalise(item["brand"]))
            if brand is None:
                raise ValueError(f"unknown brand {item['brand']!r}")
            refs.append(Ref(brand, item["number"]))
    except (ValueError, KeyError, TypeError) as e:
        return Extraction([], "model", problem=f"model reply not usable: {e}", usd=usd,
                          raw_reply=reply.text)  # fmt: skip
    return Extraction(refs, "model", usd=usd, raw_reply=reply.text)


def extract(cell: str, world: World, *, run: str | None = None, call=None) -> Extraction:
    """Rules first; with `run` given, a cell the rules cannot read goes to the model."""
    result = by_rules(cell, world)
    if result.problem and run is not None:
        model = by_model(cell, world, run, call)
        model.extra["rules_problem"] = result.problem
        return model
    return result
