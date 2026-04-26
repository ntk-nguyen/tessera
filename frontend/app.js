// Tessera dashboard — vanilla JS

const $ = (sel) => document.querySelector(sel);

function todayISO() {
  const d = new Date();
  return d.toISOString().slice(0, 10);
}

async function loadScan(asOf) {
  $("#status").textContent = "scanning…";
  try {
    const params = new URLSearchParams();
    if (asOf) params.set("as_of", asOf);
    const r = await fetch(`/api/scan?${params.toString()}`);
    const data = await r.json();
    render(data);
  } catch (e) {
    $("#status").textContent = `error: ${e.message}`;
  }
}

function dirArrow(d) {
  if (d === 1) return "↑";
  if (d === -1) return "↓";
  return "·";
}

function bar(v) {
  const w = Math.max(0, Math.min(100, v));
  return `<span class="bar" style="--w:${w}%"></span>`;
}

function render(data) {
  $("#status").textContent =
    data.warning ? data.warning :
    `${data.rows.length} setups · ${data.source || "live"} · ${data.as_of}`;

  const rows = data.rows || [];
  const aCount = rows.filter((r) => r.tier === "A").length;
  const bCount = rows.filter((r) => r.tier === "B").length;
  const watchCount = rows.filter((r) => r.tier === "watchlist").length;

  $("#summary").innerHTML = `
    <div class="kpi"><div class="label">A-tier</div><div class="value tier-A">${aCount}</div></div>
    <div class="kpi"><div class="label">B-tier</div><div class="value tier-B">${bCount}</div></div>
    <div class="kpi"><div class="label">Watchlist</div><div class="value tier-watchlist">${watchCount}</div></div>
    <div class="kpi"><div class="label">As of</div><div class="value">${data.as_of}</div></div>
  `;

  const tbody = $("#setups tbody");
  tbody.innerHTML = rows.map((r) => `
    <tr>
      <td><strong>${r.ticker}</strong></td>
      <td class="tier-${r.tier}">${r.tier}</td>
      <td class="score">${(r.score ?? 0).toFixed(1)}</td>
      <td class="dir-${r.direction}">${dirArrow(r.direction)}</td>
      <td>${r.strike ?? "—"}</td>
      <td>${r.option_type ?? "—"}</td>
      <td>${r.expiry ?? "—"}</td>
      <td>${r.contract_mid != null ? r.contract_mid.toFixed(2) : "—"}</td>
      <td class="sig">${(r.momentum ?? 0).toFixed(0)} ${bar(r.momentum)}</td>
      <td class="sig">${(r.squeeze ?? 0).toFixed(0)} ${bar(r.squeeze)}</td>
      <td class="sig">${(r.flow ?? 0).toFixed(0)} ${bar(r.flow)}</td>
      <td class="sig">${(r.iv_edge ?? 0).toFixed(0)} ${bar(r.iv_edge)}</td>
      <td class="sig">${(r.catalyst ?? 0).toFixed(0)} ${bar(r.catalyst)}</td>
    </tr>
  `).join("");
}

document.addEventListener("DOMContentLoaded", () => {
  $("#asof").value = todayISO();
  $("#rescan").addEventListener("click", () => loadScan($("#asof").value));
  loadScan($("#asof").value);
});
