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

function renderMetrics(pairs) {
  return `<div class="metrics">${pairs
    .map(([k, v, cls = ""]) => `<div class="metric ${cls}"><div class="v">${esc(v)}</div><div class="k">${esc(k)}</div></div>`)
    .join("")}</div>`;
}

function renderWaterfall(trace) {
  if (!trace || !trace.spans || !trace.spans.length) return "";
  const maxEnd = Math.max(trace.total_duration_ms || 1, 1);
  const rows = trace.spans
    .map((s) => {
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
    })
    .join("");
  return `
    <div class="lane b">
      <div class="lane-head">
        <h3>Trace waterfall</h3>
        <span class="stack"><code>${esc(trace.trace_id)}</code> · ${trace.span_count} spans · ${trace.total_duration_ms.toFixed(1)} ms</span>
      </div>
      <div class="waterfall">${rows}</div>
    </div>`;
}

function renderUsage(usage) {
  if (!usage) return "";
  return renderMetrics([
    ["Model calls", usage.model_calls, "b"],
    ["Input tokens", usage.input_tokens],
    ["Output tokens", usage.output_tokens],
    ["Total tokens", usage.total_tokens, "b"],
    ["Est. cost", `$${usage.estimated_cost_usd.toFixed(5)}`, "a"],
  ]);
}

function switchTab(tab) {
  $$("#nav .persona").forEach((b) => b.setAttribute("aria-checked", b.dataset.tab === tab ? "true" : "false"));
  $$(".panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
}

async function loadOverview() {
  const data = await apiJson("/api/overview");
  state.overview = data;

  $("#modeDot").classList.toggle("live", data.live_configured);
  $("#modeLabel").textContent = data.live_configured
    ? `Live: ${data.provider}`
    : "Demo mode (0 API keys)";

  $("#overviewKpis").innerHTML = [
    ["Modules", "M1–M4 base", "a"],
    ["Orchestration", "Single loop", ""],
    ["Memory", "None", "bad"],
    ["Eval Gate", "Manual", ""],
  ]
    .map(([k, v, cls]) => `<div class="metric ${cls}"><div class="v">${esc(v)}</div><div class="k">${esc(k)}</div></div>`)
    .join("");

  $("#overviewHarnessKpis").innerHTML = [
    ["Completion", `${data.completion_pct}%`, "good"],
    ["Modules", `${data.modules.length} / ${data.modules.length}`, "b"],
    ["MCP Tools", data.mcp_tools.length, "b"],
    ["Skills", data.skills.length, ""],
    ["A2A Skills", data.a2a_card.skills.length, "a"],
  ]
    .map(([k, v, cls]) => `<div class="metric ${cls}"><div class="v">${esc(v)}</div><div class="k">${esc(k)}</div></div>`)
    .join("");

  $("#moduleGrid").innerHTML = data.modules
    .map((m, i) => `
    <div class="mod-card ${i < 4 ? "baseline" : ""}">
      <div class="mod-top">
        <span class="mod-id">${esc(m.id)}</span>
        <span class="badge good">complete</span>
      </div>
      <div class="mod-title">${esc(m.title)}</div>
      <div class="mod-desc">${esc(m.focus)}</div>
      <div class="mod-file">${esc(m.file)}</div>
    </div>`)
    .join("");

  $("#skillsList").innerHTML = data.skills
    .map((s) => `
    <div class="item-box">
      <strong style="color:var(--b)">${esc(s.name)}</strong>
      <div class="mod-desc">${esc(s.description)}</div>
      <div class="mod-file">${esc(s.path)} ${s.scripts.length ? `· scripts: ${esc(s.scripts.join(", "))}` : ""}</div>
    </div>`)
    .join("") || `<p class="legend">No skills found.</p>`;

  $("#memoryList").innerHTML = data.memory
    .map((m) => `
    <div class="item-box">
      <div class="mod-file">${esc(m.file)}</div>
      <pre class="code-box">${esc(m.content)}</pre>
    </div>`)
    .join("") || `<p class="legend">No memory files found.</p>`;

  $("#toolSelect").innerHTML = data.mcp_tools
    .map((t) => `<option value="${esc(t.name)}">${esc(t.name)}</option>`)
    .join("");
  if (data.mcp_tools.length) {
    const first = data.mcp_tools[0].name;
    $("#toolArgs").value = JSON.stringify(state.toolDefaults[first] || {}, null, 2);
  }

  const recSel = $("#raceSelect");
  if (data.recordings.length) {
    recSel.innerHTML = data.recordings
      .map((r) => `<option value="${esc(r.name)}">${esc(r.name)} (${esc(r.persona)})</option>`)
      .join("");
    await loadRace(data.recordings[0].name);
  } else {
    $("#raceContent").innerHTML = `<div class="lane a"><p class="legend">No recordings found in opening-demo/recordings/.</p></div>`;
  }
}

async function loadRace(name) {
  const data = await apiJson(`/api/race/summary/${encodeURIComponent(name)}`);
  if (data.error) {
    $("#raceContent").innerHTML = `<div class="lane a">${esc(data.error)}</div>`;
    return;
  }
  const renderSide = (key, title, laneCls, stack, off) => {
    const s = data.sides[key];
    const filesHtml = (s.files || [])
      .map((f) =>
        s.workspace
          ? `<a class="dl-link" href="/out/${encodeURIComponent(s.workspace)}/${encodeURIComponent(f)}" target="_blank">${esc(f)}</a>`
          : `<span class="chip">${esc(f)}</span>`
      )
      .join("");
    const todosHtml = (s.todos || []).length
      ? `
      <div class="harness-side">
        <div class="todos">
          <h3>Todo list <span class="count">(${s.todos.filter((t) => t.is_complete).length}/${s.todos.length})</span></h3>
          <ul>${s.todos.slice(0, 8).map((t) => `<li class="${t.is_complete ? "done" : ""}">${esc(t.title || t)}</li>`).join("")}</ul>
        </div>
        <div class="scout">
          <h3>SpeakerScout</h3>
          <ul>${(s.researched.length ? s.researched : ["None"]).map((sp) => `<li>${esc(sp)}</li>`).join("")}</ul>
        </div>
        <div class="loop">
          <h3>Verify loop</h3>
          <p class="loopn">${s.loop_events.length}</p>
          <p class="loopr">completion checks</p>
        </div>
      </div>`
      : "";
    const tl = (s.timeline || [])
      .slice(0, 14)
      .map(
        (e) =>
          `<tr><td style="color:var(--muted)"><code>${e.t}s</code></td><td><code>${esc(e.type)}</code></td><td>${esc(String(e.label || "").slice(0, 64))}</td></tr>`
      )
      .join("");
    return `
      <div class="lane ${laneCls}">
        <div class="lane-head">
          <h2>${title}</h2>
          <p class="stack"><code>${stack}</code></p>
        </div>
        ${renderMetrics([
          ["Elapsed", `${s.seconds}s`, laneCls],
          ["Tool calls", s.tool_call_count],
          ["Skills", s.skills_events.length],
          ["Compactions", s.compactions],
          ["Speakers", s.researched.length],
        ])}
        <ul class="pillars ${off ? "off" : ""}">
          <li class="${!off && s.todos.length ? "on" : ""}">Plan</li>
          <li class="${!off && s.memory_events.length ? "on" : ""}">Memory</li>
          <li class="${!off && s.compactions ? "on" : ""}">Compaction</li>
          <li class="${!off && s.skills_events.length ? "on" : ""}">Skills</li>
          <li class="${!off && s.researched.length ? "on" : ""}">Background agent</li>
          <li class="${!off && s.loop_events.length ? "on" : ""}">Verify loop</li>
        </ul>
        ${todosHtml}
        ${filesHtml ? `<div style="margin:6px 0 10px">${filesHtml}</div>` : ""}
        <table class="checks"><thead><tr><th>t</th><th>Event</th><th>Detail</th></tr></thead><tbody>${tl}</tbody></table>
      </div>`;
  };
  $("#raceContent").innerHTML =
    renderSide("baseline", "Plain agent", "a", "Agent(client, instructions, tools)", true) +
    renderSide("harness", "Agent harness", "b", "create_harness_agent(client, …, tools)", false);
}

async function runOrchestration() {
  const pattern = $("#orchPattern").value;
  const prompt = $("#orchInput").value.trim();
  const approved = $("#hitlApproved").value === "true";
  const btn = $("#runOrchBtn");
  btn.disabled = true;
  $("#orchResult").innerHTML = `<div class="lane b"><p class="legend">Running <code>${esc(pattern)}</code>…</p></div>`;
  try {
    const res = await apiJson(`/api/orchestration/${encodeURIComponent(pattern)}`, {
      method: "POST",
      body: JSON.stringify({ prompt, approved }),
    });
    const stepsHtml = (res.steps || [])
      .map(
        (st, i) => `
      <li class="${i % 2 === 1 ? "a" : ""}">
        <div class="who">${esc(st.agent)}</div>
        <p class="say">${esc(st.text)}</p>
      </li>`
      )
      .join("");
    $("#orchResult").innerHTML = `
      <div class="lane b">
        <div class="lane-head">
          <h3>Result: <code>${esc(res.pattern)}</code></h3>
          <div>
            <span class="badge good">${esc(res.final_state)}</span>
            <span class="badge a">${esc(res.mode)}</span>
          </div>
        </div>
        ${res.routed_to ? `<p class="legend">Routed to specialist: <strong style="color:var(--b)">${esc(res.routed_to)}</strong></p>` : ""}
        ${res.checkpoints_saved !== undefined ? `<p class="legend">Checkpoints saved: <strong style="color:var(--b)">${res.checkpoints_saved}</strong></p>` : ""}
        ${renderUsage(res.usage)}
        <ol class="trace-list">${stepsHtml}</ol>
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
  $("#evalResult").innerHTML = `<div class="lane b"><p class="legend">Running Contoso Retail evaluation suite…</p></div>`;
  try {
    const res = await apiJson("/api/eval", {
      method: "POST",
      body: JSON.stringify({ include_extended }),
    });
    const g = res.golden;
    const b = res.comparison.before_vague;
    const a = res.comparison.after_improved;
    const checksRows = Object.entries(g.per_evaluator)
      .map(
        ([k, v]) => `
      <tr><td><code>${esc(k)}</code></td><td>${v.passed}</td><td>${v.failed}</td><td><span class="badge ${v.failed === 0 ? "good" : "bad"}">${v.failed === 0 ? "PASS" : "FAIL"}</span></td></tr>`
      )
      .join("");
    const caseRows = g.items
      .map(
        (it) => `
      <tr>
        <td>${esc(it.query)}</td>
        <td><span class="${it.status === "pass" ? "pass" : "fail"}">${it.status === "pass" ? "✓ pass" : "✗ fail"}</span></td>
        <td style="color:var(--muted);font-size:.82rem">${it.scores.map((s) => `${esc(s.name)}=${s.passed ? "PASS" : "FAIL"}`).join(" · ")}</td>
      </tr>`
      )
      .join("");
    $("#evalResult").innerHTML = `
      <div class="lane b">
        ${renderMetrics([
          ["CI Gate", res.ci_gate_passed ? "PASSED" : "FAILED", res.ci_gate_passed ? "good" : "bad"],
          ["Golden Set", `${g.passed} / ${g.total}`, "b"],
          ["Naive Overlap", `${res.naive_overlap.passed} / ${res.naive_overlap.total}`, "a"],
          ["BEFORE (vague)", `${b.passed} / ${b.total}`, "bad"],
          ["AFTER (improved)", `${a.passed} / ${a.total}`, "good"],
        ])}
      </div>
      <div class="lanes">
        <div class="lane b">
          <h3>Per-check breakdown</h3>
          <table class="checks"><thead><tr><th>Evaluator</th><th>Passed</th><th>Failed</th><th>Status</th></tr></thead><tbody>${checksRows}</tbody></table>
        </div>
        <div class="lane a">
          <h3>Refusal case (CR-9999)</h3>
          ${res.refusal_case ? `<p class="legend"><span class="badge good">${esc(res.refusal_case.status)}</span> ${esc(res.refusal_case.query)}</p><div class="note-box">${esc(res.refusal_case.response)}</div>` : ""}
        </div>
      </div>
      <div class="lane b">
        <h3>Golden cases (${res.cases_count} total · policy <code>${esc(res.policy_id)}</code> · as_of <code>${esc(res.as_of)}</code>)</h3>
        <table class="checks"><thead><tr><th>Customer Query</th><th>Status</th><th>Checks</th></tr></thead><tbody>${caseRows}</tbody></table>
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
    const badgeCls = ev.action === "blocked" ? "bad" : ev.action === "redacted" ? "a" : "good";
    $("#guardResult").innerHTML = `
      <div class="lane ${ev.action === "blocked" ? "a" : "b"}">
        <div class="lane-head">
          <h3>Guardrail decision</h3>
          <span class="badge ${badgeCls}">${esc(ev.action || "passed")}</span>
        </div>
        <div class="chip-row">
          <span class="chip">mode: ${esc(res.guard_mode)}</span>
          <span class="chip">findings: ${esc((ev.findings || []).join(", ") || "none")}</span>
        </div>
        ${renderUsage(res.usage)}
        <ol class="trace-list">
          <li class="a"><div class="who">sanitized_input</div><p class="say">${esc(ev.sanitized_preview)}</p></li>
          <li><div class="who">agent_output</div><p class="say">${esc(res.output)}</p></li>
        </ol>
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
  $("#capstoneResult").innerHTML = `<p class="legend" style="margin-top:12px">Running TripPlanner harness…</p>`;
  try {
    const res = await apiJson("/api/capstone", {
      method: "POST",
      body: JSON.stringify({ query }),
    });
    $("#capstoneResult").innerHTML = `
      <div style="margin-top:14px">
        <div class="chip-row">
          <span class="badge good">QUALITY GATE: ${esc(res.quality_gate.status)} (${res.quality_gate.passed}/${res.quality_gate.total})</span>
          ${res.harness_components.map((c) => `<span class="chip">${esc(c)}</span>`).join("")}
        </div>
        ${renderUsage(res.usage)}
        <ol class="trace-list"><li><div class="who">${esc(res.agent)}</div><p class="say">${esc(res.answer)}</p></li></ol>
        <div style="margin-top:14px">${renderWaterfall(res.trace)}</div>
      </div>`;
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

$$("#nav .persona").forEach((btn) => btn.addEventListener("click", () => switchTab(btn.dataset.tab)));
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
$$(".preset-btn").forEach((b) =>
  b.addEventListener("click", () => {
    $("#orchPattern").value = b.dataset.pattern;
    $("#orchInput").value = b.dataset.text;
    $("#hitlWrap").classList.add("hidden");
    runOrchestration();
  })
);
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
