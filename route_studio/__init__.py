"""Route Studio: pure-Python global sea-lane router and synthetic AIS trajectory SDK."""

from __future__ import annotations

from .engine import (
    CANONICAL_CSV_HEADERS,
    GROUND_TRUTH_CSV_HEADERS,
    build_ecdis_nav_path,
    canonicalize_ping_for_id,
    compute_ping_id,
    create_rng,
    generate_random_imo,
    generate_random_name,
    pings_to_csv,
    pings_to_geojson,
    run_scenario,
    simulate_fleet,
    simulate_port_to_port,
    simulate_trajectory,
    to_dataframe,
    validate_imo,
)
from .routing import (
    PASSAGE_LABELS,
    compute_multi_port_sea_route,
    compute_sea_route,
    get_ports,
    normalize_lon,
    pick_water_safe_detour_point,
    prune_collinear,
    route_through_waypoints,
    search_ports,
    snap_point_to_water,
    unwrap_waypoints,
)
from .studio import StudioServer, open_studio, resolve_web_dir, serve_studio

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "CANONICAL_CSV_HEADERS",
    "GROUND_TRUTH_CSV_HEADERS",
    "PASSAGE_LABELS",
    "StudioServer",
    "build_ecdis_nav_path",
    "canonicalize_ping_for_id",
    "compute_multi_port_sea_route",
    "compute_ping_id",
    "compute_sea_route",
    "create_rng",
    "generate_random_imo",
    "generate_random_name",
    "get_ports",
    "normalize_lon",
    "open_studio",
    "pick_water_safe_detour_point",
    "pings_to_csv",
    "pings_to_geojson",
    "prune_collinear",
    "resolve_web_dir",
    "route_through_waypoints",
    "run_scenario",
    "search_ports",
    "serve_studio",
    "simulate_fleet",
    "simulate_port_to_port",
    "simulate_trajectory",
    "snap_point_to_water",
    "to_dataframe",
    "unwrap_waypoints",
    "validate_imo",
]
