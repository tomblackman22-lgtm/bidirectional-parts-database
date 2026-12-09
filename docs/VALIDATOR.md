# Database, baseline and validator (Phase 3)

**All data is fictional.**

## What is built

- `src/partsdb/database.py` loads one world into SQLite with the tables in
  [ARCHITECTURE.md](ARCHITECTURE.md) (Data model). Claims come from the extraction rules
  ([DECISIONS.md](DECISIONS.md)).
- `src/partsdb/fitment.py` derives fitment for every aftermarket and performance part a
  supplier lists: the vehicles of every OEM part reached by following links, as stated.
  Each derived (part, vehicle) pair keeps the fewest hops by which it was reached.
- **Baseline:** every claim is trusted.
- **Baseline, number-only key:** the same, but a part is identified by its number alone, so
  parts of different brands that share a number are merged.
- **Validator** (`src/partsdb/validator.py`): a link passes fitment on only if the number is
  known and passes its check, the part types match, the known attributes agree, and the
  link has support. Its settings are in `config.yaml` under `validator:`.

`partsdb run <mode> --change "<the one change>"` builds the databases for the five
development seeds, derives fitment, measures it against the ground truth and writes
`results/validator/runs/NN-*.json`. Each file records the commit it ran on.

## How it is measured

The unit is one (part, vehicle) pair. A pair is wrong if the part does not truly fit the
vehicle. *Wrong removed* is the share of the baseline's wrong pairs that a run no longer
produces (H2 target at least
80%<!-- src: config.yaml#hypotheses.h2.wrong_removed_min pct -->). *Right kept* is the
share of the baseline's right pairs that a run still produces (target at least
90%<!-- src: config.yaml#hypotheses.h2.correct_kept_min pct -->). *Coverage* is the share
of all true pairs produced. Each figure is the mean over the five seeds; each results file
also has the range.

## Logged runs

One change per run, in order. Runs 04 and 05 use a support rule added to the plan before
run 04 ([DECISIONS.md](DECISIONS.md)).

| Run | Mode | Change | Wrong share | Wrong removed | Right kept | Coverage |
|---|---|---|---|---|---|---|
| 00 | baseline | every claim trusted | 14.2%<!-- src: results/validator/runs/00-baseline-every-claim-trusted.json#summary.wrong_share.mean pct --> | 0.0%<!-- src: results/validator/runs/00-baseline-every-claim-trusted.json#summary.wrong_removed.mean pct --> | 100.0%<!-- src: results/validator/runs/00-baseline-every-claim-trusted.json#summary.right_kept.mean pct --> | 85.3%<!-- src: results/validator/runs/00-baseline-every-claim-trusted.json#summary.coverage.mean pct --> |
| 01 | baseline-number-only | identity is the number alone | 27.6%<!-- src: results/validator/runs/01-baseline-number-only-identity-is-the-number-alone.json#summary.wrong_share.mean pct --> | 0.0%<!-- src: results/validator/runs/01-baseline-number-only-identity-is-the-number-alone.json#summary.wrong_removed.mean pct --> | 100.0%<!-- src: results/validator/runs/01-baseline-number-only-identity-is-the-number-alone.json#summary.right_kept.mean pct --> | 85.3%<!-- src: results/validator/runs/01-baseline-number-only-identity-is-the-number-alone.json#summary.coverage.mean pct --> |
| 02 | validator | validator as planned | 0.0%<!-- src: results/validator/runs/02-validator-validator-as-planned.json#summary.wrong_share.mean pct --> | 100.0%<!-- src: results/validator/runs/02-validator-validator-as-planned.json#summary.wrong_removed.mean pct --> | 74.1%<!-- src: results/validator/runs/02-validator-validator-as-planned.json#summary.right_kept.mean pct --> | 63.2%<!-- src: results/validator/runs/02-validator-validator-as-planned.json#summary.coverage.mean pct --> |
| 03 | validator | dimensions may differ by up to 2 mm | 0.1%<!-- src: results/validator/runs/03-validator-dimensions-may-differ-by-up-to-2-mm.json#summary.wrong_share.mean pct --> | 99.4%<!-- src: results/validator/runs/03-validator-dimensions-may-differ-by-up-to-2-mm.json#summary.wrong_removed.mean pct --> | 79.3%<!-- src: results/validator/runs/03-validator-dimensions-may-differ-by-up-to-2-mm.json#summary.right_kept.mean pct --> | 67.6%<!-- src: results/validator/runs/03-validator-dimensions-may-differ-by-up-to-2-mm.json#summary.coverage.mean pct --> |
| 04 | validator | one supplier is support at confidence 75 or more | 0.2%<!-- src: results/validator/runs/04-validator-one-supplier-is-support-at-confidence-75-or-more.json#summary.wrong_share.mean pct --> | 99.1%<!-- src: results/validator/runs/04-validator-one-supplier-is-support-at-confidence-75-or-more.json#summary.wrong_removed.mean pct --> | 86.9%<!-- src: results/validator/runs/04-validator-one-supplier-is-support-at-confidence-75-or-more.json#summary.right_kept.mean pct --> | 74.1%<!-- src: results/validator/runs/04-validator-one-supplier-is-support-at-confidence-75-or-more.json#summary.coverage.mean pct --> |
| 05 | validator | one supplier is support at confidence 70 or more | 0.3%<!-- src: results/validator/runs/05-validator-one-supplier-is-support-at-confidence-70-or-more.json#summary.wrong_share.mean pct --> | 98.3%<!-- src: results/validator/runs/05-validator-one-supplier-is-support-at-confidence-70-or-more.json#summary.wrong_removed.mean pct --> | 94.5%<!-- src: results/validator/runs/05-validator-one-supplier-is-support-at-confidence-70-or-more.json#summary.right_kept.mean pct --> | 80.6%<!-- src: results/validator/runs/05-validator-one-supplier-is-support-at-confidence-70-or-more.json#summary.coverage.mean pct --> |

Run 05 is frozen as `validator-v1`. On every development seed it removes at least
96.4%<!-- src: results/validator/runs/05-validator-one-supplier-is-support-at-confidence-70-or-more.json#summary.wrong_removed.min pct --> of wrong pairs and keeps at least
93.1%<!-- src: results/validator/runs/05-validator-one-supplier-is-support-at-confidence-70-or-more.json#summary.right_kept.min pct --> of right ones. These are development results: the
settings were tuned on these seeds. The test of H2 is the held-out run in Phase 4.

## H1: errors by chain length (development seeds)

With every claim trusted, the share of derived pairs that are wrong grows with the number
of hops: 4.5%<!-- src: results/validator/runs/00-baseline-every-claim-trusted.json#summary.wrong_share_by_chain_length.1.mean pct --> at one hop,
13.5%<!-- src: results/validator/runs/00-baseline-every-claim-trusted.json#summary.wrong_share_by_chain_length.2.mean pct --> at two, and
50.4%<!-- src: results/validator/runs/00-baseline-every-claim-trusted.json#summary.wrong_share_by_chain_length.3+.mean pct --> at three or more. Simple compounding of
the one-hop rate would predict 8.8%<!-- src: results/validator/runs/00-baseline-every-claim-trusted.json#summary.compounding_prediction.2 pct --> at two hops and
12.8%<!-- src: results/validator/runs/00-baseline-every-claim-trusted.json#summary.compounding_prediction.3+ pct --> at three, so errors grow faster than compounding.
A likely reason: a long chain is one that missed the OEM number, so it runs through more
aftermarket hops, each a further chance to cross into another group. Three hops and four or
more are combined, because few parts are four or more hops away
([DECISIONS.md](DECISIONS.md)).

## The number-only key

Identifying parts by number alone, without the brand, roughly doubles the wrong share:
27.6%<!-- src: results/validator/runs/01-baseline-number-only-identity-is-the-number-alone.json#summary.wrong_share.mean pct --> against 14.2%<!-- src: results/validator/runs/00-baseline-every-claim-trusted.json#summary.wrong_share.mean pct -->. This is
the reason for the brand plus number key.

## Limits

- **The attribute check is strong because of how the world is built.** Parts are
  interchangeable exactly when their type, side and dimensions match, so agreeing
  attributes are close to proof. Real catalogues are less tidy. The owner's held-out
  stories in Phase 4 are meant to include wrong links whose attributes agree.
- Claims to numbers that no catalogue lists are rejected as unknown. Most of these are
  right links to parts that exist but are not listed. They carry no fitment either way.
- Conflicts (a part linked to OEM parts of different types or sides) are not yet counted;
  the lookup in Phase 5 lists them.
