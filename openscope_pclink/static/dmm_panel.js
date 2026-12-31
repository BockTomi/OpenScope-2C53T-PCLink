/* Live Multimeter Card, Mini Trend Graph, and 1-Click Fullscreen DMM Modal */
window.DmmPanel = (() => {
  const miniCanvas = document.getElementById("dmm-mini-chart");
  const bigCanvas = document.getElementById("dmm-big-chart");
  const modal = document.getElementById("dmm-modal");

  let trend = [];
  let minVal = null, maxVal = null, sumVal = 0, cntVal = 0;

  function resetStats() {
    minVal = null; maxVal = null; sumVal = 0; cntVal = 0;
    trend = [];
    updateStatsDom();
    drawChart(miniCanvas, trend);
    if (!modal.classList.contains("hidden")) drawChart(bigCanvas, trend);
  }

  function updateStatsDom() {
    const f = (v) => (v === null ? "--" : v.toFixed(3));
    const avg = cntVal > 0 ? sumVal / cntVal : null;
    document.getElementById("dmm-min").textContent = f(minVal);
    document.getElementById("dmm-max").textContent = f(maxVal);
    document.getElementById("dmm-modal-min").textContent = f(minVal);
    document.getElementById("dmm-modal-max").textContent = f(maxVal);
    document.getElementById("dmm-modal-avg").textContent = f(avg);
  }

  function drawChart(canvas, pts) {
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 10) return;
    const dpr = window.devicePixelRatio || 1;
    const w = rect.width;
    const h = Number(canvas.dataset.cssH || canvas.getAttribute("height") || 64);
    canvas.dataset.cssH = String(h);
    canvas.style.height = `${h}px`;
    canvas.width = Math.floor(w * dpr);
    canvas.height = Math.floor(h * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    ctx.fillStyle = "#070b10";
    ctx.fillRect(0, 0, w, h);

    // Subtle horizontal guide lines
    ctx.strokeStyle = "#12211b";
    ctx.lineWidth = 1;
    for (const frac of [0.25, 0.5, 0.75]) {
      const gy = Math.round(h * frac) + 0.5;
      ctx.beginPath(); ctx.moveTo(0, gy); ctx.lineTo(w, gy); ctx.stroke();
    }

    if (!pts || pts.length < 2) return;
    let lo = Infinity, hi = -Infinity;
    for (const p of pts) {
      if (p.value < lo) lo = p.value;
      if (p.value > hi) hi = p.value;
    }
    const mid = 0.5 * (lo + hi);
    const minSpan = Math.max(0.08, Math.abs(mid) * 0.008);
    if (hi - lo < minSpan) {
      lo = mid - minSpan * 0.5;
      hi = mid + minSpan * 0.5;
    } else {
      const margin = (hi - lo) * 0.15;
      lo -= margin;
      hi += margin;
    }

    const pad = 5;
    const xOf = (i) => pad + (i / (pts.length - 1)) * (w - 2 * pad);
    const yOf = (v) => h - pad - ((v - lo) / (hi - lo)) * (h - 2 * pad);

    // Soft green area fill under trend curve
    ctx.beginPath();
    ctx.moveTo(xOf(0), h - pad);
    for (let i = 0; i < pts.length; i++) ctx.lineTo(xOf(i), yOf(pts[i].value));
    ctx.lineTo(xOf(pts.length - 1), h - pad);
    ctx.closePath();
    ctx.fillStyle = "rgba(34, 197, 94, 0.12)";
    ctx.fill();

    // Crisp trend line
    ctx.strokeStyle = "#22c55e";
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    for (let i = 0; i < pts.length; i++) {
      const x = xOf(i), y = yOf(pts[i].value);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();

    // Subtle "Trend" label
    ctx.fillStyle = "rgba(134, 239, 172, 0.45)";
    ctx.font = "9px JetBrains Mono, monospace";
    ctx.textAlign = "left";
    ctx.fillText("TREND", 5, 11);
  }

  function update(dmm, newTrend) {
    if (newTrend && Array.isArray(newTrend)) {
      trend = newTrend;
    }
    if (dmm) {
      const disp = dmm.display || (Number.isFinite(dmm.value) ? dmm.value.toFixed(3) : "---");
      const unit = dmm.unit || "";
      const mode = dmm.submode_name || "";
      document.getElementById("dmm-val").textContent = disp;
      document.getElementById("dmm-unit").textContent = unit;
      document.getElementById("dmm-mode").textContent = mode;
      document.getElementById("dmm-modal-val").textContent = disp;
      document.getElementById("dmm-modal-unit").textContent = unit;
      document.getElementById("dmm-modal-mode").textContent = mode;

      if (Number.isFinite(dmm.value)) {
        if (minVal === null || dmm.value < minVal) minVal = dmm.value;
        if (maxVal === null || dmm.value > maxVal) maxVal = dmm.value;
        sumVal += dmm.value;
        cntVal += 1;
        updateStatsDom();
      }
    }
    drawChart(miniCanvas, trend);
    if (!modal.classList.contains("hidden")) {
      drawChart(bigCanvas, trend);
    }
  }

  document.getElementById("btn-dmm-expand").addEventListener("click", () => {
    modal.classList.remove("hidden");
    setTimeout(() => drawChart(bigCanvas, trend), 20);
  });
  document.getElementById("btn-dmm-close").addEventListener("click", () => {
    modal.classList.add("hidden");
  });

  return { update, resetStats };
})();
