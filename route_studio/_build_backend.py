"""Zero-dependency stdlib PEP 517 / PEP 660 build backend for route_studio."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import zipfile
from pathlib import Path

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    tomllib = None  # type: ignore[assignment]

PKG_NAME = "route_studio"
DIST_NAME = "route_studio"
VERSION = "0.1.0"
REQUIRES_PYTHON = ">=3.10"


def _load_meta() -> tuple[str, str, str, dict[str, str]]:
    root = Path.cwd()
    pyproject = root / "pyproject.toml"
    name = DIST_NAME
    version = VERSION
    req_py = REQUIRES_PYTHON
    scripts = {"route-studio": "route_studio.cli:main"}
    if tomllib is not None and pyproject.is_file():
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        proj = data.get("project") or {}
        raw_name = str(proj.get("name") or DIST_NAME)
        name = raw_name.replace("-", "_")
        version = str(proj.get("version") or VERSION)
        req_py = str(proj.get("requires-python") or REQUIRES_PYTHON)
        if isinstance(proj.get("scripts"), dict):
            scripts = {str(k): str(v) for k, v in proj["scripts"].items()}
    return name, version, req_py, scripts


def _dist_info_dir_name() -> str:
    name, version, _, _ = _load_meta()
    return f"{name}-{version}.dist-info"


def _wheel_filename() -> str:
    name, version, _, _ = _load_meta()
    return f"{name}-{version}-py3-none-any.whl"


def _build_metadata_text() -> str:
    name, version, req_py, _ = _load_meta()
    proj_name = name.replace("_", "-")
    lines = [
        "Metadata-Version: 2.1",
        f"Name: {proj_name}",
        f"Version: {version}",
        "Summary: Pure-Python global maritime sea-lane router and synthetic AIS trajectory studio.",
        f"Requires-Python: {req_py}",
        "Provides-Extra: dataframe",
        'Requires-Dist: pandas>=1.5; extra == "dataframe"',
        'Requires-Dist: pyarrow>=10.0; extra == "dataframe"',
        "Provides-Extra: all",
        'Requires-Dist: pandas>=1.5; extra == "all"',
        'Requires-Dist: pyarrow>=10.0; extra == "all"',
        "",
    ]
    return "\n".join(lines)


def _build_wheel_text() -> str:
    return "\n".join(
        [
            "Wheel-Version: 1.0",
            "Generator: route_studio._build_backend (0.1.0)",
            "Root-Is-Purelib: true",
            "Tag: py3-none-any",
            "",
        ]
    )


def _build_entry_points_text() -> str:
    _, _, _, scripts = _load_meta()
    lines = ["[console_scripts]"]
    for cmd, target in scripts.items():
        lines.append(f"{cmd} = {target}")
    lines.append("")
    return "\n".join(lines)


def _write_dist_info(target_dir: Path) -> Path:
    dist_info = target_dir / _dist_info_dir_name()
    dist_info.mkdir(parents=True, exist_ok=True)
    (dist_info / "METADATA").write_text(_build_metadata_text(), encoding="utf-8")
    (dist_info / "WHEEL").write_text(_build_wheel_text(), encoding="utf-8")
    (dist_info / "entry_points.txt").write_text(_build_entry_points_text(), encoding="utf-8")
    return dist_info


def _record_line(arcname: str, data: bytes) -> tuple[str, str, int]:
    digest = hashlib.sha256(data).digest()
    b64 = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return arcname, f"sha256={b64}", len(data)


def _write_wheel_from_entries(wheel_path: Path, entries: list[tuple[str, bytes]]) -> None:
    dist_info_name = _dist_info_dir_name()
    meta_entries = [
        (f"{dist_info_name}/METADATA", _build_metadata_text().encode("utf-8")),
        (f"{dist_info_name}/WHEEL", _build_wheel_text().encode("utf-8")),
        (f"{dist_info_name}/entry_points.txt", _build_entry_points_text().encode("utf-8")),
    ]
    all_entries = entries + meta_entries

    records: list[tuple[str, str, str]] = []
    with zipfile.ZipFile(wheel_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, payload in all_entries:
            zf.writestr(arcname, payload)
            a, h, s = _record_line(arcname, payload)
            records.append((a, h, str(s)))
        record_arc = f"{dist_info_name}/RECORD"
        records.append((record_arc, "", ""))
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerows(records)
        zf.writestr(record_arc, buf.getvalue().encode("utf-8"))


def get_requires_for_build_wheel(config_settings=None) -> list[str]:
    return []


def get_requires_for_build_editable(config_settings=None) -> list[str]:
    return []


def get_requires_for_build_sdist(config_settings=None) -> list[str]:
    return []


def prepare_metadata_for_build_wheel(metadata_directory: str, config_settings=None) -> str:
    dist_info = _write_dist_info(Path(metadata_directory))
    return dist_info.name


def prepare_metadata_for_build_editable(metadata_directory: str, config_settings=None) -> str:
    dist_info = _write_dist_info(Path(metadata_directory))
    return dist_info.name


def build_editable(
    wheel_directory: str, config_settings=None, metadata_directory: str | None = None
) -> str:
    root = Path.cwd().resolve()
    whl_name = _wheel_filename()
    whl_path = Path(wheel_directory) / whl_name
    entries = [(f"{PKG_NAME}.pth", (str(root) + "\n").encode("utf-8"))]
    _write_wheel_from_entries(whl_path, entries)
    return whl_name


def build_wheel(
    wheel_directory: str, config_settings=None, metadata_directory: str | None = None
) -> str:
    root = Path.cwd().resolve()
    pkg_dir = root / PKG_NAME
    whl_name = _wheel_filename()
    whl_path = Path(wheel_directory) / whl_name

    entries: list[tuple[str, bytes]] = []
    for path in sorted(pkg_dir.rglob("*")):
        if not path.is_file():
            continue
        if "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}:
            continue
        rel = path.relative_to(root).as_posix()
        entries.append((rel, path.read_bytes()))

    _write_wheel_from_entries(whl_path, entries)
    return whl_name


def build_sdist(sdist_directory: str, config_settings=None) -> str:
    import tarfile

    name, version, _, _ = _load_meta()
    root = Path.cwd().resolve()
    tar_name = f"{name}-{version}.tar.gz"
    tar_path = Path(sdist_directory) / tar_name
    top = f"{name}-{version}"
    with tarfile.open(tar_path, "w:gz") as tf:
        for rel_file in ("pyproject.toml", "README.md"):
            fp = root / rel_file
            if fp.is_file():
                tf.add(fp, arcname=f"{top}/{rel_file}")
        for path in sorted((root / PKG_NAME).rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path.suffix not in {".pyc", ".pyo"}:
                rel = path.relative_to(root).as_posix()
                tf.add(path, arcname=f"{top}/{rel}")
    return tar_name
