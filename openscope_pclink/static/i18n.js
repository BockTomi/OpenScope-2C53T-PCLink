/* Runtime HU / EN localization for OpenScope-2C53T PC-Link Cockpit */
window.I18N = (() => {
  const dict = {
    hu: {
      run_stop: "RUN / STOP",
      dual_dmm: "Szkóp + DMM",
      rec_start: "● Felvétel",
      rec_stop: "■ Megállít",
      sessions: "Felvételek",
      demo_btn: "Demo",
      cursors: "Kurzorok",
      exit_replay: "Élő mód",
      tab_decoder: "Protokoll-dekóder",
      tab_amp: "Erősítő bemérés",
      amp_load: "Terhelés",
      amp_topo: "Mérés",
      amp_mode_se: "Sima (CH1 − GND)",
      amp_mode_se2: "Sima (CH2 − GND)",
      amp_mode_btl: "Hidalt / BTL (CH1 − CH2)",
      amp_stop: "■ Stop",
      amp_report: "📄 Jegyzőkönyv",
      amp_btl_warn: "⚠ HIDALT (BTL) VÉDELEM: A szonda GND csipeszt CSAK a táp/közös GND-re tedd! SOHA ne tedd a hangszóró (−) kimenetre! CH1 → SPK+, CH2 → SPK−. GEN kimenethez AC-csatolás ajánlott.",
      amp_se_info: "ℹ Sima (egyvégű) mérés: szonda GND a hangszóró (−) / táp GND-re, mérőcsúcs a hangszóró (+)-ra. (Közös USB GND miatt laptopról akkuról vagy USB-izolátorral mérj!)",
      amp_power_title: "Élő RMS Teljesítmény & Klippelés",
      amp_pwr_sweep: "▶ Teljesítmény Sweep",
      amp_bode_title: "Frekvencia-átvitel (Bode)",
      amp_bode_btn: "▶ Bode Sweep",
      amp_diag_title: "DC Offset & Négyszög Slew Rate",
      amp_dc_btn: "DC Mérés",
      amp_slew_btn: "1 kHz Slew",
      enable_fft: "FFT bekapcsolva",
      enable_dec: "Dekóder bekapcsolva",
      source: "Forrás",
      window: "Ablak",
      protocol: "Protokoll",
      dmm_title: "Multiméter (SD7502)",
      dmm_full_title: "Multiméter — Teljes nézet",
      channels: "Csatornák & Matek",
      center_all: "Középre",
      split_ch: "Szét ±2",
      math_ch: "Matek",
      tb_trig: "Időalap & Trigger",
      timebase: "Timebase",
      trig_mode: "Trigger",
      trig_src: "Forrás / Él",
      trig_lvl: "Trigger szint",
      trig_pos: "Trigger X",
      siggen: "Jelgenerátor (GEN)",
      waveform: "Jelalak",
      saved_sessions: "Mentett felvételek",
      no_sessions: "Még nincs mentett felvétel.",
      open_replay: "Visszajátszás",
      amp_title: "Erősítő Bemérő Modul",
      amp_desc: "Automata 20 Hz–20 kHz Bode-sweep (beépített jelgenerátor → CH1/CH2), műterheléses RMS teljesítmény (8 Ω / 4 Ω / 2 Ω / 1 Ω), sima (CH1/CH2) és hidalt (BTL: CH1−CH2) mérés, valós hatásfok a leválasztott DMM-mel.",
    },
    en: {
      run_stop: "RUN / STOP",
      dual_dmm: "Scope + DMM",
      rec_start: "● Record",
      rec_stop: "■ Stop Rec",
      sessions: "Recordings",
      demo_btn: "Demo",
      cursors: "Cursors",
      exit_replay: "Live Mode",
      tab_decoder: "Protocol Decoder",
      tab_amp: "Amp Benchmark",
      amp_load: "Load",
      amp_topo: "Mode",
      amp_mode_se: "Normal (CH1 − GND)",
      amp_mode_se2: "Normal (CH2 − GND)",
      amp_mode_btl: "Bridged / BTL (CH1 − CH2)",
      amp_stop: "■ Stop",
      amp_report: "📄 Report",
      amp_btl_warn: "⚠ BRIDGED (BTL) SAFETY: Clip probe GND to supply/common GND ONLY! NEVER clip to speaker (−)! Connect CH1 → SPK+, CH2 → SPK−. Use AC coupling on GEN if needed.",
      amp_se_info: "ℹ Normal (Single-Ended) mode: probe GND on speaker (−)/ground, probe tip on speaker (+). (USB GND is shared with BNC GND — run laptop on battery or USB isolator.)",
      amp_power_title: "Live RMS Power & Clipping",
      amp_pwr_sweep: "▶ Power Sweep",
      amp_bode_title: "Frequency Response (Bode)",
      amp_bode_btn: "▶ Bode Sweep",
      amp_diag_title: "DC Offset & Square Slew Rate",
      amp_dc_btn: "Measure DC",
      amp_slew_btn: "1 kHz Slew",
      enable_fft: "Enable FFT",
      enable_dec: "Enable Decoder",
      source: "Source",
      window: "Window",
      protocol: "Protocol",
      dmm_title: "Multimeter (SD7502)",
      dmm_full_title: "Multimeter — Full View",
      channels: "Channels & Math",
      center_all: "Center",
      split_ch: "Split ±2",
      math_ch: "Math",
      tb_trig: "Timebase & Trigger",
      timebase: "Timebase",
      trig_mode: "Trigger",
      trig_src: "Source / Edge",
      trig_lvl: "Trig Level",
      trig_pos: "Trig X",
      siggen: "Signal Generator (GEN)",
      waveform: "Waveform",
      saved_sessions: "Saved Recordings",
      no_sessions: "No recordings saved yet.",
      open_replay: "Replay",
      amp_title: "Amplifier Benchmark Suite",
      amp_desc: "Automated 20 Hz–20 kHz Bode sweep (built-in GEN → CH1/CH2), true RMS power into 8 Ω / 4 Ω / 2 Ω / 1 Ω dummy load, normal (single-ended) and bridged (BTL: CH1−CH2) modes, plus live efficiency via isolated DMM.",
    },
  };

  let lang = localStorage.getItem("openscope_lang") || "hu";
  if (!dict[lang]) lang = "hu";

  function t(key) {
    return (dict[lang] && dict[lang][key]) || dict.en[key] || key;
  }

  function apply() {
    document.documentElement.lang = lang;
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const k = el.getAttribute("data-i18n");
      if (k) el.textContent = t(k);
    });
    const btn = document.getElementById("btn-lang");
    if (btn) btn.textContent = lang === "hu" ? "HU ⇄ EN" : "EN ⇄ HU";
  }

  function toggle() {
    lang = lang === "hu" ? "en" : "hu";
    localStorage.setItem("openscope_lang", lang);
    apply();
  }

  return { t, apply, toggle, getLang: () => lang };
})();
