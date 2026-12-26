# `reference/vector_layers/` — Raw GeoJSON Text PDFs for Foundry Upload

Pure-text **PDF 1.4** files containing **strictly RFC 7946 WGS-84 `[lon, lat]` GeoJSON `FeatureCollection` text** in `/Courier` monospace (no images, no headers, no footers, no page numbers). Lines wrap strictly at comma boundaries so extracted text concatenates cleanly straight back into `json.loads()` / `JSON.parse()`.

| File | PDF Size | Pages | Features | Vertices | Raw JSON Size | Source & License |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| `01_in_depth_jp_to_au_islands_geojson.pdf` | 585,457 B | 153 | 2,882 | 82,812 | 1,923,996 B | `eastAsiaGeography.ts` (LGPLv3, GSHHG Full `46°S–50°N, 95°E–158°E`) |
| `02_fast_global_with_islands_geojson.pdf` | 367,842 B | 98 | 2,716 | 52,265 | 1,221,278 B | `globalGeography.ts` (CC0, NE 1:10m + minor islands) |
| `03_bathymetry_200m_shelf_geojson.pdf` | 62,785 B | 15 | 351 | 8,212 | 186,600 B | `globalBathymetry.ts` (CC0, 200 m shelf) |
| `04_bathymetry_1000m_slope_geojson.pdf` | 43,482 B | 10 | 107 | 5,932 | 113,859 B | `globalBathymetry.ts` (CC0, 1,000 m slope) |
| `05_bathymetry_2000m_deep_geojson.pdf` | 60,304 B | 13 | 141 | 8,316 | 159,744 B | `globalBathymetry.ts` (CC0, 2,000 m deep) |

## Extract Back to GeoJSON in Foundry (Python)
```python
import json
from pypdf import PdfReader

reader = PdfReader("03_bathymetry_200m_shelf_geojson.pdf")
raw = "".join(page.extract_text() for page in reader.pages).replace("\n", "").replace("\r", "")
geojson = json.loads(raw)  # Valid WGS-84 [lon, lat] FeatureCollection
```

## Regenerate
```powershell
D:\Vibe\simsim\.venv\Scripts\python.exe vector_globe\export_vector_pdfs.py
```
