/* Furby x Toontown control panel. No framework, no build step. */

const $ = (id) => document.getElementById(id);
const numberFormat = new Intl.NumberFormat("en-US");

let appState = null;
let devices = [];
let selectedDevice = { address: "", name: "" };
let eventSource = null;
let toastTimer = null;
let saveFlashTimer = null;
let reactionSignature = "";
let activitySignature = "";
let currentPersonality = null;
let sparkScheduled = false;

const PERSONALITY_COLORS = {
  0: "#8f9dff", 1: "#4ed9c1", 2: "#ff86c8", 3: "#a7b6ff",
  4: "#ffb15c", 5: "#ffd166", 6: "#ff6b8b",
};

async function api(path, options = {}) {
  const request = { ...options, headers: { "Content-Type": "application/json", ...(options.headers || {}) } };
  const response = await fetch(path, request);
  let data = null;
  try { data = await response.json(); } catch (_error) { data = null; }
  if (!response.ok) {
    const detail = data && data.detail;
    if (Array.isArray(detail)) throw new Error(detail.map((item) => item.msg).join(", "));
    throw new Error(detail || `Request failed (HTTP ${response.status})`);
  }
  return data;
}

function applyResponse(data) {
  if (data && data.state) render(data.state);
}

function showToast(message, isError = false) {
  const toast = $("toast");
  toast.textContent = message;
  toast.classList.toggle("error", Boolean(isError));
  toast.classList.add("show");
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => toast.classList.remove("show"), 3400);
}

async function withBusy(button, label, task) {
  if (!button) return task();
  const original = button.textContent;
  button.disabled = true;
  button.classList.add("loading");
  if (label) button.textContent = label;
  try {
    return await task();
  } finally {
    button.disabled = false;
    button.classList.remove("loading");
    button.textContent = original;
  }
}

function iconButton(label, className, onClick) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = className;
  button.textContent = label;
  button.addEventListener("click", onClick);
  return button;
}

/* ------------------------------------------------------------------ rendering */

function render(state) {
  appState = state;
  document.body.classList.toggle("demo-mode", Boolean(state.app.demo));
  $("demo-badge").hidden = !state.app.demo;
  $("config-path").textContent = state.app.config_path;
  renderConnection(state.furby);
  renderFurby(state.furby);
  renderDlc(state.furby, state.furby.slots || []);
  renderBridge(state);
  renderToontown(state.toontown);
  renderLocal(state);
  renderPersonality(state);
  renderReactions(state);
  renderSettings(state.settings);
  renderActivity(state.activity || []);
}

function renderConnection(furby) {
  const pill = $("live-connection");
  pill.className = `status-pill ${furby.state}`;
  const labels = {
    connected: "Furby connected",
    connecting: "Connecting to Furby",
    disconnected: "Furby offline",
    error: "Connection error",
  };
  $("live-connection-text").textContent = labels[furby.state] || "Furby offline";
  $("furby-signal").textContent = furby.connected ? "Live" : "Offline";
}

function renderFurby(furby) {
  const connected = Boolean(furby.connected);
  $("furby-offline").hidden = connected;
  $("furby-online").hidden = !connected;
  $("furby-name").textContent = furby.name || "Furby";
  $("furby-address-label").textContent = furby.address || "—";
  $("furby-firmware").textContent = furby.firmware ? `Firmware ${furby.firmware}` : "Firmware unknown";
  const error = furby.error || "";
  const offlineError = $("furby-error");
  offlineError.hidden = !error;
  offlineError.textContent = error;
  offlineError.classList.toggle("warning", furby.state !== "error");
  const onlineError = $("furby-error-online");
  onlineError.hidden = !error;
  onlineError.textContent = error;
  const connect = $("connect-button");
  if (furby.state === "connecting") {
    connect.textContent = "Connecting…";
    connect.disabled = true;
  } else {
    connect.textContent = "Connect to Furby";
    connect.disabled = false;
  }
  $("scan-button").disabled = furby.state === "connecting";
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes)) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function renderDlc(furby, slots) {
  const list = $("dlc-list");
  list.replaceChildren();
  const swap = furby.swapofwa || { found: false };
  if (!furby.connected) {
    $("dlc-summary").textContent = "Connect to inspect";
    list.innerHTML = `<p class="empty-state">DLC slots will appear here after a connection.</p>`;
    return;
  }
  if (furby.dlc_reading) {
    $("dlc-summary").textContent = "Reading slots…";
    list.innerHTML = `<p class="empty-state">Reading the Furby's DLC slots. The first replies can take up to a minute.</p>`;
    return;
  }
  $("dlc-summary").textContent = `${slots.length} found · SWAPOFWA ${swap.found ? "ready" : "missing"}`;
  if (!slots.length) {
    list.innerHTML = `<p class="empty-state">No DLC slots reported. It may still be busy; try Refresh DLC.</p>`;
    return;
  }
  for (const slot of slots) {
    const row = document.createElement("div");
    row.className = `dlc-row${slot.swapofwa ? " swap" : ""}${slot.active ? " active" : ""}`;
    const dot = document.createElement("span");
    dot.className = "dlc-dot";
    const copy = document.createElement("div");
    copy.className = "dlc-name";
    const name = document.createElement("strong");
    name.textContent = `${slot.name || "UNKNOWN"}.DLC`;
    const meta = document.createElement("small");
    meta.textContent = `Slot ${slot.slot} · ${formatBytes(slot.size)} · ${slot.active ? "active" : "stored"}`;
    copy.append(name, meta);
    const side = document.createElement("div");
    side.className = "dlc-side";
    if (slot.swapofwa) {
      const tag = document.createElement("span");
      tag.className = "dlc-tag";
      tag.textContent = "SWAP";
      side.append(tag);
    }
    if (!slot.active) {
      side.append(iconButton("Activate", "dlc-activate", async () => {
        try {
          const data = await api("/api/dlc/activate", { method: "POST", body: JSON.stringify({ slot: slot.slot }) });
          applyResponse(data);
          showToast(`${slot.name}.DLC activated`);
        } catch (error) { showToast(error.message, true); }
      }));
    }
    row.append(dot, copy, side);
    list.append(row);
  }
}

function renderBridge(state) {
  const reaction = state.reaction || {};
  const settings = state.settings || {};
  $("last-reaction").textContent = reaction.label ? `${reaction.label} · ${formatRelative(reaction.last_at)}` : "Waiting for a change";
  $("last-reaction-message").textContent = reaction.message || "The bridge has not reacted yet.";
  $("polling-label").textContent = settings.paused ? "Paused" : `Every ${settings.poll_interval || 60}s`;
  $("polling-state").textContent = settings.paused ? "No API requests are being made" : "Watching the public API";
}

function renderToontown(toontown) {
  const population = toontown.population;
  const history = toontown.history || [];
  const total = population ? population.total_population : null;
  animateNumber($("population-total"), total);
  $("population-total").setAttribute("aria-label", total === null ? "Population unavailable" : `${numberFormat.format(total)} Toons online`);
  $("district-count").textContent = population ? Object.keys(population.population_by_district || {}).length : "0";
  $("api-updated").textContent = population ? formatTime(population.last_updated) : "—";
  $("api-polled").textContent = toontown.last_poll ? formatTime(toontown.last_poll) : "—";
  const apiChip = $("api-state");
  const errors = toontown.errors || [];
  apiChip.className = `soft-chip ${errors.length ? "error" : population ? "live" : ""}`;
  apiChip.innerHTML = `<span class="mini-dot"></span>${errors.length ? "API issue" : population ? "live" : "waiting"}`;
  const errorBox = $("api-error");
  if (toontown.paused) {
    errorBox.hidden = false;
    errorBox.className = "inline-alert warning";
    errorBox.textContent = "Polling is paused. The last population snapshot is still shown.";
  } else if (errors.length) {
    errorBox.hidden = false;
    errorBox.className = "inline-alert";
    errorBox.textContent = errors[0];
  } else {
    errorBox.hidden = true;
  }

  const trend = $("population-trend");
  if (history.length >= 2) {
    const change = history[history.length - 1].total - history[history.length - 2].total;
    trend.className = `trend ${change > 0 ? "up" : change < 0 ? "down" : "neutral"}`;
    trend.textContent = change === 0 ? "No change since last poll" : `${change > 0 ? "+" : ""}${numberFormat.format(change)} since last poll`;
  } else {
    trend.className = "trend neutral";
    trend.textContent = population ? "First population sample" : "Waiting for the first poll";
  }
  drawSparkline(history);

  const grid = $("district-grid");
  grid.replaceChildren();
  if (!population || !Object.keys(population.population_by_district || {}).length) {
    grid.innerHTML = `<p class="empty-state">Reading the Toon population…</p>`;
  } else {
    const districts = Object.entries(population.population_by_district).sort((a, b) => b[1] - a[1]);
    const max = Math.max(...districts.map(([, count]) => count), 1);
    for (const [name, count] of districts) {
      const status = (population.status_by_district || {})[name] || "unknown";
      const row = document.createElement("div");
      row.className = "district";
      const label = document.createElement("span");
      label.className = "district-name";
      const dot = document.createElement("span");
      dot.className = `district-status ${status !== "online" ? status : ""}`.trim();
      const title = document.createElement("span");
      title.textContent = name;
      label.append(dot, title);
      const value = document.createElement("span");
      value.className = "district-value";
      value.textContent = numberFormat.format(count);
      const bar = document.createElement("span");
      bar.className = "district-bar";
      const fill = document.createElement("span");
      fill.style.width = `${Math.max(4, (count / max) * 100)}%`;
      bar.append(fill);
      row.append(label, value, bar);
      grid.append(row);
    }
  }

  const invasions = toontown.invasions || [];
  $("invasion-count").textContent = invasions.length ? numberFormat.format(invasions.length) : "0";
  if (!invasions.length) {
    $("invasion-detail").textContent = "No active Cog invasions";
  } else {
    $("invasion-detail").textContent = `${invasions[0].cog_type} in ${invasions[0].district}${invasions.length > 1 ? ` +${invasions.length - 1} more` : ""}`;
  }
  const silly = toontown.silly_meter;
  $("silly-state").textContent = silly ? silly.state : "—";
  if (!silly) {
    $("silly-detail").textContent = "Waiting for the meter";
  } else if (silly.state === "Reward" && silly.winner) {
    $("silly-detail").textContent = `${silly.winner} is rewarding Toontown`;
  } else {
    $("silly-detail").textContent = `${numberFormat.format(silly.hp)} / 5,000,000 HP`;
  }
}

function animateNumber(element, target) {
  if (target === null || target === undefined) { element.textContent = "—"; element.dataset.value = ""; return; }
  const previous = Number(element.dataset.value || 0);
  if (!previous || Math.abs(target - previous) > 10000 || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    element.textContent = numberFormat.format(target);
    element.dataset.value = String(target);
    return;
  }
  const start = performance.now();
  const duration = 520;
  function frame(now) {
    const progress = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - progress, 3);
    const value = Math.round(previous + (target - previous) * eased);
    element.textContent = numberFormat.format(value);
    if (progress < 1) requestAnimationFrame(frame);
    else { element.textContent = numberFormat.format(target); element.dataset.value = String(target); }
  }
  element.dataset.value = String(target);
  requestAnimationFrame(frame);
}

function drawSparkline(history) {
  if (sparkScheduled) return;
  sparkScheduled = true;
  requestAnimationFrame(() => {
    sparkScheduled = false;
    const canvas = $("sparkline");
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(rect.width * dpr);
    canvas.height = Math.round(rect.height * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const width = rect.width;
    const height = rect.height;
    ctx.clearRect(0, 0, width, height);
    const values = history.map((item) => item.total);
    if (values.length < 2) {
      ctx.fillStyle = "rgba(255,255,255,0.28)";
      ctx.font = "10px Avenir Next, Segoe UI, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText("collecting population samples…", width / 2, height / 2);
      return;
    }
    const padding = { top: 12, right: 4, bottom: 10, left: 4 };
    const min = Math.min(...values);
    const max = Math.max(...values);
    const range = Math.max(1, max - min);
    const xFor = (index) => padding.left + (index / (values.length - 1)) * (width - padding.left - padding.right);
    const yFor = (value) => padding.top + (1 - (value - min) / range) * (height - padding.top - padding.bottom);
    ctx.strokeStyle = "rgba(255,255,255,0.065)";
    ctx.lineWidth = 1;
    for (let i = 0; i < 3; i += 1) {
      const y = padding.top + (i / 2) * (height - padding.top - padding.bottom);
      ctx.beginPath(); ctx.moveTo(padding.left, y); ctx.lineTo(width - padding.right, y); ctx.stroke();
    }
    const gradient = ctx.createLinearGradient(0, padding.top, 0, height);
    gradient.addColorStop(0, "rgba(255,157,92,0.28)");
    gradient.addColorStop(1, "rgba(255,157,92,0)");
    ctx.beginPath();
    values.forEach((value, index) => {
      const x = xFor(index), y = yFor(value);
      if (index === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = "#ff9d5c";
    ctx.lineWidth = 2.2;
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    ctx.stroke();
    ctx.lineTo(xFor(values.length - 1), height);
    ctx.lineTo(xFor(0), height);
    ctx.closePath();
    ctx.fillStyle = gradient;
    ctx.fill();
    const lastX = xFor(values.length - 1), lastY = yFor(values[values.length - 1]);
    ctx.beginPath(); ctx.arc(lastX, lastY, 3.4, 0, Math.PI * 2); ctx.fillStyle = "#ffb06b"; ctx.fill();
    ctx.beginPath(); ctx.arc(lastX, lastY, 6.2, 0, Math.PI * 2); ctx.strokeStyle = "rgba(255,176,107,0.25)"; ctx.lineWidth = 1.5; ctx.stroke();
  });
}

const SPECIES_ICONS = {
  mouse: "🐭",
  cat: "🐱",
  dog: "🐶",
  duck: "🦆",
  rabbit: "🐰",
  horse: "🐴",
  monkey: "🐵",
  bear: "🐻",
  pig: "🐷",
};

function titleCase(value) {
  return String(value).replace(/\w\S*/g, (word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase());
}

function renderLocal(state) {
  const local = state.local_game || {};
  const controller = state.controller || {};
  const enabled = local.enabled !== false;
  const status = local.status || (enabled ? "offline" : "disabled");
  const toggle = $("local-sync-toggle");
  toggle.checked = enabled;
  $("local-status").className = `soft-chip ${status === "connected" ? "live" : status === "consent" || status === "waiting" ? "warning" : status === "error" ? "error" : ""}`.trim();
  const labels = {
    connected: "Game linked",
    consent: "Permission needed",
    waiting: "Game starting",
    offline: "Waiting for game",
    disabled: "Sync off",
    error: "API error",
  };
  $("local-status").innerHTML = `<span class="mini-dot"></span>${labels[status] || "Waiting"}`;
  const toon = local.toon;
  if (toon) {
    const key = String(toon.species || "").toLowerCase();
    $("local-species-icon").textContent = SPECIES_ICONS[key] || "🐾";
    $("local-toon-name").textContent = toon.name || "Unnamed Toon";
    $("local-species").textContent = titleCase(toon.species || "Unknown species");
    $("local-zone").textContent = toon.zone || "—";
    $("local-neighborhood").textContent = toon.neighborhood || "—";
    $("local-district").textContent = toon.district || "—";
    $("local-laff").textContent = `${toon.laff_current || 0} / ${toon.laff_max || 0} laff`;
  } else {
    $("local-species-icon").textContent = "🐾";
    $("local-toon-name").textContent = "No Toon detected";
    $("local-species").textContent = enabled ? "Waiting for the game" : "Local game sync is off";
    $("local-zone").textContent = "—";
    $("local-neighborhood").textContent = "—";
    $("local-district").textContent = "—";
    $("local-laff").textContent = "—";
  }
  $("local-last-poll").textContent = local.last_poll ? `API polled ${formatRelative(local.last_poll)}` : "No local API contact yet";
  const cog = $("local-cog");
  if (local.cog_active) {
    cog.className = "local-cog danger";
    cog.innerHTML = `<span class="local-cog-dot"></span><div><strong>Cog area</strong><small>Scared once on entry</small></div>`;
  } else {
    cog.className = "local-cog safe";
    cog.innerHTML = `<span class="local-cog-dot"></span><div><strong>Safe area</strong><small>${toon ? "No Cog zone detected" : "No local Toon yet"}</small></div>`;
  }
  $("controller-toggle").checked = Boolean(controller.enabled);
  const controllerStatus = $("controller-status");
  if (controller.error) {
    controllerStatus.textContent = `Error: ${controller.error}`;
  } else if (!controller.enabled) {
    controllerStatus.textContent = "Off · focus the game window";
  } else if (controller.active) {
    controllerStatus.textContent = `Active · ${controller.backend || "controller"} · mouth = A · focus game`;
  } else {
    controllerStatus.textContent = "On · connect a Furby and focus the game";
  }

  const hint = $("local-hint");
  hint.hidden = false;
  hint.className = "inline-alert subtle";
  if (!enabled) hint.textContent = "Local game sync is off. Turn it on to read Toontown Rewritten's Companion App API.";
  else if (status === "consent") hint.textContent = "Toontown Rewritten is asking for permission. Accept the Companion App prompt in-game.";
  else if (status === "waiting") hint.textContent = "The game is running, but its local API is still starting.";
  else if (status === "error") hint.textContent = local.error || "The local API returned an unexpected response.";
  else if (status === "connected" && local.species_eggs === false) hint.textContent = "Local game linked. Mouse/Cat Toons use the generic species reaction while the Furby is outside Base.";
  else if (status === "connected") hint.textContent = "Reading localhost:1547-1552 every few seconds. Species, health, Gag, reward, and Cog-area reactions are active.";
  else hint.textContent = "Waiting for Toontown Rewritten. Enable Companion App Support in-game when it starts.";
  if (controller.enabled && status === "connected") hint.textContent += " Focus the Toontown window so antenna arrow keys reach the game.";
  if (state.corporate_clash && state.corporate_clash.running) hint.textContent += " Toontown: Corporate Clash detected.";
}

function renderPersonality(state) {
  const personality = state.personality || {};
  const available = Boolean(personality.available);
  const enabled = Boolean(personality.enabled);
  const connected = Boolean(state.furby.connected);
  const reading = Boolean(state.furby.dlc_reading);
  const toggle = $("personality-toggle");
  toggle.checked = enabled;
  toggle.disabled = !available && !enabled;
  $("personality-lock").hidden = available || reading;
  $("mapping-select").value = personality.mapping || "cycle";
  $("mapping-select").disabled = false;
  const cycleSize = personality.cycle_size || state.settings.personality_cycle_size || 25;
  const cycleOption = $("mapping-select").querySelector('option[value="cycle"]');
  if (cycleOption) cycleOption.textContent = `Cycle · every ${cycleSize} Toons`;
  $("personality-note").hidden = true;
  document.querySelectorAll(".personality-pill").forEach((button) => {
    button.disabled = !available || !connected;
  });
  const preview = personality.preview;
  const applied = personality.applied;
  const shown = preview || applied;
  const stage = $("personality-stage");
  if (shown) {
    currentPersonality = shown.index;
    const orb = $("personality-orb");
    orb.textContent = shown.emoji;
    orb.style.background = `radial-gradient(circle at 35% 28%, rgba(255,255,255,0.25), transparent 38%), ${shown.color}`;
    orb.style.color = shown.color;
    $("personality-name").textContent = shown.name;
    $("personality-blurb").textContent = shown.blurb || "Personality preview";
    $("personality-code").textContent = `73/0/0/${shown.index}`;
    stage.style.opacity = available ? "1" : "0.48";
  } else {
    currentPersonality = null;
    $("personality-orb").textContent = "🌀";
    $("personality-orb").style.background = "radial-gradient(circle at 35% 28%, rgba(255,255,255,0.24), transparent 38%), #595d9e";
    $("personality-name").textContent = "Waiting for population";
    $("personality-blurb").textContent = "The game total chooses one of seven personalities.";
    $("personality-code").textContent = "73/0/0/—";
    stage.style.opacity = "0.7";
  }
  document.querySelectorAll(".personality-pill").forEach((button) => {
    button.classList.toggle("active", Number(button.dataset.index) === currentPersonality);
  });
  if (applied) {
    $("personality-applied").textContent = `${applied.name} · ${personality.applied_at ? formatRelative(personality.applied_at) : "just now"}`;
  } else {
    $("personality-applied").textContent = "Nothing yet";
  }
  if (reading) {
    const note = $("personality-note");
    note.hidden = false;
    note.className = "inline-alert warning";
    note.textContent = "Reading the DLC slots. Personality controls will unlock if SWAPOFWA.DLC is found.";
  } else if (available && !personality.switch_active) {
    const note = $("personality-note");
    note.hidden = false;
    note.className = "inline-alert warning";
    note.textContent = "SWAPOFWA.DLC is installed but not active. Activate it in the DLC list above before switching.";
  }
}

function renderReactions(state) {
  const catalogue = state.reactions || { events: [], selected: {} };
  const signature = JSON.stringify(catalogue.events || []);
  if (signature && signature !== reactionSignature) {
    reactionSignature = signature;
    buildReactionRows(catalogue.events || []);
  }
  syncReactionRows(catalogue.selected || state.settings.reaction_actions || {});
}

function buildReactionRows(events) {
  const container = $("reaction-rows");
  container.replaceChildren();
  if (!events.length) {
    container.innerHTML = `<p class="empty-state">Reaction choices are loading…</p>`;
    return;
  }
  for (const event of events) {
    const row = document.createElement("div");
    row.className = "reaction-row";
    row.dataset.event = event.key;

    const head = document.createElement("div");
    head.className = "reaction-row-head";
    const headCopy = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = event.label;
    const description = document.createElement("small");
    description.textContent = event.description;
    headCopy.append(title, description);
    head.append(headCopy);

    const select = document.createElement("select");
    select.setAttribute("aria-label", `${event.label} reaction`);
    for (const choice of event.choices) {
      const option = document.createElement("option");
      option.value = choice.action.join(",");
      option.textContent = `${choice.label} · ${choice.action.join("/")}`;
      select.append(option);
    }
    const customOption = document.createElement("option");
    customOption.value = "__custom__";
    customOption.textContent = "Custom action code…";
    select.append(customOption);

    const actions = document.createElement("div");
    actions.className = "reaction-actions";
    const testButton = document.createElement("button");
    testButton.type = "button";
    testButton.className = "button secondary reaction-test";
    testButton.textContent = "Test";
    testButton.title = "Send this action to the Furby";
    const customButton = document.createElement("button");
    customButton.type = "button";
    customButton.className = "button ghost";
    customButton.textContent = "Custom…";
    actions.append(testButton, customButton);

    const custom = document.createElement("div");
    custom.className = "custom-code";
    const inputs = [];
    for (let index = 0; index < 4; index += 1) {
      const input = document.createElement("input");
      input.type = "number";
      input.min = "0";
      input.max = "255";
      input.placeholder = ["input", "index", "sub", "specific"][index];
      input.setAttribute("aria-label", `${event.label} ${input.placeholder}`);
      inputs.push(input);
      custom.append(input);
    }
    const applyButton = document.createElement("button");
    applyButton.type = "button";
    applyButton.className = "button primary";
    applyButton.textContent = "Apply";
    custom.append(applyButton);

    row.append(head, select, actions, custom);
    container.append(row);
  }
}

function actionCode(value) {
  return Array.isArray(value) ? value.join(",") : "";
}

function syncReactionRows(selected) {
  document.querySelectorAll(".reaction-row").forEach((row) => {
    const key = row.dataset.event;
    const code = actionCode(selected[key]);
    const select = row.querySelector("select");
    const custom = row.querySelector(".custom-code");
    const inputs = [...custom.querySelectorAll("input")];
    const hasOption = [...select.options].some((option) => option.value === code);
    if (document.activeElement !== select) {
      select.value = hasOption ? code : "__custom__";
    }
    custom.classList.toggle("show", select.value === "__custom__");
    if (code && !inputs.some((input) => input === document.activeElement)) {
      code.split(",").forEach((part, index) => { inputs[index].value = part; });
    }
    const test = row.querySelector(".reaction-test");
    test.disabled = !appState || !appState.furby.connected;
  });
}

function renderSettings(settings) {
  setCheckedUnlessFocused("setting-paused", settings.paused);
  setCheckedUnlessFocused("setting-react-population", settings.react_to_population);
  setCheckedUnlessFocused("setting-react-invasions", settings.react_to_invasions);
  setCheckedUnlessFocused("setting-react-silly", settings.react_to_silly_meter);
  setValueUnlessFocused("setting-poll", settings.poll_interval);
  setValueUnlessFocused("setting-threshold", settings.population_threshold);
  setValueUnlessFocused("setting-cooldown", settings.reaction_cooldown);
  setValueUnlessFocused("setting-cycle-size", settings.personality_cycle_size);
}

function setCheckedUnlessFocused(id, value) {
  const element = $(id);
  if (document.activeElement !== element) element.checked = Boolean(value);
}

function setValueUnlessFocused(id, value) {
  const element = $(id);
  if (document.activeElement !== element) element.value = value;
}

function renderActivity(activity) {
  const signature = `${activity.length}:${activity.length ? activity[activity.length - 1].id : 0}`;
  if (signature === activitySignature) return;
  activitySignature = signature;
  const list = $("activity-list");
  list.replaceChildren();
  if (!activity.length) {
    const empty = document.createElement("li");
    empty.className = "activity-empty";
    empty.textContent = "Nothing yet. Connect a Furby and let the Toon population move.";
    list.append(empty);
    return;
  }
  for (const entry of [...activity].reverse()) {
    const item = document.createElement("li");
    item.className = `activity-item ${entry.level || "info"}`;
    const time = document.createElement("span");
    time.className = "activity-time";
    time.textContent = formatClock(entry.at);
    const dot = document.createElement("span");
    dot.className = `activity-dot ${entry.level || "info"}`;
    const message = document.createElement("span");
    message.className = "activity-message";
    message.textContent = entry.message;
    item.append(time, dot, message);
    list.append(item);
  }
  list.scrollTop = 0;
}

function formatTime(epochSeconds) {
  if (!epochSeconds) return "—";
  return new Date(epochSeconds * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function formatClock(epochSeconds) {
  if (!epochSeconds) return "—";
  return new Date(epochSeconds * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function formatRelative(epochSeconds) {
  if (!epochSeconds) return "just now";
  const seconds = Math.max(0, Math.round(Date.now() / 1000 - epochSeconds));
  if (seconds < 20) return "just now";
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m ago`;
  return `${Math.round(seconds / 3600)}h ago`;
}

/* ------------------------------------------------------------------ actions */

function renderDevices() {
  const list = $("device-list");
  list.replaceChildren();
  for (const device of devices) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "device-option";
    const copy = document.createElement("span");
    const name = document.createElement("strong");
    name.textContent = device.name || "Furby";
    const address = document.createElement("small");
    address.textContent = device.address;
    copy.append(name, address);
    const rssi = document.createElement("span");
    rssi.className = "rssi";
    rssi.textContent = device.rssi === null || device.rssi === undefined ? "" : `${device.rssi} dBm`;
    button.append(copy, rssi);
    button.addEventListener("click", () => {
      selectedDevice = { address: device.address, name: device.name || "Furby" };
      $("furby-address").value = device.address;
      document.querySelectorAll(".device-option").forEach((item) => item.classList.remove("selected"));
      button.classList.add("selected");
    });
    list.append(button);
  }
}

async function scan() {
  const button = $("scan-button");
  await withBusy(button, "Scanning…", async () => {
    try {
      const data = await api("/api/scan", { method: "POST", body: JSON.stringify({ show_all: false }) });
      devices = data.devices || [];
      renderDevices();
      applyResponse(data);
      if (devices.length === 1) {
        selectedDevice = { address: devices[0].address, name: devices[0].name || "Furby" };
        $("furby-address").value = devices[0].address;
      }
      showToast(devices.length ? `Found ${devices.length} Furby${devices.length === 1 ? "" : "s"}` : "No Furby found. Wake it and scan again.", !devices.length);
    } catch (error) { showToast(error.message, true); }
  });
}

async function connect() {
  const button = $("connect-button");
  await withBusy(button, "Connecting…", async () => {
    try {
      const address = $("furby-address").value.trim();
      const name = selectedDevice.address === address ? selectedDevice.name : null;
      const data = await api("/api/connect", { method: "POST", body: JSON.stringify({ address: address || null, name }) });
      applyResponse(data);
      showToast("Furby connected");
    } catch (error) { showToast(error.message, true); }
  });
}

async function disconnect() {
  try {
    const data = await api("/api/disconnect", { method: "POST" });
    applyResponse(data);
    showToast("Furby disconnected");
  } catch (error) { showToast(error.message, true); }
}

async function refreshDlc() {
  const button = $("refresh-dlc");
  await withBusy(button, "Reading…", async () => {
    try {
      const data = await api("/api/dlc/refresh", { method: "POST" });
      applyResponse(data);
      showToast("DLC slots refreshed");
    } catch (error) { showToast(error.message, true); }
  });
}

async function saveSettings(showConfirmation = true) {
  const payload = {
    paused: $("setting-paused").checked,
    react_to_population: $("setting-react-population").checked,
    react_to_invasions: $("setting-react-invasions").checked,
    react_to_silly_meter: $("setting-react-silly").checked,
    poll_interval: Number($("setting-poll").value),
    population_threshold: Number($("setting-threshold").value),
    reaction_cooldown: Number($("setting-cooldown").value),
    personality_cycle_size: Number($("setting-cycle-size").value),
  };
  try {
    const data = await api("/api/settings", { method: "POST", body: JSON.stringify(payload) });
    applyResponse(data);
    flashSaved();
    if (showConfirmation) showToast("Settings saved");
  } catch (error) { showToast(error.message, true); }
}

async function patchSettings(patch, message) {
  try {
    const data = await api("/api/settings", { method: "POST", body: JSON.stringify(patch) });
    applyResponse(data);
    if (message) showToast(message);
  } catch (error) { showToast(error.message, true); }
}

function flashSaved() {
  const label = $("settings-saved");
  label.classList.add("flash");
  window.clearTimeout(saveFlashTimer);
  saveFlashTimer = window.setTimeout(() => label.classList.remove("flash"), 1800);
}

async function setPersonalityFollow(enabled) {
  await patchSettings({ personality_follow: enabled }, enabled ? "Personality follow enabled" : "Personality follow paused");
}

async function testPersonality(index) {
  try {
    const data = await api("/api/personality/test", { method: "POST", body: JSON.stringify({ index }) });
    applyResponse(data);
    showToast("Personality packet sent to the Furby");
  } catch (error) { showToast(error.message, true); }
}

async function saveReaction(key, action) {
  try {
    const data = await api("/api/settings", { method: "POST", body: JSON.stringify({ reaction_actions: { [key]: action } }) });
    applyResponse(data);
    showToast("Reaction updated");
  } catch (error) { showToast(error.message, true); }
}

async function testReaction(key) {
  const button = document.querySelector(`.reaction-row[data-event="${key}"] .reaction-test`);
  await withBusy(button, "Sending…", async () => {
    try {
      const data = await api("/api/reactions/test", { method: "POST", body: JSON.stringify({ event: key }) });
      applyResponse(data);
      showToast("Reaction sent");
    } catch (error) { showToast(error.message, true); }
  });
}

async function resetReactions() {
  if (!window.confirm("Reset every reaction to its default action?")) return;
  try {
    const data = await api("/api/reactions/reset", { method: "POST" });
    applyResponse(data);
    showToast("Reaction defaults restored");
  } catch (error) { showToast(error.message, true); }
}

async function clearActivity() {
  try {
    const data = await api("/api/activity/clear", { method: "POST" });
    applyResponse(data);
  } catch (error) { showToast(error.message, true); }
}

async function refreshState(showErrors = false) {
  try {
    render(await api("/api/state"));
  } catch (error) {
    if (showErrors) showToast(error.message, true);
  }
}

/* ------------------------------------------------------------------ wiring */

function wireReactionRows() {
  const container = $("reaction-rows");
  container.addEventListener("change", (event) => {
    const select = event.target.closest("select");
    if (!select) return;
    const row = select.closest(".reaction-row");
    const key = row.dataset.event;
    if (select.value === "__custom__") {
      row.querySelector(".custom-code").classList.add("show");
      row.querySelector(".custom-code input").focus();
      return;
    }
    const action = select.value.split(",").map(Number);
    saveReaction(key, action);
  });
  container.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    const row = button.closest(".reaction-row");
    if (!row) return;
    const key = row.dataset.event;
    if (button.classList.contains("reaction-test")) { testReaction(key); return; }
    if (button.textContent === "Custom…") {
      const custom = row.querySelector(".custom-code");
      custom.classList.toggle("show");
      if (custom.classList.contains("show")) custom.querySelector("input").focus();
      return;
    }
    if (button.textContent === "Apply") {
      const values = [...row.querySelectorAll(".custom-code input")].map((input) => Number(input.value));
      if (values.some((value) => !Number.isInteger(value) || value < 0 || value > 255)) {
        showToast("Custom action bytes must be whole numbers from 0 to 255", true);
        return;
      }
      saveReaction(key, values);
    }
  });
}

function wireEvents() {
  $("scan-button").addEventListener("click", scan);
  $("connect-button").addEventListener("click", connect);
  $("disconnect-button").addEventListener("click", disconnect);
  $("refresh-dlc").addEventListener("click", refreshDlc);
  $("refresh-state").addEventListener("click", () => refreshState(true));
  $("save-settings").addEventListener("click", () => saveSettings(true));
  $("clear-activity").addEventListener("click", clearActivity);
  $("reset-reactions").addEventListener("click", resetReactions);
  $("personality-toggle").addEventListener("change", (event) => setPersonalityFollow(event.target.checked));
  $("mapping-select").addEventListener("change", (event) => patchSettings({ personality_mapping: event.target.value }, "Population mapping updated"));
  $("local-sync-toggle").addEventListener("change", (event) => patchSettings({ local_sync: event.target.checked }, event.target.checked ? "Local game sync enabled" : "Local game sync disabled"));
  $("controller-toggle").addEventListener("change", (event) => patchSettings({ furby_controller: event.target.checked }, event.target.checked ? "Antenna controller enabled" : "Antenna controller disabled"));
  document.querySelectorAll(".personality-pill").forEach((button) => {
    button.addEventListener("click", () => testPersonality(Number(button.dataset.index)));
  });
  for (const id of ["setting-paused", "setting-react-population", "setting-react-invasions", "setting-react-silly"]) {
    $(id).addEventListener("change", () => saveSettings(false));
  }
  $("setting-poll").addEventListener("change", () => saveSettings(false));
  $("setting-threshold").addEventListener("change", () => saveSettings(false));
  $("setting-cooldown").addEventListener("change", () => saveSettings(false));
  $("setting-cycle-size").addEventListener("change", () => saveSettings(false));
  $("furby-address").addEventListener("keydown", (event) => {
    if (event.key === "Enter") connect();
  });
  window.addEventListener("resize", () => {
    if (appState) drawSparkline(appState.toontown.history || []);
  });
  wireReactionRows();
}

function startStream() {
  if (eventSource) eventSource.close();
  eventSource = new EventSource("/api/events");
  eventSource.addEventListener("state", (event) => {
    try { render(JSON.parse(event.data)); } catch (error) { console.error(error); }
  });
  eventSource.onerror = () => {
    const chip = $("api-state");
    chip.className = "soft-chip error";
    chip.innerHTML = `<span class="mini-dot"></span>reconnecting`;
  };
}

async function init() {
  wireEvents();
  await refreshState(false);
  startStream();
  window.setInterval(() => { if (!document.hidden) refreshState(false); }, 30000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshState(false); });
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
