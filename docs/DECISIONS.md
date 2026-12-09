# Decisions

Each entry gives the decision, the reason and what was considered instead. Newest last.

## Phase 0: data source

**Real data calibrates the generator privately; everything published is fictional (owner's
decision, 9 Dec 2026, option B below).** The brief said fictional only, with nothing from
the owner's past work. On 9 Dec the owner said the build should draw on data the owner's own
business holds. The owner chose option B, which changes brief section D in one respect.
Real data from the owner's own business may be read on the owner's machine, solely to
measure aggregate figures that set the fictional generator. Everything else in section D
stands:
- no real make, brand, part number, vehicle or fitment in the repo;
- no data from any employer;
- no real catalogue standard imitated.

The method is in [DATA.md](DATA.md) (Calibration). The options considered:
   - **A. Fictional only, as briefed.** No real data anywhere. The cleanest repo to make
     public, but the error rates are invented.
   - **B. Real data used privately to set the generator. Chosen.** Real catalogues are read
     on the owner's machine only, to measure things like the mix of number formats, how
     often cross-references are wrong, and how long chains get. Only those aggregate figures
     enter the repo, and they set the fictional generator. The published data stays
     fictional, but its error mix is grounded in reality.
   - **C. Anonymised real records in the repo.** Real cross-references with names and
     numbers replaced. The most realistic, but the hardest to make safe. Number formats and
     chain shapes can identify real brands, and supplier catalogue content may be licensed
     to the business rather than owned by it. It also conflicts with the block-list and the
     "fictional data" notice the brief requires on every page.

## Phase 0: setup

**Part-number identity (owner's decision, 9 Dec 2026).** Every number is normalised:
upper-cased, with hyphens, full stops, spaces and other characters that are not letters or
digits removed. The raw form is kept beside it. A part's identity is brand plus
normalised number, so one number used by two brands gives two parts. Proposed with it: a
`|` separator in the key, so that two different brand and number pairs cannot produce the
same key. See [ARCHITECTURE.md](ARCHITECTURE.md) (Part identity). Considered: number-only identity. Rejected,
because different brands reuse numbers. The extra number-only baseline run
measures what that rejection is worth.

**Database: SQLite.** It ships with Python, its recursive queries walk chains, and the
data is small. Considered: DuckDB, which is faster for analysis, but that speed does not
matter at about ten thousand parts, and it would add a dependency.

**Real names kept out with a hashed block-list.** The brief bans real vehicle makes and
parts brands anywhere in the repo, so the list that enforces this cannot be committed in
plain text. It is committed as SHA-256 hashes of lower-cased names, or of their Title and
UPPER forms for names that are also ordinary words (so the common word passes and the
brand does not). The hashes do not hide the names, since anyone can hash a guess. They
only keep the words themselves out of the files. The plain list lives in a git-ignored
local file. Every run of one to three words in every file version and commit message is
checked. A known false positive can be allowed per file in `.real-names-allow`.
Considered: holding the list in a repository secret, as the personal strings are. Rejected,
because then a fresh clone could not run the check.

**Commit identity.** All commits use the owner's GitHub no-reply address, set in the
repo's local git config. Merges are made locally and pushed, not with GitHub's merge
button. CI checks the author and committer address of every commit. On an earlier project,
merges made on the website were recorded under a personal address. On 9 Dec 2026 the owner
confirmed that both GitHub settings are on: "Keep my email addresses private" and "Block
command line pushes that expose my email". The first commit and the test merge on the
Phase 0 branch both show the no-reply address.

**Personal-data scan without writing the personal data down.** The owner's personal email
address and employer names are held in a GitHub Actions secret, `PII_PATTERNS`, and
locally in a git-ignored file. The scan never prints what it matched for those strings, and
CI fails if the secret is missing. Built-in checks cover email addresses outside an
allow-list, Windows user paths and UK postcode patterns, over the full history. Considered:
hashes, as for real names. Rejected here because a short private string can be recovered
from its hash by guessing, and these strings, unlike brand names, are private.

**Secret scan.** Gitleaks 8.30.1, downloaded as the release binary in CI and run over the
full history. Actions are pinned to commit SHAs.

**Line endings.** `.gitattributes` forces LF for all text, including CSV, so generated
files hash the same on Windows and Linux. This makes the "same seed gives identical data"
test meaningful on both.

**API key.** The code reads `ANTHROPIC_API_KEY`, then `PARTSDB_ANTHROPIC_KEY`. The Claude
desktop app removes `ANTHROPIC_API_KEY` from the shells it starts, so a project-specific
name keeps the key in the environment without a key file on disk.

**Model.** `claude-opus-5-5`, set in `config.yaml` and checked against Anthropic's model
documentation on 2026-12-09: $4 per million input tokens and $20 per million output. It
is used only for supplier text the rules cannot parse, which should be a small share of a
few thousand claims. A cheaper model (Claude Haiku 5.5) could do the same job, so
switching is the owner's call once Phase 2 shows the volume. Server-side refusal fallbacks
will be added with the extractor in Phase 2. Parsing part-number text is very unlikely to
trigger a refusal, and the cost ledger must price the fallback model correctly first.

**Costs traced to a ledger.** Every paid call appends a line to `runs/ledger.jsonl` before
the caller sees the reply. `docs/COSTS.md` is generated from the ledger, and CI fails if
the two disagree. `preflight` refuses to run once the ledger reaches the cap.

**Resumable paid runs.** Each finished item is appended to a JSONL file as soon as it
completes, and recorded items are skipped on restart, so nothing paid for is lost or paid
for twice.

**Figures in documents trace to files.** A figure is followed by a source tag such as
`<!-- src: results/x.json#h2.removed_mean pct -->`. CI checks that the value matches the
file at the precision shown. Untagged percentages and money amounts fail the build, except
in this file, `docs/IDEAS.md` and the generated `docs/COSTS.md`.

**Reused setup.** The CI checks, cost ledger, preflight and resumable-run code come from
the owner's previous portfolio project, where they were proven. They were adapted rather
than rewritten, and a check for real names was added.

**Plan approved (owner, 9 Dec 2026).** The owner approved the Phase 0 plan as written,
including:
- the `BRAND|NUMBER` identity key;
- the planted errors;
- the evidence a link needs before it is validated;
- the extra "number-only key" baseline run added to the planned runs.

Any later change to the plan is recorded here before it is made.

## Phase 1: calibration

**Decision (9 December 2026, owner):** commit `calibration/measured.json` as measured.

The owner reviewed the aggregate figures before they were committed. Eight generator settings now come from the measurement; the rest stay assumed, because the source files do not record which cross-references are wrong.

Known limits, accepted as they are:
- The double-space separator (about 10% of multi-number cells) may be padding inside a cell rather than a real separator.
- The make-name prefix rate is probably counted too high, because any leading word of three or more letters is counted as a prefix.
- With the measured settings, few parts are four or more hops from an OEM number. The chain-length analysis for H1 will therefore combine three hops and four or more into one group.

## Phase 3: extraction for loading

**Decision (9 December 2026):** the database loads claims extracted by the rules only. A row the rules cannot read (about 2.4% of rows) is left out and counted in the database (`catalogue_row.extracted = 0`).

- **Option A:** rules plus the model on all five development seeds. This costs about £4.50 now, and about the same again for the held-out seeds in Phase 4, which would take total spend past the £10 cap.
- **Option B (chosen):** rules only. This costs nothing. Phase 2 found that the rules read no row wrongly, so leaving rows out loses some claims but adds no errors.

## Phase 3: support rule (change to the planned validator rules)

**Decision (9 December 2026), made before run 04:** a link can also count as supported when one supplier makes it and its confidence is at least a set level (`single_supplier_min_confidence`).

**Why:** in runs 02 and 03, most of the right fitments the validator lost came from links stated by one supplier with one attribute missing. Across the development seeds there were 6,688 such right links and 42 wrong ones. The plan's rule ("two independent suppliers, or every attribute known and agreeing") left all of them unvalidated.

**Limits:** the level is tuned on the development seeds only, one value per run, and frozen at `validator-v1`. The held-out seeds then test it.

## Phase 4: no second validator

**Decision (9 December 2026, owner):** no `validator-v2`. The project continues with `validator-v1` as tested on the held-out seeds.

After the trial marks, the owner pointed out that attributes should do more of the work. The attributes that decide fit vary by part type. More matching attributes should mean more confidence. A match against the OEM part is worth more than a match against another aftermarket part, because the OEM part is the most accurate source. These ideas are recorded in [IDEAS.md](IDEAS.md) and are not built. Building them would need new development runs and fresh held-out seeds.

## Phase 5: how H3 is measured (recorded before the held-out run)

**Problem.** Taken literally, "the round trip through the OEM part returns the starting part" cannot fail inside one lookup. The lookup goes from a part to the OEM parts it reaches and back to every part that reaches that OEM part, over the same links. So any part reached on the way out is found again on the way back. The test `test_both_directions_agree` checks this; it is a property of correct code, not a finding.

**Decision.** The round trip goes through the part's **true** OEM part, as a buyer would make it: they start from the OEM number on their car and expect to find the part, then start from the part and expect to reach that OEM number. For each listed aftermarket or performance part whose true equivalence group contains an OEM part:

- **Round trip passes** if the lookup from the part reaches at least one OEM part in its true group, and the lookup from that OEM part returns the part.
- **Strict round trip** also requires that the part reaches no OEM part outside its true group.

Both are reported over validated links (`validator-v1`) and over all claims as stated (the baseline), as the mean and range over the five held-out seeds. The literal round trip is also reported, to show that it is 100%. Parts whose true group has no OEM part are counted and left out. The validator code and settings must match the tag, as in Phase 4.

## Phase 6: the demo site

- **Data:** held-out seed 201, with `validator-v1`'s decisions. It is the data the results describe, and it includes the owner's stories and the one conflict. It is about 0.7 MB of embedded script, small enough for a phone.
- **No fetching:** the data is a script file, not JSON fetched at run time. Browsers refuse to fetch local files when a page is opened from the file system, and the brief requires that it works that way.
- **One lookup, two languages:** the page's lookup is JavaScript, so it is a second copy of `lookup.py`. A test runs it under Node on 300 parts and requires the same answers as the Python lookup.
- **Checking it offline:** the browser pane in the development app does not run scripts on local files, so `scripts/check_site_offline.py` opens each page in headless Chrome with the network blocked. CI runs it too. The phone layout was checked at 375 pixels wide, served locally, with no horizontal overflow.
- **Hosting:** GitHub Pages serves `docs/` (`.nojekyll` stops it reprocessing the pages). Pages needs the repository to be public, so the demo link is set up at publication (Phase 8).

## Phase 7: documentation

- **The plan is folded into the documents.** The Phase 0 plan (`docs/PLAN.md`) is removed.
  Its design moved to [ARCHITECTURE.md](ARCHITECTURE.md) and its calibration method to
  [DATA.md](DATA.md), each describing what was built where it differs from the plan (for
  example, copy detection compares whole rows). The original stays in the git history.
- **The README explains the idea before the results** (owner, 9 December 2026). The
  owner's aim for the repository is to explain how a bidirectional parts database works. So
  the README's "How it works" adds a worked example from held-out world 201 after the
  brief's diagram and five lines: one chain looked up forward and in reverse, and what a
  rejected link does.
- **Real listings offered, not used** (owner, 9 December 2026). The owner offered real
  marketplace listings as extra data. They were declined under the fictional-data rule,
  and the owner agreed. Patterns from them, in invented form, are in [IDEAS.md](IDEAS.md).
- **The screenshot is in `docs/images/`**, not `docs/assets/`, because the site's tests read
  every asset as text.
- **Four frozen files still name `PLAN.md`.** The opening comments of `validator.py`,
  `fitment.py`, `database.py` and `identity.py` point to plan sections. Those files must
  match the `validator-v1` tag byte for byte, so the comments are left as they are. Section 1
  is now [ARCHITECTURE.md](ARCHITECTURE.md) (Part identity), section 2 its Data model and
  section 5 its Validator. The plan itself can be read at the tag:
  `git show validator-v1:docs/PLAN.md`.
- **Real-name block-list approved** (owner, 9 December 2026), with additions: eight more
  makes, twelve more parts brands, and the names of catalogue standards and marketplaces
  that the brief rules out, so that none is mentioned by accident. One proposed addition, a
  two-letter brand, was dropped: it matched a group inside an invented part number in the
  extraction logs, and any two-letter name would keep doing so. The list now has 300 hashes
  and the full history passes.
