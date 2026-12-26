const selectEl = document.getElementById("executiveBotSelect");
const kpiEl = document.getElementById("execKpis");
const exposureEl = document.getElementById("execExposure");
const sourcesEl = document.getElementById("execSources");
const drillEl = document.getElementById("execDrilldowns");
const syncEl = document.getElementById("execSyncTime");
const refreshBtn = document.getElementById("refreshExecutive");
const refreshMs = Number(document.body.dataset.refresh || 15) * 1000;

const fmtUsd = (value) => {
  const n = Number(value || 0);
  const sign = n > 0 ? "+" : "";
  return `${sign}$${n.toLocaleString(undefined, { maximumFractionDigits: 2 })}`;
};

const fmtAge = (seconds) => {
  if (seconds === null || seconds === undefined) return "missing";
  if (seconds < 60) return `${Math.round(seconds)}s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m`;
  return `${Math.round(seconds / 3600)}h`;
};

function card(label, value, note = "") {
  return `<div class="exec-kpi"><span>${label}</span><strong>${value}</strong><small>${note}</small></div>`;
}

function renderExecutive(data) {
  const k = data.kpis || {};
  kpiEl.innerHTML = [
    card("Open Positions", k.open_positions ?? 0, "active portfolio"),
    card("Open PnL", fmtUsd(k.open_pnl_usd), "unrealized"),
    card("Open Risk", fmtUsd(k.open_risk_usd), "SL-based estimate"),
    card("Orders", k.orders ?? 0, "open / pending"),
    card("Trade Events", k.trade_events ?? 0, "event log"),
    card("Data Quality", `${k.data_quality_score ?? 0}%`, "connected + fresh"),
  ].join("");

  const exposure = data.exposure || {};
  const total = Math.max(1, (exposure.long || 0) + (exposure.short || 0) + (exposure.unknown || 0));
  const rows = [
    ["LONG", exposure.long || 0, "long"],
    ["SHORT", exposure.short || 0, "short"],
    ["UNKNOWN", exposure.unknown || 0, "unknown"],
  ];
  exposureEl.innerHTML = rows.map(([label, value, cls]) => `
    <div class="exposure-row">
      <div><span>${label}</span><strong>${value}</strong></div>
      <div class="bar"><i class="${cls}" style="width:${(value / total) * 100}%"></i></div>
    </div>
  `).join("") + `<div class="symbol-strip">${(exposure.symbols || []).slice(0, 12).map((s) => `<b>${s}</b>`).join("") || "<em>No symbols connected</em>"}</div>`;

  const sources = data.sources || {};
  sourcesEl.innerHTML = Object.entries(sources).map(([name, src]) => `
    <div class="source-row">
      <div><strong>${name.replaceAll("_", " ")}</strong><small>${src.path || "not configured"}</small></div>
      <span class="status-badge ${src.status}">${src.status} · ${fmtAge(src.age_seconds)}</span>
    </div>
  `).join("");

  const drill = data.drilldowns || {};
  drillEl.innerHTML = Object.entries(drill).map(([name, href]) => `
    <a class="drill-link" href="${href}">${name.replaceAll("_", " ")} <span>→</span></a>
  `).join("");

  syncEl.textContent = `updated ${new Date(data.generated_at).toLocaleTimeString()}`;
}

async function loadExecutive() {
  const market = selectEl?.value;
  if (!market) return;
  syncEl.textContent = "loading…";
  try {
    const res = await fetch(`/api/executive/${encodeURIComponent(market)}`, { cache: "no-store" });
    const payload = await res.json();
    if (!res.ok || payload.status !== "ok") throw new Error(payload.message || "API error");
    renderExecutive(payload.data);
  } catch (err) {
    syncEl.textContent = `error: ${err.message}`;
  }
}

selectEl?.addEventListener("change", loadExecutive);
refreshBtn?.addEventListener("click", loadExecutive);
loadExecutive();
setInterval(loadExecutive, refreshMs);
