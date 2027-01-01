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
  let vmin = Infinity;
  let vmax = -Infinity;

  for (let i = 0; i < n; i++) {
    const c = rawBytes[start + i];
    if (c < lo) lo = c;
    if (c > hi) hi = c;
    const v = vPerCount > 0 ? (c - zeroCount) * vPerCount : c;
    volts[i] = v;
    sumV += v;
    if (v < vmin) vmin = v;
    if (v > vmax) vmax = v;
  }

  const clipped = n > 0 && (lo <= ADC_RAIL_LO || hi >= ADC_RAIL_HI);
  let freqHz = null;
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
    freqHz,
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

  if (targetTab === 'wifi') {
    return { activeTab: 'wifi', sendMode: null, showModeBanner: false };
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
  return {
    min,
    max,
    delta: max - min,
    count: reset ? 1 : tracker.count + 1,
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
