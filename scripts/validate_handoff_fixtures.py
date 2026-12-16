"""
Zero-side-effect fixture validator for Foundry /flow handoff verification.
Redirects `duckdb_engine` paths into isolated temporary directories so the live
workspace database (`data/datalake.duckdb`) is never modified.
"""

import csv
import json
import os
import shutil
import sys
import tempfile

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES_DIR = os.path.join(BASE_DIR, "handoff", "fixtures")
sys.path.insert(0, BASE_DIR)

import duckdb_engine as de


def run_fixture(expected_path: str) -> None:
    with open(expected_path, "r", encoding="utf-8") as fp:
        exp = json.load(fp)

    name = exp["fixture_name"]
    input_csv = os.path.join(FIXTURES_DIR, exp["input_file"])
    if not os.path.exists(input_csv):
        raise AssertionError(f"[{name}] Missing input fixture: {input_csv}")

    with open(input_csv, "r", encoding="utf-8") as fp:
        raw_row_count = sum(1 for _ in csv.DictReader(fp))

    with tempfile.TemporaryDirectory(prefix=f"simsim_{name}_") as tmp_dir:
        raw_dir = os.path.join(tmp_dir, "raw")
        bronze_dir = os.path.join(tmp_dir, "bronze")
        silver_dir = os.path.join(tmp_dir, "silver")
        gold_dir = os.path.join(tmp_dir, "gold")
        os.makedirs(raw_dir, exist_ok=True)
        shutil.copy2(input_csv, os.path.join(raw_dir, os.path.basename(input_csv)))

        orig_paths = (de.DATA_DIR, de.RAW_DIR, de.BRONZE_DIR, de.SILVER_DIR, de.GOLD_DIR, de.DB_PATH)
        try:
            de.DATA_DIR = tmp_dir
            de.RAW_DIR = raw_dir
            de.BRONZE_DIR = bronze_dir
            de.SILVER_DIR = silver_dir
            de.GOLD_DIR = gold_dir
            de.DB_PATH = os.path.join(tmp_dir, "datalake.duckdb")

            de.execute_lakehouse_build()
            status = de.query_lakehouse_status()
            voyages = de.query_voyages(limit=100)
            anomalies = de.query_anomalies(limit=100)
            corridors = de.query_corridor_kpis()
            markov = de.query_markov_predictions(limit=100)
            with open(os.path.join(gold_dir, "fleet", "fleet_current_state.json"), "r", encoding="utf-8") as fp:
                fleet = json.load(fp)
        finally:
            (de.DATA_DIR, de.RAW_DIR, de.BRONZE_DIR, de.SILVER_DIR, de.GOLD_DIR, de.DB_PATH) = orig_paths

    metrics = status.get("metrics", {})

    # 1. Bronze assertions
    b_exp = exp.get("bronze", {})
    if "raw_rows" in b_exp:
        assert raw_row_count == b_exp["raw_rows"], f"[{name}] raw_rows={raw_row_count} != {b_exp['raw_rows']}"
    if "valid_deduped_rows" in b_exp:
        assert metrics.get("bronze_records") == b_exp["valid_deduped_rows"], (
            f"[{name}] bronze_records={metrics.get('bronze_records')} != {b_exp['valid_deduped_rows']}"
        )
    if "unique_vessels" in b_exp:
        assert metrics.get("unique_vessels") == b_exp["unique_vessels"], (
            f"[{name}] unique_vessels={metrics.get('unique_vessels')} != {b_exp['unique_vessels']}"
        )

    # 2. Silver voyage assertions
    sv_exp = exp.get("silver_voyages", {})
    if "count" in sv_exp:
        assert len(voyages) == sv_exp["count"], f"[{name}] voyages count={len(voyages)} != {sv_exp['count']}"
    if "first_voyage" in sv_exp and voyages:
        v0 = voyages[0]
        fv_exp = sv_exp["first_voyage"]
        exact_fields = [
            "voyage_id", "vessel_name", "imo", "origin_port", "destination_port",
            "origin_h3_res8", "destination_h3_res8", "departure_utc", "arrival_utc",
            "prior_dwell_time_hrs", "prior_dwell_formatted", "safety_status",
            "ping_count", "status_badge"
        ]
        for fld in exact_fields:
            if fld in fv_exp:
                assert v0.get(fld) == fv_exp[fld], f"[{name}] voyage.{fld}={v0.get(fld)!r} != {fv_exp[fld]!r}"

        if "distance_nm_approx" in fv_exp:
            tol = fv_exp.get("distance_tolerance_nm", 0.2)
            assert abs(v0["distance_nm"] - fv_exp["distance_nm_approx"]) <= tol, (
                f"[{name}] distance_nm={v0['distance_nm']} outside +/-{tol} of {fv_exp['distance_nm_approx']}"
            )
        if "average_speed_kts_approx" in fv_exp:
            tol = fv_exp.get("speed_tolerance_kts", 0.2)
            assert abs(v0["average_speed_kts"] - fv_exp["average_speed_kts_approx"]) <= tol, (
                f"[{name}] average_speed_kts={v0['average_speed_kts']} outside +/-{tol} of {fv_exp['average_speed_kts_approx']}"
            )
        if "safety_index_approx" in fv_exp:
            tol = fv_exp.get("safety_tolerance", 0.5)
            assert abs(v0["safety_index"] - fv_exp["safety_index_approx"]) <= tol, (
                f"[{name}] safety_index={v0['safety_index']} outside +/-{tol} of {fv_exp['safety_index_approx']}"
            )

    # 3. Gold corridor assertions
    gc_exp = exp.get("gold_corridor_kpis")
    if gc_exp:
        assert len(corridors) == gc_exp["count"], f"[{name}] corridors count={len(corridors)} != {gc_exp['count']}"
        c0 = corridors[0]
        for fld in ("origin_port", "destination_port", "voyage_count", "unique_vessels"):
            assert c0.get(fld) == gc_exp[fld], f"[{name}] corridor.{fld}={c0.get(fld)!r} != {gc_exp[fld]!r}"

    # 4. Gold fleet assertions
    gf_exp = exp.get("gold_fleet_state")
    if gf_exp:
        assert fleet.get("vessel_count") == gf_exp["vessel_count"], (
            f"[{name}] fleet vessel_count={fleet.get('vessel_count')} != {gf_exp['vessel_count']}"
        )
        vs0 = fleet["vessels"][0]
        assert vs0["corridor"] == gf_exp["corridor"], f"[{name}] fleet.corridor={vs0['corridor']}"
        assert vs0["motion_state"] == gf_exp["motion_state"], f"[{name}] fleet.motion_state={vs0['motion_state']}"
        assert vs0["last_update"] == gf_exp["last_seen_utc"], f"[{name}] fleet.last_update={vs0['last_update']}"

    # 5. Gold anomaly assertions
    ga_exp = exp.get("gold_anomalies")
    if ga_exp:
        if "count" in ga_exp:
            assert len(anomalies) == ga_exp["count"], f"[{name}] anomaly count={len(anomalies)} != {ga_exp['count']}"
        if "min_count" in ga_exp:
            assert len(anomalies) >= ga_exp["min_count"], (
                f"[{name}] anomaly count={len(anomalies)} < {ga_exp['min_count']}"
            )
        seen_pairs = {(a["anomaly_type"], a["severity"]) for a in anomalies}
        for req in ga_exp.get("required_types", []):
            pair = (req["anomaly_type"], req["severity"])
            assert pair in seen_pairs, f"[{name}] Missing required anomaly {pair}; got {seen_pairs}"

    # 6. Gold Markov assertions
    gm_exp = exp.get("gold_markov_transitions")
    if gm_exp:
        state_cnt = metrics.get("markov_sequences", 0)
        assert state_cnt >= gm_exp["min_state_count"], (
            f"[{name}] markov_sequences={state_cnt} < {gm_exp['min_state_count']}"
        )
        for st_key, preds in markov.items():
            for pred in preds:
                assert 0.0 < pred["probability"] <= 100.0, (
                    f"[{name}] Invalid Markov probability for {st_key}: {pred['probability']}"
                )

    print(
        f"[PASS] {name}: bronze={metrics.get('bronze_records')}, "
        f"voyages={len(voyages)}, corridors={len(corridors)}, "
        f"anomalies={len(anomalies)}, markov_states={metrics.get('markov_sequences')}"
    )


def main() -> int:
    expected_files = [
        os.path.join(FIXTURES_DIR, "ais_priority_slice_expected.json"),
        os.path.join(FIXTURES_DIR, "ais_deceptive_edge_cases_expected.json"),
    ]
    for ef in expected_files:
        run_fixture(ef)
    print("All handoff fixture checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
