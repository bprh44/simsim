"""Build the unified FlightRadar24 / MarineTraffic-inspired Maritime Radar &
Analytics application combining ONLY real implemented analytics from:
  - D:\\Vibe\\simsim\\ais_gap_cone\\ais_gap_cone_r6.html (3-Tier H3 Res-6 Gap Cone engine & data)
  - D:\\Vibe\\simsim\\data\\lake\\ (Medallion Parquet tables via DuckDB)

Outputs:
  - D:\\Vibe\\simsim\\ais_gap_cone\\maritime_radar_app.html  (standalone, zero-CDN)

Never fabricates unbuilt metrics and never reads D:\\Vibe\\simsim\\data\\answerkey.txt.
"""

from __future__ import annotations

import glob
import json
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import duckdb
import h3

BASE_DIR = Path(r"D:\Vibe\simsim\ais_gap_cone")
SIMSIM_DIR = Path(r"D:\Vibe\simsim")
LAKE_DIR = SIMSIM_DIR / "data" / "lake"
VECTOR_DIR = SIMSIM_DIR / "vector_globe"
SRC_R6_HTML = BASE_DIR / "ais_gap_cone_r6.html"
OUT_HTML = BASE_DIR / "maritime_radar_app.html"
LEGACY_ANOM_JSON = SIMSIM_DIR / "data" / "gold" / "anomalies" / "detected_anomalies.json"
LEGACY_JSD_JSON = SIMSIM_DIR / "data" / "gold" / "predictability" / "jsd_metrics.json"
RAW_DIR = SIMSIM_DIR / "data" / "raw"

# 24-hour synchronous multi-vessel replay window (5-min frames -> 289 steps)
REPLAY_START_UTC = datetime(2026, 12, 1, 6, 0, 0, tzinfo=timezone.utc)
REPLAY_END_UTC = datetime(2026, 12, 2, 6, 0, 0, tzinfo=timezone.utc)
REPLAY_STEP_MIN = 5

# Regional bounding box for bathymetry overlays (Korea Strait / East Asia)
BATHY_AOI = (116.0, 22.0, 150.0, 46.0)  # (min_lon, min_lat, max_lon, max_lat)
LANES_AOI = (95.0, -10.0, 158.0, 52.0)


def latest_parquet(rel_glob: str) -> str:
    """Return the newest Parquet partition path matching a lake-relative glob."""
    matches = sorted(glob.glob(str(LAKE_DIR / rel_glob)))
    if not matches:
        raise FileNotFoundError(f"No Parquet file found for {LAKE_DIR / rel_glob}")
    return matches[-1].replace("\\", "/")


def iso_utc(val: Any) -> str:
    """Format a DuckDB timestamp/datetime as UTC ISO-8601 seconds string."""
    if val is None:
        return ""
    if isinstance(val, datetime):
        if val.tzinfo is None:
            val = val.replace(tzinfo=timezone.utc)
        return val.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(val)


def load_lake_analytics() -> Dict[str, Any]:
    """Load real Medallion lake tables via DuckDB for Live Radar, Voyages, and Ports.

    Returns:
        Dictionary with keys: ``vessels``, ``replay_times``, ``replay_frames``,
        ``voyages``, ``fleet_totals``, ``ports``, and ``port_calls``.
    """
    con = duckdb.connect()
    p_vessels = latest_parquet("silver/vessels/part-*.parquet")
    p_fleet = latest_parquet("gold/fleet_state/part-*.parquet")
    p_kin = latest_parquet("silver/kinematics/part-*.parquet")
    p_voy = latest_parquet("silver/voyages/part-*.parquet")
    p_pa = latest_parquet("gold/port_analytics/part-*.parquet")
    p_ports = latest_parquet("silver/ports/part-*.parquet")
    p_calls = latest_parquet("silver/port_calls/part-*.parquet")

    # 1. Vessel registry joined with latest Gold fleet state
    v_rows = con.execute(f"""
        SELECT v.vessel_id, v.imo, v.name, v.mmsi, v.vessel_type,
               v.imo_checksum_valid, v.first_seen_utc, v.last_seen_utc, v.ping_count,
               f.motion_state, f.is_idle, f.calc_speed_kts, f.calc_heading_deg,
               f.h3_res8, f.lat, f.lon, f.global_voyage_id
        FROM read_parquet('{p_vessels}') v
        LEFT JOIN read_parquet('{p_fleet}') f ON v.vessel_id = f.vessel_id
        ORDER BY v.vessel_type DESC, v.name ASC
    """).fetchall()
    vessels: List[Dict[str, Any]] = []
    for r in v_rows:
        vessels.append({
            "vessel_id": r[0],
            "imo": r[1],
            "name": r[2],
            "mmsi": r[3],
            "type": str(r[4]) if r[4] is not None else "",
            "imo_valid": bool(r[5]),
            "first_seen": iso_utc(r[6]),
            "last_seen": iso_utc(r[7]),
            "ping_count": int(r[8] or 0),
            "latest_state": r[9] or "UNKNOWN",
            "latest_idle": bool(r[10]) if r[10] is not None else False,
            "latest_sog": round(float(r[11] or 0.0), 1),
            "latest_brg": round(float(r[12] or 0.0), 1),
            "latest_h3": r[13] or "",
            "latest_lat": round(float(r[14] or 0.0), 5),
            "latest_lon": round(float(r[15] or 0.0), 5),
            "latest_voyage": r[16] or "",
        })
    imo_order = [v["imo"] for v in vessels]

    # 2. 24-hour synchronous multi-vessel replay sampled every 5 minutes (289 frames)
    n_frames = int((REPLAY_END_UTC - REPLAY_START_UTC).total_seconds() // (REPLAY_STEP_MIN * 60)) + 1
    replay_times = [
        (REPLAY_START_UTC + timedelta(minutes=i * REPLAY_STEP_MIN)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for i in range(n_frames)
    ]
    replay_eps = [int((REPLAY_START_UTC + timedelta(minutes=i * REPLAY_STEP_MIN)).timestamp()) for i in range(n_frames)]

    k_rows = con.execute(f"""
        SELECT IMO, epoch(DateTime) AS ep, LAT, LON,
               COALESCE(calc_sog_kts, 0.0), COALESCE(calc_cog_deg, 0.0),
               COALESCE(is_idle, false), COALESCE(h3_res8, ''),
               COALESCE(global_voyage_id, ''), COALESCE(motion_state, 'UNKNOWN')
        FROM read_parquet('{p_kin}')
        WHERE DateTime >= TIMESTAMP '{REPLAY_START_UTC.strftime("%Y-%m-%d %H:%M:%S")}'
          AND DateTime <= TIMESTAMP '{REPLAY_END_UTC.strftime("%Y-%m-%d %H:%M:%S")}'
        ORDER BY IMO, DateTime
    """).fetchall()

    by_imo: Dict[str, List[tuple]] = {imo: [] for imo in imo_order}
    for row in k_rows:
        if row[0] in by_imo:
            by_imo[row[0]].append(row)

    # Nearest-observation lookup (forward/backward pointer) per vessel for each 5-min frame
    # Tuple format: [lat, lon, calc_sog, calc_brg, is_idle(0/1), h3_r8, global_voyage_id, motion_state]
    replay_frames: List[List[Optional[List[Any]]]] = [[] for _ in range(n_frames)]
    for imo in imo_order:
        pts = by_imo[imo]
        ptr = 0
        m = len(pts)
        for fi, ep in enumerate(replay_eps):
            if m == 0:
                replay_frames[fi].append(None)
                continue
            while ptr + 1 < m and abs(pts[ptr + 1][1] - ep) <= abs(pts[ptr][1] - ep):
                ptr += 1
            p = pts[ptr]
            replay_frames[fi].append([
                round(float(p[2]), 4),
                round(float(p[3]), 4),
                round(float(p[4]), 1),
                round(float(p[5]) % 360.0, 1),
                1 if p[6] else 0,
                p[7],
                p[8],
                p[9],
            ])

    # 3. Fleet totals from full silver/voyages & silver/port_calls
    tot_voy, tot_nm = con.execute(f"""
        SELECT COUNT(*), COALESCE(SUM(distance_nm), 0.0) FROM read_parquet('{p_voy}')
    """).fetchone()
    tot_calls = con.execute(f"SELECT COUNT(*) FROM read_parquet('{p_calls}')").fetchone()[0]
    as_of_utc = con.execute(f"SELECT MAX(as_of_utc) FROM read_parquet('{p_pa}')").fetchone()[0]

    # 4. Representative Voyage History (up to 8 completed voyages per vessel -> real tracks & waypoints)
    voy_rows = con.execute(f"""
        WITH ranked AS (
            SELECT global_voyage_id, voyage_id, imo, vessel_name, vessel_type,
                   origin_port_id, origin_port, destination_port_id, destination_port,
                   departure_utc, arrival_utc, distance_nm, average_speed_kts, max_speed_kts,
                   prior_dwell_formatted, transit_duration_formatted, ping_count, status_badge,
                   ROW_NUMBER() OVER (PARTITION BY imo ORDER BY departure_utc ASC) AS rn
            FROM read_parquet('{p_voy}')
            WHERE distance_nm >= 5.0 AND ping_count >= 12
        )
        SELECT global_voyage_id, voyage_id, imo, vessel_name, vessel_type,
               origin_port_id, origin_port, destination_port_id, destination_port,
               departure_utc, arrival_utc, distance_nm, average_speed_kts, max_speed_kts,
               prior_dwell_formatted, transit_duration_formatted, ping_count, status_badge
        FROM ranked
        WHERE rn <= 8
        ORDER BY imo, departure_utc ASC
    """).fetchall()

    selected_gvids = [r[0] for r in voy_rows]
    # Fetch real tracks for selected voyages in one DuckDB scan
    tracks_by_gvid: Dict[str, List[tuple]] = {g: [] for g in selected_gvids}
    if selected_gvids:
        in_sql = ",".join("'" + g.replace("'", "''") + "'" for g in selected_gvids)
        t_rows = con.execute(f"""
            SELECT global_voyage_id, DateTime, LAT, LON,
                   COALESCE(calc_sog_kts, 0.0), COALESCE(calc_cog_deg, 0.0)
            FROM read_parquet('{p_kin}')
            WHERE global_voyage_id IN ({in_sql})
            ORDER BY global_voyage_id, DateTime ASC
        """).fetchall()
        for tr in t_rows:
            tracks_by_gvid[tr[0]].append(tr)

    voyages: List[Dict[str, Any]] = []
    for r in voy_rows:
        gvid = r[0]
        raw_t = tracks_by_gvid.get(gvid, [])
        if len(raw_t) < 2:
            continue
        step = max(1, len(raw_t) // 42)
        sampled = [[round(float(x[2]), 4), round(float(x[3]), 4)] for x in raw_t[::step]]
        last_pt = [round(float(raw_t[-1][2]), 4), round(float(raw_t[-1][3]), 4)]
        if sampled[-1] != last_pt:
            sampled.append(last_pt)

        # Build 3–5 clickable key waypoints for smooth camera zoom
        n_t = len(raw_t)
        idxs = [0, n_t // 4, n_t // 2, (3 * n_t) // 4, n_t - 1] if n_t >= 40 else [0, n_t // 2, n_t - 1]
        wp_labels = ["Departure", "Quarter", "Midpoint", "Approach", "Arrival"] if len(idxs) == 5 else ["Departure", "Midpoint", "Arrival"]
        waypoints = []
        for k_i, (lbl, ti) in enumerate(zip(wp_labels, idxs)):
            pt = raw_t[ti]
            waypoints.append({
                "id": f"P{k_i + 1}",
                "name": r[6] if k_i == 0 else (r[8] if k_i == len(idxs) - 1 else lbl),
                "role": lbl,
                "t": iso_utc(pt[1]),
                "lat": round(float(pt[2]), 4),
                "lon": round(float(pt[3]), 4),
                "sog": round(float(pt[4]), 1),
                "brg": round(float(pt[5]) % 360.0, 1),
                "span": 0.42 if k_i in (0, len(idxs) - 1) else 0.68,
            })

        voyages.append({
            "gvid": gvid,
            "voyage_id": r[1],
            "imo": r[2],
            "vessel": r[3],
            "type": str(r[4]) if r[4] is not None else "",
            "origin_id": r[5],
            "origin": r[6],
            "dest_id": r[7],
            "dest": r[8],
            "dep_utc": iso_utc(r[9]),
            "arr_utc": iso_utc(r[10]),
            "distance_nm": round(float(r[11] or 0.0), 1),
            "avg_sog": round(float(r[12] or 0.0), 1),
            "max_sog": round(float(r[13] or 0.0), 1),
            "prior_dwell": r[14] or "—",
            "duration": r[15] or "—",
            "ping_count": int(r[16] or 0),
            "status": r[17] or "COMPLETED",
            "pts": sampled,
            "waypoints": waypoints,
        })

    # 5. Gold 180d Port Analytics joined with Silver Ports policy radii
    pa_rows = con.execute(f"""
        SELECT pa.port_id, pa.port_name, pa.port_match_status, pa.wpi_port_number,
               pa.window_days, pa.policy_version, pa.call_count_180d,
               pa.distinct_hulls_imo_180d, pa.distinct_vessel_ids_180d,
               pa.mean_dwell_hrs_180d, pa.median_dwell_hrs_180d,
               pa.lat, pa.lon, pa.h3_res8, pa.country, pa.unlocode,
               pa.harbor_size, pa.shelter_afforded, pa.heavy_swell_restriction,
               pa.tide_restriction, pa.pilotage_compulsory, pa.tugs_assistance,
               COALESCE(sp.radius_nm, 1.5)
        FROM read_parquet('{p_pa}') pa
        LEFT JOIN read_parquet('{p_ports}') sp ON pa.port_id = sp.port_id
        ORDER BY pa.call_count_180d DESC, pa.port_name ASC
    """).fetchall()
    ports_180d = []
    for r in pa_rows:
        ports_180d.append({
            "port_id": r[0],
            "name": r[1],
            "match_status": r[2],
            "wpi_num": r[3],
            "window_days": int(r[4] or 180),
            "policy_version": r[5] or "v1",
            "calls": int(r[6] or 0),
            "hulls_imo": int(r[7] or 0),
            "vessel_ids": int(r[8] or 0),
            "mean_dwell_h": round(float(r[9] or 0.0), 2),
            "median_dwell_h": round(float(r[10] or 0.0), 2),
            "lat": round(float(r[11] or 0.0), 5),
            "lon": round(float(r[12] or 0.0), 5),
            "h3_res8": r[13] or "",
            "country": r[14] or "—",
            "unlocode": r[15] or "—",
            "harbor_size": r[16] or "Unmapped",
            "shelter": r[17] or "—",
            "swell_rest": r[18] or "—",
            "tide_rest": r[19] or "—",
            "pilotage": r[20] or "—",
            "tugs": r[21] or "—",
            "radius_nm": float(r[22] or 1.5),
        })

    # Recent port calls (top 10 per port)
    pc_rows = con.execute(f"""
        WITH ranked AS (
            SELECT port_id, vessel_name, imo, arrival_utc, departure_utc,
                   dwell_hrs, match_dist_nm, status_observed,
                   ROW_NUMBER() OVER (PARTITION BY port_id ORDER BY arrival_utc DESC) AS rn
            FROM read_parquet('{p_calls}')
        )
        SELECT port_id, vessel_name, imo, arrival_utc, departure_utc,
               dwell_hrs, match_dist_nm, status_observed
        FROM ranked
        WHERE rn <= 10
        ORDER BY port_id, arrival_utc DESC
    """).fetchall()
    port_calls: Dict[str, List[Dict[str, Any]]] = {}
    for r in pc_rows:
        port_calls.setdefault(r[0], []).append({
            "vessel": r[1],
            "imo": r[2],
            "arr": iso_utc(r[3]),
            "dep": iso_utc(r[4]),
            "dwell_h": round(float(r[5] or 0.0), 2),
            "dist_nm": round(float(r[6]), 3) if r[6] is not None else None,
            "status_obs": r[7],
        })

    con.close()
    return {
        "vessels": vessels,
        "replay_times": replay_times,
        "replay_frames": replay_frames,
        "voyages": voyages,
        "fleet_totals": {
            "voyage_count": int(tot_voy),
            "total_nm": round(float(tot_nm), 1),
            "port_call_count": int(tot_calls),
            "as_of_utc": iso_utc(as_of_utc),
            "window_days": 180,
        },
        "ports": ports_180d,
        "port_calls": port_calls,
    }


def _dp_simplify(pts: List[tuple], tol: float) -> List[tuple]:
    """Iterative Douglas-Peucker polyline simplification (pure Python)."""
    n = len(pts)
    if n <= 2 or tol <= 0:
        return pts
    tol_sq = tol * tol
    keep = bytearray(n)
    keep[0] = 1
    keep[n - 1] = 1
    stack = [(0, n - 1)]
    while stack:
        s, e = stack.pop()
        if e - s <= 1:
            continue
        ax, ay = pts[s][0], pts[s][1]
        bx, by = pts[e][0], pts[e][1]
        dx, dy = bx - ax, by - ay
        len_sq = dx * dx + dy * dy
        max_d = -1.0
        idx = -1
        for i in range(s + 1, e):
            px, py = pts[i][0], pts[i][1]
            if len_sq == 0.0:
                dsq = (px - ax) ** 2 + (py - ay) ** 2
            else:
                t = ((px - ax) * dx + (py - ay) * dy) / len_sq
                if t < 0.0:
                    cx, cy = ax, ay
                elif t > 1.0:
                    cx, cy = bx, by
                else:
                    cx, cy = ax + t * dx, ay + t * dy
                dsq = (px - cx) ** 2 + (py - cy) ** 2
            if dsq > max_d:
                max_d = dsq
                idx = i
        if max_d > tol_sq and idx != -1:
            keep[idx] = 1
            stack.append((s, idx))
            stack.append((idx, e))
    return [pts[i] for i in range(n) if keep[i]]


def _ring_area_deg2(ring: List[tuple]) -> float:
    """Shoelace area in square degrees for (lon, lat) rings."""
    if len(ring) < 3:
        return 0.0
    acc = 0.0
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i][0], ring[i][1]
        x2, y2 = ring[(i + 1) % n][0], ring[(i + 1) % n][1]
        acc += x1 * y2 - x2 * y1
    return abs(acc) * 0.5


def _sh_clip_edge(pts: List[tuple], inside_fn, intersect_fn) -> List[tuple]:
    if not pts:
        return []
    out: List[tuple] = []
    prev = pts[-1]
    prev_in = inside_fn(prev)
    for curr in pts:
        curr_in = inside_fn(curr)
        if curr_in:
            if not prev_in:
                out.append(intersect_fn(prev, curr))
            out.append(curr)
        elif prev_in:
            out.append(intersect_fn(prev, curr))
        prev = curr
        prev_in = curr_in
    return out


def _clip_ring_lonlat(ring: List[tuple], bbox: tuple) -> Optional[List[tuple]]:
    """Sutherland-Hodgman polygon clip for (lon, lat) rings to (min_lon, min_lat, max_lon, max_lat)."""
    min_lon, min_lat, max_lon, max_lat = bbox
    if not any(min_lon <= p[0] <= max_lon and min_lat <= p[1] <= max_lat for p in ring):
        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        if max(xs) < min_lon or min(xs) > max_lon or max(ys) < min_lat or min(ys) > max_lat:
            return None

    def ix_lon(a, b, lon):
        t = (lon - a[0]) / ((b[0] - a[0]) or 1e-12)
        return (lon, a[1] + t * (b[1] - a[1]))

    def ix_lat(a, b, lat):
        t = (lat - a[1]) / ((b[1] - a[1]) or 1e-12)
        return (a[0] + t * (b[0] - a[0]), lat)

    pts = _sh_clip_edge(ring, lambda p: p[0] >= min_lon, lambda a, b: ix_lon(a, b, min_lon))
    pts = _sh_clip_edge(pts, lambda p: p[0] <= max_lon, lambda a, b: ix_lon(a, b, max_lon))
    pts = _sh_clip_edge(pts, lambda p: p[1] >= min_lat, lambda a, b: ix_lat(a, b, min_lat))
    pts = _sh_clip_edge(pts, lambda p: p[1] <= max_lat, lambda a, b: ix_lat(a, b, max_lat))
    return pts if len(pts) >= 3 else None


def load_corridors(con: duckdb.DuckDBPyConnection, p_ae: str, p_voy: str, p_kin: str, p_ports: str) -> List[Dict[str, Any]]:
    """Load all 21 corridor_summary rows from gold/analytic_events with representative tracks."""
    rows = con.execute(f"""
        SELECT entity_key, label, metric_value, payload_json
        FROM read_parquet('{p_ae}')
        WHERE analytic_type = 'corridor_summary'
        ORDER BY metric_value DESC, entity_key ASC
    """).fetchall()

    port_coords = {
        r[0]: (float(r[1]), float(r[2]))
        for r in con.execute(f"SELECT port_id, lat, lon FROM read_parquet('{p_ports}')").fetchall()
        if r[1] is not None and r[2] is not None
    }

    # Pick one representative global_voyage_id per (origin_port_id, destination_port_id) (median distance)
    rep_rows = con.execute(f"""
        WITH ranked AS (
            SELECT origin_port_id, destination_port_id, global_voyage_id, imo, distance_nm,
                   ROW_NUMBER() OVER (
                       PARTITION BY origin_port_id, destination_port_id
                       ORDER BY distance_nm ASC, departure_utc ASC
                   ) AS rn,
                   COUNT(*) OVER (PARTITION BY origin_port_id, destination_port_id) AS cnt
            FROM read_parquet('{p_voy}')
            WHERE ping_count >= 2
        )
        SELECT origin_port_id, destination_port_id, global_voyage_id, imo
        FROM ranked
        WHERE rn = CAST((cnt + 1) / 2 AS BIGINT)
    """).fetchall()
    rep_map: Dict[tuple, tuple] = {(r[0], r[1]): (r[2], r[3]) for r in rep_rows}

    gvids = list({v[0] for v in rep_map.values() if v[0]})
    tracks: Dict[str, List[tuple]] = {g: [] for g in gvids}
    if gvids:
        in_sql = ",".join("'" + g.replace("'", "''") + "'" for g in gvids)
        t_rows = con.execute(f"""
            SELECT global_voyage_id, LAT, LON
            FROM read_parquet('{p_kin}')
            WHERE global_voyage_id IN ({in_sql})
            ORDER BY global_voyage_id, DateTime ASC
        """).fetchall()
        for tr in t_rows:
            tracks[tr[0]].append((float(tr[1]), float(tr[2])))

    corridors: List[Dict[str, Any]] = []
    for entity_key, label, metric_val, payload_str in rows:
        p = json.loads(payload_str) if isinstance(payload_str, str) else (payload_str or {})
        oid = p.get("origin_port_id") or ""
        did = p.get("destination_port_id") or ""
        rep_gvid, rep_imo = rep_map.get((oid, did), ("", ""))
        raw_t = tracks.get(rep_gvid, [])
        if len(raw_t) >= 2:
            step = max(1, len(raw_t) // 26)
            pts = [[round(pt[0], 4), round(pt[1], 4)] for pt in raw_t[::step]]
            last = [round(raw_t[-1][0], 4), round(raw_t[-1][1], 4)]
            if pts[-1] != last:
                pts.append(last)
        else:
            o_pt = port_coords.get(oid)
            d_pt = port_coords.get(did)
            pts = [[round(o_pt[0], 4), round(o_pt[1], 4)], [round(d_pt[0], 4), round(d_pt[1], 4)]] if (o_pt and d_pt) else []
        corridors.append({
            "key": entity_key,
            "label": label,
            "origin_id": oid,
            "dest_id": did,
            "origin": p.get("origin_port") or oid,
            "dest": p.get("destination_port") or did,
            "voyage_count": int(p.get("voyage_count") or metric_val or 0),
            "unique_vessels": int(p.get("unique_vessels") or 0),
            "total_nm": round(float(p.get("total_distance_nm") or 0.0), 1),
            "avg_nm": round(float(p.get("avg_distance_nm") or 0.0), 1),
            "avg_sog": round(float(p.get("avg_speed_kts") or 0.0), 1),
            "avg_dwell_h": round(float(p.get("avg_prior_dwell_hrs") or 0.0), 2),
            "rep_gvid": rep_gvid,
            "rep_imo": rep_imo,
            "pts": pts,
        })
    return corridors


def load_spata_cube(con: duckdb.DuckDBPyConnection, p_kin: str, imo_order: List[str]) -> Dict[str, Any]:
    """Build compact (h3_res7, hour, dow_mon0) aggregation cube for real-time client-side spatA DBSCAN."""
    # Map IMO -> bit position matching LAKE.vessels order
    bit_cases = " ".join(f"WHEN IMO = '{imo}' THEN {1 << idx}" for idx, imo in enumerate(imo_order))
    total_pings, min_dt, max_dt = con.execute(f"""
        SELECT COUNT(*), MIN(DateTime), MAX(DateTime) FROM read_parquet('{p_kin}')
    """).fetchone()

    # DuckDB EXTRACT(dow) returns 0=Sun..6=Sat; normalize to JS/ISO 0=Mon..6=Sun via (dow + 6) % 7
    agg_rows = con.execute(f"""
        SELECT
            h3_res7,
            EXTRACT(hour FROM DateTime)::INT AS hr,
            ((EXTRACT(dow FROM DateTime)::INT + 6) % 7)::INT AS dow_mon0,
            COUNT(*)::INT AS pings,
            BIT_OR(CASE {bit_cases} ELSE 0 END)::INT AS vmask,
            ROUND(SUM(COALESCE(calc_sog_kts, 0.0)) * 10)::INT AS sog10
        FROM read_parquet('{p_kin}')
        WHERE h3_res7 IS NOT NULL AND h3_res7 <> ''
        GROUP BY 1, 2, 3
        ORDER BY 1, 2, 3
    """).fetchall()

    vscale = 10000
    c7_idx: Dict[str, int] = {}
    c6_idx: Dict[str, int] = {}
    c7_cells: List[str] = []
    c7_lats: List[float] = []
    c7_lons: List[float] = []
    c7_verts: List[List[int]] = []
    c7_p6: List[int] = []
    c6_cells: List[str] = []
    c6_lats: List[float] = []
    c6_lons: List[float] = []
    c6_verts: List[List[int]] = []

    def get_c6(cell6: str) -> int:
        i6 = c6_idx.get(cell6)
        if i6 is not None:
            return i6
        i6 = len(c6_cells)
        c6_idx[cell6] = i6
        lat, lon = h3.cell_to_latlng(cell6)
        bnd = h3.cell_to_boundary(cell6)
        c6_cells.append(cell6)
        c6_lats.append(round(lat, 4))
        c6_lons.append(round(lon, 4))
        verts: List[int] = []
        for la, lo in bnd:
            verts.append(int(round(la * vscale)))
            verts.append(int(round(lo * vscale)))
        c6_verts.append(verts)
        return i6

    compact_rows: List[List[int]] = []
    for cell7, hr, dow_mon0, pings, vmask, sog10 in agg_rows:
        i7 = c7_idx.get(cell7)
        if i7 is None:
            i7 = len(c7_cells)
            c7_idx[cell7] = i7
            lat, lon = h3.cell_to_latlng(cell7)
            bnd = h3.cell_to_boundary(cell7)
            p6_cell = h3.cell_to_parent(cell7, 6)
            i6 = get_c6(p6_cell)
            c7_cells.append(cell7)
            c7_lats.append(round(lat, 4))
            c7_lons.append(round(lon, 4))
            verts = []
            for la, lo in bnd:
                verts.append(int(round(la * vscale)))
                verts.append(int(round(lo * vscale)))
            c7_verts.append(verts)
            c7_p6.append(i6)
        compact_rows.append([i7, int(hr), int(dow_mon0), int(pings), int(vmask), int(sog10)])

    return {
        "vscale": vscale,
        "total_pings": int(total_pings or 0),
        "date_range": f"{iso_utc(min_dt)[:10]} → {iso_utc(max_dt)[:10]}",
        "c7": {"cells": c7_cells, "lats": c7_lats, "lons": c7_lons, "verts": c7_verts, "p6": c7_p6},
        "c6": {"cells": c6_cells, "lats": c6_lats, "lons": c6_lons, "verts": c6_verts},
        "rows": compact_rows,
    }


def load_anomalies_and_health(
    con: duckdb.DuckDBPyConnection,
    p_kin: str,
    p_calls: str,
    p_vessels: str,
    p_il: str,
    p_voy: str,
    p_pa: str,
    p_ae: str,
    p_wpi: str,
) -> Dict[str, Any]:
    """Scan 62-day lakehouse for rule-based AIS anomalies, load legacy Gold JSON & JSD, and gather lake health."""
    anoms_62d: List[Dict[str, Any]] = []
    idx = 1

    # 1. DARK_AIS_GAP (HIGH): delta_time_s > 600s with previous ping coords via LAG()
    gap_rows = con.execute(f"""
        WITH lagged AS (
            SELECT Name, IMO, DateTime, LAT, LON, delta_time_s, delta_dist_nm,
                   calc_sog_kts, calc_cog_deg, h3_res8,
                   LAG(LAT) OVER (PARTITION BY vessel_id ORDER BY DateTime) AS prev_lat,
                   LAG(LON) OVER (PARTITION BY vessel_id ORDER BY DateTime) AS prev_lon,
                   LAG(DateTime) OVER (PARTITION BY vessel_id ORDER BY DateTime) AS prev_dt,
                   LAG(calc_sog_kts) OVER (PARTITION BY vessel_id ORDER BY DateTime) AS prev_sog,
                   LAG(calc_cog_deg) OVER (PARTITION BY vessel_id ORDER BY DateTime) AS prev_brg
            FROM read_parquet('{p_kin}')
        )
        SELECT Name, IMO, DateTime, LAT, LON, delta_time_s, delta_dist_nm,
               calc_sog_kts, calc_cog_deg, h3_res8, prev_lat, prev_lon, prev_dt, prev_sog, prev_brg
        FROM lagged
        WHERE delta_time_s > 600
        ORDER BY delta_time_s DESC
    """).fetchall()
    for r in gap_rows:
        mins = float(r[5] or 0.0) / 60.0
        dist_nm = float(r[6] or 0.0)
        anoms_62d.append({
            "id": f"LAKE-{idx:03d}",
            "type": "DARK_AIS_GAP",
            "severity": "HIGH",
            "vessel": r[0],
            "imo": r[1],
            "utc": iso_utc(r[2]),
            "lat": round(float(r[3]), 5),
            "lon": round(float(r[4]), 5),
            "prev_lat": round(float(r[10]), 5) if r[10] is not None else None,
            "prev_lon": round(float(r[11]), 5) if r[11] is not None else None,
            "prev_utc": iso_utc(r[12]) if r[12] is not None else None,
            "sog": round(float(r[13] if r[13] is not None else (r[7] or 12.0)), 1),
            "brg": round(float(r[14] if r[14] is not None else (r[8] or 0.0)) % 360.0, 1),
            "h3_res8": r[9] or "",
            "detail": f"AIS silence {mins:.1f} min across {dist_nm:.1f} NM (avg {float(r[7] or 0.0):.1f} kt)",
        })
        idx += 1

    # 2. IDENTITY_MULTIPLEXING (HIGH): (imo, date) with >= 10 pings at calc_sog_kts > 45
    mux_rows = con.execute(f"""
        SELECT IMO, Name, CAST(DateTime AS DATE) AS d,
               COUNT(*) AS ping_cnt,
               MIN(DateTime) AS t_start,
               MAX(DateTime) AS t_end,
               MAX(delta_dist_nm) AS max_jump_nm,
               AVG(LAT) AS c_lat,
               AVG(LON) AS c_lon,
               ANY_VALUE(h3_res8) AS h3_r8
        FROM read_parquet('{p_kin}')
        WHERE calc_sog_kts > 45
        GROUP BY 1, 2, 3
        HAVING COUNT(*) >= 10
        ORDER BY t_start ASC
    """).fetchall()
    mux_keys = {(r[0], str(r[2])) for r in mux_rows}
    for r in mux_rows:
        anoms_62d.append({
            "id": f"LAKE-{idx:03d}",
            "type": "IDENTITY_MULTIPLEXING",
            "severity": "HIGH",
            "vessel": r[1],
            "imo": r[0],
            "utc": iso_utc(r[4]),
            "lat": round(float(r[7]), 5),
            "lon": round(float(r[8]), 5),
            "prev_lat": None,
            "prev_lon": None,
            "prev_utc": iso_utc(r[5]),
            "sog": None,
            "brg": None,
            "h3_res8": r[9] or "",
            "detail": f"Dual-track burst: {int(r[3])} pings >45 kt ({iso_utc(r[4])[11:16]}–{iso_utc(r[5])[11:16]}Z, max jump {float(r[6] or 0):.1f} NM)",
        })
        idx += 1

    # 3. GNSS_SPOOFING (HIGH): isolated pings (non-multiplexing days) with calc_sog >= 100 & delta_dist >= 2 NM
    sp_rows = con.execute(f"""
        WITH lagged AS (
            SELECT Name, IMO, DateTime, CAST(DateTime AS DATE) AS d, LAT, LON,
                   delta_dist_nm, delta_time_s, calc_sog_kts, h3_res8,
                   LAG(LAT) OVER (PARTITION BY vessel_id ORDER BY DateTime) AS prev_lat,
                   LAG(LON) OVER (PARTITION BY vessel_id ORDER BY DateTime) AS prev_lon,
                   LAG(DateTime) OVER (PARTITION BY vessel_id ORDER BY DateTime) AS prev_dt
            FROM read_parquet('{p_kin}')
        )
        SELECT Name, IMO, DateTime, d, LAT, LON, delta_dist_nm, delta_time_s,
               calc_sog_kts, h3_res8, prev_lat, prev_lon, prev_dt
        FROM lagged
        WHERE calc_sog_kts >= 100 AND delta_dist_nm >= 2.0
        ORDER BY DateTime ASC
    """).fetchall()
    for r in sp_rows:
        if (r[1], str(r[3])) in mux_keys:
            continue
        anoms_62d.append({
            "id": f"LAKE-{idx:03d}",
            "type": "GNSS_SPOOFING",
            "severity": "HIGH",
            "vessel": r[0],
            "imo": r[1],
            "utc": iso_utc(r[2]),
            "lat": round(float(r[4]), 5),
            "lon": round(float(r[5]), 5),
            "prev_lat": round(float(r[10]), 5) if r[10] is not None else None,
            "prev_lon": round(float(r[11]), 5) if r[11] is not None else None,
            "prev_utc": iso_utc(r[12]) if r[12] is not None else None,
            "sog": round(float(r[8] or 0.0), 1),
            "brg": None,
            "h3_res8": r[9] or "",
            "detail": f"Impossible jump {float(r[6] or 0):.1f} NM in {float(r[7] or 0):.0f}s ({float(r[8] or 0):.0f} kt calc)",
        })
        idx += 1

    # 4. OFFSHORE_LOITERING (MEDIUM): UNRESOLVED_WPI single-visit stops
    lo_rows = con.execute(f"""
        WITH counts AS (
            SELECT port_id, COUNT(*) AS cnt FROM read_parquet('{p_calls}') GROUP BY 1
        )
        SELECT c.vessel_name, c.imo, c.port_id, c.arrival_utc, c.departure_utc,
               c.dwell_hrs, c.lat, c.lon, c.h3_res8, c.status_observed
        FROM read_parquet('{p_calls}') c
        JOIN counts k ON c.port_id = k.port_id
        WHERE c.port_match_status = 'UNRESOLVED_WPI' AND k.cnt = 1
        ORDER BY c.arrival_utc ASC
    """).fetchall()
    for r in lo_rows:
        anoms_62d.append({
            "id": f"LAKE-{idx:03d}",
            "type": "OFFSHORE_LOITERING",
            "severity": "MEDIUM",
            "vessel": r[0],
            "imo": r[1],
            "utc": iso_utc(r[3]),
            "lat": round(float(r[6]), 5),
            "lon": round(float(r[7]), 5),
            "prev_lat": None,
            "prev_lon": None,
            "prev_utc": iso_utc(r[4]),
            "sog": 0.0,
            "brg": None,
            "h3_res8": r[8] or "",
            "detail": f"Single-visit stop ({float(r[5] or 0):.2f}h dwell) at {r[2]}; reported Status={r[9]}",
        })
        idx += 1

    # Legacy Gold Anomalies JSON (86 rows)
    legacy_anoms: List[Dict[str, Any]] = []
    if LEGACY_ANOM_JSON.exists():
        raw_leg = json.loads(LEGACY_ANOM_JSON.read_text(encoding="utf-8"))
        for a in raw_leg:
            legacy_anoms.append({
                "id": a.get("anomaly_id", ""),
                "type": a.get("anomaly_type", "UNKNOWN"),
                "severity": a.get("severity", "MEDIUM"),
                "vessel": a.get("vessel_name", ""),
                "imo": a.get("imo", ""),
                "utc": a.get("detected_utc", ""),
                "lat": round(float(a["lat"]), 5) if a.get("lat") is not None else 0.0,
                "lon": round(float(a["lon"]), 5) if a.get("lon") is not None else 0.0,
                "prev_lat": None,
                "prev_lon": None,
                "zone": a.get("zone_name", ""),
                "h3_res8": a.get("h3_res8", ""),
                "detail": a.get("detail", ""),
            })

    # Corridor Predictability / JSD metrics
    jsd_metrics: Dict[str, Any] = {}
    if LEGACY_JSD_JSON.exists():
        jsd_metrics = json.loads(LEGACY_JSD_JSON.read_text(encoding="utf-8"))

    # Medallion lake health & silver/identity_links
    q_files = sorted(glob.glob(str(LAKE_DIR / "bronze/quarantine/part-*.parquet")))
    q_cnt = int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{q_files[-1].replace(chr(92), '/')}')").fetchone()[0]) if q_files else 0
    il_rows = con.execute(f"""
        SELECT imo, vessel_id, name, mmsi, first_seen_utc, last_seen_utc, ping_count
        FROM read_parquet('{p_il}')
        ORDER BY name ASC
    """).fetchall()
    identity_links = [{
        "imo": r[0],
        "vessel_id": str(r[1])[:12],
        "name": r[2],
        "mmsi": r[3] if r[3] is not None else "NULL",
        "first_seen": iso_utc(r[4])[:10],
        "last_seen": iso_utc(r[5])[:10],
        "pings": int(r[6] or 0),
    } for r in il_rows]

    health = {
        "raw_files": len(list(RAW_DIR.glob("*.csv"))),
        "bronze_pings": int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{p_kin}')").fetchone()[0]),
        "bronze_quarantine": q_cnt,
        "bronze_wpi": int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{p_wpi}')").fetchone()[0]),
        "silver_vessels": int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{p_vessels}')").fetchone()[0]),
        "silver_identity_links": len(identity_links),
        "silver_voyages": int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{p_voy}')").fetchone()[0]),
        "silver_port_calls": int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{p_calls}')").fetchone()[0]),
        "gold_port_analytics": int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{p_pa}')").fetchone()[0]),
        "gold_analytic_events": int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{p_ae}')").fetchone()[0]),
    }

    return {
        "anoms_62d": anoms_62d,
        "anoms_legacy": legacy_anoms,
        "jsd": jsd_metrics,
        "health": health,
        "identity_links": identity_links,
    }


def load_wpi_ports_and_global(con: duckdb.DuckDBPyConnection, p_wpi: str) -> Dict[str, Any]:
    """Load all 3,804 NGA WPI ports, precomputed H3 Res-3/4 density grids (no antimeridian wrap), and simplified global land."""
    rows = con.execute(f"""
        SELECT wpi_port_number, port_name, country, unlocode, harbor_size,
               lat, lon, radius_nm, shelter_afforded, heavy_swell_restriction,
               tide_restriction, pilotage_compulsory, tugs_assistance
        FROM read_parquet('{p_wpi}')
        WHERE lat IS NOT NULL AND lon IS NOT NULL
        ORDER BY harbor_size ASC, port_name ASC
    """).fetchall()

    ports: List[List[Any]] = []
    # [wpi_num, name, country, unlocode, size, lat, lon, radius_nm, shelter, swell, tide, pilotage, tugs]
    for r in rows:
        ports.append([
            str(r[0] or ""),
            str(r[1] or ""),
            str(r[2] or ""),
            str(r[3] or ""),
            str(r[4] or ""),
            round(float(r[5]), 4),
            round(float(r[6]), 4),
            round(float(r[7] or 1.5), 2),
            str(r[8] or "—"),
            str(r[9] or "—"),
            str(r[10] or "—"),
            str(r[11] or "—"),
            str(r[12] or "—"),
        ])

    def build_h3_density(res: int) -> List[List[Any]]:
        counts: Dict[str, int] = {}
        for p in ports:
            cid = h3.latlng_to_cell(p[5], p[6], res)
            counts[cid] = counts.get(cid, 0) + 1
        out: List[List[Any]] = []
        scale = 1000
        for cid, cnt in counts.items():
            bnd = h3.cell_to_boundary(cid)
            lons = [pt[1] for pt in bnd]
            if (max(lons) - min(lons)) > 180.0:
                continue  # skip antimeridian-wrapping cells to avoid horizontal streak lines
            verts: List[int] = []
            for la, lo in bnd:
                verts.append(int(round(la * scale)))
                verts.append(int(round(lo * scale)))
            out.append([cid, cnt, verts])
        out.sort(key=lambda x: x[1], reverse=True)
        return out

    h3_r3 = build_h3_density(3)
    h3_r4 = build_h3_density(4)

    # Simplified global landmass rings from Natural Earth 10m land
    global_land: List[List[List[float]]] = []
    land_fp = VECTOR_DIR / "natural_earth_10m" / "ne_10m_land.geojson"
    if land_fp.exists():
        gj = json.loads(land_fp.read_text(encoding="utf-8"))
        for feat in gj.get("features", []):
            geom = feat.get("geometry") or {}
            gtype = geom.get("type")
            coords = geom.get("coordinates") or []
            polys = [coords] if gtype == "Polygon" else (coords if gtype == "MultiPolygon" else [])
            for poly in polys:
                if not poly or not poly[0]:
                    continue
                ring = [(float(pt[0]), float(pt[1])) for pt in poly[0]]
                if _ring_area_deg2(ring) < 0.20:
                    continue
                simp = _dp_simplify(ring, 0.22)
                if len(simp) >= 4:
                    global_land.append([[round(pt[1], 2), round(pt[0], 2)] for pt in simp])

    return {
        "ports": ports,
        "h3_scale": 1000,
        "h3_r3": h3_r3,
        "h3_r4": h3_r4,
        "global_land": global_land,
    }


def load_vector_overlays() -> Dict[str, Any]:
    """Load clipped, simplified Bathymetry (200m/1000m/2000m) and Shipping Lanes from vector_globe/."""
    def load_bathy(filename: str, tol: float) -> List[List[List[float]]]:
        fp = VECTOR_DIR / "natural_earth_10m" / filename
        if not fp.exists():
            return []
        gj = json.loads(fp.read_text(encoding="utf-8"))
        out: List[List[List[float]]] = []
        for feat in gj.get("features", []):
            geom = feat.get("geometry") or {}
            gtype = geom.get("type")
            coords = geom.get("coordinates") or []
            polys = [coords] if gtype == "Polygon" else (coords if gtype == "MultiPolygon" else [])
            for poly in polys:
                if not poly or not poly[0]:
                    continue
                raw_ring = [(float(pt[0]), float(pt[1])) for pt in poly[0]]
                clipped = _clip_ring_lonlat(raw_ring, BATHY_AOI)
                if not clipped or _ring_area_deg2(clipped) < 0.05:
                    continue
                simp = _dp_simplify(clipped, tol)
                if len(simp) >= 3:
                    out.append([[round(pt[1], 3), round(pt[0], 3)] for pt in simp])
        return out

    def load_lanes(filename: str, tol: float) -> List[List[List[float]]]:
        fp = VECTOR_DIR / "shipping_lanes" / filename
        if not fp.exists():
            return []
        min_lon, min_lat, max_lon, max_lat = LANES_AOI
        gj = json.loads(fp.read_text(encoding="utf-8"))
        out: List[List[List[float]]] = []
        for feat in gj.get("features", []):
            geom = feat.get("geometry") or {}
            gtype = geom.get("type")
            coords = geom.get("coordinates") or []
            lines = [coords] if gtype == "LineString" else (coords if gtype == "MultiLineString" else [])
            for line in lines:
                seg: List[tuple] = []
                for pt in line:
                    lo, la = float(pt[0]), float(pt[1])
                    if min_lon <= lo <= max_lon and min_lat <= la <= max_lat:
                        seg.append((lo, la))
                    else:
                        if len(seg) >= 2:
                            simp = _dp_simplify(seg, tol)
                            out.append([[round(p[1], 3), round(p[0], 3)] for p in simp])
                        seg = []
                if len(seg) >= 2:
                    simp = _dp_simplify(seg, tol)
                    out.append([[round(p[1], 3), round(p[0], 3)] for p in simp])
        return out

    return {
        "bathy_200": load_bathy("ne_10m_bathymetry_K_200.geojson", 0.03),
        "bathy_1000": load_bathy("ne_10m_bathymetry_J_1000.geojson", 0.03),
        "bathy_2000": load_bathy("ne_10m_bathymetry_I_2000.geojson", 0.03),
        "lanes": load_lanes("shipping_lanes_global.geojson", 0.04),
    }


def main() -> None:
    """Assemble standalone zero-CDN ``maritime_radar_app.html``."""
    print("Loading 3-Tier Gap Cone payload from ais_gap_cone_r6.html...")
    r6_html = SRC_R6_HTML.read_text(encoding="utf-8")
    m = re.search(r"const DATA = (\{.*?\});\n", r6_html, re.S)
    if not m:
        raise RuntimeError("Failed to extract DATA from ais_gap_cone_r6.html")
    r6_data = json.loads(m.group(1))

    print("Loading real Medallion Parquet tables via DuckDB...")
    lake = load_lake_analytics()
    imo_order = [v["imo"] for v in lake["vessels"]]

    con = duckdb.connect()
    p_ae = latest_parquet("gold/analytic_events/part-*.parquet")
    p_voy = latest_parquet("silver/voyages/part-*.parquet")
    p_kin = latest_parquet("silver/kinematics/part-*.parquet")
    p_ports = latest_parquet("silver/ports/part-*.parquet")
    p_calls = latest_parquet("silver/port_calls/part-*.parquet")
    p_vessels = latest_parquet("silver/vessels/part-*.parquet")
    p_il = latest_parquet("silver/identity_links/part-*.parquet")
    p_pa = latest_parquet("gold/port_analytics/part-*.parquet")
    p_wpi = latest_parquet("bronze/wpi_ports/part-*.parquet")

    print("Loading Corridor Summary (21 O->D lanes)...")
    corridors = load_corridors(con, p_ae, p_voy, p_kin, p_ports)
    print("Loading spatA temporal H3 cube (62d silver/kinematics)...")
    spata = load_spata_cube(con, p_kin, imo_order)
    print("Scanning 62d AIS anomalies, legacy Gold alerts, JSD & lake health...")
    anom_health = load_anomalies_and_health(con, p_kin, p_calls, p_vessels, p_il, p_voy, p_pa, p_ae, p_wpi)
    print("Loading Reference WPI Ports (3,804) + H3 Res-3/4 density + global land...")
    wpi_data = load_wpi_ports_and_global(con, p_wpi)
    con.close()

    print("Loading clipped Bathymetry (200m/1000m/2000m) + Shipping Lanes...")
    overlays = load_vector_overlays()

    print(
        f"  Vessels: {len(lake['vessels'])} | Frames: {len(lake['replay_times'])} "
        f"| Voyages: {len(lake['voyages'])}/{lake['fleet_totals']['voyage_count']} "
        f"| Ports180d: {len(lake['ports'])} | Corridors: {len(corridors)} "
        f"| spatA C7: {len(spata['c7']['cells'])} ({len(spata['rows'])} rows) "
        f"| Anoms: {len(anom_health['anoms_62d'])} 62d + {len(anom_health['anoms_legacy'])} leg "
        f"| WPI: {len(wpi_data['ports'])} (r3={len(wpi_data['h3_r3'])}, r4={len(wpi_data['h3_r4'])}, gLand={len(wpi_data['global_land'])}) "
        f"| Overlays: b200={len(overlays['bathy_200'])}, b1k={len(overlays['bathy_1000'])}, b2k={len(overlays['bathy_2000'])}, lanes={len(overlays['lanes'])}"
    )

    pi_gaps = [
        ("PI-01", "Epic 1", "P0", "Live WebSocket / Sat-AIS Ingest", "Replays stored 24h silver/kinematics window; needs live Kafka/streaming feed."),
        ("PI-02", "Epic 1", "P0", "MVT / WebGL Basemap & 10k+ Clustering", "Inline GSHHG Canvas fits regional AOI (<1k ships); global zoom needs vector tiles & GPU clustering."),
        ("PI-03", "Epic 1", "P1", "Global AOI-Paginated H3 Markov Serving", "Embedded tables cover Korea Strait / Seto Inland Sea; partition Gold tables by H3 Res-3 parent."),
        ("PI-04", "Epic 2", "P2", "Vessel Photos, Specs & Ownership Enrichment", "Drawer shows AIS-derived identity only; join GT/DWT/LOA/owner registry by IMO."),
        ("PI-05", "Epic 2", "P1", "AIS Type-5 Static Fields (Dest / ETA / Draft / MMSI)", "10-col sample lacks MMSI/Draft/Dest/ETA; nullable schema already ready for 13+ col feeds."),
        ("PI-06", "Epic 2", "P2", "Full-Voyage ETA & Anchorage Queue Forecast", "Gap Cone predicts 15–180m silence windows; no end-to-end berth ETA or queue forecast yet."),
        ("PI-07", "Epic 3", "P1", "Simultaneous-Hull Port Accumulation (Decision 3)", "Parked post-MVP: needs 10-min concurrent COUNT(DISTINCT imo) + hull sums insured."),
        ("PI-08", "Epic 3", "P1", "Insurability Triage (RED/AMBER/GREEN) & STS / Draft Rules", "Rule-based anomalies (gaps/spoof/mux/loiter) are live; still needs Decision 4 scoring, draft deltas & STS/JWC geofences."),
        ("PI-09", "Epic 3", "P2", "Multi-MMSI Identity Churn Timeline UI", "silver/identity_links counts & checksum flags are live in Lake Health; still needs timeline UI for multi-MMSI feeds."),
        ("PI-10", "Epic 4", "P2", "Live Weather, Wind, Wave & Current Overlay", "No metocean raster/barb overlay or drift vector input to computeDR6 yet."),
        ("PI-11", "Epic 4", "P2", "Licensed S-57 / S-101 ENC Soundings, TSS & UKC Check", "Static NE 200/1000/2000m bathymetry & shipping fairways are live; still needs official ENC depths, TSS & Draft UKC warnings."),
        ("PI-12", "Epic 4", "P1", "Watchlists, Alert Rules & Deep-Link Sharing", "No persisted geofence watchlists, notifications, or shareable URL parameters."),
        ("PI-13", "Epic 4", "P1", "Foundry Action Writeback for UNRESOLVED Berths", "5 unmapped berths (e.g., Jeju, Hitakatsu) need steward Action UI to assign canonical names."),
    ]

    bundle = {
        "r6": r6_data,
        "lake": lake,
        "corridors": corridors,
        "spata": spata,
        "anom_health": anom_health,
        "wpi": wpi_data,
        "overlays": overlays,
        "pi_gaps": pi_gaps,
    }
    pjson = json.dumps(bundle, separators=(",", ":"))
    html_out = HTML_TEMPLATE.replace("__RADAR_BUNDLE__", pjson)
    OUT_HTML.write_text(html_out, encoding="utf-8")
    print(f"Wrote {OUT_HTML} ({OUT_HTML.stat().st_size / 1024 / 1024:.2f} MB)")


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="color-scheme" content="dark light" />
  <title>Maritime Radar &amp; Analytics Command — Unified Foundry Prototype</title>
  <style>
    :root {
      color-scheme: dark;
      --bg-canvas: #0b101b;
      --bg-sidebar: #0e1422;
      --bg-surface: #131b2d;
      --bg-elevated: #19243b;
      --bg-subtle: rgba(255, 255, 255, 0.04);
      --border-subtle: rgba(255, 255, 255, 0.10);
      --border-strong: rgba(255, 255, 255, 0.22);
      --text-primary: #f1f5f9;
      --text-secondary: #a8b5cc;
      --text-muted: #7685a3;
      --brand-primary: #f5b963;
      --brand-light: rgba(245, 185, 99, 0.14);
      --accent-cyan: #22d3ee;
      --accent-violet: #a78bfa;
      --accent-blue: #38bdf8;
      --accent-green: #4ade80;
      --accent-red: #f87171;
      --type60: #22d3ee;
      --type40: #f59e0b;
      --idle-col: #94a3b8;
      --map-sea: #0a1220;
      --map-land: #172235;
      --map-coast: rgba(148, 163, 184, 0.30);
      --map-grid: rgba(56, 189, 248, 0.08);
      --sidebar-w: 232px;
      --font-sans: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
      --font-mono: ui-monospace, "Cascadia Mono", "SFMono-Regular", Menlo, Consolas, monospace;
      scrollbar-color: #334155 #0e1422;
    }
    body[data-theme="chart"] {
      color-scheme: light;
      --bg-canvas: #dceaf5;
      --bg-sidebar: #0f2942;
      --bg-surface: #fbf8ef;
      --bg-elevated: #f1ead6;
      --bg-subtle: rgba(15, 41, 66, 0.05);
      --border-subtle: rgba(15, 41, 66, 0.15);
      --border-strong: rgba(15, 41, 66, 0.30);
      --text-primary: #0f2942;
      --text-secondary: #375068;
      --text-muted: #5c7187;
      --map-sea: #cce2f2;
      --map-land: #ede4c8;
      --map-coast: #7c6b4d;
      --map-grid: rgba(15, 41, 66, 0.10);
      --type60: #0284c7;
      --type40: #d97706;
      --idle-col: #64748b;
    }

    *, *::before, *::after { box-sizing: border-box; }
    html, body {
      margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden;
      background: var(--bg-canvas); color: var(--text-primary);
      font-family: var(--font-sans); font-size: 12.6px; line-height: 1.4;
      accent-color: var(--brand-primary);
    }

    .app-shell { display: flex; width: 100%; height: 100%; overflow: hidden; }

    /* Solid grounded left decision rail */
    .sidebar {
      flex: 0 0 var(--sidebar-w); width: var(--sidebar-w); height: 100%;
      margin: 0; border-radius: 0; background: var(--bg-sidebar);
      border-right: 1px solid rgba(255, 255, 255, 0.12);
      display: flex; flex-direction: column; z-index: 30; color: #f8fafc;
    }
    .side-head { padding: 12px 14px 10px; border-bottom: 1px solid rgba(255, 255, 255, 0.11); }
    .side-kicker {
      font-family: var(--font-mono); font-size: 9px; font-weight: 700;
      letter-spacing: 0.11em; text-transform: uppercase; color: var(--brand-primary);
    }
    .side-title { margin: 3px 0 0; font-size: 15.5px; font-weight: 700; letter-spacing: -0.02em; color: #fff; }
    .side-sub { margin: 2px 0 0; font-size: 10px; color: #94a3b8; }

    .side-nav { flex: 1 1 auto; overflow-y: auto; padding: 8px 10px; display: flex; flex-direction: column; gap: 4px; }
    .nav-lbl {
      font-family: var(--font-mono); font-size: 8.6px; font-weight: 700;
      letter-spacing: 0.08em; text-transform: uppercase; color: #7e93ad; padding: 5px 4px 1px;
    }
    .sidebar-nav-item {
      --item-accent-color: #f5b963;
      position: relative; display: flex; align-items: center; gap: 8px; width: 100%;
      padding: 6px 8px; text-align: left;
      background: rgba(255, 255, 255, 0.04); border: 1px solid rgba(255, 255, 255, 0.10);
      border-radius: 7px; color: #f1f5f9; cursor: pointer;
      transform: translateX(0);
      transition: transform 0.24s cubic-bezier(0.16, 1, 0.3, 1),
                  box-shadow 0.24s ease, border-color 0.24s ease, background-color 0.24s ease;
    }
    .sidebar-nav-item:hover {
      transform: translateX(6px); background: rgba(255, 255, 255, 0.09);
      border-color: var(--item-accent-color);
      box-shadow: 0 6px 20px -2px rgba(245, 185, 99, 0.22);
    }
    .sidebar-nav-item.active {
      transform: translateX(4px); background: rgba(245, 185, 99, 0.16);
      border-color: var(--item-accent-color);
    }
    .sidebar-nav-item.active:hover { transform: translateX(8px); }
    .sidebar-nav-item:focus-visible { outline: 2px solid var(--accent-blue); outline-offset: 2px; }
    .item-icon-box {
      width: 26px; height: 26px; border-radius: 6px;
      border: 1px solid rgba(255, 255, 255, 0.20); background: rgba(255, 255, 255, 0.06);
      display: flex; align-items: center; justify-content: center;
      font-family: var(--font-mono); font-size: 9.8px; font-weight: 700; flex-shrink: 0;
      transition: transform 0.24s cubic-bezier(0.16, 1, 0.3, 1), box-shadow 0.24s ease;
    }
    .sidebar-nav-item:hover .item-icon-box {
      transform: scale(1.1) rotate(1deg); box-shadow: 0 0 12px var(--item-accent-color);
    }
    .sidebar-nav-item.active .item-icon-box {
      background: var(--item-accent-color); border-color: var(--item-accent-color); color: #0c101d;
    }
    .item-body { min-width: 0; flex: 1 1 auto; }
    .item-title { font-size: 11.6px; font-weight: 700; color: #fff; line-height: 1.2; }
    .item-meta { font-size: 9.6px; color: #9fb0c8; margin-top: 2px; line-height: 1.2; }

    .side-foot {
      padding: 11px 12px; border-top: 1px solid rgba(255, 255, 255, 0.11);
      display: flex; flex-direction: column; gap: 7px;
    }
    .pi-btn {
      width: 100%; padding: 7px 10px; border-radius: 6px;
      border: 1px solid rgba(56, 189, 248, 0.45); background: rgba(56, 189, 248, 0.12);
      color: #bae6fd; font-family: var(--font-mono); font-size: 10.2px; font-weight: 700;
      cursor: pointer; text-align: left; display: flex; justify-content: space-between; align-items: center;
    }
    .pi-btn:hover { background: rgba(56, 189, 248, 0.22); color: #fff; }
    .dev-link {
      width: 100%; padding: 6px 10px; border-radius: 6px; text-decoration: none;
      border: 1px dashed rgba(245, 185, 99, 0.38); background: rgba(245, 185, 99, 0.08);
      color: #fde6b8; font-family: var(--font-mono); font-size: 9.8px; font-weight: 700;
      display: flex; justify-content: space-between; align-items: center;
    }
    .dev-link:hover { background: rgba(245, 185, 99, 0.18); color: #fff; border-style: solid; }
    .dev-badge { font-size: 8.6px; padding: 1px 4px; border-radius: 3px; background: rgba(245, 185, 99, 0.24); color: #f5b963; }
    .side-status { font-family: var(--font-mono); font-size: 8.9px; color: #8da2bd; }

    /* Main Map Stage */
    .main-area { position: relative; flex: 1 1 auto; min-width: 0; height: 100%; overflow: hidden; }
    canvas#radarCanvas { display: block; width: 100%; height: 100%; cursor: grab; }
    canvas#radarCanvas:active { cursor: grabbing; }

    /* Floating FR24 / MarineTraffic Top Search & Filter Bar */
    .float-top {
      position: absolute; top: 12px; left: 12px; right: 12px;
      display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px;
      pointer-events: none; z-index: 15;
    }
    .search-cluster {
      pointer-events: auto; display: flex; align-items: center; gap: 6px; flex-wrap: wrap;
      background: var(--bg-surface); border: 1px solid var(--border-strong);
      border-radius: 8px; padding: 6px 9px; box-shadow: 0 10px 28px rgba(0, 0, 0, 0.32);
    }
    .search-input {
      width: 195px; padding: 4px 8px; border-radius: 5px;
      border: 1px solid var(--border-subtle); background: var(--bg-subtle);
      color: var(--text-primary); font-family: var(--font-sans); font-size: 11.4px;
    }
    .search-input::placeholder { color: var(--text-muted); }
    .chip-btn {
      padding: 4px 8px; border-radius: 5px; font-family: var(--font-mono); font-size: 9.8px; font-weight: 700;
      border: 1px solid var(--border-subtle); background: var(--bg-subtle); color: var(--text-secondary); cursor: pointer;
    }
    .chip-btn:hover { border-color: var(--brand-primary); color: var(--text-primary); }
    .chip-btn.active { background: var(--brand-primary); border-color: var(--brand-primary); color: #0c101d; }

    .right-tools {
      pointer-events: auto; display: flex; align-items: center; gap: 5px; flex-wrap: wrap;
    }
    .tool-pill {
      padding: 5px 9px; border-radius: 6px; font-family: var(--font-mono); font-size: 9.9px; font-weight: 700;
      background: var(--bg-surface); border: 1px solid var(--border-strong); color: var(--text-primary);
      cursor: pointer; box-shadow: 0 6px 18px rgba(0, 0, 0, 0.24);
    }
    .tool-pill:hover { border-color: var(--brand-primary); }
    .tool-pill.active { border-color: var(--accent-cyan); color: var(--accent-cyan); }
    .scope-chip {
      padding: 5px 10px; border-radius: 999px; font-family: var(--font-mono); font-size: 9.8px; font-weight: 700;
      background: var(--bg-surface); border: 1px solid var(--brand-primary); color: var(--text-primary);
      box-shadow: 0 6px 18px rgba(0, 0, 0, 0.24);
    }

    /* Docked Right Context Drawer (FR24 / MT inspection + mode controls) */
    .context-drawer {
      position: absolute; top: 62px; right: 12px; bottom: 72px; width: 326px; z-index: 16;
      background: var(--bg-surface); border: 1px solid var(--border-strong);
      border-radius: 9px; box-shadow: 0 16px 40px rgba(0, 0, 0, 0.40);
      display: flex; flex-direction: column; overflow: hidden;
    }
    .context-drawer.hidden { display: none; }
    .drawer-head {
      padding: 11px 13px; border-bottom: 1px solid var(--border-subtle);
      display: flex; justify-content: space-between; align-items: flex-start; gap: 8px;
    }
    .d-kicker {
      font-family: var(--font-mono); font-size: 9.2px; font-weight: 700;
      letter-spacing: 0.08em; text-transform: uppercase; color: var(--brand-primary);
    }
    .d-title { font-size: 15px; font-weight: 700; margin-top: 2px; line-height: 1.2; }
    .d-sub { font-size: 10.6px; color: var(--text-secondary); margin-top: 2px; }
    .icon-close {
      width: 22px; height: 22px; border-radius: 5px; border: 1px solid var(--border-subtle);
      background: var(--bg-subtle); color: var(--text-secondary); cursor: pointer; font-size: 12px; padding: 0;
    }
    .icon-close:hover { border-color: var(--brand-primary); color: var(--text-primary); }
    .drawer-body {
      flex: 1 1 auto; overflow-y: auto; padding: 12px 13px;
      display: flex; flex-direction: column; gap: 11px;
    }

    /* Bottom FR24 Playback Bar */
    .playback-bar {
      position: absolute; left: 12px; right: 12px; bottom: 12px; z-index: 15;
      background: var(--bg-surface); border: 1px solid var(--border-strong);
      border-radius: 8px; padding: 8px 12px; box-shadow: 0 10px 28px rgba(0, 0, 0, 0.36);
      display: flex; align-items: center; gap: 10px;
    }
    .playback-bar.hidden { display: none; }
    .utc-clock {
      font-family: var(--font-mono); font-size: 11px; font-weight: 700; color: var(--brand-primary);
      white-space: nowrap; min-width: 156px;
    }

    /* Floating Free Pin Sandbox Card (Gap Cone) */
    .free-pin-bar {
      position: absolute; left: 12px; bottom: 12px; width: 296px; z-index: 18;
      display: none; flex-direction: column; gap: 6px; padding: 10px 12px; border-radius: 8px;
      background: var(--bg-surface); border: 1px solid var(--accent-blue);
      box-shadow: 0 12px 32px rgba(0, 0, 0, 0.45);
    }
    .free-pin-bar.open { display: flex; }
    .compass-row { display: grid; grid-template-columns: repeat(8, 1fr); gap: 3px; }
    .compass-btn {
      padding: 3px 0; border-radius: 4px; border: 1px solid var(--border-subtle);
      background: var(--bg-subtle); color: var(--text-secondary);
      font-family: var(--font-mono); font-size: 9.2px; font-weight: 700; cursor: pointer;
    }
    .compass-btn.active { background: var(--accent-blue); border-color: var(--accent-blue); color: #0c101d; }

    /* Shared micro UI */
    .kpi-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 7px; }
    .kpi-card {
      padding: 7px 9px; border-radius: 6px;
      background: var(--bg-subtle); border: 1px solid var(--border-subtle);
    }
    .kpi-v { font-family: var(--font-mono); font-size: 14px; font-weight: 700; }
    .kpi-l { font-size: 9.4px; color: var(--text-muted); margin-top: 1px; }

    .cred-bar {
      height: 9px; width: 100%; border-radius: 999px; overflow: hidden;
      display: flex; background: rgba(128, 128, 128, 0.22); border: 1px solid var(--border-subtle);
    }
    .cb-imo { background: #f5b963; transition: width 0.22s ease; }
    .cb-type { background: #a78bfa; transition: width 0.22s ease; }
    .cb-dr { background: #38bdf8; transition: width 0.22s ease; }
    .cred-legend { display: flex; justify-content: space-between; font-family: var(--font-mono); font-size: 9.8px; color: var(--text-secondary); }

    .seg-group { display: grid; grid-template-columns: 1fr 1fr; gap: 4px; }
    .seg-group.c3 { grid-template-columns: repeat(3, 1fr); }
    .seg-btn {
      padding: 4px 6px; border-radius: 5px; font-size: 10.4px; font-weight: 600;
      border: 1px solid var(--border-subtle); background: var(--bg-subtle); color: var(--text-secondary); cursor: pointer;
    }
    .seg-btn.active { background: var(--brand-primary); border-color: var(--brand-primary); color: #0c101d; }

    .toggle-row {
      display: flex; align-items: center; justify-content: space-between; gap: 6px;
      font-size: 11px; color: var(--text-secondary); cursor: pointer;
    }
    .toggle-row.is-empty { opacity: 0.45; }
    .swatch { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; vertical-align: middle; }
    .cnt-tag { font-family: var(--font-mono); font-size: 9.4px; color: var(--text-muted); margin-left: auto; }

    .list-stack { display: flex; flex-direction: column; gap: 5px; }
    .row-btn {
      display: flex; justify-content: space-between; align-items: center; gap: 6px; width: 100%;
      padding: 6px 8px; text-align: left; border-radius: 6px;
      border: 1px solid var(--border-subtle); background: var(--bg-subtle); color: var(--text-primary);
      cursor: pointer; font-size: 10.8px;
    }
    .row-btn:hover { border-color: var(--brand-primary); }
    .row-btn.active { background: var(--brand-light); border-color: var(--brand-primary); font-weight: 700; }
    .row-meta { font-family: var(--font-mono); font-size: 9.5px; color: var(--text-muted); }

    .cta-btn {
      padding: 6px 9px; border-radius: 6px; font-size: 10.8px; font-weight: 700;
      border: 1px solid var(--brand-primary); background: var(--brand-light);
      color: var(--text-primary); cursor: pointer;
    }
    .cta-btn:hover { background: var(--brand-primary); color: #0c101d; }

    .mini-table { width: 100%; border-collapse: collapse; font-family: var(--font-mono); font-size: 9.5px; }
    .mini-table th, .mini-table td {
      padding: 3px 4px; border-bottom: 1px solid var(--border-subtle); text-align: left;
    }
    .mini-table th { color: var(--text-muted); }

    .pill-ok { display: inline-block; padding: 1px 6px; border-radius: 999px; font-family: var(--font-mono); font-size: 9px; font-weight: 700; background: rgba(74, 222, 128, 0.16); color: #4ade80; border: 1px solid rgba(74, 222, 128, 0.4); }
    .pill-warn { display: inline-block; padding: 1px 6px; border-radius: 999px; font-family: var(--font-mono); font-size: 9px; font-weight: 700; background: rgba(245, 158, 11, 0.16); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.4); }
    .pill-hi { display: inline-block; padding: 1px 6px; border-radius: 999px; font-family: var(--font-mono); font-size: 9px; font-weight: 700; background: rgba(248, 113, 113, 0.18); color: #f87171; border: 1px solid rgba(248, 113, 113, 0.45); }
    .day-row { display: grid; grid-template-columns: repeat(7, 1fr); gap: 3px; }
    .day-pill {
      padding: 4px 0; border-radius: 4px; border: 1px solid var(--border-subtle);
      background: var(--bg-subtle); color: var(--text-secondary);
      font-family: var(--font-mono); font-size: 9.4px; font-weight: 700; cursor: pointer;
    }
    .day-pill.active { background: #ec4899; border-color: #ec4899; color: #fff; }
    .tier-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 4px; }
    .tier-box {
      padding: 5px 5px; border-radius: 5px; background: var(--bg-subtle); border: 1px solid var(--border-subtle);
      text-align: center; font-family: var(--font-mono);
    }
    .tier-box .tv { font-size: 11px; font-weight: 700; color: var(--text-primary); }
    .tier-box .tl { font-size: 8.2px; color: var(--text-muted); text-transform: uppercase; margin-top: 1px; }
    .drawer-search {
      width: 100%; padding: 5px 8px; border-radius: 5px;
      border: 1px solid var(--border-subtle); background: var(--bg-subtle);
      color: var(--text-primary); font-family: var(--font-sans); font-size: 11.2px;
    }
    .legend-pill {
      position: absolute; left: 12px; bottom: 12px; z-index: 14; display: none;
      align-items: center; gap: 10px; flex-wrap: wrap; max-width: calc(100% - 360px);
      padding: 6px 10px; border-radius: 7px; font-family: var(--font-mono); font-size: 9.4px;
      background: var(--bg-surface); border: 1px solid var(--border-strong); color: var(--text-secondary);
      box-shadow: 0 8px 22px rgba(0, 0, 0, 0.28);
    }
    .legend-pill.open { display: flex; }
    .lg-item { display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; }
    .lg-dot { display: inline-block; width: 9px; height: 9px; border-radius: 2px; }
    .anom-card {
      padding: 8px 9px; border-radius: 6px;
      background: var(--bg-subtle); border: 1px solid var(--border-strong);
      display: flex; flex-direction: column; gap: 5px;
    }

    /* Accessible native range slider (Modern Web Guidance) */
    input[type="range"] {
      --slider-track-size: 0.32rem; --slider-thumb-size: 0.92rem;
      --slider-track-color: rgba(148, 163, 184, 0.32); --slider-fill-color: #f5b963; --slider-thumb-color: #f8fafc;
      --attr-min: attr(min type(<number>), 0); --attr-max: attr(max type(<number>), 100);
      --control-value: attr(value type(<number>), 50);
      --slider-progress: calc(progress(var(--control-value), var(--attr-min), var(--attr-max)) * 100%);
      appearance: none; inline-size: 100%; block-size: 1.5rem; margin: 0; padding: 0; border: 0; background: transparent; cursor: pointer;
    }
    @supports not (opacity: progress(1, 0, 100)) {
      input[type="range"] { --slider-progress: calc((var(--control-value) - var(--attr-min)) / (var(--attr-max) - var(--attr-min)) * 100%); }
    }
    input[type="range"]::-webkit-slider-runnable-track {
      block-size: var(--slider-track-size); border-radius: 999px;
      background: linear-gradient(to right, var(--slider-fill-color) var(--slider-progress), var(--slider-track-color) var(--slider-progress));
    }
    input[type="range"]::-webkit-slider-thumb {
      -webkit-appearance: none; appearance: none; inline-size: var(--slider-thumb-size); block-size: var(--slider-thumb-size);
      margin-block-start: calc((var(--slider-track-size) - var(--slider-thumb-size)) / 2);
      border: 2px solid var(--slider-fill-color); border-radius: 50%; background: var(--slider-thumb-color);
    }
    input[type="range"]::-moz-range-track { block-size: var(--slider-track-size); border-radius: 999px; background: var(--slider-track-color); }
    input[type="range"]::-moz-range-progress { block-size: var(--slider-track-size); border-radius: 999px; background: var(--slider-fill-color); }
    input[type="range"]::-moz-range-thumb { inline-size: var(--slider-thumb-size); block-size: var(--slider-thumb-size); border: 2px solid var(--slider-fill-color); border-radius: 50%; background: var(--slider-thumb-color); }
    input[type="range"]:focus-visible { outline: 2px solid var(--accent-blue); outline-offset: 2px; }

    /* Tooltip & Toast */
    .hex-tooltip {
      position: absolute; pointer-events: none; display: none; z-index: 25;
      padding: 7px 10px; border-radius: 6px; background: rgba(12, 16, 29, 0.96);
      border: 1px solid rgba(255, 255, 255, 0.28); color: #f1f5f9;
      font-family: var(--font-mono); font-size: 10px; min-width: 196px; box-shadow: 0 10px 26px rgba(0, 0, 0, 0.5);
    }
    .map-toast {
      position: absolute; top: 62px; left: 50%; transform: translateX(-50%);
      padding: 6px 12px; border-radius: 999px; pointer-events: none; z-index: 30;
      background: rgba(12, 16, 29, 0.95); border: 1px solid rgba(245, 185, 99, 0.5);
      color: #fde6b8; font-family: var(--font-mono); font-size: 10.2px; opacity: 0; transition: opacity 0.2s ease;
    }
    .map-toast.show { opacity: 1; }

    /* Native PI Planning Backlog Dialog */
    dialog#piDialog {
      width: min(860px, 92vw); max-height: 86vh; border-radius: 10px;
      border: 1px solid var(--border-strong); background: var(--bg-surface); color: var(--text-primary);
      padding: 0; box-shadow: 0 24px 64px rgba(0, 0, 0, 0.65);
    }
    dialog#piDialog::backdrop { background: rgba(5, 9, 16, 0.72); backdrop-filter: blur(3px); }
    .dlg-head {
      padding: 14px 18px; border-bottom: 1px solid var(--border-subtle);
      display: flex; justify-content: space-between; align-items: center;
    }
    .dlg-body { padding: 14px 18px 18px; overflow-y: auto; max-height: calc(86vh - 60px); }
    .pi-table { width: 100%; border-collapse: collapse; font-size: 11px; }
    .pi-table th, .pi-table td { border-bottom: 1px solid var(--border-subtle); padding: 6px 7px; text-align: left; vertical-align: top; }
    .pi-table th { font-family: var(--font-mono); font-size: 9.8px; color: var(--text-muted); text-transform: uppercase; }
    .p0 { color: #f87171; font-weight: 700; font-family: var(--font-mono); }
    .p1 { color: #f5b963; font-weight: 700; font-family: var(--font-mono); }
    .p2 { color: #38bdf8; font-weight: 700; font-family: var(--font-mono); }
  </style>
</head>
<body data-theme="dark">
  <div class="app-shell">
    <!-- Grounded solid left rail: strictly ONE decision per app -->
    <aside class="sidebar" aria-label="Maritime decision apps">
      <div class="side-head">
        <div class="side-kicker">Maritime Radar · Foundry</div>
        <h1 class="side-title">Decision Command</h1>
        <p class="side-sub">Real analytics only · 1 app = 1 decision</p>
      </div>

      <nav class="side-nav" role="tablist" aria-label="Single-decision apps">
        <div class="nav-lbl">Live &amp; Prediction</div>
        <button type="button" class="sidebar-nav-item active" role="tab" aria-selected="true" data-app="radar" style="--item-accent-color:#22d3ee;">
          <div class="item-icon-box">LF</div>
          <div class="item-body">
            <div class="item-title">Live Fleet Radar</div>
            <div class="item-meta">Where is every ship now?</div>
          </div>
        </button>
        <button type="button" class="sidebar-nav-item" role="tab" aria-selected="false" data-app="cone" style="--item-accent-color:#f5b963;">
          <div class="item-icon-box">GC</div>
          <div class="item-body">
            <div class="item-title">3-Tier Gap Cone</div>
            <div class="item-meta">If silent, where is it?</div>
          </div>
        </button>

        <div class="nav-lbl">Historical &amp; Exposure</div>
        <button type="button" class="sidebar-nav-item" role="tab" aria-selected="false" data-app="voyage" style="--item-accent-color:#a78bfa;">
          <div class="item-icon-box">VH</div>
          <div class="item-body">
            <div class="item-title">Voyage History</div>
            <div class="item-meta">Audit one voyage &amp; stops</div>
          </div>
        </button>
        <button type="button" class="sidebar-nav-item" role="tab" aria-selected="false" data-app="corridors" style="--item-accent-color:#38bdf8;">
          <div class="item-icon-box">CS</div>
          <div class="item-body">
            <div class="item-title">Corridor Summary</div>
            <div class="item-meta">Which lanes drive volume?</div>
          </div>
        </button>
        <button type="button" class="sidebar-nav-item" role="tab" aria-selected="false" data-app="ports" style="--item-accent-color:#4ade80;">
          <div class="item-icon-box">PA</div>
          <div class="item-body">
            <div class="item-title">Port Analytics (180d)</div>
            <div class="item-meta">Where is dwell/exposure?</div>
          </div>
        </button>

        <div class="nav-lbl">Spatial &amp; Compliance</div>
        <button type="button" class="sidebar-nav-item" role="tab" aria-selected="false" data-app="spata" style="--item-accent-color:#ec4899;">
          <div class="item-icon-box">SP</div>
          <div class="item-body">
            <div class="item-title">spatA Density &amp; DBSCAN</div>
            <div class="item-meta">Where/when do ships cluster?</div>
          </div>
        </button>
        <button type="button" class="sidebar-nav-item" role="tab" aria-selected="false" data-app="anomalies" style="--item-accent-color:#f87171;">
          <div class="item-icon-box">AN</div>
          <div class="item-body">
            <div class="item-title">Anomalies &amp; Lake Health</div>
            <div class="item-meta">Which AIS alerts need review?</div>
          </div>
        </button>
        <button type="button" class="sidebar-nav-item" role="tab" aria-selected="false" data-app="wpi" style="--item-accent-color:#fbbf24;">
          <div class="item-icon-box">WP</div>
          <div class="item-body">
            <div class="item-title">Reference WPI Ports</div>
            <div class="item-meta">Browse 3,804 NGA geofences</div>
          </div>
        </button>
      </nav>

      <footer class="side-foot">
        <button type="button" class="pi-btn" id="openPiBtn">
          <span>PI Planning Gaps</span>
          <span>13 items ↗</span>
        </button>
        <a class="dev-link" href="../route.html" target="_blank" rel="noopener">
          <span>Route Studio (VIS-06)</span>
          <span class="dev-badge">DEV ↗</span>
        </a>
        <div class="side-status" id="sideTotals">6 ships · 480 voyages · 21 lanes · 3,804 WPI</div>
      </footer>
    </aside>

    <!-- Main Map Viewport -->
    <main class="main-area" id="mainArea">
      <canvas id="radarCanvas" aria-label="Unified maritime radar map"></canvas>

      <!-- Floating Top Search, Filters & Map Tools (FR24 / MarineTraffic pattern) -->
      <div class="float-top">
        <div class="search-cluster" id="radarControlsBar">
          <input type="search" class="search-input" id="searchInput" placeholder="Search vessel, IMO, or port…" aria-label="Search vessel, IMO, or port" />
          <button type="button" class="chip-btn active" data-filter="all">All (6)</button>
          <button type="button" class="chip-btn" data-filter="moving">Moving</button>
          <button type="button" class="chip-btn" data-filter="idle">In Port</button>
          <button type="button" class="chip-btn" data-filter="type60">Type 60</button>
          <button type="button" class="chip-btn" data-filter="type40">Type 40</button>
        </div>
        <div class="scope-chip" id="scopeChip" style="display:none;">Scoped Vectors: --</div>

        <div class="right-tools">
          <button type="button" class="tool-pill" id="btnToggleBathy">Bathymetry</button>
          <button type="button" class="tool-pill" id="btnToggleLanes">Lanes</button>
          <button type="button" class="tool-pill active" id="btnTogglePorts">Ports</button>
          <button type="button" class="tool-pill active" id="btnToggleTrails">Trails</button>
          <button type="button" class="tool-pill" id="btnToggleTheme">Daylight Chart</button>
          <button type="button" class="tool-pill" id="btnFitView">Fit</button>
          <button type="button" class="tool-pill" id="btnZoomIn">+</button>
          <button type="button" class="tool-pill" id="btnZoomOut">−</button>
        </div>
      </div>

      <div class="map-toast" id="mapToast" role="status" aria-live="polite"></div>
      <div class="hex-tooltip" id="hexTooltip"></div>
      <div class="legend-pill" id="legendPill" aria-live="polite"></div>

      <!-- Docked Context Drawer (FR24 Vessel Card / Gap Cone / Voyage / Port) -->
      <aside class="context-drawer" id="contextDrawer" aria-live="polite">
        <div class="drawer-head">
          <div>
            <div class="d-kicker" id="drawerKicker">LIVE FLEET RADAR</div>
            <div class="d-title" id="drawerTitle">Korea Strait · 6 Vessels</div>
            <div class="d-sub" id="drawerSub">Click any vessel on the map to inspect</div>
          </div>
          <button type="button" class="icon-close" id="closeDrawerBtn" aria-label="Collapse drawer">✕</button>
        </div>
        <div class="drawer-body" id="drawerBody"></div>
      </aside>

      <!-- Bottom FR24 24h Multi-Vessel Playback Bar -->
      <div class="playback-bar" id="playbackBar">
        <button type="button" class="chip-btn active" id="btnPlayRadar">▶ Play</button>
        <button type="button" class="chip-btn" id="btnSpeedRadar">4×</button>
        <span class="utc-clock" id="radarClock">--</span>
        <input type="range" id="radarSlider" min="0" max="288" step="1" value="84" aria-label="24-hour fleet replay scrubber" style="flex:1 1 auto;" />
        <span class="row-meta" id="radarFrameTag">5m step</span>
      </div>

      <!-- Floating Free-Pin Heading/Speed Sandbox (Gap Cone only) -->
      <section class="free-pin-bar" id="freePinBar" aria-label="Off-route pin kinematics">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
          <span style="font-family:var(--font-mono);font-size:10.4px;font-weight:700;" id="fpCoords">--</span>
          <span class="pill-ok" id="fpTierBadge">OPEN WATER · DR</span>
          <button type="button" class="icon-close" id="fpCloseBtn" aria-label="Return to S2">×</button>
        </div>
        <div class="compass-row" id="fpCompass">
          <button type="button" class="compass-btn" data-brg="0">N</button>
          <button type="button" class="compass-btn" data-brg="45">NE</button>
          <button type="button" class="compass-btn" data-brg="90">E</button>
          <button type="button" class="compass-btn" data-brg="135">SE</button>
          <button type="button" class="compass-btn" data-brg="180">S</button>
          <button type="button" class="compass-btn" data-brg="225">SW</button>
          <button type="button" class="compass-btn" data-brg="270">W</button>
          <button type="button" class="compass-btn" data-brg="315">NW</button>
        </div>
        <div style="display:grid;grid-template-columns:36px 1fr 48px;align-items:center;gap:6px;font-family:var(--font-mono);font-size:9.8px;">
          <label for="fpBrgSlider">HDG</label>
          <input type="range" id="fpBrgSlider" min="0" max="359" step="1" value="135" />
          <span id="fpBrgVal" style="text-align:right;font-weight:700;">135°</span>
        </div>
        <div style="display:grid;grid-template-columns:36px 1fr 48px;align-items:center;gap:6px;font-family:var(--font-mono);font-size:9.8px;">
          <label for="fpSogSlider">SOG</label>
          <input type="range" id="fpSogSlider" min="4" max="24" step="0.5" value="14.5" />
          <span id="fpSogVal" style="text-align:right;font-weight:700;">14.5 kt</span>
        </div>
      </section>
    </main>
  </div>

  <!-- PI Planning Feature-Gap Backlog Dialog -->
  <dialog id="piDialog" aria-labelledby="piDlgTitle">
    <div class="dlg-head">
      <div>
        <div class="d-kicker">FR24 / MarineTraffic Parity Review</div>
        <h2 id="piDlgTitle" style="margin:2px 0 0;font-size:16px;">PI Planning Feature-Gap Backlog (13 Items)</h2>
      </div>
      <button type="button" class="icon-close" id="closePiBtn" aria-label="Close PI Planning list">✕</button>
    </div>
    <div class="dlg-body">
      <p style="margin:0 0 10px;color:var(--text-secondary);font-size:11.4px;">
        Everything shown on the live map uses <strong>only our real implemented analytics</strong>. The 13 production capabilities below from FlightRadar24 and MarineTraffic are intentionally excluded until scoped in PI Planning (full doc: <code>docs/pi_planning_feature_gaps.md</code>).
      </p>
      <table class="pi-table">
        <thead><tr><th>ID</th><th>Epic</th><th>Pri</th><th>Missing Feature</th><th>Gap / Notes</th></tr></thead>
        <tbody id="piTableBody"></tbody>
      </table>
    </div>
  </dialog>

  <script>
    const BUNDLE = __RADAR_BUNDLE__;

    (() => {
      "use strict";
      const DATA = BUNDLE.r6;
      const LAKE = BUNDLE.lake;
      const CORRIDORS = BUNDLE.corridors || [];
      const SPATA = BUNDLE.spata || { vscale: 10000, total_pings: 0, date_range: "", c7: { cells: [], lats: [], lons: [], verts: [], p6: [] }, c6: { cells: [], lats: [], lons: [], verts: [] }, rows: [] };
      const ANOM = BUNDLE.anom_health || { anoms_62d: [], anoms_legacy: [], jsd: {}, health: {}, identity_links: [] };
      const WPI = BUNDLE.wpi || { ports: [], h3_scale: 1000, h3_r3: [], h3_r4: [], global_land: [] };
      const OVERLAYS = BUNDLE.overlays || { bathy_200: [], bathy_1000: [], bathy_2000: [], lanes: [] };
      const PI_GAPS = BUNDLE.pi_gaps;

      const DOW_LABELS = ["M", "T", "W", "T", "F", "S", "S"];
      const HULL_PALETTE = [
        { border: "#00f0ff", fill: "rgba(0,240,255,0.14)" },
        { border: "#ec4899", fill: "rgba(236,72,153,0.14)" },
        { border: "#f5b963", fill: "rgba(245,185,99,0.14)" },
        { border: "#4ade80", fill: "rgba(74,222,128,0.14)" },
        { border: "#a78bfa", fill: "rgba(167,139,250,0.14)" },
        { border: "#f87171", fill: "rgba(248,113,113,0.14)" },
        { border: "#38bdf8", fill: "rgba(56,189,248,0.14)" },
        { border: "#fb923c", fill: "rgba(251,146,60,0.14)" },
      ];
      const WPI_SIZE_COLORS = { L: "#f5b963", M: "#22d3ee", S: "#38bdf8", V: "#94a3b8" };
      const WPI_SIZE_LABELS = { L: "Large", M: "Medium", S: "Small", V: "Very Small" };

      // ---- Shared projection & geodesic utilities ----
      const EARTH_RADIUS_NM = 3440.065;
      function lonToX(lon) { return (lon + 180) / 360; }
      function latToY(lat) {
        const s = Math.max(-0.9999, Math.min(0.9999, Math.sin(lat * Math.PI / 180)));
        return 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI);
      }
      function xToLon(x) { return x * 360 - 180; }
      function yToLat(y) {
        const n = Math.PI - 2 * Math.PI * y;
        return 180 / Math.PI * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n)));
      }
      function bearingBin8(deg) {
        const n = Number(deg);
        if (!Number.isFinite(n)) return 0;
        return Math.floor(((((n % 360) + 360) % 360) + 22.5) / 45) % 8;
      }
      function forwardBearingDeg(lat1, lon1, lat2, lon2) {
        const p1 = lat1 * Math.PI / 180, p2 = lat2 * Math.PI / 180, dl = (lon2 - lon1) * Math.PI / 180;
        return (Math.atan2(Math.sin(dl) * Math.cos(p2), Math.cos(p1) * Math.sin(p2) - Math.sin(p1) * Math.cos(p2) * Math.cos(dl)) * 180 / Math.PI + 360) % 360;
      }
      function haversineNm(lat1, lon1, lat2, lon2) {
        const p1 = lat1 * Math.PI / 180, p2 = lat2 * Math.PI / 180;
        const a = Math.sin((p2 - p1) / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(((lon2 - lon1) * Math.PI / 180) / 2) ** 2;
        return 2 * EARTH_RADIUS_NM * Math.asin(Math.min(1, Math.sqrt(Math.max(0, a))));
      }
      function circDiff(a, b) { return ((a - b + 180) % 360 + 360) % 360 - 180; }
      function destPoint(lat, lon, brDeg, distNm) {
        const ang = distNm / EARTH_RADIUS_NM, br = brDeg * Math.PI / 180;
        const l1 = lat * Math.PI / 180, o1 = lon * Math.PI / 180;
        const sl2 = Math.max(-1, Math.min(1, Math.sin(l1) * Math.cos(ang) + Math.cos(l1) * Math.sin(ang) * Math.cos(br)));
        const l2 = Math.asin(sl2);
        return [l2 * 180 / Math.PI, (o1 + Math.atan2(Math.sin(br) * Math.sin(ang) * Math.cos(l1), Math.cos(ang) - Math.sin(l1) * Math.sin(l2))) * 180 / Math.PI];
      }
      function syncRange(inp) {
        inp.style.setProperty("--attr-min", inp.min || "0");
        inp.style.setProperty("--attr-max", inp.max || "100");
        inp.style.setProperty("--control-value", inp.value);
      }

      // ---- Sutherland-Hodgman clipper for minimal scoped historical vectors ----
      function clipEdge(ring, inside, intersect) {
        if (!ring.length) return [];
        const out = [];
        let prev = ring[ring.length - 1], prevIn = inside(prev);
        for (let i = 0; i < ring.length; i++) {
          const curr = ring[i], currIn = inside(curr);
          if (currIn) { if (!prevIn) out.push(intersect(prev, curr)); out.push(curr); }
          else if (prevIn) out.push(intersect(prev, curr));
          prev = curr; prevIn = currIn;
        }
        return out;
      }
      function clipRingToBbox(ring, bb) {
        const ixLat = (a, b, lat) => [lat, a[1] + ((lat - a[0]) / ((b[0] - a[0]) || 1e-12)) * (b[1] - a[1])];
        const ixLon = (a, b, lon) => [a[0] + ((lon - a[1]) / ((b[1] - a[1]) || 1e-12)) * (b[0] - a[0]), lon];
        let pts = clipEdge(ring, p => p[1] >= bb.minLon, (a, b) => ixLon(a, b, bb.minLon));
        pts = clipEdge(pts, p => p[1] <= bb.maxLon, (a, b) => ixLon(a, b, bb.maxLon));
        pts = clipEdge(pts, p => p[0] >= bb.minLat, (a, b) => ixLat(a, b, bb.minLat));
        pts = clipEdge(pts, p => p[0] <= bb.maxLat, (a, b) => ixLat(a, b, bb.maxLat));
        return pts.length >= 3 ? pts : null;
      }

      // ---- Unpack 3-Tier Gap Cone Engine (1:1 parity with ais_gap_cone_r6.html) ----
      const INTERVALS = DATA.meta.intervals_min;
      const VSCALE = DATA.meta.vertex_scale;
      const HOP_DIST_NM = DATA.meta.hop_dist_nm;
      const VOYAGE_R6 = DATA.voyage;
      const ELIGIBLE_R6 = DATA.meta.eligible_indices;
      const H6 = DATA.h3_6;
      const P8TO6 = DATA.p8to6;
      const NBRS8 = DATA.nbrs8;
      const C8G = DATA.c8_geo || { lats: [], lons: [] };
      const K_IMO = DATA.meta.k_cred_imo;
      const K_TYPE = DATA.meta.k_cred_type;
      const GATE_SIGMA = DATA.meta.heading_gate_sigma;
      const BUFFER_MAX_K = DATA.meta.buffer_max_k ?? 2;
      const RING_DECAY = DATA.meta.ring_decay || [1.0, 0.65, 0.30];
      const TRACK_LOOKBACK_MIN = DATA.meta.track_lookback_min ?? 60;
      const TRACK_DECAY_TAU = DATA.meta.track_decay_tau_min ?? 30;
      const AMAX = DATA.meta.default_alpha_max;
      const TAU = DATA.meta.default_tau_min;
      const BIN_NAMES_8 = DATA.meta.bin_names_8 || ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];

      function unpackTier(t) {
        return {
          mk2: new Map(Object.entries(t.mk2)),
          mk1b: new Map(Object.entries(t.mk1b)),
          sup: new Map(Object.entries(t.sup)),
          lbc: new Map(Object.entries(t.lbc).map(([k, v]) => [+k, v])),
          lbb: new Map(Object.entries(t.lbb)),
        };
      }
      const IMO_T = unpackTier(DATA.imo_tbl);
      const TYPE_T = unpackTier(DATA.type_tbl);

      const landXY = DATA.land_rings.map(r => {
        const a = new Float32Array(r.length * 2);
        for (let i = 0; i < r.length; i++) { a[i * 2] = lonToX(r[i][1]); a[i * 2 + 1] = latToY(r[i][0]); }
        return a;
      });
      const totalRawVerts = DATA.land_rings.reduce((acc, r) => acc + r.length, 0);
      const toMercArr = r => {
        const a = new Float32Array(r.length * 2);
        for (let i = 0; i < r.length; i++) { a[i * 2] = lonToX(r[i][1]); a[i * 2 + 1] = latToY(r[i][0]); }
        return a;
      };
      const globalLandXY = WPI.global_land.map(toMercArr);
      const bathy200XY = OVERLAYS.bathy_200.map(toMercArr);
      const bathy1kXY = OVERLAYS.bathy_1000.map(toMercArr);
      const bathy2kXY = OVERLAYS.bathy_2000.map(toMercArr);
      const lanesXY = OVERLAYS.lanes.map(toMercArr);
      const wpiHexXY = (list) => list.map(([cid, cnt, v]) => {
        const a = new Float32Array(v.length);
        for (let k = 0; k < v.length; k += 2) { a[k] = lonToX(v[k + 1] / WPI.h3_scale); a[k + 1] = latToY(v[k] / WPI.h3_scale); }
        return { cid, cnt, xy: a };
      });
      const wpiR3 = wpiHexXY(WPI.h3_r3);
      const wpiR4 = wpiHexXY(WPI.h3_r4);
      const spataC7XY = SPATA.c7.verts.map(v => {
        const a = new Float32Array(v.length);
        for (let k = 0; k < v.length; k += 2) { a[k] = lonToX(v[k + 1] / SPATA.vscale); a[k + 1] = latToY(v[k] / SPATA.vscale); }
        return a;
      });
      const spataC6XY = SPATA.c6.verts.map(v => {
        const a = new Float32Array(v.length);
        for (let k = 0; k < v.length; k += 2) { a[k] = lonToX(v[k + 1] / SPATA.vscale); a[k + 1] = latToY(v[k] / SPATA.vscale); }
        return a;
      });
      const routeXY = new Float32Array(VOYAGE_R6.length * 2);
      for (let i = 0; i < VOYAGE_R6.length; i++) { routeXY[i * 2] = lonToX(VOYAGE_R6[i][3]); routeXY[i * 2 + 1] = latToY(VOYAGE_R6[i][2]); }

      const n6 = H6.lats.length;
      const hexXY = new Float32Array(n6 * 12);
      const drStep6 = 0.28, drGrid6 = new Map();
      for (let i = 0; i < n6; i++) {
        const v = H6.verts[i];
        for (let k = 0; k < 6; k++) {
          hexXY[i * 12 + k * 2] = lonToX(v[k * 2 + 1] / VSCALE);
          hexXY[i * 12 + k * 2 + 1] = latToY(v[k * 2] / VSCALE);
        }
        const key = `${Math.floor(H6.lons[i] / drStep6)},${Math.floor(H6.lats[i] / drStep6)}`;
        if (!drGrid6.has(key)) drGrid6.set(key, []);
        drGrid6.get(key).push(i);
      }
      const c8Step = 0.05, c8Grid = new Map();
      for (let i = 0; i < C8G.lats.length; i++) {
        const key = `${Math.floor(C8G.lons[i] / c8Step)},${Math.floor(C8G.lats[i] / c8Step)}`;
        if (!c8Grid.has(key)) c8Grid.set(key, []);
        c8Grid.get(key).push(i);
      }
      const c6ToC8s = Array.from({ length: n6 }, () => []);
      for (let ci8 = 0; ci8 < P8TO6.length; ci8++) c6ToC8s[P8TO6[ci8]].push(ci8);

      function findNearestC8(lat, lon, maxNm = 1.2) {
        const ix = Math.floor(lon / c8Step), iy = Math.floor(lat / c8Step);
        let best = -1, bestD = maxNm;
        for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) {
          const arr = c8Grid.get(`${ix + dx},${iy + dy}`); if (!arr) continue;
          for (const ci of arr) {
            const d = haversineNm(lat, lon, C8G.lats[ci], C8G.lons[ci]);
            if (d < bestD) { bestD = d; best = ci; }
          }
        }
        return best;
      }
      function findNearestWaterC6(lat, lon, maxNm = 4.5) {
        const ix = Math.floor(lon / drStep6), iy = Math.floor(lat / drStep6);
        let best = -1, bestD = maxNm;
        for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) {
          const arr = drGrid6.get(`${ix + dx},${iy + dy}`); if (!arr) continue;
          for (const ci of arr) {
            if (H6.land[ci] !== 0) continue;
            const d = haversineNm(lat, lon, H6.lats[ci], H6.lons[ci]);
            if (d < bestD) { bestD = d; best = ci; }
          }
        }
        return best;
      }
      function supNearBin(tier, ci8, bb) {
        const ex = tier.sup.get(`${ci8},${bb}`) || 0;
        if (ex > 0) return [ex, tier.lbb.get(`${ci8},${bb}`) ?? tier.lbc.get(ci8) ?? null];
        let bs = 0, br = null;
        for (const d of [-1, 1]) {
          const nb = (bb + d + 8) % 8, s = tier.sup.get(`${ci8},${nb}`) || 0;
          if (s > bs) { bs = s; br = tier.lbb.get(`${ci8},${nb}`) ?? null; }
        }
        return [bs, br];
      }
      function findTierSeedInBuffer(tier, startC8, startC6, lat, lon, cbrg, bb) {
        if (startC8 >= 0) {
          const [sup, brg] = supNearBin(tier, startC8, bb);
          if (sup > 0 && brg !== null) {
            const g = Math.exp(-((Math.abs(circDiff(cbrg, brg)) / GATE_SIGMA) ** 2));
            if (g > 0.05) return { c8: startC8, k: 0, sup, brg, g, decay: RING_DECAY[0] ?? 1.0 };
          }
        }
        if (startC6 < 0 || !H6.nbrs) return { c8: -1, k: 99, sup: 0, brg: null, g: 0, decay: 0 };
        const visited = new Set([startC6]);
        let frontier = [startC6];
        for (let k = 0; k <= BUFFER_MAX_K; k++) {
          let bestScore = 0, bestDist = Infinity, bestHit = null;
          for (const ci6 of frontier) {
            const c8s = c6ToC8s[ci6];
            for (let i = 0; i < c8s.length; i++) {
              const ci8 = c8s[i];
              if (k === 0) {
                const [sup, brg] = supNearBin(tier, ci8, bb);
                if (sup <= 0 || brg === null) continue;
                const g = Math.exp(-((Math.abs(circDiff(cbrg, brg)) / GATE_SIGMA) ** 2));
                if (g <= 0.05) continue;
                const score = sup * g, dNm = C8G.lats.length ? haversineNm(lat, lon, C8G.lats[ci8], C8G.lons[ci8]) : 0;
                if (score > bestScore + 1e-9 || (Math.abs(score - bestScore) <= 1e-9 && dNm < bestDist)) {
                  bestScore = score; bestDist = dNm; bestHit = { c8: ci8, k, sup, brg, g, decay: RING_DECAY[k] ?? 0 };
                }
              } else {
                for (const delta of [0, -1, 1]) {
                  const nb = (bb + delta + 8) % 8, sup = tier.sup.get(`${ci8},${nb}`) || 0;
                  if (sup < 3) continue;
                  const brg = tier.lbb.get(`${ci8},${nb}`) ?? tier.lbc.get(ci8) ?? null;
                  if (brg === null) continue;
                  const dTheta = Math.abs(circDiff(cbrg, brg));
                  if (dTheta > 30) continue;
                  const g = Math.exp(-((dTheta / GATE_SIGMA) ** 2));
                  if (g <= 0.05) continue;
                  const score = sup * g, dNm = C8G.lats.length ? haversineNm(lat, lon, C8G.lats[ci8], C8G.lons[ci8]) : 0;
                  if (score > bestScore + 1e-9 || (Math.abs(score - bestScore) <= 1e-9 && dNm < bestDist)) {
                    bestScore = score; bestDist = dNm; bestHit = { c8: ci8, k, sup, brg, g, decay: RING_DECAY[k] ?? 0 };
                  }
                }
              }
            }
          }
          if (bestHit) return bestHit;
          if (k < BUFFER_MAX_K) {
            const nxt = [];
            for (const ci6 of frontier) for (const nb of (H6.nbrs[ci6] || [])) if (!visited.has(nb)) { visited.add(nb); nxt.push(nb); }
            frontier = nxt; if (!frontier.length) break;
          }
        }
        return { c8: -1, k: 99, sup: 0, brg: null, g: 0, decay: 0 };
      }
      function propagateTierR6(tier, startC8, prevC8, bb, targets, maxSteps) {
        const snaps = new Map();
        let dist = new Map([[`${prevC8},${startC8}`, 1.0]]);
        const spread = 0.06;
        for (let step = 1; step <= maxSteps; step++) {
          const nxt = new Map();
          for (const [k, mass] of dist) {
            if (mass < 0.0005) continue;
            const cm = k.indexOf(","), pc = +k.slice(0, cm), cc = +k.slice(cm + 1);
            let tr = tier.mk2.get(k) || tier.mk1b.get(`${cc},${bb}`) || tier.mk1b.get(`${cc},${(bb + 1) % 8}`) || tier.mk1b.get(`${cc},${(bb + 7) % 8}`);
            if (tr) {
              const mm = mass * (1 - spread);
              for (let j = 0; j < tr.length; j++) nxt.set(`${cc},${tr[j][0]}`, (nxt.get(`${cc},${tr[j][0]}`) || 0) + mm * tr[j][1]);
              const nbs = (NBRS8[cc] || []).filter(n => n !== pc);
              if (nbs.length) { const sh = (mass * spread) / nbs.length; for (const ni of nbs) nxt.set(`${cc},${ni}`, (nxt.get(`${cc},${ni}`) || 0) + sh); }
              else nxt.set(k, (nxt.get(k) || 0) + mass * spread);
            } else {
              const nbs = (NBRS8[cc] || []).filter(n => n !== pc);
              if (nbs.length) { const sh = mass / nbs.length; for (const ni of nbs) nxt.set(`${cc},${ni}`, (nxt.get(`${cc},${ni}`) || 0) + sh); }
              else nxt.set(k, (nxt.get(k) || 0) + mass);
            }
          }
          if (nxt.size > 360) {
            const items = Array.from(nxt.entries()).sort((a, b) => b[1] - a[1]).slice(0, 260);
            const tot = items.reduce((a, b) => a + b[1], 0);
            dist = new Map(items.map(([kk, v]) => [kk, tot > 0 ? v / tot : v]));
          } else {
            let tot = 0; for (const v of nxt.values()) tot += v;
            if (tot > 0) for (const [kk, v] of nxt) nxt.set(kk, v / tot);
            dist = nxt;
          }
          if (targets.has(step)) {
            const rolled = new Map();
            for (const [kk, mass] of dist) { const c6 = P8TO6[+kk.slice(kk.indexOf(",") + 1)]; rolled.set(c6, (rolled.get(c6) || 0) + mass); }
            for (const tm of targets.get(step)) snaps.set(tm, rolled);
          }
        }
        return snaps;
      }
      function computeDR6(lat, lon, calcSog, calcBrg, calcRot, tMin) {
        const effSog = Math.max(calcSog, 3.0), dNm = effSog * (tMin / 60);
        const effBrg = (tMin <= 15 && Math.abs(calcRot) > 0.3) ? (calcBrg + 0.5 * calcRot * Math.min(tMin, 8)) % 360 : calcBrg;
        const [pLat, pLon] = destPoint(lat, lon, effBrg, dNm);
        const sa = Math.max(1.0, 0.16 * dNm + 0.14 * Math.sqrt(tMin)), sc = Math.max(0.85, 0.24 * dNm + 0.18 * Math.sqrt(tMin));
        const maxR = Math.max(sa, sc) * 3.1, cosLat = Math.cos(pLat * Math.PI / 180);
        const rad = effBrg * Math.PI / 180, sinC = Math.sin(rad), cosC = Math.cos(rad);
        const dlat = maxR / 60, dlon = maxR / (60 * Math.max(0.2, cosLat));
        const raw = new Map(), seen = new Set(); let tot = 0;
        const invA = 0.5 / (sa * sa), invC = 0.5 / (sc * sc);
        for (let ix = Math.floor((pLon - dlon) / drStep6); ix <= Math.floor((pLon + dlon) / drStep6); ix++) {
          for (let iy = Math.floor((pLat - dlat) / drStep6); iy <= Math.floor((pLat + dlat) / drStep6); iy++) {
            const cands = drGrid6.get(`${ix},${iy}`); if (!cands) continue;
            for (const ci of cands) {
              if (seen.has(ci)) continue; seen.add(ci);
              const dn = (H6.lats[ci] - pLat) * 60, de = (H6.lons[ci] - pLon) * 60 * cosLat;
              const al = de * sinC + dn * cosC, cr = de * cosC - dn * sinC, q = al * al * invA + cr * cr * invC;
              if (q <= 5.0) { const w = Math.exp(-q); if (w > 0.002) { raw.set(ci, w); tot += w; } }
            }
          }
        }
        if (tot > 0) for (const [k, v] of raw) raw.set(k, v / tot);
        return raw;
      }
      function kinematicFanR6(lat, lon, calcSog, calcBrg, tMin) {
        const effSog = Math.max(calcSog, 3.0), maxNm = Math.max(5.5, 1.18 * effSog * (tMin / 60));
        const cosLat = Math.cos(lat * Math.PI / 180), dlat = maxNm / 60, dlon = maxNm / (60 * Math.max(0.2, cosLat));
        const out = [], seen = new Set();
        for (let ix = Math.floor((lon - dlon) / drStep6); ix <= Math.floor((lon + dlon) / drStep6); ix++) {
          for (let iy = Math.floor((lat - dlat) / drStep6); iy <= Math.floor((lat + dlat) / drStep6); iy++) {
            const cands = drGrid6.get(`${ix},${iy}`); if (!cands) continue;
            for (const ci of cands) {
              if (seen.has(ci)) continue; seen.add(ci);
              if (H6.land[ci] === 1) continue;
              const d = haversineNm(lat, lon, H6.lats[ci], H6.lons[ci]);
              if (d <= maxNm && (d <= 4.0 || Math.abs(circDiff(forwardBearingDeg(lat, lon, H6.lats[ci], H6.lons[ci]), calcBrg)) <= 55.0)) out.push(ci);
            }
          }
        }
        return out;
      }
      function computeTrackMemory(tier, trailingPings, nowEp) {
        if (!trailingPings || !trailingPings.length) return { m: 1.0, n: 0 };
        const refEp = nowEp ?? trailingPings[trailingPings.length - 1].ep, maxAgeS = TRACK_LOOKBACK_MIN * 60;
        let num = 0, den = 0, nUsed = 0;
        for (const q of trailingPings) {
          const ageS = refEp - q.ep;
          if (ageS < 0 || ageS > maxAgeS || q.sog < 2.0) continue;
          const rw = Math.exp(-(ageS / 60) / TRACK_DECAY_TAU);
          const seed = findTierSeedInBuffer(tier, q.c8, q.c6, q.lat, q.lon, q.brg, q.bb);
          num += rw * (seed.c8 >= 0 ? seed.g * seed.decay : 0); den += rw; nUsed++;
        }
        return (nUsed === 0 || den <= 0) ? { m: 1.0, n: 0 } : { m: num / den, n: nUsed };
      }
      function computeLive3TierAt(lat, lon, csog, cbrg, crot, c8, p8, imoScale, startC6 = -1, trailing = null, nowEp = null) {
        const t0 = performance.now(), bb = bearingBin8(cbrg), effSog = Math.max(csog, 3.0);
        const targets = new Map(); let maxSteps = 1;
        for (const tm of INTERVALS) {
          const st = Math.max(1, Math.round((effSog * (tm / 60)) / HOP_DIST_NM));
          if (!targets.has(st)) targets.set(st, []);
          targets.get(st).push(tm); if (st > maxSteps) maxSteps = st;
        }
        const clickC6 = startC6 >= 0 ? startC6 : (c8 >= 0 ? P8TO6[c8] : findNearestWaterC6(lat, lon));
        const seedI = findTierSeedInBuffer(IMO_T, c8, clickC6, lat, lon, cbrg, bb);
        const sI = seedI.sup * imoScale, zI = (sI > 0 ? sI / (sI + K_IMO) : 0) * seedI.decay, gI = seedI.g;
        const seedT = findTierSeedInBuffer(TYPE_T, c8, clickC6, lat, lon, cbrg, bb);
        const zT = (seedT.sup > 0 ? seedT.sup / (seedT.sup + K_TYPE) : 0) * seedT.decay, gT = seedT.g;
        const memI = computeTrackMemory(IMO_T, trailing, nowEp), memT = computeTrackMemory(TYPE_T, trailing, nowEp);
        const usePI = (seedI.c8 === c8 && p8 >= 0) ? p8 : seedI.c8;
        const usePT = (seedT.c8 === c8 && p8 >= 0) ? p8 : seedT.c8;
        const snI = (seedI.c8 >= 0 && zI * gI * memI.m > 0.02) ? propagateTierR6(IMO_T, seedI.c8, usePI, bb, targets, maxSteps) : new Map();
        const snT = (seedT.c8 >= 0 && zT * gT * memT.m > 0.02) ? propagateTierR6(TYPE_T, seedT.c8, usePT, bb, targets, maxSteps) : new Map();
        const intervals = {}, cumMax = new Map();
        for (const tm of INTERVALS) {
          const pDr = computeDR6(lat, lon, csog, cbrg, crot, tm);
          const aT = AMAX * (1 - Math.exp(-tm / TAU));
          const wI = aT * zI * gI * memI.m, wT = Math.max(0, aT - wI) * zT * gT * memT.m, wD = Math.max(0, 1 - wI - wT);
          const pI = snI.get(tm) || new Map(), pT = snT.get(tm) || new Map();
          const keys = new Set([...pDr.keys(), ...pI.keys(), ...pT.keys()]);
          const entries = []; let wt = 0;
          for (const ci of keys) {
            if (H6.land[ci] === 1) continue;
            const v = wD * (pDr.get(ci) || 0) + wI * (pI.get(ci) || 0) + wT * (pT.get(ci) || 0);
            if (v > 1e-6) { entries.push([ci, pDr.get(ci) || 0, pI.get(ci) || 0, pT.get(ci) || 0, v]); wt += v; }
          }
          if (wt > 0) for (const e of entries) e[4] /= wt;
          entries.sort((a, b) => b[4] - a[4]);
          const set50 = []; let cum = 0;
          for (const e of entries) { if (cum < 0.50) set50.push(e[0]); cum += e[4]; if (e[4] >= 0.002 && e[4] > (cumMax.get(e[0]) || 0)) cumMax.set(e[0], e[4]); }
          const kinCells = kinematicFanR6(lat, lon, csog, cbrg, tm), typeCells = [], imoCells = [], imoHot = [];
          if (zT * gT * memT.m > 0.05) {
            let tt = 0; const tmp = []; for (const [ci, p] of pT) if (H6.land[ci] === 0 && p >= 0.004) { tmp.push([ci, p]); tt += p; }
            if (tt > 0) for (const [ci, p] of tmp.sort((a, b) => b[1] - a[1])) typeCells.push([ci, p / tt]);
          }
          if (wI >= 0.05) {
            let it = 0; const tmp = []; for (const [ci, p] of pI) if (H6.land[ci] === 0 && p >= 0.005) { tmp.push([ci, p]); it += p; }
            if (it > 0) { let cs = 0; for (const [ci, p] of tmp.sort((a, b) => b[1] - a[1])) { const np = p / it; imoCells.push([ci, np]); if (cs < 0.50) imoHot.push(ci); cs += np; } }
          }
          intervals[String(tm)] = {
            t_min: tm, w_imo: wI, w_type: wT, w_dr: wD, n_50: set50.length,
            peak_ci: entries[0]?.[0] ?? (c8 >= 0 ? P8TO6[c8] : -1), peak_p: entries[0]?.[4] ?? 1.0,
            set50, kin_cells: kinCells, type_cells: typeCells, imo_cells: imoCells, imo_hot: imoHot,
            cells: entries.filter(e => e[4] >= 0.0008), actual: null,
          };
        }
        return {
          source: `JS ${(performance.now() - t0).toFixed(1)}ms`,
          ringInfo: { kImo: seedI.k, kType: seedT.k, minK: Math.min(seedI.k, seedT.k) },
          diag: { m_imo: memI.m, m_type: memT.m, n_mem: Math.max(memI.n, memT.n) },
          intervals, cumulative: Array.from(cumMax.entries()).sort((a, b) => b[1] - a[1]),
        };
      }
      function buildConeUniverse(bundle) {
        const cells = new Map(), kinSet = new Set(), typeMax = new Map(), imoMax = new Map(), imoHotSet = new Set(), drMax = new Map(), set50Set = new Set();
        for (const tm of INTERVALS) {
          const iv = bundle.intervals[String(tm)]; if (!iv) continue;
          if (iv.kin_cells) for (const ci of iv.kin_cells) { kinSet.add(ci); const info = cells.get(ci); if (!info) cells.set(ci, { maxP: 0, minEta: tm }); else if (tm < info.minEta) info.minEta = tm; }
          if (iv.type_cells) for (const [ci, p] of iv.type_cells) if (p > (typeMax.get(ci) || 0)) typeMax.set(ci, p);
          if (iv.imo_cells) for (const [ci, p] of iv.imo_cells) if (p > (imoMax.get(ci) || 0)) imoMax.set(ci, p);
          if (iv.imo_hot) for (const ci of iv.imo_hot) imoHotSet.add(ci);
          if (iv.set50) for (const ci of iv.set50) set50Set.add(ci);
          for (const e of iv.cells) {
            if (e[1] >= 0.005 && e[1] > (drMax.get(e[0]) || 0)) drMax.set(e[0], e[1]);
            if (e[4] < 0.0018) continue;
            const info = cells.get(e[0]); if (!info) cells.set(e[0], { maxP: e[4], minEta: tm }); else { if (e[4] > info.maxP) info.maxP = e[4]; if (tm < info.minEta) info.minEta = tm; }
          }
        }
        bundle.cumLayers = {
          kin: kinSet.size ? Array.from(kinSet) : Array.from(cells.keys()),
          type: Array.from(typeMax.entries()).sort((a, b) => b[1] - a[1]),
          imo: Array.from(imoMax.entries()).sort((a, b) => b[1] - a[1]),
          imoHot: Array.from(imoHotSet),
          dr: Array.from(drMax.entries()).sort((a, b) => b[1] - a[1]),
          set50: Array.from(set50Set),
        };
        return cells;
      }

      // ---- Application State ----
      const state = {
        app: "radar",          // "radar" | "cone" | "voyage" | "corridors" | "ports" | "spata" | "anomalies" | "wpi"
        theme: "dark",
        showBathy: false,
        showLanes: false,
        showPorts: true,
        showTrails: true,
        drawerOpen: true,
        // Radar
        frameIdx: 84,          // 2026-12-01 13:00Z — lively mid-day fleet underway
        radarPlaying: false,
        radarSpeed: 4,
        radarLastTs: 0,
        filterMode: "all",
        searchQ: "",
        selectedImo: LAKE.vessels[0]?.imo || null,
        // Gap Cone
        scenarioId: "S2",
        maturity: "full",
        tIdx: 3,               // T+60m
        coneMode: "active",
        showL1: true, showL2: true, showL3: true,
        activeSc: null, bundle: null, coneMap: null, hoverCi: -1, pingIdx: -1,
        // Voyage History
        voyImo: LAKE.voyages[0]?.imo || LAKE.vessels[0]?.imo,
        voyGvid: LAKE.voyages[0]?.gvid || null,
        activeWpId: null,
        // Corridor Summary
        selectedCorridorKey: CORRIDORS[0]?.key || null,
        // Port Analytics
        selectedPortId: LAKE.ports[0]?.port_id || null,
        // spatA Density & DBSCAN
        spataRes: 7,           // 7 or 6
        spataMetric: "pings",  // "pings" | "vessels" | "sog"
        spataStartH: 0,
        spataEndH: 24,
        spataDows: [true, true, true, true, true, true, true],
        spataEpsKm: 12,
        spataMinPts: 400,
        spataTopN: 6,
        spataActivePings: 0,
        spataHexes: [],
        spataClusters: [],
        spataHoverIdx: -1,
        // Anomalies & Lake Health
        anomSource: "62d",     // "62d" | "legacy"
        anomType: "ALL",
        selectedAnomId: ANOM.anoms_62d[0]?.id || null,
        anomHoverId: null,
        // Reference WPI Ports
        wpiQuery: "",
        wpiRegion: "ea",       // "ea" | "ap" | "global"
        wpiSize: "ALL",        // "ALL" | "L" | "M" | "S" | "V"
        wpiH3Mode: "off",      // "off" | "r3" | "r4"
        selectedWpiIdx: -1,
        wpiFiltered: [],
        // Scoped vector cache for Voyage / Ports
        scopedRings: [], scopedVerts: 0, scopeBbox: null,
        // Camera
        camX: 0, camY: 0, camScale: 1, animId: 0,
        dragging: false, dragMoved: false, dragX: 0, dragY: 0,
      };

      const canvas = document.getElementById("radarCanvas");
      const ctx = canvas.getContext("2d");
      const mainArea = document.getElementById("mainArea");
      const tooltip = document.getElementById("hexTooltip");
      let viewW = 900, viewH = 600, dpr = 1;

      function projX(ux) { return (ux - state.camX) * state.camScale + viewW * 0.5; }
      function projY(uy) { return (uy - state.camY) * state.camScale + viewH * 0.5; }
      function screenToLatLon(sx, sy) { return [yToLat((sy - viewH * 0.5) / state.camScale + state.camY), xToLon((sx - viewW * 0.5) / state.camScale + state.camX)]; }
      function cssVar(n) { return getComputedStyle(document.body).getPropertyValue(n).trim(); }
      function traceHex(ci) {
        const off = ci * 12; ctx.beginPath(); ctx.moveTo(projX(hexXY[off]), projY(hexXY[off + 1]));
        for (let k = 1; k < 6; k++) ctx.lineTo(projX(hexXY[off + k * 2]), projY(hexXY[off + k * 2 + 1]));
        ctx.closePath();
      }
      function heatColor(prob, maxP) {
        const lo = Math.log10(0.001), hi = Math.log10(Math.max(0.10, maxP));
        const u = Math.max(0, Math.min(1, (Math.log10(Math.max(0.001, prob)) - lo) / (hi - lo)));
        const st = [[0,38,46,82],[0.32,91,62,150],[0.56,158,71,124],[0.78,222,111,78],[1,247,201,107]];
        let a = st[0], b = st[st.length - 1];
        for (let i = 0; i < st.length - 1; i++) if (u >= st[i][0] && u <= st[i + 1][0]) { a = st[i]; b = st[i + 1]; break; }
        const t = a[0] === b[0] ? 0 : (u - a[0]) / (b[0] - a[0]);
        return `rgb(${(a[1] + (b[1] - a[1]) * t) | 0},${(a[2] + (b[2] - a[2]) * t) | 0},${(a[3] + (b[3] - a[3]) * t) | 0})`;
      }
      function typeColor(u) {
        const c = Math.max(0, Math.min(1, u));
        return `rgba(${(82 + 124 * c) | 0},${(58 + 34 * c) | 0},${(152 - 18 * c) | 0},${(0.46 + 0.34 * c).toFixed(2)})`;
      }
      function drColor(u) {
        const c = Math.max(0, Math.min(1, u));
        return `rgba(${(42 + 24 * c) | 0},${(96 + 98 * c) | 0},${(158 + 86 * c) | 0},${(0.32 + 0.52 * c).toFixed(2)})`;
      }

      function cameraForBounds(minLat, maxLat, minLon, maxLon, pad = 0.10) {
        const x0 = lonToX(minLon), x1 = lonToX(maxLon), y0 = latToY(maxLat), y1 = latToY(minLat);
        const effW = state.drawerOpen ? Math.max(320, viewW - 336) : viewW;
        const cxOffset = state.drawerOpen ? 168 : 0;
        const scale = Math.min((effW * (1 - pad * 2)) / Math.max(1e-6, x1 - x0), (viewH * (1 - pad * 2)) / Math.max(1e-6, y1 - y0));
        return { x: (x0 + x1) * 0.5 + cxOffset / scale, y: (y0 + y1) * 0.5, scale };
      }
      function animateTo(tx, ty, ts, instant = false) {
        if (state.animId) cancelAnimationFrame(state.animId);
        if (instant) { state.camX = tx; state.camY = ty; state.camScale = ts; render(); return; }
        const sx = state.camX, sy = state.camY, ss = state.camScale, t0 = performance.now();
        function step(now) {
          const u = Math.min(1, (now - t0) / 400), e = 1 - Math.pow(1 - u, 3);
          state.camX = sx + (tx - sx) * e; state.camY = sy + (ty - sy) * e; state.camScale = ss + (ts - ss) * e;
          render(); if (u < 1) state.animId = requestAnimationFrame(step); else state.animId = 0;
        }
        state.animId = requestAnimationFrame(step);
      }
      function fitActiveView(instant = false) {
        let c;
        if (state.app === "radar" || state.app === "corridors" || state.app === "spata" || state.app === "anomalies") {
          c = cameraForBounds(33.0, 35.65, 126.2, 135.9, 0.08);
        } else if (state.app === "wpi") {
          if (state.wpiRegion === "ea") c = cameraForBounds(15, 50, 100, 155, 0.06);
          else if (state.wpiRegion === "ap") c = cameraForBounds(-15, 55, 60, 160, 0.06);
          else c = cameraForBounds(-58, 72, -168, 175, 0.04);
        } else if (state.app === "cone" && state.coneMap && state.activeSc) {
          let mnLa = state.activeSc.lat, mxLa = mnLa, mnLo = state.activeSc.lon, mxLo = mnLo;
          for (const ci of state.coneMap.keys()) {
            mnLa = Math.min(mnLa, H6.lats[ci]); mxLa = Math.max(mxLa, H6.lats[ci]);
            mnLo = Math.min(mnLo, H6.lons[ci]); mxLo = Math.max(mxLo, H6.lons[ci]);
          }
          c = cameraForBounds(mnLa - 0.16, mxLa + 0.16, mnLo - 0.22, mxLo + 0.22, 0.12);
        } else if (state.scopeBbox) {
          c = cameraForBounds(state.scopeBbox.minLat, state.scopeBbox.maxLat, state.scopeBbox.minLon, state.scopeBbox.maxLon, 0.10);
        } else c = cameraForBounds(33.1, 35.6, 128.4, 135.8, 0.08);
        animateTo(c.x, c.y, c.scale, instant);
      }

      // ---- spatA Client-Side Aggregation, Spherical DBSCAN & Convex Hull ----
      function popcount6(m) { let c = 0; while (m) { c += m & 1; m >>= 1; } return c; }
      function haversineKm(lat1, lon1, lat2, lon2) {
        const p1 = lat1 * Math.PI / 180, p2 = lat2 * Math.PI / 180;
        const a = Math.sin((p2 - p1) / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(((lon2 - lon1) * Math.PI / 180) / 2) ** 2;
        return 2 * 6371.0088 * Math.asin(Math.min(1, Math.sqrt(Math.max(0, a))));
      }
      function convexHull(points) {
        if (points.length <= 2) return points;
        const pts = points.slice().sort((a, b) => a[0] === b[0] ? a[1] - b[1] : a[0] - b[0]);
        const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
        const lower = [], upper = [];
        for (let i = 0; i < pts.length; i++) { while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], pts[i]) <= 0) lower.pop(); lower.push(pts[i]); }
        for (let i = pts.length - 1; i >= 0; i--) { while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], pts[i]) <= 0) upper.pop(); upper.push(pts[i]); }
        upper.pop(); lower.pop();
        return lower.concat(upper);
      }
      function runSpataPipeline() {
        const map = new Map();
        let activePings = 0;
        const sH = state.spataStartH, eH = state.spataEndH, dows = state.spataDows, useR6 = state.spataRes === 6;
        const c7 = SPATA.c7, c6 = SPATA.c6;
        for (let i = 0; i < SPATA.rows.length; i++) {
          const r = SPATA.rows[i];
          const hr = r[1], dow = r[2];
          if (!dows[dow]) continue;
          if (sH <= eH) { if (hr < sH || hr >= eH) continue; }
          else { if (hr < sH && hr >= eH) continue; }
          const key = useR6 ? c7.p6[r[0]] : r[0];
          let e = map.get(key);
          if (!e) {
            e = { idx: key, h3: useR6 ? c6.cells[key] : c7.cells[key], lat: useR6 ? c6.lats[key] : c7.lats[key], lon: useR6 ? c6.lons[key] : c7.lons[key], pings: 0, vmask: 0, sog10: 0 };
            map.set(key, e);
          }
          e.pings += r[3]; e.vmask |= r[4]; e.sog10 += r[5]; activePings += r[3];
        }
        const hexes = Array.from(map.values()).map(h => ({ ...h, vessels: popcount6(h.vmask), avgSog: h.pings > 0 ? h.sog10 / 10 / h.pings : 0 }));
        state.spataActivePings = activePings;
        state.spataHexes = hexes;
        if (!hexes.length) { state.spataClusters = []; return; }

        // Spherical Haversine Centroid DBSCAN (weighted by cell pings)
        const n = hexes.length, eps = state.spataEpsKm, minPts = state.spataMinPts;
        const visited = new Uint8Array(n), labels = new Int32Array(n).fill(-1);
        let cid = 0;
        const regQ = idx => {
          const out = [], p = hexes[idx];
          for (let j = 0; j < n; j++) if (haversineKm(p.lat, p.lon, hexes[j].lat, hexes[j].lon) <= eps) out.push(j);
          return out;
        };
        for (let i = 0; i < n; i++) {
          if (visited[i]) continue;
          visited[i] = 1;
          const nbrs = regQ(i);
          let totP = 0; for (const k of nbrs) totP += hexes[k].pings;
          if (totP < minPts) continue;
          labels[i] = cid;
          const queue = nbrs.slice();
          for (let qi = 0; qi < queue.length; qi++) {
            const qIdx = queue[qi];
            if (!visited[qIdx]) {
              visited[qIdx] = 1;
              const qn = regQ(qIdx);
              let qp = 0; for (const k of qn) qp += hexes[k].pings;
              if (qp >= minPts) for (const k of qn) queue.push(k);
            }
            if (labels[qIdx] === -1) labels[qIdx] = cid;
          }
          cid++;
        }
        const groups = new Map();
        for (let i = 0; i < n; i++) {
          if (labels[i] === -1) continue;
          if (!groups.has(labels[i])) groups.set(labels[i], []);
          groups.get(labels[i]).push(hexes[i]);
        }
        const xySrc = useR6 ? spataC6XY : spataC7XY;
        const clusters = Array.from(groups.entries()).map(([id, members]) => {
          let totP = 0, vm = 0, sogSum = 0, la = 0, lo = 0;
          const bpts = [];
          for (const m of members) {
            totP += m.pings; vm |= m.vmask; sogSum += m.sog10; la += m.lat; lo += m.lon;
            const arr = xySrc[m.idx];
            if (arr) for (let k = 0; k < arr.length; k += 2) bpts.push([arr[k], arr[k + 1]]);
          }
          return {
            id, members, pings: totP, vessels: popcount6(vm),
            avgSog: totP > 0 ? sogSum / 10 / totP : 0,
            centerLat: la / members.length, centerLon: lo / members.length,
            hullXY: convexHull(bpts),
          };
        }).sort((a, b) => b.pings - a.pings).slice(0, state.spataTopN);
        state.spataClusters = clusters;
      }

      // ---- Anomalies Filter Helper ----
      function getActiveAnomalies() {
        const src = state.anomSource === "62d" ? ANOM.anoms_62d : ANOM.anoms_legacy;
        if (state.anomType === "ALL") return src;
        if (state.anomType === "OTHER") return src.filter(a => !["DARK_AIS_GAP", "GNSS_SPOOFING", "IDENTITY_MULTIPLEXING", "OFFSHORE_LOITERING"].includes(a.type));
        return src.filter(a => a.type === state.anomType);
      }

      // ---- WPI Ports Filter Helper ----
      function refreshWpiFilter() {
        const q = state.wpiQuery.trim().toLowerCase();
        const out = [];
        for (let i = 0; i < WPI.ports.length; i++) {
          const p = WPI.ports[i];
          const lat = p[5], lon = p[6];
          if (state.wpiRegion === "ea" && (lon < 100 || lon > 155 || lat < 15 || lat > 50)) continue;
          if (state.wpiRegion === "ap" && (lon < 60 || lon > 160 || lat < -15 || lat > 55)) continue;
          if (state.wpiSize !== "ALL" && p[4] !== state.wpiSize) continue;
          if (q && !(`${p[0]} ${p[1]} ${p[2]} ${p[3]}`.toLowerCase().includes(q))) continue;
          out.push(i);
        }
        state.wpiFiltered = out;
        if (out.length && (state.selectedWpiIdx < 0 || !out.includes(state.selectedWpiIdx))) state.selectedWpiIdx = out[0];
      }

      function updateLegend() {
        const el = document.getElementById("legendPill");
        if (state.app === "radar" || (state.app === "cone" && state.activeSc?.kind === "free")) { el.classList.remove("open"); return; }
        const parts = [];
        if (state.showBathy) {
          parts.push(`<span class="lg-item"><i class="lg-dot" style="background:rgba(56,189,248,0.45)"></i>200m</span>`);
          parts.push(`<span class="lg-item"><i class="lg-dot" style="background:rgba(37,99,235,0.55)"></i>1,000m</span>`);
          parts.push(`<span class="lg-item"><i class="lg-dot" style="background:rgba(30,58,138,0.75)"></i>2,000m</span>`);
        }
        if (state.app === "spata") {
          parts.push(`<span class="lg-item"><i class="lg-dot" style="background:#00f0ff"></i>Low</span>`);
          parts.push(`<span class="lg-item"><i class="lg-dot" style="background:#00ffaa"></i>Med</span>`);
          parts.push(`<span class="lg-item"><i class="lg-dot" style="background:#ffd700"></i>High</span>`);
          parts.push(`<span class="lg-item"><i class="lg-dot" style="background:#ff5252"></i>Peak</span>`);
        } else if (state.app === "wpi" && state.wpiH3Mode !== "off") {
          parts.push(`<span class="lg-item">WPI Density:</span>`);
          parts.push(`<span class="lg-item"><i class="lg-dot" style="background:#38bdf8"></i>1–2</span>`);
          parts.push(`<span class="lg-item"><i class="lg-dot" style="background:#f5b963"></i>3–9</span>`);
          parts.push(`<span class="lg-item"><i class="lg-dot" style="background:#f87171"></i>10+</span>`);
        }
        if (parts.length) { el.innerHTML = parts.join(""); el.classList.add("open"); }
        else el.classList.remove("open");
      }

      function updateScopedVectors(bb) {
        state.scopeBbox = bb;
        const clipped = []; let verts = 0;
        for (const r of DATA.land_rings) {
          const cr = clipRingToBbox(r, bb);
          if (cr) { clipped.push(cr); verts += cr.length; }
        }
        state.scopedRings = clipped; state.scopedVerts = verts;
        const chip = document.getElementById("scopeChip");
        chip.style.display = "inline-block";
        const pctSaved = Math.max(0, (1 - verts / totalRawVerts) * 100);
        chip.textContent = `Scoped Vectors: ${clipped.length} rings · ${verts.toLocaleString()} verts (~${((verts * 14) / 1024).toFixed(1)} KB, ${pctSaved.toFixed(0)}% smaller)`;
      }

      function toast(msg) {
        const el = document.getElementById("mapToast"); el.textContent = msg; el.classList.add("show");
        setTimeout(() => el.classList.remove("show"), 1900);
      }

      function vesselMatchesFilter(v, pos) {
        if (!pos) return false;
        const q = state.searchQ.trim().toLowerCase();
        if (q && !(`${v.name} ${v.imo} ${v.type}`.toLowerCase().includes(q))) return false;
        if (state.filterMode === "moving") return pos[4] === 0;
        if (state.filterMode === "idle") return pos[4] === 1;
        if (state.filterMode === "type60") return v.type === "60";
        if (state.filterMode === "type40") return v.type === "40";
        return true;
      }

      // ---- Canvas Render ----
      function render() {
        const sea = cssVar("--map-sea"), land = cssVar("--map-land"), coast = cssVar("--map-coast");
        const grid = cssVar("--map-grid"), textPri = cssVar("--text-primary"), muted = cssVar("--text-muted");
        const isDay = state.theme === "chart";

        ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.fillStyle = sea; ctx.fillRect(0, 0, viewW, viewH);

        // Bathymetry overlays (200m / 1000m / 2000m — clipped when scoped)
        if (state.showBathy) {
          const tiers = [
            [OVERLAYS.bathy_200, bathy200XY, isDay ? "rgba(14,116,144,0.10)" : "rgba(56,189,248,0.10)"],
            [OVERLAYS.bathy_1000, bathy1kXY, isDay ? "rgba(3,105,161,0.15)" : "rgba(37,99,235,0.13)"],
            [OVERLAYS.bathy_2000, bathy2kXY, isDay ? "rgba(12,74,110,0.22)" : "rgba(30,58,138,0.20)"],
          ];
          const isScoped = (state.app === "voyage" || state.app === "ports") && state.scopeBbox;
          for (const [rawList, xyList, fill] of tiers) {
            ctx.fillStyle = fill;
            ctx.beginPath();
            if (isScoped) {
              for (const r of rawList) {
                const cr = clipRingToBbox(r, state.scopeBbox); if (!cr) continue;
                ctx.moveTo(projX(lonToX(cr[0][1])), projY(latToY(cr[0][0])));
                for (let i = 1; i < cr.length; i++) ctx.lineTo(projX(lonToX(cr[i][1])), projY(latToY(cr[i][0])));
                ctx.closePath();
              }
            } else {
              for (const a of xyList) {
                if (a.length < 6) continue;
                ctx.moveTo(projX(a[0]), projY(a[1]));
                for (let k = 2; k < a.length; k += 2) ctx.lineTo(projX(a[k]), projY(a[k + 1]));
                ctx.closePath();
              }
            }
            ctx.fill();
          }
        }

        // Adaptive degree graticule
        const gStep = state.camScale < 1200 ? 30 : (state.camScale < 4000 ? 10 : (state.camScale < 9000 ? 5 : 1));
        ctx.strokeStyle = grid; ctx.lineWidth = 1;
        ctx.font = "600 9.5px ui-monospace, Consolas, monospace"; ctx.fillStyle = muted;
        const minVisLon = Math.max(-180, Math.floor(xToLon(state.camX - viewW * 0.5 / state.camScale) / gStep) * gStep);
        const maxVisLon = Math.min(180, Math.ceil(xToLon(state.camX + viewW * 0.5 / state.camScale) / gStep) * gStep);
        const minVisLat = Math.max(-80, Math.floor(yToLat(state.camY + viewH * 0.5 / state.camScale) / gStep) * gStep);
        const maxVisLat = Math.min(80, Math.ceil(yToLat(state.camY - viewH * 0.5 / state.camScale) / gStep) * gStep);
        for (let lon = minVisLon; lon <= maxVisLon; lon += gStep) {
          const sx = projX(lonToX(lon));
          if (sx > 0 && sx < viewW) { ctx.beginPath(); ctx.moveTo(sx, 0); ctx.lineTo(sx, viewH); ctx.stroke(); ctx.fillText(`${lon >= 0 ? lon + "°E" : Math.abs(lon) + "°W"}`, sx + 3, viewH - (state.app === "radar" ? 68 : 8)); }
        }
        for (let lat = minVisLat; lat <= maxVisLat; lat += gStep) {
          const sy = projY(latToY(lat));
          if (sy > 0 && sy < viewH) { ctx.beginPath(); ctx.moveTo(0, sy); ctx.lineTo(viewW, sy); ctx.stroke(); ctx.fillText(`${lat >= 0 ? lat + "°N" : Math.abs(lat) + "°S"}`, 6, sy - 3); }
        }

        // Coastlines (global land for WPI wide view; scoped strictly in Voyage/Ports!)
        ctx.fillStyle = land; ctx.strokeStyle = coast; ctx.lineWidth = isDay ? 1.1 : 0.9;
        if ((state.app === "voyage" || state.app === "ports") && state.scopeBbox) {
          const bb = state.scopeBbox;
          const x0 = projX(lonToX(bb.minLon)), x1 = projX(lonToX(bb.maxLon)), y0 = projY(latToY(bb.maxLat)), y1 = projY(latToY(bb.minLat));
          ctx.strokeStyle = "rgba(245,185,99,0.45)"; ctx.setLineDash([5, 5]); ctx.strokeRect(x0, y0, x1 - x0, y1 - y0); ctx.setLineDash([]);
          ctx.strokeStyle = coast;
          for (const r of state.scopedRings) {
            ctx.beginPath(); ctx.moveTo(projX(lonToX(r[0][1])), projY(latToY(r[0][0])));
            for (let i = 1; i < r.length; i++) ctx.lineTo(projX(lonToX(r[i][1])), projY(latToY(r[i][0])));
            ctx.closePath(); ctx.fill(); ctx.stroke();
          }
        } else if (state.app === "wpi" && (state.wpiRegion !== "ea" || state.camScale < 3500)) {
          ctx.beginPath();
          for (const a of globalLandXY) {
            if (a.length < 6) continue;
            ctx.moveTo(projX(a[0]), projY(a[1]));
            for (let k = 2; k < a.length; k += 2) ctx.lineTo(projX(a[k]), projY(a[k + 1]));
            ctx.closePath();
          }
          ctx.fill(); ctx.stroke();
          if (state.camScale >= 3500) {
            ctx.beginPath();
            for (const a of landXY) {
              ctx.moveTo(projX(a[0]), projY(a[1]));
              for (let k = 2; k < a.length; k += 2) ctx.lineTo(projX(a[k]), projY(a[k + 1]));
              ctx.closePath();
            }
            ctx.fill(); ctx.stroke();
          }
        } else {
          ctx.beginPath();
          for (const a of landXY) {
            ctx.moveTo(projX(a[0]), projY(a[1]));
            for (let k = 2; k < a.length; k += 2) ctx.lineTo(projX(a[k]), projY(a[k + 1]));
            ctx.closePath();
          }
          ctx.fill(); ctx.stroke();
        }

        // Global Shipping Lanes Overlay
        if (state.showLanes) {
          ctx.save();
          ctx.strokeStyle = isDay ? "rgba(15,41,66,0.28)" : "rgba(245,185,99,0.32)";
          ctx.lineWidth = 1.25; ctx.setLineDash([4, 4]);
          ctx.beginPath();
          for (const a of lanesXY) {
            if (a.length < 4) continue;
            ctx.moveTo(projX(a[0]), projY(a[1]));
            for (let k = 2; k < a.length; k += 2) ctx.lineTo(projX(a[k]), projY(a[k + 1]));
          }
          ctx.stroke(); ctx.restore();
        }

        // Ports (skip reference dots during WPI mode since WPI draws its own)
        if (state.showPorts && state.app !== "wpi") {
          ctx.font = "600 9.8px ui-sans-serif, system-ui, sans-serif";
          ctx.fillStyle = isDay ? "rgba(15,41,66,0.68)" : "rgba(203,213,225,0.52)";
          for (const pt of DATA.ports) {
            if (state.scopeBbox && (state.app === "voyage" || state.app === "ports")) {
              if (pt.lat < state.scopeBbox.minLat || pt.lat > state.scopeBbox.maxLat || pt.lon < state.scopeBbox.minLon || pt.lon > state.scopeBbox.maxLon) continue;
            }
            const sx = projX(lonToX(pt.lon)), sy = projY(latToY(pt.lat));
            if (sx < 10 || sx > viewW - 10 || sy < 10 || sy > viewH - 10) continue;
            ctx.beginPath(); ctx.arc(sx, sy, 2.2, 0, Math.PI * 2); ctx.fill();
            ctx.fillText(pt.name, sx + 5, sy + 3);
          }
        }

        // ---- Mode 1: LIVE FLEET RADAR ----
        if (state.app === "radar") {
          const frame = LAKE.replay_frames[state.frameIdx];
          if (state.showTrails) {
            const startF = Math.max(0, state.frameIdx - 24); // trailing 2h wake
            LAKE.vessels.forEach((v, vi) => {
              if (!vesselMatchesFilter(v, frame[vi])) return;
              ctx.beginPath(); let started = false;
              for (let fi = startF; fi <= state.frameIdx; fi++) {
                const pt = LAKE.replay_frames[fi][vi]; if (!pt) continue;
                const sx = projX(lonToX(pt[1])), sy = projY(latToY(pt[0]));
                if (!started) { ctx.moveTo(sx, sy); started = true; } else ctx.lineTo(sx, sy);
              }
              ctx.strokeStyle = v.imo === state.selectedImo ? "#f5b963" : (v.type === "40" ? "rgba(245,158,11,0.42)" : "rgba(34,211,238,0.38)");
              ctx.lineWidth = v.imo === state.selectedImo ? 2.4 : 1.4; ctx.stroke();
            });
          }
          LAKE.vessels.forEach((v, vi) => {
            const pos = frame[vi]; if (!vesselMatchesFilter(v, pos)) return;
            const sx = projX(lonToX(pos[1])), sy = projY(latToY(pos[0]));
            const sel = v.imo === state.selectedImo;
            const col = pos[4] === 1 ? cssVar("--idle-col") : (v.type === "40" ? cssVar("--type40") : cssVar("--type60"));
            if (sel) {
              ctx.beginPath(); ctx.arc(sx, sy, 14, 0, Math.PI * 2);
              ctx.strokeStyle = "#f5b963"; ctx.lineWidth = 2; ctx.stroke();
            }
            if (pos[4] === 1) {
              ctx.beginPath(); ctx.arc(sx, sy, 6, 0, Math.PI * 2);
              ctx.fillStyle = col; ctx.strokeStyle = sea; ctx.lineWidth = 2; ctx.fill(); ctx.stroke();
            } else {
              // Directional FR24/MarineTraffic vessel chevron
              ctx.save(); ctx.translate(sx, sy); ctx.rotate((pos[3] * Math.PI) / 180);
              ctx.beginPath(); ctx.moveTo(0, -10); ctx.lineTo(6.5, 8); ctx.lineTo(0, 4.5); ctx.lineTo(-6.5, 8); ctx.closePath();
              ctx.fillStyle = sel ? "#f5b963" : col; ctx.strokeStyle = sea; ctx.lineWidth = 1.5; ctx.fill(); ctx.stroke();
              ctx.restore();
            }
            ctx.font = sel ? "700 10.5px ui-sans-serif,system-ui,sans-serif" : "600 9.5px ui-sans-serif,system-ui,sans-serif";
            ctx.fillStyle = textPri; ctx.fillText(v.name, sx + 11, sy - 6);
          });
        }

        // ---- Mode 2: 3-TIER GAP CONE ----
        if (state.app === "cone" && state.bundle && state.coneMap) {
          const iv = state.bundle.intervals[String(INTERVALS[state.tIdx])];
          const cl = state.bundle.cumLayers || { kin: [], type: [], imo: [], imoHot: [], dr: [], set50: [] };
          const kinList = (state.coneMode === "active" && iv) ? iv.kin_cells : cl.kin;
          const typeList = (state.coneMode === "active" && iv) ? iv.type_cells : cl.type;
          const imoList = (state.coneMode === "active" && iv) ? iv.imo_cells : cl.imo;
          const imoHotList = (state.coneMode === "active" && iv) ? iv.imo_hot : cl.imoHot;
          const hasT = typeList.length > 0, hasI = imoList.length > 0;
          ctx.lineWidth = 1.15; ctx.strokeStyle = sea;
          if (state.showL1) {
            for (const ci of kinList) { traceHex(ci); ctx.fillStyle = isDay ? "rgba(14,116,144,0.22)" : "#222a4a"; ctx.fill(); ctx.stroke(); }
            if (!hasT && !hasI) {
              const drItems = (state.coneMode === "active" && iv) ? iv.cells.filter(e => e[1] >= 0.005).map(e => [e[0], e[1]]) : cl.dr;
              const maxDr = Math.max(0.05, ...drItems.map(x => x[1]));
              for (const [ci, dp] of drItems) { traceHex(ci); ctx.fillStyle = drColor(Math.pow(dp / maxDr, 0.55)); ctx.fill(); ctx.stroke(); }
              ctx.strokeStyle = "#7dd3fc"; ctx.lineWidth = 1.5;
              for (const ci of ((state.coneMode === "active" && iv) ? iv.set50 : cl.set50)) { traceHex(ci); ctx.stroke(); }
              ctx.lineWidth = 1.15; ctx.strokeStyle = sea;
            }
          }
          if (state.showL2 && hasT) {
            const maxT = typeList[0][1] || 0.1;
            for (const [ci, p] of typeList) { traceHex(ci); ctx.fillStyle = typeColor(Math.pow(Math.min(1, p / maxT), 0.52)); ctx.fill(); ctx.stroke(); }
            if (!hasI) {
              ctx.strokeStyle = "#d8b4fe"; ctx.lineWidth = 1.5;
              if (state.coneMode === "active") { let cs = 0; for (const [ci, p] of typeList) { if (cs < 0.50) { traceHex(ci); ctx.stroke(); } cs += p; } }
              else for (const [ci, p] of typeList) if (p >= maxT * 0.45) { traceHex(ci); ctx.stroke(); }
              ctx.lineWidth = 1.15; ctx.strokeStyle = sea;
            }
          }
          if (state.showL3 && hasI) {
            const maxI = imoList[0][1] || 0.1;
            for (const [ci, p] of imoList) { traceHex(ci); ctx.fillStyle = heatColor(p, maxI); ctx.fill(); ctx.stroke(); }
            ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 1.9;
            for (const ci of imoHotList) { traceHex(ci); ctx.stroke(); }
          }
          if (state.hoverCi >= 0) { traceHex(state.hoverCi); ctx.strokeStyle = "#7dd3fc"; ctx.lineWidth = 2.2; ctx.stroke(); }
          if (state.showTrails) {
            ctx.beginPath(); ctx.moveTo(projX(routeXY[0]), projY(routeXY[1]));
            for (let i = 1; i < VOYAGE_R6.length; i++) ctx.lineTo(projX(routeXY[i * 2]), projY(routeXY[i * 2 + 1]));
            ctx.strokeStyle = isDay ? "rgba(15,41,66,0.2)" : "rgba(255,255,255,0.12)"; ctx.lineWidth = 1.2; ctx.stroke();
          }
          const ox = projX(lonToX(state.activeSc.lon)), oy = projY(latToY(state.activeSc.lat));
          if (state.activeSc.kind === "free") {
            const rad = (state.activeSc.calc_brg * Math.PI) / 180, ax = ox + Math.sin(rad) * 20, ay = oy - Math.cos(rad) * 20;
            ctx.beginPath(); ctx.moveTo(ox, oy); ctx.lineTo(ax, ay); ctx.strokeStyle = "#f5b963"; ctx.lineWidth = 2.4; ctx.stroke();
            ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(ax - Math.sin(rad - 0.55) * 6.5, ay + Math.cos(rad - 0.55) * 6.5); ctx.lineTo(ax - Math.sin(rad + 0.55) * 6.5, ay + Math.cos(rad + 0.55) * 6.5); ctx.closePath(); ctx.fillStyle = "#f5b963"; ctx.fill();
          }
          ctx.beginPath(); ctx.arc(ox, oy, 5.5, 0, Math.PI * 2); ctx.fillStyle = "#f5b963"; ctx.strokeStyle = sea; ctx.lineWidth = 2; ctx.fill(); ctx.stroke();
          if (state.coneMode === "active" && iv && iv.actual) {
            ctx.beginPath(); ctx.arc(projX(lonToX(iv.actual.lon)), projY(latToY(iv.actual.lat)), 5.5, 0, Math.PI * 2);
            ctx.fillStyle = iv.actual.in90 ? "#22c55e" : "#ef4444"; ctx.strokeStyle = "#fff"; ctx.lineWidth = 1.8; ctx.fill(); ctx.stroke();
          }
        }

        // ---- Mode 3: VOYAGE HISTORY (Scoped Vector + Point Zoom) ----
        if (state.app === "voyage") {
          const voy = LAKE.voyages.find(x => x.gvid === state.voyGvid);
          if (voy && voy.pts.length > 1) {
            ctx.beginPath(); ctx.moveTo(projX(lonToX(voy.pts[0][1])), projY(latToY(voy.pts[0][0])));
            for (let i = 1; i < voy.pts.length; i++) ctx.lineTo(projX(lonToX(voy.pts[i][1])), projY(latToY(voy.pts[i][0])));
            ctx.strokeStyle = isDay ? "#0f2942" : "#a78bfa"; ctx.lineWidth = 2.8; ctx.stroke();
            for (const wp of voy.waypoints) {
              const wx = projX(lonToX(wp.lon)), wy = projY(latToY(wp.lat)), act = state.activeWpId === wp.id;
              ctx.beginPath(); ctx.arc(wx, wy, act ? 8.5 : 5.5, 0, Math.PI * 2);
              ctx.fillStyle = act ? "#f5b963" : cssVar("--bg-surface"); ctx.strokeStyle = act ? "#fff" : "#f5b963"; ctx.lineWidth = 2.2; ctx.fill(); ctx.stroke();
              ctx.font = "700 10px ui-monospace, Consolas, monospace"; ctx.fillStyle = textPri;
              ctx.fillText(`${wp.id} ${wp.name}`, wx + 9, wy - 7);
            }
          }
        }

        // ---- Mode 4: PORT ANALYTICS (180d) ----
        if (state.app === "ports") {
          for (const pt of LAKE.ports) {
            const sel = pt.port_id === state.selectedPortId;
            const px = projX(lonToX(pt.lon)), py = projY(latToY(pt.lat));
            const rDeg = pt.radius_nm / 60.0;
            const rPx = Math.max(sel ? 22 : 7, Math.abs(projY(latToY(pt.lat - rDeg)) - py));
            ctx.beginPath(); ctx.arc(px, py, rPx, 0, Math.PI * 2);
            ctx.fillStyle = sel ? "rgba(74,222,128,0.18)" : "rgba(56,189,248,0.12)";
            ctx.strokeStyle = pt.match_status === "MATCHED_WPI" ? (sel ? "#4ade80" : "#38bdf8") : "#fbbf24";
            ctx.lineWidth = sel ? 2.2 : 1.3; ctx.setLineDash(sel ? [5, 4] : []); ctx.fill(); ctx.stroke(); ctx.setLineDash([]);
            if (sel) {
              ctx.font = "700 11px ui-sans-serif, system-ui, sans-serif"; ctx.fillStyle = textPri;
              ctx.fillText(`${pt.name} (${pt.radius_nm} NM radius)`, px + 10, py - 8);
            }
          }
        }

        // ---- Mode 5: CORRIDOR SUMMARY (21 Real O->D Lanes) ----
        if (state.app === "corridors") {
          const maxCnt = Math.max(1, ...CORRIDORS.map(c => c.voyage_count));
          // Draw unselected lanes first
          for (const cor of CORRIDORS) {
            if (cor.key === state.selectedCorridorKey || cor.pts.length < 2) continue;
            ctx.beginPath(); ctx.moveTo(projX(lonToX(cor.pts[0][1])), projY(latToY(cor.pts[0][0])));
            for (let i = 1; i < cor.pts.length; i++) ctx.lineTo(projX(lonToX(cor.pts[i][1])), projY(latToY(cor.pts[i][0])));
            ctx.strokeStyle = isDay ? "rgba(2,132,199,0.34)" : "rgba(56,189,248,0.36)";
            ctx.lineWidth = 1.4 + (cor.voyage_count / maxCnt) * 3.6;
            ctx.stroke();
          }
          const sel = CORRIDORS.find(c => c.key === state.selectedCorridorKey);
          if (sel && sel.pts.length >= 2) {
            ctx.beginPath(); ctx.moveTo(projX(lonToX(sel.pts[0][1])), projY(latToY(sel.pts[0][0])));
            for (let i = 1; i < sel.pts.length; i++) ctx.lineTo(projX(lonToX(sel.pts[i][1])), projY(latToY(sel.pts[i][0])));
            ctx.strokeStyle = "#f5b963"; ctx.lineWidth = 3.8; ctx.stroke();
            // Midpoint arrowhead showing lane direction
            const mi = Math.floor(sel.pts.length / 2);
            const p0 = sel.pts[Math.max(0, mi - 1)], p1 = sel.pts[mi];
            const mx = projX(lonToX(p1[1])), my = projY(latToY(p1[0]));
            const ang = Math.atan2(my - projY(latToY(p0[0])), mx - projX(lonToX(p0[1])));
            ctx.save(); ctx.translate(mx, my); ctx.rotate(ang);
            ctx.beginPath(); ctx.moveTo(9, 0); ctx.lineTo(-6, -6); ctx.lineTo(-3, 0); ctx.lineTo(-6, 6); ctx.closePath();
            ctx.fillStyle = "#f5b963"; ctx.fill(); ctx.restore();
            // Origin & Dest rings
            const op = sel.pts[0], dp = sel.pts[sel.pts.length - 1];
            ctx.beginPath(); ctx.arc(projX(lonToX(op[1])), projY(latToY(op[0])), 6.5, 0, Math.PI * 2);
            ctx.fillStyle = "#4ade80"; ctx.strokeStyle = sea; ctx.lineWidth = 2; ctx.fill(); ctx.stroke();
            ctx.beginPath(); ctx.arc(projX(lonToX(dp[1])), projY(latToY(dp[0])), 6.5, 0, Math.PI * 2);
            ctx.fillStyle = "#f87171"; ctx.strokeStyle = sea; ctx.lineWidth = 2; ctx.fill(); ctx.stroke();
          }
        }

        // ---- Mode 6: spatA H3 DENSITY & DBSCAN HOTSPOTS ----
        if (state.app === "spata") {
          const xySrc = state.spataRes === 6 ? spataC6XY : spataC7XY;
          const met = state.spataMetric;
          let maxV = 1;
          for (const h of state.spataHexes) { const v = met === "vessels" ? h.vessels : (met === "sog" ? h.avgSog : h.pings); if (v > maxV) maxV = v; }
          ctx.lineWidth = 0.7; ctx.strokeStyle = sea;
          for (const h of state.spataHexes) {
            const arr = xySrc[h.idx]; if (!arr) continue;
            const v = met === "vessels" ? h.vessels : (met === "sog" ? h.avgSog : h.pings);
            const ratio = v / maxV;
            let col = "#00f0ff";
            if (ratio > 0.75) col = "#ff5252";
            else if (ratio > 0.50) col = "#ffd700";
            else if (ratio > 0.25) col = "#00ffaa";
            ctx.globalAlpha = 0.36 + ratio * 0.48;
            ctx.fillStyle = col;
            ctx.beginPath(); ctx.moveTo(projX(arr[0]), projY(arr[1]));
            for (let k = 2; k < arr.length; k += 2) ctx.lineTo(projX(arr[k]), projY(arr[k + 1]));
            ctx.closePath(); ctx.fill(); ctx.stroke();
            if (state.spataHoverIdx === h.idx) { ctx.globalAlpha = 1; ctx.strokeStyle = "#fff"; ctx.lineWidth = 2; ctx.stroke(); ctx.strokeStyle = sea; ctx.lineWidth = 0.7; }
          }
          ctx.globalAlpha = 1;
          // Convex hulls + numbered hotspot centroids
          state.spataClusters.forEach((cl, idx) => {
            const pal = HULL_PALETTE[idx % HULL_PALETTE.length];
            if (cl.hullXY.length >= 3) {
              ctx.beginPath(); ctx.moveTo(projX(cl.hullXY[0][0]), projY(cl.hullXY[0][1]));
              for (let i = 1; i < cl.hullXY.length; i++) ctx.lineTo(projX(cl.hullXY[i][0]), projY(cl.hullXY[i][1]));
              ctx.closePath();
              ctx.fillStyle = pal.fill; ctx.strokeStyle = pal.border; ctx.lineWidth = 2.2;
              ctx.setLineDash([5, 4]); ctx.fill(); ctx.stroke(); ctx.setLineDash([]);
            }
            const cx = projX(lonToX(cl.centerLon)), cy = projY(latToY(cl.centerLat));
            ctx.beginPath(); ctx.arc(cx, cy, 10, 0, Math.PI * 2);
            ctx.fillStyle = pal.border; ctx.strokeStyle = sea; ctx.lineWidth = 2; ctx.fill(); ctx.stroke();
            ctx.font = "700 9.5px ui-monospace, Consolas, monospace"; ctx.fillStyle = "#0b101b"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
            ctx.fillText(String(idx + 1), cx, cy + 0.5);
            ctx.textAlign = "left"; ctx.textBaseline = "alphabetic";
          });
        }

        // ---- Mode 7: ANOMALIES & LAKE HEALTH ----
        if (state.app === "anomalies") {
          const list = getActiveAnomalies();
          for (const a of list) {
            const sel = a.id === state.selectedAnomId;
            const px = projX(lonToX(a.lon)), py = projY(latToY(a.lat));
            if (a.prev_lat !== null && a.prev_lon !== null && a.prev_lat !== undefined) {
              const ox = projX(lonToX(a.prev_lon)), oy = projY(latToY(a.prev_lat));
              ctx.beginPath(); ctx.moveTo(ox, oy); ctx.lineTo(px, py);
              ctx.strokeStyle = a.type === "GNSS_SPOOFING" ? "#f87171" : "#f5b963";
              ctx.lineWidth = sel ? 2.6 : 1.5; ctx.setLineDash([5, 4]); ctx.stroke(); ctx.setLineDash([]);
              ctx.beginPath(); ctx.arc(ox, oy, sel ? 4.5 : 3, 0, Math.PI * 2);
              ctx.fillStyle = "#38bdf8"; ctx.fill();
            }
            const col = a.severity === "HIGH" ? "#f87171" : "#fbbf24";
            if (sel) {
              ctx.beginPath(); ctx.arc(px, py, 14, 0, Math.PI * 2);
              ctx.strokeStyle = "#fff"; ctx.lineWidth = 2; ctx.stroke();
            }
            ctx.beginPath(); ctx.arc(px, py, sel ? 7.5 : 5.2, 0, Math.PI * 2);
            ctx.fillStyle = col; ctx.strokeStyle = sea; ctx.lineWidth = 1.6; ctx.fill(); ctx.stroke();
            if (sel || state.anomHoverId === a.id) {
              ctx.font = "700 10px ui-monospace, Consolas, monospace"; ctx.fillStyle = textPri;
              ctx.fillText(`${a.id} · ${a.type}`, px + 11, py - 6);
            }
          }
        }

        // ---- Mode 8: REFERENCE WPI PORTS (3,804 NGA Ports + H3 Res-3/4) ----
        if (state.app === "wpi") {
          if (state.wpiH3Mode !== "off") {
            const cells = state.wpiH3Mode === "r3" ? wpiR3 : wpiR4;
            ctx.lineWidth = 0.7; ctx.strokeStyle = isDay ? "rgba(15,41,66,0.22)" : "rgba(15,23,42,0.55)";
            for (const c of cells) {
              ctx.fillStyle = c.cnt >= 10 ? "rgba(248,113,113,0.46)" : (c.cnt >= 3 ? "rgba(245,185,99,0.40)" : "rgba(56,189,248,0.28)");
              ctx.beginPath(); ctx.moveTo(projX(c.xy[0]), projY(c.xy[1]));
              for (let k = 2; k < c.xy.length; k += 2) ctx.lineTo(projX(c.xy[k]), projY(c.xy[k + 1]));
              ctx.closePath(); ctx.fill(); ctx.stroke();
            }
          }
          for (const wi of state.wpiFiltered) {
            const p = WPI.ports[wi];
            const px = projX(lonToX(p[6])), py = projY(latToY(p[5]));
            if (px < -10 || px > viewW + 10 || py < -10 || py > viewH + 10) continue;
            const sel = wi === state.selectedWpiIdx;
            if (sel) continue;
            ctx.fillStyle = WPI_SIZE_COLORS[p[4]] || "#94a3b8";
            ctx.beginPath(); ctx.arc(px, py, state.camScale < 1600 ? 2.2 : (p[4] === "L" ? 4.2 : 3.0), 0, Math.PI * 2); ctx.fill();
          }
          if (state.selectedWpiIdx >= 0 && WPI.ports[state.selectedWpiIdx]) {
            const p = WPI.ports[state.selectedWpiIdx];
            const px = projX(lonToX(p[6])), py = projY(latToY(p[5]));
            const rDeg = (p[7] || 1.5) / 60.0;
            const rPx = Math.max(12, Math.abs(projY(latToY(p[5] - rDeg)) - py));
            ctx.beginPath(); ctx.arc(px, py, rPx, 0, Math.PI * 2);
            ctx.fillStyle = "rgba(251,191,36,0.20)"; ctx.strokeStyle = "#fbbf24"; ctx.lineWidth = 2;
            ctx.setLineDash([4, 3]); ctx.fill(); ctx.stroke(); ctx.setLineDash([]);
            ctx.beginPath(); ctx.arc(px, py, 5, 0, Math.PI * 2);
            ctx.fillStyle = "#fff"; ctx.strokeStyle = "#fbbf24"; ctx.lineWidth = 2; ctx.fill(); ctx.stroke();
            ctx.font = "700 10.5px ui-sans-serif, system-ui, sans-serif"; ctx.fillStyle = textPri;
            ctx.fillText(`${p[1]} (${p[7]} NM)`, px + 10, py - 8);
          }
        }
        ctx.restore();
      }

      // ---- Drawer Renderers ----
      function renderDrawer() {
        const kicker = document.getElementById("drawerKicker");
        const title = document.getElementById("drawerTitle");
        const sub = document.getElementById("drawerSub");
        const body = document.getElementById("drawerBody");
        document.getElementById("contextDrawer").classList.toggle("hidden", !state.drawerOpen);

        if (state.app === "radar") {
          const frame = LAKE.replay_frames[state.frameIdx];
          const vi = LAKE.vessels.findIndex(v => v.imo === state.selectedImo);
          const v = LAKE.vessels[vi] || LAKE.vessels[0];
          const pos = frame[LAKE.vessels.indexOf(v)];
          kicker.textContent = "LIVE FLEET RADAR · FR24 VIEW";
          title.textContent = v.name;
          sub.textContent = `${v.imo} · Type ${v.type} · ${v.imo_valid ? "Checksum OK" : "Invalid IMO"}`;
          const movingCnt = frame.filter(p => p && p[4] === 0).length;
          body.innerHTML = `
            <div class="kpi-grid">
              <div class="kpi-card"><div class="kpi-v">${pos ? pos[2].toFixed(1) + " kt" : "—"}</div><div class="kpi-l">Calc Speed (${pos ? pos[7] : "—"})</div></div>
              <div class="kpi-card"><div class="kpi-v">${pos ? pos[3].toFixed(0) + "° " + BIN_NAMES_8[bearingBin8(pos[3])] : "—"}</div><div class="kpi-l">Calc Bearing (N=0°)</div></div>
              <div class="kpi-card"><div class="kpi-v">${pos ? pos[0].toFixed(3) + "°N" : "—"}</div><div class="kpi-l">${pos ? pos[1].toFixed(3) + "°E" : "—"}</div></div>
              <div class="kpi-card"><div class="kpi-v">${movingCnt} / ${LAKE.vessels.length}</div><div class="kpi-l">Fleet moving now</div></div>
            </div>
            <div class="row-meta">H3 Res-8: <code>${pos ? pos[5] : "—"}</code> · Total pings: ${v.ping_count.toLocaleString()}</div>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;">
              <button type="button" class="cta-btn" id="jumpConeBtn">Run 3-Tier Gap Cone</button>
              <button type="button" class="cta-btn" id="jumpVoyBtn">Voyage History</button>
            </div>
            <div class="nav-lbl" style="color:var(--text-muted);padding:0;">Fleet Roster (6 Real Vessels)</div>
            <div class="list-stack">
              ${LAKE.vessels.map((vv, idx) => {
                const fp = frame[idx];
                return `<button type="button" class="row-btn ${vv.imo === state.selectedImo ? "active" : ""}" data-imo="${vv.imo}">
                  <span><strong>${vv.name}</strong><br/><span class="row-meta">Type ${vv.type} · ${vv.imo}</span></span>
                  <span class="${fp && fp[4] === 0 ? "pill-ok" : "pill-warn"}">${fp && fp[4] === 0 ? fp[2].toFixed(1) + " kt" : "IDLE"}</span>
                </button>`;
              }).join("")}
            </div>`;
          body.querySelectorAll("[data-imo]").forEach(b => b.addEventListener("click", () => {
            state.selectedImo = b.dataset.imo;
            const idx = LAKE.vessels.findIndex(x => x.imo === state.selectedImo);
            const fp = LAKE.replay_frames[state.frameIdx][idx];
            renderDrawer();
            if (fp) animateTo(lonToX(fp[1]) + (state.drawerOpen ? 168 / Math.max(12000, state.camScale) : 0), latToY(fp[0]), Math.max(18000, state.camScale));
          }));
          document.getElementById("jumpConeBtn").addEventListener("click", () => switchApp("cone"));
          document.getElementById("jumpVoyBtn").addEventListener("click", () => { state.voyImo = v.imo; const firstV = LAKE.voyages.find(x => x.imo === v.imo); if (firstV) state.voyGvid = firstV.gvid; switchApp("voyage"); });
        } else if (state.app === "cone") {
          const tm = INTERVALS[state.tIdx], iv = state.bundle.intervals[String(tm)];
          const cl = state.bundle.cumLayers || { kin: [], type: [], imo: [], imoHot: [] };
          const kCnt = (state.coneMode === "active" && iv) ? iv.kin_cells.length : cl.kin.length;
          const tCnt = (state.coneMode === "active" && iv) ? iv.type_cells.length : cl.type.length;
          const iCnt = (state.coneMode === "active" && iv) ? iv.imo_cells.length : cl.imo.length;
          const hCnt = (state.coneMode === "active" && iv) ? iv.imo_hot.length : cl.imoHot.length;
          const dg = state.bundle.diag;
          kicker.textContent = "3-TIER KINEMATIC GAP CONE (H3 RES 6)";
          title.textContent = state.activeSc.kind === "free" ? `Free Pin · ${state.activeSc.lat.toFixed(2)}°N, ${state.activeSc.lon.toFixed(2)}°E` : `${state.activeSc.id || "Live"} · ${state.activeSc.title || "Route Ping"}`;
          sub.textContent = `calc_sog ${state.activeSc.calc_sog.toFixed(1)} kt · ${state.activeSc.calc_brg.toFixed(1)}° ${BIN_NAMES_8[bearingBin8(state.activeSc.calc_brg)]} · ${(dg && dg.n_mem > 0) ? `1h track ${(dg.m_imo * 100).toFixed(0)}%/${(dg.m_type * 100).toFixed(0)}%` : "1h track: N/A"}`;
          body.innerHTML = `
            <div class="cred-legend"><span>IMO ${(iv.w_imo * 100).toFixed(0)}%</span><span>Type 60 ${(iv.w_type * 100).toFixed(0)}%</span><span>DR ${(iv.w_dr * 100).toFixed(0)}%</span></div>
            <div class="cred-bar"><div class="cb-imo" style="width:${(iv.w_imo * 100).toFixed(1)}%"></div><div class="cb-type" style="width:${(iv.w_type * 100).toFixed(1)}%"></div><div class="cb-dr" style="width:${(iv.w_dr * 100).toFixed(1)}%"></div></div>
            <div class="list-stack">
              <label class="toggle-row"><span><i class="swatch" style="background:#222a4a;border:1px solid #475569"></i>L1 · Kinematics</span><span class="cnt-tag">${kCnt} cells</span><input type="checkbox" id="cL1" ${state.showL1 ? "checked" : ""}/></label>
              <label class="toggle-row ${tCnt === 0 ? "is-empty" : ""}"><span><i class="swatch" style="background:#8b5cf6"></i>L2 · Same Vessel Type</span><span class="cnt-tag">${tCnt} cells</span><input type="checkbox" id="cL2" ${state.showL2 ? "checked" : ""}/></label>
              <label class="toggle-row ${iCnt === 0 ? "is-empty" : ""}"><span><i class="swatch" style="background:#f5b963;border:1px solid #fff"></i>L3 · IMO hot-spots</span><span class="cnt-tag">${iCnt > 0 ? iCnt + " (" + hCnt + " hot)" : "0 (no IMO)"}</span><input type="checkbox" id="cL3" ${state.showL3 ? "checked" : ""}/></label>
            </div>
            <div>
              <div style="display:flex;justify-content:space-between;font-family:var(--font-mono);font-size:10px;"><span>Gap Horizon</span><strong>T+${tm}m</strong></div>
              <input type="range" id="coneTSlider" min="0" max="7" step="1" value="${state.tIdx}" />
            </div>
            <div class="seg-group c3">
              <button type="button" class="seg-btn ${state.maturity === "day1" ? "active" : ""}" data-mat="day1">Day 1 (0)</button>
              <button type="button" class="seg-btn ${state.maturity === "wk1" ? "active" : ""}" data-mat="wk1">Week 1</button>
              <button type="button" class="seg-btn ${state.maturity === "full" ? "active" : ""}" data-mat="full">Day 60</button>
            </div>
            <div class="seg-group">
              <button type="button" class="seg-btn ${state.coneMode === "active" ? "active" : ""}" data-cm="active">Active Wave</button>
              <button type="button" class="seg-btn ${state.coneMode === "cum" ? "active" : ""}" data-cm="cum">Cumulative 3h</button>
            </div>
            <div class="list-stack">
              ${DATA.scenarios.map(sc => `<button type="button" class="row-btn ${state.scenarioId === sc.id ? "active" : ""}" data-sc="${sc.id}"><span><strong>${sc.id}</strong> · ${sc.title}</span><span class="row-meta">${sc.calc_brg.toFixed(0)}°</span></button>`).join("")}
            </div>
            <div class="row-meta">Tip: click anywhere on water to drop a free pin with k≤2 buffer &amp; heading controls.</div>`;
          document.getElementById("cL1").addEventListener("change", e => { state.showL1 = e.target.checked; render(); });
          document.getElementById("cL2").addEventListener("change", e => { state.showL2 = e.target.checked; render(); });
          document.getElementById("cL3").addEventListener("change", e => { state.showL3 = e.target.checked; render(); });
          const ts = document.getElementById("coneTSlider"); syncRange(ts);
          ts.addEventListener("input", () => { state.tIdx = Number(ts.value); syncRange(ts); renderDrawer(); render(); });
          body.querySelectorAll("[data-mat]").forEach(b => b.addEventListener("click", () => setConeMaturity(b.dataset.mat)));
          body.querySelectorAll("[data-cm]").forEach(b => b.addEventListener("click", () => { state.coneMode = b.dataset.cm; renderDrawer(); render(); }));
          body.querySelectorAll("[data-sc]").forEach(b => b.addEventListener("click", () => loadConeScenario(DATA.scenarios.find(x => x.id === b.dataset.sc), true)));
        } else if (state.app === "voyage") {
          const vList = LAKE.voyages.filter(x => x.imo === state.voyImo);
          const voy = LAKE.voyages.find(x => x.gvid === state.voyGvid) || vList[0] || LAKE.voyages[0];
          state.voyGvid = voy.gvid;
          kicker.textContent = "VOYAGE HISTORY · SCOPED VECTORS";
          title.textContent = `${voy.origin} → ${voy.dest}`;
          sub.textContent = `${voy.vessel} · ${voy.voyage_id} · ${voy.duration} · ${voy.distance_nm} NM`;
          body.innerHTML = `
            <div style="display:flex;gap:5px;flex-wrap:wrap;">
              ${LAKE.vessels.map(vv => `<button type="button" class="chip-btn ${vv.imo === state.voyImo ? "active" : ""}" data-vimo="${vv.imo}">${vv.name.split(" ")[0]}</button>`).join("")}
            </div>
            <div class="kpi-grid">
              <div class="kpi-card"><div class="kpi-v">${voy.distance_nm} NM</div><div class="kpi-l">${voy.avg_sog} avg / ${voy.max_sog} max kt</div></div>
              <div class="kpi-card"><div class="kpi-v">${voy.ping_count}</div><div class="kpi-l">Prior dwell: ${voy.prior_dwell}</div></div>
            </div>
            <div class="nav-lbl" style="color:var(--text-muted);padding:0;">Click Point to Zoom (Minimal Vector Scope)</div>
            <div class="list-stack">
              <button type="button" class="row-btn ${!state.activeWpId ? "active" : ""}" id="btnFitVoy"><span><strong>Fit Whole Voyage</strong></span><span class="row-meta">${voy.origin} ↔ ${voy.dest}</span></button>
              ${voy.waypoints.map(wp => `<button type="button" class="row-btn ${state.activeWpId === wp.id ? "active" : ""}" data-wp="${wp.id}"><span><strong>${wp.id}</strong> · ${wp.name}</span><span class="row-meta">${wp.sog} kt · ${wp.brg}°</span></button>`).join("")}
            </div>
            <div class="nav-lbl" style="color:var(--text-muted);padding:0;">Sampled Voyages (${LAKE.fleet_totals.voyage_count} fleet total)</div>
            <div class="list-stack">
              ${vList.map(x => `<button type="button" class="row-btn ${x.gvid === state.voyGvid ? "active" : ""}" data-gvid="${x.gvid}"><span><strong>${x.voyage_id}</strong> ${x.origin}→${x.dest}</span><span class="row-meta">${x.distance_nm} NM</span></button>`).join("")}
            </div>`;
          body.querySelectorAll("[data-vimo]").forEach(b => b.addEventListener("click", () => {
            state.voyImo = b.dataset.vimo; const first = LAKE.voyages.find(x => x.imo === state.voyImo);
            if (first) state.voyGvid = first.gvid; state.activeWpId = null; refreshVoyageScope(false);
          }));
          body.querySelectorAll("[data-gvid]").forEach(b => b.addEventListener("click", () => {
            state.voyGvid = b.dataset.gvid; state.activeWpId = null; refreshVoyageScope(false);
          }));
          document.getElementById("btnFitVoy").addEventListener("click", () => { state.activeWpId = null; renderDrawer(); fitActiveView(false); });
          body.querySelectorAll("[data-wp]").forEach(b => b.addEventListener("click", () => {
            const wp = voy.waypoints.find(w => w.id === b.dataset.wp); if (!wp) return;
            state.activeWpId = wp.id; renderDrawer();
            const c = cameraForBounds(wp.lat - wp.span * 0.5, wp.lat + wp.span * 0.5, wp.lon - wp.span * 0.68, wp.lon + wp.span * 0.68, 0.14);
            animateTo(c.x, c.y, c.scale, false);
          }));
        } else if (state.app === "ports") {
          const pt = LAKE.ports.find(x => x.port_id === state.selectedPortId) || LAKE.ports[0];
          const calls = LAKE.port_calls[pt.port_id] || [];
          kicker.textContent = "PORT ANALYTICS · 180-DAY EXPOSURE";
          title.textContent = pt.name;
          sub.textContent = `${pt.port_id} · ${pt.match_status} · ${pt.country} (${pt.unlocode})`;
          body.innerHTML = `
            <div class="kpi-grid">
              <div class="kpi-card"><div class="kpi-v">${pt.calls}</div><div class="kpi-l">Calls (180d) · ${pt.hulls_imo} IMOs</div></div>
              <div class="kpi-card"><div class="kpi-v">${pt.median_dwell_h}h</div><div class="kpi-l">Median dwell (mean ${pt.mean_dwell_h}h)</div></div>
              <div class="kpi-card"><div class="kpi-v">${pt.radius_nm} NM</div><div class="kpi-l">Policy geodesic radius</div></div>
              <div class="kpi-card"><div class="kpi-v">${pt.harbor_size}</div><div class="kpi-l">Shelter: ${pt.shelter}</div></div>
            </div>
            <div class="row-meta">Pilotage: ${pt.pilotage} · Tugs: ${pt.tugs} · Swell: ${pt.swell_rest}</div>
            <div class="list-stack">
              ${LAKE.ports.map(p => `<button type="button" class="row-btn ${p.port_id === state.selectedPortId ? "active" : ""}" data-pid="${p.port_id}">
                <span><strong>${p.name}</strong><br/><span class="row-meta">${p.match_status === "MATCHED_WPI" ? p.unlocode : "Synthetic H3-7"}</span></span>
                <span class="${p.match_status === "MATCHED_WPI" ? "pill-ok" : "pill-warn"}">${p.calls} calls</span>
              </button>`).join("")}
            </div>
            <div class="nav-lbl" style="color:var(--text-muted);padding:0;">Recent Port Calls</div>
            <table class="mini-table">
              <thead><tr><th>Vessel</th><th>Arrival</th><th>Dwell</th></tr></thead>
              <tbody>${calls.slice(0, 6).map(c => `<tr><td>${c.vessel.split(" ")[0]}</td><td>${c.arr.slice(5, 16).replace("T", " ")}</td><td>${c.dwell_h}h</td></tr>`).join("")}</tbody>
            </table>`;
          body.querySelectorAll("[data-pid]").forEach(b => b.addEventListener("click", () => {
            state.selectedPortId = b.dataset.pid; refreshPortScope(false);
          }));
        } else if (state.app === "corridors") {
          const sel = CORRIDORS.find(c => c.key === state.selectedCorridorKey) || CORRIDORS[0];
          if (sel) state.selectedCorridorKey = sel.key;
          kicker.textContent = "CORRIDOR SUMMARY · GOLD PLUG";
          title.textContent = sel ? sel.label : "21 Maritime Corridors";
          sub.textContent = sel ? `${sel.voyage_count} voyages · ${sel.unique_vessels} hull(s) · ${sel.total_nm.toLocaleString()} NM total` : "gold/analytic_events";
          body.innerHTML = `
            <div class="kpi-grid">
              <div class="kpi-card"><div class="kpi-v">${CORRIDORS.length}</div><div class="kpi-l">Active O→D lanes (${LAKE.fleet_totals.voyage_count} voy)</div></div>
              <div class="kpi-card"><div class="kpi-v">${sel ? sel.avg_sog + " kt" : "—"}</div><div class="kpi-l">Lane avg speed</div></div>
              <div class="kpi-card"><div class="kpi-v">${sel ? sel.avg_nm + " NM" : "—"}</div><div class="kpi-l">Avg distance / leg</div></div>
              <div class="kpi-card"><div class="kpi-v">${sel ? sel.avg_dwell_h + "h" : "—"}</div><div class="kpi-l">Avg prior dwell</div></div>
            </div>
            <button type="button" class="cta-btn" id="btnJumpLaneVoy">Inspect Voyages on This Lane</button>
            <div class="nav-lbl" style="color:var(--text-muted);padding:2px 0;">Ranked O→D Corridors (21 Real)</div>
            <div class="list-stack">
              ${CORRIDORS.map(c => `<button type="button" class="row-btn ${c.key === state.selectedCorridorKey ? "active" : ""}" data-ckey="${c.key}">
                <span><strong>${c.origin} → ${c.dest}</strong><br/><span class="row-meta">${c.avg_nm} NM avg · ${c.avg_sog} kt · ${c.unique_vessels} hull(s)</span></span>
                <span class="pill-ok">${c.voyage_count}</span>
              </button>`).join("")}
            </div>`;
          body.querySelectorAll("[data-ckey]").forEach(b => b.addEventListener("click", () => {
            state.selectedCorridorKey = b.dataset.ckey;
            const c = CORRIDORS.find(x => x.key === state.selectedCorridorKey);
            renderDrawer();
            if (c && c.pts.length >= 2) {
              let mnLa = 90, mxLa = -90, mnLo = 180, mxLo = -180;
              for (const [la, lo] of c.pts) { mnLa = Math.min(mnLa, la); mxLa = Math.max(mxLa, la); mnLo = Math.min(mnLo, lo); mxLo = Math.max(mxLo, lo); }
              const cam = cameraForBounds(mnLa - 0.18, mxLa + 0.18, mnLo - 0.24, mxLo + 0.24, 0.12);
              animateTo(cam.x, cam.y, cam.scale, false);
            } else render();
          }));
          document.getElementById("btnJumpLaneVoy").addEventListener("click", () => {
            if (!sel) return;
            const match = LAKE.voyages.find(v => v.origin_id === sel.origin_id && v.dest_id === sel.dest_id)
              || LAKE.voyages.find(v => v.imo === sel.rep_imo);
            if (match) { state.voyImo = match.imo; state.voyGvid = match.gvid; switchApp("voyage"); }
            else toast("No sampled voyage in 48-leg preview for this lane");
          });
        } else if (state.app === "spata") {
          kicker.textContent = "SPATA · H3 DENSITY & DBSCAN";
          title.textContent = `${state.spataActivePings.toLocaleString()} Active Pings`;
          sub.textContent = `${SPATA.date_range} · ${state.spataHexes.length} H3 Res-${state.spataRes} cells · ${state.spataClusters.length} hotspot(s)`;
          body.innerHTML = `
            <div class="kpi-grid">
              <div class="kpi-card"><div class="kpi-v">${state.spataHexes.length}</div><div class="kpi-l">Active H3 Res-${state.spataRes} cells</div></div>
              <div class="kpi-card"><div class="kpi-v">${state.spataClusters.length}</div><div class="kpi-l">DBSCAN hotspots</div></div>
            </div>
            <div class="seg-group c3">
              <button type="button" class="seg-btn ${state.spataStartH === 0 && state.spataEndH === 24 ? "active" : ""}" data-shift="all">All 24h</button>
              <button type="button" class="seg-btn ${state.spataStartH === 6 && state.spataEndH === 18 ? "active" : ""}" data-shift="day">Day 06–18</button>
              <button type="button" class="seg-btn ${state.spataStartH === 18 && state.spataEndH === 6 ? "active" : ""}" data-shift="night">Night 18–06</button>
            </div>
            <div style="display:grid;grid-template-columns:44px 1fr 34px;align-items:center;gap:5px;font-family:var(--font-mono);font-size:9.6px;">
              <label for="spStartH">Start</label>
              <input type="range" id="spStartH" min="0" max="24" step="1" value="${state.spataStartH}" />
              <span style="text-align:right;">${String(state.spataStartH).padStart(2, "0")}Z</span>
            </div>
            <div style="display:grid;grid-template-columns:44px 1fr 34px;align-items:center;gap:5px;font-family:var(--font-mono);font-size:9.6px;">
              <label for="spEndH">End</label>
              <input type="range" id="spEndH" min="0" max="24" step="1" value="${state.spataEndH}" />
              <span style="text-align:right;">${String(state.spataEndH).padStart(2, "0")}Z</span>
            </div>
            <div class="day-row">
              ${DOW_LABELS.map((lbl, i) => `<button type="button" class="day-pill ${state.spataDows[i] ? "active" : ""}" data-dow="${i}">${lbl}</button>`).join("")}
            </div>
            <div class="seg-group">
              <button type="button" class="seg-btn ${state.spataRes === 7 ? "active" : ""}" data-sres="7">H3 Res 7</button>
              <button type="button" class="seg-btn ${state.spataRes === 6 ? "active" : ""}" data-sres="6">H3 Res 6 (rollup)</button>
            </div>
            <div class="seg-group c3">
              <button type="button" class="seg-btn ${state.spataMetric === "pings" ? "active" : ""}" data-smet="pings">Pings</button>
              <button type="button" class="seg-btn ${state.spataMetric === "vessels" ? "active" : ""}" data-smet="vessels">Vessels</button>
              <button type="button" class="seg-btn ${state.spataMetric === "sog" ? "active" : ""}" data-smet="sog">Avg SOG</button>
            </div>
            <div style="display:grid;grid-template-columns:50px 1fr 44px;align-items:center;gap:5px;font-family:var(--font-mono);font-size:9.6px;">
              <label for="spEps">eps km</label>
              <input type="range" id="spEps" min="2" max="30" step="1" value="${state.spataEpsKm}" />
              <span style="text-align:right;">${state.spataEpsKm} km</span>
            </div>
            <div style="display:grid;grid-template-columns:50px 1fr 44px;align-items:center;gap:5px;font-family:var(--font-mono);font-size:9.6px;">
              <label for="spMinPts">minPts</label>
              <input type="range" id="spMinPts" min="50" max="3000" step="50" value="${state.spataMinPts}" />
              <span style="text-align:right;">${state.spataMinPts}</span>
            </div>
            <div style="display:grid;grid-template-columns:50px 1fr 44px;align-items:center;gap:5px;font-family:var(--font-mono);font-size:9.6px;">
              <label for="spTopN">Top-N</label>
              <input type="range" id="spTopN" min="1" max="12" step="1" value="${state.spataTopN}" />
              <span style="text-align:right;">${state.spataTopN}</span>
            </div>
            <div class="nav-lbl" style="color:var(--text-muted);padding:2px 0;">Top Activity Hotspots</div>
            <div class="list-stack">
              ${state.spataClusters.length ? state.spataClusters.map((cl, idx) => {
                const pal = HULL_PALETTE[idx % HULL_PALETTE.length];
                return `<button type="button" class="row-btn" data-fly="${idx}">
                  <span><strong style="color:${pal.border}">#${idx + 1} Node</strong> · ${cl.members.length} hexes<br/><span class="row-meta">${cl.pings.toLocaleString()} pings · ${cl.vessels} ships · ${cl.avgSog.toFixed(1)} kt</span></span>
                  <span class="pill-ok">Fly ↗</span>
                </button>`;
              }).join("") : `<div class="row-meta" style="padding:8px;text-align:center;">No clusters formed. Widen UTC/weekday window or lower minPts.</div>`}
            </div>`;
          const spRefresh = () => { runSpataPipeline(); renderDrawer(); render(); };
          body.querySelectorAll("[data-shift]").forEach(b => b.addEventListener("click", () => {
            if (b.dataset.shift === "all") { state.spataStartH = 0; state.spataEndH = 24; }
            else if (b.dataset.shift === "day") { state.spataStartH = 6; state.spataEndH = 18; }
            else { state.spataStartH = 18; state.spataEndH = 6; }
            spRefresh();
          }));
          ["spStartH", "spEndH", "spEps", "spMinPts", "spTopN"].forEach(id => syncRange(document.getElementById(id)));
          document.getElementById("spStartH").addEventListener("change", e => { state.spataStartH = Number(e.target.value); spRefresh(); });
          document.getElementById("spEndH").addEventListener("change", e => { state.spataEndH = Number(e.target.value); spRefresh(); });
          document.getElementById("spEps").addEventListener("change", e => { state.spataEpsKm = Number(e.target.value); spRefresh(); });
          document.getElementById("spMinPts").addEventListener("change", e => { state.spataMinPts = Number(e.target.value); spRefresh(); });
          document.getElementById("spTopN").addEventListener("change", e => { state.spataTopN = Number(e.target.value); spRefresh(); });
          body.querySelectorAll("[data-dow]").forEach(b => b.addEventListener("click", () => { const i = Number(b.dataset.dow); state.spataDows[i] = !state.spataDows[i]; spRefresh(); }));
          body.querySelectorAll("[data-sres]").forEach(b => b.addEventListener("click", () => { state.spataRes = Number(b.dataset.sres); spRefresh(); }));
          body.querySelectorAll("[data-smet]").forEach(b => b.addEventListener("click", () => { state.spataMetric = b.dataset.smet; renderDrawer(); render(); }));
          body.querySelectorAll("[data-fly]").forEach(b => b.addEventListener("click", () => {
            const cl = state.spataClusters[Number(b.dataset.fly)]; if (!cl) return;
            const cam = cameraForBounds(cl.centerLat - 0.14, cl.centerLat + 0.14, cl.centerLon - 0.18, cl.centerLon + 0.18, 0.15);
            animateTo(cam.x, cam.y, cam.scale, false);
          }));
        } else if (state.app === "anomalies") {
          const list = getActiveAnomalies();
          const sel = list.find(a => a.id === state.selectedAnomId) || list[0] || null;
          if (sel) state.selectedAnomId = sel.id;
          const h = ANOM.health || {}, jsd = ANOM.jsd || {};
          kicker.textContent = "ANOMALIES · MEDALLION HEALTH & JSD";
          title.textContent = `${list.length} Alerts (${state.anomSource === "62d" ? "62-Day Lake" : "Legacy Gold"})`;
          sub.textContent = `JSD Predictability: ${jsd.corridor_predictability_index ?? "—"} (${(jsd.markov_states_evaluated || 0).toLocaleString()} states)`;
          body.innerHTML = `
            <div class="seg-group">
              <button type="button" class="seg-btn ${state.anomSource === "62d" ? "active" : ""}" data-asrc="62d">62-Day Fleet (${ANOM.anoms_62d.length})</button>
              <button type="button" class="seg-btn ${state.anomSource === "legacy" ? "active" : ""}" data-asrc="legacy">Legacy Gold (${ANOM.anoms_legacy.length})</button>
            </div>
            <div style="display:flex;flex-wrap:wrap;gap:4px;">
              ${[["ALL","All"],["DARK_AIS_GAP","Gap"],["GNSS_SPOOFING","Spoof"],["IDENTITY_MULTIPLEXING","Mux"],["OFFSHORE_LOITERING","Loiter"],["OTHER","Other"]].map(([k,lbl]) =>
                `<button type="button" class="chip-btn ${state.anomType === k ? "active" : ""}" data-atype="${k}">${lbl}</button>`
              ).join("")}
            </div>
            ${sel ? `<div class="anom-card">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                <strong>${sel.id} · ${sel.vessel}</strong>
                <span class="${sel.severity === "HIGH" ? "pill-hi" : "pill-warn"}">${sel.severity}</span>
              </div>
              <div class="row-meta">${sel.type} · ${sel.utc} · ${sel.imo}</div>
              <div style="font-size:10.6px;">${sel.detail}</div>
              <div class="row-meta">H3 Res-8: <code>${sel.h3_res8 || "—"}</code> · ${sel.lat.toFixed(4)}°N, ${sel.lon.toFixed(4)}°E</div>
              ${(sel.type === "DARK_AIS_GAP" && sel.prev_lat !== null && sel.prev_lat !== undefined)
                ? `<button type="button" class="cta-btn" id="btnAnomGapCone">Run 3-Tier Gap Cone at Blackout Start</button>` : ""}
            </div>` : `<div class="row-meta">No alerts match this filter.</div>`}
            <div class="nav-lbl" style="color:var(--text-muted);padding:2px 0;">Alert Queue (${Math.min(list.length, 40)} of ${list.length} shown)</div>
            <div class="list-stack" style="max-height:200px;overflow-y:auto;">
              ${list.slice(0, 40).map(a => `<button type="button" class="row-btn ${a.id === state.selectedAnomId ? "active" : ""}" data-aid="${a.id}">
                <span><strong>${a.id}</strong> ${a.vessel.split(" ")[0]}<br/><span class="row-meta">${a.type} · ${a.utc.slice(5, 16).replace("T", " ")}</span></span>
                <span class="${a.severity === "HIGH" ? "pill-hi" : "pill-warn"}">${a.severity}</span>
              </button>`).join("")}
            </div>
            <div class="nav-lbl" style="color:var(--text-muted);padding:2px 0;">Medallion Lake Health &amp; Governance</div>
            <div class="tier-grid">
              <div class="tier-box"><div class="tv">${h.raw_files ?? 0}</div><div class="tl">Raw CSV</div></div>
              <div class="tier-box"><div class="tv">${((h.bronze_pings || 0) / 1000).toFixed(0)}k / ${h.bronze_quarantine ?? 0}Q</div><div class="tl">Bronze</div></div>
              <div class="tier-box"><div class="tv">${h.silver_vessels ?? 0}v / ${h.silver_voyages ?? 0}</div><div class="tl">Silver</div></div>
              <div class="tier-box"><div class="tv">${h.gold_port_analytics ?? 0}pa / ${h.gold_analytic_events ?? 0}e</div><div class="tl">Gold</div></div>
            </div>
            <div class="row-meta">Identity links: <strong>${h.silver_identity_links ?? 0}</strong> (1:1 IMO, all checksums valid) · JSD: <strong>${jsd.corridor_predictability_index ?? "—"}</strong> across ${jsd.voyages_evaluated ?? 0} voyages. Legacy <code>point_safety_score</code> excluded per <code>decision_blueprint.md</code>.</div>`;
          body.querySelectorAll("[data-asrc]").forEach(b => b.addEventListener("click", () => {
            state.anomSource = b.dataset.asrc; state.anomType = "ALL";
            const nl = getActiveAnomalies(); state.selectedAnomId = nl[0]?.id || null;
            renderDrawer(); render();
          }));
          body.querySelectorAll("[data-atype]").forEach(b => b.addEventListener("click", () => {
            state.anomType = b.dataset.atype;
            const nl = getActiveAnomalies(); state.selectedAnomId = nl[0]?.id || null;
            renderDrawer(); render();
          }));
          body.querySelectorAll("[data-aid]").forEach(b => b.addEventListener("click", () => {
            state.selectedAnomId = b.dataset.aid;
            const a = list.find(x => x.id === state.selectedAnomId);
            renderDrawer();
            if (a) {
              const span = (a.prev_lat !== null && a.prev_lat !== undefined) ? Math.max(0.28, Math.abs(a.lat - a.prev_lat) * 2.2) : 0.30;
              const cam = cameraForBounds(a.lat - span, a.lat + span, a.lon - span * 1.3, a.lon + span * 1.3, 0.14);
              animateTo(cam.x, cam.y, cam.scale, false);
            } else render();
          }));
          const coneBtn = document.getElementById("btnAnomGapCone");
          if (coneBtn && sel) coneBtn.addEventListener("click", () => {
            const brg = sel.brg !== null && sel.brg !== undefined ? sel.brg : forwardBearingDeg(sel.prev_lat, sel.prev_lon, sel.lat, sel.lon);
            switchApp("cone");
            loadConeFreePoint(sel.prev_lat, sel.prev_lon, sel.sog || 12.5, brg);
            const cam = cameraForBounds(sel.prev_lat - 0.5, sel.prev_lat + 0.5, sel.prev_lon - 0.7, sel.prev_lon + 0.7, 0.12);
            animateTo(cam.x, cam.y, cam.scale, false);
          });
        } else if (state.app === "wpi") {
          const p = (state.selectedWpiIdx >= 0 && WPI.ports[state.selectedWpiIdx]) ? WPI.ports[state.selectedWpiIdx] : null;
          kicker.textContent = "REFERENCE WPI PORTS · NGA INDEX";
          title.textContent = p ? p[1] : "3,804 Global Ports";
          sub.textContent = p ? `WPI ${p[0]} · ${p[2]} (${p[3] || "—"}) · ${WPI_SIZE_LABELS[p[4]] || p[4]}` : `${state.wpiFiltered.length} ports matched`;
          body.innerHTML = `
            <input type="search" class="drawer-search" id="wpiSearch" placeholder="Search port, UNLOCODE, country…" value="${state.wpiQuery.replace(/"/g, "&quot;")}" />
            <div class="seg-group c3">
              <button type="button" class="seg-btn ${state.wpiRegion === "ea" ? "active" : ""}" data-wreg="ea">East Asia</button>
              <button type="button" class="seg-btn ${state.wpiRegion === "ap" ? "active" : ""}" data-wreg="ap">Asia-Pac</button>
              <button type="button" class="seg-btn ${state.wpiRegion === "global" ? "active" : ""}" data-wreg="global">Global</button>
            </div>
            <div style="display:flex;gap:4px;flex-wrap:wrap;">
              ${["ALL","L","M","S","V"].map(sz => `<button type="button" class="chip-btn ${state.wpiSize === sz ? "active" : ""}" data-wsize="${sz}">${sz === "ALL" ? "All Sizes" : sz}</button>`).join("")}
            </div>
            <div class="seg-group c3">
              <button type="button" class="seg-btn ${state.wpiH3Mode === "off" ? "active" : ""}" data-wh3="off">H3 Off</button>
              <button type="button" class="seg-btn ${state.wpiH3Mode === "r3" ? "active" : ""}" data-wh3="r3">H3 Res 3</button>
              <button type="button" class="seg-btn ${state.wpiH3Mode === "r4" ? "active" : ""}" data-wh3="r4">H3 Res 4</button>
            </div>
            ${p ? `<div class="kpi-grid">
              <div class="kpi-card"><div class="kpi-v">${p[7]} NM</div><div class="kpi-l">Policy geodesic radius</div></div>
              <div class="kpi-card"><div class="kpi-v">${WPI_SIZE_LABELS[p[4]] || p[4]}</div><div class="kpi-l">Shelter: ${p[8]}</div></div>
            </div>
            <div class="row-meta">Swell: ${p[9]} · Tide: ${p[10]} · Pilotage: ${p[11]} · Tugs: ${p[12]}</div>` : ""}
            <div class="nav-lbl" style="color:var(--text-muted);padding:2px 0;">Matched (${Math.min(60, state.wpiFiltered.length)} of ${state.wpiFiltered.length.toLocaleString()})</div>
            <div class="list-stack" style="max-height:260px;overflow-y:auto;">
              ${state.wpiFiltered.slice(0, 60).map(wi => {
                const wp = WPI.ports[wi];
                return `<button type="button" class="row-btn ${wi === state.selectedWpiIdx ? "active" : ""}" data-wi="${wi}">
                  <span><strong>${wp[1]}</strong><br/><span class="row-meta">${wp[2]} · ${wp[3] || wp[0]}</span></span>
                  <span class="${wp[4] === "L" ? "pill-ok" : "pill-warn"}">${wp[4] || "?"} · ${wp[7]} NM</span>
                </button>`;
              }).join("")}
            </div>`;
          const inp = document.getElementById("wpiSearch");
          inp.addEventListener("input", e => { state.wpiQuery = e.target.value; refreshWpiFilter(); renderDrawer(); render(); const ni = document.getElementById("wpiSearch"); if (ni) { ni.focus(); ni.setSelectionRange(ni.value.length, ni.value.length); } });
          body.querySelectorAll("[data-wreg]").forEach(b => b.addEventListener("click", () => { state.wpiRegion = b.dataset.wreg; refreshWpiFilter(); renderDrawer(); fitActiveView(false); }));
          body.querySelectorAll("[data-wsize]").forEach(b => b.addEventListener("click", () => { state.wpiSize = b.dataset.wsize; refreshWpiFilter(); renderDrawer(); render(); }));
          body.querySelectorAll("[data-wh3]").forEach(b => b.addEventListener("click", () => { state.wpiH3Mode = b.dataset.wh3; updateLegend(); renderDrawer(); render(); }));
          body.querySelectorAll("[data-wi]").forEach(b => b.addEventListener("click", () => {
            state.selectedWpiIdx = Number(b.dataset.wi);
            const wp = WPI.ports[state.selectedWpiIdx];
            renderDrawer();
            const cam = cameraForBounds(wp[5] - 0.16, wp[5] + 0.16, wp[6] - 0.22, wp[6] + 0.22, 0.14);
            animateTo(cam.x, cam.y, cam.scale, false);
          }));
        }
      }

      // ---- Gap Cone Helpers ----
      function loadConeScenario(sc, shouldFit = true) {
        state.scenarioId = sc.id; state.activeSc = sc; state.pingIdx = sc.ping_idx >= 0 ? sc.ping_idx : -1;
        const v = sc.variants[state.maturity];
        state.bundle = { source: "CACHE", diag: v.diag || null, intervals: v.intervals, cumulative: v.cumulative };
        state.coneMap = buildConeUniverse(state.bundle);
        document.getElementById("freePinBar").classList.remove("open");
        renderDrawer();
        if (shouldFit) fitActiveView(false); else render();
      }
      function loadConeFreePoint(lat, lon, sog, brg, clickC6 = -1) {
        const ms = state.maturity === "day1" ? 0 : (state.maturity === "wk1" ? 0.08 : 1.0);
        const nb = ((Number(brg) % 360) + 360) % 360, ns = Math.max(4, Math.min(24, Number(sog) || 14.5));
        const c6 = clickC6 >= 0 ? clickC6 : findNearestWaterC6(lat, lon), c8 = findNearestC8(lat, lon, 1.2);
        state.scenarioId = null; state.pingIdx = -1;
        state.bundle = computeLive3TierAt(lat, lon, ns, nb, 0, c8, c8, ms, c6);
        state.activeSc = { id: null, lat, lon, calc_sog: ns, calc_brg: nb, c8, c6, kRing: state.bundle.ringInfo.minK, kind: "free" };
        state.coneMap = buildConeUniverse(state.bundle);
        const bar = document.getElementById("freePinBar"); bar.classList.add("open");
        document.getElementById("fpCoords").textContent = `${lat.toFixed(3)}°N, ${lon.toFixed(3)}°E`;
        const b = document.getElementById("fpTierBadge"), kr = state.bundle.ringInfo.minK;
        b.textContent = kr === 0 ? "ON LANE (k=0)" : (kr <= BUFFER_MAX_K ? `LANE BUFFER (k=${kr})` : "OPEN WATER · DR");
        b.className = kr <= BUFFER_MAX_K ? "pill-ok" : "pill-warn";
        const bs = document.getElementById("fpBrgSlider"), ss = document.getElementById("fpSogSlider");
        bs.value = String(Math.round(nb) % 360); syncRange(bs); ss.value = String(ns); syncRange(ss);
        document.getElementById("fpBrgVal").textContent = `${Math.round(nb) % 360}° ${BIN_NAMES_8[bearingBin8(nb)]}`;
        document.getElementById("fpSogVal").textContent = `${ns.toFixed(1)} kt`;
        document.querySelectorAll("#fpCompass .compass-btn").forEach((el, i) => el.classList.toggle("active", i === bearingBin8(nb)));
        renderDrawer(); render();
      }
      function loadConeCustomPing(pi) {
        const ms = state.maturity === "day1" ? 0 : (state.maturity === "wk1" ? 0.08 : 1.0);
        const vp = VOYAGE_R6[pi], maxAge = TRACK_LOOKBACK_MIN * 60, trailing = [];
        for (let j = Math.max(0, pi - 120); j <= pi; j++) {
          const p = VOYAGE_R6[j], age = vp[1] - p[1];
          if (age >= 0 && age <= maxAge) trailing.push({ ep: p[1], lat: p[2], lon: p[3], sog: p[4], brg: p[5], bb: bearingBin8(p[5]), c8: p[7], c6: p[9] });
        }
        state.scenarioId = null; state.pingIdx = pi;
        state.activeSc = { id: null, lat: vp[2], lon: vp[3], calc_sog: vp[4], calc_brg: vp[5], kind: "custom" };
        state.bundle = computeLive3TierAt(vp[2], vp[3], vp[4], vp[5], vp[6], vp[7], vp[8], ms, -1, trailing, vp[1]);
        state.coneMap = buildConeUniverse(state.bundle);
        document.getElementById("freePinBar").classList.remove("open");
        renderDrawer(); render();
      }
      function setConeMaturity(m) {
        state.maturity = m;
        if (state.scenarioId) loadConeScenario(DATA.scenarios.find(x => x.id === state.scenarioId), false);
        else if (state.pingIdx >= 0) loadConeCustomPing(state.pingIdx);
        else if (state.activeSc && state.activeSc.kind === "free") loadConeFreePoint(state.activeSc.lat, state.activeSc.lon, state.activeSc.calc_sog, state.activeSc.calc_brg);
      }

      // ---- Scope Refreshers ----
      function refreshVoyageScope(instant) {
        const voy = LAKE.voyages.find(x => x.gvid === state.voyGvid) || LAKE.voyages[0];
        let mnLa = 90, mxLa = -90, mnLo = 180, mxLo = -180;
        for (const [la, lo] of voy.pts) { mnLa = Math.min(mnLa, la); mxLa = Math.max(mxLa, la); mnLo = Math.min(mnLo, lo); mxLo = Math.max(mxLo, lo); }
        updateScopedVectors({ minLat: mnLa - 0.25, maxLat: mxLa + 0.25, minLon: mnLo - 0.32, maxLon: mxLo + 0.32 });
        renderDrawer(); fitActiveView(instant);
      }
      function refreshPortScope(instant) {
        const pt = LAKE.ports.find(x => x.port_id === state.selectedPortId) || LAKE.ports[0];
        updateScopedVectors({ minLat: pt.lat - 0.18, maxLat: pt.lat + 0.18, minLon: pt.lon - 0.24, maxLon: pt.lon + 0.24 });
        renderDrawer(); fitActiveView(instant);
      }

      function switchApp(appId) {
        state.app = appId; state.drawerOpen = true;
        document.querySelectorAll(".sidebar-nav-item").forEach(b => {
          const on = b.dataset.app === appId; b.classList.toggle("active", on); b.setAttribute("aria-selected", String(on));
        });
        document.getElementById("radarControlsBar").style.display = appId === "radar" ? "flex" : "none";
        document.getElementById("playbackBar").classList.toggle("hidden", appId !== "radar");
        document.getElementById("freePinBar").classList.toggle("open", appId === "cone" && state.activeSc?.kind === "free");
        document.getElementById("scopeChip").style.display = (appId === "voyage" || appId === "ports") ? "inline-block" : "none";
        tooltip.style.display = "none";
        updateLegend();
        if (appId === "cone") {
          if (!state.bundle) loadConeScenario(DATA.scenarios.find(x => x.id === "S2") || DATA.scenarios[0], true);
          else { renderDrawer(); fitActiveView(false); }
        } else if (appId === "voyage") refreshVoyageScope(false);
        else if (appId === "ports") refreshPortScope(false);
        else if (appId === "spata") { if (!state.spataHexes.length) runSpataPipeline(); renderDrawer(); fitActiveView(false); }
        else if (appId === "wpi") { if (!state.wpiFiltered.length) refreshWpiFilter(); renderDrawer(); fitActiveView(false); }
        else { renderDrawer(); fitActiveView(false); }
      }

      // ---- Wire Events ----
      document.querySelectorAll(".sidebar-nav-item").forEach(btn => btn.addEventListener("click", () => switchApp(btn.dataset.app)));
      document.getElementById("closeDrawerBtn").addEventListener("click", () => { state.drawerOpen = false; renderDrawer(); });
      document.getElementById("btnToggleBathy").addEventListener("click", e => { state.showBathy = !state.showBathy; e.target.classList.toggle("active", state.showBathy); updateLegend(); render(); });
      document.getElementById("btnToggleLanes").addEventListener("click", e => { state.showLanes = !state.showLanes; e.target.classList.toggle("active", state.showLanes); render(); });
      document.getElementById("btnTogglePorts").addEventListener("click", e => { state.showPorts = !state.showPorts; e.target.classList.toggle("active", state.showPorts); render(); });
      document.getElementById("btnToggleTrails").addEventListener("click", e => { state.showTrails = !state.showTrails; e.target.classList.toggle("active", state.showTrails); render(); });
      document.getElementById("btnToggleTheme").addEventListener("click", e => {
        state.theme = state.theme === "dark" ? "chart" : "dark";
        document.body.dataset.theme = state.theme;
        e.target.textContent = state.theme === "dark" ? "Daylight Chart" : "Dark ECDIS";
        render();
      });
      document.getElementById("btnFitView").addEventListener("click", () => { state.activeWpId = null; fitActiveView(false); if (state.app === "voyage") renderDrawer(); });
      document.getElementById("btnZoomIn").addEventListener("click", () => animateTo(state.camX, state.camY, state.camScale * 1.4));
      document.getElementById("btnZoomOut").addEventListener("click", () => animateTo(state.camX, state.camY, state.camScale / 1.4));

      // Search & filters
      document.getElementById("searchInput").addEventListener("input", e => { state.searchQ = e.target.value; render(); });
      document.querySelectorAll("[data-filter]").forEach(btn => btn.addEventListener("click", () => {
        state.filterMode = btn.dataset.filter;
        document.querySelectorAll("[data-filter]").forEach(b => b.classList.toggle("active", b === btn));
        render();
      }));

      // FR24 24h playback
      const radarSlider = document.getElementById("radarSlider");
      function updateClock() {
        document.getElementById("radarClock").textContent = LAKE.replay_times[state.frameIdx].replace("T", " ").replace("Z", " UTC");
        radarSlider.value = String(state.frameIdx); syncRange(radarSlider);
      }
      radarSlider.addEventListener("input", () => { state.frameIdx = Number(radarSlider.value); updateClock(); renderDrawer(); render(); });
      document.getElementById("btnPlayRadar").addEventListener("click", e => {
        state.radarPlaying = !state.radarPlaying; e.target.textContent = state.radarPlaying ? "⏸ Pause" : "▶ Play";
        if (state.radarPlaying) { state.radarLastTs = 0; requestAnimationFrame(radarTick); }
      });
      document.getElementById("btnSpeedRadar").addEventListener("click", e => {
        state.radarSpeed = state.radarSpeed === 1 ? 4 : (state.radarSpeed === 4 ? 16 : 1);
        e.target.textContent = `${state.radarSpeed}×`;
      });
      function radarTick(ts) {
        if (!state.radarPlaying) return;
        const stepMs = 420 / state.radarSpeed;
        if (!state.radarLastTs) state.radarLastTs = ts;
        if (ts - state.radarLastTs >= stepMs) {
          state.radarLastTs = ts; state.frameIdx = (state.frameIdx + 1) % LAKE.replay_times.length;
          updateClock(); if (state.app === "radar") { renderDrawer(); render(); }
        }
        requestAnimationFrame(radarTick);
      }

      // Free Pin Controls
      document.querySelectorAll("#fpCompass .compass-btn").forEach(btn => btn.addEventListener("click", () => {
        if (state.activeSc?.kind === "free") loadConeFreePoint(state.activeSc.lat, state.activeSc.lon, state.activeSc.calc_sog, Number(btn.dataset.brg));
      }));
      document.getElementById("fpBrgSlider").addEventListener("input", e => {
        if (state.activeSc?.kind === "free") loadConeFreePoint(state.activeSc.lat, state.activeSc.lon, state.activeSc.calc_sog, Number(e.target.value));
      });
      document.getElementById("fpSogSlider").addEventListener("input", e => {
        if (state.activeSc?.kind === "free") loadConeFreePoint(state.activeSc.lat, state.activeSc.lon, Number(e.target.value), state.activeSc.calc_brg);
      });
      document.getElementById("fpCloseBtn").addEventListener("click", () => loadConeScenario(DATA.scenarios.find(x => x.id === "S2") || DATA.scenarios[0], true));

      // Canvas Drag / Hover / Click
      canvas.addEventListener("mousedown", e => { state.dragging = true; state.dragMoved = false; state.dragX = e.clientX; state.dragY = e.clientY; });
      window.addEventListener("mousemove", e => {
        if (state.dragging) {
          const dx = e.clientX - state.dragX, dy = e.clientY - state.dragY;
          if (Math.abs(dx) + Math.abs(dy) > 3) state.dragMoved = true;
          state.camX -= dx / state.camScale; state.camY -= dy / state.camScale;
          state.dragX = e.clientX; state.dragY = e.clientY; render(); return;
        }
        if (state.app === "cone" && state.coneMap) {
          const r = canvas.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top;
          if (sx < 0 || sy < 0 || sx > viewW || sy > viewH) { tooltip.style.display = "none"; return; }
          const [lat, lon] = screenToLatLon(sx, sy), cl = Math.cos(lat * Math.PI / 180);
          let best = -1, bd = 0.055;
          for (const ci of state.coneMap.keys()) { const d = Math.hypot(H6.lats[ci] - lat, (H6.lons[ci] - lon) * cl); if (d < bd) { bd = d; best = ci; } }
          if (best < 0) { tooltip.style.display = "none"; if (state.hoverCi !== -1) { state.hoverCi = -1; render(); } return; }
          const iv = state.bundle.intervals[String(INTERVALS[state.tIdx])];
          const cr = iv ? iv.cells.find(x => x[0] === best) : null, info = state.coneMap.get(best);
          tooltip.style.display = "block";
          tooltip.style.left = `${Math.min(viewW - 215, sx + 14)}px`;
          tooltip.style.top = `${Math.max(60, Math.min(viewH - 110, sy - 10))}px`;
          tooltip.innerHTML = `<div style="font-weight:700;color:#f5b963;display:flex;justify-content:space-between;"><span>${H6.cells[best]}</span><span>R6</span></div>
            <div style="display:flex;justify-content:space-between;"><span>Min ETA</span><span>${info.minEta}m</span></div>
            ${cr ? `<div style="display:flex;justify-content:space-between;"><span>Posterior P</span><span>${(cr[4] * 100).toFixed(2)}%</span></div>
            <div style="display:flex;justify-content:space-between;"><span>DR/IMO/T60</span><span>${(cr[1] * 100).toFixed(0)}/${(cr[2] * 100).toFixed(0)}/${(cr[3] * 100).toFixed(0)}%</span></div>` : ""}`;
          if (state.hoverCi !== best) { state.hoverCi = best; render(); }
        } else if (state.app === "spata" && state.spataHexes.length) {
          const r = canvas.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top;
          const [lat, lon] = screenToLatLon(sx, sy), cl = Math.cos(lat * Math.PI / 180);
          let best = null, bd = state.spataRes === 6 ? 0.055 : 0.025;
          for (const h of state.spataHexes) { const d = Math.hypot(h.lat - lat, (h.lon - lon) * cl); if (d < bd) { bd = d; best = h; } }
          if (!best) { tooltip.style.display = "none"; if (state.spataHoverIdx !== -1) { state.spataHoverIdx = -1; render(); } return; }
          tooltip.style.display = "block";
          tooltip.style.left = `${Math.min(viewW - 215, sx + 14)}px`;
          tooltip.style.top = `${Math.max(60, Math.min(viewH - 110, sy - 10))}px`;
          tooltip.innerHTML = `<div style="font-weight:700;color:#ec4899;">${best.h3}</div>
            <div style="display:flex;justify-content:space-between;"><span>Pings</span><span>${best.pings.toLocaleString()}</span></div>
            <div style="display:flex;justify-content:space-between;"><span>Vessels</span><span>${best.vessels}</span></div>
            <div style="display:flex;justify-content:space-between;"><span>Avg SOG</span><span>${best.avgSog.toFixed(1)} kt</span></div>`;
          if (state.spataHoverIdx !== best.idx) { state.spataHoverIdx = best.idx; render(); }
        } else if (state.app === "anomalies") {
          const r = canvas.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top;
          let best = null, bd = 14;
          for (const a of getActiveAnomalies()) {
            const d = Math.hypot(projX(lonToX(a.lon)) - sx, projY(latToY(a.lat)) - sy);
            if (d < bd) { bd = d; best = a; }
          }
          if (!best) { tooltip.style.display = "none"; if (state.anomHoverId) { state.anomHoverId = null; render(); } return; }
          tooltip.style.display = "block";
          tooltip.style.left = `${Math.min(viewW - 230, sx + 14)}px`;
          tooltip.style.top = `${Math.max(60, Math.min(viewH - 110, sy - 10))}px`;
          tooltip.innerHTML = `<div style="font-weight:700;color:${best.severity === "HIGH" ? "#f87171" : "#fbbf24"};">${best.id} · ${best.type}</div>
            <div>${best.vessel} · ${best.utc.slice(0, 16).replace("T", " ")}Z</div>
            <div style="color:#a8b5cc;">${best.detail}</div>`;
          if (state.anomHoverId !== best.id) { state.anomHoverId = best.id; render(); }
        } else tooltip.style.display = "none";
      });
      window.addEventListener("mouseup", e => {
        if (!state.dragging) return; state.dragging = false;
        if (state.dragMoved) return;
        const r = canvas.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top;
        if (sx < 0 || sy < 0 || sx > viewW || sy > viewH) return;
        if (state.app === "radar") {
          const frame = LAKE.replay_frames[state.frameIdx];
          let bestImo = null, bd = 18;
          LAKE.vessels.forEach((v, vi) => {
            const fp = frame[vi]; if (!fp) return;
            const d = Math.hypot(projX(lonToX(fp[1])) - sx, projY(latToY(fp[0])) - sy);
            if (d < bd) { bd = d; bestImo = v.imo; }
          });
          if (bestImo) { state.selectedImo = bestImo; state.drawerOpen = true; renderDrawer(); render(); }
        } else if (state.app === "cone") {
          let bestPi = -1, bd = 14;
          for (const pi of ELIGIBLE_R6) { const d = Math.hypot(projX(routeXY[pi * 2]) - sx, projY(routeXY[pi * 2 + 1]) - sy); if (d < bd) { bd = d; bestPi = pi; } }
          if (bestPi >= 0) { loadConeCustomPing(bestPi); return; }
          const [lat, lon] = screenToLatLon(sx, sy), c6 = findNearestWaterC6(lat, lon);
          if (c6 < 0) { toast("Land or outside grid — click on water to drop a pin"); return; }
          loadConeFreePoint(lat, lon, state.activeSc?.calc_sog || 14.5, state.activeSc?.calc_brg || 135.0, c6);
        } else if (state.app === "anomalies") {
          let best = null, bd = 15;
          for (const a of getActiveAnomalies()) {
            const d = Math.hypot(projX(lonToX(a.lon)) - sx, projY(latToY(a.lat)) - sy);
            if (d < bd) { bd = d; best = a; }
          }
          if (best) { state.selectedAnomId = best.id; state.drawerOpen = true; renderDrawer(); render(); }
        } else if (state.app === "wpi") {
          let bestWi = -1, bd = 10;
          for (const wi of state.wpiFiltered) {
            const p = WPI.ports[wi];
            const d = Math.hypot(projX(lonToX(p[6])) - sx, projY(latToY(p[5])) - sy);
            if (d < bd) { bd = d; bestWi = wi; }
          }
          if (bestWi >= 0) { state.selectedWpiIdx = bestWi; state.drawerOpen = true; renderDrawer(); render(); }
        }
      });
      canvas.addEventListener("wheel", e => {
        e.preventDefault();
        const r = canvas.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top;
        const bx = (sx - viewW * 0.5) / state.camScale + state.camX, by = (sy - viewH * 0.5) / state.camScale + state.camY;
        state.camScale = Math.max(260, Math.min(220000, state.camScale * (e.deltaY < 0 ? 1.2 : 1 / 1.2)));
        state.camX = bx - (sx - viewW * 0.5) / state.camScale; state.camY = by - (sy - viewH * 0.5) / state.camScale; render();
      }, { passive: false });

      // PI Planning Dialog
      const piDialog = document.getElementById("piDialog");
      document.getElementById("piTableBody").innerHTML = PI_GAPS.map(g => `<tr>
        <td><code>${g[0]}</code></td><td>${g[1]}</td><td class="${g[2].toLowerCase()}">${g[2]}</td>
        <td><strong>${g[3]}</strong></td><td style="color:var(--text-secondary);">${g[4]}</td>
      </tr>`).join("");
      document.getElementById("openPiBtn").addEventListener("click", () => piDialog.showModal());
      document.getElementById("closePiBtn").addEventListener("click", () => piDialog.close());

      // Totals & Boot
      document.getElementById("sideTotals").textContent =
        `${LAKE.vessels.length} ships · ${LAKE.fleet_totals.voyage_count} voyages · ${CORRIDORS.length} lanes · ${WPI.ports.length.toLocaleString()} WPI`;

      function resize(instantFit = false) {
        dpr = Math.min(window.devicePixelRatio || 1, 2);
        const r = mainArea.getBoundingClientRect();
        viewW = Math.max(320, Math.floor(r.width)); viewH = Math.max(240, Math.floor(r.height));
        canvas.width = Math.floor(viewW * dpr); canvas.height = Math.floor(viewH * dpr);
        canvas.style.width = `${viewW}px`; canvas.style.height = `${viewH}px`;
        if (instantFit) fitActiveView(true); else render();
      }
      window.addEventListener("resize", () => resize(false));
      updateClock();
      resize(true);
      renderDrawer();
    })();
  </script>
</body>
</html>
"""


if __name__ == "__main__":
    main()
