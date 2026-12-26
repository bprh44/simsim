"""Local HTTP server for the bundled standalone Route Studio web UI."""

from __future__ import annotations

import functools
import threading
import webbrowser
from dataclasses import dataclass
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def resolve_web_dir() -> Path:
    """Locate the bundled ``route_studio/web`` directory (with repo-root fallback)."""
    pkg_dir = Path(__file__).resolve().parent
    bundled_web = pkg_dir / "web"
    if (bundled_web / "route.html").is_file() or (bundled_web / "index.html").is_file():
        return bundled_web

    repo_root = pkg_dir.parent
    if (
        ((repo_root / "route.html").is_file() or (repo_root / "index.html").is_file())
        and (repo_root / "static" / "js" / "simulator.js").is_file()
    ):
        return repo_root

    raise FileNotFoundError(
        "Could not locate Route Studio web assets (expected route_studio/web/route.html)."
    )


def _entry_filename(web_dir: Path) -> str:
    return "route.html" if (web_dir / "route.html").is_file() else "index.html"


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return


@dataclass
class StudioServer:
    """Handle for a running background Route Studio HTTP server."""

    server: ThreadingHTTPServer
    thread: threading.Thread
    web_dir: Path
    host: str
    port: int
    url: str

    def shutdown(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def close(self) -> None:
        self.shutdown()

    def __enter__(self) -> "StudioServer":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.shutdown()

    def __str__(self) -> str:
        return self.url


def open_studio(
    port: int = 0,
    open_browser: bool = True,
    *,
    host: str = "127.0.0.1",
) -> StudioServer:
    """Start Route Studio in a background thread (default ephemeral port) and optionally open a browser."""
    web_dir = resolve_web_dir()
    handler = functools.partial(_QuietHandler, directory=str(web_dir))
    server = ThreadingHTTPServer((host, int(port)), handler)
    actual_port = int(server.server_address[1])
    url = f"http://{host}:{actual_port}/{_entry_filename(web_dir)}"

    thread = threading.Thread(target=server.serve_forever, daemon=True, name="route-studio-http")
    thread.start()

    if open_browser:
        webbrowser.open(url)

    return StudioServer(
        server=server,
        thread=thread,
        web_dir=web_dir,
        host=host,
        port=actual_port,
        url=url,
    )


def serve_studio(
    port: int = 8765,
    open_browser: bool = False,
    *,
    host: str = "127.0.0.1",
) -> None:
    """Serve Route Studio in the foreground until interrupted."""
    web_dir = resolve_web_dir()
    handler = functools.partial(_QuietHandler, directory=str(web_dir))
    server = ThreadingHTTPServer((host, int(port)), handler)
    actual_port = int(server.server_address[1])
    url = f"http://{host}:{actual_port}/{_entry_filename(web_dir)}"
    print(f"Serving Route Studio from {web_dir} at {url}")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
