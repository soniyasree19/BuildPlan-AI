/* BuildPlan AI - professional UI layer.
   Loaded AFTER script.js. Adds: 3-step wizard, AI progress screen, home feature strip,
   data-driven Build Insights and a printable project report.
   Every existing id and function keeps working. */
(function () {
  "use strict";
  const $ = id => document.getElementById(id);

  /* House style photo cards: the hidden #style select keeps the value the backend reads */
  window.pickStyle = function (key) {
    const s = $("style"); if (s) s.value = key;
    document.querySelectorAll("#styleGrid .style-card").forEach(c => c.classList.toggle("active", c.dataset.style === key));
  };

  /* ===================== 1. Step wizard ===================== */
  function initWizard() {
    const grid = document.querySelector("#planner .form-grid");
    if (!grid || grid.dataset.wizard) return;
    grid.dataset.wizard = "1";

    const lab = id => { const el = $(id); return el ? el.closest("label") : null; };
    const defs = [
      { name: "Plot & Site", nodes: [lab("plotWidth"), lab("plotLength")] },
      { name: "Requirements", nodes: [lab("bedrooms"), lab("bathrooms"), lab("floors"), lab("parking"), grid.querySelector(".extra-rooms")] },
      { name: "Style & Preferences", nodes: [lab("style"), lab("budget"), lab("requirements")] }
    ];
    const panels = defs.map((d, i) => {
      const p = document.createElement("div");
      p.className = "wiz-step form-grid";
      d.nodes.forEach(n => n && p.appendChild(n));      // moving keeps ids and values
      return p;
    });

    const prev = document.createElement("div"); prev.className = "plot-preview"; panels[0].appendChild(prev);
    const hint = document.createElement("div"); hint.className = "wiz-hint"; panels[1].appendChild(hint);
    const stepper = document.createElement("div"); stepper.className = "wiz-stepper";
    stepper.innerHTML = defs.map((d, i) => `<button type="button" class="wiz-dot" data-go="${i}"><b>${i + 1}</b><span>${d.name}</span></button>`).join("<i></i>");
    const err = document.createElement("div"); err.className = "wiz-error";
    const nav = document.createElement("div"); nav.className = "wiz-nav";
    nav.innerHTML = `<button type="button" class="secondary-btn" id="wizBack">← Back</button><button type="button" class="primary-btn" id="wizNext">Continue →</button>`;

    grid.className = "wizard"; grid.innerHTML = "";
    grid.append(stepper, ...panels, err, nav);

    const gen = $("generateBtn"), note = document.querySelector("#planner .form-note");
    let step = 0;

    function drawPlot() {
      const w = +$("plotWidth").value, l = +$("plotLength").value;
      if (!(w > 0 && l > 0)) { prev.innerHTML = ""; return; }
      const s = Math.min(190 / w, 200 / l), pw = w * s, pl = l * s, x = (260 - pw) / 2, y = 34;
      prev.innerHTML = `<svg viewBox="0 0 260 270" role="img" aria-label="Plot preview">
        <text x="130" y="20" text-anchor="middle" class="pp-dim">${w} ft</text>
        <rect x="${x}" y="${y}" width="${pw}" height="${pl}" fill="#f8fafc" stroke="#334155" stroke-width="2" stroke-dasharray="7 4" rx="3"/>
        <text x="130" y="${y + pl / 2 - 4}" text-anchor="middle" class="pp-title">PLOT</text>
        <text x="130" y="${y + pl / 2 + 14}" text-anchor="middle" class="pp-dim">${w} × ${l} ft</text>
        <text x="130" y="${y + pl / 2 + 30}" text-anchor="middle" class="pp-sub">${Math.round(w * l).toLocaleString()} sq ft</text>
        <text x="${x + pw + 14}" y="${y + pl / 2}" text-anchor="middle" class="pp-dim" transform="rotate(90 ${x + pw + 14} ${y + pl / 2})">${l} ft</text>
        <g transform="translate(236 24)"><path d="M0 -12 L6 6 L0 2 L-6 6 Z" fill="#2563eb"/><text y="20" text-anchor="middle" class="pp-sub">N</text></g>
      </svg>`;
    }
    function updateHint() {
      const b = +$("bedrooms").value, f = +$("floors").value;
      const ex = document.querySelectorAll('input[name="extraRoom"]:checked').length;
      hint.textContent = (b + ex >= 5 && f === 1)
        ? "💡 Many rooms on a single floor makes the plan tight. Consider 2 floors."
        : (f > 1 && b < 3 ? "💡 With fewer than 3 bedrooms, one floor is usually enough." : "");
    }
    function valid(n) {
      if (n === 0) {
        const w = +$("plotWidth").value, l = +$("plotLength").value;
        if (!(w >= 9 && w <= 1000 && l >= 1 && l <= 1000)) { err.textContent = "Enter a plot width of at least 9 ft and a length up to 1000 ft."; return false; }
      }
      return true;
    }
    function show(n) {
      step = n;
      panels.forEach((p, i) => p.style.display = i === n ? "" : "none");
      stepper.querySelectorAll(".wiz-dot").forEach((b, i) => b.className = "wiz-dot" + (i === n ? " active" : i < n ? " done" : ""));
      $("wizBack").style.visibility = n ? "visible" : "hidden";
      $("wizNext").style.display = n < 2 ? "" : "none";
      if (gen) gen.style.display = n === 2 ? "" : "none";
      if (note) note.style.display = n === 2 ? "" : "none";
      err.textContent = "";
      if (n === 1) updateHint();
    }
    $("wizNext").onclick = () => { if (valid(step)) show(step + 1); };
    $("wizBack").onclick = () => show(Math.max(0, step - 1));
    stepper.querySelectorAll(".wiz-dot").forEach(b => b.onclick = () => {
      const t = +b.dataset.go;
      if (t <= step || valid(step)) show(t);   // jump to any step once the plot is valid
    });
    ["plotWidth", "plotLength"].forEach(id => $(id).addEventListener("input", drawPlot));
    panels[1].addEventListener("change", updateHint);
    drawPlot(); show(0);
  }

  /* ===================== 2. Home feature strip ===================== */
  function initHome() {
    const hero = document.querySelector("#home .hero-card");
    if (!hero || $("featureStrip")) return;
    const s = document.createElement("div");
    s.id = "featureStrip"; s.className = "feature-strip";
    s.innerHTML = [["🧠", "AI Planning", "Qwen with construction knowledge"], ["◇", "2D & 3D Visualization", "Floor plans and a 3D model"],
      ["✓", "Layout Validation", "Geometry and requirement checks"], ["⚒", "Build Insights", "Metrics and recommendations"]]
      .map(([i, t, d]) => `<div><b>${i}</b><strong>${t}</strong><span>${d}</span></div>`).join("");
    hero.after(s);
  }

  /* ===================== 3. AI progress screen ===================== */
  const STEPS = ["Understanding plot dimensions", "Extracting room requirements", "Retrieving construction guidelines",
    "Checking spatial constraints", "Generating conceptual layout", "Validating room geometry"];
  let timer = null;

  function startProgress(host) {
    let done = 0; const t0 = Date.now();
    host.innerHTML = `<div class="result-shell pp"><div class="pp-body">
      <h3>BuildPlan AI is working...</h3>
      <p>Our AI is analyzing your requirements and generating a conceptual house plan.</p>
      <ul class="pp-list">${STEPS.map(s => `<li><span class="pp-ic"></span>${s}</li>`).join("")}</ul>
      <div class="pp-bar"><div class="pp-fill" id="ppFill"></div></div>
      <div class="pp-meta"><span id="ppPct">0%</span><span id="ppTime">0s</span></div></div></div>`;
    const tick = () => {
      host.querySelectorAll(".pp-list li").forEach((li, i) => li.className = i < done ? "done" : i === done ? "active" : "");
      const pct = Math.min(95, Math.round(done / STEPS.length * 100) + 4);
      if ($("ppFill")) $("ppFill").style.width = pct + "%";
      if ($("ppPct")) $("ppPct").textContent = pct + "%";
      if ($("ppTime")) $("ppTime").textContent = Math.round((Date.now() - t0) / 1000) + "s";
    };
    clearInterval(timer); tick();
    timer = setInterval(() => {
      if (!host.querySelector(".pp")) { clearInterval(timer); return; }
      if (done < STEPS.length - 1) done++;
      tick();
    }, 1800);
  }
  function initProgress() {
    const host = $("plannerResult");
    if (!host) return;
    new MutationObserver(() => {
      const hasPP = !!host.querySelector(".pp");
      if (host.querySelector(".ai-loading") && !hasPP) startProgress(host);
      else if (!hasPP) clearInterval(timer);
    }).observe(host, { childList: true, subtree: true });
  }

  /* ===================== 4. Build Insights (real data) ===================== */
  function planFloors() {
    const L = currentResult.data.layout || {};
    return (L.floor_plans && L.floor_plans.length) ? L.floor_plans : [{ name: "Ground Floor", rooms: L.rooms || [] }];
  }
  const roomArea = r => Number(r.width || 0) * Number(r.length || 0);
  const GROUPS = [["Bedrooms", ["bedroom"]], ["Living & Dining", ["living", "dining", "lounge"]], ["Kitchen", ["kitchen"]],
    ["Bathrooms", ["bathroom"]], ["Parking", ["parking"]], ["Stairs & Circulation", ["stair", "lobby"]]];

  function stats() {
    const d = currentResult.data, inp = currentResult.input, floors = planFloors();
    const rooms = floors.flatMap(f => f.rooms || []);
    const total = rooms.reduce((s, r) => s + roomArea(r), 0);
    const ground = (floors[0].rooms || []).reduce((s, r) => s + roomArea(r), 0);
    const plot = inp.plotWidth * inp.plotLength;
    const dist = GROUPS.map(([n, types]) => [n, rooms.filter(r => types.includes(r.type)).reduce((s, r) => s + roomArea(r), 0)]);
    const grouped = GROUPS.flatMap(g => g[1]);
    dist.push(["Other rooms", rooms.filter(r => !grouped.includes(r.type)).reduce((s, r) => s + roomArea(r), 0)]);
    const checks = [...(d.validation || []), ...(d.layout_validation || [])];
    const st = s => checks.filter(c => String(c.status).toUpperCase() === s);
    return { d, inp, floors, rooms, total, ground, plot, util: plot ? Math.min(100, ground / plot * 100) : 0,
      dist: dist.filter(x => x[1] > 0).sort((a, b) => b[1] - a[1]), checks, pass: st("PASS"), fail: st("FAIL"), warn: st("WARNING") };
  }

  function recommendations(s) {
    const out = [];
    s.fail.forEach(c => out.push(["bad", `Review: ${c.name} - ${c.message}`]));
    s.warn.forEach(c => out.push(["warn", `${c.name}: ${c.message}`]));
    (s.d.warnings || []).forEach(w => out.push(["warn", w]));
    if (s.util < 45) out.push(["warn", "The ground floor uses less than half the plot. A garden, extra room or larger parking could use the space."]);
    if (s.util > 85) out.push(["warn", "The plot is densely built. Check setbacks, light and ventilation on site."]);
    if (s.inp.parking && s.rooms.some(r => r.type === "parking")) out.push(["ok", "Parking requirement satisfied."]);
    ((s.d.plan && s.d.plan.suggestions) || []).slice(0, 3).forEach(x => out.push(["ok", x]));
    return out;
  }

  window.renderBuild = function () {
    const box = $("buildContent");
    if (!currentResult) {
      box.innerHTML = `<div class="empty-state wide"><div>⚒</div><h3>No generated plan yet</h3><p>Generate a plan first.</p><button class="primary-btn" onclick="showPage('planner')">Generate Plan</button></div>`;
      return;
    }
    const s = stats(), n = s.floors.length;
    const bars = s.dist.map(([name, a]) => { const p = s.total ? a / s.total * 100 : 0;
      return `<div class="bi-row"><span>${esc(name)}</span><div class="bi-track"><i style="width:${p.toFixed(1)}%"></i></div><b>${p.toFixed(0)}%</b></div>`; }).join("");
    const recs = recommendations(s).map(([k, t]) => `<li class="${k}"><b>${k === "ok" ? "✓" : k === "bad" ? "✕" : "⚠"}</b><span>${esc(t)}</span></li>`).join("");
    const keyChecks = s.checks.map(c => { const ok = String(c.status).toUpperCase() === "PASS";
      return `<li class="${ok ? "ok" : "warn"}"><b>${ok ? "✓" : "⚠"}</b><span>${esc(c.name)}</span></li>`; }).join("");
    box.innerHTML = `
      <div class="bi-actions"><button class="primary-btn" onclick="exportReport()">⬇ Export Report</button></div>
      <div class="bi-metrics">
        <div class="build-card"><small>Plot area</small><div class="metric">${s.plot.toFixed(0)}</div><p>sq.ft</p></div>
        <div class="build-card"><small>Built-up area</small><div class="metric">${s.total.toFixed(0)}</div><p>sq.ft over ${n} floor(s)</p></div>
        <div class="build-card"><small>Rooms</small><div class="metric">${s.rooms.length}</div><p>across all floors</p></div>
        <div class="build-card"><small>Validation</small><div class="metric">${s.pass.length}/${s.checks.length}</div><p>checks passed</p></div>
      </div>
      <div class="build-card bi-wide"><h3>Plot utilization</h3>
        <div class="bi-row big"><div class="bi-track"><i style="width:${s.util.toFixed(1)}%"></i></div><b>${s.util.toFixed(0)}%</b></div>
        <p>Ground-floor footprint ${s.ground.toFixed(0)} sq.ft of ${s.plot.toFixed(0)} sq.ft plot.</p></div>
      <div class="build-card"><h3>Room distribution</h3>${bars}</div>
      <div class="build-card"><h3>Recommendations</h3><ul class="bi-list">${recs || "<li class='ok'><b>✓</b><span>No issues found.</span></li>"}</ul></div>
      <div class="build-card"><h3>Validation checks</h3><ul class="bi-list scroll">${keyChecks || "<li>No results.</li>"}</ul></div>`;
  };

  /* ===================== 5. Printable project report ===================== */
  function reportHtml() {
    const s = stats(), d = s.d, inp = s.inp, plan = d.plan || {};
    const svgs = (d.floorplan_svgs && d.floorplan_svgs.length)
      ? d.floorplan_svgs.map((x, i) => [x.name || `Floor ${i + 1}`, typeof x === "string" ? x : x.svg])
      : [["Floor plan", d.floorplan_svg || ""]];
    const li = a => (a || []).map(x => `<li>${esc(x)}</li>`).join("") || "<li>None</li>";
    const schedule = s.floors.flatMap(f => (f.rooms || []).map(r =>
      `<tr><td>${esc(f.name)}</td><td>${esc(r.name)}</td><td>${Number(r.width).toFixed(1)} × ${Number(r.length).toFixed(1)} ft</td><td>${roomArea(r).toFixed(0)} sq.ft</td></tr>`)).join("");
    return `<!doctype html><html><head><meta charset="utf-8"><title>BuildPlan AI Report</title><style>
      body{font-family:Arial,sans-serif;color:#15213b;max-width:900px;margin:30px auto;padding:0 20px;line-height:1.5}
      h1{margin:0}h2{border-bottom:2px solid #2563eb;padding-bottom:4px;margin-top:28px}
      table{border-collapse:collapse;width:100%;font-size:13px}td,th{border:1px solid #cbd5e1;padding:6px 8px;text-align:left}th{background:#eff6ff}
      .grid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}.k{border:1px solid #cbd5e1;border-radius:8px;padding:10px}.k b{display:block;font-size:20px;color:#2563eb}
      .plan{page-break-inside:avoid;margin:10px 0}.plan svg{max-width:100%;height:auto;border:1px solid #e2e8f0}
      .note{background:#fff8e6;border:1px solid #f0d58a;border-radius:8px;padding:10px;font-size:12px;margin-top:24px}
      @media print{.noprint{display:none}}</style></head><body>
      <button class="noprint" onclick="window.print()" style="float:right;padding:8px 14px">Print / Save as PDF</button>
      <h1>BuildPlan AI - Conceptual House Plan Report</h1><div>Generated ${new Date().toLocaleDateString()}</div>
      <h2>Project brief</h2><table>
        <tr><th>Plot</th><td>${inp.plotWidth} × ${inp.plotLength} ft (${s.plot.toFixed(0)} sq.ft)</td><th>Floors</th><td>${s.floors.length}</td></tr>
        <tr><th>Bedrooms</th><td>${inp.bedrooms}</td><th>Bathrooms</th><td>${inp.bathrooms}</td></tr>
        <tr><th>Parking</th><td>${inp.parking ? "Yes" : "No"}</td><th>Style</th><td>${esc(inp.style)}</td></tr>
        <tr><th>Extra rooms</th><td colspan="3">${esc((d.extra_rooms || []).join(", ") || "None")}</td></tr>
        <tr><th>Requirements</th><td colspan="3">${esc(inp.requirements || "None")}</td></tr></table>
      <h2>Key metrics</h2><div class="grid"><div class="k"><b>${s.total.toFixed(0)}</b>built-up sq.ft</div>
        <div class="k"><b>${s.util.toFixed(0)}%</b>plot utilization</div><div class="k"><b>${s.rooms.length}</b>rooms</div>
        <div class="k"><b>${s.pass.length}/${s.checks.length}</b>checks passed</div></div>
      <h2>Floor plans</h2>${svgs.map(([n, v]) => `<div class="plan"><h3>${esc(n)}</h3>${v}</div>`).join("")}
      <h2>Room schedule</h2><table><tr><th>Floor</th><th>Room</th><th>Size</th><th>Area</th></tr>${schedule}</table>
      <h2>Validation</h2><ul>${s.checks.map(c => `<li>${String(c.status).toUpperCase() === "PASS" ? "✓" : "⚠"} <b>${esc(c.name)}</b> - ${esc(c.message)}</li>`).join("")}</ul>
      <h2>Constraints</h2><ul>${li(plan.constraints)}</ul><h2>AI suggestions</h2><ul>${li(plan.suggestions)}</ul>
      ${d.rag_guidance ? `<h2>Retrieved construction guidance</h2><p style="white-space:pre-line">${esc(d.rag_guidance)}</p>` : ""}
      <div class="note"><b>Limitations:</b> This is a conceptual planning visualization. It is not a construction-ready architectural drawing and does not replace an architect, structural engineer, local building regulations or approvals.</div>
      </body></html>`;
  }
  window.buildReportHtml = reportHtml;
  window.exportReport = function () {
    if (!currentResult) { toast("Generate a plan first."); return; }
    const w = window.open("", "_blank");
    if (!w) { toast("Allow pop-ups for this page to open the report."); return; }
    w.document.write(reportHtml()); w.document.close();
    setTimeout(() => { try { w.focus(); w.print(); } catch (e) { /* user can use the Print button */ } }, 600);
  };

  function init() { initWizard(); initHome(); initProgress(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();