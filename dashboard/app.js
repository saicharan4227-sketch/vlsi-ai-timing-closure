"use strict";

const $ = (selector) => document.querySelector(selector);
const number = (value, digits = 3) =>
  typeof value === "number" && Number.isFinite(value) ? value.toFixed(digits) : "n/a";
const escapeText = (value) => String(value ?? "n/a")
  .replaceAll("&", "&amp;")
  .replaceAll("<", "&lt;")
  .replaceAll(">", "&gt;")
  .replaceAll('"', "&quot;")
  .replaceAll("'", "&#39;");

function card(label, before, after, unit, digits = 3) {
  const delta = typeof before === "number" && typeof after === "number"
    ? `${number(after - before, digits)} ${unit} change`
    : "Comparison unavailable";
  return `<article class="metric-card"><span class="label">${escapeText(label)}</span>
    <span class="value">${number(after, digits)}<small> ${escapeText(unit)}</small></span>
    <span class="sub">Baseline ${number(before, digits)} ${escapeText(unit)} &middot; ${escapeText(delta)}</span></article>`;
}

function drawBars(target, entries, unit, digits = 3) {
  const host = $(target);
  if (!entries.some((entry) => typeof entry.base === "number" || typeof entry.balanced === "number")) {
    host.innerHTML = '<div class="empty">No measured metric is available.<br>Complete both ORFS runs to populate this chart.</div>';
    return;
  }
  const values = entries.flatMap((entry) => [entry.base, entry.balanced]).filter((v) => typeof v === "number" && Number.isFinite(v));
  const min = Math.min(0, ...values);
  const max = Math.max(0, ...values);
  const span = max - min || 1;
  const chartWidth = 520;
  const chartHeight = 145;
  const left = 44;
  const right = 8;
  const zeroX = left + ((0 - min) / span) * (chartWidth - left - right);
  const rows = entries.map((entry, index) => {
    const y = 30 + index * 52;
    const bars = [["base", entry.base, "bar-base"], ["balanced", entry.balanced, "bar-balanced"]];
    return bars.map(([key, value, klass], barIndex) => {
      if (typeof value !== "number" || !Number.isFinite(value)) return "";
      const endX = left + ((value - min) / span) * (chartWidth - left - right);
      const x = Math.min(zeroX, endX);
      const width = Math.max(1, Math.abs(endX - zeroX));
      const barY = y + barIndex * 13;
      return `<rect class="${klass}" x="${x}" y="${barY}" width="${width}" height="8" rx="3">
        <title>${escapeText(entry.label)} ${key}: ${number(value, digits)} ${escapeText(unit)}</title></rect>`;
    }).join("") + `<text x="0" y="${y + 10}">${escapeText(entry.label)}</text>`;
  }).join("");
  host.innerHTML = `<svg viewBox="0 0 ${chartWidth} ${chartHeight}" role="img" aria-label="${escapeText(unit)} comparison">
    <line class="grid" x1="${zeroX}" x2="${zeroX}" y1="12" y2="${chartHeight - 4}"></line>${rows}</svg>`;
}

function renderPaths(comparison) {
  const host = $("#paths");
  const rows = [];
  for (const [variant, design] of Object.entries(comparison)) {
    for (const type of ["setup", "hold"]) {
      const path = design?.[`critical_${type}_path`];
      const slack = path?.slack_ns;
      const klass = typeof slack === "number" && slack < 0 ? "negative" : "positive";
      const steps = (path?.steps || []).map((step) =>
        `<li><span>${escapeText(step.pin)}</span><small>${escapeText(step.cell || step.net || "port")}</small></li>`
      ).join('<li class="arrow" aria-hidden="true">&rarr;</li>');
      rows.push(`<div class="path-row"><span class="path-type">${variant} / ${type} / ${escapeText(design?.[`${type}_status`])}</span>
        <span class="endpoint">${escapeText(path?.startpoint)} &rarr; ${escapeText(path?.endpoint)}</span>
        <span class="slack ${klass}">Slack ${number(slack)} ns</span>
        ${steps ? `<ol class="path-steps" aria-label="${type} timing path">${steps}</ol>` : ""}</div>`);
    }
  }
  host.innerHTML = rows.join("") || '<div class="empty">No critical-path report available.</div>';
}

function renderRecommendations(comparison) {
  const items = Object.values(comparison).flatMap((design) =>
    (design?.recommendations || []).map((item) => ({ variant: design.variant, ...item }))
  );
  $("#recommendations").innerHTML = items.map((item) =>
    `<div class="recommendation"><strong>${escapeText(item.variant)} / ${escapeText(item.category)} / ${escapeText(item.severity)}</strong>
      <p class="evidence">${escapeText(item.evidence)}</p><p>${escapeText(item.action)}</p></div>`
  ).join("") || '<div class="empty">No recommendations are available.</div>';
}

function renderTable(comparison, delta) {
  const fields = [
    ["Setup TNS (ns)", "setup_tns_ns", "setup_tns_ns_delta"],
    ["Hold TNS (ns)", "hold_tns_ns", "hold_tns_ns_delta"],
    ["Area (um2)", "area_um2", "area_um2_change_percent"],
    ["Power (W)", "power_w", "power_w_change_percent"],
  ];
  const rows = fields.map(([label, key, deltaKey]) => {
    const before = comparison.baseline?.metrics?.[key];
    const after = comparison.balanced?.metrics?.[key];
    const change = delta[deltaKey];
    const suffix = deltaKey.endsWith("percent") ? "%" : " ns";
    return `<tr><td>${label}</td><td>${number(before)}</td><td>${number(after)}</td><td>${number(change)}${typeof change === "number" ? suffix : ""}</td></tr>`;
  }).join("");
  $("#delta-table").innerHTML = `<table class="delta-table"><thead><tr><th>Metric</th><th>Baseline</th><th>Balanced</th><th>Delta</th></tr></thead><tbody>${rows}</tbody></table>`;
}

function renderCongestion(comparison) {
  const rows = [];
  for (const [variant, design] of Object.entries(comparison)) {
    for (const [key, value] of Object.entries(design?.congestion_metrics || {})) {
      rows.push(`<div class="congestion-row"><span class="variant">${escapeText(variant)}</span>
        <span class="key">${escapeText(key)}</span><span class="value">${number(value, 3)}</span></div>`);
    }
  }
  const links = Object.keys(comparison).map((variant) =>
    `<a href="../results/variants/${encodeURIComponent(variant)}/reports/congestion.rpt">View ${escapeText(variant)} OpenROAD congestion report</a>`
  ).join("");
  $("#congestion").innerHTML = rows.length
    ? `${rows.join("")}<p class="report-links">${links}</p>`
    : `<div class="empty">No numeric congestion/overflow metric was emitted by this ORFS run.</div><p class="report-links">${links}</p>`;
}

async function main() {
  try {
    let report = window.PPA_REPORT;
    if (!report) {
      const response = await fetch("../results/summary.json", { cache: "no-store" });
      if (!response.ok) throw new Error("No measured results/summary.json found.");
      report = await response.json();
    }
    const baseline = report.baseline;
    const balanced = report.balanced;
    if (!baseline || !balanced || report.run?.results_are_tool_generated !== true) {
      throw new Error("The comparison is incomplete or is not marked as tool-generated.");
    }
    $("#run-status").textContent = "Measured ORFS run";
    $("#run-meta").textContent = `Run ${report.run.run_id} · ${report.run.platform} · core limit ${report.run.core_limit}`;
    const powerUnit = balanced.tool_provenance?.power_units || baseline.tool_provenance?.power_units || "unit unavailable";
    $("#metric-cards").innerHTML = [
      card("Setup WNS", baseline.metrics.setup_wns_ns, balanced.metrics.setup_wns_ns, "ns"),
      card("Hold WNS", baseline.metrics.hold_wns_ns, balanced.metrics.hold_wns_ns, "ns"),
      card("Cell area", baseline.metrics.area_um2, balanced.metrics.area_um2, "um2", 1),
      card("Total power", baseline.metrics.power_w, balanced.metrics.power_w, powerUnit, 6),
    ].join("");
    drawBars("#timing-chart", [
      { label: "Setup", base: baseline.metrics.setup_wns_ns, balanced: balanced.metrics.setup_wns_ns },
      { label: "Hold", base: baseline.metrics.hold_wns_ns, balanced: balanced.metrics.hold_wns_ns },
    ], "ns");
    drawBars("#area-chart", [{ label: "Area", base: baseline.metrics.area_um2, balanced: balanced.metrics.area_um2 }], "um2", 1);
    drawBars("#power-chart", [{ label: "Power", base: baseline.metrics.power_w, balanced: balanced.metrics.power_w }], powerUnit, 6);
    renderPaths({ baseline, balanced });
    renderRecommendations({ baseline, balanced });
    renderTable({ baseline, balanced }, report.delta_balanced_minus_baseline || {});
    renderCongestion({ baseline, balanced });
  } catch (error) {
    $("#run-status").textContent = "No comparison loaded";
    $("#metric-cards").innerHTML = '<article class="metric-card"><span class="label">Status</span><span class="value">Awaiting EDA</span><span class="sub">No synthetic metrics are displayed.</span></article>';
    for (const id of ["timing-chart", "area-chart", "power-chart", "paths", "recommendations", "delta-table", "congestion"]) {
      $(`#${id}`).innerHTML = `<div class="empty">${escapeText(error.message)}</div>`;
    }
  }
}

main();
