#!/usr/bin/env python3
"""
Build a standalone searchable HTML page from a TWiV picks CSV.

Features:
  - Full-text search with fuzzy matching (typo-tolerant)
  - Filter by section and person
  - Sortable columns
  - Dark mode toggle (remembers choice)
  - Export filtered results as CSV
  - Random pick button

Usage:
  python make_picks_html.py twiv_picks.csv
  python make_picks_html.py twiv_picks.csv --output index.html
"""

import csv
import json
import argparse
from pathlib import Path


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>TWiV Picks Database</title>
<script src="https://cdn.jsdelivr.net/npm/fuse.js@7.0.0/dist/fuse.min.js"></script>
<style>
  :root {
    --bg: #fafafa;
    --fg: #222;
    --panel: #fff;
    --accent: #0a66c2;
    --border: #ddd;
    --row-alt: #f4f6f8;
    --hit: #fff3b0;
    --muted: #666;
    --btn-bg: #eef1f4;
    --btn-bg-hover: #e2e6ea;
  }
  [data-theme="dark"] {
    --bg: #15181c;
    --fg: #e8eaed;
    --panel: #1e2227;
    --accent: #6cb3ff;
    --border: #353a42;
    --row-alt: #22272e;
    --hit: #7a6a1e;
    --muted: #9aa0a6;
    --btn-bg: #2a2f36;
    --btn-bg-hover: #353b44;
  }
  * { box-sizing: border-box; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    margin: 0;
    padding: 1.5rem;
    background: var(--bg);
    color: var(--fg);
    transition: background 0.15s, color 0.15s;
  }
  h1 {
    margin-top: 0;
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.75rem;
  }
  h1 .title { margin-right: auto; }
  .controls {
    display: flex;
    flex-wrap: wrap;
    gap: 0.75rem;
    margin-bottom: 1rem;
    align-items: center;
  }
  .controls input, .controls select, .btn {
    padding: 0.5rem 0.75rem;
    font-size: 1rem;
    border: 1px solid var(--border);
    border-radius: 6px;
    background: var(--panel);
    color: var(--fg);
    font-family: inherit;
  }
  .btn {
    cursor: pointer;
    background: var(--btn-bg);
    transition: background 0.1s;
    white-space: nowrap;
  }
  .btn:hover { background: var(--btn-bg-hover); }
  .btn.primary {
    background: var(--accent);
    border-color: var(--accent);
    color: white;
  }
  .btn.primary:hover { filter: brightness(1.1); }
  #q { flex: 1 1 280px; min-width: 220px; }
  .count { color: var(--muted); font-size: 0.9rem; }
  .fuzzy-wrap {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    color: var(--muted);
    font-size: 0.9rem;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    background: var(--panel);
    box-shadow: 0 1px 2px rgba(0,0,0,0.08);
    border-radius: 6px;
    overflow: hidden;
  }
  th, td {
    padding: 0.6rem 0.75rem;
    text-align: left;
    border-bottom: 1px solid var(--border);
    vertical-align: top;
  }
  th {
    background: var(--btn-bg);
    position: sticky;
    top: 0;
    cursor: pointer;
    user-select: none;
    font-weight: 600;
  }
  th:hover { background: var(--btn-bg-hover); }
  tr:nth-child(even) td { background: var(--row-alt); }
  a { color: var(--accent); text-decoration: none; }
  a:hover { text-decoration: underline; }
  mark {
    background: var(--hit);
    color: inherit;
    padding: 0 2px;
    border-radius: 2px;
  }
  .ep { white-space: nowrap; font-variant-numeric: tabular-nums; }
  .sec { font-size: 0.85rem; color: var(--muted); }
  .empty {
    padding: 2rem;
    text-align: center;
    color: var(--muted);
    font-style: italic;
  }
  .toast {
    position: fixed;
    bottom: 1.5rem;
    left: 50%;
    transform: translateX(-50%) translateY(2rem);
    background: var(--accent);
    color: white;
    padding: 0.6rem 1.2rem;
    border-radius: 6px;
    box-shadow: 0 2px 8px rgba(0,0,0,0.2);
    opacity: 0;
    transition: opacity 0.2s, transform 0.2s;
    pointer-events: none;
  }
  .toast.show {
    opacity: 1;
    transform: translateX(-50%) translateY(0);
  }
  tr.pulse td {
    animation: pulse 1.2s ease-out;
  }
  @keyframes pulse {
    0%   { background: var(--hit) !important; }
    100% { background: inherit; }
  }
</style>
</head>
<body>

<h1>
  <span class="title">TWiV Picks Database</span>
  <button class="btn" id="randomBtn" title="Jump to a random pick">🎲 Random pick</button>
  <button class="btn" id="exportBtn" title="Export currently visible rows as CSV">⬇ Export CSV</button>
  <button class="btn" id="themeBtn" title="Toggle dark mode">🌙 Dark</button>
</h1>

<div class="controls">
  <input id="q" type="search" placeholder="Search anything (person, description, URL, episode)…" autofocus>
  <select id="section"><option value="">All sections</option></select>
  <select id="person"><option value="">All people</option></select>
  <label class="fuzzy-wrap">
    <input type="checkbox" id="fuzzy" checked> Fuzzy
  </label>
  <span class="count" id="count"></span>
</div>

<table id="tbl">
  <thead>
    <tr>
      <th data-key="episode">Episode</th>
      <th data-key="person">Person</th>
      <th data-key="description">Description</th>
      <th data-key="section">Section</th>
    </tr>
  </thead>
  <tbody></tbody>
</table>
<div id="empty" class="empty" style="display:none;">No picks match your search.</div>

<div id="toast" class="toast"></div>

<script>
const DATA = __DATA__;

const q = document.getElementById("q");
const sectionSel = document.getElementById("section");
const personSel = document.getElementById("person");
const fuzzyChk = document.getElementById("fuzzy");
const tbody = document.querySelector("#tbl tbody");
const countEl = document.getElementById("count");
const emptyEl = document.getElementById("empty");
const toast = document.getElementById("toast");

// ---- Dark mode ----
const themeBtn = document.getElementById("themeBtn");
function applyTheme(t) {
  if (t === "dark") {
    document.documentElement.setAttribute("data-theme", "dark");
    themeBtn.textContent = "☀ Light";
  } else {
    document.documentElement.removeAttribute("data-theme");
    themeBtn.textContent = "🌙 Dark";
  }
}
const savedTheme = localStorage.getItem("twiv-picks-theme")
  || (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
applyTheme(savedTheme);
themeBtn.addEventListener("click", () => {
  const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
  localStorage.setItem("twiv-picks-theme", next);
  applyTheme(next);
});

// ---- Populate dropdowns ----
function uniq(key) {
  const vals = [...new Set(DATA.map(r => (r[key] || "").trim()).filter(Boolean))];
  vals.sort((a, b) => a.localeCompare(b, undefined, {sensitivity: "base"}));
  return vals;
}
uniq("section").forEach(s => {
  const o = document.createElement("option");
  o.value = s; o.textContent = s;
  sectionSel.appendChild(o);
});
uniq("person").forEach(p => {
  const o = document.createElement("option");
  o.value = p; o.textContent = p;
  personSel.appendChild(o);
});

// ---- Fuzzy search index ----
const fuse = new Fuse(DATA, {
  keys: [
    { name: "person",      weight: 2 },
    { name: "description", weight: 3 },
    { name: "section",     weight: 1 },
    { name: "url",         weight: 1 },
    { name: "episode",     weight: 2 },
  ],
  includeScore: true,
  threshold: 0.4,       // 0.0 = exact, 1.0 = anything; 0.4 is forgiving but not wild
  ignoreLocation: true,
  minMatchCharLength: 2,
});

let sortKey = "episode";
let sortDir = -1;
let currentRows = [];  // filtered + sorted

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g,
    c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}

function highlight(text, needle) {
  const safe = escapeHtml(text);
  if (!needle) return safe;
  // For fuzzy search, highlight tokens from the query individually
  const tokens = needle.split(/\\s+/).filter(t => t.length >= 2);
  if (!tokens.length) return safe;
  let out = safe;
  for (const tok of tokens) {
    const esc = tok.replace(/[.*+?^${}()|[\\]\\\\]/g, "\\\\$&");
    out = out.replace(new RegExp(esc, "gi"), m => `<mark>${m}</mark>`);
  }
  return out;
}

function filterRows() {
  const query = q.value.trim();
  const secF = sectionSel.value;
  const perF = personSel.value;

  let rows;
  if (query && fuzzyChk.checked) {
    rows = fuse.search(query).map(r => r.item);
  } else if (query) {
    const low = query.toLowerCase();
    rows = DATA.filter(r =>
      (r.person || "").toLowerCase().includes(low) ||
      (r.description || "").toLowerCase().includes(low) ||
      (r.url || "").toLowerCase().includes(low) ||
      String(r.episode || "").toLowerCase().includes(low) ||
      (r.section || "").toLowerCase().includes(low)
    );
  } else {
    rows = DATA.slice();
  }

  if (secF) rows = rows.filter(r => (r.section || "") === secF);
  if (perF) rows = rows.filter(r => (r.person || "") === perF);

  return rows;
}

function sortRows(rows) {
  rows.sort((a, b) => {
    let av = a[sortKey] ?? "";
    let bv = b[sortKey] ?? "";
    if (sortKey === "episode") {
      av = parseInt(av, 10); bv = parseInt(bv, 10);
      if (isNaN(av)) av = -Infinity;
      if (isNaN(bv)) bv = -Infinity;
      return (av - bv) * sortDir;
    }
    return String(av).localeCompare(String(bv), undefined, {sensitivity: "base"}) * sortDir;
  });
  return rows;
}

function render() {
  const query = q.value.trim();
  currentRows = sortRows(filterRows());

  tbody.innerHTML = "";
  for (const r of currentRows) {
    const tr = document.createElement("tr");
    const descCell = r.url
      ? `<a href="${escapeHtml(r.url)}" target="_blank" rel="noopener">${highlight(r.description || r.url, query)}</a>`
      : highlight(r.description || "", query);
    tr.innerHTML = `
      <td class="ep">${highlight(r.episode, query)}</td>
      <td>${highlight(r.person, query)}</td>
      <td>${descCell}</td>
      <td class="sec">${highlight(r.section, query)}</td>
    `;
    tbody.appendChild(tr);
  }

  countEl.textContent = `${currentRows.length.toLocaleString()} of ${DATA.length.toLocaleString()} picks`;
  emptyEl.style.display = currentRows.length ? "none" : "block";
}

// ---- Column sort ----
document.querySelectorAll("th[data-key]").forEach(th => {
  th.addEventListener("click", () => {
    const k = th.dataset.key;
    if (sortKey === k) sortDir *= -1;
    else { sortKey = k; sortDir = 1; }
    render();
  });
});

q.addEventListener("input", render);
sectionSel.addEventListener("change", render);
personSel.addEventListener("change", render);
fuzzyChk.addEventListener("change", render);

// ---- Random pick ----
function showToast(msg) {
  toast.textContent = msg;
  toast.classList.add("show");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => toast.classList.remove("show"), 1800);
}

document.getElementById("randomBtn").addEventListener("click", () => {
  const pool = currentRows.length ? currentRows : DATA;
  if (!pool.length) return;
  const idx = Math.floor(Math.random() * pool.length);
  const pick = pool[idx];

  // Clear filters/search so the pick is visible, then scroll + flash it
  q.value = "";
  sectionSel.value = "";
  personSel.value = "";
  render();

  // Find the matching row in the newly rendered table
  const rows = tbody.querySelectorAll("tr");
  for (const row of rows) {
    const ep = row.children[0]?.textContent.trim();
    const person = row.children[1]?.textContent.trim();
    const desc = row.children[2]?.textContent.trim();
    if (ep === String(pick.episode)
        && person === pick.person
        && desc.startsWith((pick.description || "").slice(0, 30))) {
      row.classList.add("pulse");
      row.scrollIntoView({behavior: "smooth", block: "center"});
      setTimeout(() => row.classList.remove("pulse"), 1500);
      break;
    }
  }
  showToast(`🎲 TWiV ${pick.episode}: ${pick.person}`);
});

// ---- Export filtered results as CSV ----
function toCSV(rows) {
  const header = ["episode", "person", "description", "url", "section"];
  const esc = v => {
    const s = String(v ?? "");
    if (/[",\\n\\r]/.test(s)) return '"' + s.replace(/"/g, '""') + '"';
    return s;
  };
  const lines = [header.join(",")];
  for (const r of rows) {
    lines.push(header.map(h => esc(r[h])).join(","));
  }
  return lines.join("\\n");
}

document.getElementById("exportBtn").addEventListener("click", () => {
  const rows = currentRows.length ? currentRows : DATA;
  const csv = toCSV(rows);
  const blob = new Blob([csv], {type: "text/csv;charset=utf-8;"});
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  const stamp = new Date().toISOString().slice(0, 10);
  a.href = url;
  a.download = `twiv_picks_${stamp}_${rows.length}rows.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
  showToast(`⬇ Exported ${rows.length} rows`);
});

render();
</script>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(
        description="Build a searchable HTML page from a TWiV picks CSV."
    )
    parser.add_argument("input", help="Input CSV file (from twiv_picks.py)")
    parser.add_argument("--output", "-o", default=None,
                        help="Output HTML filename (default: <input>.html)")
    args = parser.parse_args()

    in_path = Path(args.input)
    out_path = Path(args.output) if args.output else in_path.with_suffix(".html")

    with in_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        rows = []
        for r in reader:
            if ((r.get("person") or "").strip() == ""
                    and (r.get("description") or "").strip().lower() == "no picks"):
                continue
            rows.append({
                "episode": r.get("episode", "").strip(),
                "person": r.get("person", "").strip(),
                "description": r.get("description", "").strip(),
                "url": r.get("url", "").strip(),
                "section": r.get("section", "").strip(),
            })

    data_json = json.dumps(rows, ensure_ascii=False)
    html = HTML_TEMPLATE.replace("__DATA__", data_json)

    with out_path.open("w", encoding="utf-8") as f:
        f.write(html)

    print(f"Wrote {len(rows)} picks to {out_path.resolve()}")
    print(f"Open it in your browser: file://{out_path.resolve()}")


if __name__ == "__main__":
    main()
