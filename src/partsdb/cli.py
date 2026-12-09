"""Command line entry point: `partsdb <command>`."""

from __future__ import annotations

import argparse
import json
import os
import sys

from partsdb.config import load_config


def cmd_preflight(_: argparse.Namespace) -> int:
    from partsdb import llm
    from partsdb.costs import spent_gbp, write_costs_doc

    cfg = load_config()
    present = [v for v in llm.KEY_VARIABLES if os.environ.get(v)]
    if not present:
        print(f"FAIL: no API key. Set one of: {', '.join(llm.KEY_VARIABLES)}.")
        return 1
    cap = cfg["budget"]["cap_gbp"]
    if spent_gbp() >= cap:
        print(f"FAIL: ledger total has reached the £{cap:.2f} cap. Ask before spending more.")
        return 1
    reply = llm.call(
        "preflight",
        system="You are a connectivity check.",
        user="Reply with the single word OK.",
        effort="low",
        max_tokens=1000,
    )
    gbp = reply.usage.usd * cfg["usd_to_gbp"]
    total = write_costs_doc()
    ok = reply.stop_reason == "end_turn" and "OK" in reply.text.upper()
    print(f"{'OK' if ok else 'FAIL'}: preflight call returned {reply.text.strip()!r}")
    print(f"  key variable: {present[0]}")
    print(f"  model requested: {cfg['models']['extract']}; served by: {reply.served_by}")
    print(f"  tokens: {reply.usage.input_tokens} in, {reply.usage.output_tokens} out")
    print(f"  cost: £{gbp:.5f} (${reply.usage.usd:.5f}); ledger total £{total:.4f} of £{cap:.2f}")
    return 0 if ok else 1


def cmd_costs(_: argparse.Namespace) -> int:
    from partsdb.costs import write_costs_doc

    total = write_costs_doc()
    print(f"Wrote docs/COSTS.md. Total spend £{total:.4f}.")
    return 0


def cmd_generate(args: argparse.Namespace) -> int:
    from pathlib import Path

    from partsdb.config import repo_path
    from partsdb.world.generate import generate, summary, write

    seeds = args.seed or load_config()["seeds"]["development"]
    summaries = {}
    for seed in seeds:
        out = Path(args.out) / str(seed) if args.out else repo_path(f"out/{seed}")
        w = generate(seed)
        write(w, out)
        print(
            f"seed {seed}: {len(w.oem)} OEM parts, {len(w.parts)} other parts, "
            f"{len(w.claims)} claims ({sum(not c.correct for c in w.claims)} wrong) -> {out}"
        )
        summaries[str(seed)] = summary(w)
    if not args.seed and not args.out:
        import json

        path = repo_path("results/world_summary.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        doc = {"fictional": True, "settings_source": w.params.source, "seeds": summaries}
        text = json.dumps(doc, indent=2, sort_keys=True) + "\n"
        path.write_bytes(text.encode("utf-8"))
        print(f"Wrote {path.relative_to(repo_path('.')).as_posix()}")
    return 0


def cmd_extraction(args: argparse.Namespace) -> int:
    from partsdb.evaluate import run_extraction

    result = run_extraction(runs=args.runs, trial=args.trial)
    if not args.trial:
        print("Wrote results/extraction/summary.json and results/extraction/wrong.csv")
        print(json.dumps(result["labelled_sample"]["random"], indent=2))
        print(json.dumps(result["cost"], indent=2))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    from partsdb.evaluate import run_fitment

    r = run_fitment(args.mode, args.change)
    s = r["summary"]
    print(f"Wrote {r['path']}")
    for key in ("wrong_share", "coverage", "wrong_removed", "right_kept"):
        print(f"{key}: mean {s[key]['mean']} (range {s[key]['min']} to {s[key]['max']})")
    print("wrong share by chain length:", json.dumps(s["wrong_share_by_chain_length"]))
    return 0


def cmd_heldout(args: argparse.Namespace) -> int:
    from partsdb.evaluate import run_heldout, story_breakdown

    r = run_heldout()
    story_breakdown()
    print("Wrote results/heldout/")
    print(json.dumps({k: r[k] for k in ("validator", "verdict")}, indent=2))
    print(json.dumps(r["summary"], indent=2))
    print(json.dumps(r["stories"], indent=2))
    print(
        json.dumps(
            {k: r[k] for k in ("wrong_links_accepted_by_type", "right_links_rejected_by_reason")},
            indent=2,
        )
    )
    return 0


def cmd_marking(args: argparse.Namespace) -> int:
    from partsdb.marking import write_pages

    for path in write_pages(stages=tuple(args.stage or ("trial", "main"))):
        print(f"Wrote {path}")
    return 0


def cmd_marks(args: argparse.Namespace) -> int:
    from partsdb.evaluate import compare_marks

    r = compare_marks(args.stage)
    print(f"Wrote results/heldout/marks_{args.stage}.json")
    print(json.dumps({k: v for k, v in r.items() if k not in ("rows", "validator")}, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
    ap = argparse.ArgumentParser(prog="partsdb", description="Bidirectional Parts Database")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("preflight", help="one minimal paid model call to check the key and model")
    sub.add_parser("costs", help="regenerate docs/COSTS.md from the cost ledger")
    gen = sub.add_parser("generate", help="write the fictional world for one or more seeds")
    gen.add_argument("--seed", type=int, action="append", help="default: the development seeds")
    gen.add_argument("--out", help="parent folder (default: out/)")
    ext = sub.add_parser("extraction", help="Phase 2: measure extraction (paid model calls)")
    ext.add_argument("--runs", type=int, default=3, help="model runs over the sample")
    ext.add_argument("--trial", type=int, default=0, help="only N hard rows, once")
    run = sub.add_parser("run", help="Phase 3: one logged fitment run over the development seeds")
    run.add_argument("mode", choices=["baseline", "baseline-number-only", "validator"])
    run.add_argument("--change", required=True, help="the one change this run makes")
    sub.add_parser("heldout", help="Phase 4: held-out run of the baseline and validator-v1")
    mk = sub.add_parser("marking", help="Phase 4: write the blind marking pages (after `heldout`)")
    mk.add_argument("--stage", action="append", choices=["trial", "main"])
    marks = sub.add_parser("marks", help="Phase 4: compare the owner's marks with the truth")
    marks.add_argument("stage", choices=["trial", "main"])
    args = ap.parse_args(argv)
    commands = {
        "marks": cmd_marks,
        "marking": cmd_marking,
        "heldout": cmd_heldout,
        "run": cmd_run,
        "preflight": cmd_preflight,
        "costs": cmd_costs,
        "generate": cmd_generate,
        "extraction": cmd_extraction,
    }
    return commands[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
