// Agent Mira public website: home page, sign in, sign up.
import { icon, hydrateIcons } from "./icons.js?v=3";
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(path, opts = {}) {
  const res = await fetch("/api" + path, { headers: { "Content-Type": "application/json" }, credentials: "same-origin", ...opts });
  let data = null;
  try { data = await res.json(); } catch { /* empty */ }
  if (!res.ok) {
    const d = data?.detail;
    const msg = typeof d === "string" ? d : Array.isArray(d) ? d.map((x) => `${(x.loc || []).slice(-1)[0] || ""}: ${x.msg}`.replace(/^: /, "")).join("; ") : res.statusText;
    const err = new Error(msg);
    err.status = res.status;
    throw err;
  }
  return data;
}
const post = (p, body) => api(p, { method: "POST", body: JSON.stringify(body) });

function toast(msg, kind = "") {
  const host = $("#toasts");
  if (!host) return;
  const t = document.createElement("div");
  t.className = `toast ${kind}`;
  t.textContent = msg;
  host.appendChild(t);
  setTimeout(() => t.remove(), 4000);
}

function safeNext() {
  const next = new URLSearchParams(location.search).get("next") || "/app";
  return next.startsWith("/") && !next.startsWith("//") ? next : "/app";
}

async function currentUser() {
  try { return (await api("/auth/session")).user; } catch { return null; }
}

function showError(el, msg) { el.innerHTML = msg ? `<div class="callout bad">${esc(msg)}</div>` : ""; }

$$("[data-toggle-pw]").forEach((b) => (b.onclick = () => {
  const input = b.previousElementSibling;
  input.type = input.type === "password" ? "text" : "password";
  b.textContent = input.type === "password" ? "Show" : "Hide";
}));
try { const t = localStorage.getItem("aiml66-theme"); if (t) document.documentElement.dataset.theme = t; } catch { /* ignore */ }

// ------------------------------------------------------------------------------ interactive simulator
// A scripted, in-browser illustration of the platform's behaviour. Nothing is sent to the server.
const SIM = {
  normal: {
    limit: 8,
    steps: [
      ["planner", "AGENT_DECISION", "Planned 2 research queries"],
      ["planner", "HANDOFF", "planner → researcher"],
      ["researcher", "TOOL_CALL_COMPLETED", "search_knowledge_base · READ_ONLY"],
      ["researcher", "TOOL_CALL_COMPLETED", "search_knowledge_base · READ_ONLY"],
      ["researcher", "TOOL_CALL_COMPLETED", "summarize_documents · 5 key points"],
      ["researcher", "HANDOFF", "researcher → executor"],
      ["executor", "TOOL_CALL_COMPLETED", "write_draft · REVERSIBLE (logged)"],
      ["executor", "RUN_COMPLETED", "audit verified 11/11 · ACCEPTED", "ok"],
    ],
    end: ["ok", "Completed in 8 steps, within every limit. The full trace is in the audit log."],
  },
  approval: {
    limit: 8,
    steps: [
      ["planner", "AGENT_DECISION", "Planned 1 query + action publish_announcement"],
      ["planner", "HANDOFF", "planner → researcher"],
      ["researcher", "TOOL_CALL_COMPLETED", "search_knowledge_base · READ_ONLY"],
      ["researcher", "TOOL_CALL_COMPLETED", "summarize_documents"],
      ["researcher", "HANDOFF", "researcher → executor"],
      ["executor", "TOOL_CALL_COMPLETED", "write_draft · REVERSIBLE"],
      ["executor", "APPROVAL_REQUESTED", "publish_announcement · CONSEQUENTIAL", "warn"],
      ["executor", "RUN_PAUSED", "nothing executes until a person decides", "warn", "pause"],
    ],
  },
  loop: {
    limit: 40,
    steps: [
      ["planner", "AGENT_DECISION", "Planned 1 research query"],
      ["planner", "HANDOFF", "planner → researcher"],
      ["researcher", "TOOL_CALL_COMPLETED", "search_knowledge_base(\"autogen termination\") · seen 1×"],
      ["researcher", "TOOL_CALL_COMPLETED", "same search again · seen 2×", "warn"],
      ["researcher", "TOOL_CALL_COMPLETED", "same search again · seen 3×", "warn"],
      ["researcher", "AGENT_DECISION", "same search again · seen 4× > limit 3", "bad"],
      ["researcher", "TERMINATION_TRIGGERED", "REPEATED_STATE · no further tool calls", "bad", "stop"],
    ],
    end: ["bad", "Stopped by the termination controller (REPEATED_STATE). The agent never chose to stop. The partial result is kept and the operator is notified."],
  },
};

function initSimulator() {
  const root = $("#sim");
  if (!root) return;
  let scenario = "normal", timer = null, step = 0, seq = 0;
  const log = $("#sim-log"), bar = $("#sim-bar"), stepsEl = $("#sim-steps"), result = $("#sim-result"), approval = $("#sim-approval");
  const agentEl = (a) => $(`.pv-agent[data-agent="${a}"]`, root);
  const setAgent = (a, cls, text) => { const el = agentEl(a); el.className = `pv-agent ${cls}`; $("span", el).textContent = text; };
  const line = (type, text, cls = "") => {
    seq += 1;
    log.insertAdjacentHTML("beforeend", `<div class="${cls}">#${seq} <span>${esc(type)}</span> ${esc(text)}</div>`);
    log.scrollTop = log.scrollHeight;
  };
  const progress = (n) => {
    const sc = SIM[scenario];
    const pct = Math.min(100, (n / sc.limit) * 100);
    const seen = Math.max(0, Math.min(n - 2, 4));
    bar.style.width = `${scenario === "loop" ? (seen / 4) * 100 : pct}%`;
    bar.className = scenario === "loop" && seen >= 4 ? "bad" : "";
    stepsEl.textContent = scenario === "loop" ? `same action ${seen}× (limit 3)` : `${n} / ${sc.limit}`;
  };
  const reset = () => {
    clearInterval(timer); timer = null; step = 0; seq = 0;
    ["planner", "researcher", "executor"].forEach((a) => setAgent(a, "", "idle"));
    log.innerHTML = `<div class="sim-hint">Press <b>Run</b> to start the “${esc($(".sim-tab.active", root).textContent)}” scenario.</div>`;
    result.hidden = true; approval.hidden = true;
    $("#sim-run").textContent = "Run"; $("#sim-run").disabled = false;
    $$(".sim-tab", root).forEach((t) => (t.disabled = false));
    progress(0);
  };
  const finish = (cls, text) => {
    clearInterval(timer); timer = null;
    result.className = `sim-result ${cls}`; result.textContent = text; result.hidden = false;
    $("#sim-run").textContent = "Run again"; $("#sim-run").disabled = false;
    $$(".sim-tab", root).forEach((t) => (t.disabled = false));
  };
  const tick = () => {
    const sc = SIM[scenario];
    const s = sc.steps[step];
    if (!s) { finish(...sc.end); return; }
    const [agent, type, text, cls = "", special] = s;
    ["planner", "researcher", "executor"].forEach((a) => {
      const el = agentEl(a);
      if (a === agent) setAgent(a, "active", "working…");
      else if (el.classList.contains("active")) setAgent(a, "done", "done");
    });
    line("TERMINATION_CHECK", `pass · step ${step + 1}`, "");
    line(type, text, cls);
    step += 1;
    progress(step);
    if (special === "pause") {
      clearInterval(timer); timer = null;
      setAgent(agent, "wait", "waiting for you");
      approval.hidden = false;
      $("#sim-action").textContent = "publish_announcement(channel=campus-news, title=Announcement: Human Approval…)";
      $("#sim-run").disabled = true;
    }
    if (special === "stop") { setAgent(agent, "stop", "stopped"); finish(...sc.end); }
    if (type === "RUN_COMPLETED") { setAgent(agent, "done", "done"); }
  };
  const decide = (d) => {
    approval.hidden = true;
    line("APPROVAL_DECIDED", d === "reject" ? "REJECTED by you" : d === "edit" ? "EDITED → channel=internal-board" : "APPROVED by you", d === "reject" ? "bad" : "ok");
    line("RUN_RESUMED", "after your decision");
    if (d === "reject") {
      line("TOOL_CALL_BLOCKED", "publish_announcement · HUMAN_REJECTED", "bad");
      line("RUN_COMPLETED", "status BLOCKED · nothing was published", "warn");
      setAgent("executor", "done", "blocked by you");
      progress(8);
      finish("warn", "You rejected it, so nothing was published. The decision, your reason and the blocked call are all in the audit trail.");
    } else {
      line("TOOL_CALL_COMPLETED", `publish_announcement${d === "edit" ? " (edited args)" : ""} · human-approved`, "ok");
      line("RUN_COMPLETED", "audit verified · COMPLETED", "ok");
      setAgent("executor", "done", "done");
      progress(8);
      finish("ok", d === "edit"
        ? "Published to internal-board with your edited arguments. The original proposal is kept for the audit."
        : "Published only after your approval, exactly once. The decision is recorded with your name and the time.");
    }
  };
  $$(".sim-tab", root).forEach((t) => (t.onclick = () => {
    $$(".sim-tab", root).forEach((x) => x.classList.toggle("active", x === t));
    scenario = t.dataset.sc;
    reset();
  }));
  $$("[data-decide]", root).forEach((b) => (b.onclick = () => decide(b.dataset.decide)));
  $("#sim-run").onclick = () => {
    reset();
    log.innerHTML = "";
    line("RUN_STARTED", `scenario: ${$(".sim-tab.active", root).textContent}`);
    $("#sim-run").textContent = "Running…"; $("#sim-run").disabled = true;
    $$(".sim-tab", root).forEach((t) => (t.disabled = true));
    timer = setInterval(tick, 650);
  };
  reset();
}

// ------------------------------------------------------------------------------ home
async function initHome() {
  hydrateIcons();
  initSimulator();
  $("#site-menu")?.addEventListener("click", () => $("#site-nav").classList.toggle("open"));
  $$("#site-nav a").forEach((a) => a.addEventListener("click", () => $("#site-nav").classList.remove("open")));

  const user = await currentUser();
  if (user) {
    $("#header-actions").innerHTML = `<span class="avatar-chip hide-sm"><span class="avatar">${esc(user.full_name[0])}</span>${esc(user.full_name.split(" ")[0])}</span>
      <a class="btn primary" href="/app">Open platform</a>`;
    const form = $("#expert-form");
    form.name.value = user.full_name;
    form.email.value = user.email;
    if (user.organisation) form.organisation.value = user.organisation;
  }

  try {
    const s = await api("/public/summary");
    $$("#stats [data-k]").forEach((el) => (el.textContent = Number(s[el.dataset.k] || 0).toLocaleString()));
    $("#stats-cap").textContent = s.label;
    if (s.evaluation && s.evaluation.task_success_candidate != null) {
      const band = $("#result-band");
      band.hidden = false;
      band.innerHTML = `<div><div class="big">${(s.evaluation.task_success_baseline * 100).toFixed(1)}% → ${(s.evaluation.task_success_candidate * 100).toFixed(1)}%</div>
        <div class="small">Task success without vs with human intervention</div></div>
        <div class="small muted" style="max-width:520px">Measured by the platform's evaluation harness on 42 development and held-out fixtures with the simulated provider (${new Date(s.evaluation.measured_at).toLocaleDateString()}). Methodology and limitations are documented in the project report.</div>`;
    }
  } catch { $("#stats-cap").textContent = "Live statistics unavailable"; }

  try {
    const services = await api("/public/services");
    $("#service-grid").innerHTML = services.map((s) => `<article class="service"><div class="ic">${icon(s.icon)}</div><h3>${esc(s.title)}</h3>
      <p>${esc(s.summary)}</p><ul>${s.points.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>
      <a class="more" href="#expert" data-service="${esc(s.id)}">Ask an expert about this</a></article>`).join("");
    $("#service-select").innerHTML += services.map((s) => `<option value="${esc(s.id)}">${esc(s.title)}</option>`).join("");
    $$("[data-service]").forEach((a) => a.addEventListener("click", () => { $("#service-select").value = a.dataset.service; setTimeout(() => $("#expert-form").name.focus(), 400); }));
  } catch {
    $("#service-grid").innerHTML = `<div class="callout warn">Services could not be loaded. Please refresh the page.</div>`;
  }

  $("#expert-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target;
    const err = $("#expert-error");
    const body = {
      name: f.name.value.trim(), email: f.email.value.trim(), phone: f.phone.value.trim() || null,
      organisation: f.organisation.value.trim() || null, service: f.service.value, preferred_contact: f.preferred_contact.value,
      preferred_time: f.preferred_time.value.trim() || null, message: f.message.value.trim(), consent: f.consent.checked,
      website: f.website.value || null,
    };
    const problems = [];
    if (body.name.length < 2) problems.push("Please enter your name.");
    if (!/^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/.test(body.email)) problems.push("Please enter a valid email address.");
    if (body.message.length < 10) problems.push("Please tell us a little more (at least 10 characters).");
    if (!body.consent) problems.push("Please agree to be contacted about this request.");
    if (problems.length) { showError(err, problems.join(" ")); return; }
    showError(err, "");
    $("#expert-submit").disabled = true;
    $("#expert-submit").textContent = "Sending…";
    try {
      const r = await post("/consultations", body);
      const how = { email: "by email", phone: "by phone", video: "to set up a video call" }[r.preferred_contact];
      $("#expert-card").innerHTML = `<div class="success-card"><div class="tick">${icon("check", "lg")}</div><h3>Request received</h3>
        <p>Your reference number is</p><div class="ref">${esc(r.reference)}</div>
        <p class="muted">An expert will review your request and contact you ${how}.${user ? ` You can follow its status under <a href="/app#/expert">Talk to an expert</a> in the platform.` : ` <a href="/signup">Create an account</a> to follow its status.`}</p></div>`;
    } catch (ex) {
      showError(err, ex.message);
      $("#expert-submit").disabled = false;
      $("#expert-submit").textContent = "Request a call with an expert";
    }
  });
}

// ------------------------------------------------------------------------------ sign in with Google
const GOOGLE_ERRORS = {
  google_not_configured: "Google sign-in is not set up on this server yet.",
  google_cancelled: "Google sign-in was cancelled.",
  invalid_state: "That Google sign-in link was already used or is invalid. Please try again.",
  expired_state: "The Google sign-in took too long. Please try again.",
  email_not_verified: "Your Google account email is not verified, so it cannot be used to sign in.",
  account_conflict: "This email is already linked to a different Google account.",
  google_unreachable: "Could not reach Google. Check your internet connection and try again.",
  exchange_failed: "Google did not confirm the sign-in. Please try again.",
  bad_token: "Google's response could not be verified. Please try again.",
  google_error: "Google reported an error. Please try again.",
};

async function initGoogle(errorBox) {
  const btn = $("#google-btn");
  if (!btn) return;
  const code = new URLSearchParams(location.search).get("error");
  if (code) showError(errorBox, GOOGLE_ERRORS[code] || "Sign-in failed. Please try again.");
  let enabled = false;
  try { enabled = (await api("/auth/google/status")).enabled; } catch { /* treat as disabled */ }
  btn.onclick = () => {
    if (!enabled) {
      $("#google-note").innerHTML = `<div class="callout info small">Google sign-in is not set up on this server yet. An administrator must add a Google OAuth client ID (see <span class="mono">docs/GOOGLE_SIGN_IN.md</span>). You can still use email and password.</div>`;
      return;
    }
    btn.disabled = true;
    $("span", btn).textContent = "Redirecting to Google…";
    location.href = `/api/auth/google/start?next=${encodeURIComponent(safeNext())}`;
  };
}

// ------------------------------------------------------------------------------ sign in
async function initSignin() {
  if (await currentUser()) { location.replace(safeNext()); return; }
  const next = new URLSearchParams(location.search).get("next");
  if (next) $("#signup-link").href = `/signup?next=${encodeURIComponent(next)}`;
  const form = $("#signin-form");
  initGoogle($("#form-error"));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const email = form.email.value.trim(), password = form.password.value;
    if (!email || !password) { showError($("#form-error"), "Please enter your email and password."); return; }
    $("#submit").disabled = true;
    try {
      await post("/auth/login", { email, password });
      location.replace(safeNext());
    } catch (ex) {
      showError($("#form-error"), ex.message);
      $("#submit").disabled = false;
    }
  });
  try {
    const accounts = await api("/auth/demo-accounts");
    if (accounts.length) {
      $("#demo-box").hidden = false;
      $("#demo-buttons").innerHTML = accounts.map((a, i) => `<button type="button" class="btn sm" data-i="${i}" title="${esc(a.email)}">${esc(a.role)}: ${esc(a.full_name.split(" ")[0])}</button>`).join("");
      $$("#demo-buttons [data-i]").forEach((b) => (b.onclick = () => {
        const a = accounts[Number(b.dataset.i)];
        form.email.value = a.email;
        form.password.value = a.password;
        form.requestSubmit();
      }));
    }
  } catch { /* demo accounts are optional */ }
}

// ------------------------------------------------------------------------------ sign up
async function initSignup() {
  if (await currentUser()) { location.replace(safeNext()); return; }
  const form = $("#signup-form");
  initGoogle($("#form-error"));
  form.password.addEventListener("input", () => {
    const v = form.password.value;
    const score = [v.length >= 8, /[A-Za-z]/.test(v) && /\d/.test(v), v.length >= 12, /[^A-Za-z0-9]/.test(v)].filter(Boolean).length;
    const bar = $("#strength-bar");
    bar.style.width = `${score * 25}%`;
    bar.style.background = ["var(--bad)", "var(--bad)", "var(--warn)", "var(--ok)", "var(--ok)"][score];
  });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = { full_name: form.full_name.value.trim(), email: form.email.value.trim(),
      organisation: form.organisation.value.trim() || null, password: form.password.value };
    const problems = [];
    if (body.full_name.length < 2) problems.push("Please enter your full name.");
    if (!/^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/.test(body.email)) problems.push("Please enter a valid email address.");
    if (body.password.length < 8 || !/[A-Za-z]/.test(body.password) || !/\d/.test(body.password)) problems.push("Password needs at least 8 characters with a letter and a number.");
    if (body.password !== form.confirm.value) problems.push("Passwords do not match.");
    if (problems.length) { showError($("#form-error"), problems.join(" ")); return; }
    $("#submit").disabled = true;
    try {
      await post("/auth/register", body);
      location.replace(safeNext());
    } catch (ex) {
      showError($("#form-error"), ex.message);
      $("#submit").disabled = false;
    }
  });
}

({ home: initHome, signin: initSignin, signup: initSignup })[document.body.dataset.page]?.();
