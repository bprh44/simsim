#!/usr/bin/env python3
"""Export curated Foundry vector TypeScript layers as pure raw-GeoJSON text PDFs.

Zero pictures, zero headers/footers/page numbers — each PDF holds strictly
RFC 7946 WGS-84 [lon, lat] GeoJSON FeatureCollection text in /Courier monospace,
wrapped only at comma boundaries so Foundry PDF text extraction parses straight
back into valid JSON via json.loads() / JSON.parse().
"""

from __future__ import annotations

import json
import os
import re
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TS_DIR = REPO_ROOT / "vector_globe" / "foundry_ts"
OUT_DIR = REPO_ROOT / "reference" / "vector_layers"

PAGE_W = 792.0  # Landscape US Letter (pt)
PAGE_H = 612.0
MARGIN_X = 24.0
MARGIN_TOP = 24.0
FONT_SIZE = 6.5
LINE_HEIGHT = 7.8
MAX_CHARS = 180
LINES_PER_PAGE = 72


def extract_ts_rings(ts_path: Path, const_name: str) -> list[list[list[float]]]:
    src = ts_path.read_text(encoding="utf-8")
    marker = f"export const {const_name}"
    start_def = src.find(marker)
    if start_def == -1:
        raise KeyError(f"Export {const_name} not found in {ts_path.name}")
    eq_idx = src.find("=", start_def)
    arr_start = src.find("[", eq_idx)
    depth = 0
    for i in range(arr_start, len(src)):
        ch = src[i]
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                raw = src[arr_start : i + 1]
                raw = re.sub(r",(\s*[\]}])", r"\1", raw)
                return json.loads(raw)
    raise ValueError(f"Unclosed array for {const_name} in {ts_path.name}")


def to_geojson_feature_collection(
    rings_lat_lon: list[list[list[float]]],
    layer_id: str,
    depth_meters: int | None = None,
) -> tuple[str, int, int]:
    features = []
    verts = 0
    for idx, ring in enumerate(rings_lat_lon):
        if len(ring) < 3:
            continue
        # Swap Foundry [lat, lon] -> standard RFC 7946 GeoJSON [lon, lat]
        lon_lat = [[pt[1], pt[0]] for pt in ring]
        verts += len(lon_lat)
        props: dict[str, object] = {"id": idx, "layer": layer_id}
        if depth_meters is not None:
            props["depth_m"] = depth_meters
        features.append(
            {
                "type": "Feature",
                "properties": props,
                "geometry": {"type": "Polygon", "coordinates": [lon_lat]},
            }
        )
    fc = {"type": "FeatureCollection", "name": layer_id, "features": features}
    return json.dumps(fc, separators=(",", ":")), len(features), verts


def wrap_json_safely(raw_json: str, max_chars: int = MAX_CHARS) -> list[str]:
    """Wrap compact JSON strictly at ',' boundaries so concatenation is lossless."""
    tokens = raw_json.split(",")
    lines: list[str] = []
    cur = ""
    last_idx = len(tokens) - 1
    for i, tok in enumerate(tokens):
        piece = tok + ("," if i < last_idx else "")
        if not cur:
            cur = piece
        elif len(cur) + len(piece) <= max_chars:
            cur += piece
        else:
            lines.append(cur)
            cur = piece
    if cur:
        lines.append(cur)
    return lines


def pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_multipage_text_pdf(lines: list[str]) -> tuple[bytes, int]:
    pages = [lines[i : i + LINES_PER_PAGE] for i in range(0, len(lines), LINES_PER_PAGE)]
    if not pages:
        pages = [[""]]

    # Object numbering:
    # 1 = Catalog, 2 = Pages, 3 = /Courier Font
    # For each page p (0..P-1):
    #   page_obj_id = 4 + 2*p
    #   content_obj_id = 5 + 2*p
    objs: list[bytes] = []
    page_ids = [4 + 2 * p for p in range(len(pages))]
    kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)

    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{kids_str}] /Count {len(pages)} >>".encode("ascii"))
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")

    start_y = PAGE_H - MARGIN_TOP - FONT_SIZE
    for p_idx, page_lines in enumerate(pages):
        page_id = 4 + 2 * p_idx
        content_id = 5 + 2 * p_idx

        stream_parts = [
            f"BT /F1 {FONT_SIZE:.1f} Tf {LINE_HEIGHT:.1f} TL {MARGIN_X:.1f} {start_y:.1f} Td"
        ]
        for l_idx, line in enumerate(page_lines):
            esc = pdf_escape(line)
            if l_idx == 0:
                stream_parts.append(f"({esc}) Tj")
            else:
                stream_parts.append(f"T* ({esc}) Tj")
        stream_parts.append("ET")
        raw_stream = "\n".join(stream_parts).encode("latin-1")
        comp_stream = zlib.compress(raw_stream, level=6)

        objs.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W:.0f} {PAGE_H:.0f}] "
                f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>"
            ).encode("ascii")
        )
        objs.append(
            f"<< /Length {len(comp_stream)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
            + comp_stream
            + b"\nendstream"
        )
        assert page_id == len(objs) - 1

    buf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for i, obj in enumerate(objs, start=1):
        offsets.append(len(buf))
        buf.extend(f"{i} 0 obj\n".encode("ascii"))
        buf.extend(obj)
        buf.extend(b"\nendobj\n")

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objs) + 1}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(buf), len(pages)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    jobs = [
        ("01_in_depth_jp_to_au_islands_geojson.pdf", TS_DIR / "eastAsiaGeography.ts", "EAST_ASIA_LANDMASSES", "east_asia_jp_to_au_islands", None),
        ("02_fast_global_with_islands_geojson.pdf", TS_DIR / "globalGeography.ts", "GLOBAL_LANDMASSES", "fast_global_with_islands", None),
        ("03_bathymetry_200m_shelf_geojson.pdf", TS_DIR / "globalBathymetry.ts", "GLOBAL_BATHYMETRY_200M", "bathymetry_200m_shelf", 200),
        ("04_bathymetry_1000m_slope_geojson.pdf", TS_DIR / "globalBathymetry.ts", "GLOBAL_BATHYMETRY_1000M", "bathymetry_1000m_slope", 1000),
        ("05_bathymetry_2000m_deep_geojson.pdf", TS_DIR / "globalBathymetry.ts", "GLOBAL_BATHYMETRY_2000M", "bathymetry_2000m_deep", 2000),
    ]

    for fname, ts_path, const_name, layer_id, depth_m in jobs:
        rings = extract_ts_rings(ts_path, const_name)
        raw_json, n_feat, n_verts = to_geojson_feature_collection(rings, layer_id, depth_m)
        lines = wrap_json_safely(raw_json, MAX_CHARS)
        pdf_bytes, n_pages = build_multipage_text_pdf(lines)

        out_p = OUT_DIR / fname
        tmp = out_p.with_suffix(".pdf.tmp")
        tmp.write_bytes(pdf_bytes)
        os.replace(tmp, out_p)
        print(
            f"[OK] {fname}: {len(pdf_bytes):,} B | pages={n_pages} | "
            f"features={n_feat:,} | verts={n_verts:,} | json_bytes={len(raw_json):,}"
        )


if __name__ == "__main__":
    main()
