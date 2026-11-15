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
  const state = { history: [], applied: [], busy: false,
                  ctx: { plan: null, layout: null, warnings: [], validation: null, layout_validation: null, analysis: null },
                  session: (crypto.randomUUID && crypto.randomUUID()) || String(Date.now()) };

  /* ---------- learn the current plan from existing API calls ---------- */
  window.fetch = async (...args) => {
    const res = await rawFetch(...args);
    try {
      const url = String((args[0] && args[0].url) || args[0]);
      if (/\/(generate-plan|apply-improvement|analyze-floorplan)$/.test(url.split("?")[0])) {
        res.clone().json().then(d => capture(url, d)).catch(() => {});
      }
    } catch (_) {}
    return res;
  };
  function capture(url, d) {
    if (/generate-plan/.test(url) && d && d.layout) {
      state.ctx = { ...state.ctx, plan: d.plan, layout: d.layout, warnings: d.warnings || [],
                    validation: d.validation || null, layout_validation: d.layout_validation || null };
      state.applied = [];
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
    // runs after a change has been validated; payload = {layout, floorplan_svgs, diff, ...}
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
  function bubble(role, text, extra) {
    const b = el("div", `bpa-msg ${role}`); b.textContent = text; if (extra) b.append(extra);
    msgs.append(b); msgs.scrollTop = msgs.scrollHeight; return b;
  }
  const welcome = () => bubble("assistant", "Hi! I can explain your plan, suggest improvements, and propose changes that only apply after you approve them.");
  $(".bpa-clear").onclick = () => { state.history = []; msgs.innerHTML = ""; welcome(); };

  function wizardButton() {
    const b = el("button", "bpa-wizard", "Open Generate Plan");
    b.onclick = () => (typeof window.showPage === "function" ? window.showPage("planner") : null);
    return b;
  }

  function proposalCard(p) {
    const card = el("div", "bpa-proposal");
    card.append(el("strong", "", p.summary || "Proposed changes"));
    const ul = el("ul");
    p.changes.forEach(c => ul.append(el("li", "", c.action === "remove_room" ? `Remove ${c.room}` :
      `${c.action === "add_room" ? "Add" : "Resize"} ${c.room}` + (c.width && c.length ? ` to ${c.width} x ${c.length} ft` : ""))));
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
          hooks.onPlanUpdated(d);
          state.applied.push(p.summary || d.diff.join("; "));
          bubble("assistant", "✅ " + d.message + "\n\nBefore → after:\n" + d.diff.join("\n"));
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
      const extra = d.proposal ? proposalCard(d.proposal) : d.suggest_wizard ? wizardButton() : null;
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