/**
 * AnalyticRegistry — Unified 3-Slot AnalyticModule Registry
 *
 * Phase 1 Lean Core Spine plugin registry for Gold analytic modules.
 * Each registered module conforms to the 3-slot AnalyticModule contract:
 *   {
 *     id: string,
 *     title: string,
 *     goldTable: string,
 *     analyticType: string,
 *     ontologyInterface?: 'IMaritimeAnalyticEvent' | string,
 *     accentColor?: string,
 *     sidebarPage?: { icon: string, render(container, ctx) },
 *     mapLayer?: { label: string, defaultEnabled?: boolean, render(layerGroup, ctx) },
 *     inspectorCard?: { title: string, render(container, ctx) }
 *   }
 */
(function (window) {
  'use strict';

  var _modules = [];
  var _byId = Object.create(null);
  var _listeners = [];

  function cloneModuleList(filterFn) {
    var out = [];
    for (var i = 0; i < _modules.length; i++) {
      var mod = _modules[i];
      if (!filterFn || filterFn(mod)) {
        out.push(mod);
      }
    }
    return out;
  }

  function notifyListeners(eventType, mod) {
    var snapshot = cloneModuleList(null);
    for (var i = 0; i < _listeners.length; i++) {
      try {
        _listeners[i](snapshot, eventType, mod);
      } catch (err) {
        if (window.console && console.error) {
          console.error('[AnalyticRegistry] onChange listener error:', err);
        }
      }
    }
  }

  function validateAndNormalize(mod) {
    if (!mod || typeof mod !== 'object') {
      throw new Error('AnalyticRegistry.register: module must be an object');
    }
    if (!mod.id || typeof mod.id !== 'string') {
      throw new Error('AnalyticRegistry.register: module.id is required');
    }
    if (!mod.title || typeof mod.title !== 'string') {
      throw new Error('AnalyticRegistry.register: module.title is required');
    }

    var normalized = {
      id: mod.id.trim(),
      title: mod.title.trim(),
      goldTable: typeof mod.goldTable === 'string' && mod.goldTable.trim()
        ? mod.goldTable.trim()
        : 'gold_analytic_events',
      analyticType: typeof mod.analyticType === 'string' && mod.analyticType.trim()
        ? mod.analyticType.trim()
        : mod.id.trim(),
      ontologyInterface: typeof mod.ontologyInterface === 'string' && mod.ontologyInterface.trim()
        ? mod.ontologyInterface.trim()
        : 'IMaritimeAnalyticEvent',
      accentColor: typeof mod.accentColor === 'string' && mod.accentColor.trim()
        ? mod.accentColor.trim()
        : '#38bdf8'
    };

    if (mod.sidebarPage && typeof mod.sidebarPage.render === 'function') {
      normalized.sidebarPage = {
        icon: typeof mod.sidebarPage.icon === 'string' ? mod.sidebarPage.icon : 'analytics',
        render: mod.sidebarPage.render
      };
    }

    if (mod.mapLayer && typeof mod.mapLayer.render === 'function') {
      normalized.mapLayer = {
        label: typeof mod.mapLayer.label === 'string' && mod.mapLayer.label.trim()
          ? mod.mapLayer.label.trim()
          : normalized.title,
        defaultEnabled: Boolean(mod.mapLayer.defaultEnabled),
        render: mod.mapLayer.render
      };
    }

    if (mod.inspectorCard && typeof mod.inspectorCard.render === 'function') {
      normalized.inspectorCard = {
        title: typeof mod.inspectorCard.title === 'string' && mod.inspectorCard.title.trim()
          ? mod.inspectorCard.title.trim()
          : normalized.title,
        render: mod.inspectorCard.render
      };
    }

    return normalized;
  }

  var AnalyticRegistry = {
    /**
     * Register (or replace by id) an AnalyticModule implementing any subset
     * of the 3 slots: sidebarPage, mapLayer, inspectorCard.
     */
    register: function (mod) {
      var normalized = validateAndNormalize(mod);
      if (Object.prototype.hasOwnProperty.call(_byId, normalized.id)) {
        for (var i = 0; i < _modules.length; i++) {
          if (_modules[i].id === normalized.id) {
            _modules[i] = normalized;
            break;
          }
        }
      } else {
        _modules.push(normalized);
      }
      _byId[normalized.id] = normalized;
      notifyListeners('register', normalized);
      return normalized;
    },

    /** Return all registered AnalyticModule descriptors in registration order. */
    list: function () {
      return cloneModuleList(null);
    },

    /** Return a single AnalyticModule by id, or null if not registered. */
    get: function (id) {
      if (!id || typeof id !== 'string') return null;
      return Object.prototype.hasOwnProperty.call(_byId, id) ? _byId[id] : null;
    },

    /** Return all registered modules that implement the sidebarPage slot. */
    getSidebarModules: function () {
      return cloneModuleList(function (mod) {
        return Boolean(mod.sidebarPage && typeof mod.sidebarPage.render === 'function');
      });
    },

    /** Return all registered modules that implement the mapLayer slot. */
    getMapLayerModules: function () {
      return cloneModuleList(function (mod) {
        return Boolean(mod.mapLayer && typeof mod.mapLayer.render === 'function');
      });
    },

    /** Return all registered modules that implement the inspectorCard slot. */
    getInspectorCardModules: function () {
      return cloneModuleList(function (mod) {
        return Boolean(mod.inspectorCard && typeof mod.inspectorCard.render === 'function');
      });
    },

    /**
     * Subscribe to registry changes. Returns an unsubscribe function.
     * Callback receives (modules, eventType, module).
     */
    onChange: function (cb) {
      if (typeof cb !== 'function') {
        return function () {};
      }
      _listeners.push(cb);
      return function unsubscribe() {
        var idx = _listeners.indexOf(cb);
        if (idx !== -1) {
          _listeners.splice(idx, 1);
        }
      };
    }
  };

  window.AnalyticRegistry = AnalyticRegistry;
})(window);
