/* ==========================================================================
   BuildPlan AI - studio script
   Works with: backend.py (/generate-plan, /analyze-floorplan), House3d.js,
   Interiors.js. Globals used by those files are kept: $, esc, toast,
   currentResult, roomGeometry, selectRoom, attachRoomInteractions,
   renderEditor, build3DInto, render3D.
   ========================================================================== */

const API_URL = window.BUILDPLAN_API_URL || "http://127.0.0.1:8000";
const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;          // matches the backend cap (10 MB)

let currentResult = null;
let currentZoom = 1;
let uploadedFile = null;
let lastAnalysis = null;
let activeFloor = 0;                                 // floor shown in 2D / 3D / editor
let previewUrl = null;
let wizardStep = 1;
let facing = "South";
let elapsedTimer = null;

const $ = id => document.getElementById(id);
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#039;'}[c]));
const fmtDim = v => (v == null || v === "") ? "?" : esc(v);
const num = v => Number(v) || 0;

/* Give every inserted copy of the floor-plan SVG its own pattern / gradient / filter ids.
   The same SVG is shown in several places (planner, editor, comparison); duplicate ids
   would make the copy inside a hidden page win and the visible one lose its textures. */
let _svgUid = 0;
function uniqueSvg(svg){
  if(!svg) return svg;
  const p = "u" + (++_svgUid) + "-";
  let out = svg;
  [...svg.matchAll(/\bid="((?:g|p|f)-[^"]+)"/g)].forEach(m => {
    out = out.split(`id="${m[1]}"`).join(`id="${p}${m[1]}"`)
             .split(`url(#${m[1]})`).join(`url(#${p}${m[1]})`);
  });
  return out;
}

const EXTRA_LABELS = { open_kitchen: "Open kitchen", pooja: "Prayer room", study: "Study room", play_room: "Play room", home_theater: "Home theater", balcony: "Balcony" };

/* ===================== Errors from the API ===================== */

async function readApiError(response){
  let body;
  try{ body = await response.json(); }
  catch{ return `Server returned ${response.status}.`; }
  const d = body.detail;
  if(typeof d === "string") return d;
  if(Array.isArray(d)){
    return d.map(e => `${(e.loc || []).slice(1).join(".") || "input"}: ${e.msg}`).join("\n");
  }
  if(d && typeof d === "object"){
    const errs = Array.isArray(d.errors)
      ? d.errors.map(e => e && e.message ? `${e.name ? e.name + ": " : ""}${e.message}` : String(e))
      : [];
    return [d.message, ...errs].filter(Boolean).join("\n");
  }
  return `Server returned ${response.status}.`;
}

/* ===================== Navigation ===================== */

function showPage(pageId){
  document.querySelectorAll(".page").forEach(p => p.classList.remove("active-page"));
  const page = $(pageId);
  if(page) page.classList.add("active-page");
  document.querySelectorAll(".nav-item").forEach(n => n.classList.toggle("active", n.dataset.page === pageId));
  if(pageId === "editor") renderEditor();
  if(pageId === "threeD"){ render3D(); setTimeout(applyDisplayState, 260); }
  if(pageId === "build") renderBuild();
  if(pageId === "interiors") renderInteriors();
  if(pageId === "planner" && wizardStep === 4 && !currentResult) wizardGo(1);
  window.scrollTo({top:0,behavior:"smooth"});
}
document.querySelectorAll(".nav-item").forEach(btn => btn.addEventListener("click", () => showPage(btn.dataset.page)));

function toast(msg){
  const t = $("toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(window.toastTimer); window.toastTimer = setTimeout(() => t.classList.remove("show"), 2800);
}

/* ===================== Wizard ===================== */

const STEP_TEXT = {
  1: ["Create your house plan", "Tell us about your plot and requirements. Our AI will generate a checked concept."],
  2: ["House requirements", "Select your requirements and preferences."],
  3: ["Style & preferences", "Choose a look and add anything else the designer should know."],
  4: ["Your house plan", "Generated from your requirements."]
};

function wizardGo(n){
  wizardStep = Math.max(1, Math.min(4, n));
  document.querySelectorAll(".wizard-panel").forEach(p => p.classList.toggle("active", Number(p.dataset.step) === wizardStep));
  document.querySelectorAll("#wizardSteps li").forEach(li => {
    const s = Number(li.dataset.step);
    li.classList.toggle("active", s === wizardStep);
    li.classList.toggle("done", s < wizardStep);
  });
  $("planner").classList.toggle("on-result", wizardStep === 4);
  $("plannerTitle").textContent = STEP_TEXT[wizardStep][0];
  $("plannerSub").textContent = STEP_TEXT[wizardStep][1];
  if(wizardStep === 3) buildReview();
  window.scrollTo({top:0,behavior:"smooth"});
}
function wizardNext(){
  if(wizardStep === 1 && !validatePlot()) return;
  wizardGo(wizardStep + 1);
}
function wizardBack(){ wizardGo(wizardStep - 1); }

document.querySelectorAll("#wizardSteps li").forEach(li => li.addEventListener("click", () => {
  const s = Number(li.dataset.step);
  if(s < wizardStep || (s === 4 && currentResult)) wizardGo(s);
}));

function validatePlot(){
  const w = num($("plotWidth").value), l = num($("plotLength").value);
  if(!(w > 0 && w <= 1000 && l > 0 && l <= 1000)){
    toast("Plot width and length must each be between 1 and 1000 ft.");
    return false;
  }
  return true;
}

/* ----- plot preview and orientation ----- */

function updatePlotPreview(){
  const w = num($("plotWidth").value), l = num($("plotLength").value);
  const area = $("plotArea");
  if(area) area.textContent = (w > 0 && l > 0) ? `Plot area: ${Math.round(w * l).toLocaleString()} sq ft` : "Enter both dimensions";
  const svg = $("plotPreview");
  if(!svg) return;
  if(!(w > 0 && l > 0)){ svg.innerHTML = ""; return; }
  const k = Math.min(190 / w, 270 / l), pw = w * k, ph = l * k;
  const x0 = (300 - pw) / 2, y0 = (380 - ph) / 2 + 6;
  const tree = (cx, cy, r) => `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${r}" fill="#7FA66B" opacity=".85"/><circle cx="${(cx - r * .25).toFixed(1)}" cy="${(cy - r * .25).toFixed(1)}" r="${(r * .55).toFixed(1)}" fill="#A5C58F"/>`;
  svg.innerHTML = `
    <rect x="${x0.toFixed(1)}" y="${y0.toFixed(1)}" width="${pw.toFixed(1)}" height="${ph.toFixed(1)}" fill="#F4F1EA" stroke="#1B4F8F" stroke-width="2"/>
    <rect x="${(x0 + 8).toFixed(1)}" y="${(y0 + 8).toFixed(1)}" width="${(pw - 16).toFixed(1)}" height="${(ph - 16).toFixed(1)}" fill="none" stroke="#B9C6D8" stroke-width="1" stroke-dasharray="5 4"/>
    ${tree(x0 + 4, y0 + 4, 11)}${tree(x0 + pw - 4, y0 + 4, 11)}${tree(x0 + 4, y0 + ph - 4, 11)}${tree(x0 + pw - 4, y0 + ph - 4, 11)}
    <text x="150" y="${(y0 + ph / 2 - 4).toFixed(1)}" text-anchor="middle" font-family="Inter,Arial,sans-serif" font-weight="700" font-size="13" fill="#14233B">PLOT</text>
    <text x="150" y="${(y0 + ph / 2 + 14).toFixed(1)}" text-anchor="middle" font-family="Inter,Arial,sans-serif" font-size="12" fill="#5A6B84">${esc(w)} × ${esc(l)} ft</text>
    <line x1="${x0.toFixed(1)}" y1="${(y0 - 14).toFixed(1)}" x2="${(x0 + pw).toFixed(1)}" y2="${(y0 - 14).toFixed(1)}" stroke="#1B4F8F" stroke-width="1"/>
    <text x="150" y="${(y0 - 20).toFixed(1)}" text-anchor="middle" font-family="Inter,Arial,sans-serif" font-size="12" fill="#1B4F8F">${esc(w)} ft</text>
    <line x1="${(x0 + pw + 14).toFixed(1)}" y1="${y0.toFixed(1)}" x2="${(x0 + pw + 14).toFixed(1)}" y2="${(y0 + ph).toFixed(1)}" stroke="#1B4F8F" stroke-width="1"/>
    <text x="${(x0 + pw + 20).toFixed(1)}" y="${(y0 + ph / 2).toFixed(1)}" font-family="Inter,Arial,sans-serif" font-size="12" fill="#1B4F8F">${esc(l)} ft</text>`;
}

function setFacing(dir){
  facing = dir;
  document.querySelectorAll(".compass .dir").forEach(b => b.classList.toggle("active", b.dataset.dir === dir));
  const t = $("facingText"); if(t) t.textContent = dir;
}

/* ----- steppers, chips, checkboxes, style cards ----- */

function setValue(id, v){
  $(id).value = v;
  const out = $(id + "Out"); if(out) out.textContent = v;
  document.querySelectorAll(`.chips[data-for="${id}"] button`).forEach(b => b.classList.toggle("active", Number(b.dataset.v) === Number(v)));
}
function stepValue(id, dir, min, max){
  setValue(id, Math.max(min, Math.min(max, num($(id).value) + dir)));
}
function syncParking(){ $("parking").value = $("parkingCheck").checked ? "true" : "false"; }
function pickStyle(name){
  $("style").value = name;
  document.querySelectorAll("#styleGrid .style-card").forEach(c => c.classList.toggle("active", c.dataset.style === name));
}

function selectedExtras(){
  return [...document.querySelectorAll('input[name="extraRoom"]:checked')].map(i => i.value);
}
function composeRequirements(){
  const parts = [];
  const base = $("requirements").value.trim();
  if(base) parts.push(base);
  const feats = [...document.querySelectorAll('input[name="feature"]:checked')].map(i => i.value);
  if(feats.length) parts.push("Include " + feats.join(", ") + ".");
  parts.push(`The front of the plot faces ${facing.toLowerCase()}.`);
  return parts.join(" ");
}

function buildReview(){
  const extras = selectedExtras().map(k => EXTRA_LABELS[k] || k);
  const rows = [
    ["Plot", `${num($("plotWidth").value)} × ${num($("plotLength").value)} ft, front faces ${facing.toLowerCase()}`],
    ["Rooms", `${$("bedrooms").value} bedroom(s), ${$("bathrooms").value} bathroom(s)`],
    ["Floors", $("floors").value],
    ["Parking", $("parking").value === "true" ? "Yes" : "No"],
    ["Extra rooms", extras.length ? extras.join(", ") : "None"]
  ];
  $("reviewCard").innerHTML = `<h4>Your brief</h4><dl>${rows.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>`;
}

/* ===================== Generate ===================== */

function setLoading(loading){
  const b = $("generateBtn");
  b.disabled = loading;
  b.innerHTML = loading
    ? `<span class="spinner tiny"></span>Generating…`
    : `Generate house plan <span aria-hidden="true">→</span>`;
}

function startElapsed(){
  stopElapsed();
  const t0 = Date.now();
  elapsedTimer = setInterval(() => { const el = $("elapsed"); if(el) el.textContent = Math.round((Date.now() - t0) / 1000); }, 500);
}
function stopElapsed(){ if(elapsedTimer){ clearInterval(elapsedTimer); elapsedTimer = null; } }

function loadingMarkup(){
  const steps = ["Understanding plot dimensions", "Extracting room requirements", "Retrieving construction guidance", "Checking spatial constraints", "Generating conceptual layout", "Validating room geometry"];
  return `
    <div class="gen-card">
      <div class="gen-visual" aria-hidden="true">
        <svg viewBox="0 0 260 200"><g fill="none" stroke="#7BA6D6" stroke-width="2" stroke-linejoin="round"><path d="M130 22 226 72v66l-96 50-96-50V72z" fill="#EAF2FB"/><path d="M34 72l96 50 96-50M130 122v66"/><path d="M82 47l96 50M178 47 82 97" opacity=".6"/></g><circle cx="130" cy="122" r="6" fill="#1B4F8F"/></svg>
      </div>
      <div class="gen-body">
        <h3>BuildPlan AI is working…</h3>
        <p class="muted">Our AI is analysing your requirements and generating a house concept.</p>
        <ul class="gen-steps">${steps.map(s => `<li><span class="dot"></span>${esc(s)}</li>`).join("")}</ul>
        <div class="gen-progress">
          <strong>Creating your house concept…</strong>
          <div class="bar indeterminate"><i></i></div>
          <p class="muted small">Elapsed: <span id="elapsed">0</span> s. Models run on your computer, so this usually takes 30 to 90 seconds.</p>
        </div>
      </div>
    </div>`;
}

function startGeneration(){
  if($("generateBtn").disabled) return;
  if(!validatePlot()){ wizardGo(1); return; }
  wizardGo(4);
  generatePlan();
}

async function generatePlan(){
  const plotWidth = num($("plotWidth").value), plotLength = num($("plotLength").value);
  const bedrooms = num($("bedrooms").value), bathrooms = num($("bathrooms").value);
  const floors = num($("floors").value), parking = $("parking").value === "true";
  const style = $("style").value, requirements = composeRequirements();
  const extraRooms = selectedExtras();

  $("plannerResult").innerHTML = loadingMarkup();
  setLoading(true);
  startElapsed();

  const requestBody = {
    plot_width: plotWidth, plot_length: plotLength, bedrooms, bathrooms,
    floors, parking, style, additional_requirements: requirements,
    extra_rooms: extraRooms
  };

  try{
    const response = await fetch(`${API_URL}/generate-plan`, {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(requestBody)
    });
    if(!response.ok) throw new Error(await readApiError(response));
    const data = await response.json();
    if(!data.success) throw new Error("House plan generation failed.");
    currentResult = { data, input: { plotWidth, plotLength, bedrooms, bathrooms, floors, parking, style, requirements, extraRooms } };
    window.buildPlanResult = currentResult;
    applyFloor(0);
    renderResult();
    toast("Your house plan is ready.");
  }catch(err){
    console.error(err);
    const offline = err instanceof TypeError;       // fetch could not reach the server at all
    const msg = offline ? "Cannot reach the backend. Start it with the command below and make sure Ollama is running." : err.message;
    $("plannerResult").innerHTML = `
      <div class="error-card">
        <h3>We could not generate the plan</h3>
        <p style="white-space:pre-line">${esc(msg)}</p>
        ${offline ? "<code>uvicorn backend:app --reload --port 8000</code>" : ""}
        <div class="error-actions"><button class="btn-ghost" onclick="wizardGo(2)">Change requirements</button><button class="btn-primary" onclick="startGeneration()">Try again</button></div>
      </div>`;
  }finally{
    stopElapsed();
    setLoading(false);
  }
}

/* ===================== Floors ===================== */

function applyFloor(level){
  const d = currentResult.data, plans = d.layout?.floor_plans || [];
  const fp = plans[level]; if(!fp) return;
  activeFloor = level;
  d.layout.rooms = fp.rooms;
  const entry = d.floorplan_svgs && d.floorplan_svgs[level];
  d.floorplan_svg = (typeof entry === "string" ? entry : entry && entry.svg) || d.floorplan_svg;
}
function switchFloor(level){
  applyFloor(level);
  const card = $("room3dCard"); if(card) card.classList.add("hidden");
  renderResult();
}
const floorName = (f, i) => f?.name || f?.label || `Floor ${i + 1}`;

/* ===================== Result ===================== */

function checkRows(list){
  return list.map(v => {
    const st = String(v.status || "").toUpperCase();
    const cls = st === "PASS" ? "pass" : (st === "FAIL" ? "fail" : "warn");
    return `<div class="check ${cls}"><span class="tag">${esc(st || "INFO")}</span><div><strong>${esc(v.name)}</strong><span class="msg">${esc(v.message)}</span></div></div>`;
  }).join("");
}

function renderResult(){
  const {data, input} = currentResult;
  const plan = data.plan || {}, layout = data.layout || {};
  const plans = Array.isArray(layout.floor_plans) ? layout.floor_plans : [];
  const validations = [...(Array.isArray(data.validation) ? data.validation : []), ...(Array.isArray(data.layout_validation) ? data.layout_validation : [])];
  const warnings = Array.isArray(data.warnings) ? data.warnings : [];
  const fail = validations.filter(v => String(v.status || "").toUpperCase() === "FAIL").length;
  const passed = validations.filter(v => String(v.status || "").toUpperCase() === "PASS").length;
  const suggestions = Array.isArray(plan.suggestions) ? plan.suggestions : [];
  const extras = (data.extra_rooms || input.extraRooms || []).map(k => EXTRA_LABELS[k] || k);
  const svg = uniqueSvg(data.floorplan_svg) || "";

  const floorTabs = plans.length > 1
    ? `<div class="floor-tabs" role="tablist" aria-label="Floors">${plans.map((f, i) => `<button type="button" class="${i === activeFloor ? "active" : ""}" onclick="switchFloor(${i})">${esc(floorName(f, i))}</button>`).join("")}</div>`
    : "";

  const info = [
    ["Plot size", `${input.plotWidth} × ${input.plotLength} ft`],
    ["Bedrooms", input.bedrooms],
    ["Bathrooms", input.bathrooms],
    ["Floors", layout.floors || input.floors],
    ["Parking", input.parking ? "Yes" : "No"],
    ["Style", input.style]
  ];
  if(extras.length) info.push(["Extra rooms", extras.join(", ")]);
  if(layout.built_up_area_sqft) info.push(["Built-up area", `${Math.round(layout.built_up_area_sqft).toLocaleString()} sq ft`]);

  $("plannerResult").innerHTML = `
    <div class="result-card">
      <div class="result-head">
        <div><h3>Generated House Plan</h3><p>Conceptual layout generated from your requirements.</p></div>
        <div class="result-actions">
          <span class="badge ${fail === 0 ? "ok" : "warn"}">${fail === 0 ? "All checks passed" : "Review required"}</span>
          <button class="btn-tool" onclick="downloadPlan()">Download SVG</button>
          <button class="btn-tool" onclick="window.print()">Print</button>
          <button class="btn-tool" onclick="wizardGo(1)">Edit inputs</button>
        </div>
      </div>
      <div class="tab-row">
        <div class="view-tabs" role="tablist" aria-label="Views">
          <button type="button" class="view-tab active" onclick="switchResultView('2d',this)">2D Floor Plan</button>
          <button type="button" class="view-tab" onclick="switchResultView('3d',this)">3D View</button>
          <button type="button" class="view-tab" onclick="switchResultView('rooms',this)">Room Details</button>
          <button type="button" class="view-tab" onclick="switchResultView('insights',this)">Build Insights</button>
        </div>
        ${floorTabs}
      </div>
      <div class="result-body">
        <div class="plan-col">
          <div id="resultVisual" class="svg-stage">${svg || '<div class="empty-state"><h3>No drawing returned</h3></div>'}</div>
        </div>
        <aside class="info-col">
          <div class="card flat">
            <h4 class="card-title">Plan information</h4>
            <dl class="info-list">${info.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>
          </div>
          ${warnings.length ? `<div class="card flat"><h4 class="card-title">Notes</h4><ul class="note-list">${warnings.map(w => `<li>${esc(w)}</li>`).join("")}</ul></div>` : ""}
          <div class="card flat">
            <h4 class="card-title">Checks <span class="count">${passed} passed${fail ? `, ${fail} failed` : ""}</span></h4>
            ${validations.length ? checkRows(validations) : "<p class='muted small'>No check results returned.</p>"}
          </div>
          ${suggestions.length ? `<div class="card flat"><h4 class="card-title">Suggestions</h4><ul class="note-list">${suggestions.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
          ${data.rag_guidance ? `<details class="card flat guidance"><summary>Retrieved guidance</summary><div class="rag-box">${esc(data.rag_guidance)}</div></details>` : ""}
        </aside>
      </div>
    </div>`;
  attachRoomInteractions();
}

function switchResultView(view, button){
  document.querySelectorAll(".view-tab").forEach(b => b.classList.remove("active"));
  button.classList.add("active");
  const oldMount = $("result3dMount"); if(oldMount) disposeThreeInstance(oldMount);
  const stage = $("resultVisual");
  const d = currentResult.data;

  if(view === "2d"){
    stage.className = "svg-stage";
    stage.innerHTML = uniqueSvg(d.floorplan_svg) || "<div class='empty-state'><h3>No 2D plan</h3></div>";
    attachRoomInteractions();
  }else if(view === "3d"){
    stage.className = "svg-stage";
    stage.innerHTML = `<div class="mount3d" id="result3dMount"></div>`;
    build3DInto("result3dMount");
  }else if(view === "rooms"){
    const rooms = d.layout?.rooms || [];
    stage.className = "panel-flow";
    stage.innerHTML = `
      <table class="room-table">
        <thead><tr><th>Room</th><th>Size</th><th>Area</th></tr></thead>
        <tbody>${rooms.map((r, i) => `<tr onclick="selectRoom(${i})" tabindex="0"><td>${esc(r.name || "Room")}</td><td>${num(r.width).toFixed(1)} × ${num(r.length).toFixed(1)} ft</td><td>${(num(r.width) * num(r.length)).toFixed(0)} sq ft</td></tr>`).join("")}</tbody>
      </table>
      <div id="resultRoomDetails" class="inline-room"><p class="muted small">Select a room to see its details.</p></div>`;
  }else{
    stage.className = "panel-flow";
    stage.innerHTML = `<div class="insights-grid compact">${insightsMarkup()}</div>`;
  }
}

/* ===================== Rooms: details and neighbours ===================== */

function roomBounds(rooms){
  return rooms.reduce((b, r) => ({
    x0: Math.min(b.x0, num(r.x)), y0: Math.min(b.y0, num(r.y)),
    x1: Math.max(b.x1, num(r.x) + num(r.width)), y1: Math.max(b.y1, num(r.y) + num(r.length))
  }), {x0: Infinity, y0: Infinity, x1: -Infinity, y1: -Infinity});
}

function neighbours(room, rooms){
  const eps = 0.3, out = [];
  rooms.forEach(o => {
    if(o === room) return;
    const ox = Math.min(num(room.x) + num(room.width), num(o.x) + num(o.width)) - Math.max(num(room.x), num(o.x));
    const oy = Math.min(num(room.y) + num(room.length), num(o.y) + num(o.length)) - Math.max(num(room.y), num(o.y));
    const sideTouch = (Math.abs(num(room.x) + num(room.width) - num(o.x)) < eps || Math.abs(num(o.x) + num(o.width) - num(room.x)) < eps) && oy >= 2;
    const frontTouch = (Math.abs(num(room.y) + num(room.length) - num(o.y)) < eps || Math.abs(num(o.y) + num(o.length) - num(room.y)) < eps) && ox >= 2;
    if(sideTouch || frontTouch) out.push(o.name || "Room");
  });
  return out;
}

function roomFacts(room, rooms){
  const w = num(room.width), l = num(room.length), area = w * l;
  const total = rooms.reduce((s, r) => s + num(r.width) * num(r.length), 0) || 1;
  const ratio = Math.max(w, l) / Math.max(0.01, Math.min(w, l));
  const b = roomBounds(rooms), eps = 0.3;
  const outer = [num(room.x) <= b.x0 + eps, num(room.y) <= b.y0 + eps, num(room.x) + w >= b.x1 - eps, num(room.y) + l >= b.y1 - eps].filter(Boolean).length;
  const shape = ratio <= 1.6 ? "comfortable" : (ratio <= 2.2 ? "slightly long" : "long and narrow");
  return {
    w, l, area, next: neighbours(room, rooms),
    obs: [
      `Proportion ${ratio.toFixed(1)} : 1, ${shape}`,
      `${(area / total * 100).toFixed(0)}% of this floor's area`,
      outer > 0 ? `${outer} outer wall${outer > 1 ? "s" : ""}, so daylight and ventilation are possible` : "No outer wall, so it relies on artificial light"
    ]
  };
}

function roomCardMarkup(room, rooms, withClose){
  const f = roomFacts(room, rooms);
  return `
    ${withClose ? `<button class="card-close" onclick="this.closest('.room-card').classList.add('hidden')" aria-label="Close">×</button>` : ""}
    <h4 class="room-title">${esc(room.name || "Room")}</h4>
    <p class="room-size">${f.w.toFixed(1)} × ${f.l.toFixed(1)} ft <span>${f.area.toFixed(0)} sq ft</span></p>
    <div class="facts"><strong>Next to</strong><p>${f.next.length ? esc(f.next.join(", ")) : "No neighbouring rooms found"}</p></div>
    <div class="facts"><strong>Observations</strong><ul>${f.obs.map(o => `<li>${esc(o)}</li>`).join("")}</ul></div>`;
}

function selectRoom(index){
  if(!currentResult) return;
  const rooms = currentResult.data.layout?.rooms || [];
  const room = rooms[index]; if(!room) return;
  document.querySelectorAll(".floorplan-room").forEach((el, i) => el.classList.toggle("selected", i === index));
  const inline = $("resultRoomDetails");
  if(inline) inline.innerHTML = roomCardMarkup(room, rooms, false);
  const editor = $("roomDetails");
  if(editor) editor.innerHTML = `<div class="room-panel">${roomCardMarkup(room, rooms, false)}</div>`;
  const card = $("room3dCard");
  if(card){ card.innerHTML = roomCardMarkup(room, rooms, true); card.classList.remove("hidden"); }
}

function attachRoomInteractions(){
  document.querySelectorAll("#resultVisual .floorplan-room, #editorSvg .floorplan-room").forEach((el, i) => {
    el.addEventListener("click", () => selectRoom(i));
  });
  if(typeof applyThemesTo2D === "function") applyThemesTo2D();
}

/* ===================== Editor ===================== */

function renderEditor(){
  const target = $("editorSvg");
  if(!currentResult){
    target.innerHTML = `<div class="empty-state"><div>▦</div><h3>No plan yet</h3><p>Generate a house plan to inspect it here.</p><button class="btn-primary" onclick="showPage('planner')">Create a plan</button></div>`;
    return;
  }
  target.innerHTML = uniqueSvg(currentResult.data.floorplan_svg) || "";
  attachRoomInteractions();
  setupPlanPan();
  applyPlanTransform();
}
let planPan = {x: 0, y: 0};
function applyPlanTransform(){
  const svg = document.querySelector("#editorSvg svg"); if(!svg) return;
  svg.style.transformOrigin = "0 0";
  svg.style.transform = (currentZoom === 1 && !planPan.x && !planPan.y) ? "" : `translate(${planPan.x}px, ${planPan.y}px) scale(${currentZoom})`;
}
function zoomPlan(factor){ currentZoom = Math.max(.55, Math.min(4, currentZoom * factor)); applyPlanTransform(); }
function resetPlanView(){ currentZoom = 1; planPan = {x: 0, y: 0}; applyPlanTransform(); }
function setupPlanPan(){
  const box = $("editorSvg"); if(!box || box.dataset.panReady) return;
  box.dataset.panReady = "1"; box.style.overflow = "hidden"; box.style.touchAction = "none";
  let start = null, moved = false;
  box.addEventListener("wheel", e => { if(!currentResult) return; e.preventDefault(); zoomPlan(e.deltaY < 0 ? 1.1 : 0.9); }, {passive: false});
  box.addEventListener("pointerdown", e => { if(e.button !== 0 || !currentResult) return; start = {x: e.clientX - planPan.x, y: e.clientY - planPan.y, cx: e.clientX, cy: e.clientY}; moved = false; });
  window.addEventListener("pointermove", e => {
    if(!start) return;
    if(!moved && Math.hypot(e.clientX - start.cx, e.clientY - start.cy) < 5) return;
    moved = true; box.style.cursor = "grabbing";
    planPan = {x: e.clientX - start.x, y: e.clientY - start.y}; applyPlanTransform();
  });
  window.addEventListener("pointerup", () => { start = null; box.style.cursor = ""; });
  box.addEventListener("click", e => { if(moved){ e.stopPropagation(); e.preventDefault(); moved = false; } }, true);   // a drag is not a room click
}

function roomGeometry(){
  const rooms = currentResult?.data?.layout?.rooms || [];
  if(!rooms.length) return [];
  const pw = num(currentResult?.data?.layout?.plot_width || currentResult?.input?.plotWidth || $("plotWidth")?.value || 30);
  const pl = num(currentResult?.data?.layout?.plot_length || currentResult?.input?.plotLength || $("plotLength")?.value || 40);
  return rooms.map((r, i) => ({
    name: r.name || `Room ${i + 1}`,
    x: num(r.x), y: num(r.y), w: num(r.width) || 1, h: num(r.length) || 1, pw, pl
  }));
}

/* ===================== 3D page controls ===================== */

function setAngle(mode, btn){
  set3DMode(mode);
  document.querySelectorAll("#angleTabs button").forEach(b => b.classList.toggle("active", b === btn));
}

function applyVisualStyle(inst, style){
  inst.scene.traverse(o => {
    if(!o.isMesh) return;
    if(!o.userData.origMat) o.userData.origMat = o.material;
    if(style === "materials"){ o.material = o.userData.origMat; return; }
    if(style === "wireframe"){
      if(!o.userData.wireMat) o.userData.wireMat = new THREE.MeshBasicMaterial({color: 0x1B4F8F, wireframe: true});
      o.material = o.userData.wireMat; return;
    }
    if(!o.userData.clayMat) o.userData.clayMat = new THREE.MeshStandardMaterial({color: 0xE9E4DA, roughness: .9});
    o.material = o.userData.clayMat;
  });
}

function applyDisplayState(){
  if(typeof currentThreeInstance !== "function") return;
  const inst = currentThreeInstance();
  if(!inst || !inst.H) return;
  const walls = $("tgWalls").checked, cut = $("tgCutaway").checked;
  $("tgCutaway").disabled = !walls;
  inst.mode = !walls ? "open" : (cut ? "cut" : "full");
  inst.H.F.visible = $("tgFurn").checked;
  inst.H.LB.visible = $("tgLabels").checked;
  const style = document.querySelector('input[name="vstyle"]:checked')?.value || "materials";
  if(typeof THREE !== "undefined") applyVisualStyle(inst, style);
}

function rebuild3D(){
  render3D();
  setTimeout(applyDisplayState, 260);
}

/* ===================== Build insights ===================== */

const CATEGORIES = [
  ["Living", /living|hall/i], ["Bedrooms", /bed/i], ["Kitchen", /kitchen/i], ["Dining", /dining/i],
  ["Bathrooms", /bath|toilet/i], ["Parking", /park|garage/i], ["Stairs", /stair/i]
];

function insightsData(){
  const d = currentResult.data, i = currentResult.input, layout = d.layout || {};
  const plans = (layout.floor_plans && layout.floor_plans.length) ? layout.floor_plans : [{rooms: layout.rooms || []}];
  const isOpen = r => /open|garden|terrace/i.test(r.name || "");
  const all = plans.flatMap(f => (f.rooms || []).filter(r => !isOpen(r)));
  const area = r => num(r.width) * num(r.length);
  const built = Number(layout.built_up_area_sqft) || all.reduce((s, r) => s + area(r), 0);
  const ground = (plans[0].rooms || []).filter(r => !isOpen(r)).reduce((s, r) => s + area(r), 0);
  const plot = i.plotWidth * i.plotLength;
  const util = plot > 0 ? Math.min(100, ground / plot * 100) : 0;
  const dist = {};
  all.forEach(r => {
    const cat = (CATEGORIES.find(([, re]) => re.test(r.name || "")) || ["Other"])[0];
    dist[cat] = (dist[cat] || 0) + area(r);
  });
  const rows = Object.entries(dist).sort((a, b) => b[1] - a[1]);
  return {d, i, layout, plans, built, ground, plot, util, rows, rooms: all.length};
}

function insightsMarkup(){
  const {d, layout, built, ground, plot, util, rows, rooms} = insightsData();
  const validations = [...(Array.isArray(d.validation) ? d.validation : []), ...(Array.isArray(d.layout_validation) ? d.layout_validation : [])];
  const good = validations.filter(v => String(v.status || "").toUpperCase() === "PASS");
  const issues = validations.filter(v => String(v.status || "").toUpperCase() !== "PASS");
  const suggestions = Array.isArray(d.plan?.suggestions) ? d.plan.suggestions : [];
  const warnings = Array.isArray(d.warnings) ? d.warnings : [];
  const recs = [
    ...issues.map(v => `${v.name}: ${v.message}`),
    ...warnings,
    ...suggestions
  ];
  const total = rows.reduce((s, [, a]) => s + a, 0) || 1;

  return `
    <div class="insight-col">
      <div class="card">
        <h3 class="card-title">Key metrics</h3>
        <div class="meter">
          <div class="meter-head"><span>Plot utilisation</span><strong>${util.toFixed(0)}%</strong></div>
          <div class="bar"><i style="width:${util.toFixed(0)}%"></i></div>
          <p class="muted small">Ground floor covers ${Math.round(ground).toLocaleString()} of ${Math.round(plot).toLocaleString()} sq ft.</p>
        </div>
        <div class="metric-row">
          <div><strong>${Math.round(built).toLocaleString()}</strong><span>sq ft built-up</span></div>
          <div><strong>${layout.floors || 1}</strong><span>floor${(layout.floors || 1) > 1 ? "s" : ""}</span></div>
          <div><strong>${rooms}</strong><span>rooms</span></div>
        </div>
        <h4 class="sub-title">Room distribution</h4>
        <div class="dist">${rows.map(([name, a]) => `<div class="dist-row"><span>${esc(name)}</span><div class="bar slim"><i style="width:${(a / total * 100).toFixed(0)}%"></i></div><strong>${(a / total * 100).toFixed(0)}%</strong></div>`).join("")}</div>
      </div>
    </div>
    <div class="insight-col">
      <div class="card">
        <h3 class="card-title">Planning insights</h3>
        <ul class="tick-list">${good.length ? good.slice(0, 8).map(v => `<li>${esc(v.message || v.name)}</li>`).join("") : "<li class='muted'>No check results were returned.</li>"}</ul>
      </div>
      <div class="card">
        <h3 class="card-title">Recommendations</h3>
        <ul class="warn-list">${recs.length ? recs.slice(0, 8).map(r => `<li>${esc(r)}</li>`).join("") : "<li class='ok-li'>The checks raised no issues for this plan.</li>"}</ul>
      </div>
    </div>`;
}

function renderBuild(){
  const box = $("buildContent");
  if(!currentResult){
    box.innerHTML = `<div class="empty-state wide"><div>▤</div><h3>No plan yet</h3><p>Generate a plan to see areas, checks and recommendations here.</p><button class="btn-primary" onclick="showPage('planner')">Create a plan</button></div>`;
    return;
  }
  box.innerHTML = insightsMarkup();
}

function exportReport(){
  if(!currentResult){ toast("Generate a plan first."); return; }
  toast("Choose “Save as PDF” in the print window.");
  setTimeout(() => window.print(), 350);
}
function presentMode(){
  if(!currentResult){ toast("Generate a plan first."); return; }
  const el = $("buildContent");
  if(document.fullscreenElement){ document.exitFullscreen(); return; }
  const req = el.requestFullscreen || el.webkitRequestFullscreen;
  if(req) req.call(el); else toast("Full screen is not supported in this browser.");
}

function downloadPlan(){
  if(!currentResult) return;
  const svg = currentResult.data.floorplan_svg;
  if(!svg){ toast("There is no drawing to download yet."); return; }
  const plans = currentResult.data.layout?.floor_plans || [];
  const label = floorName(plans[activeFloor], activeFloor);
  const file = `buildplan-${String(label).toLowerCase().replace(/[^a-z0-9]+/g, "-")}.svg`;
  const url = URL.createObjectURL(new Blob([svg], {type: "image/svg+xml"}));
  const a = document.createElement("a"); a.href = url; a.download = file; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
  toast("Downloaded " + file);
}

/* ===================== Upload & vision analysis ===================== */

function setupUpload(){
  const area = $("uploadArea"), input = $("planUpload");
  area.addEventListener("click", () => input.click());
  area.addEventListener("keydown", e => { if(e.key === "Enter" || e.key === " "){ e.preventDefault(); input.click(); } });
  ["dragenter", "dragover"].forEach(e => area.addEventListener(e, ev => { ev.preventDefault(); area.classList.add("drag"); }));
  ["dragleave", "drop"].forEach(e => area.addEventListener(e, ev => { ev.preventDefault(); area.classList.remove("drag"); }));
  area.addEventListener("drop", ev => handleFile(ev.dataTransfer.files[0]));
  input.addEventListener("change", () => handleFile(input.files[0]));
}
function handleFile(file){
  if(!file) return;
  if(!["image/png", "image/jpeg"].includes(file.type)){ toast("Please select a PNG or JPG image."); return; }
  if(file.size > MAX_UPLOAD_BYTES){ toast("Image must be smaller than 10 MB."); return; }
  uploadedFile = file;
  if(previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = URL.createObjectURL(file);
  $("uploadPreview").innerHTML = `<img class="preview-img" src="${previewUrl}" alt="Uploaded floor plan"><p class="muted small center">${esc(file.name)}</p>`;
  $("analyzeBtn").classList.remove("hidden");
}

/* ----- normalised analysis, suggestion cards, apply improvement ----- */

let lastSuggestions = [];

const PLAN_DISCLAIMER = "Conceptual visualization — not a construction-ready architectural drawing.";
const UNSUPPORTED_MSG = "Suggestion generated successfully, but automatic geometric modification is not currently supported for this improvement.";

/* ---------- parsing helpers (never guess: unreadable stays null) ---------- */

function toFeet(v){
  if(v == null || typeof v === "boolean") return null;
  if(typeof v === "number") return v > 0 ? v : null;
  const s = String(v);
  let m = s.match(/(\d+(?:\.\d+)?)\s*(?:'|ft|feet)\s*-?\s*(?:(\d+(?:\.\d+)?)\s*(?:"|in|inch|inches)?)?/i);
  if(m){
    const t = parseFloat(m[1]) + (m[2] ? parseFloat(m[2]) / 12 : 0);
    return t > 0 ? Math.round(t * 100) / 100 : null;
  }
  m = s.match(/\d+(?:\.\d+)?/);
  if(m){ const n = parseFloat(m[0]); return n > 0 ? n : null; }
  return null;
}

function parsePair(text){
  if(typeof text !== "string") return [null, null];
  const m = text.match(/(\d+(?:\.\d+)?)\s*(?:'|ft|feet)?(?:\s*-?\s*\d+\s*")?\s*(?:x|×|\*|by)\s*(\d+(?:\.\d+)?)\s*(?:'|ft|feet)?/i);
  return m ? [toFeet(m[1]), toFeet(m[2])] : [null, null];
}

function classifyRoom(name){
  const n = String(name || "").toLowerCase();
  if(n.includes("bed")) return "bedroom";
  if(/bath|toilet|\bwc\b|washroom|lavatory/.test(n)) return "bathroom";
  if(/living|hall|lounge|drawing/.test(n)) return "living_room";
  if(n.includes("dining")) return "dining";
  if(n.includes("kitchen")) return "kitchen";
  if(/parking|garage|car porch|carport/.test(n)) return "parking";
  if(n.includes("store")) return "store";
  if(n.includes("utility") || n.includes("wash area")) return "utility";
  if(n.includes("balcony") || n.includes("terrace")) return "balcony";
  if(/garden|lawn|open space|courtyard/.test(n)) return "garden";
  if(n.includes("stair")) return "staircase";
  if(n.includes("pool")) return "pool";
  return "other";
}

function extractJson(text){
  if(typeof text !== "string") return text;
  const s = text.replace(/```(?:json)?/gi, "").trim();
  for(let i = 0; i < s.length; i++){
    if(s[i] !== "[" && s[i] !== "{") continue;
    let depth = 0, inStr = false, skip = false;
    for(let j = i; j < s.length; j++){
      const ch = s[j];
      if(inStr){
        if(skip) skip = false; else if(ch === "\\") skip = true; else if(ch === '"') inStr = false;
        continue;
      }
      if(ch === '"') inStr = true;
      else if(ch === "[" || ch === "{") depth++;
      else if(ch === "]" || ch === "}"){
        depth--;
        if(depth === 0){ try{ return JSON.parse(s.slice(i, j + 1)); }catch{ break; } }
      }
    }
  }
  return null;
}

/* ---------- analysis normalisation: counts come from the room list ---------- */

function normalizeAnalysis(raw){
  if(typeof raw === "string") raw = extractJson(raw) || {};
  if(!raw || typeof raw !== "object") raw = {};

  const seen = new Set();
  const rooms = (Array.isArray(raw.rooms) ? raw.rooms : []).map(r => typeof r === "string" ? {name: r} : r)
    .filter(r => r && typeof r === "object" && String(r.name || r.type || "").trim())
    .map(r => {
      const name = String(r.name || r.type).trim();
      let w = toFeet(r.width), l = toFeet(r.length ?? r.depth);
      if(!(w && l)){
        for(const k of ["dimensions", "size", "dimension"]){
          const [pw, pl] = parsePair(r[k]);
          if(pw && pl){ w = pw; l = pl; break; }
        }
      }
      const basis = (w && l) ? (/visible|printed/i.test(String(r.dimension_basis || r.basis || "")) ? "visible" : "estimated") : "unknown";
      return {name, type: classifyRoom(name), width: w, length: l, floor: r.floor ? String(r.floor) : null, basis};
    })
    .filter(r => { const k = r.name.toLowerCase() + "|" + r.floor; if(seen.has(k)) return false; seen.add(k); return true; });

  const p = (raw.plot && typeof raw.plot === "object") ? raw.plot : {};
  let width = toFeet(p.width ?? raw.plot_width);
  let length = toFeet(p.length ?? p.depth ?? raw.plot_length);
  if(!(width && length)){
    for(const c of [raw.plot, raw.plot_size, raw.plot_dimensions, raw.dimensions, p.size, p.dimensions]){
      const [w, l] = parsePair(c);
      if(w && l){ width = width || w; length = length || l; break; }
    }
  }

  const count = (type, fallback) => {
    if(rooms.length) return rooms.filter(r => r.type === type).length;
    const n = parseInt(fallback, 10);
    return Number.isFinite(n) && n >= 0 ? n : null;
  };
  const has = (type, fallback) => rooms.some(r => r.type === type) || (fallback === true || fallback === "true");

  const limitations = (Array.isArray(raw.limitations) ? raw.limitations : []).map(x => String(x).trim()).filter(Boolean);
  if(rooms.length && !rooms.some(r => r.width && r.length)) limitations.push("Individual room dimensions could not be reliably detected.");

  const floors = parseInt(raw.floors, 10);
  const strList = v => (Array.isArray(v) ? v : []).map(x => String(x).trim()).filter(Boolean);
  const plotBasis = !(width && length) ? "unknown" : (/visible|printed/i.test(String(p.basis || "")) ? "visible" : "estimated");
  const conf = ["high", "medium", "low"].includes(String(raw.confidence).toLowerCase()) ? String(raw.confidence).toLowerCase() : "low";
  return {
    plot: {width, length, unit: "ft", basis: plotBasis},
    stairs: rooms.some(r => r.type === "staircase") || raw.stairs === true,
    circulation: strList(raw.circulation_issues),
    confidence: conf,
    floors: Number.isFinite(floors) ? floors : null,
    bedrooms: count("bedroom", raw.bedrooms),
    bathrooms: count("bathroom", raw.bathrooms),
    kitchen: has("kitchen", raw.kitchen),
    living_room: has("living_room", raw.living_room),
    dining: has("dining", raw.dining),
    parking: has("parking", raw.parking),
    rooms,
    observations: (Array.isArray(raw.observations) ? raw.observations : []).map(x => String(x).trim()).filter(Boolean),
    limitations: [...new Set(limitations)]
  };
}

/* ---------- suggestions: always cards, never raw JSON ---------- */

const CATEGORY_MAP = [
  [/light|ventilat|window/, "Natural Light & Ventilation"], [/kitchen|dining/, "Kitchen/Living/Dining Usability"],
  [/space/, "Space Planning"], [/access/, "Accessibility"], [/storage/, "Storage"], [/parking/, "Parking"],
  [/circulation/, "Circulation"], [/outdoor|garden|balcony/, "Outdoor Space"], [/floor/, "Multi-Floor Planning"],
  [/relationship/, "Room Relationships"]
];
const prettyCategory = c => {
  const low = String(c || "").toLowerCase().replace(/_/g, " ");
  const hit = CATEGORY_MAP.find(([re]) => re.test(low));
  return hit ? hit[1] : (low ? low.replace(/\b\w/g, m => m.toUpperCase()) : "General");
};

const INSTRUCTION_RULES = [
  [/light|window|ventilat/, "window_optimization", "living_room", "increase_window_opening"],
  [/kitchen|dining/, "adjacency", "kitchen", "connect_kitchen_dining"],
  [/storage/, "add_room", "store", "add_compact_store"],
  [/bedroom|accessib/, "adjacency", "bedroom", "reduce_circulation"],
  [/parking/, "parking", "parking", "optimize_parking"]
];
function suggestionToInstruction(s){
  const text = `${s.category} ${s.title} ${s.description}`.toLowerCase();
  const hit = INSTRUCTION_RULES.find(([re]) => re.test(text));
  return hit
    ? {type: hit[1], target: hit[2], action: hit[3], suggestion_id: s.id, supported: true}
    : {type: "advisory", target: null, action: null, suggestion_id: s.id, supported: false};
}

function parseSuggestions(raw){
  let data = typeof raw === "string" ? extractJson(raw) : raw;
  if(data == null) return [];
  if(!Array.isArray(data) && typeof data === "object"){
    if(Array.isArray(data.suggestions)) data = data.suggestions;
    else if(Array.isArray(data.improvements)) data = data.improvements;
    else if(data.title || data.description) data = [data];
    else {   // {"space_planning": ["...", "..."], ...}
      data = Object.entries(data).flatMap(([k, v]) =>
        (Array.isArray(v) ? v : [v]).map(x => typeof x === "string" ? {category: k, description: x} : {category: k, ...x}));
    }
  }
  if(!Array.isArray(data)) return [];

  const out = [];
  data.forEach((item, i) => {
    if(typeof item === "string"){ item = extractJson(item) || {description: item}; }
    if(!item || typeof item !== "object") return;
    const title = String(item.title || "").trim(), description = String(item.description || "").trim();
    if(!title && !description) return;
    const s = {
      id: "s" + (out.length + 1),
      category: prettyCategory(item.category),
      title: title || "Improvement",
      description,
      impact: String(item.impact || "").trim()
    };
    s.instruction = suggestionToInstruction(s);
    out.push(s);
  });
  return out;
}

/* ---------- upload -> analysis ---------- */

async function analyzeUploadedFloorPlan(){
  if(!uploadedFile) return;
  const btn = $("analyzeBtn");
  btn.disabled = true; btn.textContent = "Analyzing…";
  $("analysisResult").innerHTML = `<div class="card"><div class="loading-block"><div class="spinner"></div><h3>Reading your floor plan</h3><p class="muted">Finding rooms, dimensions and ideas for improvement. This can take a minute.</p></div></div>`;
  try{
    const fd = new FormData(); fd.append("file", uploadedFile);
    const res = await fetch(`${API_URL}/analyze-floorplan`, {method: "POST", body: fd});
    if(!res.ok) throw new Error(await readApiError(res));
    const data = await res.json();
    const src = data.analysis || data;
    lastAnalysis = normalizeAnalysis(src);
    lastSuggestions = parseSuggestions(data.suggestions ?? data.improvements ?? src.improvements);
    renderAnalysis(lastAnalysis, lastSuggestions);
    toast("Floor plan analyzed.");
  }catch(err){
    const msg = err instanceof TypeError ? "Cannot reach the backend. Start it with: uvicorn backend:app --reload --port 8000" : err.message;
    $("analysisResult").innerHTML = `<div class="card"><div class="error-card flat"><h3>We could not analyze the plan</h3><p style="white-space:pre-line">${esc(msg)}</p></div></div>`;
  }finally{
    btn.disabled = false; btn.textContent = "Analyze this plan";
  }
}

/* ---------- rendering ---------- */

const fmtFt = n => n == null ? null : (Number.isInteger(n) ? String(n) : String(+n.toFixed(1)));

function renderAnalysis(a, suggestions){
  suggestions = suggestions || [];
  const found = [], missing = [];
  const countLine = (n, one, many, label) => {
    if(n == null) missing.push(`${label}: not detected`);
    else if(n === 0) missing.push(`No ${label.toLowerCase()} found in the plan`);
    else found.push(`${n} ${n === 1 ? one : many}`);
  };
  countLine(a.bedrooms, "Bedroom", "Bedrooms", "Bedrooms");
  countLine(a.bathrooms, "Bathroom", "Bathrooms", "Bathrooms");
  if(a.kitchen) found.push("Kitchen detected");
  if(a.living_room) found.push("Living room detected");
  if(a.dining) found.push("Dining area detected");
  if(a.parking) found.push("Parking detected");
  if(a.stairs) found.push("Stairs detected");
  if(a.floors > 1) found.push(`${a.floors} floors`);

  const w = fmtFt(a.plot.width), l = fmtFt(a.plot.length);
  if(w && l) found.push(a.plot.basis === "visible" ? `Plot: ${w} × ${l} ft (printed on the drawing)` : `Plot: about ${w} × ${l} ft (estimate, not a measurement)`);
  else missing.push("Plot dimensions: unknown (not printed and not reliably inferable)");

  const roomLine = r => {
    const rw = fmtFt(r.width), rl = fmtFt(r.length);
    let txt;
    if(!(rw && rl)) txt = "size unknown";
    else if(r.basis === "visible") txt = `${rw} × ${rl} ft <span class="basis basis-visible">printed</span>`;
    else txt = `about ${rw} × ${rl} ft <span class="basis basis-estimated">estimate</span>`;
    return `<li>${esc(r.name)}: ${txt}</li>`;
  };
  let roomsHtml = "";
  if(a.rooms.length){
    if(a.rooms.some(r => r.floor)){
      const groups = {};
      a.rooms.forEach(r => (groups[r.floor || "Unspecified floor"] ||= []).push(r));
      roomsHtml = Object.entries(groups).map(([f, rs]) =>
        `<h4 class="sub-title">${esc(f)}</h4><ul class="plain-list tight">${rs.map(roomLine).join("")}</ul>`).join("");
    }else{
      roomsHtml = `<h4 class="sub-title">Rooms</h4><ul class="plain-list tight">${a.rooms.map(roomLine).join("")}</ul>`;
    }
  }

  const limits = [...a.limitations];
  const cards = suggestions.length ? suggestions.map((s, i) => `
      <div class="sug-card" data-idx="${i}">
        <div class="sug-cat">${esc(s.category.toUpperCase())}</div>
        <div class="sug-title">${esc(s.title)}</div>
        ${s.description ? `<p class="sug-desc">${esc(s.description)}</p>` : ""}
        ${s.impact ? `<p class="sug-impact"><strong>Impact:</strong><br>${esc(s.impact)}</p>` : ""}
        <button type="button" class="btn-primary sug-btn" onclick="applyImprovement(${i}, this)">Apply Improvement</button>
        <div class="sug-msg"></div>
      </div>`).join("")
    : "<p class='muted'>Suggestions are unavailable right now because the language model did not respond.</p>";

  $("analysisResult").innerHTML = `
    <div class="analysis-grid">
      <div class="card">
        <h3 class="card-title">AI analysis <span class="count">Confidence: ${esc((a.confidence || "low").replace(/^./, c => c.toUpperCase()))}</span></h3>
        <p class="muted small">Read by an AI model from the image. "Printed" values were read from the drawing; "estimate" values are approximate and unverified; "unknown" means nothing reliable could be read.</p>
        <h4 class="sub-title">Plan summary</h4>
        ${found.length ? `<ul class="tick-list">${found.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
        ${missing.length ? `<ul class="warn-list">${missing.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
        ${roomsHtml}
        ${a.circulation && a.circulation.length ? `<h4 class="sub-title">Possible circulation issues</h4><ul class="warn-list">${a.circulation.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
        ${a.observations.length ? `<h4 class="sub-title">Observations</h4><ul class="plain-list tight">${a.observations.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
        ${limits.length ? `<h4 class="sub-title">Limitations</h4><ul class="warn-list">${limits.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
      </div>
      <div class="card">
        <h3 class="card-title">Improvement suggestions</h3>
        ${cards}
      </div>
    </div>
    <div id="compareView"></div>
    <p class="muted small disclaimer-note">${esc(PLAN_DISCLAIMER)}</p>`;
}

/* ---------- apply improvement ---------- */

async function applyImprovement(idx, btn){
  const s = lastSuggestions[idx]; if(!s) return;
  const msg = document.querySelector(`.sug-card[data-idx="${idx}"] .sug-msg`);
  const setMsg = (text, cls) => { msg.textContent = text; msg.className = "sug-msg " + cls; };

  if(!s.instruction.supported){ setMsg(UNSUPPORTED_MSG, "warn"); return; }

  btn.disabled = true; btn.textContent = "Applying…"; setMsg("", "");
  try{
    const res = await fetch(`${API_URL}/apply-improvement`, {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({analysis: lastAnalysis, instruction: s.instruction})
    });
    if([404, 405, 501].includes(res.status)){ setMsg(UNSUPPORTED_MSG, "warn"); return; }
    const data = await res.json().catch(() => ({}));
    if(!res.ok || !data.applied){
      setMsg(data.message || "Improvement could not be applied because it violates layout constraints.", "warn");
      return;
    }
    setMsg("Improvement applied.", "ok");
    showComparison(data.svg);
  }catch{
    setMsg("Improvement could not be applied.", "warn");
  }finally{
    btn.disabled = false; btn.textContent = "Apply Improvement";
  }
}

function showComparison(svg){
  const box = $("compareView"); if(!box || !svg) return;
  box.innerHTML = `
    <div class="compare">
      <div class="card"><h3 class="card-title">Original plan</h3>${previewUrl ? `<img class="preview-img" src="${previewUrl}" alt="Original floor plan">` : ""}</div>
      <div class="card"><h3 class="card-title">Improved plan</h3><div class="svg-stage">${uniqueSvg(svg)}</div></div>
    </div>`;
  box.scrollIntoView({behavior: "smooth", block: "start"});
}

/* ===================== Backend status ===================== */

async function checkBackend(){
  const dot = document.querySelector(".status-dot"), label = document.querySelector(".sidebar-footer small");
  if(!dot || !label) return;
  try{
    await fetch(`${API_URL}/docs`, {mode: "no-cors"});
    dot.style.background = "#22c55e"; label.textContent = "Backend online";
  }catch{
    dot.style.background = "#ef4444"; label.textContent = "Backend offline - run uvicorn";
  }
}

/* ===================== Start-up ===================== */

(function addAnalysisStyles(){
  const st = document.createElement("style");
  st.textContent = ".basis{display:inline-block;margin-left:6px;padding:1px 7px;border-radius:999px;font-size:11px;font-weight:600;vertical-align:1px}" +
    ".basis-visible{background:#e4f0ea;color:#2f6f5e}.basis-estimated{background:#fdf0d5;color:#8a5a00}";
  document.head.appendChild(st);
})();

setupUpload();
updatePlotPreview();
checkBackend();
setInterval(checkBackend, 15000);
