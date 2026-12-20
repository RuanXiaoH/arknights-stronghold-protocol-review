(() => {
  "use strict";

  window.SH = window.SH || {};
  const { el, escapeHtml, toast, replayStagger } = window.SH.core;

  let bound = false;
  let savingCred = false;
  let clearingCred = false;
  let credVisible = false;

  const NET_RISK_ITEMS = [
    "工作方式：通过 Npcap 被动接收本机与游戏服务器之间的数据包。只接收，不发送、不修改、不注入数据，也不读写游戏内存。",
    "账号风险：解析游戏通信内容不在官方允许的范围内，可能违反《明日方舟》用户协议中有关第三方工具的条款，存在账号被处罚的可能。风险由你自行承担。",
    "本机流量：Npcap 能看到本机所有网卡的流量。本工具只保留 Arknights.exe 的连接，其他流量最多在内存里停留几秒后丢弃，不会写盘。",
    "隐私：录制文件里有同局其他玩家的昵称和账号标识，只保存在本地 data/captures 目录，请勿随意分享。",
    "稳定性：游戏版本更新可能改变数据格式，届时解析结果会不准确，需要等待工具适配。",
  ];

  function renderStatusBarHtml() {
    const st = window.SH.store.state.sklandStatus;
    const syncing = Boolean(window.SH.store.state.syncing);

    let dotCls = "skland-dot";
    let statusTitle = "未配置森空岛凭据";
    if (syncing) {
      dotCls = "skland-dot warn";
      statusTitle = "正在同步森空岛数据…";
    } else if (st && st.configured) {
      if (st.career_updated_at) {
        dotCls = "skland-dot ok";
        statusTitle = st.nick_name ? `已连接 · ${st.nick_name}` : "已连接森空岛";
      } else {
        dotCls = "skland-dot warn";
        statusTitle = st.nick_name ? `已配置 · ${st.nick_name}` : "已配置凭据（尚未同步）";
      }
    }

    const metaParts = [];
    if (st && st.uid) {
      metaParts.push(`<span>UID <b class="num">${escapeHtml(st.uid)}</b></span>`);
    }
    if (st && (st.channel_name || st.channel_master_id)) {
      metaParts.push(`<span>区服 <b>${escapeHtml(st.channel_name || st.channel_master_id)}</b></span>`);
    }
    if (st && st.cred_masked) {
      const srcText = st.source === "env" ? "环境变量" : "本地保存";
      metaParts.push(`<span>凭据 <b class="num">${escapeHtml(st.cred_masked)}</b>（${srcText}）</span>`);
    }
    if (st && st.career_updated_at) {
      metaParts.push(`<span>最近同步 <b class="num">${escapeHtml(st.career_updated_at)}</b></span>`);
    }

    const syncDisabled = syncing || !(st && st.configured);
    return `
      <div class="skland-status-left">
        <div class="skland-status-line">
          <span class="${dotCls}"></span>
          <span class="skland-status-title">${escapeHtml(statusTitle)}</span>
        </div>
        ${
          metaParts.length > 0
            ? `<div class="skland-status-meta">${metaParts.join("")}</div>`
            : `<div class="skland-status-meta"><span>同步历史战绩与生涯评价，并补齐抓包缺失的对局数据</span></div>`
        }
      </div>
      <div class="skland-status-actions">
        ${st && st.configured ? `<button type="button" id="setSklandSwitchRole" class="btn-ghost settings-btn"${savingCred || clearingCred ? " disabled" : ""}>切换角色</button>` : ""}
        <button type="button" id="setSklandSyncNow" class="btn-accent settings-btn"${syncDisabled ? " disabled" : ""}>
          ${syncing ? "同步中…" : "立即同步"}
        </button>
      </div>
    `;
  }

  function renderNetStatusHtml() {
    const ns = window.SH.store.state.netCaptureStatus;
    const enabled = Boolean((window.SH.store.state.settings || {}).network_capture_enabled);
    let dotCls = "skland-dot";
    let title = "正在检测抓包环境…";
    const meta = [];
    if (ns) {
      if (!ns.npcap_installed) {
        dotCls = "skland-dot err";
        title = "未安装 Npcap";
        meta.push(`<span>请从 <b>${escapeHtml(ns.npcap_download_url || "https://npcap.com")}</b> 下载安装后点击「重新检测」</span>`);
      } else if (ns.error) {
        dotCls = "skland-dot err";
        title = "抓包环境异常";
        meta.push(`<span>${escapeHtml(ns.error)}</span>`);
      } else {
        dotCls = "skland-dot";
        title = shotOk() ? "抓包环境就绪（未开启，当前用截图识别）" : "抓包环境就绪（未开启，不会自动记录）";
        if (enabled) {
          dotCls = "skland-dot warn";
          title = "已开启，后台录制即将开始…";
        }
        meta.push(`<span>${escapeHtml(ns.npcap_version || "Npcap")}</span>`);
        meta.push(`<span>可用网卡 <b class="num">${Number(ns.adapter_count || 0)}</b></span>`);
        meta.push(`<span>游戏进程 <b>${ns.game_running ? "运行中" : "未运行"}</b></span>`);
      }
    }
    if (ns?.recording) {
      dotCls = "skland-dot ok";
      title = ns.game_running
        ? `后台录制中 · 本局已收 ${Number(ns.packets || 0)} 包`
        : "后台录制中 · 等待游戏启动";
    }
    const bg = ns?.background || {};
    if (enabled && !ns?.recording && bg.fallback_reason) {
      dotCls = "skland-dot err";
      title = shotOk() ? "抓包无法启动，已改用截图识别" : "抓包无法启动，暂时不会自动记录";
      meta.push(`<span>${escapeHtml(bg.fallback_reason)}</span>`);
    }
    if (bg.last_import_at) {
      meta.push(`<span>上次自动导入 <b class="num">${escapeHtml(bg.last_import_at.replace("T", " ").slice(5, 16))}</b></span>`);
    }
    if (ns?.warning) meta.push(escapeHtml(ns.warning));
    return `
      <div class="skland-status-left">
        <div class="skland-status-line">
          <span class="${dotCls}"></span>
          <span class="skland-status-title">${escapeHtml(title)}</span>
        </div>
        <div class="skland-status-meta">${meta.join("")}</div>
      </div>
    `;
  }

  function refreshNetStatusOnly() {
    const ns = window.SH.store.state.netCaptureStatus;
    const files = el("netFiles");
    if (files) {
      files.replaceChildren(...(ns?.files || []).map(name => new Option(name, name)));
      el("netImport").disabled = !files.length;
    }
    const bar = el("setNetStatusBar");
    if (bar) bar.innerHTML = renderNetStatusHtml();
    const toggle = el("setNetCapture");
    if (toggle) {
      const s = window.SH.store.state.settings || {};
      const ns = window.SH.store.state.netCaptureStatus;
      toggle.checked = Boolean(s.network_capture_enabled);
      toggle.disabled = Boolean(ns && !ns.npcap_installed && !s.network_capture_enabled);
    }
  }

  function closeNetRiskDialog() {
    const node = el("netRiskDialog");
    if (node) node.remove();
  }

  function openNetRiskDialog() {
    closeNetRiskDialog();
    const overlay = document.createElement("div");
    overlay.id = "netRiskDialog";
    overlay.className = "settings-modal-overlay";
    overlay.innerHTML = `
      <div class="settings-modal card" role="dialog" aria-modal="true" aria-labelledby="netRiskTitle">
        <div class="settings-card-head">
          <h2 id="netRiskTitle">开启网络抓包前请确认</h2>
        </div>
        <div class="settings-modal-body">
          <ul class="net-risk-list">
            ${NET_RISK_ITEMS.map((t) => `<li>${escapeHtml(t)}</li>`).join("")}
          </ul>
          <label class="net-risk-ack">
            <input id="netRiskAck" type="checkbox" />
            <span>我已阅读并了解上述风险，自愿开启</span>
          </label>
        </div>
        <div class="settings-modal-actions">
          <button type="button" id="netRiskCancel" class="btn-ghost settings-btn">取消</button>
          <button type="button" id="netRiskConfirm" class="btn-accent settings-btn" disabled>开启网络抓包</button>
        </div>
      </div>
    `;
    document.body.appendChild(overlay);

    const finish = async (confirmed) => {
      closeNetRiskDialog();
      if (!confirmed) {
        refreshNetStatusOnly();
        return;
      }
      await window.SH.store.updateSettings({ network_capture_enabled: true, capture_mode: "network" });
      toast("已允许抓包，点击开始录制后生效", "ok", 5000);
      refreshNetStatusOnly();
    };

    overlay.addEventListener("change", (e) => {
      if (e.target && e.target.id === "netRiskAck") {
        const btn = el("netRiskConfirm");
        if (btn) btn.disabled = !e.target.checked;
      }
    });
    overlay.addEventListener("click", (e) => {
      if (e.target === overlay || e.target.closest("#netRiskCancel")) {
        finish(false);
      } else if (e.target.closest("#netRiskConfirm")) {
        const ack = el("netRiskAck");
        if (ack && ack.checked) finish(true);
      }
    });
    overlay.addEventListener("keydown", (e) => {
      if (e.key === "Escape") finish(false);
    });
    const cancelBtn = el("netRiskCancel");
    if (cancelBtn) cancelBtn.focus();
  }

  function shotOk() {
    return window.SH.store.screenshotAvailable();
  }

  function captureModeText(s) {
    if (s.capture_mode === "network") return "<b>网络抓包</b>";
    if (s.capture_mode === "screenshot") {
      return shotOk() ? "<b>截图识别</b>（数据不全，记录可能有误）" : "<b>未选择</b>（精简版不含截图识别）";
    }
    return "<b>未选择</b>";
  }

  function renderSettingsView() {
    const root = el("settingsRoot");
    if (!root) return;

    const s = window.SH.store.state.settings || {};
    const st = window.SH.store.state.sklandStatus || {};
    const hasFileCred = Boolean(st.has_file_cred);

    const eyeSvg = credVisible
      ? '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M17.94 17.94A10.94 10.94 0 0 1 12 20c-7 0-11-8-11-8a21.77 21.77 0 0 1 5.06-6.94"/><path d="M1 1l22 22"/><path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a21.82 21.82 0 0 1-2.16 3.19"/></svg>'
      : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>';

    root.innerHTML = `
      <div class="settings-page-head">
        <h1>设置</h1>
        <span class="settings-page-note">修改将自动保存到本地配置</span>
      </div>

      <!-- 0. 配置引导 -->
      <section class="card settings-card">
        <div class="settings-card-head">
          <h2>数据来源与配置引导</h2>
        </div>
        <div class="settings-rows">
          <div class="setting-row ob-entry-row">
            <div class="setting-info">
              <div class="setting-title">当前数据来源：<span id="setCaptureModeText">${captureModeText(s)}</span></div>
              <div class="setting-desc">${shotOk() ? "重新选择网络抓包或截图识别，并检查森空岛连接" : "重新设置网络抓包，并检查森空岛连接。此版本（精简版）不含截图识别"}</div>
            </div>
            <div class="setting-control">
              <button type="button" id="setRunOnboarding" class="btn-accent settings-btn">重新运行配置引导</button>
            </div>
          </div>
        </div>
      </section>

      <!-- 1. 界面与交互 -->
      <section class="card settings-card">
        <div class="settings-card-head">
          <h2>界面与交互</h2>
        </div>
        <div class="settings-rows">
          <div class="setting-row">
            <div class="setting-info">
              <div class="setting-title">显示鼠标悬浮效果</div>
              <div class="setting-desc">悬停在干员、盟约、装备、策略及说明图标上时弹出详情卡片</div>
            </div>
            <div class="setting-control">
              <label class="hud-switch" aria-label="显示鼠标悬浮效果">
                <input id="setHoverTooltip" type="checkbox"${s.enable_hover_tooltip !== false ? " checked" : ""} />
                <span class="hud-switch-track"></span>
              </label>
            </div>
          </div>
        </div>
      </section>

      <!-- 2. 对局监听与弹出 -->
      <section class="card settings-card">
        <div class="settings-card-head">
          <h2>窗口与自动弹出</h2>
        </div>
        <div class="settings-rows">
          <div class="setting-row">
            <div class="setting-info">
              <div class="setting-title">关闭窗口时</div>
              <div class="setting-desc">最小化到托盘后会继续在后台记录对局；直接退出则停止记录</div>
            </div>
            <div class="setting-control">
              <select id="setCloseBehavior" class="setting-select" aria-label="关闭窗口时">
                <option value="ask"${(s.close_behavior || "ask") === "ask" ? " selected" : ""}>每次询问</option>
                <option value="tray"${s.close_behavior === "tray" ? " selected" : ""}>最小化到托盘</option>
                <option value="exit"${s.close_behavior === "exit" ? " selected" : ""}>直接退出</option>
              </select>
            </div>
          </div>
          <div class="setting-row">
            <div class="setting-info">
              <div class="setting-title">一局结束后自动弹出复盘窗口</div>
              <div class="setting-desc">窗口在托盘里时，一局记录完成后自动打开窗口并跳到这一局</div>
            </div>
            <div class="setting-control">
              <label class="hud-switch" aria-label="一局结束后自动弹出复盘窗口">
                <input id="setAutoPopup" type="checkbox"${s.auto_popup_after_match !== false ? " checked" : ""} />
                <span class="hud-switch-track"></span>
              </label>
            </div>
          </div>
        </div>
      </section>

      <!-- 3. 森空岛同步设置 -->
      <section class="card settings-card">
        <div class="settings-card-head">
          <h2>森空岛同步设置</h2>
        </div>

        <div id="setSklandStatusBar" class="skland-status-bar">
          ${renderStatusBarHtml()}
        </div>

        <div class="skland-cred-block">
          <div class="setting-info">
            <div class="setting-title">森空岛凭据（cred）</div>
            <div class="setting-desc">确认角色后将凭据和所选角色保存在本机。手动和自动同步都使用这个角色。</div>
          </div>
          <div class="skland-cred-row">
            <div class="skland-cred-input-wrap">
              <input
                id="setSklandCredInput"
                class="skland-cred-input"
                type="${credVisible ? "text" : "password"}"
                autocomplete="off"
                spellcheck="false"
                placeholder="${st.configured ? "输入新的 cred 以覆盖当前本地凭据" : "粘贴森空岛 cred 凭证"}"
              />
              <button type="button" id="setSklandCredEye" class="cred-eye-btn" aria-label="切换显示凭据">
                ${eyeSvg}
              </button>
            </div>
            <button type="button" id="setSklandSaveCred" class="btn-accent settings-btn"${savingCred ? " disabled" : ""}>
              ${savingCred ? "处理中…" : "验证并选角色"}
            </button>
            <button type="button" id="setSklandClearCred" class="btn-danger-ghost"${!hasFileCred || clearingCred ? " disabled" : ""}>
              ${clearingCred ? "清除中…" : "清除凭据"}
            </button>
          </div>
          <div class="skland-cred-help">
            <details>
              <summary>如何获取森空岛 cred？</summary>
              <p>
                在浏览器登录森空岛网页版后打开开发者工具（F12），在控制台执行
                <code>localStorage.getItem('SK_OAUTH_CRED_KEY')</code>
                （或在网络请求的请求头中复制 <code>cred</code> 字段值），粘贴到上方输入框并点击「验证并选角色」。
              </p>
            </details>
          </div>
        </div>

        <div class="settings-rows">
          <div class="setting-row">
            <div class="setting-info">
              <div class="setting-title">对局结束后自动同步森空岛</div>
              <div class="setting-desc">实机监听结算入库后，自动拉取森空岛总消费、总击杀、最终阵容与最终叠层</div>
            </div>
            <div class="setting-control">
              <label class="hud-switch" aria-label="对局结束后自动同步森空岛">
                <input id="setSklandAutoAfter" type="checkbox"${s.skland_auto_sync_after_match !== false ? " checked" : ""} />
                <span class="hud-switch-track"></span>
              </label>
            </div>
          </div>

          <div class="setting-row${s.skland_auto_sync_after_match === false ? " is-disabled" : ""}" id="setSklandWaitRow">
            <div class="setting-info">
              <div class="setting-title">结算后等待同步时间</div>
              <div class="setting-desc">对局结束后等待服务器落盘战绩的缓冲时间（0–60 秒，默认 8 秒）</div>
            </div>
            <div class="setting-control">
              <div class="setting-num-wrap">
                <input
                  id="setSklandWaitSec"
                  class="setting-input setting-input-num"
                  type="number"
                  min="0"
                  max="60"
                  step="1"
                  value="${Number(s.skland_sync_wait_sec ?? 8)}"
                  ${s.skland_auto_sync_after_match === false ? "disabled" : ""}
                />
                <span class="setting-unit">秒</span>
              </div>
            </div>
          </div>

          <div class="setting-row">
            <div class="setting-info">
              <div class="setting-title">打开复盘窗口时自动同步</div>
              <div class="setting-desc">启动窗口且已配置凭据时，自动在后台同步一次最新战绩与生涯数据</div>
            </div>
            <div class="setting-control">
              <label class="hud-switch" aria-label="打开复盘窗口时自动同步">
                <input id="setSklandAutoLaunch" type="checkbox"${s.skland_auto_sync_on_launch ? " checked" : ""} />
                <span class="hud-switch-track"></span>
              </label>
            </div>
          </div>
        </div>
      </section>

      <!-- 4. 网络抓包（实验性） -->
      <section class="card settings-card">
        <div class="settings-card-head">
          <h2>网络抓包（实验性）</h2>
          <span class="tag tag-warn">有账号风险</span>
        </div>

        <div id="setNetStatusBar" class="skland-status-bar">
          ${renderNetStatusHtml()}
        </div>

        <div class="settings-rows">
          <div class="setting-row">
            <div class="setting-info">
              <div class="setting-title">启用网络抓包数据源</div>
              <div class="setting-desc">
                开启后，复盘窗口打开期间会自动在后台录制，每局结算后自动导入，不需要手动操作。${shotOk() ? "关闭后改用截图识别（数据不全，记录可能有误）。" : "精简版不含截图识别，关闭后不会再自动记录对局。"}
              </div>
            </div>
            <div class="setting-control">
              <label class="hud-switch" aria-label="启用网络抓包数据源">
                <input id="setNetCapture" type="checkbox"${s.network_capture_enabled ? " checked" : ""} />
                <span class="hud-switch-track"></span>
              </label>
            </div>
          </div>
          <div class="setting-row">
            <div class="setting-info">
              <div class="setting-title">导入已有录制</div>
              <div class="setting-desc">一般用不到：自动导入失败时，可以从 data/captures 里选一个以前的录制手动重新导入。</div>
            </div>
            <div class="setting-control">
              <select id="netFiles" aria-label="本地录制文件"></select>
              <button type="button" id="netImport" class="btn-ghost settings-btn" disabled>导入</button>
            </div>
          </div>
        </div>
      </section>
    `;
  }

  function refreshStatusBarOnly() {
    const bar = el("setSklandStatusBar");
    if (bar) bar.innerHTML = renderStatusBarHtml();
    const clearBtn = el("setSklandClearCred");
    const st = window.SH.store.state.sklandStatus || {};
    if (clearBtn) {
      clearBtn.disabled = !st.has_file_cred || clearingCred || savingCred;
    }
  }

  function syncFormFromStore() {
    const s = window.SH.store.state.settings || {};
    const hoverEl = el("setHoverTooltip");
    if (hoverEl) hoverEl.checked = s.enable_hover_tooltip !== false;
    const popupEl = el("setAutoPopup");
    if (popupEl) popupEl.checked = s.auto_popup_after_match !== false;
    const closeEl = el("setCloseBehavior");
    if (closeEl) closeEl.value = s.close_behavior || "ask";
    const autoAfterEl = el("setSklandAutoAfter");
    if (autoAfterEl) autoAfterEl.checked = s.skland_auto_sync_after_match !== false;
    const waitEl = el("setSklandWaitSec");
    const waitRow = el("setSklandWaitRow");
    if (waitEl && document.activeElement !== waitEl) {
      waitEl.value = String(Number(s.skland_sync_wait_sec ?? 8));
    }
    if (waitEl) waitEl.disabled = s.skland_auto_sync_after_match === false;
    if (waitRow) waitRow.classList.toggle("is-disabled", s.skland_auto_sync_after_match === false);
    const launchEl = el("setSklandAutoLaunch");
    if (launchEl) launchEl.checked = Boolean(s.skland_auto_sync_on_launch);
    const modeText = el("setCaptureModeText");
    if (modeText) modeText.innerHTML = captureModeText(s);
    refreshNetStatusOnly();
  }

  async function handleSaveCred(useSaved = false) {
    if (savingCred || clearingCred) return;
    const input = el("setSklandCredInput");
    const cred = useSaved ? "" : (input ? input.value.trim() : "");
    if (!useSaved && !cred) {
      toast("请先输入森空岛 cred 凭证", "err");
      if (input) input.focus();
      return;
    }
    savingCred = true;
    refreshStatusBarOnly();
    const saveBtn = el("setSklandSaveCred");
    if (saveBtn) {
      saveBtn.disabled = true;
      saveBtn.textContent = "处理中…";
    }
    try {
      const res = await window.SH.store.saveSklandCredentials(cred);
      if (res === null) return;
      if (res.ok) {
        if (input && !useSaved) input.value = "";
        const { nick_name, channel_name, uid } = res.binding;
        toast(`同步角色已保存 · ${[nick_name, channel_name, `UID ${uid}`].filter(Boolean).join(" · ")}`, "ok");
        window.SH.store.notify("synced");
      } else {
        toast((res && res.error) || "森空岛凭据验证失败", "err", 5000);
      }
    } finally {
      savingCred = false;
      if (saveBtn) {
        saveBtn.disabled = false;
        saveBtn.textContent = "验证并选角色";
      }
      refreshStatusBarOnly();
    }
  }

  async function handleClearCred() {
    if (clearingCred || savingCred) return;
    clearingCred = true;
    refreshStatusBarOnly();
    const clearBtn = el("setSklandClearCred");
    if (clearBtn) {
      clearBtn.disabled = true;
      clearBtn.textContent = "清除中…";
    }
    try {
      const res = await window.SH.store.clearSklandCredentials();
      if (res && res.ok) {
        toast("已清除本地保存的森空岛凭据", "ok");
        refreshStatusBarOnly();
      } else {
        toast((res && res.error) || "清除凭据失败", "err");
      }
    } finally {
      clearingCred = false;
      if (clearBtn) clearBtn.textContent = "清除凭据";
      refreshStatusBarOnly();
    }
  }

  function bindEvents() {
    if (bound) return;
    bound = true;

    const root = el("settingsRoot");
    if (root) {
      root.addEventListener("change", (e) => {
        const target = e.target;
        if (!target || !target.id) return;

        if (target.id === "setHoverTooltip") {
          window.SH.store.updateSettings({ enable_hover_tooltip: Boolean(target.checked) });
          return;
        }
        if (target.id === "setCloseBehavior") {
          window.SH.store.updateSettings({ close_behavior: String(target.value || "ask") });
          return;
        }
        if (target.id === "setAutoPopup") {
          window.SH.store.updateSettings({ auto_popup_after_match: Boolean(target.checked) });
          return;
        }
        if (target.id === "setSklandAutoAfter") {
          window.SH.store.updateSettings({ skland_auto_sync_after_match: Boolean(target.checked) });
          return;
        }
        if (target.id === "setSklandAutoLaunch") {
          window.SH.store.updateSettings({ skland_auto_sync_on_launch: Boolean(target.checked) });
          return;
        }
        if (target.id === "setNetCapture") {
          if (target.checked) {
            target.checked = false; // only the risk dialog may turn it on
            openNetRiskDialog();
          } else {
            window.SH.store
              .updateSettings({ network_capture_enabled: false, capture_mode: shotOk() ? "screenshot" : "" })
              .then(() => window.SH.store.loadNetCaptureStatus());
            toast(shotOk() ? "已关闭网络抓包，改用截图识别（数据不全，记录可能有误）"
                           : "已关闭网络抓包，精简版不会再自动记录对局", "ok", 5000);
          }
          return;
        }
        if (target.id === "setSklandWaitSec") {
          const raw = parseInt(target.value, 10);
          const clamped = Number.isFinite(raw) ? Math.max(0, Math.min(60, raw)) : 8;
          target.value = String(clamped);
          window.SH.store.updateSettings({ skland_sync_wait_sec: clamped });
        }
      });

      root.addEventListener("keydown", (e) => {
        if (e.key !== "Enter") return;
        if (e.target && e.target.id === "setSklandCredInput") {
          e.preventDefault();
          handleSaveCred();
        } else if (e.target && e.target.id === "setSklandWaitSec") {
          e.target.blur();
        }
      });

      root.addEventListener("click", async (e) => {
        if (e.target.closest("#netImport")) {
          const store = window.SH.store;
          el("netImport").disabled = true;
          try {
            const res = await window.SH.core.getApi().network_action("import", el("netFiles").value);
            if (!res.ids.length) toast("未识别到对局，请检查录制是否包含开局", "err");
            else {
              await store.bootstrapFiltersAndOptions(true);
              store.notify("synced");
              toast(`已导入 ${res.ids.length} 局，正在打开最近一局`, "ok");
              location.hash = "#/matches/" + encodeURIComponent(res.ids.at(-1));
            }
          } catch (err) {
            toast(err.message || String(err), "err", 6000);
          } finally {
            await store.loadNetCaptureStatus();
          }
          return;
        }
        if (e.target.closest("#setRunOnboarding")) {
          if (window.SH.onboarding) window.SH.onboarding.open();
          return;
        }
        if (e.target.closest("#setSklandSyncNow")) {
          window.SH.store.syncSkland();
          return;
        }
        if (e.target.closest("#setSklandSaveCred")) {
          handleSaveCred();
          return;
        }
        if (e.target.closest("#setSklandSwitchRole")) {
          handleSaveCred(true);
          return;
        }
        if (e.target.closest("#setSklandClearCred")) {
          handleClearCred();
          return;
        }
        const eyeBtn = e.target.closest("#setSklandCredEye");
        if (eyeBtn) {
          credVisible = !credVisible;
          const input = el("setSklandCredInput");
          if (input) input.type = credVisible ? "text" : "password";
          eyeBtn.innerHTML = credVisible
            ? '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M17.94 17.94A10.94 10.94 0 0 1 12 20c-7 0-11-8-11-8a21.77 21.77 0 0 1 5.06-6.94"/><path d="M1 1l22 22"/><path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a21.82 21.82 0 0 1-2.16 3.19"/></svg>'
            : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>';
        }
      });
    }

    window.SH.store.subscribe((_st, ev) => {
      if (window.SH.router.current().view !== "settings") return;
      if (ev === "skland" || ev === "synced") {
        refreshStatusBarOnly();
      } else if (ev === "netcapture") {
        refreshNetStatusOnly();
      } else if (ev === "settings") {
        syncFormFromStore();
      }
    });
  }

  // Keep the capture card live while the settings page is open.
  let netTimer = null;
  function pollNetWhileVisible() {
    if (netTimer) return;
    netTimer = setInterval(() => {
      if (window.SH.router.current().view !== "settings") {
        clearInterval(netTimer);
        netTimer = null;
        return;
      }
      window.SH.store.loadNetCaptureStatus();
    }, 3000);
  }

  async function onEnter() {
    await Promise.all([
      window.SH.store.loadSettings(),
      window.SH.store.loadSklandStatus(),
    ]);
    renderSettingsView();
    replayStagger(el("settingsRoot"));
    window.SH.store.loadNetCaptureStatus();
    pollNetWhileVisible();
  }

  function init() {
    bindEvents();
  }

  window.SH.settings = {
    init,
    onEnter,
    NET_RISK_ITEMS,
  };
})();
