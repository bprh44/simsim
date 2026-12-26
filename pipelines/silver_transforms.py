"""
Silver Medallion Transforms:
  - `silver_vessels` & `silver_identity_links`: canonical `vessel_id = unique(Name, IMO, MMSI)` + IMO link table
  - `silver_kinematics` & `silver_late_corrections`: incremental per-vessel kinematics, H3 Res 8/7, strict IDLE
  - `silver_ports` & `silver_port_calls`: true geodesic WPI port matching + deterministic `UNRESOLVED_<h3_res7>`
  - `silver_voyages`: stop-to-stop transits with 4 pure Silver KPIs
"""

from __future__ import annotations

import csv
import math
import os
import tempfile
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import duckdb
import h3

from .foundry_shim import (
    Input,
    Output,
    TransformContext,
    incremental,
    sql_quote,
    transform,
    utc_now_iso,
)

EARTH_RADIUS_NM = 3440.065

VESSEL_ID_SQL = (
    "'VSL_' || substr(sha256("
    "upper(trim(coalesce(Name, ''))) || '|' || "
    "upper(trim(coalesce(IMO, ''))) || '|' || "
    "coalesce(nullif(trim(MMSI), ''), '<NULL>')"
    "), 1, 16)"
)


def haversine_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_NM * math.asin(min(1.0, math.sqrt(max(0.0, a))))


def forward_bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dlam = math.radians(lon2 - lon1)
    y = math.sin(dlam) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlam)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def format_duration_hrs(hrs: float) -> str:
    total_minutes = int(round(max(0.0, hrs) * 60.0))
    return f"{total_minutes // 60}h {total_minutes % 60:02d}m"


def _to_utc_dt(val: Any) -> datetime:
    if isinstance(val, datetime):
        return val.replace(tzinfo=timezone.utc) if val.tzinfo is None else val.astimezone(timezone.utc)
    return datetime.fromisoformat(str(val).replace("Z", "+00:00")).astimezone(timezone.utc)


def _fmt_utc_str(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class PortMatcher:
    """Geodesic port matcher indexed by latitude band for O(1) candidate lookup."""

    def __init__(self, wpi_rows: List[Dict[str, Any]], unresolved_h3_res: int = 7) -> None:
        self.ports = sorted(wpi_rows, key=lambda r: float(r["lat"]))
        self.lats = [float(r["lat"]) for r in self.ports]
        self.max_radius_deg = (max((float(r["radius_nm"]) for r in self.ports), default=5.0) / 60.0) + 0.05
        self.unresolved_h3_res = unresolved_h3_res

    def match(self, lat: float, lon: float, h3_res7: str) -> Dict[str, Any]:
        lo = bisect_left(self.lats, lat - self.max_radius_deg)
        hi = bisect_right(self.lats, lat + self.max_radius_deg)

        best_port: Optional[Dict[str, Any]] = None
        best_dist: float = float("inf")
        for idx in range(lo, hi):
            p = self.ports[idx]
            d_nm = haversine_nm(lat, lon, float(p["lat"]), float(p["lon"]))
            if d_nm <= float(p["radius_nm"]) and d_nm < best_dist:
                best_dist = d_nm
                best_port = p

        if best_port is not None:
            return {
                "port_id": f"WPI_{best_port['wpi_port_number']}",
                "port_name": best_port["port_name"],
                "port_match_status": "MATCHED_WPI",
                "wpi_port_number": best_port["wpi_port_number"],
                "match_dist_nm": round(best_dist, 3),
                "port_lat": float(best_port["lat"]),
                "port_lon": float(best_port["lon"]),
                "country": best_port["country"],
                "unlocode": best_port["unlocode"],
                "harbor_size": best_port["harbor_size"],
                "shelter_afforded": best_port["shelter_afforded"],
                "heavy_swell_restriction": best_port["heavy_swell_restriction"],
                "tide_restriction": best_port["tide_restriction"],
                "pilotage_compulsory": best_port["pilotage_compulsory"],
                "tugs_assistance": best_port["tugs_assistance"],
                "tugs_salvage": best_port["tugs_salvage"],
                "radius_nm": float(best_port["radius_nm"]),
            }

        res_cell = h3_res7 if self.unresolved_h3_res == 7 else h3.latlng_to_cell(lat, lon, self.unresolved_h3_res)
        return {
            "port_id": f"UNRESOLVED_{res_cell}",
            "port_name": f"Unresolved Berth ({res_cell})",
            "port_match_status": "UNRESOLVED_WPI",
            "wpi_port_number": None,
            "match_dist_nm": None,
            "port_lat": round(lat, 6),
            "port_lon": round(lon, 6),
            "country": None,
            "unlocode": None,
            "harbor_size": None,
            "shelter_afforded": None,
            "heavy_swell_restriction": None,
            "tide_restriction": None,
            "pilotage_compulsory": None,
            "tugs_assistance": None,
            "tugs_salvage": None,
            "radius_nm": None,
        }


@incremental()
@transform(
    bronze_pings=Input("bronze/ais_pings"),
    vessels_out=Output("silver/vessels"),
    identity_links_out=Output("silver/identity_links"),
)
def silver_vessels_and_links(
    ctx: TransformContext,
    bronze_pings: Input,
    vessels_out: Output,
    identity_links_out: Output,
) -> Dict[str, Any]:
    """Maintains `silver_vessels` (keyed by `vessel_id`) and `silver_identity_links` (by `IMO`)."""
    added_sql = bronze_pings.sql_read(mode="added")
    if added_sql is None:
        return {"updated": False, "vessel_count": 0}

    conn = ctx.duckdb().conn
    policy_version = str(ctx.policy.get("policy_version", "v1"))

    conn.execute(
        f"""
        CREATE OR REPLACE TEMP VIEW _added_vessel_agg AS
        SELECT
            {VESSEL_ID_SQL} AS vessel_id,
            any_value(Name) AS name,
            any_value(IMO) AS imo,
            any_value(MMSI) AS mmsi,
            max(Type) AS vessel_type,
            bool_and(imo_checksum_valid) AS imo_checksum_valid,
            min(DateTime) AS first_seen_utc,
            max(DateTime) AS last_seen_utc,
            count(*)::BIGINT AS ping_count
        FROM {added_sql}
        GROUP BY vessel_id
        """
    )

    existing_vessels_sql = Input("silver/vessels").bind(ctx.lake_root).sql_read(mode="current")
    if existing_vessels_sql:
        vessels_query = f"""
            WITH combined AS (
                SELECT * FROM {existing_vessels_sql}
                UNION ALL
                SELECT * FROM _added_vessel_agg
            )
            SELECT
                vessel_id,
                any_value(name) AS name,
                any_value(imo) AS imo,
                any_value(mmsi) AS mmsi,
                max(vessel_type) AS vessel_type,
                bool_and(imo_checksum_valid) AS imo_checksum_valid,
                min(first_seen_utc) AS first_seen_utc,
                max(last_seen_utc) AS last_seen_utc,
                sum(ping_count)::BIGINT AS ping_count
            FROM combined
            GROUP BY vessel_id
            ORDER BY imo, vessel_id
        """
    else:
        vessels_query = "SELECT * FROM _added_vessel_agg ORDER BY imo, vessel_id"

    v_txn = vessels_out.write_table(
        conn,
        vessels_query,
        mode="snapshot",
        policy_version=policy_version,
    )

    cur_vessels_sql = Input("silver/vessels").bind(ctx.lake_root).sql_read(mode="current")
    links_query = f"""
        SELECT
            imo,
            vessel_id,
            name,
            mmsi,
            first_seen_utc,
            last_seen_utc,
            ping_count
        FROM {cur_vessels_sql}
        ORDER BY imo, first_seen_utc, vessel_id
    """
    identity_links_out.write_table(
        conn,
        links_query,
        mode="snapshot",
        policy_version=policy_version,
    )
    return {"updated": True, "vessel_count": int(v_txn["row_count"]) if v_txn else 0}


def _compute_vessel_silver(
    pings: List[Dict[str, Any]],
    vessel_id: str,
    port_matcher: PortMatcher,
    idle_speed_kts: float,
    idle_min_dur_s: float,
    policy_version: str,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """
    Runs deterministic kinematics, strict IDLE segmentation, geodesic port calls,
    and stop-to-stop voyages for one `vessel_id`.
    """
    pings.sort(key=lambda r: _to_utc_str_tuple(r))
    enriched: List[Dict[str, Any]] = []
    prev: Optional[Dict[str, Any]] = None

    for idx, r in enumerate(pings):
        dt = _to_utc_dt(r["DateTime"])
        epoch = dt.timestamp()
        lat = float(r["LAT"])
        lon = float(r["LON"])
        sog = float(r["SOG"])
        cog = float(r["COG"]) if r["COG"] is not None else 0.0
        heading = float(r["Heading"]) if r["Heading"] is not None else None

        if prev is None:
            delta_dist_nm = 0.0
            delta_time_s = 0.0
            calc_sog_kts = sog
            calc_cog_deg = cog
            calc_accel = 0.0
            calc_rot = 0.0
        else:
            delta_time_s = max(1.0, epoch - prev["_epoch"])
            delta_dist_nm = haversine_nm(prev["LAT"], prev["LON"], lat, lon)
            if delta_dist_nm < 0.002 and sog < 0.5:
                calc_sog_kts = 0.0
            else:
                calc_sog_kts = min(500.0, delta_dist_nm / (delta_time_s / 3600.0))
            calc_cog_deg = forward_bearing_deg(prev["LAT"], prev["LON"], lat, lon) if delta_dist_nm > 0.005 else cog
            dt_min = max(0.05, delta_time_s / 60.0)
            calc_accel = (calc_sog_kts - prev["calc_sog_kts"]) / dt_min
            h_diff = (calc_cog_deg - prev["calc_cog_deg"] + 540.0) % 360.0 - 180.0
            calc_rot = h_diff / dt_min

        if calc_sog_kts < idle_speed_kts:
            motion_state = "MOORED"
        elif calc_accel >= 0.20:
            motion_state = "ACCELERATING"
        elif calc_accel <= -0.20:
            motion_state = "DECELERATING"
        else:
            motion_state = "CRUISING"

        row = {
            "_idx": idx,
            "_epoch": epoch,
            "_dt": dt,
            "vessel_id": vessel_id,
            "DateTime": dt,
            "LAT": lat,
            "LON": lon,
            "SOG": sog,
            "COG": cog,
            "Heading": heading,
            "Name": r["Name"],
            "IMO": r["IMO"],
            "MMSI": r["MMSI"],
            "Type": int(r["Type"]) if r["Type"] is not None else 0,
            "Status": int(r["Status"]) if r["Status"] is not None else None,
            "Draft": float(r["Draft"]) if r["Draft"] is not None else None,
            "imo_checksum_valid": bool(r["imo_checksum_valid"]),
            "batch_id": r["batch_id"],
            "source_file": r["source_file"],
            "calc_sog_kts": round(calc_sog_kts, 2),
            "calc_sog_mps": round(calc_sog_kts * 0.514444, 3),
            "calc_cog_deg": round(calc_cog_deg, 1),
            "calc_accel_kts_min": round(calc_accel, 3),
            "calc_rot_deg_min": round(calc_rot, 2),
            "delta_dist_nm": round(delta_dist_nm, 4),
            "delta_time_s": round(delta_time_s, 1),
            "motion_state": motion_state,
            "is_idle": False,
            "idle_cell_duration_s": 0.0,
            "h3_res8": h3.latlng_to_cell(lat, lon, 8),
            "h3_res7": h3.latlng_to_cell(lat, lon, 7),
            "voyage_id": "DWELL-00",
            "global_voyage_id": f"DWELL_{vessel_id}_00",
        }
        enriched.append(row)
        prev = row

    # Step 1: Contiguous single-cell low-speed runs
    runs: List[List[Dict[str, Any]]] = []
    cur_run: List[Dict[str, Any]] = []
    for p in enriched:
        is_low = (p["SOG"] < idle_speed_kts) or (p["calc_sog_kts"] < idle_speed_kts)
        if is_low:
            if not cur_run or cur_run[-1]["h3_res8"] == p["h3_res8"]:
                cur_run.append(p)
            else:
                runs.append(cur_run)
                cur_run = [p]
        else:
            if cur_run:
                runs.append(cur_run)
                cur_run = []
    if cur_run:
        runs.append(cur_run)

    raw_idle_blocks: List[Dict[str, Any]] = []
    for run in runs:
        t0 = run[0]["_epoch"]
        total_dur_s = run[-1]["_epoch"] - t0
        confirmed = total_dur_s >= idle_min_dur_s
        formed_ping: Optional[Dict[str, Any]] = None
        for p in run:
            cur_dur = round(p["_epoch"] - t0, 1)
            p["idle_cell_duration_s"] = cur_dur
            if confirmed and cur_dur >= idle_min_dur_s and formed_ping is None:
                formed_ping = p
        if confirmed and formed_ping is not None:
            for p in run:
                p["is_idle"] = True
                p["motion_state"] = "IDLE"
            raw_idle_blocks.append(
                {
                    "start_idx": run[0]["_idx"],
                    "formed_idx": formed_ping["_idx"],
                    "end_idx": run[-1]["_idx"],
                    "start_ep": run[0]["_epoch"],
                    "formed_ep": formed_ping["_epoch"],
                    "end_ep": run[-1]["_epoch"],
                }
            )

    # Step 2: Merge adjacent confirmed IDLE blocks with zero underway pings between them
    idle_stops: List[Dict[str, Any]] = []
    for blk in raw_idle_blocks:
        if not idle_stops:
            idle_stops.append(blk)
        else:
            prev_blk = idle_stops[-1]
            between = enriched[prev_blk["end_idx"] + 1 : blk["start_idx"]]
            underway = sum(
                1 for p in between if p["SOG"] >= idle_speed_kts and p["calc_sog_kts"] >= idle_speed_kts
            )
            if underway == 0:
                prev_blk["end_idx"] = blk["end_idx"]
                prev_blk["end_ep"] = blk["end_ep"]
            else:
                idle_stops.append(blk)

    # Step 3: Build silver_port_calls & silver_ports entries for confirmed IDLE stops
    port_calls: List[Dict[str, Any]] = []
    ports_map: Dict[str, Dict[str, Any]] = {}

    for stop_i, stop in enumerate(idle_stops, start=1):
        stop_pings = enriched[stop["start_idx"] : stop["end_idx"] + 1]
        dwell_id = f"DWELL-{stop_i:02d}"
        global_dwell_id = f"DWELL_{vessel_id}_{stop_i:02d}"
        for p in stop_pings:
            p["voyage_id"] = dwell_id
            p["global_voyage_id"] = global_dwell_id
            p["is_idle"] = True
            p["motion_state"] = "IDLE"

        c_lat = sum(p["LAT"] for p in stop_pings) / len(stop_pings)
        c_lon = sum(p["LON"] for p in stop_pings) / len(stop_pings)
        c_h3_8 = h3.latlng_to_cell(c_lat, c_lon, 8)
        c_h3_7 = h3.latlng_to_cell(c_lat, c_lon, 7)
        matched = port_matcher.match(c_lat, c_lon, c_h3_7)
        stop["port_info"] = matched

        statuses = [p["Status"] for p in stop_pings if p["Status"] is not None]
        status_obs = max(set(statuses), key=statuses.count) if statuses else None

        arr_dt = enriched[stop["start_idx"]]["DateTime"]
        formed_dt = enriched[stop["formed_idx"]]["DateTime"]
        dep_dt = enriched[stop["end_idx"]]["DateTime"]
        dwell_hrs = round((stop["end_ep"] - stop["start_ep"]) / 3600.0, 2)

        port_id = matched["port_id"]
        if port_id not in ports_map:
            ports_map[port_id] = {
                "port_id": port_id,
                "port_name": matched["port_name"],
                "port_match_status": matched["port_match_status"],
                "wpi_port_number": matched["wpi_port_number"],
                "lat": matched["port_lat"],
                "lon": matched["port_lon"],
                "h3_res8": h3.latlng_to_cell(matched["port_lat"], matched["port_lon"], 8),
                "h3_res7": h3.latlng_to_cell(matched["port_lat"], matched["port_lon"], 7),
                "country": matched["country"],
                "unlocode": matched["unlocode"],
                "harbor_size": matched["harbor_size"],
                "shelter_afforded": matched["shelter_afforded"],
                "heavy_swell_restriction": matched["heavy_swell_restriction"],
                "tide_restriction": matched["tide_restriction"],
                "pilotage_compulsory": matched["pilotage_compulsory"],
                "tugs_assistance": matched["tugs_assistance"],
                "tugs_salvage": matched["tugs_salvage"],
                "radius_nm": matched["radius_nm"],
                "policy_version": policy_version,
            }

        port_calls.append(
            {
                "call_id": f"CALL_{vessel_id}_{stop_i:04d}",
                "vessel_id": vessel_id,
                "imo": stop_pings[0]["IMO"],
                "vessel_name": stop_pings[0]["Name"],
                "mmsi": stop_pings[0]["MMSI"],
                "port_id": port_id,
                "port_name": matched["port_name"],
                "port_match_status": matched["port_match_status"],
                "wpi_port_number": matched["wpi_port_number"],
                "match_dist_nm": matched["match_dist_nm"],
                "arrival_utc": arr_dt,
                "formed_utc": formed_dt,
                "departure_utc": dep_dt,
                "dwell_hrs": dwell_hrs,
                "lat": round(c_lat, 6),
                "lon": round(c_lon, 6),
                "h3_res8": c_h3_8,
                "h3_res7": c_h3_7,
                "ping_count": len(stop_pings),
                "status_observed": status_obs,
                "policy_version": policy_version,
                "source_batch_id": stop_pings[-1]["batch_id"],
            }
        )

    # Step 4: Stop-to-stop voyages
    voyage_spans: List[Tuple[int, int, float, bool, Optional[Dict[str, Any]], Optional[Dict[str, Any]]]] = []
    n_pings = len(enriched)
    if not idle_stops:
        voyage_spans.append((0, n_pings - 1, 0.0, False, None, None))
    else:
        if idle_stops[0]["start_idx"] > 0:
            pre = enriched[0 : idle_stops[0]["start_idx"]]
            if sum(1 for p in pre if p["SOG"] >= idle_speed_kts or p["calc_sog_kts"] >= idle_speed_kts) > 0:
                voyage_spans.append((0, idle_stops[0]["formed_idx"], 0.0, True, None, idle_stops[0]["port_info"]))
        for k in range(len(idle_stops) - 1):
            dep_stop = idle_stops[k]
            arr_stop = idle_stops[k + 1]
            prior_dwell_hrs = round((dep_stop["end_ep"] - dep_stop["start_ep"]) / 3600.0, 2)
            voyage_spans.append(
                (
                    dep_stop["end_idx"],
                    arr_stop["formed_idx"],
                    prior_dwell_hrs,
                    True,
                    dep_stop["port_info"],
                    arr_stop["port_info"],
                )
            )
        last_stop = idle_stops[-1]
        if last_stop["end_idx"] < n_pings - 1:
            post = enriched[last_stop["end_idx"] + 1 :]
            underway_post = sum(
                1 for p in post if p["SOG"] >= idle_speed_kts or p["calc_sog_kts"] >= idle_speed_kts
            )
            if underway_post >= 5:
                prior_dwell_hrs = round((last_stop["end_ep"] - last_stop["start_ep"]) / 3600.0, 2)
                voyage_spans.append((last_stop["end_idx"], n_pings - 1, prior_dwell_hrs, False, last_stop["port_info"], None))

    voyages: List[Dict[str, Any]] = []
    total_voyages = len(voyage_spans)
    for v_idx, (s_idx, e_idx, prior_dwell_hrs, ends_in_dwell, orig_info, dest_info) in enumerate(voyage_spans, start=1):
        v_pings = enriched[s_idx : e_idx + 1]
        if not v_pings:
            continue
        voy_code = f"VOY-{v_idx:02d}"
        global_voy_id = f"VOY_{vessel_id}_{v_idx:04d}"
        for p in v_pings:
            p["voyage_id"] = voy_code
            p["global_voyage_id"] = global_voy_id

        p0, p_end = v_pings[0], v_pings[-1]
        if orig_info is None:
            orig_info = port_matcher.match(p0["LAT"], p0["LON"], p0["h3_res7"])
        if dest_info is None:
            dest_info = port_matcher.match(p_end["LAT"], p_end["LON"], p_end["h3_res7"])

        for info in (orig_info, dest_info):
            pid = info["port_id"]
            if pid not in ports_map:
                ports_map[pid] = {
                    "port_id": pid,
                    "port_name": info["port_name"],
                    "port_match_status": info["port_match_status"],
                    "wpi_port_number": info["wpi_port_number"],
                    "lat": info["port_lat"],
                    "lon": info["port_lon"],
                    "h3_res8": h3.latlng_to_cell(info["port_lat"], info["port_lon"], 8),
                    "h3_res7": h3.latlng_to_cell(info["port_lat"], info["port_lon"], 7),
                    "country": info["country"],
                    "unlocode": info["unlocode"],
                    "harbor_size": info["harbor_size"],
                    "shelter_afforded": info["shelter_afforded"],
                    "heavy_swell_restriction": info["heavy_swell_restriction"],
                    "tide_restriction": info["tide_restriction"],
                    "pilotage_compulsory": info["pilotage_compulsory"],
                    "tugs_assistance": info["tugs_assistance"],
                    "tugs_salvage": info["tugs_salvage"],
                    "radius_nm": info["radius_nm"],
                    "policy_version": policy_version,
                }

        dist_nm = sum(p["delta_dist_nm"] for p in v_pings[1:]) if len(v_pings) > 1 else 0.0
        moving = [p["calc_sog_kts"] for p in v_pings if p["calc_sog_kts"] >= idle_speed_kts]
        if not moving:
            moving = [p["calc_sog_kts"] for p in v_pings if p["calc_sog_kts"] > 0.5]
        avg_spd = round(sum(moving) / max(1, len(moving)), 1) if moving else 0.0
        max_spd = round(max((p["calc_sog_kts"] for p in v_pings), default=0.0), 1)
        transit_hrs = round(max(0.0, (p_end["_epoch"] - p0["_epoch"]) / 3600.0), 2)

        if v_idx < total_voyages:
            status_badge = "ARCHIVED"
        elif ends_in_dwell and e_idx < n_pings - 1:
            status_badge = "DWELL"
        else:
            status_badge = "LIVE"

        voyages.append(
            {
                "voyage_id": voy_code,
                "global_voyage_id": global_voy_id,
                "vessel_id": vessel_id,
                "vessel_name": p0["Name"],
                "imo": p0["IMO"],
                "mmsi": p0["MMSI"],
                "vessel_type": int(p0["Type"]),
                "origin_port_id": orig_info["port_id"],
                "origin_port": orig_info["port_name"],
                "destination_port_id": dest_info["port_id"],
                "destination_port": dest_info["port_name"],
                "origin_h3_res8": p0["h3_res8"],
                "destination_h3_res8": p_end["h3_res8"],
                "departure_utc": p0["DateTime"],
                "arrival_utc": p_end["DateTime"],
                "departure_str": _fmt_utc_str(p0["_dt"]),
                "arrival_str": _fmt_utc_str(p_end["_dt"]),
                "distance_nm": round(dist_nm, 1),
                "average_speed_kts": avg_spd,
                "max_speed_kts": max_spd,
                "prior_dwell_time_hrs": round(prior_dwell_hrs, 2),
                "prior_dwell_formatted": format_duration_hrs(prior_dwell_hrs),
                "transit_duration_hrs": transit_hrs,
                "transit_duration_formatted": format_duration_hrs(transit_hrs),
                "ping_count": len(v_pings),
                "status_badge": status_badge,
                "policy_version": policy_version,
                "source_file": p_end["source_file"],
            }
        )

    # Strip internal keys from enriched rows
    for p in enriched:
        p.pop("_idx", None)
        p.pop("_epoch", None)
        p.pop("_dt", None)

    return enriched, port_calls, voyages, ports_map


def _to_utc_str_tuple(r: Dict[str, Any]) -> Tuple[datetime, str]:
    return (_to_utc_dt(r["DateTime"]), str(r.get("batch_id", "")))


def _insert_dicts_via_temp_table(
    conn: duckdb.DuckDBPyConnection,
    table_name: str,
    schema_sql: str,
    rows: List[Dict[str, Any]],
    columns: List[str],
) -> None:
    conn.execute(f"DROP TABLE IF EXISTS {table_name}")
    conn.execute(f"CREATE TEMP TABLE {table_name} ({schema_sql})")
    if not rows:
        return

    if len(rows) <= 200:
        placeholders = ", ".join(["?"] * len(columns))
        col_list = ", ".join(columns)
        data = [tuple(r.get(c) for c in columns) for r in rows]
        conn.executemany(f"INSERT INTO {table_name} ({col_list}) VALUES ({placeholders})", data)
        return

    # Vectorized bulk load via temp CSV + DuckDB C++ read_csv (avoids slow Python executemany)
    col_types = {}
    for part in schema_sql.split(","):
        tokens = part.strip().split()
        if len(tokens) >= 2:
            col_types[tokens[0]] = " ".join(tokens[1:])

    fd, tmp_csv = tempfile.mkstemp(prefix="silver_stage_", suffix=".csv")
    os.close(fd)
    try:
        with open(tmp_csv, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(columns)
            for r in rows:
                out_row = []
                for c in columns:
                    v = r.get(c)
                    if v is None:
                        out_row.append("")
                    elif isinstance(v, datetime):
                        out_row.append(v.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if v.tzinfo else v.strftime("%Y-%m-%dT%H:%M:%SZ"))
                    elif isinstance(v, bool):
                        out_row.append("true" if v else "false")
                    else:
                        out_row.append(v)
                writer.writerow(out_row)

        col_spec = ", ".join(f"{sql_quote(c)}: {sql_quote(col_types[c])}" for c in columns)
        conn.execute(
            f"""
            INSERT INTO {table_name}
            SELECT * FROM read_csv(
                {sql_quote(tmp_csv.replace(os.sep, '/'))},
                header=true,
                nullstr='',
                columns={{{col_spec}}}
            )
            """
        )
    finally:
        if os.path.exists(tmp_csv):
            os.remove(tmp_csv)


@incremental()
@transform(
    bronze_pings=Input("bronze/ais_pings"),
    bronze_wpi=Input("bronze/wpi_ports"),
    kinematics_out=Output("silver/kinematics"),
    late_corrections_out=Output("silver/late_corrections"),
    ports_out=Output("silver/ports"),
    port_calls_out=Output("silver/port_calls"),
    voyages_out=Output("silver/voyages"),
)
def silver_tracks_ports_and_voyages(
    ctx: TransformContext,
    bronze_pings: Input,
    bronze_wpi: Input,
    kinematics_out: Output,
    late_corrections_out: Output,
    ports_out: Output,
    port_calls_out: Output,
    voyages_out: Output,
) -> Dict[str, Any]:
    """
    Incrementally updates `silver_kinematics`, `silver_port_calls`, `silver_voyages`,
    and `silver_ports` only for `vessel_id`s present in newly added Bronze batches.
    Detects and logs out-of-order late pings into `silver_late_corrections`.
    """
    added_sql = bronze_pings.sql_read(mode="added")
    if added_sql is None:
        return {"updated": False, "affected_vessels": 0, "late_corrections": 0}

    conn = ctx.duckdb().conn
    policy_version = str(ctx.policy.get("policy_version", "v1"))
    idle_cfg = ctx.policy.get("idle", {})
    idle_speed_kts = float(idle_cfg.get("speed_kts_lt", 2.0))
    idle_min_dur_s = float(idle_cfg.get("min_duration_s", 1800))
    unresolved_res = int(ctx.policy.get("unresolved_port_h3_resolution", 7))

    # 1. Identify affected vessel_ids and their incoming timestamp bounds
    conn.execute(
        f"""
        CREATE OR REPLACE TEMP VIEW _added_vessel_bounds AS
        SELECT
            {VESSEL_ID_SQL} AS vessel_id,
            min(DateTime) AS min_new_dt,
            max(DateTime) AS max_new_dt,
            string_agg(DISTINCT batch_id, ',') AS batch_ids
        FROM {added_sql}
        GROUP BY vessel_id
        """
    )
    affected_rows = conn.execute(
        "SELECT vessel_id, min_new_dt, max_new_dt, batch_ids FROM _added_vessel_bounds"
    ).fetchall()
    if not affected_rows:
        return {"updated": False, "affected_vessels": 0, "late_corrections": 0}

    affected_ids = [r[0] for r in affected_rows]
    affected_in_sql = ", ".join(sql_quote(v) for v in affected_ids)

    # 2. Check existing high-water mark per affected vessel for late-arrival detection
    existing_kin_sql = Input("silver/kinematics").bind(ctx.lake_root).sql_read(mode="current")
    prev_max_by_vessel: Dict[str, datetime] = {}
    if existing_kin_sql:
        prev_rows = conn.execute(
            f"""
            SELECT vessel_id, max(DateTime)
            FROM {existing_kin_sql}
            WHERE vessel_id IN ({affected_in_sql})
            GROUP BY vessel_id
            """
        ).fetchall()
        for vid, prev_max in prev_rows:
            if prev_max is not None:
                prev_max_by_vessel[vid] = _to_utc_dt(prev_max)

    # 3. Load WPI ports and build geodesic matcher
    wpi_sql = bronze_wpi.sql_read(mode="current")
    wpi_rows: List[Dict[str, Any]] = []
    if wpi_sql:
        cur = conn.execute(f"SELECT * FROM {wpi_sql}")
        cols = [d[0] for d in cur.description]
        wpi_rows = [dict(zip(cols, row)) for row in cur.fetchall()]
    matcher = PortMatcher(wpi_rows, unresolved_h3_res=unresolved_res)

    # 4. Pull full Bronze ping history ONLY for affected vessel_ids
    all_bronze_sql = bronze_pings.sql_read(mode="current")
    p_cur = conn.execute(
        f"""
        SELECT
            {VESSEL_ID_SQL} AS vessel_id,
            DateTime, LAT, LON, SOG, COG, Heading,
            Name, IMO, MMSI, Type, Status, Draft,
            imo_checksum_valid, batch_id, source_file
        FROM {all_bronze_sql}
        WHERE {VESSEL_ID_SQL} IN ({affected_in_sql})
        ORDER BY vessel_id, DateTime
        """
    )
    p_cols = [d[0] for d in p_cur.description]
    pings_by_vessel: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in p_cur.fetchall():
        rec = dict(zip(p_cols, row))
        pings_by_vessel[rec["vessel_id"]].append(rec)

    new_kin_rows: List[Dict[str, Any]] = []
    new_call_rows: List[Dict[str, Any]] = []
    new_voyage_rows: List[Dict[str, Any]] = []
    new_ports_map: Dict[str, Dict[str, Any]] = {}
    late_rows: List[Dict[str, Any]] = []

    now_dt = _to_utc_dt(utc_now_iso())
    bounds_map = {r[0]: (r[1], r[2], r[3]) for r in affected_rows}

    for vid in affected_ids:
        v_pings = pings_by_vessel.get(vid, [])
        if not v_pings:
            continue
        kin, calls, voyages, pmap = _compute_vessel_silver(
            v_pings,
            vessel_id=vid,
            port_matcher=matcher,
            idle_speed_kts=idle_speed_kts,
            idle_min_dur_s=idle_min_dur_s,
            policy_version=policy_version,
        )
        new_kin_rows.extend(kin)
        new_call_rows.extend(calls)
        new_voyage_rows.extend(voyages)
        new_ports_map.update(pmap)

        min_new_raw, _, batch_ids_str = bounds_map[vid]
        min_new_dt = _to_utc_dt(min_new_raw)
        prev_max_dt = prev_max_by_vessel.get(vid)
        if prev_max_dt is not None and min_new_dt < prev_max_dt:
            late_rows.append(
                {
                    "vessel_id": vid,
                    "batch_id": batch_ids_str,
                    "affected_from_utc": min_new_dt,
                    "affected_to_utc": prev_max_dt,
                    "rows_recomputed": len(kin),
                    "logged_utc": now_dt,
                }
            )

    # 5. Stage & merge into Silver outputs (unaffected vessels preserved verbatim)
    kin_cols = [
        "vessel_id", "DateTime", "LAT", "LON", "SOG", "COG", "Heading",
        "Name", "IMO", "MMSI", "Type", "Status", "Draft", "imo_checksum_valid",
        "batch_id", "source_file", "calc_sog_kts", "calc_sog_mps", "calc_cog_deg",
        "calc_accel_kts_min", "calc_rot_deg_min", "delta_dist_nm", "delta_time_s",
        "motion_state", "is_idle", "idle_cell_duration_s", "h3_res8", "h3_res7",
        "voyage_id", "global_voyage_id",
    ]
    kin_schema = (
        "vessel_id VARCHAR, DateTime TIMESTAMP, LAT DOUBLE, LON DOUBLE, SOG DOUBLE, COG DOUBLE, "
        "Heading DOUBLE, Name VARCHAR, IMO VARCHAR, MMSI VARCHAR, Type INTEGER, Status INTEGER, "
        "Draft DOUBLE, imo_checksum_valid BOOLEAN, batch_id VARCHAR, source_file VARCHAR, "
        "calc_sog_kts DOUBLE, calc_sog_mps DOUBLE, calc_cog_deg DOUBLE, calc_accel_kts_min DOUBLE, "
        "calc_rot_deg_min DOUBLE, delta_dist_nm DOUBLE, delta_time_s DOUBLE, motion_state VARCHAR, "
        "is_idle BOOLEAN, idle_cell_duration_s DOUBLE, h3_res8 VARCHAR, h3_res7 VARCHAR, "
        "voyage_id VARCHAR, global_voyage_id VARCHAR"
    )
    _insert_dicts_via_temp_table(conn, "_tmp_new_kin", kin_schema, new_kin_rows, kin_cols)
    if existing_kin_sql:
        kin_query = f"""
            SELECT * FROM {existing_kin_sql} WHERE vessel_id NOT IN ({affected_in_sql})
            UNION ALL
            SELECT * FROM _tmp_new_kin
        """
    else:
        kin_query = "SELECT * FROM _tmp_new_kin"
    kinematics_out.write_table(conn, kin_query, mode="snapshot", policy_version=policy_version)

    # Port calls
    call_cols = [
        "call_id", "vessel_id", "imo", "vessel_name", "mmsi", "port_id", "port_name",
        "port_match_status", "wpi_port_number", "match_dist_nm", "arrival_utc",
        "formed_utc", "departure_utc", "dwell_hrs", "lat", "lon", "h3_res8", "h3_res7",
        "ping_count", "status_observed", "policy_version", "source_batch_id",
    ]
    call_schema = (
        "call_id VARCHAR, vessel_id VARCHAR, imo VARCHAR, vessel_name VARCHAR, mmsi VARCHAR, "
        "port_id VARCHAR, port_name VARCHAR, port_match_status VARCHAR, wpi_port_number VARCHAR, "
        "match_dist_nm DOUBLE, arrival_utc TIMESTAMP, formed_utc TIMESTAMP, departure_utc TIMESTAMP, "
        "dwell_hrs DOUBLE, lat DOUBLE, lon DOUBLE, h3_res8 VARCHAR, h3_res7 VARCHAR, "
        "ping_count INTEGER, status_observed INTEGER, policy_version VARCHAR, source_batch_id VARCHAR"
    )
    _insert_dicts_via_temp_table(conn, "_tmp_new_calls", call_schema, new_call_rows, call_cols)
    existing_calls_sql = Input("silver/port_calls").bind(ctx.lake_root).sql_read(mode="current")
    if existing_calls_sql:
        calls_query = f"""
            SELECT * FROM {existing_calls_sql} WHERE vessel_id NOT IN ({affected_in_sql})
            UNION ALL
            SELECT * FROM _tmp_new_calls
        """
    else:
        calls_query = "SELECT * FROM _tmp_new_calls"
    port_calls_out.write_table(conn, calls_query, mode="snapshot", policy_version=policy_version)

    # Voyages
    voy_cols = [
        "voyage_id", "global_voyage_id", "vessel_id", "vessel_name", "imo", "mmsi", "vessel_type",
        "origin_port_id", "origin_port", "destination_port_id", "destination_port",
        "origin_h3_res8", "destination_h3_res8", "departure_utc", "arrival_utc",
        "departure_str", "arrival_str", "distance_nm", "average_speed_kts", "max_speed_kts",
        "prior_dwell_time_hrs", "prior_dwell_formatted", "transit_duration_hrs",
        "transit_duration_formatted", "ping_count", "status_badge", "policy_version", "source_file",
    ]
    voy_schema = (
        "voyage_id VARCHAR, global_voyage_id VARCHAR, vessel_id VARCHAR, vessel_name VARCHAR, "
        "imo VARCHAR, mmsi VARCHAR, vessel_type INTEGER, origin_port_id VARCHAR, origin_port VARCHAR, "
        "destination_port_id VARCHAR, destination_port VARCHAR, origin_h3_res8 VARCHAR, "
        "destination_h3_res8 VARCHAR, departure_utc TIMESTAMP, arrival_utc TIMESTAMP, "
        "departure_str VARCHAR, arrival_str VARCHAR, distance_nm DOUBLE, average_speed_kts DOUBLE, "
        "max_speed_kts DOUBLE, prior_dwell_time_hrs DOUBLE, prior_dwell_formatted VARCHAR, "
        "transit_duration_hrs DOUBLE, transit_duration_formatted VARCHAR, ping_count INTEGER, "
        "status_badge VARCHAR, policy_version VARCHAR, source_file VARCHAR"
    )
    _insert_dicts_via_temp_table(conn, "_tmp_new_voy", voy_schema, new_voyage_rows, voy_cols)
    existing_voy_sql = Input("silver/voyages").bind(ctx.lake_root).sql_read(mode="current")
    if existing_voy_sql:
        voy_query = f"""
            SELECT * FROM {existing_voy_sql} WHERE vessel_id NOT IN ({affected_in_sql})
            UNION ALL
            SELECT * FROM _tmp_new_voy
        """
    else:
        voy_query = "SELECT * FROM _tmp_new_voy"
    voyages_out.write_table(conn, voy_query, mode="snapshot", policy_version=policy_version)

    # Ports registry (upsert referenced WPI + UNRESOLVED_<h3_res7> ports)
    port_cols = [
        "port_id", "port_name", "port_match_status", "wpi_port_number", "lat", "lon",
        "h3_res8", "h3_res7", "country", "unlocode", "harbor_size", "shelter_afforded",
        "heavy_swell_restriction", "tide_restriction", "pilotage_compulsory",
        "tugs_assistance", "tugs_salvage", "radius_nm", "policy_version",
    ]
    port_schema = (
        "port_id VARCHAR, port_name VARCHAR, port_match_status VARCHAR, wpi_port_number VARCHAR, "
        "lat DOUBLE, lon DOUBLE, h3_res8 VARCHAR, h3_res7 VARCHAR, country VARCHAR, "
        "unlocode VARCHAR, harbor_size VARCHAR, shelter_afforded VARCHAR, "
        "heavy_swell_restriction VARCHAR, tide_restriction VARCHAR, pilotage_compulsory VARCHAR, "
        "tugs_assistance VARCHAR, tugs_salvage VARCHAR, radius_nm DOUBLE, policy_version VARCHAR"
    )
    _insert_dicts_via_temp_table(conn, "_tmp_new_ports", port_schema, list(new_ports_map.values()), port_cols)
    existing_ports_sql = Input("silver/ports").bind(ctx.lake_root).sql_read(mode="current")
    if existing_ports_sql:
        ports_query = f"""
            SELECT * FROM (
                SELECT * FROM _tmp_new_ports
                UNION ALL
                SELECT * FROM {existing_ports_sql}
            )
            QUALIFY row_number() OVER (PARTITION BY port_id ORDER BY policy_version DESC) = 1
        """
    else:
        ports_query = "SELECT * FROM _tmp_new_ports"
    ports_out.write_table(conn, ports_query, mode="snapshot", policy_version=policy_version)

    # Late arrival audit log (APPEND-only)
    if late_rows:
        late_cols = [
            "vessel_id", "batch_id", "affected_from_utc",
            "affected_to_utc", "rows_recomputed", "logged_utc",
        ]
        late_schema = (
            "vessel_id VARCHAR, batch_id VARCHAR, affected_from_utc TIMESTAMP, "
            "affected_to_utc TIMESTAMP, rows_recomputed INTEGER, logged_utc TIMESTAMP"
        )
        _insert_dicts_via_temp_table(conn, "_tmp_late_rows", late_schema, late_rows, late_cols)
        late_corrections_out.write_table(
            conn,
            "SELECT * FROM _tmp_late_rows",
            mode="append",
            policy_version=policy_version,
        )

    return {
        "updated": True,
        "affected_vessels": len(affected_ids),
        "kinematics_rows": len(new_kin_rows),
        "port_calls": len(new_call_rows),
        "voyages": len(new_voyage_rows),
        "late_corrections": len(late_rows),
    }
