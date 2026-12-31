/* Probe Calibration / Compensation Assistant UI Controller & Live Corner Overlay */
window.ProbeCal = (() => {
  const $ = (id) => document.getElementById(id);
  const cornerCanvas = $("probe-corner-canvas");
  let lastData = null;

  async function api(path, body = null) {
    const opts = body !== null
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
      : { method: "GET" };
    const r = await fetch(path, opts);
    if (!r.ok) {
      console.warn("ProbeCal API error:", path, await r.text());
      return null;
    }
    return r.json();
  }

  function drawCorner(analysis, channel) {
    if (!cornerCanvas || !cornerCanvas.parentElement) return;
    const rect = cornerCanvas.parentElement.getBoundingClientRect();
    if (rect.width < 20 || rect.height < 20) return;
    const dpr = window.devicePixelRatio || 1;
    cornerCanvas.width = Math.floor(rect.width * dpr);
    cornerCanvas.height = Math.floor(rect.height * dpr);
    const ctx = cornerCanvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const w = rect.width, h = rect.height;
    ctx.fillStyle = "#070a10";
    ctx.fillRect(0, 0, w, h);

    const pad = { l: 30, r: 10, t: 14, b: 14 };
    const pw = Math.max(40, w - pad.l - pad.r);
    const ph = Math.max(30, h - pad.t - pad.b);
    // Y axis: -0.25 .. +1.40 normalized units (0.0 = low, 1.0 = steady high)
    const yMin = -0.25, yMax = 1.40;
    const sy = (v) => pad.t + ((yMax - Math.max(yMin, Math.min(yMax, v))) / (yMax - yMin)) * ph;

    // Horizontal grid lines (0%, 100%, ±5% band)
    ctx.fillStyle = "rgba(34, 197, 94, 0.08)";
    ctx.fillRect(pad.l, sy(1.04), pw, sy(0.96) - sy(1.04));

    ctx.strokeStyle = "#1e293b";
    ctx.lineWidth = 1;
    ctx.font = "9px JetBrains Mono, monospace";
    ctx.fillStyle = "#64748b";
    ctx.textAlign = "right";
    for (const [val, lbl] of [[0.0, "0%"], [0.5, "50%"], [1.0, "100%"], [1.2, "+20%"]]) {
      const y = sy(val);
      ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(pad.l + pw, y); ctx.stroke();
      ctx.fillText(lbl, pad.l - 4, y + 3);
    }

    const edgeFrac = (analysis && analysis.edge_frac) ? analysis.edge_frac : 0.22;
    const edgeX = pad.l + edgeFrac * pw;

    // Ideal reference square corner (dashed green)
    ctx.save();
    ctx.setLineDash([4, 3]);
    ctx.strokeStyle = "rgba(34, 197, 94, 0.75)";
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.moveTo(pad.l, sy(0.0));
    ctx.lineTo(edgeX, sy(0.0));
    ctx.lineTo(edgeX, sy(1.0));
    ctx.lineTo(pad.l + pw, sy(1.0));
    ctx.stroke();
    ctx.restore();

    const pts = analysis && analysis.corner_preview;
    if (!pts || pts.length < 4) {
      ctx.fillStyle = "#475569";
      ctx.textAlign = "center";
      ctx.fillText(I18N.t("pcal_wait_sig"), pad.l + pw / 2, pad.t + ph / 2);
      return;
    }

    // Live averaged rising-edge corner trace
    ctx.strokeStyle = channel === 2 ? "#38bdf8" : "#facc15";
    ctx.lineWidth = 2.2;
    ctx.beginPath();
    for (let i = 0; i < pts.length; i++) {
      const x = pad.l + (i / (pts.length - 1)) * pw;
      const y = sy(pts[i]);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
  }

  function render(data) {
    if (!data) return;
    lastData = data;
    const an = data.analysis || {};
    const status = an.status || "no_signal";

    // Active / Stop button state
    $("btn-pcal-start").classList.toggle("active", !!data.active);
    $("btn-pcal-stop").classList.toggle("hidden", !data.active);

    // Highlight matching SVG guide card
    ["under", "optimal", "over"].forEach((s) => {
      const card = $(`pcal-shape-${s}`);
      if (card) card.classList.toggle("active", status === s);
    });

    // Status badge & actionable tuning advice
    const badge = $("pcal-status-badge");
    const advice = $("pcal-advice");
    const statusMap = {
      optimal: { cls: "pill clip-clean", key: "pcal_st_optimal", adv: "pcal_adv_optimal" },
      under: { cls: "pill clip-warn", key: "pcal_st_under", adv: "pcal_adv_under" },
      over: { cls: "pill clip-bad", key: "pcal_st_over", adv: "pcal_adv_over" },
      mismatch_10x_on_1x: { cls: "pill clip-bad", key: "pcal_st_m10", adv: "pcal_adv_m10" },
      mismatch_1x_on_10x: { cls: "pill clip-bad", key: "pcal_st_m1", adv: "pcal_adv_m1" },
      bad_freq: { cls: "pill clip-warn", key: "pcal_st_freq", adv: "pcal_adv_freq" },
      no_signal: { cls: "pill", key: "pcal_st_nosig", adv: "pcal_adv_nosig" },
    };
    const meta = statusMap[status] || statusMap.no_signal;
    badge.className = meta.cls;
    badge.textContent = I18N.t(meta.key);
    advice.textContent = I18N.t(meta.adv);

    // Telemetry numbers
    $("pcal-overshoot").textContent = an.valid ? `${Number(an.overshoot_pct || 0).toFixed(1)} %` : "--";
    $("pcal-undershoot").textContent = an.valid ? `${Number(an.undershoot_pct || 0).toFixed(1)} %` : "--";
    $("pcal-vpp").textContent = an.vpp !== undefined ? `${Number(an.vpp).toFixed(2)} Vpp` : "--";
    $("pcal-freq").textContent = an.freq_hz ? `${Number(an.freq_hz).toFixed(1)} Hz` : "--";
    $("pcal-duty").textContent = an.duty_pct ? `${Number(an.duty_pct).toFixed(1)} %` : "--";
    $("pcal-rise").textContent = an.rise_time_us !== null && an.rise_time_us !== undefined
      ? `${Number(an.rise_time_us).toFixed(2)} µs` : "--";

    if (data.zero && data.zero.valid) {
      const z = data.zero;
      $("pcal-zero-val").textContent = `${z.offset_mv >= 0 ? "+" : ""}${z.offset_mv.toFixed(1)} mV (RMS ${z.noise_rms_mv.toFixed(1)} mV)`;
    }

    drawCorner(an, data.channel || 1);
  }

  async function pollOnce() {
    const pane = $("pane-pcal");
    if (!pane || !pane.classList.contains("active")) return;
    const data = await api("/api/probe-cal/status");
    render(data);
  }

  function openTab() {
    const dr = $("analysis-drawer");
    dr.classList.remove("collapsed");
    dr.classList.add("tall");
    document.querySelectorAll(".tab-btn").forEach((x) => x.classList.toggle("active", x.dataset.tab === "pcal"));
    document.querySelectorAll(".tab-pane").forEach((p) => p.classList.toggle("active", p.id === "pane-pcal"));
    setTimeout(() => {
      if (window.ScopeCanvas) ScopeCanvas.resize();
      pollOnce();
    }, 60);
  }

  function bind() {
    const startBtn = $("btn-pcal-start");
    if (!startBtn) return;

    startBtn.addEventListener("click", async () => {
      const ch = Number($("pcal-ch").value);
      const is10x = $("pcal-probe").value === "10x";
      const data = await api("/api/probe-cal/start", { channel: ch, probe_10x: is10x, freq_hz: 1000.0, vpp: 3.0 });
      render(data);
    });

    $("btn-pcal-stop").addEventListener("click", async () => {
      const data = await api("/api/probe-cal/stop", { restore: true });
      render(data);
    });

    $("btn-pcal-zero").addEventListener("click", async () => {
      const ch = Number($("pcal-ch").value);
      await api("/api/probe-cal/zero", { channel: ch });
      pollOnce();
    });

    // Re-apply setup immediately when changing channel or 1x/10x while calibration is active
    ["pcal-ch", "pcal-probe"].forEach((id) => {
      const el = $(id);
      if (el) {
        el.addEventListener("change", async () => {
          if (lastData && lastData.active) {
            const ch = Number($("pcal-ch").value);
            const is10x = $("pcal-probe").value === "10x";
            const data = await api("/api/probe-cal/start", { channel: ch, probe_10x: is10x, freq_hz: 1000.0, vpp: 3.0 });
            render(data);
          } else {
            pollOnce();
          }
        });
      }
    });

    const quickBtn = $("btn-open-pcal");
    if (quickBtn) quickBtn.addEventListener("click", openTab);

    if (typeof ResizeObserver !== "undefined" && cornerCanvas && cornerCanvas.parentElement) {
      new ResizeObserver(() => {
        if (lastData) drawCorner(lastData.analysis, lastData.channel || 1);
      }).observe(cornerCanvas.parentElement);
    }

    document.querySelectorAll(".tab-btn").forEach((b) => {
      b.addEventListener("click", () => {
        if (b.dataset.tab === "pcal") {
          $("analysis-drawer").classList.add("tall");
          setTimeout(() => {
            if (window.ScopeCanvas) ScopeCanvas.resize();
            pollOnce();
          }, 60);
        }
      });
    });

    setInterval(pollOnce, 300);
  }

  bind();
  return { openTab, pollOnce };
})();
