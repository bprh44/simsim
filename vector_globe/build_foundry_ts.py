#!/usr/bin/env python3
"""Build zero-import, strict-CSP TypeScript geography modules for Foundry Workshop.

Converts WGS-84 GeoJSON vector layers ([lon, lat]) into Leaflet/Foundry [lat, lon][]
rings with optional bounding-box clipping (Sutherland-Hodgman for polygons,
Liang-Barsky for polylines) and iterative Douglas-Peucker simplification.

Example (East Asia drop-in upgrade):
    python vector_globe/build_foundry_ts.py \\
      --region-prefix EAST_ASIA \\
      --land-geojson vector_globe/gshhg_highres/gshhs_h_L1_global.geojson \\
      --bathy-200 vector_globe/natural_earth_10m/ne_10m_bathymetry_K_200.geojson \\
      --bathy-1000 vector_globe/natural_earth_10m/ne_10m_bathymetry_J_1000.geojson \\
      --shipping-lanes vector_globe/shipping_lanes/shipping_lanes_global.geojson \\
      --bbox 20,46,115,146 \\
      --land-tolerance 0.006 --bathy-tolerance 0.03 --lane-tolerance 0.01 \\
      --min-ring-area 0.0005 \\
      --out vector_globe/foundry_ts/eastAsiaGeography.ts
"""

from __future__ import annotations

import argparse
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

Point = tuple[float, float]  # (lon, lat) internal
BBox = tuple[float, float, float, float]  # (min_lon, min_lat, max_lon, max_lat)


def _signed_area(pts: list[Point]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]
        s += x1 * y2 - x2 * y1
    return 0.5 * s


def _clean_num(v: float, precision: int) -> float:
    r = round(v, precision)
    return 0.0 if r == 0.0 else r


def _clip_polygon_rect(pts: list[Point], bbox: BBox) -> list[Point]:
    """Sutherland-Hodgman clip closed polygon ring (lon, lat) to bbox."""
    minx, miny, maxx, maxy = bbox
    if not pts:
        return []
    poly = pts[:-1] if len(pts) > 1 and pts[0] == pts[-1] else list(pts)
    if len(poly) < 3:
        return []

    pminx = min(p[0] for p in poly)
    pmaxx = max(p[0] for p in poly)
    pminy = min(p[1] for p in poly)
    pmaxy = max(p[1] for p in poly)
    if pmaxx < minx or pminx > maxx or pmaxy < miny or pminy > maxy:
        return []
    if pminx >= minx and pmaxx <= maxx and pminy >= miny and pmaxy <= maxy:
        out_fast = list(poly)
        out_fast.append(out_fast[0])
        return out_fast

    def clip_edge(vertices: list[Point], inside, intersect) -> list[Point]:
        if not vertices:
            return []
        out: list[Point] = []
        prev = vertices[-1]
        prev_in = inside(prev)
        for curr in vertices:
            curr_in = inside(curr)
            if curr_in:
                if not prev_in:
                    out.append(intersect(prev, curr))
                out.append(curr)
            elif prev_in:
                out.append(intersect(prev, curr))
            prev = curr
            prev_in = curr_in
        return out

    def lerp_x(a: Point, b: Point, x_edge: float) -> Point:
        dx = b[0] - a[0]
        if dx == 0.0:
            return (x_edge, a[1])
        return (x_edge, a[1] + ((x_edge - a[0]) / dx) * (b[1] - a[1]))

    def lerp_y(a: Point, b: Point, y_edge: float) -> Point:
        dy = b[1] - a[1]
        if dy == 0.0:
            return (a[0], y_edge)
        return (a[0] + ((y_edge - a[1]) / dy) * (b[0] - a[0]), y_edge)

    poly = clip_edge(poly, lambda p: p[0] >= minx, lambda a, b: lerp_x(a, b, minx))
    poly = clip_edge(poly, lambda p: p[0] <= maxx, lambda a, b: lerp_x(a, b, maxx))
    poly = clip_edge(poly, lambda p: p[1] >= miny, lambda a, b: lerp_y(a, b, miny))
    poly = clip_edge(poly, lambda p: p[1] <= maxy, lambda a, b: lerp_y(a, b, maxy))
    if len(poly) < 3:
        return []

    cleaned: list[Point] = []
    for pt in poly:
        if not cleaned or pt != cleaned[-1]:
            cleaned.append(pt)
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1]:
        cleaned.pop()
    if len(cleaned) < 3:
        return []
    cleaned.append(cleaned[0])
    return cleaned


def _clip_segment_lb(a: Point, b: Point, bbox: BBox) -> tuple[Point, Point] | None:
    """Liang-Barsky line segment clip against bbox."""
    minx, miny, maxx, maxy = bbox
    x1, y1 = a
    x2, y2 = b
    dx = x2 - x1
    dy = y2 - y1
    t0, t1 = 0.0, 1.0

    for p, q in ((-dx, x1 - minx), (dx, maxx - x1), (-dy, y1 - miny), (dy, maxy - y1)):
        if p == 0.0:
            if q < 0.0:
                return None
        else:
            r = q / p
            if p < 0.0:
                if r > t1:
                    return None
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return None
                if r < t1:
                    t1 = r
    return ((x1 + t0 * dx, y1 + t0 * dy), (x1 + t1 * dx, y1 + t1 * dy))


def _clip_polyline_rect(pts: list[Point], bbox: BBox) -> list[list[Point]]:
    """Clip a polyline to bbox, returning one or more contiguous inside segments."""
    if len(pts) < 2:
        return []
    segments: list[list[Point]] = []
    current: list[Point] = []
    for i in range(len(pts) - 1):
        clipped = _clip_segment_lb(pts[i], pts[i + 1], bbox)
        if clipped is None:
            if len(current) >= 2:
                segments.append(current)
            current = []
            continue
        p0, p1 = clipped
        if not current:
            current = [p0, p1]
        elif current[-1] == p0:
            if p1 != current[-1]:
                current.append(p1)
        else:
            if len(current) >= 2:
                segments.append(current)
            current = [p0, p1]
    if len(current) >= 2:
        segments.append(current)
    return segments


def _perp_dist_sq(p: Point, a: Point, b: Point) -> float:
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    if dx == 0.0 and dy == 0.0:
        return (p[0] - a[0]) ** 2 + (p[1] - a[1]) ** 2
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)
    if t < 0.0:
        proj_x, proj_y = a
    elif t > 1.0:
        proj_x, proj_y = b
    else:
        proj_x = a[0] + t * dx
        proj_y = a[1] + t * dy
    return (p[0] - proj_x) ** 2 + (p[1] - proj_y) ** 2


def _dp_simplify_open(pts: list[Point], tol: float) -> list[Point]:
    """Iterative Douglas-Peucker simplification for open polylines."""
    n = len(pts)
    if n <= 2 or tol <= 0.0:
        return list(pts)
    tol_sq = tol * tol
    keep = bytearray(n)
    keep[0] = 1
    keep[n - 1] = 1
    stack: list[tuple[int, int]] = [(0, n - 1)]

    while stack:
        lo, hi = stack.pop()
        if hi - lo <= 1:
            continue
        a = pts[lo]
        b = pts[hi]
        max_d = -1.0
        idx = -1
        for i in range(lo + 1, hi):
            d = _perp_dist_sq(pts[i], a, b)
            if d > max_d:
                max_d = d
                idx = i
        if max_d > tol_sq and idx != -1:
            keep[idx] = 1
            stack.append((lo, idx))
            stack.append((idx, hi))

    return [pts[i] for i in range(n) if keep[i]]


def _dp_simplify_ring(pts: list[Point], tol: float) -> list[Point]:
    """Simplify a closed ring by splitting at the vertex farthest from index 0."""
    if not pts:
        return []
    open_pts = pts[:-1] if len(pts) > 1 and pts[0] == pts[-1] else list(pts)
    if len(open_pts) <= 3 or tol <= 0.0:
        res = list(open_pts)
        if res and res[0] != res[-1]:
            res.append(res[0])
        return res

    p0 = open_pts[0]
    far_idx = max(
        range(1, len(open_pts)),
        key=lambda i: (open_pts[i][0] - p0[0]) ** 2 + (open_pts[i][1] - p0[1]) ** 2,
    )
    h1 = _dp_simplify_open(open_pts[: far_idx + 1], tol)
    h2 = _dp_simplify_open(open_pts[far_idx:] + [p0], tol)
    merged = h1[:-1] + h2
    if len(merged) < 4:
        return []
    if merged[0] != merged[-1]:
        merged.append(merged[0])
    return merged


def _to_lat_lon_ring(pts: list[Point], precision: int, close_ring: bool) -> list[list[float]]:
    out: list[list[float]] = []
    for lon, lat in pts:
        rlat = _clean_num(max(-90.0, min(90.0, lat)), precision)
        rlon = _clean_num(max(-180.0, min(180.0, lon)), precision)
        if not out or (rlat != out[-1][0] or rlon != out[-1][1]):
            out.append([rlat, rlon])
    if close_ring:
        if len(out) >= 2 and out[0] != out[-1]:
            out.append(out[0])
        if len(out) < 4:
            return []
        distinct = {(p[0], p[1]) for p in out}
        if len(distinct) < 3:
            return []
    else:
        if len(out) < 2:
            return []
    return out


def _iter_polygon_outer_rings(geom: dict[str, Any]):
    gtype = geom.get("type")
    coords = geom.get("coordinates") or []
    if gtype == "Polygon":
        if coords:
            yield coords[0]
    elif gtype == "MultiPolygon":
        for poly in coords:
            if poly:
                yield poly[0]


def _iter_line_strings(geom: dict[str, Any]):
    gtype = geom.get("type")
    coords = geom.get("coordinates") or []
    if gtype == "LineString":
        yield coords
    elif gtype == "MultiLineString":
        for line in coords:
            yield line


def extract_polygon_rings(
    geojson_paths: list[Path],
    bbox: BBox | None,
    tolerance: float,
    precision: int,
    min_ring_area: float,
) -> list[list[list[float]]]:
    rings: list[list[list[float]]] = []
    for path in geojson_paths:
        with open(path, "r", encoding="utf-8") as fin:
            fc = json.load(fin)
        for feat in fc.get("features", []):
            geom = feat.get("geometry")
            if not geom:
                continue
            for raw_ring in _iter_polygon_outer_rings(geom):
                pts = [(float(c[0]), float(c[1])) for c in raw_ring if len(c) >= 2]
                if len(pts) < 4:
                    continue
                if bbox is not None:
                    pts = _clip_polygon_rect(pts, bbox)
                    if not pts:
                        continue
                if min_ring_area > 0.0 and abs(_signed_area(pts)) < min_ring_area:
                    continue
                simp = _dp_simplify_ring(pts, tolerance)
                if not simp:
                    continue
                if min_ring_area > 0.0 and abs(_signed_area(simp)) < min_ring_area:
                    continue
                lat_lon = _to_lat_lon_ring(simp, precision=precision, close_ring=True)
                if lat_lon:
                    rings.append(lat_lon)
    return rings


def extract_shipping_lanes(
    geojson_path: Path | None,
    bbox: BBox | None,
    tolerance: float,
    precision: int,
) -> list[dict[str, Any]]:
    if geojson_path is None:
        return []
    lanes: list[dict[str, Any]] = []
    with open(geojson_path, "r", encoding="utf-8") as fin:
        fc = json.load(fin)
    for feat in fc.get("features", []):
        geom = feat.get("geometry")
        if not geom:
            continue
        props = feat.get("properties") or {}
        tier = str(props.get("Type") or props.get("type") or props.get("tier") or "Major").strip()
        for raw_line in _iter_line_strings(geom):
            pts = [(float(c[0]), float(c[1])) for c in raw_line if len(c) >= 2]
            if len(pts) < 2:
                continue
            segs = _clip_polyline_rect(pts, bbox) if bbox is not None else [pts]
            for seg in segs:
                simp = _dp_simplify_open(seg, tolerance)
                lat_lon = _to_lat_lon_ring(simp, precision=precision, close_ring=False)
                if len(lat_lon) >= 2:
                    lanes.append({"tier": tier, "path": lat_lon})
    return lanes


def format_ts_rings(rings: list[list[list[float]]]) -> str:
    if not rings:
        return "[]"
    lines = ["["]
    for r in rings:
        lines.append("  " + json.dumps(r, separators=(",", ":")) + ",")
    lines.append("]")
    return "\n".join(lines)


def format_ts_lanes(lanes: list[dict[str, Any]]) -> str:
    if not lanes:
        return "[]"
    lines = ["["]
    for item in lanes:
        tier_s = json.dumps(item["tier"])
        path_s = json.dumps(item["path"], separators=(",", ":"))
        lines.append(f"  {{ tier: {tier_s}, path: {path_s} }},")
    lines.append("]")
    return "\n".join(lines)


def parse_bbox(raw: str | None) -> BBox | None:
    if not raw:
        return None
    parts = [float(x.strip()) for x in raw.split(",")]
    if len(parts) != 4:
        raise ValueError("--bbox must be min_lat,max_lat,min_lon,max_lon")
    min_lat, max_lat, min_lon, max_lon = parts
    if min_lat >= max_lat or min_lon >= max_lon:
        raise ValueError(f"Invalid bbox bounds: {parts}")
    return (min_lon, min_lat, max_lon, max_lat)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build strict-CSP Foundry Workshop geography .ts module")
    parser.add_argument("--region-prefix", required=True, help="Export prefix, e.g. EAST_ASIA or GLOBAL")
    parser.add_argument("--land-geojson", action="append", default=[], help="Land GeoJSON file (repeatable, optional)")
    parser.add_argument("--bathy-200", default=None, help="200m bathymetry GeoJSON file")
    parser.add_argument("--bathy-1000", default=None, help="1000m bathymetry GeoJSON file")
    parser.add_argument("--bathy-2000", default=None, help="2000m bathymetry GeoJSON file")
    parser.add_argument("--shipping-lanes", default=None, help="Global shipping lanes GeoJSON file")
    parser.add_argument("--bbox", default=None, help="Optional clip box: min_lat,max_lat,min_lon,max_lon")
    parser.add_argument("--land-tolerance", type=float, default=0.005, help="Douglas-Peucker tolerance (deg) for land")
    parser.add_argument("--bathy-tolerance", type=float, default=0.02, help="Douglas-Peucker tolerance (deg) for bathy")
    parser.add_argument("--lane-tolerance", type=float, default=0.01, help="Douglas-Peucker tolerance (deg) for lanes")
    parser.add_argument("--precision", type=int, default=4, help="Decimal places for [lat, lon] coordinates")
    parser.add_argument("--min-ring-area", type=float, default=0.0, help="Drop rings smaller than area in deg^2")
    parser.add_argument("--out", required=True, help="Output TypeScript file path")
    args = parser.parse_args()

    prefix = args.region_prefix.upper().strip()
    bbox = parse_bbox(args.bbox)
    land_paths = [Path(p) for p in (args.land_geojson or [])]
    bathy_200_path = Path(args.bathy_200) if args.bathy_200 else None
    bathy_1000_path = Path(args.bathy_1000) if args.bathy_1000 else None
    bathy_2000_path = Path(args.bathy_2000) if args.bathy_2000 else None
    lanes_path = Path(args.shipping_lanes) if args.shipping_lanes else None

    land_rings = (
        extract_polygon_rings(land_paths, bbox, args.land_tolerance, args.precision, args.min_ring_area)
        if land_paths
        else []
    )
    bathy_200_rings = (
        extract_polygon_rings([bathy_200_path], bbox, args.bathy_tolerance, args.precision, args.min_ring_area)
        if bathy_200_path
        else []
    )
    bathy_1000_rings = (
        extract_polygon_rings([bathy_1000_path], bbox, args.bathy_tolerance, args.precision, args.min_ring_area)
        if bathy_1000_path
        else []
    )
    bathy_2000_rings = (
        extract_polygon_rings([bathy_2000_path], bbox, args.bathy_tolerance, args.precision, args.min_ring_area)
        if bathy_2000_path
        else []
    )
    lanes = extract_shipping_lanes(lanes_path, bbox, args.lane_tolerance, args.precision)

    land_verts = sum(len(r) for r in land_rings)
    b200_verts = sum(len(r) for r in bathy_200_rings)
    b1000_verts = sum(len(r) for r in bathy_1000_rings)
    b2000_verts = sum(len(r) for r in bathy_2000_rings)
    lane_verts = sum(len(l["path"]) for l in lanes)

    meta = {
        "regionPrefix": prefix,
        "generatedUtc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "coordinateOrder": "lat,lon",
        "bboxLatLon": [bbox[1], bbox[3], bbox[0], bbox[2]] if bbox else None,
        "sources": {
            "land": [p.name for p in land_paths],
            "bathymetry200m": bathy_200_path.name if bathy_200_path else None,
            "bathymetry1000m": bathy_1000_path.name if bathy_1000_path else None,
            "bathymetry2000m": bathy_2000_path.name if bathy_2000_path else None,
            "shippingLanes": lanes_path.name if lanes_path else None,
        },
        "tolerancesDeg": {
            "land": args.land_tolerance,
            "bathymetry": args.bathy_tolerance,
            "lanes": args.lane_tolerance,
        },
        "precision": args.precision,
        "minRingAreaDeg2": args.min_ring_area,
        "counts": {
            "landRings": len(land_rings),
            "landVertices": land_verts,
            "bathy200Rings": len(bathy_200_rings),
            "bathy200Vertices": b200_verts,
            "bathy1000Rings": len(bathy_1000_rings),
            "bathy1000Vertices": b1000_verts,
            "bathy2000Rings": len(bathy_2000_rings),
            "bathy2000Vertices": b2000_verts,
            "shippingFairways": len(lanes),
            "shippingFairwayVertices": lane_verts,
        },
    }

    ts_content = f"""/* eslint-disable */
// Auto-generated by vector_globe/build_foundry_ts.py
// Zero-import, strict-CSP offline vector bundle for Palantir Foundry Workshop Custom Widgets.
// Coordinate order: [lat, lon] (WGS-84) — directly compatible with Leaflet / Canvas / SVG.

export type LatLon = [number, number];
export type LatLonRing = LatLon[];

export interface BathymetryRing {{
  depthMeters: number;
  ring: LatLonRing;
}}

export interface ShippingFairway {{
  tier: string;
  path: LatLonRing;
}}

export const {prefix}_GEOGRAPHY_META = {json.dumps(meta, indent=2)} as const;

export const {prefix}_LANDMASSES: LatLonRing[] = {format_ts_rings(land_rings)};

export const {prefix}_BATHYMETRY_200M: LatLonRing[] = {format_ts_rings(bathy_200_rings)};

export const {prefix}_BATHYMETRY_1000M: LatLonRing[] = {format_ts_rings(bathy_1000_rings)};

export const {prefix}_BATHYMETRY_2000M: LatLonRing[] = {format_ts_rings(bathy_2000_rings)};

export const {prefix}_BATHYMETRY: BathymetryRing[] = [
  ...{prefix}_BATHYMETRY_200M.map((ring) => ({{ depthMeters: 200, ring }})),
  ...{prefix}_BATHYMETRY_1000M.map((ring) => ({{ depthMeters: 1000, ring }})),
  ...{prefix}_BATHYMETRY_2000M.map((ring) => ({{ depthMeters: 2000, ring }})),
];

export const {prefix}_SHIPPING_FAIRWAYS: ShippingFairway[] = {format_ts_lanes(lanes)};
"""

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fout:
        fout.write(ts_content)
    os.replace(tmp, out_path)

    print(
        f"[OK] {out_path} ({out_path.stat().st_size:,} bytes): "
        f"land={len(land_rings)} rings/{land_verts} pts, "
        f"bathy200={len(bathy_200_rings)}/{b200_verts}, "
        f"bathy1000={len(bathy_1000_rings)}/{b1000_verts}, "
        f"bathy2000={len(bathy_2000_rings)}/{b2000_verts}, "
        f"lanes={len(lanes)}/{lane_verts}"
    )


if __name__ == "__main__":
    main()
