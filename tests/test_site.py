"""Phase 6: the demo site is self-contained, labelled fictional, traced, and its lookup
script gives the same answers as src/partsdb/lookup.py."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from partsdb.config import repo_path

DOCS = repo_path("docs")
PAGES = sorted(DOCS.glob("*.html"))
ASSETS = sorted((DOCS / "assets").glob("*"))


def test_site_is_built():
    assert {p.name for p in PAGES} >= {"index.html", "results.html"}
    assert {p.name for p in ASSETS} >= {"app.js", "data.js", "site.css"}


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_every_page_says_the_data_is_fictional(page):
    text = page.read_text(encoding="utf-8")
    assert "All data on this site is fictional." in text
    assert 'name="viewport"' in text  # laid out for a phone


@pytest.mark.parametrize("path", PAGES + ASSETS, ids=lambda p: p.name)
def test_nothing_is_fetched_from_the_network(path):
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"""(?:src|href)\s*=\s*["']?(?:https?:)?//""", text)
    assert not re.search(r"""url\(\s*["']?(?:https?:)?//""", text)
    assert "fetch(" not in text and "XMLHttpRequest" not in text and "@import" not in text


def test_pages_only_link_to_local_files_that_exist():
    for page in PAGES:
        for ref in re.findall(r'(?:src|href)="([^"#]+)"', page.read_text(encoding="utf-8")):
            assert (DOCS / ref).exists(), f"{page.name} links to missing {ref}"


def test_data_is_labelled_fictional():
    head = (DOCS / "assets" / "data.js").read_text(encoding="utf-8")[:200]
    assert head.startswith("// Fictional data")
    assert '"fictional":true' in head


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed")
def test_page_lookup_matches_python_lookup():
    expected = json.loads(repo_path("results/site/expected_lookups.json").read_text("utf-8"))
    script = """
const fs = require("fs");
global.window = {};
eval(fs.readFileSync(process.argv[1], "utf8"));
const L = require(process.argv[2]);
const ix = L.makeIndex(window.PARTSDB);
const keys = JSON.parse(fs.readFileSync(0, "utf8"));
const out = keys.map((key) => {
  const i = ix.byKey.get(key);
  const r = L.lookup(ix, i);
  return {
    key,
    vehicles: r.vehicles.map((x) => x.v).sort((a, b) => a - b),
    traced_oem: r.traced.map(([k]) => ix.parts[k].key).sort(),
    equivalents: r.equivalents.map(([k]) => ix.parts[k].key).sort(),
    conflicts: r.conflicts.length,
  };
});
process.stdout.write(JSON.stringify(out));
"""
    keys = [a["key"] for a in expected["answers"]]
    got = subprocess.run(
        ["node", "-e", script, str(DOCS / "assets" / "data.js"), str(DOCS / "assets" / "app.js")],
        input=json.dumps(keys),
        capture_output=True,
        text=True,
        check=True,
        encoding="utf-8",
    )
    vehicle_ids = json.loads(
        (DOCS / "assets" / "data.js").read_text("utf-8").split("=", 1)[1].rstrip().rstrip(";")
    )["vehicle_ids"]
    for want, have in zip(expected["answers"], json.loads(got.stdout), strict=True):
        have["vehicles"] = sorted(vehicle_ids[v] for v in have["vehicles"])
        assert have == want, want["key"]
