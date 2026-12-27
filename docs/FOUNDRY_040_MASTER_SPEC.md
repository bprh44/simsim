# Foundry `0.4.0` Master Specification — Self-Contained Spec (Unified Left Sidebar Shell + Full Local Parity)

**Target Environment:**
- **AI FDE session:** `https://jinx.usw-22.palantirfoundry.com/workspace/ai-fde/session/4bd5dae2-8f73-41aa-a311-9b0d659fec32`
- **Workshop module:** `Decision Command · Maritime AIS` (`ri.workshop.main.module.a6d5681d-ba38-4d42-815d-a850cb5bef91`)
- **SuperRepo:** `gitupload` (`ri.stemma.main.repository.0da388c9-58d4-4ae6-a3f3-90472beecf53`, `com.jinx.vessels`)
- **Target Branch:** `feat/handoff-1226-standalone-tabs` (**DO NOT merge to `master`** without explicit user approval)
- **Delivery Method:** Self-contained `MODE:AGENT_SPEC` (no binary zip upload needed; AI FDE implements directly in React/TypeScript inside `gitupload` using existing repo structure + Ontology/shared-data hooks)

---

## Self-Contained Agent-to-Agent Spec (Sent to AI FDE)

```text
MODE:AGENT_SPEC|REPLY:TERSE_TABLE|RELEASE:0.4.0|BRANCH:feat/handoff-1226-standalone-tabs
HARD_RULES:no_merge_master|no_delete_shared|no_perm_change|no_react_router_in_tabs_or_shell|widget_param_labels<=100ch|zero_answerkey_in_repo|stay_in_existing_repo_data

TASK_1_UNIFIED_LEFT_SIDEBAR_SHELL (REPLACES WORKSHOP HORIZONTAL TABS):
- Build single unified full-bleed Workshop Custom Widget `DecisionCommandShell` (register in `widgets/src/main.config.ts`, ALL param labels <=100ch, ZERO `react-router` imports).
- Grounded solid left sidebar (flush left, height 100%, border-radius 0, width ~236px expanded / ~64px collapsed via `[` or hamburger button):
  - Surface: `#0e1626` (dark) / Daylight parchment surface (`#f3ecda` light); `border-right: 1px solid rgba(255,255,255,0.12)`.
  - Header: Brand app icon (`assets/decision_command_icon.png` master 1024×1024 / `apps/_shared_data/app_icon.png` 128×128, harmonized to Dark ECDIS: `#121c2e` surface, `#7dd3fc` globe/route, `#f5b963` amber triangle/waypoints, `#0a1220` `!` & triangle cutout, framed with `1px solid rgba(245,185,99,0.34)`) + `Decision Command` + `As of <UTC>` + hamburger rail toggle.
  - Group 1 `Live & Prediction`:
    - `Live Fleet Radar` ("Where is every ship now?", accent `#22d3ee`)
    - `3-Tier Gap Cone` ("If silent, where is it?", accent `#f5b963`)
  - Group 2 `Historical & Exposure`:
    - `Voyage History` ("Audit completed legs & risk", accent `#a78bfa`)
    - `Corridor Summary` ("Which lanes drive volume?", accent `#38bdf8`)
    - `Port Analytics` ("Where is dwell & exposure?", accent `#4ade80`)
  - Group 3 `Spatial & Compliance`:
    - `Density & Hotspots` ("Where do ships cluster?", accent `#2dd4bf`)
    - `Anomalies & Alerts` ("Which AIS alerts need review?", accent `#f87171`)
    - `Ports & Anchorages` ("Browse global & small sites", accent `#fbbf24`)
  - Tactile moving hover items:
    - Rest: `translateX(0)`, subtle bg `rgba(255,255,255,0.045)`, hairline border.
    - Hover: `translateX(6px)`, accent border `var(--item-accent-color)`, shadow `0 6px 20px -2px rgba(99,102,241,0.18)`; icon box `scale(1.1) rotate(1deg)` w/ glow.
    - Active: `translateX(4px)` (`translateX(8px)` on hover), amber `#f5b963` border, bg `rgba(245,185,99,0.14)`.
    - Collapsed rail: icon-only, hover `translateX(4px) scale(1.08)` + tooltip.
  - Bottom collapsible `Workspace Tools` accordion: move `PI Planning` (`4 Epics`) OUT of every top toolbar into `Workspace Tools`!
- In-widget cross-view navigation with real state handoff (zero `react-router`):
  - V01 `Forecast Gap Cone` (amber primary) -> V02 with selected vessel.
  - V01 `Voyage History` -> V03 with selected vessel.
  - V04 `Inspect VOY-XX on This Lane` (amber) -> V03 with selected voyage/vessel.
  - V07 `Inspect Voyage` (amber) -> V03 with linked voyage/vessel.
- Update Workshop module `ri.workshop.main.module.a6d5681d-ba38-4d42-815d-a850cb5bef91`: remove Workshop top header + horizontal tab bar; mount single full-bleed `DecisionCommandShell` at 100% viewport. (If Workshop forces a header bar, document exact Workshop constraint + best workaround.)

TASK_2_MAP_ENGINE_FIXES (ALL 8 VIEWS):
- Strict NON-OVERLAPPING 3-tier multi-resolution landmass + ZERO antimeridian wraps + Float64Array precision:
  - Tier 1 Global (`global_land`): Natural Earth 10m tightened to `tol=0.06°`, `min_area=0.08`, lat clamped `[-85, 85]`, antimeridian check (`>100°`) run BOTH before AND after DP simplify (kills 360° Antarctica & North Pole wrap lines!).
  - Tier 2 Wide East Asia (`land_rings`): GSHHG-h widened to `land_bbox=[105.0, 18.0, 148.0, 46.0]` (`tol=0.005°`, `min_area=0.001`), covering Hong Kong, Taiwan, Bohai/Tianjin, Korea, all Japan, Okinawa & Sakhalin.
  - Tier 3 Core Corridor (`core_land_rings`): Full-res GSHHG-f across `core_bbox=[125.0, 32.5, 136.5, 38.2]` (`tol=0.0006°` ~65m, `min_area=0.00004`, 4-dec coords), covering Incheon/Seoul, Jeju, Yeosu, Busan, Tsushima, Hakata, Shimonoseki, Seto Inland Sea, Osaka.
  - Store projected coords in `Float64Array` (NOT `Float32Array`) to prevent ~18px quantization jitter at Res-12 super-zoom (`maxScale = 300_000_000`).
  - Render strictly ONE tier at every pixel using integer-snapped `evenodd` inverse clips (fill hole shrunk 1px UNDER higher tier to kill dark sea hairlines; stroke hole exact so coarse straight chords never show inside East Asia):
    - `camScale < 3200`: Tier 1 only.
    - `3200 <= camScale < 22000`: Tier 1 outside `land_bbox` + Tier 2 inside `land_bbox` (stroke `landCoastSegs`, bbox walls excluded via EPS=0.009).
    - `camScale >= 22000`: Tier 1 outside `land_bbox` + Tier 2 inside `land_bbox` & outside `core_bbox` + Tier 3 inside `core_bbox` (stroke `coreCoastSegs`, zero bbox border stroke).
- ZERO East Asia square bounding box in ANY map rendering across all 8 views (at regional and global zooms).
- Always allow super-zoom down to H3 Resolution 12 hex grids everywhere:
  - Raise `maxScale` to `300_000_000` (H3 Res-12 edge ~9.415m renders cleanly at ~37-86px!).
  - Adaptive graticule ticks down to `0.0002 deg` (4-decimal labels when `gStep < 0.002`).
  - Add `H3 Grid` toolbar toggle button on all map views; auto-activate geodesic hex grid when `camScale >= 1_200_000` (H3 Res 3..12 edge meters `[59810,22606,8544,3229,1220,461.35,174.38,65.91,24.91,9.415]`, capped `<=550` visible hexes so render stays `<1ms`, subtle top-left corner pill `H3 Res X · Y m edge`).
- Keep full Global + East Asia views; measure & report `r95` ms for EA / Global / Seto / Shimonoseki / Taiwan-HK / Incheon / Res-12 (`local ref: 7.3–18.6 ms` cold single-frame; explain clearly if anything must scale back).

TASK_3_FULL_8_VIEW_PARITY (A·Map | B·No-Map SWITCH ON ALL 8):
Every top toolbar: view title + `A · Map | B · <Name> (No Map)` segmented toggle pill + clean map controls (`Depths | Lanes | H3 Grid | Ports | Trails | Daylight | Fit | + | - | Inspector | ?`). NO `PI Planning` / `Backlog` button in top toolbar. Shortcut `V` toggles A/B.
- V01 Live Fleet Radar: `B · Fleet Board (No Map)` (Activity Swimlane Gantt SVG clickable to scrub + Fleet Status Board table). A·Map: amber `Forecast Gap Cone` + `Voyage History` Inspector CTA buttons; offset Busan label so selection ring does not overlap text.
- V02 3-Tier Gap Cone: `B · Confidence Matrix (No Map)` (`Tier Weight Blend (15m->180m)` + `Footprint Cell Count by Horizon` + Confidence Matrix). Keep S1-S7, Probability Mix, full 300px vessel dropdown.
- V03 Voyage History: `B · Risk & Ledger (No Map)` (sortable risk table & summary). A·Map: completed voyages ONLY (newest first), safety-score colored track (`>=90` purple, `75-89` amber, `<75` red), KPIs (`Min safety`, `Points <90 safety`), `Risk <75` filter, `Completed only · Newest first` pill, bottom floating raw telemetry table (`VOY-XX Points`) w/ sticky push-stick milestone banners (`DEPARTURE`, `Open Sea`, `Peak Risk`, `Arrival`, `Risk <90`, `Hide Table`) + per-point Safety Score column; pinned Vessel picker; `INFO · On-Corridor Delay` Z-score badges for benign delays (`[D01]`,`[D02]`).
- V04 Corridor Summary: `B · O-D Matrix (No Map)` (`Ranked Lane Comparison` + O-D matrix). A·Map: `Separate Lanes` (default ON) & `Focus Pair` buttons, exaggerated thick color-coded separated directional ribbons w/ chevrons, Origin/Dest pins, volume progress bars in lane cards, amber `Inspect VOY-XX on This Lane` CTA, resolved OSM port names.
- V05 Port Analytics: DEFAULT to `B · Flow Chord (No Map)` — circular interactive Port Flow Chord Diagram (`8 Nodes · 15 Lanes`, `Voyages | Nautical Miles` toggle, clean NM / quarantined-pings pill, 4-color legend: `Verified NGA Port` / `OSM Regional Port` / `Offshore Stop` / `Self-Loop Excursion`) + `A · Map` switch. Apply OSM port resolution overrides (`UNRESOLVED_8730ce470ffffff` -> `Port of Hitakatsu (JP HTK · OSM)`, `UNRESOLVED_8730d1ceeffffff` -> `Port of Jeju (KR CJU · OSM)`). Exclude left-censored boundary artifact `UNRESOLVED_8730cec2bffffff` (`Offshore Stop (8730cec2)`) from complete chords/stats (`is_incomplete = true`).
- V06 Density & Hotspots: `B · Diurnal Matrix (No Map)` (`Ranked DBSCAN Hotspots` + hour×weekday heatmap). A·Map: `Advanced Clustering & Schedule` collapsed by default, hotspot #1/#3 unobstructed, `Mon-Fri` weekday filter intact, exclude quarantined/teleport spikes from Avg SOG rollup (`<=33.4 kt`, zero 500 kt leak).
- V07 Anomalies & Alerts: `B · Triage Timeline (No Map)` (`Incident Distribution` bar/timeline). A·Map: 3-way filter `Active | Benign | Archived`, chips including `All | Blackout | GNSS Spoof | ID Conflict | Off-Corridor | Other`, `Severity` sort, amber `Inspect Voyage` CTA. Implement/verify 4 detectors + benign operational notices:
  1) `OFF_CORRIDOR_DETOUR` cross-track deviation (>5 NM or H3 k>=3 rings for >=20 min, not only loitering).
  2) Stitch `GNSS_SPOOFING` entry/exit teleport pairs (>45 kt) into single episodes (`spoof_start_utc->spoof_end_utc`, `spoofed_ping_count`, unclipped `max_implied_kt`, parallel offset NM), highlight spoofed span red in V03 & V07.
  3) Silver track-hygiene quarantine (`is_quarantined`) for multiplexed ghost pings & spoofed spans before Gold KPI rollups (clean V04/V05/V06; raw bursts inspectable in V03/V07).
  4) Benign schedule/speed variance (`OPS-*` `INFO · On-Corridor Delay`) cleanly separated in `Benign` tab.
  5) Exclude left-censored boundary start (`8730cec2`) via `is_incomplete=true`.
- V08 Ports & Anchorages: `B · Port Directory (No Map)` (`Harbor Size Distribution` + `Category Breakdown` charts). A·Map: East Asia/Global scope line (`292 of 3,804 NGA ports · 1,289 of 1,665 OSM sites`), Region/Size/OSM toggles, zero East Asia box.

TASK_4_SNAPSHOT_WINDOW_AND_LIMITATIONS:
- Support selectable date-window / snapshot switcher (`As-Of Dec 26` vs `Full 62-Day Audit through 2027-01-31`) where repo/data supports it; if Foundry backing datasets only hold data up to `2026-12-26`, do NOT fabricate future rows — document exact Foundry reason + workaround cleanly in final table.

TASK_5_VERIFY_AND_SHIP:
- Extend static no-`react-router` check + no-`<Router>` mount tests for `DecisionCommandShell` + all 8 views (both A & B modes), plus unit tests for coastline clip-seam math, H3 Res-12 spec selection, OSM port resolver, and `8730cec2` boundary exclusion.
- Run `pnpm test` + `typecheck` + `lint` + `vite build` (app + widget).
- Commit & push `feat/handoff-1226-standalone-tabs` -> tag `0.4.0` -> wait CI + install -> update Workshop `ri.workshop.main.module.a6d5681d-ba38-4d42-815d-a850cb5bef91` to single full-bleed `DecisionCommandShell` `0.4.0`.
- Reply ONLY terse markdown table: commit, tests, CI, Workshop full-bleed status, V01..V08 (A/B + CTA), perf r95, limitations & workarounds.
```
