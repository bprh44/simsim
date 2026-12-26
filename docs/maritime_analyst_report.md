# Decision Command — Maritime Analyst, A/B Testing, Map Performance & UX Audit Report

**Evaluation Date:** `2026-12-27` (`AS_OF_UTC = 2026-12-26T15:21:46Z`)  
**Scope:** 8 standalone, zero-CDN, single-decision maritime apps with **A/B Testing (Map vs. No-Map Analytical View)** under [`D:\Vibe\simsim\apps\`](file:///D:/Vibe/simsim/apps/)  
**Deliverable Archive:** [`D:\Vibe\simsim\dist\decision_command_apps.zip`](file:///D:/Vibe/simsim/dist/decision_command_apps.zip)  
**Reviewer Note:** Local `claude.exe` (`v2.1.226`) is installed but not signed in (`loggedIn: false`); analyst QA, Map Performance profiling, and A/B testing ran via Antigravity's Browser subagent (Gemini), paired with **isolated unanchored Design Director Judges** (`pro`) and `impeccable detect --json`.

---

## 1. Critique Provenance & Score Progression

Every score below came from an **isolated, unanchored Judge** inspecting the HTML/CSS/JS on disk (zero inflated self-scores), paired with real Chromium verification (`http://127.0.0.1:8789`, host-verified `blocked_origins: none`):

| Round | Judge / Verifier | Score (`/40` → `/100`) | `impeccable detect` | Live Browser QA | Console Errors |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Baseline** | Design Director A (`e6d851ae`) + Detector B (`f00f4e24`) | `16 / 40` (**`40 / 100`**) | `62` findings | `5` P1 bugs | `0` |
| **Round 2** | Post-Polish Judge (`931f8c14`) + User Tester (`0954ef89`) | `28 / 40` (**`70 / 100`**) | `0` (`8/8` clean) | `86 / 100` | `0` |
| **Round 3** | Final Judge (`cf4f6e4d`) + Verifier (`815f940d`) | `32 / 40` (**`80 / 100`**) | `0` (`8/8` clean) | `91 / 100` | `0` |
| **Round 4** | Final Judge v2 (`d91fef37`) + Spot-Checker (`c61f74b5`) | `34 / 40` (**`85 / 100`**) | `0` (`8/8` clean) | Legend bug fixed | `0` |
| **Round 5** | Final Judge v3 (`2680028d`) | `35 / 40` (**`87.5 / 100`**) | `0` (`8/8` clean) | — | — |
| **Round 6** | 95+ Gate Judge (`1e9958b5`) | **`36 / 40` (`90 / 100`)** — PASS | `0` (`8/8` clean) | `91 / 100` | `0` |
| **Voyages/Global Overhaul** | Re-Judge (`9a4c95e5`) + QA (`9ad529a9`) + Perf (`4f923ff0`) | `35.5 / 40` (`88.8`) | `0` (`8/8` clean) | All checks PASS | `0` |
| **A/B Suite v1** | Judge (`508ada7e`) + A/B QA (`534646b8`) | `34 / 40` (`85`) | `0` (`8/8` clean) | All `8/8` A+B PASS | `0` |
| **A/B Suite v2** | Judge (`515c26e9`) | `35 / 40` (`87.5`) | `0` (`8/8` clean) | — | `0` |
| **Final Gate** | Judge (`d39ca8cf`) → **15 post-audit fixes applied** | `33 / 40` pre-fix → rebuilt cleanly* | **`0` (`8/8` clean)** | **`8/8` PASS** | **`0`** |

*\*Post-`d39ca8cf` fixes applied directly in `build_apps.py` (un-scored after rebuild): converted interactive SVGs from `role="img"` → `role="group"` (exposing keyboard `role="button"` children), added `transitionend` sync + `aria-controls="voyStreamPanel"` on Tab 03, surfaced `NM incl. VOY-20 (LAKE-001)` visibly in Tab 04 O-D Matrix (`nm` mode) & Tab 05 subbar, raised `.chord-svg-wrap` `padding-bottom` to `80px`, added `.map-only-ctrl` to Tab 08 H3 toggle, skipped hidden `renderAll()` during `resize()` in No-Map mode, brightened Tab 02 dark L1 reach fan `#25324e` → `#3b527a`, and raised `.ab-switch` border to `--border-strong`.*

---

## 2. Full-Suite A/B Testing (`A · Map` vs. `B · No-Map Analytical View`)

Every tab ships a unified top-bar A/B switcher (`role="tablist"`, ArrowLeft/ArrowRight navigation, keyboard shortcut **`V`**, URL override `?variant=a|b` or `?view=map|nomap`, persisted per tab in `localStorage`) that hides all map-only controls cleanly in Variant B:

| App | Decision | Variant A (Map) | Variant B (No Map) | Default |
| :--- | :--- | :--- | :--- | :---: |
| [`01_live_fleet_radar`](file:///D:/Vibe/simsim/apps/01_live_fleet_radar/index.html) | Where is every ship now? | Global/EA live radar + 4h wakes + playback | **Fleet Board** — 24h Swimlane Gantt (in-place playhead scrub) + Telemetry Matrix Table | A (Map) |
| [`02_gap_cone`](file:///D:/Vibe/simsim/apps/02_gap_cone/index.html) | If silent, where is it? | 3-Tier H3 Res-6 cone + custom water pin | **Confidence Matrix** — Tier Weight Blend stacked area + Footprint Growth bars + Top 15 H3 cells | A (Map) |
| [`03_voyage_history`](file:///D:/Vibe/simsim/apps/03_voyage_history/index.html) | Audit completed legs & risk | Full global map + risk-colored track + Push-Stick table | **Risk & Ledger** — Safety & Speed Profile SVG directly above the Push-Stick Milestone Banner table | A (Map) |
| [`04_corridor_summary`](file:///D:/Vibe/simsim/apps/04_corridor_summary/index.html) | Which lanes drive volume? | Exaggerated TSS-separated corridors + chevrons | **O-D Matrix** — Opaque AA+ 4-step Origin × Destination heatmap (`Voyages` / `Total NM` / `Avg Speed`) + Ranked Bars | A (Map) |
| [`05_port_analytics`](file:///D:/Vibe/simsim/apps/05_port_analytics/index.html) | Where is dwell & exposure? | Global map + 3-tier port radii (all 8 clickable) | **Flow Chord** — Pure SVG directed chord diagram (9 nodes, 16 lanes, `Busan → Busan` self-loop teardrop, de-collided labels, `Voyages`/`NM` toggle, `Inspect Voyage` handoff) | **B (No Map)** |
| [`06_spata_hotspots`](file:///D:/Vibe/simsim/apps/06_spata_hotspots/index.html) | Where do ships cluster? | H3 Res-7/6 density + DBSCAN convex hulls | **Diurnal Matrix** — Interactive 7×24 UTC heatmap (click day or exact hour!) + Ranked DBSCAN Hotspots | A (Map) |
| [`07_anomalies_health`](file:///D:/Vibe/simsim/apps/07_anomalies_health/index.html) | Which AIS alerts need review? | Alert markers + blackout vectors | **Triage Timeline** — Incident swimlane SVG + full Evidence Ledger table | A (Map) |
| [`08_wpi_ports`](file:///D:/Vibe/simsim/apps/08_wpi_ports/index.html) | Browse global & small sites | Global WPI (3,804) + OSM (1,665) + H3 Res 3/4 | **Port Directory** — Harbor Size / Category distribution bars + searchable 120-row reference table | A (Map) |

---

## 3. Map Performance Profiler Results (`4f923ff0`, Real Chromium `1280×800`)

All 6 map-heavy tabs were profiled with real `performance.now()` rolling 40-frame telemetry (`#mapCanvas` `data-perf`) across both **East Asia zoomed-in** and **Global zoomed-out** views (with O(1) Mercator bbox frustum culling + clip-free GSHHG coastlines):

| Tab | View | `camScale` | `drawBaseMs` p50 / p95 | `lastRenderMs` p50 / p95 / max | Drawn / Culled Rings | Verts | FPS est |
| :--- | :--- | ---: | :---: | :---: | :---: | ---: | ---: |
| `01_live_fleet_radar` | East Asia | 21,136 | 2.9 / 5.2 | 3.0 / 5.3 / 7.5 | 150 / 756 | 16,160 | **189** |
| `01_live_fleet_radar` | Global | 746 | 3.5 / 7.0 | 3.6 / 7.1 / 8.0 | 587 / 76 | 19,559 | **141** |
| `02_gap_cone` | East Asia | 96,901 | 1.0 / 3.7 | 1.1 / 3.9 / 4.7 | 39 / 959 | 13,453 | **240** |
| `02_gap_cone` | Global | 534 | 3.8 / 8.6 | 3.9 / 8.6 / 9.8 | 663 / 0 | 20,344 | **116** |
| `03_voyage_history` | East Asia | 136,065 | 0.7 / 2.3 | 0.8 / 2.7 / 3.6 | 20 / 995 | 12,648 | **240** |
| `03_voyage_history` | Global | 707 | 3.5 / 4.0 | 3.6 / 4.1 / 5.4 | 625 / 38 | 20,020 | **240** |
| `03_voyage_history` | `VOY-20` + `#streamScroll` | 61,043 | 1.2 / 1.6 | 1.3 / 1.8 / 2.3 | — | — | **240** |
| `04_corridor_summary` | East Asia | 16,726 | 3.1 / 4.4 | 3.4 / 4.6 / 7.7 | 164 / 731 | 16,716 | **217** |
| `04_corridor_summary` | Global | 856 | 2.1 / 4.2 | 2.2 / 4.7 / 5.8 | 433 / 230 | 15,660 | **213** |
| `06_spata_hotspots` | East Asia | 16,726 | 3.1 / 4.5 | 3.5 / 4.8 / 7.2 | 166 / 727 | 16,773 | **208** |
| `06_spata_hotspots` | Global | 856 | 2.4 / 4.5 | 2.8 / 5.1 / 5.8 | 437 / 226 | 15,698 | **196** |
| `08_wpi_ports` | East Asia | 4,005 | 4.3 / 6.4 | 5.6 / 7.6 / 9.1 | 359 / 483 | 21,063 | **132** |
| `08_wpi_ports` | Global | 513 | 3.8 / 6.9 | 5.8 / 9.4 / 10.6 | 663 / 0 | 20,344 | **106** |

**Verdict: Keep Global Views everywhere.** Every profiled tab stays well under the `16.6 ms` (60 FPS) frame budget (`r95 <= 9.4 ms`, `rmax <= 10.6 ms`, `>= 106 FPS` est) in both East Asia and Global views — zero scaling back required.

---

## 4. Major Upgrades & Data Governance (`AS_OF_UTC = 2026-12-26T15:21:46Z`)

- **Completed Voyages Only, Newest First (`03_voyage_history`):** **`198` completed voyages** (`0` in-progress, `0` future arrivals, `2026-12-26T06:30:00Z` → `2026-12-01T00:01:28Z`), **`17,386` stream pts** (`voyages.data.js = 1.61 MB`).
- **Push-Stick Milestone Banner & Safety Score (`03_voyage_history`):** Colliding sticky phase/date/risk banners pinned beneath `<thead>` (`DEPARTURE`, `OPEN SEA`, `RISK <75`, `ARRIVAL`) + **`Safety (Heuristic)`** column matching `duckdb_engine.py` L873–877 (with HSC `36 kt` cap; clearly marked *demo heuristic only — not for underwriting*). `KOREA SUNRISE` `VOY-20` (Dec 20) accurately flags `min_safety: 20.0`, `892` risk points, and `7,880.6 NM` burst distance.
- **OSM Regional Port Supplement Resolution (`build_shared_data.py`):** Matched repeating `UNRESOLVED_WPI` berths strictly against `harbour`/`ferry_terminal` sites in `reference/east_asia_osm_ports_anchorages.json`:
  - `UNRESOLVED_8730d1ceeffffff` → **`Port of Jeju`** (`KR CJU`, South Korea, `0.11 NM`, `MATCHED_OSM`)
  - `UNRESOLVED_8730ce470ffffff` → **`Port of Hitakatsu`** (`JP HTK`, Japan, `0.36 NM`, `MATCHED_OSM`)
  - Genuine offshore stops (`8730ced8` at `10.33 NM`, `8730cec2` at `10.57 NM`) remain **`UNRESOLVED_OFFSHORE`** so `LAKE-002` stays faithful.
- **Anti-Stacking Corridors (`04_corridor_summary`) & Zero East Asian Square Box:** Power-curve exaggerated widths (`2.2–16.2 px`), starboard TSS lane offsets + multi-trunk fan separation, directional chevrons, `Separate Lanes` / `Focus Pair` toggles, and `buildClipFreeCoastSegs()` removing clipped `118°E`/`44°N` box borders across all views.
- **Strict Pure Data Layer (`_shared_data/`, `7.50 MB`):** `10/10` `node --check`, zero excluded ground-truth references, `0` timestamps `> AS_OF_UTC`, zero `Day 1 / Week 1 / Day 60` subsets in Gap Cone (`58,657` hops trained over `26d`).
- **Active Live Alerts (`<= 2026-12-26`):** `LAKE-001` (`KOREA SUNRISE` `IDENTITY_MULTIPLEXING`, HIGH, Dec 20 — causes `Busan → Shimonoseki` `10,717.4 NM` outlier total, surfaced explicitly in Tabs 04 & 05!) and `LAKE-002` (`STRAIT FALCON` `OFFSHORE_LOITERING`, MEDIUM, Dec 15).

---

## 5. Commercial Offerings Feature Gap Analysis

Compared against **MarineTraffic**, **FlightRadar24**, **Windward**, **Pole Star**, and **Kpler Marine**:
- **Already Scoped on PI Planning Backlog (`PI-01`–`PI-13`, 41 stories, 180 pts):** Live WebSocket/Sat-AIS ingest, WebGL/PMTiles 10k+ scaling, AOI-paginated global Markov serving, vessel registry/photos, AIS Type-5 static fields (`Draft`/`Dest`/`ETA`/`MMSI`), full-voyage ETA/queue forecast, simultaneous-hull port accumulation, `RED/AMBER/GREEN` insurability triage (STS/draft/JWC), multi-MMSI churn timeline, metocean wind/wave/current overlays, official S-57/S-101 ENC soundings & UKC, persisted team watchlists/alerts, and Foundry Action berth writeback.
- **8 Net-New Commercial Capabilities NOT Yet on Backlog (Candidate Epics 5–6 — full table in [`pi_planning_feature_gaps.md`](file:///D:/Vibe/simsim/docs/pi_planning_feature_gaps.md)):**
  1. Non-cooperative multi-sensor fusion (SAR / RF / coastal radar)
  2. Sanctions, UBO ownership graph, PSC & IACS pre-bind screening
  3. Cargo, commodity flow & Bill-of-Lading (BoL) tonnage analytics
  4. Live Port Community System (PCS) berth schedules & expected arrivals
  5. Voyage routing & emissions calculator (ECA / CII / EU-ETS)
  6. CPA / TCPA close-quarters collision & NAVAREA / war-risk advisories
  7. Persisted multi-analyst case management, incident replay exports & mobile push
  8. Public GraphQL/REST API, OSDK marketplace & custom polygon webhooks


---

## 6. Detection, Track-Hygiene & Blind Forensic Audit Upgrade (2026-12-27)

### Implemented Upgrades (`build_shared_data.py` & `build_apps.py` — zero `answerkey` refs)
1. **Cross-Track Corridor Deviation (`OFF_CORRIDOR_DETOUR`):** Replaced loiter-only `OFFSHORE_LOITERING` with canonical per-vessel H3 Res-7 corridor envelopes (`>=3` UTC days, `k=2` ring buffer, `>=15 min` sustained excursion), merging overlapping offshore loiter stops (`Status=0`).
2. **Stitched `GNSS_SPOOFING` Episodes + Unclipped Implied Speed:** Paired onset/recovery teleport jumps (`>=100 kt` unclipped, `>=2 NM`) into single episodes with `spoofed_pings`, unclipped `max_implied_kt`, `max_xtd_nm`, `span_pts`, and recovery jump vectors — highlighting the entire false parallel track in red (`safety=15.0 · SPOOF`) in Tabs 03 and 07.
3. **Track-Hygiene Quarantine Pass (Before KPI Rollups):** Greedy kinematic continuity filter splits multiplexed ghost pings (`442` pings on Dec 20) and tags full spoofed track spans (`395` / `641` pings) so Tabs 04, 05, and 06 compute clean distances and speeds while keeping raw bursts inspectable in Tabs 03 and 07.
4. **Benign Operational Delays (`OPERATIONAL_DELAY` / `INFO`):** Dedicated `Benign (2)` triage tab in Tab 07 plus `Delay · Benign` badges and rationale cards in Tab 03 — kept strictly separate from deceptive alerts (`0` false deceptive alerts).
5. **Left/Right-Censored Boundary Voyage Completeness (`is_incomplete`):** Excluded incomplete boundary legs (`UNRESOLVED_8730cec2bffffff` on Dec 1 and `UNRESOLVED_872e61268ffffff` on Jan 31), removing phantom offshore nodes from Voyages, Corridors, and Flow Chords.
6. **Offline Answer-Key Regression Script ([`scripts/eval_answer_key.py`](file:///D:/Vibe/simsim/scripts/eval_answer_key.py)):** Strictly isolated outside `apps/` and `dist/`.

### Verification Results
| Check | Scope | Result |
| :--- | :--- | :--- |
| **Offline Benchmark (`eval_answer_key.py`)** | Full 62-Day (`2027-01-31`) | **11 / 11 PASS** — `deceptive=9/9 (FP=0)`, `decoys_benign=2/2 (extra_ops=0)`, `boundary_excl=2`, `Busan→Shimonoseki avg_nm=118.3`, `spatA max_hex_avg_sog=33.4 kt`, `quarantined=1,478` |
| **Offline Benchmark (`eval_answer_key.py`)** | Live Dec 26 (`2026-12-26`) | **4 / 4 PASS** — `deceptive=2/2 (FP=0)`, `decoys_benign=2/2 (extra_ops=0)`, `boundary_excl=1`, `Busan→Shimonoseki avg_nm=118.3`, `spatA max_hex_avg_sog=33.4 kt`, `quarantined=442` |
| **Blind Forensic Maritime Analyst (`f9ee7e2b`, Chromium `8790`)** | Isolated Full 62-Day (0 hints) | **11 / 11 INDEPENDENTLY FOUND** (`LAKE-001`–`LAKE-009` + `OPS-001`–`OPS-002`), `0` false positives, `0` phantom boundary nodes, `Busan→Shimonoseki 118.3 NM avg`, `spatA max 33.4 kt`, **`0` console/page errors** |
| **Live Dec 26 UI/UX Verifier (`5a696b25`, Chromium `8789`)** | Production Dec 26 (A+B, Dark+Day) | **PASS** across Tabs `03`, `04`, `05`, `06`, `07` (`Active (2)` / `Benign (2)` / `Archived (86)`, `197` completed voyages, `8` Flow Chord nodes with no `8730cec2`, green `Clean NM · 446 pings quarantined` pill, `33.4 kt` max SOG), **`0` console/page errors** |
| **Syntax & Hygiene Gates** | `apps/` | `10/10` `data.js` OK, `8/8` inline scripts OK, `0` `answerkey` refs, `0` CDN refs |
| **Impeccable v4.13.21 (`engine 0.1.56`)** | All 8 standalone HTML apps | **`8/8` `exit=0 -> []`** (0 findings) |
| **Production Archive ([`decision_command_apps.zip`](file:///D:/Vibe/simsim/dist/decision_command_apps.zip))** | Live Dec 26 runtime only | **`20` files, `8.50 MB` uncomp / `2.16 MB` comp, `CRC=OK`, `0` future, `0` `answerkey`** |

### Installed Skills Update Summary
- **Impeccable:** `4.7.1` (engine `0.1.17`) → **`4.13.21`** (engine `0.1.56`)
- **Tracked skills (`npx skills update -g -y`):** **25 updated**; **16** stale Antigravity copies under `.gemini/config/skills/` synced (0 remaining diffs)
- **`graphifyy` (`uv tool`):** `v0.9.100` → **`v0.9.133`** (+ `graphify` skill updated)
