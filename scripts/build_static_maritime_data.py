"""Build static client-side maritime datasets for standalone Route Studio.

Reads:
  - D:\\Vibe\\simsim\\reference\\wpi_nga_ports.csv (NGA World Port Index, 3,804 ports)
  - searoute.setup_M() Marnet global sea-lane graph

Writes:
  - D:\\Vibe\\simsim\\static\\js\\world_ports_data.js        (window.WORLD_PORTS)
  - D:\\Vibe\\simsim\\static\\js\\marnet_graph.js            (window.MARNET_GRAPH)
  - D:\\Vibe\\simsim\\route_studio\\data\\world_ports.json   (compact JSON array)
  - D:\\Vibe\\simsim\\route_studio\\data\\marnet_graph.json  (compact JSON object)
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import searoute as sr

ROOT_DIR = Path(__file__).resolve().parent.parent
WPI_CSV_PATH = ROOT_DIR / "reference" / "wpi_nga_ports.csv"
OUT_PORTS_JS = ROOT_DIR / "static" / "js" / "world_ports_data.js"
OUT_MARNET_JS = ROOT_DIR / "static" / "js" / "marnet_graph.js"
OUT_DATA_DIR = ROOT_DIR / "route_studio" / "data"
OUT_PORTS_JSON = OUT_DATA_DIR / "world_ports.json"
OUT_MARNET_JSON = OUT_DATA_DIR / "marnet_graph.json"

# Everyday aliases keyed by UN/LOCODE or (Main Port Name, Country Code)
ALIASES_BY_LOCODE: dict[str, list[str]] = {
    "JP HKT": ["Fukuoka"],
    "SG KEP": ["Singapore"],
    "EG SUZ": ["Suez", "Suez Canal South"],
    "EG PSD": ["Port Said", "Suez Canal North"],
    "PA BLB": ["Panama Canal Pacific"],
    "PA CTB": ["Panama Canal Atlantic"],
    "KR PUS": ["Pusan"],
    "AE DXB": ["Dubai", "Jebel Ali"],
    "NL RTM": ["Europort"],
    "US LAX": ["LA", "San Pedro"],
    "US LGB": ["LA"],
    "US NYC": ["New York", "Newark"],
}

ALIASES_BY_NAME_COUNTRY: dict[tuple[str, str], list[str]] = {
    ("Port Said", "Egypt"): ["Port Said", "Suez Canal North"],
    ("Bur Said", "Egypt"): ["Port Said", "Suez Canal North"],
    ("Hakata", "Japan"): ["Fukuoka"],
    ("Keppel - (East Singapore)", "Singapore"): ["Singapore"],
    ("As Suways", "Egypt"): ["Suez", "Suez Canal South"],
    ("Balboa", "Panama"): ["Panama Canal Pacific"],
    ("Cristobal", "Panama"): ["Panama Canal Atlantic"],
    ("Busan", "South Korea"): ["Pusan"],
    ("Dubayy", "United Arab Emirates"): ["Dubai", "Jebel Ali"],
    ("Rotterdam", "Netherlands"): ["Europort"],
    ("Los Angeles", "United States"): ["LA", "San Pedro"],
    ("Long Beach", "United States"): ["LA"],
    ("New York City", "United States"): ["New York", "Newark"],
}

SIZE_PRIORITY = {"L": 0, "M": 1, "S": 2, "V": 3}


def merge_aliases(existing: str, extras: list[str]) -> str:
    """Merge semicolon-separated alternate names without duplicates."""
    seen: list[str] = []
    seen_lower: set[str] = set()
    for part in existing.split(";"):
        cleaned = part.strip()
        if cleaned and cleaned.lower() not in seen_lower:
            seen.append(cleaned)
            seen_lower.add(cleaned.lower())
    for alias in extras:
        cleaned = alias.strip()
        if cleaned and cleaned.lower() not in seen_lower:
            seen.append(cleaned)
            seen_lower.add(cleaned.lower())
    return "; ".join(seen)


def build_world_ports() -> tuple[int, int]:
    """Generate static/js/world_ports_data.js from NGA WPI CSV."""
    ports: list[list[object]] = []
    with WPI_CSV_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            name = (row.get("Main Port Name") or "").strip()
            lat_s = (row.get("Latitude") or "").strip()
            lon_s = (row.get("Longitude") or "").strip()
            if not name or not lat_s or not lon_s:
                continue
            try:
                lat = round(float(lat_s), 4)
                lon = round(float(lon_s), 4)
            except ValueError:
                continue

            alt_raw = (row.get("Alternate Port Name") or "").strip()
            locode = (row.get("UN/LOCODE") or "").strip()
            country = (row.get("Country Code") or "").strip()
            size_raw = (row.get("Harbor Size") or "").strip()
            size_code = size_raw[:1].upper() if size_raw else "V"
            if size_code not in SIZE_PRIORITY:
                size_code = "V"

            water_raw = (row.get("World Water Body") or "").strip()
            water_body = water_raw.split(";")[0].strip() if water_raw else ""

            extras: list[str] = []
            if locode in ALIASES_BY_LOCODE:
                extras.extend(ALIASES_BY_LOCODE[locode])
            if (name, country) in ALIASES_BY_NAME_COUNTRY:
                extras.extend(ALIASES_BY_NAME_COUNTRY[(name, country)])
            alt_names = merge_aliases(alt_raw, extras)

            ports.append([name, alt_names, locode, country, lat, lon, size_code, water_body])

    ports.sort(key=lambda item: (SIZE_PRIORITY.get(str(item[6]), 9), str(item[0]).lower()))

    payload = json.dumps(ports, separators=(",", ":"), ensure_ascii=False)
    js_content = (
        "// Auto-generated from reference/wpi_nga_ports.csv by scripts/build_static_maritime_data.py\n"
        "// Entry schema: [name, altNames, locode, country, lat, lon, sizeCode, waterBody]\n"
        f"window.WORLD_PORTS={payload};\n"
    )
    OUT_PORTS_JS.write_text(js_content, encoding="utf-8")
    OUT_DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUT_PORTS_JSON.write_text(payload, encoding="utf-8")
    return len(ports), OUT_PORTS_JS.stat().st_size


def build_marnet_graph() -> tuple[int, int, int]:
    """Generate static/js/marnet_graph.js from searoute Marnet."""
    M = sr.setup_M()
    node_list = list(M.nodes())
    node_idx = {node: idx for idx, node in enumerate(node_list)}

    passages_set: set[str] = set()
    for _, _, data in M.edges(data=True):
        passage = data.get("passage")
        if passage:
            passages_set.add(str(passage))
    passages_list = sorted(passages_set)
    passage_to_id = {name: i + 1 for i, name in enumerate(passages_list)}

    nodes_flat: list[float] = []
    for lon, lat in node_list:
        nodes_flat.append(round(float(lon), 3))
        nodes_flat.append(round(float(lat), 3))

    edges_flat: list[object] = []
    for u, v, data in M.edges(data=True):
        w = round(float(data.get("weight", 1.0)), 1)
        p_id = passage_to_id.get(str(data.get("passage") or ""), 0)
        edges_flat.extend([node_idx[u], node_idx[v], w, p_id])

    graph_obj = {
        "p": passages_list,
        "n": nodes_flat,
        "e": edges_flat,
    }
    payload = json.dumps(graph_obj, separators=(",", ":"), ensure_ascii=False)
    js_content = (
        "// Auto-generated from searoute.setup_M() by scripts/build_static_maritime_data.py\n"
        "// Schema: { p: [passageNames (1-indexed)], n: [lon0, lat0, ...], e: [u, v, weightKm, passageId, ...] }\n"
        f"window.MARNET_GRAPH={payload};\n"
    )
    OUT_MARNET_JS.write_text(js_content, encoding="utf-8")
    OUT_DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUT_MARNET_JSON.write_text(payload, encoding="utf-8")
    return M.number_of_nodes(), M.number_of_edges(), OUT_MARNET_JS.stat().st_size


def main() -> None:
    port_count, port_bytes = build_world_ports()
    node_count, edge_count, marnet_bytes = build_marnet_graph()
    port_json_bytes = OUT_PORTS_JSON.stat().st_size
    marnet_json_bytes = OUT_MARNET_JSON.stat().st_size
    print(f"world_ports_data.js: {port_count} ports, {port_bytes:,} bytes ({port_bytes / 1024:.1f} KB)")
    print(f"world_ports.json:    {port_count} ports, {port_json_bytes:,} bytes ({port_json_bytes / 1024:.1f} KB)")
    print(f"marnet_graph.js:     {node_count} nodes, {edge_count} edges, {marnet_bytes:,} bytes ({marnet_bytes / 1024:.1f} KB)")
    print(f"marnet_graph.json:   {node_count} nodes, {edge_count} edges, {marnet_json_bytes:,} bytes ({marnet_json_bytes / 1024:.1f} KB)")
    print(f"combined js:   {(port_bytes + marnet_bytes) / 1024:.1f} KB")
    print(f"combined json: {(port_json_bytes + marnet_json_bytes) / 1024:.1f} KB")


if __name__ == "__main__":
    main()
