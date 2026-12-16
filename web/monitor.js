import { api, esc } from "/api.js";

const qs = new URLSearchParams(location.search);
const monitorId = qs.get("id");
const $ = (s) => document.querySelector(s);

const els = {
  pageError: $("#page-error"),
  pageLoading: $("#page-loading"),
  headerCard: $("#header-card"),
  mName: $("#m-name"),
  mPill: $("#m-pill"),
  mMeta: $("#m-meta"),
  btnPause: $("#btn-pause"),
  btnEdit: $("#btn-edit"),
  editForm: $("#edit-form"),
  eName: $("#e-name"),
  eType: $("#e-type"),
  eTarget: $("#e-target"),
  eInterval: $("#e-interval"),
  eTimeout: $("#e-timeout"),
  editError: $("#edit-error"),
  editOk: $("#edit-ok"),
  btnCancel: $("#btn-cancel"),
  pushCard: $("#push-card"),
  pushUrl: $("#push-url"),
  pushCurl: $("#push-curl"),
  btnCopyPush: $("#btn-copy-push"),
  statsCard: $("#stats-card"),
  statsStatus: $("#stats-status"),
  statsTiles: $("#stats-tiles"),
  chartsArea: $("#charts-area"),
  latencyChart: $("#latency-chart"),
  uptimeStrip: $("#uptime-strip"),
  chartEmpty: $("#chart-empty"),
  sUptime: $("#s-uptime"),
  sChecks: $("#s-checks"),
  sAvg: $("#s-avg"),
  sP50: $("#s-p50"),
  sP95: $("#s-p95"),
  sP99: $("#s-p99"),
  tagsCard: $("#tags-card"),
  tagsList: $("#tags-list"),
  tagsEmpty: $("#tags-empty"),
  tagInput: $("#tag-input"),
  btnAddTag: $("#btn-add-tag"),
  btnSaveTags: $("#btn-save-tags"),
  tagsError: $("#tags-error"),
  tagsOk: $("#tags-ok"),
  badgeCard: $("#badge-card"),
  badgeImg: $("#badge-img"),
  badgeMd: $("#badge-md"),
  btnCopyBadge: $("#btn-copy-badge"),
  resultsCard: $("#results-card"),
  resultsStatus: $("#results-status"),
  resultsTable: $("#results-table"),
  resultsBody: $("#results-body"),
  resultsEmpty: $("#results-empty"),
  resultsCount: $("#results-count"),
  incidentsCard: $("#incidents-card"),
  incidentsStatus: $("#incidents-status"),
  incidentsTable: $("#incidents-table"),
  incidentsBody: $("#incidents-body"),
  incidentsEmpty: $("#incidents-empty"),
};

let monitor = null;
let currentWindow = "24h";
let tags = [];
let historyCache = [];

function showError(msg) {
  els.pageError.textContent = msg;
  els.pageError.hidden = false;
}
function fmtLatency(v) {
  if (v == null) return "—";
  return v < 1000 ? `${Math.round(v)} ms` : `${(v / 1000).toFixed(2)} s`;
}
function pillHtml(status) {
  const cls = status === "up" ? "up" : status === "down" ? "down" : "unknown";
  return `<span class="pill ${cls}">${esc(status)}</span>`;
}
function localTime(iso) {
  try { return new Date(iso).toLocaleString(); } catch { return iso; }
}

function renderHeader(m) {
  els.headerCard.hidden = false;
  els.mName.textContent = m.name;
  els.mPill.className = `pill ${m.status === "up" ? "up" : m.status === "down" ? "down" : "unknown"}`;
  els.mPill.textContent = m.status;
  const last = m.last_checked_at ? localTime(m.last_checked_at) : "never";
  els.mMeta.replaceChildren();
  const add = (label, value, isCode) => {
    const s = document.createElement("span");
    s.append(document.createTextNode(label + " "));
    const v = isCode ? document.createElement("code") : document.createElement("b");
    v.textContent = value;
    s.append(v);
    els.mMeta.append(s);
  };
  add("Type", m.type); add("Target", m.target, true);
  [["Every", `${m.interval_s}s`], ["Timeout", `${m.timeout_s}s`], ["Enabled", m.enabled ? "yes" : "no"], ["Last check", last]].forEach(([k, v]) => {
    const s = document.createElement("span"); s.textContent = `${k} ${v}`; els.mMeta.append(s);
  });
  els.btnPause.textContent = m.enabled ? "Pause" : "Resume";
  // prefill edit
  els.eName.value = m.name;
  els.eType.value = m.type;
  els.eTarget.value = m.target;
  els.eInterval.value = m.interval_s;
  els.eTimeout.value = m.timeout_s;
}

function renderPush(m) {
  if (m.type !== "push") { els.pushCard.hidden = true; return; }
  const token = (m.config && m.config.token) || "";
  if (!token) { els.pushCard.hidden = true; return; }
  els.pushCard.hidden = false;
  const url = `${location.origin}/api/push/${token}`;
  els.pushUrl.textContent = url;
  els.pushCurl.textContent = `curl -X POST "${url}"`;
}

function renderStats(data) {
  els.statsStatus.hidden = true;
  els.statsTiles.hidden = false;
  const up = data.uptime_pct;
  els.sUptime.textContent = up == null ? "—" : `${up.toFixed(2)}%`;
  els.sChecks.textContent = `${data.up_checks}/${data.checks}`;
  const l = data.latency_ms || {};
  els.sAvg.textContent = fmtLatency(l.avg);
  els.sP50.textContent = fmtLatency(l.p50);
  els.sP95.textContent = fmtLatency(l.p95);
  els.sP99.textContent = fmtLatency(l.p99);
}

function renderCharts(history) {
  historyCache = history;
  const hasData = history.some((b) => b.checks > 0);
  if (!hasData) {
    els.chartsArea.hidden = false;
    els.latencyChart.replaceChildren();
    els.uptimeStrip.replaceChildren();
    els.chartEmpty.hidden = false;
    return;
  }
  els.chartsArea.hidden = false;
  els.chartEmpty.hidden = true;
  drawLatency(history);
  drawUptimeStrip(history);
}

function drawLatency(history) {
  const pts = history
    .map((b, i) => ({ x: i, y: b.avg_latency_ms, start: b.start }))
    .filter((p) => p.y != null);
  const W = 800, H = 180, padL = 44, padR = 12, padT = 12, padB = 24;
  const innerW = W - padL - padR, innerH = H - padT - padB;
  if (pts.length === 0) {
    els.latencyChart.replaceChildren();
    const p = document.createElement("p"); p.className = "muted"; p.textContent = "No latency data for this window.";
    els.latencyChart.append(p);
    return;
  }
  const maxY = Math.max(...pts.map((p) => p.y)) * 1.1 || 1;
  const minY = 0;
  const xScale = (i) => padL + (i / Math.max(history.length - 1, 1)) * innerW;
  const yScale = (v) => padT + innerH - ((v - minY) / (maxY - minY)) * innerH;

  // build polyline skipping nulls: break into segments
  let segments = [];
  let cur = [];
  for (let i = 0; i < history.length; i++) {
    const v = history[i].avg_latency_ms;
    if (v != null) cur.push(`${xScale(i)},${yScale(v)}`);
    else { if (cur.length) segments.push(cur.join(" ")); cur = []; }
  }
  if (cur.length) segments.push(cur.join(" "));

  // ticks
  const yTicks = 4;
  let grid = "";
  for (let t = 0; t <= yTicks; t++) {
    const v = minY + (maxY - minY) * (t / yTicks);
    const y = yScale(v);
    grid += `<line x1="${padL}" x2="${W - padR}" y1="${y}" y2="${y}" stroke="var(--line)" stroke-width="1" opacity="0.6"/>`;
    grid += `<text x="${padL - 6}" y="${y + 4}" text-anchor="end" font-size="10" fill="var(--muted)">${Math.round(v)}</text>`;
  }
  // x labels: first, mid, last
  const xLabels = [0, Math.floor(history.length / 2), history.length - 1];
  let xText = "";
  for (const i of xLabels) {
    const d = new Date(history[i].start);
    const label = d.toLocaleTimeString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
    xText += `<text x="${xScale(i)}" y="${H - 4}" text-anchor="middle" font-size="10" fill="var(--muted)">${esc(label)}</text>`;
  }

  // Build SVG via DOM to avoid innerHTML with user data
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "Latency chart");
  // grid + ticks (safe: numbers only)
  for (let t = 0; t <= yTicks; t++) {
    const v = minY + (maxY - minY) * (t / yTicks);
    const y = yScale(v);
    const line = document.createElementNS(NS, "line");
    line.setAttribute("x1", padL); line.setAttribute("x2", W - padR); line.setAttribute("y1", y); line.setAttribute("y2", y);
    line.setAttribute("stroke", "var(--line)"); line.setAttribute("stroke-width", "1"); line.setAttribute("opacity", "0.6");
    svg.append(line);
    const txt = document.createElementNS(NS, "text");
    txt.setAttribute("x", padL - 6); txt.setAttribute("y", y + 4); txt.setAttribute("text-anchor", "end");
    txt.setAttribute("font-size", "10"); txt.setAttribute("fill", "var(--muted)"); txt.textContent = String(Math.round(v));
    svg.append(txt);
  }
  for (const pts of segments) {
    const pl = document.createElementNS(NS, "polyline");
    pl.setAttribute("fill", "none"); pl.setAttribute("stroke", "var(--accent)"); pl.setAttribute("stroke-width", "2");
    pl.setAttribute("points", pts);
    svg.append(pl);
  }
  for (const p of pts) {
    const cx = xScale(p.x), cy = yScale(p.y);
    const c = document.createElementNS(NS, "circle");
    c.setAttribute("cx", cx); c.setAttribute("cy", cy); c.setAttribute("r", "3");
    c.setAttribute("fill", "var(--accent)"); c.setAttribute("stroke", "var(--panel)"); c.setAttribute("stroke-width", "1");
    const title = document.createElementNS(NS, "title"); title.textContent = `${localTime(p.start)} — ${Math.round(p.y)} ms`;
    c.append(title); svg.append(c);
  }
  for (const i of xLabels) {
    const d = new Date(history[i].start);
    const label = d.toLocaleTimeString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
    const txt = document.createElementNS(NS, "text");
    txt.setAttribute("x", xScale(i)); txt.setAttribute("y", H - 4); txt.setAttribute("text-anchor", "middle");
    txt.setAttribute("font-size", "10"); txt.setAttribute("fill", "var(--muted)"); txt.textContent = label;
    svg.append(txt);
  }
  const ax1 = document.createElementNS(NS, "line");
  ax1.setAttribute("x1", padL); ax1.setAttribute("x2", W - padR); ax1.setAttribute("y1", padT + innerH); ax1.setAttribute("y2", padT + innerH);
  ax1.setAttribute("stroke", "var(--line)"); svg.append(ax1);
  const ax2 = document.createElementNS(NS, "line");
  ax2.setAttribute("x1", padL); ax2.setAttribute("x2", padL); ax2.setAttribute("y1", padT); ax2.setAttribute("y2", padT + innerH);
  ax2.setAttribute("stroke", "var(--line)"); svg.append(ax2);
  els.latencyChart.replaceChildren(svg);
}

function drawUptimeStrip(history) {
  els.uptimeStrip.replaceChildren();
  for (const b of history) {
    const div = document.createElement("div");
    const pct = b.uptime_pct;
    let cls = "bar-empty", title = `${localTime(b.start)} — no data`;
    if (b.checks > 0) {
      if (pct == null) cls = "bar-empty";
      else if (pct >= 99) cls = "bar-up";
      else if (pct >= 95) cls = "bar-up";
      else if (pct > 0) cls = "bar-down";
      else cls = "bar-down";
      title = `${localTime(b.start)} — ${pct == null ? "n/a" : pct.toFixed(1) + "%"} (${b.checks} checks)`;
      if (pct != null && pct < 100 && pct > 0) div.style.opacity = String(0.5 + pct / 200);
    }
    div.className = cls;
    const t = document.createElement("title");
    // title inside div not valid; use title attribute
    div.title = title;
    els.uptimeStrip.appendChild(div);
  }
}

function renderResults(rows) {
  els.resultsCard.hidden = false;
  els.resultsStatus.hidden = true;
  els.resultsCount.textContent = `(${rows.length})`;
  if (rows.length === 0) { els.resultsEmpty.hidden = false; return; }
  els.resultsTable.hidden = false;
  els.resultsBody.replaceChildren();
  for (const r of rows) {
    const tr = document.createElement("tr");
    const tdOk = document.createElement("td"); const pill = document.createElement("span");
    pill.className = r.ok ? "pill up" : "pill down"; pill.textContent = r.ok ? "ok" : "fail"; tdOk.append(pill); tr.append(tdOk);
    const tdTs = document.createElement("td"); tdTs.textContent = localTime(r.ts); tr.append(tdTs);
    const tdLat = document.createElement("td"); tdLat.textContent = r.latency_ms == null ? "—" : fmtLatency(r.latency_ms); tr.append(tdLat);
    const tdCode = document.createElement("td"); tdCode.textContent = r.status_code == null ? "—" : String(r.status_code); tr.append(tdCode);
    const tdErr = document.createElement("td"); tdErr.className = "muted"; tdErr.style.maxWidth = "280px"; tdErr.style.wordBreak = "break-word";
    tdErr.textContent = r.error || ""; tr.append(tdErr);
    els.resultsBody.append(tr);
  }
}

function renderIncidents(rows) {
  els.incidentsCard.hidden = false;
  els.incidentsStatus.hidden = true;
  if (rows.length === 0) { els.incidentsEmpty.hidden = false; return; }
  els.incidentsTable.hidden = false;
  els.incidentsBody.replaceChildren();
  for (const inc of rows) {
    const tr = document.createElement("tr");
    const tdId = document.createElement("td"); const a = document.createElement("a"); a.href = "/incidents.html"; a.style.color = "var(--accent)"; a.textContent = String(inc.id); tdId.append(a); tr.append(tdId);
    const tdStart = document.createElement("td"); tdStart.textContent = localTime(inc.started_at); tr.append(tdStart);
    const tdRes = document.createElement("td");
    if (inc.resolved_at) tdRes.textContent = localTime(inc.resolved_at);
    else { const p = document.createElement("span"); p.className = "pill down"; p.textContent = "open"; tdRes.append(p); }
    tr.append(tdRes);
    const tdCause = document.createElement("td"); tdCause.style.maxWidth = "260px"; tdCause.style.wordBreak = "break-word"; tdCause.textContent = inc.cause || ""; tr.append(tdCause);
    const tdStat = document.createElement("td"); const sp = document.createElement("span"); sp.className = inc.resolved_at ? "pill up" : "pill down"; sp.textContent = inc.resolved_at ? "resolved" : "open"; tdStat.append(sp); tr.append(tdStat);
    els.incidentsBody.append(tr);
  }
}

function renderTags(list) {
  tags = [...list];
  els.tagsCard.hidden = false;
  els.tagsList.replaceChildren();
  if (tags.length === 0) els.tagsEmpty.hidden = false; else els.tagsEmpty.hidden = true;
  for (const t of tags) {
    const span = document.createElement("span");
    span.className = "chip";
    span.append(document.createTextNode(t + " "));
    const btn = document.createElement("button");
    btn.setAttribute("aria-label", `remove ${t}`); btn.dataset.tag = t; btn.textContent = "×";
    btn.addEventListener("click", () => { tags = tags.filter((x) => x !== t); renderTags(tags); });
    span.append(btn);
    els.tagsList.append(span);
  }
}

function renderBadge() {
  els.badgeCard.hidden = false;
  const src = `/api/monitors/${monitorId}/badge.svg?window=${currentWindow}`;
  els.badgeImg.src = src;
  els.badgeImg.alt = "uptime badge";
  const md = `[![Beacon uptime](${location.origin}${src})](${location.origin}/monitor.html?id=${monitorId})`;
  els.badgeMd.textContent = md;
}

async function fetchMonitor() {
  const m = await api(`/monitors/${monitorId}`);
  monitor = m;
  renderHeader(m);
  renderPush(m);
  renderBadge();
}

async function fetchStatsAndHistory() {
  els.statsCard.hidden = false;
  els.statsStatus.hidden = false;
  els.statsStatus.textContent = "Loading…";
  els.statsTiles.hidden = true;
  els.chartsArea.hidden = true;
  try {
    const [stats, history] = await Promise.all([
      api(`/monitors/${monitorId}/stats?window=${currentWindow}`),
      api(`/monitors/${monitorId}/history?window=${currentWindow}`),
    ]);
    renderStats(stats);
    renderCharts(history);
  } catch (e) {
    if (String(e).includes("404")) {
      els.statsCard.hidden = true;
      return;
    }
    els.statsStatus.textContent = `Failed to load stats: ${esc(e.message || e)}`;
    els.statsStatus.hidden = false;
  }
}

async function fetchResults() {
  els.resultsCard.hidden = false;
  try {
    const rows = await api(`/monitors/${monitorId}/results?limit=50`);
    renderResults(rows);
  } catch (e) {
    if (String(e).includes("404")) { els.resultsCard.hidden = true; return; }
    els.resultsStatus.textContent = `Failed to load: ${esc(e.message || e)}`;
    els.resultsStatus.hidden = false;
  }
}

async function fetchIncidents() {
  els.incidentsCard.hidden = false;
  try {
    const rows = await api(`/incidents?monitor_id=${monitorId}`);
    renderIncidents(rows);
  } catch (e) {
    if (String(e).includes("404")) { els.incidentsCard.hidden = true; return; }
    els.incidentsStatus.textContent = `Failed to load: ${esc(e.message || e)}`;
    els.incidentsStatus.hidden = false;
  }
}

async function fetchTags() {
  try {
    const data = await api(`/monitors/${monitorId}/tags`);
    renderTags(data.tags || []);
  } catch (e) {
    if (String(e).includes("404")) { els.tagsCard.hidden = true; return; }
    els.tagsError.textContent = `Failed to load tags: ${esc(e.message || e)}`;
    els.tagsError.hidden = false;
    els.tagsCard.hidden = false;
  }
}

function bindEvents() {
  document.querySelectorAll(".switch button").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll(".switch button").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      currentWindow = b.dataset.win;
      renderBadge();
      fetchStatsAndHistory();
    });
  });

  els.btnPause.addEventListener("click", async () => {
    const action = monitor && monitor.enabled ? "pause" : "resume";
    els.btnPause.disabled = true;
    try {
      const updated = await api(`/monitors/${monitorId}/${action}`, { method: "POST" });
      monitor = updated;
      renderHeader(updated);
      renderPush(updated);
    } catch (e) {
      showError(`Failed to ${action}: ${e.message || e}`);
    } finally { els.btnPause.disabled = false; }
  });

  els.btnEdit.addEventListener("click", () => {
    els.editForm.hidden = !els.editForm.hidden;
    els.editOk.hidden = true;
    els.editError.hidden = true;
  });
  els.btnCancel.addEventListener("click", () => {
    els.editForm.hidden = true;
    if (monitor) {
      els.eName.value = monitor.name;
      els.eType.value = monitor.type;
      els.eTarget.value = monitor.target;
      els.eInterval.value = monitor.interval_s;
      els.eTimeout.value = monitor.timeout_s;
    }
  });
  els.editForm.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    els.editError.hidden = true;
    const payload = {
      name: els.eName.value.trim(),
      type: els.eType.value,
      target: els.eTarget.value.trim(),
      interval_s: parseInt(els.eInterval.value, 10),
      timeout_s: parseFloat(els.eTimeout.value),
    };
    if (!payload.name) { els.editError.textContent = "Name is required."; els.editError.hidden = false; return; }
    try {
      const updated = await api(`/monitors/${monitorId}`, { method: "PATCH", body: payload });
      monitor = updated;
      renderHeader(updated);
      renderPush(updated);
      els.editOk.hidden = false;
      setTimeout(() => els.editOk.hidden = true, 2000);
    } catch (e) {
      els.editError.textContent = e.message || String(e);
      els.editError.hidden = false;
    }
  });

  els.btnAddTag.addEventListener("click", () => {
    const v = els.tagInput.value.trim().toLowerCase();
    if (!v) return;
    if (!/^[a-z0-9][a-z0-9_-]{0,49}$/.test(v)) {
      els.tagsError.textContent = "Tag must match ^[a-z0-9][a-z0-9_-]{0,49}$";
      els.tagsError.hidden = false;
      return;
    }
    els.tagsError.hidden = true;
    if (!tags.includes(v)) {
      tags.push(v);
      tags.sort();
      renderTags(tags);
    }
    els.tagInput.value = "";
  });
  els.tagInput.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); els.btnAddTag.click(); } });
  els.btnSaveTags.addEventListener("click", async () => {
    els.tagsError.hidden = true;
    els.tagsOk.hidden = true;
    try {
      const data = await api(`/monitors/${monitorId}/tags`, { method: "PUT", body: { tags } });
      renderTags(data.tags || tags);
      els.tagsOk.hidden = false;
      setTimeout(() => els.tagsOk.hidden = true, 2000);
    } catch (e) {
      els.tagsError.textContent = e.message || String(e);
      els.tagsError.hidden = false;
    }
  });

  els.btnCopyBadge.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(els.badgeMd.textContent); els.btnCopyBadge.textContent = "Copied!"; setTimeout(() => els.btnCopyBadge.textContent = "Copy", 1500); } catch { /* ignore */ }
  });
  els.btnCopyPush.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(els.pushUrl.textContent); els.btnCopyPush.textContent = "Copied!"; setTimeout(() => els.btnCopyPush.textContent = "Copy", 1500); } catch { /* ignore */ }
  });
}

async function init() {
  if (!monitorId) {
    els.pageLoading.hidden = true;
    showError("Missing ?id= — open this page as /monitor.html?id=ID");
    return;
  }
  bindEvents();
  try {
    await fetchMonitor();
    els.pageLoading.hidden = true;
  } catch (e) {
    els.pageLoading.hidden = true;
    showError(`Monitor #${esc(monitorId)} not found or failed to load (${esc(e.message || e)})`);
    return;
  }
  // fire remaining in parallel; each hides itself on 404
  fetchStatsAndHistory();
  fetchResults();
  fetchIncidents();
  fetchTags();
}

init();
