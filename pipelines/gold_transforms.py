"""
Gold Medallion Transforms:
  - `gold_port_analytics`: lean 180-day port metrics anchored to dataset high-water mark
  - `gold_fleet_state`: latest snapshot per `vessel_id`
  - `gold_analytic_events`: standardized `IMaritimeAnalyticEvent` envelope (`port_analytics` + `corridor_summary`)
"""

from __future__ import annotations

from typing import Any, Dict

from .foundry_shim import (
    Input,
    Output,
    TransformContext,
    incremental,
    sql_quote,
    transform,
)


@incremental()
@transform(
    silver_kinematics=Input("silver/kinematics"),
    silver_ports=Input("silver/ports"),
    silver_port_calls=Input("silver/port_calls"),
    silver_voyages=Input("silver/voyages"),
    port_analytics_out=Output("gold/port_analytics"),
    fleet_state_out=Output("gold/fleet_state"),
    analytic_events_out=Output("gold/analytic_events"),
)
def gold_analytics_and_fleet(
    ctx: TransformContext,
    silver_kinematics: Input,
    silver_ports: Input,
    silver_port_calls: Input,
    silver_voyages: Input,
    port_analytics_out: Output,
    fleet_state_out: Output,
    analytic_events_out: Output,
) -> Dict[str, Any]:
    """
    Computes trailing 180-day `gold_port_analytics`, `gold_fleet_state`, and
    `gold_analytic_events` anchored to the dataset high-water mark (`as_of_utc`).
    """
    kin_added = silver_kinematics.sql_read(mode="added")
    calls_added = silver_port_calls.sql_read(mode="added")
    if kin_added is None and calls_added is None:
        return {"updated": False, "ports_count": 0, "fleet_count": 0, "events_count": 0}

    kin_sql = silver_kinematics.sql_read(mode="current")
    ports_sql = silver_ports.sql_read(mode="current")
    calls_sql = silver_port_calls.sql_read(mode="current")
    voy_sql = silver_voyages.sql_read(mode="current")
    if kin_sql is None:
        return {"updated": False, "ports_count": 0, "fleet_count": 0, "events_count": 0}

    conn = ctx.duckdb().conn
    lookback_days = int(ctx.policy.get("lookback_days", 180))
    policy_version = str(ctx.policy.get("policy_version", "v1"))

    hwm_rows = conn.execute(f"SELECT MAX(DateTime) FROM {kin_sql}").fetchall()
    hwm_row = hwm_rows[0] if hwm_rows else None
    if not hwm_row or hwm_row[0] is None:
        return {"updated": False, "ports_count": 0, "fleet_count": 0, "events_count": 0}

    # 1. gold_port_analytics (lean 180-day window anchored to high-water mark)
    if calls_sql and ports_sql:
        port_analytics_query = f"""
            WITH hwm AS (
                SELECT MAX(DateTime) AS as_of_utc FROM {kin_sql}
            ),
            windowed_calls AS (
                SELECT c.*, h.as_of_utc
                FROM {calls_sql} c
                CROSS JOIN hwm h
                WHERE c.departure_utc >= (h.as_of_utc - INTERVAL '{lookback_days} DAYS')
                  AND c.arrival_utc <= h.as_of_utc
            )
            SELECT
                c.port_id,
                any_value(p.port_name) AS port_name,
                any_value(p.port_match_status) AS port_match_status,
                any_value(p.wpi_port_number) AS wpi_port_number,
                any_value(c.as_of_utc) AS as_of_utc,
                {lookback_days}::INTEGER AS window_days,
                {sql_quote(policy_version)} AS policy_version,
                COUNT(*)::BIGINT AS call_count_180d,
                COUNT(DISTINCT c.imo)::BIGINT AS distinct_hulls_imo_180d,
                COUNT(DISTINCT c.vessel_id)::BIGINT AS distinct_vessel_ids_180d,
                ROUND(AVG(c.dwell_hrs), 2) AS mean_dwell_hrs_180d,
                ROUND(MEDIAN(c.dwell_hrs), 2) AS median_dwell_hrs_180d,
                any_value(p.lat) AS lat,
                any_value(p.lon) AS lon,
                any_value(p.h3_res8) AS h3_res8,
                any_value(p.country) AS country,
                any_value(p.unlocode) AS unlocode,
                any_value(p.harbor_size) AS harbor_size,
                any_value(p.shelter_afforded) AS shelter_afforded,
                any_value(p.heavy_swell_restriction) AS heavy_swell_restriction,
                any_value(p.tide_restriction) AS tide_restriction,
                any_value(p.pilotage_compulsory) AS pilotage_compulsory,
                any_value(p.tugs_assistance) AS tugs_assistance,
                any_value(p.tugs_salvage) AS tugs_salvage
            FROM windowed_calls c
            JOIN {ports_sql} p ON c.port_id = p.port_id
            GROUP BY c.port_id
            ORDER BY call_count_180d DESC, port_id ASC
        """
    else:
        port_analytics_query = """
            SELECT
                NULL::VARCHAR AS port_id,
                NULL::VARCHAR AS port_name,
                NULL::VARCHAR AS port_match_status,
                NULL::VARCHAR AS wpi_port_number,
                NULL::TIMESTAMP AS as_of_utc,
                180::INTEGER AS window_days,
                'v1'::VARCHAR AS policy_version,
                0::BIGINT AS call_count_180d,
                0::BIGINT AS distinct_hulls_imo_180d,
                0::BIGINT AS distinct_vessel_ids_180d,
                NULL::DOUBLE AS mean_dwell_hrs_180d,
                NULL::DOUBLE AS median_dwell_hrs_180d,
                NULL::DOUBLE AS lat,
                NULL::DOUBLE AS lon,
                NULL::VARCHAR AS h3_res8,
                NULL::VARCHAR AS country,
                NULL::VARCHAR AS unlocode,
                NULL::VARCHAR AS harbor_size,
                NULL::VARCHAR AS shelter_afforded,
                NULL::VARCHAR AS heavy_swell_restriction,
                NULL::VARCHAR AS tide_restriction,
                NULL::VARCHAR AS pilotage_compulsory,
                NULL::VARCHAR AS tugs_assistance,
                NULL::VARCHAR AS tugs_salvage
            WHERE FALSE
        """
    pa_txn = port_analytics_out.write_table(
        conn,
        port_analytics_query,
        mode="snapshot",
        policy_version=policy_version,
    )

    # 2. gold_fleet_state (latest known state per vessel_id)
    fleet_query = f"""
        SELECT
            vessel_id,
            IMO AS imo,
            Name AS vessel,
            MMSI AS mmsi,
            Type AS vessel_type,
            DateTime AS last_seen_utc,
            LAT AS lat,
            LON AS lon,
            SOG AS sog,
            COG AS cog,
            calc_sog_kts AS calc_speed_kts,
            calc_cog_deg AS calc_heading_deg,
            calc_accel_kts_min,
            h3_res8,
            motion_state,
            is_idle,
            CASE
                WHEN is_idle OR calc_sog_kts < 0.5 THEN 'Moored / Idle'
                ELSE 'Underway using engine'
            END AS status,
            voyage_id,
            global_voyage_id,
            source_file
        FROM {kin_sql}
        QUALIFY row_number() OVER (PARTITION BY vessel_id ORDER BY DateTime DESC) = 1
        ORDER BY last_seen_utc DESC, imo ASC, vessel_id ASC
    """
    fl_txn = fleet_state_out.write_table(
        conn,
        fleet_query,
        mode="snapshot",
        policy_version=policy_version,
    )

    # 3. gold_analytic_events (IMaritimeAnalyticEvent envelope)
    pa_current_sql = Input("gold/port_analytics").bind(ctx.lake_root).sql_read(mode="current")
    port_events_sql = f"""
        SELECT
            'port_analytics' AS analytic_type,
            port_id AS entity_key,
            as_of_utc AS event_utc,
            lat,
            lon,
            h3_res8,
            'INFO' AS severity,
            port_name AS label,
            call_count_180d::DOUBLE AS metric_value,
            to_json(struct_pack(
                port_id := port_id,
                port_name := port_name,
                port_match_status := port_match_status,
                wpi_port_number := wpi_port_number,
                window_days := window_days,
                policy_version := policy_version,
                call_count_180d := call_count_180d,
                distinct_hulls_imo_180d := distinct_hulls_imo_180d,
                distinct_vessel_ids_180d := distinct_vessel_ids_180d,
                mean_dwell_hrs_180d := mean_dwell_hrs_180d,
                median_dwell_hrs_180d := median_dwell_hrs_180d,
                country := country,
                unlocode := unlocode,
                harbor_size := harbor_size,
                shelter_afforded := shelter_afforded,
                heavy_swell_restriction := heavy_swell_restriction,
                tide_restriction := tide_restriction,
                pilotage_compulsory := pilotage_compulsory,
                tugs_assistance := tugs_assistance,
                tugs_salvage := tugs_salvage
            )) AS payload_json
        FROM {pa_current_sql}
    """

    if voy_sql:
        corridor_events_sql = f"""
            SELECT
                'corridor_summary' AS analytic_type,
                origin_port || '->' || destination_port AS entity_key,
                MAX(arrival_utc) AS event_utc,
                any_value(p.lat) AS lat,
                any_value(p.lon) AS lon,
                any_value(v.origin_h3_res8) AS h3_res8,
                'INFO' AS severity,
                origin_port || ' -> ' || destination_port AS label,
                COUNT(*)::DOUBLE AS metric_value,
                to_json(struct_pack(
                    origin_port := v.origin_port,
                    destination_port := v.destination_port,
                    origin_port_id := any_value(v.origin_port_id),
                    destination_port_id := any_value(v.destination_port_id),
                    voyage_count := COUNT(*)::BIGINT,
                    unique_vessels := COUNT(DISTINCT v.imo)::BIGINT,
                    total_distance_nm := ROUND(SUM(v.distance_nm), 1),
                    avg_distance_nm := ROUND(AVG(v.distance_nm), 1),
                    avg_speed_kts := ROUND(AVG(v.average_speed_kts), 1),
                    avg_prior_dwell_hrs := ROUND(AVG(v.prior_dwell_time_hrs), 2)
                )) AS payload_json
            FROM {voy_sql} v
            LEFT JOIN {ports_sql} p ON v.origin_port_id = p.port_id
            GROUP BY v.origin_port, v.destination_port
        """
        events_query = f"""
            SELECT * FROM ({port_events_sql})
            UNION ALL
            SELECT * FROM ({corridor_events_sql})
            ORDER BY analytic_type ASC, metric_value DESC NULLS LAST, entity_key ASC
        """
    else:
        events_query = port_events_sql

    ev_txn = analytic_events_out.write_table(
        conn,
        events_query,
        mode="snapshot",
        policy_version=policy_version,
    )

    return {
        "updated": True,
        "ports_count": int(pa_txn["row_count"]) if pa_txn else 0,
        "fleet_count": int(fl_txn["row_count"]) if fl_txn else 0,
        "events_count": int(ev_txn["row_count"]) if ev_txn else 0,
    }
