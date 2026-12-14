"""
Maritime AIS Data Lakehouse Pipeline (Raw -> Bronze -> Silver -> Gold).
Unified entry point that delegates directly to the vectorized DuckDB Lakehouse engine (`duckdb_engine.py`),
ensuring CLI runs, `/api/simulate`, and `/api/datalake/run_pipeline` always execute the exact same
Raw -> Bronze -> Silver -> Gold transformations and keep `data/datalake.duckdb` in sync.
"""

import duckdb_engine


def run_pipeline():
    print("=" * 70)
    print("EXECUTING DUCKDB MEDALLION PIPELINE (RAW -> BRONZE -> SILVER -> GOLD)")
    print("=" * 70)
    duckdb_engine.execute_lakehouse_build()
    status = duckdb_engine.query_lakehouse_status()
    print("[DUCKDB STATUS]", status.get("metrics", {}))
    print("=" * 70)
    return status


if __name__ == "__main__":
    run_pipeline()
