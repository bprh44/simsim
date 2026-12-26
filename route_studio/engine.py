"""Pure-Python synthetic AIS route simulation & export engine.

Full parity with ``static/js/simulator_engine_client.js``, adding deterministic
seeded PRNG support, opt-in ground-truth CSV labeling, port-to-port simulation,
``.simsim.json`` scenario execution, fleet batch generation, and optional DataFrame
conversion.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import random
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

from .routing import (
    compute_multi_port_sea_route,
    compute_sea_route,
    haversine_distance_m,
    normalize_lon,
    offset_lat_lon_nm,
    pick_water_safe_detour_point,
    unwrap_waypoints,
)

EARTH_RADIUS_M = 6371000.0
NM_TO_M = 1852.0
M_TO_NM = 1.0 / 1852.0
SOFT_PING_BUDGET = 40000
HARD_PING_CAP = 100000

DEFAULT_SEEDED_START_UTC = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)

CANONICAL_CSV_HEADERS: tuple[str, ...] = (
    "DateTime",
    "LAT",
    "LON",
    "SOG",
    "COG",
    "Heading",
    "Name",
    "IMO",
    "Type",
    "Status",
    "ping_id",
)

GROUND_TRUTH_CSV_HEADERS: tuple[str, ...] = CANONICAL_CSV_HEADERS + (
    "IsAnomaly",
    "AnomalyType",
    "ActualLAT",
    "ActualLON",
)

NAME_PREFIXES: tuple[str, ...] = (
    "PACIFIC",
    "OCEAN",
    "ORIENTAL",
    "EASTERN",
    "NORTHERN",
    "SOUTHERN",
    "GOLDEN",
    "SILVER",
    "BLUE",
    "GLOBAL",
    "MARITIME",
    "STAR",
    "SUNRISE",
    "ASIAN",
    "KOREA",
    "JAPAN",
    "CHINA",
    "EVER",
    "COASTAL",
    "ISLAND",
)

NAME_SUFFIXES: tuple[str, ...] = (
    "PIONEER",
    "VOYAGER",
    "EXPLORER",
    "LEADER",
    "NAVIGATOR",
    "HARMONY",
    "GLORY",
    "ENTERPRISE",
    "FORTUNE",
    "EXPRESS",
    "PRIDE",
    "PEARL",
    "BREEZE",
    "HORIZON",
    "PATHFINDER",
    "TRADER",
    "FERRY",
    "QUEEN",
)


def _normalize_seed(seed: int | str | None) -> int | str | None:
    if seed is None:
        return None
    if isinstance(seed, bool):
        return int(seed)
    if isinstance(seed, int):
        return seed
    s = str(seed).strip()
    if not s:
        return None
    try:
        return int(s)
    except ValueError:
        return s


def hash_seed_to_uint32(seed: int | str) -> int:
    """Hash integer or string seed to unsigned 32-bit int matching JS FNV-1a."""
    if isinstance(seed, int) and not isinstance(seed, bool):
        return seed & 0xFFFFFFFF
    s = str(seed).strip()
    if re.match(r"^-?\d+$", s):
        return int(s) & 0xFFFFFFFF
    h = 2166136261
    for ch in s:
        h ^= ord(ch)
        h = (h * 16777619) & 0xFFFFFFFF
    return h


class Mulberry32Random:
    """Deterministic Mulberry32 PRNG matching JS ``createRng`` bit-for-bit."""

    def __init__(self, seed: int | str) -> None:
        self._state = hash_seed_to_uint32(seed)

    def random(self) -> float:
        self._state = (self._state + 0x6D2B79F5) & 0xFFFFFFFF
        s = self._state
        t = ((s ^ (s >> 15)) * (1 | s)) & 0xFFFFFFFF
        t = (t + (((t ^ (t >> 7)) * (61 | t)) & 0xFFFFFFFF)) ^ t
        t &= 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0

    def randint(self, a: int, b: int) -> int:
        return a + math.floor(self.random() * (b - a + 1))

    def choice(self, seq: Sequence[Any]) -> Any:
        return seq[math.floor(self.random() * len(seq))]

    def getrandbits(self, k: int) -> int:
        out = 0
        bits = 0
        while bits < k:
            chunk = int(self.random() * 4294967296.0) & 0xFFFFFFFF
            out = (out << 32) | chunk
            bits += 32
        return out >> (bits - k)


def create_rng(
    seed: int | str | random.Random | Mulberry32Random | None = None,
) -> random.Random | Mulberry32Random:
    """Create a deterministic Mulberry32 PRNG when seed is given, else stdlib Random."""
    if isinstance(seed, (random.Random, Mulberry32Random)):
        return seed
    norm = _normalize_seed(seed)
    if norm is None:
        return random.Random()
    return Mulberry32Random(norm)


def _normalize_lon_raw(lon: float) -> float:
    """Wrap longitude to [-180, 180] without pre-rounding (matches JS normalizeLon)."""
    try:
        orig = float(lon)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(orig):
        return 0.0
    x = ((orig + 180.0) % 360.0) - 180.0
    if x == -180.0 and orig > 0.0:
        return 180.0
    return 0.0 if x == 0.0 else x


def _unwrap_waypoints_raw(lat_lon_list: Sequence[Sequence[float]]) -> list[list[float]]:
    if not lat_lon_list:
        return []
    out: list[list[float]] = [
        [float(lat_lon_list[0][0]), _normalize_lon_raw(lat_lon_list[0][1])]
    ]
    for i in range(1, len(lat_lon_list)):
        lat = float(lat_lon_list[i][0])
        lon = _normalize_lon_raw(lat_lon_list[i][1])
        prev_lon = out[i - 1][1]
        while lon - prev_lon > 180.0:
            lon -= 360.0
        while lon - prev_lon < -180.0:
            lon += 360.0
        out.append([lat, lon])
    return out


def _js_round(x: float) -> int:
    """Round half toward +infinity (matches JS Math.round for non-negative values and ties)."""
    return int(math.floor(x + 0.5))


def _round_fixed(x: float, decimals: int) -> float:
    scale = 10 ** decimals
    v = math.floor(x * scale + 0.5) / scale
    return 0.0 if abs(v) < 1e-12 else v


def _initial_bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dlam = math.radians(lon2 - lon1)
    y = math.sin(dlam) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlam)
    bearing = math.degrees(math.atan2(y, x))
    return (bearing + 360.0) % 360.0


def _parse_utc_datetime(value: datetime | str | None, fallback: datetime) -> datetime:
    if value is None:
        return fallback
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    s = str(value).strip()
    if not s:
        return fallback
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_imo(imo_str: str) -> dict[str, Any]:
    """Validate an IMO ship identification number and its weighted mod-10 checksum."""
    raw = (imo_str or "").strip().upper()
    if not raw:
        return {"valid": False, "reason": "IMO required (e.g. IMO9382102)"}
    m = re.match(r"^IMO(\d{7})$", raw)
    if not m:
        return {"valid": False, "reason": "Format must be IMO + 7 digits"}
    digits = [int(ch) for ch in m.group(1)]
    weighted = sum(digits[i] * (7 - i) for i in range(6))
    expected = weighted % 10
    if expected != digits[6]:
        return {"valid": False, "reason": f"Check digit mismatch (expected {expected})"}
    return {"valid": True, "reason": "Valid IMO checksum"}


def generate_random_imo(rng: int | str | random.Random | None = None) -> str:
    """Generate a valid checksummed IMO number."""
    r = create_rng(rng)
    digits = [9] + [r.randint(0, 9) for _ in range(5)]
    checksum = sum(val * (7 - idx) for idx, val in enumerate(digits)) % 10
    digits.append(checksum)
    return "IMO" + "".join(str(d) for d in digits)


def _clean_zero(val: float) -> float:
    return 0.0 if abs(val) < 1e-12 else val


def canonicalize_ping_for_id(ping: dict[str, Any]) -> str:
    """
    Build the 12-field Option B canonical string for cross-engine SHA-1 ping_id:
    IMO|MMSI|Name|DateTime_UTC|LAT|LON|SOG|COG|Heading|Type|Status|Draft
    """
    raw_imo = str(ping.get("IMO") or "").strip().upper()
    imo_s = raw_imo if raw_imo else "<NULL>"

    raw_mmsi = ping.get("MMSI")
    mmsi_s = str(raw_mmsi).strip() if raw_mmsi is not None and str(raw_mmsi).strip() else "<NULL>"

    raw_name = str(ping.get("Name") or "").strip().upper()
    name_s = raw_name if raw_name else "<NULL>"

    dt_raw = ping.get("DateTime")
    dt_obj = _parse_utc_datetime(dt_raw, DEFAULT_SEEDED_START_UTC)
    dt_s = _format_utc_iso(dt_obj)

    lat_v = _round_fixed(float(ping.get("LAT") or 0.0), 6)
    lon_v = _round_fixed(_normalize_lon_raw(float(ping.get("LON") or 0.0)), 6)
    lat_s = f"{_clean_zero(lat_v):.6f}"
    lon_s = f"{_clean_zero(lon_v):.6f}"

    sog_v = _round_fixed(max(0.0, float(ping.get("SOG") or 0.0)), 1)
    sog_s = f"{_clean_zero(sog_v):.1f}"

    cog_raw = float(ping.get("COG") if ping.get("COG") is not None else 0.0)
    cog_v = _round_fixed(((cog_raw % 360.0) + 360.0) % 360.0, 1)
    if cog_v >= 360.0:
        cog_v = 0.0
    cog_s = f"{_clean_zero(cog_v):.1f}"

    hdg_raw = ping.get("Heading")
    if hdg_raw is None or str(hdg_raw).strip() == "":
        hdg_s = "<NULL>"
    else:
        hdg_v = _js_round(((float(hdg_raw) % 360.0) + 360.0) % 360.0) % 360
        hdg_s = str(hdg_v)

    type_raw = ping.get("Type")
    type_s = str(int(round(float(type_raw)))) if type_raw is not None and str(type_raw).strip() != "" else "<NULL>"

    status_raw = ping.get("Status")
    status_s = str(int(round(float(status_raw)))) if status_raw is not None and str(status_raw).strip() != "" else "<NULL>"

    draft_raw = ping.get("Draft")
    if draft_raw is None or str(draft_raw).strip() == "":
        draft_s = "<NULL>"
    else:
        draft_v = _round_fixed(float(draft_raw), 2)
        draft_s = f"{_clean_zero(draft_v):.2f}"

    return "|".join(
        [imo_s, mmsi_s, name_s, dt_s, lat_s, lon_s, sog_s, cog_s, hdg_s, type_s, status_s, draft_s]
    )


def compute_ping_id(ping: dict[str, Any]) -> str:
    """Compute deterministic 40-char lowercase SHA-1 hex ping_id from Option B canonical row string."""
    return hashlib.sha1(canonicalize_ping_for_id(ping).encode("utf-8")).hexdigest()


def generate_random_name(rng: int | str | random.Random | None = None) -> str:
    """Generate a realistic commercial vessel name."""
    r = create_rng(rng)
    prefix = r.choice(NAME_PREFIXES)
    suffix = r.choice(NAME_SUFFIXES)
    num = f" {r.randint(1, 99)}" if r.random() < 0.25 else ""
    return f"{prefix} {suffix}{num}"


def build_ecdis_nav_path(
    points: Sequence[Sequence[float]], fillet_steps: int = 8
) -> list[list[float]]:
    """Apply ECDIS bounded wheel-over-point quadratic Bezier corner fillets."""
    unwrapped = _unwrap_waypoints_raw(points)
    n = len(unwrapped)
    if n <= 2:
        return unwrapped

    out: list[list[float]] = [unwrapped[0]]
    for i in range(1, n - 1):
        p_prev = unwrapped[i - 1]
        p_cur = unwrapped[i]
        p_next = unwrapped[i + 1]

        len_prev = haversine_distance_m(
            p_prev[0], _normalize_lon_raw(p_prev[1]), p_cur[0], _normalize_lon_raw(p_cur[1])
        )
        len_next = haversine_distance_m(
            p_cur[0], _normalize_lon_raw(p_cur[1]), p_next[0], _normalize_lon_raw(p_next[1])
        )
        b_prev = _initial_bearing_deg(
            p_prev[0], _normalize_lon_raw(p_prev[1]), p_cur[0], _normalize_lon_raw(p_cur[1])
        )
        b_next = _initial_bearing_deg(
            p_cur[0], _normalize_lon_raw(p_cur[1]), p_next[0], _normalize_lon_raw(p_next[1])
        )
        turn_deg = abs(((b_next - b_prev + 540.0) % 360.0) - 180.0)

        if turn_deg < 2.0 or len_prev < 200.0 or len_next < 200.0:
            out.append(p_cur)
            continue

        d = min(0.28 * len_prev, 0.28 * len_next, 3500.0)
        frac_a = d / len_prev
        frac_b = d / len_next

        pt_a = [
            p_cur[0] + frac_a * (p_prev[0] - p_cur[0]),
            p_cur[1] + frac_a * (p_prev[1] - p_cur[1]),
        ]
        pt_b = [
            p_cur[0] + frac_b * (p_next[0] - p_cur[0]),
            p_cur[1] + frac_b * (p_next[1] - p_cur[1]),
        ]

        out.append(pt_a)
        for s in range(1, fillet_steps + 1):
            t = s / float(fillet_steps)
            omt = 1.0 - t
            w0 = omt * omt
            w1 = 2.0 * omt * t
            w2 = t * t
            lat = w0 * pt_a[0] + w1 * p_cur[0] + w2 * pt_b[0]
            lon = w0 * pt_a[1] + w1 * p_cur[1] + w2 * pt_b[1]
            out.append([max(-89.9, min(89.9, lat)), lon])

    out.append(unwrapped[-1])
    return out


def _estimate_total_distance_m(wpts: Sequence[Sequence[float]]) -> float:
    unwrapped = _unwrap_waypoints_raw(wpts)
    total = 0.0
    for i in range(1, len(unwrapped)):
        total += haversine_distance_m(
            unwrapped[i - 1][0],
            unwrapped[i - 1][1],
            unwrapped[i][0],
            unwrapped[i][1],
        )
    return total


def _normalize_profile(profile: dict[str, Any] | None, rng: random.Random) -> dict[str, Any]:
    prof = profile or {}
    name = prof.get("Name") or prof.get("name") or "PACIFIC GLORY 12"
    imo = prof.get("IMO") or prof.get("imo") or generate_random_imo(rng)
    vtype = prof.get("Type") if prof.get("Type") is not None else prof.get("type")
    if vtype is None:
        vtype = 70
    status = prof.get("Status") if prof.get("Status") is not None else prof.get("status")
    if status is None:
        status = 0
    typical_speed = (
        prof.get("TypicalCruiseSpeed")
        if prof.get("TypicalCruiseSpeed") is not None
        else prof.get("typical_cruise_speed")
    )
    out = {
        "Name": str(name),
        "IMO": str(imo),
        "Type": int(vtype),
        "Status": int(status),
    }
    if typical_speed is not None:
        out["TypicalCruiseSpeed"] = float(typical_speed)
    return out


def _build_single_track_pings(
    wpts: Sequence[Sequence[float]],
    profile: dict[str, Any],
    start_dt: datetime,
    cruise_speed_kts: float,
    opts: dict[str, Any],
    rng: random.Random,
) -> list[dict[str, Any]]:
    allow_dropouts = bool(opts.get("allowDropouts"))
    min_ping_s = max(5.0, float(opts.get("minPingS") or 20.0))
    max_ping_s = max(min_ping_s, float(opts.get("maxPingS") or 45.0))
    allow_open_sea_boost = opts.get("allowOpenSeaBoost", True) is not False
    max_dropout_gap_s = max(max_ping_s + 30.0, float(opts.get("maxDropoutGapS") or 600.0))
    anomaly_tag = opts.get("anomalyTag")
    mark_first_anomaly = bool(opts.get("markFirstAnomaly"))

    vessel_name = profile["Name"]
    vessel_imo = profile["IMO"]
    vessel_type = profile["Type"]
    default_status = profile["Status"]

    smoothed_path = build_ecdis_nav_path(wpts, 8)
    cum_dist = [0.0]
    total_dist_m = 0.0
    for i in range(1, len(smoothed_path)):
        total_dist_m += haversine_distance_m(
            smoothed_path[i - 1][0],
            smoothed_path[i - 1][1],
            smoothed_path[i][0],
            smoothed_path[i][1],
        )
        cum_dist.append(total_dist_m)

    total_nm = total_dist_m * M_TO_NM
    harbor_ease_dist_m = min(6000.0, total_dist_m * 0.15)
    harbor_speed_kts = min(6.0, cruise_speed_kts)

    current_dist_m = 0.0
    last_bearing: float | None = None
    current_dt = start_dt
    pings: list[dict[str, Any]] = []
    span_ping_range = max(0, int(max_ping_s - min_ping_s))

    seg_idx = 0
    max_seg_idx = max(0, len(smoothed_path) - 2)

    while current_dist_m <= total_dist_m and len(pings) < HARD_PING_CAP:
        progress = current_dist_m / total_dist_m if total_dist_m > 0 else 0.0
        base_target_kts = cruise_speed_kts

        if allow_open_sea_boost and total_nm > 20.0 and 0.2 < progress < 0.8:
            sea_factor = math.sin(((progress - 0.2) / 0.6) * math.pi)
            base_target_kts = min(
                cruise_speed_kts * 1.5, cruise_speed_kts * (1.0 + 0.35 * sea_factor)
            )

        target_speed_kts = base_target_kts
        if current_dist_m < harbor_ease_dist_m:
            target_speed_kts = harbor_speed_kts + (
                current_dist_m / max(1.0, harbor_ease_dist_m)
            ) * (base_target_kts - harbor_speed_kts)
        elif total_dist_m - current_dist_m < harbor_ease_dist_m:
            target_speed_kts = harbor_speed_kts + (
                (total_dist_m - current_dist_m) / max(1.0, harbor_ease_dist_m)
            ) * (base_target_kts - harbor_speed_kts)

        while seg_idx < max_seg_idx and cum_dist[seg_idx + 1] < current_dist_m:
            seg_idx += 1

        if len(smoothed_path) >= 2:
            seg_dist = max(1.0, cum_dist[seg_idx + 1] - cum_dist[seg_idx])
            frac = min(1.0, max(0.0, (current_dist_m - cum_dist[seg_idx]) / seg_dist))
            p0 = smoothed_path[seg_idx]
            p1 = smoothed_path[seg_idx + 1]
        else:
            frac = 0.0
            p0 = smoothed_path[0]
            p1 = smoothed_path[0]

        lat = p0[0] + frac * (p1[0] - p0[0])
        lon = _normalize_lon_raw(p0[1] + frac * (p1[1] - p0[1]))
        bearing = _initial_bearing_deg(
            p0[0], _normalize_lon_raw(p0[1]), p1[0], _normalize_lon_raw(p1[1])
        )

        rot = 0.0
        if last_bearing is not None:
            rot = (((bearing - last_bearing + 540.0) % 360.0) - 180.0) * 2.0
        last_bearing = bearing

        heading_offset = max(-12.0, min(12.0, rot * 0.12))
        final_sog = max(0.0, _round_fixed(target_speed_kts + (rng.random() - 0.5) * 0.3, 1))
        final_cog = _round_fixed(((bearing + (rng.random() - 0.5) * 0.6 + 360.0) % 360.0), 1)
        if final_cog >= 360.0:
            final_cog = 0.0
        final_hdg = _js_round((bearing + heading_offset + (rng.random() - 0.5) * 0.8 + 360.0) % 360.0) % 360

        ping_interval_s = int(min_ping_s) + math.floor(rng.random() * (span_ping_range + 1))
        if allow_dropouts and rng.random() < 0.03:
            drop_min = max(int(min_ping_s), 120)
            drop_max = max(drop_min, int(max_dropout_gap_s))
            ping_interval_s = drop_min + math.floor(rng.random() * (drop_max - drop_min + 1))

        ping_obj: dict[str, Any] = {
            "DateTime": _format_utc_iso(current_dt),
            "LAT": _round_fixed(lat, 6),
            "LON": _round_fixed(lon, 6),
            "SOG": final_sog,
            "COG": final_cog,
            "Heading": int(final_hdg),
            "Name": vessel_name,
            "IMO": vessel_imo,
            "Type": vessel_type,
            "Status": default_status,
        }
        if anomaly_tag or (mark_first_anomaly and not pings):
            ping_obj["IsAnomaly"] = True
            ping_obj["AnomalyType"] = anomaly_tag or "DEPARTURE_DELAY"

        pings.append(ping_obj)

        speed_mps = (max(1.0, target_speed_kts) * NM_TO_M) / 3600.0
        current_dist_m += max(10.0, speed_mps * ping_interval_s)
        current_dt = current_dt + timedelta(seconds=ping_interval_s)

    return pings


def _sanitize_filename(
    custom_name: str | None, vessel_name: str, vessel_imo: str, stamp_dt: datetime
) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]", "_", (custom_name or "").strip())
    if cleaned:
        return cleaned if cleaned.lower().endswith(".csv") else f"{cleaned}.csv"
    clean_safe_name = re.sub(r"[^a-zA-Z0-9]", "", vessel_name or "VESSEL")
    date_stamp = stamp_dt.astimezone(timezone.utc).strftime("%Y%m%d")
    time_stamp = stamp_dt.astimezone(timezone.utc).strftime("%H%M%S")
    return f"ais_{clean_safe_name}_{vessel_imo}_{date_stamp}_{time_stamp}.csv"


def _synthesize_water_safe_parallel_track(
    waypoints: Sequence[Sequence[float]], offset_nm: float = 16.0
) -> list[list[float]]:
    out: list[list[float]] = []
    n = len(waypoints)
    for idx, w in enumerate(waypoints):
        nxt = waypoints[min(n - 1, idx + 1)]
        brng = (
            _initial_bearing_deg(w[0], normalize_lon(w[1]), nxt[0], normalize_lon(nxt[1]))
            if idx < n - 1
            else 0.0
        )
        out.append(pick_water_safe_detour_point(w[0], normalize_lon(w[1]), brng, offset_nm))
    return out


def simulate_trajectory(options: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
    """Synthesize realistic AIS telemetry along waypoints with optional anomalies."""
    cfg: dict[str, Any] = {}
    if isinstance(options, dict):
        cfg.update(options)
    cfg.update(kwargs)

    waypoints = cfg.get("waypoints")
    if not isinstance(waypoints, (list, tuple)) or len(waypoints) < 2:
        raise ValueError("simulate_trajectory requires at least 2 waypoints.")
    waypoints_list = [[float(pt[0]), float(pt[1])] for pt in waypoints]

    seed = _normalize_seed(cfg.get("seed"))
    rng = create_rng(seed)
    include_ground_truth = bool(cfg.get("include_ground_truth", False))

    profile = _normalize_profile(cfg.get("vessel_profile"), rng)
    cruise_speed_kts = max(
        1.5,
        float(
            cfg.get("desired_speed_knots")
            or profile.get("TypicalCruiseSpeed")
            or 16.5
        ),
    )
    num_legs = max(1, int(cfg.get("num_legs") or 1))
    dwell_raw = cfg.get("port_dwell_hours")
    dwell_hours = max(0.0, float(5.0 if dwell_raw is None else dwell_raw))

    fallback_dt = (
        DEFAULT_SEEDED_START_UTC
        if seed is not None
        else datetime.now(timezone.utc).replace(microsecond=0)
    )
    start_dt = _parse_utc_datetime(cfg.get("reference_time"), fallback_dt)

    allow_dropouts = float(cfg.get("dropout_probability") or 0.0) > 0.0
    allow_open_sea_boost = cfg.get("allow_open_sea_boost", True) is not False
    deceptive = cfg.get("deceptive_config") or {}
    anomaly_cfg = cfg.get("anomaly_config") or None

    min_ping_s = max(5.0, float(cfg.get("min_ping_gap_s") or 20.0))
    max_ping_s = max(min_ping_s, float(cfg.get("max_ping_gap_s") or 45.0))
    max_dropout_gap_s = float(cfg.get("max_dropout_gap_s") or 600.0)

    single_leg_m = _estimate_total_distance_m(waypoints_list)
    approx_transit_seconds = (single_leg_m * num_legs) / max(
        1.0, (cruise_speed_kts * NM_TO_M) / 3600.0
    )
    avg_gap_s = (min_ping_s + max_ping_s) / 2.0
    estimated_pings = approx_transit_seconds / max(5.0, avg_gap_s)
    auto_thinned_interval = False
    if estimated_pings > SOFT_PING_BUDGET:
        scale = estimated_pings / SOFT_PING_BUDGET
        min_ping_s = float(math.ceil(min_ping_s * scale))
        max_ping_s = float(math.ceil(max_ping_s * scale))
        auto_thinned_interval = True

    vessel_name = profile["Name"]
    vessel_imo = profile["IMO"]
    vessel_type = profile["Type"]

    all_pings: list[dict[str, Any]] = []
    overlays: dict[str, Any] = {
        "actual_track": [],
        "spoof_track": [],
        "vessel_b_track": [],
        "dark_segments": [],
        "detour_point": None,
        "behaviors_applied": [],
    }

    base_opts = {
        "allowDropouts": allow_dropouts,
        "minPingS": min_ping_s,
        "maxPingS": max_ping_s,
        "maxDropoutGapS": max_dropout_gap_s,
        "allowOpenSeaBoost": allow_open_sea_boost,
    }

    detour_cfg = deceptive.get("off_corridor_detour") or {}
    if detour_cfg.get("enabled"):
        offset_nm = max(2.0, float(detour_cfg.get("offset_nm") or 12.0))
        idle_min = max(30.0, float(detour_cfg.get("idle_minutes") or 40.0))
        sm = build_ecdis_nav_path(waypoints_list, 6)
        s_idx = math.floor(len(sm) * (0.3 + rng.random() * 0.4))
        s_idx = max(0, min(len(sm) - 1, s_idx))
        anchor = sm[s_idx]
        nxt = sm[min(len(sm) - 1, s_idx + 1)]
        brng = _initial_bearing_deg(
            anchor[0], normalize_lon(anchor[1]), nxt[0], normalize_lon(nxt[1])
        )
        detour_pt = pick_water_safe_detour_point(
            anchor[0], normalize_lon(anchor[1]), brng, offset_nm
        )
        wp_split = max(
            1,
            min(
                len(waypoints_list) - 1,
                round((s_idx / max(1, len(sm) - 1)) * (len(waypoints_list) - 1)),
            ),
        )

        p1 = _build_single_track_pings(
            waypoints_list[:wp_split] + [detour_pt],
            profile,
            start_dt,
            cruise_speed_kts,
            base_opts,
            rng,
        )
        last_dt = _parse_utc_datetime(p1[-1]["DateTime"], start_dt)
        idle_cur = last_dt + timedelta(seconds=30)
        idle_end = idle_cur + timedelta(minutes=idle_min)
        idle_pings: list[dict[str, Any]] = []
        while idle_cur <= idle_end:
            idle_pings.append(
                {
                    "DateTime": _format_utc_iso(idle_cur),
                    "LAT": _round_fixed(detour_pt[0] + (rng.random() - 0.5) * 0.00008, 6),
                    "LON": _round_fixed(_normalize_lon_raw(detour_pt[1] + (rng.random() - 0.5) * 0.00008), 6),
                    "SOG": 0.2,
                    "COG": 180.0,
                    "Heading": 180,
                    "Name": vessel_name,
                    "IMO": vessel_imo,
                    "Type": vessel_type,
                    "Status": 0,
                    "IsAnomaly": True,
                    "AnomalyType": "OFFSHORE_LOITERING",
                }
            )
            idle_cur = idle_cur + timedelta(seconds=150)

        p2 = _build_single_track_pings(
            [detour_pt] + waypoints_list[wp_split:],
            profile,
            idle_cur,
            cruise_speed_kts,
            base_opts,
            rng,
        )
        all_pings = p1 + idle_pings + p2
        overlays["detour_point"] = detour_pt
        overlays["behaviors_applied"].append("OFFSHORE_DETOUR_IDLE")
    else:
        current_dt = start_dt
        for leg in range(1, num_legs + 1):
            leg_wpts = list(waypoints_list) if leg % 2 == 1 else list(reversed(waypoints_list))
            leg_speed = cruise_speed_kts
            leg_opts = dict(base_opts)

            if (
                anomaly_cfg
                and anomaly_cfg.get("enabled")
                and int(anomaly_cfg.get("target_leg") or 1) == leg
            ):
                a_type = anomaly_cfg.get("anomaly_type") or "delay"
                if a_type == "delay":
                    delay_hrs = max(0.1, float(anomaly_cfg.get("delay_hours") or 3.0))
                    current_dt = current_dt + timedelta(hours=delay_hrs)
                    leg_opts["markFirstAnomaly"] = True
                    leg_opts["anomalyTag"] = None
                    overlays["behaviors_applied"].append("DEPARTURE_DELAY")
                elif a_type == "slow_steaming":
                    mult = max(
                        0.2, min(0.95, float(anomaly_cfg.get("speed_multiplier") or 0.5))
                    )
                    leg_speed = max(1.5, cruise_speed_kts * mult)
                    leg_opts["anomalyTag"] = "SLOW_STEAMING"
                    leg_opts["allowOpenSeaBoost"] = False
                    overlays["behaviors_applied"].append("SLOW_STEAMING")
                elif a_type == "spatial_detour" and len(leg_wpts) >= 2:
                    d_nm = max(1.0, float(anomaly_cfg.get("detour_nm") or 15.0))
                    unwrapped_leg = unwrap_waypoints(leg_wpts)
                    mid_idx = len(unwrapped_leg) // 2
                    p_a = unwrapped_leg[max(0, mid_idx - 1)]
                    p_b = unwrapped_leg[min(len(unwrapped_leg) - 1, mid_idx)]
                    m_lat = (p_a[0] + p_b[0]) / 2.0
                    m_lon = normalize_lon((p_a[1] + p_b[1]) / 2.0)
                    brng = _initial_bearing_deg(
                        p_a[0], normalize_lon(p_a[1]), p_b[0], normalize_lon(p_b[1])
                    )
                    det_pt = pick_water_safe_detour_point(m_lat, m_lon, brng, d_nm)
                    leg_wpts = leg_wpts[:mid_idx] + [det_pt] + leg_wpts[mid_idx:]
                    leg_opts["anomalyTag"] = "SPATIAL_DETOUR"
                    overlays["behaviors_applied"].append("SPATIAL_DETOUR")

            leg_pings = _build_single_track_pings(
                leg_wpts, profile, current_dt, leg_speed, leg_opts, rng
            )
            all_pings.extend(leg_pings)
            if leg_pings:
                current_dt = _parse_utc_datetime(leg_pings[-1]["DateTime"], current_dt)

            if leg < num_legs and dwell_hours > 0.0:
                dwell_seconds = dwell_hours * 3600.0
                dwell_elapsed = 0.0
                dock_coord = leg_wpts[-1]
                while dwell_elapsed < dwell_seconds and len(all_pings) < HARD_PING_CAP:
                    dwell_step_s = math.floor(rng.random() * 181.0) + 180
                    dwell_elapsed += dwell_step_s
                    current_dt = current_dt + timedelta(seconds=dwell_step_s)
                    all_pings.append(
                        {
                            "DateTime": _format_utc_iso(current_dt),
                            "LAT": _round_fixed(dock_coord[0] + (rng.random() - 0.5) * 0.00008, 6),
                            "LON": _round_fixed(
                                _normalize_lon_raw(dock_coord[1] + (rng.random() - 0.5) * 0.00008), 6
                            ),
                            "SOG": 0.1,
                            "COG": 0.0,
                            "Heading": 90,
                            "Name": vessel_name,
                            "IMO": vessel_imo,
                            "Type": vessel_type,
                            "Status": 5,
                        }
                    )

    overlays["actual_track"] = [[p["LAT"], p["LON"]] for p in all_pings]

    spoof_cfg = deceptive.get("spoofing") or {}
    if spoof_cfg.get("enabled") and len(all_pings) >= 6:
        sp_wpts = spoof_cfg.get("spoofed_waypoints") or []
        if len(sp_wpts) < 2:
            sp_wpts = _synthesize_water_safe_parallel_track(
                waypoints_list, float(spoof_cfg.get("offset_nm") or 18.0)
            )
        sp_sm = build_ecdis_nav_path(sp_wpts, 8)
        s0 = max(1, math.floor(len(all_pings) * 0.08))
        s1 = min(len(all_pings) - 2, math.floor(len(all_pings) * 0.92))
        for i in range(s0, s1 + 1):
            f = (i - s0) / max(1, s1 - s0)
            idx_s = min(len(sp_sm) - 1, math.floor(f * (len(sp_sm) - 1)))
            nxt_s = min(len(sp_sm) - 1, idx_s + 1)
            all_pings[i]["ActualLAT"] = all_pings[i]["LAT"]
            all_pings[i]["ActualLON"] = all_pings[i]["LON"]
            all_pings[i]["LAT"] = _round_fixed(sp_sm[idx_s][0], 6)
            all_pings[i]["LON"] = _round_fixed(_normalize_lon_raw(sp_sm[idx_s][1]), 6)
            sp_cog = _round_fixed(
                _initial_bearing_deg(
                    sp_sm[idx_s][0],
                    _normalize_lon_raw(sp_sm[idx_s][1]),
                    sp_sm[nxt_s][0],
                    _normalize_lon_raw(sp_sm[nxt_s][1]),
                ),
                1,
            )
            all_pings[i]["COG"] = 0.0 if sp_cog >= 360.0 else sp_cog
            all_pings[i]["IsAnomaly"] = True
            all_pings[i]["AnomalyType"] = "GNSS_SPOOFING"
            overlays["spoof_track"].append([all_pings[i]["LAT"], all_pings[i]["LON"]])
        overlays["behaviors_applied"].append("GNSS_SPOOFING")

    dark_cfg = deceptive.get("dark_gap") or {}
    if dark_cfg.get("enabled") and len(all_pings) >= 8:
        min_m = max(1.0, float(dark_cfg.get("min_minutes") or 30.0))
        max_m = max(min_m, float(dark_cfg.get("max_minutes") or 90.0))
        raw_gap_ms = (min_m + rng.random() * (max_m - min_m)) * 60000.0
        t_first = _parse_utc_datetime(all_pings[0]["DateTime"], start_dt).timestamp() * 1000.0
        t_last = _parse_utc_datetime(all_pings[-1]["DateTime"], start_dt).timestamp() * 1000.0
        span = max(1000.0, t_last - t_first)
        gap_ms = min(raw_gap_ms, span * 0.65)
        min_head_ms = _parse_utc_datetime(all_pings[1]["DateTime"], start_dt).timestamp() * 1000.0
        min_tail_ms = _parse_utc_datetime(all_pings[-2]["DateTime"], start_dt).timestamp() * 1000.0

        d0 = max(min_head_ms, t_first + span * 0.25)
        d1 = d0 + gap_ms
        if d1 > min_tail_ms:
            d0 = max(min_head_ms, min_tail_ms - gap_ms)
            d1 = min(min_tail_ms, d0 + gap_ms)

        kept: list[dict[str, Any]] = []
        prev_vis: dict[str, Any] | None = None
        marked = False
        for p in all_pings:
            ep = _parse_utc_datetime(p["DateTime"], start_dt).timestamp() * 1000.0
            if d0 < ep < d1:
                continue
            if ep >= d1 and not marked and prev_vis is not None:
                p["IsAnomaly"] = True
                p["AnomalyType"] = "DARK_AIS_GAP"
                overlays["dark_segments"].append(
                    [[prev_vis["LAT"], prev_vis["LON"]], [p["LAT"], p["LON"]]]
                )
                marked = True
            kept.append(p)
            prev_vis = p
        if len(kept) >= 4:
            all_pings = kept
        overlays["behaviors_applied"].append("DARK_AIS_GAP")

    ident_cfg = deceptive.get("identity") or {}
    if ident_cfg.get("enabled"):
        mode = ident_cfg.get("mode") or "multiplex"
        vb_prof = _normalize_profile(ident_cfg.get("vessel_b_profile") or profile, rng)
        vb_speed = max(1.5, float(vb_prof.get("TypicalCruiseSpeed") or cruise_speed_kts))
        vb_wpts = ident_cfg.get("vessel_b_waypoints") or []
        if len(vb_wpts) < 2:
            vb_wpts = _synthesize_water_safe_parallel_track(waypoints_list, 14.0)

        if mode == "cycling":
            last_dt = _parse_utc_datetime(all_pings[-1]["DateTime"], start_dt)
            next_dt = last_dt + timedelta(seconds=45)
            b_pings = _build_single_track_pings(
                vb_wpts, vb_prof, next_dt, vb_speed, base_opts, rng
            )
            for p in b_pings:
                p["IsAnomaly"] = True
                p["AnomalyType"] = "IDENTITY_CYCLING"
                p["VesselTrack"] = "B"
            overlays["vessel_b_track"] = [[p["LAT"], p["LON"]] for p in b_pings]
            all_pings.extend(b_pings)
            overlays["behaviors_applied"].append("IDENTITY_CYCLING")
        else:
            b_pings = _build_single_track_pings(
                vb_wpts, vb_prof, start_dt + timedelta(seconds=7), vb_speed, base_opts, rng
            )
            for p in b_pings:
                p["IsAnomaly"] = True
                p["AnomalyType"] = "IDENTITY_MULTIPLEXING"
                p["VesselTrack"] = "B"
            overlays["vessel_b_track"] = [[p["LAT"], p["LON"]] for p in b_pings]
            all_pings = sorted(all_pings + b_pings, key=lambda p: p["DateTime"])
            overlays["behaviors_applied"].append("IDENTITY_MULTIPLEXING")

    for p in all_pings:
        p["ping_id"] = compute_ping_id(p)

    track_a_pings = [p for p in all_pings if p.get("VesselTrack") != "B"]
    total_voyage_m = 0.0
    for i in range(1, len(track_a_pings)):
        total_voyage_m += haversine_distance_m(
            track_a_pings[i - 1]["LAT"],
            track_a_pings[i - 1]["LON"],
            track_a_pings[i]["LAT"],
            track_a_pings[i]["LON"],
        )
    total_nm = round(total_voyage_m * M_TO_NM * 100.0) / 100.0
    sogs = [p["SOG"] for p in all_pings]
    avg_sog = round((sum(sogs) / max(1, len(sogs))) * 10.0) / 10.0
    max_sog = round(max(sogs, default=0.0) * 10.0) / 10.0
    stamp_dt = start_dt if seed is not None else datetime.now(timezone.utc)
    csv_filename = _sanitize_filename(
        cfg.get("custom_filename"), vessel_name, vessel_imo, stamp_dt
    )

    return {
        "success": True,
        "csv_filename": csv_filename,
        "pings": all_pings,
        "stats": {
            "total_nm": total_nm,
            "ping_count": len(all_pings),
            "avg_sog": avg_sog,
            "max_sog": max_sog,
            "start_time": all_pings[0]["DateTime"] if all_pings else "",
            "end_time": all_pings[-1]["DateTime"] if all_pings else "",
            "effective_min_ping_s": min_ping_s,
            "effective_max_ping_s": max_ping_s,
            "auto_thinned_interval": auto_thinned_interval,
        },
        "waypoints": waypoints_list,
        "vessel_profile": profile,
        "overlays": overlays,
        "seed": seed,
        "include_ground_truth": include_ground_truth,
    }


def simulate_port_to_port(
    origin: Any,
    dest: Any,
    *,
    via: Sequence[Any] | None = None,
    restrictions: Iterable[str] | None = None,
    avoid: Iterable[str] | None = None,
    vessel_profile: dict[str, Any] | None = None,
    desired_speed_knots: float | None = None,
    num_legs: int = 1,
    port_dwell_hours: float = 5.0,
    reference_time: datetime | str | None = None,
    min_ping_gap_s: float = 20.0,
    max_ping_gap_s: float = 45.0,
    max_dropout_gap_s: float = 600.0,
    dropout_probability: float = 0.0,
    allow_open_sea_boost: bool = True,
    custom_filename: str | None = None,
    deceptive_config: dict[str, Any] | None = None,
    anomaly_config: dict[str, Any] | None = None,
    seed: int | str | None = None,
    include_ground_truth: bool = False,
) -> dict[str, Any]:
    """Compute a sea-lane route between ports and simulate AIS telemetry along it."""
    if via:
        chain = [origin, *list(via), dest]
        route_res = compute_multi_port_sea_route(
            chain, restrictions=restrictions, avoid=avoid
        )
    else:
        route_res = compute_sea_route(
            origin, dest, restrictions=restrictions, avoid=avoid
        )

    if not route_res.get("ok"):
        raise ValueError(route_res.get("error") or "Sea routing failed.")

    sim_res = simulate_trajectory(
        waypoints=route_res["waypoints"],
        vessel_profile=vessel_profile,
        desired_speed_knots=desired_speed_knots,
        num_legs=num_legs,
        port_dwell_hours=port_dwell_hours,
        reference_time=reference_time,
        min_ping_gap_s=min_ping_gap_s,
        max_ping_gap_s=max_ping_gap_s,
        max_dropout_gap_s=max_dropout_gap_s,
        dropout_probability=dropout_probability,
        allow_open_sea_boost=allow_open_sea_boost,
        custom_filename=custom_filename,
        deceptive_config=deceptive_config,
        anomaly_config=anomaly_config,
        seed=seed,
        include_ground_truth=include_ground_truth,
    )
    sim_res["route"] = {
        "distance_nm": route_res["distance_nm"],
        "passages": route_res["passages"],
        "warnings": route_res["warnings"],
    }
    return sim_res


def _parse_scenario_to_sim_options(scenario: dict[str, Any]) -> dict[str, Any]:
    """Convert a ``simsim-route-studio-v1`` scenario dict into ``simulate_trajectory`` options."""
    waypoints = scenario.get("waypoints") or []
    if len(waypoints) < 2 and scenario.get("origin_port") and scenario.get("dest_port"):
        chain = [scenario["origin_port"]]
        chain.extend(scenario.get("via_ports") or [])
        chain.append(scenario["dest_port"])
        restrictions = scenario.get("restrictions")
        route_res = compute_multi_port_sea_route(chain, restrictions=restrictions)
        if not route_res.get("ok"):
            raise ValueError(route_res.get("error") or "Could not route scenario ports.")
        waypoints = route_res["waypoints"]

    if len(waypoints) < 2:
        raise ValueError("Scenario must contain at least 2 waypoints or valid origin/dest ports.")

    v = scenario.get("vessel") or {}
    sched = scenario.get("schedule") or {}
    anom = scenario.get("anomalies") or {}

    cruise_speed = float(sched.get("cruise_speed_kts") or 18.0)
    vessel_profile = {
        "Name": v.get("Name") or "PACIFIC GLORY 12",
        "IMO": v.get("IMO") or "IMO9382102",
        "Type": int(v.get("Type") if v.get("Type") is not None else 70),
        "Status": int(v.get("Status") if v.get("Status") is not None else 0),
        "TypicalCruiseSpeed": cruise_speed,
    }

    anomaly_config = None
    if anom.get("sched_enabled"):
        a_type = anom.get("sched_type") or "delay"
        param_val = float(anom.get("sched_param") or 3.0)
        anomaly_config = {
            "enabled": True,
            "target_leg": int(anom.get("sched_leg") or 1),
            "anomaly_type": a_type,
            "delay_hours": param_val if a_type == "delay" else 3.0,
            "speed_multiplier": param_val if a_type == "slow_steaming" else 1.0,
            "detour_nm": param_val if a_type == "spatial_detour" else 15.0,
        }

    deceptive_config = {
        "dark_gap": {
            "enabled": bool(anom.get("dark_enabled", False)),
            "min_minutes": float(anom.get("dark_min") or 30.0),
            "max_minutes": float(anom.get("dark_max") or 90.0),
        },
        "spoofing": {
            "enabled": bool(anom.get("spoof_enabled", False)),
            "spoofed_waypoints": scenario.get("spoof_waypoints") or [],
        },
        "identity": {
            "enabled": bool(anom.get("identity_enabled", False)),
            "mode": anom.get("identity_mode") or "multiplex",
            "vessel_b_waypoints": scenario.get("vessel_b_waypoints") or [],
            "vessel_b_profile": {
                "Name": anom.get("vessel_b_name") or vessel_profile["Name"],
                "IMO": anom.get("vessel_b_imo") or vessel_profile["IMO"],
                "Type": int(anom.get("vessel_b_type") or vessel_profile["Type"]),
                "Status": int(
                    anom.get("vessel_b_status")
                    if anom.get("vessel_b_status") is not None
                    else 0
                ),
                "TypicalCruiseSpeed": float(anom.get("vessel_b_speed") or cruise_speed),
            },
        },
        "off_corridor_detour": {
            "enabled": bool(anom.get("detour_enabled", False)),
            "offset_nm": float(anom.get("detour_offset_nm") or 12.0),
            "idle_minutes": float(anom.get("detour_idle_min") or 40.0),
        },
    }

    seed_val = sched.get("seed")
    if seed_val is None or seed_val == "":
        seed_val = scenario.get("seed")

    gt_val = sched.get("include_ground_truth")
    if gt_val is None:
        gt_val = scenario.get("include_ground_truth", False)

    dwell_raw = sched.get("port_dwell_hours")
    dwell_hours = float(5.0 if dwell_raw is None else dwell_raw)

    return {
        "waypoints": waypoints,
        "vessel_profile": vessel_profile,
        "desired_speed_knots": cruise_speed,
        "num_legs": int(sched.get("num_legs") or 1),
        "port_dwell_hours": dwell_hours,
        "reference_time": sched.get("departure_utc") or None,
        "min_ping_gap_s": float(sched.get("min_ping_s") or 20.0),
        "max_ping_gap_s": float(sched.get("max_ping_s") or 45.0),
        "allow_open_sea_boost": bool(sched.get("open_sea_boost", True)),
        "dropout_probability": 0.03 if sched.get("dropouts", True) else 0.0,
        "custom_filename": sched.get("custom_filename") or "",
        "deceptive_config": deceptive_config,
        "anomaly_config": anomaly_config,
        "seed": seed_val,
        "include_ground_truth": bool(gt_val),
    }


def run_scenario(
    scenario_or_path: str | Path | dict[str, Any],
    *,
    seed: int | str | None = None,
    include_ground_truth: bool | None = None,
    reference_time: datetime | str | None = None,
) -> dict[str, Any]:
    """Execute a ``simsim-route-studio-v1`` ``.simsim.json`` file or dict."""
    if isinstance(scenario_or_path, (str, Path)):
        raw_text = Path(scenario_or_path).read_text(encoding="utf-8")
        scenario = json.loads(raw_text)
    elif isinstance(scenario_or_path, dict):
        scenario = scenario_or_path
    else:
        raise TypeError("scenario_or_path must be a file path or scenario dictionary.")

    if not isinstance(scenario, dict):
        raise ValueError("Scenario JSON must decode to an object.")

    schema = scenario.get("schema")
    if schema and schema != "simsim-route-studio-v1":
        raise ValueError(f"Unsupported scenario schema: {schema}")

    sim_opts = _parse_scenario_to_sim_options(scenario)
    if seed is not None:
        sim_opts["seed"] = seed
    if include_ground_truth is not None:
        sim_opts["include_ground_truth"] = bool(include_ground_truth)
    if reference_time is not None:
        sim_opts["reference_time"] = reference_time

    res = simulate_trajectory(sim_opts)
    res["scenario_schema"] = schema or "simsim-route-studio-v1"
    return res


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge(merged[k], v)
        else:
            merged[k] = copy.deepcopy(v)
    return merged


def simulate_fleet(
    variants_or_base: Sequence[dict[str, Any]] | dict[str, Any] | str | Path,
    variants: Sequence[dict[str, Any]] | None = None,
    *,
    output_dir: str | Path | None = None,
    include_ground_truth: bool | None = None,
    seed: int | str | None = None,
) -> list[dict[str, Any]]:
    """Run a batch of fleet variants and optionally write CSV files into ``output_dir``.

    Supports either:
      - ``simulate_fleet(variants, output_dir=..., seed=...)``
      - ``simulate_fleet(base_config, variants, output_dir=..., seed=...)``
    """
    base_cfg: dict[str, Any] | None = None
    variant_list: Sequence[dict[str, Any]]

    if variants is not None:
        if isinstance(variants_or_base, (str, Path)):
            base_cfg = json.loads(Path(variants_or_base).read_text(encoding="utf-8"))
        elif isinstance(variants_or_base, dict):
            base_cfg = variants_or_base
        else:
            raise TypeError("base_config must be a dict or path to .simsim.json.")
        variant_list = variants
    else:
        if not isinstance(variants_or_base, (list, tuple)):
            raise TypeError("Expected a list of variant configs or (base_config, variants).")
        variant_list = variants_or_base

    out_path = Path(output_dir) if output_dir is not None else None
    if out_path is not None:
        out_path.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    used_filenames: set[str] = set()
    base_seed = _normalize_seed(seed)

    for idx, raw_var in enumerate(variant_list):
        var = _deep_merge(base_cfg, raw_var) if base_cfg is not None else copy.deepcopy(raw_var)

        if "seed" not in var and base_seed is not None:
            if isinstance(base_seed, int):
                var["seed"] = base_seed + idx
            else:
                var["seed"] = f"{base_seed}:{idx}"

        if include_ground_truth is not None and "include_ground_truth" not in var:
            var["include_ground_truth"] = bool(include_ground_truth)

        if var.get("schema") == "simsim-route-studio-v1":
            res = run_scenario(
                var,
                seed=var.get("seed"),
                include_ground_truth=var.get("include_ground_truth"),
            )
        elif "origin" in var and "dest" in var:
            port_kwargs = dict(var)
            origin = port_kwargs.pop("origin")
            dest = port_kwargs.pop("dest")
            res = simulate_port_to_port(origin, dest, **port_kwargs)
        else:
            res = simulate_trajectory(var)

        if out_path is not None:
            fname = res["csv_filename"]
            if fname in used_filenames:
                stem = fname[:-4] if fname.lower().endswith(".csv") else fname
                fname = f"{stem}_{idx + 1}.csv"
            used_filenames.add(fname)
            csv_file = out_path / fname
            gt_flag = bool(
                include_ground_truth
                if include_ground_truth is not None
                else res.get("include_ground_truth", False)
            )
            csv_file.write_text(
                pings_to_csv(res["pings"], include_ground_truth=gt_flag),
                encoding="utf-8",
            )
            res["csv_path"] = str(csv_file)

        results.append(res)

    return results


def _extract_pings(pings_or_result: Sequence[dict[str, Any]] | dict[str, Any]) -> Sequence[dict[str, Any]]:
    if isinstance(pings_or_result, dict):
        return pings_or_result.get("pings") or []
    return pings_or_result


def _csv_escape(val: Any) -> str:
    s = "" if val is None else str(val)
    if any(ch in s for ch in ('"', ",", "\r", "\n")):
        return '"' + s.replace('"', '""') + '"'
    return s


def pings_to_csv(
    pings_or_result: Sequence[dict[str, Any]] | dict[str, Any],
    include_ground_truth: bool = False,
) -> str:
    """Serialize AIS pings to canonical 10-column (or 14-column ground-truth) RFC 4180 CSV."""
    pings = _extract_pings(pings_or_result)
    headers = GROUND_TRUTH_CSV_HEADERS if include_ground_truth else CANONICAL_CSV_HEADERS
    rows = [",".join(headers)]

    for p in pings:
        lat_val = float(p["LAT"])
        lon_val = normalize_lon(p["LON"])
        base_cols = [
            str(p["DateTime"]),
            f"{lat_val:.6f}",
            f"{lon_val:.6f}",
            f"{float(p['SOG']):.1f}",
            f"{float(p['COG']):.1f}",
            f"{float(p['Heading']):.0f}",
            _csv_escape(p.get("Name", "")),
            str(p["IMO"]),
            str(p["Type"]),
            str(p["Status"]),
            str(p.get("ping_id") or compute_ping_id(p)),
        ]
        if include_ground_truth:
            is_anom = "1" if p.get("IsAnomaly") else "0"
            anom_type = _csv_escape(p.get("AnomalyType") or "")
            act_lat = float(p.get("ActualLAT", lat_val))
            act_lon = normalize_lon(p.get("ActualLON", lon_val))
            base_cols.extend(
                [is_anom, anom_type, f"{act_lat:.6f}", f"{act_lon:.6f}"]
            )
        rows.append(",".join(base_cols))

    return "\n".join(rows)


def _build_split_line_geometry(lat_lon_list: Sequence[Sequence[float]]) -> dict[str, Any] | None:
    if not lat_lon_list or len(lat_lon_list) < 2:
        return None
    segments: list[list[list[float]]] = []
    first_lon = round(normalize_lon(lat_lon_list[0][1]), 6)
    first_lat = round(float(lat_lon_list[0][0]), 6)
    current: list[list[float]] = [[first_lon, first_lat]]

    for i in range(1, len(lat_lon_list)):
        prev_lon = normalize_lon(lat_lon_list[i - 1][1])
        cur_lat = float(lat_lon_list[i][0])
        cur_lon = normalize_lon(lat_lon_list[i][1])
        if abs(cur_lon - prev_lon) > 180.0:
            if len(current) >= 2:
                segments.append(current)
            current = []
        current.append([round(cur_lon, 6), round(cur_lat, 6)])

    if len(current) >= 2:
        segments.append(current)
    if not segments:
        return None
    if len(segments) == 1:
        return {"type": "LineString", "coordinates": segments[0]}
    return {"type": "MultiLineString", "coordinates": segments}


def pings_to_geojson(
    result_or_pings: dict[str, Any] | Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Export simulation result or pings as an RFC 7946 GeoJSON FeatureCollection."""
    if isinstance(result_or_pings, dict):
        pings = result_or_pings.get("pings") or []
        ov = result_or_pings.get("overlays") or {}
        profile = result_or_pings.get("vessel_profile") or {}
        stats = result_or_pings.get("stats") or {}
    else:
        pings = list(result_or_pings)
        ov = {}
        profile = {}
        stats = {}

    features: list[dict[str, Any]] = []
    track_a = [p for p in pings if p.get("VesselTrack") != "B"]
    geom_a = _build_split_line_geometry([[p["LAT"], p["LON"]] for p in track_a])
    if geom_a:
        features.append(
            {
                "type": "Feature",
                "geometry": geom_a,
                "properties": {
                    "layer": "vessel_a_broadcast",
                    "name": profile.get("Name") or "VESSEL A",
                    "imo": profile.get("IMO") or "",
                    "total_nm": stats.get("total_nm", 0),
                    "ping_count": len(track_a),
                    "behaviors": ov.get("behaviors_applied") or [],
                },
            }
        )

    track_b = [p for p in pings if p.get("VesselTrack") == "B"]
    geom_b = _build_split_line_geometry([[p["LAT"], p["LON"]] for p in track_b])
    if geom_b:
        features.append(
            {
                "type": "Feature",
                "geometry": geom_b,
                "properties": {
                    "layer": "vessel_b_broadcast",
                    "ping_count": len(track_b),
                },
            }
        )

    if ov.get("spoof_track") and ov.get("actual_track") and len(ov["actual_track"]) > 1:
        geom_actual = _build_split_line_geometry(ov["actual_track"])
        if geom_actual:
            features.append(
                {
                    "type": "Feature",
                    "geometry": geom_actual,
                    "properties": {
                        "layer": "actual_physical_hull",
                        "note": "True physical path during GNSS coordinate spoofing",
                    },
                }
            )

    for idx, seg in enumerate(ov.get("dark_segments") or []):
        g_dark = _build_split_line_geometry(seg)
        if g_dark:
            features.append(
                {
                    "type": "Feature",
                    "geometry": g_dark,
                    "properties": {"layer": "dark_ais_gap", "gap_index": idx + 1},
                }
            )

    max_pts = 5000
    step = math.ceil(len(pings) / max_pts) if len(pings) > max_pts else 1
    last_idx = len(pings) - 1
    for idx, p in enumerate(pings):
        if idx != 0 and idx != last_idx and not p.get("IsAnomaly") and idx % step != 0:
            continue
        props: dict[str, Any] = {
            "DateTime": p["DateTime"],
            "LAT": p["LAT"],
            "LON": normalize_lon(p["LON"]),
            "SOG": p["SOG"],
            "COG": p["COG"],
            "Heading": p["Heading"],
            "Name": p["Name"],
            "IMO": p["IMO"],
            "Type": p["Type"],
            "Status": p["Status"],
            "ping_id": str(p.get("ping_id") or compute_ping_id(p)),
        }
        if p.get("IsAnomaly"):
            props["IsAnomaly"] = True
            props["AnomalyType"] = p.get("AnomalyType")
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [
                        round(normalize_lon(p["LON"]), 6),
                        round(float(p["LAT"]), 6),
                    ],
                },
                "properties": props,
            }
        )

    return {"type": "FeatureCollection", "features": features}


def to_dataframe(
    pings_or_result: Sequence[dict[str, Any]] | dict[str, Any],
    include_ground_truth: bool = False,
):
    """Convert AIS pings or simulation result to a ``pandas.DataFrame`` (optional dependency)."""
    try:
        import pandas as pd  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "pandas is required for to_dataframe(); install it with `pip install pandas`."
        ) from exc

    pings = _extract_pings(pings_or_result)
    rows: list[dict[str, Any]] = []
    for p in pings:
        lat_val = round(float(p["LAT"]), 6)
        lon_val = round(normalize_lon(p["LON"]), 6)
        row: dict[str, Any] = {
            "DateTime": str(p["DateTime"]),
            "LAT": lat_val,
            "LON": lon_val,
            "SOG": round(float(p["SOG"]), 1),
            "COG": round(float(p["COG"]), 1),
            "Heading": int(round(float(p["Heading"]))),
            "Name": str(p.get("Name", "")),
            "IMO": str(p["IMO"]),
            "Type": int(p["Type"]),
            "Status": int(p["Status"]),
            "ping_id": str(p.get("ping_id") or compute_ping_id(p)),
        }
        if include_ground_truth:
            row["IsAnomaly"] = 1 if p.get("IsAnomaly") else 0
            row["AnomalyType"] = str(p.get("AnomalyType") or "")
            row["ActualLAT"] = round(float(p.get("ActualLAT", lat_val)), 6)
            row["ActualLON"] = round(normalize_lon(p.get("ActualLON", lon_val)), 6)
        rows.append(row)

    cols = list(GROUND_TRUTH_CSV_HEADERS if include_ground_truth else CANONICAL_CSV_HEADERS)
    return pd.DataFrame(rows, columns=cols)
