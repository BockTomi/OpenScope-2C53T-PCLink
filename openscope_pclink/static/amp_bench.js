/* Phase 3 — Amplifier Benchmark Suite UI Controller & Log-Bode Canvas Plot */
window.AmpBench = (() => {
  const $ = (id) => document.getElementById(id);
  const bodeCanvas = $("amp-bode-canvas");
  let pollTimer = null;
  let lastBode = null;

  async function api(path, body = null) {
    const opts = body !== null
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
      : { method: "GET" };
    const r = await fetch(path, opts);
    if (!r.ok) {
      console.warn("Amp API error:", path, await r.text());
      return null;
    }
    return r.json();
  }

  function updateSafetyBanner(topo) {
    const el = $("amp-safety-banner");
    if (!el) return;
    const isBtl = topo === "btl";
    const key = isBtl ? "amp_btl_warn" : "amp_se_info";
    el.classList.toggle("se-ok", !isBtl);
    el.setAttribute("data-i18n", key);
    el.textContent = I18N.t(key);
  }

  function drawBode(bode) {
    lastBode = bode;
    if (!bodeCanvas || !bodeCanvas.parentElement) return;
    const rect = bodeCanvas.parentElement.getBoundingClientRect();
    if (rect.width < 20 || rect.height < 20) return;
    const dpr = window.devicePixelRatio || 1;
    bodeCanvas.width = Math.floor(rect.width * dpr);
    bodeCanvas.height = Math.floor(rect.height * dpr);
    const ctx = bodeCanvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const w = rect.width, h = rect.height;
    ctx.fillStyle = "#070a10";
    ctx.fillRect(0, 0, w, h);

    const pad = { l: 38, r: 12, t: 10, b: 20 };
    const pw = Math.max(40, w - pad.l - pad.r);
    const ph = Math.max(30, h - pad.t - pad.b);
    const fMin = Math.log10(15), fMax = Math.log10(25000);
    const dbMin = -24, dbMax = 6;

    const sx = (f) => pad.l + ((Math.log10(Math.max(10, f)) - fMin) / (fMax - fMin)) * pw;
    const sy = (db) => pad.t + ((dbMax - Math.max(dbMin, Math.min(dbMax, db))) / (dbMax - dbMin)) * ph;

    // Grid X (log frequencies)
    ctx.strokeStyle = "#182234";
    ctx.fillStyle = "#64748b";
    ctx.font = "9px JetBrains Mono, monospace";
    ctx.textAlign = "center";
    for (const [f, lbl] of [[20, "20"], [50, "50"], [100, "100"], [500, "500"], [1000, "1k"], [5000, "5k"], [10000, "10k"], [20000, "20k"]]) {
      const x = sx(f);
      ctx.beginPath(); ctx.moveTo(x, pad.t); ctx.lineTo(x, pad.t + ph); ctx.stroke();
      ctx.fillText(lbl, x, h - 5);
    }

    // Grid Y (dB)
    ctx.textAlign = "right";
    for (const db of [-24, -18, -12, -6, 0, 6]) {
      const y = sy(db);
      ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(pad.l + pw, y); ctx.stroke();
      ctx.fillText(`${db}`, pad.l - 4, y + 3);
    }

    // 0 dB & -3 dB reference lines
    ctx.save();
    ctx.setLineDash([4, 3]);
    ctx.strokeStyle = "rgba(148,163,184,0.5)";
    ctx.beginPath(); ctx.moveTo(pad.l, sy(0)); ctx.lineTo(pad.l + pw, sy(0)); ctx.stroke();
    ctx.strokeStyle = "rgba(239,68,68,0.75)";
    ctx.beginPath(); ctx.moveTo(pad.l, sy(-3)); ctx.lineTo(pad.l + pw, sy(-3)); ctx.stroke();
    ctx.restore();

    if (!bode || !bode.points || bode.points.length < 2) {
      ctx.fillStyle = "#475569";
      ctx.textAlign = "center";
      ctx.fillText("20 Hz – 20 kHz Bode Plot", pad.l + pw / 2, pad.t + ph / 2);
      return;
    }

    const pts = bode.points.filter((p) => p.db_rel !== null && p.db_rel !== undefined);
    if (pts.length < 2) {
      ctx.fillStyle = "#f59e0b";
      ctx.textAlign = "center";
      const msg = (window.I18N && I18N.getLang() === "hu")
        ? "⚠ Nincs mérhető jel / ADC telítődött — ellenőrizd a kábelt és a csatornát!"
        : "⚠ No measurable signal / ADC railed — check wiring & channel!";
      ctx.fillText(msg, pad.l + pw / 2, pad.t + ph / 2);
      return;
    }

    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2.0;
    ctx.beginPath();
    pts.forEach((p, idx) => {
      const x = sx(p.freq_hz), y = sy(p.db_rel);
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();

    ctx.fillStyle = "#facc15";
    for (const p of pts) {
      ctx.beginPath();
      ctx.arc(sx(p.freq_hz), sy(p.db_rel), 2.5, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  function renderStatus(data) {
    if (!data) return;
    const live = data.live || {};
    const res = data.results || {};
    const tsk = data.task || {};

    // Live RMS Power & Clipping
    if (live.valid) {
      $("amp-live-w").textContent = `${live.p_rms_w.toFixed(1)} W`;
      $("amp-live-vi").textContent = `${live.vrms.toFixed(2)} Vrms · ${live.irms.toFixed(2)} A`;
      const thdTxt = live.thd_pct !== null && live.thd_pct !== undefined
        ? (live.thd_below_8bit_floor ? `< 0.5% (${live.thd_pct.toFixed(2)}%)` : `${live.thd_pct.toFixed(2)}%`)
        : "--";
      $("amp-live-thd").textContent = `THD: ${thdTxt}`;
      $("amp-live-eff").textContent = live.efficiency_pct !== null && live.efficiency_pct !== undefined
        ? `η: ${live.efficiency_pct.toFixed(1)}% (Pin: ${live.p_in_w.toFixed(1)}W, Loss: ${live.p_loss_w.toFixed(1)}W)`
        : "η: -- % (set DMM/I)";

      const badge = $("amp-clip-badge");
      badge.className = "pill";
      if (live.clip_status === "clean") { badge.textContent = "CLEAN <1%"; badge.classList.add("clip-clean"); }
      else if (live.clip_status === "clip_1pct") { badge.textContent = "CLIP 1–10%"; badge.classList.add("clip-warn"); }
      else if (live.clip_status === "hard_clip") { badge.textContent = "HARD CLIP >10%"; badge.classList.add("clip-bad"); }
      else if (live.clip_status === "adc_rail") { badge.textContent = "ADC RAIL! ↑V/div"; badge.classList.add("clip-bad"); }
      else { badge.textContent = "NO SIGNAL"; }
    }

    // Power sweep peaks
    const p1 = res.peak_power_1pct;
    const p10 = res.peak_power_10pct;
    $("amp-pwr-summary").textContent = `Max <1%: ${p1 ? p1.p_rms_w + " W" : "--"} | Max <10%: ${p10 ? p10.p_rms_w + " W" : "--"}`;

    // Bode summary & plot
    if (res.bode) {
      const b = res.bode;
      $("amp-bode-summary").textContent = `-3dB: ${b.f_low_3db ?? "--"} Hz .. ${b.f_high_3db ?? "--"} Hz (±${b.flatness_db ?? "--"} dB)`;
      drawBode(b);
    }

    // DC Offset
    if (res.dc_offset) {
      const dc = res.dc_offset;
      const el = $("amp-dc-val");
      el.textContent = `${dc.dc_offset_mv >= 0 ? "+" : ""}${dc.dc_offset_mv.toFixed(1)} mV (${dc.status.toUpperCase()})`;
      el.style.color = dc.status === "ok" ? "#22c55e" : (dc.status === "warn" ? "#f59e0b" : "#ef4444");
    }

    // Slew rate
    if (res.slew_rate && res.slew_rate.valid) {
      const sr = res.slew_rate;
      $("amp-slew-val").textContent = `${sr.slew_rate_v_us.toFixed(2)} V/µs`;
      $("amp-slew-sub").textContent = `Rise: ${sr.rise_time_us.toFixed(2)} µs · Overshoot: ${sr.overshoot_pct.toFixed(1)}%`;
    }

    // Task progress & cancel button
    $("btn-amp-cancel").classList.toggle("hidden", !tsk.running);
    if (tsk.running) {
      $("amp-task-msg").textContent = `[${Math.round((tsk.progress || 0) * 100)}%] ${tsk.message || ""}`;
    } else if (tsk.error) {
      $("amp-task-msg").textContent = `ERR: ${tsk.error}`;
    } else if (tsk.message) {
      $("amp-task-msg").textContent = tsk.message;
    }
  }

  async function pollOnce() {
    const pane = $("pane-amp");
    if (!pane || !pane.classList.contains("active")) return;
    const data = await api("/api/amp/status");
    renderStatus(data);
  }

  function pushConfig() {
    const topo = $("amp-topo").value;
    updateSafetyBanner(topo);
    api("/api/amp/config", {
      patch: {
        amp_name: $("amp-name").value || "Amplifier",
        load_ohm: Number($("amp-load").value),
        topology: topo,
        v_supply_manual: Number($("amp-vbat").value),
        dmm_mode: $("amp-dmm-mode").value,
        i_supply_manual: Number($("amp-imanual").value),
      },
    });
  }

  function bind() {
    ["amp-name", "amp-load", "amp-topo", "amp-vbat", "amp-dmm-mode", "amp-imanual"].forEach((id) => {
      const el = $(id);
      if (el) el.addEventListener("change", pushConfig);
    });

    $("btn-amp-bode").addEventListener("click", () => {
      pushConfig();
      api("/api/amp/bode", {
        f_start: Number($("amp-bode-f1").value),
        f_stop: Number($("amp-bode-f2").value),
        points: Number($("amp-bode-pts").value),
        gen_vpp: Number($("amp-bode-vpp").value),
      });
    });

    $("btn-amp-power-sweep").addEventListener("click", () => {
      pushConfig();
      api("/api/amp/power-sweep", {
        freq_hz: Number($("amp-pwr-freq").value),
        vpp_start: 0.2,
        vpp_stop: Number($("amp-pwr-vpp").value),
        steps: 12,
      });
    });

    $("btn-amp-dc").addEventListener("click", async () => {
      pushConfig();
      await api("/api/amp/dc-offset", {});
      pollOnce();
    });

    $("btn-amp-slew").addEventListener("click", async () => {
      pushConfig();
      await api("/api/amp/slew", { freq_hz: 1000.0, gen_vpp: 1.0 });
      pollOnce();
    });

    $("btn-amp-cancel").addEventListener("click", async () => {
      await api("/api/amp/cancel", {});
      pollOnce();
    });

    const tallBtn = $("btn-drawer-tall");
    if (tallBtn) {
      tallBtn.addEventListener("click", () => {
        const dr = $("analysis-drawer");
        dr.classList.remove("collapsed");
        dr.classList.toggle("tall");
        setTimeout(() => { ScopeCanvas.resize(); drawBode(lastBode); }, 40);
      });
    }

    if (typeof ResizeObserver !== "undefined" && bodeCanvas && bodeCanvas.parentElement) {
      new ResizeObserver(() => drawBode(lastBode)).observe(bodeCanvas.parentElement);
    }

    // Automatically expand drawer to tall when opening Amp Bench tab for comfortable viewing
    document.querySelectorAll(".tab-btn").forEach((b) => {
      b.addEventListener("click", () => {
        const dr = $("analysis-drawer");
        if (b.dataset.tab === "amp") {
          dr.classList.add("tall");
          updateSafetyBanner($("amp-topo").value);
          setTimeout(() => { drawBode(lastBode); pollOnce(); }, 60);
        } else if (b.dataset.tab !== "pcal") {
          dr.classList.remove("tall");
        }
      });
    });

    updateSafetyBanner($("amp-topo").value);
    pollTimer = setInterval(pollOnce, 350);
  }

  bind();
  return { drawBode, pollOnce };
})();
