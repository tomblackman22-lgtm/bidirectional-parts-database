"""The evaluation: the only module that reads the ground truth.

Phase 2 measures extraction. For each catalogue row, the truth lists every reference the
generator wrote into the cell (brand and number as written, whether right or wrong). An
extraction is correct when it finds exactly those references, compared by brand plus
normalised number.
"""

from __future__ import annotations

import csv
import json
import random
import statistics
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from partsdb.config import load_config, repo_path
from partsdb.extract import Extraction, World, by_model, by_rules
from partsdb.identity import normalise, part_key
from partsdb.resumable import ResumableRun
from partsdb.world.generate import TRUTH_DIR, WORLD_DIR

RANDOM_ROWS = 400  # representative stratum of the labelled sample
HARD_ROWS = 100  # rows the rules cannot read, added so the model has enough to do
SAMPLE_SEED = 7


def load_rows(seed_dir: Path) -> list[dict]:
    """Every catalogue row, with its supplier, from `world/`."""
    with open(seed_dir / WORLD_DIR / "suppliers.csv", encoding="utf-8", newline="") as f:
        names = {normalise(r["supplier"]): r["supplier"] for r in csv.DictReader(f)}
    rows = []
    for path in sorted((seed_dir / WORLD_DIR / "catalogues").glob("*.csv")):
        with open(path, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                rows.append(
                    {
                        "supplier": names[normalise(path.stem)],
                        "row_id": r["row_id"],
                        "cell": r["cross_reference"],
                    }  # fmt: skip
                )
    return rows


def load_labels(seed_dir: Path) -> dict[tuple[str, str], list[str]]:
    """For each row, the keys of the references actually written, in order."""
    labels: dict[tuple[str, str], list[tuple[int, str]]] = {}
    with open(seed_dir / TRUTH_DIR / "claims.csv", encoding="utf-8", newline="") as f:
        for c in csv.DictReader(f):
            key = part_key(c["written_brand"], c["written_number"])
            labels.setdefault((c["supplier"], c["row_id"]), []).append((int(c["ref_index"]), key))
    return {k: [key for _, key in sorted(v)] for k, v in labels.items()}


def keys_of(e: Extraction) -> list[str]:
    return [part_key(r.brand, r.number) for r in e.refs]


def score(expected: list[str], e: Extraction) -> tuple[int, str]:
    """References found correctly, and the reason the row is wrong ("" if right)."""
    got = keys_of(e)
    exp_c, got_c = Counter(expected), Counter(got)
    matched = sum((exp_c & got_c).values())
    if exp_c == got_c:
        return matched, ""
    if e.problem:
        return matched, e.problem
    missing, extra = list((exp_c - got_c).elements()), list((got_c - exp_c).elements())
    reasons = []
    for m in missing:
        brand, number = m.split("|")
        same_brand = next((x for x in extra if x.split("|")[0] == brand), None)
        same_number = next((x for x in extra if x.split("|")[1] == number), None)
        if same_number:
            reasons.append(f"wrong brand: {m} read as {same_number}")
            extra.remove(same_number)
        elif same_brand:
            reasons.append(f"number misread: {m} read as {same_brand}")
            extra.remove(same_brand)
        else:
            reasons.append(f"missed {m}")
    reasons += [f"extra {x}" for x in extra]
    return matched, "; ".join(reasons)


def seed_dir(seed: int) -> Path:
    return repo_path(f"out/{seed}")


def rules_only(seeds: list[int]) -> tuple[dict, list[dict]]:
    """The rules over every row of each seed. Deterministic, so run once per seed."""
    per_seed, wrong = {}, []
    for seed in seeds:
        d = seed_dir(seed)
        world, labels = World(d / WORLD_DIR), load_labels(d)
        n_claims = matched = n_rows = rows_right = to_model = 0
        for row in load_rows(d):
            expected = labels.get((row["supplier"], row["row_id"]), [])
            e = by_rules(row["cell"], world)
            m, reason = score(expected, e)
            n_rows += 1
            n_claims += len(expected)
            matched += m
            to_model += bool(e.problem)
            rows_right += not reason
            if reason and not e.problem:  # silent mistakes: the rules read it wrongly
                wrong.append({"seed": seed, "run": "rules", **row, "method": "rules",
                              "expected": " ".join(expected), "got": " ".join(keys_of(e)),
                              "reason": reason})  # fmt: skip
        per_seed[str(seed)] = {
            "rows": n_rows,
            "claims": n_claims,
            "claims_correct_share": round(matched / n_claims, 4),
            "rows_correct_share": round(rows_right / n_rows, 4),
            "rows_sent_to_model_share": round(to_model / n_rows, 4),
            "rows_sent_to_model_per_claim": round(to_model / n_claims, 5),
        }
    return per_seed, wrong


def sample(seed: int) -> list[dict]:
    """The labelled sample: random rows, plus rows the rules cannot read."""
    d = seed_dir(seed)
    world, rows = World(d / WORLD_DIR), load_rows(d)
    rng = random.Random(SAMPLE_SEED)
    picked = rng.sample(range(len(rows)), RANDOM_ROWS)
    chosen = set(picked)
    hard = [
        i for i in range(len(rows)) if i not in chosen and by_rules(rows[i]["cell"], world).problem
    ]
    hard = rng.sample(hard, min(HARD_ROWS, len(hard)))
    return [{**rows[i], "stratum": "random"} for i in picked] + [
        {**rows[i], "stratum": "hard"} for i in hard
    ]


def with_model(seed: int, run: str, rows: list[dict], call=None, workers: int = 4) -> list[dict]:
    """Rules, then the model for rows the rules cannot read. Model replies are kept in
    runs/extraction/<run>.jsonl so a stopped run resumes without paying twice."""
    d = seed_dir(seed)
    world = World(d / WORLD_DIR)
    store = ResumableRun(repo_path(f"runs/extraction/{run}.jsonl"))
    results = {}
    todo = []
    for row in rows:
        rid = f"{row['supplier']}/{row['row_id']}"
        e = by_rules(row["cell"], world)
        if e.problem:
            todo.append((rid, row))
        results[rid] = e

    def ask(item):
        rid, row = item
        e = by_model(row["cell"], world, run, call)
        return rid, {"refs": [[r.brand, r.number] for r in e.refs], "problem": e.problem,
                     "usd": e.usd, "reply": e.raw_reply}  # fmt: skip

    pending = [t for t in todo if not store.done(t[0])]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for rid, rec in pool.map(ask, pending):
            store.record(rid, rec)
    from partsdb.extract import Ref

    for rid, _ in todo:
        rec = store.results[rid]
        results[rid] = Extraction([Ref(b, n) for b, n in rec["refs"]], "model",
                                  problem=rec["problem"], usd=rec["usd"])  # fmt: skip
    out = []
    for row in rows:
        rid = f"{row['supplier']}/{row['row_id']}"
        out.append({**row, "extraction": results[rid]})
    return out


def summarise_run(seed: int, run: str, scored: list[dict]) -> tuple[dict, list[dict]]:
    labels = load_labels(seed_dir(seed))
    summary, wrong = {}, []
    for stratum in ("random", "hard"):
        rows = [r for r in scored if r["stratum"] == stratum]
        if not rows:
            continue
        claims = rules_matched = all_matched = sent = 0
        usd = 0.0
        for r in rows:
            expected = labels.get((r["supplier"], r["row_id"]), [])
            e = r["extraction"]
            claims += len(expected)
            m, reason = score(expected, e)
            all_matched += m
            if e.method == "rules":
                rules_matched += m
            else:
                sent += 1
                usd += e.usd
            if reason:
                wrong.append({"seed": seed, "run": run, "supplier": r["supplier"],
                              "row_id": r["row_id"], "cell": r["cell"], "method": e.method,
                              "expected": " ".join(expected), "got": " ".join(keys_of(e)),
                              "reason": reason})  # fmt: skip
        summary[stratum] = {
            "rows": len(rows),
            "claims": claims,
            "rules_only_claims_correct_share": round(rules_matched / claims, 4),
            "rules_plus_model_claims_correct_share": round(all_matched / claims, 4),
            "rows_sent_to_model": sent,
            "rows_sent_to_model_share": round(sent / len(rows), 4),
            "model_usd": round(usd, 6),
        }
    return summary, wrong


def spread(values: list[float]) -> dict:
    return {"mean": round(statistics.mean(values), 4), "min": round(min(values), 4),
            "max": round(max(values), 4)}  # fmt: skip


def run_extraction(runs: int = 3, trial: int = 0, call=None, out_dir: Path | None = None) -> dict:
    """Phase 2 in one command. With trial=N, only N hard rows go to the model, once."""
    cfg = load_config()
    seeds = cfg["seeds"]["development"]
    out_dir = out_dir or repo_path("results/extraction")
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = sample(seeds[0])
    if trial:
        rows = [r for r in rows if r["stratum"] == "hard"][:trial]
        scored = with_model(seeds[0], "extract-trial", rows, call)
        _, wrong = summarise_run(
            seeds[0], "extract-trial", [{**r, "stratum": "hard"} for r in scored]
        )
        for r in scored:
            print(repr(r["cell"]), "->", keys_of(r["extraction"]), r["extraction"].problem)
        print(f"{len(rows) - len(wrong)} of {len(rows)} right")
        return {"trial": len(rows), "wrong": wrong}

    rules, rules_wrong = rules_only(seeds)
    run_summaries, model_wrong = {}, []
    for i in range(1, runs + 1):
        name = f"extract-run{i}"
        s, w = summarise_run(seeds[0], name, with_model(seeds[0], name, rows, call))
        run_summaries[name] = s
        model_wrong += w

    def over_runs(stratum: str, key: str) -> dict:
        return spread([s[stratum][key] for s in run_summaries.values()])

    sent_rows = sum(s[st]["rows_sent_to_model"] for s in run_summaries.values() for st in s)
    usd = sum(s[st]["model_usd"] for s in run_summaries.values() for st in s)
    usd_per_call = usd / sent_rows if sent_rows else 0.0
    per_claim = statistics.mean(v["rows_sent_to_model_per_claim"] for v in rules.values())
    gbp_per_1000 = usd_per_call * per_claim * 1000 * cfg["usd_to_gbp"]
    result = {
        "fictional": True,
        "model": cfg["models"]["extract"],
        "rules_only_all_rows": {
            "seeds": rules,
            "claims_correct_share": spread([v["claims_correct_share"] for v in rules.values()]),
            "rows_sent_to_model_share": spread(
                [v["rows_sent_to_model_share"] for v in rules.values()]
            ),
        },
        "labelled_sample": {
            "seed": seeds[0],
            "random_rows": RANDOM_ROWS,
            "hard_rows": HARD_ROWS,
            "runs": run_summaries,
            "random": {
                "rules_only_claims_correct_share": over_runs(
                    "random", "rules_only_claims_correct_share"
                ),
                "rules_plus_model_claims_correct_share": over_runs(
                    "random", "rules_plus_model_claims_correct_share"
                ),
                "rows_sent_to_model_share": over_runs("random", "rows_sent_to_model_share"),
            },
            "hard": {
                "rules_plus_model_claims_correct_share": over_runs(
                    "hard", "rules_plus_model_claims_correct_share"
                ),
            },
        },
        "cost": {
            "model_calls": sent_rows,
            "model_usd_total": round(usd, 4),
            "usd_per_model_call": round(usd_per_call, 5),
            "gbp_per_1000_claims": round(gbp_per_1000, 4),
            "method": "mean cost per model call x rows sent to the model per claim "
            "(rules over all rows of the development seeds) x 1,000",
        },
        "wrong_extractions": {"rules_silent": len(rules_wrong), "sample_runs": len(model_wrong)},
    }
    (out_dir / "summary.json").write_bytes(
        (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    fields = ["seed", "run", "supplier", "row_id", "method", "cell", "expected", "got", "reason"]
    with open(out_dir / "wrong.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rules_wrong + model_wrong)
    return result


# ---------------------------------------------------------------- Phase 3: fitment


def true_fitment(seed: int, fit: dict[str, set[int]]) -> dict[str, set[int]]:
    """The vehicles each part truly fits: the OEM-level fitment of every OEM part in its
    equivalence group."""
    groups: dict[str, str] = {}
    members: dict[str, list[str]] = {}
    with open(seed_dir(seed) / TRUTH_DIR / "part_groups.csv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            groups[r["part_key"]] = r["group"]
            members.setdefault(r["group"], []).append(r["part_key"])
    by_group = {g: set().union(*(fit.get(k, set()) for k in ks)) for g, ks in members.items()}
    return {k: by_group[g] for k, g in groups.items()}


def bucket(hops: int) -> str:
    return str(hops) if hops < 3 else "3+"


def measure(derived: dict[str, dict[int, int]], truth: dict[str, set[int]]) -> dict:
    pairs = wrong = 0
    true_total = sum(len(truth.get(p, ())) for p in derived)
    by_len: dict[str, list[int]] = {b: [0, 0] for b in ("1", "2", "3+")}
    wrong_pairs, right_pairs = set(), set()
    for part, vehicles in derived.items():
        true = truth.get(part, set())
        for v, hops in vehicles.items():
            pairs += 1
            bad = v not in true
            wrong += bad
            by_len[bucket(hops)][0] += 1
            by_len[bucket(hops)][1] += bad
            (wrong_pairs if bad else right_pairs).add((part, v))
    return {
        "pairs": pairs,
        "wrong_pairs": wrong,
        "right_pairs": pairs - wrong,
        "true_pairs": true_total,
        "wrong_share": round(wrong / pairs, 4) if pairs else 0.0,
        "coverage": round((pairs - wrong) / true_total, 4) if true_total else 0.0,
        "by_chain_length": {
            b: {"pairs": n, "wrong": w, "wrong_share": round(w / n, 4) if n else None}
            for b, (n, w) in by_len.items()
        },
        "_wrong": wrong_pairs,
        "_right": right_pairs,
    }


def _git_commit() -> str:
    import subprocess

    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                             text=True, cwd=repo_path("."), check=True)  # fmt: skip
        status = ["git", "status", "--porcelain", "--", "src", "config.yaml"]
        dirty = subprocess.run(status, capture_output=True, text=True, cwd=repo_path(".")).stdout
        return out.stdout.strip() + ("+uncommitted" if dirty.strip() else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def run_fitment(mode: str, change: str, seeds: list[int] | None = None,
                out_dir: Path | None = None) -> dict:  # fmt: skip
    """One logged run: build each seed's database, derive fitment and measure it.

    mode: baseline | baseline-number-only | validator
    """
    from partsdb.database import build, connect
    from partsdb.fitment import baseline, derive, listed_parts, oem_fitment
    from partsdb.validator import Settings, decide, save, validated_edges

    cfg = load_config()
    seeds = seeds or cfg["seeds"]["development"]
    settings = Settings.from_config(cfg)
    per_seed = {}
    for seed in seeds:
        con = connect(build(seed_dir(seed)))
        fit = oem_fitment(con)
        truth = true_fitment(seed, fit)
        base = measure(baseline(con), truth)
        if mode == "baseline":
            m = base
        elif mode == "baseline-number-only":
            m = measure(baseline(con, "number"), truth)
        elif mode == "validator":
            decisions = decide(con, settings)
            save(con, "current", decisions)
            m = measure(derive(validated_edges(decisions), fit, listed_parts(con)), truth)
            statuses = Counter(d.status for d in decisions.values())
            m["links"] = dict(sorted(statuses.items()))
        else:
            raise ValueError(mode)
        con.close()
        m["wrong_removed"] = round(1 - len(m["_wrong"] & base["_wrong"]) / len(base["_wrong"]), 4)
        m["right_kept"] = round(len(m["_right"] & base["_right"]) / len(base["_right"]), 4)
        per_seed[str(seed)] = {k: v for k, v in m.items() if not k.startswith("_")}

    def over(key: str) -> dict:
        return spread([v[key] for v in per_seed.values()])

    def over_len(b: str) -> dict:
        vals = [v["by_chain_length"][b]["wrong_share"] for v in per_seed.values()]
        return (
            spread([x for x in vals if x is not None]) if any(x is not None for x in vals) else {}
        )

    p1 = statistics.mean(v["by_chain_length"]["1"]["wrong_share"] for v in per_seed.values())
    result = {
        "fictional": True,
        "mode": mode,
        "change": change,
        "commit": _git_commit(),
        "settings": settings.__dict__ if mode == "validator" else None,
        "seeds": per_seed,
        "summary": {
            "wrong_share": over("wrong_share"),
            "coverage": over("coverage"),
            "wrong_removed": over("wrong_removed"),
            "right_kept": over("right_kept"),
            "wrong_share_by_chain_length": {b: over_len(b) for b in ("1", "2", "3+")},
            # What simple compounding of the one-hop error rate would predict.
            "compounding_prediction": {
                "2": round(1 - (1 - p1) ** 2, 4),
                "3+": round(1 - (1 - p1) ** 3, 4),
            },
        },
    }
    out_dir = out_dir or repo_path("results/validator/runs")
    out_dir.mkdir(parents=True, exist_ok=True)
    n = len(list(out_dir.glob("*.json")))
    slug = "".join(c if c.isalnum() else "-" for c in change.lower()).strip("-")[:50]
    path = out_dir / f"{n:02d}-{mode}-{slug}.json"
    path.write_bytes((json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    result["path"] = path.as_posix()
    return result


# ---------------------------------------------------------------- Phase 4: held-out run

FROZEN = [
    "src/partsdb/validator.py",
    "src/partsdb/fitment.py",
    "src/partsdb/database.py",
    "src/partsdb/extract.py",
    "src/partsdb/identity.py",
]


def validator_unchanged(tag: str = "validator-v1") -> dict:
    """Whether the validator's code and settings are exactly as at the tag."""
    import subprocess

    import yaml

    root = repo_path(".")
    code = subprocess.run(["git", "diff", "--quiet", tag, "--", *FROZEN], cwd=root).returncode == 0
    then = subprocess.run(["git", "show", f"{tag}:config.yaml"], capture_output=True, text=True,
                          cwd=root, check=True).stdout  # fmt: skip
    settings = yaml.safe_load(then).get("validator") == load_config().get("validator")
    return {"tag": tag, "code_unchanged": code, "settings_unchanged": settings}


def _story_of(c: dict) -> str:
    return c["error_type"] if c["error_type"].startswith("story") else c["looks_wrong"]


def run_heldout(out_dir: Path | None = None) -> dict:
    """Phase 4 in one command: build the held-out worlds with the owner's stories, run the
    baseline and validator-v1 once on each, and write the results."""
    from partsdb.database import build, connect
    from partsdb.fitment import baseline, derive, listed_parts, oem_fitment
    from partsdb.validator import Settings, decide, validated_edges
    from partsdb.world.generate import generate, write
    from partsdb.world.heldout import RIGHT_STORIES, WRONG_STORIES, apply_stories

    frozen = validator_unchanged()
    if not (frozen["code_unchanged"] and frozen["settings_unchanged"]):
        raise SystemExit(f"The validator has changed since the tag: {frozen}")
    cfg = load_config()
    settings = Settings.from_config(cfg)
    out_dir = out_dir or repo_path("results/heldout")
    out_dir.mkdir(parents=True, exist_ok=True)
    per_seed, accepted_wrong, rejected_right = {}, [], []
    story_status: dict[str, Counter] = {}
    story_names = {f"story{k}": f"{k}. {v}" for k, v in WRONG_STORIES.items()}
    looks_names = {v: f"{k}. {v}" for k, v in RIGHT_STORIES.items()}
    looks_names["one-way replacement"] = "3. one-way replacement (right direction)"
    for seed in cfg["seeds"]["heldout"]:
        d = seed_dir(seed)
        write(apply_stories(generate(seed), seed), d)
        con = connect(build(d))
        fit = oem_fitment(con)
        truth = true_fitment(seed, fit)
        base = measure(baseline(con), truth)
        decisions = decide(con, settings)
        val = measure(derive(validated_edges(decisions), fit, listed_parts(con)), truth)
        con.close()
        entry = {}
        for name, m in (("baseline", base), ("validator", val)):
            entry[name] = {k: v for k, v in m.items() if not k.startswith("_")}
        entry["validator"]["wrong_removed"] = round(
            1 - len(val["_wrong"] & base["_wrong"]) / len(base["_wrong"]), 4)  # fmt: skip
        entry["validator"]["right_kept"] = round(
            len(val["_right"] & base["_right"]) / len(base["_right"]), 4)  # fmt: skip
        per_seed[str(seed)] = entry
        # Link level: every claimed link, with its truth and the validator's decision.
        links: dict[tuple[str, str], dict] = {}
        with open(d / TRUTH_DIR / "claims.csv", encoding="utf-8", newline="") as f:
            for c in csv.DictReader(f):
                key = (c["from_key"], part_key(c["written_brand"], c["written_number"]))
                prev = links.get(key)
                if prev is None or c["correct"] == "0":
                    links[key] = c
        for key, c in sorted(links.items()):
            dec = decisions.get(key)
            status = dec.status if dec else "not loaded"
            story = _story_of(c)
            label = story_names.get(story) or looks_names.get(story)
            if label:
                story_status.setdefault(label, Counter())[status] += 1
            row = {"seed": seed, "from_key": key[0], "to_key": key[1], "status": status,
                   "error_type": c["error_type"], "looks_wrong": c["looks_wrong"],
                   "evidence": json.dumps(dec.evidence, sort_keys=True) if dec else ""}  # fmt: skip
            if c["correct"] == "0" and status == "validated":
                accepted_wrong.append(row)
            elif c["correct"] == "1" and status == "rejected":
                rejected_right.append(row)

    def over(name: str, key: str) -> dict:
        return spread([v[name][key] for v in per_seed.values()])

    def over_len(name: str, b: str) -> dict:
        vals = [v[name]["by_chain_length"][b]["wrong_share"] for v in per_seed.values()]
        vals = [x for x in vals if x is not None]
        return spread(vals) if vals else {}

    h2 = cfg["hypotheses"]["h2"]
    p1 = statistics.mean(v["baseline"]["by_chain_length"]["1"]["wrong_share"]
                         for v in per_seed.values())  # fmt: skip
    removed, kept = over("validator", "wrong_removed"), over("validator", "right_kept")
    result = {
        "fictional": True,
        "validator": frozen,
        "seeds": per_seed,
        "summary": {
            "baseline_wrong_share": over("baseline", "wrong_share"),
            "validator_wrong_share": over("validator", "wrong_share"),
            "wrong_removed": removed,
            "right_kept": kept,
            "baseline_coverage": over("baseline", "coverage"),
            "validator_coverage": over("validator", "coverage"),
            "baseline_wrong_share_by_chain_length": {
                b: over_len("baseline", b) for b in ("1", "2", "3+")
            },
            "compounding_prediction": {
                "2": round(1 - (1 - p1) ** 2, 4),
                "3+": round(1 - (1 - p1) ** 3, 4),
            },  # fmt: skip
        },
        "verdict": {
            "h2_wrong_removed_met": removed["mean"] >= h2["wrong_removed_min"],
            "h2_right_kept_met": kept["mean"] >= h2["correct_kept_min"],
            "h2_met_on_every_seed": removed["min"] >= h2["wrong_removed_min"]
            and kept["min"] >= h2["correct_kept_min"],
        },
        "stories": {k: dict(sorted(v.items())) for k, v in sorted(story_status.items())},
        "wrong_links_accepted": len(accepted_wrong),
        "right_links_rejected": len(rejected_right),
        "right_links_rejected_by_reason": dict(
            sorted(
                Counter(json.loads(r["evidence"]).get("failed", "") for r in rejected_right).items()
            )
        ),  # fmt: skip
        "wrong_links_accepted_by_type": dict(
            sorted(Counter(r["error_type"] for r in accepted_wrong).items())
        ),  # fmt: skip
    }
    (out_dir / "summary.json").write_bytes(
        (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8"))  # fmt: skip
    fields = ["seed", "from_key", "to_key", "status", "error_type", "looks_wrong", "evidence"]
    for name, rows in (("wrong_links_accepted", accepted_wrong),
                       ("right_links_rejected", rejected_right)):  # fmt: skip
        with open(out_dir / f"{name}.csv", "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    return result


def story_breakdown(out_dir: Path | None = None) -> dict:
    """How often the validator accepted each wrong-link story, split by whether the row
    sat with the story 7 or story 8 supplier. Uses only the held-out run's output files and
    the truth; the validator is not run again."""
    from partsdb.world.heldout import MEASURE_SUPPLIER, SIDE_CONVENTION_SUPPLIER

    out_dir = out_dir or repo_path("results/heldout")
    accepted = set()
    with open(out_dir / "wrong_links_accepted.csv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            accepted.add((int(r["seed"]), r["from_key"], r["to_key"]))
    counts: dict[str, dict[str, list[int]]] = {}
    for seed in load_config()["seeds"]["heldout"]:
        d = seed_dir(seed)
        with open(d / WORLD_DIR / "suppliers.csv", encoding="utf-8", newline="") as f:
            names = [r["supplier"] for r in csv.DictReader(f)]
        odd = {names[SIDE_CONVENTION_SUPPLIER]: "side convention supplier",
               names[MEASURE_SUPPLIER]: "measured differently supplier"}  # fmt: skip
        with open(d / TRUTH_DIR / "claims.csv", encoding="utf-8", newline="") as f:
            for c in csv.DictReader(f):
                if not c["error_type"].startswith("story"):
                    continue
                where = odd.get(c["supplier"], "other suppliers")
                key = (seed, c["from_key"], part_key(c["written_brand"], c["written_number"]))
                cell = counts.setdefault(c["error_type"], {}).setdefault(where, [0, 0])
                cell[0] += 1
                cell[1] += key in accepted
    result = {
        story: {
            where: {"links": n, "accepted": a, "accepted_share": round(a / n, 4)}
            for where, (n, a) in sorted(by.items())
        }
        for story, by in sorted(counts.items())
    }
    ordinary = [result[s]["other suppliers"] for s in ("story1", "story2", "story3", "story5")]
    links, acc = sum(v["links"] for v in ordinary), sum(v["accepted"] for v in ordinary)
    result["stories_1_2_3_5_other_suppliers"] = {
        "links": links,
        "accepted": acc,
        "accepted_share": round(acc / links, 4),
    }
    (out_dir / "story_breakdown.json").write_bytes(
        (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    return result


def compare_marks(stage: str, out_dir: Path | None = None) -> dict:
    """The owner's blind marks set beside validator-v1's decisions and the truth.

    The validator's decisions are recomputed with the frozen code and settings; they are
    the same decisions as in the held-out run.
    """
    from partsdb.database import connect
    from partsdb.validator import Settings, decide

    frozen = validator_unchanged()
    if not (frozen["code_unchanged"] and frozen["settings_unchanged"]):
        raise SystemExit(f"The validator has changed since the tag: {frozen}")
    marks_path = repo_path(f"eval/marking/owner_marks_{stage}.json")
    marks = json.loads(marks_path.read_text(encoding="utf-8"))["marks"]
    settings = Settings.from_config(load_config())
    decisions: dict[int, dict] = {}
    truth: dict[int, dict] = {}
    rows = []
    for m in marks:
        seed = m["seed"]
        if seed not in decisions:
            con = connect(seed_dir(seed) / "parts.sqlite")
            decisions[seed] = decide(con, settings)
            con.close()
            truth[seed] = {}
            with open(seed_dir(seed) / TRUTH_DIR / "claims.csv", encoding="utf-8", newline="") as f:
                for c in csv.DictReader(f):
                    key = (c["from_key"], part_key(c["written_brand"], c["written_number"]))
                    prev = truth[seed].get(key)
                    if prev is None or c["correct"] == "0":
                        truth[seed][key] = c
        key = (m["from_key"], m["to_key"])
        d, c = decisions[seed][key], truth[seed][key]
        rows.append({
            "id": m["id"], "owner_trusts": m["trustworthy"], "owner_note": m["note"],
            "validator": d.status, "validator_reason": d.evidence.get("failed", ""),
            "right": c["correct"] == "1", "planted_error": c["error_type"],
            "looks_wrong": c["looks_wrong"],
        })  # fmt: skip

    def agree(a, b) -> float:
        return round(sum(a(r) == b(r) for r in rows) / len(rows), 4)

    def owner(r):
        return r["owner_trusts"]

    def validator(r):
        return r["validator"] == "validated"

    def right(r):
        return r["right"]

    result = {
        "fictional": True,
        "stage": stage,
        "links": len(rows),
        "right_links": sum(r["right"] for r in rows),
        "owner_trusted": sum(r["owner_trusts"] for r in rows),
        "validator_validated": sum(validator(r) for r in rows),
        "owner_agrees_with_truth": agree(owner, right),
        "validator_agrees_with_truth": agree(validator, right),
        "owner_agrees_with_validator": agree(owner, validator),
        "validator": frozen,
        "rows": rows,
    }
    out_dir = out_dir or repo_path("results/heldout")
    (out_dir / f"marks_{stage}.json").write_bytes(
        (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    return result


def run_roundtrip(out_dir: Path | None = None) -> dict:
    """H3 on the held-out seeds (DECISIONS.md, Phase 5), plus every conflict the lookup
    shows over validated links."""
    from partsdb.database import connect
    from partsdb.fitment import all_claims, listed_parts
    from partsdb.lookup import build_index, conflicts, traced_by, traced_oem
    from partsdb.validator import Decision, Settings, decide

    frozen = validator_unchanged()
    if not (frozen["code_unchanged"] and frozen["settings_unchanged"]):
        raise SystemExit(f"The validator has changed since the tag: {frozen}")
    cfg = load_config()
    settings = Settings.from_config(cfg)
    out_dir = out_dir or repo_path("results/lookup")
    out_dir.mkdir(parents=True, exist_ok=True)
    per_seed: dict[str, dict] = {}
    conflict_rows = []
    for seed in cfg["seeds"]["heldout"]:
        con = connect(seed_dir(seed) / "parts.sqlite")
        group, oem_in = {}, {}
        with open(
            seed_dir(seed) / TRUTH_DIR / "part_groups.csv", encoding="utf-8", newline=""
        ) as f:
            for r in csv.DictReader(f):
                group[r["part_key"]] = r["group"]
                if r["kind"] == "oem":
                    oem_in.setdefault(r["group"], set()).add(r["part_key"])
        validated = decide(con, settings)
        trusted = {(a, b): Decision("validated", 100) for a, bs in all_claims(con).items()
                   for b in bs}  # fmt: skip
        parts = listed_parts(con)
        judged = [p for p in parts if oem_in.get(group.get(p))]
        seed_result = {"listed_parts": len(parts), "no_true_oem_part": len(parts) - len(judged)}
        for form, decisions in (("validated", validated), ("all_claims", trusted)):
            index = build_index(con, decisions)
            literal = passes = strict = 0
            fails = {"reaches no OEM part": 0, "reaches only OEM parts outside its group": 0}
            for p in judged:
                reached = traced_oem(index, p)
                literal += all(p in traced_by(index, o) for o in reached)
                true = oem_in[group[p]]
                ok = any(o in true and p in traced_by(index, o) for o in reached)
                passes += ok
                strict += ok and set(reached) <= true
                if not ok:
                    fails["reaches no OEM part" if not reached
                          else "reaches only OEM parts outside its group"] += 1  # fmt: skip
            n = len(judged)
            seed_result[form] = {"round_trip": round(passes / n, 4),
                                 "strict_round_trip": round(strict / n, 4),
                                 "literal_round_trip": round(literal / n, 4),
                                 "failures": fails}  # fmt: skip
            if form == "validated":
                in_conflict = 0
                for p in parts:
                    found = conflicts(index, traced_oem(index, p))
                    in_conflict += bool(found)
                    for c in found:
                        conflict_rows.append({
                            "seed": seed, "part": p, "oem_a": c["oem"][0], "oem_b": c["oem"][1],
                            "why": "; ".join(c["why"]),
                            "trail_a": " > ".join(c["trails"][0]),
                            "trail_b": " > ".join(c["trails"][1]),
                            "same_true_group": group.get(c["oem"][0]) == group.get(c["oem"][1]),
                        })  # fmt: skip
                seed_result["parts_in_conflict"] = in_conflict
            else:
                seed_result["parts_in_conflict_all_claims"] = sum(
                    bool(conflicts(index, traced_oem(index, p))) for p in parts
                )
        seed_result["judged_parts"] = len(judged)
        per_seed[str(seed)] = seed_result
        con.close()
    summary = {}
    for form in ("validated", "all_claims"):
        summary[form] = {
            m: spread([per_seed[s][form][m] for s in per_seed])
            for m in ("round_trip", "strict_round_trip", "literal_round_trip")
        }
    target = cfg["hypotheses"]["h3"]["round_trip_min"]
    result = {
        "fictional": True,
        "definition": "docs/DECISIONS.md, Phase 5: how H3 is measured",
        "seeds": cfg["seeds"]["heldout"],
        "validator": frozen,
        "commit": _git_commit(),
        "target": target,
        "summary": summary,
        "verdict": {
            "h3_met_validated": summary["validated"]["round_trip"]["mean"] >= target,
            "h3_met_on_every_seed_validated": all(
                per_seed[s]["validated"]["round_trip"] >= target for s in per_seed
            ),
            "h3_met_all_claims": summary["all_claims"]["round_trip"]["mean"] >= target,
        },
        "conflicts": len(conflict_rows),
        "parts_in_conflict": spread([per_seed[s]["parts_in_conflict"] for s in per_seed]),
        "parts_in_conflict_all_claims": spread(
            [per_seed[s]["parts_in_conflict_all_claims"] for s in per_seed]
        ),
        "per_seed": per_seed,
    }
    (out_dir / "summary.json").write_bytes(
        (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    with open(out_dir / "conflicts.csv", "w", encoding="utf-8", newline="") as f:
        fields = ["seed", "part", "oem_a", "oem_b", "why", "trail_a", "trail_b",
                  "same_true_group"]  # fmt: skip
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(conflict_rows)
    return result
