# Bidirectional Parts Database

A parts database that works in both directions: enter any part number, whether it is the
vehicle maker's own or an aftermarket or performance number, and get back the maker's
number it traces to, the vehicles it fits and the equivalent parts from other brands. It
was built and measured on a fictional parts catalogue where the right answers are known.

**All data in this repository is fictional.** No real vehicle, maker, brand, part number or
fitment appears anywhere ([why](#about-the-data)).

> **For demonstration only.** This project shows how a bidirectional parts database works
> and how its checks can be measured. It is not a parts catalogue and must not be used to
> choose a part for a vehicle. The results come from a small generated sample, and its
> limits are known and stated up front:
>
> - The catalogue is invented. Its error mix is set from aggregate figures, but the rate of
>   wrong links is assumed, because real files do not record which links are wrong.
> - Supplier notes come from a handful of templates, so they are far tidier than real ones.
> - The sample is small: five development worlds and five held-out worlds, so the ranges are
>   wide.
> - The checks were tuned on the development worlds and lost accuracy on the held-out ones.
>
> The full list is in [Limits, and what real data would need](#limits-and-what-real-data-would-need).

## Terms

- **Manufacturer (OEM) part:** a part number issued by a vehicle maker.
- **Aftermarket part:** a replacement from another brand, sold as equivalent to an OEM part.
- **Performance part:** an upgrade, sold as fitting in place of an OEM or aftermarket part.
- **Cross-reference:** a supplier's claim that one part number is equivalent to another.
  Here it is also called a **link**.
- **OEM-level fitment:** the vehicles an OEM part fits. This is the only fitment stored.
- **Aftermarket-level fitment:** the vehicles an aftermarket or performance part fits,
  worked out from the OEM parts it is linked to.

## The problem

The same component is sold under many numbers. A parts seller knows which cars an OEM
number fits, because the maker says so. For everything else they rely on cross-references:
"this part is equivalent to that one, so it fits the same cars". Suppliers often state a
link to another aftermarket part rather than to the OEM part, so reaching the vehicles can
take several hops. Much of this data is copied between catalogues unchecked, and one wrong
link is passed on to every part chained through it.

A **bidirectional** database answers the question from either end:

- **Forward, from any part back to the OEM part:** follow the links the supplier stated,
  hop by hop, until an OEM number is reached. The part fits the vehicles that OEM part fits.
- **Reverse, from an OEM part out:** follow the same links backwards, to find every
  aftermarket and performance part that traces to it.

The rule tested here is that fitment passes only along links that have been **validated**
back to an OEM number: the number is real, the part types match, the sizes and sides
agree, and the claim has support. Everything else is shown, with its reason, and passes
nothing on.

## Results

Measured on five held-out fictional worlds that the validator never saw while it was being
built, as the mean and the range across them. `validator-v1` was frozen with a git tag
before the held-out data existed, and run on it once.

| Hypothesis | Target | Result | Verdict |
|---|---|---|---|
| **H1:** trusting every link gives wrong fitment, and more so the longer the chain | Rises with hops | 7.2%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.1.mean pct --> wrong at one hop (6.2%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.1.min pct --> to 8.2%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.1.max pct -->), 19.5%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.2.mean pct --> at two (17.5%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.2.min pct --> to 22.4%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.2.max pct -->), 48.6%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.3+.mean pct --> at three or more (45.7%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.3+.min pct --> to 54.3%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share_by_chain_length.3+.max pct -->) | **Supported** |
| **H2:** validating links removes wrong fitment… | At least 80%<!-- src: config.yaml#hypotheses.h2.wrong_removed_min pct --> removed | 87.2%<!-- src: results/heldout/summary.json#summary.wrong_removed.mean pct --> (81.3%<!-- src: results/heldout/summary.json#summary.wrong_removed.min pct --> to 91.8%<!-- src: results/heldout/summary.json#summary.wrong_removed.max pct -->) | Met |
| …while keeping right fitment | At least 90%<!-- src: config.yaml#hypotheses.h2.correct_kept_min pct --> kept | 65.5%<!-- src: results/heldout/summary.json#summary.right_kept.mean pct --> (60.7%<!-- src: results/heldout/summary.json#summary.right_kept.min pct --> to 74.5%<!-- src: results/heldout/summary.json#summary.right_kept.max pct -->) | **Not met** |
| **H3:** from a part to its OEM part and back returns the part | At least 99%<!-- src: config.yaml#hypotheses.h3.round_trip_min pct --> | 57.3%<!-- src: results/lookup/summary.json#summary.validated.round_trip.mean pct --> over validated links (52.9%<!-- src: results/lookup/summary.json#summary.validated.round_trip.min pct --> to 61.8%<!-- src: results/lookup/summary.json#summary.validated.round_trip.max pct -->); 87.0%<!-- src: results/lookup/summary.json#summary.all_claims.round_trip.mean pct --> trusting every link | **Not met** |

In short:

- **Chains are where errors come from.** Wrong fitment rises faster with chain length than
  compounding the one-hop error rate would predict (14.0%<!-- src: results/heldout/summary.json#summary.compounding_prediction.2 pct -->
  at two hops, 20.2%<!-- src: results/heldout/summary.json#summary.compounding_prediction.3+ pct -->
  at three or more), because a long chain is one that missed the OEM number and crossed
  more aftermarket links.
- **Validation removes most of it, at a high price.** Wrong fitment falls from
  17.7%<!-- src: results/heldout/summary.json#summary.baseline_wrong_share.mean pct --> of
  what the database says to 4.0%<!-- src: results/heldout/summary.json#summary.validator_wrong_share.mean pct -->,
  but it finds only 53.8%<!-- src: results/heldout/summary.json#summary.validator_coverage.mean pct -->
  of the true fitment, against 82.3%<!-- src: results/heldout/summary.json#summary.baseline_coverage.mean pct -->
  when every link is trusted. On the development worlds it was tuned on, it kept
  94.5%<!-- src: results/validator/runs/05-validator-one-supplier-is-support-at-confidence-70-or-more.json#summary.right_kept.mean pct -->
  of right fitment; the held-out stories broke that.
- **The round trip fails for the same reason.** Most failures are parts whose only good
  link was rejected, so they reach no OEM part at all and a buyer starting from the OEM
  number cannot find them.

Full method and figures: [docs/EVALUATION.md](docs/EVALUATION.md).

## The demo

![The lookup page, showing a performance part traced back over three links to its OEM part, with the reason each link is trusted, the vehicles it fits and its equivalents](docs/images/lookup.png)

The demo is a static page over one held-out fictional world: search any number, see the
trail to the OEM part and out to the equivalents, and why each link is trusted or not. It
works offline. Open `docs/index.html` in a browser after cloning; the hosted link is added
when the repository is published.

## How it works

```mermaid
flowchart LR
    G["Generator<br/>(fictional world, seeded)"] --> C["Supplier catalogues<br/>(messy cross-reference text)"]
    G --> T[("Ground truth")]
    C --> X["Extraction<br/>(rules, model fallback)"]
    X --> DB[("SQLite<br/>parts, claims,<br/>OEM-level fitment")]
    DB --> V["Validator<br/>(validator-v1)"]
    V --> L["Lookup<br/>forward and reverse"]
    L --> S["Demo page"]
    L --> E["Evaluation"]
    T --> E
```

1. A seeded generator builds a fictional parts world, and supplier catalogues that state
   cross-references in messy text, some of them wrong. The right answers go in a separate
   ground-truth folder that only the evaluation reads.
2. Extraction turns each catalogue cell into claims of brand plus part number: rules
   first, a language model only for text the rules cannot read.
3. The database stores every part under its brand plus normalised number, every claim
   with its source and direction, and fitment for OEM parts only.
4. The validator decides, link by link, whether a claim passes fitment on, and records why.
5. The lookup follows validated links forward to OEM parts and backwards out to every
   equivalent, and flags any part whose trusted links disagree.

### A worked example

From held-out world 201. Three suppliers make three claims that chain a performance shock
absorber back to an OEM part:

```text
Biogriond 006-4756 (performance)
  > Taemitis Z535790 (aftermarket)      trusted: one supplier, nothing disagrees, confidence 85
  > Thiodrael 70 087 76 (aftermarket)   trusted: one supplier, nothing disagrees, confidence 85
  > Kabu 22105-6SF0K (OEM)              trusted: two independent suppliers, confidence 100
```

**Forward.** Looking up `006-4756` follows the links as stated and reaches the OEM part in
three hops. The OEM part fits two vehicles (Kabu Riolas 2005-2014, engines KD75 and KD91),
so the performance part fits them too. That is aftermarket-level fitment: it is not
stored, it is worked out at lookup time. The two aftermarket parts on the way are listed as
equivalents.

**Reverse.** Looking up `22105-6SF0K` follows the same links backwards and returns all
three parts, each with its trail. A seller who knows only the OEM number on a customer's
car finds every brand that fits it.

**What stops a wrong link.** Taemitis also claims a link to a number that no catalogue
lists. That link is rejected as an unknown number and passes nothing on, so it cannot add
vehicles to this part. If the middle link had been rejected, the performance part would
have reached no OEM part at all, and the reverse lookup would not find it. That trade-off
is most of what the results above measure.

Try it in the demo with the example "A part that traces back along a chain", or from the
command line below. Design: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## What it gets wrong

**Wrong links it accepted** (312 across the five held-out worlds, listed in
`results/heldout/wrong_links_accepted.csv`). Almost all come from four of the owner's
stories: a mid-life refresh, an option not recorded, a one-way replacement and another body
style. In each, the wrong part has the same type, side and sizes as the right one. From
ordinary suppliers the validator accepted
95.2%<!-- src: results/heldout/story_breakdown.json#stories_1_2_3_5_other_suppliers.accepted_share pct -->
of these. It checks attributes, not build dates, trims, body styles or which way a
replacement runs, so it cannot tell these links from right ones.

**Right links it rejected** (19,820, listed with reasons in
`results/heldout/right_links_rejected.csv`). Most come from two suppliers: one names every
side the other way round, and one measures every size with packaging. The validator judges
each link on its own, so it cannot see that a supplier disagrees in the same way every time,
and rejects them all. It also compares part-type wording exactly, so the same part
described in a sister make's words is always rejected. A further 5,440 cite numbers found
in no catalogue; those carry no fitment either way.

Details: [docs/HELDOUT.md](docs/HELDOUT.md). Fixes that were considered but not built, to
keep the tested validator frozen: [docs/IDEAS.md](docs/IDEAS.md).

## About the data

Everything is invented: six vehicle makes, their models and engines, ten aftermarket and
performance brands, eight suppliers and every part number. The generator checks each
invented name against a block-list of real makes and brands, and CI checks every file and
commit again.

**Why.** Real catalogue data is licensed, and publishing it, or the brands and numbers in
it, is not allowed. A fictional world also gives what real data cannot: a ground truth.
Every planted error is known, so the measurements can be exact.

**How realistic it is.** The mix of number formats, how numbers are written in a cell and
how long chains get were measured privately from the owner's own business data, as
aggregate figures only, and set the generator. No real record entered the repository.
The error rates, attributes and fitment are invented, and the owner's eight stories of how
cross-references go wrong in practice were planted in the held-out worlds.

**What that means for the results.** In this world, parts are interchangeable exactly when
type, side and sizes match, so agreeing attributes are close to proof. Real catalogues are
messier, so the validator would likely do worse on real data, and the stories show how.
The figures measure the method, not any real catalogue. Details:
[docs/DATA.md](docs/DATA.md).

## Run it yourself

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run partsdb heldout                       # builds the five held-out worlds and reruns H1 and H2
uv run partsdb lookup 006-4756 --seed 201    # the worked example, from the command line
```

`make check` (or `powershell -File make.ps1 check` on Windows) runs everything CI runs:
lint, tests, the scans and the check that every figure in the documents traces to a
results file. None of it needs an API key or the network.

Only two commands need an API key, in `PARTSDB_ANTHROPIC_KEY`: `partsdb extraction`, which
reruns the paid extraction measurement, and `partsdb preflight`, one small call to check the
key. Every paid call is logged in [docs/COSTS.md](docs/COSTS.md).

## How this was built

**Claude Code** wrote all of the code, tests, CI and documents, ran every measurement and
proposed each decision with the alternatives, working one phase at a time from a written
brief.

**The owner** of this repository:

- wrote the brief, the hypotheses and the rules, including fictional data only;
- made the key design decisions: the brand plus number identity, using private aggregate
  figures to set the generator, and not building a second validator after the held-out
  run;
- reviewed the calibration figures before they were committed;
- wrote the eight held-out stories of how cross-references go wrong, after the validator
  was frozen;
- marked 35 links blind, without seeing the validator's verdict;
- approved and merged each phase.

Every decision, with what was considered instead, is in
[docs/DECISIONS.md](docs/DECISIONS.md).

## Limits, and what real data would need

- **One kind of evidence.** The validator checks numbers, part types, sides and two sizes.
  It does not look at build dates, trims, body styles or the vehicles each part fits, which
  is what would catch the wrong links it accepts.
- **Links judged one at a time.** It cannot learn that a supplier always names sides the
  other way or measures differently, which is what loses most right links.
- **Tidy text.** Supplier notes come from five templates, so extraction is close to
  perfect here. Real notes are far more varied.
- **The owner's marks did not test wrong links.** All 35 marked links turned out to be
  right ones, so the marks measure caution, not catching errors.

A version on real data would need:

- catalogue data licensed for the purpose, and the right to show it;
- fit-deciding attributes defined per part type, each with its tolerance, with matches
  against the OEM part weighted above matches against other aftermarket parts;
- per-supplier conventions learned and translated, rather than rejected;
- vehicle-level checks before fitment is passed on, and replacements stored one way;
- a review queue, so that a person decides the links the rules cannot. See
  [docs/PLAYBOOK.md](docs/PLAYBOOK.md) for how a parts seller would run one.

## Licence

[MIT](LICENSE). The data is fictional and generated by code in this repository.
