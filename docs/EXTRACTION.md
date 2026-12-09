# Extraction (Phase 2)

**All data is fictional.**

Supplier catalogues hold their cross-references as free text in one cell per row: several
numbers, mixed separators, labels such as `OE No.`, brand names in any case, and sometimes
a note. Extraction turns each cell into a list of claims, each with a brand and a part
number. `src/partsdb/extract.py` does this. It reads only `world/`.

Run it with `partsdb extraction` (or `make extraction`, or
`powershell -File make.ps1 extraction`). The command writes `results/extraction/summary.json`
and `results/extraction/wrong.csv`.

## How it works

1. **Rules.** The cell is split on every separator, labels are removed, and the first word is
   matched against the known brand and make names. A number with no brand is given to the
   one make whose published number style it fits. Any piece the rules cannot fully account
   for sends the whole cell on to step 2. The rules never guess.
2. **Model.** The cell goes to the model with the brand list and the make number styles.
   It returns JSON in a fixed schema. A reply naming an unknown brand is not used.

## How it is measured

The truth for every row is what the generator actually wrote: each brand and number,
whether the claim is right or wrong. A row is extracted correctly when the extraction finds
exactly those references, compared by brand plus normalised number. Shares are of claims.

- **Rules alone, every row of the five development seeds.** Rules are deterministic, so
  each seed is run once and the mean and range across seeds are reported.
- **Rules plus model, a labelled sample from seed 101, three runs.** The sample has 400 rows
  drawn at random, plus 100 rows the rules cannot read, so that the model has enough to do.
  The random rows are reported apart from the added ones.

## Results

**Rules alone, all rows.** The rules extract
97.6%<!-- src: results/extraction/summary.json#rules_only_all_rows.claims_correct_share.mean pct -->
of claims correctly (range across seeds
97.3%<!-- src: results/extraction/summary.json#rules_only_all_rows.claims_correct_share.min pct -->
to
97.8%<!-- src: results/extraction/summary.json#rules_only_all_rows.claims_correct_share.max pct -->).
Every other row is passed to the model: on average
2.4%<!-- src: results/extraction/summary.json#rules_only_all_rows.rows_sent_to_model_share.mean pct -->
of rows. The rules read no row wrongly: every claim they did not extract correctly is one
they passed on.

**Rules plus model, labelled sample.** On the 400 random rows, rules alone extract
95.3%<!-- src: results/extraction/summary.json#labelled_sample.random.rules_only_claims_correct_share.mean pct -->
of claims, and rules plus model
100.0%<!-- src: results/extraction/summary.json#labelled_sample.random.rules_plus_model_claims_correct_share.mean pct -->,
in all three runs. The model read
4.8%<!-- src: results/extraction/summary.json#labelled_sample.random.rows_sent_to_model_share.mean pct -->
of these rows. That is twice the rate over all rows, which is chance in a sample of 400.
On the 100 added rows the rules cannot read, rules plus model extract
100.0%<!-- src: results/extraction/summary.json#labelled_sample.hard.rules_plus_model_claims_correct_share.mean pct -->
of claims, in all three runs.

**Cost.** The model cost
£0.0719<!-- src: results/extraction/summary.json#cost.gbp_per_1000_claims --> per 1,000
claims, because only about one row in forty goes to it. This is the mean cost per model
call (US$0.00391<!-- src: results/extraction/summary.json#cost.usd_per_model_call -->)
times the rows sent to the model per claim over all rows, times 1,000. Every paid call in
Phase 2, including a trial of ten rows, is listed in [COSTS.md](COSTS.md).

**Wrong extractions.** None: `results/extraction/wrong.csv` has a header and no rows. Each
wrong row would be listed with the cell, what was expected, what was found and the reason.

## What this does and does not show

The result is perfect, which says as much about the test as about the extractor.

- The notes in the fictional data come from five templates, such as "as per … but LH only".
  Real notes are more varied. Extraction is therefore not the hard part of this project
  on this data, and the later phases do not depend on it being so.
- Three runs of the model gave the same answers, so the range is zero.
- The owner's held-out stories in Phase 4 may include harder text. If they do, this
  measurement is run again on that text, with no change to the extractor.

## Changes to the generator found while building this

Two bugs in the Phase 1 generator, both fixed before these results were measured:

- Rewriting a seed left catalogue files from an earlier world in its folder. The folders
  are now cleared first, and a test checks this.
- When a reference meant for an OEM number was swapped for another brand's number (the
  "reuse" error), the brand could be left off, leaving an aftermarket number that no
  reader could attribute. Only a maker's own number is now ever written without its brand.

A free-text note that read "superseding stock" now reads "old stock", in line with the
project's terms.
