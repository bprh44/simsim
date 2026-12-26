# Foundry `/flow` Handoff Guide — Maritime AIS Spatiotemporal Cockpit (`simsim` & `spatA`)

## 1. Audience & User Decision

- **Audience:** Foundry Architect, Builder, Auditor, and Synthesizer operating `/flow` on the target Palantir Foundry enrollment.
- **Core User Decision:** Maritime analysts and fleet compliance operators need a full-page Palantir Foundry Workshop experience to inspect commercial vessel movements, verify stop-to-stop voyage performance against port dwell and transit duration expectations (**Phase 1 Lean Silver Core**), and incrementally attach pluggable behavioral/predictive analytics—safety scoring, deceptive AIS alerting, 3rd-order H3 Markov forecasting, JSD predictability, and DBSCAN hotspots (**Phase 2 Pluggable Gold Analytics**)—through a single standardized envelope (`IMaritimeAnalyticEvent`).
- **Target Execution Surface:** Full-page **Workshop custom React widget (or OSDK React app)** backed by Foundry managed datasets and Ontology objects (NOT a verbatim port of the prototype's multi-HTML pages or local FastAPI/DuckDB server).

---

## 2. Facts, Assumptions, Decisions, and Open Questions

### Facts (Observed in Prototype Baseline `a5c8538` + Phase 1 Extensible Cockpit)
- **Pipeline (`duckdb_engine.py`, `lakehouse_pipeline.py`):** Implements Raw CSV -> Bronze (10-column validation + dedup + Null Island exclusion) -> Silver (point-to-point Haversine kinematics, H3 Res 8/7, strict `< 2.0 kt` in 1 `h3_res8` cell for `>= 30 min` IDLE state machine, stop-to-stop voyage segmentation with `transit_duration_hrs` / `transit_duration_formatted`) -> Gold (`gold_fleet_state`, `gold_corridor_kpis`, standardized `gold_analytic_events` envelope populated with reference `corridor_summary`, plus Phase 2 tables `gold_anomalies`, `gold_markov_transitions`, `jsd_metrics`).
- **Phase 1 Lean Core Spine (`app.html`, `static/css/cockpit.css`, `static/js/data_client.js`, `static/js/analytic_registry.js`, `static/js/views/voyage_view.js`, `static/js/views/fleet_view.js`, `static/js/plugins/corridor_summary_plugin.js`):** Zero-reload vanilla JS SPA with flush left collapsible Medallion sidebar (`220px` / `64px`), `VIS-01` Voyages (4 pure Silver KPIs: `Distance`, `Average Speed`, `Prior Dwell`, `Transit Duration`; Leaflet + H3 playback map + dynamic map layer toggles; sticky milestone telemetry table; dynamic inspector card slot), `VIS-02` Fleet Overview, explicit 4-state UI (`loading`, `empty`, `permissionDenied`, `error`), `DataClient` + `WidgetHostContext` adapter seam, and 3-slot `AnalyticRegistry` (`sidebarPage`, `mapLayer`, `inspectorCard`) demonstrated end-to-end by `corridor_summary_plugin.js`.
- **Legacy Multi-Page Prototype (`viewer.html`, `spatA/index.html`, `ports.html`, `index.html`, `static/js/app_shell.js`):** Retains full Phase 2 visual references (Safety Score, Top-3 Markov cone, heuristic JSD, Anomaly Monitor, `spatA` H3/DBSCAN, Ports Explorer, and out-of-scope Route Studio).
- **Deterministic Fixtures (`handoff/fixtures/`):** Isolated Python 3.12 test runs verify Bronze dedup/Null-Island removal, `< 30m` slowdown non-splitting, exact IDLE boundary attribution (`departure_utc` = latest IDLE ping, `arrival_utc` = first formed IDLE ping), `DARK_AIS_GAP`, `OFFSHORE_LOITERING`, `GNSS_SPOOFING`, `IDENTITY_MULTIPLEXING`, and `STATUS_MISMATCH`.

### Assumptions
- The target Foundry enrollment already ingests or can ingest the canonical 10 AIS columns (`DateTime, LAT, LON, SOG, COG, Heading, Name, IMO, Type, Status`) and expose governed Ontology objects/datasets to a full-page Workshop widget.
- React Router / in-widget state tabs will replace the prototype's multi-HTML navigation (`viewer.html`, `ports.html`, `spatA/index.html`) inside a single Foundry SPA bundle while keeping the Left Sidebar (`VIS-SHELL`) constant.

### Decisions Already Made by Owner
1. **Strict Silver IDLE rule:** Speed `< 2.0 kt` continuously inside 1 single `h3_res8` cell for `>= 30 minutes` (`1800s`).
2. **Stop-to-stop voyage boundaries:** `departure_utc` = latest IDLE ping of prior stop; `arrival_utc` = first moment IDLE forms (`>= 1800s`) at arrival stop.
3. **Full-page Workshop Shell (`VIS-SHELL`):** Persistent solid flush-left collapsible sidebar grouped by Medallion tier with tactile horizontal hover slide (`translateX`) and Zero-UI basemap API key exposure.
4. **Sticky Section Milestone Headers (`VIS-01`):** Telemetry streams group pings behind colliding `position: sticky` phase/date banners (Departure IDLE, Open Sea Transit, Arrival IDLE Formed).
5. **Phase 1 Lean Silver Core vs. Phase 2 Pluggable Gold Architecture:** Phase 1 core (`app.html`, `/api/core/*`, `DATA-01..03`, `DATA-05`) exposes only deterministic Silver kinematics, fleet state, and 4 pure Silver Voyage KPIs (`Distance`, `Average Speed`, `Prior Dwell`, `Transit Duration`). Higher-order Gold analytics (Safety Score, 3rd-order Markov cone, JSD, Anomalies, DBSCAN) plug in during Phase 2 via the standardized **Gold Analytic Envelope (`gold_analytic_events` / `IMaritimeAnalyticEvent`)** and 3-slot `AnalyticModule` contract (`sidebarPage`, `mapLayer`, `inspectorCard`), proven in Phase 1 by `corridor_summary`.

### Open Questions & Approvals Required (`FLOW_HANDOFF.yaml`)
1. Exact Ontology Object Type API names, RIDs, and primary keys (`Vessel`, `Voyage`, `Port`, `AnomalyAlert`) plus approval of the proposed `IMaritimeAnalyticEvent` interface.
2. Workshop Custom Widget SDK vs OSDK React template/toolchain/bundler versions and approved CSP/network policy.
3. Availability of `h3` in Foundry Python Transforms (or Spark H3 UDF alternative) and internal approved basemap tile server (replacing CARTO).
4. Authoritative Foundry port geofence dataset to replace prototype bounding boxes (`PORT_GEOFENCE_NAMES`), plus multi-label vs single-label anomaly cascade confirmation for Phase 2.
5. Confirmation that `VIS-06` (Synthetic Route Studio) remains prototype-only / excluded from production Foundry deployment.

---

## 3. What Works vs. Prototype-Only / Incomplete

- **Ready to carry over as specs/logic:**
  - Data contracts `DATA-01` through `DATA-08` and `GOLD-ENV` (`gold_analytic_events` / `IMaritimeAnalyticEvent`) ([`DATA_CONCEPTS.md`](file:///D:/Vibe/simsim/docs/DATA_CONCEPTS.md) & [`DATA_DICTIONARY.md`](file:///D:/Vibe/simsim/docs/DATA_DICTIONARY.md)).
  - Visual layouts, 3-slot `AnalyticModule` plugin contract, 4-state UI rules, and acceptance criteria `VIS-SHELL` & `VIS-01`–`VIS-05` ([`VISUAL_SPEC.md`](file:///D:/Vibe/simsim/docs/VISUAL_SPEC.md)).
  - Client/host adapter patterns (`static/js/data_client.js`, `static/js/analytic_registry.js`, `static/js/plugins/corridor_summary_plugin.js`) demonstrating clean separation between UI components, `DataClient` queries, `WidgetHostContext`, and Phase 2 `executeAction` hooks.
  - Kinematic/IDLE/voyage/Markov algorithms verified against isolated fixtures.
- **Prototype-only infrastructure (do NOT port verbatim):**
  - `server.py` (including `/api/core/*` and `/api/gold/analytics/*` mock endpoints), `spatA/server.py`, and `data/datalake.duckdb` (replace with Foundry Transforms + OSDK/Functions).
  - Public CDN tags (`cdn.tailwindcss.com`, Google Fonts, `unpkg.com` Leaflet/`h3-js`, `cdnjs` PapaParse) and hardcoded CARTO basemap key (scrubbed automatically in the transfer ZIP).
  - Legacy `viewer.html` row-level JSD uses a ROT heuristic placeholder; replace with true corridor KL/JSD divergence in Phase 2 Foundry plugin.
  - `resolve_port_name()` uses Korea-Japan Strait bounding boxes; replace with Foundry port geofence join.

---

## 4. Viewing & Local Run Instructions (plus Static Fallback)

- **Static Visual Fallback (No server/network required):** Inspect all rendered screens directly in [`handoff/screenshots/`](file:///D:/Vibe/simsim/handoff/screenshots) alongside [`VISUAL_SPEC.md`](file:///D:/Vibe/simsim/docs/VISUAL_SPEC.md).
- **Run Fixture Validator (Isolated, Zero DB Side Effects):**
  ```powershell
  python scripts/validate_handoff_fixtures.py
  ```
- **Run Local Prototype Cockpit (Optional Local Inspection):**
  ```powershell
  # Requires Python 3.12+ with requirements.txt installed
  uvicorn server:app --host 127.0.0.1 --port 8765
  # Phase 1 Lean Core Spine SPA (recommended): http://127.0.0.1:8765/app.html
  # Legacy full-feature reference prototype: http://127.0.0.1:8765/viewer.html
  ```

---

## 5. Acceptance Criteria & Security / Data Handling Notes

- **Phase 1 Priority Slice (`VIS-SHELL`, `VIS-01`, `VIS-02` + `DATA-01..03`, `DATA-05`, `GOLD-ENV` `corridor_summary`):**
  1. Fixture `ais_priority_slice_input.csv` produces exact expected outputs in `ais_priority_slice_expected.json`.
  2. `app.html` (`VIS-01`) displays the 4 Pure Silver KPI cards (`Distance`, `Average Speed`, `Prior Dwell`, `Transit Duration`), vessel/voyage switcher, interactive map with H3 track + dynamic map layer toggle (`Corridor Summary`), playback slider, sticky-header telemetry stream, and dynamic inspector card slot.
  3. `VIS-02` renders fleet KPIs via `aggregateFleet()`, search/status filters, and zero-reload drill-down to `VIS-01`.
  4. Empty query results vs HTTP 401/403 permission-denied Ontology errors render distinct UI states (never show `0` to mean unauthorized).
- **Phase 2 Pluggable Gold Modules (`DATA-04` Markov, `DATA-06` Anomalies, Safety Score, JSD, `VIS-04` DBSCAN):**
  1. Fixture `ais_deceptive_edge_cases_input.csv` matches `ais_deceptive_edge_cases_expected.json`.
  2. Each Phase 2 module publishes via `IMaritimeAnalyticEvent` / `gold_analytic_events` and registers via the 3-slot `AnalyticModule` contract without altering Phase 1 Silver Core schemas or views.
- **Security & Secrets Hygiene:**
  - The transfer ZIP created by [`scripts/package_handoff.py`](file:///D:/Vibe/simsim/scripts/package_handoff.py) strips the prototype CARTO `DEFAULT_KEY` from `map_config.js`, excludes `data/`, `output/`, `datalake.duckdb`, `.git/`, `graphify-out/`, and writes a `.sha256` + `.metadata.json` **beside** the ZIP.
  - All included fixtures and references use synthetic vessel/track data only.

---

## 6. Proposed Work Units for `/flow`

### Phase 1 — Architecture & Lean Core Spine

| Work Unit | Depends On | Source Read Paths | Proposed Write Scope | Preserved Contracts | Acceptance Evidence | Risks & Stop Conditions |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`WU-01`** Architect: Target, Ontology & `IMaritimeAnalyticEvent` Audit | None | `FLOW_HANDOFF.yaml`, `docs/DATA_CONCEPTS.md`, `TARGET_ENVIRONMENT.yaml` | `unresolved` (Foundry architecture decision doc) | `DATA-01..08` keys, `IMaritimeAnalyticEvent` 10-field envelope, UTC basis | Verified inventory of Foundry Ontology types/interface, Transform runtime (`h3`), tile endpoint, & approved UI SDK | **Stop** if `DateTime/LAT/LON/SOG/IMO` unavailable or CSP blocks tile/map library with no approved fallback |
| **`WU-02`** Builder: Phase 1 Silver Core & Gold Envelope Pipeline | `WU-01` | `duckdb_engine.py` (Bronze/Silver/Fleet/Envelope), `docs/DATA_CONCEPTS.md`, `handoff/fixtures/*` | `unresolved` (Foundry Python/SQL Transforms repo) | `DATA-01`, `DATA-02`, `DATA-03` IDLE (`<2kt`, 1 `h3_res8`, `>=30m`) + `transit_duration_hrs`, `DATA-05`, `gold_analytic_events` (`corridor_summary`) | Foundry Transform test run matching `ais_priority_slice_expected.json` + `corridor_summary` envelope parity | Risk: partition explosion on >100GB AIS; **Stop** if `h3` unavailable or key mismatch on `IMO` |
| **`WU-03`** Builder: Phase 1 Lean Core Spine (`VIS-SHELL`, `VIS-01`, `VIS-02`) | `WU-01`, `WU-02` | `docs/VISUAL_SPEC.md`, `app.html`, `static/css/cockpit.css`, `static/js/data_client.js`, `static/js/analytic_registry.js`, `static/js/views/*`, `static/js/plugins/corridor_summary_plugin.js` | `unresolved` (Workshop Custom Widget / OSDK React repo) | Left Medallion sidebar, 4 pure Silver KPI cards, sticky telemetry headers, 4-state UI, `AnalyticModule` 3-slot plugin contract, Zero-UI map config | React preview screenshot + unit tests rendering `VOY-01`, Fleet drill-down, `corridor_summary` plugin, error/empty/denied states | Risk: CDN blockage in Foundry; must bundle assets locally via npm; **Stop** if tile endpoint unresolved |

### Phase 2 — Pluggable Gold Analytics (Via `IMaritimeAnalyticEvent` + `AnalyticModule`)

| Work Unit | Depends On | Source Read Paths | Proposed Write Scope | Preserved Contracts | Acceptance Evidence | Risks & Stop Conditions |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`WU-04`** Builder: Deception Anomalies & Safety Score Plugins (`DATA-06`, `VIS-03`) | `WU-02`, `WU-03` | `duckdb_engine.py` (anomalies + safety score), `viewer.html` (lines 705–817), `ais_deceptive_edge_cases_*` | `unresolved` (Transforms + `AnalyticModule` plugins + `AcknowledgeAnomaly` Action) | `DATA-06` 6 anomaly types + severity rules, `IMaritimeAnalyticEvent` envelope, governed Action hook | Fixture pass on `ais_deceptive_edge_cases_expected.json` + Anomaly Monitor / Inspector plugin verification | Risk: SME disagreement on single vs multi-label anomaly cascade; **Stop** to confirm rule precedence |
| **`WU-05`** Builder: 3rd-Order Markov Cone & Corridor JSD Plugins (`DATA-04`) | `WU-02`, `WU-03` | `duckdb_engine.py` (Markov + JSD), `viewer.html`, `docs/DATA_CONCEPTS.md` | `unresolved` (Transforms + Foundry Function `predictNextH3Cells` + `AnalyticModule` plugin) | `DATA-04` Top-3 (`#ef4444`/`#f97316`/`#eab308` + `%`), true corridor JSD replacing ROT heuristic | Parity on `ais_priority_slice` Markov states (`>=10` states, Top-3 in `(0,100]`) + `VIS-01` mapLayer & inspectorCard slots | Risk: full transition table download; **Stop** if Function latency exceeds interactive threshold |
| **`WU-06`** Builder/Auditor: `spatA` H3/DBSCAN Hotspots (`VIS-04`) & Ports (`VIS-05`) | `WU-01`, `WU-03` | `spatA/index.html`, `ports.html`, `docs/VISUAL_SPEC.md`, `DATA-08` | `unresolved` (`AnalyticModule` plugin + Foundry Functions/Port dataset) | Diurnal/DOW filters, H3 res slider (`6–10` / `3–9`), Haversine DBSCAN top-N hulls, authoritative Port geofences | Preview verification of clustering response within browser/Function query budget | Risk: client DBSCAN timeout on large ping sets; move DBSCAN to bounded Function/Transform if needed |

- **Rollback Boundary:** Each work unit lands in an isolated Foundry draft/branch without modifying live production datasets, Ontology Actions, or Workshop production pages until Auditor pass and human release approval.

### Suggested `/flow` Intake Request
```text
/flow Inspect the staged ZIP and read FLOW_HANDOFF.yaml and docs/AI_FDE_HANDOFF.md first.
Confirm the verified Foundry Ontology object types, the proposed IMaritimeAnalyticEvent interface,
backing AIS datasets, Python Transforms h3 support, and approved basemap tile endpoint
(resolving the questions in FLOW_HANDOFF.yaml).
Then propose a two-phase plan:
- Phase 1 (Architecture & Lean Core Spine: WU-01 -> WU-02 -> WU-03): DATA-01..03, DATA-05,
  and gold_analytic_events (corridor_summary) into VIS-SHELL / VIS-01 (4 pure Silver KPIs) / VIS-02.
- Phase 2 (Pluggable Gold Analytics: WU-04 -> WU-06): Anomalies + Action, Safety Score, Markov + JSD, and DBSCAN.
Compare implemented Silver IDLE/voyage outputs against handoff/fixtures/ais_priority_slice_expected.json,
flag any platform deviations for human review, and prepare release notes without deploying.
```
