/**
 * DataClient & WidgetHostContext — Phase 1 Lean Core Spine Data Layer
 *
 * Normalizes all Core Silver/Gold and Gold Analytic Envelope REST calls into
 * the 4-state contract:
 *   { status: 'ready' | 'empty' | 'permissionDenied' | 'error', data, message }
 *
 * Includes:
 *   - Phase 2 read-only Ontology Action stub (`executeAction`)
 *   - Foundry WidgetHostContext mock shim (`window.WidgetHostContext`)
 */
(function (window) {
  'use strict';

  function buildQueryString(params) {
    if (!params || typeof params !== 'object') return '';
    var sp = new URLSearchParams();
    var keys = Object.keys(params);
    for (var i = 0; i < keys.length; i++) {
      var k = keys[i];
      var v = params[k];
      if (v !== undefined && v !== null && v !== '') {
        sp.set(k, String(v));
      }
    }
    var qs = sp.toString();
    return qs ? '?' + qs : '';
  }

  function extractErrorMessage(body, fallback) {
    if (body && typeof body === 'object') {
      if (typeof body.message === 'string' && body.message.trim()) return body.message;
      if (typeof body.detail === 'string' && body.detail.trim()) return body.detail;
      if (typeof body.error === 'string' && body.error.trim()) return body.error;
    }
    if (typeof body === 'string' && body.trim()) return body.trim();
    return fallback;
  }

  function makeResult(status, data, message) {
    return {
      status: status,
      data: data === undefined ? null : data,
      message: message || ''
    };
  }

  function requestJson(url, emptyPredicate) {
    if (typeof window.fetch !== 'function') {
      return Promise.resolve(
        makeResult('error', null, 'Fetch API is not available in this environment')
      );
    }

    return window.fetch(url, {
      method: 'GET',
      headers: { 'Accept': 'application/json' },
      credentials: 'same-origin'
    })
      .then(function (response) {
        return response.text().then(function (rawText) {
          var parsed = null;
          if (rawText) {
            try {
              parsed = JSON.parse(rawText);
            } catch (e) {
              parsed = rawText;
            }
          }

          if (response.status === 401 || response.status === 403) {
            return makeResult(
              'permissionDenied',
              null,
              extractErrorMessage(
                parsed,
                'Permission denied (HTTP ' + response.status + ')'
              )
            );
          }

          if (!response.ok) {
            return makeResult(
              'error',
              null,
              extractErrorMessage(
                parsed,
                'Request failed (HTTP ' + response.status + (response.statusText ? ' ' + response.statusText : '') + ')'
              )
            );
          }

          if (parsed === null || typeof parsed === 'string') {
            return makeResult('error', null, 'Invalid JSON response from server');
          }

          var isEmpty = typeof emptyPredicate === 'function'
            ? Boolean(emptyPredicate(parsed))
            : false;

          if (isEmpty) {
            return makeResult('empty', parsed, 'No records available');
          }

          return makeResult('ready', parsed, '');
        });
      })
      .catch(function (err) {
        return makeResult(
          'error',
          null,
          err && err.message ? err.message : 'Network error'
        );
      });
  }

  function isPageEmpty(payload) {
    if (!payload || typeof payload !== 'object') return true;
    if (!Array.isArray(payload.items)) return true;
    return payload.items.length === 0;
  }

  function isArrayEmpty(payload) {
    return !Array.isArray(payload) || payload.length === 0;
  }

  var DataClient = {
    /**
     * GET /api/core/fleet
     * @param {Object} [opts] - { q, status, limit, offset }
     * @returns {Promise<{status, data: {total, limit, offset, items}, message}>}
     */
    fetchFleetPage: function (opts) {
      var o = opts || {};
      var qs = buildQueryString({
        q: o.q,
        status: o.status,
        limit: o.limit !== undefined ? o.limit : 50,
        offset: o.offset !== undefined ? o.offset : 0
      });
      return requestJson('/api/core/fleet' + qs, isPageEmpty);
    },

    /**
     * GET /api/core/fleet/aggregate
     * @returns {Promise<{status, data: {total_vessels, underway_vessels, moored_vessels, h3_cells_occupied, latest_utc}, message}>}
     */
    aggregateFleet: function () {
      return requestJson('/api/core/fleet/aggregate', function (payload) {
        return !payload || Number(payload.total_vessels || 0) <= 0;
      });
    },

    /**
     * GET /api/core/voyages
     * @param {Object} [opts] - { imo, limit, offset }
     * @returns {Promise<{status, data: {total, limit, offset, items}, message}>}
     */
    fetchVoyagesPage: function (opts) {
      var o = opts || {};
      var qs = buildQueryString({
        imo: o.imo,
        limit: o.limit !== undefined ? o.limit : 50,
        offset: o.offset !== undefined ? o.offset : 0
      });
      return requestJson('/api/core/voyages' + qs, isPageEmpty);
    },

    /**
     * GET /api/core/voyages/{voyageId}/track
     * @param {string} voyageId
     * @param {string|Object} [sourceFile]
     * @param {number} [limit]
     * @returns {Promise<{status, data: Array, message}>}
     */
    getVesselTrack: function (voyageId, sourceFile, limit) {
      if (!voyageId) {
        return Promise.resolve(makeResult('error', null, 'voyageId is required'));
      }
      var sf = sourceFile;
      var lim = limit;
      if (sourceFile && typeof sourceFile === 'object') {
        sf = sourceFile.sourceFile !== undefined ? sourceFile.sourceFile : sourceFile.source_file;
        lim = sourceFile.limit;
      }
      var qs = buildQueryString({
        source_file: sf,
        limit: lim !== undefined ? lim : 5000
      });
      var path = '/api/core/voyages/' + encodeURIComponent(String(voyageId)) + '/track' + qs;
      return requestJson(path, isArrayEmpty);
    },

    /**
     * GET /api/gold/analytics
     * @returns {Promise<{status, data: Array<{analytic_type, row_count, latest_utc}>, message}>}
     */
    fetchGoldCatalog: function () {
      return requestJson('/api/gold/analytics', isArrayEmpty);
    },

    /**
     * GET /api/gold/analytics/{analyticType}
     * @param {string} analyticType
     * @param {Object} [opts] - { entityKey, limit, offset }
     * @returns {Promise<{status, data: {total, limit, offset, items}, message}>}
     */
    fetchGoldAnalyticPage: function (analyticType, opts) {
      if (!analyticType) {
        return Promise.resolve(makeResult('error', null, 'analyticType is required'));
      }
      var o = opts || {};
      var qs = buildQueryString({
        entity_key: o.entityKey !== undefined ? o.entityKey : o.entity_key,
        limit: o.limit !== undefined ? o.limit : 50,
        offset: o.offset !== undefined ? o.offset : 0
      });
      var path = '/api/gold/analytics/' + encodeURIComponent(String(analyticType)) + qs;
      return requestJson(path, isPageEmpty);
    },

    /**
     * GET /api/gold/analytics/{analyticType}/aggregate
     * @param {string} analyticType
     * @param {Object} [opts] - { entityKey }
     * @returns {Promise<{status, data: {analytic_type, total_rows, distinct_entities, sum_metric, avg_metric, latest_utc}, message}>}
     */
    aggregateGoldAnalytic: function (analyticType, opts) {
      if (!analyticType) {
        return Promise.resolve(makeResult('error', null, 'analyticType is required'));
      }
      var o = opts || {};
      var qs = buildQueryString({
        entity_key: o.entityKey !== undefined ? o.entityKey : o.entity_key
      });
      var path = '/api/gold/analytics/' + encodeURIComponent(String(analyticType)) + '/aggregate' + qs;
      return requestJson(path, function (payload) {
        return !payload || Number(payload.total_rows || 0) <= 0;
      });
    },

    /**
     * Phase 2 Read-Only Ontology Action stub.
     * @param {string} actionName
     * @param {Object} [params]
     * @returns {{status: 'notImplemented', message: string}}
     */
    executeAction: function (actionName, params) {
      void actionName;
      void params;
      return {
        status: 'notImplemented',
        message: 'Foundry Ontology Action hook reserved for Phase 2'
      };
    }
  };

  /* -------------------------------------------------------------------------
   * WidgetHostContext Mock Shim (Foundry Workshop / Ontology Widget Bridge)
   * ------------------------------------------------------------------------- */
  var _widgetParams = Object.create(null);
  var _paramListeners = [];
  var _eventListeners = [];

  try {
    if (window.location && window.location.search) {
      var initSearch = new URLSearchParams(window.location.search);
      initSearch.forEach(function (val, key) {
        if (key !== 'key' && key !== 'api_key') {
          _widgetParams[key] = val;
        }
      });
    }
  } catch (e) {
    // Ignore URLSearchParams errors in restricted environments
  }

  function copyParams() {
    var out = {};
    var keys = Object.keys(_widgetParams);
    for (var i = 0; i < keys.length; i++) {
      out[keys[i]] = _widgetParams[keys[i]];
    }
    return out;
  }

  var WidgetHostContext = {
    getParams: function () {
      return copyParams();
    },

    setParam: function (k, v) {
      if (!k || typeof k !== 'string') return copyParams();
      if (v === undefined || v === null) {
        delete _widgetParams[k];
      } else {
        _widgetParams[k] = v;
      }
      var snap = copyParams();
      for (var i = 0; i < _paramListeners.length; i++) {
        try {
          _paramListeners[i](snap, k, v);
        } catch (err) {
          if (window.console && console.error) {
            console.error('[WidgetHostContext] param listener error:', err);
          }
        }
      }
      return snap;
    },

    emitEvent: function (name, payload) {
      var detail = {
        name: String(name || ''),
        payload: payload === undefined ? null : payload,
        timestamp: new Date().toISOString()
      };
      for (var i = 0; i < _eventListeners.length; i++) {
        try {
          _eventListeners[i](detail);
        } catch (err) {
          if (window.console && console.error) {
            console.error('[WidgetHostContext] event listener error:', err);
          }
        }
      }
      try {
        if (typeof window.CustomEvent === 'function' && typeof window.dispatchEvent === 'function') {
          window.dispatchEvent(new window.CustomEvent('simsim:widget-event', { detail: detail }));
        }
      } catch (e) {
        // Ignore CustomEvent dispatch issues in headless/non-DOM tests
      }
      return detail;
    },

    onParamChange: function (cb) {
      if (typeof cb !== 'function') return function () {};
      _paramListeners.push(cb);
      return function () {
        var idx = _paramListeners.indexOf(cb);
        if (idx !== -1) _paramListeners.splice(idx, 1);
      };
    },

    onEvent: function (cb) {
      if (typeof cb !== 'function') return function () {};
      _eventListeners.push(cb);
      return function () {
        var idx = _eventListeners.indexOf(cb);
        if (idx !== -1) _eventListeners.splice(idx, 1);
      };
    }
  };

  window.DataClient = DataClient;
  window.WidgetHostContext = WidgetHostContext;
})(window);
