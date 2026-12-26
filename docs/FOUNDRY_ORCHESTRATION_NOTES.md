# Foundry Browser-Assisted Orchestration — Process Notes

Living retrospective for replicating `d:\Vibe\simsim\apps\` (source of truth) into Palantir Foundry (`Vessels` / `gitupload` / Workshop `Decision Command · Maritime AIS`).

## Context
- **AI FDE session:** `4bd5dae2-8f73-41aa-a311-9b0d659fec32` (branch `feat/handoff-1226-standalone-tabs`)
- **Workshop module:** `ri.workshop.main.module.a6d5681d-ba38-4d42-815d-a850cb5bef91` (currently widget `0.2.1`)
- **SuperRepo:** `gitupload` (`ri.stemma.main.repository.0da388c9-58d4-4ae6-a3f3-90472beecf53`, `com.jinx.vessels`)
- **Local source of truth snapshot:** `2026-12-26T15:21:46Z` (`26` days)

## What Works
- **Browser-pane SSO takeover + idle subagent reuse:** User signs in once directly in the tab; reusing the same browser subagent preserves session cookies with zero credential handling.
- **Direct AI FDE conversation for repo context:** Reading the AI FDE thread and `Vessels` Compass folder quickly reveals exact RIDs, branch name, widget version, and open caveats.
- **Local Python inventory before browsing:** Summarizing `apps/01..08` and `_shared_data/*.data.js` locally costs zero browser tokens and yields exact parity targets (`as_of_utc`, row/vessel/port counts).
- **Live Workshop View verification:** Checking the actual rendered Workshop iframe catches runtime crashes (`useLocation()` outside `<Router>`) that Foundry CI builds and static design reviews miss.

## What Doesn't / Pitfalls
- **Multi-tab browser sweeps burn tokens fast:** Auditing all 8 tabs + standalone URL in one pass consumed heavy context. **Rule:** strictly **1 tab at a time** (fix -> verify -> move on).
- **Workshop Custom Widget lacks `<Router>` context:** `01_live_fleet_radar` passed CI (`0.2.1`) and design review, yet crashes on mount inside Workshop sandbox iframes because `useLocation()` requires an outer `<Router>`. Add no-router mount tests for every standalone tab widget.
- **Widget parameter labels > 100 chars break CI:** Tag `0.2.0` failed CI until `widgets/src/main.config.ts` labels were shortened (`0.2.1`).
- **Standalone Developer Console URL reset:** `vessels-nav-ekrlwinfnr3usygv.apps.usw-22.palantirfoundry.com` failed with `net::ERR_CONNECTION_RESET`, whereas Workshop View sandboxes (`sandboxes-mixite.palantirfoundry.com`) rendered cleanly.
- **Silent static snapshot drift:** Foundry Tabs 2–7 serve `2026-12-26 12:33Z` and Tab 8 serves `12:07Z`, while local `_shared_data` is `2026-12-26T15:21:46Z`. Always compare `as_of_utc` and entity counts (e.g., Tab 4 `16` vs `15` lanes; Tab 6 `93,137` vs `92,792` pings; Tab 8 `292/1,289` vs `3,804/1,665`).
- **Unmerged feature branch:** Repo edits stay on `feat/handoff-1226-standalone-tabs` (not merged to `master`).

## Tab-by-Tab Parity Tracker
| Tab | Module | Foundry Status (`0.2.1`) | Local Target (`15:21:46Z`) | Next Action |
|---|---|---|---|---|
| 1 | `Live Fleet Radar` | **Crashed** (`useLocation()` outside `<Router>`) | 6 vessels, 1,816 H3 pool, 3,694 frames, 197 voyages | Fixing via AI FDE (pause before `0.2.2` release) |
| 2 | `Gap Cone` | Loaded (`12:33Z`, target dropdown slightly truncated at 1280px) | 7 scenarios, 4,228 res-8 cells | Queued |
| 3 | `Voyage History` | Loaded (`12:33Z`, Vessel combobox scrolled offscreen in inspector) | 197 voyages, 6 vessels | Queued |
| 4 | `Corridors` | Loaded (`12:33Z`, 16 lanes) | 15 corridors | Queued |
| 5 | `Port Analytics` | Loaded (`12:33Z`, 8 active ports) | 8 active ports | Queued |
| 6 | `Density & Hotspots` | Loaded (`12:33Z`, 93,137 pings; markers 1 & 3 overlap Izuhara) | 92,792 pings, 11,322 rows | Queued |
| 7 | `Anomalies` | Loaded (`12:33Z`, 2 alerts + 86 archived) | 2 `anoms_62d`, 2 `op_notices`, 86 legacy | Queued |
| 8 | `Ports & Anchorages` | Loaded (`12:07Z`, 292 NGA / 1,289 small sites) | 3,804 WPI ports, 1,665 OSM sites | Queued |
