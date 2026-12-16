/**
 * Corridor Summary Gold Analytic Plugin
 *
 * Implements the Unified 3-Slot AnalyticModule contract for `corridor_summary`:
 *   - sidebarPage:   Full Gold Corridor Summary view with aggregate KPIs & table
 *   - mapLayer:      Leaflet SVG vector corridor origin markers & tooltips
 *   - inspectorCard: Contextual Voyage Inspector Card benchmarking active voyage
 *
 * Backed exclusively by window.DataClient (4-state normalized responses) and
 * registered into window.AnalyticRegistry under ontologyInterface 'IMaritimeAnalyticEvent'.
 */
(function (window) {
  'use strict';

  var MODULE_ID = 'corridor_summary';
  var ANALYTIC_TYPE = 'corridor_summary';
  var ACCENT_COLOR = '#38bdf8';
  var STYLE_ID = 'corridor-summary-plugin-styles';

  function escapeHtml(val) {
    if (val === null || val === undefined) return '';
    return String(val)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function parsePayload(item) {
    if (!item || typeof item !== 'object') return {};
    if (item.payload && typeof item.payload === 'object') return item.payload;
    if (typeof item.payload_json === 'string' && item.payload_json.trim()) {
      try {
        var parsed = JSON.parse(item.payload_json);
        return parsed && typeof parsed === 'object' ? parsed : {};
      } catch (e) {
        return {};
      }
    }
    return {};
  }

  function formatNum(val, decimals) {
    var n = Number(val);
    if (val === null || val === undefined || val === '' || !isFinite(n)) return '—';
    return n.toFixed(decimals === undefined ? 1 : decimals);
  }

  function formatInt(val) {
    var n = Number(val);
    if (val === null || val === undefined || val === '' || !isFinite(n)) return '—';
    return Math.round(n).toLocaleString();
  }

  function formatHours(hrs) {
    var n = Number(hrs);
    if (hrs === null || hrs === undefined || hrs === '' || !isFinite(n)) return '—';
    var totalMins = Math.max(0, Math.round(n * 60));
    var h = Math.floor(totalMins / 60);
    var m = totalMins % 60;
    return h + 'h ' + (m < 10 ? '0' + m : m) + 'm';
  }

  function formatUtc(ts) {
    if (!ts) return '—';
    var s = String(ts).replace('T', ' ').replace('Z', '');
    return s.length > 19 ? s.slice(0, 19) + ' UTC' : s + ' UTC';
  }

  function injectStylesOnce() {
    if (!window.document || !window.document.head) return;
    if (window.document.getElementById(STYLE_ID)) return;
    var style = window.document.createElement('style');
    style.id = STYLE_ID;
    style.textContent = [
      '.cs-wrap { color: #E2E8F0; font-family: "Urbanist", "Inter", system-ui, sans-serif; }',
      '.cs-header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 18px; }',
      '.cs-title-group { display: flex; flex-direction: column; gap: 4px; }',
      '.cs-title-row { display: flex; align-items: center; gap: 10px; }',
      '.cs-title { font-size: 20px; font-weight: 700; color: #F8FAFC; margin: 0; letter-spacing: -0.01em; }',
      '.cs-badge { display: inline-flex; align-items: center; gap: 5px; font-family: "JetBrains Mono", monospace; font-size: 11px; padding: 3px 8px; border-radius: 6px; border: 1px solid rgba(56, 189, 248, 0.35); background: rgba(56, 189, 248, 0.10); color: #38bdf8; }',
      '.cs-badge-amber { border-color: rgba(245, 158, 11, 0.4); background: rgba(245, 158, 11, 0.12); color: #fbbf24; }',
      '.cs-badge-emerald { border-color: rgba(16, 185, 129, 0.4); background: rgba(16, 185, 129, 0.12); color: #34d399; }',
      '.cs-sub { font-size: 13px; color: #94A3B8; margin: 0; }',
      '.cs-btn { display: inline-flex; align-items: center; gap: 6px; padding: 7px 12px; border-radius: 8px; border: 1px solid rgba(255, 255, 255, 0.12); background: #151A24; color: #E2E8F0; font-size: 12px; font-weight: 600; cursor: pointer; transition: border-color 0.2s, background-color 0.2s; }',
      '.cs-btn:hover { border-color: #38bdf8; background: #1B2332; color: #FFFFFF; }',
      '.cs-kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin-bottom: 18px; }',
      '.cs-kpi-card { background: #0D1117; border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 10px; padding: 14px 16px; }',
      '.cs-kpi-label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; color: #94A3B8; margin-bottom: 6px; }',
      '.cs-kpi-value { font-family: "JetBrains Mono", monospace; font-size: 20px; font-weight: 700; color: #F8FAFC; }',
      '.cs-kpi-sub { font-size: 11px; color: #64748B; margin-top: 4px; font-family: "JetBrains Mono", monospace; }',
      '.cs-table-card { background: #0D1117; border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 10px; overflow: hidden; }',
      '.cs-table-scroll { overflow-x: auto; }',
      '.cs-table { width: 100%; border-collapse: collapse; font-size: 12px; text-align: left; }',
      '.cs-table th { background: #151A24; color: #94A3B8; font-size: 10px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.04em; padding: 9px 9px; border-bottom: 1px solid rgba(255, 255, 255, 0.08); white-space: nowrap; }',
      '.cs-table td { padding: 9px 9px; border-bottom: 1px solid rgba(255, 255, 255, 0.05); color: #E2E8F0; white-space: nowrap; }',
      '.cs-table .cs-mono { font-size: 11px; }',
      '.cs-table .cs-muted { font-size: 11px; }',
      '.cs-table tbody tr { cursor: pointer; transition: background-color 0.15s; }',
      '.cs-table tbody tr:hover { background: rgba(56, 189, 248, 0.07); }',
      '.cs-table tbody tr.cs-row-selected { background: rgba(56, 189, 248, 0.14); }',
      '.cs-mono { font-family: "JetBrains Mono", monospace; font-size: 12px; }',
      '.cs-muted { color: #94A3B8; font-size: 12px; }',
      '.cs-state-box { background: #0D1117; border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 10px; padding: 24px 20px; text-align: center; color: #94A3B8; }',
      '.cs-state-box.cs-state-denied { border-color: rgba(245, 158, 11, 0.45); background: rgba(245, 158, 11, 0.06); color: #FCD34D; }',
      '.cs-state-box.cs-state-error { border-color: rgba(244, 63, 94, 0.45); background: rgba(244, 63, 94, 0.06); color: #FDA4AF; }',
      '.cs-state-title { font-size: 14px; font-weight: 700; margin-bottom: 6px; color: #F8FAFC; }',
      '.cs-state-msg { font-size: 12px; margin-bottom: 12px; opacity: 0.9; }',
      '.cs-inspector-card { background: #0D1117; border: 1px solid rgba(56, 189, 248, 0.25); border-radius: 10px; padding: 14px; color: #E2E8F0; }',
      '.cs-inspector-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 10px; }',
      '.cs-inspector-route { font-size: 14px; font-weight: 700; color: #F8FAFC; }',
      '.cs-inspector-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }',
      '.cs-inspector-stat { background: #151A24; border: 1px solid rgba(255, 255, 255, 0.06); border-radius: 8px; padding: 8px 10px; }',
      '.cs-inspector-stat-label { font-size: 10px; text-transform: uppercase; letter-spacing: 0.05em; color: #94A3B8; margin-bottom: 2px; }',
      '.cs-inspector-stat-val { font-family: "JetBrains Mono", monospace; font-size: 13px; font-weight: 600; color: #F8FAFC; }',
      '.cs-inspector-foot { margin-top: 10px; padding-top: 8px; border-top: 1px solid rgba(255, 255, 255, 0.06); display: flex; justify-content: space-between; align-items: center; gap: 8px; font-size: 11px; color: #94A3B8; }',
      '.cs-tooltip { font-family: "Urbanist", sans-serif; font-size: 12px; line-height: 1.4; min-width: 190px; }'
    ].join('\n');
    window.document.head.appendChild(style);
  }

  function renderStateView(container, status, message, onRetry, compact) {
    if (!container) return;
    var cls = 'cs-state-box';
    var title = 'Loading Corridor Summary...';
    var msg = message || '';

    if (status === 'empty') {
      title = 'No Corridor Summaries Available';
      msg = msg || 'No corridor_summary events are populated in gold_analytic_events.';
    } else if (status === 'permissionDenied') {
      cls += ' cs-state-denied';
      title = 'Access Restricted';
      msg = msg || 'You do not have permission to view Gold corridor analytics.';
    } else if (status === 'error') {
      cls += ' cs-state-error';
      title = 'Failed to Load Corridor Summary';
      msg = msg || 'An unexpected error occurred while fetching Gold analytics.';
    }

    var padStyle = compact ? ' style="padding: 14px;"' : '';
    var retryBtnHtml = (status === 'error' || status === 'empty') && typeof onRetry === 'function'
      ? '<button type="button" class="cs-btn" data-cs-retry="1">Retry</button>'
      : '';

    container.innerHTML =
      '<div class="' + cls + '"' + padStyle + '>' +
        '<div class="cs-state-title">' + escapeHtml(title) + '</div>' +
        (msg ? '<div class="cs-state-msg">' + escapeHtml(msg) + '</div>' : '') +
        retryBtnHtml +
      '</div>';

    if (retryBtnHtml) {
      var btn = container.querySelector('[data-cs-retry="1"]');
      if (btn) {
        btn.addEventListener('click', function () {
          onRetry();
        });
      }
    }
  }

  function matchCorridorForVoyage(items, voyage) {
    if (!Array.isArray(items) || items.length === 0 || !voyage) return null;
    var orig = voyage.origin_port || '';
    var dest = voyage.destination_port || '';
    var expectedKey = orig && dest ? orig + '->' + dest : '';

    for (var i = 0; i < items.length; i++) {
      var item = items[i];
      var p = parsePayload(item);
      if (expectedKey && item.entity_key === expectedKey) return item;
      if (orig && dest && p.origin_port === orig && p.destination_port === dest) return item;
    }
    return null;
  }

  /* -------------------------------------------------------------------------
   * Slot 1: sidebarPage
   * ------------------------------------------------------------------------- */
  function renderSidebarPage(container, ctx) {
    if (!container) return;
    injectStylesOnce();

    if (!window.DataClient) {
      renderStateView(container, 'error', 'DataClient is not initialized.', null, false);
      return Promise.resolve();
    }

    renderStateView(container, 'loading', 'Querying Gold Analytic Envelope (corridor_summary)...', null, false);

    return Promise.all([
      window.DataClient.aggregateGoldAnalytic(ANALYTIC_TYPE),
      window.DataClient.fetchGoldAnalyticPage(ANALYTIC_TYPE, { limit: 100, offset: 0 })
    ]).then(function (results) {
      var aggRes = results[0];
      var pageRes = results[1];

      if (aggRes.status === 'permissionDenied' || pageRes.status === 'permissionDenied') {
        renderStateView(
          container,
          'permissionDenied',
          pageRes.message || aggRes.message,
          function () { renderSidebarPage(container, ctx); },
          false
        );
        return;
      }

      if (pageRes.status === 'error') {
        renderStateView(
          container,
          'error',
          pageRes.message,
          function () { renderSidebarPage(container, ctx); },
          false
        );
        return;
      }

      if (pageRes.status === 'empty' || !pageRes.data || !Array.isArray(pageRes.data.items) || pageRes.data.items.length === 0) {
        renderStateView(
          container,
          'empty',
          pageRes.message,
          function () { renderSidebarPage(container, ctx); },
          false
        );
        return;
      }

      var agg = (aggRes.status === 'ready' && aggRes.data) ? aggRes.data : {};
      var items = pageRes.data.items.slice().sort(function (a, b) {
        return Number(b.metric_value || 0) - Number(a.metric_value || 0);
      });

      var totalCorridors = agg.distinct_entities !== undefined ? agg.distinct_entities : pageRes.data.total;
      var totalVoyages = agg.sum_metric !== undefined ? agg.sum_metric : 0;
      var avgVoyages = agg.avg_metric !== undefined ? agg.avg_metric : 0;
      var latestUtc = agg.latest_utc || (items[0] && items[0].event_utc) || null;

      var rowsHtml = items.map(function (item, idx) {
        var p = parsePayload(item);
        var routeLabel = (p.origin_port && p.destination_port)
          ? p.origin_port + ' \u2192 ' + p.destination_port
          : (item.label || item.entity_key);
        var sev = (item.severity || 'INFO').toUpperCase();
        var sevClass = sev === 'WARN' || sev === 'WARNING' ? 'cs-badge cs-badge-amber' : 'cs-badge';
        return (
          '<tr data-cs-idx="' + idx + '">' +
            '<td>' +
              '<div style="font-weight:700; color:#F8FAFC;">' + escapeHtml(routeLabel) + '</div>' +
              '<div class="cs-mono cs-muted">' + escapeHtml(item.entity_key) + '</div>' +
            '</td>' +
            '<td class="cs-mono" style="font-weight:700; color:#38bdf8;">' + formatInt(p.voyage_count !== undefined ? p.voyage_count : item.metric_value) + '</td>' +
            '<td class="cs-mono">' + formatInt(p.unique_vessels) + '</td>' +
            '<td class="cs-mono">' + formatNum(p.total_distance_nm, 1) + ' NM</td>' +
            '<td class="cs-mono">' + formatNum(p.avg_distance_nm, 1) + ' NM</td>' +
            '<td class="cs-mono">' + formatNum(p.avg_speed_kts, 1) + ' kts</td>' +
            '<td class="cs-mono">' + formatHours(p.avg_prior_dwell_hrs) + '</td>' +
            '<td>' +
              '<div class="cs-mono">' + escapeHtml(item.h3_res8 || '—') + '</div>' +
              '<div class="cs-mono cs-muted">' + formatNum(item.lat, 3) + ', ' + formatNum(item.lon, 3) + '</div>' +
            '</td>' +
            '<td><span class="' + sevClass + '">' + escapeHtml(sev) + '</span></td>' +
          '</tr>'
        );
      }).join('');

      container.innerHTML =
        '<div class="cs-wrap">' +
          '<div class="cs-header">' +
            '<div class="cs-title-group">' +
              '<div class="cs-title-row">' +
                '<h2 class="cs-title">Corridor Summary</h2>' +
                '<span class="cs-badge">IMaritimeAnalyticEvent</span>' +
                '<span class="cs-badge cs-badge-emerald">GOLD</span>' +
              '</div>' +
              '<p class="cs-sub">Aggregated port-to-port maritime corridors sourced from <span class="cs-mono">gold_analytic_events</span>.</p>' +
            '</div>' +
            '<div style="display:flex; gap:8px; align-items:center;">' +
              '<button type="button" class="cs-btn" data-cs-refresh="1">Refresh</button>' +
            '</div>' +
          '</div>' +
          '<div class="cs-kpi-grid">' +
            '<div class="cs-kpi-card">' +
              '<div class="cs-kpi-label">Active Corridors</div>' +
              '<div class="cs-kpi-value">' + formatInt(totalCorridors) + '</div>' +
              '<div class="cs-kpi-sub">distinct entity_key</div>' +
            '</div>' +
            '<div class="cs-kpi-card">' +
              '<div class="cs-kpi-label">Corridor Voyages</div>' +
              '<div class="cs-kpi-value" style="color:#38bdf8;">' + formatInt(totalVoyages) + '</div>' +
              '<div class="cs-kpi-sub">sum(metric_value)</div>' +
            '</div>' +
            '<div class="cs-kpi-card">' +
              '<div class="cs-kpi-label">Avg Voyages / Corridor</div>' +
              '<div class="cs-kpi-value">' + formatNum(avgVoyages, 1) + '</div>' +
              '<div class="cs-kpi-sub">avg(metric_value)</div>' +
            '</div>' +
            '<div class="cs-kpi-card">' +
              '<div class="cs-kpi-label">Latest Gold Event</div>' +
              '<div class="cs-kpi-value" style="font-size:14px; line-height:1.4;">' + escapeHtml(formatUtc(latestUtc)) + '</div>' +
              '<div class="cs-kpi-sub">analytic_type: corridor_summary</div>' +
            '</div>' +
          '</div>' +
          '<div class="cs-table-card">' +
            '<div class="cs-table-scroll">' +
              '<table class="cs-table">' +
                '<thead>' +
                  '<tr>' +
                    '<th>Corridor</th>' +
                    '<th>Voyages</th>' +
                    '<th>Vessels</th>' +
                    '<th>Total Dist</th>' +
                    '<th>Avg Dist</th>' +
                    '<th>Avg Speed</th>' +
                    '<th>Avg Dwell</th>' +
                    '<th>Origin H3 / Anchor</th>' +
                    '<th>Severity</th>' +
                  '</tr>' +
                '</thead>' +
                '<tbody>' + rowsHtml + '</tbody>' +
              '</table>' +
            '</div>' +
          '</div>' +
        '</div>';

      var refreshBtn = container.querySelector('[data-cs-refresh="1"]');
      if (refreshBtn) {
        refreshBtn.addEventListener('click', function () {
          renderSidebarPage(container, ctx);
        });
      }

      var rows = container.querySelectorAll('tbody tr[data-cs-idx]');
      for (var i = 0; i < rows.length; i++) {
        (function (rowEl) {
          rowEl.addEventListener('click', function () {
            var idx = Number(rowEl.getAttribute('data-cs-idx'));
            var selected = items[idx];
            if (!selected) return;
            for (var j = 0; j < rows.length; j++) {
              rows[j].classList.remove('cs-row-selected');
            }
            rowEl.classList.add('cs-row-selected');
            if (window.WidgetHostContext) {
              window.WidgetHostContext.setParam('corridorEntityKey', selected.entity_key);
              window.WidgetHostContext.emitEvent('corridor:selected', selected);
            }
            if (ctx && typeof ctx.onSelectEntity === 'function') {
              ctx.onSelectEntity(selected);
            }
          });
        })(rows[i]);
      }
    });
  }

  /* -------------------------------------------------------------------------
   * Slot 2: mapLayer
   * ------------------------------------------------------------------------- */
  function renderMapLayer(layerGroup, ctx) {
    var L = (ctx && ctx.L) || window.L;
    if (!L || !layerGroup) return Promise.resolve({ status: 'error', message: 'Leaflet layerGroup unavailable' });

    injectStylesOnce();
    if (typeof layerGroup.clearLayers === 'function') {
      layerGroup.clearLayers();
    }

    if (!window.DataClient) {
      return Promise.resolve({ status: 'error', message: 'DataClient unavailable' });
    }

    return window.DataClient.fetchGoldAnalyticPage(ANALYTIC_TYPE, { limit: 100, offset: 0 }).then(function (res) {
      if (ctx && ctx.signal && ctx.signal.aborted) {
        return res;
      }

      if (res.status !== 'ready' || !res.data || !Array.isArray(res.data.items)) {
        if (ctx && typeof ctx.onStatus === 'function') {
          ctx.onStatus(res);
        }
        return res;
      }

      if (typeof layerGroup.clearLayers === 'function') {
        layerGroup.clearLayers();
      }

      var activeVoyage = ctx && ctx.voyage ? ctx.voyage : null;
      var matchedCorridor = matchCorridorForVoyage(res.data.items, activeVoyage);

      res.data.items.forEach(function (item) {
        var lat = Number(item.lat);
        var lon = Number(item.lon);
        if (!isFinite(lat) || !isFinite(lon)) return;

        var p = parsePayload(item);
        var voyages = Number(p.voyage_count !== undefined ? p.voyage_count : item.metric_value) || 1;
        var isMatched = matchedCorridor && matchedCorridor.entity_key === item.entity_key;
        var radius = Math.min(18, Math.max(7, 6 + Math.sqrt(voyages) * 1.8));
        var strokeColor = isMatched ? '#f59e0b' : ACCENT_COLOR;
        var fillColor = isMatched ? '#fbbf24' : '#0ea5e9';

        // Outer Leaflet SVG vector ring
        var outerHalo = L.circleMarker([lat, lon], {
          radius: radius + 4,
          color: strokeColor,
          weight: isMatched ? 2 : 1.25,
          opacity: isMatched ? 0.9 : 0.55,
          fillColor: fillColor,
          fillOpacity: isMatched ? 0.22 : 0.12
        });

        // Inner Leaflet SVG corridor start pin circle
        var coreMarker = L.circleMarker([lat, lon], {
          radius: Math.max(4, radius * 0.45),
          color: '#FFFFFF',
          weight: 1.5,
          opacity: 0.95,
          fillColor: strokeColor,
          fillOpacity: 0.95
        });

        var titleText = (p.origin_port && p.destination_port)
          ? p.origin_port + ' \u2192 ' + p.destination_port
          : (item.label || item.entity_key);

        var tooltipHtml =
          '<div class="cs-tooltip">' +
            '<div style="font-weight:700; margin-bottom:4px;">' + escapeHtml(titleText) + '</div>' +
            '<div>Voyages: <strong>' + formatInt(voyages) + '</strong> &middot; Vessels: <strong>' + formatInt(p.unique_vessels) + '</strong></div>' +
            '<div>Avg Dist: <strong>' + formatNum(p.avg_distance_nm, 1) + ' NM</strong> &middot; Avg Speed: <strong>' + formatNum(p.avg_speed_kts, 1) + ' kts</strong></div>' +
            '<div>Avg Dwell: <strong>' + formatHours(p.avg_prior_dwell_hrs) + '</strong></div>' +
            '<div style="opacity:0.75; font-family:monospace; font-size:11px; margin-top:3px;">H3: ' + escapeHtml(item.h3_res8 || '—') + '</div>' +
          '</div>';

        outerHalo.bindTooltip(tooltipHtml, { direction: 'top', sticky: true });
        coreMarker.bindTooltip(tooltipHtml, { direction: 'top', sticky: true });
        coreMarker.bindPopup(tooltipHtml);

        coreMarker.on('click', function () {
          if (window.WidgetHostContext) {
            window.WidgetHostContext.setParam('corridorEntityKey', item.entity_key);
            window.WidgetHostContext.emitEvent('corridor:selected', item);
          }
        });

        outerHalo.addTo(layerGroup);
        coreMarker.addTo(layerGroup);
      });

      return res;
    });
  }

  /* -------------------------------------------------------------------------
   * Slot 3: inspectorCard
   * ------------------------------------------------------------------------- */
  function renderInspectorCard(container, ctx) {
    if (!container) return;
    injectStylesOnce();

    if (!window.DataClient) {
      renderStateView(container, 'error', 'DataClient is not initialized.', null, true);
      return Promise.resolve();
    }

    renderStateView(container, 'loading', 'Loading corridor benchmark...', null, true);

    return Promise.all([
      window.DataClient.fetchGoldAnalyticPage(ANALYTIC_TYPE, { limit: 100, offset: 0 }),
      window.DataClient.aggregateGoldAnalytic(ANALYTIC_TYPE)
    ]).then(function (results) {
      var pageRes = results[0];
      var aggRes = results[1];

      if (pageRes.status === 'permissionDenied' || aggRes.status === 'permissionDenied') {
        renderStateView(
          container,
          'permissionDenied',
          pageRes.message || aggRes.message,
          function () { renderInspectorCard(container, ctx); },
          true
        );
        return;
      }

      if (pageRes.status === 'error') {
        renderStateView(
          container,
          'error',
          pageRes.message,
          function () { renderInspectorCard(container, ctx); },
          true
        );
        return;
      }

      if (pageRes.status === 'empty' || !pageRes.data || !Array.isArray(pageRes.data.items) || pageRes.data.items.length === 0) {
        renderStateView(
          container,
          'empty',
          pageRes.message,
          function () { renderInspectorCard(container, ctx); },
          true
        );
        return;
      }

      var items = pageRes.data.items;
      var voyage = ctx && ctx.voyage ? ctx.voyage : null;
      var matched = matchCorridorForVoyage(items, voyage);
      var target = matched || items[0];
      var p = parsePayload(target);
      var agg = (aggRes.status === 'ready' && aggRes.data) ? aggRes.data : null;

      var routeTitle = (p.origin_port && p.destination_port)
        ? p.origin_port + ' \u2192 ' + p.destination_port
        : (target.label || target.entity_key);

      var matchBadge = matched
        ? '<span class="cs-badge cs-badge-emerald">Matched Corridor</span>'
        : '<span class="cs-badge">Top Corridor</span>';

      var speedDeltaHtml = '';
      if (matched && voyage && isFinite(Number(voyage.average_speed_kts)) && isFinite(Number(p.avg_speed_kts))) {
        var diff = Number(voyage.average_speed_kts) - Number(p.avg_speed_kts);
        var sign = diff >= 0 ? '+' : '';
        speedDeltaHtml = ' <span style="color:' + (diff >= 0 ? '#34d399' : '#fbbf24') + '; font-size:11px;">(' + sign + diff.toFixed(1) + ' vs avg)</span>';
      }

      var footerLeft = agg
        ? escapeHtml(String(agg.distinct_entities || items.length)) + ' corridors &middot; ' + formatInt(agg.sum_metric) + ' total voyages'
        : escapeHtml(target.entity_key);

      container.innerHTML =
        '<div class="cs-inspector-card">' +
          '<div class="cs-inspector-head">' +
            '<div>' +
              '<div style="font-size:11px; color:#94A3B8; text-transform:uppercase; letter-spacing:0.05em;">Gold Corridor Benchmark</div>' +
              '<div class="cs-inspector-route">' + escapeHtml(routeTitle) + '</div>' +
            '</div>' +
            matchBadge +
          '</div>' +
          '<div class="cs-inspector-grid">' +
            '<div class="cs-inspector-stat">' +
              '<div class="cs-inspector-stat-label">Corridor Voyages</div>' +
              '<div class="cs-inspector-stat-val">' + formatInt(p.voyage_count !== undefined ? p.voyage_count : target.metric_value) + ' <span class="cs-muted">(' + formatInt(p.unique_vessels) + ' ships)</span></div>' +
            '</div>' +
            '<div class="cs-inspector-stat">' +
              '<div class="cs-inspector-stat-label">Avg Corridor Speed</div>' +
              '<div class="cs-inspector-stat-val">' + formatNum(p.avg_speed_kts, 1) + ' kts' + speedDeltaHtml + '</div>' +
            '</div>' +
            '<div class="cs-inspector-stat">' +
              '<div class="cs-inspector-stat-label">Avg Corridor Dist</div>' +
              '<div class="cs-inspector-stat-val">' + formatNum(p.avg_distance_nm, 1) + ' NM</div>' +
            '</div>' +
            '<div class="cs-inspector-stat">' +
              '<div class="cs-inspector-stat-label">Avg Prior Dwell</div>' +
              '<div class="cs-inspector-stat-val">' + formatHours(p.avg_prior_dwell_hrs) + '</div>' +
            '</div>' +
          '</div>' +
          '<div class="cs-inspector-foot">' +
            '<span>' + footerLeft + '</span>' +
            '<span class="cs-mono">' + escapeHtml(target.h3_res8 || '') + '</span>' +
          '</div>' +
        '</div>';
    });
  }

  /* -------------------------------------------------------------------------
   * Register Module into window.AnalyticRegistry
   * ------------------------------------------------------------------------- */
  if (window.AnalyticRegistry && typeof window.AnalyticRegistry.register === 'function') {
    window.AnalyticRegistry.register({
      id: MODULE_ID,
      title: 'Corridor Summary',
      goldTable: 'gold_analytic_events',
      analyticType: ANALYTIC_TYPE,
      ontologyInterface: 'IMaritimeAnalyticEvent',
      accentColor: ACCENT_COLOR,
      sidebarPage: {
        icon: 'alt_route',
        render: renderSidebarPage
      },
      mapLayer: {
        label: 'Corridor Summary',
        defaultEnabled: false,
        render: renderMapLayer
      },
      inspectorCard: {
        title: 'Corridor Summary',
        render: renderInspectorCard
      }
    });
  } else if (window.console && console.warn) {
    console.warn('[corridor_summary_plugin] window.AnalyticRegistry not found; module not registered.');
  }
})(window);
