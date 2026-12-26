"""Authenticated, read-only FastAPI feed server for Route Studio sample AIS data.

Designed for Palantir Foundry API ingestion and latency benchmarking:
  - Loads all CSVs from ``route_studio/sample/`` (or ``--data-dir``) into memory.
  - Binds strictly to ``127.0.0.1`` by default.
  - Protects all ``/v1/*`` endpoints with ``Authorization: Bearer <token>`` or
    ``X-API-Key: <token>`` using constant-time comparison.
  - Enforces a strict real-time timestamp cap (``DateTime <= current UTC``) by
    default so future rows and future daily files are never exposed.
  - Stamps every response with server receive/emit clocks and processing time.
  - Exposes batch pagination, flat array, NDJSON streaming, live window, replay,
    CSV file download, and server-side request metrics endpoints.
"""

from __future__ import annotations

import argparse
import bisect
import collections
import csv
import io
import json
import os
import re
import secrets
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "sample"
_DATE_RE = re.compile(r"(\d{4})(\d{2})(\d{2})")


def _utc_now_iso(epoch_s: float | None = None) -> str:
    dt = (
        datetime.fromtimestamp(epoch_s, tz=timezone.utc)
        if epoch_s is not None
        else datetime.now(timezone.utc)
    )
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _current_cutoff_utc() -> tuple[str, float]:
    now_epoch = time.time()
    dt_utc_sec_iso = datetime.fromtimestamp(now_epoch, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    return dt_utc_sec_iso, now_epoch


def _parse_iso_to_utc(value: str, param_name: str) -> tuple[str, float]:
    raw = value.strip()
    if raw.endswith("Z"):
        normalized = raw[:-1] + "+00:00"
    else:
        normalized = raw
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid ISO-8601 timestamp for '{param_name}': {value!r}",
        ) from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ"), dt.timestamp()


def _parse_iso_epoch_fast(iso_z: str) -> float:
    return datetime.fromisoformat(iso_z[:-1] + "+00:00").timestamp()


def _infer_file_date(filename: str, fallback_dt: str | None) -> str:
    match = _DATE_RE.search(filename)
    if match:
        return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    if fallback_dt and len(fallback_dt) >= 10:
        return fallback_dt[:10]
    return ""


def _parse_row(row: dict[str, str]) -> dict[str, Any]:
    return {
        "DateTime": row["DateTime"],
        "LAT": float(row["LAT"]),
        "LON": float(row["LON"]),
        "SOG": float(row["SOG"]),
        "COG": float(row["COG"]),
        "Heading": int(float(row["Heading"])),
        "Name": row["Name"],
        "IMO": row["IMO"],
        "Type": int(float(row["Type"])),
        "Status": int(float(row["Status"])),
        "ping_id": row["ping_id"],
    }


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 3)
    idx = (pct / 100.0) * (len(sorted_vals) - 1)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = idx - lo
    return round(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac, 3)


class SampleDataset:
    """In-memory indexed view over read-only Route Studio sample CSV files."""

    def __init__(self, data_dir: Path) -> None:
        t0 = time.perf_counter()
        self.data_dir = data_dir.resolve()
        if not self.data_dir.is_dir():
            raise FileNotFoundError(f"Sample data directory not found: {self.data_dir}")

        csv_files = sorted(p for p in self.data_dir.glob("*.csv") if p.is_file())
        if not csv_files:
            raise FileNotFoundError(f"No CSV files found in {self.data_dir}")

        all_rows: list[dict[str, Any]] = []
        self.files_by_name: dict[str, Path] = {}
        self.file_meta: list[dict[str, Any]] = []
        self.file_meta_by_name: dict[str, dict[str, Any]] = {}
        self.columns: list[str] = []
        vessel_counts: dict[tuple[str, str, int], int] = collections.Counter()

        for path in csv_files:
            row_count = 0
            first_dt: str | None = None
            with path.open("r", encoding="utf-8", newline="") as fh:
                reader = csv.DictReader(fh)
                if not self.columns and reader.fieldnames:
                    self.columns = list(reader.fieldnames)
                for raw in reader:
                    parsed = _parse_row(raw)
                    if first_dt is None:
                        first_dt = parsed["DateTime"]
                    all_rows.append(parsed)
                    vessel_counts[(parsed["IMO"], parsed["Name"], parsed["Type"])] += 1
                    row_count += 1

            meta = {
                "filename": path.name,
                "date": _infer_file_date(path.name, first_dt),
                "row_count": row_count,
                "size_bytes": path.stat().st_size,
                "url": f"/v1/files/{path.name}",
            }
            self.files_by_name[path.name] = path.resolve()
            self.file_meta.append(meta)
            self.file_meta_by_name[path.name] = meta

        all_rows.sort(key=lambda r: (r["DateTime"], r["ping_id"]))
        self.rows: list[dict[str, Any]] = all_rows
        self.all_datetimes: list[str] = [r["DateTime"] for r in all_rows]

        # Memoize unique ISO timestamps when building epoch array (much faster than parsing 225k times).
        epoch_cache: dict[str, float] = {}
        all_epochs: list[float] = []
        by_date: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
        for r in all_rows:
            dt_str = r["DateTime"]
            ep = epoch_cache.get(dt_str)
            if ep is None:
                ep = _parse_iso_epoch_fast(dt_str)
                epoch_cache[dt_str] = ep
            all_epochs.append(ep)
            by_date[dt_str[:10]].append(r)

        self.all_epochs: list[float] = all_epochs
        self.by_date: dict[str, list[dict[str, Any]]] = dict(sorted(by_date.items()))
        self.dates: list[str] = list(self.by_date.keys())

        self.vessels: list[dict[str, Any]] = [
            {"imo": imo, "name": name, "type": vtype, "ping_count": count}
            for (imo, name, vtype), count in sorted(
                vessel_counts.items(), key=lambda item: (item[0][1], item[0][0])
            )
        ]

        self.files_count = len(csv_files)
        self.total_pings = len(all_rows)
        self.min_datetime = all_rows[0]["DateTime"] if all_rows else None
        self.max_datetime = all_rows[-1]["DateTime"] if all_rows else None
        self.min_epoch = all_epochs[0] if all_epochs else 0.0
        self.max_epoch = all_epochs[-1] if all_epochs else 0.0
        self.dataset_span_s = max(1.0, self.max_epoch - self.min_epoch)
        self.load_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    def cutoff_index(self, cutoff_utc: str) -> int:
        return bisect.bisect_right(self.all_datetimes, cutoff_utc)

    def available_summary(self, cutoff_utc: str) -> dict[str, Any]:
        hi = self.cutoff_index(cutoff_utc)
        today_utc = cutoff_utc[:10]
        visible_rows = self.rows[:hi]
        dates = [d for d in self.dates if d <= today_utc and self.by_date[d][0]["DateTime"] <= cutoff_utc]
        vessel_counts: dict[tuple[str, str, int], int] = collections.Counter()
        for r in visible_rows:
            vessel_counts[(r["IMO"], r["Name"], r["Type"])] += 1
        vessels = [
            {"imo": imo, "name": name, "type": vtype, "ping_count": count}
            for (imo, name, vtype), count in sorted(
                vessel_counts.items(), key=lambda item: (item[0][1], item[0][0])
            )
        ]
        files_count = sum(1 for m in self.file_meta if m["date"] <= today_utc)
        return {
            "total_pings": hi,
            "min_datetime": visible_rows[0]["DateTime"] if visible_rows else None,
            "max_datetime": visible_rows[-1]["DateTime"] if visible_rows else None,
            "dates": dates,
            "vessels": vessels,
            "files_count": files_count,
        }

    def filter_rows(
        self,
        *,
        date: str | None = None,
        since: str | None = None,
        until: str | None = None,
        since_inclusive: bool = False,
        imo: str | None = None,
        vessel: str | None = None,
        max_datetime_utc: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        since_utc: str | None = None
        until_utc: str | None = None
        if since:
            since_utc, _ = _parse_iso_to_utc(since, "since")
        if until:
            until_utc, _ = _parse_iso_to_utc(until, "until")
        if since_utc and until_utc and since_utc > until_utc:
            raise HTTPException(
                status_code=400,
                detail="'since' must be less than or equal to 'until'",
            )

        if until_utc and max_datetime_utc:
            effective_until = min(until_utc, max_datetime_utc)
        else:
            effective_until = until_utc or max_datetime_utc

        if since_utc and effective_until:
            if since_inclusive and since_utc > effective_until:
                return [], effective_until
            if not since_inclusive and since_utc >= effective_until:
                return [], effective_until

        if date:
            date_clean = date.strip()
            if max_datetime_utc and date_clean > max_datetime_utc[:10]:
                return [], effective_until
            candidates = self.by_date.get(date_clean, [])
            if since_utc or effective_until:
                if since_inclusive:
                    candidates = [
                        r
                        for r in candidates
                        if (since_utc is None or r["DateTime"] >= since_utc)
                        and (effective_until is None or r["DateTime"] <= effective_until)
                    ]
                else:
                    candidates = [
                        r
                        for r in candidates
                        if (since_utc is None or r["DateTime"] > since_utc)
                        and (effective_until is None or r["DateTime"] <= effective_until)
                    ]
        elif since_utc or effective_until:
            if since_utc:
                lo = (
                    bisect.bisect_left(self.all_datetimes, since_utc)
                    if since_inclusive
                    else bisect.bisect_right(self.all_datetimes, since_utc)
                )
            else:
                lo = 0
            hi = (
                bisect.bisect_right(self.all_datetimes, effective_until)
                if effective_until
                else self.total_pings
            )
            candidates = self.rows[lo:hi] if lo < hi else []
        else:
            candidates = self.rows

        if imo:
            target_imo = imo.strip().upper()
            candidates = [r for r in candidates if r["IMO"].upper() == target_imo]
        if vessel:
            target_vessel = vessel.strip().upper()
            candidates = [r for r in candidates if target_vessel in r["Name"].upper()]

        return candidates, effective_until

    def slice_replay_window(
        self,
        *,
        sim_now_epoch: float,
        window_seconds: float,
        limit: int,
        max_epoch_cap: float | None = None,
    ) -> list[dict[str, Any]]:
        if max_epoch_cap is not None:
            sim_now_epoch = min(sim_now_epoch, max_epoch_cap)
        win_start = max(self.min_epoch, sim_now_epoch - window_seconds)
        lo = bisect.bisect_right(self.all_epochs, win_start)
        hi = bisect.bisect_right(self.all_epochs, sim_now_epoch)
        if max_epoch_cap is not None:
            hi = min(hi, bisect.bisect_right(self.all_epochs, max_epoch_cap))
        if lo >= hi:
            return []
        window_rows = self.rows[lo:hi]
        if len(window_rows) > limit:
            window_rows = window_rows[-limit:]
        return window_rows

    def slice_live_window(
        self,
        *,
        now_epoch: float,
        window_seconds: float,
        limit: int,
    ) -> list[dict[str, Any]]:
        win_start = now_epoch - window_seconds
        lo = bisect.bisect_right(self.all_epochs, win_start)
        hi = bisect.bisect_right(self.all_epochs, now_epoch)
        if lo >= hi:
            return []
        window_rows = self.rows[lo:hi]
        if len(window_rows) > limit:
            window_rows = window_rows[-limit:]
        return window_rows


class MetricsRecorder:
    """Thread-safe bounded ring buffer of recent HTTP request telemetry."""

    def __init__(self, maxlen: int = 500) -> None:
        self._lock = threading.Lock()
        self._recent: collections.deque[dict[str, Any]] = collections.deque(maxlen=maxlen)
        self._total_requests = 0
        self._total_rows_served = 0
        self._total_bytes_served = 0

    def record(self, entry: dict[str, Any]) -> None:
        with self._lock:
            self._recent.append(entry)
            self._total_requests += 1
            self._total_rows_served += int(entry.get("rows_returned") or 0)
            self._total_bytes_served += int(entry.get("payload_bytes") or 0)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            recent = list(self._recent)
            total_requests = self._total_requests
            total_rows_served = self._total_rows_served
            total_bytes_served = self._total_bytes_served

        latencies = sorted(float(item["server_ms"]) for item in recent)
        avg_ms = round(sum(latencies) / len(latencies), 3) if latencies else 0.0
        return {
            "total_requests": total_requests,
            "total_rows_served": total_rows_served,
            "total_bytes_served": total_bytes_served,
            "recent_count": len(recent),
            "avg_server_ms": avg_ms,
            "p50_server_ms": _percentile(latencies, 50.0),
            "p95_server_ms": _percentile(latencies, 95.0),
            "recent_requests": list(reversed(recent)),
        }


def _stamp_items(
    items: list[dict[str, Any]],
    emitted_utc: str,
    emitted_epoch_ms: float,
    extra: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    stamped: list[dict[str, Any]] = []
    for row in items:
        copy = dict(row)
        copy["server_emitted_utc"] = emitted_utc
        copy["server_emitted_epoch_ms"] = emitted_epoch_ms
        if extra:
            copy.update(extra)
        stamped.append(copy)
    return stamped


def _pagination_headers(
    *,
    total_matched: int,
    returned_count: int,
    has_more: bool,
    next_offset: int | None,
    max_datetime: str | None,
    cutoff_utc: str | None = None,
    effective_until: str | None = None,
) -> dict[str, str]:
    headers = {
        "X-Total-Matched": str(total_matched),
        "X-Returned-Count": str(returned_count),
        "X-Has-More": "true" if has_more else "false",
        "X-Next-Offset": "" if next_offset is None else str(next_offset),
        "X-Max-Datetime": max_datetime or "",
        "X-Effective-Until": effective_until or "",
    }
    if cutoff_utc is not None:
        headers["X-Cutoff-Utc"] = cutoff_utc
    return headers


def _extract_client_ip(request: Request) -> str:
    cf_ip = request.headers.get("cf-connecting-ip")
    if cf_ip:
        return cf_ip.strip()
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def create_app(
    data_dir: Path | str | None = None,
    api_token: str | None = None,
    realtime_cap: bool = True,
) -> FastAPI:
    """Create the configured FastAPI feed application."""
    resolved_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
    token = api_token or os.environ.get("ROUTE_STUDIO_API_TOKEN")
    if not token:
        token = secrets.token_urlsafe(32)

    dataset = SampleDataset(resolved_dir)
    metrics = MetricsRecorder(maxlen=500)
    server_start_epoch = time.time()

    app = FastAPI(
        title="Route Studio AIS Foundry Feed Server",
        description="Read-only, authenticated AIS sample dataset server for Palantir Foundry latency benchmarking.",
        version="1.1.0",
        docs_url="/docs",
        redoc_url=None,
    )
    app.state.dataset = dataset
    app.state.metrics = metrics
    app.state.api_token = token
    app.state.realtime_cap = realtime_cap

    def require_auth(
        authorization: str | None = Header(default=None),
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    ) -> str:
        provided: str | None = None
        if authorization:
            parts = authorization.strip().split(" ", 1)
            if len(parts) == 2 and parts[0].lower() == "bearer":
                provided = parts[1].strip()
        if provided is None and x_api_key:
            provided = x_api_key.strip()
        if not provided or not secrets.compare_digest(provided, token):
            raise HTTPException(
                status_code=401,
                detail="Missing or invalid API token. Supply Authorization: Bearer <token> or X-API-Key: <token>.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return provided

    @app.middleware("http")
    async def timing_and_audit_middleware(request: Request, call_next):
        request_id = uuid.uuid4().hex[:12]
        recv_epoch = time.time()
        recv_epoch_ms = round(recv_epoch * 1000.0, 3)
        recv_utc = _utc_now_iso(recv_epoch)
        t0 = time.perf_counter()

        request.state.request_id = request_id
        request.state.server_received_epoch_ms = recv_epoch_ms
        request.state.server_received_utc = recv_utc
        request.state.rows_returned = 0
        request.state.payload_bytes = None
        request.state.t0 = t0

        response = await call_next(request)

        server_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        emitted_epoch = time.time()
        emitted_epoch_ms = round(emitted_epoch * 1000.0, 3)

        response.headers["X-Request-Id"] = request_id
        response.headers["X-Server-Received-Epoch-Ms"] = f"{recv_epoch_ms:.3f}"
        response.headers["X-Server-Emitted-Epoch-Ms"] = f"{emitted_epoch_ms:.3f}"
        response.headers["X-Server-Processing-Ms"] = f"{server_ms:.3f}"

        raw_cl = response.headers.get("content-length")
        if request.state.payload_bytes is not None:
            payload_bytes = int(request.state.payload_bytes)
        elif raw_cl and raw_cl.isdigit():
            payload_bytes = int(raw_cl)
        else:
            payload_bytes = 0

        rows_returned = int(getattr(request.state, "rows_returned", 0) or 0)
        client_ip = _extract_client_ip(request)
        user_agent = request.headers.get("user-agent", "")[:160]
        path_with_query = (
            f"{request.url.path}?{request.url.query}" if request.url.query else request.url.path
        )

        metrics.record(
            {
                "ts_utc": recv_utc,
                "request_id": request_id,
                "method": request.method,
                "path": path_with_query,
                "status_code": response.status_code,
                "rows_returned": rows_returned,
                "payload_bytes": payload_bytes,
                "server_ms": server_ms,
                "client_ip": client_ip,
                "user_agent": user_agent,
            }
        )
        print(
            f"[{recv_utc}] {request.method} {path_with_query} {response.status_code} "
            f"rows={rows_returned} bytes={payload_bytes} server_ms={server_ms:.2f} ip={client_ip}",
            flush=True,
        )
        return response

    # Registered after @app.middleware so GZip wraps outside our timing/header middleware.
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.get("/health")
    def health() -> dict[str, Any]:
        cutoff_utc, now_epoch = _current_cutoff_utc()
        if realtime_cap:
            today_utc = cutoff_utc[:10]
            files_loaded = sum(1 for m in dataset.file_meta if m["date"] <= today_utc)
            total_pings = dataset.cutoff_index(cutoff_utc)
        else:
            files_loaded = dataset.files_count
            total_pings = dataset.total_pings
        return {
            "status": "ok",
            "server_utc": _utc_now_iso(now_epoch),
            "server_epoch_ms": round(now_epoch * 1000.0, 3),
            "cutoff_utc": cutoff_utc if realtime_cap else None,
            "realtime_cap": realtime_cap,
            "files_loaded": files_loaded,
            "total_pings": total_pings,
            "dataset_load_ms": dataset.load_ms,
        }

    @app.get("/v1/meta", dependencies=[Depends(require_auth)])
    def get_meta() -> dict[str, Any]:
        cutoff_utc, now_epoch = _current_cutoff_utc()
        if realtime_cap:
            summary = dataset.available_summary(cutoff_utc)
            return {
                "min_datetime": summary["min_datetime"],
                "max_datetime": summary["max_datetime"],
                "dates": summary["dates"],
                "vessels": summary["vessels"],
                "files_count": summary["files_count"],
                "total_pings": summary["total_pings"],
                "columns": dataset.columns,
                "cutoff_utc": cutoff_utc,
                "realtime_cap": True,
                "server_utc": _utc_now_iso(now_epoch),
                "server_epoch_ms": round(now_epoch * 1000.0, 3),
            }
        return {
            "min_datetime": dataset.min_datetime,
            "max_datetime": dataset.max_datetime,
            "dates": dataset.dates,
            "vessels": dataset.vessels,
            "files_count": dataset.files_count,
            "total_pings": dataset.total_pings,
            "columns": dataset.columns,
            "cutoff_utc": None,
            "realtime_cap": False,
            "server_utc": _utc_now_iso(now_epoch),
            "server_epoch_ms": round(now_epoch * 1000.0, 3),
        }

    @app.get("/v1/pings", dependencies=[Depends(require_auth)])
    def get_pings(
        request: Request,
        date: str | None = Query(default=None, description="Filter by UTC date YYYY-MM-DD."),
        since: str | None = Query(default=None, description="Lower ISO-8601 UTC timestamp (exclusive by default)."),
        until: str | None = Query(default=None, description="Inclusive upper ISO-8601 UTC timestamp (pin pagination snapshot)."),
        since_inclusive: bool = Query(default=False, description="Use DateTime >= since instead of DateTime > since."),
        imo: str | None = Query(default=None, description="Exact IMO filter (e.g. IMO9896440)."),
        vessel: str | None = Query(default=None, description="Case-insensitive vessel name substring."),
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=1000, ge=1, le=50000),
        stamp_rows: bool = Query(default=False, description="Attach server_emitted_* fields to each row."),
    ) -> JSONResponse:
        cutoff_utc, _ = _current_cutoff_utc()
        effective_cap = cutoff_utc if realtime_cap else None
        matched, effective_until = dataset.filter_rows(
            date=date,
            since=since,
            until=until,
            since_inclusive=since_inclusive,
            imo=imo,
            vessel=vessel,
            max_datetime_utc=effective_cap,
        )
        total_matched = len(matched)
        page = matched[offset : offset + limit]
        has_more = offset + len(page) < total_matched
        next_offset = (offset + len(page)) if has_more else None
        max_dt = page[-1]["DateTime"] if page else None

        emitted_epoch = time.time()
        emitted_epoch_ms = round(emitted_epoch * 1000.0, 3)
        emitted_utc = _utc_now_iso(emitted_epoch)
        items = _stamp_items(page, emitted_utc, emitted_epoch_ms) if stamp_rows else page
        processing_ms = round((time.perf_counter() - request.state.t0) * 1000.0, 3)
        request.state.rows_returned = len(items)

        headers = {"X-Effective-Until": effective_until or ""}
        if realtime_cap:
            headers["X-Cutoff-Utc"] = cutoff_utc
        return JSONResponse(
            content={
                "request_id": request.state.request_id,
                "server_received_utc": request.state.server_received_utc,
                "server_emitted_utc": emitted_utc,
                "server_emitted_epoch_ms": emitted_epoch_ms,
                "server_processing_ms": processing_ms,
                "cutoff_utc": effective_cap,
                "effective_until": effective_until,
                "since_inclusive": since_inclusive,
                "count": len(items),
                "total_matched": total_matched,
                "offset": offset,
                "limit": limit,
                "has_more": has_more,
                "next_offset": next_offset,
                "max_datetime": max_dt,
                "items": items,
            },
            headers=headers,
        )

    @app.get("/v1/pings/flat", dependencies=[Depends(require_auth)])
    def get_pings_flat(
        request: Request,
        date: str | None = Query(default=None),
        since: str | None = Query(default=None),
        until: str | None = Query(default=None),
        since_inclusive: bool = Query(default=False, description="Use DateTime >= since instead of DateTime > since."),
        imo: str | None = Query(default=None),
        vessel: str | None = Query(default=None),
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=1000, ge=1, le=50000),
        stamp_rows: bool = Query(default=False),
    ) -> JSONResponse:
        cutoff_utc, _ = _current_cutoff_utc()
        effective_cap = cutoff_utc if realtime_cap else None
        matched, effective_until = dataset.filter_rows(
            date=date,
            since=since,
            until=until,
            since_inclusive=since_inclusive,
            imo=imo,
            vessel=vessel,
            max_datetime_utc=effective_cap,
        )
        total_matched = len(matched)
        page = matched[offset : offset + limit]
        has_more = offset + len(page) < total_matched
        next_offset = (offset + len(page)) if has_more else None
        max_dt = page[-1]["DateTime"] if page else None

        if stamp_rows:
            emitted_epoch = time.time()
            items = _stamp_items(page, _utc_now_iso(emitted_epoch), round(emitted_epoch * 1000.0, 3))
        else:
            items = page

        request.state.rows_returned = len(items)
        headers = _pagination_headers(
            total_matched=total_matched,
            returned_count=len(items),
            has_more=has_more,
            next_offset=next_offset,
            max_datetime=max_dt,
            cutoff_utc=effective_cap,
            effective_until=effective_until,
        )
        return JSONResponse(content=items, headers=headers)

    @app.get("/v1/pings/ndjson", dependencies=[Depends(require_auth)])
    def get_pings_ndjson(
        request: Request,
        date: str | None = Query(default=None),
        since: str | None = Query(default=None),
        until: str | None = Query(default=None),
        since_inclusive: bool = Query(default=False, description="Use DateTime >= since instead of DateTime > since."),
        imo: str | None = Query(default=None),
        vessel: str | None = Query(default=None),
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=1000, ge=1, le=50000),
        stamp_rows: bool = Query(default=False),
    ) -> StreamingResponse:
        cutoff_utc, _ = _current_cutoff_utc()
        effective_cap = cutoff_utc if realtime_cap else None
        matched, effective_until = dataset.filter_rows(
            date=date,
            since=since,
            until=until,
            since_inclusive=since_inclusive,
            imo=imo,
            vessel=vessel,
            max_datetime_utc=effective_cap,
        )
        total_matched = len(matched)
        page = matched[offset : offset + limit]
        has_more = offset + len(page) < total_matched
        next_offset = (offset + len(page)) if has_more else None
        max_dt = page[-1]["DateTime"] if page else None

        emitted_epoch = time.time()
        emitted_utc = _utc_now_iso(emitted_epoch)
        emitted_epoch_ms = round(emitted_epoch * 1000.0, 3)

        request.state.rows_returned = len(page)
        headers = _pagination_headers(
            total_matched=total_matched,
            returned_count=len(page),
            has_more=has_more,
            next_offset=next_offset,
            max_datetime=max_dt,
            cutoff_utc=effective_cap,
            effective_until=effective_until,
        )

        def generate():
            for row in page:
                if stamp_rows:
                    out = dict(row)
                    out["server_emitted_utc"] = emitted_utc
                    out["server_emitted_epoch_ms"] = emitted_epoch_ms
                else:
                    out = row
                yield json.dumps(out, separators=(",", ":")) + "\n"

        return StreamingResponse(
            generate(),
            media_type="application/x-ndjson",
            headers=headers,
        )

    @app.get("/v1/stream/live", dependencies=[Depends(require_auth)])
    def stream_live(
        request: Request,
        window_seconds: float = Query(default=60.0, ge=1.0, le=86400.0),
        limit: int = Query(default=500, ge=1, le=10000),
        stamp_rows: bool = Query(default=True),
        flat: bool = Query(default=False),
    ) -> JSONResponse:
        cutoff_utc, now_epoch = _current_cutoff_utc()
        page = dataset.slice_live_window(
            now_epoch=now_epoch,
            window_seconds=window_seconds,
            limit=limit,
        )

        emitted_epoch = time.time()
        emitted_epoch_ms = round(emitted_epoch * 1000.0, 3)
        emitted_utc = _utc_now_iso(emitted_epoch)
        items = _stamp_items(page, emitted_utc, emitted_epoch_ms) if stamp_rows else page

        processing_ms = round((time.perf_counter() - request.state.t0) * 1000.0, 3)
        request.state.rows_returned = len(items)

        headers = {
            "X-Cutoff-Utc": cutoff_utc,
            "X-Returned-Count": str(len(items)),
        }
        if flat:
            return JSONResponse(content=items, headers=headers)

        return JSONResponse(
            content={
                "request_id": request.state.request_id,
                "server_received_utc": request.state.server_received_utc,
                "server_emitted_utc": emitted_utc,
                "server_emitted_epoch_ms": emitted_epoch_ms,
                "server_processing_ms": processing_ms,
                "cutoff_utc": cutoff_utc,
                "window_seconds": window_seconds,
                "count": len(items),
                "items": items,
            },
            headers=headers,
        )

    @app.get("/v1/stream/replay", dependencies=[Depends(require_auth)])
    def stream_replay(
        request: Request,
        window_seconds: float = Query(default=60.0, ge=1.0, le=3600.0),
        speed: float = Query(default=60.0, ge=0.1, le=3600.0),
        limit: int = Query(default=500, ge=1, le=10000),
        stamp_rows: bool = Query(default=True),
        flat: bool = Query(default=False),
    ) -> JSONResponse:
        cutoff_utc, now_epoch = _current_cutoff_utc()
        if realtime_cap:
            effective_max_epoch = min(dataset.max_epoch, now_epoch)
            effective_span = max(1.0, effective_max_epoch - dataset.min_epoch)
            max_epoch_cap: float | None = now_epoch
            effective_cutoff: str | None = cutoff_utc
        else:
            effective_max_epoch = dataset.max_epoch
            effective_span = dataset.dataset_span_s
            max_epoch_cap = None
            effective_cutoff = None

        if effective_max_epoch < dataset.min_epoch:
            page = []
            sim_now_epoch = dataset.min_epoch
        else:
            elapsed_sim = (now_epoch - server_start_epoch) * speed
            sim_now_epoch = dataset.min_epoch + (elapsed_sim % effective_span)
            page = dataset.slice_replay_window(
                sim_now_epoch=sim_now_epoch,
                window_seconds=window_seconds,
                limit=limit,
                max_epoch_cap=max_epoch_cap,
            )

        replay_sim_utc = _utc_now_iso(sim_now_epoch)
        emitted_epoch = time.time()
        emitted_epoch_ms = round(emitted_epoch * 1000.0, 3)
        emitted_utc = _utc_now_iso(emitted_epoch)
        items = (
            _stamp_items(
                page,
                emitted_utc,
                emitted_epoch_ms,
                extra={"replay_sim_utc": replay_sim_utc},
            )
            if stamp_rows
            else page
        )

        processing_ms = round((time.perf_counter() - request.state.t0) * 1000.0, 3)
        request.state.rows_returned = len(items)

        headers = {
            "X-Replay-Sim-Utc": replay_sim_utc,
            "X-Returned-Count": str(len(items)),
        }
        if effective_cutoff is not None:
            headers["X-Cutoff-Utc"] = effective_cutoff

        if flat:
            return JSONResponse(content=items, headers=headers)

        return JSONResponse(
            content={
                "request_id": request.state.request_id,
                "server_received_utc": request.state.server_received_utc,
                "server_emitted_utc": emitted_utc,
                "server_emitted_epoch_ms": emitted_epoch_ms,
                "server_processing_ms": processing_ms,
                "cutoff_utc": effective_cutoff,
                "replay_sim_utc": replay_sim_utc,
                "window_seconds": window_seconds,
                "speed": speed,
                "count": len(items),
                "items": items,
            },
            headers=headers,
        )

    @app.get("/v1/files", dependencies=[Depends(require_auth)])
    def list_files() -> JSONResponse:
        cutoff_utc, _ = _current_cutoff_utc()
        if not realtime_cap:
            files = [dict(m, partial_day=False) for m in dataset.file_meta]
            return JSONResponse(content={"count": len(files), "cutoff_utc": None, "files": files})

        today_utc = cutoff_utc[:10]
        visible_files: list[dict[str, Any]] = []
        for meta in dataset.file_meta:
            fdate = meta["date"]
            if fdate > today_utc:
                continue
            if fdate == today_utc:
                day_rows = dataset.by_date.get(fdate, [])
                capped_count = sum(1 for r in day_rows if r["DateTime"] <= cutoff_utc)
                visible_files.append(
                    {
                        "filename": meta["filename"],
                        "date": fdate,
                        "row_count": capped_count,
                        "size_bytes": None,
                        "partial_day": True,
                        "url": meta["url"],
                    }
                )
            else:
                visible_files.append(dict(meta, partial_day=False))

        return JSONResponse(
            content={"count": len(visible_files), "cutoff_utc": cutoff_utc, "files": visible_files},
            headers={"X-Cutoff-Utc": cutoff_utc},
        )

    @app.get("/v1/files/{filename}", dependencies=[Depends(require_auth)])
    def download_file(request: Request, filename: str):
        file_path = dataset.files_by_name.get(filename)
        if file_path is None:
            raise HTTPException(status_code=404, detail=f"File not found: {filename}")

        if realtime_cap:
            cutoff_utc, _ = _current_cutoff_utc()
            today_utc = cutoff_utc[:10]
            file_date = dataset.file_meta_by_name[filename]["date"]
            if file_date > today_utc:
                raise HTTPException(
                    status_code=404,
                    detail=f"File not yet available (future date {file_date}; cutoff {cutoff_utc})",
                )
            if file_date == today_utc:
                day_rows = [
                    r for r in dataset.by_date.get(file_date, []) if r["DateTime"] <= cutoff_utc
                ]
                request.state.rows_returned = len(day_rows)
                columns = dataset.columns or [
                    "DateTime",
                    "LAT",
                    "LON",
                    "SOG",
                    "COG",
                    "Heading",
                    "Name",
                    "IMO",
                    "Type",
                    "Status",
                    "ping_id",
                ]

                def generate_csv():
                    buf = io.StringIO()
                    writer = csv.writer(buf)
                    writer.writerow(columns)
                    yield buf.getvalue()
                    buf.seek(0)
                    buf.truncate(0)
                    for r in day_rows:
                        writer.writerow([r[col] for col in columns])
                        yield buf.getvalue()
                        buf.seek(0)
                        buf.truncate(0)

                return StreamingResponse(
                    generate_csv(),
                    media_type="text/csv",
                    headers={
                        "Content-Disposition": f'attachment; filename="{filename}"',
                        "X-Cutoff-Utc": cutoff_utc,
                        "X-Returned-Count": str(len(day_rows)),
                    },
                )

            return FileResponse(
                path=file_path,
                media_type="text/csv",
                filename=filename,
                headers={"X-Cutoff-Utc": cutoff_utc},
            )

        return FileResponse(path=file_path, media_type="text/csv", filename=filename)

    @app.get("/v1/metrics", dependencies=[Depends(require_auth)])
    def get_metrics() -> dict[str, Any]:
        return metrics.snapshot()

    return app


def run_feed_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
    data_dir: Path | str | None = None,
    token: str | None = None,
    realtime_cap: bool = True,
    hide_token: bool = False,
) -> None:
    """Start the Route Studio Foundry feed server via uvicorn."""
    import uvicorn

    active_token = token or os.environ.get("ROUTE_STUDIO_API_TOKEN") or secrets.token_urlsafe(32)
    should_hide = hide_token or os.environ.get("ROUTE_STUDIO_HIDE_TOKEN") == "1"
    resolved_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
    app = create_app(data_dir=resolved_dir, api_token=active_token, realtime_cap=realtime_cap)
    ds: SampleDataset = app.state.dataset
    cap_label = (
        "ENABLED (only rows with DateTime <= current UTC)"
        if realtime_cap
        else "DISABLED (full sample dataset exposed)"
    )
    token_display = "<hidden (loaded from environment)>" if should_hide else active_token

    print("=" * 72, flush=True)
    print("Route Studio AIS Foundry Feed Server", flush=True)
    print(f"  Bind URL    : http://{host}:{port}", flush=True)
    print(f"  Data dir    : {ds.data_dir}", flush=True)
    print(
        f"  Dataset     : {ds.files_count} CSV files | {ds.total_pings:,} pings | loaded in {ds.load_ms:.1f} ms",
        flush=True,
    )
    print(f"  Date range  : {ds.min_datetime} -> {ds.max_datetime}", flush=True)
    print(f"  Realtime cap: {cap_label}", flush=True)
    print(f"  API token   : {token_display}", flush=True)
    print("  Auth headers: Authorization: Bearer <token>  OR  X-API-Key: <token>", flush=True)
    print(
        "  Endpoints   : /health  /v1/meta  /v1/pings  /v1/pings/flat  /v1/pings/ndjson",
        flush=True,
    )
    print(
        "                /v1/stream/live  /v1/stream/replay  /v1/files  /v1/files/{filename}  /v1/metrics",
        flush=True,
    )
    print("=" * 72, flush=True)

    uvicorn.run(app, host=host, port=port, log_level="warning")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m route_studio.feed_server",
        description="Serve Route Studio sample AIS CSVs as an authenticated read-only FastAPI feed.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Host interface to bind (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=8000, help="Port to listen on (default: 8000).")
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Directory containing sample CSVs (default: route_studio/sample).",
    )
    parser.add_argument(
        "--token",
        default=None,
        help="Bearer / X-API-Key token (defaults to ROUTE_STUDIO_API_TOKEN env var or auto-generated).",
    )
    parser.add_argument(
        "--no-realtime-cap",
        action="store_true",
        help="Disable the real-time UTC timestamp cap and expose future sample rows/files.",
    )
    parser.add_argument(
        "--hide-token",
        action="store_true",
        help="Do not print the API token in the startup banner.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    run_feed_server(
        host=args.host,
        port=args.port,
        data_dir=args.data_dir,
        token=args.token,
        realtime_cap=not args.no_realtime_cap,
        hide_token=args.hide_token,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
