# Plan (Phase 0)

Status: **approved by the owner on 9 Dec 2026.** This plan is followed phase by phase;
any change to it is recorded in [DECISIONS.md](DECISIONS.md).

All names and numbers below are fictional.

## Terms

- **Manufacturer (OEM) part:** a part number issued by a vehicle maker.
- **Aftermarket part:** a replacement part from another brand, sold as equivalent to an
  OEM part.
- **Performance part:** an upgrade part, sold as fitting in place of an OEM part.
- **Cross-reference:** a claim, made by a supplier, that one part number is equivalent to
  another.
- **OEM-level fitment:** the vehicles an OEM part fits. This is the only fitment stored.
- **Aftermarket-level fitment:** fitment derived for an aftermarket or performance part
  from the OEM parts it is linked to.

## 1. Part-number identity

Every part number is stored twice:

- `number_raw`: exactly as the source wrote it;
- `number_norm`: upper-cased, with every hyphen, full stop, space, slash and other
  character that is not a letter or digit removed.

| Raw | Style | `number_norm` |
|---|---|---|
| `31.42.6 781 503` | dotted groups | `314267815031` |
| `4K0 615 301 A` | space-separated groups | `4K0615301A` |
| `54302-1AB0A` | hyphenated | `543021AB0A` |
| `0123456789` | plain digits | `0123456789` |

A part's identity is its brand plus its normalised number, written `OSTREL|0123456789`
(the owner's rule, 9 Dec 2026). The same number under two brands is two different parts and
is never merged. Brand names are normalised the same way.

- The `|` separator stops two different pairs from producing the same key: brand `AB` with
  number `C123` and brand `ABC` with number `123` would both give `ABC123` if the two were
  simply joined.
- Leading zeros are kept: `0123456789` and `123456789` are different numbers.
- Labels in supplier text (`OE:`, `Ref.`) are removed by the extractor before a number is
  normalised.
- If two different raw numbers under one brand normalise to the same value, that is
  recorded as a data-quality warning and shown, not merged silently.

## 2. Data model (SQLite)

SQLite ships with Python, its recursive queries handle chain-walking, and one file is easy
to hand around. The data is about ten thousand parts, so DuckDB's analytical speed would
not matter.

```
make(make_id, name)
model(model_id, make_id, name)
vehicle(vehicle_id, model_id, year_from, year_to, engine_code)
brand(brand_id, code, name, kind)              -- kind: oem | aftermarket | performance
part(part_key, brand_id, number_raw, number_norm, part_type,
     side, dim_a, dim_b, engine_family)
oem_fitment(part_key, vehicle_id)              -- OEM-level fitment, the only fitment stored
supplier(supplier_id, name)
claim(claim_id, supplier_id, source_row, raw_text,
      from_key, to_key, extraction_method)     -- rules | model
link_decision(run_id, from_key, to_key, status, confidence, evidence_json)
                                               -- validated | unvalidated | rejected | conflict
```

Aftermarket-level fitment is never stored. It is derived as the union of the OEM-level
fitment of every OEM part the part is linked to by a validated link. The generator's
ground-truth file is kept apart from the database and is opened only by the evaluation
code; a test enforces this.

## 3. The fictional world (Phase 1)

- Six invented makes, each with its own numbering style: dotted groups, plain digits,
  space-separated groups with a letter suffix, hyphenated, a letter prefix plus digits,
  and a mixed style. Every invented name is checked against the real-name block-list
  before it is used.
- The last character of every OEM number is a weighted check character. It gives the
  validator evidence that does not depend on suppliers agreeing: most one-character typos
  and swapped neighbours fail it.
- About 60 models with year ranges and one to three engine codes each; about 2,000 OEM
  parts across about 15 part types, with fitment; about 10 aftermarket and performance
  brands with about 6,000 parts; 8 supplier catalogues.
- Every part has attributes: side (left, right or none), two dimensions and an engine
  family. Aftermarket parts take their true attributes from the OEM part they really
  match. Suppliers restate attributes, sometimes wrongly.
- The same seed always produces byte-identical files.

### 3.1 Calibration from real data (owner's decision, 9 Dec 2026)

The generator's settings come from real data held by the owner's own business. That data
never enters the repository. It works like this:

1. **Sources.** The owner names the folders and files that count, and confirms the
   business owns them. Anything licensed from a third party, or held for an employer, is
   left out.
2. **A separate calibration script** (`calibrate/measure.py`) reads them from a path given
   in an environment variable. The script is committed; it contains no data and no paths.
   It runs only on the owner's machine and is never run in CI.
3. **Aggregates only.** It writes `calibration/measured.json`, which holds:
   - the share of each numbering style, labelled `style_1` to `style_n`;
   - the length distribution of normalised numbers;
   - how many numbers one cell holds;
   - the separators and labels used;
   - how often a number appears under more than one brand;
   - the cross-references per part and chain lengths;
   - where the data can show it, how often cross-references disagree.
   No brand, make, part number, model or individual record appears in the file. Small
   groups (fewer than 20 records) are merged or dropped, so that no figure describes one
   identifiable item.
4. **The owner reviews `measured.json`** before it is committed. The real-name and
   personal-data checks run over it like every other file.
5. **The generator reads only `measured.json`**, plus its own fictional name and number
   inventions. Where a real figure cannot be measured, the setting is chosen by hand and
   marked "assumed" in the file.

What this means for the results: the error mix is realistic, but the fitment, the
attributes and the errors themselves are still invented. The README will say that the
hypotheses were tested on fictional data shaped by real figures, not on real data.

## 4. Planted errors

| Error | What it looks like | Evidence that should catch it |
|---|---|---|
| Typo | One character changed, or two neighbours swapped | OEM check character fails |
| Left/right confused | Link to the opposite-side OEM part | Side disagrees |
| Neighbouring engine | Link to the same part type for a sibling engine | Engine family or dimensions disagree |
| Copied link | Supplier B copies supplier A's rows, mistakes included | Copy detection |
| Number reused | The same normalised number under two brands for unrelated parts | Composite key; part type or dimensions disagree |
| Wrong link in a chain | A to B is right, B to the OEM part is wrong | Fitment passes only along validated links |

There are also planted **right links that look wrong**, such as an odd format or a single
supplier who is correct, to measure how many good links the validator throws away. The
owner's held-out stories (Phase 4) add cases that the validator was never tuned on.

Supplier text is messy: several numbers in one cell, mixed separators, labels, varying
spacing. A deliberately hard tier of free-text notes (`as per 4K0 615 301 A but LH only`)
is beyond the rules, so the model fallback has real work to do.

## 5. When a link is validated

A cross-reference from part X to an OEM part is **validated** only if all of these hold:

1. **Number integrity:** the OEM number exists in its make's format and passes its check
   character.
2. **Same part type.**
3. **Attributes agree:** the same side, dimensions within tolerance and a compatible engine
   family. Attributes a supplier did not give count as unknown, not as agreeing.
4. **Support:** either two or more suppliers that are not copies of each other make the same
   claim, or every attribute is known and agrees.

A claim that fails check 1, 2 or 3 is **rejected**. A claim with no failure but not enough
support is **unvalidated**: it is shown, but passes on no fitment.

**Copy detection.** Two suppliers are treated as copies for a claim when they share a rare
wrong token or the same row order, and their formatting of the claim is identical.

**Confidence (0 to 100).** Number integrity 20, part type 20, attributes up to 30, support
up to 30. Support from a copy scores nothing. The acceptance threshold is tuned on the
development seeds only, one change per logged run, then frozen at the `validator-v1` tag.

**Conflicts.** A part is in conflict when its validated links point to OEM parts of
different part types, or of opposite sides. The lookup lists every conflict with both
trails. Conflicts are never resolved silently.

**Direction.** Claims are stored in the direction the supplier stated them. Round-trip
consistency (H3) is reported twice: over validated links, and over all claims as stated.
The second shows one-way links: a supplier says X matches an OEM part, but nothing leads
back from the OEM part to X.

## 6. Measures

- **Unit of fitment:** one (part, vehicle) pair. A *wrong* fitment is a derived pair that
  is not in the ground truth. A *kept* fitment is a true pair that is still derived.
- **H1:** wrong-pair rate by chain length (1, 2, 3, 4 or more), set beside the rate that
  simple compounding of per-link errors would predict.
- **H2:** the share of the baseline's wrong pairs that the validator removes (target at
  least 80%<!-- src: config.yaml#hypotheses.h2.wrong_removed_min pct -->), and the share of
  true pairs it keeps (target at least 90%<!-- src: config.yaml#hypotheses.h2.correct_kept_min pct -->),
  per seed, reported as a mean and range over five seeds.
- **H3:** the share of parts whose round trip through the OEM part returns the starting
  part (target at least 99%<!-- src: config.yaml#hypotheses.h3.round_trip_min pct -->),
  in both forms described in section 5.

## 7. Checks in CI

Six jobs, none of which needs an API key or calls the model:

- **lint:** ruff check and format.
- **tests:** pytest, plus the check that every figure in the documents traces to a file.
- **secret-scan:** gitleaks over the full history.
- **personal-data-scan:** email addresses outside an allow-list, Windows user paths, UK
  postcode patterns, and the owner's private strings (personal email address, employer
  names), held in a repository secret so they are never written into the repo.
- **real-names:** real vehicle makes and well-known parts brands, over the full history.
  The block-list is committed only as hashes.
- **commit-identity:** every commit's author and committer is the owner's no-reply
  address (or GitHub's own address on web merges).

Every `make` target has a PowerShell equivalent: `powershell -File make.ps1 <target>`.

## 8. Planned runs

The runs in brief section H, with one addition proposed:

| Run | What changes from the run before | Data |
|---|---|---|
| Extraction, rules only | No model | Labelled sample |
| Extraction, rules plus model | The model handles what rules cannot parse | Labelled sample, three runs |
| Baseline | Every claim trusted | Development seeds |
| **Baseline, number-only key (proposed)** | **Identity is the number alone, without the brand** | **Development seeds** |
| Validator development | One evidence rule or threshold per run, each logged | Development seeds |
| `validator-v1` held-out | Nothing: the tagged validator, run once | Held-out seeds |
| Baseline held-out | Every claim trusted | Held-out seeds |
| Owner's blind marks | A person judges 30 links | Held-out sample |

The added run measures how many wrong fitments come only from merging unrelated parts that
share a number across brands, which is the reason for the composite key.

## 9. Owner marking without editing a CSV

- **Error stories:** written by the owner in plain English in chat, committed word for
  word to `eval/owner_stories.md` with a note of who wrote what.
- **Blind link marks:** a local HTML page shows one link at a time with its evidence, but
  not the validator's verdict. The owner clicks "trustworthy" or "not" and can add a note;
  the page then downloads `owner_marks.json`, which is committed. A trial of five comes
  first.

## 10. Owner inputs needed to close Phase 0

1. Confirm "Keep my email addresses private" and "Block command line pushes that expose my
   email" are ticked in GitHub email settings.
2. Set an API key in `PARTSDB_ANTHROPIC_KEY`, and confirm Anthropic credit above the
   £10<!-- src: config.yaml#budget.cap_gbp --> cap. Then `make preflight` makes one small
   paid call.
3. Approve this plan. Done 9 Dec 2026, including the extra run in section 8.
4. Approve the real-name block-list (shown in chat, not committed).
5. Data question: decided on 9 Dec (option B, section 3.1). For Phase 1, the owner names
   the source folders and confirms the business owns them.
