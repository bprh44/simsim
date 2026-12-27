"""Build 8 completely standalone, independent, Operate-mode Impeccable (95+ target)
maritime decision apps under D:\\Vibe\\simsim\\apps\\01_live_fleet_radar\\ .. 08_wpi_ports\\.

Each folder contains ONE self-contained `index.html` with ALL of its own CSS, inline SVG
iconography, Canvas renderer, and JS logic. Zero imports from other tab folders, zero
shared CSS/UI JS libraries, zero external CDN URLs. Tabs ONLY load pure dataset files
from `../_shared_data/*.data.js`.

Enforces:
- Impeccable craft-floor.md (zero kicker/eyebrow labels, crisp 16px inline SVGs,
  zero nested cards, themed selection/caret/scrollbars, tabular numerals, single elevation)
- Zero detector warnings (minimum 11.5px pill / 12px UI / 13px body, WCAG AA+ >=4.5:1
  in both Dark ECDIS and Daylight Chart parchment themes, neutral shadows)
- Grounded solid left rail with tactile translateX hover items + collapsible 64px icon rail
- Docked solid 48px top toolbar (zero floating overlap), persistent Inspector toggle,
  drawer-aware camera centering, label collision suppression, zero innerHTML thrashing,
  full keyboard shortcuts, CSV export, <details> progressive disclosure, cross-tab URL
  handoffs with Back breadcrumbs, and per-tab Help & Glossary <dialog>.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List

APPS_ROOT = Path(r"D:\Vibe\simsim\apps")

# Tab registry: (id, folder, title, subtitle, accent, data_files, icon_svg_path, decision_desc, glossary_items)
TABS: List[Dict] = [
    {
        "id": "radar",
        "folder": "01_live_fleet_radar",
        "title": "Live Fleet Radar",
        "sub": "Where is every ship now?",
        "ab_b_label": "Fleet Board",
        "ab_default": "map",
        "accent": "#22d3ee",
        "data_files": ["overlays.data.js", "fleet.data.js", "pi_gaps.data.js"],
        "svg": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><path d="M12 12l5-5"/><circle cx="12" cy="12" r="1.5" fill="currentColor" stroke="none"/>',
        "decision": "Monitor current fleet positions, motion state, and recent 4-hour wakes across the full replay window up to the current UTC timestamp, then jump directly into a gap forecast or voyage audit using the selected vessel's live state.",
        "glossary": [
            ("Passenger Ferry (60)", "AIS vessel type code 60 — scheduled Ro-Pax passenger/cargo ferries operating across the Korea Strait."),
            ("High-Speed Craft (40)", "AIS vessel type code 40 — fast hydrofoil/catamaran passenger vessel (STRAIT FALCON)."),
            ("Calculated Speed & Bearing", "Derived from consecutive geodesic positions (Haversine distance / elapsed seconds). Reported AIS SOG/COG is never blindly trusted."),
            ("In Port / Idle", "Vessel moving below 2.0 kt inside one H3 cell for at least 30 minutes (does not rely on self-reported Nav Status 5)."),
            ("H3 Index", "Uber H3 hexagonal grid ID (~0.74 km² at Resolution 8) used for consistent port matching and spatial lookups."),
        ],
    },
    {
        "id": "cone",
        "folder": "02_gap_cone",
        "title": "3-Tier Gap Cone",
        "sub": "If silent, where is it?",
        "ab_b_label": "Confidence Matrix",
        "ab_default": "map",
        "accent": "#f5b963",
        "data_files": ["overlays.data.js", "gap_cone.data.js", "pi_gaps.data.js"],
        "svg": '<path d="M12 19L4 6.5a11 11 0 0 1 16 0L12 19z"/><path d="M12 19L7.5 11.5a5.5 5.5 0 0 1 9 0L12 19z"/>',
        "decision": "Estimate where a vessel that stopped transmitting AIS is most likely located between 15 and 180 minutes later by blending reachable kinematics (L1), same-class historical routes (L2), and vessel-specific hot-spots (L3).",
        "glossary": [
            ("L1 · Reachable Fan", "All water H3 Res-6 hexes reachable given speed, heading, and elapsed silence time (physics baseline / dead reckoning)."),
            ("L2 · Same Vessel Type Routes", "Historical corridor transitions learned from all vessels sharing the same AIS vessel class (Type 60 ferries and Type 40 high-speed craft)."),
            ("L3 · Vessel Hot-Spots (IMO)", "High-probability cells observed specifically on this ship's own historical voyages."),
            ("Dead Reckoning (DR)", "Forward physics projection using speed, bearing, and turn rate when no nearby shipping-lane history supports the ping."),
            ("Nearby Lane Buffer", "Search radius of up to 2 H3 Res-6 hex rings around an off-route click to blend nearby lane history safely when heading aligns within 30°."),
            ("1-Hour Track Memory", "Recency-weighted check over the past 60 minutes measuring whether the vessel was actually following the lane before going silent."),
        ],
    },
    {
        "id": "voyage",
        "folder": "03_voyage_history",
        "title": "Voyage History",
        "sub": "Audit completed legs & risk",
        "ab_b_label": "Risk & Ledger",
        "ab_default": "map",
        "accent": "#a78bfa",
        "data_files": ["overlays.data.js", "voyages.data.js", "pi_gaps.data.js"],
        "svg": '<circle cx="6" cy="18" r="2.5"/><circle cx="18" cy="6" r="2.5"/><path d="M8.2 16.5C11 14 10 10 15.8 7.5"/>',
        "decision": "Audit completed stop-to-stop voyages newest first on the full global chart, inspect every chronological phase through the colliding push-stick milestone telemetry table, and pinpoint kinematic risk onset via per-point safety scores.",
        "glossary": [
            ("Completed Voyage", "A finished port-to-port leg (arrival ≤ current UTC time) starting at departure from a confirmed idle stop and ending at the next confirmed idle stop."),
            ("Global Chart", "Full Natural Earth global landmass overlaid seamlessly with high-resolution GSHHG East Asia coastlines — clip-wall seams suppressed so zero regional box appears."),
            ("Push-Stick Milestone Banner", "Sticky phase, date, and risk-onset section headers inside the telemetry table that collide and push off-screen as you scroll through chronological AIS points."),
            ("Kinematic Safety Score (0–100)", "Heuristic per-point risk indicator matching duckdb_engine.py: penalizes overspeed (>22 kt ferry / >36 kt HSC), rapid acceleration (>0.8 kt/min), sharp turn rate (>20°/min), and AIS gaps (>300 s). Demo heuristic only — not for underwriting."),
            ("Risk Flags", "Primary penalty trigger at a point: OK (≥90), TURN, ACCEL, GAP, SPEED, or JUMP (>45 kt impossible position jump)."),
        ],
    },
    {
        "id": "corridors",
        "folder": "04_corridor_summary",
        "title": "Corridor Summary",
        "sub": "Which lanes drive volume?",
        "ab_b_label": "O-D Matrix",
        "ab_default": "map",
        "accent": "#38bdf8",
        "data_files": ["overlays.data.js", "corridors.data.js", "pi_gaps.data.js"],
        "svg": '<path d="M4 17h16"/><path d="M4 12h13"/><path d="M14 9l3 3-3 3"/><path d="M4 7h9"/>',
        "decision": "Compare active origin-to-destination shipping corridors across all completed voyages up to the current timestamp by voyage count, average speed, distance, and prior dwell.",
        "glossary": [
            ("Origin → Destination Lane", "Directed pair of matched ports (or synthetic unmapped berths) aggregated across all completed fleet voyages up to the current timestamp."),
            ("Channel Track", "Representative real AIS path for that corridor so lane lines follow navigable straits instead of crossing land."),
            ("Exact Sample Match", "Jump-to-Voyage opens a real completed leg on the selected lane directly in Voyage History — never silently substituting a different route."),
        ],
    },
    {
        "id": "ports",
        "folder": "05_port_analytics",
        "title": "Port Analytics",
        "sub": "Where is dwell & exposure?",
        "ab_b_label": "Flow Chord",
        "ab_default": "nomap",
        "accent": "#4ade80",
        "data_files": ["overlays.data.js", "ports.data.js", "corridors.data.js", "pi_gaps.data.js"],
        "svg": '<circle cx="12" cy="5" r="2"/><path d="M12 7v13"/><path d="M5 13a7 7 0 0 0 14 0"/><path d="M8 10h8"/>',
        "decision": "Compare port call volume, distinct hull exposure (by IMO), median/mean dwell times, and open in-port visits across two A/B views: Variant A (Harbor Map) and Variant B (No-Map Flow Chord Diagram showing directed port-to-port voyages and nautical miles).",
        "glossary": [
            ("Variant B · Flow Chord (No Map)", "Zero-map circular network view connecting origin and destination ports via directed ribbons sized by voyage count or total nautical miles. Self-loop teardrops represent same-port excursions (e.g., Busan → Busan)."),
            ("Distinct Hulls (IMO)", "Unique ships counted by IMO number so future MMSI changes never double-count the same vessel."),
            ("Policy Geodesic Radius", "Data-driven matching circle around each port center (Large 5 NM, Medium 3 NM, Small 1.5 NM, Very Small 1 NM)."),
            ("OSM Regional Port", "Repeating berth matched within ≤1.5 NM of an ODbL OpenStreetMap harbour or ferry terminal (e.g., Port of Jeju, Port of Hitakatsu) when absent from NGA WPI."),
            ("Offshore Stop", "Confirmed idle stop >1.5 NM from any verified WPI port or OSM harbour/ferry terminal, flagged for analyst review."),
        ],
    },
    {
        "id": "spata",
        "folder": "06_spata_hotspots",
        "title": "Density & Hotspots",
        "sub": "Where do ships cluster?",
        "ab_b_label": "Diurnal Matrix",
        "ab_default": "map",
        "accent": "#2dd4bf",
        "data_files": ["overlays.data.js", "spata.data.js", "pi_gaps.data.js"],
        "svg": '<polygon points="12 3 19.5 7.5 19.5 16.5 12 21 4.5 16.5 4.5 7.5 12 3"/><polygon points="12 8 15.5 10 15.5 14 12 16 8.5 14 8.5 10 12 8"/>',
        "decision": "Discover where and when fleet activity concentrates across all recorded AIS pings up to the current timestamp by slicing time-of-day/weekday windows and running spherical density clustering over H3 cells.",
        "glossary": [
            ("H3 Res 7 / Res 6 Rollup", "Resolution 7 (~5.2 km²) gives harbor-level precision; Resolution 6 (~36 km²) rolls up cells via exact hull bitmasks."),
            ("DBSCAN Radius (eps km)", "Maximum spherical Haversine distance between cell centroids considered neighbors when forming a hotspot."),
            ("Min Pings (minPts)", "Minimum combined ping count inside a cell's neighborhood required to seed a high-activity hotspot."),
            ("Convex Hull", "Dashed minimum bounding polygon wrapping all H3 cells that belong to a discovered hotspot node."),
        ],
    },
    {
        "id": "anomalies",
        "folder": "07_anomalies_health",
        "title": "Anomalies & Alerts",
        "sub": "Which AIS alerts need review?",
        "ab_b_label": "Triage Timeline",
        "ab_default": "map",
        "accent": "#f87171",
        "data_files": ["overlays.data.js", "anomalies.data.js", "pi_gaps.data.js"],
        "svg": '<path d="M12 4l9 16H3L12 4z"/><path d="M12 10v4"/><circle cx="12" cy="17" r="0.8" fill="currentColor" stroke="none"/>',
        "decision": "Triage rule-based AIS anomalies (blackout gaps, stitched GNSS spoofing episodes, dual-track identity conflicts, and cross-track off-corridor detours), review benign on-corridor operational delays separately, launch gap forecasts from blackout origins, and inspect pipeline hygiene.",
        "glossary": [
            ("AIS Blackout (DARK_AIS_GAP)", "Elapsed gap over 10 minutes between consecutive observations for the same vessel. One click launches the 3-Tier Gap Cone at the blackout start."),
            ("GNSS Spoofing Episode (GNSS_SPOOFING)", "Paired teleport jumps (≥100 kt unclipped implied speed across ≥2 NM) stitched into a single episode covering the full false parallel track and quarantined span."),
            ("Dual-Track Conflict (IDENTITY_MULTIPLEXING)", "Extended burst (≥10 transitions >45 kt in one UTC day) indicating interleaved vessels sharing one IMO; ghost pings are quarantined from clean KPI rollups."),
            ("Off-Corridor Detour (OFF_CORRIDOR_DETOUR)", "Sustained excursion outside the vessel's canonical H3 Res-7 corridor envelope (k=2 buffer, ≥15 min), merged with any overlapping offshore loiter stop."),
            ("Benign Delay (OPERATIONAL_DELAY)", "INFO-level on-corridor schedule/speed variance (e.g., weather delay) with zero dark gaps, spoofing, or corridor deviation — kept separate from deceptive alerts."),
            ("JSD Predictability (0.906)", "Corridor predictability index evaluated across 4,741 Markov states and 68 voyages (0 = random, 1 = deterministic)."),
        ],
    },
    {
        "id": "wpi",
        "folder": "08_wpi_ports",
        "title": "Ports & Anchorages",
        "sub": "Browse global & small sites",
        "ab_b_label": "Port Directory",
        "ab_default": "map",
        "accent": "#fbbf24",
        "data_files": ["overlays.data.js", "wpi.data.js", "pi_gaps.data.js"],
        "svg": '<circle cx="12" cy="12" r="9"/><path d="M3.5 9h17M3.5 15h17"/><path d="M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
        "decision": "Explore all 3,804 official NGA World Port Index geofences globally plus 1,665 open-data East Asia small harbors, ferry terminals, marinas, and anchorages (including Incheon / Gyeongin).",
        "glossary": [
            ("NGA World Port Index (WPI)", "Authoritative global reference catalog of 3,804 commercial ports with harbor size, shelter, pilotage, and policy matching radii."),
            ("OSM / OpenSeaMap Small Sites", "1,665 legally fetched open-data (ODbL) East Asia ferry terminals, marinas, small harbors, and anchorages covering Korea & Japan — including 48 sites around Incheon / Gyeongin (37.55°N, 126.78°E)."),
            ("Incheon / Gyeongin Preset", "One-click camera preset centered on 37.546°N, 126.784°E showing local ferry terminals, harbors, and coastal approaches."),
            ("H3 Density (Res 3 / Res 4)", "Precomputed global port-density hexagons excluding antimeridian-wrapping cells so zero horizontal streak lines appear."),
        ],
    },
]

SHARED_CSS = r"""
    :root {
      color-scheme: dark;
      --bg-canvas: #0a1220;
      --bg-sidebar: #0e1626;
      --bg-toolbar: #0f192b;
      --bg-surface: #121c2e;
      --bg-elevated: #18253d;
      --bg-input: #172338;
      --bg-subtle: rgba(255, 255, 255, 0.045);
      --border-subtle: rgba(255, 255, 255, 0.12);
      --border-strong: rgba(255, 255, 255, 0.36);
      --text-primary: #f1f5f9;
      --text-secondary: #cbd5e1;
      --text-muted: #94a3b8;
      --brand-primary: #f5b963;
      --brand-ink: #0f172a;
      --brand-light: rgba(245, 185, 99, 0.14);
      --tool-active-bg: #f5b963;
      --tool-active-fg: #0f172a;
      --ok-fg: #6ee7b7;
      --ok-bg: rgba(16, 185, 129, 0.16);
      --ok-bd: rgba(110, 231, 183, 0.40);
      --warn-fg: #fcd34d;
      --warn-bg: rgba(245, 158, 11, 0.16);
      --warn-bd: rgba(252, 211, 77, 0.42);
      --hi-fg: #fca5a5;
      --hi-bg: rgba(239, 68, 68, 0.18);
      --hi-bd: rgba(252, 165, 165, 0.45);
      --info-fg: #7dd3fc;
      --info-bg: rgba(56, 189, 248, 0.14);
      --info-bd: rgba(125, 211, 252, 0.38);
      --muted-fg: #cbd5e1;
      --muted-bg: rgba(148, 163, 184, 0.14);
      --muted-bd: rgba(148, 163, 184, 0.30);
      --sel-bg: rgba(245, 185, 99, 0.34);
      --backdrop-bg: rgba(5, 10, 18, 0.68);
      --map-sea: #0a1220;
      --map-land: #172438;
      --map-coast: rgba(148, 163, 184, 0.72);
      --map-grid: rgba(148, 163, 184, 0.11);
      --map-label: #f1f5f9;
      --map-halo: #0a1220;
      --map-tick: #94a3b8;
      --canvas-ring: #ffffff;
      --type60: #22d3ee;
      --type40: #f59e0b;
      --idle-col: #94a3b8;
      --shadow-panel: 0 12px 32px rgba(0, 0, 0, 0.42);
      --shadow-item: 0 4px 14px rgba(0, 0, 0, 0.30);
      --sidebar-w: 248px;
      --drawer-w: 344px;
      --drawer-occ: 368px;
      --font-sans: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
      --font-mono: ui-monospace, "Cascadia Mono", "SFMono-Regular", Menlo, Consolas, monospace;
      scrollbar-color: #334155 #0e1626;
      scrollbar-width: thin;
      caret-color: #f5b963;
    }

    body[data-theme="chart"] {
      color-scheme: light;
      --bg-canvas: #d6e6f2;
      --bg-sidebar: #f3efe4;
      --bg-toolbar: #fbf8ef;
      --bg-surface: #fbf8ef;
      --bg-elevated: #efe9d8;
      --bg-input: #ffffff;
      --bg-subtle: rgba(15, 41, 66, 0.055);
      --border-subtle: rgba(15, 41, 66, 0.18);
      --border-strong: rgba(15, 41, 66, 0.58);
      --text-primary: #0f2942;
      --text-secondary: #243f59;
      --text-muted: #3b5369;
      --brand-primary: #9a3412;
      --brand-ink: #ffffff;
      --brand-light: rgba(154, 52, 18, 0.11);
      --tool-active-bg: #0f2942;
      --tool-active-fg: #ffffff;
      --ok-fg: #14532d;
      --ok-bg: #dcfce7;
      --ok-bd: #86efac;
      --warn-fg: #78350f;
      --warn-bg: #fef3c7;
      --warn-bd: #fcd34d;
      --hi-fg: #7f1d1d;
      --hi-bg: #fee2e2;
      --hi-bd: #fca5a5;
      --info-fg: #0c4a6e;
      --info-bg: #e0f2fe;
      --info-bd: #7dd3fc;
      --muted-fg: #334155;
      --muted-bg: #e2e8f0;
      --muted-bd: #cbd5e1;
      --sel-bg: rgba(15, 41, 66, 0.18);
      --backdrop-bg: rgba(15, 41, 66, 0.42);
      --map-sea: #cce1f0;
      --map-land: #ebe2c7;
      --map-coast: #6d5d43;
      --map-grid: rgba(15, 41, 66, 0.13);
      --map-label: #0f2942;
      --map-halo: #cce1f0;
      --map-tick: #375068;
      --canvas-ring: #0f2942;
      --type60: #0369a1;
      --type40: #b45309;
      --idle-col: #475569;
      --shadow-panel: 0 10px 26px rgba(15, 41, 66, 0.18);
      --shadow-item: 0 4px 12px rgba(15, 41, 66, 0.12);
      scrollbar-color: #94a3b8 #f3efe4;
      scrollbar-width: thin;
      caret-color: #9a3412;
    }

    *, *::before, *::after { box-sizing: border-box; }
    ::selection { background: var(--sel-bg); color: var(--text-primary); }
    code {
      font-family: var(--font-mono); font-size: 12px;
      padding: 1px 5px; border-radius: 4px; background: var(--bg-subtle); color: var(--text-primary);
    }
    a { text-underline-offset: 2px; }

    html, body {
      margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden;
      background: var(--bg-canvas); color: var(--text-primary);
      font-family: var(--font-sans); font-size: 13px; line-height: 1.45;
      accent-color: var(--brand-primary);
    }

    .tabular { font-variant-numeric: tabular-nums; }
    .mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
    .sr-only {
      position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
      overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0;
    }
    .skip-link {
      position: fixed; left: -999px; top: 8px; z-index: 99;
      padding: 8px 12px; border-radius: 6px; background: var(--tool-active-bg); color: var(--tool-active-fg);
      font-weight: 700; text-decoration: none;
    }
    .skip-link:focus { left: 8px; }

    /* Shell */
    .app-shell { display: flex; width: 100%; height: 100%; overflow: hidden; }

    /* Solid Grounded Left Sidebar (Global Rule #2) */
    .sidebar {
      flex: 0 0 var(--sidebar-w); width: var(--sidebar-w); height: 100%;
      margin: 0; border-radius: 0; background: var(--bg-sidebar);
      border-right: 1px solid var(--border-subtle);
      display: flex; flex-direction: column; z-index: 30;
      transition: width 0.2s cubic-bezier(0.16, 1, 0.3, 1), flex-basis 0.2s cubic-bezier(0.16, 1, 0.3, 1);
    }
    body.rail-collapsed .sidebar { --sidebar-w: 68px; flex: 0 0 68px; width: 68px; }

    .side-head {
      padding: 14px 12px 12px; border-bottom: 1px solid var(--border-subtle);
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
      min-height: 60px;
    }
    .brand-row { display: flex; align-items: center; gap: 9px; min-width: 0; }
    .brand-logo {
      flex: 0 0 34px; width: 34px; height: 34px; border-radius: 9px;
      padding: 3px; background: #121c2e;
      border: 1px solid rgba(245, 185, 99, 0.34);
      box-shadow: 0 2px 10px rgba(0, 0, 0, 0.42);
      object-fit: contain;
    }
    .brand-wrap { min-width: 0; }
    .side-title {
      margin: 0; font-size: 15px; font-weight: 700; letter-spacing: -0.02em;
      color: var(--text-primary); line-height: 1.2; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
      text-wrap: balance;
    }
    .side-sub {
      margin: 2px 0 0; font-size: 12px; color: var(--text-muted);
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }
    body.rail-collapsed .brand-row,
    body.rail-collapsed .brand-wrap { display: none; }
    .rail-toggle {
      flex: 0 0 30px; width: 30px; height: 30px; border-radius: 6px;
      border: 1px solid var(--border-strong); background: var(--bg-subtle);
      color: var(--text-secondary); cursor: pointer; display: inline-flex;
      align-items: center; justify-content: center; padding: 0;
    }
    .rail-toggle:hover { border-color: var(--brand-primary); color: var(--text-primary); }
    body.rail-collapsed .side-head { justify-content: center; padding: 14px 0; }

    .side-nav {
      flex: 1 1 auto; overflow-y: auto; overflow-x: hidden;
      padding: 10px 16px 10px 10px; display: flex; flex-direction: column; gap: 4px;
    }
    body.rail-collapsed .side-nav { padding: 10px 8px; align-items: center; overflow: visible; }
    .nav-group-label {
      font-size: 12px; font-weight: 600; color: var(--text-muted);
      padding: 10px 4px 3px; white-space: nowrap;
    }
    .nav-group-label:first-child { padding-top: 2px; }
    body.rail-collapsed .nav-group-label { display: none; }

    .sidebar-nav-item {
      --item-accent-color: #f5b963;
      position: relative; display: flex; align-items: center; gap: 10px; width: 100%;
      padding: 7px 9px; text-align: left; text-decoration: none;
      background: var(--bg-subtle); border: 1px solid var(--border-subtle);
      border-radius: 8px; color: var(--text-primary); cursor: pointer;
      transform: translateX(0);
      transition: transform 0.22s cubic-bezier(0.16, 1, 0.3, 1),
                  box-shadow 0.22s ease, border-color 0.22s ease, background-color 0.22s ease;
    }
    .sidebar-nav-item:hover {
      transform: translateX(6px);
      background: var(--bg-elevated);
      border-color: var(--brand-primary);
      box-shadow: var(--shadow-item);
    }
    .sidebar-nav-item.active {
      transform: translateX(4px);
      background: var(--brand-light);
      border-color: var(--brand-primary);
    }
    .sidebar-nav-item.active:hover { transform: translateX(8px); }
    .item-icon-box {
      flex: 0 0 28px; width: 28px; height: 28px; border-radius: 6px;
      border: 1px solid var(--border-subtle); background: var(--bg-surface);
      color: var(--text-secondary);
      display: inline-flex; align-items: center; justify-content: center;
      transition: transform 0.22s cubic-bezier(0.16, 1, 0.3, 1), background-color 0.2s ease, color 0.2s ease, border-color 0.2s ease;
    }
    .sidebar-nav-item:hover .item-icon-box {
      transform: scale(1.08) rotate(1deg);
      border-color: var(--brand-primary);
      color: var(--text-primary);
    }
    .sidebar-nav-item.active .item-icon-box {
      background: var(--tool-active-bg);
      border-color: var(--tool-active-bg);
      color: var(--tool-active-fg);
    }
    .item-body { display: block; min-width: 0; flex: 1 1 auto; }
    .item-title { display: block; font-size: 13px; font-weight: 600; color: var(--text-primary); line-height: 1.25; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .item-meta { display: block; font-size: 12px; color: var(--text-muted); margin-top: 2px; line-height: 1.2; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

    /* Collapsed Rail State */
    body.rail-collapsed .sidebar-nav-item {
      width: 46px; height: 46px; padding: 0; justify-content: center;
      transform: translateX(0);
    }
    body.rail-collapsed .sidebar-nav-item .item-body { display: none; }
    body.rail-collapsed .sidebar-nav-item:hover { transform: translateX(4px) scale(1.06); z-index: 40; }
    body.rail-collapsed .sidebar-nav-item.active { transform: translateX(2px); }
    body.rail-collapsed .sidebar-nav-item::after {
      content: attr(data-tooltip);
      position: absolute; left: calc(100% + 12px); top: 50%; transform: translateY(-50%);
      padding: 6px 10px; border-radius: 6px; white-space: nowrap;
      background: var(--bg-surface); border: 0;
      color: var(--text-primary); font-size: 12px; font-weight: 600;
      box-shadow: var(--shadow-panel); pointer-events: none;
      opacity: 0; visibility: hidden; transition: opacity 0.15s ease; z-index: 50;
    }
    body.rail-collapsed .sidebar-nav-item:hover::after,
    body.rail-collapsed .sidebar-nav-item:focus-visible::after { opacity: 1; visibility: visible; }

    /* Sidebar Footer — clean progressive disclosure */
    .side-foot {
      padding: 10px 12px; border-top: 1px solid var(--border-subtle);
    }
    body.rail-collapsed .side-foot { display: none; }
    .tools-disclosure summary {
      cursor: pointer; list-style: none; display: flex; align-items: center;
      justify-content: space-between; font-size: 12px; font-weight: 600;
      color: var(--text-muted); padding: 4px 2px; border-radius: 5px;
    }
    .tools-disclosure summary::-webkit-details-marker { display: none; }
    .tools-disclosure summary:hover { color: var(--text-primary); }
    .tools-body { display: flex; flex-direction: column; gap: 6px; padding-top: 8px; }
    .foot-btn, .foot-link {
      width: 100%; padding: 7px 10px; border-radius: 6px; text-decoration: none;
      border: 1px solid var(--border-strong); background: var(--bg-subtle);
      color: var(--text-primary); font-size: 12px; font-weight: 600;
      cursor: pointer; display: flex; justify-content: space-between; align-items: center;
    }
    .foot-btn:hover, .foot-link:hover { border-color: var(--brand-primary); background: var(--bg-elevated); }

    /* Main Column: Docked Toolbar + Map Stage (zero overlap) */
    .main-col { flex: 1 1 auto; min-width: 0; height: 100%; display: flex; flex-direction: column; overflow: hidden; }
    .top-toolbar {
      flex: 0 0 auto; min-height: 50px; padding: 7px 12px;
      background: var(--bg-toolbar); border-bottom: 1px solid var(--border-subtle);
      display: flex; align-items: center; justify-content: space-between; gap: 10px;
      flex-wrap: wrap; z-index: 20;
    }
    .tb-left { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; min-width: 0; }
    .tb-right { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
    .view-heading { margin: 0; font-size: 18px; font-weight: 700; letter-spacing: -0.02em; color: var(--text-primary); white-space: nowrap; text-wrap: balance; }
    .tb-divider { width: 1px; height: 22px; background: var(--border-subtle); margin: 0 2px; }

    .back-crumb {
      display: inline-flex; align-items: center; gap: 5px;
      padding: 4px 10px; border-radius: 6px; text-decoration: none;
      background: var(--info-bg); border: 1px solid var(--info-bd);
      color: var(--info-fg); font-size: 12px; font-weight: 600;
    }
    .back-crumb:hover { border-color: var(--text-primary); }

    .tb-btn, .chip-btn, .seg-btn {
      display: inline-flex; align-items: center; justify-content: center; gap: 5px;
      padding: 5px 10px; border-radius: 6px; font-size: 12px; font-weight: 600;
      border: 1px solid var(--border-strong); background: var(--bg-subtle);
      color: var(--text-secondary); cursor: pointer; white-space: nowrap;
      transition: border-color 0.14s ease, background-color 0.14s ease;
    }
    body[data-theme="chart"] .tb-btn, body[data-theme="chart"] .chip-btn, body[data-theme="chart"] .seg-btn {
      background: #efe9d8; border-color: rgba(15, 41, 66, 0.52); color: #0f2942;
    }
    body[data-theme="chart"] .tb-btn.active, body[data-theme="chart"] .chip-btn.active, body[data-theme="chart"] .seg-btn.active {
      background: #0f2942; border-color: #0f2942; color: #ffffff;
    }
    .tb-btn:hover, .chip-btn:hover, .seg-btn:hover { border-color: var(--brand-primary); color: var(--text-primary); }
    .tb-btn.active, .chip-btn.active, .seg-btn.active {
      background: var(--tool-active-bg); border-color: var(--tool-active-bg); color: var(--tool-active-fg);
    }
    .tb-btn.icon-only { padding: 5px 8px; min-width: 30px; }
    .tb-btn:disabled, .cta-btn:disabled { opacity: 0.45; cursor: not-allowed; }

    .tb-search, .drawer-search, .drawer-select {
      padding: 5px 10px; border-radius: 6px;
      border: 1px solid var(--border-strong); background: var(--bg-input);
      color: var(--text-primary); font-family: var(--font-sans); font-size: 13px;
    }
    .tb-search { width: 228px; }
    .drawer-search, .drawer-select { width: 100%; }
    .tb-search::placeholder, .drawer-search::placeholder { color: var(--text-muted); opacity: 1; }

    /* Map Stage */
    .map-stage { position: relative; flex: 1 1 auto; min-height: 0; overflow: hidden; }
    canvas#mapCanvas { display: block; width: 100%; height: 100%; cursor: grab; }
    canvas#mapCanvas:active { cursor: grabbing; }
    canvas#mapCanvas.is-hovering { cursor: pointer; }
    canvas#mapCanvas.is-picking { cursor: crosshair; }
    canvas#mapCanvas.is-pin-hover { cursor: grab; }
    canvas#mapCanvas.is-pin-drag { cursor: grabbing; }

    /* Inline Port Editor (Tab 08) */
    .port-edit-form { display: flex; flex-direction: column; gap: 8px; }
    .pe-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
    .pe-field { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
    .pe-field.span2 { grid-column: 1 / -1; }
    .pe-label { font-size: 11.5px; color: var(--text-muted); font-weight: 600; }
    .pe-input, .pe-select {
      width: 100%; padding: 4px 7px; border-radius: 6px;
      border: 1px solid var(--border-strong); background: var(--bg-input);
      color: var(--text-primary); font-family: var(--font-sans); font-size: 12px;
      box-sizing: border-box;
    }
    .pe-input.mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
    .pe-actions { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; }
    .pe-bar { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; }
    .pe-danger { color: var(--hi-fg); border-color: var(--hi-bd); background: var(--hi-bg); }
    .pe-danger:hover { border-color: var(--hi-fg); color: var(--hi-fg); }
    .pe-err { font-size: 11.5px; color: var(--hi-fg); font-weight: 600; }
    .pe-status { font-size: 11.5px; color: var(--ok-fg); }
    .pe-hint { font-size: 11.5px; color: var(--brand-primary); line-height: 1.35; }
    .pill-edited { background: var(--warn-bg); color: var(--warn-fg); border: 1px solid var(--warn-bd); }

    /* Right Inspector Drawer (single elevation = soft shadow only, zero ghost-card border) */
    .context-drawer {
      position: absolute; top: 12px; right: 12px; bottom: 12px; width: var(--drawer-w); max-width: calc(100% - 24px);
      z-index: 16; background: var(--bg-surface); border: 0;
      border-radius: 12px; box-shadow: var(--shadow-panel);
      display: flex; flex-direction: column; overflow: hidden;
    }
    .context-drawer.has-playback { bottom: 68px; }
    .context-drawer.hidden { display: none; }

    /* Push-Stick Milestone Telemetry Panel (Voyage History — single elevation = shadow) */
    .voy-stream-panel {
      position: absolute; left: 12px; right: calc(var(--drawer-occ) + 12px); bottom: 12px;
      height: 246px; z-index: 15; display: flex; flex-direction: column; overflow: hidden;
      border-radius: 10px; background: var(--bg-surface); border: 0; box-shadow: var(--shadow-panel);
      transition: height 0.2s cubic-bezier(0.16, 1, 0.3, 1);
    }
    .voy-stream-panel.collapsed { height: auto; min-height: 44px; }
    .stream-bar {
      flex: 0 0 auto; min-height: 44px; padding: 7px 10px;
      display: flex; align-items: center; justify-content: space-between; gap: 6px 8px; flex-wrap: wrap;
      background: var(--bg-toolbar); border-bottom: 1px solid var(--border-subtle);
    }
    .voy-stream-panel.collapsed .stream-bar { border-bottom: 0; }
    .stream-bar-left, .stream-bar-right { display: flex; align-items: center; gap: 5px; flex-wrap: wrap; min-width: 0; }
    .stream-bar .chip-btn { padding: 4px 8px; }
    .stream-bar-title { font-size: 13px; font-weight: 700; color: var(--text-primary); }
    .stream-scroll {
      flex: 1 1 auto; min-height: 0; overflow-y: auto; overflow-x: auto;
      font-family: var(--font-mono); font-size: 12px; font-variant-numeric: tabular-nums;
      background: var(--bg-surface);
    }
    .voy-stream-panel.collapsed .stream-scroll { display: none; }
    .stream-table { width: 100%; border-collapse: collapse; text-align: left; }
    .stream-table thead th {
      position: sticky; top: 0; z-index: 20; height: 32px;
      background: var(--bg-toolbar); color: var(--text-muted);
      font-family: var(--font-sans); font-size: 12px; font-weight: 700;
      padding: 6px 7px; border-bottom: 1px solid var(--border-strong);
      white-space: nowrap;
    }
    .stream-table thead th.num, .stream-table tbody td.num { text-align: right; }
    /* Colliding / Push Sticky Milestone Banners pinned directly below thead (32px) */
    .milestone-row td {
      position: sticky; top: 32px; z-index: 10;
      background: var(--bg-elevated); color: var(--text-primary);
      padding: 6px 8px;
      border-top: 1px solid var(--border-strong);
      border-bottom: 1px solid var(--border-strong);
      box-shadow: 0 3px 8px rgba(0, 0, 0, 0.24);
    }
    body[data-theme="chart"] .milestone-row td {
      background: #e5dec9; box-shadow: 0 3px 8px rgba(15, 41, 66, 0.14);
    }
    .milestone-flex { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
    .milestone-left { display: flex; align-items: center; gap: 8px; min-width: 0; }
    .milestone-date { color: var(--brand-primary); font-weight: 700; white-space: nowrap; }
    .milestone-label {
      color: var(--text-secondary); font-family: var(--font-sans); font-size: 12px; font-weight: 600;
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }
    .ping-row { cursor: pointer; }
    .ping-row td {
      padding: 5px 7px; border-bottom: 1px solid var(--border-subtle); color: var(--text-secondary);
      white-space: nowrap;
    }
    .ping-row:hover td { background: var(--bg-subtle); color: var(--text-primary); }
    .ping-row.active td { background: var(--brand-light); color: var(--text-primary); }
    .ping-row.is-risk-hi td:first-child { box-shadow: inset 3px 0 0 #dc2626; }
    .ping-row.is-risk-warn td:first-child { box-shadow: inset 3px 0 0 #d97706; }
    .ping-time-btn {
      background: none; border: 0; padding: 0; margin: 0; font: inherit; color: inherit;
      cursor: pointer; text-align: left; text-decoration: underline; text-decoration-color: transparent;
    }
    .ping-time-btn:hover, .ping-time-btn:focus-visible { text-decoration-color: currentColor; }

    /* Unified A/B Switcher & Variant B No-Map Analytical Stage */
    .ab-switch {
      display: inline-flex; align-items: center; gap: 3px;
      padding: 2px; border-radius: 7px; background: var(--bg-subtle); border: 1px solid var(--border-strong);
    }
    .ab-switch .tb-btn { padding: 4px 9px; }
    .ab-switch .tb-btn:not(.active) { border-color: transparent; background: transparent; }
    body[data-theme="chart"] .ab-switch .tb-btn:not(.active) { background: transparent; border-color: transparent; }
    .ab-stage {
      position: absolute; top: 0; left: 0; bottom: 0; right: var(--drawer-occ);
      display: none; flex-direction: column; background: var(--bg-canvas);
      overflow: hidden; z-index: 12;
    }
    body.ab-nomap .ab-stage { display: flex; }
    body.ab-nomap #mapCanvas { display: none; }
    body.ab-nomap .map-only-ctrl { display: none !important; }
    body.ab-nomap .ab-stage.has-playback { bottom: var(--pb-occ, 68px); }
    body.ab-nomap.is-voyage .ab-stage { bottom: 52%; }
    body.ab-nomap.is-voyage .voy-stream-panel { height: calc(52% - 20px); }
    body.ab-nomap.is-voyage .voy-stream-panel.collapsed { height: auto; min-height: 44px; }
    body.ab-nomap.is-voyage.voy-stream-collapsed .ab-stage { bottom: var(--voy-stream-h, 60px); }
    body.ab-nomap.is-voyage .legend-pill { display: none; }
    body.ab-nomap.is-cone .free-pin-bar { display: none !important; }
    body.ab-nomap.is-cone .legend-pill, body.ab-nomap.is-radar .legend-pill,
    body.ab-nomap.is-corridors .legend-pill, body.ab-nomap.is-spata .legend-pill,
    body.ab-nomap.is-anomalies .legend-pill, body.ab-nomap.is-wpi .legend-pill { display: none; }

    .ab-subbar {
      flex: 0 0 auto; padding: 10px 16px;
      background: var(--bg-surface); border-bottom: 1px solid var(--border-subtle);
      display: flex; align-items: center; justify-content: space-between; gap: 8px 12px; flex-wrap: wrap;
    }
    .ab-sub-left, .ab-sub-right { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; min-width: 0; }
    .ab-summary-txt { font-size: 13px; font-weight: 700; color: var(--text-primary); }
    .ab-scroll {
      flex: 1 1 auto; min-height: 0; overflow: auto;
      padding: 14px 16px 56px; display: flex; flex-direction: column; gap: 16px;
    }
    body.ab-nomap.is-voyage .ab-scroll { padding: 10px 14px 12px; gap: 8px; }
    .ab-sec-head {
      display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
      padding-bottom: 6px; border-bottom: 1px solid var(--border-subtle);
    }
    .ab-sec-title { margin: 0; font-size: 13px; font-weight: 700; color: var(--text-primary); }
    .ab-surface {
      background: var(--bg-surface); border-radius: 10px; padding: 12px 14px;
      box-shadow: var(--shadow-item);
    }
    .ab-grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 14px; }
    .ab-kpi-strip {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(125px, 1fr)); gap: 10px 16px;
      padding-bottom: 12px; border-bottom: 1px solid var(--border-subtle);
    }
    .ab-svg { width: 100%; height: auto; display: block; }
    .ab-table-wrap { overflow: auto; border-radius: 8px; background: var(--bg-surface); box-shadow: var(--shadow-item); }
    .ab-table {
      width: 100%; border-collapse: collapse; font-size: 12px; font-variant-numeric: tabular-nums;
    }
    .ab-table thead th {
      position: sticky; top: 0; z-index: 4;
      background: var(--bg-toolbar); color: var(--text-muted); font-weight: 700;
      padding: 9px 10px; border-bottom: 1px solid var(--border-strong); text-align: left; white-space: nowrap;
    }
    .ab-table thead th.num, .ab-table tbody td.num { text-align: right; }
    .ab-table tbody td {
      padding: 8px 10px; border-bottom: 1px solid var(--border-subtle); color: var(--text-secondary); white-space: nowrap;
    }
    .ab-table tbody td.wrap { white-space: normal; max-width: 300px; }
    .ab-table tbody tr.is-click { cursor: pointer; }
    .ab-table tbody tr.is-click:hover td { background: var(--bg-subtle); color: var(--text-primary); }
    .ab-table tbody tr.active td { background: var(--brand-light); color: var(--text-primary); }
    .ab-bar-track { height: 7px; width: 100%; min-width: 58px; border-radius: 999px; background: var(--bg-subtle); overflow: hidden; }
    .ab-bar-fill { height: 100%; border-radius: 999px; }

    /* Port Analytics Variant B — Interactive Chord Diagram */
    .chord-svg-wrap {
      flex: 1 1 auto; min-height: 0; display: flex; align-items: center; justify-content: center;
      padding: 10px 16px 80px; overflow: hidden;
    }
    .chord-svg { width: 100%; height: 100%; max-width: 780px; max-height: 680px; overflow: visible; }
    .chord-arc, .chord-ribbon { cursor: pointer; transition: opacity 0.16s ease; }
    .chord-arc:focus-visible, .chord-ribbon:focus-visible { outline: 2px solid var(--brand-primary); outline-offset: 2px; }
    .chord-dim { opacity: 0.09 !important; }
    .chord-label { font-family: var(--font-sans); font-size: 12px; font-weight: 700; fill: var(--text-primary); pointer-events: none; }
    .chord-sublabel { font-family: var(--font-mono); font-size: 12px; fill: var(--text-muted); pointer-events: none; font-variant-numeric: tabular-nums; }
    .chord-center-title { font-family: var(--font-sans); font-size: 13px; font-weight: 700; fill: var(--text-primary); text-anchor: middle; pointer-events: none; }
    .chord-center-sub { font-family: var(--font-mono); font-size: 12px; fill: var(--text-muted); text-anchor: middle; pointer-events: none; font-variant-numeric: tabular-nums; }

    /* O-D Matrix (Tab 04) & Diurnal Heatmap (Tab 06) */
    .od-cell-btn {
      width: 100%; min-width: 54px; padding: 8px 6px; border-radius: 5px; border: 1px solid transparent;
      font-family: var(--font-mono); font-size: 12px; font-weight: 700; cursor: pointer; color: var(--text-primary);
      text-align: center;
    }
    .od-cell-btn:hover, .od-cell-btn.active { border-color: var(--canvas-ring); box-shadow: inset 0 0 0 1px var(--canvas-ring); }
    .diurnal-grid { display: grid; grid-template-columns: 52px repeat(24, minmax(18px, 1fr)); gap: 3px; align-items: center; }
    .diurnal-hdr { font-family: var(--font-mono); font-size: 12px; color: var(--text-muted); text-align: center; }
    .diurnal-day-btn {
      background: var(--bg-subtle); border: 1px solid var(--border-strong); border-radius: 5px;
      color: var(--text-primary); font-size: 12px; font-weight: 700; padding: 5px 4px; cursor: pointer; text-align: center;
    }
    .diurnal-day-btn.off { opacity: 0.45; }
    .diurnal-cell {
      height: 28px; border-radius: 4px; background: var(--bg-subtle); border: 0; padding: 0; cursor: pointer;
    }
    .diurnal-cell.dim { opacity: 0.22; }
    .diurnal-cell:hover { outline: 2px solid var(--canvas-ring); }

    /* Stacked bar row for horizontal rankings */
    .rank-row {
      display: grid; grid-template-columns: minmax(140px, 210px) 1fr 92px; gap: 10px; align-items: center;
      padding: 6px 8px; border-radius: 6px; border: 0; background: transparent; color: var(--text-primary);
      width: 100%; text-align: left; cursor: pointer; font-size: 12px;
    }
    .rank-row:hover { background: var(--bg-subtle); }
    .rank-row.active { background: var(--brand-light); box-shadow: inset 0 0 0 1px var(--brand-primary); }
    .rank-lbl { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .rank-val { text-align: right; font-family: var(--font-mono); color: var(--text-secondary); white-space: nowrap; }

    /* Corridor proportional volume bar inside Inspector list */
    .cor-row-inner { display: flex; flex-direction: column; gap: 4px; width: 100%; min-width: 0; }
    .cor-row-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; width: 100%; }
    .cor-vol-track { height: 5px; width: 100%; border-radius: 999px; background: var(--bg-subtle); overflow: hidden; }
    .cor-vol-fill { height: 100%; border-radius: 999px; transition: width 0.2s ease; }
    .drawer-head {
      padding: 13px 14px 11px; border-bottom: 1px solid var(--border-subtle);
      display: flex; justify-content: space-between; align-items: flex-start; gap: 10px;
    }
    .d-title { margin: 0; font-size: 16px; font-weight: 700; line-height: 1.25; color: var(--text-primary); letter-spacing: -0.015em; }
    .d-sub { margin: 2px 0 0; font-size: 12px; color: var(--text-muted); line-height: 1.3; }
    .icon-close {
      flex: 0 0 28px; width: 28px; height: 28px; border-radius: 6px;
      border: 1px solid var(--border-strong); background: var(--bg-subtle);
      color: var(--text-secondary); cursor: pointer; display: inline-flex;
      align-items: center; justify-content: center; padding: 0;
    }
    .icon-close:hover { border-color: var(--brand-primary); color: var(--text-primary); }
    .drawer-body {
      flex: 1 1 auto; overflow-y: auto; padding: 12px 14px 16px;
      display: flex; flex-direction: column; gap: 12px;
    }

    /* Flat divided sections inside drawer (NO nested card boxes) */
    .sec { display: flex; flex-direction: column; gap: 8px; }
    .sec + .sec { border-top: 1px solid var(--border-subtle); padding-top: 12px; }
    .sec-title { margin: 0; font-size: 12px; font-weight: 700; color: var(--text-muted); letter-spacing: 0.01em; }
    .metric-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px 12px; }
    .metric { min-width: 0; }
    .metric-v { font-size: 18px; font-weight: 700; color: var(--text-primary); font-variant-numeric: tabular-nums; line-height: 1.2; letter-spacing: -0.015em; }
    .metric-l { font-size: 12px; color: var(--text-muted); margin-top: 2px; }
    .meta-line { font-size: 12px; color: var(--text-secondary); line-height: 1.35; }
    .muted { color: var(--text-muted); }

    /* Progressive Disclosure */
    details.adv-sec { border-top: 1px solid var(--border-subtle); padding-top: 8px; }
    details.adv-sec summary {
      cursor: pointer; list-style: none; display: flex; align-items: center;
      justify-content: space-between; font-size: 12px; font-weight: 700;
      color: var(--text-secondary); padding: 4px 0;
    }
    details.adv-sec summary::-webkit-details-marker { display: none; }
    details.adv-sec summary:hover { color: var(--text-primary); }
    .chev-ico { display: inline-flex; transition: transform 0.18s ease; }
    details[open] > summary > .chev-ico { transform: rotate(180deg); }
    .adv-body { display: flex; flex-direction: column; gap: 9px; padding-top: 8px; }

    /* Controls & Lists */
    .seg-group { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
    .seg-group.c3 { grid-template-columns: repeat(3, 1fr); }
    .chip-row { display: flex; flex-wrap: wrap; gap: 5px; }
    .list-stack { display: flex; flex-direction: column; gap: 4px; }
    .list-scroll { max-height: 260px; overflow-y: auto; padding-right: 2px; }
    .row-btn {
      display: flex; justify-content: space-between; align-items: center; gap: 8px; width: 100%;
      padding: 8px 10px; text-align: left; border-radius: 7px;
      border: 1px solid transparent; border-bottom-color: var(--border-subtle);
      background: transparent; color: var(--text-primary);
      cursor: pointer; font-size: 13px;
      transition: background-color 0.14s ease, border-color 0.14s ease;
    }
    .row-btn:hover { background: var(--bg-subtle); border-color: var(--border-subtle); }
    .row-btn.active { background: var(--brand-light); border-color: var(--brand-primary); }
    .row-main { min-width: 0; }
    .row-name { font-size: 13px; font-weight: 600; color: var(--text-primary); display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 196px; }
    .row-sub { font-size: 12px; color: var(--text-muted); display: block; margin-top: 1px; }

    .cta-btn, .cta-link {
      display: inline-flex; align-items: center; justify-content: center; gap: 6px;
      width: 100%; padding: 8px 12px; border-radius: 7px; font-size: 13px; font-weight: 700;
      border: 1px solid var(--tool-active-bg); background: var(--tool-active-bg);
      color: var(--tool-active-fg); cursor: pointer; text-decoration: none;
    }
    .cta-btn:hover:not(:disabled), .cta-link:hover { filter: brightness(1.06); }
    .cta-secondary {
      background: var(--bg-subtle); color: var(--text-primary); border-color: var(--border-strong);
    }
    .cta-secondary:hover:not(:disabled) { border-color: var(--brand-primary); }

    /* Semantic Pills (>= 12px, AA+ in both themes) */
    .pill {
      display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 999px;
      font-size: 12px; font-weight: 700; white-space: nowrap; border: 1px solid transparent;
      font-variant-numeric: tabular-nums;
    }
    .pill-ok { color: var(--ok-fg); background: var(--ok-bg); border-color: var(--ok-bd); }
    .pill-warn { color: var(--warn-fg); background: var(--warn-bg); border-color: var(--warn-bd); }
    .pill-hi { color: var(--hi-fg); background: var(--hi-bg); border-color: var(--hi-bd); }
    .pill-info { color: var(--info-fg); background: var(--info-bg); border-color: var(--info-bd); }
    .pill-muted { color: var(--muted-fg); background: var(--muted-bg); border-color: var(--muted-bd); }

    /* Probability Bar */
    .cred-legend { display: flex; justify-content: space-between; font-size: 12px; font-weight: 600; color: var(--text-secondary); font-variant-numeric: tabular-nums; }
    .cred-bar {
      height: 10px; width: 100%; border-radius: 999px; overflow: hidden;
      display: flex; background: var(--bg-subtle); border: 1px solid var(--border-subtle);
    }
    .cb-imo { background: #d97706; transition: width 0.2s ease; }
    .cb-type { background: #7c3aed; transition: width 0.2s ease; }
    .cb-dr { background: #0284c7; transition: width 0.2s ease; }

    .toggle-row {
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
      font-size: 12px; color: var(--text-secondary); cursor: pointer; padding: 3px 0;
    }
    .toggle-row.is-empty { color: var(--text-muted); }
    .toggle-row.is-empty .cnt-tag { color: var(--text-muted); }
    .swatch { display: inline-block; width: 11px; height: 11px; border-radius: 3px; margin-right: 7px; vertical-align: -1px; }
    .cnt-tag { font-size: 12px; color: var(--text-muted); margin-left: auto; font-variant-numeric: tabular-nums; }

    /* Data Tables */
    .mini-table { width: 100%; border-collapse: collapse; font-size: 12px; font-variant-numeric: tabular-nums; }
    .mini-table th, .mini-table td { padding: 6px 5px; border-bottom: 1px solid var(--border-subtle); text-align: left; }
    .mini-table th { color: var(--text-muted); font-weight: 600; }

    /* Playback Bar (single elevation = shadow) */
    .playback-bar {
      position: absolute; left: 12px; right: 12px; bottom: 12px; z-index: 17;
      background: var(--bg-surface); border: 0;
      border-radius: 10px; padding: 8px 12px; box-shadow: var(--shadow-panel);
      display: flex; align-items: center; gap: 8px 10px; flex-wrap: wrap;
    }
    .utc-clock { font-family: var(--font-mono); font-size: 12px; font-weight: 700; color: var(--brand-primary); white-space: nowrap; min-width: 174px; }
    .step-note { font-size: 12px; color: var(--text-muted); white-space: nowrap; }

    /* Free Pin Kinematics Card (Gap Cone — single elevation = shadow) */
    .free-pin-bar {
      position: absolute; left: 12px; bottom: 12px; width: 326px; max-width: calc(100% - var(--drawer-occ) - 20px); z-index: 18;
      display: none; flex-direction: column; gap: 8px; padding: 12px;
      border-radius: 12px; background: var(--bg-surface);
      border: 0; box-shadow: var(--shadow-panel);
    }
    .free-pin-bar.open { display: flex; }
    .compass-row { display: grid; grid-template-columns: repeat(8, 1fr); gap: 3px; }
    .compass-btn {
      padding: 5px 0; border-radius: 5px; border: 1px solid var(--border-strong);
      background: var(--bg-subtle); color: var(--text-secondary);
      font-size: 12px; font-weight: 700; cursor: pointer;
    }
    .compass-btn.active { background: var(--tool-active-bg); border-color: var(--tool-active-bg); color: var(--tool-active-fg); }

    .day-row { display: grid; grid-template-columns: repeat(7, 1fr); gap: 4px; }
    .day-pill {
      padding: 5px 0; border-radius: 5px; border: 1px solid var(--border-strong);
      background: var(--bg-subtle); color: var(--text-secondary);
      font-size: 12px; font-weight: 700; cursor: pointer;
    }
    .day-pill.active { background: var(--tool-active-bg); border-color: var(--tool-active-bg); color: var(--tool-active-fg); }

    .slider-row {
      display: grid; grid-template-columns: 62px 1fr 56px; align-items: center; gap: 8px;
      font-size: 12px; color: var(--text-secondary);
    }
    .slider-val { text-align: right; font-weight: 700; color: var(--text-primary); font-variant-numeric: tabular-nums; white-space: nowrap; }

    /* Accessible Native Range Slider */
    input[type="range"] {
      --slider-track-size: 0.34rem; --slider-thumb-size: 0.96rem;
      --slider-track-color: var(--border-strong); --slider-fill-color: var(--brand-primary);
      --slider-thumb-color: var(--bg-surface);
      --attr-min: attr(min type(<number>), 0); --attr-max: attr(max type(<number>), 100);
      --control-value: attr(value type(<number>), 50);
      --slider-progress: calc(progress(var(--control-value), var(--attr-min), var(--attr-max)) * 100%);
      appearance: none; inline-size: 100%; block-size: 1.5rem; margin: 0; padding: 0; border: 0; background: transparent; cursor: pointer;
    }
    @supports not (opacity: progress(1, 0, 100)) {
      input[type="range"] { --slider-progress: calc((var(--control-value) - var(--attr-min)) / (var(--attr-max) - var(--attr-min)) * 100%); }
    }
    input[type="range"]::-webkit-slider-runnable-track {
      block-size: var(--slider-track-size); border-radius: 999px;
      background: linear-gradient(to right, var(--slider-fill-color) var(--slider-progress), var(--slider-track-color) var(--slider-progress));
    }
    input[type="range"]::-webkit-slider-thumb {
      -webkit-appearance: none; appearance: none; inline-size: var(--slider-thumb-size); block-size: var(--slider-thumb-size);
      margin-block-start: calc((var(--slider-track-size) - var(--slider-thumb-size)) / 2);
      border: 2px solid var(--slider-fill-color); border-radius: 50%; background: var(--slider-thumb-color);
    }
    input[type="range"]::-moz-range-track { block-size: var(--slider-track-size); border-radius: 999px; background: var(--slider-track-color); }
    input[type="range"]::-moz-range-progress { block-size: var(--slider-track-size); border-radius: 999px; background: var(--slider-fill-color); }
    input[type="range"]::-moz-range-thumb { inline-size: var(--slider-thumb-size); block-size: var(--slider-thumb-size); border: 2px solid var(--slider-fill-color); border-radius: 50%; background: var(--slider-thumb-color); }

    /* Focus rings everywhere */
    button:focus-visible, a:focus-visible, input:focus-visible, select:focus-visible, summary:focus-visible {
      outline: 2px solid var(--brand-primary); outline-offset: 2px;
    }

    /* Map Legend Pill (bottom-left, wraps cleanly, clears ticks & bars, shadow only) */
    .legend-pill {
      position: absolute; left: 12px; bottom: 28px; z-index: 14;
      display: flex; align-items: center; gap: 8px 14px; flex-wrap: wrap;
      max-width: calc(100% - var(--drawer-occ) - 24px);
      padding: 8px 14px; border-radius: 9px; font-size: 12px; line-height: 1.35;
      background: var(--bg-surface); border: 0; box-shadow: var(--shadow-item);
      color: var(--text-secondary);
    }
    .legend-pill.above-playback { bottom: 72px; }
    .legend-pill.above-freepin { bottom: 204px; }
    .legend-pill.above-stream { bottom: 266px; }
    .legend-pill.above-stream-collapsed { bottom: 66px; }
    .legend-pill.hidden { display: none; }
    .lg-item { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; flex-shrink: 0; }
    .lg-dot { display: inline-block; width: 10px; height: 10px; border-radius: 2px; flex-shrink: 0; }
    .lg-tri { display: inline-block; width: 0; height: 0; border-left: 5px solid transparent; border-right: 5px solid transparent; border-bottom: 10px solid currentColor; flex-shrink: 0; }

    /* Empty State */
    .empty-state {
      padding: 16px 10px; text-align: center; border-radius: 8px;
      border: 1px dashed var(--border-strong); color: var(--text-secondary);
      font-size: 12px; display: flex; flex-direction: column; gap: 8px; align-items: center;
    }

    /* Tooltip & Toast (shadow only, themed in both Dark & Daylight!) */
    .hex-tooltip {
      position: absolute; pointer-events: none; display: none; z-index: 25;
      padding: 8px 11px; border-radius: 8px; background: var(--bg-surface);
      border: 0; color: var(--text-primary);
      font-size: 12px; min-width: 210px; box-shadow: var(--shadow-panel);
      font-variant-numeric: tabular-nums;
    }
    .map-toast {
      position: absolute; top: 12px;
      left: calc((100% - var(--drawer-occ)) / 2); transform: translateX(-50%);
      padding: 7px 14px; border-radius: 999px; pointer-events: none; z-index: 28;
      background: var(--bg-surface); border: 0;
      color: var(--text-primary); font-size: 12px; font-weight: 600;
      box-shadow: var(--shadow-panel); opacity: 0; transition: opacity 0.2s ease;
      max-width: calc(100% - var(--drawer-occ) - 24px); white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }
    .map-toast.show { opacity: 1; }

    /* Dialogs (Help/Glossary & Expandable PI Planning) */
    dialog.app-dialog {
      width: min(920px, 94vw); max-height: 88vh; border-radius: 12px;
      border: 0; background: var(--bg-surface);
      color: var(--text-primary); padding: 0; box-shadow: var(--shadow-panel);
    }
    dialog.app-dialog::backdrop { background: var(--backdrop-bg); }
    .dlg-head {
      padding: 15px 18px; border-bottom: 1px solid var(--border-subtle);
      display: flex; justify-content: space-between; align-items: center; gap: 10px;
    }
    .dlg-head h2 { margin: 0; font-size: 18px; font-weight: 700; text-wrap: balance; }
    .dlg-body { padding: 14px 18px 20px; overflow-y: auto; max-height: calc(88vh - 64px); display: flex; flex-direction: column; gap: 14px; }
    .dlg-prose { margin: 0; color: var(--text-secondary); max-width: 68ch; font-size: 13px; }
    .pi-toolbar { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; }
    .pi-epic { border-bottom: 1px solid var(--border-subtle); padding: 6px 0; }
    .pi-epic > summary {
      cursor: pointer; list-style: none; display: flex; align-items: center; justify-content: space-between;
      gap: 10px; padding: 8px 6px; border-radius: 6px; font-size: 14px; font-weight: 700; color: var(--text-primary);
    }
    .pi-epic > summary::-webkit-details-marker { display: none; }
    .pi-epic > summary:hover { background: var(--bg-subtle); }
    .pi-epic-body { padding: 4px 4px 10px 14px; display: flex; flex-direction: column; gap: 8px; }
    .pi-feat { border-top: 1px solid var(--border-subtle); padding-top: 6px; }
    .pi-feat > summary {
      cursor: pointer; list-style: none; display: flex; align-items: center; justify-content: space-between;
      gap: 8px; padding: 6px 4px; border-radius: 5px; font-size: 13px; font-weight: 600; color: var(--text-primary);
    }
    .pi-feat > summary::-webkit-details-marker { display: none; }
    .pi-feat > summary:hover { background: var(--bg-subtle); }
    .pi-feat-body { padding: 4px 0 8px 8px; display: flex; flex-direction: column; gap: 6px; }
    .pi-table { width: 100%; border-collapse: collapse; font-size: 12px; }
    .pi-table th, .pi-table td { border-bottom: 1px solid var(--border-subtle); padding: 7px 6px; text-align: left; vertical-align: top; }
    .pi-table th { color: var(--text-muted); font-weight: 700; }
    .glossary-list { margin: 0; display: grid; gap: 8px; max-width: 68ch; }
    .glossary-list dt { font-weight: 700; font-size: 13px; color: var(--text-primary); }
    .glossary-list dd { margin: 2px 0 0; font-size: 12px; color: var(--text-secondary); }
    .kbd {
      display: inline-block; padding: 1px 6px; border-radius: 4px;
      border: 1px solid var(--border-strong); background: var(--bg-subtle);
      font-family: var(--font-mono); font-size: 12px; font-weight: 700;
    }
    .tier-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; }
    .tier-stat .tv { font-size: 14px; font-weight: 700; font-variant-numeric: tabular-nums; }
    .tier-stat .tl { font-size: 12px; color: var(--text-muted); }

    @media (max-width: 1120px) {
      :root { --drawer-w: 300px; --drawer-occ: 320px; }
      .tb-search { width: 175px; }
    }
    @media (max-width: 960px) {
      .sidebar { --sidebar-w: 68px; flex: 0 0 68px; width: 68px; }
      .brand-wrap, .nav-group-label, .item-body, .side-foot { display: none; }
      .side-nav { padding: 10px 8px; align-items: center; overflow: visible; }
      .side-head { justify-content: center; padding: 14px 0; }
      .rail-toggle { display: none; }
      .sidebar-nav-item { width: 46px; height: 46px; padding: 0; justify-content: center; }
      .sidebar-nav-item.active { transform: translateX(3px); }
      .sidebar-nav-item:hover { transform: translateX(4px) scale(1.06); z-index: 40; }
      .sidebar-nav-item::after {
        content: attr(data-tooltip);
        position: absolute; left: calc(100% + 12px); top: 50%; transform: translateY(-50%);
        padding: 6px 10px; border-radius: 6px; white-space: nowrap;
        background: var(--bg-surface); border: 0;
        color: var(--text-primary); font-size: 12px; font-weight: 600;
        box-shadow: var(--shadow-panel); pointer-events: none;
        opacity: 0; visibility: hidden; transition: opacity 0.15s ease; z-index: 50;
      }
      .sidebar-nav-item:hover::after, .sidebar-nav-item:focus-visible::after { opacity: 1; visibility: visible; }
    }
    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after { transition-duration: 0.01ms !important; animation-duration: 0.01ms !important; }
    }
"""


def build_sidebar_html(active_id: str) -> str:
    groups = [
        ("Live & Prediction", ["radar", "cone"]),
        ("Historical & Exposure", ["voyage", "corridors", "ports"]),
        ("Spatial & Compliance", ["spata", "anomalies", "wpi"]),
    ]
    by_id = {t["id"]: t for t in TABS}
    parts: List[str] = []
    for gname, ids in groups:
        parts.append(f'<div class="nav-group-label">{gname}</div>')
        for tid in ids:
            t = by_id[tid]
            is_act = tid == active_id
            href = "./index.html" if is_act else f"../{t['folder']}/index.html"
            aria_cur = ' aria-current="page"' if is_act else ""
            parts.append(
                f'<a class="sidebar-nav-item{" active" if is_act else ""}" href="{href}" '
                f'data-tooltip="{t["title"]}" style="--item-accent-color:{t["accent"]};"{aria_cur}>'
                f'<span class="item-icon-box" aria-hidden="true">'
                f'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
                f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{t["svg"]}</svg></span>'
                f'<span class="item-body"><span class="item-title">{t["title"]}</span>'
                f'<span class="item-meta">{t["sub"]}</span></span></a>'
            )
    return "\n        ".join(parts)


def build_common_js(tab: Dict) -> str:
    """Emit self-contained shared canvas/theme/chrome runtime directly INSIDE each standalone tab."""
    glossary_html = "".join(
        f"<dt>{k}</dt><dd>{v}</dd>" for k, v in tab["glossary"]
    )
    return rf"""
      // ---- Standalone Runtime (zero cross-tab JS dependencies) ----
      const STORE = window.__SIMSIM_DATA || {{}};
      const OV = STORE.overlays;
      const PI_GAPS = STORE.pi_gaps || [];
      const TAB_ID = {json.dumps(tab["id"])};
      const AB_DEFAULT = {json.dumps(tab.get("ab_default", "map"))};
      const REDUCED_MOTION = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      const EARTH_RADIUS_NM = 3440.065;

      function readPref(k, d) {{ try {{ const v = localStorage.getItem('simsim_' + k); return v === null ? d : v; }} catch {{ return d; }} }}
      function writePref(k, v) {{ try {{ localStorage.setItem('simsim_' + k, String(v)); }} catch {{}} }}
      function esc(s) {{ return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }}
      function lonToX(lon) {{ return (lon + 180) / 360; }}
      function latToY(lat) {{
        const s = Math.max(-0.9999, Math.min(0.9999, Math.sin(lat * Math.PI / 180)));
        return 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI);
      }}
      function xToLon(x) {{ return x * 360 - 180; }}
      function yToLat(y) {{ const n = Math.PI - 2 * Math.PI * y; return 180 / Math.PI * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n))); }}
      function haversineNm(a, b, c, d) {{
        const p1 = a * Math.PI / 180, p2 = c * Math.PI / 180;
        const h = Math.sin((p2 - p1) / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(((d - b) * Math.PI / 180) / 2) ** 2;
        return 2 * EARTH_RADIUS_NM * Math.asin(Math.min(1, Math.sqrt(Math.max(0, h))));
      }}
      function haversineKm(a, b, c, d) {{ return haversineNm(a, b, c, d) * 1.852; }}
      function forwardBearingDeg(a, b, c, d) {{
        const p1 = a * Math.PI / 180, p2 = c * Math.PI / 180, dl = (d - b) * Math.PI / 180;
        return (Math.atan2(Math.sin(dl) * Math.cos(p2), Math.cos(p1) * Math.sin(p2) - Math.sin(p1) * Math.cos(p2) * Math.cos(dl)) * 180 / Math.PI + 360) % 360;
      }}
      function circDiff(a, b) {{ return ((a - b + 180) % 360 + 360) % 360 - 180; }}
      function bearingBin8(deg) {{ const n = Number(deg); return Number.isFinite(n) ? Math.floor(((((n % 360) + 360) % 360) + 22.5) / 45) % 8 : 0; }}
      const BIN_NAMES_8 = ['N','NE','E','SE','S','SW','W','NW'];
      function destPoint(lat, lon, brDeg, distNm) {{
        const ang = distNm / EARTH_RADIUS_NM, br = brDeg * Math.PI / 180;
        const l1 = lat * Math.PI / 180, o1 = lon * Math.PI / 180;
        const sl2 = Math.max(-1, Math.min(1, Math.sin(l1) * Math.cos(ang) + Math.cos(l1) * Math.sin(ang) * Math.cos(br)));
        const l2 = Math.asin(sl2);
        return [l2 * 180 / Math.PI, (o1 + Math.atan2(Math.sin(br) * Math.sin(ang) * Math.cos(l1), Math.cos(ang) - Math.sin(l1) * Math.sin(l2))) * 180 / Math.PI];
      }}
      function syncRange(inp) {{
        if (!inp) return;
        inp.style.setProperty('--attr-min', inp.min || '0');
        inp.style.setProperty('--attr-max', inp.max || '100');
        inp.style.setProperty('--control-value', inp.value);
      }}
      function downloadCsv(filename, headers, rows) {{
        const escCell = v => {{
          const s = String(v ?? '');
          return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
        }};
        const csv = [headers.map(escCell).join(','), ...rows.map(r => r.map(escCell).join(','))].join('\n');
        const blob = new Blob([csv], {{ type: 'text/csv;charset=utf-8;' }});
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob); a.download = filename; a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 1200);
        announce('Exported ' + rows.length + ' rows to ' + filename);
        toast('Exported ' + rows.length + ' rows to CSV');
      }}

      // Sutherland-Hodgman clipper for minimal scoped historical coastlines & bathymetry
      function clipEdge(ring, inside, ix) {{
        if (!ring.length) return [];
        const out = []; let prev = ring[ring.length - 1], pIn = inside(prev);
        for (let i = 0; i < ring.length; i++) {{
          const curr = ring[i], cIn = inside(curr);
          if (cIn) {{ if (!pIn) out.push(ix(prev, curr)); out.push(curr); }}
          else if (pIn) out.push(ix(prev, curr));
          prev = curr; pIn = cIn;
        }}
        return out;
      }}
      function clipRingToBbox(ring, bb) {{
        const ixLat = (a, b, lat) => [lat, a[1] + ((lat - a[0]) / ((b[0] - a[0]) || 1e-12)) * (b[1] - a[1])];
        const ixLon = (a, b, lon) => [a[0] + ((lon - a[1]) / ((b[1] - a[1]) || 1e-12)) * (b[0] - a[0]), lon];
        let pts = clipEdge(ring, p => p[1] >= bb.minLon, (a, b) => ixLon(a, b, bb.minLon));
        pts = clipEdge(pts, p => p[1] <= bb.maxLon, (a, b) => ixLon(a, b, bb.maxLon));
        pts = clipEdge(pts, p => p[0] >= bb.minLat, (a, b) => ixLat(a, b, bb.minLat));
        pts = clipEdge(pts, p => p[0] <= bb.maxLat, (a, b) => ixLat(a, b, bb.maxLat));
        return pts.length >= 3 ? pts : null;
      }}

      function toMercBoxed(r) {{
        // Float64Array preserves sub-pixel precision up to H3 Res-12 super-zoom (camScale = 300M)
        const a = new Float64Array(r.length * 2);
        let mnX = Infinity, mnY = Infinity, mxX = -Infinity, mxY = -Infinity;
        for (let i = 0; i < r.length; i++) {{
          const x = lonToX(r[i][1]), y = latToY(r[i][0]);
          a[i * 2] = x; a[i * 2 + 1] = y;
          if (x < mnX) mnX = x; if (x > mxX) mxX = x;
          if (y < mnY) mnY = y; if (y > mxY) mxY = y;
        }}
        return {{ xy: a, minX: mnX, minY: mnY, maxX: mxX, maxY: mxY }};
      }}
      function buildClipFreeCoastSegs(rings, bb) {{
        if (!bb || bb.length !== 4) return rings.map(toMercBoxed);
        const [minLon, minLat, maxLon, maxLat] = bb;
        const EPS = 0.009;
        const onSameWall = (a, b) =>
          (Math.abs(a[1] - minLon) < EPS && Math.abs(b[1] - minLon) < EPS) ||
          (Math.abs(a[1] - maxLon) < EPS && Math.abs(b[1] - maxLon) < EPS) ||
          (Math.abs(a[0] - minLat) < EPS && Math.abs(b[0] - minLat) < EPS) ||
          (Math.abs(a[0] - maxLat) < EPS && Math.abs(b[0] - maxLat) < EPS);
        const segs = [];
        for (const r of rings) {{
          if (r.length < 2) continue;
          let cur = [];
          for (let i = 0; i < r.length; i++) {{
            const a = r[i], b = r[(i + 1) % r.length];
            if (onSameWall(a, b)) {{
              if (cur.length >= 2) {{ segs.push(toMercBoxed(cur)); }}
              cur = [];
            }} else {{
              if (!cur.length) cur.push(a);
              cur.push(b);
            }}
          }}
          if (cur.length >= 2) segs.push(toMercBoxed(cur));
        }}
        return segs;
      }}

      // Global chrome state persisted via localStorage across standalone tabs
      const core = {{
        theme: readPref('theme', 'dark'),
        viewMode: (function() {{
          const q = new URLSearchParams(location.search);
          const v = (q.get('variant') || q.get('view') || '').toLowerCase();
          if (v === 'a' || v === 'map') return 'map';
          if (v === 'b' || v === 'nomap' || v === 'chord') return 'nomap';
          const saved = readPref('ab_' + TAB_ID, AB_DEFAULT);
          return (saved === 'map' || saved === 'nomap') ? saved : AB_DEFAULT;
        }})(),
        railCollapsed: readPref('rail', '0') === '1',
        showBathy: readPref('bathy', '0') === '1',
        showLanes: readPref('lanes', '0') === '1',
        showPorts: readPref('ports', '1') === '1',
        showTrails: readPref('trails', '1') === '1',
        showH3Grid: readPref('h3grid', '0') === '1',
        drawerOpen: true,
        camX: 0, camY: 0, camScale: 10000, animId: 0,
        dragging: false, customDrag: false, dragMoved: false, dragX: 0, dragY: 0,
        minScale: 260, maxScale: 300000000,
      }};

      const canvas = document.getElementById('mapCanvas');
      const ctx = canvas.getContext('2d');
      const stage = document.getElementById('mapStage');
      const drawerEl = document.getElementById('inspectorDrawer');
      const tooltipEl = document.getElementById('hexTooltip');
      const toastEl = document.getElementById('mapToast');
      const legendEl = document.getElementById('legendPill');
      const srEl = document.getElementById('srStatus');
      let viewW = 900, viewH = 600, dpr = 1;

      function drawerOcc() {{
        if (!core.drawerOpen || !drawerEl) return 0;
        return Math.min(viewW * 0.48, drawerEl.offsetWidth + 24);
      }}
      function syncDrawerOcc() {{
        document.documentElement.style.setProperty('--drawer-occ', drawerOcc() + 'px');
      }}
      function cssVar(n) {{ return getComputedStyle(document.body).getPropertyValue(n).trim(); }}
      function projX(ux) {{ return (ux - core.camX) * core.camScale + viewW * 0.5; }}
      function projY(uy) {{ return (uy - core.camY) * core.camScale + viewH * 0.5; }}
      function screenToLatLon(sx, sy) {{ return [yToLat((sy - viewH * 0.5) / core.camScale + core.camY), xToLon((sx - viewW * 0.5) / core.camScale + core.camX)]; }}
      function announce(msg) {{ if (srEl) srEl.textContent = msg; }}
      let toastTimer = 0;
      function toast(msg) {{
        toastEl.textContent = msg; toastEl.classList.add('show');
        clearTimeout(toastTimer); toastTimer = setTimeout(() => toastEl.classList.remove('show'), 2400);
      }}

      // Drawer-aware camera math: ALWAYS centers targets in unobstructed map viewport!
      function bottomOcc() {{
        if (TAB_ID === 'radar') {{
          const pb = document.querySelector('.playback-bar');
          return pb ? Math.max(68, pb.offsetHeight + 20) : 68;
        }}
        if (TAB_ID === 'voyage') {{
          const p = document.getElementById('voyStreamPanel');
          return p ? Math.max(48, p.offsetHeight + 16) : 28;
        }}
        return 28;
      }}
      function syncBottomBarOffsets() {{
        if (TAB_ID === 'radar') {{
          const pb = document.querySelector('.playback-bar');
          if (pb) {{
            const h = pb.offsetHeight + 20;
            document.documentElement.style.setProperty('--pb-occ', h + 'px');
            if (drawerEl) drawerEl.style.bottom = h + 'px';
            if (legendEl) legendEl.style.bottom = (h + 4) + 'px';
          }}
        }}
        if (TAB_ID === 'voyage') {{
          const p = document.getElementById('voyStreamPanel');
          if (p) {{
            const h = p.offsetHeight + 20;
            document.documentElement.style.setProperty('--voy-stream-h', h + 'px');
            if (legendEl) legendEl.style.bottom = h + 'px';
          }}
        }}
      }}
      function setViewMode(mode, persist = true) {{
        core.viewMode = mode === 'nomap' ? 'nomap' : 'map';
        if (persist) writePref('ab_' + TAB_ID, core.viewMode);
        tooltipEl.style.display = 'none';
        applyChrome();
        if (typeof updateLegend === 'function') updateLegend();
        if (core.viewMode === 'nomap') {{
          if (typeof renderNoMap === 'function') renderNoMap();
        }} else {{
          resize(false);
        }}
      }}
      function cameraForBounds(minLat, maxLat, minLon, maxLon, pad = 0.10) {{
        const x0 = lonToX(minLon), x1 = lonToX(maxLon), y0 = latToY(maxLat), y1 = latToY(minLat);
        const occ = drawerOcc(), bOcc = bottomOcc();
        const effW = Math.max(260, viewW - occ);
        const effH = Math.max(180, viewH - bOcc);
        const scale = Math.max(core.minScale, Math.min(core.maxScale, Math.min((effW * (1 - pad * 2)) / Math.max(1e-6, x1 - x0), (effH * (1 - pad * 2)) / Math.max(1e-6, y1 - y0))));
        const cxOffsetPx = occ * 0.5;
        const cyOffsetPx = bOcc > 30 ? (bOcc - 12) * 0.5 : 0;
        return {{ x: (x0 + x1) * 0.5 + cxOffsetPx / scale, y: (y0 + y1) * 0.5 + cyOffsetPx / scale, scale }};
      }}
      function cameraForPoint(lat, lon, targetScale) {{
        const occ = drawerOcc(), bOcc = bottomOcc();
        const s = Math.max(core.minScale, Math.min(core.maxScale, targetScale));
        return {{ x: lonToX(lon) + (occ * 0.5) / s, y: latToY(lat) + (bOcc > 30 ? (bOcc - 12) * 0.5 : 0) / s, scale: s }};
      }}
      function animateTo(tx, ty, ts, instant = false) {{
        if (core.animId) cancelAnimationFrame(core.animId);
        if (instant || REDUCED_MOTION) {{ core.camX = tx; core.camY = ty; core.camScale = ts; renderAll(); return; }}
        const sx = core.camX, sy = core.camY, ss = core.camScale, t0 = performance.now();
        function tick(now) {{
          const u = Math.min(1, (now - t0) / 360), e = 1 - Math.pow(1 - u, 3);
          core.camX = sx + (tx - sx) * e; core.camY = sy + (ty - sy) * e; core.camScale = ss + (ts - ss) * e;
          renderAll(); if (u < 1) core.animId = requestAnimationFrame(tick); else core.animId = 0;
        }}
        core.animId = requestAnimationFrame(tick);
      }}

      // SVG Icon helpers (zero raw Unicode arrows/symbols!)
      const SVG_CLOSE = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M18 6L6 18M6 6l12 12"/></svg>';
      const SVG_CHEV = '<span class="chev-ico" aria-hidden="true"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></span>';
      const SVG_BACK = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M19 12H5M11 18l-6-6 6-6"/></svg>';

      // Lightweight screen-space label collision guard with surface-colored halo for AA+ legibility
      function createLabelPlacer() {{
        const boxes = [];
        const halo = cssVar('--map-halo');
        return function placeLabel(text, x, y, color, font, align = 'left') {{
          ctx.font = font;
          const w = ctx.measureText(text).width + 6, h = 15;
          const left = align === 'center' ? x - w * 0.5 : x;
          const top = y - 12;
          if (left < 6 || left + w > viewW - drawerOcc() - 6 || top < 6 || top + h > viewH - bottomOcc() - 4) return false;
          for (let i = 0; i < boxes.length; i++) {{
            const b = boxes[i];
            if (!(left + w < b[0] || left > b[2] || top + h < b[1] || top > b[3])) return false;
          }}
          boxes.push([left, top, left + w, top + h]);
          ctx.textAlign = align;
          ctx.lineJoin = 'round';
          ctx.lineWidth = 3.2;
          ctx.strokeStyle = halo;
          ctx.strokeText(text, x, y);
          ctx.fillStyle = color;
          ctx.fillText(text, x, y);
          ctx.textAlign = 'left';
          return true;
        }};
      }}

      // Pre-projected base geography with Mercator bboxes for O(1) viewport frustum culling
      const globalLandXY = (OV && OV.global_land ? OV.global_land : []).map(toMercBoxed);
      const landXY = (OV && OV.land_rings ? OV.land_rings : []).map(toMercBoxed);
      const landCoastSegs = OV && OV.land_rings ? buildClipFreeCoastSegs(OV.land_rings, OV.land_bbox) : [];
      const coreLandXY = (OV && OV.core_land_rings ? OV.core_land_rings : []).map(toMercBoxed);
      const coreCoastSegs = OV && OV.core_land_rings ? buildClipFreeCoastSegs(OV.core_land_rings, OV.core_bbox) : [];
      const bathy200XY = (OV && OV.bathy_200 ? OV.bathy_200 : []).map(toMercBoxed);
      const bathy1kXY = (OV && OV.bathy_1000 ? OV.bathy_1000 : []).map(toMercBoxed);
      const bathy2kXY = (OV && OV.bathy_2000 ? OV.bathy_2000 : []).map(toMercBoxed);
      const lanesXY = (OV && OV.lanes ? OV.lanes : []).map(toMercBoxed);
      const refPorts = (OV && OV.ports) || [];
      window.__simsimPerf = {{ drawBaseMs: 0, lastRenderMs: 0, drawnRings: 0, culledRings: 0, totalVerts: 0, camScale: 0, frames: 0, hist: [], baseHist: [] }};
      function _pct(arr, p) {{
        if (!arr.length) return 0;
        const s = arr.slice().sort((a, b) => a - b);
        return s[Math.min(s.length - 1, Math.floor(p * (s.length - 1)))];
      }}
      function finishRenderPerf(t0) {{
        const ms = +(performance.now() - t0).toFixed(2);
        const pf = window.__simsimPerf;
        pf.lastRenderMs = ms;
        pf.hist.push(ms); if (pf.hist.length > 40) pf.hist.shift();
        const p50 = _pct(pf.hist, 0.5), p95 = _pct(pf.hist, 0.95), mx = Math.max(...pf.hist);
        const bp50 = _pct(pf.baseHist, 0.5), bp95 = _pct(pf.baseHist, 0.95);
        const fpsEst = p95 > 0 ? Math.min(240, Math.round(1000 / Math.max(0.5, p95))) : 240;
        canvas.setAttribute('data-perf', JSON.stringify({{
          f: pf.frames, n: pf.hist.length, scale: pf.camScale,
          b50: bp50, b95: bp95, r50: p50, r95: p95, rmax: mx,
          drawn: pf.drawnRings, culled: pf.culledRings, verts: pf.totalVerts, fps: fpsEst
        }}));
      }}

      function setBrandAsOf(iso) {{
        const el = document.getElementById('brandSub');
        if (el && iso) el.textContent = 'As of ' + String(iso).slice(0, 16).replace('T', ' ') + 'Z';
      }}
      function syncPressed(sel, fn) {{
        document.querySelectorAll(sel).forEach((b, i) => {{
          const on = !!fn(b, i);
          b.classList.toggle('active', on);
          b.setAttribute('aria-pressed', String(on));
        }});
      }}

      function drawBaseMap(opts = {{}}) {{
        const t0 = performance.now();
        const sea = cssVar('--map-sea'), land = cssVar('--map-land'), coast = cssVar('--map-coast');
        const grid = cssVar('--map-grid'), tick = cssVar('--map-tick');
        const isDay = core.theme === 'chart';

        // Viewport Mercator bounds with generous margin for O(1) frustum culling
        const halfW = (viewW * 0.52) / core.camScale;
        const halfH = (viewH * 0.52) / core.camScale;
        const vMinX = core.camX - halfW, vMaxX = core.camX + halfW;
        const vMinY = core.camY - halfH, vMaxY = core.camY + halfH;
        const inView = o => !(o.maxX < vMinX || o.minX > vMaxX || o.maxY < vMinY || o.minY > vMaxY);
        let drawnRings = 0, culledRings = 0, drawnVerts = 0;

        ctx.fillStyle = sea; ctx.fillRect(0, 0, viewW, viewH);

        // 1. Global bathymetry tiers (O(1) frustum culled)
        if (core.showBathy) {{
          const tiers = [
            [bathy200XY, isDay ? 'rgba(14,116,144,0.12)' : 'rgba(56,189,248,0.09)'],
            [bathy1kXY, isDay ? 'rgba(3,105,161,0.17)' : 'rgba(37,99,235,0.13)'],
            [bathy2kXY, isDay ? 'rgba(12,74,110,0.24)' : 'rgba(30,58,138,0.20)'],
          ];
          for (const [arr, fill] of tiers) {{
            ctx.fillStyle = fill; ctx.beginPath();
            for (const o of arr) {{
              if (o.xy.length < 6) continue;
              if (!inView(o)) {{ culledRings++; continue; }}
              drawnRings++; drawnVerts += o.xy.length >> 1;
              const a = o.xy;
              ctx.moveTo(projX(a[0]), projY(a[1]));
              for (let k = 2; k < a.length; k += 2) ctx.lineTo(projX(a[k]), projY(a[k + 1]));
              ctx.closePath();
            }}
            ctx.fill();
          }}
        }}

        // 2. Adaptive degree graticule down to sub-arcsecond super-zoom (labels avoid chrome)
        const gStep = core.camScale < 1200 ? 30 : (core.camScale < 4000 ? 10 : (core.camScale < 9500 ? 5 : (core.camScale < 35000 ? 1 : (core.camScale < 140000 ? 0.5 : (core.camScale < 600000 ? 0.1 : (core.camScale < 2400000 ? 0.02 : (core.camScale < 10000000 ? 0.005 : (core.camScale < 40000000 ? 0.001 : 0.0002))))))));
        const gDec = gStep < 0.002 ? 4 : (gStep < 0.02 ? 3 : (gStep < 0.2 ? 2 : (gStep < 1 ? 1 : 0)));
        ctx.strokeStyle = grid; ctx.lineWidth = 1;
        ctx.font = '600 12px ui-monospace, Consolas, monospace'; ctx.fillStyle = tick;
        const minLon = Math.max(-180, Math.floor(xToLon(core.camX - viewW * 0.5 / core.camScale) / gStep) * gStep);
        const maxLon = Math.min(180, Math.ceil(xToLon(core.camX + viewW * 0.5 / core.camScale) / gStep) * gStep);
        const minLat = Math.max(-80, Math.floor(yToLat(core.camY + viewH * 0.5 / core.camScale) / gStep) * gStep);
        const maxLat = Math.min(80, Math.ceil(yToLat(core.camY - viewH * 0.5 / core.camScale) / gStep) * gStep);
        const bOcc = bottomOcc();
        const lonTickY = TAB_ID === 'radar' ? viewH - 64 : (TAB_ID === 'voyage' ? viewH - bOcc - 6 : viewH - 6);
        for (let lon = minLon; lon <= maxLon + 1e-9; lon += gStep) {{
          const sx = projX(lonToX(lon));
          if (sx > 48 && sx < viewW - drawerOcc() - 40) {{
            ctx.beginPath(); ctx.moveTo(sx, 0); ctx.lineTo(sx, viewH); ctx.stroke();
            if (TAB_ID !== 'radar') {{
              const absL = Math.abs(lon) < 1e-9 ? 0 : Math.abs(lon);
              const lbl = absL === 0 ? '0°' : (lon > 0 ? absL.toFixed(gDec) + '°E' : absL.toFixed(gDec) + '°W');
              ctx.fillText(lbl, sx + 4, lonTickY);
            }}
          }}
        }}
        for (let lat = minLat; lat <= maxLat + 1e-9; lat += gStep) {{
          const sy = projY(latToY(lat));
          if (sy > 24 && sy < viewH - bOcc - 16) {{
            ctx.beginPath(); ctx.moveTo(0, sy); ctx.lineTo(viewW, sy); ctx.stroke();
            const absL = Math.abs(lat) < 1e-9 ? 0 : Math.abs(lat);
            const lbl = absL === 0 ? '0°' : (lat > 0 ? absL.toFixed(gDec) + '°N' : absL.toFixed(gDec) + '°S');
            ctx.fillText(lbl, 10, sy - 4);
          }}
        }}

        // 3. Strict Non-Overlapping 3-Tier Multi-Resolution Landmass — ZERO overlap, ZERO box seams!
        //    Tier 1: Global NE 10m (tol 0.06°) | Tier 2: Wide EA GSHHG-h (0.005°) | Tier 3: Core Corridor GSHHG-f (0.0006°)
        //    Strictly ONE resolution ever renders at any pixel; bbox walls never stroked.
        ctx.fillStyle = land; ctx.strokeStyle = coast; ctx.lineWidth = isDay ? 1.15 : 0.9;
        const drawFilledRings = (arr, countPerf) => {{
          ctx.beginPath();
          for (const o of arr) {{
            if (o.xy.length < 6) continue;
            if (!inView(o)) {{ if (countPerf) culledRings++; continue; }}
            if (countPerf) {{ drawnRings++; drawnVerts += o.xy.length >> 1; }}
            const a = o.xy;
            ctx.moveTo(projX(a[0]), projY(a[1]));
            for (let k = 2; k < a.length; k += 2) ctx.lineTo(projX(a[k]), projY(a[k + 1]));
            ctx.closePath();
          }}
          ctx.fill();
        }};
        const strokeClosedRings = (arr) => {{
          ctx.beginPath();
          for (const o of arr) {{
            if (o.xy.length < 6) continue;
            if (!inView(o)) continue;
            const a = o.xy;
            ctx.moveTo(projX(a[0]), projY(a[1]));
            for (let k = 2; k < a.length; k += 2) ctx.lineTo(projX(a[k]), projY(a[k + 1]));
            ctx.closePath();
          }}
          ctx.stroke();
        }};
        const strokeCoastSegs = (arr, countPerf) => {{
          ctx.beginPath();
          for (const o of arr) {{
            if (o.xy.length < 4) continue;
            if (!inView(o)) {{ if (countPerf) culledRings++; continue; }}
            const a = o.xy;
            ctx.moveTo(projX(a[0]), projY(a[1]));
            for (let k = 2; k < a.length; k += 2) ctx.lineTo(projX(a[k]), projY(a[k + 1]));
          }}
          ctx.stroke();
        }};
        const bbRect = (b) => {{
          const x0 = Math.round(projX(lonToX(b[0]))), x1 = Math.round(projX(lonToX(b[2])));
          const y0 = Math.round(projY(latToY(b[3]))), y1 = Math.round(projY(latToY(b[1])));
          return [x0, y0, x1 - x0, y1 - y0];
        }};

        const bb = OV && OV.land_bbox && OV.land_bbox.length === 4 ? OV.land_bbox : null;
        const cb = OV && OV.core_bbox && OV.core_bbox.length === 4 ? OV.core_bbox : null;
        const hasHiRes = core.camScale >= 3200 && landXY.length && bb !== null;
        const hasCore = hasHiRes && core.camScale >= 22000 && coreLandXY.length && cb !== null;

        if (hasHiRes) {{
          const [bx0, by0, bw, bh] = bbRect(bb);
          // Tier 1 strictly OUTSIDE wide EA land_bbox (1px fill overlap under Tier 2 kills AA seam)
          if (globalLandXY.length) {{
            ctx.save();
            ctx.beginPath();
            ctx.rect(0, 0, viewW, viewH);
            ctx.rect(bx0 + 1, by0 + 1, Math.max(0, bw - 2), Math.max(0, bh - 2));
            ctx.clip('evenodd');
            drawFilledRings(globalLandXY, true);
            ctx.restore();
            ctx.save();
            ctx.beginPath();
            ctx.rect(0, 0, viewW, viewH);
            ctx.rect(bx0, by0, bw, bh);
            ctx.clip('evenodd');
            strokeClosedRings(globalLandXY);
            ctx.restore();
          }}

          if (hasCore) {{
            const [cx0, cy0, cw, ch] = bbRect(cb);
            // Tier 2 strictly INSIDE wide EA land_bbox AND OUTSIDE core_bbox (1px fill overlap under Tier 3)
            ctx.save();
            ctx.beginPath();
            ctx.rect(bx0 - 1, by0 - 1, bw + 2, bh + 2);
            ctx.clip();
            ctx.beginPath();
            ctx.rect(bx0 - 1, by0 - 1, bw + 2, bh + 2);
            ctx.rect(cx0 + 1, cy0 + 1, Math.max(0, cw - 2), Math.max(0, ch - 2));
            ctx.clip('evenodd');
            drawFilledRings(landXY, true);
            ctx.restore();

            ctx.save();
            ctx.beginPath();
            ctx.rect(bx0 - 1, by0 - 1, bw + 2, bh + 2);
            ctx.clip();
            ctx.beginPath();
            ctx.rect(bx0 - 1, by0 - 1, bw + 2, bh + 2);
            ctx.rect(cx0, cy0, cw, ch);
            ctx.clip('evenodd');
            strokeCoastSegs(landCoastSegs, true);
            ctx.restore();

            // Tier 3 Full-Res GSHHG-f strictly INSIDE core_bbox (ZERO bbox border stroke!)
            ctx.save();
            ctx.beginPath();
            ctx.rect(cx0 - 1, cy0 - 1, cw + 2, ch + 2);
            ctx.clip();
            drawFilledRings(coreLandXY, true);
            strokeCoastSegs(coreCoastSegs, true);
            ctx.restore();
          }} else {{
            // Tier 2 covers entire wide EA land_bbox cleanly (ZERO bbox border stroke!)
            ctx.save();
            ctx.beginPath();
            ctx.rect(bx0 - 1, by0 - 1, bw + 2, bh + 2);
            ctx.clip();
            drawFilledRings(landXY, true);
            strokeCoastSegs(landCoastSegs, true);
            ctx.restore();
          }}
        }} else if (globalLandXY.length) {{
          drawFilledRings(globalLandXY, true);
          strokeClosedRings(globalLandXY);
        }}

        // 3b. Adaptive Geodesic H3 Hex Grid (toggleable OR auto-active on super-zoom up to Res 12 ~9.4m edge)
        if (core.showH3Grid || core.camScale >= 1200000) {{
          const cLat = Math.max(-80, Math.min(80, yToLat(core.camY)));
          const cosL = Math.max(0.15, Math.cos(cLat * Math.PI / 180));
          const mPerWorld = 40075016.686 * cosL;
          const h3Specs = [
            [3, 59810], [4, 22606], [5, 8544], [6, 3229], [7, 1220],
            [8, 461.35], [9, 174.38], [10, 65.91], [11, 24.91], [12, 9.415],
          ];
          let chosen = h3Specs[h3Specs.length - 1];
          for (const sp of h3Specs) {{
            const pxE = (sp[1] / mPerWorld) * core.camScale;
            chosen = sp;
            if (pxE >= 18 && pxE <= 95) break;
          }}
          const resNum = chosen[0], edgeM = chosen[1];
          const pxR = (edgeM / mPerWorld) * core.camScale;
          if (pxR >= 6) {{
            const uxR = pxR / core.camScale;
            const colStep = uxR * 1.5;
            const rowStep = uxR * Math.sqrt(3);
            const effMinX = core.camX - (viewW * 0.52) / core.camScale;
            const effMaxX = core.camX + (viewW * 0.52) / core.camScale;
            const effMinY = core.camY - (viewH * 0.52) / core.camScale;
            const effMaxY = core.camY + (viewH * 0.52) / core.camScale;
            const c0 = Math.floor(effMinX / colStep) - 1, c1 = Math.ceil(effMaxX / colStep) + 1;
            const r0 = Math.floor(effMinY / rowStep) - 1, r1 = Math.ceil(effMaxY / rowStep) + 1;
            const maxHex = 550;
            if ((c1 - c0 + 1) * (r1 - r0 + 1) <= maxHex) {{
              ctx.save();
              ctx.strokeStyle = isDay ? 'rgba(15,41,66,0.22)' : 'rgba(56,189,248,0.22)';
              ctx.lineWidth = resNum >= 11 ? 1.0 : 0.75;
              ctx.beginPath();
              for (let col = c0; col <= c1; col++) {{
                const cx = col * colStep;
                const yOff = (col & 1) ? rowStep * 0.5 : 0;
                for (let row = r0; row <= r1; row++) {{
                  const cy = row * rowStep + yOff;
                  const sx = projX(cx), sy = projY(cy);
                  if (sx < -pxR || sx > viewW - drawerOcc() + pxR || sy < -pxR || sy > viewH + pxR) continue;
                  for (let k = 0; k < 6; k++) {{
                    const ang = (Math.PI / 3) * k;
                    const vx = sx + Math.cos(ang) * pxR, vy = sy + Math.sin(ang) * pxR;
                    if (k === 0) ctx.moveTo(vx, vy); else ctx.lineTo(vx, vy);
                  }}
                  ctx.closePath();
                }}
              }}
              ctx.stroke();
              const tag = 'H3 Res ' + resNum + ' · ' + (edgeM >= 1000 ? (edgeM / 1000).toFixed(2) + ' km' : (edgeM >= 100 ? Math.round(edgeM) + ' m' : edgeM.toFixed(1) + ' m')) + ' edge';
              ctx.font = '600 11px ui-monospace, Consolas, monospace';
              const tw = ctx.measureText(tag).width + 14;
              ctx.fillStyle = isDay ? 'rgba(247,242,228,0.88)' : 'rgba(14,22,38,0.86)';
              ctx.strokeStyle = isDay ? 'rgba(15,41,66,0.25)' : 'rgba(56,189,248,0.35)';
              ctx.lineWidth = 1;
              ctx.fillRect(12, 12, tw, 22);
              ctx.strokeRect(12, 12, tw, 22);
              ctx.fillStyle = isDay ? '#0f2942' : '#7dd3fc';
              ctx.fillText(tag, 19, 27);
              ctx.restore();
            }}
          }}
        }}

        // 4. Shipping Fairways (frustum culled)
        if (core.showLanes) {{
          ctx.save();
          ctx.strokeStyle = isDay ? 'rgba(15,41,66,0.34)' : 'rgba(245,185,99,0.34)';
          ctx.lineWidth = 1.3; ctx.setLineDash([4, 4]);
          ctx.beginPath();
          for (const o of lanesXY) {{
            if (o.xy.length < 4) continue;
            if (!inView(o)) {{ culledRings++; continue; }}
            drawnRings++;
            const a = o.xy;
            ctx.moveTo(projX(a[0]), projY(a[1]));
            for (let k = 2; k < a.length; k += 2) ctx.lineTo(projX(a[k]), projY(a[k + 1]));
          }}
          ctx.stroke(); ctx.restore();
        }}

        // 5. Reference Port Dots (label collision guarded)
        if (core.showPorts && !opts.hideRefPorts) {{
          const place = opts.placeLabel || createLabelPlacer();
          for (const pt of refPorts) {{
            const sx = projX(lonToX(pt.lon)), sy = projY(latToY(pt.lat));
            if (sx < 8 || sx > viewW - drawerOcc() - 8 || sy < 8 || sy > viewH - bOcc - 8) continue;
            ctx.beginPath(); ctx.arc(sx, sy, 2.5, 0, Math.PI * 2);
            ctx.fillStyle = isDay ? 'rgba(15,41,66,0.58)' : 'rgba(203,213,225,0.58)'; ctx.fill();
            place(pt.name, sx + 6, sy + 4, isDay ? '#0f2942' : '#cbd5e1', '600 12px ui-sans-serif, system-ui, sans-serif');
          }}
        }}

        const pf = window.__simsimPerf;
        pf.drawBaseMs = +(performance.now() - t0).toFixed(2);
        pf.baseHist.push(pf.drawBaseMs); if (pf.baseHist.length > 40) pf.baseHist.shift();
        pf.drawnRings = drawnRings;
        pf.culledRings = culledRings;
        pf.totalVerts = drawnVerts;
        pf.camScale = Math.round(core.camScale);
        pf.frames++;
        canvas.setAttribute('data-perf-base', JSON.stringify({{ f: pf.frames, scale: pf.camScale, baseMs: pf.drawBaseMs, drawn: drawnRings, culled: culledRings, verts: drawnVerts }}));
      }}

      // Wire shared theme, rail, inspector, overlays, modals & keyboard shortcuts
      function applyChrome() {{
        document.body.dataset.theme = core.theme;
        document.body.classList.add('is-' + TAB_ID);
        document.body.classList.toggle('rail-collapsed', core.railCollapsed);
        document.body.classList.toggle('ab-nomap', core.viewMode === 'nomap');
        const am = document.getElementById('btnAbMap'), an = document.getElementById('btnAbNoMap');
        if (am && an) {{
          const isMap = core.viewMode !== 'nomap';
          am.classList.toggle('active', isMap); am.setAttribute('aria-selected', String(isMap));
          an.classList.toggle('active', !isMap); an.setAttribute('aria-selected', String(!isMap));
        }}
        const bt = document.getElementById('btnTheme');
        if (bt) {{ bt.textContent = core.theme === 'dark' ? 'Daylight' : 'Dark Chart'; bt.setAttribute('aria-pressed', String(core.theme === 'chart')); }}
        const rt = document.getElementById('railToggleBtn');
        if (rt) rt.setAttribute('aria-expanded', String(!core.railCollapsed));
        const bi = document.getElementById('btnInspector');
        if (bi) {{ bi.classList.toggle('active', core.drawerOpen); bi.setAttribute('aria-expanded', String(core.drawerOpen)); }}
        if (drawerEl) drawerEl.classList.toggle('hidden', !core.drawerOpen);
        const bb = document.getElementById('btnBathy'); if (bb) {{ bb.classList.toggle('active', core.showBathy); bb.setAttribute('aria-pressed', String(core.showBathy)); }}
        const bl = document.getElementById('btnLanes'); if (bl) {{ bl.classList.toggle('active', core.showLanes); bl.setAttribute('aria-pressed', String(core.showLanes)); }}
        const bp = document.getElementById('btnPorts'); if (bp) {{ bp.classList.toggle('active', core.showPorts); bp.setAttribute('aria-pressed', String(core.showPorts)); }}
        const br = document.getElementById('btnTrails'); if (br) {{ br.classList.toggle('active', core.showTrails); br.setAttribute('aria-pressed', String(core.showTrails)); }}
        const bh = document.getElementById('btnH3Grid'); if (bh) {{ bh.classList.toggle('active', core.showH3Grid); bh.setAttribute('aria-pressed', String(core.showH3Grid)); }}
        syncDrawerOcc();
        syncBottomBarOffsets();
      }}
      function initChrome() {{
        applyChrome();
        document.getElementById('railToggleBtn').addEventListener('click', () => {{
          core.railCollapsed = !core.railCollapsed; writePref('rail', core.railCollapsed ? '1' : '0');
          applyChrome();
          const sb = document.querySelector('.sidebar');
          const onEnd = () => {{ sb.removeEventListener('transitionend', onEnd); resize(false); }};
          sb.addEventListener('transitionend', onEnd);
          setTimeout(() => resize(false), 260);
        }});
        document.getElementById('btnInspector').addEventListener('click', () => {{
          core.drawerOpen = !core.drawerOpen; applyChrome();
          if (core.viewMode === 'nomap' && typeof renderNoMap === 'function') renderNoMap();
          else renderAll();
        }});
        document.getElementById('closeDrawerBtn').addEventListener('click', () => {{
          core.drawerOpen = false; applyChrome();
          if (core.viewMode === 'nomap' && typeof renderNoMap === 'function') renderNoMap();
          else renderAll();
          toast('Inspector hidden — click Inspector or press I to reopen');
        }});
        document.getElementById('btnTheme').addEventListener('click', () => {{
          core.theme = core.theme === 'dark' ? 'chart' : 'dark'; writePref('theme', core.theme);
          applyChrome(); if (typeof patchUI === 'function') patchUI(); if (typeof updateLegend === 'function') updateLegend();
          if (core.viewMode === 'nomap' && typeof renderNoMap === 'function') renderNoMap();
          else renderAll();
        }});
        const abBtns = Array.from(document.querySelectorAll('.ab-switch [data-ab]'));
        abBtns.forEach((b, idx) => {{
          b.addEventListener('click', () => setViewMode(b.dataset.ab, true));
          b.addEventListener('keydown', e => {{
            if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {{
              e.preventDefault();
              const nxt = abBtns[(idx + (e.key === 'ArrowRight' ? 1 : abBtns.length - 1)) % abBtns.length];
              nxt.focus(); setViewMode(nxt.dataset.ab, true);
            }}
          }});
        }});
        const bb = document.getElementById('btnBathy'); if (bb) bb.addEventListener('click', () => {{
          core.showBathy = !core.showBathy; writePref('bathy', core.showBathy ? '1' : '0');
          applyChrome(); if (typeof updateLegend === 'function') updateLegend(); renderAll();
        }});
        const bl = document.getElementById('btnLanes'); if (bl) bl.addEventListener('click', () => {{
          core.showLanes = !core.showLanes; writePref('lanes', core.showLanes ? '1' : '0');
          applyChrome(); renderAll();
        }});
        const bp = document.getElementById('btnPorts'); if (bp) bp.addEventListener('click', () => {{
          core.showPorts = !core.showPorts; writePref('ports', core.showPorts ? '1' : '0');
          applyChrome(); renderAll();
        }});
        const br = document.getElementById('btnTrails'); if (br) br.addEventListener('click', () => {{
          core.showTrails = !core.showTrails; writePref('trails', core.showTrails ? '1' : '0');
          applyChrome(); renderAll();
        }});
        const bh = document.getElementById('btnH3Grid'); if (bh) bh.addEventListener('click', () => {{
          core.showH3Grid = !core.showH3Grid; writePref('h3grid', core.showH3Grid ? '1' : '0');
          applyChrome(); renderAll();
        }});
        document.getElementById('btnFit').addEventListener('click', () => {{ if (typeof fitView === 'function') fitView(false); }});
        document.getElementById('btnZoomIn').addEventListener('click', () => animateTo(core.camX, core.camY, Math.min(core.maxScale, core.camScale * 1.45)));
        document.getElementById('btnZoomOut').addEventListener('click', () => animateTo(core.camX, core.camY, Math.max(core.minScale, core.camScale / 1.45)));

        // Help & Glossary modal (with backdrop click close)
        const helpDlg = document.getElementById('helpDialog');
        document.getElementById('helpGlossary').innerHTML = `{glossary_html}`;
        document.getElementById('btnHelp').addEventListener('click', () => helpDlg.showModal());
        document.getElementById('closeHelpBtn').addEventListener('click', () => helpDlg.close());
        helpDlg.addEventListener('click', e => {{ if (e.target === helpDlg) helpDlg.close(); }});

        // Expandable PI Planning modal (4 Epics -> 13 Features -> 41 Stories -> Jira CSV export!)
        const piDlg = document.getElementById('piDialog');
        const piContainer = document.getElementById('piAccordion');
        let totalFeats = 0, totalStories = 0, totalPts = 0;
        const flatCsvRows = [];
        piContainer.innerHTML = PI_GAPS.map((ep, ei) => {{
          let eStories = 0, ePts = 0;
          const featHtml = ep.features.map(ft => {{
            totalFeats++;
            const fPts = ft.stories.reduce((a, s) => a + s[3], 0);
            eStories += ft.stories.length; ePts += fPts;
            totalStories += ft.stories.length; totalPts += fPts;
            ft.stories.forEach(s => flatCsvRows.push([ep.title, ft.id, ft.title, s[0], s[1], s[2], s[3], s[4], s[5], s[6]]));
            return `<details class="pi-feat">
              <summary><span><strong>${{esc(ft.id)}}</strong> · ${{esc(ft.title)}}</span><span style="display:inline-flex;align-items:center;gap:6px;"><span class="pill ${{ft.pri==='P0'?'pill-hi':(ft.pri==='P1'?'pill-warn':'pill-info')}}">${{esc(ft.pri)}}</span><span class="pill pill-muted">${{ft.stories.length}} stories · ${{fPts}} pts</span>${{SVG_CHEV}}</span></summary>
              <div class="pi-feat-body">
                <p class="dlg-prose" style="font-size:12px;">${{esc(ft.gap)}}</p>
                <table class="pi-table">
                  <thead><tr><th>Story</th><th>Title</th><th>Track</th><th>Pts</th><th>Pri</th><th>Acceptance Criteria</th><th>Dep.</th></tr></thead>
                  <tbody>${{ft.stories.map(s => `<tr>
                    <td class="mono">${{esc(s[0])}}</td>
                    <td><strong>${{esc(s[1])}}</strong></td>
                    <td>${{esc(s[2])}}</td>
                    <td class="tabular">${{s[3]}}</td>
                    <td><span class="pill ${{s[4]==='P0'?'pill-hi':(s[4]==='P1'?'pill-warn':'pill-info')}}">${{esc(s[4])}}</span></td>
                    <td class="muted">${{esc(s[5])}}</td>
                    <td class="muted">${{esc(s[6])}}</td>
                  </tr>`).join('')}}</tbody>
                </table>
              </div>
            </details>`;
          }}).join('');
          return `<details class="pi-epic"${{ei === 0 ? ' open' : ''}}>
            <summary><span>${{esc(ep.title)}}</span><span style="display:inline-flex;align-items:center;gap:6px;"><span class="pill pill-muted">${{ep.features.length}} features · ${{eStories}} stories · ${{ePts}} pts</span>${{SVG_CHEV}}</span></summary>
            <div class="pi-epic-body">${{featHtml}}</div>
          </details>`;
        }}).join('');
        document.getElementById('piRollup').textContent = `${{PI_GAPS.length}} Epics · ${{totalFeats}} Features · ${{totalStories}} Stories · ${{totalPts}} Story Points`;
        document.getElementById('piExpandAll').addEventListener('click', () => piContainer.querySelectorAll('details').forEach(d => d.open = true));
        document.getElementById('piCollapseAll').addEventListener('click', () => piContainer.querySelectorAll('details').forEach(d => d.open = false));
        document.getElementById('piExportCsv').addEventListener('click', () => downloadCsv('pi_planning_backlog.csv', ['Epic','FeatureID','Feature','StoryID','Title','Track','Points','Priority','AcceptanceCriteria','Dependency'], flatCsvRows));
        document.getElementById('openPiBtn').addEventListener('click', () => piDlg.showModal());
        document.getElementById('closePiBtn').addEventListener('click', () => piDlg.close());
        piDlg.addEventListener('click', e => {{ if (e.target === piDlg) piDlg.close(); }});

        // Canvas pan / zoom / mouseleave (with optional custom drag hook for pin relocation)
        canvas.addEventListener('mousedown', e => {{
          const r = canvas.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top;
          if (typeof onCanvasDragStart === 'function' && onCanvasDragStart(sx, sy)) {{
            core.customDrag = true; core.dragging = false; core.dragMoved = false;
            return;
          }}
          core.dragging = true; core.dragMoved = false; core.dragX = e.clientX; core.dragY = e.clientY;
        }});
        canvas.addEventListener('mouseleave', () => {{ tooltipEl.style.display = 'none'; canvas.classList.remove('is-hovering'); if (typeof onCanvasLeave === 'function') onCanvasLeave(); }});
        window.addEventListener('mousemove', e => {{
          if (core.customDrag) {{
            const r = canvas.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top;
            if (typeof onCanvasDragMove === 'function') onCanvasDragMove(sx, sy);
            return;
          }}
          if (core.dragging) {{
            const dx = e.clientX - core.dragX, dy = e.clientY - core.dragY;
            if (Math.abs(dx) + Math.abs(dy) > 3) core.dragMoved = true;
            core.camX -= dx / core.camScale; core.camY -= dy / core.camScale;
            core.dragX = e.clientX; core.dragY = e.clientY; renderAll(); return;
          }}
          if (typeof onCanvasHover === 'function') {{
            const r = canvas.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top;
            if (sx >= 0 && sy >= 0 && sx <= viewW && sy <= viewH) onCanvasHover(sx, sy);
          }}
        }});
        window.addEventListener('mouseup', e => {{
          if (core.customDrag) {{
            core.customDrag = false;
            const r = canvas.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top;
            if (typeof onCanvasDragEnd === 'function') onCanvasDragEnd(sx, sy);
            return;
          }}
          if (!core.dragging) return; core.dragging = false;
          if (core.dragMoved) return;
          const r = canvas.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top;
          if (sx >= 0 && sy >= 0 && sx <= viewW && sy <= viewH && typeof onCanvasClick === 'function') onCanvasClick(sx, sy);
        }});
        canvas.addEventListener('wheel', e => {{
          e.preventDefault();
          const r = canvas.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top;
          const bx = (sx - viewW * 0.5) / core.camScale + core.camX, by = (sy - viewH * 0.5) / core.camScale + core.camY;
          core.camScale = Math.max(core.minScale, Math.min(core.maxScale, core.camScale * (e.deltaY < 0 ? 1.22 : 1 / 1.22)));
          core.camX = bx - (sx - viewW * 0.5) / core.camScale; core.camY = by - (sy - viewH * 0.5) / core.camScale;
          renderAll();
        }}, {{ passive: false }});

        // Keyboard Shortcuts
        window.addEventListener('keydown', e => {{
          const tag = (e.target && e.target.tagName) || '';
          const typing = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT';
          if (e.key === 'Escape') {{
            if (helpDlg.open) {{ helpDlg.close(); return; }}
            if (piDlg.open) {{ piDlg.close(); return; }}
            if (typeof onEscape === 'function') onEscape();
            return;
          }}
          if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
          if (e.key === 'f' || e.key === 'F') {{ e.preventDefault(); if (typeof fitView === 'function') fitView(false); }}
          else if (e.key === '+' || e.key === '=') animateTo(core.camX, core.camY, Math.min(core.maxScale, core.camScale * 1.4));
          else if (e.key === '-') animateTo(core.camX, core.camY, Math.max(core.minScale, core.camScale / 1.4));
          else if (e.key === '[') {{ core.railCollapsed = !core.railCollapsed; writePref('rail', core.railCollapsed ? '1' : '0'); applyChrome(); setTimeout(() => resize(false), 260); }}
          else if (e.key === 'i' || e.key === 'I') {{ core.drawerOpen = !core.drawerOpen; applyChrome(); if (core.viewMode === 'nomap' && typeof renderNoMap === 'function') renderNoMap(); else renderAll(); }}
          else if (e.key === 'v' || e.key === 'V') {{ e.preventDefault(); setViewMode(core.viewMode === 'nomap' ? 'map' : 'nomap', true); toast(core.viewMode === 'nomap' ? 'Switched to Variant B (No Map)' : 'Switched to Variant A (Map)'); }}
          else if (e.key === '?') {{ e.preventDefault(); helpDlg.showModal(); }}
          else if (e.key === '/') {{
            const s = document.querySelector('input[type="search"]');
            if (s) {{ e.preventDefault(); s.focus(); }}
          }} else if (typeof onKeyDown === 'function') onKeyDown(e);
        }});

        window.addEventListener('resize', () => resize(false));
      }}

      let lastWasNarrow = false;
      function resize(instantFit = false) {{
        dpr = Math.min(window.devicePixelRatio || 1, 2);
        const r = stage.getBoundingClientRect();
        viewW = Math.max(320, Math.floor(r.width)); viewH = Math.max(240, Math.floor(r.height));
        const isNarrow = window.innerWidth < 720;
        if (isNarrow && !lastWasNarrow) {{
          core.drawerOpen = false;
          applyChrome();
        }}
        lastWasNarrow = isNarrow;
        syncDrawerOcc();
        syncBottomBarOffsets();
        canvas.width = Math.floor(viewW * dpr); canvas.height = Math.floor(viewH * dpr);
        canvas.style.width = viewW + 'px'; canvas.style.height = viewH + 'px';
        if (core.viewMode === 'nomap') {{
          if (typeof renderNoMap === 'function') renderNoMap();
        }} else {{
          if (instantFit && typeof fitView === 'function') fitView(true);
          else renderAll();
        }}
      }}
      function showMissingDataError(label) {{
        toast('Dataset missing: ' + label + ' (keep _shared_data/ beside this tab folder)');
        document.getElementById('drawerBody').innerHTML = `<div class="empty-state"><strong>Missing dataset: ${{esc(label)}}</strong><span>Ensure <code>../_shared_data/</code> sits next to this standalone folder and reload.</span></div>`;
      }}
    """


def wrap_page(tab: Dict, toolbar_extra: str, stage_extra: str, drawer_html: str, tab_js: str, show_trails: bool = False, has_playback: bool = False, show_ports_btn: bool = True) -> str:
    scripts = "\n  ".join(f'<script src="../_shared_data/{f}"></script>' for f in tab["data_files"])
    trails_btn = '<button type="button" class="tb-btn active map-only-ctrl" id="btnTrails" aria-pressed="true">Trails</button>' if show_trails else ""
    ports_btn = '<button type="button" class="tb-btn active map-only-ctrl" id="btnPorts" aria-pressed="true" title="Toggle reference port labels">Ports</button>' if show_ports_btn else ""
    ab_b_label = tab.get("ab_b_label", "No Map")
    ab_def = tab.get("ab_default", "map")
    is_map_def = ab_def != "nomap"
    ab_switch_html = (
        f'<div class="ab-switch" role="tablist" aria-label="A/B test: map versus no-map view">'
        f'<button type="button" class="tb-btn{" active" if is_map_def else ""}" role="tab" aria-selected="{"true" if is_map_def else "false"}" aria-controls="mapCanvas" data-ab="map" id="btnAbMap">A · Map</button>'
        f'<button type="button" class="tb-btn{"" if is_map_def else " active"}" role="tab" aria-selected="{"false" if is_map_def else "true"}" aria-controls="abStage" data-ab="nomap" id="btnAbNoMap">B · {ab_b_label} (No Map)</button>'
        f'</div>'
    )
    sidebar_html = build_sidebar_html(tab["id"])
    common_js = build_common_js(tab)
    chev_svg = '<span class="chev-ico" aria-hidden="true"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></span>'
    close_svg = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M18 6L6 18M6 6l12 12"/></svg>'
    ext_svg = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 17L17 7M8 7h9v9"/></svg>'
    shortcuts = [
        ("V", "A/B Map vs No-Map"),
        ("F", "Fit chart"),
        ("+/−", "Zoom"),
        ("I", "Inspector"),
        ("[", "Compact rail"),
    ]
    if tab["id"] in ("radar", "wpi"):
        shortcuts.append(("/", "Search"))
    if tab["id"] == "radar":
        shortcuts.append(("Space", "Play / Pause"))
    if tab["id"] in ("radar", "cone", "spata", "anomalies", "wpi"):
        shortcuts.append(("Esc", "Clear / reset"))
    shortcuts.append(("?", "Guide"))
    shortcuts_html = "".join(f'<span><span class="kbd">{k}</span> {lbl}</span>' for k, lbl in shortcuts)
    body_cls = ' class="ab-nomap"' if tab.get("ab_default") == "nomap" else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="color-scheme" content="dark light" />
  <link rel="icon" type="image/png" href="../_shared_data/app_icon.png" />
  <title>{tab["title"]} — Maritime Radar</title>
  <style>{SHARED_CSS}</style>
</head>
<body data-theme="dark"{body_cls}>
  <a class="skip-link" href="#mapStage">Skip to workspace</a>
  <div class="sr-only" id="srStatus" aria-live="polite"></div>

  <div class="app-shell">
    <aside class="sidebar" aria-label="Maritime decision apps">
      <div class="side-head">
        <div class="brand-row">
          <img class="brand-logo" src="../_shared_data/app_icon.png" alt="Decision Command icon" width="34" height="34" />
          <div class="brand-wrap">
            <div class="side-title">Decision Command</div>
            <p class="side-sub" id="brandSub">Korea Strait &amp; East Asia</p>
          </div>
        </div>
        <button type="button" class="rail-toggle" id="railToggleBtn" aria-expanded="true" aria-controls="sideNav" title="Toggle compact rail ([)" aria-label="Toggle compact sidebar rail">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/></svg>
        </button>
      </div>
      <nav class="side-nav" id="sideNav" aria-label="Standalone app navigation">
        {sidebar_html}
      </nav>
      <footer class="side-foot">
        <details class="tools-disclosure">
          <summary><span>Workspace Tools</span>{chev_svg}</summary>
          <div class="tools-body">
            <button type="button" class="foot-btn" id="openPiBtn"><span>PI Planning</span><span class="pill pill-info">4 Epics</span></button>
            <a class="foot-link" href="../../route.html" target="_blank" rel="noopener"><span>Route Studio</span><span style="display:inline-flex;align-items:center;gap:4px;color:var(--text-muted);">Test {ext_svg}</span></a>
          </div>
        </details>
      </footer>
    </aside>

    <div class="main-col">
      <header class="top-toolbar" aria-label="{tab["title"]} header controls">
        <div class="tb-left">
          <h1 class="view-heading">{tab["title"]}</h1>
          <span id="backCrumbSlot"></span>
          {ab_switch_html}
          {toolbar_extra}
        </div>
        <div class="tb-right">
          <button type="button" class="tb-btn map-only-ctrl" id="btnBathy" aria-pressed="false" title="Toggle 200m / 1,000m / 2,000m depth contours">Depths</button>
          <button type="button" class="tb-btn map-only-ctrl" id="btnLanes" aria-pressed="false" title="Toggle shipping fairways">Lanes</button>
          <button type="button" class="tb-btn map-only-ctrl" id="btnH3Grid" aria-pressed="false" title="Toggle adaptive H3 hex grid overlay (auto-enables on super-zoom up to Res 12)">H3 Grid</button>
          {ports_btn}
          {trails_btn}
          <span class="tb-divider map-only-ctrl" aria-hidden="true"></span>
          <button type="button" class="tb-btn" id="btnTheme" aria-pressed="false" title="Switch Dark ECDIS / Daylight Chart">Daylight</button>
          <button type="button" class="tb-btn map-only-ctrl" id="btnFit" title="Fit view (F)">Fit</button>
          <button type="button" class="tb-btn icon-only map-only-ctrl" id="btnZoomIn" aria-label="Zoom in" title="Zoom in (+)">+</button>
          <button type="button" class="tb-btn icon-only map-only-ctrl" id="btnZoomOut" aria-label="Zoom out" title="Zoom out (-)">−</button>
          <button type="button" class="tb-btn active" id="btnInspector" aria-expanded="true" aria-controls="inspectorDrawer" title="Show or hide Inspector (I)">Inspector</button>
          <button type="button" class="tb-btn icon-only" id="btnHelp" aria-label="Guide, glossary and shortcuts" title="Guide &amp; shortcuts (?)">?</button>
        </div>
      </header>

      <main class="map-stage" id="mapStage">
        <canvas id="mapCanvas" role="tabpanel" aria-labelledby="btnAbMap" aria-label="{tab["title"]} interactive chart"></canvas>
        <section class="ab-stage{' has-playback' if has_playback else ''}" id="abStage" role="tabpanel" aria-labelledby="btnAbNoMap"></section>
        <div class="map-toast" id="mapToast" role="status" aria-live="polite"></div>
        <div class="hex-tooltip" id="hexTooltip"></div>
        <div class="legend-pill{' above-playback' if has_playback else ''}" id="legendPill"></div>
        {stage_extra}
        <aside class="context-drawer{' has-playback' if has_playback else ''}" id="inspectorDrawer" aria-label="{tab["title"]} inspector">
          <div class="drawer-head">
            <div style="min-width:0;">
              <h2 class="d-title" id="drawerTitle">{tab["title"]}</h2>
              <p class="d-sub" id="drawerSub">{tab["sub"]}</p>
            </div>
            <button type="button" class="icon-close" id="closeDrawerBtn" aria-label="Hide inspector">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M18 6L6 18M6 6l12 12"/></svg>
            </button>
          </div>
          <div class="drawer-body" id="drawerBody">{drawer_html}</div>
        </aside>
      </main>
    </div>
  </div>

  <dialog class="app-dialog" id="helpDialog" aria-labelledby="helpTitle">
    <div class="dlg-head">
      <h2 id="helpTitle">{tab["title"]} — Guide &amp; Glossary</h2>
      <button type="button" class="icon-close" id="closeHelpBtn" aria-label="Close guide">{close_svg}</button>
    </div>
    <div class="dlg-body">
      <p class="dlg-prose">{tab["decision"]}</p>
      <section class="sec">
        <h3 class="sec-title">Terms &amp; Metrics</h3>
        <dl class="glossary-list" id="helpGlossary"></dl>
      </section>
      <section class="sec">
        <h3 class="sec-title">Keyboard Shortcuts</h3>
        <div class="meta-line" style="display:flex;flex-wrap:wrap;gap:10px 16px;">{shortcuts_html}</div>
      </section>
    </div>
  </dialog>

  <dialog class="app-dialog" id="piDialog" aria-labelledby="piTitle">
    <div class="dlg-head">
      <h2 id="piTitle">PI Planning Backlog — Epics, Features &amp; Stories</h2>
      <button type="button" class="icon-close" id="closePiBtn" aria-label="Close backlog">{close_svg}</button>
    </div>
    <div class="dlg-body">
      <div class="pi-toolbar">
        <span class="meta-line" id="piRollup">4 Epics · 13 Features · 41 Stories</span>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          <button type="button" class="chip-btn" id="piExpandAll">Expand All</button>
          <button type="button" class="chip-btn" id="piCollapseAll">Collapse All</button>
          <button type="button" class="chip-btn active" id="piExportCsv">Export Jira CSV</button>
        </div>
      </div>
      <div id="piAccordion"></div>
    </div>
  </dialog>

  {scripts}
  <script>
    (() => {{
      "use strict";
      {common_js}
      {tab_js}
    }})();
  </script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# TAB 1: Live Fleet Radar
# ---------------------------------------------------------------------------
def build_tab_01() -> str:
    tb = """<span class="tb-divider" aria-hidden="true"></span>
          <input type="search" class="tb-search" id="searchInput" placeholder="Search vessel name or IMO…" aria-label="Search vessel name or IMO" />"""
    stage_extra = """<div class="playback-bar" role="group" aria-label="Fleet replay timeline">
          <button type="button" class="chip-btn" id="btnPlay" aria-pressed="false" aria-label="Play replay">Play</button>
          <button type="button" class="chip-btn" id="btnSpeed" aria-label="Cycle playback speed">4×</button>
          <select class="drawer-select" id="daySelect" style="width:auto;max-width:142px;padding:4px 8px;font-size:12px;" aria-label="Replay date range"></select>
          <span class="utc-clock" id="utcClock">--</span>
          <input type="range" id="timeSlider" min="0" max="100" step="1" value="100" aria-label="Replay timeline scrubber" style="flex:1 1 auto;" />
          <button type="button" class="chip-btn active" id="btnNow" title="Jump to current time">Now</button>
          <span class="step-note">10-min step</span>
        </div>"""
    drawer = """<section class="sec">
              <div class="metric-grid">
                <div class="metric"><div class="metric-v" id="kSog">--</div><div class="metric-l" id="kState">Calculated speed</div></div>
                <div class="metric"><div class="metric-v" id="kBrg">--</div><div class="metric-l">Calculated bearing</div></div>
                <div class="metric"><div class="metric-v" id="kLat">--</div><div class="metric-l" id="kLon">Coordinates</div></div>
                <div class="metric"><div class="metric-v" id="kMoving">--</div><div class="metric-l">Fleet underway</div></div>
              </div>
              <div class="meta-line">H3 Res-8: <span class="mono" id="kH3">--</span> · Pings: <span class="tabular" id="kPings">--</span></div>
              <div class="seg-group">
                <a class="cta-link" id="ctaGapCone" href="../02_gap_cone/index.html">Forecast Gap Cone</a>
                <a class="cta-link cta-secondary" id="ctaVoyage" href="../03_voyage_history/index.html">Voyage History</a>
              </div>
            </section>
            <section class="sec">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <h3 class="sec-title" id="rosterTitle">Fleet Roster</h3>
                <button type="button" class="chip-btn" id="btnExportCsv">CSV</button>
              </div>
              <div class="chip-row" role="group" aria-label="Fleet filters">
                <button type="button" class="chip-btn active" data-filter="all" id="fAll" aria-pressed="true">All</button>
                <button type="button" class="chip-btn" data-filter="moving" aria-pressed="false">Underway</button>
                <button type="button" class="chip-btn" data-filter="idle" aria-pressed="false">In Port</button>
                <button type="button" class="chip-btn" data-filter="type60" aria-pressed="false">Ferry (60)</button>
                <button type="button" class="chip-btn" data-filter="type40" aria-pressed="false">HSC (40)</button>
              </div>
              <div class="list-stack" id="rosterList"></div>
            </section>"""
    js = r"""
      const FLEET = STORE.fleet;
      if (!FLEET) { initChrome(); resize(true); showMissingDataError('fleet.data.js'); return; }
      setBrandAsOf(FLEET.as_of_utc);

      const H3_POOL = FLEET.h3_pool || [];
      const MAX_FRAME = Math.max(0, FLEET.replay_times.length - 1);
      const LAST24_START = Math.max(0, MAX_FRAME - Math.round((24 * 60) / (FLEET.step_min || 10)));
      const st = { frameIdx: MAX_FRAME, rangeMin: LAST24_START, rangeMax: MAX_FRAME, playing: false, rafId: 0, speed: 4, lastTs: 0, filter: 'all', q: '', selectedImo: FLEET.vessels[0]?.imo || null, hoverImo: null };
      document.getElementById('fAll').textContent = `All (${FLEET.vessels.length})`;
      const slider = document.getElementById('timeSlider');
      const daySel = document.getElementById('daySelect');
      const btnPlay = document.getElementById('btnPlay');
      const btnNow = document.getElementById('btnNow');

      // Populate multi-day selector: Last 24h, All Nd, then every date newest-first
      const optDefs = [
        { val: '24h', label: 'Last 24h' },
        { val: 'all', label: `All ${FLEET.train_days || (FLEET.day_offsets || []).length}d` },
        ...(FLEET.day_offsets || []).slice().reverse().map(d => ({ val: d.date, label: d.date })),
      ];
      daySel.innerHTML = optDefs.map(o => `<option value="${esc(o.val)}">${esc(o.label)}</option>`).join('');
      function applyRange(val) {
        if (val === '24h') { st.rangeMin = LAST24_START; st.rangeMax = MAX_FRAME; }
        else if (val === 'all') { st.rangeMin = 0; st.rangeMax = MAX_FRAME; }
        else {
          const hit = (FLEET.day_offsets || []).find(d => d.date === val);
          st.rangeMin = hit ? hit.start : 0; st.rangeMax = hit ? hit.end : MAX_FRAME;
        }
        slider.min = String(st.rangeMin); slider.max = String(st.rangeMax);
        st.frameIdx = Math.max(st.rangeMin, Math.min(st.rangeMax, val === '24h' ? MAX_FRAME : st.frameIdx));
      }
      applyRange('24h');

      function decodeH3(pos) {
        if (!pos) return '--';
        if (typeof pos[5] === 'number') return H3_POOL[pos[5]] || '--';
        return pos[5] || '--';
      }
      function stopPlayback() {
        st.playing = false;
        if (st.rafId) { cancelAnimationFrame(st.rafId); st.rafId = 0; }
        btnPlay.textContent = 'Play';
        btnPlay.classList.remove('active');
        btnPlay.setAttribute('aria-pressed', 'false');
        btnPlay.setAttribute('aria-label', 'Play replay');
      }

      function matches(v, pos) {
        if (!pos) return false;
        const q = st.q.trim().toLowerCase();
        if (q && !`${v.name} ${v.imo} ${v.type === '60' ? 'passenger ferry' : 'high-speed craft'}`.toLowerCase().includes(q)) return false;
        if (st.filter === 'moving') return pos[4] === 0;
        if (st.filter === 'idle') return pos[4] === 1;
        if (st.filter === 'type60') return v.type === '60';
        if (st.filter === 'type40') return v.type === '40';
        return true;
      }
      function typeName(t) { return t === '60' ? 'Passenger Ferry (60)' : (t === '40' ? 'High-Speed Craft (40)' : `Type ${t}`); }

      // Mount roster rows ONCE (zero innerHTML thrashing during 16x playback!)
      const rosterEl = document.getElementById('rosterList');
      const rowNodes = new Map();
      FLEET.vessels.forEach(v => {
        const b = document.createElement('button');
        b.type = 'button'; b.className = 'row-btn'; b.dataset.imo = v.imo;
        b.innerHTML = `<span class="row-main"><span class="row-name">${esc(v.name)}</span><span class="row-sub">${esc(typeName(v.type))} · ${esc(v.imo)}</span></span><span class="pill pill-warn" data-pill>--</span>`;
        b.addEventListener('click', () => {
          st.selectedImo = v.imo;
          const vi = FLEET.vessels.indexOf(v), fp = FLEET.replay_frames[st.frameIdx][vi];
          patchTelemetry();
          if (fp) { const c = cameraForPoint(fp[0], fp[1], Math.max(16000, core.camScale)); animateTo(c.x, c.y, c.scale, false); }
          else renderAll();
        });
        rosterEl.appendChild(b);
        rowNodes.set(v.imo, { btn: b, pill: b.querySelector('[data-pill]') });
      });
      const emptyEl = document.createElement('div');
      emptyEl.className = 'empty-state'; emptyEl.style.display = 'none';
      emptyEl.innerHTML = `<strong>No vessels match this filter</strong><span>Try widening your search or clearing status filters.</span><button type="button" class="chip-btn active" id="btnResetFilters">Reset filters</button>`;
      rosterEl.appendChild(emptyEl);

      function patchTelemetry() {
        const frame = FLEET.replay_frames[st.frameIdx];
        const tStr = FLEET.replay_times[st.frameIdx].replace('T', ' ').replace('Z', ' UTC');
        document.getElementById('utcClock').textContent = tStr;
        slider.value = String(st.frameIdx);
        slider.setAttribute('aria-valuetext', tStr);
        syncRange(slider);

        const movingCnt = frame.filter(p => p && p[4] === 0).length;
        document.getElementById('kMoving').textContent = `${movingCnt} / ${FLEET.vessels.length}`;

        let shown = 0;
        FLEET.vessels.forEach((v, vi) => {
          const fp = frame[vi], ok = matches(v, fp), n = rowNodes.get(v.imo);
          n.btn.style.display = ok ? 'flex' : 'none';
          n.btn.classList.toggle('active', v.imo === st.selectedImo);
          if (ok) shown++;
          if (fp && fp[4] === 0) { n.pill.textContent = `${fp[2].toFixed(1)} kt`; n.pill.className = 'pill pill-ok'; }
          else { n.pill.textContent = 'In Port'; n.pill.className = 'pill pill-warn'; }
        });
        document.getElementById('rosterTitle').textContent = `Fleet Roster (${shown} of ${FLEET.vessels.length})`;
        emptyEl.style.display = shown === 0 ? 'flex' : 'none';

        const vi = Math.max(0, FLEET.vessels.findIndex(v => v.imo === st.selectedImo));
        const v = FLEET.vessels[vi], pos = frame[vi];
        document.getElementById('drawerTitle').textContent = v.name;
        document.getElementById('drawerSub').textContent = `${v.imo} · ${typeName(v.type)} · ${v.imo_valid ? 'Valid IMO' : 'Invalid IMO'}`;
        document.getElementById('kSog').textContent = pos ? `${pos[2].toFixed(1)} kt` : '--';
        document.getElementById('kState').textContent = pos ? (pos[4] === 1 ? 'In port (idle)' : 'Underway') : 'Calculated speed';
        document.getElementById('kBrg').textContent = pos ? `${pos[3].toFixed(0)}° ${BIN_NAMES_8[bearingBin8(pos[3])]}` : '--';
        document.getElementById('kLat').textContent = pos ? `${pos[0].toFixed(4)}°N` : '--';
        document.getElementById('kLon').textContent = pos ? `${pos[1].toFixed(4)}°E` : 'Coordinates';
        document.getElementById('kH3').textContent = decodeH3(pos);
        document.getElementById('kPings').textContent = v.ping_count.toLocaleString();
        btnNow.classList.toggle('active', st.frameIdx === MAX_FRAME);
        btnNow.setAttribute('aria-pressed', String(st.frameIdx === MAX_FRAME));

        // Honest cross-tab deep links (never silently inflate 0 kt to 4 kt in URL!)
        const coneLink = document.getElementById('ctaGapCone');
        if (pos) coneLink.href = `../02_gap_cone/index.html?imo=${encodeURIComponent(v.imo)}&vtype=${encodeURIComponent(v.type)}&lat=${pos[0].toFixed(4)}&lon=${pos[1].toFixed(4)}&sog=${pos[2].toFixed(1)}&brg=${pos[3].toFixed(1)}&in_port=${pos[4] === 1 ? 1 : 0}&from=radar&vessel=${encodeURIComponent(v.name)}`;
        document.getElementById('ctaVoyage').href = `../03_voyage_history/index.html?imo=${encodeURIComponent(v.imo)}&from=radar`;
        FLEET.vessels.forEach(vv => { const nn = rowNodes.get(vv.imo); if (nn) nn.btn.setAttribute('aria-pressed', String(vv.imo === st.selectedImo)); });
        if (core.viewMode === 'nomap') renderNoMap();
      }

      // Variant B (No Map): Live Fleet Board + Synchronized Swimlane Timeline Gantt (in-place playhead updates!)
      let _ganttRangeKey = '';
      function renderNoMap() {
        const el = document.getElementById('abStage'); if (!el) return;
        const frame = FLEET.replay_frames[st.frameIdx];
        const tStr = FLEET.replay_times[st.frameIdx].replace('T', ' ').replace('Z', ' UTC');
        const visV = FLEET.vessels.map((v, vi) => ({ v, vi, p: frame[vi] })).filter(x => matches(x.v, x.p));
        const movingCnt = frame.filter(p => p && p[4] === 0).length;
        const W = 880, padL = 165, padR = 24, rowH = 34, topY = 26;
        const span = Math.max(1, st.rangeMax - st.rangeMin);
        const xOf = fi => padL + ((fi - st.rangeMin) / span) * (W - padL - padR);
        const phX = xOf(st.frameIdx);
        const key = `${st.rangeMin}|${st.rangeMax}|${st.filter}|${st.q}|${st.selectedImo}|${core.theme}|${visV.length}`;
        if (st.playing && _ganttRangeKey === key && el.querySelector('#radarPlayheadLine')) {
          const ln = el.querySelector('#radarPlayheadLine'), dot = el.querySelector('#radarPlayheadDot');
          ln.setAttribute('x1', phX.toFixed(1)); ln.setAttribute('x2', phX.toFixed(1));
          dot.setAttribute('cx', phX.toFixed(1));
          const sum = el.querySelector('#radarAbClock'); if (sum) sum.textContent = tStr;
          const cnt = el.querySelector('#radarAbCnt'); if (cnt) cnt.textContent = `${movingCnt} / ${FLEET.vessels.length} Underway`;
          return;
        }
        _ganttRangeKey = key;
        const H = Math.max(120, topY + visV.length * rowH + 22);
        const stepBin = Math.max(1, Math.floor(span / 84));
        const tStart = FLEET.replay_times[st.rangeMin].slice(5, 16).replace('T', ' ');
        const tEnd = FLEET.replay_times[st.rangeMax].slice(5, 16).replace('T', ' ');
        const ganttRows = visV.map(({ v, vi }, ri) => {
          const y = topY + ri * rowH;
          const isSel = v.imo === st.selectedImo;
          let segs = '';
          for (let fi = st.rangeMin; fi < st.rangeMax; fi += stepBin) {
            const fp = FLEET.replay_frames[fi][vi]; if (!fp) continue;
            const nx = Math.min(st.rangeMax, fi + stepBin);
            const col = fp[4] === 1 ? 'var(--idle-col)' : (v.type === '40' ? 'var(--type40)' : 'var(--type60)');
            segs += `<rect x="${xOf(fi).toFixed(1)}" y="${y + 8}" width="${Math.max(2, xOf(nx) - xOf(fi)).toFixed(1)}" height="16" rx="2" fill="${col}" opacity="${fp[4]===1?'0.45':'0.88'}"/>`;
          }
          return `<g class="ab-gantt-row" data-imo="${esc(v.imo)}" tabindex="0" role="button" aria-label="Select ${esc(v.name)}" style="cursor:pointer;">
            <rect x="0" y="${y}" width="${W}" height="${rowH}" fill="${isSel ? 'var(--brand-light)' : 'transparent'}"/>
            <text x="8" y="${y + 21}" fill="var(--text-primary)" font-size="12" font-weight="${isSel?'700':'600'}">${esc(v.name)}</text>
            ${segs}
          </g>`;
        }).join('');
        const tableRows = visV.map(({ v, p }) => {
          const sel = v.imo === st.selectedImo;
          const pct = Math.min(100, Math.round((p[2] / 36) * 100));
          const col = p[4] === 1 ? 'var(--idle-col)' : (v.type === '40' ? 'var(--type40)' : 'var(--type60)');
          const coneUrl = `../02_gap_cone/index.html?imo=${encodeURIComponent(v.imo)}&vtype=${encodeURIComponent(v.type)}&lat=${p[0].toFixed(4)}&lon=${p[1].toFixed(4)}&sog=${p[2].toFixed(1)}&brg=${p[3].toFixed(1)}&in_port=${p[4]===1?1:0}&from=radar&vessel=${encodeURIComponent(v.name)}`;
          return `<tr class="is-click${sel?' active':''}" data-imo="${esc(v.imo)}">
            <td><button type="button" class="ping-time-btn" aria-pressed="${sel}"><strong>${esc(v.name)}</strong></button><div class="muted">${esc(v.imo)}</div></td>
            <td>${v.type==='40'?'HSC (40)':'Ferry (60)'}</td>
            <td><span class="pill ${p[4]===1?'pill-warn':'pill-ok'}">${p[4]===1?'In Port':'Underway'}</span></td>
            <td style="min-width:120px;"><div style="display:flex;align-items:center;gap:8px;"><span class="mono" style="min-width:48px;">${p[2].toFixed(1)} kt</span><div class="ab-bar-track"><div class="ab-bar-fill" style="width:${pct}%;background:${col};"></div></div></div></td>
            <td class="mono">${p[3].toFixed(0)}° ${BIN_NAMES_8[bearingBin8(p[3])]}</td>
            <td class="mono">${p[0].toFixed(4)}°N, ${p[1].toFixed(4)}°E</td>
            <td class="mono">${esc(decodeH3(p))}</td>
            <td><a class="chip-btn" href="${coneUrl}">Gap Cone</a></td>
          </tr>`;
        }).join('') || `<tr><td colspan="8" style="text-align:center;padding:18px;" class="muted">No vessels match the current filter.</td></tr>`;
        el.innerHTML = `<div class="ab-subbar">
            <div class="ab-sub-left"><span class="ab-summary-txt">Fleet Status Board</span><span class="pill pill-info" id="radarAbCnt">${movingCnt} / ${FLEET.vessels.length} Underway</span><span class="muted mono" id="radarAbClock">${esc(tStr)}</span></div>
            <div class="ab-sub-right"><span class="muted" style="font-size:12px;">Click timeline to scrub · Click row to inspect</span></div>
          </div>
          <div class="ab-scroll">
            <div class="ab-surface">
              <div class="ab-sec-head"><h3 class="ab-sec-title">Activity Swimlane (${esc(tStart)}Z → ${esc(tEnd)}Z)</h3><span class="muted" style="font-size:12px;">Colored = Underway · Slate = In Port</span></div>
              <svg class="ab-svg" id="radarGanttSvg" viewBox="0 0 ${W} ${H}" role="group" aria-label="Vessel activity swimlane timeline">
                <text x="${padL}" y="15" fill="var(--text-muted)" font-size="12" font-family="ui-monospace,Consolas,monospace">${esc(tStart)}Z</text>
                <text x="${W - padR}" y="15" text-anchor="end" fill="var(--text-muted)" font-size="12" font-family="ui-monospace,Consolas,monospace">${esc(tEnd)}Z</text>
                ${ganttRows}
                <line id="radarPlayheadLine" x1="${phX.toFixed(1)}" y1="${topY - 6}" x2="${phX.toFixed(1)}" y2="${H - 12}" stroke="var(--brand-primary)" stroke-width="2.4"/>
                <circle id="radarPlayheadDot" cx="${phX.toFixed(1)}" cy="${topY - 6}" r="4" fill="var(--brand-primary)"/>
              </svg>
            </div>
            <div class="ab-table-wrap">
              <table class="ab-table">
                <thead><tr><th>Vessel</th><th>Class</th><th>State</th><th>Calculated SOG</th><th>Bearing</th><th>Coordinates</th><th>H3 Res-8</th><th>Action</th></tr></thead>
                <tbody>${tableRows}</tbody>
              </table>
            </div>
          </div>`;
        const gSvg = el.querySelector('#radarGanttSvg');
        if (gSvg) {
          gSvg.addEventListener('click', e => {
            const r = gSvg.getBoundingClientRect();
            const vx = ((e.clientX - r.left) / r.width) * W;
            if (vx >= padL && vx <= W - padR) {
              stopPlayback();
              st.frameIdx = Math.round(st.rangeMin + ((vx - padL) / (W - padL - padR)) * span);
              patchTelemetry(); return;
            }
            const rowG = e.target.closest('.ab-gantt-row');
            if (rowG) { st.selectedImo = rowG.dataset.imo; patchTelemetry(); const rn = rowNodes.get(st.selectedImo); if (rn) rn.btn.scrollIntoView({ block: 'nearest' }); }
          });
          gSvg.querySelectorAll('.ab-gantt-row').forEach(rowG => rowG.addEventListener('keydown', e => {
            if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); st.selectedImo = rowG.dataset.imo; patchTelemetry(); const rn = rowNodes.get(st.selectedImo); if (rn) rn.btn.scrollIntoView({ block: 'nearest' }); }
          }));
        }
        el.querySelectorAll('tbody tr.is-click').forEach(tr => tr.addEventListener('click', e => {
          if (e.target.closest('a')) return;
          st.selectedImo = tr.dataset.imo; patchTelemetry();
          const rn = rowNodes.get(st.selectedImo); if (rn) rn.btn.scrollIntoView({ block: 'nearest' });
        }));
      }

      function updateLegend() {
        const items = [
          `<span class="lg-item"><span class="lg-tri" style="color:var(--type60)"></span>Passenger Ferry (60)</span>`,
          `<span class="lg-item"><span class="lg-tri" style="color:var(--type40)"></span>High-Speed Craft (40)</span>`,
          `<span class="lg-item"><i class="lg-dot" style="background:var(--idle-col);border-radius:50%"></i>In Port</span>`,
        ];
        if (core.showBathy) items.push(`<span class="lg-item"><i class="lg-dot" style="background:${core.theme==='chart'?'#0369a1':'#38bdf8'}"></i>200m–2,000m</span>`);
        legendEl.innerHTML = items.join(''); legendEl.classList.remove('hidden');
      }

      function fitView(instant = false) {
        const c = cameraForBounds(33.15, 35.55, 126.2, 135.7, 0.08);
        animateTo(c.x, c.y, c.scale, instant);
      }

      function renderAll() {
        const _rt0 = performance.now();
        ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        const place = createLabelPlacer();
        drawBaseMap({ placeLabel: place });
        const frame = FLEET.replay_frames[st.frameIdx];
        const sea = cssVar('--map-sea'), ringCol = cssVar('--canvas-ring'), textPri = cssVar('--text-primary');

        if (core.showTrails) {
          const startF = Math.max(0, st.frameIdx - 24);
          FLEET.vessels.forEach((v, vi) => {
            if (!matches(v, frame[vi])) return;
            ctx.beginPath(); let ok = false;
            for (let fi = startF; fi <= st.frameIdx; fi++) {
              const p = FLEET.replay_frames[fi][vi]; if (!p) continue;
              const x = projX(lonToX(p[1])), y = projY(latToY(p[0]));
              if (!ok) { ctx.moveTo(x, y); ok = true; } else ctx.lineTo(x, y);
            }
            ctx.strokeStyle = v.imo === st.selectedImo ? cssVar('--brand-primary') : (v.type === '40' ? cssVar('--type40') : cssVar('--type60'));
            ctx.globalAlpha = v.imo === st.selectedImo ? 0.95 : 0.45;
            ctx.lineWidth = v.imo === st.selectedImo ? 2.6 : 1.5; ctx.stroke(); ctx.globalAlpha = 1;
          });
        }
        // Selected vessel label always gets first priority
        const order = FLEET.vessels.map((v, vi) => vi).sort((a, b) => (FLEET.vessels[b].imo === st.selectedImo) - (FLEET.vessels[a].imo === st.selectedImo));
        for (const vi of order) {
          const v = FLEET.vessels[vi], pos = frame[vi]; if (!matches(v, pos)) continue;
          const sx = projX(lonToX(pos[1])), sy = projY(latToY(pos[0]));
          const sel = v.imo === st.selectedImo, hov = v.imo === st.hoverImo;
          const col = pos[4] === 1 ? cssVar('--idle-col') : (v.type === '40' ? cssVar('--type40') : cssVar('--type60'));
          if (sel || hov) { ctx.beginPath(); ctx.arc(sx, sy, sel ? 14 : 11, 0, Math.PI * 2); ctx.strokeStyle = sel ? cssVar('--brand-primary') : ringCol; ctx.lineWidth = 2; ctx.stroke(); }
          if (pos[4] === 1) { ctx.beginPath(); ctx.arc(sx, sy, 6.2, 0, Math.PI * 2); ctx.fillStyle = col; ctx.strokeStyle = sea; ctx.lineWidth = 1.8; ctx.fill(); ctx.stroke(); }
          else {
            ctx.save(); ctx.translate(sx, sy); ctx.rotate(pos[3] * Math.PI / 180);
            ctx.beginPath(); ctx.moveTo(0, -10); ctx.lineTo(6.5, 8); ctx.lineTo(0, 4.5); ctx.lineTo(-6.5, 8); ctx.closePath();
            ctx.fillStyle = sel ? cssVar('--brand-primary') : col; ctx.strokeStyle = sea; ctx.lineWidth = 1.4; ctx.fill(); ctx.stroke(); ctx.restore();
          }
          place(v.name, sx + 12, sy - 6, textPri, sel ? '700 12px ui-sans-serif, system-ui, sans-serif' : '600 12px ui-sans-serif, system-ui, sans-serif');
        }
        ctx.restore();
        finishRenderPerf(_rt0);
      }

      function onCanvasHover(sx, sy) {
        const frame = FLEET.replay_frames[st.frameIdx];
        let best = null, bd = 18;
        FLEET.vessels.forEach((v, vi) => {
          const fp = frame[vi]; if (!matches(v, fp)) return;
          const d = Math.hypot(projX(lonToX(fp[1])) - sx, projY(latToY(fp[0])) - sy);
          if (d < bd) { bd = d; best = { v, fp }; }
        });
        canvas.classList.toggle('is-hovering', !!best);
        if (!best) { tooltipEl.style.display = 'none'; if (st.hoverImo) { st.hoverImo = null; renderAll(); } return; }
        tooltipEl.style.display = 'block';
        tooltipEl.style.left = Math.max(8, Math.min(viewW - drawerOcc() - 224, sx + 14)) + 'px';
        tooltipEl.style.top = Math.max(8, Math.min(viewH - 120, sy - 10)) + 'px';
        tooltipEl.innerHTML = `<div style="font-weight:700;">${esc(best.v.name)}</div><div class="muted">${esc(typeName(best.v.type))}</div><div class="mono">${best.fp[2].toFixed(1)} kt · ${best.fp[3].toFixed(0)}° ${BIN_NAMES_8[bearingBin8(best.fp[3])]}</div>`;
        if (st.hoverImo !== best.v.imo) { st.hoverImo = best.v.imo; renderAll(); }
      }
      function onCanvasClick(sx, sy) {
        const frame = FLEET.replay_frames[st.frameIdx];
        let best = null, bd = 18;
        FLEET.vessels.forEach((v, vi) => {
          const fp = frame[vi]; if (!matches(v, fp)) return;
          const d = Math.hypot(projX(lonToX(fp[1])) - sx, projY(latToY(fp[0])) - sy);
          if (d < bd) { bd = d; best = v.imo; }
        });
        if (best) { st.selectedImo = best; core.drawerOpen = true; applyChrome(); patchTelemetry(); renderAll(); }
      }
      function onCanvasLeave() { if (st.hoverImo) { st.hoverImo = null; renderAll(); } }
      function resetFilters() {
        st.q = ''; st.filter = 'all'; document.getElementById('searchInput').value = '';
        syncPressed('[data-filter]', b => b.dataset.filter === 'all');
        patchTelemetry(); renderAll();
      }
      function onEscape() { if (st.q || st.filter !== 'all') resetFilters(); }
      function onKeyDown(e) {
        const ae = (document.activeElement && document.activeElement.tagName) || '';
        if (e.key === ' ' && !['BUTTON','A','SUMMARY'].includes(ae)) { e.preventDefault(); document.getElementById('btnPlay').click(); }
      }

      function tick(ts) {
        if (!st.playing) { st.rafId = 0; return; }
        const stepMs = 420 / st.speed;
        if (!st.lastTs) st.lastTs = ts;
        if (ts - st.lastTs >= stepMs) {
          st.lastTs = ts;
          st.frameIdx = st.frameIdx >= st.rangeMax ? st.rangeMin : st.frameIdx + 1;
          patchTelemetry(); renderAll();
        }
        st.rafId = requestAnimationFrame(tick);
      }

      document.getElementById('searchInput').addEventListener('input', e => { st.q = e.target.value; patchTelemetry(); renderAll(); });
      document.querySelectorAll('[data-filter]').forEach(b => b.addEventListener('click', () => {
        st.filter = b.dataset.filter;
        syncPressed('[data-filter]', x => x === b);
        patchTelemetry(); renderAll();
      }));
      emptyEl.querySelector('#btnResetFilters').addEventListener('click', resetFilters);
      daySel.addEventListener('change', e => { stopPlayback(); applyRange(e.target.value); patchTelemetry(); renderAll(); });
      btnNow.addEventListener('click', () => { stopPlayback(); daySel.value = '24h'; applyRange('24h'); st.frameIdx = MAX_FRAME; patchTelemetry(); renderAll(); });
      slider.addEventListener('input', () => { stopPlayback(); st.frameIdx = Number(slider.value); patchTelemetry(); renderAll(); });
      btnPlay.addEventListener('click', () => {
        if (st.playing) { stopPlayback(); return; }
        st.playing = true; st.lastTs = 0;
        btnPlay.textContent = 'Pause';
        btnPlay.classList.add('active');
        btnPlay.setAttribute('aria-pressed', 'true');
        btnPlay.setAttribute('aria-label', 'Pause replay');
        st.rafId = requestAnimationFrame(tick);
      });
      document.getElementById('btnSpeed').addEventListener('click', e => {
        st.speed = st.speed === 1 ? 4 : (st.speed === 4 ? 16 : 1);
        e.target.textContent = st.speed + '×';
        e.target.setAttribute('aria-label', `Playback speed ${st.speed}× — click to cycle`);
      });
      document.getElementById('btnExportCsv').addEventListener('click', () => {
        const frame = FLEET.replay_frames[st.frameIdx];
        const rows = FLEET.vessels.map((v, vi) => {
          const p = frame[vi] || [];
          return [v.name, v.imo, v.type, p[0] ?? '', p[1] ?? '', p[2] ?? '', p[3] ?? '', p[4] === 1 ? 'In Port' : 'Underway', decodeH3(p)];
        });
        downloadCsv('fleet_snapshot_' + FLEET.replay_times[st.frameIdx].slice(0,16).replace(/[:T]/g,'-') + '.csv', ['Vessel','IMO','Type','Lat','Lon','CalcSOG_kt','CalcBearing_deg','State','H3_Res8'], rows);
      });

      initChrome(); updateLegend(); patchTelemetry(); resize(true);
    """
    return wrap_page(tab=TABS[0], toolbar_extra=tb, stage_extra=stage_extra, drawer_html=drawer, tab_js=js, show_trails=True, has_playback=True)


# ---------------------------------------------------------------------------
# TAB 2: 3-Tier Gap Cone
# ---------------------------------------------------------------------------
def build_tab_02() -> str:
    stage_extra = """<section class="free-pin-bar" id="freePinBar" aria-label="Custom water pin kinematics">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
            <strong class="mono" style="font-size:12px;" id="fpCoords">--</strong>
            <span class="pill pill-info" id="fpTierBadge">Open Water</span>
            <button type="button" class="icon-close" id="fpCloseBtn" aria-label="Return to preset scenario"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M18 6L6 18M6 6l12 12"/></svg></button>
          </div>
          <div class="compass-row" id="fpCompass">
            <button type="button" class="compass-btn" data-brg="0">N</button>
            <button type="button" class="compass-btn" data-brg="45">NE</button>
            <button type="button" class="compass-btn" data-brg="90">E</button>
            <button type="button" class="compass-btn" data-brg="135">SE</button>
            <button type="button" class="compass-btn" data-brg="180">S</button>
            <button type="button" class="compass-btn" data-brg="225">SW</button>
            <button type="button" class="compass-btn" data-brg="270">W</button>
            <button type="button" class="compass-btn" data-brg="315">NW</button>
          </div>
          <div class="slider-row"><label for="fpBrg">Bearing</label><input type="range" id="fpBrg" min="0" max="359" step="1" value="135" /><span class="slider-val" id="fpBrgVal">135°</span></div>
          <div class="slider-row"><label for="fpSog">Speed</label><input type="range" id="fpSog" min="4" max="24" step="0.5" value="14.5" /><span class="slider-val" id="fpSogVal">14.5 kt</span></div>
        </section>"""
    drawer = """<section class="sec">
              <label class="sec-title" for="coneVesselSel">Target Vessel</label>
              <select class="drawer-select" id="coneVesselSel"></select>
              <div class="meta-line muted" id="coneFreshness">--</div>
            </section>
            <section class="sec">
              <h3 class="sec-title">Probability Mix</h3>
              <div class="cred-legend"><span id="wImo"><i class="swatch" style="background:#d97706"></i>IMO 0%</span><span id="wType"><i class="swatch" style="background:#7c3aed"></i>Class 0%</span><span id="wDr"><i class="swatch" style="background:#0284c7"></i>DR 100%</span></div>
              <div class="cred-bar"><div class="cb-imo" id="barImo" style="width:0%"></div><div class="cb-type" id="barType" style="width:0%"></div><div class="cb-dr" id="barDr" style="width:100%"></div></div>
              <div class="slider-row"><label for="tSlider">Horizon</label><input type="range" id="tSlider" min="0" max="7" step="1" value="3" /><span class="slider-val" id="tVal">T+60m</span></div>
            </section>
            <section class="sec">
              <h3 class="sec-title">Active Forecast Layers</h3>
              <label class="toggle-row"><span><i class="swatch" style="background:#64748b"></i>L1 · Reachable Fan</span><span class="cnt-tag" id="cntL1">0 cells</span><input type="checkbox" id="cL1" checked /></label>
              <label class="toggle-row" id="rowL2"><span><i class="swatch" style="background:#8b5cf6"></i>L2 · Vessel Class Routes</span><span class="cnt-tag" id="cntL2">0 cells</span><input type="checkbox" id="cL2" checked /></label>
              <label class="toggle-row" id="rowL3"><span><i class="swatch" style="background:#b45309"></i>L3 · Ship Hot-Spots</span><span class="cnt-tag" id="cntL3">0 cells</span><input type="checkbox" id="cL3" checked /></label>
            </section>
            <section class="sec">
              <h3 class="sec-title">Preset Scenarios</h3>
              <div class="list-stack" id="scenarioList"></div>
              <p class="meta-line muted" style="margin:0;">Click any open water cell to drop a custom pin — blends nearby lanes within 2 hex rings.</p>
            </section>
            <details class="adv-sec">
              <summary><span>Display Window</span><span class="chev-ico" aria-hidden="true"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></span></summary>
              <div class="adv-body">
                <div class="meta-line">Cone Time Slice</div>
                <div class="seg-group" role="group" aria-label="Cone time slice">
                  <button type="button" class="seg-btn active" data-cm="active">Active Wave</button>
                  <button type="button" class="seg-btn" data-cm="cum">Cumulative 3h</button>
                </div>
              </div>
            </details>"""
    js = r"""
      const DATA = STORE.gap_cone;
      if (!DATA) { initChrome(); resize(true); showMissingDataError('gap_cone.data.js'); return; }
      setBrandAsOf(DATA.meta.as_of_utc);

      const INTERVALS = DATA.meta.intervals_min, VSCALE = DATA.meta.vertex_scale, HOP_DIST_NM = DATA.meta.hop_dist_nm;
      const VOYAGE_R6 = DATA.voyage, ELIGIBLE_R6 = DATA.meta.eligible_indices;
      const H6 = DATA.h3_6, P8TO6 = DATA.p8to6, NBRS8 = DATA.nbrs8, C8G = DATA.c8_geo || { lats: [], lons: [] };
      const K_IMO = DATA.meta.k_cred_imo, K_TYPE = DATA.meta.k_cred_type, GATE_SIGMA = DATA.meta.heading_gate_sigma;
      const BUFFER_MAX_K = DATA.meta.buffer_max_k ?? 2, RING_DECAY = DATA.meta.ring_decay || [1.0, 0.65, 0.30];
      const TRACK_LOOKBACK_MIN = DATA.meta.track_lookback_min ?? 60, TRACK_DECAY_TAU = DATA.meta.track_decay_tau_min ?? 30;
      const AMAX = DATA.meta.default_alpha_max, TAU = DATA.meta.default_tau_min;
      const VESSEL_LIST = DATA.meta.vessels || [];

      function unpackTier(t) {
        if (!t) return { mk2: new Map(), mk1b: new Map(), sup: new Map(), lbc: new Map(), lbb: new Map() };
        return { mk2: new Map(Object.entries(t.mk2)), mk1b: new Map(Object.entries(t.mk1b)), sup: new Map(Object.entries(t.sup)), lbc: new Map(Object.entries(t.lbc).map(([k, v]) => [+k, v])), lbb: new Map(Object.entries(t.lbb)) };
      }
      const IMO_TBLS = new Map();
      Object.entries(DATA.imo_tbls || {}).forEach(([imo, tbl]) => IMO_TBLS.set(imo, unpackTier(tbl)));
      const TYPE_TBLS = new Map();
      Object.entries(DATA.type_tbls || {}).forEach(([vt, tbl]) => TYPE_TBLS.set(vt, unpackTier(tbl)));
      function activeImoTbl() { return IMO_TBLS.get(st.activeImo) || unpackTier(null); }
      function activeTypeTbl() { return TYPE_TBLS.get(st.activeVtype) || TYPE_TBLS.get('60') || unpackTier(null); }

      const vSel = document.getElementById('coneVesselSel');
      vSel.innerHTML = VESSEL_LIST.map(v => `<option value="${esc(v.imo)}" data-vtype="${esc(v.type)}">${esc(v.name)} · Type ${esc(v.type)} (${v.hops.toLocaleString()} hops)</option>`).join('');
      const startD = (DATA.meta.train_start_utc || '').slice(0, 10), endD = (DATA.meta.as_of_utc || '').slice(0, 10);
      document.getElementById('coneFreshness').textContent = `Trained ${startD} → ${endD} (${DATA.meta.train_days || 0}d · ${(DATA.meta.total_hops || 0).toLocaleString()} real hops up to now)`;
      const routeXY = new Float32Array(VOYAGE_R6.length * 2);
      for (let i = 0; i < VOYAGE_R6.length; i++) { routeXY[i * 2] = lonToX(VOYAGE_R6[i][3]); routeXY[i * 2 + 1] = latToY(VOYAGE_R6[i][2]); }
      const n6 = H6.lats.length, hexXY = new Float32Array(n6 * 12), drStep6 = 0.28, drGrid6 = new Map();
      for (let i = 0; i < n6; i++) {
        const v = H6.verts[i];
        for (let k = 0; k < 6; k++) { hexXY[i * 12 + k * 2] = lonToX(v[k * 2 + 1] / VSCALE); hexXY[i * 12 + k * 2 + 1] = latToY(v[k * 2] / VSCALE); }
        const key = `${Math.floor(H6.lons[i] / drStep6)},${Math.floor(H6.lats[i] / drStep6)}`;
        if (!drGrid6.has(key)) drGrid6.set(key, []); drGrid6.get(key).push(i);
      }
      const c8Step = 0.05, c8Grid = new Map();
      for (let i = 0; i < C8G.lats.length; i++) { const k = `${Math.floor(C8G.lons[i] / c8Step)},${Math.floor(C8G.lats[i] / c8Step)}`; if (!c8Grid.has(k)) c8Grid.set(k, []); c8Grid.get(k).push(i); }
      const c6ToC8s = Array.from({ length: n6 }, () => []);
      for (let ci8 = 0; ci8 < P8TO6.length; ci8++) c6ToC8s[P8TO6[ci8]].push(ci8);

      function findNearestC8(lat, lon, maxNm = 1.2) {
        const ix = Math.floor(lon / c8Step), iy = Math.floor(lat / c8Step); let best = -1, bd = maxNm;
        for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) { const arr = c8Grid.get(`${ix+dx},${iy+dy}`); if (!arr) continue; for (const ci of arr) { const d = haversineNm(lat, lon, C8G.lats[ci], C8G.lons[ci]); if (d < bd) { bd = d; best = ci; } } }
        return best;
      }
      function findNearestWaterC6(lat, lon, maxNm = 4.5) {
        const ix = Math.floor(lon / drStep6), iy = Math.floor(lat / drStep6); let best = -1, bd = maxNm;
        for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) { const arr = drGrid6.get(`${ix+dx},${iy+dy}`); if (!arr) continue; for (const ci of arr) { if (H6.land[ci] !== 0) continue; const d = haversineNm(lat, lon, H6.lats[ci], H6.lons[ci]); if (d < bd) { bd = d; best = ci; } } }
        return best;
      }
      function supNearBin(tier, ci8, bb) {
        const ex = tier.sup.get(`${ci8},${bb}`) || 0;
        if (ex > 0) return [ex, tier.lbb.get(`${ci8},${bb}`) ?? tier.lbc.get(ci8) ?? null];
        let bs = 0, br = null;
        for (const d of [-1, 1]) { const nb = (bb + d + 8) % 8, s = tier.sup.get(`${ci8},${nb}`) || 0; if (s > bs) { bs = s; br = tier.lbb.get(`${ci8},${nb}`) ?? null; } }
        return [bs, br];
      }
      function findTierSeed(tier, startC8, startC6, lat, lon, cbrg, bb) {
        if (startC8 >= 0) {
          const [sup, brg] = supNearBin(tier, startC8, bb);
          if (sup > 0 && brg !== null) { const g = Math.exp(-((Math.abs(circDiff(cbrg, brg)) / GATE_SIGMA) ** 2)); if (g > 0.05) return { c8: startC8, k: 0, sup, brg, g, decay: RING_DECAY[0] ?? 1.0 }; }
        }
        if (startC6 < 0 || !H6.nbrs) return { c8: -1, k: 99, sup: 0, brg: null, g: 0, decay: 0 };
        const visited = new Set([startC6]); let frontier = [startC6];
        for (let k = 0; k <= BUFFER_MAX_K; k++) {
          let bScore = 0, bDist = Infinity, bHit = null;
          for (const ci6 of frontier) for (const ci8 of c6ToC8s[ci6]) {
            if (k === 0) {
              const [sup, brg] = supNearBin(tier, ci8, bb); if (sup <= 0 || brg === null) continue;
              const g = Math.exp(-((Math.abs(circDiff(cbrg, brg)) / GATE_SIGMA) ** 2)); if (g <= 0.05) continue;
              const sc = sup * g, dn = C8G.lats.length ? haversineNm(lat, lon, C8G.lats[ci8], C8G.lons[ci8]) : 0;
              if (sc > bScore + 1e-9 || (Math.abs(sc - bScore) <= 1e-9 && dn < bDist)) { bScore = sc; bDist = dn; bHit = { c8: ci8, k, sup, brg, g, decay: RING_DECAY[k] ?? 0 }; }
            } else {
              for (const d of [0, -1, 1]) {
                const nb = (bb + d + 8) % 8, sup = tier.sup.get(`${ci8},${nb}`) || 0; if (sup < 3) continue;
                const brg = tier.lbb.get(`${ci8},${nb}`) ?? tier.lbc.get(ci8) ?? null; if (brg === null) continue;
                const dt = Math.abs(circDiff(cbrg, brg)); if (dt > 30) continue;
                const g = Math.exp(-((dt / GATE_SIGMA) ** 2)); if (g <= 0.05) continue;
                const sc = sup * g, dn = C8G.lats.length ? haversineNm(lat, lon, C8G.lats[ci8], C8G.lons[ci8]) : 0;
                if (sc > bScore + 1e-9 || (Math.abs(sc - bScore) <= 1e-9 && dn < bDist)) { bScore = sc; bDist = dn; bHit = { c8: ci8, k, sup, brg, g, decay: RING_DECAY[k] ?? 0 }; }
              }
            }
          }
          if (bHit) return bHit;
          const nxt = []; for (const ci6 of frontier) for (const nb of (H6.nbrs[ci6] || [])) if (!visited.has(nb)) { visited.add(nb); nxt.push(nb); }
          frontier = nxt; if (!frontier.length) break;
        }
        return { c8: -1, k: 99, sup: 0, brg: null, g: 0, decay: 0 };
      }
      function propagate(tier, startC8, prevC8, bb, targets, maxSteps) {
        const snaps = new Map(); let dist = new Map([[`${prevC8},${startC8}`, 1.0]]); const spread = 0.06;
        for (let step = 1; step <= maxSteps; step++) {
          const nxt = new Map();
          for (const [k, mass] of dist) {
            if (mass < 0.0005) continue;
            const cm = k.indexOf(','), pc = +k.slice(0, cm), cc = +k.slice(cm + 1);
            const tr = tier.mk2.get(k) || tier.mk1b.get(`${cc},${bb}`) || tier.mk1b.get(`${cc},${(bb+1)%8}`) || tier.mk1b.get(`${cc},${(bb+7)%8}`);
            if (tr) {
              const mm = mass * (1 - spread); for (const [ni, pr] of tr) nxt.set(`${cc},${ni}`, (nxt.get(`${cc},${ni}`) || 0) + mm * pr);
              const nbs = (NBRS8[cc] || []).filter(n => n !== pc);
              if (nbs.length) { const sh = (mass * spread) / nbs.length; for (const ni of nbs) nxt.set(`${cc},${ni}`, (nxt.get(`${cc},${ni}`) || 0) + sh); }
              else nxt.set(k, (nxt.get(k) || 0) + mass * spread);
            } else {
              const nbs = (NBRS8[cc] || []).filter(n => n !== pc);
              if (nbs.length) { const sh = mass / nbs.length; for (const ni of nbs) nxt.set(`${cc},${ni}`, (nxt.get(`${cc},${ni}`) || 0) + sh); }
              else nxt.set(k, (nxt.get(k) || 0) + mass);
            }
          }
          if (nxt.size > 360) {
            const items = Array.from(nxt.entries()).sort((a, b) => b[1] - a[1]).slice(0, 260), tot = items.reduce((a, b) => a + b[1], 0);
            dist = new Map(items.map(([kk, v]) => [kk, tot > 0 ? v / tot : v]));
          } else { let tot = 0; for (const v of nxt.values()) tot += v; if (tot > 0) for (const [kk, v] of nxt) nxt.set(kk, v / tot); dist = nxt; }
          if (targets.has(step)) {
            const rolled = new Map(); for (const [kk, mass] of dist) { const c6 = P8TO6[+kk.slice(kk.indexOf(',') + 1)]; rolled.set(c6, (rolled.get(c6) || 0) + mass); }
            for (const tm of targets.get(step)) snaps.set(tm, rolled);
          }
        }
        return snaps;
      }
      function computeDR(lat, lon, csog, cbrg, crot, tMin) {
        const eff = Math.max(csog, 3.0), dNm = eff * (tMin / 60);
        const eb = (tMin <= 15 && Math.abs(crot) > 0.3) ? (cbrg + 0.5 * crot * Math.min(tMin, 8)) % 360 : cbrg;
        const [pLat, pLon] = destPoint(lat, lon, eb, dNm);
        const sa = Math.max(1.0, 0.16 * dNm + 0.14 * Math.sqrt(tMin)), sc = Math.max(0.85, 0.24 * dNm + 0.18 * Math.sqrt(tMin));
        const maxR = Math.max(sa, sc) * 3.1, cl = Math.cos(pLat * Math.PI / 180), rad = eb * Math.PI / 180, sC = Math.sin(rad), cC = Math.cos(rad);
        const dlat = maxR / 60, dlon = maxR / (60 * Math.max(0.2, cl)), raw = new Map(), seen = new Set(); let tot = 0;
        const iA = 0.5 / (sa * sa), iC = 0.5 / (sc * sc);
        for (let ix = Math.floor((pLon - dlon) / drStep6); ix <= Math.floor((pLon + dlon) / drStep6); ix++)
          for (let iy = Math.floor((pLat - dlat) / drStep6); iy <= Math.floor((pLat + dlat) / drStep6); iy++)
            for (const ci of (drGrid6.get(`${ix},${iy}`) || [])) {
              if (seen.has(ci)) continue; seen.add(ci);
              const dn = (H6.lats[ci] - pLat) * 60, de = (H6.lons[ci] - pLon) * 60 * cl;
              const al = de * sC + dn * cC, cr = de * cC - dn * sC, q = al * al * iA + cr * cr * iC;
              if (q <= 5.0) { const w = Math.exp(-q); if (w > 0.002) { raw.set(ci, w); tot += w; } }
            }
        if (tot > 0) for (const [k, v] of raw) raw.set(k, v / tot);
        return raw;
      }
      function kinFan(lat, lon, csog, cbrg, tMin) {
        const eff = Math.max(csog, 3.0), maxNm = Math.max(5.5, 1.18 * eff * (tMin / 60)), cl = Math.cos(lat * Math.PI / 180);
        const dlat = maxNm / 60, dlon = maxNm / (60 * Math.max(0.2, cl)), out = [], seen = new Set();
        for (let ix = Math.floor((lon - dlon) / drStep6); ix <= Math.floor((lon + dlon) / drStep6); ix++)
          for (let iy = Math.floor((lat - dlat) / drStep6); iy <= Math.floor((lat + dlat) / drStep6); iy++)
            for (const ci of (drGrid6.get(`${ix},${iy}`) || [])) {
              if (seen.has(ci)) continue; seen.add(ci); if (H6.land[ci] === 1) continue;
              const d = haversineNm(lat, lon, H6.lats[ci], H6.lons[ci]);
              if (d <= maxNm && (d <= 4.0 || Math.abs(circDiff(forwardBearingDeg(lat, lon, H6.lats[ci], H6.lons[ci]), cbrg)) <= 55)) out.push(ci);
            }
        return out;
      }
      function computeTrackMem(tier, trailing, nowEp) {
        if (!trailing || !trailing.length) return { m: 1.0, n: 0 };
        const ref = nowEp ?? trailing[trailing.length - 1].ep, maxS = TRACK_LOOKBACK_MIN * 60; let num = 0, den = 0, n = 0;
        for (const q of trailing) {
          const age = ref - q.ep; if (age < 0 || age > maxS || q.sog < 2.0) continue;
          const rw = Math.exp(-(age / 60) / TRACK_DECAY_TAU), sd = findTierSeed(tier, q.c8, q.c6, q.lat, q.lon, q.brg, q.bb);
          num += rw * (sd.c8 >= 0 ? sd.g * sd.decay : 0); den += rw; n++;
        }
        return (n === 0 || den <= 0) ? { m: 1.0, n: 0 } : { m: num / den, n };
      }
      function computeLive(lat, lon, csog, cbrg, crot, c8, p8, startC6 = -1, trailing = null, nowEp = null) {
        const IMO_T = activeImoTbl(), TYPE_T = activeTypeTbl();
        const bb = bearingBin8(cbrg), eff = Math.max(csog, 3.0), targets = new Map(); let maxSt = 1;
        for (const tm of INTERVALS) { const s = Math.max(1, Math.round((eff * (tm / 60)) / HOP_DIST_NM)); if (!targets.has(s)) targets.set(s, []); targets.get(s).push(tm); if (s > maxSt) maxSt = s; }
        const ck6 = startC6 >= 0 ? startC6 : (c8 >= 0 ? P8TO6[c8] : findNearestWaterC6(lat, lon));
        const sdI = findTierSeed(IMO_T, c8, ck6, lat, lon, cbrg, bb), sI = sdI.sup, zI = (sI > 0 ? sI / (sI + K_IMO) : 0) * sdI.decay;
        const sdT = findTierSeed(TYPE_T, c8, ck6, lat, lon, cbrg, bb), zT = (sdT.sup > 0 ? sdT.sup / (sdT.sup + K_TYPE) : 0) * sdT.decay;
        const mI = computeTrackMem(IMO_T, trailing, nowEp), mT = computeTrackMem(TYPE_T, trailing, nowEp);
        const snI = (sdI.c8 >= 0 && zI * sdI.g * mI.m > 0.02) ? propagate(IMO_T, sdI.c8, (sdI.c8 === c8 && p8 >= 0) ? p8 : sdI.c8, bb, targets, maxSt) : new Map();
        const snT = (sdT.c8 >= 0 && zT * sdT.g * mT.m > 0.02) ? propagate(TYPE_T, sdT.c8, (sdT.c8 === c8 && p8 >= 0) ? p8 : sdT.c8, bb, targets, maxSt) : new Map();
        const intervals = {}, cumMax = new Map();
        for (const tm of INTERVALS) {
          const pD = computeDR(lat, lon, csog, cbrg, crot, tm), aT = AMAX * (1 - Math.exp(-tm / TAU));
          const wI = aT * zI * sdI.g * mI.m, wT = Math.max(0, aT - wI) * zT * sdT.g * mT.m, wD = Math.max(0, 1 - wI - wT);
          const pI = snI.get(tm) || new Map(), pT = snT.get(tm) || new Map(), keys = new Set([...pD.keys(), ...pI.keys(), ...pT.keys()]);
          const entries = []; let wt = 0;
          for (const ci of keys) { if (H6.land[ci] === 1) continue; const v = wD * (pD.get(ci) || 0) + wI * (pI.get(ci) || 0) + wT * (pT.get(ci) || 0); if (v > 1e-6) { entries.push([ci, pD.get(ci) || 0, pI.get(ci) || 0, pT.get(ci) || 0, v]); wt += v; } }
          if (wt > 0) for (const e of entries) e[4] /= wt;
          entries.sort((a, b) => b[4] - a[4]);
          const set50 = []; let cum = 0; for (const e of entries) { if (cum < 0.50) set50.push(e[0]); cum += e[4]; if (e[4] >= 0.002 && e[4] > (cumMax.get(e[0]) || 0)) cumMax.set(e[0], e[4]); }
          const kC = kinFan(lat, lon, csog, cbrg, tm), tC = [], iC = [], iH = [];
          if (zT * sdT.g * mT.m > 0.05) { let tt = 0; const tmp = []; for (const [ci, p] of pT) if (H6.land[ci] === 0 && p >= 0.004) { tmp.push([ci, p]); tt += p; } if (tt > 0) for (const [ci, p] of tmp.sort((a, b) => b[1] - a[1])) tC.push([ci, p / tt]); }
          if (wI >= 0.05) { let it = 0; const tmp = []; for (const [ci, p] of pI) if (H6.land[ci] === 0 && p >= 0.005) { tmp.push([ci, p]); it += p; } if (it > 0) { let cs = 0; for (const [ci, p] of tmp.sort((a, b) => b[1] - a[1])) { const np = p / it; iC.push([ci, np]); if (cs < 0.50) iH.push(ci); cs += np; } } }
          intervals[String(tm)] = { t_min: tm, w_imo: wI, w_type: wT, w_dr: wD, n_50: set50.length, set50, kin_cells: kC, type_cells: tC, imo_cells: iC, imo_hot: iH, cells: entries.filter(e => e[4] >= 0.0008), actual: null };
        }
        return { ringInfo: { minK: Math.min(sdI.k, sdT.k) }, intervals, cumulative: Array.from(cumMax.entries()).sort((a, b) => b[1] - a[1]) };
      }
      function buildUniverse(b) {
        const cells = new Map(), kS = new Set(), tM = new Map(), iM = new Map(), iH = new Set(), dM = new Map(), s5 = new Set();
        for (const tm of INTERVALS) {
          const iv = b.intervals[String(tm)]; if (!iv) continue;
          for (const ci of (iv.kin_cells || [])) { kS.add(ci); const x = cells.get(ci); if (!x) cells.set(ci, { maxP: 0, minEta: tm }); else if (tm < x.minEta) x.minEta = tm; }
          for (const [ci, p] of (iv.type_cells || [])) if (p > (tM.get(ci) || 0)) tM.set(ci, p);
          for (const [ci, p] of (iv.imo_cells || [])) if (p > (iM.get(ci) || 0)) iM.set(ci, p);
          for (const ci of (iv.imo_hot || [])) iH.add(ci);
          for (const ci of (iv.set50 || [])) s5.add(ci);
          for (const e of iv.cells) { if (e[1] >= 0.005 && e[1] > (dM.get(e[0]) || 0)) dM.set(e[0], e[1]); if (e[4] >= 0.0018) { const x = cells.get(e[0]); if (!x) cells.set(e[0], { maxP: e[4], minEta: tm }); else { if (e[4] > x.maxP) x.maxP = e[4]; if (tm < x.minEta) x.minEta = tm; } } }
        }
        b.cumLayers = { kin: kS.size ? Array.from(kS) : Array.from(cells.keys()), type: Array.from(tM.entries()).sort((a,b)=>b[1]-a[1]), imo: Array.from(iM.entries()).sort((a,b)=>b[1]-a[1]), imoHot: Array.from(iH), dr: Array.from(dM.entries()).sort((a,b)=>b[1]-a[1]), set50: Array.from(s5) };
        return cells;
      }

      const st = { activeImo: DATA.meta.imo, activeVtype: DATA.meta.vessel_type || '60', scenarioId: 'S2', tIdx: 3, mode: 'active', showL1: true, showL2: true, showL3: true, activeSc: null, bundle: null, coneMap: null, hoverCi: -1, pingIdx: -1 };
      const tSlider = document.getElementById('tSlider');

      // Mount preset scenario buttons ONCE
      const scList = document.getElementById('scenarioList');
      const scBtns = new Map();
      DATA.scenarios.forEach(sc => {
        const b = document.createElement('button'); b.type = 'button'; b.className = 'row-btn';
        b.innerHTML = `<span class="row-main"><span class="row-name">${esc(sc.id)} · ${esc(sc.title)}</span><span class="row-sub">Heading ${sc.calc_brg.toFixed(0)}° ${BIN_NAMES_8[bearingBin8(sc.calc_brg)]} · ${sc.calc_sog.toFixed(1)} kt</span></span><span class="pill pill-info">${sc.calc_brg.toFixed(0)}°</span>`;
        b.addEventListener('click', () => loadScenario(sc, true));
        scList.appendChild(b); scBtns.set(sc.id, b);
      });

      function patchUI() {
        const tm = INTERVALS[st.tIdx], iv = st.bundle.intervals[String(tm)];
        const cl = st.bundle.cumLayers;
        const kC = st.mode === 'active' ? iv.kin_cells.length : cl.kin.length;
        const tC = st.mode === 'active' ? iv.type_cells.length : cl.type.length;
        const iC = st.mode === 'active' ? iv.imo_cells.length : cl.imo.length;
        const hC = st.mode === 'active' ? iv.imo_hot.length : cl.imoHot.length;
        document.getElementById('drawerTitle').textContent = st.activeSc.kind === 'free'
          ? (st.activeSc.label || `Custom Pin · ${st.activeSc.lat.toFixed(2)}°N, ${st.activeSc.lon.toFixed(2)}°E`)
          : `${st.activeSc.id} · ${st.activeSc.title}`;
        document.getElementById('drawerSub').textContent = `${st.activeSc.calc_sog.toFixed(1)} kt · ${st.activeSc.calc_brg.toFixed(0)}° ${BIN_NAMES_8[bearingBin8(st.activeSc.calc_brg)]}`;
        const isDay = core.theme === 'chart', l3Col = isDay ? '#b45309' : '#d97706', l2Col = isDay ? '#6d28d9' : '#8b5cf6';
        vSel.value = st.activeImo;
        document.getElementById('wImo').innerHTML = `<i class="swatch" style="background:${l3Col}"></i>IMO ${(iv.w_imo * 100).toFixed(0)}%`;
        document.getElementById('wType').innerHTML = `<i class="swatch" style="background:${l2Col}"></i>Class ${(iv.w_type * 100).toFixed(0)}%`;
        document.getElementById('wDr').innerHTML = `<i class="swatch" style="background:${isDay?'#0369a1':'#0284c7'}"></i>DR ${(iv.w_dr * 100).toFixed(0)}%`;
        document.getElementById('barImo').style.width = `${(iv.w_imo * 100).toFixed(1)}%`;
        document.getElementById('barImo').style.background = l3Col;
        document.getElementById('barType').style.width = `${(iv.w_type * 100).toFixed(1)}%`;
        document.getElementById('barType').style.background = l2Col;
        document.getElementById('barDr').style.width = `${(iv.w_dr * 100).toFixed(1)}%`;
        document.getElementById('barDr').style.background = isDay ? '#0369a1' : '#0284c7';
        document.getElementById('tVal').textContent = `T+${tm}m`;
        tSlider.value = String(st.tIdx); tSlider.setAttribute('aria-valuetext', `${tm} minutes elapsed`); syncRange(tSlider);
        document.getElementById('cntL1').textContent = `${kC} cells`;
        document.getElementById('cntL2').textContent = `${tC} cells`;
        document.getElementById('cntL3').textContent = iC > 0 ? `${iC} (${hC} core)` : '0 (none)';
        document.getElementById('rowL2').classList.toggle('is-empty', tC === 0);
        document.getElementById('rowL3').classList.toggle('is-empty', iC === 0);
        scBtns.forEach((b, id) => { const on = id === st.scenarioId; b.classList.toggle('active', on); b.setAttribute('aria-pressed', String(on)); });
        syncPressed('[data-cm]', b => b.dataset.cm === st.mode);
        updateLegend();
        if (core.viewMode === 'nomap') renderNoMap();
      }

      // Variant B (No Map): Confidence & Tier Attribution Matrix + Ranked Top Target H3 Cells
      function renderNoMap() {
        const el = document.getElementById('abStage'); if (!el || !st.bundle) return;
        const isDay = core.theme === 'chart';
        const l3Col = isDay ? '#b45309' : '#d97706', l2Col = isDay ? '#6d28d9' : '#8b5cf6', drCol = isDay ? '#0369a1' : '#0284c7';
        const tm = INTERVALS[st.tIdx], iv = st.bundle.intervals[String(tm)];
        const W = 440, H = 205, pL = 40, pR = 14, pT = 16, pB = 30;
        const xOf = i => pL + (i / (INTERVALS.length - 1)) * (W - pL - pR);
        const yPct = p => pT + (1 - Math.max(0, Math.min(1, p))) * (H - pT - pB);
        const ivs = INTERVALS.map(t => st.bundle.intervals[String(t)]);
        const ptList = (vals, top) => vals.map((v, i) => `${xOf(i).toFixed(1)},${yPct(v).toFixed(1)}`).join(' ') + ' ' + top.slice().reverse().map((v, i) => `${xOf(INTERVALS.length - 1 - i).toFixed(1)},${yPct(v).toFixed(1)}`).join(' ');
        const imoTop = ivs.map(x => x.w_imo);
        const clsTop = ivs.map(x => x.w_imo + x.w_type);
        const oneTop = ivs.map(() => 1);
        const zeros = ivs.map(() => 0);
        const curX = xOf(st.tIdx);

        // Growth bars (Reachable L1 vs Class L2 vs Core 50%)
        const maxCells = Math.max(10, ...ivs.map(x => x.kin_cells.length));
        const bW = Math.floor((W - pL - pR) / INTERVALS.length) - 6;
        const growthBars = ivs.map((x, i) => {
          const bx = pL + i * ((W - pL - pR) / INTERVALS.length) + 3;
          const h1 = (x.kin_cells.length / maxCells) * (H - pT - pB);
          const h2 = (x.type_cells.length / maxCells) * (H - pT - pB);
          const h5 = (x.n_50 / maxCells) * (H - pT - pB);
          const act = i === st.tIdx;
          return `<g class="ab-hz-col" data-idx="${i}" tabindex="0" role="button" aria-label="Jump to T+${INTERVALS[i]}m" style="cursor:pointer;">
            <rect x="${bx}" y="${H-pB-h1}" width="${bW}" height="${h1}" rx="2" fill="var(--idle-col)" opacity="${act?'0.78':'0.38'}"/>
            <rect x="${bx}" y="${H-pB-h2}" width="${bW}" height="${h2}" rx="2" fill="${l2Col}" opacity="${act?'0.95':'0.68'}"/>
            <rect x="${bx}" y="${H-pB-h5}" width="${bW}" height="${h5}" rx="2" fill="${l3Col}"/>
            <text x="${bx + bW*0.5}" y="${H-10}" text-anchor="middle" fill="${act?'var(--text-primary)':'var(--text-muted)'}" font-size="12" font-weight="${act?'700':'400'}">${INTERVALS[i]}m</text>
          </g>`;
        }).join('');

        const set50S = new Set(iv.set50 || []);
        const topCells = (iv.cells || []).slice(0, 15);
        const maxP = Math.max(0.01, ...(topCells.map(c => c[4])));
        const rowsHtml = topCells.map((c, idx) => {
          const info = st.coneMap.get(c[0]) || {};
          const in50 = set50S.has(c[0]);
          const pctW = Math.round((c[4] / maxP) * 100);
          return `<tr>
            <td class="mono">${idx + 1}</td>
            <td class="mono"><strong>${esc(H6.cells[c[0]])}</strong></td>
            <td style="min-width:130px;"><div style="display:flex;align-items:center;gap:8px;"><span class="mono" style="min-width:48px;">${(c[4]*100).toFixed(2)}%</span><div class="ab-bar-track"><div class="ab-bar-fill" style="width:${pctW}%;background:${l3Col};"></div></div></div></td>
            <td class="num mono">${(c[2]*100).toFixed(1)}%</td>
            <td class="num mono">${(c[3]*100).toFixed(1)}%</td>
            <td class="num mono">${(c[1]*100).toFixed(1)}%</td>
            <td class="num mono">${info.minEta ?? tm}m</td>
            <td>${in50 ? '<span class="pill pill-warn">50% Core</span>' : '<span class="pill pill-muted">Tail</span>'}</td>
          </tr>`;
        }).join('') || `<tr><td colspan="8" style="text-align:center;padding:18px;" class="muted">No probability mass at this horizon.</td></tr>`;

        el.innerHTML = `<div class="ab-subbar">
            <div class="ab-sub-left"><span class="ab-summary-txt">Confidence Matrix · ${esc(st.activeSc.id || 'Custom Pin')}</span><span class="pill pill-info">T+${tm}m</span><span class="pill pill-warn">${iv.n_50} core cells (50%)</span></div>
            <div class="ab-sub-right"><span class="muted" style="font-size:12px;">Click any horizon column to scrub</span></div>
          </div>
          <div class="ab-scroll">
            <div class="ab-grid-2">
              <div class="ab-surface">
                <div class="ab-sec-head"><h3 class="ab-sec-title">Tier Weight Blend (15m → 180m)</h3><span class="muted" style="font-size:12px;">IMO / Class / DR</span></div>
                <svg class="ab-svg" id="coneMixSvg" viewBox="0 0 ${W} ${H}" role="group" aria-label="Stacked probability weight chart across horizons">
                  <polygon points="${ptList(zeros, imoTop)}" fill="${l3Col}" opacity="0.86"/>
                  <polygon points="${ptList(imoTop, clsTop)}" fill="${l2Col}" opacity="0.82"/>
                  <polygon points="${ptList(clsTop, oneTop)}" fill="${drCol}" opacity="0.72"/>
                  <text x="6" y="${pT+8}" fill="var(--text-muted)" font-size="12">100%</text>
                  <text x="12" y="${(H-pB+pT)*0.5}" fill="var(--text-muted)" font-size="12">50%</text>
                  <text x="18" y="${H-pB}" fill="var(--text-muted)" font-size="12">0%</text>
                  ${INTERVALS.map((t,i) => `<text class="ab-hz-col" data-idx="${i}" x="${xOf(i).toFixed(1)}" y="${H-10}" text-anchor="middle" fill="${i===st.tIdx?'var(--text-primary)':'var(--text-muted)'}" font-size="12" font-weight="${i===st.tIdx?'700':'400'}" style="cursor:pointer;">${t}m</text>`).join('')}
                  <line x1="${curX.toFixed(1)}" y1="${pT}" x2="${curX.toFixed(1)}" y2="${H-pB}" stroke="var(--canvas-ring)" stroke-width="2.2"/>
                </svg>
              </div>
              <div class="ab-surface">
                <div class="ab-sec-head"><h3 class="ab-sec-title">Footprint Cell Count by Horizon</h3><span class="muted" style="font-size:12px;">L1 / L2 / 50% Core</span></div>
                <svg class="ab-svg" viewBox="0 0 ${W} ${H}" role="group" aria-label="Search footprint cell count across horizons">
                  <text x="4" y="${pT+8}" fill="var(--text-muted)" font-size="12">${maxCells}</text>
                  <text x="18" y="${H-pB}" fill="var(--text-muted)" font-size="12">0</text>
                  ${growthBars}
                </svg>
              </div>
            </div>
            <div class="ab-table-wrap">
              <table class="ab-table">
                <thead><tr><th>#</th><th>H3 Res-6 Cell</th><th>Blended P%</th><th class="num">IMO</th><th class="num">Class</th><th class="num">DR</th><th class="num">Min ETA</th><th>Containment</th></tr></thead>
                <tbody>${rowsHtml}</tbody>
              </table>
            </div>
          </div>`;
        el.querySelectorAll('.ab-hz-col').forEach(node => {
          const go = () => { st.tIdx = Number(node.dataset.idx); patchUI(); renderAll(); };
          node.addEventListener('click', go);
          node.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
        });
        const mixSvg = el.querySelector('#coneMixSvg');
        if (mixSvg) mixSvg.addEventListener('click', e => {
          const r = mixSvg.getBoundingClientRect();
          const vx = ((e.clientX - r.left) / r.width) * W;
          if (vx >= pL && vx <= W - pR) {
            st.tIdx = Math.max(0, Math.min(INTERVALS.length - 1, Math.round(((vx - pL) / (W - pL - pR)) * (INTERVALS.length - 1))));
            patchUI(); renderAll();
          }
        });
      }
      function updateLegend() {
        const isDay = core.theme === 'chart';
        const swL2 = document.querySelector('#rowL2 .swatch'); if (swL2) swL2.style.background = isDay ? '#6d28d9' : '#8b5cf6';
        const swL3 = document.querySelector('#rowL3 .swatch'); if (swL3) swL3.style.background = isDay ? '#b45309' : '#d97706';
        legendEl.classList.toggle('above-freepin', st.activeSc?.kind === 'free');
        legendEl.innerHTML = [
          `<span class="lg-item"><i class="lg-dot" style="background:#64748b"></i>Reachable</span>`,
          `<span class="lg-item"><i class="lg-dot" style="background:${isDay?'#6d28d9':'#8b5cf6'}"></i>Class Route</span>`,
          `<span class="lg-item"><i class="lg-dot" style="background:linear-gradient(90deg,#0d9488,#d97706,#dc2626)"></i>Ship Hot-Spot (heat)</span>`,
          core.showBathy ? `<span class="lg-item"><i class="lg-dot" style="background:${isDay?'#0369a1':'#38bdf8'}"></i>200–2,000m</span>` : '',
        ].join('');
        legendEl.classList.remove('hidden');
      }
      function loadScenario(sc, doFit = true) {
        st.scenarioId = sc.id; st.activeSc = sc; st.pingIdx = sc.ping_idx >= 0 ? sc.ping_idx : -1;
        st.activeImo = sc.imo || DATA.meta.imo; st.activeVtype = sc.vtype || '60';
        st.bundle = { intervals: sc.intervals, cumulative: sc.cumulative };
        st.coneMap = buildUniverse(st.bundle);
        document.getElementById('freePinBar').classList.remove('open');
        patchUI(); if (doFit) fitView(false); else renderAll();
      }
      function loadFreePoint(lat, lon, sog, brg, clickC6 = -1, label = '') {
        const nb = ((Number(brg) % 360) + 360) % 360, ns = Math.max(4, Math.min(24, Number(sog) || 14.5));
        const c6 = clickC6 >= 0 ? clickC6 : findNearestWaterC6(lat, lon), c8 = findNearestC8(lat, lon, 1.2);
        st.scenarioId = null; st.pingIdx = -1;
        st.bundle = computeLive(lat, lon, ns, nb, 0, c8, c8, c6);
        st.activeSc = { id: null, lat, lon, calc_sog: ns, calc_brg: nb, kind: 'free', label };
        st.coneMap = buildUniverse(st.bundle);
        document.getElementById('freePinBar').classList.add('open');
        document.getElementById('fpCoords').textContent = `${lat.toFixed(3)}°N, ${lon.toFixed(3)}°E`;
        const kr = st.bundle.ringInfo.minK, badge = document.getElementById('fpTierBadge');
        badge.textContent = kr === 0 ? 'On Lane' : (kr <= BUFFER_MAX_K ? `Lane Buffer (${kr} ring${kr===1?'':'s'})` : 'Open Water · DR');
        badge.className = kr <= BUFFER_MAX_K ? 'pill pill-ok' : 'pill pill-warn';
        const bs = document.getElementById('fpBrg'), ss = document.getElementById('fpSog');
        bs.value = String(Math.round(nb) % 360); bs.setAttribute('aria-valuetext', `${Math.round(nb) % 360} degrees ${BIN_NAMES_8[bearingBin8(nb)]}`); syncRange(bs);
        ss.value = String(ns); ss.setAttribute('aria-valuetext', `${ns.toFixed(1)} knots`); syncRange(ss);
        document.getElementById('fpBrgVal').textContent = `${Math.round(nb) % 360}° ${BIN_NAMES_8[bearingBin8(nb)]}`;
        document.getElementById('fpSogVal').textContent = `${ns.toFixed(1)} kt`;
        syncPressed('#fpCompass .compass-btn', (el, i) => i === bearingBin8(nb));
        patchUI(); renderAll();
      }
      function fitView(instant = false) {
        if (!st.coneMap || !st.activeSc) { const c = cameraForBounds(33.1, 35.6, 128.0, 135.8, 0.08); animateTo(c.x, c.y, c.scale, instant); return; }
        let mnLa = st.activeSc.lat, mxLa = mnLa, mnLo = st.activeSc.lon, mxLo = mnLo;
        for (const ci of st.coneMap.keys()) { mnLa = Math.min(mnLa, H6.lats[ci]); mxLa = Math.max(mxLa, H6.lats[ci]); mnLo = Math.min(mnLo, H6.lons[ci]); mxLo = Math.max(mxLo, H6.lons[ci]); }
        const c = cameraForBounds(mnLa - 0.14, mxLa + 0.14, mnLo - 0.2, mxLo + 0.2, 0.12);
        animateTo(c.x, c.y, c.scale, instant);
      }
      function traceHex(ci) {
        const o = ci * 12; ctx.beginPath(); ctx.moveTo(projX(hexXY[o]), projY(hexXY[o+1]));
        for (let k = 1; k < 6; k++) ctx.lineTo(projX(hexXY[o+k*2]), projY(hexXY[o+k*2+1]));
        ctx.closePath();
      }
      function heatCol(p, mp) {
        const u = Math.max(0, Math.min(1, (Math.log10(Math.max(0.001, p)) - Math.log10(0.001)) / (Math.log10(Math.max(0.10, mp)) - Math.log10(0.001))));
        const stops = [[0,30,58,95],[0.35,13,148,136],[0.7,245,158,11],[1,220,38,38]];
        let a = stops[0], b = stops[3]; for (let i = 0; i < 3; i++) if (u >= stops[i][0] && u <= stops[i+1][0]) { a = stops[i]; b = stops[i+1]; break; }
        const t = a[0] === b[0] ? 0 : (u - a[0]) / (b[0] - a[0]);
        return `rgb(${(a[1]+(b[1]-a[1])*t)|0},${(a[2]+(b[2]-a[2])*t)|0},${(a[3]+(b[3]-a[3])*t)|0})`;
      }
      function renderAll() {
        const _rt0 = performance.now();
        ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        drawBaseMap();
        const sea = cssVar('--map-sea'), ringCol = cssVar('--canvas-ring'), isDay = core.theme === 'chart';
        if (st.bundle && st.coneMap) {
          const iv = st.bundle.intervals[String(INTERVALS[st.tIdx])], cl = st.bundle.cumLayers;
          const kL = st.mode === 'active' ? iv.kin_cells : cl.kin;
          const tL = st.mode === 'active' ? iv.type_cells : cl.type;
          const iL = st.mode === 'active' ? iv.imo_cells : cl.imo;
          const hL = st.mode === 'active' ? iv.imo_hot : cl.imoHot;
          ctx.lineWidth = 1.1; ctx.strokeStyle = sea;
          if (st.showL1) {
            for (const ci of kL) { traceHex(ci); ctx.fillStyle = isDay ? 'rgba(15,41,66,0.16)' : '#3b527a'; ctx.fill(); ctx.stroke(); }
            if (!tL.length && !iL.length) {
              const dr = st.mode === 'active' ? iv.cells.filter(e => e[1] >= 0.005).map(e => [e[0], e[1]]) : cl.dr;
              const md = Math.max(0.05, ...dr.map(x => x[1]));
              for (const [ci, dp] of dr) { traceHex(ci); ctx.fillStyle = `rgba(2,132,199,${(0.32 + 0.56 * Math.pow(dp/md,0.55)).toFixed(2)})`; ctx.fill(); ctx.stroke(); }
            }
          }
          if (st.showL2 && tL.length) {
            const mt = tL[0][1] || 0.1, l2rgb = isDay ? '109,40,217' : '139,92,246';
            for (const [ci, p] of tL) { traceHex(ci); ctx.fillStyle = `rgba(${l2rgb},${(0.36 + 0.48 * Math.pow(Math.min(1, p/mt),0.55)).toFixed(2)})`; ctx.fill(); ctx.stroke(); }
          }
          if (st.showL3 && iL.length) {
            const mi = iL[0][1] || 0.1;
            for (const [ci, p] of iL) { traceHex(ci); ctx.fillStyle = heatCol(p, mi); ctx.fill(); ctx.stroke(); }
            ctx.strokeStyle = ringCol; ctx.lineWidth = 2.0; for (const ci of hL) { traceHex(ci); ctx.stroke(); }
          }
          if (st.hoverCi >= 0) { traceHex(st.hoverCi); ctx.strokeStyle = ringCol; ctx.lineWidth = 2.2; ctx.stroke(); }
          if (core.showTrails) {
            ctx.beginPath(); ctx.moveTo(projX(routeXY[0]), projY(routeXY[1]));
            for (let i = 1; i < VOYAGE_R6.length; i++) ctx.lineTo(projX(routeXY[i*2]), projY(routeXY[i*2+1]));
            ctx.strokeStyle = isDay ? 'rgba(15,41,66,0.28)' : 'rgba(203,213,225,0.22)'; ctx.lineWidth = 1.4; ctx.stroke();
          }
          const ox = projX(lonToX(st.activeSc.lon)), oy = projY(latToY(st.activeSc.lat));
          if (st.activeSc.kind === 'free') {
            const r = st.activeSc.calc_brg * Math.PI / 180, ax = ox + Math.sin(r) * 22, ay = oy - Math.cos(r) * 22;
            ctx.beginPath(); ctx.moveTo(ox, oy); ctx.lineTo(ax, ay); ctx.strokeStyle = cssVar('--brand-primary'); ctx.lineWidth = 2.6; ctx.stroke();
            ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(ax - Math.sin(r - 0.55) * 7, ay + Math.cos(r - 0.55) * 7); ctx.lineTo(ax - Math.sin(r + 0.55) * 7, ay + Math.cos(r + 0.55) * 7); ctx.closePath(); ctx.fillStyle = cssVar('--brand-primary'); ctx.fill();
          }
          ctx.beginPath(); ctx.arc(ox, oy, 6, 0, Math.PI * 2); ctx.fillStyle = cssVar('--brand-primary'); ctx.strokeStyle = sea; ctx.lineWidth = 2; ctx.fill(); ctx.stroke();
        }
        ctx.restore();
        finishRenderPerf(_rt0);
      }

      function onCanvasHover(sx, sy) {
        if (!st.coneMap) return;
        const [lat, lon] = screenToLatLon(sx, sy), cl = Math.cos(lat * Math.PI / 180);
        let best = -1, bd = 0.055;
        for (const ci of st.coneMap.keys()) { const d = Math.hypot(H6.lats[ci] - lat, (H6.lons[ci] - lon) * cl); if (d < bd) { bd = d; best = ci; } }
        canvas.classList.toggle('is-hovering', best >= 0);
        if (best < 0) { tooltipEl.style.display = 'none'; if (st.hoverCi !== -1) { st.hoverCi = -1; renderAll(); } return; }
        const iv = st.bundle.intervals[String(INTERVALS[st.tIdx])], cr = iv.cells.find(x => x[0] === best), info = st.coneMap.get(best);
        tooltipEl.style.display = 'block';
        tooltipEl.style.left = Math.max(8, Math.min(viewW - drawerOcc() - 224, sx + 14)) + 'px';
        tooltipEl.style.top = Math.max(8, Math.min(viewH - 120, sy - 10)) + 'px';
        tooltipEl.innerHTML = `<div class="mono" style="font-weight:700;">${esc(H6.cells[best])}</div><div class="muted">Min arrival: ${info.minEta} min</div>${cr ? `<div class="mono">P: ${(cr[4]*100).toFixed(2)}% · DR/IMO/Cls ${(cr[1]*100).toFixed(0)}/${(cr[2]*100).toFixed(0)}/${(cr[3]*100).toFixed(0)}%</div>` : ''}`;
        if (st.hoverCi !== best) { st.hoverCi = best; renderAll(); }
      }
      function onCanvasClick(sx, sy) {
        const [lat, lon] = screenToLatLon(sx, sy), c6 = findNearestWaterC6(lat, lon);
        if (c6 < 0) { toast('Clicked land or outside grid — click open water to drop a pin'); return; }
        loadFreePoint(lat, lon, st.activeSc?.calc_sog || 14.5, st.activeSc?.calc_brg || 135, c6);
      }
      function onCanvasLeave() { if (st.hoverCi !== -1) { st.hoverCi = -1; renderAll(); } }
      function onEscape() {
        if (st.activeSc?.kind === 'free') {
          loadScenario(DATA.scenarios.find(x => x.id === 'S2') || DATA.scenarios[0], true);
          toast('Returned to preset S2');
        }
      }

      vSel.addEventListener('change', () => {
        const opt = vSel.options[vSel.selectedIndex];
        st.activeImo = vSel.value;
        st.activeVtype = (opt && opt.dataset.vtype) || '60';
        if (st.activeSc) loadFreePoint(st.activeSc.lat, st.activeSc.lon, st.activeSc.calc_sog, st.activeSc.calc_brg, -1, `${opt ? opt.textContent.split('·')[0].trim() : st.activeImo} forecast`);
      });
      tSlider.addEventListener('input', () => { st.tIdx = Number(tSlider.value); patchUI(); renderAll(); });
      document.getElementById('cL1').addEventListener('change', e => { st.showL1 = e.target.checked; renderAll(); });
      document.getElementById('cL2').addEventListener('change', e => { st.showL2 = e.target.checked; renderAll(); });
      document.getElementById('cL3').addEventListener('change', e => { st.showL3 = e.target.checked; renderAll(); });
      document.querySelectorAll('[data-cm]').forEach(b => b.addEventListener('click', () => { st.mode = b.dataset.cm; patchUI(); renderAll(); }));
      document.querySelectorAll('#fpCompass .compass-btn').forEach(b => b.addEventListener('click', () => { if (st.activeSc?.kind === 'free') loadFreePoint(st.activeSc.lat, st.activeSc.lon, st.activeSc.calc_sog, Number(b.dataset.brg), -1, st.activeSc.label); }));
      document.getElementById('fpBrg').addEventListener('input', e => { if (st.activeSc?.kind === 'free') loadFreePoint(st.activeSc.lat, st.activeSc.lon, st.activeSc.calc_sog, Number(e.target.value), -1, st.activeSc.label); });
      document.getElementById('fpSog').addEventListener('input', e => { if (st.activeSc?.kind === 'free') loadFreePoint(st.activeSc.lat, st.activeSc.lon, Number(e.target.value), st.activeSc.calc_brg, -1, st.activeSc.label); });
      document.getElementById('fpCloseBtn').addEventListener('click', () => loadScenario(DATA.scenarios.find(x => x.id === 'S2') || DATA.scenarios[0], true));

      initChrome(); resize(true);

      // Context-preserving URL handoff from Live Fleet Radar or Anomalies
      const qp = new URLSearchParams(location.search);
      const from = qp.get('from');
      if (from === 'anomalies') document.getElementById('backCrumbSlot').innerHTML = `<a class="back-crumb" href="../07_anomalies_health/index.html">${SVG_BACK}<span>Back to ${esc(qp.get('aid') || 'Alert')}</span></a>`;
      else if (from === 'radar') document.getElementById('backCrumbSlot').innerHTML = `<a class="back-crumb" href="../01_live_fleet_radar/index.html">${SVG_BACK}<span>Back to Radar</span></a>`;
      if (qp.get('imo')) {
        if (IMO_TBLS.has(qp.get('imo'))) {
          st.activeImo = qp.get('imo');
          const vm = VESSEL_LIST.find(v => v.imo === st.activeImo);
          st.activeVtype = qp.get('vtype') || (vm && vm.type) || '60';
        } else {
          toast('Unknown IMO in URL — showing default vessel');
        }
      }
      const qLat = parseFloat(qp.get('lat')), qLon = parseFloat(qp.get('lon'));
      if (Number.isFinite(qLat) && Number.isFinite(qLon)) {
        const wc6 = findNearestWaterC6(qLat, qLon);
        if (wc6 < 0) {
          loadScenario(DATA.scenarios.find(x => x.id === 'S2') || DATA.scenarios[0], true);
          toast('Handoff pin was outside water grid — loaded preset S2');
        } else {
          const inPort = qp.get('in_port') === '1';
          const rawSog = parseFloat(qp.get('sog'));
          const useSog = Number.isFinite(rawSog) && rawSog >= 4 ? rawSog : 4.0;
          const rawBrg = parseFloat(qp.get('brg'));
          const useBrg = Number.isFinite(rawBrg) ? rawBrg : 135;
          const lbl = qp.get('vessel') ? `From Radar: ${qp.get('vessel')}` : (qp.get('aid') ? `Blackout Start: ${qp.get('aid')}` : '');
          loadFreePoint(qLat, qLon, useSog, useBrg, wc6, lbl);
          fitView(true);
          if (inPort || !Number.isFinite(rawSog) || rawSog < 4) toast('Vessel stationary/slow — simulating 4.0 kt drift assumption' + (!Number.isFinite(rawBrg) ? ' (135° SE default)' : ''));
        }
      } else {
        loadScenario(DATA.scenarios.find(x => x.id === 'S2') || DATA.scenarios[0], true);
      }
    """
    return wrap_page(tab=TABS[1], toolbar_extra="", stage_extra=stage_extra, drawer_html=drawer, tab_js=js, show_trails=True)


# ---------------------------------------------------------------------------
# TAB 3: Voyage History — Global Map, Completed Legs, Push-Stick Milestone Banner & Safety Score
# ---------------------------------------------------------------------------
def build_tab_03() -> str:
    tb = '<span class="pill pill-ok" id="voyModePill">Completed only · Newest first</span>'
    stage_extra = """<section class="voy-stream-panel" id="voyStreamPanel" aria-label="Voyage telemetry and safety score table">
          <div class="stream-bar">
            <div class="stream-bar-left">
              <span class="stream-bar-title" id="streamTitle">Voyage Points</span>
              <span class="pill pill-muted" id="streamMeta">--</span>
            </div>
            <div class="stream-bar-right">
              <button type="button" class="chip-btn" id="jumpDep">Departure</button>
              <button type="button" class="chip-btn" id="jumpMid">Open Sea</button>
              <button type="button" class="chip-btn" id="jumpRisk">Peak Risk</button>
              <button type="button" class="chip-btn" id="jumpArr">Arrival</button>
              <button type="button" class="chip-btn" id="btnRiskOnly" aria-pressed="false">Risk &lt;90</button>
              <button type="button" class="chip-btn active" id="btnToggleStream" aria-expanded="true" aria-controls="voyStreamPanel">Hide Table</button>
            </div>
          </div>
          <div class="stream-scroll" id="streamScroll">
            <table class="stream-table">
              <thead>
                <tr>
                  <th>Time (UTC)</th>
                  <th class="num">Lat</th>
                  <th class="num">Lon</th>
                  <th class="num">Calc SOG</th>
                  <th class="num">Brg</th>
                  <th class="num">&Delta;t</th>
                  <th class="num" title="Demo heuristic only (not for underwriting): penalizes overspeed (>22 kt ferry / >36 kt HSC), |accel|>0.8 kt/m, |ROT|>20°/m, gap>300 s">Safety (Heuristic)</th>
                </tr>
              </thead>
              <tbody id="streamTbody"></tbody>
            </table>
          </div>
        </section>"""
    drawer = """<section class="sec">
              <label class="sec-title" for="vesselSelect">Vessel</label>
              <select class="drawer-select" id="vesselSelect"></select>
              <div class="metric-grid">
                <div class="metric"><div class="metric-v" id="kDist">--</div><div class="metric-l" id="kSpd">--</div></div>
                <div class="metric"><div class="metric-v" id="kSafety">--</div><div class="metric-l" id="kSafetySub">Min safety score</div></div>
                <div class="metric"><div class="metric-v" id="kPings">--</div><div class="metric-l" id="kDwell">--</div></div>
                <div class="metric"><div class="metric-v" id="kRiskPts">--</div><div class="metric-l">Points &lt;90 safety</div></div>
              </div>
              <div class="meta-line muted" style="font-size:12px;">Safety Score is a demo heuristic only — not for underwriting.</div>
              <div class="meta-line" id="voyNotice" style="display:none;padding:8px 10px;border-radius:8px;border:1px solid var(--border-subtle);background:var(--bg-subtle);font-size:12px;"></div>
              <div class="seg-group">
                <button type="button" class="cta-btn cta-secondary" id="btnFitVoy">Fit Whole Voyage</button>
                <button type="button" class="cta-btn cta-secondary" id="btnExportVoy">Export CSV</button>
              </div>
            </section>
            <section class="sec">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                <h3 class="sec-title" id="voyListTitle">Completed Voyages</h3>
                <button type="button" class="chip-btn" id="btnVoyRiskFilter" aria-pressed="false" title="Show only voyages with min safety score below 75">Risk &lt;75</button>
              </div>
              <div class="list-stack list-scroll" style="max-height:280px;" id="voyList"></div>
            </section>
            <section class="sec">
              <h3 class="sec-title">Key Waypoints</h3>
              <div class="list-stack" id="wpList"></div>
            </section>"""
    js = r"""
      const VDATA = STORE.voyages;
      if (!VDATA) { initChrome(); resize(true); showMissingDataError('voyages.data.js'); return; }
      setBrandAsOf(VDATA.as_of_utc);
      // Completed voyages only, strictly newest-first
      const ALL_VOY = VDATA.voyages.filter(v => !v.in_progress).slice().sort((a, b) => (b.dep_utc || '').localeCompare(a.dep_utc || ''));
      const st = {
        imo: ALL_VOY[0]?.imo || VDATA.vessels[0]?.imo,
        gvid: ALL_VOY[0]?.gvid || null,
        wpId: null,
        hoverWp: null,
        selPtIdx: -1,
        hoverPtIdx: -1,
        riskOnlyPts: false,
        riskOnlyVoy: false,
        streamOpen: true,
        secIds: { dep: null, mid: null, risk: null, arr: null },
      };

      const qp = new URLSearchParams(location.search);
      if (qp.get('from') === 'corridors') document.getElementById('backCrumbSlot').innerHTML = `<a class="back-crumb" href="../04_corridor_summary/index.html">${SVG_BACK}<span>Back to Corridors</span></a>`;
      else if (qp.get('from') === 'radar') document.getElementById('backCrumbSlot').innerHTML = `<a class="back-crumb" href="../01_live_fleet_radar/index.html">${SVG_BACK}<span>Back to Radar</span></a>`;
      else if (qp.get('from') === 'anomalies') document.getElementById('backCrumbSlot').innerHTML = `<a class="back-crumb" href="../07_anomalies_health/index.html">${SVG_BACK}<span>Back to Alerts</span></a>`;
      if (qp.get('imo')) {
        if (VDATA.vessels.some(v => v.imo === qp.get('imo'))) { st.imo = qp.get('imo'); st.gvid = null; }
        else setTimeout(() => toast('Unknown IMO in URL — showing default vessel'), 150);
      }
      if (qp.get('gvid') && ALL_VOY.some(v => v.gvid === qp.get('gvid'))) { st.gvid = qp.get('gvid'); st.imo = ALL_VOY.find(v => v.gvid === st.gvid).imo; }

      const vSel = document.getElementById('vesselSelect');
      vSel.innerHTML = VDATA.vessels.map(v => `<option value="${esc(v.imo)}">${esc(v.name)} (${esc(v.imo)})</option>`).join('');

      function vesselVoyages(imo) {
        let list = ALL_VOY.filter(x => x.imo === imo);
        if (st.riskOnlyVoy) list = list.filter(x => (x.min_safety ?? 100) < 75);
        return list.sort((a, b) => (b.dep_utc || '').localeCompare(a.dep_utc || ''));
      }
      function activeVoy() {
        const list = vesselVoyages(st.imo);
        if (!list.length) return null;
        return list.find(x => x.gvid === st.gvid) || list[0];
      }
      function safetyColor(sc, isDay) {
        if (sc < 75) return isDay ? '#b91c1c' : '#ef4444';
        if (sc < 90) return isDay ? '#b45309' : '#f59e0b';
        return isDay ? '#0f2942' : '#a78bfa';
      }
      function safetyPillClass(sc) {
        return sc < 75 ? 'pill-hi' : (sc < 90 ? 'pill-warn' : 'pill-ok');
      }
      function renderStreamTable(voy) {
        const tbody = document.getElementById('streamTbody');
        if (!voy) {
          tbody.innerHTML = `<tr><td colspan="7" style="padding:18px;text-align:center;" class="muted">No voyage selected.</td></tr>`;
          return;
        }
        const raw = voy.stream || [];
        const shown = st.riskOnlyPts ? raw.filter(p => p[6] < 90) : raw;
        document.getElementById('streamTitle').textContent = `${voy.voyage_id} Points (${shown.length}${st.riskOnlyPts ? ' risk' : ''} of ${(voy.total_raw_pts || raw.length).toLocaleString()} raw)`;
        const metaEl = document.getElementById('streamMeta');
        metaEl.textContent = `Min Safety ${(voy.min_safety ?? 100).toFixed(1)} · Avg ${(voy.avg_safety ?? 100).toFixed(1)}`;
        metaEl.className = 'pill ' + safetyPillClass(voy.min_safety ?? 100);

        if (!shown.length) {
          tbody.innerHTML = `<tr><td colspan="7" style="padding:18px;text-align:center;" class="muted">No points below 90 safety score in this voyage. <button type="button" class="chip-btn active" id="btnResetRiskPts" style="margin-left:8px;">Show All Points</button></td></tr>`;
          const rb = document.getElementById('btnResetRiskPts');
          if (rb) rb.addEventListener('click', () => { st.riskOnlyPts = false; renderStreamTable(voy); document.getElementById('btnRiskOnly').classList.remove('active'); document.getElementById('btnRiskOnly').setAttribute('aria-pressed', 'false'); });
          st.secIds = { dep: null, mid: null, risk: null, arr: null, worstIdx: null };
          ['jumpDep','jumpMid','jumpRisk','jumpArr'].forEach(id => { document.getElementById(id).disabled = true; });
          return;
        }
        const frag = document.createDocumentFragment();
        let lastBannerKey = null;
        let inRiskRun = false;
        let secDep = null, secMid = null, secRisk = null, secArr = null;
        let worstScore = 101, worstRowId = null, hasRiskPt = false;

        shown.forEach((p, idx) => {
          const [tIso, lat, lon, sog, brg, dtS, score, flag, phase] = p;
          const origIdx = raw.indexOf(p);
          const datePart = tIso.slice(0, 10);
          const timePart = tIso.slice(11, 19);
          const isRisk = score < 90;

          let bannerKey = '';
          let bannerLabel = '';
          let badgeText = '';
          let badgeCls = 'pill-info';

          if (phase === 0) {
            bannerKey = `DEP-${datePart}`;
            bannerLabel = `VOYAGE START · ${voy.origin.toUpperCase()}`;
            badgeText = 'DEPARTURE';
            badgeCls = 'pill-warn';
          } else if (phase === 3) {
            bannerKey = `ARR-${datePart}`;
            bannerLabel = `VOYAGE END · ${voy.dest.toUpperCase()}`;
            badgeText = 'ARRIVAL';
            badgeCls = 'pill-ok';
          } else if (isRisk && !inRiskRun) {
            bannerKey = `RISK-${datePart}-${flag}-${idx}`;
            bannerLabel = `RISK ONSET · ${flag} (SAFETY ${score.toFixed(1)})`;
            badgeText = score < 75 ? 'RISK <75' : 'RISK <90';
            badgeCls = score < 75 ? 'pill-hi' : 'pill-warn';
          } else if (!isRisk) {
            bannerKey = `TRANSIT-${datePart}`;
            bannerLabel = `OPEN SEA TRANSIT · ${voy.origin.toUpperCase()} → ${voy.dest.toUpperCase()}`;
            badgeText = 'OPEN SEA';
            badgeCls = 'pill-info';
          }
          inRiskRun = isRisk && phase === 1;

          if (bannerKey && bannerKey !== lastBannerKey) {
            lastBannerKey = bannerKey;
            const bTr = document.createElement('tr');
            const bId = `ms-${idx}`;
            bTr.className = 'milestone-row';
            bTr.id = bId;
            if (!secDep && phase === 0) secDep = bId;
            if (!secMid && phase === 1 && !isRisk) secMid = bId;
            if (!secRisk && isRisk) secRisk = bId;
            if (!secArr && phase === 3) secArr = bId;
            bTr.innerHTML = `<td colspan="7"><div class="milestone-flex"><div class="milestone-left"><span class="milestone-date">${esc(datePart)}</span><span class="muted">|</span><span class="milestone-label">${esc(bannerLabel)}</span></div><span class="pill ${badgeCls}">${esc(badgeText)}</span></div></td>`;
            frag.appendChild(bTr);
          }

          const tr = document.createElement('tr');
          tr.className = 'ping-row' + (origIdx === st.selPtIdx ? ' active' : '') + (score < 75 ? ' is-risk-hi' : (score < 90 ? ' is-risk-warn' : ''));
          tr.dataset.pidx = String(origIdx);
          if (score < 90) hasRiskPt = true;
          if (score < worstScore) { worstScore = score; worstRowId = origIdx; }
          tr.innerHTML = `<td><button type="button" class="ping-time-btn" aria-pressed="${origIdx === st.selPtIdx}">${esc(timePart)}</button></td><td class="num">${lat.toFixed(4)}</td><td class="num">${lon.toFixed(4)}</td><td class="num">${sog.toFixed(1)} kt</td><td class="num">${brg}°</td><td class="num">${dtS}s</td><td class="num"><span class="pill ${safetyPillClass(score)}">${score.toFixed(1)} · ${esc(flag)}</span></td>`;
          const selectRow = () => {
            st.selPtIdx = origIdx; st.wpId = null;
            tbody.querySelectorAll('.ping-row.active').forEach(x => { x.classList.remove('active'); const bt = x.querySelector('.ping-time-btn'); if (bt) bt.setAttribute('aria-pressed', 'false'); });
            tr.classList.add('active'); const bt = tr.querySelector('.ping-time-btn'); if (bt) bt.setAttribute('aria-pressed', 'true');
            if (core.viewMode === 'nomap') renderNoMap();
            else { const c = cameraForPoint(lat, lon, Math.max(core.camScale, 36000)); animateTo(c.x, c.y, c.scale, false); }
          };
          tr.addEventListener('mouseenter', () => { if (st.hoverPtIdx !== origIdx) { st.hoverPtIdx = origIdx; if (core.viewMode !== 'nomap') renderAll(); } });
          tr.addEventListener('mouseleave', () => { if (st.hoverPtIdx !== -1) { st.hoverPtIdx = -1; if (core.viewMode !== 'nomap') renderAll(); } });
          tr.addEventListener('click', selectRow);
          frag.appendChild(tr);
        });
        tbody.innerHTML = '';
        tbody.appendChild(frag);
        st.secIds = { dep: secDep, mid: secMid, risk: hasRiskPt && worstRowId !== null ? `pidx-${worstRowId}` : null, arr: secArr, worstIdx: hasRiskPt ? worstRowId : null };
        document.getElementById('jumpDep').disabled = !secDep;
        document.getElementById('jumpMid').disabled = !secMid;
        document.getElementById('jumpRisk').disabled = !hasRiskPt;
        document.getElementById('jumpArr').disabled = !secArr;
      }

      // Variant B (No Map): Synchronized Safety & Speed Profile Chart above Push-Stick Milestone Table
      function renderNoMap() {
        const el = document.getElementById('abStage'); if (!el) return;
        const voy = activeVoy();
        if (!voy || !(voy.stream || []).length) {
          el.innerHTML = `<div class="ab-scroll"><div class="empty-state"><strong>No completed voyage matches</strong><span>Clear Risk &lt;75 in the Inspector to inspect voyages.</span></div></div>`;
          return;
        }
        const raw = voy.stream, n = raw.length, isDay = core.theme === 'chart';
        const W = 880, H = 200, pL = 44, pR = 44, pT = 16, pB = 28;
        const xOf = i => pL + (n <= 1 ? 0.5 : i / (n - 1)) * (W - pL - pR);
        const yS = s => pT + (1 - Math.max(0, Math.min(100, s)) / 100) * (H - pT - pB);
        const maxSog = Math.max(25, ...raw.map(p => p[3]));
        const yK = k => pT + (1 - Math.min(maxSog, k) / maxSog) * (H - pT - pB);
        const safePath = raw.map((p, i) => `${i===0?'M':'L'}${xOf(i).toFixed(1)},${yS(p[6]).toFixed(1)}`).join(' ');
        const sogPath = raw.map((p, i) => `${i===0?'M':'L'}${xOf(i).toFixed(1)},${yK(p[3]).toFixed(1)}`).join(' ');
        const dots = raw.map((p, i) => (p[6] < 90 || i === st.selPtIdx)
          ? `<circle class="ab-vp" data-pidx="${i}" tabindex="0" role="button" aria-label="Point ${esc(p[0].slice(11,16))}Z safety ${p[6].toFixed(1)}" cx="${xOf(i).toFixed(1)}" cy="${yS(p[6]).toFixed(1)}" r="${i===st.selPtIdx?6.5:(p[6]<75?4.2:3.2)}" fill="${safetyColor(p[6], isDay)}" stroke="${i===st.selPtIdx?'var(--canvas-ring)':'var(--bg-surface)'}" stroke-width="1.6" style="cursor:pointer;"/>`
          : '').join('');
        el.innerHTML = `<div class="ab-subbar">
            <div class="ab-sub-left"><span class="ab-summary-txt">${esc(voy.voyage_id)} · ${esc(voy.origin)} → ${esc(voy.dest)}</span><span class="pill ${safetyPillClass(voy.min_safety??100)}">Min ${(voy.min_safety??100).toFixed(1)}</span><span class="pill pill-muted">${voy.distance_nm} NM · ${esc(voy.duration)}</span></div>
            <div class="ab-sub-right"><span class="muted" style="font-size:12px;">Heuristic only (not for underwriting) · Click a point to jump ledger</span></div>
          </div>
          <div class="ab-scroll">
            <div class="ab-surface" style="padding:10px 12px;">
              <svg class="ab-svg" viewBox="0 0 ${W} ${H}" role="group" aria-label="Safety score and speed profile over voyage">
                <rect x="${pL}" y="${yS(90)}" width="${W-pL-pR}" height="${yS(75)-yS(90)}" fill="#d97706" opacity="0.10"/>
                <rect x="${pL}" y="${yS(75)}" width="${W-pL-pR}" height="${yS(0)-yS(75)}" fill="#dc2626" opacity="0.12"/>
                <line x1="${pL}" y1="${yS(90)}" x2="${W-pR}" y2="${yS(90)}" stroke="var(--border-subtle)" stroke-dasharray="4 4"/>
                <line x1="${pL}" y1="${yS(75)}" x2="${W-pR}" y2="${yS(75)}" stroke="var(--border-subtle)" stroke-dasharray="4 4"/>
                <path d="${sogPath}" fill="none" stroke="${isDay?'#0369a1':'#38bdf8'}" stroke-width="1.6" opacity="0.72"/>
                <path d="${safePath}" fill="none" stroke="${isDay?'#0f2942':'#a78bfa'}" stroke-width="2.4"/>
                ${dots}
                <text x="6" y="${yS(100)+4}" fill="var(--text-muted)" font-size="12">100</text>
                <text x="12" y="${yS(75)+4}" fill="var(--text-muted)" font-size="12">75</text>
                <text x="18" y="${yS(0)}" fill="var(--text-muted)" font-size="12">0</text>
                <text x="${W-pR+6}" y="${yK(maxSog)+4}" fill="${isDay?'#0369a1':'#38bdf8'}" font-size="12">${maxSog.toFixed(0)}kt</text>
                <text x="${W-pR+6}" y="${yK(0)}" fill="${isDay?'#0369a1':'#38bdf8'}" font-size="12">0kt</text>
                <text x="${pL}" y="${H-8}" fill="var(--text-muted)" font-size="12" font-family="ui-monospace,Consolas,monospace">${esc(raw[0][0].slice(5,16).replace('T',' '))}Z</text>
                <text x="${W-pR}" y="${H-8}" text-anchor="end" fill="var(--text-muted)" font-size="12" font-family="ui-monospace,Consolas,monospace">${esc(raw[n-1][0].slice(5,16).replace('T',' '))}Z</text>
              </svg>
            </div>
          </div>`;
        el.querySelectorAll('.ab-vp').forEach(dot => {
          const go = () => {
            const idx = Number(dot.dataset.pidx);
            st.selPtIdx = idx;
            if (!st.streamOpen) { st.streamOpen = true; syncStreamChrome(); }
            const tbody = document.getElementById('streamTbody');
            tbody.querySelectorAll('.ping-row.active').forEach(x => { x.classList.remove('active'); const bt = x.querySelector('.ping-time-btn'); if (bt) bt.setAttribute('aria-pressed', 'false'); });
            const tr = tbody.querySelector(`tr[data-pidx="${idx}"]`);
            if (tr) { tr.classList.add('active'); const bt = tr.querySelector('.ping-time-btn'); if (bt) bt.setAttribute('aria-pressed', 'true'); tr.scrollIntoView({ behavior: REDUCED_MOTION ? 'auto' : 'smooth', block: 'center' }); }
            renderNoMap();
          };
          dot.addEventListener('click', go);
          dot.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
        });
      }

      function syncStreamChrome() {
        const panel = document.getElementById('voyStreamPanel');
        const btn = document.getElementById('btnToggleStream');
        panel.classList.toggle('collapsed', !st.streamOpen);
        document.body.classList.toggle('voy-stream-collapsed', !st.streamOpen);
        btn.textContent = st.streamOpen ? 'Hide Table' : 'Show Points';
        btn.classList.toggle('active', st.streamOpen);
        btn.setAttribute('aria-expanded', String(st.streamOpen));
        syncBottomBarOffsets();
        const onEnd = () => { panel.removeEventListener('transitionend', onEnd); syncBottomBarOffsets(); };
        panel.addEventListener('transitionend', onEnd);
        setTimeout(() => syncBottomBarOffsets(), 240);
      }

      function patchUI() {
        const list = vesselVoyages(st.imo);
        const voy = activeVoy();
        vSel.value = st.imo;
        document.getElementById('voyListTitle').textContent = `Completed — Newest First (${list.length})`;
        document.getElementById('btnVoyRiskFilter').classList.toggle('active', st.riskOnlyVoy);
        document.getElementById('btnVoyRiskFilter').setAttribute('aria-pressed', String(st.riskOnlyVoy));
        document.getElementById('btnRiskOnly').classList.toggle('active', st.riskOnlyPts);
        document.getElementById('btnRiskOnly').setAttribute('aria-pressed', String(st.riskOnlyPts));
        if (!voy) {
          document.getElementById('btnExportVoy').disabled = true;
          document.getElementById('btnFitVoy').disabled = true;
          document.getElementById('btnRiskOnly').disabled = true;
          document.getElementById('streamTitle').textContent = 'Voyage Points (0)';
          const sm = document.getElementById('streamMeta'); sm.textContent = '—'; sm.className = 'pill pill-muted';
          document.getElementById('drawerTitle').textContent = 'No Matching Voyages';
          document.getElementById('drawerSub').textContent = 'Clear Risk <75 filter to inspect this vessel';
          document.getElementById('kDist').textContent = '--'; document.getElementById('kSpd').textContent = '--';
          document.getElementById('kSafety').textContent = '--'; document.getElementById('kSafetySub').textContent = 'Min safety';
          document.getElementById('kPings').textContent = '0 pts'; document.getElementById('kDwell').textContent = '--';
          document.getElementById('kRiskPts').textContent = '0';
          const vnEmpty = document.getElementById('voyNotice'); if (vnEmpty) { vnEmpty.style.display = 'none'; vnEmpty.innerHTML = ''; }
          document.getElementById('voyList').innerHTML = `<div class="empty-state"><strong>No completed voyages &lt;75</strong><span>Clear Risk &lt;75 to show all legs for this vessel.</span><button type="button" class="chip-btn active" id="btnClrVoyRisk">Show All Completed</button></div>`;
          document.getElementById('btnClrVoyRisk').addEventListener('click', () => { st.riskOnlyVoy = false; patchUI(); fitView(false); });
          document.getElementById('wpList').innerHTML = '';
          document.getElementById('streamTbody').innerHTML = `<tr><td colspan="7" style="padding:18px;text-align:center;" class="muted">No voyage selected.</td></tr>`;
          ['jumpDep','jumpMid','jumpRisk','jumpArr'].forEach(id => { document.getElementById(id).disabled = true; });
          if (core.viewMode === 'nomap') renderNoMap();
          return;
        }
        st.gvid = voy.gvid;
        document.getElementById('btnExportVoy').disabled = false;
        document.getElementById('btnFitVoy').disabled = false;
        document.getElementById('btnRiskOnly').disabled = false;
        document.getElementById('drawerTitle').textContent = `${voy.origin} → ${voy.dest}`;
        document.getElementById('drawerSub').textContent = `${voy.vessel} · ${voy.voyage_id} · ${voy.duration}`;
        document.getElementById('kDist').textContent = `${voy.distance_nm} NM`;
        document.getElementById('kSpd').textContent = `${voy.avg_sog} avg / ${voy.max_sog} max kt`;
        document.getElementById('kSafety').textContent = `${(voy.min_safety ?? 100).toFixed(1)}`;
        document.getElementById('kSafety').style.color = safetyColor(voy.min_safety ?? 100, core.theme === 'chart');
        document.getElementById('kSafetySub').textContent = `Min safety (avg ${(voy.avg_safety ?? 100).toFixed(1)})`;
        document.getElementById('kPings').textContent = `${(voy.total_raw_pts || voy.ping_count).toLocaleString()} pts`;
        document.getElementById('kDwell').textContent = `Prior dwell ${voy.prior_dwell}`;
        document.getElementById('kRiskPts').textContent = String(voy.risk_pts ?? 0);

        const vnEl = document.getElementById('voyNotice');
        if (vnEl) {
          const notes = [];
          if (voy.op_variance) {
            notes.push(`<div><strong>On-Corridor Operational Delay (Benign)</strong> · ${esc(voy.op_variance.summary)} — Zero dark gaps, spoofing, or corridor deviation.</div>`);
          }
          if ((voy.quarantined_pts || 0) > 0) {
            notes.push(`<div><strong>Track Hygiene</strong> · ${voy.quarantined_pts.toLocaleString()} ghost/spoof pings quarantined (raw burst ${voy.raw_distance_nm} NM → clean ${voy.distance_nm} NM).</div>`);
          }
          if (notes.length) { vnEl.innerHTML = notes.join(''); vnEl.style.display = 'block'; }
          else { vnEl.innerHTML = ''; vnEl.style.display = 'none'; }
        }

        const vEl = document.getElementById('voyList'); vEl.innerHTML = '';
        list.forEach(v => {
          const b = document.createElement('button'); b.type = 'button'; b.className = 'row-btn' + (v.gvid === st.gvid ? ' active' : '');
          b.setAttribute('aria-pressed', String(v.gvid === st.gvid));
          const minS = v.min_safety ?? 100;
          const badge = minS < 75
            ? `<span class="pill pill-hi">Risk ${minS.toFixed(0)}</span>`
            : (v.op_variance ? `<span class="pill pill-info">Delay · Benign</span>` : `<span class="pill pill-ok">${v.distance_nm} NM</span>`);
          b.innerHTML = `<span class="row-main"><span class="row-name">${esc(v.voyage_id)} · ${esc(v.origin)} → ${esc(v.dest)}</span><span class="row-sub">${esc(v.dep_utc.slice(0,16).replace('T',' '))}Z · ${esc(v.duration)}</span></span>${badge}`;
          b.addEventListener('click', () => { st.gvid = v.gvid; st.wpId = null; st.selPtIdx = -1; patchUI(); if (core.viewMode !== 'nomap') fitView(false); });
          vEl.appendChild(b);
        });
        const wpEl = document.getElementById('wpList'); wpEl.innerHTML = '';
        voy.waypoints.forEach(wp => {
          const b = document.createElement('button'); b.type = 'button'; b.className = 'row-btn' + (st.wpId === wp.id ? ' active' : '');
          b.setAttribute('aria-pressed', String(st.wpId === wp.id));
          b.innerHTML = `<span class="row-main"><span class="row-name">${esc(wp.id)} · ${esc(wp.name)}</span><span class="row-sub">${esc(wp.t.slice(5,16).replace('T',' '))}Z · Safety ${(wp.safety ?? 100).toFixed(0)}</span></span><span class="pill pill-info">${wp.sog} kt</span>`;
          b.addEventListener('click', () => {
            st.wpId = wp.id; st.selPtIdx = -1; patchUI();
            if (core.viewMode !== 'nomap') { const c = cameraForBounds(wp.lat - wp.span * 0.45, wp.lat + wp.span * 0.45, wp.lon - wp.span * 0.65, wp.lon + wp.span * 0.65, 0.14); animateTo(c.x, c.y, c.scale, false); }
          });
          wpEl.appendChild(b);
        });
        renderStreamTable(voy);
        syncStreamChrome();
        if (core.viewMode === 'nomap') renderNoMap();
      }
      function updateLegend() {
        const isDay = core.theme === 'chart';
        legendEl.innerHTML = [
          `<span class="lg-item"><i class="lg-dot" style="background:${isDay?'#0f2942':'#a78bfa'}"></i>Safety ≥90</span>`,
          `<span class="lg-item"><i class="lg-dot" style="background:${isDay?'#b45309':'#f59e0b'}"></i>Safety 75–89</span>`,
          `<span class="lg-item"><i class="lg-dot" style="background:${isDay?'#b91c1c':'#ef4444'}"></i>Safety &lt;75</span>`,
          `<span class="lg-item"><i class="lg-dot" style="background:${isDay?'#9a3412':'#f5b963'};border-radius:50%"></i>Selected Point</span>`,
        ].join('');
        legendEl.classList.remove('hidden');
        syncStreamChrome();
      }
      function fitView(instant = false) {
        const voy = activeVoy();
        if (!voy || !voy.pts.length) { const c = cameraForBounds(33.1, 35.65, 126.2, 135.8, 0.08); animateTo(c.x, c.y, c.scale, instant); return; }
        let mnLa = 90, mxLa = -90, mnLo = 180, mxLo = -180;
        for (const pt of voy.pts) { mnLa = Math.min(mnLa, pt[0]); mxLa = Math.max(mxLa, pt[0]); mnLo = Math.min(mnLo, pt[1]); mxLo = Math.max(mxLo, pt[1]); }
        const c = cameraForBounds(mnLa - 0.18, mxLa + 0.18, mnLo - 0.24, mxLo + 0.24, 0.12);
        animateTo(c.x, c.y, c.scale, instant);
      }
      function renderAll() {
        const _rt0 = performance.now();
        ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        const place = createLabelPlacer();
        // FULL GLOBAL MAP (no scopeBbox clip, zero East Asian square box!)
        drawBaseMap({ placeLabel: place });
        const voy = activeVoy(), isDay = core.theme === 'chart', ringCol = cssVar('--canvas-ring'), textPri = cssVar('--text-primary');
        if (voy && voy.pts.length > 1) {
          ctx.lineCap = 'round'; ctx.lineJoin = 'round';
          // Draw risk-colored segments (safe = accent, 75-89 = amber, <75 = crimson)
          for (let i = 1; i < voy.pts.length; i++) {
            const p0 = voy.pts[i - 1], p1 = voy.pts[i];
            const segS = Math.min(p0[2] ?? 100, p1[2] ?? 100);
            ctx.beginPath();
            ctx.moveTo(projX(lonToX(p0[1])), projY(latToY(p0[0])));
            ctx.lineTo(projX(lonToX(p1[1])), projY(latToY(p1[0])));
            ctx.strokeStyle = safetyColor(segS, isDay);
            ctx.lineWidth = segS < 75 ? 4.2 : 3.1;
            ctx.stroke();
          }
          // Subtle point ticks for stream points when zoomed in
          const raw = voy.stream || [];
          if (core.camScale >= 12000) {
            for (let i = 0; i < raw.length; i++) {
              const p = raw[i];
              const px = projX(lonToX(p[2])), py = projY(latToY(p[1]));
              ctx.beginPath(); ctx.arc(px, py, p[6] < 75 ? 3.5 : 2.3, 0, Math.PI * 2);
              ctx.fillStyle = safetyColor(p[6], isDay); ctx.fill();
            }
          }
          for (const wp of voy.waypoints) {
            const wx = projX(lonToX(wp.lon)), wy = projY(latToY(wp.lat)), act = st.wpId === wp.id || st.hoverWp === wp.id;
            ctx.beginPath(); ctx.arc(wx, wy, act ? 8.5 : 5.5, 0, Math.PI * 2);
            ctx.fillStyle = act ? cssVar('--brand-primary') : cssVar('--bg-surface');
            ctx.strokeStyle = act ? ringCol : cssVar('--brand-primary'); ctx.lineWidth = 2.2; ctx.fill(); ctx.stroke();
            place(`${wp.id} ${wp.name}`, wx + 10, wy - 7, textPri, '700 12px ui-sans-serif, system-ui, sans-serif');
          }
          // Highlight selected / hovered stream point from Push-Stick table
          const hiIdx = st.hoverPtIdx >= 0 ? st.hoverPtIdx : st.selPtIdx;
          if (hiIdx >= 0 && raw[hiIdx]) {
            const hp = raw[hiIdx], hx = projX(lonToX(hp[2])), hy = projY(latToY(hp[1]));
            ctx.beginPath(); ctx.arc(hx, hy, 11, 0, Math.PI * 2);
            ctx.strokeStyle = ringCol; ctx.lineWidth = 2.2; ctx.stroke();
            ctx.beginPath(); ctx.arc(hx, hy, 6, 0, Math.PI * 2);
            ctx.fillStyle = safetyColor(hp[6], isDay); ctx.strokeStyle = cssVar('--map-sea'); ctx.lineWidth = 2; ctx.fill(); ctx.stroke();
            place(`${hp[0].slice(11,16)}Z · Safety ${hp[6].toFixed(1)}`, hx + 13, hy + 4, textPri, '700 12px ui-sans-serif, system-ui, sans-serif');
          }
        }
        ctx.restore();
        finishRenderPerf(_rt0);
      }
      function nearestStreamPt(sx, sy) {
        const voy = activeVoy(), raw = (voy && voy.stream) || [];
        let best = -1, bd = 14;
        for (let i = 0; i < raw.length; i++) {
          const d = Math.hypot(projX(lonToX(raw[i][2])) - sx, projY(latToY(raw[i][1])) - sy);
          if (d < bd) { bd = d; best = i; }
        }
        return best;
      }
      function onCanvasHover(sx, sy) {
        const voy = activeVoy(); if (!voy) { tooltipEl.style.display = 'none'; return; }
        let bestWp = null, bd = 15;
        for (const wp of voy.waypoints) { const d = Math.hypot(projX(lonToX(wp.lon)) - sx, projY(latToY(wp.lat)) - sy); if (d < bd) { bd = d; bestWp = wp; } }
        const pIdx = bestWp ? -1 : nearestStreamPt(sx, sy);
        canvas.classList.toggle('is-hovering', !!bestWp || pIdx >= 0);
        if (!bestWp && pIdx < 0) {
          tooltipEl.style.display = 'none';
          if (st.hoverWp || st.hoverPtIdx !== -1) { st.hoverWp = null; st.hoverPtIdx = -1; renderAll(); }
          return;
        }
        tooltipEl.style.display = 'block';
        tooltipEl.style.left = Math.max(8, Math.min(viewW - drawerOcc() - 224, sx + 14)) + 'px';
        tooltipEl.style.top = Math.max(8, Math.min(viewH - bottomOcc() - 96, sy - 10)) + 'px';
        if (bestWp) {
          tooltipEl.innerHTML = `<div style="font-weight:700;">${esc(bestWp.id)} · ${esc(bestWp.name)}</div><div class="muted">${esc(bestWp.t.slice(0,16).replace('T',' '))}Z</div><div class="mono">${bestWp.sog} kt · Safety ${(bestWp.safety??100).toFixed(1)}</div>`;
          if (st.hoverWp !== bestWp.id || st.hoverPtIdx !== -1) { st.hoverWp = bestWp.id; st.hoverPtIdx = -1; renderAll(); }
        } else {
          const p = voy.stream[pIdx];
          tooltipEl.innerHTML = `<div class="mono" style="font-weight:700;">${esc(p[0].slice(0,19).replace('T',' '))}Z</div><div>${p[3].toFixed(1)} kt · ${p[4]}° · &Delta;t ${p[5]}s</div><div class="mono">Safety ${p[6].toFixed(1)} (${esc(p[7])})</div>`;
          if (st.hoverPtIdx !== pIdx || st.hoverWp) { st.hoverPtIdx = pIdx; st.hoverWp = null; renderAll(); }
        }
      }
      function onCanvasLeave() { if (st.hoverWp || st.hoverPtIdx !== -1) { st.hoverWp = null; st.hoverPtIdx = -1; renderAll(); } }
      function onCanvasClick(sx, sy) {
        const voy = activeVoy(); if (!voy) return;
        const pIdx = nearestStreamPt(sx, sy);
        if (pIdx >= 0) {
          if (st.riskOnlyPts && (voy.stream[pIdx][6] >= 90)) { st.riskOnlyPts = false; renderStreamTable(voy); document.getElementById('btnRiskOnly').classList.remove('active'); document.getElementById('btnRiskOnly').setAttribute('aria-pressed', 'false'); }
          st.selPtIdx = pIdx; st.wpId = null;
          if (!st.streamOpen) { st.streamOpen = true; syncStreamChrome(); }
          const tbody = document.getElementById('streamTbody');
          tbody.querySelectorAll('.ping-row.active').forEach(x => { x.classList.remove('active'); const bt = x.querySelector('.ping-time-btn'); if (bt) bt.setAttribute('aria-pressed', 'false'); });
          const tr = tbody.querySelector(`tr[data-pidx="${pIdx}"]`);
          if (tr) { tr.classList.add('active'); const bt = tr.querySelector('.ping-time-btn'); if (bt) bt.setAttribute('aria-pressed', 'true'); tr.scrollIntoView({ behavior: REDUCED_MOTION ? 'auto' : 'smooth', block: 'center' }); }
          renderAll(); return;
        }
        let best = null, bd = 16;
        for (const wp of voy.waypoints) { const d = Math.hypot(projX(lonToX(wp.lon)) - sx, projY(latToY(wp.lat)) - sy); if (d < bd) { bd = d; best = wp; } }
        if (best) { st.wpId = best.id; patchUI(); const c = cameraForBounds(best.lat - best.span * 0.45, best.lat + best.span * 0.45, best.lon - best.span * 0.65, best.lon + best.span * 0.65, 0.14); animateTo(c.x, c.y, c.scale, false); }
      }
      function jumpToSection(key) {
        if (!st.streamOpen) { st.streamOpen = true; syncStreamChrome(); }
        const scroll = document.getElementById('streamScroll');
        const id = st.secIds[key];
        if (id && id.startsWith('pidx-')) {
          const idx = id.slice(5);
          const tr = document.querySelector(`#streamTbody tr[data-pidx="${idx}"]`);
          if (tr) tr.scrollIntoView({ behavior: REDUCED_MOTION ? 'auto' : 'smooth', block: 'center' });
          return;
        }
        const target = id ? document.getElementById(id) : null;
        if (target && scroll) scroll.scrollTo({ top: Math.max(0, target.offsetTop - 32), behavior: REDUCED_MOTION ? 'auto' : 'smooth' });
      }
      document.getElementById('jumpDep').addEventListener('click', () => jumpToSection('dep'));
      document.getElementById('jumpMid').addEventListener('click', () => jumpToSection('mid'));
      document.getElementById('jumpRisk').addEventListener('click', () => {
        if (st.secIds.worstIdx !== null && st.secIds.worstIdx >= 0) {
          const voy = activeVoy(), p = voy && voy.stream[st.secIds.worstIdx];
          if (p) {
            st.selPtIdx = st.secIds.worstIdx;
            const tbody = document.getElementById('streamTbody');
            tbody.querySelectorAll('.ping-row.active').forEach(x => { x.classList.remove('active'); const bt = x.querySelector('.ping-time-btn'); if (bt) bt.setAttribute('aria-pressed', 'false'); });
            const tr = tbody.querySelector(`tr[data-pidx="${st.selPtIdx}"]`);
            if (tr) { tr.classList.add('active'); const bt = tr.querySelector('.ping-time-btn'); if (bt) bt.setAttribute('aria-pressed', 'true'); }
            if (core.viewMode === 'nomap') renderNoMap();
            else { const c = cameraForPoint(p[1], p[2], Math.max(core.camScale, 32000)); animateTo(c.x, c.y, c.scale, false); }
          }
        }
        jumpToSection('risk');
      });
      document.getElementById('jumpArr').addEventListener('click', () => jumpToSection('arr'));
      document.getElementById('btnRiskOnly').addEventListener('click', () => { st.riskOnlyPts = !st.riskOnlyPts; renderStreamTable(activeVoy()); document.getElementById('btnRiskOnly').classList.toggle('active', st.riskOnlyPts); document.getElementById('btnRiskOnly').setAttribute('aria-pressed', String(st.riskOnlyPts)); });
      document.getElementById('btnVoyRiskFilter').addEventListener('click', () => { st.riskOnlyVoy = !st.riskOnlyVoy; st.gvid = null; st.selPtIdx = -1; patchUI(); fitView(false); });
      document.getElementById('btnToggleStream').addEventListener('click', () => { st.streamOpen = !st.streamOpen; syncStreamChrome(); renderAll(); });
      vSel.addEventListener('change', () => { st.imo = vSel.value; st.gvid = null; st.wpId = null; st.selPtIdx = -1; patchUI(); fitView(false); });
      document.getElementById('btnFitVoy').addEventListener('click', () => { st.wpId = null; st.selPtIdx = -1; patchUI(); fitView(false); });
      function onEscape() {
        if (st.selPtIdx >= 0 || st.wpId) { st.selPtIdx = -1; st.wpId = null; patchUI(); renderAll(); toast('Point selection cleared'); }
        else if (st.riskOnlyVoy) { st.riskOnlyVoy = false; patchUI(); fitView(false); toast('Showing all completed voyages'); }
      }
      document.getElementById('btnExportVoy').addEventListener('click', () => {
        const voy = activeVoy(); if (!voy) return;
        downloadCsv(`${voy.voyage_id}_points_safety.csv`, ['UTC','Lat','Lon','CalcSOG_kt','CalcBrg_deg','DeltaTime_s','SafetyScore','Flag','Phase'],
          (voy.stream || []).map(p => [p[0], p[1], p[2], p[3], p[4], p[5], p[6], p[7], p[8]===0?'DEPARTURE':(p[8]===3?'ARRIVAL':'TRANSIT')]));
      });
      initChrome(); updateLegend(); patchUI(); resize(true);
    """
    return wrap_page(tab=TABS[2], toolbar_extra=tb, stage_extra=stage_extra, drawer_html=drawer, tab_js=js)


# ---------------------------------------------------------------------------
# TAB 4: Corridor Summary — Exaggerated Volume & Starboard TSS Anti-Stacking
# ---------------------------------------------------------------------------
def build_tab_04() -> str:
    tb = """<span class="tb-divider map-only-ctrl" aria-hidden="true"></span>
          <button type="button" class="tb-btn active map-only-ctrl" id="btnSepLanes" aria-pressed="true" title="Offset opposing and overlapping lanes laterally">Separate Lanes</button>
          <button type="button" class="tb-btn map-only-ctrl" id="btnPairOnly" aria-pressed="false" title="Show only the selected corridor pair (A↔B)">Focus Pair</button>"""
    drawer = """<section class="sec">
              <div class="metric-grid">
                <div class="metric"><div class="metric-v" id="kCnt">--</div><div class="metric-l">Voyages on lane</div></div>
                <div class="metric"><div class="metric-v" id="kSpd">--</div><div class="metric-l">Average speed</div></div>
                <div class="metric"><div class="metric-v" id="kDist">--</div><div class="metric-l">Avg distance</div></div>
                <div class="metric"><div class="metric-v" id="kDwell">--</div><div class="metric-l">Avg prior dwell</div></div>
              </div>
              <button type="button" class="cta-btn" id="btnJumpVoy">Inspect Voyage on This Lane</button>
              <button type="button" class="cta-btn cta-secondary" id="btnExportCor">Export Lanes CSV</button>
              <div class="meta-line muted" id="jumpNote" style="display:none;"></div>
            </section>
            <section class="sec">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                <h3 class="sec-title" id="corListTitle">Active Lanes</h3>
                <select class="drawer-select" id="sortSel" style="width:auto;" aria-label="Sort corridors">
                  <option value="voyages">Volume</option>
                  <option value="nm">Distance</option>
                  <option value="sog">Speed</option>
                  <option value="dwell">Dwell</option>
                </select>
              </div>
              <div class="list-stack list-scroll" style="max-height:330px;" id="corList"></div>
            </section>"""
    js = r"""
      const CDATA = STORE.corridors;
      if (!CDATA) { initChrome(); resize(true); showMissingDataError('corridors.data.js'); return; }
      setBrandAsOf(CDATA.as_of_utc);
      const st = { key: CDATA.corridors[0]?.key || null, hoverKey: null, sortBy: 'voyages', separate: true, pairOnly: false };
      document.getElementById('corListTitle').textContent = `Active Lanes (${CDATA.corridors.length})`;
      document.getElementById('btnExportCor').textContent = `Export ${CDATA.corridors.length} Lanes CSV`;

      // Canonical sorted port-pair key so A→B and B→A share a distinct hue family while fanning apart
      const PAIR_PAL_DARK = ['#38bdf8','#f5b963','#a78bfa','#34d399','#fb7185','#2dd4bf','#f97316','#60a5fa','#facc15'];
      const PAIR_PAL_DAY  = ['#0369a1','#b45309','#6d28d9','#047857','#be123c','#0f766e','#c2410c','#1d4ed8','#a16207'];
      function pairKey(c) { return [c.origin_id, c.dest_id].sort().join('|'); }
      const pairKeys = Array.from(new Set(CDATA.corridors.map(pairKey))).sort();
      const pairSlotMap = new Map();
      pairKeys.forEach((pk, idx) => pairSlotMap.set(pk, idx));
      function laneColor(c) {
        const pal = core.theme === 'chart' ? PAIR_PAL_DAY : PAIR_PAL_DARK;
        return pal[pairSlotMap.get(pairKey(c)) % pal.length];
      }
      function fanSlot(c) {
        const idx = pairSlotMap.get(pairKey(c)) || 0;
        const mid = (pairKeys.length - 1) * 0.5;
        return (idx - mid) * 0.45;
      }
      function maxVoy() { return Math.max(1, ...CDATA.corridors.map(c => c.voyage_count)); }
      // Exaggerated power-curve volume width: 2.2 px (1 voyage) -> 16.2 px (max volume)
      function laneWidth(c, mx) {
        return 2.2 + Math.pow(c.voyage_count / mx, 0.72) * 14.0;
      }
      // Screen-space starboard TSS offset + multi-trunk fan separation (tapers smoothly to ports at ends)
      function buildOffsetScreenPts(c, w, fSlot) {
        const raw = c.pts.map(p => [projX(lonToX(p[1])), projY(latToY(p[0]))]);
        if (!st.separate || raw.length < 2) return raw;
        const n = raw.length;
        const out = new Array(n);
        for (let i = 0; i < n; i++) {
          const pPrev = raw[Math.max(0, i - 1)];
          const pNext = raw[Math.min(n - 1, i + 1)];
          const dx = pNext[0] - pPrev[0], dy = pNext[1] - pPrev[1];
          const len = Math.hypot(dx, dy) || 1;
          // Starboard normal (+90 deg to forward motion vector in screen coords)
          const nx = -dy / len, ny = dx / len;
          const t = i / (n - 1);
          const taper = Math.sin(Math.PI * t);
          const off = (7.5 + w * 0.46 + fSlot * 5.2) * taper;
          out[i] = [raw[i][0] + nx * off, raw[i][1] + ny * off];
        }
        return out;
      }
      function drawChevronAt(pts, frac, size, fillCol, casingCol) {
        if (pts.length < 2) return;
        const idx = Math.max(1, Math.min(pts.length - 1, Math.round(frac * (pts.length - 1))));
        const p0 = pts[idx - 1], p1 = pts[idx];
        const ang = Math.atan2(p1[1] - p0[1], p1[0] - p0[0]);
        ctx.save(); ctx.translate(p1[0], p1[1]); ctx.rotate(ang);
        ctx.beginPath(); ctx.moveTo(size * 1.1, 0); ctx.lineTo(-size * 0.75, -size * 0.72); ctx.lineTo(-size * 0.3, 0); ctx.lineTo(-size * 0.75, size * 0.72); ctx.closePath();
        ctx.fillStyle = fillCol; ctx.strokeStyle = casingCol; ctx.lineWidth = 1.6; ctx.fill(); ctx.stroke();
        ctx.restore();
      }
      function visibleCorridors() {
        const sel = CDATA.corridors.find(c => c.key === st.key);
        if (st.pairOnly && sel) {
          const pk = pairKey(sel);
          return CDATA.corridors.filter(c => pairKey(c) === pk);
        }
        return CDATA.corridors;
      }
      function sorted() {
        const arr = CDATA.corridors.slice();
        if (st.sortBy === 'nm') arr.sort((a,b) => b.avg_nm - a.avg_nm);
        else if (st.sortBy === 'sog') arr.sort((a,b) => b.avg_sog - a.avg_sog);
        else if (st.sortBy === 'dwell') arr.sort((a,b) => b.avg_dwell_h - a.avg_dwell_h);
        else arr.sort((a,b) => b.voyage_count - a.voyage_count);
        return arr;
      }
      function patchUI() {
        const sel = CDATA.corridors.find(c => c.key === st.key) || CDATA.corridors[0];
        if (sel) st.key = sel.key;
        document.getElementById('drawerTitle').textContent = sel ? sel.label : 'Corridors';
        document.getElementById('drawerSub').textContent = sel ? `${sel.unique_vessels} hull(s) · ${sel.total_nm.toLocaleString()} NM total` : '';
        document.getElementById('kCnt').textContent = sel ? String(sel.voyage_count) : '--';
        document.getElementById('kSpd').textContent = sel ? `${sel.avg_sog} kt` : '--';
        document.getElementById('kDist').textContent = sel ? `${sel.avg_nm} NM` : '--';
        document.getElementById('kDwell').textContent = sel ? `${sel.avg_dwell_h} h` : '--';
        document.getElementById('btnSepLanes').classList.toggle('active', st.separate);
        document.getElementById('btnSepLanes').setAttribute('aria-pressed', String(st.separate));
        document.getElementById('btnPairOnly').classList.toggle('active', st.pairOnly);
        document.getElementById('btnPairOnly').setAttribute('aria-pressed', String(st.pairOnly));

        const matchKey = sel ? `${sel.origin_id}->${sel.dest_id}` : '';
        const exact = CDATA.sampled_voyage_map && CDATA.sampled_voyage_map[matchKey];
        const jBtn = document.getElementById('btnJumpVoy'), jNote = document.getElementById('jumpNote');
        if (exact) {
          jBtn.disabled = false;
          jBtn.dataset.href = `../03_voyage_history/index.html?imo=${encodeURIComponent(exact.imo)}&gvid=${encodeURIComponent(exact.gvid)}&from=corridors`;
          jBtn.textContent = `Inspect ${exact.voyage_id} on This Lane`;
          if (sel && (sel.quarantined_pings || 0) > 0) {
            jNote.style.display = 'block';
            jNote.textContent = `Clean NM · ${sel.quarantined_pings.toLocaleString()} ghost/spoof pings quarantined from lane rollups.`;
          } else {
            jNote.style.display = 'none';
          }
        } else {
          jBtn.disabled = true;
          jBtn.dataset.href = '';
          jBtn.textContent = 'No completed leg available';
          jNote.style.display = 'block'; jNote.textContent = 'No completed leg matches this lane up to current time.';
        }

        const mx = maxVoy();
        const listEl = document.getElementById('corList'); listEl.innerHTML = '';
        sorted().forEach(c => {
          const b = document.createElement('button'); b.type = 'button'; b.className = 'row-btn' + (c.key === st.key ? ' active' : '');
          b.dataset.key = c.key; b.setAttribute('aria-pressed', String(c.key === st.key));
          const pct = Math.max(6, Math.round((c.voyage_count / mx) * 100));
          const col = laneColor(c);
          b.innerHTML = `<div class="cor-row-inner"><div class="cor-row-top"><span class="row-main"><span class="row-name"><i class="swatch" style="background:${col};margin-right:6px;"></i>${esc(c.origin)} → ${esc(c.dest)}</span><span class="row-sub">${c.avg_nm} NM avg · ${c.avg_sog} kt</span></span><span class="pill pill-ok">${c.voyage_count}</span></div><div class="cor-vol-track"><div class="cor-vol-fill" style="width:${pct}%;background:${col};"></div></div></div>`;
          b.addEventListener('click', () => {
            st.key = c.key; patchUI();
            if (core.viewMode !== 'nomap' && c.pts.length >= 2) {
              let mnLa = 90, mxLa = -90, mnLo = 180, mxLo = -180;
              for (const [la, lo] of c.pts) { mnLa = Math.min(mnLa, la); mxLa = Math.max(mxLa, la); mnLo = Math.min(mnLo, lo); mxLo = Math.max(mxLo, lo); }
              const cam = cameraForBounds(mnLa - 0.2, mxLa + 0.2, mnLo - 0.25, mxLo + 0.25, 0.12);
              animateTo(cam.x, cam.y, cam.scale, false);
            } else renderAll();
          });
          listEl.appendChild(b);
        });
        if (core.viewMode === 'nomap') renderNoMap();
      }

      // Variant B (No Map): Interactive Origin × Destination Heatmap Matrix + Ranked Volume Bars
      let odMetric = 'voyages';
      function renderNoMap() {
        const el = document.getElementById('abStage'); if (!el) return;
        const ports = Array.from(new Set(CDATA.corridors.flatMap(c => [c.origin, c.dest])));
        const portTot = p => CDATA.corridors.reduce((a, c) => a + (c.origin === p || c.dest === p ? c.voyage_count : 0), 0);
        ports.sort((a, b) => portTot(b) - portTot(a));
        const byPair = new Map(CDATA.corridors.map(c => [c.origin + '|' + c.dest, c]));
        const getV = c => odMetric === 'nm' ? c.total_nm : (odMetric === 'sog' ? c.avg_sog : c.voyage_count);
        const mxV = Math.max(1, ...CDATA.corridors.map(getV));
        const isDay = core.theme === 'chart';
        const shortN = n => n.replace('Port of ', '').replace('Offshore Stop ', 'Off. ');
        const hdr = ports.map(p => `<th style="text-align:center;">${esc(shortN(p))}</th>`).join('');
        const bodyRows = ports.map(orig => {
          const cells = ports.map(dest => {
            const c = byPair.get(orig + '|' + dest);
            if (!c) return `<td style="text-align:center;" class="muted">—</td>`;
            const v = getV(c), r = Math.min(1, v / mxV), act = c.key === st.key;
            // Opaque 4-step WCAG AA+ (>=5.4:1) color ramp across Dark & Daylight
            const bg = isDay
              ? (r > 0.72 ? '#0c4a6e' : (r > 0.42 ? '#0369a1' : (r > 0.18 ? '#bae6fd' : '#e0f2fe')))
              : (r > 0.72 ? '#38bdf8' : (r > 0.42 ? '#0369a1' : (r > 0.18 ? '#1e3a5f' : '#17253d')));
            const fg = isDay
              ? (r > 0.42 ? '#ffffff' : '#0c4a6e')
              : (r > 0.72 ? '#0a1220' : '#f1f5f9');
            const txt = odMetric === 'nm' ? Math.round(v).toLocaleString() : (odMetric === 'sog' ? v.toFixed(1) : String(v));
            return `<td style="padding:4px;"><button type="button" class="od-cell-btn${act?' active':''}" data-key="${esc(c.key)}" aria-pressed="${act}" style="background:${bg};color:${fg};" title="${esc(c.label)}: ${c.voyage_count} voy · ${c.total_nm.toLocaleString()} NM · ${c.avg_sog} kt">${txt}</button></td>`;
          }).join('');
          return `<tr><th style="white-space:nowrap;text-align:left;padding:6px 10px;background:var(--bg-toolbar);color:var(--text-primary);">${esc(shortN(orig))}</th>${cells}</tr>`;
        }).join('');
        const totVoy = CDATA.corridors.reduce((a, c) => a + c.voyage_count, 0);
        const mxBar = Math.max(1, ...sorted().map(getV));
        const rankHtml = sorted().map(c => {
          const v = getV(c), pct = Math.max(4, Math.round((v / mxBar) * 100));
          const txt = odMetric === 'nm' ? `${Math.round(v).toLocaleString()} NM` : (odMetric === 'sog' ? `${v.toFixed(1)} kt` : `${v} voy`);
          return `<button type="button" class="rank-row${c.key===st.key?' active':''}" data-key="${esc(c.key)}" aria-pressed="${c.key===st.key}"><span class="rank-lbl">${esc(c.origin)} → ${esc(c.dest)}</span><div class="ab-bar-track"><div class="ab-bar-fill" style="width:${pct}%;background:${laneColor(c)};"></div></div><span class="rank-val">${txt}</span></button>`;
        }).join('');
        const nmNote = (odMetric === 'nm' && (CDATA.quarantined_pings || 0) > 0)
          ? `<span class="pill pill-ok" title="Ghost and spoofed pings were quarantined before computing corridor nautical miles">Clean NM · ${CDATA.quarantined_pings.toLocaleString()} pings quarantined</span>`
          : '';
        el.innerHTML = `<div class="ab-subbar">
            <div class="ab-sub-left"><span class="ab-summary-txt">Origin × Destination Matrix</span><span class="pill pill-info">${CDATA.corridors.length} Lanes · ${totVoy} Voyages</span>${nmNote}</div>
            <div class="ab-sub-right" role="group" aria-label="Matrix metric">
              <button type="button" class="chip-btn${odMetric==='voyages'?' active':''}" data-odm="voyages" aria-pressed="${odMetric==='voyages'}">Voyages</button>
              <button type="button" class="chip-btn${odMetric==='nm'?' active':''}" data-odm="nm" aria-pressed="${odMetric==='nm'}">Total NM</button>
              <button type="button" class="chip-btn${odMetric==='sog'?' active':''}" data-odm="sog" aria-pressed="${odMetric==='sog'}">Avg Speed</button>
            </div>
          </div>
          <div class="ab-scroll">
            <div class="ab-table-wrap"><table class="ab-table"><thead><tr><th>Origin \\ Dest</th>${hdr}</tr></thead><tbody>${bodyRows}</tbody></table></div>
            <div class="ab-surface"><div class="ab-sec-head"><h3 class="ab-sec-title">Ranked Lane Comparison</h3><span class="muted" style="font-size:12px;">Click any cell or bar to inspect</span></div><div style="display:flex;flex-direction:column;gap:3px;padding-top:6px;">${rankHtml}</div></div>
          </div>`;
        el.querySelectorAll('[data-odm]').forEach(b => b.addEventListener('click', () => { odMetric = b.dataset.odm; renderNoMap(); }));
        el.querySelectorAll('[data-key]').forEach(b => b.addEventListener('click', () => {
          st.key = b.dataset.key; patchUI();
          const rn = document.querySelector(`#corList .row-btn[data-key="${CSS.escape(st.key)}"]`);
          if (rn) rn.scrollIntoView({ block: 'nearest' });
        }));
      }
      function updateLegend() {
        const isDay = core.theme === 'chart';
        legendEl.innerHTML = [
          `<span class="lg-item"><i class="lg-dot" style="background:var(--brand-primary);height:3px;width:14px;"></i>1–3 voy</span>`,
          `<span class="lg-item"><i class="lg-dot" style="background:var(--brand-primary);height:7px;width:14px;"></i>10+ voy</span>`,
          `<span class="lg-item"><i class="lg-dot" style="background:var(--brand-primary);height:12px;width:14px;"></i>25+ voy</span>`,
          `<span class="lg-item"><i class="lg-dot" style="background:${isDay?'#15803d':'#22c55e'};border-radius:50%"></i>Origin</span>`,
          `<span class="lg-item"><i class="lg-dot" style="background:${isDay?'#b91c1c':'#ef4444'};border-radius:50%"></i>Dest</span>`,
        ].join('');
        legendEl.classList.remove('hidden');
      }
      function fitView(instant = false) { const c = cameraForBounds(33.15, 35.65, 126.2, 135.8, 0.08); animateTo(c.x, c.y, c.scale, instant); }
      function segDist(px, py, x1, y1, x2, y2) {
        const dx = x2 - x1, dy = y2 - y1, len2 = dx * dx + dy * dy;
        const t = len2 > 0 ? Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / len2)) : 0;
        return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
      }
      function hitCorridor(sx, sy) {
        const mx = maxVoy(), vis = visibleCorridors();
        let best = null, bd = 12;
        for (const c of vis) {
          if (c.pts.length < 2) continue;
          const w = laneWidth(c, mx);
          const pts = buildOffsetScreenPts(c, w, fanSlot(c));
          const tol = Math.max(10, w * 0.65);
          for (let i = 1; i < pts.length; i++) {
            const d = segDist(sx, sy, pts[i-1][0], pts[i-1][1], pts[i][0], pts[i][1]);
            if (d < tol && d < bd) { bd = d; best = c; }
          }
        }
        return best;
      }
      function renderAll() {
        const _rt0 = performance.now();
        ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        const place = createLabelPlacer();
        drawBaseMap({ placeLabel: place });
        const mx = maxVoy(), sea = cssVar('--map-sea'), isDay = core.theme === 'chart';
        const vis = visibleCorridors();
        const focusActive = !!st.hoverKey || st.pairOnly;
        // Draw heaviest unselected lanes FIRST so smaller lanes render cleanly on top
        const unselected = vis.filter(c => c.key !== st.key && c.pts.length >= 2).sort((a, b) => b.voyage_count - a.voyage_count);
        ctx.lineCap = 'round'; ctx.lineJoin = 'round';
        for (const c of unselected) {
          const hov = c.key === st.hoverKey;
          const w = laneWidth(c, mx);
          const pts = buildOffsetScreenPts(c, w, fanSlot(c));
          const col = laneColor(c);
          ctx.globalAlpha = hov ? 0.98 : (focusActive ? 0.28 : 0.72);
          ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]);
          for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
          ctx.strokeStyle = sea; ctx.lineWidth = w + 2.6; ctx.stroke();
          ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]);
          for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
          ctx.strokeStyle = hov ? cssVar('--brand-primary') : col; ctx.lineWidth = w; ctx.stroke();
          drawChevronAt(pts, 0.35, Math.max(5, Math.min(10, w * 0.65)), hov ? cssVar('--brand-primary') : col, sea);
          drawChevronAt(pts, 0.68, Math.max(5, Math.min(10, w * 0.65)), hov ? cssVar('--brand-primary') : col, sea);
        }
        ctx.globalAlpha = 1;
        const sel = vis.find(c => c.key === st.key);
        if (sel && sel.pts.length >= 2) {
          const w = laneWidth(sel, mx);
          const pts = buildOffsetScreenPts(sel, w, fanSlot(sel));
          const col = laneColor(sel);
          ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]);
          for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
          ctx.strokeStyle = sea; ctx.lineWidth = w + 4.4; ctx.stroke();
          ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]);
          for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
          ctx.strokeStyle = col; ctx.lineWidth = w; ctx.stroke();
          // Crisp highlight centerline on selected corridor
          ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]);
          for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
          ctx.strokeStyle = cssVar('--canvas-ring'); ctx.lineWidth = Math.max(1.4, w * 0.14); ctx.stroke();
          drawChevronAt(pts, 0.33, Math.max(7, Math.min(12, w * 0.72)), cssVar('--canvas-ring'), col);
          drawChevronAt(pts, 0.66, Math.max(7, Math.min(12, w * 0.72)), cssVar('--canvas-ring'), col);
          const mp = pts[Math.floor(pts.length / 2)];
          place(`${sel.voyage_count} voy`, mp[0] + 10, mp[1] - 10, cssVar('--text-primary'), '700 12px ui-sans-serif, system-ui, sans-serif');
          const op = pts[0], dp = pts[pts.length - 1];
          ctx.beginPath(); ctx.arc(op[0], op[1], 7, 0, Math.PI * 2); ctx.fillStyle = isDay ? '#15803d' : '#22c55e'; ctx.strokeStyle = sea; ctx.lineWidth = 2; ctx.fill(); ctx.stroke();
          ctx.beginPath(); ctx.arc(dp[0], dp[1], 7, 0, Math.PI * 2); ctx.fillStyle = isDay ? '#b91c1c' : '#ef4444'; ctx.strokeStyle = sea; ctx.lineWidth = 2; ctx.fill(); ctx.stroke();
        }
        ctx.restore();
        finishRenderPerf(_rt0);
      }
      function onCanvasHover(sx, sy) {
        const hit = hitCorridor(sx, sy);
        canvas.classList.toggle('is-hovering', !!hit);
        if (!hit) { tooltipEl.style.display = 'none'; if (st.hoverKey) { st.hoverKey = null; renderAll(); } return; }
        tooltipEl.style.display = 'block';
        tooltipEl.style.left = Math.max(8, Math.min(viewW - drawerOcc() - 224, sx + 14)) + 'px';
        tooltipEl.style.top = Math.max(8, Math.min(viewH - 110, sy - 10)) + 'px';
        tooltipEl.innerHTML = `<div style="font-weight:700;">${esc(hit.label)}</div><div class="muted">${hit.voyage_count} voyages · ${hit.avg_nm} NM avg · ${hit.avg_sog} kt</div>`;
        if (st.hoverKey !== hit.key) { st.hoverKey = hit.key; renderAll(); }
      }
      function onCanvasClick(sx, sy) {
        const hit = hitCorridor(sx, sy);
        if (hit) {
          st.key = hit.key; core.drawerOpen = true; applyChrome(); patchUI(); renderAll();
          const rn = document.querySelector(`#corList .row-btn[data-key="${CSS.escape(hit.key)}"]`);
          if (rn) rn.scrollIntoView({ block: 'nearest' });
        }
      }
      function onCanvasLeave() { if (st.hoverKey) { st.hoverKey = null; renderAll(); } }
      document.getElementById('btnSepLanes').addEventListener('click', () => { st.separate = !st.separate; patchUI(); renderAll(); });
      document.getElementById('btnPairOnly').addEventListener('click', () => { st.pairOnly = !st.pairOnly; patchUI(); renderAll(); });
      document.getElementById('btnJumpVoy').addEventListener('click', e => {
        const href = e.currentTarget.dataset.href;
        if (href) location.href = href;
      });
      document.getElementById('sortSel').addEventListener('change', e => { st.sortBy = e.target.value; patchUI(); });
      document.getElementById('btnExportCor').addEventListener('click', () => {
        downloadCsv('corridor_summary.csv', ['Origin','Destination','Voyages','UniqueHulls','TotalNM','AvgNM','AvgSpeed_kt','AvgPriorDwell_h'],
          sorted().map(c => [c.origin, c.dest, c.voyage_count, c.unique_vessels, c.total_nm, c.avg_nm, c.avg_sog, c.avg_dwell_h]));
      });
      initChrome(); updateLegend(); patchUI(); resize(true);
    """
    return wrap_page(tab=TABS[3], toolbar_extra=tb, stage_extra="", drawer_html=drawer, tab_js=js)


# ---------------------------------------------------------------------------
# TAB 5: Port Analytics (180d) — Global Seamless Map + 3-Tier Port Resolution
# ---------------------------------------------------------------------------
def build_tab_05() -> str:
    drawer = """<section class="sec">
              <div class="metric-grid">
                <div class="metric"><div class="metric-v" id="kCalls">--</div><div class="metric-l" id="kHulls">Calls</div></div>
                <div class="metric"><div class="metric-v" id="kMedDwell">--</div><div class="metric-l" id="kMeanDwell">Median dwell</div></div>
                <div class="metric"><div class="metric-v" id="kRadius">--</div><div class="metric-l">Geodesic radius</div></div>
                <div class="metric"><div class="metric-v" id="kSize">--</div><div class="metric-l" id="kShelter">Harbor size</div></div>
              </div>
              <div class="meta-line muted" id="kInfra">--</div>
              <button type="button" class="cta-btn cta-secondary" id="btnExportPorts">Export Ports CSV</button>
            </section>
            <section class="sec">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <h3 class="sec-title" id="portListTitle">Active Ports</h3>
                <select class="drawer-select" id="sortSel" style="width:auto;" aria-label="Sort ports">
                  <option value="calls">Calls</option>
                  <option value="dwell">Median Dwell</option>
                  <option value="name">Name</option>
                </select>
              </div>
              <div class="list-stack list-scroll" style="max-height:220px;" id="portList"></div>
            </section>
            <section class="sec">
              <h3 class="sec-title">Recent Port Calls</h3>
              <table class="mini-table">
                <thead><tr><th>Vessel</th><th>Arrival (UTC)</th><th>Dwell</th></tr></thead>
                <tbody id="callsBody"></tbody>
              </table>
            </section>"""
    js = r"""
      const PDATA = STORE.ports;
      const CDATA = STORE.corridors || { corridors: [], sampled_voyage_map: {} };
      if (!PDATA) { initChrome(); resize(true); showMissingDataError('ports.data.js'); return; }
      setBrandAsOf(PDATA.as_of_utc);
      const st = { pid: PDATA.ports[0]?.port_id || null, sortBy: 'calls', hoverPid: null, chordMetric: 'voyages', focusNode: null, focusPair: null };
      document.getElementById('portListTitle').textContent = `Active Ports (${PDATA.ports.length})`;
      document.getElementById('btnExportPorts').textContent = `Export ${PDATA.ports.length} Ports CSV`;

      function sorted() {
        const arr = PDATA.ports.slice();
        if (st.sortBy === 'dwell') arr.sort((a,b) => b.median_dwell_h - a.median_dwell_h);
        else if (st.sortBy === 'name') arr.sort((a,b) => a.name.localeCompare(b.name));
        else arr.sort((a,b) => b.calls - a.calls);
        return arr;
      }
      function statusMeta(ms) {
        if (ms === 'MATCHED_WPI') return { lbl: 'Verified NGA Port', pill: 'pill-ok', dark: '#22c55e', day: '#15803d', fDark: 'rgba(34,197,94,0.18)', fDay: 'rgba(21,128,61,0.16)' };
        if (ms === 'MATCHED_OSM') return { lbl: 'OSM Regional Port', pill: 'pill-info', dark: '#38bdf8', day: '#0369a1', fDark: 'rgba(56,189,248,0.18)', fDay: 'rgba(3,105,161,0.16)' };
        return { lbl: 'Offshore Stop', pill: 'pill-warn', dark: '#f59e0b', day: '#b45309', fDark: 'rgba(245,158,11,0.20)', fDay: 'rgba(180,83,9,0.16)' };
      }
      function patchUI() {
        const pt = PDATA.ports.find(p => p.port_id === st.pid) || PDATA.ports[0];
        st.pid = pt.port_id;
        const sm = statusMeta(pt.match_status);
        document.getElementById('drawerTitle').textContent = pt.name;
        document.getElementById('drawerSub').textContent = `${sm.lbl} · ${pt.country} (${pt.unlocode})`;
        document.getElementById('kCalls').textContent = String(pt.calls);
        document.getElementById('kHulls').textContent = `Calls · ${pt.hulls_imo} distinct IMO(s)`;
        document.getElementById('kMedDwell').textContent = `${pt.median_dwell_h} h`;
        document.getElementById('kMeanDwell').textContent = `Median (mean ${pt.mean_dwell_h} h)`;
        document.getElementById('kRadius').textContent = `${pt.radius_nm} NM`;
        document.getElementById('kSize').textContent = pt.harbor_size;
        document.getElementById('kShelter').textContent = `Shelter: ${pt.shelter}`;
        document.getElementById('kInfra').textContent = `Pilotage: ${pt.pilotage} · Tugs: ${pt.tugs} · Swell restriction: ${pt.swell_rest}`;

        const listEl = document.getElementById('portList'); listEl.innerHTML = '';
        sorted().forEach(p => {
          const b = document.createElement('button'); b.type = 'button'; b.className = 'row-btn' + (p.port_id === st.pid ? ' active' : '');
          b.dataset.pid = p.port_id; b.setAttribute('aria-pressed', String(p.port_id === st.pid));
          const pm = statusMeta(p.match_status);
          const subTxt = p.match_status === 'MATCHED_WPI' ? p.unlocode : (p.match_status === 'MATCHED_OSM' ? `${p.unlocode} · OSM` : 'Offshore Stop');
          b.innerHTML = `<span class="row-main"><span class="row-name">${esc(p.name)}</span><span class="row-sub">${esc(subTxt)}</span></span><span class="pill ${pm.pill}">${p.calls}</span>`;
          b.addEventListener('click', () => {
            st.pid = p.port_id;
            if (core.viewMode === 'nomap') { st.focusNode = p.port_id; st.focusPair = null; }
            patchUI();
            if (core.viewMode !== 'nomap') fitView(false);
          });
          listEl.appendChild(b);
        });
        const calls = PDATA.port_calls[pt.port_id] || [];
        document.getElementById('callsBody').innerHTML = calls.slice(0, 8).map(c => `<tr><td>${esc(c.vessel.split(' ')[0])}</td><td class="mono">${esc(c.arr.slice(5,16).replace('T',' '))}</td><td>${c.is_open ? `<span class="pill pill-warn">In Port · ${c.dwell_h}h</span>` : `${c.dwell_h} h`}</td></tr>`).join('') || '<tr><td colspan="3" class="muted">No recent calls</td></tr>';
        if (core.viewMode === 'nomap') renderNoMap();
      }

      // Variant B (No Map): Pure Mathematical Directed Port-to-Port Flow Chord Diagram
      const CHORD_PAL_DARK = ['#38bdf8','#f5b963','#a78bfa','#34d399','#fb7185','#2dd4bf','#f97316','#60a5fa','#facc15'];
      const CHORD_PAL_DAY  = ['#0369a1','#b45309','#6d28d9','#047857','#be123c','#0f766e','#c2410c','#1d4ed8','#a16207'];
      function arcPath(rIn, rOut, a0, a1) {
        const lg = (a1 - a0) > Math.PI ? 1 : 0;
        const x0 = Math.cos(a0)*rOut, y0 = Math.sin(a0)*rOut;
        const x1 = Math.cos(a1)*rOut, y1 = Math.sin(a1)*rOut;
        const x2 = Math.cos(a1)*rIn,  y2 = Math.sin(a1)*rIn;
        const x3 = Math.cos(a0)*rIn,  y3 = Math.sin(a0)*rIn;
        return `M${x0.toFixed(2)},${y0.toFixed(2)} A${rOut},${rOut} 0 ${lg} 1 ${x1.toFixed(2)},${y1.toFixed(2)} L${x2.toFixed(2)},${y2.toFixed(2)} A${rIn},${rIn} 0 ${lg} 0 ${x3.toFixed(2)},${y3.toFixed(2)} Z`;
      }
      function ribbonPath(r, a0, a1, b0, b1) {
        const la = (a1 - a0) > Math.PI ? 1 : 0, lb = (b1 - b0) > Math.PI ? 1 : 0;
        const sx0 = Math.cos(a0)*r, sy0 = Math.sin(a0)*r;
        const sx1 = Math.cos(a1)*r, sy1 = Math.sin(a1)*r;
        const tx0 = Math.cos(b0)*r, ty0 = Math.sin(b0)*r;
        const tx1 = Math.cos(b1)*r, ty1 = Math.sin(b1)*r;
        return `M${sx0.toFixed(2)},${sy0.toFixed(2)} A${r},${r} 0 ${la} 1 ${sx1.toFixed(2)},${sy1.toFixed(2)} Q0,0 ${tx0.toFixed(2)},${ty0.toFixed(2)} A${r},${r} 0 ${lb} 1 ${tx1.toFixed(2)},${ty1.toFixed(2)} Q0,0 ${sx0.toFixed(2)},${sy0.toFixed(2)} Z`;
      }
      function selfRibbonPath(r, a0, a1) {
        const mid = (a0 + a1) * 0.5;
        const sx0 = Math.cos(a0)*r, sy0 = Math.sin(a0)*r;
        const sx1 = Math.cos(a1)*r, sy1 = Math.sin(a1)*r;
        const cr = r * 0.44;
        const cx0 = Math.cos(mid - 0.24)*cr, cy0 = Math.sin(mid - 0.24)*cr;
        const cx1 = Math.cos(mid + 0.24)*cr, cy1 = Math.sin(mid + 0.24)*cr;
        return `M${sx0.toFixed(2)},${sy0.toFixed(2)} A${r},${r} 0 0 1 ${sx1.toFixed(2)},${sy1.toFixed(2)} C${cx1.toFixed(2)},${cy1.toFixed(2)} ${cx0.toFixed(2)},${cy0.toFixed(2)} ${sx0.toFixed(2)},${sy0.toFixed(2)} Z`;
      }
      function renderNoMap() {
        const el = document.getElementById('abStage'); if (!el) return;
        const isDay = core.theme === 'chart';
        const pal = isDay ? CHORD_PAL_DAY : CHORD_PAL_DARK;
        const cors = CDATA.corridors || [];
        const pMap = new Map(PDATA.ports.map(p => [p.port_id, p]));
        const nodeMap = new Map();
        PDATA.ports.forEach(p => nodeMap.set(p.port_id, { id: p.port_id, name: p.name, status: p.match_status, calls: p.calls, dwell: p.median_dwell_h, hulls: p.hulls_imo, unlocode: p.unlocode }));
        cors.forEach(c => {
          if (!nodeMap.has(c.origin_id)) nodeMap.set(c.origin_id, { id: c.origin_id, name: c.origin, status: 'UNRESOLVED_OFFSHORE', calls: 0, dwell: 0, hulls: c.unique_vessels, unlocode: '—' });
          if (!nodeMap.has(c.dest_id)) nodeMap.set(c.dest_id, { id: c.dest_id, name: c.dest, status: 'UNRESOLVED_OFFSHORE', calls: 0, dwell: 0, hulls: c.unique_vessels, unlocode: '—' });
        });
        const valOf = c => st.chordMetric === 'nm' ? Math.max(0.1, c.total_nm) : c.voyage_count;
        const outSum = new Map(), inSum = new Map(), thrSum = new Map();
        nodeMap.forEach((_, id) => { outSum.set(id, 0); inSum.set(id, 0); thrSum.set(id, 0); });
        let totVoy = 0, totNm = 0;
        cors.forEach(c => {
          const v = valOf(c);
          totVoy += c.voyage_count; totNm += c.total_nm;
          outSum.set(c.origin_id, (outSum.get(c.origin_id) || 0) + v);
          inSum.set(c.dest_id, (inSum.get(c.dest_id) || 0) + v);
          thrSum.set(c.origin_id, (thrSum.get(c.origin_id) || 0) + v);
          if (c.dest_id !== c.origin_id) thrSum.set(c.dest_id, (thrSum.get(c.dest_id) || 0) + v);
        });
        const nodes = Array.from(nodeMap.values()).sort((a, b) => (thrSum.get(b.id) || 0) - (thrSum.get(a.id) || 0));
        nodes.forEach((nd, i) => { nd.idx = i; nd.color = pal[i % pal.length]; nd.out = outSum.get(nd.id) || 0; nd.in = inSum.get(nd.id) || 0; nd.thr = thrSum.get(nd.id) || 0; });
        const byId = new Map(nodes.map(nd => [nd.id, nd]));

        // Proportional angular span with padAngle & readable floor for 1-voyage offshore stops
        const N = nodes.length, pad = 0.052, minSpan = 0.068;
        const avail = Math.max(1.0, Math.PI * 2 - pad * N);
        const rawSum = Math.max(1e-6, nodes.reduce((a, nd) => a + Math.max(0.01, nd.thr), 0));
        let spans = nodes.map(nd => Math.max(minSpan, (Math.max(0.01, nd.thr) / rawSum) * avail));
        const spanTot = spans.reduce((a, b) => a + b, 0);
        if (spanTot > avail) {
          const extra = spanTot - avail;
          const bigSum = spans.reduce((a, s) => a + Math.max(0, s - minSpan), 0) || 1;
          spans = spans.map(s => s - extra * (Math.max(0, s - minSpan) / bigSum));
        }
        let ang = -Math.PI * 0.5;
        nodes.forEach((nd, i) => {
          nd.a0 = ang; nd.a1 = ang + spans[i]; nd.mid = (nd.a0 + nd.a1) * 0.5;
          ang = nd.a1 + pad;
        });

        // Build grouped symmetric port pairs (keeps A→B and B→A unified cleanly, minimizing crossings)
        const pairMap = new Map();
        cors.forEach(c => {
          const pk = [c.origin_id, c.dest_id].sort().join('|');
          let pr = pairMap.get(pk);
          if (!pr) { pr = { key: pk, aId: c.origin_id, bId: c.dest_id, self: c.origin_id === c.dest_id, ab: null, ba: null, sum: 0 }; pairMap.set(pk, pr); }
          if (c.origin_id === pr.aId && c.dest_id === pr.bId) pr.ab = c; else pr.ba = c;
          pr.sum += valOf(c);
        });
        const pairs = Array.from(pairMap.values()).sort((a, b) => b.sum - a.sum);

        // Allocate sub-arc slots on each node ordered by partner node angular position
        const alloc = new Map(nodes.map(nd => [nd.id, []]));
        pairs.forEach(pr => {
          if (pr.self) {
            alloc.get(pr.aId).push({ pk: pr.key, partner: pr.aId, v: pr.sum, isSelf: true });
          } else {
            alloc.get(pr.aId).push({ pk: pr.key, partner: pr.bId, v: pr.sum });
            alloc.get(pr.bId).push({ pk: pr.key, partner: pr.aId, v: pr.sum });
          }
        });
        const slotAngles = new Map();
        nodes.forEach(nd => {
          const list = alloc.get(nd.id);
          list.sort((x, y) => byId.get(x.partner).mid - byId.get(y.partner).mid);
          const tot = Math.max(1e-6, list.reduce((a, x) => a + x.v, 0));
          let cur = nd.a0;
          list.forEach(x => {
            const d = (x.v / tot) * (nd.a1 - nd.a0);
            slotAngles.set(nd.id + '|' + x.pk, [cur, cur + d]);
            cur += d;
          });
        });

        const rIn = 172, rOut = 194, rRimIn = 198, rRimOut = 203, rRib = 168;
        const focusN = st.focusNode, focusP = st.focusPair;
        const activeLink = pr => {
          if (!focusN && !focusP) return true;
          if (focusP) return pr.key === focusP;
          return pr.aId === focusN || pr.bId === focusN;
        };

        // Ribbons SVG
        const ribbonsSvg = pairs.map(pr => {
          const na = byId.get(pr.aId), nb = byId.get(pr.bId);
          const sa = slotAngles.get(pr.aId + '|' + pr.key);
          const act = activeLink(pr);
          const col = pr.self ? (isDay ? '#b45309' : '#f5b963') : na.color;
          const d = pr.self
            ? selfRibbonPath(rRib, sa[0], sa[1])
            : ribbonPath(rRib, sa[0], sa[1], ...(slotAngles.get(pr.bId + '|' + pr.key)));
          const lbl = pr.self
            ? `${na.name} self-loop excursion (${pr.ab.voyage_count} voy, ${pr.ab.total_nm} NM)`
            : `${na.name} ↔ ${nb.name} (${pr.sum.toFixed(st.chordMetric==='nm'?1:0)} ${st.chordMetric==='nm'?'NM':'voy'})`;
          const op = focusP === pr.key ? 0.88 : (act ? (pr.self ? 0.82 : 0.62) : 0.08);
          return `<path class="chord-ribbon${act?'':' chord-dim'}" data-pair="${esc(pr.key)}" data-a="${esc(pr.aId)}" data-b="${esc(pr.bId)}" tabindex="0" role="button" aria-label="${esc(lbl)}" d="${d}" fill="${col}" fill-opacity="${op}" stroke="${isDay?'rgba(251,248,239,0.55)':'rgba(10,18,32,0.55)'}" stroke-width="0.8"/>`;
        }).join('');

        // Outer arcs + status rim
        const arcsSvg = nodes.map(nd => {
          const sm = statusMeta(nd.status);
          const rimCol = isDay ? sm.day : sm.dark;
          const isAct = !focusN && !focusP ? true : (focusN === nd.id || (focusP && focusP.split('|').includes(nd.id)));
          const shortLbl = `${nd.name}: ${nd.thr.toFixed(st.chordMetric==='nm'?0:0)} ${st.chordMetric==='nm'?'NM':'voy'}`;
          return `<g class="chord-arc${isAct?'':' chord-dim'}" data-node="${esc(nd.id)}" tabindex="0" role="button" aria-label="${esc(shortLbl)}">
            <path d="${arcPath(rIn, rOut, nd.a0, nd.a1)}" fill="${nd.color}" stroke="${isDay?'#fbf8ef':'#0a1220'}" stroke-width="1.2"/>
            <path d="${arcPath(rRimIn, rRimOut, nd.a0, nd.a1)}" fill="${rimCol}"/>
          </g>`;
        }).join('');

        // Left / Right non-overlapping radial labels (simple vertical push pass!)
        const rLbl = 216;
        const leftL = [], rightL = [];
        nodes.forEach(nd => {
          const x = Math.cos(nd.mid) * rLbl, y = Math.sin(nd.mid) * rLbl;
          const rec = { nd, x, y, ly: y, side: x < 0 ? 'left' : 'right' };
          if (rec.side === 'left') leftL.push(rec); else rightL.push(rec);
        });
        const spaceLabels = arr => {
          arr.sort((a, b) => a.ly - b.ly);
          const minGap = 32;
          for (let i = 1; i < arr.length; i++) if (arr[i].ly - arr[i-1].ly < minGap) arr[i].ly = arr[i-1].ly + minGap;
          if (arr.length && arr[arr.length - 1].ly > 278) {
            arr[arr.length - 1].ly = 278;
            for (let i = arr.length - 2; i >= 0; i--) if (arr[i+1].ly - arr[i].ly < minGap) arr[i].ly = arr[i+1].ly - minGap;
          }
          if (arr.length && arr[0].ly < -274) {
            arr[0].ly = -274;
            for (let i = 1; i < arr.length; i++) if (arr[i].ly - arr[i-1].ly < minGap) arr[i].ly = arr[i-1].ly + minGap;
          }
        };
        spaceLabels(leftL); spaceLabels(rightL);
        const labelsSvg = [...leftL, ...rightL].map(rec => {
          const { nd, x, y, ly, side } = rec;
          const anchor = side === 'left' ? 'end' : 'start';
          const lx = side === 'left' ? Math.min(-218, x - 6) : Math.max(218, x + 6);
          const isAct = !focusN && !focusP ? true : (focusN === nd.id || (focusP && focusP.split('|').includes(nd.id)));
          const valStr = st.chordMetric === 'nm' ? `${Math.round(nd.thr).toLocaleString()} NM` : `${nd.thr} voy`;
          const sName = nd.name.replace('Port of ', '').replace('Offshore Stop ', 'Offshore ');
          return `<g class="${isAct?'':'chord-dim'}">
            <line x1="${(Math.cos(nd.mid)*rRimOut).toFixed(1)}" y1="${(Math.sin(nd.mid)*rRimOut).toFixed(1)}" x2="${lx.toFixed(1)}" y2="${(ly-2).toFixed(1)}" stroke="var(--border-strong)" stroke-width="1" opacity="0.65"/>
            <text class="chord-label" x="${(lx + (side==='left'?-4:4)).toFixed(1)}" y="${(ly - 2).toFixed(1)}" text-anchor="${anchor}">${esc(sName)}</text>
            <text class="chord-sublabel" x="${(lx + (side==='left'?-4:4)).toFixed(1)}" y="${(ly + 13).toFixed(1)}" text-anchor="${anchor}">${esc(valStr)}</text>
          </g>`;
        }).join('');

        // Focused lane Inspect Voyage handoff link
        let laneHandoffHtml = '';
        if (focusP) {
          const fpObj = pairs.find(p => p.key === focusP);
          if (fpObj) {
            const c = fpObj.ab || fpObj.ba;
            const ex = CDATA.sampled_voyage_map && CDATA.sampled_voyage_map[`${c.origin_id}->${c.dest_id}`];
            if (ex) laneHandoffHtml = `<a class="chip-btn active" href="../03_voyage_history/index.html?imo=${encodeURIComponent(ex.imo)}&gvid=${encodeURIComponent(ex.gvid)}&from=corridors">Inspect ${esc(ex.voyage_id)}</a>`;
          }
        }
        const focusLabel = focusP ? 'Lane Selected' : (focusN && byId.get(focusN) ? byId.get(focusN).name : 'All Ports');

        const nmCaveat = (CDATA.quarantined_pings || 0) > 0
          ? `<span class="pill pill-ok" title="Ghost and spoofed pings were quarantined before computing corridor nautical miles">Clean NM · ${CDATA.quarantined_pings.toLocaleString()} pings quarantined</span>`
          : '';
        el.innerHTML = `<div class="ab-subbar">
            <div class="ab-sub-left"><span class="ab-summary-txt">Port Flow Chord · No Map</span><span class="pill pill-info">${nodes.length} Nodes · ${cors.length} Lanes</span><span class="pill pill-muted">${totVoy} voy · ${Math.round(totNm).toLocaleString()} NM</span>${nmCaveat}</div>
            <div class="ab-sub-right" role="group" aria-label="Chord flow metric">
              <button type="button" class="chip-btn${st.chordMetric==='voyages'?' active':''}" data-cm="voyages" aria-pressed="${st.chordMetric==='voyages'}">Voyages</button>
              <button type="button" class="chip-btn${st.chordMetric==='nm'?' active':''}" data-cm="nm" aria-pressed="${st.chordMetric==='nm'}">Nautical Miles</button>
              ${laneHandoffHtml}
              ${(focusN || focusP) ? `<button type="button" class="chip-btn" id="btnChordClear">All Ports</button>` : `<span class="muted" style="font-size:12px;">${esc(focusLabel)}</span>`}
            </div>
          </div>
          <div class="chord-svg-wrap" id="chordWrap">
            <svg class="chord-svg" id="chordSvg" viewBox="-375 -310 750 620" role="group" aria-label="Directed port-to-port maritime flow chord diagram">
              <circle cx="0" cy="0" r="${rRib}" fill="none" stroke="var(--border-subtle)" stroke-dasharray="3 4"/>
              <g id="chordRibbons">${ribbonsSvg}</g>
              <g id="chordArcs">${arcsSvg}</g>
              <g id="chordLabels">${labelsSvg}</g>
            </svg>
          </div>`;

        el.querySelectorAll('[data-cm]').forEach(b => b.addEventListener('click', () => { st.chordMetric = b.dataset.cm; renderNoMap(); }));
        const clrBtn = el.querySelector('#btnChordClear');
        if (clrBtn) clrBtn.addEventListener('click', () => { st.focusNode = null; st.focusPair = null; renderNoMap(); });
        el.querySelector('#chordWrap').addEventListener('click', e => {
          if (e.target.id === 'chordWrap' || e.target.id === 'chordSvg') {
            if (st.focusNode || st.focusPair) { st.focusNode = null; st.focusPair = null; renderNoMap(); }
          }
        });

        const showTip = (e, html) => {
          const sr = stage.getBoundingClientRect();
          tooltipEl.style.display = 'block';
          tooltipEl.style.left = Math.max(8, Math.min(viewW - drawerOcc() - 236, (e.clientX || sr.left + 120) - sr.left + 14)) + 'px';
          tooltipEl.style.top = Math.max(8, Math.min(viewH - 130, (e.clientY || sr.top + 120) - sr.top - 10)) + 'px';
          tooltipEl.innerHTML = html;
        };
        el.querySelectorAll('.chord-arc').forEach(g => {
          const id = g.dataset.node, nd = byId.get(id);
          const pick = () => {
            st.focusPair = null; st.focusNode = st.focusNode === id ? null : id;
            if (pMap.has(id)) st.pid = id;
            patchUI();
            const rn = document.querySelector(`#portList .row-btn[data-pid="${CSS.escape(st.pid)}"]`);
            if (rn) rn.scrollIntoView({ block: 'nearest' });
          };
          g.addEventListener('mouseenter', e => {
            showTip(e, `<div style="font-weight:700;">${esc(nd.name)}</div><div class="muted">${esc(statusMeta(nd.status).lbl)} · ${esc(nd.unlocode)}</div><div class="mono">Out: ${Math.round(nd.out).toLocaleString()} · In: ${Math.round(nd.in).toLocaleString()} ${st.chordMetric==='nm'?'NM':'voy'}</div>${nd.dwell ? `<div class="muted">Median dwell: ${nd.dwell} h · ${nd.hulls} IMO(s)</div>` : ''}`);
          });
          g.addEventListener('mousemove', e => showTip(e, tooltipEl.innerHTML));
          g.addEventListener('mouseleave', () => { tooltipEl.style.display = 'none'; });
          g.addEventListener('click', e => { e.stopPropagation(); pick(); });
          g.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(); } });
        });
        el.querySelectorAll('.chord-ribbon').forEach(path => {
          const pk = path.dataset.pair, pr = pairs.find(x => x.key === pk);
          const pick = () => {
            st.focusNode = null; st.focusPair = st.focusPair === pk ? null : pk;
            if (pMap.has(pr.aId)) st.pid = pr.aId;
            patchUI();
          };
          path.addEventListener('mouseenter', e => {
            const lines = [];
            if (pr.ab) lines.push(`${esc(pr.ab.origin)} → ${esc(pr.ab.dest)}: <strong>${pr.ab.voyage_count}</strong> voy · ${pr.ab.total_nm.toLocaleString()} NM · ${pr.ab.avg_sog} kt`);
            if (pr.ba) lines.push(`${esc(pr.ba.origin)} → ${esc(pr.ba.dest)}: <strong>${pr.ba.voyage_count}</strong> voy · ${pr.ba.total_nm.toLocaleString()} NM · ${pr.ba.avg_sog} kt`);
            showTip(e, `<div style="font-weight:700;">${pr.self ? 'Self-Loop Excursion' : 'Directed Port Flow'}</div><div class="mono" style="margin-top:3px;">${lines.join('<br/>')}</div>`);
          });
          path.addEventListener('mousemove', e => showTip(e, tooltipEl.innerHTML));
          path.addEventListener('mouseleave', () => { tooltipEl.style.display = 'none'; });
          path.addEventListener('click', e => { e.stopPropagation(); pick(); });
          path.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(); } });
        });
      }
      function onEscape() {
        if (core.viewMode === 'nomap' && (st.focusNode || st.focusPair)) {
          st.focusNode = null; st.focusPair = null; renderNoMap(); toast('Showing all ports');
        }
      }
      function updateLegend() {
        const isDay = core.theme === 'chart';
        const base = `<span class="lg-item"><i class="lg-dot" style="background:${isDay?'#15803d':'#22c55e'}"></i>Verified NGA Port</span><span class="lg-item"><i class="lg-dot" style="background:${isDay?'#0369a1':'#38bdf8'}"></i>OSM Regional Port</span><span class="lg-item"><i class="lg-dot" style="background:${isDay?'#b45309':'#f59e0b'}"></i>Offshore Stop</span>`;
        legendEl.innerHTML = core.viewMode === 'nomap'
          ? base + `<span class="lg-item"><i class="lg-dot" style="background:${isDay?'#b45309':'#f5b963'};border-radius:50%"></i>Self-Loop Excursion</span>`
          : base;
        legendEl.classList.remove('hidden');
      }
      function fitView(instant = false) {
        const pt = PDATA.ports.find(p => p.port_id === st.pid) || PDATA.ports[0];
        if (!pt) return;
        const c = cameraForBounds(pt.lat - 0.22, pt.lat + 0.22, pt.lon - 0.28, pt.lon + 0.28, 0.12);
        animateTo(c.x, c.y, c.scale, instant);
      }
      function renderAll() {
        const _rt0 = performance.now();
        ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        const place = createLabelPlacer();
        drawBaseMap({ placeLabel: place });
        const isDay = core.theme === 'chart';
        // Draw all other active ports subtly so context is visible when zooming out globally
        for (const p of PDATA.ports) {
          if (p.port_id === st.pid) continue;
          const pm = statusMeta(p.match_status);
          const x = projX(lonToX(p.lon)), y = projY(latToY(p.lat));
          const hov = p.port_id === st.hoverPid;
          if (hov) { ctx.beginPath(); ctx.arc(x, y, 10, 0, Math.PI * 2); ctx.strokeStyle = cssVar('--canvas-ring'); ctx.lineWidth = 2; ctx.stroke(); }
          ctx.beginPath(); ctx.arc(x, y, hov ? 6 : 4.5, 0, Math.PI * 2);
          ctx.fillStyle = isDay ? pm.day : pm.dark; ctx.strokeStyle = cssVar('--map-sea'); ctx.lineWidth = 1.5; ctx.fill(); ctx.stroke();
          if (core.camScale >= 8000 || hov) place(p.name, x + 8, y + 4, cssVar('--text-primary'), '600 12px ui-sans-serif, system-ui, sans-serif');
        }
        const pt = PDATA.ports.find(p => p.port_id === st.pid);
        if (pt) {
          const px = projX(lonToX(pt.lon)), py = projY(latToY(pt.lat));
          const rPx = Math.max(24, Math.abs(projY(latToY(pt.lat - pt.radius_nm / 60)) - py));
          const sm = statusMeta(pt.match_status);
          ctx.beginPath(); ctx.arc(px, py, rPx, 0, Math.PI * 2);
          ctx.fillStyle = isDay ? sm.fDay : sm.fDark;
          ctx.strokeStyle = isDay ? sm.day : sm.dark;
          ctx.lineWidth = 2.4; ctx.setLineDash([5, 4]); ctx.fill(); ctx.stroke(); ctx.setLineDash([]);
          ctx.beginPath(); ctx.arc(px, py, 5, 0, Math.PI * 2); ctx.fillStyle = cssVar('--canvas-ring'); ctx.fill();
          place(`${pt.name} (${pt.radius_nm} NM)`, px + 10, py - 8, cssVar('--text-primary'), '700 12px ui-sans-serif, system-ui, sans-serif');
        }
        ctx.restore();
        finishRenderPerf(_rt0);
      }
      function hitPortAt(sx, sy) {
        let best = null, bd = 14;
        for (const p of PDATA.ports) {
          const px = projX(lonToX(p.lon)), py = projY(latToY(p.lat));
          const rPx = p.port_id === st.pid ? Math.max(24, Math.abs(projY(latToY(p.lat - p.radius_nm / 60)) - py)) : 12;
          const d = Math.hypot(sx - px, sy - py);
          if (d <= rPx && d < bd) { bd = d; best = p; }
          else if (p.port_id === st.pid && d <= rPx && !best) best = p;
        }
        return best;
      }
      function onCanvasHover(sx, sy) {
        const pt = hitPortAt(sx, sy);
        canvas.classList.toggle('is-hovering', !!pt);
        const nid = pt ? pt.port_id : null;
        if (st.hoverPid !== nid) { st.hoverPid = nid; renderAll(); }
        if (!pt) { tooltipEl.style.display = 'none'; return; }
        tooltipEl.style.display = 'block';
        tooltipEl.style.left = Math.max(8, Math.min(viewW - drawerOcc() - 224, sx + 14)) + 'px';
        tooltipEl.style.top = Math.max(8, Math.min(viewH - 110, sy - 10)) + 'px';
        tooltipEl.innerHTML = `<div style="font-weight:700;">${esc(pt.name)}</div><div class="muted">${pt.calls} calls · ${pt.hulls_imo} IMO(s) · ${pt.radius_nm} NM radius</div>`;
      }
      function onCanvasLeave() { if (st.hoverPid) { st.hoverPid = null; renderAll(); } }
      function onCanvasClick(sx, sy) {
        const pt = hitPortAt(sx, sy);
        if (pt && pt.port_id !== st.pid) {
          st.pid = pt.port_id; core.drawerOpen = true; applyChrome(); patchUI(); fitView(false);
          const rn = document.querySelector(`#portList .row-btn[data-pid="${CSS.escape(pt.port_id)}"]`);
          if (rn) rn.scrollIntoView({ block: 'nearest' });
        }
      }
      document.getElementById('sortSel').addEventListener('change', e => { st.sortBy = e.target.value; patchUI(); });
      document.getElementById('btnExportPorts').addEventListener('click', () => {
        downloadCsv('port_analytics.csv', ['PortID','Name','Status','Calls','DistinctIMOs','MedianDwell_h','MeanDwell_h','Radius_NM','Size'],
          sorted().map(p => [p.port_id, p.name, p.match_status, p.calls, p.hulls_imo, p.median_dwell_h, p.mean_dwell_h, p.radius_nm, p.harbor_size]));
      });
      initChrome(); updateLegend(); patchUI(); resize(true);
    """
    return wrap_page(tab=TABS[4], toolbar_extra="", stage_extra="", drawer_html=drawer, tab_js=js)


# ---------------------------------------------------------------------------
# TAB 6: spatA Density & DBSCAN Hotspots
# ---------------------------------------------------------------------------
def build_tab_06() -> str:
    drawer = """<section class="sec">
              <div class="metric-grid">
                <div class="metric"><div class="metric-v" id="kPings">--</div><div class="metric-l">Active pings</div></div>
                <div class="metric"><div class="metric-v" id="kHexes">--</div><div class="metric-l" id="kResLbl">H3 Res-7 cells</div></div>
              </div>
              <div class="seg-group c3" role="group" aria-label="Time of day preset">
                <button type="button" class="seg-btn active" data-shift="all">All 24h</button>
                <button type="button" class="seg-btn" data-shift="day">Day 06–18</button>
                <button type="button" class="seg-btn" data-shift="night">Night 18–06</button>
              </div>
              <div class="seg-group c3" role="group" aria-label="Density metric">
                <button type="button" class="seg-btn active" data-met="pings">Pings</button>
                <button type="button" class="seg-btn" data-met="vessels">Ships</button>
                <button type="button" class="seg-btn" data-met="sog">Avg SOG</button>
              </div>
            </section>
            <section class="sec">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <h3 class="sec-title" id="hotTitle">Activity Hotspots</h3>
                <button type="button" class="chip-btn" id="btnExportHot">CSV</button>
              </div>
              <div class="list-stack list-scroll" style="max-height:240px;" id="hotList"></div>
            </section>
            <details class="adv-sec">
              <summary><span>Advanced Clustering &amp; Schedule</span><span class="chev-ico" aria-hidden="true"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></span></summary>
              <div class="adv-body">
                <div class="slider-row"><label for="spStart">Start UTC</label><input type="range" id="spStart" min="0" max="24" step="1" value="0" /><span class="slider-val" id="spStartV">00:00</span></div>
                <div class="slider-row"><label for="spEnd">End UTC</label><input type="range" id="spEnd" min="0" max="24" step="1" value="24" /><span class="slider-val" id="spEndV">24:00</span></div>
                <div class="day-row" id="dayRow" role="group" aria-label="Days of week"></div>
                <div class="seg-group" role="group" aria-label="H3 grid resolution">
                  <button type="button" class="seg-btn active" data-res="7">H3 Res 7</button>
                  <button type="button" class="seg-btn" data-res="6">H3 Res 6 (rollup)</button>
                </div>
                <div class="slider-row"><label for="spEps">Radius</label><input type="range" id="spEps" min="2" max="28" step="1" value="8" /><span class="slider-val" id="spEpsV">8 km</span></div>
                <div class="slider-row"><label for="spMin">Min pings</label><input type="range" id="spMin" min="50" max="4000" step="50" value="500" /><span class="slider-val" id="spMinV">500</span></div>
                <div class="slider-row"><label for="spTop">Top-N</label><input type="range" id="spTop" min="1" max="12" step="1" value="6" /><span class="slider-val" id="spTopV">6</span></div>
              </div>
            </details>"""
    js = r"""
      const SP = STORE.spata;
      if (!SP) { initChrome(); resize(true); showMissingDataError('spata.data.js'); return; }
      setBrandAsOf(SP.as_of_utc);
      const DOW_SHORT = ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'];
      const HULL_PAL_DARK = ['#0d9488','#f59e0b','#3b82f6','#ef4444','#a78bfa','#06b6d4','#16a34a','#ea580c'];
      const HULL_PAL_DAY  = ['#0f766e','#b45309','#1d4ed8','#b91c1c','#6d28d9','#0369a1','#15803d','#c2410c'];
      function hullCol(i) { const p = core.theme === 'chart' ? HULL_PAL_DAY : HULL_PAL_DARK; return p[i % p.length]; }
      const DEF_MIN = SP.default_min_pts || 500;
      const st = { res: 7, met: 'pings', startH: 0, endH: 24, dows: [true,true,true,true,true,true,true], epsKm: 8, minPts: DEF_MIN, topN: 6, pings: 0, maxMetric: 1, hexes: [], clusters: [], hoverIdx: -1, selCl: -1, rafId: 0 };
      document.getElementById('spMin').value = String(DEF_MIN);

      const toXY = list => list.map(v => { const a = new Float32Array(v.length); for (let k = 0; k < v.length; k += 2) { a[k] = lonToX(v[k+1]/SP.vscale); a[k+1] = latToY(v[k]/SP.vscale); } return a; });
      const c7XY = toXY(SP.c7.verts), c6XY = toXY(SP.c6.verts);
      const pop6 = m => { let c = 0; while (m) { c += m & 1; m >>= 1; } return c; };
      function hull(pts) {
        if (pts.length <= 2) return pts;
        const p = pts.slice().sort((a,b) => a[0] === b[0] ? a[1]-b[1] : a[0]-b[0]);
        const cr = (o,a,b) => (a[0]-o[0])*(b[1]-o[1]) - (a[1]-o[1])*(b[0]-o[0]);
        const lo = [], up = [];
        for (const q of p) { while (lo.length >= 2 && cr(lo[lo.length-2], lo[lo.length-1], q) <= 0) lo.pop(); lo.push(q); }
        for (let i = p.length-1; i >= 0; i--) { while (up.length >= 2 && cr(up[up.length-2], up[up.length-1], p[i]) <= 0) up.pop(); up.push(p[i]); }
        up.pop(); lo.pop(); return lo.concat(up);
      }

      // Mount weekday chips ONCE
      const dayRow = document.getElementById('dayRow');
      const dayBtns = DOW_SHORT.map((lbl, i) => {
        const b = document.createElement('button'); b.type = 'button'; b.className = 'day-pill active'; b.textContent = lbl.slice(0,2); b.setAttribute('aria-label', lbl); b.setAttribute('aria-pressed', 'true');
        b.addEventListener('click', () => { st.dows[i] = !st.dows[i]; b.classList.toggle('active', st.dows[i]); b.setAttribute('aria-pressed', String(st.dows[i])); scheduleRun(); });
        dayRow.appendChild(b); return b;
      });

      function runPipeline() {
        const map = new Map(); let total = 0; const r6 = st.res === 6;
        for (const r of SP.rows) {
          const hr = r[1], dw = r[2]; if (!st.dows[dw]) continue;
          if (st.startH !== st.endH) {
            if (st.startH < st.endH) { if (hr < st.startH || hr >= st.endH) continue; }
            else { if (hr < st.startH && hr >= st.endH) continue; }
          }
          const k = r6 ? SP.c7.p6[r[0]] : r[0]; let e = map.get(k);
          if (!e) { e = { idx: k, h3: r6 ? SP.c6.cells[k] : SP.c7.cells[k], lat: r6 ? SP.c6.lats[k] : SP.c7.lats[k], lon: r6 ? SP.c6.lons[k] : SP.c7.lons[k], pings: 0, vm: 0, sog10: 0 }; map.set(k, e); }
          e.pings += r[3]; e.vm |= r[4]; e.sog10 += r[5]; total += r[3];
        }
        const hexes = Array.from(map.values()).map(h => ({ ...h, vessels: pop6(h.vm), avgSog: h.pings > 0 ? h.sog10 / 10 / h.pings : 0 }));
        st.pings = total; st.hexes = hexes;
        if (!hexes.length) { st.clusters = []; patchUI(); renderAll(); return; }
        const n = hexes.length, vis = new Uint8Array(n), queued = new Uint8Array(n), lab = new Int32Array(n).fill(-1); let cid = 0;
        const rq = i => { const o = [], p = hexes[i]; for (let j = 0; j < n; j++) if (haversineKm(p.lat, p.lon, hexes[j].lat, hexes[j].lon) <= st.epsKm) o.push(j); return o; };
        for (let i = 0; i < n; i++) {
          if (vis[i]) continue; vis[i] = 1; const nb = rq(i); let tp = 0; for (const k of nb) tp += hexes[k].pings;
          if (tp < st.minPts) continue; lab[i] = cid; const q = [];
          for (const k of nb) if (!queued[k]) { queued[k] = 1; q.push(k); }
          for (let qi = 0; qi < q.length; qi++) {
            const x = q[qi]; if (!vis[x]) { vis[x] = 1; const qn = rq(x); let qp = 0; for (const k of qn) qp += hexes[k].pings; if (qp >= st.minPts) for (const k of qn) if (!queued[k]) { queued[k] = 1; q.push(k); } }
            if (lab[x] === -1) lab[x] = cid;
          }
          cid++;
        }
        const grp = new Map(); for (let i = 0; i < n; i++) if (lab[i] >= 0) { if (!grp.has(lab[i])) grp.set(lab[i], []); grp.get(lab[i]).push(hexes[i]); }
        const src = r6 ? c6XY : c7XY;
        st.clusters = Array.from(grp.values()).map(m => {
          let tp = 0, vm = 0, s10 = 0, la = 0, lo = 0; const bp = [];
          for (const h of m) { tp += h.pings; vm |= h.vm; s10 += h.sog10; la += h.lat; lo += h.lon; const a = src[h.idx]; for (let k = 0; k < a.length; k += 2) bp.push([a[k], a[k+1]]); }
          return { members: m, pings: tp, vessels: pop6(vm), avgSog: tp > 0 ? s10/10/tp : 0, lat: la/m.length, lon: lo/m.length, hullXY: hull(bp) };
        }).sort((a,b) => b.pings - a.pings).slice(0, st.topN);
        patchUI(); renderAll();
      }
      function scheduleRun() { if (st.rafId) cancelAnimationFrame(st.rafId); st.rafId = requestAnimationFrame(() => { st.rafId = 0; runPipeline(); }); }

      function flyToCluster(cl, idx = -1) {
        st.selCl = idx;
        patchUI();
        let mnLa = cl.lat - 0.08, mxLa = cl.lat + 0.08, mnLo = cl.lon - 0.1, mxLo = cl.lon + 0.1;
        for (const h of cl.members) { mnLa = Math.min(mnLa, h.lat); mxLa = Math.max(mxLa, h.lat); mnLo = Math.min(mnLo, h.lon); mxLo = Math.max(mxLo, h.lon); }
        const c = cameraForBounds(mnLa - 0.08, mxLa + 0.08, mnLo - 0.11, mxLo + 0.11, 0.16);
        animateTo(c.x, c.y, c.scale, false);
      }

      function patchUI() {
        document.getElementById('drawerTitle').textContent = 'Spatial Density & Hotspots';
        document.getElementById('drawerSub').textContent = `${SP.date_range} · ${st.clusters.length} hotspot${st.clusters.length===1?'':'s'}`;
        document.getElementById('kPings').textContent = st.pings.toLocaleString();
        document.getElementById('kHexes').textContent = st.hexes.length.toLocaleString();
        document.getElementById('kResLbl').textContent = `H3 Res-${st.res} cells`;
        document.getElementById('hotTitle').textContent = `Activity Hotspots (${st.clusters.length})`;
        document.getElementById('btnExportHot').disabled = st.clusters.length === 0;
        document.getElementById('spStartV').textContent = st.startH === st.endH ? 'All 24h' : `${String(st.startH).padStart(2,'0')}:00`;
        document.getElementById('spEndV').textContent = st.startH === st.endH ? 'All 24h' : `${String(st.endH).padStart(2,'0')}:00`;
        document.getElementById('spEpsV').textContent = `${st.epsKm} km`;
        document.getElementById('spMinV').textContent = st.minPts.toLocaleString();
        document.getElementById('spTopV').textContent = String(st.topN);
        ['spStart','spEnd','spEps','spMin','spTop'].forEach(id => syncRange(document.getElementById(id)));
        syncPressed('[data-res]', b => Number(b.dataset.res) === st.res);
        syncPressed('[data-met]', b => b.dataset.met === st.met);
        syncPressed('[data-shift]', b => {
          const m = b.dataset.shift;
          return (m==='all'&&(st.startH===0&&st.endH===24||st.startH===st.endH))||(m==='day'&&st.startH===6&&st.endH===18)||(m==='night'&&st.startH===18&&st.endH===6);
        });
        let mx = 1; for (const h of st.hexes) { const v = st.met==='vessels'?h.vessels:(st.met==='sog'?h.avgSog:h.pings); if (v > mx) mx = v; }
        st.maxMetric = mx;
        updateLegend();
        const list = document.getElementById('hotList'); list.innerHTML = '';
        if (!st.clusters.length) {
          const em = document.createElement('div'); em.className = 'empty-state';
          em.innerHTML = `<strong>No clusters formed</strong><span>${st.pings === 0 ? 'All days or hours are filtered out.' : 'Try lowering Min pings or widening Radius.'}</span><button type="button" class="chip-btn active" id="btnSpReset">Reset defaults</button>`;
          em.querySelector('#btnSpReset').addEventListener('click', resetDefaults);
          list.appendChild(em); return;
        }
        st.clusters.forEach((cl, i) => {
          const b = document.createElement('button'); b.type = 'button'; b.className = 'row-btn' + (i === st.selCl ? ' active' : '');
          b.dataset.ci = String(i); b.setAttribute('aria-pressed', String(i === st.selCl));
          const shipLbl = cl.vessels === 1 ? '1 ship' : `${cl.vessels} ships`;
          b.innerHTML = `<span class="row-main"><span class="row-name"><span class="swatch" style="background:${hullCol(i)};margin-right:6px;"></span>Hotspot #${i+1} · ${cl.members.length} hexes</span><span class="row-sub">${cl.pings.toLocaleString()} pings · ${shipLbl} · ${cl.avgSog.toFixed(1)} kt</span></span><span class="pill pill-info">Fly</span>`;
          b.addEventListener('click', () => flyToCluster(cl, i));
          list.appendChild(b);
        });
        if (core.viewMode === 'nomap') renderNoMap();
      }

      // Variant B (No Map): 7×24 Diurnal Activity Heatmap + Ranked DBSCAN Hotspot Bars
      function renderNoMap() {
        const el = document.getElementById('abStage'); if (!el) return;
        const isDay = core.theme === 'chart';
        // Build 7 x 24 matrix over ALL rows (highlighting selected window vs filtered-out)
        const cells = Array.from({ length: 7 }, () => Array.from({ length: 24 }, () => ({ pings: 0, vm: 0, s10: 0 })));
        for (const r of SP.rows) {
          const c = cells[r[2]][r[1]];
          c.pings += r[3]; c.vm |= r[4]; c.s10 += r[5];
        }
        const metVal = c => st.met === 'vessels' ? pop6(c.vm) : (st.met === 'sog' ? (c.pings > 0 ? c.s10/10/c.pings : 0) : c.pings);
        let mx = 1;
        for (let d = 0; d < 7; d++) for (let h = 0; h < 24; h++) { const v = metVal(cells[d][h]); if (v > mx) mx = v; }
        const inHr = h => st.startH === st.endH || (st.startH < st.endH ? (h >= st.startH && h < st.endH) : (h >= st.startH || h < st.endH));
        const hdrs = Array.from({ length: 24 }, (_, h) => `<div class="diurnal-hdr">${String(h).padStart(2,'0')}</div>`).join('');
        let gridHtml = `<div></div>${hdrs}`;
        for (let d = 0; d < 7; d++) {
          gridHtml += `<button type="button" class="diurnal-day-btn${st.dows[d]?'':' off'}" data-dow="${d}" aria-pressed="${st.dows[d]}">${DOW_SHORT[d]}</button>`;
          for (let h = 0; h < 24; h++) {
            const c = cells[d][h], v = metVal(c), ratio = v / mx;
            const active = st.dows[d] && inHr(h);
            const bg = v <= 0 ? 'var(--bg-subtle)' : (ratio > 0.72 ? (isDay?'#b91c1c':'#dc2626') : (ratio > 0.44 ? (isDay?'#b45309':'#f59e0b') : (ratio > 0.18 ? (isDay?'#0f766e':'#0d9488') : '#3b6ea5')));
            const title = `${DOW_SHORT[d]} ${String(h).padStart(2,'0')}:00Z · ${c.pings.toLocaleString()} pings · ${pop6(c.vm)} ships · ${(c.pings>0?c.s10/10/c.pings:0).toFixed(1)} kt`;
            const isIsoCell = st.startH === h && st.endH === (h + 1) % 24 && st.dows[d] && !st.dows.some((v, idx) => idx !== d && v);
            gridHtml += `<button type="button" class="diurnal-cell${active?'':' dim'}" data-hr="${h}" data-d="${d}" aria-pressed="${isIsoCell}" style="background:${bg};" title="${esc(title)} — click to isolate hour" aria-label="${esc(title)}"></button>`;
          }
        }
        const mxC = Math.max(1, ...st.clusters.map(c => c.pings));
        const clBars = st.clusters.map((cl, i) => {
          const pct = Math.max(5, Math.round((cl.pings / mxC) * 100));
          return `<button type="button" class="rank-row${i===st.selCl?' active':''}" data-ci="${i}" aria-pressed="${i===st.selCl}"><span class="rank-lbl"><i class="swatch" style="background:${hullCol(i)};margin-right:6px;"></i>Hotspot #${i+1} (${cl.members.length} hexes)</span><div class="ab-bar-track"><div class="ab-bar-fill" style="width:${pct}%;background:${hullCol(i)};"></div></div><span class="rank-val">${cl.pings.toLocaleString()} pts</span></button>`;
        }).join('') || `<div class="empty-state"><strong>No clusters formed</strong><span>Try lowering Min pings or widening Radius.</span></div>`;
        const winTxt = st.startH === st.endH ? 'All 24h' : `${String(st.startH).padStart(2,'0')}:00–${String(st.endH).padStart(2,'0')}:00Z`;
        el.innerHTML = `<div class="ab-subbar">
            <div class="ab-sub-left"><span class="ab-summary-txt">Diurnal Activity Matrix (7 × 24 UTC)</span><span class="pill pill-info">${st.pings.toLocaleString()} pings</span><span class="pill pill-muted">${winTxt}</span></div>
            <div class="ab-sub-right"><span class="muted" style="font-size:12px;">Click a weekday label to toggle · Dimmed = outside window</span></div>
          </div>
          <div class="ab-scroll">
            <div class="ab-surface" style="overflow-x:auto;">
              <div class="diurnal-grid">${gridHtml}</div>
            </div>
            <div class="ab-surface">
              <div class="ab-sec-head"><h3 class="ab-sec-title">Ranked DBSCAN Hotspots (${st.clusters.length})</h3><span class="muted" style="font-size:12px;">Click to highlight &amp; focus</span></div>
              <div style="display:flex;flex-direction:column;gap:3px;padding-top:6px;">${clBars}</div>
            </div>
          </div>`;
        el.querySelectorAll('[data-dow]').forEach(b => b.addEventListener('click', () => {
          const i = Number(b.dataset.dow);
          st.dows[i] = !st.dows[i]; dayBtns[i].classList.toggle('active', st.dows[i]); dayBtns[i].setAttribute('aria-pressed', String(st.dows[i])); scheduleRun();
        }));
        el.querySelectorAll('.diurnal-cell').forEach(b => b.addEventListener('click', () => {
          const h = Number(b.dataset.hr), d = Number(b.dataset.d);
          if (st.startH === h && st.endH === (h + 1) % 24 && !st.dows.some((v, idx) => idx !== d && v)) {
            resetDefaults(); toast('Reset to all 7×24 hours');
          } else {
            st.startH = h; st.endH = (h + 1) % 24;
            st.dows = st.dows.map((_, idx) => idx === d);
            dayBtns.forEach((db, idx) => { db.classList.toggle('active', st.dows[idx]); db.setAttribute('aria-pressed', String(st.dows[idx])); });
            document.getElementById('spStart').value = String(st.startH); document.getElementById('spEnd').value = String(st.endH);
            scheduleRun(); toast(`Isolated ${DOW_SHORT[d]} ${String(h).padStart(2,'0')}:00Z`);
          }
        }));
        el.querySelectorAll('[data-ci]').forEach(b => b.addEventListener('click', () => {
          const i = Number(b.dataset.ci);
          st.selCl = i; patchUI();
          const rn = document.querySelector(`#hotList .row-btn[data-ci="${i}"]`);
          if (rn) rn.scrollIntoView({ block: 'nearest' });
        }));
      }
      function resetDefaults() {
        st.res = 7; st.met = 'pings'; st.startH = 0; st.endH = 24; st.dows = [true,true,true,true,true,true,true]; st.epsKm = 8; st.minPts = DEF_MIN; st.topN = 6;
        dayBtns.forEach(b => { b.classList.add('active'); b.setAttribute('aria-pressed', 'true'); });
        document.getElementById('spStart').value = '0'; document.getElementById('spEnd').value = '24';
        document.getElementById('spEps').value = '8'; document.getElementById('spMin').value = String(DEF_MIN); document.getElementById('spTop').value = '6';
        runPipeline();
      }
      function updateLegend() {
        const isDay = core.theme === 'chart';
        const u = st.met === 'vessels' ? ' ships' : (st.met === 'sog' ? ' kt' : '');
        const mxL = st.met === 'sog' ? st.maxMetric.toFixed(1) + u : Math.round(st.maxMetric).toLocaleString() + u;
        const midCol = isDay ? '#0f766e' : '#0d9488';
        legendEl.innerHTML = `<span class="lg-item"><i class="lg-dot" style="background:#3b6ea5"></i>0${u}</span><span class="lg-item"><i class="lg-dot" style="background:${midCol}"></i>Mod</span><span class="lg-item"><i class="lg-dot" style="background:${isDay?'#b45309':'#f59e0b'}"></i>High</span><span class="lg-item"><i class="lg-dot" style="background:${isDay?'#b91c1c':'#dc2626'}"></i>${mxL}</span>`;
        legendEl.classList.remove('hidden');
      }
      function fitView(instant = false) { const c = cameraForBounds(33.1, 35.65, 126.2, 135.8, 0.08); animateTo(c.x, c.y, c.scale, instant); }
      function renderAll() {
        const _rt0 = performance.now();
        ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        drawBaseMap();
        const src = st.res === 6 ? c6XY : c7XY, sea = cssVar('--map-sea'), ringCol = cssVar('--canvas-ring');
        let mx = 1; for (const h of st.hexes) { const v = st.met==='vessels'?h.vessels:(st.met==='sog'?h.avgSog:h.pings); if (v > mx) mx = v; }
        ctx.lineWidth = 0.7; ctx.strokeStyle = sea;
        for (const h of st.hexes) {
          const a = src[h.idx], v = st.met==='vessels'?h.vessels:(st.met==='sog'?h.avgSog:h.pings), r = v / mx;
          const isDay = core.theme === 'chart';
          ctx.fillStyle = r > 0.72 ? (isDay?'#b91c1c':'#dc2626') : (r > 0.44 ? (isDay?'#b45309':'#f59e0b') : (r > 0.18 ? (isDay?'#0f766e':'#0d9488') : '#3b6ea5'));
          ctx.globalAlpha = 0.42 + r * 0.46;
          ctx.beginPath(); ctx.moveTo(projX(a[0]), projY(a[1]));
          for (let k = 2; k < a.length; k += 2) ctx.lineTo(projX(a[k]), projY(a[k+1]));
          ctx.closePath(); ctx.fill(); ctx.stroke();
          if (st.hoverIdx === h.idx) { ctx.globalAlpha = 1; ctx.strokeStyle = ringCol; ctx.lineWidth = 2; ctx.stroke(); ctx.strokeStyle = sea; ctx.lineWidth = 0.7; }
        }
        ctx.globalAlpha = 1;
        st.clusters.forEach((cl, i) => {
          const col = hullCol(i), isDay = core.theme === 'chart';
          if (cl.hullXY.length >= 3) {
            ctx.beginPath(); ctx.moveTo(projX(cl.hullXY[0][0]), projY(cl.hullXY[0][1]));
            for (let k = 1; k < cl.hullXY.length; k++) ctx.lineTo(projX(cl.hullXY[k][0]), projY(cl.hullXY[k][1]));
            ctx.closePath(); ctx.strokeStyle = i === st.selCl ? ringCol : col; ctx.lineWidth = i === st.selCl ? 3.4 : 2.4; ctx.setLineDash([5, 4]); ctx.stroke(); ctx.setLineDash([]);
          }
          const cx = projX(lonToX(cl.lon)), cy = projY(latToY(cl.lat));
          ctx.beginPath(); ctx.arc(cx, cy, 11, 0, Math.PI * 2); ctx.fillStyle = col; ctx.strokeStyle = sea; ctx.lineWidth = 2; ctx.fill(); ctx.stroke();
          ctx.font = '700 12px ui-monospace, Consolas, monospace'; ctx.fillStyle = isDay ? '#ffffff' : '#0b1220'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
          ctx.fillText(String(i + 1), cx, cy + 0.5); ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic';
        });
        ctx.restore();
        finishRenderPerf(_rt0);
      }
      function onCanvasClick(sx, sy) {
        for (let i = 0; i < st.clusters.length; i++) {
          const cl = st.clusters[i];
          if (Math.hypot(projX(lonToX(cl.lon)) - sx, projY(latToY(cl.lat)) - sy) <= 18) {
            flyToCluster(cl, i);
            const rn = document.querySelector(`#hotList .row-btn[data-ci="${i}"]`);
            if (rn) rn.scrollIntoView({ block: 'nearest' });
            return;
          }
          for (const m of cl.members) {
            if (Math.hypot(projX(lonToX(m.lon)) - sx, projY(latToY(m.lat)) - sy) <= 12) {
              flyToCluster(cl, i);
              const rn = document.querySelector(`#hotList .row-btn[data-ci="${i}"]`);
              if (rn) rn.scrollIntoView({ block: 'nearest' });
              return;
            }
          }
        }
      }
      function onCanvasHover(sx, sy) {
        if (!st.hexes.length) return;
        const [lat, lon] = screenToLatLon(sx, sy), cl = Math.cos(lat * Math.PI / 180);
        let best = null, bd = st.res === 6 ? 0.055 : 0.025;
        for (const h of st.hexes) { const d = Math.hypot(h.lat - lat, (h.lon - lon) * cl); if (d < bd) { bd = d; best = h; } }
        canvas.classList.toggle('is-hovering', !!best);
        if (!best) { tooltipEl.style.display = 'none'; if (st.hoverIdx !== -1) { st.hoverIdx = -1; renderAll(); } return; }
        tooltipEl.style.display = 'block';
        tooltipEl.style.left = Math.max(8, Math.min(viewW - drawerOcc() - 224, sx + 14)) + 'px';
        tooltipEl.style.top = Math.max(8, Math.min(viewH - 120, sy - 10)) + 'px';
        tooltipEl.innerHTML = `<div class="mono" style="font-weight:700;">${esc(best.h3)}</div><div>${best.pings.toLocaleString()} pings · ${best.vessels} ships</div><div class="muted">Avg speed ${best.avgSog.toFixed(1)} kt</div>`;
        if (st.hoverIdx !== best.idx) { st.hoverIdx = best.idx; renderAll(); }
      }
      function onEscape() {
        if (st.startH !== 0 || st.endH !== 24 || st.minPts !== DEF_MIN || st.epsKm !== 8 || st.topN !== 6 || st.res !== 7 || st.met !== 'pings' || st.dows.some(d => !d)) {
          resetDefaults(); toast('Filters reset to defaults');
        }
      }
      function onCanvasLeave() { if (st.hoverIdx !== -1) { st.hoverIdx = -1; renderAll(); } }

      document.querySelectorAll('[data-shift]').forEach(b => b.addEventListener('click', () => {
        if (b.dataset.shift==='all') { st.startH = 0; st.endH = 24; }
        else if (b.dataset.shift==='day') { st.startH = 6; st.endH = 18; }
        else { st.startH = 18; st.endH = 6; }
        document.getElementById('spStart').value = String(st.startH); document.getElementById('spEnd').value = String(st.endH);
        runPipeline();
      }));
      document.querySelectorAll('[data-met]').forEach(b => b.addEventListener('click', () => { st.met = b.dataset.met; patchUI(); renderAll(); }));
      document.querySelectorAll('[data-res]').forEach(b => b.addEventListener('click', () => { st.res = Number(b.dataset.res); runPipeline(); }));
      // LIVE drag feedback on `input` (rAF-coalesced!)
      [['spStart','startH'],['spEnd','endH'],['spEps','epsKm'],['spMin','minPts'],['spTop','topN']].forEach(([id, key]) => {
        document.getElementById(id).addEventListener('input', e => { st[key] = Number(e.target.value); scheduleRun(); });
      });
      document.getElementById('btnExportHot').addEventListener('click', () => {
        downloadCsv('spata_hotspots.csv', ['Rank','Hexes','Pings','UniqueShips','AvgSOG_kt','CenterLat','CenterLon'],
          st.clusters.map((c,i) => [i+1, c.members.length, c.pings, c.vessels, c.avgSog.toFixed(1), c.lat.toFixed(4), c.lon.toFixed(4)]));
      });
      initChrome(); updateLegend(); resize(true); runPipeline();
    """
    return wrap_page(tab=TABS[5], toolbar_extra="", stage_extra="", drawer_html=drawer, tab_js=js)


# ---------------------------------------------------------------------------
# TAB 7: Anomalies & Alerts (Pure Triage + Collapsible Lake Health)
# ---------------------------------------------------------------------------
def build_tab_07() -> str:
    drawer = """<section class="sec">
              <div class="seg-group c3" role="group" aria-label="Alert dataset source">
                <button type="button" class="seg-btn active" data-src="62d" id="btnSrc62">Active Alerts</button>
                <button type="button" class="seg-btn" data-src="ops" id="btnSrcOps">Benign Delays</button>
                <button type="button" class="seg-btn" data-src="legacy" id="btnSrcLeg">Archived</button>
              </div>
              <div class="chip-row" id="typeChips" role="group" aria-label="Anomaly type filter"></div>
              <div id="selDetail" class="sec" style="padding-top:4px;border-top:0;"></div>
            </section>
            <section class="sec">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                <h3 class="sec-title" id="queueTitle">Alert Queue</h3>
                <div style="display:flex;gap:4px;">
                  <select class="drawer-select" id="sortSel" style="width:auto;" aria-label="Sort alerts">
                    <option value="sev">Severity</option>
                    <option value="new">Newest</option>
                  </select>
                  <button type="button" class="chip-btn" id="btnExportAnom">CSV</button>
                </div>
              </div>
              <div class="list-stack list-scroll" id="anomList"></div>
              <button type="button" class="cta-btn cta-secondary" id="btnShowMore" style="display:none;">Show 50 more</button>
            </section>
            <details class="adv-sec">
              <summary><span>Pipeline Health, Identity &amp; Predictability</span><span class="chev-ico" aria-hidden="true"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></span></summary>
              <div class="adv-body" id="healthBody"></div>
            </details>"""
    js = r"""
      const ANOM = STORE.anomalies;
      if (!ANOM) { initChrome(); resize(true); showMissingDataError('anomalies.data.js'); return; }
      setBrandAsOf(ANOM.as_of_utc);
      const OPS_LIST = ANOM.op_notices || [];
      const TYPE_LABEL = { ALL:'All', DARK_AIS_GAP:'Blackout', GNSS_SPOOFING:'GNSS Spoof', IDENTITY_MULTIPLEXING:'ID Conflict', OFF_CORRIDOR_DETOUR:'Off-Corridor', OPERATIONAL_DELAY:'Delay (Benign)', OTHER:'Other' };
      const st = { src: '62d', type: 'ALL', sortBy: 'sev', limit: 40, selId: ANOM.anoms_62d[0]?.id || null, hoverId: null };
      document.getElementById('btnSrc62').textContent = `Active (${ANOM.anoms_62d.length})`;
      document.getElementById('btnSrcOps').textContent = `Benign (${OPS_LIST.length})`;
      document.getElementById('btnSrcLeg').textContent = `Archived (${ANOM.anoms_legacy.length})`;

      const typeEl = document.getElementById('typeChips');
      const typeBtns = {};
      Object.entries(TYPE_LABEL).forEach(([k, lbl]) => {
        const b = document.createElement('button'); b.type = 'button'; b.className = 'chip-btn' + (k === 'ALL' ? ' active' : ''); b.textContent = lbl; b.dataset.t = k;
        b.addEventListener('click', () => { st.type = k; st.limit = 40; const l = filtered(); st.selId = l[0]?.id || null; patchUI(); renderAll(); });
        typeEl.appendChild(b);
        typeBtns[k] = b;
      });
      function currentBase() {
        if (st.src === 'ops') return OPS_LIST;
        return st.src === '62d' ? ANOM.anoms_62d : ANOM.anoms_legacy;
      }
      function updateTypeCounts() {
        const base = currentBase();
        const known = ['DARK_AIS_GAP','GNSS_SPOOFING','IDENTITY_MULTIPLEXING','OFF_CORRIDOR_DETOUR','OPERATIONAL_DELAY'];
        const counts = { ALL: base.length, OTHER: 0 };
        known.forEach(k => counts[k] = 0);
        base.forEach(a => { if (known.includes(a.type)) counts[a.type]++; else counts.OTHER++; });
        Object.entries(TYPE_LABEL).forEach(([k, lbl]) => {
          typeBtns[k].textContent = `${lbl} (${counts[k] || 0})`;
          const hideInOps = st.src === 'ops' && k !== 'ALL' && k !== 'OPERATIONAL_DELAY';
          const hideOpsOutside = st.src !== 'ops' && k === 'OPERATIONAL_DELAY';
          typeBtns[k].style.display = (hideInOps || hideOpsOutside) ? 'none' : '';
          typeBtns[k].disabled = k !== 'ALL' && !counts[k];
        });
      }
      function sevRank(s) { return s === 'HIGH' ? 0 : (s === 'MEDIUM' ? 1 : 2); }
      function sevPillCls(s) { return s === 'HIGH' ? 'pill-hi' : (s === 'INFO' ? 'pill-info' : 'pill-warn'); }
      function sevColor(s, isDay) {
        if (s === 'HIGH') return isDay ? '#b91c1c' : '#ef4444';
        if (s === 'INFO') return isDay ? '#0369a1' : '#38bdf8';
        return isDay ? '#b45309' : '#f59e0b';
      }

      function filtered() {
        const base = currentBase();
        const known = ['DARK_AIS_GAP','GNSS_SPOOFING','IDENTITY_MULTIPLEXING','OFF_CORRIDOR_DETOUR','OPERATIONAL_DELAY'];
        let out = st.type === 'ALL' ? base.slice() : (st.type === 'OTHER'
          ? base.filter(a => !known.includes(a.type))
          : base.filter(a => a.type === st.type));
        if (st.sortBy === 'new') out.sort((a,b) => (b.utc || '').localeCompare(a.utc || ''));
        else out.sort((a,b) => sevRank(a.severity) - sevRank(b.severity) || (b.utc || '').localeCompare(a.utc || ''));
        return out;
      }
      function prettyType(t) { return TYPE_LABEL[t] || t.replace(/_/g, ' '); }
      function srcLabel() { return st.src === '62d' ? 'Active Alerts' : (st.src === 'ops' ? 'Benign Delays' : 'Archived Sample'); }

      function renderHealth() {
        const h = ANOM.health || {}, j = ANOM.jsd || {};
        const qPings = h.quarantined_pings ?? h.bronze_quarantine ?? 0;
        document.getElementById('healthBody').innerHTML = `
          <div class="metric-grid" style="grid-template-columns:repeat(2,1fr);">
            <div class="tier-stat"><div class="tv">${(h.bronze_pings||0).toLocaleString()}</div><div class="tl">Pings</div></div>
            <div class="tier-stat"><div class="tv">${qPings.toLocaleString()}</div><div class="tl">Quarantined</div></div>
            <div class="tier-stat"><div class="tv">${h.silver_vessels ?? 0}</div><div class="tl">Vessels</div></div>
            <div class="tier-stat"><div class="tv">${h.silver_voyages ?? 0}</div><div class="tl">Complete Voyages</div></div>
            <div class="tier-stat"><div class="tv">${h.excluded_incomplete_voyages ?? 0}</div><div class="tl">Boundary Excl.</div></div>
            <div class="tier-stat"><div class="tv">${h.active_alerts ?? 0}</div><div class="tl">Deceptive Alerts</div></div>
          </div>
          <div class="meta-line"><strong>Benign Operational Delays:</strong> ${h.op_notices ?? OPS_LIST.length} cleared on-corridor notice(s).</div>
          <div class="meta-line"><strong>Identity Links:</strong> ${h.silver_identity_links ?? 0} canonical IMO links (all checksums valid).</div>
          <div class="meta-line"><strong>Coverage:</strong> ${h.days_covered ?? 0} days up to ${(h.as_of_utc||'').slice(0,16).replace('T',' ')}Z.</div>
          <div class="meta-line"><strong>Corridor Predictability (JSD):</strong> ${j.corridor_predictability_index ?? '—'} across ${(j.markov_states_evaluated||0).toLocaleString()} Markov states (${j.voyages_evaluated ?? 0} voyages).</div>
          <div class="meta-line muted">Ghost/spoof pings are quarantined before corridor &amp; density KPI rollups.</div>`;
      }

      function patchUI() {
        updateTypeCounts();
        const list = filtered(), sel = list.find(a => a.id === st.selId) || list[0] || null;
        if (sel) st.selId = sel.id;
        document.getElementById('drawerTitle').textContent = `${list.length} ${st.src==='ops'?'Notice':'Alert'}${list.length===1?'':'s'} · ${srcLabel()}`;
        document.getElementById('drawerSub').textContent = sel ? `${prettyType(sel.type)} · ${sel.id}` : 'Adjust filter to inspect records';
        syncPressed('[data-src]', b => b.dataset.src === st.src);
        syncPressed('#typeChips [data-t]', b => b.dataset.t === st.type);

        const det = document.getElementById('selDetail');
        if (sel) {
          const canCone = sel.type === 'DARK_AIS_GAP' && sel.prev_lat !== null && sel.prev_lat !== undefined;
          const coneHref = canCone ? `../02_gap_cone/index.html?imo=${encodeURIComponent(sel.imo||'')}&vtype=${encodeURIComponent(sel.vtype||'60')}&lat=${sel.prev_lat}&lon=${sel.prev_lon}&sog=${Number.isFinite(sel.sog)?sel.sog:''}&in_port=${Number.isFinite(sel.sog)?0:1}&brg=${sel.brg ?? forwardBearingDeg(sel.prev_lat, sel.prev_lon, sel.lat, sel.lon).toFixed(1)}&from=anomalies&aid=${encodeURIComponent(sel.id)}` : '';
          const voyHref = sel.gvid ? `../03_voyage_history/index.html?imo=${encodeURIComponent(sel.imo||'')}&gvid=${encodeURIComponent(sel.gvid)}&from=anomalies` : '';
          const badgeTxt = sel.severity === 'INFO' ? 'BENIGN' : sel.severity;
          const extraStats = [];
          if (sel.spoofed_pings) extraStats.push(`${sel.spoofed_pings} spoofed pings`);
          if (sel.max_implied_kt) extraStats.push(`max ${Number(sel.max_implied_kt).toLocaleString()} kt implied`);
          if (sel.max_xtd_nm) extraStats.push(`peak ${sel.max_xtd_nm} NM off corridor`);
          if (sel.quarantined_pings) extraStats.push(`${sel.quarantined_pings} ghost pings quarantined`);
          det.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
              <strong>${esc(sel.vessel)}</strong>
              <span class="pill ${sevPillCls(sel.severity)}">${esc(badgeTxt)}</span>
            </div>
            <div class="meta-line">${esc(prettyType(sel.type))} · <span class="mono">${esc(sel.utc.slice(0,16).replace('T',' '))}Z</span>${sel.end_utc && sel.end_utc !== sel.utc ? ` → <span class="mono">${esc(sel.end_utc.slice(11,16))}Z</span>` : ''}</div>
            <div class="meta-line">${esc(sel.detail)}</div>
            ${extraStats.length ? `<div class="meta-line" style="font-size:12px;"><strong>Episode:</strong> ${esc(extraStats.join(' · '))}</div>` : ''}
            <div class="meta-line muted mono">${sel.lat.toFixed(4)}°N, ${sel.lon.toFixed(4)}°E · ${esc(sel.h3_res8 || '—')}</div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:4px;">
              ${canCone ? `<a class="cta-link" href="${coneHref}">Forecast Gap Cone at Blackout Start</a>` : ''}
              ${voyHref ? `<a class="cta-link" href="${voyHref}">Inspect Voyage${sel.voyage_id ? ` (${esc(sel.voyage_id)})` : ''}</a>` : ''}
            </div>`;
        } else {
          det.innerHTML = `<div class="empty-state"><strong>No records match</strong><button type="button" class="chip-btn active" id="btnResetAn">Reset filters</button></div>`;
          det.querySelector('#btnResetAn').addEventListener('click', () => { st.type = 'ALL'; st.limit = 40; patchUI(); renderAll(); });
        }

        const shown = list.slice(0, st.limit);
        document.getElementById('queueTitle').textContent = `${st.src==='ops'?'Benign Queue':'Alert Queue'} (${shown.length} of ${list.length})`;
        const ul = document.getElementById('anomList'); ul.innerHTML = '';
        shown.forEach(a => {
          const b = document.createElement('button'); b.type = 'button'; b.className = 'row-btn' + (a.id === st.selId ? ' active' : '');
          b.dataset.aid = a.id; b.setAttribute('aria-pressed', String(a.id === st.selId));
          const bTxt = a.severity === 'INFO' ? 'BENIGN' : a.severity;
          b.innerHTML = `<span class="row-main"><span class="row-name">${esc(a.id)} · ${esc(a.vessel)}</span><span class="row-sub">${esc(prettyType(a.type))} · ${esc(a.utc.slice(5,16).replace('T',' '))}Z</span></span><span class="pill ${sevPillCls(a.severity)}">${esc(bTxt)}</span>`;
          b.addEventListener('click', () => {
            st.selId = a.id; patchUI();
            if (core.viewMode !== 'nomap') {
              let mnLa = a.lat, mxLa = a.lat, mnLo = a.lon, mxLo = a.lon;
              if (a.prev_lat !== null && a.prev_lat !== undefined) { mnLa = Math.min(mnLa, a.prev_lat); mxLa = Math.max(mxLa, a.prev_lat); mnLo = Math.min(mnLo, a.prev_lon); mxLo = Math.max(mxLo, a.prev_lon); }
              if (a.rec_lat !== null && a.rec_lat !== undefined) { mnLa = Math.min(mnLa, a.rec_lat); mxLa = Math.max(mxLa, a.rec_lat); mnLo = Math.min(mnLo, a.rec_lon); mxLo = Math.max(mxLo, a.rec_lon); }
              if (a.span_pts && a.span_pts.length) { for (const [la, lo] of a.span_pts) { mnLa = Math.min(mnLa, la); mxLa = Math.max(mxLa, la); mnLo = Math.min(mnLo, lo); mxLo = Math.max(mxLo, lo); } }
              const padLa = Math.max(0.28, (mxLa - mnLa) * 0.45), padLo = Math.max(0.36, (mxLo - mnLo) * 0.45);
              const c = cameraForBounds(mnLa - padLa, mxLa + padLa, mnLo - padLo, mxLo + padLo, 0.14);
              animateTo(c.x, c.y, c.scale, false);
            }
          });
          ul.appendChild(b);
        });
        const more = document.getElementById('btnShowMore');
        more.style.display = list.length > st.limit ? 'inline-flex' : 'none';
        more.textContent = `Show ${Math.min(50, list.length - st.limit)} more (${list.length - st.limit} remaining)`;
        if (core.viewMode === 'nomap') renderNoMap();
      }

      // Variant B (No Map): Chronological Severity Swimlane Timeline + Full Evidence Ledger
      function renderNoMap() {
        const el = document.getElementById('abStage'); if (!el) return;
        const list = filtered(), isDay = core.theme === 'chart';
        const hiCnt = list.filter(a => a.severity === 'HIGH').length;
        const medCnt = list.filter(a => a.severity === 'MEDIUM').length;
        const infoCnt = list.filter(a => a.severity === 'INFO').length;
        const lanes = ['IDENTITY_MULTIPLEXING','GNSS_SPOOFING','DARK_AIS_GAP','OFF_CORRIDOR_DETOUR','OPERATIONAL_DELAY','OTHER'];
        const laneOf = a => lanes.includes(a.type) ? a.type : 'OTHER';
        const activeLanes = lanes.filter(l => list.some(a => laneOf(a) === l));
        const W = 880, padL = 146, padR = 24, rowH = 34, topY = 26;
        const H = Math.max(115, topY + Math.max(1, activeLanes.length) * rowH + 22);
        const eps = list.map(a => Date.parse(a.utc) || 0);
        const minE = eps.length ? Math.min(...eps) : 0, maxE = eps.length ? Math.max(...eps) : 1;
        const span = Math.max(3600e3, maxE - minE);
        const xOf = e => padL + ((e - minE) / span) * (W - padL - padR);
        const laneSvg = activeLanes.map((lk, ri) => {
          const y = topY + ri * rowH;
          const pts = list.filter(a => laneOf(a) === lk).map(a => {
            const cx = xOf(Date.parse(a.utc) || minE);
            const sel = a.id === st.selId;
            const col = sevColor(a.severity, isDay);
            return `<circle class="ab-al-dot" data-aid="${esc(a.id)}" tabindex="0" role="button" aria-label="Select ${esc(a.id)}" cx="${cx.toFixed(1)}" cy="${y+17}" r="${sel?8:5.5}" fill="${col}" stroke="${sel?'var(--canvas-ring)':'var(--bg-surface)'}" stroke-width="${sel?2.2:1.2}" style="cursor:pointer;"><title>${esc(a.id)} · ${esc(a.vessel)} · ${esc(a.utc.slice(0,16).replace('T',' '))}Z</title></circle>`;
          }).join('');
          return `<line x1="${padL}" y1="${y+17}" x2="${W-padR}" y2="${y+17}" stroke="var(--border-subtle)"/>
            <text x="8" y="${y+21}" fill="var(--text-secondary)" font-size="12" font-weight="600">${esc(prettyType(lk))}</text>${pts}`;
        }).join('');
        const t0 = minE ? new Date(minE).toISOString().slice(0,10) : '—';
        const t1 = maxE ? new Date(maxE).toISOString().slice(0,10) : '—';
        const trs = list.map(a => {
          const sel = a.id === st.selId;
          const canCone = a.type === 'DARK_AIS_GAP' && a.prev_lat !== null && a.prev_lat !== undefined;
          const coneUrl = canCone ? `../02_gap_cone/index.html?imo=${encodeURIComponent(a.imo||'')}&vtype=${encodeURIComponent(a.vtype||'60')}&lat=${a.prev_lat}&lon=${a.prev_lon}&sog=${Number.isFinite(a.sog)?a.sog:''}&in_port=${Number.isFinite(a.sog)?0:1}&brg=${a.brg ?? forwardBearingDeg(a.prev_lat, a.prev_lon, a.lat, a.lon).toFixed(1)}&from=anomalies&aid=${encodeURIComponent(a.id)}` : '';
          const voyUrl = a.gvid ? `../03_voyage_history/index.html?imo=${encodeURIComponent(a.imo||'')}&gvid=${encodeURIComponent(a.gvid)}&from=anomalies` : '';
          const acts = [];
          if (canCone) acts.push(`<a class="chip-btn" href="${coneUrl}">Gap Cone</a>`);
          if (voyUrl) acts.push(`<a class="chip-btn" href="${voyUrl}">Voyage</a>`);
          const bTxt = a.severity === 'INFO' ? 'BENIGN' : a.severity;
          return `<tr class="is-click${sel?' active':''}" data-aid="${esc(a.id)}">
            <td class="mono"><button type="button" class="ping-time-btn" aria-pressed="${sel}"><strong>${esc(a.id)}</strong></button></td>
            <td><span class="pill ${sevPillCls(a.severity)}">${esc(bTxt)}</span></td>
            <td>${esc(a.vessel)}</td>
            <td>${esc(prettyType(a.type))}</td>
            <td class="mono">${esc(a.utc.slice(0,16).replace('T',' '))}Z</td>
            <td class="wrap">${esc(a.detail)}</td>
            <td>${acts.length ? `<div style="display:flex;gap:4px;flex-wrap:wrap;">${acts.join('')}</div>` : '—'}</td>
          </tr>`;
        }).join('') || `<tr><td colspan="7" style="text-align:center;padding:18px;" class="muted">No records match the current filter.</td></tr>`;
        const pills = [];
        if (hiCnt || st.src !== 'ops') pills.push(`<span class="pill pill-hi">${hiCnt} High</span>`);
        if (medCnt || st.src !== 'ops') pills.push(`<span class="pill pill-warn">${medCnt} Medium</span>`);
        if (infoCnt) pills.push(`<span class="pill pill-info">${infoCnt} Benign</span>`);
        el.innerHTML = `<div class="ab-subbar">
            <div class="ab-sub-left"><span class="ab-summary-txt">${esc(srcLabel())} · Timeline &amp; Ledger</span>${pills.join('')}</div>
            <div class="ab-sub-right"><span class="muted" style="font-size:12px;">Click a timeline marker or row to inspect</span></div>
          </div>
          <div class="ab-scroll">
            <div class="ab-surface">
              <div class="ab-sec-head"><h3 class="ab-sec-title">Incident Distribution (${esc(t0)} → ${esc(t1)})</h3><span class="muted" style="font-size:12px;">Grouped by detection rule</span></div>
              <svg class="ab-svg" viewBox="0 0 ${W} ${H}" role="group" aria-label="Chronological alert swimlane timeline">${laneSvg}</svg>
            </div>
            <div class="ab-table-wrap"><table class="ab-table"><thead><tr><th>ID</th><th>Severity</th><th>Vessel</th><th>Type</th><th>UTC Time</th><th>Evidence Summary</th><th>Action</th></tr></thead><tbody>${trs}</tbody></table></div>
          </div>`;
        el.querySelectorAll('[data-aid]').forEach(n => {
          const go = () => {
            st.selId = n.dataset.aid; patchUI();
            const rn = document.querySelector(`#anomList .row-btn[data-aid="${CSS.escape(st.selId)}"]`);
            if (rn) rn.scrollIntoView({ block: 'nearest' });
          };
          n.addEventListener('click', e => { if (e.target.closest('a')) return; go(); });
          if (n.tagName === 'circle') n.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
        });
      }
      function updateLegend() {
        const isDay = core.theme === 'chart';
        const med = isDay ? '#b45309' : '#f59e0b';
        const hiCol = isDay ? '#b91c1c' : '#ef4444';
        const infoCol = isDay ? '#0369a1' : '#38bdf8';
        legendEl.innerHTML = `<span class="lg-item"><i class="lg-dot" style="background:${hiCol};border-radius:50%"></i>High Severity</span><span class="lg-item"><i class="lg-dot" style="background:${med};border-radius:50%"></i>Off-Corridor / Med</span><span class="lg-item"><i class="lg-dot" style="background:${infoCol};border-radius:50%"></i>Start / Benign Delay</span>`;
        legendEl.classList.remove('hidden');
      }
      function fitView(instant = false) { const c = cameraForBounds(33.1, 35.65, 126.2, 135.8, 0.08); animateTo(c.x, c.y, c.scale, instant); }
      function renderAll() {
        const _rt0 = performance.now();
        ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        const place = createLabelPlacer();
        drawBaseMap({ placeLabel: place });
        const list = filtered(), sea = cssVar('--map-sea'), ringCol = cssVar('--canvas-ring'), isDay = core.theme === 'chart';
        // Draw selected alert on top so its connectors, span track & label win priority
        const ordered = list.slice().sort((a,b) => (a.id === st.selId) - (b.id === st.selId));
        for (const a of ordered) {
          const sel = a.id === st.selId, px = projX(lonToX(a.lon)), py = projY(latToY(a.lat));
          const col = sevColor(a.severity, isDay);
          if (a.span_pts && a.span_pts.length > 1) {
            ctx.beginPath();
            ctx.moveTo(projX(lonToX(a.span_pts[0][1])), projY(latToY(a.span_pts[0][0])));
            for (let i = 1; i < a.span_pts.length; i++) ctx.lineTo(projX(lonToX(a.span_pts[i][1])), projY(latToY(a.span_pts[i][0])));
            ctx.strokeStyle = col; ctx.globalAlpha = sel ? 0.92 : 0.45; ctx.lineWidth = sel ? 3.2 : 1.8; ctx.stroke(); ctx.globalAlpha = 1;
          }
          if (a.prev_lat !== null && a.prev_lon !== null && a.prev_lat !== undefined) {
            const ox = projX(lonToX(a.prev_lon)), oy = projY(latToY(a.prev_lat));
            ctx.beginPath(); ctx.moveTo(ox, oy); ctx.lineTo(px, py);
            ctx.strokeStyle = col; ctx.lineWidth = sel ? 2.8 : 1.5; ctx.setLineDash([5, 4]); ctx.stroke(); ctx.setLineDash([]);
            ctx.beginPath(); ctx.arc(ox, oy, sel ? 5 : 3.2, 0, Math.PI * 2); ctx.fillStyle = isDay?'#0284c7':'#38bdf8'; ctx.fill();
          }
          if (a.rec_lat !== null && a.rec_lon !== null && a.rec_lat !== undefined && a.rec_prev_lat !== null && a.rec_prev_lat !== undefined) {
            const r0x = projX(lonToX(a.rec_prev_lon)), r0y = projY(latToY(a.rec_prev_lat));
            const r1x = projX(lonToX(a.rec_lon)), r1y = projY(latToY(a.rec_lat));
            ctx.beginPath(); ctx.moveTo(r0x, r0y); ctx.lineTo(r1x, r1y);
            ctx.strokeStyle = col; ctx.lineWidth = sel ? 2.8 : 1.5; ctx.setLineDash([5, 4]); ctx.stroke(); ctx.setLineDash([]);
            ctx.beginPath(); ctx.arc(r1x, r1y, sel ? 5.5 : 3.5, 0, Math.PI * 2); ctx.fillStyle = col; ctx.strokeStyle = sea; ctx.lineWidth = 1.4; ctx.fill(); ctx.stroke();
          }
          if (sel) { ctx.beginPath(); ctx.arc(px, py, 14, 0, Math.PI * 2); ctx.strokeStyle = ringCol; ctx.lineWidth = 2; ctx.stroke(); }
          ctx.beginPath(); ctx.arc(px, py, sel ? 7.5 : 5.4, 0, Math.PI * 2);
          ctx.fillStyle = col; ctx.strokeStyle = sea; ctx.lineWidth = 1.6; ctx.fill(); ctx.stroke();
          if (sel || a.id === st.hoverId) place(`${a.id} · ${prettyType(a.type)}`, px + 11, py - 6, cssVar('--text-primary'), '700 12px ui-sans-serif, system-ui, sans-serif');
        }
        ctx.restore();
        finishRenderPerf(_rt0);
      }
      function onCanvasHover(sx, sy) {
        let best = null, bd = 14;
        for (const a of filtered()) { const d = Math.hypot(projX(lonToX(a.lon)) - sx, projY(latToY(a.lat)) - sy); if (d < bd) { bd = d; best = a; } }
        canvas.classList.toggle('is-hovering', !!best);
        if (!best) { tooltipEl.style.display = 'none'; if (st.hoverId) { st.hoverId = null; renderAll(); } return; }
        tooltipEl.style.display = 'block';
        tooltipEl.style.left = Math.max(8, Math.min(viewW - drawerOcc() - 240, sx + 14)) + 'px';
        tooltipEl.style.top = Math.max(8, Math.min(viewH - 130, sy - 10)) + 'px';
        tooltipEl.innerHTML = `<div style="font-weight:700;">${esc(best.id)} · ${esc(prettyType(best.type))}</div><div>${esc(best.vessel)}</div><div class="muted">${esc(best.detail)}</div>`;
        if (st.hoverId !== best.id) { st.hoverId = best.id; renderAll(); }
      }
      function onCanvasClick(sx, sy) {
        let best = null, bd = 16;
        for (const a of filtered()) { const d = Math.hypot(projX(lonToX(a.lon)) - sx, projY(latToY(a.lat)) - sy); if (d < bd) { bd = d; best = a; } }
        if (best) {
          st.selId = best.id; core.drawerOpen = true; applyChrome(); patchUI(); renderAll();
          const rn = document.querySelector(`#anomList .row-btn[data-aid="${CSS.escape(best.id)}"]`);
          if (rn) rn.scrollIntoView({ block: 'nearest' });
        }
      }
      function onEscape() { if (st.type !== 'ALL') { st.type = 'ALL'; st.limit = 40; patchUI(); renderAll(); toast('Filter cleared'); } }
      function onCanvasLeave() { if (st.hoverId) { st.hoverId = null; renderAll(); } }
      document.querySelectorAll('[data-src]').forEach(b => b.addEventListener('click', () => { st.src = b.dataset.src; st.type = 'ALL'; st.limit = 40; const l = filtered(); st.selId = l[0]?.id || null; patchUI(); renderAll(); }));
      document.getElementById('sortSel').addEventListener('change', e => { st.sortBy = e.target.value; patchUI(); });
      document.getElementById('btnShowMore').addEventListener('click', () => { st.limit += 50; patchUI(); });
      document.getElementById('btnExportAnom').addEventListener('click', () => {
        downloadCsv(`anomalies_${st.src}.csv`, ['ID','Severity','Type','Vessel','IMO','UTC','Lat','Lon','H3_Res8','Detail'],
          filtered().map(a => [a.id, a.severity, a.type, a.vessel, a.imo, a.utc, a.lat, a.lon, a.h3_res8, a.detail]));
      });
      initChrome(); renderHealth(); updateLegend(); patchUI(); resize(true);
    """
    return wrap_page(tab=TABS[6], toolbar_extra="", stage_extra="", drawer_html=drawer, tab_js=js)


# ---------------------------------------------------------------------------
# TAB 8: Reference WPI Ports (3,804) + East Asia OSM Small Ports & Anchorages (1,665)
# ---------------------------------------------------------------------------
def build_tab_08() -> str:
    tb = """<span class="tb-divider" aria-hidden="true"></span>
          <input type="search" class="tb-search" style="width:230px;" id="wpiSearch" placeholder="Search port, site, UNLOCODE…" aria-label="Search ports and small sites" />
          <button type="button" class="tb-btn" id="btnAddPort" title="Add a new NGA port or OSM small site">+ Add Port</button>"""
    drawer = """<section class="sec">
              <div class="seg-group" role="group" aria-label="Reference region filter">
                <button type="button" class="seg-btn active" data-reg="ea">East Asia</button>
                <button type="button" class="seg-btn" data-reg="incheon">Incheon Area</button>
                <button type="button" class="seg-btn" data-reg="ap">Asia-Pac</button>
                <button type="button" class="seg-btn" data-reg="global">Global</button>
              </div>
              <div class="chip-row" id="sizeChips" role="group" aria-label="NGA harbor size filter"></div>
              <div class="seg-group c3 map-only-ctrl" role="group" aria-label="H3 port density layer">
                <button type="button" class="seg-btn active" data-h3="off">H3 Off</button>
                <button type="button" class="seg-btn" data-h3="r3">H3 Res 3</button>
                <button type="button" class="seg-btn" data-h3="r4">H3 Res 4</button>
              </div>
            </section>
            <section class="sec" id="selPortSec"></section>
            <section class="sec">
              <div class="seg-group" role="tablist" aria-label="Site catalog list">
                <button type="button" class="seg-btn active" role="tab" aria-selected="true" aria-controls="wpiListPanel" data-ltab="wpi" id="tabWpi">NGA Ports</button>
                <button type="button" class="seg-btn" role="tab" aria-selected="false" aria-controls="wpiListPanel" data-ltab="osm" id="tabOsm">Small Sites</button>
              </div>
              <div id="wpiListPanel" role="tabpanel" aria-labelledby="tabWpi">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <h3 class="sec-title" id="matchTitle">Matched NGA Ports</h3>
                <button type="button" class="chip-btn" id="btnExportWpi">CSV</button>
              </div>
              <div class="list-stack list-scroll" style="max-height:220px;" id="wpiList"></div>
              <button type="button" class="cta-btn cta-secondary" id="btnShowMore" style="display:none;">Show 50 more</button>
              </div>
            </section>
            <details class="adv-sec" id="portEditsSec">
              <summary><span id="portEditsTitle">Port Edits &amp; Import/Export</span><span class="chev-ico" aria-hidden="true"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></span></summary>
              <div class="adv-body">
                <div class="meta-line muted" id="portEditsSummary">No local overrides yet. Edits persist in browser storage and optionally sync to <code>reference/port_overrides.json</code>.</div>
                <div class="pe-status" id="portSyncStatus"></div>
                <div class="pe-bar">
                  <button type="button" class="chip-btn" id="btnPeExport">Export JSON</button>
                  <button type="button" class="chip-btn" id="btnPeImport">Import JSON</button>
                  <button type="button" class="chip-btn" id="btnPeServerSave">Save to Repo</button>
                  <button type="button" class="chip-btn pe-danger" id="btnPeReset">Reset All</button>
                  <input type="file" id="peImportFile" accept=".json,application/json" style="display:none;" />
                </div>
              </div>
            </details>
            <details class="adv-sec">
              <summary><span id="osmSummaryTitle">Small Site Layers (OSM)</span><span class="chev-ico" aria-hidden="true"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></span></summary>
              <div class="adv-body">
                <label class="toggle-row"><span><i class="swatch" style="background:#f97316;border-radius:50%"></i>Anchorages</span><span class="cnt-tag" id="cntAnch">0</span><input type="checkbox" id="chkAnch" checked /></label>
                <label class="toggle-row"><span><i class="swatch" style="background:#14b8a6;border-radius:50%"></i>Small Harbors</span><span class="cnt-tag" id="cntHarb">0</span><input type="checkbox" id="chkHarb" checked /></label>
                <label class="toggle-row"><span><i class="swatch" style="background:#38bdf8;border-radius:50%"></i>Ferry Terminals</span><span class="cnt-tag" id="cntFerry">0</span><input type="checkbox" id="chkFerry" checked /></label>
                <label class="toggle-row"><span><i class="swatch" style="background:#a78bfa;border-radius:50%"></i>Marinas</span><span class="cnt-tag" id="cntMar">0</span><input type="checkbox" id="chkMar" /></label>
                <div class="meta-line muted" id="osmAttr"></div>
              </div>
            </details>"""
    js = r"""
      const WPI = STORE.wpi;
      if (!WPI) { initChrome(); resize(true); showMissingDataError('wpi.data.js'); return; }
      setBrandAsOf(WPI.osm_meta && WPI.osm_meta.fetched_utc);
      const SIZE_COLORS_DARK = { 'Large':'#f5b963', 'Medium':'#22d3ee', 'Small':'#38bdf8', 'Very Small':'#94a3b8', 'Unknown':'#64748b' };
      const SIZE_COLORS_DAY  = { 'Large':'#b45309', 'Medium':'#0369a1', 'Small':'#1d4ed8', 'Very Small':'#475569', 'Unknown':'#64748b' };
      function sizeColor(sz) { return (core.theme === 'chart' ? SIZE_COLORS_DAY : SIZE_COLORS_DARK)[sz] || '#64748b'; }
      const OSM_COLORS_DARK = { anchorage:'#f97316', harbour:'#14b8a6', ferry_terminal:'#38bdf8', marina:'#a78bfa' };
      const OSM_COLORS_DAY  = { anchorage:'#c2410c', harbour:'#0f766e', ferry_terminal:'#0369a1', marina:'#6d28d9' };
      function osmColor(cat) { return (core.theme === 'chart' ? OSM_COLORS_DAY : OSM_COLORS_DARK)[cat] || (core.theme === 'chart' ? '#0f766e' : '#14b8a6'); }
      const OSM_LABELS = { anchorage:'Anchorage', harbour:'Small Harbor', ferry_terminal:'Ferry Terminal', marina:'Marina' };

      // Immutable built-in snapshots so Edits / Reverts / Resets are always deterministic
      const OVERRIDES_KEY = 'simsim_port_overrides_v1';
      const origWpiList = (WPI.ports || []).map(p => p.slice());
      const origWpiMap = new Map(origWpiList.map(p => [String(p[0]), p]));
      function osmSiteKey(s) { return `${String(s[0]).trim()}|${Number(s[2]).toFixed(4)}|${Number(s[3]).toFixed(4)}`; }
      const origOsmList = (WPI.osm_sites || []).map(s => s.slice());
      const origOsmMap = new Map(origOsmList.map(s => [osmSiteKey(s), s]));

      function emptyOverrides() { return { version: 1, updated_utc: '', wpi_edits: {}, wpi_added: [], osm_edits: {}, osm_added: [] }; }
      function normalizeOverrides(raw) {
        if (!raw || typeof raw !== 'object') return emptyOverrides();
        return {
          version: 1,
          updated_utc: typeof raw.updated_utc === 'string' ? raw.updated_utc : '',
          wpi_edits: (raw.wpi_edits && typeof raw.wpi_edits === 'object' && !Array.isArray(raw.wpi_edits)) ? raw.wpi_edits : {},
          wpi_added: Array.isArray(raw.wpi_added) ? raw.wpi_added : [],
          osm_edits: (raw.osm_edits && typeof raw.osm_edits === 'object' && !Array.isArray(raw.osm_edits)) ? raw.osm_edits : {},
          osm_added: Array.isArray(raw.osm_added) ? raw.osm_added : [],
        };
      }
      function loadLocalOverrides() {
        try {
          const s = localStorage.getItem(OVERRIDES_KEY);
          return s ? normalizeOverrides(JSON.parse(s)) : emptyOverrides();
        } catch { return emptyOverrides(); }
      }
      function overrideCount(ov) {
        return Object.keys(ov.wpi_edits).length + ov.wpi_added.length + Object.keys(ov.osm_edits).length + ov.osm_added.length;
      }

      let portOverrides = loadLocalOverrides();
      let osmSites = [];
      let wpiMeta = [];   // parallel to WPI.ports: { id, origin: 'builtin'|'added', addedIdx, edited }
      let osmMeta = [];   // parallel to osmSites:  { key, origin: 'builtin'|'added', addedIdx, edited }
      const editedWpiIds = new Set();
      const customWpiIds = new Set();
      const editedOsmKeys = new Set();
      const customOsmIdxs = new Set();

      function applyOverridesToCatalog() {
        editedWpiIds.clear(); customWpiIds.clear(); editedOsmKeys.clear(); customOsmIdxs.clear();
        const nextWpi = []; wpiMeta = [];
        for (const base of origWpiList) {
          const wid = String(base[0]);
          const ed = portOverrides.wpi_edits[wid];
          if (ed && ed.deleted) continue;
          if (ed && typeof ed === 'object') {
            editedWpiIds.add(wid);
            nextWpi.push([
              wid,
              String(ed.name ?? base[1]),
              String(ed.country ?? base[2]),
              String(ed.unlocode ?? base[3]),
              String(ed.size ?? base[4]),
              Number.isFinite(Number(ed.lat)) ? Number(Number(ed.lat).toFixed(4)) : base[5],
              Number.isFinite(Number(ed.lon)) ? Number(Number(ed.lon).toFixed(4)) : base[6],
              Number.isFinite(Number(ed.radius_nm)) ? Number(Number(ed.radius_nm).toFixed(2)) : base[7],
              String(ed.shelter ?? base[8]),
              String(ed.swell ?? base[9]),
              String(ed.tide ?? base[10]),
              String(ed.pilotage ?? base[11]),
              String(ed.tugs ?? base[12]),
            ]);
            wpiMeta.push({ id: wid, origin: 'builtin', addedIdx: -1, edited: true });
          } else {
            nextWpi.push(base.slice());
            wpiMeta.push({ id: wid, origin: 'builtin', addedIdx: -1, edited: false });
          }
        }
        portOverrides.wpi_added.forEach((add, idx) => {
          if (!add || add.deleted) return;
          const wid = String(add.wpi_num || add.id || `CUSTOM-${idx + 1}`);
          customWpiIds.add(wid);
          nextWpi.push([
            wid,
            String(add.name || 'Unnamed Port'),
            String(add.country || ''),
            String(add.unlocode || ''),
            String(add.size || 'Small'),
            Number(Number(add.lat || 0).toFixed(4)),
            Number(Number(add.lon || 0).toFixed(4)),
            Number(Number(add.radius_nm || 1.5).toFixed(2)),
            String(add.shelter || '—'),
            String(add.swell || '—'),
            String(add.tide || '—'),
            String(add.pilotage || '—'),
            String(add.tugs || '—'),
          ]);
          wpiMeta.push({ id: wid, origin: 'added', addedIdx: idx, edited: true });
        });
        WPI.ports = nextWpi;

        const nextOsm = []; osmMeta = [];
        for (const base of origOsmList) {
          const key = osmSiteKey(base);
          const ed = portOverrides.osm_edits[key];
          if (ed && ed.deleted) continue;
          if (ed && typeof ed === 'object') {
            editedOsmKeys.add(key);
            nextOsm.push([
              String(ed.name ?? base[0]),
              String(ed.category ?? base[1]),
              Number.isFinite(Number(ed.lat)) ? Number(Number(ed.lat).toFixed(4)) : base[2],
              Number.isFinite(Number(ed.lon)) ? Number(Number(ed.lon).toFixed(4)) : base[3],
              String(ed.alt_name ?? (base[4] || '')),
            ]);
            osmMeta.push({ key, origin: 'builtin', addedIdx: -1, edited: true });
          } else {
            nextOsm.push(base.slice());
            osmMeta.push({ key, origin: 'builtin', addedIdx: -1, edited: false });
          }
        }
        portOverrides.osm_added.forEach((add, idx) => {
          if (!add || add.deleted) return;
          customOsmIdxs.add(idx);
          nextOsm.push([
            String(add.name || 'Unnamed Site'),
            String(add.category || 'harbour'),
            Number(Number(add.lat || 0).toFixed(4)),
            Number(Number(add.lon || 0).toFixed(4)),
            String(add.alt_name || ''),
          ]);
          osmMeta.push({ key: `CUSTOM_OSM_${idx}`, origin: 'added', addedIdx: idx, edited: true });
        });
        osmSites = nextOsm;
        WPI.osm_sites = nextOsm;
      }

      const st = {
        q:'', reg:'ea', size:'ALL', listTab:'wpi', h3:'off', limit: 60,
        selIdx: -1, selOsm: -1, filtered: [], osmFiltered: [],
        showAnch:true, showHarb:true, showFerry:true, showMar:false,
        editMode: false, isAdd: false, editKind: 'wpi', editOrigin: 'builtin', editKey: '', editAddedIdx: -1,
        draft: null, pickMode: false, pinDragging: false, formErr: '', confirmDelete: false, confirmReset: false, syncMsg: ''
      };

      async function persistOverrides(syncServer = true) {
        portOverrides.updated_utc = new Date().toISOString().replace(/\.\d+Z$/, 'Z');
        try { localStorage.setItem(OVERRIDES_KEY, JSON.stringify(portOverrides)); } catch {}
        st.syncMsg = 'Saved locally in browser';
        updateEditsPanel();
        if (syncServer && location.protocol.startsWith('http')) {
          try {
            const resp = await fetch('/api/ports/overrides', {
              method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(portOverrides),
            });
            if (resp.ok) {
              st.syncMsg = 'Saved to reference/port_overrides.json';
              updateEditsPanel();
            }
          } catch {}
        }
      }
      async function fetchServerOverrides() {
        if (!location.protocol.startsWith('http')) return;
        try {
          const resp = await fetch('/api/ports/overrides');
          if (!resp.ok) return;
          const srv = normalizeOverrides(await resp.json());
          const srvCnt = overrideCount(srv), locCnt = overrideCount(portOverrides);
          if (srvCnt > 0 && (locCnt === 0 || (srv.updated_utc && srv.updated_utc > (portOverrides.updated_utc || '')))) {
            portOverrides = srv;
            try { localStorage.setItem(OVERRIDES_KEY, JSON.stringify(portOverrides)); } catch {}
            applyOverridesToCatalog();
            st.syncMsg = 'Loaded from reference/port_overrides.json';
            runFilter(); patchUI(); renderAll();
          }
        } catch {}
      }

      function updateEditsPanel() {
        const cnt = overrideCount(portOverrides);
        const delWpi = Object.values(portOverrides.wpi_edits).filter(x => x && x.deleted).length;
        const delOsm = Object.values(portOverrides.osm_edits).filter(x => x && x.deleted).length;
        const titleEl = document.getElementById('portEditsTitle');
        const sumEl = document.getElementById('portEditsSummary');
        const stEl = document.getElementById('portSyncStatus');
        const resetBtn = document.getElementById('btnPeReset');
        if (titleEl) titleEl.textContent = cnt > 0 ? `Port Edits (${cnt} change${cnt === 1 ? '' : 's'})` : 'Port Edits & Import/Export';
        if (sumEl) {
          if (cnt === 0) {
            sumEl.innerHTML = 'No overrides yet. Edits persist in browser storage and sync to <code>reference/port_overrides.json</code> when served locally.';
          } else {
            const parts = [];
            if (Object.keys(portOverrides.wpi_edits).length) parts.push(`${Object.keys(portOverrides.wpi_edits).length} NGA edited${delWpi ? ` (${delWpi} deleted)` : ''}`);
            if (portOverrides.wpi_added.length) parts.push(`${portOverrides.wpi_added.length} NGA added`);
            if (Object.keys(portOverrides.osm_edits).length) parts.push(`${Object.keys(portOverrides.osm_edits).length} OSM edited${delOsm ? ` (${delOsm} deleted)` : ''}`);
            if (portOverrides.osm_added.length) parts.push(`${portOverrides.osm_added.length} OSM added`);
            sumEl.textContent = parts.join(' · ') + (portOverrides.updated_utc ? ` · ${portOverrides.updated_utc.slice(0,16).replace('T',' ')}Z` : '');
          }
        }
        if (stEl) stEl.textContent = st.syncMsg || '';
        if (resetBtn) resetBtn.textContent = st.confirmReset ? 'Confirm Reset' : 'Reset All';
      }

      applyOverridesToCatalog();
      document.getElementById('osmAttr').textContent = `${(WPI.osm_meta&&WPI.osm_meta.license)||'© OpenStreetMap contributors (ODbL)'} · ${((WPI.osm_meta&&WPI.osm_meta.incheon_gyeongin_count)||0)} sites in Incheon / Gyeongin`;

      const packH3 = list => (list || []).map(([cid, cnt, v]) => { const a = new Float32Array(v.length); for (let k = 0; k < v.length; k += 2) { a[k] = lonToX(v[k+1]/WPI.h3_scale); a[k+1] = latToY(v[k]/WPI.h3_scale); } return { cid, cnt, xy: a }; });
      const r3 = packH3(WPI.h3_r3), r4 = packH3(WPI.h3_r4);

      const sizeChips = document.getElementById('sizeChips');
      ['ALL','Large','Medium','Small','Very Small','Unknown'].forEach(sz => {
        const b = document.createElement('button'); b.type = 'button'; b.className = 'chip-btn' + (sz==='ALL'?' active':'');
        b.dataset.sz = sz; b.textContent = sz === 'ALL' ? 'All Sizes' : sz;
        b.addEventListener('click', () => { st.size = sz; st.limit = 60; runFilter(); patchUI(); renderAll(); });
        sizeChips.appendChild(b);
      });

      function inRegion(lat, lon) {
        if (st.reg === 'ea') return lon >= 100 && lon <= 155 && lat >= 15 && lat <= 50;
        if (st.reg === 'incheon') return lon >= 126.20 && lon <= 127.00 && lat >= 37.20 && lat <= 37.80;
        if (st.reg === 'ap') return lon >= 60 && lon <= 160 && lat >= -15 && lat <= 55;
        return true;
      }
      function osmVisible(s) {
        const c = s[1];
        if (c === 'anchorage' && !st.showAnch) return false;
        if (c === 'harbour' && !st.showHarb) return false;
        if (c === 'ferry_terminal' && !st.showFerry) return false;
        if (c === 'marina' && !st.showMar) return false;
        const q = st.q.trim().toLowerCase();
        if (q && !`${s[0]} ${s[4]||''} ${c}`.toLowerCase().includes(q)) return false;
        return inRegion(s[2], s[3]);
      }
      function runFilter() {
        const q = st.q.trim().toLowerCase(), out = [];
        for (let i = 0; i < WPI.ports.length; i++) {
          const p = WPI.ports[i];
          if (!inRegion(p[5], p[6])) continue;
          if (st.size !== 'ALL' && p[4] !== st.size) continue;
          if (q && !`${p[0]} ${p[1]} ${p[2]} ${p[3]}`.toLowerCase().includes(q)) continue;
          out.push(i);
        }
        st.filtered = out;
        if (!st.editMode && !out.includes(st.selIdx)) st.selIdx = out.length ? out[0] : -1;

        const osmOut = [], rc = { anchorage:0, harbour:0, ferry_terminal:0, marina:0 };
        for (let i = 0; i < osmSites.length; i++) {
          const s = osmSites[i];
          if (!inRegion(s[2], s[3])) continue;
          if (rc[s[1]] !== undefined) rc[s[1]]++;
          if (osmVisible(s)) osmOut.push(i);
        }
        st.osmFiltered = osmOut;
        document.getElementById('cntAnch').textContent = String(rc.anchorage);
        document.getElementById('cntHarb').textContent = String(rc.harbour);
        document.getElementById('cntFerry').textContent = String(rc.ferry_terminal);
        document.getElementById('cntMar').textContent = String(rc.marina);
        const totRegOsm = rc.anchorage + rc.harbour + rc.ferry_terminal + rc.marina;
        const zoomHint = (st.reg !== 'incheon' && core.camScale < 3200) ? ' · zoom in to show markers' : '';
        document.getElementById('osmSummaryTitle').textContent = `Small Site Layers (${osmOut.length.toLocaleString()} shown · ${totRegOsm.toLocaleString()} in region${zoomHint})`;
      }

      function badgeForWpi(wi) {
        const m = wpiMeta[wi];
        if (!m || !m.edited) return '';
        return m.origin === 'added' ? ' <span class="pill pill-edited">Custom</span>' : ' <span class="pill pill-edited">Edited</span>';
      }
      function badgeForOsm(oi) {
        const m = osmMeta[oi];
        if (!m || !m.edited) return '';
        return m.origin === 'added' ? ' <span class="pill pill-edited">Custom</span>' : ' <span class="pill pill-edited">Edited</span>';
      }

      function syncCanvasCursor() {
        canvas.classList.toggle('is-picking', !!st.pickMode);
        canvas.classList.toggle('is-pin-drag', !!st.pinDragging);
      }

      function enterEditCurrent(startPick = false) {
        st.formErr = ''; st.confirmDelete = false; st.isAdd = false;
        if (st.selOsm >= 0 && osmSites[st.selOsm]) {
          const s = osmSites[st.selOsm], m = osmMeta[st.selOsm];
          st.editMode = true; st.editKind = 'osm'; st.editOrigin = m.origin; st.editKey = m.key; st.editAddedIdx = m.addedIdx;
          st.draft = { name: s[0], alt_name: s[4] || '', category: s[1], lat: s[2], lon: s[3] };
        } else if (st.selIdx >= 0 && WPI.ports[st.selIdx]) {
          const p = WPI.ports[st.selIdx], m = wpiMeta[st.selIdx];
          st.editMode = true; st.editKind = 'wpi'; st.editOrigin = m.origin; st.editKey = m.id; st.editAddedIdx = m.addedIdx;
          st.draft = {
            wpi_num: p[0], name: p[1], country: p[2], unlocode: p[3], size: p[4] || 'Unknown',
            lat: p[5], lon: p[6], radius_nm: p[7] || 1.5,
            shelter: p[8] || '—', swell: p[9] || '—', tide: p[10] || '—', pilotage: p[11] || '—', tugs: p[12] || '—'
          };
        } else { return; }
        st.pickMode = !!startPick;
        core.drawerOpen = true;
        applyChrome(); syncCanvasCursor(); patchUI(); renderAll();
        if (st.pickMode) toast('Click map to set location (or drag the amber pin) — Esc cancels');
      }

      function enterAddMode(kind) {
        const k = kind || st.listTab || 'wpi';
        const ctr = screenToLatLon((viewW - drawerOcc()) * 0.5, viewH * 0.5);
        const lat = Number(Math.max(-85, Math.min(85, ctr[0])).toFixed(4));
        const lon = Number(Math.max(-180, Math.min(180, ctr[1])).toFixed(4));
        st.editMode = true; st.isAdd = true; st.editKind = k; st.editOrigin = 'added'; st.editKey = ''; st.editAddedIdx = -1;
        st.formErr = ''; st.confirmDelete = false; st.pickMode = true;
        if (k === 'osm') {
          st.draft = { name: '', alt_name: '', category: 'harbour', lat, lon };
        } else {
          st.draft = {
            wpi_num: `CUST-${Date.now().toString(36).toUpperCase().slice(-5)}`,
            name: '', country: '', unlocode: '', size: 'Small',
            lat, lon, radius_nm: 1.5,
            shelter: '—', swell: '—', tide: '—', pilotage: '—', tugs: '—'
          };
        }
        core.drawerOpen = true;
        applyChrome(); syncCanvasCursor(); patchUI(); renderAll();
        toast('Drag the amber pin or click the map to place the new port');
      }

      function exitEditMode() {
        st.editMode = false; st.isAdd = false; st.draft = null;
        st.pickMode = false; st.pinDragging = false; st.formErr = ''; st.confirmDelete = false;
        canvas.classList.remove('is-picking', 'is-pin-hover', 'is-pin-drag');
        patchUI(); renderAll();
      }

      function syncDraftInputsToDom() {
        const laEl = document.getElementById('peLat');
        const loEl = document.getElementById('peLon');
        if (laEl && st.draft) laEl.value = Number(st.draft.lat).toFixed(4);
        if (loEl && st.draft) loEl.value = Number(st.draft.lon).toFixed(4);
      }

      function saveDraft() {
        if (!st.draft) return;
        const d = st.draft;
        const name = String(d.name || '').trim();
        const lat = Number(d.lat), lon = Number(d.lon);
        if (!name) { st.formErr = 'Port name is required.'; patchUI(); return; }
        if (!Number.isFinite(lat) || lat < -85 || lat > 85) { st.formErr = 'Latitude must be between -85 and 85.'; patchUI(); return; }
        if (!Number.isFinite(lon) || lon < -180 || lon > 180) { st.formErr = 'Longitude must be between -180 and 180.'; patchUI(); return; }

        const latR = Number(lat.toFixed(4)), lonR = Number(lon.toFixed(4));
        if (st.editKind === 'osm') {
          const rec = { name, category: String(d.category || 'harbour'), lat: latR, lon: lonR, alt_name: String(d.alt_name || '').trim() };
          if (st.isAdd) {
            portOverrides.osm_added.push(rec);
            applyOverridesToCatalog();
            st.listTab = 'osm'; st.selOsm = osmSites.length - 1;
          } else if (st.editOrigin === 'added') {
            portOverrides.osm_added[st.editAddedIdx] = rec;
            applyOverridesToCatalog();
            st.selOsm = osmMeta.findIndex(m => m.origin === 'added' && m.addedIdx === st.editAddedIdx);
          } else {
            portOverrides.osm_edits[st.editKey] = rec;
            applyOverridesToCatalog();
            st.selOsm = osmMeta.findIndex(m => m.key === st.editKey);
          }
        } else {
          const rad = Number(d.radius_nm);
          if (!Number.isFinite(rad) || rad <= 0) { st.formErr = 'Radius (NM) must be greater than 0.'; patchUI(); return; }
          const rec = {
            wpi_num: String(d.wpi_num || `CUST-${Date.now().toString(36).toUpperCase().slice(-5)}`).trim(),
            name, country: String(d.country || '').trim(), unlocode: String(d.unlocode || '').trim(),
            size: String(d.size || 'Unknown'), lat: latR, lon: lonR, radius_nm: Number(rad.toFixed(2)),
            shelter: String(d.shelter || '—').trim(), swell: String(d.swell || '—').trim(),
            tide: String(d.tide || '—').trim(), pilotage: String(d.pilotage || '—').trim(), tugs: String(d.tugs || '—').trim(),
          };
          if (st.isAdd) {
            portOverrides.wpi_added.push(rec);
            applyOverridesToCatalog();
            st.listTab = 'wpi'; st.selOsm = -1; st.selIdx = WPI.ports.length - 1;
          } else if (st.editOrigin === 'added') {
            portOverrides.wpi_added[st.editAddedIdx] = rec;
            applyOverridesToCatalog();
            st.selOsm = -1; st.selIdx = wpiMeta.findIndex(m => m.origin === 'added' && m.addedIdx === st.editAddedIdx);
          } else {
            const { wpi_num: _ignore, ...editObj } = rec;
            portOverrides.wpi_edits[st.editKey] = editObj;
            applyOverridesToCatalog();
            st.selOsm = -1; st.selIdx = wpiMeta.findIndex(m => m.id === st.editKey);
          }
        }
        persistOverrides(true);
        st.editMode = false; st.isAdd = false; st.draft = null; st.pickMode = false; st.pinDragging = false; st.formErr = ''; st.confirmDelete = false;
        canvas.classList.remove('is-picking', 'is-pin-hover', 'is-pin-drag');
        runFilter(); patchUI(); renderAll();
        toast(`Saved "${name}" (${latR.toFixed(4)}°, ${lonR.toFixed(4)}°)`);
      }

      function revertCurrent() {
        if (st.selOsm >= 0 && osmMeta[st.selOsm]) {
          const m = osmMeta[st.selOsm];
          if (m.origin === 'builtin' && portOverrides.osm_edits[m.key]) {
            delete portOverrides.osm_edits[m.key];
            applyOverridesToCatalog();
            persistOverrides(true);
            st.selOsm = osmMeta.findIndex(x => x.key === m.key);
            exitEditMode(); runFilter(); patchUI(); renderAll();
            toast('Reverted site to built-in default');
          }
        } else if (st.selIdx >= 0 && wpiMeta[st.selIdx]) {
          const m = wpiMeta[st.selIdx];
          if (m.origin === 'builtin' && portOverrides.wpi_edits[m.id]) {
            delete portOverrides.wpi_edits[m.id];
            applyOverridesToCatalog();
            persistOverrides(true);
            st.selIdx = wpiMeta.findIndex(x => x.id === m.id);
            exitEditMode(); runFilter(); patchUI(); renderAll();
            toast('Reverted port to built-in default');
          }
        }
      }

      function deleteCurrent() {
        if (st.isAdd) { exitEditMode(); return; }
        if (!st.confirmDelete) { st.confirmDelete = true; patchUI(); return; }
        const label = (st.draft && st.draft.name) || 'port';
        if (st.editKind === 'osm') {
          if (st.editOrigin === 'added') portOverrides.osm_added.splice(st.editAddedIdx, 1);
          else portOverrides.osm_edits[st.editKey] = { deleted: true };
          st.selOsm = -1;
        } else {
          if (st.editOrigin === 'added') portOverrides.wpi_added.splice(st.editAddedIdx, 1);
          else portOverrides.wpi_edits[st.editKey] = { deleted: true };
          st.selIdx = -1;
        }
        applyOverridesToCatalog();
        persistOverrides(true);
        st.editMode = false; st.isAdd = false; st.draft = null; st.pickMode = false; st.pinDragging = false; st.confirmDelete = false;
        canvas.classList.remove('is-picking', 'is-pin-hover', 'is-pin-drag');
        runFilter(); patchUI(); renderAll();
        toast(`Removed "${label}"`);
      }

      function renderPortEditForm(sp) {
        const d = st.draft;
        document.getElementById('drawerTitle').textContent = st.isAdd ? 'Add New Port' : `Edit ${d.name || 'Port'}`;
        document.getElementById('drawerSub').textContent = st.editKind === 'osm' ? 'OSM Small Site · Edit metadata & location' : 'NGA WPI Port · Edit metadata & location';
        const kindSwitch = st.isAdd ? `<div class="seg-group" role="group" aria-label="New site catalog">
            <button type="button" class="seg-btn${st.editKind==='wpi'?' active':''}" data-addkind="wpi">NGA Port</button>
            <button type="button" class="seg-btn${st.editKind==='osm'?' active':''}" data-addkind="osm">Small Site</button>
          </div>` : '';
        const isEditedBuiltin = !st.isAdd && st.editOrigin === 'builtin' && (st.editKind === 'osm' ? !!portOverrides.osm_edits[st.editKey] : !!portOverrides.wpi_edits[st.editKey]);
        let fields = '';
        if (st.editKind === 'osm') {
          const catOpts = ['harbour','ferry_terminal','anchorage','marina'].map(c => `<option value="${c}"${d.category===c?' selected':''}>${OSM_LABELS[c]}</option>`).join('');
          fields = `<div class="pe-grid">
            <label class="pe-field span2"><span class="pe-label">Site Name</span><input class="pe-input" id="peName" value="${esc(d.name)}" placeholder="e.g. Songdo Ferry Pier" /></label>
            <label class="pe-field span2"><span class="pe-label">Local / Alt Name</span><input class="pe-input" id="peAlt" value="${esc(d.alt_name)}" placeholder="Optional" /></label>
            <label class="pe-field span2"><span class="pe-label">Category</span><select class="pe-select" id="peCat">${catOpts}</select></label>
            <label class="pe-field"><span class="pe-label">Latitude (°)</span><input class="pe-input mono" id="peLat" type="number" step="0.0001" min="-85" max="85" value="${Number(d.lat).toFixed(4)}" /></label>
            <label class="pe-field"><span class="pe-label">Longitude (°)</span><input class="pe-input mono" id="peLon" type="number" step="0.0001" min="-180" max="180" value="${Number(d.lon).toFixed(4)}" /></label>
          </div>`;
        } else {
          const szOpts = ['Large','Medium','Small','Very Small','Unknown'].map(sz => `<option value="${sz}"${d.size===sz?' selected':''}>${sz}</option>`).join('');
          fields = `<div class="pe-grid">
            <label class="pe-field span2"><span class="pe-label">Port Name</span><input class="pe-input" id="peName" value="${esc(d.name)}" placeholder="e.g. Busan New Port" /></label>
            <label class="pe-field"><span class="pe-label">Country</span><input class="pe-input" id="peCountry" value="${esc(d.country)}" placeholder="South Korea" /></label>
            <label class="pe-field"><span class="pe-label">UN/LOCODE</span><input class="pe-input mono" id="peUnlo" value="${esc(d.unlocode)}" placeholder="KR PUS" /></label>
            <label class="pe-field"><span class="pe-label">Harbor Size</span><select class="pe-select" id="peSize">${szOpts}</select></label>
            <label class="pe-field"><span class="pe-label">Radius (NM)</span><input class="pe-input mono" id="peRad" type="number" step="0.1" min="0.1" value="${Number(d.radius_nm)}" /></label>
            <label class="pe-field"><span class="pe-label">Latitude (°)</span><input class="pe-input mono" id="peLat" type="number" step="0.0001" min="-85" max="85" value="${Number(d.lat).toFixed(4)}" /></label>
            <label class="pe-field"><span class="pe-label">Longitude (°)</span><input class="pe-input mono" id="peLon" type="number" step="0.0001" min="-180" max="180" value="${Number(d.lon).toFixed(4)}" /></label>
            <label class="pe-field"><span class="pe-label">Shelter</span><input class="pe-input" id="peShelter" value="${esc(d.shelter)}" /></label>
            <label class="pe-field"><span class="pe-label">Swell</span><input class="pe-input" id="peSwell" value="${esc(d.swell)}" /></label>
            <label class="pe-field"><span class="pe-label">Tide</span><input class="pe-input" id="peTide" value="${esc(d.tide)}" /></label>
            <label class="pe-field"><span class="pe-label">Pilotage</span><input class="pe-input" id="pePilot" value="${esc(d.pilotage)}" /></label>
            <label class="pe-field span2"><span class="pe-label">Tugs</span><input class="pe-input" id="peTugs" value="${esc(d.tugs)}" /></label>
          </div>`;
        }
        sp.innerHTML = `<div class="port-edit-form">
          ${kindSwitch}
          <div class="pe-hint">${st.pickMode ? 'Map pick active: click anywhere on the chart or drag the amber pin.' : 'Drag the amber pin on the map, edit coordinates below, or toggle Pick on Map.'}</div>
          ${fields}
          ${st.formErr ? `<div class="pe-err">${esc(st.formErr)}</div>` : ''}
          <div class="pe-actions">
            <button type="button" class="chip-btn${st.pickMode?' active':''}" id="btnPePick">${st.pickMode ? 'Picking on Map…' : 'Pick on Map'}</button>
            <button type="button" class="chip-btn active" id="btnPeSave">Save</button>
            <button type="button" class="chip-btn" id="btnPeCancel">Cancel</button>
            ${isEditedBuiltin ? `<button type="button" class="chip-btn" id="btnPeRevert">Revert</button>` : ''}
            ${!st.isAdd ? `<button type="button" class="chip-btn pe-danger" id="btnPeDelete">${st.confirmDelete ? 'Confirm Delete' : 'Delete'}</button>` : ''}
          </div>
        </div>`;

        sp.querySelectorAll('[data-addkind]').forEach(b => b.addEventListener('click', () => enterAddMode(b.dataset.addkind)));
        const bind = (id, key, isNum = false, reRender = false) => {
          const el = document.getElementById(id); if (!el) return;
          el.addEventListener('input', () => {
            if (isNum) { const v = parseFloat(el.value); if (Number.isFinite(v)) d[key] = v; }
            else d[key] = el.value;
            if (reRender) renderAll();
          });
        };
        bind('peName', 'name');
        bind('peLat', 'lat', true, true);
        bind('peLon', 'lon', true, true);
        if (st.editKind === 'osm') {
          bind('peAlt', 'alt_name'); bind('peCat', 'category');
        } else {
          bind('peCountry', 'country'); bind('peUnlo', 'unlocode'); bind('peSize', 'size');
          bind('peRad', 'radius_nm', true, true); bind('peShelter', 'shelter'); bind('peSwell', 'swell');
          bind('peTide', 'tide'); bind('pePilot', 'pilotage'); bind('peTugs', 'tugs');
        }
        document.getElementById('btnPePick').addEventListener('click', () => {
          st.pickMode = !st.pickMode; syncCanvasCursor(); patchUI();
          if (st.pickMode) toast('Click map to move pin — Esc cancels');
        });
        document.getElementById('btnPeSave').addEventListener('click', saveDraft);
        document.getElementById('btnPeCancel').addEventListener('click', exitEditMode);
        const rev = document.getElementById('btnPeRevert'); if (rev) rev.addEventListener('click', revertCurrent);
        const del = document.getElementById('btnPeDelete'); if (del) del.addEventListener('click', deleteCurrent);
      }

      function patchUI() {
        syncPressed('[data-reg]', b => b.dataset.reg === st.reg);
        syncPressed('[data-sz]', b => b.dataset.sz === st.size);
        syncPressed('[data-h3]', b => b.dataset.h3 === st.h3);
        document.querySelectorAll('[data-ltab]').forEach(b => {
          const on = b.dataset.ltab === st.listTab;
          b.classList.toggle('active', on);
          b.setAttribute('aria-selected', String(on));
        });
        [['chkAnch','anchorage'],['chkHarb','harbour'],['chkFerry','ferry_terminal'],['chkMar','marina']].forEach(([id,cat]) => {
          const inp = document.getElementById(id);
          const sw = inp && inp.parentElement && inp.parentElement.querySelector('.swatch');
          if (sw) sw.style.background = osmColor(cat);
        });
        const lPanel = document.getElementById('wpiListPanel');
        if (lPanel) lPanel.setAttribute('aria-labelledby', st.listTab === 'osm' ? 'tabOsm' : 'tabWpi');
        document.getElementById('tabWpi').textContent = `NGA Ports (${st.filtered.length.toLocaleString()})`;
        document.getElementById('tabOsm').textContent = `Small Sites (${st.osmFiltered.length.toLocaleString()})`;
        updateEditsPanel();

        const sp = document.getElementById('selPortSec');
        if (st.editMode && st.draft) {
          renderPortEditForm(sp);
        } else if (st.selOsm >= 0 && osmSites[st.selOsm]) {
          const s = osmSites[st.selOsm], m = osmMeta[st.selOsm];
          document.getElementById('drawerTitle').textContent = s[0];
          document.getElementById('drawerSub').textContent = `OpenSeaMap / OSM · ${OSM_LABELS[s[1]] || s[1]}`;
          const canRev = m && m.origin === 'builtin' && !!portOverrides.osm_edits[m.key];
          sp.innerHTML = `<div class="meta-line">${badgeForOsm(st.selOsm)}${s[4] ? ` Local name: <strong>${esc(s[4])}</strong><br/>` : ''}Coordinates: <span class="mono">${s[2].toFixed(4)}°N, ${s[3].toFixed(4)}°E</span></div>
            <div class="meta-line muted">Source: © OpenStreetMap contributors (ODbL)</div>
            <div class="pe-actions"><button type="button" class="chip-btn active" id="btnEditPort">Edit</button><button type="button" class="chip-btn" id="btnQuickMove">Relocate on Map</button>${canRev ? `<button type="button" class="chip-btn" id="btnQuickRevert">Revert</button>` : ''}</div>`;
          document.getElementById('btnEditPort').addEventListener('click', () => enterEditCurrent(false));
          document.getElementById('btnQuickMove').addEventListener('click', () => enterEditCurrent(true));
          const qr = document.getElementById('btnQuickRevert'); if (qr) qr.addEventListener('click', revertCurrent);
        } else if (st.selIdx >= 0 && WPI.ports[st.selIdx]) {
          const p = WPI.ports[st.selIdx], m = wpiMeta[st.selIdx];
          document.getElementById('drawerTitle').textContent = p[1];
          document.getElementById('drawerSub').textContent = `NGA WPI ${p[0]} · ${p[2]} (${p[3] || '—'})`;
          const canRev = m && m.origin === 'builtin' && !!portOverrides.wpi_edits[m.id];
          sp.innerHTML = `<div class="metric-grid">
            <div class="metric"><div class="metric-v">${p[7]} NM</div><div class="metric-l">Geodesic radius</div></div>
            <div class="metric"><div class="metric-v">${esc(p[4])}</div><div class="metric-l">Shelter: ${esc(p[8])}</div></div>
          </div>
          <div class="meta-line">${badgeForWpi(st.selIdx)}Coords: <span class="mono">${p[5].toFixed(4)}°N, ${p[6].toFixed(4)}°E</span></div>
          <div class="meta-line muted">Swell: ${esc(p[9])} · Tide: ${esc(p[10])} · Pilotage: ${esc(p[11])} · Tugs: ${esc(p[12])}</div>
          <div class="pe-actions"><button type="button" class="chip-btn active" id="btnEditPort">Edit</button><button type="button" class="chip-btn" id="btnQuickMove">Relocate on Map</button>${canRev ? `<button type="button" class="chip-btn" id="btnQuickRevert">Revert</button>` : ''}</div>`;
          document.getElementById('btnEditPort').addEventListener('click', () => enterEditCurrent(false));
          document.getElementById('btnQuickMove').addEventListener('click', () => enterEditCurrent(true));
          const qr = document.getElementById('btnQuickRevert'); if (qr) qr.addEventListener('click', revertCurrent);
        } else {
          document.getElementById('drawerTitle').textContent = 'No Site Selected';
          document.getElementById('drawerSub').textContent = `${st.filtered.length} NGA · ${st.osmFiltered.length} OSM matched`;
          sp.innerHTML = '';
        }

        const ul = document.getElementById('wpiList'); ul.innerHTML = '';
        if (st.listTab === 'wpi') {
          const shown = st.filtered.slice(0, st.limit);
          document.getElementById('matchTitle').textContent = `Matched NGA Ports (${shown.length} of ${st.filtered.length.toLocaleString()})`;
          if (!shown.length) {
            const em = document.createElement('div'); em.className = 'empty-state';
            em.innerHTML = `<strong>No NGA ports match</strong><span>Try clearing the search or choosing All Sizes / Global.</span><button type="button" class="chip-btn active" id="btnWpiReset">Reset filters</button>`;
            em.querySelector('#btnWpiReset').addEventListener('click', resetFilters);
            ul.appendChild(em);
          } else {
            shown.forEach(wi => {
              const p = WPI.ports[wi], b = document.createElement('button');
              b.type = 'button'; b.className = 'row-btn' + (wi === st.selIdx && st.selOsm < 0 ? ' active' : '');
              b.dataset.wi = String(wi); b.setAttribute('aria-pressed', String(wi === st.selIdx && st.selOsm < 0));
              const pCls = p[4] === 'Large' ? 'pill-warn' : (p[4] === 'Medium' ? 'pill-info' : 'pill-muted');
              b.innerHTML = `<span class="row-main"><span class="row-name">${esc(p[1])}${badgeForWpi(wi)}</span><span class="row-sub">${esc(p[2])} · ${esc(p[3] || p[0])}</span></span><span class="pill ${pCls}">${esc(p[4])}</span>`;
              b.addEventListener('click', () => {
                st.editMode = false; st.isAdd = false; st.draft = null; st.pickMode = false; st.pinDragging = false;
                st.selOsm = -1; st.selIdx = wi; syncCanvasCursor(); patchUI();
                const c = cameraForBounds(p[5] - 0.16, p[5] + 0.16, p[6] - 0.22, p[6] + 0.22, 0.14);
                animateTo(c.x, c.y, c.scale, false);
              });
              ul.appendChild(b);
            });
          }
          const more = document.getElementById('btnShowMore');
          more.style.display = st.filtered.length > st.limit ? 'inline-flex' : 'none';
          more.textContent = `Show ${Math.min(50, st.filtered.length - st.limit)} more`;
        } else {
          const shown = st.osmFiltered.slice(0, st.limit);
          document.getElementById('matchTitle').textContent = `Small Sites (${shown.length} of ${st.osmFiltered.length.toLocaleString()})`;
          if (!shown.length) {
            const em = document.createElement('div'); em.className = 'empty-state';
            em.innerHTML = `<strong>No small sites match</strong><span>Markers appear in Incheon Area or when zoomed in.</span><button type="button" class="chip-btn active" id="btnOsmReset">Show Incheon Area</button>`;
            em.querySelector('#btnOsmReset').addEventListener('click', () => {
              st.reg = 'incheon'; st.q = ''; st.showAnch = true; st.showHarb = true; st.showFerry = true;
              ['chkAnch','chkHarb','chkFerry'].forEach(id => { const el = document.getElementById(id); if (el) el.checked = true; });
              document.getElementById('wpiSearch').value = ''; runFilter(); patchUI(); fitView(false);
            });
            ul.appendChild(em);
          } else {
            shown.forEach(oi => {
              const s = osmSites[oi], b = document.createElement('button');
              b.type = 'button'; b.className = 'row-btn' + (oi === st.selOsm ? ' active' : '');
              b.dataset.oi = String(oi); b.setAttribute('aria-pressed', String(oi === st.selOsm));
              const lbl = OSM_LABELS[s[1]] || s[1];
              b.innerHTML = `<span class="row-main"><span class="row-name">${esc(s[0])}${badgeForOsm(oi)}</span><span class="row-sub">${s[4] ? esc(s[4]) + ' · ' : ''}${s[2].toFixed(3)}°N, ${s[3].toFixed(3)}°E</span></span><span class="pill pill-muted">${esc(lbl)}</span>`;
              b.addEventListener('click', () => {
                st.editMode = false; st.isAdd = false; st.draft = null; st.pickMode = false; st.pinDragging = false;
                st.selOsm = oi; syncCanvasCursor(); patchUI();
                const c = cameraForBounds(s[2] - 0.04, s[2] + 0.04, s[3] - 0.06, s[3] + 0.06, 0.16);
                animateTo(c.x, c.y, c.scale, false);
              });
              ul.appendChild(b);
            });
          }
          const more = document.getElementById('btnShowMore');
          more.style.display = st.osmFiltered.length > st.limit ? 'inline-flex' : 'none';
          more.textContent = `Show ${Math.min(50, st.osmFiltered.length - st.limit)} more`;
        }
        updateLegend();
        if (core.viewMode === 'nomap') renderNoMap();
      }

      // Variant B (No Map): Filterable Port & Anchorage Directory + Distribution Bars
      function renderNoMap() {
        const el = document.getElementById('abStage'); if (!el) return;
        const regLbl = { ea: 'East Asia', incheon: 'Incheon Area', ap: 'Asia-Pac', global: 'Global' }[st.reg] || st.reg;
        if (st.listTab === 'wpi') {
          const szCounts = { Large:0, Medium:0, Small:0, 'Very Small':0, Unknown:0 };
          st.filtered.forEach(wi => { const sz = WPI.ports[wi][4]; szCounts[sz] = (szCounts[sz] || 0) + 1; });
          const mxSz = Math.max(1, ...Object.values(szCounts));
          const szBars = Object.entries(szCounts).map(([sz, cnt]) => {
            const pct = Math.round((cnt / mxSz) * 100);
            return `<button type="button" class="rank-row${st.size===sz?' active':''}" data-szpick="${esc(sz)}" aria-pressed="${st.size===sz}"><span class="rank-lbl"><i class="swatch" style="background:${sizeColor(sz)};margin-right:6px;"></i>${esc(sz)}</span><div class="ab-bar-track"><div class="ab-bar-fill" style="width:${pct}%;background:${sizeColor(sz)};"></div></div><span class="rank-val">${cnt.toLocaleString()}</span></button>`;
          }).join('');
          const rows = st.filtered.slice(0, 120).map(wi => {
            const p = WPI.ports[wi];
            const sel = wi === st.selIdx && st.selOsm < 0;
            return `<tr class="is-click${sel?' active':''}" data-wi="${wi}"><td><button type="button" class="ping-time-btn" aria-pressed="${sel}"><strong>${esc(p[1])}</strong>${badgeForWpi(wi)}</button></td><td>${esc(p[2])}</td><td class="mono">${esc(p[3]||'—')}</td><td>${esc(p[4])}</td><td class="num mono">${p[7]} NM</td><td>${esc(p[8])}</td><td>${esc(p[11])}</td><td>${esc(p[12])}</td></tr>`;
          }).join('') || `<tr><td colspan="8" style="text-align:center;padding:18px;" class="muted">No NGA ports match the current filter.</td></tr>`;
          el.innerHTML = `<div class="ab-subbar">
              <div class="ab-sub-left"><span class="ab-summary-txt">Reference Port Directory · NGA WPI</span><span class="pill pill-info">${esc(regLbl)} · ${st.filtered.length.toLocaleString()} Ports</span></div>
              <div class="ab-sub-right"><span class="muted" style="font-size:12px;">Click a row to inspect/edit · Showing first 120 rows</span></div>
            </div>
            <div class="ab-scroll">
              <div class="ab-surface"><div class="ab-sec-head"><h3 class="ab-sec-title">Harbor Size Distribution</h3></div><div style="display:flex;flex-direction:column;gap:3px;padding-top:6px;">${szBars}</div></div>
              <div class="ab-table-wrap"><table class="ab-table"><thead><tr><th>Port Name</th><th>Country</th><th>UNLOCODE</th><th>Size</th><th class="num">Radius</th><th>Shelter</th><th>Pilotage</th><th>Tugs</th></tr></thead><tbody>${rows}</tbody></table></div>
            </div>`;
          el.querySelectorAll('[data-szpick]').forEach(b => b.addEventListener('click', () => { st.size = st.size === b.dataset.szpick ? 'ALL' : b.dataset.szpick; runFilter(); patchUI(); }));
          el.querySelectorAll('[data-wi]').forEach(tr => tr.addEventListener('click', () => {
            st.editMode = false; st.isAdd = false; st.draft = null; st.pickMode = false;
            st.selOsm = -1; st.selIdx = Number(tr.dataset.wi); core.drawerOpen = true; applyChrome(); patchUI();
            const rn = document.querySelector(`#wpiList .row-btn[data-wi="${st.selIdx}"]`);
            if (rn) rn.scrollIntoView({ block: 'nearest' });
          }));
        } else {
          const catCounts = { ferry_terminal:0, harbour:0, marina:0, anchorage:0 };
          st.osmFiltered.forEach(oi => { const c = osmSites[oi][1]; if (catCounts[c] !== undefined) catCounts[c]++; });
          const mxC = Math.max(1, ...Object.values(catCounts));
          const catBars = Object.entries(catCounts).map(([c, cnt]) => {
            const pct = Math.round((cnt / mxC) * 100);
            return `<div class="rank-row" style="cursor:default;"><span class="rank-lbl"><i class="swatch" style="background:${osmColor(c)};margin-right:6px;"></i>${esc(OSM_LABELS[c]||c)}</span><div class="ab-bar-track"><div class="ab-bar-fill" style="width:${pct}%;background:${osmColor(c)};"></div></div><span class="rank-val">${cnt.toLocaleString()}</span></div>`;
          }).join('');
          const rows = st.osmFiltered.slice(0, 120).map(oi => {
            const s = osmSites[oi], sel = oi === st.selOsm;
            return `<tr class="is-click${sel?' active':''}" data-oi="${oi}"><td><button type="button" class="ping-time-btn" aria-pressed="${sel}"><strong>${esc(s[0])}</strong>${badgeForOsm(oi)}</button></td><td>${esc(s[4]||'—')}</td><td>${esc(OSM_LABELS[s[1]]||s[1])}</td><td class="mono">${s[2].toFixed(4)}°N, ${s[3].toFixed(4)}°E</td></tr>`;
          }).join('') || `<tr><td colspan="4" style="text-align:center;padding:18px;" class="muted">No small sites match the current filter.</td></tr>`;
          el.innerHTML = `<div class="ab-subbar">
              <div class="ab-sub-left"><span class="ab-summary-txt">Small Harbors &amp; Anchorages · OSM / OpenSeaMap</span><span class="pill pill-info">${esc(regLbl)} · ${st.osmFiltered.length.toLocaleString()} Sites</span></div>
              <div class="ab-sub-right"><span class="muted" style="font-size:12px;">ODbL © OpenStreetMap contributors</span></div>
            </div>
            <div class="ab-scroll">
              <div class="ab-surface"><div class="ab-sec-head"><h3 class="ab-sec-title">Category Breakdown</h3></div><div style="display:flex;flex-direction:column;gap:3px;padding-top:6px;">${catBars}</div></div>
              <div class="ab-table-wrap"><table class="ab-table"><thead><tr><th>Site Name</th><th>Local Name</th><th>Category</th><th>Coordinates</th></tr></thead><tbody>${rows}</tbody></table></div>
            </div>`;
          el.querySelectorAll('[data-oi]').forEach(tr => tr.addEventListener('click', () => {
            st.editMode = false; st.isAdd = false; st.draft = null; st.pickMode = false;
            st.selOsm = Number(tr.dataset.oi); core.drawerOpen = true; applyChrome(); patchUI();
            const rn = document.querySelector(`#wpiList .row-btn[data-oi="${st.selOsm}"]`);
            if (rn) rn.scrollIntoView({ block: 'nearest' });
          }));
        }
      }
      function resetFilters() {
        st.q = ''; st.size = 'ALL'; st.reg = 'ea'; st.h3 = 'off'; st.limit = 60;
        st.showAnch = true; st.showHarb = true; st.showFerry = true; st.showMar = false;
        const ca = document.getElementById('chkAnch'), ch = document.getElementById('chkHarb'), cf = document.getElementById('chkFerry'), cm = document.getElementById('chkMar');
        if (ca) ca.checked = true; if (ch) ch.checked = true; if (cf) cf.checked = true; if (cm) cm.checked = false;
        document.getElementById('wpiSearch').value = '';
        runFilter(); patchUI(); fitView(false);
      }
      function updateLegend() {
        const items = [], isDay = core.theme === 'chart';
        if (st.h3 !== 'off') {
          items.push(`<span class="lg-item"><i class="lg-dot" style="background:${isDay?'#0369a1':'#38bdf8'}"></i>1–2</span><span class="lg-item"><i class="lg-dot" style="background:${isDay?'#b45309':'#f5b963'}"></i>3–9</span><span class="lg-item"><i class="lg-dot" style="background:${isDay?'#b91c1c':'#ef4444'}"></i>10+ WPI</span>`);
        } else {
          items.push(`<span class="lg-item"><i class="lg-dot" style="background:${sizeColor('Large')};border-radius:50%"></i>Large</span><span class="lg-item"><i class="lg-dot" style="background:${sizeColor('Medium')};border-radius:50%"></i>Medium</span><span class="lg-item"><i class="lg-dot" style="background:${sizeColor('Small')};border-radius:50%"></i>Small</span><span class="lg-item"><i class="lg-dot" style="background:${sizeColor('Very Small')};border-radius:50%"></i>Very Small</span><span class="lg-item"><i class="lg-dot" style="background:${sizeColor('Unknown')};border-radius:50%"></i>Unknown</span>`);
        }
        if (st.showAnch) items.push(`<span class="lg-item"><i class="lg-dot" style="background:${osmColor('anchorage')};border-radius:50%"></i>Anchorage</span>`);
        if (st.showHarb) items.push(`<span class="lg-item"><i class="lg-dot" style="background:${osmColor('harbour')};border-radius:50%"></i>Harbor</span>`);
        if (st.showFerry) items.push(`<span class="lg-item"><i class="lg-dot" style="background:${osmColor('ferry_terminal')};border-radius:50%"></i>Ferry</span>`);
        if (st.showMar) items.push(`<span class="lg-item"><i class="lg-dot" style="background:${osmColor('marina')};border-radius:50%"></i>Marina</span>`);
        legendEl.innerHTML = items.join(''); legendEl.classList.remove('hidden');
      }
      function fitView(instant = false) {
        let c;
        if (st.reg === 'incheon') c = cameraForBounds(37.32, 37.68, 126.32, 126.98, 0.08);
        else if (st.reg === 'ea') c = cameraForBounds(18, 46, 106, 148, 0.06);
        else if (st.reg === 'ap') c = cameraForBounds(-15, 52, 62, 160, 0.05);
        else c = cameraForBounds(-58, 70, -168, 175, 0.04);
        animateTo(c.x, c.y, c.scale, instant);
      }
      function renderAll() {
        const _rt0 = performance.now();
        ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        const place = createLabelPlacer();
        drawBaseMap({ hideRefPorts: true, placeLabel: place });
        const isDay = core.theme === 'chart', ringCol = cssVar('--canvas-ring');

        if (st.h3 !== 'off') {
          const cells = st.h3 === 'r3' ? r3 : r4;
          ctx.lineWidth = isDay ? 0.9 : 0.7; ctx.strokeStyle = isDay ? 'rgba(15,41,66,0.36)' : 'rgba(15,23,42,0.55)';
          for (const c of cells) {
            ctx.fillStyle = isDay
              ? (c.cnt >= 10 ? 'rgba(185,28,28,0.54)' : (c.cnt >= 3 ? 'rgba(180,83,9,0.50)' : 'rgba(3,105,161,0.44)'))
              : (c.cnt >= 10 ? 'rgba(239,68,68,0.46)' : (c.cnt >= 3 ? 'rgba(245,185,99,0.40)' : 'rgba(56,189,248,0.28)'));
            ctx.beginPath(); ctx.moveTo(projX(c.xy[0]), projY(c.xy[1]));
            for (let k = 2; k < c.xy.length; k += 2) ctx.lineTo(projX(c.xy[k]), projY(c.xy[k+1]));
            ctx.closePath(); ctx.fill(); ctx.stroke();
          }
        }
        const zoomHint = (st.reg !== 'incheon' && core.camScale < 3200) ? ' · zoom in to show markers' : '';
        const osmSumEl = document.getElementById('osmSummaryTitle');
        if (osmSumEl) {
          const totReg = Number(document.getElementById('cntAnch').textContent) + Number(document.getElementById('cntHarb').textContent) + Number(document.getElementById('cntFerry').textContent) + Number(document.getElementById('cntMar').textContent);
          osmSumEl.textContent = `Small Site Layers (${st.osmFiltered.length.toLocaleString()} shown · ${totReg.toLocaleString()} in region${zoomHint})`;
        }
        if (st.reg === 'incheon' || core.camScale >= 3200) {
          for (let i = 0; i < osmSites.length; i++) {
            const s = osmSites[i]; if (!osmVisible(s)) continue;
            const px = projX(lonToX(s[3])), py = projY(latToY(s[2]));
            if (px < -6 || px > viewW - drawerOcc() + 6 || py < -6 || py > viewH + 6) continue;
            ctx.fillStyle = osmColor(s[1]);
            const r = s[1] === 'anchorage' ? 5.5 : (st.reg === 'incheon' ? 4.2 : 2.6);
            ctx.beginPath(); ctx.arc(px, py, r, 0, Math.PI * 2); ctx.fill();
            if (i === st.selOsm) { ctx.strokeStyle = ringCol; ctx.lineWidth = 2; ctx.stroke(); }
            if (st.reg === 'incheon' || i === st.selOsm || core.camScale >= 18000) place(s[0], px + 7, py + 4, cssVar('--text-primary'), '600 12px ui-sans-serif, system-ui, sans-serif');
          }
        }
        for (const wi of st.filtered) {
          if (wi === st.selIdx && st.selOsm < 0) continue;
          const p = WPI.ports[wi], px = projX(lonToX(p[6])), py = projY(latToY(p[5]));
          if (px < -8 || px > viewW - drawerOcc() + 8 || py < -8 || py > viewH + 8) continue;
          ctx.fillStyle = sizeColor(p[4]);
          ctx.beginPath(); ctx.arc(px, py, core.camScale < 1600 ? 2.4 : (p[4] === 'Large' ? 4.4 : 3.2), 0, Math.PI * 2); ctx.fill();
        }
        if (!st.editMode && st.selOsm < 0 && st.selIdx >= 0 && WPI.ports[st.selIdx]) {
          const p = WPI.ports[st.selIdx], px = projX(lonToX(p[6])), py = projY(latToY(p[5]));
          const rPx = Math.max(14, Math.abs(projY(latToY(p[5] - (p[7] || 1.5) / 60)) - py));
          ctx.beginPath(); ctx.arc(px, py, rPx, 0, Math.PI * 2);
          ctx.fillStyle = isDay ? 'rgba(154,52,18,0.18)' : 'rgba(245,185,99,0.22)'; ctx.strokeStyle = cssVar('--brand-primary'); ctx.lineWidth = 2; ctx.setLineDash([4,3]); ctx.fill(); ctx.stroke(); ctx.setLineDash([]);
          ctx.beginPath(); ctx.arc(px, py, 5.2, 0, Math.PI * 2); ctx.fillStyle = ringCol; ctx.strokeStyle = cssVar('--brand-primary'); ctx.lineWidth = 2; ctx.fill(); ctx.stroke();
          place(`${p[1]} (${p[7]} NM)`, px + 10, py - 8, cssVar('--text-primary'), '700 12px ui-sans-serif, system-ui, sans-serif');
        }
        // Always draw live editable amber drag-handle pin during Edit / Add mode
        if (st.editMode && st.draft && Number.isFinite(Number(st.draft.lat)) && Number.isFinite(Number(st.draft.lon))) {
          const dla = Number(st.draft.lat), dlo = Number(st.draft.lon);
          const px = projX(lonToX(dlo)), py = projY(latToY(dla));
          if (st.editKind === 'wpi' && Number(st.draft.radius_nm) > 0) {
            const rPx = Math.max(14, Math.abs(projY(latToY(dla - Number(st.draft.radius_nm) / 60)) - py));
            ctx.beginPath(); ctx.arc(px, py, rPx, 0, Math.PI * 2);
            ctx.fillStyle = isDay ? 'rgba(154,52,18,0.16)' : 'rgba(245,185,99,0.18)';
            ctx.strokeStyle = cssVar('--brand-primary'); ctx.lineWidth = 2; ctx.setLineDash([5,4]); ctx.fill(); ctx.stroke(); ctx.setLineDash([]);
          }
          // Outer dashed move handle ring + crosshair
          ctx.beginPath(); ctx.arc(px, py, 14, 0, Math.PI * 2);
          ctx.strokeStyle = '#f5b963'; ctx.lineWidth = 2; ctx.setLineDash([3,3]); ctx.stroke(); ctx.setLineDash([]);
          ctx.beginPath(); ctx.moveTo(px - 22, py); ctx.lineTo(px + 22, py); ctx.moveTo(px, py - 22); ctx.lineTo(px, py + 22);
          ctx.strokeStyle = isDay ? 'rgba(154,52,18,0.85)' : 'rgba(245,185,99,0.9)'; ctx.lineWidth = 1.4; ctx.stroke();
          ctx.beginPath(); ctx.arc(px, py, 6, 0, Math.PI * 2);
          ctx.fillStyle = '#f5b963'; ctx.strokeStyle = '#0a1220'; ctx.lineWidth = 2; ctx.fill(); ctx.stroke();
          place(`${st.draft.name || (st.isAdd ? 'New Port' : 'Edit Pin')} · ${dla.toFixed(4)}°, ${dlo.toFixed(4)}°`, px + 18, py - 12, cssVar('--brand-primary'), '700 12px ui-sans-serif, system-ui, sans-serif');
        }
        ctx.restore();
        finishRenderPerf(_rt0);
      }

      function nearDraftPin(sx, sy) {
        if (!st.editMode || !st.draft) return false;
        const px = projX(lonToX(Number(st.draft.lon))), py = projY(latToY(Number(st.draft.lat)));
        return Math.hypot(px - sx, py - sy) <= 16;
      }
      function onCanvasDragStart(sx, sy) {
        if (nearDraftPin(sx, sy)) {
          st.pinDragging = true;
          canvas.classList.add('is-pin-drag');
          canvas.classList.remove('is-pin-hover');
          tooltipEl.style.display = 'none';
          return true;
        }
        return false;
      }
      function onCanvasDragMove(sx, sy) {
        if (!st.pinDragging || !st.draft) return;
        const [la, lo] = screenToLatLon(sx, sy);
        st.draft.lat = Number(Math.max(-85, Math.min(85, la)).toFixed(4));
        st.draft.lon = Number(Math.max(-180, Math.min(180, lo)).toFixed(4));
        syncDraftInputsToDom();
        renderAll();
      }
      function onCanvasDragEnd() {
        st.pinDragging = false;
        canvas.classList.remove('is-pin-drag');
        syncCanvasCursor();
        if (st.draft) toast(`Pin moved to ${st.draft.lat.toFixed(4)}°N, ${st.draft.lon.toFixed(4)}°E — click Save`);
      }

      function onCanvasHover(sx, sy) {
        if (st.editMode && nearDraftPin(sx, sy)) {
          canvas.classList.add('is-pin-hover');
          canvas.classList.remove('is-hovering');
          tooltipEl.style.display = 'block';
          tooltipEl.style.left = Math.max(8, Math.min(viewW - drawerOcc() - 224, sx + 14)) + 'px';
          tooltipEl.style.top = Math.max(8, Math.min(viewH - 110, sy - 10)) + 'px';
          tooltipEl.innerHTML = `<div style="font-weight:700;">Drag to relocate</div><div class="muted">${Number(st.draft.lat).toFixed(4)}°N, ${Number(st.draft.lon).toFixed(4)}°E</div>`;
          return;
        }
        canvas.classList.remove('is-pin-hover');
        if (st.pickMode) { tooltipEl.style.display = 'none'; return; }

        let hit = null, bd = 11;
        if (st.reg === 'incheon' || core.camScale >= 3200) {
          for (let i = 0; i < osmSites.length; i++) {
            const s = osmSites[i]; if (!osmVisible(s)) continue;
            const d = Math.hypot(projX(lonToX(s[3])) - sx, projY(latToY(s[2])) - sy);
            if (d < bd) { bd = d; hit = { kind:'osm', idx:i, name:s[0], sub:OSM_LABELS[s[1]]||s[1] }; }
          }
        }
        for (const wi of st.filtered) {
          const p = WPI.ports[wi], d = Math.hypot(projX(lonToX(p[6])) - sx, projY(latToY(p[5])) - sy);
          if (d < bd) { bd = d; hit = { kind:'wpi', idx:wi, name:p[1], sub:`NGA ${p[4]} · ${p[7]} NM` }; }
        }
        canvas.classList.toggle('is-hovering', !!hit);
        if (!hit) { tooltipEl.style.display = 'none'; return; }
        tooltipEl.style.display = 'block';
        tooltipEl.style.left = Math.max(8, Math.min(viewW - drawerOcc() - 224, sx + 14)) + 'px';
        tooltipEl.style.top = Math.max(8, Math.min(viewH - 110, sy - 10)) + 'px';
        tooltipEl.innerHTML = `<div style="font-weight:700;">${esc(hit.name)}</div><div class="muted">${esc(hit.sub)}</div>`;
      }
      function onCanvasClick(sx, sy) {
        if (st.editMode && st.pickMode && st.draft) {
          const [la, lo] = screenToLatLon(sx, sy);
          st.draft.lat = Number(Math.max(-85, Math.min(85, la)).toFixed(4));
          st.draft.lon = Number(Math.max(-180, Math.min(180, lo)).toFixed(4));
          st.pickMode = false;
          syncCanvasCursor(); syncDraftInputsToDom(); patchUI(); renderAll();
          toast(`Location set to ${st.draft.lat.toFixed(4)}°N, ${st.draft.lon.toFixed(4)}°E — click Save`);
          return;
        }
        let hit = null, bd = 12;
        if (st.reg === 'incheon' || core.camScale >= 3200) {
          for (let i = 0; i < osmSites.length; i++) {
            const s = osmSites[i]; if (!osmVisible(s)) continue;
            const d = Math.hypot(projX(lonToX(s[3])) - sx, projY(latToY(s[2])) - sy);
            if (d < bd) { bd = d; hit = { kind:'osm', idx:i }; }
          }
        }
        for (const wi of st.filtered) {
          const p = WPI.ports[wi], d = Math.hypot(projX(lonToX(p[6])) - sx, projY(latToY(p[5])) - sy);
          if (d < bd) { bd = d; hit = { kind:'wpi', idx:wi }; }
        }
        if (!hit) return;
        st.editMode = false; st.isAdd = false; st.draft = null; st.pickMode = false; st.pinDragging = false;
        if (hit.kind === 'osm') { st.selOsm = hit.idx; st.listTab = 'osm'; } else { st.selOsm = -1; st.selIdx = hit.idx; st.listTab = 'wpi'; }
        core.drawerOpen = true; applyChrome(); syncCanvasCursor(); patchUI(); renderAll();
        const selQ = hit.kind === 'osm' ? `#wpiList .row-btn[data-oi="${hit.idx}"]` : `#wpiList .row-btn[data-wi="${hit.idx}"]`;
        const rn = document.querySelector(selQ); if (rn) rn.scrollIntoView({ block: 'nearest' });
      }
      function onEscape() {
        if (st.pickMode) { st.pickMode = false; syncCanvasCursor(); patchUI(); toast('Pick on map cancelled'); return; }
        if (st.editMode) { exitEditMode(); toast('Port edit cancelled'); return; }
        if (st.q || st.size !== 'ALL') {
          st.q = ''; st.size = 'ALL'; st.limit = 60;
          document.getElementById('wpiSearch').value = '';
          runFilter(); patchUI(); renderAll(); toast('Search & size filters cleared');
        }
      }

      document.getElementById('btnAddPort').addEventListener('click', () => enterAddMode(st.listTab));
      document.getElementById('wpiSearch').addEventListener('input', e => { st.q = e.target.value; st.limit = 60; runFilter(); patchUI(); renderAll(); });
      document.querySelectorAll('[data-reg]').forEach(b => b.addEventListener('click', () => { st.reg = b.dataset.reg; st.limit = 60; st.selOsm = -1; runFilter(); patchUI(); fitView(false); }));
      const lTabBtns = Array.from(document.querySelectorAll('[data-ltab]'));
      lTabBtns.forEach((b, idx) => {
        b.addEventListener('click', () => { st.listTab = b.dataset.ltab; st.limit = 60; patchUI(); });
        b.addEventListener('keydown', e => {
          if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
            e.preventDefault();
            const nxt = lTabBtns[(idx + (e.key === 'ArrowRight' ? 1 : lTabBtns.length - 1)) % lTabBtns.length];
            nxt.focus(); st.listTab = nxt.dataset.ltab; st.limit = 60; patchUI();
          }
        });
      });
      document.querySelectorAll('[data-h3]').forEach(b => b.addEventListener('click', () => { st.h3 = b.dataset.h3; patchUI(); renderAll(); }));
      document.getElementById('btnShowMore').addEventListener('click', () => { st.limit += 50; patchUI(); });
      [['chkAnch','showAnch'],['chkHarb','showHarb'],['chkFerry','showFerry'],['chkMar','showMar']].forEach(([id,k]) => {
        document.getElementById(id).addEventListener('change', e => { st[k] = e.target.checked; runFilter(); patchUI(); renderAll(); });
      });
      document.getElementById('btnExportWpi').addEventListener('click', () => {
        if (st.listTab === 'osm') {
          downloadCsv('osm_small_sites_filtered.csv', ['Name','Category','Lat','Lon','LocalName'],
            st.osmFiltered.map(i => { const s = osmSites[i]; return [s[0], s[1], s[2], s[3], s[4] || '']; }));
        } else {
          downloadCsv('wpi_ports_filtered.csv', ['WPI','Name','Country','UNLOCODE','Size','Lat','Lon','Radius_NM'],
            st.filtered.map(i => { const p = WPI.ports[i]; return [p[0],p[1],p[2],p[3],p[4],p[5],p[6],p[7]]; }));
        }
      });

      // Port Overrides JSON Import / Export / Repo Save / Reset
      document.getElementById('btnPeExport').addEventListener('click', () => {
        const blob = new Blob([JSON.stringify(portOverrides, null, 2)], { type: 'application/json' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob); a.download = 'port_overrides.json'; a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 1200);
        toast('Exported port_overrides.json');
      });
      document.getElementById('btnPeImport').addEventListener('click', () => document.getElementById('peImportFile').click());
      document.getElementById('peImportFile').addEventListener('change', e => {
        const file = e.target.files && e.target.files[0]; if (!file) return;
        const reader = new FileReader();
        reader.onload = () => {
          try {
            const parsed = normalizeOverrides(JSON.parse(String(reader.result || '{}')));
            portOverrides = parsed;
            applyOverridesToCatalog();
            persistOverrides(true);
            runFilter(); patchUI(); renderAll();
            toast(`Imported ${overrideCount(portOverrides)} port override(s)`);
          } catch { toast('Invalid port_overrides.json file'); }
        };
        reader.readAsText(file);
        e.target.value = '';
      });
      document.getElementById('btnPeServerSave').addEventListener('click', async () => {
        if (!location.protocol.startsWith('http')) {
          st.syncMsg = 'Offline mode — use Export JSON and place in reference/port_overrides.json';
          updateEditsPanel(); toast('Run server.py to save directly to repo'); return;
        }
        try {
          const resp = await fetch('/api/ports/overrides', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(portOverrides),
          });
          if (resp.ok) {
            st.syncMsg = 'Saved to reference/port_overrides.json';
            updateEditsPanel(); toast('Saved port_overrides.json to repo');
          } else {
            st.syncMsg = `Repo save unavailable (HTTP ${resp.status}) — use Export JSON`;
            updateEditsPanel();
          }
        } catch {
          st.syncMsg = 'Server unreachable — use Export JSON';
          updateEditsPanel();
        }
      });
      document.getElementById('btnPeReset').addEventListener('click', () => {
        if (!st.confirmReset) { st.confirmReset = true; updateEditsPanel(); return; }
        st.confirmReset = false;
        portOverrides = emptyOverrides();
        applyOverridesToCatalog();
        try { localStorage.removeItem(OVERRIDES_KEY); } catch {}
        persistOverrides(true);
        exitEditMode(); runFilter(); patchUI(); renderAll();
        toast('All port overrides cleared');
      });

      initChrome(); runFilter(); patchUI(); resize(true);
      fetchServerOverrides();
    """
    return wrap_page(tab=TABS[7], toolbar_extra=tb, stage_extra="", drawer_html=drawer, tab_js=js, show_ports_btn=False)


def main() -> None:
    APPS_ROOT.mkdir(parents=True, exist_ok=True)
    builders = [build_tab_01, build_tab_02, build_tab_03, build_tab_04, build_tab_05, build_tab_06, build_tab_07, build_tab_08]
    for tab, fn in zip(TABS, builders):
        fdir = APPS_ROOT / tab["folder"]
        fdir.mkdir(parents=True, exist_ok=True)
        out = fdir / "index.html"
        html = fn()
        out.write_text(html, encoding="utf-8")
        print(f"  Built {out.relative_to(APPS_ROOT)} ({out.stat().st_size / 1024:.1f} KB)")

    # Lightweight launcher redirect
    launcher = APPS_ROOT / "index.html"
    launcher.write_text(
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/>'
        '<meta http-equiv="refresh" content="0; url=./01_live_fleet_radar/index.html"/>'
        '<link rel="icon" type="image/png" href="./_shared_data/app_icon.png"/>'
        '<title>Maritime Radar — Launching</title></head>'
        '<body style="background:#0a1220;color:#f1f5f9;font-family:system-ui,sans-serif;padding:40px;">'
        '<p>Opening <a href="./01_live_fleet_radar/index.html" style="color:#f5b963;">Live Fleet Radar</a>…</p>'
        '</body></html>\n',
        encoding="utf-8",
    )

    # README explaining standalone tab architecture
    readme = APPS_ROOT / "README.md"
    lines = [
        "# Decision Command — Standalone Single-Decision Apps",
        "",
        "Each folder below is a **100% standalone, zero-CDN web application** (one folder = one operational decision / tab).",
        "All operational views read **strictly up to current UTC time (`AS_OF_UTC`)** — zero future-dated simulated records, zero `Day 1 / Week 1 / Day 60` subsets in Gap Cone, and **most-recent voyages listed first**.",
        "Tabs share **zero UI code, zero CSS, and zero runtime libraries** — they only load pure data slices from `_shared_data/*.data.js`.",
        "",
        "## Standalone Folders",
        "",
        "| Folder | Operational Decision | Data Slices Loaded |",
        "| :--- | :--- | :--- |",
    ]
    for t in TABS:
        lines.append(f"| [`{t['folder']}/index.html`]({t['folder']}/index.html) | **{t['title']}** — {t['sub']} | `{'`, `'.join(t['data_files'])}` |")
    lines += [
        "",
        "## OpenStreetMap / OpenSeaMap Attribution",
        "Small East Asia harbors, ferry terminals, marinas, and anchorages (1,665 sites, including 48 around Incheon / Gyeongin `37.55°N, 126.78°E`) in `08_wpi_ports/` are sourced legally under **ODbL** from **© OpenStreetMap / OpenSeaMap contributors** via Overpass API (`scripts/fetch_east_asia_anchorages.py`).",
        "",
        "## Rebuild",
        "```powershell",
        r"D:\Vibe\simsim\.venv\Scripts\python.exe D:\Vibe\simsim\apps\_shared_data\build_shared_data.py",
        r"D:\Vibe\simsim\.venv\Scripts\python.exe D:\Vibe\simsim\apps\build_apps.py",
        "```",
    ]
    readme.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Built launcher ({launcher.name}) and {readme.name}!")


if __name__ == "__main__":
    main()
