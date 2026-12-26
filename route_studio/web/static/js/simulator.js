/**
 * AIS Route Studio - Standalone Client Application Logic
 * Runs 100% in-browser with zero Python backend required.
 * Centralized Leaflet mapping via window.MapConfig, global WPI port routing via window.SeaRouter,
 * synthetic 10-column AIS generation + GeoJSON/CSV/Scenario workflows via window.AisClientEngine.
 */

let map;
let baseTileLayers = {};
let currentLayerName = "dark";

// Route & Track State
let waypoints = [];       // Primary / Actual / Vessel A route [[lat, lon], ...]
let spoofWaypoints = [];  // #2 GNSS Spoofed route [[lat, lon], ...]
let vesselBWaypoints = []; // #3 Identity Multiplex / Vessel B route [[lat, lon], ...]
let activeDrawTrack = "primary"; // "primary" | "spoof" | "vesselB"

let waypointMarkers = [];
let midpointMarkers = [];
let secondaryMarkers = [];
let routePolyline = null;
let spoofRoutePolyline = null;
let vesselBRoutePolyline = null;
let smoothedTrackPolyline = null;
let pingMarkersGroup = null;
let overlayGraphicsGroup = null;
let playbackLayerGroup = null;
let worldPortsLayerGroup = null;
let selectedPortsLayerGroup = null;
let portsCanvasRenderer = null;

let drawingMode = "navigate"; // "navigate", "click", or "freehand"
let isFreehandDrawing = false;
let freehandRawPoints = [];
let showWorldPorts = true;
let portsSizeFilter = "auto";
let showAllVertices = false;
let portsRenderTimer = null;

let currentVesselSpecs = {};
let availableCorridors = {};
let currentCorridorKey = "busan_fukuoka";
let historicalVessels = [];
let lastSimulatedResult = null;
let currentRoutePassages = [];

// Global Port Selection State (Port-to-Port Default)
let selectedOriginPort = null;
let selectedDestPort = null;
let viaPorts = []; // Array<{ id: number, port: object|null }>
let nextViaId = 1;
let activePortCallPins = []; // [{ role, label, lat, lon }]
let currentRouteTab = "global";

// Inline Playback Scrubber State
const PLAYBACK_SPEEDS = [1, 5, 15, 30];
let pbSpeedIdx = 1; // 5x default
let pbPlaying = false;
let pbIndex = 0;
let pbPings = [];
let pbTimerId = null;
let pbLastTs = 0;
let pbAccum = 0;
let pbMarkerA = null;
let pbMarkerB = null;
let pbMarkerActual = null;

// Initialize on DOM Ready
document.addEventListener("DOMContentLoaded", () => {
  initMap();
  availableCorridors = window.CORRIDORS || {};
  loadVesselSpecs();
  loadVesselHistory();
  initRouteBuilderTabs();
  initPortComboboxes();
  initWorldPortsControls();
  initFormControls();
  initDrawingTools();
  initWorkflowActions();
  initPlaybackControls();
  initKeyboardShortcuts();
  setUtcDefaultTimestamp();
  updateImoValidation();
  validateDarkGapInputs();
  validatePingGapInputs();
  initDefaultPortToPortRoute();
  renderWorldPortsLayer();
});

// ---------------------------------------------------------------------------
// Toast Notification System (Non-Blocking)
// ---------------------------------------------------------------------------

function showToast(message, type = "info", durationMs = 4000) {
  const container = document.getElementById("toast-container");
  if (!container) return;

  const toast = document.createElement("div");
  toast.className = `toast-item ${type}`;

  const span = document.createElement("span");
  span.textContent = message;

  const closeBtn = document.createElement("button");
  closeBtn.type = "button";
  closeBtn.className = "toast-close";
  closeBtn.innerHTML = "&times;";
  closeBtn.onclick = () => {
    if (toast.parentNode) toast.parentNode.removeChild(toast);
  };

  toast.appendChild(span);
  toast.appendChild(closeBtn);
  container.appendChild(toast);

  if (durationMs > 0) {
    setTimeout(() => {
      if (toast.parentNode) toast.parentNode.removeChild(toast);
    }, durationMs);
  }
}

window.showToast = showToast;

// ---------------------------------------------------------------------------
// Leaflet Map Initialization & Zero-UI Basemap Switcher
// ---------------------------------------------------------------------------

function initMap() {
  const region = (window.MapConfig && window.MapConfig.REGIONS.EAST_ASIA) || { center: [34.5, 129.8], zoom: 7 };
  map = L.map("map", {
    center: region.center,
    zoom: region.zoom,
    zoomControl: false,
    attributionControl: false
  });

  // Bottom-right above .layer-picker so top-right HUD & top-left pills stay clear
  L.control.zoom({ position: "bottomright" }).addTo(map);

  if (window.MapConfig) {
    baseTileLayers = window.MapConfig.createCompositeLayers();
    window.MapConfig.onKeyChange(() => {
      const active = currentLayerName;
      if (baseTileLayers[active]) map.removeLayer(baseTileLayers[active]);
      baseTileLayers = window.MapConfig.createCompositeLayers();
      if (baseTileLayers[active]) baseTileLayers[active].addTo(map);
    });
  }

  if (baseTileLayers.dark) {
    baseTileLayers.dark.addTo(map);
  }

  routePolyline = L.polyline([], {
    color: "#ffb300",
    weight: 2.5,
    dashArray: "6, 6",
    opacity: 0.85
  }).addTo(map);

  spoofRoutePolyline = L.polyline([], {
    color: "#f43f5e",
    weight: 2.5,
    dashArray: "5, 5",
    opacity: 0.9
  }).addTo(map);

  vesselBRoutePolyline = L.polyline([], {
    color: "#a855f7",
    weight: 2.5,
    dashArray: "5, 5",
    opacity: 0.9
  }).addTo(map);

  smoothedTrackPolyline = L.polyline([], {
    color: "#00d2ff",
    weight: 3.5,
    opacity: 0.95
  }).addTo(map);

  overlayGraphicsGroup = L.layerGroup().addTo(map);
  pingMarkersGroup = L.layerGroup().addTo(map);
  playbackLayerGroup = L.layerGroup().addTo(map);
  portsCanvasRenderer = L.canvas({ padding: 0.5 });
  worldPortsLayerGroup = L.layerGroup().addTo(map);
  selectedPortsLayerGroup = L.layerGroup().addTo(map);

  map.on("click", onMapClick);
  map.on("moveend zoomend", scheduleWorldPortsRender);

  const mapContainer = document.getElementById("map");
  mapContainer.addEventListener("mousedown", onMouseDownFreehand);
  window.addEventListener("mousemove", onMouseMoveFreehand);
  window.addEventListener("mouseup", onMouseUpFreehand);

  // Legend Toggle & Outside Click Dismiss
  const legendBtn = document.getElementById("btn-toggle-legend");
  const legendPanel = document.getElementById("map-legend-panel");
  if (legendBtn && legendPanel) {
    legendBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = legendPanel.classList.toggle("open");
      legendBtn.classList.toggle("active", open);
    });
    document.addEventListener("click", (e) => {
      if (legendPanel.classList.contains("open") && !legendPanel.contains(e.target) && !legendBtn.contains(e.target)) {
        legendPanel.classList.remove("open");
        legendBtn.classList.remove("active");
      }
    });
  }
}

function setBasemap(style) {
  if (baseTileLayers[currentLayerName]) {
    map.removeLayer(baseTileLayers[currentLayerName]);
  }
  if (baseTileLayers[style]) {
    baseTileLayers[style].addTo(map);
    currentLayerName = style;
  }
  document.querySelectorAll(".layer-picker .layer-btn[data-layer]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.layer === style);
  });
}

window.setBasemap = setBasemap;

// ---------------------------------------------------------------------------
// Route Builder: Corridors + Global Port Sea-Router
// ---------------------------------------------------------------------------

function initRouteBuilderTabs() {
  const tabGlobal = document.getElementById("tab-route-global");
  const tabCorridors = document.getElementById("tab-route-corridors");
  if (tabGlobal) tabGlobal.addEventListener("click", () => switchRouteTab("global"));
  if (tabCorridors) tabCorridors.addEventListener("click", () => switchRouteTab("corridors"));
}

function switchRouteTab(tabName) {
  currentRouteTab = tabName === "global" ? "global" : "corridors";
  const elGlobal = document.getElementById("route-tab-global");
  const elCorr = document.getElementById("route-tab-corridors");
  const btnGlobal = document.getElementById("tab-route-global");
  const btnCorr = document.getElementById("tab-route-corridors");

  if (elGlobal) elGlobal.style.display = currentRouteTab === "global" ? "block" : "none";
  if (elCorr) elCorr.style.display = currentRouteTab === "corridors" ? "block" : "none";
  if (btnGlobal) btnGlobal.classList.toggle("active", currentRouteTab === "global");
  if (btnCorr) btnCorr.classList.toggle("active", currentRouteTab === "corridors");

  if (activeDrawTrack !== "primary") {
    setActiveDrawTrack("primary");
  }
}

function renderPassageBadges(passages, containerId = "route-passages-row", isAnomalyTags = false) {
  const container = document.getElementById(containerId);
  if (!container) return;
  container.innerHTML = "";
  if (!Array.isArray(passages) || passages.length === 0) return;

  passages.forEach((p) => {
    const chip = document.createElement("span");
    chip.className = isAnomalyTags ? "passage-pill anom" : "passage-pill";
    chip.textContent = p;
    container.appendChild(chip);
  });
}

function attachPortCombobox(inputEl, listEl, onSelect) {
  if (!inputEl || !listEl || !window.SeaRouter) return;

  let currentMatches = [];
  let highlightIdx = -1;

  const choosePort = (port) => {
    inputEl.value = port.label;
    listEl.classList.remove("open");
    onSelect(port);
  };

  const renderOptions = (query) => {
    currentMatches = window.SeaRouter.searchPorts(query, 12);
    highlightIdx = currentMatches.length > 0 ? 0 : -1;
    listEl.innerHTML = "";
    if (currentMatches.length === 0) {
      listEl.innerHTML = `<div class="port-option"><div class="port-option-sub">No matching WPI ports</div></div>`;
    } else {
      currentMatches.forEach((port, idx) => {
        const item = document.createElement("div");
        item.className = `port-option${idx === 0 ? " highlighted" : ""}`;
        item.innerHTML = `
          <div class="port-option-main">
            <span>${escapeHtml(port.name)}${port.country ? `, ${escapeHtml(port.country)}` : ""}</span>
            ${port.locode ? `<span class="port-option-locode">${escapeHtml(port.locode)}</span>` : ""}
          </div>
          <div class="port-option-sub">${escapeHtml(port.water || "Ocean")} • ${port.lat.toFixed(2)}°, ${port.lon.toFixed(2)}°${port.alt ? ` • aka ${escapeHtml(port.alt)}` : ""}</div>
        `;
        item.addEventListener("mousedown", (e) => {
          e.preventDefault();
          choosePort(port);
        });
        listEl.appendChild(item);
      });
    }
    listEl.classList.add("open");
  };

  const updateHighlight = () => {
    const opts = listEl.querySelectorAll(".port-option");
    opts.forEach((el, i) => el.classList.toggle("highlighted", i === highlightIdx));
    if (opts[highlightIdx]) opts[highlightIdx].scrollIntoView({ block: "nearest" });
  };

  inputEl.addEventListener("focus", () => renderOptions(inputEl.value));
  inputEl.addEventListener("input", () => {
    onSelect(null);
    renderOptions(inputEl.value);
  });
  inputEl.addEventListener("blur", () => {
    setTimeout(() => listEl.classList.remove("open"), 150);
  });
  inputEl.addEventListener("keydown", (e) => {
    if (!listEl.classList.contains("open")) {
      if (e.key === "ArrowDown") renderOptions(inputEl.value);
      return;
    }
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (currentMatches.length > 0) {
        highlightIdx = (highlightIdx + 1) % currentMatches.length;
        updateHighlight();
      }
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (currentMatches.length > 0) {
        highlightIdx = (highlightIdx - 1 + currentMatches.length) % currentMatches.length;
        updateHighlight();
      }
    } else if (e.key === "Enter") {
      if (highlightIdx >= 0 && currentMatches[highlightIdx]) {
        e.preventDefault();
        choosePort(currentMatches[highlightIdx]);
      }
    } else if (e.key === "Escape") {
      listEl.classList.remove("open");
    }
  });
}

function initPortComboboxes() {
  if (!window.SeaRouter) return;

  attachPortCombobox(
    document.getElementById("port-origin-input"),
    document.getElementById("port-origin-list"),
    (port) => {
      selectedOriginPort = port;
      renderSelectedPortPins();
    }
  );
  attachPortCombobox(
    document.getElementById("port-dest-input"),
    document.getElementById("port-dest-list"),
    (port) => {
      selectedDestPort = port;
      renderSelectedPortPins();
    }
  );

  const btnAddVia = document.getElementById("btn-add-via-port");
  if (btnAddVia) {
    btnAddVia.addEventListener("click", () => addViaPortRow(null));
  }

  const btnSwap = document.getElementById("btn-swap-ports");
  if (btnSwap) {
    btnSwap.addEventListener("click", () => {
      const originInput = document.getElementById("port-origin-input");
      const destInput = document.getElementById("port-dest-input");
      const tmpPort = selectedOriginPort;
      selectedOriginPort = selectedDestPort;
      selectedDestPort = tmpPort;
      if (originInput && destInput) {
        const tmpVal = originInput.value;
        originInput.value = destInput.value;
        destInput.value = tmpVal;
      }
      if (viaPorts.length > 1) {
        viaPorts.reverse();
        renderViaPortRows();
      }
      renderSelectedPortPins();
    });
  }

  const btnAutoRoute = document.getElementById("btn-auto-searoute");
  if (btnAutoRoute) {
    btnAutoRoute.addEventListener("click", () => executeAutoSeaRoute());
  }
}

function addViaPortRow(prefillPort = null) {
  viaPorts.push({ id: nextViaId++, port: prefillPort || null });
  renderViaPortRows();
  renderSelectedPortPins();
}

function removeViaPortRow(id) {
  viaPorts = viaPorts.filter((item) => item.id !== id);
  renderViaPortRows();
  renderSelectedPortPins();
}

function renderViaPortRows() {
  const container = document.getElementById("port-via-list");
  if (!container) return;
  container.innerHTML = "";

  viaPorts.forEach((item, idx) => {
    const row = document.createElement("div");
    row.className = "port-via-row";

    const box = document.createElement("div");
    box.className = "port-combobox";

    const lbl = document.createElement("label");
    lbl.className = "form-label";
    lbl.textContent = `Via Stop ${idx + 1}`;

    const inp = document.createElement("input");
    inp.type = "text";
    inp.className = "input-field via-port-input";
    inp.placeholder = "Intermediate port...";
    inp.autocomplete = "off";
    if (item.port && item.port.label) inp.value = item.port.label;

    const drop = document.createElement("div");
    drop.className = "port-dropdown";

    box.appendChild(lbl);
    box.appendChild(inp);
    box.appendChild(drop);

    const rmBtn = document.createElement("button");
    rmBtn.type = "button";
    rmBtn.className = "port-via-remove";
    rmBtn.title = "Remove Via Stop";
    rmBtn.innerHTML = "&times;";
    rmBtn.addEventListener("click", () => removeViaPortRow(item.id));

    row.appendChild(box);
    row.appendChild(rmBtn);
    container.appendChild(row);

    attachPortCombobox(inp, drop, (selected) => {
      item.port = selected;
      renderSelectedPortPins();
    });
  });
}

function resolvePortFallback(portObj, inputId) {
  if (portObj) return portObj;
  if (!window.SeaRouter) return null;
  const rawVal = (document.getElementById(inputId)?.value || "").trim();
  if (!rawVal) return null;
  const matches = window.SeaRouter.searchPorts(rawVal, 1);
  if (matches.length > 0) {
    const inputEl = document.getElementById(inputId);
    if (inputEl) inputEl.value = matches[0].label;
    return matches[0];
  }
  return null;
}

function getActivePassageRestrictions() {
  const restrictions = ["northwest"];
  document.querySelectorAll(".cb-avoid-passage:checked").forEach((cb) => {
    if (cb.value) restrictions.push(cb.value);
  });
  return restrictions;
}

function renderSelectedPortPins() {
  if (!selectedPortsLayerGroup) return;
  selectedPortsLayerGroup.clearLayers();

  const pins = [];
  if (selectedOriginPort) {
    pins.push({ role: "origin", badge: "O", title: `Origin: ${selectedOriginPort.label}`, lat: selectedOriginPort.lat, lon: selectedOriginPort.lon });
  }
  viaPorts.forEach((v, idx) => {
    if (v.port) {
      pins.push({ role: "via", badge: String(idx + 1), title: `Via ${idx + 1}: ${v.port.label}`, lat: v.port.lat, lon: v.port.lon });
    }
  });
  if (selectedDestPort) {
    pins.push({ role: "dest", badge: "D", title: `Dest: ${selectedDestPort.label}`, lat: selectedDestPort.lat, lon: selectedDestPort.lon });
  }
  activePortCallPins = pins;

  const refLon = waypoints.length > 0 ? waypoints[0][1] : (pins[0] ? pins[0].lon : 0);
  pins.forEach((pin, idx) => {
    let dispLon = pin.lon;
    if (waypoints.length > 0 && idx === pins.length - 1) {
      dispLon = waypoints[waypoints.length - 1][1];
    } else if (waypoints.length > 0 && idx === 0) {
      dispLon = waypoints[0][1];
    } else {
      while (dispLon - refLon > 180.0) dispLon -= 360.0;
      while (dispLon - refLon < -180.0) dispLon += 360.0;
    }

    const icon = L.divIcon({
      className: "",
      html: `<div class="port-pin-badge ${pin.role}">${pin.badge}</div>`,
      iconSize: [20, 20],
      iconAnchor: [10, 10]
    });
    const m = L.marker([pin.lat, dispLon], { icon, zIndexOffset: 750 }).addTo(selectedPortsLayerGroup);
    m.bindTooltip(escapeHtml(pin.title));
  });
}

function executeAutoSeaRoute(opts = {}) {
  if (!window.SeaRouter) {
    if (!opts.silent) showToast("Maritime sea-router module is not loaded.", "error");
    return;
  }

  selectedOriginPort = resolvePortFallback(selectedOriginPort, "port-origin-input");
  selectedDestPort = resolvePortFallback(selectedDestPort, "port-dest-input");

  // Resolve any typed-but-unclicked via stop text
  const viaInputs = document.querySelectorAll("#port-via-list .via-port-input");
  viaPorts.forEach((v, idx) => {
    if (!v.port && viaInputs[idx] && viaInputs[idx].value.trim()) {
      const m = window.SeaRouter.searchPorts(viaInputs[idx].value.trim(), 1);
      if (m.length > 0) {
        v.port = m[0];
        viaInputs[idx].value = m[0].label;
      }
    }
  });

  if (!selectedOriginPort || !selectedDestPort) {
    if (!opts.silent) showToast("Select both an Origin Port and a Destination Port.", "warn");
    return;
  }

  const chain = [selectedOriginPort, ...viaPorts.map((v) => v.port).filter(Boolean), selectedDestPort];
  for (let i = 0; i < chain.length - 1; i++) {
    if (
      Math.abs(chain[i].lat - chain[i + 1].lat) < 0.01 &&
      Math.abs(chain[i].lon - chain[i + 1].lon) < 0.01
    ) {
      if (!opts.silent) showToast("Consecutive ports in route must be distinct.", "warn");
      return;
    }
  }

  const restrictions = getActivePassageRestrictions();
  const routeRes = window.SeaRouter.computeMultiPortSeaRoute(chain, { restrictions });

  if (!routeRes.ok) {
    if (!opts.silent) showToast(routeRes.error || "Sea route computation failed.", "error", 5000);
    return;
  }

  clearAllSimulationLayers();
  showAllVertices = false;
  setActiveDrawTrack("primary");
  waypoints = routeRes.waypoints;

  currentRoutePassages = routeRes.passages || [];
  renderPassageBadges(currentRoutePassages, "route-passages-row", false);

  const titleEl = document.getElementById("banner-corridor-title");
  if (titleEl) {
    titleEl.textContent = chain.map((p) => p.name).join(" -> ");
  }

  if (opts.vesselType) {
    const typeSelect = document.getElementById("vessel-type-select");
    if (typeSelect) {
      typeSelect.value = String(opts.vesselType);
      onVesselTypeChanged(opts.vesselType);
    }
  }
  if (opts.cruiseSpeed) {
    const spIn = document.getElementById("desired-speed");
    const spSl = document.getElementById("speed-slider");
    const spDisp = document.getElementById("speed-display");
    if (spIn) spIn.value = opts.cruiseSpeed;
    if (spSl) spSl.value = opts.cruiseSpeed;
    if (spDisp) spDisp.textContent = `${opts.cruiseSpeed} kts`;
  }

  renderRoute();
  renderSelectedPortPins();
  fitMapToTrack(routeRes.waypoints);

  if (!opts.silent) {
    const viaText = currentRoutePassages.length > 0 ? ` via ${currentRoutePassages.join(", ")}` : "";
    showToast(`Sea route ready: ${routeRes.distanceNm.toLocaleString()} NM (${routeRes.waypoints.length} vertices)${viaText}`, "success", 4500);
    if (routeRes.warnings && routeRes.warnings.length > 0) {
      routeRes.warnings.forEach((w) => showToast(w, "warn", 5500));
    }
  }
}

function initDefaultPortToPortRoute() {
  switchRouteTab("global");
  if (!window.SeaRouter) {
    loadCorridor("busan_fukuoka");
    return;
  }

  const busan = window.SeaRouter.searchPorts("Busan", 1)[0] || null;
  const hakata = window.SeaRouter.searchPorts("Hakata", 1)[0] || null;
  if (busan && hakata) {
    selectedOriginPort = busan;
    selectedDestPort = hakata;
    const oIn = document.getElementById("port-origin-input");
    const dIn = document.getElementById("port-dest-input");
    if (oIn) oIn.value = busan.label;
    if (dIn) dIn.value = hakata.label;
    executeAutoSeaRoute({ silent: true, vesselType: 60, cruiseSpeed: 19.5 });
  } else {
    loadCorridor("busan_fukuoka");
  }
}

// ---------------------------------------------------------------------------
// World Ports Canvas Overlay (ON/OFF Toggle & Interactive Routing Popups)
// ---------------------------------------------------------------------------

function initWorldPortsControls() {
  const toggleBtn = document.getElementById("btn-toggle-ports");
  const filterSel = document.getElementById("ports-size-filter");

  if (toggleBtn) {
    toggleBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      showWorldPorts = !showWorldPorts;
      toggleBtn.classList.toggle("active", showWorldPorts);
      toggleBtn.setAttribute("aria-pressed", showWorldPorts ? "true" : "false");
      renderWorldPortsLayer();
      showToast(showWorldPorts ? "World Ports overlay enabled." : "World Ports overlay hidden.", "info", 2000);
    });
  }

  if (filterSel) {
    filterSel.addEventListener("change", (e) => {
      portsSizeFilter = e.target.value || "auto";
      renderWorldPortsLayer();
    });
  }
}

function scheduleWorldPortsRender() {
  if (portsRenderTimer) clearTimeout(portsRenderTimer);
  portsRenderTimer = setTimeout(renderWorldPortsLayer, 60);
}

function formatWpiPortObject(entry) {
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

function renderWorldPortsLayer() {
  if (!worldPortsLayerGroup || !map) return;
  worldPortsLayerGroup.clearLayers();

  const countEl = document.getElementById("ports-visible-count");
  const filterSel = document.getElementById("ports-size-filter");

  if (!showWorldPorts) {
    if (countEl) countEl.textContent = "OFF";
    if (filterSel) filterSel.style.display = "none";
    return;
  }
  if (filterSel) filterSel.style.display = "";

  const ports = window.WORLD_PORTS || [];
  if (ports.length === 0) {
    if (countEl) countEl.textContent = "0";
    return;
  }

  const zoom = map.getZoom();
  const bounds = map.getBounds().pad(0.18);
  const south = bounds.getSouth();
  const north = bounds.getNorth();
  const west = bounds.getWest();
  const east = bounds.getEast();

  const allowSize = (sz) => {
    if (portsSizeFilter === "all") return true;
    if (portsSizeFilter === "major") return sz === "L" || sz === "M";
    if (zoom <= 3) return sz === "L";
    if (zoom <= 5) return sz === "L" || sz === "M";
    return true;
  };

  const MAX_PORT_MARKERS = 1500;
  let rendered = 0;

  for (let i = 0; i < ports.length && rendered < MAX_PORT_MARKERS; i++) {
    const entry = ports[i];
    const [name, , locode, country, lat, lon, size, water] = entry;
    if (!allowSize(size)) continue;
    if (lat < south || lat > north) continue;

    // Check antimeridian-wrapped horizontal viewport bounds
    let dispLon = lon;
    if (dispLon < west) dispLon += 360.0;
    else if (dispLon > east) dispLon -= 360.0;
    if (dispLon < west || dispLon > east) {
      if (lon >= west && lon <= east) dispLon = lon;
      else continue;
    }

    const radius = size === "L" ? 5 : (size === "M" ? 4 : 3);
    const fillColor = size === "L" ? "#fbbf24" : (size === "M" ? "#38bdf8" : "#94a3b8");

    const cm = L.circleMarker([lat, dispLon], {
      renderer: portsCanvasRenderer,
      radius,
      fillColor,
      color: "#090b10",
      weight: 1.2,
      opacity: 0.9,
      fillOpacity: size === "L" ? 0.92 : (size === "M" ? 0.85 : 0.72)
    });

    cm.bindTooltip(`
      <div style="font-family: monospace; font-size: 11px;">
        <strong>${escapeHtml(name)}</strong>${locode ? ` <span style="color:#38bdf8;">[${escapeHtml(locode)}]</span>` : ""}<br/>
        ${escapeHtml(country)} • Size ${escapeHtml(size)} • ${escapeHtml(water || "Coastal")}
      </div>
    `, { direction: "top", offset: [0, -4] });

    const popupHtml = `
      <div class="port-popup-card">
        <div class="port-popup-header">
          <span>${escapeHtml(name)}</span>
          ${locode ? `<span class="port-popup-locode">${escapeHtml(locode)}</span>` : ""}
        </div>
        <div class="port-popup-meta">
          ${escapeHtml(country)} • Harbor ${escapeHtml(size)} • ${escapeHtml(water || "Ocean")}<br/>
          ${lat.toFixed(3)}°, ${lon.toFixed(3)}°
        </div>
        <div class="port-popup-actions">
          <button type="button" class="port-popup-btn origin" onclick="selectMapPortAction(${i}, 'origin')">Set Origin</button>
          <button type="button" class="port-popup-btn via" onclick="selectMapPortAction(${i}, 'via')">Add Stop</button>
          <button type="button" class="port-popup-btn dest" onclick="selectMapPortAction(${i}, 'dest')">Set Dest</button>
        </div>
      </div>
    `;

    cm.bindPopup(popupHtml, { maxWidth: 260, closeButton: true });
    cm.on("click", (e) => {
      L.DomEvent.stopPropagation(e);
    });

    worldPortsLayerGroup.addLayer(cm);
    rendered++;
  }

  if (countEl) countEl.textContent = String(rendered);
}

window.selectMapPortAction = function (portIdx, action) {
  const ports = window.WORLD_PORTS || [];
  const entry = ports[portIdx];
  if (!entry) return;
  const portObj = formatWpiPortObject(entry);

  switchRouteTab("global");
  map.closePopup();

  if (action === "origin") {
    selectedOriginPort = portObj;
    const inp = document.getElementById("port-origin-input");
    if (inp) inp.value = portObj.label;
  } else if (action === "dest") {
    selectedDestPort = portObj;
    const inp = document.getElementById("port-dest-input");
    if (inp) inp.value = portObj.label;
  } else if (action === "via") {
    addViaPortRow(portObj);
  }

  renderSelectedPortPins();
  if (selectedOriginPort && selectedDestPort) {
    executeAutoSeaRoute();
  } else {
    const missing = selectedOriginPort ? "Destination" : "Origin";
    showToast(`${action === "origin" ? "Origin" : (action === "via" ? "Via stop" : "Destination")} set to ${portObj.name}. Select ${missing} to auto-route.`, "info", 3200);
  }
};

function fitMapToTrack(latLonList) {
  if (!map || !Array.isArray(latLonList) || latLonList.length === 0) return;
  try {
    const displayPts = window.AisClientEngine
      ? window.AisClientEngine.unwrapTrackForMap(latLonList)
      : latLonList;
    const bounds = L.latLngBounds(displayPts);
    map.fitBounds(bounds, { padding: [48, 48], maxZoom: 10 });
  } catch (e) {}
}

function loadCorridors() {
  availableCorridors = window.CORRIDORS || {};
  loadCorridor("busan_fukuoka");
}

function loadCorridor(key) {
  currentCorridorKey = key;
  const corridor = availableCorridors[key];
  if (!corridor) return;

  const presetSel = document.getElementById("preset-select");
  if (presetSel && presetSel.value !== key) presetSel.value = key;

  const titleEl = document.getElementById("banner-corridor-title");
  const descEl = document.getElementById("banner-corridor-desc");
  if (titleEl) titleEl.textContent = corridor.name;
  if (descEl) descEl.textContent = corridor.description || "";

  currentRoutePassages = corridor.region ? [corridor.region] : [];
  renderPassageBadges(currentRoutePassages, "route-passages-row", false);

  clearAllSimulationLayers();
  showAllVertices = false;
  waypoints = corridor.waypoints.map((pt) => [pt[0], pt[1]]);
  setActiveDrawTrack("primary");
  if (selectedPortsLayerGroup) selectedPortsLayerGroup.clearLayers();

  map.setView(corridor.center, corridor.zoom);

  const typeSelect = document.getElementById("vessel-type-select");
  if (typeSelect && corridor.typical_vessel_type) {
    typeSelect.value = corridor.typical_vessel_type;
    onVesselTypeChanged(corridor.typical_vessel_type);
  }

  if (corridor.typical_cruise_speed) {
    document.getElementById("desired-speed").value = corridor.typical_cruise_speed;
    document.getElementById("speed-slider").value = corridor.typical_cruise_speed;
    document.getElementById("speed-display").textContent = `${corridor.typical_cruise_speed} kts`;
  }

  randomizeAllVesselFields(Boolean(corridor.typical_cruise_speed));
  updateEstimatedHUD();
}

function reverseRoute() {
  const arr = getTrackArray();
  if (arr.length < 2) {
    showToast("Need at least 2 waypoints to reverse direction.", "warn");
    return;
  }
  arr.reverse();
  clearAllSimulationLayers();
  renderRoute();

  const titleEl = document.getElementById("banner-corridor-title");
  if (titleEl) {
    if (titleEl.textContent.includes("<->")) {
      const parts = titleEl.textContent.split("<->").map((s) => s.trim());
      if (parts.length === 2) titleEl.textContent = `${parts[1]} <-> ${parts[0]}`;
    } else if (titleEl.textContent.includes(" -> ")) {
      const parts = titleEl.textContent.split(" -> ").map((s) => s.trim());
      if (parts.length === 2) titleEl.textContent = `${parts[1]} -> ${parts[0]}`;
    }
  }
  showToast("Route direction reversed.", "info", 2200);
}

// ---------------------------------------------------------------------------
// Vessel Specs & Identifiers (100% Client-Side)
// ---------------------------------------------------------------------------

function loadVesselSpecs() {
  if (window.VESSEL_SPECS && Object.keys(window.VESSEL_SPECS).length > 0) {
    currentVesselSpecs = window.VESSEL_SPECS;
  } else {
    currentVesselSpecs = {
      "70": { type_code: 70, label: "70 - Cargo Ship (General / Bulk)", cruise_sog: 16.6 },
      "71": { type_code: 71, label: "71 - Container Ship", cruise_sog: 19.1 },
      "72": { type_code: 72, label: "72 - Bulk Carrier", cruise_sog: 14.5 },
      "80": { type_code: 80, label: "80 - Tanker (Oil / Chemical)", cruise_sog: 16.4 },
      "81": { type_code: 81, label: "81 - Crude Oil Tanker", cruise_sog: 15.5 },
      "82": { type_code: 82, label: "82 - Gas Carrier (LNG / LPG)", cruise_sog: 17.5 },
      "60": { type_code: 60, label: "60 - Passenger / Ferry", cruise_sog: 18.1 },
      "40": { type_code: 40, label: "40 - High Speed Craft (HSC)", cruise_sog: 28.1 },
      "52": { type_code: 52, label: "52 - Tug / Towing", cruise_sog: 12.0 },
      "30": { type_code: 30, label: "30 - Fishing Vessel", cruise_sog: 9.5 },
      "31": { type_code: 31, label: "31 - Towing / Offshore Service", cruise_sog: 11.0 },
      "50": { type_code: 50, label: "50 - Pilot Vessel", cruise_sog: 18.0 },
      "51": { type_code: 51, label: "51 - Search and Rescue", cruise_sog: 22.0 },
      "90": { type_code: 90, label: "90 - Other / Special Craft", cruise_sog: 12.5 }
    };
  }
  populateVesselTypeDropdown();
}

function loadVesselHistory() {
  const historySelect = document.getElementById("vessel-history-select");
  if (!historySelect) return;

  historicalVessels = window.AisClientEngine
    ? window.AisClientEngine.getHistoricalVesselsFromLocalStorage()
    : [];

  historySelect.innerHTML = '<option value="">-- [ New / Custom Vessel Profile ] --</option>';

  historicalVessels.forEach((v, idx) => {
    const opt = document.createElement("option");
    opt.value = idx;
    opt.textContent = `${v.Name} (${v.IMO}) [${v.TypeLabel || "Type " + v.Type}]`;
    historySelect.appendChild(opt);
  });

  historySelect.onchange = (e) => {
    const val = e.target.value;
    if (val !== "" && historicalVessels[val]) {
      const selected = historicalVessels[val];
      document.getElementById("vessel-name").value = selected.Name;
      document.getElementById("vessel-imo").value = selected.IMO;
      updateImoValidation();
      const typeSelect = document.getElementById("vessel-type-select");
      if (typeSelect) {
        typeSelect.value = selected.Type;
        onVesselTypeChanged(selected.Type);
      }
    }
  };
}

function populateVesselTypeDropdown() {
  const select = document.getElementById("vessel-type-select");
  const selectB = document.getElementById("vessel-b-type-select");
  if (!select) return;
  select.innerHTML = "";
  if (selectB) selectB.innerHTML = "";

  const sortedKeys = Object.keys(currentVesselSpecs).sort((a, b) => parseInt(a, 10) - parseInt(b, 10));

  sortedKeys.forEach((code) => {
    const item = currentVesselSpecs[code];
    const opt = document.createElement("option");
    opt.value = code;
    opt.textContent = `${item.label}`;
    if (code === "70") opt.selected = true;
    select.appendChild(opt);

    if (selectB) {
      const optB = document.createElement("option");
      optB.value = code;
      optB.textContent = `${item.label}`;
      if (code === "70") optB.selected = true;
      selectB.appendChild(optB);
    }
  });

  select.addEventListener("change", () => {
    onVesselTypeChanged(parseInt(select.value, 10));
  });

  onVesselTypeChanged(70);
  randomizeAllVesselFields();
  cloneVesselAToB();
}

function onVesselTypeChanged(typeCode) {
  const spec = currentVesselSpecs[typeCode] || {};
  const speed = spec.cruise_sog || 16.5;
  const speedInput = document.getElementById("desired-speed");
  const speedSlider = document.getElementById("speed-slider");
  const speedDisplay = document.getElementById("speed-display");
  if (speedInput) speedInput.value = speed;
  if (speedSlider) speedSlider.value = speed;
  if (speedDisplay) speedDisplay.textContent = `${speed} kts`;
  updateEstimatedHUD();
}

function randomizeAllVesselFields(preserveSpeed = false) {
  if (!window.AisClientEngine) return;
  const select = document.getElementById("vessel-type-select");
  const typeCode = select ? select.value : 70;
  const spec = (currentVesselSpecs && currentVesselSpecs[typeCode]) || {};

  const nameInput = document.getElementById("vessel-name");
  const imoInput = document.getElementById("vessel-imo");
  if (nameInput) nameInput.value = window.AisClientEngine.generateRandomName();
  if (imoInput) imoInput.value = window.AisClientEngine.generateRandomImo();

  const historySelect = document.getElementById("vessel-history-select");
  if (historySelect) historySelect.value = "";

  if (!preserveSpeed && spec.cruise_sog) {
    const speedInput = document.getElementById("desired-speed");
    const speedSlider = document.getElementById("speed-slider");
    const speedDisplay = document.getElementById("speed-display");
    if (speedInput) speedInput.value = spec.cruise_sog;
    if (speedSlider) speedSlider.value = spec.cruise_sog;
    if (speedDisplay) speedDisplay.textContent = `${spec.cruise_sog} kts`;
  }
  updateImoValidation();
  updateEstimatedHUD();
}

function randomizeSingleField(field) {
  if (!window.AisClientEngine) return;
  if (field === "imo") {
    const imoEl = document.getElementById("vessel-imo");
    if (imoEl) {
      imoEl.value = window.AisClientEngine.generateRandomImo();
      updateImoValidation();
    }
  }
  if (field === "name") {
    const nameEl = document.getElementById("vessel-name");
    if (nameEl) nameEl.value = window.AisClientEngine.generateRandomName();
  }
}

window.randomizeAllVesselFields = randomizeAllVesselFields;
window.randomizeSingleField = randomizeSingleField;

// ---------------------------------------------------------------------------
// Inline Validation
// ---------------------------------------------------------------------------

function updateImoValidation() {
  const imoEl = document.getElementById("vessel-imo");
  const badge = document.getElementById("imo-validation-badge");
  if (!imoEl || !badge || !window.AisClientEngine) return true;

  const res = window.AisClientEngine.validateImo(imoEl.value);
  badge.classList.toggle("valid", res.valid);
  badge.classList.toggle("invalid", !res.valid);
  badge.textContent = res.valid ? "Valid Checksum" : res.reason;
  return res.valid;
}

function validateDarkGapInputs() {
  const cb = document.getElementById("cb-anom-dark");
  const minEl = document.getElementById("dark-min-minutes");
  const maxEl = document.getElementById("dark-max-minutes");
  const errEl = document.getElementById("dark-gap-error");
  if (!errEl || !minEl || !maxEl) return true;

  if (!cb || !cb.checked) {
    errEl.classList.remove("visible");
    errEl.textContent = "";
    return true;
  }

  const minV = parseFloat(minEl.value);
  const maxV = parseFloat(maxEl.value);
  if (!Number.isFinite(minV) || !Number.isFinite(maxV) || minV < 1) {
    errEl.textContent = "Dark interval must be at least 1 minute.";
    errEl.classList.add("visible");
    return false;
  }
  if (minV > maxV) {
    errEl.textContent = `Min (${minV}m) cannot exceed Max (${maxV}m).`;
    errEl.classList.add("visible");
    return false;
  }
  errEl.classList.remove("visible");
  errEl.textContent = "";
  return true;
}

function validatePingGapInputs() {
  const minEl = document.getElementById("ping-min-s");
  const maxEl = document.getElementById("ping-max-s");
  const errEl = document.getElementById("ping-gap-error");
  if (!errEl || !minEl || !maxEl) return true;

  const minS = parseFloat(minEl.value);
  const maxS = parseFloat(maxEl.value);
  if (!Number.isFinite(minS) || !Number.isFinite(maxS) || minS < 5) {
    errEl.textContent = "Minimum ping interval must be >= 5 seconds.";
    errEl.classList.add("visible");
    return false;
  }
  if (minS > maxS) {
    errEl.textContent = `Min interval (${minS}s) cannot exceed Max (${maxS}s).`;
    errEl.classList.add("visible");
    return false;
  }
  errEl.classList.remove("visible");
  errEl.textContent = "";
  return true;
}

// ---------------------------------------------------------------------------
// Drawing Tools & Interactive Waypoint Management
// ---------------------------------------------------------------------------

function setDrawingMode(mode) {
  drawingMode = mode || "navigate";
  document.getElementById("btn-mode-navigate")?.classList.toggle("active", drawingMode === "navigate");
  document.getElementById("btn-mode-click")?.classList.toggle("active", drawingMode === "click");
  document.getElementById("btn-mode-freehand")?.classList.toggle("active", drawingMode === "freehand");
  const mapEl = document.getElementById("map");
  if (drawingMode === "freehand") {
    map.dragging.disable();
    if (mapEl) mapEl.style.cursor = "crosshair";
  } else if (drawingMode === "click") {
    isFreehandDrawing = false;
    freehandRawPoints = [];
    map.dragging.enable();
    if (mapEl) mapEl.style.cursor = "crosshair";
  } else {
    isFreehandDrawing = false;
    freehandRawPoints = [];
    map.dragging.enable();
    if (mapEl) mapEl.style.cursor = "";
  }
  updateHelperTip();
}

function updateHelperTip() {
  const tipEl = document.getElementById("helper-tip-text");
  if (!tipEl) return;
  const trackLabel =
    activeDrawTrack === "spoof"
      ? "Spoofed Route"
      : activeDrawTrack === "vesselB"
        ? "Vessel B Route"
        : "Actual Route";

  if (drawingMode === "freehand") {
    tipEl.textContent = `Freehand (${trackLabel}) — drag across water to draw`;
  } else if (drawingMode === "click") {
    tipEl.textContent = `Add Points (${trackLabel}) — click map to add, drag markers to adjust`;
  } else {
    tipEl.textContent = "Navigate Mode — pan, zoom & click ports";
  }
}

function getTrackArray(trackKey = activeDrawTrack) {
  if (trackKey === "spoof") return spoofWaypoints;
  if (trackKey === "vesselB") return vesselBWaypoints;
  return waypoints;
}

function getTrackPolyline(trackKey = activeDrawTrack) {
  if (trackKey === "spoof") return spoofRoutePolyline;
  if (trackKey === "vesselB") return vesselBRoutePolyline;
  return routePolyline;
}

function setActiveDrawTrack(trackKey) {
  activeDrawTrack = trackKey || "primary";
  document.querySelectorAll(".track-draw-btn").forEach((btn) => {
    const isMatch = btn.dataset.track === activeDrawTrack;
    btn.classList.toggle("active", isMatch);
    btn.style.borderColor = isMatch
      ? activeDrawTrack === "spoof"
        ? "#f43f5e"
        : activeDrawTrack === "vesselB"
          ? "#a855f7"
          : "#00e5ff"
      : "";
    btn.style.color = isMatch ? "#ffffff" : "";
  });

  const titleEl = document.getElementById("waypoints-section-title");
  if (titleEl) {
    if (activeDrawTrack === "spoof") {
      titleEl.textContent = "Waypoints (Spoofed Route)";
      titleEl.style.color = "#f43f5e";
    } else if (activeDrawTrack === "vesselB") {
      titleEl.textContent = "Waypoints (Vessel B Route)";
      titleEl.style.color = "#a855f7";
    } else {
      titleEl.textContent = "Waypoints (Actual / A)";
      titleEl.style.color = "var(--accent-cyan)";
    }
  }
  updateHelperTip();
  renderRoute();
}

function seedSecondaryTrack(trackKey) {
  const base = waypoints.length >= 2 ? waypoints : [[35.098, 129.04], [34.4, 129.65], [33.61, 130.4]];
  let seeded = null;

  if (window.SeaRouter && typeof window.SeaRouter.pickWaterSafeDetourPoint === "function" && typeof window.SeaRouter.routeThroughWaypoints === "function") {
    const startPt = base[0];
    const endPt = base[base.length - 1];
    const midPt = base[Math.floor(base.length / 2)];
    const nxtPt = base[Math.min(base.length - 1, Math.floor(base.length / 2) + 1)];
    const lat1 = (midPt[0] * Math.PI) / 180.0;
    const lat2 = (nxtPt[0] * Math.PI) / 180.0;
    const dLon = ((nxtPt[1] - midPt[1]) * Math.PI) / 180.0;
    const y = Math.sin(dLon) * Math.cos(lat2);
    const x = Math.cos(lat1) * Math.sin(lat2) - Math.sin(lat1) * Math.cos(lat2) * Math.cos(dLon);
    const brng = ((Math.atan2(y, x) * 180.0) / Math.PI + 360.0) % 360.0;
    const offsetNm = trackKey === "spoof" ? 18 : 24;
    const safeMid = window.SeaRouter.pickWaterSafeDetourPoint(midPt[0], midPt[1], brng, offsetNm, {
      restrictions: getActivePassageRestrictions()
    });
    const routed = window.SeaRouter.routeThroughWaypoints([startPt, safeMid, endPt], {
      restrictions: getActivePassageRestrictions()
    });
    if (routed.ok && routed.waypoints.length >= 2) {
      seeded = routed.waypoints;
    }
  }

  if (!seeded) {
    const dLat = trackKey === "spoof" ? 0.14 : -0.18;
    const dLon = trackKey === "spoof" ? 0.18 : -0.15;
    seeded = base.map((pt, i) => {
      if (trackKey === "spoof" && (i === 0 || i === base.length - 1) && base.length > 2) {
        return [pt[0] + dLat * 0.35, pt[1] + dLon * 0.35];
      }
      return [pt[0] + dLat, pt[1] + dLon];
    });
  }

  if (trackKey === "spoof") spoofWaypoints = seeded;
  else if (trackKey === "vesselB") vesselBWaypoints = seeded;
  setActiveDrawTrack(trackKey);
}

function snapManualRouteToSea() {
  if (!window.SeaRouter || typeof window.SeaRouter.routeThroughWaypoints !== "function") {
    showToast("Maritime sea-router module is not loaded.", "error");
    return;
  }
  const arr = getTrackArray();
  if (arr.length < 2) {
    showToast("Need at least 2 waypoints on the active track to snap to sea lanes.", "warn");
    return;
  }
  const res = window.SeaRouter.routeThroughWaypoints(arr, {
    restrictions: getActivePassageRestrictions()
  });
  if (!res.ok) {
    showToast(res.error || "Could not snap route onto sea lanes.", "error", 4500);
    return;
  }
  clearAllSimulationLayers();
  if (activeDrawTrack === "spoof") spoofWaypoints = res.waypoints;
  else if (activeDrawTrack === "vesselB") vesselBWaypoints = res.waypoints;
  else {
    waypoints = res.waypoints;
    currentRoutePassages = res.passages || [];
    renderPassageBadges(currentRoutePassages, "route-passages-row", false);
  }
  renderRoute();
  fitMapToTrack(res.waypoints);
  showToast(`Snapped track to navigable sea lanes: ${res.distanceNm.toLocaleString()} NM (${res.waypoints.length} vertices)`, "success", 3800);
}

function clearSpecificTrack(trackKey) {
  if (trackKey === "spoof") spoofWaypoints = [];
  else if (trackKey === "vesselB") vesselBWaypoints = [];
  renderRoute();
}

function cloneVesselAToB() {
  const nA = document.getElementById("vessel-name");
  const iA = document.getElementById("vessel-imo");
  const tA = document.getElementById("vessel-type-select");
  const nB = document.getElementById("vessel-b-name");
  const iB = document.getElementById("vessel-b-imo");
  const tB = document.getElementById("vessel-b-type-select");
  if (nB && nA) nB.value = nA.value;
  if (iB && iA) iB.value = iA.value;
  if (tB && tA) tB.value = tA.value;
}

function randomizeVesselB() {
  if (!window.AisClientEngine) return;
  const nB = document.getElementById("vessel-b-name");
  const iB = document.getElementById("vessel-b-imo");
  if (nB) nB.value = window.AisClientEngine.generateRandomName();
  if (iB) iB.value = window.AisClientEngine.generateRandomImo();
}

window.setActiveDrawTrack = setActiveDrawTrack;
window.seedSecondaryTrack = seedSecondaryTrack;
window.clearSpecificTrack = clearSpecificTrack;
window.cloneVesselAToB = cloneVesselAToB;
window.randomizeVesselB = randomizeVesselB;

function onMapClick(e) {
  if (drawingMode !== "click") return;
  addWaypoint([e.latlng.lat, e.latlng.lng]);
}

function addWaypoint(latlng, refresh = true) {
  getTrackArray().push(latlng);
  if (refresh) {
    clearAllSimulationLayers();
    renderRoute();
  }
}

function deleteWaypointAt(index) {
  const arr = getTrackArray();
  if (index >= 0 && index < arr.length) {
    arr.splice(index, 1);
    clearAllSimulationLayers();
    renderRoute();
  }
}

window.deleteWaypointAt = deleteWaypointAt;

function removeLastWaypoint() {
  const arr = getTrackArray();
  if (arr.length > 0) {
    arr.pop();
    clearAllSimulationLayers();
    renderRoute();
  }
}

function clearAllSimulationLayers() {
  stopPlayback(true);
  lastSimulatedResult = null;
  if (pingMarkersGroup) pingMarkersGroup.clearLayers();
  if (overlayGraphicsGroup) overlayGraphicsGroup.clearLayers();
  if (smoothedTrackPolyline) smoothedTrackPolyline.setLatLngs([]);
  const hudPings = document.getElementById("hud-pings");
  if (hudPings) hudPings.textContent = "0";
}

function clearRoute() {
  if (activeDrawTrack === "spoof") spoofWaypoints = [];
  else if (activeDrawTrack === "vesselB") vesselBWaypoints = [];
  else {
    waypoints = [];
    showAllVertices = false;
    currentRoutePassages = [];
    renderPassageBadges([], "route-passages-row", false);
    if (selectedPortsLayerGroup) selectedPortsLayerGroup.clearLayers();
  }
  clearAllSimulationLayers();
  renderRoute();
}

function renderSecondaryTrackMarkers(trackArr, poly, colorHex, labelPrefix, trackKey, endpointsOnly = false) {
  const displayCoords = window.AisClientEngine
    ? window.AisClientEngine.unwrapTrackForMap(trackArr)
    : trackArr;
  poly.setLatLngs(displayCoords);
  displayCoords.forEach((pt, idx) => {
    const isEndpt = idx === 0 || idx === displayCoords.length - 1;
    if (endpointsOnly && !isEndpt) return;
    const icon = L.divIcon({
      className: "",
      html: `<div style="width:12px;height:12px;border-radius:50%;background:${colorHex};border:2px solid #fff;box-shadow:0 0 8px ${colorHex};"></div>`,
      iconSize: [12, 12],
      iconAnchor: [6, 6]
    });
    const m = L.marker(pt, { icon, draggable: true }).addTo(map);
    m.on("drag", (e) => {
      trackArr[idx] = [e.latlng.lat, e.latlng.lng];
      poly.setLatLngs(window.AisClientEngine ? window.AisClientEngine.unwrapTrackForMap(trackArr) : trackArr);
      if (activeDrawTrack === trackKey) updateWaypointTable();
    });
    m.on("dragend", () => {
      clearAllSimulationLayers();
      renderRoute();
    });
    m.on("contextmenu", (e) => {
      L.DomEvent.stopPropagation(e);
      trackArr.splice(idx, 1);
      clearAllSimulationLayers();
      renderRoute();
    });
    const normLon = window.AisClientEngine ? window.AisClientEngine.normalizeLon(pt[1]) : pt[1];
    m.bindTooltip(`${labelPrefix} ${idx + 1}: ${pt[0].toFixed(3)}°, ${normLon.toFixed(3)}° (Right-click to delete)`);
    secondaryMarkers.push(m);
  });
}

function renderRoute() {
  waypointMarkers.forEach((m) => map.removeLayer(m));
  waypointMarkers = [];
  midpointMarkers.forEach((m) => map.removeLayer(m));
  midpointMarkers = [];
  secondaryMarkers.forEach((m) => map.removeLayer(m));
  secondaryMarkers = [];

  const displayWaypoints = window.AisClientEngine
    ? window.AisClientEngine.unwrapTrackForMap(waypoints)
    : waypoints;
  routePolyline.setLatLngs(displayWaypoints);

  const vertBtn = document.getElementById("btn-toggle-vertices");
  if (vertBtn) {
    if (displayWaypoints.length > 30) {
      vertBtn.style.display = "flex";
      vertBtn.innerHTML = showAllVertices
        ? `<span>Hide Intermediate Vertices (${displayWaypoints.length})</span>`
        : `<span>Edit All Vertices (${displayWaypoints.length})</span>`;
    } else {
      vertBtn.style.display = "none";
    }
  }

  const renderAllHandles = displayWaypoints.length <= 30 || showAllVertices;
  const showMidpoints = activeDrawTrack === "primary" && displayWaypoints.length <= 30;

  displayWaypoints.forEach((pt, idx) => {
    const isStart = idx === 0;
    const isEnd = idx === displayWaypoints.length - 1 && displayWaypoints.length > 1;
    if (!renderAllHandles && !isStart && !isEnd) return;

    let markerClass = displayWaypoints.length > 30 && !isStart && !isEnd
      ? "vertex-edit-dot"
      : "custom-wpt-marker";
    if (isStart) markerClass = "custom-wpt-marker start";
    else if (isEnd) markerClass = "custom-wpt-marker end";

    const sz = markerClass === "vertex-edit-dot" ? 8 : 14;
    const customIcon = L.divIcon({
      className: markerClass,
      iconSize: [sz, sz],
      iconAnchor: [sz / 2, sz / 2]
    });

    const marker = L.marker(pt, {
      icon: customIcon,
      draggable: true
    }).addTo(map);

    marker.on("drag", (e) => {
      waypoints[idx] = [e.latlng.lat, e.latlng.lng];
      routePolyline.setLatLngs(window.AisClientEngine ? window.AisClientEngine.unwrapTrackForMap(waypoints) : waypoints);
      updateEstimatedHUD();
      if (activeDrawTrack === "primary") updateWaypointTable();
    });

    marker.on("dragend", () => {
      clearAllSimulationLayers();
      renderRoute();
    });
    marker.on("contextmenu", (e) => {
      L.DomEvent.stopPropagation(e);
      waypoints.splice(idx, 1);
      clearAllSimulationLayers();
      renderRoute();
    });

    const normLon = window.AisClientEngine ? window.AisClientEngine.normalizeLon(pt[1]) : pt[1];
    marker.bindTooltip(`WPT ${idx + 1}: ${pt[0].toFixed(3)}°, ${normLon.toFixed(3)}° (Right-click to delete)`);
    waypointMarkers.push(marker);

    if (showMidpoints && idx < displayWaypoints.length - 1) {
      const nextPt = displayWaypoints[idx + 1];
      const midLat = (pt[0] + nextPt[0]) / 2.0;
      const midLon = (pt[1] + nextPt[1]) / 2.0;

      const midIcon = L.divIcon({
        className: "midpoint-node-icon",
        iconSize: [12, 12],
        iconAnchor: [6, 6]
      });

      const midMarker = L.marker([midLat, midLon], { icon: midIcon }).addTo(map);
      midMarker.bindTooltip("Click to insert waypoint");
      midMarker.on("click", (e) => {
        L.DomEvent.stopPropagation(e);
        waypoints.splice(idx + 1, 0, [midLat, midLon]);
        clearAllSimulationLayers();
        renderRoute();
      });
      midpointMarkers.push(midMarker);
    }
  });

  // Render Spoofed Route (#2) and Vessel B Route (#3) when active
  const spoofOn = document.getElementById("cb-anom-spoof")?.checked;
  if (spoofOn && spoofWaypoints.length) {
    renderSecondaryTrackMarkers(spoofWaypoints, spoofRoutePolyline, "#f43f5e", "SPOOF", "spoof", spoofWaypoints.length > 30 && !showAllVertices);
  } else if (spoofRoutePolyline) {
    spoofRoutePolyline.setLatLngs([]);
  }

  const identOn = document.getElementById("cb-anom-identity")?.checked;
  if (identOn && vesselBWaypoints.length) {
    renderSecondaryTrackMarkers(vesselBWaypoints, vesselBRoutePolyline, "#a855f7", "VESSEL B", "vesselB", vesselBWaypoints.length > 30 && !showAllVertices);
  } else if (vesselBRoutePolyline) {
    vesselBRoutePolyline.setLatLngs([]);
  }

  const spCnt = document.getElementById("spoof-wpt-count");
  if (spCnt) spCnt.textContent = `Spoofed: ${spoofWaypoints.length} pts`;
  const vbCnt = document.getElementById("vesselb-wpt-count");
  if (vbCnt) vbCnt.textContent = `Route B: ${vesselBWaypoints.length} pts`;

  const activeArr = getTrackArray();
  document.getElementById("waypoint-count-text").textContent = `${activeArr.length} waypoints`;
  document.getElementById("btn-simulate").disabled = waypoints.length < 2;

  updateWaypointTable();
  updateEstimatedHUD();
}

function updateWaypointTable() {
  const tbody = document.getElementById("wpt-table-body");
  if (!tbody) return;

  const activeArr = getTrackArray();
  if (activeArr.length === 0) {
    tbody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: var(--text-muted); padding: 12px;">Click map or run Auto-Route</td></tr>`;
    return;
  }

  tbody.innerHTML = "";
  const accentColor = activeDrawTrack === "spoof" ? "#f43f5e" : (activeDrawTrack === "vesselB" ? "#a855f7" : "var(--accent-cyan)");

  activeArr.forEach((pt, idx) => {
    let segNM = 0.0;
    let cogDeg = "--";

    if (idx > 0) {
      const prev = activeArr[idx - 1];
      const m = map.distance(prev, pt);
      segNM = m / 1852.0;

      const lat1 = (prev[0] * Math.PI) / 180.0;
      const lat2 = (pt[0] * Math.PI) / 180.0;
      const dLon = ((pt[1] - prev[1]) * Math.PI) / 180.0;
      const y = Math.sin(dLon) * Math.cos(lat2);
      const x = Math.cos(lat1) * Math.sin(lat2) - Math.sin(lat1) * Math.cos(lat2) * Math.cos(dLon);
      const b = ((Math.atan2(y, x) * 180.0) / Math.PI + 360.0) % 360.0;
      cogDeg = `${Math.round(b)}°`;
    }

    const dispLon = window.AisClientEngine ? window.AisClientEngine.normalizeLon(pt[1]) : pt[1];
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td style="color: ${accentColor}; font-weight: bold;">${idx + 1}</td>
      <td>${pt[0].toFixed(3)}°, ${dispLon.toFixed(3)}°</td>
      <td>${segNM > 0 ? segNM.toFixed(1) + " NM" : "Start"}</td>
      <td>${cogDeg}</td>
      <td>
        <button type="button" class="btn-del-wpt" onclick="deleteWaypointAt(${idx})" title="Delete node">
          <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
        </button>
      </td>
    `;
    tbody.appendChild(tr);
  });
}

// Zoom-Adaptive Freehand Drawing Event Handlers
function onMouseDownFreehand(e) {
  if (drawingMode !== "freehand" || e.button !== 0) return;
  isFreehandDrawing = true;
  freehandRawPoints = [];
  const latlng = map.mouseEventToLatLng(e);
  freehandRawPoints.push([latlng.lat, latlng.lng]);
}

function onMouseMoveFreehand(e) {
  if (!isFreehandDrawing) return;
  const latlng = map.mouseEventToLatLng(e);
  const lastPt = freehandRawPoints[freehandRawPoints.length - 1];
  const minMeters = Math.max(150, 400000 / Math.pow(2, map.getZoom()));
  if (!lastPt || map.distance(latlng, lastPt) > minMeters) {
    freehandRawPoints.push([latlng.lat, latlng.lng]);
    getTrackPolyline().setLatLngs(freehandRawPoints);
  }
}

function onMouseUpFreehand() {
  if (!isFreehandDrawing) return;
  isFreehandDrawing = false;
  if (freehandRawPoints.length >= 2) {
    const tolDeg = Math.max(0.001, 4.0 / Math.pow(2, map.getZoom()));
    const simplified = simplifyPath(freehandRawPoints, tolDeg).slice(0, 50);
    if (activeDrawTrack === "spoof") spoofWaypoints = simplified;
    else if (activeDrawTrack === "vesselB") vesselBWaypoints = simplified;
    else waypoints = simplified;
    clearAllSimulationLayers();
    renderRoute();
  }
  setDrawingMode("navigate");
}

function simplifyPath(points, tolerance) {
  if (points.length <= 2) return points;

  let dmax = 0;
  let index = 0;
  const p1 = points[0];
  const p2 = points[points.length - 1];

  for (let i = 1; i < points.length - 1; i++) {
    const d = perpendicularDistance(points[i], p1, p2);
    if (d > dmax) {
      index = i;
      dmax = d;
    }
  }

  if (dmax > tolerance) {
    const recResults1 = simplifyPath(points.slice(0, index + 1), tolerance);
    const recResults2 = simplifyPath(points.slice(index), tolerance);
    return recResults1.slice(0, -1).concat(recResults2);
  }
  return [p1, p2];
}

function perpendicularDistance(p, p1, p2) {
  const x = p[1], y = p[0];
  const x1 = p1[1], y1 = p1[0];
  const x2 = p2[1], y2 = p2[0];
  const numerator = Math.abs((y2 - y1) * x - (x2 - x1) * y + x2 * y1 - y2 * x1);
  const denominator = Math.sqrt(Math.pow(y2 - y1, 2) + Math.pow(x2 - x1, 2));
  return denominator === 0 ? 0 : numerator / denominator;
}

// ---------------------------------------------------------------------------
// Calculations, HUD, UTC Clock
// ---------------------------------------------------------------------------

function calculateTotalDistanceNM(coords) {
  if (!Array.isArray(coords) || coords.length < 2) return 0;
  let meters = 0;
  for (let i = 1; i < coords.length; i++) {
    meters += map.distance(coords[i - 1], coords[i]);
  }
  return meters / 1852.0;
}

function updateEstimatedHUD() {
  const singleLegNM = calculateTotalDistanceNM(waypoints);
  const parsedSpeed = parseFloat(document.getElementById("desired-speed")?.value);
  const speedKnots = Number.isFinite(parsedSpeed) && parsedSpeed > 0 ? parsedSpeed : 18.0;
  const parsedLegs = parseInt(document.getElementById("num-legs")?.value, 10);
  const numLegs = Number.isFinite(parsedLegs) && parsedLegs >= 1 ? parsedLegs : 1;
  const parsedDwell = parseFloat(document.getElementById("port-dwell-hours")?.value);
  const dwellHours = Number.isFinite(parsedDwell) && parsedDwell >= 0 ? parsedDwell : 5.0;

  const transitHoursPerLeg = speedKnots > 0 ? singleLegNM / speedKnots : 0;
  const totalTransitHours = transitHoursPerLeg * numLegs;
  const totalDwellHours = Math.max(0, numLegs - 1) * dwellHours;
  const grandTotalHours = totalTransitHours + totalDwellHours;
  const grandTotalNM = singleLegNM * numLegs;

  const hrInt = Math.floor(transitHoursPerLeg);
  const minInt = Math.round((transitHoursPerLeg - hrInt) * 60);

  document.getElementById("hud-dist").textContent = `${singleLegNM.toFixed(1)} NM`;
  document.getElementById("hud-time").textContent = waypoints.length >= 2 ? `${hrInt}h ${minInt}m` : "--:--";
  document.getElementById("hud-speed").textContent = `${speedKnots.toFixed(1)} kts`;

  const badge = document.getElementById("schedule-summary-badge");
  if (badge) {
    if (numLegs === 1) {
      badge.textContent = `1 Leg • ${hrInt}h ${minInt}m`;
    } else {
      const days = Math.floor(grandTotalHours / 24.0);
      const remHours = Math.round(grandTotalHours % 24.0);
      badge.textContent = `${numLegs} Legs • ${days}d ${remHours}h (~${Math.round(grandTotalNM)} NM)`;
    }
  }

  const btnText = document.getElementById("btn-simulate-text");
  if (btnText) {
    btnText.textContent =
      numLegs > 1
        ? `Generate ${numLegs}-Leg AIS (${Math.round(grandTotalNM)} NM)`
        : "Generate AIS Telemetry";
  }
}

function setUtcDefaultTimestamp() {
  const el = document.getElementById("ref-datetime");
  if (el) {
    el.value = new Date().toISOString().slice(0, 16);
  }
}

function parseUtcDatetimeLocal(val) {
  if (!val) return new Date().toISOString();
  const trimmed = String(val).trim();
  const isoStr = trimmed.length === 16 ? `${trimmed}:00Z` : (trimmed.endsWith("Z") ? trimmed : `${trimmed}Z`);
  const d = new Date(isoStr);
  return Number.isNaN(d.getTime()) ? new Date().toISOString() : d.toISOString();
}

function getSimSeedValue() {
  const raw = (document.getElementById("sim-seed")?.value || "").trim();
  if (!raw) return null;
  return /^-?\d+$/.test(raw) ? parseInt(raw, 10) : raw;
}

function getIncludeGroundTruth() {
  return Boolean(document.getElementById("cb-ground-truth")?.checked);
}

// ---------------------------------------------------------------------------
// Simulation Execution & Rendering (100% Client-Side)
// ---------------------------------------------------------------------------

function executeSimulation() {
  if (waypoints.length < 2) {
    showToast("Add or auto-route at least 2 waypoints before generating telemetry.", "warn");
    return;
  }

  if (!updateImoValidation()) {
    showToast("Enter a valid 7-digit IMO number (or click the dice icon).", "error");
    return;
  }

  if (!validatePingGapInputs() || !validateDarkGapInputs()) {
    showToast("Fix highlighted input validation errors before generating.", "error");
    return;
  }

  const spoofEnabled = document.getElementById("cb-anom-spoof")?.checked || false;
  if (spoofEnabled && spoofWaypoints.length < 2) {
    showToast("Coordinate Spoofing requires at least 2 spoofed waypoints (click 'Seed Offset' or draw Spoofed Route).", "warn", 5000);
    return;
  }

  const btn = document.getElementById("btn-simulate");
  if (!btn || !window.AisClientEngine) return;
  btn.disabled = true;

  try {
    const imo = (document.getElementById("vessel-imo")?.value || "").trim() || "IMO9382102";
    const vesselName = (document.getElementById("vessel-name")?.value || "").trim() || "PACIFIC GLORY 12";
    const vesselType = parseInt(document.getElementById("vessel-type-select")?.value, 10) || 60;
    const navStatus = parseInt(document.getElementById("nav-status-select")?.value, 10) || 0;

    const numLegs = parseInt(document.getElementById("num-legs")?.value, 10) || 1;
    const parsedDwell = parseFloat(document.getElementById("port-dwell-hours")?.value);
    const dwellHours = Number.isFinite(parsedDwell) && parsedDwell >= 0 ? parsedDwell : 5.0;
    const refTime = document.getElementById("ref-datetime")?.value;
    const desiredSpeed = parseFloat(document.getElementById("desired-speed")?.value) || 18.0;
    const allowOpenSea = document.getElementById("cb-open-seas")?.checked ?? true;
    const allowDropouts = document.getElementById("cb-dropouts")?.checked ?? true;
    const minPingS = parseFloat(document.getElementById("ping-min-s")?.value) || 20;
    const maxPingS = parseFloat(document.getElementById("ping-max-s")?.value) || 45;
    const customFilename = document.getElementById("custom-filename")?.value || "";

    let anomalyConfig = null;
    if (document.getElementById("cb-enable-anomaly")?.checked) {
      const targetLeg = parseInt(document.getElementById("anomaly-target-leg")?.value, 10) || 1;
      const anomType = document.getElementById("anomaly-type-select")?.value || "delay";
      const paramVal = parseFloat(document.getElementById("anomaly-param-value")?.value) || 3.0;
      anomalyConfig = {
        enabled: true,
        target_leg: targetLeg,
        anomaly_type: anomType,
        delay_hours: anomType === "delay" ? paramVal : 3.0,
        speed_multiplier: anomType === "slow_steaming" ? paramVal : 1.0,
        detour_nm: anomType === "spatial_detour" ? paramVal : 15.0
      };
    }

    const darkEnabled = document.getElementById("cb-anom-dark")?.checked || false;
    const identEnabled = document.getElementById("cb-anom-identity")?.checked || false;
    const detourEnabled = document.getElementById("cb-anom-detour")?.checked || false;

    const deceptiveConfig = {
      dark_gap: {
        enabled: darkEnabled,
        min_minutes: parseFloat(document.getElementById("dark-min-minutes")?.value) || 30,
        max_minutes: parseFloat(document.getElementById("dark-max-minutes")?.value) || 90
      },
      spoofing: {
        enabled: spoofEnabled,
        spoofed_waypoints: spoofWaypoints
      },
      identity: {
        enabled: identEnabled,
        mode: document.getElementById("identity-mode-select")?.value || "multiplex",
        vessel_b_waypoints: vesselBWaypoints,
        vessel_b_profile: {
          Name: (document.getElementById("vessel-b-name")?.value || "").trim() || vesselName,
          IMO: (document.getElementById("vessel-b-imo")?.value || "").trim() || imo,
          Type: parseInt(document.getElementById("vessel-b-type-select")?.value, 10) || vesselType,
          Status: parseInt(document.getElementById("vessel-b-status-select")?.value, 10) || 0,
          TypicalCruiseSpeed: parseFloat(document.getElementById("vessel-b-speed")?.value) || desiredSpeed
        }
      },
      off_corridor_detour: {
        enabled: detourEnabled,
        offset_nm: parseFloat(document.getElementById("detour-offset-nm")?.value) || 12,
        idle_minutes: parseFloat(document.getElementById("detour-idle-minutes")?.value) || 40
      }
    };

    const payload = {
      waypoints,
      vessel_profile: {
        Name: vesselName,
        IMO: imo,
        Type: vesselType,
        Status: navStatus,
        TypicalCruiseSpeed: desiredSpeed
      },
      num_legs: numLegs,
      port_dwell_hours: dwellHours,
      reference_time: parseUtcDatetimeLocal(refTime),
      desired_speed_knots: desiredSpeed,
      allow_open_sea_boost: allowOpenSea,
      anomaly_config: anomalyConfig,
      deceptive_config: deceptiveConfig,
      min_ping_gap_s: minPingS,
      max_ping_gap_s: maxPingS,
      max_dropout_gap_s: 600,
      dropout_probability: allowDropouts ? 0.03 : 0.0,
      seed: getSimSeedValue(),
      include_ground_truth: getIncludeGroundTruth(),
      custom_filename: customFilename
    };

    const result = window.AisClientEngine.simulateTrajectory(payload);
    window.AisClientEngine.saveRunToLocalStorage(result);
    loadVesselHistory();

    lastSimulatedResult = result;
    renderSimulationResults(result);
    initPlayback(result);

    if (result.stats.auto_thinned_interval) {
      showToast(
        `Long voyage auto-scaled ping gap to ${result.stats.effective_min_ping_s}–${result.stats.effective_max_ping_s}s (${result.stats.ping_count.toLocaleString()} pings).`,
        "warn",
        5000
      );
    } else {
      showToast(
        `Generated ${result.stats.ping_count.toLocaleString()} AIS pings (${result.stats.total_nm} NM). Use the playback bar below or open Table / Export.`,
        "success",
        4200
      );
    }
  } catch (err) {
    console.error("Simulation error:", err);
    showToast(`Simulation Error: ${err.message}`, "error", 5000);
  } finally {
    btn.disabled = false;
    btn.removeAttribute("disabled");
  }
}

function unwrapLonNear(lon, refLon) {
  let x = window.AisClientEngine ? window.AisClientEngine.normalizeLon(lon) : Number(lon);
  if (!Number.isFinite(refLon)) return x;
  while (x - refLon > 180.0) x -= 360.0;
  while (x - refLon < -180.0) x += 360.0;
  return x;
}

function unwrapTrackNearRef(latLonList, refLon) {
  if (!Array.isArray(latLonList) || latLonList.length === 0) return [];
  const out = [];
  let curRef = Number.isFinite(refLon)
    ? refLon
    : (window.AisClientEngine ? window.AisClientEngine.normalizeLon(latLonList[0][1]) : Number(latLonList[0][1]));
  for (let i = 0; i < latLonList.length; i++) {
    const lat = Number(latLonList[i][0]);
    const lon = unwrapLonNear(latLonList[i][1], curRef);
    out.push([lat, lon]);
    curRef = lon;
  }
  return out;
}

function findNearestUnwrappedLon(lat, lon, sourcePings, unwrappedCoords) {
  const normLon = window.AisClientEngine ? window.AisClientEngine.normalizeLon(lon) : Number(lon);
  if (!unwrappedCoords || unwrappedCoords.length === 0) return normLon;
  let bestD = Infinity;
  let bestLon = unwrappedCoords[0][1];
  const step = Math.max(1, Math.floor(sourcePings.length / 200));
  for (let i = 0; i < sourcePings.length; i += step) {
    const p = sourcePings[i];
    const pLon = window.AisClientEngine ? window.AisClientEngine.normalizeLon(p.LON) : p.LON;
    const d = Math.abs(p.LAT - lat) + Math.abs(pLon - normLon);
    if (d < bestD) {
      bestD = d;
      bestLon = unwrappedCoords[i][1];
    }
  }
  return unwrapLonNear(normLon, bestLon);
}

function renderSimulationResults(result) {
  const pings = result.pings;
  if (!pings || pings.length === 0) return;

  pingMarkersGroup.clearLayers();
  if (overlayGraphicsGroup) overlayGraphicsGroup.clearLayers();

  const ov = result.overlays || {};
  const refLonA = waypoints.length > 0
    ? (window.AisClientEngine ? window.AisClientEngine.normalizeLon(waypoints[0][1]) : waypoints[0][1])
    : undefined;

  const trackAPings = pings.filter((p) => p.VesselTrack !== "B");
  const trackBPings = pings.filter((p) => p.VesselTrack === "B");

  const unwrappedA = unwrapTrackNearRef(trackAPings.map((p) => [p.LAT, p.LON]), refLonA);
  trackAPings.forEach((p, idx) => { p._mapLon = unwrappedA[idx][1]; });
  smoothedTrackPolyline.setLatLngs(unwrappedA);

  if (trackBPings.length >= 2) {
    const unwrappedB = unwrapTrackNearRef(trackBPings.map((p) => [p.LAT, p.LON]), refLonA);
    trackBPings.forEach((p, idx) => { p._mapLon = unwrappedB[idx][1]; });
    if (overlayGraphicsGroup) {
      L.polyline(unwrappedB, {
        color: "#a855f7",
        weight: 3,
        opacity: 0.9
      }).bindTooltip("Vessel B Broadcast Track").addTo(overlayGraphicsGroup);
    }
  }

  if (ov.spoof_track && ov.spoof_track.length > 0 && ov.actual_track && ov.actual_track.length > 1) {
    const unwrappedActual = unwrapTrackNearRef(ov.actual_track, refLonA);
    let actualIdx = 0;
    trackAPings.forEach((p) => {
      if (p.ActualLAT != null && p.ActualLON != null) {
        while (actualIdx < unwrappedActual.length - 1 && Math.abs(unwrappedActual[actualIdx][0] - p.ActualLAT) > 0.01) {
          actualIdx++;
        }
        p._mapActualLon = findNearestUnwrappedLon(p.ActualLAT, p.ActualLON, trackAPings, unwrappedA);
      }
    });
    if (overlayGraphicsGroup) {
      L.polyline(unwrappedActual, {
        color: "#10b981",
        weight: 2.5,
        dashArray: "7, 5",
        opacity: 0.85
      }).bindTooltip("Actual Physical Hull Route (Unbroadcast)").addTo(overlayGraphicsGroup);
    }
  }

  if (ov.dark_segments && ov.dark_segments.length > 0 && overlayGraphicsGroup) {
    ov.dark_segments.forEach((seg) => {
      if (!Array.isArray(seg) || seg.length < 2) return;
      const startLon = findNearestUnwrappedLon(seg[0][0], seg[0][1], trackAPings, unwrappedA);
      const alignedSeg = unwrapTrackNearRef(seg, startLon);
      L.polyline(alignedSeg, {
        color: "#ef4444",
        weight: 3.5,
        dashArray: "4, 8",
        opacity: 0.95
      }).bindTooltip("Dark AIS Blackout Gap (Transponder Off)").addTo(overlayGraphicsGroup);
    });
  }

  if (ov.detour_point && overlayGraphicsGroup) {
    const detLon = findNearestUnwrappedLon(ov.detour_point[0], ov.detour_point[1], trackAPings, unwrappedA);
    const normDetLon = window.AisClientEngine ? window.AisClientEngine.normalizeLon(ov.detour_point[1]) : ov.detour_point[1];
    L.circleMarker([ov.detour_point[0], detLon], {
      radius: 11,
      color: "#f59e0b",
      fillColor: "#ef4444",
      fillOpacity: 0.35,
      weight: 2.5
    }).bindTooltip(`Off-Corridor IDLE Stop (${ov.detour_point[0].toFixed(3)}°, ${normDetLon.toFixed(3)}°)`).addTo(overlayGraphicsGroup);
  }

  // Render up to ~600 circle markers for crisp interactive tooltips (always keep anomalies + endpoints)
  const step = pings.length > 600 ? Math.ceil(pings.length / 600) : 1;
  pings.forEach((ping, idx) => {
    const isAnomaly = ping.IsAnomaly === true;
    if (idx !== 0 && idx !== pings.length - 1 && !isAnomaly && idx % step !== 0) return;

    const color = ping.VesselTrack === "B" ? "#a855f7" : getSogColor(ping.SOG);
    const plotLon = ping._mapLon != null ? ping._mapLon : ping.LON;
    const circle = L.circleMarker([ping.LAT, plotLon], {
      radius: isAnomaly ? 5.5 : (ping.Status === 5 ? 3 : 4),
      fillColor: isAnomaly ? (ping.AnomalyType === "GNSS_SPOOFING" ? "#f43f5e" : (ping.VesselTrack === "B" ? "#a855f7" : "#f59e0b")) : color,
      color: isAnomaly ? "#ef4444" : "#ffffff",
      weight: isAnomaly ? 2 : 1,
      opacity: 0.95,
      fillOpacity: isAnomaly ? 0.95 : 0.85
    });

    circle.bindTooltip(`
      <div style="font-family: monospace; font-size: 11px;">
        <strong>${escapeHtml(ping.Name)}</strong> (${escapeHtml(ping.IMO)})${ping.AnomalyType ? ` <span style="color:#f87171;">[${escapeHtml(ping.AnomalyType)}]</span>` : ""}<br/>
        Type: ${ping.Type} • Status: ${ping.Status}<br/>
        UTC: ${ping.DateTime}<br/>
        SOG: ${ping.SOG.toFixed(1)} kts | COG: ${ping.COG.toFixed(1)}° | HDG: ${ping.Heading.toFixed(0)}°<br/>
        LAT: ${ping.LAT.toFixed(4)} | LON: ${ping.LON.toFixed(4)}${ping.ping_id ? `<br/><span style="color:#94a3b8;">ID: ${escapeHtml(ping.ping_id)}</span>` : ""}
      </div>
    `);

    pingMarkersGroup.addLayer(circle);
  });

  document.getElementById("hud-dist").textContent = `${result.stats.total_nm} NM`;
  document.getElementById("hud-pings").textContent = `${result.stats.ping_count}`;
  document.getElementById("hud-speed").textContent = `${result.stats.avg_sog} kts`;
}

function getSogColor(sog) {
  if (sog < 1.0) return "#4fc3f7";
  if (sog < 8.0) return "#29b6f6";
  if (sog < 16.0) return "#00e676";
  if (sog < 22.0) return "#ffb300";
  return "#ff5252";
}

// ---------------------------------------------------------------------------
// Inline Interactive Playback Scrubber
// ---------------------------------------------------------------------------

function buildShipIcon(fillColor, strokeColor, headingDeg, dashed = false) {
  const dashAttr = dashed ? 'stroke-dasharray="3,2"' : "";
  const html = `
    <div class="pb-ship-rot" style="width:24px;height:24px;display:flex;align-items:center;justify-content:center;transform:rotate(${Math.round(headingDeg)}deg);">
      <svg width="20" height="20" viewBox="0 0 24 24">
        <polygon points="12,2 20,20 12,16 4,20" fill="${fillColor}" stroke="${strokeColor}" stroke-width="2" ${dashAttr}/>
      </svg>
    </div>
  `;
  return L.divIcon({
    className: "animated-vessel-icon",
    html,
    iconSize: [24, 24],
    iconAnchor: [12, 12]
  });
}

function updatePlaybackMarkerPose(marker, lat, lon, headingDeg) {
  marker.setLatLng([lat, lon]);
  const rotEl = marker.getElement()?.querySelector(".pb-ship-rot");
  if (rotEl) {
    rotEl.style.transform = `rotate(${Math.round(headingDeg)}deg)`;
  }
}

function initPlayback(result) {
  stopPlayback(false);
  pbPings = (result && result.pings) || [];
  if (pbPings.length === 0) return;

  pbIndex = 0;
  pbPlaying = false;
  const slider = document.getElementById("pb-slider");
  if (slider) {
    slider.min = "0";
    slider.max = String(Math.max(0, pbPings.length - 1));
    slider.value = "0";
  }

  const bar = document.getElementById("studio-playback-bar");
  if (bar) bar.style.display = "flex";

  updatePlayButtonIcon();
  renderPlaybackFrame(0);
}

function initPlaybackControls() {
  const playBtn = document.getElementById("pb-play-btn");
  const speedBtn = document.getElementById("pb-speed-btn");
  const slider = document.getElementById("pb-slider");
  const btnCsv = document.getElementById("pb-btn-csv");
  const btnGeojson = document.getElementById("pb-btn-geojson");
  const btnModal = document.getElementById("pb-btn-modal");
  const btnClose = document.getElementById("pb-btn-close");

  if (playBtn) playBtn.addEventListener("click", togglePlayback);
  if (speedBtn) {
    speedBtn.addEventListener("click", () => {
      pbSpeedIdx = (pbSpeedIdx + 1) % PLAYBACK_SPEEDS.length;
      speedBtn.textContent = `${PLAYBACK_SPEEDS[pbSpeedIdx]}x`;
    });
  }
  if (slider) {
    slider.addEventListener("input", (e) => {
      if (pbPlaying) pausePlayback();
      renderPlaybackFrame(parseInt(e.target.value, 10) || 0);
    });
  }
  if (btnCsv) {
    btnCsv.addEventListener("click", () => {
      if (lastSimulatedResult && window.AisClientEngine) {
        window.AisClientEngine.downloadCsvBlob(
          lastSimulatedResult.pings,
          lastSimulatedResult.csv_filename,
          getIncludeGroundTruth()
        );
        showToast(`Downloaded ${lastSimulatedResult.csv_filename}`, "success", 2500);
      }
    });
  }
  if (btnGeojson) {
    btnGeojson.addEventListener("click", () => {
      if (lastSimulatedResult && window.AisClientEngine) {
        window.AisClientEngine.downloadGeoJsonBlob(lastSimulatedResult, lastSimulatedResult.csv_filename);
        showToast("Downloaded GeoJSON track & pings.", "success", 2500);
      }
    });
  }
  if (btnModal) {
    btnModal.addEventListener("click", () => {
      if (lastSimulatedResult) showResultModal(lastSimulatedResult);
    });
  }
  if (btnClose) {
    btnClose.addEventListener("click", () => stopPlayback(true));
  }
}

function togglePlayback() {
  if (pbPings.length === 0) return;
  if (pbPlaying) pausePlayback();
  else startPlayback();
}

function startPlayback() {
  if (pbPings.length === 0) return;
  if (pbIndex >= pbPings.length - 1) pbIndex = 0;
  if (pbTimerId) clearInterval(pbTimerId);
  pbPlaying = true;
  pbLastTs = performance.now();
  pbAccum = 0;
  updatePlayButtonIcon();
  pbTimerId = setInterval(() => stepPlayback(performance.now()), 50);
}

function pausePlayback() {
  pbPlaying = false;
  if (pbTimerId) {
    clearInterval(pbTimerId);
    pbTimerId = null;
  }
  updatePlayButtonIcon();
}

function stopPlayback(hideBar = false) {
  pausePlayback();
  pbPings = [];
  pbIndex = 0;
  if (playbackLayerGroup) playbackLayerGroup.clearLayers();
  pbMarkerA = null;
  pbMarkerB = null;
  pbMarkerActual = null;
  if (hideBar) {
    const bar = document.getElementById("studio-playback-bar");
    if (bar) bar.style.display = "none";
  }
}

function stepPlayback(nowTs) {
  if (!pbPlaying) return;
  const dtSec = Math.min(0.15, Math.max(0.01, (nowTs - pbLastTs) / 1000.0));
  pbLastTs = nowTs;

  const pingsPerSec = 4 * PLAYBACK_SPEEDS[pbSpeedIdx];
  pbAccum += dtSec * pingsPerSec;

  if (pbAccum >= 1) {
    const advance = Math.floor(pbAccum);
    pbAccum -= advance;
    pbIndex = Math.min(pbPings.length - 1, pbIndex + advance);
    renderPlaybackFrame(pbIndex);
    if (pbIndex >= pbPings.length - 1) {
      pausePlayback();
    }
  }
}

function updatePlayButtonIcon() {
  const playBtn = document.getElementById("pb-play-btn");
  if (!playBtn) return;
  playBtn.innerHTML = pbPlaying
    ? '<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/></svg>'
    : '<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"/></svg>';
}

function findLatestPingBefore(idx, predicate) {
  for (let i = idx; i >= 0; i--) {
    if (predicate(pbPings[i])) return pbPings[i];
  }
  return null;
}

function renderPlaybackFrame(idx) {
  if (!pbPings || pbPings.length === 0) return;
  pbIndex = Math.max(0, Math.min(pbPings.length - 1, idx));
  const cur = pbPings[pbIndex];

  const slider = document.getElementById("pb-slider");
  if (slider) slider.value = String(pbIndex);

  const counterEl = document.getElementById("pb-counter");
  if (counterEl) counterEl.textContent = `${pbIndex + 1} / ${pbPings.length}`;

  // Vessel A marker
  const lastA = cur.VesselTrack !== "B" ? cur : findLatestPingBefore(pbIndex, (p) => p.VesselTrack !== "B");
  if (lastA && playbackLayerGroup) {
    const lonA = lastA._mapLon != null ? lastA._mapLon : lastA.LON;
    const hdgA = lastA.Heading || lastA.COG || 0;
    if (!pbMarkerA) {
      const iconA = buildShipIcon("#00e5ff", "#ffffff", hdgA, false);
      pbMarkerA = L.marker([lastA.LAT, lonA], { icon: iconA, zIndexOffset: 900 }).bindTooltip("Vessel A (Broadcast)").addTo(playbackLayerGroup);
    } else {
      updatePlaybackMarkerPose(pbMarkerA, lastA.LAT, lonA, hdgA);
    }
  }

  // Ghosted Physical Hull marker during GNSS Spoofing
  if (lastA && lastA.ActualLAT != null && lastA.ActualLON != null && playbackLayerGroup) {
    const lonActual = lastA._mapActualLon != null ? lastA._mapActualLon : lastA.ActualLON;
    const hdgActual = lastA.Heading || 0;
    if (!pbMarkerActual) {
      const iconActual = buildShipIcon("rgba(16,185,129,0.5)", "#10b981", hdgActual, true);
      pbMarkerActual = L.marker([lastA.ActualLAT, lonActual], { icon: iconActual, zIndexOffset: 850 }).bindTooltip("Actual Physical Hull (Unbroadcast)").addTo(playbackLayerGroup);
    } else {
      updatePlaybackMarkerPose(pbMarkerActual, lastA.ActualLAT, lonActual, hdgActual);
    }
  } else if (pbMarkerActual && playbackLayerGroup) {
    playbackLayerGroup.removeLayer(pbMarkerActual);
    pbMarkerActual = null;
  }

  // Vessel B marker when active
  const lastB = cur.VesselTrack === "B" ? cur : findLatestPingBefore(pbIndex, (p) => p.VesselTrack === "B");
  if (lastB && playbackLayerGroup) {
    const lonB = lastB._mapLon != null ? lastB._mapLon : lastB.LON;
    const hdgB = lastB.Heading || lastB.COG || 0;
    if (!pbMarkerB) {
      const iconB = buildShipIcon("#a855f7", "#ffffff", hdgB, false);
      pbMarkerB = L.marker([lastB.LAT, lonB], { icon: iconB, zIndexOffset: 880 }).bindTooltip("Vessel B").addTo(playbackLayerGroup);
    } else {
      updatePlaybackMarkerPose(pbMarkerB, lastB.LAT, lonB, hdgB);
    }
  } else if (pbMarkerB && playbackLayerGroup) {
    playbackLayerGroup.removeLayer(pbMarkerB);
    pbMarkerB = null;
  }

  const timeEl = document.getElementById("pb-time");
  const posEl = document.getElementById("pb-pos");
  const sogEl = document.getElementById("pb-sog");
  const hdgEl = document.getElementById("pb-hdg");
  const statusEl = document.getElementById("pb-status");

  if (timeEl) timeEl.textContent = cur.DateTime.slice(5, 19).replace("T", " ");
  if (posEl) posEl.textContent = `${cur.LAT.toFixed(3)}°, ${cur.LON.toFixed(3)}°`;
  if (sogEl) sogEl.textContent = `${cur.SOG.toFixed(1)} kts`;
  if (hdgEl) hdgEl.textContent = `${cur.COG.toFixed(1)}° / ${cur.Heading.toFixed(0)}°`;

  if (statusEl) {
    if (cur.AnomalyType) {
      statusEl.textContent = cur.AnomalyType;
      statusEl.className = "pb-status-pill anom";
    } else if (cur.Status === 5) {
      statusEl.textContent = "Moored";
      statusEl.className = "pb-status-pill";
    } else {
      statusEl.textContent = "Underway";
      statusEl.className = "pb-status-pill";
    }
  }
}

// ---------------------------------------------------------------------------
// Results & Export Modal
// ---------------------------------------------------------------------------

function toPythonLiteral(val, indent = 0) {
  const pad = " ".repeat(indent);
  const nextPad = " ".repeat(indent + 4);
  if (val === null || val === undefined) return "None";
  if (typeof val === "boolean") return val ? "True" : "False";
  if (typeof val === "number") return Number.isFinite(val) ? String(val) : "None";
  if (typeof val === "string") return JSON.stringify(val);
  if (Array.isArray(val)) {
    if (val.length === 0) return "[]";
    const allSimple = val.every((item) => typeof item !== "object" || item === null || (Array.isArray(item) && item.length <= 2 && item.every((x) => typeof x === "number")));
    if (allSimple && val.length <= 6) {
      return `[${val.map((item) => toPythonLiteral(item, 0)).join(", ")}]`;
    }
    return `[\n${val.map((item) => `${nextPad}${toPythonLiteral(item, indent + 4)}`).join(",\n")}\n${pad}]`;
  }
  if (typeof val === "object") {
    const entries = Object.entries(val).filter(([, v]) => v !== undefined);
    if (entries.length === 0) return "{}";
    return `{\n${entries.map(([k, v]) => `${nextPad}${JSON.stringify(k)}: ${toPythonLiteral(v, indent + 4)}`).join(",\n")}\n${pad}}`;
  }
  return String(val);
}

function generatePythonSdkSnippet(result) {
  const imo = (document.getElementById("vessel-imo")?.value || "").trim() || "IMO9382102";
  const vesselName = (document.getElementById("vessel-name")?.value || "").trim() || "PACIFIC GLORY 12";
  const vesselType = parseInt(document.getElementById("vessel-type-select")?.value, 10) || 70;
  const navStatus = parseInt(document.getElementById("nav-status-select")?.value, 10) || 0;
  const desiredSpeed = parseFloat(document.getElementById("desired-speed")?.value) || 18.0;
  const numLegs = parseInt(document.getElementById("num-legs")?.value, 10) || 1;
  const parsedDwell = parseFloat(document.getElementById("port-dwell-hours")?.value);
  const dwellHours = Number.isFinite(parsedDwell) && parsedDwell >= 0 ? parsedDwell : 5.0;
  const refTime = parseUtcDatetimeLocal(document.getElementById("ref-datetime")?.value);
  const minPingS = parseFloat(document.getElementById("ping-min-s")?.value) || 20;
  const maxPingS = parseFloat(document.getElementById("ping-max-s")?.value) || 45;
  const allowOpenSea = document.getElementById("cb-open-seas")?.checked ?? true;
  const allowDropouts = document.getElementById("cb-dropouts")?.checked ?? true;
  const seed = getSimSeedValue();
  const includeGroundTruth = getIncludeGroundTruth();

  const vesselProfile = {
    Name: vesselName,
    IMO: imo,
    Type: vesselType,
    Status: navStatus,
    TypicalCruiseSpeed: desiredSpeed
  };

  const deceptiveConfig = {};
  if (document.getElementById("cb-anom-dark")?.checked) {
    deceptiveConfig.dark_gap = {
      enabled: true,
      min_minutes: parseFloat(document.getElementById("dark-min-minutes")?.value) || 30,
      max_minutes: parseFloat(document.getElementById("dark-max-minutes")?.value) || 90
    };
  }
  if (document.getElementById("cb-anom-spoof")?.checked && spoofWaypoints.length >= 2) {
    deceptiveConfig.spoofing = {
      enabled: true,
      spoofed_waypoints: spoofWaypoints.map(([lat, lon]) => [Number(lat.toFixed(6)), Number(lon.toFixed(6))])
    };
  }
  if (document.getElementById("cb-anom-identity")?.checked) {
    deceptiveConfig.identity = {
      enabled: true,
      mode: document.getElementById("identity-mode-select")?.value || "multiplex",
      vessel_b_waypoints: vesselBWaypoints.map(([lat, lon]) => [Number(lat.toFixed(6)), Number(lon.toFixed(6))]),
      vessel_b_profile: {
        Name: (document.getElementById("vessel-b-name")?.value || "").trim() || vesselName,
        IMO: (document.getElementById("vessel-b-imo")?.value || "").trim() || imo,
        Type: parseInt(document.getElementById("vessel-b-type-select")?.value, 10) || vesselType,
        Status: parseInt(document.getElementById("vessel-b-status-select")?.value, 10) || 0,
        TypicalCruiseSpeed: parseFloat(document.getElementById("vessel-b-speed")?.value) || desiredSpeed
      }
    };
  }
  if (document.getElementById("cb-anom-detour")?.checked) {
    deceptiveConfig.off_corridor_detour = {
      enabled: true,
      offset_nm: parseFloat(document.getElementById("detour-offset-nm")?.value) || 12,
      idle_minutes: parseFloat(document.getElementById("detour-idle-minutes")?.value) || 40
    };
  }

  let anomalyConfig = null;
  if (document.getElementById("cb-enable-anomaly")?.checked) {
    const targetLeg = parseInt(document.getElementById("anomaly-target-leg")?.value, 10) || 1;
    const anomType = document.getElementById("anomaly-type-select")?.value || "delay";
    const paramVal = parseFloat(document.getElementById("anomaly-param-value")?.value) || 3.0;
    anomalyConfig = {
      enabled: true,
      target_leg: targetLeg,
      anomaly_type: anomType,
      delay_hours: anomType === "delay" ? paramVal : 3.0,
      speed_multiplier: anomType === "slow_steaming" ? paramVal : 1.0,
      detour_nm: anomType === "spatial_detour" ? paramVal : 15.0
    };
  }

  const lines = ["import route_studio as rs", ""];
  const usePortToPort = currentRouteTab === "global" && selectedOriginPort && selectedDestPort;
  const kwLines = [];

  if (usePortToPort) {
    const viaNames = viaPorts.map((v) => v.port).filter(Boolean).map((p) => p.name);
    const restrictions = getActivePassageRestrictions();
    if (viaNames.length > 0) {
      kwLines.push(`    via=${toPythonLiteral(viaNames)},`);
    }
    if (restrictions.length > 0) {
      kwLines.push(`    restrictions=${toPythonLiteral(restrictions)},`);
    }
  } else {
    const roundedWpts = waypoints.map(([lat, lon]) => [Number(lat.toFixed(6)), Number(lon.toFixed(6))]);
    lines.push(`waypoints = ${toPythonLiteral(roundedWpts, 0)}`);
    lines.push("");
  }

  kwLines.push(`    vessel_profile=${toPythonLiteral(vesselProfile, 4)},`);
  kwLines.push(`    desired_speed_knots=${desiredSpeed},`);
  kwLines.push(`    num_legs=${numLegs},`);
  kwLines.push(`    port_dwell_hours=${dwellHours},`);
  kwLines.push(`    reference_time=${toPythonLiteral(refTime)},`);
  kwLines.push(`    min_ping_gap_s=${minPingS},`);
  kwLines.push(`    max_ping_gap_s=${maxPingS},`);
  kwLines.push(`    allow_open_sea_boost=${toPythonLiteral(allowOpenSea)},`);
  kwLines.push(`    dropout_probability=${allowDropouts ? "0.03" : "0.0"},`);
  kwLines.push(`    seed=${toPythonLiteral(seed)},`);
  kwLines.push(`    include_ground_truth=${toPythonLiteral(includeGroundTruth)},`);

  if (Object.keys(deceptiveConfig).length > 0) {
    kwLines.push(`    deceptive_config=${toPythonLiteral(deceptiveConfig, 4)},`);
  }
  if (anomalyConfig) {
    kwLines.push(`    anomaly_config=${toPythonLiteral(anomalyConfig, 4)},`);
  }

  if (usePortToPort) {
    lines.push("result = rs.simulate_port_to_port(");
    lines.push(`    ${toPythonLiteral(selectedOriginPort.name)},`);
    lines.push(`    ${toPythonLiteral(selectedDestPort.name)},`);
  } else {
    lines.push("result = rs.simulate_trajectory(");
    lines.push("    waypoints=waypoints,");
  }
  lines.push(...kwLines);
  lines.push(")");
  lines.push("");
  lines.push(`csv_text = rs.pings_to_csv(result, include_ground_truth=${toPythonLiteral(includeGroundTruth)})`);
  const outName = (result && result.csv_filename) ? result.csv_filename : "ais_trajectory.csv";
  lines.push(`with open(${toPythonLiteral(outName)}, "w", encoding="utf-8", newline="") as f:`);
  lines.push("    f.write(csv_text)");
  lines.push(`print(f"Generated {result['stats']['ping_count']} pings ({result['stats']['total_nm']} NM)")`);

  return lines.join("\n");
}

function showResultModal(result) {
  document.getElementById("res-nm").textContent = `${result.stats.total_nm} NM`;
  document.getElementById("res-pings").textContent = `${result.stats.ping_count}`;
  document.getElementById("res-avg-sog").textContent = `${result.stats.avg_sog} kts`;
  document.getElementById("res-max-sog").textContent = `${result.stats.max_sog} kts`;
  document.getElementById("res-filename").textContent = result.csv_filename;

  const behaviors = (result.overlays && result.overlays.behaviors_applied) || [];
  renderPassageBadges(behaviors, "res-behaviors-row", true);

  document.getElementById("btn-download-csv").onclick = () => {
    if (window.AisClientEngine) {
      window.AisClientEngine.downloadCsvBlob(result.pings, result.csv_filename, getIncludeGroundTruth());
      showToast(`Downloaded ${result.csv_filename}`, "success", 2500);
    }
  };

  document.getElementById("btn-download-geojson").onclick = () => {
    if (window.AisClientEngine) {
      window.AisClientEngine.downloadGeoJsonBlob(result, result.csv_filename);
      showToast("Downloaded GeoJSON file.", "success", 2500);
    }
  };

  document.getElementById("btn-copy-csv").onclick = async () => {
    if (window.AisClientEngine) {
      const gt = getIncludeGroundTruth();
      const ok = await window.AisClientEngine.copyCsvToClipboard(result.pings, gt);
      showToast(ok ? `Copied ${gt ? "14-column" : "10-column"} CSV to clipboard.` : "Clipboard copy failed.", ok ? "success" : "error", 2500);
    }
  };

  const btnCopyPy = document.getElementById("btn-copy-python");
  if (btnCopyPy) {
    btnCopyPy.onclick = async () => {
      if (window.AisClientEngine) {
        const snippet = generatePythonSdkSnippet(result);
        const ok = await window.AisClientEngine.copyTextToClipboard(snippet);
        showToast(ok ? "Copied Python SDK snippet." : "Clipboard copy failed.", ok ? "success" : "error", 2500);
      }
    };
  }

  const filterEl = document.getElementById("res-table-filter");
  if (filterEl) {
    filterEl.value = "all";
    filterEl.onchange = () => renderModalSampleTable(result.pings, filterEl.value);
  }
  renderModalSampleTable(result.pings, "all");

  document.getElementById("results-modal").classList.add("show");
}

function renderModalSampleTable(pings, filterMode) {
  const tbody = document.getElementById("sample-tbody");
  if (!tbody) return;
  tbody.innerHTML = "";

  const filtered = filterMode === "anomaly" ? pings.filter((p) => p.IsAnomaly) : pings;
  const sample = filtered.slice(0, 20);

  if (sample.length === 0) {
    tbody.innerHTML = '<tr><td colspan="10" style="text-align:center;color:var(--text-muted);padding:14px;">No matching pings for this filter.</td></tr>';
    return;
  }

  sample.forEach((p) => {
    const tr = document.createElement("tr");
    const dt = p.DateTime || "";
    const sogVal = p.SOG != null ? parseFloat(p.SOG) : 0.0;
    const cogVal = p.COG != null ? `${parseFloat(p.COG).toFixed(1)}°` : "--";
    const hdgVal = p.Heading != null ? `${parseFloat(p.Heading).toFixed(0)}°` : "--";
    const latVal = p.LAT != null ? parseFloat(p.LAT).toFixed(4) : "--";
    const lonVal = p.LON != null ? parseFloat(p.LON).toFixed(4) : "--";

    tr.innerHTML = `
      <td>${dt.length > 19 ? dt.slice(0, 19).replace("T", " ") : dt}</td>
      <td>${latVal}</td>
      <td>${lonVal}</td>
      <td style="color: ${getSogColor(sogVal)}; font-weight: bold;">${sogVal.toFixed(1)}</td>
      <td>${cogVal}</td>
      <td>${hdgVal}</td>
      <td><strong>${escapeHtml(p.Name || "UNKNOWN")}</strong>${p.AnomalyType ? ` <span style="color:#fbbf24;font-size:10px;">[${escapeHtml(p.AnomalyType)}]</span>` : ""}</td>
      <td><code>${escapeHtml(p.IMO || "--")}</code></td>
      <td>${p.Type ?? "--"}</td>
      <td>${p.Status === 5 ? "5 (Moored)" : (p.Status ?? 0)}</td>
    `;
    tbody.appendChild(tr);
  });
}

function closeResultModal() {
  document.getElementById("results-modal")?.classList.remove("show");
  const btn = document.getElementById("btn-simulate");
  if (btn) {
    btn.disabled = false;
    btn.removeAttribute("disabled");
  }
}

function openHelpModal() {
  document.getElementById("help-modal")?.classList.add("show");
}

function closeHelpModal() {
  document.getElementById("help-modal")?.classList.remove("show");
}

window.closeResultModal = closeResultModal;
window.closeHelpModal = closeHelpModal;

// ---------------------------------------------------------------------------
// Scenario JSON Export / Import & Route File Import
// ---------------------------------------------------------------------------

function initWorkflowActions() {
  const btnImport = document.getElementById("btn-import-scenario");
  const fileInput = document.getElementById("scenario-file-input");
  const btnSave = document.getElementById("btn-save-scenario");
  const btnHelp = document.getElementById("btn-open-help");

  if (btnImport && fileInput) {
    btnImport.addEventListener("click", () => fileInput.click());
    fileInput.addEventListener("change", (e) => {
      const file = e.target.files && e.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => handleImportedText(String(reader.result || ""), file.name);
      reader.readAsText(file);
      fileInput.value = "";
    });
  }

  if (btnSave) btnSave.addEventListener("click", exportCurrentScenario);
  if (btnHelp) btnHelp.addEventListener("click", openHelpModal);

  const resultsModal = document.getElementById("results-modal");
  if (resultsModal) {
    resultsModal.addEventListener("click", (e) => {
      if (e.target === resultsModal) closeResultModal();
    });
  }
  const helpModal = document.getElementById("help-modal");
  if (helpModal) {
    helpModal.addEventListener("click", (e) => {
      if (e.target === helpModal) closeHelpModal();
    });
  }
}

function exportCurrentScenario() {
  if (!window.AisClientEngine) return;
  const scenario = {
    schema: "simsim-route-studio-v1",
    saved_at_utc: new Date().toISOString(),
    route_tab: currentRouteTab,
    corridor_key: currentCorridorKey,
    origin_port: selectedOriginPort,
    via_ports: viaPorts.map((v) => v.port).filter(Boolean),
    dest_port: selectedDestPort,
    show_world_ports: showWorldPorts,
    ports_size_filter: portsSizeFilter,
    waypoints,
    spoof_waypoints: spoofWaypoints,
    vessel_b_waypoints: vesselBWaypoints,
    passages: currentRoutePassages,
    vessel: {
      Name: document.getElementById("vessel-name")?.value || "",
      IMO: document.getElementById("vessel-imo")?.value || "",
      Type: document.getElementById("vessel-type-select")?.value || "70",
      Status: document.getElementById("nav-status-select")?.value || "0"
    },
    schedule: {
      num_legs: parseInt(document.getElementById("num-legs")?.value, 10) || 1,
      port_dwell_hours: parseFloat(document.getElementById("port-dwell-hours")?.value) || 5.0,
      departure_utc: document.getElementById("ref-datetime")?.value || "",
      cruise_speed_kts: parseFloat(document.getElementById("desired-speed")?.value) || 18.0,
      min_ping_s: parseFloat(document.getElementById("ping-min-s")?.value) || 20,
      max_ping_s: parseFloat(document.getElementById("ping-max-s")?.value) || 45,
      open_sea_boost: document.getElementById("cb-open-seas")?.checked ?? true,
      dropouts: document.getElementById("cb-dropouts")?.checked ?? true,
      seed: getSimSeedValue(),
      include_ground_truth: getIncludeGroundTruth(),
      custom_filename: document.getElementById("custom-filename")?.value || ""
    },
    anomalies: {
      dark_enabled: document.getElementById("cb-anom-dark")?.checked || false,
      dark_min: document.getElementById("dark-min-minutes")?.value || "30",
      dark_max: document.getElementById("dark-max-minutes")?.value || "90",
      spoof_enabled: document.getElementById("cb-anom-spoof")?.checked || false,
      identity_enabled: document.getElementById("cb-anom-identity")?.checked || false,
      identity_mode: document.getElementById("identity-mode-select")?.value || "multiplex",
      vessel_b_name: document.getElementById("vessel-b-name")?.value || "",
      vessel_b_imo: document.getElementById("vessel-b-imo")?.value || "",
      vessel_b_speed: document.getElementById("vessel-b-speed")?.value || "17.5",
      vessel_b_type: document.getElementById("vessel-b-type-select")?.value || "70",
      vessel_b_status: document.getElementById("vessel-b-status-select")?.value || "0",
      detour_enabled: document.getElementById("cb-anom-detour")?.checked || false,
      detour_offset_nm: document.getElementById("detour-offset-nm")?.value || "12",
      detour_idle_min: document.getElementById("detour-idle-minutes")?.value || "40",
      sched_enabled: document.getElementById("cb-enable-anomaly")?.checked || false,
      sched_leg: document.getElementById("anomaly-target-leg")?.value || "1",
      sched_type: document.getElementById("anomaly-type-select")?.value || "delay",
      sched_param: document.getElementById("anomaly-param-value")?.value || "3.0"
    }
  };

  const safeSlug = (scenario.vessel.Name || "scenario").replace(/[^a-zA-Z0-9]/g, "_").toLowerCase();
  window.AisClientEngine.downloadJsonBlob(scenario, `${safeSlug}.simsim.json`);
  showToast(`Saved scenario preset ${safeSlug}.simsim.json`, "success", 3000);
}

function handleImportedText(text, filename) {
  if (!window.AisClientEngine) return;
  try {
    const parsed = window.AisClientEngine.parseImportedRouteOrScenario(text, filename);
    clearAllSimulationLayers();

    if (parsed.kind === "scenario") {
      applyScenarioState(parsed.data);
      showToast(`Loaded scenario ${filename}`, "success", 3500);
    } else if (parsed.kind === "route") {
      if (activeDrawTrack === "spoof") spoofWaypoints = parsed.waypoints;
      else if (activeDrawTrack === "vesselB") vesselBWaypoints = parsed.waypoints;
      else waypoints = parsed.waypoints;

      if (parsed.vesselHint) {
        if (parsed.vesselHint.Name) document.getElementById("vessel-name").value = parsed.vesselHint.Name;
        if (parsed.vesselHint.IMO) document.getElementById("vessel-imo").value = parsed.vesselHint.IMO;
        if (parsed.vesselHint.Type && document.getElementById("vessel-type-select")) {
          document.getElementById("vessel-type-select").value = String(parsed.vesselHint.Type);
        }
        updateImoValidation();
      }
      const titleEl = document.getElementById("banner-corridor-title");
      if (titleEl) titleEl.textContent = parsed.label || "Imported Route";
      currentRoutePassages = ["Imported"];
      renderPassageBadges(currentRoutePassages, "route-passages-row", false);
      renderRoute();
      fitMapToTrack(parsed.waypoints);
      showToast(`Imported ${parsed.waypoints.length} waypoints from ${filename}`, "success", 3500);
    }
  } catch (err) {
    showToast(`Import failed: ${err.message}`, "error", 4500);
  }
}

function applyScenarioState(s) {
  setActiveDrawTrack("primary");
  if (s.route_tab) switchRouteTab(s.route_tab);
  if (s.corridor_key) {
    currentCorridorKey = s.corridor_key;
    const presetSel = document.getElementById("preset-select");
    if (presetSel) presetSel.value = s.corridor_key;
  }
  selectedOriginPort = s.origin_port || null;
  selectedDestPort = s.dest_port || null;
  viaPorts = Array.isArray(s.via_ports)
    ? s.via_ports.map((p) => ({ id: nextViaId++, port: p }))
    : [];
  renderViaPortRows();

  if (typeof s.show_world_ports === "boolean") {
    showWorldPorts = s.show_world_ports;
    const tBtn = document.getElementById("btn-toggle-ports");
    if (tBtn) {
      tBtn.classList.toggle("active", showWorldPorts);
      tBtn.setAttribute("aria-pressed", showWorldPorts ? "true" : "false");
    }
  }
  if (s.ports_size_filter) {
    portsSizeFilter = s.ports_size_filter;
    const fSel = document.getElementById("ports-size-filter");
    if (fSel) fSel.value = portsSizeFilter;
  }
  renderWorldPortsLayer();

  const oIn = document.getElementById("port-origin-input");
  const dIn = document.getElementById("port-dest-input");
  if (oIn) oIn.value = selectedOriginPort ? selectedOriginPort.label : "";
  if (dIn) dIn.value = selectedDestPort ? selectedDestPort.label : "";
  renderSelectedPortPins();

  waypoints = Array.isArray(s.waypoints) ? s.waypoints : [];
  spoofWaypoints = Array.isArray(s.spoof_waypoints) ? s.spoof_waypoints : [];
  vesselBWaypoints = Array.isArray(s.vessel_b_waypoints) ? s.vessel_b_waypoints : [];
  currentRoutePassages = Array.isArray(s.passages) ? s.passages : [];
  renderPassageBadges(currentRoutePassages, "route-passages-row", false);

  if (s.vessel) {
    if (s.vessel.Name) document.getElementById("vessel-name").value = s.vessel.Name;
    if (s.vessel.IMO) document.getElementById("vessel-imo").value = s.vessel.IMO;
    if (s.vessel.Type) document.getElementById("vessel-type-select").value = String(s.vessel.Type);
    if (s.vessel.Status !== undefined) document.getElementById("nav-status-select").value = String(s.vessel.Status);
  }

  if (s.schedule) {
    const legs = s.schedule.num_legs ?? 1;
    const dwell = s.schedule.port_dwell_hours ?? 5.0;
    const spd = s.schedule.cruise_speed_kts ?? 18.0;
    document.getElementById("num-legs").value = legs;
    document.getElementById("legs-slider").value = Math.min(40, legs);
    document.getElementById("legs-count-display").textContent = `${legs} ${legs === 1 ? "Leg" : "Legs"}`;
    document.getElementById("port-dwell-hours").value = dwell;
    document.getElementById("dwell-slider").value = Math.min(24, dwell);
    document.getElementById("dwell-display").textContent = `${parseFloat(dwell).toFixed(1)} hrs`;
    if (s.schedule.departure_utc) document.getElementById("ref-datetime").value = s.schedule.departure_utc;
    document.getElementById("desired-speed").value = spd;
    document.getElementById("speed-slider").value = spd;
    document.getElementById("speed-display").textContent = `${spd} kts`;
    document.getElementById("ping-min-s").value = s.schedule.min_ping_s ?? 20;
    document.getElementById("ping-max-s").value = s.schedule.max_ping_s ?? 45;
    document.getElementById("cb-open-seas").checked = s.schedule.open_sea_boost ?? true;
    document.getElementById("cb-dropouts").checked = s.schedule.dropouts ?? true;
    document.getElementById("custom-filename").value = s.schedule.custom_filename || "";
  }

  const seedEl = document.getElementById("sim-seed");
  if (seedEl) {
    const scSeed = s.schedule?.seed ?? s.seed;
    seedEl.value = scSeed !== undefined && scSeed !== null ? String(scSeed) : "";
  }
  const gtEl = document.getElementById("cb-ground-truth");
  if (gtEl) {
    gtEl.checked = Boolean(s.schedule?.include_ground_truth ?? s.include_ground_truth ?? false);
  }

  if (s.anomalies) {
    const a = s.anomalies;
    const setCb = (cbId, panelId, cardId, on) => {
      const cb = document.getElementById(cbId);
      const pan = document.getElementById(panelId);
      const card = document.getElementById(cardId);
      if (cb) cb.checked = Boolean(on);
      if (pan) pan.style.display = on ? "block" : "none";
      if (card) card.classList.toggle("active", Boolean(on));
    };
    document.getElementById("dark-min-minutes").value = a.dark_min ?? "30";
    document.getElementById("dark-max-minutes").value = a.dark_max ?? "90";
    setCb("cb-anom-dark", "panel-anom-dark", "card-anom-dark", a.dark_enabled);
    setCb("cb-anom-spoof", "panel-anom-spoof", "card-anom-spoof", a.spoof_enabled);
    document.getElementById("identity-mode-select").value = a.identity_mode || "multiplex";
    document.getElementById("vessel-b-name").value = a.vessel_b_name || "";
    document.getElementById("vessel-b-imo").value = a.vessel_b_imo || "";
    document.getElementById("vessel-b-speed").value = a.vessel_b_speed ?? "17.5";
    if (a.vessel_b_type) document.getElementById("vessel-b-type-select").value = String(a.vessel_b_type);
    if (a.vessel_b_status !== undefined) document.getElementById("vessel-b-status-select").value = String(a.vessel_b_status);
    setCb("cb-anom-identity", "panel-anom-identity", "card-anom-identity", a.identity_enabled);
    document.getElementById("detour-offset-nm").value = a.detour_offset_nm ?? "12";
    document.getElementById("detour-idle-minutes").value = a.detour_idle_min ?? "40";
    setCb("cb-anom-detour", "panel-anom-detour", "card-anom-detour", a.detour_enabled);
    document.getElementById("anomaly-target-leg").value = a.sched_leg ?? "1";
    document.getElementById("anomaly-type-select").value = a.sched_type || "delay";
    document.getElementById("anomaly-param-value").value = a.sched_param ?? "3.0";
    setCb("cb-enable-anomaly", "anomaly-options", "anomaly-card", a.sched_enabled);
  }

  const titleEl = document.getElementById("banner-corridor-title");
  if (titleEl && selectedOriginPort && selectedDestPort) {
    titleEl.textContent = `${selectedOriginPort.name} -> ${selectedDestPort.name}`;
  }

  updateImoValidation();
  validateDarkGapInputs();
  validatePingGapInputs();
  renderRoute();
  fitMapToTrack(waypoints);
}

// ---------------------------------------------------------------------------
// Form Controls & Keyboard Shortcuts
// ---------------------------------------------------------------------------

function initFormControls() {
  const slider = document.getElementById("speed-slider");
  const numInput = document.getElementById("desired-speed");
  const speedDisplay = document.getElementById("speed-display");

  slider?.addEventListener("input", (e) => {
    numInput.value = e.target.value;
    speedDisplay.textContent = `${e.target.value} kts`;
    updateEstimatedHUD();
  });
  numInput?.addEventListener("input", (e) => {
    const val = parseFloat(e.target.value);
    if (!Number.isFinite(val)) return;
    slider.value = e.target.value;
    speedDisplay.textContent = `${e.target.value} kts`;
    updateEstimatedHUD();
  });

  const legsSlider = document.getElementById("legs-slider");
  const legsInput = document.getElementById("num-legs");
  const legsDisplay = document.getElementById("legs-count-display");

  legsSlider?.addEventListener("input", (e) => {
    legsInput.value = e.target.value;
    legsDisplay.textContent = `${e.target.value} ${e.target.value === "1" ? "Leg" : "Legs"}`;
    updateEstimatedHUD();
  });
  legsInput?.addEventListener("input", (e) => {
    const val = parseInt(e.target.value, 10);
    if (!Number.isFinite(val) || val < 1) return;
    legsSlider.value = Math.min(40, val);
    legsDisplay.textContent = `${val} ${val === 1 ? "Leg" : "Legs"}`;
    updateEstimatedHUD();
  });

  const dwellSlider = document.getElementById("dwell-slider");
  const dwellInput = document.getElementById("port-dwell-hours");
  const dwellDisplay = document.getElementById("dwell-display");

  dwellSlider?.addEventListener("input", (e) => {
    dwellInput.value = e.target.value;
    dwellDisplay.textContent = `${parseFloat(e.target.value).toFixed(1)} hrs`;
    updateEstimatedHUD();
  });
  dwellInput?.addEventListener("input", (e) => {
    const val = parseFloat(e.target.value);
    if (!Number.isFinite(val) || val < 0) return;
    dwellSlider.value = Math.min(24, val);
    dwellDisplay.textContent = `${val.toFixed(1)} hrs`;
    updateEstimatedHUD();
  });

  // UTC "Now" reset button
  document.getElementById("btn-now-utc")?.addEventListener("click", () => {
    setUtcDefaultTimestamp();
    showToast("Departure set to current UTC time.", "info", 2000);
  });

  // Randomize seed button
  document.getElementById("btn-randomize-seed")?.addEventListener("click", () => {
    const seedEl = document.getElementById("sim-seed");
    if (seedEl) {
      seedEl.value = String(Math.floor(100000 + Math.random() * 900000));
    }
  });

  // Inline Validation Listeners
  document.getElementById("vessel-imo")?.addEventListener("input", updateImoValidation);
  document.getElementById("dark-min-minutes")?.addEventListener("input", validateDarkGapInputs);
  document.getElementById("dark-max-minutes")?.addEventListener("input", validateDarkGapInputs);
  document.getElementById("ping-min-s")?.addEventListener("input", () => {
    document.querySelectorAll(".preset-chip").forEach((c) => c.classList.remove("active"));
    validatePingGapInputs();
  });
  document.getElementById("ping-max-s")?.addEventListener("input", () => {
    document.querySelectorAll(".preset-chip").forEach((c) => c.classList.remove("active"));
    validatePingGapInputs();
  });

  // Ping Interval Preset Chips
  document.querySelectorAll(".preset-chip[data-min-s]").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.getElementById("ping-min-s").value = chip.dataset.minS;
      document.getElementById("ping-max-s").value = chip.dataset.maxS;
      document.querySelectorAll(".preset-chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      validatePingGapInputs();
    });
  });

  // Legacy Schedule Anomaly Controls
  const cbAnomaly = document.getElementById("cb-enable-anomaly");
  const anomOptions = document.getElementById("anomaly-options");
  const anomCard = document.getElementById("anomaly-card");
  const anomTypeSelect = document.getElementById("anomaly-type-select");
  const anomParamLabel = document.getElementById("anomaly-param-label");
  const anomParamInput = document.getElementById("anomaly-param-value");

  cbAnomaly?.addEventListener("change", () => {
    const active = cbAnomaly.checked;
    anomOptions.style.display = active ? "block" : "none";
    anomCard.classList.toggle("active", active);
  });

  anomTypeSelect?.addEventListener("change", (e) => {
    const val = e.target.value;
    if (val === "delay") {
      anomParamLabel.textContent = "Delay (Hours)";
      anomParamInput.value = "3.0";
      anomParamInput.step = "0.5";
    } else if (val === "slow_steaming") {
      anomParamLabel.textContent = "Speed Multiplier (0.2–0.95)";
      anomParamInput.value = "0.5";
      anomParamInput.step = "0.05";
    } else if (val === "spatial_detour") {
      anomParamLabel.textContent = "Detour Offset (NM)";
      anomParamInput.value = "15.0";
      anomParamInput.step = "1.0";
    }
  });

  document.getElementById("preset-select")?.addEventListener("change", (e) => {
    if (e.target.value) loadCorridor(e.target.value);
  });

  document.getElementById("btn-reverse-route")?.addEventListener("click", reverseRoute);

  const bindDeceptiveToggle = (cbId, panelId, cardId, onToggle) => {
    const cb = document.getElementById(cbId);
    const panel = document.getElementById(panelId);
    const card = document.getElementById(cardId);
    if (!cb || !panel) return;
    cb.addEventListener("change", () => {
      panel.style.display = cb.checked ? "block" : "none";
      if (card) card.classList.toggle("active", cb.checked);
      if (onToggle) onToggle(cb.checked);
      renderRoute();
    });
  };

  bindDeceptiveToggle("cb-anom-dark", "panel-anom-dark", "card-anom-dark", () => validateDarkGapInputs());
  bindDeceptiveToggle("cb-anom-spoof", "panel-anom-spoof", "card-anom-spoof", (checked) => {
    if (checked && spoofWaypoints.length === 0) {
      seedSecondaryTrack("spoof");
    } else if (!checked && activeDrawTrack === "spoof") {
      setActiveDrawTrack("primary");
    }
  });
  bindDeceptiveToggle("cb-anom-identity", "panel-anom-identity", "card-anom-identity", (checked) => {
    if (checked) {
      cloneVesselAToB();
      if (vesselBWaypoints.length === 0) seedSecondaryTrack("vesselB");
    } else if (!checked && activeDrawTrack === "vesselB") {
      setActiveDrawTrack("primary");
    }
  });
  bindDeceptiveToggle("cb-anom-detour", "panel-anom-detour", "card-anom-detour");
}

function initDrawingTools() {
  document.getElementById("btn-mode-navigate")?.addEventListener("click", () => setDrawingMode("navigate"));
  document.getElementById("btn-mode-click")?.addEventListener("click", () => setDrawingMode("click"));
  document.getElementById("btn-mode-freehand")?.addEventListener("click", () => setDrawingMode("freehand"));
  document.getElementById("btn-undo")?.addEventListener("click", removeLastWaypoint);
  document.getElementById("btn-snap-sea")?.addEventListener("click", snapManualRouteToSea);
  document.getElementById("btn-toggle-vertices")?.addEventListener("click", () => {
    showAllVertices = !showAllVertices;
    renderRoute();
  });
  document.getElementById("btn-clear")?.addEventListener("click", clearRoute);
  document.getElementById("btn-simulate")?.addEventListener("click", executeSimulation);
  setDrawingMode("navigate");
}

function initKeyboardShortcuts() {
  window.addEventListener("keydown", (e) => {
    const activeEl = document.activeElement;
    const tag = (activeEl && activeEl.tagName) || "";
    const isRangeInput = tag === "INPUT" && activeEl.type === "range";
    const inTextInput = ((tag === "INPUT" && !isRangeInput && activeEl.type !== "checkbox") || tag === "TEXTAREA" || tag === "SELECT");

    if (e.key === "Escape") {
      closeResultModal();
      closeHelpModal();
      document.getElementById("port-origin-list")?.classList.remove("open");
      document.getElementById("port-dest-list")?.classList.remove("open");
      document.getElementById("map-legend-panel")?.classList.remove("open");
      document.getElementById("btn-toggle-legend")?.classList.remove("active");
      if (drawingMode === "click" || drawingMode === "freehand" || isFreehandDrawing) {
        setDrawingMode("navigate");
      }
      return;
    }

    if (inTextInput) return;

    const resultsOpen = document.getElementById("results-modal")?.classList.contains("show");
    const helpOpen = document.getElementById("help-modal")?.classList.contains("show");

    if (e.key === "?" && !resultsOpen) {
      if (helpOpen) closeHelpModal();
      else openHelpModal();
      return;
    }

    if (resultsOpen || helpOpen) return;

    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      e.preventDefault();
      removeLastWaypoint();
    } else if (!e.ctrlKey && !e.metaKey && !e.altKey) {
      const k = e.key.toLowerCase();
      if (k === "v") {
        e.preventDefault();
        setDrawingMode("navigate");
      } else if (k === "p") {
        e.preventDefault();
        setDrawingMode("click");
      } else if (k === "f") {
        e.preventDefault();
        setDrawingMode("freehand");
      } else if (e.key === " ") {
        const bar = document.getElementById("studio-playback-bar");
        if (bar && bar.style.display !== "none") {
          e.preventDefault();
          togglePlayback();
        }
      }
    }
  });
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}
