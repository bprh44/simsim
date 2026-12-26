"""Build a standalone, zero-CDN 5-Style Visual Showcase webpage for Palantir Foundry
React architecture review.

Reads real pre-clipped GSHHG coastlines, real Busan->Osaka (HORIZON MIRACLE) and
Busan->Hakata (EASTERN CAMELLIA) tracks, curated ports, and real S2/S6 T+60m H3
Res-6 forecast cells directly from ``ais_gap_cone_r6.html``.

Outputs:
    D:\\Vibe\\simsim\\ais_gap_cone\\foundry_5_styles_showcase.html

Hard UX constraints demonstrated across all 5 styles:
    1. Grounded solid left menu bar with tactile hover motion; each app focuses
       on exactly ONE operational decision.
    2. Minimal scoped historical vector data: historical voyages and port views
       clip/filter coastlines strictly to the active route/port bounding box
       and zoom smoothly into each selected point.
"""

from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

BASE_DIR = Path(r"D:\Vibe\simsim\ais_gap_cone")
SRC_R6_HTML = BASE_DIR / "ais_gap_cone_r6.html"
OUT_HTML = BASE_DIR / "foundry_5_styles_showcase.html"


def dp_simplify(ring: List[List[float]], tol: float) -> List[List[float]]:
    """Simplify a [lat, lon] ring using iterative Douglas-Peucker simplification.

    Args:
        ring: Closed or open list of [lat, lon] degree coordinates.
        tol: Perpendicular tolerance in degrees (e.g., 0.006 deg ~ 0.6 km).

    Returns:
        Simplified [lat, lon] list retaining at least 3 vertices when valid.
    """
    n = len(ring)
    if n <= 8 or tol <= 0.0:
        return ring
    tol2 = tol * tol
    keep = [False] * n
    keep[0] = True
    keep[n - 1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b - a <= 1:
            continue
        ay, ax = ring[a]
        by, bx = ring[b]
        dx, dy = bx - ax, by - ay
        len2 = dx * dx + dy * dy
        max_d2 = -1.0
        idx = -1
        for i in range(a + 1, b):
            py, px = ring[i]
            if len2 < 1e-18:
                d2 = (px - ax) ** 2 + (py - ay) ** 2
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / len2))
                d2 = (px - (ax + t * dx)) ** 2 + (py - (ay + t * dy)) ** 2
            if d2 > max_d2:
                max_d2 = d2
                idx = i
        if max_d2 > tol2 and idx != -1:
            keep[idx] = True
            stack.append((a, idx))
            stack.append((idx, b))
    out = [[round(ring[i][0], 3), round(ring[i][1], 3)] for i in range(n) if keep[i]]
    return out if len(out) >= 3 else ring


def extract_hex_bundle(data: Dict[str, Any], sc_id: str, t_key: str = "60") -> Dict[str, Any]:
    """Extract compact T+60m H3 Res-6 polygons for a single scenario from r6 payload.

    Args:
        data: Parsed ``const DATA`` dictionary from ``ais_gap_cone_r6.html``.
        sc_id: Scenario identifier ("S2" or "S6").
        t_key: Horizon interval key in minutes (default "60").

    Returns:
        Dictionary containing origin kinematics, credibility weights, and scaled
        hex vertex arrays grouped into ``kin``, ``type``, ``imo``, and ``hot``.
    """
    sc = next(x for x in data["scenarios"] if x["id"] == sc_id)
    v = sc["variants"]["full"]
    iv = v["intervals"][t_key]
    h6 = data["h3_6"]
    scale = float(data["meta"]["vertex_scale"])

    def hex_poly(ci: int) -> List[List[float]]:
        vs = h6["verts"][ci]
        return [[round(vs[k * 2] / scale, 3), round(vs[k * 2 + 1] / scale, 3)] for k in range(6)]

    def cell_info(ci: int, p: float = 0.0) -> Dict[str, Any]:
        return {
            "id": h6["cells"][ci],
            "lat": round(h6["lats"][ci], 3),
            "lon": round(h6["lons"][ci], 3),
            "p": round(float(p), 4),
            "poly": hex_poly(ci),
        }

    return {
        "id": sc_id,
        "title": sc["title"],
        "lat": round(sc["lat"], 4),
        "lon": round(sc["lon"], 4),
        "calc_sog": sc["calc_sog"],
        "calc_brg": sc["calc_brg"],
        "w_imo": round(iv["w_imo"], 3),
        "w_type": round(iv["w_type"], 3),
        "w_dr": round(iv["w_dr"], 3),
        "m_imo": v["diag"]["m_imo"],
        "m_type": v["diag"]["m_type"],
        "bin_label": v["diag"]["calc_bin_label"],
        "kin": [cell_info(ci) for ci in iv["kin_cells"]],
        "type": [cell_info(ci, p) for ci, p in iv["type_cells"]],
        "imo": [cell_info(ci, p) for ci, p in iv["imo_cells"]],
        "hot_ids": [h6["cells"][ci] for ci in iv["imo_hot"]],
        "peak_id": h6["cells"][iv["peak_ci"]],
        "peak_p": round(iv["peak_p"], 4),
        "peak_lat": round(h6["lats"][iv["peak_ci"]], 3),
        "peak_lon": round(h6["lons"][iv["peak_ci"]], 3),
    }


def build_showcase_payload() -> Dict[str, Any]:
    """Build compact embedded JSON dataset from real ``ais_gap_cone_r6.html`` data."""
    raw_html = SRC_R6_HTML.read_text(encoding="utf-8")
    match = re.search(r"const DATA = (\{.*?\});\n", raw_html, re.S)
    if not match:
        raise RuntimeError("Could not parse DATA payload from ais_gap_cone_r6.html")
    data = json.loads(match.group(1))

    # Keep all significant rings simplified gently so islands remain crisp & total HTML stays compact
    raw_verts = sum(len(r) for r in data["land_rings"])
    rings = [dp_simplify(r, 0.006) for r in data["land_rings"] if len(r) >= 4]
    rings = [r for r in rings if len(r) >= 3]
    simp_verts = sum(len(r) for r in rings)

    # Sample HORIZON MIRACLE Busan->Osaka voyage (~96 points for crisp polyline)
    voy = data["voyage"]
    step_hm = max(1, len(voy) // 95)
    hm_pts = [[round(p[2], 4), round(p[3], 4)] for p in voy[::step_hm]]
    if hm_pts[-1] != [round(voy[-1][2], 4), round(voy[-1][3], 4)]:
        hm_pts.append([round(voy[-1][2], 4), round(voy[-1][3], 4)])

    # Key clickable waypoints for Busan->Osaka
    hm_idx = [0, int(len(voy) * 0.22), int(len(voy) * 0.42), int(len(voy) * 0.68), len(voy) - 1]
    hm_names = [
        ("P1", "Busan Departure", "Berth release · outbound"),
        ("P2", "Korea Strait", "Open water · peak confidence"),
        ("P3", "Kanmon Chokepoint", "Narrow strait transit"),
        ("P4", "Suo-Nada Basin", "Seto Inland Sea cruise"),
        ("P5", "Osaka Arrival", "Approach & berth dwell"),
    ]
    hm_waypoints = []
    for (pid, name, note), idx in zip(hm_names, hm_idx):
        p = voy[idx]
        hm_waypoints.append({
            "id": pid,
            "name": name,
            "note": note,
            "t": p[0],
            "lat": round(p[2], 4),
            "lon": round(p[3], 4),
            "sog": round(p[4], 1),
            "brg": round(p[5], 1),
            "zoomSpan": 0.45 if pid in ("P1", "P3", "P5") else 0.72,
        })

    # Sample EASTERN CAMELLIA Busan->Hakata track from S6 prefix + actual re-acq points
    sc6 = next(x for x in data["scenarios"] if x["id"] == "S6")
    ec_pref = sc6.get("track_prefix", [])
    ec_iv = sc6["variants"]["full"]["intervals"]
    ec_tail = [
        [ec_iv[t]["actual"]["lat"], ec_iv[t]["actual"]["lon"]]
        for t in ("15", "30", "45", "60", "90", "120", "150", "180")
        if ec_iv[t].get("actual")
    ]
    ec_full = ec_pref + ec_tail
    step_ec = max(1, len(ec_full) // 65)
    ec_pts = [[round(p[0], 4), round(p[1], 4)] for p in ec_full[::step_ec]]
    if ec_pts and ec_pts[-1] != [round(ec_full[-1][0], 4), round(ec_full[-1][1], 4)]:
        ec_pts.append([round(ec_full[-1][0], 4), round(ec_full[-1][1], 4)])

    ec_waypoints = [
        {"id": "P1", "name": "Busan Departure", "note": "Shared ferry trunk", "t": "2026-12-01T13:30:00Z", "lat": round(ec_full[0][0], 4), "lon": round(ec_full[0][1], 4), "sog": 11.4, "brg": 135.0, "zoomSpan": 0.42},
        {"id": "P2", "name": "S6 Junction", "note": "Turns south off Osaka lane", "t": sc6["t"], "lat": round(sc6["lat"], 4), "lon": round(sc6["lon"], 4), "sog": round(sc6["calc_sog"], 1), "brg": round(sc6["calc_brg"], 1), "zoomSpan": 0.55},
        {"id": "P3", "name": "Hakata Approach", "note": "Tier-2 fleet corridor", "t": "2026-12-01T22:45:00Z", "lat": round(ec_full[-1][0], 4), "lon": round(ec_full[-1][1], 4), "sog": 8.6, "brg": 168.0, "zoomSpan": 0.42},
    ]

    return {
        "meta": {
            "raw_verts": raw_verts,
            "simp_verts": simp_verts,
            "total_rings": len(rings),
            "full_east_asia_mb": 47.45,
        },
        "rings": rings,
        "ports": data["ports"],
        "s2": extract_hex_bundle(data, "S2", "60"),
        "s6": extract_hex_bundle(data, "S6", "60"),
        "voyages": {
            "osaka": {
                "id": "osaka",
                "vessel": "HORIZON MIRACLE",
                "imo": "IMO9022611",
                "label": "Busan → Osaka",
                "duration": "19h 25m",
                "distanceNm": "362 NM",
                "status": "On Expected Corridor",
                "pts": hm_pts,
                "waypoints": hm_waypoints,
            },
            "hakata": {
                "id": "hakata",
                "vessel": "EASTERN CAMELLIA",
                "imo": "IMO9896440",
                "label": "Busan → Hakata",
                "duration": "9h 15m",
                "distanceNm": "116 NM",
                "status": "Alternate Ferry Lane",
                "pts": ec_pts,
                "waypoints": ec_waypoints,
            },
        },
        "portDwell": {
            "port": "Busan New Port",
            "lat": 35.10,
            "lon": 129.04,
            "vessel": "HORIZON MIRACLE",
            "currentDwellH": 6.4,
            "typicalDwellH": 4.5,
            "p90DwellH": 7.0,
            "status": "Watch (+1.9h vs median)",
            "berthPts": [[35.101, 129.032], [35.099, 129.040], [35.097, 129.048]],
        },
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="color-scheme" content="dark light" />
  <title>Foundry Maritime React App — 5 Visual Styles Showcase</title>
  <style>
    *, *::before, *::after { box-sizing: border-box; }
    html, body {
      margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden;
      font-family: var(--font-sans); font-size: 13px; line-height: 1.42;
      background: var(--bg-canvas); color: var(--text-primary);
    }

    /* ===================== 5 DISTINCT STYLE TOKENS ===================== */
    /* Style A: Midnight Editorial (Wherobots / Gi*) */
    body[data-style="style-a"] {
      color-scheme: dark;
      --bg-canvas: #0c101d; --bg-sidebar: #0c101d; --bg-surface: #12182b;
      --bg-topbar: #0e1324; --bg-subtle: rgba(255,255,255,0.035);
      --border-subtle: rgba(255,255,255,0.10); --border-strong: rgba(255,255,255,0.20);
      --text-primary: #f8fafc; --text-secondary: #a6b1c8; --text-muted: #7a86a1;
      --brand-primary: #f5b963; --brand-light: rgba(245,185,99,0.14);
      --accent-2: #a78bfa; --accent-3: #38bdf8;
      --map-sea: #0c101d; --map-land: #131a30; --map-coast: rgba(255,255,255,0.14);
      --map-grid: rgba(255,255,255,0.04); --map-track: #e2e8f0;
      --l1-fill: rgba(34,42,74,0.82); --l2-fill: rgba(167,139,250,0.68); --l3-fill: #f5b963; --l3-stroke: #ffffff;
      --font-sans: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
      --font-mono: ui-monospace, "Cascadia Mono", Consolas, monospace;
      --sidebar-w: 248px;
      --radius: 8px;
    }
    /* Style B: Tactical ECDIS Bridge */
    body[data-style="style-b"] {
      color-scheme: dark;
      --bg-canvas: #070b12; --bg-sidebar: #080d16; --bg-surface: #0d1524;
      --bg-topbar: #09101c; --bg-subtle: rgba(34,211,238,0.05);
      --border-subtle: rgba(34,211,238,0.18); --border-strong: rgba(34,211,238,0.36);
      --text-primary: #e0f2fe; --text-secondary: #7dd3fc; --text-muted: #5882a0;
      --brand-primary: #22d3ee; --brand-light: rgba(34,211,238,0.16);
      --accent-2: #f59e0b; --accent-3: #34d399;
      --map-sea: #050910; --map-land: #111c2d; --map-coast: rgba(34,211,238,0.38);
      --map-grid: rgba(34,211,238,0.10); --map-track: #22d3ee;
      --l1-fill: rgba(14,58,82,0.75); --l2-fill: rgba(245,158,11,0.52); --l3-fill: #f97316; --l3-stroke: #e0f2fe;
      --font-sans: ui-monospace, "Cascadia Mono", Consolas, monospace;
      --font-mono: ui-monospace, "Cascadia Mono", Consolas, monospace;
      --sidebar-w: 236px;
      --radius: 2px;
    }
    /* Style C: Daylight Nautical Chart (Admiralty / JTWC) */
    body[data-style="style-c"] {
      color-scheme: light;
      --bg-canvas: #dceaf5; --bg-sidebar: #0f2942; --bg-surface: #fbf8ef;
      --bg-topbar: #13324f; --bg-subtle: rgba(255,255,255,0.06);
      --border-subtle: #c6b99c; --border-strong: #8c7a5b;
      --text-primary: #0f2942; --text-secondary: #3f556b; --text-muted: #64748b;
      --side-text: #f8fafc; --side-muted: #93b4d1;
      --brand-primary: #c81e1e; --brand-light: rgba(200,30,30,0.18);
      --accent-2: #0284c7; --accent-3: #b45309;
      --map-sea: #cfe3f2; --map-land: #ede4c8; --map-coast: #7c6b4d;
      --map-grid: rgba(15,41,66,0.10); --map-track: #0f2942;
      --l1-fill: rgba(14,116,144,0.22); --l2-fill: rgba(217,119,6,0.42); --l3-fill: #c81e1e; --l3-stroke: #ffffff;
      --font-sans: Georgia, "Times New Roman", serif;
      --font-mono: ui-monospace, "Cascadia Mono", Consolas, monospace;
      --sidebar-w: 244px;
      --radius: 4px;
    }
    /* Style D: Foundry Native (Palantir Blueprint) */
    body[data-style="style-d"] {
      color-scheme: dark;
      --bg-canvas: #182026; --bg-sidebar: #202b33; --bg-surface: #293742;
      --bg-topbar: #1c252c; --bg-subtle: rgba(255,255,255,0.04);
      --border-subtle: rgba(255,255,255,0.12); --border-strong: rgba(255,255,255,0.24);
      --text-primary: #f5f8fa; --text-secondary: #bfccd6; --text-muted: #8a9ba8;
      --brand-primary: #2b95d6; --brand-light: rgba(43,149,214,0.18);
      --accent-2: #d9822b; --accent-3: #0f9960;
      --map-sea: #161d22; --map-land: #2d3b46; --map-coast: #5c7080;
      --map-grid: rgba(255,255,255,0.05); --map-track: #48aff0;
      --l1-fill: rgba(43,149,214,0.24); --l2-fill: rgba(217,130,43,0.48); --l3-fill: #db3737; --l3-stroke: #ffffff;
      --font-sans: "Segoe UI", -apple-system, Roboto, sans-serif;
      --font-mono: ui-monospace, "Cascadia Mono", Consolas, monospace;
      --sidebar-w: 244px;
      --radius: 3px;
    }
    /* Style E: Swiss Executive Brief (Minimal Light) */
    body[data-style="style-e"] {
      color-scheme: light;
      --bg-canvas: #f8fafc; --bg-sidebar: #ffffff; --bg-surface: #ffffff;
      --bg-topbar: #ffffff; --bg-subtle: #f1f5f9;
      --border-subtle: #e2e8f0; --border-strong: #cbd5e1;
      --text-primary: #0f172a; --text-secondary: #475569; --text-muted: #64748b;
      --brand-primary: #dc2626; --brand-light: rgba(220,38,38,0.08);
      --accent-2: #2563eb; --accent-3: #0f766e;
      --map-sea: #edf2f7; --map-land: #d9e0e8; --map-coast: #64748b;
      --map-grid: rgba(15,23,42,0.06); --map-track: #0f172a;
      --l1-fill: rgba(37,99,235,0.16); --l2-fill: rgba(37,99,235,0.45); --l3-fill: #dc2626; --l3-stroke: #ffffff;
      --font-sans: "Helvetica Neue", ui-sans-serif, system-ui, sans-serif;
      --font-mono: ui-monospace, "Cascadia Mono", Consolas, monospace;
      --sidebar-w: 242px;
      --radius: 6px;
    }

    /* ===================== SHELL ===================== */
    .app-shell { display: flex; width: 100%; height: 100%; overflow: hidden; }

    /* Grounded solid sidebar flush to viewport edge */
    .sidebar {
      flex: 0 0 var(--sidebar-w); width: var(--sidebar-w); height: 100%;
      margin: 0; border-radius: 0;
      background: var(--bg-sidebar);
      border-right: 1px solid var(--border-subtle);
      display: flex; flex-direction: column; overflow: hidden; z-index: 20;
    }
    body[data-style="style-c"] .sidebar { color: var(--side-text); border-right-color: rgba(255,255,255,0.15); }
    .side-head { padding: 18px 16px 14px; border-bottom: 1px solid var(--border-subtle); }
    body[data-style="style-c"] .side-head { border-bottom-color: rgba(255,255,255,0.14); }
    .side-kicker {
      font-family: var(--font-mono); font-size: 9.5px; font-weight: 700;
      letter-spacing: 0.1em; text-transform: uppercase; color: var(--brand-primary);
    }
    body[data-style="style-c"] .side-kicker { color: #fbbf24; }
    .side-title { margin: 4px 0 0; font-size: 16px; font-weight: 700; letter-spacing: -0.02em; }
    .side-sub { margin: 3px 0 0; font-size: 10.8px; color: var(--text-muted); }
    body[data-style="style-c"] .side-sub { color: var(--side-muted); }

    .side-nav { flex: 1 1 auto; overflow-y: auto; padding: 14px 12px; display: flex; flex-direction: column; gap: 7px; }
    .nav-section-lbl {
      font-family: var(--font-mono); font-size: 9.4px; font-weight: 700;
      letter-spacing: 0.08em; text-transform: uppercase; color: var(--text-muted);
      padding: 0 4px 2px;
    }
    body[data-style="style-c"] .nav-section-lbl { color: var(--side-muted); }

    /* Tactile moving hover sidebar items */
    .sidebar-nav-item {
      --item-accent-color: var(--brand-primary);
      position: relative; display: flex; align-items: center; gap: 9px; width: 100%;
      padding: 9px 10px; text-align: left;
      background: var(--bg-subtle); border: 1px solid var(--border-subtle);
      border-radius: var(--radius); color: inherit; cursor: pointer;
      transform: translateX(0);
      transition: transform 0.24s cubic-bezier(0.16, 1, 0.3, 1),
                  box-shadow 0.24s ease, border-color 0.24s ease, background-color 0.24s ease;
    }
    body[data-style="style-c"] .sidebar-nav-item { border-color: rgba(255,255,255,0.12); color: #f8fafc; }
    .sidebar-nav-item:hover {
      transform: translateX(6px);
      background: var(--bg-surface);
      border-color: var(--item-accent-color);
      box-shadow: 0 6px 20px -2px rgba(0,0,0,0.22);
    }
    body[data-style="style-c"] .sidebar-nav-item:hover { background: #173a5a; color: #ffffff; }
    .sidebar-nav-item.active {
      transform: translateX(4px);
      background: var(--brand-light);
      border-color: var(--item-accent-color);
    }
    body[data-style="style-c"] .sidebar-nav-item.active { background: rgba(200,30,30,0.28); border-color: #f87171; }
    .sidebar-nav-item.active:hover { transform: translateX(8px); }
    .sidebar-nav-item:focus-visible { outline: 2px solid var(--accent-2); outline-offset: 2px; }

    .item-icon-box {
      width: 26px; height: 26px; border-radius: calc(var(--radius) * 0.7);
      border: 1px solid var(--border-strong); background: rgba(128,128,128,0.08);
      display: flex; align-items: center; justify-content: center;
      font-family: var(--font-mono); font-size: 10px; font-weight: 700; flex-shrink: 0;
      transition: transform 0.24s cubic-bezier(0.16, 1, 0.3, 1), box-shadow 0.24s ease;
    }
    .sidebar-nav-item:hover .item-icon-box {
      transform: scale(1.1) rotate(1deg);
      box-shadow: 0 0 12px var(--item-accent-color);
    }
    .sidebar-nav-item.active .item-icon-box {
      background: var(--item-accent-color); border-color: var(--item-accent-color); color: #ffffff;
    }
    body[data-style="style-a"] .sidebar-nav-item.active .item-icon-box,
    body[data-style="style-b"] .sidebar-nav-item.active .item-icon-box { color: #08101b; }
    .item-body { min-width: 0; flex: 1 1 auto; }
    .item-title { font-size: 11.8px; font-weight: 700; line-height: 1.25; }
    .item-meta { font-size: 9.8px; color: var(--text-muted); margin-top: 2px; line-height: 1.25; }
    body[data-style="style-c"] .item-meta { color: var(--side-muted); }

    .side-foot {
      padding: 11px 14px; border-top: 1px solid var(--border-subtle);
      font-family: var(--font-mono); font-size: 9.6px; color: var(--text-muted); line-height: 1.4;
    }
    body[data-style="style-c"] .side-foot { border-top-color: rgba(255,255,255,0.14); color: var(--side-muted); }

    /* ===================== RIGHT WORKSPACE ===================== */
    .workspace { flex: 1 1 auto; min-width: 0; height: 100%; display: flex; flex-direction: column; overflow: hidden; }

    /* Style Switcher Bar */
    .topbar {
      flex: 0 0 auto; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
      gap: 10px; padding: 9px 16px;
      background: var(--bg-topbar); border-bottom: 1px solid var(--border-subtle); z-index: 15;
    }
    body[data-style="style-c"] .topbar { color: #f8fafc; border-bottom-color: rgba(255,255,255,0.15); }
    .style-pills { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; }
    .style-pill {
      padding: 5px 10px; border-radius: var(--radius);
      border: 1px solid var(--border-subtle); background: var(--bg-subtle);
      color: var(--text-secondary); font-family: var(--font-mono); font-size: 10.4px; font-weight: 700;
      cursor: pointer;
    }
    body[data-style="style-c"] .style-pill { color: #cbd5e1; border-color: rgba(255,255,255,0.18); background: rgba(255,255,255,0.06); }
    .style-pill:hover { border-color: var(--brand-primary); color: var(--text-primary); }
    body[data-style="style-c"] .style-pill:hover { color: #fff; }
    .style-pill.active {
      background: var(--brand-primary); border-color: var(--brand-primary); color: #ffffff;
    }
    body[data-style="style-a"] .style-pill.active,
    body[data-style="style-b"] .style-pill.active { color: #08101b; }

    .decision-banner {
      font-size: 11.4px; color: var(--text-secondary); display: flex; align-items: center; gap: 8px;
    }
    body[data-style="style-c"] .decision-banner { color: #e2e8f0; }
    .decision-banner strong { color: var(--text-primary); }
    body[data-style="style-c"] .decision-banner strong { color: #fff; }
    .vec-chip {
      padding: 3px 8px; border-radius: 999px;
      font-family: var(--font-mono); font-size: 9.8px; font-weight: 700;
      background: var(--brand-light); border: 1px solid var(--brand-primary); color: var(--text-primary);
      white-space: nowrap;
    }
    body[data-style="style-c"] .vec-chip { color: #fde68a; border-color: #fbbf24; background: rgba(251,191,36,0.14); }

    /* ===================== 5 DISTINCT CONTENT LAYOUTS ===================== */
    .stage { position: relative; flex: 1 1 auto; min-height: 0; display: grid; overflow: hidden; }
    /* Style A: Full-bleed map + floating overlay card */
    body[data-style="style-a"] .stage { grid-template-columns: 1fr; grid-template-rows: 1fr; }
    body[data-style="style-a"] .info-pane {
      position: absolute; left: 16px; bottom: 16px; width: min(370px, calc(100% - 32px));
      max-height: 62%; overflow-y: auto; z-index: 10;
      box-shadow: 0 18px 42px rgba(0,0,0,0.55); backdrop-filter: blur(8px);
      background: rgba(12,16,29,0.92);
    }
    /* Style B: 70/30 Tactical Split (Map Left, Pinned Telemetry Right) */
    body[data-style="style-b"] .stage { grid-template-columns: 1fr 310px; grid-template-rows: 1fr; }
    body[data-style="style-b"] .info-pane { border-left: 1px solid var(--border-subtle); overflow-y: auto; }
    /* Style C: Map Top + Anchored Horizontal Filmstrip Bottom */
    body[data-style="style-c"] .stage { grid-template-columns: 1fr; grid-template-rows: 1fr 164px; }
    body[data-style="style-c"] .info-pane {
      border-top: 2px solid var(--border-strong); overflow-y: auto;
      display: grid; grid-template-columns: 270px 1fr; gap: 14px; align-items: start;
    }
    /* Style D: Foundry Workshop (Map Top 64% + Audit Table Bottom 36%) */
    body[data-style="style-d"] .stage { grid-template-columns: 1fr; grid-template-rows: 1fr 195px; }
    body[data-style="style-d"] .info-pane {
      border-top: 1px solid var(--border-subtle); overflow-y: auto;
      display: grid; grid-template-columns: 280px 1fr; gap: 14px; align-items: start;
    }
    /* Style E: Swiss Asymmetric (Left Decision Brief 37% + Right Tightly Framed Map 63%) */
    body[data-style="style-e"] .stage { grid-template-columns: 360px 1fr; grid-template-rows: 1fr; }
    body[data-style="style-e"] .info-pane { order: -1; border-right: 1px solid var(--border-subtle); overflow-y: auto; }

    .map-pane { position: relative; min-width: 0; min-height: 0; background: var(--map-sea); overflow: hidden; }
    canvas#mapCanvas { display: block; width: 100%; height: 100%; cursor: grab; }
    canvas#mapCanvas:active { cursor: grabbing; }

    .map-overlay-top {
      position: absolute; top: 12px; left: 12px; right: 12px;
      display: flex; justify-content: space-between; align-items: flex-start; gap: 8px;
      pointer-events: none; z-index: 6;
    }
    .map-badge {
      pointer-events: auto;
      padding: 6px 10px; border-radius: var(--radius);
      background: var(--bg-surface); border: 1px solid var(--border-strong);
      font-size: 11px; color: var(--text-primary);
      box-shadow: 0 4px 16px rgba(0,0,0,0.18);
    }
    .map-badge strong { color: var(--brand-primary); font-family: var(--font-mono); }
    .map-tools { display: flex; gap: 5px; pointer-events: auto; }
    .tool-btn {
      padding: 5px 9px; border-radius: var(--radius);
      background: var(--bg-surface); border: 1px solid var(--border-strong);
      color: var(--text-primary); font-family: var(--font-mono); font-size: 10.2px; font-weight: 700;
      cursor: pointer;
    }
    .tool-btn:hover { border-color: var(--brand-primary); }

    .info-pane {
      background: var(--bg-surface); padding: 14px 16px;
      border: 1px solid var(--border-subtle); border-radius: 0;
      display: flex; flex-direction: column; gap: 10px;
    }
    body[data-style="style-a"] .info-pane { border-radius: var(--radius); border-color: var(--border-strong); }

    .d-question {
      font-family: var(--font-mono); font-size: 9.6px; font-weight: 700;
      letter-spacing: 0.08em; text-transform: uppercase; color: var(--brand-primary);
    }
    .d-verdict { font-size: 18px; font-weight: 700; letter-spacing: -0.02em; line-height: 1.2; margin-top: 2px; }
    .d-sub { font-size: 11.4px; color: var(--text-secondary); margin-top: 3px; }

    .ctrl-row { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
    .seg-btn {
      padding: 4px 9px; border-radius: var(--radius);
      border: 1px solid var(--border-subtle); background: var(--bg-subtle);
      color: var(--text-secondary); font-size: 10.6px; font-weight: 600; cursor: pointer;
    }
    body[data-style="style-c"] .seg-btn { background: #f1ead6; color: #3f556b; border-color: #c6b99c; }
    .seg-btn.active { background: var(--brand-primary); border-color: var(--brand-primary); color: #fff; }
    body[data-style="style-a"] .seg-btn.active,
    body[data-style="style-b"] .seg-btn.active { color: #08101b; }

    .layer-toggles { display: flex; flex-direction: column; gap: 4px; font-size: 11.2px; }
    .lt-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; cursor: pointer; }
    .lt-swatch { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; vertical-align: middle; }

    .wp-list { display: flex; flex-direction: column; gap: 5px; }
    body[data-style="style-c"] .wp-list,
    body[data-style="style-d"] .wp-list {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 6px;
    }
    .wp-btn {
      display: flex; align-items: center; justify-content: space-between; gap: 8px; width: 100%;
      padding: 6px 9px; text-align: left; border-radius: var(--radius);
      border: 1px solid var(--border-subtle); background: var(--bg-subtle);
      color: var(--text-primary); cursor: pointer; font-size: 11px;
    }
    body[data-style="style-c"] .wp-btn { background: #f4eedb; border-color: #c6b99c; }
    .wp-btn:hover { border-color: var(--brand-primary); }
    .wp-btn.active { background: var(--brand-light); border-color: var(--brand-primary); font-weight: 700; }
    .wp-meta { font-family: var(--font-mono); font-size: 9.8px; color: var(--text-muted); }

    .kpi-mini-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
    .kpi-mini {
      padding: 7px 9px; border-radius: var(--radius);
      background: var(--bg-subtle); border: 1px solid var(--border-subtle);
    }
    body[data-style="style-c"] .kpi-mini { background: #f4eedb; border-color: #c6b99c; }
    .kpi-mini .v { font-family: var(--font-mono); font-size: 15px; font-weight: 700; }
    .kpi-mini .l { font-size: 9.6px; color: var(--text-muted); }

    .dwell-bar {
      position: relative; height: 14px; border-radius: 999px; overflow: hidden;
      background: var(--border-subtle); margin: 4px 0;
    }
    .dwell-fill { height: 100%; background: var(--brand-primary); border-radius: 999px; }
    .dwell-mark { position: absolute; top: 0; bottom: 0; width: 2px; background: var(--text-primary); }
  </style>
</head>
<body data-style="style-a">
  <div class="app-shell">
    <!-- HARD WANT #1: Grounded solid left menu bar — ONE decision per app -->
    <aside class="sidebar" aria-label="Single-decision apps">
      <div class="side-head">
        <div class="side-kicker">Foundry Maritime</div>
        <h1 class="side-title">Decision Workspace</h1>
        <p class="side-sub">1 menu item = 1 decision</p>
      </div>

      <nav class="side-nav" role="tablist" aria-label="Maritime decision apps">
        <div class="nav-section-lbl">Operational Decisions</div>
        <button type="button" class="sidebar-nav-item active" role="tab" aria-selected="true" data-app="forecast">
          <div class="item-icon-box">GF</div>
          <div class="item-body">
            <div class="item-title">Gap Forecast</div>
            <div class="item-meta">Where is the silent ship?</div>
          </div>
        </button>
        <button type="button" class="sidebar-nav-item" role="tab" aria-selected="false" data-app="voyage">
          <div class="item-icon-box">VH</div>
          <div class="item-body">
            <div class="item-title">Voyage History</div>
            <div class="item-meta">Follow route &amp; stops?</div>
          </div>
        </button>
        <button type="button" class="sidebar-nav-item" role="tab" aria-selected="false" data-app="dwell">
          <div class="item-icon-box">PD</div>
          <div class="item-body">
            <div class="item-title">Port Dwell</div>
            <div class="item-meta">Delayed at berth?</div>
          </div>
        </button>
        <button type="button" class="sidebar-nav-item" role="tab" aria-selected="false" data-app="deviation">
          <div class="item-icon-box">LD</div>
          <div class="item-body">
            <div class="item-title">Lane Deviation</div>
            <div class="item-meta">Diverged to new lane?</div>
          </div>
        </button>
      </nav>

      <footer class="side-foot">
        Style-independent Workshop rail.<br/>
        Vectors cropped to active scope.
      </footer>
    </aside>

    <!-- Main Right Workspace -->
    <div class="workspace">
      <header class="topbar" aria-label="Visual style selector">
        <div class="style-pills" role="group" aria-label="Switch visual style">
          <button type="button" class="style-pill active" data-style="style-a">A · Midnight Editorial</button>
          <button type="button" class="style-pill" data-style="style-b">B · Tactical ECDIS</button>
          <button type="button" class="style-pill" data-style="style-c">C · Daylight Chart</button>
          <button type="button" class="style-pill" data-style="style-d">D · Foundry Native</button>
          <button type="button" class="style-pill" data-style="style-e">E · Swiss Brief</button>
        </div>
        <div class="decision-banner">
          <span class="vec-chip" id="vecBudgetChip">Scoped Vector: --</span>
        </div>
      </header>

      <main class="stage" id="stage">
        <section class="map-pane" id="mapPane">
          <canvas id="mapCanvas" aria-label="Scoped maritime vector map"></canvas>
          <div class="map-overlay-top">
            <div class="map-badge" id="mapBadge"><strong>SCOPE</strong> — Initializing…</div>
            <div class="map-tools">
              <button type="button" class="tool-btn" id="btnFitScope">Fit Scope</button>
              <button type="button" class="tool-btn" id="btnZoomIn">+</button>
              <button type="button" class="tool-btn" id="btnZoomOut">−</button>
            </div>
          </div>
        </section>

        <aside class="info-pane" id="infoPane" aria-live="polite"></aside>
      </main>
    </div>
  </div>

  <script>
    const S = __SHOWCASE_PAYLOAD__;

    (() => {
      "use strict";
      const state = {
        style: "style-a",
        app: "forecast",       // "forecast" | "voyage" | "dwell" | "deviation"
        voyageId: "osaka",     // "osaka" | "hakata"
        activeWpId: null,      // null = whole route; "P1".."P5" = zoomed point
        showL1: true, showL2: true, showL3: true,
        camX: 0, camY: 0, camScale: 1,
        targetX: 0, targetY: 0, targetScale: 1, animId: 0,
        scopedRings: [], scopedVerts: 0, scopeBbox: null,
        dragging: false, dragX: 0, dragY: 0,
      };

      const canvas = document.getElementById("mapCanvas");
      const ctx = canvas.getContext("2d");
      const mapPane = document.getElementById("mapPane");
      const infoPane = document.getElementById("infoPane");
      let viewW = 800, viewH = 540, dpr = 1;

      function lonToX(lon) { return (lon + 180) / 360; }
      function latToY(lat) {
        const s = Math.max(-0.9999, Math.min(0.9999, Math.sin(lat * Math.PI / 180)));
        return 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI);
      }
      function projX(ux) { return (ux - state.camX) * state.camScale + viewW * 0.5; }
      function projY(uy) { return (uy - state.camY) * state.camScale + viewH * 0.5; }

      // Real Sutherland-Hodgman polygon clipper to keep ONLY required historical vector data
      function clipEdge(ring, inside, intersect) {
        if (!ring.length) return [];
        const out = [];
        let prev = ring[ring.length - 1], prevIn = inside(prev);
        for (let i = 0; i < ring.length; i++) {
          const curr = ring[i], currIn = inside(curr);
          if (currIn) {
            if (!prevIn) out.push(intersect(prev, curr));
            out.push(curr);
          } else if (prevIn) {
            out.push(intersect(prev, curr));
          }
          prev = curr; prevIn = currIn;
        }
        return out;
      }
      function clipRingToBbox(ring, bb) {
        const ixLat = (a, b, lat) => [lat, a[1] + ((lat - a[0]) / ((b[0] - a[0]) || 1e-12)) * (b[1] - a[1])];
        const ixLon = (a, b, lon) => [a[0] + ((lon - a[1]) / ((b[1] - a[1]) || 1e-12)) * (b[0] - a[0]), lon];
        let pts = ring;
        pts = clipEdge(pts, p => p[1] >= bb.minLon, (a, b) => ixLon(a, b, bb.minLon));
        pts = clipEdge(pts, p => p[1] <= bb.maxLon, (a, b) => ixLon(a, b, bb.maxLon));
        pts = clipEdge(pts, p => p[0] >= bb.minLat, (a, b) => ixLat(a, b, bb.minLat));
        pts = clipEdge(pts, p => p[0] <= bb.maxLat, (a, b) => ixLat(a, b, bb.maxLat));
        return pts.length >= 3 ? pts : null;
      }

      function computeScopeBbox() {
        const pts = [];
        let padLat = 0.28, padLon = 0.36;
        if (state.app === "forecast") {
          pts.push([S.s2.lat, S.s2.lon]);
          for (const h of S.s2.kin) pts.push([h.lat, h.lon]);
          padLat = 0.16; padLon = 0.22;
        } else if (state.app === "deviation") {
          pts.push([S.s6.lat, S.s6.lon]);
          for (const h of S.s6.kin) pts.push([h.lat, h.lon]);
          const ec = S.voyages.hakata.pts;
          for (const p of ec) pts.push(p);
          padLat = 0.18; padLon = 0.24;
        } else if (state.app === "voyage") {
          for (const p of S.voyages[state.voyageId].pts) pts.push(p);
          padLat = state.voyageId === "hakata" ? 0.20 : 0.28;
          padLon = state.voyageId === "hakata" ? 0.26 : 0.34;
        } else if (state.app === "dwell") {
          const pd = S.portDwell;
          return { minLat: pd.lat - 0.16, maxLat: pd.lat + 0.16, minLon: pd.lon - 0.22, maxLon: pd.lon + 0.22 };
        }
        let minLat = 90, maxLat = -90, minLon = 180, maxLon = -180;
        for (const [la, lo] of pts) {
          if (la < minLat) minLat = la; if (la > maxLat) maxLat = la;
          if (lo < minLon) minLon = lo; if (lo > maxLon) maxLon = lo;
        }
        return { minLat: minLat - padLat, maxLat: maxLat + padLat, minLon: minLon - padLon, maxLon: maxLon + padLon };
      }

      function rebuildScopedVectors() {
        const bb = computeScopeBbox();
        state.scopeBbox = bb;
        const clipped = [];
        let verts = 0;
        for (const r of S.rings) {
          const cr = clipRingToBbox(r, bb);
          if (cr) { clipped.push(cr); verts += cr.length; }
        }
        state.scopedRings = clipped;
        state.scopedVerts = verts;
        const approxKb = Math.max(0.4, (verts * 14) / 1024);
        const pctSaved = Math.max(0, (1 - verts / S.meta.raw_verts) * 100);
        document.getElementById("vecBudgetChip").textContent =
          `Scoped Vectors: ${clipped.length} rings · ${verts.toLocaleString()} verts (~${approxKb.toFixed(1)} KB, ${pctSaved.toFixed(0)}% smaller)`;
      }

      function cameraForBbox(bb, pad = 0.08) {
        const x0 = lonToX(bb.minLon), x1 = lonToX(bb.maxLon);
        const y0 = latToY(bb.maxLat), y1 = latToY(bb.minLat);
        return {
          x: (x0 + x1) * 0.5,
          y: (y0 + y1) * 0.5,
          scale: Math.min((viewW * (1 - pad * 2)) / Math.max(1e-6, x1 - x0), (viewH * (1 - pad * 2)) / Math.max(1e-6, y1 - y0)),
        };
      }

      function animateCamera(tx, ty, ts, instant = false) {
        if (state.animId) cancelAnimationFrame(state.animId);
        if (instant) { state.camX = tx; state.camY = ty; state.camScale = ts; render(); return; }
        const sx = state.camX, sy = state.camY, ss = state.camScale;
        const t0 = performance.now(), dur = 420;
        function step(now) {
          const u = Math.min(1, (now - t0) / dur);
          const e = 1 - Math.pow(1 - u, 3);
          state.camX = sx + (tx - sx) * e;
          state.camY = sy + (ty - sy) * e;
          state.camScale = ss + (ts - ss) * e;
          render();
          if (u < 1) state.animId = requestAnimationFrame(step);
          else state.animId = 0;
        }
        state.animId = requestAnimationFrame(step);
      }

      function fitScope(instant = false) {
        const c = cameraForBbox(state.scopeBbox, 0.09);
        animateCamera(c.x, c.y, c.scale, instant);
      }

      function zoomToPoint(lat, lon, spanDeg) {
        const c = cameraForBbox({ minLat: lat - spanDeg * 0.5, maxLat: lat + spanDeg * 0.5, minLon: lon - spanDeg * 0.68, maxLon: lon + spanDeg * 0.68 }, 0.14);
        animateCamera(c.x, c.y, c.scale, false);
      }

      function cssVar(name) { return getComputedStyle(document.body).getPropertyValue(name).trim(); }

      function drawPoly(ring) {
        ctx.beginPath();
        ctx.moveTo(projX(lonToX(ring[0][1])), projY(latToY(ring[0][0])));
        for (let i = 1; i < ring.length; i++) ctx.lineTo(projX(lonToX(ring[i][1])), projY(latToY(ring[i][0])));
        ctx.closePath();
      }

      function render() {
        const sea = cssVar("--map-sea"), land = cssVar("--map-land"), coast = cssVar("--map-coast");
        const gridCol = cssVar("--map-grid"), trackCol = cssVar("--map-track");
        const l1Fill = cssVar("--l1-fill"), l2Fill = cssVar("--l2-fill"), l3Fill = cssVar("--l3-fill"), l3Stroke = cssVar("--l3-stroke");
        const brand = cssVar("--brand-primary"), textPri = cssVar("--text-primary"), muted = cssVar("--text-muted");

        ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.fillStyle = sea; ctx.fillRect(0, 0, viewW, viewH);

        // Degree graticule (stronger in ECDIS & Daylight Chart)
        ctx.strokeStyle = gridCol; ctx.lineWidth = 1;
        ctx.font = "600 9.5px ui-monospace, Consolas, monospace";
        ctx.fillStyle = state.style === "style-b" ? "rgba(125,211,252,0.72)" : muted;
        for (let lon = 126; lon <= 138; lon += (state.style === "style-b" ? 0.5 : 1)) {
          const sx = projX(lonToX(lon));
          if (sx > 0 && sx < viewW) {
            ctx.beginPath(); ctx.moveTo(sx, 0); ctx.lineTo(sx, viewH); ctx.stroke();
            if (lon % 1 === 0) ctx.fillText(`${lon}°E`, sx + 3, viewH - 6);
          }
        }
        for (let lat = 31; lat <= 37; lat += (state.style === "style-b" ? 0.5 : 1)) {
          const sy = projY(latToY(lat));
          if (sy > 0 && sy < viewH) {
            ctx.beginPath(); ctx.moveTo(0, sy); ctx.lineTo(viewW, sy); ctx.stroke();
            if (lat % 1 === 0) ctx.fillText(`${lat}°N`, 6, sy - 3);
          }
        }

        // Scoped vector boundary frame (visually proves only required map data is loaded!)
        const bb = state.scopeBbox;
        if (bb) {
          const x0 = projX(lonToX(bb.minLon)), x1 = projX(lonToX(bb.maxLon));
          const y0 = projY(latToY(bb.maxLat)), y1 = projY(latToY(bb.minLat));
          ctx.strokeStyle = state.style === "style-b" ? "rgba(34,211,238,0.45)" : "rgba(148,163,184,0.38)";
          ctx.setLineDash([5, 5]); ctx.lineWidth = 1.2;
          ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
          ctx.setLineDash([]);
        }

        // Clipped GSHHG coastlines (scoped ONLY to active bbox!)
        ctx.fillStyle = land; ctx.strokeStyle = coast; ctx.lineWidth = state.style === "style-c" ? 1.2 : 0.9;
        for (const r of state.scopedRings) {
          drawPoly(r); ctx.fill(); ctx.stroke();
        }

        // Port labels inside scope
        ctx.font = `600 10px ${cssVar("--font-sans")}`;
        ctx.fillStyle = state.style === "style-c" ? "rgba(15,41,66,0.72)" : (state.style === "style-e" ? "rgba(15,23,42,0.68)" : "rgba(226,232,240,0.58)");
        for (const pt of S.ports) {
          if (pt.lat < bb.minLat || pt.lat > bb.maxLat || pt.lon < bb.minLon || pt.lon > bb.maxLon) continue;
          const px = projX(lonToX(pt.lon)), py = projY(latToY(pt.lat));
          ctx.beginPath(); ctx.arc(px, py, 2.2, 0, Math.PI * 2); ctx.fill();
          ctx.fillText(pt.name, px + 5, py + 3);
        }

        // App-specific map overlays
        if (state.app === "forecast" || state.app === "deviation") {
          const b = state.app === "forecast" ? S.s2 : S.s6;
          if (state.showL1) {
            ctx.strokeStyle = sea; ctx.lineWidth = 1.1;
            for (const h of b.kin) { drawPoly(h.poly); ctx.fillStyle = l1Fill; ctx.fill(); ctx.stroke(); }
          }
          if (state.showL2) {
            ctx.strokeStyle = sea; ctx.lineWidth = 1.1;
            for (const h of b.type) { drawPoly(h.poly); ctx.fillStyle = l2Fill; ctx.fill(); ctx.stroke(); }
          }
          if (state.showL3 && b.imo.length) {
            for (const h of b.imo) { drawPoly(h.poly); ctx.fillStyle = l3Fill; ctx.fill(); ctx.strokeStyle = sea; ctx.lineWidth = 1.1; ctx.stroke(); }
            ctx.strokeStyle = l3Stroke; ctx.lineWidth = 2;
            for (const h of b.imo) if (b.hot_ids.includes(h.id)) { drawPoly(h.poly); ctx.stroke(); }
          }
          if (state.app === "deviation") {
            const ec = S.voyages.hakata.pts;
            ctx.beginPath(); ctx.moveTo(projX(lonToX(ec[0][1])), projY(latToY(ec[0][0])));
            for (let i = 1; i < ec.length; i++) ctx.lineTo(projX(lonToX(ec[i][1])), projY(latToY(ec[i][0])));
            ctx.strokeStyle = trackCol; ctx.lineWidth = 2; ctx.setLineDash([4, 4]); ctx.stroke(); ctx.setLineDash([]);
          }
          const ox = projX(lonToX(b.lon)), oy = projY(latToY(b.lat));
          ctx.beginPath(); ctx.arc(ox, oy, 6, 0, Math.PI * 2);
          ctx.fillStyle = brand; ctx.strokeStyle = sea; ctx.lineWidth = 2; ctx.fill(); ctx.stroke();
        } else if (state.app === "voyage") {
          const v = S.voyages[state.voyageId];
          ctx.beginPath(); ctx.moveTo(projX(lonToX(v.pts[0][1])), projY(latToY(v.pts[0][0])));
          for (let i = 1; i < v.pts.length; i++) ctx.lineTo(projX(lonToX(v.pts[i][1])), projY(latToY(v.pts[i][0])));
          ctx.strokeStyle = trackCol; ctx.lineWidth = 2.6; ctx.stroke();

          for (const wp of v.waypoints) {
            const wx = projX(lonToX(wp.lon)), wy = projY(latToY(wp.lat));
            const isAct = state.activeWpId === wp.id;
            ctx.beginPath(); ctx.arc(wx, wy, isAct ? 8.5 : 5.5, 0, Math.PI * 2);
            ctx.fillStyle = isAct ? brand : cssVar("--bg-surface");
            ctx.strokeStyle = isAct ? textPri : brand;
            ctx.lineWidth = isAct ? 2.5 : 2;
            ctx.fill(); ctx.stroke();
            ctx.font = `700 10px ui-monospace, Consolas, monospace`;
            ctx.fillStyle = textPri;
            ctx.fillText(`${wp.id} ${wp.name}`, wx + 9, wy - 7);
          }
        } else if (state.app === "dwell") {
          const pd = S.portDwell;
          const px = projX(lonToX(pd.lon)), py = projY(latToY(pd.lat));
          const radPx = Math.max(24, state.camScale * 0.00018);
          ctx.beginPath(); ctx.arc(px, py, radPx, 0, Math.PI * 2);
          ctx.fillStyle = "rgba(245,158,11,0.16)"; ctx.strokeStyle = brand; ctx.lineWidth = 2; ctx.setLineDash([5, 4]);
          ctx.fill(); ctx.stroke(); ctx.setLineDash([]);
          for (const bp of pd.berthPts) {
            ctx.beginPath(); ctx.arc(projX(lonToX(bp[1])), projY(latToY(bp[0])), 4.5, 0, Math.PI * 2);
            ctx.fillStyle = brand; ctx.fill();
          }
        }
        ctx.restore();
      }

      function renderInfoPane() {
        const badge = document.getElementById("mapBadge");
        if (state.app === "forecast") {
          badge.innerHTML = `<strong>DECISION 1</strong> · Gap Forecast (S2, T+60m)`;
          infoPane.innerHTML = `
            <div>
              <div class="d-question">Where is this silent vessel right now?</div>
              <div class="d-verdict">Peak: ${S.s2.peak_id} (${(S.s2.peak_p * 100).toFixed(1)}%)</div>
              <div class="d-sub">IMO ${(S.s2.w_imo * 100).toFixed(0)}% · Same Type ${(S.s2.w_type * 100).toFixed(0)}% · DR ${(S.s2.w_dr * 100).toFixed(0)}% · 1h track ${(S.s2.m_imo * 100).toFixed(0)}%</div>
            </div>
            <div class="layer-toggles">
              <label class="lt-row"><span><i class="lt-swatch" style="background:var(--l1-fill);border:1px solid var(--border-strong)"></i>Reachable Kinematics (${S.s2.kin.length})</span><input type="checkbox" id="tgL1" ${state.showL1 ? "checked" : ""}/></label>
              <label class="lt-row"><span><i class="lt-swatch" style="background:var(--l2-fill)"></i>Same Vessel Type Lanes (${S.s2.type.length})</span><input type="checkbox" id="tgL2" ${state.showL2 ? "checked" : ""}/></label>
              <label class="lt-row"><span><i class="lt-swatch" style="background:var(--l3-fill)"></i>This Vessel Hot-Spots (${S.s2.imo.length})</span><input type="checkbox" id="tgL3" ${state.showL3 ? "checked" : ""}/></label>
            </div>`;
          document.getElementById("tgL1").addEventListener("change", e => { state.showL1 = e.target.checked; render(); });
          document.getElementById("tgL2").addEventListener("change", e => { state.showL2 = e.target.checked; render(); });
          document.getElementById("tgL3").addEventListener("change", e => { state.showL3 = e.target.checked; render(); });
        } else if (state.app === "voyage") {
          const v = S.voyages[state.voyageId];
          badge.innerHTML = `<strong>DECISION 2</strong> · ${v.label} (${state.activeWpId ? "Zoomed: " + state.activeWpId : "Whole Route Scope"})`;
          infoPane.innerHTML = `
            <div>
              <div class="d-question">Did this voyage follow its route &amp; stops?</div>
              <div class="d-verdict">${v.label}</div>
              <div class="d-sub">${v.vessel} · ${v.duration} · ${v.distanceNm} · ${v.status}</div>
              <div class="ctrl-row" style="margin-top:8px;">
                <button type="button" class="seg-btn ${state.voyageId === "osaka" ? "active" : ""}" id="btnVO">Busan → Osaka</button>
                <button type="button" class="seg-btn ${state.voyageId === "hakata" ? "active" : ""}" id="btnVH">Busan → Hakata</button>
                <button type="button" class="seg-btn ${!state.activeWpId ? "active" : ""}" id="btnVFit">Fit Whole</button>
              </div>
            </div>
            <div class="wp-list">
              ${v.waypoints.map(wp => `
                <button type="button" class="wp-btn ${state.activeWpId === wp.id ? "active" : ""}" data-wp="${wp.id}">
                  <span><strong>${wp.id}</strong> · ${wp.name}</span>
                  <span class="wp-meta">${wp.sog} kt · ${wp.brg}°</span>
                </button>`).join("")}
            </div>`;
          document.getElementById("btnVO").addEventListener("click", () => { state.voyageId = "osaka"; state.activeWpId = null; switchApp("voyage"); });
          document.getElementById("btnVH").addEventListener("click", () => { state.voyageId = "hakata"; state.activeWpId = null; switchApp("voyage"); });
          document.getElementById("btnVFit").addEventListener("click", () => { state.activeWpId = null; renderInfoPane(); fitScope(false); });
          infoPane.querySelectorAll(".wp-btn").forEach(btn => {
            btn.addEventListener("click", () => {
              const wp = v.waypoints.find(x => x.id === btn.dataset.wp);
              if (!wp) return;
              state.activeWpId = wp.id;
              renderInfoPane();
              zoomToPoint(wp.lat, wp.lon, wp.zoomSpan);
            });
          });
        } else if (state.app === "dwell") {
          const pd = S.portDwell;
          badge.innerHTML = `<strong>DECISION 3</strong> · Port-Only Scoped Vector (${pd.port})`;
          infoPane.innerHTML = `
            <div>
              <div class="d-question">Is this vessel delayed beyond typical dwell?</div>
              <div class="d-verdict">${pd.status}</div>
              <div class="d-sub">${pd.port} · ${pd.vessel} — harbor-only coastline crop loaded</div>
              <div class="dwell-bar"><div class="dwell-fill" style="width:${(pd.currentDwellH / 9) * 100}%"></div><div class="dwell-mark" style="left:${(pd.typicalDwellH / 9) * 100}%"></div></div>
            </div>
            <div class="kpi-mini-grid">
              <div class="kpi-mini"><div class="v">${pd.currentDwellH}h</div><div class="l">Current dwell</div></div>
              <div class="kpi-mini"><div class="v">${pd.typicalDwellH}h</div><div class="l">Median baseline</div></div>
              <div class="kpi-mini"><div class="v">${pd.p90DwellH}h</div><div class="l">P90 threshold</div></div>
              <div class="kpi-mini"><div class="v">3</div><div class="l">Berth shifts</div></div>
            </div>`;
        } else if (state.app === "deviation") {
          badge.innerHTML = `<strong>DECISION 4</strong> · Lane Deviation (S6 Hakata Junction)`;
          infoPane.innerHTML = `
            <div>
              <div class="d-question">Did this ship diverge onto an alternate lane?</div>
              <div class="d-verdict">Yes — Inherited Hakata Lane</div>
              <div class="d-sub">0% personal IMO history south of junction; Same Vessel Type carries <strong>${(S.s6.w_type * 100).toFixed(0)}%</strong> weight.</div>
            </div>
            <div class="kpi-mini-grid">
              <div class="kpi-mini"><div class="v">${(S.s6.w_imo * 100).toFixed(0)}%</div><div class="l">IMO weight (blocked)</div></div>
              <div class="kpi-mini"><div class="v">${(S.s6.w_type * 100).toFixed(0)}%</div><div class="l">Same-Type weight</div></div>
              <div class="kpi-mini"><div class="v">${(S.s6.m_imo * 100).toFixed(0)}%</div><div class="l">1h IMO track mem</div></div>
              <div class="kpi-mini"><div class="v">${S.s6.calc_brg}° ${S.s6.bin_label}</div><div class="l">Calc bearing</div></div>
            </div>`;
        }
      }

      function resize(instantFit = false) {
        dpr = Math.min(window.devicePixelRatio || 1, 2);
        const r = mapPane.getBoundingClientRect();
        viewW = Math.max(240, Math.floor(r.width));
        viewH = Math.max(180, Math.floor(r.height));
        canvas.width = Math.floor(viewW * dpr);
        canvas.height = Math.floor(viewH * dpr);
        canvas.style.width = `${viewW}px`;
        canvas.style.height = `${viewH}px`;
        if (instantFit && state.scopeBbox) fitScope(true);
        else render();
      }

      function switchApp(appId) {
        state.app = appId;
        state.activeWpId = null;
        document.querySelectorAll(".sidebar-nav-item").forEach(b => {
          const on = b.dataset.app === appId;
          b.classList.toggle("active", on);
          b.setAttribute("aria-selected", String(on));
        });
        rebuildScopedVectors();
        renderInfoPane();
        fitScope(false);
      }

      document.querySelectorAll(".sidebar-nav-item").forEach(btn => {
        btn.addEventListener("click", () => switchApp(btn.dataset.app));
      });

      document.querySelectorAll(".style-pill").forEach(btn => {
        btn.addEventListener("click", () => {
          state.style = btn.dataset.style;
          document.body.dataset.style = state.style;
          document.querySelectorAll(".style-pill").forEach(p => p.classList.toggle("active", p === btn));
          requestAnimationFrame(() => resize(true));
        });
      });

      document.getElementById("btnFitScope").addEventListener("click", () => { state.activeWpId = null; renderInfoPane(); fitScope(false); });
      document.getElementById("btnZoomIn").addEventListener("click", () => animateCamera(state.camX, state.camY, state.camScale * 1.45));
      document.getElementById("btnZoomOut").addEventListener("click", () => animateCamera(state.camX, state.camY, state.camScale / 1.45));

      canvas.addEventListener("mousedown", e => { state.dragging = true; state.dragX = e.clientX; state.dragY = e.clientY; });
      window.addEventListener("mousemove", e => {
        if (!state.dragging) return;
        state.camX -= (e.clientX - state.dragX) / state.camScale;
        state.camY -= (e.clientY - state.dragY) / state.camScale;
        state.dragX = e.clientX; state.dragY = e.clientY; render();
      });
      window.addEventListener("mouseup", () => { state.dragging = false; });
      canvas.addEventListener("wheel", e => {
        e.preventDefault();
        state.camScale = Math.max(2000, Math.min(240000, state.camScale * (e.deltaY < 0 ? 1.2 : 1 / 1.2)));
        render();
      }, { passive: false });
      window.addEventListener("resize", () => resize(false));

      rebuildScopedVectors();
      renderInfoPane();
      resize(true);
    })();
  </script>
</body>
</html>
"""


def main() -> None:
    payload = build_showcase_payload()
    pjson = json.dumps(payload, separators=(",", ":"))
    out = HTML_TEMPLATE.replace("__SHOWCASE_PAYLOAD__", pjson)
    OUT_HTML.write_text(out, encoding="utf-8")
    print(f"Wrote {OUT_HTML} ({len(out.encode('utf-8')) / 1024:.1f} KB)")
    print(f"  Coastline simplification: {payload['meta']['raw_verts']:,} -> {payload['meta']['simp_verts']:,} verts ({payload['meta']['total_rings']} rings)")
    print(f"  S2 hexes: kin={len(payload['s2']['kin'])} type={len(payload['s2']['type'])} imo={len(payload['s2']['imo'])}")
    print(f"  S6 hexes: kin={len(payload['s6']['kin'])} type={len(payload['s6']['type'])} imo={len(payload['s6']['imo'])}")


if __name__ == "__main__":
    main()
