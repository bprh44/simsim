#!/usr/bin/env python3
"""Build global rasterized & dilated land mask from Natural Earth 50m land polygons.

Downloads ne_50m_land.geojson into an external temp/cache directory (never inside
the repository), rasterizes all Polygon/MultiPolygon rings (including holes) onto
a global grid via pure-Python scanline fill, applies a 1-cell 8-neighbor
morphological dilation (wrapping longitude across +-180), and writes compact
run-length encoded outputs for both Python (`route_studio/data/land_mask.json`)
and browser JS (`static/js/land_mask_data.js`).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import tempfile
import urllib.request
from pathlib import Path

NE_50M_LAND_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/"
    "master/geojson/ne_50m_land.geojson"
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_JSON_OUT = REPO_ROOT / "route_studio" / "data" / "land_mask.json"
DEFAULT_JS_OUT = REPO_ROOT / "static" / "js" / "land_mask_data.js"
MAX_TARGET_BYTES = 250 * 1024
FALLBACK_THRESHOLD_BYTES = 300 * 1024


def ensure_geojson(cache_dir: Path) -> Path:
    """Download ne_50m_land.geojson to cache_dir (outside repo) if not present."""
    resolved_cache = cache_dir.resolve()
    try:
        resolved_cache.relative_to(REPO_ROOT.resolve())
    except ValueError:
        pass
    else:
        raise ValueError(
            f"Refusing to store downloaded GeoJSON inside repository: {resolved_cache}"
        )

    resolved_cache.mkdir(parents=True, exist_ok=True)
    geojson_path = resolved_cache / "ne_50m_land.geojson"
    if not geojson_path.exists() or geojson_path.stat().st_size == 0:
        print(f"Downloading {NE_50M_LAND_URL} -> {geojson_path}")
        tmp_path = resolved_cache / "ne_50m_land.geojson.tmp"
        urllib.request.urlretrieve(NE_50M_LAND_URL, tmp_path)
        os.replace(tmp_path, geojson_path)
    return geojson_path


def _rasterize_polygon_rings(
    rings: list[list[list[float]]],
    row_bits: list[int],
    w: int,
    h: int,
    res: float,
) -> None:
    """Scanline-fill one polygon (exterior ring + optional holes) into row_bits."""
    if not rings or not rings[0]:
        return

    outer = rings[0]
    min_lat = min(pt[1] for pt in outer)
    max_lat = max(pt[1] for pt in outer)

    row_start = max(0, math.floor((min_lat + 90.0) / res) - 1)
    row_end = min(h - 1, math.ceil((max_lat + 90.0) / res) + 1)
    if row_start > row_end:
        return

    # Collect edges across all rings (outer + holes) for even-odd scanline fill.
    row_xs: dict[int, list[float]] = {}
    for ring in rings:
        n = len(ring)
        if n < 3:
            continue
        for i in range(n):
            x1, y1 = ring[i][0], ring[i][1]
            x2, y2 = ring[(i + 1) % n][0], ring[(i + 1) % n][1]
            if y1 == y2:
                continue
            if y1 < y2:
                ylo, yhi = y1, y2
            else:
                ylo, yhi = y2, y1

            r_min = max(row_start, math.floor((ylo + 90.0) / res) - 1)
            r_max = min(row_end, math.ceil((yhi + 90.0) / res) + 1)
            if r_min > r_max:
                continue

            dx_dy = (x2 - x1) / (y2 - y1)
            for row in range(r_min, r_max + 1):
                y = -90.0 + (row + 0.5) * res
                if (y1 <= y < y2) or (y2 <= y < y1):
                    x_int = x1 + (y - y1) * dx_dy
                    bucket = row_xs.get(row)
                    if bucket is None:
                        row_xs[row] = [x_int]
                    else:
                        bucket.append(x_int)

    for row, xs in row_xs.items():
        if len(xs) < 2:
            continue
        xs.sort()
        bits = row_bits[row]
        for k in range(0, len(xs) - 1, 2):
            x_left = xs[k]
            x_right = xs[k + 1]
            col_start = max(0, math.ceil((x_left + 180.0) / res - 0.5))
            col_end = min(w - 1, math.floor((x_right + 180.0) / res - 0.5))
            if col_start <= col_end:
                span = col_end - col_start + 1
                # Bit col maps to (1 << col) inside the row integer.
                bits |= ((1 << span) - 1) << col_start
        row_bits[row] = bits


def rasterize_geojson(geojson: dict, res: float) -> tuple[int, int, list[int]]:
    """Rasterize FeatureCollection onto a global grid of resolution `res` degrees."""
    w = round(360.0 / res)
    h = round(180.0 / res)
    row_bits = [0] * h

    for feat in geojson.get("features", []):
        geom = feat.get("geometry")
        if not geom:
            continue
        gtype = geom.get("type")
        coords = geom.get("coordinates")
        if not coords:
            continue
        if gtype == "Polygon":
            _rasterize_polygon_rings(coords, row_bits, w, h, res)
        elif gtype == "MultiPolygon":
            for poly in coords:
                _rasterize_polygon_rings(poly, row_bits, w, h, res)

    return w, h, row_bits


def dilate_8neighbor(row_bits: list[int], w: int, h: int) -> list[int]:
    """Apply 1-cell 8-neighbor dilation with horizontal wrap modulo w."""
    mask_w = (1 << w) - 1
    top_bit = 1 << (w - 1)

    h_dilated = [0] * h
    for r in range(h):
        b = row_bits[r]
        if b == 0:
            continue
        # col c corresponds to bit c; c-1 is (b << 1) with wrap, c+1 is (b >> 1) with wrap.
        shift_right_col = ((b << 1) & mask_w) | (1 if (b & top_bit) else 0)
        shift_left_col = (b >> 1) | ((b & 1) << (w - 1))
        h_dilated[r] = b | shift_right_col | shift_left_col

    out = [0] * h
    for r in range(h):
        val = h_dilated[r]
        if r > 0:
            val |= h_dilated[r - 1]
        if r + 1 < h:
            val |= h_dilated[r + 1]
        out[r] = val
    return out


def encode_rle(row_bits: list[int], w: int, h: int) -> list[int]:
    """Encode row-major bitset as alternating 0/1 run lengths starting with 0."""
    rle: list[int] = []
    cur_val = 0
    cur_len = 0

    full_row_mask = (1 << w) - 1

    for r in range(h):
        bits = row_bits[r]
        if bits == 0:
            if cur_val == 0:
                cur_len += w
            else:
                rle.append(cur_len)
                cur_val = 0
                cur_len = w
            continue
        if bits == full_row_mask:
            if cur_val == 1:
                cur_len += w
            else:
                rle.append(cur_len)
                cur_val = 1
                cur_len = w
            continue

        # Walk bits via ctz on transitions for speed.
        pos = 0
        rem = bits
        while pos < w:
            if cur_val == 0:
                # Count trailing zeros from bit `pos`
                shifted = rem >> pos
                if shifted == 0:
                    cur_len += w - pos
                    break
                tz = (shifted & -shifted).bit_length() - 1
                cur_len += tz
                pos += tz
                if pos < w:
                    rle.append(cur_len)
                    cur_val = 1
                    cur_len = 0
            else:
                # Count trailing ones from bit `pos`
                shifted = rem >> pos
                inv = (~shifted) & ((1 << (w - pos)) - 1)
                if inv == 0:
                    cur_len += w - pos
                    break
                to = (inv & -inv).bit_length() - 1
                cur_len += to
                pos += to
                if pos < w:
                    rle.append(cur_len)
                    cur_val = 0
                    cur_len = 0

    rle.append(cur_len)
    return rle


def decode_rle(payload: dict) -> bytearray:
    """Decode {w, h, rle} back into a row-major bytearray(w * h)."""
    w = payload["w"]
    h = payload["h"]
    rle = payload["rle"]
    buf = bytearray(w * h)
    idx = 0
    val = 0
    for count in rle:
        if val == 1 and count > 0:
            buf[idx : idx + count] = b"\x01" * count
        idx += count
        val ^= 1
    if idx != w * h:
        raise ValueError(f"Decoded RLE length {idx} != {w * h}")
    return buf


def is_land_grid(buf: bytearray, w: int, h: int, lat: float, lon: float) -> bool:
    """Lookup (lat, lon) in decoded row-major grid."""
    res_lon = 360.0 / w
    res_lat = 180.0 / h
    col = math.floor(((lon + 180.0) % 360.0) / res_lon) % w
    row = math.floor((lat + 90.0) / res_lat)
    if row < 0:
        row = 0
    elif row >= h:
        row = h - 1
    return bool(buf[row * w + col])


def run_spot_checks(payload: dict) -> None:
    """Verify RLE round-trip and known land/open-water coordinates."""
    w, h = payload["w"], payload["h"]
    buf = decode_rle(payload)

    expected_land = [
        ("Madrid", 40.42, -3.70),
        ("Cairo", 30.04, 31.23),
        ("Tsushima Island", 34.42, 129.33),
        ("Kyushu inland", 33.30, 130.70),
        ("Korea inland", 36.50, 128.00),
    ]
    expected_water = [
        ("Korea Strait center", 34.50, 129.80),
        ("Mid-Atlantic", 35.0, -40.0),
        ("Mid-Pacific", 25.0, 170.0),
        ("Indian Ocean", 0.0, 75.0),
    ]

    failures = []
    for name, lat, lon in expected_land:
        val = is_land_grid(buf, w, h, lat, lon)
        print(f"  LAND  {name:22s} ({lat:6.2f}, {lon:7.2f}) -> {val}")
        if not val:
            failures.append(f"Expected LAND for {name} ({lat}, {lon}), got False")

    for name, lat, lon in expected_water:
        val = is_land_grid(buf, w, h, lat, lon)
        print(f"  WATER {name:22s} ({lat:6.2f}, {lon:7.2f}) -> {val}")
        if val:
            failures.append(f"Expected WATER for {name} ({lat}, {lon}), got True")

    if failures:
        raise AssertionError("Spot check failures:\n  " + "\n  ".join(failures))


def build(res: float, geojson: dict) -> dict:
    w, h, row_bits = rasterize_geojson(geojson, res)
    dilated = dilate_8neighbor(row_bits, w, h)
    rle = encode_rle(dilated, w, h)
    # Verify exact round-trip against dilated bitset
    decoded = decode_rle({"w": w, "h": h, "rle": rle})
    for r in range(h):
        row_val = dilated[r]
        base = r * w
        for c in range(w):
            if decoded[base + c] != ((row_val >> c) & 1):
                raise AssertionError(f"Round-trip mismatch at row={r}, col={c}")
    return {"w": w, "h": h, "rle": rle}


def write_outputs(payload: dict, json_out: Path, js_out: Path) -> tuple[int, int]:
    compact_json = json.dumps(payload, separators=(",", ":"))
    json_out.parent.mkdir(parents=True, exist_ok=True)
    js_out.parent.mkdir(parents=True, exist_ok=True)

    json_out.write_text(compact_json, encoding="utf-8")
    js_out.write_text(f"window.LAND_MASK = {compact_json};\n", encoding="utf-8")
    return json_out.stat().st_size, js_out.stat().st_size


def main() -> None:
    parser = argparse.ArgumentParser(description="Build global RLE land mask.")
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path(tempfile.gettempdir()) / "simsim_land_mask",
        help="External directory for cached Natural Earth GeoJSON (must be outside repo).",
    )
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON_OUT)
    parser.add_argument("--js-out", type=Path, default=DEFAULT_JS_OUT)
    args = parser.parse_args()

    geojson_path = ensure_geojson(args.cache_dir)
    with geojson_path.open("r", encoding="utf-8") as f:
        geojson = json.load(f)

    res = 0.1
    print(f"Building land mask at {res} deg resolution...")
    payload = build(res, geojson)
    json_bytes, js_bytes = write_outputs(payload, args.json_out, args.js_out)
    print(
        f"Grid {payload['w']}x{payload['h']}: "
        f"rle_len={len(payload['rle'])}, "
        f"json={json_bytes} B ({json_bytes / 1024:.1f} KB), "
        f"js={js_bytes} B ({js_bytes / 1024:.1f} KB)"
    )

    if max(json_bytes, js_bytes) > FALLBACK_THRESHOLD_BYTES:
        print(
            f"Output exceeded {FALLBACK_THRESHOLD_BYTES} B; "
            "falling back to 0.15 deg (2400x1200)..."
        )
        res = 0.15
        payload = build(res, geojson)
        json_bytes, js_bytes = write_outputs(payload, args.json_out, args.js_out)
        print(
            f"Grid {payload['w']}x{payload['h']}: "
            f"rle_len={len(payload['rle'])}, "
            f"json={json_bytes} B ({json_bytes / 1024:.1f} KB), "
            f"js={js_bytes} B ({js_bytes / 1024:.1f} KB)"
        )

    print("Running spot checks:")
    run_spot_checks(payload)
    print("All checks passed.")


if __name__ == "__main__":
    main()
