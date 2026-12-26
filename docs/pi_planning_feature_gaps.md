# PI Planning Backlog: Maritime Radar & Foundry Port (Expandable Epics → Features → Stories)

**Reference Benchmarks:**
- **FlightRadar24:** `https://www.flightradar24.com/36.53,127.28/8` (live directional radar, playback timeline, aircraft inspection drawer, search/filter bar, multi-layer map controls)
- **MarineTraffic:** `https://www.marinetraffic.com/en/ais/home/centerx:129.8/centery:35.2/zoom:8` (live AIS vessel tracks, port exposure/arrivals, density & weather overlays, vessel particulars, small ports/anchorages)

**Implemented Standalone Baseline (`D:\Vibe\simsim\apps\01..08\`):**
- 8 completely independent zero-CDN standalone tab apps sharing only pure dataset slices (`apps/_shared_data/*.data.js`)
- Live Fleet Radar (24h / 289 frames), 3-Tier H3 Res-6 Gap Cone (`k ≤ 2`, 1h track memory), Voyage History (scoped GSHHG vectors), Corridor Summary (21 real lanes), Port Analytics 180d (10 active ports incl. Jeju coastline fix), `spatA` Density & DBSCAN (62d cube, 225,316 pings), Anomalies & Lake Health (11 62d + 86 legacy alerts + JSD `0.906`), and Ports & Anchorages (3,804 NGA WPI + **1,665 open-data OSM/OpenSeaMap East Asia small ports, ferry terminals, marinas & anchorages**, including 48 around Incheon / Gyeongin `37.55°N, 126.78°E`)

**Backlog Rollup:** **4 Epics · 13 Features (`PI-01`–`PI-13`) · 41 Stories/Issues (`MAR-101`–`MAR-412`) · 180 Story Points**

---

<details open>
<summary><strong>Epic 1 — Live Streaming &amp; Global Scale</strong> (3 Features · 10 Stories · 49 pts · P0/P1)</summary>

<details>
<summary><strong>PI-01 [P0] Live WebSocket / Sat-AIS Ingest</strong> — 4 Stories · 21 pts</summary>

*Gap:* Current radar replays a stored 24h `silver/kinematics` window rather than live vessel pings.

| Story ID | Title | Track | Pts | Pri | Acceptance Criteria | Dependency |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `MAR-101` | Finalize Sat-AIS / Terrestrial AIS provider SLA & schema mapping | Data Eng | 3 | P0 | Signed contract, rate-limit budget, and raw-to-13-column field map approved. | Procurement |
| `MAR-102` | Build Foundry Streaming Kafka / Webhook ingress → Bronze `ais_pings_stream` | Foundry | 8 | P0 | Sustained ≥5k msg/s ingest with SHA-1 `ping_id` dedupe and quarantine DLQ. | `MAR-101` |
| `MAR-103` | Incremental streaming Silver kinematics transform (per-vessel state) | Data Eng | 5 | P0 | Computes `calc_sog_kts`, `calc_cog_deg`, `delta_time_s`, and `h3_res8` with p95 lag <10s. | `MAR-102` |
| `MAR-104` | Push live vessel deltas to `01_live_fleet_radar` via WebSocket / OSDK subscription | Frontend | 5 | P0 | Map markers update without full reload, preserve active selection/filters, and show live-lag badge. | `MAR-103` |
</details>

<details>
<summary><strong>PI-02 [P0] MVT / WebGL Basemap &amp; 10k+ Vessel Clustering</strong> — 3 Stories · 16 pts</summary>

*Gap:* Inline GSHHG Canvas works cleanly regionally (`<1,000` vessels); global high-density traffic needs GPU tiles & clustering.

| Story ID | Title | Track | Pts | Pri | Acceptance Criteria | Dependency |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `MAR-105` | Stand up CSP-approved internal PMTiles / vector tile server (`MapConfig`) | Platform | 5 | P0 | Zero external key UI exposure; tiles pass Foundry strict CSP and load offline/on-prem. | Infra Allowlist |
| `MAR-106` | Migrate map stage from Canvas 2D to WebGL (`MapLibre` / `Deck.gl`) preserving Dual themes | Frontend | 8 | P0 | Maintains 60 FPS with 10,000 moving chevrons in both Dark ECDIS and Daylight Chart themes. | `MAR-105` |
| `MAR-107` | Add zoom-adaptive H3 vessel clustering & count badges below zoom level 8 | Frontend | 3 | P1 | Clusters expand smoothly on click/zoom; zero marker overlap in Busan/Singapore straits. | `MAR-106` |
</details>

<details>
<summary><strong>PI-03 [P1] Global AOI-Paginated H3 Markov Serving</strong> — 3 Stories · 12 pts</summary>

*Gap:* Embedded `imo_tbl`/`type_tbl` cover Korea Strait & Seto Inland Sea (`7,102` Res-8 cells).

| Story ID | Title | Track | Pts | Pri | Acceptance Criteria | Dependency |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `MAR-108` | Partition Gold Markov transition tables by H3 Res-3 parent cell | Data Eng | 5 | P1 | Each partition holds <20 MB Parquet with versioned retraining timestamp metadata. | `MAR-103` |
| `MAR-109` | Expose Foundry Python Function `predict_gap_cone_aoi(bbox, state)` | Foundry | 5 | P1 | Returns 15–180m L1/L2/L3 probabilities in <200ms p95 matching JS parity within 0.1%. | `MAR-108` |
| `MAR-110` | Wire viewport-bbox lazy loading + LRU cache into `02_gap_cone` | Frontend | 2 | P1 | Swaps cleanly when panning outside Korea Strait with loading skeleton & stale-cache fallback. | `MAR-109` |
</details>

</details>

---

<details>
<summary><strong>Epic 2 — Rich Vessel Registry &amp; AIS Static Voyages</strong> (3 Features · 9 Stories · 36 pts · P1/P2)</summary>

<details>
<summary><strong>PI-04 [P2] Vessel Photos, Specs &amp; Ownership Enrichment</strong> — 3 Stories · 11 pts</summary>

*Gap:* Inspector shows AIS-derived identity only without GT/DWT/LOA/beam/owner/class.

| Story ID | Title | Track | Pts | Pri | Acceptance Criteria | Dependency |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `MAR-201` | Ingest licensed vessel registry (IHS / S&P / Equasis) keyed by `IMO` | Data Eng | 5 | P2 | Populates GT, DWT, LOA, beam, flag, build year, owner, manager, and IACS class. | Registry License |
| `MAR-202` | Build Ontology link `Vessel` ↔ `Company/Owner` with provenance badges | Foundry | 3 | P2 | Displays source timestamp & handles missing registry fields as `NULL` (never fabricated). | `MAR-201` |
| `MAR-203` | Add curated Vessel Particulars & photo panel inside `01_live_fleet_radar` drawer | Frontend | 3 | P2 | Shows specs cleanly with graceful placeholder silhouette when no licensed photo exists. | `MAR-202` |
</details>

<details>
<summary><strong>PI-05 [P1] AIS Type-5 Static Fields (Dest / ETA / Draft / MMSI)</strong> — 3 Stories · 13 pts</summary>

*Gap:* Current 10-column sample lacks `MMSI`, `Draft`, reported `Destination`, and reported `ETA`.

| Story ID | Title | Track | Pts | Pri | Acceptance Criteria | Dependency |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `MAR-204` | Extend Bronze parser for 13+ col feeds & AIS Type-5 static voyage messages | Data Eng | 5 | P1 | Parses nullable `MMSI`, `Draft`, `ReportedDest`, `ReportedETA` without rejecting legacy 10-col CSVs. | `MAR-102` |
| `MAR-205` | Store self-reported static fields separately from calculated kinematic truth | Data Eng | 5 | P1 | Zero overwrite of `calc_sog`/`calc_cog` or idle-derived port calls; flags discrepancies clearly. | `MAR-204` |
| `MAR-206` | Surface Draft, Reported Dest & ETA alongside calculated ETA in Radar & Voyage drawers | Frontend | 3 | P1 | Clearly labels `"Self-Reported (AIS Type 5)"` vs `"Calculated"` to prevent analyst confusion. | `MAR-205` |
</details>

<details>
<summary><strong>PI-06 [P2] Full-Voyage ETA &amp; Anchorage Queue Forecast</strong> — 3 Stories · 12 pts</summary>

*Gap:* 3-Tier Gap Cone predicts 15–180m silence windows; no end-to-end berth ETA or anchorage queue forecast.

| Story ID | Title | Track | Pts | Pri | Acceptance Criteria | Dependency |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `MAR-207` | Build corridor transit-duration percentile model (P10/P50/P90) from `silver/voyages` | ML / Data | 5 | P2 | Outputs remaining-time bands conditioned on vessel type, origin/dest, and current speed. | `silver/voyages` |
| `MAR-208` | Compute rolling anchorage queue depth & waiting-time percentiles per port | Data Eng | 4 | P2 | Joins vessel dwell in anchorage polygons (`PI-11`) with berth departure throughput. | `MAR-405` |
| `MAR-209` | Render ETA band & expected anchorage wait on `01_live_fleet_radar` and `05_port_analytics` | Frontend | 3 | P2 | Displays honest P50/P90 window and `"Insufficient history"` when <5 completed legs exist. | `MAR-207` |
</details>

</details>

---

<details>
<summary><strong>Epic 3 — Parked Insurance &amp; Risk Analytics</strong> (3 Features · 10 Stories · 47 pts · P1/P2)</summary>

<details>
<summary><strong>PI-07 [P1] Simultaneous-Hull Port Accumulation (`Decision 3`)</strong> — 3 Stories · 13 pts</summary>

*Gap:* `gold/port_analytics` reports 180d totals, not peak concurrent insured hulls alongside.

| Story ID | Title | Track | Pts | Pri | Acceptance Criteria | Dependency |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `MAR-301` | Ingest insured Hull Sum Insured / Policy Limit schedule keyed by `IMO` | Data Eng | 3 | P1 | Tracks effective/expiry dates so historical accumulation uses as-of insured values. | Underwriting Feed |
| `MAR-302` | Build Gold transform `gold/port_accumulation` (10-min concurrent `COUNT(DISTINCT imo)`) | Data Eng | 5 | P1 | Reproducible peak concurrent hull count & USD exposure per port and terminal. | `MAR-301` |
| `MAR-303` | Add Concurrent Exposure timeline chart & peak-limit breach alert to `05_port_analytics` | Frontend | 5 | P1 | Flags timestamps exceeding configured port aggregate limit; supports CSV audit export. | `MAR-302` |
</details>

<details>
<summary><strong>PI-08 [P1] Insurability Triage (`RED/AMBER/GREEN`) &amp; STS / Draft Rules (`Decision 4`)</strong> — 4 Stories · 23 pts</summary>

*Gap:* Rule-based anomalies (`gaps`, `spoof`, `mux`, `loiter`) are live; still needs underwriting triage scoring, draft deltas, and STS/JWC geofences.

| Story ID | Title | Track | Pts | Pri | Acceptance Criteria | Dependency |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `MAR-304` | Implement versioned STS proximity detector (2 vessels <200m, <2 kt, ≥2h offshore) | Data Eng | 8 | P1 | Emits paired `sts_events` linked to both IMOs with H3 Res-8 zone & peer-density check. | `MAR-204` |
| `MAR-305` | Implement Draft-delta detector & JWC / sanctioned-waters geofence intersection | Data Eng | 5 | P1 | Stores uncomputable features as `NULL` with explicit reason code (never `0`). | `MAR-204`, JWC Polygons |
| `MAR-306` | Build `gold/gate1_triage` (`RED / AMBER / GREEN`) backed by `policy_thresholds.json` | Data Eng | 5 | P1 | Deterministic, fully auditable threshold rule tree; `Flag` strictly excluded as indicator. | `MAR-304`, `MAR-305` |
| `MAR-307` | Add Triage Verdict & Audit Evidence Drawer to `07_anomalies_health` | Frontend | 5 | P1 | Shows exact rule version, source batch IDs, triggered bounds, and `NULL` reason codes. | `MAR-306` |
</details>

<details>
<summary><strong>PI-09 [P2] Multi-MMSI Identity Churn Timeline UI (`silver/identity_links`)</strong> — 3 Stories · 11 pts</summary>

*Gap:* `silver/identity_links` counts & checksum flags are live in Pipeline Health; still needs a visual timeline showing historical MMSI/Name changes over time.

| Story ID | Title | Track | Pts | Pri | Acceptance Criteria | Dependency |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `MAR-308` | Validate multi-MMSI & name-change fixtures through `silver/identity_links` | QA / Data | 3 | P2 | Verifies new `vessel_id` creation per unique `(Name, IMO, MMSI)` without losing hull rollups. | `MAR-204` |
| `MAR-309` | Expose chronological identity-transition API / Ontology link traversal | Foundry | 3 | P2 | Returns ordered transitions with `first_seen`, `last_seen`, `ping_count`, and checksum flag. | `MAR-308` |
| `MAR-310` | Build horizontal Identity Churn Timeline inside Vessel Inspector & Alerts drawer | Frontend | 5 | P2 | Highlights rapid MMSI cycling / flag-neutral name hops with direct link to offending pings. | `MAR-309` |
</details>

</details>

---

<details>
<summary><strong>Epic 4 — Environmental Layers &amp; Operational Workflows</strong> (4 Features · 12 Stories · 48 pts · P1/P2)</summary>

<details>
<summary><strong>PI-10 [P2] Live Weather, Wind, Wave &amp; Current Overlay</strong> — 3 Stories · 13 pts</summary>

*Gap:* No metocean raster/barb overlay or drift vector input to `computeDR()` yet.

| Story ID | Title | Track | Pts | Pri | Acceptance Criteria | Dependency |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `MAR-401` | Ingest hourly ECMWF / NOAA GRIB2 wind, wave & ocean current grids | Data Eng | 5 | P2 | Tiles published as compact GeoTIFF/JSON grids indexed by UTC forecast hour. | Metocean Feed |
| `MAR-402` | Render toggleable wind barbs, swell contours & current vectors on chart | Frontend | 5 | P2 | Respects Dark ECDIS & Daylight Chart contrast; time-synced with Radar playback scrubber. | `MAR-401` |
| `MAR-403` | Feed surface current & leeway drift vector into `02_gap_cone` dead-reckoning model | ML / Data | 3 | P2 | Reduces historical blackout containment error; toggleable `"Include drift"` comparison. | `MAR-401` |
</details>

<details>
<summary><strong>PI-11 [P2] Official S-57 / S-101 ENC Soundings, Anchorage Polygons &amp; UKC</strong> — 3 Stories · 13 pts</summary>

*Gap:* Static Natural Earth `200/1000/2000m` bathymetry, shipping fairways, and **1,665 OSM/OpenSeaMap small ports & anchorages** (48 in Incheon/Gyeongin) are live; still needs official licensed ENC depths, TSS lanes, denser anchorage polygons, and Draft-based UKC checks.

| Story ID | Title | Track | Pts | Pri | Acceptance Criteria | Dependency |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `MAR-404` | Ingest licensed S-57 / S-101 ENC depth contours & IMO Traffic Separation Schemes (TSS) | Data Eng | 5 | P2 | Replaces coarse 200m shelf lines in Korean/Japanese straits & adds directed TSS arrows. | ENC License |
| `MAR-405` | Enrich `08_wpi_ports` with Global Fishing Watch / KHOA official anchorage polygons | Data Eng | 3 | P2 | Raises anchorage coverage beyond OSM's 4 explicit polygons; preserves ODbL/source attribution. | Public Data / KHOA |
| `MAR-406` | Build Under-Keel Clearance (UKC) shallow-water warning pairing `Draft` vs ENC depth | Foundry | 5 | P2 | Flags `UKC < safety margin` on Radar & Voyage views (gracefully skipped when `Draft=NULL`). | `MAR-404`, `MAR-204` |
</details>

<details>
<summary><strong>PI-12 [P1] Watchlists, Alert Rules &amp; Team Deep-Link Sharing</strong> — 3 Stories · 12 pts</summary>

*Gap:* Per-tab URL handoffs & `localStorage` prefs are live; still needs persisted team geofence watchlists & proactive notifications.

| Story ID | Title | Track | Pts | Pri | Acceptance Criteria | Dependency |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `MAR-407` | Define Ontology Object Types `Watchlist`, `GeofencePolygon` & `AlertRule` | Foundry | 5 | P1 | Supports draw/upload polygon, IMO list, gap threshold, and owner/team RBAC scoping. | Foundry Setup |
| `MAR-408` | Wire Foundry Automate / webhook notifications (Inbox, Slack, Email) with dedupe cooldown | Foundry | 4 | P1 | Prevents alert storms using per-vessel configurable cooldown windows. | `MAR-407`, `MAR-103` |
| `MAR-409` | Add canonical shareable URL state (`?app=&imo=&t=&bbox=`) & `"Copy Link"` button | Frontend | 3 | P1 | Teammates land on the exact vessel, timestamp, filter, and camera view across all tabs. | `MAR-407` |
</details>

<details>
<summary><strong>PI-13 [P1] Foundry Action Writeback for `UNRESOLVED_<h3_res7>` Berths</strong> — 3 Stories · 10 pts</summary>

*Gap:* 5 sample berths (e.g., Jeju, Hitakatsu) carry synthetic H3 Res-7 keys; stewards cannot name/merge them from the UI.

| Story ID | Title | Track | Pts | Pri | Acceptance Criteria | Dependency |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `MAR-410` | Create Foundry Ontology Action `resolveUnmappedBerth` with full audit trail | Foundry | 5 | P1 | Captures canonical name, optional WPI ID / UNLOCODE, radius NM, steward ID, and reason. | Port Steward Role |
| `MAR-411` | Build inline `"Map Berth"` form in `05_port_analytics` & `08_wpi_ports` | Frontend | 3 | P1 | Visible only to authorized stewards; disabled gracefully with clear tooltip for read-only users. | `MAR-410` |
| `MAR-412` | Trigger incremental Silver/Gold relabeling preserving historical revision metadata | Data Eng | 2 | P1 | Updates `port_calls`, `voyages`, and `port_analytics` cleanly without duplicating calls. | `MAR-410` |
</details>

</details>

---

## Suggested PI Planning Discussion Prompts
1. **Sequencing:** Should **PI-01 (`MAR-101..104`)** + **PI-05 (`MAR-204..206`)** ship in PI-1 ahead of **PI-07/PI-08** (Insurance Accumulation & Triage)?
2. **Map Engine Decision:** Stay with CSP-safe Canvas (`<1,000` vessels regional) through MVP, or fund **PI-02 (`MAR-105..107`)** WebGL/PMTiles in PI-1?
3. **Anchorage Coverage:** Confirm approval to pull **Global Fishing Watch Anchorages / KHOA official ENC polygons** (`MAR-405`) alongside our newly integrated 1,665 OSM/OpenSeaMap sites.
4. **Governance Ownership:** Assign a named Port Steward group for **PI-13 (`MAR-410..412`)** and underwriting owners for `policy_thresholds.json` (`MAR-306`).

---

## Commercial Benchmark Appendix — 8 Net-New Capabilities Beyond `PI-01`..`PI-13`

Compared against enterprise commercial maritime & aviation platforms (**MarineTraffic**, **FlightRadar24**, **Windward**, **Pole Star**, **Kpler Marine**), the **13 existing items (`PI-01`–`PI-13`)** cover live AIS ingestion, WebGL scale, rich vessel registry, Type-5 static fields, weather/ENC layers, accumulation, insurability triage, watchlists, and berth writeback. The **8 additional net-new capability areas** below are NOT yet on the backlog and represent candidate Epics 5–6:

| # | Commercial Capability | Benchmarks | Why It Matters | Proposed Epic |
| :-: | :--- | :--- | :--- | :--- |
| **1** | **Non-Cooperative Multi-Sensor Fusion (SAR / RF / Coastal Radar)** | Windward, Kpler, Pole Star | Detects "dark" vessels that disable AIS entirely via satellite synthetic aperture radar & RF emissions | Epic 5 (MDA & Compliance) |
| **2** | **Sanctions, UBO Ownership Graph, PSC & IACS Screening** | Windward, Pole Star, Equasis | Hard pre-bind statutory compliance (OFAC/EU/UN lists, beneficial owners, shell-company networks, port state detentions) | Epic 5 (MDA & Compliance) |
| **3** | **Cargo, Commodity Flow & Bill-of-Lading (BoL) Tonnage Analytics** | Kpler Marine, Vortexa | Links voyages to loaded commodity, volume, charterer, floating storage, and trade-route macro flows | Epic 6 (Commercial Ops) |
| **4** | **Live Port Community System (PCS) Berth Schedules & Expected Arrivals** | MarineTraffic Ports, PortCall | Real terminal berth assignments, pilot booking times, and live port-call boards beyond AIS dwell inference | Epic 6 (Commercial Ops) |
| **5** | **Voyage Distance, Routing & Emissions Calculator (ECA / CII / EU-ETS)** | MarineTraffic, Kpler, RightShip | Great-circle/canal shortest-sea-route planner, bunker burn, CO₂/NOx/SOx estimates, CII rating, and EU-ETS allowance cost | Epic 6 (Commercial Ops) |
| **6** | **CPA / TCPA Close-Quarters Collision & NAVAREA / War-Risk Advisories** | ECDIS, FR24 Alerts, MarineTraffic | Live pairwise closest-point-of-approach alerts, weather-routing hazards, piracy zones, and live NAVAREA warnings | Epic 5 (MDA & Compliance) |
| **7** | **Persisted Case Management, Incident Replay Exports & Mobile Push** | Windward, FR24 Playback | Multi-analyst investigation cases, audit-locked video/PDF incident briefings, annotations, and iOS/Android push alerts | Epic 6 (Commercial Ops) |
| **8** | **Public GraphQL / REST API, OSDK Marketplace & Polygon Webhooks** | MarineTraffic API, Pole Star, Kpler | Programmatic customer integrations, metered API keys, bulk historical track exports, and custom webhook triggers | Epic 6 (Commercial Ops) |
