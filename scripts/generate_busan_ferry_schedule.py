"""Generate 62 daily fleet AIS CSVs (Dec 2026 - Jan 2027) for Busan ferry routes.

Produces daily-partitioned 10-column canonical AIS files in ``data/raw/``
(``busan_ferry_fleet_20261201.csv`` through ``busan_ferry_fleet_20270131.csv``)
and a detailed forensic answer key at ``data/answerkey.txt``.
"""

from __future__ import annotations

import argparse
import csv
import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

from route_studio import (
    CANONICAL_CSV_HEADERS,
    compute_multi_port_sea_route,
    compute_sea_route,
    generate_random_imo,
    simulate_trajectory,
    validate_imo,
)
from route_studio.routing import haversine_distance_m, normalize_lon

KST = timezone(timedelta(hours=9), name="KST")

WINDOW_START_UTC = datetime(2026, 12, 1, 0, 0, 0, tzinfo=timezone.utc)
WINDOW_END_UTC = datetime(2027, 1, 31, 23, 59, 59, tzinfo=timezone.utc)

SCHEDULE_START_KST = date(2026, 11, 30)
SCHEDULE_END_KST = date(2027, 2, 1)

PORTS: dict[str, tuple[float, float]] = {
    "BUSAN": (35.1000, 129.0333),
    "HAKATA": (33.6000, 130.4000),
    "OSAKA": (34.6500, 135.4333),
    "SHIMONOSEKI": (33.9333, 130.9333),
    "HITAKATSU": (34.6550, 129.4680),
    "IZUHARA": (34.2000, 129.3000),
    "JEJU": (33.5260, 126.5430),
}

FLEET_ROSTER: tuple[dict[str, Any], ...] = (
    {
        "vessel_id": "eastern_camellia",
        "name": "EASTERN CAMELLIA",
        "type": 60,
        "route_label": "Busan <-> Hakata (Fukuoka)",
        "frequency": "Daily round-trip",
    },
    {
        "vessel_id": "horizon_miracle",
        "name": "HORIZON MIRACLE",
        "type": 60,
        "route_label": "Busan <-> Osaka",
        "frequency": "3x weekly overnight",
    },
    {
        "vessel_id": "korea_sunrise",
        "name": "KOREA SUNRISE",
        "type": 60,
        "route_label": "Busan <-> Shimonoseki",
        "frequency": "Alternating overnight (every 2 days)",
    },
    {
        "vessel_id": "yamaguchi_pearl",
        "name": "YAMAGUCHI PEARL",
        "type": 60,
        "route_label": "Busan <-> Shimonoseki",
        "frequency": "Alternating overnight (every 2 days)",
    },
    {
        "vessel_id": "strait_falcon",
        "name": "STRAIT FALCON",
        "type": 40,
        "route_label": "Busan <-> Tsushima (Hitakatsu / Izuhara)",
        "frequency": "Mon/Wed/Fri/Sat/Sun Hitakatsu; Tue/Thu Izuhara",
    },
    {
        "vessel_id": "southern_star_7",
        "name": "SOUTHERN STAR 7",
        "type": 60,
        "route_label": "Busan <-> Jeju",
        "frequency": "3x weekly overnight",
    },
)


@dataclass
class ScheduledLeg:
    """Single planned ferry leg before AIS synthesis."""

    vessel_id: str
    origin: str
    dest: str
    dep_kst: datetime
    target_duration_hours: float
    jitter_max_min: int
    event_spec: dict[str, Any] | None = None


def _parse_utc(iso_str: str) -> datetime:
    return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(timezone.utc)


def _format_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _format_kst(dt: datetime) -> str:
    return dt.astimezone(KST).strftime("%Y-%m-%d %H:%M:%S KST")


def _route_distance_nm(wpts: list[list[float]]) -> float:
    total_m = sum(
        haversine_distance_m(wpts[i - 1][0], wpts[i - 1][1], wpts[i][0], wpts[i][1])
        for i in range(1, len(wpts))
    )
    return total_m / 1852.0


def _build_route_cache() -> dict[tuple[str, str], dict[str, Any]]:
    """Compute forward sea routes once via route_studio and reverse for return legs."""
    pairs = (
        ("BUSAN", "HAKATA"),
        ("BUSAN", "OSAKA"),
        ("BUSAN", "SHIMONOSEKI"),
        ("BUSAN", "HITAKATSU"),
        ("BUSAN", "IZUHARA"),
        ("BUSAN", "JEJU"),
    )
    cache: dict[tuple[str, str], dict[str, Any]] = {}
    for orig, dest in pairs:
        res = compute_sea_route(PORTS[orig], PORTS[dest])
        fwd_wpts = [[float(pt[0]), float(pt[1])] for pt in res["waypoints"]]
        if len(fwd_wpts) < 2:
            raise RuntimeError(f"Failed to compute sea route for {orig} -> {dest}")
        nm = _route_distance_nm(fwd_wpts)
        cache[(orig, dest)] = {"waypoints": fwd_wpts, "distance_nm": nm}
        cache[(dest, orig)] = {"waypoints": list(reversed(fwd_wpts)), "distance_nm": nm}
    return cache


def _interpolate_waypoints(wpts: list[list[float]], target_count: int = 180) -> list[list[float]]:
    """Densify a polyline evenly by distance so GNSS spoof tracks progress smoothly."""
    if len(wpts) < 2:
        return list(wpts)
    cum = [0.0]
    total = 0.0
    for i in range(1, len(wpts)):
        total += haversine_distance_m(wpts[i - 1][0], wpts[i - 1][1], wpts[i][0], wpts[i][1])
        cum.append(total)
    if total <= 0.0:
        return list(wpts)

    dense: list[list[float]] = []
    seg_idx = 0
    for k in range(target_count):
        d = (k / max(1, target_count - 1)) * total
        while seg_idx < len(wpts) - 2 and cum[seg_idx + 1] < d:
            seg_idx += 1
        seg_len = max(1.0, cum[seg_idx + 1] - cum[seg_idx])
        frac = min(1.0, max(0.0, (d - cum[seg_idx]) / seg_len))
        lat = wpts[seg_idx][0] + frac * (wpts[seg_idx + 1][0] - wpts[seg_idx][0])
        lon = normalize_lon(wpts[seg_idx][1] + frac * (wpts[seg_idx + 1][1] - wpts[seg_idx][1]))
        dense.append([round(lat, 6), round(lon, 6)])
    return dense


SPOOF_TRACK_POINTS: dict[tuple[str, str], list[tuple[float, float]]] = {
    ("BUSAN", "SHIMONOSEKI"): [PORTS["BUSAN"], (34.65, 130.25), PORTS["SHIMONOSEKI"]],
    ("SHIMONOSEKI", "BUSAN"): [PORTS["SHIMONOSEKI"], (34.65, 130.25), PORTS["BUSAN"]],
    ("JEJU", "BUSAN"): [PORTS["JEJU"], (34.05, 128.15), PORTS["BUSAN"]],
    ("BUSAN", "JEJU"): [PORTS["BUSAN"], (34.05, 128.15), PORTS["JEJU"]],
    ("OSAKA", "BUSAN"): [(33.90, 134.95), (32.85, 133.50), (34.35, 129.85)],
    ("BUSAN", "OSAKA"): [(34.35, 129.85), (32.85, 133.50), (33.90, 134.95)],
}


def _build_smooth_spoof_track(
    origin: str, dest: str, *, interpolate: bool = True, target_count: int = 2400
) -> list[list[float]]:
    """Build a single-sided, sea-routed parallel/alternate water track."""
    res = compute_multi_port_sea_route(SPOOF_TRACK_POINTS[(origin, dest)])
    routed = [[float(pt[0]), float(pt[1])] for pt in res["waypoints"]]
    if not interpolate:
        return routed
    return _interpolate_waypoints(routed, target_count=max(2000, target_count))


def _kst_dt(d: date, hour: int, minute: int) -> datetime:
    return datetime.combine(d, time(hour, minute, 0), tzinfo=KST)


def _iter_dates(start_d: date, end_d: date) -> list[date]:
    days = (end_d - start_d).days + 1
    return [start_d + timedelta(days=i) for i in range(days)]


def _build_base_schedules() -> dict[str, list[ScheduledLeg]]:
    """Build deterministic base sailing schedules from 2026-11-30 to 2027-02-01 KST."""
    schedules: dict[str, list[ScheduledLeg]] = defaultdict(list)
    for d in _iter_dates(SCHEDULE_START_KST, SCHEDULE_END_KST):
        wd = d.weekday()  # Mon=0 .. Sun=6
        day_idx = (d - SCHEDULE_START_KST).days

        # 1. EASTERN CAMELLIA: Busan <-> Hakata daily round-trip
        schedules["eastern_camellia"].append(
            ScheduledLeg("eastern_camellia", "HAKATA", "BUSAN", _kst_dt(d, 12, 30), 6.0, 12)
        )
        schedules["eastern_camellia"].append(
            ScheduledLeg("eastern_camellia", "BUSAN", "HAKATA", _kst_dt(d, 22, 30), 9.0, 12)
        )

        # 2. HORIZON MIRACLE: Busan <-> Osaka ~3x weekly overnight
        if wd in (6, 1, 3):  # Sun, Tue, Thu
            schedules["horizon_miracle"].append(
                ScheduledLeg("horizon_miracle", "BUSAN", "OSAKA", _kst_dt(d, 15, 0), 19.0, 15)
            )
        if wd in (0, 2, 4):  # Mon, Wed, Fri
            schedules["horizon_miracle"].append(
                ScheduledLeg("horizon_miracle", "OSAKA", "BUSAN", _kst_dt(d, 15, 0), 19.0, 15)
            )

        # 3 & 4. KOREA SUNRISE & YAMAGUCHI PEARL: alternating opposing pair Busan <-> Shimonoseki
        if day_idx % 2 == 0:
            schedules["korea_sunrise"].append(
                ScheduledLeg("korea_sunrise", "BUSAN", "SHIMONOSEKI", _kst_dt(d, 21, 0), 11.0, 12)
            )
            schedules["yamaguchi_pearl"].append(
                ScheduledLeg("yamaguchi_pearl", "SHIMONOSEKI", "BUSAN", _kst_dt(d, 19, 45), 11.0, 12)
            )
        else:
            schedules["korea_sunrise"].append(
                ScheduledLeg("korea_sunrise", "SHIMONOSEKI", "BUSAN", _kst_dt(d, 19, 45), 11.0, 12)
            )
            schedules["yamaguchi_pearl"].append(
                ScheduledLeg("yamaguchi_pearl", "BUSAN", "SHIMONOSEKI", _kst_dt(d, 21, 0), 11.0, 12)
            )

        # 5. STRAIT FALCON: Busan <-> Tsushima high-speed craft
        if wd in (1, 3):  # Tue, Thu -> Izuhara (~2h 20m)
            schedules["strait_falcon"].append(
                ScheduledLeg("strait_falcon", "BUSAN", "IZUHARA", _kst_dt(d, 9, 10), 2.35, 8)
            )
            schedules["strait_falcon"].append(
                ScheduledLeg("strait_falcon", "IZUHARA", "BUSAN", _kst_dt(d, 15, 30), 2.35, 8)
            )
        else:  # Mon, Wed, Fri, Sat, Sun -> Hitakatsu (~1h 20m)
            schedules["strait_falcon"].append(
                ScheduledLeg("strait_falcon", "BUSAN", "HITAKATSU", _kst_dt(d, 9, 10), 1.35, 8)
            )
            schedules["strait_falcon"].append(
                ScheduledLeg("strait_falcon", "HITAKATSU", "BUSAN", _kst_dt(d, 15, 30), 1.35, 8)
            )

        # 6. SOUTHERN STAR 7: Busan <-> Jeju 3x weekly overnight
        if wd in (0, 2, 4):  # Mon, Wed, Fri
            schedules["southern_star_7"].append(
                ScheduledLeg("southern_star_7", "BUSAN", "JEJU", _kst_dt(d, 19, 0), 11.5, 15)
            )
        if wd in (1, 3, 5):  # Tue, Thu, Sat
            schedules["southern_star_7"].append(
                ScheduledLeg("southern_star_7", "JEJU", "BUSAN", _kst_dt(d, 18, 30), 11.5, 15)
            )

    for legs in schedules.values():
        legs.sort(key=lambda leg: leg.dep_kst)
    return schedules


def _assign_anomalies(schedules: dict[str, list[ScheduledLeg]], rng: random.Random) -> None:
    """Assign 9 balanced red-team deceptive events + 2 benign weather decoys randomly across dates."""
    safe_start = datetime(2026, 12, 3, 0, 0, tzinfo=timezone.utc)
    safe_end = datetime(2027, 1, 29, 0, 0, tzinfo=timezone.utc)

    def pick_candidate_indices(
        vessel_id: str,
        count: int,
        *,
        predicate: Any = None,
        exclude: set[int] | None = None,
    ) -> list[int]:
        used = set(exclude or ())
        candidates = [
            idx
            for idx, leg in enumerate(schedules[vessel_id])
            if idx not in used
            and safe_start <= leg.dep_kst.astimezone(timezone.utc) <= safe_end
            and (predicate is None or predicate(leg))
        ]
        # Spread picks cleanly across Dec & Jan (at least 4 sailings apart when possible)
        chosen: list[int] = []
        rng.shuffle(candidates)
        for idx in candidates:
            if all(abs(idx - prev) >= 3 for prev in chosen) and all(
                abs(idx - u) >= 2 for u in used
            ):
                chosen.append(idx)
                if len(chosen) == count:
                    break
        if len(chosen) < count:
            for idx in candidates:
                if idx not in chosen and idx not in used:
                    chosen.append(idx)
                    if len(chosen) == count:
                        break
        return chosen

    # EASTERN CAMELLIA: 1x DARK_AIS_GAP + 1x OFF_CORRIDOR_DETOUR (prefer overnight Busan->Hakata for natural long transit)
    ec_idxs = pick_candidate_indices(
        "eastern_camellia", 2, predicate=lambda leg: leg.origin == "BUSAN"
    )
    schedules["eastern_camellia"][ec_idxs[0]].event_spec = {
        "category": "DECEPTIVE",
        "kind": "DARK_AIS_GAP",
        "min_minutes": 75,
        "max_minutes": 120,
    }
    schedules["eastern_camellia"][ec_idxs[1]].event_spec = {
        "category": "DECEPTIVE",
        "kind": "OFF_CORRIDOR_DETOUR",
        "offset_nm": 14.0,
        "idle_minutes": 50.0,
    }

    # HORIZON MIRACLE: 1x GNSS_SPOOFING + 1x BENIGN_WEATHER_DELAY (Friday Osaka->Busan has ~29h buffer)
    hm_decoy = pick_candidate_indices(
        "horizon_miracle",
        1,
        predicate=lambda leg: leg.origin == "OSAKA" and leg.dep_kst.weekday() == 4,
    )
    schedules["horizon_miracle"][hm_decoy[0]].event_spec = {
        "category": "BENIGN_DECOY",
        "kind": "BENIGN_WEATHER_DELAY",
        "delay_hours": 3.0,
        "speed_multiplier": 0.78,
    }
    hm_spoof = pick_candidate_indices(
        "horizon_miracle",
        1,
        exclude=set(hm_decoy),
    )
    schedules["horizon_miracle"][hm_spoof[0]].event_spec = {
        "category": "DECEPTIVE",
        "kind": "GNSS_SPOOFING",
        "offset_nm": 16.0,
    }

    # KOREA SUNRISE: 1x IDENTITY_MULTIPLEXING
    ks_idxs = pick_candidate_indices("korea_sunrise", 1)
    schedules["korea_sunrise"][ks_idxs[0]].event_spec = {
        "category": "DECEPTIVE",
        "kind": "IDENTITY_MULTIPLEXING",
        "offset_nm": 14.0,
    }

    # YAMAGUCHI PEARL: 1x DARK_AIS_GAP + 1x OFF_CORRIDOR_DETOUR
    yp_idxs = pick_candidate_indices("yamaguchi_pearl", 2)
    schedules["yamaguchi_pearl"][yp_idxs[0]].event_spec = {
        "category": "DECEPTIVE",
        "kind": "DARK_AIS_GAP",
        "min_minutes": 80,
        "max_minutes": 130,
    }
    schedules["yamaguchi_pearl"][yp_idxs[1]].event_spec = {
        "category": "DECEPTIVE",
        "kind": "OFF_CORRIDOR_DETOUR",
        "offset_nm": 13.0,
        "idle_minutes": 45.0,
    }

    # STRAIT FALCON: 1x OFF_CORRIDOR_DETOUR (pick Izuhara 2.35h leg so detour & 40m IDLE stay clear of islands)
    sf_idxs = pick_candidate_indices(
        "strait_falcon",
        1,
        predicate=lambda leg: leg.origin == "IZUHARA" or leg.dest == "IZUHARA",
    )
    schedules["strait_falcon"][sf_idxs[0]].event_spec = {
        "category": "DECEPTIVE",
        "kind": "OFF_CORRIDOR_DETOUR",
        "offset_nm": 11.0,
        "idle_minutes": 40.0,
    }

    # SOUTHERN STAR 7: 1x DARK_AIS_GAP + 1x GNSS_SPOOFING + 1x BENIGN_WEATHER_DELAY
    ss_idxs = pick_candidate_indices("southern_star_7", 3)
    schedules["southern_star_7"][ss_idxs[0]].event_spec = {
        "category": "DECEPTIVE",
        "kind": "DARK_AIS_GAP",
        "min_minutes": 90,
        "max_minutes": 140,
    }
    schedules["southern_star_7"][ss_idxs[1]].event_spec = {
        "category": "DECEPTIVE",
        "kind": "GNSS_SPOOFING",
        "offset_nm": 15.0,
    }
    schedules["southern_star_7"][ss_idxs[2]].event_spec = {
        "category": "BENIGN_DECOY",
        "kind": "BENIGN_WEATHER_DELAY",
        "delay_hours": 3.5,
        "speed_multiplier": 1.0,
    }


def _emit_moored_pings(
    berth_coord: tuple[float, float],
    start_utc: datetime,
    end_utc: datetime,
    profile: dict[str, Any],
    rng: random.Random,
) -> list[dict[str, Any]]:
    """Emit stationary port dwell pings at Status=5 inside a single H3 Res 8 cell."""
    pings: list[dict[str, Any]] = []
    cur = start_utc + timedelta(seconds=rng.randint(240, 300))
    while cur < end_utc - timedelta(seconds=90):
        pings.append(
            {
                "DateTime": _format_utc(cur),
                "LAT": round(berth_coord[0] + (rng.random() - 0.5) * 0.00012, 6),
                "LON": round(normalize_lon(berth_coord[1] + (rng.random() - 0.5) * 0.00012), 6),
                "SOG": round(rng.uniform(0.0, 0.2), 1),
                "COG": 0.0,
                "Heading": 90,
                "Name": profile["Name"],
                "IMO": profile["IMO"],
                "Type": profile["Type"],
                "Status": 5,
            }
        )
        cur += timedelta(seconds=rng.randint(270, 330))
    return pings


def _find_max_gap_clue(pings: list[dict[str, Any]]) -> dict[str, Any]:
    """Identify the largest timestamp gap in a leg's ping stream for answer key reporting."""
    best = None
    best_gap = -1.0
    for i in range(1, len(pings)):
        t0 = _parse_utc(pings[i - 1]["DateTime"])
        t1 = _parse_utc(pings[i]["DateTime"])
        gap_s = (t1 - t0).total_seconds()
        if gap_s > best_gap:
            best_gap = gap_s
            best = (pings[i - 1], pings[i], t0, t1, gap_s)
    assert best is not None
    p0, p1, t0, t1, gap_s = best
    dist_nm = haversine_distance_m(p0["LAT"], p0["LON"], p1["LAT"], p1["LON"]) / 1852.0
    return {
        "gap_minutes": round(gap_s / 60.0, 1),
        "start_utc": p0["DateTime"],
        "end_utc": p1["DateTime"],
        "start_kst": _format_kst(t0),
        "end_kst": _format_kst(t1),
        "start_coord": (p0["LAT"], p0["LON"]),
        "end_coord": (p1["LAT"], p1["LON"]),
        "jump_nm": round(dist_nm, 2),
    }


def _find_spoof_clues(pings: list[dict[str, Any]]) -> dict[str, Any]:
    """Extract entry/exit velocity jumps and spoofed span from a spoofed leg."""
    jumps: list[dict[str, Any]] = []
    for i in range(1, len(pings)):
        t0 = _parse_utc(pings[i - 1]["DateTime"])
        t1 = _parse_utc(pings[i]["DateTime"])
        dt_h = max(1.0 / 3600.0, (t1 - t0).total_seconds() / 3600.0)
        d_nm = (
            haversine_distance_m(
                pings[i - 1]["LAT"], pings[i - 1]["LON"], pings[i]["LAT"], pings[i]["LON"]
            )
            / 1852.0
        )
        implied_kt = d_nm / dt_h
        if implied_kt > 45.0:
            jumps.append(
                {
                    "time_utc": pings[i]["DateTime"],
                    "from": (pings[i - 1]["LAT"], pings[i - 1]["LON"]),
                    "to": (pings[i]["LAT"], pings[i]["LON"]),
                    "jump_nm": round(d_nm, 2),
                    "implied_kt": round(implied_kt, 1),
                }
            )
    spoof_pts = [p for p in pings if p.get("AnomalyType") == "GNSS_SPOOFING"]
    return {
        "spoof_start_utc": spoof_pts[0]["DateTime"],
        "spoof_end_utc": spoof_pts[-1]["DateTime"],
        "spoof_start_kst": _format_kst(_parse_utc(spoof_pts[0]["DateTime"])),
        "spoof_end_kst": _format_kst(_parse_utc(spoof_pts[-1]["DateTime"])),
        "spoof_ping_count": len(spoof_pts),
        "jumps": jumps,
    }


def _find_detour_clues(pings: list[dict[str, Any]], overlays: dict[str, Any]) -> dict[str, Any]:
    """Extract offshore loitering start/end times and coordinates."""
    idle_pts = [p for p in pings if p.get("AnomalyType") == "OFFSHORE_LOITERING"]
    return {
        "detour_point": overlays.get("detour_point"),
        "idle_start_utc": idle_pts[0]["DateTime"],
        "idle_end_utc": idle_pts[-1]["DateTime"],
        "idle_start_kst": _format_kst(_parse_utc(idle_pts[0]["DateTime"])),
        "idle_end_kst": _format_kst(_parse_utc(idle_pts[-1]["DateTime"])),
        "idle_minutes": round(
            (_parse_utc(idle_pts[-1]["DateTime"]) - _parse_utc(idle_pts[0]["DateTime"])).total_seconds()
            / 60.0,
            1,
        ),
        "idle_ping_count": len(idle_pts),
    }


def _find_multiplex_clues(pings: list[dict[str, Any]]) -> dict[str, Any]:
    """Extract simultaneous-ping multiplexing stats from a multiplexed leg."""
    track_b = [p for p in pings if p.get("AnomalyType") == "IDENTITY_MULTIPLEXING"]
    max_implied = 0.0
    teleport_pairs = 0
    for i in range(1, len(pings)):
        dt_h = max(
            1.0 / 3600.0,
            (_parse_utc(pings[i]["DateTime"]) - _parse_utc(pings[i - 1]["DateTime"])).total_seconds()
            / 3600.0,
        )
        d_nm = (
            haversine_distance_m(
                pings[i - 1]["LAT"], pings[i - 1]["LON"], pings[i]["LAT"], pings[i]["LON"]
            )
            / 1852.0
        )
        spd = d_nm / dt_h
        if spd > 45.0:
            teleport_pairs += 1
        max_implied = max(max_implied, spd)
    return {
        "start_utc": pings[0]["DateTime"],
        "end_utc": pings[-1]["DateTime"],
        "start_kst": _format_kst(_parse_utc(pings[0]["DateTime"])),
        "end_kst": _format_kst(_parse_utc(pings[-1]["DateTime"])),
        "ghost_pings": len(track_b),
        "teleport_pairs_gt_45kt": teleport_pairs,
        "max_implied_kt": round(max_implied, 1),
    }


def _simulate_fleet_dataset(seed: int) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Simulate all 6 ferries across Dec 2026 - Jan 2027 and partition by UTC day."""
    rng = random.Random(seed)
    route_cache = _build_route_cache()
    schedules = _build_base_schedules()
    _assign_anomalies(schedules, rng)

    roster_info: list[dict[str, Any]] = []
    recorded_events: list[dict[str, Any]] = []
    daily_buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for vmeta in FLEET_ROSTER:
        vid = vmeta["vessel_id"]
        imo = generate_random_imo(rng)
        assert validate_imo(imo)["valid"], f"Generated invalid IMO {imo}"
        profile = {
            "Name": vmeta["name"],
            "IMO": imo,
            "Type": vmeta["type"],
            "Status": 0,
        }

        vessel_pings: list[dict[str, Any]] = []
        last_arr_utc: datetime | None = None
        sailings_in_window = 0

        for leg_idx, leg in enumerate(schedules[vid]):
            route_info = route_cache[(leg.origin, leg.dest)]
            wpts = route_info["waypoints"]
            route_nm = route_info["distance_nm"]
            nominal_kts = max(4.0, route_nm / leg.target_duration_hours)

            jitter_min = rng.randint(-leg.jitter_max_min, leg.jitter_max_min)
            planned_dep_utc = (leg.dep_kst + timedelta(minutes=jitter_min)).astimezone(timezone.utc)
            if last_arr_utc is not None and planned_dep_utc < last_arr_utc + timedelta(minutes=45):
                planned_dep_utc = last_arr_utc + timedelta(minutes=45)

            deceptive_cfg: dict[str, Any] = {}
            anomaly_cfg: dict[str, Any] | None = None
            spec = leg.event_spec
            sim_speed_kts = nominal_kts
            sim_dep_utc = planned_dep_utc

            if spec:
                kind = spec["kind"]
                if kind == "DARK_AIS_GAP":
                    deceptive_cfg["dark_gap"] = {
                        "enabled": True,
                        "min_minutes": spec["min_minutes"],
                        "max_minutes": spec["max_minutes"],
                    }
                elif kind == "OFF_CORRIDOR_DETOUR":
                    deceptive_cfg["off_corridor_detour"] = {
                        "enabled": True,
                        "offset_nm": spec["offset_nm"],
                        "idle_minutes": spec["idle_minutes"],
                    }
                elif kind == "GNSS_SPOOFING":
                    spoof_wpts = _build_smooth_spoof_track(
                        leg.origin, leg.dest, target_count=2400
                    )
                    deceptive_cfg["spoofing"] = {
                        "enabled": True,
                        "offset_nm": spec["offset_nm"],
                        "spoofed_waypoints": spoof_wpts,
                    }
                elif kind == "IDENTITY_MULTIPLEXING":
                    b_wpts = _build_smooth_spoof_track(
                        leg.origin, leg.dest, interpolate=False
                    )
                    deceptive_cfg["identity"] = {
                        "enabled": True,
                        "mode": "multiplex",
                        "vessel_b_profile": {
                            "Name": profile["Name"],
                            "IMO": profile["IMO"],
                            "Type": profile["Type"],
                            "Status": 0,
                            "TypicalCruiseSpeed": round(nominal_kts, 2),
                        },
                        "vessel_b_waypoints": b_wpts,
                    }
                elif kind == "BENIGN_WEATHER_DELAY":
                    delay_hrs = float(spec.get("delay_hours", 0.0))
                    mult = float(spec.get("speed_multiplier", 1.0))
                    sim_dep_utc = planned_dep_utc + timedelta(hours=delay_hrs)
                    sim_speed_kts = max(4.0, nominal_kts * mult)

            if last_arr_utc is not None and sim_dep_utc > last_arr_utc + timedelta(seconds=300):
                vessel_pings.extend(
                    _emit_moored_pings(PORTS[leg.origin], last_arr_utc, sim_dep_utc, profile, rng)
                )

            leg_seed = rng.randint(1, 2**31 - 1)
            sim_res = simulate_trajectory(
                waypoints=wpts,
                vessel_profile=profile,
                desired_speed_knots=sim_speed_kts,
                num_legs=1,
                port_dwell_hours=0.0,
                reference_time=_format_utc(sim_dep_utc),
                min_ping_gap_s=60,
                max_ping_gap_s=120,
                allow_open_sea_boost=False,
                dropout_probability=0.0,
                deceptive_config=deceptive_cfg or None,
                anomaly_config=anomaly_cfg,
                seed=leg_seed,
                include_ground_truth=True,
            )
            leg_pings = sim_res["pings"]
            if not leg_pings:
                raise RuntimeError(f"Zero pings generated for {vid} leg {leg_idx}")

            leg_start_utc = _parse_utc(leg_pings[0]["DateTime"])
            leg_end_utc = _parse_utc(leg_pings[-1]["DateTime"])
            if leg_end_utc >= WINDOW_START_UTC and leg_start_utc <= WINDOW_END_UTC:
                sailings_in_window += 1

            vessel_pings.extend(leg_pings)
            last_arr_utc = leg_end_utc

            if spec:
                ev_dates = sorted(
                    {
                        _parse_utc(p["DateTime"]).strftime("%Y%m%d")
                        for p in leg_pings
                        if WINDOW_START_UTC <= _parse_utc(p["DateTime"]) <= WINDOW_END_UTC
                    }
                )
                clue: dict[str, Any] = {}
                kind = spec["kind"]
                if kind == "DARK_AIS_GAP":
                    clue = _find_max_gap_clue(leg_pings)
                elif kind == "OFF_CORRIDOR_DETOUR":
                    clue = _find_detour_clues(leg_pings, sim_res["overlays"])
                elif kind == "GNSS_SPOOFING":
                    clue = _find_spoof_clues(leg_pings)
                elif kind == "IDENTITY_MULTIPLEXING":
                    clue = _find_multiplex_clues(leg_pings)
                elif kind == "BENIGN_WEATHER_DELAY":
                    clue = {
                        "planned_dep_utc": _format_utc(planned_dep_utc),
                        "actual_dep_utc": _format_utc(leg_start_utc),
                        "actual_arr_utc": _format_utc(leg_end_utc),
                        "actual_dep_kst": _format_kst(leg_start_utc),
                        "actual_arr_kst": _format_kst(leg_end_utc),
                        "delay_hours": spec["delay_hours"],
                        "speed_multiplier": spec["speed_multiplier"],
                        "effective_speed_kts": round(sim_speed_kts, 1),
                    }
                recorded_events.append(
                    {
                        "category": spec["category"],
                        "kind": kind,
                        "vessel_name": profile["Name"],
                        "imo": profile["IMO"],
                        "route": f"{leg.origin} -> {leg.dest}",
                        "route_nm": round(route_nm, 1),
                        "leg_start_utc": _format_utc(leg_start_utc),
                        "leg_end_utc": _format_utc(leg_end_utc),
                        "leg_start_kst": _format_kst(leg_start_utc),
                        "leg_end_kst": _format_kst(leg_end_utc),
                        "csv_dates": ev_dates,
                        "clue": clue,
                    }
                )

        # Retain strictly pings inside Dec 1, 2026 .. Jan 31, 2027 UTC
        in_window_count = 0
        for ping in vessel_pings:
            dt = _parse_utc(ping["DateTime"])
            if WINDOW_START_UTC <= dt <= WINDOW_END_UTC:
                day_key = dt.strftime("%Y%m%d")
                daily_buckets[day_key].append({col: ping[col] for col in CANONICAL_CSV_HEADERS})
                in_window_count += 1

        roster_info.append(
            {
                "name": profile["Name"],
                "imo": profile["IMO"],
                "type": profile["Type"],
                "route_label": vmeta["route_label"],
                "frequency": vmeta["frequency"],
                "sailings_in_window": sailings_in_window,
                "pings_in_window": in_window_count,
            }
        )

    for day_key in daily_buckets:
        daily_buckets[day_key].sort(key=lambda row: (row["DateTime"], row["IMO"]))

    recorded_events.sort(key=lambda ev: ev["leg_start_utc"])
    return daily_buckets, roster_info, recorded_events


def _write_daily_csvs(out_dir: Path, daily_buckets: dict[str, list[dict[str, Any]]]) -> list[Path]:
    """Write exactly 62 daily fleet CSV files in 10-column canonical AIS schema."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for d in _iter_dates(date(2026, 12, 1), date(2027, 1, 31)):
        day_key = d.strftime("%Y%m%d")
        rows = daily_buckets.get(day_key, [])
        if not rows:
            raise RuntimeError(f"No AIS pings emitted for date {day_key}")
        file_path = out_dir / f"busan_ferry_fleet_{day_key}.csv"
        with file_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(CANONICAL_CSV_HEADERS))
            writer.writeheader()
            writer.writerows(rows)
        written.append(file_path)
    return written


def _write_answer_key(
    answer_path: Path,
    seed: int,
    written_files: list[Path],
    total_pings: int,
    roster_info: list[dict[str, Any]],
    events: list[dict[str, Any]],
) -> None:
    """Write detailed human-readable forensic answer key."""
    answer_path.parent.mkdir(parents=True, exist_ok=True)
    deceptive = [ev for ev in events if ev["category"] == "DECEPTIVE"]
    decoys = [ev for ev in events if ev["category"] == "BENIGN_DECOY"]

    lines: list[str] = [
        "================================================================================",
        "BUSAN FERRY FLEET SYNTHETIC AIS DATASET - FORENSIC ANSWER KEY",
        "================================================================================",
        f"Generator Seed   : {seed}",
        "UTC Window       : 2026-12-01T00:00:00Z to 2027-01-31T23:59:59Z (62 days)",
        f"Daily CSV Files  : {len(written_files)} (busan_ferry_fleet_20261201.csv .. busan_ferry_fleet_20270131.csv)",
        f"Total AIS Pings  : {total_pings:,}",
        "CSV Schema       : 10-column canonical (DateTime,LAT,LON,SOG,COG,Heading,Name,IMO,Type,Status)",
        "",
        "--------------------------------------------------------------------------------",
        "FLEET ROSTER (6 FICTIONAL VESSELS)",
        "--------------------------------------------------------------------------------",
    ]
    for r in roster_info:
        lines.append(
            f"- {r['name']} | IMO: {r['imo']} | Type: {r['type']} | "
            f"Sailings: {r['sailings_in_window']} | Pings: {r['pings_in_window']:,}\n"
            f"  Route: {r['route_label']} ({r['frequency']})"
        )

    lines.extend(
        [
            "",
            "================================================================================",
            f"SECTION 1: DECEPTIVE / ANOMALOUS SAILINGS ({len(deceptive)} EVENTS)",
            "================================================================================",
        ]
    )
    for idx, ev in enumerate(deceptive, 1):
        files_str = ", ".join(f"busan_ferry_fleet_{dk}.csv" for dk in ev["csv_dates"])
        clue = ev["clue"]
        lines.extend(
            [
                f"\n[{idx:02d}] {ev['kind']} - {ev['vessel_name']} ({ev['imo']})",
                f"     Route      : {ev['route']} ({ev['route_nm']} NM)",
                f"     Leg Window : {ev['leg_start_utc']} .. {ev['leg_end_utc']}",
                f"                  ({ev['leg_start_kst']} .. {ev['leg_end_kst']})",
                f"     CSV File(s): {files_str}",
            ]
        )
        if ev["kind"] == "DARK_AIS_GAP":
            lines.extend(
                [
                    f"     Dark Gap   : {clue['gap_minutes']} min silent blackout ({clue['jump_nm']} NM unmonitored gap)",
                    f"     Blackout   : {clue['start_utc']} -> {clue['end_utc']}",
                    f"                  ({clue['start_kst']} -> {clue['end_kst']})",
                    f"     Coords     : Last ping {clue['start_coord']} -> Reappear {clue['end_coord']}",
                    "     Clue       : Consecutive ping delta >> 60 min underway while advancing along strait.",
                ]
            )
        elif ev["kind"] == "OFF_CORRIDOR_DETOUR":
            dp = clue["detour_point"]
            lines.extend(
                [
                    f"     Offshore Pt: ({round(dp[0], 5)}, {round(dp[1], 5)})",
                    f"     Loiter Span: {clue['idle_start_utc']} .. {clue['idle_end_utc']} "
                    f"({clue['idle_minutes']} min, {clue['idle_ping_count']} pings @ ~0.2 kt)",
                    f"                  ({clue['idle_start_kst']} .. {clue['idle_end_kst']})",
                    "     Clue       : Cross-track deviation outside corridor forming non-port IDLE (<2 kt, >30 min).",
                ]
            )
        elif ev["kind"] == "GNSS_SPOOFING":
            lines.extend(
                [
                    f"     Spoof Span : {clue['spoof_start_utc']} .. {clue['spoof_end_utc']} ({clue['spoof_ping_count']} spoofed pings)",
                    f"                  ({clue['spoof_start_kst']} .. {clue['spoof_end_kst']})",
                ]
            )
            for j_idx, jmp in enumerate(clue["jumps"], 1):
                lines.append(
                    f"     Jump #{j_idx}    : {jmp['time_utc']} | {jmp['jump_nm']} NM step | implied {jmp['implied_kt']} kt "
                    f"({jmp['from']} -> {jmp['to']})"
                )
            lines.append(
                "     Clue       : Parallel false track with >45 kt teleport jumps at spoof onset/recovery & corridor drift."
            )
        elif ev["kind"] == "IDENTITY_MULTIPLEXING":
            lines.extend(
                [
                    f"     Ghost Span : {clue['start_utc']} .. {clue['end_utc']} ({clue['ghost_pings']} multiplexed Ghost pings)",
                    f"                  ({clue['start_kst']} .. {clue['end_kst']})",
                    f"     Clue       : Same IMO broadcasts simultaneously on two ~14 NM separated tracks "
                    f"({clue['teleport_pairs_gt_45kt']} ping transitions >45 kt, max implied {clue['max_implied_kt']} kt).",
                ]
            )

    lines.extend(
        [
            "",
            "================================================================================",
            f"SECTION 2: BENIGN OPERATIONAL DECOYS ({len(decoys)} EVENTS - NON-DECEPTIVE)",
            "================================================================================",
        ]
    )
    for idx, ev in enumerate(decoys, 1):
        files_str = ", ".join(f"busan_ferry_fleet_{dk}.csv" for dk in ev["csv_dates"])
        clue = ev["clue"]
        lines.extend(
            [
                f"\n[D{idx:02d}] {ev['kind']} - {ev['vessel_name']} ({ev['imo']})",
                f"      Route      : {ev['route']} ({ev['route_nm']} NM)",
                f"      Planned Dep: {clue['planned_dep_utc']} -> Actual Dep: {clue['actual_dep_utc']} (+{clue['delay_hours']}h)",
                f"      Leg Window : {clue['actual_dep_utc']} .. {clue['actual_arr_utc']}",
                f"                   ({clue['actual_dep_kst']} .. {clue['actual_arr_kst']})",
                f"      Speed Mult : {clue['speed_multiplier']}x (avg {clue['effective_speed_kts']} kt)",
                f"      CSV File(s): {files_str}",
                "      Note       : Weather-related departure delay / reduced speed on nominal corridor; NOT illicit.",
            ]
        )

    lines.append("")
    answer_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Busan ferry Dec 2026 - Jan 2027 AIS dataset.")
    parser.add_argument("--seed", type=int, default=20261201, help="Deterministic RNG seed")
    parser.add_argument("--out-dir", type=Path, default=Path(r"D:\Vibe\simsim\data\raw"))
    parser.add_argument("--answer-key", type=Path, default=Path(r"D:\Vibe\simsim\data\answerkey.txt"))
    args = parser.parse_args()

    daily_buckets, roster_info, events = _simulate_fleet_dataset(args.seed)
    written_files = _write_daily_csvs(args.out_dir, daily_buckets)
    total_pings = sum(len(rows) for rows in daily_buckets.values())
    _write_answer_key(args.answer_key, args.seed, written_files, total_pings, roster_info, events)
    print(f"Generated {len(written_files)} daily CSV files ({total_pings:,} pings) in {args.out_dir}")
    print(f"Wrote answer key with {len(events)} labeled events to {args.answer_key}")


if __name__ == "__main__":
    main()
