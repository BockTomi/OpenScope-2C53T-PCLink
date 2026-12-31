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
    const h = canvas.height;
    canvas.width = Math.floor(w * dpr);
    canvas.height = Math.floor(h * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    ctx.fillStyle = "#070b10";
    ctx.fillRect(0, 0, w, h);

    if (!pts || pts.length < 2) return;
    let lo = Infinity, hi = -Infinity;
    for (const p of pts) {
      if (p.value < lo) lo = p.value;
      if (p.value > hi) hi = p.value;
    }
    if (hi - lo < 1e-4) { lo -= 0.05; hi += 0.05; }
    const pad = 6;
    ctx.strokeStyle = "#22c55e";
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    for (let i = 0; i < pts.length; i++) {
      const x = pad + (i / (pts.length - 1)) * (w - 2 * pad);
      const y = h - pad - ((pts[i].value - lo) / (hi - lo)) * (h - 2 * pad);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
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
