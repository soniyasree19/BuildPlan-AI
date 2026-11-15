/*  bp3d-glue.js — connects BuildPlan AI's 3D page to bp3d-viewer.js
 *  Load AFTER script.js and House3d.js (see index.html changes).
 *  If the viewer says it cannot find your layout, set the source yourself:
 *      window.BP3D_LAYOUT_SOURCE = () => yourGeneratedPlanVariable;
 */
(function () {
  'use strict';
  const GUESSES = ['currentPlan', 'currentLayout', 'generatedPlan', 'planData', 'lastPlan', 'currentHouse', 'plan', 'layout', 'state', 'appState'];
  const FEET = 0.3048;                       // the wizard collects plot size in feet
  let viewer = null, lastKey = '';
  const mountOpts = () => ({ unitScale: 1, style: wizStyle(), onSelect: i => {                       // keep the Room Details panel in sync (it only knows the active floor)
      const m = roomMap[i]; if (!m || typeof selectRoom !== 'function') return;
      if (typeof activeFloor !== 'undefined' && m.floor !== activeFloor) return;
      selectRoom(m.local);
    } });
  const wizStyle = () => (document.getElementById('style') || {}).value || undefined;

  const css = document.createElement('style');
  css.textContent = '#threeD .seg-tabs,#threeD .three-shell,#threeD>.page-head{display:none!important}' +
    '#bp3dMount{height:calc(100vh - 56px);min-height:560px}';
  document.head.appendChild(css);

  function unwrap(o) {                       // accept {rooms}, {floors}, or a wrapper holding one
    if (!o || typeof o !== 'object') return null;
    if (Array.isArray(o.rooms) || Array.isArray(o.floors)) return o;
    for (const k of ['layout', 'plan', 'result', 'data', 'house', 'currentPlan']) { const r = unwrap(o[k]); if (r) return r; }
    return null;
  }
  // The 2D renderer (floorplan_svg.py, patched by apply_bp3d_patch.py) embeds its doors, windows, openings and
  // furniture in <g id="bp3d-data">. Reading it makes the 3D identical to the 2D drawing.
  function svgFor(res, i) {
    const d = res.data || {}, arr = d.floorplan_svgs;
    if (Array.isArray(arr) && arr[i] != null) { const e = arr[i]; return typeof e === 'string' ? e : (e && e.svg) || null; }
    return i === 0 ? (d.floorplan_svg || null) : null;
  }
  function exported(svg) {
    if (!svg || svg.indexOf('bp3d-data') < 0) return null;
    try {
      const n = new DOMParser().parseFromString(svg, 'image/svg+xml').getElementById('bp3d-data'); if (!n) return null;
      return { ops: JSON.parse(n.getAttribute('data-openings') || '[]'), furn: JSON.parse(n.getAttribute('data-furniture') || '[]') };
    } catch (e) { console.warn('[bp3d] could not read 2D export', e); return null; }
  }
  let roomMap = [];                          // viewer room index -> { floor, local index in that floor }
  function geometryLayout(layoutOverride, svgSource) {                // all floors, straight from the generated plan (feet)
    const res = (typeof currentResult !== 'undefined' && currentResult) || window.buildPlanResult;
    const lay = layoutOverride || (res && res.data && res.data.layout); if (!lay) return null;
    const plans = (Array.isArray(lay.floor_plans) && lay.floor_plans.length) ? lay.floor_plans : [{ rooms: lay.rooms || [] }];
    const rooms = [], map = [];
    plans.forEach((fp, fi) => (fp.rooms || []).forEach((r, li) => {
      rooms.push({ name: r.name || ('Room ' + (rooms.length + 1)), x: r.x, y: r.y, width: r.width, depth: r.length, floor: fi });
      map.push({ floor: fi, local: li });
    }));
    if (!rooms.length) return null;
    roomMap = map;
    const plot = lay.plot || {}, openings = [], furniture = [];
    const sres = svgSource || res;
    if (sres) plans.forEach((fp, fi) => { const ex = exported(svgFor(sres, fi)); if (!ex) return;
      ex.ops.forEach(o => openings.push(Object.assign({ level: fi }, o))); ex.furn.forEach(f => furniture.push(Object.assign({ level: fi }, f))); });
    return { name: 'BuildPlan AI Project', units: plot.unit || 'ft', plot_width: lay.plot_width || plot.width || (res && res.input && res.input.plotWidth),
      plot_depth: lay.plot_length || plot.length || (res && res.input && res.input.plotLength), rooms, openings, furniture };
  }
  function findLayout() {
    if (typeof window.BP3D_LAYOUT_SOURCE === 'function') return unwrap(window.BP3D_LAYOUT_SOURCE());
    const gl = geometryLayout(); if (gl) return gl;
    if (window.__bp3dLast) return window.__bp3dLast;
    for (const n of GUESSES) { try { const r = unwrap(window[n]); if (r) return r; } catch (e) {} }
    return null;
  }
  function addMissingPlotSize(layout) {
    if (!layout.units) layout = Object.assign({}, layout, { units: 'ft' });   // this app's plans are in feet      // use the wizard inputs only if the layout lacks plot size
    if (layout.plot || layout.plot_width || layout.plotWidth) return layout;
    const w = parseFloat((document.getElementById('plotWidth') || {}).value), d = parseFloat((document.getElementById('plotLength') || {}).value);
    return (w > 0 && d > 0) ? Object.assign({}, layout, { plot_width: w, plot_depth: d }) : layout;
  }
  function sync(force) {
    const host = document.getElementById('bp3dMount'); if (!host || !window.BP3D) return;
    const layout = findLayout();
    if (!layout) {
      if (viewer) { viewer.dispose(); viewer = null; lastKey = ''; }
      host.innerHTML = '<div style="padding:40px;text-align:center;color:#1f2430"><h3>No plan to show yet</h3>' +
        '<p>Generate a house plan first. If you already did, the 3D viewer could not find the plan data — ' +
        'set <code>window.BP3D_LAYOUT_SOURCE = () =&gt; yourPlanVariable</code>.</p>' +
        '<button class="btn-primary" onclick="showPage(\'planner\')">Create a plan</button></div>';
      return;
    }
    const L = addMissingPlotSize(layout); let key; try { key = JSON.stringify(L) + JSON.stringify(typeof roomThemes !== 'undefined' ? roomThemes : {}); } catch (e) { key = String(Date.now()); }
    if (!force && viewer && key === lastKey) return;
    lastKey = key;
    if (!viewer) viewer = BP3D.mount(host, L, mountOpts());
    else viewer.update(L, wizStyle());
  }

  // Refresh whenever the 3D page is opened (covers new plans and applied improvements)
  const orig = window.showPage;
  if (typeof orig === 'function') {
    window.showPage = function (id) { const r = orig.apply(this, arguments); if (id === 'threeD') setTimeout(() => sync(false), 40); return r; };
  } else console.warn('[bp3d] showPage() not found; call bp3dRefresh() manually.');


  /* ---- Take over the "3D View" tab inside the Generated House Plan result ----
     Your existing builder (bp3DBuildInto / build3DInto) is wrapped: we find the container element and the
     plan among its arguments, then mount the new viewer there instead of the old renderer. */
  const hosts = new Map();                              // container element -> viewer
  function prune() { hosts.forEach((v, el) => { if (!el.isConnected) { try { v.dispose(); } catch (e) {} hosts.delete(el); } }); }
  function mountInto(el, layout) {
    prune();
    const L = addMissingPlotSize(layout);
    if (!el.style.height && !el.clientHeight) el.style.height = '560px';
    if (hosts.has(el)) hosts.get(el).update(L, wizStyle());
    else hosts.set(el, BP3D.mount(el, L, mountOpts()));
  }
  ['bp3DBuildInto', 'build3DInto', 'buildThreeHouse'].forEach(name => {
    const orig3 = window[name];
    if (typeof orig3 !== 'function' || orig3.__bp3d) return;
    const wrapped = function () {
      const args = Array.prototype.slice.call(arguments);
      const el = args.find(a => a instanceof HTMLElement) || (typeof args[0] === 'string' ? document.getElementById(args[0]) : null);
      const layout = args.map(unwrap).find(Boolean) || findLayout();
      if (el && el.id === 'house3d' && window.BP3D) { sync(false); return; }   // sidebar page: new viewer lives in #bp3dMount
      if (el && layout && window.BP3D) {
        try { mountInto(el, layout); return; } catch (e) { console.error('[bp3d] mount failed, using legacy renderer', e); }
      }
      return orig3.apply(this, arguments);              // fall back to the old renderer
    };
    wrapped.__bp3d = true; window[name] = wrapped;
  });


  /* ---- Name-independent takeover ----
     1) remember the newest plan-like JSON returned by the backend (fetch)
     2) when a legacy 3D canvas appears in the plan result, hide its card and mount the new viewer beside it */
  const _fetch = window.fetch;
  if (typeof _fetch === 'function') window.fetch = function () {
    return _fetch.apply(this, arguments).then(function (r) {
      try { r.clone().json().then(function (j) { const l = unwrap(j); if (l) window.__bp3dLast = l; }).catch(function () {}); } catch (e) {}
      return r;
    });
  };
  function takeOver(stage) {
    const layout = findLayout(); if (!layout || !window.BP3D) return;
    const host = document.createElement('div'); host.id = 'bp3dResultMount'; host.style.cssText = 'height:600px;margin:0 0 12px';
    stage.parentNode.insertBefore(host, stage); stage.style.display = 'none';
    try { mountInto(host, layout); } catch (e) { console.error('[bp3d] takeover failed', e); host.remove(); stage.style.display = ''; }
  }
  let scanning = false;
  new MutationObserver(function () {
    if (scanning) return;
    const res = document.getElementById('plannerResult'); if (!res) return;
    res.querySelectorAll('canvas').forEach(function (cv) {
      if (cv.closest('.bp3d') || cv.dataset.bpSeen) return;
      let st = cv.parentElement; while (st && st !== res && !/Cutaway/.test(st.textContent || '')) st = st.parentElement;
      if (!st || st === res) return;
      cv.dataset.bpSeen = '1';
      setTimeout(function () { scanning = true; try { takeOver(st); } finally { scanning = false; } }, 150);
    });
  }).observe(document.body, { childList: true, subtree: true });


  /* ---- AI Assistant: when a validated change is applied, update the shared plan data, then rebuild 2D + 3D
     and offer a Previous / Updated toggle. (assistant.js fires "buildplan:layout-updated" after /assistant/apply.) ---- */
  function banner(host, v, prevL, newL, diff) {
    const root = host && host.querySelector && host.querySelector('.bp3d'); if (!root || !prevL || !newL) return;
    const old = root.querySelector('.bp3d-cmp'); if (old) old.remove();
    const b = document.createElement('div'); b.className = 'bp3d-cmp';
    b.style.cssText = 'position:absolute;left:50%;top:58px;transform:translateX(-50%);z-index:6;background:#fff;border:1px solid #d3d7de;border-radius:8px;padding:6px 10px;box-shadow:0 4px 14px rgba(20,40,75,.2);font:12px system-ui,sans-serif;display:flex;gap:8px;align-items:center;max-width:90%';
    const msg = document.createElement('span'); msg.textContent = 'Layout updated' + (diff ? ': ' + diff : ''); msg.style.cssText = 'overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:360px';
    const mk = (label, L) => { const k = document.createElement('button'); k.textContent = label; k.style.cssText = 'border:1px solid #14284b;background:#fff;color:#14284b;border-radius:6px;padding:3px 9px;cursor:pointer';
      k.onclick = () => { v.update(L, wizStyle()); b.querySelectorAll('button').forEach(x => { x.style.background = '#fff'; x.style.color = '#14284b'; }); k.style.background = '#14284b'; k.style.color = '#fff'; root.appendChild(b); };
      return k; };
    const bp = mk('Previous', prevL), bn = mk('Updated', newL); bn.style.background = '#14284b'; bn.style.color = '#fff';
    const x = document.createElement('button'); x.textContent = '×'; x.setAttribute('aria-label', 'Dismiss'); x.style.cssText = 'border:0;background:none;cursor:pointer;font-size:15px'; x.onclick = () => b.remove();
    b.append(msg, bp, bn, x); root.appendChild(b);
  }
  document.addEventListener('buildplan:layout-updated', function (e) {
    const p = (e && e.detail) || {};
    const res = (typeof currentResult !== 'undefined' && currentResult) || window.buildPlanResult;
    if (!res || !res.data || !p.layout) return;
    const lvl0 = (typeof activeFloor !== 'undefined') ? activeFloor : 0;
    const prevL = geometryLayout(JSON.parse(JSON.stringify(res.data.layout || {})), { data: { floorplan_svgs: res.data.floorplan_svgs, floorplan_svg: res.data.floorplan_svg } });
    res.data.layout = p.layout;                                           // the single source for 2D and 3D
    const plans = p.layout.floor_plans;
    if (Array.isArray(plans) && plans.length) { const f = plans[Math.min(lvl0, plans.length - 1)]; if (f && f.rooms) res.data.layout.rooms = f.rooms; }
    if (Array.isArray(p.floorplan_svgs) && p.floorplan_svgs.length) {
      res.data.floorplan_svgs = p.floorplan_svgs;
      const f = p.floorplan_svgs[Math.min(lvl0, p.floorplan_svgs.length - 1)], svg = typeof f === 'string' ? f : f && f.svg;
      if (svg) res.data.floorplan_svg = svg;
    }
    const newL = geometryLayout(), diff = Array.isArray(p.diff) ? p.diff.join('; ') : '';
    // result tab: re-render from the updated data and return to the tab the user was on
    if (document.getElementById('resultVisual') && typeof renderResult === 'function') {
      const tabs = Array.from(document.querySelectorAll('.view-tab')), idx = Math.max(0, tabs.findIndex(b => b.classList.contains('active')));
      try { renderResult(); const nt = document.querySelectorAll('.view-tab'); if (idx > 0 && nt[idx]) nt[idx].click(); } catch (err) { console.warn('[bp3d] result refresh failed', err); }
    }
    hosts.forEach(function (v, el) { if (el.isConnected) banner(el, v, prevL, newL, diff); });
    if (viewer) { const host = document.getElementById('bp3dMount'); lastKey = ''; viewer.update(newL, wizStyle()); banner(host, viewer, prevL, newL, diff); }
  });

  window.bp3dRefresh = () => sync(true);     // call after generating a plan or applying an improvement
  window.bp3dViewer = () => viewer;
})();