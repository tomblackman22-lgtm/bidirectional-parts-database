# Held-out evaluation (Phase 4)

**All data is fictional.**

## What was done, and by whom

1. **The owner** wrote eight stories of how cross-references go wrong in practice, after
   `validator-v1` was tagged. They are in [eval/owner_stories.md](../eval/owner_stories.md),
   word for word.
2. **Claude** turned each story into a held-out scenario (`src/partsdb/world/heldout.py`),
   generated five held-out seeds (201 to 205, listed in `config.yaml`) and ran the baseline
   and `validator-v1` once on each, with `partsdb heldout`. The command refuses to run if the
   validator's code or settings differ from the tag; the results file records that they did
   not. A test checks this on every push.
3. **The owner** marks 30 links blind, after a trial of five (see the end of this page).

## How each story was modelled

Each of stories 1 to 6 is planted 25 times per seed; stories 7 and 8 apply to one whole
supplier each.

| Story | How it appears in the fictional world |
|---|---|
| 1. Mid-life refresh | A later build of the same model takes a new part with the same type, side and size. An earlier part's aftermarket equivalent is linked to the later number. |
| 2. Option not recorded | A trim with sensors takes a twin part with the same attributes. One row cites both numbers, so about half of what it passes on is wrong. The free-text note is not modelled: such rows are not loaded (rules-only extraction). |
| 3. One-way replacement | A new number fits old and new cars; the old one fits only old cars. The old part's equivalent cites the new number (wrong), and the new part's equivalent cites the old number (right, one way). |
| 4. Dropped suffix | A finish letter is added to an OEM number. In this world every OEM number ends in a check character, so the letter has to sit after it, and the number then fails its check. **This is not a fair test of the story** (see below). |
| 5. Other body style | Another body style of the same model takes a twin part 1 or 2 mm different. |
| 6. Two badges, one part | A sister make sells the same part under its own number. A new aftermarket part is listed with the sister's wording for the part type (for example "Disc, brake") and cites the sister's number. |
| 7. Left from where? | One supplier names every side the other way round. |
| 8. Measured differently | One supplier adds a fixed 12 to 30 mm to every size. |

Stories 1 to 6 add rows to ordinary suppliers, including the two suppliers of stories 7 and
8. Those rows then also carry flipped sides or packed sizes. The results below are split by
supplier for that reason.

## Results

**H2 (held out).** `validator-v1` removes
87.2%<!-- src: results/heldout/summary.json#summary.wrong_removed.mean pct --> of the baseline's wrong fitments (range
81.3%<!-- src: results/heldout/summary.json#summary.wrong_removed.min pct --> to 91.8%<!-- src: results/heldout/summary.json#summary.wrong_removed.max pct -->; target at least
80%<!-- src: config.yaml#hypotheses.h2.wrong_removed_min pct -->) and keeps
65.5%<!-- src: results/heldout/summary.json#summary.right_kept.mean pct --> of its right ones (range 60.7%<!-- src: results/heldout/summary.json#summary.right_kept.min pct --> to
74.5%<!-- src: results/heldout/summary.json#summary.right_kept.max pct -->; target at least
90%<!-- src: config.yaml#hypotheses.h2.correct_kept_min pct -->).

**Verdict on H2: not met.** The first half holds; the second fails on every seed. On the
development seeds the same validator kept
94.5%<!-- src: results/validator/runs/05-validator-one-supplier-is-support-at-confidence-70-or-more.json#summary.right_kept.mean pct -->; the drop comes from stories 6, 7 and 8.

**H1 (held out).** With every claim trusted, the wrong share is
7.2%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.1.mean pct --> at one hop,
19.5%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.2.mean pct --> at two and
48.6%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.3+.mean pct --> at three or more. Compounding the
one-hop rate would predict 14.0%<!-- src: results/heldout/summary.json#summary.compounding_prediction.2 pct --> and
20.2%<!-- src: results/heldout/summary.json#summary.compounding_prediction.3+ pct -->.

**Verdict on H1: supported.** Errors rise with chain length, and faster than compounding
alone, as on the development seeds.

Overall, the baseline's wrong share is 17.7%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share.mean pct --> and the
validator's 4.0%<!-- src: results/heldout/summary.json#summary.validator_wrong_share.mean pct -->. The validator produces
53.8%<!-- src: results/heldout/summary.json#summary.validator_coverage.mean pct --> of all true pairs, against the baseline's
82.3%<!-- src: results/heldout/summary.json#summary.baseline_coverage.mean pct -->.

### Wrong-link stories: how often the validator accepted the wrong link

| Story | Ordinary suppliers | Story 7 supplier | Story 8 supplier |
|---|---|---|---|
| 1. Mid-life refresh | 30 of 33 | 34 of 51 | 5 of 41 |
| 2. Option not recorded | 39 of 41 | 31 of 42 | 9 of 42 |
| 3. One-way replacement | 33 of 34 | 22 of 43 | 11 of 48 |
| 4. Dropped suffix | 0 of 46 | 0 of 42 | 0 of 37 |
| 5. Other body style | 37 of 38 | 6 of 36 | 11 of 51 |

From ordinary suppliers, the validator accepted
95.2%<!-- src: results/heldout/story_breakdown.json#stories_1_2_3_5_other_suppliers.accepted_share pct --> of the wrong links in
stories 1, 2, 3 and 5. **It cannot tell these links from right ones.** Type, side and size
agree, and nothing else it checks differs: not build dates, trims, body styles or which way a
replacement runs. Where it rejected them, it was almost always for an unrelated reason: the
row sat with the supplier that names sides the other way or measures with packaging.

Story 4 was rejected every time, but only because the added letter breaks the fictional
check character. This says nothing about the real risk in the story. The project's
normalisation keeps trailing letters, so the two numbers stay apart as keys; the clean-up
step the story warns about is not used here.

### Looks-wrong stories: how the validator treated right links

- **3. One-way replacement, right direction:** 111 links: 65 validated, 46 rejected.
- **6. Two badges, one part:** 117 links: 117 rejected. Every one was rejected on part
  type, because the sister's wording differs and the validator compares descriptions exactly.
- **7. Side convention:** 2883 links: 428 validated, 22 unvalidated, 2373 rejected, 60 not loaded.
- **8. Measured differently:** 5376 links: 817 validated, 36 unvalidated, 4386 rejected, 137 not loaded.

Stories 7 and 8 account for most of the right fitments lost. The validator treats each link
on its own, so it cannot see that one supplier disagrees on every sided part, or by the same
gap on every size, which is the clue both stories point to.

## Lists

- `results/heldout/wrong_links_accepted.csv`: every wrong link the validator accepted
  (312 across five seeds), with the planted error and the
  evidence.
- `results/heldout/right_links_rejected.csv`: every right link it rejected
  (19820), with the reason. By reason:
  dim_a disagrees 7052, dim_b disagrees 1985, part type 117, side disagrees 5226, unknown number 5440.
  "Unknown number" links cite parts that exist but are in no catalogue; they carry no
  fitment either way.

## What would fix it (not done: the validator stays frozen)

These are ideas for a later version, recorded in [IDEAS.md](IDEAS.md), not changes:

- Learn each supplier's conventions: a supplier whose sides disagree on nearly every sided
  part, or whose sizes differ by a steady gap, is translated rather than rejected.
- Compare part types through a list of wordings, not exact text.
- Check that the two parts' vehicle lists overlap (build years, trims, body styles) before
  passing fitment on, and store a replacement as one-way.

## Owner's blind marks

`partsdb marking` writes `eval/marking/trial.html` (five links) and `eval/marking/main.html`
(30 links), drawn from the held-out seeds, stratified by the validator's status, which the
page does not show. The sample is in `eval/marking/selection.json`. `partsdb marks <trial|main>` compares
the owner's marks with the validator and the truth.

**Trial (five links).** The owner marked all 5 links not trustworthy. All 5 are right
links in the truth. The validator accepted 2, left 1 unvalidated and rejected 2: it agreed
with the truth on
40.0%<!-- src: results/heldout/marks_trial.json#validator_agrees_with_truth pct --> of
them, and the owner on
0.0%<!-- src: results/heldout/marks_trial.json#owner_agrees_with_truth pct -->. On each
card the evidence disagreed somewhere. Three disagreements came from the story 7 and 8
suppliers, one was a 2 mm size gap, and on one the cited part had no sizes. Seen one link at
a time, a supplier-wide convention looks exactly like a bad link. The owner also judged
more strictly than the validator: a 2 mm gap that the validator allows was not trusted.

The owner's comment after the trial: attributes should carry more of the weight. The
attributes that decide fit vary by part type, and more of them matching should mean more
confidence. A match against the OEM part counts for more than a match against another
aftermarket part. These ideas are recorded in [IDEAS.md](IDEAS.md). The owner decided not
to build a second validator ([DECISIONS.md](DECISIONS.md)).

**Main (30 links).** These cards also showed vehicle fitment, which the owner asked for:
what the cited part fits and what the listed part's other cross-references fit. The
validator does not use fitment, so on this page the owner had more evidence than it did.
The owner trusted 11 of the 30 links and the validator accepted 12. The two agreed on
83.3%<!-- src: results/heldout/marks_main.json#owner_agrees_with_validator pct --> of
links. Against the truth, the owner was right on
36.7%<!-- src: results/heldout/marks_main.json#owner_agrees_with_truth pct --> and the
validator on
40.0%<!-- src: results/heldout/marks_main.json#validator_agrees_with_truth pct -->.

**A flaw in the sample: all 35 marked links are right links.** The marks therefore measure
only how many right links each keeps, not whether wrong ones are caught. There are two
causes:

- Links citing a number found in no catalogue were left out, because there is nothing to
  judge. Most planted wrong links are typos of that kind, so they never reached the pool.
- The sample was drawn by the validator's status, not by the truth. Among the remaining
  links, wrong ones are rare:
  1.3%<!-- src: results/heldout/marks_pools.json#pools.validated.wrong_share pct --> of validated,
  11.6%<!-- src: results/heldout/marks_pools.json#pools.rejected.wrong_share pct --> of rejected and
  1.1%<!-- src: results/heldout/marks_pools.json#pools.unvalidated.wrong_share pct --> of unvalidated
  links (counts in `results/heldout/marks_pools.json`). About two wrong links were
  expected in the 35, and none came up.

What the marks do show: shown one link at a time, the owner is about as cautious as the
validator, and mostly for the same reasons. Of the 14 links the validator rejected for a
side or size disagreement, the owner trusted 1. Most of those disagreements came from
ordinary measuring gaps or from the story 7 and 8 suppliers' conventions. With fitment
shown, the owner trusted 6 of 12 links and 5 of 18 without it. The numbers are too small
to say whether fitment helped.
