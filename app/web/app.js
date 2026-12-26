const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

const state = {
  overview: null,
  toolDefaults: {
    lookup_order: { order_id: "CR-1001" },
    check_return_eligibility: { order_id: "CR-1133" },
    get_weather: { location: "Tokyo" },
    convert_currency: { amount: 200, to_currency: "JPY", from_currency: "USD" },
    convert_units: { value: 26.2, from_unit: "mi", to_unit: "km" },
    search_knowledge_base: { query: "return policy 30 days" },
    search_conference_sessions: { query: "Agent Harness", day: 1 },
  },
};

function esc(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

async function apiJson(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  return res.json();
}

function renderWaterfall(trace) {
  if (!trace || !trace.spans || !trace.spans.length) return "";
  const maxEnd = Math.max(trace.total_duration_ms || 1, 1);
  const rows = trace.spans.map((s) => {
    const left = Math.min((s.start_ms / maxEnd) * 100, 96);
    const width = Math.max((s.duration_ms / maxEnd) * 100, 2);
    return `
      <div class="wf-row">
        <div class="wf-label" title="${esc(s.name)}">${esc(s.name)}</div>
        <div class="wf-track">
          <div class="wf-bar ${esc(s.kind)}" style="left:${left.toFixed(1)}%;width:${Math.min(width, 100 - left).toFixed(1)}%"></div>
        </div>
        <div class="wf-dur">${s.duration_ms.toFixed(1)} ms</div>
      </div>`;
  }).join("");
  return `
    <div class="card">
      <h3>Trace Waterfall <span class="muted small">(${esc(trace.trace_id)} · ${trace.span_count} spans · ${trace.total_duration_ms.toFixed(1)} ms)</span></h3>
      <div class="waterfall">${rows}</div>
    </div>`;
}

function renderUsage(usage) {
  if (!usage) return "";
  return `
    <div class="chip-row">
      <span class="chip">model_calls: ${usage.model_calls}</span>
      <span class="chip">input_tokens: ${usage.input_tokens}</span>
      <span class="chip">output_tokens: ${usage.output_tokens}</span>
      <span class="chip">total_tokens: ${usage.total_tokens}</span>
      <span class="chip">est_cost: $${usage.estimated_cost_usd.toFixed(5)}</span>
    </div>`;
}

function switchTab(tab) {
  $$(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  $$(".panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
}

async function loadOverview() {
  const data = await apiJson("/api/overview");
  state.overview = data;

  $("#modeDot").classList.toggle("live", data.live_configured);
  $("#modeLabel").textContent = data.live_configured
    ? `Live provider: ${data.provider}`
    : "Local Demo Mode (0 API keys)";
  $("#completionPct").textContent = `${data.completion_pct}%`;

  $("#overviewKpis").innerHTML = [
    ["Modules Completed", `${data.modules.length} / ${data.modules.length}`],
    ["MCP Tools Exposed", data.mcp_tools.length],
    ["Skills Discovered", data.skills.length],
    ["Memory Entries", data.memory.length],
    ["Contoso Orders", data.catalog_orders_count],
    ["A2A Skills", data.a2a_card.skills.length],
  ].map(([lbl, val]) => `<div class="kpi"><div class="lbl">${lbl}</div><div class="val">${val}</div></div>`).join("");

  $("#moduleGrid").innerHTML = data.modules.map((m) => `
    <div class="mod-card">
      <div class="mod-top">
        <span class="mod-id">${esc(m.id)}</span>
        <span class="pill ok">complete</span>
      </div>
      <div class="mod-title">${esc(m.title)}</div>
      <div class="muted small">${esc(m.focus)}</div>
      <div class="mod-file">${esc(m.file)}</div>
    </div>`).join("");

  // Populate skills & memory in Capstone tab
  $("#skillsList").innerHTML = data.skills.map((s) => `
    <div class="skill-item">
      <strong>${esc(s.name)}</strong>
      <div class="muted small">${esc(s.description)}</div>
      <div class="mod-file">${esc(s.path)} ${s.scripts.length ? `· scripts: ${esc(s.scripts.join(", "))}` : ""}</div>
    </div>`).join("") || `<p class="muted">No skills found.</p>`;

  $("#memoryList").innerHTML = data.memory.map((m) => `
    <div class="mem-item">
      <div class="mod-file">${esc(m.file)}</div>
      <pre class="code-box">${esc(m.content)}</pre>
    </div>`).join("") || `<p class="muted">No memory files found.</p>`;

  // Tool tester dropdown
  $("#toolSelect").innerHTML = data.mcp_tools.map((t) => `<option value="${esc(t.name)}">${esc(t.name)}</option>`).join("");
  if (data.mcp_tools.length) {
    const first = data.mcp_tools[0].name;
    $("#toolArgs").value = JSON.stringify(state.toolDefaults[first] || {}, null, 2);
  }

  // Recordings dropdown
  const recSel = $("#raceSelect");
  if (data.recordings.length) {
    recSel.innerHTML = data.recordings.map((r) => `<option value="${esc(r.name)}">${esc(r.name)} (${esc(r.persona)})</option>`).join("");
    await loadRace(data.recordings[0].name);
  } else {
    $("#raceContent").innerHTML = `<div class="card"><p class="muted">No recordings found in opening-demo/recordings/.</p></div>`;
  }
}

async function loadRace(name) {
  const data = await apiJson(`/api/race/summary/${encodeURIComponent(name)}`);
  if (data.error) {
    $("#raceContent").innerHTML = `<div class="card">${esc(data.error)}</div>`;
    return;
  }
  const renderSide = (key, title) => {
    const s = data.sides[key];
    const filesHtml = (s.files || []).map((f) =>
      s.workspace ? `<a class="dl-link" href="/out/${encodeURIComponent(s.workspace)}/${encodeURIComponent(f)}" target="_blank">${esc(f)}</a>` : `<span class="chip">${esc(f)}</span>`
    ).join("");
    const todosHtml = (s.todos || []).slice(0, 8).map((t) =>
      `<li>${t.is_complete ? "✓" : "○"} ${esc(t.title || t)}</li>`
    ).join("");
    const tl = (s.timeline || []).slice(0, 14).map((e) =>
      `<tr><td class="muted">${e.t}s</td><td><code>${esc(e.type)}</code></td><td>${esc(String(e.label || "").slice(0, 60))}</td></tr>`
    ).join("");
    return `
      <div class="card">
        <h3>${title} <span class="pill ${s.submitted ? "ok" : "warn"}">${s.submitted ? "submitted" : "partial"}</span></h3>
        <div class="chip-row">
          <span class="chip">time: ${s.seconds}s</span>
          <span class="chip">tool_calls: ${s.tool_call_count}</span>
          <span class="chip">skills: ${s.skills_events.length}</span>
          <span class="chip">compactions: ${s.compactions}</span>
          <span class="chip">verify_loops: ${s.loop_events.length}</span>
          <span class="chip">speakers: ${s.researched.length}</span>
        </div>
        ${filesHtml ? `<div style="margin:8px 0">${filesHtml}</div>` : ""}
        ${todosHtml ? `<ul class="small" style="padding-left:18px;margin:8px 0">${todosHtml}</ul>` : ""}
        <table><thead><tr><th>t</th><th>Event</th><th>Detail</th></tr></thead><tbody>${tl}</tbody></table>
      </div>`;
  };
  $("#raceContent").innerHTML = renderSide("baseline", "Plain Agent") + renderSide("harness", "Agent Harness");
}

async function runOrchestration() {
  const pattern = $("#orchPattern").value;
  const prompt = $("#orchInput").value.trim();
  const approved = $("#hitlApproved").value === "true";
  const btn = $("#runOrchBtn");
  btn.disabled = true;
  $("#orchResult").innerHTML = `<div class="card muted">Running ${esc(pattern)}…</div>`;
  try {
    const res = await apiJson(`/api/orchestration/${encodeURIComponent(pattern)}`, {
      method: "POST",
      body: JSON.stringify({ prompt, approved }),
    });
    const stepsHtml = (res.steps || []).map((st) => `
      <div class="step">
        <div class="step-agent">${esc(st.agent)}</div>
        <p class="step-text">${esc(st.text)}</p>
      </div>`).join("");
    $("#orchResult").innerHTML = `
      <div class="card">
        <h3>Result: <code>${esc(res.pattern)}</code> <span class="pill ok">${esc(res.final_state)}</span> <span class="pill">${esc(res.mode)}</span></h3>
        ${res.routed_to ? `<p class="small">Routed to specialist: <strong>${esc(res.routed_to)}</strong></p>` : ""}
        ${res.checkpoints_saved !== undefined ? `<p class="small">Checkpoints saved in memory storage: <strong>${res.checkpoints_saved}</strong></p>` : ""}
        ${renderUsage(res.usage)}
        <div class="step-list">${stepsHtml}</div>
      </div>
      ${renderWaterfall(res.trace)}`;
  } finally {
    btn.disabled = false;
  }
}

async function runEval() {
  const include_extended = $("#evalExtended").checked;
  const btn = $("#runEvalBtn");
  btn.disabled = true;
  $("#evalResult").innerHTML = `<div class="card muted">Running Contoso Retail evaluation suite…</div>`;
  try {
    const res = await apiJson("/api/eval", {
      method: "POST",
      body: JSON.stringify({ include_extended }),
    });
    const g = res.golden;
    const b = res.comparison.before_vague;
    const a = res.comparison.after_improved;
    const checksRows = Object.entries(g.per_evaluator).map(([k, v]) => `
      <tr><td><code>${esc(k)}</code></td><td>${v.passed}</td><td>${v.failed}</td><td><span class="pill ${v.failed === 0 ? "ok" : "err"}">${v.failed === 0 ? "PASS" : "FAIL"}</span></td></tr>`).join("");
    const caseRows = g.items.map((it) => `
      <tr>
        <td>${esc(it.query)}</td>
        <td><span class="pill ${it.status === "pass" ? "ok" : "err"}">${esc(it.status)}</span></td>
        <td class="small">${it.scores.map((s) => `${esc(s.name)}=${s.passed ? "PASS" : "FAIL"}`).join(" · ")}</td>
      </tr>`).join("");
    $("#evalResult").innerHTML = `
      <div class="kpi-grid" style="margin-bottom:14px">
        <div class="kpi"><div class="lbl">CI Quality Gate</div><div class="val" style="color:${res.ci_gate_passed ? "var(--ok)" : "var(--err)"}">${res.ci_gate_passed ? "PASSED" : "FAILED"}</div></div>
        <div class="kpi"><div class="lbl">Golden Set (Strict)</div><div class="val">${g.passed} / ${g.total}</div></div>
        <div class="kpi"><div class="lbl">Naive Word Overlap</div><div class="val">${res.naive_overlap.passed} / ${res.naive_overlap.total}</div></div>
        <div class="kpi"><div class="lbl">BEFORE (vague)</div><div class="val" style="color:var(--err)">${b.passed} / ${b.total}</div></div>
        <div class="kpi"><div class="lbl">AFTER (improved)</div><div class="val" style="color:var(--ok)">${a.passed} / ${a.total}</div></div>
      </div>
      <div class="card-grid two">
        <div class="card">
          <h3>Per-Check Breakdown</h3>
          <table><thead><tr><th>Evaluator</th><th>Passed</th><th>Failed</th><th>Status</th></tr></thead><tbody>${checksRows}</tbody></table>
        </div>
        <div class="card">
          <h3>Refusal Case (CR-9999)</h3>
          ${res.refusal_case ? `<p class="small"><span class="pill ok">${esc(res.refusal_case.status)}</span> ${esc(res.refusal_case.query)}</p><p class="step-text">${esc(res.refusal_case.response)}</p>` : ""}
        </div>
      </div>
      <div class="card">
        <h3>Golden Cases (${res.cases_count} total · policy ${esc(res.policy_id)} · as_of ${esc(res.as_of)})</h3>
        <table><thead><tr><th>Customer Query</th><th>Status</th><th>Checks</th></tr></thead><tbody>${caseRows}</tbody></table>
      </div>`;
  } finally {
    btn.disabled = false;
  }
}

async function runGuard() {
  const message = $("#guardInput").value.trim();
  const guard_mode = $("#guardMode").value;
  const btn = $("#runGuardBtn");
  btn.disabled = true;
  try {
    const res = await apiJson("/api/observability/guard", {
      method: "POST",
      body: JSON.stringify({ message, guard_mode }),
    });
    const ev = (res.guard_events || [])[0] || {};
    const badgeClass = ev.action === "blocked" ? "err" : ev.action === "redacted" ? "warn" : "ok";
    $("#guardResult").innerHTML = `
      <div class="card">
        <h3>Guardrail Result <span class="pill ${badgeClass}">${esc(ev.action || "passed")}</span></h3>
        <div class="chip-row">
          <span class="chip">mode: ${esc(res.guard_mode)}</span>
          <span class="chip">findings: ${esc((ev.findings || []).join(", ") || "none")}</span>
        </div>
        ${renderUsage(res.usage)}
        <div class="step-list">
          <div class="step"><div class="step-agent">Sanitized Input Sent to Model</div><p class="step-text">${esc(ev.sanitized_preview)}</p></div>
          <div class="step"><div class="step-agent">Agent Output</div><p class="step-text">${esc(res.output)}</p></div>
        </div>
      </div>
      ${renderWaterfall(res.trace)}`;
  } finally {
    btn.disabled = false;
  }
}

async function runCapstone() {
  const query = $("#capstoneInput").value.trim();
  const btn = $("#runCapstoneBtn");
  btn.disabled = true;
  $("#capstoneResult").innerHTML = `<p class="muted">Running TripPlanner harness…</p>`;
  try {
    const res = await apiJson("/api/capstone", {
      method: "POST",
      body: JSON.stringify({ query }),
    });
    $("#capstoneResult").innerHTML = `
      <div style="margin-top:12px">
        <div class="chip-row">
          <span class="pill ok">Quality Gate: ${esc(res.quality_gate.status)} (${res.quality_gate.passed}/${res.quality_gate.total})</span>
          ${res.harness_components.map((c) => `<span class="chip">${esc(c)}</span>`).join("")}
        </div>
        ${renderUsage(res.usage)}
        <div class="step"><div class="step-agent">${esc(res.agent)}</div><p class="step-text">${esc(res.answer)}</p></div>
      </div>
      ${renderWaterfall(res.trace)}`;
  } finally {
    btn.disabled = false;
  }
}

async function runA2a() {
  const text = $("#a2aInput").value.trim();
  const payload = {
    jsonrpc: "2.0",
    id: Date.now(),
    method: "message/send",
    params: { message: { role: "user", parts: [{ kind: "text", text }] } },
  };
  const res = await apiJson("/a2a", { method: "POST", body: JSON.stringify(payload) });
  $("#a2aResult").textContent = JSON.stringify(res, null, 2);
}

async function runTool() {
  const name = $("#toolSelect").value;
  let args = {};
  try {
    args = JSON.parse($("#toolArgs").value || "{}");
  } catch (e) {
    $("#toolResult").textContent = `Invalid JSON: ${e.message}`;
    return;
  }
  const res = await apiJson("/api/tools/run", {
    method: "POST",
    body: JSON.stringify({ name, args }),
  });
  $("#toolResult").textContent = res.error ? `Error: ${res.error}` : String(res.output);
}

// Event bindings
$$(".nav-btn").forEach((btn) => btn.addEventListener("click", () => switchTab(btn.dataset.tab)));
$("#themeToggle").addEventListener("click", () => {
  const cur = document.documentElement.getAttribute("data-theme");
  document.documentElement.setAttribute("data-theme", cur === "dark" ? "light" : "dark");
});
$("#raceSelect").addEventListener("change", (e) => loadRace(e.target.value));
$("#orchPattern").addEventListener("change", (e) => {
  $("#hitlWrap").classList.toggle("hidden", e.target.value !== "hitl_approval");
  const defaults = {
    sequential: "Write a tagline for a budget-friendly eBike.",
    revision_loop: "Write a tagline for a budget-friendly eBike.",
    fan_out_fan_in: "Idea: a subscription service for refillable cleaning products.",
    typed_graph: "hello world",
    handoff: "My payment failed twice and I was charged anyway.",
    group_chat: "How should we safely deploy an AI agent harness to production?",
    hitl_approval: "Enterprise agent harness best practices",
  };
  if (defaults[e.target.value]) $("#orchInput").value = defaults[e.target.value];
});
$$(".preset-btn").forEach((b) => b.addEventListener("click", () => {
  $("#orchPattern").value = b.dataset.pattern;
  $("#orchInput").value = b.dataset.text;
  $("#hitlWrap").classList.add("hidden");
  runOrchestration();
}));
$("#runOrchBtn").addEventListener("click", runOrchestration);
$("#runEvalBtn").addEventListener("click", runEval);
$("#runGuardBtn").addEventListener("click", runGuard);
$("#safeInputBtn").addEventListener("click", () => {
  $("#guardInput").value = "What is the capital of France?";
  runGuard();
});
$("#runCapstoneBtn").addEventListener("click", runCapstone);
$("#runA2aBtn").addEventListener("click", runA2a);
$("#toolSelect").addEventListener("change", (e) => {
  $("#toolArgs").value = JSON.stringify(state.toolDefaults[e.target.value] || {}, null, 2);
});
$("#runToolBtn").addEventListener("click", runTool);

loadOverview();
