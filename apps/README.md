# Decision Command — Standalone Single-Decision Apps

Each folder below is a **100% standalone, zero-CDN web application** (one folder = one operational decision / tab).
All operational views read **strictly up to current UTC time (`AS_OF_UTC`)** — zero future-dated simulated records, zero `Day 1 / Week 1 / Day 60` subsets in Gap Cone, and **most-recent voyages listed first**.
Tabs share **zero UI code, zero CSS, and zero runtime libraries** — they only load pure data slices from `_shared_data/*.data.js`.

## Standalone Folders

| Folder | Operational Decision | Data Slices Loaded |
| :--- | :--- | :--- |
| [`01_live_fleet_radar/index.html`](01_live_fleet_radar/index.html) | **Live Fleet Radar** — Where is every ship now? | `overlays.data.js`, `fleet.data.js`, `pi_gaps.data.js` |
| [`02_gap_cone/index.html`](02_gap_cone/index.html) | **3-Tier Gap Cone** — If silent, where is it? | `overlays.data.js`, `gap_cone.data.js`, `pi_gaps.data.js` |
| [`03_voyage_history/index.html`](03_voyage_history/index.html) | **Voyage History** — Audit completed legs & risk | `overlays.data.js`, `voyages.data.js`, `pi_gaps.data.js` |
| [`04_corridor_summary/index.html`](04_corridor_summary/index.html) | **Corridor Summary** — Which lanes drive volume? | `overlays.data.js`, `corridors.data.js`, `pi_gaps.data.js` |
| [`05_port_analytics/index.html`](05_port_analytics/index.html) | **Port Analytics** — Where is dwell & exposure? | `overlays.data.js`, `ports.data.js`, `corridors.data.js`, `pi_gaps.data.js` |
| [`06_spata_hotspots/index.html`](06_spata_hotspots/index.html) | **Density & Hotspots** — Where do ships cluster? | `overlays.data.js`, `spata.data.js`, `pi_gaps.data.js` |
| [`07_anomalies_health/index.html`](07_anomalies_health/index.html) | **Anomalies & Alerts** — Which AIS alerts need review? | `overlays.data.js`, `anomalies.data.js`, `pi_gaps.data.js` |
| [`08_wpi_ports/index.html`](08_wpi_ports/index.html) | **Ports & Anchorages** — Browse global & small sites | `overlays.data.js`, `wpi.data.js`, `pi_gaps.data.js` |

## OpenStreetMap / OpenSeaMap Attribution
Small East Asia harbors, ferry terminals, marinas, and anchorages (1,665 sites, including 48 around Incheon / Gyeongin `37.55°N, 126.78°E`) in `08_wpi_ports/` are sourced legally under **ODbL** from **© OpenStreetMap / OpenSeaMap contributors** via Overpass API (`scripts/fetch_east_asia_anchorages.py`).

## Rebuild
```powershell
D:\Vibe\simsim\.venv\Scripts\python.exe D:\Vibe\simsim\apps\_shared_data\build_shared_data.py
D:\Vibe\simsim\.venv\Scripts\python.exe D:\Vibe\simsim\apps\build_apps.py
```
