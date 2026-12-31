/* Main Cockpit Application Controller: WebSocket Sync, Controls, Recorder & Replay */
(() => {
  let ws = null;
  let state = {};
  let latestScope = null;
  let meta = null;
  let demoMode = false;
  let lanEnabled = false;
  let lanUrl = null;
  let recording = false;
  let replaySession = null;
  let replayTimer = null;

  // Anti-snapback locks: while user drags or just committed a param, ignore stale 250ms polls
  // until the device echoes the new value OR the lock expires.
  const paramLocks = new Map(); // key -> { value, until }
  const activeDrags = new Set(); // "trig_level" | "trig_x"

  const $ = (id) => document.getElementById(id);

  function lockParam(key, value, ms = 1400) {
    paramLocks.set(key, { value, until: Date.now() + ms });
  }

  function isLocked(key, incomingVal) {
    if (activeDrags.has(key)) return true;
    const lk = paramLocks.get(key);
    if (!lk) return false;
    if (Date.now() > lk.until) {
      paramLocks.delete(key);
      return false;
    }
    if (Number(incomingVal) === Number(lk.value)) {
      paramLocks.delete(key);
      return false;
    }
    return true;
  }

  function fmtVal(v, unit) {
    if (v === null || v === undefined || !Number.isFinite(v)) return "--";
    const a = Math.abs(v);
    if (a >= 1e6) return `${(v / 1e6).toFixed(2)} M${unit}`;
    if (a >= 1e3) return `${(v / 1e3).toFixed(2)} k${unit}`;
    if (a >= 1) return `${v.toFixed(3)} ${unit}`;
    if (a >= 1e-3) return `${(v * 1e3).toFixed(1)} m${unit}`;
    return `${(v * 1e6).toFixed(1)} µ${unit}`;
  }

  function updateTrigLabel(lvl) {
    const v = ScopeCanvas.trigLevelToVolts(lvl);
    $("lbl-trig-lvl").textContent = ScopeCanvas.fmtUnit(v, "V");
  }

  function syncYOffsetInputs(ch1Div, ch2Div) {
    $("rng-ch1-y").value = String(ch1Div);
    $("lbl-ch1-y").textContent = `${ch1Div > 0 ? "+" : ""}${ch1Div.toFixed(1)}d`;
    $("rng-ch2-y").value = String(ch2Div);
    $("lbl-ch2-y").textContent = `${ch2Div > 0 ? "+" : ""}${ch2Div.toFixed(1)}d`;
  }

  async function api(path, body = null) {
    const opts = body !== null
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
      : { method: "GET" };
    const r = await fetch(path, opts);
    if (!r.ok) {
      const txt = await r.text();
      console.warn("API error", path, txt);
      return null;
    }
    return r.json();
  }

  function wsSend(obj) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(obj));
    }
  }

  function setParam(key, value) {
    lockParam(key, value, 1500);
    state[key] = value;
    wsSend({ cmd: "set_param", key, value });
  }

  function sendDspPatch(patch) {
    wsSend({ cmd: "dsp", patch });
  }

  function updateLanUi(enabled, url, canToggle = true) {
    lanEnabled = !!enabled;
    lanUrl = url || null;
    const btn = $("btn-wifi");
    const badge = $("lan-badge");
    if (btn) {
      btn.classList.toggle("hidden", !canToggle);
      btn.classList.toggle("active-toggle", lanEnabled);
      btn.textContent = lanEnabled ? "📶 WiFi ON" : "📶 WiFi";
    }
    const fwBtn = $("btn-fw-open");
    if (fwBtn) fwBtn.classList.toggle("hidden", !canToggle);
    if (badge) {
      if (lanEnabled && lanUrl) {
        badge.textContent = `📶 ${lanUrl}`;
        badge.dataset.url = lanUrl;
        badge.classList.remove("hidden");
      } else {
        badge.classList.add("hidden");
      }
    }
  }

  function populateSelects(m) {
    const fill = (el, items) => {
      el.innerHTML = items.map((label, i) => `<option value="${i}">${label}</option>`).join("");
    };
    fill($("sel-dmm-func"), m.meter_submodes);
    fill($("sel-ch1-vdiv"), m.vdiv_labels);
    fill($("sel-ch2-vdiv"), m.vdiv_labels);
    fill($("sel-sg-wave"), m.siggen_waves);

    const tbEl = $("sel-timebase");
    const tbLabels = m.timebase_labels || Array.from({ length: 21 }, (_, i) => `TB #${i}`);
    // Codes 4..20 are the distinct 1-2-5 ladder (0..3 are identical 125 MS/s to code 4)
    tbEl.innerHTML = tbLabels
      .map((label, i) => (i < 4 ? "" : `<option value="${i}">${label}</option>`))
      .join("");

    updateLanUi(m.lan_enabled, m.lan_url, m.lan_can_toggle !== false);
  }

  function syncStateUi(incomingSt, status) {
    if (!incomingSt) return;
    const merged = { ...incomingSt };
    // Keep locked values intact while in flight or being dragged
    for (const key of ["trig_level", "trig_x", "dual_dmm", "running", "timebase", "ch1_vdiv", "ch2_vdiv"]) {
      if (merged[key] !== undefined && isLocked(key, merged[key])) {
        merged[key] = state[key];
      }
    }
    state = merged;
    ScopeCanvas.setState(merged);

    if (status) {
      $("fw-badge").textContent = status.fw_version || "--";
      const batt = status.battery_pct ? `${status.battery_pct}%${status.charging ? " ⚡" : ""}` : (status.charging ? "CHG" : "--");
      $("batt-badge").textContent = batt;
    }

    $("btn-run").textContent = merged.running ? "⏸ STOP" : "▶ RUN";
    $("btn-run").classList.toggle("primary", !!merged.running);
    $("chk-dual-dmm").checked = !!merged.dual_dmm;

    const setSelectSafe = (id, val) => {
      const el = $(id);
      if (el && val !== undefined && document.activeElement !== el) {
        el.value = String(val);
      }
    };

    $("chk-ch1").checked = !!merged.ch1_enabled;
    $("chk-ch2").checked = !!merged.ch2_enabled;
    setSelectSafe("sel-ch1-vdiv", merged.ch1_vdiv);
    setSelectSafe("sel-ch2-vdiv", merged.ch2_vdiv);
    setSelectSafe("sel-ch1-cpl", merged.ch1_coupling);
    setSelectSafe("sel-ch2-cpl", merged.ch2_coupling);
    setSelectSafe("sel-ch1-probe", merged.ch1_probe);
    setSelectSafe("sel-ch2-probe", merged.ch2_probe);

    if (merged.timebase !== undefined) {
      const tbClamped = Math.max(4, Math.min(20, Number(merged.timebase)));
      setSelectSafe("sel-timebase", tbClamped);
    }
    setSelectSafe("sel-acq", merged.acq_mode);
    $("sel-acq").disabled = merged.own_fpga === 0;
    updateLcdScaleUi(merged.graticule);

    setSelectSafe("sel-trig-mode", merged.trig_mode);
    setSelectSafe("sel-trig-src", merged.trig_source);
    setSelectSafe("sel-trig-edge", merged.trig_edge);
    if (merged.trig_level !== undefined && !activeDrags.has("trig_level")) {
      const clamped = Math.max(-84, Math.min(64, Number(merged.trig_level)));
      $("rng-trig-lvl").value = String(clamped);
      updateTrigLabel(clamped);
    }
    if (merged.trig_x !== undefined && !activeDrags.has("trig_x")) {
      $("rng-trig-x").value = String(merged.trig_x);
      $("lbl-trig-x").textContent = String(merged.trig_x);
    }
    setSelectSafe("sel-dmm-func", merged.meter_function);
    $("btn-dmm-hold").classList.toggle("active-toggle", !!merged.meter_hold);
    $("btn-dmm-rel").classList.toggle("active-toggle", !!merged.meter_rel);

    setSelectSafe("sel-sg-wave", merged.sg_wave);
    if (merged.sg_freq !== undefined && document.activeElement !== $("inp-sg-freq")) {
      $("inp-sg-freq").value = String(Math.round(merged.sg_freq * 10) / 10);
    }
    if (merged.sg_amp !== undefined && document.activeElement !== $("inp-sg-amp")) {
      $("inp-sg-amp").value = String(Math.round(merged.sg_amp * 100) / 100);
    }
    if (merged.sg_duty !== undefined && document.activeElement !== $("inp-sg-duty")) {
      $("inp-sg-duty").value = String(merged.sg_duty);
    }
    if (merged.sg_output !== undefined) {
      $("chk-sg-out").checked = !!merged.sg_output;
      $("lbl-sg-out").textContent = merged.sg_output ? "ON" : "OFF";
    }
    if (merged.sg_freq_actual !== undefined) {
      $("sg-actual-lbl").textContent = merged.sg_output
        ? `Actual: ${Number(merged.sg_freq_actual).toFixed(2)} Hz`
        : "Output OFF";
    }
  }

  function updateMeasurements(sc) {
    if (!sc) return;
    latestScope = sc;
    const setM = (prefix, m) => {
      $(`${prefix}-vpp`).textContent = m ? fmtVal(m.vpp, "V") : "--";
      $(`${prefix}-vrms`).textContent = m ? fmtVal(m.vrms, "V") : "--";
      $(`${prefix}-vavg`).textContent = m ? fmtVal(m.vavg, "V") : "--";
      const fe = $(`${prefix}-freq`);
      if (fe) fe.textContent = m && m.freq_hz ? fmtVal(m.freq_hz, "Hz") : "--";
      const de = $(`${prefix}-duty`);
      if (de) de.textContent = m && m.duty_pct !== null ? `${m.duty_pct.toFixed(1)}%` : "--";
    };
    setM("m1", sc.meas_ch1);
    setM("m2", sc.meas_ch2);
    const mg = $("meas-math-group");
    if (sc.meas_math && sc.math_op !== "off") {
      mg.classList.remove("hidden");
      $("meas-math-label").textContent = sc.math_op.toUpperCase();
      setM("mm", sc.meas_math);
    } else {
      mg.classList.add("hidden");
    }
    if (!activeDrags.has("trig_level") && state.trig_level !== undefined) {
      updateTrigLabel(Number(state.trig_level));
    }
  }

  function updateLcdScaleUi(grat) {
    const btn = $("btn-lcd-scale");
    if (!btn) return;
    const isFixed = grat === undefined ? true : !!Number(grat);
    btn.textContent = I18N.t(isFixed ? "lcd_scale_fixed" : "lcd_scale_autofit");
    btn.title = I18N.t(isFixed ? "lcd_scale_tip_fixed" : "lcd_scale_tip_autofit");
    btn.classList.toggle("warn-toggle", !isFixed);
  }

  function updateRecorderUi(rec) {
    if (!rec) return;
    recording = !!rec.recording;
    const btn = $("btn-record");
    btn.classList.toggle("active", recording);
    btn.textContent = recording
      ? `${I18N.t("rec_stop")} (${rec.scope_frames}f / ${rec.dmm_samples}d)`
      : I18N.t("rec_start");
  }

  function updateConnBadge(connected, isDemo) {
    demoMode = !!isDemo;
    const dot = $("conn-dot");
    dot.classList.remove("ok", "demo");
    if (isDemo) dot.classList.add("demo");
    else if (connected) dot.classList.add("ok");
    $("demo-badge").classList.toggle("hidden", !isDemo);
    $("btn-demo").classList.toggle("active-toggle", isDemo);
  }

  function handleMessage(msg) {
    if (msg.type === "snapshot") {
      updateConnBadge(msg.connected, msg.demo_mode);
      syncStateUi(msg.state, msg.status);
      updateRecorderUi(msg.recorder);
      if (msg.dsp_cfg) {
        $("sel-math").value = msg.dsp_cfg.math_op || "off";
        $("sel-noise-filter").value = msg.dsp_cfg.noise_filter || "light";
        $("sel-frame-avg").value = String(msg.dsp_cfg.frame_avg || 1);
        $("chk-meas-smooth").checked = msg.dsp_cfg.meas_smooth !== false;
        $("chk-fft").checked = !!msg.dsp_cfg.fft_enabled;
        $("chk-dec").checked = !!msg.dsp_cfg.decoder_enabled;
      }
      if (!replaySession) {
        if (msg.scope) {
          ScopeCanvas.setScope(msg.scope);
          updateMeasurements(msg.scope);
          FftDecoder.renderFft(msg.scope.fft);
          FftDecoder.renderDecoder(msg.scope.decoder);
        }
        if (msg.dmm || msg.dmm_trend) DmmPanel.update(msg.dmm, msg.dmm_trend);
      }
    } else if (msg.type === "state") {
      syncStateUi(msg.state, msg.status);
    } else if (msg.type === "connection") {
      updateConnBadge(msg.connected, demoMode);
    } else if (msg.type === "scope" && !replaySession) {
      ScopeCanvas.setScope(msg.scope);
      updateMeasurements(msg.scope);
      FftDecoder.renderFft(msg.scope.fft);
      FftDecoder.renderDecoder(msg.scope.decoder);
      if (msg.recorder) updateRecorderUi(msg.recorder);
    } else if (msg.type === "dmm" && !replaySession) {
      DmmPanel.update(msg.dmm, msg.dmm_trend);
      if (msg.recorder) updateRecorderUi(msg.recorder);
    } else if (msg.type === "recorder") {
      updateRecorderUi(msg.recorder);
    } else if (msg.type === "lan" && msg.lan) {
      updateLanUi(msg.lan.enabled, msg.lan.lan_url, $("btn-wifi") && !$("btn-wifi").classList.contains("hidden"));
    } else if (msg.type === "dsp_cfg" && msg.dsp_cfg) {
      if (document.activeElement !== $("sel-math")) $("sel-math").value = msg.dsp_cfg.math_op || "off";
      if (document.activeElement !== $("sel-noise-filter")) $("sel-noise-filter").value = msg.dsp_cfg.noise_filter || "light";
      if (document.activeElement !== $("sel-frame-avg")) $("sel-frame-avg").value = String(msg.dsp_cfg.frame_avg || 1);
      $("chk-meas-smooth").checked = msg.dsp_cfg.meas_smooth !== false;
      $("chk-fft").checked = !!msg.dsp_cfg.fft_enabled;
      $("chk-dec").checked = !!msg.dsp_cfg.decoder_enabled;
    }
  }

  function connectWs() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws`);
    ws.onmessage = (ev) => {
      try { handleMessage(JSON.parse(ev.data)); } catch (e) { console.error(e); }
    };
    ws.onclose = () => setTimeout(connectWs, 1200);
  }

  // ── Playback Controller ──
  async function openReplay(sessionId) {
    const detail = await api(`/api/sessions/${sessionId}`);
    if (!detail) return;
    replaySession = detail;
    $("sessions-modal").classList.add("hidden");
    $("playback-bar").classList.remove("hidden");
    const slider = $("pb-slider");
    slider.min = "0";
    slider.max = String(Math.max(0, detail.scope_frame_count - 1));
    slider.value = "0";
    $("pb-npz").href = `/api/sessions/${sessionId}/export/npz`;
    $("pb-dmm-csv").href = `/api/sessions/${sessionId}/export/dmm`;
    if (detail.scope_frame_count > 0) await loadReplayFrame(0);
    if (detail.dmm && detail.dmm.length) DmmPanel.update(detail.dmm[0], detail.dmm);
  }

  async function loadReplayFrame(idx) {
    if (!replaySession) return;
    const data = await api(`/api/sessions/${replaySession.session_id}/frame/${idx}`);
    if (!data) return;
    $("pb-slider").value = String(idx);
    $("pb-info").textContent = `${idx + 1} / ${data.total_frames} (${data.meta.ts.toFixed(2)}s)`;
    $("pb-csv").href = `/api/sessions/${replaySession.session_id}/export/csv/${idx}`;
    ScopeCanvas.setScope(data.scope);
    updateMeasurements(data.scope);
    FftDecoder.renderFft(data.scope.fft);
    FftDecoder.renderDecoder(data.scope.decoder);
    if (data.dmm) DmmPanel.update(data.dmm, null);
  }

  function exitReplay() {
    if (replayTimer) { clearInterval(replayTimer); replayTimer = null; }
    replaySession = null;
    $("playback-bar").classList.add("hidden");
    $("pb-play").textContent = "▶";
  }

  function commitTrigLevel(lvl) {
    const clamped = Math.max(-84, Math.min(64, Math.round(lvl)));
    $("rng-trig-lvl").value = String(clamped);
    updateTrigLabel(clamped);
    ScopeCanvas.clearTrigPreview();
    setParam("trig_level", clamped);
    ScopeCanvas.setState(state);
  }

  // ── Wire UI Events ──
  function bindEvents() {
    $("btn-lang").addEventListener("click", () => {
      I18N.toggle();
      updateRecorderUi({ recording, scope_frames: 0, dmm_samples: 0 });
      updateLcdScaleUi(state.graticule);
    });
    $("btn-png").addEventListener("click", () => ScopeCanvas.exportPng());
    $("btn-demo").addEventListener("click", () => api("/api/demo", { enabled: !demoMode }));
    $("btn-wifi").addEventListener("click", async () => {
      const btn = $("btn-wifi");
      btn.disabled = true;
      try {
        const res = await api("/api/lan/toggle", { enabled: !lanEnabled });
        if (res) {
          updateLanUi(res.enabled, res.lan_url, res.can_toggle !== false);
          if (res.error) alert(`WiFi / LAN error: ${res.error}`);
        }
      } finally {
        btn.disabled = false;
      }
    });
    $("lan-badge").addEventListener("click", async () => {
      const u = $("lan-badge").dataset.url;
      if (!u) return;
      try {
        await navigator.clipboard.writeText(u);
        const orig = $("lan-badge").textContent;
        $("lan-badge").textContent = I18N.getLang() === "hu" ? "✓ Cím másolva!" : "✓ URL copied!";
        setTimeout(() => { $("lan-badge").textContent = orig; }, 1400);
      } catch (_) {
        window.prompt("WiFi / LAN URL:", u);
      }
    });

    $("btn-run").addEventListener("click", () => setParam("running", state.running ? 0 : 1));
    $("btn-single").addEventListener("click", () => { setParam("trig_mode", 2); setParam("running", 1); });
    $("btn-auto").addEventListener("click", () => wsSend({ cmd: "press", button: "AUTO" }));
    $("chk-dual-dmm").addEventListener("change", (e) => setParam("dual_dmm", e.target.checked ? 1 : 0));

    $("chk-cursors").addEventListener("change", (e) => ScopeCanvas.setCursors(e.target.checked));

    // Canvas <-> Sidebar sync for Y-offsets
    ScopeCanvas.onChannelOffset((ch, div) => {
      const offs = ScopeCanvas.getChannelOffsets();
      syncYOffsetInputs(ch === 1 ? div : offs.ch1, ch === 2 ? div : offs.ch2);
    });
    $("rng-ch1-y").addEventListener("input", (e) => {
      const v = Number(e.target.value);
      ScopeCanvas.setChannelOffset(1, v);
      syncYOffsetInputs(v, ScopeCanvas.getChannelOffsets().ch2);
    });
    $("rng-ch2-y").addEventListener("input", (e) => {
      const v = Number(e.target.value);
      ScopeCanvas.setChannelOffset(2, v);
      syncYOffsetInputs(ScopeCanvas.getChannelOffsets().ch1, v);
    });
    $("btn-ch1-y0").addEventListener("click", () => {
      ScopeCanvas.setChannelOffset(1, 0);
      syncYOffsetInputs(0, ScopeCanvas.getChannelOffsets().ch2);
    });
    $("btn-ch2-y0").addEventListener("click", () => {
      ScopeCanvas.setChannelOffset(2, 0);
      syncYOffsetInputs(ScopeCanvas.getChannelOffsets().ch1, 0);
    });
    $("btn-y-center-all").addEventListener("click", () => {
      ScopeCanvas.setChannelOffset(1, 0);
      ScopeCanvas.setChannelOffset(2, 0);
      syncYOffsetInputs(0, 0);
    });
    $("btn-y-split").addEventListener("click", () => {
      ScopeCanvas.setChannelOffset(1, 2.0);
      ScopeCanvas.setChannelOffset(2, -2.0);
      syncYOffsetInputs(2.0, -2.0);
    });
    $("sel-ch1-xzoom").addEventListener("change", (e) => {
      ScopeCanvas.setChannelXZoom(1, Number(e.target.value));
      e.target.blur();
    });
    $("sel-ch2-xzoom").addEventListener("change", (e) => {
      ScopeCanvas.setChannelXZoom(2, Number(e.target.value));
      e.target.blur();
    });

    // Canvas <-> Sidebar smooth Trigger Level sync (zero snapback!)
    ScopeCanvas.onTriggerPreview((lvl) => {
      activeDrags.add("trig_level");
      $("rng-trig-lvl").value = String(lvl);
      updateTrigLabel(lvl);
    });
    ScopeCanvas.onTriggerCommit((lvl) => {
      activeDrags.delete("trig_level");
      commitTrigLevel(lvl);
    });

    const rngTrig = $("rng-trig-lvl");
    rngTrig.addEventListener("pointerdown", () => activeDrags.add("trig_level"));
    rngTrig.addEventListener("input", (e) => {
      activeDrags.add("trig_level");
      const v = Number(e.target.value);
      updateTrigLabel(v);
      ScopeCanvas.setTrigPreview(v);
    });
    rngTrig.addEventListener("change", (e) => {
      activeDrags.delete("trig_level");
      commitTrigLevel(Number(e.target.value));
    });
    window.addEventListener("pointerup", () => {
      if (activeDrags.has("trig_level")) {
        activeDrags.delete("trig_level");
      }
      if (activeDrags.has("trig_x")) {
        activeDrags.delete("trig_x");
      }
    });

    $("btn-trig-dec").addEventListener("click", () => commitTrigLevel(Number($("rng-trig-lvl").value) - 1));
    $("btn-trig-inc").addEventListener("click", () => commitTrigLevel(Number($("rng-trig-lvl").value) + 1));
    $("btn-trig-zero").addEventListener("click", () => commitTrigLevel(0));
    $("btn-trig-mid").addEventListener("click", () => {
      if (!latestScope) { commitTrigLevel(0); return; }
      const m = Number(state.trig_source || 0) === 1 ? latestScope.meas_ch2 : latestScope.meas_ch1;
      if (m && m.vmin !== null && m.vmax !== null) {
        const midV = 0.5 * (m.vmin + m.vmax);
        commitTrigLevel(ScopeCanvas.voltsToTrigLevel(midV));
      } else {
        commitTrigLevel(0);
      }
    });

    // Channels
    $("chk-ch1").addEventListener("change", (e) => setParam("ch1_enabled", e.target.checked ? 1 : 0));
    $("chk-ch2").addEventListener("change", (e) => setParam("ch2_enabled", e.target.checked ? 1 : 0));
    $("sel-ch1-vdiv").addEventListener("change", (e) => setParam("ch1_vdiv", Number(e.target.value)));
    $("sel-ch2-vdiv").addEventListener("change", (e) => setParam("ch2_vdiv", Number(e.target.value)));
    $("sel-ch1-cpl").addEventListener("change", (e) => setParam("ch1_coupling", Number(e.target.value)));
    $("sel-ch2-cpl").addEventListener("change", (e) => setParam("ch2_coupling", Number(e.target.value)));
    $("sel-ch1-probe").addEventListener("change", (e) => setParam("ch1_probe", Number(e.target.value)));
    $("sel-ch2-probe").addEventListener("change", (e) => setParam("ch2_probe", Number(e.target.value)));
    $("sel-math").addEventListener("change", (e) => sendDspPatch({ math_op: e.target.value }));
    $("btn-lcd-scale").addEventListener("click", () => {
      const cur = state.graticule === undefined ? 1 : Number(state.graticule);
      const next = cur ? 0 : 1;
      state.graticule = next;
      updateLcdScaleUi(next);
      setParam("graticule", next);
    });
    $("sel-noise-filter").addEventListener("change", (e) => sendDspPatch({ noise_filter: e.target.value }));
    $("sel-frame-avg").addEventListener("change", (e) => sendDspPatch({ frame_avg: Number(e.target.value) }));
    $("chk-meas-smooth").addEventListener("change", (e) => sendDspPatch({ meas_smooth: e.target.checked }));

    // Timebase & Trigger (dropdown + +/- buttons + mouse wheel zoom on scope canvas)
    const stepTimebase = (delta) => {
      const cur = Math.max(4, Math.min(20, Number(state.timebase ?? $("sel-timebase").value ?? 12)));
      const nxt = Math.max(4, Math.min(20, cur + delta));
      $("sel-timebase").value = String(nxt);
      setParam("timebase", nxt);
    };
    $("sel-timebase").addEventListener("change", (e) => {
      const v = Number(e.target.value);
      e.target.blur();
      setParam("timebase", v);
    });
    $("btn-tb-fast").addEventListener("click", () => stepTimebase(-1));
    $("btn-tb-slow").addEventListener("click", () => stepTimebase(1));
    ScopeCanvas.onWheelTimebase((delta) => stepTimebase(delta));
    $("sel-acq").addEventListener("change", (e) => { e.target.blur(); setParam("acq_mode", Number(e.target.value)); });
    $("sel-trig-mode").addEventListener("change", (e) => { e.target.blur(); setParam("trig_mode", Number(e.target.value)); });
    $("sel-trig-src").addEventListener("change", (e) => { e.target.blur(); setParam("trig_source", Number(e.target.value)); });
    $("sel-trig-edge").addEventListener("change", (e) => { e.target.blur(); setParam("trig_edge", Number(e.target.value)); });

    const rngTx = $("rng-trig-x");
    rngTx.addEventListener("pointerdown", () => activeDrags.add("trig_x"));
    rngTx.addEventListener("input", (e) => {
      activeDrags.add("trig_x");
      $("lbl-trig-x").textContent = e.target.value;
    });
    rngTx.addEventListener("change", (e) => {
      activeDrags.delete("trig_x");
      setParam("trig_x", Number(e.target.value));
    });

    // Multimeter
    $("sel-dmm-func").addEventListener("change", (e) => setParam("meter_function", Number(e.target.value)));
    $("btn-dmm-hold").addEventListener("click", () => setParam("meter_hold", state.meter_hold ? 0 : 1));
    $("btn-dmm-rel").addEventListener("click", () => setParam("meter_rel", state.meter_rel ? 0 : 1));
    $("btn-dmm-reset").addEventListener("click", () => { DmmPanel.resetStats(); wsSend({ cmd: "action", action: 1, arg: 0 }); });

    // Signal Generator
    $("sel-sg-wave").addEventListener("change", (e) => setParam("sg_wave", Number(e.target.value)));
    $("inp-sg-freq").addEventListener("change", (e) => setParam("sg_freq", Number(e.target.value)));
    $("inp-sg-amp").addEventListener("change", (e) => setParam("sg_amp", Number(e.target.value)));
    $("inp-sg-duty").addEventListener("change", (e) => setParam("sg_duty", Number(e.target.value)));
    $("chk-sg-out").addEventListener("change", (e) => setParam("sg_output", e.target.checked ? 1 : 0));

    // Bottom Drawer Tabs & Collapse
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
        document.querySelectorAll(".tab-pane").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        $(`pane-${btn.dataset.tab}`).classList.add("active");
        $("analysis-drawer").classList.remove("collapsed");
        setTimeout(() => ScopeCanvas.resize(), 40);
      });
    });
    $("btn-drawer-toggle").addEventListener("click", () => {
      const dr = $("analysis-drawer");
      dr.classList.toggle("collapsed");
      $("btn-drawer-toggle").textContent = dr.classList.contains("collapsed") ? "▴" : "▾";
      setTimeout(() => ScopeCanvas.resize(), 40);
    });

    // FFT controls
    $("chk-fft").addEventListener("change", (e) => sendDspPatch({ fft_enabled: e.target.checked }));
    $("sel-fft-ch").addEventListener("change", (e) => sendDspPatch({ fft_channel: Number(e.target.value) }));
    $("sel-fft-win").addEventListener("change", (e) => sendDspPatch({ fft_window: e.target.value }));

    // Protocol Decoder controls
    const syncDecToolbar = () => {
      const p = $("sel-dec-proto").value;
      $("wrap-dec-bitrate").classList.toggle("hidden", p !== "can");
      $("wrap-dec-baud").classList.toggle("hidden", p !== "uart" && p !== "lin");
      $("wrap-dec-src").classList.toggle("hidden", p === "i2c" || p === "spi");
      const srcVal = $("sel-dec-src").value;
      sendDspPatch({
        decoder_enabled: $("chk-dec").checked,
        decoder_protocol: p,
        decoder_params: {
          bitrate: Number($("sel-dec-bitrate").value),
          baud: Number($("sel-dec-baud").value),
          can_source: srcVal,
          channel: srcVal === "ch2" ? 2 : 1,
        },
      });
    };
    ["chk-dec", "sel-dec-proto", "sel-dec-bitrate", "sel-dec-baud", "sel-dec-src"].forEach((id) => {
      $(id).addEventListener("change", syncDecToolbar);
    });

    // Recording & Sessions
    $("btn-record").addEventListener("click", async () => {
      if (recording) await api("/api/record/stop", {});
      else await api("/api/record/start", { label: "" });
    });
    $("btn-sessions").addEventListener("click", async () => {
      const data = await api("/api/sessions");
      const list = $("sessions-list");
      if (!data || !data.sessions.length) {
        list.innerHTML = `<p class="muted">${I18N.t("no_sessions")}</p>`;
      } else {
        list.innerHTML = data.sessions.map((s) => `
          <div class="session-item">
            <div>
              <b class="mono">${s.session_id}</b>
              <div class="muted">${s.duration_s}s · ${s.scope_frame_count} frames · ${s.dmm_sample_count} DMM</div>
            </div>
            <button class="btn small primary" data-sid="${s.session_id}">${I18N.t("open_replay")}</button>
          </div>`).join("");
        list.querySelectorAll("[data-sid]").forEach((b) => {
          b.addEventListener("click", () => openReplay(b.dataset.sid));
        });
      }
      $("sessions-modal").classList.remove("hidden");
    });
    $("btn-sessions-close").addEventListener("click", () => $("sessions-modal").classList.add("hidden"));

    $("pb-slider").addEventListener("input", (e) => loadReplayFrame(Number(e.target.value)));
    $("pb-exit").addEventListener("click", exitReplay);
    $("pb-play").addEventListener("click", () => {
      if (replayTimer) {
        clearInterval(replayTimer);
        replayTimer = null;
        $("pb-play").textContent = "▶";
      } else if (replaySession && replaySession.scope_frame_count > 1) {
        $("pb-play").textContent = "⏸";
        replayTimer = setInterval(() => {
          const cur = Number($("pb-slider").value);
          const next = (cur + 1) % replaySession.scope_frame_count;
          loadReplayFrame(next);
        }, 120);
      }
    });
  }

  async function init() {
    I18N.apply();
    meta = await api("/api/meta");
    if (meta) populateSelects(meta);
    bindEvents();
    connectWs();
  }

  init();
})();
