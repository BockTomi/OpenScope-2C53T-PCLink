/* In-UI Firmware Updater Modal (GitHub Online Sync + Custom .bin Upload + Live CDC Flash) */
window.FwUpdater = (() => {
  const $ = (id) => document.getElementById(id);
  const modal = $("fw-modal");
  let pollTimer = null;
  let lastStatus = null;

  async function api(path, body = null) {
    const opts = body !== null
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
      : { method: "GET" };
    const r = await fetch(path, opts);
    if (!r.ok) {
      const txt = await r.text();
      console.warn("FW API error:", path, txt);
      return { error: txt };
    }
    return r.json();
  }

  function render(st) {
    if (!st || st.error) return;
    lastStatus = st;

    $("fw-cur-ver").textContent = st.device_fw || (st.demo_mode ? "DEMO" : "--");
    const rem = st.remote || {};
    const ghBadge = $("fw-gh-status");
    if (!rem.checked) {
      ghBadge.className = "pill";
      ghBadge.textContent = I18N.t("fw_not_checked");
    } else if (rem.online) {
      ghBadge.className = "pill clip-clean";
      const tag = rem.latest_tag || "main";
      const up = rem.upstream_tag ? ` (OpenScope ${rem.upstream_tag})` : "";
      ghBadge.textContent = `✓ GitHub ${tag}${up}`;
    } else {
      ghBadge.className = "pill clip-warn";
      ghBadge.textContent = I18N.t("fw_offline");
    }

    // Enable/disable action buttons while flashing
    const fl = st.flash || {};
    const busy = !!fl.running;
    $("btn-fw-check").disabled = busy;
    $("btn-fw-flash-gh").disabled = busy || !rem.online;
    $("btn-fw-flash-bundled").disabled = busy || !Object.keys(st.bundled || {}).length;
    $("btn-fw-flash-custom").disabled = busy || !(st.custom && st.custom.valid);
    $("fw-file-input").disabled = busy;

    // Show selected custom binary info
    const customBox = $("fw-custom-info");
    if (st.custom) {
      customBox.classList.remove("hidden");
      customBox.textContent = `${st.custom.filename} · ${st.custom.size_kb} KB · CRC32 ${st.custom.crc32} · SHA256 ${st.custom.sha256.slice(0, 12)}…`;
    } else {
      customBox.classList.add("hidden");
    }

    // Live flash progress & log
    const progWrap = $("fw-progress-wrap");
    if (fl.stage && fl.stage !== "idle") {
      progWrap.classList.remove("hidden");
      $("fw-prog-fill").style.width = `${Math.max(0, Math.min(100, Number(fl.progress || 0)))}%`;
      $("fw-prog-fill").classList.toggle("err", fl.stage === "error");
      $("fw-prog-fill").classList.toggle("ok", fl.stage === "done");
      $("fw-prog-msg").textContent = fl.message || fl.stage;
      const logEl = $("fw-log");
      logEl.textContent = (fl.log || []).join("\n");
      logEl.scrollTop = logEl.scrollHeight;
    } else {
      progWrap.classList.add("hidden");
    }

    $("fw-power-hint").classList.toggle("hidden", !fl.ownfpga_power_cycle_hint);

    // Keep fast polling while flash is running
    if (busy && !pollTimer) {
      pollTimer = setInterval(refreshStatus, 600);
    } else if (!busy && pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  async function refreshStatus() {
    const st = await api("/api/fw/status");
    render(st);
  }

  async function openModal() {
    modal.classList.remove("hidden");
    await refreshStatus();
    if (!lastStatus || !lastStatus.remote || !lastStatus.remote.checked) {
      const st = await api("/api/fw/check", {});
      render(st);
    }
  }

  async function startFlash(source) {
    const variant = $("fw-variant").value;
    const msg = I18N.getLang() === "hu"
      ? "Biztosan flasheled a kiválasztott firmware-t a 2C53T-re?\n\nNe húzd ki az USB-C kábelt flashelés közben (~75 mp)!"
      : "Flash the selected firmware to your 2C53T now?\n\nDo NOT unplug USB-C during flashing (~75 s)!";
    if (!window.confirm(msg)) return;
    const st = await api("/api/fw/flash", { source, variant });
    if (st && st.error) {
      alert(st.error);
      return;
    }
    render(st);
  }

  function bind() {
    const openBtn = $("btn-fw-open");
    if (!openBtn || !modal) return;

    openBtn.addEventListener("click", openModal);
    $("btn-fw-close").addEventListener("click", () => {
      if (lastStatus && lastStatus.flash && lastStatus.flash.running) return;
      modal.classList.add("hidden");
    });

    $("btn-fw-check").addEventListener("click", async () => {
      $("fw-gh-status").textContent = "...";
      const st = await api("/api/fw/check", {});
      render(st);
    });

    $("btn-fw-flash-gh").addEventListener("click", () => startFlash("github"));
    $("btn-fw-flash-bundled").addEventListener("click", () => startFlash("bundled"));
    $("btn-fw-flash-custom").addEventListener("click", () => startFlash("custom"));

    $("fw-file-input").addEventListener("change", async (e) => {
      const file = e.target.files && e.target.files[0];
      if (!file) return;
      const r = await fetch(`/api/fw/upload?filename=${encodeURIComponent(file.name)}`, {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: file,
      });
      const res = await r.json();
      if (!r.ok || !res.ok) {
        alert(res.error || res.detail || "Invalid .bin file");
        e.target.value = "";
        return;
      }
      await refreshStatus();
    });
  }

  bind();
  return { openModal, refreshStatus };
})();
