"""Pure-Python global maritime sea-lane router and NGA World Port Index search.

Full behavioral parity with ``static/js/sea_router.js`` using bundled JSON
datasets (``world_ports.json``, ``marnet_graph.json``, ``land_mask.json``) and
Python's stdlib.
"""

from __future__ import annotations

import heapq
import json
import math
import re
from importlib.resources import files
from pathlib import Path
from typing import Any, Iterable, Sequence

EARTH_RADIUS_M = 6371000.0
M_TO_NM = 1.0 / 1852.0
INLAND_SNAP_THRESHOLD_KM = 45.0

PASSAGE_LABELS: dict[str, str] = {
    "suez": "Suez Canal",
    "panama": "Panama Canal",
    "malacca": "Malacca Strait",
    "gibraltar": "Strait of Gibraltar",
    "babalmandab": "Bab el-Mandeb",
    "ormuz": "Strait of Hormuz",
    "bosporus": "Bosphorus",
    "dardanelles": "Dardanelles",
    "south_africa": "Cape of Good Hope",
    "sunda": "Sunda Strait",
    "chili": "Magellan / Cape Horn",
    "bering": "Bering Strait",
    "northwest": "Northwest Passage",
}

IGNORED_PASSAGES = frozenset({"segment", "segment2", "pacific_ocean"})

FEATURED_HUB_LOCODES: tuple[str, ...] = (
    "NL RTM",
    "SG KEP",
    "KR PUS",
    "CNSGH",
    "JP HKT",
    "US LAX",
    "DE HAM",
    "BE ANR",
    "JP TYO",
    "US HOU",
    "AE DXB",
    "PA BLB",
)
FEATURED_HUB_SET = frozenset(FEATURED_HUB_LOCODES)

_PORTS_CACHE: list[list[Any]] | None = None
_GRAPH_CACHE: dict[str, Any] | None = None
_LAND_MASK_CACHE: tuple[int, int, bytearray] | None = None


def normalize_lon(lon: float) -> float:
    """Wrap longitude to [-180, 180] preserving +180 for positive inputs."""
    try:
        orig = float(lon)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(orig):
        return 0.0
    x = ((orig + 180.0) % 360.0) - 180.0
    if x == -180.0 and orig > 0.0:
        return 180.0
    return round(x * 1e6) / 1e6


def haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle haversine distance in meters."""
    rad = math.radians
    phi1 = rad(lat1)
    phi2 = rad(lat2)
    dphi = rad(lat2 - lat1)
    dlam = rad(lon2 - lon1)
    sin_dphi = math.sin(dphi * 0.5)
    sin_dlam = math.sin(dlam * 0.5)
    a = sin_dphi * sin_dphi + math.cos(phi1) * math.cos(phi2) * sin_dlam * sin_dlam
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_M * c


def offset_lat_lon_nm(
    lat: float, lon: float, bearing_deg: float, dist_nm: float
) -> list[float]:
    """Destination point given start lat/lon, bearing (deg), and distance (NM)."""
    ang_dist = (dist_nm * 1852.0) / EARTH_RADIUS_M
    brng = math.radians(bearing_deg)
    lat1 = math.radians(lat)
    lon1 = math.radians(lon)

    sin_lat1 = math.sin(lat1)
    cos_lat1 = math.cos(lat1)
    sin_ang = math.sin(ang_dist)
    cos_ang = math.cos(ang_dist)

    lat2 = math.asin(sin_lat1 * cos_ang + cos_lat1 * sin_ang * math.cos(brng))
    lon2 = lon1 + math.atan2(
        math.sin(brng) * sin_ang * cos_lat1,
        cos_ang - sin_lat1 * math.sin(lat2),
    )
    return [math.degrees(lat2), normalize_lon(math.degrees(lon2))]


def unwrap_waypoints(lat_lon_list: Sequence[Sequence[float]]) -> list[list[float]]:
    """Unwrap consecutive waypoint longitudes across the +/-180 antimeridian."""
    if not lat_lon_list:
        return []
    out: list[list[float]] = [
        [float(lat_lon_list[0][0]), normalize_lon(lat_lon_list[0][1])]
    ]
    for i in range(1, len(lat_lon_list)):
        lat = float(lat_lon_list[i][0])
        lon = normalize_lon(lat_lon_list[i][1])
        prev_lon = out[i - 1][1]
        while lon - prev_lon > 180.0:
            lon -= 360.0
        while lon - prev_lon < -180.0:
            lon += 360.0
        out.append([lat, lon])
    return out


def _read_data_json(filename: str) -> Any:
    """Load bundled JSON from package data (with repo fallback)."""
    try:
        resource = files("route_studio").joinpath("data", filename)
        if resource.is_file():
            return json.loads(resource.read_text(encoding="utf-8"))
    except Exception:
        pass
    local_path = Path(__file__).resolve().parent / "data" / filename
    if local_path.is_file():
        return json.loads(local_path.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"Bundled maritime dataset missing: {filename}")


def get_ports() -> list[list[Any]]:
    """Return raw cached WPI port tuples."""
    global _PORTS_CACHE
    if _PORTS_CACHE is None:
        raw = _read_data_json("world_ports.json")
        _PORTS_CACHE = raw if isinstance(raw, list) else []
    return _PORTS_CACHE


def _format_port_entry(entry: Sequence[Any]) -> dict[str, Any]:
    name, alt, locode, country, lat, lon, size, water = entry
    code_tag = f" [{locode}]" if locode else ""
    country_tag = f", {country}" if country else ""
    return {
        "name": name,
        "alt": alt or "",
        "locode": locode or "",
        "country": country or "",
        "lat": float(lat),
        "lon": float(lon),
        "size": size or "V",
        "water": water or "",
        "label": f"{name}{country_tag}{code_tag}",
    }


def search_ports(query: str = "", limit: int = 12) -> list[dict[str, Any]]:
    """Search the 3,804 NGA World Port Index ports with featured hub ranking."""
    ports = get_ports()
    if not ports or limit <= 0:
        return []
    q = (query or "").strip().lower()

    if not q:
        featured: list[dict[str, Any]] = []
        by_locode: dict[str, list[Any]] = {}
        for p in ports:
            if p[2]:
                by_locode[p[2]] = p
        for code in FEATURED_HUB_LOCODES:
            hit = by_locode.get(code)
            if hit and len(featured) < limit:
                featured.append(_format_port_entry(hit))
        if len(featured) < limit:
            seen_nc = {(f["name"], f["country"]) for f in featured}
            for p in ports:
                if len(featured) >= limit:
                    break
                formatted = _format_port_entry(p)
                key = (formatted["name"], formatted["country"])
                if key not in seen_nc:
                    seen_nc.add(key)
                    featured.append(formatted)
        return featured

    tokens = [t for t in re.split(r"\s+", q) if t]
    size_bonus = {"L": 30, "M": 15, "S": 5, "V": 0}
    q_compact = re.sub(r"\s+", "", q)
    scored: list[tuple[int, str, list[Any]]] = []

    for entry in ports:
        name_l = (entry[0] or "").lower()
        alt_l = (entry[1] or "").lower()
        loc_l = (entry[2] or "").lower()
        loc_compact = re.sub(r"\s+", "", loc_l)
        country_l = (entry[3] or "").lower()
        haystack = f"{name_l} {alt_l} {loc_l} {loc_compact} {country_l}"

        if not all(tok in haystack for tok in tokens):
            continue

        score = size_bonus.get(entry[6], 0)
        if name_l == q or loc_l == q or loc_compact == q_compact:
            score += 200
        elif name_l.startswith(q):
            score += 130
        elif loc_compact.startswith(q_compact) and len(q_compact) >= 2:
            score += 115
        elif any(a.strip() == q for a in alt_l.split(";")):
            score += 110
        elif q in alt_l:
            score += 85
        elif q in name_l:
            score += 75
        elif country_l == q:
            score += 85
        elif country_l.startswith(q):
            score += 45
        else:
            score += 20

        if entry[2] in FEATURED_HUB_SET:
            score += 35

        scored.append((-score, str(entry[0]).lower(), entry))

    scored.sort(key=lambda item: (item[0], item[1]))
    return [_format_port_entry(item[2]) for item in scored[:limit]]


def _ensure_graph_built() -> dict[str, Any]:
    global _GRAPH_CACHE
    if _GRAPH_CACHE is not None:
        return _GRAPH_CACHE

    raw = _read_data_json("marnet_graph.json")
    passage_names: list[str] = raw.get("p") or []
    coords: list[float] = raw["n"]
    edges_flat: list[Any] = raw["e"]
    n_count = len(coords) // 2

    node_lat = [0.0] * n_count
    node_lon = [0.0] * n_count
    for i in range(n_count):
        node_lon[i] = normalize_lon(coords[i * 2])
        node_lat[i] = float(coords[i * 2 + 1])

    adj: list[list[tuple[int, float, str]]] = [[] for _ in range(n_count)]
    edge_list: list[tuple[int, int, float, str, float, float, float, float]] = []

    for i in range(0, len(edges_flat), 4):
        u = int(edges_flat[i])
        v = int(edges_flat[i + 1])
        w = float(edges_flat[i + 2])
        p_idx = int(edges_flat[i + 3])
        p_name = passage_names[p_idx - 1] if p_idx > 0 and p_idx - 1 < len(passage_names) else ""
        adj[u].append((v, w, p_name))
        adj[v].append((u, w, p_name))
        edge_list.append((u, v, w, p_name, node_lon[u], node_lat[u], node_lon[v], node_lat[v]))

    _GRAPH_CACHE = {
        "adj": adj,
        "edges": edge_list,
        "node_lat": node_lat,
        "node_lon": node_lon,
        "node_count": n_count,
    }
    return _GRAPH_CACHE


def _ensure_land_mask_built() -> tuple[int, int, bytearray] | None:
    """Decode bundled RLE land_mask.json lazily once into a row-major bytearray."""
    global _LAND_MASK_CACHE
    if _LAND_MASK_CACHE is not None:
        return _LAND_MASK_CACHE

    try:
        raw = _read_data_json("land_mask.json")
    except FileNotFoundError:
        return None

    if not isinstance(raw, dict):
        return None
    w = raw.get("w")
    h = raw.get("h")
    rle = raw.get("rle")
    if not isinstance(w, int) or not isinstance(h, int) or w <= 0 or h <= 0 or not isinstance(rle, list):
        return None

    total = w * h
    buf = bytearray(total)
    idx = 0
    val = 0
    for count in rle:
        c = int(count)
        if val == 1 and c > 0:
            end = min(total, idx + c)
            if end > idx:
                buf[idx:end] = b"\x01" * (end - idx)
        idx += c
        val ^= 1

    if idx != total:
        return None

    _LAND_MASK_CACHE = (w, h, buf)
    return _LAND_MASK_CACHE


def is_land(lat: float, lon: float) -> bool:
    """Return True if (lat, lon) falls on a masked land/coastal-buffer cell."""
    mask = _ensure_land_mask_built()
    if mask is None:
        return False
    w, h, grid = mask
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError):
        return False
    if not (math.isfinite(lat_f) and math.isfinite(lon_f)):
        return False

    res_lon = 360.0 / w
    res_lat = 180.0 / h
    wrapped_lon = (lon_f + 180.0) % 360.0
    col = math.floor(wrapped_lon / res_lon) % w
    row = math.floor((lat_f + 90.0) / res_lat)
    if row < 0:
        row = 0
    elif row >= h:
        row = h - 1
    return grid[row * w + col] == 1


def segment_is_open_water(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    step_km: float = 5.0,
    skip_ends_km: float = 0.0,
    skip_end_km: float | None = None,
) -> bool:
    """Sample great-circle-unwrapped chord every step_km against the dilated land mask."""
    if _ensure_land_mask_built() is None:
        return False

    a_lat = float(lat1)
    b_lat = float(lat2)
    a_lon = normalize_lon(lon1)
    b_lon = normalize_lon(lon2)
    while b_lon - a_lon > 180.0:
        b_lon -= 360.0
    while b_lon - a_lon < -180.0:
        b_lon += 360.0

    total_dist_km = haversine_distance_m(a_lat, a_lon, b_lat, b_lon) / 1000.0
    if not math.isfinite(total_dist_km) or total_dist_km <= 0.0:
        return not is_land(a_lat, a_lon)

    step = max(0.5, float(step_km or 5.0))
    skip_start = max(0.0, float(skip_ends_km or 0.0))
    raw_end = skip_ends_km if skip_end_km is None else skip_end_km
    skip_end = max(0.0, float(raw_end or 0.0))
    steps = max(2, math.ceil(total_dist_km / step))

    for i in range(steps + 1):
        t = i / steps
        d_km = t * total_dist_km
        if d_km < skip_start or d_km > total_dist_km - skip_end:
            continue
        lat = a_lat + t * (b_lat - a_lat)
        lon = normalize_lon(a_lon + t * (b_lon - a_lon))
        if is_land(lat, lon):
            return False
    return True


def _turn_angle_deg(a: Sequence[float], b: Sequence[float], c: Sequence[float]) -> float:
    cos_lat = max(0.15, math.cos(math.radians(b[0])))
    dx1 = (b[1] - a[1]) * cos_lat
    dy1 = b[0] - a[0]
    dx2 = (c[1] - b[1]) * cos_lat
    dy2 = c[0] - b[0]
    m1 = math.hypot(dx1, dy1)
    m2 = math.hypot(dx2, dy2)
    if m1 == 0.0 or m2 == 0.0:
        return 0.0
    cos_val = max(-1.0, min(1.0, (dx1 * dx2 + dy1 * dy2) / (m1 * m2)))
    return math.degrees(math.acos(cos_val))


def _clean_harbor_stubs(
    points: list[list[float]],
    include_origin_exact: bool,
    include_dest_exact: bool,
) -> list[list[float]]:
    """Pass 1: drop perpendicular projection doglegs at port approaches when open water permits."""
    if _ensure_land_mask_built() is None or len(points) < 3:
        return points
    pts = [list(pt) for pt in points]
    if len(pts) >= 3 and include_origin_exact:
        if (
            _turn_angle_deg(pts[0], pts[1], pts[2]) >= 45.0
            and segment_is_open_water(pts[0][0], pts[0][1], pts[2][0], pts[2][1], 3.0, 15.0)
        ):
            del pts[1]
    if len(pts) >= 3 and include_dest_exact:
        n = len(pts)
        if (
            _turn_angle_deg(pts[n - 3], pts[n - 2], pts[n - 1]) >= 45.0
            and segment_is_open_water(
                pts[n - 3][0], pts[n - 3][1], pts[n - 1][0], pts[n - 1][1], 3.0, 15.0
            )
        ):
            del pts[n - 2]
    return pts


def _string_pull_water_safe(
    points: list[list[float]],
    include_origin_exact: bool,
    include_dest_exact: bool,
    max_chord_km: float = 1500.0,
    step_km: float = 5.0,
) -> list[list[float]]:
    """Pass 2: greedy farthest-visible lookahead over dilated land mask."""
    n = len(points)
    if _ensure_land_mask_built() is None or n <= 2:
        return points

    origin_in_buffer = bool(include_origin_exact and is_land(points[0][0], points[0][1]))
    dest_in_buffer = bool(include_dest_exact and is_land(points[n - 1][0], points[n - 1][1]))

    out = [points[0]]
    i = 0
    while i < n - 1:
        best_j = i + 1
        for j in range(n - 1, i + 1, -1):
            chord_km = (
                haversine_distance_m(points[i][0], points[i][1], points[j][0], points[j][1])
                / 1000.0
            )
            if chord_km > max_chord_km:
                continue
            skip_start = 15.0 if (i == 0 and origin_in_buffer) else 0.0
            skip_end = 15.0 if (j == n - 1 and dest_in_buffer) else 0.0
            if chord_km <= skip_start + skip_end:
                continue
            if segment_is_open_water(
                points[i][0],
                points[i][1],
                points[j][0],
                points[j][1],
                step_km,
                skip_start,
                skip_end,
            ):
                best_j = j
                break
        out.append(points[best_j])
        i = best_j
    return out


def _find_nearest_edge_projection(
    lat: float, lon: float, restricted_set: frozenset[str]
) -> dict[str, Any] | None:
    graph = _ensure_graph_built()
    edges = graph["edges"]

    q_lat = float(lat)
    q_lon = normalize_lon(lon)
    cos_lat = max(0.15, math.cos(math.radians(q_lat)))

    rad = math.radians
    sin = math.sin
    cos = math.cos
    atan2 = math.atan2
    sqrt = math.sqrt
    phi_q = rad(q_lat)
    cos_phi_q = cos(phi_q)

    best: dict[str, Any] | None = None
    best_dist_m = math.inf

    for u, v, _w, p_name, u_lon, u_lat, v_lon, v_lat in edges:
        if p_name and p_name in restricted_set:
            continue

        if abs(v_lon - u_lon) > 180.0 or abs(q_lon - u_lon) > 90.0:
            d_u = haversine_distance_m(q_lat, q_lon, u_lat, u_lon)
            d_v = haversine_distance_m(q_lat, q_lon, v_lat, v_lon)
            if d_u <= d_v:
                proj_lat, proj_lon, t, d_m = u_lat, u_lon, 0.0, d_u
            else:
                proj_lat, proj_lon, t, d_m = v_lat, v_lon, 1.0, d_v
        else:
            ax = u_lon * cos_lat
            ay = u_lat
            bx = v_lon * cos_lat
            by = v_lat
            px = q_lon * cos_lat
            py = q_lat
            dx = bx - ax
            dy = by - ay
            denom = dx * dx + dy * dy
            if denom == 0.0:
                t = 0.0
            else:
                t = ((px - ax) * dx + (py - ay) * dy) / denom
                if t < 0.0:
                    t = 0.0
                elif t > 1.0:
                    t = 1.0
            proj_lat = u_lat + t * (v_lat - u_lat)
            proj_lon = normalize_lon(u_lon + t * (v_lon - u_lon))

            phi_p = rad(proj_lat)
            dphi = phi_p - phi_q
            dlam = rad(proj_lon - q_lon)
            s_dphi = sin(dphi * 0.5)
            s_dlam = sin(dlam * 0.5)
            a = s_dphi * s_dphi + cos_phi_q * cos(phi_p) * s_dlam * s_dlam
            d_m = EARTH_RADIUS_M * 2.0 * atan2(sqrt(a), sqrt(max(0.0, 1.0 - a)))

        if d_m < best_dist_m:
            best_dist_m = d_m
            best = {
                "u": u,
                "v": v,
                "t": t,
                "lat": proj_lat,
                "lon": proj_lon,
                "dist_km": d_m / 1000.0,
                "passage": p_name,
                "dist_to_u_km": haversine_distance_m(proj_lat, proj_lon, u_lat, u_lon) / 1000.0,
                "dist_to_v_km": haversine_distance_m(proj_lat, proj_lon, v_lat, v_lon) / 1000.0,
            }

    return best


def _perpendicular_dist_deg(
    p: Sequence[float], a: Sequence[float], b: Sequence[float]
) -> float:
    x, y = p[1], p[0]
    x1, y1 = a[1], a[0]
    x2, y2 = b[1], b[0]
    dx = x2 - x1
    dy = y2 - y1
    denom = math.hypot(dx, dy)
    if denom == 0.0:
        return math.hypot(x - x1, y - y1)
    return abs(dy * x - dx * y + x2 * y1 - y2 * x1) / denom


def prune_collinear(
    points: Sequence[Sequence[float]], tolerance: float = 0.0005
) -> list[list[float]]:
    """Strictly-collinear Douglas-Peucker pruning (~50 m tolerance)."""
    n = len(points)
    if n <= 2:
        return [[float(pt[0]), float(pt[1])] for pt in points]

    keep = bytearray(n)
    keep[0] = 1
    keep[n - 1] = 1
    stack = [(0, n - 1)]

    while stack:
        start, end = stack.pop()
        max_d = 0.0
        max_idx = -1
        a = points[start]
        b = points[end]
        for i in range(start + 1, end):
            d = _perpendicular_dist_deg(points[i], a, b)
            if d > max_d:
                max_d = d
                max_idx = i
        if max_d > tolerance and start < max_idx < end:
            keep[max_idx] = 1
            stack.append((start, max_idx))
            stack.append((max_idx, end))

    return [[float(points[i][0]), float(points[i][1])] for i in range(n) if keep[i]]


def _append_point_if_distinct(
    arr: list[list[float]], pt: list[float], min_dist_m: float = 250.0
) -> None:
    if not arr:
        arr.append(pt)
        return
    last = arr[-1]
    if haversine_distance_m(last[0], last[1], pt[0], pt[1]) > min_dist_m:
        arr.append(pt)


def _resolve_restrictions(
    restrictions: Iterable[str] | None = None,
    avoid: Iterable[str] | None = None,
    options: dict[str, Any] | None = None,
) -> frozenset[str]:
    if options and "restrictions" in options and options["restrictions"] is not None:
        raw = options["restrictions"]
    elif restrictions is not None:
        raw = restrictions
    elif avoid is not None:
        raw = avoid
    else:
        raw = ("northwest",)
    return frozenset(str(r).strip() for r in raw if str(r).strip())


def _resolve_lat_lon(loc: Any) -> tuple[float, float] | None:
    if isinstance(loc, str):
        hits = search_ports(loc, limit=1)
        if not hits:
            return None
        return float(hits[0]["lat"]), float(hits[0]["lon"])
    if isinstance(loc, dict):
        if loc.get("lat") is not None and loc.get("lon") is not None:
            return float(loc["lat"]), float(loc["lon"])
        return None
    if isinstance(loc, (list, tuple)) and len(loc) >= 2:
        try:
            return float(loc[0]), float(loc[1])
        except (TypeError, ValueError):
            return None
    return None


def compute_sea_route(
    origin: Any,
    dest: Any,
    restrictions: Iterable[str] | None = None,
    *,
    keep_all_collinear: bool = False,
    avoid: Iterable[str] | None = None,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute shortest sea-lane route between two ports or [lat, lon] pairs."""
    graph = _ensure_graph_built()
    adj = graph["adj"]
    node_lat = graph["node_lat"]
    node_lon = graph["node_lon"]
    n_count = graph["node_count"]

    o_pair = _resolve_lat_lon(origin)
    d_pair = _resolve_lat_lon(dest)
    if o_pair is None or d_pair is None:
        return {
            "ok": False,
            "error": "Valid origin and destination coordinates or port names are required.",
        }

    o_lat, o_lon = o_pair[0], normalize_lon(o_pair[1])
    d_lat, d_lon = d_pair[0], normalize_lon(d_pair[1])
    if not all(math.isfinite(v) for v in (o_lat, o_lon, d_lat, d_lon)):
        return {"ok": False, "error": "Invalid port coordinates."}

    if options and "keep_all_collinear" in options:
        keep_all_collinear = bool(options["keep_all_collinear"])
    elif options and "keepAllCollinear" in options:
        keep_all_collinear = bool(options["keepAllCollinear"])

    restricted_set = _resolve_restrictions(restrictions, avoid, options)
    proj_o = _find_nearest_edge_projection(o_lat, o_lon, restricted_set)
    proj_d = _find_nearest_edge_projection(d_lat, d_lon, restricted_set)
    if proj_o is None or proj_d is None:
        return {"ok": False, "error": "Could not snap ports onto the maritime network."}

    warnings: list[str] = []
    include_origin_exact = proj_o["dist_km"] <= INLAND_SNAP_THRESHOLD_KM
    include_dest_exact = proj_d["dist_km"] <= INLAND_SNAP_THRESHOLD_KM
    if not include_origin_exact:
        warnings.append(
            f"Origin is {round(proj_o['dist_km'])} km from navigable sea lanes; started at nearest offshore fairway."
        )
    if not include_dest_exact:
        warnings.append(
            f"Destination is {round(proj_d['dist_km'])} km from navigable sea lanes; ended at nearest offshore fairway."
        )

    raw_points: list[list[float]] = []
    if include_origin_exact:
        raw_points.append([o_lat, o_lon])
    _append_point_if_distinct(raw_points, [proj_o["lat"], proj_o["lon"]], 150.0)

    passages_ordered: dict[str, None] = {}

    def _record_passage(p_tag: str) -> None:
        if p_tag and p_tag not in IGNORED_PASSAGES:
            passages_ordered[PASSAGE_LABELS.get(p_tag, p_tag)] = None

    _record_passage(proj_o["passage"])
    _record_passage(proj_d["passage"])

    same_undirected_edge = (
        min(proj_o["u"], proj_o["v"]) == min(proj_d["u"], proj_d["v"])
        and max(proj_o["u"], proj_o["v"]) == max(proj_d["u"], proj_d["v"])
    )

    raw_node_count = 0
    if not same_undirected_edge:
        dist = [math.inf] * n_count
        prev = [-1] * n_count
        prev_passage = [""] * n_count

        pq: list[tuple[float, int]] = []
        dist[proj_o["u"]] = proj_o["dist_to_u_km"]
        heapq.heappush(pq, (proj_o["dist_to_u_km"], proj_o["u"]))
        if proj_o["dist_to_v_km"] < dist[proj_o["v"]]:
            dist[proj_o["v"]] = proj_o["dist_to_v_km"]
            heapq.heappush(pq, (proj_o["dist_to_v_km"], proj_o["v"]))

        settled_target = -1
        d_u = proj_d["u"]
        d_v = proj_d["v"]
        d_to_u = proj_d["dist_to_u_km"]
        d_to_v = proj_d["dist_to_v_km"]

        while pq:
            cur_dist, u = heapq.heappop(pq)
            if cur_dist > dist[u]:
                continue
            cand_u = dist[d_u] + d_to_u
            cand_v = dist[d_v] + d_to_v
            best_combined = cand_u if cand_u <= cand_v else cand_v
            if cur_dist > best_combined:
                settled_target = d_u if cand_u <= cand_v else d_v
                break

            for neighbor, weight, p_tag in adj[u]:
                if p_tag and p_tag in restricted_set:
                    continue
                alt = cur_dist + weight
                if alt < dist[neighbor]:
                    dist[neighbor] = alt
                    prev[neighbor] = u
                    prev_passage[neighbor] = p_tag
                    heapq.heappush(pq, (alt, neighbor))

        if settled_target >= 0:
            end_node = settled_target
        else:
            end_node = d_u if (dist[d_u] + d_to_u <= dist[d_v] + d_to_v) else d_v

        if not math.isfinite(dist[end_node]):
            return {
                "ok": False,
                "error": "No reachable sea path under current chokepoint avoidance rules.",
            }

        node_path: list[int] = []
        edge_passages: list[str] = []
        cur = end_node
        while cur != -1:
            node_path.append(cur)
            edge_passages.append(prev_passage[cur])
            cur = prev[cur]
        node_path.reverse()
        edge_passages.reverse()
        raw_node_count = len(node_path)

        for idx, n_idx in enumerate(node_path):
            _record_passage(edge_passages[idx])
            _append_point_if_distinct(
                raw_points, [node_lat[n_idx], node_lon[n_idx]], 250.0
            )

    _append_point_if_distinct(raw_points, [proj_d["lat"], proj_d["lon"]], 150.0)
    if include_dest_exact:
        _append_point_if_distinct(raw_points, [d_lat, d_lon], 150.0)

    unwrapped_raw = unwrap_waypoints(raw_points)
    harbor_cleaned = _clean_harbor_stubs(
        unwrapped_raw, include_origin_exact, include_dest_exact
    )
    smoothed = _string_pull_water_safe(
        harbor_cleaned, include_origin_exact, include_dest_exact, 1500.0, 5.0
    )
    pruned = (
        smoothed if keep_all_collinear else prune_collinear(smoothed, 0.0005)
    )

    total_meters = 0.0
    for i in range(1, len(pruned)):
        total_meters += haversine_distance_m(
            pruned[i - 1][0], pruned[i - 1][1], pruned[i][0], pruned[i][1]
        )
    distance_nm = round(total_meters * M_TO_NM * 10.0) / 10.0

    cleaned_waypoints = [
        [round(pt[0] * 10000.0) / 10000.0, round(pt[1] * 10000.0) / 10000.0]
        for pt in pruned
    ]

    return {
        "ok": True,
        "waypoints": cleaned_waypoints,
        "distance_nm": distance_nm,
        "passages": list(passages_ordered.keys()),
        "warnings": warnings,
        "raw_node_count": raw_node_count,
        "origin_snap_km": round(proj_o["dist_km"] * 10.0) / 10.0,
        "dest_snap_km": round(proj_d["dist_km"] * 10.0) / 10.0,
    }


def compute_multi_port_sea_route(
    ports: Sequence[Any],
    restrictions: Iterable[str] | None = None,
    *,
    keep_all_collinear: bool = False,
    avoid: Iterable[str] | None = None,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute chained sea route through 2 or more ports/coordinates."""
    if not ports or len(ports) < 2:
        return {"ok": False, "error": "At least 2 ports or waypoints are required."}

    combined: list[list[float]] = []
    port_waypoint_indices: list[int] = [0]
    passages_ordered: dict[str, None] = {}
    warnings_ordered: dict[str, None] = {}

    for i in range(len(ports) - 1):
        a = _resolve_lat_lon(ports[i])
        b = _resolve_lat_lon(ports[i + 1])
        if a is None or b is None:
            return {"ok": False, "error": f"Invalid coordinate or port at stop {i + 1}."}

        leg_res = compute_sea_route(
            a,
            b,
            restrictions=restrictions,
            keep_all_collinear=keep_all_collinear,
            avoid=avoid,
            options=options,
        )
        if not leg_res.get("ok"):
            return {"ok": False, "error": f"Leg {i + 1} failed: {leg_res.get('error')}"}

        for p in leg_res.get("passages", []):
            passages_ordered[p] = None
        for w in leg_res.get("warnings", []):
            warnings_ordered[w] = None

        for idx, pt in enumerate(leg_res["waypoints"]):
            if i > 0 and idx == 0 and combined:
                prev = combined[-1]
                if (
                    haversine_distance_m(
                        prev[0], normalize_lon(prev[1]), pt[0], normalize_lon(pt[1])
                    )
                    < 1000.0
                ):
                    continue
            combined.append([pt[0], pt[1]])

        port_waypoint_indices.append(max(0, len(combined) - 1))

    unwrapped = unwrap_waypoints(combined)
    total_meters = 0.0
    for i in range(1, len(unwrapped)):
        total_meters += haversine_distance_m(
            unwrapped[i - 1][0], unwrapped[i - 1][1], unwrapped[i][0], unwrapped[i][1]
        )

    cleaned_waypoints = [
        [round(pt[0] * 10000.0) / 10000.0, round(pt[1] * 10000.0) / 10000.0]
        for pt in unwrapped
    ]

    return {
        "ok": True,
        "waypoints": cleaned_waypoints,
        "distance_nm": round(total_meters * M_TO_NM * 10.0) / 10.0,
        "passages": list(passages_ordered.keys()),
        "warnings": list(warnings_ordered.keys()),
        "port_waypoint_indices": port_waypoint_indices,
    }


def route_through_waypoints(
    raw_waypoints: Sequence[Any],
    restrictions: Iterable[str] | None = None,
    *,
    keep_all_collinear: bool = False,
    avoid: Iterable[str] | None = None,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Route sequentially through explicit waypoints along navigable sea lanes."""
    return compute_multi_port_sea_route(
        raw_waypoints,
        restrictions=restrictions,
        keep_all_collinear=keep_all_collinear,
        avoid=avoid,
        options=options,
    )


def snap_point_to_water(
    lat: float,
    lon: float,
    restrictions: Iterable[str] | None = None,
    *,
    avoid: Iterable[str] | None = None,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Project an arbitrary coordinate onto the nearest navigable Marnet edge."""
    restricted_set = _resolve_restrictions(restrictions, avoid, options)
    proj = _find_nearest_edge_projection(float(lat), float(lon), restricted_set)
    if proj is None:
        return {"lat": float(lat), "lon": normalize_lon(lon), "dist_km": 999.0}
    return {
        "lat": round(proj["lat"] * 10000.0) / 10000.0,
        "lon": round(normalize_lon(proj["lon"]) * 10000.0) / 10000.0,
        "dist_km": round(proj["dist_km"] * 10.0) / 10.0,
    }


def pick_water_safe_detour_point(
    anchor_lat: float,
    anchor_lon: float,
    bearing_deg: float,
    offset_nm: float = 12.0,
    restrictions: Iterable[str] | None = None,
    *,
    avoid: Iterable[str] | None = None,
    options: dict[str, Any] | None = None,
) -> list[float]:
    """Pick a navigable offshore detour point lateral to the given anchor & bearing."""
    restricted_set = _resolve_restrictions(restrictions, avoid, options)
    a_lat = float(anchor_lat)
    a_lon = normalize_lon(anchor_lon)
    d_nm = max(2.0, float(offset_nm or 12.0))
    min_sep_m = min(d_nm * 0.35, 3.0) * 1852.0

    offsets = (90.0, -90.0, 60.0, -60.0, 120.0, -120.0, 45.0, -45.0)
    best_candidate: list[float] | None = None
    best_score = math.inf

    for off in offsets:
        cand = offset_lat_lon_nm(a_lat, a_lon, (float(bearing_deg) + off + 360.0) % 360.0, d_nm)
        proj = _find_nearest_edge_projection(cand[0], cand[1], restricted_set)
        if proj is None:
            continue
        water_pt = cand if proj["dist_km"] <= 8.0 else [proj["lat"], proj["lon"]]
        sep_m = haversine_distance_m(a_lat, a_lon, water_pt[0], water_pt[1])
        penalty = 1000.0 if sep_m < min_sep_m else 0.0
        score = proj["dist_km"] + penalty
        if score < best_score:
            best_score = score
            best_candidate = [
                round(water_pt[0] * 10000.0) / 10000.0,
                round(normalize_lon(water_pt[1]) * 10000.0) / 10000.0,
            ]

    if best_candidate is not None:
        return best_candidate
    return [a_lat, a_lon]
