const MIN_OK = 2;
const MAX_OK = 8;
const DRAFT_KEY = "dht_incident_drafts_v1";

function $(id) {
  return document.getElementById(id);
}

function loadDrafts() {
  try {
    return JSON.parse(localStorage.getItem(DRAFT_KEY) || "{}");
  } catch (e) {
    return {};
  }
}

function saveDrafts(drafts) {
  localStorage.setItem(DRAFT_KEY, JSON.stringify(drafts));
}

function getDraft(op) {
  const drafts = loadDrafts();
  return drafts[op] || "";
}

function setDraft(op, value) {
  const drafts = loadDrafts();
  drafts[op] = value;
  saveDrafts(drafts);
}

function clearDraft(op) {
  const drafts = loadDrafts();
  delete drafts[op];
  saveDrafts(drafts);
}

function formatAge(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  const days = Math.floor(s / 86400);
  const hours = Math.floor((s % 86400) / 3600);
  const mins = Math.floor((s % 3600) / 60);
  const secs = s % 60;
  if (days > 0) return `${days}j ${hours}h ${mins}min ${secs}s`;
  if (hours > 0) return `${hours}h ${mins}min ${secs}s`;
  if (mins > 0) return `${mins}min ${secs}s`;
  return `${secs}s`;
}

function formatDateTime(value) {
  if (!value) return "-";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "-";
  return d.toLocaleString("fr-FR");
}

function setMessage(op, text, isError = false) {
  const el = $(op + "_msg");
  if (!el) return;
  el.textContent = text || "";
  el.classList.toggle("error", !!isError);
}

function setHidden(id, hidden) {
  const el = $(id);
  if (!el) return;
  el.classList.toggle("hidden", hidden);
}

function renderOperator(op, incident) {
  const ack = !!incident[op + "_ack"];
  const comment = incident[op + "_comment"] || "";
  const savedAt = incident[op + "_saved_at"];

  const ackEl = $(op + "_ack");
  const commentEl = $(op + "_comment");
  if (ackEl) ackEl.checked = ack;

  // Preserve in-progress draft while typing; otherwise show saved DB comment.
  if (commentEl && document.activeElement !== commentEl) {
    const draft = getDraft(op);
    commentEl.value = draft !== "" ? draft : comment;
  }

  const statusEl = $(op + "_status");
  if (statusEl) statusEl.textContent = formatDateTime(savedAt);

  const ackStatusEl = $(op + "_ack_status");
  if (ackStatusEl) ackStatusEl.textContent = ack ? "Validé ✅" : "Non validé";

  const showEl = $(op + "_show");
  if (showEl) showEl.textContent = comment.trim() ? comment : "-";
}

function resetOperatorUI(op) {
  const ackEl = $(op + "_ack");
  const commentEl = $(op + "_comment");
  if (ackEl) ackEl.checked = false;
  if (commentEl && document.activeElement !== commentEl) commentEl.value = getDraft(op);
  const statusEl = $(op + "_status");
  if (statusEl) statusEl.textContent = "-";
  const ackStatusEl = $(op + "_ack_status");
  if (ackStatusEl) ackStatusEl.textContent = "Non validé";
  const showEl = $(op + "_show");
  if (showEl) showEl.textContent = "-";
}

function renderIncident(incident, isIncidentByTemp) {
  const badge = $("incident-badge");
  const status = $("incident-status");
  const counterEl = $("incident-counter");
  const metaEl = $("incident-meta");

  const isOpen = !!(incident && incident.is_open);
  const counter = isOpen ? Number(incident.counter || 0) : 0;

  counterEl.textContent = String(counter);

  if (!isOpen) {
    badge.textContent = "OK";
    badge.classList.remove("alert");
    badge.classList.add("ok");
    status.textContent = isIncidentByTemp
      ? "Température hors plage détectée (en attente d'enregistrement)"
      : "Pas d’incident";
    metaEl.textContent = "Aucun incident ouvert en base.";
    setHidden("op1", true);
    setHidden("op2", true);
    setHidden("op3", true);
    resetOperatorUI("op1");
    resetOperatorUI("op2");
    resetOperatorUI("op3");
    return;
  }

  badge.textContent = "ALERTE";
  badge.classList.remove("ok");
  badge.classList.add("alert");
  status.textContent = "Incident en cours (T hors plage)";
  metaEl.textContent = `Incident #${incident.id} ouvert le ${formatDateTime(incident.start_at)} — max: ${incident.max_temp ?? "-"} °C`;

  // Step 1 rule (display based on alert counter)
  setHidden("op1", !(counter > 0));
  setHidden("op2", !(counter > 3));
  setHidden("op3", !(counter > 6));

  renderOperator("op1", incident);
  renderOperator("op2", incident);
  renderOperator("op3", incident);
}

async function fetchLatest() {
  const res = await fetch("/latest/", { headers: { "Accept": "application/json" } });
  if (!res.ok) throw new Error("latest_http_" + res.status);
  return await res.json();
}

async function fetchIncidentStatus() {
  const res = await fetch("/incident/status/", { headers: { "Accept": "application/json" } });
  if (!res.ok) throw new Error("incident_status_http_" + res.status);
  return await res.json();
}

async function saveOperator(op) {
  const btn = $(op + "_save");
  const ack = $(op + "_ack").checked;
  const comment = $(op + "_comment").value;
  const opNum = op === "op1" ? 1 : op === "op2" ? 2 : 3;

  setMessage(op, "Enregistrement...", false);
  if (btn) btn.disabled = true;

  try {
    const res = await fetch("/incident/update/", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify({ op: opNum, ack: ack, comment: comment }),
    });

    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || ("HTTP " + res.status));
    }

    clearDraft(op);
    renderOperator(op, data);
    setMessage(op, "Validation enregistrée en base.", false);
    // Refresh full UI (counter/status may have changed)
    const latestIncident = await fetchIncidentStatus();
    const tempText = $("temp").textContent || "";
    const tempValue = Number.parseFloat(tempText.replace(",", "."));
    renderIncident(latestIncident, !Number.isNaN(tempValue) && (tempValue < MIN_OK || tempValue > MAX_OK));
  } catch (e) {
    // Keep draft locally so user does not lose text.
    setDraft(op, comment);
    setMessage(op, "Erreur: validation non enregistrée (" + e.message + ")", true);
  } finally {
    if (btn) btn.disabled = false;
  }
}

function bindOperator(op) {
  const commentEl = $(op + "_comment");
  if (commentEl) {
    commentEl.addEventListener("input", () => {
      setDraft(op, commentEl.value);
    });
  }
  const btn = $(op + "_save");
  if (btn) {
    btn.addEventListener("click", () => saveOperator(op));
  }
}

async function refreshDashboard() {
  try {
    const [latest, incident] = await Promise.all([fetchLatest(), fetchIncidentStatus()]);

    const t = Number(latest.temperature);
    const h = Number(latest.humidity);
    const ts = latest.timestamp ? new Date(latest.timestamp) : null;

    $("temp").textContent = Number.isFinite(t) ? t.toFixed(1) + " °C" : "-- °C";
    $("hum").textContent = Number.isFinite(h) ? h.toFixed(1) + " %" : "-- %";

    if (ts && !Number.isNaN(ts.getTime())) {
      const diffSec = Math.round((Date.now() - ts.getTime()) / 1000);
      const label = "il y a : " + formatAge(diffSec) + " (" + ts.toLocaleTimeString("fr-FR") + ")";
      $("temp-time").textContent = label;
      $("hum-time").textContent = label;
    } else {
      $("temp-time").textContent = "--";
      $("hum-time").textContent = "--";
    }

    const isIncidentByTemp = Number.isFinite(t) && (t < MIN_OK || t > MAX_OK);
    renderIncident(incident, isIncidentByTemp);
  } catch (e) {
    console.log("Erreur dashboard:", e);
    const metaEl = $("incident-meta");
    if (metaEl) metaEl.textContent = "Erreur de chargement des données. Nouvelle tentative automatique...";
  }
}

// Init
bindOperator("op1");
bindOperator("op2");
bindOperator("op3");
refreshDashboard();
setInterval(refreshDashboard, 5000);
