"""Command-line interface for route_studio."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .engine import (
    pings_to_csv,
    pings_to_geojson,
    run_scenario,
    simulate_fleet,
    simulate_port_to_port,
)
from .routing import compute_multi_port_sea_route, compute_sea_route
from .studio import serve_studio


def _parse_avoid(raw_values: Sequence[str] | None) -> list[str]:
    if not raw_values:
        return ["northwest"]
    out: list[str] = ["northwest"]
    for item in raw_values:
        for part in str(item).split(","):
            cleaned = part.strip()
            if cleaned.lower() == "none":
                return []
            if cleaned and cleaned not in out:
                out.append(cleaned)
    return out


def _cmd_route(args: argparse.Namespace) -> int:
    stops: list[str] = []
    if args.origin and args.dest:
        stops = [args.origin, *(args.via or []), args.dest]
    elif args.stops and len(args.stops) >= 2:
        stops = list(args.stops)
    else:
        print("Error: provide either --origin and --dest, or 2+ positional port stops.", file=sys.stderr)
        return 2

    restrictions = _parse_avoid(args.avoid)
    if len(stops) == 2:
        res = compute_sea_route(stops[0], stops[1], restrictions=restrictions)
    else:
        res = compute_multi_port_sea_route(stops, restrictions=restrictions)

    if not res.get("ok"):
        print(f"Routing failed: {res.get('error')}", file=sys.stderr)
        return 1

    if args.out:
        Path(args.out).write_text(json.dumps(res, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(res, indent=2))
    else:
        passages = ", ".join(res.get("passages") or []) or "Direct / Open Sea"
        print(f"Route: {' -> '.join(stops)}")
        print(f"Distance: {res['distance_nm']} NM | Waypoints: {len(res['waypoints'])} | Passages: {passages}")
        for w in res.get("warnings") or []:
            print(f"Warning: {w}")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    seed_val = args.seed
    gt_flag = bool(args.ground_truth)

    if args.scenario:
        res = run_scenario(
            args.scenario,
            seed=seed_val,
            include_ground_truth=gt_flag if args.ground_truth else None,
        )
        effective_gt = bool(args.ground_truth or res.get("include_ground_truth", False))
    elif args.origin and args.dest:
        restrictions = _parse_avoid(args.avoid)
        profile: dict[str, Any] = {}
        if args.name:
            profile["Name"] = args.name
        if args.imo:
            profile["IMO"] = args.imo
        if args.vessel_type is not None:
            profile["Type"] = args.vessel_type
        res = simulate_port_to_port(
            args.origin,
            args.dest,
            via=args.via,
            restrictions=restrictions,
            vessel_profile=profile or None,
            desired_speed_knots=args.speed,
            num_legs=args.legs,
            port_dwell_hours=args.dwell,
            min_ping_gap_s=args.min_ping,
            max_ping_gap_s=args.max_ping,
            seed=seed_val,
            include_ground_truth=gt_flag,
        )
        effective_gt = gt_flag
    else:
        print("Error: provide a .simsim.json scenario path or --origin and --dest.", file=sys.stderr)
        return 2

    csv_text = pings_to_csv(res, include_ground_truth=effective_gt)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(csv_text, encoding="utf-8")

    if args.geojson:
        gj_path = Path(args.geojson)
        gj_path.parent.mkdir(parents=True, exist_ok=True)
        gj_path.write_text(json.dumps(pings_to_geojson(res), indent=2), encoding="utf-8")

    if args.stdout:
        print(csv_text)
    else:
        summary = {
            "csv_filename": res["csv_filename"],
            "stats": res["stats"],
            "behaviors": res["overlays"]["behaviors_applied"],
            "include_ground_truth": effective_gt,
            "out": str(args.out) if args.out else None,
        }
        print(json.dumps(summary, indent=2))
    return 0


def _cmd_fleet(args: argparse.Namespace) -> int:
    gt_flag = bool(args.ground_truth)
    seed_val = args.seed

    if args.config:
        payload = json.loads(Path(args.config).read_text(encoding="utf-8"))
        if isinstance(payload, list):
            results = simulate_fleet(
                payload,
                output_dir=args.out_dir,
                include_ground_truth=gt_flag if args.ground_truth else None,
                seed=seed_val,
            )
        elif isinstance(payload, dict) and "variants" in payload:
            results = simulate_fleet(
                payload.get("base") or {},
                payload["variants"],
                output_dir=args.out_dir,
                include_ground_truth=gt_flag if args.ground_truth else None,
                seed=seed_val,
            )
        else:
            print("Error: fleet JSON must be a list of variants or {base, variants}.", file=sys.stderr)
            return 2
    elif args.origin and args.dest:
        variants = [
            {
                "origin": args.origin,
                "dest": args.dest,
                "via": args.via,
                "restrictions": _parse_avoid(args.avoid),
                "desired_speed_knots": args.speed,
                "custom_filename": f"fleet_{i + 1}.csv",
            }
            for i in range(max(1, args.count))
        ]
        results = simulate_fleet(
            variants,
            output_dir=args.out_dir,
            include_ground_truth=gt_flag,
            seed=seed_val if seed_val is not None else 100,
        )
    else:
        print("Error: provide a fleet JSON config path or --origin and --dest.", file=sys.stderr)
        return 2

    summary = [
        {
            "csv_filename": r["csv_filename"],
            "csv_path": r.get("csv_path"),
            "ping_count": r["stats"]["ping_count"],
            "total_nm": r["stats"]["total_nm"],
        }
        for r in results
    ]
    print(json.dumps({"count": len(results), "runs": summary}, indent=2))
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    serve_studio(port=args.port, open_browser=args.open, host=args.host)
    return 0


def _cmd_feed(args: argparse.Namespace) -> int:
    try:
        from .feed_server import run_feed_server
    except ImportError as exc:
        print(
            "Error: 'route-studio feed' requires optional dependencies 'fastapi' and 'uvicorn'. "
            f"Missing module: {exc.name}",
            file=sys.stderr,
        )
        return 1
    run_feed_server(
        host=args.host,
        port=args.port,
        data_dir=args.data_dir,
        token=args.token,
        realtime_cap=not args.no_realtime_cap,
    )
    return 0


def _cmd_monitor(args: argparse.Namespace) -> int:
    try:
        from .feed_monitor import run_monitor_server
    except ImportError as exc:
        print(
            "Error: 'route-studio monitor' requires optional dependencies 'fastapi' and 'uvicorn'. "
            f"Missing module: {exc.name}",
            file=sys.stderr,
        )
        return 1
    run_monitor_server(
        host=args.host,
        port=args.port,
        feed_url=args.feed_url,
        token_file=args.token_file,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="route-studio",
        description="Pure-Python global sea-lane routing and synthetic AIS trajectory studio.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_route = sub.add_parser("route", help="Compute a sea-lane route between ports.")
    p_route.add_argument("stops", nargs="*", help="Port names or UN/LOCODEs (2+ stops).")
    p_route.add_argument("--origin", "-o", help="Origin port name or LOCODE.")
    p_route.add_argument("--dest", "-d", help="Destination port name or LOCODE.")
    p_route.add_argument("--via", action="append", default=[], help="Intermediate via port (repeatable).")
    p_route.add_argument(
        "--avoid",
        "--restrictions",
        dest="avoid",
        action="append",
        help="Chokepoint restriction key (repeatable or comma-separated; default: northwest).",
    )
    p_route.add_argument("--out", help="Write route JSON to file.")
    p_route.add_argument("--json", action="store_true", help="Print full route JSON to stdout.")
    p_route.set_defaults(func=_cmd_route)

    p_run = sub.add_parser("run", help="Run a .simsim.json scenario or port-to-port simulation.")
    p_run.add_argument("scenario", nargs="?", help="Path to a .simsim.json scenario file.")
    p_run.add_argument("--origin", help="Origin port name or LOCODE.")
    p_run.add_argument("--dest", help="Destination port name or LOCODE.")
    p_run.add_argument("--via", action="append", default=[], help="Intermediate via port (repeatable).")
    p_run.add_argument("--avoid", "--restrictions", dest="avoid", action="append", help="Passage restriction.")
    p_run.add_argument("--name", help="Vessel name.")
    p_run.add_argument("--imo", help="Vessel IMO number.")
    p_run.add_argument("--type", dest="vessel_type", type=int, help="AIS vessel type code.")
    p_run.add_argument("--speed", type=float, default=None, help="Cruise speed in knots.")
    p_run.add_argument("--legs", type=int, default=1, help="Number of legs.")
    p_run.add_argument("--dwell", type=float, default=5.0, help="Port dwell hours between legs.")
    p_run.add_argument("--min-ping", type=float, default=20.0, help="Min AIS ping interval (s).")
    p_run.add_argument("--max-ping", type=float, default=45.0, help="Max AIS ping interval (s).")
    p_run.add_argument("--seed", default=None, help="Deterministic PRNG seed.")
    p_run.add_argument(
        "--ground-truth",
        "--include-ground-truth",
        dest="ground_truth",
        action="store_true",
        help="Include 4 ground-truth columns (IsAnomaly, AnomalyType, ActualLAT, ActualLON).",
    )
    p_run.add_argument("--out", "-o", help="Write AIS CSV output to path.")
    p_run.add_argument("--geojson", help="Write RFC 7946 GeoJSON output to path.")
    p_run.add_argument("--stdout", action="store_true", help="Print CSV output to stdout.")
    p_run.set_defaults(func=_cmd_run)

    p_fleet = sub.add_parser("fleet", help="Simulate a batch fleet from a JSON spec or port pair.")
    p_fleet.add_argument("config", nargs="?", help="Path to fleet JSON (list of variants or {base, variants}).")
    p_fleet.add_argument("--origin", help="Origin port name or LOCODE (when not using config).")
    p_fleet.add_argument("--dest", help="Destination port name or LOCODE.")
    p_fleet.add_argument("--via", action="append", default=[], help="Intermediate via port.")
    p_fleet.add_argument("--avoid", "--restrictions", dest="avoid", action="append", help="Passage restriction.")
    p_fleet.add_argument("--count", type=int, default=3, help="Number of fleet variants when using --origin/--dest.")
    p_fleet.add_argument("--speed", type=float, default=None, help="Cruise speed in knots.")
    p_fleet.add_argument("--out-dir", "-o", help="Directory to write generated CSVs.")
    p_fleet.add_argument("--seed", default=None, help="Base deterministic PRNG seed.")
    p_fleet.add_argument(
        "--ground-truth",
        "--include-ground-truth",
        dest="ground_truth",
        action="store_true",
        help="Include 4 ground-truth columns in CSVs.",
    )
    p_fleet.set_defaults(func=_cmd_fleet)

    p_serve = sub.add_parser("serve", help="Serve the standalone Route Studio web UI locally.")
    p_serve.add_argument("--port", type=int, default=8765, help="Port to listen on (default: 8765).")
    p_serve.add_argument("--host", default="127.0.0.1", help="Host interface (default: 127.0.0.1).")
    p_serve.add_argument("--open", action="store_true", help="Open the browser automatically.")
    p_serve.set_defaults(func=_cmd_serve)

    p_feed = sub.add_parser(
        "feed",
        help="Serve Route Studio sample CSVs as an authenticated read-only FastAPI feed.",
    )
    p_feed.add_argument("--host", default="127.0.0.1", help="Host interface (default: 127.0.0.1).")
    p_feed.add_argument("--port", type=int, default=8000, help="Port to listen on (default: 8000).")
    p_feed.add_argument(
        "--data-dir",
        default=None,
        help="Directory containing sample CSVs (default: route_studio/sample).",
    )
    p_feed.add_argument(
        "--token",
        default=None,
        help="API token (defaults to ROUTE_STUDIO_API_TOKEN env var or auto-generated).",
    )
    p_feed.add_argument(
        "--no-realtime-cap",
        action="store_true",
        help="Disable the real-time UTC timestamp cap and expose future sample rows/files.",
    )
    p_feed.set_defaults(func=_cmd_feed)

    p_monitor = sub.add_parser(
        "monitor",
        help="Launch localhost-only real-time analytics dashboard for the feed server.",
    )
    p_monitor.add_argument("--host", default="127.0.0.1", help="Host interface (default: 127.0.0.1).")
    p_monitor.add_argument("--port", type=int, default=8001, help="Port to listen on (default: 8001).")
    p_monitor.add_argument(
        "--feed-url",
        default="http://127.0.0.1:8000",
        help="Upstream local feed server URL (default: http://127.0.0.1:8000).",
    )
    p_monitor.add_argument(
        "--token-file",
        default=None,
        help="Path to API token file (default: %%LOCALAPPDATA%%/route_studio_feed_token.txt).",
    )
    p_monitor.set_defaults(func=_cmd_monitor)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))
