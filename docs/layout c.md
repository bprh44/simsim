# Layout C — Master-Detail Audit Ledger (Foundry Guide)

To build **Layout C** in Palantir Foundry Workshop, you only need **3 core Ontology tables** (plus 1 optional events table) and **2 Ontology links**.

---

## 1. Required Ontology Tables (General Schema)

| Table / Object Type | Granularity & Primary Key | General Fields Needed | Drives Which Zone |
| :--- | :--- | :--- | :--- |
| **`Vessels`** | 1 row per hull (`imo`) | `imo` (PK), `current_name`, `vessel_names` (`string[]`), `current_mmsi`, `mmsis` (`string[]` distinct non-null append), `first_seen_utc` (`MIN` across all pings incl. `NULL` MMSI), `last_seen_utc` (`MAX`), `mmsi_count`, `has_null_mmsi_pings`, `identity_conflict_flag`, vessel type, latest `geopoint`, current motion state | Vessel selector / drill-down from Fleet view |
| **`Voyages`** | 1 row per port-to-port trip (`voyage_id`, FK `imo`) | Origin & destination port, departure & arrival UTC, origin/destination `geopoint`s, **`track_geojson` (`geoshape` LineString)**, distance (NM), avg speed (kts), prior dwell, transit duration, status (`LIVE` / `DWELL` / `COMPLETE`) | **Blue** (Native Object List), **Green** (4 Native KPI cards), **Orange** (Native Map route & start/end pins) |
| **`AIS_Telemetry_Pings`** | 1 row per ping (`ping_id`, FKs `voyage_id`, `imo`) | Timestamp UTC, `geopoint` (`lat, lon`), `SOG`, `COG`, `Heading`, `Status`, raw `MMSI` / `Name`, derived phase (`DEPARTURE_IDLE` / `TRANSIT` / `ARRIVAL_IDLE`) | **Purple** (bottom Audit Ledger table & Speed Chart) + **Orange** (active ping marker) |
| **`Analytic_Events`** *(Optional / Phase 2)* | 1 row per flag (`event_id`, FKs `voyage_id`, `imo`) | Event type, severity, timestamp UTC, `geopoint`, summary/details | **Purple** (`Events` tab) + **Orange** (optional anomaly pins) |

> **Identity append example (`Vessels`):** `Vessel A | ["440123456", "440111111"] | IMO9022611` (`first_seen_utc` & `last_seen_utc` span all pings including `NULL` MMSI; raw per-ping truth stays immutable in Bronze).
>
> **Map tip:** Pre-building `track_geojson` as a `geoshape` column directly on **`Voyages`** lets Foundry's **Native Map widget** draw the voyage route in one click without querying thousands of ping rows just to render the line.

---

## 2. Ontology Links (2 One-to-Many Links)

- `Vessels` **`1 → many`** `Voyages` (via `imo`)
- `Voyages` **`1 → many`** `AIS_Telemetry_Pings` (via `voyage_id`)

---

## 3. Workshop Wiring (Layout C)

- **Red (Native Multipage Icon Rail):** Collapsed `64px` nav bar routing to each analytic page.
- **Shared Object Set Variables:**
  1. `v_vessel` → search-around → `v_voyages` (sorted newest first).
  2. **Blue (Native Object List)** displays `v_voyages` → row click sets `v_selected_voyage` and triggers **Orange (Native Map)** `"Zoom / Fly to Object Set"`.
  3. `v_selected_voyage` directly feeds **Green (4 Native Metric Cards)**, **Orange (Native Map route + port pins)**, and search-around `v_pings`.
  4. **Purple (1 Custom React Widget)** takes `(v_selected_voyage, v_pings, v_active_ping)` to render the sticky-header Telemetry Stream, Speed Chart, and Events tabs; clicking a ping emits `onPingSelected` → sets `v_active_ping` → highlights that point on the **Orange** Native Map.
