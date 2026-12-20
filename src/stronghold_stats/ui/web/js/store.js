(() => {
  "use strict";

  window.SH = window.SH || {};
  const { el, getApi, escapeHtml, modeShort, strategyLabel, toast, tooltip } = window.SH.core;

  const DEFAULT_SETTINGS = {
    enable_hover_tooltip: true,
    auto_popup_after_match: true,
    skland_auto_sync_after_match: true,
    skland_sync_wait_sec: 8,
    skland_auto_sync_on_launch: false,
    network_capture_enabled: false,
    capture_mode: "",
    close_behavior: "ask",
    onboarding_done: true, // only the loaded settings may open the guide
  };

  const state = {
    // Which build: the lite build has no screenshot recognition.
    appInfo: { edition: "full", screenshot_available: true },
    filters: {
      mode: "",
      difficulty: "",
      strategy: "",
      include_demo: false,
    },
    filterOptions: {
      modes: ["coop", "solo"],
      difficulties: [],
      strategies: [],
    },
    settings: { ...DEFAULT_SETTINGS },
    sklandStatus: null,
    netCaptureStatus: null,
    syncing: false,
  };

  const listeners = new Set();
  let menuOpen = false;
  let bound = false;

  function subscribe(fn) {
    listeners.add(fn);
    return () => listeners.delete(fn);
  }

  function notify(event = "filters") {
    for (const fn of listeners) {
      fn(state, event);
    }
  }

  function setFilter(patch, opts = {}) {
    let changed = false;
    for (const key of ["mode", "difficulty", "strategy", "include_demo"]) {
      if (Object.prototype.hasOwnProperty.call(patch, key)) {
        const nextVal = key === "include_demo" ? Boolean(patch[key]) : String(patch[key] ?? "");
        if (state.filters[key] !== nextVal) {
          state.filters[key] = nextVal;
          changed = true;
        }
      }
    }
    renderFilterUI();
    if (changed && !opts.silent) {
      notify("filters");
    }
  }

  function resetFilters() {
    setFilter({ mode: "", difficulty: "", strategy: "" });
  }

  function setFilterOptions(opts) {
    if (!opts) return;
    state.filterOptions = {
      modes: Array.isArray(opts.modes) ? opts.modes : ["coop", "solo"],
      difficulties: Array.isArray(opts.difficulties) ? opts.difficulties : [],
      strategies: Array.isArray(opts.strategies) ? opts.strategies : [],
    };
    renderFilterUI();
  }

  function renderFilterUI() {
    const f = state.filters;

    // Mode segmented buttons
    const modeWrap = el("gfMode");
    if (modeWrap) {
      for (const b of modeWrap.querySelectorAll("button[data-mode]")) {
        b.classList.toggle("active", b.dataset.mode === f.mode);
      }
    }

    // Difficulty select
    const diffSel = el("gfDifficulty");
    if (diffSel) {
      const diffs = state.filterOptions.difficulties.slice();
      if (f.difficulty && !diffs.includes(f.difficulty)) diffs.unshift(f.difficulty);
      diffSel.innerHTML =
        '<option value="">全部难度</option>' +
        diffs.map((d) => `<option value="${escapeHtml(d)}">${escapeHtml(d)}</option>`).join("");
      diffSel.value = f.difficulty;
    }

    // Strategy select
    const stratSel = el("gfStrategy");
    if (stratSel) {
      const strats = state.filterOptions.strategies.slice();
      if (f.strategy && !strats.includes(f.strategy)) strats.unshift(f.strategy);
      stratSel.innerHTML =
        '<option value="">全部策略</option>' +
        strats
          .map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(strategyLabel(s))}</option>`)
          .join("");
      stratSel.value = f.strategy;
    }

    // Include demo checkbox
    const demoChk = el("gfIncludeDemo");
    if (demoChk) demoChk.checked = Boolean(f.include_demo);

    // Sync match sidebar search input if present
    const stratInput = el("strategyFilter");
    const displayStrat = f.strategy ? strategyLabel(f.strategy) : "";
    if (stratInput && document.activeElement !== stratInput && stratInput.value !== displayStrat) {
      stratInput.value = displayStrat;
    }

    // Active count badge & removable quick chips
    const activeChips = [];
    if (f.mode) activeChips.push({ key: "mode", label: "模式", val: modeShort(f.mode) });
    if (f.difficulty) activeChips.push({ key: "difficulty", label: "难度", val: f.difficulty });
    if (f.strategy) activeChips.push({ key: "strategy", label: "策略", val: strategyLabel(f.strategy) });
    if (f.include_demo) activeChips.push({ key: "include_demo", label: "含演示", val: "开" });

    const badge = el("globalFilterBadge");
    if (badge) {
      badge.textContent = String(activeChips.length);
      badge.classList.toggle("hidden", activeChips.length === 0);
    }

    const chipsEl = el("activeFilterChips");
    if (chipsEl) {
      chipsEl.innerHTML = activeChips
        .slice(0, 3)
        .map(
          (c) =>
            `<button type="button" class="gf-chip" data-clear-key="${c.key}" title="点击清除该筛选">` +
            `<span>${c.label}:</span><b>${escapeHtml(c.val)}</b><span aria-hidden="true">×</span></button>`
        )
        .join("");
    }
  }

  function renderSklandPill() {
    const dot = el("sklandDot");
    const text = el("sklandStatusText");
    const btn = el("sklandSyncBtn");
    const st = state.sklandStatus;
    if (!dot || !text || !btn) return;

    btn.disabled = state.syncing;
    btn.classList.toggle("spinning", state.syncing);

    if (state.syncing) {
      dot.className = "skland-dot warn";
      text.textContent = "森空岛 同步中…";
      return;
    }
    if (!st) {
      dot.className = "skland-dot";
      text.textContent = "森空岛 未连接";
      return;
    }
    if (!st.configured) {
      dot.className = "skland-dot";
      text.textContent = "森空岛 未配置";
      btn.title = "未配置森空岛凭据";
      return;
    }
    if (st.career_updated_at) {
      dot.className = "skland-dot ok";
      const ts = st.career_updated_at.slice(5, 16);
      text.textContent = `森空岛 已同步 ${ts}`;
    } else {
      dot.className = "skland-dot warn";
      text.textContent = `森空岛 已配置${st.nick_name ? ` · ${st.nick_name}` : ""}`;
    }
    btn.title = "立即同步森空岛最新战绩与生涯数据";
  }

  function applyRuntimeSettings() {
    if (tooltip && typeof tooltip.setEnabled === "function") {
      tooltip.setEnabled(state.settings.enable_hover_tooltip !== false);
    }
  }

  async function loadSettings() {
    const api = getApi();
    if (!api || !api.get_settings) {
      applyRuntimeSettings();
      return state.settings;
    }
    try {
      const loaded = await api.get_settings();
      if (loaded && typeof loaded === "object") {
        state.settings = { ...DEFAULT_SETTINGS, ...loaded };
      }
    } catch (_err) {
      // Keep defaults on error
    }
    applyRuntimeSettings();
    notify("settings");
    return state.settings;
  }

  async function updateSettings(patch) {
    if (!patch || typeof patch !== "object") return state.settings;
    const optimistic = { ...state.settings, ...patch };
    state.settings = optimistic;
    applyRuntimeSettings();
    notify("settings");

    const api = getApi();
    if (!api || !api.update_settings) return state.settings;
    try {
      const saved = await api.update_settings(patch);
      if (saved && typeof saved === "object") {
        state.settings = { ...DEFAULT_SETTINGS, ...saved };
        applyRuntimeSettings();
        notify("settings");
      }
    } catch (err) {
      toast(`保存设置失败：${err && err.message ? err.message : String(err)}`, "err");
    }
    return state.settings;
  }

  function chooseSklandRole(roles, current) {
    const dialog = document.createElement("dialog");
    dialog.className = "skland-role-dialog card";
    dialog.setAttribute("aria-labelledby", "sklandRoleTitle");
    dialog.innerHTML = `
      <form method="dialog">
        <h2 id="sklandRoleTitle">选择同步角色</h2>
        <div class="skland-role-list">
          ${roles.map((role, index) => {
            const selected = current && role.uid === current.uid && role.channel_master_id === current.channel_master_id;
            const channel = role.channel_name || `区服 ${role.channel_master_id}`;
            return `<button type="submit" class="skland-role-option" value="${index}">
              <b>${escapeHtml(role.nick_name || "博士")}</b>
              <span>${escapeHtml(channel)} · UID ${escapeHtml(role.uid)}${selected ? " · 当前同步" : ""}</span>
            </button>`;
          }).join("")}
        </div>
        <button type="submit" class="btn-ghost settings-btn" value="cancel" autofocus>取消</button>
      </form>`;
    return new Promise((resolve) => {
      const finish = (role) => {
        dialog.close();
        dialog.remove();
        resolve(role);
      };
      dialog.querySelector("form").addEventListener("submit", (event) => {
        event.preventDefault();
        const value = event.submitter.value;
        finish(value === "cancel" ? null : roles[Number(value)]);
      });
      dialog.addEventListener("cancel", (event) => {
        event.preventDefault();
        finish(null);
      });
      document.body.appendChild(dialog);
      dialog.showModal();
    });
  }

  async function saveSklandCredentials(cred = "") {
    const api = getApi();
    if (!api || !api.list_skland_roles || !api.save_skland_credentials) {
      return { ok: false, error: "当前环境不支持保存凭据" };
    }
    try {
      const clean = String(cred || "").trim();
      const listed = await api.list_skland_roles(clean);
      if (!listed || !listed.ok) return listed || { ok: false, error: "读取角色失败" };
      if (!listed.roles.length) return { ok: false, error: "森空岛没有可同步的明日方舟角色" };
      const role = await chooseSklandRole(listed.roles, clean ? null : state.sklandStatus);
      if (!role) return null;
      const res = await api.save_skland_credentials(clean, role.uid, role.channel_master_id);
      if (res && res.ok) {
        if (res.status) {
          state.sklandStatus = res.status;
          renderSklandPill();
          notify("skland");
        } else {
          await loadSklandStatus();
        }
      }
      return res || { ok: false, error: "保存失败" };
    } catch (err) {
      return { ok: false, error: err && err.message ? err.message : String(err) };
    }
  }

  async function clearSklandCredentials() {
    const api = getApi();
    if (!api || !api.clear_skland_credentials) {
      return { ok: false, error: "当前环境不支持清除凭据" };
    }
    try {
      const res = await api.clear_skland_credentials();
      if (res && res.ok) {
        if (res.status) {
          state.sklandStatus = res.status;
          renderSklandPill();
          notify("skland");
        } else {
          await loadSklandStatus();
        }
      }
      return res || { ok: false, error: "清除失败" };
    } catch (err) {
      return { ok: false, error: err && err.message ? err.message : String(err) };
    }
  }

  async function loadSklandStatus() {
    const api = getApi();
    if (!api || !api.get_skland_status) return;
    try {
      state.sklandStatus = await api.get_skland_status();
    } catch (_err) {
      state.sklandStatus = null;
    }
    renderSklandPill();
    notify("skland");
  }

  async function loadNetCaptureStatus() {
    const api = getApi();
    if (!api || !api.get_network_capture_status) return null;
    try {
      state.netCaptureStatus = await api.get_network_capture_status();
    } catch (_err) {
      state.netCaptureStatus = null;
    }
    notify("netcapture");
    return state.netCaptureStatus;
  }

  // ---------- background recording ----------
  let recordTimer = null;
  let lastRecord = null;

  function renderRecordPill() {
    const pill = el("recordPill");
    const dot = el("recordDot");
    const text = el("recordText");
    const rs = state.recordStatus;
    if (!pill || !dot || !text) return;
    pill.classList.toggle("hidden", !rs);
    if (!rs) return;
    const fallback = Boolean(rs.fallback_reason);
    pill.classList.toggle("is-fallback", fallback);
    if (rs.active === "network") {
      dot.className = "skland-dot ok";
      text.textContent = "抓包记录中";
      pill.title = "后台正在通过网络抓包记录对局";
    } else if (rs.active === "screenshot") {
      dot.className = "skland-dot warn";
      text.textContent = fallback ? "截图记录中（抓包不可用）" : "截图记录中";
      pill.title = fallback
        ? rs.fallback_reason
        : "后台正在通过截图识别记录对局。截图数据不全，记录可能有误";
    } else {
      dot.className = fallback ? "skland-dot err" : "skland-dot";
      text.textContent = fallback ? "未记录（抓包不可用）" : "未记录";
      pill.title = fallback ? rs.fallback_reason : "尚未选择数据来源，点击打开设置";
    }
  }

  async function pollRecordStatus() {
    const api = getApi();
    if (!api || !api.get_auto_record_status) return;
    let rs = null;
    try {
      rs = await api.get_auto_record_status();
    } catch (_err) {
      return;
    }
    const prev = lastRecord;
    state.recordStatus = rs;
    lastRecord = rs;
    renderRecordPill();
    if (!prev || !rs) return;
    if (rs.fallback_reason && rs.fallback_reason !== prev.fallback_reason) {
      toast(rs.fallback_reason, "err", 8000);
    }
    const fresh = rs.import_seq !== prev.import_seq || rs.db_marker !== prev.db_marker;
    if (fresh || rs.refresh_seq !== prev.refresh_seq) {
      await bootstrapFiltersAndOptions(true);
      notify("synced");
      if (fresh) toast("已记录新的对局，可在「对局」页查看", "ok", 5000);
    }
  }

  function startRecordPolling() {
    if (recordTimer) return;
    pollRecordStatus();
    recordTimer = setInterval(pollRecordStatus, 4000);
  }

  async function syncSkland(seasonId = "") {
    const api = getApi();
    if (!api || !api.sync_skland || state.syncing) return;
    state.syncing = true;
    renderSklandPill();
    notify("skland");
    try {
      const res = await api.sync_skland(seasonId || "");
      if (res && res.ok) {
        toast(
          `森空岛同步完成：共 ${res.total_records ?? 0} 局（合并 ${res.merged_local ?? 0} / 新增 ${res.standalone_saved ?? 0}）`,
          "ok"
        );
        await loadSklandStatus();
        await bootstrapFiltersAndOptions(true);
        notify("synced");
      } else {
        toast((res && res.error) || "森空岛同步失败", "err", 5000);
      }
    } catch (err) {
      toast(`同步异常：${err && err.message ? err.message : String(err)}`, "err", 5000);
    } finally {
      state.syncing = false;
      renderSklandPill();
      notify("skland");
    }
  }

  async function bootstrapFiltersAndOptions(preserveDemoFlag = false) {
    const api = getApi();
    if (!api || !api.get_overview_stats) return;
    try {
      const ov = await api.get_overview_stats("", "", "", state.filters.include_demo);
      if (ov && ov.filter_options) {
        setFilterOptions(ov.filter_options);
      }
      // If real DB has 0 matches on initial boot, automatically include demo matches so preview is never blank
      if (
        !preserveDemoFlag &&
        !state.filters.include_demo &&
        ov &&
        ov.totals &&
        ov.totals.total_matches === 0
      ) {
        const withDemo = await api.get_overview_stats("", "", "", true);
        if (withDemo && withDemo.totals && withDemo.totals.total_matches > 0) {
          state.filters.include_demo = true;
          if (withDemo.filter_options) setFilterOptions(withDemo.filter_options);
          renderFilterUI();
        }
      }
    } catch (_err) {
      // Ignore during offline preview without pywebview
    }
  }

  function setMenuOpen(open) {
    menuOpen = Boolean(open);
    const menu = el("globalFilterMenu");
    const btn = el("globalFilterBtn");
    if (menu) menu.classList.toggle("hidden", !menuOpen);
    if (btn) {
      btn.classList.toggle("open", menuOpen);
      btn.setAttribute("aria-expanded", String(menuOpen));
    }
  }

  function bindTopBar() {
    if (bound) return;
    bound = true;

    const btn = el("globalFilterBtn");
    if (btn) {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        setMenuOpen(!menuOpen);
      });
    }

    const menu = el("globalFilterMenu");
    if (menu) {
      menu.addEventListener("click", (e) => e.stopPropagation());
    }

    document.addEventListener("click", () => {
      if (menuOpen) setMenuOpen(false);
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && menuOpen) setMenuOpen(false);
    });

    const gfMode = el("gfMode");
    if (gfMode) {
      gfMode.addEventListener("click", (e) => {
        const b = e.target.closest("button[data-mode]");
        if (!b) return;
        setFilter({ mode: b.dataset.mode });
      });
    }

    const diffSel = el("gfDifficulty");
    if (diffSel) {
      diffSel.addEventListener("change", () => setFilter({ difficulty: diffSel.value }));
    }

    const stratSel = el("gfStrategy");
    if (stratSel) {
      stratSel.addEventListener("change", () => setFilter({ strategy: stratSel.value }));
    }

    const demoChk = el("gfIncludeDemo");
    if (demoChk) {
      demoChk.addEventListener("change", async () => {
        setFilter({ include_demo: demoChk.checked });
        await bootstrapFiltersAndOptions(true);
      });
    }

    const resetBtn = el("gfResetBtn");
    if (resetBtn) {
      resetBtn.addEventListener("click", () => resetFilters());
    }

    const closeBtn = el("gfCloseBtn");
    if (closeBtn) {
      closeBtn.addEventListener("click", () => setMenuOpen(false));
    }

    const chipsEl = el("activeFilterChips");
    if (chipsEl) {
      chipsEl.addEventListener("click", (e) => {
        const chip = e.target.closest("button[data-clear-key]");
        if (!chip) return;
        const key = chip.dataset.clearKey;
        if (key === "include_demo") setFilter({ include_demo: false });
        else setFilter({ [key]: "" });
      });
    }

    const syncBtn = el("sklandSyncBtn");
    if (syncBtn) {
      syncBtn.addEventListener("click", () => syncSkland());
    }
  }

  async function loadAppInfo() {
    const api = getApi();
    if (!api || !api.get_app_info) return state.appInfo;
    try {
      const info = await api.get_app_info();
      if (info && typeof info === "object") state.appInfo = { ...state.appInfo, ...info };
    } catch (_err) {
      // keep the full-build default
    }
    return state.appInfo;
  }

  function screenshotAvailable() {
    return state.appInfo.screenshot_available !== false;
  }

  async function init() {
    bindTopBar();
    renderFilterUI();
    renderSklandPill();
    await Promise.all([loadAppInfo(), loadSettings(), loadSklandStatus(), bootstrapFiltersAndOptions(false)]);
    if (
      state.settings.skland_auto_sync_on_launch &&
      state.sklandStatus &&
      state.sklandStatus.configured
    ) {
      syncSkland();
    }
    startRecordPolling();
  }

  window.SH.store = {
    state,
    screenshotAvailable,
    subscribe,
    notify,
    setFilter,
    resetFilters,
    setFilterOptions,
    loadSettings,
    updateSettings,
    saveSklandCredentials,
    clearSklandCredentials,
    loadSklandStatus,
    loadNetCaptureStatus,
    syncSkland,
    bootstrapFiltersAndOptions,
    init,
  };
})();
