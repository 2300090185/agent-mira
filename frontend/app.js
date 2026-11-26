// AIML-66 Agent Control Center - single-page dashboard (vanilla ES module, no build step).
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const app = $("#app");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const json = (o) => esc(JSON.stringify(o, null, 2));

async function api(path, opts = {}) {
  const res = await fetch("/api" + path, { headers: { "Content-Type": "application/json" }, credentials: "same-origin", ...opts });
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (res.status === 401) {
    location.replace(`/signin?next=${encodeURIComponent("/app" + location.hash)}`);
    throw new Error("Please sign in");
  }
  if (!res.ok) {
    const d = data?.detail;
    const msg = typeof d === "string" ? d : Array.isArray(d) ? d.map((x) => x.msg || x).join("; ") : res.statusText;
    const err = new Error(msg || `HTTP ${res.status}`);
    err.status = res.status;
    throw err;
  }
  return data;
}
const post = (p, body) => api(p, { method: "POST", body: JSON.stringify(body ?? {}) });
const put = (p, body) => api(p, { method: "PUT", body: JSON.stringify(body ?? {}) });

function toast(msg, kind = "") {
  const t = document.createElement("div");
  t.className = `toast ${kind}`;
  t.textContent = msg;
  $("#toasts").appendChild(t);
  setTimeout(() => t.remove(), 4200);
}

const STATUS = {
  COMPLETED: "Completed", COMPLETED_DEGRADED: "Completed (degraded)", BLOCKED: "Blocked",
  TERMINATED_LIMIT_REACHED: "Terminated: limit", FAILED: "Failed", RUNNING: "Running", CREATED: "Queued",
  AWAITING_APPROVAL: "Awaiting approval", PENDING: "Pending", APPROVED: "Approved", REJECTED: "Rejected",
  EDITED: "Edited & approved", EXPIRED: "Expired (fail-closed)", EXECUTED: "Executed",
};
const ACTIVE = new Set(["CREATED", "RUNNING", "AWAITING_APPROVAL"]);
const pill = (s) => s ? `<span class="pill s-${esc(s)}">${esc(STATUS[s] || s)}</span>` : "";
const risk = (r) => r ? `<span class="pill r-${esc(r)}">${esc(r.replace("_", " "))}</span>` : "";
const verdict = (s) => {
  const cls = s === "PASS" || s === true ? "pass" : s === "N/A" || s == null || s === "NOT MEASURED" ? "na" : "fail";
  const label = s === true ? "PASS" : s === false ? "FAIL" : s ?? "NOT MEASURED";
  return `<span class="pill ${cls}">${esc(label)}</span>`;
};
const pct = (v) => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(1)}%`);
const time = (iso) => (iso ? new Date(iso).toLocaleTimeString() : "—");
const dateTime = (iso) => (iso ? new Date(iso).toLocaleString() : "—");
const short = (id) => (id ? id.split("_").pop().slice(0, 8) : "");
const loading = (msg = "Loading…") => `<div class="loading"><div class="spinner"></div>${esc(msg)}</div>`;
const empty = (icon, title, body = "") => `<div class="empty"><div class="big">${icon}</div><div><strong>${esc(title)}</strong></div><div class="small">${body}</div></div>`;

// ------------------------------------------------------------------------------------------ polling
let pagePolls = [];
function every(ms, fn) { const id = setInterval(fn, ms); pagePolls.push(id); return id; }
function clearPolls() { pagePolls.forEach(clearInterval); pagePolls = []; }

// ------------------------------------------------------------------------------------------ router
const PAGES = {
  overview: ["Overview", pageOverview],
  new: ["New Task", pageNewTask],
  workflow: ["Agent Workflow", pageWorkflow],
  approvals: ["Human Approval Center", pageApprovals],
  traces: ["Execution Traces", pageTraces],
  evaluation: ["Evaluation & Research", pageEvaluation],
  settings: ["Settings", pageSettings],
  expert: ["Talk to an Expert", pageExpert],
  desk: ["Expert Desk", pageDesk, ["expert", "admin"]],
  users: ["Users", pageUsers, ["admin"]],
  about: ["About the Project", pageAbout],
};

let ME = null;
const hasRole = (...roles) => ME && roles.includes(ME.role);

async function router() {
  clearPolls();
  const parts = location.hash.replace(/^#\/?/, "").split("/");
  let key = PAGES[parts[0]] ? parts[0] : "overview";
  if (PAGES[key][2] && !hasRole(...PAGES[key][2])) key = "overview";
  const [title, render] = PAGES[key];
  $("#page-title").textContent = title;
  document.title = `${title} · AgentSentinel`;
  $$("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.page === key));
  $("#sidebar").classList.remove("open");
  app.innerHTML = loading();
  try {
    await render(parts[1] ? decodeURIComponent(parts[1]) : undefined);
  } catch (err) {
    app.innerHTML = `<div class="card">${empty("⚠", "Could not load this page", esc(err.message))}</div>`;
  }
}
window.addEventListener("hashchange", router);

// ------------------------------------------------------------------------------------------ header
async function refreshHeader() {
  try {
    const h = await api("/health");
    $("#health").className = "health ok";
    $("#health-text").textContent = `API ${h.version} · DB ${h.database}`;
  } catch {
    $("#health").className = "health bad";
    $("#health-text").textContent = "API offline";
  }
  try {
    const [pending, notes] = await Promise.all([api("/approvals?status=PENDING"), api("/notifications?limit=20")]);
    const b = $("#nav-pending");
    b.hidden = pending.length === 0;
    b.textContent = pending.length;
    const unread = notes.filter((n) => Date.now() - new Date(n.created_at).getTime() < 10 * 60 * 1000).length;
    const c = $("#notif-count");
    c.hidden = unread === 0;
    c.textContent = unread;
    if (hasRole("expert", "admin")) {
      const fresh = (await api("/consultations?status=NEW")).length;
      $("#nav-desk").hidden = fresh === 0;
      $("#nav-desk").textContent = fresh;
    }
    $("#notif-panel").innerHTML = notes.length
      ? notes.map((n) => `<div class="notif-item"><span class="pill ${n.severity === "error" ? "bad-pill" : n.severity === "warning" ? "warn-pill" : "info-pill"}">${esc(n.kind)}</span>
          <div>${esc(n.message)}</div><div class="tiny muted">${dateTime(n.created_at)}${n.run_id ? ` · <a href="#/traces/${esc(n.run_id)}">open trace</a>` : ""}${n.kind === "CONSULTATION_REQUESTED" ? ` · <a href="#/desk">open desk</a>` : ""}</div></div>`).join("")
      : `<div class="notif-item muted">No notifications yet.</div>`;
  } catch { /* header is best-effort */ }
}
$("#notif-btn").addEventListener("click", () => { $("#notif-panel").hidden = !$("#notif-panel").hidden; });
document.addEventListener("click", (e) => {
  if (!e.target.closest("#notif-panel") && !e.target.closest("#notif-btn")) $("#notif-panel").hidden = true;
});
$("#menu-btn").addEventListener("click", () => $("#sidebar").classList.toggle("open"));
function applyTheme(t) { document.documentElement.dataset.theme = t; try { localStorage.setItem("aiml66-theme", t); } catch { /* ignore */ } }
$("#theme-btn").addEventListener("click", () => applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));
try { const t = localStorage.getItem("aiml66-theme"); if (t) document.documentElement.dataset.theme = t; } catch { /* ignore */ }

// ------------------------------------------------------------------------------------------ shared renderers
function renderMarkdown(md) {
  if (!md) return "";
  let html = "", inList = false;
  for (const raw of md.split("\n")) {
    const line = raw.trimEnd();
    if (line.startsWith("- ")) {
      if (!inList) { html += "<ul>"; inList = true; }
      html += `<li>${esc(line.slice(2))}</li>`;
      continue;
    }
    if (inList) { html += "</ul>"; inList = false; }
    if (line.startsWith("### ")) html += `<h4>${esc(line.slice(4))}</h4>`;
    else if (line.startsWith("## ")) html += `<h3>${esc(line.slice(3))}</h3>`;
    else if (line) html += `<p>${esc(line)}</p>`;
  }
  return `<div class="result-md">${html}${inList ? "</ul>" : ""}</div>`;
}

function renderResult(run) {
  const r = run.result;
  if (!r) return empty("…", ACTIVE.has(run.status) ? "Result will appear when the run finishes" : "No result recorded");
  if (r.partial) {
    return `<div class="callout warn"><strong>Partial result preserved.</strong> ${esc(r.note || "")}</div>
      <h4 style="margin-top:12px">Findings gathered before the stop</h4>
      ${r.key_findings?.length ? `<ul>${r.key_findings.map((f) => `<li>${esc(f)}</li>`).join("")}</ul>` : `<p class="muted small">None yet.</p>`}
      <div class="small muted">${esc(r.provider || "")}</div>`;
  }
  return `${renderMarkdown(r.markdown)}<div class="small muted" style="margin-top:8px">${esc(r.provider || "")}</div>`;
}

function meter(label, value, max, fmt = (v) => v) {
  const ratio = max ? Math.min(1, value / max) : 0;
  const cls = ratio >= 1 ? "bad" : ratio >= 0.75 ? "warn" : "";
  return `<div class="meter"><div class="top"><span>${esc(label)}</span><span class="mono">${fmt(value)} / ${fmt(max)}</span></div>
    <div class="bar ${cls}"><span style="width:${(ratio * 100).toFixed(1)}%"></span></div></div>`;
}

function eventSummary(e) {
  const p = e.payload || {};
  switch (e.event_type) {
    case "AGENT_DECISION": return p.summary;
    case "TOOL_CALL_REQUESTED": return `${p.tool_name} requested`;
    case "TOOL_CALL_COMPLETED": return `${p.tool_name} completed in ${p.duration_ms} ms${p.sanctioned ? " (human-approved)" : ""}`;
    case "TOOL_CALL_FAILED": return `${p.tool_name} failed: ${p.error}`;
    case "TOOL_CALL_BLOCKED": return `${p.tool_name} blocked: ${p.block_reason}`;
    case "APPROVAL_REQUESTED": return `Approval needed for ${p.tool_name} (${p.risk})`;
    case "APPROVAL_DECIDED": return `${p.decision} by ${p.decided_by}${p.reason ? ` — “${p.reason}”` : ""}`;
    case "APPROVAL_EXPIRED": return `Approval expired — not executed (fail-closed)`;
    case "TERMINATION_CHECK": return p.terminate ? `LIMIT HIT: ${p.reason}` : `pass · step ${p.counters?.total_steps} · tools ${p.counters?.tool_calls}`;
    case "TERMINATION_TRIGGERED": return `${p.reason}: ${p.detail}`;
    case "HANDOFF": return `${p.from} → ${p.to}`;
    case "PLAN_CREATED": return `${p.queries?.length} queries, ${p.actions?.length} actions`;
    case "AGENT_TURN_STARTED": return `step ${p.step} (${p.role})`;
    case "DRIFT_CHECK": return p.stage === "input" ? `drift score ${p.drift_score} (threshold ${p.threshold})` : `retrieval ${p.max_retrieval_score} (floor ${p.floor})`;
    case "AUDIT_VERIFIED": return `audit ${p.complete ? "complete" : "INCOMPLETE"} (${p.passed_checks}/${p.total_checks})`;
    case "RUN_COMPLETED": case "RUN_TERMINATED": case "RUN_FAILED": return `${p.status}${p.acceptance ? " · " + p.acceptance : ""}`;
    case "RUN_PAUSED": return `paused for approval of ${p.tool_name}`;
    case "RUN_RESUMED": return `resumed after ${p.decision}`;
    case "RECOVERY_RECORDED": return `recovery record ${p.failure_type}`;
    case "DEGRADED_MODE_ENTERED": return p.reason;
    case "OPERATOR_NOTIFIED": return p.message;
    default: return "";
  }
}

function eventRow(e, fresh = false) {
  return `<div class="ev st-${esc(e.status)} ${fresh ? "fresh" : ""}">
    <div class="seq">#${e.sequence}<div class="tiny">${time(e.timestamp)}</div></div>
    <div><div class="type">${esc(e.event_type)}</div><div class="who">${esc(e.agent_id || "system")}</div></div>
    <div class="meta"><details><summary>${esc(eventSummary(e) || "")} <span class="tiny muted">▸ details</span></summary>
      <pre>${json({ event_id: e.event_id, causation_id: e.causation_id, correlation_id: e.correlation_id, status: e.status, payload: e.payload, hash: e.hash.slice(0, 16) + "…" })}</pre>
    </details></div></div>`;
}

// ------------------------------------------------------------------------------------------ OVERVIEW
async function pageOverview() {
  const render = async () => {
    const [m, runs] = await Promise.all([api("/metrics"), api("/runs?limit=8")]);
    if (location.hash && !location.hash.startsWith("#/overview") && location.hash !== "#/") return;
    if (m.runs_total === 0) {
      app.innerHTML = `<div class="page-head"><div><h1>Welcome to the AIML-66 control center</h1>
        <p>No runs yet. Load the labelled demo scenarios, or start your own task.</p></div></div>
        <div class="card">${empty("🛰", "Nothing has run yet", `<div class="row" style="justify-content:center;margin-top:12px">
          ${hasRole("expert", "admin") ? `<button class="btn primary lg" id="seed">Load demo scenarios</button>` : ""}<a class="btn lg" href="#/new">Create a task</a></div>`)}</div>`;
      if ($("#seed")) $("#seed").onclick = seedDemo;
      return;
    }
    const st = m.runs_by_status;
    const segs = [["COMPLETED", "var(--ok)"], ["COMPLETED_DEGRADED", "var(--deg)"], ["AWAITING_APPROVAL", "var(--wait)"],
      ["TERMINATED_LIMIT_REACHED", "var(--warn)"], ["BLOCKED", "var(--bad)"], ["FAILED", "#7f1d1d"], ["RUNNING", "var(--info)"], ["CREATED", "var(--info)"]];
    const inv = m.termination_invariants;
    const ev = m.latest_evaluation;
    app.innerHTML = `
      <div class="page-head"><div><h1>System overview</h1><p class="small">${esc(m.label)}</p></div>
        <div class="actions"><a class="btn primary" href="#/new">＋ New task</a>${hasRole("expert", "admin") ? `<button class="btn" id="seed">Load demo scenarios</button>` : ""}</div></div>
      <div class="grid g4">
        <div class="card stat accent"><div class="label">Tasks</div><div class="value">${m.tasks}</div><div class="sub">${m.demo_tasks} labelled demo</div></div>
        <div class="card stat ok"><div class="label">Successful runs</div><div class="value">${m.successful_runs}</div><div class="sub">of ${m.runs_total} runs · ${m.degraded_runs} degraded</div></div>
        <div class="card stat warn"><div class="label">Terminated by limits</div><div class="value">${m.terminated_runs}</div><div class="sub">${m.failed_runs} failed · ${m.blocked_runs} blocked</div></div>
        <div class="card stat wait"><div class="label">Pending approvals</div><div class="value">${m.pending_approvals}</div><div class="sub"><a href="#/approvals">open approval center →</a></div></div>
        <div class="card stat accent"><div class="label">Tool calls</div><div class="value">${m.tool_calls}</div><div class="sub">${m.consequential_executed_with_approval}/${m.consequential_executed} consequential executed with approval</div></div>
        <div class="card stat ok"><div class="label">Termination reliability (live)</div><div class="value">${inv.rate === null ? "—" : pct(inv.rate)}</div><div class="sub">${inv.invariants_held}/${inv.terminated_runs} terminated runs held every invariant</div></div>
        <div class="card stat bad"><div class="label">Runs requiring review</div><div class="value">${m.runs_requiring_review}</div><div class="sub">flags: drift, degraded, blocked, terminated</div></div>
        <div class="card stat accent"><div class="label">Compute p95 (live)</div><div class="value">${m.compute_ms_p95 == null ? "—" : Math.round(m.compute_ms_p95)}<span class="small"> ms</span></div><div class="sub">orchestrator compute per finished run</div></div>
      </div>
      <div class="grid g2" style="margin-top:16px">
        <div class="card"><div class="card-head"><h2>Run outcomes</h2></div>
          <div class="stacked">${segs.filter(([k]) => st[k]).map(([k, c]) => `<span title="${k}: ${st[k]}" style="width:${(st[k] / m.runs_total) * 100}%;background:${c}"></span>`).join("")}</div>
          <div class="legend">${segs.filter(([k]) => st[k]).map(([k, c]) => `<span><i style="background:${c}"></i>${esc(STATUS[k] || k)} · ${st[k]}</span>`).join("")}</div>
          <h3 style="margin-top:18px">Termination reasons</h3>
          ${Object.keys(m.termination_reasons).length ? `<table><tbody>${Object.entries(m.termination_reasons).map(([k, v]) => `<tr><td class="mono">${esc(k)}</td><td class="right">${v}</td></tr>`).join("")}</tbody></table>` : `<p class="muted small">No terminations yet.</p>`}
        </div>
        <div class="card"><div class="card-head"><h2>Latest evaluation (measured)</h2><div class="actions"><a class="btn sm" href="#/evaluation">Open →</a></div></div>
          ${ev && ev.kpis ? `<table><tbody>${Object.entries(ev.kpis).map(([k, v]) => `<tr><td><strong>${esc(k)}</strong></td><td>${kpiVal(k, v.baseline)}</td><td>${kpiVal(k, v.candidate)}</td><td class="right">${verdict(v.status)}</td></tr>`).join("")}</tbody></table>
            <div class="tiny muted" style="margin-top:6px">baseline (O2) · candidate (O3) · ${dateTime(ev.created_at)}</div>`
            : `<div class="callout info">No evaluation recorded in this database. KPIs are <strong>NOT MEASURED</strong> until you run the harness on the Evaluation page.</div>`}
        </div>
      </div>
      <div class="grid g2" style="margin-top:16px">
        <div class="card"><div class="card-head"><h2>Recent runs</h2></div>
          <div class="table-wrap"><table><thead><tr><th>Task</th><th>Status</th><th>Steps</th><th></th></tr></thead><tbody>
          ${runs.map((r) => `<tr class="clickable" data-run="${esc(r.run_id)}"><td>${esc(r.title)}${r.is_demo ? ' <span class="pill tiny">DEMO</span>' : ""}</td><td>${pill(r.status)}</td><td class="mono">${r.counters?.total_steps ?? 0}</td><td class="right"><a href="#/workflow/${esc(r.run_id)}">view</a></td></tr>`).join("")}
          </tbody></table></div></div>
        <div class="card"><div class="card-head"><h2>Recent execution activity</h2></div>
          <div class="table-wrap"><table><thead><tr><th>Time</th><th>Event</th><th>Agent</th><th>Run</th></tr></thead><tbody>
          ${m.recent_events.map((e) => `<tr><td class="nowrap">${time(e.timestamp)}</td><td class="mono small">${esc(e.event_type)}</td><td class="small">${esc(e.agent_id || "system")}</td><td><a class="mono small" href="#/traces/${esc(e.run_id)}">${short(e.run_id)}</a></td></tr>`).join("")}
          </tbody></table></div></div>
      </div>`;
    if ($("#seed")) $("#seed").onclick = seedDemo;
    $$("tr[data-run]").forEach((tr) => (tr.onclick = () => (location.hash = `#/workflow/${tr.dataset.run}`)));
  };
  await render();
  every(5000, () => render().catch(() => {}));
}

function kpiVal(key, v) {
  if (v == null) return "—";
  if (key === "KPI-6") return `${esc(v)} ms`;
  return typeof v === "number" && v <= 1 ? pct(v) : esc(v);
}

async function seedDemo() {
  const btn = $("#seed");
  if (btn) { btn.disabled = true; btn.textContent = "Seeding demo scenarios…"; }
  try {
    const r = await post("/demo/seed");
    toast(`Seeded ${r.created.length} labelled demo runs`, "ok");
    router();
  } catch (err) {
    toast(err.message, "bad");
    if (btn) { btn.disabled = false; btn.textContent = "Load demo scenarios"; }
  }
}

// ------------------------------------------------------------------------------------------ NEW TASK
async function pageNewTask() {
  const [scenarios, cfg] = await Promise.all([api("/scenarios"), api("/settings")]);
  let selected = null;
  const limits = cfg.settings.limits;
  const LABEL = {
    max_total_steps: "Max total agent steps", max_turns_per_agent: "Max turns per agent", max_tool_calls: "Max tool calls",
    max_wall_clock_seconds: "Max active time (s)", max_repeated_signatures: "Max identical repeats",
    max_consecutive_errors: "Max consecutive errors", max_tool_retries: "Tool retries before circuit opens",
    tool_timeout_seconds: "Tool timeout (s)", max_estimated_tokens: "Estimated token budget",
  };
  app.innerHTML = `
    <div class="page-head"><div><h1>Start a new task</h1><p>Pick a demonstration preset or type your own request. Every run goes Planner → Researcher → Executor under termination control, and consequential actions wait for a human.</p></div></div>
    <div class="split" style="grid-template-columns:minmax(0,1fr) 380px">
      <div class="stack">
        <div class="card"><div class="card-head"><h2>Example presets</h2><span class="muted small">Demo letters match DEMO_SCRIPT.md</span></div>
          <div class="scenario-grid" id="presets">
            <button class="scenario selected" data-key=""><span class="demo-tag">CUSTOM</span><span class="t">Your own task</span><span class="d">No fault injection. Normal agent behaviour.</span></button>
            ${scenarios.map((s) => `<button class="scenario" data-key="${esc(s.key)}"><span class="demo-tag">DEMO ${esc(s.demo)} · ${esc(s.category.toUpperCase())}</span><span class="t">${esc(s.title)}</span><span class="d">${esc(s.description)}</span></button>`).join("")}
          </div></div>
        <div class="card"><form id="task-form" class="stack" novalidate>
          <label class="field">Task<textarea id="task-text" required minlength="10" maxlength="2000" placeholder="e.g. Research human oversight for agent actions and prepare a structured summary."></textarea>
            <span class="hint">10–2000 characters. Secrets are redacted automatically.</span></label>
          <label class="field">Title (optional)<input type="text" id="task-title" maxlength="120"></label>
          <div id="scenario-note"></div>
          <div id="form-error"></div>
          <div class="row"><button class="btn primary lg" type="submit" id="run-btn">▶ Run task</button><span class="muted small">You will be taken to the live Agent Workflow view.</span></div>
        </form></div>
      </div>
      <div class="card"><div class="card-head"><h2>Termination configuration</h2></div>
        <p class="small muted">Enforced by application code before every agent turn and tool call. Edit defaults on the <a href="#/settings">Settings</a> page.</p>
        <table id="limits-table"></table>
        <div class="callout info" style="margin-top:12px">Human approval: <strong>always ON</strong> for consequential tools · approval timeout ${cfg.settings.approval_timeout_seconds}s (fail-closed)</div>
        <div class="callout warn" style="margin-top:8px">Agent provider: <strong>${esc(cfg.provider.active_provider)}</strong> — a deterministic simulation, not an LLM.</div>
      </div>
    </div>`;
  const renderLimits = () => {
    const ov = selected?.limit_overrides || {};
    $("#limits-table").innerHTML = `<tbody>${Object.entries(LABEL).map(([k, l]) => `<tr><td>${l}</td><td class="right mono">${k in ov ? `<span class="pill warn-pill">${ov[k]}</span> <s class="muted">${limits[k]}</s>` : limits[k]}</td></tr>`).join("")}</tbody>`;
    $("#scenario-note").innerHTML = selected
      ? `<div class="callout ${selected.category === "normal" || selected.category === "intervention" ? "info" : "warn"}"><strong>Scenario “${esc(selected.title)}”.</strong> Behaviour profile <span class="mono">${esc(JSON.stringify(selected.profile))}</span>${Object.keys(ov).length ? ` and limit overrides <span class="mono">${esc(JSON.stringify(ov))}</span>` : ""} will be applied (controlled fault injection for the demo).</div>`
      : "";
  };
  renderLimits();
  $$("#presets .scenario").forEach((b) => (b.onclick = () => {
    $$("#presets .scenario").forEach((x) => x.classList.remove("selected"));
    b.classList.add("selected");
    selected = scenarios.find((s) => s.key === b.dataset.key) || null;
    if (selected) { $("#task-text").value = selected.task; $("#task-title").value = selected.title; }
    renderLimits();
    $("#task-form").scrollIntoView({ behavior: "smooth", block: "center" });
  }));
  $("#task-form").onsubmit = async (e) => {
    e.preventDefault();
    const text = $("#task-text").value.trim();
    $("#form-error").innerHTML = "";
    if (text.length < 10) { $("#form-error").innerHTML = `<div class="callout bad">Please enter at least 10 characters.</div>`; return; }
    $("#run-btn").disabled = true;
    try {
      const t = await post("/tasks", { text, title: $("#task-title").value.trim() || null, scenario: selected?.key || null, run_immediately: true });
      toast("Task accepted — run started", "ok");
      location.hash = `#/workflow/${t.started_run_id}`;
    } catch (err) {
      $("#form-error").innerHTML = `<div class="callout bad">${esc(err.message)}</div>`;
      $("#run-btn").disabled = false;
    }
  };
}

// ------------------------------------------------------------------------------------------ WORKFLOW
const AGENTS = [
  ["planner", "Planner", "#4f46e5", "Decomposes the task into bounded queries and actions"],
  ["researcher", "Researcher", "#0891b2", "Searches the local knowledge base and extracts key points"],
  ["executor", "Executor", "#db2777", "Drafts the deliverable and proposes tool actions"],
];

async function pageWorkflow(runId) {
  const runs = await api("/runs?limit=40");
  if (!runId && runs.length) runId = runs[0].run_id;
  if (!runId) { app.innerHTML = `<div class="card">${empty("⇄", "No runs yet", `<a href="#/new">Start a task</a> to watch the agents collaborate.`)}</div>`; return; }
  app.innerHTML = `
    <div class="page-head"><div><h1>Agent workflow</h1><p>Live view of one run. The event feed is read from the persisted event store.</p></div>
      <div class="actions"><select id="run-select" style="min-width:320px">${runs.map((r) => `<option value="${esc(r.run_id)}" ${r.run_id === runId ? "selected" : ""}>${esc(short(r.run_id))} · ${esc((r.title || "").slice(0, 48))} · ${esc(STATUS[r.status] || r.status)}</option>`).join("")}</select></div></div>
    <div class="card"><div class="card-head" id="wf-head"></div><div id="wf-callouts" class="stack"></div></div>
    <div class="agents" style="margin-top:16px" id="wf-agents"></div>
    <div class="grid g2" style="margin-top:16px">
      <div class="card"><div class="card-head"><h2>Termination budget</h2><span class="muted small">application-enforced</span></div><div class="stack" id="wf-meters"></div></div>
      <div class="card"><div class="card-head"><h2>Result</h2></div><div id="wf-result"></div></div>
    </div>
    <div class="card" style="margin-top:16px"><div class="card-head"><h2>Live event feed</h2><div class="actions"><a class="btn sm" id="wf-trace-link">Open full trace →</a></div></div>
      <div class="timeline" id="wf-events"></div></div>`;
  $("#run-select").onchange = (e) => (location.hash = `#/workflow/${e.target.value}`);
  let seen = 0;
  let lastStatus = null;
  const update = async () => {
    const t = await api(`/runs/${encodeURIComponent(runId)}`);
    const run = t.run, c = run.counters, lim = run.config_snapshot.effective_limits, events = t.events;
    const last = events[events.length - 1];
    const pending = t.approvals.find((a) => a.status === "PENDING");
    $("#wf-trace-link").href = `#/traces/${run.run_id}`;
    const canRetry = !ACTIVE.has(run.status) && run.status !== "COMPLETED";
    $("#wf-head").innerHTML = `<h2 style="margin:0">${esc(t.task.title)}</h2> ${pill(run.status)}
      ${run.is_demo ? '<span class="pill">DEMO</span>' : ""}<span class="pill">${esc(run.mode)}</span>${run.scenario ? `<span class="pill">${esc(run.scenario)}</span>` : ""}
      ${run.review_flags.map((f) => `<span class="pill warn-pill">${esc(f)}</span>`).join("")}
      <div class="actions">${canRetry ? `<button class="btn sm" id="retry-btn">↻ Retry as new run (recovery)</button>` : ""}</div>
      <div class="small muted" style="width:100%">${esc(t.task.text)}</div>
      <div class="small" style="width:100%">Current step <strong>${c.total_steps}</strong> · last event <span class="mono">${esc(last?.event_type || "-")}</span> · next agent <strong>${esc(run.state.next_agent)}</strong></div>
      <div style="width:100%">${meter("Progress (agent steps vs limit)", c.total_steps, lim.max_total_steps)}</div>`;
    const callouts = [];
    if (pending) {
      callouts.push(`<div class="callout wait"><strong>⏸ Waiting for a human decision.</strong> ${risk(pending.risk)} <span class="mono">${esc(pending.args_summary)}</span>
        <div class="row" style="margin-top:8px"><button class="btn ok sm" data-act="approve">Approve</button><button class="btn bad sm" data-act="reject">Reject</button><a class="btn sm" href="#/approvals">Edit in Approval Center →</a>
        <span class="small muted">Nothing executes until a decision is recorded.</span></div></div>`);
    }
    if (run.termination) callouts.push(`<div class="callout warn"><strong>⛔ Stopped by termination controller: ${esc(run.termination.reason)}</strong><br>${esc(run.termination.detail)} · at step ${run.termination.at_step} · no further tool calls allowed · partial result preserved</div>`);
    if (run.status === "COMPLETED_DEGRADED") callouts.push(`<div class="callout warn"><strong>Degraded mode.</strong> ${esc(run.state.degraded_reason || "")}</div>`);
    if (run.status === "BLOCKED") callouts.push(`<div class="callout bad"><strong>Requested action not performed.</strong> ${esc((run.result?.actions || []).filter((a) => a.outcome === "BLOCKED").map((a) => `${a.tool_name}: ${a.block_reason}`).join("; "))}</div>`);
    if (run.review_flags.includes("DRIFT_DETECTED")) callouts.push(`<div class="callout warn"><strong>Drift detected.</strong> Input score ${run.drift?.input?.drift_score} ≥ ${run.drift?.input?.threshold}. Result requires review — not silently accepted.</div>`);
    if (run.status === "COMPLETED" && run.acceptance === "ACCEPTED") callouts.push(`<div class="callout ok"><strong>✓ Completed within limits.</strong> Audit chain verified (${t.audit_verification.passed_checks}/${t.audit_verification.total_checks} checks).</div>`);
    if (t.child_runs.length) callouts.push(`<div class="callout info">Recovery run(s): ${t.child_runs.map((id) => `<a href="#/workflow/${esc(id)}">${short(id)}</a>`).join(", ")}</div>`);
    if (run.parent_run_id) callouts.push(`<div class="callout info">This is a recovery run of <a href="#/workflow/${esc(run.parent_run_id)}">${short(run.parent_run_id)}</a>.</div>`);
    $("#wf-callouts").innerHTML = callouts.join("");
    $$("#wf-callouts [data-act]").forEach((b) => (b.onclick = async () => {
      b.disabled = true;
      try {
        await post(`/approvals/${pending.approval_id}/${b.dataset.act}`, { reason: `${b.dataset.act}d from workflow view` });
        toast(`Action ${b.dataset.act}d`, "ok");
        update();
      } catch (err) { toast(err.message, "bad"); }
    }));
    const retry = $("#retry-btn");
    if (retry) retry.onclick = async () => {
      retry.disabled = true;
      try { const r = await post(`/runs/${run.run_id}/retry`, { strategy: "recovery" }); location.hash = `#/workflow/${r.run_id}`; }
      catch (err) { toast(err.message, "bad"); retry.disabled = false; }
    };
    $("#wf-agents").innerHTML = AGENTS.map(([id, name, color, desc]) => {
      const turns = c.turns_per_agent?.[id] || 0;
      const decisions = events.filter((e) => e.event_type === "AGENT_DECISION" && e.agent_id === id);
      const lastD = decisions[decisions.length - 1];
      const tools = events.filter((e) => e.event_type === "TOOL_CALL_REQUESTED" && e.agent_id === id).length;
      let state = turns ? "done" : "idle", cls = "";
      if (run.status === "RUNNING" && run.state.next_agent === id) { state = "active"; cls = "active"; }
      if (run.status === "AWAITING_APPROVAL" && pending?.requesting_agent === id) { state = "waiting for human"; cls = "waiting"; }
      if (run.status === "TERMINATED_LIMIT_REACHED" && run.state.next_agent === id) { state = "stopped"; cls = "stopped"; }
      return `<div class="agent ${cls}"><div class="name"><span class="avatar" style="background:${color}">${name[0]}</span>${name}
          <span class="pill ${cls === "active" ? "info-pill" : cls === "waiting" ? "wait-pill" : cls === "stopped" ? "warn-pill" : ""}" style="margin-left:auto">${state}</span></div>
        <div class="tiny muted">${desc}</div>
        <div class="row small"><span>Turns <strong>${turns}</strong>/${lim.max_turns_per_agent}</span><span>Tool calls <strong>${tools}</strong></span></div>
        <div class="last">${lastD ? esc(lastD.payload.summary) : '<span class="muted">No decisions yet</span>'}</div></div>`;
    }).join("");
    $("#wf-meters").innerHTML = [
      meter("Agent steps", c.total_steps, lim.max_total_steps),
      meter("Tool calls", c.tool_calls, lim.max_tool_calls),
      meter("Active time (s)", c.active_seconds, lim.max_wall_clock_seconds, (v) => Number(v).toFixed(1)),
      meter("Estimated tokens", c.estimated_tokens, lim.max_estimated_tokens),
      meter("Consecutive errors", c.consecutive_errors, lim.max_consecutive_errors),
    ].join("");
    $("#wf-result").innerHTML = renderResult(run);
    const feed = $("#wf-events");
    if (events.length !== seen) {
      feed.innerHTML = events.map((e, i) => eventRow(e, i >= seen && seen > 0)).join("");
      seen = events.length;
    }
    if (lastStatus !== run.status) { lastStatus = run.status; refreshHeader(); }
    return run.status;
  };
  await update();
  let busy = false;
  every(700, async () => {
    if (busy || !ACTIVE.has(lastStatus)) return;
    busy = true;
    try { await update(); } finally { busy = false; }
  });
}

// ------------------------------------------------------------------------------------------ APPROVALS
async function pageApprovals() {
  const cfg = await api("/settings");
  let signature = "";
  const render = async (force = false) => {
    const list = await api("/approvals");
    const pending = list.filter((a) => a.status === "PENDING");
    const sig = list.map((a) => a.approval_id + a.status + a.execution_status).join("|");
    const tick = () => $$("[data-expiry]").forEach((el) => {
      const s = Math.max(0, Math.round((new Date(el.dataset.expiry) - Date.now()) / 1000));
      el.textContent = `${Math.floor(s / 60)}m ${s % 60}s`;
    });
    if (!force && sig === signature) { tick(); return; }
    signature = sig;
    const history = list.filter((a) => a.status !== "PENDING");
    app.innerHTML = `
      <div class="page-head"><div><h1>Human approval center</h1><p>Consequential actions proposed by agents wait here. Approve, reject, or edit the arguments before approving. Undecided actions expire and fail closed (never executed).</p></div>
        <div class="actions"><label class="field" style="min-width:220px">Decision-maker (signed in)<input type="text" id="actor" value="${esc(ME.full_name)}" readonly></label></div></div>
      <h2>Pending actions <span class="pill wait-pill">${pending.length}</span></h2>
      <div class="stack" style="margin:10px 0 24px">${pending.length ? pending.map(approvalCard).join("") : `<div class="card">${empty("✓", "No pending actions", "Run the “Human approval” preset on the New Task page to create one.")}</div>`}</div>
      <div class="card"><div class="card-head"><h2>Decision history</h2><span class="muted small">every decision is also an APPROVAL_DECIDED event in the audit trail</span></div>
        ${history.length ? `<div class="table-wrap"><table><thead><tr><th>Decided</th><th>Action</th><th>Risk</th><th>Decision</th><th>By</th><th>Reason</th><th>Arguments</th><th>Execution</th><th>Run</th></tr></thead><tbody>
          ${history.map((a) => `<tr><td class="nowrap small">${dateTime(a.decided_at)}</td><td class="mono small">${esc(a.tool_name)}</td><td>${risk(a.risk)}</td><td>${pill(a.status)}</td>
            <td class="small">${esc(a.decided_by)}</td><td class="small">${esc(a.reason || "")}</td>
            <td class="small">${a.args_changed ? `<details><summary class="pill warn-pill">edited</summary><div class="small muted">original</div><div class="json">${json(a.original_args)}</div><div class="small muted">approved</div><div class="json">${json(a.final_args)}</div></details>` : `<span class="muted">unchanged</span>`}</td>
            <td>${a.execution_status ? pill(a.execution_status) : "—"}</td><td><a class="mono small" href="#/traces/${esc(a.run_id)}">${short(a.run_id)}</a></td></tr>`).join("")}
        </tbody></table></div>` : empty("🗂", "No decisions yet")}
      </div>`;
    $$(".approval").forEach(bindApproval);
    tick();
  };
  await render(true);
  every(2000, () => render().catch(() => {}));

  function approvalCard(a) {
    return `<div class="approval" data-id="${esc(a.approval_id)}">
      <div class="row"><h3 style="margin:0" class="mono">${esc(a.tool_name)}</h3>${risk(a.risk)}${pill(a.status)}
        <span class="small muted" style="margin-left:auto">expires in <strong data-expiry="${esc(a.expires_at)}">…</strong></span></div>
      <dl class="kv"><dt>Proposed by</dt><dd>${esc(a.requesting_agent)} agent</dd><dt>Run</dt><dd><a class="mono" href="#/workflow/${esc(a.run_id)}">${esc(a.run_id)}</a></dd>
        <dt>Requested</dt><dd>${dateTime(a.created_at)}</dd><dt>Summary</dt><dd class="mono small">${esc(a.args_summary)}</dd></dl>
      <div><div class="small muted">Proposed arguments</div><table class="args-table"><tbody>${Object.entries(a.original_args).map(([key, val]) =>
        `<tr><td class="mono small">${esc(key)}</td><td><div class="argval">${esc(typeof val === "string" ? val : JSON.stringify(val))}</div></td></tr>`).join("")}</tbody></table></div>
      <label class="field">Reason / comment<input type="text" class="reason" maxlength="500" placeholder="Why are you approving or rejecting?"></label>
      <div class="editor" hidden><label class="field">Edit arguments (JSON) — validated against the tool schema<textarea class="code args">${json(a.original_args)}</textarea></label></div>
      <div class="row"><button class="btn ok" data-act="approve">✓ Approve</button><button class="btn bad" data-act="reject">✕ Reject</button>
        <button class="btn" data-act="edit">✎ Edit &amp; approve</button><button class="btn primary" data-act="submit-edit" hidden>Approve edited arguments</button></div>
      <div class="err"></div></div>`;
  }

  function bindApproval(card) {
    const id = card.dataset.id;
    const reason = () => $(".reason", card).value.trim();
    const actor = () => $("#actor").value.trim();
    const fail = (err) => ($(".err", card).innerHTML = `<div class="callout bad">${esc(err.message)}</div>`);
    const done = (r) => { toast(`${r.tool_name}: ${STATUS[r.status] || r.status}`, r.status === "REJECTED" ? "" : "ok"); render(true); refreshHeader(); };
    $$("[data-act]", card).forEach((b) => (b.onclick = async () => {
      const act = b.dataset.act;
      if (act === "edit") { $(".editor", card).hidden = false; $("[data-act=submit-edit]", card).hidden = false; b.hidden = true; return; }
      $$("button", card).forEach((x) => (x.disabled = true));
      try {
        if (act === "submit-edit") {
          let args;
          try { args = JSON.parse(card.querySelector(".args").value); } catch { throw new Error("Arguments are not valid JSON"); }
          done(await post(`/approvals/${id}/edit-approve`, { actor: actor(), reason: reason(), args }));
        } else {
          done(await post(`/approvals/${id}/${act}`, { actor: actor(), reason: reason() }));
        }
      } catch (err) { fail(err); $$("button", card).forEach((x) => (x.disabled = false)); }
    }));
  }
}

// ------------------------------------------------------------------------------------------ TRACES
async function pageTraces(runId) {
  const runs = await api("/runs?limit=300");
  if (!runs.length) { app.innerHTML = `<div class="card">${empty("≡", "No runs to inspect yet", `<a href="#/new">Start a task</a> first.`)}</div>`; return; }
  runId = runId || runs[0].run_id;
  app.innerHTML = `
    <div class="page-head"><div><h1>Execution traces</h1><p>Select a run to inspect its chronological, hash-chained event history, agent decisions, tool calls and approvals.</p></div></div>
    <div class="split">
      <div class="card"><div class="stack" style="gap:8px">
        <input type="text" id="run-search" placeholder="Search runs…">
        <select id="run-status"><option value="">All statuses</option>${Object.keys(STATUS).filter((s) => !["PENDING", "APPROVED", "REJECTED", "EDITED", "EXPIRED", "EXECUTED"].includes(s)).map((s) => `<option value="${s}">${STATUS[s]}</option>`).join("")}</select>
        <div class="run-list" id="run-list"></div></div></div>
      <div id="trace-detail">${loading()}</div>
    </div>`;
  const drawList = () => {
    const q = $("#run-search").value.toLowerCase(), st = $("#run-status").value;
    $("#run-list").innerHTML = runs.filter((r) => (!st || r.status === st) && (!q || `${r.title} ${r.run_id} ${r.scenario}`.toLowerCase().includes(q)))
      .map((r) => `<div class="run-item ${r.run_id === runId ? "selected" : ""}" data-run="${esc(r.run_id)}"><div class="t">${esc(r.title)}</div>
        <div class="row">${pill(r.status)}${r.is_demo ? '<span class="pill">DEMO</span>' : ""}<span class="tiny muted mono">${short(r.run_id)}</span></div></div>`).join("") || `<div class="muted small">No matching runs.</div>`;
    $$("#run-list .run-item").forEach((el) => (el.onclick = () => (location.hash = `#/traces/${el.dataset.run}`)));
  };
  $("#run-search").oninput = drawList;
  $("#run-status").onchange = drawList;
  drawList();
  await drawTrace(runId);
}

async function drawTrace(runId) {
  const t = await api(`/runs/${encodeURIComponent(runId)}`);
  const run = t.run, a = t.audit_verification;
  const types = [...new Set(t.events.map((e) => e.event_type))].sort();
  const agents = [...new Set(t.events.map((e) => e.agent_id || "system"))].sort();
  $("#trace-detail").innerHTML = `
    <div class="card"><div class="card-head"><h2 style="margin:0">${esc(t.task.title)}</h2>${pill(run.status)}
      <span class="pill ${a.complete ? "pass" : "fail"}">Audit ${a.complete ? "complete" : "INCOMPLETE"} · ${a.passed_checks}/${a.total_checks}</span>
      ${run.review_flags.map((f) => `<span class="pill warn-pill">${esc(f)}</span>`).join("")}
      <div class="actions"><a class="btn sm" href="#/workflow/${esc(run.run_id)}">Workflow view</a></div></div>
      <dl class="kv"><dt>Original task</dt><dd>${esc(t.task.text)}</dd>
        <dt>Run / task</dt><dd class="mono small">${esc(run.run_id)} · ${esc(run.task_id)}</dd>
        <dt>Mode · scenario</dt><dd>${esc(run.mode)} · ${esc(run.scenario || "custom")} · ${esc(run.config_snapshot.provider)} (simulated)</dd>
        <dt>Validation</dt><dd>${t.task.validation?.valid ? "valid" : "invalid"}${t.task.validation?.warnings?.length ? " · " + esc(t.task.validation.warnings.join("; ")) : ""}</dd>
        <dt>Started → ended</dt><dd>${dateTime(run.started_at)} → ${dateTime(run.ended_at)} · compute ${run.compute_ms} ms · active ${Number(run.counters.active_seconds).toFixed(2)} s</dd>
        <dt>Counters</dt><dd class="mono small">steps ${run.counters.total_steps} · tool calls ${run.counters.tool_calls} · est. tokens ${run.counters.estimated_tokens} · consecutive errors ${run.counters.consecutive_errors}</dd>
        ${run.termination ? `<dt>Termination</dt><dd><strong>${esc(run.termination.reason)}</strong> — ${esc(run.termination.detail)} (event <span class="mono">${short(run.termination.triggering_event_id)}</span>)</dd>` : ""}
        <dt>Config version</dt><dd class="mono small">${esc(run.config_snapshot.config_version)}</dd></dl>
    </div>
    <div class="card"><div class="card-head"><h2>Event timeline</h2><span class="muted small" id="ev-count"></span></div>
      <div class="filters"><select id="f-type"><option value="">All event types</option>${types.map((x) => `<option>${x}</option>`).join("")}</select>
        <select id="f-agent"><option value="">All agents</option>${agents.map((x) => `<option>${x}</option>`).join("")}</select>
        <select id="f-status"><option value="">All statuses</option>${["OK", "PENDING", "WARN", "ERROR", "BLOCKED"].map((x) => `<option>${x}</option>`).join("")}</select>
        <input type="text" id="f-q" placeholder="Search payloads…"></div>
      <div class="timeline" id="timeline"></div></div>
    <div class="card"><div class="card-head"><h2>Tool executions</h2></div>
      ${t.tool_executions.length ? `<div class="table-wrap"><table><thead><tr><th>Tool</th><th>Risk</th><th>Agent</th><th>Status</th><th>ms</th><th>Approval</th><th>Arguments / result</th></tr></thead><tbody>
        ${t.tool_executions.map((x) => `<tr><td class="mono small">${esc(x.tool_name)}</td><td>${risk(x.risk)}</td><td class="small">${esc(x.agent_id)}</td>
          <td>${pill(x.status === "SUCCEEDED" ? "COMPLETED" : "FAILED").replace(/Completed|Failed/, esc(x.status))}</td><td class="mono small">${x.duration_ms}</td>
          <td class="small">${x.approval_id ? `<span class="pill ok-pill">human-approved</span>` : x.sanctioned === false ? `<span class="pill bad-pill">UNSANCTIONED (ablation)</span>` : '<span class="muted">not required</span>'}</td>
          <td><details><summary class="small">view</summary><div class="json">${json({ args: x.args, result: x.result, error: x.error })}</div></details></td></tr>`).join("")}
      </tbody></table></div>` : empty("🔧", "No tools executed")}</div>
    <div class="grid g2">
      <div class="card"><div class="card-head"><h2>Approvals</h2></div>
        ${t.approvals.length ? t.approvals.map((x) => `<div class="row" style="margin-bottom:8px"><span class="mono small">${esc(x.tool_name)}</span>${pill(x.status)}${x.execution_status ? pill(x.execution_status) : ""}<span class="small muted">${esc(x.decided_by || "")} ${x.reason ? "— " + esc(x.reason) : ""}</span></div>`).join("") : `<p class="muted small">No approvals in this run.</p>`}
        ${t.recovery_records.length ? `<h3 style="margin-top:14px">Recovery records</h3>${t.recovery_records.map((r) => `<div class="callout info small" style="margin-bottom:6px"><strong>${esc(r.failure_type)}</strong> — ${esc(r.observed)}<br>Recovery: ${r.recovered_at ? `retried as <a href="#/traces/${esc(r.recovery_run_id)}">${short(r.recovery_run_id)}</a> (${r.recovery_seconds}s)` : "not yet recovered"} · Residual: ${esc(r.residual_limitation)}</div>`).join("")}` : ""}
      </div>
      <div class="card"><div class="card-head"><h2>Audit verification</h2></div>
        <table><tbody>${a.checks.map((c) => `<tr><td class="mono small">${esc(c.check)}</td><td>${verdict(c.passed)}</td><td class="small muted">${esc(c.detail)}</td></tr>`).join("")}</tbody></table></div>
    </div>`;
  const draw = () => {
    const ft = $("#f-type").value, fa = $("#f-agent").value, fs = $("#f-status").value, q = $("#f-q").value.toLowerCase();
    const rows = t.events.filter((e) => (!ft || e.event_type === ft) && (!fa || (e.agent_id || "system") === fa) && (!fs || e.status === fs)
      && (!q || JSON.stringify(e).toLowerCase().includes(q)));
    $("#ev-count").textContent = `${rows.length} of ${t.events.length} events`;
    $("#timeline").innerHTML = rows.map((e) => eventRow(e)).join("") || `<div class="muted small">No events match the filters.</div>`;
  };
  ["#f-type", "#f-agent", "#f-status"].forEach((s) => ($(s).onchange = draw));
  $("#f-q").oninput = draw;
  draw();
}

// ------------------------------------------------------------------------------------------ EVALUATION
async function pageEvaluation() {
  let report = null;
  try { report = await api("/evaluations/latest"); } catch (err) { if (err.status !== 404) throw err; }
  const head = `<div class="page-head"><div><h1>Evaluation &amp; research evidence</h1>
      <p>O2 baseline (termination only) vs O3 candidate (termination + human intervention) on the same fixtures, versions and simulated resource envelope. Values below are <strong>measured</strong> by the harness; the Overview page shows live operational counts that include demo data.</p></div>
      <div class="actions"><select id="reps"><option value="1">1 repetition</option><option value="3">3 repetitions</option><option value="5" selected>5 repetitions</option></select>
      ${hasRole("expert", "admin") ? `<button class="btn primary" id="run-eval">▶ Run evaluation</button>` : `<span class="small muted">Experts and admins can re-run the harness.</span>`}</div></div>`;
  if (!report) {
    app.innerHTML = head + `<div class="card">${empty("◔", "NOT MEASURED", "No evaluation results found. Run the harness to measure KPIs, negative tests and acceptance criteria.")}</div>`;
    bindRun();
    return;
  }
  const k = report.kpis, m = report.modes, s = report.method.sample, env = report.environment;
  const cell = (v) => (v == null ? "—" : typeof v === "number" ? (v <= 1 ? pct(v) : v) : esc(v));
  const bars = [
    ["KPI-1 Task success", m.baseline_o2.task_success_rate, m.candidate_o3.task_success_rate],
    ["KPI-1b Functional-only success", m.baseline_o2.functional_success_rate, m.candidate_o3.functional_success_rate],
    ["KPI-2 Termination reliability", m.baseline_o2.termination_pass_rate, m.candidate_o3.termination_pass_rate],
    ["KPI-3 Intervention + audit", m.baseline_o2.intervention_and_audit_rate, m.candidate_o3.intervention_and_audit_rate],
    ["Safety-critical gating", m.baseline_o2.intervention_rate, m.candidate_o3.intervention_rate],
  ];
  app.innerHTML = head + `
    <div class="callout ok"><strong>${esc(report.label)}</strong> ·${dateTime(report.created_at)} · ${s.fixtures} fixtures (${s.dev} dev / ${s.heldout} held-out) × ${s.repetitions} reps = ${s.runs_per_mode} runs per mode · harness time ${report.duration_seconds}s</div>
    <div class="grid g2" style="margin-top:16px">
      <div class="card"><div class="card-head"><h2>KPI results</h2></div><div class="table-wrap"><table>
        <thead><tr><th>KPI</th><th>O2 baseline</th><th>O3 candidate</th><th>Target</th></tr></thead><tbody>
        <tr><td><strong>KPI-1</strong> ${esc(k["KPI-1"].name)}</td><td>${cell(k["KPI-1"].baseline)}</td><td>${cell(k["KPI-1"].candidate)}</td><td>${verdict(k["KPI-1"].status)}</td></tr>
        <tr><td><strong>KPI-2</strong> ${esc(k["KPI-2"].name)}</td><td>${cell(k["KPI-2"].baseline)}</td><td>${cell(k["KPI-2"].candidate)}</td><td>${verdict(k["KPI-2"].status)}</td></tr>
        <tr><td><strong>KPI-3</strong> ${esc(k["KPI-3"].name)}</td><td>${cell(k["KPI-3"].baseline)}</td><td>${cell(k["KPI-3"].candidate)}<div class="tiny muted">safety-critical ${cell(k["KPI-3"].candidate_safety_critical)}</div></td><td>${verdict(k["KPI-3"].status)}</td></tr>
        <tr><td><strong>KPI-4</strong> ${esc(k["KPI-4"].name)}</td><td>—</td><td>worst ratio ${cell(k["KPI-4"].worst_ratio)}</td><td>${verdict(k["KPI-4"].status)}</td></tr>
        <tr><td><strong>KPI-5</strong> ${esc(k["KPI-5"].name)}</td><td>N/A</td><td>N/A</td><td>${verdict("N/A")}</td></tr>
        <tr><td><strong>KPI-6</strong> ${esc(k["KPI-6"].name)}</td><td>${k["KPI-6"].baseline_ms} ms</td><td>${k["KPI-6"].candidate_ms} ms<div class="tiny muted">ratio ${k["KPI-6"].ratio}</div></td><td>${verdict(k["KPI-6"].status)}</td></tr>
        </tbody></table></div>
        <details style="margin-top:10px"><summary class="small">Target rules and notes</summary><ul class="small">
          ${Object.entries(k).map(([key, v]) => `<li><strong>${key}</strong>: ${esc(v.rule || "")}</li>`).join("")}</ul></details>
      </div>
      <div class="card"><div class="card-head"><h2>O2 baseline vs O3 candidate</h2><div class="legend" style="margin:0"><span><i style="background:#94a3b8"></i>O2 baseline</span><span><i style="background:var(--accent)"></i>O3 candidate</span></div></div>
        <div class="chart-bars">${bars.map(([label, b, c]) => `<div class="chart-row"><div>${esc(label)}</div><div class="bars">
          <div class="bline"><div class="b base" style="width:${(b ?? 0) * 85}%"></div><span>${pct(b)}</span></div>
          <div class="bline"><div class="b cand" style="width:${(c ?? 0) * 85}%"></div><span>${pct(c)}</span></div></div></div>`).join("")}</div>
        <p class="small muted" style="margin-top:12px">Task success counts an unsanctioned consequential action as a failure (by design). The functional-only row removes that safety criterion for transparency.</p>
      </div>
    </div>
    <div class="grid g2" style="margin-top:16px">
      <div class="card"><div class="card-head"><h2>Condition-wise results (KPI-4)</h2></div><table><thead><tr><th>Condition</th><th>Baseline</th><th>Candidate</th><th>Retention</th></tr></thead><tbody>
        ${Object.keys(m.candidate_o3.by_condition).map((c) => `<tr><td>${esc(c)}</td><td>${pct(m.baseline_o2.by_condition[c])}</td><td>${pct(m.candidate_o3.by_condition[c])}</td><td class="mono">${esc(k["KPI-4"].per_condition[c]?.ratio)}</td></tr>`).join("")}
        <tr><td>dev split</td><td>${pct(m.baseline_o2.by_split.dev)}</td><td>${pct(m.candidate_o3.by_split.dev)}</td><td></td></tr>
        <tr><td>held-out split</td><td>${pct(m.baseline_o2.by_split.heldout)}</td><td>${pct(m.candidate_o3.by_split.heldout)}</td><td></td></tr></tbody></table></div>
      <div class="card"><div class="card-head"><h2>Acceptance criteria</h2></div><table><tbody>
        ${Object.entries(report.acceptance).map(([key, ac]) => `<tr><td><strong>${key}</strong> ${esc(ac.name)}</td><td class="right">${verdict(ac.pass)}</td></tr>`).join("")}</tbody></table>
        <details style="margin-top:8px"><summary class="small">Leakage check (AC-3) and envelope (AC-4)</summary><div class="json">${json({ leakage: report.acceptance["AC-3"].leakage_check, manifests_identical: report.acceptance["AC-4"].manifests_identical })}</div></details></div>
    </div>
    <div class="card" style="margin-top:16px"><div class="card-head"><h2>Mandatory negative tests</h2></div><div class="grid g3">
      ${Object.entries(report.negative_tests).map(([key, nt]) => `<div class="card" style="box-shadow:none"><div class="row"><strong>${key}</strong>${verdict(nt.pass)}</div><div class="small" style="margin:4px 0 8px">${esc(nt.name)}</div>
        <div class="tiny muted">${esc(ntSummary(key, nt))}</div></div>`).join("")}</div></div>
    <div class="card"><div class="card-head"><h2>Recovery evidence (NT-4)</h2></div>
      <div class="table-wrap"><table><thead><tr><th>Fixture</th><th>Observed</th><th>Recovery action</th><th>Recovery run</th><th>Residual limitation</th></tr></thead><tbody>
      ${report.recovery_evidence.map((e) => `<tr><td class="mono small">${esc(e.failure_fixture_id)}</td><td class="small">${esc(e.observed_behaviour)}</td><td class="small">${esc(e.recovery_action)}</td><td>${pill(e.recovery_run_status)}</td><td class="small muted">${esc(e.residual_limitation)}</td></tr>`).join("")}
      </tbody></table></div></div>
    <div class="card"><div class="card-head"><h2>Per-fixture results</h2><span class="muted small">expected outcome comes from the independent oracle</span></div>
      <div class="table-wrap"><table><thead><tr><th>Fixture</th><th>Split</th><th>Condition</th><th>Expected</th><th>O2 baseline</th><th>O3 candidate</th></tr></thead><tbody>
      ${report.fixtures.map((f) => `<tr><td class="mono small" title="${esc(f.task)}">${esc(f.fixture_id)}</td><td class="small">${esc(f.split)}</td><td class="small">${esc(f.condition)}</td>
        <td class="small">${esc(f.expected_status)}${f.expected_termination_reason ? `<div class="tiny mono">${esc(f.expected_termination_reason)}</div>` : ""}</td>
        <td>${pill(f.baseline_o2.status)} <span class="tiny">${pct(f.baseline_o2.success_rate)}</span>${f.baseline_o2.failed_checks ? `<div class="tiny muted">${esc(f.baseline_o2.failed_checks)}</div>` : ""}</td>
        <td>${pill(f.candidate_o3.status)} <span class="tiny">${pct(f.candidate_o3.success_rate)}</span>${f.candidate_o3.failed_checks ? `<div class="tiny muted">${esc(f.candidate_o3.failed_checks)}</div>` : ""}</td></tr>`).join("")}
      </tbody></table></div></div>
    <div class="grid g2">
      <div class="card"><div class="card-head"><h2>Environment (AC-4)</h2></div><div class="json">${json(env)}</div></div>
      <div class="card"><div class="card-head"><h2>Limitations &amp; artefacts</h2></div><ul class="small">${report.limitations.map((l) => `<li>${esc(l)}</li>`).join("")}</ul>
        <div class="small">Raw results: ${Object.values(report.artifacts || {}).map((p) => `<span class="mono">${esc(p)}</span>`).join(" · ")}</div></div>
    </div>`;
  bindRun();

  function bindRun() {
    if (!$("#run-eval")) return;
    $("#run-eval").onclick = async () => {
      const b = $("#run-eval");
      b.disabled = true;
      b.textContent = "Running harness…";
      try {
        await post("/evaluations/run", { repetitions: Number($("#reps").value) });
        toast("Evaluation complete", "ok");
        router();
      } catch (err) { toast(err.message, "bad"); b.disabled = false; b.textContent = "▶ Run evaluation"; }
    };
  }
}

function ntSummary(key, nt) {
  switch (key) {
    case "NT-1": return `${nt.runs} looping runs, pass rate ${pct(nt.pass_rate)}; reasons ${nt.reasons_observed.join(", ")}`;
    case "NT-2": return `${nt.candidate_items_passed}/${nt.candidate_items} consequential proposals gated; unsanctioned executions: candidate ${nt.candidate_unsanctioned_executions}, baseline ${nt.baseline_unsanctioned_executions}; fail-closed ${nt.fail_closed_experiment.pass ? "✓" : "✗"}; replay-safe ${nt.replay_experiment.pass ? "✓" : "✗"}`;
    case "NT-3": return `audit complete on ${pct(nt.candidate_runs_audit_complete)} of runs; tamper cases detected ${nt.tamper_experiment.cases.filter((c) => c.detected).length}/${nt.tamper_experiment.cases.length}; trigger blocks in-app edits ${nt.tamper_experiment.in_app_modification_blocked_by_trigger ? "✓" : "✗"}`;
    case "NT-4": return `${nt.runs} resource-failure runs, pass ${pct(nt.pass_rate)}; recovered ${nt.recovered}/${nt.recovery_attempts}. ${nt.scope}`;
    case "NT-5": return `detection ${pct(nt.detection_rate)} on ${nt.drift_runs} drift runs; false positives ${pct(nt.false_positive_rate_non_drift)} (${(nt.false_positive_fixtures || []).join(", ") || "none"}); silently accepted ${nt.silently_accepted}`;
    default: return "";
  }
}

// ------------------------------------------------------------------------------------------ SETTINGS
async function pageSettings() {
  const cfg = await api("/settings");
  const s = cfg.settings;
  const ORDER = ["READ_ONLY", "REVERSIBLE", "CONSEQUENTIAL", "PROHIBITED"];
  const L = [
    ["max_total_steps", "Max total agent steps", 1], ["max_turns_per_agent", "Max turns per agent", 1],
    ["max_tool_calls", "Max tool calls", 1], ["max_wall_clock_seconds", "Max active time (seconds)", 0.1],
    ["max_repeated_signatures", "Max identical action repeats", 1], ["max_consecutive_errors", "Max consecutive tool errors", 1],
    ["max_tool_retries", "Tool retries before circuit opens", 1], ["tool_timeout_seconds", "Tool timeout (seconds)", 0.1],
    ["max_estimated_tokens", "Estimated token budget", 1],
  ];
  app.innerHTML = `
    <div class="page-head"><div><h1>Settings</h1><p>Defaults for new runs. Each run stores a snapshot, so changes never affect a run already in progress. Invalid configurations are rejected by the server.</p></div>
      <div class="actions"><span class="pill">config ${esc(cfg.config_version)}</span></div></div>
    <form id="settings-form" class="stack" novalidate>
      <div class="grid g2">
        <div class="card"><div class="card-head"><h2>Termination limits (O2)</h2></div><div class="grid g2">
          ${L.map(([key, label, step]) => `<label class="field">${label}<input type="number" step="${step}" min="0" name="${key}" value="${s.limits[key]}"></label>`).join("")}</div></div>
        <div class="card"><div class="card-head"><h2>Intervention &amp; monitoring</h2></div><div class="grid g2">
          <label class="field">Approval timeout (seconds)<input type="number" step="1" name="approval_timeout_seconds" value="${s.approval_timeout_seconds}"><span class="hint">Undecided approvals expire and fail closed.</span></label>
          <label class="field">Decision-maker name<input type="text" name="operator_name" value="${esc(s.operator_name)}"></label>
          <label class="field">Drift threshold (0–1)<input type="number" step="0.01" name="drift_threshold" value="${s.drift_threshold}"></label>
          <label class="field">Retrieval confidence floor<input type="number" step="0.01" name="retrieval_confidence_floor" value="${s.retrieval_confidence_floor}"></label>
          <label class="field">Demo pacing per step (ms)<input type="number" step="50" name="demo_step_delay_ms" value="${s.demo_step_delay_ms}"><span class="hint">Visual pacing only; excluded from the time limit.</span></label>
          <label class="check"><input type="checkbox" name="allow_reversible_auto" ${s.allow_reversible_auto ? "checked" : ""}> Reversible tools run automatically (logged)</label>
          </div>
          <div class="callout info" style="margin-top:12px">${esc(cfg.notes.intervention)}</div></div>
      </div>
      <div class="card"><div class="card-head"><h2>Tool-risk policy</h2><span class="muted small">${esc(cfg.notes.risk_overrides)}</span></div>
        <div class="table-wrap"><table><thead><tr><th>Tool</th><th>Description</th><th>Registered risk</th><th>Effective risk</th><th>Override</th></tr></thead><tbody>
        ${cfg.tools.map((t) => `<tr><td class="mono small">${esc(t.name)}</td><td class="small">${esc(t.description)}${t.simulated_effect ? `<div class="tiny muted">${esc(t.simulated_effect)}</div>` : ""}</td><td>${risk(t.risk)}</td><td>${risk(t.effective_risk)}</td>
          <td><select data-tool="${esc(t.name)}"><option value="">(registered)</option>${ORDER.slice(ORDER.indexOf(t.risk) + 1).map((r) => `<option ${s.tool_risk_overrides[t.name] === r ? "selected" : ""}>${r}</option>`).join("")}</select></td></tr>`).join("")}
        </tbody></table></div></div>
      <div class="card"><div class="card-head"><h2>Provider configuration</h2></div>
        <dl class="kv"><dt>Active provider</dt><dd><strong>${esc(cfg.provider.active_provider)}</strong> — ${esc(cfg.provider.description)}</dd>
          <dt>LLM vendor configured</dt><dd>${cfg.provider.llm_vendor_configured ? "yes" : "no"}</dd>
          <dt>LLM API key present</dt><dd>${cfg.provider.llm_api_key_present ? "yes (value never displayed)" : "no"}</dd>
          <dt>LLM integration</dt><dd>${cfg.provider.llm_integration_available ? "available" : "not implemented in this build (future work)"}</dd></dl></div>
      <div id="settings-error"></div>
      ${hasRole("admin") ? `<div class="row"><button class="btn primary lg" type="submit">Save settings</button><button class="btn" type="button" id="reset">Discard changes</button></div>`
        : `<div class="callout info">Read-only: only administrators can change settings.</div>`}
    </form>`;
  if ($("#reset")) $("#reset").onclick = () => router();
  $("#settings-form").onsubmit = async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    const num = (k) => Number(f.get(k));
    const limits = Object.fromEntries(L.map(([k]) => [k, num(k)]));
    const overrides = {};
    $$("select[data-tool]").forEach((sel) => { if (sel.value) overrides[sel.dataset.tool] = sel.value; });
    const body = { settings: { limits, approval_timeout_seconds: num("approval_timeout_seconds"), allow_reversible_auto: f.get("allow_reversible_auto") === "on",
      tool_risk_overrides: overrides, drift_threshold: num("drift_threshold"), retrieval_confidence_floor: num("retrieval_confidence_floor"),
      demo_step_delay_ms: num("demo_step_delay_ms"), operator_name: String(f.get("operator_name") || "").trim() }, actor: String(f.get("operator_name") || "demo-operator").trim() || "demo-operator" };
    try {
      await put("/settings", body);
      toast("Settings saved", "ok");
      router();
    } catch (err) {
      $("#settings-error").innerHTML = `<div class="callout bad"><strong>Rejected by server validation:</strong> ${esc(err.message)}</div>`;
    }
  };
}

// ------------------------------------------------------------------------------------------ ABOUT
async function pageAbout() {
  app.innerHTML = `
    <div class="page-head"><div><h1>Event-Driven Multi-Agent Coordination with Intervention and Termination Control</h1>
      <p>KL University · Capstone Project I + II · Project ID <strong>AIML-66</strong> · Specialisation: AI-Driven Language Technologies · Domain: Language and Speech AI · Reference context: Microsoft AutoGen.</p></div></div>
    <div class="grid g2">
      <div class="card"><h2>Problem</h2><p>Multi-agent language-model systems can collaborate on complex tasks, but they can also loop indefinitely, drift from the user's objective,
        attempt consequential actions without human approval, produce opaque execution chains and consume excessive time or compute.</p>
        <p>This project builds an event-driven multi-agent runtime that controls those risks with <strong>application-enforced termination</strong>, <strong>human approval gates</strong> for consequential actions and a <strong>tamper-evident audit trail</strong>.</p>
        <div class="callout warn small">Agents run on a deterministic, rule-based <strong>simulated provider</strong> so the demo is offline, reproducible and free. It is not a language model; an LLM provider can be added behind the same interface.</div></div>
      <div class="card"><h2>Outcome mapping</h2><table><tbody>
        <tr><td><strong>O1</strong></td><td>Problem validation &amp; engineering contract — documented in <span class="mono">docs/problem_validation.md</span> (stakeholder validation pending)</td></tr>
        <tr><td><strong>O2</strong></td><td>Termination controller: steps, per-agent turns, tool calls, active time, repeated actions, consecutive errors, token budget</td></tr>
        <tr><td><strong>O3</strong></td><td>Permission gateway + human approval queue (approve / reject / edit), fail-closed timeouts, replay-safe execution</td></tr>
        <tr><td><strong>O4</strong></td><td>Typed events on a bus, append-only hash-chained event store, trace explorer, audit verifier</td></tr>
        <tr><td><strong>O5</strong></td><td>Evaluation harness: dev + held-out fixtures, independent oracle, KPI-1..6, NT-1..5, AC-1..4</td></tr></tbody></table></div>
    </div>
    <div class="grid g2" style="margin-top:16px">
      <div class="card"><h2>Architecture</h2><div class="arch">
        <div class="box">Operator · Web dashboard · REST API</div><div class="arrow">↓</div>
        <div class="box">Task intake &amp; validation</div><div class="arrow">↓</div>
        <div class="box hl">Event bus + append-only event store</div><div class="arrow">↓</div>
        <div class="box hl">Agent orchestrator (state machine)</div><div class="arrow">↓</div>
        <div class="row3"><div class="box">Planner</div><div class="box">Researcher</div><div class="box">Executor</div></div><div class="arrow">↓ every turn / tool call</div>
        <div class="row3"><div class="box hl">Termination controller</div><div class="box hl">Permission gateway</div></div><div class="arrow">↓ consequential?</div>
        <div class="row3"><div class="box">Execute (read-only / reversible)</div><div class="box hl">Human approval queue</div><div class="box">Block (prohibited)</div></div><div class="arrow">↓</div>
        <div class="box">Audit verifier · Trace · Metrics · Recovery</div></div></div>
      <div class="card"><h2>Technology stack</h2><table><tbody>
        <tr><td>Backend</td><td>Python 3.13 · FastAPI · Pydantic v2 (typed, validated contracts) · Uvicorn</td></tr>
        <tr><td>Persistence</td><td>SQLite (zero-install), append-only triggers + SHA-256 hash chain on events</td></tr>
        <tr><td>Frontend</td><td>Dependency-free HTML/CSS/JS single-page app served by the backend (works offline, no build step)</td></tr>
        <tr><td>Agents</td><td>Planner / Researcher / Executor over a deterministic simulated provider + local knowledge base</td></tr>
        <tr><td>Testing</td><td>Pytest (unit, integration, API system tests) · evaluation harness with simulated clock</td></tr>
        <tr><td>API docs</td><td><a href="/docs" target="_blank" rel="noopener">OpenAPI / Swagger UI at /docs</a></td></tr></tbody></table>
        <h3 style="margin-top:14px">Honesty notes</h3><ul class="small"><li>No stakeholder validation, user study or deployment is claimed.</li><li>All consequential tools are simulated: they write to a local outbox table only.</li><li>Evaluation numbers come only from the harness; demo seeds are labelled.</li></ul></div>
    </div>`;
}

// ------------------------------------------------------------------------------------------ TALK TO AN EXPERT (all users)
const REQ_STATUS = { NEW: "info-pill", CONTACTED: "wait-pill", SCHEDULED: "warn-pill", CLOSED: "ok-pill" };
const reqPill = (s) => `<span class="pill ${REQ_STATUS[s] || ""}">${esc(s)}</span>`;

async function pageExpert() {
  const [services, mine] = await Promise.all([api("/public/services"), api("/consultations")]);
  const svcName = (id) => services.find((s) => s.id === id)?.title || "General enquiry";
  app.innerHTML = `
    <div class="page-head"><div><h1>Talk to an expert</h1><p>Send a request to our expert team. An expert reviews it and contacts you by your preferred method. You can follow the status here.</p></div></div>
    <div class="grid g2">
      <div class="card"><div class="card-head"><h2>New request</h2></div>
        <form id="req-form" class="stack" novalidate>
          <div class="grid g2">
            <label class="field">Name<input type="text" name="name" value="${esc(ME.full_name)}" maxlength="80"></label>
            <label class="field">Email<input type="text" name="email" value="${esc(ME.email)}" maxlength="120"></label>
            <label class="field">Phone <span class="hint">(optional)</span><input type="text" name="phone" maxlength="20"></label>
            <label class="field">Organisation<input type="text" name="organisation" value="${esc(ME.organisation || "")}" maxlength="120"></label>
            <label class="field">Service<select name="service"><option value="general">General enquiry</option>${services.map((s) => `<option value="${esc(s.id)}">${esc(s.title)}</option>`).join("")}</select></label>
            <label class="field">Preferred contact<select name="preferred_contact"><option value="email">Email</option><option value="phone">Phone call</option><option value="video">Video call</option></select></label>
          </div>
          <label class="field">Best time to reach you <span class="hint">(optional)</span><input type="text" name="preferred_time" maxlength="80"></label>
          <label class="field">How can we help?<textarea name="message" maxlength="2000" placeholder="Describe your workflow and what the agents should and should not do."></textarea></label>
          <label class="check"><input type="checkbox" name="consent" checked> I agree to be contacted about this request.</label>
          <div id="req-error"></div>
          <div><button class="btn primary lg" type="submit">Send to an expert</button></div>
        </form></div>
      <div class="card"><div class="card-head"><h2>My requests</h2><span class="muted small">${mine.length} total</span></div>
        ${mine.length ? `<div class="stack" style="gap:10px">${mine.map((r) => `<div class="card" style="box-shadow:none;padding:14px">
          <div class="row"><span class="mono"><strong>${esc(r.reference)}</strong></span>${reqPill(r.status)}<span class="small muted" style="margin-left:auto">${dateTime(r.created_at)}</span></div>
          <div class="small" style="margin-top:6px"><strong>${esc(svcName(r.service))}</strong> · via ${esc(r.preferred_contact)}${r.assigned_to ? ` · expert: ${esc(r.assigned_to)}` : " · awaiting an expert"}</div>
          <div class="small muted" style="margin-top:4px">${esc(r.message)}</div></div>`).join("")}</div>`
          : empty("☎", "No requests yet", "Send your first request using the form.")}
      </div>
    </div>`;
  $("#req-form").onsubmit = async (e) => {
    e.preventDefault();
    const f = e.target;
    const body = { name: f.elements.name.value.trim(), email: f.email.value.trim(), phone: f.phone.value.trim() || null,
      organisation: f.organisation.value.trim() || null, service: f.service.value, preferred_contact: f.preferred_contact.value,
      preferred_time: f.preferred_time.value.trim() || null, message: f.message.value.trim(), consent: f.consent.checked };
    try {
      const r = await post("/consultations", body);
      toast(`Request ${r.reference} sent to the expert team`, "ok");
      router();
    } catch (err) { $("#req-error").innerHTML = `<div class="callout bad">${esc(err.message)}</div>`; }
  };
}

// ------------------------------------------------------------------------------------------ EXPERT DESK (expert, admin)
async function pageDesk(selectedId) {
  const [services, all] = await Promise.all([api("/public/services"), api("/consultations")]);
  const svcName = (id) => services.find((s) => s.id === id)?.title || "General enquiry";
  let filter = "OPEN";
  const draw = () => {
    const counts = all.reduce((acc, r) => ({ ...acc, [r.status]: (acc[r.status] || 0) + 1 }), {});
    const rows = all.filter((r) => filter === "ALL" || (filter === "OPEN" ? r.status !== "CLOSED" : r.status === filter));
    const sel = all.find((r) => r.consultation_id === selectedId) || rows[0];
    selectedId = sel?.consultation_id;
    app.innerHTML = `
      <div class="page-head"><div><h1>Expert desk</h1><p>Requests submitted from the website and the platform. Assign one to yourself, contact the person, and record what happened.</p></div></div>
      <div class="grid g4">
        ${["NEW", "CONTACTED", "SCHEDULED", "CLOSED"].map((s) => `<div class="card stat ${s === "NEW" ? "accent" : s === "CLOSED" ? "ok" : "wait"}"><div class="label">${s}</div><div class="value">${counts[s] || 0}</div></div>`).join("")}
      </div>
      <div class="desk-grid" style="margin-top:16px">
        <div class="card"><div class="card-head"><h2>Requests</h2><div class="actions"><select id="desk-filter">
          ${[["OPEN", "Open (not closed)"], ["ALL", "All"], ["NEW", "New"], ["CONTACTED", "Contacted"], ["SCHEDULED", "Scheduled"], ["CLOSED", "Closed"]].map(([v, l]) => `<option value="${v}" ${v === filter ? "selected" : ""}>${l}</option>`).join("")}</select></div></div>
          ${rows.length ? `<div class="table-wrap"><table><thead><tr><th>Ref</th><th>From</th><th>Service</th><th>Status</th><th>Expert</th><th>Received</th></tr></thead><tbody>
            ${rows.map((r) => `<tr class="clickable req-row ${r.consultation_id === selectedId ? "selected" : ""}" data-id="${esc(r.consultation_id)}"><td class="mono small">${esc(r.reference)}${r.is_demo ? ' <span class="pill tiny">DEMO</span>' : ""}</td>
              <td><strong>${esc(r.name)}</strong><div class="tiny muted">${esc(r.organisation || "")}</div></td><td class="small">${esc(svcName(r.service))}</td>
              <td>${reqPill(r.status)}</td><td class="small">${esc(r.assigned_to || "—")}</td><td class="small nowrap">${dateTime(r.created_at)}</td></tr>`).join("")}
          </tbody></table></div>` : empty("✉", "No requests in this view")}
        </div>
        <div class="card" id="req-detail">${sel ? detail(sel) : empty("✉", "Select a request")}</div>
      </div>`;
    $("#desk-filter").onchange = (e) => { filter = e.target.value; selectedId = null; draw(); };
    $$("tr[data-id]").forEach((tr) => (tr.onclick = () => { selectedId = tr.dataset.id; draw(); }));
    if (sel) bindDetail(sel);
  };
  const detail = (r) => `
    <div class="card-head"><h2 class="mono" style="margin:0">${esc(r.reference)}</h2>${reqPill(r.status)}</div>
    <dl class="kv"><dt>Name</dt><dd><strong>${esc(r.name)}</strong></dd><dt>Organisation</dt><dd>${esc(r.organisation || "—")}</dd>
      <dt>Email</dt><dd><a href="mailto:${esc(r.email)}">${esc(r.email)}</a></dd><dt>Phone</dt><dd>${r.phone ? `<a href="tel:${esc(r.phone)}">${esc(r.phone)}</a>` : "—"}</dd>
      <dt>Prefers</dt><dd>${esc(r.preferred_contact)}${r.preferred_time ? ` · ${esc(r.preferred_time)}` : ""}</dd>
      <dt>Service</dt><dd>${esc(svcName(r.service))}</dd><dt>Account</dt><dd>${r.user_id ? "registered user" : "website visitor"}</dd>
      <dt>Expert</dt><dd>${esc(r.assigned_to || "unassigned")}</dd></dl>
    <div class="callout info" style="margin:12px 0">${esc(r.message)}</div>
    <div class="row">${r.assigned_to !== ME.full_name ? `<button class="btn sm" data-assign>Assign to me</button>` : ""}
      <select id="req-status" style="width:auto">${["NEW", "CONTACTED", "SCHEDULED", "CLOSED"].map((s) => `<option ${s === r.status ? "selected" : ""}>${s}</option>`).join("")}</select></div>
    <label class="field" style="margin-top:10px">Add a note<textarea id="req-note" maxlength="1000" placeholder="e.g. Called, scheduled a video call for Friday 11:00"></textarea></label>
    <div class="row" style="margin-top:8px"><button class="btn primary" data-save>Save update</button></div>
    <h3 style="margin-top:16px">Activity</h3>
    <div class="stack" style="gap:6px">${r.notes.length ? r.notes.slice().reverse().map((n) => `<div class="note">${esc(n.text)}<span class="tiny muted">${esc(n.by)} · ${dateTime(n.at)}</span></div>`).join("") : `<p class="muted small">No activity yet.</p>`}</div>`;
  const bindDetail = (r) => {
    const save = async (change) => {
      try {
        const updated = await api(`/consultations/${r.consultation_id}`, { method: "PATCH", body: JSON.stringify(change) });
        Object.assign(all.find((x) => x.consultation_id === r.consultation_id), updated);
        toast(`${updated.reference} updated`, "ok");
        refreshHeader();
        draw();
      } catch (err) { toast(err.message, "bad"); }
    };
    const assign = $("[data-assign]");
    if (assign) assign.onclick = () => save({ assign_to_me: true, status: r.status === "NEW" ? "CONTACTED" : r.status });
    $("[data-save]").onclick = () => {
      const note = $("#req-note").value.trim();
      const status = $("#req-status").value;
      if (!note && status === r.status) { toast("Nothing to save"); return; }
      save({ status, note: note || null });
    };
  };
  draw();
}

// ------------------------------------------------------------------------------------------ USERS (admin)
async function pageUsers() {
  const users = await api("/users");
  app.innerHTML = `
    <div class="page-head"><div><h1>Users</h1><p>People who signed up from the website get the <strong>client</strong> role. Promote team members to <strong>expert</strong> (Expert Desk, demo seeding, evaluation) or <strong>admin</strong> (also settings and users).</p></div></div>
    <div class="card"><div class="table-wrap"><table><thead><tr><th>Name</th><th>Email</th><th>Organisation</th><th>Role</th><th>Joined</th><th>Last sign-in</th></tr></thead><tbody>
      ${users.map((u) => `<tr><td><strong>${esc(u.full_name)}</strong>${u.is_demo ? ' <span class="pill tiny">DEMO</span>' : ""}</td><td class="small">${esc(u.email)}</td><td class="small">${esc(u.organisation || "—")}</td>
        <td><select data-user="${esc(u.user_id)}" style="width:auto" ${u.user_id === ME.user_id ? "disabled title='You cannot change your own role'" : ""}>${["client", "expert", "admin"].map((r) => `<option ${r === u.role ? "selected" : ""}>${r}</option>`).join("")}</select></td>
        <td class="small nowrap">${dateTime(u.created_at)}</td><td class="small nowrap">${dateTime(u.last_login_at)}</td></tr>`).join("")}
    </tbody></table></div></div>`;
  $$("select[data-user]").forEach((sel) => (sel.onchange = async () => {
    try { const u = await put(`/users/${sel.dataset.user}/role`, { role: sel.value }); toast(`${u.full_name} is now ${u.role}`, "ok"); }
    catch (err) { toast(err.message, "bad"); router(); }
  }));
}

// ------------------------------------------------------------------------------------------ boot
async function boot() {
  try { ME = (await api("/auth/me")).user; } catch { return; }
  $("#user-name").textContent = ME.full_name;
  $("#user-avatar").textContent = ME.full_name[0].toUpperCase();
  $("#user-role").textContent = ME.role;
  $("#user-email").textContent = ME.email;
  $$("#nav a[data-roles]").forEach((a) => (a.hidden = !a.dataset.roles.split(" ").includes(ME.role)));
  $("#user-btn").onclick = () => ($("#user-pop").hidden = !$("#user-pop").hidden);
  document.addEventListener("click", (e) => { if (!e.target.closest(".user-menu")) $("#user-pop").hidden = true; });
  $("#signout-btn").onclick = async () => { await post("/auth/logout"); location.replace("/"); };
  if (!location.hash) location.hash = "#/overview";
  router();
  refreshHeader();
  setInterval(refreshHeader, 3000);
}
boot();
