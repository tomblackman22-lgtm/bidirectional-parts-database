# Playbook: running this as a parts seller

**All data is fictional.**

How a parts seller would use a bidirectional database like this one day to day. The
repository builds the database, the validator and the lookup. It does not build the review
screens, user accounts or withdrawal records described here: those are what a real
version would add. Where this playbook relies on a result, it links to it.

## The idea in one paragraph

Fitment is known for OEM parts only. Every other part gets its fitment by following
cross-references back to an OEM part, and a link passes fitment on only if it is validated.
Because aftermarket-level fitment is worked out at lookup time rather than stored, changing
one link's status changes every part that traces through it, at once, in both directions.

## Roles

| Role | Does |
|---|---|
| **Data owner** | Sets the confidence level and validator settings, approves any change to them, and owns the withdrawal log. |
| **Part-type reviewer** | Someone who knows the part type (brakes, suspension, steering). Reviews conflicts and the unvalidated queue for that type. |
| **Supplier manager** | Takes on new suppliers and raises patterns of errors with them. |

## Taking on a new supplier's cross-references

1. **Load into a test copy, not the live database.** Extract the catalogue: rules first,
   the model only for cells the rules cannot read. Keep the raw text beside every claim.
2. **Check the rows nobody could read.** Rows the rules and model cannot parse are left
   out and counted, never guessed. If more than a few percent of rows are unreadable, ask
   the supplier for a cleaner file before going further.
3. **Check for copies.** If most of the new catalogue's rows match another supplier's word
   for word, the two count as one source: the newcomer adds no support, and copies any
   mistakes the other made.
4. **Run the validator** and read the summary by reason: validated, unvalidated, and
   rejected by *unknown number*, *check character*, *part type*, *side* and *size*.
5. **Look for one reason dominating.** This is the lesson of the held-out run
   ([HELDOUT.md](HELDOUT.md)). If a supplier's sides disagree on nearly every sided part,
   or its sizes differ from everyone else's by a steady amount, the supplier is not wrong
   hundreds of times. It has a convention: sides seen from the front of the car, or sizes
   measured with packaging. Rejecting those links lost most of the right fitment in the
   test. Agree the convention with the supplier, translate it on load, and run again.
6. **Read a sample by hand**, say 30 links, including some it validated. A wrong link that
   matches on every attribute checked (a refreshed model, an unrecorded option, another
   body style) will look right to the validator. A reviewer who knows the range may spot
   it.
7. **Go live** once the reasons look ordinary. Check the conflict queue the next day.

## Who reviews conflicts

A part is **in conflict** when its trusted links reach OEM parts that cannot both be right:
different part types, or opposite sides. The lookup shows both trails and never picks one.

- Conflicts go to the **part-type reviewer** for that type.
- The reviewer reads both trails. Usually one link was stated by a single supplier, or the
  listed part's own side is unknown; in the test, that was the only way two trusted links
  could conflict ([LOOKUP.md](LOOKUP.md)).
- The reviewer **withdraws** the wrong link (below), or records why both stand: some parts
  really do fit either side. The decision, the reviewer and the reason are logged.
- Until it is reviewed, a part in conflict should be shown with a warning and not
  advertised as fitting either set of vehicles.

The **unvalidated queue** (links that broke no rule but have too little support) goes to
the same reviewer. A link moves up on its own when a second independent supplier makes the
same claim or the missing attribute is supplied. A reviewer should not trust it by hand
without the evidence that would make the validator trust it.

## Where the confidence level is set

In `config.yaml`, under `validator:`. The setting that matters most is
`single_supplier_min_confidence`: the confidence a link stated by one supplier needs before
it passes fitment on. It is 70 in `validator-v1`. The others are the size tolerance, the
share of identical rows that marks a copy, and the number of independent suppliers that
counts as support.

- **Only the data owner changes it**, one setting at a time.
- **Every change is tested before it goes live**, on data with known answers: a held-back
  set of links that reviewers have already settled. Record what the change did to wrong
  fitment removed and right fitment kept. The development runs in
  [VALIDATOR.md](VALIDATOR.md) show the trade-off: lowering the level keeps more right
  fitment and lets more wrong fitment through.
- **The setting is versioned**, like `validator-v1`, so any lookup can be traced to the
  rules it was made under.
- A real version would set the level **per part type**: stricter for braking and steering
  than for trim ([IDEAS.md](IDEAS.md)).

## When a link is withdrawn

A link is withdrawn, not deleted: the claim stays on record with its status, who withdrew
it, when and why. Withdraw a link when:

- **the supplier corrects or drops it** in a new catalogue;
- **a customer return says the part did not fit** a vehicle it was sold for. Trace the
  vehicle back to the link that supplied it: the lookup shows which OEM part each vehicle
  came through, and the trail to it;
- **a reviewer settles a conflict** against it;
- **new evidence contradicts it**, such as a corrected size or side from the maker;
- **an OEM part is found to fit fewer vehicles** than its maker first said. Correct the
  OEM-level fitment; the links do not need to change.

Because fitment is worked out at lookup time, a withdrawal takes effect immediately. Before
withdrawing, run the **reverse lookup** on the cited part to see every part that traces
through the link. Those parts may lose all their fitment. If one of them has no other
route to an OEM part, it will drop out of searches by vehicle: check whether another
supplier can confirm it before it does.

## What to watch

- **Coverage, not only accuracy.** In the test, the validator cut wrong fitment by
  87.2%<!-- src: results/heldout/summary.json#summary.wrong_removed.mean pct --> but kept
  only 65.5%<!-- src: results/heldout/summary.json#summary.right_kept.mean pct -->
  of right fitment ([EVALUATION.md](EVALUATION.md)). A seller who watches only returns will
  not see the parts that quietly stopped appearing in searches.
- **Long chains.** Trusting every link, nearly half of fitment reached in three or more hops
  was wrong. Prefer suppliers that cite OEM numbers directly, and ask the others to.
- **One supplier, one reason.** A spike in one rejection reason from one supplier is a
  convention to agree, not a pile of errors.
