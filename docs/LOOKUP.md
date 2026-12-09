# Lookup in both directions (Phase 5)

**All data is fictional.**

## What the lookup does

`partsdb lookup <number> [--brand <brand>] [--seed <seed>]` takes any part number as typed.
Separators and case do not matter. Without a brand it shows every brand that uses the
number. The code is in `src/partsdb/lookup.py`.

- **From an OEM number out:** the vehicles the OEM part fits, and every aftermarket or
  performance part that traces to it, each with the trail of links that leads there.
- **From any other number back:** the OEM parts it traces to, each with its trail, the
  vehicles those fit (with the OEM part each vehicle comes from), and the equivalent parts
  of other brands.
- **Only validated links pass fitment on** (`validator-v1`, unchanged since its tag).
  Unvalidated and rejected links are listed with their reason and pass on nothing.
- **Conflicts:** a part whose validated links reach OEM parts of different part types, or
  of opposite sides, is shown as in conflict, with both trails. Nothing is resolved
  silently.

The lookup reads only the database and the validator's decisions, never the ground truth.
Nine tests in `tests/test_lookup.py` check it against a small world worked out by hand,
in both directions. They cover a two-hop chain, a rejected link, a part that reaches two
OEM parts, both kinds of conflict, a number shared by two brands, and that the lookup's
fitment matches the fitment derived in Phase 3.

The one conflict on the held-out seeds, as the lookup shows it:

```text
Thiodrael 61 908 92 (aftermarket): Track rod end
  Direction: from the part back to the OEM parts it traces to
  Traces to OEM TOBIOS|08434120811 in 1 hop(s): THIODRAEL|6190892 > TOBIOS|08434120811
  Traces to OEM TOBIOS|11427662154 in 1 hop(s): THIODRAEL|6190892 > TOBIOS|11427662154
  Fits 2 vehicle(s):
    Tobios Kriork 2016-2026, engine TB98  (via TOBIOS|08434120811)
    Tobios Kriork 2016-2026, engine TB97  (via TOBIOS|08434120811)
  Equivalent parts: 1
    THIODRAEL|8998245 (aftermarket): THIODRAEL|8998245 > TOBIOS|11427662154
  CONFLICT between TOBIOS|08434120811 and TOBIOS|11427662154: side: R against L
    THIODRAEL|6190892 > TOBIOS|08434120811
    THIODRAEL|6190892 > TOBIOS|11427662154
```

## H3: round trip through the OEM part

How it is measured was recorded before the run, in [DECISIONS.md](DECISIONS.md) (Phase 5).
In short: the round trip passes for a part if its lookup reaches an OEM part from its true
equivalence group, and that OEM part's lookup returns it. That is what a buyer starting
from the OEM number on their car would need. The strict round trip also requires that the
part reaches no OEM part outside its group. The literal round trip (any OEM part reached
returns the part) cannot fail in a correct lookup, and is shown to prove that. It covers
25603 listed parts over five held-out seeds; every one has an OEM part in its group.

| Links used | Round trip | Strict round trip | Literal |
|---|---|---|---|
| Validated links | 57.3%<!-- src: results/lookup/summary.json#summary.validated.round_trip.mean pct --> (52.9%<!-- src: results/lookup/summary.json#summary.validated.round_trip.min pct --> to 61.8%<!-- src: results/lookup/summary.json#summary.validated.round_trip.max pct -->) | 54.8%<!-- src: results/lookup/summary.json#summary.validated.strict_round_trip.mean pct --> (51.0%<!-- src: results/lookup/summary.json#summary.validated.strict_round_trip.min pct --> to 57.9%<!-- src: results/lookup/summary.json#summary.validated.strict_round_trip.max pct -->) | 100.0%<!-- src: results/lookup/summary.json#summary.validated.literal_round_trip.mean pct --> |
| All claims as stated | 87.0%<!-- src: results/lookup/summary.json#summary.all_claims.round_trip.mean pct --> (82.7%<!-- src: results/lookup/summary.json#summary.all_claims.round_trip.min pct --> to 90.5%<!-- src: results/lookup/summary.json#summary.all_claims.round_trip.max pct -->) | 69.6%<!-- src: results/lookup/summary.json#summary.all_claims.strict_round_trip.mean pct --> (62.8%<!-- src: results/lookup/summary.json#summary.all_claims.strict_round_trip.min pct --> to 72.9%<!-- src: results/lookup/summary.json#summary.all_claims.strict_round_trip.max pct -->) | 100.0%<!-- src: results/lookup/summary.json#summary.all_claims.literal_round_trip.mean pct --> |

Target: at least 99%<!-- src: config.yaml#hypotheses.h3.round_trip_min pct -->.

**Verdict on H3: not met**, in either form, on any seed.

**Why.** With validated links, almost every failure is a part that reaches no OEM part at
all: 10836 parts, against 136 that reach only the
wrong ones. Even trusting every claim, 2590 parts reach no OEM part: their
links cite numbers found in no catalogue, or sit in rows the rules could not read. The
other 8246 lose every link to the validator.
This is H2's right-kept miss (Phase 4) seen part by part: once a part's only good link is
rejected, a buyer starting from the OEM number cannot find it. Trusting every claim finds
more parts but sends 676 to only the wrong OEM parts, and many more to
wrong ones as well as right ones, so its strict round trip falls well below its plain one.

**Conflicts.** Over validated links, the lookup found 1 conflict in five
seeds, listed in `results/lookup/conflicts.csv`. Trusting every claim, a mean of
343.6 parts per seed would be in conflict. The
validator rejects a link whose part type or side disagrees with the listed part's own, so
two validated links can conflict only when the listed part's side is not known, as in the
example above. That is safe, but the same checks are part of why so many parts reach
nothing.

## How the run was done

`partsdb roundtrip` (or `make roundtrip`) refuses to run if the validator differs from its
tag, and records that it did not. It was run three times:

1. The first run gave the H3 figures above.
2. The second added the failure breakdown.
3. The third added the count of conflicts over all claims.

The measure itself did not change, the run is deterministic, and the H3 figures were
identical each time.
