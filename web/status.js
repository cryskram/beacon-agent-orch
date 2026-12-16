import { api, esc } from "/api.js";

const $ = (id) => document.getElementById(id);
const banner = $("banner"), bannerTitle = $("banner-title"), bannerSub = $("banner-sub");
const updatedAt = $("updated-at"), pageError = $("page-error"), pageLoading = $("page-loading");

const BANNERS = {
  operational: ["operational", "All Systems Operational", "All monitored services are operating normally."],
  degraded: ["degraded", "Degraded Service", "Some services are experiencing issues. We are investigating."],
  major_outage: ["major_outage", "Major Outage", "A significant outage is affecting multiple services."],
};

function fmtPct(pct) {
  if (pct == null || Number.isNaN(Number(pct))) return "—";
  return `${Number(pct).toFixed(2)}%`;
}

function fmtDateTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? esc(iso) : d.toLocaleString();
}

function fmtDuration(s) {
  const sec = Math.round(Number(s) || 0);
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  if (h < 24) return m % 60 ? `${h}h ${m % 60}m` : `${h}h`;
  const d = Math.floor(h / 24);
  return h % 24 ? `${d}d ${h % 24}h` : `${d}d`;
}

function pill(status) {
  const s = ["up", "down", "unknown"].includes(status) ? status : "unknown";
  return `<span class="pill ${s}">${esc(s)}</span>`;
}

function barClass(pct) {
  if (pct == null) return "bar-none";
  if (pct >= 99.9) return "bar-good";
  if (pct >= 99) return "bar-ok";
  if (pct >= 95) return "bar-warn";
  return "bar-bad";
}

function barStrip(days) {
  const bars = (Array.isArray(days) ? days : []).map((day) => {
    const pct = day && day.uptime_pct != null ? Number(day.uptime_pct) : null;
    const label = pct == null ? "No data" : `${pct.toFixed(2)}%`;
    return `<div class="bar ${barClass(pct)}" title="${esc(day?.date ?? "")}: ${esc(label)}"></div>`;
  }).join("");
  return `<div class="bar-strip" role="img" aria-label="90-day uptime">${bars}</div>`;
}

function incidentCard(inc, ongoing) {
  const cause = inc.cause ? `<div class="incident-meta">${esc(inc.cause)}</div>` : "";
  const when = ongoing
    ? `Started ${esc(fmtDateTime(inc.started_at))} · ongoing for ${esc(fmtDuration(inc.duration_s))}`
    : `${esc(fmtDateTime(inc.started_at))} – ${esc(fmtDateTime(inc.resolved_at))} · ${esc(fmtDuration(inc.duration_s))}`;
  return `<article class="card incident">
    <div class="incident-top"><span class="incident-name">${esc(inc.monitor_name ?? "Unknown service")}</span>
    ${ongoing ? `<span class="pill down">ongoing</span>` : `<span class="pill up">resolved</span>`}</div>
    <div class="incident-meta">${when}</div>${cause}</article>`;
}

function render(data) {
  const [cls, title, sub] = BANNERS[data.overall] || ["unknown", "Status Unknown", "We could not determine the current service status."];
  banner.className = `banner ${cls}`;
  bannerTitle.textContent = title;
  bannerSub.textContent = sub;
  updatedAt.textContent = data.updated_at ? `Last updated ${new Date(data.updated_at).toLocaleString()}` : "";

  const monitors = Array.isArray(data.monitors) ? data.monitors : [];
  $("monitors-section").hidden = false;
  $("monitors-empty").hidden = monitors.length > 0;
  $("monitors-list").innerHTML = monitors.map((m) => `<article class="card monitor">
    <div class="monitor-top">
      <span class="monitor-name">${esc(m.name ?? "Unnamed service")}</span>
      ${m.in_maintenance ? `<span class="tag-maintenance">under maintenance</span>` : ""}
      <span class="uptime90">90-day uptime <b>${esc(fmtPct(m.uptime_90d))}</b></span>
      ${pill(m.status)}
    </div>
    ${barStrip(m.days)}
  </article>`).join("");

  const open = Array.isArray(data.open_incidents) ? data.open_incidents : [];
  $("open-section").hidden = false;
  $("open-empty").hidden = open.length > 0;
  $("open-list").innerHTML = open.map((i) => incidentCard(i, true)).join("");

  const recent = Array.isArray(data.recent_incidents) ? data.recent_incidents : [];
  $("recent-section").hidden = false;
  $("recent-empty").hidden = recent.length > 0;
  $("recent-list").innerHTML = recent.map((i) => incidentCard(i, false)).join("");
}

let loading = false;
let loaded = false;

async function load() {
  if (loading) return;
  loading = true;
  try {
    const data = await api("/status");
    loaded = true;
    pageError.hidden = true;
    pageLoading.hidden = true;
    render(data);
  } catch {
    if (loaded) {
      pageError.hidden = false;
      pageError.textContent = "Could not refresh status — showing the last loaded data.";
    } else {
      pageLoading.hidden = true;
      banner.className = "banner unknown";
      bannerTitle.textContent = "Status Unavailable";
      bannerSub.textContent = "We could not load the service status right now. Please try again shortly.";
    }
  } finally {
    loading = false;
  }
}

load();
setInterval(load, 60000);
