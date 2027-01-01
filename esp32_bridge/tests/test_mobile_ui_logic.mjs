import assert from 'node:assert/strict';
import {
  ADC_RAIL_LO,
  ADC_RAIL_HI,
  scaleWaveform,
  decideTabAction,
  updateMinMax,
  formatEspBattery,
  createTrendState,
  pushTrendPoint,
  trendWindowStats,
  computeSpectrumDb,
} from '../web/logic.mjs';

// 1. Hardware ADC rail thresholds (2C53T FPGA raw - 28 => 3..227)
assert.equal(ADC_RAIL_LO, 3);
assert.equal(ADC_RAIL_HI, 227);

// 2. Waveform scaling + clipping + x10 probe multiplier
{
  const raw = new Uint8Array([128, 160, 128, 96, 128]);
  const res = scaleWaveform(raw, {
    uvPerDiv: 1_000_000, // 1 V/div
    countsPerDiv: 32,
    zeroCount: 128,
    probeMult: 10,
    headSkip: 0,
    sampleRateHz: 1000,
  });
  assert.equal(res.clipped, false);
  assert.ok(Math.abs(res.vmax - 10.0) < 1e-6, `expected +10V, got ${res.vmax}`);
  assert.ok(Math.abs(res.vmin - (-10.0)) < 1e-6, `expected -10V, got ${res.vmin}`);
  assert.ok(Math.abs(res.vpp - 20.0) < 1e-6, `expected 20Vpp, got ${res.vpp}`);
}

{
  const clippedHi = scaleWaveform(new Uint8Array([128, 227, 128]), {
    uvPerDiv: 20_000, countsPerDiv: 32, zeroCount: 128, probeMult: 1, headSkip: 0, sampleRateHz: 0,
  });
  assert.equal(clippedHi.clipped, true, '227 must flag clipped');

  const clippedLo = scaleWaveform(new Uint8Array([128, 3, 128]), {
    uvPerDiv: 20_000, countsPerDiv: 32, zeroCount: 128, probeMult: 1, headSkip: 0, sampleRateHz: 0,
  });
  assert.equal(clippedLo.clipped, true, '3 must flag clipped');
}

// 3. Tab <-> 2C53T hardware mode policy (Review Focus #5)
assert.deepEqual(
  decideTabAction({ currentHwMode: 3, dualDmm: false, targetTab: null, isInitialLoad: true }),
  { activeTab: 'dmm', sendMode: null, showModeBanner: true },
  'initial load in Settings stays passive and shows banner',
);

assert.deepEqual(
  decideTabAction({ currentHwMode: 0, dualDmm: true, targetTab: 'dmm', isInitialLoad: false }),
  { activeTab: 'dmm', sendMode: null, showModeBanner: false },
  'Scope + Dual DMM preserves hardware mode when tapping DMM tab',
);

assert.deepEqual(
  decideTabAction({ currentHwMode: 0, dualDmm: false, targetTab: 'dmm', isInitialLoad: false }),
  { activeTab: 'dmm', sendMode: 1, showModeBanner: false },
  'Scope without Dual DMM switches to Meter mode on explicit DMM tap',
);

assert.deepEqual(
  decideTabAction({ currentHwMode: 1, dualDmm: false, targetTab: 'scope', isInitialLoad: false }),
  { activeTab: 'scope', sendMode: 0, showModeBanner: false },
  'Meter mode switches to Scope mode on explicit Scope tap',
);

// 4. Cranking Min/Max tracker
{
  let tr = { min: null, max: null, delta: null, count: 0, unit: '' };
  tr = updateMinMax(tr, { val: 12.6, cls: 1, unit: 'V' });
  tr = updateMinMax(tr, { val: 10.2, cls: 1, unit: 'V' });
  tr = updateMinMax(tr, { val: 14.3, cls: 1, unit: 'V' });
  tr = updateMinMax(tr, { val: 999.0, cls: 5, unit: 'V' }); // overload ignored!
  assert.equal(tr.min, 10.2);
  assert.equal(tr.max, 14.3);
  assert.ok(Math.abs(tr.delta - 4.1) < 1e-6);
  assert.ok(Math.abs(tr.avg - ((12.6 + 10.2 + 14.3) / 3)) < 1e-6);
  assert.equal(tr.count, 3);
}

// 5. ESP32 battery display helper
assert.equal(formatEspBattery(255, 0), 'USB');
assert.equal(formatEspBattery(82, 3970), '82% (3.97V)');
assert.equal(formatEspBattery(50, 0), '50%');

// 6. Vrms + Duty cycle calculation
{
  // 50% square wave: 8 samples at +1V (160) and 8 samples at -1V (96)
  const sq = new Uint8Array([160,160,160,160,160,160,160,160, 96,96,96,96,96,96,96,96]);
  const r = scaleWaveform(sq, {
    uvPerDiv: 1_000_000, countsPerDiv: 32, zeroCount: 128, probeMult: 1, headSkip: 0, sampleRateHz: 16000,
  });
  assert.ok(Math.abs(r.vrms - 1.0) < 1e-6, `expected 1.0 Vrms, got ${r.vrms}`);
  assert.ok(Math.abs(r.dutyPct - 50.0) < 1e-6, `expected 50% duty, got ${r.dutyPct}`);
}

// 7. Gen tab stays passive (SigGen works in any 2C53T mode)
assert.deepEqual(
  decideTabAction({ currentHwMode: 0, dualDmm: false, targetTab: 'gen', isInitialLoad: false }),
  { activeTab: 'gen', sendMode: null, showModeBanner: false },
);

// 8. DMM Trend buffer (time window, OL gaps, beep flags, unit-change reset)
{
  let tr = createTrendState(60000);
  tr = pushTrendPoint(tr, { sub: 0, cls: 1, val: 12.6, unit: 'V', flags: 0 }, 1000);
  tr = pushTrendPoint(tr, { sub: 0, cls: 1, val: 10.1, unit: 'V', flags: 0 }, 2000);
  tr = pushTrendPoint(tr, { sub: 0, cls: 5, val: 999, unit: 'V', flags: 0x10 }, 3000); // OL + beep
  assert.equal(tr.pts.length, 3);
  assert.equal(tr.pts[2].v, null);
  assert.equal(tr.pts[2].beep, true);
  const st = trendWindowStats(tr.pts, 3000, 30000);
  assert.equal(st.validCount, 2);
  assert.ok(st.lo < 10.1 && st.hi > 12.6);

  // Unit switch (V -> mV) resets trend so scales never mix
  tr = pushTrendPoint(tr, { sub: 0, cls: 1, val: 450, unit: 'mV', flags: 0 }, 4000);
  assert.equal(tr.pts.length, 1);
  assert.equal(tr.unit, 'mV');
}

// 9. Radix-2 FFT spectrum peak detection (1 kHz sine @ 16 kHz sample rate)
{
  const N = 256;
  const fs = 16000;
  const sig = new Float32Array(N);
  for (let i = 0; i < N; i++) {
    sig[i] = 1.0 * Math.sin((2 * Math.PI * 1000 * i) / fs);
  }
  const sp = computeSpectrumDb(sig, fs);
  assert.equal(sp.n, 256);
  assert.equal(sp.nyquistHz, 8000);
  assert.ok(Math.abs(sp.peakHz - 1000) <= fs / N, `expected ~1000 Hz, got ${sp.peakHz}`);
  assert.ok(sp.peakDb > -3 && sp.peakDb < 3, `expected ~0 dB peak, got ${sp.peakDb}`);
}

console.log('test_mobile_ui_logic: ALL PASS');
