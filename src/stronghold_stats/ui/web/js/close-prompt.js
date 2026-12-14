(() => {
  "use strict";

  // Asked by the backend when the window is closed and close_behavior is "ask".

  window.SH = window.SH || {};
  const { el, toast } = window.SH.core;

  function closePrompt() {
    if (el("closePrompt")) return;
    const rs = window.SH.store.state.recordStatus || {};
    const trayOk = rs.tray_available !== false;
    const overlay = document.createElement("div");
    overlay.id = "closePrompt";
    overlay.className = "settings-modal-overlay";
    overlay.innerHTML = `
      <div class="settings-modal card" role="dialog" aria-modal="true" aria-labelledby="closePromptTitle">
        <div class="settings-card-head"><h2 id="closePromptTitle">关闭复盘窗口</h2></div>
        <div class="settings-modal-body">
          <p class="close-prompt-text">
            ${trayOk ? "最小化到托盘后会继续在后台记录对局，" : "最小化后会继续在后台记录对局，"}一局结束后${
              (window.SH.store.state.settings || {}).auto_popup_after_match !== false
                ? "自动弹出窗口并跳到这一局。"
                : "可以随时打开窗口查看。"
            }直接退出则停止记录。
          </p>
          <label class="net-risk-ack">
            <input id="closePromptRemember" type="checkbox" />
            <span>记住我的选择（可在「设置」页修改）</span>
          </label>
        </div>
        <div class="settings-modal-actions">
          <button type="button" class="btn-ghost settings-btn" data-close="cancel">取消</button>
          <button type="button" class="btn-ghost settings-btn" data-close="exit">直接退出</button>
          <button type="button" class="btn-accent settings-btn" data-close="tray">${trayOk ? "最小化到托盘" : "最小化"}</button>
        </div>
      </div>
    `;
    document.body.appendChild(overlay);

    const answer = async (choice) => {
      const remember = Boolean(el("closePromptRemember")?.checked);
      overlay.remove();
      if (choice === "cancel") return;
      const api = window.SH.core.getApi();
      if (!api || !api.close_choice) return;
      try {
        await api.close_choice(choice, remember);
        if (remember) window.SH.store.loadSettings();
      } catch (err) {
        toast(err.message || String(err), "err");
      }
    };
    overlay.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-close]");
      if (btn) answer(btn.getAttribute("data-close"));
      else if (e.target === overlay) answer("cancel");
    });
    overlay.addEventListener("keydown", (e) => {
      if (e.key === "Escape") answer("cancel");
    });
    overlay.querySelector('[data-close="tray"]').focus();
  }

  window.SH.closePrompt = closePrompt;
})();
