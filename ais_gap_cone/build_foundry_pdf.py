"""Generate the self-contained Palantir Foundry Recreation Blueprint PDF for
the 3-Tier Kinematic H3 Res-6 AIS-Gap Cone (ais_gap_cone_r6.html).

Reads live source files verbatim from disk, compiles a print-optimized HTML
document into the conversation scratch folder, and renders a vector-text PDF
via headless Chrome to:
  D:\\Vibe\\simsim\\ais_gap_cone\\Foundry_3Tier_H3_Gap_Cone_Blueprint.pdf
"""

from __future__ import annotations

import html
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Tuple

BASE_DIR = Path(r"D:\Vibe\simsim\ais_gap_cone")
REPO_ROOT = Path(r"D:\Vibe\simsim")
SCRATCH_HTML = Path(
    r"C:\Users\RTX4070\.gemini\antigravity\brain\e221d15d-99dd-4aad-bd30-12957d2a8558\scratch\foundry_blueprint_print.html"
)
OUT_PDF = BASE_DIR / "Foundry_3Tier_H3_Gap_Cone_Blueprint.pdf"

CHROME_EXE = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
EDGE_EXE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

BUILD_GAP_CONE_PY = BASE_DIR / "build_gap_cone.py"
BUILD_R6_PY = BASE_DIR / "build_gap_cone_r6.py"
TEMPLATE_R6_HTML = BASE_DIR / "template_r6.html"
BENCH_R6_JSON = BASE_DIR / "compute_benchmarks_r6.json"
REF_VECTOR_DIR = REPO_ROOT / "reference" / "vector_layers"
VECTOR_GLOBE_DIR = REPO_ROOT / "vector_globe"


def esc(text: str) -> str:
    return html.escape(text, quote=False)


def format_size(num_bytes: int) -> str:
    if num_bytes >= 1_048_576:
        return f"{num_bytes / 1_048_576:.2f} MB"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes} B"


def list_dir_metadata(root: Path, exts: Tuple[str, ...] = ()) -> List[Tuple[str, str]]:
    if not root.exists():
        return []
    items: List[Tuple[str, str]] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        if exts and p.suffix.lower() not in exts:
            continue
        rel = p.relative_to(root).as_posix()
        items.append((rel, format_size(p.stat().st_size)))
    return items


def extract_shared_helpers(path: Path) -> Tuple[str, int]:
    """Read lines 1..338 and def pct(...) lines 925..930 verbatim."""
    lines = path.read_text(encoding="utf-8").splitlines()
    head = "\n".join(lines[:338])
    pct_block = "\n".join(lines[924:930])
    combined = (
        head
        + "\n\n# --- Percentile helper imported by build_gap_cone_r6.py (lines 925-930) ---\n"
        + pct_block
    )
    return combined, len(lines)


def build_benchmark_rows(bench: dict) -> Tuple[str, str, str, str]:
    c_rows = []
    for tm in ["15", "30", "45", "60", "90", "120", "150", "180"]:
        row = bench["containment"][tm]
        c_rows.append(
            f"<tr><td>T+{tm}m</td><td>{row['n']}</td>"
            f"<td><strong>{row['in50_pct']}%</strong></td>"
            f"<td><strong>{row['in90_pct']}%</strong></td>"
            f"<td>{row['water_pct']}%</td></tr>"
        )

    s6_rows = []
    for tm in ["15", "30", "45", "60", "90", "120", "150", "180"]:
        row = bench["s6_real_hakata_tier2"][tm]
        s6_rows.append(
            f"<tr><td>T+{tm}m</td><td>{row['w_imo']:.2f}</td>"
            f"<td>{row['w_type']:.4f}</td><td>{row['w_dr']:.4f}</td>"
            f"<td>{'PASS' if row['in50'] else '—'}</td>"
            f"<td><strong>{'PASS' if row['in90'] else 'MISS'}</strong></td></tr>"
        )

    s7_rows = []
    for tm in ["15", "30", "45", "60", "90", "120", "150", "180"]:
        row = bench["s7_unseen_200_tier3"][tm]
        s7_rows.append(
            f"<tr><td>T+{tm}m</td><td>{row['w_imo']:.2f}</td>"
            f"<td>{row['w_type']:.2f}</td><td>{row['w_dr']:.2f}</td>"
            f"<td>{'PASS' if row['in50'] else 'MISS'}</td>"
            f"<td>{'PASS' if row['in90'] else 'MISS'}</td>"
            f"<td>{'WATER' if not row['on_land'] else 'LAND'}</td></tr>"
        )

    vessels_html = ", ".join(
        f"<strong>{esc(v['name'])}</strong> (<code>{esc(v['imo'])}</code>)"
        for v in bench["training_vessels"]
    )
    return "\n".join(c_rows), "\n".join(s6_rows), "\n".join(s7_rows), vessels_html


def render_html() -> str:
    generated_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    helpers_src, helpers_total_lines = extract_shared_helpers(BUILD_GAP_CONE_PY)
    builder_r6_src = BUILD_R6_PY.read_text(encoding="utf-8")
    template_r6_src = TEMPLATE_R6_HTML.read_text(encoding="utf-8")
    bench_raw = BENCH_R6_JSON.read_text(encoding="utf-8")
    bench = json.loads(bench_raw)

    c_rows, s6_rows, s7_rows, vessels_html = build_benchmark_rows(bench)
    ref_pdfs = list_dir_metadata(REF_VECTOR_DIR, (".pdf", ".md"))
    globe_files = list_dir_metadata(VECTOR_GLOBE_DIR, (".geojson",))

    ref_pdf_rows = "\n".join(
        f"<tr><td><code>reference/vector_layers/{esc(name)}</code></td><td class='num'>{esc(sz)}</td></tr>"
        for name, sz in ref_pdfs
    ) or "<tr><td colspan='2'>No files found</td></tr>"

    globe_rows = "\n".join(
        f"<tr><td><code>vector_globe/{esc(name)}</code></td><td class='num'>{esc(sz)}</td></tr>"
        for name, sz in globe_files
    ) or "<tr><td colspan='2'>No files found</td></tr>"

    pp = bench["python_single_pass_ms"]
    st = bench["python_by_stage_mean_ms"]
    fl = bench["fleet_projection_1core_s"]
    out_r6_size = format_size((BASE_DIR / "ais_gap_cone_r6.html").stat().st_size)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Palantir Foundry Recreation Blueprint — 3-Tier Kinematic H3 Res-6 AIS-Gap Cone</title>
<style>
  @page {{
    size: letter portrait;
    margin: 0.55in 0.5in 0.6in 0.5in;
    @bottom-left {{
      content: "Palantir Foundry Blueprint — 3-Tier Kinematic H3 Res-6 AIS-Gap Cone";
      font-family: "Segoe UI", system-ui, sans-serif;
      font-size: 7.2pt;
      color: #64748b;
    }}
    @bottom-right {{
      content: "Page " counter(page) " of " counter(pages);
      font-family: "Segoe UI", system-ui, sans-serif;
      font-size: 7.2pt;
      color: #64748b;
    }}
  }}
  @page :first {{
    @bottom-left {{ content: none; }}
    @bottom-right {{ content: none; }}
  }}

  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 0;
    font-family: "Segoe UI", -apple-system, Roboto, Arial, sans-serif;
    font-size: 8.6pt;
    line-height: 1.42;
    color: #1e293b;
    background: #ffffff;
  }}

  /* Cover */
  .cover {{
    background: #0c101d;
    color: #f1f5f9;
    padding: 40px 36px 34px;
    border-radius: 8px;
    margin-bottom: 18px;
    border-top: 5px solid #f5b963;
  }}
  .cover-eyebrow {{
    font-family: Consolas, "Cascadia Mono", monospace;
    font-size: 8pt;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: #f5b963;
    margin-bottom: 10px;
  }}
  .cover h1 {{
    margin: 0 0 10px;
    font-size: 22pt;
    line-height: 1.15;
    letter-spacing: -0.02em;
    color: #ffffff;
  }}
  .cover-sub {{
    margin: 0 0 18px;
    font-size: 10pt;
    line-height: 1.48;
    color: #cbd5e1;
    max-width: 96%;
  }}
  .cover-meta {{
    display: flex;
    flex-wrap: wrap;
    gap: 16px;
    padding-top: 12px;
    border-top: 1px solid rgba(255, 255, 255, 0.14);
    font-family: Consolas, "Cascadia Mono", monospace;
    font-size: 7.4pt;
    color: #94a3b8;
  }}
  .cover-meta strong {{ color: #f8fafc; }}

  .kpi-strip {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 8px;
    margin: 14px 0 18px;
    break-inside: avoid;
  }}
  .kpi-box {{
    background: #f8fafc;
    border: 1px solid #cbd5e1;
    border-left: 3px solid #0f172a;
    border-radius: 4px;
    padding: 8px 10px;
  }}
  .kpi-box.gold {{ border-left-color: #d97706; }}
  .kpi-box.purple {{ border-left-color: #7c3aed; }}
  .kpi-box.blue {{ border-left-color: #0284c7; }}
  .kpi-num {{
    font-family: Consolas, "Cascadia Mono", monospace;
    font-size: 13pt;
    font-weight: 700;
    color: #0f172a;
    line-height: 1.15;
  }}
  .kpi-lbl {{
    font-size: 7pt;
    color: #475569;
    margin-top: 2px;
  }}

  /* Headings */
  .page-break {{ break-before: page; }}
  h2 {{
    font-size: 13pt;
    font-weight: 700;
    color: #0f172a;
    margin: 14px 0 8px;
    padding-bottom: 4px;
    border-bottom: 2px solid #0c101d;
    letter-spacing: -0.01em;
    break-after: avoid;
  }}
  h2 .sec-num {{
    display: inline-block;
    background: #0c101d;
    color: #f5b963;
    font-family: Consolas, "Cascadia Mono", monospace;
    font-size: 8.5pt;
    padding: 1px 6px;
    border-radius: 3px;
    margin-right: 6px;
    vertical-align: middle;
  }}
  h3 {{
    font-size: 9.8pt;
    font-weight: 700;
    color: #1e293b;
    margin: 11px 0 4px;
    break-after: avoid;
  }}
  p {{ margin: 4px 0 6px; }}
  ul, ol {{ margin: 3px 0 7px 16px; padding: 0; }}
  li {{ margin-bottom: 2.5px; }}

  /* TOC */
  .toc {{
    background: #f8fafc;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 12px 16px;
    break-inside: avoid;
  }}
  .toc-title {{
    font-size: 8.2pt;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: #475569;
    margin-bottom: 6px;
  }}
  .toc-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 4px 18px;
    font-size: 8pt;
  }}
  .toc-item {{
    display: flex;
    gap: 6px;
    padding: 2px 0;
    border-bottom: 1px dotted #cbd5e1;
  }}
  .toc-item code {{
    font-weight: 700;
    color: #0f172a;
    background: none;
    padding: 0;
  }}

  /* Inline code & pre blocks */
  code {{
    font-family: Consolas, "Cascadia Mono", "Courier New", monospace;
    font-size: 7.4pt;
    background: #f1f5f9;
    padding: 0.5px 3px;
    border-radius: 2px;
    color: #0f172a;
  }}
  pre {{
    white-space: pre-wrap;
    word-break: break-all;
    overflow-wrap: anywhere;
    font-family: Consolas, "Cascadia Mono", "Courier New", monospace;
    font-size: 6.45pt;
    line-height: 1.26;
    background: #f8fafc;
    border: 1px solid #cbd5e1;
    border-radius: 4px;
    padding: 8px 10px;
    margin: 5px 0 8px;
    color: #0f172a;
  }}
  .code-meta {{
    font-family: Consolas, "Cascadia Mono", monospace;
    font-size: 7.1pt;
    color: #475569;
    background: #e2e8f0;
    padding: 3px 8px;
    border-radius: 3px 3px 0 0;
    border: 1px solid #cbd5e1;
    border-bottom: 0;
    margin-top: 6px;
    break-after: avoid;
  }}
  .code-meta + pre {{
    margin-top: 0;
    border-radius: 0 0 4px 4px;
  }}

  /* Tables */
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 6px 0 10px;
    font-size: 7.45pt;
    break-inside: avoid;
  }}
  th, td {{
    border: 1px solid #cbd5e1;
    padding: 4px 6px;
    text-align: left;
    vertical-align: top;
  }}
  th {{
    background: #0f172a;
    color: #f8fafc;
    font-weight: 600;
    font-size: 7.1pt;
  }}
  tr:nth-child(even) td {{ background: #f8fafc; }}
  td.num {{ text-align: right; font-family: Consolas, monospace; white-space: nowrap; }}

  /* Callouts */
  .callout {{
    background: #f8fafc;
    border: 1px solid #cbd5e1;
    border-left: 3.5px solid #0284c7;
    border-radius: 4px;
    padding: 7px 10px;
    margin: 7px 0;
    font-size: 7.9pt;
    break-inside: avoid;
  }}
  .callout.amber {{ border-left-color: #d97706; background: #fffbeb; border-color: #fde68a; }}
  .callout.purple {{ border-left-color: #7c3aed; background: #f5f3ff; border-color: #ddd6fe; }}
  .callout strong {{ color: #0f172a; }}

  /* Formula box */
  .formula-box {{
    background: #0f172a;
    color: #f8fafc;
    font-family: Consolas, "Cascadia Mono", monospace;
    font-size: 7.6pt;
    line-height: 1.5;
    padding: 9px 12px;
    border-radius: 4px;
    margin: 6px 0 8px;
    break-inside: avoid;
  }}
  .formula-box .hl {{ color: #f5b963; font-weight: 700; }}
  .formula-box .hp {{ color: #c4b5fd; font-weight: 700; }}
  .formula-box .hb {{ color: #7dd3fc; font-weight: 700; }}

  /* Diagram wrapper */
  .diagram-box {{
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 10px;
    background: #f8fafc;
    margin: 8px 0 10px;
    break-inside: avoid;
  }}
  .swatch {{
    display: inline-block;
    width: 10px;
    height: 10px;
    border-radius: 2px;
    border: 1px solid rgba(0,0,0,0.2);
    vertical-align: middle;
    margin-right: 4px;
  }}
  .two-col {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
    break-inside: avoid;
  }}
</style>
</head>
<body>

<!-- ==================== COVER ==================== -->
<div class="cover">
  <div class="cover-eyebrow">Palantir Foundry Engineering &amp; Recreation Blueprint</div>
  <h1>3-Tier Kinematic H3 Res-6<br/>AIS-Gap Probability Cone</h1>
  <p class="cover-sub">
    Complete architecture specification, mathematical model, Foundry Medallion &amp; Ontology schemas,
    Workshop Custom Widget porting guide, verified QA acceptance benchmarks, reference data inventory,
    and <strong>100% verbatim source code</strong> to recreate <code>ais_gap_cone_r6.html</code> with
    exact interactive parity inside Palantir Foundry.
  </p>
  <div class="cover-meta">
    <span><strong>Generated:</strong> {generated_utc}</span>
    <span><strong>Target IMO:</strong> IMO9022611 (HORIZON MIRACLE)</span>
    <span><strong>Fleet Corpus:</strong> 5 Type-60 Ferries (62 days)</span>
    <span><strong>Built Artifact:</strong> ais_gap_cone_r6.html ({out_r6_size})</span>
    <span><strong>Runtime:</strong> Zero-CDN · Pure H3 Res-6 / Res-8</span>
  </div>
</div>

<div class="kpi-strip">
  <div class="kpi-box gold">
    <div class="kpi-num">201,060</div>
    <div class="kpi-lbl">AIS pings across 5 Type-60 ferries<br/>(62 daily CSVs, Dec 2026–Jan 2027)</div>
  </div>
  <div class="kpi-box purple">
    <div class="kpi-num">132,110</div>
    <div class="kpi-lbl">Directed Type-60 Markov hops<br/>(IMO subset: 38,982 hops)</div>
  </div>
  <div class="kpi-box blue">
    <div class="kpi-num">6,919 / 7,102</div>
    <div class="kpi-lbl">Res-6 water cells (full BBOX)<br/>&amp; Res-8 lane cells indexed</div>
  </div>
  <div class="kpi-box">
    <div class="kpi-num">{pp['mean']:.2f} ms</div>
    <div class="kpi-lbl">Python mean latency / vessel<br/>(94.4%–95.0% @ 90% containment)</div>
  </div>
</div>

<div class="toc">
  <div class="toc-title">Table of Contents</div>
  <div class="toc-grid">
    <div class="toc-item"><code>§1</code><span>Functional PRD &amp; Interactive Parity Checklist</span></div>
    <div class="toc-item"><code>§6</code><span>Verbatim Code — Shared Helpers (<code>build_gap_cone.py</code>)</span></div>
    <div class="toc-item"><code>§2</code><span>Mathematical &amp; Algorithmic Specification</span></div>
    <div class="toc-item"><code>§7</code><span>Verbatim Code — 3-Tier Engine (<code>build_gap_cone_r6.py</code>)</span></div>
    <div class="toc-item"><code>§3</code><span>Palantir Foundry Architecture &amp; Porting Guide</span></div>
    <div class="toc-item"><code>§8</code><span>Verbatim Code — Interactive UI (<code>template_r6.html</code>)</span></div>
    <div class="toc-item"><code>§4</code><span>Reference Data Inventory &amp; JSON Contract</span></div>
    <div class="toc-item"><code>§9</code><span>Verbatim Benchmarks (<code>compute_benchmarks_r6.json</code>)</span></div>
    <div class="toc-item"><code>§5</code><span>Verified Benchmarks &amp; QA Acceptance Suite</span></div>
    <div class="toc-item"><code>—</code><span>Zero external CDN · Clean copy-pasteable code blocks</span></div>
  </div>
</div>

<div class="callout amber" style="margin-top:12px;">
  <strong>Core Design Principle (Strict Calculated Kinematics):</strong> Reported AIS <code>SOG</code>, <code>COG</code>, and <code>Heading</code> fields are <strong>deliberately ignored</strong> during both model estimation and live inference. Every speed (<code>calc_sog</code>), forward bearing (<code>calc_bearing</code>, <code>0° = N</code> clockwise), turn rate (<code>calc_rot</code>), and 8-sector compass bin (<code>N, NE, E, SE, S, SW, W, NW</code>) is computed strictly from consecutive geodesic <code>(DateTime, LAT, LON)</code> positions.
</div>

<div class="callout">
  <strong>Training &amp; Evaluation Fleet:</strong> {vessels_html}. Non-Type-60 vessels (e.g., <code>STRAIT FALCON</code>, Type 40) are excluded from the Type-60 peer corpus.
</div>

<!-- ==================== SECTION 1 ==================== -->
<div class="page-break"></div>
<h2><span class="sec-num">§1</span>Functional PRD &amp; Interactive Parity Checklist</h2>
<p>Every interaction in the standalone prototype (<code>ais_gap_cone_r6.html</code>) is specified below as a strict acceptance contract. The Palantir Foundry recreation (Workshop Custom Widget or Embedded Ontology App) must preserve all controls, visual states, and edge-case behaviors 1:1.</p>

<h3>1.1 — 3-Layer Concentric Funnel &amp; Independent Layer Toggles</h3>
<table>
  <thead>
    <tr><th style="width:24%;">Layer Label (Exact UI Copy)</th><th style="width:18%;">Visual Encoding</th><th style="width:32%;">When Visible / Outline Behavior</th><th style="width:26%;">Live Count Badge &amp; Empty State</th></tr>
  </thead>
  <tbody>
    <tr>
      <td><strong><code>L1 · Kinematics (reachable fan)</code></strong></td>
      <td><span class="swatch" style="background:#222a4a;"></span>Slate-navy fill <code>#222a4a</code>, <code>#0c101d</code> hairline border</td>
      <td>Giant physically reachable water fan (<code>±55°</code>, <code>1.18× effSog</code>, water-masked). Only when <strong>both L2 &amp; L3 have 0 cells</strong> (e.g., <code>S7</code>), overlays soft sky-blue DR gradient + sky-blue outline (<code>rgba(125,211,252,0.88)</code>, <code>1.5px</code>) on 50% core.</td>
      <td><code>&lt;N&gt; cells</code> (active interval or cumulative union)</td>
    </tr>
    <tr>
      <td><strong><code>L2 · Same Vessel Type routes (narrow)</code></strong></td>
      <td><span class="swatch" style="background:#8b5cf6;"></span>Violet → rose-coral ramp (<code>typeCorridorColor</code>)</td>
      <td>Peer Type-60 corridor cells whenever <code>zT_eff · gT &gt; 0.05</code>. Always renders violet/rose in both <code>Active Wave</code> and <code>Cumulative 3h</code> (never gold). Only when <strong>IMO genuinely has 0 cells</strong> (e.g., <code>S6</code>, <code>Day 1</code> — <em>not</em> when L3 is manually unchecked), draws lavender outline (<code>rgba(216,180,254,0.85)</code>, <code>1.5px</code>) on top 50% cells.</td>
      <td><code>&lt;N&gt; cells</code>; row gets <code>.is-empty</code> (opacity <code>0.48</code>) when <code>0</code></td>
    </tr>
    <tr>
      <td><strong><code>L3 · IMO hot-spots (this ship)</code></strong></td>
      <td><span class="swatch" style="background:#f5b963;"></span>Gi* Gold or Crimson Peak ramp + crisp white outline</td>
      <td>Target vessel's personal corridor cells when <code>w_imo ≥ 0.05</code>. Draws gold/crimson fill + white outline (<code>rgba(255,255,255,0.95)</code>, <code>1.8px</code>) on 50% core (<code>imo_hot</code>). Unchecking L3 removes <strong>both</strong> fills and white outlines cleanly with zero fallback redraw onto L2.</td>
      <td><code>&lt;N&gt; (&lt;H&gt; hot)</code> or <code>0 (no IMO)</code> dimmed when empty</td>
    </tr>
  </tbody>
</table>

<h3>1.2 — Controls, Modes &amp; Telemetry HUD Parity</h3>
<table>
  <thead>
    <tr><th style="width:24%;">Control / Widget</th><th style="width:22%;">Options / Default</th><th style="width:54%;">Exact Interactive Behavior</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>2×2 KPI Grid + Info Cards</strong></td><td>Lead Tier · Hot-Spot Cells · 90% Containment · Navigable R6 Cells</td><td>Each card has a circular <code>i</code> button (<code>aria-expanded</code>) opening an inline explanation drawer (<code>#kpiInfoBox</code>) with close <code>✕</code>. <code>90% Containment</code> swaps to hit-check (<code>IN 50%</code> / <code>IN 90%</code> / <code>MISS</code>) on <code>S6/S7</code> and <code>LIVE</code> on free water pins.</td></tr>
    <tr><td><strong>Live 3-Tier Credibility Bar</strong></td><td>IMO / Type 60 / DR (%)</td><td>Horizontal stacked bar transitioning smoothly (<code>width 0.25s</code>) showing live normalized weights <code>w_imo</code> (gold <code>#f5b963</code>), <code>w_type</code> (violet <code>#a78bfa</code>), <code>w_dr</code> (sky <code>#38bdf8</code>).</td></tr>
    <tr><td><strong>Vessel Data Maturity</strong></td><td><code>Day 1 (0)</code> · <code>Week 1</code> · <code>Day 60</code> (default)</td><td>Scales IMO historical support by <code>0.0</code>, <code>0.08</code>, or <code>1.0</code>. Recomputes active scenario, on-route ping, or free water pin immediately without resetting pan/zoom.</td></tr>
    <tr><td><strong>Interval Scrubber &amp; Playback</strong></td><td><code>15, 30, 45, 60, 90, 120, 150, 180m</code> (default <code>T+60m</code>, <code>value=3</code>)</td><td>Native range input synced with <code>--control-value</code> CSS progress fill. <code>▶ Play Wave</code> steps through all 8 intervals at <code>650 ms/step</code> via <code>requestAnimationFrame</code>.</td></tr>
    <tr><td><strong>Aggregation Mode</strong></td><td><code>Active Wave</code> (default) · <code>Cumulative 3h</code></td><td><code>Active Wave</code> renders the selected horizon <code>tIdx</code>. <code>Cumulative 3h</code> aggregates per-layer maxima/unions (<code>bundle.cumLayers</code>) across all 8 intervals while keeping L1/L2/L3 toggles fully independent.</td></tr>
    <tr><td><strong>Color Ramp</strong></td><td><code>Gi* Gold</code> (default) · <code>Crimson Peak</code></td><td>Switches log-scaled L3 heat ramp and sidebar legend bar. Gold: <code>#262e52 → #5b3e96 → #9e477c → #de6f4e → #f7c96b</code>. Crimson: <code>#262e52 → #633580 → #b83254 → #e63939 → #ff6b5c</code>.</td></tr>
    <tr><td><strong>7 Curated Scenarios</strong></td><td><code>S1–S5</code> (Osaka) + <code>S6</code> (Hakata) + <code>S7</code> (SW 220°)</td><td>Defaults to <strong><code>S2</code></strong> (Korea Strait Open Water @ <code>T+60m</code>) so all 3 concentric layers appear nested immediately. Selecting a scenario fits camera to the cone. Edge banners appear automatically on <code>S6</code> (violet) and <code>S7</code> (sky-blue).</td></tr>
    <tr><td><strong>Hover Tooltip &amp; Callout</strong></td><td>Pointer move over cone</td><td>Floating card shows <code>H3 Index</code>, <code>R6</code>, <code>Zone</code> (<code>50% CORE</code> / <code>3H CONE</code>), <strong><code>Min ETA</code></strong> (only min ETA, no avg/max), <code>Posterior P</code>, and <code>DR / IMO / T60</code> breakdown. Peak callout hides if all 3 layers are unchecked.</td></tr>
    <tr><td><strong>Top-Right Tools</strong></td><td><code>Markov / ML Guide ↗</code> · <code>Benchmarks</code> · <code>+</code> · <code>−</code> · <code>Route</code></td><td><code>Benchmarks</code> toggles drawer displaying Python single-pass latency, corpus hop counts, 1-core fleet scaling, and 8-interval containment table.</td></tr>
  </tbody>
</table>

<h3>1.3 — Click-Anywhere-on-Water Free Pin Sandbox</h3>
<ul>
  <li><strong>Priority Hit-Testing on Canvas Click (<code>mouseup</code> when <code>!dragMoved</code>):</strong>
    <ol>
      <li>If within <strong><code>14 px</code></strong> of an eligible ping along the dashed Busan → Osaka route, snap to that historical ping (<code>loadCustomPing</code>) and run full live 3-tier JS inference.</li>
      <li>Otherwise project click to <code>(lat, lon)</code> and call <code>findNearestWaterC6(lat, lon, 4.5 NM)</code>.</li>
      <li>If <strong>no water cell</strong> is within <code>4.5 NM</code> (land or outside grid), show transient top pill toast (<code>"Land or outside grid — click on water to drop a pin"</code>) for <code>1800 ms</code>.</li>
      <li>If <strong>on water</strong>, drop a free vessel pin (<code>loadFreePoint</code>), draw a crisp <strong><code>20 px</code> directional heading arrow</strong> along <code>calc_brg</code> (suppressing any fake dashed past track), compute live 3-tier inference with <code>k ≤ 2</code> ring buffer, and open the bottom-left <strong>Free Pin Control Bar</strong>.</li>
    </ol>
  </li>
  <li><strong>Free Pin Control Bar (<code>#freePinBar</code>):</strong> Displays exact <code>lat°N, lon°E</code> coordinates, live ring status badge (<code>ON LANE (k=0)</code>, <code>LANE BUFFER (k=1)</code> / <code>(k=2)</code>, or <code>OPEN WATER · DR</code>), 8 compass-bin preset buttons (<code>N, NE, E, SE, S, SW, W, NW</code>), continuous <code>HDG</code> slider (<code>0–359°</code>), continuous <code>SOG</code> slider (<code>4–24 kt</code>, step <code>0.5</code>), and <code>×</code> button to return to <code>S2</code>.</li>
</ul>

<h3>1.4 — UI &amp; Visual Design System Tokens</h3>
<div class="two-col">
  <div class="callout" style="margin:0;">
    <strong>Solid Grounded Sidebar (382 px fixed):</strong>
    Flush against viewport left edge (<code>margin: 0; border-radius: 0;</code>), matte solid surface <code>#0c101d</code>, hairline divider <code>border-right: 1px solid rgba(255,255,255,0.09)</code>. Scenario cards use tactile horizontal motion: resting <code>translateX(0)</code> → hover <code>translateX(6px)</code> + accent glow → active <code>translateX(4px)</code> → active-hover <code>translateX(8px)</code>; icon box scales <code>1.1×</code> with <code>1°</code> tilt on hover.
  </div>
  <div class="callout" style="margin:0;">
    <strong>Zero-UI Basemap &amp; CSP Hygiene:</strong>
    Matte midnight canvas (<code>#0c101d</code>) with ghost GSHHG coastlines (<code>fill #11172a</code>, <code>stroke rgba(255,255,255,0.085)</code>). Zero external tile servers, zero CDN scripts, and zero API key inputs/badges anywhere in the UI. If pairing with an external basemap in Foundry, isolate keys headlessly in a dedicated <code>MapConfig</code> module (URL param → <code>localStorage</code> → constant).
  </div>
</div>

<!-- ==================== SECTION 2 ==================== -->
<div class="page-break"></div>
<h2><span class="sec-num">§2</span>Mathematical &amp; Algorithmic Specification</h2>

<h3>2.1 — Strictly Calculated Geodesic Kinematics</h3>
<p>Consecutive AIS observations <code>p[i-1]</code>, <code>p[i]</code>, <code>p[i+1]</code> for each vessel are sorted by UTC timestamp. Duplicate/burst intervals (<code>dt ≤ 0</code>) are guarded. Using Earth radius <code>R = 3440.065 NM</code>:</p>
<div class="formula-box">
<span class="hl">calc_sog(i)</span>     = haversine_nm(lat[i-1], lon[i-1], lat[i], lon[i]) / (dt_sec / 3600)<br/>
<span class="hl">calc_bearing(i)</span> = atan2(sin(Δλ)·cos(φ₂), cos(φ₁)·sin(φ₂) − sin(φ₁)·cos(φ₂)·cos(Δλ))  mod 360°   <span style="color:#94a3b8;">(0° = N clockwise)</span><br/>
<span class="hl">calc_rot(i)</span>     = circ_diff(calc_bearing(i), calc_bearing(i-1)) / (dt_sec / 60)          <span style="color:#94a3b8;">(deg/min)</span><br/>
<span class="hl">bearing_bin_8</span>   = floor(((calc_bearing + 22.5) mod 360) / 45) mod 8                       <span style="color:#94a3b8;">→ [N, NE, E, SE, S, SW, W, NW]</span>
</div>
<p>For the Markov transition graph, consecutive pings inside the same Res-8 cell collapse until a cell transition <code>prev_c8 → cur_c8 → next_c8</code> occurs (filtering stationary port dwells). Only moving hops (<code>calc_sog ≥ 1.0 kt</code>) contribute to <code>mk2[(prev_c8, cur_c8)]</code> and <code>mk1b[(cur_c8, bin_8)]</code> counts. Mean circular lane bearings (<code>lbc</code> per cell, <code>lbb</code> per cell+bin) are accumulated via <code>atan2(Σ sin θ, Σ cos θ)</code>.</p>

<h3>2.2 — Directed 2nd-Order Markov Propagation &amp; Single-Pass Res-6 Rollup</h3>
<ul>
  <li><strong>Why 2nd-Order Directed States?</strong> A 1st-order chain <code>P(next | cur)</code> pools outbound Busan→Osaka and inbound Osaka→Busan voyages together, causing probability mass to bounce backward at <code>T+45m+</code>. Conditioning on <code>(prev_c8, cur_c8)</code> preserves travel direction and raised 50% containment from ~0% to <strong>&gt;90%</strong>.</li>
  <li><strong>Step Mapping:</strong> Average Res-8 center-to-center hop spacing is <code>HOP_DIST_NM_RES8 = 0.50 NM</code>. For horizon <code>t</code> minutes and <code>eff_sog = max(calc_sog, 3.0)</code>, snapshot step is <code>max(1, round((eff_sog · t/60) / 0.50))</code>. A single forward pass runs to <code>maxSteps</code> (at <code>T+180m</code>) and snapshots all 8 horizons.</li>
  <li><strong>Transition Fallback &amp; Diffusion:</strong> Look up <code>mk2[(pc, cc)]</code>; if absent, fall back to <code>mk1b[(cc, bb)]</code> (then <code>bb ± 1</code>). Apply <code>spread_frac = 0.06</code> lateral diffusion across non-backtracking water Res-8 neighbors (<code>nbrs8[cc] \\ {{pc}}</code>). Prune tiny states (<code>mass &lt; 0.0005</code>); if frontier exceeds <code>360</code> states, retain top <code>260</code> and renormalize.</li>
  <li><strong>Res-6 Rollup:</strong> At each target horizon step, sum Res-8 state probabilities into their Res-6 parent via <code>p8to6[cur_c8]</code> (~<code>36 km²</code> cells).</li>
</ul>

<h3>2.3 — 3-Tier Credibility Blend, Heading Gate &amp; <code>k = 2</code> Res-6 Ring Buffer</h3>
<div class="formula-box">
<span class="hl">Time-Decay Prior:</span>      a_time(t)  = α_max · (1 − exp(−t / τ))         <span style="color:#94a3b8;">α_max = 0.80, τ = 12.0 min</span><br/>
<span class="hl">Credibility Factor:</span>    Z_tier     = sup_tier / (sup_tier + K_tier)    <span style="color:#94a3b8;">K_IMO = 5.0, K_TYPE = 5.0</span><br/>
<span class="hl">Heading Gate:</span>          g(Δθ)      = exp(−(|Δθ| / σ)²)                 <span style="color:#94a3b8;">σ = 35.0°, Δθ = circ_diff(calc_brg, lane_brg)</span><br/>
<span class="hl">Ring Buffer Decay:</span>     d(k)       = [1.00 (k=0), 0.65 (k=1), 0.30 (k=2), 0.00 (k≥3)]<br/>
<span class="hl">1h On-Track Memory:</span>    m_tier     = Σ(exp(−age/30m)·g_q·d(k_q)) / Σ(exp(−age/30m))  <span style="color:#94a3b8;">(last 60m moving pings)</span><br/>
<span class="hp">Tier 1 (IMO):</span>          w_imo(t)   = a_time(t) · (Z_imo · d(k_imo)) · g_imo · m_imo<br/>
<span class="hp">Tier 2 (Type 60):</span>      w_type(t)  = max(0, a_time(t) − w_imo(t)) · (Z_type · d(k_type)) · g_type · m_type<br/>
<span class="hb">Tier 3 (DR Physics):</span>   w_dr(t)    = max(0, 1 − w_imo(t) − w_type(t))<br/>
<span class="hl">Posterior @ Res-6:</span>     P(c6, t)   = normalize_water( w_dr·P_dr(c6,t) + w_imo·P_imo(c6,t) + w_type·P_type(c6,t) )
</div>
<p><strong>Buffered Seed Selection (<code>_find_tier_seed_in_buffer</code> / <code>findTierSeedInBuffer</code>):</strong></p>
<ol>
  <li><strong>On-cell check (<code>k = 0</code>):</strong> If <code>start_c8 ≥ 0</code> has support in exact bin <code>bb</code> or <code>bb ± 1</code> and <code>g &gt; 0.05</code>, lock seed at <code>k = 0</code> (<code>decay = 1.00</code>).</li>
  <li><strong>BFS over Res-6 neighbors (<code>H6.nbrs</code>) for <code>k = 0, 1, 2</code>:</strong> Evaluate every <code>c8</code> inside <code>c6_to_c8s[ci6]</code>. For <strong>buffered rings <code>k ≥ 1</code></strong>, enforce three strict anti-bleed guards:
    <ul>
      <li><strong>Same or adjacent compass bin (<code>bb ± 1</code>)</strong> to eliminate <code>22.5° + 45°·k</code> seam cliffs</li>
      <li><strong>Minimum corridor support: <code>sup ≥ 3</code> hops</strong> (rejects isolated 1–2 hop noise blips)</li>
      <li><strong>Tight heading alignment: <code>|Δθ| ≤ 30.0°</code></strong> (prevents cross-heading lanes like Osaka SE <code>129°</code> from bleeding into Hakata S <code>167°</code>)</li>
    </ul>
  </li>
  <li>Score qualifying candidates by <code>sup · g</code> (tie-break by closest geodesic distance). Return immediately on the smallest ring <code>k</code> with a match. If none found within <code>k ≤ 2</code>, return <code>k = 99</code> (<code>decay = 0.00</code>, pure DR).</li>
  <li><strong>Layer Display Gates:</strong> Propagate tier only if <code>Z_eff · g &gt; 0.02</code>. Render <code>L2</code> cells when <code>Z_type_eff · g_type &gt; 0.05</code> (cell mass <code>≥ 0.004</code>). Render <code>L3</code> cells when <code>w_imo ≥ 0.05</code> (cell mass <code>≥ 0.005</code>).</li>
</ol>

<h3>2.4 — Anisotropic Dead Reckoning, Reachable Fan &amp; GSHHG Land Mask</h3>
<ul>
  <li><strong>Anisotropic DR Gaussian (<code>computeDR6</code>):</strong> Forward project mean position by <code>d_nm = eff_sog · (t/60)</code> (applying turn-rate lead <code>0.5 · calc_rot · min(t, 8)</code> for <code>t ≤ 15m</code> when <code>|calc_rot| &gt; 0.3</code>). Along-track std <code>σ_a = max(1.0, 0.16·d_nm + 0.14·√t)</code>; cross-track std <code>σ_c = max(0.85, 0.24·d_nm + 0.18·√t)</code>; evaluate <code>exp(-(al²/(2σ_a²) + cr²/(2σ_c²)))</code> over bucketed water cells where <code>q ≤ 5.0</code>.</li>
  <li><strong>Kinematic Reachable Fan (<code>kinematicFanR6</code>):</strong> All water Res-6 cells within radius <code>max(5.5, 1.18 · eff_sog · (t/60))</code> NM and either within <code>4.0 NM</code> or bearing within <code>±55°</code> of <code>calc_brg</code>.</li>
  <li><strong>GSHHG Coastline Mask (<code>LandMask</code>):</strong> <code>gshhs_f_L1_east_asia.geojson</code> clipped to <code>MASK_BBOX (32.0–36.2°N, 127.8–136.4°E)</code> via Sutherland-Hodgman, Douglas-Peucker simplified (<code>0.0012°</code> mask / <code>0.0025°</code> render), indexed into <code>0.1°</code> spatial buckets with ray-casting point-in-polygon. A Res-6 cell is masked land if its center is land <em>or</em> <code>≥ 4</code> of 6 vertices are land (retaining navigable coastal cells with <code>c_land == 0</code> and <code>&lt; 5</code> land corners).</li>
</ul>

<!-- ==================== SECTION 3 ==================== -->
<div class="page-break"></div>
<h2><span class="sec-num">§3</span>Palantir Foundry Architecture &amp; Porting Guide</h2>

<h3>3.1 — End-to-End Foundry Reference Architecture</h3>
<div class="diagram-box">
  <svg viewBox="0 0 760 225" width="100%" xmlns="http://www.w3.org/2000/svg" style="display:block;font-family:'Segoe UI',system-ui,sans-serif;">
    <defs>
      <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
        <path d="M 0 1 L 10 5 L 0 9 z" fill="#475569"/>
      </marker>
    </defs>
    <!-- Bronze -->
    <rect x="8" y="18" width="136" height="82" rx="6" fill="#fef3c7" stroke="#d97706" stroke-width="1.5"/>
    <text x="76" y="37" text-anchor="middle" font-size="9.5" font-weight="700" fill="#92400e">BRONZE (Raw Ingest)</text>
    <text x="76" y="54" text-anchor="middle" font-size="8" font-family="Consolas,monospace" fill="#1e293b">bronze_ais_pings</text>
    <text x="76" y="68" text-anchor="middle" font-size="7.2" fill="#475569">Append-only AIS CSV/Kafka</text>
    <text x="76" y="80" text-anchor="middle" font-size="7.2" fill="#475569">Dedup by hash ping_id</text>
    <!-- Reference -->
    <rect x="8" y="120" width="136" height="86" rx="6" fill="#e0f2fe" stroke="#0284c7" stroke-width="1.5"/>
    <text x="76" y="139" text-anchor="middle" font-size="9.2" font-weight="700" fill="#075985">REFERENCE DATASETS</text>
    <text x="76" y="155" text-anchor="middle" font-size="7.4" font-family="Consolas,monospace" fill="#1e293b">ref_h3_r6_water_univ</text>
    <text x="76" y="168" text-anchor="middle" font-size="7.4" font-family="Consolas,monospace" fill="#1e293b">ref_h3_r8_lane_lookup</text>
    <text x="76" y="181" text-anchor="middle" font-size="7.2" fill="#475569">GSHHG coastal polygons</text>
    <text x="76" y="193" text-anchor="middle" font-size="7.2" fill="#475569">NGA WPI port labels</text>
    <!-- Silver -->
    <rect x="174" y="18" width="148" height="82" rx="6" fill="#e2e8f0" stroke="#475569" stroke-width="1.5"/>
    <text x="248" y="37" text-anchor="middle" font-size="9.5" font-weight="700" fill="#0f172a">SILVER (PySpark Transform)</text>
    <text x="248" y="54" text-anchor="middle" font-size="7.8" font-family="Consolas,monospace" fill="#1e293b">silver_ais_kinematics</text>
    <text x="248" y="68" text-anchor="middle" font-size="7.2" fill="#475569">Geodesic calc_sog, calc_brg,</text>
    <text x="248" y="80" text-anchor="middle" font-size="7.2" fill="#475569">calc_rot, bin_8, h3_r8, h3_r6</text>
    <text x="248" y="92" text-anchor="middle" font-size="6.8" fill="#dc2626">(Reported COG/SOG ignored)</text>
    <!-- Gold -->
    <rect x="354" y="14" width="174" height="114" rx="6" fill="#ede9fe" stroke="#7c3aed" stroke-width="1.5"/>
    <text x="441" y="33" text-anchor="middle" font-size="9.5" font-weight="700" fill="#5b21b6">GOLD (Markov Count Tables)</text>
    <text x="441" y="50" text-anchor="middle" font-size="7.4" font-family="Consolas,monospace" fill="#1e293b">gold_markov_imo_mk2</text>
    <text x="441" y="63" text-anchor="middle" font-size="7.4" font-family="Consolas,monospace" fill="#1e293b">gold_markov_imo_mk1b</text>
    <text x="441" y="76" text-anchor="middle" font-size="7.4" font-family="Consolas,monospace" fill="#1e293b">gold_markov_type_mk2</text>
    <text x="441" y="89" text-anchor="middle" font-size="7.4" font-family="Consolas,monospace" fill="#1e293b">gold_markov_type_mk1b</text>
    <text x="441" y="106" text-anchor="middle" font-size="7.1" fill="#4c1d95">Incremental daily hop counts</text>
    <text x="441" y="118" text-anchor="middle" font-size="7.1" fill="#4c1d95">(90–180d rolling window)</text>
    <!-- Ontology -->
    <rect x="354" y="144" width="174" height="62" rx="6" fill="#dcfce7" stroke="#16a34a" stroke-width="1.5"/>
    <text x="441" y="162" text-anchor="middle" font-size="9.2" font-weight="700" fill="#166534">ONTOLOGY / FUNCTIONS</text>
    <text x="441" y="177" text-anchor="middle" font-size="7.4" font-family="Consolas,monospace" fill="#1e293b">Vessel · AisGapSnapshot</text>
    <text x="441" y="191" text-anchor="middle" font-size="7.2" fill="#166534">computeGapCone() TS/Py Function</text>
    <!-- Workshop Widget -->
    <rect x="562" y="28" width="190" height="162" rx="6" fill="#0c101d" stroke="#f5b963" stroke-width="2"/>
    <text x="657" y="49" text-anchor="middle" font-size="9.5" font-weight="700" fill="#f5b963">WORKSHOP CUSTOM WIDGET</text>
    <text x="657" y="64" text-anchor="middle" font-size="7.4" fill="#cbd5e1">React/TS Wrapper (CSP-Safe)</text>
    <rect x="576" y="74" width="162" height="58" rx="4" fill="#172038" stroke="#334155"/>
    <text x="657" y="90" text-anchor="middle" font-size="7.3" font-family="Consolas,monospace" fill="#f8fafc">Canvas H3 Res-6 Renderer</text>
    <text x="657" y="103" text-anchor="middle" font-size="7" fill="#a78bfa">L1 Fan → L2 Type → L3 IMO</text>
    <text x="657" y="116" text-anchor="middle" font-size="7" fill="#7dd3fc">k=2 Buffer + Live JS Engine</text>
    <text x="657" y="149" text-anchor="middle" font-size="7.1" fill="#94a3b8">In: selectedImo, gapMin, matMode</text>
    <text x="657" y="162" text-anchor="middle" font-size="7.1" fill="#94a3b8">Out: clickedLatLon, kRing, peakH3</text>
    <text x="657" y="177" text-anchor="middle" font-size="6.8" fill="#f5b963">Zero external network / tile calls</text>
    <!-- Arrows -->
    <line x1="144" y1="59" x2="174" y2="59" stroke="#475569" stroke-width="1.5" marker-end="url(#arr)"/>
    <line x1="322" y1="59" x2="354" y2="59" stroke="#475569" stroke-width="1.5" marker-end="url(#arr)"/>
    <line x1="144" y1="163" x2="354" y2="172" stroke="#0284c7" stroke-width="1.3" stroke-dasharray="4 3" marker-end="url(#arr)"/>
    <line x1="144" y1="150" x2="248" y2="100" stroke="#0284c7" stroke-width="1.2" stroke-dasharray="3 3" marker-end="url(#arr)"/>
    <line x1="441" y1="128" x2="441" y2="144" stroke="#7c3aed" stroke-width="1.5" marker-end="url(#arr)"/>
    <line x1="528" y1="70" x2="562" y2="85" stroke="#7c3aed" stroke-width="1.5" marker-end="url(#arr)"/>
    <line x1="528" y1="172" x2="562" y2="145" stroke="#16a34a" stroke-width="1.5" marker-end="url(#arr)"/>
  </svg>
</div>

<h3>3.2 — Foundry Medallion Dataset &amp; Ontology Schemas</h3>
<table>
  <thead>
    <tr><th style="width:27%;">Dataset / Object Type</th><th style="width:17%;">Primary Key</th><th style="width:56%;">Key Columns &amp; Notes</th></tr>
  </thead>
  <tbody>
    <tr><td><code>bronze_ais_pings</code></td><td><code>ping_id</code></td><td><code>DateTime</code> (UTC), <code>LAT</code>, <code>LON</code>, <code>SOG</code>, <code>COG</code>, <code>Heading</code>, <code>Name</code>, <code>IMO</code>, <code>Type</code>, <code>Status</code>, <code>ping_id</code> (deterministic raw hash). Retain raw reported fields for audit only.</td></tr>
    <tr><td><code>silver_ais_kinematics</code></td><td><code>ping_id</code></td><td><code>vessel_id</code> (IMO), <code>vessel_type</code>, <code>ts_utc</code>, <code>lat</code>, <code>lon</code>, <code>h3_r8</code>, <code>prev_h3_r8</code>, <code>h3_r6</code>, <code>calc_sog</code>, <code>calc_bearing</code>, <code>calc_rot</code>, <code>bin_8</code> (0–7), <code>is_moving</code> (<code>calc_sog ≥ 1.0</code>).</td></tr>
    <tr><td><code>gold_markov_imo_mk2</code></td><td><code>(imo, prev_c8, cur_c8)</code></td><td><code>next_c8</code>, <code>hop_count</code>, <code>prob</code> (normalized per <code>(imo, prev_c8, cur_c8)</code>). Directed 2nd-order personal vessel transitions.</td></tr>
    <tr><td><code>gold_markov_imo_mk1b</code></td><td><code>(imo, cur_c8, bin_8)</code></td><td><code>next_c8</code>, <code>hop_count</code>, <code>prob</code>, <code>total_sup</code>, <code>lane_brg_bin</code> (circular mean). Used for credibility <code>Z_imo</code>, heading gate, and <code>k ≤ 2</code> seed lookup.</td></tr>
    <tr><td><code>gold_markov_type_mk2</code><br/><code>gold_markov_type_mk1b</code></td><td><code>(vessel_type, ...)</code></td><td>Identical schema keyed by <code>vessel_type</code> (e.g., <code>"60"</code>) aggregating all peer ships of that class. Powers Day-1 ships &amp; new-port diversions (<code>S6</code>).</td></tr>
    <tr><td><code>ref_h3_r6_water_universe</code></td><td><code>h3_r6</code></td><td><code>lat</code>, <code>lon</code>, <code>is_land</code> (0/1), <code>verts_scaled_json</code> (6 vertices × <code>1e5</code>), <code>nbrs_r6_json</code> (adjacent Res-6 index array for BFS <code>k=0..2</code> buffer).</td></tr>
    <tr><td><code>ref_h3_r8_lane_lookup</code></td><td><code>h3_r8</code></td><td><code>parent_r6</code>, <code>lat</code>, <code>lon</code>, <code>is_land</code>, <code>nbrs_r8_water_json</code> (non-land Res-8 ring-1 neighbors for <code>0.06</code> lateral diffusion).</td></tr>
    <tr><td><code>Vessel</code> (Ontology Object)</td><td><code>imo</code></td><td><code>name</code>, <code>vessel_type</code>, <code>last_ts_utc</code>, <code>last_lat</code>, <code>last_lon</code>, <code>last_calc_sog</code>, <code>last_calc_brg</code>, <code>last_h3_r8</code>, <code>imo_hop_total</code>. Bind to Workshop selection variable.</td></tr>
  </tbody>
</table>

<h3>3.3 — Workshop Custom Widget Deployment &amp; Execution Tradeoff</h3>
<ul>
  <li><strong>Strict CSP Compliance:</strong> Workshop Custom Widgets run inside a sandboxed iframe that blocks external CDN scripts and external tile servers. Port <code>template_r6.html</code> as a React/TypeScript custom widget bundle (canvas renderer + pre-clipped GSHHG <code>land_rings</code> JSON + inline CSS tokens — zero external URLs).</li>
  <li><strong>Workshop Variable Bindings (<code>@osdk/workshop-widget-api</code>):</strong>
    <ul>
      <li><strong>Inputs:</strong> <code>selectedVesselImo</code> (string), <code>gapMinutes</code> (number: <code>15–180</code>), <code>maturityMode</code> (<code>"day1" | "wk1" | "full"</code>), <code>aggregationMode</code> (<code>"active" | "cum"</code>).</li>
      <li><strong>Outputs:</strong> <code>clickedLat</code>, <code>clickedLon</code>, <code>activeKRing</code> (<code>0, 1, 2, 99</code>), <code>peakH3R6</code>, <code>leadTier</code> (<code>"IMO" | "Type 60" | "DR"</code>).</li>
    </ul>
  </li>
  <li><strong>Compute Placement Options:</strong>
    <ul>
      <li><strong>Option A — Live Browser JS (Recommended for Single-Vessel Interactive Focus):</strong> Load compact vessel-type Markov tables via OSDK / dataset JSON (<code>~1.5–3 MB</code> compressed for a regional theater) and run <code>computeLive3TierAt()</code> directly in the widget (<code>~12–20 ms</code> interactive slider/click updates, zero backend round-trip).</li>
      <li><strong>Option B — Foundry Function / Python Transform (Fleet-Wide Batch):</strong> Wrap <code>ThreeTierR6Engine.compute()</code> in a Python Function or scheduled Transform. Single-core throughput is <code>~33.6 ms/pt</code> (<code>100</code> vessels in <code>3.4 s</code>; <code>1,000</code> vessels in <code>33.6 s</code>). Pre-store only <em>stale/gapped</em> vessels or high-priority watchlists.</li>
    </ul>
  </li>
  <li><strong>Offline Considerations (Embedded Ontology Apps):</strong> If deploying offline via Palantir's Embedded Ontology Application (<code>@palantir/lohi-ts</code>), note CSP requires <code>'wasm-unsafe-eval'</code> for local DuckDB/WASM execution, and large global vector files should stay pre-clipped to the operational AOI.</li>
</ul>

<h3>3.4 — Sustainment &amp; "Retraining" Playbook</h3>
<p>This model is a <strong>non-parametric empirical transition counter</strong> — there is no GPU training job or gradient descent. "Training" is simply aggregating directed H3 Res-8 hop counts in SQL/PySpark:</p>
<ul>
  <li><strong>Daily Incremental Build:</strong> Append new <code>silver_ais_kinematics</code> moving hops into <code>gold_markov_*</code> every 24h (runtime: seconds in Spark/DuckDB).</li>
  <li><strong>Automatic Self-Improvement:</strong> As a vessel accumulates pings, <code>Z_imo = sup / (sup + 5)</code> smoothly ramps trust from <code>0 → 1</code> automatically with zero manual weight edits.</li>
  <li><strong>Seasonal Drift Hygiene:</strong> Maintain a <strong>90–180 day sliding window</strong> (aligned to the lakehouse <code>_180d</code> retention policy) or apply exponential decay (e.g., <code>0.985/day</code>) so defunct routes fade out naturally while core ferry corridors stay sharp.</li>
  <li><strong>Drift Monitoring Alert:</strong> Track rolling 7-day <code>90% containment</code> against new re-acquisition pings; alert if any fleet corridor drops below <strong><code>88%</code></strong> (baseline: <code>94.4%–95.0%</code>).</li>
</ul>

<!-- ==================== SECTION 4 ==================== -->
<div class="page-break"></div>
<h2><span class="sec-num">§4</span>Reference Data Inventory &amp; <code>const DATA</code> JSON Contract</h2>

<h3>4.1 — Payload Contract Passed to <code>template_r6.html</code></h3>
<p>Replace the <code>__AIS_GAP_R6_PAYLOAD__</code> placeholder (or pass as typed React props in Workshop) with a JSON object matching the exact schema below:</p>
<table>
  <thead>
    <tr><th style="width:19%;">Top-Level Key</th><th style="width:27%;">Type / Shape</th><th style="width:54%;">Description &amp; Units</th></tr>
  </thead>
  <tbody>
    <tr><td><code>meta</code></td><td>Object</td><td><code>vessel</code>, <code>imo</code>, <code>vessel_type</code>, <code>bbox [latMin,latMax,lonMin,lonMax]</code>, <code>intervals_min [15..180]</code>, <code>hop_dist_nm (0.5)</code>, <code>default_alpha_max (0.8)</code>, <code>default_tau_min (12.0)</code>, <code>k_cred_imo (5.0)</code>, <code>k_cred_type (5.0)</code>, <code>heading_gate_sigma (35.0)</code>, <code>buffer_max_k (2)</code>, <code>ring_decay [1.0, 0.65, 0.3]</code>, <code>track_lookback_min (60)</code>, <code>track_decay_tau_min (30)</code>, <code>bin_names_8</code>, <code>vertex_scale (100000)</code>, <code>eligible_indices[]</code>.</td></tr>
    <tr><td><code>land_rings</code></td><td><code>[lat, lon][][]</code></td><td>Simplified GSHHG coastline polygons clipped to <code>BBOX</code> for ghost map backdrop rendering.</td></tr>
    <tr><td><code>ports</code></td><td>Object[]</td><td><code>{{ name, lat, lon, size, country, anchor }}</code>. Anchor ports render at all zooms; minor ports appear when <code>camScale ≥ 18000</code>.</td></tr>
    <tr><td><code>voyage</code></td><td>Tuple[][]</td><td><code>[t_iso, epoch_s, lat, lon, calc_sog, calc_brg, calc_rot, i8, pi8, i6]</code> per ping along the target voyage.</td></tr>
    <tr><td><code>h3_6</code></td><td>Object</td><td><code>cells[]</code> (hex IDs), <code>lats[]</code>, <code>lons[]</code>, <code>land[]</code> (0/1), <code>verts[]</code> (12 ints scaled by <code>1e5</code>), <code>nbrs[]</code> (Res-6 neighbor index lists for <code>k≤2</code> BFS).</td></tr>
    <tr><td><code>c8_geo</code></td><td>Object</td><td><code>lats[]</code>, <code>lons[]</code> parallel to <code>p8to6</code> for fast browser click-snapping &amp; tie-break distance.</td></tr>
    <tr><td><code>p8to6</code> / <code>nbrs8</code></td><td><code>int[]</code> / <code>int[][]</code></td><td>Maps each Res-8 index to its parent Res-6 index, and lists non-land adjacent Res-8 indices.</td></tr>
    <tr><td><code>imo_tbl</code> / <code>type_tbl</code></td><td>Object</td><td><code>mk2</code> (<code>"p,c": [[dst,p],...]</code>), <code>mk1b</code> (<code>"c,b": [[dst,p],...]</code>), <code>sup</code> (<code>"c,b": count</code>), <code>lbc</code> (<code>"c": deg</code>), <code>lbb</code> (<code>"c,b": deg</code>).</td></tr>
    <tr><td><code>scenarios</code></td><td>Object[]</td><td>7 curated scenarios (<code>S1–S7</code>), each holding <code>variants.day1</code>, <code>variants.wk1</code>, <code>variants.full</code> with precomputed <code>intervals</code> (<code>15..180</code>) and <code>cumulative</code>.</td></tr>
    <tr><td><code>benchmark</code></td><td>Object</td><td>Full copy of <code>compute_benchmarks_r6.json</code> powering the Benchmarks drawer and KPI containment card.</td></tr>
  </tbody>
</table>

<div class="two-col">
  <div>
    <h3>4.2 — Foundry-Ready Vector PDF References</h3>
    <table>
      <thead><tr><th>Repository Path</th><th style="width:24%;text-align:right;">Size</th></tr></thead>
      <tbody>{ref_pdf_rows}</tbody>
    </table>
  </div>
  <div>
    <h3>4.3 — Source GeoJSON Library (<code>vector_globe/</code>)</h3>
    <table>
      <thead><tr><th>Repository Path</th><th style="width:24%;text-align:right;">Size</th></tr></thead>
      <tbody>{globe_rows}</tbody>
    </table>
  </div>
</div>

<!-- ==================== SECTION 5 ==================== -->
<div class="page-break"></div>
<h2><span class="sec-num">§5</span>Verified Benchmarks &amp; Parity QA Acceptance Suite</h2>

<h3>5.1 — Single-Pass Compute Latency &amp; Fleet Scaling</h3>
<table>
  <thead>
    <tr><th>Metric</th><th>Value</th><th>Stage Breakdown (Mean ms)</th><th>1-Core Fleet Projection</th></tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Python Mean / Median</strong></td>
      <td><code>{pp['mean']:.3f} ms</code> / <code>{pp['p50']:.3f} ms</code></td>
      <td>Markov propagation: <code>{st['markov']:.3f} ms</code></td>
      <td>100 vessels: <strong><code>{fl['100_vessels']} s</code></strong></td>
    </tr>
    <tr>
      <td><strong>Python p95 / Max</strong></td>
      <td><code>{pp['p95']:.3f} ms</code> / <code>{pp['max']:.3f} ms</code></td>
      <td>Anisotropic DR: <code>{st['dr']:.3f} ms</code></td>
      <td>1,000 vessels: <strong><code>{fl['1000_vessels']} s</code></strong></td>
    </tr>
    <tr>
      <td><strong>All Eligible Pings (n={bench['eligible_points']})</strong></td>
      <td><code>{pp['total_all_points_s']:.2f} s</code> total</td>
      <td>Mask &amp; blend: <code>{st['mask']:.3f} ms</code></td>
      <td>10,000 vessels: <strong><code>{fl['10000_vessels']} s</code></strong></td>
    </tr>
  </tbody>
</table>

<h3>5.2 — <code>HORIZON MIRACLE</code> Backtest Containment (Calculated Kinematics Only)</h3>
<table>
  <thead><tr><th>Horizon</th><th>Eligible Pings (n)</th><th>In 50% Core (White)</th><th>In 90% Ring</th><th>Water Purity</th></tr></thead>
  <tbody>{c_rows}</tbody>
</table>

<div class="two-col">
  <div>
    <h3>5.3 — <code>S6</code> Hakata Diversion (Tier-2 Fleet Check)</h3>
    <p style="font-size:7.3pt;color:#475569;">Real <code>EASTERN CAMELLIA</code> leg (<code>34.228°N, 130.120°E</code>, <code>13.02 kt</code>, <code>167.2° S</code>). Must keep <strong><code>w_imo = 0.00</code></strong> (no Osaka bleed).</p>
    <table>
      <thead><tr><th>T+</th><th>w_imo</th><th>w_type</th><th>w_dr</th><th>50%</th><th>90%</th></tr></thead>
      <tbody>{s6_rows}</tbody>
    </table>
  </div>
  <div>
    <h3>5.4 — <code>S7</code> Unseen SW 220° Heading (Tier-3 DR Check)</h3>
    <p style="font-size:7.3pt;color:#475569;">Open-water point (<code>34.324°N, 130.069°E</code>, <code>14.5 kt</code>, <code>220.0° SW</code>). Must stay <strong>100% DR</strong> (<code>sup ≥ 3</code> guard blocks 1-hop noise).</p>
    <table>
      <thead><tr><th>T+</th><th>w_imo</th><th>w_type</th><th>w_dr</th><th>50%</th><th>90%</th><th>Mask</th></tr></thead>
      <tbody>{s7_rows}</tbody>
    </table>
  </div>
</div>

<h3>5.5 — Mandatory Parity QA Acceptance Assertions</h3>
<table>
  <thead><tr><th style="width:24%;">Test Case</th><th style="width:32%;">Input / Action</th><th style="width:44%;">Expected Result (Exact Parity)</th></tr></thead>
  <tbody>
    <tr><td><strong><code>S2 [SE]</code> Nesting</strong></td><td>Default open @ <code>T+60m</code>, <code>Day 60</code></td><td><code>L1_kin = 69 | L2_type = 8 | L3_imo_hot = 2</code>; all 3 layers nested visibly.</td></tr>
    <tr><td><strong><code>L3</code> Toggle Cleanliness</strong></td><td>Uncheck <code>L3 · IMO hot-spots</code> on <code>S2</code></td><td>Gold fills <strong>and</strong> white outlines both disappear; pure violet <code>L2</code> + slate-navy <code>L1</code> remain. Same in <code>Cumulative 3h</code>.</td></tr>
    <tr><td><strong><code>k = 2</code> Buffer Activation</strong></td><td>Free pin <code>(34.2521, 130.0049)</code>, <code>SE 135°</code></td><td>Badge reads <strong><code>LANE BUFFER (k=2)</code></strong>; BOTH <code>IMO</code> (<code>decay=0.30, sup=25, Δθ=2.5°</code>) &amp; <code>TYPE</code> (<code>decay=0.30, sup=148, Δθ=1.2°</code>) activate.</td></tr>
    <tr><td><strong><code>k = 3</code> Pure-DR Cutoff</strong></td><td>Free pin <code>(34.2128, 129.9634)</code>, <code>SE 135°</code></td><td>Badge reads <strong><code>OPEN WATER · DR</code></strong>; returns <code>k = 99, decay = 0.00</code>, <code>w_imo = 0, w_type = 0, w_dr = 1.00</code>.</td></tr>
    <tr><td><strong>Land-Click Rejection</strong></td><td>Click inland over Kyushu / Honshu</td><td>No pin moved; toast displays <code>"Land or outside grid — click on water to drop a pin"</code>.</td></tr>
    <tr><td><strong>JS / Console Hygiene</strong></td><td>Load widget under strict Foundry CSP</td><td><code>0</code> external network requests, <code>0</code> console errors, <code>node --check</code> exit <code>0</code>.</td></tr>
  </tbody>
</table>

<!-- ==================== SECTION 6 ==================== -->
<div class="page-break"></div>
<h2><span class="sec-num">§6</span>Verbatim Source Code — Shared Geo &amp; LandMask Helpers</h2>
<div class="code-meta">D:\\Vibe\\simsim\\ais_gap_cone\\build_gap_cone.py — lines 1–338 + pct() lines 925–930 (of {helpers_total_lines} total lines)</div>
<pre>{esc(helpers_src)}</pre>

<!-- ==================== SECTION 7 ==================== -->
<div class="page-break"></div>
<h2><span class="sec-num">§7</span>Verbatim Source Code — 3-Tier Engine &amp; Payload Builder</h2>
<div class="code-meta">D:\\Vibe\\simsim\\ais_gap_cone\\build_gap_cone_r6.py — complete file verbatim ({len(builder_r6_src.splitlines())} lines, {format_size(BUILD_R6_PY.stat().st_size)})</div>
<pre>{esc(builder_r6_src)}</pre>

<!-- ==================== SECTION 8 ==================== -->
<div class="page-break"></div>
<h2><span class="sec-num">§8</span>Verbatim Source Code — Interactive Frontend Template</h2>
<div class="code-meta">D:\\Vibe\\simsim\\ais_gap_cone\\template_r6.html — complete file verbatim ({len(template_r6_src.splitlines())} lines, {format_size(TEMPLATE_R6_HTML.stat().st_size)})</div>
<pre>{esc(template_r6_src)}</pre>

<!-- ==================== SECTION 9 ==================== -->
<div class="page-break"></div>
<h2><span class="sec-num">§9</span>Verbatim Benchmark Output</h2>
<div class="code-meta">D:\\Vibe\\simsim\\ais_gap_cone\\compute_benchmarks_r6.json — complete file verbatim ({len(bench_raw.splitlines())} lines, {format_size(BENCH_R6_JSON.stat().st_size)})</div>
<pre>{esc(bench_raw)}</pre>

</body>
</html>
"""


def main() -> None:
    SCRATCH_HTML.parent.mkdir(parents=True, exist_ok=True)
    doc = render_html()
    SCRATCH_HTML.write_text(doc, encoding="utf-8")
    print(f"Wrote print HTML: {SCRATCH_HTML} ({format_size(SCRATCH_HTML.stat().st_size)})")

    browser = CHROME_EXE if CHROME_EXE.exists() else EDGE_EXE
    if not browser.exists():
        raise FileNotFoundError("Neither Chrome nor Edge executable was found.")

    if OUT_PDF.exists():
        OUT_PDF.unlink()

    file_url = SCRATCH_HTML.as_uri()
    cmd = [
        str(browser),
        "--headless=new",
        "--disable-gpu",
        "--no-pdf-header-footer",
        f"--print-to-pdf={OUT_PDF}",
        file_url,
    ]
    print("Rendering PDF via:", browser.name)
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if res.returncode != 0 or not OUT_PDF.exists():
        print("STDOUT:", res.stdout)
        print("STDERR:", res.stderr)
        raise RuntimeError(f"PDF export failed with exit code {res.returncode}")

    print(f"SUCCESS: {OUT_PDF} ({format_size(OUT_PDF.stat().st_size)})")


if __name__ == "__main__":
    main()
