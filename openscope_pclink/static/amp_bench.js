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

  const GUIDE_COPY = {
    hu: {
      se: [
        "<b>1. Műterhelés (4 Ω / 8 Ω):</b> SOHA ne hangszóróval mérj nagy teljesítményt (és ne terheletlenül)! Köss megfelelő teljesítményű műterhelést az erősítő <code>SPK+</code> és <code>SPK−</code> kimenetére, és válaszd ki ugyanezt az Ohm értéket a felső sávban.",
        "<b>2. Jelgenerátor (GEN → Erősítő bemenet):</b> A 2C53T <code>GEN</code> kimenete 0..3,3 V között dolgozik (+1,65 V DC offsettel). Ha az erősítő bemenetén nincs saját bemeneti csatoló kondenzátor, tegyél sorba egy <b>1–10 µF</b> fólia/elektrolit kondenzátort a <code>GEN</code> és az <code>IN+</code> közé!",
        "<b>3. Oszcilloszkóp (CH1):</b> A szondán kapcsold <b>10×</b>-re a fizikai kapcsolót (és a PC-n a CH1 mellett is állítsd <b>10× (HW)</b>-re!). Mérőcsúcs → <code>SPK+</code>, GND csipesz → <code>SPK− / GND</code>.",
        "<b>4. USB földhurok védelem:</b> A 2C53T szkóp GND össze van kötve az USB GND-vel! Hálózati tápos vagy földelt erősítőnél <b>akkuról futó laptopról</b> vagy <b>USB-izolátorral</b> mérj.",
        "<b>5. Hatásfok (η %) a leválasztott DMM-mel (opcionális):</b> A 2C53T multimétere galvanikusan le van választva, ezért bátran mérheted vele a tápágba kötött sönt feszültségét (pl. <code>50A / 75mV</code> → <i>Shunt mV</i> mód) vagy közvetlen tápáramot.",
      ],
      btl: [
        "<b>1. Mérés módja:</b> A felső sávban állítsd a <i>Mérés</i> választót <b>Hidalt / BTL (CH1 − CH2)</b> módra, és válaszd ki a műterhelésed (<code>4 Ω</code> / <code>2 Ω</code>).",
        "<b>2. Két szonda (CH1 és CH2 — mindkettő 10×!):</b> <code>CH1</code> mérőcsúcs → <code>SPK+</code>, <code>CH2</code> mérőcsúcs → <code>SPK−</code>. A két szonda fekete <b>GND csipeszét CSAK az erősítő táp (−) / karosszéria GND-jére</b> kösd! Soha ne a hangszóró (−)-ra!",
        "<b>3. GEN bemenet:</b> <code>GEN</code> → (ajánlott <b>1–10 µF</b> AC csatoló kondenzátor) → erősítő RCA bemenet (+), <code>GEN GND</code> → RCA külső árnyékolás (táp GND).",
        "<b>4. Hogyan mér?</b> A PC-Link valós időben kivonja a két csatornát (<code>CH1 − CH2</code>), ebből számolja a valódi hidalt <b>RMS Wattot</b>, <b>THD%</b>-ot, <b>klippelést (1% / 10%)</b> és a <b>Bode-görbét</b>.",
        "<b>5. Autós hatásfok (η %):</b> Állítsd be a <code>V_DC</code> mezőt (pl. <code>14.4 V</code>), a leválasztott <b>DMM</b>-et pedig kösd a tápág söntjére (<code>Shunt mV</code>) vagy lakatfogó/tápáram értékét add meg kézzel (<code>Manual I</code>).",
      ],
      tips: [
        "<b>Gyors önellenőrzés (Loopback):</b> Erősítő nélkül kösd közvetlenül a <code>CH1</code> szondát a <code>GEN</code> kimenetre (csúcs → GEN, csipesz → GND), válassz <i>Sima (CH1 − GND)</i> módot és indítsd a <b>▶ Bode Sweep</b>-et → <code>20 Hz – 20 kHz</code> között <code>±0,2 dB</code> egyenes vonalat kell kapnod.",
        "<b>Automatikus V/div:</b> A <i>Bode Sweep</i>, <i>Teljesítmény Sweep</i> és <i>1 kHz Slew</i> induláskor automatikusan beállítja a legjobb, telítésmentes <code>V/div</code> tartományt (nem kell kézzel vadásznod).",
        "<b>Mit csinálnak a gombok?</b><br>• <b>▶ Bode Sweep:</b> 20 Hz–20 kHz frekvencia-átvitel (-3 dB pontok és ±dB egyenesség).<br>• <b>▶ Teljesítmény Sweep:</b> Finoman felfuttatja a GEN szintet, keresi a tiszta <b>&lt;1% THD</b> és <b>&lt;10%</b> max. RMS teljesítményt, 15% felett biztonságból megáll.<br>• <b>DC Mérés:</b> GEN kikapcsolva méri az erősítő kimeneti DC nyugalmi feszültségét (&lt;20 mV OK, &gt;50 mV veszélyes a hangszóróra).<br>• <b>1 kHz Slew:</b> 1 kHz négyszögjellel méri a felfutási sebességet (V/µs) és túllövést (%).",
        "<b>Szonda 1× vs 10× ellenőrzés:</b> Mindig egyezzen a szonda nyelén lévő fizikai kapcsoló (<code>1× / 10×</code>) a PC-s felület <code>CH1/CH2</code> <code>1×/10× (HW)</code> választójával, különben 10×-es (Wattban 100×-os!) eltérés lesz a kijelzett értékben.",
      ],
    },
    en: {
      se: [
        "<b>1. Dummy Load (4 Ω / 8 Ω):</b> Connect a properly rated resistive dummy load across <code>SPK+</code> and <code>SPK−</code> (do not test high power into open output or a bare speaker), and select the matching Ohm value in the toolbar.",
        "<b>2. Signal Generator (GEN → Amp Input):</b> The 2C53T <code>GEN</code> output swings 0..3.3 V (+1.65 V DC offset). If your amplifier does not have an input blocking capacitor, insert a <b>1–10 µF</b> AC coupling cap in series between <code>GEN</code> and <code>IN+</code>.",
        "<b>3. Oscilloscope (CH1):</b> Set the physical probe switch to <b>10×</b> AND match <b>10× (HW)</b> in PC-Link CH1 settings. Probe tip → <code>SPK+</code>, GND clip → <code>SPK− / GND</code>.",
        "<b>4. USB Ground Loop Safety:</b> Scope GND is shared with USB GND! When measuring mains-powered / earth-referenced amps, run your laptop on <b>battery</b> or use a <b>USB isolator</b>.",
        "<b>5. Efficiency (η %) via Isolated DMM (optional):</b> The built-in SD7502 DMM is galvanically isolated, so you can safely measure a power-rail current shunt (e.g. <code>50A / 75mV</code> in <i>Shunt mV</i> mode) or supply voltage.",
      ],
      btl: [
        "<b>1. Select Mode:</b> Choose <b>Bridged / BTL (CH1 − CH2)</b> in the toolbar and pick your dummy load resistance (<code>4 Ω</code> / <code>2 Ω</code>).",
        "<b>2. Two Probes (CH1 &amp; CH2 — both 10×!):</b> <code>CH1</code> tip → <code>SPK+</code>, <code>CH2</code> tip → <code>SPK−</code>. Connect BOTH black <b>GND clips ONLY to Power Supply (−) / Chassis GND</b> — NEVER to SPK−!",
        "<b>3. GEN Input:</b> <code>GEN</code> → (recommended <b>1–10 µF</b> AC coupling cap) → Amp RCA input (+), <code>GEN GND</code> → RCA shield / supply GND.",
        "<b>4. Differential Measurement:</b> PC-Link computes <code>CH1 − CH2</code> in real time to measure true bridged <b>RMS Watts</b>, <b>THD%</b>, <b>1% / 10% clipping</b>, and <b>Bode response</b>.",
        "<b>5. Efficiency (η %):</b> Enter supply <code>V_DC</code> (e.g. <code>14.4 V</code>) and connect the isolated <b>DMM</b> across a supply shunt (<code>Shunt mV</code>) or enter supply current manually (<code>Manual I</code>).",
      ],
      tips: [
        "<b>Quick Self-Test (Loopback):</b> Connect <code>CH1</code> directly to <code>GEN</code> without any amplifier (tip → GEN, clip → GND), select <i>Normal (CH1 − GND)</i>, and click <b>▶ Bode Sweep</b> → you should see a flat <code>±0.2 dB</code> line from 20 Hz to 20 kHz.",
        "<b>Automatic V/div Ranging:</b> <i>Bode Sweep</i>, <i>Power Sweep</i>, and <i>1 kHz Slew</i> automatically adjust <code>V/div</code> to avoid ADC rail saturation and maximize 8-bit resolution.",
        "<b>What each test measures:</b><br>• <b>▶ Bode Sweep:</b> 20 Hz–20 kHz frequency response (-3 dB points & ±dB flatness).<br>• <b>▶ Power Sweep:</b> Ramps GEN level up to find max clean <b>&lt;1% THD</b> and <b>&lt;10%</b> RMS power, auto-stopping above 15% THD.<br>• <b>DC Offset:</b> Measures idle output DC voltage with GEN OFF (&lt;20 mV OK, &gt;50 mV speaker risk).<br>• <b>1 kHz Slew:</b> Drives a 1 kHz square wave to measure rise time, slew rate (V/µs) and overshoot (%).",
        "<b>Probe 1× vs 10× Match:</b> Make sure the physical probe switch (<code>1× / 10×</code>) matches the CH1/CH2 <code>1×/10× (HW)</code> setting in PC-Link — otherwise voltage is off by 10× (and power by 100×!).",
      ],
    },
  };

  function renderGuideLists() {
    const lang = (window.I18N && I18N.getLang() === "en") ? "en" : "hu";
    const copy = GUIDE_COPY[lang];
    for (const tab of ["se", "btl", "tips"]) {
      const ul = $(`guide-list-${tab}`);
      if (ul) ul.innerHTML = copy[tab].map((html) => `<li>${html}</li>`).join("");
    }
  }

  function selectGuideTab(tab) {
    document.querySelectorAll("[data-guide-tab]").forEach((b) => {
      b.classList.toggle("active-guide-tab", b.dataset.guideTab === tab);
    });
    document.querySelectorAll(".guide-pane").forEach((p) => {
      p.classList.toggle("active", p.id === `guide-pane-${tab}`);
    });
  }

  function openGuide() {
    renderGuideLists();
    const topo = $("amp-topo") ? $("amp-topo").value : "se";
    selectGuideTab(topo === "btl" ? "btl" : "se");
    const m = $("amp-guide-modal");
    if (m) m.classList.remove("hidden");
  }

  function closeGuide() {
    const m = $("amp-guide-modal");
    if (m) m.classList.add("hidden");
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

    const guideBtn = $("btn-amp-guide");
    if (guideBtn) guideBtn.addEventListener("click", openGuide);
    const guideClose = $("btn-amp-guide-close");
    if (guideClose) guideClose.addEventListener("click", closeGuide);
    const guideModal = $("amp-guide-modal");
    if (guideModal) {
      guideModal.addEventListener("click", (e) => {
        if (e.target === guideModal) closeGuide();
      });
    }
    document.querySelectorAll("[data-guide-tab]").forEach((b) => {
      b.addEventListener("click", () => selectGuideTab(b.dataset.guideTab));
    });
    const langBtn = $("btn-lang");
    if (langBtn) langBtn.addEventListener("click", () => setTimeout(renderGuideLists, 20));
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeGuide();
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
