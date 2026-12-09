# Evaluation

**All data is fictional.**

What was measured, how, and what came out. Every figure carries a tag naming the results
file it comes from, and CI fails if one does not match. The detail behind each section is in
the phase documents linked from it.

## The rules the measurements follow

- **Truth is kept apart.** The generator writes the right answers to a separate folder.
  Only the evaluation code reads it; a test fails if the database, validator or lookup
  names it.
- **One change per run**, planned before it was run, each run logged with its commit.
- **Repeats.** The model step was run three times. Deterministic steps were run on five
  worlds (seeds) and are reported as the mean with the range across them.
- **Frozen before the test.** `validator-v1` was tagged in git before any held-out world
  existed, then run on the held-out worlds once. The held-out commands refuse to run if the
  validator's code or settings differ from the tag.
- **Part of the test is the owner's.** The owner wrote the eight held-out stories after
  the tag, and marked links blind.

## The unit of measurement

Fitment is measured as (part, vehicle) pairs. A derived pair is **wrong** if the part does
not truly fit the vehicle.

- **Wrong share:** wrong pairs as a share of all pairs the database gives.
- **Wrong removed:** the share of the baseline's wrong pairs the validator no longer gives.
- **Right kept:** the share of the baseline's right pairs the validator still gives.
- **Coverage:** the share of all true pairs given.

The **baseline** trusts every claim. It is what a seller gets by loading supplier
cross-references as they come.

## The planned runs

| Run | What changes | Data | Where |
|---|---|---|---|
| Extraction, rules only | No model | Every row, five development worlds | [EXTRACTION.md](EXTRACTION.md) |
| Extraction, rules plus model | The model reads what the rules cannot | Labelled sample, three runs | [EXTRACTION.md](EXTRACTION.md) |
| Baseline | Every claim trusted | Development worlds | [VALIDATOR.md](VALIDATOR.md) |
| Baseline, number-only key | Identity is the number without the brand | Development worlds | [VALIDATOR.md](VALIDATOR.md) |
| Validator development | One rule or setting per run, four runs | Development worlds | [VALIDATOR.md](VALIDATOR.md) |
| `validator-v1` and baseline, held out | Nothing: the tagged validator, run once | Held-out worlds | [HELDOUT.md](HELDOUT.md) |
| Round trip and conflicts | The lookup over the held-out decisions | Held-out worlds | [LOOKUP.md](LOOKUP.md) |
| Owner's blind marks | A person judges links | 5 trial and 30 main links, held out | [HELDOUT.md](HELDOUT.md) |

The number-only baseline was added to the brief's plan in Phase 0, and the round trip run
in Phase 5, each recorded in [DECISIONS.md](DECISIONS.md) before it was run.

## Extraction

Rules alone read
97.6%<!-- src: results/extraction/summary.json#rules_only_all_rows.claims_correct_share.mean pct -->
of claims correctly across all rows (97.3%<!-- src: results/extraction/summary.json#rules_only_all_rows.claims_correct_share.min pct -->
to 97.8%<!-- src: results/extraction/summary.json#rules_only_all_rows.claims_correct_share.max pct -->)
and read none wrongly: everything else went to the model. On the labelled sample, rules
plus model read
100.0%<!-- src: results/extraction/summary.json#labelled_sample.random.rules_plus_model_claims_correct_share.mean pct -->
of claims in all three runs, at
£0.0719<!-- src: results/extraction/summary.json#cost.gbp_per_1000_claims --> per 1,000
claims. This is easy because the fictional notes come from five templates. To keep within
the spending cap, the database loads rules-only claims; rows the rules cannot read are left
out and counted.

## Development: building the validator

On the five development worlds, trusting every claim gives
14.2%<!-- src: results/validator/runs/00-baseline-every-claim-trusted.json#summary.wrong_share.mean pct -->
wrong fitment, and identifying parts by number alone gives
27.6%<!-- src: results/validator/runs/01-baseline-number-only-identity-is-the-number-alone.json#summary.wrong_share.mean pct -->.
Four logged runs took the validator to removing
98.3%<!-- src: results/validator/runs/05-validator-one-supplier-is-support-at-confidence-70-or-more.json#summary.wrong_removed.mean pct -->
of wrong fitment while keeping
94.5%<!-- src: results/validator/runs/05-validator-one-supplier-is-support-at-confidence-70-or-more.json#summary.right_kept.mean pct -->
of right fitment. That run was frozen as `validator-v1`. These figures were tuned on these
worlds, so they are not the test.

## Held out: the test

Five new worlds (seeds 201 to 205), with the owner's eight stories planted in them.

### H1: errors rise with chain length. Supported.

| Hops to the OEM part | Wrong share, every claim trusted | Range | Compounding would predict |
|---|---|---|---|
| 1 | 7.2%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.1.mean pct --> | 6.2%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.1.min pct --> to 8.2%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.1.max pct --> | |
| 2 | 19.5%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.2.mean pct --> | 17.5%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.2.min pct --> to 22.4%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.2.max pct --> | 14.0%<!-- src: results/heldout/summary.json#summary.compounding_prediction.2 pct --> |
| 3 or more | 48.6%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.3+.mean pct --> | 45.7%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.3+.min pct --> to 54.3%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.3+.max pct --> | 20.2%<!-- src: results/heldout/summary.json#summary.compounding_prediction.3+ pct --> |

Errors grow faster than simple compounding. A long chain is one that missed the OEM number,
so it runs through more aftermarket links, each a further chance to cross into another
group of parts. Three hops and four or more are combined because few parts are four or more
hops away. The development worlds showed the same pattern.

### H2: validating removes most wrong fitment and keeps most right fitment. Not met.

| | Target | Mean | Range |
|---|---|---|---|
| Wrong removed | 80%<!-- src: config.yaml#hypotheses.h2.wrong_removed_min pct --> | 87.2%<!-- src: results/heldout/summary.json#summary.wrong_removed.mean pct --> | 81.3%<!-- src: results/heldout/summary.json#summary.wrong_removed.min pct --> to 91.8%<!-- src: results/heldout/summary.json#summary.wrong_removed.max pct --> |
| Right kept | 90%<!-- src: config.yaml#hypotheses.h2.correct_kept_min pct --> | 65.5%<!-- src: results/heldout/summary.json#summary.right_kept.mean pct --> | 60.7%<!-- src: results/heldout/summary.json#summary.right_kept.min pct --> to 74.5%<!-- src: results/heldout/summary.json#summary.right_kept.max pct --> |

The first half holds on every world; the second fails on every world. Wrong fitment falls
from 17.7%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share.mean pct -->
to 4.0%<!-- src: results/heldout/summary.json#summary.validator_wrong_share.mean pct -->,
but coverage falls from
82.3%<!-- src: results/heldout/summary.json#summary.baseline_coverage.mean pct --> to
53.8%<!-- src: results/heldout/summary.json#summary.validator_coverage.mean pct -->.

Why, by story ([HELDOUT.md](HELDOUT.md)):

- **Wrong links that look right get through.** In four stories the wrong part has the same
  type, side and sizes as the right one. From ordinary suppliers the validator accepted
  95.2%<!-- src: results/heldout/story_breakdown.json#stories_1_2_3_5_other_suppliers.accepted_share pct -->
  of them.
- **Right links that look wrong are thrown away.** One supplier names sides the other way,
  and one measures with packaging. Judged one link at a time, every one of their links
  disagrees, so most are rejected. These two stories lose most of the right fitment.
- **Wording.** A sister make's wording for a part type never matches, because types are
  compared as exact text.

### H3: the round trip through the OEM part returns the part. Not met.

Target: at least 99%<!-- src: config.yaml#hypotheses.h3.round_trip_min pct --> of parts. The round trip passes if a part's lookup reaches an OEM part in its true group, and that
OEM part's lookup returns the part: what a buyer starting from the OEM number on their car
needs. The definition was recorded before the run ([DECISIONS.md](DECISIONS.md), Phase 5).

| Links used | Round trip | Strict (no wrong OEM part reached either) |
|---|---|---|
| Validated | 57.3%<!-- src: results/lookup/summary.json#summary.validated.round_trip.mean pct --> (52.9%<!-- src: results/lookup/summary.json#summary.validated.round_trip.min pct --> to 61.8%<!-- src: results/lookup/summary.json#summary.validated.round_trip.max pct -->) | 54.8%<!-- src: results/lookup/summary.json#summary.validated.strict_round_trip.mean pct --> (51.0%<!-- src: results/lookup/summary.json#summary.validated.strict_round_trip.min pct --> to 57.9%<!-- src: results/lookup/summary.json#summary.validated.strict_round_trip.max pct -->) |
| Every claim | 87.0%<!-- src: results/lookup/summary.json#summary.all_claims.round_trip.mean pct --> (82.7%<!-- src: results/lookup/summary.json#summary.all_claims.round_trip.min pct --> to 90.5%<!-- src: results/lookup/summary.json#summary.all_claims.round_trip.max pct -->) | 69.6%<!-- src: results/lookup/summary.json#summary.all_claims.strict_round_trip.mean pct --> (62.8%<!-- src: results/lookup/summary.json#summary.all_claims.strict_round_trip.min pct --> to 72.9%<!-- src: results/lookup/summary.json#summary.all_claims.strict_round_trip.max pct -->) |

Almost every failure over validated links is a part that reaches no OEM part at all
(10,836 parts, against 136 that reach only wrong ones): its one good link was rejected. This
is H2's right-kept shortfall seen part by part. Trusting every claim finds more parts, but
sends many to wrong OEM parts too, so its strict figure falls well below its plain one.

The literal round trip, from a part to whatever OEM part it reaches and back, is
100.0%<!-- src: results/lookup/summary.json#summary.validated.literal_round_trip.mean pct -->
by construction, because both directions use the same links. It shows the lookup is
consistent, not that it is right.

**Conflicts.** Over validated links, one part in five worlds is in conflict (it reaches OEM
parts of opposite sides); trusting every claim, a mean of 343.6 parts per world would be.

## The owner's blind marks

The owner judged links one at a time, seeing the evidence but not the validator's verdict:
a trial of five, then 30, with vehicle fitment added at the owner's request. On the 30,
owner and validator agreed on
83.3%<!-- src: results/heldout/marks_main.json#owner_agrees_with_validator pct -->
of links. Against the truth, the owner was right on
36.7%<!-- src: results/heldout/marks_main.json#owner_agrees_with_truth pct -->
and the validator on
40.0%<!-- src: results/heldout/marks_main.json#validator_agrees_with_truth pct -->.

**All 35 marked links turned out to be right links**, so the marks show how cautious each
judge is, not whether either catches wrong links. The sample was drawn by the validator's
verdict, and wrong links are rare in every verdict group once links to unknown numbers are
left out. Shown one link at a time, a supplier-wide convention looks exactly like a bad
link, to a person as much as to the validator.

## What a reader should weigh

- **The world is kind to the validator.** Parts are interchangeable exactly when type,
  side and sizes match, so agreeing attributes are close to proof. Real catalogues would
  be harder ([DATA.md](DATA.md)).
- **The stories are the owner's model of reality**, planted at fixed rates. Their effect
  on the results depends on those rates.
- **Extraction is easy here**, so the later results are not limited by it. On real
  supplier text they could be.
- **H2 and H3 fail for a reason that is clear and fixable in principle:** judging links one
  at a time. The fixes are in [IDEAS.md](IDEAS.md) and were not built, to keep the tested
  validator the one that was frozen.
