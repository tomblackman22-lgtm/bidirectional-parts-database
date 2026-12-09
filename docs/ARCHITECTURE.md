# Architecture

**All data is fictional.** Every name and number below is invented.

How the database is built and how a lookup works in both directions. For what each part
was measured to do, see [EVALUATION.md](EVALUATION.md).

## Overview

```mermaid
flowchart TB
    subgraph gen ["Generator: partsdb generate / heldout"]
        W["out/&lt;seed&gt;/world/<br/>makes, vehicles, OEM parts,<br/>OEM-level fitment, supplier catalogues"]
        T["out/&lt;seed&gt;/truth/<br/>true groups, every claim marked right or wrong"]
    end
    W --> X["extract.py<br/>catalogue text to claims"]
    X --> D[("parts.sqlite<br/>database.py")]
    W --> D
    D --> V["validator.py<br/>one decision per link"]
    D --> F["fitment.py<br/>derived fitment"]
    V --> F
    V --> L["lookup.py<br/>forward and reverse"]
    D --> L
    L --> S["site.py<br/>demo pages in docs/"]
    F --> E["evaluate.py<br/>measures against the truth"]
    L --> E
    T --> E
```

Only `evaluate.py` (and the generator that writes it) reads `truth/`. A test fails if any
other module names that folder. The validator and lookup see what a parts seller would
see: catalogues and OEM-level fitment.

| Module | Job |
|---|---|
| `world/generate.py`, `world/numbers.py`, `world/names.py` | The seeded fictional world: makes, numbering styles, check characters, parts, catalogues, planted errors |
| `world/params.py` | Generator settings, measured or assumed ([DATA.md](DATA.md)) |
| `world/heldout.py` | The owner's eight held-out stories, planted into the held-out worlds |
| `identity.py` | Normalising numbers and building the `BRAND|NUMBER` key |
| `extract.py` | Rules, then the model fallback, from catalogue text to claims |
| `llm.py`, `costs.py`, `resumable.py` | Model calls, the cost ledger and resumable paid runs |
| `database.py` | Loads one world into SQLite |
| `validator.py` | The link-by-link decision, frozen as `validator-v1` |
| `fitment.py` | Aftermarket-level fitment, worked out from links |
| `lookup.py` | The lookup in both directions, and conflicts |
| `evaluate.py` | Every measurement, against the ground truth |
| `marking.py` | The owner's blind marking pages |
| `site.py`, `site_assets/` | The static demo site |
| `realnames.py` | The real-name block-list check used by the generator |

## Part identity

Every part number is stored twice: `number_raw` exactly as the source wrote it, and
`number_norm`, upper-cased with every character that is not a letter or digit removed.

| Raw | Style | `number_norm` |
|---|---|---|
| `31.42.6 781 503` | dotted groups | `31426781503` |
| `4K0 615 301 A` | space-separated groups | `4K0615301A` |
| `54302-1AB0A` | hyphenated | `543021AB0A` |

A part's identity is its brand plus its normalised number, written `BRAND|NUMBER`, for
example `KABU|221056SF0K`. The same number under two brands is two parts and is never
merged; trusting the number alone roughly doubles wrong fitment
([VALIDATOR.md](VALIDATOR.md)). The `|` stops two different pairs from making the same
key: brand `AB` with number `C123` and brand `ABC` with number `123` would otherwise both
give `ABC123`. Leading zeros are kept.

## Data model

SQLite: it ships with Python and the data is about ten thousand parts per world.

```text
make(make_id, name, number_style)
model(model_id, make_id, name, year_from, year_to)
vehicle(vehicle_id, model_id, engine_code, engine_family)
brand(brand_id, code, name, kind)                -- kind: oem | aftermarket | performance
part(part_key, brand_id, number_raw, number_norm,
     part_type, side, dim_a, dim_b, engine_family, listed)
oem_fitment(part_key, vehicle_id)                -- OEM-level fitment, the only fitment stored
supplier(supplier_id, name)
catalogue_row(supplier_id, source_row, part_key, description,
              side, dim_a, dim_b, raw_text, extracted)
claim(claim_id, supplier_id, source_row, ref_index, raw_number,
      from_key, to_key, extraction_method)       -- rules | model
link_decision(run_id, from_key, to_key, status, confidence, evidence_json)
```

- **A claim keeps its direction.** `from_key` is the part a supplier lists; `to_key` is
  the part its catalogue cites. Both directions of the lookup use the same claims.
- **Aftermarket-level fitment is never stored.** It is worked out from links each time,
  so withdrawing a link withdraws its fitment at once.
- An aftermarket part's attributes are the most common values its suppliers state.

## The validator

For each distinct link (listed part to cited part), in this order. The first failure
rejects the link and is recorded as the reason.

1. **Number integrity.** The cited number must be known. If it is an OEM number it must
   pass its make's check character, which catches most one-character typos and swapped
   neighbours. Failures: *unknown number*, *check character*.
2. **Same part type**, compared as text. Failure: *part type*.
3. **Attributes agree:** the same side, and each size within 2 mm. A value nobody stated
   counts as unknown, not as agreeing. Failures: *side disagrees*, *dim_a disagrees*,
   *dim_b disagrees*.
4. **Support.** The link is **validated** if any of these holds; otherwise it is
   **unvalidated**: shown, but passing nothing on.
   - two or more independent suppliers make the claim;
   - every attribute is known and agrees;
   - one supplier makes it and its confidence is at least 70.

**Confidence (0 to 100):** number integrity 20, part type known on both sides 20,
attributes up to 30 in proportion to how many are known and agree, support 30 with two
independent suppliers or 15 with one.

**Copy detection.** Two suppliers whose catalogue rows are more than half identical, part
and text alike, count as one source, so a copied catalogue adds no support.

The settings live in `config.yaml` under `validator:`. Each was set by one logged run on
the development worlds ([VALIDATOR.md](VALIDATOR.md)) and frozen at the git tag
`validator-v1`. `partsdb heldout` and `partsdb roundtrip` refuse to run if the code or
settings differ from the tag.

## The lookup

`lookup.py` builds two indexes from the validated links only:

- **forward:** listed part to the parts it cites;
- **backward:** cited part to the parts that cite it.

Then, for any part:

- **Traced OEM parts:** a breadth-first walk along the forward index until OEM parts are
  reached. Each is kept with its shortest trail, ties broken by key so that the result is
  the same every time.
- **Vehicles:** the union of the OEM-level fitment of every traced OEM part, each vehicle
  tagged with the OEM part it comes from. For an OEM part, its own fitment.
- **Equivalents:** for each traced OEM part (or the OEM part itself), a breadth-first walk
  along the backward index, giving every part that traces to it, with its trail.
- **Conflicts:** two traced OEM parts with different part types, or opposite sides. Both
  trails are shown; nothing is resolved silently.
- **Other links:** the part's unvalidated and rejected links, with their reasons. They are
  shown and pass nothing on.

A typed number is normalised first, so `22105-6SF0K`, `22105 6sf0k` and `221056SF0K` find
the same part. Without a brand, every brand that uses the number is shown.

Because the reverse walk uses the same links as the forward walk, any part reached on the
way out is found again on the way back. A test checks this. That is why H3 is measured
through each part's *true* OEM part, not the one it happens to reach
([DECISIONS.md](DECISIONS.md), Phase 5).

## The demo site

`partsdb site` writes `docs/index.html`, `docs/results.html` and `docs/assets/`. The data
for held-out world 201 is embedded as a script (`data.js`), not fetched, so the pages work
when opened straight from disk. The page's lookup is a JavaScript copy of `lookup.py`; a
test runs it under Node and requires the same answers on 300 parts. Every figure on the
results page carries a source tag like the documents.

## Checks

Six CI jobs, none of which needs an API key:

- **lint:** ruff check and format.
- **tests:** pytest, the number-tracing check, and the demo pages opened in headless
  Chrome with the network blocked.
- **secret-scan:** gitleaks over the full history.
- **personal-data-scan:** email addresses, user paths and the owner's private strings
  (held in a repository secret), over the full history.
- **real-names:** a hashed block-list of real makes and brands, over every file version
  and commit message.
- **commit-identity:** every commit uses the owner's no-reply address.

**Number tracing.** Every percentage or money amount in the documents and demo pages
carries a tag naming the results file and key it comes from, such as
`<!-- src: results/heldout/summary.json#summary.wrong_removed.mean pct -->`.
`scripts/check_numbers.py` fails if the figure shown does not equal the source rounded to
the decimals shown.

Every `make` target has a PowerShell equivalent: `powershell -File make.ps1 <target>`.
