# Data

**All data in this project is fictional.** Every make, model, engine, brand, supplier and
part number is invented. The generator checks every invented name and number against a
block-list of real makes and brands, and CI checks every file again.

## Where the data comes from

`partsdb generate` builds a fictional parts world from a seed. The same seed always gives
byte-identical files; a test checks this. The development seeds are listed in
`config.yaml`. Held-out seeds are created only after the validator is frozen (Phase 4).

The generator's settings are of two kinds. *Measured* settings come from aggregate figures
measured privately from the owner's own business data (see [Calibration](#calibration)).
*Assumed* settings are chosen by hand. Each generated world records which settings were
which, in `truth/generation.json`.

## Calibration

The owner decided on 9 December 2026 that the generator should be shaped by real figures
without any real data entering the repository ([DECISIONS.md](DECISIONS.md), Phase 0).

1. **Sources.** The owner chose the files and confirmed the business owns them. Anything
   licensed from a third party, or held for an employer, was left out.
2. **A separate script**, `calibrate/measure.py`, reads them from a path in an environment
   variable. It contains no data and no paths, runs only on the owner's machine and never
   in CI.
3. **Aggregates only.** It writes `calibration/measured.json`: the share of each numbering
   style (described by shape only: plain digits, spaced, dotted, hyphenated, letter prefix or
   mixed), the length of normalised numbers, how many
   numbers one cell holds, the separators and labels used, how often a number appears under
   more than one brand, and cross-references per part. No brand, make, part number, model
   or record appears in it, and groups under 20 records are merged or dropped.
4. **The owner reviewed the file** before it was committed. The real-name and
   personal-data checks run over it like every other file.
5. **The generator reads only `measured.json`**, plus its own invented names and numbers.

Eight settings came from the measurement. The rest are assumed, because the source files
do not record which cross-references are wrong. So the formats and chain shapes are
grounded in real figures, but the error rates, attributes and fitment are invented. The
known limits of the measurement are in [DECISIONS.md](DECISIONS.md) (Phase 1).

## The two folders

Each seed writes `out/<seed>/world/` and `out/<seed>/truth/`.

- `world/` is what the database, baseline, validator and lookup are allowed to read.
- `truth/` holds the answers. Only the evaluation reads it. A test fails if any other
  module names that folder.

```mermaid
erDiagram
    MAKE ||--o{ MODEL : has
    MODEL ||--o{ VEHICLE : "built with engines"
    MAKE ||--o{ OEM_PART : issues
    OEM_PART ||--o{ OEM_FITMENT : "fits (OEM-level fitment)"
    VEHICLE ||--o{ OEM_FITMENT : ""
    SUPPLIER ||--o{ CATALOGUE_ROW : publishes
    BRAND ||--o{ CATALOGUE_ROW : "listed part"
    CATALOGUE_ROW ||--o{ CROSS_REFERENCE_TEXT : "messy text, one cell"

    MAKE { string make string number_style }
    MODEL { string make string model int year_from int year_to }
    VEHICLE { int vehicle_id string model string engine_code string engine_family }
    OEM_PART { string make string part_number string part_type string side int dim_a int dim_b string engine_family }
    OEM_FITMENT { string make string part_number int vehicle_id }
    BRAND { string brand string kind }
    SUPPLIER { string supplier }
    CATALOGUE_ROW { string row_id string brand string part_number string description string side string dim_a string dim_b }
    CROSS_REFERENCE_TEXT { string cross_reference }
```

### `world/` files

| File | One row per | Notes |
|---|---|---|
| `makes.csv` | make | Six makes, each with its own OEM numbering style |
| `models.csv` | model | Ten per make, with years |
| `vehicles.csv` | model and engine | Engines are grouped into families |
| `part_types.csv` | part type | Fifteen generic types; some come in left and right |
| `brands.csv` | brand | OEM makes, aftermarket and performance brands |
| `oem_parts.csv` | OEM part | Attributes: type, side, two dimensions, engine family |
| `oem_fitment.csv` | OEM part and vehicle | OEM-level fitment, the only fitment given |
| `suppliers.csv` | supplier | Eight supplier catalogues |
| `catalogues/<supplier>.csv` | listed part | The part's brand and number, attributes as the supplier states them, and one free-text `cross_reference` cell |

Aftermarket and performance parts have no master list. They exist only as rows in
supplier catalogues, as they would for a parts seller.

### `truth/` files

| File | Contents |
|---|---|
| `part_groups.csv` | The true equivalence group of every part. Parts in one group are interchangeable. |
| `claims.csv` | Every cross-reference written into a catalogue. For each: what was meant, what was written, whether it is right, the planted error type, whether a right claim was written to look odd, and whether the row was copied from another supplier. |
| `suppliers.csv` | Which tier of parts each supplier lists, and which supplier copies which. |
| `generation.json` | The seed, every setting and its source, counts, and the planted error mix. |

## Part identity

A part is identified by its brand plus its normalised number, written `BRAND|NUMBER`.
Normalising upper-cases the number and removes every character that is not a letter or
a digit. So `31.42.6 781 503` and `31 42 6 781 503` are the same number, but the same
number under two brands is two parts.

## How the world is built

1. **Vehicles.** Six makes with ten models each. Each model is built with one to three
   engine families, and each family has two engine codes.
2. **OEM parts.** For each make, part type and engine family, three to six variants are
   made, each fitting a subset of that family's models. Sided types come as left and
   right pairs with the same dimensions. About one part in eight copies the dimensions
   of an earlier part from another make, as shared platforms do. Every OEM number ends in
   a check character.
3. **Equivalence groups.** Parts with the same type, side and dimensions are
   interchangeable and form one group.
4. **Aftermarket and performance parts.** Ten brands in three tiers, each covering some
   part types. A brand makes a part for a group with a fixed probability, set to give
   about 6,000 parts. A few numbers are deliberately reused by another brand for an
   unrelated part.
5. **Supplier catalogues.** Four suppliers list first-tier parts against OEM numbers. One
   lists second-tier parts against first-tier numbers. Two list performance parts against
   aftermarket numbers. One copies most of its rows from another supplier, mistakes
   included. Some first-tier rows cite only other aftermarket numbers. Together these
   make chains of one to four or more hops back to an OEM number.
6. **Errors.** Each cross-reference is wrong with a fixed probability. The wrong number is
   one of: a typo, the opposite side, a neighbouring engine family, a reused number under
   the wrong brand, or a part from another group. Supplier attributes are sometimes blank
   and sometimes wrong.
7. **Mess.** Several numbers per cell, mixed separators, labels such as `OE:`, brand
   names in any case, OEM numbers regrouped (a right claim that looks odd), and
   free-text notes that rules are not expected to parse.

## The development seeds

Counts for the five development seeds are in `results/world_summary.json`. For example,
seed 101 has
13990<!-- src: results/world_summary.json#seeds.101.claims --> cross-reference claims, of
which
7.7%<!-- src: results/world_summary.json#seeds.101.wrong_claim_share pct --> are wrong
before any checking.

## The held-out seeds

Seeds 201 to 205 were created only after `validator-v1` was tagged. They are built the same
way, plus the owner's eight stories of how cross-references go wrong in practice, planted
by `world/heldout.py`. How each story was modelled is in [HELDOUT.md](HELDOUT.md). The demo
site shows seed 201.
