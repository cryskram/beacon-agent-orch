import { api, esc } from "/api.js";

const $ = (s) => document.querySelector(s);

const els = {
  pageError: $("#page-error"),
  pageLoading: $("#page-loading"),
  card: $("#incidents-card"),
  table: $("#incidents-table"),
  body: $("#incidents-body"),
  empty: $("#incidents-empty"),
  status: $("#incidents-status"),
  monitorFilter: $("#monitor-filter"),
};

let stateFilter = "open"; // open | resolved | all
let monitorId = ""; // "" = all
let rows = [];
let tickTimer = null;
let refreshTimer = null;

function showError(msg) {
  els.pageError.textContent = msg;
  els.pageError.hidden = false;
}

function localTime(iso) {
  try { return new Date(iso).toLocaleString(); } catch { return iso; }
}

function fmtDuration(seconds) {
  if (seconds == null || !isFinite(seconds) || seconds < 0) seconds = 0;
  const s = Math.floor(seconds);
  const days = Math.floor(s / 86400);
  const hrs = Math.floor((s % 86400) / 3600);
  const mins = Math.floor((s % 3600) / 60);
  const secs = s % 60;
  const parts = [];
  if (days) parts.push(`${days}d`);
  if (hrs) parts.push(`${hrs}h`);
  if (mins) parts.push(`${mins}m`);
  if (parts.length === 0) parts.push(`${secs}s`);
  return parts.join(" ");
}

function render() {
  els.card.hidden = false;
  els.pageLoading.hidden = true;
  els.status.hidden = true;

  if (rows.length === 0) {
    els.table.hidden = true;
    els.empty.hidden = false;
    return;
  }
  els.empty.hidden = true;
  els.table.hidden = false;
  els.body.replaceChildren();

  for (const inc of rows) {
    const tr = document.createElement("tr");
    tr.dataset.id = String(inc.id);

    // state
    const tdState = document.createElement("td");
    const pill = document.createElement("span");
    const open = !inc.resolved_at;
    pill.className = `pill ${open ? "down" : "up"}`;
    pill.textContent = open ? "open" : "resolved";
    tdState.append(pill);
    tr.append(tdState);

    // monitor name link
    const tdMon = document.createElement("td");
    const a = document.createElement("a");
    a.href = `/monitor.html?id=${encodeURIComponent(inc.monitor_id)}`;
    a.style.color = "var(--accent)";
    a.textContent = inc.monitor_name;
    tdMon.append(a);
    tr.append(tdMon);

    // started
    const tdStart = document.createElement("td");
    tdStart.textContent = localTime(inc.started_at);
    tr.append(tdStart);

    // duration
    const tdDur = document.createElement("td");
    tdDur.className = "duration";
    tdDur.dataset.started = inc.started_at;
    tdDur.dataset.resolved = inc.resolved_at || "";
    tdDur.dataset.duration = String(inc.duration_s ?? "");
    tdDur.textContent = computeDurationText(inc);
    tr.append(tdDur);

    // cause
    const tdCause = document.createElement("td");
    tdCause.style.maxWidth = "260px";
    tdCause.style.wordBreak = "break-word";
    tdCause.textContent = inc.cause || "";
    tr.append(tdCause);

    // acknowledged
    const tdAcked = document.createElement("td");
    tdAcked.textContent = inc.acknowledged ? "Yes" : "No";
    tr.append(tdAcked);

    // ack button
    const tdBtn = document.createElement("td");
    const isOpen = !inc.resolved_at;
    if (isOpen && !inc.acknowledged) {
      const btn = document.createElement("button");
      btn.className = "ack secondary";
      btn.textContent = "Acknowledge";
      btn.addEventListener("click", () => ackIncident(inc.id, btn));
      tdBtn.append(btn);
    }
    tr.append(tdBtn);

    els.body.append(tr);
  }
  updateDurations();
}

function computeDurationText(inc) {
  const open = !inc.resolved_at;
  let seconds;
  if (open) {
    seconds = (Date.now() - new Date(inc.started_at).getTime()) / 1000;
  } else {
    seconds = inc.duration_s;
  }
  return fmtDuration(seconds);
}

function updateDurations() {
  const cells = els.body.querySelectorAll("td.duration");
  cells.forEach((c) => {
    const resolved = c.dataset.resolved;
    if (resolved) return; // fixed
    const started = c.dataset.started;
    const seconds = (Date.now() - new Date(started).getTime()) / 1000;
    c.textContent = fmtDuration(seconds);
  });
}

async function loadMonitors() {
  try {
    const ms = await api("/monitors");
    const sel = els.monitorFilter;
    // keep first option
    for (const m of ms) {
      const opt = document.createElement("option");
      opt.value = String(m.id);
      opt.textContent = m.name;
      sel.append(opt);
    }
  } catch (e) {
    // non-fatal
  }
}

async function loadIncidents() {
  els.status.hidden = false;
  els.status.textContent = "Loading…";
  try {
    const params = new URLSearchParams();
    params.set("limit", "100");
    if (stateFilter === "open") params.set("open", "true");
    else if (stateFilter === "resolved") params.set("open", "false");
    if (monitorId) params.set("monitor_id", monitorId);
    const data = await api(`/incidents?${params.toString()}`);
    rows = data;
    render();
  } catch (e) {
    els.status.textContent = `Failed to load: ${esc(e.message || e)}`;
    els.status.hidden = false;
    els.pageLoading.hidden = true;
  }
}

async function ackIncident(id, btn) {
  btn.disabled = true;
  btn.textContent = "…";
  try {
    await api(`/incidents/${id}/ack`, { method: "POST" });
    await loadIncidents();
  } catch (e) {
    btn.disabled = false;
    btn.textContent = "Acknowledge";
    showError(`Ack failed: ${esc(e.message || e)}`);
  }
}

function bindEvents() {
  document.querySelectorAll(".switch button").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll(".switch button").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      stateFilter = b.dataset.state;
      loadIncidents();
    });
  });
  els.monitorFilter.addEventListener("change", () => {
    monitorId = els.monitorFilter.value;
    loadIncidents();
  });
}

async function init() {
  bindEvents();
  await loadMonitors();
  await loadIncidents();
  // ticking durations for open incidents
  tickTimer = setInterval(updateDurations, 1000);
  // auto refresh
  refreshTimer = setInterval(loadIncidents, 15000);
}

init();
