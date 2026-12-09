"""The demo site (Phase 6): a static page for GitHub Pages, built into `docs/`.

`partsdb site` writes:

- `docs/index.html`: search any part number and see the trail to the OEM part and out to
  equivalent parts, with the reason each link is trusted or not;
- `docs/results.html`: the evaluation results, including the chart of wrong fitments by
  chain length;
- `docs/assets/`: the style sheet, the lookup script, and the embedded fictional data.

Everything is local: no fonts, scripts or images are fetched, so the pages open from the
file system with the network off. Every figure on the results page carries the same source
tag as the documents, so `scripts/check_numbers.py` checks it against the results files.
The data is held-out seed 201, with `validator-v1`'s decisions.
"""

from __future__ import annotations

import json
import shutil
from decimal import ROUND_HALF_UP, Decimal
from importlib import resources
from pathlib import Path
from urllib.parse import quote

from partsdb.config import load_config, repo_path
from partsdb.database import connect
from partsdb.lookup import build_index, lookup
from partsdb.validator import Settings, decide

SEED = 201
KIND = {"oem": "o", "aftermarket": "a", "performance": "p"}
STATUS = {"validated": "v", "unvalidated": "u", "rejected": "r"}
NOTICE = (
    '<p class="notice" role="note"><strong>All data on this site is fictional.</strong> '
    "Every make, model, brand and part number is invented. None is a real product. "
    "This is a demonstration built on a small generated sample, not a parts catalogue: "
    "do not use it to choose a part for a vehicle.</p>"
)


def site_data(con, decisions) -> dict:
    types: list[str] = []
    parts, index = [], {}
    for r in con.execute(
        "SELECT p.part_key, b.name, p.number_raw, b.kind, p.part_type, p.side, p.dim_a, "
        "p.dim_b FROM part p JOIN brand b USING(brand_id) ORDER BY p.part_key"
    ):
        if r[4] not in types:
            types.append(r[4])
        index[r[0]] = len(parts)
        parts.append([r[0], r[1], r[2], KIND[r[3]], types.index(r[4]), r[5] or "", r[6], r[7]])
    vehicles, vindex, vehicle_ids = [], {}, []
    for r in con.execute(
        "SELECT v.vehicle_id, mk.name, m.name, m.year_from, m.year_to, v.engine_code "
        "FROM vehicle v JOIN model m USING(model_id) JOIN make mk USING(make_id) "
        "ORDER BY v.vehicle_id"
    ):
        vindex[r[0]] = len(vehicles)
        vehicle_ids.append(r[0])
        vehicles.append([r[1], r[2], f"{r[3]}-{r[4]}", r[5]])
    fits: dict[int, list[int]] = {}
    for key, vid in con.execute("SELECT part_key, vehicle_id FROM oem_fitment ORDER BY 1, 2"):
        fits.setdefault(index[key], []).append(vindex[vid])
    links = []
    for (a, b), d in sorted(decisions.items()):
        if a == b or a not in index or b not in index:
            continue
        links.append([index[a], index[b], STATUS[d.status], d.confidence,
                      d.evidence.get("failed", ""), d.evidence.get("independent_suppliers", 0)])  # fmt: skip
    return {"fictional": True, "seed": SEED, "types": types, "parts": parts,
            "vehicles": vehicles, "vehicle_ids": vehicle_ids, "fits": {str(k): v for k, v in fits.items()},
            "links": links}  # fmt: skip


def expected_answers(index, data: dict, sample: int = 300) -> list[dict]:
    """What lookup.py returns for a spread of parts, so a test can hold app.js to it."""
    keys = [p[0] for p in data["parts"]]
    step = max(1, len(keys) // sample)
    out = []
    for key in keys[::step]:
        r = lookup(index, key)
        out.append({
            "key": key,
            "vehicles": sorted(v["vehicle_id"] for v in r["vehicles"]),
            "traced_oem": sorted(t["key"] for t in r.get("traced_oem", [])),
            "equivalents": sorted(e["key"] for e in r["equivalents"]),
            "conflicts": len(r["conflicts"]),
        })  # fmt: skip
    return out


# ---- Results page --------------------------------------------------------------------------


def _get(doc: dict, key: str):
    v = doc
    for k in key.split("."):
        v = v[k]
    return v


class Figures:
    """Formats figures from results files with their source tags."""

    def __init__(self):
        self.files: dict[str, dict] = {}

    def doc(self, path: str) -> dict:
        if path not in self.files:
            self.files[path] = json.loads(repo_path(path).read_text(encoding="utf-8"))
        return self.files[path]

    def value(self, path: str, key: str):
        return _get(self.doc(path), key)

    def pct(self, path: str, key: str, decimals: int = 1) -> str:
        q = (Decimal(str(self.value(path, key))) * 100).quantize(
            Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP
        )
        return f"{q}%<!-- src: {path}#{key} pct -->"

    def rng(self, path: str, key: str) -> str:
        return (f"{self.pct(path, key + '.mean')} "
                f"<span class=\"range\">(range {self.pct(path, key + '.min')} to "
                f"{self.pct(path, key + '.max')})</span>")  # fmt: skip


HELD = "results/heldout/summary.json"
LOOK = "results/lookup/summary.json"
EXTR = "results/extraction/summary.json"
MARKS = "results/heldout/marks_main.json"


def chain_chart(f: Figures) -> str:
    """Bars: wrong share by chain length with every claim trusted (held-out mean, with the
    range over seeds as a whisker), and the share simple compounding would predict as an
    outlined bar beside it. Labels carry the values, so nothing depends on colour."""
    groups = [("1", "One link"), ("2", "Two links"), ("3+", "Three or more")]
    w, h, left, top, bottom = 420, 300, 36, 40, 44
    plot_h = h - top - bottom
    vmax = 0.6

    def y(v: float) -> float:
        return top + plot_h * (1 - v / vmax)

    svg = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-labelledby="chart-title chart-desc" class="chart">',
           '<title id="chart-title">Wrong fitments by chain length, every claim trusted</title>',
           '<desc id="chart-desc">Bars for the measured wrong share at one, two, and three or more '
           "links, with the range over five held-out seeds; outlined bars for what compounding "
           "the one-link rate would predict. The table below gives every value.</desc>"]  # fmt: skip
    for t in (0, 0.2, 0.4, 0.6):
        svg.append(f'<line x1="{left}" x2="{w - 8}" y1="{y(t):.1f}" y2="{y(t):.1f}" class="grid"/>')
        svg.append(f'<text x="{left - 6}" y="{y(t) + 5:.1f}" class="tick" '
                   f'text-anchor="end">{int(t * 100)}</text>')  # fmt: skip
    slot = (w - left - 8) / len(groups)
    bar = 40
    for n, (key, label) in enumerate(groups):
        cx = left + slot * n + slot / 2
        base = f"baseline_wrong_share_by_chain_length.{key}"
        mean = f.value(HELD, f"summary.{base}.mean")
        lo, hi = f.value(HELD, f"summary.{base}.min"), f.value(HELD, f"summary.{base}.max")
        x = cx - bar - 6 if key != "1" else cx - bar / 2
        svg.append(f'<rect x="{x:.1f}" y="{y(mean):.1f}" width="{bar}" height="{y(0) - y(mean):.1f}" '
                   f'rx="4" class="bar"><title>{label}: measured</title></rect>')  # fmt: skip
        svg.append(f'<line x1="{x + bar / 2:.1f}" x2="{x + bar / 2:.1f}" y1="{y(hi):.1f}" '
                   f'y2="{y(lo):.1f}" class="whisker"/>')  # fmt: skip
        svg.append(f'<text x="{x + bar / 2:.1f}" y="{y(hi) - 6:.1f}" class="value" text-anchor="middle">'
                   f"{f.pct(HELD, f'summary.{base}.mean')}</text>")  # fmt: skip
        if key != "1":
            pred = f.value(HELD, f"summary.compounding_prediction.{key}")
            px = cx + 6
            svg.append(f'<rect x="{px:.1f}" y="{y(pred):.1f}" width="{bar}" '
                       f'height="{y(0) - y(pred):.1f}" rx="4" class="predicted">'
                       f"<title>{label}: compounding predicts</title></rect>")  # fmt: skip
            svg.append(f'<text x="{px + bar / 2:.1f}" y="{y(pred) - 6:.1f}" class="value" '
                       f'text-anchor="middle">{f.pct(HELD, f"summary.compounding_prediction.{key}")}</text>')  # fmt: skip
        svg.append(
            f'<text x="{cx:.1f}" y="{h - bottom + 20}" class="label" text-anchor="middle">{label}</text>'
        )
    svg.append(f'<line x1="{left}" x2="{w - 8}" y1="{y(0):.1f}" y2="{y(0):.1f}" class="axis"/>')
    svg.append(f'<text x="0" y="{top - 22}" class="tick">Wrong share, per cent</text>')
    svg.append("</svg>")
    return "\n".join(svg)


def results_page(f: Figures) -> str:
    h2 = "summary"
    rows = []
    for key, label in (("1", "One link"), ("2", "Two links"), ("3+", "Three or more")):
        base = f"summary.baseline_wrong_share_by_chain_length.{key}"
        pred = (f.pct(HELD, f"summary.compounding_prediction.{key}") if key != "1"
                else "the measured rate")  # fmt: skip
        rows.append(
            f'<tr><th scope="row">{label}</th><td>{f.rng(HELD, base)}</td><td>{pred}</td></tr>'
        )
    return f"""<!DOCTYPE html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Results: bidirectional parts database (fictional data)</title>
<link rel="stylesheet" href="assets/site.css">
</head>
<body>
<header>
<nav aria-label="Pages"><a href="index.html">Lookup</a> <a href="results.html" aria-current="page">Results</a></nav>
{NOTICE}
<h1>Can fitment be passed safely along a chain of part-number links?</h1>
</header>
<main>
<p>Results on five held-out seeds of the fictional catalogue, which the validator never saw
while it was being built. Each figure is the mean over the five seeds, with the range.</p>

<section aria-labelledby="h1-h">
<h2 id="h1-h">H1: errors rise with chain length <span class="verdict">Supported</span></h2>
<p>With every supplier claim trusted, the share of derived fitments that are wrong rises with
the number of links between a part and the OEM part. It rises faster than compounding the
one-link error rate would predict.</p>
<figure>
{chain_chart(f)}
<figcaption>
<span class="key"><span class="swatch bar-swatch" aria-hidden="true"></span> Filled bar: measured
(line: range over seeds)</span>
<span class="key"><span class="swatch predicted-swatch" aria-hidden="true"></span> Outlined bar:
what compounding the one-link rate predicts</span>
</figcaption>
</figure>
<div class="scroll"><table>
<caption>Wrong share of derived fitments, every claim trusted</caption>
<thead><tr><th scope="col">Chain length</th><th scope="col">Measured</th><th scope="col">Compounding predicts</th></tr></thead>
<tbody>{"".join(rows)}</tbody>
</table></div>
</section>

<section aria-labelledby="h2-h">
<h2 id="h2-h">H2: the validator removes at least 80%<!-- src: config.yaml#hypotheses.h2.wrong_removed_min pct --> of wrong fitments and keeps at least 90%<!-- src: config.yaml#hypotheses.h2.correct_kept_min pct --> of right ones <span class="verdict">Not met</span></h2>
<ul>
<li>Wrong fitments removed: {f.rng(HELD, f"{h2}.wrong_removed")}. <span aria-hidden="true">✓</span> Target met.</li>
<li>Right fitments kept: {f.rng(HELD, f"{h2}.right_kept")}. <span aria-hidden="true">✗</span> Target missed on every seed.</li>
<li>Wrong share of what is passed on: {f.pct(HELD, f"{h2}.baseline_wrong_share.mean")} with every claim trusted,
{f.pct(HELD, f"{h2}.validator_wrong_share.mean")} with the validator.</li>
</ul>
<p>The validator checks part type, side and size. It cannot see build dates, trims or body
styles, so wrong links whose attributes agree get through. It also cannot see a supplier's
habits, such as naming sides the other way round or measuring with the packaging, so it
rejects many right links. The held-out errors were written from the owner's own experience
of how cross-references go wrong.</p>
</section>

<section aria-labelledby="h3-h">
<h2 id="h3-h">H3: round trip through the OEM part, at least 99%<!-- src: config.yaml#hypotheses.h3.round_trip_min pct --> <span class="verdict">Not met</span></h2>
<ul>
<li>Over validated links: {f.rng(LOOK, "summary.validated.round_trip")}.</li>
<li>Over every claim as stated: {f.rng(LOOK, "summary.all_claims.round_trip")}.</li>
</ul>
<p>The round trip starts from the OEM number on the car, as a buyer would, and asks whether
the part is found. Almost every failure is a part whose every link the validator rejected.
With validated links there was {f.value(LOOK, "conflicts")} conflict in five seeds;
trusting every claim, a mean of {f.value(LOOK, "parts_in_conflict_all_claims.mean")} parts per seed would be in conflict.</p>
</section>

<section aria-labelledby="ex-h">
<h2 id="ex-h">Reading the supplier data</h2>
<p>Rules alone read {f.rng(EXTR, "rules_only_all_rows.claims_correct_share")} of cross-references
correctly, with no silent errors. With a model reading the rows the rules could not, the
labelled sample was {f.pct(EXTR, "labelled_sample.random.rules_plus_model_claims_correct_share.mean")} correct.</p>
</section>

<section aria-labelledby="m-h">
<h2 id="m-h">A person marking the same links</h2>
<p>The owner marked 30 links blind, with the same evidence plus vehicle fitment. They agreed
with the validator on {f.pct(MARKS, "owner_agrees_with_validator")} of them. All 30 links
turned out to be right ones, so this shows how cautious each is, not whether wrong links
are caught.</p>
</section>
</main>
<footer><p>Built from the results files in the repository. All data is fictional.</p></footer>
</body>
</html>
"""


def index_page(examples: list[tuple[str, str]]) -> str:
    buttons = "".join(f'<li><a href="#k={quote(key)}">{label}</a></li>' for key, label in examples)
    return f"""<!DOCTYPE html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lookup: bidirectional parts database (fictional data)</title>
<link rel="stylesheet" href="assets/site.css">
</head>
<body>
<header>
<nav aria-label="Pages"><a href="index.html" aria-current="page">Lookup</a> <a href="results.html">Results</a></nav>
{NOTICE}
<h1>Look up a part number, in either direction</h1>
<p>Enter an OEM number to see the vehicles it fits and the parts that trace to it. Enter an
aftermarket or performance number to see the OEM parts it traces to, the vehicles those fit,
and its equivalents. Each link shows why it is trusted or not.</p>
</header>
<main>
<form id="search" role="search">
<label for="q">Part number</label>
<div class="row"><input id="q" name="q" type="search" autocomplete="off" spellcheck="false"
placeholder="for example 61 908 92"><button type="submit">Look up</button></div>
<p class="hint">Spaces, dots, dashes and case do not matter.</p>
</form>
<section aria-labelledby="ex-h">
<h2 id="ex-h">Examples</h2>
<ul class="examples">{buttons}</ul>
</section>
<section id="result" tabindex="-1" aria-live="polite"></section>
<section aria-labelledby="key-h" class="legend">
<h2 id="key-h">How links are marked</h2>
<ul>
<li><span aria-hidden="true">✓</span> <b>Trusted:</b> passes fitment on.</li>
<li><span aria-hidden="true">?</span> <b>Not enough support:</b> shown, passes on nothing.</li>
<li><span aria-hidden="true">✗</span> <b>Rejected:</b> shown with the reason, passes on nothing.</li>
<li><span aria-hidden="true">⚠</span> <b>Conflict:</b> trusted links reach OEM parts that cannot both be right.</li>
</ul>
</section>
</main>
<footer><p>Held-out seed {SEED}, with the frozen validator's decisions. All data is fictional.</p></footer>
<script src="assets/data.js"></script>
<script src="assets/app.js"></script>
</body>
</html>
"""


def _examples(index, data: dict, decisions) -> list[tuple[str, str]]:
    """A few parts that show each behaviour, chosen by rule, not by hand."""
    kinds = {p[0]: p[3] for p in data["parts"]}
    picks: list[tuple[str, str]] = []
    oem = next(k for k, i in sorted(index.backward.items(), key=lambda kv: (-len(kv[1]), kv[0]))
               if kinds.get(k) == "o")  # fmt: skip
    picks.append((oem, "An OEM part, out to its equivalents"))
    for key in sorted(index.forward):
        r = lookup(index, key)
        if kinds[key] != "o" and any(t["hops"] >= 2 for t in r.get("traced_oem", [])):
            picks.append((key, "A part that traces back along a chain"))
            break
    for key in sorted(index.forward):
        if lookup(index, key)["conflicts"]:
            picks.append((key, "A part in conflict"))
            break
    for (a, _), d in sorted(decisions.items()):
        if d.evidence.get("failed") == "side disagrees" and a not in index.forward:
            picks.append((a, "A part whose only link was rejected"))
            break
    return picks


def build(out_dir: Path | None = None) -> list[Path]:
    out_dir = out_dir or repo_path("docs")
    cfg = load_config()
    con = connect(repo_path(f"out/{SEED}/parts.sqlite"))
    decisions = decide(con, Settings.from_config(cfg))
    data = site_data(con, decisions)
    index = build_index(con, decisions)
    assets = out_dir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    src = resources.files("partsdb") / "site_assets"
    for name in ("app.js", "site.css"):
        with resources.as_file(src / name) as p:
            shutil.copyfile(p, assets / name)
    (assets / "data.js").write_bytes(
        ("// Fictional data: every make, model, brand and part number is invented.\n"
         "window.PARTSDB = " + json.dumps(data, separators=(",", ":")) + ";\n").encode("utf-8")
    )  # fmt: skip
    (out_dir / "index.html").write_bytes(
        index_page(_examples(index, data, decisions)).encode("utf-8")
    )
    (out_dir / "results.html").write_bytes(results_page(Figures()).encode("utf-8"))
    expected = {"fictional": True, "seed": SEED, "answers": expected_answers(index, data)}
    check = repo_path("results/site/expected_lookups.json")
    check.parent.mkdir(parents=True, exist_ok=True)
    check.write_bytes((json.dumps(expected, indent=1, sort_keys=True) + "\n").encode("utf-8"))
    con.close()
    return [out_dir / "index.html", out_dir / "results.html", assets / "data.js", check]
