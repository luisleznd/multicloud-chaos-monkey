(() => {
  const ui = {
    selectedCloud: "aws",
    selectedLevel: 1,
    fleetFilter: "all",
    status: null,
    targets: [],
  };

  const els = {
    modeBadge: document.getElementById("mode-badge"),
    leashBadge: document.getElementById("leash-badge"),
    stealthBadge: document.getElementById("stealth-badge"),
    clockTime: document.getElementById("clock-time"),
    clockWindow: document.getElementById("clock-window"),
    killSwitchBtn: document.getElementById("kill-switch-btn"),
    metricEnabled: document.getElementById("metric-enabled"),
    metricTotalSub: document.getElementById("metric-total-sub"),
    metricEcs: document.getElementById("metric-ecs"),
    metricEcsSub: document.getElementById("metric-ecs-sub"),
    metricProtected: document.getElementById("metric-protected"),
    metricGuardSub: document.getElementById("metric-guard-sub"),
    metricDrills: document.getElementById("metric-drills"),
    cloudSelector: document.getElementById("cloud-selector"),
    faultSelect: document.getElementById("fault-select"),
    ecsClusterGroup: document.getElementById("ecs-cluster-group"),
    clusterSelect: document.getElementById("cluster-select"),
    levelSelector: document.getElementById("level-selector"),
    previewCpu: document.getElementById("preview-cpu"),
    previewDelay: document.getElementById("preview-delay"),
    previewLoss: document.getElementById("preview-loss"),
    previewDuration: document.getElementById("preview-duration"),
    toggleLeashed: document.getElementById("toggle-leashed"),
    toggleStealth: document.getElementById("toggle-stealth"),
    toggleBh: document.getElementById("toggle-bh"),
    inputMinHealthy: document.getElementById("input-min-healthy"),
    inputMaxBlast: document.getElementById("input-max-blast"),
    runDrillBtn: document.getElementById("run-drill-btn"),
    drillFeedback: document.getElementById("drill-feedback"),
    fleetFilters: document.getElementById("fleet-filters"),
    fleetTableBody: document.getElementById("fleet-table-body"),
    resetFleetBtn: document.getElementById("reset-fleet-btn"),
    auditList: document.getElementById("audit-list"),
    scoreReadiness: document.getElementById("score-readiness"),
    scoreTotal: document.getElementById("score-total"),
  };

  async function api(path, options = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    const raw = await res.text();
    let data = {};
    try {
      data = raw ? JSON.parse(raw) : {};
    } catch {
      data = { error: raw || `Request failed (${res.status})` };
    }
    if (!res.ok) {
      throw new Error(data.error || `Request failed (${res.status})`);
    }
    return data;
  }

  function escapeHtml(text) {
    return String(text)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function renderStatus(status) {
    ui.status = status;
    els.modeBadge.textContent = `${status.mode.toUpperCase()} MODE`;

    if (status.leashed) {
      els.leashBadge.textContent = "LEASHED (DRY-RUN)";
      els.leashBadge.className = "badge badge-amber";
      els.killSwitchBtn.textContent = "Safety Leash: On";
      els.killSwitchBtn.className = "btn btn-kill-switch safe";
      els.runDrillBtn.textContent = "Run Dry-Run Drill";
      els.runDrillBtn.className = "btn btn-primary-dry";
    } else {
      els.leashBadge.textContent = "LIVE ARMED";
      els.leashBadge.className = "badge badge-crimson";
      els.killSwitchBtn.textContent = "Enable Dry-Run Leash";
      els.killSwitchBtn.className = "btn btn-kill-switch";
      els.runDrillBtn.textContent = "Execute LIVE Chaos Drill";
      els.runDrillBtn.className = "btn btn-primary-live";
    }

    if (status.stealth_mode) {
      els.stealthBadge.textContent = "STEALTH MODE";
      els.stealthBadge.className = "badge badge-amber";
    } else {
      els.stealthBadge.textContent = "ALERTS ON";
      els.stealthBadge.className = "badge badge-muted";
    }

    els.clockTime.textContent = status.business_hours_message;
    els.clockWindow.textContent = status.business_hours_allowed
      ? `Window open (${status.operator_timezone})`
      : `Outside window (${status.enforce_business_hours ? "blocking drills" : "gate bypassed in demo"})`;

    els.toggleLeashed.checked = status.leashed;
    els.toggleStealth.checked = status.stealth_mode;
    els.toggleBh.checked = status.enforce_business_hours;
    els.inputMinHealthy.value = status.min_healthy_instances;
    els.inputMaxBlast.value = status.max_blast_percent;

    const m = status.metrics;
    els.metricEnabled.textContent = m.chaos_enabled_running;
    els.metricTotalSub.textContent = `of ${m.total_targets} discovered resources`;
    els.metricEcs.textContent = m.ecs_tasks_running;
    els.metricEcsSub.textContent = `${status.ecs_clusters.length} ECS cluster(s) monitored`;
    els.metricProtected.textContent = m.protected_targets;
    els.metricGuardSub.textContent = `Min healthy: ${status.min_healthy_instances} · Max blast: ${status.max_blast_percent}%`;
    els.metricDrills.textContent = m.drills_executed;

    const currentCluster = els.clusterSelect.value;
    els.clusterSelect.innerHTML = '<option value="">All ECS Clusters</option>';
    for (const cluster of status.ecs_clusters) {
      const opt = document.createElement("option");
      opt.value = cluster;
      opt.textContent = cluster;
      if (cluster === currentCluster) opt.selected = true;
      els.clusterSelect.appendChild(opt);
    }

    updateStressPreview();
    syncFaultOptions();
  }

  function updateStressPreview() {
    if (!ui.status) return;
    const p = ui.status.stress_profiles[String(ui.selectedLevel)];
    if (!p) return;
    els.previewCpu.textContent = `${p.cpu_pct}%`;
    els.previewDelay.textContent = `${p.delay_ms}ms`;
    els.previewLoss.textContent = `${p.loss_pct}%`;
    els.previewDuration.textContent = `${p.duration}s`;
  }

  function syncFaultOptions() {
    const ecsOption = els.faultSelect.querySelector('option[value="ecs_kill"]');
    const isAws = ui.selectedCloud === "aws";
    ecsOption.disabled = !isAws;
    if (!isAws && els.faultSelect.value === "ecs_kill") {
      els.faultSelect.value = "termination";
    }
    const showCluster = isAws && els.faultSelect.value === "ecs_kill";
    els.ecsClusterGroup.classList.toggle("hidden", !showCluster);
  }

  function renderTargets(targets) {
    ui.targets = targets;
    const filtered = targets.filter((t) => {
      if (ui.fleetFilter === "all") return true;
      if (ui.fleetFilter === "ecs_task") return t.kind === "ecs_task";
      if (ui.fleetFilter === "ec2") return t.kind === "ec2";
      return t.cloud !== "aws";
    });

    if (!filtered.length) {
      els.fleetTableBody.innerHTML = '<tr><td colspan="5" class="mono">No targets match this filter.</td></tr>';
      return;
    }

    els.fleetTableBody.innerHTML = filtered.map((t) => {
      const groupLabel = t.group
        ? `${escapeHtml(t.group)}${t.cluster ? ` @ ${escapeHtml(t.cluster)}` : ""}`
        : (t.cluster ? `standalone @ ${escapeHtml(t.cluster)}` : "standalone");

      let guardBadge = '<span class="badge badge-emerald">Eligible</span>';
      if (t.status !== "running") {
        guardBadge = `<span class="badge badge-crimson">${escapeHtml(t.status)}</span>`;
      } else if (!t.chaos_enabled) {
        guardBadge = '<span class="badge badge-muted">Opted Out</span>';
      } else if (t.protected) {
        guardBadge = `<span class="badge badge-amber">Protected (${t.group_running} healthy)</span>`;
      } else if (t.group_running !== null) {
        guardBadge = `<span class="badge badge-emerald">Eligible (${t.group_running} healthy)</span>`;
      }

      return `
        <tr>
          <td>
            <div class="resource-primary">${escapeHtml(t.id)}</div>
            <div class="resource-sub">${escapeHtml(t.name)} · ${escapeHtml(t.region)}</div>
          </td>
          <td>
            <span class="badge badge-steel">${escapeHtml(t.cloud)}</span>
            <div class="resource-sub">${escapeHtml(t.launch_type)}</div>
          </td>
          <td class="mono">${groupLabel}</td>
          <td>${guardBadge}</td>
          <td>
            <label class="switch" aria-label="Toggle chaos-enabled for ${escapeHtml(t.id)}">
              <input type="checkbox" data-toggle-id="${escapeHtml(t.id)}" ${t.chaos_enabled ? "checked" : ""}>
              <span class="slider"></span>
            </label>
          </td>
        </tr>
      `;
    }).join("");
  }

  function renderHistory(history) {
    if (!history.length) {
      els.auditList.innerHTML = '<div class="empty-state">No chaos drills triggered yet. Run a drill from the console above to inspect blast-radius enforcement.</div>';
      return;
    }
    els.auditList.innerHTML = history.map((item) => {
      const statusCls = item.status === "executed" ? "badge-emerald" : "badge-amber";
      const modeBadge = item.leashed
        ? '<span class="badge badge-amber">DRY-RUN</span>'
        : '<span class="badge badge-crimson">LIVE</span>';
      const ts = new Date(item.timestamp).toLocaleTimeString();
      return `
        <div class="audit-item">
          <div class="audit-meta">
            <div>
              <span class="badge ${statusCls}">${escapeHtml(item.status)}</span>
              ${modeBadge}
              <span class="badge badge-steel">${escapeHtml(item.cloud)} · ${escapeHtml(item.fault)} · L${item.stress_level}</span>
            </div>
            <span class="mono" style="color: var(--text-muted)">${escapeHtml(item.id)} · ${escapeHtml(ts)}</span>
          </div>
          <div class="audit-summary">${escapeHtml(item.summary)}</div>
        </div>
      `;
    }).join("");
  }

  async function refreshAll() {
    const [status, targetsData, historyData] = await Promise.all([
      api("/api/status"),
      api("/api/targets"),
      api("/api/history"),
    ]);
    renderStatus(status);
    renderTargets(targetsData.targets);
    renderHistory(historyData.history);
  }

  async function pushConfig(patch) {
    try {
      const status = await api("/api/leash", {
        method: "POST",
        body: JSON.stringify(patch),
      });
      renderStatus(status);
      const targetsData = await api("/api/targets");
      renderTargets(targetsData.targets);
      return true;
    } catch (err) {
      setFeedback(err.message, "error");
      return false;
    }
  }

  function setFeedback(text, kind = "") {
    els.drillFeedback.textContent = text;
    els.drillFeedback.className = `drill-feedback ${kind}`.trim();
  }

  // Event bindings
  els.cloudSelector.addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-cloud]");
    if (!btn) return;
    ui.selectedCloud = btn.dataset.cloud;
    for (const b of els.cloudSelector.querySelectorAll("button")) {
      b.classList.toggle("active", b === btn);
    }
    syncFaultOptions();
  });

  els.faultSelect.addEventListener("change", syncFaultOptions);

  els.levelSelector.addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-level]");
    if (!btn) return;
    ui.selectedLevel = Number(btn.dataset.level);
    for (const b of els.levelSelector.querySelectorAll("button")) {
      b.classList.toggle("active", b === btn);
    }
    updateStressPreview();
  });

  els.toggleLeashed.addEventListener("change", () => {
    pushConfig({ leashed: els.toggleLeashed.checked });
  });

  els.toggleStealth.addEventListener("change", () => {
    pushConfig({ stealth_mode: els.toggleStealth.checked });
  });

  els.toggleBh.addEventListener("change", () => {
    pushConfig({ enforce_business_hours: els.toggleBh.checked });
  });

  els.inputMinHealthy.addEventListener("change", () => {
    pushConfig({ min_healthy_instances: Number(els.inputMinHealthy.value) });
  });

  els.inputMaxBlast.addEventListener("change", () => {
    pushConfig({ max_blast_percent: Number(els.inputMaxBlast.value) });
  });

  els.killSwitchBtn.addEventListener("click", async () => {
    if (await pushConfig({ leashed: true })) {
      setFeedback("New dashboard drills are dry runs. In-flight work is not canceled.", "skipped");
    }
  });

  els.runDrillBtn.addEventListener("click", async () => {
    els.runDrillBtn.disabled = true;
    try {
      const payload = {
        cloud: ui.selectedCloud,
        fault: els.faultSelect.value,
        stress_level: ui.selectedLevel,
      };
      if (ui.selectedCloud === "aws" && els.faultSelect.value === "ecs_kill" && els.clusterSelect.value) {
        payload.cluster = els.clusterSelect.value;
      }
      const res = await api("/api/drill", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setFeedback(`[${res.drill.status.toUpperCase()}] ${res.drill.summary}`, res.drill.status);
      await refreshAll();
    } catch (err) {
      setFeedback(err.message, "error");
    } finally {
      els.runDrillBtn.disabled = false;
    }
  });

  els.fleetFilters.addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-filter]");
    if (!btn) return;
    ui.fleetFilter = btn.dataset.filter;
    for (const b of els.fleetFilters.querySelectorAll("button")) {
      b.classList.toggle("active", b === btn);
    }
    renderTargets(ui.targets);
  });

  els.fleetTableBody.addEventListener("change", async (e) => {
    const input = e.target.closest("input[data-toggle-id]");
    if (!input) return;
    try {
      await api("/api/targets/toggle", {
        method: "POST",
        body: JSON.stringify({ id: input.dataset.toggleId }),
      });
      await refreshAll();
    } catch (err) {
      setFeedback(err.message, "error");
    }
  });

  els.resetFleetBtn.addEventListener("click", async () => {
    try {
      await api("/api/reset", { method: "POST", body: "{}" });
      setFeedback("Demo fleet restored to healthy running baseline.", "executed");
      await refreshAll();
    } catch (err) {
      setFeedback(err.message, "error");
    }
  });

  // Interactive GameDay Scorecard
  const scoreIds = ["mttd", "triage", "healing", "slo"];
  function updateScorecard() {
    let total = 0;
    for (const key of scoreIds) {
      const val = Number(document.getElementById(`score-${key}`).value);
      document.getElementById(`val-${key}`).textContent = `${val} / 25`;
      total += val;
    }
    els.scoreTotal.textContent = `${total} / 100`;
    if (total >= 85) {
      els.scoreReadiness.textContent = "PRODUCTION READY";
      els.scoreReadiness.className = "badge badge-emerald";
    } else if (total >= 65) {
      els.scoreReadiness.textContent = "NEEDS HARDENING";
      els.scoreReadiness.className = "badge badge-amber";
    } else {
      els.scoreReadiness.textContent = "AT RISK";
      els.scoreReadiness.className = "badge badge-crimson";
    }
  }
  for (const key of scoreIds) {
    document.getElementById(`score-${key}`).addEventListener("input", updateScorecard);
  }
  updateScorecard();

  refreshAll().catch((err) => setFeedback(err.message, "error"));
})();
