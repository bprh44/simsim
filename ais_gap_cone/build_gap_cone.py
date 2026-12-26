"""
Build script for the standalone Progressive H3 AIS-Gap Probability Grid webpage.

Reads:
  - D:\\Vibe\\simsim\\route_studio\\sample\\busan_ferry_fleet_*.csv (HORIZON MIRACLE, IMO9022611)
  - D:\\Vibe\\simsim\\vector_globe\\gshhg_highres\\gshhs_f_L1_east_asia.geojson
  - D:\\Vibe\\simsim\\reference\\wpi_nga_ports.csv

Outputs:
  - D:\\Vibe\\simsim\\ais_gap_cone\\compute_benchmarks.json
  - D:\\Vibe\\simsim\\ais_gap_cone\\ais_gap_cone.html  (single-file, zero-CDN, double-click ready)
"""

from __future__ import annotations

import csv
import glob
import json
import math
import os
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import h3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(BASE_DIR)
SAMPLE_GLOB = os.path.join(REPO_ROOT, "route_studio", "sample", "busan_ferry_fleet_*.csv")
GSHHG_PATH = os.path.join(REPO_ROOT, "vector_globe", "gshhg_highres", "gshhs_f_L1_east_asia.geojson")
WPI_PATH = os.path.join(REPO_ROOT, "reference", "wpi_nga_ports.csv")
TEMPLATE_PATH = os.path.join(BASE_DIR, "template.html")
OUT_HTML = os.path.join(BASE_DIR, "ais_gap_cone.html")
OUT_BENCH = os.path.join(BASE_DIR, "compute_benchmarks.json")

TARGET_IMO = "IMO9022611"  # HORIZON MIRACLE (Busan <-> Osaka)
VOYAGE_START_UTC = "2026-12-01T06:00:00Z"
VOYAGE_END_UTC = "2026-12-02T01:30:00Z"

# Map & land-mask theater bounding box (lat_min, lat_max, lon_min, lon_max)
BBOX = (32.2, 36.0, 128.0, 136.2)
MASK_BBOX = (32.0, 36.2, 127.8, 136.4)

EARTH_RADIUS_NM = 3440.065
DEFAULT_ALPHA_MAX = 0.80
DEFAULT_TAU_MIN = 12.0
HOP_DIST_NM_RES8 = 0.50  # ~0.93 km avg spacing between adjacent Res-8 cell centers (~0.48-0.52 NM)
MAX_HORIZON_MIN = 180
HORIZONS = [
    ("b1", 15, 8),
    ("b2", 45, 7),
    ("b3a", 90, 6),
    ("b3b", 180, 6),
    ("b3c", 180, 5),
]
VERTEX_SCALE = 100000  # 1e-5 deg (~1.1 m) for exact shared-edge contour stitching


def parse_utc(s: str) -> datetime:
    s = s.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    return datetime.fromisoformat(s).astimezone(timezone.utc)


def haversine_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_NM * math.asin(min(1.0, math.sqrt(max(0.0, a))))


def dest_point(lat: float, lon: float, bearing_deg: float, dist_nm: float) -> Tuple[float, float]:
    """Spherical forward projection."""
    ang = dist_nm / EARTH_RADIUS_NM
    br = math.radians(bearing_deg)
    lat1 = math.radians(lat)
    lon1 = math.radians(lon)
    sin_lat2 = math.sin(lat1) * math.cos(ang) + math.cos(lat1) * math.sin(ang) * math.cos(br)
    sin_lat2 = max(-1.0, min(1.0, sin_lat2))
    lat2 = math.asin(sin_lat2)
    y = math.sin(br) * math.sin(ang) * math.cos(lat1)
    x = math.cos(ang) - math.sin(lat1) * math.sin(lat2)
    lon2 = lon1 + math.atan2(y, x)
    return math.degrees(lat2), math.degrees(lon2)


# ---------------------------------------------------------------------------
# Pure-Python Polygon Clipping & Douglas-Peucker Simplification
# ---------------------------------------------------------------------------
def _clip_edge(
    ring: List[Tuple[float, float]],
    inside_fn,
    intersect_fn,
) -> List[Tuple[float, float]]:
    if not ring:
        return []
    out: List[Tuple[float, float]] = []
    prev = ring[-1]
    prev_in = inside_fn(prev)
    for curr in ring:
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


def clip_polygon_lonlat(
    ring: List[Tuple[float, float]],
    bbox_latlon: Tuple[float, float, float, float],
) -> List[Tuple[float, float]]:
    """Sutherland-Hodgman clip on (lon, lat) ring against (lat_min, lat_max, lon_min, lon_max)."""
    lat_min, lat_max, lon_min, lon_max = bbox_latlon
    pts = list(ring)
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 3:
        return []

    def ix_lon(a, b, x):
        dx = b[0] - a[0]
        t = 0.0 if abs(dx) < 1e-12 else (x - a[0]) / dx
        return (x, a[1] + t * (b[1] - a[1]))

    def ix_lat(a, b, y):
        dy = b[1] - a[1]
        t = 0.0 if abs(dy) < 1e-12 else (y - a[1]) / dy
        return (a[0] + t * (b[0] - a[0]), y)

    pts = _clip_edge(pts, lambda p: p[0] >= lon_min, lambda a, b: ix_lon(a, b, lon_min))
    pts = _clip_edge(pts, lambda p: p[0] <= lon_max, lambda a, b: ix_lon(a, b, lon_max))
    pts = _clip_edge(pts, lambda p: p[1] >= lat_min, lambda a, b: ix_lat(a, b, lat_min))
    pts = _clip_edge(pts, lambda p: p[1] <= lat_max, lambda a, b: ix_lat(a, b, lat_max))
    return pts


def ring_area_deg2(ring: Sequence[Tuple[float, float]]) -> float:
    n = len(ring)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return abs(s) * 0.5


def dp_simplify_ring(ring: List[Tuple[float, float]], tol: float) -> List[Tuple[float, float]]:
    n = len(ring)
    if n <= 6 or tol <= 0.0:
        return ring
    tol2 = tol * tol
    keep = [False] * n
    keep[0] = True
    keep[n - 1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b - a <= 1:
            continue
        ax, ay = ring[a]
        bx, by = ring[b]
        dx, dy = bx - ax, by - ay
        len2 = dx * dx + dy * dy
        max_d2 = -1.0
        idx = -1
        for i in range(a + 1, b):
            px, py = ring[i]
            if len2 < 1e-18:
                d2 = (px - ax) ** 2 + (py - ay) ** 2
            else:
                t = ((px - ax) * dx + (py - ay) * dy) / len2
                t = max(0.0, min(1.0, t))
                qx, qy = ax + t * dx, ay + t * dy
                d2 = (px - qx) ** 2 + (py - qy) ** 2
            if d2 > max_d2:
                max_d2 = d2
                idx = i
        if max_d2 > tol2 and idx != -1:
            keep[idx] = True
            stack.append((a, idx))
            stack.append((idx, b))
    out = [ring[i] for i in range(n) if keep[i]]
    return out if len(out) >= 3 else ring


class LandMask:
    """Fast 0.1-degree bucketed ray-casting point-in-polygon land mask."""

    def __init__(self, rings_lonlat: List[List[Tuple[float, float]]], cell_deg: float = 0.1):
        self.rings = rings_lonlat
        self.cell_deg = cell_deg
        self.grid: Dict[Tuple[int, int], List[int]] = defaultdict(list)
        self.bboxes: List[Tuple[float, float, float, float]] = []
        for idx, ring in enumerate(rings_lonlat):
            lons = [p[0] for p in ring]
            lats = [p[1] for p in ring]
            mn_x, mx_x = min(lons), max(lons)
            mn_y, mx_y = min(lats), max(lats)
            self.bboxes.append((mn_x, mx_x, mn_y, mx_y))
            ix0 = int(math.floor(mn_x / cell_deg))
            ix1 = int(math.floor(mx_x / cell_deg))
            iy0 = int(math.floor(mn_y / cell_deg))
            iy1 = int(math.floor(mx_y / cell_deg))
            for ix in range(ix0, ix1 + 1):
                for iy in range(iy0, iy1 + 1):
                    self.grid[(ix, iy)].append(idx)

    def is_land(self, lat: float, lon: float) -> bool:
        key = (int(math.floor(lon / self.cell_deg)), int(math.floor(lat / self.cell_deg)))
        cand = self.grid.get(key)
        if not cand:
            return False
        for idx in cand:
            mn_x, mx_x, mn_y, mx_y = self.bboxes[idx]
            if lon < mn_x or lon > mx_x or lat < mn_y or lat > mx_y:
                continue
            ring = self.rings[idx]
            inside = False
            n = len(ring)
            j = n - 1
            for i in range(n):
                xi, yi = ring[i]
                xj, yj = ring[j]
                if ((yi > lat) != (yj > lat)) and (
                    lon < (xj - xi) * (lat - yi) / ((yj - yi) if abs(yj - yi) > 1e-12 else 1e-12) + xi
                ):
                    inside = not inside
                j = i
            if inside:
                return True
        return False


def load_coastlines() -> Tuple[List[List[Tuple[float, float]]], List[List[List[float]]]]:
    print("Loading & clipping GSHHG coastlines...")
    t0 = time.perf_counter()
    with open(GSHHG_PATH, encoding="utf-8") as f:
        gj = json.load(f)

    mask_rings_lonlat: List[List[Tuple[float, float]]] = []
    render_rings_latlon: List[List[List[float]]] = []

    def process_poly(coords: List[List[float]]):
        raw = [(float(pt[0]), float(pt[1])) for pt in coords]
        clipped_m = clip_polygon_lonlat(raw, MASK_BBOX)
        if len(clipped_m) >= 3 and ring_area_deg2(clipped_m) >= 0.00004:
            simp_m = dp_simplify_ring(clipped_m, 0.0012)
            mask_rings_lonlat.append(simp_m)
            clipped_r = clip_polygon_lonlat(raw, BBOX)
            if len(clipped_r) >= 3 and ring_area_deg2(clipped_r) >= 0.00010:
                simp_r = dp_simplify_ring(clipped_r, 0.0025)
                render_rings_latlon.append([[round(p[1], 4), round(p[0], 4)] for p in simp_r])

    for feat in gj.get("features", []):
        geom = feat.get("geometry") or {}
        gtype = geom.get("type")
        coords = geom.get("coordinates")
        if gtype == "Polygon" and coords:
            process_poly(coords[0])
        elif gtype == "MultiPolygon" and coords:
            for poly in coords:
                if poly:
                    process_poly(poly[0])

    print(
        f"  Clipped {len(mask_rings_lonlat)} mask rings / {len(render_rings_latlon)} render rings "
        f"({sum(len(r) for r in render_rings_latlon):,} verts) in {(time.perf_counter()-t0):.2f}s"
    )
    return mask_rings_lonlat, render_rings_latlon


def load_reference_ports() -> List[Dict[str, Any]]:
    wanted_names = {
        "Busan", "Pusan", "Ulsan", "Pohang", "Yeosu", "Masan", "Jinhae", "Geoje",
        "Hakata", "Fukuoka", "Shimonoseki", "Moji", "Kitakyushu", "Kokura",
        "Hiroshima", "Kure", "Matsuyama", "Takamatsu", "Okayama", "Himeji",
        "Kobe", "Osaka", "Sakai", "Wakayama", "Tokushima", "Nagasaki", "Sasebo",
        "Izuhara", "Imabari", "Oita", "Beppu", "Iwakuni", "Ube", "Onomichi",
    }
    ports: List[Dict[str, Any]] = []
    seen = set()
    lat_min, lat_max, lon_min, lon_max = BBOX
    with open(WPI_PATH, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            try:
                lat = float(row["Latitude"])
                lon = float(row["Longitude"])
            except Exception:
                continue
            if not (lat_min <= lat <= lat_max and lon_min <= lon <= lon_max):
                continue
            name = (row.get("Main Port Name") or "").strip()
            size = (row.get("Harbor Size") or "").strip()
            key = name.lower()
            is_wanted = any(w.lower() == key or w.lower() in key for w in wanted_names)
            if not (is_wanted or size == "Large"):
                continue
            if key in seen:
                continue
            seen.add(key)
            ports.append({
                "name": name,
                "lat": round(lat, 4),
                "lon": round(lon, 4),
                "size": size or "Small",
                "country": (row.get("Country Code") or "").strip(),
            })
    # Guarantee clean display labels for major anchor cities along the corridor
    curated = [
        {"name": "Busan", "lat": 35.1000, "lon": 129.0400, "size": "Large", "country": "KR", "anchor": True},
        {"name": "Osaka", "lat": 34.6500, "lon": 135.4330, "size": "Large", "country": "JP", "anchor": True},
        {"name": "Kobe", "lat": 34.6900, "lon": 135.1950, "size": "Large", "country": "JP", "anchor": True},
        {"name": "Hakata", "lat": 33.6050, "lon": 130.4000, "size": "Large", "country": "JP", "anchor": True},
        {"name": "Shimonoseki", "lat": 33.9500, "lon": 130.9400, "size": "Large", "country": "JP", "anchor": True},
        {"name": "Hiroshima", "lat": 34.3550, "lon": 132.4550, "size": "Large", "country": "JP", "anchor": True},
        {"name": "Matsuyama", "lat": 33.8600, "lon": 132.7100, "size": "Medium", "country": "JP", "anchor": True},
        {"name": "Takamatsu", "lat": 34.3500, "lon": 134.0500, "size": "Medium", "country": "JP", "anchor": True},
        {"name": "Izuhara", "lat": 34.2050, "lon": 129.2900, "size": "Small", "country": "JP", "anchor": False},
        {"name": "Yeosu", "lat": 34.7400, "lon": 127.7400, "size": "Large", "country": "KR", "anchor": False},
        {"name": "Ulsan", "lat": 35.5000, "lon": 129.3800, "size": "Large", "country": "KR", "anchor": False},
        {"name": "Oita", "lat": 33.2550, "lon": 131.6500, "size": "Medium", "country": "JP", "anchor": False},
        {"name": "Tokushima", "lat": 34.0600, "lon": 134.5900, "size": "Medium", "country": "JP", "anchor": False},
        {"name": "Wakayama", "lat": 34.2150, "lon": 135.1450, "size": "Medium", "country": "JP", "anchor": False},
        {"name": "Himeji", "lat": 34.7750, "lon": 134.6400, "size": "Medium", "country": "JP", "anchor": False},
    ]
    return curated


# ---------------------------------------------------------------------------
# Load AIS Corpus & Build Res-8 Markov Graph
# ---------------------------------------------------------------------------
def load_horizon_miracle_data():
    print("Loading HORIZON MIRACLE 62-day AIS corpus...")
    t0 = time.perf_counter()
    files = sorted(glob.glob(SAMPLE_GLOB))
    all_pings: List[Tuple[str, float, float, float, float, float]] = []
    for path in files:
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row.get("IMO", "").strip() != TARGET_IMO:
                    continue
                all_pings.append((
                    row["DateTime"].strip(),
                    float(row["LAT"]),
                    float(row["LON"]),
                    float(row["SOG"]),
                    float(row["COG"]),
                    float(row.get("Heading") or row["COG"]),
                ))
    all_pings.sort(key=lambda r: r[0])
    print(f"  Loaded {len(all_pings):,} pings from {len(files)} daily CSVs in {(time.perf_counter()-t0):.2f}s")

    # Build directed Res-8 Markov transition tables (1st & 2nd order)
    print("Training H3 Res-8 directional Markov model (62 days)...")
    t1 = time.perf_counter()
    t1_counts: Dict[str, Counter] = defaultdict(Counter)
    t2_counts: Dict[Tuple[str, str], Counter] = defaultdict(Counter)
    cell_hops_dt: List[float] = []

    prev_cell: Optional[str] = None
    prev2_cell: Optional[str] = None
    prev_dt: Optional[datetime] = None
    for dt_s, lat, lon, sog, cog, hdg in all_pings:
        dt = parse_utc(dt_s)
        c8 = h3.latlng_to_cell(lat, lon, 8)
        if sog < 2.0:
            # Break trajectory across port stays so dwell doesn't pollute underway hops
            prev_cell = None
            prev2_cell = None
            prev_dt = dt
            continue
        if prev_dt is not None and (dt - prev_dt).total_seconds() > 900:
            prev_cell = None
            prev2_cell = None
        if prev_cell is not None and c8 != prev_cell:
            t1_counts[prev_cell][c8] += 1
            if prev2_cell is not None and prev2_cell != prev_cell:
                t2_counts[(prev2_cell, prev_cell)][c8] += 1
            if prev_dt is not None:
                delta_min = (dt - prev_dt).total_seconds() / 60.0
                if 0.2 <= delta_min <= 10.0:
                    cell_hops_dt.append(delta_min)
            prev2_cell = prev_cell
            prev_cell = c8
            prev_dt = dt
        elif prev_cell is None:
            prev_cell = c8
            prev_dt = dt

    median_hop_min = statistics.median(cell_hops_dt) if cell_hops_dt else 1.55
    print(
        f"  Markov trained: {len(t1_counts):,} 1st-order states, {len(t2_counts):,} 2nd-order states, "
        f"median hop = {median_hop_min:.2f} min ({(time.perf_counter()-t1):.2f}s)"
    )

    # Extract target Busan -> Osaka voyage
    voyage: List[Dict[str, Any]] = []
    prev_c8: Optional[str] = None
    last_distinct_c8: Optional[str] = None
    for dt_s, lat, lon, sog, cog, hdg in all_pings:
        if not (VOYAGE_START_UTC <= dt_s <= VOYAGE_END_UTC):
            continue
        dt = parse_utc(dt_s)
        c8 = h3.latlng_to_cell(lat, lon, 8)
        if prev_c8 is not None and c8 != prev_c8:
            last_distinct_c8 = prev_c8
        voyage.append({
            "t": dt_s,
            "ep": int(dt.timestamp()),
            "lat": round(lat, 5),
            "lon": round(lon, 5),
            "sog": round(sog, 2),
            "cog": round(cog % 360.0, 1),
            "hdg": round(hdg % 360.0, 1),
            "c8": c8,
            "prev_c8": last_distinct_c8 or c8,
        })
        prev_c8 = c8

    print(f"  Target voyage (Busan -> Osaka): {len(voyage)} pings ({voyage[0]['t']} -> {voyage[-1]['t']})")
    return voyage, t1_counts, t2_counts, median_hop_min


# ---------------------------------------------------------------------------
# Compact Corridor H3 Universe Builder
# ---------------------------------------------------------------------------
def build_corridor_universe(
    voyage: List[Dict[str, Any]],
    land_mask: LandMask,
    t1_counts: Dict[str, Counter],
    t2_counts: Dict[Tuple[str, str], Counter],
):
    print("Building compact multi-resolution H3 corridor universe (Res 8/7/6/5)...")
    t0 = time.perf_counter()

    # Collect unique visited cells per resolution along the voyage
    # Add slightly wider disks at Res 8/7/6/5 so DR + lateral diffusion stays inside universe
    radii = {8: 8, 7: 7, 6: 5, 5: 3}
    sets: Dict[int, Set[str]] = {r: set() for r in (8, 7, 6, 5)}

    for r in (8, 7, 6, 5):
        visited = {h3.cell_to_parent(p["c8"], r) if r < 8 else p["c8"] for p in voyage}
        k = radii[r]
        for c in visited:
            for n in h3.grid_disk(c, k):
                sets[r].add(n)

    # Also ensure every parent of a Res-8/7/6 cell is included in the coarser universe
    for c8 in list(sets[8]):
        sets[7].add(h3.cell_to_parent(c8, 7))
    for c7 in list(sets[7]):
        sets[6].add(h3.cell_to_parent(c7, 6))
    for c6 in list(sets[6]):
        sets[5].add(h3.cell_to_parent(c6, 5))

    # Build integer-indexed tables per resolution (super fast & compact in JSON/JS)
    cells_sorted: Dict[int, List[str]] = {}
    id_to_idx: Dict[int, Dict[str, int]] = {}
    meta: Dict[int, Dict[str, Any]] = {}

    for r in (5, 6, 7, 8):
        arr = sorted(sets[r])
        cells_sorted[r] = arr
        idx_map = {c: i for i, c in enumerate(arr)}
        id_to_idx[r] = idx_map

        lats: List[float] = []
        lons: List[float] = []
        is_land_list: List[int] = []
        verts_q: List[List[int]] = []  # 12 ints: [lat_i, lon_i] * 6 in 1e-5 deg
        parent_idx: List[int] = []

        for c in arr:
            clat, clon = h3.cell_to_latlng(c)
            boundary = h3.cell_to_boundary(c)
            # Determine land mask: centroid on land OR majority of corners on land
            c_on_land = land_mask.is_land(clat, clon)
            corner_land = sum(1 for (bl, bo) in boundary if land_mask.is_land(bl, bo))
            masked = 1 if (c_on_land or corner_land >= 4) else 0
            # Keep coastal cells where centroid is land-adjacent water cleanly unmasked
            if not c_on_land and corner_land < 5:
                masked = 0

            lats.append(round(clat, 4))
            lons.append(round(clon, 4))
            is_land_list.append(masked)
            flat_v: List[int] = []
            for (bl, bo) in boundary:
                flat_v.append(int(round(bl * VERTEX_SCALE)))
                flat_v.append(int(round(bo * VERTEX_SCALE)))
            verts_q.append(flat_v)
            if r > 5:
                p_cell = h3.cell_to_parent(c, r - 1)
                parent_idx.append(id_to_idx[r - 1][p_cell])

        meta[r] = {
            "cells": arr,
            "lats": lats,
            "lons": lons,
            "land": is_land_list,
            "verts": verts_q,
            "parent": parent_idx if r > 5 else [],
        }

    # Precompute Res-8 water neighbor adjacency + compact Markov transitions (by integer idx)
    idx8 = id_to_idx[8]
    land8 = meta[8]["land"]
    nbrs8: List[List[int]] = []
    for c in cells_sorted[8]:
        ns = []
        for nb in h3.grid_disk(c, 1):
            if nb == c:
                continue
            ni = idx8.get(nb)
            if ni is not None and land8[ni] == 0:
                ns.append(ni)
        nbrs8.append(ns)

    mk1: Dict[str, List[List[float]]] = {}  # str(src_idx) -> [[dst_idx, prob], ...]
    support8: List[int] = [0] * len(cells_sorted[8])
    for src, cnt in t1_counts.items():
        si = idx8.get(src)
        if si is None:
            continue
        tot = sum(cnt.values())
        support8[si] = tot
        pairs = []
        for dst, v in cnt.most_common():
            di = idx8.get(dst)
            if di is not None:
                pairs.append([di, round(v / tot, 5)])
        if pairs:
            # Renormalize if any dst fell outside universe
            ps = sum(x[1] for x in pairs)
            if ps > 0:
                for x in pairs:
                    x[1] = round(x[1] / ps, 5)
            mk1[str(si)] = pairs

    mk2: Dict[str, List[List[float]]] = {}  # "prev,cur" -> [[dst_idx, prob], ...]
    for (p_src, c_src), cnt in t2_counts.items():
        pi = idx8.get(p_src)
        ci = idx8.get(c_src)
        if pi is None or ci is None:
            continue
        tot = sum(cnt.values())
        pairs = []
        for dst, v in cnt.most_common():
            di = idx8.get(dst)
            if di is not None:
                pairs.append([di, round(v / tot, 5)])
        if pairs:
            ps = sum(x[1] for x in pairs)
            if ps > 0:
                for x in pairs:
                    x[1] = round(x[1] / ps, 5)
            mk2[f"{pi},{ci}"] = pairs

    # Double-check water counts
    for r in (8, 7, 6, 5):
        n_tot = len(meta[r]["cells"])
        n_land = sum(meta[r]["land"])
        print(f"  Res {r}: {n_tot:,} cells ({n_tot - n_land:,} water, {n_land:,} land-masked)")
    print(f"  Universe built in {(time.perf_counter()-t0):.2f}s | mk1={len(mk1):,}, mk2={len(mk2):,}")
    return meta, id_to_idx, nbrs8, mk1, mk2, support8


# ---------------------------------------------------------------------------
# Hybrid Cone Forecast Engine (Python Reference — Mirrored Exactly in JS)
# ---------------------------------------------------------------------------
def extract_outer_contour_edges(
    cell_indices: List[int],
    verts_list: List[List[int]],
) -> List[List[float]]:
    """
    Exact undirected shared-edge cancellation on quantized H3 vertices.
    Returns flat segments [[lat1, lon1, lat2, lon2], ...] for exterior boundary only.
    """
    edge_counts: Dict[Tuple[int, int, int, int], int] = {}
    for ci in cell_indices:
        v = verts_list[ci]
        for k in range(6):
            la1, lo1 = v[k * 2], v[k * 2 + 1]
            nk = (k + 1) % 6
            la2, lo2 = v[nk * 2], v[nk * 2 + 1]
            if (la1, lo1) <= (la2, lo2):
                ek = (la1, lo1, la2, lo2)
            else:
                ek = (la2, lo2, la1, lo1)
            edge_counts[ek] = edge_counts.get(ek, 0) + 1
    out: List[List[float]] = []
    for (la1, lo1, la2, lo2), cnt in edge_counts.items():
        if cnt == 1:
            out.append([la1 / VERTEX_SCALE, lo1 / VERTEX_SCALE, la2 / VERTEX_SCALE, lo2 / VERTEX_SCALE])
    return out


class HybridConeEngine:
    def __init__(self, meta, nbrs8, mk1, mk2, support8, median_hop_min: float):
        self.meta = meta
        self.nbrs8 = nbrs8
        self.mk1 = mk1
        self.mk2 = mk2
        self.support8 = support8
        self.median_hop_min = median_hop_min
        # Fast integer-keyed markov lookup
        self.mk1_i: Dict[int, List[Tuple[int, float]]] = {
            int(k): [(int(a), float(b)) for a, b in v] for k, v in mk1.items()
        }
        self.mk2_i: Dict[Tuple[int, int], List[Tuple[int, float]]] = {}
        for k, v in mk2.items():
            a_s, b_s = k.split(",")
            self.mk2_i[(int(a_s), int(b_s))] = [(int(a), float(b)) for a, b in v]

        # Precompute parent chains
        self.p8_to_7 = meta[8]["parent"]
        self.p7_to_6 = meta[7]["parent"]
        self.p6_to_5 = meta[6]["parent"]

        # Precompute grid bucket spatial lookup for DR scoring
        self.dr_grid: Dict[int, Dict[Tuple[int, int], List[int]]] = {}
        self.dr_step = {8: 0.08, 7: 0.16, 6: 0.32, 5: 0.60}
        for r in (8, 7, 6, 5):
            st = self.dr_step[r]
            g: Dict[Tuple[int, int], List[int]] = defaultdict(list)
            lats = meta[r]["lats"]
            lons = meta[r]["lons"]
            for i in range(len(lats)):
                g[(int(math.floor(lons[i] / st)), int(math.floor(lats[i] / st)))].append(i)
            self.dr_grid[r] = g

    def _parent_at(self, idx8: int, target_res: int) -> int:
        if target_res == 8:
            return idx8
        i7 = self.p8_to_7[idx8]
        if target_res == 7:
            return i7
        i6 = self.p7_to_6[i7]
        if target_res == 6:
            return i6
        return self.p6_to_5[i6]

    def _step_markov_r8(
        self,
        start_idx8: int,
        prev_idx8: int,
        n_steps: int,
        spread_frac: float = 0.06,
    ) -> Dict[int, float]:
        """Forward propagate directed 2nd-order Res-8 Markov state (prev, cur) -> (cur, next).
        Using directed pairs prevents outbound/inbound lane oscillation (backward drift)."""
        state_dist: Dict[Tuple[int, int], float] = {(prev_idx8, start_idx8): 1.0}
        for _ in range(n_steps):
            next_states: Dict[Tuple[int, int], float] = {}
            for (pc, cc), mass in state_dist.items():
                if mass < 0.0005:
                    continue
                tr = self.mk2_i.get((pc, cc))
                if not tr:
                    tr1 = self.mk1_i.get(cc)
                    if tr1:
                        # Exclude immediate reversal back to pc when falling back to 1st order
                        fwd = [(d, p) for d, p in tr1 if d != pc]
                        if fwd:
                            s = sum(p for _, p in fwd)
                            tr = [(d, p / s) for d, p in fwd] if s > 0 else fwd
                if tr:
                    main_mass = mass * (1.0 - spread_frac)
                    for di, p in tr:
                        sk = (cc, di)
                        next_states[sk] = next_states.get(sk, 0.0) + main_mass * p
                    # Gentle forward/lateral water diffusion (exclude immediate backward reversal pc)
                    nbs = [ni for ni in self.nbrs8[cc] if ni != pc]
                    if nbs:
                        share = (mass * spread_frac) / len(nbs)
                        for ni in nbs:
                            sk = (cc, ni)
                            next_states[sk] = next_states.get(sk, 0.0) + share
                    else:
                        sk = (pc, cc)
                        next_states[sk] = next_states.get(sk, 0.0) + mass * spread_frac
                else:
                    nbs = [ni for ni in self.nbrs8[cc] if ni != pc]
                    if nbs:
                        share = mass / len(nbs)
                        for ni in nbs:
                            sk = (cc, ni)
                            next_states[sk] = next_states.get(sk, 0.0) + share
                    else:
                        sk = (pc, cc)
                        next_states[sk] = next_states.get(sk, 0.0) + mass

            if len(next_states) > 400:
                items = sorted(next_states.items(), key=lambda x: x[1], reverse=True)[:300]
                tot = sum(v for _, v in items)
                state_dist = {k: v / tot for k, v in items} if tot > 0 else dict(items)
            else:
                tot = sum(next_states.values())
                state_dist = {k: v / tot for k, v in next_states.items()} if tot > 0 else next_states

        # Marginalize (prev, cur) -> cur cell distribution
        out: Dict[int, float] = {}
        for (_, cc), mass in state_dist.items():
            out[cc] = out.get(cc, 0.0) + mass
        return out

    def _compute_dr(
        self,
        lat: float,
        lon: float,
        sog: float,
        cog: float,
        t_min: float,
        target_res: int,
    ) -> Dict[int, float]:
        eff_sog = max(sog, 3.0)
        d_nm = eff_sog * (t_min / 60.0)
        pred_lat, pred_lon = dest_point(lat, lon, cog, d_nm)

        # Calibrated along-track & cross-track uncertainty (NM)
        sigma_along = max(0.60, 0.16 * d_nm + 0.14 * math.sqrt(t_min))
        sigma_cross = max(0.50, 0.24 * d_nm + 0.18 * math.sqrt(t_min))
        max_r_nm = max(sigma_along, sigma_cross) * 3.1

        cos_lat = math.cos(math.radians(pred_lat))
        rad_cog = math.radians(cog)
        sin_c, cos_c = math.sin(rad_cog), math.cos(rad_cog)

        st = self.dr_step[target_res]
        dlat_max = max_r_nm / 60.0
        dlon_max = max_r_nm / (60.0 * max(0.2, cos_lat))
        ix0 = int(math.floor((pred_lon - dlon_max) / st))
        ix1 = int(math.floor((pred_lon + dlon_max) / st))
        iy0 = int(math.floor((pred_lat - dlat_max) / st))
        iy1 = int(math.floor((pred_lat + dlat_max) / st))

        grid = self.dr_grid[target_res]
        lats = self.meta[target_res]["lats"]
        lons = self.meta[target_res]["lons"]
        inv_2sa2 = 0.5 / (sigma_along * sigma_along)
        inv_2sc2 = 0.5 / (sigma_cross * sigma_cross)

        raw: Dict[int, float] = {}
        seen: Set[int] = set()
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                cands = grid.get((ix, iy))
                if not cands:
                    continue
                for ci in cands:
                    if ci in seen:
                        continue
                    seen.add(ci)
                    dn = (lats[ci] - pred_lat) * 60.0
                    de = (lons[ci] - pred_lon) * 60.0 * cos_lat
                    along = de * sin_c + dn * cos_c
                    cross = de * cos_c - dn * sin_c
                    q = along * along * inv_2sa2 + cross * cross * inv_2sc2
                    if q <= 5.0:
                        w = math.exp(-q)
                        if w > 0.002:
                            raw[ci] = w

        tot = sum(raw.values())
        if tot <= 0:
            return {}
        return {k: v / tot for k, v in raw.items()}

    def compute_horizon(
        self,
        lat: float,
        lon: float,
        sog: float,
        cog: float,
        c8_idx: int,
        prev_c8_idx: int,
        t_min: float,
        target_res: int,
        alpha_max: float = DEFAULT_ALPHA_MAX,
        tau_min: float = DEFAULT_TAU_MIN,
        with_contours: bool = True,
    ) -> Dict[str, Any]:
        # 1) Dead reckoning
        t0 = time.perf_counter()
        p_dr = self._compute_dr(lat, lon, sog, cog, t_min, target_res)
        t1 = time.perf_counter()

        # 2) Markov Res-8 propagation
        eff_sog = max(sog, 3.0)
        d_nm = eff_sog * (t_min / 60.0)
        n_steps = max(1, int(round(d_nm / HOP_DIST_NM_RES8)))
        p_mk8 = self._step_markov_r8(c8_idx, prev_c8_idx, n_steps)
        t2 = time.perf_counter()

        # 3) cellToParent rollup
        if target_res == 8:
            p_mk = p_mk8
        else:
            p_mk = {}
            for ci8, mass in p_mk8.items():
                pi = self._parent_at(ci8, target_res)
                p_mk[pi] = p_mk.get(pi, 0.0) + mass
        t3 = time.perf_counter()

        # 4) Blend + coastal land mask + renormalize
        support = self.support8[c8_idx]
        support_factor = min(1.0, support / 5.0)
        alpha = alpha_max * (1.0 - math.exp(-t_min / tau_min)) * support_factor

        all_keys = set(p_dr.keys()) | set(p_mk.keys())
        land_arr = self.meta[target_res]["land"]
        water_p: Dict[int, float] = {}
        masked_cells: List[int] = []
        land_spill = 0.0
        for ci in all_keys:
            val = (1.0 - alpha) * p_dr.get(ci, 0.0) + alpha * p_mk.get(ci, 0.0)
            if val <= 1e-6:
                continue
            if land_arr[ci] == 1:
                land_spill += val
                masked_cells.append(ci)
            else:
                water_p[ci] = val

        w_tot = sum(water_p.values())
        if w_tot > 0:
            water_p = {k: v / w_tot for k, v in water_p.items()}
        t4 = time.perf_counter()

        # 5) Sort descending -> 50% & 90% contours + centroid
        sorted_cells = sorted(water_p.items(), key=lambda x: x[1], reverse=True)
        set50: List[int] = []
        set90: List[int] = []
        cum = 0.0
        for ci, p in sorted_cells:
            if cum < 0.50:
                set50.append(ci)
            if cum < 0.90:
                set90.append(ci)
            cum += p

        lats = self.meta[target_res]["lats"]
        lons = self.meta[target_res]["lons"]
        c_lat = sum(lats[ci] * p for ci, p in sorted_cells)
        c_lon = sum(lons[ci] * p for ci, p in sorted_cells)
        # 90% spread radius (NM) from centroid
        max_spread_nm = 0.0
        if set90:
            for ci in set90:
                d = haversine_nm(c_lat, c_lon, lats[ci], lons[ci])
                if d > max_spread_nm:
                    max_spread_nm = d

        edges50: List[List[float]] = []
        edges90: List[List[float]] = []
        if with_contours:
            verts = self.meta[target_res]["verts"]
            edges50 = extract_outer_contour_edges(set50, verts)
            edges90 = extract_outer_contour_edges(set90, verts)
        t5 = time.perf_counter()

        return {
            "res": target_res,
            "t_min": t_min,
            "alpha": round(alpha, 4),
            "support": support,
            "land_spill": round(land_spill, 4),
            "n_water": len(sorted_cells),
            "n_masked": len(masked_cells),
            "n_50": len(set50),
            "n_90": len(set90),
            "c_lat": round(c_lat, 4),
            "c_lon": round(c_lon, 4),
            "spread_nm": round(max_spread_nm, 2),
            "p_sum": round(sum(water_p.values()), 6),
            "cells": [
                [ci, round(p_dr.get(ci, 0.0), 5), round(p_mk.get(ci, 0.0), 5), round(p, 5)]
                for ci, p in sorted_cells
                if p >= 0.0005
            ],
            "set50": set50,
            "set90": set90,
            "masked": masked_cells[:80],
            "edges50": edges50,
            "edges90": edges90,
            "timings_ms": {
                "dr": (t1 - t0) * 1000.0,
                "markov": (t2 - t1) * 1000.0,
                "rollup": (t3 - t2) * 1000.0,
                "mask": (t4 - t3) * 1000.0,
                "contour": (t5 - t4) * 1000.0,
                "total": (t5 - t0) * 1000.0,
            },
        }


def find_ping_near_offset(voyage: List[Dict[str, Any]], start_idx: int, target_min: float) -> Optional[int]:
    t_target = voyage[start_idx]["ep"] + target_min * 60.0
    best_i = None
    best_d = float("inf")
    for i in range(start_idx, len(voyage)):
        d = abs(voyage[i]["ep"] - t_target)
        if d < best_d:
            best_d = d
            best_i = i
        elif voyage[i]["ep"] > t_target + 300:
            break
    if best_i is not None and best_d <= 360:
        return best_i
    return None


def pct(vals: List[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1))))
    return round(s[idx], 3)


def main():
    t_build_start = time.perf_counter()
    mask_rings, render_rings = load_coastlines()
    land_mask = LandMask(mask_rings)
    ports = load_reference_ports()
    voyage, t1_counts, t2_counts, median_hop_min = load_horizon_miracle_data()
    meta, id_to_idx, nbrs8, mk1, mk2, support8 = build_corridor_universe(
        voyage, land_mask, t1_counts, t2_counts
    )

    # Map voyage pings to integer indices
    idx8 = id_to_idx[8]
    for i, p in enumerate(voyage):
        p["i"] = i
        p["i8"] = idx8[p["c8"]]
        p["pi8"] = idx8[p["prev_c8"]]
        p["i7"] = meta[8]["parent"][p["i8"]]
        p["i6"] = meta[7]["parent"][p["i7"]]
        p["i5"] = meta[6]["parent"][p["i6"]]

    engine = HybridConeEngine(meta, nbrs8, mk1, mk2, support8, median_hop_min)

    # Identify all eligible moving track points with >= 180 min of remaining voyage
    t_end_ep = voyage[-1]["ep"]
    eligible_indices = [
        i for i, p in enumerate(voyage)
        if p["sog"] >= 5.0 and (t_end_ep - p["ep"]) >= MAX_HORIZON_MIN * 60
    ]
    print(f"Running full 3-bucket cone analysis across ALL {len(eligible_indices)} eligible track points...")

    stage_totals = defaultdict(list)
    bucket_totals = defaultdict(list)
    point_totals: List[float] = []
    containment: Dict[str, Dict[str, int]] = {
        b: {"total": 0, "in50": 0, "in90": 0, "in_water": 0}
        for b, _, _ in HORIZONS
    }
    per_point_summary: List[List[float]] = []  # [ping_idx, total_ms, hit50_mask, hit90_mask, land_spill_180]

    for idx_pos, pi in enumerate(eligible_indices):
        p = voyage[pi]
        pt_ms = 0.0
        pt_stages = defaultdict(float)
        hit50_bits = 0
        hit90_bits = 0
        spill_180 = 0.0

        for b_idx, (bkey, t_min, res) in enumerate(HORIZONS):
            out = engine.compute_horizon(
                p["lat"], p["lon"], p["sog"], p["cog"],
                p["i8"], p["pi8"], t_min, res,
                with_contours=True,
            )
            tm = out["timings_ms"]
            pt_ms += tm["total"]
            bucket_totals[bkey].append(tm["total"])
            for sk in ("dr", "markov", "rollup", "mask", "contour"):
                pt_stages[sk] += tm[sk]
            if bkey == "b3b":
                spill_180 = out["land_spill"]

            # Historical containment check against held-out real ping at +t_min
            actual_i = find_ping_near_offset(voyage, pi, t_min)
            if actual_i is not None:
                ap = voyage[actual_i]
                actual_cell_idx = ap[f"i{res}"]
                s50 = set(out["set50"])
                s90 = set(out["set90"])
                containment[bkey]["total"] += 1
                if actual_cell_idx in s50:
                    containment[bkey]["in50"] += 1
                    hit50_bits |= (1 << b_idx)
                if actual_cell_idx in s90:
                    containment[bkey]["in90"] += 1
                    hit90_bits |= (1 << b_idx)
                if meta[res]["land"][actual_cell_idx] == 0:
                    containment[bkey]["in_water"] += 1

        point_totals.append(pt_ms)
        for sk in ("dr", "markov", "rollup", "mask", "contour"):
            stage_totals[sk].append(pt_stages[sk])
        per_point_summary.append([pi, round(pt_ms, 2), hit50_bits, hit90_bits, round(spill_180, 3)])

    # Select 5 distinct, iconic gap scenarios along the Busan -> Osaka route
    scenario_targets = [
        ("S1", "Busan Harbor Departure", "Leaving Busan coast into Korea Strait", 0.05, "Coastal Departure"),
        ("S2", "Korea Strait Open Water", "Open crossing — classic widening cone", 0.22, "Open Strait"),
        ("S3", "Kanmon Strait Chokepoint", "Narrow strait bend — Markov & land-mask test", 0.42, "Chokepoint"),
        ("S4", "Suo-Nada Basin (West Seto)", "Inland sea approach toward island clusters", 0.65, "Inland Basin"),
        ("S5", "Bisan / Seto Archipelago", "Dense islands entering eastern Seto Sea", 0.90, "Archipelago"),
    ]
    scenarios: List[Dict[str, Any]] = []
    for sid, title, desc, frac, tag in scenario_targets:
        el_pos = min(len(eligible_indices) - 1, max(0, int(round(frac * (len(eligible_indices) - 1)))))
        pi = eligible_indices[el_pos]
        p = voyage[pi]
        # Precompute full 5-horizon cache for this scenario
        cache: Dict[str, Any] = {}
        t_cache0 = time.perf_counter()
        for bkey, t_min, res in HORIZONS:
            h_out = engine.compute_horizon(
                p["lat"], p["lon"], p["sog"], p["cog"],
                p["i8"], p["pi8"], t_min, res,
                with_contours=True,
            )
            # Check actual re-acquisition ping containment
            act_i = find_ping_near_offset(voyage, pi, t_min)
            if act_i is not None:
                ap = voyage[act_i]
                ac_idx = ap[f"i{res}"]
                h_out["actual"] = {
                    "pi": act_i,
                    "t": ap["t"],
                    "lat": ap["lat"],
                    "lon": ap["lon"],
                    "sog": ap["sog"],
                    "in50": ac_idx in set(h_out["set50"]),
                    "in90": ac_idx in set(h_out["set90"]),
                }
            # Trim internal sets to keep JSON tight; UI checks containment or derives from cells
            del h_out["set50"]
            del h_out["set90"]
            cache[bkey] = h_out
        cache_ms = (time.perf_counter() - t_cache0) * 1000.0
        scenarios.append({
            "id": sid,
            "title": title,
            "desc": desc,
            "tag": tag,
            "ping_idx": pi,
            "t": p["t"],
            "lat": p["lat"],
            "lon": p["lon"],
            "sog": p["sog"],
            "cog": p["cog"],
            "cache_ms": round(cache_ms, 2),
            "horizons": cache,
        })

    # Compile comprehensive benchmark summary
    mean_pt = statistics.mean(point_totals)
    bench = {
        "vessel": "HORIZON MIRACLE",
        "imo": TARGET_IMO,
        "voyage": "Busan -> Osaka",
        "voyage_pings": len(voyage),
        "eligible_points": len(eligible_indices),
        "eligible_range": [eligible_indices[0], eligible_indices[-1]],
        "horizons": [{"key": k, "t_min": t, "res": r} for k, t, r in HORIZONS],
        "python_per_point_ms": {
            "mean": round(mean_pt, 3),
            "p50": pct(point_totals, 50),
            "p95": pct(point_totals, 95),
            "p99": pct(point_totals, 99),
            "max": round(max(point_totals), 3),
            "total_all_points_s": round(sum(point_totals) / 1000.0, 2),
        },
        "python_by_stage_mean_ms": {
            sk: round(statistics.mean(vals), 3) for sk, vals in stage_totals.items()
        },
        "python_by_bucket_mean_ms": {
            bk: round(statistics.mean(vals), 3) for bk, vals in bucket_totals.items()
        },
        "fleet_projection_1core_s": {
            "100_vessels_1pt": round((100 * mean_pt) / 1000.0, 2),
            "1000_vessels_1pt": round((1000 * mean_pt) / 1000.0, 2),
            "10000_vessels_1pt": round((10000 * mean_pt) / 1000.0, 2),
        },
        "containment": {
            bk: {
                "n": d["total"],
                "in50_pct": round(100.0 * d["in50"] / max(1, d["total"]), 1),
                "in90_pct": round(100.0 * d["in90"] / max(1, d["total"]), 1),
                "water_pct": round(100.0 * d["in_water"] / max(1, d["total"]), 1),
            }
            for bk, d in containment.items()
        },
        "per_point_summary": per_point_summary,
        "scenarios_summary": [
            {
                "id": s["id"],
                "title": s["title"],
                "ping_idx": s["ping_idx"],
                "t": s["t"],
                "lat": s["lat"],
                "lon": s["lon"],
                "sog": s["sog"],
                "cog": s["cog"],
                "cache_ms": s["cache_ms"],
                "hit90": {bk: s["horizons"][bk].get("actual", {}).get("in90") for bk, _, _ in HORIZONS},
            }
            for s in scenarios
        ],
        "build_time_s": round(time.perf_counter() - t_build_start, 2),
    }

    with open(OUT_BENCH, "w", encoding="utf-8") as f:
        json.dump(bench, f, indent=2)

    print("\n=== PYTHON FULL-VOYAGE BENCHMARK ===")
    print(f"  Eligible points analyzed: {len(eligible_indices)} / {len(voyage)} pings")
    print(f"  Per-point (5 horizons w/ contours): mean={bench['python_per_point_ms']['mean']} ms | "
          f"p50={bench['python_per_point_ms']['p50']} ms | p95={bench['python_per_point_ms']['p95']} ms | "
          f"max={bench['python_per_point_ms']['max']} ms")
    print(f"  Stage breakdown (mean ms): {bench['python_by_stage_mean_ms']}")
    print(f"  Bucket breakdown (mean ms): {bench['python_by_bucket_mean_ms']}")
    print(f"  Containment across entire voyage:")
    for bk, cd in bench["containment"].items():
        print(f"    {bk}: n={cd['n']} | 50%={cd['in50_pct']}% | 90%={cd['in90_pct']}% | on_water={cd['water_pct']}%")
    print(f"  1-core fleet sweep (1pt/vessel): 100={bench['fleet_projection_1core_s']['100_vessels_1pt']}s | "
          f"1000={bench['fleet_projection_1core_s']['1000_vessels_1pt']}s | "
          f"10000={bench['fleet_projection_1core_s']['10000_vessels_1pt']}s")

    # Assemble standalone JSON payload for HTML injection
    payload = {
        "meta": {
            "vessel": "HORIZON MIRACLE",
            "imo": TARGET_IMO,
            "voyage": "Busan → Osaka",
            "bbox": list(BBOX),
            "median_hop_min": round(median_hop_min, 3),
            "hop_dist_nm": HOP_DIST_NM_RES8,
            "default_alpha_max": DEFAULT_ALPHA_MAX,
            "default_tau_min": DEFAULT_TAU_MIN,
            "vertex_scale": VERTEX_SCALE,
            "horizons": [{"key": k, "t_min": t, "res": r} for k, t, r in HORIZONS],
            "eligible_indices": eligible_indices,
        },
        "land_rings": render_rings,
        "ports": ports,
        "voyage": [
            [p["t"], p["ep"], p["lat"], p["lon"], p["sog"], p["cog"], p["i8"], p["pi8"], p["i7"], p["i6"], p["i5"]]
            for p in voyage
        ],
        "h3": {
            "8": meta[8],
            "7": meta[7],
            "6": meta[6],
            "5": meta[5],
        },
        "nbrs8": nbrs8,
        "mk1": mk1,
        "mk2": mk2,
        "support8": support8,
        "scenarios": scenarios,
        "benchmark": {
            k: v for k, v in bench.items() if k != "scenarios_summary"
        },
    }

    payload_json = json.dumps(payload, separators=(",", ":"))
    print(f"\nEmbedded JSON payload size: {len(payload_json) / 1024 / 1024:.2f} MB")

    with open(TEMPLATE_PATH, encoding="utf-8") as f:
        tpl = f.read()
    html = tpl.replace("__AIS_GAP_PAYLOAD__", payload_json)
    with open(OUT_HTML, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Wrote standalone webpage: {OUT_HTML} ({os.path.getsize(OUT_HTML) / 1024 / 1024:.2f} MB)")
    print(f"Wrote benchmark report:   {OUT_BENCH}")


if __name__ == "__main__":
    main()
