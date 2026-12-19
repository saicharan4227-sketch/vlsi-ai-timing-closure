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

function singleCard(label, value, unit, digits = 3) {
  return `<article class="metric-card"><span class="label">${escapeText(label)}</span>
    <span class="value">${number(value, digits)}<small> ${escapeText(unit)}</small></span>
    <span class="sub">Measured routed ORFS result</span></article>`;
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
      const series = key === "base" ? (entry.baseLabel || "baseline") : "balanced";
      return `<rect class="${klass}" x="${x}" y="${barY}" width="${width}" height="8" rx="3">
        <title>${escapeText(entry.label)} ${escapeText(series)}: ${number(value, digits)} ${escapeText(unit)}</title></rect>`;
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

function renderTable(comparison, delta, powerUnit) {
  const fields = [
    ["Setup TNS (ns)", "setup_tns_ns", "setup_tns_ns_delta"],
    ["Hold TNS (ns)", "hold_tns_ns", "hold_tns_ns_delta"],
    ["Area (um2)", "area_um2", "area_um2_change_percent"],
    [`Power (${powerUnit})`, "power_w", "power_w_change_percent"],
  ];
  const rows = fields.map(([label, key, deltaKey]) => {
    const before = comparison.baseline?.metrics?.[key];
    const after = comparison.balanced?.metrics?.[key];
    const change = delta[deltaKey];
    const suffix = deltaKey.endsWith("percent") ? "%" : " ns";
    return `<tr><td>${escapeText(label)}</td><td>${number(before)}</td><td>${number(after)}</td><td>${number(change)}${typeof change === "number" ? suffix : ""}</td></tr>`;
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
  const resultPrefix = window.PPA_REPORT ? "variants" : "../results/variants";
  const links = Object.keys(comparison).map((variant) =>
    `<a href="${resultPrefix}/${encodeURIComponent(variant)}/reports/congestion.rpt">View ${escapeText(variant)} OpenROAD congestion report</a>`
  ).join("");
  $("#congestion").innerHTML = rows.length
    ? `${rows.join("")}<p class="report-links">${links}</p>`
    : `<div class="empty">No numeric congestion/overflow metric was emitted by this ORFS run.</div><p class="report-links">${links}</p>`;
}

function renderLayouts(designs) {
  const host = $("#layout-grid");
  const imagePrefix = window.PPA_REPORT ? "images" : "../results/images";
  host.innerHTML = designs.map(({ label, variant }) =>
    `<figure><figcaption>${escapeText(label)}</figcaption>
      <img src="${imagePrefix}/layout-${encodeURIComponent(variant)}.svg"
        alt="${escapeText(label)} standard-cell placement layout"
        onerror="this.closest('figure').classList.add('missing')"></figure>`
  ).join("");
}

function renderSingleDesign(report) {
  const design = report.design;
  if (!design || report.run?.results_are_tool_generated !== true) {
    throw new Error("The uploaded-design report is incomplete or is not marked as tool-generated.");
  }
  const metrics = design.metrics || {};
  const variant = design.variant || "uploaded";
  const powerUnit = design.tool_provenance?.power_units || "unit unavailable";
  $("#run-status").textContent = "Measured ORFS single-design run";
  $("#run-meta").textContent = `Run ${report.run.run_id} · ${report.run.platform} · core limit ${report.run.core_limit}`;
  $(".intro h2").textContent = "Uploaded design";
  $(".intro p").textContent = "Measured post-route metrics and recommendations for this uploaded RTL and SDC.";
  $("#metrics-eyebrow").textContent = "MEASURED RESULTS";
  $("#comparison-legend").textContent = `${variant} · routed OpenROAD result`;
  $("#power-chart-title").textContent = `Total power (${powerUnit})`;
  $("#metric-cards").innerHTML = [
    singleCard("Setup WNS", metrics.setup_wns_ns, "ns"),
    singleCard("Setup TNS", metrics.setup_tns_ns, "ns"),
    singleCard("Hold WNS", metrics.hold_wns_ns, "ns"),
    singleCard("Hold TNS", metrics.hold_tns_ns, "ns"),
    singleCard("Cell area", metrics.area_um2, "um2", 1),
    singleCard("Total power", metrics.power_w, powerUnit, 8),
  ].join("");
  drawBars("#timing-chart", [
    { label: "Setup", base: metrics.setup_wns_ns, baseLabel: variant },
    { label: "Hold", base: metrics.hold_wns_ns, baseLabel: variant },
  ], "ns");
  drawBars("#area-chart", [{ label: "Area", base: metrics.area_um2 }], "um2", 1);
  drawBars("#power-chart", [{
    label: "Power",
    base: metrics.power_w,
    baseLabel: variant,
  }], powerUnit, 8);
  renderPaths({ [variant]: design });
  renderRecommendations({ [variant]: design });
  renderCongestion({ [variant]: design });
  renderLayouts([{ label: `${variant} final placement`, variant }]);
  const rows = [
    ["Setup TNS (ns)", metrics.setup_tns_ns, 4],
    ["Hold TNS (ns)", metrics.hold_tns_ns, 4],
    ["Cell area (um2)", metrics.area_um2, 2],
    [`Total power (${powerUnit})`, metrics.power_w, 8],
    ["Setup status", design.setup_status, 3],
    ["Hold status", design.hold_status, 3],
  ].map(([label, value, digits]) =>
    `<tr><td>${escapeText(label)}</td><td>${escapeText(typeof value === "number" ? number(value, digits) : value)}</td></tr>`
  ).join("");
  $("#delta-table").innerHTML = `<table class="delta-table"><thead><tr><th>Measured metric</th><th>Value</th></tr></thead><tbody>${rows}</tbody></table>`;
}

async function initializeUploadForm() {
  const form = $("#upload-form");
  const button = $("#upload-submit");
  const status = $("#upload-backend-status");
  const message = $("#upload-message");
  const runPanel = $("#upload-run");
  let backendReady = false;
  try {
    const response = await fetch("/api/health", { cache: "no-store" });
    const health = await response.json();
    backendReady = response.ok && health.ready === true;
    status.textContent = health.message || "Upload backend unavailable.";
    status.classList.toggle("ready", backendReady);
    status.classList.toggle("error", !backendReady);
  } catch {
    status.textContent = "Upload backend unavailable. Open this page from the local authenticated upload server to submit designs.";
    status.classList.add("error");
  }
  button.disabled = !backendReady;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!backendReady) return;
    const rtlFile = $("#upload-rtl").files[0];
    const sdcFile = $("#upload-sdc").files[0];
    if (!rtlFile || !sdcFile) {
      message.textContent = "Select both a Verilog RTL file and an SDC file.";
      return;
    }
    if (!rtlFile.name.toLowerCase().endsWith(".v") || !sdcFile.name.toLowerCase().endsWith(".sdc")) {
      message.textContent = "Choose a .v Verilog file and a .sdc constraints file.";
      return;
    }
    button.disabled = true;
    message.textContent = "Validating files and creating a dedicated GitHub Actions run...";
    try {
      const payload = {
        top_module: $("#upload-top-module").value.trim(),
        rtl: await rtlFile.text(),
        sdc: await sdcFile.text(),
        public_consent: $("#upload-consent").checked,
      };
      const response = await fetch("/api/submissions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "GitHub submission failed.");
      runPanel.hidden = false;
      runPanel.replaceChildren();
      const branchText = document.createElement("p");
      branchText.textContent = `Branch: ${result.branch} · commit ${result.commit.slice(0, 12)}`;
      const runLink = document.createElement("a");
      runLink.href = result.workflow_url;
      runLink.target = "_blank";
      runLink.rel = "noopener noreferrer";
      runLink.textContent = "Open GitHub Actions";
      const state = document.createElement("p");
      state.id = "upload-run-state";
      state.textContent = "Waiting for GitHub Actions to queue the EDA run...";
      runPanel.append(branchText, runLink, state);
      message.textContent = "Submission pushed. The cloud workflow runs the uploaded RTL through OpenROAD/ SKY130HD.";
      pollRun(result.branch, state, runLink);
    } catch (error) {
      message.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
}

function pollRun(branch, state, runLink) {
  let attempts = 0;
  const poll = async () => {
    attempts += 1;
    try {
      const response = await fetch(`/api/runs?branch=${encodeURIComponent(branch)}`, { cache: "no-store" });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Could not read run status.");
      if (result.run) {
        runLink.href = result.run.url;
        const conclusion = result.run.conclusion ? ` · ${result.run.conclusion}` : "";
        state.textContent = `GitHub Actions: ${result.run.status}${conclusion}`;
        if (result.run.status === "completed") return;
      }
    } catch (error) {
      state.textContent = error.message;
    }
    if (attempts < 120) window.setTimeout(poll, 12000);
  };
  window.setTimeout(poll, 4000);
}

async function main() {
  try {
    let report = window.PPA_REPORT;
    if (!report) {
      const response = await fetch("../results/summary.json", { cache: "no-store" });
      if (!response.ok) throw new Error("No measured results/summary.json found.");
      report = await response.json();
    }
    if (report.design) {
      renderSingleDesign(report);
      return;
    }
    const baseline = report.baseline;
    const balanced = report.balanced;
    if (!baseline || !balanced || report.run?.results_are_tool_generated !== true) {
      throw new Error("The comparison is incomplete or is not marked as tool-generated.");
    }
    $("#run-status").textContent = "Measured ORFS run";
    $("#run-meta").textContent = `Run ${report.run.run_id} · ${report.run.platform} · core limit ${report.run.core_limit}`;
    const powerUnit = balanced.tool_provenance?.power_units || baseline.tool_provenance?.power_units || "unit unavailable";
    $("#power-chart-title").textContent = `Total power (${powerUnit})`;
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
    renderTable({ baseline, balanced }, report.delta_balanced_minus_baseline || {}, powerUnit);
    renderCongestion({ baseline, balanced });
    renderLayouts([
      { label: "Baseline", variant: "baseline" },
      { label: "Balanced", variant: "balanced" },
    ]);
  } catch (error) {
    $("#run-status").textContent = "No comparison loaded";
    $("#metric-cards").innerHTML = '<article class="metric-card"><span class="label">Status</span><span class="value">Awaiting EDA</span><span class="sub">No synthetic metrics are displayed.</span></article>';
    for (const id of ["timing-chart", "area-chart", "power-chart", "paths", "recommendations", "delta-table", "congestion"]) {
      $(`#${id}`).innerHTML = `<div class="empty">${escapeText(error.message)}</div>`;
    }
  }
}

initializeUploadForm();
main();
