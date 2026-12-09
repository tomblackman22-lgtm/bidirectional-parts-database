# Ideas

Good ideas that are out of scope for this build. Recorded here, not built.

- Model a number being replaced by a newer number over time, as its own kind of link with
  dates. The brief uses "cross-reference" only, so this is left out.
- Let a parts seller set a different confidence threshold per part type, for example
  stricter for safety-critical braking parts than for trim.
- From the Phase 4 held-out run (not applied: `validator-v1` stays frozen):
  - Learn each supplier's conventions. A supplier whose sides disagree on nearly every sided
    part, or whose sizes differ by a steady gap, is translated rather than rejected (owner's
    stories 7 and 8).
  - Compare part types through a list of wordings, not exact text (story 6).
  - Check that the two parts' vehicle lists overlap (build years, trims, body styles) before
    passing fitment on, and store a replacement as one-way (stories 1, 2, 3 and 5).
- From the owner, after the Phase 4 trial marks (not built; see DECISIONS.md):
  - Give each part type its own set of fit-deciding attributes, each marked as exact or
    within a stated tolerance.
  - Make confidence grow with the number of matching attributes.
  - Weight a match against the OEM part above a match against another aftermarket part.
- Generator v2: patterns seen in real disc listings the owner shared (December). The listings
  themselves are not used or kept; only these patterns, to be rebuilt in invented forms:
  - Front or rear axle as a fit-deciding attribute, working like left and right.
  - A second size (thickness) that separates parts sharing the first size.
  - Grade variants: the same brand and sizes with a suffix for a better material or finish.
    Whether a grade variant is a valid cross-reference is a decision for the parts seller.
  - Suppliers that leave out attributes, such as the axle, rather than state them.
  - Number formats with spaces, dots and dashes, and sizes written with a decimal comma.
