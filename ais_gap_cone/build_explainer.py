"""
Builds standalone Markov Chain & ML Explainer webpage:
  D:\\Vibe\\simsim\\ais_gap_cone\\markov_ml_explainer.html

Uses REAL HORIZON MIRACLE (IMO9022611) 62-day Res-8 Markov transitions around
Kanmon Strait + real benchmark metrics from compute_benchmarks.json and
compute_benchmarks_r6.json. Zero external CDN dependencies.
"""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from typing import Any, Dict, List, Set

import h3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from build_gap_cone import (
    VERTEX_SCALE,
    LandMask,
    clip_polygon_lonlat,
    dp_simplify_ring,
    load_coastlines,
    load_horizon_miracle_data,
    ring_area_deg2,
)

TPL_PATH = os.path.join(BASE_DIR, "template_explainer.html")
OUT_HTML = os.path.join(BASE_DIR, "markov_ml_explainer.html")
BENCH_MULTI = os.path.join(BASE_DIR, "compute_benchmarks.json")
BENCH_R6 = os.path.join(BASE_DIR, "compute_benchmarks_r6.json")

# Focused Kanmon Strait / Suo-Nada patch showing real lane bending + inbound/outbound overlap
PATCH_BBOX = (33.68, 34.12, 130.78, 131.52)


def main():
    voyage, t1_counts, t2_counts, median_hop_min = load_horizon_miracle_data()
    mask_rings, _ = load_coastlines()
    land_mask = LandMask(mask_rings)

    # Clip crisp local Kanmon Strait coastlines
    local_land: List[List[List[float]]] = []
    for ring in mask_rings:
        cr = clip_polygon_lonlat(ring, PATCH_BBOX)
        if len(cr) >= 3 and ring_area_deg2(cr) >= 0.00004:
            sr = dp_simplify_ring(cr, 0.0014)
            local_land.append([[round(p[1], 4), round(p[0], 4)] for p in sr])

    # Extract a real ~36-cell outbound sequence crossing Kanmon Strait
    seq: List[str] = []
    for p in voyage:
        la, lo = p["lat"], p["lon"]
        if PATCH_BBOX[0] <= la <= PATCH_BBOX[1] and PATCH_BBOX[2] <= lo <= PATCH_BBOX[3]:
            c = p["c8"]
            if not seq or seq[-1] != c:
                seq.append(c)

    # Build local Res-8 universe around that sequence (grid_disk k=3)
    cell_set: Set[str] = set()
    for c in seq:
        for nb in h3.grid_disk(c, 3):
            cell_set.add(nb)

    # Also include Markov reachable targets within patch
    for c in list(cell_set):
        if c in t1_counts:
            for d in t1_counts[c]:
                dla, dlo = h3.cell_to_latlng(d)
                if PATCH_BBOX[0] <= dla <= PATCH_BBOX[1] and PATCH_BBOX[2] <= dlo <= PATCH_BBOX[3]:
                    cell_set.add(d)

    cells = sorted(cell_set)
    idx_map = {c: i for i, c in enumerate(cells)}
    lats: List[float] = []
    lons: List[float] = []
    land_flags: List[int] = []
    verts: List[List[float]] = []

    for c in cells:
        cl, co = h3.cell_to_latlng(c)
        bd = h3.cell_to_boundary(c)
        c_land = land_mask.is_land(cl, co)
        lats.append(round(cl, 4))
        lons.append(round(co, 4))
        land_flags.append(1 if c_land else 0)
        verts.append([[round(bl, 4), round(bo, 4)] for bl, bo in bd])

    # Local 1st-order & 2nd-order transitions with REAL observed counts
    mk1: Dict[str, List[List[Any]]] = {}
    for src, cnt in t1_counts.items():
        if src not in idx_map:
            continue
        si = idx_map[src]
        tot = sum(cnt.values())
        arr = []
        for dst, v in cnt.most_common():
            if dst in idx_map:
                arr.append([idx_map[dst], v, round(v / tot, 4)])
        if arr:
            mk1[str(si)] = arr

    mk2: Dict[str, List[List[Any]]] = {}
    for (p_s, c_s), cnt in t2_counts.items():
        if p_s not in idx_map or c_s not in idx_map:
            continue
        tot = sum(cnt.values())
        arr = []
        for dst, v in cnt.most_common():
            if dst in idx_map:
                arr.append([idx_map[dst], v, round(v / tot, 4)])
        if arr:
            mk2[f"{idx_map[p_s]},{idx_map[c_s]}"] = arr

    # Pick a clean starting pair entering Kanmon Strait with strong bidirectional 1st-order counts
    start_pos = min(6, max(1, len(seq) // 5))
    start_prev = idx_map[seq[start_pos - 1]]
    start_cur = idx_map[seq[start_pos]]
    seq_idx = [idx_map[c] for c in seq]

    with open(BENCH_MULTI, encoding="utf-8") as f:
        bm_multi = json.load(f)
    with open(BENCH_R6, encoding="utf-8") as f:
        bm_r6 = json.load(f)

    # Sample one real transition node that shows clear outbound vs inbound split in 1st order!
    bidir_example = None
    for k in range(2, len(seq_idx) - 2):
        ci = seq_idx[k]
        pi = seq_idx[k - 1]
        r1 = mk1.get(str(ci), [])
        r2 = mk2.get(f"{pi},{ci}", [])
        if len(r1) >= 2 and len(r2) >= 1:
            tot1 = sum(x[1] for x in r1)
            if tot1 >= 20:
                bidir_example = {
                    "prev_cell": cells[pi],
                    "cur_cell": cells[ci],
                    "first_order": [{"cell": cells[x[0]], "count": x[1], "prob": x[2]} for x in r1[:4]],
                    "second_order": [{"cell": cells[x[0]], "count": x[1], "prob": x[2]} for x in r2[:4]],
                }
                break

    payload = {
        "bbox": list(PATCH_BBOX),
        "median_hop_min": round(median_hop_min, 2),
        "total_1st_states": len(t1_counts),
        "total_2nd_states": len(t2_counts),
        "land_rings": local_land,
        "cells": cells,
        "lats": lats,
        "lons": lons,
        "land": land_flags,
        "verts": verts,
        "mk1": mk1,
        "mk2": mk2,
        "start_prev": start_prev,
        "start_cur": start_cur,
        "actual_seq": seq_idx,
        "bidir_example": bidir_example,
        "benchmarks": {
            "multi_pass_r8_r5": {
                "mean_ms": bm_multi["python_per_point_ms"]["mean"],
                "b1_90": bm_multi["containment"]["b1"]["in90_pct"],
                "b2_90": bm_multi["containment"]["b2"]["in90_pct"],
                "b3b_90": bm_multi["containment"]["b3b"]["in90_pct"],
            },
            "single_pass_r6": {
                "mean_ms": bm_r6["python_single_pass_ms"]["mean"],
                "p50_ms": bm_r6["python_single_pass_ms"]["p50"],
                "p95_ms": bm_r6["python_single_pass_ms"]["p95"],
                "fleet_1k_s": bm_r6["fleet_projection_1core_s"]["1000_vessels"],
                "fleet_10k_s": bm_r6["fleet_projection_1core_s"]["10000_vessels"],
                "containment": bm_r6["containment"],
                "s6_edge": bm_r6.get("s6_divergence_edge_case"),
            },
        },
    }

    pjson = json.dumps(payload, separators=(",", ":"))
    with open(TPL_PATH, encoding="utf-8") as f:
        tpl = f.read()
    html = tpl.replace("__EXPLAINER_PAYLOAD__", pjson)
    with open(OUT_HTML, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Wrote explainer: {OUT_HTML} ({os.path.getsize(OUT_HTML) / 1024:.1f} KB)")
    print(f"  Local Kanmon patch: {len(cells)} Res-8 cells, {len(mk1)} 1st-order states, {len(mk2)} 2nd-order states")
    if bidir_example:
        print(f"  Bidirectional example at {bidir_example['cur_cell']}:")
        print(f"    1st-order: {[(x['count'], x['prob']) for x in bidir_example['first_order']]}")
        print(f"    2nd-order: {[(x['count'], x['prob']) for x in bidir_example['second_order']]}")


if __name__ == "__main__":
    main()
