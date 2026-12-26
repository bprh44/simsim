"""
Safe Foundry /flow transfer archive packager for D:\\Vibe\\simsim.

Creates `handoff/dist/simsim-handoff-<shortsha>.zip` with:
  - Single clear root folder (`simsim-handoff-<shortsha>/`) and POSIX relative paths
  - Allowlisted documentation, source code, isolated fixtures, and static screenshots
  - In-stream sanitization stripping hardcoded local CARTO keys from map_config.js
  - Sidecar `.zip.sha256` and `.metadata.json` written BESIDE the archive (never inside)
  - Post-build safety audit checking for secrets, unsafe paths, symlinks, nested archives, and oversized entries
"""

import hashlib
import json
import os
import posixpath
import re
import stat
import subprocess
import zipfile
from datetime import datetime, timezone
from typing import Dict, List, Set, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST_DIR = os.path.join(BASE_DIR, "handoff", "dist")

MAX_ENTRY_BYTES = 5 * 1024 * 1024  # 5 MB per entry safety ceiling

ROOT_FILES = [
    "FLOW_HANDOFF.yaml",
    "docs/AI_FDE_HANDOFF.md",
    "docs/DATA_CONCEPTS.md",
    "docs/DATA_DICTIONARY.md",
    "docs/VISUAL_SPEC.md",
    "TARGET_ENVIRONMENT.yaml",
    "docs/VALIDATION_EVIDENCE.md",
    "README.md",
    "GEMINI.md",
    "docs/EXTERNAL AGENTS.md",
    "docs/FOUNDRY PREP.md",
    "requirements.txt",
    ".env.example",
    ".gitignore",
    "duckdb_engine.py",
    "lakehouse_pipeline.py",
    "server.py",
    "simulator_engine.py",
    "vessel_specs.json",
    "app.html",
    "index.html",
    "viewer.html",
    "ports.html",
    "analytics.html",
    "scripts/validate_handoff_fixtures.py",
    "reference/commercial_ferry_routes.json",
    "reference/commercial_ferry_routes.csv",
    "spatA/index.html",
    "spatA/server.py",
    "spatA/README.md",
    "spatA/PRD_SDD.md",
    "spatA/requirements.txt",
]

RECURSIVE_DIRS = [
    "static",
    "spatA/static",
    "handoff/fixtures",
    "handoff/screenshots",
]

SANITIZE_TARGETS = {
    "static/js/map_config.js",
    "spatA/static/js/map_config.js",
}

FORBIDDEN_EXTS = {".zip", ".tar", ".gz", ".tgz", ".7z", ".rar", ".bz2", ".xz", ".duckdb", ".pyc"}
SECRET_PATTERNS = [
    re.compile(r"cb1_3fzc"),
    re.compile(r"BEGIN [A-Z ]*PRIVATE KEY"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"glpat-[A-Za-z0-9_-]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
]
TEXT_EXTS = {".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".md", ".yaml", ".yml", ".json", ".csv", ".txt", ".example"}


def run_git(args: List[str]) -> str:
    res = subprocess.run(["git", "-C", BASE_DIR, *args], capture_output=True, text=True, check=True)
    return res.stdout.strip()


def sanitize_map_config(content_bytes: bytes) -> bytes:
    text = content_bytes.decode("utf-8")
    replaced, count = re.subn(
        r"const DEFAULT_KEY\s*=\s*['\"][^'\"]*['\"]\s*;",
        "const DEFAULT_KEY = ''; /* scrubbed for Foundry transfer; inject via approved tile proxy */",
        text,
    )
    if count == 0:
        raise RuntimeError("Expected DEFAULT_KEY pattern not found during map_config.js sanitization")
    return replaced.encode("utf-8")


def collect_files() -> List[str]:
    selected: Set[str] = set()
    for rel in ROOT_FILES:
        abs_p = os.path.join(BASE_DIR, rel.replace("/", os.sep))
        if os.path.isfile(abs_p):
            selected.add(rel)

    for rel_dir in RECURSIVE_DIRS:
        abs_dir = os.path.join(BASE_DIR, rel_dir.replace("/", os.sep))
        if not os.path.isdir(abs_dir):
            continue
        for root, dirs, files in os.walk(abs_dir):
            dirs[:] = [d for d in sorted(dirs) if d != "__pycache__"]
            for fn in sorted(files):
                if fn.endswith(".pyc"):
                    continue
                full_p = os.path.join(root, fn)
                rel_p = os.path.relpath(full_p, BASE_DIR).replace(os.sep, "/")
                selected.add(rel_p)

    return sorted(selected)


def audit_zip(zip_path: str, root_folder: str) -> Tuple[int, int]:
    total_uncompressed = 0
    entry_count = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for zi in zf.infolist():
            name = zi.filename
            if name.endswith("/"):
                continue
            entry_count += 1
            if name.startswith("/") or "\\" in name or ".." in name.split("/"):
                raise AssertionError(f"Unsafe ZIP entry path: {name}")
            if not name.startswith(f"{root_folder}/"):
                raise AssertionError(f"Entry outside single root '{root_folder}/': {name}")

            mode = (zi.external_attr >> 16) & 0o170000
            if stat.S_ISLNK(mode):
                raise AssertionError(f"Symlink disallowed in ZIP: {name}")

            base = posixpath.basename(name)
            _, ext = posixpath.splitext(base.lower())
            if base == ".env" or ext in FORBIDDEN_EXTS:
                raise AssertionError(f"Forbidden file/extension in ZIP: {name}")

            if zi.file_size > MAX_ENTRY_BYTES:
                raise AssertionError(f"Oversized entry ({zi.file_size} bytes > {MAX_ENTRY_BYTES}): {name}")

            total_uncompressed += zi.file_size
            data = zf.read(zi)
            if ext in TEXT_EXTS or base.startswith(".env"):
                text = data.decode("utf-8", errors="replace")
                for pat in SECRET_PATTERNS:
                    if pat.search(text):
                        raise AssertionError(f"Secret pattern '{pat.pattern}' matched inside ZIP entry: {name}")

    return entry_count, total_uncompressed


def main() -> int:
    full_sha = run_git(["rev-parse", "HEAD"])
    short_sha = run_git(["rev-parse", "--short=7", "HEAD"])
    branch = run_git(["branch", "--show-current"]) or "DETACHED"
    dirty = bool(run_git(["status", "--porcelain"]))

    root_folder = f"simsim-handoff-{short_sha}"
    os.makedirs(DIST_DIR, exist_ok=True)
    zip_name = f"{root_folder}.zip"
    zip_path = os.path.join(DIST_DIR, zip_name)

    files = collect_files()
    sanitized_list: List[str] = []

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for rel in files:
            abs_p = os.path.join(BASE_DIR, rel.replace("/", os.sep))
            if os.path.islink(abs_p):
                continue
            with open(abs_p, "rb") as fp:
                payload = fp.read()
            if rel in SANITIZE_TARGETS:
                payload = sanitize_map_config(payload)
                sanitized_list.append(rel)

            arcname = f"{root_folder}/{rel}"
            zi = zipfile.ZipInfo(arcname)
            st = os.stat(abs_p)
            mt = datetime.fromtimestamp(st.st_mtime)
            zi.date_time = (mt.year, mt.month, mt.day, mt.hour, mt.minute, mt.second)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (0o644 & 0xFFFF) << 16
            zf.writestr(zi, payload)

    entry_count, total_uncompressed = audit_zip(zip_path, root_folder)

    h = hashlib.sha256()
    with open(zip_path, "rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    sha256_hex = h.hexdigest()

    sha_path = zip_path + ".sha256"
    with open(sha_path, "w", encoding="utf-8") as fp:
        fp.write(f"{sha256_hex}  {zip_name}\n")

    meta = {
        "schemaVersion": 1,
        "repository": "simsim",
        "revision": full_sha,
        "shortRevision": short_sha,
        "branch": branch,
        "dirtyWorkingTree": dirty,
        "packagedUtc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "archiveFile": zip_name,
        "rootFolder": root_folder,
        "sha256": sha256_hex,
        "fileCount": entry_count,
        "uncompressedBytes": total_uncompressed,
        "compressedBytes": os.path.getsize(zip_path),
        "sanitizedFiles": sanitized_list,
        "excludedPaths": [
            ".git/",
            "data/",
            "data/datalake.duckdb",
            "output/",
            "graphify-out/",
            "handoff/dist/",
            "ux-showcase/",
            "reference/wpi_nga_ports.csv",
            "reference/attributed_ports.geojson",
            "reference/archive/",
            "spatA/preview.mp4",
            "specs/001-simplified-telemetry-and-vessel-picker/ports_visualizer.html",
            "**/__pycache__/",
            "*.pyc",
        ],
    }
    meta_path = os.path.join(DIST_DIR, f"{root_folder}.metadata.json")
    with open(meta_path, "w", encoding="utf-8") as fp:
        json.dump(meta, fp, indent=2)

    print(
        f"[PASS] Packaged {zip_name} ({entry_count} files, "
        f"{meta['compressedBytes']:,} bytes compressed / {total_uncompressed:,} bytes raw, "
        f"sha256={sha256_hex[:12]}..., sanitized={len(sanitized_list)})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
