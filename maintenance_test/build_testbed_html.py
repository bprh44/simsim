"""Build the standalone, zero-CDN interactive visual testbed HTML.

Outputs:
    D:\\Vibe\\simsim\\maintenance_test\\fleet_maintenance_testbed.html

Embeds:
  * All 8 scenarios (SCEN-00 .. SCEN-07) with compact fleet snapshots
  * Python ground-truth inference & naive baseline results
  * Lightweight Korea Strait / East Asia coastline rings from overlays.data.js
  * A faithful JS mirror of the 4-detector AIS-only inference engine so
    threshold sliders re-run live in the browser with zero network calls.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from inference_engine import (  # noqa: E402
    InferenceConfig,
    run_ais_maintenance_inference,
    run_naive_baseline,
)
from synthetic_scenarios import build_all_scenarios  # noqa: E402
from test_maintenance_inference import evaluate_scenario  # noqa: E402

OVERLAYS_JS = Path(r"D:\Vibe\simsim\apps\_shared_data\overlays.data.js")
OUT_HTML = HERE / "fleet_maintenance_testbed.html"

# Map bbox: Korea Strait, Busan, Ulsan, Geoje, Shimonoseki, Hakata, Jeju & Osaka Bay
MAP_BBOX = (125.5, 32.8, 136.2, 36.2)  # (min_lon, min_lat, max_lon, max_lat)


def load_clipped_coastlines() -> List[List[List[float]]]:
    """Extract lightweight land rings intersecting MAP_BBOX from overlays.data.js."""
    if not OVERLAYS_JS.exists():
        return []
    txt = OVERLAYS_JS.read_text(encoding="utf-8")
    idx = txt.find("= {")
    if idx < 0:
        return []
    data = json.loads(txt[idx + 2 : txt.rfind("};") + 1])
    raw_rings = data.get("land_rings") or data.get("global_land") or []
    min_lon, min_lat, max_lon, max_lat = MAP_BBOX
    kept: List[List[List[float]]] = []
    for ring in raw_rings:
        if not ring or len(ring) < 4:
            continue
        lats = [p[0] for p in ring]
        lons = [p[1] for p in ring]
        if max(lons) < min_lon - 1.5 or min(lons) > max_lon + 1.5:
            continue
        if max(lats) < min_lat - 1.5 or min(lats) > max_lat + 1.5:
            continue
        # Subsample slightly if huge so HTML stays fast and lean
        step = max(1, len(ring) // 220)
        simp = [[round(p[0], 3), round(p[1], 3)] for p in ring[::step]]
        if simp[0] != simp[-1]:
            simp.append(simp[0])
        if len(simp) >= 4:
            kept.append(simp)
    return kept


def compact_snapshot_for_js(snap: Dict[str, Any]) -> Dict[str, Any]:
    """Strip unused verbose fields so embedded JSON stays crisp (<1.2 MB total)."""
    return {
        "as_of_utc": snap["as_of_utc"],
        "start_utc": snap["start_utc"],
        "obs_days": snap["obs_days"],
        "obs_weeks": snap["obs_weeks"],
        "vessels": snap["vessels"],
        "wpi_meta": snap["wpi_meta"],
        "shipyards": snap["shipyards"],
        "quarantined_ping_count": snap["quarantined_ping_count"],
        "deceptive_gvid_count": snap["deceptive_gvid_count"],
        "port_calls": [
            {
                "call_id": c["call_id"],
                "imo": c["imo"],
                "vessel_name": c["vessel_name"],
                "port_id": c["port_id"],
                "port_name": c["port_name"],
                "is_offshore": c["is_offshore"],
                "arrival_utc": c["arrival_utc"],
                "departure_utc": c["departure_utc"],
                "dwell_hrs": c["dwell_hrs"],
                "arr_dow": c["arr_dow"],
                "arr_min_utc": c["arr_min_utc"],
                "lat": c["lat"],
                "lon": c["lon"],
                "boundary_truncated": c["boundary_truncated"],
                "wpi_dry_dock": c["wpi_dry_dock"],
                "wpi_repairs": c["wpi_repairs"],
                "source": c["source"],
            }
            for c in snap["port_calls"]
        ],
        "voyages": [
            {
                "voyage_id": v["voyage_id"],
                "imo": v["imo"],
                "vessel_name": v["vessel_name"],
                "origin_port_id": v["origin_port_id"],
                "origin_port": v["origin_port"],
                "destination_port_id": v["destination_port_id"],
                "destination_port": v["destination_port"],
                "departure_utc": v["departure_utc"],
                "arrival_utc": v["arrival_utc"],
                "distance_nm": v["distance_nm"],
                "duration_hrs": v["duration_hrs"],
                "avg_sog_kt": v["avg_sog_kt"],
                "deceptive_quarantined": v["deceptive_quarantined"],
                "is_offshore_endpoint": v["is_offshore_endpoint"],
                "source": v["source"],
            }
            for v in snap["voyages"]
        ],
        "ais_gaps": snap["ais_gaps"],
    }


def build_payload() -> Dict[str, Any]:
    scenarios = build_all_scenarios()
    packed = []
    for sc in scenarios:
        snap = sc["snapshot"]
        res = run_ais_maintenance_inference(snap)
        naive = run_naive_baseline(snap)
        checks = evaluate_scenario(sc, res, naive)
        packed.append(
            {
                "id": sc["id"],
                "short_title": sc["short_title"],
                "title": sc["title"],
                "subtitle": sc["subtitle"],
                "badge": sc["badge"],
                "accent": sc["accent"],
                "expected_fp": sc["expected_fp"],
                "snapshot": compact_snapshot_for_js(snap),
                "py_result": res,
                "naive": {
                    "total_flags": naive["total_flags"],
                    "repair_count": len(naive["naive_repair_flags"]),
                    "dark_gap_count": len(naive["naive_dark_gap_flags"]),
                    "speed_count": len(naive["naive_speed_flags"]),
                    "sample_repairs": naive["naive_repair_flags"][:6],
                    "sample_dark": naive["naive_dark_gap_flags"][:6],
                    "sample_speed": naive["naive_speed_flags"][:6],
                },
                "py_checks": checks,
            }
        )
    return {
        "default_config": InferenceConfig().to_dict(),
        "map_bbox": list(MAP_BBOX),
        "coastlines": load_clipped_coastlines(),
        "scenarios": packed,
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<script>
try {
  const s = localStorage.getItem("maint-color-scheme");
  if (s === "dark" || s === "light") document.querySelector('meta[name="color-scheme"]').content = s;
} catch (e) {}
</script>
<title>AIS-Only Fleet Maintenance Schedule Testbed</title>
<style>
  :root {
    color-scheme: light dark;
    &:has(> head > meta[name="color-scheme"][content="dark"]) { color-scheme: dark; }
    &:has(> head > meta[name="color-scheme"][content="light"]) { color-scheme: light; }

    --bg-canvas: light-dark(#f3f6fa, #090e18);
    --bg-surface: light-dark(#ffffff, #101826);
    --bg-subtle: light-dark(#eaf0f6, #162033);
    --bg-elevated: light-dark(#ffffff, #1a263b);
    --border-subtle: light-dark(#d4dde8, #24334a);
    --border-strong: light-dark(#b4c3d4, #364a68);
    --text-primary: light-dark(#0f1b2d, #edf2f8);
    --text-secondary: light-dark(#44566c, #9fb1c8);
    --text-muted: light-dark(#607288, #788ba5);
    --brand-primary: light-dark(#0369a1, #38bdf8);
    --brand-light: light-dark(#e0f2fe, #132c44);
    --ok: light-dark(#047857, #34d399);
    --ok-bg: light-dark(#d1fae5, #0e2e26);
    --warn: light-dark(#b45309, #fbbf24);
    --warn-bg: light-dark(#fef3c7, #34250c);
    --bad: light-dark(#be123c, #fb7185);
    --bad-bg: light-dark(#ffe4e6, #3a1420);
    --violet: light-dark(#6d28d9, #a78bfa);
    --violet-bg: light-dark(#ede9fe, #231a40);
    --cyan: light-dark(#0e7490, #22d3ee);
    --ocean: light-dark(#dceaf5, #0b1424);
    --land: light-dark(#cfd8c9, #1d2b3a);
    --land-stroke: light-dark(#95a68e, #364c64);
    --font-sans: "Segoe UI", system-ui, -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
    --font-mono: ui-monospace, "Cascadia Code", "SFMono-Regular", Menlo, Consolas, monospace;
    --sidebar-w: 280px;
  }

  *, *::before, *::after { box-sizing: border-box; }
  html, body {
    margin: 0;
    padding: 0;
    height: 100%;
    font-family: var(--font-sans);
    background: var(--bg-canvas);
    color: var(--text-primary);
    font-size: 14px;
    line-height: 1.45;
  }

  .app-shell {
    display: grid;
    grid-template-columns: var(--sidebar-w) minmax(0, 1fr);
    min-height: 100vh;
  }

  /* Grounded solid sidebar (flush left, zero outer margins, crisp 1px border) */
  .sidebar {
    position: sticky;
    top: 0;
    height: 100vh;
    margin: 0;
    border-radius: 0;
    background-color: var(--bg-surface);
    border-right: 1px solid var(--border-subtle);
    display: flex;
    flex-direction: column;
    overflow-y: auto;
    z-index: 20;
  }

  .sidebar-brand {
    padding: 16px 16px 14px;
    border-bottom: 1px solid var(--border-subtle);
  }
  .brand-kicker {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--brand-primary);
    margin: 0 0 4px;
  }
  .brand-title {
    margin: 0;
    font-size: 16px;
    font-weight: 700;
    letter-spacing: -0.01em;
    color: var(--text-primary);
  }
  .brand-sub {
    margin: 4px 0 0;
    font-size: 12px;
    color: var(--text-secondary);
  }

  .sidebar-section-label {
    padding: 12px 16px 6px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--text-muted);
  }

  .sidebar-nav {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 4px 12px 14px;
  }

  .sidebar-nav-item {
    --item-accent-color: var(--brand-primary);
    position: relative;
    display: grid;
    grid-template-columns: 34px minmax(0, 1fr) auto;
    align-items: center;
    gap: 10px;
    width: 100%;
    text-align: left;
    padding: 9px 10px;
    border-radius: 8px;
    background-color: var(--bg-subtle);
    border: 1px solid var(--border-subtle);
    color: var(--text-primary);
    cursor: pointer;
    font-family: inherit;
    transform: translateX(0);
    transition: transform 0.24s cubic-bezier(0.16, 1, 0.3, 1),
                box-shadow 0.24s ease,
                border-color 0.24s ease,
                background-color 0.24s ease;
  }
  .sidebar-nav-item:hover {
    transform: translateX(6px);
    background-color: var(--bg-surface);
    border-color: var(--item-accent-color);
    box-shadow: 0 6px 20px -2px rgba(99, 102, 241, 0.18), 0 2px 6px -1px rgba(0, 0, 0, 0.06);
  }
  .sidebar-nav-item:focus-visible {
    outline: 2px solid var(--brand-primary);
    outline-offset: 2px;
  }
  .sidebar-nav-item.active {
    transform: translateX(4px);
    background-color: var(--brand-light);
    border-color: var(--brand-primary);
  }
  .sidebar-nav-item.active:hover {
    transform: translateX(8px);
  }
  .sidebar-nav-item.active::before {
    content: "";
    position: absolute;
    left: -1px;
    top: 8px;
    bottom: 8px;
    width: 3px;
    border-radius: 0 3px 3px 0;
    background: var(--item-accent-color);
  }

  .item-icon-box {
    width: 34px;
    height: 34px;
    border-radius: 7px;
    display: grid;
    place-items: center;
    font-family: var(--font-mono);
    font-size: 11px;
    font-weight: 700;
    color: #0b1220;
    background: var(--item-accent-color);
    transition: transform 0.24s cubic-bezier(0.16, 1, 0.3, 1), box-shadow 0.24s ease;
  }
  .sidebar-nav-item:hover .item-icon-box {
    transform: scale(1.1) rotate(1deg);
    box-shadow: 0 3px 10px rgba(15, 23, 42, 0.25);
  }
  .item-text { min-width: 0; }
  .item-title {
    display: block;
    font-size: 12.5px;
    font-weight: 650;
    color: var(--text-primary);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .item-meta {
    display: block;
    font-size: 11px;
    color: var(--text-secondary);
    font-family: var(--font-mono);
  }
  .item-score {
    font-family: var(--font-mono);
    font-size: 11px;
    font-weight: 700;
    padding: 2px 6px;
    border-radius: 999px;
    white-space: nowrap;
  }
  .score-pass { background: var(--ok-bg); color: var(--ok); border: 1px solid color-mix(in srgb, var(--ok) 35%, transparent); }
  .score-fail { background: var(--bad-bg); color: var(--bad); border: 1px solid color-mix(in srgb, var(--bad) 35%, transparent); }

  .sidebar-footer {
    margin-top: auto;
    padding: 12px 14px 16px;
    border-top: 1px solid var(--border-subtle);
    font-size: 12px;
    color: var(--text-secondary);
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .principle-box {
    background: var(--violet-bg);
    border: 1px solid color-mix(in srgb, var(--violet) 35%, transparent);
    border-radius: 7px;
    padding: 10px 12px;
    color: var(--text-primary);
    font-size: 12px;
    line-height: 1.45;
  }
  .principle-box strong { color: var(--violet); }

  /* Main workspace */
  .main {
    min-width: 0;
    padding: 18px 22px 32px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }

  .topbar {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
    padding-bottom: 12px;
    border-bottom: 1px solid var(--border-subtle);
  }
  .topbar h1 {
    margin: 0;
    font-size: 20px;
    font-weight: 750;
    letter-spacing: -0.02em;
    color: var(--text-primary);
  }
  .topbar-sub {
    margin: 4px 0 0;
    font-size: 13px;
    color: var(--text-secondary);
    max-width: 78ch;
  }
  .topbar-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }

  .pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 5px 10px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 650;
    font-variant-numeric: tabular-nums;
    border: 1px solid var(--border-subtle);
    background: var(--bg-surface);
    color: var(--text-primary);
    white-space: nowrap;
  }
  .pill.pass { background: var(--ok-bg); color: var(--ok); border-color: color-mix(in srgb, var(--ok) 40%, transparent); }
  .pill.fail { background: var(--bad-bg); color: var(--bad); border-color: color-mix(in srgb, var(--bad) 40%, transparent); }
  .pill.violet { background: var(--violet-bg); color: var(--violet); border-color: color-mix(in srgb, var(--violet) 40%, transparent); }
  .pill.warn { background: var(--warn-bg); color: var(--warn); border-color: color-mix(in srgb, var(--warn) 40%, transparent); }

  .btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 6px 11px;
    border-radius: 7px;
    border: 1px solid var(--border-strong);
    background: var(--bg-surface);
    color: var(--text-primary);
    font: inherit;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }
  .btn:hover { background: var(--bg-subtle); border-color: var(--brand-primary); }
  .btn:focus-visible { outline: 2px solid var(--brand-primary); outline-offset: 2px; }

  /* KPI cards */
  .kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 12px;
  }
  .kpi-card {
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: 10px;
    padding: 12px 14px;
    display: flex;
    flex-direction: column;
    gap: 4px;
    position: relative;
  }
  .kpi-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
  }
  .kpi-label {
    font-size: 11.5px;
    font-weight: 650;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--text-secondary);
  }
  .kpi-val {
    font-size: 24px;
    font-weight: 750;
    font-variant-numeric: tabular-nums;
    letter-spacing: -0.02em;
    color: var(--text-primary);
  }
  .kpi-foot {
    font-size: 12px;
    color: var(--text-muted);
    font-variant-numeric: tabular-nums;
  }

  /* Toggletips (popover="hint" per Modern Web Guidance) */
  .tip-btn {
    width: 19px;
    height: 19px;
    border-radius: 999px;
    border: 1px solid var(--border-strong);
    background: var(--bg-subtle);
    color: var(--text-secondary);
    font-size: 11px;
    font-weight: 700;
    line-height: 1;
    cursor: pointer;
    display: inline-grid;
    place-items: center;
    padding: 0;
  }
  .tip-btn:hover, .tip-btn:focus-visible {
    border-color: var(--brand-primary);
    color: var(--brand-primary);
    outline: none;
  }
  [popover="hint"].tip-pop {
    max-width: 280px;
    padding: 9px 11px;
    border-radius: 8px;
    border: 1px solid var(--border-strong);
    background: var(--bg-elevated);
    color: var(--text-primary);
    font-size: 12px;
    line-height: 1.45;
    box-shadow: 0 10px 28px rgba(0, 0, 0, 0.25);
  }
  @supports not selector(:popover-open) {
    [popover]:not(.\:popover-open) { display: none; }
  }
  @supports (position-area: block-end) {
    [popover="hint"].tip-pop {
      inset: auto;
      margin: 6px 0 0;
      position-area: block-end span-inline-start;
      position-try-fallbacks: flip-block, flip-inline, flip-block flip-inline;
    }
  }

  /* Accessible Tablist */
  .tablist {
    display: flex;
    gap: 2px;
    overflow-x: auto;
    border-bottom: 1px solid var(--border-subtle);
    padding-bottom: 0;
  }
  .tab-btn {
    position: relative;
    flex: none;
    padding: 10px 14px;
    border: 0;
    background: transparent;
    color: var(--text-secondary);
    font: inherit;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
  }
  .tab-btn:hover { color: var(--text-primary); }
  .tab-btn:focus-visible { outline: 2px solid var(--brand-primary); outline-offset: -2px; border-radius: 6px 6px 0 0; }
  .tab-btn[aria-selected="true"] {
    color: var(--brand-primary);
  }
  .tab-btn[aria-selected="true"]::after {
    content: "";
    position: absolute;
    inset: auto 0 0;
    border-block-end: 3px solid var(--brand-primary);
  }

  /* Panel inner wrapper (padding lives inside child wrapper for hidden=until-found safety) */
  .panel-body {
    padding-top: 4px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }

  .card {
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: 10px;
    padding: 14px 16px;
  }
  .card-head {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    margin-bottom: 10px;
  }
  .card-title {
    margin: 0;
    font-size: 14.5px;
    font-weight: 700;
    color: var(--text-primary);
  }
  .card-sub {
    margin: 2px 0 0;
    font-size: 12px;
    color: var(--text-secondary);
  }

  .svg-wrap {
    width: 100%;
    overflow-x: auto;
  }
  .svg-wrap svg {
    display: block;
    width: 100%;
    height: auto;
  }

  .legend {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    font-size: 12px;
    color: var(--text-secondary);
  }
  .legend-item {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .swatch {
    width: 12px;
    height: 12px;
    border-radius: 3px;
    display: inline-block;
    border: 1px solid rgba(255,255,255,0.18);
  }

  .inspector-strip {
    background: var(--bg-subtle);
    border: 1px solid var(--border-subtle);
    border-radius: 8px;
    padding: 10px 12px;
    font-size: 12.5px;
    color: var(--text-primary);
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 8px;
    font-variant-numeric: tabular-nums;
  }

  .grid-2 {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 14px;
  }
  .grid-3 {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 10px;
  }

  .finding-list {
    display: flex;
    flex-direction: column;
    gap: 8px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .finding-item {
    background: var(--bg-subtle);
    border: 1px solid var(--border-subtle);
    border-left: 3px solid var(--brand-primary);
    border-radius: 0;
    padding: 10px 12px;
    font-size: 12.5px;
  }
  .finding-item.ok { border-left-color: var(--ok); }
  .finding-item.warn { border-left-color: var(--warn); }
  .finding-item.bad { border-left-color: var(--bad); }
  .finding-item.violet { border-left-color: var(--violet); }
  .finding-head {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 6px;
    font-weight: 700;
    margin-bottom: 2px;
  }
  .mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }

  /* Vessel pills */
  .vessel-chips {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .chip-btn {
    padding: 5px 10px;
    border-radius: 999px;
    border: 1px solid var(--border-subtle);
    background: var(--bg-subtle);
    color: var(--text-secondary);
    font: inherit;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }
  .chip-btn[aria-pressed="true"] {
    background: var(--brand-light);
    color: var(--brand-primary);
    border-color: var(--brand-primary);
  }

  /* Slider tuner */
  .slider-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 12px;
  }
  .slider-box {
    background: var(--bg-subtle);
    border: 1px solid var(--border-subtle);
    border-radius: 8px;
    padding: 10px 12px;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .slider-box label {
    display: flex;
    justify-content: space-between;
    font-size: 12px;
    font-weight: 650;
    color: var(--text-primary);
  }
  .slider-box input[type="range"] {
    width: 100%;
    accent-color: var(--brand-primary);
  }
  .slider-hint {
    font-size: 12px;
    color: var(--text-muted);
  }

  /* Compare panels */
  .compare-box {
    border: 1px solid var(--border-subtle);
    border-radius: 0;
    padding: 14px 16px;
    background: var(--bg-subtle);
  }
  .compare-box.naive { border-top: 3px solid var(--bad); }
  .compare-box.smart { border-top: 3px solid var(--ok); }
  .big-stat {
    font-size: 28px;
    font-weight: 800;
    font-variant-numeric: tabular-nums;
    line-height: 1.1;
  }

  /* Responsive sticky tables (Modern Web Guidance) */
  .table-wrapper {
    overflow: auto;
    max-inline-size: 100%;
    max-block-size: min(480px, 72vh);
    container-type: inline-size;
    padding: 6px 8px;
    background: var(--bg-surface);
  }
  .table-wrapper table {
    width: 100%;
    border-collapse: separate;
    border-spacing: 0;
    font-size: 12.5px;
    font-variant-numeric: tabular-nums;
  }
  .table-wrapper caption {
    text-align: left;
    padding: 9px 12px;
    font-weight: 700;
    font-size: 12.5px;
    background: var(--bg-subtle);
    color: var(--text-secondary);
    border-bottom: 1px solid var(--border-subtle);
  }
  .table-wrapper thead {
    position: sticky;
    inset-block-start: 0;
    z-index: 2;
    background: var(--bg-elevated);
  }
  .table-wrapper th, .table-wrapper td {
    padding: 8px 11px;
    text-align: left;
    border-bottom: 1px solid var(--border-subtle);
    vertical-align: top;
  }
  .table-wrapper thead th {
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--text-secondary);
    white-space: nowrap;
  }
  .table-wrapper tbody th {
    position: sticky;
    inset-inline-start: 0;
    z-index: 1;
    background: var(--bg-surface);
    font-weight: 650;
    color: var(--text-primary);
  }
  @container (width < 600px) {
    .table-wrapper table, .table-wrapper thead, .table-wrapper tbody, .table-wrapper tr, .table-wrapper th, .table-wrapper td {
      display: block;
    }
    .table-wrapper thead { display: none; }
    .table-wrapper tr { margin-block-end: 10px; border: 1px solid var(--border-subtle); border-radius: 6px; overflow: hidden; }
    .table-wrapper tbody th { position: sticky; inset-block-start: 0; background: var(--bg-subtle); }
    .table-wrapper td::before {
      content: attr(data-label) ": ";
      font-weight: 700;
      color: var(--text-secondary);
    }
  }

  .status-tag {
    display: inline-block;
    padding: 2px 7px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 700;
    font-family: var(--font-mono);
    white-space: nowrap;
  }
  .status-tag.pass { background: var(--ok-bg); color: var(--ok); }
  .status-tag.fail { background: var(--bad-bg); color: var(--bad); }
  .status-tag.warn { background: var(--warn-bg); color: var(--warn); }
  .status-tag.violet { background: var(--violet-bg); color: var(--violet); }
  .status-tag.info { background: var(--brand-light); color: var(--brand-primary); }

  .callout-ais-off {
    background: var(--violet-bg);
    border: 1px solid color-mix(in srgb, var(--violet) 38%, transparent);
    border-radius: 8px;
    padding: 11px 13px;
    font-size: 12.5px;
    line-height: 1.48;
  }

  @media (max-width: 1120px) {
    .kpi-grid, .slider-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .grid-2 { grid-template-columns: 1fr; }
  }
  @media (max-width: 820px) {
    .app-shell { grid-template-columns: 1fr; }
    .sidebar { position: relative; height: auto; border-right: 0; border-bottom: 1px solid var(--border-subtle); }
  }
</style>
</head>
<body>
<div class="app-shell">
  <aside class="sidebar" aria-label="Test Scenarios">
    <div class="sidebar-brand">
      <p class="brand-kicker">Pure AIS Inference · Zero CDN</p>
      <h2 class="brand-title">Maintenance Schedule Testbed</h2>
      <p class="brand-sub">6 Busan Fleet Vessels · 62 Days + Stress Suite</p>
    </div>
    <div class="sidebar-section-label">Scenarios (SCEN-00 – SCEN-07)</div>
    <nav class="sidebar-nav" id="scenarioNav" aria-label="Scenario switcher"></nav>
    <div class="sidebar-footer">
      <div class="principle-box">
        <strong>AIS-Off Dry-Dock Principle:</strong> Vessels on keel blocks turn AIS completely off. Detector 3 requires <strong>zero shipyard pings</strong>—it infers dry-docks from port-basin blackouts, missed cycles, sea trials &amp; speed rebound.
      </div>
      <div>Isolated testbed · Does not touch <span class="mono">apps/01..08</span> or <span class="mono">dist/</span>.</div>
    </div>
  </aside>

  <main class="main">
    <header class="topbar">
      <div>
        <h1 id="scenTitle">Loading scenario…</h1>
        <p class="topbar-sub" id="scenSub"></p>
      </div>
      <div class="topbar-actions">
        <span class="pill" id="horizonPill">62d · 6 Vessels</span>
        <span class="pill pass" id="scorePill">0/0 PASS</span>
        <span class="pill violet" id="naiveDeltaPill">Naive FPs vs 4-Detector</span>
        <button type="button" class="btn" id="themeToggle" aria-label="Toggle color theme">Theme: Auto</button>
      </div>
    </header>

    <section class="kpi-grid" aria-label="Inference summary metrics">
      <div class="kpi-card">
        <div class="kpi-head">
          <span class="kpi-label">Routine Windows</span>
          <button type="button" class="tip-btn" interestfor="tip-routine" popovertarget="tip-routine" popovertargetaction="show" aria-label="More about routine windows">?</button>
          <div id="tip-routine" popover="hint" class="tip-pop">Bimodal weekly layups (e.g. Saturday Busan), daily overnight slots, and alternating 48h sister rotations. Zero-buffer vessels are flagged separately when max berth dwell stays under 6h.</div>
        </div>
        <div class="kpi-val" id="kpiRoutine">–</div>
        <div class="kpi-foot" id="kpiRoutineSub">–</div>
      </div>

      <div class="kpi-card">
        <div class="kpi-head">
          <span class="kpi-label">AIS-Off DD &amp; Repairs</span>
          <button type="button" class="tip-btn" interestfor="tip-dd" popovertarget="tip-dd" popovertargetaction="show" aria-label="More about AIS-off dry-docks and repairs">?</button>
          <div id="tip-dd" popover="hint" class="tip-pop">Detects multi-day AIS-off blackouts anchored at repair-capable ports/yards (requiring zero yard pings) plus unexpected berth extensions relative to each vessel's day-of-week schedule.</div>
        </div>
        <div class="kpi-val" id="kpiDDRep">–</div>
        <div class="kpi-foot" id="kpiDDRepSub">–</div>
      </div>

      <div class="kpi-card">
        <div class="kpi-head">
          <span class="kpi-label">Fouling / Derating</span>
          <button type="button" class="tip-btn" interestfor="tip-spd" popovertarget="tip-spd" popovertargetaction="show" aria-label="More about fouling and derating">?</button>
          <div id="tip-spd" popover="hint" class="tip-pop">Lane-normalized speed residuals split at confirmed dry-dock return dates. Flags progressive biofouling (Theil-Sen slope &amp; Spearman rho) or sustained step-down derating, while rejecting 1-leg weather dips.</div>
        </div>
        <div class="kpi-val" id="kpiSpeed">–</div>
        <div class="kpi-foot" id="kpiSpeedSub">–</div>
      </div>

      <div class="kpi-card">
        <div class="kpi-head">
          <span class="kpi-label">Assertions &amp; FP Gate</span>
          <button type="button" class="tip-btn" interestfor="tip-fp" popovertarget="tip-fp" popovertargetaction="show" aria-label="More about assertions and false positive gate">?</button>
          <div id="tip-fp" popover="hint" class="tip-pop">Live check comparing current detector outputs against the scenario's ground-truth contract. Tuning sliders in Tab 3 updates this badge immediately.</div>
        </div>
        <div class="kpi-val" id="kpiAssert">–</div>
        <div class="kpi-foot" id="kpiAssertSub">–</div>
      </div>
    </section>

    <div class="tablist" role="tablist" aria-label="Maintenance testbed views" id="tablist">
      <button type="button" role="tab" id="tab-timeline" aria-selected="true" data-panel="panel-timeline" class="tab-btn">1. Fleet Schedule Timeline</button>
      <button type="button" role="tab" id="tab-lab" aria-selected="false" data-panel="panel-lab" class="tab-btn">2. Dwell &amp; Speed-Decay Lab</button>
      <button type="button" role="tab" id="tab-compare" aria-selected="false" data-panel="panel-compare" class="tab-btn">3. Naive vs 4-Detector Tuner</button>
      <button type="button" role="tab" id="tab-map" aria-selected="false" data-panel="panel-map" class="tab-btn">4. Repair-Basin Map</button>
      <button type="button" role="tab" id="tab-matrix" aria-selected="false" data-panel="panel-matrix" class="tab-btn">5. Assertions &amp; Horizon Matrix</button>
    </div>

    <!-- PANEL 1: 62-Day Swimlane Timeline -->
    <section id="panel-timeline" role="tabpanel" aria-labelledby="tab-timeline" tabindex="0">
      <div class="panel-body">
        <div class="card">
          <div class="card-head">
            <div>
              <h2 class="card-title">Fleet Maintenance &amp; Turnaround Swimlane</h2>
              <p class="card-sub">Every regular port call, recurring weekly layup, unscheduled repair, and AIS-off dry-dock blackout across the active horizon. Hover or click any block to inspect.</p>
            </div>
            <div class="legend">
              <span class="legend-item"><span class="swatch" style="background:#38bdf8"></span>Turnaround / Overnight</span>
              <span class="legend-item"><span class="swatch" style="background:#34d399"></span>Recurring Weekly Layup</span>
              <span class="legend-item"><span class="swatch" style="background:#a78bfa"></span>AIS-Off Dry-Dock (0 Yard Pings)</span>
              <span class="legend-item"><span class="swatch" style="background:#fb7185"></span>Unscheduled Repair</span>
              <span class="legend-item"><span class="swatch" style="background:#f59e0b"></span>Zero-Buffer Vessel</span>
            </div>
          </div>
          <div class="svg-wrap" id="timelineSvgWrap"></div>
          <div class="inspector-strip" id="timelineInspector">Hover or click any bar on the timeline to inspect exact UTC window, duration, port repair class, and detector classification.</div>
        </div>

        <div class="grid-2">
          <div class="card">
            <div class="card-head"><h3 class="card-title">Inferred Routine Schedules &amp; Structural Bottlenecks</h3></div>
            <ul class="finding-list" id="scheduleList"></ul>
          </div>
          <div class="card">
            <div class="card-head"><h3 class="card-title">Active Maintenance Events &amp; Rejected Controls</h3></div>
            <ul class="finding-list" id="eventList"></ul>
          </div>
        </div>
      </div>
    </section>

    <!-- PANEL 2: Dwell Bimodality & Speed-Decay Lab -->
    <section id="panel-lab" role="tabpanel" aria-labelledby="tab-lab" hidden="until-found">
      <div class="panel-body">
        <div class="card">
          <div class="card-head">
            <div>
              <h2 class="card-title">Select Vessel for Diagnostic Deep-Dive</h2>
              <p class="card-sub">Inspect weekday vs. weekend port-dwell bimodality alongside chronological lane-normalized speed residuals (with automatic dry-dock segment splits).</p>
            </div>
            <div class="vessel-chips" id="vesselChips"></div>
          </div>
        </div>
        <div class="grid-2">
          <div class="card">
            <div class="card-head">
              <div>
                <h3 class="card-title">Day-of-Week Port Dwell Strip</h3>
                <p class="card-sub" id="dwellChartSub">–</p>
              </div>
            </div>
            <div class="svg-wrap" id="dwellChartWrap"></div>
          </div>
          <div class="card">
            <div class="card-head">
              <div>
                <h3 class="card-title">Lane-Normalized Speed Residuals (% vs Clean Ref)</h3>
                <p class="card-sub" id="speedChartSub">–</p>
              </div>
            </div>
            <div class="svg-wrap" id="speedChartWrap"></div>
          </div>
        </div>
        <div class="card">
          <div class="card-head"><h3 class="card-title">Selected Vessel Telemetry &amp; AIS Wear Metrics</h3></div>
          <div class="grid-3" id="vesselTelemetryGrid"></div>
        </div>
      </div>
    </section>

    <!-- PANEL 3: Naive vs 4-Detector & Live Threshold Tuner -->
    <section id="panel-compare" role="tabpanel" aria-labelledby="tab-compare" hidden="until-found">
      <div class="panel-body">
        <div class="card">
          <div class="card-head">
            <div>
              <h2 class="card-title">Live Threshold Tuner (Client-Side 4-Detector Re-Evaluation)</h2>
              <p class="card-sub">Adjust any detector threshold below to see live sensitivity across schedules, AIS-off dry-dock silences, unscheduled repairs, fouling trends, and scenario assertions.</p>
            </div>
            <button type="button" class="btn" id="resetSlidersBtn">Reset Defaults</button>
          </div>
          <div class="slider-grid">
            <div class="slider-box">
              <label for="slLayupRatio"><span>Min Layup Ratio</span><span class="mono" id="valLayupRatio">1.75x</span></label>
              <input id="slLayupRatio" type="range" min="1.2" max="4.0" step="0.05" value="1.75">
              <span class="slider-hint">Upper-mode dwell vs weekday baseline</span>
            </div>
            <div class="slider-box">
              <label for="slUnschedHrs"><span>Unsched Excess Hrs</span><span class="mono" id="valUnschedHrs">12h</span></label>
              <input id="slUnschedHrs" type="range" min="4" max="36" step="1" value="12">
              <span class="slider-hint">Extra berth hrs above expected DoW dwell</span>
            </div>
            <div class="slider-box">
              <label for="slDdSilence"><span>AIS-Off DD Min Hrs</span><span class="mono" id="valDdSilence">48h</span></label>
              <input id="slDdSilence" type="range" min="12" max="168" step="6" value="48">
              <span class="slider-hint">Port-anchored blackout duration (0 yard pings)</span>
            </div>
            <div class="slider-box">
              <label for="slFoulSlope"><span>Fouling Slope %/30d</span><span class="mono" id="valFoulSlope">-3.0%</span></label>
              <input id="slFoulSlope" type="range" min="-8.0" max="-1.0" step="0.2" value="-3.0">
              <span class="slider-hint">Theil-Sen progressive decay trigger</span>
            </div>
          </div>
        </div>

        <div class="grid-2">
          <div class="compare-box naive">
            <div class="card-head">
              <div>
                <h3 class="card-title">Naive Rules Baseline</h3>
                <p class="card-sub">Dwell &gt; 20h · Any gap &gt; 6h · Raw speed &lt; 0.88× vessel median</p>
              </div>
              <span class="big-stat" style="color:var(--bad)" id="naiveTotal">0</span>
            </div>
            <ul class="finding-list" id="naiveList"></ul>
          </div>
          <div class="compare-box smart">
            <div class="card-head">
              <div>
                <h3 class="card-title">4-Detector AIS-Only Engine</h3>
                <p class="card-sub">Schedule-aware · AIS-off DD silence · Lane-normalized speed</p>
              </div>
              <span class="big-stat" style="color:var(--ok)" id="smartTotal">0</span>
            </div>
            <ul class="finding-list" id="smartList"></ul>
          </div>
        </div>
      </div>
    </section>

    <!-- PANEL 4: Repair-Basin & Blackout Anchor Map -->
    <section id="panel-map" role="tabpanel" aria-labelledby="tab-map" hidden="until-found">
      <div class="panel-body">
        <div class="card">
          <div class="card-head">
            <div>
              <h2 class="card-title">Korea Strait Repair-Basin &amp; AIS-Off Blackout Anchor Map</h2>
              <p class="card-sub">Shows NGA WPI repair-capable ports, regional shipyard basins (approach anchors only—no on-block pings needed), AIS-off dry-dock blackouts, and rejected open-sea dark gaps.</p>
            </div>
            <div class="legend">
              <span class="legend-item"><span class="swatch" style="background:#38bdf8;border-radius:999px"></span>WPI Dry-Dock/Repair Port</span>
              <span class="legend-item"><span class="swatch" style="background:#a78bfa;border-radius:999px"></span>Shipyard Basin Anchor</span>
              <span class="legend-item"><span class="swatch" style="background:#34d399;border-radius:999px"></span>AIS-Off DD Silence</span>
              <span class="legend-item"><span class="swatch" style="background:#fb7185;border-radius:999px"></span>Rejected Open-Sea Gap</span>
            </div>
          </div>
          <div class="svg-wrap" id="mapSvgWrap"></div>
          <div class="inspector-strip" id="mapInspector">Hover over any port, shipyard basin, AIS-off blackout, or rejected dark gap to inspect coordinates, WPI dry-dock rating, and anchor distance.</div>
        </div>
        <div class="card">
          <div class="table-wrapper" tabindex="0" role="region" aria-labelledby="wpiCapTitle">
            <table>
              <caption id="wpiCapTitle">NGA World Port Index Repair &amp; Dry-Dock Capabilities (Regional Reference)</caption>
              <thead>
                <tr><th>Port</th><th>WPI ID</th><th>Dry Dock</th><th>Repairs</th><th>Railway</th><th>Elec. Repair</th><th>Detector 3 Anchor</th></tr>
              </thead>
              <tbody id="wpiTableBody"></tbody>
            </table>
          </div>
        </div>
      </div>
    </section>

    <!-- PANEL 5: Assertions & Horizon Reality Check -->
    <section id="panel-matrix" role="tabpanel" aria-labelledby="tab-matrix" hidden="until-found">
      <div class="panel-body">
        <div class="callout-ais-off">
          <strong>Why AIS-Off Dry-Docks Are Still Detectable Without Yard Pings:</strong> In real maritime operations, vessels on keel blocks power down AIS (often before dead-ship tug tow from their regular ferry pier). Detector 3 never expects pings inside a shipyard—it flags multi-day silence anchored at a repair-capable basin (<span class="mono">disp ≤ 5 NM</span>, <span class="mono">SOG ≤ 5 kt</span>), counts missed sailings, checks for a post-refit sea-trial loop, and measures lane-normalized speed rebound (<span class="mono">≥ +3.5%</span>) on return to revenue service.
        </div>

        <div class="card">
          <div class="table-wrapper" tabindex="0" role="region" aria-labelledby="assertCapTitle">
            <table>
              <caption id="assertCapTitle">Automated Scenario Assertions (Live Evaluation)</caption>
              <thead>
                <tr><th>Assertion</th><th>Expected</th><th>Actual</th><th>Status</th></tr>
              </thead>
              <tbody id="assertTableBody"></tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <div class="table-wrapper" tabindex="0" role="region" aria-labelledby="horizonCapTitle">
            <table>
              <caption id="horizonCapTitle">Honest AIS Observability Horizon Matrix (What 2 Months vs. 24+ Months Can Prove)</caption>
              <thead>
                <tr><th>Maintenance Signal</th><th>2 Mo (Current)</th><th>6–12 Mo</th><th>24–60 Mo</th><th>Non-AIS Feed Needed?</th></tr>
              </thead>
              <tbody>
                <tr><th>Recurring Weekly Layup</th><td><span class="status-tag pass">YES · HIGH</span></td><td>Seasonal shifts</td><td>Year-over-year</td><td>No (pure AIS)</td></tr>
                <tr><th>Daily / Alternating Window</th><td><span class="status-tag pass">YES · HIGH</span></td><td>Refit drift</td><td>Fleet reallocation</td><td>No (pure AIS)</td></tr>
                <tr><th>Zero-Buffer Hull Risk</th><td><span class="status-tag pass">YES · HIGH</span></td><td>Cumulative wear</td><td>Fatigue risk</td><td>Optional (CMMS hours)</td></tr>
                <tr><th>Unscheduled Breakdown</th><td><span class="status-tag pass">YES</span> (event-driven)</td><td>MTBF rate</td><td>Reliability curve</td><td>Optional (fault codes)</td></tr>
                <tr><th>AIS-Off Dry-Dock Silence</th><td><span class="status-tag info">EVENT-DRIVEN</span> (0 yard pings)</td><td>1st occurrence</td><td>Full 2.5–5 yr cycle</td><td>No for detection; class dates for upcoming</td></tr>
                <tr><th>Progressive Hull Fouling</th><td><span class="status-tag warn">RAPID ONLY</span> (&gt;3%/mo)</td><td>Normal fouling</td><td>Exact wash cadence</td><td>Weather/draft helps reduce noise</td></tr>
                <tr><th>Special / Intermediate Survey</th><td><span class="status-tag fail">NO</span></td><td><span class="status-tag fail">NO</span></td><td>Inferred from cycle</td><td><strong>Yes:</strong> IACS class / hull build year</td></tr>
                <tr><th>OEM Engine Overhaul Due</th><td><span class="status-tag fail">NO</span></td><td><span class="status-tag warn">PROXY ONLY</span> (hrs)</td><td>Relative wear</td><td><strong>Yes:</strong> Running hours &amp; last overhaul</td></tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </section>
  </main>
</div>

<script id="testbed-data" type="application/json">__PAYLOAD_JSON__</script>
<script>
(() => {
  "use strict";
  const PAYLOAD = JSON.parse(document.getElementById("testbed-data").textContent);
  const DAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  const IMO_ORDER = ["IMO9022611", "IMO9323857", "IMO9622588", "IMO9725067", "IMO9896440", "IMO9966269"];
  const DEFAULT_CFG = { ...PAYLOAD.default_config };

  let activeScenIdx = 0;
  let activeVesselImo = IMO_ORDER[0];
  let liveCfg = { ...DEFAULT_CFG };
  let activeResult = null;

  // --- Utilities ---
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const parseUtc = (s) => Date.parse(s);
  const fmtIsoShort = (s) => String(s || "").slice(5, 16).replace("T", " ") + "Z";
  const fmtHhmm = (m) => `${String(Math.floor(((m % 1440) + 1440) % 1440 / 60)).padStart(2, "0")}:${String(((Math.round(m) % 60) + 60) % 60).padStart(2, "0")}Z`;
  const median = (arr) => {
    if (!arr.length) return 0;
    const s = [...arr].sort((a, b) => a - b);
    const m = Math.floor(s.length / 2);
    return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
  };
  const percentile = (sorted, p) => {
    if (!sorted.length) return 0;
    if (sorted.length === 1) return sorted[0];
    const pos = (p / 100) * (sorted.length - 1);
    const lo = Math.floor(pos);
    const hi = Math.min(sorted.length - 1, lo + 1);
    return sorted[lo] * (1 - (pos - lo)) + sorted[hi] * (pos - lo);
  };
  const haversineNm = (lat1, lon1, lat2, lon2) => {
    const rad = Math.PI / 180;
    const dphi = (lat2 - lat1) * rad;
    const dlam = (lon2 - lon1) * rad;
    const a = Math.sin(dphi / 2) ** 2 + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dlam / 2) ** 2;
    return 2 * 3440.065 * Math.atan2(Math.sqrt(a), Math.sqrt(Math.max(0, 1 - a)));
  };
  const circMedianMin = (mins) => {
    if (!mins.length) return 0;
    let best = mins[0], bestD = Infinity;
    for (const c of mins) {
      let tot = 0;
      for (const v of mins) {
        const d = Math.abs(c - v) % 1440;
        tot += Math.min(d, 1440 - d);
      }
      if (tot < bestD) { bestD = tot; best = c; }
    }
    return Math.round(best) % 1440;
  };
  const theilSen30 = (xs, ys) => {
    if (xs.length < 2) return 0;
    const slopes = [];
    for (let i = 0; i < xs.length - 1; i++) {
      for (let j = i + 1; j < xs.length; j++) {
        const dx = xs[j] - xs[i];
        if (dx > 1e-6) slopes.push((ys[j] - ys[i]) / dx);
      }
    }
    return slopes.length ? median(slopes) * 30 : 0;
  };
  const avgRanks = (vals) => {
    const ord = vals.map((_, i) => i).sort((a, b) => vals[a] - vals[b]);
    const r = new Array(vals.length).fill(0);
    let i = 0;
    while (i < vals.length) {
      let j = i;
      while (j + 1 < vals.length && vals[ord[j + 1]] === vals[ord[i]]) j++;
      const ar = (i + j) / 2 + 1;
      for (let k = i; k <= j; k++) r[ord[k]] = ar;
      i = j + 1;
    }
    return r;
  };
  const spearmanRho = (xs, ys) => {
    if (xs.length < 3) return 0;
    const rx = avgRanks(xs), ry = avgRanks(ys);
    const mx = rx.reduce((a, b) => a + b, 0) / xs.length;
    const my = ry.reduce((a, b) => a + b, 0) / ys.length;
    let num = 0, dx = 0, dy = 0;
    for (let i = 0; i < xs.length; i++) {
      num += (rx[i] - mx) * (ry[i] - my);
      dx += (rx[i] - mx) ** 2;
      dy += (ry[i] - my) ** 2;
    }
    return (dx < 1e-12 || dy < 1e-12) ? 0 : num / Math.sqrt(dx * dy);
  };
  const isoWeekKey = (ms) => {
    const d = new Date(ms);
    const u = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()));
    const day = u.getUTCDay() || 7;
    u.setUTCDate(u.getUTCDate() + 4 - day);
    const ys = new Date(Date.UTC(u.getUTCFullYear(), 0, 1));
    const wk = Math.ceil((((u - ys) / 86400000) + 1) / 7);
    return `${u.getUTCFullYear()}-W${wk}`;
  };

  function nearestRepairAnchor(lat, lon, wpiMeta, shipyards) {
    let best = null, bestD = Infinity;
    for (const y of shipyards) {
      const d = haversineNm(lat, lon, y.lat, y.lon);
      if (d < bestD) { bestD = d; best = { anchor_id: y.yard_id, anchor_name: y.name, anchor_type: "SHIPYARD_BASIN", port_region: y.port_region, dry_dock_class: y.dry_dock_class, lat: y.lat, lon: y.lon, dist_nm: +d.toFixed(2) }; }
    }
    for (const w of wpiMeta) {
      if (!w.repair_capable) continue;
      const d = haversineNm(lat, lon, w.lat, w.lon);
      if (d < bestD) { bestD = d; best = { anchor_id: w.port_id, anchor_name: `${w.name} Port Basin`, anchor_type: "WPI_REPAIR_PORT", port_region: w.name, dry_dock_class: w.dry_dock, lat: w.lat, lon: w.lon, dist_nm: +d.toFixed(2) }; }
    }
    return best || { anchor_id: "NONE", anchor_name: "Open Sea", anchor_type: "NONE", port_region: "Open Sea", dry_dock_class: "None", lat, lon, dist_nm: 999 };
  }

  function laneRefSpeeds(cleanVoyages) {
    const byLane = new Map();
    for (const v of cleanVoyages) {
      const k = `${v.imo}|${v.origin_port_id}|${v.destination_port_id}`;
      if (!byLane.has(k)) byLane.set(k, []);
      byLane.get(k).push(v);
    }
    const refs = new Map();
    for (const [k, legs] of byLane) {
      legs.sort((a, b) => a.departure_utc.localeCompare(b.departure_utc));
      if (legs.length >= 6) {
        const cnt = Math.max(3, Math.floor(legs.length * 0.25));
        refs.set(k, median(legs.slice(0, cnt).map((x) => x.avg_sog_kt)));
      } else {
        refs.set(k, percentile(legs.map((x) => x.avg_sog_kt).sort((a, b) => a - b), 75));
      }
    }
    return refs;
  }

  function splitBimodal(dwells, cfg) {
    const sd = [...dwells].sort((a, b) => a - b);
    const q50 = percentile(sd, 50);
    if (sd.length >= 6) {
      let bestGap = 0, bestIdx = -1;
      for (let i = Math.max(2, Math.floor(sd.length / 3)); i < sd.length - 2; i++) {
        const gap = sd[i + 1] - sd[i];
        if (gap > bestGap && sd[i + 1] >= cfg.layup_min_hrs) { bestGap = gap; bestIdx = i; }
      }
      if (bestIdx >= 0 && bestGap >= Math.max(6, sd[bestIdx] * 0.5)) {
        const baseMed = median(sd.slice(0, bestIdx + 1));
        const thresh = Math.max(baseMed * cfg.layup_min_ratio, baseMed + cfg.layup_min_excess_hrs, cfg.layup_min_hrs);
        if (sd[bestIdx + 1] >= thresh) return [baseMed, thresh];
      }
    }
    const lower = sd.slice(0, Math.max(2, Math.floor(sd.length / 2)));
    const baseMed = lower.length ? median(lower) : q50;
    const thresh = Math.max(baseMed * cfg.layup_min_ratio, baseMed + cfg.layup_min_excess_hrs, cfg.layup_min_hrs);
    return [baseMed, thresh];
  }

  // Live JS mirror of run_ais_maintenance_inference()
  function runInferenceJS(snap, cfg) {
    const obsDays = snap.obs_days;
    const obsWeeks = Math.max(1, snap.obs_weeks);
    const vesselsByImo = new Map(snap.vessels.map((v) => [v.imo, v]));
    const regCalls = snap.port_calls.filter((c) => !c.is_offshore && !c.boundary_truncated);
    const byImo = new Map();
    const byImoPort = new Map();
    for (const c of regCalls) {
      if (!byImo.has(c.imo)) byImo.set(c.imo, []);
      byImo.get(c.imo).push(c);
      const kp = `${c.imo}|${c.port_id}`;
      if (!byImoPort.has(kp)) byImoPort.set(kp, []);
      byImoPort.get(kp).push(c);
    }

    const schedules = [];
    const expectedMap = new Map();
    const weeklyLayups = [];

    for (const imo of [...vesselsByImo.keys()].sort()) {
      const v = vesselsByImo.get(imo);
      const vCalls = byImo.get(imo) || [];
      const portIds = [...new Set(vCalls.map((c) => c.port_id))].sort();
      let bestW = null;
      for (const pid of portIds) {
        const pc = byImoPort.get(`${imo}|${pid}`) || [];
        if (pc.length < 4) continue;
        const dwells = pc.map((c) => c.dwell_hrs);
        const [baseMed, thresh] = splitBimodal(dwells, cfg);
        const ext = pc.filter((c) => c.dwell_hrs >= thresh);
        for (let d = 0; d < 7; d++) expectedMap.set(`${imo}|${pid}|${d}`, +baseMed.toFixed(2));
        if (ext.length >= 3) {
          const cnt = new Map();
          for (const c of ext) cnt.set(c.arr_dow, (cnt.get(c.arr_dow) || 0) + 1);
          let domDow = 0, domN = 0;
          for (const [d, n] of cnt) { if (n > domN) { domN = n; domDow = d; } }
          const domShare = domN / ext.length;
          const domCalls = ext.filter((c) => c.arr_dow === domDow);
          const wks = new Set(domCalls.map((c) => isoWeekKey(parseUtc(c.arrival_utc))));
          const weekCov = wks.size / obsWeeks;
          if (domShare >= cfg.layup_dow_share_min && weekCov >= cfg.layup_week_cov_min) {
            const extMed = median(domCalls.map((c) => c.dwell_hrs));
            expectedMap.set(`${imo}|${pid}|${domDow}`, +extMed.toFixed(2));
            const arrMin = circMedianMin(domCalls.map((c) => c.arr_min_utc));
            const item = {
              imo, vessel_name: v.name, pattern: "RECURRING_WEEKLY_LAYUP", port_id: pid,
              port_name: pc[0].port_name, dow: domDow, dow_name: DAY_NAMES[domDow],
              arr_time_utc: fmtHhmm(arrMin), arr_min_utc: arrMin,
              window_dwell_hrs: +extMed.toFixed(2), baseline_turn_hrs: +baseMed.toFixed(2),
              bimodal_ratio: +(extMed / Math.max(baseMed, 0.5)).toFixed(2),
              weeks_observed: wks.size, weeks_total: obsWeeks,
              confidence: wks.size >= 6 ? "HIGH" : "MEDIUM",
              wpi_dry_dock: pc[0].wpi_dry_dock, wpi_repairs: pc[0].wpi_repairs,
              note: `Every ${DAY_NAMES[domDow]} ${fmtHhmm(arrMin)} → ${extMed.toFixed(1)}h (${(extMed / Math.max(baseMed, 0.5)).toFixed(1)}× ${baseMed.toFixed(1)}h wkdy turn; ${wks.size}/${obsWeeks} wks).`
            };
            if (!bestW || item.window_dwell_hrs > bestW.window_dwell_hrs) bestW = item;
          }
        } else {
          const pm = median(dwells);
          for (let d = 0; d < 7; d++) expectedMap.set(`${imo}|${pid}|${d}`, +pm.toFixed(2));
        }
      }
      if (bestW) { schedules.push(bestW); weeklyLayups.push(bestW); continue; }
      if (!vCalls.length) continue;
      const pStats = portIds.map((pid) => {
        const pc = byImoPort.get(`${imo}|${pid}`) || [];
        return pc.length < 3 ? null : { med: median(pc.map((c) => c.dwell_hrs)), cwk: pc.length / Math.max(obsDays / 7, 1), pid, pc };
      }).filter(Boolean).sort((a, b) => b.med - a.med);
      if (!pStats.length) continue;
      const top = pStats[0];
      const maxAll = Math.max(...vCalls.map((c) => c.dwell_hrs));
      const arrMin = circMedianMin(top.pc.map((c) => c.arr_min_utc));
      if (top.med >= 12 && top.cwk >= 5.5) {
        schedules.push({ imo, vessel_name: v.name, pattern: "DAILY_OVERNIGHT_WINDOW", port_id: top.pid, port_name: top.pc[0].port_name, dow: null, dow_name: "Daily", arr_time_utc: fmtHhmm(arrMin), window_dwell_hrs: +top.med.toFixed(2), baseline_turn_hrs: +top.med.toFixed(2), weeks_observed: obsWeeks, weeks_total: obsWeeks, confidence: obsWeeks >= 4 ? "HIGH" : "MEDIUM", note: `Nightly ${top.med.toFixed(1)}h layover at ${top.pc[0].port_name} (${top.cwk.toFixed(1)} calls/wk).` });
      } else if (top.med >= 12 && top.cwk >= 2.5 && top.cwk < 5.5) {
        schedules.push({ imo, vessel_name: v.name, pattern: "ALTERNATING_PORT_WINDOW", port_id: top.pid, port_name: top.pc[0].port_name, dow: null, dow_name: "Every ~48h", arr_time_utc: fmtHhmm(arrMin), window_dwell_hrs: +top.med.toFixed(2), baseline_turn_hrs: +top.med.toFixed(2), weeks_observed: obsWeeks, weeks_total: obsWeeks, confidence: obsWeeks >= 4 ? "HIGH" : "MEDIUM", note: `Alternating ~48h rotation with ${top.med.toFixed(1)}h dwell at ${top.pc[0].port_name}.` });
      } else if (maxAll < 6 && v.uw_hrs_per_day >= 12) {
        schedules.push({ imo, vessel_name: v.name, pattern: "ZERO_BUFFER_SCHEDULE", port_id: top.pid, port_name: top.pc[0].port_name, dow: null, dow_name: "None", arr_time_utc: fmtHhmm(arrMin), window_dwell_hrs: +maxAll.toFixed(2), baseline_turn_hrs: +top.med.toFixed(2), weeks_observed: obsWeeks, weeks_total: obsWeeks, confidence: "HIGH", note: `Zero maintenance buffer: max dwell ${maxAll.toFixed(1)}h across ${Math.round(obsDays)}d while underway ${v.uw_hrs_per_day.toFixed(1)} h/d.` });
      }
    }

    // Overlaps
    const overlaps = [];
    for (let i = 0; i < weeklyLayups.length; i++) {
      for (let j = i + 1; j < weeklyLayups.length; j++) {
        const a = weeklyLayups[i], b = weeklyLayups[j];
        if (a.port_id !== b.port_id) continue;
        const as = a.dow * 1440 + a.arr_min_utc, ae = as + a.window_dwell_hrs * 60;
        const bs = b.dow * 1440 + b.arr_min_utc, be = bs + b.window_dwell_hrs * 60;
        let best = 0, os = 0, oe = 0;
        for (const sh of [-10080, 0, 10080]) {
          const s = Math.max(as, bs + sh), e = Math.min(ae, be + sh);
          if (e - s > best) { best = e - s; os = ((s % 10080) + 10080) % 10080; oe = ((e % 10080) + 10080) % 10080; }
        }
        if (best >= 60) {
          overlaps.push({
            port_name: a.port_name, vessel_a: a.vessel_name, vessel_b: b.vessel_name,
            overlap_hrs: +(best / 60).toFixed(2),
            window_label: `${DAY_NAMES[Math.floor(os / 1440)]} ${fmtHhmm(os % 1440)} – ${DAY_NAMES[Math.floor(oe / 1440)]} ${fmtHhmm(oe % 1440)}`
          });
        }
      }
    }

    // Sister pairs
    const sisterPairs = [];
    const imos = [...vesselsByImo.keys()].sort();
    for (let i = 0; i < imos.length; i++) {
      for (let j = i + 1; j < imos.length; j++) {
        const ia = imos[i], ib = imos[j];
        const pa = new Set((byImo.get(ia) || []).map((c) => c.port_id));
        const pb = new Set((byImo.get(ib) || []).map((c) => c.port_id));
        if (pa.size < 2 || pa.size !== pb.size || ![...pa].every((x) => pb.has(x))) continue;
        const sa = vesselsByImo.get(ia).median_sog_kt, sb = vesselsByImo.get(ib).median_sog_kt;
        if (!sa || !sb || Math.abs(sa - sb) / Math.max(sa, sb) > 0.05) continue;
        const refP = [...pa].sort()[0];
        const da = new Set((byImoPort.get(`${ia}|${refP}`) || []).map((c) => c.arrival_utc.slice(0, 10)));
        const db = new Set((byImoPort.get(`${ib}|${refP}`) || []).map((c) => c.arrival_utc.slice(0, 10)));
        const inter = [...da].filter((x) => db.has(x)).length;
        const share = inter / Math.max(Math.min(da.size, db.size), 1);
        if (share <= 0.15) sisterPairs.push({ imo_a: ia, vessel_a: vesselsByImo.get(ia).name, imo_b: ib, vessel_b: vesselsByImo.get(ib).name, same_day_overlap_pct: +(share * 100).toFixed(1) });
      }
    }

    const cleanVoy = snap.voyages.filter((v) => !v.deceptive_quarantined && !v.is_offshore_endpoint && v.origin_port_id !== v.destination_port_id);
    const allVoyByImo = new Map(), cleanVoyByImo = new Map();
    for (const v of snap.voyages) { if (!v.deceptive_quarantined) { if (!allVoyByImo.has(v.imo)) allVoyByImo.set(v.imo, []); allVoyByImo.get(v.imo).push(v); } }
    for (const v of cleanVoy) { if (!cleanVoyByImo.has(v.imo)) cleanVoyByImo.set(v.imo, []); cleanVoyByImo.get(v.imo).push(v); }
    for (const arr of allVoyByImo.values()) arr.sort((a, b) => a.departure_utc.localeCompare(b.departure_utc));
    for (const arr of cleanVoyByImo.values()) arr.sort((a, b) => a.departure_utc.localeCompare(b.departure_utc));
    const laneRefs = laneRefSpeeds(cleanVoy);

    // Detector 3: AIS-Off Dry-Dock Silence (0 shipyard pings required)
    const dryDocks = [], rejectedDarkGaps = [], absorbed = new Set();
    const sortedGaps = [...snap.ais_gaps].sort((a, b) => a.imo.localeCompare(b.imo) || a.start_utc.localeCompare(b.start_utc));
    for (const g of sortedGaps) {
      const gapH = +g.gap_hrs;
      const disp = g.disp_nm != null ? +g.disp_nm : haversineNm(g.start_lat, g.start_lon, g.end_lat, g.end_lon);
      const aS = nearestRepairAnchor(g.start_lat, g.start_lon, snap.wpi_meta, snap.shipyards);
      const aE = nearestRepairAnchor(g.end_lat, g.end_lon, snap.wpi_meta, snap.shipyards);
      const okAnchor = aS.dist_nm <= cfg.drydock_anchor_radius_nm && aE.dist_nm <= cfg.drydock_anchor_radius_nm;
      const okDisp = disp <= cfg.drydock_max_disp_nm;
      const okSog = Math.max(+g.start_sog_kt, +g.end_sog_kt) <= cfg.drydock_max_edge_sog_kt;
      const okDur = gapH >= cfg.drydock_silence_min_hrs;
      if (okDur && okAnchor && okDisp && okSog) {
        const tS = parseUtc(g.start_utc), tE = parseUtc(g.end_utc);
        const vInfo = vesselsByImo.get(g.imo) || {};
        const missed = Math.floor(gapH / Math.max(vInfo.median_cycle_hrs || 24, 4));
        let seaTrial = null;
        for (const v of (allVoyByImo.get(g.imo) || [])) {
          const vd = parseUtc(v.departure_utc);
          if (vd >= tE && vd <= tE + 86400000 && v.origin_port_id === v.destination_port_id && v.duration_hrs >= 0.5 && v.duration_hrs <= 4.5) {
            seaTrial = { port_name: v.origin_port, duration_hrs: v.duration_hrs, departure_utc: v.departure_utc };
            break;
          }
        }
        const pre = [], post = [];
        for (const v of (cleanVoyByImo.get(g.imo) || [])) {
          const ref = laneRefs.get(`${g.imo}|${v.origin_port_id}|${v.destination_port_id}`);
          if (!ref) continue;
          const pct = (v.avg_sog_kt - ref) / ref * 100;
          if (parseUtc(v.arrival_utc) <= tS) pre.push(pct);
          else if (parseUtc(v.departure_utc) >= tE) post.push(pct);
        }
        const preMed = pre.length ? median(pre.slice(-5)) : null;
        const postMed = post.length ? median(post.slice(0, 5)) : null;
        const rebound = (preMed !== null && postMed !== null) ? postMed - preMed : null;
        const reboundOk = rebound !== null && rebound >= cfg.rebound_min_pct;
        for (const c of snap.port_calls) {
          if (c.imo !== g.imo) continue;
          const ca = parseUtc(c.arrival_utc), cd = parseUtc(c.departure_utc);
          if (cd >= tS - 18 * 3600000 && cd <= tE + 18 * 3600000 && ca <= tE + 6 * 3600000 && cd >= tS - 6 * 3600000) absorbed.add(c.call_id);
        }
        const yPings = g.yard_pings_observed || 0;
        dryDocks.push({
          event_id: `DD_SIL_${String(dryDocks.length + 1).padStart(2, "0")}`,
          type: "INFERRED_DRY_DOCK_SILENCE", imo: g.imo, vessel_name: vInfo.name || g.imo,
          start_utc: g.start_utc, end_utc: g.end_utc, ais_off_hrs: +gapH.toFixed(2),
          ais_off_days: +(gapH / 24).toFixed(2), anchor_name: aS.anchor_name, port_region: aS.port_region,
          dry_dock_class: aS.dry_dock_class, anchor_dist_nm: aS.dist_nm,
          start_lat: g.start_lat, start_lon: g.start_lon, end_lat: g.end_lat, end_lon: g.end_lon,
          disp_nm: +disp.toFixed(2), yard_pings_observed: yPings, zero_yard_pings_required: true,
          missed_scheduled_cycles: missed, sea_trial_detected: !!seaTrial, sea_trial: seaTrial,
          pre_blackout_pct: preMed !== null ? +preMed.toFixed(2) : null,
          post_blackout_pct: postMed !== null ? +postMed.toFixed(2) : null,
          speed_rebound_pct: rebound !== null ? +rebound.toFixed(2) : null,
          antifouling_rebound_confirmed: reboundOk,
          suppressed_dark_ais_false_positive: true,
          confidence: (reboundOk || seaTrial) ? "VERIFIED_SILENCE" : "LIKELY_DRY_DOCK_SILENCE",
          detail: `AIS OFF ${gapH.toFixed(1)}h (${(gapH / 24).toFixed(1)}d) anchored at ${aS.anchor_name} (${aS.dist_nm} NM, ${yPings} yard pings); ~${missed} missed sailings${seaTrial ? `, sea trial ${seaTrial.duration_hrs}h` : ""}${rebound !== null ? `, rebound ${rebound >= 0 ? "+" : ""}${rebound.toFixed(1)}%` : ""}.`
        });
      } else if (gapH >= 4.0) {
        const rs = [];
        if (!okDur) rs.push(`short (${gapH.toFixed(1)}h < ${cfg.drydock_silence_min_hrs}h)`);
        if (!okAnchor) rs.push(`offshore (${aS.dist_nm} NM from basin)`);
        if (!okDisp) rs.push(`displaced (${disp.toFixed(1)} NM)`);
        if (!okSog) rs.push(`underway (${Math.max(g.start_sog_kt, g.end_sog_kt).toFixed(1)} kt)`);
        rejectedDarkGaps.push({
          gap_id: g.gap_id, imo: g.imo, vessel_name: (vesselsByImo.get(g.imo) || {}).name || g.imo,
          classification: "OPEN_SEA_DARK_GAP", start_utc: g.start_utc, end_utc: g.end_utc,
          gap_hrs: +gapH.toFixed(2), disp_nm: +disp.toFixed(2), start_lat: g.start_lat, start_lon: g.start_lon,
          end_lat: g.end_lat, end_lon: g.end_lon, reason: `Rejected as maintenance: ${rs.join(", ")}.`
        });
      }
    }

    // Detector 2: Unscheduled Repairs
    const schedByImo = new Map(schedules.map((s) => [s.imo, s]));
    const sisterMap = new Map();
    for (const sp of sisterPairs) { sisterMap.set(sp.imo_a, sp.vessel_b); sisterMap.set(sp.imo_b, sp.vessel_a); }
    const repairs = [];
    for (const c of snap.port_calls) {
      if (c.is_offshore || c.boundary_truncated || absorbed.has(c.call_id)) continue;
      const sc = schedByImo.get(c.imo);
      const isExpLayup = !!(sc && sc.pattern === "RECURRING_WEEKLY_LAYUP" && sc.port_id === c.port_id && sc.dow === c.arr_dow);
      const expH = expectedMap.has(`${c.imo}|${c.port_id}|${c.arr_dow}`) ? expectedMap.get(`${c.imo}|${c.port_id}|${c.arr_dow}`) : c.dwell_hrs;
      const excH = c.dwell_hrs - expH;
      const ratio = c.dwell_hrs / Math.max(expH, 1);
      if ((excH >= cfg.unsched_min_excess_hrs && ratio >= cfg.unsched_min_ratio) || (!isExpLayup && c.dwell_hrs >= cfg.unsched_non_layup_abs_hrs) || (isExpLayup && excH >= cfg.unsched_layup_excess_hrs)) {
        const ca = parseUtc(c.arrival_utc), cd = parseUtc(c.departure_utc);
        let inLeg = null, outLeg = null;
        for (const v of (cleanVoyByImo.get(c.imo) || [])) {
          const va = parseUtc(v.arrival_utc), vd = parseUtc(v.departure_utc);
          if (va <= ca + 3600000 && va >= ca - 6 * 3600000) inLeg = v;
          if (!outLeg && vd >= cd - 3600000 && vd <= cd + 6 * 3600000) outLeg = v;
        }
        const inPct = inLeg ? ((inLeg.avg_sog_kt - (laneRefs.get(`${c.imo}|${inLeg.origin_port_id}|${inLeg.destination_port_id}`) || inLeg.avg_sog_kt)) / (laneRefs.get(`${c.imo}|${inLeg.origin_port_id}|${inLeg.destination_port_id}`) || 1) * 100) : null;
        const outPct = outLeg ? ((outLeg.avg_sog_kt - (laneRefs.get(`${c.imo}|${outLeg.origin_port_id}|${outLeg.destination_port_id}`) || outLeg.avg_sog_kt)) / (laneRefs.get(`${c.imo}|${outLeg.origin_port_id}|${outLeg.destination_port_id}`) || 1) * 100) : null;
        const limpIn = inPct !== null && inPct <= cfg.limp_in_drop_pct;
        const recov = outPct !== null && Math.abs(outPct) <= 4;
        repairs.push({
          event_id: `REP_${String(repairs.length + 1).padStart(2, "0")}`, type: "UNSCHEDULED_REPAIR",
          imo: c.imo, vessel_name: c.vessel_name, port_name: c.port_name,
          start_utc: c.arrival_utc, end_utc: c.departure_utc, dwell_hrs: c.dwell_hrs,
          expected_dwell_hrs: expH, excess_hrs: +excH.toFixed(2), ratio: +ratio.toFixed(2),
          inbound_speed_pct: inPct !== null ? +inPct.toFixed(1) : null, limp_in_confirmed: limpIn,
          outbound_speed_pct: outPct !== null ? +outPct.toFixed(1) : null, post_repair_recovery: recov,
          sister_backup: sisterMap.get(c.imo) || null, lat: c.lat, lon: c.lon,
          confidence: (limpIn && recov) ? "HIGH" : (limpIn || excH >= 20 ? "MEDIUM" : "LOW"),
          detail: `${c.dwell_hrs.toFixed(1)}h stay at ${c.port_name} vs ${expH.toFixed(1)}h expected (+${excH.toFixed(1)}h, ${ratio.toFixed(1)}×)${limpIn ? `; limp-in ${inPct.toFixed(1)}%` : ""}${recov ? `, recovered ${outPct >= 0 ? "+" : ""}${outPct.toFixed(1)}%` : ""}${sisterMap.get(c.imo) ? `; backup ${sisterMap.get(c.imo)}` : ""}.`
        });
      }
    }

    // Detector 4: Progressive Fouling & Sustained Derating
    const ddSplits = new Map();
    for (const d of dryDocks) {
      if (!ddSplits.has(d.imo)) ddSplits.set(d.imo, []);
      ddSplits.get(d.imo).push(parseUtc(d.end_utc));
    }
    const speedAlerts = [], transients = [], profiles = {};
    for (const ves of snap.vessels) {
      const legs = cleanVoyByImo.get(ves.imo) || [];
      const splits = (ddSplits.get(ves.imo) || []).sort((a, b) => a - b);
      const resArr = [];
      for (const leg of legs) {
        const ref = laneRefs.get(`${ves.imo}|${leg.origin_port_id}|${leg.destination_port_id}`);
        if (!ref) continue;
        const pct = (leg.avg_sog_kt - ref) / ref * 100;
        const ms = parseUtc(leg.departure_utc);
        resArr.push({ dep_utc: leg.departure_utc, arr_utc: leg.arrival_utc, lane: `${leg.origin_port} → ${leg.destination_port}`, avg_sog_kt: leg.avg_sog_kt, ref_kt: +ref.toFixed(2), pct_delta: +pct.toFixed(2), segment: splits.filter((s) => ms >= s).length });
      }
      for (let i = 0; i < resArr.length; i++) {
        if (resArr[i].pct_delta <= -5) {
          const nextOk = i + 1 < resArr.length && Math.abs(resArr[i + 1].pct_delta) <= 3;
          const prevOk = i === 0 || Math.abs(resArr[i - 1].pct_delta) <= 3;
          if (nextOk && prevOk) transients.push({ imo: ves.imo, vessel_name: ves.name, dep_utc: resArr[i].dep_utc, pct_delta: resArr[i].pct_delta, lane: resArr[i].lane });
        }
      }
      const segMap = new Map();
      for (const r of resArr) { if (!segMap.has(r.segment)) segMap.set(r.segment, []); segMap.get(r.segment).push(r); }
      const latestSeg = segMap.size ? Math.max(...segMap.keys()) : 0;
      let bestSlope = 0, bestRho = 0;
      for (const [segId, sLegs] of [...segMap.entries()].sort((a, b) => a[0] - b[0])) {
        if (sLegs.length < 4) continue;
        const t0 = parseUtc(sLegs[0].dep_utc);
        const xs = sLegs.map((x) => (parseUtc(x.dep_utc) - t0) / 86400000);
        const ys = sLegs.map((x) => x.pct_delta);
        const spanD = xs[xs.length - 1] - xs[0];
        const slope30 = sLegs.length >= 6 ? theilSen30(xs, ys) : 0;
        const rho = sLegs.length >= 6 ? spearmanRho(xs, ys) : 0;
        const tr3 = median(ys.slice(-3));
        let c25 = 0; for (let i = ys.length - 1; i >= 0; i--) { if (ys[i] <= -2.5) c25++; else break; }
        let cSt = 0; for (let i = ys.length - 1; i >= 0; i--) { if (ys[i] <= cfg.derating_step_pct) cSt++; else break; }
        if (Math.abs(slope30) > Math.abs(bestSlope)) { bestSlope = slope30; bestRho = rho; }
        if (sLegs.length >= 6 && spanD >= 14 && slope30 <= cfg.fouling_slope_30d_pct && tr3 <= cfg.fouling_trailing_pct && c25 >= cfg.fouling_consec_legs && rho <= cfg.fouling_min_spearman) {
          const pen = ((1 / Math.max(0.5, 1 + tr3 / 100)) ** 3 - 1) * 100;
          speedAlerts.push({
            type: "HULL_FOULING_TREND", imo: ves.imo, vessel_name: ves.name, segment: segId,
            is_pre_drydock_segment: segId < latestSeg, slope_pct_per_30d: +slope30.toFixed(2),
            spearman_rho: +rho.toFixed(3), trailing_3_pct: +tr3.toFixed(2), excess_power_penalty_pct: +pen.toFixed(1),
            confidence: Math.abs(rho) >= 0.75 ? "HIGH" : "MEDIUM",
            detail: `Progressive fouling (${slope30.toFixed(1)}%/30d, ρ=${rho.toFixed(2)}, trailing ${tr3.toFixed(1)}%); cubic-law power +${pen.toFixed(1)}%.`
          });
        } else if (cSt >= cfg.derating_consec_legs) {
          const stMed = median(ys.slice(-cSt));
          const pen = ((1 / Math.max(0.5, 1 + stMed / 100)) ** 3 - 1) * 100;
          speedAlerts.push({
            type: "SUSTAINED_PROPULSION_DERATING", imo: ves.imo, vessel_name: ves.name, segment: segId,
            is_pre_drydock_segment: segId < latestSeg, slope_pct_per_30d: +slope30.toFixed(2),
            spearman_rho: +rho.toFixed(3), step_median_pct: +stMed.toFixed(2), consec_below_step: cSt,
            excess_power_penalty_pct: +pen.toFixed(1), confidence: cSt >= 6 ? "HIGH" : "MEDIUM",
            detail: `Sustained derating (${stMed.toFixed(1)}% over last ${cSt} legs, zero recovery); power penalty +${pen.toFixed(1)}%.`
          });
        }
      }
      let trend = null;
      const mainSeg = segMap.get(0) || [];
      if (mainSeg.length >= 4) {
        const t0 = parseUtc(mainSeg[0].dep_utc);
        const xs = mainSeg.map((x) => (parseUtc(x.dep_utc) - t0) / 86400000);
        const ys = mainSeg.map((x) => x.pct_delta);
        const sl = theilSen30(xs, ys) / 30;
        const ic = median(ys) - sl * median(xs);
        trend = { x0: mainSeg[0].dep_utc, y0: ic, x1: mainSeg[mainSeg.length - 1].dep_utc, y1: ic + sl * xs[xs.length - 1], slope30: +(sl * 30).toFixed(2) };
      }
      profiles[ves.imo] = { imo: ves.imo, name: ves.name, residuals: resArr, slope_pct_per_30d: +bestSlope.toFixed(2), spearman_rho: +bestRho.toFixed(3), trend_line: trend };
    }

    return {
      schedules, overlaps, sister_pairs: sisterPairs, dry_docks: dryDocks,
      rejected_dark_gaps: rejectedDarkGaps, unscheduled_repairs: repairs,
      speed_alerts: speedAlerts, transient_slowdowns: transients, speed_profiles: profiles,
      summary: {
        weekly_layups: schedules.filter((s) => s.pattern === "RECURRING_WEEKLY_LAYUP").length,
        routine_windows_total: schedules.filter((s) => s.pattern !== "ZERO_BUFFER_SCHEDULE").length,
        zero_buffer_vessels: schedules.filter((s) => s.pattern === "ZERO_BUFFER_SCHEDULE").length,
        dry_docks: dryDocks.length,
        unscheduled_repairs: repairs.length,
        fouling_alerts: speedAlerts.filter((a) => a.type === "HULL_FOULING_TREND").length,
        derating_alerts: speedAlerts.filter((a) => a.type === "SUSTAINED_PROPULSION_DERATING").length,
        rejected_dark_gaps: rejectedDarkGaps.length,
        transient_slowdowns_filtered: transients.length
      }
    };
  }

  function evalChecksJS(sc, res) {
    const sid = sc.id;
    const byImo = new Map(res.schedules.map((s) => [s.imo, s]));
    const dd = res.dry_docks, rep = res.unscheduled_repairs, spd = res.speed_alerts;
    const chk = (name, passed, expected, actual) => ({ name, passed: !!passed, expected, actual });
    const out = [];
    if (sid === "SCEN-00") {
      const hm = byImo.get("IMO9022611"), ss = byImo.get("IMO9323857"), ec = byImo.get("IMO9896440");
      const sf = byImo.get("IMO9725067"), ks = byImo.get("IMO9622588"), yp = byImo.get("IMO9966269");
      out.push(chk("HORIZON MIRACLE weekly Sat layup", hm && hm.pattern === "RECURRING_WEEKLY_LAYUP" && hm.dow_name === "Sat", "Sat ~28.7h (HIGH)", hm ? `${hm.dow_name} ${hm.window_dwell_hrs}h (${hm.confidence})` : "missing"));
      out.push(chk("SOUTHERN STAR 7 weekly Sat layup", ss && ss.pattern === "RECURRING_WEEKLY_LAYUP" && ss.dow_name === "Sat", "Sat ~36.8h (HIGH)", ss ? `${ss.dow_name} ${ss.window_dwell_hrs}h (${ss.confidence})` : "missing"));
      out.push(chk("EASTERN CAMELLIA zero-buffer flag", ec && ec.pattern === "ZERO_BUFFER_SCHEDULE", "ZERO_BUFFER_SCHEDULE", ec ? ec.pattern : "missing"));
      out.push(chk("STRAIT FALCON daily overnight", sf && sf.pattern === "DAILY_OVERNIGHT_WINDOW", "Daily ~16.0h", sf ? `${sf.pattern} ${sf.window_dwell_hrs}h` : "missing"));
      out.push(chk("KOREA SUNRISE alternating window", ks && ks.pattern === "ALTERNATING_PORT_WINDOW", "ALTERNATING_PORT_WINDOW", ks ? ks.pattern : "missing"));
      out.push(chk("YAMAGUCHI PEARL alternating window", yp && yp.pattern === "ALTERNATING_PORT_WINDOW", "ALTERNATING_PORT_WINDOW", yp ? yp.pattern : "missing"));
      out.push(chk("Busan Sat layup overlap detected", res.overlaps.length >= 1, ">=1 (~8.7h)", res.overlaps.length ? `${res.overlaps[0].overlap_hrs}h` : "0"));
      out.push(chk("Counter-phase sister pair found", res.sister_pairs.some((p) => [p.imo_a, p.imo_b].sort().join(",") === "IMO9622588,IMO9966269"), "KS ↔ YP", String(res.sister_pairs.length)));
      out.push(chk("Zero dry-dock FPs", dd.length === 0, "0", String(dd.length)));
      out.push(chk("Zero unscheduled repair FPs", rep.length === 0, "0", String(rep.length)));
      out.push(chk("Zero fouling/derating FPs", spd.length === 0, "0", String(spd.length)));
      out.push(chk("Dec 4 weather dip rejected", res.transient_slowdowns.some((t) => t.imo === "IMO9022611" && t.pct_delta <= -15), "Rejected", String(res.transient_slowdowns.length)));
    } else if (sid === "SCEN-01") {
      const d = dd.find((x) => x.imo === "IMO9896440");
      out.push(chk("AIS-off dry-dock (0 yard pings)", d && d.yard_pings_observed === 0, "1 silence, 0 pings", d ? `1 (${d.yard_pings_observed} pings)` : "0"));
      out.push(chk("Duration ~240h at Busan basin", d && d.ais_off_hrs >= 235 && d.port_region === "Busan", "240h Busan", d ? `${d.ais_off_hrs}h ${d.port_region}` : "missing"));
      out.push(chk("Missed cycles >= 8", d && d.missed_scheduled_cycles >= 8, ">=8", String(d ? d.missed_scheduled_cycles : 0)));
      out.push(chk("Post-refit sea trial detected", d && d.sea_trial_detected, "True", String(d ? d.sea_trial_detected : false)));
      out.push(chk("Antifouling rebound >= +3.5%", d && d.antifouling_rebound_confirmed, ">= +3.5%", d && d.speed_rebound_pct != null ? `+${d.speed_rebound_pct}%` : "n/a"));
      out.push(chk("Dark-AIS FP suppressed", d && d.confidence === "VERIFIED_SILENCE", "VERIFIED_SILENCE", d ? d.confidence : "missing"));
      out.push(chk("No double-counted repair", rep.length === 0, "0", String(rep.length)));
    } else if (sid === "SCEN-02") {
      const a = spd.find((x) => x.imo === "IMO9896440" && x.type === "HULL_FOULING_TREND");
      out.push(chk("Progressive biofouling detected", !!a, "HULL_FOULING_TREND", a ? a.type : "missing"));
      out.push(chk("Slope ~ -4.8%/30d", a && a.slope_pct_per_30d <= -3.5 && a.slope_pct_per_30d >= -6.5, "-6.5 to -3.5%/30d", a ? `${a.slope_pct_per_30d}%/30d` : "n/a"));
      out.push(chk("Spearman rho <= -0.80", a && a.spearman_rho <= -0.80, "<= -0.80", a ? String(a.spearman_rho) : "n/a"));
      out.push(chk("Cubic-law power >= +25%", a && a.excess_power_penalty_pct >= 25, ">= +25%", a ? `+${a.excess_power_penalty_pct}%` : "n/a"));
      out.push(chk("Zero DD / repair FPs", dd.length === 0 && rep.length === 0, "0 / 0", `${dd.length} / ${rep.length}`));
    } else if (sid === "SCEN-03") {
      const r = rep.find((x) => x.imo === "IMO9622588");
      out.push(chk("Unscheduled Busan repair", r && r.dwell_hrs >= 41 && r.port_name === "Busan", "42.5h Busan", r ? `${r.dwell_hrs}h ${r.port_name}` : "missing"));
      out.push(chk("Limp-in corroborated", r && r.limp_in_confirmed, "True (<= -15%)", r ? `${r.limp_in_confirmed} (${r.inbound_speed_pct}%)` : "n/a"));
      out.push(chk("Recovery corroborated", r && r.post_repair_recovery, "True (±4%)", r ? `${r.post_repair_recovery} (${r.outbound_speed_pct}%)` : "n/a"));
      out.push(chk("Sister backup identified", r && r.sister_backup === "YAMAGUCHI PEARL", "YAMAGUCHI PEARL", r ? String(r.sister_backup) : "None"));
      out.push(chk("Zero DD / speed FPs", dd.length === 0 && spd.length === 0, "0 / 0", `${dd.length} / ${spd.length}`));
    } else if (sid === "SCEN-04") {
      const d = spd.find((x) => x.imo === "IMO9725067" && x.type === "SUSTAINED_PROPULSION_DERATING");
      out.push(chk("Propulsion derating detected", !!d, "SUSTAINED_PROPULSION_DERATING", d ? d.type : "missing"));
      out.push(chk("Step median ~ -11.5%", d && d.step_median_pct <= -9.5 && d.step_median_pct >= -13.5, "-13.5 to -9.5%", d ? `${d.step_median_pct}%` : "n/a"));
      out.push(chk("8 consecutive legs flagged", d && d.consec_below_step === 8, "8", String(d ? d.consec_below_step : 0)));
      out.push(chk("Zero DD / repair FPs", dd.length === 0 && rep.length === 0, "0 / 0", `${dd.length} / ${rep.length}`));
    } else if (sid === "SCEN-05") {
      const d = dd.find((x) => x.imo === "IMO9323857");
      const preF = spd.filter((x) => x.imo === "IMO9323857" && x.type === "HULL_FOULING_TREND" && x.is_pre_drydock_segment);
      const postF = spd.filter((x) => x.imo === "IMO9323857" && !x.is_pre_drydock_segment);
      out.push(chk("Ulsan 7d AIS-off DD (0 yard pings)", d && d.port_region === "Ulsan" && d.ais_off_hrs >= 165 && d.yard_pings_observed === 0, "168h Ulsan, 0 pings", d ? `${d.ais_off_hrs}h ${d.port_region}` : "missing"));
      out.push(chk("Rebound >= +5%", d && d.speed_rebound_pct >= 5, ">= +5%", d && d.speed_rebound_pct != null ? `+${d.speed_rebound_pct}%` : "n/a"));
      out.push(chk("Pre-dock fouling segment found", preF.length === 1, "1", String(preF.length)));
      out.push(chk("Post-dock segment clean", postF.length === 0, "0", String(postF.length)));
      out.push(chk("No double-counted repair", rep.length === 0, "0", String(rep.length)));
    } else if (sid === "SCEN-06") {
      const osea = res.rejected_dark_gaps.filter((g) => g.gap_id === "SYNTH_GAP_OPENSEA_CTRL");
      out.push(chk("Open-sea dark gap rejected", osea.length === 1, "OPEN_SEA_DARK_GAP", String(osea.length)));
      out.push(chk("1-leg -22% typhoon dip filtered", res.transient_slowdowns.some((t) => t.imo === "IMO9323857" && t.pct_delta <= -18), "Filtered", String(res.transient_slowdowns.filter((t) => t.imo === "IMO9323857").length)));
      out.push(chk("Zero DD FPs", dd.length === 0, "0", String(dd.length)));
      out.push(chk("Zero unscheduled repair FPs", rep.length === 0, "0", String(rep.length)));
      out.push(chk("Zero fouling/derating FPs", spd.length === 0, "0", String(spd.length)));
    } else if (sid === "SCEN-07") {
      const hm = byImo.get("IMO9022611"), ss = byImo.get("IMO9323857");
      out.push(chk("26d Sat layup MEDIUM (HM)", hm && hm.confidence === "MEDIUM", "MEDIUM", hm ? `${hm.confidence} (${hm.weeks_observed}/${hm.weeks_total}w)` : "missing"));
      out.push(chk("26d Sat layup MEDIUM (SS7)", ss && ss.confidence === "MEDIUM", "MEDIUM", ss ? `${ss.confidence} (${ss.weeks_observed}/${ss.weeks_total}w)` : "missing"));
      out.push(chk("Zero maintenance FPs on 26d", dd.length === 0 && rep.length === 0 && spd.length === 0, "0/0/0", `${dd.length}/${rep.length}/${spd.length}`));
    }
    return out;
  }

  // --- Rendering ---
  function renderSidebar() {
    const nav = document.getElementById("scenarioNav");
    nav.innerHTML = PAYLOAD.scenarios.map((sc, idx) => {
      const res = idx === activeScenIdx && activeResult ? activeResult : runInferenceJS(sc.snapshot, liveCfg);
      const checks = evalChecksJS(sc, res);
      const pass = checks.filter((c) => c.passed).length;
      const ok = pass === checks.length;
      const code = sc.id.replace("SCEN-", "S");
      return `
        <button type="button" class="sidebar-nav-item ${idx === activeScenIdx ? "active" : ""}" style="--item-accent-color:${sc.accent}" data-idx="${idx}">
          <span class="item-icon-box" aria-hidden="true">${code}</span>
          <span class="item-text">
            <span class="item-title">${esc(sc.short_title)}</span>
            <span class="item-meta">${esc(sc.badge)} · ${Math.round(sc.snapshot.obs_days)}d</span>
          </span>
          <span class="item-score ${ok ? "score-pass" : "score-fail"}">${pass}/${checks.length}</span>
        </button>`;
    }).join("");
    nav.querySelectorAll(".sidebar-nav-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeScenIdx = Number(btn.dataset.idx);
        renderAll();
      });
    });
  }

  function renderTimeline(sc, res) {
    const snap = sc.snapshot;
    const t0 = parseUtc(snap.start_utc);
    const t1 = parseUtc(snap.as_of_utc);
    const span = Math.max(86400000, t1 - t0);
    const W = 1040, L = 166, R = 18, T = 36, rowH = 44, gapY = 8;
    const plotW = W - L - R;
    const H = T + snap.vessels.length * (rowH + gapY) + 28;
    const xOf = (ms) => L + Math.max(0, Math.min(1, (ms - t0) / span)) * plotW;

    const schedByImo = new Map(res.schedules.map((s) => [s.imo, s]));
    const repByKey = new Map(res.unscheduled_repairs.map((r) => [`${r.imo}|${r.start_utc}`, r]));

    // Date ticks every 7 days
    let ticks = "";
    const firstDay = new Date(t0);
    for (let ms = firstDay.getTime(); ms <= t1; ms += 7 * 86400000) {
      const x = xOf(ms);
      const lbl = new Date(ms).toISOString().slice(5, 10);
      ticks += `<line x1="${x.toFixed(1)}" y1="${T - 6}" x2="${x.toFixed(1)}" y2="${H - 22}" stroke="var(--border-subtle)" stroke-dasharray="3,4" stroke-width="1"/>`;
      ticks += `<text x="${x.toFixed(1)}" y="${T - 12}" font-size="11" fill="var(--text-muted)" text-anchor="middle">${lbl}</text>`;
    }

    let rowsSvg = "";
    snap.vessels.forEach((ves, ri) => {
      const y = T + ri * (rowH + gapY);
      const sched = schedByImo.get(ves.imo);
      const isZero = sched && sched.pattern === "ZERO_BUFFER_SCHEDULE";
      rowsSvg += `<rect x="${L}" y="${y}" width="${plotW}" height="${rowH}" rx="6" fill="var(--bg-subtle)" stroke="var(--border-subtle)" stroke-width="1"/>`;
      rowsSvg += `<text x="${L - 10}" y="${y + 18}" font-size="12" font-weight="700" fill="var(--text-primary)" text-anchor="end">${esc(ves.name)}</text>`;
      const tag = sched ? (sched.pattern === "RECURRING_WEEKLY_LAYUP" ? `${sched.dow_name} ${sched.window_dwell_hrs}h` : sched.pattern === "ZERO_BUFFER_SCHEDULE" ? `ZERO BUF (${ves.uw_hrs_per_day}h/d)` : sched.pattern === "DAILY_OVERNIGHT_WINDOW" ? `Nightly ${sched.window_dwell_hrs}h` : `Alt 48h · ${sched.window_dwell_hrs}h`) : "–";
      rowsSvg += `<text x="${L - 10}" y="${y + 33}" font-size="10.5" fill="${isZero ? "var(--warn)" : "var(--text-secondary)"}" text-anchor="end">${esc(tag)}</text>`;

      // Regular port calls
      for (const c of snap.port_calls) {
        if (c.imo !== ves.imo || c.is_offshore) continue;
        const x1 = xOf(parseUtc(c.arrival_utc));
        const x2 = xOf(parseUtc(c.departure_utc));
        const w = Math.max(2.5, x2 - x1);
        const isRep = repByKey.has(`${c.imo}|${c.arrival_utc}`);
        const isLayup = sched && sched.pattern === "RECURRING_WEEKLY_LAYUP" && sched.port_id === c.port_id && sched.dow === c.arr_dow && c.dwell_hrs >= 16;
        const fill = isRep ? "#fb7185" : isLayup ? "#34d399" : isZero ? "#f59e0b" : "#38bdf8";
        const info = `${ves.name} · ${c.port_name} · ${c.dwell_hrs.toFixed(1)}h (${fmtIsoShort(c.arrival_utc)} → ${fmtIsoShort(c.departure_utc)}) · ${isRep ? "UNSCHEDULED REPAIR" : isLayup ? "RECURRING WEEKLY LAYUP" : isZero ? "ZERO-BUFFER TURN" : "PORT CALL"}`;
        rowsSvg += `<rect class="tl-bar" x="${x1.toFixed(1)}" y="${y + 7}" width="${w.toFixed(1)}" height="${rowH - 14}" rx="2.5" fill="${fill}" opacity="${isRep ? 1 : 0.88}" data-info="${esc(info)}" style="cursor:pointer"/>`;
      }

      // AIS-Off Dry-Dock Silence overlays
      for (const dd of res.dry_docks) {
        if (dd.imo !== ves.imo) continue;
        const x1 = xOf(parseUtc(dd.start_utc));
        const x2 = xOf(parseUtc(dd.end_utc));
        const w = Math.max(10, x2 - x1);
        const info = `AIS-OFF DRY-DOCK SILENCE · ${ves.name} · ${dd.ais_off_hrs}h (${dd.ais_off_days}d) anchored at ${dd.anchor_name} (${dd.anchor_dist_nm} NM, ${dd.yard_pings_observed} yard pings) · ~${dd.missed_scheduled_cycles} missed sailings${dd.speed_rebound_pct != null ? ` · rebound +${dd.speed_rebound_pct}%` : ""}`;
        rowsSvg += `<rect class="tl-bar" x="${x1.toFixed(1)}" y="${y + 3}" width="${w.toFixed(1)}" height="${rowH - 6}" rx="4" fill="url(#hatchPurple)" stroke="#a78bfa" stroke-width="2" data-info="${esc(info)}" style="cursor:pointer"/>`;
        rowsSvg += `<text x="${(x1 + w / 2).toFixed(1)}" y="${y + rowH / 2 + 4}" font-size="10.5" font-weight="700" fill="#ffffff" text-anchor="middle" pointer-events="none">AIS OFF ${dd.ais_off_days}d</text>`;
      }

      // Rejected open-sea gaps (small dashed tick)
      for (const rg of res.rejected_dark_gaps) {
        if (rg.imo !== ves.imo) continue;
        const x1 = xOf(parseUtc(rg.start_utc));
        const x2 = xOf(parseUtc(rg.end_utc));
        const info = `REJECTED OPEN-SEA DARK GAP · ${ves.name} · ${rg.gap_hrs}h (${rg.disp_nm} NM disp) · ${rg.reason}`;
        rowsSvg += `<rect class="tl-bar" x="${x1.toFixed(1)}" y="${y + rowH - 8}" width="${Math.max(4, x2 - x1).toFixed(1)}" height="5" rx="2" fill="#94a3b8" stroke="#0f172a" stroke-width="0.6" data-info="${esc(info)}" style="cursor:pointer"/>`;
      }
    });

    const wrap = document.getElementById("timelineSvgWrap");
    wrap.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="62-day fleet maintenance swimlane timeline">
      <defs>
        <pattern id="hatchPurple" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="8" height="8" fill="#5b21b6" opacity="0.88"/>
          <line x1="0" y1="0" x2="0" y2="8" stroke="#c4b5fd" stroke-width="3" opacity="0.7"/>
        </pattern>
      </defs>
      ${ticks}${rowsSvg}
    </svg>`;
    const insp = document.getElementById("timelineInspector");
    wrap.querySelectorAll(".tl-bar").forEach((el) => {
      const show = () => { insp.textContent = el.dataset.info; };
      el.addEventListener("mouseenter", show);
      el.addEventListener("click", show);
    });

    // Lists
    const sl = document.getElementById("scheduleList");
    const items = [];
    for (const s of res.schedules) {
      const cls = s.pattern === "ZERO_BUFFER_SCHEDULE" ? "warn" : s.pattern === "RECURRING_WEEKLY_LAYUP" ? "ok" : "";
      items.push(`<li class="finding-item ${cls}"><div class="finding-head"><span>${esc(s.vessel_name)}</span><span class="status-tag ${cls === "ok" ? "pass" : cls === "warn" ? "warn" : "info"}">${esc(s.pattern.replace(/_/g, " "))}</span></div><div>${esc(s.note)}</div></li>`);
    }
    for (const ov of res.overlaps) {
      items.push(`<li class="finding-item warn"><div class="finding-head"><span>⚠ Port Layup Overlap @ ${esc(ov.port_name)}</span><span class="mono">${ov.overlap_hrs}h</span></div><div>${esc(ov.vessel_a)} &amp; ${esc(ov.vessel_b)} overlap ${esc(ov.window_label)} (concurrent berth/crew demand).</div></li>`);
    }
    for (const sp of res.sister_pairs) {
      items.push(`<li class="finding-item ok"><div class="finding-head"><span>Counter-Phase Sister Pair</span><span class="mono">${sp.same_day_overlap_pct}% overlap</span></div><div>${esc(sp.vessel_a)} ↔ ${esc(sp.vessel_b)} provide built-in 48h outage backup on Busan ↔ Shimonoseki.</div></li>`);
    }
    sl.innerHTML = items.join("");

    const el = document.getElementById("eventList");
    const evs = [];
    for (const d of res.dry_docks) {
      evs.push(`<li class="finding-item violet"><div class="finding-head"><span>${esc(d.vessel_name)} · ${esc(d.type)}</span><span class="status-tag violet">${esc(d.confidence)}</span></div><div>${esc(d.detail)}</div></li>`);
    }
    for (const r of res.unscheduled_repairs) {
      evs.push(`<li class="finding-item bad"><div class="finding-head"><span>${esc(r.vessel_name)} · ${esc(r.type)}</span><span class="status-tag fail">${esc(r.confidence)}</span></div><div>${esc(r.detail)}</div></li>`);
    }
    for (const a of res.speed_alerts) {
      evs.push(`<li class="finding-item warn"><div class="finding-head"><span>${esc(a.vessel_name)} · ${esc(a.type)}</span><span class="status-tag warn">${esc(a.confidence)}</span></div><div>${esc(a.detail)}</div></li>`);
    }
    for (const g of res.rejected_dark_gaps) {
      evs.push(`<li class="finding-item"><div class="finding-head"><span>${esc(g.vessel_name)} · Rejected Dark Gap</span><span class="mono">${g.gap_hrs}h</span></div><div>${esc(g.reason)}</div></li>`);
    }
    for (const t of res.transient_slowdowns) {
      evs.push(`<li class="finding-item"><div class="finding-head"><span>${esc(t.vessel_name)} · Filtered Weather/Traffic Dip</span><span class="mono">${t.pct_delta}%</span></div><div>${esc(t.dep_utc.slice(0, 10))} (${esc(t.lane)}) — single-leg dip followed by immediate recovery.</div></li>`);
    }
    el.innerHTML = evs.length ? evs.join("") : `<li class="finding-item ok">No emergent events fired.</li>`;
  }

  function renderLab(sc, res) {
    const snap = sc.snapshot;
    const chips = document.getElementById("vesselChips");
    chips.innerHTML = snap.vessels.map((v) =>
      `<button type="button" class="chip-btn" aria-pressed="${v.imo === activeVesselImo}" data-imo="${v.imo}">${esc(v.name)}</button>`
    ).join("");
    chips.querySelectorAll(".chip-btn").forEach((b) => b.addEventListener("click", () => { activeVesselImo = b.dataset.imo; renderLab(sc, res); }));

    const ves = snap.vessels.find((v) => v.imo === activeVesselImo) || snap.vessels[0];
    const calls = snap.port_calls.filter((c) => c.imo === ves.imo && !c.is_offshore && !c.boundary_truncated);
    const maxD = Math.max(20, ...calls.map((c) => c.dwell_hrs)) * 1.1;
    const sched = res.schedules.find((s) => s.imo === ves.imo);
    document.getElementById("dwellChartSub").textContent = sched ? sched.note : ves.name;

    // Dwell strip SVG
    const W = 520, H = 250, L = 46, R = 16, T = 20, B = 32;
    const pW = W - L - R, pH = H - T - B;
    const yD = (h) => T + pH - (h / maxD) * pH;
    let dSvg = "";
    for (let v = 0; v <= maxD; v += Math.ceil(maxD / 4 / 5) * 5) {
      dSvg += `<line x1="${L}" y1="${yD(v).toFixed(1)}" x2="${W - R}" y2="${yD(v).toFixed(1)}" stroke="var(--border-subtle)" stroke-dasharray="3,3"/>`;
      dSvg += `<text x="${L - 8}" y="${(yD(v) + 4).toFixed(1)}" font-size="11" fill="var(--text-muted)" text-anchor="end">${v}h</text>`;
    }
    DAY_NAMES.forEach((dn, di) => {
      const cx = L + ((di + 0.5) / 7) * pW;
      dSvg += `<text x="${cx.toFixed(1)}" y="${H - 10}" font-size="11.5" font-weight="600" fill="var(--text-secondary)" text-anchor="middle">${dn}</text>`;
    });
    if (sched && sched.baseline_turn_hrs) {
      const yB = yD(sched.baseline_turn_hrs);
      dSvg += `<line x1="${L}" y1="${yB.toFixed(1)}" x2="${W - R}" y2="${yB.toFixed(1)}" stroke="#38bdf8" stroke-dasharray="6,4" stroke-width="1.5"/>`;
    }
    calls.forEach((c, idx) => {
      const jitter = ((idx * 17) % 11 - 5) * 3.1;
      const cx = L + ((c.arr_dow + 0.5) / 7) * pW + jitter;
      const cy = yD(c.dwell_hrs);
      const isRep = res.unscheduled_repairs.some((r) => r.imo === c.imo && r.start_utc === c.arrival_utc);
      const isLayup = sched && sched.pattern === "RECURRING_WEEKLY_LAYUP" && sched.dow === c.arr_dow && c.dwell_hrs >= 16;
      const col = isRep ? "#fb7185" : isLayup ? "#34d399" : c.port_id === "WPI_60390" ? "#38bdf8" : "#f59e0b";
      dSvg += `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${isRep ? 6 : 4.2}" fill="${col}" stroke="var(--bg-surface)" stroke-width="1"><title>${esc(c.port_name)} · ${c.dwell_hrs}h · ${fmtIsoShort(c.arrival_utc)}</title></circle>`;
    });
    document.getElementById("dwellChartWrap").innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Day of week dwell strip chart">${dSvg}</svg>`;

    // Speed residual SVG
    const prof = res.speed_profiles[ves.imo] || { residuals: [], slope_pct_per_30d: 0, spearman_rho: 0 };
    const rArr = prof.residuals || [];
    const ddVes = res.dry_docks.filter((d) => d.imo === ves.imo);
    document.getElementById("speedChartSub").textContent = `Theil-Sen slope: ${prof.slope_pct_per_30d >= 0 ? "+" : ""}${prof.slope_pct_per_30d}%/30d · Spearman ρ = ${prof.spearman_rho}`;
    const t0 = parseUtc(snap.start_utc), t1 = parseUtc(snap.as_of_utc);
    const span = Math.max(86400000, t1 - t0);
    const xT = (iso) => L + Math.max(0, Math.min(1, (parseUtc(iso) - t0) / span)) * pW;
    const minY = Math.min(-14, ...rArr.map((r) => r.pct_delta)) - 2;
    const maxY = Math.max(6, ...rArr.map((r) => r.pct_delta)) + 2;
    const yP = (p) => T + pH - ((p - minY) / (maxY - minY)) * pH;
    let sSvg = "";
    for (const lv of [-20, -15, -10, -5, 0, 5]) {
      if (lv < minY || lv > maxY) continue;
      sSvg += `<line x1="${L}" y1="${yP(lv).toFixed(1)}" x2="${W - R}" y2="${yP(lv).toFixed(1)}" stroke="${lv === 0 ? "var(--border-strong)" : "var(--border-subtle)"}" stroke-dasharray="${lv === 0 ? "" : "3,3"}"/>`;
      sSvg += `<text x="${L - 8}" y="${(yP(lv) + 4).toFixed(1)}" font-size="11" fill="var(--text-muted)" text-anchor="end">${lv}%</text>`;
    }
    ddVes.forEach((d) => {
      const dx1 = xT(d.start_utc), dx2 = xT(d.end_utc);
      sSvg += `<rect x="${dx1.toFixed(1)}" y="${T}" width="${Math.max(4, dx2 - dx1).toFixed(1)}" height="${pH}" fill="#a78bfa" opacity="0.22"/>`;
      sSvg += `<text x="${((dx1 + dx2) / 2).toFixed(1)}" y="${T + 13}" font-size="10" font-weight="700" fill="#a78bfa" text-anchor="middle">AIS OFF</text>`;
    });
    if (prof.trend_line) {
      const tl = prof.trend_line;
      sSvg += `<line x1="${xT(tl.x0).toFixed(1)}" y1="${yP(tl.y0).toFixed(1)}" x2="${xT(tl.x1).toFixed(1)}" y2="${yP(tl.y1).toFixed(1)}" stroke="#f59e0b" stroke-width="2" stroke-dasharray="6,4"/>`;
    }
    rArr.forEach((r) => {
      const cx = xT(r.dep_utc), cy = yP(r.pct_delta);
      const col = r.pct_delta <= -6 ? "#fb7185" : r.pct_delta <= -3 ? "#f59e0b" : r.segment > 0 ? "#34d399" : "#38bdf8";
      sSvg += `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="3.6" fill="${col}"><title>${esc(r.lane)} · ${r.avg_sog_kt} kt (ref ${r.ref_kt} kt, ${r.pct_delta}%) · ${r.dep_utc.slice(0, 10)}</title></circle>`;
    });
    sSvg += `<text x="${L}" y="${H - 10}" font-size="11" fill="var(--text-muted)">${snap.start_utc.slice(5, 10)}</text>`;
    sSvg += `<text x="${W - R}" y="${H - 10}" font-size="11" fill="var(--text-muted)" text-anchor="end">${snap.as_of_utc.slice(5, 10)}</text>`;
    document.getElementById("speedChartWrap").innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Lane-normalized speed residual trend">${sSvg}</svg>`;

    // Vessel telemetry strip
    document.getElementById("vesselTelemetryGrid").innerHTML = [
      ["Underway Hours", `${ves.underway_hrs.toFixed(1)} h (${ves.uw_hrs_per_day.toFixed(1)} h/d)`],
      ["Utilization", `${ves.utilization_pct.toFixed(1)}% underway`],
      ["Clean Distance", `${ves.clean_nm.toLocaleString()} NM`],
      ["Cubic Load Hours", `${ves.cubic_load_hours.toFixed(1)} eq-h`],
      ["Port Cycles", `${ves.port_cycles} calls · med ${ves.median_cycle_hrs}h`],
      ["Pings Clean / Quar.", `${ves.pings_clean.toLocaleString()} / ${ves.pings_quarantined}`],
    ].map(([k, val]) => `<div class="kpi-card"><span class="kpi-label">${esc(k)}</span><div style="font-size:16px;font-weight:750;font-variant-numeric:tabular-nums">${esc(val)}</div></div>`).join("");
  }

  function renderCompare(sc, res) {
    const nv = sc.naive;
    document.getElementById("naiveTotal").textContent = nv.total_flags;
    const smartCount = res.dry_docks.length + res.unscheduled_repairs.length + res.speed_alerts.length;
    document.getElementById("smartTotal").textContent = smartCount;

    document.getElementById("naiveList").innerHTML = [
      `<li class="finding-item bad"><div class="finding-head"><span>Unscheduled Repairs (&gt;20h)</span><span class="mono">${nv.repair_count}</span></div><div>Falsely flags every recurring Saturday layup by HORIZON MIRACLE &amp; SOUTHERN STAR 7.</div></li>`,
      `<li class="finding-item bad"><div class="finding-head"><span>Dark-Fleet Evasion (&gt;6h gap)</span><span class="mono">${nv.dark_gap_count}</span></div><div>Zero AIS-off dry-dock inference — misclassifies port-anchored dry-docks as evasion.</div></li>`,
      `<li class="finding-item bad"><div class="finding-head"><span>Speed Drop (&lt;0.88× vessel median)</span><span class="mono">${nv.speed_count}</span></div><div>Falsely flags directional routes (EASTERN CAMELLIA 12.7 vs 18.8 kt) &amp; 1-leg weather dips.</div></li>`,
    ].join("");

    document.getElementById("smartList").innerHTML = [
      `<li class="finding-item ok"><div class="finding-head"><span>Routine Layups Modeled</span><span class="mono">${res.summary.routine_windows_total} (+${res.summary.zero_buffer_vessels} zero-buf)</span></div><div>Learns Saturday 28.7h / 36.8h, daily 16h, &amp; alternating 48h baselines automatically.</div></li>`,
      `<li class="finding-item violet"><div class="finding-head"><span>AIS-Off Dry-Dock Silences (0 Yard Pings)</span><span class="mono">${res.dry_docks.length}</span></div><div>Rejects ${res.rejected_dark_gaps.length} open-sea/short gaps while catching port-anchored blackouts.</div></li>`,
      `<li class="finding-item ok"><div class="finding-head"><span>Unscheduled Repairs &amp; Speed Alerts</span><span class="mono">${res.unscheduled_repairs.length} rep · ${res.speed_alerts.length} spd</span></div><div>Filters ${res.transient_slowdowns.length} transient weather dip(s); splits segments cleanly after dry-dock return.</div></li>`,
    ].join("");
  }

  function renderMap(sc, res) {
    const [minLon, minLat, maxLon, maxLat] = PAYLOAD.map_bbox;
    const W = 960, H = 410;
    const proj = (lat, lon) => [
      ((lon - minLon) / (maxLon - minLon)) * W,
      ((maxLat - lat) / (maxLat - minLat)) * H
    ];

    let paths = "";
    for (const ring of PAYLOAD.coastlines) {
      const d = ring.map((p, i) => {
        const [x, y] = proj(p[0], p[1]);
        return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
      }).join("") + "Z";
      paths += `<path d="${d}" fill="var(--land)" stroke="var(--land-stroke)" stroke-width="0.9"/>`;
    }

    let markers = "";
    // Shipyards
    for (const y of sc.snapshot.shipyards) {
      const [x, py] = proj(y.lat, y.lon);
      const info = `Shipyard Basin Anchor: ${y.name} (${y.port_region}) · Class: ${y.dry_dock_class} · ${y.lat}, ${y.lon} (approach radius ${y.radius_nm} NM; zero on-block pings needed)`;
      markers += `<circle class="mp-pt" cx="${x.toFixed(1)}" cy="${py.toFixed(1)}" r="10" fill="#a78bfa" opacity="0.22" stroke="#a78bfa" stroke-width="1.3" stroke-dasharray="3,2" data-info="${esc(info)}" style="cursor:pointer"/>`;
      markers += `<circle class="mp-pt" cx="${x.toFixed(1)}" cy="${py.toFixed(1)}" r="4" fill="#a78bfa" data-info="${esc(info)}" style="cursor:pointer"/>`;
    }
    // WPI Ports
    for (const w of sc.snapshot.wpi_meta) {
      const [x, py] = proj(w.lat, w.lon);
      const col = w.repair_capable ? "#38bdf8" : "#94a3b8";
      const info = `WPI Port: ${w.name} (${w.port_id}) · Dry Dock: ${w.dry_dock} · Repairs: ${w.repairs} · Railway: ${w.railway} · Anchor eligible: ${w.repair_capable ? "YES" : "No"}`;
      markers += `<circle class="mp-pt" cx="${x.toFixed(1)}" cy="${py.toFixed(1)}" r="6" fill="${col}" stroke="var(--bg-surface)" stroke-width="1.4" data-info="${esc(info)}" style="cursor:pointer"/>`;
      markers += `<text x="${(x + 9).toFixed(1)}" y="${(py + 4).toFixed(1)}" font-size="11" font-weight="650" fill="var(--text-primary)" pointer-events="none">${esc(w.name)}</text>`;
    }
    // Active AIS-Off Dry-Dock Silences
    for (const d of res.dry_docks) {
      const [x, py] = proj(d.start_lat, d.start_lon);
      const info = `INFERRED AIS-OFF DRY-DOCK · ${d.vessel_name} · ${d.ais_off_hrs}h @ ${d.anchor_name} (${d.anchor_dist_nm} NM, ${d.yard_pings_observed} yard pings) · ${d.confidence}`;
      markers += `<circle class="mp-pt" cx="${x.toFixed(1)}" cy="${py.toFixed(1)}" r="16" fill="#34d399" opacity="0.25" stroke="#34d399" stroke-width="2.2" data-info="${esc(info)}" style="cursor:pointer"/>`;
      markers += `<circle class="mp-pt" cx="${x.toFixed(1)}" cy="${py.toFixed(1)}" r="5.5" fill="#34d399" stroke="#062c22" stroke-width="1.2" data-info="${esc(info)}" style="cursor:pointer"/>`;
    }
    // Rejected Open-Sea Dark Gaps
    for (const g of res.rejected_dark_gaps) {
      const [x1, y1] = proj(g.start_lat, g.start_lon);
      const [x2, y2] = proj(g.end_lat, g.end_lon);
      const info = `REJECTED OPEN-SEA DARK GAP · ${g.vessel_name} · ${g.gap_hrs}h (${g.disp_nm} NM disp) · ${g.reason}`;
      markers += `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" stroke="#fb7185" stroke-width="2" stroke-dasharray="5,4"/>`;
      markers += `<circle class="mp-pt" cx="${x1.toFixed(1)}" cy="${y1.toFixed(1)}" r="5" fill="#fb7185" stroke="#fff" stroke-width="1" data-info="${esc(info)}" style="cursor:pointer"/>`;
      markers += `<circle class="mp-pt" cx="${x2.toFixed(1)}" cy="${y2.toFixed(1)}" r="5" fill="#fb7185" stroke="#fff" stroke-width="1" data-info="${esc(info)}" style="cursor:pointer"/>`;
    }

    const wrap = document.getElementById("mapSvgWrap");
    wrap.innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="background:var(--ocean);border-radius:8px" role="img" aria-label="Korea Strait repair basin and AIS-off blackout map">${paths}${markers}</svg>`;
    const insp = document.getElementById("mapInspector");
    wrap.querySelectorAll(".mp-pt").forEach((el) => {
      el.addEventListener("mouseenter", () => { insp.textContent = el.dataset.info; });
      el.addEventListener("click", () => { insp.textContent = el.dataset.info; });
    });

    document.getElementById("wpiTableBody").innerHTML = sc.snapshot.wpi_meta.map((w) => `
      <tr>
        <th>${esc(w.name)}</th>
        <td data-label="WPI ID" class="mono">${esc(w.port_id)}</td>
        <td data-label="Dry Dock">${esc(w.dry_dock)}</td>
        <td data-label="Repairs">${esc(w.repairs)}</td>
        <td data-label="Railway">${esc(w.railway)}</td>
        <td data-label="Elec. Repair">${esc(w.electrical_repair)}</td>
        <td data-label="Anchor"><span class="status-tag ${w.repair_capable ? "pass" : "info"}">${w.repair_capable ? "ELIGIBLE" : "NO"}</span></td>
      </tr>`).join("");
  }

  function renderMatrix(checks) {
    document.getElementById("assertTableBody").innerHTML = checks.map((c) => `
      <tr>
        <th>${esc(c.name)}</th>
        <td data-label="Expected" class="mono">${esc(c.expected)}</td>
        <td data-label="Actual" class="mono">${esc(c.actual)}</td>
        <td data-label="Status"><span class="status-tag ${c.passed ? "pass" : "fail"}">${c.passed ? "PASS" : "FAIL"}</span></td>
      </tr>`).join("");
  }

  function renderAll() {
    const sc = PAYLOAD.scenarios[activeScenIdx];
    activeResult = runInferenceJS(sc.snapshot, liveCfg);
    const checks = evalChecksJS(sc, activeResult);
    const pass = checks.filter((c) => c.passed).length;
    const allOk = pass === checks.length;

    document.getElementById("scenTitle").textContent = sc.title;
    document.getElementById("scenSub").textContent = sc.subtitle;
    document.getElementById("horizonPill").textContent = `${Math.round(sc.snapshot.obs_days)}d · ${sc.snapshot.vessels.length} Vessels · ${sc.snapshot.quarantined_ping_count} Quarantined Pings`;

    const sp = document.getElementById("scorePill");
    sp.textContent = `${pass}/${checks.length} ${allOk ? "PASS" : "CHECK"}`;
    sp.className = `pill ${allOk ? "pass" : "fail"}`;

    const smartAlerts = activeResult.dry_docks.length + activeResult.unscheduled_repairs.length + activeResult.speed_alerts.length;
    document.getElementById("naiveDeltaPill").textContent = `Naive ${sc.naive.total_flags} flags vs ${smartAlerts} alerts`;

    document.getElementById("kpiRoutine").textContent = `${activeResult.summary.routine_windows_total}/6`;
    document.getElementById("kpiRoutineSub").textContent = `${activeResult.summary.weekly_layups} weekly · ${activeResult.summary.zero_buffer_vessels} zero-buffer`;
    document.getElementById("kpiDDRep").textContent = `${activeResult.dry_docks.length} / ${activeResult.unscheduled_repairs.length}`;
    document.getElementById("kpiDDRepSub").textContent = `${activeResult.rejected_dark_gaps.length} open-sea dark gap(s) rejected`;
    document.getElementById("kpiSpeed").textContent = String(activeResult.speed_alerts.length);
    document.getElementById("kpiSpeedSub").textContent = `${activeResult.transient_slowdowns.length} transient dip(s) filtered`;
    document.getElementById("kpiAssert").textContent = `${pass}/${checks.length}`;
    document.getElementById("kpiAssertSub").textContent = allOk ? "100% contract pass" : `${checks.length - pass} deviation(s) under tuned cfg`;

    renderSidebar();
    renderTimeline(sc, activeResult);
    renderLab(sc, activeResult);
    renderCompare(sc, activeResult);
    renderMap(sc, activeResult);
    renderMatrix(checks);
  }

  // --- Tabs (accessible selection + hidden="until-found") ---
  const tabs = [...document.querySelectorAll('[role="tab"]')];
  const panels = tabs.map((t) => document.getElementById(t.dataset.panel));
  function selectTab(target, focusTab = false) {
    tabs.forEach((t, i) => {
      const sel = t === target;
      t.setAttribute("aria-selected", sel ? "true" : "false");
      t.tabIndex = sel ? 0 : -1;
      if (sel) {
        panels[i].removeAttribute("hidden");
        panels[i].setAttribute("tabindex", "0");
      } else {
        panels[i].setAttribute("hidden", "until-found");
        panels[i].removeAttribute("tabindex");
      }
    });
    if (focusTab) target.focus();
  }
  tabs.forEach((t, i) => {
    t.addEventListener("click", () => selectTab(t));
    t.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight") { e.preventDefault(); selectTab(tabs[(i + 1) % tabs.length], true); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); selectTab(tabs[(i - 1 + tabs.length) % tabs.length], true); }
      else if (e.key === "Home") { e.preventDefault(); selectTab(tabs[0], true); }
      else if (e.key === "End") { e.preventDefault(); selectTab(tabs[tabs.length - 1], true); }
    });
    panels[i].addEventListener("beforematch", () => selectTab(t));
  });

  // --- Toggletips fallback (hint -> auto when hint unsupported) ---
  const probe = document.createElement("div");
  probe.popover = "hint";
  if (probe.popover !== "hint") {
    document.addEventListener("beforetoggle", ({ target, newState }) => {
      if (newState === "open" && target.getAttribute("popover") === "hint" && document.querySelector(`[popovertarget="${CSS.escape(target.id)}"]`)) {
        target.popover = "auto";
      }
    }, true);
  }
  document.addEventListener("toggle", (e) => {
    const t = e.target;
    if (!t.id || t.getAttribute("popover") !== "hint" && t.getAttribute("popover") !== "auto") return;
    document.querySelectorAll(`[popovertarget="${CSS.escape(t.id)}"]`).forEach((btn) => {
      btn.setAttribute("aria-expanded", e.newState === "open" ? "true" : "false");
    });
  }, true);

  // --- Theme toggle (Modern Web Guidance dark-mode-toggle) ---
  const metaScheme = document.querySelector('meta[name="color-scheme"]');
  const themeBtn = document.getElementById("themeToggle");
  function syncThemeLabel() {
    const c = metaScheme.content;
    themeBtn.textContent = c === "dark" ? "Theme: Dark" : c === "light" ? "Theme: Light" : "Theme: Auto";
  }
  themeBtn.addEventListener("click", () => {
    const sysDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
    const curDark = metaScheme.content === "dark" || (metaScheme.content === "light dark" && sysDark);
    const target = curDark ? "light" : "dark";
    const matchesSys = (target === "dark") === sysDark;
    try {
      if (matchesSys) localStorage.removeItem("maint-color-scheme");
      else localStorage.setItem("maint-color-scheme", target);
    } catch (e) {}
    metaScheme.content = matchesSys ? "light dark" : target;
    syncThemeLabel();
  });
  syncThemeLabel();

  // --- Threshold Sliders ---
  const bindSlider = (id, key, valId, fmt) => {
    const inp = document.getElementById(id);
    const out = document.getElementById(valId);
    inp.addEventListener("input", () => {
      liveCfg[key] = parseFloat(inp.value);
      out.textContent = fmt(liveCfg[key]);
      renderAll();
    });
  };
  bindSlider("slLayupRatio", "layup_min_ratio", "valLayupRatio", (v) => `${v.toFixed(2)}x`);
  bindSlider("slUnschedHrs", "unsched_min_excess_hrs", "valUnschedHrs", (v) => `${v.toFixed(0)}h`);
  bindSlider("slDdSilence", "drydock_silence_min_hrs", "valDdSilence", (v) => `${v.toFixed(0)}h`);
  bindSlider("slFoulSlope", "fouling_slope_30d_pct", "valFoulSlope", (v) => `${v.toFixed(1)}%`);
  document.getElementById("resetSlidersBtn").addEventListener("click", () => {
    liveCfg = { ...DEFAULT_CFG };
    document.getElementById("slLayupRatio").value = liveCfg.layup_min_ratio;
    document.getElementById("valLayupRatio").textContent = `${liveCfg.layup_min_ratio.toFixed(2)}x`;
    document.getElementById("slUnschedHrs").value = liveCfg.unsched_min_excess_hrs;
    document.getElementById("valUnschedHrs").textContent = `${liveCfg.unsched_min_excess_hrs.toFixed(0)}h`;
    document.getElementById("slDdSilence").value = liveCfg.drydock_silence_min_hrs;
    document.getElementById("valDdSilence").textContent = `${liveCfg.drydock_silence_min_hrs.toFixed(0)}h`;
    document.getElementById("slFoulSlope").value = liveCfg.fouling_slope_30d_pct;
    document.getElementById("valFoulSlope").textContent = `${liveCfg.fouling_slope_30d_pct.toFixed(1)}%`;
    renderAll();
  });

  renderAll();
})();
</script>
</body>
</html>
"""


def main() -> None:
    payload = build_payload()
    raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</script>", "<\\/script>")
    html = HTML_TEMPLATE.replace("__PAYLOAD_JSON__", raw_json)
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"Wrote {OUT_HTML} ({OUT_HTML.stat().st_size / 1024:.1f} KB, {len(payload['scenarios'])} scenarios, {len(payload['coastlines'])} coast rings)")


if __name__ == "__main__":
    main()
