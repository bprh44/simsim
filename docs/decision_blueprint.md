# Decision Blueprint: Maritime Insurance AIS Analytics on a Medallion Lake

Each decision below reflects the **finalized design decisions** from our architecture review and maps each decision's **Status** (`Built in MVP` vs. `Parked / Post-MVP`), **Foundation**, **Data**, and **Technology** in `D:\Vibe\simsim`.

---

## 0. Settled Architecture & Grounding Rules

1. **Production Target & Local Dev Twin:** **Palantir Foundry** is the production target (extending `simsim` as Phase-2 Gold plugins on the `IMaritimeAnalyticEvent` envelope and 3-slot `AnalyticRegistry` contract). Locally, the pipeline runs on **DuckDB (`2.0.0`) + Parquet + `_transactions.json`** inside a pinned Python `3.12.10` environment ([.venv](file:///D:/Vibe/simsim/.venv)), mimicking Foundry Lightweight `@transform` / `@incremental` semantics ([foundry_shim.py](file:///D:/Vibe/simsim/pipelines/foundry_shim.py)) so transforms port to Foundry with import-level changes.
2. **Batch Ingestion Model:** Production receives hourly dumps of up to ~1M rows containing multiple pings per vessel. An external system drops files into immutable [data/raw/](file:///D:/Vibe/simsim/data/raw); [runner.py](file:///D:/Vibe/simsim/pipelines/runner.py) triggers incremental Bronze → Silver → Gold passes via folder polling (`watch`) or `run-once`, keyed by `(filename, sha256)` for idempotency.
3. **Incremental Processing & Late Data:** Silver and Gold process **only affected `vessel_id`s** per batch. Out-of-order late pings recompute only that vessel's history and log an audit record to `silver/late_corrections`.
4. **Canonical Vessel Identity (`silver/vessels` & `silver/identity_links`):**
   - `vessel_id` is the deterministic hash of `unique(Name, IMO, MMSI)`.
   - Missing `MMSI` and `Draft` remain `NULL` (never fabricated). If an `MMSI` is observed later for an existing `(Name, IMO)`, a **new `vessel_id`** is created automatically.
   - `silver/identity_links` links all `vessel_id`s sharing an `IMO` so hull-level rollups aggregate by `IMO` while identity churn remains queryable.
   - `imo_checksum_valid` is computed and stored without rejecting rows.
   - **`Flag` is ignored** as an analytic indicator.
5. **Geodesic Port Matching & Unmatched Berths (`silver/ports`):**
   - A port call is defined solely by confirmed `IDLE` (`< 2.0 kt` inside 1 H3 res-8 cell for `>= 1800 s`), never by self-reported `Status = 5` (`status_observed` is stored as metadata only).
   - True Haversine geodesic distance matches stops against [wpi_nga_ports.csv](file:///D:/Vibe/simsim/reference/wpi_nga_ports.csv) using data-driven radii in [policy_thresholds.json](file:///D:/Vibe/simsim/reference/policy_thresholds.json) (`policy_version: "v1"`): `Large: 5.0 NM`, `Medium: 3.0 NM`, `Small: 1.5 NM`, `Very Small: 1.0 NM`, `Default: 1.5 NM` (nearest-port tie-breaker).
   - Unmatched berths (such as Jeju and Hitakatsu in the sample) receive a deterministic synthetic key `UNRESOLVED_<h3_res7>` (`port_match_status = 'UNRESOLVED_WPI'`, `wpi_port_number = NULL`) in `silver/ports` so downstream joins remain consistent until mapped later.
6. **180-Day Lookback Anchored to High-Water Mark:** Gold rolling metrics use a **180-day (`*_180d`)** window anchored to `as_of_utc = max(DateTime)` in `silver/kinematics`, keeping historical and future-dated batches deterministic.
7. **No Fabricated Weights (`point_safety_score` Demoted):** The legacy `point_safety_score` in [duckdb_engine.py](file:///D:/Vibe/simsim/duckdb_engine.py) is relabeled as a demo heuristic only and is excluded from the new Silver/Gold tables and from underwriting decisions.

### Route Studio Canonical Ping Primary Key (`ping_id`, Option B SHA-1)
All three synthetic generators — Python Route Studio SDK ([route_studio/engine.py](file:///D:/Vibe/simsim/route_studio/engine.py)), Browser JS ([simulator_engine_client.js](file:///D:/Vibe/simsim/route_studio/web/static/js/simulator_engine_client.js)), and FastAPI backend ([simulator_engine.py](file:///D:/Vibe/simsim/simulator_engine.py)) — share a deterministic **Mulberry32 PRNG** and emit an identical 40-character lowercase **SHA-1 hex primary key** (`ping_id`, column 11) for any matching ping row:

- **Algorithm:** `lower(sha1(utf8(canonical_string)))` — raw 40-character lowercase hex digest (zero namespace bytes, zero UUID bit-masking, 1-line `sha1(...)` in DuckDB and Foundry SparkSQL).
- **Canonical Row String (12 pipe-delimited normalized fields, UTF-8):**
  ```text
  IMO|MMSI|Name|DateTime_UTC|LAT|LON|SOG|COG|Heading|Type|Status|Draft
  ```
- **Cross-Engine Normalization Rules:**
  - `IMO` and `Name`: `UPPER(TRIM(...))` (or `<NULL>`).
  - `MMSI` and `Draft`: `TRIM(...)` / `%.2f` (or `<NULL>` when absent, keeping 10-column and 13-column feeds forward-compatible).
  - `DateTime_UTC`: UTC ISO-8601 seconds `YYYY-MM-DDTHH:MM:SSZ` (no fractional seconds).
  - `LAT` / `LON`: `%.6f` (`LON` wrapped into `[-180, 180]`, preserving `+180` for positive inputs), `-0.000000` clamped to `0.000000`.
  - `SOG`: `%.1f`, `-0.0` clamped to `0.0`.
  - `COG`: wrapped into `[0.0, 360.0)` (rounded `360.0` -> `0.0`), `%.1f`, `-0.0` clamped to `0.0`.
  - `Heading`: half-up rounded integer wrapped into `[0, 359]` (or `<NULL>`).
  - `Type`, `Status`: base-10 integer string (or `<NULL>`).
- **Seeded Trajectory Parity:** Python and JS both use 32-bit FNV-1a / integer seed hashing + Mulberry32 PRNG (`floor(x + 0.5)` rounding and raw unwrapped longitude during interpolation) so the same test parameters and seed produce the exact same track, timestamps, CSV, and `ping_id`s across every engine.
- **Sample Dataset Backfill:** All 62 daily CSVs in [route_studio/sample/](file:///D:/Vibe/simsim/route_studio/sample) (`busan_ferry_fleet_20261201.csv`–`busan_ferry_fleet_20270131.csv`, `225,316` rows) are backfilled in-place with column 11 `ping_id` via `route_studio.engine.compute_ping_id`, preserving all 10 existing column values verbatim.

---

## Medallion Layers (Implemented MVP)

```mermaid
flowchart LR
  subgraph Raw["External Drop Zone (Immutable)"]
    R1["data/raw/*.csv or *.parquet"]
  end
  subgraph Bronze["Bronze: Validated, Deduped Parquet"]
    B1["bronze/ais_pings + _ingested_files.json"]
    B2["bronze/quarantine"]
    B3["bronze/wpi_ports"]
  end
  subgraph Silver["Silver: Incremental Per-Vessel Parquet"]
    S1["silver/vessels & silver/identity_links"]
    S2["silver/kinematics & silver/late_corrections"]
    S3["silver/ports & silver/port_calls"]
    S4["silver/voyages"]
  end
  subgraph Gold["Gold: 180-Day Serving Parquet"]
    G1["gold/port_analytics"]
    G2["gold/fleet_state"]
    G3["gold/analytic_events (IMaritimeAnalyticEvent)"]
  end
  R1 --> B1
  R1 --> B2
  B1 --> S1
  B1 --> S2
  B3 --> S3
  S2 --> S3
  S2 --> S4
  S2 --> G2
  S3 --> G1
  S4 --> G3
  G1 --> G3
```

| Layer | Implemented Datasets (`data/lake/`) | Rules |
|---|---|---|
| **Bronze** | `bronze/ais_pings`, `bronze/quarantine`, `bronze/wpi_ports` | Deduplicates on `(IMO, COALESCE(MMSI,'<NULL>'), Name, DateTime, round(LAT,5), round(LON,5))`; quarantines invalid dates, out-of-bounds/Null-Island coordinates, negative `SOG`, and missing identity; ignores `Flag`; keeps `MMSI`/`Draft` as `NULL`. |
| **Silver** | `silver/vessels`, `silver/identity_links`, `silver/kinematics`, `silver/late_corrections`, `silver/ports`, `silver/port_calls`, `silver/voyages` | Per-`vessel_id` incremental updates; H3 Res 8/7 + geodesic kinematics + strict IDLE (`< 2.0 kt`, `>= 30 min`); geodesic WPI matching + synthetic `UNRESOLVED_<h3_res7>` ports; stop-to-stop voyages. |
| **Gold** | `gold/port_analytics`, `gold/fleet_state`, `gold/analytic_events` | Lean 180-day `port_analytics` anchored to `as_of_utc`; latest state per `vessel_id`; `IMaritimeAnalyticEvent` envelope (`port_analytics` + `corridor_summary`) served via existing endpoints ([serving_views.py](file:///D:/Vibe/simsim/pipelines/serving_views.py)). |

---

## Decision-by-Decision Breakdown

### Decision 1: Lean Port Analytics (`port_analytics`) — **Built in MVP**
| | |
|---|---|
| **Foundation** | Summarise 180-day port exposure and WPI port characteristics per `port_id` (both `MATCHED_WPI` and synthetic `UNRESOLVED_<h3_res7>`), counting distinct hulls by `IMO` alongside distinct `vessel_id`s so MMSI changes do not double-count a hull. |
| **Data** | `silver/port_calls` joined to `silver/ports` (`wpi_nga_ports.csv` attributes + policy `radius_nm`); `Status` stored as metadata only. |
| **Technology** | **Gold:** `gold/port_analytics` and `gold/analytic_events` (`analytic_type = 'port_analytics'`) computed in [gold_transforms.py](file:///D:/Vibe/simsim/pipelines/gold_transforms.py) and queried through [duckdb_engine.py](file:///D:/Vibe/simsim/duckdb_engine.py) (`/api/gold/analytics/port_analytics`). |
| **Verified Output** | On the 62-day Busan sample (`225,316` pings, `as_of_utc = 2027-01-31T23:58:51Z`): `10` active ports (`WPI_60390` Busan: `241` calls, `6` IMOs; `WPI_61700` Shimonoseki: `63`, `2` IMOs; `WPI_62430` Hakata: `63`, `1` IMO; `WPI_61550` Osaka: `24`, `1` IMO; `WPI_62440` Izuhara: `18`, `1` IMO; plus `5` `UNRESOLVED_*` cells including Hitakatsu `44` and Jeju `27`). |

### Decision 2: Historical Vessel Tracks, Voyages & Identity Resolution — **Built in MVP**
| | |
|---|---|
| **Foundation** | Reconstruct stop-to-stop vessel voyages (`VOY-01..N`) and chronological point kinematics per `vessel_id = unique(Name, IMO, MMSI)`, while preserving hull-level continuity across `IMO` via `silver/identity_links` and repairing late-arriving pings per vessel. |
| **Data** | Bronze AIS pings (`10`-column or `13+`-column with nullable `MMSI` and `Draft`). |
| **Technology** | **Silver:** `silver/vessels`, `silver/identity_links`, `silver/kinematics`, `silver/late_corrections`, `silver/voyages` in [silver_transforms.py](file:///D:/Vibe/simsim/pipelines/silver_transforms.py); **Gold:** `gold/fleet_state` and `corridor_summary` in `gold/analytic_events`, served via `/api/core/voyages*` and `/api/core/fleet*`. |
| **Verified Output** | On the 62-day sample: `6` `vessel_id`s (`mmsi=None`, `imo_checksum_valid=True`), `483` port calls, `480` voyages (`71,733.7` NM total). Unit tests confirmed late-arrival repair parity and new `vessel_id` creation on MMSI emergence. |

### Decision 3: Aggregate Limit at a Location (Simultaneous-Hull Accumulation) — **Parked / Post-MVP**
| | |
|---|---|
| **Foundation** | Measure concurrent insured hulls (`COUNT(DISTINCT imo)`) alongside at a port on a fixed time grid (e.g., 10-minute bins) to size per-location accumulation limits and peak loss scenarios. *(Moved out of MVP per Q23/Q31.)* |
| **Data Needed** | Already has `silver/port_calls` (`arrival_utc`, `departure_utc`, `imo`, `port_id`); needs hull sums insured and optional terminal polygons for severity weighting. |
| **Technology** | Add a Gold transform (`gold/port_accumulation`) over `silver/port_calls` and publish into `gold/analytic_events`. |

### Decision 4: Insurability Triage (`RED` / `AMBER` / `GREEN`) & Anomaly Rules — **Parked / Post-MVP**
| | |
|---|---|
| **Foundation** | Gate 1 of the manual: multi-signal dark-fleet/deception escalation (`RED` / `AMBER` / `GREEN`) backed by versioned thresholds in `policy_thresholds.json` and exact audit bounds. Must store uncomputable features as `NULL` with reason codes (never `0`). Note: `Flag` is excluded as an indicator. |
| **Data Needed** | Production batches with `Draft` and `MMSI` for STS/draft-change detection, STS/JWC geofence polygons, peer-coverage density for gap validation, and `jurisdiction_risk_tier`. *(Legacy `gold_anomalies` in `duckdb_engine.py` remains untouched for existing handoff fixtures.)* |
| **Technology** | Add Silver event tables (`gap_events`, `jump_events`, `sts_events`) with `180d` Gold rollups (`*_180d`), a `gate1_triage` Gold table, and an `underwriting_triage` Gold plugin. |

### Decision 5: Pricing & Rating (`Gate 2` Pure Premium / Peer Scoring) — **Parked / Post-MVP**
| | |
|---|---|
| **Foundation** | **Case A** (with claims): Poisson frequency GLM + Gamma severity GLM, pure premium = frequency × severity, Bühlmann–Straub credibility, risk deciles. **Case B** (no claims): peer-group percentiles with underwriting-owned policy weights shown beside raw features. |
| **Data Needed** | Historical claims by policy year, hull values/sums insured, vessel age/class, and a larger peer fleet (6 vessels is too small). |
| **Technology** | Gold as-of feature joins by policy year, Python/Foundry model training, model registry, SHAP/permutation explainability. |

### Decision 6: Warranties, Trading Conditions & Own-Fleet Collision — **Parked / Post-MVP**
| | |
|---|---|
| **Foundation** | Near-port speed warranties, night-navigation share, high-speed-craft conditions, JWC trading warranties, and pairwise close-quarters encounter classification (head-on/crossing/overtaking + common ownership). |
| **Data Needed** | Native-cadence or multi-ping batches (already supported), JWC polygons, sunrise/local-time tables, ownership/management graph. |
| **Technology** | Zone-tagged Silver pings + spatial-indexed (H3) pairwise encounter Gold plugin. |

### Decision 7: Audit Ledger & Claims Evidence Replay — **Partially Built (Foundation in MVP)**
| | |
|---|---|
| **Foundation** | Every Gold metric must trace back to Silver events, `policy_version`, source batch IDs, and raw Bronze pings. |
| **Status** | **In MVP:** Immutable `data/raw/`, Bronze `batch_id`/`source_file` + `bronze/quarantine`, append-only `_transactions.json` manifests, `silver/late_corrections`, `policy_version` on Silver/Gold tables, and `/api/core/voyages/{id}/track`. **Post-MVP:** Dedicated `audit_ledger` table and Audit Evidence Drawer UI for anomaly flags. |

### Decision 8: Model Promotion & Validation (`Stage 4`) — **Parked / Post-MVP**
| | |
|---|---|
| **Foundation** | Policy-year holdout splits, GLM deviance/Pearson checks, balance property, decile double-lift charts, ordered Lorenz & Gini (`0.3+`), plus Bronze snapshot + code-version reproducibility. |
| **Data Needed** | Labelled historical claims by policy year. |

### Decision 9: Pre-Bind Statutory Gate (Non-AIS Data) — **Parked / Post-MVP**
| | |
|---|---|
| **Foundation** | Hard underwriting gate: IACS class standing, ISM Code (`SMC`/`DOC`), PSC records, UBO/sanctions screening (OFAC/EU), and 5-year net loss record. Failures void cover *ab initio* and cannot be overridden by AIS. |
| **Data Needed** | All non-AIS registry/compliance feeds. |
| **Technology** | Bronze/Silver normalised compliance feeds + Gold `prebind_checklist` state machine (`missing == blocked`). |

### Decision 10: Government Maritime Domain Awareness (MDA) Pivot — **Out of Scope for Insurance MVP**
| | |
|---|---|
| **Foundation** | Real-time multi-sensor C2 track fusion keeping non-cooperative detections (SAR, RF, coastal radar) separate from AIS, using EKF/JPDA tracking and OTH-Gold/Link-16/CoT serialization. |
| **Data & Tech** | Requires a separate streaming layer and classified/unclassified data separation; out of scope for the batch insurance lakehouse. |

---

## Implemented MVP vs. Phase 2 Readiness

| Built & Verified Today (`D:\Vibe\simsim`) | Ready When You Start Phase 2 |
|---|---|
| `pipelines/foundry_shim.py` (`@transform`, `@incremental`, Parquet + `_transactions.json`) | Add `silver/gap_events`, `silver/jump_events`, `silver/sts_events` (`180d` window) |
| `pipelines/bronze_transforms.py` (`ais_pings`, `quarantine`, `wpi_ports`) | Add port supplement table (Jeju, Hitakatsu) & `jurisdiction_risk_tier` |
| `pipelines/silver_transforms.py` (`vessels`, `identity_links`, `kinematics`, `late_corrections`, `ports`, `port_calls`, `voyages`) | Add `gold/port_accumulation` (simultaneous hulls at berth) |
| `pipelines/gold_transforms.py` (`port_analytics`, `fleet_state`, `analytic_events`) | Add `gate1_triage` (`RED`/`AMBER`/`GREEN`) & dashboard Gold plugins in `app.html` |
| `pipelines/runner.py` (`run-once`, `watch`) & `pipelines/serving_views.py` | Rebuild Foundry handoff ZIP (`scripts/package_handoff.py`) when ready to upload |

> **Foundry Visual & UX Handoff Archive:** [handoff.zip](file:///D:/Vibe/simsim/handoff.zip) bundles the scrubbed visual reference package for Foundry to mimic (`VISUAL_HANDOFF_INDEX.md`, `docs/VISUAL_SPEC.md`, Stitch design tokens/mockups, `VIS-01`–`VIS-06` screenshots, live SPA shell/views/plugins, sanitized `map_config.js`, and UI fixture payloads).
>
> **Offline Global Vector Layers (Strict-CSP Foundry Widgets):** [vector_globe/](file:///D:/Vibe/simsim/vector_globe) stores open-licensed global maritime vector sources (`natural_earth_10m/`, `gshhg_highres/`, `shipping_lanes/`), a pure-Python CLI clipper/simplifier ([build_foundry_ts.py](file:///D:/Vibe/simsim/vector_globe/build_foundry_ts.py)), the curated island-preserving Foundry TypeScript bundles (`foundry_ts/eastAsiaGeography.ts` & `gshhs_f_L1_east_asia.geojson` covering **Northern Japan → Australia** `46°S–50°N, 95°E–158°E` with islands preserved, `foundry_ts/globalGeography.ts` fast NE 1:10m + minor islands, and `foundry_ts/globalBathymetry.ts` 200 m / 1,000 m / 2,000 m depth tiers), and a filtered 60 FPS pre-projected Mercator offline viewer ([viewer.html](file:///D:/Vibe/simsim/vector_globe/viewer.html) + [serve_viewer.py](file:///D:/Vibe/simsim/vector_globe/serve_viewer.py)) with high-contrast Lat/Lon degree edge pills and Swipe A/B comparison. Raw-GeoJSON text PDFs for Foundry upload live in [reference/vector_layers/](file:///D:/Vibe/simsim/reference/vector_layers) (5 pure-text WGS-84 `[lon, lat]` GeoJSON `FeatureCollection` PDFs — zero images/headers/footers so text extraction parses straight back into valid JSON).
>
> **Selected Voyage History UI (Layout C):** [layout c.md](file:///D:/Vibe/simsim/docs/layout%20c.md) summarizes the concise Palantir Foundry Ontology tables, links, and Workshop variable wiring for **Layout C (Master-Detail Audit Ledger)** — native Workshop for Red/Blue/Green/Orange plus 1 standalone Purple custom React widget.
