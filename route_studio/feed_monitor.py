"""Localhost-only real-time analytics & log monitor for the Route Studio feed server.

Connects strictly to ``http://127.0.0.1:8000`` (never exposed through ``cloudflared``),
loads the active API token server-side without ever sending it to the browser, and
streams structured query analytics, latency telemetry, and live access logs over SSE.
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse

DEFAULT_FEED_URL = "http://127.0.0.1:8000"
MONITOR_UA = "route-studio-monitor/1.0"
_LOCAL_IPS = {"127.0.0.1", "::1", "localhost"}


def _default_token_file() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "route_studio_feed_token.txt"
    return Path.home() / ".route_studio_feed_token.txt"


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


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class TokenLoader:
    """Thread-safe token loader that re-reads the token file whenever its mtime changes."""

    def __init__(self, explicit_token: str | None = None, token_file: Path | None = None) -> None:
        self._explicit = explicit_token.strip() if explicit_token else None
        self._token_file = token_file or _default_token_file()
        self._lock = threading.Lock()
        self._cached_token: str | None = None
        self._cached_mtime_ns: int | None = None

    def get(self) -> str:
        if self._explicit:
            return self._explicit
        env_tok = os.environ.get("ROUTE_STUDIO_API_TOKEN", "").strip()
        if env_tok:
            return env_tok
        with self._lock:
            try:
                stat = self._token_file.stat()
            except FileNotFoundError:
                return ""
            if self._cached_token is None or self._cached_mtime_ns != stat.st_mtime_ns:
                self._cached_token = self._token_file.read_text(encoding="utf-8").strip()
                self._cached_mtime_ns = stat.st_mtime_ns
            return self._cached_token


def _http_get_json(url: str, token: str | None = None, timeout: float = 3.0) -> dict[str, Any]:
    headers = {"User-Agent": MONITOR_UA, "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _classify_source(ip: str, user_agent: str) -> str:
    ua_l = (user_agent or "").lower()
    if ip in _LOCAL_IPS:
        return "local"
    if "mozilla/" in ua_l and "curl/" not in ua_l and "python" not in ua_l:
        return "browser"
    return "foundry"


def _parse_entry(raw: dict[str, Any]) -> dict[str, Any]:
    path_full = str(raw.get("path") or "/")
    split = urllib.parse.urlsplit(path_full)
    endpoint = split.path or "/"
    query_params = [
        {"key": k, "value": v}
        for k, v in urllib.parse.parse_qsl(split.query, keep_blank_values=True)
    ]
    ip = str(raw.get("client_ip") or "unknown")
    ua = str(raw.get("user_agent") or "")
    is_monitor_poll = ua.startswith("route-studio-monitor/")
    source_class = _classify_source(ip, ua)
    ts_utc = str(raw.get("ts_utc") or "")
    minute_bucket = ts_utc[:16] + "Z" if len(ts_utc) >= 16 else "unknown"
    status_code = int(raw.get("status_code") or 0)
    rows_returned = int(raw.get("rows_returned") or 0)
    payload_bytes = int(raw.get("payload_bytes") or 0)
    server_ms = float(raw.get("server_ms") or 0.0)
    raw_line = (
        f"[{ts_utc}] {raw.get('method', 'GET')} {path_full} {status_code} "
        f"rows={rows_returned} bytes={payload_bytes} server_ms={server_ms:.2f} ip={ip}"
    )
    return {
        "ts_utc": ts_utc,
        "minute_bucket": minute_bucket,
        "request_id": str(raw.get("request_id") or ""),
        "method": str(raw.get("method") or "GET"),
        "path": path_full,
        "endpoint": endpoint,
        "query_params": query_params,
        "status_code": status_code,
        "rows_returned": rows_returned,
        "payload_bytes": payload_bytes,
        "server_ms": round(server_ms, 3),
        "client_ip": ip,
        "user_agent": ua,
        "source_class": source_class,
        "is_monitor_poll": is_monitor_poll,
        "raw_line": raw_line,
    }


def _fetch_snapshot(
    feed_url: str,
    token_loader: TokenLoader,
    include_local_probes: bool = False,
) -> dict[str, Any]:
    base = feed_url.rstrip("/")
    token = token_loader.get()
    now_utc = _utc_now_iso()

    health: dict[str, Any] = {"status": "offline"}
    metrics_raw: dict[str, Any] | None = None
    upstream_error: str | None = None

    try:
        health = _http_get_json(f"{base}/health", token=None, timeout=2.5)
    except Exception as exc:
        upstream_error = f"Health check failed: {exc}"

    if token:
        try:
            metrics_raw = _http_get_json(f"{base}/v1/metrics", token=token, timeout=2.5)
        except urllib.error.HTTPError as exc:
            upstream_error = f"Metrics HTTP {exc.code}: {exc.reason}"
        except Exception as exc:
            upstream_error = f"Metrics fetch failed: {exc}"
    else:
        upstream_error = "API token not found on disk or in environment."

    recent_parsed = [_parse_entry(r) for r in (metrics_raw or {}).get("recent_requests", [])]
    non_monitor = [r for r in recent_parsed if not r["is_monitor_poll"]]

    foundry_count_all = sum(1 for r in non_monitor if r["source_class"] == "foundry")
    local_count_all = sum(1 for r in non_monitor if r["source_class"] == "local")
    browser_count_all = sum(1 for r in non_monitor if r["source_class"] == "browser")

    if include_local_probes:
        visible = non_monitor
    else:
        visible = [r for r in non_monitor if r["source_class"] != "local"]

    latencies = sorted(r["server_ms"] for r in visible)
    total_rows = sum(r["rows_returned"] for r in visible)
    total_bytes = sum(r["payload_bytes"] for r in visible)
    success_count = sum(1 for r in visible if 200 <= r["status_code"] < 400)
    error_count = sum(1 for r in visible if r["status_code"] >= 400)

    ep_map: dict[str, dict[str, Any]] = {}
    ip_map: dict[str, dict[str, Any]] = {}

    for r in visible:
        ep = r["endpoint"]
        ep_entry = ep_map.setdefault(
            ep,
            {"endpoint": ep, "count": 0, "rows": 0, "bytes": 0, "errors": 0, "latencies": []},
        )
        ep_entry["count"] += 1
        ep_entry["rows"] += r["rows_returned"]
        ep_entry["bytes"] += r["payload_bytes"]
        if r["status_code"] >= 400:
            ep_entry["errors"] += 1
        ep_entry["latencies"].append(r["server_ms"])

        ip = r["client_ip"]
        ip_entry = ip_map.setdefault(
            ip,
            {
                "client_ip": ip,
                "source_class": r["source_class"],
                "count": 0,
                "rows": 0,
                "bytes": 0,
                "errors": 0,
                "last_seen": r["ts_utc"],
                "last_ua": r["user_agent"],
            },
        )
        ip_entry["count"] += 1
        ip_entry["rows"] += r["rows_returned"]
        ip_entry["bytes"] += r["payload_bytes"]
        if r["status_code"] >= 400:
            ip_entry["errors"] += 1
        if r["ts_utc"] > ip_entry["last_seen"]:
            ip_entry["last_seen"] = r["ts_utc"]
            ip_entry["last_ua"] = r["user_agent"]

    by_endpoint = []
    for item in sorted(ep_map.values(), key=lambda x: (-x["count"], x["endpoint"])):
        lats = sorted(item["latencies"])
        by_endpoint.append(
            {
                "endpoint": item["endpoint"],
                "count": item["count"],
                "rows": item["rows"],
                "bytes": item["bytes"],
                "errors": item["errors"],
                "avg_ms": round(sum(lats) / len(lats), 3) if lats else 0.0,
                "p95_ms": _percentile(lats, 95.0),
            }
        )

    by_ip = sorted(ip_map.values(), key=lambda x: (-x["count"], x["client_ip"]))

    # Chronological order (oldest -> newest) for SVG timeline chart
    latency_series = [
        {
            "ts_utc": r["ts_utc"],
            "endpoint": r["endpoint"],
            "status_code": r["status_code"],
            "server_ms": r["server_ms"],
            "rows_returned": r["rows_returned"],
            "payload_bytes": r["payload_bytes"],
            "client_ip": r["client_ip"],
            "source_class": r["source_class"],
        }
        for r in reversed(visible[:60])
    ]

    # Category counts over visible requests (for sidebar badges)
    cat_counts = {
        "all": len(visible),
        "foundry": sum(1 for r in visible if r["source_class"] == "foundry"),
        "pings": sum(1 for r in visible if r["endpoint"].startswith("/v1/pings")),
        "stream": sum(1 for r in visible if r["endpoint"].startswith("/v1/stream/")),
        "meta_files": sum(
            1
            for r in visible
            if r["endpoint"] in ("/v1/meta", "/v1/files", "/openapi.json", "/docs", "/health")
            or r["endpoint"].startswith("/v1/files/")
        ),
        "errors": error_count,
    }

    return {
        "generated_utc": now_utc,
        "feed_url": base,
        "upstream_error": upstream_error,
        "include_local_probes": include_local_probes,
        "feed_health": {
            "status": health.get("status", "offline"),
            "cutoff_utc": health.get("cutoff_utc"),
            "realtime_cap": bool(health.get("realtime_cap", False)),
            "files_loaded": health.get("files_loaded", 0),
            "total_pings": health.get("total_pings", 0),
            "dataset_load_ms": health.get("dataset_load_ms", 0.0),
        },
        "summary": {
            "total_queries": len(visible),
            "foundry_queries": foundry_count_all,
            "local_queries": local_count_all,
            "browser_queries": browser_count_all,
            "monitor_polls_hidden": len(recent_parsed) - len(non_monitor),
            "total_rows": total_rows,
            "total_bytes": total_bytes,
            "avg_ms": round(sum(latencies) / len(latencies), 3) if latencies else 0.0,
            "p50_ms": _percentile(latencies, 50.0),
            "p95_ms": _percentile(latencies, 95.0),
            "success_count": success_count,
            "error_count": error_count,
        },
        "category_counts": cat_counts,
        "by_endpoint": by_endpoint,
        "by_ip": by_ip,
        "latency_series": latency_series,
        "requests": visible,
    }


DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="dark">
  <title>Route Studio Feed Monitor — Live Foundry Telemetry</title>
  <style>
    :root {
      color-scheme: dark;
      --bg-canvas: #090d16;
      --bg-surface: #0f1623;
      --bg-subtle: #151e2e;
      --bg-elevated: #1b2538;
      --border-subtle: #243047;
      --border-strong: #334361;
      --text-primary: #edf2f9;
      --text-secondary: #98a6be;
      --text-muted: #697894;
      --brand-primary: #6366f1;
      --brand-light: rgba(99, 102, 241, 0.16);
      --accent-cyan: #22d3ee;
      --accent-emerald: #10b981;
      --accent-amber: #f59e0b;
      --accent-rose: #f43f5e;
      --accent-violet: #a78bfa;
      --scrollbar-track: #0b101b;
      --scrollbar-thumb: #31415c;
      --font-sans: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
      --font-mono: ui-monospace, "Cascadia Code", "SFMono-Regular", Menlo, Consolas, monospace;
      scrollbar-color: var(--scrollbar-thumb) var(--scrollbar-track);
    }

    @supports not (scrollbar-color: auto) {
      * { scrollbar-width: auto; }
      ::-webkit-scrollbar { width: 10px; height: 10px; }
      ::-webkit-scrollbar-track { background: var(--scrollbar-track); }
      ::-webkit-scrollbar-thumb { background: var(--scrollbar-thumb); border-radius: 6px; }
    }

    *, *::before, *::after { box-sizing: border-box; }

    html, body {
      margin: 0;
      padding: 0;
      height: 100%;
      background: var(--bg-canvas);
      color: var(--text-primary);
      font-family: var(--font-sans);
      font-size: 13.5px;
      line-height: 1.45;
      -webkit-font-smoothing: antialiased;
    }

    .app-shell {
      display: grid;
      grid-template-columns: 264px minmax(0, 1fr);
      min-height: 100vh;
      height: 100vh;
      overflow: hidden;
    }

    /* Solid Grounded Sidebar + Tactile Moving Hover Items */
    .sidebar {
      margin: 0;
      height: 100%;
      border-radius: 0;
      background-color: var(--bg-surface);
      border-right: 1px solid var(--border-subtle);
      display: flex;
      flex-direction: column;
      padding: 18px 14px;
      gap: 18px;
      overflow-y: auto;
      overflow-x: hidden;
      z-index: 20;
    }

    .sidebar-brand {
      display: flex;
      align-items: center;
      gap: 11px;
      padding: 4px 6px 14px;
      border-bottom: 1px solid var(--border-subtle);
    }

    .brand-mark {
      width: 34px;
      height: 34px;
      border-radius: 9px;
      background: linear-gradient(135deg, rgba(99, 102, 241, 0.28), rgba(34, 211, 238, 0.22));
      border: 1px solid rgba(99, 102, 241, 0.55);
      display: grid;
      place-items: center;
      color: var(--accent-cyan);
      font-weight: 700;
      font-family: var(--font-mono);
      font-size: 12px;
      flex-shrink: 0;
    }

    .brand-title {
      font-size: 13.5px;
      font-weight: 700;
      letter-spacing: -0.01em;
      color: var(--text-primary);
    }

    .brand-sub {
      font-size: 11px;
      color: var(--text-muted);
      font-family: var(--font-mono);
    }

    .sidebar-group-label {
      font-size: 10.5px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--text-muted);
      padding: 0 6px;
      margin-bottom: 6px;
    }

    .sidebar-nav {
      display: flex;
      flex-direction: column;
      gap: 6px;
    }

    .sidebar-nav-item {
      --item-accent-color: var(--brand-primary);
      position: relative;
      display: flex;
      align-items: center;
      gap: 10px;
      width: 100%;
      padding: 9px 10px;
      border-radius: 8px;
      border: 1px solid var(--border-subtle);
      background-color: var(--bg-subtle);
      color: var(--text-secondary);
      font-family: inherit;
      font-size: 12.5px;
      font-weight: 500;
      text-align: left;
      cursor: pointer;
      transform: translateX(0);
      transition: transform 0.24s cubic-bezier(0.16, 1, 0.3, 1),
                  box-shadow 0.24s ease,
                  border-color 0.24s ease,
                  background-color 0.24s ease,
                  color 0.18s ease;
    }

    .sidebar-nav-item:hover {
      transform: translateX(6px);
      background-color: var(--bg-surface);
      border-color: var(--item-accent-color);
      color: var(--text-primary);
      box-shadow: 0 6px 20px -2px rgba(99, 102, 241, 0.18), 0 2px 6px -1px rgba(0, 0, 0, 0.25);
    }

    .sidebar-nav-item.active {
      transform: translateX(4px);
      background-color: var(--brand-light);
      border-color: var(--item-accent-color);
      color: var(--text-primary);
    }

    .sidebar-nav-item.active::before {
      content: "";
      position: absolute;
      inset-inline-start: -1px;
      inset-block: 6px;
      width: 3px;
      border-radius: 3px;
      background: var(--item-accent-color);
      box-shadow: 0 0 10px var(--item-accent-color);
    }

    .sidebar-nav-item.active:hover {
      transform: translateX(8px);
    }

    .sidebar-nav-item:focus-visible {
      outline: 2px solid var(--accent-cyan);
      outline-offset: 2px;
    }

    .item-icon-box {
      width: 24px;
      height: 24px;
      border-radius: 6px;
      background: rgba(255, 255, 255, 0.04);
      border: 1px solid rgba(255, 255, 255, 0.08);
      display: grid;
      place-items: center;
      font-size: 11px;
      font-weight: 700;
      font-family: var(--font-mono);
      color: var(--item-accent-color);
      flex-shrink: 0;
      transition: transform 0.22s ease, box-shadow 0.22s ease;
    }

    .sidebar-nav-item:hover .item-icon-box {
      transform: scale(1.1) rotate(1deg);
      box-shadow: 0 0 12px var(--item-accent-color);
    }

    .item-label {
      flex: 1;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .item-count {
      font-family: var(--font-mono);
      font-size: 11px;
      padding: 1px 6px;
      border-radius: 999px;
      background: rgba(15, 22, 35, 0.85);
      border: 1px solid var(--border-subtle);
      color: var(--text-secondary);
      min-width: 24px;
      text-align: center;
    }

    .sidebar-controls {
      margin-top: auto;
      padding-top: 14px;
      border-top: 1px solid var(--border-subtle);
      display: flex;
      flex-direction: column;
      gap: 10px;
    }

    .control-btn {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      padding: 8px 12px;
      border-radius: 8px;
      border: 1px solid var(--border-strong);
      background: var(--bg-subtle);
      color: var(--text-primary);
      font-family: inherit;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      transition: background 0.16s ease, border-color 0.16s ease;
    }

    .control-btn:hover { background: var(--bg-elevated); border-color: var(--accent-cyan); }
    .control-btn.paused { border-color: var(--accent-amber); color: var(--accent-amber); }

    .toggle-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 6px 8px;
      border-radius: 8px;
      background: var(--bg-subtle);
      border: 1px solid var(--border-subtle);
      font-size: 12px;
      color: var(--text-secondary);
      cursor: pointer;
    }

    .toggle-row input {
      accent-color: var(--accent-cyan);
      width: 15px;
      height: 15px;
      cursor: pointer;
    }

    /* Main Workspace */
    .main {
      display: flex;
      flex-direction: column;
      min-width: 0;
      height: 100%;
      overflow-y: auto;
      padding: 18px 22px 28px;
      gap: 16px;
    }

    .topbar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 12px 16px;
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      border-radius: 10px;
    }

    .topbar-left {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 12px;
    }

    .live-pill {
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 4px 10px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      background: rgba(16, 185, 129, 0.14);
      border: 1px solid rgba(16, 185, 129, 0.45);
      color: #6ee7b7;
    }

    .live-pill.paused {
      background: rgba(245, 158, 11, 0.14);
      border-color: rgba(245, 158, 11, 0.45);
      color: #fcd34d;
    }

    .live-pill.error {
      background: rgba(244, 63, 94, 0.14);
      border-color: rgba(244, 63, 94, 0.45);
      color: #fda4af;
    }

    .pulse-dot {
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: currentColor;
      box-shadow: 0 0 8px currentColor;
      animation: pulse 1.6s ease-in-out infinite;
    }

    .live-pill.paused .pulse-dot { animation: none; }

    @keyframes pulse {
      0%, 100% { opacity: 1; transform: scale(1); }
      50% { opacity: 0.45; transform: scale(0.85); }
    }

    .topbar-meta {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 10px;
      font-family: var(--font-mono);
      font-size: 11.5px;
      color: var(--text-secondary);
    }

    .meta-chip {
      padding: 3px 8px;
      border-radius: 6px;
      background: var(--bg-subtle);
      border: 1px solid var(--border-subtle);
      color: var(--text-secondary);
    }

    .meta-chip strong { color: var(--text-primary); font-weight: 600; }

    .ip-pills {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }

    .ip-pill {
      font-family: var(--font-mono);
      font-size: 11px;
      padding: 3px 8px;
      border-radius: 999px;
      border: 1px solid rgba(34, 211, 238, 0.4);
      background: rgba(34, 211, 238, 0.1);
      color: #67e8f9;
    }

    .ip-pill.local {
      border-color: var(--border-strong);
      background: var(--bg-subtle);
      color: var(--text-secondary);
    }

    .banner-error {
      padding: 10px 14px;
      border-radius: 8px;
      border: 1px solid rgba(244, 63, 94, 0.5);
      background: rgba(244, 63, 94, 0.12);
      color: #fecdd3;
      font-family: var(--font-mono);
      font-size: 12px;
      display: none;
    }

    .banner-error.show { display: block; }

    /* KPI Strip */
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
      gap: 12px;
    }

    .kpi-card {
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      border-radius: 10px;
      padding: 13px 15px;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }

    .kpi-label {
      font-size: 11px;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--text-muted);
    }

    .kpi-value {
      font-family: var(--font-mono);
      font-size: 21px;
      font-weight: 700;
      letter-spacing: -0.02em;
      color: var(--text-primary);
    }

    .kpi-sub {
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--text-secondary);
    }

    /* Visuals & Breakdown Row */
    .charts-grid {
      display: grid;
      grid-template-columns: minmax(0, 1.55fr) minmax(260px, 1fr);
      gap: 12px;
    }

    .panel {
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      border-radius: 10px;
      padding: 14px 16px;
      display: flex;
      flex-direction: column;
      gap: 10px;
      min-width: 0;
    }

    .panel-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
    }

    .panel-title {
      font-size: 12.5px;
      font-weight: 700;
      letter-spacing: 0.01em;
      color: var(--text-primary);
    }

    .panel-sub {
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--text-muted);
    }

    .chart-stage {
      position: relative;
      width: 100%;
      height: 185px;
      background: var(--bg-canvas);
      border: 1px solid var(--border-subtle);
      border-radius: 8px;
      overflow: hidden;
    }

    .chart-stage svg {
      width: 100%;
      height: 100%;
      display: block;
    }

    .chart-tooltip {
      position: absolute;
      pointer-events: none;
      background: rgba(15, 22, 35, 0.96);
      border: 1px solid var(--border-strong);
      border-radius: 7px;
      padding: 7px 10px;
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--text-primary);
      box-shadow: 0 10px 24px rgba(0, 0, 0, 0.45);
      white-space: nowrap;
      opacity: 0;
      transition: opacity 0.12s ease;
      z-index: 15;
    }

    .breakdown-split {
      display: grid;
      grid-template-columns: 1fr;
      gap: 10px;
    }

    .breakdown-list {
      display: flex;
      flex-direction: column;
      gap: 6px;
      max-height: 185px;
      overflow-y: auto;
    }

    .breakdown-row {
      display: flex;
      flex-direction: column;
      gap: 3px;
      padding: 6px 8px;
      border-radius: 6px;
      background: var(--bg-subtle);
      border: 1px solid var(--border-subtle);
    }

    .breakdown-row-top {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      font-family: var(--font-mono);
      font-size: 11.5px;
    }

    .breakdown-key {
      color: var(--text-primary);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .breakdown-val {
      color: var(--text-secondary);
      flex-shrink: 0;
    }

    .breakdown-bar {
      height: 4px;
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.06);
      overflow: hidden;
    }

    .breakdown-bar-fill {
      height: 100%;
      border-radius: 999px;
      background: linear-gradient(90deg, var(--brand-primary), var(--accent-cyan));
    }

    /* Queries / Raw Log Panel */
    .feed-toolbar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
    }

    .tab-group {
      display: inline-flex;
      background: var(--bg-canvas);
      border: 1px solid var(--border-subtle);
      border-radius: 8px;
      padding: 3px;
      gap: 3px;
    }

    .tab-btn {
      padding: 5px 11px;
      border-radius: 6px;
      border: none;
      background: transparent;
      color: var(--text-secondary);
      font-family: inherit;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
    }

    .tab-btn.active {
      background: var(--bg-elevated);
      color: var(--text-primary);
      box-shadow: inset 0 0 0 1px var(--border-strong);
    }

    .toolbar-right {
      display: flex;
      align-items: center;
      gap: 8px;
      flex: 1;
      max-width: 440px;
      justify-content: flex-end;
    }

    .search-input {
      width: 100%;
      min-width: 180px;
      padding: 7px 11px;
      border-radius: 7px;
      border: 1px solid var(--border-strong);
      background: var(--bg-canvas);
      color: var(--text-primary);
      font-family: var(--font-mono);
      font-size: 12px;
    }

    .search-input:focus {
      outline: 2px solid var(--accent-cyan);
      outline-offset: 1px;
    }

    /* Semantic Responsive Table */
    .table-wrapper {
      overflow: auto;
      max-inline-size: 100%;
      max-block-size: min(560px, 60vh);
      border: 1px solid var(--border-subtle);
      border-radius: 8px;
      background: var(--bg-canvas);
      container-type: inline-size;
    }

    .table-wrapper:focus-visible {
      outline: 2px solid var(--accent-cyan);
      outline-offset: 2px;
    }

    table {
      width: 100%;
      border-collapse: separate;
      border-spacing: 0;
      font-size: 12px;
      --label-1: "Time (UTC)";
      --label-2: "Status";
      --label-3: "Endpoint";
      --label-4: "Query Params";
      --label-5: "Rows";
      --label-6: "Bytes";
      --label-7: "Latency";
      --label-8: "Client";
    }

    caption.sr-only {
      position: absolute;
      width: 1px;
      height: 1px;
      overflow: hidden;
      clip-path: inset(50%);
      white-space: nowrap;
    }

    thead {
      position: sticky;
      inset-block-start: 0;
      z-index: 4;
    }

    thead th {
      background: var(--bg-elevated);
      color: var(--text-secondary);
      font-size: 10.5px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      text-align: left;
      padding: 9px 10px;
      border-bottom: 1px solid var(--border-strong);
      white-space: nowrap;
    }

    tbody tr.section-banner th {
      position: sticky;
      inset-block-start: 33px;
      z-index: 3;
      background: #131c2c;
      color: var(--accent-cyan);
      font-family: var(--font-mono);
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.04em;
      padding: 6px 10px;
      border-bottom: 1px solid var(--border-strong);
      border-top: 1px solid var(--border-subtle);
      text-align: left;
    }

    .banner-inner {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
    }

    .banner-tag {
      font-size: 10px;
      padding: 1px 6px;
      border-radius: 999px;
      background: rgba(34, 211, 238, 0.14);
      border: 1px solid rgba(34, 211, 238, 0.4);
      color: #67e8f9;
    }

    tbody tr.data-row {
      cursor: pointer;
    }

    tbody tr.data-row:hover td,
    tbody tr.data-row:hover th {
      background: rgba(99, 102, 241, 0.08);
    }

    tbody tr.data-row th {
      position: sticky;
      inset-inline-start: 0;
      z-index: 1;
      background: var(--bg-canvas);
      font-family: var(--font-mono);
      font-weight: 500;
      font-size: 11.5px;
      color: var(--text-secondary);
      padding: 8px 10px;
      border-bottom: 1px solid rgba(36, 48, 71, 0.65);
      white-space: nowrap;
      text-align: left;
    }

    tbody tr.data-row td {
      padding: 8px 10px;
      border-bottom: 1px solid rgba(36, 48, 71, 0.65);
      vertical-align: middle;
      color: var(--text-primary);
    }

    tbody tr.detail-row td {
      padding: 10px 14px;
      background: #0d1320;
      border-bottom: 1px solid var(--border-strong);
      font-family: var(--font-mono);
      font-size: 11.5px;
      color: var(--text-secondary);
    }

    .detail-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 8px 16px;
    }

    .detail-label {
      color: var(--text-muted);
      font-size: 10.5px;
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }

    .detail-val {
      color: var(--text-primary);
      word-break: break-all;
    }

    .status-badge {
      display: inline-block;
      font-family: var(--font-mono);
      font-size: 11px;
      font-weight: 700;
      padding: 2px 7px;
      border-radius: 999px;
      border: 1px solid transparent;
    }

    .status-2xx { background: rgba(16, 185, 129, 0.14); border-color: rgba(16, 185, 129, 0.45); color: #6ee7b7; }
    .status-4xx { background: rgba(245, 158, 11, 0.14); border-color: rgba(245, 158, 11, 0.45); color: #fcd34d; }
    .status-5xx { background: rgba(244, 63, 94, 0.16); border-color: rgba(244, 63, 94, 0.5); color: #fda4af; }

    .endpoint-cell {
      font-family: var(--font-mono);
      font-weight: 600;
      color: var(--text-primary);
      white-space: nowrap;
    }

    .param-chips {
      display: flex;
      flex-wrap: wrap;
      gap: 4px;
      max-width: 340px;
    }

    .param-chip {
      font-family: var(--font-mono);
      font-size: 10.5px;
      padding: 1px 6px;
      border-radius: 5px;
      background: var(--bg-subtle);
      border: 1px solid var(--border-subtle);
      color: var(--text-secondary);
      white-space: nowrap;
    }

    .param-chip span { color: var(--accent-cyan); }

    .num-cell {
      font-family: var(--font-mono);
      text-align: right;
      white-space: nowrap;
      color: var(--text-secondary);
    }

    .client-badge {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      font-family: var(--font-mono);
      font-size: 11px;
      padding: 2px 7px;
      border-radius: 6px;
      background: var(--bg-subtle);
      border: 1px solid var(--border-subtle);
      white-space: nowrap;
    }

    .client-badge.foundry {
      background: rgba(34, 211, 238, 0.12);
      border-color: rgba(34, 211, 238, 0.45);
      color: #67e8f9;
    }

    .client-badge.browser {
      background: rgba(167, 139, 250, 0.12);
      border-color: rgba(167, 139, 250, 0.4);
      color: #ddd6fe;
    }

    .empty-state {
      padding: 36px 16px;
      text-align: center;
      color: var(--text-muted);
      font-family: var(--font-mono);
      font-size: 12px;
    }

    /* Raw Log Tail */
    .raw-log-view {
      display: none;
      margin: 0;
      padding: 12px 14px;
      border-radius: 8px;
      border: 1px solid var(--border-subtle);
      background: #060910;
      color: #c9d6eb;
      font-family: var(--font-mono);
      font-size: 11.5px;
      line-height: 1.55;
      max-height: min(560px, 60vh);
      overflow: auto;
      white-space: pre;
    }

    .raw-log-view.active { display: block; }
    .table-wrapper.hidden { display: none; }

    /* Container Query Responsive Stacked Table */
    @container (width < 720px) {
      table, thead, tbody, tr, th, td { display: block; }
      thead { display: none; }
      tbody tr.section-banner th { inset-block-start: 0; }
      tbody tr.data-row {
        margin: 8px;
        border: 1px solid var(--border-strong);
        border-radius: 8px;
        overflow: hidden;
      }
      tbody tr.data-row th {
        position: sticky;
        inset-block-start: 30px;
        z-index: 2;
        background: var(--bg-elevated);
      }
      tbody tr.data-row td {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        text-align: right;
      }
      tbody tr.data-row td::before {
        color: var(--text-muted);
        font-size: 10.5px;
        text-transform: uppercase;
        font-family: var(--font-sans);
      }
      tbody tr.data-row td:nth-child(2)::before { content: var(--label-2) ": "; }
      tbody tr.data-row td:nth-child(3)::before { content: var(--label-3) ": "; }
      tbody tr.data-row td:nth-child(4)::before { content: var(--label-4) ": "; }
      tbody tr.data-row td:nth-child(5)::before { content: var(--label-5) ": "; }
      tbody tr.data-row td:nth-child(6)::before { content: var(--label-6) ": "; }
      tbody tr.data-row td:nth-child(7)::before { content: var(--label-7) ": "; }
      tbody tr.data-row td:nth-child(8)::before { content: var(--label-8) ": "; }
    }

    @media (max-width: 980px) {
      .app-shell { grid-template-columns: 1fr; height: auto; overflow: visible; }
      .sidebar { height: auto; border-right: none; border-bottom: 1px solid var(--border-subtle); }
      .charts-grid { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <div class="app-shell">
    <aside class="sidebar" aria-label="Feed monitor filters">
      <div class="sidebar-brand">
        <div class="brand-mark">RS</div>
        <div>
          <div class="brand-title">Feed Monitor</div>
          <div class="brand-sub">127.0.0.1:8001 → :8000</div>
        </div>
      </div>

      <div>
        <div class="sidebar-group-label">Traffic Views</div>
        <nav class="sidebar-nav" id="sidebar-nav">
          <button type="button" class="sidebar-nav-item active" data-filter="all" style="--item-accent-color: #6366f1;">
            <span class="item-icon-box">*</span>
            <span class="item-label">All Traffic</span>
            <span class="item-count" id="cnt-all">0</span>
          </button>
          <button type="button" class="sidebar-nav-item" data-filter="foundry" style="--item-accent-color: #22d3ee;">
            <span class="item-icon-box">PF</span>
            <span class="item-label">Foundry / External</span>
            <span class="item-count" id="cnt-foundry">0</span>
          </button>
          <button type="button" class="sidebar-nav-item" data-filter="pings" style="--item-accent-color: #10b981;">
            <span class="item-icon-box">PG</span>
            <span class="item-label">Pings (/v1/pings)</span>
            <span class="item-count" id="cnt-pings">0</span>
          </button>
          <button type="button" class="sidebar-nav-item" data-filter="stream" style="--item-accent-color: #a78bfa;">
            <span class="item-icon-box">ST</span>
            <span class="item-label">Live / Replay</span>
            <span class="item-count" id="cnt-stream">0</span>
          </button>
          <button type="button" class="sidebar-nav-item" data-filter="meta_files" style="--item-accent-color: #38bdf8;">
            <span class="item-icon-box">MF</span>
            <span class="item-label">Meta &amp; Files</span>
            <span class="item-count" id="cnt-meta_files">0</span>
          </button>
          <button type="button" class="sidebar-nav-item" data-filter="errors" style="--item-accent-color: #f43f5e;">
            <span class="item-icon-box">!</span>
            <span class="item-label">Errors (4xx/5xx)</span>
            <span class="item-count" id="cnt-errors">0</span>
          </button>
        </nav>
      </div>

      <div class="sidebar-controls">
        <div class="sidebar-group-label" style="margin-bottom: 0;">Stream Controls</div>
        <button type="button" class="control-btn" id="btn-pause">Pause Live Stream</button>
        <label class="toggle-row">
          <span>Show Local Probes</span>
          <input type="checkbox" id="chk-local">
        </label>
        <div style="font-family: var(--font-mono); font-size: 10.5px; color: var(--text-muted); padding: 0 4px;">
          Local-only monitor.<br>API token stays server-side.
        </div>
      </div>
    </aside>

    <main class="main">
      <header class="topbar">
        <div class="topbar-left">
          <span class="live-pill" id="live-pill"><span class="pulse-dot"></span><span id="live-label">Live SSE</span></span>
          <div class="topbar-meta">
            <span class="meta-chip">Cutoff: <strong id="meta-cutoff">—</strong></span>
            <span class="meta-chip">UTC: <strong id="clock-utc">—</strong></span>
            <span class="meta-chip">KST: <strong id="clock-kst">—</strong></span>
          </div>
        </div>
        <div class="ip-pills" id="ip-pills"></div>
      </header>

      <div class="banner-error" id="upstream-error" role="alert"></div>

      <section class="kpi-grid" aria-label="Key telemetry metrics">
        <div class="kpi-card">
          <div class="kpi-label">Total Queries</div>
          <div class="kpi-value" id="kpi-queries">0</div>
          <div class="kpi-sub" id="kpi-queries-sub">0 Foundry · 0 local hidden</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Rows Served</div>
          <div class="kpi-value" id="kpi-rows">0</div>
          <div class="kpi-sub" id="kpi-rows-sub">Across visible requests</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Payload Served</div>
          <div class="kpi-value" id="kpi-bytes">0 B</div>
          <div class="kpi-sub" id="kpi-bytes-sub">Uncompressed JSON bytes</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Server Latency</div>
          <div class="kpi-value" id="kpi-p50">0.0 ms</div>
          <div class="kpi-sub" id="kpi-p95">p95: 0.0 ms · avg: 0.0 ms</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Success Rate</div>
          <div class="kpi-value" id="kpi-success">—</div>
          <div class="kpi-sub" id="kpi-errors">0 errors (4xx/5xx)</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Live Capped Dataset</div>
          <div class="kpi-value" id="kpi-dataset">—</div>
          <div class="kpi-sub" id="kpi-dataset-sub">Files visible up to now</div>
        </div>
      </section>

      <section class="charts-grid" aria-label="Latency timeline and breakdowns">
        <div class="panel">
          <div class="panel-header">
            <span class="panel-title">Server Latency &amp; Rows Timeline</span>
            <span class="panel-sub" id="chart-sub">Last 60 requests · ms</span>
          </div>
          <div class="chart-stage" id="chart-stage">
            <svg id="latency-svg" viewBox="0 0 700 185" preserveAspectRatio="none" role="img" aria-label="Server processing latency timeline"></svg>
            <div class="chart-tooltip" id="chart-tooltip"></div>
          </div>
        </div>

        <div class="panel">
          <div class="panel-header">
            <span class="panel-title">Endpoints &amp; Client IPs</span>
            <span class="panel-sub" id="breakdown-sub">Live distribution</span>
          </div>
          <div class="breakdown-split">
            <div class="breakdown-list" id="endpoint-breakdown"></div>
            <div class="breakdown-list" id="ip-breakdown" style="max-height: 92px;"></div>
          </div>
        </div>
      </section>

      <section class="panel" aria-label="Live request queries and access logs">
        <div class="feed-toolbar">
          <div class="tab-group" role="tablist" aria-label="Log view mode">
            <button type="button" class="tab-btn active" id="tab-table" role="tab" aria-selected="true">Structured Queries Table</button>
            <button type="button" class="tab-btn" id="tab-raw" role="tab" aria-selected="false">Raw Access Log Tail</button>
          </div>
          <div class="toolbar-right">
            <input type="search" class="search-input" id="search-input" placeholder="Filter by endpoint, param, IP, request id..." aria-label="Filter queries">
            <button type="button" class="control-btn" id="btn-copy-log" style="display: none; white-space: nowrap;">Copy Log</button>
          </div>
        </div>

        <div tabindex="0" role="region" aria-labelledby="queries-table-caption" class="table-wrapper" id="table-wrapper">
          <table>
            <caption id="queries-table-caption" class="sr-only">Real-time Route Studio feed server queries</caption>
            <thead>
              <tr>
                <th>Time (UTC)</th>
                <th>Status</th>
                <th>Endpoint</th>
                <th>Query Params</th>
                <th style="text-align: right;">Rows</th>
                <th style="text-align: right;">Bytes</th>
                <th style="text-align: right;">Latency</th>
                <th>Client</th>
              </tr>
            </thead>
            <tbody id="queries-tbody">
              <tr><td colspan="8" class="empty-state">Waiting for live stream snapshot...</td></tr>
            </tbody>
          </table>
        </div>

        <pre class="raw-log-view" id="raw-log-view" aria-label="Raw access log output"></pre>
      </section>
    </main>
  </div>

  <script>
    (function () {
      "use strict";

      const state = {
        snapshot: null,
        filter: "all",
        search: "",
        viewMode: "table",
        paused: false,
        includeLocal: false,
        expandedIds: new Set(),
        evtSource: null,
      };

      const el = (id) => document.getElementById(id);

      function fmtBytes(bytes) {
        if (!bytes) return "0 B";
        const units = ["B", "KB", "MB", "GB"];
        let v = Number(bytes);
        let i = 0;
        while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
        return (i === 0 ? v.toFixed(0) : v.toFixed(v >= 10 ? 1 : 2)) + " " + units[i];
      }

      function fmtNum(n) {
        return Number(n || 0).toLocaleString("en-US");
      }

      function esc(s) {
        return String(s ?? "")
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;")
          .replace(/'/g, "&#39;");
      }

      function statusClass(code) {
        if (code >= 500) return "status-5xx";
        if (code >= 400) return "status-4xx";
        return "status-2xx";
      }

      function matchesFilter(row) {
        if (state.filter === "foundry" && row.source_class !== "foundry") return false;
        if (state.filter === "pings" && !row.endpoint.startsWith("/v1/pings")) return false;
        if (state.filter === "stream" && !row.endpoint.startsWith("/v1/stream/")) return false;
        if (
          state.filter === "meta_files" &&
          !(
            row.endpoint === "/v1/meta" ||
            row.endpoint === "/v1/files" ||
            row.endpoint === "/openapi.json" ||
            row.endpoint === "/docs" ||
            row.endpoint === "/health" ||
            row.endpoint.startsWith("/v1/files/")
          )
        ) return false;
        if (state.filter === "errors" && row.status_code < 400) return false;

        if (state.search) {
          const q = state.search.toLowerCase();
          const haystack = (
            row.path + " " + row.client_ip + " " + row.user_agent + " " + row.request_id + " " + row.status_code
          ).toLowerCase();
          if (!haystack.includes(q)) return false;
        }
        return true;
      }

      function updateClocks() {
        const now = new Date();
        el("clock-utc").textContent = now.toISOString().slice(11, 19) + "Z";
        const kst = new Date(now.getTime() + 9 * 3600 * 1000);
        el("clock-kst").textContent = kst.toISOString().slice(11, 19);
      }
      updateClocks();
      setInterval(updateClocks, 1000);

      function renderChart(series) {
        const svg = el("latency-svg");
        const tip = el("chart-tooltip");
        const W = 700, H = 185, PAD_L = 42, PAD_R = 14, PAD_T = 16, PAD_B = 24;
        const innerW = W - PAD_L - PAD_R;
        const innerH = H - PAD_T - PAD_B;

        if (!series || series.length === 0) {
          svg.innerHTML = '<text x="350" y="96" text-anchor="middle" fill="#697894" font-family="monospace" font-size="12">No requests yet for this view</text>';
          return;
        }

        const maxMs = Math.max(5, ...series.map((d) => d.server_ms)) * 1.15;
        const barW = Math.max(4, Math.min(24, (innerW / series.length) * 0.68));
        const step = series.length > 1 ? innerW / series.length : innerW;

        let out = "";
        for (let i = 0; i <= 3; i++) {
          const val = (maxMs * i) / 3;
          const y = PAD_T + innerH - (val / maxMs) * innerH;
          out += `<line x1="${PAD_L}" y1="${y.toFixed(1)}" x2="${W - PAD_R}" y2="${y.toFixed(1)}" stroke="#1d273b" stroke-width="1"/>`;
          out += `<text x="${PAD_L - 6}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" fill="#697894" font-family="monospace" font-size="10">${val.toFixed(val >= 10 ? 0 : 1)}</text>`;
        }

        series.forEach((d, idx) => {
          const cx = PAD_L + step * idx + step / 2;
          const h = Math.max(3, (d.server_ms / maxMs) * innerH);
          const y = PAD_T + innerH - h;
          const color = d.status_code >= 500 ? "#f43f5e" : d.status_code >= 400 ? "#f59e0b" : d.source_class === "foundry" ? "#22d3ee" : "#6366f1";
          out += `<rect class="chart-bar" data-idx="${idx}" x="${(cx - barW / 2).toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" rx="2" fill="${color}" fill-opacity="0.88"/>`;
        });

        const firstTs = series[0].ts_utc.slice(11, 19) + "Z";
        const lastTs = series[series.length - 1].ts_utc.slice(11, 19) + "Z";
        out += `<text x="${PAD_L}" y="${H - 7}" fill="#697894" font-family="monospace" font-size="10">${esc(firstTs)}</text>`;
        out += `<text x="${W - PAD_R}" y="${H - 7}" text-anchor="end" fill="#697894" font-family="monospace" font-size="10">${esc(lastTs)}</text>`;

        svg.innerHTML = out;
        el("chart-sub").textContent = `${series.length} req · peak ${Math.max(...series.map((d) => d.server_ms)).toFixed(2)} ms`;

        svg.querySelectorAll(".chart-bar").forEach((rect) => {
          rect.addEventListener("mouseenter", () => {
            const d = series[Number(rect.dataset.idx)];
            if (!d) return;
            tip.innerHTML = `<div><strong>${esc(d.endpoint)}</strong> (${d.status_code})</div><div>${esc(d.ts_utc.slice(11, 23))}Z · ${d.server_ms.toFixed(2)} ms</div><div>rows: ${fmtNum(d.rows_returned)} · ${fmtBytes(d.payload_bytes)} · ${esc(d.client_ip)}</div>`;
            tip.style.opacity = "1";
          });
          rect.addEventListener("mousemove", (ev) => {
            const stage = el("chart-stage").getBoundingClientRect();
            const x = Math.min(stage.width - 210, Math.max(8, ev.clientX - stage.left + 12));
            const y = Math.max(8, ev.clientY - stage.top - 58);
            tip.style.left = x + "px";
            tip.style.top = y + "px";
          });
          rect.addEventListener("mouseleave", () => {
            tip.style.opacity = "0";
          });
        });
      }

      function renderBreakdowns(byEp, byIp) {
        const epBox = el("endpoint-breakdown");
        if (!byEp.length) {
          epBox.innerHTML = '<div class="empty-state" style="padding: 12px;">No endpoints hit yet</div>';
        } else {
          const maxCount = Math.max(1, ...byEp.map((e) => e.count));
          epBox.innerHTML = byEp.map((e) => {
            const pct = Math.max(4, (e.count / maxCount) * 100);
            return `<div class="breakdown-row">
              <div class="breakdown-row-top">
                <span class="breakdown-key">${esc(e.endpoint)}</span>
                <span class="breakdown-val">${e.count}x · ${e.avg_ms.toFixed(2)}ms · ${fmtNum(e.rows)} rows</span>
              </div>
              <div class="breakdown-bar"><div class="breakdown-bar-fill" style="width:${pct.toFixed(1)}%"></div></div>
            </div>`;
          }).join("");
        }

        const ipBox = el("ip-breakdown");
        if (!byIp.length) {
          ipBox.innerHTML = "";
        } else {
          ipBox.innerHTML = byIp.map((ip) => {
            const tag = ip.source_class === "foundry" ? "FOUNDRY/EXT" : ip.source_class.toUpperCase();
            return `<div class="breakdown-row">
              <div class="breakdown-row-top">
                <span class="breakdown-key">${esc(ip.client_ip)} <span style="color:var(--text-muted);font-size:10px;">[${tag}]</span></span>
                <span class="breakdown-val">${ip.count} req · ${fmtBytes(ip.bytes)}</span>
              </div>
            </div>`;
          }).join("");
        }
      }

      function renderTable(rows) {
        const tbody = el("queries-tbody");
        if (!rows.length) {
          tbody.innerHTML = '<tr><td colspan="8" class="empty-state">No matching requests in the current filter.</td></tr>';
          return;
        }

        const groups = [];
        let currentBucket = null;
        for (const r of rows) {
          if (r.minute_bucket !== currentBucket) {
            currentBucket = r.minute_bucket;
            groups.push({ bucket: currentBucket, items: [r] });
          } else {
            groups[groups.length - 1].items.push(r);
          }
        }

        let html = "";
        for (const g of groups) {
          const groupRows = g.items.reduce((s, r) => s + r.rows_returned, 0);
          html += `<tr class="section-banner"><th colspan="8">
            <div class="banner-inner">
              <span>${esc(g.bucket)}</span>
              <span class="banner-tag">${g.items.length} req · ${fmtNum(groupRows)} rows</span>
            </div>
          </th></tr>`;

          for (const r of g.items) {
            const timeShort = r.ts_utc ? r.ts_utc.slice(11, 23) + "Z" : "—";
            const paramsHtml = r.query_params.length
              ? r.query_params.map((p) => `<span class="param-chip"><span>${esc(p.key)}</span>=${esc(p.value)}</span>`).join("")
              : '<span style="color:var(--text-muted);font-family:var(--font-mono);font-size:11px;">—</span>';
            const expanded = state.expandedIds.has(r.request_id);
            const srcClass = r.source_class === "foundry" ? "foundry" : r.source_class === "browser" ? "browser" : "";

            html += `<tr class="data-row" data-reqid="${esc(r.request_id)}">
              <th>${esc(timeShort)}</th>
              <td><span class="status-badge ${statusClass(r.status_code)}">${r.status_code}</span></td>
              <td class="endpoint-cell">${esc(r.method)} ${esc(r.endpoint)}</td>
              <td><div class="param-chips">${paramsHtml}</div></td>
              <td class="num-cell">${fmtNum(r.rows_returned)}</td>
              <td class="num-cell">${fmtBytes(r.payload_bytes)}</td>
              <td class="num-cell">${r.server_ms.toFixed(2)} ms</td>
              <td><span class="client-badge ${srcClass}">${esc(r.client_ip)}</span></td>
            </tr>`;

            if (expanded) {
              html += `<tr class="detail-row"><td colspan="8">
                <div class="detail-grid">
                  <div><div class="detail-label">Request ID</div><div class="detail-val">${esc(r.request_id)}</div></div>
                  <div><div class="detail-label">Source Class</div><div class="detail-val">${esc(r.source_class)}</div></div>
                  <div><div class="detail-label">Full Timestamp</div><div class="detail-val">${esc(r.ts_utc)}</div></div>
                  <div><div class="detail-label">Full Path</div><div class="detail-val">${esc(r.path)}</div></div>
                  <div style="grid-column: 1 / -1;"><div class="detail-label">User-Agent</div><div class="detail-val">${esc(r.user_agent || "—")}</div></div>
                </div>
              </td></tr>`;
            }
          }
        }

        tbody.innerHTML = html;
        tbody.querySelectorAll("tr.data-row").forEach((tr) => {
          tr.addEventListener("click", () => {
            const id = tr.dataset.reqid;
            if (!id) return;
            if (state.expandedIds.has(id)) state.expandedIds.delete(id);
            else state.expandedIds.add(id);
            if (state.snapshot) renderTable(state.snapshot.requests.filter(matchesFilter));
          });
        });
      }

      function renderRawLog(rows) {
        const pre = el("raw-log-view");
        if (!rows.length) {
          pre.textContent = "No matching log lines.";
          return;
        }
        pre.textContent = rows.map((r) => r.raw_line).join("\n");
      }

      function renderAll(snap) {
        if (!snap) return;
        state.snapshot = snap;

        const errEl = el("upstream-error");
        if (snap.upstream_error) {
          errEl.textContent = snap.upstream_error;
          errEl.classList.add("show");
        } else {
          errEl.classList.remove("show");
        }

        const pill = el("live-pill");
        const label = el("live-label");
        pill.className = "live-pill" + (state.paused ? " paused" : snap.upstream_error ? " error" : "");
        label.textContent = state.paused ? "Paused" : snap.upstream_error ? "Degraded" : "Live SSE";

        el("meta-cutoff").textContent = snap.feed_health.cutoff_utc || "unbounded";

        const s = snap.summary;
        el("kpi-queries").textContent = fmtNum(s.total_queries);
        el("kpi-queries-sub").textContent = `${fmtNum(s.foundry_queries)} Foundry/ext · ${fmtNum(s.local_queries)} local`;
        el("kpi-rows").textContent = fmtNum(s.total_rows);
        el("kpi-bytes").textContent = fmtBytes(s.total_bytes);
        el("kpi-p50").textContent = s.p50_ms.toFixed(2) + " ms";
        el("kpi-p95").textContent = `p95: ${s.p95_ms.toFixed(2)} ms · avg: ${s.avg_ms.toFixed(2)} ms`;
        if (s.total_queries > 0) {
          const pct = (s.success_count / s.total_queries) * 100;
          el("kpi-success").textContent = pct.toFixed(1) + "%";
        } else {
          el("kpi-success").textContent = "—";
        }
        el("kpi-errors").textContent = `${fmtNum(s.error_count)} errors (4xx/5xx)`;
        el("kpi-dataset").textContent = fmtNum(snap.feed_health.total_pings);
        el("kpi-dataset-sub").textContent = `${snap.feed_health.files_loaded} files visible (realtime cap: ${snap.feed_health.realtime_cap ? "ON" : "OFF"})`;

        const c = snap.category_counts;
        Object.keys(c).forEach((k) => {
          const node = el("cnt-" + k);
          if (node) node.textContent = fmtNum(c[k]);
        });

        el("ip-pills").innerHTML = snap.by_ip.slice(0, 4).map((ip) =>
          `<span class="ip-pill ${ip.source_class === "local" ? "local" : ""}">${esc(ip.client_ip)} (${ip.count})</span>`
        ).join("");

        renderChart(snap.latency_series);
        renderBreakdowns(snap.by_endpoint, snap.by_ip);

        const filtered = snap.requests.filter(matchesFilter);
        renderTable(filtered);
        renderRawLog(filtered);
      }

      function connectStream() {
        if (state.evtSource) {
          state.evtSource.close();
          state.evtSource = null;
        }
        if (state.paused) return;
        const url = `/api/stream?include_local_probes=${state.includeLocal ? "true" : "false"}`;
        const es = new EventSource(url);
        state.evtSource = es;
        es.onmessage = (ev) => {
          if (state.paused) return;
          try {
            const data = JSON.parse(ev.data);
            renderAll(data);
          } catch (_) {}
        };
        es.onerror = () => {
          el("live-pill").className = "live-pill error";
          el("live-label").textContent = "Reconnecting";
        };
      }

      async function fetchOnce() {
        try {
          const r = await fetch(`/api/snapshot?include_local_probes=${state.includeLocal ? "true" : "false"}`);
          if (r.ok) renderAll(await r.json());
        } catch (_) {}
      }

      document.querySelectorAll(".sidebar-nav-item").forEach((btn) => {
        btn.addEventListener("click", () => {
          document.querySelectorAll(".sidebar-nav-item").forEach((b) => b.classList.remove("active"));
          btn.classList.add("active");
          state.filter = btn.dataset.filter;
          if (state.snapshot) {
            const filtered = state.snapshot.requests.filter(matchesFilter);
            renderTable(filtered);
            renderRawLog(filtered);
          }
        });
      });

      el("btn-pause").addEventListener("click", () => {
        state.paused = !state.paused;
        el("btn-pause").textContent = state.paused ? "Resume Live Stream" : "Pause Live Stream";
        el("btn-pause").classList.toggle("paused", state.paused);
        if (state.paused) {
          if (state.evtSource) { state.evtSource.close(); state.evtSource = null; }
          el("live-pill").className = "live-pill paused";
          el("live-label").textContent = "Paused";
        } else {
          connectStream();
        }
      });

      el("chk-local").addEventListener("change", (ev) => {
        state.includeLocal = Boolean(ev.target.checked);
        fetchOnce();
        if (!state.paused) connectStream();
      });

      el("search-input").addEventListener("input", (ev) => {
        state.search = ev.target.value.trim();
        if (state.snapshot) {
          const filtered = state.snapshot.requests.filter(matchesFilter);
          renderTable(filtered);
          renderRawLog(filtered);
        }
      });

      el("tab-table").addEventListener("click", () => {
        state.viewMode = "table";
        el("tab-table").classList.add("active");
        el("tab-table").setAttribute("aria-selected", "true");
        el("tab-raw").classList.remove("active");
        el("tab-raw").setAttribute("aria-selected", "false");
        el("table-wrapper").classList.remove("hidden");
        el("raw-log-view").classList.remove("active");
        el("btn-copy-log").style.display = "none";
      });

      el("tab-raw").addEventListener("click", () => {
        state.viewMode = "raw";
        el("tab-raw").classList.add("active");
        el("tab-raw").setAttribute("aria-selected", "true");
        el("tab-table").classList.remove("active");
        el("tab-table").setAttribute("aria-selected", "false");
        el("table-wrapper").classList.add("hidden");
        el("raw-log-view").classList.add("active");
        el("btn-copy-log").style.display = "inline-flex";
      });

      el("btn-copy-log").addEventListener("click", async () => {
        const text = el("raw-log-view").textContent || "";
        try {
          await navigator.clipboard.writeText(text);
          el("btn-copy-log").textContent = "Copied!";
          setTimeout(() => { el("btn-copy-log").textContent = "Copy Log"; }, 1400);
        } catch (_) {}
      });

      fetchOnce();
      connectStream();
    })();
  </script>
</body>
</html>
"""


def create_monitor_app(
    *,
    feed_url: str = DEFAULT_FEED_URL,
    token_file: Path | str | None = None,
    explicit_token: str | None = None,
) -> FastAPI:
    """Create the localhost-only FastAPI analytics dashboard app."""
    loader = TokenLoader(
        explicit_token=explicit_token,
        token_file=Path(token_file) if token_file else None,
    )
    app = FastAPI(
        title="Route Studio Feed Monitor",
        description="Localhost-only real-time analytics and log viewer for route_studio.feed_server.",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
    )

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        return HTMLResponse(content=DASHBOARD_HTML)

    @app.get("/api/snapshot")
    async def api_snapshot(
        include_local_probes: bool = Query(default=False),
    ) -> JSONResponse:
        snap = await asyncio.to_thread(_fetch_snapshot, feed_url, loader, include_local_probes)
        return JSONResponse(content=snap)

    @app.get("/api/stream")
    async def api_stream(
        request: Request,
        include_local_probes: bool = Query(default=False),
    ) -> StreamingResponse:
        async def event_gen():
            while True:
                if await request.is_disconnected():
                    break
                snap = await asyncio.to_thread(
                    _fetch_snapshot, feed_url, loader, include_local_probes
                )
                yield f"data: {json.dumps(snap, separators=(',', ':'))}\n\n"
                await asyncio.sleep(1.0)

        return StreamingResponse(
            event_gen(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return app


def run_monitor_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8001,
    feed_url: str = DEFAULT_FEED_URL,
    token_file: Path | str | None = None,
) -> None:
    """Start the localhost-only feed analytics monitor via uvicorn."""
    import uvicorn

    app = create_monitor_app(feed_url=feed_url, token_file=token_file)
    print("=" * 72, flush=True)
    print("Route Studio Feed Monitor (Localhost Only)", flush=True)
    print(f"  Dashboard URL : http://{host}:{port}", flush=True)
    print(f"  Upstream feed : {feed_url}", flush=True)
    print("  Token         : loaded server-side (never exposed to browser)", flush=True)
    print("=" * 72, flush=True)
    uvicorn.run(app, host=host, port=port, log_level="warning")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m route_studio.feed_monitor",
        description="Localhost-only real-time analytics dashboard for Route Studio feed server.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Host interface (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=8001, help="Port to listen on (default: 8001).")
    parser.add_argument(
        "--feed-url",
        default=DEFAULT_FEED_URL,
        help="Upstream local feed server base URL (default: http://127.0.0.1:8000).",
    )
    parser.add_argument(
        "--token-file",
        default=None,
        help="Path to API token file (default: %%LOCALAPPDATA%%/route_studio_feed_token.txt).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    run_monitor_server(
        host=args.host,
        port=args.port,
        feed_url=args.feed_url,
        token_file=args.token_file,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
