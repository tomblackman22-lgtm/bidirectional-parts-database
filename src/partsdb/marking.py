"""Blind marking pages for the owner (docs/HELDOUT.md, Owner's blind marks).

Draws links from the held-out databases and writes a self-contained HTML page that shows
one link at a time with the evidence the validator saw, but not its verdict. The owner
clicks "trustworthy" or "not", can add a note, and downloads a JSON file of marks.

This module reads only the databases built from `world/`. The sample is stratified by the
validator's status so marks can be compared across statuses, but the status is not shown.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from partsdb.config import load_config, repo_path
from partsdb.database import connect
from partsdb.validator import Settings, copy_groups, decide

TRIAL = 5
MAIN = 30
SAMPLE_SEED = 11


def _vehicle_table(seed: int) -> dict[int, dict]:
    import csv

    path = repo_path(f"out/{seed}/world/vehicles.csv")
    with open(path, encoding="utf-8", newline="") as f:
        return {int(v["vehicle_id"]): v for v in csv.DictReader(f)}


def _fits(con, key: str, vehicles: dict[int, dict]) -> list[str]:
    """The vehicles an OEM part fits, one line per make and model."""
    by_model: dict[tuple, dict] = {}
    for (vid,) in con.execute("SELECT vehicle_id FROM oem_fitment WHERE part_key=?", (key,)):
        v = vehicles[vid]
        entry = by_model.setdefault((v["make"], v["model"]), {"years": set(), "engines": set()})
        entry["years"].add((int(v["year_from"]), int(v["year_to"])))
        entry["engines"].add(v["engine_code"])
    lines = []
    for (make, model), e in sorted(by_model.items()):
        years = ", ".join(f"{a}-{b}" for a, b in sorted(e["years"]))
        lines.append(f"{make} {model} ({years}), engines {', '.join(sorted(e['engines']))}")
    return lines


def _other_links(con, from_key: str, to_key: str, vehicles: dict[int, dict]) -> list[dict]:
    """The listed part's other cross-references, with what each OEM number fits."""
    out = []
    for (other,) in con.execute(
        "SELECT DISTINCT to_key FROM claim WHERE from_key=? AND to_key!=? ORDER BY to_key",
        (from_key, to_key),
    ):
        rec = _record(con, other)
        if rec.get("kind") == "oem":
            rec["fits"] = _fits(con, other, vehicles)
        out.append(rec)
    return out


def _record(con, key: str) -> dict:
    row = con.execute(
        "SELECT p.part_key, b.name, b.kind, p.number_raw, p.part_type, p.side, p.dim_a, p.dim_b "
        "FROM part p JOIN brand b USING(brand_id) WHERE p.part_key=?",
        (key,),
    ).fetchone()
    if row is None:
        brand, number = key.split("|", 1)
        return {"known": False, "brand": brand, "number": number}
    rec = {"known": True, "brand": row[1], "kind": row[2], "number": row[3], "part_type": row[4],
           "side": row[5] or "", "dim_a": row[6], "dim_b": row[7]}  # fmt: skip
    if row[2] == "oem":
        rec["vehicles"] = con.execute(
            "SELECT count(*) FROM oem_fitment WHERE part_key=?", (key,)
        ).fetchone()[0]
    return rec


def _rows(con, from_key: str, to_key: str) -> list[dict]:
    out = []
    for sup, row_id, desc, side, a, b, text in con.execute(
        "SELECT s.name, r.source_row, r.description, r.side, r.dim_a, r.dim_b, r.raw_text "
        "FROM claim c JOIN catalogue_row r ON r.supplier_id=c.supplier_id "
        "AND r.source_row=c.source_row JOIN supplier s ON s.supplier_id=c.supplier_id "
        "WHERE c.from_key=? AND c.to_key=? ORDER BY s.name, r.source_row",
        (from_key, to_key),
    ):
        out.append({"supplier": sup, "row": row_id, "description": desc, "side": side or "",
                    "dim_a": a, "dim_b": b, "cross_reference": text})  # fmt: skip
    return out


def select() -> list[dict]:
    """The trial links, then the main links: disjoint, stratified by validator status."""
    cfg = load_config()
    settings = Settings.from_config(cfg)
    rng = random.Random(SAMPLE_SEED)
    pools: dict[str, list] = {"validated": [], "unvalidated": [], "rejected": []}
    cons = {}
    for seed in cfg["seeds"]["heldout"]:
        con = connect(repo_path(f"out/{seed}/parts.sqlite"))
        cons[seed] = con
        for (a, b), d in sorted(decide(con, settings).items()):
            if d.evidence.get("failed") == "unknown number":
                continue  # nothing to judge: the cited number is in no catalogue
            pools[d.status].append((seed, a, b))
    picked = []
    for n in (TRIAL, MAIN):
        share = {"validated": n * 2 // 5, "unvalidated": n // 5}
        share["rejected"] = n - sum(share.values())
        batch = []
        for status, k in share.items():
            for item in rng.sample(pools[status], k):
                pools[status].remove(item)
                batch.append(item)
        rng.shuffle(batch)
        picked.append(batch)
    out = []
    for stage, batch in zip(("trial", "main"), picked, strict=True):
        for i, (seed, a, b) in enumerate(batch, start=1):
            con = cons[seed]
            source = copy_groups(con, settings.copy_share)
            sids = {
                r[0]
                for r in con.execute(
                    "SELECT supplier_id FROM claim WHERE from_key=? AND to_key=?", (a, b)
                )
            }
            indep = len({source[sid] for sid in sids})
            vehicles = _vehicle_table(seed)
            to = _record(con, b)
            if to.get("kind") == "oem":
                to["fits"] = _fits(con, b, vehicles)
            else:
                to["oem_links"] = [o for o in _other_links(con, b, a, vehicles)
                                   if o.get("kind") == "oem"]  # fmt: skip
            out.append({
                "id": f"{stage}-{i:02d}", "stage": stage, "seed": seed, "from_key": a,
                "to_key": b, "from": _record(con, a), "to": to,
                "rows": _rows(con, a, b), "independent_suppliers": indep,
                "other_links": _other_links(con, a, b, vehicles),
            })  # fmt: skip
    for con in cons.values():
        con.close()
    return out


PAGE = """<!DOCTYPE html>
<html lang="en-GB"><head><meta charset="utf-8"><title>Blind link marking (__STAGE__)</title>
<style>
body{font-family:system-ui,sans-serif;max-width:900px;margin:2em auto;padding:0 1em;color:#222}
.notice{background:#fff4d6;padding:.6em 1em;border-radius:6px}
table{border-collapse:collapse;width:100%;margin:.6em 0}
td,th{border:1px solid #ccc;padding:.35em .5em;text-align:left;vertical-align:top}
th{background:#f3f3f3}
button{font-size:1.05em;padding:.5em 1.2em;margin:.3em .4em .3em 0;cursor:pointer}
textarea{width:100%;height:4em}
.progress{color:#666}
</style></head><body>
<p class="notice"><b>All data on this page is fictional.</b> No real make, brand, part number
or vehicle.</p>
<h1>Blind link marking: __STAGE__</h1>
<p>Each card is one cross-reference: a supplier says the listed part is equivalent to the cited
part. You see the evidence the validator saw (plus vehicle fitment, on the main page, which the validator does not use), but not its verdict. Mark whether you would
trust this link to pass fitment on. Add a note if it helps.</p>
<p class="progress" id="progress"></p>
<div id="card"></div>
<div id="done" hidden><p>All marked. Download the file and send it back in the chat.</p>
<button onclick="download()">Download __FILE__</button></div>
<script>
const LINKS = __DATA__;
const marks = {};
let i = 0;
function cell(v){return (v===null||v===undefined||v==="")?"<i>not given</i>":String(v)}
function part(p){
  if(!p.known) return `<tr><td colspan=6>${p.brand} ${p.number}: <b>not in any catalogue
    or the OEM list</b></td></tr>`;
  const fits = p.vehicles!==undefined ? ` (fits ${p.vehicles} vehicles)` : "";
  return `<tr><td>${p.brand} (${p.kind})</td><td>${p.number}${fits}</td><td>${cell(p.part_type)}</td>
    <td>${cell(p.side)}</td><td>${cell(p.dim_a)}</td><td>${cell(p.dim_b)}</td></tr>`;
}
function fitsList(lines){
  return (lines&&lines.length)?"<ul>"+lines.map(x=>`<li>${x}</li>`).join("")+"</ul>":"<p><i>No fitment recorded.</i></p>";
}
function fitment(l){
  if(!("other_links" in l)) return "";
  let html = "<h2>Vehicle fitment</h2>";
  html += l.to.fits!==undefined
    ? `<p><b>The cited part (${l.to.brand} ${l.to.number}) fits:</b></p>${fitsList(l.to.fits)}`
    : `<p><b>The cited part</b> is not an OEM part, so no fitment of its own is recorded.</p>`
      + ((l.to.oem_links||[]).length
        ? `<p><b>OEM parts the cited part is cross-referenced to:</b></p>` + l.to.oem_links.map(o=>`<p>${o.brand} ${o.number}:</p>${fitsList(o.fits)}`).join("")
        : (l.to.known ? `<p>The cited part has no cross-reference to an OEM part.</p>` : ""));
  html += `<p><b>The listed part's other cross-references</b> (what the listed part is also said to match):</p>`;
  if(!l.other_links.length) return html + "<p><i>None.</i></p>";
  html += l.other_links.map(o=>{
    const head = `${o.brand} ${o.number}${o.kind?" ("+o.kind+")":""}`;
    if(!o.known) return `<p>${head}: not in any catalogue or the OEM list.</p>`;
    return o.fits!==undefined ? `<p>${head}:</p>${fitsList(o.fits)}` : `<p>${head}: not an OEM part.</p>`;
  }).join("");
  return html;
}
function show(){
  if(i>=LINKS.length){document.getElementById("card").innerHTML="";
    document.getElementById("done").hidden=false;
    document.getElementById("progress").textContent=`${LINKS.length} of ${LINKS.length}`;return}
  const l=LINKS[i];
  document.getElementById("progress").textContent=`Link ${i+1} of ${LINKS.length} (${l.id})`;
  const rows=l.rows.map(r=>`<tr><td>${r.supplier}</td><td>${r.description}</td><td>${cell(r.side)}</td>
    <td>${cell(r.dim_a)}</td><td>${cell(r.dim_b)}</td><td><code>${r.cross_reference}</code></td></tr>`).join("");
  document.getElementById("card").innerHTML=`
  <h2>Listed part and cited part</h2>
  <table><tr><th>Brand</th><th>Number</th><th>Part type</th><th>Side</th><th>Size A (mm)</th>
  <th>Size B (mm)</th></tr>${part(l.from)}${part(l.to)}</table>
  <p>Listed part: most common values across every supplier row that lists it.</p>
  <h2>Supplier rows making this claim</h2>
  <table><tr><th>Supplier</th><th>Description</th><th>Side</th><th>Size A</th><th>Size B</th>
  <th>Cross-reference text</th></tr>${rows}</table>
  <p>Independent suppliers (rows copied word for word from another supplier count once):
  <b>${l.independent_suppliers}</b></p>
  ${fitment(l)}
  <textarea id="note" placeholder="Note (optional)"></textarea><br>
  <button onclick="mark(true)">Trustworthy</button>
  <button onclick="mark(false)">Not trustworthy</button>`;
}
function mark(ok){
  const l=LINKS[i];
  marks[l.id]={id:l.id,seed:l.seed,from_key:l.from_key,to_key:l.to_key,trustworthy:ok,
    note:document.getElementById("note").value.trim()};
  i++;show();
}
function download(){
  const body=JSON.stringify({fictional:true,stage:"__STAGE__",marked_at:new Date().toISOString(),
    marks:Object.values(marks)},null,2);
  const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([body],{type:"application/json"}));
  a.download="__FILE__";a.click();
}
show();
</script></body></html>
"""


def write_pages(out_dir: Path | None = None, stages=("trial", "main")) -> list[Path]:
    out_dir = out_dir or repo_path("eval/marking")
    out_dir.mkdir(parents=True, exist_ok=True)
    links = select()
    (out_dir / "selection.json").write_bytes(
        (
            json.dumps(
                {"fictional": True, "sample_seed": SAMPLE_SEED, "links": links},
                indent=2,
                sort_keys=True,
            )
            + "\n"
        ).encode("utf-8")  # fmt: skip
    )
    paths = []
    for stage in stages:
        data = [x for x in links if x["stage"] == stage]
        file = f"owner_marks_{stage}.json"
        html = (PAGE.replace("__DATA__", json.dumps(data))
                .replace("__STAGE__", stage).replace("__FILE__", file))  # fmt: skip
        path = out_dir / f"{stage}.html"
        path.write_bytes(html.encode("utf-8"))
        paths.append(path)
    return paths
