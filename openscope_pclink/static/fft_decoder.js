/* FFT Spectrum Canvas & Software Protocol Decoder Table */
window.FftDecoder = (() => {
  const fftCanvas = document.getElementById("fft-canvas");
  const fftPeak = document.getElementById("fft-peak-info");
  const decBody = document.getElementById("dec-tbody");
  const decSummary = document.getElementById("dec-summary");

  function fmtFreq(hz) {
    if (hz === null || hz === undefined || !Number.isFinite(hz)) return "--";
    if (hz >= 1e6) return `${(hz / 1e6).toFixed(3)} MHz`;
    if (hz >= 1e3) return `${(hz / 1e3).toFixed(2)} kHz`;
    return `${hz.toFixed(1)} Hz`;
  }

  function renderFft(fft) {
    const rect = fftCanvas.parentElement.getBoundingClientRect();
    if (rect.width < 20 || rect.height < 20) return;
    const dpr = window.devicePixelRatio || 1;
    fftCanvas.width = Math.floor(rect.width * dpr);
    fftCanvas.height = Math.floor(rect.height * dpr);
    const ctx = fftCanvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const w = rect.width, h = rect.height;
    ctx.fillStyle = "#070a10";
    ctx.fillRect(0, 0, w, h);

    if (!fft || !fft.freqs_hz || fft.freqs_hz.length < 4) {
      fftPeak.textContent = "Peak: -- | THD: --";
      return;
    }

    const pad = { l: 42, r: 16, t: 10, b: 22 };
    const pw = w - pad.l - pad.r;
    const ph = h - pad.t - pad.b;
    const minDb = -90, maxDb = 20;

    // Grid
    ctx.strokeStyle = "#182234";
    ctx.fillStyle = "#64748b";
    ctx.font = "10px JetBrains Mono, monospace";
    ctx.textAlign = "right";
    for (let db = maxDb; db >= minDb; db -= 20) {
      const y = pad.t + ((maxDb - db) / (maxDb - minDb)) * ph;
      ctx.beginPath();
      ctx.moveTo(pad.l, y); ctx.lineTo(pad.l + pw, y);
      ctx.stroke();
      ctx.fillText(`${db}dB`, pad.l - 4, y + 3);
    }

    const freqs = fft.freqs_hz;
    const mags = fft.mag_dbv;
    const maxF = freqs[freqs.length - 1] || 1;

    ctx.textAlign = "center";
    for (let i = 0; i <= 5; i++) {
      const x = pad.l + (pw * i) / 5;
      ctx.fillText(fmtFreq((maxF * i) / 5), x, h - 6);
    }

    // Spectrum line
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    for (let i = 1; i < freqs.length; i++) {
      const x = pad.l + (freqs[i] / maxF) * pw;
      const clamped = Math.max(minDb, Math.min(maxDb, mags[i]));
      const y = pad.t + ((maxDb - clamped) / (maxDb - minDb)) * ph;
      if (i === 1) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();

    // Peak marker
    if (fft.peak_freq_hz !== null) {
      const px = pad.l + (fft.peak_freq_hz / maxF) * pw;
      const py = pad.t + ((maxDb - Math.max(minDb, Math.min(maxDb, fft.peak_dbv))) / (maxDb - minDb)) * ph;
      ctx.fillStyle = "#facc15";
      ctx.beginPath();
      ctx.arc(px, py, 3.5, 0, Math.PI * 2);
      ctx.fill();
    }

    const thdStr = fft.thd_pct !== null ? `${fft.thd_pct.toFixed(2)}% (8-bit est)` : "--";
    fftPeak.textContent = `Peak: ${fmtFreq(fft.peak_freq_hz)} (${fft.peak_dbv !== null ? fft.peak_dbv.toFixed(1) + " dBV" : "--"}) | THD: ${thdStr}`;
  }

  function renderDecoder(dec) {
    if (!dec || !dec.items) {
      decSummary.textContent = "0 frames";
      decBody.innerHTML = "";
      return;
    }
    decSummary.textContent = dec.error ? `Err: ${dec.error}` : `${dec.items.length} items (${dec.protocol.toUpperCase()})`;
    const rows = dec.items.slice(0, 120).map((it, idx) => `
      <tr>
        <td>${idx + 1}</td>
        <td>${(it.start_s * 1e3).toFixed(3)}</td>
        <td>${it.kind}</td>
        <td><b>${it.label}</b></td>
        <td>${it.detail}</td>
        <td class="${it.ok ? "dec-ok" : "dec-err"}">${it.ok ? "OK" : "ERR"}</td>
      </tr>`).join("");
    decBody.innerHTML = rows;
  }

  return { renderFft, renderDecoder };
})();
