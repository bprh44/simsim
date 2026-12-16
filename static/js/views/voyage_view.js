/**
 * Voyage Telemetry Cockpit View (Silver Tier) — Lean Core Spine
 *
 * - Vessel & stop-to-stop Voyage picker (VOY-01..N) via DataClient.fetchVoyagesPage()
 * - 4 Pure Silver KPI Cards: Distance (NM), Average Speed (kts),
 *   Prior Dwell (Xh YYm), Transit Duration (transit_duration_formatted + ping count)
 * - Interactive Leaflet map via MapConfig.createCompositeLayers() (Dark/Light/Voyager),
 *   H3 Res 8 transit cells (h3.cellToBoundary), Departure/Arrival IDLE polygons,
 *   playback controls + floating HDG/LAT/LON/H3 HUD, and dynamic Map Layer chips
 *   from AnalyticRegistry.getMapLayerModules()
 * - Scrollable Telemetry Stream table (Time UTC, Lat, Lon, SOG, COG/HDG, H3)
 *   with colliding Sticky Milestone Headers
 * - Dynamic Voyage Inspector Card slot from AnalyticRegistry.getInspectorCardModules()
 * - Explicit 4-state UI (loading, empty, permissionDenied, error with Retry)
 */
(function (window) {
  'use strict';

  var _rootEl = null;
  var _mounted = false;

  var _map = null;
  var _baseLayers = {};
  var _activeBasemap = 'dark';
  var _trackLine = null;
  var _pingMarkers = [];
  var _pingLayerGroup = null;
  var _h3GridLayerGroup = null;
  var _idleStopsLayerGroup = null;
  var _activeH3LayerGroup = null;
  var _vesselMarker = null;
  var _voyageBounds = null;

  // Dynamic plugin map layer state: { [moduleId]: { enabled: bool, layerGroup: L.LayerGroup } }
  var _pluginLayerState = Object.create(null);
  var _registryUnsub = null;

  var _speedOptions = [1, 2, 5, 10];
  var _speedIdx = 2; // Default 5x

  var _state = {
    filterImo: '',
    preferredVoyageId: null,
    vessels: [],
    voyages: [],
    activeVoyage: null,
    pings: [],
    playIndex: 0,
    isPlaying: false,
    playTimer: null,
    showH3Grid: true,
    showIdleStops: true,
    dropdownOpen: false
  };

  function escapeHtml(val) {
    if (val === null || val === undefined) return '';
    return String(val)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function formatNum(val, decimals, fallback) {
    var n = Number(val);
    if (val === null || val === undefined || val === '' || !isFinite(n)) {
      return fallback !== undefined ? fallback : '—';
    }
    return n.toFixed(decimals === undefined ? 1 : decimals);
  }

  function formatHours(hrs) {
    var n = Number(hrs);
    if (hrs === null || hrs === undefined || hrs === '' || !isFinite(n)) return '—';
    var totalMins = Math.max(0, Math.round(n * 60));
    var h = Math.floor(totalMins / 60);
    var m = totalMins % 60;
    return h + 'h ' + (m < 10 ? '0' + m : m) + 'm';
  }

  function formatUtcShort(ts) {
    if (!ts) return '—';
    var s = String(ts).replace('T', ' ').replace('Z', '');
    return s.length > 16 ? s.slice(0, 16) + ' UTC' : s + ' UTC';
  }

  function formatTimeOnly(ts) {
    if (!ts) return '—';
    var s = String(ts);
    var tIdx = s.indexOf('T');
    if (tIdx !== -1) {
      return s.slice(tIdx + 1).replace('Z', '').slice(0, 8);
    }
    return s;
  }

  function formatDateOnly(ts) {
    if (!ts) return 'Unknown Date';
    var s = String(ts);
    var tIdx = s.indexOf('T');
    return tIdx !== -1 ? s.slice(0, tIdx) : s.slice(0, 10);
  }

  function haversineNm(lat1, lon1, lat2, lon2) {
    var R = 3440.065;
    var toRad = Math.PI / 180;
    var dLat = (lat2 - lat1) * toRad;
    var dLon = (lon2 - lon1) * toRad;
    var a = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
      Math.cos(lat1 * toRad) * Math.cos(lat2 * toRad) *
      Math.sin(dLon / 2) * Math.sin(dLon / 2);
    return 2 * R * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }

  function getPingSog(p) {
    if (!p) return 0;
    var v = p.calc_sog_kts !== undefined && p.calc_sog_kts !== null ? Number(p.calc_sog_kts) : Number(p.SOG);
    return isFinite(v) ? v : 0;
  }

  function getPingHdg(p) {
    if (!p) return 0;
    var raw = p.calc_cog_deg !== undefined && p.calc_cog_deg !== null
      ? Number(p.calc_cog_deg)
      : (p.Heading !== undefined && p.Heading !== null ? Number(p.Heading) : Number(p.COG));
    return isFinite(raw) ? raw : 0;
  }

  function getPingH3(p) {
    if (!p) return '';
    if (p.h3_res8) return String(p.h3_res8);
    if (window.h3 && typeof window.h3.latLngToCell === 'function') {
      try {
        return window.h3.latLngToCell(Number(p.LAT), Number(p.LON), 8);
      } catch (e) {
        return '';
      }
    }
    return '';
  }

  function stopPlayback() {
    _state.isPlaying = false;
    if (_state.playTimer) {
      window.clearInterval(_state.playTimer);
      _state.playTimer = null;
    }
    var icon = _rootEl ? _rootEl.querySelector('#voyage-play-icon') : null;
    if (icon) icon.textContent = 'play_arrow';
  }

  function togglePlayback() {
    if (!_state.pings || _state.pings.length <= 1) return;
    if (_state.isPlaying) {
      stopPlayback();
      return;
    }
    if (_state.playIndex >= _state.pings.length - 1) {
      _state.playIndex = 0;
    }
    _state.isPlaying = true;
    var icon = _rootEl ? _rootEl.querySelector('#voyage-play-icon') : null;
    if (icon) icon.textContent = 'pause';

    var mult = _speedOptions[_speedIdx] || 5;
    var intervalMs = Math.max(45, Math.round(450 / mult));
    _state.playTimer = window.setInterval(function () {
      if (!_state.pings || _state.playIndex >= _state.pings.length - 1) {
        stopPlayback();
        return;
      }
      seekToIndex(_state.playIndex + 1, true);
    }, intervalMs);
  }

  function cycleSpeed() {
    _speedIdx = (_speedIdx + 1) % _speedOptions.length;
    var btn = _rootEl ? _rootEl.querySelector('#voyage-speed-btn') : null;
    if (btn) btn.textContent = 'Speed: ' + _speedOptions[_speedIdx] + 'x';
    if (_state.isPlaying) {
      stopPlayback();
      togglePlayback();
    }
  }

  function buildShellHtml() {
    return (
      '<div class="flex flex-col w-full">' +
        /* Top Subheader Strip */
        '<div class="bg-[#0D1117] border-b border-white/[0.07] px-5 py-3 flex flex-col gap-2.5">' +
          '<div class="flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.06] pb-2.5">' +
            '<div class="flex flex-wrap items-center gap-2">' +
              '<div class="flex items-center gap-2 px-2.5 py-1 rounded-lg bg-white/[0.05] border border-[#38bdf8]/40">' +
                '<span class="w-2 h-2 rounded-full bg-[#38bdf8]"></span>' +
                '<span class="font-bold text-sm tracking-wide text-white" id="voyage-vessel-name">—</span>' +
                '<span class="px-2 py-0.5 rounded bg-[#38bdf8]/15 text-[#38bdf8] text-[11px] font-bold font-mono border border-[#38bdf8]/30" id="voyage-status-badge">SILVER</span>' +
              '</div>' +
              '<div class="flex items-center gap-1.5 px-2 py-1 rounded-lg bg-white/[0.03] border border-white/10 text-xs font-mono text-slate-300">' +
                '<span class="text-slate-500">IMO</span>' +
                '<span class="text-white font-bold" id="voyage-vessel-imo">—</span>' +
              '</div>' +
              '<div class="flex items-center gap-1.5 px-2 py-1 rounded-lg bg-white/[0.03] border border-white/10 text-xs font-mono text-slate-300">' +
                '<span class="text-slate-500">MMSI</span>' +
                '<span class="text-white font-bold" id="voyage-vessel-mmsi">—</span>' +
              '</div>' +
            '</div>' +

            /* Vessel IMO Filter + Basemap Switcher (Zero-UI API Key Rule) */
            '<div class="flex flex-wrap items-center gap-2">' +
              '<div class="flex items-center gap-1.5">' +
                '<label for="voyage-vessel-filter" class="text-[11px] font-mono text-slate-400">Vessel:</label>' +
                '<select id="voyage-vessel-filter" class="cockpit-select font-mono text-xs min-w-[165px]">' +
                  '<option value="">All Vessels</option>' +
                '</select>' +
              '</div>' +
              '<div class="h-4 w-px bg-white/10"></div>' +
              '<div class="flex items-center gap-1 bg-white/[0.04] border border-white/10 rounded-lg p-0.5" id="voyage-basemap-switcher">' +
                '<button type="button" class="voyage-basemap-btn px-2 py-0.5 rounded text-[11px] font-mono bg-white/10 text-white cursor-pointer" data-theme="dark">Dark</button>' +
                '<button type="button" class="voyage-basemap-btn px-2 py-0.5 rounded text-[11px] font-mono text-slate-400 hover:text-white cursor-pointer" data-theme="light">Light</button>' +
                '<button type="button" class="voyage-basemap-btn px-2 py-0.5 rounded text-[11px] font-mono text-slate-400 hover:text-white cursor-pointer" data-theme="voyager">Voyager</button>' +
              '</div>' +
            '</div>' +
          '</div>' +

          /* Voyage Picker & Departure/Arrival Row */
          '<div class="flex flex-wrap items-center justify-between gap-3 text-xs font-mono">' +
            '<div class="flex flex-wrap items-center gap-2 relative z-30">' +
              '<span class="text-slate-400 text-[11px]">Voyage:</span>' +
              '<div class="relative">' +
                '<button id="voyage-dropdown-btn" type="button" class="flex items-center gap-2 text-slate-200 bg-white/[0.04] hover:bg-white/[0.08] hover:border-[#38bdf8]/50 px-2.5 py-1.5 rounded-lg border border-white/10 transition cursor-pointer text-xs font-mono select-none">' +
                  '<span id="voyage-active-tag" class="text-[#38bdf8] font-bold">VOY-01:</span>' +
                  '<span id="voyage-active-title" class="text-white font-medium">—</span>' +
                  '<span id="voyage-active-dist" class="text-slate-400 text-[11px] hidden md:inline"></span>' +
                  '<span class="material-symbols-outlined text-[16px] text-slate-400 ml-1" id="voyage-dropdown-chevron">expand_more</span>' +
                '</button>' +
                '<div id="voyage-dropdown-menu" class="hidden absolute left-0 top-full mt-1.5 w-96 max-h-96 overflow-y-auto bg-[#090B10]/95 backdrop-blur-md border border-white/15 rounded-xl shadow-2xl z-50 p-1.5 flex flex-col gap-1 text-xs font-mono"></div>' +
              '</div>' +
              '<span id="voyage-count-pill" class="text-[11px] text-slate-400 px-2 py-0.5 rounded bg-white/[0.03] border border-white/[0.06]">0 voyages</span>' +
            '</div>' +

            '<div class="flex flex-wrap items-center gap-2 shrink-0">' +
              '<div class="flex items-center gap-1.5 bg-white/[0.03] border border-white/10 px-2.5 py-1 rounded-lg text-slate-300">' +
                '<span class="text-slate-500 text-[11px]">Dep:</span>' +
                '<span class="text-white font-medium" id="voyage-dep-time">—</span>' +
              '</div>' +
              '<div class="flex items-center gap-1.5 bg-white/[0.03] border border-white/10 px-2.5 py-1 rounded-lg text-slate-300">' +
                '<span class="text-slate-500 text-[11px]">Arr:</span>' +
                '<span class="text-white font-medium" id="voyage-arr-time">—</span>' +
              '</div>' +
              '<div class="flex items-center gap-1.5 bg-white/[0.03] border border-white/10 px-2.5 py-1 rounded-lg text-[#38bdf8] font-semibold">' +
                '<span id="voyage-ping-count">0 Pings</span>' +
              '</div>' +
            '</div>' +
          '</div>' +
        '</div>' +

        /* 4-State Blocking Panel (for voyages list loading/empty/permissionDenied/error) */
        '<div id="voyage-list-state" class="hidden p-5"></div>' +

        /* Main Cockpit Body */
        '<div id="voyage-cockpit-body" class="flex flex-col w-full">' +
          /* 4 Pure Silver KPI Cards */
          '<div class="px-5 pt-4 pb-2 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">' +
            '<div class="tactical-glass-card p-3.5 rounded-xl flex flex-col justify-between">' +
              '<div class="font-mono text-[11px] text-slate-400 mb-1">Distance (NM)</div>' +
              '<div class="flex items-baseline gap-1.5 my-0.5">' +
                '<span id="voyage-kpi-dist" class="font-mono text-[22px] font-bold text-white leading-none">—</span>' +
                '<span class="font-mono text-xs text-slate-400">NM</span>' +
              '</div>' +
              '<div class="pt-1.5 mt-1.5 border-t border-white/[0.06] text-[10px] font-mono text-slate-400 flex justify-between">' +
                '<span id="voyage-kpi-dist-progress">Progress: 0%</span>' +
                '<span id="voyage-kpi-dist-remaining" class="text-[#38bdf8]">Remaining: —</span>' +
              '</div>' +
            '</div>' +

            '<div class="tactical-glass-card p-3.5 rounded-xl flex flex-col justify-between">' +
              '<div class="font-mono text-[11px] text-slate-400 mb-1">Average Speed (kts)</div>' +
              '<div class="flex items-baseline gap-1.5 my-0.5">' +
                '<span id="voyage-kpi-speed" class="font-mono text-[22px] font-bold text-[#38bdf8] leading-none">—</span>' +
                '<span class="font-mono text-xs text-slate-400">kts</span>' +
              '</div>' +
              '<div class="pt-1.5 mt-1.5 border-t border-white/[0.06] text-[10px] font-mono text-slate-400 flex justify-between">' +
                '<span id="voyage-kpi-speed-max">Max: — kts</span>' +
                '<span id="voyage-kpi-speed-live" class="text-slate-200">Live SOG: —</span>' +
              '</div>' +
            '</div>' +

            '<div class="tactical-glass-card p-3.5 rounded-xl flex flex-col justify-between">' +
              '<div class="font-mono text-[11px] text-slate-400 mb-1">Prior Dwell (Xh YYm)</div>' +
              '<div class="flex items-baseline gap-1.5 my-0.5">' +
                '<span id="voyage-kpi-dwell" class="font-mono text-[22px] font-bold text-amber-300 leading-none">—</span>' +
              '</div>' +
              '<div class="pt-1.5 mt-1.5 border-t border-white/[0.06] text-[10px] font-mono text-slate-400 flex justify-between gap-2">' +
                '<span id="voyage-kpi-dwell-origin" class="truncate">Origin: —</span>' +
                '<span id="voyage-kpi-dwell-h3" class="text-slate-300 shrink-0">—</span>' +
              '</div>' +
            '</div>' +

            '<div class="tactical-glass-card p-3.5 rounded-xl flex flex-col justify-between">' +
              '<div class="font-mono text-[11px] text-slate-400 mb-1">Transit Duration</div>' +
              '<div class="flex items-baseline gap-2 my-0.5">' +
                '<span id="voyage-kpi-duration" class="font-mono text-[22px] font-bold text-emerald-400 leading-none">—</span>' +
                '<span id="voyage-kpi-pings-pill" class="font-mono text-xs text-slate-300">— pings</span>' +
              '</div>' +
              '<div class="pt-1.5 mt-1.5 border-t border-white/[0.06] text-[10px] font-mono text-slate-400 flex justify-between">' +
                '<span id="voyage-kpi-duration-hrs">— hrs</span>' +
                '<span id="voyage-kpi-dest" class="text-slate-300 truncate max-w-[140px]">Dest: —</span>' +
              '</div>' +
            '</div>' +
          '</div>' +

          /* 7:5 Interactive Map + Telemetry Stream Table */
          '<div class="px-5 py-3 grid grid-cols-1 lg:grid-cols-12 gap-4">' +
            /* Left 7 cols: Map + Playback */
            '<div class="lg:col-span-7 flex flex-col tactical-glass-card rounded-2xl overflow-hidden min-h-[540px]">' +
              /* Map Layer Controls Bar (Top-Right Chips + Fit — zero overlap with HUD) */
              '<div class="px-3 py-2 bg-[#090B10]/95 border-b border-white/[0.08] flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono z-20">' +
                '<span class="text-[10px] uppercase tracking-wider text-slate-500">Map Layers</span>' +
                '<div class="flex flex-wrap items-center gap-1.5">' +
                  '<label class="flex items-center gap-1 cursor-pointer text-slate-300 hover:text-white">' +
                    '<input type="checkbox" id="voyage-toggle-h3" checked class="rounded bg-slate-800 text-[#38bdf8] focus:ring-0 w-3 h-3" />' +
                    '<span>H3 Grid</span>' +
                  '</label>' +
                  '<span class="text-white/20">|</span>' +
                  '<label class="flex items-center gap-1 cursor-pointer text-slate-300 hover:text-white">' +
                    '<input type="checkbox" id="voyage-toggle-idle" checked class="rounded bg-slate-800 text-amber-400 focus:ring-0 w-3 h-3" />' +
                    '<span>Idle Stops</span>' +
                  '</label>' +
                  '<span id="voyage-plugin-layer-chips" class="flex flex-wrap items-center gap-1.5"></span>' +
                  '<span class="text-white/20">|</span>' +
                  '<button type="button" id="voyage-btn-fit" class="px-2 py-0.5 rounded bg-white/[0.06] hover:bg-white/15 text-slate-200 text-[11px] cursor-pointer transition">Fit</button>' +
                '</div>' +
              '</div>' +

              /* Map Canvas + Floating HUD + Legend */
              '<div class="relative flex-1 min-h-[430px] flex flex-col">' +
                /* Floating HDG / LAT / LON / H3 HUD */
                '<div class="absolute top-3 left-3 z-[500] flex flex-wrap items-center gap-1.5 bg-[#090B10]/90 backdrop-blur-md px-2.5 py-1.5 rounded-xl border border-white/10 text-[11px] font-mono shadow-xl pointer-events-none max-w-[calc(100%-24px)]">' +
                  '<span>HDG: <strong id="voyage-hud-hdg" class="text-white">0°</strong></span>' +
                  '<span class="text-white/20">|</span>' +
                  '<span>LAT: <strong id="voyage-hud-lat" class="text-white">0.0000</strong></span>' +
                  '<span>LON: <strong id="voyage-hud-lon" class="text-white">0.0000</strong></span>' +
                  '<span class="text-white/20">|</span>' +
                  '<span class="text-slate-400">H3: <strong id="voyage-hud-h3" class="text-[#38bdf8]">—</strong></span>' +
                '</div>' +

                /* Map Legend */
                '<div class="absolute bottom-3 left-3 z-[500] flex flex-col gap-1 bg-[#090B10]/90 backdrop-blur-md p-2 rounded-xl border border-white/10 text-[10px] font-mono shadow-xl pointer-events-none">' +
                  '<div class="flex items-center gap-2"><span class="w-2.5 h-2.5 rounded-sm border border-amber-400/80 bg-amber-500/20 border-dashed"></span><span class="text-slate-300">Departure IDLE</span></div>' +
                  '<div class="flex items-center gap-2"><span class="w-2.5 h-2.5 rounded-sm border border-[#38bdf8] bg-[#0284c7]/30"></span><span class="text-[#38bdf8]">H3 Res 8 Transit</span></div>' +
                  '<div class="flex items-center gap-2"><span class="w-2.5 h-2.5 rounded-sm border border-emerald-400/80 bg-emerald-500/20 border-dashed"></span><span class="text-slate-300">Arrival IDLE</span></div>' +
                '</div>' +

                /* Leaflet Container */
                '<div id="voyage-leaflet-map" class="w-full flex-1 min-h-[430px]"></div>' +
              '</div>' +

              /* Playback Scrubber Bar */
              '<div class="p-3.5 bg-[#090B10]/95 backdrop-blur-md border-t border-white/[0.08] flex flex-col gap-2 z-20">' +
                '<div class="flex flex-wrap items-center justify-between gap-2 text-xs font-mono">' +
                  '<div class="flex items-center gap-2">' +
                    '<button type="button" id="voyage-play-btn" class="w-8 h-8 rounded-lg bg-[#1164AF] hover:bg-[#1772c6] text-white flex items-center justify-center cursor-pointer transition">' +
                      '<span class="material-symbols-outlined text-[18px]" id="voyage-play-icon">play_arrow</span>' +
                    '</button>' +
                    '<button type="button" id="voyage-speed-btn" class="px-2 py-1 rounded bg-white/[0.05] hover:bg-white/10 text-slate-300 text-[11px] font-mono cursor-pointer transition">Speed: 5x</button>' +
                    '<span class="text-slate-400 pl-1" id="voyage-step-info">Ping 0 / 0</span>' +
                  '</div>' +
                  '<div class="flex items-center gap-3 text-slate-300">' +
                    '<span>SOG: <strong class="text-[#38bdf8]" id="voyage-playback-sog">0.0 kts</strong></span>' +
                    '<span>Time: <strong class="text-white" id="voyage-playback-time">—</strong></span>' +
                  '</div>' +
                '</div>' +
                '<input type="range" id="voyage-playback-slider" min="0" max="0" value="0" class="cockpit-scrubber w-full cursor-pointer" />' +
              '</div>' +
            '</div>' +

            /* Right 5 cols: Telemetry Stream Table with Sticky Milestone Headers */
            '<div class="lg:col-span-5 flex flex-col tactical-glass-card rounded-2xl overflow-hidden max-h-[600px]">' +
              '<div class="px-3.5 py-2.5 bg-white/[0.02] border-b border-white/[0.08] flex items-center justify-between">' +
                '<span class="font-mono text-xs font-bold text-white">Telemetry Stream (Silver)</span>' +
                '<span class="font-mono text-[10px] text-slate-400" id="voyage-table-count-label">0 pings</span>' +
              '</div>' +

              '<div id="voyage-track-state" class="hidden p-4"></div>' +

              '<div class="overflow-y-auto overflow-x-hidden flex-1 font-mono text-[10.5px] telemetry-table-wrap" id="voyage-table-scroll">' +
                '<table class="w-full table-fixed text-left border-collapse">' +
                  '<thead class="telemetry-sticky-head text-slate-400 text-[10px] uppercase">' +
                    '<tr>' +
                      '<th class="px-2 w-[68px]">Time UTC</th>' +
                      '<th class="px-1.5 w-[58px]">Lat</th>' +
                      '<th class="px-1.5 w-[64px]">Lon</th>' +
                      '<th class="px-1.5 w-[44px] text-right">SOG</th>' +
                      '<th class="px-1.5 w-[62px] text-right">COG/HDG</th>' +
                      '<th class="px-2 text-right">H3</th>' +
                    '</tr>' +
                  '</thead>' +
                  '<tbody id="voyage-telemetry-tbody" class="divide-y divide-white/[0.04] text-slate-300"></tbody>' +
                '</table>' +
              '</div>' +

              '<div class="px-3 py-2 bg-[#090B10] border-t border-white/[0.08] text-[10px] font-mono text-slate-400 flex items-center justify-between">' +
                '<span>Bounds: <strong class="text-slate-300" id="voyage-stat-bbox">—</strong></span>' +
                '<span>Route: <strong class="text-white" id="voyage-stat-route">—</strong></span>' +
              '</div>' +
            '</div>' +
          '</div>' +

          /* Dynamic Voyage Inspector Card Slot (AnalyticRegistry.getInspectorCardModules) */
          '<div class="px-5 pb-5 pt-1">' +
            '<div class="flex items-center justify-between mb-2">' +
              '<div class="text-[11px] font-mono uppercase tracking-wider text-slate-400">Gold Analytic Inspector Slots</div>' +
            '</div>' +
            '<div id="voyage-inspector-slots" class="grid grid-cols-1 lg:grid-cols-2 gap-4"></div>' +
          '</div>' +
        '</div>' +
      '</div>'
    );
  }

  function renderStatePanel(targetEl, type, title, message, actions) {
    if (!targetEl) return;
    var panelCls = 'cockpit-state-panel';
    var iconName = 'hourglass_empty';
    var iconCls = 'text-[#38bdf8] cockpit-spin';

    if (type === 'permissionDenied') {
      panelCls += ' state-permission-denied';
      iconName = 'lock';
      iconCls = 'text-amber-400';
    } else if (type === 'error') {
      panelCls += ' state-error';
      iconName = 'error_outline';
      iconCls = 'text-rose-400';
    } else if (type === 'empty') {
      panelCls += ' state-empty';
      iconName = 'explore_off';
      iconCls = 'text-slate-400';
    }

    var btnsHtml = '';
    if (Array.isArray(actions) && actions.length > 0) {
      btnsHtml = '<div class="flex items-center gap-2 mt-2">' +
        actions.map(function (act, idx) {
          return '<button type="button" data-voy-action="' + idx + '" class="px-3 py-1.5 rounded-lg bg-white/[0.07] hover:bg-white/15 border border-white/15 text-xs font-mono text-white cursor-pointer transition">' +
            escapeHtml(act.label) +
          '</button>';
        }).join('') +
      '</div>';
    }

    targetEl.className = 'p-5';
    targetEl.innerHTML =
      '<div class="' + panelCls + '">' +
        '<span class="material-symbols-outlined text-[28px] ' + iconCls + '">' + iconName + '</span>' +
        '<div class="text-sm font-bold text-white">' + escapeHtml(title) + '</div>' +
        (message ? '<div class="text-xs text-slate-400 font-mono max-w-md">' + escapeHtml(message) + '</div>' : '') +
        btnsHtml +
      '</div>';

    if (Array.isArray(actions)) {
      actions.forEach(function (act, idx) {
        var btn = targetEl.querySelector('[data-voy-action="' + idx + '"]');
        if (btn && typeof act.onClick === 'function') {
          btn.addEventListener('click', act.onClick);
        }
      });
    }
  }

  function ensureMapInitialized() {
    if (_map || !window.L || !_rootEl) return;
    var mapEl = _rootEl.querySelector('#voyage-leaflet-map');
    if (!mapEl) return;

    _map = window.L.map(mapEl, {
      center: [34.4, 129.7],
      zoom: 7,
      zoomControl: false,
      attributionControl: true
    });
    window.L.control.zoom({ position: 'bottomright' }).addTo(_map);

    if (window.MapConfig && typeof window.MapConfig.createCompositeLayers === 'function') {
      _baseLayers = window.MapConfig.createCompositeLayers();
      if (_baseLayers[_activeBasemap]) {
        _baseLayers[_activeBasemap].addTo(_map);
      }
    }

    _h3GridLayerGroup = window.L.layerGroup().addTo(_map);
    _idleStopsLayerGroup = window.L.layerGroup().addTo(_map);
    _pingLayerGroup = window.L.layerGroup().addTo(_map);
    _activeH3LayerGroup = window.L.layerGroup().addTo(_map);
  }

  function setBasemap(themeKey) {
    if (!themeKey || !_baseLayers || !_map) return;
    if (_baseLayers[_activeBasemap] && _map.hasLayer(_baseLayers[_activeBasemap])) {
      _map.removeLayer(_baseLayers[_activeBasemap]);
    }
    _activeBasemap = themeKey;
    if (_baseLayers[_activeBasemap]) {
      _baseLayers[_activeBasemap].addTo(_map);
    }
    if (_rootEl) {
      var btns = _rootEl.querySelectorAll('.voyage-basemap-btn');
      for (var i = 0; i < btns.length; i++) {
        var b = btns[i];
        var isAct = b.getAttribute('data-theme') === themeKey;
        b.className = isAct
          ? 'voyage-basemap-btn px-2 py-0.5 rounded text-[11px] font-mono bg-white/10 text-white cursor-pointer'
          : 'voyage-basemap-btn px-2 py-0.5 rounded text-[11px] font-mono text-slate-400 hover:text-white cursor-pointer';
      }
    }
  }

  function renderPluginLayerChips() {
    if (!_rootEl || !window.AnalyticRegistry) return;
    var host = _rootEl.querySelector('#voyage-plugin-layer-chips');
    if (!host) return;

    var mods = window.AnalyticRegistry.getMapLayerModules();
    host.innerHTML = '';

    mods.forEach(function (mod) {
      if (!_pluginLayerState[mod.id]) {
        _pluginLayerState[mod.id] = {
          enabled: Boolean(mod.mapLayer && mod.mapLayer.defaultEnabled),
          layerGroup: window.L ? window.L.layerGroup() : null
        };
      }
      var st = _pluginLayerState[mod.id];

      var sep = document.createElement('span');
      sep.className = 'text-white/20';
      sep.textContent = '|';
      host.appendChild(sep);

      var btn = document.createElement('button');
      btn.type = 'button';
      btn.setAttribute('data-plugin-layer', mod.id);
      btn.className = st.enabled
        ? 'flex items-center gap-1.5 px-2 py-0.5 rounded bg-[#38bdf8]/20 border border-[#38bdf8]/50 text-white text-[11px] cursor-pointer transition'
        : 'flex items-center gap-1.5 px-2 py-0.5 rounded bg-white/[0.04] border border-white/10 text-slate-300 hover:text-white text-[11px] cursor-pointer transition';

      var dotColor = mod.accentColor || '#38bdf8';
      btn.innerHTML =
        '<span class="w-2 h-2 rounded-full" style="background:' + escapeHtml(dotColor) + ';"></span>' +
        '<span>' + escapeHtml((mod.mapLayer && mod.mapLayer.label) || mod.title) + '</span>';

      btn.addEventListener('click', function () {
        st.enabled = !st.enabled;
        renderPluginLayerChips();
        syncPluginMapLayers();
      });

      host.appendChild(btn);
    });
  }

  function syncPluginMapLayers() {
    if (!_map || !window.L || !window.AnalyticRegistry) return;
    var mods = window.AnalyticRegistry.getMapLayerModules();

    mods.forEach(function (mod) {
      if (!_pluginLayerState[mod.id]) {
        _pluginLayerState[mod.id] = {
          enabled: Boolean(mod.mapLayer && mod.mapLayer.defaultEnabled),
          layerGroup: window.L.layerGroup()
        };
      }
      var st = _pluginLayerState[mod.id];
      if (!st.layerGroup) {
        st.layerGroup = window.L.layerGroup();
      }

      if (st.enabled) {
        if (!_map.hasLayer(st.layerGroup)) {
          st.layerGroup.addTo(_map);
        }
        try {
          mod.mapLayer.render(st.layerGroup, {
            L: window.L,
            map: _map,
            voyage: _state.activeVoyage,
            pings: _state.pings
          });
        } catch (err) {
          if (window.console && console.error) {
            console.error('[VoyageView] plugin mapLayer error (' + mod.id + '):', err);
          }
        }
      } else {
        if (_map.hasLayer(st.layerGroup)) {
          _map.removeLayer(st.layerGroup);
        }
      }
    });
  }

  function renderInspectorSlots() {
    if (!_rootEl || !window.AnalyticRegistry) return;
    var container = _rootEl.querySelector('#voyage-inspector-slots');
    if (!container) return;

    var mods = window.AnalyticRegistry.getInspectorCardModules();
    container.innerHTML = '';

    if (mods.length === 0) {
      container.innerHTML =
        '<div class="tactical-glass-card p-4 rounded-xl text-xs font-mono text-slate-400">No Gold inspector modules registered.</div>';
      return;
    }

    mods.forEach(function (mod) {
      var slotDiv = document.createElement('div');
      slotDiv.setAttribute('data-inspector-module', mod.id);
      container.appendChild(slotDiv);
      try {
        mod.inspectorCard.render(slotDiv, {
          voyage: _state.activeVoyage,
          pings: _state.pings,
          imo: _state.filterImo
        });
      } catch (err) {
        slotDiv.innerHTML =
          '<div class="cockpit-state-panel state-error"><div class="text-xs font-mono text-rose-300">Inspector plugin error: ' +
          escapeHtml(err && err.message ? err.message : 'Unknown error') + '</div></div>';
      }
    });
  }

  function renderVoyageDropdown() {
    if (!_rootEl) return;
    var menu = _rootEl.querySelector('#voyage-dropdown-menu');
    var countPill = _rootEl.querySelector('#voyage-count-pill');
    if (countPill) {
      countPill.textContent = _state.voyages.length + (_state.voyages.length === 1 ? ' voyage' : ' voyages');
    }
    if (!menu) return;

    menu.innerHTML = '';
    _state.voyages.forEach(function (v) {
      var isAct = _state.activeVoyage &&
        _state.activeVoyage.voyage_id === v.voyage_id &&
        _state.activeVoyage.source_file === v.source_file;

      var badge = String(v.status_badge || 'SILVER').toUpperCase();
      var badgeCls = badge === 'DWELL'
        ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
        : 'bg-[#38bdf8]/15 text-[#38bdf8] border-[#38bdf8]/30';

      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = isAct
        ? 'w-full text-left px-2.5 py-2 rounded-lg bg-[#38bdf8]/15 border border-[#38bdf8]/40 text-white cursor-pointer transition'
        : 'w-full text-left px-2.5 py-2 rounded-lg bg-white/[0.02] hover:bg-white/[0.06] border border-transparent text-slate-300 cursor-pointer transition';

      btn.innerHTML =
        '<div class="flex items-center justify-between gap-2">' +
          '<span class="font-bold text-[#38bdf8]">' + escapeHtml(v.voyage_id) + '</span>' +
          '<span class="text-[10px] px-1.5 py-0.5 rounded border ' + badgeCls + '">' + escapeHtml(badge) + '</span>' +
        '</div>' +
        '<div class="text-[11px] text-white font-medium truncate mt-0.5">' +
          escapeHtml(v.origin_port || 'Origin') + ' \u2192 ' + escapeHtml(v.destination_port || 'Destination') +
        '</div>' +
        '<div class="flex items-center justify-between text-[10px] text-slate-400 mt-1">' +
          '<span>' + escapeHtml(v.vessel_name || v.imo || '') + '</span>' +
          '<span>' + formatNum(v.distance_nm, 1) + ' NM · Dwell ' + escapeHtml(v.prior_dwell_formatted || formatHours(v.prior_dwell_time_hrs)) + '</span>' +
        '</div>';

      btn.addEventListener('click', function () {
        closeDropdown();
        selectVoyage(v);
      });

      menu.appendChild(btn);
    });
  }

  function closeDropdown() {
    _state.dropdownOpen = false;
    var menu = _rootEl ? _rootEl.querySelector('#voyage-dropdown-menu') : null;
    if (menu) menu.classList.add('hidden');
  }

  function toggleDropdown() {
    _state.dropdownOpen = !_state.dropdownOpen;
    var menu = _rootEl ? _rootEl.querySelector('#voyage-dropdown-menu') : null;
    if (menu) {
      menu.classList.toggle('hidden', !_state.dropdownOpen);
    }
  }

  function updateHeaderAndKpis(v) {
    if (!_rootEl || !v) return;

    var setTxt = function (sel, val) {
      var el = _rootEl.querySelector(sel);
      if (el) el.textContent = val;
    };

    setTxt('#voyage-vessel-name', v.vessel_name || 'Unknown Vessel');
    setTxt('#voyage-status-badge', String(v.status_badge || 'SILVER').toUpperCase());
    setTxt('#voyage-vessel-imo', v.imo || '—');
    setTxt('#voyage-vessel-mmsi', v.mmsi || '—');

    setTxt('#voyage-active-tag', (v.voyage_id || 'VOY-01') + ':');
    setTxt('#voyage-active-title', (v.origin_port || 'Origin') + ' \u2192 ' + (v.destination_port || 'Destination'));
    setTxt('#voyage-active-dist', '(' + formatNum(v.distance_nm, 1) + ' NM)');

    setTxt('#voyage-dep-time', formatUtcShort(v.departure_utc || v.departure_str));
    setTxt('#voyage-arr-time', formatUtcShort(v.arrival_utc || v.arrival_str));
    setTxt('#voyage-ping-count', String(v.ping_count || 0) + ' Pings');

    // 4 Pure Silver KPI Cards
    setTxt('#voyage-kpi-dist', formatNum(v.distance_nm, 1));
    setTxt('#voyage-kpi-dist-progress', 'Progress: 0%');
    setTxt('#voyage-kpi-dist-remaining', 'Remaining: ' + formatNum(v.distance_nm, 1) + ' NM');

    setTxt('#voyage-kpi-speed', formatNum(v.average_speed_kts, 1));
    setTxt('#voyage-kpi-speed-max', 'Max: ' + formatNum(v.max_speed_kts, 1) + ' kts');
    setTxt('#voyage-kpi-speed-live', 'Live SOG: —');

    setTxt('#voyage-kpi-dwell', v.prior_dwell_formatted || formatHours(v.prior_dwell_time_hrs));
    setTxt('#voyage-kpi-dwell-origin', 'Origin: ' + (v.origin_port || '—'));
    setTxt('#voyage-kpi-dwell-h3', v.origin_h3_res8 || '—');

    setTxt('#voyage-kpi-duration', v.transit_duration_formatted || formatHours(v.transit_duration_hrs));
    setTxt('#voyage-kpi-pings-pill', String(v.ping_count || 0) + ' pings');
    setTxt('#voyage-kpi-duration-hrs', formatNum(v.transit_duration_hrs, 2) + ' hrs');
    setTxt('#voyage-kpi-dest', 'Dest: ' + (v.destination_port || '—'));
    setTxt('#voyage-stat-route', (v.origin_port || '—') + ' \u2192 ' + (v.destination_port || '—'));
  }

  function clearMapLayers() {
    if (!_map) return;
    if (_trackLine) {
      _map.removeLayer(_trackLine);
      _trackLine = null;
    }
    if (_vesselMarker) {
      _map.removeLayer(_vesselMarker);
      _vesselMarker = null;
    }
    _pingMarkers = [];
    if (_pingLayerGroup) _pingLayerGroup.clearLayers();
    if (_h3GridLayerGroup) _h3GridLayerGroup.clearLayers();
    if (_idleStopsLayerGroup) _idleStopsLayerGroup.clearLayers();
    if (_activeH3LayerGroup) _activeH3LayerGroup.clearLayers();
  }

  function renderMapTrack(pings, voyage) {
    ensureMapInitialized();
    clearMapLayers();
    if (!_map || !window.L || !Array.isArray(pings) || pings.length === 0) return;

    var latlngs = [];
    var uniqueH3Cells = Object.create(null);

    pings.forEach(function (p) {
      var lat = Number(p.LAT);
      var lon = Number(p.LON);
      if (isFinite(lat) && isFinite(lon)) {
        latlngs.push([lat, lon]);
      }
      var cell = getPingH3(p);
      if (cell) uniqueH3Cells[cell] = true;
    });

    if (latlngs.length === 0) return;

    // 1. Base Track Polyline
    _trackLine = window.L.polyline(latlngs, {
      color: '#38bdf8',
      weight: 3,
      opacity: 0.85
    }).addTo(_map);

    var allBoundsPts = latlngs.slice();

    // 2. H3 Res 8 Transit Cells via h3.cellToBoundary
    if (window.h3 && typeof window.h3.cellToBoundary === 'function') {
      Object.keys(uniqueH3Cells).forEach(function (cellId) {
        try {
          var boundary = window.h3.cellToBoundary(cellId);
          if (Array.isArray(boundary) && boundary.length > 0) {
            window.L.polygon(boundary, {
              color: '#38bdf8',
              weight: 1,
              opacity: 0.45,
              fillColor: '#0284c7',
              fillOpacity: 0.14
            }).bindTooltip('H3 Res 8: ' + cellId, { className: 'tactical-tooltip', sticky: true })
              .addTo(_h3GridLayerGroup);
            boundary.forEach(function (pt) { allBoundsPts.push(pt); });
          }
        } catch (e) {}
      });

      // 3. Departure & Arrival IDLE Polygons
      var firstIdleCell = (voyage && voyage.origin_h3_res8) || getPingH3(pings[0]);
      var lastIdleCell = (voyage && voyage.destination_h3_res8) || getPingH3(pings[pings.length - 1]);

      if (firstIdleCell) {
        try {
          var depBoundary = window.h3.cellToBoundary(firstIdleCell);
          window.L.polygon(depBoundary, {
            color: '#f59e0b',
            weight: 2.2,
            dashArray: '5, 4',
            fillColor: '#f59e0b',
            fillOpacity: 0.22
          }).bindTooltip('Departure IDLE: ' + ((voyage && voyage.origin_port) || firstIdleCell), { className: 'tactical-tooltip', sticky: true })
            .addTo(_idleStopsLayerGroup);
        } catch (e) {}
      }

      if (lastIdleCell) {
        try {
          var arrBoundary = window.h3.cellToBoundary(lastIdleCell);
          window.L.polygon(arrBoundary, {
            color: '#10b981',
            weight: 2.2,
            dashArray: '5, 4',
            fillColor: '#10b981',
            fillOpacity: 0.22
          }).bindTooltip('Arrival IDLE: ' + ((voyage && voyage.destination_port) || lastIdleCell), { className: 'tactical-tooltip', sticky: true })
            .addTo(_idleStopsLayerGroup);
        } catch (e) {}
      }
    }

    if (!_state.showH3Grid && _map.hasLayer(_h3GridLayerGroup)) {
      _map.removeLayer(_h3GridLayerGroup);
    } else if (_state.showH3Grid && !_map.hasLayer(_h3GridLayerGroup)) {
      _h3GridLayerGroup.addTo(_map);
    }

    if (!_state.showIdleStops && _map.hasLayer(_idleStopsLayerGroup)) {
      _map.removeLayer(_idleStopsLayerGroup);
    } else if (_state.showIdleStops && !_map.hasLayer(_idleStopsLayerGroup)) {
      _idleStopsLayerGroup.addTo(_map);
    }

    // 4. Ping Circle Markers
    pings.forEach(function (p, idx) {
      var lat = Number(p.LAT);
      var lon = Number(p.LON);
      if (!isFinite(lat) || !isFinite(lon)) return;
      var marker = window.L.circleMarker([lat, lon], {
        radius: 3.5,
        color: '#38bdf8',
        weight: 1.5,
        fillColor: '#090B10',
        fillOpacity: 0.9
      }).addTo(_pingLayerGroup);

      marker.on('click', function () {
        seekToIndex(idx, true);
      });
      _pingMarkers[idx] = marker;
    });

    // 5. Vessel Live Marker
    var p0 = pings[0];
    var hdg0 = getPingHdg(p0);
    var vesselIcon = window.L.divIcon({
      className: 'voyage-vessel-icon',
      html: '<div style="transform: rotate(' + hdg0 + 'deg); transition: transform 0.15s ease;">' +
              '<svg width="24" height="24" viewBox="0 0 24 24" fill="none">' +
                '<polygon points="12,2 20,20 12,16 4,20" fill="#38bdf8" stroke="#ffffff" stroke-width="2"/>' +
              '</svg>' +
            '</div>',
      iconSize: [24, 24],
      iconAnchor: [12, 12]
    });
    _vesselMarker = window.L.marker([Number(p0.LAT), Number(p0.LON)], { icon: vesselIcon }).addTo(_map);

    _voyageBounds = window.L.latLngBounds(allBoundsPts);
    _map.fitBounds(_voyageBounds, { padding: [36, 36], maxZoom: 13 });

    var bboxEl = _rootEl ? _rootEl.querySelector('#voyage-stat-bbox') : null;
    if (bboxEl && _voyageBounds) {
      bboxEl.textContent =
        _voyageBounds.getSouth().toFixed(2) + '°N–' + _voyageBounds.getNorth().toFixed(2) + '°N, ' +
        _voyageBounds.getWest().toFixed(2) + '°E–' + _voyageBounds.getEast().toFixed(2) + '°E';
    }
  }

  function renderTelemetryTable(pings, voyage) {
    if (!_rootEl) return;
    var tbody = _rootEl.querySelector('#voyage-telemetry-tbody');
    var countEl = _rootEl.querySelector('#voyage-table-count-label');
    if (!tbody) return;
    tbody.innerHTML = '';

    var origName = ((voyage && voyage.origin_port) || 'Origin Port').toUpperCase();
    var destName = ((voyage && voyage.destination_port) || 'Destination Port').toUpperCase();

    var limit = Math.min(pings.length, 500);
    if (countEl) {
      countEl.textContent = pings.length > limit
        ? 'Showing ' + limit + ' / ' + pings.length + ' pings'
        : pings.length + ' pings';
    }

    // Identify trailing idle block for Arrival IDLE milestone banner
    var trailingIdleStart = -1;
    for (var k = limit - 1; k >= 1; k--) {
      var pk = pings[k];
      var sk = getPingSog(pk);
      if (pk.is_idle === true || sk < 2.0) {
        trailingIdleStart = k;
      } else {
        break;
      }
    }

    var lastPhaseKey = null;

    for (var i = 0; i < limit; i++) {
      var p = pings[i];
      var spd = getPingSog(p);
      var hdg = getPingHdg(p);
      var h3Id = getPingH3(p);
      var datePart = formatDateOnly(p.DateTime);

      var phaseKey = 'TRANSIT-' + datePart;
      var phaseLabel = 'OPEN SEA TRANSIT \u2022 ' + origName + ' \u2192 ' + destName;
      var phaseBadge = 'ACTIVE VOYAGE';
      var badgeCls = 'bg-[#1164AF]/25 text-[#38bdf8] border-[#1164AF]/50';

      if (i === 0 && (p.is_idle === true || spd < 2.0)) {
        phaseKey = 'DEPARTURE-IDLE';
        phaseLabel = 'DEPARTURE IDLE / PORT DWELL \u2022 ' + origName + ' [' + (h3Id || '—') + ']';
        phaseBadge = 'DWELL / MOORED';
        badgeCls = 'bg-amber-500/15 text-amber-300 border-amber-400/35';
      } else if (trailingIdleStart !== -1 && i >= trailingIdleStart) {
        phaseKey = 'ARRIVAL-IDLE';
        phaseLabel = 'ARRIVAL IDLE FORMED \u2022 ' + destName + ' [' + (h3Id || '—') + ']';
        phaseBadge = 'BERTHED / ARRIVED';
        badgeCls = 'bg-emerald-500/15 text-emerald-300 border-emerald-400/35';
      }

      if (phaseKey !== lastPhaseKey) {
        lastPhaseKey = phaseKey;
        var bannerTr = document.createElement('tr');
        bannerTr.className = 'telemetry-milestone-row';
        bannerTr.innerHTML =
          '<td colspan="6" class="py-1.5 px-2.5 font-mono text-[10px] select-none max-w-0 overflow-hidden">' +
            '<div class="flex items-center justify-between gap-2 w-full min-w-0">' +
              '<div class="flex items-center gap-1.5 min-w-0 flex-1 overflow-hidden">' +
                '<span class="flex items-center gap-1 font-bold text-[#38bdf8] shrink-0">' +
                  '<span class="material-symbols-outlined text-[13px] text-[#38bdf8]">calendar_today</span>' +
                  escapeHtml(datePart) +
                '</span>' +
                '<span class="text-white/20 shrink-0">|</span>' +
                '<span class="text-slate-300 truncate min-w-0">' + escapeHtml(phaseLabel) + '</span>' +
              '</div>' +
              '<span class="text-[9px] font-bold tracking-wider uppercase px-1.5 py-0.5 rounded border ' + badgeCls + ' shrink-0">' + escapeHtml(phaseBadge) + '</span>' +
            '</div>' +
          '</td>';
        tbody.appendChild(bannerTr);
      }

      var tr = document.createElement('tr');
      tr.className = 'hover:bg-white/[0.04] cursor-pointer transition';
      tr.setAttribute('data-ping-idx', String(i));
      tr.innerHTML =
        '<td class="py-1.5 px-2 text-slate-200 font-semibold whitespace-nowrap">' + escapeHtml(formatTimeOnly(p.DateTime)) + '</td>' +
        '<td class="py-1.5 px-1.5 text-slate-300 whitespace-nowrap">' + formatNum(p.LAT, 4) + '</td>' +
        '<td class="py-1.5 px-1.5 text-slate-300 whitespace-nowrap">' + formatNum(p.LON, 4) + '</td>' +
        '<td class="py-1.5 px-1.5 text-right font-bold text-[#38bdf8] whitespace-nowrap">' + spd.toFixed(1) + '</td>' +
        '<td class="py-1.5 px-1.5 text-right text-white whitespace-nowrap">' + Math.round(hdg) + '°</td>' +
        '<td class="py-1.5 px-2 text-right text-slate-400 truncate">' + escapeHtml(h3Id ? h3Id.slice(0, 10) + '…' : '—') + '</td>';

      (function (idx) {
        tr.addEventListener('click', function () {
          seekToIndex(idx, true);
        });
      })(i);

      tbody.appendChild(tr);
    }
  }

  function seekToIndex(index, highlightRow) {
    if (!_state.pings || _state.pings.length === 0) return;
    var safeIdx = Math.max(0, Math.min(_state.pings.length - 1, Number(index) || 0));
    _state.playIndex = safeIdx;

    var p = _state.pings[safeIdx];
    var sog = getPingSog(p);
    var hdg = getPingHdg(p);
    var h3Id = getPingH3(p);

    if (_rootEl) {
      var slider = _rootEl.querySelector('#voyage-playback-slider');
      if (slider) slider.value = String(safeIdx);

      var setTxt = function (sel, val) {
        var el = _rootEl.querySelector(sel);
        if (el) el.textContent = val;
      };

      setTxt('#voyage-step-info', 'Ping ' + (safeIdx + 1) + ' / ' + _state.pings.length);
      setTxt('#voyage-playback-sog', sog.toFixed(1) + ' kts');
      setTxt('#voyage-playback-time', formatTimeOnly(p.DateTime) + ' UTC');
      setTxt('#voyage-hud-hdg', Math.round(hdg) + '° T');
      setTxt('#voyage-hud-lat', formatNum(p.LAT, 4));
      setTxt('#voyage-hud-lon', formatNum(p.LON, 4));
      setTxt('#voyage-hud-h3', h3Id || '—');
      setTxt('#voyage-kpi-speed-live', 'Live SOG: ' + sog.toFixed(1) + ' kts');

      // Update Distance progress from total voyage distance
      var totalDist = _state.activeVoyage ? Number(_state.activeVoyage.distance_nm || 0) : 0;
      if (totalDist > 0 && _state.pings.length > 1) {
        var covered = 0;
        for (var i = 1; i <= safeIdx; i++) {
          var prev = _state.pings[i - 1];
          var cur = _state.pings[i];
          var d = cur.delta_dist_nm !== undefined && cur.delta_dist_nm !== null
            ? Number(cur.delta_dist_nm)
            : haversineNm(Number(prev.LAT), Number(prev.LON), Number(cur.LAT), Number(cur.LON));
          if (isFinite(d) && d >= 0) covered += d;
        }
        var pct = Math.min(100, Math.round((covered / totalDist) * 100));
        var rem = Math.max(0, totalDist - covered);
        setTxt('#voyage-kpi-dist-progress', 'Progress: ' + pct + '%');
        setTxt('#voyage-kpi-dist-remaining', 'Remaining: ' + rem.toFixed(1) + ' NM');
      }

      if (highlightRow) {
        var prevRows = _rootEl.querySelectorAll('#voyage-telemetry-tbody tr.voyage-ping-active');
        for (var r = 0; r < prevRows.length; r++) {
          prevRows[r].classList.remove('voyage-ping-active');
        }
        var targetRow = _rootEl.querySelector('#voyage-telemetry-tbody tr[data-ping-idx="' + safeIdx + '"]');
        if (targetRow) {
          targetRow.classList.add('voyage-ping-active');
        }
      }
    }

    if (_vesselMarker && isFinite(Number(p.LAT)) && isFinite(Number(p.LON))) {
      _vesselMarker.setLatLng([Number(p.LAT), Number(p.LON)]);
      var el = _vesselMarker.getElement();
      if (el) {
        var inner = el.querySelector('div');
        if (inner) inner.style.transform = 'rotate(' + hdg + 'deg)';
      }
    }

    if (_activeH3LayerGroup && window.L && window.h3 && typeof window.h3.cellToBoundary === 'function') {
      _activeH3LayerGroup.clearLayers();
      if (h3Id) {
        try {
          var boundary = window.h3.cellToBoundary(h3Id);
          window.L.polygon(boundary, {
            color: '#fbbf24',
            weight: 3,
            fillColor: '#fbbf24',
            fillOpacity: 0.18,
            className: 'h3-active-cell'
          }).addTo(_activeH3LayerGroup);
        } catch (e) {}
      }
    }
  }

  function selectVoyage(voyage) {
    if (!voyage || !_rootEl) return;
    stopPlayback();
    _state.activeVoyage = voyage;

    if (window.WidgetHostContext) {
      window.WidgetHostContext.setParam('selectedVoyageId', voyage.voyage_id);
      window.WidgetHostContext.emitEvent('onVoyageSelected', {
        voyageId: voyage.voyage_id,
        imo: voyage.imo,
        voyage: voyage
      });
    }

    renderVoyageDropdown();
    updateHeaderAndKpis(voyage);
    renderInspectorSlots();

    var trackStateEl = _rootEl.querySelector('#voyage-track-state');
    var tableScrollEl = _rootEl.querySelector('#voyage-table-scroll');
    var slider = _rootEl.querySelector('#voyage-playback-slider');
    var playBtn = _rootEl.querySelector('#voyage-play-btn');

    if (slider) {
      slider.disabled = true;
      slider.max = '0';
      slider.value = '0';
    }
    if (playBtn) playBtn.disabled = true;
    if (tableScrollEl) tableScrollEl.classList.add('hidden');

    renderStatePanel(trackStateEl, 'loading', 'Loading Silver Track...', 'Fetching chronological AIS pings for ' + voyage.voyage_id + '.', []);

    if (!window.DataClient) {
      renderStatePanel(trackStateEl, 'error', 'DataClient Unavailable', 'window.DataClient is missing.', []);
      return Promise.resolve();
    }

    return window.DataClient.getVesselTrack(voyage.voyage_id, voyage.source_file, 5000).then(function (res) {
      if (res.status === 'permissionDenied') {
        _state.pings = [];
        clearMapLayers();
        renderStatePanel(trackStateEl, 'permissionDenied', 'Access Restricted', res.message || 'Permission denied for Silver track.', [
          { label: 'Retry', onClick: function () { selectVoyage(voyage); } }
        ]);
        return;
      }

      if (res.status === 'error') {
        _state.pings = [];
        clearMapLayers();
        renderStatePanel(trackStateEl, 'error', 'Failed to Load Track', res.message || 'Could not retrieve voyage pings.', [
          { label: 'Retry', onClick: function () { selectVoyage(voyage); } }
        ]);
        return;
      }

      var pings = Array.isArray(res.data) ? res.data : [];
      if (res.status === 'empty' || pings.length === 0) {
        _state.pings = [];
        clearMapLayers();
        renderStatePanel(trackStateEl, 'empty', 'No Telemetry Pings', 'No AIS pings were returned for this voyage.', [
          { label: 'Retry', onClick: function () { selectVoyage(voyage); } }
        ]);
        return;
      }

      if (trackStateEl) {
        trackStateEl.className = 'hidden';
        trackStateEl.innerHTML = '';
      }
      if (tableScrollEl) tableScrollEl.classList.remove('hidden');

      _state.pings = pings;
      if (slider) {
        slider.disabled = false;
        slider.max = String(Math.max(0, pings.length - 1));
        slider.value = '0';
      }
      if (playBtn) playBtn.disabled = false;

      renderMapTrack(pings, voyage);
      renderTelemetryTable(pings, voyage);
      seekToIndex(0, true);
      syncPluginMapLayers();
      renderInspectorSlots();
    });
  }

  function populateVesselDropdown(voyages) {
    if (!_rootEl) return;
    var select = _rootEl.querySelector('#voyage-vessel-filter');
    if (!select) return;

    var byImo = Object.create(null);
    if (Array.isArray(_state.vessels)) {
      _state.vessels.forEach(function (v) {
        if (v && v.imo) byImo[v.imo] = v.vessel || v.imo;
      });
    }
    if (Array.isArray(voyages)) {
      voyages.forEach(function (voy) {
        if (voy && voy.imo && !byImo[voy.imo]) {
          byImo[voy.imo] = voy.vessel_name || voy.imo;
        }
      });
    }
    if (_state.filterImo && !byImo[_state.filterImo]) {
      byImo[_state.filterImo] = _state.filterImo;
    }

    var imos = Object.keys(byImo).sort();
    select.innerHTML = '<option value="">All Vessels</option>' +
      imos.map(function (imo) {
        return '<option value="' + escapeHtml(imo) + '">' + escapeHtml(byImo[imo] + ' (' + imo + ')') + '</option>';
      }).join('');

    select.value = _state.filterImo || '';
  }

  function loadVoyages() {
    if (!_rootEl) return Promise.resolve();
    var listStateEl = _rootEl.querySelector('#voyage-list-state');
    var bodyEl = _rootEl.querySelector('#voyage-cockpit-body');

    if (!window.DataClient) {
      if (bodyEl) bodyEl.classList.add('hidden');
      renderStatePanel(listStateEl, 'error', 'DataClient Unavailable', 'window.DataClient is not loaded.', [
        { label: 'Retry', onClick: loadVoyages }
      ]);
      return Promise.resolve();
    }

    if (bodyEl) bodyEl.classList.add('hidden');
    renderStatePanel(listStateEl, 'loading', 'Loading Silver Voyages...', 'Querying stop-to-stop voyage ledger.', []);

    var fleetPromise = _state.vessels.length === 0
      ? window.DataClient.fetchFleetPage({ limit: 100, offset: 0 }).then(function (r) {
          if (r.status === 'ready' && r.data && Array.isArray(r.data.items)) {
            _state.vessels = r.data.items;
          }
        })
      : Promise.resolve();

    return Promise.all([
      fleetPromise,
      window.DataClient.fetchVoyagesPage({
        imo: _state.filterImo || undefined,
        limit: 200,
        offset: 0
      })
    ]).then(function (results) {
      var voyRes = results[1];

      if (voyRes.status === 'permissionDenied') {
        renderStatePanel(listStateEl, 'permissionDenied', 'Access Restricted', voyRes.message || 'Insufficient permissions to query Silver voyages.', [
          { label: 'Retry', onClick: loadVoyages }
        ]);
        return;
      }

      if (voyRes.status === 'error') {
        renderStatePanel(listStateEl, 'error', 'Failed to Load Voyages', voyRes.message || 'Could not retrieve Silver voyages.', [
          { label: 'Retry', onClick: loadVoyages }
        ]);
        return;
      }

      var items = (voyRes.data && Array.isArray(voyRes.data.items)) ? voyRes.data.items : [];
      populateVesselDropdown(items);

      if (voyRes.status === 'empty' || items.length === 0) {
        var actions = _state.filterImo
          ? [
              {
                label: 'Show All Vessels',
                onClick: function () {
                  _state.filterImo = '';
                  loadVoyages();
                }
              },
              { label: 'Retry', onClick: loadVoyages }
            ]
          : [{ label: 'Retry', onClick: loadVoyages }];

        renderStatePanel(
          listStateEl,
          'empty',
          'No Segmented Voyages Found',
          'No segmented voyages match the active filter.',
          actions
        );
        return;
      }

      if (listStateEl) {
        listStateEl.className = 'hidden';
        listStateEl.innerHTML = '';
      }
      if (bodyEl) bodyEl.classList.remove('hidden');

      _state.voyages = items;
      var target = items[0];
      if (_state.preferredVoyageId) {
        for (var i = 0; i < items.length; i++) {
          if (items[i].voyage_id === _state.preferredVoyageId) {
            target = items[i];
            break;
          }
        }
        _state.preferredVoyageId = null;
      }

      ensureMapInitialized();
      if (_map && _map.invalidateSize) {
        window.setTimeout(function () { _map.invalidateSize({ pan: false }); }, 40);
      }

      renderPluginLayerChips();
      return selectVoyage(target);
    });
  }

  function bindEvents() {
    if (!_rootEl) return;

    var vesselFilter = _rootEl.querySelector('#voyage-vessel-filter');
    if (vesselFilter) {
      vesselFilter.addEventListener('change', function () {
        _state.filterImo = vesselFilter.value || '';
        loadVoyages();
      });
    }

    var dropdownBtn = _rootEl.querySelector('#voyage-dropdown-btn');
    if (dropdownBtn) {
      dropdownBtn.addEventListener('click', function (ev) {
        ev.stopPropagation();
        toggleDropdown();
      });
    }

    window.document.addEventListener('click', function (ev) {
      if (!_state.dropdownOpen || !_rootEl) return;
      var menu = _rootEl.querySelector('#voyage-dropdown-menu');
      var btn = _rootEl.querySelector('#voyage-dropdown-btn');
      if (menu && btn && !menu.contains(ev.target) && !btn.contains(ev.target)) {
        closeDropdown();
      }
    });

    var basemapBtns = _rootEl.querySelectorAll('.voyage-basemap-btn');
    for (var i = 0; i < basemapBtns.length; i++) {
      (function (b) {
        b.addEventListener('click', function () {
          setBasemap(b.getAttribute('data-theme'));
        });
      })(basemapBtns[i]);
    }

    var h3Toggle = _rootEl.querySelector('#voyage-toggle-h3');
    if (h3Toggle) {
      h3Toggle.addEventListener('change', function () {
        _state.showH3Grid = h3Toggle.checked;
        if (_map && _h3GridLayerGroup) {
          if (_state.showH3Grid) _h3GridLayerGroup.addTo(_map);
          else _map.removeLayer(_h3GridLayerGroup);
        }
      });
    }

    var idleToggle = _rootEl.querySelector('#voyage-toggle-idle');
    if (idleToggle) {
      idleToggle.addEventListener('change', function () {
        _state.showIdleStops = idleToggle.checked;
        if (_map && _idleStopsLayerGroup) {
          if (_state.showIdleStops) _idleStopsLayerGroup.addTo(_map);
          else _map.removeLayer(_idleStopsLayerGroup);
        }
      });
    }

    var fitBtn = _rootEl.querySelector('#voyage-btn-fit');
    if (fitBtn) {
      fitBtn.addEventListener('click', function () {
        if (_map && _voyageBounds) {
          _map.fitBounds(_voyageBounds, { padding: [36, 36], maxZoom: 13 });
        }
      });
    }

    var playBtn = _rootEl.querySelector('#voyage-play-btn');
    if (playBtn) playBtn.addEventListener('click', togglePlayback);

    var speedBtn = _rootEl.querySelector('#voyage-speed-btn');
    if (speedBtn) speedBtn.addEventListener('click', cycleSpeed);

    var slider = _rootEl.querySelector('#voyage-playback-slider');
    if (slider) {
      slider.addEventListener('input', function () {
        stopPlayback();
        seekToIndex(Number(slider.value), true);
      });
    }

    if (!_registryUnsub && window.AnalyticRegistry && typeof window.AnalyticRegistry.onChange === 'function') {
      _registryUnsub = window.AnalyticRegistry.onChange(function () {
        renderPluginLayerChips();
        syncPluginMapLayers();
        renderInspectorSlots();
      });
    }
  }

  function mount(container) {
    _rootEl = container;
    if (!_rootEl) return;
    _rootEl.innerHTML = buildShellHtml();
    bindEvents();
    _mounted = true;
  }

  function activate(opts) {
    if (!_mounted && _rootEl) {
      mount(_rootEl);
    }
    var o = opts || {};
    var needsReload = _state.voyages.length === 0;
    if (o.imo !== undefined && o.imo !== _state.filterImo) {
      _state.filterImo = o.imo || '';
      needsReload = true;
    }
    if (o.voyageId) {
      _state.preferredVoyageId = o.voyageId;
      needsReload = true;
    }

    if (needsReload) {
      return loadVoyages();
    }

    if (_map && _map.invalidateSize) {
      window.setTimeout(function () { _map.invalidateSize({ pan: false }); }, 40);
    }
    return Promise.resolve();
  }

  function invalidateMapSize() {
    if (_map && _map.invalidateSize) {
      window.setTimeout(function () { _map.invalidateSize({ pan: false }); }, 40);
    }
  }

  window.VoyageView = {
    mount: mount,
    activate: activate,
    invalidateMapSize: invalidateMapSize,
    reload: loadVoyages
  };
})(window);
