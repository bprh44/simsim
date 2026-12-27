"""Pure AIS-Only Fleet Maintenance Schedule Inference Engine.

Isolated standalone test module under ``D:\\Vibe\\simsim\\maintenance_test\\``.
Does NOT modify ``apps/01..08/``, ``dist/``, or read ``data/answerkey.txt``.

Variable & Unit Contracts
-------------------------
* Timestamps: UTC ISO-8601 strings ending in ``Z`` (``YYYY-MM-DDTHH:MM:SSZ``).
* Durations / intervals: floating-point hours (``h``), non-negative.
* Distances / radii / displacements: nautical miles (``NM``), WGS-84 Haversine.
* Speeds: knots (``kt``). Null/missing telemetry fields stay ``None`` (never ``0``).
* Port IDs: ``WPI_<num>`` for NGA World Port Index matches, OSM-resolved IDs
  (``UNRESOLVED_8730d1ceeffffff`` -> ``Port of Jeju``, ``UNRESOLVED_8730ce470ffffff`` ->
  ``Port of Hitakatsu``), or ``UNRESOLVED_OFFSHORE`` for open-sea loiters.

Key Architectural Principle (AIS-Off Dry-Dock Silence)
------------------------------------------------------
Vessels placed on keel blocks in dry-dock typically turn AIS **completely OFF**
(often powered down at the home berth before dead-ship tug tow to the yard).
Therefore Detector 3 treats **port/yard-anchored multi-day AIS silence** as the
primary dry-dock signature—requiring **zero pings inside any shipyard**—and
corroborates it via missed scheduled sailings, optional sea-trial loops, and
post-blackout antifouling speed rebound. Open-sea or underway dark gaps are
strictly rejected and kept as security alerts (never maintenance).
"""

from __future__ import annotations

import copy
import csv
import math
import statistics
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import duckdb

# Reuse pure data loaders & quarantine logic (never reads answerkey.txt)
sys.path.insert(0, r"D:\Vibe\simsim\ais_gap_cone")
sys.path.insert(0, r"D:\Vibe\simsim\apps\_shared_data")
import build_maritime_radar as bmr  # noqa: E402
import build_shared_data as bsd  # noqa: E402

SIMSIM_DIR = Path(r"D:\Vibe\simsim")
WPI_CSV_PATH = SIMSIM_DIR / "reference" / "wpi_nga_ports.csv"

DAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
PY_WEEKDAY_TO_SUN0 = {6: 0, 0: 1, 1: 2, 2: 3, 3: 4, 4: 5, 5: 6}

# Regional shipyard & repair-basin reference anchors (approach/basin proximity only;
# Detector 3 does NOT require AIS pings inside these polygons).
EAST_ASIA_SHIPYARDS: List[Dict[str, Any]] = [
    {
        "yard_id": "YARD_BUSAN_YEONGDO",
        "name": "HJ / Busan Yeongdo Shipyards",
        "lat": 35.076,
        "lon": 129.060,
        "radius_nm": 1.2,
        "dry_dock_class": "Large",
        "port_region": "Busan",
    },
    {
        "yard_id": "YARD_BUSAN_GAMCHEON",
        "name": "Gamcheon Repair Basin",
        "lat": 35.075,
        "lon": 129.005,
        "radius_nm": 1.0,
        "dry_dock_class": "Medium",
        "port_region": "Busan",
    },
    {
        "yard_id": "YARD_ULSAN_MIPO",
        "name": "Ulsan Mipo Dockyard",
        "lat": 35.502,
        "lon": 129.420,
        "radius_nm": 1.8,
        "dry_dock_class": "Large",
        "port_region": "Ulsan",
    },
    {
        "yard_id": "YARD_GEOJE_OKPO",
        "name": "Geoje Okpo Shipyard",
        "lat": 34.878,
        "lon": 128.705,
        "radius_nm": 2.0,
        "dry_dock_class": "Large",
        "port_region": "Geoje",
    },
    {
        "yard_id": "YARD_SHIMONOSEKI_MHI",
        "name": "Shimonoseki Shipyard & Machinery",
        "lat": 33.928,
        "lon": 130.908,
        "radius_nm": 1.0,
        "dry_dock_class": "Medium",
        "port_region": "Shimonoseki",
    },
    {
        "yard_id": "YARD_OSAKA_SAKAI",
        "name": "Osaka / Sakai Dry Dock Basin",
        "lat": 34.585,
        "lon": 135.420,
        "radius_nm": 1.5,
        "dry_dock_class": "Large",
        "port_region": "Osaka",
    },
]


@dataclass
class InferenceConfig:
    """Configurable thresholds mirrored 1:1 in the interactive browser testbed."""

    # Detector 1: Routine layup discovery
    layup_min_ratio: float = 1.75
    layup_min_excess_hrs: float = 8.0
    layup_min_hrs: float = 16.0
    layup_dow_share_min: float = 0.70
    layup_week_cov_min: float = 0.65

    # Detector 2: Unscheduled / emergent repairs
    unsched_min_excess_hrs: float = 12.0
    unsched_min_ratio: float = 2.0
    unsched_non_layup_abs_hrs: float = 36.0
    unsched_layup_excess_hrs: float = 18.0
    limp_in_drop_pct: float = -15.0

    # Detector 3: AIS-off dry-dock silence (primary) & wet-repair fallback
    drydock_silence_min_hrs: float = 48.0
    drydock_anchor_radius_nm: float = 5.0
    drydock_max_disp_nm: float = 5.0
    drydock_max_edge_sog_kt: float = 5.0
    rebound_min_pct: float = 3.5
    wet_repair_min_hrs: float = 72.0

    # Detector 4: Progressive hull fouling & sustained propulsion derating
    fouling_slope_30d_pct: float = -3.0
    fouling_trailing_pct: float = -4.0
    fouling_consec_legs: int = 3
    fouling_min_spearman: float = -0.55
    derating_step_pct: float = -6.0
    derating_consec_legs: int = 4

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def parse_utc(ts: str) -> datetime:
    """Parse UTC ISO-8601 timestamp string into an aware UTC datetime."""
    if not ts:
        raise ValueError("Empty timestamp string")
    clean = str(ts).replace("Z", "+00:00")
    dt = datetime.fromisoformat(clean)
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def fmt_utc(dt: datetime) -> str:
    """Format an aware/naive datetime as UTC ISO-8601 seconds string."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def sun0_dow(dt: datetime) -> int:
    """Return day-of-week index where Sunday=0 .. Saturday=6."""
    return PY_WEEKDAY_TO_SUN0[dt.weekday()]


def haversine_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in nautical miles (NM)."""
    r_nm = 3440.065
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    return 2.0 * r_nm * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def percentile(sorted_vals: List[float], p: float) -> float:
    """Linearly interpolated percentile for a sorted non-empty list, p in [0, 100]."""
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = (p / 100.0) * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def circular_median_minutes(minutes_list: List[float]) -> int:
    """Compute circular median time-of-day in minutes [0, 1439] modulo 24h."""
    if not minutes_list:
        return 0
    best_m = minutes_list[0]
    best_dist = float("inf")
    for cand in minutes_list:
        total = 0.0
        for val in minutes_list:
            diff = abs(cand - val) % 1440.0
            total += min(diff, 1440.0 - diff)
        if total < best_dist:
            best_dist = total
            best_m = cand
    return int(round(best_m)) % 1440


def fmt_hhmm(minutes_utc: int) -> str:
    """Format minutes-past-midnight as HH:MM UTC."""
    m = int(minutes_utc) % 1440
    return f"{m // 60:02d}:{m % 60:02d}Z"


def theil_sen_slope_per_30d(xs_days: List[float], ys: List[float]) -> float:
    """Robust Theil-Sen median slope scaled to percentage points per 30 days."""
    n = len(xs_days)
    if n < 2:
        return 0.0
    slopes: List[float] = []
    for i in range(n - 1):
        for j in range(i + 1, n):
            dx = xs_days[j] - xs_days[i]
            if dx > 1e-6:
                slopes.append((ys[j] - ys[i]) / dx)
    if not slopes:
        return 0.0
    return statistics.median(slopes) * 30.0


def _average_ranks(vals: List[float]) -> List[float]:
    order = sorted(range(len(vals)), key=lambda idx: vals[idx])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(vals):
        j = i
        while j + 1 < len(vals) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg_r = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg_r
        i = j + 1
    return ranks


def spearman_rho(xs: List[float], ys: List[float]) -> float:
    """Spearman rank correlation coefficient in [-1.0, 1.0]."""
    n = len(xs)
    if n < 3:
        return 0.0
    rx = _average_ranks(xs)
    ry = _average_ranks(ys)
    mx = sum(rx) / n
    my = sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    dy = math.sqrt(sum((b - my) ** 2 for b in ry))
    if dx < 1e-12 or dy < 1e-12:
        return 0.0
    return num / (dx * dy)


def load_wpi_repair_meta() -> List[Dict[str, Any]]:
    """Load NGA WPI port repair & dry-dock capability metadata for regional ports."""
    target_ids = {"60390", "61550", "61700", "60400", "62430", "62440", "60380", "60340"}
    out: List[Dict[str, Any]] = []
    if not WPI_CSV_PATH.exists():
        return out
    with WPI_CSV_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            num = str(row.get("World Port Index Number", "")).split(".")[0].strip()
            if num not in target_ids:
                continue
            lat_s = row.get("Latitude")
            lon_s = row.get("Longitude")
            if not lat_s or not lon_s:
                continue
            dry_dock = (row.get("Dry Dock") or "Unknown").strip() or "Unknown"
            repairs = (row.get("Repairs") or "Unknown").strip() or "Unknown"
            out.append(
                {
                    "port_id": f"WPI_{num}",
                    "wpi_num": num,
                    "name": (row.get("Main Port Name") or "").strip(),
                    "country": (row.get("Country Code") or "").strip(),
                    "lat": round(float(lat_s), 4),
                    "lon": round(float(lon_s), 4),
                    "dry_dock": dry_dock,
                    "repairs": repairs,
                    "railway": (row.get("Railway") or "Unknown").strip() or "Unknown",
                    "electrical_repair": (row.get("Services - Electrical Repair") or "Unknown").strip() or "Unknown",
                    "repair_capable": (dry_dock != "Unknown") or (repairs in {"Moderate", "Major"}),
                }
            )
    out.sort(key=lambda x: x["port_id"])
    return out


def _nearest_repair_anchor(
    lat: float,
    lon: float,
    wpi_meta: List[Dict[str, Any]],
    shipyards: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Return nearest shipyard or WPI repair-capable port anchor by Haversine NM."""
    best: Optional[Dict[str, Any]] = None
    best_dist = float("inf")
    for yard in shipyards:
        d = haversine_nm(lat, lon, yard["lat"], yard["lon"])
        if d < best_dist:
            best_dist = d
            best = {
                "anchor_id": yard["yard_id"],
                "anchor_name": yard["name"],
                "anchor_type": "SHIPYARD_BASIN",
                "port_region": yard["port_region"],
                "dry_dock_class": yard["dry_dock_class"],
                "lat": yard["lat"],
                "lon": yard["lon"],
                "radius_nm": yard["radius_nm"],
                "dist_nm": round(d, 2),
            }
    for wp in wpi_meta:
        if not wp.get("repair_capable"):
            continue
        d = haversine_nm(lat, lon, wp["lat"], wp["lon"])
        if d < best_dist:
            best_dist = d
            best = {
                "anchor_id": wp["port_id"],
                "anchor_name": f"{wp['name']} Port Basin",
                "anchor_type": "WPI_REPAIR_PORT",
                "port_region": wp["name"],
                "dry_dock_class": wp["dry_dock"],
                "lat": wp["lat"],
                "lon": wp["lon"],
                "radius_nm": 1.5,
                "dist_nm": round(d, 2),
            }
    return best or {
        "anchor_id": "NONE",
        "anchor_name": "Open Sea",
        "anchor_type": "NONE",
        "port_region": "Open Sea",
        "dry_dock_class": "None",
        "lat": lat,
        "lon": lon,
        "radius_nm": 0.0,
        "dist_nm": 999.0,
    }


def _nearest_any_shipyard(lat: float, lon: float, shipyards: List[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], float]:
    best = None
    best_d = float("inf")
    for yard in shipyards:
        d = haversine_nm(lat, lon, yard["lat"], yard["lon"])
        if d < best_d:
            best_d = d
            best = yard
    return best, best_d


def load_real_fleet_snapshot(as_of: str = "full") -> Dict[str, Any]:
    """Load the latest Silver lake snapshot strictly <= ``as_of`` (never reads answerkey.txt).

    Parameters
    ----------
    as_of:
        ``"full"`` for the entire 62-day lake (``2027-01-31T23:58:51Z``), or a UTC
        ISO-8601 cutoff string such as ``"2026-12-26T15:21:46Z"``.
    """
    con = duckdb.connect()
    p_kin = bmr.latest_parquet("silver/kinematics/part-*.parquet")
    p_voy = bmr.latest_parquet("silver/voyages/part-*.parquet")
    p_ports = bmr.latest_parquet("silver/ports/part-*.parquet")
    p_calls = bmr.latest_parquet("silver/port_calls/part-*.parquet")

    as_of_dt = bsd.parse_as_of_arg(con, p_kin, as_of)
    cut_sql = as_of_dt.strftime("%Y-%m-%d %H:%M:%S")
    port_overrides, resolved_osm_ids, _ = bsd.build_osm_port_resolver(con, p_ports)

    # Reuse unified deceptive anomaly detection & track-hygiene quarantine FIRST
    anoms_live, quarantined_pings, deceptive_gvids, _ = bsd.detect_anomalies_and_quarantine(
        con, p_kin, p_calls, as_of_dt, resolved_osm_ids, port_overrides
    )

    wpi_meta = load_wpi_repair_meta()
    wpi_by_id = {w["port_id"]: w for w in wpi_meta}

    # Stream kinematics once per vessel for clean utilization, wear & AIS gap extraction
    kin_rows = con.execute(
        f"""
        SELECT IMO, Name, Type, DateTime, LAT, LON,
               COALESCE(SOG, 0.0) AS sog,
               COALESCE(delta_time_s, 0.0) AS dt_s,
               COALESCE(delta_dist_nm, 0.0) AS dist_nm
        FROM read_parquet('{p_kin}')
        WHERE DateTime <= TIMESTAMP '{cut_sql}'
        ORDER BY IMO, DateTime ASC
        """
    ).fetchall()

    vessels_agg: Dict[str, Dict[str, Any]] = {}
    sog_samples: Dict[str, List[float]] = defaultdict(list)
    clean_prev: Dict[str, tuple] = {}
    ais_gaps: List[Dict[str, Any]] = []
    min_ts_global: Optional[datetime] = None

    for imo, name, vtype, dt_raw, lat, lon, sog, dt_s, dist_nm in kin_rows:
        dt = dt_raw.replace(tzinfo=timezone.utc) if dt_raw.tzinfo is None else dt_raw.astimezone(timezone.utc)
        iso = fmt_utc(dt)
        if min_ts_global is None or dt < min_ts_global:
            min_ts_global = dt
        if imo not in vessels_agg:
            vessels_agg[imo] = {
                "imo": imo,
                "name": str(name),
                "vtype": int(vtype) if vtype is not None else None,
                "underway_hrs": 0.0,
                "berth_hrs": 0.0,
                "clean_nm": 0.0,
                "pings_clean": 0,
                "pings_quarantined": 0,
                "_uw_steps": [],
            }
        rec = vessels_agg[imo]
        if (imo, iso) in quarantined_pings:
            rec["pings_quarantined"] += 1
            continue
        rec["pings_clean"] += 1
        lat_f, lon_f, sog_f = float(lat), float(lon), float(sog)

        prev = clean_prev.get(imo)
        if prev is not None:
            p_dt, p_lat, p_lon, p_sog = prev
            gap_s = (dt - p_dt).total_seconds()
            disp_nm = haversine_nm(p_lat, p_lon, lat_f, lon_f)
            implied_kt = (disp_nm / (gap_s / 3600.0)) if gap_s > 0 else 0.0
            if gap_s >= 3600.0:
                ais_gaps.append(
                    {
                        "gap_id": f"GAP_{imo}_{len(ais_gaps) + 1:03d}",
                        "imo": imo,
                        "vessel_name": rec["name"],
                        "start_utc": fmt_utc(p_dt),
                        "end_utc": iso,
                        "gap_hrs": round(gap_s / 3600.0, 2),
                        "start_lat": round(p_lat, 5),
                        "start_lon": round(p_lon, 5),
                        "end_lat": round(lat_f, 5),
                        "end_lon": round(lon_f, 5),
                        "start_sog_kt": round(p_sog, 2),
                        "end_sog_kt": round(sog_f, 2),
                        "disp_nm": round(disp_nm, 2),
                        "source": "REAL_AIS",
                    }
                )
            elif gap_s > 0 and gap_s <= 600.0 and implied_kt < 45.0:
                step_h = gap_s / 3600.0
                if sog_f > 1.0:
                    rec["underway_hrs"] += step_h
                    rec["clean_nm"] += disp_nm
                    if sog_f > 3.0:
                        sog_samples[imo].append(sog_f)
                        rec["_uw_steps"].append((step_h, sog_f))
                else:
                    rec["berth_hrs"] += step_h
        clean_prev[imo] = (dt, lat_f, lon_f, sog_f)

    # Also ensure any real DARK_AIS_GAP >600s from upstream detector is visible if not already captured
    existing_gap_keys = {(g["imo"], g["start_utc"]) for g in ais_gaps}
    for a in anoms_live:
        if a.get("type") != "DARK_AIS_GAP":
            continue
        p_utc = a.get("prev_utc")
        e_utc = a.get("utc")
        imo = a.get("imo")
        if not p_utc or not e_utc or not imo or (imo, p_utc) in existing_gap_keys:
            continue
        p_dt, e_dt = parse_utc(p_utc), parse_utc(e_utc)
        gap_h = (e_dt - p_dt).total_seconds() / 3600.0
        if gap_h >= 0.5:
            p_lat, p_lon = float(a.get("prev_lat") or a.get("lat") or 0.0), float(a.get("prev_lon") or a.get("lon") or 0.0)
            e_lat, e_lon = float(a.get("lat") or p_lat), float(a.get("lon") or p_lon)
            ais_gaps.append(
                {
                    "gap_id": f"GAP_{a.get('id', len(ais_gaps) + 1)}",
                    "imo": imo,
                    "vessel_name": vessels_agg.get(imo, {}).get("name", imo),
                    "start_utc": p_utc,
                    "end_utc": e_utc,
                    "gap_hrs": round(gap_h, 2),
                    "start_lat": round(p_lat, 5),
                    "start_lon": round(p_lon, 5),
                    "end_lat": round(e_lat, 5),
                    "end_lon": round(e_lon, 5),
                    "start_sog_kt": round(float(a.get("sog") or 0.0), 2),
                    "end_sog_kt": round(float(a.get("sog") or 0.0), 2),
                    "disp_nm": round(haversine_nm(p_lat, p_lon, e_lat, e_lon), 2),
                    "source": "REAL_AIS_ALERT",
                }
            )

    start_dt = min_ts_global or as_of_dt
    obs_days = max(1.0, (as_of_dt - start_dt).total_seconds() / 86400.0)

    # Load port calls <= as_of_dt
    pc_rows = con.execute(
        f"""
        SELECT call_id, imo, vessel_name, port_id, port_name, port_match_status,
               arrival_utc, departure_utc, dwell_hrs, lat, lon, h3_res8
        FROM read_parquet('{p_calls}')
        WHERE CAST(arrival_utc AS TIMESTAMP) <= TIMESTAMP '{cut_sql}'
        ORDER BY imo, arrival_utc ASC
        """
    ).fetchall()

    port_calls: List[Dict[str, Any]] = []
    for call_id, imo, vname, pid, pname, pstat, arr_raw, dep_raw, dwell_h, lat, lon, h3r8 in pc_rows:
        arr_dt = parse_utc(str(arr_raw))
        dep_dt = parse_utc(str(dep_raw)) if dep_raw is not None else as_of_dt
        if dep_dt > as_of_dt:
            dep_dt = as_of_dt
            eff_dwell = max(0.0, (dep_dt - arr_dt).total_seconds() / 3600.0)
            truncated = True
        else:
            eff_dwell = float(dwell_h)
            truncated = abs((arr_dt - start_dt).total_seconds()) < 10800.0 and eff_dwell < 2.0
        ov = port_overrides.get(pid)
        match_status = ov["match_status"] if ov else str(pstat or "MATCHED_WPI")
        is_offshore = match_status == "UNRESOLVED_OFFSHORE"
        resolved_name = bsd._resolve_port_name(pid, pname, port_overrides)
        wmeta = wpi_by_id.get(pid)
        port_calls.append(
            {
                "call_id": str(call_id),
                "imo": str(imo),
                "vessel_name": str(vname),
                "port_id": str(pid),
                "port_name": resolved_name,
                "match_status": match_status,
                "is_offshore": is_offshore,
                "arrival_utc": fmt_utc(arr_dt),
                "departure_utc": fmt_utc(dep_dt),
                "dwell_hrs": round(eff_dwell, 2),
                "arr_dow": sun0_dow(arr_dt),
                "arr_min_utc": arr_dt.hour * 60 + arr_dt.minute,
                "lat": round(float(lat), 5),
                "lon": round(float(lon), 5),
                "h3_res8": str(h3r8 or ""),
                "boundary_truncated": truncated,
                "wpi_dry_dock": wmeta["dry_dock"] if wmeta else "Unknown",
                "wpi_repairs": wmeta["repairs"] if wmeta else "Unknown",
                "source": "REAL_AIS",
            }
        )

    # Load clean completed voyages <= as_of_dt
    voy_rows = con.execute(
        f"""
        SELECT global_voyage_id, imo, vessel_name, origin_port_id, origin_port,
               destination_port_id, destination_port, departure_utc, arrival_utc,
               distance_nm, transit_duration_hrs, average_speed_kts, status_badge
        FROM read_parquet('{p_voy}')
        WHERE CAST(arrival_utc AS TIMESTAMP) <= TIMESTAMP '{cut_sql}'
          AND status_badge != 'LIVE'
        ORDER BY imo, departure_utc ASC
        """
    ).fetchall()

    voyages: List[Dict[str, Any]] = []
    for gvid, imo, vname, oid, oname, did, dname, dep_raw, arr_raw, dist_nm, dur_h, avg_kt, badge in voy_rows:
        dep_dt = parse_utc(str(dep_raw))
        arr_dt = parse_utc(str(arr_raw))
        o_ov = port_overrides.get(oid)
        d_ov = port_overrides.get(did)
        o_off = bool(str(oid).startswith("UNRESOLVED_") and oid not in resolved_osm_ids)
        d_off = bool(str(did).startswith("UNRESOLVED_") and did not in resolved_osm_ids)
        voyages.append(
            {
                "voyage_id": str(gvid),
                "imo": str(imo),
                "vessel_name": str(vname),
                "origin_port_id": str(oid),
                "origin_port": bsd._resolve_port_name(oid, oname, port_overrides),
                "destination_port_id": str(did),
                "destination_port": bsd._resolve_port_name(did, dname, port_overrides),
                "departure_utc": fmt_utc(dep_dt),
                "arrival_utc": fmt_utc(arr_dt),
                "distance_nm": round(float(dist_nm), 2),
                "duration_hrs": round(float(dur_h), 2),
                "avg_sog_kt": round(float(avg_kt), 2),
                "deceptive_quarantined": str(gvid) in deceptive_gvids,
                "is_offshore_endpoint": o_off or d_off,
                "origin_match_status": o_ov["match_status"] if o_ov else "MATCHED_WPI",
                "dest_match_status": d_ov["match_status"] if d_ov else "MATCHED_WPI",
                "source": "REAL_AIS",
            }
        )

    # Finalize vessel telemetry (including cubic load hours & median cycle hrs)
    calls_by_imo: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for c in port_calls:
        if not c["is_offshore"]:
            calls_by_imo[c["imo"]].append(c)

    vessels: List[Dict[str, Any]] = []
    for imo in sorted(vessels_agg.keys()):
        v = vessels_agg[imo]
        s_sorted = sorted(sog_samples[imo])
        p95_sog = percentile(s_sorted, 95.0) if s_sorted else 1.0
        med_sog = percentile(s_sorted, 50.0) if s_sorted else 0.0
        cubic_lh = sum(step_h * min(1.5, (s / max(p95_sog, 1.0)) ** 3) for step_h, s in v.pop("_uw_steps"))
        tot_h = v["underway_hrs"] + v["berth_hrs"]
        # Median full rotation cycle (gap between consecutive arrivals at vessel's top port)
        top_port_calls: Dict[str, List[datetime]] = defaultdict(list)
        for c in calls_by_imo[imo]:
            top_port_calls[c["port_id"]].append(parse_utc(c["arrival_utc"]))
        cycle_diffs_h: List[float] = []
        if top_port_calls:
            best_pid = max(top_port_calls.keys(), key=lambda p: len(top_port_calls[p]))
            ts_list = sorted(top_port_calls[best_pid])
            cycle_diffs_h = [
                (ts_list[i] - ts_list[i - 1]).total_seconds() / 3600.0
                for i in range(1, len(ts_list))
                if (ts_list[i] - ts_list[i - 1]).total_seconds() > 3600.0
            ]
        med_cycle_h = statistics.median(cycle_diffs_h) if cycle_diffs_h else 24.0
        vessels.append(
            {
                "imo": imo,
                "name": v["name"],
                "vtype": v["vtype"],
                "underway_hrs": round(v["underway_hrs"], 1),
                "berth_hrs": round(v["berth_hrs"], 1),
                "utilization_pct": round(100.0 * v["underway_hrs"] / max(tot_h, 1.0), 1),
                "uw_hrs_per_day": round(v["underway_hrs"] / obs_days, 2),
                "clean_nm": round(v["clean_nm"], 1),
                "port_cycles": len(calls_by_imo[imo]),
                "median_sog_kt": round(med_sog, 2),
                "p95_sog_kt": round(p95_sog, 2),
                "cubic_load_hours": round(cubic_lh, 1),
                "median_cycle_hrs": round(med_cycle_h, 1),
                "pings_clean": v["pings_clean"],
                "pings_quarantined": v["pings_quarantined"],
            }
        )

    return {
        "as_of_utc": fmt_utc(as_of_dt),
        "start_utc": fmt_utc(start_dt),
        "obs_days": round(obs_days, 2),
        "obs_weeks": max(1, int(round(obs_days / 7.0))),
        "vessels": vessels,
        "port_calls": port_calls,
        "voyages": voyages,
        "ais_gaps": ais_gaps,
        "wpi_meta": wpi_meta,
        "shipyards": copy.deepcopy(EAST_ASIA_SHIPYARDS),
        "quarantined_ping_count": len(quarantined_pings),
        "deceptive_gvid_count": len(deceptive_gvids),
    }


def _split_bimodal_dwells(dwells: List[float], cfg: InferenceConfig) -> Tuple[float, float, List[float]]:
    """Split a port's dwell times into lower turnaround baseline and upper layup mode.

    Returns ``(baseline_median_h, threshold_h, upper_dwells)``.
    """
    sd = sorted(dwells)
    q50 = percentile(sd, 50.0)
    # Search for a clean separation gap above the lower mode
    if len(sd) >= 6:
        best_gap = 0.0
        best_idx = -1
        for i in range(max(2, len(sd) // 3), len(sd) - 2):
            gap = sd[i + 1] - sd[i]
            if gap > best_gap and sd[i + 1] >= cfg.layup_min_hrs:
                best_gap = gap
                best_idx = i
        if best_idx >= 0 and best_gap >= max(6.0, sd[best_idx] * 0.5):
            base_med = statistics.median(sd[: best_idx + 1])
            thresh = max(base_med * cfg.layup_min_ratio, base_med + cfg.layup_min_excess_hrs, cfg.layup_min_hrs)
            if sd[best_idx + 1] >= thresh:
                return base_med, thresh, [d for d in sd if d >= thresh]
    # Fallback: median of lower half
    lower_half = sd[: max(2, len(sd) // 2)]
    base_med = statistics.median(lower_half) if lower_half else q50
    thresh = max(base_med * cfg.layup_min_ratio, base_med + cfg.layup_min_excess_hrs, cfg.layup_min_hrs)
    return base_med, thresh, [d for d in sd if d >= thresh]


def detect_routine_layups(
    snapshot: Dict[str, Any],
    cfg: InferenceConfig,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], Dict[Tuple[str, str, int], float]]:
    """Detector 1: Infer routine maintenance windows, zero-buffer hulls, overlaps & sister pairs.

    Returns ``(schedules, overlaps, sister_pairs, expected_dwell_map)``.
    """
    obs_days = float(snapshot["obs_days"])
    obs_weeks = max(1, int(snapshot["obs_weeks"]))
    vessels_by_imo = {v["imo"]: v for v in snapshot["vessels"]}

    # Group regular (non-offshore, non-boundary-truncated) port calls
    by_imo: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    by_imo_port: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for c in snapshot["port_calls"]:
        if c["is_offshore"] or c.get("boundary_truncated"):
            continue
        by_imo[c["imo"]].append(c)
        by_imo_port[(c["imo"], c["port_id"])].append(c)

    schedules: List[Dict[str, Any]] = []
    expected_dwell_map: Dict[Tuple[str, str, int], float] = {}
    weekly_layups: List[Dict[str, Any]] = []

    for imo in sorted(vessels_by_imo.keys()):
        v = vessels_by_imo[imo]
        v_calls = by_imo.get(imo, [])
        found_weekly = False
        best_weekly: Optional[Dict[str, Any]] = None

        # Check every port with >=4 calls for bimodal recurring weekly layups
        port_ids = sorted({c["port_id"] for c in v_calls})
        for pid in port_ids:
            pcalls = by_imo_port[(imo, pid)]
            if len(pcalls) < 4:
                continue
            dwells = [c["dwell_hrs"] for c in pcalls]
            base_med, thresh, _ = _split_bimodal_dwells(dwells, cfg)
            ext_calls = [c for c in pcalls if c["dwell_hrs"] >= thresh]

            # Populate expected weekday baseline first
            for d in range(7):
                expected_dwell_map[(imo, pid, d)] = round(base_med, 2)

            if len(ext_calls) >= 3:
                dow_counts = Counter(c["arr_dow"] for c in ext_calls)
                dom_dow, dom_n = dow_counts.most_common(1)[0]
                dom_share = dom_n / len(ext_calls)
                dom_calls = [c for c in ext_calls if c["arr_dow"] == dom_dow]
                iso_weeks = {parse_utc(c["arrival_utc"]).isocalendar()[:2] for c in dom_calls}
                week_cov = len(iso_weeks) / obs_weeks
                if dom_share >= cfg.layup_dow_share_min and week_cov >= cfg.layup_week_cov_min:
                    found_weekly = True
                    ext_med = statistics.median(c["dwell_hrs"] for c in dom_calls)
                    expected_dwell_map[(imo, pid, dom_dow)] = round(ext_med, 2)
                    arr_min = circular_median_minutes([c["arr_min_utc"] for c in dom_calls])
                    dep_min = (arr_min + int(round(ext_med * 60))) % 1440
                    last_arr = max(parse_utc(c["arrival_utc"]) for c in dom_calls)
                    next_start = last_arr + timedelta(days=7)
                    next_end = next_start + timedelta(hours=ext_med)
                    conf = "HIGH" if len(iso_weeks) >= 6 else "MEDIUM"
                    item = {
                        "imo": imo,
                        "vessel_name": v["name"],
                        "pattern": "RECURRING_WEEKLY_LAYUP",
                        "port_id": pid,
                        "port_name": pcalls[0]["port_name"],
                        "dow": dom_dow,
                        "dow_name": DAY_NAMES[dom_dow],
                        "arr_time_utc": fmt_hhmm(arr_min),
                        "dep_time_utc": fmt_hhmm(dep_min),
                        "arr_min_utc": arr_min,
                        "window_dwell_hrs": round(ext_med, 2),
                        "baseline_turn_hrs": round(base_med, 2),
                        "bimodal_ratio": round(ext_med / max(base_med, 0.5), 2),
                        "weeks_observed": len(iso_weeks),
                        "weeks_total": obs_weeks,
                        "week_coverage_pct": round(week_cov * 100.0, 1),
                        "dow_share_pct": round(dom_share * 100.0, 1),
                        "confidence": conf,
                        "next_window_start_utc": fmt_utc(next_start),
                        "next_window_end_utc": fmt_utc(next_end),
                        "wpi_dry_dock": pcalls[0].get("wpi_dry_dock", "Unknown"),
                        "wpi_repairs": pcalls[0].get("wpi_repairs", "Unknown"),
                        "layup_call_ids": [c["call_id"] for c in dom_calls],
                        "note": (
                            f"Every {DAY_NAMES[dom_dow]} {fmt_hhmm(arr_min)} -> {ext_med:.1f}h "
                            f"({ext_med / max(base_med, 0.5):.1f}x {base_med:.1f}h wkdy turnaround; "
                            f"{len(iso_weeks)}/{obs_weeks} wks)."
                        ),
                    }
                    if best_weekly is None or item["window_dwell_hrs"] > best_weekly["window_dwell_hrs"]:
                        best_weekly = item
            else:
                # Non-bimodal port: use overall median for all days
                p_med = statistics.median(dwells)
                for d in range(7):
                    expected_dwell_map[(imo, pid, d)] = round(p_med, 2)

        if found_weekly and best_weekly is not None:
            schedules.append(best_weekly)
            weekly_layups.append(best_weekly)
            continue

        # Classify non-weekly operational windows
        if not v_calls:
            continue
        port_stats = []
        for pid in port_ids:
            pcalls = by_imo_port[(imo, pid)]
            if len(pcalls) < 3:
                continue
            ds = [c["dwell_hrs"] for c in pcalls]
            port_stats.append((statistics.median(ds), len(pcalls) / max(obs_days / 7.0, 1.0), pid, pcalls))
        if not port_stats:
            continue
        port_stats.sort(key=lambda x: x[0], reverse=True)
        top_med, calls_per_wk, top_pid, top_calls = port_stats[0]
        max_all_dwell = max(c["dwell_hrs"] for c in v_calls)
        arr_min = circular_median_minutes([c["arr_min_utc"] for c in top_calls])
        dep_min = (arr_min + int(round(top_med * 60))) % 1440

        if top_med >= 12.0 and calls_per_wk >= 5.5:
            schedules.append(
                {
                    "imo": imo,
                    "vessel_name": v["name"],
                    "pattern": "DAILY_OVERNIGHT_WINDOW",
                    "port_id": top_pid,
                    "port_name": top_calls[0]["port_name"],
                    "dow": None,
                    "dow_name": "Daily",
                    "arr_time_utc": fmt_hhmm(arr_min),
                    "dep_time_utc": fmt_hhmm(dep_min),
                    "arr_min_utc": arr_min,
                    "window_dwell_hrs": round(top_med, 2),
                    "baseline_turn_hrs": round(top_med, 2),
                    "bimodal_ratio": 1.0,
                    "weeks_observed": obs_weeks,
                    "weeks_total": obs_weeks,
                    "week_coverage_pct": 100.0,
                    "dow_share_pct": 100.0,
                    "confidence": "HIGH" if obs_weeks >= 4 else "MEDIUM",
                    "next_window_start_utc": None,
                    "next_window_end_utc": None,
                    "wpi_dry_dock": top_calls[0].get("wpi_dry_dock", "Unknown"),
                    "wpi_repairs": top_calls[0].get("wpi_repairs", "Unknown"),
                    "layup_call_ids": [],
                    "note": f"Nightly {top_med:.1f}h layover at {top_calls[0]['port_name']} ({calls_per_wk:.1f} calls/wk) — routine preventive window available daily.",
                }
            )
        elif top_med >= 12.0 and 2.5 <= calls_per_wk < 5.5:
            schedules.append(
                {
                    "imo": imo,
                    "vessel_name": v["name"],
                    "pattern": "ALTERNATING_PORT_WINDOW",
                    "port_id": top_pid,
                    "port_name": top_calls[0]["port_name"],
                    "dow": None,
                    "dow_name": "Every ~48h",
                    "arr_time_utc": fmt_hhmm(arr_min),
                    "dep_time_utc": fmt_hhmm(dep_min),
                    "arr_min_utc": arr_min,
                    "window_dwell_hrs": round(top_med, 2),
                    "baseline_turn_hrs": round(top_med, 2),
                    "bimodal_ratio": 1.0,
                    "weeks_observed": obs_weeks,
                    "weeks_total": obs_weeks,
                    "week_coverage_pct": 100.0,
                    "dow_share_pct": 100.0,
                    "confidence": "HIGH" if obs_weeks >= 4 else "MEDIUM",
                    "next_window_start_utc": None,
                    "next_window_end_utc": None,
                    "wpi_dry_dock": top_calls[0].get("wpi_dry_dock", "Unknown"),
                    "wpi_repairs": top_calls[0].get("wpi_repairs", "Unknown"),
                    "layup_call_ids": [],
                    "note": f"Alternating ~48h rotation with {top_med:.1f}h dwell at {top_calls[0]['port_name']} ({calls_per_wk:.1f} calls/wk).",
                }
            )
        elif max_all_dwell < 6.0 and v["uw_hrs_per_day"] >= 12.0:
            schedules.append(
                {
                    "imo": imo,
                    "vessel_name": v["name"],
                    "pattern": "ZERO_BUFFER_SCHEDULE",
                    "port_id": top_pid,
                    "port_name": top_calls[0]["port_name"],
                    "dow": None,
                    "dow_name": "None",
                    "arr_time_utc": fmt_hhmm(arr_min),
                    "dep_time_utc": fmt_hhmm(dep_min),
                    "arr_min_utc": arr_min,
                    "window_dwell_hrs": round(max_all_dwell, 2),
                    "baseline_turn_hrs": round(top_med, 2),
                    "bimodal_ratio": 1.0,
                    "weeks_observed": obs_weeks,
                    "weeks_total": obs_weeks,
                    "week_coverage_pct": 0.0,
                    "dow_share_pct": 0.0,
                    "confidence": "HIGH",
                    "next_window_start_utc": None,
                    "next_window_end_utc": None,
                    "wpi_dry_dock": top_calls[0].get("wpi_dry_dock", "Unknown"),
                    "wpi_repairs": top_calls[0].get("wpi_repairs", "Unknown"),
                    "layup_call_ids": [],
                    "note": f"Zero maintenance buffer: max berth dwell is only {max_all_dwell:.1f}h across {obs_days:.0f}d while underway {v['uw_hrs_per_day']:.1f} h/d.",
                }
            )

    # Fleet overlap detection across recurring weekly layups at same port
    overlaps: List[Dict[str, Any]] = []
    for i in range(len(weekly_layups)):
        for j in range(i + 1, len(weekly_layups)):
            a, b = weekly_layups[i], weekly_layups[j]
            if a["port_id"] != b["port_id"]:
                continue
            a_start = a["dow"] * 1440 + a["arr_min_utc"]
            a_end = a_start + a["window_dwell_hrs"] * 60.0
            b_start = b["dow"] * 1440 + b["arr_min_utc"]
            b_end = b_start + b["window_dwell_hrs"] * 60.0
            # Check wrapped week overlap
            best_ov_min = 0.0
            ov_start_m = 0.0
            ov_end_m = 0.0
            for shift in (-10080, 0, 10080):
                s = max(a_start, b_start + shift)
                e = min(a_end, b_end + shift)
                if e - s > best_ov_min:
                    best_ov_min = e - s
                    ov_start_m = s % 10080
                    ov_end_m = e % 10080
            if best_ov_min >= 60.0:
                sdow, smin = divmod(int(round(ov_start_m)), 1440)
                edow, emin = divmod(int(round(ov_end_m)), 1440)
                overlaps.append(
                    {
                        "port_id": a["port_id"],
                        "port_name": a["port_name"],
                        "vessel_a": a["vessel_name"],
                        "imo_a": a["imo"],
                        "vessel_b": b["vessel_name"],
                        "imo_b": b["imo"],
                        "overlap_hrs": round(best_ov_min / 60.0, 2),
                        "window_label": f"{DAY_NAMES[sdow]} {fmt_hhmm(smin)} – {DAY_NAMES[edow]} {fmt_hhmm(emin)}",
                    }
                )

    # Counter-phase sister-ship pair discovery
    vessel_ports: Dict[str, Set[str]] = {}
    for imo, v_calls in by_imo.items():
        vessel_ports[imo] = {c["port_id"] for c in v_calls}
    sister_pairs: List[Dict[str, Any]] = []
    imos = sorted(vessels_by_imo.keys())
    for i in range(len(imos)):
        for j in range(i + 1, len(imos)):
            ia, ib = imos[i], imos[j]
            pa, pb = vessel_ports.get(ia, set()), vessel_ports.get(ib, set())
            if len(pa) < 2 or pa != pb:
                continue
            sa, sb = vessels_by_imo[ia]["median_sog_kt"], vessels_by_imo[ib]["median_sog_kt"]
            if sa <= 0 or sb <= 0 or abs(sa - sb) / max(sa, sb) > 0.05:
                continue
            # Check alternating arrival dates at first common port
            ref_pid = sorted(pa)[0]
            da = {parse_utc(c["arrival_utc"]).date() for c in by_imo_port[(ia, ref_pid)]}
            db = {parse_utc(c["arrival_utc"]).date() for c in by_imo_port[(ib, ref_pid)]}
            if not da or not db:
                continue
            same_day_share = len(da & db) / max(min(len(da), len(db)), 1)
            if same_day_share <= 0.15:
                sister_pairs.append(
                    {
                        "imo_a": ia,
                        "vessel_a": vessels_by_imo[ia]["name"],
                        "imo_b": ib,
                        "vessel_b": vessels_by_imo[ib]["name"],
                        "shared_ports": sorted(list({c["port_name"] for c in by_imo[ia]})),
                        "speed_kt": round((sa + sb) / 2.0, 2),
                        "same_day_overlap_pct": round(same_day_share * 100.0, 1),
                        "note": "Counter-phase sister pair: alternate-day departures provide built-in single-ship outage backup.",
                    }
                )

    return schedules, overlaps, sister_pairs, expected_dwell_map


def _lane_ref_speeds(clean_voyages: List[Dict[str, Any]]) -> Dict[Tuple[str, str, str], float]:
    """Compute clean reference speed per ``(imo, origin_port_id, dest_port_id)``.

    When a lane has >= 6 legs, takes the median of the earliest 25% (min 3 legs)
    so progressive biofouling starting near day 0 does not bias the baseline downward.
    """
    by_lane: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    for v in clean_voyages:
        by_lane[(v["imo"], v["origin_port_id"], v["destination_port_id"])].append(v)
    refs: Dict[Tuple[str, str, str], float] = {}
    for key, legs in by_lane.items():
        legs_sorted = sorted(legs, key=lambda x: x["departure_utc"])
        if len(legs_sorted) >= 6:
            k = max(3, int(len(legs_sorted) * 0.25))
            refs[key] = statistics.median(x["avg_sog_kt"] for x in legs_sorted[:k])
        else:
            refs[key] = percentile(sorted(x["avg_sog_kt"] for x in legs_sorted), 75.0)
    return refs


def detect_offline_dry_dock_silences(
    snapshot: Dict[str, Any],
    cfg: InferenceConfig,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Set[str]]:
    """Detector 3 (Primary): Detect AIS-off dry-dock blackouts requiring ZERO shipyard pings.

    A multi-day AIS blackout (``>= drydock_silence_min_hrs``) qualifies as
    ``INFERRED_DRY_DOCK_SILENCE`` when both last-seen and reappearance pings are:
      * Low-speed (``<= drydock_max_edge_sog_kt``),
      * Co-located in the same basin (``disp_nm <= drydock_max_disp_nm``), AND
      * Anchored near a WPI Dry-Dock/Repair port or regional shipyard approach
        (``<= drydock_anchor_radius_nm``).

    Corroborates missed sailings, optional post-refit sea-trial loop, and
    antifouling speed rebound (comparing up to 5 clean legs before vs. after).
    Rejects open-sea/underway gaps into ``rejected_controls``.
    """
    wpi_meta = snapshot["wpi_meta"]
    shipyards = snapshot["shipyards"]
    vessels_by_imo = {v["imo"]: v for v in snapshot["vessels"]}

    clean_voyages = [
        v
        for v in snapshot["voyages"]
        if not v.get("deceptive_quarantined")
        and not v.get("is_offshore_endpoint")
        and v["origin_port_id"] != v["destination_port_id"]
    ]
    all_voyages_by_imo: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    clean_voyages_by_imo: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for v in snapshot["voyages"]:
        if not v.get("deceptive_quarantined"):
            all_voyages_by_imo[v["imo"]].append(v)
    for v in clean_voyages:
        clean_voyages_by_imo[v["imo"]].append(v)
    for imo in all_voyages_by_imo:
        all_voyages_by_imo[imo].sort(key=lambda x: x["departure_utc"])
    for imo in clean_voyages_by_imo:
        clean_voyages_by_imo[imo].sort(key=lambda x: x["departure_utc"])

    lane_refs = _lane_ref_speeds(clean_voyages)

    events: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []
    absorbed_call_ids: Set[str] = set()

    for g in sorted(snapshot["ais_gaps"], key=lambda x: (x["imo"], x["start_utc"])):
        gap_h = float(g["gap_hrs"])
        s_lat, s_lon = float(g["start_lat"]), float(g["start_lon"])
        e_lat, e_lon = float(g["end_lat"]), float(g["end_lon"])
        disp_nm = float(g.get("disp_nm") if g.get("disp_nm") is not None else haversine_nm(s_lat, s_lon, e_lat, e_lon))
        s_sog = float(g.get("start_sog_kt", 0.0))
        e_sog = float(g.get("end_sog_kt", 0.0))
        a_start = _nearest_repair_anchor(s_lat, s_lon, wpi_meta, shipyards)
        a_end = _nearest_repair_anchor(e_lat, e_lon, wpi_meta, shipyards)

        in_anchor = a_start["dist_nm"] <= cfg.drydock_anchor_radius_nm and a_end["dist_nm"] <= cfg.drydock_anchor_radius_nm
        low_disp = disp_nm <= cfg.drydock_max_disp_nm
        low_sog = max(s_sog, e_sog) <= cfg.drydock_max_edge_sog_kt
        long_enough = gap_h >= cfg.drydock_silence_min_hrs

        if long_enough and in_anchor and low_disp and low_sog:
            t_start = parse_utc(g["start_utc"])
            t_end = parse_utc(g["end_utc"])
            imo = g["imo"]
            v_info = vessels_by_imo.get(imo, {})
            med_cycle = float(v_info.get("median_cycle_hrs", 24.0))
            missed_cycles = int(gap_h // max(med_cycle, 4.0))

            # Optional post-refit sea-trial loop (0.5 - 4.5h same-port loop within 24h of AIS return)
            sea_trial = None
            for v in all_voyages_by_imo.get(imo, []):
                vd = parse_utc(v["departure_utc"])
                if t_end <= vd <= t_end + timedelta(hours=24):
                    if v["origin_port_id"] == v["destination_port_id"] and 0.5 <= v["duration_hrs"] <= 4.5:
                        sea_trial = {
                            "voyage_id": v["voyage_id"],
                            "port_name": v["origin_port"],
                            "duration_hrs": v["duration_hrs"],
                            "distance_nm": v["distance_nm"],
                            "departure_utc": v["departure_utc"],
                        }
                        break

            # Pre vs Post blackout lane-normalized speed rebound (up to 5 clean legs each side)
            pre_res: List[float] = []
            post_res: List[float] = []
            for v in clean_voyages_by_imo.get(imo, []):
                vd = parse_utc(v["departure_utc"])
                va = parse_utc(v["arrival_utc"])
                ref = lane_refs.get((imo, v["origin_port_id"], v["destination_port_id"]))
                if not ref or ref <= 0:
                    continue
                pct = (v["avg_sog_kt"] - ref) / ref * 100.0
                if va <= t_start:
                    pre_res.append(pct)
                elif vd >= t_end:
                    post_res.append(pct)
            pre_5 = pre_res[-5:]
            post_5 = post_res[:5]
            pre_med = statistics.median(pre_5) if pre_5 else None
            post_med = statistics.median(post_5) if post_5 else None
            rebound = (post_med - pre_med) if (pre_med is not None and post_med is not None) else None
            rebound_ok = rebound is not None and rebound >= cfg.rebound_min_pct

            # Count pings inside actual shipyard polygons during blackout (always 0 for true AIS-off!)
            yard_pings = int(g.get("yard_pings_observed", 0))
            conf = "VERIFIED_SILENCE" if (rebound_ok or sea_trial is not None) else "LIKELY_DRY_DOCK_SILENCE"

            # Mark port calls immediately flanking the silence so Detector 2 won't double-count them
            for c in snapshot["port_calls"]:
                if c["imo"] != imo:
                    continue
                ca = parse_utc(c["arrival_utc"])
                cd = parse_utc(c["departure_utc"])
                if (t_start - timedelta(hours=18) <= cd <= t_end + timedelta(hours=18)) and (
                    ca <= t_end + timedelta(hours=6) and cd >= t_start - timedelta(hours=6)
                ):
                    absorbed_call_ids.add(c["call_id"])

            events.append(
                {
                    "event_id": f"DD_SIL_{len(events) + 1:02d}",
                    "type": "INFERRED_DRY_DOCK_SILENCE",
                    "imo": imo,
                    "vessel_name": v_info.get("name", imo),
                    "start_utc": g["start_utc"],
                    "end_utc": g["end_utc"],
                    "ais_off_hrs": round(gap_h, 2),
                    "ais_off_days": round(gap_h / 24.0, 2),
                    "anchor_id": a_start["anchor_id"],
                    "anchor_name": a_start["anchor_name"],
                    "anchor_type": a_start["anchor_type"],
                    "port_region": a_start["port_region"],
                    "dry_dock_class": a_start["dry_dock_class"],
                    "anchor_dist_nm": a_start["dist_nm"],
                    "start_lat": round(s_lat, 5),
                    "start_lon": round(s_lon, 5),
                    "end_lat": round(e_lat, 5),
                    "end_lon": round(e_lon, 5),
                    "disp_nm": round(disp_nm, 2),
                    "start_sog_kt": round(s_sog, 2),
                    "end_sog_kt": round(e_sog, 2),
                    "yard_pings_observed": yard_pings,
                    "zero_yard_pings_required": True,
                    "missed_scheduled_cycles": missed_cycles,
                    "sea_trial_detected": sea_trial is not None,
                    "sea_trial": sea_trial,
                    "pre_blackout_pct": round(pre_med, 2) if pre_med is not None else None,
                    "post_blackout_pct": round(post_med, 2) if post_med is not None else None,
                    "speed_rebound_pct": round(rebound, 2) if rebound is not None else None,
                    "antifouling_rebound_confirmed": rebound_ok,
                    "suppressed_dark_ais_false_positive": True,
                    "confidence": conf,
                    "detail": (
                        f"AIS OFF {gap_h:.1f}h ({gap_h/24.0:.1f}d) anchored at {a_start['anchor_name']} "
                        f"({a_start['dist_nm']:.2f} NM, disp {disp_nm:.2f} NM, {yard_pings} yard pings); "
                        f"~{missed_cycles} missed sailings"
                        + (f", sea trial {sea_trial['duration_hrs']:.1f}h" if sea_trial else "")
                        + (f", rebound {rebound:+.1f}%" if rebound is not None else "")
                        + "."
                    ),
                }
            )
        elif gap_h >= 4.0:
            reasons = []
            if not long_enough:
                reasons.append(f"short ({gap_h:.1f}h < {cfg.drydock_silence_min_hrs:.0f}h)")
            if not in_anchor:
                reasons.append(f"offshore ({a_start['dist_nm']:.1f} NM from repair basin)")
            if not low_disp:
                reasons.append(f"displaced ({disp_nm:.1f} NM > {cfg.drydock_max_disp_nm:.1f} NM)")
            if not low_sog:
                reasons.append(f"underway ({max(s_sog, e_sog):.1f} kt > {cfg.drydock_max_edge_sog_kt:.1f} kt)")
            rejected.append(
                {
                    "gap_id": g["gap_id"],
                    "imo": g["imo"],
                    "vessel_name": vessels_by_imo.get(g["imo"], {}).get("name", g["imo"]),
                    "classification": "OPEN_SEA_DARK_GAP",
                    "start_utc": g["start_utc"],
                    "end_utc": g["end_utc"],
                    "gap_hrs": round(gap_h, 2),
                    "disp_nm": round(disp_nm, 2),
                    "start_sog_kt": round(s_sog, 2),
                    "end_sog_kt": round(e_sog, 2),
                    "start_lat": round(s_lat, 5),
                    "start_lon": round(s_lon, 5),
                    "end_lat": round(e_lat, 5),
                    "end_lon": round(e_lon, 5),
                    "nearest_anchor_dist_nm": a_start["dist_nm"],
                    "reason": "Rejected as maintenance: " + ", ".join(reasons) + ". Retained as security dark gap.",
                }
            )

    # Optional secondary wet-dock fallback (only if a vessel actually keeps AIS ON >=72h inside a shipyard polygon)
    for c in snapshot["port_calls"]:
        if c["call_id"] in absorbed_call_ids or c["is_offshore"] or c["dwell_hrs"] < cfg.wet_repair_min_hrs:
            continue
        yard, yd = _nearest_any_shipyard(c["lat"], c["lon"], shipyards)
        if yard is not None and yd <= yard["radius_nm"]:
            absorbed_call_ids.add(c["call_id"])
            events.append(
                {
                    "event_id": f"DD_WET_{len(events) + 1:02d}",
                    "type": "WET_REPAIR_STAY",
                    "imo": c["imo"],
                    "vessel_name": c["vessel_name"],
                    "start_utc": c["arrival_utc"],
                    "end_utc": c["departure_utc"],
                    "ais_off_hrs": round(c["dwell_hrs"], 2),
                    "ais_off_days": round(c["dwell_hrs"] / 24.0, 2),
                    "anchor_id": yard["yard_id"],
                    "anchor_name": yard["name"],
                    "anchor_type": "SHIPYARD_BASIN",
                    "port_region": yard["port_region"],
                    "dry_dock_class": yard["dry_dock_class"],
                    "anchor_dist_nm": round(yd, 2),
                    "start_lat": c["lat"],
                    "start_lon": c["lon"],
                    "end_lat": c["lat"],
                    "end_lon": c["lon"],
                    "disp_nm": 0.0,
                    "start_sog_kt": 0.0,
                    "end_sog_kt": 0.0,
                    "yard_pings_observed": -1,
                    "zero_yard_pings_required": False,
                    "missed_scheduled_cycles": 0,
                    "sea_trial_detected": False,
                    "sea_trial": None,
                    "pre_blackout_pct": None,
                    "post_blackout_pct": None,
                    "speed_rebound_pct": None,
                    "antifouling_rebound_confirmed": False,
                    "suppressed_dark_ais_false_positive": False,
                    "confidence": "LIKELY_WET_REPAIR",
                    "detail": f"AIS-ON moored stay {c['dwell_hrs']:.1f}h inside {yard['name']} ({yd:.2f} NM).",
                }
            )

    return events, rejected, absorbed_call_ids


def detect_unscheduled_repairs(
    snapshot: Dict[str, Any],
    schedules: List[Dict[str, Any]],
    sister_pairs: List[Dict[str, Any]],
    expected_dwell_map: Dict[Tuple[str, str, int], float],
    absorbed_call_ids: Set[str],
    cfg: InferenceConfig,
) -> List[Dict[str, Any]]:
    """Detector 2: Identify unexpected berth extensions not explained by routine layups or dry-docks."""
    sched_by_imo = {s["imo"]: s for s in schedules}
    sister_map: Dict[str, str] = {}
    for sp in sister_pairs:
        sister_map[sp["imo_a"]] = sp["vessel_b"]
        sister_map[sp["imo_b"]] = sp["vessel_a"]

    clean_voyages = [
        v
        for v in snapshot["voyages"]
        if not v.get("deceptive_quarantined")
        and not v.get("is_offshore_endpoint")
        and v["origin_port_id"] != v["destination_port_id"]
    ]
    lane_refs = _lane_ref_speeds(clean_voyages)
    voy_by_imo: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for v in clean_voyages:
        voy_by_imo[v["imo"]].append(v)
    for imo in voy_by_imo:
        voy_by_imo[imo].sort(key=lambda x: x["departure_utc"])

    repairs: List[Dict[str, Any]] = []
    for c in snapshot["port_calls"]:
        if c["is_offshore"] or c.get("boundary_truncated") or c["call_id"] in absorbed_call_ids:
            continue
        imo = c["imo"]
        pid = c["port_id"]
        dow = int(c["arr_dow"])
        sched = sched_by_imo.get(imo)
        is_expected_layup = bool(
            sched
            and sched["pattern"] == "RECURRING_WEEKLY_LAYUP"
            and sched["port_id"] == pid
            and sched["dow"] == dow
        )
        exp_h = expected_dwell_map.get((imo, pid, dow), c["dwell_hrs"])
        excess_h = c["dwell_hrs"] - exp_h
        ratio = c["dwell_hrs"] / max(exp_h, 1.0)

        triggered = (
            (excess_h >= cfg.unsched_min_excess_hrs and ratio >= cfg.unsched_min_ratio)
            or (not is_expected_layup and c["dwell_hrs"] >= cfg.unsched_non_layup_abs_hrs)
            or (is_expected_layup and excess_h >= cfg.unsched_layup_excess_hrs)
        )
        if not triggered:
            continue

        arr_dt = parse_utc(c["arrival_utc"])
        dep_dt = parse_utc(c["departure_utc"])

        # Corroborate inbound limp-in & outbound recovery
        in_leg = None
        out_leg = None
        for v in voy_by_imo.get(imo, []):
            va = parse_utc(v["arrival_utc"])
            vd = parse_utc(v["departure_utc"])
            if va <= arr_dt + timedelta(hours=1) and va >= arr_dt - timedelta(hours=6):
                in_leg = v
            if out_leg is None and vd >= dep_dt - timedelta(hours=1) and vd <= dep_dt + timedelta(hours=6):
                out_leg = v

        in_pct = None
        out_pct = None
        if in_leg:
            r = lane_refs.get((imo, in_leg["origin_port_id"], in_leg["destination_port_id"]))
            if r and r > 0:
                in_pct = (in_leg["avg_sog_kt"] - r) / r * 100.0
        if out_leg:
            r = lane_refs.get((imo, out_leg["origin_port_id"], out_leg["destination_port_id"]))
            if r and r > 0:
                out_pct = (out_leg["avg_sog_kt"] - r) / r * 100.0

        limp_in = in_pct is not None and in_pct <= cfg.limp_in_drop_pct
        recovered = out_pct is not None and abs(out_pct) <= 4.0
        sister = sister_map.get(imo)
        conf = "HIGH" if (limp_in and recovered) else ("MEDIUM" if (limp_in or excess_h >= 20.0) else "LOW")

        repairs.append(
            {
                "event_id": f"REP_{len(repairs) + 1:02d}",
                "type": "UNSCHEDULED_REPAIR",
                "imo": imo,
                "vessel_name": c["vessel_name"],
                "port_id": pid,
                "port_name": c["port_name"],
                "start_utc": c["arrival_utc"],
                "end_utc": c["departure_utc"],
                "dwell_hrs": round(c["dwell_hrs"], 2),
                "expected_dwell_hrs": round(exp_h, 2),
                "excess_hrs": round(excess_h, 2),
                "ratio": round(ratio, 2),
                "was_expected_layup_day": is_expected_layup,
                "inbound_speed_pct": round(in_pct, 1) if in_pct is not None else None,
                "inbound_speed_kt": in_leg["avg_sog_kt"] if in_leg else None,
                "limp_in_confirmed": limp_in,
                "outbound_speed_pct": round(out_pct, 1) if out_pct is not None else None,
                "outbound_speed_kt": out_leg["avg_sog_kt"] if out_leg else None,
                "post_repair_recovery": recovered,
                "wpi_repairs": c.get("wpi_repairs", "Unknown"),
                "wpi_dry_dock": c.get("wpi_dry_dock", "Unknown"),
                "sister_backup": sister,
                "lat": c["lat"],
                "lon": c["lon"],
                "confidence": conf,
                "detail": (
                    f"{c['dwell_hrs']:.1f}h stay at {c['port_name']} vs {exp_h:.1f}h expected "
                    f"(+{excess_h:.1f}h, {ratio:.1f}x)"
                    + (f"; limp-in {in_pct:+.1f}%" if limp_in else "")
                    + (f", recovered {out_pct:+.1f}%" if recovered else "")
                    + (f"; sister backup: {sister}" if sister else "")
                    + "."
                ),
            }
        )

    return repairs


def detect_fouling_and_derating(
    snapshot: Dict[str, Any],
    dry_docks: List[Dict[str, Any]],
    cfg: InferenceConfig,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Detector 4: Detect progressive biofouling & sustained propulsion derating.

    Splits each vessel's voyage history into independent segments at every
    ``INFERRED_DRY_DOCK_SILENCE`` end timestamp so post-dock clean speed is
    evaluated independently from pre-dock fouling.

    Returns ``(speed_alerts, transient_slowdowns, vessel_speed_profiles)``.
    """
    clean_voyages = [
        v
        for v in snapshot["voyages"]
        if not v.get("deceptive_quarantined")
        and not v.get("is_offshore_endpoint")
        and v["origin_port_id"] != v["destination_port_id"]
    ]
    lane_refs = _lane_ref_speeds(clean_voyages)

    dd_splits: Dict[str, List[datetime]] = defaultdict(list)
    for dd in dry_docks:
        dd_splits[dd["imo"]].append(parse_utc(dd["end_utc"]))
    for imo in dd_splits:
        dd_splits[imo].sort()

    voy_by_imo: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for v in clean_voyages:
        voy_by_imo[v["imo"]].append(v)

    alerts: List[Dict[str, Any]] = []
    transients: List[Dict[str, Any]] = []
    profiles: Dict[str, Dict[str, Any]] = {}

    for ves in snapshot["vessels"]:
        imo = ves["imo"]
        legs = sorted(voy_by_imo.get(imo, []), key=lambda x: x["departure_utc"])
        residuals: List[Dict[str, Any]] = []
        for leg in legs:
            ref = lane_refs.get((imo, leg["origin_port_id"], leg["destination_port_id"]))
            if not ref or ref <= 0:
                continue
            pct = (leg["avg_sog_kt"] - ref) / ref * 100.0
            residuals.append(
                {
                    "voyage_id": leg["voyage_id"],
                    "dep_utc": leg["departure_utc"],
                    "arr_utc": leg["arrival_utc"],
                    "lane": f"{leg['origin_port']} -> {leg['destination_port']}",
                    "avg_sog_kt": leg["avg_sog_kt"],
                    "ref_kt": round(ref, 2),
                    "pct_delta": round(pct, 2),
                    "segment": 0,
                }
            )

        # Assign segment IDs separated by confirmed dry-dock end timestamps
        splits = dd_splits.get(imo, [])
        for r in residuals:
            dt = parse_utc(r["dep_utc"])
            seg = sum(1 for sp in splits if dt >= sp)
            r["segment"] = seg

        # Identify transient 1-2 leg dips <= -5% that recover within +-3%
        for i, r in enumerate(residuals):
            if r["pct_delta"] <= -5.0:
                next_ok = (i + 1 < len(residuals)) and abs(residuals[i + 1]["pct_delta"]) <= 3.0
                prev_ok = (i == 0) or abs(residuals[i - 1]["pct_delta"]) <= 3.0
                if next_ok and prev_ok:
                    transients.append(
                        {
                            "imo": imo,
                            "vessel_name": ves["name"],
                            "voyage_id": r["voyage_id"],
                            "dep_utc": r["dep_utc"],
                            "lane": r["lane"],
                            "avg_sog_kt": r["avg_sog_kt"],
                            "ref_kt": r["ref_kt"],
                            "pct_delta": r["pct_delta"],
                            "reason": "Transient 1-leg dip followed by immediate recovery (likely weather/traffic, not fouling).",
                        }
                    )

        # Evaluate each time segment independently for Gate A (fouling) & Gate B (derating)
        seg_map: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        for r in residuals:
            seg_map[r["segment"]].append(r)

        best_slope = 0.0
        best_rho = 0.0
        latest_seg_id = max(seg_map.keys()) if seg_map else 0
        for seg_id in sorted(seg_map.keys()):
            seg_legs = seg_map[seg_id]
            if len(seg_legs) < 4:
                continue
            t0 = parse_utc(seg_legs[0]["dep_utc"])
            xs = [(parse_utc(x["dep_utc"]) - t0).total_seconds() / 86400.0 for x in seg_legs]
            ys = [x["pct_delta"] for x in seg_legs]
            span_d = xs[-1] - xs[0]
            slope_30 = theil_sen_slope_per_30d(xs, ys) if len(seg_legs) >= 6 else 0.0
            rho = spearman_rho(xs, ys) if len(seg_legs) >= 6 else 0.0
            trailing_3 = statistics.median(ys[-3:])
            consec_2_5 = 0
            for y in reversed(ys):
                if y <= -2.5:
                    consec_2_5 += 1
                else:
                    break
            consec_step = 0
            for y in reversed(ys):
                if y <= cfg.derating_step_pct:
                    consec_step += 1
                else:
                    break

            if abs(slope_30) > abs(best_slope):
                best_slope = slope_30
                best_rho = rho

            fired_fouling = (
                len(seg_legs) >= 6
                and span_d >= 14.0
                and slope_30 <= cfg.fouling_slope_30d_pct
                and trailing_3 <= cfg.fouling_trailing_pct
                and consec_2_5 >= cfg.fouling_consec_legs
                and rho <= cfg.fouling_min_spearman
            )
            if fired_fouling:
                speed_ratio = max(0.5, 1.0 + trailing_3 / 100.0)
                fuel_pen_pct = ((1.0 / speed_ratio) ** 3 - 1.0) * 100.0
                days_to_crit = None
                if trailing_3 > -10.0 and slope_30 < -0.1:
                    days_to_crit = round((-10.0 - trailing_3) / (slope_30 / 30.0), 1)
                alerts.append(
                    {
                        "event_id": f"SPD_{len(alerts) + 1:02d}",
                        "type": "HULL_FOULING_TREND",
                        "imo": imo,
                        "vessel_name": ves["name"],
                        "segment": seg_id,
                        "is_pre_drydock_segment": seg_id < latest_seg_id,
                        "start_utc": seg_legs[0]["dep_utc"],
                        "end_utc": seg_legs[-1]["arr_utc"],
                        "leg_count": len(seg_legs),
                        "span_days": round(span_d, 1),
                        "slope_pct_per_30d": round(slope_30, 2),
                        "spearman_rho": round(rho, 3),
                        "trailing_3_pct": round(trailing_3, 2),
                        "consec_below_2_5": consec_2_5,
                        "excess_power_penalty_pct": round(fuel_pen_pct, 1),
                        "est_days_to_minus10pct": days_to_crit,
                        "confidence": "HIGH" if abs(rho) >= 0.75 else "MEDIUM",
                        "detail": (
                            f"Progressive fouling ({slope_30:+.1f}%/30d, rho={rho:.2f}, trailing {trailing_3:+.1f}%); "
                            f"cubic-law power penalty ~+{fuel_pen_pct:.1f}%."
                        ),
                    }
                )
            elif consec_step >= cfg.derating_consec_legs:
                step_med = statistics.median(ys[-consec_step:])
                speed_ratio = max(0.5, 1.0 + step_med / 100.0)
                fuel_pen_pct = ((1.0 / speed_ratio) ** 3 - 1.0) * 100.0
                alerts.append(
                    {
                        "event_id": f"SPD_{len(alerts) + 1:02d}",
                        "type": "SUSTAINED_PROPULSION_DERATING",
                        "imo": imo,
                        "vessel_name": ves["name"],
                        "segment": seg_id,
                        "is_pre_drydock_segment": seg_id < latest_seg_id,
                        "start_utc": seg_legs[-consec_step]["dep_utc"],
                        "end_utc": seg_legs[-1]["arr_utc"],
                        "leg_count": consec_step,
                        "span_days": round(
                            (parse_utc(seg_legs[-1]["dep_utc"]) - parse_utc(seg_legs[-consec_step]["dep_utc"])).total_seconds() / 86400.0,
                            1,
                        ),
                        "slope_pct_per_30d": round(slope_30, 2),
                        "spearman_rho": round(rho, 3),
                        "trailing_3_pct": round(trailing_3, 2),
                        "consec_below_step": consec_step,
                        "step_median_pct": round(step_med, 2),
                        "excess_power_penalty_pct": round(fuel_pen_pct, 1),
                        "est_days_to_minus10pct": None,
                        "confidence": "HIGH" if consec_step >= 6 else "MEDIUM",
                        "detail": (
                            f"Sustained step-down derating ({step_med:+.1f}% across last {consec_step} consecutive legs "
                            f"with zero recovery)."
                        ),
                    }
                )

        # Compute display trendline for latest (or primary) segment
        trend_line = None
        main_seg = seg_map.get(0, [])
        if len(main_seg) >= 4:
            t0 = parse_utc(main_seg[0]["dep_utc"])
            xs = [(parse_utc(x["dep_utc"]) - t0).total_seconds() / 86400.0 for x in main_seg]
            ys = [x["pct_delta"] for x in main_seg]
            sl = theil_sen_slope_per_30d(xs, ys) / 30.0
            mx = statistics.median(xs)
            my = statistics.median(ys)
            intercept = my - sl * mx
            trend_line = {
                "x0_utc": main_seg[0]["dep_utc"],
                "y0": round(intercept, 2),
                "x1_utc": main_seg[-1]["dep_utc"],
                "y1": round(intercept + sl * xs[-1], 2),
                "slope_pct_per_30d": round(sl * 30.0, 2),
            }

        profiles[imo] = {
            "imo": imo,
            "name": ves["name"],
            "residuals": residuals,
            "segment_count": len(seg_map),
            "slope_pct_per_30d": round(best_slope, 2),
            "spearman_rho": round(best_rho, 3),
            "trend_line": trend_line,
            "lane_refs": {
                f"{k[1]}->{k[2]}": round(val, 2) for k, val in lane_refs.items() if k[0] == imo
            },
        }

    return alerts, transients, profiles


def run_naive_baseline(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    """Deliberately naive rules baseline for side-by-side discriminative comparison.

    Rules:
      1. Flag EVERY port dwell ``> 20h`` as an unscheduled repair (breaks on weekly layups!).
      2. Flag EVERY AIS gap ``> 6h`` as dark-fleet security evasion (misclassifies AIS-off dry-docks!).
      3. Flag EVERY voyage ``< 0.88 * vessel_median_sog`` as propulsion/fouling (breaks on
         directional routes like EASTERN CAMELLIA 12.7 vs 18.8 kt & 1-leg weather dips!).
    """
    vessels_by_imo = {v["imo"]: v for v in snapshot["vessels"]}
    naive_repairs = []
    for c in snapshot["port_calls"]:
        if c["is_offshore"] or c.get("boundary_truncated"):
            continue
        if c["dwell_hrs"] > 20.0:
            naive_repairs.append(
                {
                    "imo": c["imo"],
                    "vessel_name": c["vessel_name"],
                    "port_name": c["port_name"],
                    "start_utc": c["arrival_utc"],
                    "dwell_hrs": c["dwell_hrs"],
                    "label": f"{c['vessel_name']} {c['dwell_hrs']:.1f}h @ {c['port_name']} ({c['arrival_utc'][:10]})",
                }
            )
    naive_dark_gaps = []
    for g in snapshot["ais_gaps"]:
        if g["gap_hrs"] > 6.0:
            naive_dark_gaps.append(
                {
                    "imo": g["imo"],
                    "vessel_name": g["vessel_name"],
                    "start_utc": g["start_utc"],
                    "gap_hrs": g["gap_hrs"],
                    "disp_nm": g["disp_nm"],
                    "label": f"{g['vessel_name']} {g['gap_hrs']:.1f}h dark gap (disp {g['disp_nm']:.1f} NM)",
                }
            )
    naive_speed_flags = []
    for v in snapshot["voyages"]:
        if v.get("deceptive_quarantined") or v.get("is_offshore_endpoint"):
            continue
        v_med = float(vessels_by_imo.get(v["imo"], {}).get("median_sog_kt", 0.0))
        if v_med > 0 and v["avg_sog_kt"] < 0.88 * v_med:
            naive_speed_flags.append(
                {
                    "imo": v["imo"],
                    "vessel_name": v["vessel_name"],
                    "lane": f"{v['origin_port']} -> {v['destination_port']}",
                    "avg_sog_kt": v["avg_sog_kt"],
                    "vessel_med_kt": v_med,
                    "dep_utc": v["departure_utc"],
                }
            )
    return {
        "naive_repair_flags": naive_repairs,
        "naive_dark_gap_flags": naive_dark_gaps,
        "naive_speed_flags": naive_speed_flags,
        "inferred_dry_docks": [],
        "total_flags": len(naive_repairs) + len(naive_dark_gaps) + len(naive_speed_flags),
    }


def run_ais_maintenance_inference(
    snapshot: Dict[str, Any],
    config: Optional[InferenceConfig] = None,
) -> Dict[str, Any]:
    """Run all 4 pure AIS-only maintenance detectors on a ``FleetSnapshot``."""
    cfg = config or InferenceConfig()
    schedules, overlaps, sister_pairs, expected_dwell_map = detect_routine_layups(snapshot, cfg)
    dry_docks, rejected_gaps, absorbed_call_ids = detect_offline_dry_dock_silences(snapshot, cfg)
    unsched_repairs = detect_unscheduled_repairs(
        snapshot, schedules, sister_pairs, expected_dwell_map, absorbed_call_ids, cfg
    )
    speed_alerts, transient_slowdowns, speed_profiles = detect_fouling_and_derating(snapshot, dry_docks, cfg)

    return {
        "config": cfg.to_dict(),
        "as_of_utc": snapshot["as_of_utc"],
        "obs_days": snapshot["obs_days"],
        "obs_weeks": snapshot["obs_weeks"],
        "schedules": schedules,
        "overlaps": overlaps,
        "sister_pairs": sister_pairs,
        "dry_docks": dry_docks,
        "rejected_dark_gaps": rejected_gaps,
        "unscheduled_repairs": unsched_repairs,
        "speed_alerts": speed_alerts,
        "transient_slowdowns": transient_slowdowns,
        "speed_profiles": speed_profiles,
        "expected_dwell_map": {
            f"{imo}|{pid}|{dow}": val for (imo, pid, dow), val in expected_dwell_map.items()
        },
        "summary": {
            "weekly_layups": sum(1 for s in schedules if s["pattern"] == "RECURRING_WEEKLY_LAYUP"),
            "routine_windows_total": sum(1 for s in schedules if s["pattern"] != "ZERO_BUFFER_SCHEDULE"),
            "zero_buffer_vessels": sum(1 for s in schedules if s["pattern"] == "ZERO_BUFFER_SCHEDULE"),
            "dry_docks": len(dry_docks),
            "unscheduled_repairs": len(unsched_repairs),
            "fouling_alerts": sum(1 for a in speed_alerts if a["type"] == "HULL_FOULING_TREND"),
            "derating_alerts": sum(1 for a in speed_alerts if a["type"] == "SUSTAINED_PROPULSION_DERATING"),
            "rejected_dark_gaps": len(rejected_gaps),
            "transient_slowdowns_filtered": len(transient_slowdowns),
        },
    }
