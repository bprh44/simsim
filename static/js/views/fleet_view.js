/**
 * Fleet Overview View (Gold Tier) — Lean Core Spine
 *
 * Renders 4 aggregated KPI tiles from DataClient.aggregateFleet(),
 * search + status filter chips (All, Underway, Moored), explicit 4-state UI
 * (loading, empty, permissionDenied, error with Retry), and click-to-inspect
 * drill-down switching in-memory to the Voyages view filtered by IMO.
 */
(function (window) {
  'use strict';

  var _rootEl = null;
  var _onInspectVessel = null;
  var _mounted = false;

  var _state = {
    q: '',
    status: 'all', // 'all' | 'underway' | 'moored'
    loading: false,
    searchTimer: null,
    lastAggregate: null,
    lastPage: null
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

  function formatUtc(ts) {
    if (!ts) return '—';
    var s = String(ts).replace('T', ' ').replace('Z', '');
    return s.length > 19 ? s.slice(0, 19) + ' UTC' : s + ' UTC';
  }

  function formatCoord(val) {
    var n = Number(val);
    return isFinite(n) ? n.toFixed(4) : '—';
  }

  function formatSpeed(val) {
    var n = Number(val);
    return isFinite(n) ? n.toFixed(1) + ' kts' : '—';
  }

  function formatCog(val) {
    var n = Number(val);
    return isFinite(n) ? Math.round(n) + '°' : '—';
  }

  function isMooredItem(item) {
    if (!item) return false;
    if (item.is_idle === true) return true;
    var st = String(item.status || '').toLowerCase();
    return st.indexOf('moored') !== -1 || st.indexOf('idle') !== -1;
  }

  function buildShellHtml() {
    return (
      '<div class="flex flex-col w-full p-5 gap-4">' +
        '<div class="flex flex-wrap items-center justify-between border-b border-white/[0.07] pb-3 gap-3">' +
          '<div class="flex items-center gap-3">' +
            '<h2 class="font-display text-lg font-bold text-white m-0">Fleet Overview (<span id="fleet-live-count">0</span>)</h2>' +
            '<span id="fleet-latest-utc" class="text-[11px] font-mono text-slate-400 px-2 py-0.5 rounded bg-white/[0.03] border border-white/[0.08]">Updated: —</span>' +
          '</div>' +
          '<button type="button" id="btn-fleet-refresh" class="px-3 py-1.5 rounded-lg bg-white/[0.05] hover:bg-white/10 border border-white/10 text-white text-xs font-mono transition flex items-center gap-1.5 cursor-pointer">' +
            '<span class="material-symbols-outlined text-[15px] text-[#38bdf8]">refresh</span>' +
            '<span>Refresh</span>' +
          '</button>' +
        '</div>' +

        '<div id="fleet-blocked-state" class="hidden"></div>' +

        '<div id="fleet-active-body" class="flex flex-col gap-4">' +
          '<div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3" id="fleet-kpi-grid">' +
            '<div class="tactical-glass-card p-3.5 rounded-xl">' +
              '<div class="text-[11px] font-mono text-slate-400">Vessels</div>' +
              '<div class="text-2xl font-bold font-mono text-white mt-1" id="fleet-kpi-total">—</div>' +
            '</div>' +
            '<div class="tactical-glass-card p-3.5 rounded-xl">' +
              '<div class="text-[11px] font-mono text-slate-400">Underway</div>' +
              '<div class="text-2xl font-bold font-mono text-emerald-400 mt-1" id="fleet-kpi-underway">—</div>' +
            '</div>' +
            '<div class="tactical-glass-card p-3.5 rounded-xl">' +
              '<div class="text-[11px] font-mono text-slate-400">Moored / Idle</div>' +
              '<div class="text-2xl font-bold font-mono text-amber-400 mt-1" id="fleet-kpi-moored">—</div>' +
            '</div>' +
            '<div class="tactical-glass-card p-3.5 rounded-xl">' +
              '<div class="text-[11px] font-mono text-slate-400">H3 Cells Occupied</div>' +
              '<div class="text-2xl font-bold font-mono text-[#38bdf8] mt-1" id="fleet-kpi-h3">—</div>' +
            '</div>' +
          '</div>' +

          '<div class="flex flex-wrap items-center justify-between gap-3 p-2.5 bg-white/[0.02] border border-white/[0.08] rounded-xl text-xs font-mono">' +
            '<div class="flex items-center gap-2 flex-1 min-w-[220px] max-w-md">' +
              '<input type="text" id="fleet-search-input" placeholder="Search vessel, IMO, MMSI, or H3..." class="cockpit-input w-full font-mono" />' +
            '</div>' +
            '<div class="flex items-center gap-1.5" id="fleet-filter-group">' +
              '<button type="button" class="fleet-filter-chip px-2.5 py-1 rounded bg-white/10 text-white font-medium cursor-pointer transition" data-status="all">All (<span id="fleet-filter-count">0</span>)</button>' +
              '<button type="button" class="fleet-filter-chip px-2.5 py-1 rounded bg-white/[0.04] text-slate-400 hover:text-white cursor-pointer transition" data-status="underway">Underway</button>' +
              '<button type="button" class="fleet-filter-chip px-2.5 py-1 rounded bg-white/[0.04] text-slate-400 hover:text-white cursor-pointer transition" data-status="moored">Moored</button>' +
            '</div>' +
          '</div>' +

          '<div id="fleet-table-state" class="hidden"></div>' +

          '<div id="fleet-table-card" class="tactical-glass-card rounded-xl overflow-hidden">' +
            '<div class="overflow-x-auto">' +
              '<table class="w-full text-left font-mono text-xs border-collapse">' +
                '<thead class="bg-[#090B10] text-slate-400 text-[10px] uppercase border-b border-white/10">' +
                  '<tr>' +
                    '<th class="py-2.5 px-4">Vessel</th>' +
                    '<th class="py-2.5 px-3">IMO</th>' +
                    '<th class="py-2.5 px-3">MMSI</th>' +
                    '<th class="py-2.5 px-3">Type</th>' +
                    '<th class="py-2.5 px-3">Position (H3)</th>' +
                    '<th class="py-2.5 px-3 text-right">SOG</th>' +
                    '<th class="py-2.5 px-3 text-right">COG</th>' +
                    '<th class="py-2.5 px-3">Status</th>' +
                    '<th class="py-2.5 px-3">Zone</th>' +
                    '<th class="py-2.5 px-3">Updated</th>' +
                    '<th class="py-2.5 px-4 text-right">Action</th>' +
                  '</tr>' +
                '</thead>' +
                '<tbody id="fleet-table-body" class="divide-y divide-white/[0.04] text-slate-300"></tbody>' +
              '</table>' +
            '</div>' +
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
      iconName = 'directions_boat';
      iconCls = 'text-slate-400';
    }

    var btnsHtml = '';
    if (Array.isArray(actions) && actions.length > 0) {
      btnsHtml = '<div class="flex items-center gap-2 mt-2">' +
        actions.map(function (act, idx) {
          return '<button type="button" data-fleet-action="' + idx + '" class="px-3 py-1.5 rounded-lg bg-white/[0.07] hover:bg-white/15 border border-white/15 text-xs font-mono text-white cursor-pointer transition">' +
            escapeHtml(act.label) +
          '</button>';
        }).join('') +
      '</div>';
    }

    targetEl.className = '';
    targetEl.innerHTML =
      '<div class="' + panelCls + '">' +
        '<span class="material-symbols-outlined text-[28px] ' + iconCls + '">' + iconName + '</span>' +
        '<div class="text-sm font-bold text-white">' + escapeHtml(title) + '</div>' +
        (message ? '<div class="text-xs text-slate-400 font-mono max-w-md">' + escapeHtml(message) + '</div>' : '') +
        btnsHtml +
      '</div>';

    if (Array.isArray(actions)) {
      actions.forEach(function (act, idx) {
        var btn = targetEl.querySelector('[data-fleet-action="' + idx + '"]');
        if (btn && typeof act.onClick === 'function') {
          btn.addEventListener('click', act.onClick);
        }
      });
    }
  }

  function updateFilterChipsUi() {
    if (!_rootEl) return;
    var chips = _rootEl.querySelectorAll('.fleet-filter-chip');
    for (var i = 0; i < chips.length; i++) {
      var chip = chips[i];
      var isActive = chip.getAttribute('data-status') === _state.status;
      if (isActive) {
        chip.className = 'fleet-filter-chip px-2.5 py-1 rounded bg-white/10 text-white font-medium cursor-pointer transition';
      } else {
        chip.className = 'fleet-filter-chip px-2.5 py-1 rounded bg-white/[0.04] text-slate-400 hover:text-white cursor-pointer transition';
      }
    }
  }

  function triggerInspect(item) {
    if (!item) return;
    if (window.WidgetHostContext) {
      window.WidgetHostContext.setParam('selectedVesselImo', item.imo || '');
      if (item.voyage_id) {
        window.WidgetHostContext.setParam('selectedVoyageId', item.voyage_id);
      }
      window.WidgetHostContext.emitEvent('onVesselSelected', {
        imo: item.imo || '',
        voyageId: item.voyage_id || null,
        vessel: item
      });
    }
    if (typeof _onInspectVessel === 'function') {
      _onInspectVessel(item);
    }
  }

  function renderTableRows(items) {
    var tbody = _rootEl ? _rootEl.querySelector('#fleet-table-body') : null;
    if (!tbody) return;
    tbody.innerHTML = '';

    items.forEach(function (item) {
      var moored = isMooredItem(item);
      var statusBadge = moored
        ? '<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30 text-[10px] font-bold">Moored / Idle</span>'
        : '<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 text-[10px] font-bold">' + escapeHtml(item.status || 'Underway using engine') + '</span>';

      var sogVal = item.calc_speed_kts !== undefined && item.calc_speed_kts !== null ? item.calc_speed_kts : item.sog;
      var cogVal = item.calc_heading_deg !== undefined && item.calc_heading_deg !== null ? item.calc_heading_deg : item.cog;

      var tr = document.createElement('tr');
      tr.className = 'hover:bg-white/[0.04] cursor-pointer transition';
      tr.innerHTML =
        '<td class="py-2.5 px-4 font-sans font-semibold text-white">' + escapeHtml(item.vessel || 'Unknown') + '</td>' +
        '<td class="py-2.5 px-3 text-[#38bdf8] font-bold">' + escapeHtml(item.imo || '—') + '</td>' +
        '<td class="py-2.5 px-3 text-slate-400">' + escapeHtml(item.mmsi || '—') + '</td>' +
        '<td class="py-2.5 px-3 text-slate-300">' + escapeHtml(item.type_label || 'Vessel') + '</td>' +
        '<td class="py-2.5 px-3">' +
          '<div class="text-slate-200">' + escapeHtml(item.h3_res8 || '—') + '</div>' +
          '<div class="text-[10px] text-slate-500">' + formatCoord(item.lat) + ', ' + formatCoord(item.lon) + '</div>' +
        '</td>' +
        '<td class="py-2.5 px-3 text-right font-bold text-[#38bdf8]">' + formatSpeed(sogVal) + '</td>' +
        '<td class="py-2.5 px-3 text-right text-slate-200">' + formatCog(cogVal) + '</td>' +
        '<td class="py-2.5 px-3">' + statusBadge + '</td>' +
        '<td class="py-2.5 px-3 text-slate-300">' + escapeHtml(item.zone_name || 'Open Sea') + '</td>' +
        '<td class="py-2.5 px-3 text-slate-400">' + escapeHtml(formatUtc(item.last_seen_utc)) + '</td>' +
        '<td class="py-2.5 px-4 text-right">' +
          '<button type="button" data-inspect-btn="1" class="px-2.5 py-1 rounded bg-[#1164AF]/25 hover:bg-[#1164AF]/50 border border-[#38bdf8]/40 text-[#38bdf8] hover:text-white text-[11px] font-bold cursor-pointer transition">' +
            'Inspect' +
          '</button>' +
        '</td>';

      tr.addEventListener('click', function () {
        triggerInspect(item);
      });

      var inspectBtn = tr.querySelector('[data-inspect-btn="1"]');
      if (inspectBtn) {
        inspectBtn.addEventListener('click', function (ev) {
          ev.stopPropagation();
          triggerInspect(item);
        });
      }

      tbody.appendChild(tr);
    });
  }

  function refresh() {
    if (!_rootEl) return Promise.resolve();
    if (!window.DataClient) {
      var blockedEl = _rootEl.querySelector('#fleet-blocked-state');
      var bodyEl = _rootEl.querySelector('#fleet-active-body');
      if (bodyEl) bodyEl.classList.add('hidden');
      renderStatePanel(blockedEl, 'error', 'DataClient Unavailable', 'window.DataClient is not initialized.', [
        { label: 'Retry', onClick: refresh }
      ]);
      return Promise.resolve();
    }

    var blockedEl = _rootEl.querySelector('#fleet-blocked-state');
    var activeBodyEl = _rootEl.querySelector('#fleet-active-body');
    var tableStateEl = _rootEl.querySelector('#fleet-table-state');
    var tableCardEl = _rootEl.querySelector('#fleet-table-card');

    if (blockedEl) {
      blockedEl.className = 'hidden';
      blockedEl.innerHTML = '';
    }
    if (activeBodyEl) activeBodyEl.classList.remove('hidden');
    if (tableCardEl) tableCardEl.classList.add('hidden');
    if (tableStateEl) {
      renderStatePanel(tableStateEl, 'loading', 'Loading Fleet Telemetry...', 'Querying Gold fleet state and vessel positions.', []);
    }

    _state.loading = true;

    var statusParam = _state.status === 'all' ? undefined : _state.status;
    return Promise.all([
      window.DataClient.aggregateFleet(),
      window.DataClient.fetchFleetPage({
        q: _state.q || undefined,
        status: statusParam,
        limit: 100,
        offset: 0
      })
    ]).then(function (results) {
      _state.loading = false;
      var aggRes = results[0];
      var pageRes = results[1];
      _state.lastAggregate = aggRes;
      _state.lastPage = pageRes;

      // 1. Permission Denied MUST take precedence over everything (never render 0 or empty)
      if (aggRes.status === 'permissionDenied' || pageRes.status === 'permissionDenied') {
        if (activeBodyEl) activeBodyEl.classList.add('hidden');
        renderStatePanel(
          blockedEl,
          'permissionDenied',
          'Access Restricted',
          pageRes.message || aggRes.message || 'Insufficient permissions to view Gold fleet telemetry.',
          [{ label: 'Retry', onClick: refresh }]
        );
        return;
      }

      // 2. Hard Error on both aggregate and page
      if (aggRes.status === 'error' && pageRes.status === 'error') {
        if (activeBodyEl) activeBodyEl.classList.add('hidden');
        renderStatePanel(
          blockedEl,
          'error',
          'Unable to Load Fleet Overview',
          pageRes.message || aggRes.message || 'Failed to query fleet endpoints.',
          [{ label: 'Retry', onClick: refresh }]
        );
        return;
      }

      // Populate 4 KPI tiles when aggregate succeeded
      var kpiTotal = _rootEl.querySelector('#fleet-kpi-total');
      var kpiUnderway = _rootEl.querySelector('#fleet-kpi-underway');
      var kpiMoored = _rootEl.querySelector('#fleet-kpi-moored');
      var kpiH3 = _rootEl.querySelector('#fleet-kpi-h3');
      var liveCount = _rootEl.querySelector('#fleet-live-count');
      var latestUtcEl = _rootEl.querySelector('#fleet-latest-utc');

      if (aggRes.status === 'ready' && aggRes.data) {
        if (kpiTotal) kpiTotal.textContent = String(aggRes.data.total_vessels || 0);
        if (kpiUnderway) kpiUnderway.textContent = String(aggRes.data.underway_vessels || 0);
        if (kpiMoored) kpiMoored.textContent = String(aggRes.data.moored_vessels || 0);
        if (kpiH3) kpiH3.textContent = String(aggRes.data.h3_cells_occupied || 0);
        if (liveCount) liveCount.textContent = String(aggRes.data.total_vessels || 0);
        if (latestUtcEl) latestUtcEl.textContent = 'Updated: ' + formatUtc(aggRes.data.latest_utc);
      } else if (aggRes.status === 'empty') {
        if (kpiTotal) kpiTotal.textContent = '0';
        if (kpiUnderway) kpiUnderway.textContent = '0';
        if (kpiMoored) kpiMoored.textContent = '0';
        if (kpiH3) kpiH3.textContent = '0';
        if (liveCount) liveCount.textContent = '0';
        if (latestUtcEl) latestUtcEl.textContent = 'Updated: —';
      }

      var filterCountEl = _rootEl.querySelector('#fleet-filter-count');

      // 3. Table Error
      if (pageRes.status === 'error') {
        if (tableCardEl) tableCardEl.classList.add('hidden');
        renderStatePanel(
          tableStateEl,
          'error',
          'Failed to Load Vessel List',
          pageRes.message || 'An error occurred while fetching fleet vessels.',
          [{ label: 'Retry', onClick: refresh }]
        );
        return;
      }

      // 4. Table Empty
      var items = (pageRes.data && Array.isArray(pageRes.data.items)) ? pageRes.data.items : [];
      if (filterCountEl) filterCountEl.textContent = String(pageRes.data ? (pageRes.data.total || items.length) : items.length);

      if (pageRes.status === 'empty' || items.length === 0) {
        if (tableCardEl) tableCardEl.classList.add('hidden');
        var hasFilters = Boolean(_state.q && _state.q.trim()) || _state.status !== 'all';
        var actions = hasFilters
          ? [
              {
                label: 'Clear Filters',
                onClick: function () {
                  _state.q = '';
                  _state.status = 'all';
                  var input = _rootEl.querySelector('#fleet-search-input');
                  if (input) input.value = '';
                  updateFilterChipsUi();
                  refresh();
                }
              },
              { label: 'Retry', onClick: refresh }
            ]
          : [{ label: 'Retry', onClick: refresh }];

        renderStatePanel(
          tableStateEl,
          'empty',
          hasFilters ? 'No Vessels Match Active Filters' : 'No Fleet Vessels Available',
          hasFilters
            ? 'Try clearing your search query or switching status filter back to All.'
            : 'Gold fleet state table currently has no active vessel records.',
          actions
        );
        return;
      }

      // 5. Ready State
      if (tableStateEl) {
        tableStateEl.className = 'hidden';
        tableStateEl.innerHTML = '';
      }
      if (tableCardEl) tableCardEl.classList.remove('hidden');
      renderTableRows(items);
    });
  }

  function bindEvents() {
    if (!_rootEl) return;
    var searchInput = _rootEl.querySelector('#fleet-search-input');
    if (searchInput) {
      searchInput.addEventListener('input', function () {
        _state.q = searchInput.value || '';
        if (_state.searchTimer) {
          window.clearTimeout(_state.searchTimer);
        }
        _state.searchTimer = window.setTimeout(function () {
          refresh();
        }, 200);
      });
      searchInput.addEventListener('keydown', function (ev) {
        if (ev.key === 'Enter') {
          if (_state.searchTimer) window.clearTimeout(_state.searchTimer);
          _state.q = searchInput.value || '';
          refresh();
        }
      });
    }

    var chips = _rootEl.querySelectorAll('.fleet-filter-chip');
    for (var i = 0; i < chips.length; i++) {
      (function (chip) {
        chip.addEventListener('click', function () {
          _state.status = chip.getAttribute('data-status') || 'all';
          updateFilterChipsUi();
          refresh();
        });
      })(chips[i]);
    }

    var refreshBtn = _rootEl.querySelector('#btn-fleet-refresh');
    if (refreshBtn) {
      refreshBtn.addEventListener('click', function () {
        refresh();
      });
    }
  }

  function mount(container, opts) {
    _rootEl = container;
    _onInspectVessel = opts && typeof opts.onInspectVessel === 'function' ? opts.onInspectVessel : null;
    if (!_rootEl) return;
    _rootEl.innerHTML = buildShellHtml();
    bindEvents();
    _mounted = true;
  }

  function activate() {
    if (!_mounted && _rootEl) {
      mount(_rootEl, { onInspectVessel: _onInspectVessel });
    }
    return refresh();
  }

  window.FleetView = {
    mount: mount,
    activate: activate,
    refresh: refresh
  };
})(window);
