# Data Concepts & Analytical Contracts

This specification defines stable local handoff concepts `DATA-01` through `DATA-08` plus the standardized **Gold Analytic Envelope (`gold_analytic_events` / `IMaritimeAnalyticEvent`)** for Foundry `/flow`. Column-level DuckDB schemas and state diagrams are defined in [`DATA_DICTIONARY.md`](file:///D:/Vibe/simsim/docs/DATA_DICTIONARY.md) and referenced rather than duplicated.

---

## Phase 1 vs Phase 2 Architectural Separation

The architecture cleanly separates the **Phase 1 Lean Silver Core** from **Phase 2 Pluggable Gold Analytics**:

- **Phase 1 — Lean Silver Core Spine:** Deterministic data ingestion, point-to-point kinematics, strict single-cell H3 IDLE segmentation, stop-to-stop voyages (`DATA-01`–`DATA-03` with 4 pure Silver KPIs: `Distance`, `Average Speed`, `Prior Dwell`, `Transit Duration`), current fleet state (`DATA-05` core fields), and port reference lookup (`DATA-08`), plus one reference Gold analytic plugin (`corridor_summary`) proving the standardized `gold_analytic_events` envelope end-to-end.
- **Phase 2 — Pluggable Gold Analytics:** Higher-order behavioral, probabilistic, and ML/clustering modules—**Safety Score** (`safety_index`), **3rd-Order Markov Trajectory Cone** (`DATA-04`), **Jensen-Shannon Divergence (JSD)** predictability, **Deceptive AIS Anomalies** (`DATA-06`), and **H3/DBSCAN Spatial Hotspots** (`VIS-04`)—deliver outputs through the standardized **Gold Analytic Envelope (`gold_analytic_events` / `IMaritimeAnalyticEvent`)** and register into the cockpit's 3-slot plugin system without modifying Silver Core tables, core `/api/core/*` endpoints, or core UI views.

---

## Summary Index

| Concept ID | Prototype Backing Table / File | Grain | Phase / Role in Handoff | Proposed Ontology Role |
| :--- | :--- | :--- | :--- | :--- |
| `DATA-01` | `bronze_telemetry`, `data/bronze/*_bronze.csv` | 1 deduplicated AIS ping per `(IMO, DateTime, round(LAT,5), round(LON,5))` | **Phase 1 Core** — Canonical 10-column validated input (**Priority**) | `proposed` Geotime Series (Track) / Backing Dataset attached to `Vessel` (NOT individual Objects) |
| `DATA-02` | `silver_kinematics`, `data/silver/*_silver.csv` | 1 chronological ping per vessel/feed with derived kinematics & IDLE flag | **Phase 1 Core** — Kinematics, H3 Res 8/7, strict IDLE state machine (**Priority**) | `proposed` Geotime Series (Track) / Enriched Backing Dataset attached to `Vessel` (NOT individual Objects) |
| `DATA-03` | `silver_voyages` / `gold_voyages`, `data/silver/silver_voyages.json` | 1 stop-to-stop voyage (`VOY-01..N`) per vessel | **Phase 1 Core** — Core voyage boundaries & 4 pure Silver KPIs (**Priority**) | `proposed` Object Type (`Voyage`, PK `global_voyage_id`) linked N:1 to `Vessel` & `Port` |
| `DATA-04` | `gold_markov_transitions`, `data/gold/markov_models/*.json` | 1 candidate next `h3_res8` per 3rd-order state (`c_t-2|c_t-1|c_t`, Rank 1–3) | **Phase 2 Gold Plugin** — Top-3 trajectory cone & predictability | `proposed` Derived Dataset + Foundry Function (`predictNextH3Cells`) |
| `DATA-05` | `gold_fleet_state`, `data/gold/fleet/fleet_current_state.json` | 1 latest position & motion snapshot per distinct `IMO` | **Phase 1 Core** — Fleet overview table & status counts | `proposed` Object Type (`Vessel`, PK `imo`) |
| `DATA-06` | `gold_anomalies`, `data/gold/anomalies/detected_anomalies.json` | 1 deduplicated alert per `(IMO, anomaly_type, h3_res8)` | **Phase 2 Gold Plugin** — Maritime deception & kinematic alert feed | `proposed` Object Type (`AnomalyAlert`, PK `anomaly_id`) linked N:1 to `Vessel` + Action (`AcknowledgeAnomaly`) |
| `DATA-07` | `gold_corridor_kpis`, `data/gold/voyages_summary.json` | 1 aggregated corridor `(origin_port, destination_port)` | **Phase 1 Reference Gold** — Route-level benchmark KPIs (surfaces via `corridor_summary` envelope) | `proposed` Derived Dataset / Aggregation View (`gold_corridor_kpis`) |
| `DATA-08` | `reference/wpi_nga_ports.csv`, `reference/commercial_ferry_routes.json`, `PORT_GEOFENCE_NAMES` | 1 port or benchmark corridor | **Phase 1 Core** — Port lookup & geofence classification | `proposed` Object Type (`Port`) with `geopoint`/`geoshape` geofence property |
| `GOLD-ENV` | `gold_analytic_events` (DuckDB) / `/api/gold/analytics/*` | 1 standardized analytic output row per `(analytic_type, entity_key)` | **Phase 1 Contract / Phase 2 Bus** — Generic envelope for pluggable Gold modules (reference: `corridor_summary`) | `proposed` Ontology Interface (`IMaritimeAnalyticEvent`) implemented by pluggable Gold Object Types / Derived Views |

> **Note (`proposed` Foundry Scope & Ceilings):** All Ontology Object Types, Link Types, Geotime Series attachments, Action Types, and platform query ceilings—including legacy Object Storage V1 (`OSv1` `fetchPage` 10,000-object cap), in-memory iterator/Function limits (`~100k` objects), aggregation bucket caps, and single-submission Action edit/parameter caps—are **`proposed`** design constraints and remain subject to Foundry Architect verification against the target enrollment.

---

## `DATA-01` — Canonical Bronze AIS Telemetry (`bronze_telemetry`)

- **Meaning & Grain:** One validated, deduplicated Class A AIS ping for a vessel at a UTC timestamp. Inputs arrive as raw 10-column CSV feeds (`data/raw/*.csv`). Prototype classification: synthetic/illustrative (`ais_new_camellia`, `busan`, etc.); intended Foundry source is the governed AIS telemetry dataset.
- **Keys & Relationships:**
  - Business deduplication key: `(IMO, DateTime, round(LAT, 5), round(LON, 5))` (keeps earliest row via `QUALIFY row_number() = 1`).
  - Canonical columns (all non-null after coalescing defaults in `duckdb_engine.py`):
    - `DateTime` (`TIMESTAMP` UTC ISO-8601 `YYYY-MM-DDTHH:MM:SSZ`), `LAT` (`DOUBLE` deg `[-90, 90]`), `LON` (`DOUBLE` deg `[-180, 180]`), `SOG` (`DOUBLE` kt `>= 0`), `COG` (`DOUBLE` deg `[0, 360)`), `Heading` (`DOUBLE` deg `[0, 360)`), `Name` (`VARCHAR`), `IMO` (`VARCHAR`), `Type` (`INTEGER` AIS code), `Status` (`INTEGER` nav status), plus audit columns `source_file` (`VARCHAR`), `ingested_at` (`TIMESTAMP`).
  - Example: `2026-11-10T00:00:00Z,35.115000,129.043000,0.0,140.0,140.0,HANDOFF FERRY 1,IMO9111112,60,5`.
- **Calculation & Freshness:**
  - Drops rows with invalid `DateTime`, out-of-range coordinates, or Null Island (`abs(lat) < 0.0001 AND abs(lon) < 0.0001`). Rounds `LAT`/`LON` to 6 decimals, `SOG`/`COG`/`Heading` to 1 decimal.
  - Refreshes per batch pipeline run (`execute_lakehouse_build()`). Duplicate burst packets and Null Island coordinates are excluded without failing the batch.
  - Fixture check (`ais_priority_slice`): `79` raw CSV rows -> `77` Bronze rows (1 duplicate + 1 Null Island removed).
- **Restrictions & Unresolved Decisions:** Confirm Foundry primary key / MMSI fallback policy, incremental vs full-refresh Bronze build, and late-arriving ping watermark.
- **Proposed Foundry Ontology, Pagination & Action Contract:** `proposed` Geotime Series (Track) / Backing Dataset attached to `Vessel` (explicitly **NOT** individual Ontology Objects per raw ping); consumed via bounded time-window fetch `getVesselTrack(imo, startUtc, endUtc, limit)` rather than unbounded `.all()` queries. Read-only (no Action writes).

---

## `DATA-02` — Silver Kinematics & Strict IDLE State Machine (`silver_kinematics`)

- **Meaning & Grain:** One chronologically ordered AIS ping per `(IMO, source_file)` partition enriched with point-to-point geodesic kinematics, Uber H3 Resolution 8/7 hex IDs, point safety score, and strict stationary `IDLE` classification.
- **Keys & Relationships:** Ordered on `(IMO, DateTime)` with indexes `idx_silver_imo_time`, `idx_silver_voyage_time`, `idx_silver_global_voyage_time`, `idx_silver_h3`. Foreign-key link to `DATA-03` via `global_voyage_id` (or `DWELL_<STEM>_XX` during port dwells).
- **Calculation & Freshness:**
  - `delta_dist_nm`: Haversine distance from previous ping ($R_{\text{Earth}} = 3440.065\text{ NM}$). `delta_time_s = max(1.0, t_i - t_{i-1})`.
  - `calc_sog_kts`: `0.0` if `delta_dist_nm < 0.002 AND SOG < 0.5`; else `min(500.0, delta_dist_nm / (delta_time_s / 3600.0))` (high 500 kt ceiling intentionally preserves impossible jumps for `DATA-06` spoofing/multiplex detection).
  - **Strict IDLE Rule (`segment_idle_and_voyages_for_series`)**:
    1. Low-speed candidate if `SOG < 2.0 kt` OR `calc_sog_kts < 2.0 kt`.
    2. Contiguous candidates remaining inside **1 single `h3_res8` cell** accumulate `idle_cell_duration_s = epoch_i - epoch_run_start`.
    3. An `IDLE` stop is confirmed ONLY if total contiguous duration in that cell reaches `>= 1800.0 s` (30 minutes). Once confirmed, every ping in that contiguous run receives `is_idle = TRUE` and `motion_state = 'IDLE'`; `formed_idx` marks the first ping with `idle_cell_duration_s >= 1800.0`.
    4. Consecutive confirmed IDLE blocks with zero underway pings (`SOG >= 2.0 AND calc_sog_kts >= 2.0`) between them are merged into one dwell stop.
  - Edge case (`ais_priority_slice`): A 15-minute (`900 s`) slowdown (`1.2 kt`) inside one H3 cell does NOT trigger `is_idle = TRUE` and does NOT split the voyage.
- **Restrictions & Unresolved Decisions:** Verify whether cross-file tracks for the same `IMO` should be unified by `(IMO)` globally in Foundry instead of `(IMO, source_file)`.
- **Proposed Foundry Ontology, Pagination & Action Contract:** `proposed` Geotime Series (Track) / Enriched Backing Dataset attached to `Vessel` (explicitly **NOT** individual Ontology Objects per ping; linked to `Voyage` via `global_voyage_id`); queried exclusively via bounded time-window slice `getVesselTrack(imo, startUtc, endUtc, limit)` respecting in-memory `~100k` / `OSv1` `10k` ceilings. Read-only (no Action writes).

---

## `DATA-03` — Silver Stop-to-Stop Voyages & 4 Pure Silver KPIs (`silver_voyages` / `gold_voyages`)

- **Meaning & Grain:** One stop-to-stop transit (`VOY-01..N`) per vessel between two consecutive confirmed IDLE stops (or open start/end transit), carrying the **4 Pure Silver Voyage KPIs** consumed by Phase 1 `VIS-01` (`/api/core/voyages`). `gold_voyages` is a zero-copy SQL view over `silver_voyages`.
- **Keys & Relationships:**
  - Primary key: `global_voyage_id` (`VOY_<STEM>_<NN>`). Indexed on `(imo, departure_utc)`.
  - **Phase 1 Core Fields (`/api/core/voyages`):** `voyage_id`, `global_voyage_id`, `vessel_name`, `imo`, `mmsi`, `vessel_type`, `origin_port`, `destination_port`, `origin_h3_res8`, `destination_h3_res8`, `departure_utc`, `arrival_utc`, `departure_str`, `arrival_str`, `distance_nm` (KPI 1, NM), `average_speed_kts` (KPI 2, kt), `max_speed_kts` (kt), `prior_dwell_time_hrs` (KPI 3, hours), `prior_dwell_formatted` (`Xh YYm`), `transit_duration_hrs` (KPI 4, hours), `transit_duration_formatted` (`Xh YYm`), `ping_count`, `status_badge` (`ARCHIVED`, `DWELL`, `LIVE`), `source_file`.
  - **Backwards-Compatible / Phase 2 Fields:** Legacy `silver_voyages` rows also retain `safety_index` (`[0, 100]`) and `safety_status` (`OPTIMAL SAFETY`, `MODERATE RISK`, `ELEVATED RISK`) for legacy `viewer.html` and `validate_handoff_fixtures.py` compatibility; in the Phase 1 Lean Silver Core (`app.html` and `/api/core/voyages`), Safety Score is intentionally excluded from the core spine and deferred to Phase 2 pluggable Gold analytics.
- **Calculation & Freshness:**
  - **Departure boundary (`departure_utc`)**: Latest ping (`end_idx`) of the departure confirmed IDLE stop right before transit begins.
  - **Arrival boundary (`arrival_utc`)**: First ping (`formed_idx`) where duration `< 2.0 kt` in the arrival single `h3_res8` cell reaches `>= 1800 s`.
  - **KPI 1 (`distance_nm`)**: Sum of `delta_dist_nm` over `v_pings[1:]` (excludes pre-departure delta).
  - **KPI 2 (`average_speed_kts`)**: Mean of `calc_sog_kts >= 2.0` across voyage pings (fallback `> 0.5`).
  - **KPI 3 (`prior_dwell_time_hrs` / `prior_dwell_formatted`)**: `(dep_stop.end_ep - dep_stop.start_ep) / 3600.0` formatted as `Xh YYm`.
  - **KPI 4 (`transit_duration_hrs` / `transit_duration_formatted`)**: Elapsed transit duration `(arrival_utc - departure_utc)` in hours, formatted as `Xh YYm` (alongside `ping_count` telemetry density).
  - Fixture check (`ais_priority_slice`): `departure_utc = 2026-11-10T00:45:00Z`, `arrival_utc = 2026-11-10T06:55:00Z` (not final dwell ping `07:25`), `prior_dwell_time_hrs = 0.75` (`0h 45m`), `transit_duration_hrs = 6.17` (`6h 10m`), `distance_nm = 113.0`, `average_speed_kts = 20.9`, `ping_count = 72`, `status_badge = DWELL`.
- **Restrictions & Unresolved Decisions:** Client-side CSV upload fallback in legacy `viewer.html` also segments IDLE/voyages in-browser; Foundry `/flow` must run segmentation server-side in a Transform/Function on full history and map Ontology links `Vessel -> Voyage -> Pings`.
- **Proposed Foundry Ontology, Pagination & Action Contract:** `proposed` Object Type (`Voyage`, PK `global_voyage_id`) linked N:1 to `Vessel` and N:1 to origin/destination `Port`; collections use cursor pagination `fetchPage(filter, orderBy, pageSize, nextPageToken)` (subject to `OSv1 10k` / in-memory `~100k` bounds) and server-side `aggregate()` for KPI totals/summaries. Read-only (no Action writes). Track endpoint `/api/core/voyages/{voyage_id}/track` returns ascending chronological `silver_kinematics` pings (`DateTime, LAT, LON, SOG, COG, Heading, Name, IMO, Type, Status, calc_sog_kts, calc_sog_mps, calc_cog_deg, calc_accel_kts_min, calc_rot_deg_min, delta_dist_nm, delta_time_s, motion_state, is_idle, idle_cell_duration_s, h3_res8, h3_res7, voyage_id, global_voyage_id, source_file`).

---

## `DATA-04` — Gold 3rd-Order H3 Markov Transitions & Predictability (`gold_markov_transitions`)

- **Meaning & Grain:** One ranked candidate next `h3_res8` hexagon given a 3-step collapsed H3 transition context `state_key = c_t-2|c_t-1|c_t` (using `"START"` padding for initial steps). Retained up to Top-3 ranks per state key.
- **Keys & Relationships:** Composite PK `(state_key, next_cell)`. Fields: `transition_count` (int), `probability` (ratio `(0, 1]` in DuckDB; percent `0-100` in API JSON), `rank` (`1..3`), `color` (`1: #ef4444`, `2: #f97316`, `3: #eab308`).
- **Calculation & Freshness:**
  - Sequences collapse consecutive duplicate H3 cells per voyage (`c != last_c`, min length 3). `probability = transition_count / sum(counts for state_key)`.
  - `jsd_metrics.json` exports `corridor_predictability_index` (mean Rank-1 probability across states; fallback `0.884` if empty) alongside `markov_states_evaluated` and `voyages_evaluated`.
  - Row-level JSD indicator in `viewer.html` telemetry table currently uses a prototype heuristic from ROT/speed and should be replaced in Foundry with true distributional JSD against historical corridor distributions.
- **Restrictions & Unresolved Decisions:** Decide whether Markov training runs batch-daily in Python Transforms and serves via Foundry Dataset/Ontology lookup or a Foundry Function.
- **Proposed Foundry Ontology, Pagination & Action Contract:** `proposed` Derived Dataset (`gold_markov_transitions`) + Foundry Function (`predictNextH3Cells(stateKey)`) returning bounded Top-3 ranked next-cell probabilities without downloading the full transition matrix to the browser. Read-only (no Action writes).

---

## `DATA-05` — Gold Fleet Current State (`gold_fleet_state`)

- **Meaning & Grain:** One latest known telemetry state per distinct `IMO` (`QUALIFY row_number() OVER (PARTITION BY IMO ORDER BY DateTime DESC) = 1`).
- **Keys & Relationships:** PK `imo`. Includes `vessel`, `mmsi`, `vessel_type`, `last_seen_utc`, `lat`, `lon`, `sog`, `cog`, `calc_speed_kts`, `calc_heading_deg`, `calc_accel_kts_min`, `h3_res8`, `motion_state`, `is_idle`, `status` (`Moored / Idle` if `is_idle` or `calc_speed_kts < 0.5`, else `Underway using engine`), `safety_index`, `voyage_id`, `source_file`.
- **Calculation & Freshness:** Materialized after every `enrich_silver_and_gold()` build; `/api/fleet/positions` supplements un-ingested `output/*.csv` only in local prototype mode.
- **Restrictions & Unresolved Decisions:** Map directly to the Foundry `Vessel` Ontology Object Type updated by streaming/batch AIS ingestion.
- **Proposed Foundry Ontology, Pagination & Action Contract:** `proposed` Object Type (`Vessel`, PK `imo`) carrying latest position/motion state properties; fleet tables use paginated `fetchPage(filter, orderBy, pageSize, nextPageToken)` and KPI tiles (`Vessels`, `Underway`, `Moored / Idle`, `H3 Cells Occupied`) use server-side `aggregate()` (subject to `OSv1 10k`, in-memory `~100k`, and aggregation bucket caps). Read-only (no Action writes).

---

## `DATA-06` — Gold Maritime Anomalies (`gold_anomalies`)

- **Meaning & Grain:** One deduplicated AIS compliance/kinematic anomaly alert per `(IMO, anomaly_type, h3_res8)`.
- **Keys & Relationships:** PK `anomaly_id` (`ANOM-001..N`). Fields: `imo`, `vessel_name`, `detected_utc`, `anomaly_type`, `severity` (`HIGH`/`MEDIUM`), `lat`, `lon`, `h3_res8`, `zone_name`, `detail`, `source_file`.
- **Calculation & Freshness (Evaluated in strict precedence order in `duckdb_engine.py` lines 1149–1177):**
  1. `IDENTITY_MULTIPLEXING` (`HIGH`): `IMO` has `>= 3` jumps with `calc_sog_kts >= 45.0` and `delta_dist_nm >= 3.0`.
  2. `GNSS_SPOOFING` (`HIGH`): Single coordinate jump `calc_sog_kts >= 38.0` and `delta_dist_nm >= 1.5`, OR heading-vs-track divergence `> 50 deg` while `calc_sog_kts >= 6.0` and `delta_dist_nm >= 0.1`.
  3. `DARK_AIS_GAP` (`HIGH` if `>= 600s`, else `MEDIUM`): `delta_time_s > 300.0` while `(calc_sog_kts >= 1.5 OR delta_dist_nm >= 0.5)`.
  4. `OFFSHORE_LOITERING` (`HIGH`): `is_idle = TRUE` (`idle_cell_duration_s in [1800, 2160)`) outside `PORT_GEOFENCE_NAMES`.
  5. `KINEMATIC_OUTLIER` (`MEDIUM`): `calc_sog_kts > 35.0` or `abs(calc_rot_deg_min) > 28.0`.
  6. `STATUS_MISMATCH` (`MEDIUM`): `is_idle = TRUE` (inside port geofence or not caught earlier) with broadcast `Status = 0` and `SOG >= 2.0`.
  - Fixture verification: `ais_priority_slice` triggers `DARK_AIS_GAP` (`HIGH`); `ais_deceptive_edge_cases` triggers `OFFSHORE_LOITERING`, `GNSS_SPOOFING`, `IDENTITY_MULTIPLEXING`, and `STATUS_MISMATCH`.
- **Restrictions & Unresolved Decisions:** Note the `elif` single-class-per-ping cascade means two simultaneous issues at the exact same ping/H3 cell emit only the highest-precedence rule; confirm with maritime SMEs whether multi-label alerts per ping are needed in Foundry.
- **Proposed Foundry Ontology, Pagination & Action Contract:** `proposed` Object Type (`AnomalyAlert`, PK `anomaly_id`) linked N:1 to `Vessel`, paginated via `fetchPage(filter, orderBy, pageSize, nextPageToken)` + `aggregate()` counts; includes Proposed Action Contract `AcknowledgeAnomaly(anomalyId, resolutionStatus, analystNote)` with precondition/parameter validations (valid `resolutionStatus` enum, non-empty `analystNote` when dismissing/escalating, user permission check, single-submission Action caps) and `refreshHostDataOnAction: true`.

---

## `DATA-07` — Gold Corridor KPIs (`gold_corridor_kpis`)

- **Meaning & Grain:** One summary row per distinct `(origin_port, destination_port)` corridor across `silver_voyages`.
- **Keys & Relationships:** Composite PK `(origin_port, destination_port)`. Fields: `voyage_count`, `unique_vessels`, `total_distance_nm`, `avg_distance_nm`, `avg_speed_kts`, `avg_prior_dwell_hrs`, `avg_safety_index`.
- **Calculation & Freshness:** Direct SQL `GROUP BY origin_port, destination_port` aggregation over `silver_voyages`.
- **Restrictions & Unresolved Decisions:** Confirm canonical corridor naming vs Foundry port Ontology links.
- **Proposed Foundry Ontology, Pagination & Action Contract:** `proposed` Derived Dataset / Aggregation View (`gold_corridor_kpis`) queried via bounded `fetchPage`/SQL slices and server-side `aggregate()` summaries (subject to aggregation bucket limits). Read-only (no Action writes).

---

## `DATA-08` — Reference Ports & Geofence Registry

- **Meaning & Grain:** World/Asian port directory (`reference/wpi_nga_ports.csv`, `static/js/asia_ports.js`, 768 curated Asian ports), Korea-Japan ferry corridors (`reference/commercial_ferry_routes.json`), and prototype port geofences (`PORT_GEOFENCE_NAMES` in `duckdb_engine.py`: Busan North Port, Busan Outer Anchorage, Hakata Port Fukuoka).
- **Keys & Relationships:** Port `UN/LOCODE` or `wpi_index`, `lat`, `lon`, `country`, `port_name`.
- **Calculation & Freshness:** Static reference lookup (`resolve_port_name(lat, lon)` uses rectangular bounding boxes in prototype).
- **Restrictions & Unresolved Decisions:** Replace rectangular `resolve_port_name` boxes with authoritative Foundry port polygon/H3 geofence datasets so global ports resolve cleanly outside Korea Strait.
- **Proposed Foundry Ontology, Pagination & Action Contract:** `proposed` Object Type (`Port`) with `geopoint`/`geoshape` geofence property (and optional `UN/LOCODE` / `wpi_index` PK), queried via paginated spatial/text `fetchPage(filter, orderBy, pageSize, nextPageToken)` rather than loading all ports unbounded. Read-only (no Action writes).

---

## Standardized Gold Analytic Envelope (`gold_analytic_events` / `IMaritimeAnalyticEvent`)

To decouple Phase 1 Silver Core infrastructure from Phase 2 Gold analytical modules (Safety Scoring, Markov Trajectory Cones, JSD Predictability, Deceptive AIS Anomalies, DBSCAN Spatial Hotspots), all pluggable Gold analytics publish into a single canonical envelope table and REST/Ontology contract.

- **Backing Table (`gold_analytic_events` in `duckdb_engine.py`):**
  - Composite Primary Key: `(analytic_type, entity_key)`
  - Canonical Schema:
    - `analytic_type` (`VARCHAR`): Discriminator identifying the Gold analytic plugin (e.g., `'corridor_summary'`; future Phase 2 modules: `'markov_prediction'`, `'anomaly_alert'`, `'safety_profile'`, `'dbscan_hotspot'`, `'jsd_divergence'`).
    - `entity_key` (`VARCHAR`): Stable domain entity or group identifier (e.g., `'Busan North Port (KR) -> Hakata Port, Fukuoka (JP)'`, IMO, or `global_voyage_id`).
    - `event_utc` (`TIMESTAMP`): UTC timestamp of the analytic observation or latest contributing voyage/ping.
    - `lat` (`DOUBLE`), `lon` (`DOUBLE`), `h3_res8` (`VARCHAR`): Representative spatial anchor (WGS-84 + Uber H3 Res 8) so any Gold module can project onto the cockpit map without bespoke coordinate schemas.
    - `severity` (`VARCHAR`): Standardized UI badge tier (`'INFO'`, `'MEDIUM'`, `'HIGH'`).
    - `label` (`VARCHAR`): Human-readable summary title for sidebar cards, map tooltips, and inspector panels.
    - `metric_value` (`DOUBLE`): Primary numeric scalar for sorting, ranking, and server-side `SUM` / `AVG` aggregations.
    - `payload_json` (`VARCHAR`): Module-specific JSON payload (parsed and returned as `payload` alongside `payload_json` in API responses).
- **Phase 1 Reference Analytic (`corridor_summary`):**
  - Populated inside `enrich_silver_and_gold()` from `gold_corridor_kpis` joined with representative origin `lat`, `lon`, and `h3_res8` from `silver_voyages`/`silver_kinematics`.
  - Envelope defaults: `severity = 'INFO'`, `metric_value = voyage_count`, `entity_key = "<origin_port> -> <destination_port>"`.
  - `payload_json` keys: `origin_port`, `destination_port`, `voyage_count`, `unique_vessels`, `total_distance_nm`, `avg_distance_nm`, `avg_speed_kts`, `avg_prior_dwell_hrs`, `avg_safety_index`.
- **Generic Gold Envelope API Contracts (`server.py`):**
  - `GET /api/gold/analytics` -> `[{ analytic_type, row_count, latest_utc }]` (discovery catalog driving dynamic UI module activation).
  - `GET /api/gold/analytics/{analytic_type}?entity_key=&limit=50&offset=0` -> `{ total, limit, offset, items: [{ analytic_type, entity_key, event_utc, lat, lon, h3_res8, severity, label, metric_value, payload_json, payload }] }`.
  - `GET /api/gold/analytics/{analytic_type}/aggregate?entity_key=` -> `{ analytic_type, total_rows, distinct_entities, sum_metric, avg_metric, latest_utc }`.
- **Proposed Foundry Ontology Contract (`IMaritimeAnalyticEvent`):**
  - `proposed` Foundry Ontology Interface **`IMaritimeAnalyticEvent`** exposing the 10 envelope properties above (`analyticType`, `entityKey`, `eventUtc`, `lat`, `lon`, `h3Res8`, `severity`, `label`, `metricValue`, `payloadJson`).
  - Each Phase 2 Gold Object Type (e.g., `CorridorSummary`, `AnomalyAlert`, `DbscanHotspot`) implements `IMaritimeAnalyticEvent`, allowing the Workshop shell (`VIS-SHELL`) and `DataClient` to discover, paginate (`fetchPage`), aggregate (`aggregate`), and map-render new analytics with zero core UI schema rewrites. Read-only in Phase 1; Phase 2 mutating workflows bind governed Ontology Actions via `executeAction(actionName, params)` (reserved hook).
