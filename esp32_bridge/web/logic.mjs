export const ADC_RAIL_LO = 3;
export const ADC_RAIL_HI = 227;

export function scaleWaveform(rawBytes, opts) {
  const {
    uvPerDiv = 0,
    countsPerDiv = 32,
    zeroCount = 128,
    probeMult = 1,
    headSkip = 0,
    sampleRateHz = 0,
  } = opts || {};
  const start = Math.min(headSkip || 0, rawBytes.length);
  const n = rawBytes.length - start;
  const volts = new Float32Array(n);
  const vPerCount = uvPerDiv > 0 && countsPerDiv > 0
    ? (uvPerDiv / 1e6 / countsPerDiv) * (probeMult || 1)
    : 0;

  let lo = 255;
  let hi = 0;
  let sumV = 0;
  let sumSqV = 0;
  let vmin = Infinity;
  let vmax = -Infinity;

  for (let i = 0; i < n; i++) {
    const c = rawBytes[start + i];
    if (c < lo) lo = c;
    if (c > hi) hi = c;
    const v = vPerCount > 0 ? (c - zeroCount) * vPerCount : c;
    volts[i] = v;
    sumV += v;
    sumSqV += v * v;
    if (v < vmin) vmin = v;
    if (v > vmax) vmax = v;
  }

  const clipped = n > 0 && (lo <= ADC_RAIL_LO || hi >= ADC_RAIL_HI);
  let freqHz = null;
  let dutyPct = null;
  if (n >= 8 && hi - lo >= 4) {
    const mid = (lo + hi) * 0.5;
    let highCnt = 0;
    for (let i = 0; i < n; i++) {
      if (rawBytes[start + i] >= mid) highCnt++;
    }
    dutyPct = (highCnt / n) * 100;
  }
  if (sampleRateHz > 0 && n >= 8 && hi - lo >= 4) {
    const mid = (lo + hi) * 0.5;
    const hyst = (hi - lo) * 0.25;
    let armed = false;
    const cross = [];
    for (let i = 1; i < n; i++) {
      const a = rawBytes[start + i - 1];
      const b = rawBytes[start + i];
      if (b <= mid - hyst) armed = true;
      if (armed && a < mid && b >= mid && b !== a) {
        cross.push((i - 1) + (mid - a) / (b - a));
        armed = false;
      }
    }
    if (cross.length >= 3) {
      const period = (cross[cross.length - 1] - cross[0]) / (cross.length - 1);
      if (period > 0) freqHz = sampleRateHz / period;
    }
  }

  return {
    volts,
    vmin: n > 0 ? vmin : 0,
    vmax: n > 0 ? vmax : 0,
    vpp: n > 0 ? (vmax - vmin) : 0,
    vavg: n > 0 ? (sumV / n) : 0,
    vrms: n > 0 ? Math.sqrt(sumSqV / n) : 0,
    freqHz,
    dutyPct,
    clipped,
  };
}

export function decideTabAction({ currentHwMode, dualDmm, targetTab, isInitialLoad }) {
  if (isInitialLoad) {
    if (currentHwMode === 0) {
      return { activeTab: 'scope', sendMode: null, showModeBanner: false };
    }
    if (currentHwMode === 1) {
      return { activeTab: 'dmm', sendMode: null, showModeBanner: false };
    }
    return { activeTab: 'dmm', sendMode: null, showModeBanner: true };
  }

  if (targetTab === 'wifi' || targetTab === 'gen') {
    return { activeTab: targetTab, sendMode: null, showModeBanner: false };
  }
  if (targetTab === 'dmm') {
    if (currentHwMode === 1) {
      return { activeTab: 'dmm', sendMode: null, showModeBanner: false };
    }
    if (currentHwMode === 0 && dualDmm) {
      return { activeTab: 'dmm', sendMode: null, showModeBanner: false };
    }
    return { activeTab: 'dmm', sendMode: 1, showModeBanner: false };
  }
  if (targetTab === 'scope') {
    if (currentHwMode === 0) {
      return { activeTab: 'scope', sendMode: null, showModeBanner: false };
    }
    return { activeTab: 'scope', sendMode: 0, showModeBanner: false };
  }
  return { activeTab: 'dmm', sendMode: null, showModeBanner: false };
}

export function updateMinMax(tracker, reading) {
  if (!reading || reading.cls !== 1 || !Number.isFinite(reading.val)) {
    return tracker;
  }
  const unit = reading.unit || '';
  const reset = tracker.count === 0 || (tracker.unit && tracker.unit !== unit);
  const min = reset ? reading.val : Math.min(tracker.min, reading.val);
  const max = reset ? reading.val : Math.max(tracker.max, reading.val);
  const count = reset ? 1 : tracker.count + 1;
  const sum = reset ? reading.val : (Number.isFinite(tracker.sum) ? tracker.sum : 0) + reading.val;
  return {
    min,
    max,
    sum,
    avg: sum / count,
    delta: max - min,
    count,
    unit,
  };
}

export function formatEspBattery(pct, mv) {
  if (pct === undefined || pct === null || pct > 100) {
    return 'USB';
  }
  if (mv && mv >= 2500) {
    return `${pct}% (${(mv / 1000).toFixed(2)}V)`;
  }
  return `${pct}%`;
}

export function createTrendState(maxKeepMs = 200000) {
  return { pts: [], unit: '', sub: null, maxKeepMs };
}

export function pushTrendPoint(tr, reading, nowMs) {
  if (!reading) return tr;
  const sub = reading.sub;
  const unit = reading.unit || '';
  const isBeep = !!((reading.flags || 0) & 0x10) || reading.cls === 7;
  const validVal = reading.cls === 1 && Number.isFinite(reading.val);
  let pts = tr.pts;
  let curUnit = tr.unit;
  if (tr.sub !== null && tr.sub !== sub) {
    pts = [];
    curUnit = '';
  } else if (validVal && curUnit && unit && curUnit !== unit) {
    pts = [];
    curUnit = unit;
  } else if (validVal && !curUnit && unit) {
    curUnit = unit;
  }
  pts.push({ t: nowMs, v: validVal ? reading.val : null, beep: isBeep });
  const cutoff = nowMs - tr.maxKeepMs;
  while (pts.length > 0 && pts[0].t < cutoff) pts.shift();
  if (pts.length > 2000) pts.splice(0, pts.length - 2000);
  return { pts, unit: curUnit, sub, maxKeepMs: tr.maxKeepMs };
}

export function trendWindowStats(pts, tEndMs, windowMs) {
  const tStart = tEndMs - windowMs;
  let lo = Infinity;
  let hi = -Infinity;
  let validCount = 0;
  for (let i = 0; i < pts.length; i++) {
    const p = pts[i];
    if (p.t < tStart || p.v === null) continue;
    if (p.v < lo) lo = p.v;
    if (p.v > hi) hi = p.v;
    validCount++;
  }
  if (validCount === 0) return { lo: 0, hi: 1, validCount: 0 };
  if (Math.abs(hi - lo) < 1e-6) {
    const pad = Math.max(Math.abs(hi) * 0.1, 0.1);
    return { lo: lo - pad, hi: hi + pad, validCount };
  }
  const pad = (hi - lo) * 0.12;
  return { lo: lo - pad, hi: hi + pad, validCount };
}

export function computeSpectrumDb(volts, sampleRateHz) {
  if (!volts || volts.length < 32) {
    return { binsDb: new Float32Array(0), peakHz: 0, peakDb: -100, nyquistHz: 0, n: 0 };
  }
  let N = 512;
  while (N > volts.length) N >>= 1;
  if (N < 32) {
    return { binsDb: new Float32Array(0), peakHz: 0, peakDb: -100, nyquistHz: 0, n: 0 };
  }

  // Remove DC offset and apply Hann window
  let mean = 0;
  for (let i = 0; i < N; i++) mean += volts[i];
  mean /= N;

  const re = new Float32Array(N);
  const im = new Float32Array(N);
  const twoPiOverNm1 = (2 * Math.PI) / (N - 1);
  for (let i = 0; i < N; i++) {
    const w = 0.5 * (1 - Math.cos(twoPiOverNm1 * i));
    re[i] = (volts[i] - mean) * w;
  }

  // In-place iterative Cooley-Tukey Radix-2 FFT
  for (let i = 1, j = 0; i < N; i++) {
    let bit = N >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (i < j) {
      const tr = re[i]; re[i] = re[j]; re[j] = tr;
      const ti = im[i]; im[i] = im[j]; im[j] = ti;
    }
  }
  for (let len = 2; len <= N; len <<= 1) {
    const ang = (-2 * Math.PI) / len;
    const wlenR = Math.cos(ang);
    const wlenI = Math.sin(ang);
    const half = len >> 1;
    for (let i = 0; i < N; i += len) {
      let wR = 1, wI = 0;
      for (let j = 0; j < half; j++) {
        const uR = re[i + j], uI = im[i + j];
        const vR = re[i + j + half] * wR - im[i + j + half] * wI;
        const vI = re[i + j + half] * wI + im[i + j + half] * wR;
        re[i + j] = uR + vR;
        im[i + j] = uI + vI;
        re[i + j + half] = uR - vR;
        im[i + j + half] = uI - vI;
        const nwR = wR * wlenR - wI * wlenI;
        wI = wR * wlenI + wI * wlenR;
        wR = nwR;
      }
    }
  }

  const halfN = N >> 1;
  const binsDb = new Float32Array(halfN);
  const norm = 4.0 / N; // Hann coherent gain compensation (2/N * 2)
  let peakIdx = 1;
  let peakDb = -120;
  for (let k = 0; k < halfN; k++) {
    const mag = Math.hypot(re[k], im[k]) * norm;
    const db = Math.max(-100, 20 * Math.log10(Math.max(mag, 1e-6)));
    binsDb[k] = db;
    if (k >= 1 && db > peakDb) {
      peakDb = db;
      peakIdx = k;
    }
  }
  const nyquistHz = sampleRateHz > 0 ? sampleRateHz * 0.5 : 0;
  const peakHz = sampleRateHz > 0 ? (peakIdx * sampleRateHz) / N : 0;
  return { binsDb, peakHz, peakDb, nyquistHz, n: N };
}
