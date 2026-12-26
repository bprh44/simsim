# Validation Evidence & Reproducible Checks

- **Source Baseline:** Git `HEAD` `a5c853826825956a4f0cab4d24c00b95351290a1` (`main`, uncommitted Foundry handoff prep layer included; no Foundry files modified)
- **External Python Environment:** Python `3.12.10` (`duckdb==2.0.0`, `h3==4.5.0`, `fastapi==0.162.0`, `uvicorn==0.54.0`, `pydantic==2.14.1`, `searoute==1.6.0`, `geojson==3.3.0`, `networkx==3.7`)
- **External Node Environment:** Node `v24.19.0` / npm `12.0.2`
- **Notice:** All checks below executed on the **external Windows prototype host**. A passing external check does NOT establish Foundry build, Ontology permission, runtime, or deployed UI compatibility.

---

## 1. External Checks Executed

| Check ID | Scope | Command / Method | Environment | Exit Code | Result & Observed Output |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `CHK-01` | Isolated Medallion + IDLE + Voyage + Markov + Anomalies (`ais_priority_slice` & `ais_deceptive_edge_cases`) | `python scripts/validate_handoff_fixtures.py` | External Python `3.12.10` (`tempfile` isolated DB) | `0` | **PASS** — `ais_priority_slice`: `bronze=77` (1 duplicate + 1 Null Island dropped from 79 raw), `voyages=1`, `corridors=1`, `anomalies=1` (`DARK_AIS_GAP` `HIGH`), `markov_states=64`; `ais_deceptive_edge_cases`: `bronze=14`, `voyages=1`, `corridors=1`, `anomalies=7` (`OFFSHORE_LOITERING`, `GNSS_SPOOFING`, `IDENTITY_MULTIPLEXING`, `STATUS_MISMATCH`), `markov_states=5`. |
| `CHK-02` | Python bytecode compilation across core engine & scripts | `python -m py_compile duckdb_engine.py lakehouse_pipeline.py server.py simulator_engine.py scripts/validate_handoff_fixtures.py scripts/package_handoff.py` | External Python `3.12.10` | `0` | **PASS** — All 6 modules compiled cleanly. |
| `CHK-03` | JavaScript syntax verification | `node -c` on `static/js/app_shell.js`, `static/js/map_config.js`, `static/js/simulator.js`, `static/js/simulator_engine_client.js`, `static/js/viewer.js`, `spatA/static/js/map_config.js` | External Node `v24.19.0` | `0` | **PASS** — Exit `0` for all 6 files. |
| `CHK-04` | Live prototype UI visual capture | Headless Microsoft Edge CDP (`1440x900`) against local `uvicorn server:app --port 8766` | Windows x64 + Edge + Python `3.12.10` | `0` | **PASS** — Captured 6 live PNGs under `handoff/screenshots/` (`150 KB` – `309 KB` each) covering `VIS-01` through `VIS-06`. |
| `CHK-05` | Secret scrubbing, path hygiene, & transfer ZIP audit | `python scripts/package_handoff.py` | External Python `3.12.10` | `0` | **PASS** — Generated `handoff/dist/simsim-handoff-a5c8538.zip` plus sidecars `.zip.sha256` and `.metadata.json` beside the archive; includes `FOUNDRY PREP.md`, `EXTERNAL AGENTS.md`, and Option A Ontology/Widget alignment; excludes `ux-showcase/`; sanitized `DEFAULT_KEY` in `map_config.js` files; verified 0 secrets, 0 symlinks, 0 nested archives, 0 traversal paths. |
| `CHK-06` | Portable `ux-showcase/` offline smoke check & zero-CDN scan | Headless Edge CDP (`file:///.../ux-showcase/`) + `node -c ux-showcase/shared/showcase.js` + regex scan | Windows x64 + Edge + Node `v24.19.0` | `0` | **PASS** — `0` runtime/console errors on `index.html` (`8` catalog items) and `01`/`02`/`04`/`06`/`07`; code blocks populated; `0` secrets or external CDN URLs. Kept decoupled from Foundry handoff. |

---

## 1A. Phase 1 Lean Core Spine & Gold Analytic Envelope Checks (Post-Build)

| Check ID | Scope | Command / Method | Environment | Exit Code | Result & Observed Output |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `P1-01` | Python compilation & isolated handoff fixture regression (`gold_analytic_events` compatibility) | `python -m py_compile duckdb_engine.py server.py scripts/validate_handoff_fixtures.py scripts/package_handoff.py` + `python scripts/validate_handoff_fixtures.py` | External Python `3.12.10` | `0` | **PASS** — All 4 Python modules compiled; `ais_priority_slice` (`bronze=77, voyages=1, corridors=1, anomalies=1, markov_states=64`) and `ais_deceptive_edge_cases` (`bronze=14, voyages=1, corridors=1, anomalies=7, markov_states=5`) passed; `gold_analytic_events` populated (`1` row per fixture). |
| `P1-02` | Phase 1 SPA JavaScript syntax check | `node -c` on `static/js/data_client.js`, `static/js/analytic_registry.js`, `static/js/plugins/corridor_summary_plugin.js`, `static/js/views/fleet_view.js`, `static/js/views/voyage_view.js` | External Node `v24.19.0` | `0` | **PASS** — All 5 Phase 1 JS modules exited `0`. |
| `P1-03` | Live Phase 1 REST API & SPA HTML endpoints | Local `uvicorn server:app --host 127.0.0.1 --port 8767` (`GET /api/gold/analytics`, `/api/gold/analytics/corridor_summary`, `/api/gold/analytics/corridor_summary/aggregate`, `/api/core/fleet`, `/api/core/fleet/aggregate`, `/api/core/voyages`, `/app.html`) | Python `3.12.10` (`httpx`) | `0` | **PASS** — All 7 endpoints returned HTTP `200` with expected JSON schemas (`corridor_summary` `row_count=4`, `sum_metric=68.0`, `avg_metric=17.0`; fleet `total_vessels=5`, `underway_vessels=4`, `moored_vessels=1`, `h3_cells_occupied=4`; `voyages` `total=68`). |
| `P1-04` | Phase 1 `app.html` live SPA & 3-slot plugin verification | Headless Microsoft Edge CDP (`1440x900`) against `http://127.0.0.1:8767/app.html` | Windows x64 + Edge CDP | `0` | **PASS** — `0` console/runtime/network errors; left sidebar fixed at `x=0, y=0` (`w=220, h=900`); zero API key inputs/strings in DOM; Voyages rendered 4 pure Silver KPI cards (`29.8 NM`, `15.2 kts`, `0h 30m`, `2h 32m`), `3` sticky milestone rows, non-overlapping HUD/zoom/layer bar, Corridor Summary inspector card, and dynamic map layer toggle (`262 -> 270` SVG paths); Fleet (`5` rows) and Corridor Summary (`4` rows, `IMaritimeAnalyticEvent`) switched cleanly with zero page reloads. |

---

## 2. Synthetic Fixtures Included

1. **Priority Slice (`VIS-01`, `DATA-01..04`):**
   - Input: [`handoff/fixtures/ais_priority_slice_input.csv`](file:///D:/Vibe/simsim/handoff/fixtures/ais_priority_slice_input.csv) (`79` raw rows, synthetic vessel `HANDOFF FERRY 1` / `IMO9111112`).
   - Expected: [`handoff/fixtures/ais_priority_slice_expected.json`](file:///D:/Vibe/simsim/handoff/fixtures/ais_priority_slice_expected.json).
   - Edge cases covered: burst duplicate `(IMO, DateTime, LAT, LON)` dedup, Null Island `(0, 0)` removal, departure 45m IDLE (`0h 45m`), 15-min transit slowdown `< 30m` non-split, 12-min underway blackout (`DARK_AIS_GAP`), arrival IDLE formation boundary (`06:55:00Z` instead of dwell tail `07:25:00Z`), Top-3 Markov transitions.

2. **Deceptive AIS Edge Cases (`DATA-06`, `VIS-03`):**
   - Input: [`handoff/fixtures/ais_deceptive_edge_cases_input.csv`](file:///D:/Vibe/simsim/handoff/fixtures/ais_deceptive_edge_cases_input.csv) (`14` rows, synthetic vessel `EDGE CASE VESSEL` / `IMO9222225`).
   - Expected: [`handoff/fixtures/ais_deceptive_edge_cases_expected.json`](file:///D:/Vibe/simsim/handoff/fixtures/ais_deceptive_edge_cases_expected.json).
   - Edge cases covered: `OFFSHORE_LOITERING` outside `PORT_GEOFENCE_NAMES`, `GNSS_SPOOFING`, `IDENTITY_MULTIPLEXING`, and port `STATUS_MISMATCH`.

---

## 3. Foundry-Only Checks (`not run`)

| Check ID | Scope | Status | Reason |
| :--- | :--- | :--- | :--- |
| `FND-01` | Foundry Python Transforms build with `h3` against governed AIS dataset | `not run` | Requires Foundry Code Repositories workspace & dataset RIDs (`TARGET_ENVIRONMENT.yaml`). |
| `FND-02` | Ontology Object Type link resolution (`Vessel -> Voyage -> Ping -> Anomaly`) | `not run` | Requires live Foundry Ontology enrollment & row-level markings verification. |
| `FND-03` | Workshop Custom Widget / OSDK React build, CSP, & approved tile server render | `not run` | Requires target React/Vite template and Foundry-hosted basemap endpoint. |
| `FND-04` | Permission-denied UI handling (`401/403` vs zero records) inside Workshop | `not run` | Prototype FastAPI has no Foundry auth/markings enforcement. |

---

## 4. Packaging Checksum Note

The SHA-256 digest and full file inventory for the transfer archive are written **beside** the archive in [`handoff/dist/simsim-handoff-a5c8538.zip.sha256`](file:///D:/Vibe/simsim/handoff/dist/simsim-handoff-a5c8538.zip.sha256) and [`handoff/dist/simsim-handoff-a5c8538.metadata.json`](file:///D:/Vibe/simsim/handoff/dist/simsim-handoff-a5c8538.metadata.json) (not inside the `.zip`, per handoff packaging guidelines).
