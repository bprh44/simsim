"""Build isolated pure-static Route Studio bundles with zero backend leakage.

Copies ONLY the 11 standalone static files plus ``.nojekyll`` (12 files total) into:
  - D:\\Vibe\\simsim\\dist\\route-studio\\
  - D:\\Vibe\\simsim\\dist\\route-studio.zip
  - D:\\Vibe\\simsim\\route_studio\\web\\
"""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DIST_DIR = ROOT_DIR / "dist" / "route-studio"
DIST_ZIP = ROOT_DIR / "dist" / "route-studio.zip"
PKG_WEB_DIR = ROOT_DIR / "route_studio" / "web"

STANDALONE_FILES: tuple[str, ...] = (
    "route.html",
    ".nojekyll",
    "static/css/style.css",
    "static/js/map_config.js",
    "static/js/corridors_data.js",
    "static/js/vessel_specs_data.js",
    "static/js/world_ports_data.js",
    "static/js/marnet_graph.js",
    "static/js/land_mask_data.js",
    "static/js/sea_router.js",
    "static/js/simulator_engine_client.js",
    "static/js/simulator.js",
)


def _clean_and_copy(target_dir: Path) -> int:
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    total_bytes = 0
    for rel in STANDALONE_FILES:
        src = ROOT_DIR / rel
        if not src.is_file():
            raise FileNotFoundError(f"Required standalone file missing: {src}")
        dst = target_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        total_bytes += dst.stat().st_size

    actual = sorted(
        p.relative_to(target_dir).as_posix() for p in target_dir.rglob("*") if p.is_file()
    )
    expected = sorted(STANDALONE_FILES)
    if actual != expected:
        raise RuntimeError(
            f"Bundle mismatch in {target_dir}: expected {expected}, got {actual}"
        )
    return total_bytes


def _write_zip(zip_path: Path) -> int:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    if zip_path.exists():
        zip_path.unlink()

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in STANDALONE_FILES:
            src = ROOT_DIR / rel
            if not src.is_file():
                raise FileNotFoundError(f"Required standalone file missing: {src}")
            zf.write(src, arcname=rel)

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = sorted(zf.namelist())
        expected = sorted(STANDALONE_FILES)
        if names != expected:
            raise RuntimeError(
                f"Zip mismatch in {zip_path}: expected {expected}, got {names}"
            )
    return zip_path.stat().st_size


def main() -> None:
    dist_bytes = _clean_and_copy(DIST_DIR)
    web_bytes = _clean_and_copy(PKG_WEB_DIR)
    zip_bytes = _write_zip(DIST_ZIP)
    print(f"dist/route-studio:  {len(STANDALONE_FILES)} files, {dist_bytes:,} bytes")
    print(f"route_studio/web:   {len(STANDALONE_FILES)} files, {web_bytes:,} bytes")
    print(f"dist/route-studio.zip: {zip_bytes:,} bytes ({zip_bytes / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
