"""Automated Ground-Truth Test Suite for Pure AIS-Only Fleet Maintenance Inference.

Runs all 8 scenarios (SCEN-00 .. SCEN-07) through BOTH:
  1. ``run_ais_maintenance_inference`` (4-detector AIS-only engine with AIS-off dry-dock logic)
  2. ``run_naive_baseline`` (simple dwell>20h / gap>6h / speed<0.88x rules)

Prints a structured scorecard and exits ``0`` iff 100% of assertions pass.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from inference_engine import run_ais_maintenance_inference, run_naive_baseline  # noqa: E402
from synthetic_scenarios import (  # noqa: E402
    IMO_EASTERN,
    IMO_HORIZON,
    IMO_KOREA,
    IMO_SOUTHERN,
    IMO_STRAIT,
    IMO_YAMAGUCHI,
    build_all_scenarios,
)


def _chk(name: str, passed: bool, expected: str, actual: str) -> Dict[str, Any]:
    return {"name": name, "passed": bool(passed), "expected": expected, "actual": actual}


def evaluate_scenario(sc: Dict[str, Any], res: Dict[str, Any], naive: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return list of explicit ground-truth assertion dicts for scenario ``sc``."""
    sid = sc["id"]
    sched_by_imo = {s["imo"]: s for s in res["schedules"]}
    dd = res["dry_docks"]
    rep = res["unscheduled_repairs"]
    spd = res["speed_alerts"]
    ov = res["overlaps"]
    sis = res["sister_pairs"]
    out: List[Dict[str, Any]] = []

    if sid == "SCEN-00":
        hm = sched_by_imo.get(IMO_HORIZON)
        ss = sched_by_imo.get(IMO_SOUTHERN)
        ec = sched_by_imo.get(IMO_EASTERN)
        sf = sched_by_imo.get(IMO_STRAIT)
        ks = sched_by_imo.get(IMO_KOREA)
        yp = sched_by_imo.get(IMO_YAMAGUCHI)
        out.append(_chk("HORIZON MIRACLE weekly Sat layup", bool(hm and hm["pattern"] == "RECURRING_WEEKLY_LAYUP" and hm["dow_name"] == "Sat" and 26 <= hm["window_dwell_hrs"] <= 31), "Sat ~28.7h (HIGH)", f"{hm['dow_name']} {hm['window_dwell_hrs']}h ({hm['confidence']})" if hm else "missing"))
        out.append(_chk("SOUTHERN STAR 7 weekly Sat layup", bool(ss and ss["pattern"] == "RECURRING_WEEKLY_LAYUP" and ss["dow_name"] == "Sat" and 34 <= ss["window_dwell_hrs"] <= 39), "Sat ~36.8h (HIGH)", f"{ss['dow_name']} {ss['window_dwell_hrs']}h ({ss['confidence']})" if ss else "missing"))
        out.append(_chk("EASTERN CAMELLIA zero-buffer flag", bool(ec and ec["pattern"] == "ZERO_BUFFER_SCHEDULE"), "ZERO_BUFFER_SCHEDULE", ec["pattern"] if ec else "missing"))
        out.append(_chk("STRAIT FALCON daily overnight window", bool(sf and sf["pattern"] == "DAILY_OVERNIGHT_WINDOW" and 14 <= sf["window_dwell_hrs"] <= 18), "Daily ~16.0h", f"{sf['pattern']} {sf['window_dwell_hrs']}h" if sf else "missing"))
        out.append(_chk("KOREA SUNRISE alternating window", bool(ks and ks["pattern"] == "ALTERNATING_PORT_WINDOW"), "ALTERNATING_PORT_WINDOW", ks["pattern"] if ks else "missing"))
        out.append(_chk("YAMAGUCHI PEARL alternating window", bool(yp and yp["pattern"] == "ALTERNATING_PORT_WINDOW"), "ALTERNATING_PORT_WINDOW", yp["pattern"] if yp else "missing"))
        out.append(_chk("Busan Saturday layup overlap detected", len(ov) >= 1 and 7.0 <= ov[0]["overlap_hrs"] <= 10.5, ">=1 overlap (~8.8h)", f"{len(ov)} ({ov[0]['overlap_hrs']}h)" if ov else "0"))
        out.append(_chk("Counter-phase sister pair discovered", any({p["imo_a"], p["imo_b"]} == {IMO_KOREA, IMO_YAMAGUCHI} for p in sis), "KOREA SUNRISE <-> YAMAGUCHI PEARL", str([(p["vessel_a"], p["vessel_b"]) for p in sis])))
        out.append(_chk("Zero dry-dock false positives", len(dd) == 0, "0 dry-docks", str(len(dd))))
        out.append(_chk("Zero unscheduled repair false positives", len(rep) == 0, "0 repairs", str(len(rep))))
        out.append(_chk("Zero fouling/derating false positives", len(spd) == 0, "0 speed alerts", str(len(spd))))
        out.append(_chk("Dec 4 weather dip rejected (not fouling)", any(t["imo"] == IMO_HORIZON and t["pct_delta"] <= -15.0 for t in res["transient_slowdowns"]), ">=1 rejected dip (HM)", str(len(res["transient_slowdowns"]))))
        out.append(_chk("Naive baseline produces expected FPs", len(naive["naive_repair_flags"]) >= 15 and len(naive["naive_speed_flags"]) >= 50, ">=15 repair & >=50 speed FPs", f"rep={len(naive['naive_repair_flags'])}, spd={len(naive['naive_speed_flags'])}"))

    elif sid == "SCEN-01":
        ec_dd = [d for d in dd if d["imo"] == IMO_EASTERN and d["type"] == "INFERRED_DRY_DOCK_SILENCE"]
        d0 = ec_dd[0] if ec_dd else None
        out.append(_chk("AIS-off dry-dock silence detected (0 yard pings)", bool(d0 and d0["yard_pings_observed"] == 0 and d0["zero_yard_pings_required"]), "1 silence, 0 yard pings", f"{len(ec_dd)} ({d0['yard_pings_observed'] if d0 else 'n/a'} pings)"))
        out.append(_chk("Duration ~240h (10 days) at Busan basin", bool(d0 and 235 <= d0["ais_off_hrs"] <= 245 and d0["port_region"] == "Busan"), "240h Busan", f"{d0['ais_off_hrs']}h {d0['port_region']}" if d0 else "missing"))
        out.append(_chk("Missed scheduled cycles quantified", bool(d0 and d0["missed_scheduled_cycles"] >= 8), ">=8 missed cycles", str(d0["missed_scheduled_cycles"] if d0 else 0)))
        out.append(_chk("Post-refit sea-trial loop detected", bool(d0 and d0["sea_trial_detected"]), "True", str(d0["sea_trial_detected"] if d0 else False)))
        out.append(_chk("Antifouling speed rebound confirmed", bool(d0 and d0["antifouling_rebound_confirmed"] and d0["speed_rebound_pct"] >= 3.5), ">= +3.5% rebound", f"{d0['speed_rebound_pct']:+.2f}%" if (d0 and d0["speed_rebound_pct"] is not None) else "None"))
        out.append(_chk("Dark-AIS false positive suppressed", bool(d0 and d0["suppressed_dark_ais_false_positive"] and d0["confidence"] == "VERIFIED_SILENCE"), "VERIFIED_SILENCE", d0["confidence"] if d0 else "missing"))
        out.append(_chk("No double-counted unscheduled repair", len(rep) == 0, "0 unscheduled repairs", str(len(rep))))
        out.append(_chk("Naive baseline misclassifies as dark gap", any(g["imo"] == IMO_EASTERN and g["gap_hrs"] >= 200 for g in naive["naive_dark_gap_flags"]) and len(naive["inferred_dry_docks"]) == 0, "Flagged dark gap, 0 dry-docks", f"dark={len(naive['naive_dark_gap_flags'])}, dd={len(naive['inferred_dry_docks'])}"))

    elif sid == "SCEN-02":
        ec_f = [a for a in spd if a["imo"] == IMO_EASTERN and a["type"] == "HULL_FOULING_TREND"]
        a0 = ec_f[0] if ec_f else None
        out.append(_chk("Progressive biofouling detected", a0 is not None, "HULL_FOULING_TREND", a0["type"] if a0 else "missing"))
        out.append(_chk("Theil-Sen slope ~ -4.8%/30d", bool(a0 and -6.5 <= a0["slope_pct_per_30d"] <= -3.5), "-6.5 to -3.5%/30d", f"{a0['slope_pct_per_30d']:+.2f}%/30d" if a0 else "n/a"))
        out.append(_chk("Strong monotonic correlation (rho <= -0.80)", bool(a0 and a0["spearman_rho"] <= -0.80), "<= -0.80", f"{a0['spearman_rho']:.3f}" if a0 else "n/a"))
        out.append(_chk("Cubic-law fuel penalty >= +25%", bool(a0 and a0["excess_power_penalty_pct"] >= 25.0), ">= +25%", f"+{a0['excess_power_penalty_pct']:.1f}%" if a0 else "n/a"))
        out.append(_chk("Zero dry-dock / repair false positives", len(dd) == 0 and len(rep) == 0, "0 DD, 0 repairs", f"{len(dd)} DD, {len(rep)} rep"))

    elif sid == "SCEN-03":
        ks_r = [r for r in rep if r["imo"] == IMO_KOREA]
        r0 = ks_r[0] if ks_r else None
        out.append(_chk("Unscheduled Busan repair detected", bool(r0 and 41 <= r0["dwell_hrs"] <= 44 and r0["port_name"] == "Busan"), "42.5h Busan", f"{r0['dwell_hrs']}h {r0['port_name']}" if r0 else "missing"))
        out.append(_chk("Inbound limp-in corroborated (~ -24%)", bool(r0 and r0["limp_in_confirmed"]), "True (<= -15%)", f"{r0['limp_in_confirmed']} ({r0['inbound_speed_pct']}%)" if r0 else "n/a"))
        out.append(_chk("Outbound recovery corroborated", bool(r0 and r0["post_repair_recovery"]), "True (+-4%)", f"{r0['post_repair_recovery']} ({r0['outbound_speed_pct']}%)" if r0 else "n/a"))
        out.append(_chk("Sister-ship backup identified", bool(r0 and r0["sister_backup"] == "YAMAGUCHI PEARL"), "YAMAGUCHI PEARL", str(r0["sister_backup"] if r0 else None)))
        out.append(_chk("No fouling/dry-dock false positives", len(dd) == 0 and len(spd) == 0, "0 DD, 0 speed", f"{len(dd)} DD, {len(spd)} spd"))

    elif sid == "SCEN-04":
        sf_d = [a for a in spd if a["imo"] == IMO_STRAIT and a["type"] == "SUSTAINED_PROPULSION_DERATING"]
        d0 = sf_d[0] if sf_d else None
        out.append(_chk("Sustained propulsion derating detected", d0 is not None, "SUSTAINED_PROPULSION_DERATING", d0["type"] if d0 else "missing"))
        out.append(_chk("Step-down median ~ -11.5%", bool(d0 and -13.5 <= d0["step_median_pct"] <= -9.5), "-13.5 to -9.5%", f"{d0['step_median_pct']:+.2f}%" if d0 else "n/a"))
        out.append(_chk("8 consecutive legs flagged", bool(d0 and d0["consec_below_step"] == 8), "8 legs", str(d0["consec_below_step"] if d0 else 0)))
        out.append(_chk("Zero dry-dock / repair false positives", len(dd) == 0 and len(rep) == 0, "0 DD, 0 repairs", f"{len(dd)} DD, {len(rep)} rep"))

    elif sid == "SCEN-05":
        ss_dd = [d for d in dd if d["imo"] == IMO_SOUTHERN and d["type"] == "INFERRED_DRY_DOCK_SILENCE"]
        d0 = ss_dd[0] if ss_dd else None
        ss_pre_f = [a for a in spd if a["imo"] == IMO_SOUTHERN and a["type"] == "HULL_FOULING_TREND" and a["is_pre_drydock_segment"]]
        ss_post = [a for a in spd if a["imo"] == IMO_SOUTHERN and not a["is_pre_drydock_segment"]]
        out.append(_chk("Ulsan 7d AIS-off dry-dock detected (0 yard pings)", bool(d0 and d0["port_region"] == "Ulsan" and 165 <= d0["ais_off_hrs"] <= 171 and d0["yard_pings_observed"] == 0), "168h Ulsan, 0 pings", f"{d0['ais_off_hrs']}h {d0['port_region']} ({d0['yard_pings_observed']} pings)" if d0 else "missing"))
        out.append(_chk("Post-dock antifouling rebound >= +5%", bool(d0 and d0["antifouling_rebound_confirmed"] and d0["speed_rebound_pct"] >= 5.0), ">= +5.0%", f"{d0['speed_rebound_pct']:+.2f}%" if (d0 and d0["speed_rebound_pct"] is not None) else "None"))
        out.append(_chk("Pre-dock fouling segment detected", len(ss_pre_f) == 1, "1 pre-dock fouling", str(len(ss_pre_f))))
        out.append(_chk("Post-dock segment clean (0 alerts)", len(ss_post) == 0, "0 post-dock alerts", str(len(ss_post))))
        out.append(_chk("No unscheduled repair double-count", len(rep) == 0, "0 repairs", str(len(rep))))

    elif sid == "SCEN-06":
        open_sea_rej = [g for g in res["rejected_dark_gaps"] if g["gap_id"] == "SYNTH_GAP_OPENSEA_CTRL"]
        out.append(_chk("Open-sea dark gap rejected (security only)", len(open_sea_rej) == 1 and open_sea_rej[0]["classification"] == "OPEN_SEA_DARK_GAP", "OPEN_SEA_DARK_GAP", str([g["classification"] for g in open_sea_rej])))
        out.append(_chk("Single-leg -22% typhoon dip filtered", any(t["imo"] == IMO_SOUTHERN and t["pct_delta"] <= -18.0 for t in res["transient_slowdowns"]), ">=1 transient dip (SS7)", str(len([t for t in res["transient_slowdowns"] if t["imo"] == IMO_SOUTHERN]))))
        out.append(_chk("Zero dry-dock false positives", len(dd) == 0, "0 dry-docks", str(len(dd))))
        out.append(_chk("Zero unscheduled repair FPs (+4h customs OK)", len(rep) == 0, "0 repairs", str(len(rep))))
        out.append(_chk("Zero fouling/derating false positives", len(spd) == 0, "0 speed alerts", str(len(spd))))
        out.append(_chk("Naive baseline triggers expected dark/repair FPs", len(naive["naive_dark_gap_flags"]) >= 1 and len(naive["naive_repair_flags"]) >= 15, ">=1 dark & >=15 repair FPs", f"dark={len(naive['naive_dark_gap_flags'])}, rep={len(naive['naive_repair_flags'])}"))

    elif sid == "SCEN-07":
        hm = sched_by_imo.get(IMO_HORIZON)
        ss = sched_by_imo.get(IMO_SOUTHERN)
        out.append(_chk("26d slice still finds Sat layup (HM)", bool(hm and hm["pattern"] == "RECURRING_WEEKLY_LAYUP" and hm["confidence"] == "MEDIUM"), "MEDIUM (3-5 wks)", f"{hm['confidence']} ({hm['weeks_observed']}/{hm['weeks_total']} wks)" if hm else "missing"))
        out.append(_chk("26d slice still finds Sat layup (SS7)", bool(ss and ss["pattern"] == "RECURRING_WEEKLY_LAYUP" and ss["confidence"] == "MEDIUM"), "MEDIUM (3-5 wks)", f"{ss['confidence']} ({ss['weeks_observed']}/{ss['weeks_total']} wks)" if ss else "missing"))
        out.append(_chk("Zero maintenance false positives on 26d", len(dd) == 0 and len(rep) == 0 and len(spd) == 0, "0 DD / 0 rep / 0 spd", f"{len(dd)}/{len(rep)}/{len(spd)}"))

    return out


def main() -> int:
    print("Loading 8 maintenance inference scenarios (pure AIS-only, zero answerkey access)...")
    scenarios = build_all_scenarios()
    total_chk = 0
    total_pass = 0
    failed_items: List[str] = []

    print("\n" + "=" * 96)
    print(f"{'SCENARIO':<10} {'PASS/TOT':<10} {'LAYUP':<7} {'AIS-DD':<7} {'REPAIR':<7} {'SPD':<5} {'NAIVE':<7} {'TITLE'}")
    print("-" * 96)
    for sc in scenarios:
        res = run_ais_maintenance_inference(sc["snapshot"])
        naive = run_naive_baseline(sc["snapshot"])
        checks = evaluate_scenario(sc, res, naive)
        passed = sum(1 for c in checks if c["passed"])
        total_chk += len(checks)
        total_pass += passed
        sm = res["summary"]
        print(
            f"{sc['id']:<10} {passed:>2}/{len(checks):<7} "
            f"{sm['routine_windows_total']:<7} {sm['dry_docks']:<7} {sm['unscheduled_repairs']:<7} "
            f"{sm['fouling_alerts'] + sm['derating_alerts']:<5} {naive['total_flags']:<7} {sc['short_title']}"
        )
        for c in checks:
            if not c["passed"]:
                failed_items.append(f"[{sc['id']}] {c['name']}: expected={c['expected']} actual={c['actual']}")
    print("=" * 96)
    print(f"OVERALL ASSERTIONS: {total_pass}/{total_chk} PASSED")
    if failed_items:
        print("\nFAILURES:")
        for f in failed_items:
            print("  FAIL:", f)
        return 1
    print("ALL SCENARIOS PASSED (100% recall, 0 false positives on SCEN-00 & SCEN-06).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
