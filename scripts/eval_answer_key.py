"""Offline regression benchmark scoring Decision Command detectors against data/answerkey.txt.

STRICT ISOLATION: This script lives under scripts/ (outside apps/ and dist/).
Production code (apps/_shared_data/build_shared_data.py, apps/build_apps.py, *.data.js, *.html)
never reads, imports, or references answerkey.txt.
"""

from __future__ import annotations

import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import duckdb

sys.path.insert(0, r"D:\Vibe\simsim\ais_gap_cone")
sys.path.insert(0, r"D:\Vibe\simsim\apps\_shared_data")
import build_maritime_radar as bmr  # noqa: E402
import build_shared_data as bsd  # noqa: E402

ANSWER_KEY_PATH = Path(r"D:\Vibe\simsim\data\answerkey.txt")

# Expected detector type mapping per answer-key label
KEY_TYPE_MAP = {
    "OFF_CORRIDOR_DETOUR": "OFF_CORRIDOR_DETOUR",
    "IDENTITY_MULTIPLEXING": "IDENTITY_MULTIPLEXING",
    "DARK_AIS_GAP": "DARK_AIS_GAP",
    "GNSS_SPOOFING": "GNSS_SPOOFING",
}


def parse_answer_key(path: Path) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    text = path.read_text(encoding="utf-8")
    deceptive: List[Dict[str, Any]] = []
    decoys: List[Dict[str, Any]] = []

    sec1_m = re.search(r"SECTION 1:.*?={10,}\n(.*?)={10,}\nSECTION 2:", text, re.S)
    sec2_m = re.search(r"SECTION 2:.*?={10,}\n(.*)", text, re.S)
    sec1 = sec1_m.group(1) if sec1_m else ""
    sec2 = sec2_m.group(1) if sec2_m else ""

    for m in re.finditer(r"\[(\d{2})\]\s+([A-Z_]+)\s+-\s+(.+?)\s+\((IMO\d+)\)(.*?)(?=\n\[\d{2}\]|\Z)", sec1, re.S):
        code, ev_type, vessel, imo, body = m.group(1), m.group(2), m.group(3).strip(), m.group(4), m.group(5)
        lw = re.search(r"Leg Window\s*:\s*(\S+)\s*\.\.\s*(\S+)", body)
        deceptive.append({
            "code": f"[{code}]",
            "type": ev_type,
            "vessel": vessel,
            "imo": imo,
            "start_utc": lw.group(1) if lw else "",
            "end_utc": lw.group(2) if lw else "",
        })

    for m in re.finditer(r"\[(D\d{2})\]\s+([A-Z_]+)\s+-\s+(.+?)\s+\((IMO\d+)\)(.*?)(?=\n\[D\d{2}\]|\Z)", sec2, re.S):
        code, ev_type, vessel, imo, body = m.group(1), m.group(2), m.group(3).strip(), m.group(4), m.group(5)
        lw = re.search(r"Leg Window\s*:\s*(\S+)\s*\.\.\s*(\S+)", body)
        decoys.append({
            "code": f"[{code}]",
            "type": ev_type,
            "vessel": vessel,
            "imo": imo,
            "start_utc": lw.group(1) if lw else "",
            "end_utc": lw.group(2) if lw else "",
        })
    return deceptive, decoys


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def _overlaps(a_start: str, a_end: str, b_start: str, b_end: str, pad_s: int = 1800) -> bool:
    s1, e1 = _dt(a_start).timestamp() - pad_s, _dt(a_end or a_start).timestamp() + pad_s
    s2, e2 = _dt(b_start).timestamp(), _dt(b_end or b_start).timestamp()
    return s1 <= e2 and e1 >= s2


def run_slice(
    con: duckdb.DuckDBPyConnection,
    label: str,
    as_of_iso: str,
    deceptive_all: List[Dict[str, Any]],
    decoys_all: List[Dict[str, Any]],
    port_overrides: Dict[str, Dict[str, Any]],
    resolved_osm_ids: set[str],
    p_kin: str,
    p_voy: str,
    p_calls: str,
) -> List[str]:
    failures: List[str] = []
    as_of_dt = _dt(as_of_iso)
    imo_rows = con.execute(f"SELECT DISTINCT IMO FROM read_parquet('{p_kin}') ORDER BY IMO").fetchall()
    imo_order = [r[0] for r in imo_rows]

    anoms_live, q_pings, dec_gvids, _ = bsd.detect_anomalies_and_quarantine(
        con, p_kin, p_calls, as_of_dt, resolved_osm_ids, port_overrides
    )
    voyages, _tot_nm, excl_inc = bsd.build_voyages_as_of(
        con, p_voy, p_kin, p_calls, as_of_dt, port_overrides, resolved_osm_ids, q_pings
    )
    op_notices = bsd.build_operational_notices(voyages, dec_gvids)
    corridors, _cor_qp, _cor_qv = bsd.build_corridors_as_of(voyages)
    spata = bsd.build_spata_as_of(con, p_kin, imo_order, as_of_dt, q_pings)

    # Filter answer key to events starting <= as_of_dt
    exp_dec = [e for e in deceptive_all if _dt(e["start_utc"]) <= as_of_dt]
    exp_ops = [d for d in decoys_all if _dt(d["start_utc"]) <= as_of_dt]

    print(f"\n==================== {label} (AS_OF={as_of_iso}) ====================")
    print("| Key | Expected | Matched | Detail |")
    print("| :--- | :--- | :--- | :--- |")

    used_anoms = set()
    dec_hits = 0
    for ev in exp_dec:
        want_t = KEY_TYPE_MAP.get(ev["type"], ev["type"])
        match = None
        for a in anoms_live:
            if a["id"] in used_anoms:
                continue
            if a["imo"] == ev["imo"] and a["type"] == want_t and _overlaps(a["utc"], a.get("end_utc", a["utc"]), ev["start_utc"], ev["end_utc"]):
                match = a
                break
        if match is None:
            failures.append(f"{label}: MISSED deceptive event {ev['code']} {ev['type']} {ev['vessel']} ({ev['start_utc']})")
            print(f"| {ev['code']} | {ev['type']} {ev['vessel']} | **MISS** | Not detected |")
            continue
        used_anoms.add(match["id"])
        dec_hits += 1
        extra_ok = True
        note = match["id"]
        if ev["type"] == "GNSS_SPOOFING":
            sp_n = match.get("spoofed_pings", 0)
            m_kt = match.get("max_implied_kt", 0)
            m_xtd = match.get("max_xtd_nm", 0)
            note += f" (pings={sp_n}, max_kt={m_kt}, xtd={m_xtd} NM)"
            if sp_n < 300 or m_kt <= 550 or m_xtd <= 20:
                failures.append(f"{label}: {ev['code']} weak spoof episode stats: {note}")
                extra_ok = False
        elif ev["type"] == "OFF_CORRIDOR_DETOUR":
            m_xtd = match.get("max_xtd_nm", 0)
            has_l = match.get("has_loiter", False)
            note += f" (xtd={m_xtd} NM, loiter={has_l})"
            if m_xtd < 5.0 or not has_l:
                failures.append(f"{label}: {ev['code']} weak detour stats: {note}")
                extra_ok = False
        print(f"| {ev['code']} | {ev['type']} {ev['vessel']} | {'**HIT**' if extra_ok else '**WEAK**'} | {note} |")

    unmatched_anoms = [a for a in anoms_live if a["id"] not in used_anoms]
    if unmatched_anoms:
        failures.append(f"{label}: {len(unmatched_anoms)} extra/duplicate deceptive alert(s): {[a['id']+':'+a['type']+':'+a['vessel'] for a in unmatched_anoms]}")

    # Check benign decoys: 0 deceptive false positives, 100% surfaced in op_notices, 0 extra op_notices
    used_ops = set()
    ops_hits = 0
    for dc in exp_ops:
        fp = [a for a in anoms_live if a["imo"] == dc["imo"] and _overlaps(a["utc"], a.get("end_utc", a["utc"]), dc["start_utc"], dc["end_utc"], pad_s=0)]
        if fp:
            failures.append(f"{label}: FALSE POSITIVE deceptive alert on decoy {dc['code']}: {[x['id'] for x in fp]}")
        match = None
        for op in op_notices:
            if op["id"] in used_ops:
                continue
            if op["imo"] == dc["imo"] and _overlaps(op["utc"], op.get("end_utc", op["utc"]), dc["start_utc"], dc["end_utc"]):
                match = op
                break
        if match is None:
            failures.append(f"{label}: MISSED benign decoy notice {dc['code']} {dc['vessel']} ({dc['start_utc']})")
            print(f"| {dc['code']} | {dc['type']} {dc['vessel']} | **MISS** | Not in op_notices |")
        else:
            used_ops.add(match["id"])
            ops_hits += 1
            print(f"| {dc['code']} | {dc['type']} {dc['vessel']} | **BENIGN HIT** | {match['id']} ({match['detail'][:60]}…) |")

    unmatched_ops = [o for o in op_notices if o["id"] not in used_ops]
    if unmatched_ops:
        failures.append(f"{label}: {len(unmatched_ops)} extra op_notice(s): {[o['id']+':'+o['vessel']+':'+o['utc'] for o in unmatched_ops]}")

    # Hygiene assertions
    bad_boundary = [
        v["gvid"] for v in voyages
        if v["origin_id"] in ("UNRESOLVED_8730cec2bffffff", "UNRESOLVED_872e61268ffffff")
        or v["dest_id"] in ("UNRESOLVED_8730cec2bffffff", "UNRESOLVED_872e61268ffffff")
    ]
    if bad_boundary:
        failures.append(f"{label}: incomplete boundary voyages leaked: {bad_boundary}")

    bs_cor = [c for c in corridors if c["origin"] == "Busan" and c["dest"] == "Shimonoseki"]
    bs_avg_nm = bs_cor[0]["avg_nm"] if bs_cor else 0.0
    if bs_cor and bs_avg_nm >= 130.0:
        failures.append(f"{label}: Busan->Shimonoseki avg_nm still inflated: {bs_avg_nm}")

    max_hex_sog = spata["max_hex_avg_sog"]
    if max_hex_sog >= 45.0:
        failures.append(f"{label}: spatA max_hex_avg_sog still inflated: {max_hex_sog}")

    # Future timestamp check
    future_a = [a["id"] for a in anoms_live if _dt(a["utc"]) > as_of_dt]
    future_v = [v["gvid"] for v in voyages if _dt(v["arr_utc"]) > as_of_dt]
    if future_a or future_v:
        failures.append(f"{label}: future records leaked: anoms={future_a}, voyages={future_v}")

    print(
        f"\nSummary [{label}]: deceptive={dec_hits}/{len(exp_dec)} (FP={len(unmatched_anoms)}), "
        f"decoys_benign={ops_hits}/{len(exp_ops)} (extra_ops={len(unmatched_ops)}), "
        f"boundary_excl={excl_inc}, Busan->Shimonoseki avg_nm={bs_avg_nm}, "
        f"spatA max_hex_avg_sog={max_hex_sog} kt, quarantined={len(q_pings)}"
    )
    return failures


def main() -> None:
    if not ANSWER_KEY_PATH.exists():
        raise SystemExit(f"Missing answer key: {ANSWER_KEY_PATH}")
    deceptive_all, decoys_all = parse_answer_key(ANSWER_KEY_PATH)
    print(f"Parsed answer key: {len(deceptive_all)} deceptive events, {len(decoys_all)} benign decoys")

    con = duckdb.connect()
    p_kin = bmr.latest_parquet("silver/kinematics/part-*.parquet")
    p_voy = bmr.latest_parquet("silver/voyages/part-*.parquet")
    p_ports = bmr.latest_parquet("silver/ports/part-*.parquet")
    p_calls = bmr.latest_parquet("silver/port_calls/part-*.parquet")
    port_overrides, resolved_osm_ids, _ = bsd.build_osm_port_resolver(con, p_ports)

    all_failures: List[str] = []
    all_failures.extend(run_slice(
        con, "FULL 62-DAY AUDIT", "2027-01-31T23:59:59Z",
        deceptive_all, decoys_all, port_overrides, resolved_osm_ids, p_kin, p_voy, p_calls
    ))
    all_failures.extend(run_slice(
        con, "LIVE AS-OF DEC 26", "2026-12-26T15:21:46Z",
        deceptive_all, decoys_all, port_overrides, resolved_osm_ids, p_kin, p_voy, p_calls
    ))
    con.close()

    if all_failures:
        print("\nFAILURES:")
        for f in all_failures:
            print("  -", f)
        sys.exit(1)
    print("\nALL ANSWER-KEY & HYGIENE ASSERTIONS PASSED!")


if __name__ == "__main__":
    main()
