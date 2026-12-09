// Lookup in both directions over the embedded fictional data (mirrors src/partsdb/lookup.py).
// Pure functions first, so a test can run them under Node; the page code is at the end.
"use strict";

const KINDS = { o: "OEM", a: "aftermarket", p: "performance" };
const OPPOSITE = { L: "R", R: "L" };

function normalise(text) {
  return String(text)
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .toUpperCase()
    .replace(/[^0-9A-Z]/g, "");
}

function makeIndex(data) {
  const parts = data.parts.map((p, i) => ({
    i, key: p[0], brand: p[1], number: p[2], kind: KINDS[p[3]],
    type: data.types[p[4]], side: p[5] || "", dimA: p[6], dimB: p[7],
  }));
  const byKey = new Map(parts.map((p) => [p.key, p.i]));
  const byNumber = new Map();
  for (const p of parts) {
    const n = p.key.slice(p.key.indexOf("|") + 1);
    if (!byNumber.has(n)) byNumber.set(n, []);
    byNumber.get(n).push(p.i);
  }
  for (const list of byNumber.values()) list.sort((a, b) => cmp(parts[a].key, parts[b].key));
  const forward = new Map(), backward = new Map(), other = new Map();
  const add = (m, k, v) => { if (!m.has(k)) m.set(k, []); m.get(k).push(v); };
  data.links.forEach((l, li) => {
    const [a, b, status] = l;
    if (status === "v") { add(forward, a, li); add(backward, b, li); }
    else { add(other, a, li); add(other, b, li); }
  });
  return { data, parts, byKey, byNumber, forward, backward, other };
}

function cmp(a, b) { return a < b ? -1 : a > b ? 1 : 0; }

function find(ix, number, brand) {
  let list = ix.byNumber.get(normalise(number)) || [];
  if (brand) list = list.filter((i) => ix.parts[i].key.split("|")[0] === normalise(brand));
  return list.slice();
}

// Fewest-hop trails over validated links; ties broken by part key, as in Python.
function trails(ix, start, backwards) {
  const parent = new Map([[start, null]]);
  const queue = [start];
  const edges = backwards ? ix.backward : ix.forward;
  while (queue.length) {
    const x = queue.shift();
    const next = (edges.get(x) || []).map((li) => {
      const l = ix.data.links[li];
      return { node: backwards ? l[0] : l[1], li };
    });
    next.sort((p, q) => cmp(ix.parts[p.node].key, ix.parts[q.node].key));
    for (const { node, li } of next) {
      if (!parent.has(node)) { parent.set(node, { from: x, li }); queue.push(node); }
    }
  }
  const out = new Map();
  for (const node of parent.keys()) {
    const path = [node], links = [];
    let n = node;
    while (parent.get(n)) { links.push(parent.get(n).li); n = parent.get(n).from; path.push(n); }
    out.set(node, { path: path.reverse(), links: links.reverse() });
  }
  return out;
}

function isOem(ix, i) { return ix.parts[i].kind === "OEM"; }

function tracedOem(ix, i) {
  const out = new Map();
  for (const [k, t] of trails(ix, i, false)) if (k !== i && isOem(ix, k)) out.set(k, t);
  return out;
}

function tracedBy(ix, oem) {
  const out = new Map();
  for (const [k, t] of trails(ix, oem, true)) {
    if (k !== oem && !isOem(ix, k)) {
      out.set(k, { path: t.path.slice().reverse(), links: t.links.slice().reverse() });
    }
  }
  return out;
}

function conflicts(ix, traced) {
  const keys = [...traced.keys()].sort((a, b) => cmp(ix.parts[a].key, ix.parts[b].key));
  const out = [];
  for (let x = 0; x < keys.length; x++) {
    for (let y = x + 1; y < keys.length; y++) {
      const a = ix.parts[keys[x]], b = ix.parts[keys[y]], why = [];
      if (a.type !== b.type) why.push(`part type: ${a.type} against ${b.type}`);
      if (a.side && OPPOSITE[a.side] === b.side) why.push(`side: ${a.side} against ${b.side}`);
      if (why.length) out.push({ oem: [a.i, b.i], why, trails: [traced.get(a.i), traced.get(b.i)] });
    }
  }
  return out;
}

function byHops(ix) {
  return (p, q) => (p[1].path.length - q[1].path.length) || cmp(ix.parts[p[0]].key, ix.parts[q[0]].key);
}

function lookup(ix, i) {
  const part = ix.parts[i];
  const result = { part, other: ix.other.get(i) || [] };
  if (part.kind === "OEM") {
    result.vehicles = (ix.data.fits[i] || []).map((v) => ({ v, via: null }));
    result.equivalents = [...tracedBy(ix, i).entries()].sort(byHops(ix));
    result.traced = [];
    result.conflicts = [];
    return result;
  }
  const traced = tracedOem(ix, i);
  const sorted = [...traced.entries()].sort(byHops(ix));
  const vehicles = new Map();
  for (const [oem] of sorted) for (const v of ix.data.fits[oem] || []) if (!vehicles.has(v)) vehicles.set(v, oem);
  const equivalents = new Map();
  for (const oem of traced.keys()) {
    for (const [k, t] of tracedBy(ix, oem)) {
      if (k !== i && (!equivalents.has(k) || t.path.length < equivalents.get(k).path.length)) equivalents.set(k, t);
    }
  }
  result.traced = sorted;
  result.vehicles = [...vehicles.entries()].sort((a, b) => a[0] - b[0]).map(([v, via]) => ({ v, via }));
  result.equivalents = [...equivalents.entries()].sort((a, b) => cmp(ix.parts[a[0]].key, ix.parts[b[0]].key));
  result.conflicts = conflicts(ix, traced);
  return result;
}

// Why a link is trusted or not, in words.
function reason(ix, li) {
  const [a, b, status, confidence, failed, independent] = ix.data.links[li];
  const from = ix.parts[a], to = ix.parts[b];
  if (status === "v") {
    const support = independent >= 2
      ? `${independent} suppliers that do not copy each other make this claim, and nothing disagrees`
      : "one supplier makes this claim and nothing disagrees; with one supplier, confidence must be at least 70";
    return { mark: "✓", label: "Trusted", text: `${support}. Confidence ${confidence} of 100.` };
  }
  if (status === "u") {
    return { mark: "?", label: "Not enough support",
      text: `Nothing disagrees, but only one supplier makes this claim and confidence ${confidence} is below 70. Shown, but passes on no fitment.` };
  }
  const detail = {
    "unknown number": `${to.brand} ${to.number} is in no catalogue and not on the OEM list.`,
    "check character": `${to.number} fails its make's check character.`,
    "part type": `part type ${from.type} against ${to.type}.`,
    "side disagrees": `side ${from.side || "not given"} against ${to.side || "not given"}.`,
    "dim_a disagrees": `size A ${from.dimA ?? "not given"} mm against ${to.dimA ?? "not given"} mm.`,
    "dim_b disagrees": `size B ${from.dimB ?? "not given"} mm against ${to.dimB ?? "not given"} mm.`,
  }[failed] || `${failed}.`;
  return { mark: "✗", label: "Rejected", text: `${detail} Passes on no fitment.` };
}

if (typeof module !== "undefined") {
  module.exports = { normalise, makeIndex, find, lookup, tracedOem, tracedBy, reason };
}

// ---- Page ----
if (typeof document !== "undefined") {
  const ix = makeIndex(window.PARTSDB);
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const name = (i) => `${esc(ix.parts[i].brand)} ${esc(ix.parts[i].number)}`;
  const partLink = (i) => `<a href="#k=${encodeURIComponent(ix.parts[i].key)}">${name(i)}</a> <span class="kind">${ix.parts[i].kind}</span>`;

  function trailHtml(t) {
    let html = `<ol class="trail"><li>${partLink(t.path[0])}</li>`;
    t.links.forEach((li, n) => {
      const r = reason(ix, li);
      html += `<li class="link"><span class="mark" aria-hidden="true">${r.mark}</span> <b>${r.label}:</b> ${esc(r.text)}</li>`;
      html += `<li>${partLink(t.path[n + 1])}</li>`;
    });
    return html + "</ol>";
  }

  function vehicleRows(list) {
    if (!list.length) return "<p>No vehicles: no validated link reaches an OEM part.</p>";
    const rows = list.map(({ v, via }) => {
      const [make, model, years, engine] = ix.data.vehicles[v];
      return `<tr><td>${esc(make)} ${esc(model)}</td><td>${esc(years)}</td><td>${esc(engine)}</td>${via === null ? "" : `<td>${name(via)}</td>`}</tr>`;
    }).join("");
    const via = list[0].via === null ? "" : "<th scope=\"col\">From OEM part</th>";
    return `<div class="scroll"><table><thead><tr><th scope="col">Vehicle</th><th scope="col">Years</th><th scope="col">Engine</th>${via}</tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  function render(i) {
    const r = lookup(ix, i), p = r.part;
    let html = `<h2>${name(i)} <span class="kind">${p.kind}</span></h2>`;
    html += `<p class="attrs">${esc(p.type)}${p.side ? `, side ${p.side}` : ""}${p.dimA != null ? `, size A ${p.dimA} mm` : ""}${p.dimB != null ? `, size B ${p.dimB} mm` : ""}</p>`;
    if (r.conflicts.length) {
      html += `<section class="conflict" aria-labelledby="c-h"><h3 id="c-h"><span aria-hidden="true">⚠</span> Conflict</h3>`;
      for (const c of r.conflicts) {
        html += `<p>${name(c.oem[0])} and ${name(c.oem[1])} disagree on ${esc(c.why.join("; "))}. Both trails are shown; neither is chosen for you.</p>`;
        html += c.trails.map(trailHtml).join("");
      }
      html += "</section>";
    }
    if (p.kind === "OEM") {
      html += `<h3>Vehicles it fits (${r.vehicles.length})</h3>${vehicleRows(r.vehicles)}`;
      html += `<h3>Parts that trace to it (${r.equivalents.length})</h3>`;
      html += r.equivalents.length ? r.equivalents.map(([, t]) => trailHtml(t)).join("") : "<p>None over validated links.</p>";
    } else {
      html += `<h3>OEM parts it traces to (${r.traced.length})</h3>`;
      html += r.traced.length ? r.traced.map(([, t]) => trailHtml(t)).join("") : "<p>None: no validated link from this part reaches an OEM part.</p>";
      html += `<h3>Vehicles it fits (${r.vehicles.length})</h3>${vehicleRows(r.vehicles)}`;
      html += `<h3>Equivalent parts (${r.equivalents.length})</h3>`;
      html += r.equivalents.length ? "<ul>" + r.equivalents.map(([k, t]) => `<li>${partLink(k)}, via ${name(t.path[t.path.length - 1])}</li>`).join("") + "</ul>" : "<p>None.</p>";
    }
    if (r.other.length) {
      html += `<h3>Links that pass on nothing (${r.other.length})</h3><ul class="other">`;
      for (const li of r.other) {
        const [a, b] = ix.data.links[li], why = reason(ix, li);
        html += `<li>${partLink(a)} → ${partLink(b)}: <span class="mark" aria-hidden="true">${why.mark}</span> <b>${why.label}:</b> ${esc(why.text)}</li>`;
      }
      html += "</ul>";
    }
    $("#result").innerHTML = html;
  }

  function show() {
    const params = new URLSearchParams(location.hash.slice(1));
    const out = $("#result");
    if (params.has("k")) {
      const i = ix.byKey.get(params.get("k"));
      if (i === undefined) { out.innerHTML = "<p>That part is not in the data.</p>"; return; }
      render(i);
      out.focus();
      return;
    }
    if (params.has("q")) {
      const q = params.get("q");
      $("#q").value = q;
      const hits = find(ix, q);
      if (!hits.length) { out.innerHTML = `<p>No part numbered “${esc(q)}”. Try one of the examples.</p>`; return; }
      if (hits.length === 1) { render(hits[0]); return; }
      out.innerHTML = `<h2>${hits.length} brands use this number</h2><ul>${hits.map((i) => `<li>${partLink(i)}</li>`).join("")}</ul>`;
      return;
    }
    out.innerHTML = "";
  }

  $("#search").addEventListener("submit", (e) => {
    e.preventDefault();
    location.hash = "q=" + encodeURIComponent($("#q").value.trim());
  });
  window.addEventListener("hashchange", show);
  show();
}
