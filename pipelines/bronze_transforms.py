"""
Bronze Medallion Transforms:
  - `bronze_ais_pings` + `bronze_quarantine`: incremental file-drop ingestion from `data/raw/`
  - `bronze_wpi_ports`: versioned snapshot of `reference/wpi_nga_ports.csv` with policy radii
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import duckdb

from .foundry_shim import (
    REPO_ROOT,
    Input,
    Output,
    TransformContext,
    _atomic_write_json,
    _read_json,
    incremental,
    sql_quote,
    transform,
    utc_now_iso,
)

DEFAULT_WPI_CSV = REPO_ROOT / "reference" / "wpi_nga_ports.csv"

_COL_ALIASES: Dict[str, Tuple[str, ...]] = {
    "DateTime": ("datetime", "timestamp_utc", "timestamp"),
    "LAT": ("lat", "latitude"),
    "LON": ("lon", "longitude"),
    "SOG": ("sog",),
    "COG": ("cog",),
    "Heading": ("heading",),
    "Name": ("name", "vessel_name"),
    "IMO": ("imo",),
    "MMSI": ("mmsi",),
    "Type": ("type", "vessel_type"),
    "Status": ("status", "nav_status"),
    "Draft": ("draft", "draught"),
    "ping_uuid": ("uuid", "ping_uuid", "ping_id"),
}


def compute_imo_checksum_valid(imo: Optional[str]) -> bool:
    """Standard 7-digit IMO check-digit validation (never rejects rows)."""
    if not imo:
        return False
    digits = "".join(ch for ch in str(imo) if ch.isdigit())
    if len(digits) != 7:
        return False
    total = sum(int(digits[i]) * (7 - i) for i in range(6))
    return (total % 10) == int(digits[6])


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _detect_columns(conn: duckdb.DuckDBPyConnection, reader_expr: str) -> Dict[str, str]:
    desc = conn.execute(f"DESCRIBE SELECT * FROM {reader_expr}").fetchall()
    lower_to_actual = {row[0].strip().lower(): row[0] for row in desc}
    mapping: Dict[str, str] = {}
    for canonical, aliases in _COL_ALIASES.items():
        for alias in aliases:
            if alias in lower_to_actual:
                mapping[canonical] = lower_to_actual[alias]
                break
    return mapping


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _build_staging_sql(reader_expr: str, col_map: Dict[str, str], batch_id: str, source_file: str, ingested_at: str) -> str:
    def col_expr(canon: str) -> str:
        actual = col_map.get(canon)
        if actual is None:
            return "NULL::VARCHAR"
        return f"CAST({_quote_ident(actual)} AS VARCHAR)"

    return f"""
        SELECT
            row_number() OVER () AS _row_ord,
            {col_expr('DateTime')} AS raw_dt,
            {col_expr('LAT')} AS raw_lat,
            {col_expr('LON')} AS raw_lon,
            {col_expr('SOG')} AS raw_sog,
            {col_expr('COG')} AS raw_cog,
            {col_expr('Heading')} AS raw_heading,
            {col_expr('Name')} AS raw_name,
            {col_expr('IMO')} AS raw_imo,
            {col_expr('MMSI')} AS raw_mmsi,
            {col_expr('Type')} AS raw_type,
            {col_expr('Status')} AS raw_status,
            {col_expr('Draft')} AS raw_draft,
            {col_expr('ping_uuid')} AS raw_ping_uuid,
            to_json(raw_tbl) AS raw_payload,
            {sql_quote(batch_id)} AS batch_id,
            {sql_quote(source_file)} AS source_file,
            CAST({sql_quote(ingested_at)} AS TIMESTAMP) AS ingested_at_utc
        FROM {reader_expr} AS raw_tbl
    """


@incremental()
@transform(
    ais_pings=Output("bronze/ais_pings"),
    quarantine=Output("bronze/quarantine"),
)
def bronze_ais_pings(
    ctx: TransformContext,
    ais_pings: Output,
    quarantine: Output,
    raw_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Incrementally ingests new `.csv` / `.parquet` files from `raw_dir` into
    `bronze/ais_pings` and invalid rows into `bronze/quarantine`.
    """
    target_raw = Path(raw_dir) if raw_dir else ctx.raw_dir
    target_raw.mkdir(parents=True, exist_ok=True)

    ingested_index_path = ais_pings.dataset_dir / "_ingested_files.json"
    ingested_index = _read_json(ingested_index_path, {"files": {}})
    seen_files: Dict[str, Any] = ingested_index.get("files", {})

    candidate_paths = sorted(
        [
            p
            for p in target_raw.iterdir()
            if p.is_file() and p.suffix.lower() in (".csv", ".parquet")
        ],
        key=lambda p: p.name,
    )

    conn = ctx.duckdb().conn
    policy_version = str(ctx.policy.get("policy_version", "v1"))

    existing_handle = Input("bronze/ais_pings").bind(ctx.lake_root)
    existing_sql = existing_handle.sql_read(mode="current")

    files_processed = 0
    rows_ingested = 0
    rows_quarantined = 0
    batches_committed: List[str] = []

    for fpath in candidate_paths:
        fhash = _sha256_file(fpath)
        file_key = f"{fpath.name}|{fhash}"
        if file_key in seen_files:
            continue

        batch_id = f"{fpath.stem}_{fhash[:8]}"
        ingested_at = utc_now_iso()
        if fpath.suffix.lower() == ".csv":
            reader_expr = f"read_csv({sql_quote(fpath.as_posix())}, all_varchar=true, header=true, ignore_errors=false)"
        else:
            reader_expr = f"read_parquet({sql_quote(fpath.as_posix())})"

        col_map = _detect_columns(conn, reader_expr)
        staging_sql = _build_staging_sql(reader_expr, col_map, batch_id, fpath.name, ingested_at)

        conn.execute(f"CREATE OR REPLACE TEMP VIEW _raw_stage AS {staging_sql}")
        conn.execute(
            """
            CREATE OR REPLACE TEMP VIEW _parsed_stage AS
            SELECT
                _row_ord,
                raw_payload,
                batch_id,
                source_file,
                ingested_at_utc,
                (TRY_CAST(NULLIF(TRIM(raw_dt), '') AS TIMESTAMPTZ) AT TIME ZONE 'UTC')::TIMESTAMP AS dt_utc,
                TRY_CAST(NULLIF(TRIM(raw_lat), '') AS DOUBLE) AS lat_d,
                TRY_CAST(NULLIF(TRIM(raw_lon), '') AS DOUBLE) AS lon_d,
                TRY_CAST(NULLIF(TRIM(raw_sog), '') AS DOUBLE) AS sog_d,
                TRY_CAST(NULLIF(TRIM(raw_cog), '') AS DOUBLE) AS cog_d,
                TRY_CAST(NULLIF(TRIM(raw_heading), '') AS DOUBLE) AS hdg_d,
                NULLIF(TRIM(raw_name), '') AS name_s,
                UPPER(NULLIF(TRIM(raw_imo), '')) AS imo_s,
                NULLIF(TRIM(raw_mmsi), '') AS mmsi_s,
                TRY_CAST(NULLIF(TRIM(raw_type), '') AS INTEGER) AS type_i,
                TRY_CAST(NULLIF(TRIM(raw_status), '') AS INTEGER) AS status_i,
                TRY_CAST(NULLIF(TRIM(raw_draft), '') AS DOUBLE) AS draft_d,
                COALESCE(NULLIF(TRIM(raw_ping_uuid), ''), CAST(uuid() AS VARCHAR)) AS ping_uuid_s,
                CASE
                    WHEN NULLIF(TRIM(raw_ping_uuid), '') IS NOT NULL THEN 'SOURCE'
                    ELSE 'BRONZE_GENERATED'
                END AS ping_uuid_source
            FROM _raw_stage
            """
        )
        conn.execute(
            """
            CREATE OR REPLACE TEMP VIEW _validated_stage AS
            SELECT
                *,
                CASE
                    WHEN dt_utc IS NULL THEN 'INVALID_DATETIME'
                    WHEN lat_d IS NULL OR lon_d IS NULL
                         OR NOT isfinite(lat_d) OR NOT isfinite(lon_d)
                         OR lat_d < -90.0 OR lat_d > 90.0
                         OR lon_d < -180.0 OR lon_d > 180.0
                        THEN 'INVALID_COORDINATES'
                    WHEN abs(lat_d) < 0.0001 AND abs(lon_d) < 0.0001
                        THEN 'NULL_ISLAND'
                    WHEN sog_d IS NULL OR NOT isfinite(sog_d) OR sog_d < 0.0
                        THEN 'INVALID_SOG'
                    WHEN imo_s IS NULL AND name_s IS NULL
                        THEN 'MISSING_VESSEL_IDENTITY'
                    ELSE NULL
                END AS quarantine_reason
            FROM _parsed_stage
            """
        )

        q_txn = quarantine.write_table(
            conn,
            """
            SELECT
                quarantine_reason,
                ping_uuid_s AS ping_uuid,
                ping_uuid_source,
                raw_payload,
                batch_id,
                source_file,
                ingested_at_utc
            FROM _validated_stage
            WHERE quarantine_reason IS NOT NULL
            """,
            mode="append",
            source_batches=[batch_id],
            policy_version=policy_version,
        )
        if q_txn:
            rows_quarantined += int(q_txn["row_count"])

        conn.execute(
            """
            CREATE OR REPLACE TEMP VIEW _valid_dedup_stage AS
            WITH cleaned AS (
                SELECT
                    _row_ord,
                    dt_utc AS DateTime,
                    ROUND(lat_d, 6) AS LAT,
                    ROUND(lon_d, 6) AS LON,
                    ROUND(sog_d, 1) AS SOG,
                    CASE
                        WHEN cog_d IS NULL OR NOT isfinite(cog_d) THEN 0.0
                        ELSE ROUND(((cog_d % 360.0) + 360.0) % 360.0, 1)
                    END AS COG,
                    CASE
                        WHEN hdg_d IS NULL OR NOT isfinite(hdg_d) THEN NULL::DOUBLE
                        ELSE ROUND(((hdg_d % 360.0) + 360.0) % 360.0, 1)
                    END AS Heading,
                    COALESCE(name_s, imo_s) AS Name,
                    COALESCE(imo_s, '') AS IMO,
                    mmsi_s AS MMSI,
                    type_i AS Type,
                    status_i AS Status,
                    draft_d AS Draft,
                    ping_uuid_s AS ping_uuid,
                    ping_uuid_source,
                    regexp_replace(COALESCE(imo_s, ''), '[^0-9]', '', 'g') AS _imo_digits,
                    batch_id,
                    source_file,
                    ingested_at_utc
                FROM _validated_stage
                WHERE quarantine_reason IS NULL
            ),
            checked AS (
                SELECT
                    DateTime,
                    LAT,
                    LON,
                    SOG,
                    COG,
                    Heading,
                    Name,
                    IMO,
                    MMSI,
                    Type,
                    Status,
                    Draft,
                    ping_uuid,
                    ping_uuid_source,
                    CASE
                        WHEN length(_imo_digits) = 7 AND (
                            (
                                CAST(substr(_imo_digits, 1, 1) AS INTEGER) * 7 +
                                CAST(substr(_imo_digits, 2, 1) AS INTEGER) * 6 +
                                CAST(substr(_imo_digits, 3, 1) AS INTEGER) * 5 +
                                CAST(substr(_imo_digits, 4, 1) AS INTEGER) * 4 +
                                CAST(substr(_imo_digits, 5, 1) AS INTEGER) * 3 +
                                CAST(substr(_imo_digits, 6, 1) AS INTEGER) * 2
                            ) % 10
                        ) = CAST(substr(_imo_digits, 7, 1) AS INTEGER)
                        THEN TRUE
                        ELSE FALSE
                    END AS imo_checksum_valid,
                    batch_id,
                    source_file,
                    ingested_at_utc,
                    _row_ord
                FROM cleaned
            )
            SELECT
                DateTime, LAT, LON, SOG, COG, Heading,
                Name, IMO, MMSI, Type, Status, Draft, ping_uuid, ping_uuid_source,
                imo_checksum_valid, batch_id, source_file, ingested_at_utc
            FROM checked
            QUALIFY row_number() OVER (
                PARTITION BY IMO, COALESCE(MMSI, '<NULL>'), Name, DateTime, ROUND(LAT, 5), ROUND(LON, 5)
                ORDER BY _row_ord
            ) = 1
            """
        )

        # Refresh existing_sql dynamically across files in the same run
        existing_sql = existing_handle.sql_read(mode="current")
        if existing_sql:
            conn.execute(
                f"""
                CREATE OR REPLACE TEMP VIEW _new_bronze_rows AS
                SELECT v.*
                FROM _valid_dedup_stage v
                LEFT JOIN (
                    SELECT DISTINCT
                        IMO,
                        COALESCE(MMSI, '<NULL>') AS _mmsi_k,
                        Name,
                        DateTime,
                        ROUND(LAT, 5) AS _lat_k,
                        ROUND(LON, 5) AS _lon_k
                    FROM {existing_sql}
                ) e
                  ON v.IMO = e.IMO
                 AND COALESCE(v.MMSI, '<NULL>') = e._mmsi_k
                 AND v.Name = e.Name
                 AND v.DateTime = e.DateTime
                 AND ROUND(v.LAT, 5) = e._lat_k
                 AND ROUND(v.LON, 5) = e._lon_k
                WHERE e.DateTime IS NULL
                """
            )
            final_query = "SELECT * FROM _new_bronze_rows"
        else:
            final_query = "SELECT * FROM _valid_dedup_stage"

        b_txn = ais_pings.write_table(
            conn,
            final_query,
            mode="append",
            source_batches=[batch_id],
            policy_version=policy_version,
        )
        if b_txn:
            rows_ingested += int(b_txn["row_count"])

        seen_files[file_key] = {
            "filename": fpath.name,
            "sha256": fhash,
            "batch_id": batch_id,
            "ingested_at_utc": ingested_at,
            "rows_ingested": int(b_txn["row_count"]) if b_txn else 0,
            "rows_quarantined": int(q_txn["row_count"]) if q_txn else 0,
        }
        ingested_index["files"] = seen_files
        _atomic_write_json(ingested_index_path, ingested_index)

        files_processed += 1
        batches_committed.append(batch_id)

    return {
        "files_processed": files_processed,
        "rows_ingested": rows_ingested,
        "rows_quarantined": rows_quarantined,
        "batches": batches_committed,
    }


@transform(
    wpi_ports=Output("bronze/wpi_ports"),
)
def bronze_wpi_ports(
    ctx: TransformContext,
    wpi_ports: Output,
    wpi_csv_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Loads `reference/wpi_nga_ports.csv` into `bronze/wpi_ports` as a snapshot
    whenever the WPI file or port-radius policy changes.
    """
    wpi_path = Path(wpi_csv_path) if wpi_csv_path else DEFAULT_WPI_CSV
    radii: Dict[str, float] = ctx.policy.get("port_radius_nm_by_harbor_size", {})
    policy_version = str(ctx.policy.get("policy_version", "v1"))

    sig_payload = json.dumps(
        {
            "wpi_sha256": _sha256_file(wpi_path),
            "policy_version": policy_version,
            "radii": radii,
        },
        sort_keys=True,
    )
    sig_hash = hashlib.sha256(sig_payload.encode("utf-8")).hexdigest()
    meta_path = wpi_ports.dataset_dir / "_source_signature.json"
    prev_sig = _read_json(meta_path, {}).get("signature")
    if prev_sig == sig_hash and wpi_ports.latest_txn_id() is not None:
        return {"updated": False, "row_count": 0}

    conn = ctx.duckdb().conn
    default_radius = float(radii.get("Default", 1.5))
    large_r = float(radii.get("Large", 5.0))
    med_r = float(radii.get("Medium", 3.0))
    small_r = float(radii.get("Small", 1.5))
    vsmall_r = float(radii.get("Very Small", 1.0))

    query = f"""
        WITH raw_wpi AS (
            SELECT *
            FROM read_csv({sql_quote(wpi_path.as_posix())}, all_varchar=true, header=true)
        ),
        parsed AS (
            SELECT
                CASE
                    WHEN TRY_CAST(TRIM("World Port Index Number") AS DOUBLE) IS NOT NULL
                    THEN CAST(CAST(ROUND(TRY_CAST(TRIM("World Port Index Number") AS DOUBLE), 0) AS BIGINT) AS VARCHAR)
                    ELSE NULLIF(TRIM("World Port Index Number"), '')
                END AS wpi_port_number,
                NULLIF(TRIM("Main Port Name"), '') AS port_name,
                NULLIF(TRIM("Country Code"), '') AS country,
                NULLIF(TRIM("UN/LOCODE"), '') AS unlocode,
                NULLIF(TRIM("Harbor Size"), '') AS harbor_size,
                NULLIF(TRIM("Shelter Afforded"), '') AS shelter_afforded,
                NULLIF(TRIM("Entrance Restriction - Heavy Swell"), '') AS heavy_swell_restriction,
                NULLIF(TRIM("Entrance Restriction - Tide"), '') AS tide_restriction,
                NULLIF(TRIM("Pilotage - Compulsory"), '') AS pilotage_compulsory,
                NULLIF(TRIM("Tugs - Assistance"), '') AS tugs_assistance,
                NULLIF(TRIM("Tugs - Salvage"), '') AS tugs_salvage,
                TRY_CAST(NULLIF(TRIM("Latitude"), '') AS DOUBLE) AS lat,
                TRY_CAST(NULLIF(TRIM("Longitude"), '') AS DOUBLE) AS lon
            FROM raw_wpi
        )
        SELECT
            wpi_port_number,
            port_name,
            country,
            unlocode,
            harbor_size,
            shelter_afforded,
            heavy_swell_restriction,
            tide_restriction,
            pilotage_compulsory,
            tugs_assistance,
            tugs_salvage,
            lat,
            lon,
            CASE harbor_size
                WHEN 'Large' THEN {large_r}
                WHEN 'Medium' THEN {med_r}
                WHEN 'Small' THEN {small_r}
                WHEN 'Very Small' THEN {vsmall_r}
                ELSE {default_radius}
            END AS radius_nm,
            {sql_quote(policy_version)} AS policy_version
        FROM parsed
        WHERE wpi_port_number IS NOT NULL
          AND port_name IS NOT NULL
          AND lat IS NOT NULL AND lon IS NOT NULL
          AND lat BETWEEN -90.0 AND 90.0
          AND lon BETWEEN -180.0 AND 180.0
    """

    txn = wpi_ports.write_table(
        conn,
        query,
        mode="snapshot",
        source_batches=[wpi_path.name],
        policy_version=policy_version,
    )
    _atomic_write_json(meta_path, {"signature": sig_hash, "updated_utc": utc_now_iso()})
    return {"updated": True, "row_count": int(txn["row_count"]) if txn else 0}
