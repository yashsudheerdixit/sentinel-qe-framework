function renderLayerBars(playwright) {
  const container = document.getElementById("layer-bars");
  container.innerHTML = "";
  const layers = playwright?.by_layer || {};
  const entries = Object.entries(layers);
  if (entries.length === 0) {
    container.textContent = "No Playwright layer metrics recorded yet.";
    return;
  }

  for (const [layer, stats] of entries) {
    const pct = stats.total > 0 ? Math.round((stats.passed / stats.total) * 100) : 0;
    const row = document.createElement("div");
    row.innerHTML = `
      <div class="layer-row-top">
        <span><strong>@${layer}</strong> (${stats.passed}/${stats.total} passed)</span>
        <span>${pct}% • avg ${stats.avg_duration_ms} ms</span>
      </div>
      <div class="bar-track">
        <div class="bar-fill" style="width: ${pct}%"></div>
      </div>
    `;
    container.appendChild(row);
  }

  const projects = Object.entries(playwright?.by_project || {})
    .map(([name, st]) => `${name}: ${st.passed}/${st.total}`)
    .join(" | ");
  if (projects) {
    document.getElementById("browser-summary").textContent = projects;
  }
}

function renderPerf(perf) {
  const statsContainer = document.getElementById("perf-stats");
  const tbody = document.getElementById("perf-endpoints-body");
  const lat = perf?.latency_ms || {};

  document.getElementById("perf-rps").textContent = `${perf?.rps ?? "--"} RPS (${perf?.total_requests ?? 0} reqs)`;

  const chips = [
    ["p50", `${lat.p50 ?? "--"} ms`],
    ["p95", `${lat.p95 ?? "--"} ms`],
    ["p99", `${lat.p99 ?? "--"} ms`],
    ["Errors", `${perf?.error_rate_pct ?? "--"}%`],
  ];
  statsContainer.innerHTML = chips
    .map(([label, val]) => `<div class="stat-chip"><span>${label}</span><strong>${val}</strong></div>`)
    .join("");

  tbody.innerHTML = "";
  for (const [ep, m] of Object.entries(perf?.endpoints || {})) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><code>${ep}</code></td>
      <td>${m.count}</td>
      <td>${m.p50_ms} ms</td>
      <td>${m.p95_ms} ms</td>
      <td>${m.p99_ms} ms</td>
    `;
    tbody.appendChild(tr);
  }
}

function renderIncidentDetail(scenario) {
  const detail = document.getElementById("incident-detail");
  if (!scenario || !scenario.incident) {
    detail.textContent = "No Chaos RCA incident selected.";
    return;
  }
  const inc = scenario.incident;
  const corr = inc.correlation || {};
  const db = inc.database_state || {};
  const actions = (inc.recommended_actions || []).map((a) => `<li>${a}</li>`).join("");
  const anomalies = (db.anomalies || []).length
    ? db.anomalies.map((a) => `<li>${a}</li>`).join("")
    : "<li>No SQLite schema or inventory anomalies detected.</li>";

  detail.innerHTML = `
    <div class="badge-row">
      <span class="badge badge-critical">${inc.severity} • ${inc.classification}</span>
      <span class="badge">Chaos: ${scenario.chaos_mode}</span>
      <span class="badge">X-Request-ID: ${corr.primary_request_id || "n/a"}</span>
      <span class="badge">Engine: ${inc.triage_mode}</span>
    </div>
    <h3>${inc.ticket_title}</h3>
    <p>${inc.root_cause_summary}</p>
    <h4>Database Consistency Inspection</h4>
    <ul>${anomalies}</ul>
    <h4>Recommended Remediation</h4>
    <ul>${actions}</ul>
    <h4>Correlated Log Evidence (logs/app.jsonl)</h4>
    <pre class="code-box">${JSON.stringify(corr.sample_log_errors || [], null, 2)}</pre>
  `;
}

function renderChaosViewer(chaos) {
  const tabs = document.getElementById("incident-tabs");
  tabs.innerHTML = "";
  const scenarios = chaos?.scenarios || [];
  if (scenarios.length === 0) {
    document.getElementById("incident-detail").textContent = "Run `python -m ai_qe.run_chaos_demo` to populate Chaos RCA incidents.";
    return;
  }

  scenarios.forEach((sc, idx) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `tab-btn ${idx === 0 ? "active" : ""}`;
    btn.textContent = `${sc.chaos_mode} → ${sc.actual_classification}`;
    btn.addEventListener("click", () => {
      tabs.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      renderIncidentDetail(sc);
    });
    tabs.appendChild(btn);
  });
  renderIncidentDetail(scenarios[0]);
}

async function initDashboard() {
  try {
    const res = await fetch("./data/qe_metrics.json", { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    const ov = data.overview || {};
    document.getElementById("generated-at").textContent = `Updated: ${new Date(data.generated_at).toLocaleString()}`;
    document.getElementById("kpi-pass-rate").textContent = `${ov.overall_pass_rate_pct ?? 0}%`;
    document.getElementById("kpi-pass-sub").textContent = `${ov.total_passed ?? 0} of ${ov.total_automated_checks ?? 0} passing`;
    document.getElementById("kpi-total-checks").textContent = `${ov.total_automated_checks ?? 0}`;
    document.getElementById("kpi-checks-sub").textContent =
      `Playwright (${data.playwright?.total ?? 0}) + Pytest (${data.pytest?.total ?? 0})`;
    document.getElementById("kpi-p95").textContent = `${ov.p95_latency_ms ?? 0} ms`;
    document.getElementById("kpi-sla-sub").textContent = ov.perf_sla_passed ? "SLA Gate: PASS (<250ms)" : "SLA Gate: FAIL";
    document.getElementById("kpi-chaos").textContent = `${ov.chaos_defects_diagnosed ?? 0}`;

    renderLayerBars(data.playwright);
    renderPerf(data.performance);
    renderChaosViewer(data.chaos_rca);
  } catch (err) {
    document.getElementById("generated-at").textContent = `Serve via HTTP (python -m http.server -d docs) to load ./data/qe_metrics.json (${err.message})`;
  }
}

initDashboard();

/* Interactive micro-interactions (velocity tilt + magnetic buttons) */
(function () {
  if (typeof window === "undefined") return;
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  document.addEventListener("pointermove", (e) => {
    const card = e.target.closest?.(".kpi-card, .card, .chart-card, .metric-card");
    if (card) {
      const r = card.getBoundingClientRect();
      const px = (e.clientX - r.left) / r.width - 0.5;
      const py = (e.clientY - r.top) / r.height - 0.5;
      card.style.transform = `perspective(800px) rotateX(${(-py * 4).toFixed(2)}deg) rotateY(${(px * 4).toFixed(2)}deg) translateY(-2px)`;
    }
    const btn = e.target.closest?.(".btn-github, .btn-primary");
    if (btn) {
      const r = btn.getBoundingClientRect();
      const dx = (e.clientX - r.left - r.width / 2) * 0.14;
      const dy = (e.clientY - r.top - r.height / 2) * 0.14;
      btn.style.transform = `translate3d(${dx.toFixed(1)}px, ${dy.toFixed(1)}px, 0)`;
    }
  });
  document.addEventListener("pointerout", (e) => {
    const card = e.target.closest?.(".kpi-card, .card, .chart-card, .metric-card");
    if (card && (!e.relatedTarget || !card.contains(e.relatedTarget))) {
      card.style.transform = "";
    }
    const btn = e.target.closest?.(".btn-github, .btn-primary");
    if (btn && (!e.relatedTarget || !btn.contains(e.relatedTarget))) {
      btn.style.transform = "";
    }
  });
})();
