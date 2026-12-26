"""Fetch East Asia small ports, harbors, marinas, ferry terminals, and anchorages
from the legal open-data OpenStreetMap / OpenSeaMap Overpass API (ODbL license).

Covers:
  - South Korea West/South/East coasts (including Incheon / Gyeongin 37.546N, 126.784E,
    Busan, Mokpo, Yeosu, Jeju, Ulleungdo)
  - Korea Strait / Tsushima (Hitakatsu, Izuhara)
  - Western/Southern Japan (Kyushu, Seto Inland Sea, Osaka, Tokyo Bay)

Output:
  D:\\Vibe\\simsim\\reference\\east_asia_osm_ports_anchorages.json
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

OUT_PATH = Path(r"D:\Vibe\simsim\reference\east_asia_osm_ports_anchorages.json")
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
HEADERS = {"User-Agent": "simsim-maritime-research/1.0 (open-data reference fetch)"}

# Split into 3 regional slices to stay well inside public Overpass timeouts
SLICES: List[Tuple[str, Tuple[float, float, float, float]]] = [
    ("kr_west_jeju", (32.8, 124.2, 38.4, 128.0)),   # Incheon/Gyeongin, Gunsan, Mokpo, Jeju
    ("kr_strait_kyushu", (31.0, 128.0, 36.6, 132.5)),  # Busan, Tsushima, Hakata, Shimonoseki, Kyushu
    ("jp_seto_tokyo", (32.8, 132.5, 36.5, 141.0)),  # Seto Inland Sea, Osaka, Nagoya, Tokyo Bay
]


def query_slice(name: str, bbox: Tuple[float, float, float, float]) -> List[Dict[str, Any]]:
    s, w, n, e = bbox
    q = f"""[out:json][timeout:45];
(
  nwr["seamark:type"~"^(anchorage|anchorage_area)$"]({s},{w},{n},{e});
  nwr["seamark:type"="harbour"]["name"]({s},{w},{n},{e});
  nwr["harbour"="yes"]["name"]({s},{w},{n},{e});
  nwr["amenity"="ferry_terminal"]["name"]({s},{w},{n},{e});
  nwr["leisure"="marina"]["name"]({s},{w},{n},{e});
);
out center tags 1800;"""
    req = urllib.request.Request(
        OVERPASS_URL,
        data=urllib.parse.urlencode({"data": q}).encode("utf-8"),
        headers=HEADERS,
    )
    with urllib.request.urlopen(req, timeout=55) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    els = payload.get("elements", [])
    print(f"  Slice {name} {bbox}: {len(els)} raw elements")
    return els


def classify(tags: Dict[str, str]) -> str:
    st = tags.get("seamark:type", "")
    if st in ("anchorage", "anchorage_area"):
        return "anchorage"
    if tags.get("amenity") == "ferry_terminal":
        return "ferry_terminal"
    if tags.get("leisure") == "marina":
        return "marina"
    if st == "harbour" or tags.get("harbour") == "yes":
        return "harbour"
    return "harbour"


def main() -> None:
    print("Fetching East Asia small ports & anchorages from OpenStreetMap / OpenSeaMap...")
    dedup: Dict[Tuple[float, float, str], Dict[str, Any]] = {}

    for idx, (sname, bbox) in enumerate(SLICES):
        if idx > 0:
            time.sleep(2.0)  # polite spacing
        try:
            els = query_slice(sname, bbox)
        except Exception as ex:
            print(f"  WARNING: slice {sname} failed ({type(ex).__name__}: {ex}); retrying once after 4s...")
            time.sleep(4.0)
            els = query_slice(sname, bbox)

        for el in els:
            tags = el.get("tags") or {}
            c = el.get("center") or el
            lat, lon = c.get("lat"), c.get("lon")
            if lat is None or lon is None:
                continue
            lat_f, lon_f = float(lat), float(lon)
            cat = classify(tags)
            en_name = (
                tags.get("name:en")
                or tags.get("seamark:name")
                or tags.get("name")
                or ("Anchorage Zone" if cat == "anchorage" else "")
            ).strip()
            if not en_name:
                continue
            local_name = (tags.get("name") or "").strip()
            if local_name == en_name:
                local_name = ""

            key = (round(lat_f, 3), round(lon_f, 3), cat)
            rec = {
                "name": en_name,
                "local_name": local_name,
                "cat": cat,
                "lat": round(lat_f, 4),
                "lon": round(lon_f, 4),
                "osm_type": el.get("type", ""),
                "osm_id": el.get("id", 0),
                "region": sname,
            }
            existing = dedup.get(key)
            if existing is None or (len(rec["name"]) > len(existing["name"]) and "Anchorage Zone" in existing["name"]):
                dedup[key] = rec

    sites = sorted(dedup.values(), key=lambda x: (x["cat"], x["name"]))
    counts = dict(Counter(s["cat"] for s in sites))
    # Verify coverage specifically near Incheon / Gyeongin (37.546N, 126.784E)
    incheon_cnt = sum(1 for s in sites if 37.2 <= s["lat"] <= 37.8 and 126.2 <= s["lon"] <= 127.0)

    out_obj = {
        "source": "OpenStreetMap / OpenSeaMap Overpass API",
        "license": "ODbL (© OpenStreetMap contributors)",
        "fetched_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "slices": {name: list(bb) for name, bb in SLICES},
        "total": len(sites),
        "counts": counts,
        "incheon_gyeongin_count": incheon_cnt,
        "sites": [
            [s["name"], s["cat"], s["lat"], s["lon"], s["local_name"]]
            for s in sites
        ],
    }
    OUT_PATH.write_text(json.dumps(out_obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({OUT_PATH.stat().st_size / 1024:.1f} KB)")
    print(f"Total deduped sites: {len(sites)} | counts={counts} | Incheon/Gyeongin box: {incheon_cnt}")


if __name__ == "__main__":
    main()
