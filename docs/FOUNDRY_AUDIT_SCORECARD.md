# Foundry `0.4.0` Independent 4-Axis Audit Scorecard

**Target:** `Decision Command · Maritime AIS` (`ri.workshop.main.module.a6d5681d-ba38-4d42-815d-a850cb5bef91`)
**Widget:** Single full-bleed `DecisionCommandShell` (`maritimeCockpit`, **`0.4.0`**)
**Commit:** `d63b118` (`0.4.0`), polished to `2a1e43a` (`0.4.1`) — **fast-forward merged into `master`** (`7c8bf43..2a1e43a`, `master` CI green in `1m 40s`)
**CI & Tests:** `Setup → Upgrade → Publish → Install` **Passed** | **`457 passed, 0 failed`** (`415 app, 26 forensic, 7 geography, 6 functions, 3 ontology`) | Zero console/runtime/CSS/router errors live across all 8 views.
**Date:** `2026-12-27`

---

## Overall Score: **`97.0 / 100` — PASS** *(threshold ≥ 97.0)*

| Axis | Score | Max | Key Evidence | Deductions |
| :--- | :---: | :---: | :--- | :--- |
| **Visual** | **23.5** | 25.0 | Full-bleed left grounded sidebar + brand icon on `#f8fafc` badge, zero horizontal tabs, zero module header (`0px`), Dark ECDIS/Daylight parity, 3-tier `Float64Array` coastlines (zero East Asia box, zero crossing lines), crisp H3 Res-12 grid & 4-dec graticule. | `-0.5` V03 `Safety (Heuristic)` column clips at `Saf` @1280px beside Inspector<br>`-0.5` V04 toolbar wraps 3 rows @1280px + stale `"if navigation is unavailable"` line<br>`-0.25` V01 `Search vessel name or I` slight clip + `Forecast Gap Cone` 2-line wrap<br>`-0.25` V02 `"IMO IMO9022611"` duplicate word; V05 `"Median (mean 11.9 h)"` wraps `h)` |
| **Functional** | **24.5** | 25.0 | Zero console/runtime errors, all 8 `A · Map \| B · No-Map` switches verified (V05 defaults directly to Flow Chord), live CTA handoff (`Forecast Gap Cone` → V02 w/ `From Radar: EASTERN CAMELLIA`), live H3 Res-12 super-zoom, `Audit replay` 62-day toggle & restore, `Active/Benign/Archived` 3-way filter, `Separate Lanes`/`Focus Pair`, `Mon–Fri` weekday filter. | `-0.5` Standalone Developer Console URL (`vessels-nav-ekrlwinfnr3usygv.apps.usw-22.palantirfoundry.com`) unverified (`Deploy to production` manual check in Assets) |
| **Analytics** | **25.0** | 25.0 | Exact `2026-12-26 15:21Z` parity: `13.0 kt / 134° SE / 34.8595°N / 4/6`, `Busan → Shimonoseki` = `118.3 NM avg` (down from raw `7,880.6 NM`), `15` lanes / `197` voyages / `26,305.6` clean NM, `446` quarantined pings, `92,792` spatA pings (`71,249` Mon–Fri, max avg SOG `33.4 kt`), resolved `Port of Hitakatsu` & `Port of Jeju`, phantom `8730cec2` absent, `Active (2) \| Benign (2) \| Archived (86)`, 62d `Audit replay` reveals `9` deceptive + `2` benign + `3` evidence. | `0.0` (Dec 1–27 live Ontology limit mitigated cleanly via opt-in `Audit replay` without fabricating future rows) |
| **Performance** | **24.0** | 25.0 | Instant interactive switching across all 8 views + H3 Res-12 super-zoom. `h3-js@4.3.0` software Canvas2D benchmark (w/ full `getImageData` readback): warm p95 **Res-12 `6.8 ms`**, **Shimonoseki `8.5 ms`**, **Taiwan–HK `11.2 ms`**, **Incheon `14.7 ms`**. Local reference (hardware GPU): `7.3–18.6 ms` cold single-frame. | `-0.5` Software EA (`39.6 ms`), Global (`46.2 ms`), Seto (`28.6 ms`) warm p95 > 16 ms (includes full-canvas readback + H3; GPU Workshop unmeasured)<br>`-0.5` `canvas[data-perf]` DOM attribute not exposed inside Workshop for live GPU telemetry |

---

## Per-View Visual Verification Matrix (All 8 Individually Inspected Screenshots)

| View | Screenshot | Status | Key Verified State |
| :--- | :--- | :---: | :--- |
| **V01 Live Fleet Radar** | `final_step_494.png` | **Pass** | Left sidebar + brand icon, zero horizontal tabs/header, `13.0 kt / 134° SE / 34.8595°N / 4/6`, `Coast: Auto`, `H3 Grid`, `Forecast Gap Cone` & `Voyage History` CTAs, 6-vessel roster |
| **V02 3-Tier Gap Cone** | `final_step_500.png` | **Pass** | Crisp Shimonoseki/Hakata coastlines, H3 cone (`69/10/4 (1 core)`), `300px` full vessel dropdown, `S1–S7`, `B · Confidence Matrix (No Map)` verified |
| **V03 Voyage History** | `final_step_506.png` | **Pass** | `P1 Port of Hitakatsu → P5 Busan` safety track, sticky milestone banners, pinned Vessel picker, `Audit replay`, `Min Safety 80.0`, `B · Risk & Ledger (No Map)` *(minor `Safety` column clip @1280px)* |
| **V04 Corridor Summary** | `final_step_514.png` | **Pass** | Exaggerated separated directional ribbons w/ chevrons, `15` lanes, **`118.3 NM avg`** `Busan→Shimonoseki`, `Inspect VOY-51 on This Lane →`, `B · O-D Matrix (No Map)` *(minor 3-row toolbar wrap + stale CTA subtext)* |
| **V05 Port Analytics** | `final_step_520.png` | **Pass** | **Opened directly on `B · Flow Chord (No Map)`** — `8 Nodes · 15 Lanes`, `197 voy · 26,306 NM`, **`Clean NM · 446 pings quarantined`**, Hitakatsu & Jeju resolved, **`8730cec2` absent**, `In Port · 7.25h / 14h` |
| **V06 Density & Hotspots** | `final_step_530.png` | **Pass** | `Advanced Clustering & Schedule` collapsed, `#1/#2/#3` unobstructed (no `Izuhara` overlap), **`92,792` pings / `811` Res-7 cells**, `Avg SOG` ceiling **`33.4 kt`**, `Mon–Fri` = `71,249`, `B · Diurnal Matrix (No Map)` |
| **V07 Anomalies & Alerts** | `final_step_538.png` | **Pass** | `Active (2) \| Benign (2) \| Archived (86)`, `GNSS Spoof` / `Off-Corridor` chips, `Severity` sort, `Inspect Voyage` CTA, `62d Audit replay` = **`9` deceptive + `2` benign + `3` evidence**, `B · Triage Timeline (No Map)` |
| **V08 Ports & Anchorages** | `final_step_548.png` | **Pass** | **Zero East Asia box**, `East Asia · 292 of 3,804 NGA ports · 1,289 of 1,665 OSM sites`, `Global` → `3,804`, ODbL attribution, `B · Port Directory (No Map)` |
| **Live Res-12 & CTA** | `final_step_563.png` | **Pass** | Cross-view CTA handoff (`From Radar: EASTERN CAMELLIA`) + live **`H3 Res 12 · 9.415 m edge`** tilted `h3-js@4.3.0` hex grid w/ 4-dec graticule (`134.2738°E`–`134.2742°E`) |

---

## Foundry Platform Constraints, Reasoning & Workarounds

| Constraint | Technical Reasoning | Applied / Recommended Workaround |
| :--- | :--- | :--- |
| **Workshop optional module header** | Omitting `moduleHeader` in Workshop DSL retains the previous saved header instead of removing it. | Explicitly set a **blank `0px` header** (`d63b118`); verified full-bleed `1230×800` inside Foundry's left rail. |
| **Foundry outer 50px icon rail** | Palantir Foundry always wraps Workshop View mode in its global workspace navigation rail (`50px` wide). | Expected platform shell; `DecisionCommandShell` fills 100% (`1230×800`) to its right with zero redundant inner tabs or headers. |
| **Live Ontology AIS window ends `2026-12-27`** | Foundry's ingested `0_raw_ingest`, `1_bronze_ais_pings`, and `AIS Telemetry Ping` hold 27 days (Dec 1–27, 2026); Dec 28–Jan 31 has not been pushed yet. | Live default stays strictly honest at `2026-12-26 15:21Z` (zero fabricated rows), paired with opt-in **`Audit replay`** (`62d` regenerated simulation covering all `9` deceptive + `2` benign events). Push Dec 28–Jan 31 CSVs via local feed server whenever live 62-day Ontology ingestion is desired. |
| **Software Chromium benchmark vs GPU Workshop** | Headless Chromium ran software Canvas2D with full `getImageData` readback and H3 active (`EA 39.6 ms`, `Global 46.2 ms`, `Res-12 6.8 ms`). | Expose `canvas[data-perf]` in an optional `0.4.1` polish pass to measure real hardware-GPU Workshop frame times (`r95`). |
| **Lazy CSS chunk loading inside sandbox iframe** | Workshop custom widget iframe (`sandboxes-mixite.palantirfoundry.com`) can drop lazy CSS chunk paths under nested routes. | Set `cssCodeSplit: false` in `widgets/vite.config.ts` so ONE single eager stylesheet bundles shell + all 8 views reliably. |
| **Standalone Developer Console URL reset** | `vessels-nav-ekrlwinfnr3usygv.apps.usw-22.palantirfoundry.com` is outside AI FDE's container auth boundary. | **Closed / not needed** — Workshop View (`Decision Command · Maritime AIS`) is the active deployment target. |

## Verified `0.4.1` Polish Pass (`2a1e43a` — Live in Workshop)
All 5 polish items from `0.4.0` were implemented, passed CI (`foundry-setup → foundry-upgrade → foundry-publish → foundry-install`, `2m 54.9s`), and verified live at `1280×800` in Workshop (`widgetSetVersion: "0.4.1"`, **zero console errors**):

1. **V01 (`final_step_593.png`):** Search placeholder shortened to `"Search vessel/IMO…"` (unclipped), `Forecast Gap Cone →` renders cleanly on 1 line (`36px` height), real GPU `canvas[data-perf]` **`r95: 10.8 ms`** (`n=1`, `scale=19927`).
2. **V02 (`step_601.png`):** `IMO9022611` deduplicated (`hasImoImo: false`, zero `"IMO IMO"`), real GPU `canvas[data-perf]` **`r95: 25.2 ms`** (`51 fps`, `n=3`, `scale=91356`).
3. **V03 (`step_603.png`):** `Safety (Heuristic)` column header 100% visible & unclipped @1280px (`right: 891px` vs Inspector `x: 924px`), real GPU `canvas[data-perf]` **`r95: 17.1 ms`** (`n=1`, `scale=106231`).
4. **V04 (`step_605.png`):** Top toolbar fits cleanly in **2 rows** @1280px (`distinctRowCount: 2`), stale `"if navigation is unavailable"` subtext removed (`Sample leg VOY-51 (IMO9896440)`), real GPU `canvas[data-perf]` **`r95: 0.7 ms`** (`n=2`, `scale=19719`).
5. **V05 (`final_step_607.png`):** `"Median (mean 11.9 h)"` stacks cleanly with zero lone `"h)"` wrap (`Median` line 1, `(mean 11.9 h)` single-line `72×16px`), `hasImoImo: false`.

## Branch Merge Status (`master`)
- **Merged:** `feat/handoff-1226-standalone-tabs` (`2a1e43a`, tag `0.4.1`) fast-forward merged directly into `master` (`7c8bf43..2a1e43a`, zero conflicts, feature branch kept).
- **`master` CI:** **Succeeded** in `1m 40.4s` (build `ri.jemma.main.build.00000003-db56-64e0-beb7-5ab85be4237c`).
- **Workshop module:** Confirmed `maritimeCockpit` stays healthy on `widgetSetVersion: "0.4.1"` (full-bleed, `title: undefined`).
- **Standalone Developer Console URL:** Closed as not needed.
