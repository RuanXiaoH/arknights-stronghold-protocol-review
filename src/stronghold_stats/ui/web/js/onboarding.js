(() => {
  "use strict";

  // First-run setup guide: data source (network capture / screenshot fallback),
  // Skland credentials, then a summary. Re-runnable from the settings page.

  window.SH = window.SH || {};
  const { el, escapeHtml, toast } = window.SH.core;

  const STEPS = ["欢迎", "数据来源", "森空岛", "完成"];

  const SHOT_LIMITS = [
    "数据不全：截图只能读到每回合战前画面上的内容。没有 DPS 与伤害统计、开战阵容与站位、商店抢购与刷新、逐笔财务明细。",
    "记录可能有误：回合数、金钱、等级等依赖画面识别，遇到遮挡、动画、分辨率或缩放变化时可能识别错，个别回合也可能漏记。",
  ];

  const g = {
    open: false,
    step: 0,
    mode: null, // "network" | "screenshot"
    netAck: false,
    shotAck: false,
    savingCred: false,
    finishing: false,
  };

  const LITE_NOTE = "此版本（精简版）不含截图识别，需要请下载完整版。";

  function shotOk() {
    return window.SH.store.screenshotAvailable();
  }

  function netRiskItems() {
    return (window.SH.settings && window.SH.settings.NET_RISK_ITEMS) || [];
  }

  // ---------- step bodies ----------

  function renderWelcome() {
    return `
      <div class="ob-hero">
        <div class="ob-kicker">FIRST-TIME SETUP</div>
        <h1>欢迎使用卫戍协议复盘</h1>
        <p class="ob-lead">工具会在你打卫戍协议时记录每一局，结束后在这里复盘：回合走势、阵容、财务和胜率统计。</p>
      </div>
      <div class="ob-todo">
        <div class="ob-todo-item">
          <span class="ob-todo-num">01</span>
          <div><b>选择数据来源</b><span>${shotOk() ? "网络抓包（推荐）或截图识别（备用）" : "网络抓包（需要安装 Npcap）"}</span></div>
        </div>
        <div class="ob-todo-item">
          <span class="ob-todo-num">02</span>
          <div><b>连接森空岛</b><span>补全总消费、击杀、终局阵容与生涯评价，可跳过</span></div>
        </div>
      </div>
      <p class="ob-note">大约需要 2 分钟。以后可以在「设置」页重新运行本引导。</p>
    `;
  }

  function renderNetEnv() {
    const ns = window.SH.store.state.netCaptureStatus;
    let dot = "skland-dot";
    let title = "正在检测抓包环境…";
    let meta = "";
    if (ns) {
      if (!ns.npcap_installed) {
        dot = "skland-dot err";
        title = "未检测到 Npcap";
        meta = `抓包需要先安装 Npcap：<b>${escapeHtml(ns.npcap_download_url || "https://npcap.com")}</b>，按默认选项装好后点「重新检测」。` +
          (shotOk() ? "" : "<br><b>精简版只能靠抓包自动记录对局，没装 Npcap 就不会记录。</b>");
      } else if (ns.error) {
        dot = "skland-dot err";
        title = "抓包环境异常";
        meta = escapeHtml(ns.error);
      } else {
        dot = "skland-dot ok";
        title = "抓包环境就绪";
        meta = `${escapeHtml(ns.npcap_version || "Npcap")} · 可用网卡 <b class="num">${Number(ns.adapter_count || 0)}</b> · 游戏${ns.game_running ? "运行中" : "未运行"}`;
      }
    }
    const missing = ns && !ns.npcap_installed;
    return `
      <div class="ob-env">
        <div class="ob-env-main">
          <div class="skland-status-line"><span class="${dot}"></span><span class="skland-status-title">${title}</span></div>
          <div class="ob-env-meta">${meta}</div>
        </div>
        <div class="ob-env-actions">
          <button type="button" class="btn-ghost settings-btn" data-ob="recheck">重新检测</button>
          ${missing && shotOk() ? `<button type="button" class="btn-ghost settings-btn" data-ob="use-shot">改用截图识别</button>` : ""}
        </div>
      </div>
    `;
  }

  function renderSource() {
    const card = (mode, title, tag, tagCls, lines) => `
      <button type="button" class="ob-choice${g.mode === mode ? " is-selected" : ""}" data-ob-mode="${mode}" aria-pressed="${g.mode === mode}">
        <span class="ob-choice-head">
          <span class="ob-radio"></span>
          <span class="ob-choice-title">${title}</span>
          <span class="tag ${tagCls}">${tag}</span>
        </span>
        <span class="ob-choice-lines">${lines.map((t) => `<span>${t}</span>`).join("")}</span>
      </button>
    `;

    let detail = shotOk()
      ? `<p class="ob-note">选一种数据来源。以后可以在「设置」页更改。</p>`
      : `<p class="ob-note">${LITE_NOTE}</p>`;
    if (g.mode === "network") {
      detail = `
        ${renderNetEnvWrap()}
        <div class="ob-panel">
          <div class="ob-panel-title">开启抓包前请确认</div>
          <ul class="net-risk-list">${netRiskItems().map((t) => `<li>${escapeHtml(t)}</li>`).join("")}</ul>
          <label class="net-risk-ack">
            <input type="checkbox" data-ob="net-ack"${g.netAck ? " checked" : ""} />
            <span>我已阅读并了解上述风险，自愿开启网络抓包</span>
          </label>
        </div>
      `;
    } else if (g.mode === "screenshot") {
      detail = `
        <div class="ob-warn" role="note">
          <div class="ob-warn-title">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3 2 21h20L12 3z"/><path d="M12 10v5"/><path d="M12 18h.01"/></svg>
            截图识别是备用方案，数据不完整
          </div>
          <ul>${SHOT_LIMITS.map((t) => `<li>${escapeHtml(t)}</li>`).join("")}</ul>
          <p>想要完整、准确的数据，请选择网络抓包。森空岛能在赛后补全总消费、击杀与终局阵容，建议一并连接。</p>
          <label class="net-risk-ack">
            <input type="checkbox" data-ob="shot-ack"${g.shotAck ? " checked" : ""} />
            <span>我已知晓截图方案数据不全，记录可能有误</span>
          </label>
        </div>
      `;
    }

    return `
      <div class="ob-step-head">
        <h2>选择数据来源</h2>
        <p>工具通过哪种方式记录对局。</p>
      </div>
      <div class="ob-choices${shotOk() ? "" : " is-single"}">
        ${card("network", "网络抓包", "推荐", "tag-accent", [
          "读取游戏通信，数据最完整",
          "DPS、开战阵容、商店抢购、逐笔财务",
          "需要 Npcap，有账号风险（见说明）",
        ])}
        ${shotOk() ? card("screenshot", "截图识别", "备用", "tag-muted", [
          "截取游戏窗口画面识别",
          "不需要 Npcap，不读取游戏通信",
          "数据不全，记录可能有误",
        ]) : ""}
      </div>
      ${g.mode === "network" && !shotOk() ? `<p class="ob-note">${LITE_NOTE}</p>` : ""}
      ${detail}
    `;
  }

  function renderNetEnvWrap() {
    return `<div id="obNetEnv">${renderNetEnv()}</div>`;
  }

  function renderSklandState() {
    const st = window.SH.store.state.sklandStatus;
    if (st && st.configured) {
      const who = [st.nick_name, st.channel_name].filter(Boolean).map(escapeHtml).join(" · ");
      return `<div class="ob-env"><div class="ob-env-main">
        <div class="skland-status-line"><span class="skland-dot ok"></span><span class="skland-status-title">已连接${who ? ` · ${who}` : ""}</span></div>
        ${st.uid ? `<div class="ob-env-meta">UID <b class="num">${escapeHtml(st.uid)}</b></div>` : ""}
      </div></div>`;
    }
    return `<div class="ob-env"><div class="ob-env-main">
      <div class="skland-status-line"><span class="skland-dot"></span><span class="skland-status-title">尚未连接</span></div>
      <div class="ob-env-meta">不连接也能用，但没有总消费、总击杀、终局阵容和六维评价</div>
    </div></div>`;
  }

  function renderSkland() {
    return `
      <div class="ob-step-head">
        <h2>连接森空岛</h2>
        <p>赛后从森空岛拉取官方战绩，补全截图或抓包拿不到的数据。凭据只保存在本机。</p>
      </div>
      <div id="obSklandState">${renderSklandState()}</div>
      <div class="skland-cred-row ob-cred-row">
        <div class="skland-cred-input-wrap">
          <input id="obCredInput" class="skland-cred-input" type="password" autocomplete="off" spellcheck="false" placeholder="粘贴森空岛 cred" />
        </div>
        <button type="button" class="btn-accent settings-btn" data-ob="save-cred"${g.savingCred ? " disabled" : ""}>${g.savingCred ? "处理中…" : "验证并选角色"}</button>
      </div>
      <ol class="ob-howto">
        <li>用电脑浏览器打开 <b>skland.com</b> 并登录。</li>
        <li>按 <b>F12</b> 打开开发者工具，切到「控制台 / Console」。</li>
        <li>输入 <code>localStorage.getItem('SK_OAUTH_CRED_KEY')</code> 回车，复制引号里的内容。</li>
        <li>粘贴到上面的输入框，点「验证并选角色」。</li>
      </ol>
    `;
  }

  function renderDone() {
    const st = window.SH.store.state.sklandStatus;
    const ns = window.SH.store.state.netCaptureStatus;
    const rows = [];
    if (g.mode === "network") {
      const ready = ns && ns.npcap_installed && !ns.error;
      rows.push(["数据来源", "网络抓包", ready ? "ok" : "warn", ready ? "环境就绪" : "Npcap 未就绪，装好前不会抓包" + (shotOk() ? "" : "，也不会记录对局")]);
    } else if (g.mode === "screenshot") {
      rows.push(["数据来源", "截图识别", "warn", "数据不全，记录可能有误"]);
    } else {
      rows.push(["数据来源", "未选择", "warn", "可稍后在设置页选择"]);
    }
    if (st && st.configured) {
      rows.push(["森空岛", st.nick_name || "已连接", "ok", "完成后自动同步一次战绩"]);
    } else {
      rows.push(["森空岛", "未连接", "", "可稍后在设置页连接"]);
    }
    return `
      <div class="ob-step-head">
        <h2>配置完成</h2>
        <p>确认下面的选择，点「开始使用」保存。</p>
      </div>
      <div class="ob-summary">
        ${rows.map(([k, v, cls, note]) => `
          <div class="ob-summary-row">
            <span class="ob-summary-key">${k}</span>
            <span class="ob-summary-val"><span class="skland-dot ${cls}"></span>${escapeHtml(v)}</span>
            <span class="ob-summary-note">${escapeHtml(note)}</span>
          </div>`).join("")}
      </div>
    `;
  }

  // ---------- frame ----------

  function canNext() {
    if (g.step === 2 && g.savingCred) return false;
    if (g.step === 1) {
      if (g.mode === "network") return g.netAck;
      if (g.mode === "screenshot") return g.shotAck;
      return false;
    }
    return true;
  }

  function render() {
    const root = el("onboarding");
    if (!root) return;
    const body = [renderWelcome, renderSource, renderSkland, renderDone][g.step]();
    const last = g.step === STEPS.length - 1;
    let nextLabel = g.step === 0 ? "开始配置" : "下一步";
    if (g.step === 2) {
      const st = window.SH.store.state.sklandStatus;
      nextLabel = st && st.configured ? "下一步" : "跳过，下一步";
    }
    if (last) nextLabel = g.finishing ? "保存中…" : "开始使用";

    root.innerHTML = `
      <div class="ob-shell card" role="dialog" aria-modal="true" aria-label="首次配置引导">
        <div class="ob-top">
          <span class="brand-mark brand-mark-sm">卫</span>
          <ol class="ob-steps">
            ${STEPS.map((name, i) => `
              <li class="${i === g.step ? "is-active" : i < g.step ? "is-done" : ""}">
                <span class="ob-step-num">${String(i + 1).padStart(2, "0")}</span>${name}
              </li>`).join("")}
          </ol>
        </div>
        <div class="ob-body">${body}</div>
        <div class="ob-foot">
          ${last ? "<span></span>" : `<button type="button" class="ob-skip" data-ob="skip">跳过引导</button>`}
          <div class="ob-foot-right">
            ${g.step > 0 ? `<button type="button" class="btn-ghost settings-btn" data-ob="prev">上一步</button>` : ""}
            <button type="button" class="btn-accent settings-btn ob-next" data-ob="next"${canNext() && !g.finishing ? "" : " disabled"}>${nextLabel}</button>
          </div>
        </div>
      </div>
    `;
  }

  function go(step) {
    g.step = Math.max(0, Math.min(STEPS.length - 1, step));
    render();
    const body = document.querySelector("#onboarding .ob-body");
    if (body) body.scrollTop = 0;
    if (g.step === 1 && g.mode === "network") window.SH.store.loadNetCaptureStatus();
  }

  async function saveCred() {
    if (g.savingCred) return;
    const input = el("obCredInput");
    const cred = input ? input.value.trim() : "";
    if (!cred) {
      toast("请先粘贴森空岛 cred", "err");
      if (input) input.focus();
      return;
    }
    g.savingCred = true;
    const button = document.querySelector('#onboarding [data-ob="save-cred"]');
    const next = document.querySelector("#onboarding .ob-next");
    button.disabled = true;
    button.textContent = "处理中…";
    next.disabled = true;
    try {
      const res = await window.SH.store.saveSklandCredentials(cred);
      if (res === null) return;
      if (res.ok) {
        input.value = "";
        const { nick_name, channel_name, uid } = res.binding;
        toast(`同步角色已保存 · ${[nick_name, channel_name, `UID ${uid}`].filter(Boolean).join(" · ")}`, "ok");
      } else {
        toast((res && res.error) || "森空岛凭据验证失败", "err", 5000);
      }
    } finally {
      g.savingCred = false;
      button.disabled = false;
      button.textContent = "验证并选角色";
      next.disabled = !canNext();
    }
  }

  async function finish() {
    if (g.finishing) return;
    g.finishing = true;
    render();
    const store = window.SH.store;
    const patch = { onboarding_done: true };
    if (g.mode) {
      patch.capture_mode = g.mode;
      patch.network_capture_enabled = g.mode === "network";
    }
    try {
      await store.updateSettings(patch);
    } finally {
      g.finishing = false;
    }
    close();
    const st = store.state.sklandStatus;
    if (st && st.configured) store.syncSkland();
    toast("配置已保存，可在「设置」页随时修改", "ok");
  }

  async function skip() {
    await window.SH.store.updateSettings({ onboarding_done: true });
    close();
    toast("已跳过引导，可在「设置」页重新运行", "info", 4500);
  }

  function close() {
    g.open = false;
    const root = el("onboarding");
    if (root) root.remove();
    document.body.classList.remove("ob-lock");
  }

  function onClick(e) {
    if (g.savingCred) return;
    const modeBtn = e.target.closest("[data-ob-mode]");
    if (modeBtn) {
      g.mode = modeBtn.getAttribute("data-ob-mode");
      render();
      if (g.mode === "network") window.SH.store.loadNetCaptureStatus();
      return;
    }
    const act = e.target.closest("[data-ob]");
    if (!act) return;
    switch (act.getAttribute("data-ob")) {
      case "next":
        if (!canNext()) return;
        if (g.step === STEPS.length - 1) finish();
        else go(g.step + 1);
        break;
      case "prev":
        go(g.step - 1);
        break;
      case "skip":
        skip();
        break;
      case "recheck":
        window.SH.store.loadNetCaptureStatus();
        break;
      case "use-shot":
        g.mode = "screenshot";
        render();
        break;
      case "save-cred":
        saveCred();
        break;
      default:
        break;
    }
  }

  function onChange(e) {
    const kind = e.target && e.target.getAttribute("data-ob");
    if (kind === "net-ack") g.netAck = Boolean(e.target.checked);
    else if (kind === "shot-ack") g.shotAck = Boolean(e.target.checked);
    else return;
    const next = document.querySelector("#onboarding .ob-next");
    if (next) next.disabled = !canNext();
  }

  function onKey(e) {
    if (e.key === "Enter" && e.target && e.target.id === "obCredInput") {
      e.preventDefault();
      saveCred();
    }
  }

  function open() {
    if (g.open) return;
    const s = window.SH.store.state.settings || {};
    g.open = true;
    g.step = 0;
    g.mode = s.capture_mode || null;
    if (g.mode === "screenshot" && !shotOk()) g.mode = null;
    // A previous choice was already acknowledged; don't make the user tick it again.
    g.netAck = s.capture_mode === "network" && Boolean(s.network_capture_enabled);
    g.shotAck = s.capture_mode === "screenshot";
    g.savingCred = false;
    g.finishing = false;

    const root = document.createElement("div");
    root.id = "onboarding";
    root.className = "ob-overlay";
    root.addEventListener("click", onClick);
    root.addEventListener("change", onChange);
    root.addEventListener("keydown", onKey);
    document.body.appendChild(root);
    document.body.classList.add("ob-lock");
    render();
    window.SH.store.loadSklandStatus();
  }

  function init() {
    window.SH.store.subscribe((_st, ev) => {
      if (!g.open) return;
      if (ev === "netcapture") {
        const box = el("obNetEnv");
        if (box) box.innerHTML = renderNetEnv();
        else if (g.step === 3) render();
      } else if (ev === "skland") {
        const box = el("obSklandState");
        if (box) box.innerHTML = renderSklandState();
        if (g.step === 2 || g.step === 3) {
          const next = document.querySelector("#onboarding .ob-next");
          const st = window.SH.store.state.sklandStatus;
          if (next && g.step === 2) next.textContent = st && st.configured ? "下一步" : "跳过，下一步";
        }
      }
    });
  }

  function maybeOpen() {
    const s = window.SH.store.state.settings || {};
    if (!s.onboarding_done) open();
  }

  window.SH.onboarding = { init, open, maybeOpen };
})();
