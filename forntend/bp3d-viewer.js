/*  BuildPlan AI — 3D viewer module (bp3d-viewer.js)
 *  Requires: global THREE (r128+). Uses THREE.OrbitControls if present, else a built-in orbit controller.
 *  Usage:    const v = BP3D.mount(containerEl, layoutJson, {style:'modern'});
 *            v.update(newLayout);  v.dispose();
 *  Conceptual architectural visualization — not a construction-ready or structurally certified design.
 */
(function (global) {
'use strict';
const T = global.THREE;
const H = 3.0, SLAB = 0.2, WC = 0.15;
const FLOORS = ['Ground Floor', 'First Floor', 'Second Floor', 'Third Floor'];
const STYLES = {
  modern:       { roof: 'flat',  wall: 0xe9e7e2, accent: 0x2b2f36, glaze: 1.0, trim: 0x2b2f36 },
  minimalist:   { roof: 'flat',  wall: 0xdedcd7, accent: 0xbfc3c7, glaze: 0.7, trim: 0x8d9296 },
  contemporary: { roof: 'hip',   wall: 0xe6dfd2, accent: 0x8a6642, glaze: 0.85, trim: 0x3b3f45 },
  traditional:  { roof: 'gable', wall: 0xeadfc8, accent: 0x9a4b32, glaze: 0.6, trim: 0x5a3a28 },
  luxury:       { roof: 'flat',  wall: 0xd9d4c8, accent: 0x6b5b45, glaze: 1.2, trim: 0x20242a, balcony: true }
};
const CSS = `
.bp3d{position:relative;display:grid;grid-template-columns:220px 1fr 250px;grid-template-rows:48px minmax(0,1fr) auto;height:min(78vh,780px);min-height:520px;
 font:13px/1.4 system-ui,Segoe UI,sans-serif;color:#1f2430;background:#f4f5f7;border-radius:10px;overflow:hidden}
.bp3d button,.bp3d select{font:inherit;border:1px solid #d3d7de;background:#fff;color:#1f2430;border-radius:6px;padding:5px 10px;cursor:pointer}
.bp3d button:hover{background:#eef1f7}.bp3d button.on{background:#14284b;color:#fff;border-color:#14284b}
.bp3d .top{grid-column:1/4;display:flex;gap:6px;align-items:center;padding:0 12px;background:#14284b;color:#fff}
.bp3d .top b{margin-right:8px}.bp3d .top small{opacity:.75;margin-right:auto}
.bp3d .top button{background:#1f3a69;color:#fff;border-color:#2c4d85}.bp3d .top button.on{background:#fff;color:#14284b}
.bp3d .side{background:#fff;padding:10px;overflow:auto;min-height:0;border-right:1px solid #e1e4ea}
.bp3d .props{background:#fff;padding:12px;overflow:auto;min-height:0;border-left:1px solid #e1e4ea}
.bp3d h4{margin:8px 0 6px;font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:#5b6577}
.bp3d .side button{display:block;width:100%;text-align:left;margin-bottom:4px}
.bp3d .vp{position:relative;min-height:0;overflow:hidden;background:#dde1e7}.bp3d canvas{display:block;width:100%;height:100%}
.bp3d .bot{grid-column:1/4;display:flex;gap:6px;align-items:center;flex-wrap:wrap;padding:0 12px;background:#fff;border-top:1px solid #e1e4ea}
.bp3d .msg{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;text-align:center;padding:24px;background:rgba(244,245,247,.92);font-weight:600;z-index:5}
.bp3d .msg.err{color:#a12626}.bp3d .disc{position:absolute;left:8px;bottom:6px;font-size:11px;color:#3a4252;background:rgba(255,255,255,.75);padding:2px 8px;border-radius:4px}
.bp3d .warn{font-size:11px;color:#8a5a00;margin-top:8px}
.bp3d.compact{grid-template-columns:150px 1fr;grid-template-rows:auto minmax(0,1fr) auto;min-height:480px}
.bp3d.compact .top{flex-wrap:wrap;padding:6px 10px;gap:4px}.bp3d.compact .top small{flex-basis:100%;order:3;margin:0}
.bp3d.compact .top button,.bp3d.compact .bot button{padding:3px 7px;font-size:12px}
.bp3d.compact .bot{grid-column:1/3;padding:6px 10px}
.bp3d.compact .props{position:absolute;right:8px;top:64px;width:190px;max-height:55%;z-index:4;border:1px solid #d3d7de;border-radius:8px;box-shadow:0 4px 14px rgba(20,40,75,.18)}
.bp3d.compact .props:has(.warn):not(:has(b)){display:none}
.bp3d.compact .disc{font-size:10px}
@media(max-width:1000px){.bp3d{grid-template-columns:170px 1fr 190px}}`;

/* ---------- 1. Layout adapter: EDIT FIELD NAMES HERE to match layout_engine.py ---------- */
function floorIdx(v) {
  if (v == null) return 0;
  if (typeof v === 'number') return Math.max(0, Math.floor(v));
  const s = String(v).toLowerCase();
  if (/ground|^g$|^0$/.test(s)) return 0; if (/first|^1$/.test(s)) return 1;
  if (/second|^2$/.test(s)) return 2; if (/third|^3$/.test(s)) return 3;
  const n = parseInt(s, 10); return isFinite(n) ? n : 0;
}
function classify(n) {
  n = String(n || '').toLowerCase();
  if (/stair/.test(n)) return 'stair'; if (/bed|master|guest|kid/.test(n)) return 'bed';
  if (/liv|lounge|family|drawing/.test(n)) return 'living'; if (/kitchen|pantry/.test(n)) return 'kitchen';
  if (/dining/.test(n)) return 'dining'; if (/bath|toilet|wash|wc/.test(n)) return 'bath';
  if (/store/.test(n)) return 'store'; if (/garage|parking/.test(n)) return 'garage';
  if (/porch|balcon|verand|terrace|garden|lawn|courtyard|open space/.test(n)) return 'outdoor'; return 'other';
}
const KX = ['x', 'left', 'x0', 'x_ft', 'xft', 'pos_x', 'posx', 'px', 'col', 'start_x', 'x_start', 'xmin', 'min_x', 'x_pos', 'xpos'];
const KY = ['y', 'z', 'top', 'y0', 'y_ft', 'yft', 'pos_y', 'posy', 'py', 'row', 'start_y', 'y_start', 'ymin', 'min_y', 'y_pos', 'ypos', 'z0'];
const KW = ['w', 'width', 'w_ft', 'width_ft', 'wft', 'dx', 'size_x', 'sizex', 'room_width', 'width_feet'];
const KD = ['d', 'depth', 'h', 'height', 'length', 'l', 'len', 'length_ft', 'depth_ft', 'height_ft', 'dy', 'size_y', 'sizey', 'room_length', 'length_feet'];
function pick(o, names) { for (const n of names) { const v = o[n]; if (v !== undefined && v !== null && v !== '' && isFinite(+v)) return +v; } return NaN; }
function flatRoom(r) {
  const o = Object.assign({}, r);
  ['position', 'pos', 'origin', 'size', 'dimensions', 'dims', 'bounds', 'rect', 'bbox', 'geometry', 'coords', 'location'].forEach(k => {
    const v = r[k]; if (!v || typeof v !== 'object') return;
    if (Array.isArray(v)) { if (/pos|origin|location/.test(k) && v.length >= 2) { o.x = v[0]; o.y = v[1]; } else if (/size|dim/.test(k) && v.length >= 2) { o.w = v[0]; o.d = v[1]; } else if (v.length >= 4) { o.x = v[0]; o.y = v[1]; o.w = v[2]; o.d = v[3]; } }
    else Object.assign(o, v);
  });
  return o;
}
function aliasStyle(s) { s = String(s || '').toLowerCase().replace(/\s+/g, ''); return ({ minimal: 'minimalist', luxuryvilla: 'luxury' })[s] || s; }
function normalize(layout, opt) {
  if (!layout || typeof layout !== 'object') throw new Error('No layout data was received from the planner.');
  const u = /ft|feet/i.test(layout.units || layout.unit || '') ? 0.3048 : 1, k = (opt.unitScale || 1) * u;
  let raw = layout.rooms;
  if (!Array.isArray(raw) && Array.isArray(layout.floors))
    raw = layout.floors.flatMap((f, i) => (f.rooms || []).map(r => Object.assign({ floor: f.level ?? f.floor ?? i }, r)));
  if (!Array.isArray(raw) || !raw.length) throw new Error('Layout has no rooms (expected layout.rooms[] or layout.floors[].rooms[]).');
  const bad = [], rooms = [];
  raw.forEach((r, i) => {
    const f = flatRoom(r);
    const x = pick(f, KX), z = pick(f, KY); let w = pick(f, KW), d = pick(f, KD);
    if (!isFinite(w)) { const x2 = pick(f, ['x2', 'x1', 'xmax', 'max_x', 'right']); if (isFinite(x2) && isFinite(x)) w = x2 - x; }
    if (!isFinite(d)) { const y2 = pick(f, ['y2', 'y1', 'ymax', 'max_y', 'bottom']); if (isFinite(y2) && isFinite(z)) d = y2 - z; }
    if (![x, z, w, d].every(isFinite) || w <= 0 || d <= 0) { bad.push(r.name || '#' + i); return; }
    const name = r.name || r.label || r.type || 'Room ' + (i + 1);
    rooms.push({ name, type: classify(r.type || name), level: floorIdx(r.floor ?? r.level ?? r.floor_index ?? r.floor_number ?? r.floor_no ?? r.storey), x: x * k, z: z * k, w: w * k, d: d * k, area: w * k * d * k });
  });
  if (bad.length) throw new Error('Could not read position/size for: ' + bad.join(', ') + '. Fields found on the first room: [' + Object.keys(raw[0]).join(', ') + '].');
  const warnings = [], p = layout.plot || layout.plot_size || {};
  let pw = +(p.width ?? layout.plot_width ?? layout.plotWidth) * k, pd = +(p.depth ?? p.length ?? p.height ?? layout.plot_depth ?? layout.plotDepth ?? layout.plot_length) * k;
  if (!(pw > 0 && pd > 0)) {
    pw = Math.max(...rooms.map(r => r.x + r.w)); pd = Math.max(...rooms.map(r => r.z + r.d));
    warnings.push('Plot size missing in layout; using room extents.');
  }
  rooms.forEach(r => { if (r.x < -0.05 || r.z < -0.05 || r.x + r.w > pw + 0.05 || r.z + r.d > pd + 0.05) warnings.push(r.name + ' extends outside the plot.'); });
  const req = layout.requirements || layout.constraints || {}, f = n => !!(layout[n] ?? req[n]);
  const levels = [...new Set(rooms.map(r => r.level))].sort((a, b) => a - b);
  const opsIn = Array.isArray(layout.openings) ? layout.openings : [], furnIn = Array.isArray(layout.furniture) ? layout.furniture : [];
  const openings = opsIn.filter(o => o && [o.c, o.a, o.b].every(v => isFinite(+v))).map(o => ({ level: floorIdx(o.level), k: String(o.k), o: o.o, c: +o.c * k, a: Math.min(+o.a, +o.b) * k, b: Math.max(+o.a, +o.b) * k, s: +o.s || 1 }));
  const furniture = furnIn.filter(f => f && Array.isArray(f.r) && f.r.length === 4 && f.r.every(v => isFinite(+v))).map(f => {
    const kw = Object.assign({}, f.kw); if (Array.isArray(kw.parts)) kw.parts = kw.parts.map(p => [p[0], +p[1] * k, +p[2] * k]);
    return { level: floorIdx(f.level), f: String(f.f), r: f.r.map(v => +v * k), rot: ((+f.rot || 0) % 360 + 360) % 360, kw };
  });
  return { pw, pd, rooms, levels, warnings, openings, furniture, name: layout.name || layout.project_name || 'BuildPlan AI Project',
    style: aliasStyle(layout.style || layout.house_style || 'modern'),
    feat: { parking: f('parking'), garden: f('garden'), pool: f('pool') || f('swimming_pool') } };
}

/* ---------- 2. Helpers ---------- */
const texCache = {};
function floorTex(kind) {
  if (texCache[kind]) return texCache[kind];
  const c = document.createElement('canvas'); c.width = c.height = 128; const g = c.getContext('2d');
  if (kind === 'tile') { g.fillStyle = '#d9dde0'; g.fillRect(0, 0, 128, 128); g.strokeStyle = '#a9afb4'; g.lineWidth = 3; g.strokeRect(0, 0, 128, 128); g.strokeRect(64, 0, 0, 128); g.strokeRect(0, 64, 128, 0); }
  else { for (let i = 0; i < 4; i++) { g.fillStyle = ['#b98a5b', '#a97b4e', '#c29667', '#b08052'][i]; g.fillRect(0, i * 32, 128, 32); g.fillStyle = '#7a5a3a'; g.fillRect(0, i * 32, 128, 2); g.fillRect((i * 37) % 128, i * 32, 2, 32); } }
  const t = new T.CanvasTexture(c); t.wrapS = t.wrapT = T.RepeatWrapping; t.anisotropy = 2;
  if ('colorSpace' in t && T.SRGBColorSpace) t.colorSpace = T.SRGBColorSpace; return (texCache[kind] = t);
}
function spriteText(txt, scale, bg) {
  const c = document.createElement('canvas'); c.width = 256; c.height = 64; const g = c.getContext('2d');
  g.fillStyle = bg || 'rgba(20,40,75,.85)'; g.fillRect(0, 8, 256, 48); g.fillStyle = '#fff'; g.font = '600 26px system-ui,sans-serif';
  g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(txt, 128, 33);
  const t = new T.CanvasTexture(c), s = new T.Sprite(new T.SpriteMaterial({ map: t, depthTest: false, transparent: true }));
  s.scale.set(scale, scale / 4, 1); s.renderOrder = 10; return s;
}
function disposeTree(o) {
  o.traverse(n => {
    if (n.geometry) n.geometry.dispose();
    if (n.material) [].concat(n.material).forEach(m => { if (m.map) m.map.dispose(); m.dispose(); });
  });
}


/* Minimal orbit controller (used when THREE.OrbitControls is not loaded, e.g. plain r128 from cdnjs) */
function SimpleOrbit(cam, dom) {
  const self = this, L = [], sph = new T.Spherical(), off = new T.Vector3(), v = new T.Vector3();
  this.target = new T.Vector3(); this.maxPolarAngle = Math.PI * 0.495;
  this.addEventListener = (t, f) => L.push(f);
  const emit = () => L.forEach(f => f());
  let mode = null, lx = 0, ly = 0;
  function move(dx, dy, pan) {
    off.copy(cam.position).sub(self.target);
    if (pan) {
      const k = 2 * off.length() * Math.tan(cam.fov * Math.PI / 360) / dom.clientHeight;
      v.setFromMatrixColumn(cam.matrixWorld, 0).multiplyScalar(-dx * k); self.target.add(v); cam.position.add(v);
      v.setFromMatrixColumn(cam.matrixWorld, 1).multiplyScalar(dy * k); self.target.add(v); cam.position.add(v);
    } else {
      sph.setFromVector3(off); sph.theta -= 2 * Math.PI * dx / dom.clientHeight; sph.phi -= 2 * Math.PI * dy / dom.clientHeight;
      sph.phi = Math.max(0.01, Math.min(self.maxPolarAngle, sph.phi)); off.setFromSpherical(sph); cam.position.copy(self.target).add(off);
    }
    cam.lookAt(self.target); cam.updateMatrixWorld(); emit();
  }
  const down = e => { mode = (e.button === 2 || e.shiftKey || e.button === 1) ? 'pan' : 'rot'; lx = e.clientX; ly = e.clientY; dom.setPointerCapture && dom.setPointerCapture(e.pointerId); };
  const mv = e => { if (!mode) return; move(e.clientX - lx, e.clientY - ly, mode === 'pan'); lx = e.clientX; ly = e.clientY; };
  const up = () => { mode = null; };
  const wheel = e => { e.preventDefault(); off.copy(cam.position).sub(self.target); const d = Math.max(3, Math.min(400, off.length() * (e.deltaY > 0 ? 1.1 : 0.9)));
    cam.position.copy(self.target).add(off.setLength(d)); emit(); };
  const ctx = e => e.preventDefault();
  dom.addEventListener('pointerdown', down); dom.addEventListener('pointermove', mv); dom.addEventListener('pointerup', up);
  dom.addEventListener('wheel', wheel, { passive: false }); dom.addEventListener('contextmenu', ctx);
  this.update = () => { cam.lookAt(self.target); return false; };
  this.dispose = () => { dom.removeEventListener('pointerdown', down); dom.removeEventListener('pointermove', mv); dom.removeEventListener('pointerup', up);
    dom.removeEventListener('wheel', wheel); dom.removeEventListener('contextmenu', ctx); };
}

/* Length of the floor landing at the top of a stair run (0 when the stair room is too short). */
function stairLanding(len) { return len >= 2.2 ? Math.min(1.0, Math.max(0.6, len * 0.25)) : 0; }

/* Rounded, bevelled box: soft plan-view corners + small top bevel. Spans y 0..h, centred in x/z. */
function rgeo(w, h, d, r) {
  const bv = Math.min(r * 0.6, 0.04, h / 3), W = Math.max(w - 2 * bv, 0.02), D = Math.max(d - 2 * bv, 0.02);
  const cr = Math.max(Math.min(r - bv, W / 2 - 0.001, D / 2 - 0.001), 0.001), x = W / 2, y = D / 2, s = new T.Shape();
  s.moveTo(-x + cr, -y); s.lineTo(x - cr, -y); s.quadraticCurveTo(x, -y, x, -y + cr); s.lineTo(x, y - cr); s.quadraticCurveTo(x, y, x - cr, y);
  s.lineTo(-x + cr, y); s.quadraticCurveTo(-x, y, -x, y - cr); s.lineTo(-x, -y + cr); s.quadraticCurveTo(-x, -y, -x + cr, -y);
  const g = new T.ExtrudeGeometry(s, { depth: Math.max(h - 2 * bv, 0.01), bevelEnabled: true, bevelThickness: bv, bevelSize: bv, bevelSegments: 1, curveSegments: 4 });
  g.rotateX(-Math.PI / 2); g.translate(0, bv, 0); return g;
}

/* ---------- 3. Viewer ---------- */
function mount(container, layout, opts) {
  opts = opts || {};
  injectCss();
  const root = document.createElement('div'); root.className = 'bp3d';
  root.innerHTML = `
  <div class="top"><b data-k="name">BuildPlan AI</b><small data-k="plot"></small>
    <button data-v="all" class="on">All Floors</button><button data-v="exterior">Exterior</button><button data-v="cutaway">Cutaway</button>
    <button data-v="exploded">Exploded</button><button data-v="top">Top</button>
    <select data-k="style" title="House style"><option>modern</option><option>minimalist</option><option>contemporary</option><option>traditional</option><option>luxury</option></select></div>
  <div class="side"><h4>Floors</h4><div data-k="floors"></div><h4>Rooms</h4><div data-k="rooms"></div></div>
  <div class="vp" data-k="vp"><div class="msg" data-k="msg">Loading 3D model…</div><div class="disc">Conceptual architectural visualization — not a construction-ready or structurally certified design.</div></div>
  <div class="props" data-k="props"><h4>Properties</h4><div>Select a room in the model or the list.</div></div>
  <div class="bot"><button data-c="front">Front</button><button data-c="rear">Rear</button><button data-c="iso">Isometric</button><button data-c="interior">Interior cutaway</button>
    <button data-c="topdown">Top-down</button><button data-c="floor">Selected floor</button><button data-z="in">＋</button><button data-z="out">－</button><button data-c="reset">Reset</button>
    <span style="flex:1"></span><button data-t="roof" class="on">Roof</button><button data-t="furniture" class="on">Furniture</button>
    <button data-t="labels" class="on">Labels</button><button data-t="dims">Dimensions</button></div>`;
  container.innerHTML = ''; container.appendChild(root);
  const $ = k => root.querySelector(`[data-k="${k}"]`), vp = $('vp'), msg = $('msg');
  const state = { mode: 'all', floor: 0, roof: true, furniture: true, labels: true, dims: false, style: null, sel: null, explode: 2.5 };
  let D = null, scene, camera, renderer, controls, sun, clip, house, levelGroups = [], roofG, furnG = [], labG, dimG, roomMeshes = [];
  let blobMat = null, blobGeo = null, fmats = {};
  let dirty = true, raf = 0, tween = null, dead = false, center = new T.Vector3(), radius = 20, ro, down = null;
  const raycaster = new T.Raycaster(), ptr = new T.Vector2();
  const showMsg = (t, err) => { msg.textContent = t; msg.className = 'msg' + (err ? ' err' : ''); msg.style.display = t ? 'flex' : 'none'; };

  try {
    const OC = opts.OrbitControls || T.OrbitControls || SimpleOrbit;
    renderer = new T.WebGLRenderer({ antialias: true, powerPreference: 'low-power' });
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 1.5));
    renderer.shadowMap.enabled = true; renderer.shadowMap.type = T.PCFSoftShadowMap;
    renderer.toneMapping = T.ACESFilmicToneMapping; renderer.toneMappingExposure = 0.92;
    if ('outputColorSpace' in renderer) renderer.outputColorSpace = T.SRGBColorSpace; else renderer.outputEncoding = T.sRGBEncoding;
    clip = new T.Plane(new T.Vector3(0, -1, 0), 1e4); renderer.localClippingEnabled = false;
    vp.insertBefore(renderer.domElement, vp.firstChild);
    scene = new T.Scene(); scene.background = new T.Color(0xdde1e7); scene.fog = new T.Fog(0xdde1e7, 60, 220);
    camera = new T.PerspectiveCamera(40, 1, 0.1, 500);
    scene.add(new T.HemisphereLight(0xdfeaff, 0x8a7a65, 0.42), new T.AmbientLight(0xffffff, 0.08));
    sun = new T.DirectionalLight(0xfff0d8, 1.75); sun.castShadow = true; sun.shadow.mapSize.set(1024, 1024); sun.shadow.bias = -0.0005; sun.shadow.radius = 3; scene.add(sun, sun.target);
    controls = new OC(camera, renderer.domElement); controls.enableDamping = true; controls.dampingFactor = 0.08; controls.maxPolarAngle = Math.PI * 0.495;
    controls.addEventListener('change', () => dirty = true);
    ro = new ResizeObserver(resize); ro.observe(vp); resize();
    renderer.domElement.addEventListener('pointerdown', onDown); renderer.domElement.addEventListener('pointerup', onUp);
    root.addEventListener('click', onUi); $('style').addEventListener('change', e => { state.style = e.target.value; rebuild(); });
    loop();
  } catch (e) { showMsg('3D viewer could not start: ' + e.message, true); return { update() {}, dispose() { container.innerHTML = ''; } }; }

  function resize() { if (root.clientWidth) root.classList.toggle('compact', root.clientWidth < 900); const w = vp.clientWidth, h = vp.clientHeight; if (!w || !h) return; renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); dirty = true; }
  function loop() {
    if (dead) return; if (!root.isConnected) { dispose(); return; } raf = requestAnimationFrame(loop);
    if (document.hidden) return;
    if (tween) { const k = Math.min(1, (performance.now() - tween.t0) / 550), e = k * k * (3 - 2 * k);
      camera.position.lerpVectors(tween.p0, tween.p1, e); controls.target.lerpVectors(tween.c0, tween.c1, e); if (k >= 1) tween = null; dirty = true; }
    if (controls.update() || dirty) { renderer.render(scene, camera); dirty = false; }
  }
  function fly(pos, tgt) { tween = { t0: performance.now(), p0: camera.position.clone(), p1: pos, c0: controls.target.clone(), c1: tgt }; }

  /* ----- build ----- */
  function clearHouse() { if (house) { scene.remove(house); disposeTree(house); } levelGroups = []; furnG = []; roomMeshes = []; house = null; }
  function rebuild() {
    clearHouse(); showMsg('Building 3D model…');
    try { build(); showMsg(''); } catch (e) { console.error(e); showMsg('Could not build 3D model: ' + e.message, true); }
    dirty = true;
  }
  function build() {
    const st = STYLES[state.style] || STYLES.modern, M = {};
    const mat = (k, c, r, m) => M[k] || (M[k] = new T.MeshStandardMaterial({ color: c, roughness: r ?? 0.8, metalness: m || 0 }));
    const TH = (typeof roomThemes !== 'undefined' && roomThemes) || {}, TH0 = Object.values(TH)[0], wallM = mat('wall', st.wall, 0.9), trimM = mat('trim', st.trim, 0.6), accM = mat('acc', st.accent, 0.7), inM = mat('in', (TH0 && TH0.wall) ? TH0.wall : 0xe7e0d3, 0.95);
    const glass = M.glass = new T.MeshStandardMaterial({ color: 0x9cc4dc, roughness: 0.05, metalness: 0.2, transparent: true, opacity: 0.35 });
    const bc = document.createElement('canvas'); bc.width = bc.height = 64; const bgc = bc.getContext('2d'), gr = bgc.createRadialGradient(32, 32, 4, 32, 32, 32);
    gr.addColorStop(0, 'rgba(0,0,0,.55)'); gr.addColorStop(1, 'rgba(0,0,0,0)'); bgc.fillStyle = gr; bgc.fillRect(0, 0, 64, 64);
    blobMat = new T.MeshBasicMaterial({ map: new T.CanvasTexture(bc), transparent: true, depthWrite: false }); blobGeo = new T.PlaneGeometry(1, 1);
    fmats = {};
    house = new T.Group(); scene.add(house);
    const box = (g, w, h, d, m, x, y, z, sh) => { const o = new T.Mesh(new T.BoxGeometry(w, h, d), m); o.position.set(x, y + h / 2, z); o.castShadow = sh !== false; o.receiveShadow = true; g.add(o); return o; };
    const cyl = (g, r, h, m, x, y, z, seg) => { const o = new T.Mesh(new T.CylinderGeometry(r, r, h, seg || 12), m); o.position.set(x, y + h / 2, z); o.castShadow = true; g.add(o); return o; };
    const ob = (g, ax, c, fx, w, h, th, y, m) => ax === 'x' ? box(g, w, h, th, m, c, y, fx) : box(g, th, h, w, m, fx, y, c);
    const rooms = D.rooms, top = D.levels[D.levels.length - 1];
    /* ground, paving, plants */
    const gm = new T.Mesh(new T.PlaneGeometry(900, 900), mat('grass', 0xdde1e7, 1)); gm.rotation.x = -Math.PI / 2; gm.position.set(D.pw / 2, -0.06, D.pd / 2); gm.receiveShadow = true; house.add(gm);
    const plot = box(house, D.pw, 0.04, D.pd, mat('plot', 0x7c9c68, 1), D.pw / 2, -0.1, D.pd / 2, false);
    const g0 = rooms.filter(r => r.level === D.levels[0]);
    const bx0 = Math.min(...g0.map(r => r.x)), bx1 = Math.max(...g0.map(r => r.x + r.w)), bz0 = Math.min(...g0.map(r => r.z)), bz1 = Math.max(...g0.map(r => r.z + r.d));
    const paveM = mat('pave', 0xb9b6ae, 0.9);
    const tree = (x, z, s) => { cyl(house, 0.1 * s, 1.4 * s, mat('trunk', 0x6b4a2f, 1), x, 0, z, 6);
      const l = new T.Mesh(new T.IcosahedronGeometry(0.9 * s, 0), mat('leaf', 0x3f7a3a, 0.9)); l.position.set(x, 1.9 * s, z); l.castShadow = true; house.add(l); };
    const warn = D.warnings.slice();
    if (D.feat.garden) { [[0.6, D.pd - 0.8], [D.pw - 0.6, D.pd - 0.8], [0.6, 0.8], [D.pw - 0.6, 0.8]].forEach(([x, z]) => { if (x < bx0 - 0.9 || x > bx1 + 0.9 || z < bz0 - 0.9 || z > bz1 + 0.9) tree(x, z, 1); }); }
    const hasGarage = rooms.some(r => r.type === 'garage');
    const car = (x, z) => { const c = house; box(c, 1.8, 0.7, 4.2, mat('car', 0x5b6b82, 0.35, 0.6), x, 0.3, z); box(c, 1.6, 0.5, 2.2, glass, x, 1.0, z - 0.1);
      [[-0.9, -1.4], [0.9, -1.4], [-0.9, 1.4], [0.9, 1.4]].forEach(([dx, dz]) => { const w = cyl(c, 0.32, 0.22, mat('tire', 0x16181c, 0.9), x + dx, 0, z + dz, 10); w.rotation.z = Math.PI / 2; w.position.y = 0.32; }); };
    if (D.feat.parking && !hasGarage) {
      if (bx0 >= 3.2) { box(house, 3, 0.05, 5.5, paveM, bx0 / 2, -0.06, Math.min(D.pd - 3, bz1 - 2), false); car(bx0 / 2, Math.min(D.pd - 3, bz1 - 2)); }
      else if (D.pw - bx1 >= 3.2) { const cx = (bx1 + D.pw) / 2; box(house, 3, 0.05, 5.5, paveM, cx, -0.06, Math.min(D.pd - 3, bz1 - 2), false); car(cx, Math.min(D.pd - 3, bz1 - 2)); }
      else warn.push('Parking requested but no outdoor space is available beside the house.');
    }
    if (D.feat.pool) {
      const ph = bz0, pwid = Math.min(5, D.pw - 2), pdep = Math.min(2.8, ph - 1.2);
      if (pdep >= 2 && pwid >= 3) { box(house, pwid + 0.6, 0.08, pdep + 0.6, mat('deck', 0xcdbf9d, 0.8), D.pw / 2, -0.06, ph / 2, false);
        box(house, pwid, 0.1, pdep, new T.MeshStandardMaterial({ color: 0x2a9fd6, roughness: 0.1, transparent: true, opacity: 0.8 }), D.pw / 2, -0.04, ph / 2, false); }
      else warn.push('Swimming pool requested but the rear space is too small to fit one.');
    }
    if (st.roof === 'hip' || st.roof === 'gable') {
      const tg = rooms.filter(r => r.level === top), a = tg.reduce((s, r) => s + r.w * r.d, 0);
      const tx0 = Math.min(...tg.map(r => r.x)), tx1 = Math.max(...tg.map(r => r.x + r.w)), tz0 = Math.min(...tg.map(r => r.z)), tz1 = Math.max(...tg.map(r => r.z + r.d));
      if (a / ((tx1 - tx0) * (tz1 - tz0)) < 0.85) { st.roof = 'flat'; warn.push('Footprint is not rectangular — flat roof used for the ' + state.style + ' style.'); }
      else st.bb = [tx0, tx1, tz0, tz1];
    }

    /* adjacency + door plan */
    const nb = (r, side) => rooms.filter(o => o !== r && o.level === r.level && o.type !== 'outdoor' && o.type !== 'garage').map(o => {
      const e = 0.2; let a, b;
      if (side === 'N' && Math.abs(o.z + o.d - r.z) < e) { a = Math.max(r.x, o.x); b = Math.min(r.x + r.w, o.x + o.w); }
      else if (side === 'S' && Math.abs(o.z - (r.z + r.d)) < e) { a = Math.max(r.x, o.x); b = Math.min(r.x + r.w, o.x + o.w); }
      else if (side === 'W' && Math.abs(o.x + o.w - r.x) < e) { a = Math.max(r.z, o.z); b = Math.min(r.z + r.d, o.z + o.d); }
      else if (side === 'E' && Math.abs(o.x - (r.x + r.w)) < e) { a = Math.max(r.z, o.z); b = Math.min(r.z + r.d, o.z + o.d); }
      else return null; return b - a > 0.3 ? { o, a, b } : null; }).filter(Boolean);
    const OPP = { N: 'S', S: 'N', W: 'E', E: 'W' }, doors = new Map(), pairs = new Set();
    const pub = t => /living|dining|stair|other|outdoor|kitchen/.test(t), priv = t => /bed|bath|store/.test(t);
    const addDoor = (r, side, c) => { const k = rooms.indexOf(r) + side; (doors.get(k) || doors.set(k, []).get(k)).push(c); };
    rooms.forEach(r => {
      const cands = []; ['N', 'S', 'W', 'E'].forEach(s => nb(r, s).forEach(n => { if (n.b - n.a >= 1.1) cands.push({ s, n }); }));
      const use = priv(r.type) ? [cands.find(c => pub(c.n.o.type)) || cands[0]].filter(Boolean) : cands.filter(c => pub(c.n.o.type) || c.n.o.type === 'bed');
      use.forEach(({ s, n }) => { const key = [rooms.indexOf(r), rooms.indexOf(n.o)].sort().join('-'); if (pairs.has(key)) return; pairs.add(key);
        const c = (n.a + n.b) / 2; addDoor(r, s, c); addDoor(n.o, OPP[s], c); });
    });
    /* main entrance: front (+z) exterior edge of a ground-floor room */
    const front = g0.filter(r => nb(r, 'S').length === 0 && r.type !== 'bath').sort((a, b) => (/living|outdoor|other/.test(b.type) ? 1 : 0) - (/living|outdoor|other/.test(a.type) ? 1 : 0) || (b.z + b.d) - (a.z + a.d))[0];
    let mainKey = null; if (front) mainKey = rooms.indexOf(front) + 'S';
    const entryOp = D.openings.find(o => o.k === 'entry' && o.level === D.levels[0]);
    if (entryOp) {
      const eh = entryOp.o === 'h', out = -entryOp.s, m0 = (entryOp.a + entryOp.b) / 2, c0 = entryOp.c;
      const plen = eh ? (out > 0 ? D.pd - c0 : c0) : (out > 0 ? D.pw - c0 : c0);
      if (plen > 0.6) { if (eh) box(house, 1.4, 0.05, plen, paveM, m0, -0.06, c0 + out * plen / 2, false); else box(house, plen, 0.05, 1.4, paveM, c0 + out * plen / 2, -0.06, m0, false); }
      if (eh) { box(house, 2.4, 0.12, 1.5, accM, m0, 2.55, c0 + out * 0.75); [-1.1, 1.1].forEach(sx => box(house, 0.12, 2.55, 0.12, trimM, m0 + sx, 0, c0 + out * 1.4)); }
      else { box(house, 1.5, 0.12, 2.4, accM, c0 + out * 0.75, 2.55, m0); [-1.1, 1.1].forEach(sz => box(house, 0.12, 2.55, 0.12, trimM, c0 + out * 1.4, 0, m0 + sz)); }
      if (state.style === 'luxury') { const lm = new T.MeshStandardMaterial({ color: 0xffe6c0, emissive: 0xffd9a0, emissiveIntensity: 1.2 });
        [-1, 1].forEach(sx => { if (eh) box(house, 0.12, 0.3, 0.1, lm, m0 + sx * 1.05, 1.6, c0 + out * 0.12); else box(house, 0.1, 0.3, 0.12, lm, c0 + out * 0.12, 1.6, m0 + sx * 1.05); }); }
    } else if (front) {
      const dx = front.x + front.w / 2, zf = front.z + front.d;
      if (D.pd - zf > 0.6) box(house, 1.4, 0.05, D.pd - zf, paveM, dx, -0.06, (zf + D.pd) / 2, false);
      box(house, 2.4, 0.12, 1.5, accM, dx, 2.55, zf + 0.6); [-1.1, 1.1].forEach(sx => box(house, 0.12, 2.55, 0.12, trimM, dx + sx, 0, zf + 1.2));
      if (state.style === 'luxury') { const lm = new T.MeshStandardMaterial({ color: 0xffe6c0, emissive: 0xffd9a0, emissiveIntensity: 1.2 }); [-1, 1].forEach(sx => box(house, 0.12, 0.3, 0.1, lm, dx + sx * 0.95, 1.6, zf + 0.12)); }
      if (D.feat.garden && D.pd - zf >= 1.2) for (let x = front.x + 0.6; x < front.x + front.w - 0.5; x += 2.0) {
        if (Math.abs(x - dx) < 1.6) continue;
        const shr = new T.Mesh(new T.IcosahedronGeometry(0.38, 0), mat('leaf', 0x3f7a3a, 0.9)); shr.position.set(x, 0.32, zf + 0.55); shr.scale.y = 0.8; shr.castShadow = true; house.add(shr);
      }
    }

    /* wall builder with openings */
    function wall(g, ax, fx, a0, a1, th, y0, ops, ext, ri, side) {
      ops = ops.filter(o => o.c - o.w / 2 > a0 + 0.1 && o.c + o.w / 2 < a1 - 0.1).sort((p, q) => p.c - q.c);
      const m = ext ? wallM : inM, put = (s, e, ya, yb) => { if (e - s > 0.01 && yb - ya > 0.01) ob(g, ax, (s + e) / 2, fx, e - s, yb - ya, th, y0 + ya, m); };
      let cur = a0;
      ops.forEach(o => { const s = o.c - o.w / 2, e = o.c + o.w / 2; put(cur, s, 0, H); if (o.sill > 0) put(s, e, 0, o.sill); if (o.sill + o.h < H) put(s, e, o.sill + o.h, H); cur = e;
        const fr = th + 0.04, y = y0 + o.sill;
        if (o.kind === 'open') return;
        if (o.kind === 'win') {
          ob(g, ax, o.c, fx, o.w, o.h, 0.03, y, glass).castShadow = false;
          ob(g, ax, o.c, fx, o.w + 0.08, 0.05, fr, y - 0.05, trimM); ob(g, ax, o.c, fx, o.w + 0.08, 0.05, fr, y + o.h, trimM);
          ob(g, ax, s - 0.02, fx, 0.05, o.h, fr, y, trimM); ob(g, ax, e + 0.02, fx, 0.05, o.h, fr, y, trimM);
          if (o.w > 1.1) ob(g, ax, o.c, fx, 0.04, o.h, 0.05, y, trimM);
        } else {
          ob(g, ax, s - 0.03, fx, 0.06, o.h + 0.05, fr, y, trimM); ob(g, ax, e + 0.03, fx, 0.06, o.h + 0.05, fr, y, trimM); ob(g, ax, o.c, fx, o.w + 0.12, 0.06, fr, y + o.h, trimM);
          if (o.leaf === false) return; const leaf = new T.Group(), lm = o.main ? mat('maind', 0x4a3426, 0.5) : mat('door', 0xb08a60, 0.6); leaf.position.set(ax === 'x' ? s : fx, y, ax === 'x' ? fx : s);
          const lb = new T.Mesh(new T.BoxGeometry(ax === 'x' ? o.w - 0.04 : 0.04, o.h - 0.02, ax === 'x' ? 0.04 : o.w - 0.04), lm); lb.castShadow = true;
          lb.position.set(ax === 'x' ? (o.w - 0.04) / 2 : 0, (o.h - 0.02) / 2, ax === 'x' ? 0 : (o.w - 0.04) / 2); leaf.add(lb);
          const hd = new T.Mesh(new T.SphereGeometry(0.035, 8, 6), mat('metal', 0xb8bcc2, 0.3, 0.9)); hd.position.set(ax === 'x' ? o.w - 0.14 : 0.04, 1.0, ax === 'x' ? 0.04 : o.w - 0.14); leaf.add(hd);
          leaf.rotation.y = o.main ? 0 : (ax === 'x' ? -1.15 : 1.15) * (o.sign || 1); g.add(leaf);
        } });
      put(cur, a1, 0, H);
    }

    const hasOps = [], hasFurn = [];
    D.levels.forEach(l => { hasOps[l] = D.openings.some(o => o.level === l); hasFurn[l] = D.furniture.some(f => f.level === l); });
    /* build each floor */
    D.levels.forEach(lv => {
      const lg = new T.Group(), fg = new T.Group(); lg.userData.level = lv; fg.userData.level = lv; lg.add(fg); house.add(lg); levelGroups[lv] = lg; furnG[lv] = fg;
      const y = lv * H;
      rooms.forEach((r, ri) => {
        if (r.level !== lv) return;
        const hole = r.type === 'stair' && lv > D.levels[0];
        if (!hole) {
          const tile = /bath|kitchen/.test(r.type), tx = floorTex(tile ? 'tile' : 'wood').clone(); tx.needsUpdate = true; tx.repeat.set(r.w / 1.2, r.d / 1.2);
          const fm = r.type === 'outdoor' ? new T.MeshStandardMaterial({ color: /balcon|terrace|verand|porch/i.test(r.name) ? 0xb9b6ae : 0x9db38c, roughness: 0.95 }) : new T.MeshStandardMaterial({ map: tx, roughness: tile ? 0.35 : 0.6, color: (TH[r.name] && TH[r.name].floor && !tile) ? new T.Color(TH[r.name].floor).lerp(new T.Color(0xffffff), 0.45) : 0xffffff }), slab = box(lg, r.w, SLAB, r.d, fm, r.x + r.w / 2, y - SLAB, r.z + r.d / 2, false);
          slab.userData.room = ri; roomMeshes.push(slab);
        } else {
          const sel = box(lg, r.w, 0.02, r.d, new T.MeshBasicMaterial({ color: 0x000000, transparent: true, opacity: 0 }), r.x + r.w / 2, y - 0.02, r.z + r.d / 2, false); sel.userData.room = ri; roomMeshes.push(sel);
          const lng = r.w >= r.d, ln = lng ? r.w : r.d, land = stairLanding(ln);          // floor where you step off the stairs
          if (land > 0) box(lg, lng ? land : r.w, SLAB, lng ? r.d : land, mat('landing', 0xb89a74, 0.6), lng ? r.x + r.w - land / 2 : r.x + r.w / 2, y - SLAB, lng ? r.z + r.d / 2 : r.z + r.d - land / 2, false);
        }
        const x0 = r.x, x1 = r.x + r.w, z0 = r.z, z1 = r.z + r.d;
        const sides = { N: ['x', z0, x0, x1], S: ['x', z1, x0, x1], W: ['z', x0, z0, z1], E: ['z', x1, z0, z1] };
        Object.keys(sides).forEach(s => {
          const [ax, fx0, a0, a1] = sides[s], nbs = nb(r, s), cov = nbs.reduce((t, n) => t + (n.b - n.a), 0), ext = cov < 0.5 * (a1 - a0), th = ext ? 0.23 : 0.12; if (r.type === 'outdoor' && ext && /balcon|terrace|verand/i.test(r.name)) { const rfx = (s === 'N' || s === 'W') ? fx0 + 0.04 : fx0 - 0.04; ob(lg, ax, (a0 + a1) / 2, rfx, a1 - a0, 1.0, 0.03, y, glass); ob(lg, ax, (a0 + a1) / 2, rfx, a1 - a0, 0.04, 0.06, y + 1.0, trimM); }
          if (r.type === 'outdoor' || (r.type === 'garage' && ext)) return;
          const fx = s === 'N' || s === 'W' ? fx0 + th / 2 : fx0 - th / 2, len = a1 - a0, ops = [];
          if (hasOps[lv]) {
            D.openings.forEach(o => {
              if (o.level !== lv || o.o !== (ax === 'x' ? 'h' : 'v') || Math.abs(o.c - fx0) > 0.2 || o.a < a0 - 0.06 || o.b > a1 + 0.06) return;
              const c = (o.a + o.b) / 2, w = o.b - o.a;
              if (o.k === 'window') ops.push(r.type === 'bath' ? { kind: 'win', c, w: Math.min(w, 0.9), sill: 1.5, h: 0.6 } : { kind: 'win', c, w, sill: st.glaze > 1 ? 0.3 : 0.9, h: Math.min(1.9, 1.3 * st.glaze + 0.2) });
              else if (o.k === 'opening') ops.push({ kind: 'open', c, w, sill: 0, h: 2.3 });
              else ops.push({ kind: 'door', c, w, sill: 0, h: o.k === 'entry' ? 2.2 : 2.1, main: o.k === 'entry', sign: o.s, leaf: (s === 'N' || s === 'W') ? o.s > 0 : o.s < 0 });
            });
          } else {
          (doors.get(ri + s) || []).forEach(c => ops.push({ kind: 'door', c, w: 0.9, sill: 0, h: 2.1 }));
          if (ext && len >= 1.2 && r.type !== 'stair') {
            if (ri + s === mainKey) ops.push({ kind: 'door', c: (a0 + a1) / 2, w: 1.1, sill: 0, h: 2.2, main: true });
            else if (r.type === 'bath') ops.push({ kind: 'win', c: (a0 + a1) / 2, w: 0.7, sill: 1.5, h: 0.6 });
            else { const w = Math.min(2.4, len * 0.55 * st.glaze, len - 0.6); if (w > 0.6) ops.push({ kind: 'win', c: (a0 + a1) / 2, w, sill: st.glaze > 1 ? 0.3 : 0.9, h: Math.min(1.9, 1.3 * st.glaze + 0.2) }); }
          }
          }
          wall(lg, ax, fx, a0, a1, th, y, ops, ext, ri, s);
        });
        if (!hasFurn[lv] || r.type === 'stair') furnish(fg, r, y, ri);
      });
      if (hasFurn[lv]) D.furniture.filter(f => f.level === lv).forEach(f => placeRec(fg, f, y));
      /* roof / terrace slab for rooms with nothing above */
    });
    roofG = new T.Group(); house.add(roofG);
    rooms.forEach(r => { const above = rooms.some(o => o.level === r.level + 1 && r.x + r.w / 2 > o.x && r.x + r.w / 2 < o.x + o.w && r.z + r.d / 2 > o.z && r.z + r.d / 2 < o.z + o.d);
      if (above || (st.bb && r.level === top)) return;
      box(roofG, r.w + 0.2, 0.2, r.d + 0.2, accM, r.x + r.w / 2, (r.level + 1) * H, r.z + r.d / 2); roofG.children[roofG.children.length - 1].userData.lv = r.level; });
    if (st.bb) { const [a, b, c, d] = st.bb, w = b - a + 0.8, dd = d - c + 0.8, cx = (a + b) / 2, cz = (c + d) / 2, y = (top + 1) * H, rm = mat('roof', st.roof === 'gable' ? 0x7a3b2a : 0x5a4a40, 0.85);
      if (st.roof === 'hip') { const g = new T.ConeGeometry(w / Math.SQRT2, 1.8, 4); g.rotateY(Math.PI / 4); const m = new T.Mesh(g, rm); m.scale.z = dd / w; m.position.set(cx, y + 0.9, cz); m.castShadow = true; roofG.add(m); }
      else { const s = new T.Shape(); s.moveTo(-dd / 2, 0); s.lineTo(dd / 2, 0); s.lineTo(0, 1.8); s.closePath(); const m = new T.Mesh(new T.ExtrudeGeometry(s, { depth: w, bevelEnabled: false }), rm);
        m.rotation.y = -Math.PI / 2; m.position.set(cx + w / 2, y, cz); m.castShadow = true; roofG.add(m); } }
    /* open carport with rooms above: add corner columns so the upper floors are visibly supported */
    rooms.forEach(r => {
      if (r.type !== 'garage') return;
      const above = rooms.some(o => o.level === r.level + 1 && Math.min(o.x + o.w, r.x + r.w) - Math.max(o.x, r.x) > 0.5 && Math.min(o.z + o.d, r.z + r.d) - Math.max(o.z, r.z) > 0.5);
      if (!above || !levelGroups[r.level]) return;
      const g = levelGroups[r.level], y = r.level * H;
      [[r.x + 0.15, r.z + 0.15], [r.x + r.w - 0.15, r.z + 0.15], [r.x + 0.15, r.z + r.d - 0.15], [r.x + r.w - 0.15, r.z + r.d - 0.15]].forEach(([x, z]) => box(g, 0.24, H, 0.24, wallM, x, y, z));
    });
    /* luxury balcony on front of an upper-floor room */
    if (st.balcony && D.levels.length > 1) { const r = rooms.filter(o => o.level > 0 && nb(o, 'S').length === 0 && o.w >= 3.2 && !hole0(o))[0];
      if (r) { const g = levelGroups[r.level], y = r.level * H, bw = Math.min(r.w - 0.6, 4), cx = r.x + r.w / 2;
        box(g, bw, 0.15, 1.3, accM, cx, y - 0.15, r.z + r.d + 0.55); box(g, bw, 1.0, 0.04, glass, cx, y, r.z + r.d + 1.2); box(g, 0.04, 1.0, 1.2, glass, cx - bw / 2, y, r.z + r.d + 0.6); box(g, 0.04, 1.0, 1.2, glass, cx + bw / 2, y, r.z + r.d + 0.6);
        box(g, bw, 0.04, 0.05, trimM, cx, y + 1.0, r.z + r.d + 1.2); } }
    function hole0(o) { return o.type === 'stair'; }

    /* labels + dimensions */
    labG = new T.Group(); dimG = new T.Group(); house.add(labG, dimG);
    rooms.forEach(r => { const y = r.level * H + 0.3, a = spriteText(r.name, 1.9); a.position.set(r.x + r.w / 2, y + 1.6, r.z + r.d / 2); a.userData.lv = r.level; labG.add(a);
      const b = spriteText(r.w.toFixed(1) + ' × ' + r.d.toFixed(1) + ' m', 1.5, 'rgba(60,66,80,.85)'); b.position.set(r.x + r.w / 2, y + 1.1, r.z + r.d / 2); b.userData.lv = r.level; dimG.add(b); });

    /* lighting extents + camera */
    const m = Math.max(D.pw, D.pd);
    const fx0 = Math.min(...rooms.map(r => r.x)), fx1 = Math.max(...rooms.map(r => r.x + r.w)), fz0 = Math.min(...rooms.map(r => r.z)), fz1 = Math.max(...rooms.map(r => r.z + r.d)), fh = D.levels.length * H + 2;
    center.set((fx0 + fx1) / 2, fh / 2.4, (fz0 + fz1) / 2);
    const vf = camera.fov * Math.PI / 180, hf = 2 * Math.atan(Math.tan(vf / 2) * Math.max(camera.aspect, 0.3)), diag = Math.hypot(fx1 - fx0, fz1 - fz0, fh);
    radius = ((diag / 2) * 1.25 / Math.sin(Math.min(vf, hf) / 2)) / 1.39;
    sun.position.set(center.x + m * 0.8, 25 + m * 0.6, center.z + m * 0.9); sun.target.position.copy(center);
    const sc = sun.shadow.camera; sc.left = sc.bottom = -m * 0.9; sc.right = sc.top = m * 0.9; sc.near = 1; sc.far = 150; sc.updateProjectionMatrix();
    D.warn = warn; refreshUi(); applyView(); camPreset('iso', true);
  }

  /* ----- furniture ----- */
  const BLOBBED = ['_d_bed', '_d_sofa', '_d_wardrobe', '_d_kitchen_strip', '_d_island', '_d_dtable', '_d_armchair', '_d_car', '_d_shelf', '_d_toilet', '_d_desk', '_d_washer'];
  const RUGS = { 'p-carpet-a': 0xd8cdbb, 'p-carpet-b': 0xc4cfd3, 'p-carpet-c': 0xcfc3c0 };
  /* One furniture record from the 2D renderer: bounding rect (metres), rotation of the "back" (0/90/180/270), kind + options.
     Local frame: x = lateral, z = depth, back at -z (same convention as the 2D drawers). */
  function placeRec(g, f, y) {
    const [x0, z0, x1, z1] = f.r, bw = x1 - x0, bh = z1 - z0; if (bw < 0.05 || bh < 0.05) return;
    const swap = f.rot === 90 || f.rot === 270, lw = swap ? bh : bw, lh = swap ? bw : bh;
    const o = new T.Group(); o.position.set((x0 + x1) / 2, y, (z0 + z1) / 2); o.rotation.y = -f.rot * Math.PI / 180; g.add(o);
    const kw = f.kw || {}, bk = -lh / 2, fr = lh / 2;
    const M_ = (key, c, r, m) => fmats[key] || (fmats[key] = new T.MeshStandardMaterial({ color: c, roughness: r === undefined ? 0.8 : r, metalness: m || 0 }));
    const wood = M_('wood', 0x8a6240, 0.6), lwood = M_('lwood', 0xd8c3a0, 0.7), lin = M_('lin', 0xf4f1ea, 0.95), wht = M_('wht', 0xf4f4f2, 0.3),
      dark = M_('dark', 0x22262b, 0.5), steel = M_('steel', 0xb9bec6, 0.35, 0.8), cab = M_('cab', 0xd8d0c0, 0.7), topM = M_('top', 0x394150, 0.4),
      gl = fmats.gl || (fmats.gl = new T.MeshStandardMaterial({ color: 0x9cc4dc, roughness: 0.1, transparent: true, opacity: 0.3 }));
    const colS = kw.col || '#8c98a1', col = M_('fab' + colS, colS, 0.95), colL = M_('fabl' + colS, new T.Color(colS).lerp(new T.Color(0xffffff), 0.15), 0.95);
    const bxl = (sw, sh, sd, m, x, ly, z, rr) => { if (sw < 0.02 || sd < 0.02 || sh < 0.005) return null; const round = rr > 0 && sh > 0.06;
      const mm = new T.Mesh(round ? rgeo(sw, sh, sd, rr) : new T.BoxGeometry(sw, sh, sd), m); mm.position.set(x, ly + (round ? 0 : sh / 2), z); mm.castShadow = true; mm.receiveShadow = true; o.add(mm); return mm; };
    const cyl = (r, h, m, x, ly, z, seg) => { const c = new T.Mesh(new T.CylinderGeometry(r, r, h, seg || 12), m); c.position.set(x, ly + h / 2, z); c.castShadow = true; o.add(c); return c; };
    switch (f.f) {
      case '_d_bed': { const pl = kw.pillows || 2;
        bxl(lw, 0.32, lh, wood, 0, 0, 0, 0.03); bxl(lw + 0.04, 1.0, 0.08, wood, 0, 0, bk + 0.04, 0);
        bxl(lw - 0.08, 0.22, lh - 0.14, lin, 0, 0.32, 0.04, 0.08); bxl(lw - 0.1, 0.05, lh * 0.58, col, 0, 0.54, lh * 0.18, 0.06);
        for (let i = 0; i < pl; i++) bxl(pl === 1 ? lw * 0.5 : lw * 0.42, 0.12, 0.45, lin, pl === 1 ? 0 : (i ? 1 : -1) * lw * 0.25, 0.54, bk + 0.45, 0.05); break; }
      case '_d_sidetable': bxl(lw, 0.5, lh, wood, 0, 0, 0, 0.03); cyl(Math.min(lw, lh) * 0.2, 0.22, M_('lamp', 0xf6e9c8, 0.6), 0, 0.5, 0); break;
      case '_d_wardrobe': { bxl(lw, 2.1, lh, lwood, 0, 0, 0, 0); const n = Math.max(2, Math.round(lw / 0.9)); for (let i = 1; i < n; i++) bxl(0.015, 1.9, 0.01, wood, -lw / 2 + lw * i / n, 0.1, fr + 0.005, 0); break; }
      case '_d_rug': bxl(lw, 0.015, lh, M_('rug' + kw.pat, RUGS[kw.pat] || 0xd8cdbb, 1), 0, 0.005, 0, 0); break;
      case '_d_sofa': { const arm = Math.min(lw * 0.12, 0.22), back = lh * 0.28, sn = kw.seats || 3, sw_ = (lw - 2 * arm) / sn;
        bxl(lw, 0.42, lh, col, 0, 0, 0, 0.1); bxl(lw - 0.1, 0.5, back, col, 0, 0.42, bk + back / 2, 0.08);
        [-1, 1].forEach(sg => bxl(arm, 0.3, lh * 0.92, col, sg * (lw / 2 - arm / 2), 0.42, 0, 0.08));
        for (let i = 0; i < sn; i++) bxl(sw_ - 0.04, 0.14, lh - back - 0.08, colL, -(lw - 2 * arm) / 2 + sw_ * (i + 0.5), 0.42, back / 2 + 0.02, 0.06); break; }
      case '_d_coffee': bxl(lw, 0.38, lh, wood, 0, 0, 0, 0.03); bxl(lw * 0.84, 0.02, lh * 0.76, gl, 0, 0.38, 0, 0); break;
      case '_d_tv': bxl(lw, 0.45, lh, wood, 0, 0, 0, 0); bxl(lw * 0.6, 0.7, 0.04, dark, 0, 0.45, 0, 0); break;
      case '_d_armchair': bxl(lw, 0.4, lh, col, 0, 0, 0, 0.1); bxl(lw - 0.1, 0.45, lh * 0.25, col, 0, 0.4, bk + lh * 0.125, 0.08);
        [-1, 1].forEach(sg => bxl(lw * 0.14, 0.28, lh * 0.9, col, sg * (lw / 2 - lw * 0.07), 0.4, 0, 0.06)); break;
      case '_d_chair': bxl(lw, 0.05, lh, wood, 0, 0.45, 0, 0.03); bxl(lw, 0.45, 0.05, wood, 0, 0.5, bk + 0.025, 0); bxl(0.06, 0.45, 0.06, wood, 0, 0, 0, 0); break;
      case '_d_dtable': if (kw.rnd) { cyl(lw / 2, 0.05, wood, 0, 0.72, 0, 20); cyl(0.08, 0.72, wood, 0, 0, 0, 8); }
        else { bxl(lw, 0.05, lh, wood, 0, 0.72, 0, 0.03); [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(([a, b]) => bxl(0.07, 0.72, 0.07, wood, a * (lw / 2 - 0.08), 0, b * (lh / 2 - 0.08), 0)); } break;
      case '_d_kitchen_strip': { const th_ = 0.9, parts = kw.parts || [], fr_ = parts.filter(p => p[0] === 'fridge').sort((a, b) => a[1] - b[1]), up = []; let cur = 0;
        bxl(lw, th_, lh, cab, 0, 0, 0, 0); bxl(lw + 0.02, 0.04, lh + 0.03, topM, 0, th_, 0.005, 0);
        fr_.forEach(p => { if (p[1] > cur + 0.1) up.push([cur, p[1]]); cur = p[1] + p[2]; }); if (cur < lw - 0.1) up.push([cur, lw]);
        up.forEach(([a, b]) => bxl(b - a - 0.02, 0.7, 0.35, cab, -lw / 2 + (a + b) / 2, 1.5, bk + 0.175, 0));
        parts.forEach(([kind, px, pw_]) => { const cx = -lw / 2 + px + pw_ / 2;
          if (kind === 'fridge') bxl(pw_, 1.8, lh * 0.96, steel, cx, 0, 0, 0.02);
          else if (kind === 'sink') { bxl(pw_ * 0.8, 0.03, lh * 0.6, steel, cx, th_ + 0.04, 0, 0); cyl(0.02, 0.22, steel, cx, th_ + 0.04, bk + 0.12); }
          else if (kind === 'stove') [[-0.25, -0.25], [0.25, -0.25], [-0.25, 0.25], [0.25, 0.25]].forEach(([a, b]) => cyl(Math.min(pw_, lh) * 0.14, 0.015, dark, cx + a * pw_, th_ + 0.04, b * lh, 14)); });
        break; }
      case '_d_island': bxl(lw, 0.9, lh, cab, 0, 0, 0, 0.03); bxl(lw + 0.04, 0.04, lh + 0.04, topM, 0, 0.9, 0, 0);
        for (let i = 1; i <= 3; i++) cyl(0.2, 0.65, wood, -lw / 2 + lw * i / 4, 0, fr + 0.35, 14); break;
      case '_d_toilet': bxl(lw * 0.8, 0.8, lh * 0.26, wht, 0, 0, bk + lh * 0.13, 0.05); bxl(lw * 0.78, 0.4, lh * 0.7, wht, 0, 0, fr - lh * 0.35, 0.08); break;
      case '_d_basin': bxl(0.2, 0.8, 0.2, wht, 0, 0, 0, 0); bxl(lw, 0.12, lh, wht, 0, 0.8, 0, 0.05); bxl(lw * 0.8, 0.7, 0.02, M_('mir', 0xcfe3ee, 0.1, 0.6), 0, 1.2, bk + 0.01, 0); break;
      case '_d_shower': bxl(lw, 0.06, lh, wht, 0, 0, 0, 0); bxl(0.02, 2.0, lh, gl, lw / 2, 0.06, 0, 0); bxl(lw, 2.0, 0.02, gl, 0, 0.06, fr, 0); break;
      case '_d_shelf': for (let i = 0; i < 5; i++) bxl(lw, 0.03, lh, wood, 0, i * 0.5, 0, 0); [-1, 1].forEach(sg => bxl(0.03, 2.0, lh, wood, sg * (lw / 2 - 0.015), 0, 0, 0)); break;
      case '_d_washer': bxl(lw, 0.85, lh, wht, 0, 0, 0, 0.03); bxl(0.4, 0.4, 0.02, dark, 0, 0.25, fr + 0.005, 0); break;
      case '_d_desk': bxl(lw, 0.04, lh, wood, 0, 0.72, 0, 0); [-1, 1].forEach(sg => bxl(0.04, 0.72, lh, wood, sg * (lw / 2 - 0.03), 0, 0, 0)); bxl(lw * 0.32, 0.35, 0.03, dark, 0, 0.76, bk + 0.15, 0); break;
      case '_d_swivel': cyl(Math.min(lw, lh) / 2, 0.08, dark, 0, 0.45, 0, 14); cyl(0.03, 0.45, dark, 0, 0, 0, 8); bxl(lw * 0.7, 0.4, 0.06, dark, 0, 0.53, bk + 0.1, 0.03); break;
      case '_d_car': { const cm = M_('car' + colS, colS, 0.35, 0.6);
        bxl(lw, 0.7, lh * 0.97, cm, 0, 0.3, 0, 0.2); bxl(lw * 0.84, 0.5, lh * 0.45, M_('cabin', 0x2d3946, 0.2, 0.3), 0, 1.0, lh * 0.02, 0.1);
        [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(([a, b]) => { const w = cyl(0.32, 0.22, M_('tire', 0x16181c, 0.9), a * lw / 2, 0, b * lh * 0.3, 16); w.rotation.z = Math.PI / 2; w.position.y = 0.32; });
        [-1, 1].forEach(sg => bxl(lw * 0.18, 0.1, 0.03, M_('hl', 0xf5f1d0, 0.4), sg * lw * 0.3, 0.55, bk, 0)); break; }
      default: bxl(lw, 0.5, lh, wood, 0, 0, 0, 0);
    }
    if (blobMat && BLOBBED.indexOf(f.f) >= 0) { const bl = new T.Mesh(blobGeo, blobMat); bl.rotation.x = -Math.PI / 2; bl.scale.set(lw + 0.35, lh + 0.35, 1); bl.position.set(0, 0.012, 0); bl.renderOrder = 1; o.add(bl); }
  }
  function furnish(g, r, y, ri) {
    const mt = (c, rr, mm) => new T.MeshStandardMaterial({ color: c, roughness: rr ?? 0.8, metalness: mm || 0 });
    const wood = mt(0x8a6240, 0.6), fab = mt(0x6d7f95, 0.95), wht = mt(0xf4f4f2, 0.3), dark = mt(0x22262b, 0.5), steel = mt(0xb9bec6, 0.35, 0.8), lin = mt(0xe9e4da, 0.95), rugm = mt(0x8c97a6, 1);
    const w = r.w, d = r.d, o = new T.Group(); o.position.set(r.x, y, r.z); g.add(o);
    const b = (cx, cz, sw, sh, sd, m, ly) => { if (sw <= 0.05 || sd <= 0.05) return;
      const rr = (m === fab || m === lin) ? 0.1 : (m === wht && sw < 1.1) ? 0.05 : (m === wood && sh < 0.9 && sw > 0.35) ? 0.03 : 0, round = rr > 0 && sh > 0.06;
      const mm = new T.Mesh(round ? rgeo(sw, sh, sd, rr) : new T.BoxGeometry(sw, sh, sd), m);
      mm.position.set(cx, (ly || 0) + (round ? 0 : sh / 2), cz); mm.castShadow = true; mm.receiveShadow = true; o.add(mm);
      if (!ly && sh >= 0.3 && sw > 0.4 && sd > 0.4 && blobMat) { const bl = new T.Mesh(blobGeo, blobMat); bl.rotation.x = -Math.PI / 2; bl.scale.set(sw + 0.35, sd + 0.35, 1); bl.position.set(cx, 0.012, cz); bl.renderOrder = 1; o.add(bl); } };
    const t = r.type, wc = 0.25;
    if (t === 'bed' && w >= 2.4 && d >= 2.6) {
      const bw = w >= 3.2 && d >= 3.2 ? 1.6 : 1.0, bl = 2.0, cx = w / 2, cz = wc + bl / 2;
      b(cx, cz, bw, 0.3, bl, wood); b(cx, cz + 0.02, bw - 0.06, 0.22, bl - 0.1, lin, 0.3); b(cx, wc - 0.03, bw + 0.1, 1.0, 0.08, wood);
      b(cx, cz + bl / 2 - 0.55, bw - 0.1, 0.08, 0.7, fab, 0.52); [-1, 1].forEach(s => { if (bw > 1.2 || s > 0) b(cx + s * (bw > 1.2 ? 0.4 : 0), wc + 0.3, bw > 1.2 ? 0.6 : 0.5, 0.14, 0.35, wht, 0.52); });
      if (w > bw + 1.4) [-1, 1].forEach(s => b(cx + s * (bw / 2 + 0.3), wc + 0.2, 0.4, 0.5, 0.4, wood));
      b(cx, cz + bl / 2 + 0.6, Math.min(2.2, w - 0.8), 0.015, 1.2, rugm, 0);
      if (cx + bw / 2 + 0.9 < w - wc - 0.6) b(w - wc - 0.3, d / 2 + 0.3, 0.6, 2.1, Math.min(1.8, d - 1.2), wood);
      else if (wc + bl + 0.2 < d - wc - 0.7) b(cx, d - wc - 0.3, Math.min(1.8, w - 1), 2.1, 0.6, wood);
    } else if (t === 'living' && w >= 2.6 && d >= 2.6) {
      const sl = Math.min(2.3, w - 0.8), cz = wc + 0.45; b(w / 2, d / 2, Math.min(2.6, w - 0.6), 0.015, Math.min(1.9, d - 1.6), rugm);
      b(w / 2, cz, sl, 0.4, 0.9, fab); b(w / 2, wc + 0.1, sl, 0.5, 0.2, fab, 0.4); b(w / 2 - sl / 2 + 0.1, cz, 0.2, 0.25, 0.9, fab, 0.4); b(w / 2 + sl / 2 - 0.1, cz, 0.2, 0.25, 0.9, fab, 0.4);
      if (d >= 3.4) b(w / 2, cz + 1.1, 1.0, 0.4, 0.6, wood);
      if (w >= 4.2) [-1, 1].forEach(s => b(w / 2 + s * (sl / 2 + 0.6), cz + 0.9, 0.7, 0.45, 0.7, fab));
      if (d >= 3.4) { const tw = Math.min(1.8, w - 1); b(w / 2, d - wc - 0.2, tw, 0.45, 0.4, wood); b(w / 2, d - wc - 0.2, tw * 0.8, 0.7, 0.05, dark, 0.8); }
    } else if (t === 'kitchen' && w >= 1.8 && d >= 1.8) {
      const len = Math.min(w - 0.3, 3.2), x = wc / 2 + len / 2 + 0.1; b(x, 0.45, len, 0.9, 0.6, wood); b(x, 0.45, len + 0.02, 0.04, 0.64, dark, 0.9);
      b(x, 0.3, len, 0.6, 0.35, wood, 1.5); b(x, 0.12, len, 0.5, 0.02, wht, 0.92);
      b(x - len / 4, 0.45, 0.6, 0.05, 0.4, steel, 0.94); b(x + len / 4, 0.45, 0.55, 0.03, 0.5, dark, 0.94);
      if (len + 0.9 < w) b(len + 0.55, 0.45, 0.7, 1.8, 0.7, steel);
    } else if (t === 'dining') {
      const tw = Math.min(1.8, w - 1.4), td = Math.min(0.9, d - 1.4); if (tw > 0.7 && td > 0.5) {
        b(w / 2, d / 2, tw, 0.05, td, wood, 0.72); [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(([a, c]) => b(w / 2 + a * (tw / 2 - 0.07), d / 2 + c * (td / 2 - 0.07), 0.06, 0.72, 0.06, wood));
        [-1, 1].forEach(s => [-0.5, 0.5].forEach(k => { const cz = d / 2 + s * (td / 2 + 0.28); b(w / 2 + k * tw / 2, cz, 0.42, 0.05, 0.42, fab, 0.45); b(w / 2 + k * tw / 2, cz + s * 0.2, 0.42, 0.45, 0.05, fab, 0.45); b(w / 2 + k * tw / 2, cz, 0.05, 0.45, 0.05, wood); })); }
    } else if (t === 'bath' && w >= 1.4 && d >= 1.4) {
      b(wc + 0.35, wc + 0.3, 0.4, 0.4, 0.5, wht); b(wc + 0.35, wc + 0.1, 0.4, 0.4, 0.18, wht, 0.4);
      if (w >= 2.0) { b(w - wc - 0.4, wc + 0.25, 0.45, 0.8, 0.35, wht); b(w - wc - 0.4, wc + 0.25, 0.5, 0.06, 0.4, wht, 0.8); b(w - wc - 0.4, 0.1, 0.5, 0.7, 0.02, steel, 1.2); }
      if (d >= 1.9) { const s = Math.min(0.9, w - 1, d - 1); b(w - wc - s / 2, d - wc - s / 2, s, 0.05, s, wht); b(w - wc - s / 2, d - wc - s, s, 2.0, 0.02, new T.MeshStandardMaterial({ color: 0x9cc4dc, transparent: true, opacity: 0.3 })); b(w - wc - s, d - wc - s / 2, 0.02, 2.0, s, new T.MeshStandardMaterial({ color: 0x9cc4dc, transparent: true, opacity: 0.3 })); }
    } else if (t === 'store' && w >= 1.2) { for (let i = 0; i < 4; i++) b(w / 2, wc + 0.2, Math.min(w - 0.5, 2), 0.04, 0.4, wood, 0.4 + i * 0.5); b(wc + 0.1, wc + 0.2, 0.04, 2.0, 0.4, wood); }
    else if (t === 'stair') {
      const hasUp = D.levels.includes(r.level + 1); if (!hasUp) return;
      const long = w >= d, n = 17, rise = H / n, land = stairLanding(long ? w : d), run = ((long ? w : d) - 0.4 - land) / n, sw = Math.min(1.1, (long ? d : w) - 0.4);
      for (let i = 0; i < n; i++) { const hh = (i + 1) * rise, p = 0.2 + run * (i + 0.5); long ? b(p, d / 2, run, hh, sw, mt(0xc9c2b6, 0.7)) : b(w / 2, p, sw, hh, run, mt(0xc9c2b6, 0.7)); }
      if (land > 0) { if (long) b(w - land / 2, d / 2, land, H, d - 0.2, mt(0xc9c2b6, 0.7)); else b(w / 2, d - land / 2, w - 0.2, H, land, mt(0xc9c2b6, 0.7)); }
    } else if (t === 'garage') {
      const m = mt(0x5b6b82, 0.35, 0.6); b(w / 2, d / 2, 1.8, 0.7, 4.2, m, 0.3); b(w / 2, d / 2 - 0.1, 1.6, 0.5, 2.2, new T.MeshStandardMaterial({ color: 0x9cc4dc, transparent: true, opacity: .4 }), 1.0);
    }
  }

  /* ----- views / ui ----- */
  function setClip(on) {
    levelGroups.forEach((g, i) => g.children.forEach(c => { if (c === furnG[i]) return;
      c.traverse(o => { if (o.isMesh) [].concat(o.material).forEach(m => { m.clippingPlanes = on ? [clip] : null; m.needsUpdate = true; }); }); }));
  }
  function applyView() {
    const L = D.levels, top = L[L.length - 1], ex = state.mode === 'exploded' ? state.explode : 0;
    L.forEach(lv => { const g = levelGroups[lv]; g.visible = state.mode !== 'floor' && state.mode !== 'cutaway' ? true : state.mode === 'floor' ? lv === state.floor : true; g.position.y = lv * ex; furnG[lv].visible = state.furniture; });
    roofG.position.y = L.length > 1 ? top * ex : 0;
    roofG.children.forEach(c => { c.visible = state.mode === 'floor' ? (c.userData.lv ?? top) === state.floor : true; });
    roofG.visible = state.roof && state.mode !== 'cutaway' && state.mode !== 'floor' || (state.roof && state.mode === 'floor' && state.floor === top);
    labG.visible = state.labels; dimG.visible = state.dims;
    [labG, dimG].forEach(gp => gp.children.forEach(s => { const lv = s.userData.lv; s.visible = state.mode !== 'floor' || lv === state.floor; s.position.y += (lv * ex) - (s.userData.off || 0); s.userData.off = lv * ex; }));
    renderer.clippingPlanes = []; const cut = state.mode === 'cutaway';
    renderer.localClippingEnabled = cut;
    if (cut) { clip.constant = (state.floorSet ? state.floor : top) * H + 1.25; clip.normal.set(0, -1, 0); }
    setClip(cut);
    root.querySelectorAll('[data-v]').forEach(b => b.classList.toggle('on', b.dataset.v === (state.mode === 'floor' ? 'all' : state.mode) && state.mode !== 'floor'));
    root.querySelectorAll('[data-t]').forEach(b => b.classList.toggle('on', !!state[b.dataset.t]));
    root.querySelectorAll('[data-f]').forEach(b => b.classList.toggle('on', state.mode === 'floor' && +b.dataset.f === state.floor));
    paintSel(); dirty = true;
  }
  function refreshUi() {
    $('name').textContent = D.name; $('plot').textContent = `Plot ${D.pw.toFixed(1)} × ${D.pd.toFixed(1)} m · ${D.levels.length} floor${D.levels.length > 1 ? 's' : ''}`;
    $('style').value = state.style; $('floors').innerHTML = '<button data-v="all">All floors</button>' + D.levels.map(l => `<button data-f="${l}">${FLOORS[l] || 'Floor ' + l}</button>`).join('');
    $('rooms').innerHTML = D.rooms.map((r, i) => `<button data-r="${i}">${r.name} <small>· ${FLOORS[r.level] ? FLOORS[r.level].split(' ')[0] : r.level}</small></button>`).join('');
    if (D.warn.length) $('props').innerHTML = '<h4>Properties</h4><div>Select a room in the model or the list.</div><div class="warn">' + D.warn.join('<br>') + '</div>';
  }
  function paintSel() {
    roomMeshes.forEach(m => { const on = m.userData.room === state.sel; if (m.material.emissive) { m.material.emissive.set(on ? 0x1b4fa0 : 0x000000); m.material.emissiveIntensity = on ? 0.55 : 0; } });
    root.querySelectorAll('[data-r]').forEach(b => b.classList.toggle('on', +b.dataset.r === state.sel));
  }
  function selectRoom(i, focus) {
    if (i != null && typeof opts.onSelect === 'function') { try { opts.onSelect(i); } catch (e) { console.warn('[bp3d] onSelect failed', e); } }
    state.sel = i; const p = $('props');
    if (i == null) { p.innerHTML = '<h4>Properties</h4><div>Select a room in the model or the list.</div>'; paintSel(); dirty = true; return; }
    const r = D.rooms[i]; p.innerHTML = `<h4>Room</h4><div style="font-size:16px;font-weight:700">${r.name}</div><div>${FLOORS[r.level] || 'Floor ' + r.level}</div><br>
      <div>Width: <b>${r.w.toFixed(2)} m</b></div><div>Depth: <b>${r.d.toFixed(2)} m</b></div><div>Area: <b>${r.area.toFixed(1)} m²</b></div><div>Ceiling height: <b>${H.toFixed(1)} m</b></div><br><button data-back="1">← Whole house</button>`;
    if (focus) { const c = new T.Vector3(r.x + r.w / 2, r.level * H + 1, r.z + r.d / 2); fly(c.clone().add(new T.Vector3(0, Math.max(r.w, r.d) * 0.9 + 3, -(Math.max(r.w, r.d) * 0.8 + 3))), c); }
    paintSel(); dirty = true;
  }
  function camPreset(k, instant) {
    const c = center.clone(), R = radius; let p;
    const top = D.levels[D.levels.length - 1], fy = (state.mode === 'floor' ? state.floor : top) * H;
    if (k === 'front') p = new T.Vector3(c.x, c.y + R * 0.2, c.z - R * 1.2);
    else if (k === 'rear') p = new T.Vector3(c.x, c.y + R * 0.2, c.z + R * 1.2);
    else if (k === 'topdown') p = new T.Vector3(c.x, R * 1.9, c.z + 0.01);
    else if (k === 'interior') { state.mode = 'cutaway'; state.floorSet = true; applyView(); p = new T.Vector3(c.x + R * 0.35, fy + R * 0.7, c.z - R * 0.7); c.y = fy; }
    else if (k === 'floor') { if (state.mode !== 'floor') { state.mode = 'floor'; state.floor = state.floor || D.levels[0]; applyView(); } c.y = state.floor * H + 1; p = new T.Vector3(c.x + R * 0.3, c.y + R * 0.8, c.z - R * 0.8); }
    else p = new T.Vector3(c.x + R * 0.8, c.y + R * 0.7, c.z - R * 0.9);
    if (instant) { camera.position.copy(p); controls.target.copy(c); controls.update(); dirty = true; } else fly(p, c);
  }
  function setMode(v) {
    state.floorSet = false;
    if (v === 'top') { state.mode = 'all'; applyView(); return camPreset('topdown'); }
    state.mode = v === 'exterior' ? 'all' : v; applyView(); camPreset(v === 'exploded' ? 'iso' : v === 'cutaway' ? 'interior' : 'iso');
    if (v === 'cutaway') { state.mode = 'cutaway'; state.floorSet = true; state.floor = D.levels[D.levels.length - 1]; applyView(); }
  }
  function onUi(e) {
    const b = e.target.closest('button'); if (!b || !D) return; const d = b.dataset;
    if (d.v) { if (d.v === 'all') { state.mode = 'all'; state.floorSet = false; applyView(); camPreset('iso'); } else setMode(d.v); }
    else if (d.f != null) { state.mode = 'floor'; state.floor = +d.f; applyView(); camPreset('floor'); }
    else if (d.r != null) selectRoom(+d.r, true);
    else if (d.t) { state[d.t] = !state[d.t]; applyView(); }
    else if (d.c) d.c === 'reset' ? (state.mode = 'all', state.floorSet = false, state.sel = null, selectRoom(null), applyView(), camPreset('iso')) : camPreset(d.c);
    else if (d.z) { const off = camera.position.clone().sub(controls.target).multiplyScalar(d.z === 'in' ? 0.8 : 1.25); fly(controls.target.clone().add(off), controls.target.clone()); }
    else if (d.back) { selectRoom(null); camPreset('iso'); }
  }
  function onDown(e) { down = [e.clientX, e.clientY]; }
  function onUp(e) {
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4 || !D) return;
    const rc = renderer.domElement.getBoundingClientRect(); ptr.set(((e.clientX - rc.left) / rc.width) * 2 - 1, -((e.clientY - rc.top) / rc.height) * 2 + 1);
    raycaster.setFromCamera(ptr, camera); const hit = raycaster.intersectObjects(roomMeshes.filter(m => m.parent.visible), false)[0]; selectRoom(hit ? hit.object.userData.room : null, false);
  }

  /* ----- public ----- */
  function update(newLayout, style) {
    try { D = normalize(newLayout, opts); }
    catch (e) { clearHouse(); showMsg(e.message, true); return; }
    if (style) state.style = aliasStyle(style);
    state.style = STYLES[state.style] ? state.style : (STYLES[D.style] ? D.style : 'modern');
    state.sel = null; state.mode = 'cutaway'; state.floorSet = true; state.floor = D.levels[D.levels.length - 1]; rebuild();
  }
  function dispose() {
    if (dead) return; dead = true; cancelAnimationFrame(raf); ro && ro.disconnect(); clearHouse();
    if (renderer) { renderer.domElement.removeEventListener('pointerdown', onDown); renderer.domElement.removeEventListener('pointerup', onUp); controls.dispose(); disposeTree(scene); renderer.dispose(); renderer.forceContextLoss && renderer.forceContextLoss(); }
    root.removeEventListener('click', onUi); container.innerHTML = '';
  }
  state.style = aliasStyle(opts.style) || null;
  update(layout);
  return { update, dispose, setStyle: s => { if (STYLES[s]) { state.style = s; rebuild(); } }, get info() { return D; } };
}
let cssDone = false;
function injectCss() { if (cssDone) return; const s = document.createElement('style'); s.textContent = CSS; document.head.appendChild(s); cssDone = true; }
global.BP3D = { mount, normalize, STYLES };
})(window);