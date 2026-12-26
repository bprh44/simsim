"""
Build script for the standalone editorial pure-H3 Res-6 AIS-Gap Cone webpage
featuring the **3-Tier Calculated-Kinematics Credibility Engine**:

  - Tier 1: Vessel IMO (HORIZON MIRACLE, IMO9022611)
  - Tier 2: Vessel Type 60 Fleet (all 5 Type-60 ferries combined:
            HORIZON MIRACLE, EASTERN CAMELLIA, SOUTHERN STAR 7,
            KOREA SUNRISE, YAMAGUCHI PEARL)
  - Tier 3: Calculated-Kinematics Dead Reckoning (calc_sog, calc_bearing, calc_rot)

STRICTLY ignores reported AIS COG and SOG for kinematics and modeling.
All bearings, speeds, turn rates, and 16-sector compass bins are derived from
consecutive geodesic (DateTime, LAT, LON) pings.

Merged credibility + heading-divergence weights:
  w_imo  = a_time(t) * Z_imo * g(Δθ_imo)
  w_type = max(0, a_time(t) - w_imo) * Z_type * g(Δθ_type)
  w_dr   = max(0, 1 - w_imo - w_type)

Outputs:
  - D:\\Vibe\\simsim\\ais_gap_cone\\compute_benchmarks_r6.json
  - D:\\Vibe\\simsim\\ais_gap_cone\\ais_gap_cone_r6.html
"""

from __future__ import annotations

import csv
import glob
import json
import math
import os
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

import h3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(BASE_DIR)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from build_gap_cone import (
    BBOX,
    DEFAULT_ALPHA_MAX,
    DEFAULT_TAU_MIN,
    HOP_DIST_NM_RES8,
    MAX_HORIZON_MIN,
    SAMPLE_GLOB,
    TARGET_IMO,
    VERTEX_SCALE,
    LandMask,
    dest_point,
    haversine_nm,
    load_coastlines,
    load_reference_ports,
    parse_utc,
    pct,
)

T_INTERVALS = [15, 30, 45, 60, 90, 120, 150, 180]
TARGET_VESSEL_TYPE = "60"
HAKATA_IMO = "IMO9896440"  # EASTERN CAMELLIA (Type 60 ferry sailing Busan <-> Hakata)
K_CRED_IMO = 5.0
K_CRED_TYPE = 5.0
HEADING_GATE_SIGMA_DEG = 35.0
BUFFER_MAX_K_R6 = 2
RING_DECAY_R6 = (1.0, 0.65, 0.30)
TRACK_LOOKBACK_MIN = 60.0      # 1-hour trailing on-track memory lookback window
TRACK_DECAY_TAU_MIN = 30.0     # Exponential recency decay (~20.8 min half-life)

TEMPLATE_R6_PATH = os.path.join(BASE_DIR, "template_r6.html")
OUT_R6_HTML = os.path.join(BASE_DIR, "ais_gap_cone_r6.html")
OUT_R6_BENCH = os.path.join(BASE_DIR, "compute_benchmarks_r6.json")


def forward_bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def circular_diff_deg(a: float, b: float) -> float:
    """Signed shortest angle a - b in [-180, 180]."""
    return ((a - b + 180.0) % 360.0) - 180.0


BIN_NAMES_8 = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def bearing_bin_8(deg: float) -> int:
    """8 compass sectors (45 deg wide): N, NE, E, SE, S, SW, W, NW."""
    if not math.isfinite(deg):
        return 0
    return int(((deg + 22.5) % 360.0) // 45.0) % 8


def circular_mean_deg(angles: List[float]) -> float:
    if not angles:
        return 0.0
    sx = sum(math.cos(math.radians(a)) for a in angles)
    sy = sum(math.sin(math.radians(a)) for a in angles)
    if abs(sx) < 1e-9 and abs(sy) < 1e-9:
        return angles[0] % 360.0
    return (math.degrees(math.atan2(sy, sx)) + 360.0) % 360.0


def compute_geodesic_kinematics(raw_rows: List[Tuple[str, float, float]]) -> List[Dict[str, Any]]:
    """
    Compute smoothed geodesic kinematics purely from (DateTime, LAT, LON).
    NEVER reads reported SOG, COG, or Heading!
    """
    out: List[Dict[str, Any]] = []
    n = len(raw_rows)
    eps = [int(parse_utc(r[0]).timestamp()) for r in raw_rows]

    prev_c8: Optional[str] = None
    last_distinct_c8: Optional[str] = None
    for i in range(n):
        dt_s, lat, lon = raw_rows[i]
        ep = eps[i]
        c8 = h3.latlng_to_cell(lat, lon, 8)
        if prev_c8 is not None and c8 != prev_c8:
            last_distinct_c8 = prev_c8

        # Use a short 2-step lookback window (~3 min) to suppress GPS jitter
        j = max(0, i - 2)
        dt_hr = (ep - eps[j]) / 3600.0
        if j < i and 5.0 <= (ep - eps[j]) <= 900.0:
            dist_nm = haversine_nm(raw_rows[j][1], raw_rows[j][2], lat, lon)
            calc_sog = dist_nm / dt_hr
            calc_brg = forward_bearing_deg(raw_rows[j][1], raw_rows[j][2], lat, lon) if dist_nm > 0.01 else 0.0
        else:
            calc_sog = 0.0
            calc_brg = 0.0

        out.append({
            "t": dt_s,
            "ep": ep,
            "lat": round(lat, 5),
            "lon": round(lon, 5),
            "calc_sog": round(min(40.0, calc_sog), 2),
            "calc_brg": round(calc_brg % 360.0, 1),
            "calc_bin": bearing_bin_8(calc_brg),
            "calc_rot": 0.0,
            "c8": c8,
            "prev_c8": last_distinct_c8 or c8,
        })
        prev_c8 = c8

    # Compute smoothed rate of turn (deg/min) purely from calculated bearings
    for i in range(2, n):
        dt_min = (out[i]["ep"] - out[i - 2]["ep"]) / 60.0
        if 0.5 <= dt_min <= 15.0 and out[i]["calc_sog"] >= 2.0 and out[i - 2]["calc_sog"] >= 2.0:
            rot = circular_diff_deg(out[i]["calc_brg"], out[i - 2]["calc_brg"]) / dt_min
            out[i]["calc_rot"] = round(max(-15.0, min(15.0, rot)), 2)

    return out


def load_type60_fleet() -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, str]]:
    """Load ALL Type-60 vessels across 62 CSVs using strictly (DateTime, LAT, LON)."""
    print("Loading all Type-60 vessels across 62 daily CSVs (ignoring reported SOG/COG)...")
    t0 = time.perf_counter()
    files = sorted(glob.glob(SAMPLE_GLOB))
    raw_by_imo: Dict[str, List[Tuple[str, float, float]]] = defaultdict(list)
    names_by_imo: Dict[str, str] = {}

    for path in files:
        with open(path, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                if row.get("Type", "").strip() != TARGET_VESSEL_TYPE:
                    continue
                imo = row["IMO"].strip()
                names_by_imo[imo] = row["Name"].strip()
                # Strictly read ONLY DateTime, LAT, LON!
                raw_by_imo[imo].append((
                    row["DateTime"].strip(),
                    float(row["LAT"]),
                    float(row["LON"]),
                ))

    fleet_kin: Dict[str, List[Dict[str, Any]]] = {}
    tot_pings = 0
    for imo, rows in sorted(raw_by_imo.items()):
        rows.sort(key=lambda r: r[0])
        fleet_kin[imo] = compute_geodesic_kinematics(rows)
        tot_pings += len(rows)
        print(f"  {names_by_imo[imo]:18s} ({imo}): {len(rows):6,d} pings")

    print(f"  Total Type-60 fleet: {tot_pings:,} pings across {len(fleet_kin)} vessels in {(time.perf_counter()-t0):.2f}s")
    return fleet_kin, names_by_imo


def train_kinematic_counts(
    tracks_list: List[List[Dict[str, Any]]],
):
    """Estimate directed 2nd-order + (cell, calc_bearing_bin) 1st-order transition counts."""
    t2_cnt: Dict[Tuple[str, str], Counter] = defaultdict(Counter)
    t1b_cnt: Dict[Tuple[str, int], Counter] = defaultdict(Counter)
    cell_brgs_sin: Dict[str, float] = defaultdict(float)
    cell_brgs_cos: Dict[str, float] = defaultdict(float)
    cell_brgs_n: Dict[str, int] = defaultdict(int)
    bin_brgs_sin: Dict[Tuple[str, int], float] = defaultdict(float)
    bin_brgs_cos: Dict[Tuple[str, int], float] = defaultdict(float)
    bin_brgs_n: Dict[Tuple[str, int], int] = defaultdict(int)
    hops = 0

    for track in tracks_list:
        prev_c8: Optional[str] = None
        prev2_c8: Optional[str] = None
        prev_ep: Optional[int] = None
        for p in track:
            if p["calc_sog"] < 2.0:
                prev_c8 = None
                prev2_c8 = None
                prev_ep = p["ep"]
                continue
            if prev_ep is not None and (p["ep"] - prev_ep) > 900:
                prev_c8 = None
                prev2_c8 = None
            c8 = p["c8"]
            if prev_c8 is not None and c8 != prev_c8:
                bb = p["calc_bin"]
                rad = math.radians(p["calc_brg"])
                t1b_cnt[(prev_c8, bb)][c8] += 1
                cell_brgs_sin[prev_c8] += math.sin(rad)
                cell_brgs_cos[prev_c8] += math.cos(rad)
                cell_brgs_n[prev_c8] += 1
                bin_brgs_sin[(prev_c8, bb)] += math.sin(rad)
                bin_brgs_cos[(prev_c8, bb)] += math.cos(rad)
                bin_brgs_n[(prev_c8, bb)] += 1
                if prev2_c8 is not None and prev2_c8 != prev_c8:
                    t2_cnt[(prev2_c8, prev_c8)][c8] += 1
                prev2_c8 = prev_c8
                prev_c8 = c8
                prev_ep = p["ep"]
                hops += 1
            elif prev_c8 is None:
                prev_c8 = c8
                prev_ep = p["ep"]

    lane_brg_cell = {
        c: round((math.degrees(math.atan2(cell_brgs_sin[c], cell_brgs_cos[c])) + 360.0) % 360.0, 1)
        for c in cell_brgs_n
    }
    lane_brg_bin = {
        k: round((math.degrees(math.atan2(bin_brgs_sin[k], bin_brgs_cos[k])) + 360.0) % 360.0, 1)
        for k in bin_brgs_n
    }
    return t2_cnt, t1b_cnt, lane_brg_cell, lane_brg_bin, hops


def build_compact_universe(
    hm_voyage: List[Dict[str, Any]],
    ec_leg: List[Dict[str, Any]],
    t2_type,
    land_mask: LandMask,
    s7_origin: Tuple[float, float],
    s7_brg: float,
    s7_sog: float,
):
    """Compact Res-8 & Res-6 universe covering Osaka lane + Hakata branch + S7 open-water fan."""
    print("Building compact Res-8 / Res-6 universe for 3-tier fleet...")
    t0 = time.perf_counter()
    c8_set: Set[str] = set()
    c6_set: Set[str] = set()

    # Visit disks for HORIZON MIRACLE (Osaka) and EASTERN CAMELLIA (Hakata)
    for p in hm_voyage:
        for nb in h3.grid_disk(p["c8"], 2):
            c8_set.add(nb)
        for nb6 in h3.grid_disk(h3.cell_to_parent(p["c8"], 6), 5):
            c6_set.add(nb6)
    for p in ec_leg:
        for nb in h3.grid_disk(p["c8"], 2):
            c8_set.add(nb)
        for nb6 in h3.grid_disk(h3.cell_to_parent(p["c8"], 6), 5):
            c6_set.add(nb6)

    # Also ensure every cell visited by S7 unseen open-water track is in Res-6
    for t_min in (0, 15, 30, 45, 60, 90, 120, 150, 180):
        dla, dlo = dest_point(s7_origin[0], s7_origin[1], s7_brg, s7_sog * (t_min / 60.0))
        for nb6 in h3.grid_disk(h3.latlng_to_cell(dla, dlo, 6), 5):
            c6_set.add(nb6)

    # Track cells that MUST exist in Res-6 because they're parents of Res-8 lane cells
    required_c6: Set[str] = set()

    # Add all Res-8 cells observed across ALL 5 Type-60 ferry corridors (so off-route clicks on any lane activate L2!)
    for (p_s, c_s), cnt in t2_type.items():
        c8_set.add(p_s)
        c8_set.add(c_s)
        for dst in cnt.keys():
            c8_set.add(dst)

    # Ensure every parent of a Res-8 cell exists in Res-6
    for c8 in c8_set:
        p6 = h3.cell_to_parent(c8, 6)
        required_c6.add(p6)
        c6_set.add(p6)

    # Expand Res-6 water coverage to the full BBOX so the user can click anywhere on water
    bbox_poly = h3.LatLngPoly([
        (BBOX[0], BBOX[2]),
        (BBOX[0], BBOX[3]),
        (BBOX[1], BBOX[3]),
        (BBOX[1], BBOX[2]),
    ])
    for c6 in h3.polygon_to_cells(bbox_poly, 6):
        c6_set.add(c6)

    # Build lean Res-6 geometry table: retain water cells OR parents required by Res-8 lane cells
    cells6: List[str] = []
    lats6: List[float] = []
    lons6: List[float] = []
    land6: List[int] = []
    verts6: List[List[int]] = []
    for c in sorted(c6_set):
        cl, co = h3.cell_to_latlng(c)
        bd = h3.cell_to_boundary(c)
        c_land = land_mask.is_land(cl, co)
        corner_land = sum(1 for (bl, bo) in bd if land_mask.is_land(bl, bo))
        masked = 1 if (c_land or corner_land >= 4) else 0
        if not c_land and corner_land < 5:
            masked = 0
        if masked == 1 and c not in required_c6:
            continue
        cells6.append(c)
        lats6.append(round(cl, 4))
        lons6.append(round(co, 4))
        land6.append(masked)
        fv = []
        for bl, bo in bd:
            fv.append(int(round(bl * VERTEX_SCALE)))
            fv.append(int(round(bo * VERTEX_SCALE)))
        verts6.append(fv)
    idx6 = {c: i for i, c in enumerate(cells6)}

    # Build Res-8 index + coordinate table (compact lats/lons for browser click-snap lookup)
    cells8 = sorted(c8_set)
    idx8 = {c: i for i, c in enumerate(cells8)}
    p8to6: List[int] = [idx6[h3.cell_to_parent(c, 6)] for c in cells8]
    lats8: List[float] = []
    lons8: List[float] = []
    land8: List[int] = []
    for c in cells8:
        cl, co = h3.cell_to_latlng(c)
        lats8.append(round(cl, 4))
        lons8.append(round(co, 4))
        land8.append(1 if land_mask.is_land(cl, co) else 0)

    nbrs8: List[List[int]] = []
    for c in cells8:
        ns = []
        for nb in h3.grid_disk(c, 1):
            if nb == c:
                continue
            ni = idx8.get(nb)
            if ni is not None and land8[ni] == 0:
                ns.append(ni)
        nbrs8.append(ns)

    nbrs6: List[List[int]] = []
    for c in cells6:
        ns6 = []
        for nb in h3.grid_disk(c, 1):
            if nb == c:
                continue
            ni = idx6.get(nb)
            if ni is not None:
                ns6.append(ni)
        nbrs6.append(ns6)

    print(
        f"  Res 8: {len(cells8):,} cells | Res 6: {len(cells6):,} cells "
        f"({len(cells6) - sum(land6):,} water, {sum(land6):,} masked) in {(time.perf_counter()-t0):.2f}s"
    )
    meta6 = {"cells": cells6, "lats": lats6, "lons": lons6, "land": land6, "verts": verts6, "nbrs": nbrs6}
    c8_geo = {"lats": lats8, "lons": lons8}
    return meta6, idx6, cells8, idx8, p8to6, nbrs8, c8_geo


def compress_markov_tables(t2_cnt, t1b_cnt, lane_cell, lane_bin, idx8):
    mk2: Dict[str, List[List[float]]] = {}
    for (p_s, c_s), cnt in t2_cnt.items():
        pi = idx8.get(p_s)
        ci = idx8.get(c_s)
        if pi is None or ci is None:
            continue
        tot = sum(cnt.values())
        pairs = []
        for dst, v in cnt.most_common():
            di = idx8.get(dst)
            if di is not None:
                pairs.append([di, round(v / tot, 4)])
        if pairs:
            s = sum(x[1] for x in pairs)
            if s > 0:
                for x in pairs:
                    x[1] = round(x[1] / s, 4)
            mk2[f"{pi},{ci}"] = pairs

    mk1b: Dict[str, List[List[float]]] = {}
    sup_b: Dict[str, int] = {}
    for (c_s, bb), cnt in t1b_cnt.items():
        ci = idx8.get(c_s)
        if ci is None:
            continue
        tot = sum(cnt.values())
        pairs = []
        for dst, v in cnt.most_common():
            di = idx8.get(dst)
            if di is not None:
                pairs.append([di, round(v / tot, 4)])
        if pairs:
            s = sum(x[1] for x in pairs)
            if s > 0:
                for x in pairs:
                    x[1] = round(x[1] / s, 4)
            key = f"{ci},{bb}"
            mk1b[key] = pairs
            sup_b[key] = tot

    lb_cell: Dict[str, float] = {str(idx8[c]): brg for c, brg in lane_cell.items() if c in idx8}
    lb_bin: Dict[str, float] = {f"{idx8[c]},{bb}": brg for (c, bb), brg in lane_bin.items() if c in idx8}
    return mk2, mk1b, sup_b, lb_cell, lb_bin


class ThreeTierR6Engine:
    """Single-pass 3-tier credibility engine using strictly calculated kinematics."""

    def __init__(self, meta6, p8to6, nbrs8, imo_tbl, type_tbl, c8_geo=None):
        self.meta6 = meta6
        self.p8to6 = p8to6
        self.nbrs8 = nbrs8
        self.c8_geo = c8_geo
        self.imo = self._unpack(imo_tbl)
        self.typ = self._unpack(type_tbl)

        self.c6_to_c8s: List[List[int]] = [[] for _ in range(len(meta6["lats"]))]
        for ci8, ci6 in enumerate(p8to6):
            self.c6_to_c8s[ci6].append(ci8)

        self.dr_step6 = 0.28
        self.dr_grid6: Dict[Tuple[int, int], List[int]] = defaultdict(list)
        lats6, lons6 = meta6["lats"], meta6["lons"]
        for i in range(len(lats6)):
            self.dr_grid6[(int(math.floor(lons6[i] / self.dr_step6)), int(math.floor(lats6[i] / self.dr_step6)))].append(i)

    def _unpack(self, tbl):
        mk2, mk1b, sup_b, lb_cell, lb_bin = tbl
        mk2_i = {tuple(map(int, k.split(","))): [(int(a), float(b)) for a, b in v] for k, v in mk2.items()}
        mk1b_i = {tuple(map(int, k.split(","))): [(int(a), float(b)) for a, b in v] for k, v in mk1b.items()}
        sup_i = {tuple(map(int, k.split(","))): int(v) for k, v in sup_b.items()}
        lbc_i = {int(k): float(v) for k, v in lb_cell.items()}
        lbb_i = {tuple(map(int, k.split(","))): float(v) for k, v in lb_bin.items()}
        return {"mk2": mk2_i, "mk1b": mk1b_i, "sup": sup_i, "lbc": lbc_i, "lbb": lbb_i}

    def _support_near_bin(self, tier, ci8: int, b_bin: int) -> Tuple[int, Optional[float]]:
        """Check exact 8-sector compass bin; fall back to ±1 neighbor only if present."""
        exact = tier["sup"].get((ci8, b_bin), 0)
        if exact > 0:
            return exact, tier["lbb"].get((ci8, b_bin), tier["lbc"].get(ci8))
        best_s = 0
        best_brg = None
        for delta in (-1, 1):
            nb = (b_bin + delta) % 8
            s = tier["sup"].get((ci8, nb), 0)
            if s > best_s:
                best_s = s
                best_brg = tier["lbb"].get((ci8, nb))
        return best_s, best_brg

    def _find_tier_seed_in_buffer(
        self,
        tier,
        start_c8: int,
        start_c6: int,
        lat: float,
        lon: float,
        calc_brg: float,
        b_bin: int,
    ) -> Tuple[int, int, int, Optional[float], float, float]:
        """Search exact c8 first, then BFS Res-6 rings k=0..BUFFER_MAX_K_R6 for nearest aligned lane seed."""
        if start_c8 >= 0:
            sup, brg = self._support_near_bin(tier, start_c8, b_bin)
            if sup > 0 and brg is not None:
                g = math.exp(-((abs(circular_diff_deg(calc_brg, brg)) / HEADING_GATE_SIGMA_DEG) ** 2))
                if g > 0.05:
                    return start_c8, 0, sup, brg, g, RING_DECAY_R6[0]

        if start_c6 < 0:
            return -1, 99, 0, None, 0.0, 0.0

        nbrs6 = self.meta6["nbrs"]
        visited: Set[int] = {start_c6}
        frontier: List[int] = [start_c6]
        for k in range(BUFFER_MAX_K_R6 + 1):
            best_score = 0.0
            best_dist = float("inf")
            best_hit: Optional[Tuple[int, int, int, float, float, float]] = None
            for ci6 in frontier:
                for ci8 in self.c6_to_c8s[ci6]:
                    if k == 0:
                        sup, brg = self._support_near_bin(tier, ci8, b_bin)
                        if sup <= 0 or brg is None:
                            continue
                        d_theta = abs(circular_diff_deg(calc_brg, brg))
                        g = math.exp(-((d_theta / HEADING_GATE_SIGMA_DEG) ** 2))
                        if g <= 0.05:
                            continue
                        score = sup * g
                        d_nm = (
                            haversine_nm(lat, lon, self.c8_geo["lats"][ci8], self.c8_geo["lons"][ci8])
                            if self.c8_geo is not None else 0.0
                        )
                        if score > best_score + 1e-9 or (abs(score - best_score) <= 1e-9 and d_nm < best_dist):
                            best_score = score
                            best_dist = d_nm
                            best_hit = (ci8, k, sup, brg, g, RING_DECAY_R6[k])
                    else:
                        # Seam-safe buffered ring (bb ± 1) guarded by sup >= 3 and tight |Δθ| <= 30°
                        for delta in (0, -1, 1):
                            nb = (b_bin + delta) % 8
                            sup = tier["sup"].get((ci8, nb), 0)
                            if sup < 3:
                                continue
                            brg = tier["lbb"].get((ci8, nb), tier["lbc"].get(ci8))
                            if brg is None:
                                continue
                            d_theta = abs(circular_diff_deg(calc_brg, brg))
                            if d_theta > 30.0:
                                continue
                            g = math.exp(-((d_theta / HEADING_GATE_SIGMA_DEG) ** 2))
                            if g <= 0.05:
                                continue
                            score = sup * g
                            d_nm = (
                                haversine_nm(lat, lon, self.c8_geo["lats"][ci8], self.c8_geo["lons"][ci8])
                                if self.c8_geo is not None else 0.0
                            )
                            if score > best_score + 1e-9 or (abs(score - best_score) <= 1e-9 and d_nm < best_dist):
                                best_score = score
                                best_dist = d_nm
                                best_hit = (ci8, k, sup, brg, g, RING_DECAY_R6[k])
            if best_hit is not None:
                return best_hit
            if k < BUFFER_MAX_K_R6:
                nxt_frontier: List[int] = []
                for ci6 in frontier:
                    for nb in nbrs6[ci6]:
                        if nb not in visited:
                            visited.add(nb)
                            nxt_frontier.append(nb)
                frontier = nxt_frontier
                if not frontier:
                    break
        return -1, 99, 0, None, 0.0, 0.0

    def _propagate_tier_r6(
        self,
        tier,
        start_c8: int,
        prev_c8: int,
        b_bin: int,
        targets: Dict[int, List[int]],
        max_steps: int,
        spread_frac: float = 0.06,
    ) -> Dict[int, Dict[int, float]]:
        snaps: Dict[int, Dict[int, float]] = {}
        state_dist: Dict[Tuple[int, int], float] = {(prev_c8, start_c8): 1.0}
        mk2, mk1b = tier["mk2"], tier["mk1b"]

        for step in range(1, max_steps + 1):
            nxt: Dict[Tuple[int, int], float] = {}
            for (pc, cc), mass in state_dist.items():
                if mass < 0.0005:
                    continue
                tr = mk2.get((pc, cc))
                if not tr:
                    tr = mk1b.get((cc, b_bin))
                    if not tr:
                        # Neighbor heading bin fallback
                        for db in (-1, 1):
                            tr = mk1b.get((cc, (b_bin + db) % 8))
                            if tr:
                                break
                if tr:
                    mm = mass * (1.0 - spread_frac)
                    for di, p in tr:
                        sk = (cc, di)
                        nxt[sk] = nxt.get(sk, 0.0) + mm * p
                    nbs = [ni for ni in self.nbrs8[cc] if ni != pc]
                    if nbs:
                        sh = (mass * spread_frac) / len(nbs)
                        for ni in nbs:
                            sk = (cc, ni)
                            nxt[sk] = nxt.get(sk, 0.0) + sh
                    else:
                        nxt[(pc, cc)] = nxt.get((pc, cc), 0.0) + mass * spread_frac
                else:
                    nbs = [ni for ni in self.nbrs8[cc] if ni != pc]
                    if nbs:
                        sh = mass / len(nbs)
                        for ni in nbs:
                            sk = (cc, ni)
                            nxt[sk] = nxt.get(sk, 0.0) + sh
                    else:
                        nxt[(pc, cc)] = nxt.get((pc, cc), 0.0) + mass

            if len(nxt) > 360:
                items = sorted(nxt.items(), key=lambda x: x[1], reverse=True)[:260]
                tot = sum(v for _, v in items)
                state_dist = {k: v / tot for k, v in items} if tot > 0 else dict(items)
            else:
                tot = sum(nxt.values())
                state_dist = {k: v / tot for k, v in nxt.items()} if tot > 0 else nxt

            if step in targets:
                rolled: Dict[int, float] = {}
                for (_, cc), mass in state_dist.items():
                    c6 = self.p8to6[cc]
                    rolled[c6] = rolled.get(c6, 0.0) + mass
                for tm in targets[step]:
                    snaps[tm] = rolled
        return snaps

    def _compute_dr6(self, lat: float, lon: float, calc_sog: float, calc_brg: float, calc_rot: float, t_min: float) -> Dict[int, float]:
        eff_sog = max(calc_sog, 3.0)
        d_nm = eff_sog * (t_min / 60.0)
        # Apply mild turn-rate curve projection only on very short horizons (<= 15m)
        eff_brg = calc_brg
        if t_min <= 15 and abs(calc_rot) > 0.3:
            eff_brg = (calc_brg + 0.5 * calc_rot * min(t_min, 8.0)) % 360.0
        pred_lat, pred_lon = dest_point(lat, lon, eff_brg, d_nm)

        sigma_along = max(1.0, 0.16 * d_nm + 0.14 * math.sqrt(t_min))
        sigma_cross = max(0.85, 0.24 * d_nm + 0.18 * math.sqrt(t_min))
        max_r_nm = max(sigma_along, sigma_cross) * 3.1

        cos_lat = math.cos(math.radians(pred_lat))
        rad = math.radians(eff_brg)
        sin_c, cos_c = math.sin(rad), math.cos(rad)

        st = self.dr_step6
        dlat_max = max_r_nm / 60.0
        dlon_max = max_r_nm / (60.0 * max(0.2, cos_lat))
        ix0 = int(math.floor((pred_lon - dlon_max) / st))
        ix1 = int(math.floor((pred_lon + dlon_max) / st))
        iy0 = int(math.floor((pred_lat - dlat_max) / st))
        iy1 = int(math.floor((pred_lat + dlat_max) / st))

        lats, lons = self.meta6["lats"], self.meta6["lons"]
        inv_a = 0.5 / (sigma_along * sigma_along)
        inv_c = 0.5 / (sigma_cross * sigma_cross)

        raw: Dict[int, float] = {}
        seen: Set[int] = set()
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                cands = self.dr_grid6.get((ix, iy))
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
                    q = along * along * inv_a + cross * cross * inv_c
                    if q <= 5.0:
                        w = math.exp(-q)
                        if w > 0.002:
                            raw[ci] = w
        tot = sum(raw.values())
        return {k: v / tot for k, v in raw.items()} if tot > 0 else {}

    def _kinematic_fan_r6(self, lat: float, lon: float, calc_sog: float, calc_brg: float, t_min: float) -> List[int]:
        """Layer 1: Giant physically reachable water-only Res-6 forward cone (±55°, 1.18× speed)."""
        eff_sog = max(calc_sog, 3.0)
        max_nm = max(5.5, 1.18 * eff_sog * (t_min / 60.0))
        cos_lat = math.cos(math.radians(lat))
        dlat = max_nm / 60.0
        dlon = max_nm / (60.0 * max(0.2, cos_lat))
        st = self.dr_step6
        ix0 = int(math.floor((lon - dlon) / st))
        ix1 = int(math.floor((lon + dlon) / st))
        iy0 = int(math.floor((lat - dlat) / st))
        iy1 = int(math.floor((lat + dlat) / st))
        lats, lons, land = self.meta6["lats"], self.meta6["lons"], self.meta6["land"]
        out: List[int] = []
        seen: Set[int] = set()
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                cands = self.dr_grid6.get((ix, iy))
                if not cands:
                    continue
                for ci in cands:
                    if ci in seen:
                        continue
                    seen.add(ci)
                    if land[ci] == 1:
                        continue
                    d_nm = haversine_nm(lat, lon, lats[ci], lons[ci])
                    if d_nm > max_nm:
                        continue
                    if d_nm <= 4.0:
                        out.append(ci)
                    else:
                        br = forward_bearing_deg(lat, lon, lats[ci], lons[ci])
                        if abs(circular_diff_deg(br, calc_brg)) <= 55.0:
                            out.append(ci)
        return out

    def _compute_track_memory(
        self,
        tier,
        trailing_pings: Optional[List[Dict[str, Any]]],
        now_ep: Optional[int],
    ) -> Tuple[float, int]:
        """Trailing 1-hour recency-weighted on-track adherence score m ∈ [0, 1]."""
        if not trailing_pings:
            return 1.0, 0
        ref_ep = now_ep if now_ep is not None else trailing_pings[-1]["ep"]
        max_age_s = TRACK_LOOKBACK_MIN * 60.0
        num = 0.0
        den = 0.0
        n_used = 0
        for q in trailing_pings:
            age_s = ref_ep - q["ep"]
            if age_s < 0 or age_s > max_age_s or q["calc_sog"] < 2.0:
                continue
            age_min = age_s / 60.0
            rw = math.exp(-age_min / TRACK_DECAY_TAU_MIN)
            seed_c8, _k, _sup, _brg, g_q, decay_q = self._find_tier_seed_in_buffer(
                tier, q["i8"], q["i6"], q["lat"], q["lon"], q["calc_brg"], q["calc_bin"]
            )
            hq = (g_q * decay_q) if seed_c8 >= 0 else 0.0
            num += rw * hq
            den += rw
            n_used += 1
        if n_used == 0 or den <= 0.0:
            return 1.0, 0
        return num / den, n_used

    def compute(
        self,
        lat: float,
        lon: float,
        calc_sog: float,
        calc_brg: float,
        calc_rot: float,
        c8_idx: int,
        prev_c8_idx: int,
        imo_scale: float = 1.0,
        alpha_max: float = DEFAULT_ALPHA_MAX,
        tau_min: float = DEFAULT_TAU_MIN,
        include_layers: bool = True,
        trailing_pings: Optional[List[Dict[str, Any]]] = None,
        now_ep: Optional[int] = None,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        eff_sog = max(calc_sog, 3.0)
        b_bin = bearing_bin_8(calc_brg)

        targets: Dict[int, List[int]] = defaultdict(list)
        max_steps = 1
        for t_min in T_INTERVALS:
            st = max(1, int(round((eff_sog * (t_min / 60.0)) / HOP_DIST_NM_RES8)))
            targets[st].append(t_min)
            if st > max_steps:
                max_steps = st

        # Credibility + k<=2 Res-6 ring buffer + heading-divergence gate + 1-hour trailing track memory
        start_c6 = self.p8to6[c8_idx] if c8_idx >= 0 else -1
        seed_imo, k_imo, sup_imo_raw, brg_imo, g_imo, d_imo = self._find_tier_seed_in_buffer(
            self.imo, c8_idx, start_c6, lat, lon, calc_brg, b_bin
        )
        sup_imo = sup_imo_raw * imo_scale
        z_imo = sup_imo / (sup_imo + K_CRED_IMO) if sup_imo > 0 else 0.0
        z_imo_eff = z_imo * d_imo

        seed_type, k_type, sup_type, brg_type, g_type, d_type = self._find_tier_seed_in_buffer(
            self.typ, c8_idx, start_c6, lat, lon, calc_brg, b_bin
        )
        z_type = sup_type / (sup_type + K_CRED_TYPE) if sup_type > 0 else 0.0
        z_type_eff = z_type * d_type

        m_imo, n_mem_imo = self._compute_track_memory(self.imo, trailing_pings, now_ep)
        m_type, n_mem_type = self._compute_track_memory(self.typ, trailing_pings, now_ep)

        # Skip propagating a tier if its credibility gate is negligible
        t_mk0 = time.perf_counter()
        use_prev_imo = prev_c8_idx if (seed_imo == c8_idx and prev_c8_idx >= 0) else seed_imo
        use_prev_type = prev_c8_idx if (seed_type == c8_idx and prev_c8_idx >= 0) else seed_type
        snaps_imo = (
            self._propagate_tier_r6(self.imo, seed_imo, use_prev_imo, b_bin, targets, max_steps)
            if (seed_imo >= 0 and (z_imo_eff * g_imo * m_imo) > 0.02) else {}
        )
        snaps_type = (
            self._propagate_tier_r6(self.typ, seed_type, use_prev_type, b_bin, targets, max_steps)
            if (seed_type >= 0 and (z_type_eff * g_type * m_type) > 0.02) else {}
        )
        mk_ms = (time.perf_counter() - t_mk0) * 1000.0

        land6 = self.meta6["land"]
        lats6, lons6 = self.meta6["lats"], self.meta6["lons"]
        intervals: Dict[str, Any] = {}
        cum_max: Dict[int, float] = {}
        dr_ms = 0.0
        mask_ms = 0.0

        for t_min in T_INTERVALS:
            td0 = time.perf_counter()
            p_dr = self._compute_dr6(lat, lon, calc_sog, calc_brg, calc_rot, t_min)
            dr_ms += (time.perf_counter() - td0) * 1000.0

            tm0 = time.perf_counter()
            a_time = alpha_max * (1.0 - math.exp(-t_min / tau_min))
            w_imo = a_time * z_imo_eff * g_imo * m_imo
            w_type = max(0.0, a_time - w_imo) * z_type_eff * g_type * m_type
            w_dr = max(0.0, 1.0 - w_imo - w_type)

            p_imo = snaps_imo.get(t_min, {}) if w_imo > 0.001 else {}
            p_typ = snaps_type.get(t_min, {}) if w_type > 0.001 else {}
            keys = set(p_dr.keys()) | set(p_imo.keys()) | set(p_typ.keys())

            water_p: Dict[int, float] = {}
            for ci in keys:
                if land6[ci] == 1:
                    continue
                val = w_dr * p_dr.get(ci, 0.0) + w_imo * p_imo.get(ci, 0.0) + w_type * p_typ.get(ci, 0.0)
                if val > 1e-6:
                    water_p[ci] = val

            wtot = sum(water_p.values())
            if wtot > 0:
                water_p = {k: v / wtot for k, v in water_p.items()}
            sorted_cells = sorted(water_p.items(), key=lambda x: x[1], reverse=True)

            set50: List[int] = []
            set90: List[int] = []
            cum = 0.0
            c_lat = 0.0
            c_lon = 0.0
            for ci, p in sorted_cells:
                if cum < 0.50:
                    set50.append(ci)
                if cum < 0.90:
                    set90.append(ci)
                cum += p
                c_lat += lats6[ci] * p
                c_lon += lons6[ci] * p
                if p >= 0.002 and p > cum_max.get(ci, 0.0):
                    cum_max[ci] = p

            mask_ms += (time.perf_counter() - tm0) * 1000.0
            # Explicit 3-layer concentric funnel payloads:
            #   Layer 1 (kin_cells): giant physically reachable water fan (±55°, 1.18× speed)
            #   Layer 2 (type_cells): narrower peer Type-60 route corridors (visible whenever z_type_eff*g_type > 0.05)
            #   Layer 3 (imo_hot): this vessel's white-outlined 50% hot-spot cells (only when w_imo >= 0.05)
            kin_cells: List[int] = []
            type_cells: List[List[float]] = []
            imo_hot: List[int] = []
            imo_cells: List[List[float]] = []
            if include_layers:
                kin_cells = self._kinematic_fan_r6(lat, lon, calc_sog, calc_brg, t_min)
                raw_typ = snaps_type.get(t_min, {}) if (z_type_eff * g_type * m_type) > 0.05 else {}
                if raw_typ:
                    t_water = [(ci, p) for ci, p in raw_typ.items() if land6[ci] == 0 and p >= 0.004]
                    t_tot = sum(p for _, p in t_water)
                    if t_tot > 0:
                        type_cells = [[ci, round(p / t_tot, 4)] for ci, p in sorted(t_water, key=lambda x: x[1], reverse=True)]
                if w_imo >= 0.05:
                    raw_imo = snaps_imo.get(t_min, {})
                    i_water = [(ci, p) for ci, p in raw_imo.items() if land6[ci] == 0 and p >= 0.005]
                    i_tot = sum(p for _, p in i_water)
                    if i_tot > 0:
                        i_norm = sorted(((ci, p / i_tot) for ci, p in i_water), key=lambda x: x[1], reverse=True)
                        imo_cells = [[ci, round(p, 4)] for ci, p in i_norm]
                        c_i = 0.0
                        for ci, p in i_norm:
                            if c_i < 0.50:
                                imo_hot.append(ci)
                            c_i += p

            intervals[str(t_min)] = {
                "t_min": t_min,
                "w_imo": round(w_imo, 4),
                "w_type": round(w_type, 4),
                "w_dr": round(w_dr, 4),
                "n_water": len(sorted_cells),
                "n_50": len(set50),
                "n_90": len(set90),
                "c_lat": round(c_lat, 4),
                "c_lon": round(c_lon, 4),
                "peak_ci": sorted_cells[0][0] if sorted_cells else self.p8to6[c8_idx],
                "peak_p": round(sorted_cells[0][1], 5) if sorted_cells else 1.0,
                "set50": set50,
                "set90": set90,
                "kin_cells": kin_cells,
                "type_cells": type_cells,
                "imo_cells": imo_cells,
                "imo_hot": imo_hot,
                "cells": [
                    [
                        ci,
                        round(p_dr.get(ci, 0.0), 4),
                        round(p_imo.get(ci, 0.0), 4),
                        round(p_typ.get(ci, 0.0), 4),
                        round(p, 5),
                    ]
                    for ci, p in sorted_cells
                    if p >= 0.0008
                ],
            }

        return {
            "intervals": intervals,
            "cumulative": [[ci, round(p, 5)] for ci, p in sorted(cum_max.items(), key=lambda x: x[1], reverse=True)],
            "diag": {
                "calc_bin": b_bin,
                "calc_bin_label": BIN_NAMES_8[b_bin],
                "sup_imo": round(sup_imo, 1),
                "sup_type": sup_type,
                "g_imo": round(g_imo, 3),
                "g_type": round(g_type, 3),
                "m_imo": round(m_imo, 3),
                "m_type": round(m_type, 3),
                "n_mem": max(n_mem_imo, n_mem_type),
            },
            "timings_ms": {
                "markov": mk_ms,
                "dr": dr_ms,
                "mask": mask_ms,
                "total": (time.perf_counter() - t0) * 1000.0,
            },
        }


def get_trailing_1h(track: List[Dict[str, Any]], idx: int) -> List[Dict[str, Any]]:
    now_ep = track[idx]["ep"]
    max_age_s = TRACK_LOOKBACK_MIN * 60.0
    start = max(0, idx - 120)
    return [x for x in track[start:idx + 1] if 0 <= (now_ep - x["ep"]) <= max_age_s]


def find_ping_offset(track: List[Dict[str, Any]], start_idx: int, target_min: float) -> Optional[int]:
    tt = track[start_idx]["ep"] + target_min * 60.0
    bi, bd = None, float("inf")
    for i in range(start_idx, len(track)):
        d = abs(track[i]["ep"] - tt)
        if d < bd:
            bd = d
            bi = i
        elif track[i]["ep"] > tt + 300:
            break
    return bi if (bi is not None and bd <= 360) else None


def main():
    t_build0 = time.perf_counter()
    mask_rings, render_rings = load_coastlines()
    land_mask = LandMask(mask_rings)
    ports = load_reference_ports()
    fleet_kin, names_by_imo = load_type60_fleet()

    # Estimate Tier 1 (IMO) and Tier 2 (Type 60 fleet) kinematic Markov counts
    print("\nEstimating 2-level calculated-kinematic Markov tables...")
    imo_t2, imo_t1b, imo_lbc, imo_lbb, imo_hops = train_kinematic_counts([fleet_kin[TARGET_IMO]])
    type_t2, type_t1b, type_lbc, type_lbb, type_hops = train_kinematic_counts(list(fleet_kin.values()))
    print(f"  Tier 1 (IMO {TARGET_IMO}): {imo_hops:,} hops | mk2={len(imo_t2):,} | mk1b={len(imo_t1b):,}")
    print(f"  Tier 2 (All 5 Type-60):   {type_hops:,} hops | mk2={len(type_t2):,} | mk1b={len(type_t1b):,}")

    # Extract target voyages: HORIZON MIRACLE (Busan->Osaka) & EASTERN CAMELLIA (Busan->Hakata)
    hm_voyage = [p for p in fleet_kin[TARGET_IMO] if "2026-12-01T06:00:00Z" <= p["t"] <= "2026-12-02T01:30:00Z"]
    ec_leg = [p for p in fleet_kin[HAKATA_IMO] if "2026-12-01T13:30:00Z" <= p["t"] <= "2026-12-01T23:00:00Z"]
    print(f"  Target legs: HM Busan->Osaka = {len(hm_voyage)} pings | EC Busan->Hakata = {len(ec_leg)} pings")

    s7_origin = (34.324, 130.069)
    s7_brg = 220.0
    s7_sog = 14.5

    meta6, idx6, cells8, idx8, p8to6, nbrs8, c8_geo = build_compact_universe(
        hm_voyage, ec_leg, type_t2, land_mask, s7_origin, s7_brg, s7_sog
    )

    imo_tbl = compress_markov_tables(imo_t2, imo_t1b, imo_lbc, imo_lbb, idx8)
    type_tbl = compress_markov_tables(type_t2, type_t1b, type_lbc, type_lbb, idx8)

    for p in hm_voyage:
        p["i8"] = idx8[p["c8"]]
        p["pi8"] = idx8[p["prev_c8"]]
        p["i6"] = p8to6[p["i8"]]
    for p in ec_leg:
        p["i8"] = idx8[p["c8"]]
        p["pi8"] = idx8[p["prev_c8"]]
        p["i6"] = p8to6[p["i8"]]

    engine = ThreeTierR6Engine(meta6, p8to6, nbrs8, imo_tbl, type_tbl, c8_geo=c8_geo)

    t_end = hm_voyage[-1]["ep"]
    eligible = [i for i, p in enumerate(hm_voyage) if p["calc_sog"] >= 5.0 and (t_end - p["ep"]) >= MAX_HORIZON_MIN * 60]

    print(f"\nBenchmarking 3-tier engine across ALL {len(eligible)} eligible HORIZON MIRACLE pings...")
    pt_totals: List[float] = []
    stage_totals: Dict[str, List[float]] = defaultdict(list)
    containment = {str(t): {"total": 0, "in50": 0, "in90": 0, "in_water": 0} for t in T_INTERVALS}

    for pi in eligible:
        p = hm_voyage[pi]
        out = engine.compute(
            p["lat"], p["lon"], p["calc_sog"], p["calc_brg"], p["calc_rot"],
            p["i8"], p["pi8"], imo_scale=1.0, include_layers=False,
            trailing_pings=get_trailing_1h(hm_voyage, pi), now_ep=p["ep"],
        )
        tm = out["timings_ms"]
        pt_totals.append(tm["total"])
        for sk in ("markov", "dr", "mask"):
            stage_totals[sk].append(tm[sk])
        for t_min in T_INTERVALS:
            ai = find_ping_offset(hm_voyage, pi, t_min)
            if ai is None:
                continue
            ap = hm_voyage[ai]
            iv = out["intervals"][str(t_min)]
            d = containment[str(t_min)]
            d["total"] += 1
            if ap["i6"] in iv["set50"]:
                d["in50"] += 1
            if ap["i6"] in iv["set90"]:
                d["in90"] += 1
            if meta6["land"][ap["i6"]] == 0:
                d["in_water"] += 1

    # 5 real HORIZON MIRACLE scenarios (S1-S5) + 2 edge cases (S6 real Hakata, S7 unseen 200°)
    scenario_specs = [
        ("S1", "Busan Harbor Departure", "Leaving Busan coast into Korea Strait", 0.05, "Coastal Departure"),
        ("S2", "Korea Strait Open Water", "Open crossing — clean widening cone", 0.22, "Open Strait"),
        ("S3", "Kanmon Strait Chokepoint", "Narrow strait bend into Suo-Nada", 0.42, "Chokepoint"),
        ("S4", "Suo-Nada Basin (West Seto)", "Inland sea approach toward islands", 0.65, "Inland Basin"),
        ("S5", "Bisan / Seto Archipelago", "Dense islands approaching Osaka Bay", 0.90, "Archipelago"),
    ]
    scenarios: List[Dict[str, Any]] = []
    for sid, title, desc, frac, tag in scenario_specs:
        el_pos = min(len(eligible) - 1, max(0, int(round(frac * (len(eligible) - 1)))))
        pi = eligible[el_pos]
        p = hm_voyage[pi]
        variants = {}
        for scale_key, scale_val in (("day1", 0.0), ("wk1", 0.08), ("full", 1.0)):
            out = engine.compute(
                p["lat"], p["lon"], p["calc_sog"], p["calc_brg"], p["calc_rot"],
                p["i8"], p["pi8"], imo_scale=scale_val,
                trailing_pings=get_trailing_1h(hm_voyage, pi), now_ep=p["ep"],
            )
            for t_min in T_INTERVALS:
                iv = out["intervals"][str(t_min)]
                ai = find_ping_offset(hm_voyage, pi, t_min)
                if ai is not None:
                    ap = hm_voyage[ai]
                    iv["actual"] = {
                        "pi": ai, "t": ap["t"], "lat": ap["lat"], "lon": ap["lon"],
                        "in50": ap["i6"] in iv["set50"], "in90": ap["i6"] in iv["set90"],
                    }
                del iv["set90"]
            variants[scale_key] = {"intervals": out["intervals"], "cumulative": out["cumulative"], "diag": out["diag"]}
        scenarios.append({
            "id": sid, "title": title, "desc": desc, "tag": tag,
            "ping_idx": pi, "t": p["t"], "lat": p["lat"], "lon": p["lon"],
            "calc_sog": p["calc_sog"], "calc_brg": p["calc_brg"], "calc_rot": p["calc_rot"],
            "kind": "real_hm",
            "variants": variants,
        })

    # S6: REAL EASTERN CAMELLIA post-junction Hakata leg (~19:35Z, 34.210°N, 130.125°E)
    # HORIZON MIRACLE has 0 southbound history here — Tier 2 (Type 60) seamlessly carries it!
    s6_pi = 0
    for i, p in enumerate(ec_leg):
        if p["lat"] <= 34.23 and p["calc_sog"] >= 10.0 and 150.0 <= p["calc_brg"] <= 185.0:
            s6_pi = i
            break
    p6 = ec_leg[s6_pi]
    s6_variants = {}
    s6_summary = {}
    for scale_key, scale_val in (("day1", 0.0), ("wk1", 0.08), ("full", 1.0)):
        out = engine.compute(
            p6["lat"], p6["lon"], p6["calc_sog"], p6["calc_brg"], p6["calc_rot"],
            p6["i8"], p6["pi8"], imo_scale=scale_val,
            trailing_pings=get_trailing_1h(ec_leg, s6_pi), now_ep=p6["ep"],
        )
        for t_min in T_INTERVALS:
            iv = out["intervals"][str(t_min)]
            ai = find_ping_offset(ec_leg, s6_pi, t_min)
            if ai is not None:
                ap = ec_leg[ai]
                iv["actual"] = {
                    "pi": -1, "t": ap["t"], "lat": ap["lat"], "lon": ap["lon"],
                    "in50": ap["i6"] in iv["set50"], "in90": ap["i6"] in iv["set90"],
                }
            if scale_key == "full":
                s6_summary[str(t_min)] = {
                    "w_imo": iv["w_imo"], "w_type": iv["w_type"], "w_dr": iv["w_dr"],
                    "in50": iv.get("actual", {}).get("in50"),
                    "in90": iv.get("actual", {}).get("in90"),
                }
            del iv["set90"]
        s6_variants[scale_key] = {"intervals": out["intervals"], "cumulative": out["cumulative"], "diag": out["diag"]}

    scenarios.append({
        "id": "S6", "title": "Hakata Diversion (Tier 2 Fleet)",
        "desc": "Real EASTERN CAMELLIA leg (Type 60). HM has 0 southbound history — Type-60 fleet inherits Hakata lane.",
        "tag": "Fleet Inheritance",
        "ping_idx": -1, "t": p6["t"], "lat": p6["lat"], "lon": p6["lon"],
        "calc_sog": p6["calc_sog"], "calc_brg": p6["calc_brg"], "calc_rot": p6["calc_rot"],
        "kind": "edge_s6",
        "track_prefix": [[x["lat"], x["lon"]] for x in ec_leg[:s6_pi + 1]],
        "variants": s6_variants,
    })

    # S7: Unseen open-sea heading (200°, 14.5 kt from Korea Strait) — pure Tier 3 DR fallback!
    s2_p = hm_voyage[scenarios[1]["ping_idx"]]
    s7_variants = {}
    s7_summary = {}
    for scale_key, scale_val in (("day1", 0.0), ("wk1", 0.08), ("full", 1.0)):
        out = engine.compute(s7_origin[0], s7_origin[1], s7_sog, s7_brg, 0.0, s2_p["i8"], s2_p["pi8"], imo_scale=scale_val)
        for t_min in T_INTERVALS:
            iv = out["intervals"][str(t_min)]
            dla, dlo = dest_point(s7_origin[0], s7_origin[1], s7_brg, s7_sog * (t_min / 60.0))
            c6_id = h3.latlng_to_cell(dla, dlo, 6)
            ci6 = idx6[c6_id]
            iv["actual"] = {
                "pi": -1, "t": f"SIM+{t_min}m", "lat": round(dla, 5), "lon": round(dlo, 5),
                "in50": ci6 in iv["set50"], "in90": ci6 in iv["set90"],
            }
            if scale_key == "full":
                s7_summary[str(t_min)] = {
                    "w_imo": iv["w_imo"], "w_type": iv["w_type"], "w_dr": iv["w_dr"],
                    "in50": ci6 in iv["set50"], "in90": ci6 in iv["set90"],
                    "on_land": bool(meta6["land"][ci6] == 1),
                }
            del iv["set90"]
        s7_variants[scale_key] = {"intervals": out["intervals"], "cumulative": out["cumulative"], "diag": out["diag"]}

    scenarios.append({
        "id": "S7", "title": "Unseen SW Heading 220° (Tier 3)",
        "desc": "No IMO or Type-60 history in SW bin — giant kinematic fan only, pure DR fallback.",
        "tag": "Kinematics Only (SW)",
        "ping_idx": -1, "t": s2_p["t"], "lat": s7_origin[0], "lon": s7_origin[1],
        "calc_sog": s7_sog, "calc_brg": s7_brg, "calc_rot": 0.0,
        "kind": "edge_s7",
        "track_prefix": [[x["lat"], x["lon"]] for x in hm_voyage[:scenarios[1]["ping_idx"] + 1]],
        "variants": s7_variants,
    })

    mean_pt = statistics.mean(pt_totals)
    bench = {
        "model": "3-Tier Calculated-Kinematics Credibility Engine",
        "training_vessels": [{"imo": imo, "name": names_by_imo[imo]} for imo in sorted(fleet_kin.keys())],
        "imo_hops": imo_hops,
        "type60_hops": type_hops,
        "eligible_points": len(eligible),
        "python_single_pass_ms": {
            "mean": round(mean_pt, 3),
            "p50": pct(pt_totals, 50),
            "p95": pct(pt_totals, 95),
            "max": round(max(pt_totals), 3),
            "total_all_points_s": round(sum(pt_totals) / 1000.0, 2),
        },
        "python_by_stage_mean_ms": {k: round(statistics.mean(v), 3) for k, v in stage_totals.items()},
        "fleet_projection_1core_s": {
            "100_vessels": round(100 * mean_pt / 1000.0, 2),
            "1000_vessels": round(1000 * mean_pt / 1000.0, 2),
            "10000_vessels": round(10000 * mean_pt / 1000.0, 2),
        },
        "containment": {
            tk: {
                "n": d["total"],
                "in50_pct": round(100.0 * d["in50"] / max(1, d["total"]), 1),
                "in90_pct": round(100.0 * d["in90"] / max(1, d["total"]), 1),
                "water_pct": round(100.0 * d["in_water"] / max(1, d["total"]), 1),
            }
            for tk, d in containment.items()
        },
        "s6_real_hakata_tier2": s6_summary,
        "s7_unseen_200_tier3": s7_summary,
        "build_time_s": round(time.perf_counter() - t_build0, 2),
    }

    with open(OUT_R6_BENCH, "w", encoding="utf-8") as f:
        json.dump(bench, f, indent=2)

    print("\n=== 3-TIER CALCULATED-KINEMATICS BENCHMARK ===")
    print(f"  Per-point (8 intervals, 3 tiers): mean={bench['python_single_pass_ms']['mean']} ms | "
          f"p50={bench['python_single_pass_ms']['p50']} ms | p95={bench['python_single_pass_ms']['p95']} ms | max={bench['python_single_pass_ms']['max']} ms")
    print(f"  Stage breakdown (mean ms): {bench['python_by_stage_mean_ms']}")
    print("  HORIZON MIRACLE (n=648, calculated kinematics ONLY):")
    for t_min in T_INTERVALS:
        c = bench["containment"][str(t_min)]
        print(f"    T+{t_min:3d}m: 50%={c['in50_pct']:5.1f}% | 90%={c['in90_pct']:5.1f}% | water={c['water_pct']:5.1f}%")
    print(f"\n  S6 Real Hakata Leg ({p6['lat']:.3f},{p6['lon']:.3f}, calc_sog={p6['calc_sog']}kt, calc_brg={p6['calc_brg']}°):")
    for t_min in T_INTERVALS:
        s = s6_summary[str(t_min)]
        print(f"    T+{t_min:3d}m: w_imo={s['w_imo']:.2f} w_type={s['w_type']:.2f} w_dr={s['w_dr']:.2f} | in50={s['in50']} in90={s['in90']}")
    print(f"\n  S7 Unseen SW 220° Heading ({s7_origin[0]:.3f},{s7_origin[1]:.3f}, calc_sog={s7_sog}kt, calc_brg={s7_brg}° [SW]):")
    for t_min in T_INTERVALS:
        s = s7_summary[str(t_min)]
        print(f"    T+{t_min:3d}m: w_imo={s['w_imo']:.2f} w_type={s['w_type']:.2f} w_dr={s['w_dr']:.2f} | in50={s['in50']} in90={s['in90']} land={s['on_land']}")

    # Quick 3-layer nesting + 1h track memory sanity check at T+60m across S1..S7
    print("\n  3-Layer Funnel Nesting & 1h Track Memory @ T+60m (Day 60):")
    for sc_obj in scenarios:
        dg = sc_obj["variants"]["full"]["diag"]
        iv60 = sc_obj["variants"]["full"]["intervals"]["60"]
        print(
            f"    {sc_obj['id']} [{dg['calc_bin_label']:2s}]: "
            f"L1_kin={len(iv60['kin_cells']):3d} | L2_type={len(iv60['type_cells']):2d} | L3_imo_hot={len(iv60['imo_hot']):2d} | "
            f"m_imo={dg['m_imo']:.3f} m_type={dg['m_type']:.3f} (n={dg['n_mem']})"
        )

    payload = {
        "meta": {
            "vessel": "HORIZON MIRACLE",
            "imo": TARGET_IMO,
            "vessel_type": TARGET_VESSEL_TYPE,
            "voyage": "Busan → Osaka (+ Hakata Edge Case)",
            "bbox": list(BBOX),
            "intervals_min": T_INTERVALS,
            "hop_dist_nm": HOP_DIST_NM_RES8,
            "default_alpha_max": DEFAULT_ALPHA_MAX,
            "default_tau_min": DEFAULT_TAU_MIN,
            "k_cred_imo": K_CRED_IMO,
            "k_cred_type": K_CRED_TYPE,
            "heading_gate_sigma": HEADING_GATE_SIGMA_DEG,
            "buffer_max_k": BUFFER_MAX_K_R6,
            "ring_decay": list(RING_DECAY_R6),
            "track_lookback_min": TRACK_LOOKBACK_MIN,
            "track_decay_tau_min": TRACK_DECAY_TAU_MIN,
            "bin_names_8": BIN_NAMES_8,
            "vertex_scale": VERTEX_SCALE,
            "eligible_indices": eligible,
        },
        "land_rings": render_rings,
        "ports": ports,
        "voyage": [
            [p["t"], p["ep"], p["lat"], p["lon"], p["calc_sog"], p["calc_brg"], p["calc_rot"], p["i8"], p["pi8"], p["i6"]]
            for p in hm_voyage
        ],
        "h3_6": meta6,
        "c8_geo": c8_geo,
        "p8to6": p8to6,
        "nbrs8": nbrs8,
        "imo_tbl": {"mk2": imo_tbl[0], "mk1b": imo_tbl[1], "sup": imo_tbl[2], "lbc": imo_tbl[3], "lbb": imo_tbl[4]},
        "type_tbl": {"mk2": type_tbl[0], "mk1b": type_tbl[1], "sup": type_tbl[2], "lbc": type_tbl[3], "lbb": type_tbl[4]},
        "scenarios": scenarios,
        "benchmark": bench,
    }

    pjson = json.dumps(payload, separators=(",", ":"))
    print(f"\nPayload size: {len(pjson) / 1024 / 1024:.2f} MB")
    with open(TEMPLATE_R6_PATH, encoding="utf-8") as f:
        tpl = f.read()
    html = tpl.replace("__AIS_GAP_R6_PAYLOAD__", pjson)
    with open(OUT_R6_HTML, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Wrote standalone webpage: {OUT_R6_HTML} ({os.path.getsize(OUT_R6_HTML) / 1024 / 1024:.2f} MB)")
    print(f"Wrote benchmark report:   {OUT_R6_BENCH}")


if __name__ == "__main__":
    main()
