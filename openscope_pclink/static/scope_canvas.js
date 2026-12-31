/* 60 FPS Benchtop Oscilloscope Canvas Renderer with Draggable CH1/CH2 Y-Offsets, Cursors & Exact Trigger */
window.ScopeCanvas = (() => {
  const canvas = document.getElementById("scope-canvas");
  const ctx = canvas.getContext("2d");
  const cursorOut = document.getElementById("cursor-readout");
  const hud = document.getElementById("scope-hud");

  let latestScope = null;
  let deviceState = {};
  let cursorsOn = false;
  // Normalized fractions [0..1] for T1, T2 (horizontal) and V1, V2 (vertical)
  let t1 = 0.25, t2 = 0.75, v1 = 0.25, v2 = 0.75;
  // Vertical channel offsets in divisions (-4.0 .. +4.0; 0 = center line)
  let ch1OffsetDiv = 0.0;
  let ch2OffsetDiv = 0.0;
  // Independent per-channel horizontal X-zoom (1, 2, 4, 8, 16) centered on the trigger midpoint
  let ch1XZoom = 1;
  let ch2XZoom = 1;
  // Local override during active trigger drag so incoming 250ms polls never fight the pointer
  let localTrigLevel = null;

  let dragging = null; // "t1"|"t2"|"v1"|"v2"|"trig"|"ch1y"|"ch2y"
  let onTrigLevelPreview = null;
  let onTrigLevelCommit = null;
  let onChannelOffsetChange = null;
  let onWheelZoom = null;

  const PAD = { l: 58, r: 30, t: 18, b: 28 };
  const TRIG_LEVEL_MIN = -84;
  const TRIG_LEVEL_MAX = 64;
  const SCOPE_LEVEL_SPAN = 168.0; // firmware/src/ui/scope_geom.h

  function resize() {
    const rect = canvas.parentElement.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.max(300, Math.floor(rect.width * dpr));
    canvas.height = Math.max(200, Math.floor(rect.height * dpr));
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    render();
  }

  function plotBox() {
    const rect = canvas.parentElement.getBoundingClientRect();
    return {
      w: rect.width,
      h: rect.height,
      x: PAD.l,
      y: PAD.t,
      pw: Math.max(60, rect.width - PAD.l - PAD.r),
      ph: Math.max(60, rect.height - PAD.t - PAD.b),
    };
  }

  function fmtUnit(val, unit) {
    if (val === null || val === undefined || !Number.isFinite(val)) return "--";
    const a = Math.abs(val);
    if (a >= 1e6) return `${(val / 1e6).toFixed(2)} M${unit}`;
    if (a >= 1e3) return `${(val / 1e3).toFixed(2)} k${unit}`;
    if (a >= 1) return `${val.toFixed(2)} ${unit}`;
    if (a >= 1e-3) return `${(val * 1e3).toFixed(1)} m${unit}`;
    if (a >= 1e-6) return `${(val * 1e6).toFixed(1)} µ${unit}`;
    return `${(val * 1e9).toFixed(0)} n${unit}`;
  }

  function vdivFor(chIdx) {
    const sc = latestScope;
    const arr = sc ? (chIdx === 1 ? sc.ch2 : sc.ch1) : null;
    const vdiv = sc ? (chIdx === 1 ? sc.ch2_v_per_div : sc.ch1_v_per_div) : null;
    if (vdiv && vdiv > 0) return vdiv;
    if (!arr || !arr.length) return 1.0;
    let mx = 0.001;
    for (let i = 0; i < arr.length; i++) {
      const a = Math.abs(arr[i]);
      if (a > mx) mx = a;
    }
    return (mx * 1.25) / 4.0;
  }

  function countsPerDiv() {
    return Number((latestScope && latestScope.counts_per_div) || deviceState.counts_per_div || 32);
  }

  // Exact firmware mapping (trig_level.c): trig_level rows -> divisions above 0V on trigger source channel
  function trigLevelToDivs(rows) {
    const deltaCounts = (rows * 256.0) / SCOPE_LEVEL_SPAN;
    return deltaCounts / countsPerDiv();
  }

  function divsToTrigLevel(divs) {
    const deltaCounts = divs * countsPerDiv();
    const rows = Math.round((deltaCounts * SCOPE_LEVEL_SPAN) / 256.0);
    return Math.max(TRIG_LEVEL_MIN, Math.min(TRIG_LEVEL_MAX, rows));
  }

  function trigLevelToVolts(rows) {
    const src = Number(deviceState.trig_source || 0);
    return trigLevelToDivs(rows) * vdivFor(src);
  }

  function divToY(div, b) {
    // +4 div = top (b.y), 0 div = center, -4 div = bottom (b.y + b.ph)
    return b.y + b.ph * (0.5 - div / 8.0);
  }

  function yToDiv(py, b) {
    return (0.5 - (py - b.y) / b.ph) * 8.0;
  }

  function currentTrigLevel() {
    if (localTrigLevel !== null) return localTrigLevel;
    return Number(deviceState.trig_level || 0);
  }

  function trigLineY(b) {
    const src = Number(deviceState.trig_source || 0);
    const chOff = src === 1 ? ch2OffsetDiv : ch1OffsetDiv;
    const totalDiv = chOff + trigLevelToDivs(currentTrigLevel());
    return Math.max(b.y + 2, Math.min(b.y + b.ph - 2, divToY(totalDiv, b)));
  }

  function drawLeftHandle(b, y, label, color, active) {
    const rx = b.x - 4;
    const clampedY = Math.max(b.y + 7, Math.min(b.y + b.ph - 7, y));
    ctx.save();
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(rx, clampedY);
    ctx.lineTo(rx - 7, clampedY - 7);
    ctx.lineTo(rx - 22, clampedY - 7);
    ctx.lineTo(rx - 22, clampedY + 7);
    ctx.lineTo(rx - 7, clampedY + 7);
    ctx.closePath();
    ctx.fill();
    if (active) {
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
    ctx.fillStyle = "#0b0f17";
    ctx.font = "bold 10px JetBrains Mono, monospace";
    ctx.textAlign = "center";
    ctx.fillText(label, rx - 14, clampedY + 3.5);
    ctx.restore();
  }

  function render() {
    const b = plotBox();
    ctx.fillStyle = "#070a10";
    ctx.fillRect(0, 0, b.w, b.h);

    // 10 x 8 graticule
    ctx.strokeStyle = "#182234";
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let i = 0; i <= 10; i++) {
      const gx = b.x + (b.pw * i) / 10;
      ctx.moveTo(gx, b.y);
      ctx.lineTo(gx, b.y + b.ph);
    }
    for (let j = 0; j <= 8; j++) {
      const gy = b.y + (b.ph * j) / 8;
      ctx.moveTo(b.x, gy);
      ctx.lineTo(b.x + b.pw, gy);
    }
    ctx.stroke();

    // Center axes
    ctx.strokeStyle = "#2b3b57";
    ctx.beginPath();
    ctx.moveTo(b.x, b.y + b.ph / 2);
    ctx.lineTo(b.x + b.pw, b.y + b.ph / 2);
    ctx.moveTo(b.x + b.pw / 2, b.y);
    ctx.lineTo(b.x + b.pw / 2, b.y + b.ph);
    ctx.stroke();

    const sc = latestScope;
    const vd1 = vdivFor(0);
    const vd2 = vdivFor(1);

    // Subtle division tick labels on left (relative to CH1 0V)
    ctx.fillStyle = "#475569";
    ctx.font = "9px JetBrains Mono, monospace";
    ctx.textAlign = "right";
    for (let j = 0; j <= 8; j += 2) {
      const div = 4 - j;
      const v = (div - ch1OffsetDiv) * vd1;
      const gy = b.y + (b.ph * j) / 8;
      ctx.fillText(fmtUnit(v, "V"), b.x - 26, gy + 3);
    }

    // Subtle 0V dashed reference lines when a channel is shifted off center
    if (Math.abs(ch1OffsetDiv) > 0.02 && (!sc || sc.ch1)) {
      ctx.save();
      ctx.setLineDash([2, 6]);
      ctx.strokeStyle = "rgba(250,204,21,0.22)";
      ctx.beginPath();
      const y0 = divToY(ch1OffsetDiv, b);
      ctx.moveTo(b.x, y0); ctx.lineTo(b.x + b.pw, y0);
      ctx.stroke();
      ctx.restore();
    }
    if (Math.abs(ch2OffsetDiv) > 0.02 && (!sc || sc.ch2)) {
      ctx.save();
      ctx.setLineDash([2, 6]);
      ctx.strokeStyle = "rgba(56,189,248,0.22)";
      ctx.beginPath();
      const y0 = divToY(ch2OffsetDiv, b);
      ctx.moveTo(b.x, y0); ctx.lineTo(b.x + b.pw, y0);
      ctx.stroke();
      ctx.restore();
    }

    // Trigger level line (aligned to exact hardware trigger voltage + source Y-offset)
    const trigY = trigLineY(b);
    const trigCol = deviceState.trig_source === 1 ? "#38bdf8" : "#facc15";
    ctx.save();
    ctx.setLineDash(dragging === "trig" ? [6, 3] : [4, 4]);
    ctx.strokeStyle = dragging === "trig" ? trigCol : (deviceState.trig_source === 1 ? "rgba(56,189,248,0.7)" : "rgba(250,204,21,0.7)");
    ctx.lineWidth = dragging === "trig" ? 1.6 : 1.1;
    ctx.beginPath();
    ctx.moveTo(b.x, trigY);
    ctx.lineTo(b.x + b.pw, trigY);
    ctx.stroke();
    ctx.restore();

    // Trigger right handle ("T")
    ctx.save();
    ctx.fillStyle = trigCol;
    ctx.beginPath();
    ctx.moveTo(b.x + b.pw + 2, trigY);
    ctx.lineTo(b.x + b.pw + 9, trigY - 7);
    ctx.lineTo(b.x + b.pw + 24, trigY - 7);
    ctx.lineTo(b.x + b.pw + 24, trigY + 7);
    ctx.lineTo(b.x + b.pw + 9, trigY + 7);
    ctx.closePath();
    ctx.fill();
    if (dragging === "trig") {
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
    ctx.fillStyle = "#0b0f17";
    ctx.font = "bold 10px JetBrains Mono, monospace";
    ctx.textAlign = "center";
    ctx.fillText("T", b.x + b.pw + 16, trigY + 3.5);
    ctx.restore();

    // Live trigger tooltip while dragging
    if (dragging === "trig") {
      const tv = trigLevelToVolts(currentTrigLevel());
      const txt = `Trig: ${fmtUnit(tv, "V")} (${currentTrigLevel()})`;
      ctx.save();
      ctx.font = "bold 11px JetBrains Mono, monospace";
      const tw = ctx.measureText(txt).width + 12;
      const tx = b.x + b.pw - tw - 8;
      const ty = Math.max(b.y + 4, Math.min(b.y + b.ph - 22, trigY - 20));
      ctx.fillStyle = "rgba(15,23,42,0.92)";
      ctx.strokeStyle = trigCol;
      ctx.fillRect(tx, ty, tw, 18);
      ctx.strokeRect(tx, ty, tw, 18);
      ctx.fillStyle = "#f8fafc";
      ctx.textAlign = "left";
      ctx.fillText(txt, tx + 6, ty + 13);
      ctx.restore();
    }

    // Draw waveforms (clipped inside plot box)
    ctx.save();
    ctx.beginPath();
    ctx.rect(b.x, b.y, b.pw, b.ph);
    ctx.clip();

    function drawTrace(arr, vdiv, offsetDiv, xZoom, color, lineWidth = 1.6) {
      if (!arr || arr.length < 2) return;
      ctx.strokeStyle = color;
      ctx.lineWidth = lineWidth;
      ctx.beginPath();
      const n = arr.length;
      const z = Math.max(1, Number(xZoom) || 1);
      const vis = Math.max(2, Math.floor(n / z));
      const start = Math.max(0, Math.floor((n - vis) / 2));
      const end = Math.min(n - 1, start + vis - 1);
      const span = Math.max(1, end - start);
      for (let i = start; i <= end; i++) {
        const px = b.x + ((i - start) / span) * b.pw;
        const div = offsetDiv + arr[i] / vdiv;
        const py = divToY(div, b);
        if (i === start) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.stroke();
    }

    if (sc) {
      if (sc.ch1) drawTrace(sc.ch1, vd1, ch1OffsetDiv, ch1XZoom, "#facc15", 1.7);
      if (sc.ch2) drawTrace(sc.ch2, vd2, ch2OffsetDiv, ch2XZoom, "#38bdf8", 1.7);
      if (sc.math) {
        let mx = 0.001;
        for (let i = 0; i < sc.math.length; i++) mx = Math.max(mx, Math.abs(sc.math[i]));
        drawTrace(sc.math, (mx * 1.25) / 4.0, 0.0, 1, "#e879f9", 1.4);
      }

      // Inline protocol decoder bubbles
      if (sc.decoder && sc.decoder.items && sc.decoder.items.length) {
        const n = (sc.ch1 && sc.ch1.length) || (sc.ch2 && sc.ch2.length) || 1024;
        const by = b.y + b.ph - 18;
        ctx.font = "10px JetBrains Mono, monospace";
        ctx.textAlign = "left";
        for (const it of sc.decoder.items.slice(0, 48)) {
          const x0 = b.x + (it.start_idx / n) * b.pw;
          const x1 = Math.max(x0 + 26, b.x + (it.end_idx / n) * b.pw);
          ctx.fillStyle = it.ok ? "rgba(34,197,94,0.22)" : "rgba(239,68,68,0.28)";
          ctx.strokeStyle = it.ok ? "#22c55e" : "#ef4444";
          ctx.lineWidth = 1;
          ctx.fillRect(x0, by, x1 - x0, 15);
          ctx.strokeRect(x0, by, x1 - x0, 15);
          ctx.fillStyle = "#f8fafc";
          ctx.fillText(it.label.slice(0, 14), x0 + 3, by + 11);
        }
      }
    }
    ctx.restore();

    // Left-edge draggable CH1 / CH2 0V ground handles
    if (!sc || sc.ch2 || deviceState.ch2_enabled) {
      drawLeftHandle(b, divToY(ch2OffsetDiv, b), "2", "#38bdf8", dragging === "ch2y");
    }
    if (!sc || sc.ch1 || deviceState.ch1_enabled) {
      drawLeftHandle(b, divToY(ch1OffsetDiv, b), "1", "#facc15", dragging === "ch1y");
    }

    // HUD
    if (sc) {
      const sr = sc.sample_rate_hz || 0;
      const n = (sc.ch1 && sc.ch1.length) || (sc.ch2 && sc.ch2.length) || 0;
      const dur = sr > 0 && n > 0 ? n / sr : 0;
      const zoomTag = (ch1XZoom > 1 || ch2XZoom > 1)
        ? ` | X1:${fmtUnit(dur / (10 * ch1XZoom), "s")}/d (${ch1XZoom}×) X2:${fmtUnit(dur / (10 * ch2XZoom), "s")}/d (${ch2XZoom}×)`
        : (dur > 0 ? ` | ${fmtUnit(dur / 10, "s")}/div` : "");
      hud.textContent = `SR: ${sr ? fmtUnit(sr, "S/s") : "--"}${zoomTag} | #${sc.frame_id || 0}`;
    } else {
      hud.textContent = "Waiting for capture...";
    }

    // Interactive Cursors
    if (cursorsOn) {
      const x1 = b.x + t1 * b.pw;
      const x2 = b.x + t2 * b.pw;
      const y1 = b.y + v1 * b.ph;
      const y2 = b.y + v2 * b.ph;

      ctx.save();
      ctx.setLineDash([5, 3]);
      ctx.strokeStyle = "#f59e0b";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(x1, b.y); ctx.lineTo(x1, b.y + b.ph);
      ctx.moveTo(x2, b.y); ctx.lineTo(x2, b.y + b.ph);
      ctx.stroke();

      ctx.strokeStyle = "#a78bfa";
      ctx.beginPath();
      ctx.moveTo(b.x, y1); ctx.lineTo(b.x + b.pw, y1);
      ctx.moveTo(b.x, y2); ctx.lineTo(b.x + b.pw, y2);
      ctx.stroke();
      ctx.restore();

      ctx.fillStyle = "#f59e0b";
      ctx.font = "bold 10px JetBrains Mono, monospace";
      ctx.textAlign = "center";
      ctx.fillText("T1", x1, b.y - 5);
      ctx.fillText("T2", x2, b.y - 5);
      ctx.fillStyle = "#a78bfa";
      ctx.textAlign = "left";
      ctx.fillText("V1", b.x + 4, y1 - 3);
      ctx.fillText("V2", b.x + 4, y2 - 3);

      const sr = (sc && sc.sample_rate_hz) || 0;
      const n = (sc && ((sc.ch1 && sc.ch1.length) || (sc.ch2 && sc.ch2.length))) || 0;
      const dt = sr > 0 && n > 0 ? (Math.abs(t2 - t1) * (n / sr)) / ch1XZoom : null;
      const fdt = dt && dt > 0 ? 1.0 / dt : null;
      const val1 = (yToDiv(y1, b) - ch1OffsetDiv) * vd1;
      const val2 = (yToDiv(y2, b) - ch1OffsetDiv) * vd1;
      const dv = Math.abs(val1 - val2);
      cursorOut.textContent = `Δt=${fmtUnit(dt, "s")} (${fmtUnit(fdt, "Hz")}) | ΔV=${fmtUnit(dv, "V")}`;
    } else {
      cursorOut.textContent = "";
    }
  }

  function pointerPos(ev) {
    const rect = canvas.getBoundingClientRect();
    return { x: ev.clientX - rect.left, y: ev.clientY - rect.top };
  }

  function hitTest(p) {
    const b = plotBox();
    // 1. Left-edge CH1 / CH2 handles
    if (p.x <= b.x + 6) {
      const y1 = Math.max(b.y + 7, Math.min(b.y + b.ph - 7, divToY(ch1OffsetDiv, b)));
      const y2 = Math.max(b.y + 7, Math.min(b.y + b.ph - 7, divToY(ch2OffsetDiv, b)));
      const d1 = Math.abs(p.y - y1);
      const d2 = Math.abs(p.y - y2);
      if (d1 < 12 && d1 <= d2) return "ch1y";
      if (d2 < 12) return "ch2y";
    }
    // 2. Right-edge Trigger handle (or clicking near trigger line on right half)
    const ty = trigLineY(b);
    if (p.x >= b.x + b.pw - 14 && Math.abs(p.y - ty) < 14) return "trig";

    // 3. Cursors
    if (cursorsOn) {
      const x1 = b.x + t1 * b.pw, x2 = b.x + t2 * b.pw;
      const y1 = b.y + v1 * b.ph, y2 = b.y + v2 * b.ph;
      if (Math.abs(p.x - x1) < 10) return "t1";
      if (Math.abs(p.x - x2) < 10) return "t2";
      if (Math.abs(p.y - y1) < 10) return "v1";
      if (Math.abs(p.y - y2) < 10) return "v2";
    }
    return null;
  }

  canvas.addEventListener("pointerdown", (ev) => {
    const hit = hitTest(pointerPos(ev));
    if (!hit) return;
    dragging = hit;
    if (hit === "trig") localTrigLevel = currentTrigLevel();
    canvas.setPointerCapture(ev.pointerId);
    render();
  });

  canvas.addEventListener("pointermove", (ev) => {
    const p = pointerPos(ev);
    if (!dragging) {
      const h = hitTest(p);
      canvas.style.cursor = h ? (h === "t1" || h === "t2" ? "ew-resize" : "ns-resize") : "crosshair";
      return;
    }
    const b = plotBox();
    const nx = Math.max(0, Math.min(1, (p.x - b.x) / b.pw));
    const ny = Math.max(0, Math.min(1, (p.y - b.y) / b.ph));
    if (dragging === "t1") t1 = nx;
    else if (dragging === "t2") t2 = nx;
    else if (dragging === "v1") v1 = ny;
    else if (dragging === "v2") v2 = ny;
    else if (dragging === "ch1y") {
      ch1OffsetDiv = Math.round(Math.max(-4, Math.min(4, yToDiv(p.y, b))) * 10) / 10;
      if (onChannelOffsetChange) onChannelOffsetChange(1, ch1OffsetDiv);
    } else if (dragging === "ch2y") {
      ch2OffsetDiv = Math.round(Math.max(-4, Math.min(4, yToDiv(p.y, b))) * 10) / 10;
      if (onChannelOffsetChange) onChannelOffsetChange(2, ch2OffsetDiv);
    } else if (dragging === "trig") {
      const src = Number(deviceState.trig_source || 0);
      const chOff = src === 1 ? ch2OffsetDiv : ch1OffsetDiv;
      const targetDiv = yToDiv(p.y, b) - chOff;
      localTrigLevel = divsToTrigLevel(targetDiv);
      if (onTrigLevelPreview) onTrigLevelPreview(localTrigLevel);
    }
    render();
  });

  canvas.addEventListener("pointerup", () => {
    if (dragging === "trig" && localTrigLevel !== null) {
      const finalLvl = localTrigLevel;
      deviceState.trig_level = finalLvl;
      localTrigLevel = null;
      if (onTrigLevelCommit) onTrigLevelCommit(finalLvl);
    }
    dragging = null;
    render();
  });

  // Double-click left handle to snap CH1 or CH2 straight back to 0.0 div (center),
  // or double-click right trigger handle to snap trigger to 0 V!
  canvas.addEventListener("dblclick", (ev) => {
    const hit = hitTest(pointerPos(ev));
    if (hit === "ch1y") {
      ch1OffsetDiv = 0.0;
      if (onChannelOffsetChange) onChannelOffsetChange(1, 0.0);
      render();
    } else if (hit === "ch2y") {
      ch2OffsetDiv = 0.0;
      if (onChannelOffsetChange) onChannelOffsetChange(2, 0.0);
      render();
    } else if (hit === "trig") {
      deviceState.trig_level = 0;
      if (onTrigLevelCommit) onTrigLevelCommit(0);
      render();
    }
  });

  // Mouse wheel over scope plot adjusts Timebase (scroll up = zoom in / faster, down = zoom out / slower)
  let wheelLockUntil = 0;
  canvas.addEventListener("wheel", (ev) => {
    if (!onWheelZoom) return;
    ev.preventDefault();
    const now = Date.now();
    if (now < wheelLockUntil) return;
    wheelLockUntil = now + 120;
    onWheelZoom(ev.deltaY > 0 ? 1 : -1); // +1 = slower timebase code, -1 = faster timebase code
  }, { passive: false });

  window.addEventListener("resize", resize);
  if (typeof ResizeObserver !== "undefined" && canvas.parentElement) {
    new ResizeObserver(() => resize()).observe(canvas.parentElement);
  }
  setTimeout(resize, 50);

  return {
    setScope(sc) { latestScope = sc; render(); },
    setState(st) {
      // Preserve active drag value so 250ms polls never jump the trigger handle
      const keepTrig = dragging === "trig" ? localTrigLevel : null;
      deviceState = { ...st };
      if (keepTrig !== null) deviceState.trig_level = keepTrig;
      render();
    },
    setTrigPreview(lvl) {
      localTrigLevel = lvl;
      render();
    },
    clearTrigPreview() {
      localTrigLevel = null;
      render();
    },
    setChannelOffset(ch, div) {
      const clamped = Math.round(Math.max(-4, Math.min(4, Number(div) || 0)) * 10) / 10;
      if (ch === 1) ch1OffsetDiv = clamped;
      else ch2OffsetDiv = clamped;
      render();
    },
    setChannelXZoom(ch, zoom) {
      const z = Math.max(1, Math.min(16, Number(zoom) || 1));
      if (ch === 1) ch1XZoom = z;
      else ch2XZoom = z;
      render();
    },
    getChannelOffsets() { return { ch1: ch1OffsetDiv, ch2: ch2OffsetDiv }; },
    trigLevelToVolts,
    voltsToTrigLevel(volts) {
      const src = Number(deviceState.trig_source || 0);
      const vd = vdivFor(src);
      return divsToTrigLevel(vd > 0 ? volts / vd : 0);
    },
    fmtUnit,
    setCursors(on) { cursorsOn = !!on; render(); },
    onTriggerPreview(fn) { onTrigLevelPreview = fn; },
    onTriggerCommit(fn) { onTrigLevelCommit = fn; },
    onChannelOffset(fn) { onChannelOffsetChange = fn; },
    onWheelTimebase(fn) { onWheelZoom = fn; },
    exportPng() {
      const a = document.createElement("a");
      a.download = `openscope_${Date.now()}.png`;
      a.href = canvas.toDataURL("image/png");
      a.click();
    },
    resize,
  };
})();
