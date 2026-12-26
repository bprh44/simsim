"""
Foundry-aligned Transform & Incremental Parquet Dataset Shim.

Mimics Palantir Foundry Lightweight Python/DuckDB Transforms (`@transform`,
`@incremental`, `Input`, `Output`) backed by local Parquet part files and an
append-only `_transactions.json` manifest per dataset.
"""

from __future__ import annotations

import functools
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

import duckdb

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LAKE_ROOT = REPO_ROOT / "data" / "lake"
DEFAULT_RAW_DIR = REPO_ROOT / "data" / "raw"
DEFAULT_POLICY_PATH = REPO_ROOT / "reference" / "policy_thresholds.json"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_policy(policy_path: Optional[Path | str] = None) -> Dict[str, Any]:
    p = Path(policy_path) if policy_path else DEFAULT_POLICY_PATH
    with open(p, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    os.replace(tmp_path, path)


def _read_json(path: Path, default: Dict[str, Any]) -> Dict[str, Any]:
    if not path.exists():
        return dict(default)
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def sql_quote(val: str) -> str:
    return "'" + val.replace("'", "''") + "'"


class DatasetHandle:
    """Base dataset handle pointing to `<lake_root>/<dataset_id>`."""

    def __init__(self, dataset_id: str) -> None:
        self.dataset_id = dataset_id.strip("/")
        self._lake_root: Path = DEFAULT_LAKE_ROOT
        self._consumer_name: Optional[str] = None

    def bind(self, lake_root: Path, consumer_name: Optional[str] = None) -> "DatasetHandle":
        clone = self.__class__(self.dataset_id)
        clone._lake_root = Path(lake_root)
        clone._consumer_name = consumer_name
        return clone

    @property
    def dataset_dir(self) -> Path:
        return self._lake_root / self.dataset_id

    @property
    def manifest_path(self) -> Path:
        return self.dataset_dir / "_transactions.json"

    def read_manifest(self) -> Dict[str, Any]:
        return _read_json(self.manifest_path, {"transactions": []})

    def transactions(self) -> List[Dict[str, Any]]:
        return list(self.read_manifest().get("transactions", []))

    def latest_txn_id(self) -> Optional[str]:
        txns = self.transactions()
        return txns[-1]["txn_id"] if txns else None


class Input(DatasetHandle):
    """Foundry-like Input handle supporting `mode='added'` and `mode='current'`."""

    def _consumer_state_path(self) -> Path:
        return self._lake_root / "_consumer_state.json"

    def _get_last_consumed_txn(self) -> Optional[str]:
        if not self._consumer_name:
            return None
        state = _read_json(self._consumer_state_path(), {})
        return state.get(f"{self._consumer_name}::{self.dataset_id}")

    def list_files(self, mode: str = "current") -> List[str]:
        txns = self.transactions()
        if not txns:
            return []

        if mode == "current":
            start_idx = 0
            for idx, txn in enumerate(txns):
                if txn.get("mode") == "SNAPSHOT":
                    start_idx = idx
            selected = txns[start_idx:]
        elif mode == "added":
            last_txn = self._get_last_consumed_txn()
            if last_txn is None:
                start_idx = 0
                for idx, txn in enumerate(txns):
                    if txn.get("mode") == "SNAPSHOT":
                        start_idx = idx
                selected = txns[start_idx:]
            else:
                last_pos = -1
                for idx, txn in enumerate(txns):
                    if txn["txn_id"] == last_txn:
                        last_pos = idx
                        break
                tail = txns[last_pos + 1 :] if last_pos >= 0 else txns
                snap_offset = None
                for offset, txn in enumerate(tail):
                    if txn.get("mode") == "SNAPSHOT":
                        snap_offset = offset
                selected = tail[snap_offset:] if snap_offset is not None else tail
        else:
            raise ValueError(f"Unsupported Input read mode: {mode!r}")

        files: List[str] = []
        for txn in selected:
            for rel_file in txn.get("files", []):
                fpath = self.dataset_dir / rel_file
                if fpath.exists():
                    files.append(fpath.as_posix())
        return files

    def has_data(self, mode: str = "current") -> bool:
        return len(self.list_files(mode=mode)) > 0

    def sql_read(self, mode: str = "current") -> Optional[str]:
        files = self.list_files(mode=mode)
        if not files:
            return None
        quoted = ", ".join(sql_quote(f) for f in files)
        return f"read_parquet([{quoted}], union_by_name=true)"

    def duckdb(self, conn: duckdb.DuckDBPyConnection, mode: str = "current") -> Optional[duckdb.DuckDBPyRelation]:
        expr = self.sql_read(mode=mode)
        if expr is None:
            return None
        return conn.sql(f"SELECT * FROM {expr}")


class Output(DatasetHandle):
    """Foundry-like Output handle writing atomic Parquet parts + `_transactions.json`."""

    def write_table(
        self,
        conn: duckdb.DuckDBPyConnection,
        query_or_rel: str | duckdb.DuckDBPyRelation,
        mode: str = "append",
        source_batches: Optional[Sequence[str]] = None,
        policy_version: str = "v1",
        allow_empty_append: bool = False,
    ) -> Optional[Dict[str, Any]]:
        norm_mode = mode.upper()
        if norm_mode not in ("APPEND", "SNAPSHOT"):
            raise ValueError(f"Unsupported Output write mode: {mode!r}")

        self.dataset_dir.mkdir(parents=True, exist_ok=True)
        tmp_view = f"_out_stage_{uuid.uuid4().hex[:12]}"
        if isinstance(query_or_rel, str):
            conn.execute(f"CREATE OR REPLACE TEMP VIEW {tmp_view} AS {query_or_rel}")
        else:
            query_or_rel.create_view(tmp_view, replace=True)
        try:
            row_count = int(conn.execute(f"SELECT COUNT(*) FROM {tmp_view}").fetchall()[0][0])
            if norm_mode == "APPEND" and row_count == 0 and not allow_empty_append:
                return None

            manifest = self.read_manifest()
            txns = manifest.get("transactions", [])
            seq = len(txns) + 1
            txn_id = f"{seq:06d}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"
            part_name = f"part-{txn_id}.parquet"
            tmp_parquet = self.dataset_dir / f".tmp-{part_name}"
            final_parquet = self.dataset_dir / part_name

            conn.execute(
                f"COPY (SELECT * FROM {tmp_view}) TO {sql_quote(tmp_parquet.as_posix())} (FORMAT PARQUET)"
            )
            os.replace(tmp_parquet, final_parquet)

            txn_record = {
                "txn_id": txn_id,
                "mode": norm_mode,
                "files": [part_name],
                "row_count": row_count,
                "created_utc": utc_now_iso(),
                "source_batches": list(source_batches or []),
                "policy_version": policy_version,
            }
            txns.append(txn_record)
            manifest["transactions"] = txns
            _atomic_write_json(self.manifest_path, manifest)
            return txn_record
        finally:
            conn.execute(f"DROP VIEW IF EXISTS {tmp_view}")


class DuckDBSession:
    """Lightweight context DuckDB handle mirroring `ctx.duckdb().conn`."""

    def __init__(self) -> None:
        self.conn = duckdb.connect(":memory:")
        self.conn.execute("SET TimeZone='UTC'")

    def close(self) -> None:
        self.conn.close()


class TransformContext:
    """Execution context passed to transforms (`ctx.duckdb()`, `ctx.policy`, etc.)."""

    def __init__(
        self,
        lake_root: Optional[Path | str] = None,
        raw_dir: Optional[Path | str] = None,
        policy_path: Optional[Path | str] = None,
    ) -> None:
        self.lake_root = Path(lake_root) if lake_root else DEFAULT_LAKE_ROOT
        self.raw_dir = Path(raw_dir) if raw_dir else DEFAULT_RAW_DIR
        self.policy_path = Path(policy_path) if policy_path else DEFAULT_POLICY_PATH
        self.policy = load_policy(self.policy_path)
        self._duckdb_session: Optional[DuckDBSession] = None

    def duckdb(self) -> DuckDBSession:
        if self._duckdb_session is None:
            self._duckdb_session = DuckDBSession()
        return self._duckdb_session

    def close(self) -> None:
        if self._duckdb_session is not None:
            self._duckdb_session.close()
            self._duckdb_session = None


def _advance_consumer_watermarks(
    lake_root: Path,
    transform_name: str,
    input_watermarks: Dict[str, Optional[str]],
) -> None:
    if not input_watermarks:
        return
    state_path = lake_root / "_consumer_state.json"
    state = _read_json(state_path, {})
    changed = False
    for dataset_id, txn_id in input_watermarks.items():
        if txn_id is not None:
            key = f"{transform_name}::{dataset_id}"
            if state.get(key) != txn_id:
                state[key] = txn_id
                changed = True
    if changed:
        _atomic_write_json(state_path, state)


def transform(**io_specs: DatasetHandle) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator binding named `Input` / `Output` handles and running with `TransformContext`."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        transform_name = f"{fn.__module__}.{fn.__name__}"

        @functools.wraps(fn)
        def wrapper(ctx: Optional[TransformContext] = None, **overrides: Any) -> Any:
            own_ctx = ctx is None
            active_ctx = ctx if ctx is not None else TransformContext()
            try:
                bound: Dict[str, Any] = {}
                input_watermarks: Dict[str, Optional[str]] = {}
                for arg_name, spec in io_specs.items():
                    if arg_name in overrides:
                        bound[arg_name] = overrides[arg_name]
                        continue
                    if isinstance(spec, Input):
                        b = spec.bind(active_ctx.lake_root, consumer_name=transform_name)
                        bound[arg_name] = b
                        input_watermarks[b.dataset_id] = b.latest_txn_id()
                    elif isinstance(spec, Output):
                        bound[arg_name] = spec.bind(active_ctx.lake_root, consumer_name=transform_name)
                    else:
                        bound[arg_name] = spec

                result = fn(active_ctx, **bound)
                _advance_consumer_watermarks(active_ctx.lake_root, transform_name, input_watermarks)
                return result
            finally:
                if own_ctx:
                    active_ctx.close()

        wrapper._io_specs = io_specs  # type: ignore[attr-defined]
        wrapper._transform_name = transform_name  # type: ignore[attr-defined]
        return wrapper

    return decorator


def incremental(**_kwargs: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Marker decorator matching Foundry `@incremental()` syntax."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        fn._is_incremental = True  # type: ignore[attr-defined]
        return fn

    return decorator
