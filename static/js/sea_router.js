/**
 * Client-Side Global Maritime Sea-Lane Router & WPI Port Search.
 * Executes 100% offline in the browser against static window.WORLD_PORTS and window.MARNET_GRAPH.
 * Features edge projection, full-resolution marnet lane preservation, multi-port routing,
 * and water-safe snapping for detours and secondary tracks.
 */

(function (window) {
  "use strict";

  const EARTH_RADIUS_M = 6371000.0;
  const M_TO_NM = 1.0 / 1852.0;
  const INLAND_SNAP_THRESHOLD_KM = 45.0;

  const PASSAGE_LABELS = {
    suez: "Suez Canal",
    panama: "Panama Canal",
    malacca: "Malacca Strait",
    gibraltar: "Strait of Gibraltar",
    babalmandab: "Bab el-Mandeb",
    ormuz: "Strait of Hormuz",
    bosporus: "Bosphorus",
    dardanelles: "Dardanelles",
    south_africa: "Cape of Good Hope",
    sunda: "Sunda Strait",
    chili: "Magellan / Cape Horn",
    bering: "Bering Strait",
    northwest: "Northwest Passage"
  };

  const IGNORED_PASSAGES = new Set(["segment", "segment2", "pacific_ocean"]);

  const FEATURED_HUB_LOCODES = [
    "NL RTM", "SG KEP", "KR PUS", "CNSGH", "JP HKT", "US LAX",
    "DE HAM", "BE ANR", "JP TYO", "US HOU", "AE DXB", "PA BLB"
  ];
  const FEATURED_HUB_SET = new Set(FEATURED_HUB_LOCODES);

  let cachedAdj = null;     // Array<Array<{ to: number, w: number, p: string }>>
  let cachedEdges = null;   // Array<{ u: number, v: number, w: number, p: string }>
  let cachedNodeCoords = null; // Float64Array / Array [lon0, lat0, ...]
  let cachedNodeCount = 0;
  let cachedLandMask = null; // Uint8Array(w * h) decoded lazily from window.LAND_MASK
  let cachedMaskW = 0;
  let cachedMaskH = 0;

  function normalizeLon(lon) {
    let x = Number(lon);
    if (!Number.isFinite(x)) return 0;
    x = ((x + 180.0) % 360.0 + 360.0) % 360.0 - 180.0;
    if (x === -180 && Number(lon) > 0) return 180;
    return Math.round(x * 1e6) / 1e6;
  }

  function haversineDistanceM(lat1, lon1, lat2, lon2) {
    const phi1 = (lat1 * Math.PI) / 180.0;
    const phi2 = (lat2 * Math.PI) / 180.0;
    const dphi = ((lat2 - lat1) * Math.PI) / 180.0;
    const dlam = ((lon2 - lon1) * Math.PI) / 180.0;
    const a =
      Math.sin(dphi / 2.0) ** 2 +
      Math.cos(phi1) * Math.cos(phi2) * Math.sin(dlam / 2.0) ** 2;
    const c = 2.0 * Math.atan2(Math.sqrt(a), Math.sqrt(Math.max(0.0, 1.0 - a)));
    return EARTH_RADIUS_M * c;
  }

  function offsetLatLonNm(lat, lon, bearingDeg, distNm) {
    const angDist = (distNm * 1852.0) / EARTH_RADIUS_M;
    const brng = (bearingDeg * Math.PI) / 180.0;
    const lat1 = (lat * Math.PI) / 180.0;
    const lon1 = (lon * Math.PI) / 180.0;
    const lat2 = Math.asin(
      Math.sin(lat1) * Math.cos(angDist) +
      Math.cos(lat1) * Math.sin(angDist) * Math.cos(brng)
    );
    const lon2 = lon1 + Math.atan2(
      Math.sin(brng) * Math.sin(angDist) * Math.cos(lat1),
      Math.cos(angDist) - Math.sin(lat1) * Math.sin(lat2)
    );
    return [(lat2 * 180.0) / Math.PI, normalizeLon((lon2 * 180.0) / Math.PI)];
  }

  function unwrapWaypoints(latLonList) {
    if (!Array.isArray(latLonList) || latLonList.length === 0) return [];
    const out = [[Number(latLonList[0][0]), normalizeLon(latLonList[0][1])]];
    for (let i = 1; i < latLonList.length; i++) {
      const lat = Number(latLonList[i][0]);
      let lon = normalizeLon(latLonList[i][1]);
      const prevLon = out[i - 1][1];
      while (lon - prevLon > 180.0) lon -= 360.0;
      while (lon - prevLon < -180.0) lon += 360.0;
      out.push([lat, lon]);
    }
    return out;
  }

  function getPorts() {
    return Array.isArray(window.WORLD_PORTS) ? window.WORLD_PORTS : [];
  }

  function formatPortEntry(entry) {
    const [name, alt, locode, country, lat, lon, size, water] = entry;
    const codeTag = locode ? ` [${locode}]` : "";
    const countryTag = country ? `, ${country}` : "";
    return {
      name,
      alt: alt || "",
      locode: locode || "",
      country: country || "",
      lat: Number(lat),
      lon: Number(lon),
      size: size || "V",
      water: water || "",
      label: `${name}${countryTag}${codeTag}`
    };
  }

  function searchPorts(query, limit = 12) {
    const ports = getPorts();
    if (ports.length === 0) return [];
    const q = (query || "").trim().toLowerCase();

    if (!q) {
      const featured = [];
      const byLocode = new Map();
      ports.forEach((p) => {
        if (p[2]) byLocode.set(p[2], p);
      });
      FEATURED_HUB_LOCODES.forEach((code) => {
        const hit = byLocode.get(code);
        if (hit && featured.length < limit) featured.push(formatPortEntry(hit));
      });
      if (featured.length < limit) {
        for (let i = 0; i < ports.length && featured.length < limit; i++) {
          const formatted = formatPortEntry(ports[i]);
          if (!featured.some((f) => f.name === formatted.name && f.country === formatted.country)) {
            featured.push(formatted);
          }
        }
      }
      return featured;
    }

    const tokens = q.split(/\s+/).filter(Boolean);
    const sizeBonus = { L: 30, M: 15, S: 5, V: 0 };
    const scored = [];

    for (let i = 0; i < ports.length; i++) {
      const entry = ports[i];
      const nameL = (entry[0] || "").toLowerCase();
      const altL = (entry[1] || "").toLowerCase();
      const locL = (entry[2] || "").toLowerCase();
      const locCompact = locL.replace(/\s+/g, "");
      const countryL = (entry[3] || "").toLowerCase();
      const haystack = `${nameL} ${altL} ${locL} ${locCompact} ${countryL}`;

      let allMatch = true;
      for (let t = 0; t < tokens.length; t++) {
        if (!haystack.includes(tokens[t])) {
          allMatch = false;
          break;
        }
      }
      if (!allMatch) continue;

      let score = sizeBonus[entry[6]] || 0;
      const qCompact = q.replace(/\s+/g, "");
      if (nameL === q || locL === q || locCompact === qCompact) score += 200;
      else if (nameL.startsWith(q)) score += 130;
      else if (locCompact.startsWith(qCompact) && qCompact.length >= 2) score += 115;
      else if (altL.split(";").some((a) => a.trim() === q)) score += 110;
      else if (altL.includes(q)) score += 85;
      else if (nameL.includes(q)) score += 75;
      else if (countryL === q) score += 85;
      else if (countryL.startsWith(q)) score += 45;
      else score += 20;

      if (FEATURED_HUB_SET.has(entry[2])) score += 35;

      scored.push({ score, entry });
    }

    scored.sort((a, b) => {
      if (b.score !== a.score) return b.score - a.score;
      return a.entry[0].localeCompare(b.entry[0]);
    });

    return scored.slice(0, limit).map((item) => formatPortEntry(item.entry));
  }

  function ensureGraphBuilt() {
    if (cachedAdj && cachedEdges) return true;
    const raw = window.MARNET_GRAPH;
    if (!raw || !Array.isArray(raw.n) || !Array.isArray(raw.e)) return false;

    const passageNames = raw.p || [];
    const coords = raw.n;
    const edges = raw.e;
    const nCount = Math.floor(coords.length / 2);
    const adj = new Array(nCount);
    for (let i = 0; i < nCount; i++) adj[i] = [];
    const edgeList = [];

    for (let i = 0; i < edges.length; i += 4) {
      const u = edges[i];
      const v = edges[i + 1];
      const w = edges[i + 2];
      const pIdx = edges[i + 3];
      const pName = pIdx > 0 ? (passageNames[pIdx - 1] || "") : "";
      adj[u].push({ to: v, w, p: pName });
      adj[v].push({ to: u, w, p: pName });
      edgeList.push({ u, v, w, p: pName });
    }

    cachedAdj = adj;
    cachedEdges = edgeList;
    cachedNodeCoords = coords;
    cachedNodeCount = nCount;
    return true;
  }

  function ensureLandMask() {
    if (cachedLandMask && cachedMaskW > 0 && cachedMaskH > 0) return true;
    const raw = window.LAND_MASK;
    if (!raw || !Number.isFinite(raw.w) || !Number.isFinite(raw.h) || !Array.isArray(raw.rle)) {
      return false;
    }
    const w = raw.w | 0;
    const h = raw.h | 0;
    if (w <= 0 || h <= 0) return false;
    const buf = new Uint8Array(w * h);
    let idx = 0;
    let val = 0;
    const rle = raw.rle;
    for (let i = 0; i < rle.length; i++) {
      const count = rle[i] | 0;
      if (val === 1 && count > 0) {
        buf.fill(1, idx, Math.min(buf.length, idx + count));
      }
      idx += count;
      val ^= 1;
    }
    if (idx !== buf.length) return false;
    cachedLandMask = buf;
    cachedMaskW = w;
    cachedMaskH = h;
    return true;
  }

  function isLand(lat, lon) {
    if (!ensureLandMask()) return false;
    const resLon = 360.0 / cachedMaskW;
    const resLat = 180.0 / cachedMaskH;
    const wrappedLon = ((Number(lon) + 180.0) % 360.0 + 360.0) % 360.0;
    const col = Math.floor(wrappedLon / resLon) % cachedMaskW;
    let row = Math.floor((Number(lat) + 90.0) / resLat);
    if (row < 0) row = 0;
    else if (row >= cachedMaskH) row = cachedMaskH - 1;
    return cachedLandMask[row * cachedMaskW + col] === 1;
  }

  function segmentIsOpenWater(lat1, lon1, lat2, lon2, stepKm = 5, skipEndsKm = 0, skipEndKm = skipEndsKm) {
    if (!ensureLandMask()) return false;
    const aLat = Number(lat1);
    const bLat = Number(lat2);
    const aLon = normalizeLon(lon1);
    let bLon = normalizeLon(lon2);
    while (bLon - aLon > 180.0) bLon -= 360.0;
    while (bLon - aLon < -180.0) bLon += 360.0;

    const totalDistKm = haversineDistanceM(aLat, aLon, bLat, bLon) / 1000.0;
    if (!Number.isFinite(totalDistKm) || totalDistKm <= 0) {
      return !isLand(aLat, aLon);
    }

    const step = Math.max(0.5, Number(stepKm) || 5.0);
    const skipStart = Math.max(0.0, Number(skipEndsKm) || 0.0);
    const skipEnd = Math.max(0.0, Number(skipEndKm) || 0.0);
    const steps = Math.max(2, Math.ceil(totalDistKm / step));

    for (let i = 0; i <= steps; i++) {
      const t = i / steps;
      const dKm = t * totalDistKm;
      if (dKm < skipStart || dKm > totalDistKm - skipEnd) continue;
      const lat = aLat + t * (bLat - aLat);
      const lon = normalizeLon(aLon + t * (bLon - aLon));
      if (isLand(lat, lon)) return false;
    }
    return true;
  }

  function turnAngleDeg(a, b, c) {
    const cosLat = Math.max(0.15, Math.cos((b[0] * Math.PI) / 180.0));
    const dx1 = (b[1] - a[1]) * cosLat;
    const dy1 = b[0] - a[0];
    const dx2 = (c[1] - b[1]) * cosLat;
    const dy2 = c[0] - b[0];
    const m1 = Math.hypot(dx1, dy1);
    const m2 = Math.hypot(dx2, dy2);
    if (m1 === 0 || m2 === 0) return 0.0;
    const cos = Math.max(-1.0, Math.min(1.0, (dx1 * dx2 + dy1 * dy2) / (m1 * m2)));
    return (Math.acos(cos) * 180.0) / Math.PI;
  }

  // Pass 1: Harbor Stub Cleanup — drop perpendicular projection doglegs at port approaches
  function cleanHarborStubs(points, includeOriginExact, includeDestExact) {
    if (!ensureLandMask() || points.length < 3) return points;
    const pts = points.slice();
    if (pts.length >= 3 && includeOriginExact) {
      if (
        turnAngleDeg(pts[0], pts[1], pts[2]) >= 45.0 &&
        segmentIsOpenWater(pts[0][0], pts[0][1], pts[2][0], pts[2][1], 3.0, 15.0)
      ) {
        pts.splice(1, 1);
      }
    }
    if (pts.length >= 3 && includeDestExact) {
      const n = pts.length;
      if (
        turnAngleDeg(pts[n - 3], pts[n - 2], pts[n - 1]) >= 45.0 &&
        segmentIsOpenWater(pts[n - 3][0], pts[n - 3][1], pts[n - 1][0], pts[n - 1][1], 3.0, 15.0)
      ) {
        pts.splice(n - 2, 1);
      }
    }
    return pts;
  }

  // Pass 2: Water-Safe String-Pulling — greedy farthest-visible lookahead over dilated land mask
  function stringPullWaterSafe(points, includeOriginExact, includeDestExact, maxChordKm = 1500.0, stepKm = 5.0) {
    const n = points.length;
    if (!ensureLandMask() || n <= 2) return points;

    const originInBuffer = Boolean(includeOriginExact && isLand(points[0][0], points[0][1]));
    const destInBuffer = Boolean(includeDestExact && isLand(points[n - 1][0], points[n - 1][1]));

    const out = [points[0]];
    let i = 0;
    while (i < n - 1) {
      let bestJ = i + 1;
      for (let j = n - 1; j > i + 1; j--) {
        const chordKm = haversineDistanceM(points[i][0], points[i][1], points[j][0], points[j][1]) / 1000.0;
        if (chordKm > maxChordKm) continue;
        const skipStart = (i === 0 && originInBuffer) ? 15.0 : 0.0;
        const skipEnd = (j === n - 1 && destInBuffer) ? 15.0 : 0.0;
        if (chordKm <= skipStart + skipEnd) continue;
        if (segmentIsOpenWater(points[i][0], points[i][1], points[j][0], points[j][1], stepKm, skipStart, skipEnd)) {
          bestJ = j;
          break;
        }
      }
      out.push(points[bestJ]);
      i = bestJ;
    }
    return out;
  }

  function findNearestEdgeProjection(lat, lon, restrictedSet) {
    if (!ensureGraphBuilt()) return null;
    const qLat = Number(lat);
    const qLon = normalizeLon(lon);
    const cosLat = Math.max(0.15, Math.cos((qLat * Math.PI) / 180.0));

    let best = null;
    let bestDistM = Infinity;

    for (let i = 0; i < cachedEdges.length; i++) {
      const edge = cachedEdges[i];
      if (edge.p && restrictedSet && restrictedSet.has(edge.p)) continue;

      const uLon = normalizeLon(cachedNodeCoords[edge.u * 2]);
      const uLat = cachedNodeCoords[edge.u * 2 + 1];
      const vLon = normalizeLon(cachedNodeCoords[edge.v * 2]);
      const vLat = cachedNodeCoords[edge.v * 2 + 1];

      let projLat;
      let projLon;
      let t = 0.0;

      if (Math.abs(vLon - uLon) > 180.0 || Math.abs(qLon - uLon) > 90.0) {
        const dU = haversineDistanceM(qLat, qLon, uLat, uLon);
        const dV = haversineDistanceM(qLat, qLon, vLat, vLon);
        if (dU <= dV) {
          projLat = uLat;
          projLon = uLon;
          t = 0.0;
        } else {
          projLat = vLat;
          projLon = vLon;
          t = 1.0;
        }
      } else {
        const ax = uLon * cosLat;
        const ay = uLat;
        const bx = vLon * cosLat;
        const by = vLat;
        const px = qLon * cosLat;
        const py = qLat;
        const dx = bx - ax;
        const dy = by - ay;
        const denom = dx * dx + dy * dy;
        t = denom === 0 ? 0.0 : Math.max(0.0, Math.min(1.0, ((px - ax) * dx + (py - ay) * dy) / denom));
        projLat = uLat + t * (vLat - uLat);
        projLon = normalizeLon(uLon + t * (vLon - uLon));
      }

      const dM = haversineDistanceM(qLat, qLon, projLat, projLon);
      if (dM < bestDistM) {
        bestDistM = dM;
        best = {
          u: edge.u,
          v: edge.v,
          t,
          lat: projLat,
          lon: projLon,
          distKm: dM / 1000.0,
          passage: edge.p || "",
          distToU_km: haversineDistanceM(projLat, projLon, uLat, uLon) / 1000.0,
          distToV_km: haversineDistanceM(projLat, projLon, vLat, vLon) / 1000.0
        };
      }
    }

    return best;
  }

  class MinHeap {
    constructor() {
      this.heap = [];
    }
    push(node, dist) {
      this.heap.push([dist, node]);
      let i = this.heap.length - 1;
      while (i > 0) {
        const p = (i - 1) >> 1;
        if (this.heap[p][0] <= this.heap[i][0]) break;
        const tmp = this.heap[p];
        this.heap[p] = this.heap[i];
        this.heap[i] = tmp;
        i = p;
      }
    }
    pop() {
      if (this.heap.length === 0) return null;
      const top = this.heap[0];
      const last = this.heap.pop();
      if (this.heap.length > 0) {
        this.heap[0] = last;
        let i = 0;
        const len = this.heap.length;
        while (true) {
          let smallest = i;
          const l = 2 * i + 1;
          const r = 2 * i + 2;
          if (l < len && this.heap[l][0] < this.heap[smallest][0]) smallest = l;
          if (r < len && this.heap[r][0] < this.heap[smallest][0]) smallest = r;
          if (smallest === i) break;
          const tmp = this.heap[i];
          this.heap[i] = this.heap[smallest];
          this.heap[smallest] = tmp;
          i = smallest;
        }
      }
      return top;
    }
    get size() {
      return this.heap.length;
    }
  }

  function perpendicularDistDeg(p, a, b) {
    const x = p[1], y = p[0];
    const x1 = a[1], y1 = a[0];
    const x2 = b[1], y2 = b[0];
    const dx = x2 - x1;
    const dy = y2 - y1;
    const denom = Math.hypot(dx, dy);
    if (denom === 0) return Math.hypot(x - x1, y - y1);
    return Math.abs(dy * x - dx * y + x2 * y1 - y2 * x1) / denom;
  }

  // Strictly-collinear pruning only (~50m tolerance) — preserves 100% of coastal bends & straits
  function pruneCollinear(points, tolerance = 0.0005) {
    const len = points.length;
    if (len <= 2) return points;

    const keep = new Uint8Array(len);
    keep[0] = 1;
    keep[len - 1] = 1;

    const stack = [[0, len - 1]];
    while (stack.length > 0) {
      const [start, end] = stack.pop();
      let maxD = 0;
      let maxIdx = -1;
      for (let i = start + 1; i < end; i++) {
        const d = perpendicularDistDeg(points[i], points[start], points[end]);
        if (d > maxD) {
          maxD = d;
          maxIdx = i;
        }
      }
      if (maxD > tolerance && maxIdx > start && maxIdx < end) {
        keep[maxIdx] = 1;
        stack.push([start, maxIdx]);
        stack.push([maxIdx, end]);
      }
    }

    const out = [];
    for (let i = 0; i < len; i++) {
      if (keep[i]) out.push(points[i]);
    }
    return out;
  }

  function appendPointIfDistinct(arr, pt, minDistM = 250) {
    if (arr.length === 0) {
      arr.push(pt);
      return;
    }
    const last = arr[arr.length - 1];
    if (haversineDistanceM(last[0], last[1], pt[0], pt[1]) > minDistM) {
      arr.push(pt);
    }
  }

  function computeSeaRoute(originLatLon, destLatLon, options = {}) {
    if (!ensureGraphBuilt()) {
      return { ok: false, error: "Maritime sea-lane graph is not loaded." };
    }
    if (!Array.isArray(originLatLon) || !Array.isArray(destLatLon)) {
      return { ok: false, error: "Valid origin and destination coordinates are required." };
    }

    const oLat = Number(originLatLon[0]);
    const oLon = normalizeLon(originLatLon[1]);
    const dLat = Number(destLatLon[0]);
    const dLon = normalizeLon(destLatLon[1]);

    if (!Number.isFinite(oLat) || !Number.isFinite(oLon) || !Number.isFinite(dLat) || !Number.isFinite(dLon)) {
      return { ok: false, error: "Invalid port coordinates." };
    }

    const restrictions = Array.isArray(options.restrictions) ? options.restrictions : ["northwest"];
    const restrictedSet = new Set(restrictions.map((r) => String(r).trim()).filter(Boolean));

    const projO = findNearestEdgeProjection(oLat, oLon, restrictedSet);
    const projD = findNearestEdgeProjection(dLat, dLon, restrictedSet);
    if (!projO || !projD) {
      return { ok: false, error: "Could not snap ports onto the maritime network." };
    }

    const warnings = [];
    const includeOriginExact = projO.distKm <= INLAND_SNAP_THRESHOLD_KM;
    const includeDestExact = projD.distKm <= INLAND_SNAP_THRESHOLD_KM;
    if (!includeOriginExact) {
      warnings.push(`Origin is ${Math.round(projO.distKm)} km from navigable sea lanes; started at nearest offshore fairway.`);
    }
    if (!includeDestExact) {
      warnings.push(`Destination is ${Math.round(projD.distKm)} km from navigable sea lanes; ended at nearest offshore fairway.`);
    }

    const rawPoints = [];
    if (includeOriginExact) {
      rawPoints.push([oLat, oLon]);
    }
    appendPointIfDistinct(rawPoints, [projO.lat, projO.lon], 150);

    const traversedPassageSet = new Set();
    const recordPassage = (pTag) => {
      if (pTag && !IGNORED_PASSAGES.has(pTag)) {
        traversedPassageSet.add(PASSAGE_LABELS[pTag] || pTag);
      }
    };
    recordPassage(projO.passage);
    recordPassage(projD.passage);

    const sameUndirectedEdge =
      Math.min(projO.u, projO.v) === Math.min(projD.u, projD.v) &&
      Math.max(projO.u, projO.v) === Math.max(projD.u, projD.v);

    let rawNodeCount = 0;

    if (!sameUndirectedEdge) {
      const dist = new Float64Array(cachedNodeCount);
      const prev = new Int32Array(cachedNodeCount);
      const prevPassage = new Array(cachedNodeCount).fill("");
      dist.fill(Infinity);
      prev.fill(-1);

      const pq = new MinHeap();
      dist[projO.u] = projO.distToU_km;
      pq.push(projO.u, projO.distToU_km);
      if (projO.distToV_km < dist[projO.v]) {
        dist[projO.v] = projO.distToV_km;
        pq.push(projO.v, projO.distToV_km);
      }

      let settledTarget = -1;
      while (pq.size > 0) {
        const [curDist, u] = pq.pop();
        if (curDist > dist[u]) continue;
        // Stop only when Dijkstra distance exceeds best combined projection to target edge endpoints
        const bestCombined = Math.min(dist[projD.u] + projD.distToU_km, dist[projD.v] + projD.distToV_km);
        if (curDist > bestCombined) {
          settledTarget = dist[projD.u] + projD.distToU_km <= dist[projD.v] + projD.distToV_km ? projD.u : projD.v;
          break;
        }

        const neighbors = cachedAdj[u];
        for (let i = 0; i < neighbors.length; i++) {
          const edge = neighbors[i];
          if (edge.p && restrictedSet.has(edge.p)) continue;
          const alt = curDist + edge.w;
          if (alt < dist[edge.to]) {
            dist[edge.to] = alt;
            prev[edge.to] = u;
            prevPassage[edge.to] = edge.p || "";
            pq.push(edge.to, alt);
          }
        }
      }

      const endNode =
        settledTarget >= 0
          ? settledTarget
          : (dist[projD.u] + projD.distToU_km <= dist[projD.v] + projD.distToV_km ? projD.u : projD.v);

      if (!Number.isFinite(dist[endNode])) {
        return {
          ok: false,
          error: "No reachable sea path under current chokepoint avoidance rules."
        };
      }

      const nodePath = [];
      const edgePassages = [];
      let cur = endNode;
      while (cur !== -1) {
        nodePath.push(cur);
        edgePassages.push(prevPassage[cur] || "");
        cur = prev[cur];
      }
      nodePath.reverse();
      edgePassages.reverse();
      rawNodeCount = nodePath.length;

      for (let i = 0; i < nodePath.length; i++) {
        const nIdx = nodePath[i];
        const nLon = normalizeLon(cachedNodeCoords[nIdx * 2]);
        const nLat = cachedNodeCoords[nIdx * 2 + 1];
        recordPassage(edgePassages[i]);
        appendPointIfDistinct(rawPoints, [nLat, nLon], 250);
      }
    }

    appendPointIfDistinct(rawPoints, [projD.lat, projD.lon], 150);
    if (includeDestExact) {
      appendPointIfDistinct(rawPoints, [dLat, dLon], 150);
    }

    const unwrappedRaw = unwrapWaypoints(rawPoints);
    const harborCleaned = cleanHarborStubs(unwrappedRaw, includeOriginExact, includeDestExact);
    const smoothed = stringPullWaterSafe(harborCleaned, includeOriginExact, includeDestExact, 1500.0, 5.0);
    const pruned = options.keepAllCollinear ? smoothed : pruneCollinear(smoothed, 0.0005);

    let totalMeters = 0;
    for (let i = 1; i < pruned.length; i++) {
      totalMeters += haversineDistanceM(pruned[i - 1][0], pruned[i - 1][1], pruned[i][0], pruned[i][1]);
    }
    const distanceNm = Math.round(totalMeters * M_TO_NM * 10) / 10;

    const cleanedWaypoints = pruned.map((pt) => [
      Math.round(pt[0] * 10000) / 10000,
      Math.round(pt[1] * 10000) / 10000
    ]);

    return {
      ok: true,
      waypoints: cleanedWaypoints,
      distanceNm,
      passages: Array.from(traversedPassageSet),
      warnings,
      rawNodeCount,
      originSnapKm: Math.round(projO.distKm * 10) / 10,
      destSnapKm: Math.round(projD.distKm * 10) / 10
    };
  }

  function toLatLonPair(item) {
    if (Array.isArray(item)) return [Number(item[0]), Number(item[1])];
    if (item && item.lat != null && item.lon != null) return [Number(item.lat), Number(item.lon)];
    return null;
  }

  function computeMultiPortSeaRoute(portsArray, options = {}) {
    if (!Array.isArray(portsArray) || portsArray.length < 2) {
      return { ok: false, error: "At least 2 ports or waypoints are required." };
    }

    const combined = [];
    const portWaypointIndices = [0];
    const passageSet = new Set();
    const warningSet = new Set();

    for (let i = 0; i < portsArray.length - 1; i++) {
      const a = toLatLonPair(portsArray[i]);
      const b = toLatLonPair(portsArray[i + 1]);
      if (!a || !b) {
        return { ok: false, error: `Invalid coordinate at stop ${i + 1}.` };
      }

      const legRes = computeSeaRoute(a, b, options);
      if (!legRes.ok) {
        return { ok: false, error: `Leg ${i + 1} failed: ${legRes.error}` };
      }

      (legRes.passages || []).forEach((p) => passageSet.add(p));
      (legRes.warnings || []).forEach((w) => warningSet.add(w));

      legRes.waypoints.forEach((pt, idx) => {
        if (i > 0 && idx === 0 && combined.length > 0) {
          const prev = combined[combined.length - 1];
          if (haversineDistanceM(prev[0], normalizeLon(prev[1]), pt[0], normalizeLon(pt[1])) < 1000) {
            return;
          }
        }
        combined.push([pt[0], pt[1]]);
      });

      portWaypointIndices.push(Math.max(0, combined.length - 1));
    }

    const unwrapped = unwrapWaypoints(combined);
    let totalMeters = 0;
    for (let i = 1; i < unwrapped.length; i++) {
      totalMeters += haversineDistanceM(
        unwrapped[i - 1][0], unwrapped[i - 1][1],
        unwrapped[i][0], unwrapped[i][1]
      );
    }

    const cleanedWaypoints = unwrapped.map((pt) => [
      Math.round(pt[0] * 10000) / 10000,
      Math.round(pt[1] * 10000) / 10000
    ]);

    return {
      ok: true,
      waypoints: cleanedWaypoints,
      distanceNm: Math.round(totalMeters * M_TO_NM * 10) / 10,
      passages: Array.from(passageSet),
      warnings: Array.from(warningSet),
      portWaypointIndices
    };
  }

  function snapPointToWater(lat, lon, options = {}) {
    const restrictions = Array.isArray(options.restrictions) ? options.restrictions : ["northwest"];
    const restrictedSet = new Set(restrictions.map((r) => String(r).trim()).filter(Boolean));
    const proj = findNearestEdgeProjection(lat, lon, restrictedSet);
    if (!proj) return { lat: Number(lat), lon: normalizeLon(lon), distKm: 999 };
    return {
      lat: Math.round(proj.lat * 10000) / 10000,
      lon: Math.round(normalizeLon(proj.lon) * 10000) / 10000,
      distKm: Math.round(proj.distKm * 10) / 10
    };
  }

  function pickWaterSafeDetourPoint(anchorLat, anchorLon, bearingDeg, offsetNm, options = {}) {
    const restrictions = Array.isArray(options.restrictions) ? options.restrictions : ["northwest"];
    const restrictedSet = new Set(restrictions.map((r) => String(r).trim()).filter(Boolean));
    const aLat = Number(anchorLat);
    const aLon = normalizeLon(anchorLon);
    const dNm = Math.max(2, Number(offsetNm) || 12);
    const minSepM = Math.min(dNm * 0.35, 3.0) * 1852.0;

    const offsets = [90, -90, 60, -60, 120, -120, 45, -45];
    let bestCandidate = null;
    let bestScore = Infinity;

    for (let i = 0; i < offsets.length; i++) {
      const cand = offsetLatLonNm(aLat, aLon, (Number(bearingDeg) + offsets[i] + 360) % 360, dNm);
      const proj = findNearestEdgeProjection(cand[0], cand[1], restrictedSet);
      if (!proj) continue;

      const waterPt = proj.distKm <= 8.0 ? cand : [proj.lat, proj.lon];
      const sepM = haversineDistanceM(aLat, aLon, waterPt[0], waterPt[1]);
      const penalty = sepM < minSepM ? 1000 : 0;
      const score = proj.distKm + penalty;
      if (score < bestScore) {
        bestScore = score;
        bestCandidate = [Math.round(waterPt[0] * 10000) / 10000, Math.round(normalizeLon(waterPt[1]) * 10000) / 10000];
      }
    }

    if (bestCandidate) return bestCandidate;
    return snapPointToWater(aLat, aLon, options) ? [aLat, aLon] : [aLat, aLon];
  }

  function routeThroughWaypoints(rawWaypoints, options = {}) {
    return computeMultiPortSeaRoute(rawWaypoints, options);
  }

  window.SeaRouter = {
    getPorts,
    searchPorts,
    computeSeaRoute,
    computeMultiPortSeaRoute,
    routeThroughWaypoints,
    snapPointToWater,
    pickWaterSafeDetourPoint,
    unwrapWaypoints,
    normalizeLon,
    isLand,
    segmentIsOpenWater,
    PASSAGE_LABELS
  };
})(window);
