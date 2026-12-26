"""
Serving Views over Parquet Medallion Datasets.

Registers DuckDB views pointing to the committed Parquet transactions in
`<data_dir>/lake/` so `duckdb_engine.py` and `server.py` query the Parquet
lakehouse transparently when present, while falling back cleanly for isolated
temp-dir fixture runs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict

import duckdb

from .foundry_shim import Input, sql_quote

LAKE_VIEW_MAP: Dict[str, str] = {
    "bronze_ais_pings": "bronze/ais_pings",
    "bronze_quarantine": "bronze/quarantine",
    "bronze_wpi_ports": "bronze/wpi_ports",
    "silver_vessels": "silver/vessels",
    "silver_identity_links": "silver/identity_links",
    "silver_kinematics": "silver/kinematics",
    "silver_late_corrections": "silver/late_corrections",
    "silver_ports": "silver/ports",
    "silver_port_calls": "silver/port_calls",
    "silver_voyages": "silver/voyages",
    "gold_port_analytics": "gold/port_analytics",
    "gold_fleet_state": "gold/fleet_state",
    "gold_analytic_events": "gold/analytic_events",
}


def has_parquet_lake(data_dir: str | Path) -> bool:
    manifest = Path(data_dir) / "lake" / "gold" / "analytic_events" / "_transactions.json"
    return manifest.exists()


def register_parquet_views(conn: duckdb.DuckDBPyConnection, lake_root: str | Path) -> None:
    root = Path(lake_root)
    for view_name, dataset_id in LAKE_VIEW_MAP.items():
        files = Input(dataset_id).bind(root).list_files(mode="current")
        if not files:
            continue
        quoted = ", ".join(sql_quote(f) for f in files)
        expr = f"read_parquet([{quoted}], union_by_name=true)"
        conn.execute(f"CREATE OR REPLACE TEMP VIEW {view_name} AS SELECT * FROM {expr}")
        conn.execute(f"CREATE OR REPLACE TEMP VIEW lake_{view_name} AS SELECT * FROM {expr}")


def connect_lake_duckdb(data_dir: str | Path) -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect(":memory:")
    conn.execute("SET TimeZone='UTC'")
    register_parquet_views(conn, Path(data_dir) / "lake")
    return conn
