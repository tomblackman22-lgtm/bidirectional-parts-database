"""Held-out scenarios built from the owner's eight stories (eval/owner_stories.md).

`apply_stories(world, seed)` edits a generated world in place. It adds vehicles, OEM parts,
catalogue rows and truth for each story. It is used only for the held-out seeds, which
were created after `validator-v1` was tagged. Nothing here changes the validator.

How each story is modelled, and where the fictional world cannot follow it exactly, is in
docs/HELDOUT.md.
"""

from __future__ import annotations

import random

from partsdb.identity import normalise, part_key
from partsdb.world.generate import BrandPart, Claim, OemPart, World
from partsdb.world.numbers import OEM_STYLES, make_brand_number

PER_STORY = 25  # instances of each of stories 1 to 6 in one held-out world
SIDE_CONVENTION_SUPPLIER = 2  # story 7: index of the supplier that names sides the other way
MEASURE_SUPPLIER = 3  # story 8: index of the supplier that measures with packaging
MEASURE_GAP = (12, 30)  # story 8: mm added to each dimension by that supplier

WRONG_STORIES = {
    1: "mid-life refresh",
    2: "option not recorded",
    3: "one-way replacement",
    4: "dropped suffix",
    5: "other body style",
}
RIGHT_STORIES = {6: "two badges, one part", 7: "side convention", 8: "measured differently"}


class Builder:
    def __init__(self, w: World, seed: int):
        self.w = w
        self.rng = random.Random(seed * 7919 + 4)
        self.styles = {m["make"]: OEM_STYLES[i] for i, m in enumerate(w.makes)}
        self.numbers = {normalise(o.number) for o in w.oem}
        self.brand_numbers = {
            b.name: {normalise(p.number) for p in w.parts if p.brand == b.name} for b in w.brands
        }
        self.next_vehicle = max(v["vehicle_id"] for v in w.vehicles) + 1
        self.next_group = max(w.groups) + 1
        self.tier0 = [s for s in w.suppliers if s["lists_tier"] == 0 and not s["copies"]]
        self.row_count: dict[str, int] = {}
        self.used_bases: set[str] = set()

    # -- building blocks ------------------------------------------------------------------

    def new_vehicles(self, base: OemPart, years: str, label: str) -> list[int]:
        """Copies of the vehicles a part fits, as another build period, trim or body."""
        out = []
        for vid in base.vehicles:
            v = next(x for x in self.w.vehicles if x["vehicle_id"] == vid)
            mid = (v["year_from"] + v["year_to"]) // 2
            span = {"later": (mid + 1, v["year_to"]), "same": (v["year_from"], v["year_to"])}
            y0, y1 = span[years]
            self.w.vehicles.append(
                {
                    **v,
                    "vehicle_id": self.next_vehicle,
                    "year_from": y0,
                    "year_to": y1,
                    "engine_code": f"{v['engine_code']}{label}",
                }
            )
            out.append(self.next_vehicle)
            self.next_vehicle += 1
        return out

    def new_oem(self, base: OemPart, vehicles: list[int], dims=(0, 0), number=None) -> OemPart:
        style = self.styles[base.make]
        while number is None:
            candidate = style.make(self.rng)
            if normalise(candidate) not in self.numbers:
                number = candidate
        self.numbers.add(normalise(number))
        gid = self.next_group
        self.next_group += 1
        sig = (base.part_type, base.side, base.dim_a + dims[0], base.dim_b + dims[1])
        part = OemPart(
            part_key(base.make, number),
            base.make,
            number,
            base.part_type,
            base.side,
            sig[2],
            sig[3],
            base.engine_family,
            gid,
            vehicles,
        )
        self.w.groups[gid] = {"sig": sig, "oem": [part.key], "parts": []}
        self.w.oem.append(part)
        return part

    def new_brand_part(self, group: int, part_type: str) -> BrandPart | None:
        brands = [b for b in self.w.brands if b.tier == 0 and part_type in b.types]
        if not brands:
            return None
        brand = self.rng.choice(brands)
        while True:
            number = make_brand_number(brand.template, self.rng)
            if normalise(number) not in self.brand_numbers[brand.name]:
                break
        self.brand_numbers[brand.name].add(normalise(number))
        part = BrandPart(part_key(brand.name, number), brand.name, number, group)
        self.w.parts.append(part)
        self.w.groups[group]["parts"].append(part.key)
        return part

    def supplier_for(self, brand: str) -> dict | None:
        options = [s for s in self.tier0 if brand in s["brands"]]
        return self.rng.choice(options) if options else None

    def add_row(
        self,
        supplier: dict,
        listed: BrandPart,
        sig: tuple,
        refs: list[tuple],
        story: int,
        description: str | None = None,
    ) -> None:
        """One catalogue row listing `listed`, citing OEM parts. refs: (OemPart, correct,
        error_type, looks_wrong)."""
        name = supplier["supplier"]
        n = self.row_count.get(name, 0)
        self.row_count[name] = n + 1
        row_id = f"{name[:3].upper()}H{story}{n:03d}"
        pieces = []
        for i, (oem, correct, error, looks) in enumerate(refs):
            pieces.append(f"{oem.make} {oem.number}" if self.rng.random() < 0.6 else oem.number)
            self.w.claims.append(
                Claim(
                    name,
                    row_id,
                    i,
                    listed.key,
                    oem.key,
                    oem.make,
                    oem.number,
                    correct,
                    error,
                    looks,
                    "",
                )
            )
        self.w.rows[name].append(
            {
                "row_id": row_id,
                "brand": listed.brand,
                "part_number": listed.number,
                "description": description or sig[0],
                "side": sig[1],
                "dim_a": str(sig[2]),
                "dim_b": str(sig[3]),
                "cross_reference": " / ".join(pieces),
            }
        )

    def bases(self, sided: bool | None = None) -> list[tuple[OemPart, BrandPart, dict]]:
        """OEM parts with an aftermarket part in their group and a supplier that lists it."""
        out = []
        for o in sorted(self.w.oem, key=lambda o: o.key):
            if o.key in self.used_bases or (sided is not None and bool(o.side) != sided):
                continue
            for k in sorted(self.w.groups[o.group]["parts"]):
                part = next((p for p in self.w.parts if p.key == k), None)
                tier0 = {b.name for b in self.w.brands if b.tier == 0}
                if part and part.brand in tier0 and (s := self.supplier_for(part.brand)):
                    out.append((o, part, s))
                    break
        self.rng.shuffle(out)
        return out

    def take(self, n: int, sided: bool | None = None):
        picked = self.bases(sided)[:n]
        self.used_bases.update(o.key for o, _, _ in picked)
        return picked

    # -- the stories ----------------------------------------------------------------------

    def story_1(self) -> None:
        """A later build of the same model takes a part with the same attributes; an
        earlier part's aftermarket equivalent is linked to the later number."""
        for base, part, sup in self.take(PER_STORY):
            later = self.new_oem(base, self.new_vehicles(base, "later", "F"))
            self.add_row(
                sup, part, self.w.groups[base.group]["sig"], [(later, False, "story1", "")], 1
            )

    def story_2(self) -> None:
        """A trim with sensors takes a twin part. One row cites both numbers as equivalent,
        so about half of what it passes on is wrong."""
        for base, part, sup in self.take(PER_STORY):
            sensors = self.new_oem(base, self.new_vehicles(base, "same", "S"))
            self.add_row(
                sup,
                part,
                self.w.groups[base.group]["sig"],
                [(base, True, "", ""), (sensors, False, "story2", "")],
                2,
            )

    def story_3(self) -> None:
        """A new number fits old and new cars; the old one fits only old cars. The new
        part's equivalent cites the old number (right, one way) and the old part's
        equivalent cites the new number (wrong)."""
        for base, part, sup in self.take(PER_STORY):
            newer = self.new_oem(base, base.vehicles + self.new_vehicles(base, "later", "N"))
            self.add_row(
                sup, part, self.w.groups[base.group]["sig"], [(newer, False, "story3", "")], 3
            )
            twin = self.new_brand_part(newer.group, base.part_type)
            if twin and (s := self.supplier_for(twin.brand)):
                self.add_row(
                    s,
                    twin,
                    self.w.groups[newer.group]["sig"],
                    [(base, True, "", "one-way replacement")],
                    3,
                )

    def story_4(self) -> None:
        """The same number with a finish letter added. It fits the same cars but is a
        different part. The fictional numbers end in a check character, so the suffix sits
        after it."""
        for base, part, sup in self.take(PER_STORY):
            finished = self.new_oem(base, list(base.vehicles), number=f"{base.number} T")
            self.add_row(
                sup, part, self.w.groups[base.group]["sig"], [(finished, False, "story4", "")], 4
            )

    def story_5(self) -> None:
        """Another body style of the same model: a twin part 1 or 2 mm different."""
        for base, part, sup in self.take(PER_STORY, sided=True):
            d = (self.rng.choice([-2, -1, 1, 2]), self.rng.choice([-1, 0, 1]))
            estate = self.new_oem(base, self.new_vehicles(base, "same", "E"), dims=d)
            self.add_row(
                sup, part, self.w.groups[base.group]["sig"], [(estate, False, "story5", "")], 5
            )

    def story_6(self) -> None:
        """A sister make sells the same part under its own number and description. A new
        aftermarket part of the group is listed with the sister's wording, citing the
        sister's number."""
        makes = [m["make"] for m in self.w.makes]
        for base, _, _ in self.take(PER_STORY):
            sister = makes[(makes.index(base.make) + 1) % len(makes)]
            others = [v["vehicle_id"] for v in self.w.vehicles if v["make"] == sister]
            fits = sorted(self.rng.sample(others, min(4, len(others))))
            style = self.styles[sister]
            while True:
                number = style.make(self.rng)
                if normalise(number) not in self.numbers:
                    break
            self.numbers.add(normalise(number))
            twin = OemPart(
                part_key(sister, number),
                sister,
                number,
                base.part_type,
                base.side,
                base.dim_a,
                base.dim_b,
                base.engine_family,
                base.group,
                fits,
            )
            self.w.oem.append(twin)
            self.w.groups[base.group]["oem"].append(twin.key)
            part = self.new_brand_part(base.group, base.part_type)
            if part and (s := self.supplier_for(part.brand)):
                words = base.part_type.split()
                wording = (
                    f"{words[-1]}, {' '.join(words[:-1]).lower()}"
                    if len(words) > 1
                    else f"{base.part_type} (platform)"
                )
                self.add_row(
                    s,
                    part,
                    self.w.groups[base.group]["sig"],
                    [(twin, True, "", "two badges, one part")],
                    6,
                    wording,
                )

    def story_7(self) -> None:
        """One supplier names every side the other way round."""
        name = self.w.suppliers[SIDE_CONVENTION_SUPPLIER]["supplier"]
        flipped = set()
        for r in self.w.rows[name]:
            if r["side"] in ("L", "R"):
                r["side"] = {"L": "R", "R": "L"}[r["side"]]
                flipped.add(r["row_id"])
        self._mark(name, flipped, "side convention")

    def story_8(self) -> None:
        """One supplier gives every size with packaging or bracket: a fixed gap."""
        name = self.w.suppliers[MEASURE_SUPPLIER]["supplier"]
        gap = self.rng.randint(*MEASURE_GAP)
        changed = set()
        for r in self.w.rows[name]:
            for k in ("dim_a", "dim_b"):
                if r[k]:
                    r[k] = str(int(r[k]) + gap)
                    changed.add(r["row_id"])
        self._mark(name, changed, "measured differently")

    def _mark(self, supplier: str, row_ids: set[str], looks: str) -> None:
        for c in self.w.claims:
            if c.supplier == supplier and c.row_id in row_ids and c.correct and not c.looks_wrong:
                c.looks_wrong = looks


def apply_stories(w: World, seed: int) -> World:
    b = Builder(w, seed)
    for story in (1, 2, 3, 4, 5, 6, 7, 8):
        getattr(b, f"story_{story}")()
    return w
