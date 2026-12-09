# Owner's error stories (Phase 4)

**Who wrote what.** The owner wrote the eight stories below in plain English, in the
Claude Code chat on 9 December 2026, after the `validator-v1` tag existed. They are
copied here word for word. Claude did not edit them. Claude turned each story into a
held-out scenario in `src/partsdb/world/heldout.py`; how each was modelled, and where the
fictional world could not follow a story exactly, is in [docs/HELDOUT.md](../docs/HELDOUT.md).

The stories describe how things go wrong in practice, in general terms. They name no
real make, brand, part number or vehicle.

---

Story 1: The mid-life refresh
Type: wrong link (type, side and size agree)
What happens: A model gets a styling refresh partway through its life. The front panel before and after is the same part type, same side and near enough the same dimensions, so someone links the two numbers as equivalent. The mounting points moved slightly, and the later part will not line up on the earlier car.
What people notice: The part arrives, looks right on the bench, and is only rejected at fitting. Returns cluster around vehicles built close to the changeover.
Why it's hard to spot: Every attribute anyone recorded matches. The only difference is a build date range that one of the two sources never captured.

Story 2: The option nobody recorded
Type: wrong link (type, side and size agree)
What happens: Two bumper covers are identical except that one has cut-outs for sensors and the other doesn't. One catalogue lists the option in a free-text note and the other not at all, so the link is made on the structured fields alone.
What people notice: Roughly half the orders are fine and half come back, depending on the trim level of the car.
Why it's hard to spot: The link is right often enough that it looks like bad luck and not a bad link.

Story 3: The one-way replacement
Type: wrong link (type, side and size agree)
What happens: A manufacturer replaces an old number with a new one. The new part fits older cars, but the old part does not fit newer ones because a connector changed. The replacement is stored as a plain two-way equivalence.
What people notice: Problems appear only when old stock is sold against the new number, which is occasional and tends to come from sellers clearing shelves.
Why it's hard to spot: The link is officially documented and correct in one direction.

Story 4: The dropped suffix
Type: wrong link (type, side and size agree)
What happens: Two numbers differ only by a trailing letter that marks the finish: one is primed for painting, the other is textured and fitted as it comes. A clean-up step strips punctuation and trailing characters to make matching easier, and the two collapse into one.
What people notice: The part fits perfectly and is still wrong. Complaints are about appearance, not fit, so they often get logged as quality issues.
Why it's hard to spot: The numbers look like the same number typed two ways, which is exactly what the clean-up step was built to fix.

Story 5: The other body style
Type: wrong link (type and side agree, size close)
What happens: A rear lamp for the saloon is linked to the rear lamp for the estate version of the same model. Same name, same side, same year range, and the listed sizes differ by little enough to pass as a measuring difference.
What people notice: The shape is visibly wrong as soon as it's offered up to the car.
Why it's hard to spot: Both catalogues file the part under the model name only, with the body style buried in a note or missing.

Story 6: Two badges, one part
Type: looks wrong, is right
What happens: Two sister brands build cars on a shared platform and sell the same bracket under different numbers, with different descriptions and different vehicle lists. The link between them looks like a mistake across brands.
What people notice: A reviewer flags it because nothing about the two records appears to match except the part type.
Why it's actually right: It is the same physical part from the same factory, and people in the trade swap them routinely.

Story 7: Left from where?
Type: looks wrong, is right
What happens: One source names sides as seen from the driver's seat and the other as seen facing the front of the car. The same door mirror is "left" in one catalogue and "right" in the other.
What people notice: The link shows an outright side conflict, which is normally the strongest sign of an error.
Why it's actually right: Both sources agree on the part and disagree only on the convention. The conflict appears on every sided part from that source, not just this one.

Story 8: Measured differently
Type: looks wrong, is right
What happens: One source records the size of the part itself and the other records the size of the box it ships in, or measures it with its bracket attached. The two sizes differ by enough to look like different parts.
What people notice: A size mismatch on a link that otherwise agrees on everything.
Why it's actually right: It is one part measured two ways. The gap is consistent across everything from that source, which is the clue.
