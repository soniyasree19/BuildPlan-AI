/* BuildPlan AI - AI Assistant panel.
   Load AFTER script.js, House3d.js, Interiors.js and wizard.js (see index.html patch).
   It learns the current plan by watching your existing calls to /generate-plan,
   /apply-improvement and /analyze-floorplan, so script.js needs no changes to start working. */
(() => {
  const BASE = window.BUILDPLAN_API || "http://127.0.0.1:8000";
  const API = BASE + "/assistant";
  const rawFetch = window.fetch.bind(window);
  const CHIPS = ["Generate a house plan", "Explain my current floor plan", "Improve space utilization",
                 "Suggest better ventilation", "Add a store room", "Explore a modern house style"];
  const state = { history: [], applied: [], busy: false, lastPayload: null, genResolve: null, genTimer: null, replay: null, replayResolve: null, replayTimer: null,
                  ctx: { plan: null, layout: null, warnings: [], validation: null, layout_validation: null, analysis: null },
                  session: (crypto.randomUUID && crypto.randomUUID()) || String(Date.now()) };

  /* ---------- learn the current plan from existing API calls ---------- */
  window.fetch = async (...args) => {
    const u = String((args[0] && args[0].url) || args[0]).split("?")[0];
    if (state.replay && /\/generate-plan$/.test(u)) {          // feed the app's own pipeline the updated plan
      const payload = state.replay; state.replay = null; clearTimeout(state.replayTimer);
      capture(u, payload, true);
      if (state.replayResolve) state.replayResolve(true);
      return new Response(JSON.stringify(payload), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    const res = await rawFetch(...args);
    try {
      const url = String((args[0] && args[0].url) || args[0]);
      if (/\/(generate-plan|apply-improvement|analyze-floorplan)$/.test(url.split("?")[0])) {
        const done = (ok) => { if (state.genResolve && /generate-plan/.test(url)) { state.genResolve(ok); state.genResolve = null; clearTimeout(state.genTimer); } };
        res.clone().json().then(d => { capture(url, d); done(!!(res.ok && d && d.layout)); }).catch(() => done(false));
      }
    } catch (_) {}
    return res;
  };
  function capture(url, d, keepApplied) {
    if (/generate-plan/.test(url) && d && d.layout) {
      state.lastPayload = d;
      state.ctx = { ...state.ctx, plan: d.plan, layout: d.layout, warnings: d.warnings || [],
                    validation: d.validation || null, layout_validation: d.layout_validation || null };
      if (!keepApplied) state.applied = [];
    } else if (/apply-improvement/.test(url) && d && d.applied && d.layout) {
      state.ctx.layout = d.layout;
      if (d.improvement) state.applied.push(d.improvement.title || d.improvement.action || "improvement");
    } else if (/analyze-floorplan/.test(url) && d && d.analysis) {
      state.ctx.analysis = d.analysis;
    }
  }

  /* ---------- hooks you can override from script.js ---------- */
  const hooks = window.BuildPlanAssistant = Object.assign({
    // call this if your app restores a saved plan without calling /generate-plan
    setContext: (c) => { state.ctx = { ...state.ctx, ...c }; },
    // Fills your wizard with the new requirements and runs YOUR Generate Plan flow (real planner + layout engine).
    regenerate: (spec) => new Promise((resolve) => {
      if (typeof window.startGeneration !== "function") return resolve(false);
      const byId = (id) => document.getElementById(id);
      const setInput = (id, v) => { const e = byId(id); if (e) { e.value = v; e.dispatchEvent(new Event("input", { bubbles: true })); e.dispatchEvent(new Event("change", { bubbles: true })); } };
      const setNum = (id, v) => { if (typeof window.setValue === "function") window.setValue(id, v); else { setInput(id, v); const o = byId(id + "Out"); if (o) o.textContent = v; } };
      if (spec.plot_width != null) setInput("plotWidth", spec.plot_width);
      if (spec.plot_length != null) setInput("plotLength", spec.plot_length);
      ["bedrooms", "bathrooms", "floors"].forEach(k => { if (spec[k] != null) setNum(k, spec[k]); });
      if (spec.parking != null) { const c = byId("parkingCheck"); if (c) c.checked = spec.parking;
        if (typeof window.syncParking === "function") window.syncParking(); else setInput("parking", String(spec.parking)); }
      if (spec.style) { if (typeof window.pickStyle === "function") window.pickStyle(spec.style); else setInput("style", spec.style); }
      if (spec.requirements) { const r = byId("requirements"); if (r) r.value = ((r.value || "") + " " + spec.requirements).trim(); }
      state.genResolve = resolve;
      clearTimeout(state.genTimer);
      state.genTimer = setTimeout(() => { if (state.genResolve) { state.genResolve(false); state.genResolve = null; } }, 300000);
      try { if (typeof window.showPage === "function") window.showPage("planner"); window.startGeneration(); }
      catch (e) { state.genResolve = null; resolve(false); }
    }),
    // Re-runs YOUR existing generate flow (startGeneration) but feeds it the updated layout instead of
    // calling the model again, so 2D plan, 3D view, Room Details and Build Insights all rebuild together.
    refreshApp: (p) => new Promise((resolve) => {
      const base = state.lastPayload;
      if (!base || typeof window.startGeneration !== "function") return resolve(false);
      state.replay = { ...base, layout: p.layout, floorplan_svgs: p.floorplan_svgs, floorplan_svg: p.floorplan_svg,
                       layout_validation: p.layout_validation || base.layout_validation,
                       warnings: (p.layout && p.layout.warnings) || base.warnings };
      state.replayResolve = resolve;
      state.replayTimer = setTimeout(() => { state.replay = null; resolve(false); }, 6000);
      try { if (typeof window.showPage === "function") window.showPage("planner"); window.startGeneration(); }
      catch (e) { state.replay = null; clearTimeout(state.replayTimer); resolve(false); }
    }),
    // fallback if refreshApp cannot run; payload = {layout, floorplan_svgs, diff, ...}
    onPlanUpdated: (p) => {
      state.ctx.layout = p.layout;
      const stage = document.getElementById("editorSvg");           // 2D Plan Editor
      if (stage && p.floorplan_svgs && p.floorplan_svgs.length) {
        stage.classList.remove("empty-stage");
        stage.innerHTML = p.floorplan_svgs.map(f => (p.floorplan_svgs.length > 1 ? `<h4 class="bpa-floor">${f.name}</h4>` : "") + f.svg).join("");
      }
      document.dispatchEvent(new CustomEvent("buildplan:layout-updated", { detail: p }));
    },
  }, window.BuildPlanAssistant || {});

  /* ---------- DOM ---------- */
  const el = (t, c, txt) => { const e = document.createElement(t); if (c) e.className = c; if (txt) e.textContent = txt; return e; };
  const root = el("aside", "bpa-panel"); root.setAttribute("aria-label", "AI Assistant");
  root.innerHTML = `
    <header class="bpa-head">
      <div><h3>AI Assistant</h3><span class="bpa-status"><i class="bpa-dot"></i><span class="bpa-status-text">Checking…</span></span></div>
      <div class="bpa-actions"><button class="bpa-clear" title="Clear chat">Clear</button><button class="bpa-close" title="Collapse" aria-label="Collapse">×</button></div>
    </header>
    <div class="bpa-chips"></div>
    <div class="bpa-msgs" role="log" aria-live="polite"></div>
    <div class="bpa-input"><textarea rows="1" maxlength="2000" placeholder="Ask about your house plan…" aria-label="Message"></textarea><button class="bpa-send">Send</button></div>
    <p class="bpa-note">Conceptual guidance only — not a substitute for an architect or structural engineer.</p>`;
  const fab = el("button", "bpa-fab", "AI Assistant");
  document.body.append(root, fab);
  const $ = s => root.querySelector(s);
  const msgs = $(".bpa-msgs"), input = $("textarea"), sendBtn = $(".bpa-send");

  CHIPS.forEach(c => { const b = el("button", "bpa-chip", c); b.onclick = () => send(c); $(".bpa-chips").append(b); });
  const toggle = open => {
    root.classList.toggle("open", open); fab.style.display = open ? "none" : "block";
    document.body.classList.toggle("bpa-docked", open && window.innerWidth > 1280);
    setTimeout(() => window.dispatchEvent(new Event("resize")), 300);    // keeps the 3D canvas sized correctly
  };
  fab.onclick = () => toggle(true); $(".bpa-close").onclick = () => toggle(false);
  toggle(window.innerWidth > 1280);

  /* ---------- rendering (textContent only: model output is untrusted) ---------- */
  function inline(s, parent) {
    s.split(/(\*\*[^*]+\*\*)/g).forEach(part => {
      if (/^\*\*[^*]+\*\*$/.test(part)) { const b = document.createElement("strong"); b.textContent = part.slice(2, -2); parent.append(b); }
      else if (part) parent.append(document.createTextNode(part));
    });
  }
  function md(text, box) {                                       // tiny safe renderer: headings, bullets, **bold**
    text.split("\n").forEach(line => {
      const row = document.createElement("div"); let m, content = line;
      if (!line.trim()) { row.className = "bpa-gap"; }
      else if ((m = line.match(/^\s{0,3}#{1,4}\s+(.*)$/))) { content = m[1]; row.className = "bpa-h"; }
      else if ((m = line.match(/^\s*[-*]\s+(.*)$/))) { content = "\u2022 " + m[1]; row.className = "bpa-li"; }
      inline(content, row); box.append(row);
    });
  }
  function bubble(role, text, extra) {
    const b = el("div", `bpa-msg ${role}`);
    if (role === "assistant") md(text, b); else b.textContent = text;
    if (extra) b.append(extra);
    msgs.append(b); msgs.scrollTop = msgs.scrollHeight; return b;
  }
  const welcome = () => bubble("assistant", "Hi! I can explain your plan, suggest improvements, and propose changes that only apply after you approve them.");
  $(".bpa-clear").onclick = () => { state.history = []; msgs.innerHTML = ""; welcome(); };

  function wizardButton() {
    const b = el("button", "bpa-wizard", "Open Generate Plan");
    b.onclick = () => (typeof window.showPage === "function" ? window.showPage("planner") : null);
    return b;
  }

  function regenCard(spec) {
    const card = el("div", "bpa-proposal");
    card.append(el("strong", "", "Regenerate plan"));
    const L = { plot_width: "Plot width (ft)", plot_length: "Plot length (ft)", bedrooms: "Bedrooms", bathrooms: "Bathrooms",
                floors: "Floors", parking: "Parking", style: "Style", requirements: "Extra requirements" };
    const ul = el("ul");
    Object.keys(L).forEach(k => { if (spec[k] !== null && spec[k] !== undefined)
      ul.append(el("li", "", `${L[k]}: ${typeof spec[k] === "boolean" ? (spec[k] ? "Yes" : "No") : spec[k]}`)); });
    card.append(ul);
    const row = el("div", "bpa-row");
    const go = el("button", "bpa-apply", "Generate Plan"), cancel = el("button", "bpa-cancel", "Cancel");
    cancel.onclick = () => { row.remove(); bubble("assistant", "Cancelled — your plan is unchanged."); };
    go.onclick = async () => {
      go.disabled = cancel.disabled = true;
      const note = bubble("assistant", "Generating a new plan with your planner. This can take a minute…"); note.classList.add("loading");
      const ok = await hooks.regenerate(spec);
      note.classList.remove("loading"); row.remove();
      note.textContent = ok ? "Done. Your 2D plan, 3D view and Build Insights now show the new plan."
                            : "The generator did not finish. Check the Generate Plan page for its message.";
    };
    row.append(go, cancel); card.append(row); return card;
  }

  function proposalCard(p) {
    const card = el("div", "bpa-proposal");
    card.append(el("strong", "", p.summary || "Proposed changes"));
    const ul = el("ul");
    p.changes.forEach(c => ul.append(el("li", "", c.action === "move_room" ? (c.direction ? `Move ${c.room} to the ${c.direction}` : `Move ${c.room} next to ${c.near}`) :
      c.action === "swap_rooms" ? `Swap ${c.room} with ${c.near}` : c.action === "replace_room" ? `Replace ${c.room} with ${c.to}` :
      c.action === "remove_room" ? `Remove ${c.room}` :
      `${c.action === "add_room" ? "Add" : "Resize"} ${c.room}` + (c.width && c.length ? ` to ${c.width} x ${c.length} ft` : "") +
      (c.action === "add_room" ? (c.near ? ` next to ${c.near}` : c.direction ? ` at the ${c.direction}` : "") : ""))));
    card.append(ul);
    (p.issues || []).forEach(i => card.append(el("div", "bpa-issue", "⚠ " + i)));
    const row = el("div", "bpa-row");
    const apply = el("button", "bpa-apply", "Apply Changes"), cancel = el("button", "bpa-cancel", "Cancel");
    apply.disabled = p.feasible === false;
    cancel.onclick = () => { row.remove(); bubble("assistant", "Cancelled — your plan is unchanged."); };
    apply.onclick = async () => {
      apply.disabled = cancel.disabled = true;
      if (!state.ctx.layout) { bubble("assistant", "I can't find the current plan to modify."); return; }
      const load = bubble("assistant", "Checking space and validating…"); load.classList.add("loading");
      try {
        const r = await rawFetch(`${API}/apply`, { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ plan: state.ctx.plan, layout: state.ctx.layout, session_id: state.session,
                                 proposal: { summary: p.summary, changes: p.changes } }) });
        const d = await r.json(); load.remove(); row.remove();
        if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "Request failed");
        if (d.ok) {
          state.ctx.layout = d.layout;
          state.applied.push(p.summary || d.diff.join("; "));
          bubble("assistant", "✅ " + d.message + "\n\nBefore → after:\n" + d.diff.join("\n"));
          const note = bubble("assistant", "Updating your 2D plan, 3D view and Build Insights…"); note.classList.add("loading");
          hooks.refreshApp(d).then(ok => {
            note.classList.remove("loading");
            note.textContent = ok ? "Your 2D plan, 3D view and Build Insights were rebuilt from the updated layout."
                                  : "I could not refresh the main views automatically, so only the Plan Editor was updated.";
            if (!ok) hooks.onPlanUpdated(d);
          });
          if (d.validator && d.validator.ran === false) bubble("assistant", "Note: " + d.validator.note + " Geometry checks (inside plot, no overlaps) did run.");
        } else {
          bubble("assistant", "❌ " + d.message + "\n" + (d.errors || []).map(e => "• " + e).join("\n"));
        }
      } catch (e) { load.remove(); bubble("assistant", "⚠ Could not apply the change: " + e.message).classList.add("error"); }
    };
    row.append(apply, cancel); card.append(row); return card;
  }

  /* ---------- sending ---------- */
  async function send(text) {
    text = (text || input.value).trim();
    if (!text) { input.focus(); return; }
    if (state.busy) return;
    state.busy = true; sendBtn.disabled = true; input.value = ""; autosize();
    bubble("user", text);
    const wait = bubble("assistant", "Thinking…"); wait.classList.add("loading");
    try {
      const c = state.ctx;
      const r = await rawFetch(`${API}/chat`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, history: state.history.slice(-10), plan: c.plan, layout: c.layout,
                               warnings: c.warnings, validation: c.validation, layout_validation: c.layout_validation,
                               analysis: c.analysis, applied_changes: state.applied, session_id: state.session }) });
      const d = await r.json(); wait.remove();
      if (r.status === 404) throw new Error("The assistant API was not found on the backend. Check that backend.py includes the assistant router, then restart uvicorn.");
      if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "The assistant could not process that request.");
      state.history.push({ role: "user", content: text }, { role: "assistant", content: d.reply });
      state.history = state.history.slice(-20);
      const extra = d.proposal ? proposalCard(d.proposal) : d.regenerate ? regenCard(d.regenerate) : d.suggest_wizard ? wizardButton() : null;
      bubble("assistant", d.reply, extra);
    } catch (e) {
      wait.remove();
      bubble("assistant", e instanceof TypeError ? "⚠ Can't reach the BuildPlan backend. Is uvicorn running on port 8000?" : "⚠ " + e.message).classList.add("error");
    } finally { state.busy = false; sendBtn.disabled = false; input.focus(); checkHealth(); }
  }
  sendBtn.onclick = () => send();
  input.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });
  const autosize = () => { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 120) + "px"; };
  input.addEventListener("input", autosize);

  /* ---------- status ---------- */
  async function checkHealth() {
    const dot = $(".bpa-dot"), txt = $(".bpa-status-text");
    try {
      const hr = await rawFetch(`${API}/health`);
      if (hr.status === 404) { dot.dataset.s = "offline"; txt.textContent = "Assistant API not found - restart backend"; return; }
      const d = await hr.json();
      dot.dataset.s = d.status;
      txt.textContent = d.status === "online" ? `Online · ${d.model}` : d.status === "model_missing" ? d.detail : "Ollama offline";
    } catch { dot.dataset.s = "offline"; txt.textContent = "Backend offline"; }
  }
  welcome(); checkHealth(); setInterval(checkHealth, 30000);
})();