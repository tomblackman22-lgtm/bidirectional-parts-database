"""Command line entry point: `partsdb <command>`."""

from __future__ import annotations

import argparse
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
    args = ap.parse_args(argv)
    commands = {"preflight": cmd_preflight, "costs": cmd_costs, "generate": cmd_generate}
    return commands[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
