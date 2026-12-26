/**
 * Client-Side Synthetic AIS Route Simulation & Export Engine.
 * Executes 100% standalone in the browser with zero Python backend required.
 * Synthesizes Class A AIS telemetry with canonical 11-column schema:
 * DateTime, LAT, LON, SOG, COG, Heading, Name, IMO, Type, Status, ping_id
 */

(function (window) {
  "use strict";

  const EARTH_RADIUS_M = 6371000.0;
  const NM_TO_M = 1852.0;
  const M_TO_NM = 1.0 / 1852.0;
  const SOFT_PING_BUDGET = 40000;
  const HARD_PING_CAP = 100000;

  // Deterministic Mulberry32 PRNG (falls back to Math.random when seed is empty)
  function hashSeedToUint32(seed) {
    if (typeof seed === "number" && Number.isFinite(seed)) {
      return Math.trunc(seed) >>> 0;
    }
    const str = String(seed).trim();
    if (/^-?\d+$/.test(str)) {
      return parseInt(str, 10) >>> 0;
    }
    let h = 2166136261 >>> 0;
    for (let i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  }

  function createRng(seed) {
    if (seed === undefined || seed === null || String(seed).trim() === "") {
      return Math.random;
    }
    let state = hashSeedToUint32(seed);
    return function mulberry32() {
      state = (state + 0x6D2B79F5) >>> 0;
      let t = Math.imul(state ^ (state >>> 15), 1 | state);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function utf8ToBytes(str) {
    if (typeof TextEncoder !== "undefined") {
      return new TextEncoder().encode(str);
    }
    const bytes = [];
    for (let i = 0; i < str.length; i++) {
      let c = str.charCodeAt(i);
      if (c < 0x80) {
        bytes.push(c);
      } else if (c < 0x800) {
        bytes.push(0xc0 | (c >> 6), 0x80 | (c & 0x3f));
      } else if (c >= 0xd800 && c <= 0xdbff && i + 1 < str.length) {
        const c2 = str.charCodeAt(++i);
        const cp = 0x10000 + (((c & 0x3ff) << 10) | (c2 & 0x3ff));
        bytes.push(
          0xf0 | (cp >> 18),
          0x80 | ((cp >> 12) & 0x3f),
          0x80 | ((cp >> 6) & 0x3f),
          0x80 | (cp & 0x3f)
        );
      } else {
        bytes.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 0x3f), 0x80 | (c & 0x3f));
      }
    }
    return new Uint8Array(bytes);
  }

  function sha1Bytes(inputBytes) {
    const ml = inputBytes.length * 8;
    const padLen = (56 - ((inputBytes.length + 1) % 64) + 64) % 64;
    const totalLen = inputBytes.length + 1 + padLen + 8;
    const buf = new Uint8Array(totalLen);
    buf.set(inputBytes, 0);
    buf[inputBytes.length] = 0x80;
    const view = new DataView(buf.buffer);
    view.setUint32(totalLen - 8, Math.floor(ml / 4294967296), false);
    view.setUint32(totalLen - 4, ml >>> 0, false);

    let h0 = 0x67452301;
    let h1 = 0xefcdab89;
    let h2 = 0x98badcfe;
    let h3 = 0x10325476;
    let h4 = 0xc3d2e1f0;
    const w = new Uint32Array(80);
    const rol = (n, s) => ((n << s) | (n >>> (32 - s))) >>> 0;

    for (let offset = 0; offset < totalLen; offset += 64) {
      for (let i = 0; i < 16; i++) {
        w[i] = view.getUint32(offset + i * 4, false);
      }
      for (let i = 16; i < 80; i++) {
        w[i] = rol(w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16], 1);
      }
      let a = h0, b = h1, c = h2, d = h3, e = h4;
      for (let i = 0; i < 80; i++) {
        let f, k;
        if (i < 20) { f = (b & c) | ((~b) & d); k = 0x5a827999; }
        else if (i < 40) { f = b ^ c ^ d; k = 0x6ed9eba1; }
        else if (i < 60) { f = (b & c) | (b & d) | (c & d); k = 0x8f1bbcdc; }
        else { f = b ^ c ^ d; k = 0xca62c1d6; }
        const temp = (rol(a, 5) + f + e + k + w[i]) >>> 0;
        e = d; d = c; c = rol(b, 30); b = a; a = temp;
      }
      h0 = (h0 + a) >>> 0;
      h1 = (h1 + b) >>> 0;
      h2 = (h2 + c) >>> 0;
      h3 = (h3 + d) >>> 0;
      h4 = (h4 + e) >>> 0;
    }

    const out = new Uint8Array(20);
    const outView = new DataView(out.buffer);
    outView.setUint32(0, h0, false);
    outView.setUint32(4, h1, false);
    outView.setUint32(8, h2, false);
    outView.setUint32(12, h3, false);
    outView.setUint32(16, h4, false);
    return out;
  }

  function roundFixed(x, decimals) {
    const scale = 10 ** decimals;
    const v = Math.floor(x * scale + 0.5) / scale;
    return Math.abs(v) < 1e-12 ? 0.0 : v;
  }

  function canonicalizePingForId(ping) {
    const p = ping || {};
    const rawImo = String(p.IMO ?? "").trim().toUpperCase();
    const imoS = rawImo || "<NULL>";

    const rawMmsi = p.MMSI != null ? String(p.MMSI).trim() : "";
    const mmsiS = rawMmsi || "<NULL>";

    const rawName = String(p.Name ?? "").trim().toUpperCase();
    const nameS = rawName || "<NULL>";

    const dtIso = new Date(p.DateTime || "2026-01-01T00:00:00Z").toISOString().replace(/\.\d{3}Z$/, "Z");

    const latV = roundFixed(Number(p.LAT || 0), 6);
    const lonV = roundFixed(normalizeLon(Number(p.LON || 0)), 6);
    const latS = (Math.abs(latV) < 1e-12 ? 0.0 : latV).toFixed(6);
    const lonS = (Math.abs(lonV) < 1e-12 ? 0.0 : lonV).toFixed(6);

    const sogV = roundFixed(Math.max(0.0, Number(p.SOG || 0)), 1);
    const sogS = (Math.abs(sogV) < 1e-12 ? 0.0 : sogV).toFixed(1);

    const cogRaw = p.COG != null ? Number(p.COG) : 0.0;
    let cogV = roundFixed(((cogRaw % 360.0) + 360.0) % 360.0, 1);
    if (cogV >= 360.0) cogV = 0.0;
    const cogS = (Math.abs(cogV) < 1e-12 ? 0.0 : cogV).toFixed(1);

    let hdgS = "<NULL>";
    if (p.Heading != null && String(p.Heading).trim() !== "") {
      const hdgV = Math.round(((Number(p.Heading) % 360.0) + 360.0) % 360.0) % 360;
      hdgS = String(hdgV);
    }

    const typeS = (p.Type != null && String(p.Type).trim() !== "") ? String(Math.round(Number(p.Type))) : "<NULL>";
    const statusS = (p.Status != null && String(p.Status).trim() !== "") ? String(Math.round(Number(p.Status))) : "<NULL>";

    let draftS = "<NULL>";
    if (p.Draft != null && String(p.Draft).trim() !== "") {
      const draftV = roundFixed(Number(p.Draft), 2);
      draftS = (Math.abs(draftV) < 1e-12 ? 0.0 : draftV).toFixed(2);
    }

    return [imoS, mmsiS, nameS, dtIso, latS, lonS, sogS, cogS, hdgS, typeS, statusS, draftS].join("|");
  }

  function computePingId(ping) {
    const digest = sha1Bytes(utf8ToBytes(canonicalizePingForId(ping)));
    return Array.from(digest, (b) => b.toString(16).padStart(2, "0")).join("");
  }

  // Commercial Maritime Naming Pools
  const NAME_PREFIXES = [
    "PACIFIC", "OCEAN", "ORIENTAL", "EASTERN", "NORTHERN", "SOUTHERN",
    "GOLDEN", "SILVER", "BLUE", "GLOBAL", "MARITIME", "STAR", "SUNRISE",
    "ASIAN", "KOREA", "JAPAN", "CHINA", "EVER", "COASTAL", "ISLAND"
  ];

  const NAME_SUFFIXES = [
    "PIONEER", "VOYAGER", "EXPLORER", "LEADER", "NAVIGATOR", "HARMONY",
    "GLORY", "ENTERPRISE", "FORTUNE", "EXPRESS", "PRIDE", "PEARL",
    "BREEZE", "HORIZON", "PATHFINDER", "TRADER", "FERRY", "QUEEN"
  ];

  // Longitude & Antimeridian Helpers
  function normalizeLon(lon) {
    let x = Number(lon);
    if (!Number.isFinite(x)) return 0;
    x = ((x + 180.0) % 360.0 + 360.0) % 360.0 - 180.0;
    if (x === -180 && Number(lon) > 0) return 180;
    return x;
  }

  function unwrapTrackForMap(latLonList) {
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

  // Geodesy calculations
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

  function initialBearingDeg(lat1, lon1, lat2, lon2) {
    const phi1 = (lat1 * Math.PI) / 180.0;
    const phi2 = (lat2 * Math.PI) / 180.0;
    const dlam = ((lon2 - lon1) * Math.PI) / 180.0;

    const y = Math.sin(dlam) * Math.cos(phi2);
    const x =
      Math.cos(phi1) * Math.sin(phi2) -
      Math.sin(phi1) * Math.cos(phi2) * Math.cos(dlam);
    const bearing = (Math.atan2(y, x) * 180.0) / Math.PI;
    return (bearing + 360.0) % 360.0;
  }

  // Authentic IMO Number Generator & Checksum Validator
  function generateRandomImo(rng = Math.random) {
    const rand = typeof rng === "function" ? rng : Math.random;
    const d = [9];
    for (let i = 0; i < 5; i++) {
      d.push(Math.floor(rand() * 10));
    }
    const checksum = d.reduce((sum, val, idx) => sum + val * (7 - idx), 0) % 10;
    d.push(checksum);
    return `IMO${d.join("")}`;
  }

  function validateImo(imoStr) {
    const raw = (imoStr || "").trim().toUpperCase();
    if (!raw) return { valid: false, reason: "IMO required (e.g. IMO9382104)" };
    const m = raw.match(/^IMO(\d{7})$/);
    if (!m) {
      return { valid: false, reason: "Format must be IMO + 7 digits" };
    }
    const digits = m[1].split("").map(Number);
    let weighted = 0;
    for (let i = 0; i < 6; i++) {
      weighted += digits[i] * (7 - i);
    }
    const expected = weighted % 10;
    if (expected !== digits[6]) {
      return { valid: false, reason: `Check digit mismatch (expected ${expected})` };
    }
    return { valid: true, reason: "Valid IMO checksum" };
  }

  function generateRandomName(rng = Math.random) {
    const rand = typeof rng === "function" ? rng : Math.random;
    const p = NAME_PREFIXES[Math.floor(rand() * NAME_PREFIXES.length)];
    const s = NAME_SUFFIXES[Math.floor(rand() * NAME_SUFFIXES.length)];
    const num = rand() < 0.25 ? ` ${Math.floor(rand() * 99) + 1}` : "";
    return `${p} ${s}${num}`;
  }

  // ECDIS Bounded Wheel-Over-Point (WOP) Quadratic Bezier Fillets (Zero Coastal Overshoot)
  function buildEcdisNavPath(points, filletSteps = 8) {
    const unwrapped = unwrapTrackForMap(points);
    if (unwrapped.length <= 2) return unwrapped;

    const out = [unwrapped[0]];
    const n = unwrapped.length;

    for (let i = 1; i < n - 1; i++) {
      const pPrev = unwrapped[i - 1];
      const pCur = unwrapped[i];
      const pNext = unwrapped[i + 1];

      const lenPrev = haversineDistanceM(pPrev[0], normalizeLon(pPrev[1]), pCur[0], normalizeLon(pCur[1]));
      const lenNext = haversineDistanceM(pCur[0], normalizeLon(pCur[1]), pNext[0], normalizeLon(pNext[1]));
      const bPrev = initialBearingDeg(pPrev[0], normalizeLon(pPrev[1]), pCur[0], normalizeLon(pCur[1]));
      const bNext = initialBearingDeg(pCur[0], normalizeLon(pCur[1]), pNext[0], normalizeLon(pNext[1]));
      const turnDeg = Math.abs(((bNext - bPrev + 540.0) % 360.0) - 180.0);

      if (turnDeg < 2.0 || lenPrev < 200.0 || lenNext < 200.0) {
        out.push(pCur);
        continue;
      }

      const d = Math.min(0.28 * lenPrev, 0.28 * lenNext, 3500.0);
      const fracA = d / lenPrev;
      const fracB = d / lenNext;

      const ptA = [
        pCur[0] + fracA * (pPrev[0] - pCur[0]),
        pCur[1] + fracA * (pPrev[1] - pCur[1])
      ];
      const ptB = [
        pCur[0] + fracB * (pNext[0] - pCur[0]),
        pCur[1] + fracB * (pNext[1] - pCur[1])
      ];

      out.push(ptA);
      for (let s = 1; s <= filletSteps; s++) {
        const t = s / filletSteps;
        const omt = 1.0 - t;
        const w0 = omt * omt;
        const w1 = 2.0 * omt * t;
        const w2 = t * t;
        const lat = w0 * ptA[0] + w1 * pCur[0] + w2 * ptB[0];
        const lon = w0 * ptA[1] + w1 * pCur[1] + w2 * ptB[1];
        out.push([Math.max(-89.9, Math.min(89.9, lat)), lon]);
      }
    }

    out.push(unwrapped[n - 1]);
    return out;
  }

  function offsetLatLonNm(lat, lon, bearingDeg, distNm) {
    const angDist = (distNm * NM_TO_M) / EARTH_RADIUS_M;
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

  function estimateTotalDistanceM(wpts) {
    const unwrapped = unwrapTrackForMap(wpts);
    let total = 0;
    for (let i = 1; i < unwrapped.length; i++) {
      total += haversineDistanceM(unwrapped[i - 1][0], unwrapped[i - 1][1], unwrapped[i][0], unwrapped[i][1]);
    }
    return total;
  }

  function buildSingleTrackPings(wpts, profile, startDt, cruiseSpeedKts, opts = {}) {
    const rng = typeof opts.rng === "function" ? opts.rng : Math.random;
    const allowDropouts = Boolean(opts.allowDropouts);
    const minPingS = Math.max(5, Number(opts.minPingS) || 20);
    const maxPingS = Math.max(minPingS, Number(opts.maxPingS) || 45);
    const allowOpenSeaBoost = opts.allowOpenSeaBoost !== false;
    const maxDropoutGapS = Math.max(maxPingS + 30, Number(opts.maxDropoutGapS) || 600);
    const anomalyTag = opts.anomalyTag || null;
    const markFirstAnomaly = Boolean(opts.markFirstAnomaly);

    const vesselName = profile.Name || "PACIFIC GLORY 12";
    const vesselImo = profile.IMO || generateRandomImo(rng);
    const vesselType = profile.Type || 70;
    const defaultStatus = profile.Status !== undefined ? profile.Status : 0;

    const smoothedPath = buildEcdisNavPath(wpts, 8);
    const cumDist = [0];
    let totalDistM = 0;
    for (let i = 1; i < smoothedPath.length; i++) {
      totalDistM += haversineDistanceM(
        smoothedPath[i - 1][0], smoothedPath[i - 1][1],
        smoothedPath[i][0], smoothedPath[i][1]
      );
      cumDist.push(totalDistM);
    }

    const totalNm = totalDistM * M_TO_NM;
    const harborEaseDistM = Math.min(6000.0, totalDistM * 0.15);
    const harborSpeedKts = Math.min(6.0, cruiseSpeedKts);
    let currentDistM = 0;
    let lastBearing = null;
    let currentDt = new Date(startDt.getTime());
    const pings = [];
    const spanPingRange = Math.max(0, maxPingS - minPingS);

    while (currentDistM <= totalDistM && pings.length < HARD_PING_CAP) {
      const progress = totalDistM > 0 ? currentDistM / totalDistM : 0;
      let baseTargetKts = cruiseSpeedKts;

      if (allowOpenSeaBoost && totalNm > 20.0 && progress > 0.2 && progress < 0.8) {
        const seaFactor = Math.sin(((progress - 0.2) / 0.6) * Math.PI);
        baseTargetKts = Math.min(cruiseSpeedKts * 1.5, cruiseSpeedKts * (1.0 + 0.35 * seaFactor));
      }

      let targetSpeedKts = baseTargetKts;
      if (currentDistM < harborEaseDistM) {
        targetSpeedKts = harborSpeedKts + (currentDistM / Math.max(1, harborEaseDistM)) * (baseTargetKts - harborSpeedKts);
      } else if (totalDistM - currentDistM < harborEaseDistM) {
        targetSpeedKts = harborSpeedKts + ((totalDistM - currentDistM) / Math.max(1, harborEaseDistM)) * (baseTargetKts - harborSpeedKts);
      }

      let segIdx = 0;
      while (segIdx < cumDist.length - 1 && cumDist[segIdx + 1] < currentDistM) segIdx++;
      const segDist = Math.max(1.0, cumDist[segIdx + 1] - cumDist[segIdx]);
      const frac = Math.min(1.0, Math.max(0.0, (currentDistM - cumDist[segIdx]) / segDist));
      const p0 = smoothedPath[segIdx];
      const p1 = smoothedPath[Math.min(smoothedPath.length - 1, segIdx + 1)];
      const lat = p0[0] + frac * (p1[0] - p0[0]);
      const lon = normalizeLon(p0[1] + frac * (p1[1] - p0[1]));
      const bearing = initialBearingDeg(p0[0], normalizeLon(p0[1]), p1[0], normalizeLon(p1[1]));

      let rot = 0.0;
      if (lastBearing !== null) {
        rot = (((bearing - lastBearing + 540.0) % 360.0) - 180.0) * 2.0;
      }
      lastBearing = bearing;

      const headingOffset = Math.max(-12.0, Math.min(12.0, rot * 0.12));
      const finalSog = Math.max(0.0, roundFixed(targetSpeedKts + (rng() - 0.5) * 0.3, 1));
      let finalCog = roundFixed(((bearing + (rng() - 0.5) * 0.6 + 360.0) % 360.0), 1);
      if (finalCog >= 360.0) finalCog = 0.0;
      const finalHdg = Math.round((bearing + headingOffset + (rng() - 0.5) * 0.8 + 360.0) % 360.0) % 360;

      let pingIntervalS = minPingS + Math.floor(rng() * (spanPingRange + 1));
      if (allowDropouts && rng() < 0.03) {
        const dropMin = Math.max(minPingS, 120);
        const dropMax = Math.max(dropMin, maxDropoutGapS);
        pingIntervalS = dropMin + Math.floor(rng() * (dropMax - dropMin + 1));
      }

      const pingObj = {
        DateTime: currentDt.toISOString().replace(".000", ""),
        LAT: parseFloat(lat.toFixed(6)),
        LON: parseFloat(lon.toFixed(6)),
        SOG: finalSog,
        COG: finalCog,
        Heading: finalHdg,
        Name: vesselName,
        IMO: vesselImo,
        Type: vesselType,
        Status: defaultStatus
      };

      if (anomalyTag || (markFirstAnomaly && pings.length === 0)) {
        pingObj.IsAnomaly = true;
        pingObj.AnomalyType = anomalyTag || "DEPARTURE_DELAY";
      }

      pings.push(pingObj);

      const speedMps = (Math.max(1.0, targetSpeedKts) * NM_TO_M) / 3600.0;
      currentDistM += Math.max(10.0, speedMps * pingIntervalS);
      currentDt = new Date(currentDt.getTime() + pingIntervalS * 1000);
    }

    return pings;
  }

  function sanitizeFilename(customName, vesselName, vesselImo) {
    const cleaned = (customName || "").trim().replace(/[^a-zA-Z0-9._-]/g, "_");
    if (cleaned) {
      return cleaned.toLowerCase().endsWith(".csv") ? cleaned : `${cleaned}.csv`;
    }
    const cleanSafeName = (vesselName || "VESSEL").replace(/[^a-zA-Z0-9]/g, "");
    const nowIso = new Date().toISOString();
    const dateStamp = nowIso.slice(0, 10).replace(/-/g, "");
    const timeStamp = nowIso.slice(11, 19).replace(/:/g, "");
    return `ais_${cleanSafeName}_${vesselImo}_${dateStamp}_${timeStamp}.csv`;
  }

  // Client Simulation Engine Core
  function simulateTrajectoryClient(options) {
    const hasSeed = options.seed !== undefined && options.seed !== null && String(options.seed).trim() !== "";
    const rng = typeof options.rng === "function" ? options.rng : createRng(options.seed);
    const waypoints = options.waypoints;
    const profile = options.vessel_profile || {};
    const cruiseSpeedKts = Math.max(1.5, Number(options.desired_speed_knots || profile.TypicalCruiseSpeed || 16.5));
    const numLegs = Math.max(1, parseInt(options.num_legs, 10) || 1);
    const dwellHours = Math.max(0, Number(options.port_dwell_hours ?? 5.0));
    const startDt = options.reference_time
      ? new Date(options.reference_time)
      : (hasSeed ? new Date("2026-01-01T00:00:00Z") : new Date());
    const allowDropouts = (options.dropout_probability || 0) > 0;
    const allowOpenSeaBoost = options.allow_open_sea_boost !== false;
    const deceptive = options.deceptive_config || {};
    const anomalyCfg = options.anomaly_config || null;

    let minPingS = Math.max(5, Number(options.min_ping_gap_s) || 20);
    let maxPingS = Math.max(minPingS, Number(options.max_ping_gap_s) || 45);
    const maxDropoutGapS = Number(options.max_dropout_gap_s) || 600;

    // Performance guardrail for long multi-week / global voyages
    const singleLegM = estimateTotalDistanceM(waypoints);
    const approxTransitSeconds = ((singleLegM * numLegs) / Math.max(1, (cruiseSpeedKts * NM_TO_M) / 3600.0));
    const avgGapS = (minPingS + maxPingS) / 2.0;
    const estimatedPings = approxTransitSeconds / Math.max(5, avgGapS);
    let autoThinnedInterval = false;
    if (estimatedPings > SOFT_PING_BUDGET) {
      const scale = estimatedPings / SOFT_PING_BUDGET;
      minPingS = Math.ceil(minPingS * scale);
      maxPingS = Math.ceil(maxPingS * scale);
      autoThinnedInterval = true;
    }

    const vesselName = profile.Name || profile.name || "PACIFIC GLORY 12";
    const vesselImo = profile.IMO || profile.imo || generateRandomImo(rng);
    const vesselType = profile.Type !== undefined ? profile.Type : (profile.type !== undefined ? profile.type : 70);
    const defaultStatus = profile.Status !== undefined ? profile.Status : (profile.status !== undefined ? profile.status : 0);
    const normProfile = { ...profile, Name: vesselName, IMO: vesselImo, Type: vesselType, Status: defaultStatus };

    let allPings = [];
    const overlays = {
      actual_track: [],
      spoof_track: [],
      vessel_b_track: [],
      dark_segments: [],
      detour_point: null,
      behaviors_applied: []
    };

    const baseOpts = {
      rng,
      allowDropouts,
      minPingS,
      maxPingS,
      maxDropoutGapS,
      allowOpenSeaBoost
    };

    if (deceptive.off_corridor_detour && deceptive.off_corridor_detour.enabled) {
      const offsetNm = Math.max(2, parseFloat(deceptive.off_corridor_detour.offset_nm) || 12);
      const idleMin = Math.max(30, parseFloat(deceptive.off_corridor_detour.idle_minutes) || 40);
      const sm = buildEcdisNavPath(waypoints, 6);
      const sIdx = Math.floor(sm.length * (0.3 + rng() * 0.4));
      const anchor = sm[sIdx];
      const nxt = sm[Math.min(sm.length - 1, sIdx + 1)];
      const brng = initialBearingDeg(anchor[0], normalizeLon(anchor[1]), nxt[0], normalizeLon(nxt[1]));
      const side = (rng() < 0.5 ? -90 : 90) + (rng() - 0.5) * 30;
      const detourPt = (window.SeaRouter && typeof window.SeaRouter.pickWaterSafeDetourPoint === "function")
        ? window.SeaRouter.pickWaterSafeDetourPoint(anchor[0], normalizeLon(anchor[1]), brng, offsetNm)
        : offsetLatLonNm(anchor[0], normalizeLon(anchor[1]), (brng + side + 360) % 360, offsetNm);
      const wpSplit = Math.max(1, Math.min(waypoints.length - 1, Math.round((sIdx / Math.max(1, sm.length - 1)) * (waypoints.length - 1))));

      const p1 = buildSingleTrackPings([...waypoints.slice(0, wpSplit), detourPt], normProfile, startDt, cruiseSpeedKts, baseOpts);
      let idleCur = new Date(new Date(p1[p1.length - 1].DateTime).getTime() + 30000);
      const idleEndMs = idleCur.getTime() + idleMin * 60000;
      const idlePings = [];
      while (idleCur.getTime() <= idleEndMs) {
        idlePings.push({
          DateTime: idleCur.toISOString().replace(".000", ""),
          LAT: parseFloat((detourPt[0] + (rng() - 0.5) * 0.00008).toFixed(6)),
          LON: parseFloat(normalizeLon(detourPt[1] + (rng() - 0.5) * 0.00008).toFixed(6)),
          SOG: 0.2,
          COG: 180.0,
          Heading: 180,
          Name: vesselName,
          IMO: vesselImo,
          Type: vesselType,
          Status: 0,
          IsAnomaly: true,
          AnomalyType: "OFFSHORE_LOITERING"
        });
        idleCur = new Date(idleCur.getTime() + 150000);
      }
      const p2 = buildSingleTrackPings([detourPt, ...waypoints.slice(wpSplit)], normProfile, idleCur, cruiseSpeedKts, baseOpts);
      allPings = [...p1, ...idlePings, ...p2];
      overlays.detour_point = detourPt;
      overlays.behaviors_applied.push("OFFSHORE_DETOUR_IDLE");
    } else {
      let currentDt = new Date(startDt.getTime());
      for (let leg = 1; leg <= numLegs; leg++) {
        let legWpts = leg % 2 === 1 ? [...waypoints] : [...waypoints].reverse();
        let legSpeed = cruiseSpeedKts;
        let legOpts = { ...baseOpts };

        if (anomalyCfg && anomalyCfg.enabled && parseInt(anomalyCfg.target_leg, 10) === leg) {
          const aType = anomalyCfg.anomaly_type || "delay";
          if (aType === "delay") {
            const delayHrs = Math.max(0.1, Number(anomalyCfg.delay_hours) || 3.0);
            currentDt = new Date(currentDt.getTime() + delayHrs * 3600000);
            legOpts.markFirstAnomaly = true;
            legOpts.anomalyTag = null;
            overlays.behaviors_applied.push("DEPARTURE_DELAY");
          } else if (aType === "slow_steaming") {
            const mult = Math.max(0.2, Math.min(0.95, Number(anomalyCfg.speed_multiplier) || 0.5));
            legSpeed = Math.max(1.5, cruiseSpeedKts * mult);
            legOpts.anomalyTag = "SLOW_STEAMING";
            legOpts.allowOpenSeaBoost = false;
            overlays.behaviors_applied.push("SLOW_STEAMING");
          } else if (aType === "spatial_detour" && legWpts.length >= 2) {
            const dNm = Math.max(1, Number(anomalyCfg.detour_nm) || 15.0);
            const unwrappedLeg = unwrapTrackForMap(legWpts);
            const midIdx = Math.floor(unwrappedLeg.length / 2);
            const pA = unwrappedLeg[Math.max(0, midIdx - 1)];
            const pB = unwrappedLeg[Math.min(unwrappedLeg.length - 1, midIdx)];
            const mLat = (pA[0] + pB[0]) / 2.0;
            const mLon = normalizeLon((pA[1] + pB[1]) / 2.0);
            const brng = initialBearingDeg(pA[0], normalizeLon(pA[1]), pB[0], normalizeLon(pB[1]));
            const detPt = (window.SeaRouter && typeof window.SeaRouter.pickWaterSafeDetourPoint === "function")
              ? window.SeaRouter.pickWaterSafeDetourPoint(mLat, mLon, brng, dNm)
              : offsetLatLonNm(mLat, mLon, (brng + 90) % 360, dNm);
            legWpts = [...legWpts.slice(0, midIdx), detPt, ...legWpts.slice(midIdx)];
            legOpts.anomalyTag = "SPATIAL_DETOUR";
            overlays.behaviors_applied.push("SPATIAL_DETOUR");
          }
        }

        const legPings = buildSingleTrackPings(legWpts, normProfile, currentDt, legSpeed, legOpts);
        allPings.push(...legPings);
        if (legPings.length > 0) {
          currentDt = new Date(legPings[legPings.length - 1].DateTime);
        }

        if (leg < numLegs && dwellHours > 0) {
          const dwellSeconds = dwellHours * 3600.0;
          let dwellElapsed = 0.0;
          const dockCoord = legWpts[legWpts.length - 1];
          while (dwellElapsed < dwellSeconds && allPings.length < HARD_PING_CAP) {
            const dwellStepS = Math.floor(rng() * 181) + 180;
            dwellElapsed += dwellStepS;
            currentDt = new Date(currentDt.getTime() + dwellStepS * 1000);
            allPings.push({
              DateTime: currentDt.toISOString().replace(".000", ""),
              LAT: parseFloat((dockCoord[0] + (rng() - 0.5) * 0.00008).toFixed(6)),
              LON: parseFloat(normalizeLon(dockCoord[1] + (rng() - 0.5) * 0.00008).toFixed(6)),
              SOG: 0.1,
              COG: 0.0,
              Heading: 90,
              Name: vesselName,
              IMO: vesselImo,
              Type: vesselType,
              Status: 5
            });
          }
        }
      }
    }

    overlays.actual_track = allPings.map((p) => [p.LAT, p.LON]);

    if (deceptive.spoofing && deceptive.spoofing.enabled && (deceptive.spoofing.spoofed_waypoints || []).length >= 2 && allPings.length >= 6) {
      const spSm = buildEcdisNavPath(deceptive.spoofing.spoofed_waypoints, 8);
      const s0 = Math.max(1, Math.floor(allPings.length * 0.08));
      const s1 = Math.min(allPings.length - 2, Math.floor(allPings.length * 0.92));
      for (let i = s0; i <= s1; i++) {
        const f = (i - s0) / Math.max(1, s1 - s0);
        const idxS = Math.min(spSm.length - 1, Math.floor(f * (spSm.length - 1)));
        const nxtS = Math.min(spSm.length - 1, idxS + 1);
        allPings[i].ActualLAT = allPings[i].LAT;
        allPings[i].ActualLON = allPings[i].LON;
        allPings[i].LAT = parseFloat(spSm[idxS][0].toFixed(6));
        allPings[i].LON = parseFloat(normalizeLon(spSm[idxS][1]).toFixed(6));
        let spCog = roundFixed(initialBearingDeg(spSm[idxS][0], normalizeLon(spSm[idxS][1]), spSm[nxtS][0], normalizeLon(spSm[nxtS][1])), 1);
        if (spCog >= 360.0) spCog = 0.0;
        allPings[i].COG = spCog;
        allPings[i].IsAnomaly = true;
        allPings[i].AnomalyType = "GNSS_SPOOFING";
        overlays.spoof_track.push([allPings[i].LAT, allPings[i].LON]);
      }
      overlays.behaviors_applied.push("GNSS_SPOOFING");
    }

    if (deceptive.dark_gap && deceptive.dark_gap.enabled && allPings.length >= 8) {
      const minM = Math.max(1, parseFloat(deceptive.dark_gap.min_minutes) || 30);
      const maxM = Math.max(minM, parseFloat(deceptive.dark_gap.max_minutes) || 90);
      const rawGapMs = (minM + rng() * (maxM - minM)) * 60000;
      const tFirst = new Date(allPings[0].DateTime).getTime();
      const tLast = new Date(allPings[allPings.length - 1].DateTime).getTime();
      const span = Math.max(1000, tLast - tFirst);
      const gapMs = Math.min(rawGapMs, span * 0.65);
      const minHeadMs = new Date(allPings[1].DateTime).getTime();
      const minTailMs = new Date(allPings[allPings.length - 2].DateTime).getTime();
      let d0 = Math.max(minHeadMs, tFirst + span * 0.25);
      let d1 = d0 + gapMs;
      if (d1 > minTailMs) {
        d0 = Math.max(minHeadMs, minTailMs - gapMs);
        d1 = Math.min(minTailMs, d0 + gapMs);
      }
      const kept = [];
      let prevVis = null;
      let marked = false;
      allPings.forEach((p) => {
        const ep = new Date(p.DateTime).getTime();
        if (ep > d0 && ep < d1) return;
        if (ep >= d1 && !marked && prevVis) {
          p.IsAnomaly = true;
          p.AnomalyType = "DARK_AIS_GAP";
          overlays.dark_segments.push([[prevVis.LAT, prevVis.LON], [p.LAT, p.LON]]);
          marked = true;
        }
        kept.push(p);
        prevVis = p;
      });
      if (kept.length >= 4) allPings = kept;
      overlays.behaviors_applied.push("DARK_AIS_GAP");
    }

    if (deceptive.identity && deceptive.identity.enabled) {
      const mode = deceptive.identity.mode || "multiplex";
      const vbProf = deceptive.identity.vessel_b_profile || { Name: vesselName, IMO: vesselImo, Type: vesselType, Status: 0 };
      const vbSpeed = Math.max(1.5, Number(vbProf.TypicalCruiseSpeed || cruiseSpeedKts));
      let vbWpts = deceptive.identity.vessel_b_waypoints || [];
      if (vbWpts.length < 2) {
        if (window.SeaRouter && typeof window.SeaRouter.pickWaterSafeDetourPoint === "function") {
          vbWpts = waypoints.map((w, idx) => {
            const nxt = waypoints[Math.min(waypoints.length - 1, idx + 1)];
            const brng = idx < waypoints.length - 1 ? initialBearingDeg(w[0], normalizeLon(w[1]), nxt[0], normalizeLon(nxt[1])) : 0;
            return window.SeaRouter.pickWaterSafeDetourPoint(w[0], normalizeLon(w[1]), brng, 14);
          });
        } else {
          vbWpts = waypoints.map((w) => offsetLatLonNm(w[0], normalizeLon(w[1]), 90, 18));
        }
      }
      if (mode === "cycling") {
        const nextDt = new Date(new Date(allPings[allPings.length - 1].DateTime).getTime() + 45000);
        const bPings = buildSingleTrackPings(vbWpts, vbProf, nextDt, vbSpeed, baseOpts);
        bPings.forEach((p) => { p.IsAnomaly = true; p.AnomalyType = "IDENTITY_CYCLING"; p.VesselTrack = "B"; });
        overlays.vessel_b_track = bPings.map((p) => [p.LAT, p.LON]);
        allPings.push(...bPings);
        overlays.behaviors_applied.push("IDENTITY_CYCLING");
      } else {
        const bPings = buildSingleTrackPings(vbWpts, vbProf, new Date(startDt.getTime() + 7000), vbSpeed, baseOpts);
        bPings.forEach((p) => { p.IsAnomaly = true; p.AnomalyType = "IDENTITY_MULTIPLEXING"; p.VesselTrack = "B"; });
        overlays.vessel_b_track = bPings.map((p) => [p.LAT, p.LON]);
        allPings = [...allPings, ...bPings].sort((a, b) => a.DateTime.localeCompare(b.DateTime));
        overlays.behaviors_applied.push("IDENTITY_MULTIPLEXING");
      }
    }

    allPings.forEach((p) => {
      p.ping_id = computePingId(p);
    });

    // Trajectory Statistics
    let totalVoyageM = 0;
    const trackAPings = allPings.filter((p) => p.VesselTrack !== "B");
    for (let i = 1; i < trackAPings.length; i++) {
      totalVoyageM += haversineDistanceM(
        trackAPings[i - 1].LAT,
        trackAPings[i - 1].LON,
        trackAPings[i].LAT,
        trackAPings[i].LON
      );
    }
    const totalNm = Math.round(totalVoyageM * M_TO_NM * 100) / 100;
    const sogs = allPings.map((p) => p.SOG);
    const avgSog = Math.round((sogs.reduce((a, b) => a + b, 0) / Math.max(1, sogs.length)) * 10) / 10;
    const maxSog = Math.round(Math.max(...sogs, 0) * 10) / 10;
    const csvFilename = sanitizeFilename(options.custom_filename, vesselName, vesselImo);

    return {
      success: true,
      csv_filename: csvFilename,
      seed: options.seed ?? null,
      include_ground_truth: Boolean(options.include_ground_truth),
      pings: allPings,
      stats: {
        total_nm: totalNm,
        ping_count: allPings.length,
        avg_sog: avgSog,
        max_sog: maxSog,
        start_time: allPings[0].DateTime,
        end_time: allPings[allPings.length - 1].DateTime,
        effective_min_ping_s: minPingS,
        effective_max_ping_s: maxPingS,
        auto_thinned_interval: autoThinnedInterval
      },
      waypoints: waypoints,
      vessel_profile: profile,
      overlays: overlays
    };
  }

  function escapeCsvField(val) {
    const str = String(val ?? "");
    return /[",\r\n]/.test(str) ? `"${str.replace(/"/g, '""')}"` : str;
  }

  // Convert pings to canonical 11-column RFC 4180 CSV string (or 15-column with ground-truth labels)
  function pingsToCsvString(pings, includeGroundTruth = false) {
    const headers = ["DateTime", "LAT", "LON", "SOG", "COG", "Heading", "Name", "IMO", "Type", "Status", "ping_id"];
    if (includeGroundTruth) {
      headers.push("IsAnomaly", "AnomalyType", "ActualLAT", "ActualLON");
    }
    const rows = [headers.join(",")];

    pings.forEach((p) => {
      const cols = [
        p.DateTime,
        Number(p.LAT).toFixed(6),
        normalizeLon(p.LON).toFixed(6),
        Number(p.SOG).toFixed(1),
        Number(p.COG).toFixed(1),
        Number(p.Heading).toFixed(0),
        escapeCsvField(p.Name || ""),
        p.IMO,
        p.Type,
        p.Status,
        p.ping_id || computePingId(p)
      ];
      if (includeGroundTruth) {
        const actualLat = p.ActualLAT != null ? Number(p.ActualLAT) : Number(p.LAT);
        const actualLon = p.ActualLON != null ? normalizeLon(p.ActualLON) : normalizeLon(p.LON);
        cols.push(
          p.IsAnomaly ? 1 : 0,
          escapeCsvField(p.AnomalyType ? String(p.AnomalyType) : ""),
          actualLat.toFixed(6),
          actualLon.toFixed(6)
        );
      }
      rows.push(cols.join(","));
    });

    return rows.join("\n");
  }

  function triggerBlobDownload(contentStr, mimeType, filename) {
    const blob = new Blob([contentStr], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function downloadCsvBlob(pings, filename, includeGroundTruth = false) {
    triggerBlobDownload(pingsToCsvString(pings, includeGroundTruth), "text/csv;charset=utf-8;", filename);
  }

  // Split lon/lat coordinates across antimeridian into clean GeoJSON LineString/MultiLineString geometry
  function buildSplitLineGeometry(latLonList) {
    if (!Array.isArray(latLonList) || latLonList.length < 2) return null;
    const segments = [];
    let current = [[Number(normalizeLon(latLonList[0][1]).toFixed(6)), Number(Number(latLonList[0][0]).toFixed(6))]];
    for (let i = 1; i < latLonList.length; i++) {
      const prevLat = Number(latLonList[i - 1][0]);
      const prevLon = normalizeLon(latLonList[i - 1][1]);
      const curLat = Number(latLonList[i][0]);
      const curLon = normalizeLon(latLonList[i][1]);
      if (Math.abs(curLon - prevLon) > 180.0) {
        if (current.length >= 2) segments.push(current);
        current = [];
      }
      current.push([Number(curLon.toFixed(6)), Number(curLat.toFixed(6))]);
    }
    if (current.length >= 2) segments.push(current);
    if (segments.length === 0) return null;
    if (segments.length === 1) return { type: "LineString", coordinates: segments[0] };
    return { type: "MultiLineString", coordinates: segments };
  }

  function pingsToGeoJson(result) {
    const pings = (result && result.pings) || [];
    const ov = (result && result.overlays) || {};
    const features = [];

    const trackAPings = pings.filter((p) => p.VesselTrack !== "B");
    const geomA = buildSplitLineGeometry(trackAPings.map((p) => [p.LAT, p.LON]));
    if (geomA) {
      features.push({
        type: "Feature",
        geometry: geomA,
        properties: {
          layer: "vessel_a_broadcast",
          name: (result.vessel_profile && result.vessel_profile.Name) || "VESSEL A",
          imo: (result.vessel_profile && result.vessel_profile.IMO) || "",
          total_nm: result.stats ? result.stats.total_nm : 0,
          ping_count: trackAPings.length,
          behaviors: ov.behaviors_applied || []
        }
      });
    }

    const trackBPings = pings.filter((p) => p.VesselTrack === "B");
    const geomB = buildSplitLineGeometry(trackBPings.map((p) => [p.LAT, p.LON]));
    if (geomB) {
      features.push({
        type: "Feature",
        geometry: geomB,
        properties: {
          layer: "vessel_b_broadcast",
          ping_count: trackBPings.length
        }
      });
    }

    if (ov.spoof_track && ov.spoof_track.length > 0 && ov.actual_track && ov.actual_track.length > 1) {
      const geomActual = buildSplitLineGeometry(ov.actual_track);
      if (geomActual) {
        features.push({
          type: "Feature",
          geometry: geomActual,
          properties: {
            layer: "actual_physical_hull",
            note: "True physical path during GNSS coordinate spoofing"
          }
        });
      }
    }

    if (Array.isArray(ov.dark_segments)) {
      ov.dark_segments.forEach((seg, idx) => {
        const gDark = buildSplitLineGeometry(seg);
        if (gDark) {
          features.push({
            type: "Feature",
            geometry: gDark,
            properties: { layer: "dark_ais_gap", gap_index: idx + 1 }
          });
        }
      });
    }

    // Include up to 5000 evenly sampled pings (keeping all anomalies + endpoints)
    const maxPts = 5000;
    const step = pings.length > maxPts ? Math.ceil(pings.length / maxPts) : 1;
    pings.forEach((p, idx) => {
      if (idx !== 0 && idx !== pings.length - 1 && !p.IsAnomaly && idx % step !== 0) return;
      features.push({
        type: "Feature",
        geometry: {
          type: "Point",
          coordinates: [Number(normalizeLon(p.LON).toFixed(6)), Number(Number(p.LAT).toFixed(6))]
        },
        properties: {
          DateTime: p.DateTime,
          LAT: p.LAT,
          LON: normalizeLon(p.LON),
          SOG: p.SOG,
          COG: p.COG,
          Heading: p.Heading,
          Name: p.Name,
          IMO: p.IMO,
          Type: p.Type,
          Status: p.Status,
          ping_id: p.ping_id || computePingId(p),
          ...(p.IsAnomaly ? { IsAnomaly: true, AnomalyType: p.AnomalyType } : {})
        }
      });
    });

    return {
      type: "FeatureCollection",
      features
    };
  }

  function downloadGeoJsonBlob(result, csvFilename) {
    const base = (csvFilename || "route_telemetry.csv").replace(/\.csv$/i, "");
    const gj = pingsToGeoJson(result);
    triggerBlobDownload(JSON.stringify(gj, null, 2), "application/geo+json;charset=utf-8;", `${base}.geojson`);
  }

  function downloadJsonBlob(obj, filename) {
    triggerBlobDownload(JSON.stringify(obj, null, 2), "application/json;charset=utf-8;", filename);
  }

  async function copyTextToClipboard(text) {
    const content = String(text ?? "");
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try {
        await navigator.clipboard.writeText(content);
        return true;
      } catch (e) {}
    }
    try {
      const ta = document.createElement("textarea");
      ta.value = content;
      ta.style.position = "fixed";
      ta.style.left = "-9999px";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      document.body.removeChild(ta);
      return Boolean(ok);
    } catch (e) {
      return false;
    }
  }

  async function copyCsvToClipboard(pings, includeGroundTruth = false) {
    return copyTextToClipboard(pingsToCsvString(pings, includeGroundTruth));
  }

  function downsamplePoints(coords, maxCount = 45) {
    if (!Array.isArray(coords) || coords.length <= maxCount) return coords;
    const out = [];
    const step = (coords.length - 1) / (maxCount - 1);
    for (let i = 0; i < maxCount; i++) {
      out.push(coords[Math.round(i * step)]);
    }
    return out;
  }

  function parseCsvLine(line) {
    const out = [];
    let cur = "";
    let inQuotes = false;
    for (let i = 0; i < line.length; i++) {
      const ch = line[i];
      if (ch === '"') {
        if (inQuotes && line[i + 1] === '"') {
          cur += '"';
          i++;
        } else {
          inQuotes = !inQuotes;
        }
      } else if (ch === "," && !inQuotes) {
        out.push(cur.trim());
        cur = "";
      } else {
        cur += ch;
      }
    }
    out.push(cur.trim());
    return out;
  }

  function parseImportedRouteOrScenario(text, filename = "") {
    const trimmed = (text || "").trim();
    if (!trimmed) throw new Error("Selected file is empty.");

    if (trimmed.startsWith("{") || trimmed.startsWith("[")) {
      let json;
      try {
        json = JSON.parse(trimmed);
      } catch (e) {
        throw new Error("Invalid JSON file.");
      }

      if (json && json.schema === "simsim-route-studio-v1") {
        return { kind: "scenario", data: json };
      }

      // GeoJSON FeatureCollection / Feature / Geometry
      const rawLatLons = [];
      const collectCoords = (geom) => {
        if (!geom) return;
        if (geom.type === "LineString" && Array.isArray(geom.coordinates)) {
          geom.coordinates.forEach((c) => {
            if (c.length >= 2) rawLatLons.push([Number(c[1]), Number(c[0])]);
          });
        } else if (geom.type === "MultiLineString" && Array.isArray(geom.coordinates)) {
          geom.coordinates.forEach((line) => line.forEach((c) => {
            if (c.length >= 2) rawLatLons.push([Number(c[1]), Number(c[0])]);
          }));
        } else if (geom.type === "Point" && Array.isArray(geom.coordinates) && geom.coordinates.length >= 2) {
          rawLatLons.push([Number(geom.coordinates[1]), Number(geom.coordinates[0])]);
        }
      };

      if (json.type === "FeatureCollection" && Array.isArray(json.features)) {
        const lineFeature = json.features.find((f) => f.geometry && (f.geometry.type === "LineString" || f.geometry.type === "MultiLineString"));
        if (lineFeature) collectCoords(lineFeature.geometry);
        else json.features.forEach((f) => collectCoords(f.geometry));
      } else if (json.type === "Feature") {
        collectCoords(json.geometry);
      } else if (json.type && json.coordinates) {
        collectCoords(json);
      }

      const validPts = rawLatLons.filter((pt) => Number.isFinite(pt[0]) && Number.isFinite(pt[1]));
      if (validPts.length >= 2) {
        return {
          kind: "route",
          waypoints: downsamplePoints(validPts, 45),
          label: filename || "Imported GeoJSON Route"
        };
      }
      throw new Error("JSON does not match simsim Scenario v1 or GeoJSON with >= 2 coordinates.");
    }

    // Attempt CSV parse
    const lines = trimmed.split(/\r?\n/).filter((l) => l.trim().length > 0);
    if (lines.length < 2) throw new Error("CSV must contain header and at least 2 rows.");
    const headers = parseCsvLine(lines[0]).map((h) => h.toLowerCase());
    const latIdx = headers.findIndex((h) => h === "lat" || h === "latitude");
    const lonIdx = headers.findIndex((h) => h === "lon" || h === "lng" || h === "longitude");
    if (latIdx < 0 || lonIdx < 0) {
      throw new Error("CSV must include LAT and LON columns.");
    }

    const nameIdx = headers.findIndex((h) => h === "name" || h === "vesselname");
    const imoIdx = headers.findIndex((h) => h === "imo");
    const typeIdx = headers.findIndex((h) => h === "type" || h === "vesseltype");

    const pts = [];
    let vesselHint = null;
    for (let i = 1; i < lines.length; i++) {
      const cols = parseCsvLine(lines[i]);
      const lat = parseFloat(cols[latIdx]);
      const lon = parseFloat(cols[lonIdx]);
      if (Number.isFinite(lat) && Number.isFinite(lon)) {
        pts.push([lat, lon]);
        if (!vesselHint && (nameIdx >= 0 || imoIdx >= 0)) {
          vesselHint = {
            Name: nameIdx >= 0 ? cols[nameIdx] : "",
            IMO: imoIdx >= 0 ? cols[imoIdx] : "",
            Type: typeIdx >= 0 ? parseInt(cols[typeIdx], 10) : null
          };
        }
      }
    }

    if (pts.length < 2) {
      throw new Error("CSV contained fewer than 2 valid LAT/LON rows.");
    }

    return {
      kind: "route",
      waypoints: downsamplePoints(pts, 45),
      vesselHint,
      label: filename || "Imported CSV Track"
    };
  }

  // LocalStorage Run Persistence for Standalone Static Hosting
  function saveRunToLocalStorage(runResult) {
    try {
      const STORAGE_KEY = "simsim_saved_runs";
      const existingStr = localStorage.getItem(STORAGE_KEY);
      const existing = existingStr ? JSON.parse(existingStr) : [];

      const rawPings = runResult.pings || [];
      let samplePings = rawPings;
      if (rawPings.length > 400) {
        samplePings = [];
        const step = (rawPings.length - 1) / 399;
        for (let i = 0; i < 400; i++) {
          samplePings.push(rawPings[Math.round(i * step)]);
        }
      }

      const runRecord = {
        filename: runResult.csv_filename,
        vessel_name: runResult.vessel_profile.Name,
        imo: runResult.vessel_profile.IMO,
        vessel_type: runResult.vessel_profile.Type,
        ping_count: runResult.stats.ping_count,
        total_nm: runResult.stats.total_nm,
        avg_sog: runResult.stats.avg_sog,
        max_sog: runResult.stats.max_sog,
        start_time: runResult.stats.start_time,
        end_time: runResult.stats.end_time,
        modified_at: new Date().toISOString().replace("T", " ").slice(0, 16),
        pings: samplePings
      };

      const updated = [runRecord, ...existing.filter((r) => r.filename !== runResult.csv_filename)].slice(0, 15);
      localStorage.setItem(STORAGE_KEY, JSON.stringify(updated));

      const VESSEL_KEY = "simsim_historical_vessels";
      const vesselsStr = localStorage.getItem(VESSEL_KEY);
      const vessels = vesselsStr ? JSON.parse(vesselsStr) : [];
      const vKey = `${runRecord.vessel_name.toUpperCase()}___${runRecord.imo}`;
      if (!vessels.some((v) => `${v.Name.toUpperCase()}___${v.IMO}` === vKey)) {
        vessels.unshift({
          Name: runRecord.vessel_name,
          IMO: runRecord.imo,
          Type: runRecord.vessel_type,
          TypeLabel: `Type ${runRecord.vessel_type}`,
          runs_count: 1,
          last_simulated: runRecord.modified_at
        });
        localStorage.setItem(VESSEL_KEY, JSON.stringify(vessels.slice(0, 50)));
      }
    } catch (e) {
      console.warn("Could not save to localStorage:", e);
    }
  }

  function getSavedRunsFromLocalStorage() {
    try {
      const STORAGE_KEY = "simsim_saved_runs";
      const str = localStorage.getItem(STORAGE_KEY);
      return str ? JSON.parse(str) : [];
    } catch (e) {
      return [];
    }
  }

  function getHistoricalVesselsFromLocalStorage() {
    try {
      const VESSEL_KEY = "simsim_historical_vessels";
      const str = localStorage.getItem(VESSEL_KEY);
      if (str) return JSON.parse(str);
    } catch (e) {}

    return [
      {
        Name: "PACIFIC GLORY 12",
        IMO: "IMO9382102",
        Type: 70,
        TypeLabel: "70 - Cargo Ship (General / Bulk)",
        runs_count: 4,
        last_simulated: "2026-10-27 00:30"
      },
      {
        Name: "CAMELLIA TSUSHIMA",
        IMO: "IMO9182746",
        Type: 60,
        TypeLabel: "60 - Passenger Ferry (Ro-Pax)",
        runs_count: 12,
        last_simulated: "2026-10-26 21:15"
      },
      {
        Name: "YELLOW SEA PIONEER",
        IMO: "IMO9562219",
        Type: 71,
        TypeLabel: "71 - Container Ship",
        runs_count: 7,
        last_simulated: "2026-10-26 18:40"
      },
      {
        Name: "EASTERN HARBOR",
        IMO: "IMO9454448",
        Type: 80,
        TypeLabel: "80 - Tanker (Chemical / Clean)",
        runs_count: 3,
        last_simulated: "2026-10-26 14:10"
      }
    ];
  }

  window.AisClientEngine = {
    simulateTrajectory: simulateTrajectoryClient,
    canonicalizePingForId,
    computePingId,
    createRng,
    generateRandomImo,
    validateImo,
    generateRandomName,
    normalizeLon,
    unwrapTrackForMap,
    buildEcdisNavPath,
    pingsToCsvString,
    downloadCsvBlob,
    pingsToGeoJson,
    downloadGeoJsonBlob,
    downloadJsonBlob,
    copyTextToClipboard,
    copyCsvToClipboard,
    parseImportedRouteOrScenario,
    saveRunToLocalStorage,
    getSavedRunsFromLocalStorage,
    getHistoricalVesselsFromLocalStorage
  };
})(window);
