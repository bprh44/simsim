# Visualization Specifications (`VIS-SHELL`, `VIS-01` – `VIS-06` & `AnalyticModule` Plugin Contract)

All primary views run inside a single persistent SPA shell (`VIS-SHELL`), realized locally in the **Phase 1 Lean Core Spine (`app.html`)** and mapped to a single Workshop custom React widget in Foundry. This replaces the prototype's multi-HTML page reloads (`viewer.html`, `spatA/index.html`, `ports.html`) while keeping identical layout geometry, metric meanings, and interaction semantics, and introducing the 3-slot `AnalyticModule` plugin contract so Phase 2 Gold analytics attach without modifying core code.

---

## Visual Summary Index

| ID | View / Component | Phase & Priority | Concept Bindings | Static Reference Screenshot |
| :--- | :--- | :--- | :--- | :--- |
| `VIS-SHELL` | Left Medallion Sidebar & Basemap Chrome (`app.html`) | **Phase 1 Core Spine (Required)** | `DATA-01..08`, `GOLD-ENV` | [`VIS-01_live_voyage_telemetry.png`](file:///D:/Vibe/simsim/handoff/screenshots/VIS-01_live_voyage_telemetry.png) |
| `VIS-01` | Voyage Telemetry Cockpit (`voyage_view.js`) (**Priority Slice**) | **Phase 1 Core Spine (Required)** | `DATA-01..03`, `GOLD-ENV` slots | [`VIS-01_stitch_v2_voyage_reference.png`](file:///D:/Vibe/simsim/handoff/screenshots/VIS-01_stitch_v2_voyage_reference.png), [`VIS-01_live_voyage_telemetry.png`](file:///D:/Vibe/simsim/handoff/screenshots/VIS-01_live_voyage_telemetry.png) |
| `VIS-02` | Fleet Overview (`fleet_view.js`) | **Phase 1 Core Spine (Required)** | `DATA-05`, `DATA-03` | [`VIS-02_stitch_fleet_reference.png`](file:///D:/Vibe/simsim/handoff/screenshots/VIS-02_stitch_fleet_reference.png), [`VIS-02_live_fleet_overview.png`](file:///D:/Vibe/simsim/handoff/screenshots/VIS-02_live_fleet_overview.png) |
| `GOLD-PLUG` | Reference Gold Plugin (`corridor_summary_plugin.js`) | **Phase 1 Reference Plugin (Required)** | `GOLD-ENV` (`corridor_summary`), `DATA-07` | — |
| `VIS-03` | Medallion Data Lake & Anomaly Monitor | **Phase 2 Pluggable Gold (Required)** | `DATA-01..07`, `GOLD-ENV` | [`VIS-03_live_datalake_anomalies.png`](file:///D:/Vibe/simsim/handoff/screenshots/VIS-03_live_datalake_anomalies.png) |
| `VIS-04` | `spatA` H3 Density & DBSCAN Hotspots | **Phase 2 Pluggable Gold (Secondary)** | `DATA-02`, `DATA-08`, `GOLD-ENV` | [`VIS-04_live_spata_workbench.png`](file:///D:/Vibe/simsim/handoff/screenshots/VIS-04_live_spata_workbench.png) |
| `VIS-05` | Reference Ports & H3 Spatial Grid | **Phase 2 / Optional Supporting** | `DATA-08` | [`VIS-05_live_ports_h3.png`](file:///D:/Vibe/simsim/handoff/screenshots/VIS-05_live_ports_h3.png) |
| `VIS-06` | Synthetic Route Studio | **Prototype-Only (Out of Scope)** | Synthetic Generator | [`VIS-06_live_route_studio.png`](file:///D:/Vibe/simsim/handoff/screenshots/VIS-06_live_route_studio.png) |

---

## `VIS-SHELL` — Full-Page Lean Core Spine & Map Chrome (Phase 1 Required)

- **User & Purpose:** Persistent navigation anchor across all core and pluggable analytic views without losing active filters or triggering page reloads (`app.html` + `static/css/cockpit.css`).
- **Reference & Essential Rules (`app.html`, `static/css/cockpit.css`, `GEMINI.md`):**
  - Flush solid left bar (`position: fixed` / flush viewport edge, `220px` expanded / `64px` collapsed icon rail, `margin: 0`, `border-radius: 0`, `background: #0D1117`, `border-right: 1px solid rgba(255,255,255,0.09)`). No top header bar.
  - Navigation structure in the Phase 1 Lean Core Spine:
    - **Silver:** `Voyages` (`VIS-01`)
    - **Gold:** `Fleet` (`VIS-02`) + dynamic `Analytics` items auto-rendered from `window.AnalyticRegistry.getSidebarModules()` (Phase 1 reference: `Corridor Summary`)
    - **Footer utility link:** `Route Studio (Local Gen)` -> `./index.html` (prototype-only external generator; omit in production Foundry rollout).
  - Live UTC clock in the sidebar rail/footer, tactile hover motion (`translateX(6px)` hover slide, icon scale/glow, `translateX(4px)` active / `translateX(8px)` active-hover), and collapsed flyout tooltips.
  - **Zero-UI Basemap Key Rule:** Never render API key input forms, settings modals, or key-status badges in the UI; create Leaflet basemap layers exclusively via `window.MapConfig.createCompositeLayers()` with `Dark` / `Light` / `Voyager` theme buttons only.
- **Foundry Adaptation:** Replace vanilla JS view switching in `app.html` with React state / router views inside one OSDK/Workshop SPA so the sidebar stays mounted identically across core tabs and registered Gold plugin routes.

---

## `VIS-01` — Voyage Telemetry Cockpit (Phase 1 Required — Priority Slice)

- **User & Purpose:** Vessel & voyage analysts auditing an individual vessel's stop-to-stop transit (`VOY-01..N`), distance, speed, prior port dwell, transit duration, H3 corridor cells, and dynamic Gold inspector insights. First thing seen: Voyage switcher header, 4 Pure Silver KPI cards, and 7:5 Map + Telemetry Stream split.
- **Reference & Essential Encodings (`app.html`, `static/js/views/voyage_view.js`):**
  - **Essential (Phase 1 Pure Silver Core):**
    1. **4 Pure Silver KPI Cards:**
       - `Distance (NM)`: `distance_nm` (NM)
       - `Average Speed (kts)`: `average_speed_kts` (kts + `max_speed_kts`)
       - `Prior Dwell (Xh YYm)`: `prior_dwell_formatted` (+ origin port)
       - `Transit Duration`: `transit_duration_formatted` (+ `ping_count` pings)
       *(Explicitly NO Safety Score, NO heuristic JSD, and NO hardcoded Markov cone in the Phase 1 core spine—these move to Phase 2 pluggable Gold `AnalyticModule` registrations.)*
    2. **Vessel & Voyage Picker (`VOY-01..N`):** Backed by `DataClient.fetchVoyagesPage({ imo, limit, offset })`, displaying segmented Silver voyages with `LIVE`/`DWELL`/`ARCHIVED` text pills, origin/destination ports, distance, and prior dwell.
    3. **Tactical Map + Playback Scrubber + Dynamic Map Layer Slot:** Renders base track, H3 Res 8 transit cells via `h3.cellToBoundary` (`#38bdf8`), dashed Amber/Emerald Departure/Arrival IDLE polygons, Play/Pause + speed multiplier + ping range scrubber + floating `HDG / LAT / LON / H3` HUD + Basemap `Dark` / `Light` / `Voyager` toggle, PLUS **dynamic Map Layer toggle chips** injected from `AnalyticRegistry.getMapLayerModules()`.
    4. **Scrollable Telemetry Stream Table + Sticky Milestone Headers:** Scrollable time-series table (`Time UTC`, `Lat`, `Lon`, `SOG`, `COG/HDG`, `H3`) where rows are grouped beneath colliding `position: sticky` phase/date banners (Departure IDLE, Open Sea Transit by UTC date, Arrival IDLE Formed). Clicking/scrubbing syncs the active ping on the map.
    5. **Dynamic Voyage Inspector Card Slot:** Renders module cards below/beside the voyage workspace from `AnalyticRegistry.getInspectorCardModules()` (Phase 1 reference: `Corridor Summary` inspector card).
  - **Phase 2 Pluggable Gold Extensions (Legacy `viewer.html` Parity):** When Phase 2 Gold plugins register, they attach Safety Score (`safety_index`), Top-3 Markov cone (`#ef4444` Rank 1, `#f97316` Rank 2, `#eab308` Rank 3 with numeric `%` labels), distributional JSD, and anomaly overlays via the 3-slot `AnalyticModule` contract without rewriting `voyage_view.js`.
  - **Foundry-Adaptable:** Underlying map library (`Leaflet` vs `MapLibre`/`Deck.gl`/Workshop Map), exact CSS utility classes, and dropdown styling may adapt to Foundry Blueprint / Workshop conventions as long as the 4 Pure Silver KPI labels, IDLE/voyage semantics, sticky milestone grouping, and dynamic plugin slots remain intact.
- **Data Binding (`DATA-01..03`, `GOLD-ENV`):**
  - Binds `DataClient.fetchVoyagesPage()` (KPI cards + dropdown), `DataClient.getVesselTrack(voyageId, sourceFile, limit)` ordered ascending by `DateTime`, and registered `AnalyticRegistry` Gold modules via `DataClient.fetchGoldAnalyticPage()` / `aggregateGoldAnalytic()`.
  - **Priority Fixture Expectation (`ais_priority_slice_input.csv`):** Switching to `HANDOFF FERRY 1` (`IMO9111112`) shows 1 voyage `VOY-01` (`Busan North Port (KR) -> Hakata Port, Fukuoka (JP)`), `113.0 NM`, `20.9 kts`, Prior Dwell `0h 45m`, Transit Duration `6h 10m` (`72 Pings`), departure `2026-11-10T00:45:00Z`, arrival `2026-11-10T06:55:00Z`, badge `DWELL` (with `safety_index` `98.2 / 100` preserved in legacy fixture validation and deferred to Phase 2 Gold plugin in `app.html`).
- **States & Acceptance (Explicit 4-State UI):**
  - *Loading (`loading`):* Show skeleton/spinner in KPI values and telemetry body; disable playback until pings resolve.
  - *Empty (`empty`, query succeeded, 0 voyages):* Explicit `"No segmented voyages match the active filter"` card (distinct from unauthorized).
  - *Unavailable / Permission Denied (`permissionDenied`, HTTP 401/403 / OSDK denied):* Explicit access-denied banner explaining insufficient Ontology/dataset permissions (must NEVER display `0 NM` or empty-voyage text).
  - *Error / Stale (`error`):* Non-blocking inline alert with manual Retry button and last refreshed UTC timestamp.
  - *Responsive & Keyboard:* Verified at `1440x900` (7:5 split); stacks KPI cards (`grid-cols-1 md:grid-cols-2 xl:grid-cols-4`) and map/table (`lg:grid-cols-12`) cleanly on narrower viewports; dropdown and playback controls must be keyboard focusable (`button`, `<input type="range">`).

---

## `VIS-02` — Fleet Overview (Phase 1 Required)

- **User & Purpose:** Operations watchstander monitoring current status across all active vessels and drilling into a vessel's voyages (`VIS-01`).
- **Reference (`static/js/views/fleet_view.js`, `VIS-02_live_fleet_overview.png`):** 4 aggregated KPI tiles from `DataClient.aggregateFleet()` (`Vessels`, `Underway`, `Moored / Idle`, `H3 Cells Occupied`), text search (`IMO`, `MMSI`, `Vessel`), status filter chips (`All`, `Underway`, `Moored`), sortable vessel table with status text badges (`Underway using engine` vs `Moored / Idle`), and click-to-inspect drill-down switching in-memory (zero page reload) to `Voyages` (`VIS-01`) filtered by that vessel's IMO.
- **Data Binding (`DATA-05`, `DATA-03`):** Reads `DataClient.fetchFleetPage({ q, status, limit, offset })` and `DataClient.aggregateFleet()`.
- **States & Acceptance:** Explicit 4-state UI (`loading`, `empty`, `permissionDenied`, `error` with Retry) separating zero-match search empty state, permission-denied banner, and stale `last_seen_utc` warning.

---

## Unified 3-Slot `AnalyticModule` Plugin Contract (`static/js/analytic_registry.js`)

To allow Phase 2 Gold capabilities (Safety Score, Markov Trajectory Cone, JSD, Deceptive AIS Anomalies, DBSCAN Spatial Hotspots) to plug cleanly into the Lean Core Spine without modifying `app.html`, `voyage_view.js`, or `fleet_view.js`, all Gold visual modules register with `window.AnalyticRegistry` using a uniform 3-slot descriptor:

```js
// AnalyticModule Descriptor (static/js/analytic_registry.js)
{
  id: 'corridor_summary',                   // Unique module key
  title: 'Corridor Summary',                // Human-readable label
  goldTable: 'gold_analytic_events',        // Backing DuckDB table / Foundry dataset
  analyticType: 'corridor_summary',         // Discriminator in gold_analytic_events
  ontologyInterface: 'IMaritimeAnalyticEvent',
  accentColor: '#38bdf8',
  sidebarPage: {                            // Slot 1: Dynamic Gold sidebar tab + full-view render
    icon: 'alt_route',                      // Material Symbols icon name
    render(container, ctx) { /* mounts page into main workspace */ }
  },
  mapLayer: {                               // Slot 2: Toggleable overlay chip on VIS-01 Leaflet map
    label: 'Corridor Summary',
    defaultEnabled: false,
    render(layerGroup, ctx) { /* adds Leaflet layers using ctx.L or window.L; zero hardcoded keys */ }
  },
  inspectorCard: {                          // Slot 3: Contextual card in VIS-01 Voyage Inspector
    title: 'Corridor Summary',
    render(container, ctx) { /* renders summary/benchmark for ctx.voyage */ }
  }
}
```

- **Registry API (`window.AnalyticRegistry`):** `register(mod)`, `list()`, `get(id)`, `getSidebarModules()`, `getMapLayerModules()`, `getInspectorCardModules()`, `onChange(cb)` (returns unsubscribe function).
- **Phase 1 Reference Plugin (`static/js/plugins/corridor_summary_plugin.js`):** Registers `id: 'corridor_summary'` implementing all 3 slots (`sidebarPage`, `mapLayer`, `inspectorCard`) backed by `DataClient.fetchGoldAnalyticPage('corridor_summary', ...)` and `DataClient.aggregateGoldAnalytic('corridor_summary', ...)`, handling all 4 states (`ready`, `empty`, `permissionDenied`, `error`).
- **Client & Host Adapter (`static/js/data_client.js`):**
  - `window.DataClient`: `fetchFleetPage`, `aggregateFleet`, `fetchVoyagesPage`, `getVesselTrack`, `fetchGoldCatalog`, `fetchGoldAnalyticPage`, `aggregateGoldAnalytic`, and `executeAction(actionName, params)` (Phase 2 Foundry Ontology Action hook returning `{ status: 'notImplemented', message: 'Foundry Ontology Action hook reserved for Phase 2' }`). Every fetch normalizes into `{ status: 'ready' | 'empty' | 'permissionDenied' | 'error', data, message }`, mapping HTTP 401/403 strictly to `'permissionDenied'`.
  - `window.WidgetHostContext`: `getParams()`, `setParam(k, v)`, `emitEvent(name, payload)`, `onParamChange(cb)`, `onEvent(cb)` — local mock shim mirroring `@osdk/widget.client-react`.

---

## `VIS-03` — Medallion Data Lake & Anomaly Monitor (Phase 2 Pluggable Gold — Required)

- **User & Purpose:** Data stewards & maritime compliance analysts auditing pipeline row counts across Raw/Bronze/Silver/Gold, inspecting detected AIS deception alerts, inspecting segmented voyages, and checking corridor Markov predictability.
- **Reference (`viewer.html` lines 705–817, `VIS-03_live_datalake_anomalies.png`):** 4 tier cards (`Raw`, `Bronze`, `Silver`, `Gold`), `Detected AIS Anomalies (Gold)` table (`ID`, `Vessel`, `Type` text pill, `Severity` text pill `HIGH`/`MEDIUM`, `Zone / H3`, `Detail`, locate action), `Segmented Voyages (Silver)` table, and `3rd-Order Markov Transitions (Gold)` list with predictability score.
- **Data Binding (`DATA-01..07`):** Binds `/api/duckdb/status`, `/api/duckdb/anomalies`, `/api/duckdb/voyages`, `/api/duckdb/corridors`, `/api/duckdb/markov` -> Foundry equivalent Ontology sets/Transform health APIs.
- **States & Acceptance:** Fixture `ais_deceptive_edge_cases` renders `OFFSHORE_LOITERING`, `GNSS_SPOOFING`, `IDENTITY_MULTIPLEXING` (`HIGH`), and `STATUS_MISMATCH` (`MEDIUM`) with explicit text type + severity labels (never color alone). `Run Pipeline` button maps to Foundry pipeline trigger only if user-permitted (or read-only freshness badge if triggers are restricted).

---

## `VIS-04` — `spatA` H3 Spatial Density & DBSCAN Hotspots (Phase 2 Pluggable Gold)

- **User & Purpose:** Spatial intelligence analyst identifying recurring anchorage/loitering hotspots and diurnal/weekday traffic shifts across AIS tracks.
- **Reference (`spatA/index.html` lines 580–840, `VIS-04_live_spata_workbench.png`):** Full-canvas map, top KPI ribbon (`Total Pings`, `Active Window`, `Active H3 Hexes`, `Hotspots`), left floating parameter deck (dataset selector, UTC hour range `00–24`, days of week `M..S`, H3 Resolution `6–10`, metric `pings | vessels | sog`, DBSCAN `eps` `0.5–15.0 km`, `minPts` `2–30`, `Top-N` `1–15`), right basemap (`Dark`/`Positron`/`Voyager` — Zero-UI API key) & Top Activity Hotspots leaderboard with convex hulls.
- **Data Binding (`DATA-02`, `DATA-08`):** Consumes Silver kinematics pings; Foundry adaptation should evaluate H3 aggregation & DBSCAN via a bounded Foundry Function or precomputed Silver layer if ping volume exceeds safe browser limits.
- **States & Acceptance:** Handle 0 pings matching the diurnal/weekday window cleanly (`Active Window = 0`, clear H3/hull layers, prompt to widen UTC/day filters) without crashing clustering.

---

## `VIS-05` — Reference Ports & H3 Spatial Grid Explorer (Phase 2 / Optional Supporting)

- **User & Purpose:** Inspect NGA/Asian reference port density and geofence coverage (`768` ports) across H3 resolutions `3` to `9` (`ports.html`, `VIS-05_live_ports_h3.png`).
- **Data Binding (`DATA-08`):** Client/dataset filter over port name, UN/LOCODE, country; H3 choropleth toggle + selection drawer. May be folded into Foundry port geofence management or Workshop Map layer.

---

## `VIS-06` — Synthetic Route Studio (Prototype-Only / Out of Scope by Default)

- **Purpose & Status:** Used externally (`index.html`, `VIS-06_live_route_studio.png`) to synthesize 10-column AIS CSVs and test 4 anomalous scenarios (`#1 Dark Intervals`, `#3 GNSS Spoofing`, `#4 Identity Multiplexing`, `#5 Off-Corridor Detour & Offshore IDLE`). Keep out of Foundry production rollout unless explicitly requested as a test-fixture utility.

---

## Proposed Workshop Widget Contract (`main.config.ts`)

All `VIS-SHELL` and `VIS-01`–`VIS-05` views run inside one Workshop custom React widget (`proposed` configuration below; exact SDK version and target Object Type API names remain subject to Foundry Architect verification in `WU-01`):

```ts
// Proposed @osdk/widget.client Workshop parameter & event contract
import { defineConfig } from "@osdk/widget.client";

export default defineConfig({
  id: "maritime-ais-cockpit",
  name: "Maritime AIS Telemetry Cockpit",
  type: "workshop",
  parameters: {
    inputVessels: {
      displayName: "Input Vessels",
      type: "objectSet",
      // Target Vessel Object Type RID/API name bound during Foundry Architect setup
    },
    selectedVesselImo: {
      displayName: "Selected Vessel IMO",
      type: "string",
    },
    selectedVoyageId: {
      displayName: "Selected Voyage ID",
      type: "string",
    },
    activeTierView: {
      displayName: "Active Medallion Tier View",
      type: "string", // "voyages" | "fleet" | "datalake" | "spata" | "ports"
    },
    timeWindowStart: {
      displayName: "Time Window Start (UTC)",
      type: "timestamp",
    },
    timeWindowEnd: {
      displayName: "Time Window End (UTC)",
      type: "timestamp",
    },
  },
  events: {
    onVesselSelected: {
      displayName: "On Vessel Selected",
      parameterUpdateIds: ["selectedVesselImo"],
    },
    onVoyageSelected: {
      displayName: "On Voyage Selected",
      parameterUpdateIds: ["selectedVoyageId"],
    },
    onAnomalyInspect: {
      displayName: "On Anomaly Inspect",
      parameterUpdateIds: ["selectedVesselImo", "selectedVoyageId"],
    },
  },
});
```

- **Two-Layer Adapter Seam (`MockWorkshopProvider` <-> `useFoundryWidgetContext`):** UI components never import prototype REST URLs or Workshop globals directly. Workshop parameter reading and event emission (`onVesselSelected`, `onVoyageSelected`, `onAnomalyInspect`) sit behind a unified `WidgetHostContext` hook so offline `MockWorkshopProvider` (local React state) swaps cleanly for `useFoundryWidgetContext` (`@osdk/widget.client-react`) inside Foundry, paired with a typed `DataClient` interface swapping mock fixtures for `@osdk/client` / `@osdk/react` queries and Foundry Functions.

---

## Strict CSP & Zero-CDN Production Bundle Checklist

Workshop custom widgets execute under a strict, non-configurable platform Content Security Policy with zero unapproved external egress:

- [ ] **Local npm/Vite Bundling (Zero Public CDNs):** Bundle Tailwind CSS (`tailwindcss`), Leaflet (`leaflet`), `h3-js`, and self-hosted WOFF2 fonts/icons (`Urbanist`, `JetBrains Mono`, `Space Grotesk`, `Material Symbols`) locally in the Vite/npm build; strip all `<script>`/`<link>` tags pointing to `cdn.tailwindcss.com`, `unpkg.com`, `cdnjs`, or Google Fonts.
- [ ] **Optional Blueprint Alignment:** Optionally adopt `@blueprintjs/core` for native Foundry Workshop UI controls, dialogs, and accessibility primitives alongside the custom layout tokens.
- [ ] **Server-Side Compute & External Egress via Foundry:** Route any external requests, large-volume H3 density aggregation, DBSCAN clustering (`VIS-04`), and 3rd-order Markov lookups (`predictNextH3Cells`) through **Foundry Functions / Transforms** rather than arbitrary browser `fetch()` calls or an embedded local Python server (`server.py` / DuckDB).
- [ ] **Zero-UI `MapConfig` & Approved Tiles:** Keep basemap URL resolution isolated in `MapConfig` with zero API key inputs, modals, or key-status badges in the UI; scrub `DEFAULT_KEY` in transfer builds and bind to a Foundry-approved internal tile server or native Workshop Map layer.
- [ ] **Static Visual Evidence (`handoff/screenshots/`):** Refer to [`handoff/screenshots/`](file:///D:/Vibe/simsim/handoff/screenshots) alongside the visual tables above for static reference captures when no browser/network is available.
