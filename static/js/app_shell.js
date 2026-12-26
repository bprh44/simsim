/**
 * AIS Workspace - Shared Left-Sidebar Navigation Shell
 * Organized top-to-bottom by Medallion Data Storage Tier:
 *   - RAW       (data/raw/)        -> Route Studio
 *   - BRONZE    (data/bronze/)     -> Data Lake (Ingestion & DuckDB Pipeline)
 *   - SILVER    (data/silver/)     -> Voyages, spatA
 *   - GOLD      (data/gold/)       -> Fleet
 *   - REFERENCE (reference/)       -> Ports & H3
 *
 * Self-injects critical fixed-positioning CSS so the sidebar stays strictly
 * locked to the left viewport edge regardless of stylesheet load order or cache.
 */

(function () {
  'use strict';

  const STORAGE_KEY = 'simsim_sidebar_collapsed';
  const STYLE_ID = 'ais-app-shell-critical-css';
  const pathname = window.location.pathname.replace(/\\/g, '/');
  const isSpatA = pathname.includes('/spatA/') || pathname.endsWith('/spatA');
  const rootPrefix = isSpatA ? '../' : './';

  const CRITICAL_CSS = `
    :root {
      --shell-sidebar-width: 220px;
    }
    body.shell-collapsed {
      --shell-sidebar-width: 64px;
    }
    aside.sidebar-solid-container {
      position: fixed !important;
      top: 0 !important;
      left: 0 !important;
      bottom: 0 !important;
      width: var(--shell-sidebar-width) !important;
      height: 100vh !important;
      margin: 0 !important;
      padding: 0 !important;
      border-radius: 0 !important;
      background-color: #0D1117 !important;
      border-right: 1px solid rgba(255, 255, 255, 0.09) !important;
      z-index: 1200 !important;
      box-sizing: border-box !important;
      display: flex !important;
      flex-direction: column !important;
      justify-content: space-between !important;
      transition: width 0.24s cubic-bezier(0.16, 1, 0.3, 1);
    }
    .app-shell-main,
    body.has-app-shell .pl-64 {
      margin-left: var(--shell-sidebar-width) !important;
      padding-left: 0 !important;
      width: calc(100% - var(--shell-sidebar-width)) !important;
      min-height: 100vh;
      box-sizing: border-box !important;
      transition: margin-left 0.24s cubic-bezier(0.16, 1, 0.3, 1),
                  width 0.24s cubic-bezier(0.16, 1, 0.3, 1);
    }
    .sidebar-nav-item {
      --item-accent-color: #38bdf8;
      position: relative;
      display: flex;
      align-items: center;
      transform: translateX(0);
      transition: transform 0.24s cubic-bezier(0.16, 1, 0.3, 1),
                  box-shadow 0.24s ease,
                  border-color 0.24s ease,
                  background-color 0.24s ease;
      cursor: pointer;
      text-decoration: none;
    }
    .sidebar-nav-item:hover {
      transform: translateX(6px);
      background-color: #151B24;
      border-color: var(--item-accent-color) !important;
      box-shadow: 0 6px 20px -2px rgba(56, 189, 248, 0.18), 0 2px 6px -1px rgba(0, 0, 0, 0.12);
    }
    .sidebar-nav-item:hover .item-icon-box {
      transform: scale(1.1) rotate(1deg);
      box-shadow: 0 0 12px var(--item-accent-color);
    }
    .sidebar-nav-item.active {
      transform: translateX(4px);
      background-color: rgba(56, 189, 248, 0.10);
      border-color: var(--item-accent-color) !important;
      color: #ffffff;
    }
    .sidebar-nav-item.active:hover {
      transform: translateX(8px);
    }
    .shell-tier-divider {
      display: none;
    }
    body.shell-collapsed .shell-hide-collapsed {
      display: none !important;
    }
    body.shell-collapsed .shell-tier-divider {
      display: block;
      height: 1px;
      background: rgba(255, 255, 255, 0.07);
      margin: 6px 8px;
    }
    body.shell-collapsed .shell-brand-row,
    body.shell-collapsed .sidebar-nav-item {
      justify-content: center !important;
      padding-left: 0 !important;
      padding-right: 0 !important;
    }
    body.shell-collapsed .sidebar-nav-item:hover {
      transform: translateX(4px) scale(1.08);
    }
    body.shell-collapsed .sidebar-nav-item[data-tooltip]:hover::after {
      content: attr(data-tooltip);
      position: absolute;
      left: calc(100% + 12px);
      top: 50%;
      transform: translateY(-50%);
      background: #0D1117;
      color: #F8FAFC;
      border: 1px solid rgba(56, 189, 248, 0.45);
      border-radius: 6px;
      padding: 4px 10px;
      font-size: 12px;
      font-family: 'Urbanist', sans-serif;
      font-weight: 600;
      white-space: nowrap;
      box-shadow: 0 8px 20px rgba(0, 0, 0, 0.65);
      pointer-events: none;
      z-index: 2000;
    }
  `;

  function ensureCriticalStyles() {
    if (!document.getElementById(STYLE_ID)) {
      const styleEl = document.createElement('style');
      styleEl.id = STYLE_ID;
      styleEl.textContent = CRITICAL_CSS;
      document.head.appendChild(styleEl);
    }
  }

  function resolveActiveKey() {
    if (pathname.includes('ports.html') || pathname.endsWith('/ports')) {
      return 'ports';
    }
    if (isSpatA) {
      return 'spata';
    }
    if (pathname.includes('route.html') || pathname.includes('index.html') || pathname.endsWith('/simulator') || (pathname.endsWith('/') && !isSpatA)) {
      return 'studio';
    }
    const hash = (window.location.hash || '').replace('#', '');
    if (hash === 'fleet' || hash === 'fleet-overview') {
      return 'fleet';
    }
    if (hash === 'datalake') {
      return 'datalake';
    }
    return 'viewer';
  }

  let activeKey = resolveActiveKey();
  let clockTimer = null;

  const tierGroups = [
    {
      tier: 'Raw',
      dotColor: '#94a3b8',
      accentColor: '#94a3b8',
      items: [
        {
          key: 'studio',
          label: 'Route Studio',
          icon: 'route',
          url: `${rootPrefix}route.html`
        }
      ]
    },
    {
      tier: 'Bronze',
      dotColor: '#fbbf24',
      accentColor: '#fbbf24',
      items: [
        {
          key: 'datalake',
          label: 'Data Lake',
          icon: 'database',
          url: `${rootPrefix}viewer.html#datalake`,
          view: 'datalake'
        }
      ]
    },
    {
      tier: 'Silver',
      dotColor: '#38bdf8',
      accentColor: '#38bdf8',
      items: [
        {
          key: 'viewer',
          label: 'Voyages',
          icon: 'radar',
          url: `${rootPrefix}viewer.html`,
          view: 'voyage-telemetry'
        },
        {
          key: 'spata',
          label: 'spatA',
          icon: 'analytics',
          url: isSpatA ? './index.html' : `${rootPrefix}spatA/index.html`
        }
      ]
    },
    {
      tier: 'Gold',
      dotColor: '#34d399',
      accentColor: '#34d399',
      items: [
        {
          key: 'fleet',
          label: 'Fleet',
          icon: 'directions_boat',
          url: `${rootPrefix}viewer.html#fleet`,
          view: 'fleet-overview'
        }
      ]
    },
    {
      tier: 'Reference',
      dotColor: '#818cf8',
      accentColor: '#818cf8',
      items: [
        {
          key: 'ports',
          label: 'Ports & H3',
          icon: 'anchor',
          url: `${rootPrefix}ports.html`
        }
      ]
    }
  ];

  function isCollapsed() {
    return document.body.classList.contains('shell-collapsed');
  }

  function renderSidebarHtml() {
    const collapsed = isCollapsed();
    const toggleIcon = collapsed ? 'left_panel_open' : 'left_panel_close';
    const toggleTitle = collapsed ? 'Expand sidebar' : 'Collapse sidebar';

    const groupsHtml = tierGroups.map((group, gIdx) => {
      const dividerHtml = gIdx > 0 ? '<div class="shell-tier-divider"></div>' : '';
      const headerHtml = `
        <div class="shell-hide-collapsed flex items-center gap-1.5 px-2.5 pt-2 pb-0.5 text-[10px] font-mono uppercase tracking-wider text-slate-500">
          <span class="w-1.5 h-1.5 rounded-full" style="background-color: ${group.dotColor};"></span>
          <span>${group.tier}</span>
        </div>
      `;

      const itemsHtml = group.items.map(item => {
        const isActive = item.key === activeKey;
        const itemClass = isActive
          ? 'sidebar-nav-item active justify-between px-3 py-2 rounded-lg text-white border select-none'
          : 'sidebar-nav-item justify-between px-3 py-2 rounded-lg text-slate-400 border border-white/[0.04] bg-white/[0.015] select-none hover:text-white';
        const viewAttr = item.view ? ` data-view="${item.view}"` : '';
        const iconStyle = isActive ? `color: ${group.accentColor};` : '';

        return `
          <a href="${item.url}" class="${itemClass} group"${viewAttr} data-tooltip="${item.label} (${group.tier})" style="--item-accent-color: ${group.accentColor};">
            <span class="flex items-center gap-2.5 text-[13px] font-medium">
              <span class="material-symbols-outlined text-[18px] text-slate-400 group-hover:text-white item-icon-box rounded p-0.5 transition-transform" style="${iconStyle}">${item.icon}</span>
              <span class="shell-hide-collapsed">${item.label}</span>
            </span>
          </a>
        `;
      }).join('');

      return `
        ${dividerHtml}
        <div class="space-y-1">
          ${headerHtml}
          ${itemsHtml}
        </div>
      `;
    }).join('');

    return `
      <div class="flex flex-col p-2.5 gap-1.5">
        <div class="shell-brand-row flex items-center justify-between px-2 py-2 border-b border-white/[0.07]">
          <a href="${rootPrefix}viewer.html" class="shell-hide-collapsed flex items-center gap-2 text-white no-underline select-none">
            <span class="material-symbols-outlined text-[#38bdf8] text-[20px]">explore</span>
            <span class="font-semibold text-sm tracking-tight">AIS Telemetry</span>
          </a>
          <button type="button" id="btn-shell-collapse" class="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/[0.06] transition cursor-pointer" title="${toggleTitle}">
            <span class="material-symbols-outlined text-[18px]">${toggleIcon}</span>
          </button>
        </div>

        <nav class="space-y-1" id="sidebar-nav">
          ${groupsHtml}
        </nav>
      </div>

      <div class="p-3 border-t border-white/[0.06] text-[11px] font-mono text-slate-500 flex items-center justify-between select-none">
        <span class="shell-hide-collapsed">UTC</span>
        <span class="text-slate-400 mx-auto sm:mx-0" id="shell-clock-zulu">--:--:--</span>
      </div>
    `;
  }

  function updateClock() {
    const clockEl = document.getElementById('shell-clock-zulu');
    if (clockEl) {
      clockEl.textContent = new Date().toISOString().substring(11, 19);
    }
  }

  function toggleSidebarCollapse() {
    const next = !isCollapsed();
    document.body.classList.toggle('shell-collapsed', next);
    try {
      localStorage.setItem(STORAGE_KEY, next ? '1' : '0');
    } catch (e) {}
    mountAppShell();
    setTimeout(() => {
      window.dispatchEvent(new Event('resize'));
    }, 260);
  }

  function mountAppShell() {
    ensureCriticalStyles();
    document.body.classList.add('has-app-shell');

    const headerEl = document.querySelector('header');
    if (headerEl) {
      headerEl.remove();
    }

    let asideEl = document.querySelector('aside.sidebar-solid-container') || document.querySelector('aside:not(.sidebar)');
    if (!asideEl) {
      asideEl = document.createElement('aside');
      document.body.prepend(asideEl);
    }

    asideEl.className = 'fixed top-0 left-0 bottom-0 sidebar-solid-container flex flex-col justify-between select-none';
    asideEl.innerHTML = renderSidebarHtml();

    const btnCollapse = document.getElementById('btn-shell-collapse');
    if (btnCollapse) {
      btnCollapse.addEventListener('click', toggleSidebarCollapse);
    }

    updateClock();
    if (!clockTimer) {
      clockTimer = setInterval(updateClock, 1000);
    }
  }

  ensureCriticalStyles();

  try {
    if (localStorage.getItem(STORAGE_KEY) === '1') {
      document.body.classList.add('shell-collapsed');
    }
  } catch (e) {}

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', mountAppShell);
  } else {
    mountAppShell();
  }

  window.addEventListener('hashchange', () => {
    activeKey = resolveActiveKey();
    mountAppShell();
  });

  window.AppShell = {
    setActivePage: function (pageKey) {
      activeKey = pageKey;
      mountAppShell();
    },
    getActivePage: function () {
      return activeKey;
    },
    toggleCollapse: toggleSidebarCollapse
  };
})();
