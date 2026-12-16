import { api, esc } from "/api.js";

const $ = (selector) => document.querySelector(selector);
let createdKey = "";
let channels = [];
let maintenanceWindows = [];
let monitors = [];

function errorMessage(error) {
  const raw = String(error?.message || error);
  const match = raw.match(/^(\d{3})\s+([\s\S]*)$/);
  if (!match) return raw;
  try {
    const detail = JSON.parse(match[2]).detail;
    if (typeof detail === "string") return `${match[1]}: ${detail}`;
    if (Array.isArray(detail)) return `${match[1]}: ${detail.map((item) => item.msg || JSON.stringify(item)).join("; ")}`;
  } catch {
    return raw;
  }
  return raw;
}

function is404(error) {
  return /^404\b/.test(String(error?.message || error));
}

function h(tag, attributes = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (name === "class") element.className = value;
    else if (["checked", "disabled", "hidden"].includes(name)) element[name] = Boolean(value);
    else element.setAttribute(name, String(value));
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    element.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return element;
}

function pill(text, color) {
  return h("span", { class: `pill ${color}` }, text);
}

function emptyState(text) {
  return h("p", { class: "empty" }, text);
}

function showNotice(message, kind = "success") {
  const notice = $("#action-status");
  notice.textContent = message;
  notice.className = `notice ${kind}`;
  notice.hidden = false;
}

function fmtDate(value) {
  if (!value) return "Never";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString();
}

async function fetchText(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  const key = localStorage.getItem("beacon_api_key");
  if (key) headers["X-API-Key"] = key;
  const response = await fetch(`/api${path}`, { ...opts, headers });
  if (!response.ok) throw new Error(`${response.status} ${await response.text()}`);
  return response.text();
}

async function withBusy(button, action, label = "Working…") {
  const original = button.textContent;
  button.disabled = true;
  button.textContent = label;
  try {
    await action();
  } catch (error) {
    showNotice(errorMessage(error), "error");
  } finally {
    if (button.isConnected) {
      button.disabled = false;
      button.textContent = original;
    }
  }
}

async function loadSection(id, loader) {
  const section = $(`#${id}-section`);
  const content = section.querySelector(".feature-content");
  const state = section.querySelector(".feature-state");
  section.hidden = false;
  content.hidden = true;
  state.hidden = false;
  state.className = "feature-state muted";
  state.textContent = "Loading…";
  try {
    await loader();
    state.hidden = true;
    content.hidden = false;
  } catch (error) {
    if (is404(error)) {
      section.hidden = true;
      return;
    }
    content.hidden = true;
    state.hidden = false;
    state.className = "feature-state error";
    state.textContent = `Could not load this section: ${errorMessage(error)}`;
  }
}

function updateLocalKeyDescription() {
  const saved = Boolean(localStorage.getItem("beacon_api_key"));
  $("#local-key-description").textContent = saved
    ? "A key is saved in this browser and sent as X-API-Key with every API request."
    : "No browser key is saved. Paste a key to authenticate API requests.";
  $("#local-key-input").placeholder = saved ? "Paste a replacement API key" : "Paste an API key";
}

function renderApiKeys(keys) {
  const list = $("#api-key-list");
  if (!keys.length) {
    list.replaceChildren(emptyState("No API keys yet. Create one for your first API client."));
    return;
  }
  list.replaceChildren(...keys.map((key) => {
    const details = h("div", {},
      h("div", { class: "item-title" }, key.name, pill(key.revoked ? "revoked" : "active", key.revoked ? "down" : "up")),
      h("p", { class: "item-meta" }, `Prefix ${key.prefix} · Created ${fmtDate(key.created_at)} · Last used ${fmtDate(key.last_used_at)}`),
    );
    const actions = key.revoked ? null : h("div", { class: "item-actions" },
      h("button", { class: "small danger", type: "button", "data-revoke-key": key.id }, "Revoke"),
    );
    return h("article", { class: "item" }, h("div", { class: "item-head" }, details, actions));
  }));
}

async function loadApiKeys() {
  await loadSection("api-keys", async () => renderApiKeys(await api("/api-keys")));
}

function channelDestination(channel) {
  const config = channel.config || {};
  if (channel.type === "webhook") return config.url || "No webhook URL configured";
  if (channel.type === "slack") return config.webhook_url || "No Slack webhook configured";
  return config.to || "No recipient configured";
}

function renderChannels() {
  const list = $("#channel-list");
  if (!channels.length) {
    list.replaceChildren(emptyState("No notification channels. Add one to receive incident alerts."));
    return;
  }
  list.replaceChildren(...channels.map((channel) => {
    const details = h("div", {},
      h("div", { class: "item-title" }, channel.name, pill(channel.enabled ? "enabled" : "disabled", channel.enabled ? "up" : "unknown")),
      h("p", { class: "item-meta" }, `${channel.type} · ${channelDestination(channel)}`),
    );
    const toggle = h("label", { class: "toggle" },
      h("input", { type: "checkbox", "data-channel-toggle": "", checked: channel.enabled, "aria-label": `Enable ${channel.name}` }),
      " Enabled",
    );
    const actions = h("div", { class: "item-actions" },
      toggle,
      h("button", { class: "small secondary", type: "button", "data-channel-action": "test" }, "Send test"),
      h("button", { class: "small secondary", type: "button", "data-channel-action": "deliveries" }, "Last deliveries"),
      h("button", { class: "small danger", type: "button", "data-channel-action": "delete" }, "Delete"),
    );
    return h("article", { class: "item", "data-channel-id": channel.id },
      h("div", { class: "item-head" }, details, actions),
      h("p", { class: "test-result", role: "status", hidden: true }),
      h("div", { class: "deliveries", hidden: true }),
    );
  }));
}

async function loadChannels() {
  await loadSection("channels", async () => {
    channels = await api("/channels");
    renderChannels();
  });
}

function updateChannelFields() {
  const type = $("#channel-type").value;
  document.querySelectorAll(".channel-config").forEach((group) => {
    const visible = group.dataset.channelType === type;
    group.hidden = !visible;
    group.querySelectorAll("input").forEach((input) => {
      input.required = visible && input.id !== "webhook-secret";
      input.disabled = !visible;
    });
  });
}

function channelConfig(type) {
  if (type === "webhook") {
    const secret = $("#webhook-secret").value.trim();
    const config = { url: $("#webhook-url").value.trim() };
    if (secret) config.secret = secret;
    return config;
  }
  if (type === "slack") return { webhook_url: $("#slack-webhook-url").value.trim() };
  return { to: $("#email-to").value.trim() };
}

async function loadDeliveries(id, container) {
  container.replaceChildren(h("p", { class: "hint" }, "Loading deliveries…"));
  try {
    const deliveries = await api(`/channels/${id}/deliveries`);
    if (!deliveries.length) {
      container.replaceChildren(h("p", { class: "hint" }, "No deliveries recorded for this channel."));
      return;
    }
    container.replaceChildren(...deliveries.map((delivery) => h("div", { class: "delivery" },
      pill(delivery.ok ? "sent" : "failed", delivery.ok ? "up" : "down"),
      h("span", {}, delivery.event),
      h("span", { class: "muted" }, fmtDate(delivery.ts)),
      delivery.error ? h("span", { class: "error-text" }, delivery.error) : null,
    )));
  } catch (error) {
    container.replaceChildren(h("p", { class: "error" }, errorMessage(error)));
  }
}

function windowState(window) {
  const now = Date.now();
  if (now < new Date(window.starts_at).getTime()) return ["scheduled", "unknown"];
  if (now >= new Date(window.ends_at).getTime()) return ["ended", "down"];
  return ["active", "up"];
}

function renderMaintenance() {
  const list = $("#maintenance-list");
  const names = new Map(monitors.map((monitor) => [monitor.id, monitor.name]));
  const select = $("#maintenance-monitor");
  const selected = select.value;
  select.replaceChildren(
    h("option", { value: "" }, "All monitors"),
    ...monitors.map((monitor) => h("option", { value: monitor.id }, monitor.name)),
  );
  select.value = selected;
  if (!maintenanceWindows.length) {
    list.replaceChildren(emptyState("No maintenance windows scheduled."));
    return;
  }
  list.replaceChildren(...maintenanceWindows.map((window) => {
    const [state, color] = windowState(window);
    const monitor = window.monitor_id == null ? "All monitors" : names.get(window.monitor_id) || `Monitor #${window.monitor_id}`;
    const reason = window.reason ? ` · ${window.reason}` : "";
    const details = h("div", {},
      h("div", { class: "item-title" }, monitor, pill(state, color)),
      h("p", { class: "item-meta" }, `${fmtDate(window.starts_at)} → ${fmtDate(window.ends_at)}${reason}`),
    );
    const actions = h("div", { class: "item-actions" },
      h("button", { class: "small danger", type: "button", "data-delete-window": window.id }, "Delete"),
    );
    return h("article", { class: "item" }, h("div", { class: "item-head" }, details, actions));
  }));
}

async function loadMaintenance() {
  await loadSection("maintenance", async () => {
    const [windows, monitorData] = await Promise.all([
      api("/maintenance"),
      api("/monitors").catch(() => []),
    ]);
    maintenanceWindows = windows;
    monitors = monitorData;
    renderMaintenance();
  });
}

async function loadConfig() {
  await loadSection("config", async () => {
    await fetchText("/config/export");
  });
}

function renderImportResult(result, dryRun) {
  const groups = [];
  for (const resource of ["monitors", "channels"]) {
    for (const action of ["created", "updated", "deleted", "unchanged"]) {
      const names = result?.[resource]?.[action] || [];
      if (names.length) groups.push({ resource, action, names });
    }
  }
  const color = { created: "up", deleted: "down", updated: "unknown", unchanged: "unknown" };
  const title = h("h3", {}, dryRun ? "Dry run complete — no changes applied" : "Import applied");
  const rows = groups.length ? groups.map((group) => h("div", { class: "result-group" },
    h("span", { class: "resource" }, group.resource),
    pill(group.action, color[group.action]),
    h("span", { class: "result-names" }, group.names.join(", ")),
  )) : [emptyState("No resources found in the import.")];
  $("#config-result").replaceChildren(title, ...rows);
  $("#config-result").hidden = false;
}

function renderRetention(retention) {
  const stats = [
    [retention.retention_days, "Check retention (days)"],
    [retention.incident_retention_days, "Incident retention (days)"],
    [retention.check_results, "Stored check results"],
    [retention.oldest_check_ts ? fmtDate(retention.oldest_check_ts) : "No data", "Oldest check"],
  ];
  $("#retention-stats").replaceChildren(...stats.map(([value, label]) => h("div", { class: "stat" },
    h("div", { class: "stat-value" }, value),
    h("div", { class: "stat-label" }, label),
  )));
}

async function loadRetention() {
  await loadSection("retention", async () => renderRetention(await api("/retention")));
}

function loadAll() {
  return Promise.all([loadApiKeys(), loadChannels(), loadMaintenance(), loadConfig(), loadRetention()]);
}

async function copyText(text) {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  document.body.append(textarea);
  textarea.select();
  const copied = document.execCommand("copy");
  textarea.remove();
  if (!copied) throw new Error("Clipboard access is unavailable. Select and copy the key manually.");
}

function bindEvents() {
  $("#local-key-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const key = $("#local-key-input").value.trim();
    if (!key) {
      showNotice("Paste an API key before saving.", "error");
      return;
    }
    localStorage.setItem("beacon_api_key", key);
    $("#local-key-input").value = "";
    updateLocalKeyDescription();
    showNotice("Browser API key saved. Refreshing settings…");
    loadAll();
  });

  $("#clear-local-key").addEventListener("click", () => {
    localStorage.removeItem("beacon_api_key");
    updateLocalKeyDescription();
    showNotice("Browser API key cleared. Refreshing settings…");
    loadAll();
  });

  $("#copy-new-key").addEventListener("click", (event) => withBusy(event.currentTarget, async () => {
    if (!createdKey) return;
    await copyText(createdKey);
    showNotice("New API key copied to the clipboard.");
  }, "Copying…"));

  $("#api-key-form").addEventListener("submit", (event) => {
    event.preventDefault();
    withBusy(event.submitter, async () => {
      const name = $("#api-key-name").value.trim();
      const created = await api("/api-keys", { method: "POST", body: { name } });
      createdKey = created.key;
      $("#new-key-value").textContent = createdKey;
      $("#new-key").hidden = false;
      $("#api-key-form").reset();
      showNotice(`API key “${created.name}” created.`);
      await loadApiKeys();
    }, "Creating…");
  });

  $("#api-key-list").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-revoke-key]");
    if (!button) return;
    if (!window.confirm("Revoke this API key? Clients using it will lose access.")) return;
    withBusy(button, async () => {
      await api(`/api-keys/${button.dataset.revokeKey}`, { method: "DELETE" });
      showNotice("API key revoked.");
      await loadApiKeys();
    }, "Revoking…");
  });

  $("#channel-type").addEventListener("change", updateChannelFields);
  $("#channel-form").addEventListener("submit", (event) => {
    event.preventDefault();
    withBusy(event.submitter, async () => {
      const type = $("#channel-type").value;
      await api("/channels", {
        method: "POST",
        body: { name: $("#channel-name").value.trim(), type, config: channelConfig(type), enabled: true },
      });
      $("#channel-form").reset();
      updateChannelFields();
      showNotice("Notification channel added.");
      await loadChannels();
    }, "Adding…");
  });

  $("#channel-list").addEventListener("change", (event) => {
    const input = event.target.closest("input[data-channel-toggle]");
    if (!input) return;
    const item = input.closest("[data-channel-id]");
    const channel = channels.find((entry) => String(entry.id) === item.dataset.channelId);
    input.disabled = true;
    api(`/channels/${channel.id}`, { method: "PATCH", body: { enabled: input.checked } })
      .then(async () => {
        showNotice(`${channel.name} ${input.checked ? "enabled" : "disabled"}.`);
        await loadChannels();
      })
      .catch((error) => {
        input.checked = !input.checked;
        input.disabled = false;
        showNotice(errorMessage(error), "error");
      });
  });

  $("#channel-list").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-channel-action]");
    if (!button) return;
    const item = button.closest("[data-channel-id]");
    const channel = channels.find((entry) => String(entry.id) === item.dataset.channelId);
    const action = button.dataset.channelAction;
    if (action === "deliveries") {
      const container = item.querySelector(".deliveries");
      container.hidden = !container.hidden;
      button.textContent = container.hidden ? "Last deliveries" : "Hide deliveries";
      if (!container.hidden) loadDeliveries(channel.id, container);
      return;
    }
    if (action === "delete" && !window.confirm(`Delete notification channel “${channel.name}”?`)) return;
    withBusy(button, async () => {
      if (action === "test") {
        const result = await api(`/channels/${channel.id}/test`, { method: "POST" });
        const status = item.querySelector(".test-result");
        status.className = `test-result pill ${result.ok ? "up" : "down"}`;
        status.textContent = result.ok ? "Test delivered successfully" : `Test failed: ${result.error || "unknown error"}`;
        status.hidden = false;
        return;
      }
      await api(`/channels/${channel.id}`, { method: "DELETE" });
      showNotice("Notification channel deleted.");
      await loadChannels();
    }, action === "test" ? "Sending…" : "Deleting…");
  });

  $("#maintenance-form").addEventListener("submit", (event) => {
    event.preventDefault();
    withBusy(event.submitter, async () => {
      const starts = new Date($("#maintenance-starts").value);
      const ends = new Date($("#maintenance-ends").value);
      if (Number.isNaN(starts.getTime()) || Number.isNaN(ends.getTime())) throw new Error("Enter valid start and end times.");
      if (ends <= starts) throw new Error("Maintenance must end after it starts.");
      await api("/maintenance", {
        method: "POST",
        body: {
          monitor_id: $("#maintenance-monitor").value ? Number($("#maintenance-monitor").value) : null,
          starts_at: starts.toISOString(),
          ends_at: ends.toISOString(),
          reason: $("#maintenance-reason").value.trim() || null,
        },
      });
      $("#maintenance-form").reset();
      showNotice("Maintenance window scheduled.");
      await loadMaintenance();
    }, "Scheduling…");
  });

  $("#maintenance-list").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-delete-window]");
    if (!button || !window.confirm("Delete this maintenance window?")) return;
    withBusy(button, async () => {
      await api(`/maintenance/${button.dataset.deleteWindow}`, { method: "DELETE" });
      showNotice("Maintenance window deleted.");
      await loadMaintenance();
    }, "Deleting…");
  });

  $("#export-config").addEventListener("click", (event) => withBusy(event.currentTarget, async () => {
    const yaml = await fetchText("/config/export");
    const url = URL.createObjectURL(new Blob([yaml], { type: "application/x-yaml" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "beacon-config.yaml";
    document.body.append(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    showNotice("Configuration exported as beacon-config.yaml.");
  }, "Exporting…"));

  $("#config-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const dryRun = event.submitter?.id !== "apply-config";
    if (!dryRun && !window.confirm("Apply this YAML configuration now?")) return;
    withBusy(event.submitter, async () => {
      const result = await api(`/config/import?dry_run=${dryRun}`, {
        method: "POST",
        headers: { "Content-Type": "application/x-yaml" },
        body: $("#config-yaml").value,
      });
      renderImportResult(result, dryRun);
      showNotice(dryRun ? "Dry run complete." : "Configuration applied.");
      if (!dryRun) await loadChannels();
    }, dryRun ? "Checking…" : "Applying…");
  });

  $("#run-retention").addEventListener("click", (event) => withBusy(event.currentTarget, async () => {
    const result = await api("/retention/run", { method: "POST" });
    showNotice(`Retention complete: ${result.check_results} check results and ${result.incidents} resolved incidents deleted.`);
    await loadRetention();
  }, "Running…"));
}

updateChannelFields();
updateLocalKeyDescription();
bindEvents();
loadAll();
