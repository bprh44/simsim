"""Synthetic Ground-Truth Stress Scenarios for Pure AIS-Only Maintenance Testing.

Clones the real 62-day Busan Ferry Fleet ``FleetSnapshot`` via ``copy.deepcopy``
and injects realistic maintenance events—explicitly modeling **AIS-off dry-dock
blackouts with ZERO shipyard pings**—so detectors are stress-tested on phenomena
that either exceed a 2-month horizon or occur off-transponder.
"""

from __future__ import annotations

import copy
import random
from datetime import timedelta
from typing import Any, Dict, List

from inference_engine import fmt_utc, haversine_nm, load_real_fleet_snapshot, parse_utc, sun0_dow

IMO_HORIZON = "IMO9022611"
IMO_SOUTHERN = "IMO9323857"
IMO_KOREA = "IMO9622588"
IMO_STRAIT = "IMO9725067"
IMO_EASTERN = "IMO9896440"
IMO_YAMAGUCHI = "IMO9966269"


def _filter_window(snap: Dict[str, Any], imo: str, t_start_iso: str, t_end_iso: str) -> None:
    """Drop port calls and voyages of ``imo`` strictly inside an AIS-off blackout span."""
    t0, t1 = parse_utc(t_start_iso), parse_utc(t_end_iso)
    snap["port_calls"] = [
        c
        for c in snap["port_calls"]
        if not (c["imo"] == imo and parse_utc(c["arrival_utc"]) >= t0 and parse_utc(c["departure_utc"]) <= t1)
    ]
    snap["voyages"] = [
        v
        for v in snap["voyages"]
        if not (v["imo"] == imo and parse_utc(v["departure_utc"]) >= t0 and parse_utc(v["arrival_utc"]) <= t1)
    ]


def _make_scen_01_ais_off_drydock(base: Dict[str, Any]) -> Dict[str, Any]:
    """SCEN-01: EASTERN CAMELLIA turns AIS OFF at Busan Ferry Pier for 10 days (0 yard pings).

    Models realistic dead-ship tug tow from Busan passenger pier -> Yeongdo dry-dock ->
    back to Busan pier with transponder powered completely off, followed by a 2.0h
    sea-trial loop (Busan -> Busan) and +5.2% antifouling speed rebound.
    """
    s = copy.deepcopy(base)
    t_off, t_on = "2027-01-10T09:00:00Z", "2027-01-20T09:00:00Z"
    dt_off, dt_on = parse_utc(t_off), parse_utc(t_on)
    _filter_window(s, IMO_EASTERN, t_off, t_on)

    # Trim any call straddling the blackout edges cleanly
    for c in s["port_calls"]:
        if c["imo"] != IMO_EASTERN:
            continue
        if parse_utc(c["arrival_utc"]) < dt_off < parse_utc(c["departure_utc"]):
            c["departure_utc"] = t_off
            c["dwell_hrs"] = round((dt_off - parse_utc(c["arrival_utc"])).total_seconds() / 3600.0, 2)
        elif parse_utc(c["arrival_utc"]) < dt_on < parse_utc(c["departure_utc"]):
            c["arrival_utc"] = t_on
            c["dwell_hrs"] = round((parse_utc(c["departure_utc"]) - dt_on).total_seconds() / 3600.0, 2)

    # Apply mild -4.5% pre-dock fouling and +0.7% clean post-dock hull (+5.2% rebound!)
    rng = random.Random(101)
    for v in s["voyages"]:
        if v["imo"] != IMO_EASTERN or v.get("deceptive_quarantined") or v.get("is_offshore_endpoint"):
            continue
        vd = parse_utc(v["departure_utc"])
        jit = rng.uniform(-0.004, 0.004)
        if vd < dt_off:
            # Gradual mild drag approaching -4.5% right before Jan 10 blackout
            prog = max(0.0, min(1.0, (vd - parse_utc(s["start_utc"])).total_seconds() / (dt_off - parse_utc(s["start_utc"])).total_seconds()))
            factor = 1.0 - 0.045 * prog + jit
            v["avg_sog_kt"] = round(v["avg_sog_kt"] * factor, 2)
        elif vd >= dt_on:
            factor = 1.0 + 0.007 + jit
            v["avg_sog_kt"] = round(v["avg_sog_kt"] * factor, 2)

    # Add a 2.0h post-refit sea-trial loop (Busan -> Busan) immediately after AIS returns
    s["voyages"].append(
        {
            "voyage_id": "SYNTH_SEATRIAL_EC_01",
            "imo": IMO_EASTERN,
            "vessel_name": "EASTERN CAMELLIA",
            "origin_port_id": "WPI_60390",
            "origin_port": "Busan",
            "destination_port_id": "WPI_60390",
            "destination_port": "Busan",
            "departure_utc": "2027-01-20T11:30:00Z",
            "arrival_utc": "2027-01-20T13:30:00Z",
            "distance_nm": 28.4,
            "duration_hrs": 2.0,
            "avg_sog_kt": 14.2,
            "deceptive_quarantined": False,
            "is_offshore_endpoint": False,
            "origin_match_status": "MATCHED_WPI",
            "dest_match_status": "MATCHED_WPI",
            "source": "SYNTH_INJECTED",
        }
    )

    # Inject 240h AIS-off blackout right at Busan Ferry Pier (35.100, 129.033) — ZERO shipyard pings!
    s["ais_gaps"].append(
        {
            "gap_id": "SYNTH_GAP_EC_DD01",
            "imo": IMO_EASTERN,
            "vessel_name": "EASTERN CAMELLIA",
            "start_utc": t_off,
            "end_utc": t_on,
            "gap_hrs": 240.0,
            "start_lat": 35.1002,
            "start_lon": 129.0334,
            "end_lat": 35.1011,
            "end_lon": 129.0342,
            "start_sog_kt": 0.0,
            "end_sog_kt": 0.2,
            "disp_nm": round(haversine_nm(35.1002, 129.0334, 35.1011, 129.0342), 2),
            "yard_pings_observed": 0,
            "source": "SYNTH_INJECTED",
        }
    )
    return s


def _make_scen_02_biofouling(base: Dict[str, Any]) -> Dict[str, Any]:
    """SCEN-02: EASTERN CAMELLIA progressive hull biofouling (0% -> -9.8% over 62d)."""
    s = copy.deepcopy(base)
    rng = random.Random(202)
    t0 = parse_utc(s["start_utc"])
    span_s = max(1.0, (parse_utc(s["as_of_utc"]) - t0).total_seconds())
    for v in s["voyages"]:
        if v["imo"] != IMO_EASTERN or v.get("deceptive_quarantined") or v.get("is_offshore_endpoint"):
            continue
        frac = max(0.0, min(1.0, (parse_utc(v["departure_utc"]) - t0).total_seconds() / span_s))
        decay = -0.098 * frac
        jit = rng.uniform(-0.12, 0.12)
        v["avg_sog_kt"] = round(max(1.0, v["avg_sog_kt"] * (1.0 + decay) + jit), 2)
        v["duration_hrs"] = round(v["distance_nm"] / max(v["avg_sog_kt"], 0.5), 2)
    return s


def _make_scen_03_unscheduled_repair(base: Dict[str, Any]) -> Dict[str, Any]:
    """SCEN-03: KOREA SUNRISE limp-in (-24%) & unexpected 42.5h Busan repair stay on Jan 14."""
    s = copy.deepcopy(base)
    target_call = None
    for c in s["port_calls"]:
        if c["imo"] == IMO_KOREA and c["port_id"] == "WPI_60390" and c["arrival_utc"].startswith("2027-01-14"):
            target_call = c
            break
    if target_call is None:
        # Fallback to closest mid-Jan Busan call
        cands = [c for c in s["port_calls"] if c["imo"] == IMO_KOREA and c["port_id"] == "WPI_60390" and "2027-01-1" in c["arrival_utc"]]
        target_call = cands[0]

    arr_dt = parse_utc(target_call["arrival_utc"])
    new_dep = arr_dt + timedelta(hours=42.5)
    old_dep = parse_utc(target_call["departure_utc"])
    target_call["departure_utc"] = fmt_utc(new_dep)
    target_call["dwell_hrs"] = 42.5
    target_call["source"] = "SYNTH_INJECTED"

    # Drop the single skipped Shimonoseki rotation overlapped by the 42.5h repair stay
    s["port_calls"] = [
        c
        for c in s["port_calls"]
        if not (c["imo"] == IMO_KOREA and c["call_id"] != target_call["call_id"] and old_dep <= parse_utc(c["arrival_utc"]) < new_dep)
    ]

    # Modify inbound leg to limp-in (-24%) and drop overlapped departure leg
    in_leg = None
    for v in s["voyages"]:
        if v["imo"] != IMO_KOREA or v.get("deceptive_quarantined"):
            continue
        va = parse_utc(v["arrival_utc"])
        if arr_dt - timedelta(hours=6) <= va <= arr_dt + timedelta(hours=1):
            in_leg = v
    if in_leg:
        in_leg["avg_sog_kt"] = round(in_leg["avg_sog_kt"] * 0.76, 2)
        in_leg["duration_hrs"] = round(in_leg["distance_nm"] / in_leg["avg_sog_kt"], 2)
        in_leg["source"] = "SYNTH_INJECTED"

    s["voyages"] = [
        v
        for v in s["voyages"]
        if not (v["imo"] == IMO_KOREA and old_dep - timedelta(hours=1) <= parse_utc(v["departure_utc"]) < new_dep - timedelta(hours=2))
    ]
    # Add post-repair outbound recovery leg at normal 10.6 kt
    s["voyages"].append(
        {
            "voyage_id": "SYNTH_RECOVER_KS_03",
            "imo": IMO_KOREA,
            "vessel_name": "KOREA SUNRISE",
            "origin_port_id": "WPI_60390",
            "origin_port": "Busan",
            "destination_port_id": "WPI_61700",
            "destination_port": "Shimonoseki",
            "departure_utc": fmt_utc(new_dep + timedelta(minutes=10)),
            "arrival_utc": fmt_utc(new_dep + timedelta(hours=11.2)),
            "distance_nm": 118.2,
            "duration_hrs": 11.15,
            "avg_sog_kt": 10.6,
            "deceptive_quarantined": False,
            "is_offshore_endpoint": False,
            "origin_match_status": "MATCHED_WPI",
            "dest_match_status": "MATCHED_WPI",
            "source": "SYNTH_INJECTED",
        }
    )
    return s


def _make_scen_04_derating(base: Dict[str, Any]) -> Dict[str, Any]:
    """SCEN-04: STRAIT FALCON -11.5% step-down propulsion/waterjet derating across last 8 legs."""
    s = copy.deepcopy(base)
    sf_legs = [
        v
        for v in s["voyages"]
        if v["imo"] == IMO_STRAIT and not v.get("deceptive_quarantined") and not v.get("is_offshore_endpoint")
    ]
    sf_legs.sort(key=lambda x: x["departure_utc"])
    for v in sf_legs[-8:]:
        v["avg_sog_kt"] = round(v["avg_sog_kt"] * 0.885, 2)
        v["duration_hrs"] = round(v["distance_nm"] / v["avg_sog_kt"], 2)
        v["source"] = "SYNTH_INJECTED"
    return s


def _make_scen_05_full_lifecycle(base: Dict[str, Any]) -> Dict[str, Any]:
    """SCEN-05: SOUTHERN STAR 7 fouling (-7.5%) -> 7d AIS-off Ulsan blackout -> +7.8% reset."""
    s = copy.deepcopy(base)
    t_off, t_on = "2027-01-09T06:00:00Z", "2027-01-16T06:00:00Z"
    dt_off, dt_on = parse_utc(t_off), parse_utc(t_on)
    t0 = parse_utc(s["start_utc"])
    _filter_window(s, IMO_SOUTHERN, t_off, t_on)

    rng = random.Random(505)
    pre_span = max(1.0, (dt_off - t0).total_seconds())
    for v in s["voyages"]:
        if v["imo"] != IMO_SOUTHERN or v.get("deceptive_quarantined") or v.get("is_offshore_endpoint"):
            continue
        vd = parse_utc(v["departure_utc"])
        if vd < dt_off:
            frac = max(0.0, min(1.0, (vd - t0).total_seconds() / pre_span))
            v["avg_sog_kt"] = round(v["avg_sog_kt"] * (1.0 - 0.075 * frac) + rng.uniform(-0.06, 0.06), 2)
        elif vd >= dt_on:
            # Post dry-dock antifouling reset to fresh hull speed (13.95 kt vs ~13.9 nominal)
            v["avg_sog_kt"] = round(13.95 + rng.uniform(-0.05, 0.05), 2)

    s["ais_gaps"].append(
        {
            "gap_id": "SYNTH_GAP_SS7_ULSAN_DD",
            "imo": IMO_SOUTHERN,
            "vessel_name": "SOUTHERN STAR 7",
            "start_utc": t_off,
            "end_utc": t_on,
            "gap_hrs": 168.0,
            "start_lat": 35.5015,
            "start_lon": 129.4180,
            "end_lat": 35.5030,
            "end_lon": 129.4220,
            "start_sog_kt": 0.4,
            "end_sog_kt": 0.6,
            "disp_nm": round(haversine_nm(35.5015, 129.4180, 35.5030, 129.4220), 2),
            "yard_pings_observed": 0,
            "source": "SYNTH_INJECTED",
        }
    )
    return s


def _make_scen_06_negative_control(base: Dict[str, Any]) -> Dict[str, Any]:
    """SCEN-06: Adversarial negative control — must produce ZERO maintenance false positives.

    Injects:
      * Open-sea 6.5h dark AIS gap (26.4 NM displacement, underway 14 kt)
      * Single-leg -22% typhoon slowdown followed by immediate recovery
      * Normal +4h customs delay on top of baseline
      * Normal HORIZON MIRACLE Saturday 29h layup (already present in real baseline)
    """
    s = copy.deepcopy(base)
    s["ais_gaps"].append(
        {
            "gap_id": "SYNTH_GAP_OPENSEA_CTRL",
            "imo": IMO_YAMAGUCHI,
            "vessel_name": "YAMAGUCHI PEARL",
            "start_utc": "2027-01-12T14:00:00Z",
            "end_utc": "2027-01-12T20:30:00Z",
            "gap_hrs": 6.5,
            "start_lat": 34.450,
            "start_lon": 129.950,
            "end_lat": 34.210,
            "end_lon": 130.380,
            "start_sog_kt": 14.0,
            "end_sog_kt": 13.8,
            "disp_nm": round(haversine_nm(34.450, 129.950, 34.210, 130.380), 2),
            "yard_pings_observed": 0,
            "source": "SYNTH_INJECTED",
        }
    )
    # Single-leg -22% typhoon dip on SOUTHERN STAR 7 mid-Jan (immediately followed by normal 13.9 kt)
    ss_legs = [
        v
        for v in s["voyages"]
        if v["imo"] == IMO_SOUTHERN and not v.get("deceptive_quarantined") and not v.get("is_offshore_endpoint")
    ]
    ss_legs.sort(key=lambda x: x["departure_utc"])
    if len(ss_legs) > 25:
        ss_legs[24]["avg_sog_kt"] = round(ss_legs[24]["avg_sog_kt"] * 0.78, 2)
        ss_legs[24]["source"] = "SYNTH_INJECTED"

    # Mild +4.0h customs delay on EASTERN CAMELLIA at Hakata (should remain far below unscheduled threshold)
    ec_calls = [c for c in s["port_calls"] if c["imo"] == IMO_EASTERN and c["port_id"] == "WPI_62430"]
    if len(ec_calls) > 20:
        ec_calls[20]["dwell_hrs"] = round(ec_calls[20]["dwell_hrs"] + 4.0, 2)
        ec_calls[20]["departure_utc"] = fmt_utc(parse_utc(ec_calls[20]["arrival_utc"]) + timedelta(hours=ec_calls[20]["dwell_hrs"]))
        ec_calls[20]["source"] = "SYNTH_INJECTED"

    return s


def build_all_scenarios() -> List[Dict[str, Any]]:
    """Build all 8 scenarios (SCEN-00 .. SCEN-07) with ground-truth descriptions."""
    base_62 = load_real_fleet_snapshot("full")
    base_26 = load_real_fleet_snapshot("2026-12-26T15:21:46Z")

    return [
        {
            "id": "SCEN-00",
            "short_title": "Real 62-Day Fleet Baseline",
            "title": "SCEN-00 · Real 62-Day Fleet Baseline (Unmodified AIS)",
            "subtitle": "All 6 vessels across 2026-12-01 – 2027-01-31 (9 weekends, 225k pings). Zero synthetic injections.",
            "badge": "REAL DATA",
            "accent": "#38bdf8",
            "expected_fp": 0,
            "snapshot": base_62,
        },
        {
            "id": "SCEN-01",
            "short_title": "AIS-Off Dry-Dock (0 Yard Pings)",
            "title": "SCEN-01 · AIS-Off Dry-Dock Silence (Dead-Ship Tow from Busan Pier)",
            "subtitle": "EASTERN CAMELLIA shuts AIS OFF for 240h right at Busan Ferry Pier (0 pings in any shipyard), runs a 2.0h sea trial on return, and rebounds +5.2%.",
            "badge": "AIS-OFF DD",
            "accent": "#a78bfa",
            "expected_fp": 0,
            "snapshot": _make_scen_01_ais_off_drydock(base_62),
        },
        {
            "id": "SCEN-02",
            "short_title": "Progressive Hull Biofouling",
            "title": "SCEN-02 · Progressive Hull Biofouling Ramp (62d, 0% → -9.8%)",
            "subtitle": "EASTERN CAMELLIA suffers ~-4.8%/30d speed decay across BOTH directional lanes (12.7 kt & 18.8 kt) with realistic jitter.",
            "badge": "FOULING",
            "accent": "#f59e0b",
            "expected_fp": 0,
            "snapshot": _make_scen_02_biofouling(base_62),
        },
        {
            "id": "SCEN-03",
            "short_title": "Unscheduled Breakdown",
            "title": "SCEN-03 · Unscheduled Mechanical Breakdown + Limp-Home Repair",
            "subtitle": "KOREA SUNRISE limps into Busan at -24% (8.05 kt), holds berth 42.5h (skipping 1 rotation vs 14.0h norm), then recovers.",
            "badge": "BREAKDOWN",
            "accent": "#f43f5e",
            "expected_fp": 0,
            "snapshot": _make_scen_03_unscheduled_repair(base_62),
        },
        {
            "id": "SCEN-04",
            "short_title": "Sustained HSC Derating",
            "title": "SCEN-04 · Sustained Propulsion Derating (Waterjet Cutout)",
            "subtitle": "STRAIT FALCON steps down -11.5% across its final 8 consecutive voyages spanning both Hitakatsu and Izuhara lanes.",
            "badge": "DERATING",
            "accent": "#fb923c",
            "expected_fp": 0,
            "snapshot": _make_scen_04_derating(base_62),
        },
        {
            "id": "SCEN-05",
            "short_title": "Full Dry-Dock Lifecycle",
            "title": "SCEN-05 · Full Lifecycle: Fouling → 7d Ulsan AIS-Off → Speed Reset",
            "subtitle": "SOUTHERN STAR 7 fouls to -7.5%, goes dark 168h off Ulsan approach (0 yard pings), then resets to clean 13.95 kt.",
            "badge": "LIFECYCLE",
            "accent": "#34d399",
            "expected_fp": 0,
            "snapshot": _make_scen_05_full_lifecycle(base_62),
        },
        {
            "id": "SCEN-06",
            "short_title": "Adversarial Control (0 FP)",
            "title": "SCEN-06 · Adversarial Negative Control (Zero False-Positive Gate)",
            "subtitle": "Injects 6.5h open-sea dark gap (26 NM disp, 14 kt), 1-leg -22% typhoon dip & +4h customs delay alongside normal weekly layups.",
            "badge": "0 FP GATE",
            "accent": "#94a3b8",
            "expected_fp": 0,
            "snapshot": _make_scen_06_negative_control(base_62),
        },
        {
            "id": "SCEN-07",
            "short_title": "26-Day Live Cutoff Check",
            "title": "SCEN-07 · Horizon Sensitivity Check (26-Day Live Cutoff · 2026-12-26)",
            "subtitle": "Same pure AIS inference limited to 26 days (4 weekends) showing MEDIUM vs HIGH confidence scaling vs 62d.",
            "badge": "HORIZON",
            "accent": "#22d3ee",
            "expected_fp": 0,
            "snapshot": base_26,
        },
    ]
