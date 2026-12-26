"""
Medallion Pipeline Runner & `data/raw/` Folder Watcher.

Usage:
  python -m pipelines.runner run-once
  python -m pipelines.runner watch --interval 2
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from .bronze_transforms import bronze_ais_pings, bronze_wpi_ports
from .foundry_shim import (
    DEFAULT_LAKE_ROOT,
    DEFAULT_POLICY_PATH,
    DEFAULT_RAW_DIR,
    TransformContext,
)
from .gold_transforms import gold_analytics_and_fleet
from .silver_transforms import silver_tracks_ports_and_voyages, silver_vessels_and_links


def run_once(
    raw_dir: Optional[Path | str] = None,
    lake_root: Optional[Path | str] = None,
    policy_path: Optional[Path | str] = None,
    wpi_csv_path: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Executes one incremental pass of Bronze -> Silver -> Gold."""
    ctx = TransformContext(
        lake_root=lake_root or DEFAULT_LAKE_ROOT,
        raw_dir=raw_dir or DEFAULT_RAW_DIR,
        policy_path=policy_path or DEFAULT_POLICY_PATH,
    )
    try:
        wpi_res = bronze_wpi_ports(ctx, wpi_csv_path=Path(wpi_csv_path) if wpi_csv_path else None)
        ais_res = bronze_ais_pings(ctx, raw_dir=ctx.raw_dir)
        vsl_res = silver_vessels_and_links(ctx)
        sil_res = silver_tracks_ports_and_voyages(ctx)
        gld_res = gold_analytics_and_fleet(ctx)
        return {
            "bronze_wpi_ports": wpi_res,
            "bronze_ais_pings": ais_res,
            "silver_vessels": vsl_res,
            "silver_tracks_ports_voyages": sil_res,
            "gold": gld_res,
        }
    finally:
        ctx.close()


def _snapshot_raw_dir(raw_dir: Path) -> Dict[str, Tuple[int, int]]:
    if not raw_dir.exists():
        return {}
    out: Dict[str, Tuple[int, int]] = {}
    for p in raw_dir.iterdir():
        if p.is_file() and p.suffix.lower() in (".csv", ".parquet"):
            st = p.stat()
            out[p.name] = (st.st_size, st.st_mtime_ns)
    return out


def watch(
    raw_dir: Optional[Path | str] = None,
    lake_root: Optional[Path | str] = None,
    policy_path: Optional[Path | str] = None,
    interval: float = 2.0,
    max_cycles: Optional[int] = None,
) -> None:
    """
    Polls `raw_dir` for newly dropped `.csv`/`.parquet` files, waits for file-size
    stability across two consecutive polls, and executes `run_once()`.
    """
    target_raw = Path(raw_dir) if raw_dir else DEFAULT_RAW_DIR
    target_raw.mkdir(parents=True, exist_ok=True)

    # Initial pass for any files already present at startup
    init_res = run_once(raw_dir=target_raw, lake_root=lake_root, policy_path=policy_path)
    print(f"[watch] startup run: {json.dumps(init_res)}")

    prev_snap = _snapshot_raw_dir(target_raw)
    pending_candidates: Dict[str, Tuple[int, int]] = {}
    cycle = 0

    while max_cycles is None or cycle < max_cycles:
        time.sleep(max(0.2, interval))
        cycle += 1
        cur_snap = _snapshot_raw_dir(target_raw)

        ready_trigger = False
        for fname, sig in list(pending_candidates.items()):
            if cur_snap.get(fname) == sig:
                ready_trigger = True
                pending_candidates.pop(fname, None)

        for fname, sig in cur_snap.items():
            if prev_snap.get(fname) != sig:
                pending_candidates[fname] = sig

        if ready_trigger:
            res = run_once(raw_dir=target_raw, lake_root=lake_root, policy_path=policy_path)
            print(f"[watch] batch run: {json.dumps(res)}")

        prev_snap = cur_snap


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Medallion AIS Lakehouse Runner")
    sub = parser.add_subparsers(dest="command", required=True)

    p_once = sub.add_parser("run-once", help="Run one incremental Bronze -> Silver -> Gold pass")
    p_once.add_argument("--raw-dir", default=None)
    p_once.add_argument("--lake-root", default=None)
    p_once.add_argument("--policy", default=None)

    p_watch = sub.add_parser("watch", help="Watch raw directory for dropped files")
    p_watch.add_argument("--raw-dir", default=None)
    p_watch.add_argument("--lake-root", default=None)
    p_watch.add_argument("--policy", default=None)
    p_watch.add_argument("--interval", type=float, default=2.0)

    args = parser.parse_args(argv)
    if args.command == "run-once":
        res = run_once(raw_dir=args.raw_dir, lake_root=args.lake_root, policy_path=args.policy)
        print(json.dumps(res, indent=2))
        return 0
    if args.command == "watch":
        try:
            watch(
                raw_dir=args.raw_dir,
                lake_root=args.lake_root,
                policy_path=args.policy,
                interval=args.interval,
            )
        except KeyboardInterrupt:
            print("[watch] stopped.")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
