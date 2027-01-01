import assert from 'node:assert/strict';
import {
  ADC_RAIL_LO,
  ADC_RAIL_HI,
  scaleWaveform,
  decideTabAction,
  updateMinMax,
  formatEspBattery,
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
  assert.equal(tr.count, 3);
}

// 5. ESP32 battery display helper
assert.equal(formatEspBattery(255, 0), 'USB');
assert.equal(formatEspBattery(82, 3970), '82% (3.97V)');
assert.equal(formatEspBattery(50, 0), '50%');

console.log('test_mobile_ui_logic: ALL PASS');
