// AgentSentinel public website: home page, sign in, sign up.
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

// ------------------------------------------------------------------------------ home
async function initHome() {
  $("#site-menu")?.addEventListener("click", () => $("#site-nav").classList.toggle("open"));
  $$("#site-nav a").forEach((a) => a.addEventListener("click", () => $("#site-nav").classList.remove("open")));

  const user = await currentUser();
  if (user) {
    $("#header-actions").innerHTML = `<span class="avatar-chip hide-sm"><span class="avatar">${esc(user.full_name[0])}</span>${esc(user.full_name.split(" ")[0])}</span>
      <a class="btn primary" href="/app">Open platform →</a>`;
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
    $("#service-grid").innerHTML = services.map((s) => `<article class="service"><div class="ic">${esc(s.icon)}</div><h3>${esc(s.title)}</h3>
      <p>${esc(s.summary)}</p><ul>${s.points.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>
      <a class="more" href="#expert" data-service="${esc(s.id)}">Talk to an expert about this →</a></article>`).join("");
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
      $("#expert-card").innerHTML = `<div class="success-card"><div class="tick">✓</div><h3>Request received</h3>
        <p>Your reference number is</p><div class="ref">${esc(r.reference)}</div>
        <p class="muted">An expert will review your request and contact you ${how}.${user ? ` You can follow its status under <a href="/app#/expert">Talk to an expert</a> in the platform.` : ` <a href="/signup">Create an account</a> to follow its status.`}</p></div>`;
    } catch (ex) {
      showError(err, ex.message);
      $("#expert-submit").disabled = false;
      $("#expert-submit").textContent = "Request a call with an expert";
    }
  });
}

// ------------------------------------------------------------------------------ sign in
async function initSignin() {
  if (await currentUser()) { location.replace(safeNext()); return; }
  const next = new URLSearchParams(location.search).get("next");
  if (next) $("#signup-link").href = `/signup?next=${encodeURIComponent(next)}`;
  const form = $("#signin-form");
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
