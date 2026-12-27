const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

const state = {
  role: localStorage.getItem("ahe_role") || null, // "user" | "developer" | null
  userName: localStorage.getItem("ahe_user_name") || "",
  model: localStorage.getItem("ahe_model") || "gslv", // "pslv" | "gslv" | "gslv-turbo"
  models: [
    { id: "pslv", label: "PSLV", tier: "Low · Fast", description: "Quick, concise answers for simple questions and lookups." },
    { id: "gslv", label: "GSLV", tier: "Moderate · Technical", description: "Complex math, DSA, computer science, and software engineering." },
    { id: "gslv-turbo", label: "GSLV Turbo", tier: "High · Deep Reasoning", description: "Deepest analysis for tough architecture, algorithms, and complex problems." },
  ],
  overview: null,
  threads: [],
  activeThreadId: null,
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

const SUGGESTIONS = [
  ["Simple Q&A (PSLV)", "25 * 48"],
  ["Complex Math (GSLV)", "Solve x^2 - 5x + 6 = 0"],
  ["DSA & Code (GSLV)", "Explain dynamic programming with 0/1 knapsack"],
  ["Deep Design (GSLV Turbo)", "How do I design a scalable system with caching and CAP theorem?"],
];

function getActiveModel() {
  return state.models.find((m) => m.id === state.model) || state.models[1] || state.models[0];
}

function setActiveModel(modelId) {
  if (!state.models.some((m) => m.id === modelId)) return;
  state.model = modelId;
  localStorage.setItem("ahe_model", modelId);
  renderModelPicker();
  $("#modelMenu")?.classList.add("hidden");
  $("#modelPickerBtn")?.setAttribute("aria-expanded", "false");
}

function renderModelPicker() {
  const cur = getActiveModel();
  if (!cur) return;
  if ($("#activeModelLabel")) $("#activeModelLabel").textContent = cur.label;
  if ($("#activeModelTier")) $("#activeModelTier").textContent = cur.tier.split("·")[0].trim();
  if ($("#composerNote")) {
    $("#composerNote").innerHTML = `Active model: <strong>${esc(cur.label)}</strong> (${esc(cur.tier)}) · ${esc(cur.description)}`;
  }
  const menu = $("#modelMenu");
  if (!menu) return;
  menu.innerHTML = state.models
    .map(
      (m) => `
      <button class="model-option ${m.id === cur.id ? "active" : ""}" role="option" aria-selected="${m.id === cur.id}" data-model="${esc(m.id)}" type="button">
        <div>
          <strong>${esc(m.label)} <span class="muted small">· ${esc(m.tier)}</span></strong>
          <small>${esc(m.description)}</small>
        </div>
        <span class="model-check">${m.id === cur.id ? "✓" : ""}</span>
      </button>`
    )
    .join("");
  $$("#modelMenu .model-option").forEach((btn) =>
    btn.addEventListener("click", () => setActiveModel(btn.dataset.model))
  );
}

async function loadModels() {
  try {
    const data = await apiJson("/api/models");
    if (Array.isArray(data.models) && data.models.length) {
      state.models = data.models;
      if (!state.models.some((m) => m.id === state.model)) {
        state.model = data.default || "gslv";
      }
    }
  } catch (_e) {
    // Keep defaults if offline during initial load.
  }
  renderModelPicker();
}

function renderMarkdown(md) {
  let text = esc(md || "");
  // Fenced code blocks
  const blocks = [];
  text = text.replace(/```([\w-]*)\n([\s\S]*?)```/g, (_, _lang, code) => {
    const idx = blocks.length;
    blocks.push(`<pre><code>${code.trimEnd()}</code></pre>`);
    return `@@CODEBLOCK_${idx}@@`;
  });
  // Inline formatting
  text = text.replace(/`([^`\n]+)`/g, "<code>$1</code>");
  text = text.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
  text = text.replace(/\*([^*\n]+)\*/g, "<em>$1</em>");

  const lines = text.split("\n");
  const out = [];
  let inUl = false;
  let inOl = false;
  let inBq = false;
  const closeLists = () => {
    if (inUl) { out.push("</ul>"); inUl = false; }
    if (inOl) { out.push("</ol>"); inOl = false; }
    if (inBq) { out.push("</blockquote>"); inBq = false; }
  };

  for (const raw of lines) {
    const line = raw.trimEnd();
    const blockMatch = line.match(/^@@CODEBLOCK_(\d+)@@$/);
    if (blockMatch) {
      closeLists();
      out.push(blocks[Number(blockMatch[1])]);
      continue;
    }
    if (/^>\s?/.test(line)) {
      if (inUl || inOl) closeLists();
      if (!inBq) { out.push("<blockquote>"); inBq = true; }
      out.push(`<p>${line.replace(/^>\s?/, "")}</p>`);
      continue;
    }
    if (/^[-*]\s+/.test(line)) {
      if (inOl || inBq) closeLists();
      if (!inUl) { out.push("<ul>"); inUl = true; }
      out.push(`<li>${line.replace(/^[-*]\s+/, "")}</li>`);
      continue;
    }
    if (/^\d+\.\s+/.test(line)) {
      if (inUl || inBq) closeLists();
      if (!inOl) { out.push("<ol>"); inOl = true; }
      out.push(`<li>${line.replace(/^\d+\.\s+/, "")}</li>`);
      continue;
    }
    if (!line.trim()) {
      closeLists();
      continue;
    }
    closeLists();
    out.push(`<p>${line}</p>`);
  }
  closeLists();
  return out.join("");
}

function formatDuration(ms) {
  if (typeof ms !== "number" || Number.isNaN(ms)) return "";
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${Math.round(ms)} ms`;
}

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

/* ================= ANTIGRAVITY MOVING DOTS BACKGROUND ================= */
function initAntigravityDots() {
  const canvas = $("#dotsCanvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let width = 0;
  let height = 0;
  let mouse = { x: -9999, y: -9999 };

  const dots = [];
  const DOT_COUNT = 78;
  const COLORS = ["rgba(17, 75, 58, 0.55)", "rgba(42, 111, 89, 0.42)", "rgba(125, 150, 138, 0.40)"];

  function resize() {
    width = canvas.width = window.innerWidth;
    height = canvas.height = window.innerHeight;
  }
  resize();
  window.addEventListener("resize", resize);

  window.addEventListener("mousemove", (e) => {
    mouse.x = e.clientX;
    mouse.y = e.clientY;
  });
  window.addEventListener("mouseleave", () => {
    mouse.x = -9999;
    mouse.y = -9999;
  });

  for (let i = 0; i < DOT_COUNT; i++) {
    dots.push({
      x: Math.random() * width,
      y: Math.random() * height,
      r: 1.8 + Math.random() * 2.6,
      vx: (Math.random() - 0.5) * 0.32,
      vy: -0.18 - Math.random() * 0.36, // subtle antigravity upward drift
      color: COLORS[i % COLORS.length],
    });
  }

  function frame() {
    if ($("#loginScreen").classList.contains("hidden")) {
      requestAnimationFrame(frame);
      return;
    }
    ctx.clearRect(0, 0, width, height);

    for (let i = 0; i < dots.length; i++) {
      const d = dots[i];
      if (!reduced) {
        const dx = d.x - mouse.x;
        const dy = d.y - mouse.y;
        const dist = Math.hypot(dx, dy);
        if (dist < 130 && dist > 0.1) {
          const force = (130 - dist) / 130;
          d.x += (dx / dist) * force * 1.6;
          d.y += (dy / dist) * force * 1.6;
        }
        d.x += d.vx;
        d.y += d.vy;
        if (d.y < -12) {
          d.y = height + 12;
          d.x = Math.random() * width;
        }
        if (d.x < -12) d.x = width + 12;
        if (d.x > width + 12) d.x = -12;
      }

      ctx.beginPath();
      ctx.arc(d.x, d.y, d.r, 0, Math.PI * 2);
      ctx.fillStyle = d.color;
      ctx.fill();

      for (let j = i + 1; j < dots.length; j++) {
        const o = dots[j];
        const dist = Math.hypot(d.x - o.x, d.y - o.y);
        if (dist < 110) {
          ctx.beginPath();
          ctx.moveTo(d.x, d.y);
          ctx.lineTo(o.x, o.y);
          ctx.strokeStyle = `rgba(17, 75, 58, ${((1 - dist / 110) * 0.10).toFixed(3)})`;
          ctx.lineWidth = 1;
          ctx.stroke();
        }
      }
    }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}

function getInitials(name) {
  const parts = String(name || "").trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "U";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function handleLogin(role) {
  const input = $("#loginNameInput");
  const err = $("#loginError");
  const name = (input?.value || "").trim().replace(/\s+/g, " ");
  if (!name) {
    err?.classList.remove("hidden");
    input?.focus();
    return;
  }
  err?.classList.add("hidden");
  applyRole(role, name);
}

/* ================= ROLE & NAVIGATION ================= */
function applyRole(role, nameOverride) {
  state.role = role;
  if (!role) {
    localStorage.removeItem("ahe_role");
    localStorage.removeItem("ahe_user_name");
    state.userName = "";
    if ($("#loginNameInput")) $("#loginNameInput").value = "";
    $("#loginError")?.classList.add("hidden");
    $("#loginScreen").classList.remove("hidden");
    $("#appShell").classList.add("hidden");
    return;
  }
  if (typeof nameOverride === "string" && nameOverride.trim()) {
    state.userName = nameOverride.trim();
    localStorage.setItem("ahe_user_name", state.userName);
  }
  const displayName = state.userName || (role === "developer" ? "Developer" : "User");
  localStorage.setItem("ahe_role", role);
  const isDev = role === "developer";
  $("#loginScreen").classList.add("hidden");
  $("#appShell").classList.remove("hidden");

  $$(".dev-only").forEach((el) => el.classList.toggle("hidden", !isDev));
  $$(".user-only").forEach((el) => el.classList.toggle("hidden", isDev));
  $("#roleAvatar").textContent = getInitials(displayName);
  $("#roleAvatar").classList.toggle("dev", isDev);
  $("#roleName").textContent = displayName;
  $("#roleDesc").textContent = isDev ? "Developer Studio" : "User Account";
  $("#topbarRole").textContent = isDev ? `${displayName} · Dev` : displayName;

  if (!state.overview) loadOverview();
  renderModelPicker();

  if (isDev) {
    // Developer login: studio labs ONLY (no chatbot).
    switchTab("overview");
  } else {
    // User login: ChatGPT-style chatbot ONLY.
    if (!state.activeThreadId) createNewThread();
    renderMessages();
    switchTab("chat");
  }
}

function switchTab(tab) {
  // Enforce strict role separation.
  if (state.role === "developer" && tab === "chat") tab = "overview";
  if (state.role === "user") tab = "chat";

  const titles = {
    chat: "Assistant",
    overview: "Overview & Roadmap",
    race: "Harness Race (M4)",
    orchestration: "Multi-Agent Lab (M5)",
    evaluation: "Evaluation & CI (M6)",
    observability: "Observability (M7)",
    capstone: "Capstone, MCP & A2A (M8)",
  };
  $$("#devNav .nav-item").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  $$(".view").forEach((v) => v.classList.toggle("active", v.id === `tab-${tab}`));
  $("#topbarTitle").textContent = titles[tab] || "Agent Harness";
}

function renderSuggestions() {
  const grid = $("#suggestionGrid");
  if (!grid) return;
  grid.innerHTML = SUGGESTIONS
    .map(
      ([title, text]) => `
      <button class="suggestion" type="button" data-prompt="${esc(text)}">
        <strong>${esc(title)}</strong>
        <span>${esc(text)}</span>
      </button>`
    )
    .join("");
  $$("#suggestionGrid .suggestion").forEach((btn) =>
    btn.addEventListener("click", () => {
      $("#chatInput").value = btn.dataset.prompt;
      submitChat();
    })
  );
}

/* ================= CHAT THREADS ================= */
function createNewThread() {
  const id = `t-${Date.now()}`;
  state.threads.unshift({ id, title: "New conversation", messages: [] });
  state.activeThreadId = id;
  renderHistory();
  renderMessages();
  switchTab("chat");
}

function getActiveThread() {
  return state.threads.find((t) => t.id === state.activeThreadId) || null;
}

function renderHistory() {
  $("#chatHistory").innerHTML = state.threads
    .map(
      (t) =>
        `<button class="history-item ${t.id === state.activeThreadId ? "active" : ""}" data-tid="${t.id}" type="button">${esc(t.title)}</button>`
    )
    .join("");
  $$("#chatHistory .history-item").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.activeThreadId = btn.dataset.tid;
      renderHistory();
      renderMessages();
      switchTab("chat");
    })
  );
}

function renderWaterfallHtml(trace) {
  if (!trace || !trace.spans || !trace.spans.length) return "";
  const maxEnd = Math.max(trace.total_duration_ms || 1, 1);
  const rows = trace.spans
    .map((s) => {
      const left = Math.min((s.start_ms / maxEnd) * 100, 96);
      const width = Math.max((s.duration_ms / maxEnd) * 100, 2);
      return `
        <div class="wf-row">
          <div class="wf-label" title="${esc(s.name)}">${esc(s.name)}</div>
          <div class="wf-track"><div class="wf-bar ${esc(s.kind)}" style="left:${left.toFixed(1)}%;width:${Math.min(width, 100 - left).toFixed(1)}%"></div></div>
          <div class="wf-dur">${s.duration_ms.toFixed(1)} ms</div>
        </div>`;
    })
    .join("");
  return `<div class="waterfall">${rows}</div>`;
}

function renderMessages() {
  const thread = getActiveThread();
  const stream = $("#chatStream");
  if (!thread || !thread.messages.length) {
    const firstName = state.userName ? state.userName.split(/\s+/)[0] : "";
    stream.innerHTML = `
      <div class="chat-empty" id="chatEmpty">
        <img class="empty-logo" src="/web/logo.svg" alt="Agent Harness Engineering" />
        <h2 id="welcomeHeading">${firstName ? `Hi ${esc(firstName)}, how can I help you today?` : "How can I help you today?"}</h2>
        <p class="muted" id="welcomeSub">Choose <strong>PSLV</strong> (fast), <strong>GSLV</strong> (math/DSA/CS), or <strong>GSLV Turbo</strong> (deep reasoning) from the top bar.</p>
        <div class="suggestion-grid" id="suggestionGrid"></div>
      </div>`;
    renderSuggestions();
    return;
  }

  stream.innerHTML = thread.messages
    .map((m) => {
      if (m.sender === "user") {
        return `<div class="msg-row user"><div class="user-bubble">${esc(m.text)}</div></div>`;
      }
      if (m.thinking) {
        const cur = getActiveModel();
        const label = cur && cur.id === "gslv-turbo" ? `${cur.label} is reasoning deeply…` : `${cur ? cur.label : "Assistant"} is thinking…`;
        return `
        <div class="msg-row assistant">
          <img class="assistant-logo" src="/web/logo.svg" alt="Assistant" />
          <div class="assistant-body">
            <div class="typing-dots"><i></i><i></i><i></i><span>${esc(label)}</span></div>
          </div>
        </div>`;
      }
      const chips = (m.tools_used || []).map((t) => `<span class="meta-chip">${esc(t)}</span>`).join("");
      const modelChip = m.model_label ? `<span class="model-chip">${esc(m.model_label)}</span>` : "";
      const timeChip = m.response_time_ms !== undefined ? `<span class="time-chip">⏱ ${esc(formatDuration(m.response_time_ms))}</span>` : "";
      return `
        <div class="msg-row assistant">
          <img class="assistant-logo" src="/web/logo.svg" alt="Assistant" />
          <div class="assistant-body">
            <div class="assistant-text">${renderMarkdown(m.text)}</div>
            ${modelChip || chips || timeChip ? `<div class="meta-row">${modelChip}${chips}${timeChip}</div>` : ""}
          </div>
        </div>`;
    })
    .join("");
  stream.scrollTop = stream.scrollHeight;
}

async function submitChat() {
  const input = $("#chatInput");
  const text = input.value.trim();
  if (!text) return;
  let thread = getActiveThread();
  if (!thread) {
    createNewThread();
    thread = getActiveThread();
  }
  const priorHistory = thread.messages
    .filter((m) => !m.thinking)
    .slice(-12)
    .map((m) => ({ sender: m.sender, text: m.text }));

  if (!thread.messages.length) {
    thread.title = text.slice(0, 34) + (text.length > 34 ? "…" : "");
    renderHistory();
  }
  thread.messages.push({ sender: "user", text });
  thread.messages.push({ sender: "assistant", thinking: true, text: "" });
  input.value = "";
  input.style.height = "auto";
  renderMessages();

  const btn = $("#sendBtn");
  btn.disabled = true;
  const tStart = performance.now();
  try {
    const res = await apiJson("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        message: text,
        model: state.model,
        user_name: state.userName || undefined,
        history: priorHistory,
        live: true,
      }),
    });
    const clientMs = performance.now() - tStart;
    thread.messages.pop();
    thread.messages.push({
      sender: "assistant",
      text: res.answer || res.error || "Sorry, I couldn't generate a response. Please try again.",
      model_label: res.model_label || getActiveModel().label,
      tools_used: res.tools_used || [],
      response_time_ms: res.response_time_ms ?? clientMs,
    });
    renderMessages();
  } catch (err) {
    thread.messages.pop();
    thread.messages.push({
      sender: "assistant",
      text: `**Connection error:** Could not reach the assistant server (\`${err.message}\`). Please make sure the server is running.`,
      response_time_ms: performance.now() - tStart,
    });
    renderMessages();
  } finally {
    btn.disabled = false;
  }
}

/* ================= DEVELOPER DATA & LABS ================= */
function renderMetrics(pairs) {
  return `<div class="kpi-grid">${pairs
    .map(([lbl, val, cls = ""]) => `<div class="kpi ${cls}"><div class="lbl">${esc(lbl)}</div><div class="val">${esc(val)}</div></div>`)
    .join("")}</div>`;
}

async function loadOverview() {
  const data = await apiJson("/api/overview");
  state.overview = data;
  $("#modeLabel").textContent = data.live_configured ? `Live: ${data.provider}` : "Local Demo Mode";

  $("#overviewKpis").innerHTML = [
    ["Modules", `${data.modules.length} / ${data.modules.length}`, "green"],
    ["Assistant Models", (data.assistant_models || []).length || 3, "green"],
    ["MCP Tools", data.mcp_tools.length, ""],
    ["Skills", data.skills.length, ""],
    ["Memory Entries", data.memory.length, ""],
    ["A2A Skills", data.a2a_card.skills.length, ""],
  ]
    .map(([lbl, val, cls]) => `<div class="kpi ${cls}"><div class="lbl">${lbl}</div><div class="val">${val}</div></div>`)
    .join("");

  if ($("#overviewModels")) {
    const models = data.assistant_models || state.models;
    $("#overviewModels").innerHTML = models
      .map(
        (m) => `
        <div class="card" style="margin-bottom:0">
          <div class="mod-top">
            <span class="mod-id">${esc(m.label)}</span>
            <span class="status-tag pass">${esc(m.tier)}</span>
          </div>
          <p class="muted small">${esc(m.description)}</p>
        </div>`
      )
      .join("");
  }

  $("#moduleGrid").innerHTML = data.modules
    .map(
      (m) => `
      <div class="card" style="margin-bottom:0">
        <div class="mod-top">
          <span class="mod-id">${esc(m.id)}</span>
          <span class="status-tag pass">complete</span>
        </div>
        <div class="mod-title">${esc(m.title)}</div>
        <p class="muted small">${esc(m.focus)}</p>
        <div class="mod-file">${esc(m.file)}</div>
      </div>`
    )
    .join("");

  $("#skillsList").innerHTML =
    data.skills
      .map(
        (s) => `
        <div class="card" style="background:var(--bg-soft);margin-bottom:8px;padding:12px">
          <strong>${esc(s.name)}</strong>
          <p class="muted small">${esc(s.description)}</p>
          <div class="mod-file">${esc(s.path)} ${s.scripts.length ? `· ${esc(s.scripts.join(", "))}` : ""}</div>
        </div>`
      )
      .join("") || `<p class="muted">No skills found.</p>`;

  $("#memoryList").innerHTML =
    data.memory
      .map(
        (m) => `
        <div style="margin-bottom:10px">
          <div class="mod-file" style="margin-top:0;margin-bottom:4px">${esc(m.file)}</div>
          <pre class="code-box" style="margin-top:0">${esc(m.content)}</pre>
        </div>`
      )
      .join("") || `<p class="muted">No memory files found.</p>`;

  $("#toolSelect").innerHTML = data.mcp_tools.map((t) => `<option value="${esc(t.name)}">${esc(t.name)}</option>`).join("");
  if (data.mcp_tools.length) {
    $("#toolArgs").value = JSON.stringify(state.toolDefaults[data.mcp_tools[0].name] || {}, null, 2);
  }

  if (data.recordings.length) {
    $("#raceSelect").innerHTML = data.recordings.map((r) => `<option value="${esc(r.name)}">${esc(r.name)} (${esc(r.persona)})</option>`).join("");
    await loadRace(data.recordings[0].name);
  }
}

async function loadRace(name) {
  const data = await apiJson(`/api/race/summary/${encodeURIComponent(name)}`);
  if (data.error) return;
  const sideCard = (key, title) => {
    const s = data.sides[key];
    const files = (s.files || [])
      .map((f) => (s.workspace ? `<a class="dl-link" href="/out/${encodeURIComponent(s.workspace)}/${encodeURIComponent(f)}" target="_blank">${esc(f)}</a>` : `<span class="chip">${esc(f)}</span>`))
      .join("");
    const tl = (s.timeline || []).slice(0, 12).map((e) => `<tr><td class="muted"><code>${e.t}s</code></td><td><code>${esc(e.type)}</code></td><td>${esc(String(e.label || "").slice(0, 56))}</td></tr>`).join("");
    return `
      <div class="card">
        <h3>${title} <span class="status-tag ${s.submitted ? "pass" : "warn"}">${s.submitted ? "submitted" : "partial"}</span></h3>
        <div class="chip-row">
          <span class="chip">time: ${s.seconds}s</span>
          <span class="chip">tools: ${s.tool_call_count}</span>
          <span class="chip">skills: ${s.skills_events.length}</span>
          <span class="chip">compactions: ${s.compactions}</span>
          <span class="chip">speakers: ${s.researched.length}</span>
        </div>
        ${files ? `<div style="margin:6px 0">${files}</div>` : ""}
        <table><thead><tr><th>t</th><th>Event</th><th>Detail</th></tr></thead><tbody>${tl}</tbody></table>
      </div>`;
  };
  $("#raceContent").innerHTML = sideCard("baseline", "Plain Agent") + sideCard("harness", "Agent Harness");
}

async function runOrchestration() {
  const pattern = $("#orchPattern").value;
  const prompt = $("#orchInput").value.trim();
  const approved = $("#hitlApproved").value === "true";
  const btn = $("#runOrchBtn");
  btn.disabled = true;
  try {
    const res = await apiJson(`/api/orchestration/${encodeURIComponent(pattern)}`, {
      method: "POST",
      body: JSON.stringify({ prompt, approved }),
    });
    const steps = (res.steps || []).map((st) => `<div class="step-item"><div class="step-who">${esc(st.agent)}</div><p class="step-text">${esc(st.text)}</p></div>`).join("");
    $("#orchResult").innerHTML = `
      <div class="card">
        <h3><code>${esc(res.pattern)}</code> <span class="status-tag pass">${esc(res.final_state)}</span></h3>
        ${res.routed_to ? `<p class="muted small">Routed to specialist: <strong>${esc(res.routed_to)}</strong></p>` : ""}
        ${res.checkpoints_saved !== undefined ? `<p class="muted small">Checkpoints saved: <strong>${res.checkpoints_saved}</strong></p>` : ""}
        ${steps}
      </div>
      <div class="card"><h3>Trace Waterfall</h3>${renderWaterfallHtml(res.trace)}</div>`;
  } finally {
    btn.disabled = false;
  }
}

async function runEval() {
  const btn = $("#runEvalBtn");
  btn.disabled = true;
  try {
    const res = await apiJson("/api/eval", {
      method: "POST",
      body: JSON.stringify({ include_extended: $("#evalExtended").checked }),
    });
    const g = res.golden;
    const b = res.comparison.before_vague;
    const a = res.comparison.after_improved;
    const checkRows = Object.entries(g.per_evaluator)
      .map(([k, v]) => `<tr><td><code>${esc(k)}</code></td><td>${v.passed}</td><td>${v.failed}</td><td><span class="status-tag ${v.failed === 0 ? "pass" : "fail"}">${v.failed === 0 ? "PASS" : "FAIL"}</span></td></tr>`)
      .join("");
    const caseRows = g.items
      .map((it) => `<tr><td>${esc(it.query)}</td><td><span class="status-tag ${it.status === "pass" ? "pass" : "fail"}">${esc(it.status)}</span></td><td class="muted small">${it.scores.map((s) => `${esc(s.name)}=${s.passed ? "PASS" : "FAIL"}`).join(" · ")}</td></tr>`)
      .join("");
    $("#evalResult").innerHTML = `
      ${renderMetrics([
        ["CI Quality Gate", res.ci_gate_passed ? "PASSED" : "FAILED", res.ci_gate_passed ? "green" : "fail"],
        ["Golden Set", `${g.passed} / ${g.total}`, "green"],
        ["Naive Overlap", `${res.naive_overlap.passed} / ${res.naive_overlap.total}`, ""],
        ["BEFORE (vague)", `${b.passed} / ${b.total}`, "fail"],
        ["AFTER (improved)", `${a.passed} / ${a.total}`, "green"],
      ])}
      <div class="two-col">
        <div class="card"><h3>Per-Check Breakdown</h3><table><thead><tr><th>Evaluator</th><th>Pass</th><th>Fail</th><th>Status</th></tr></thead><tbody>${checkRows}</tbody></table></div>
        <div class="card"><h3>Refusal Case (CR-9999)</h3>${res.refusal_case ? `<p class="small"><span class="status-tag pass">${esc(res.refusal_case.status)}</span> ${esc(res.refusal_case.query)}</p><div class="step-item"><p class="step-text">${esc(res.refusal_case.response)}</p></div>` : ""}</div>
      </div>
      <div class="card"><h3>Golden Cases (${res.cases_count} total · ${esc(res.policy_id)})</h3><table><thead><tr><th>Customer Query</th><th>Status</th><th>Checks</th></tr></thead><tbody>${caseRows}</tbody></table></div>`;
  } finally {
    btn.disabled = false;
  }
}

async function runGuard() {
  const btn = $("#runGuardBtn");
  btn.disabled = true;
  try {
    const res = await apiJson("/api/observability/guard", {
      method: "POST",
      body: JSON.stringify({ message: $("#guardInput").value.trim(), guard_mode: $("#guardMode").value }),
    });
    const ev = (res.guard_events || [])[0] || {};
    const cls = ev.action === "blocked" ? "fail" : ev.action === "redacted" ? "warn" : "pass";
    $("#guardResult").innerHTML = `
      <div class="card">
        <h3>Guardrail Result <span class="status-tag ${cls}">${esc(ev.action || "passed")}</span></h3>
        <div class="chip-row">
          <span class="chip">mode: ${esc(res.guard_mode)}</span>
          <span class="chip">findings: ${esc((ev.findings || []).join(", ") || "none")}</span>
          <span class="chip">tokens: ${res.usage.total_tokens}</span>
          <span class="chip">est_cost: $${res.usage.estimated_cost_usd.toFixed(5)}</span>
        </div>
        <div class="step-item"><div class="step-who">sanitized_input</div><p class="step-text">${esc(ev.sanitized_preview)}</p></div>
        <div class="step-item"><div class="step-who">agent_output</div><p class="step-text">${esc(res.output)}</p></div>
      </div>
      <div class="card"><h3>Trace Waterfall</h3>${renderWaterfallHtml(res.trace)}</div>`;
  } finally {
    btn.disabled = false;
  }
}

async function runCapstone() {
  const btn = $("#runCapstoneBtn");
  btn.disabled = true;
  try {
    const res = await apiJson("/api/capstone", {
      method: "POST",
      body: JSON.stringify({ query: $("#capstoneInput").value.trim() }),
    });
    $("#capstoneResult").innerHTML = `
      <div class="chip-row" style="margin-top:12px">
        <span class="status-tag pass">GATE: ${esc(res.quality_gate.status)} (${res.quality_gate.passed}/${res.quality_gate.total})</span>
        <span class="chip">tokens: ${res.usage.total_tokens}</span>
        <span class="chip">est_cost: $${res.usage.estimated_cost_usd.toFixed(5)}</span>
      </div>
      <div class="step-item"><div class="step-who">${esc(res.agent)}</div><p class="step-text">${esc(res.answer)}</p></div>
      <div style="margin-top:12px">${renderWaterfallHtml(res.trace)}</div>`;
  } finally {
    btn.disabled = false;
  }
}

async function runA2a() {
  const res = await apiJson("/a2a", {
    method: "POST",
    body: JSON.stringify({
      jsonrpc: "2.0",
      id: Date.now(),
      method: "message/send",
      params: { message: { role: "user", parts: [{ kind: "text", text: $("#a2aInput").value.trim() }] } },
    }),
  });
  $("#a2aResult").textContent = JSON.stringify(res, null, 2);
}

async function runTool() {
  let args = {};
  try {
    args = JSON.parse($("#toolArgs").value || "{}");
  } catch (e) {
    $("#toolResult").textContent = `Invalid JSON: ${e.message}`;
    return;
  }
  const res = await apiJson("/api/tools/run", {
    method: "POST",
    body: JSON.stringify({ name: $("#toolSelect").value, args }),
  });
  $("#toolResult").textContent = res.error ? `Error: ${res.error}` : String(res.output);
}

/* ================= EVENT BINDINGS ================= */
$("#loginUserBtn").addEventListener("click", () => handleLogin("user"));
$("#loginDevBtn").addEventListener("click", () => handleLogin("developer"));
$("#loginNameInput")?.addEventListener("input", () => $("#loginError")?.classList.add("hidden"));
$("#loginNameInput")?.addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    handleLogin("user");
  }
});
$("#signOutBtn").addEventListener("click", () => applyRole(null));
$("#switchRoleBtn").addEventListener("click", () => applyRole(state.role === "developer" ? "user" : "developer", state.userName));
$("#sidebarToggle").addEventListener("click", () => $("#sidebar").classList.toggle("collapsed"));
$("#newChatBtn").addEventListener("click", createNewThread);

$$("#devNav .nav-item").forEach((btn) => btn.addEventListener("click", () => switchTab(btn.dataset.tab)));

$("#chatForm").addEventListener("submit", (e) => {
  e.preventDefault();
  submitChat();
});
$("#chatInput").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    submitChat();
  }
});
$("#chatInput").addEventListener("input", (e) => {
  e.target.style.height = "auto";
  e.target.style.height = Math.min(e.target.scrollHeight, 160) + "px";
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

$("#modelPickerBtn")?.addEventListener("click", (e) => {
  e.stopPropagation();
  const menu = $("#modelMenu");
  const opening = menu.classList.contains("hidden");
  menu.classList.toggle("hidden", !opening);
  $("#modelPickerBtn").setAttribute("aria-expanded", String(opening));
});
document.addEventListener("click", (e) => {
  if (!$("#modelPicker")?.contains(e.target)) {
    $("#modelMenu")?.classList.add("hidden");
    $("#modelPickerBtn")?.setAttribute("aria-expanded", "false");
  }
});

initAntigravityDots();
loadModels();
if (state.role && state.userName) {
  applyRole(state.role, state.userName);
} else if (state.role) {
  applyRole(null);
}
