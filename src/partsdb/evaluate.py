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
