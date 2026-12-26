#!/usr/bin/env python3
"""Zero-dependency local HTTP server for vector_globe/viewer.html."""

from __future__ import annotations

import argparse
import functools
import mimetypes
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent


class VectorGlobeHandler(SimpleHTTPRequestHandler):
    """Serve local GeoJSON and TypeScript vector assets with clean MIME types."""

    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".geojson": "application/geo+json; charset=utf-8",
        ".ts": "text/plain; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".html": "text/html; charset=utf-8",
        ".md": "text/markdown; charset=utf-8",
    }

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        print(f"[vector-viewer] {self.address_string()} - {format % args}")


def main() -> int:
    mimetypes.add_type("application/geo+json", ".geojson")
    mimetypes.add_type("text/plain", ".ts")

    parser = argparse.ArgumentParser(description="Serve vector_globe offline layer comparator")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open the browser")
    args = parser.parse_args()

    handler = functools.partial(VectorGlobeHandler, directory=str(ROOT_DIR))
    server = ThreadingHTTPServer((args.host, args.port), handler)
    url = f"http://{args.host}:{args.port}/viewer.html"
    print(f"Serving {ROOT_DIR} at {url} (Ctrl+C to stop)")

    if not args.no_browser:
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down vector viewer server.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
