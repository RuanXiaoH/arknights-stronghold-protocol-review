(() => {
  "use strict";

  window.SH = window.SH || {};
  window.GAME_ASSETS = window.GAME_ASSETS || {};

  function cssVar(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  const COLORS = {};
  const FONTS = {
    num: "",
    cn: "",
    label: "",
  };

  function syncThemeTokens() {
    Object.assign(COLORS, {
      bg: cssVar("--bg"),
      sidebar: cssVar("--sidebar"),
      surface: cssVar("--surface"),
      surface2: cssVar("--surface-2"),
      surface3: cssVar("--surface-3"),
      text: cssVar("--text"),
      text2: cssVar("--text-2"),
      muted: cssVar("--muted"),
      line: cssVar("--line"),
      lineStrong: cssVar("--line-strong"),
      grid: cssVar("--line"),
      axis: cssVar("--line-strong"),
      accent: cssVar("--accent"),
      accentDim: cssVar("--accent-dim"),
      accentInk: cssVar("--accent-ink"),
      rhodes: cssVar("--rhodes"),
      gold: cssVar("--gold"),
      base: cssVar("--base"),
      tier: cssVar("--tier"),
      cover: cssVar("--cover"),
      leak: cssVar("--leak"),
      loss: cssVar("--loss"),
      refresh: cssVar("--refresh"),
      equip: cssVar("--equip"),
      other: cssVar("--other"),
      waste: cssVar("--waste"),
      win: cssVar("--win"),
    });
    FONTS.num = cssVar("--num-font");
    FONTS.cn = cssVar("--font-cn");
    FONTS.label = cssVar("--label-font");
  }

  syncThemeTokens();

  const ICONS = {
    shield: '<svg viewBox="0 0 24 24"><path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/></svg>',
    hand: '<svg viewBox="0 0 24 24"><path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/></svg>',
    coin: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M12 8v8M9.5 10h4a1.5 1.5 0 0 1 0 3h-3a1.5 1.5 0 0 0 0 3h4"/></svg>',
    up: '<svg viewBox="0 0 24 24"><path d="m6 15 6-6 6 6"/><path d="M6 20h12"/></svg>',
    gauge: '<svg viewBox="0 0 24 24"><path d="M4 18a8 8 0 1 1 16 0"/><path d="m12 18 4-6"/></svg>',
    refresh: '<svg viewBox="0 0 24 24"><path d="M20 11a8 8 0 0 0-14.5-4.5L4 8"/><path d="M4 4v4h4"/><path d="M4 13a8 8 0 0 0 14.5 4.5L20 16"/><path d="M20 20v-4h-4"/></svg>',
    check: '<svg viewBox="0 0 24 24" width="12" height="12"><path d="m5 12 5 5 9-10"/></svg>',
    sync: '<svg viewBox="0 0 24 24"><path d="M21 12a9 9 0 0 0-15.5-6.3L3 8"/><path d="M3 3v5h5"/><path d="M3 12a9 9 0 0 0 15.5 6.3L21 16"/><path d="M21 21v-5h-5"/></svg>',
    chevronDown: '<svg viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg>',
  };

  const el = (id) => document.getElementById(id);

  function getApi() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  const pct = (part, total) => (total > 0 ? Math.round((part / total) * 100) : 0);
  const modeShort = (m) => (m === "coop" ? "联机" : "单人");
  const modeLong = (m) => (m === "coop" ? "联机" : "单人");
  const resultLabel = (r) => (r === "win" ? "通关" : r === "loss" ? "失败" : "进行中");

  function rateColor(rate, sampleCount = 999) {
    if (sampleCount < 3) return COLORS.muted;
    if (rate >= 0.65) return COLORS.accent;
    if (rate >= 0.55) return COLORS.win;
    if (rate >= 0.45) return COLORS.text;
    if (rate >= 0.35) return COLORS.text2;
    return COLORS.loss;
  }

  function formatDuration(sec) {
    const s = Math.max(0, Math.round(Number(sec) || 0));
    if (s <= 0) return "—";
    const mins = Math.floor(s / 60);
    const rem = s % 60;
    return `${mins}:${String(rem).padStart(2, "0")}`;
  }

  function formatPercent(rate, digits = 1) {
    const n = Number(rate);
    if (!Number.isFinite(n)) return "0%";
    const val = n * 100;
    return `${digits === 0 ? Math.round(val) : val.toFixed(digits)}%`;
  }

  /* ============================================================
   * Game rich-text parser (Spec v2 2.4 + v2.1 B5)
   * ============================================================ */
  const SAFE_HEX_RE = /^#[0-9a-fA-F]{3,8}$/;

  function resolveRichTag(tagName) {
    const key = String(tagName || "").trim();
    const lower = key.toLowerCase();
    const richMap = (window.GAME_ASSETS && window.GAME_ASSETS.richText) || {};
    const mapped = richMap[key] || richMap[lower];
    if (typeof mapped === "string" && SAFE_HEX_RE.test(mapped.trim())) {
      return { color: mapped.trim(), cls: "rt-dyn" };
    }
    if (lower === "ba.vup") return { color: "", cls: "rt-vup" };
    if (lower === "autochess.dgreen") return { color: "", cls: "rt-green" };
    if (lower === "autochess.gray") return { color: "", cls: "rt-gray" };
    return { color: "", cls: "" };
  }

  function parseRichText(raw) {
    if (!raw) return "";
    const normalized = String(raw).replaceAll("\\n", "\n");
    const lines = normalized.split("\n");

    return lines
      .map((line) => {
        const lineTags = [];
        const tokenized = line
          .replace(/<\/>/g, "\u0001END\u0002")
          .replace(/<[@$]([^>]+)>/g, (_m, tagName) => {
            const idx = lineTags.length;
            lineTags.push(resolveRichTag(tagName));
            return `\u0001TAG:${idx}\u0002`;
          });

        const renderTokens = (segment) => {
          const escaped = escapeHtml(segment);
          let openCount = 0;
          let out = escaped.replace(/\u0001(TAG:\d+|END)\u0002/g, (_m, tok) => {
            if (tok === "END") {
              if (openCount > 0) {
                openCount--;
                return "</span>";
              }
              return "";
            }
            openCount++;
            const idx = Number(tok.slice(4));
            const info = lineTags[idx] || { color: "", cls: "" };
            if (info.color) {
              return `<span class="rt-dyn" style="color:${info.color}">`;
            }
            if (info.cls) {
              return `<span class="${info.cls}">`;
            }
            return "<span>";
          });
          while (openCount > 0) {
            out += "</span>";
            openCount--;
          }
          return out;
        };

        const condMatch = tokenized.match(/^<([^<>]+)>(.*)$/);
        if (condMatch) {
          const condHtml = renderTokens(condMatch[1]);
          const bodyHtml = renderTokens(condMatch[2]);
          return `<div class="rt-line"><div class="rt-cond">${condHtml}</div>${bodyHtml ? `<div class="rt-body">${bodyHtml}</div>` : ""}</div>`;
        }
        return `<div class="rt-line">${renderTokens(tokenized)}</div>`;
      })
      .join("");
  }

  /* ============================================================
   * Game assets & <GameIcon> helper (Spec 2.4 & 3)
   * ============================================================ */
  function getAssets() {
    return window.GAME_ASSETS || {};
  }

  function lookupAsset(kind, key, opts = {}) {
    const assets = getAssets();
    const k = String(key || "").trim();
    if (kind === "char") {
      const chars = assets.chars || {};
      const byName = assets.charByName || {};
      const meta =
        (k && chars[k]) ||
        (k && byName[k] && chars[byName[k]]) ||
        (opts.name && byName[opts.name] && chars[byName[opts.name]]) ||
        null;
      const displayName = opts.name || (meta && meta.name) || k || "?";
      const local = meta ? meta.avatar || "" : "";
      const remote = opts.remote || (meta ? meta.remote || "" : "");
      const shopLevel = Number(opts.shopLevel || (meta ? meta.shopLevel : 0) || 0);
      return { meta, displayName, local, remote, shopLevel };
    }
    if (kind === "bond") {
      const bonds = assets.bonds || {};
      const meta = (k && bonds[k]) || null;
      const displayName = opts.name || k || "?";
      return {
        meta,
        displayName,
        local: meta ? meta.icon || "" : "",
        remote: opts.remote || (meta ? meta.remote || "" : ""),
        effect: meta ? meta.effect || "" : "",
      };
    }
    if (kind === "strategy") {
      const strategies = assets.strategies || {};
      let meta = (k && strategies[k]) || null;
      let resolvedStrategyName = meta ? k : "";
      if (!meta) {
        const rawCandidates = [
          String(opts.initiator || "").trim(),
          k,
          k.replace(/[（(].*?[）)]/g, "").trim(),
        ].filter(Boolean);
        for (const cand of rawCandidates) {
          if (strategies[cand]) {
            meta = strategies[cand];
            resolvedStrategyName = cand;
            break;
          }
          for (const [sName, sMeta] of Object.entries(strategies)) {
            if (sMeta && sMeta.initiator === cand) {
              meta = sMeta;
              resolvedStrategyName = sName;
              break;
            }
          }
          if (meta) break;
        }
      }
      const displayName = opts.name || resolvedStrategyName || k || "?";
      const initiatorName = opts.initiator || (meta ? meta.initiator || "" : "");
      let initiatorLocal = meta ? meta.initiatorIcon || "" : "";
      let initiatorRemote = meta ? meta.initiatorRemote || "" : "";
      if (!initiatorLocal && initiatorName) {
        const charHit = lookupAsset("char", initiatorName, { name: initiatorName });
        initiatorLocal = charHit.local;
        initiatorRemote = initiatorRemote || charHit.remote;
      }
      let local = meta ? meta.icon || "" : "";
      let remote = opts.remote || (meta ? meta.remote || "" : "");
      if (!local && !remote && (initiatorLocal || initiatorRemote)) {
        local = initiatorLocal;
        remote = initiatorRemote;
      }
      return {
        meta,
        displayName,
        local,
        remote,
        initiatorName,
        initiatorLocal,
        initiatorRemote,
        effect: meta ? meta.effect || "" : "",
        hp: meta ? meta.hp || 0 : 0,
      };
    }
    if (kind === "item") {
      const items = assets.items || {};
      const meta = (k && items[k]) || null;
      const displayName = opts.name || k || "?";
      return {
        meta,
        displayName,
        local: meta ? meta.icon || "" : "",
        remote: opts.remote || (meta ? meta.remote || "" : ""),
        effect: opts.effect || (meta ? meta.effect || "" : ""),
        shopLevel: Number(opts.shopLevel || (meta ? meta.shopLevel : 0) || 0),
      };
    }
    if (kind === "boss") {
      const base = k.replace(/（[^）]*）$/, "").trim();
      const meta = (assets.bosses || {})[base] || null;
      return {
        meta,
        displayName: opts.name || base || "?",
        local: meta ? meta.icon || "" : "",
        remote: meta ? meta.remote || "" : "",
      };
    }
    return { meta: null, displayName: opts.name || k || "?", local: "", remote: "" };
  }

  function handleImgError(img) {
    if (!img) return;
    const remote = img.dataset.fallbackRemote;
    if (remote) {
      delete img.dataset.fallbackRemote;
      img.src = remote;
      return;
    }
    img.classList.add("hidden");
    const parent = img.parentElement;
    if (parent) {
      const fb = parent.querySelector(".gi-fallback");
      if (fb) fb.classList.remove("hidden");
    }
  }

  function _imgTag(local, remote, alt, extraCls = "") {
    const primary = local || remote;
    const fallbackAttr =
      local && remote && local !== remote
        ? ` data-fallback-remote="${escapeHtml(remote)}"`
        : "";
    const ch = escapeHtml((alt || "?").trim().slice(0, 1) || "?");
    if (!primary) {
      return `<span class="gi-fallback${extraCls ? ` ${extraCls}` : ""}">${ch}</span>`;
    }
    return (
      `<img class="gi-img${extraCls ? ` ${extraCls}` : ""}" src="${escapeHtml(primary)}" alt="${escapeHtml(alt)}" loading="lazy"${fallbackAttr} onerror="window.SH.core.handleImgError(this)" />` +
      `<span class="gi-fallback hidden${extraCls ? ` ${extraCls}` : ""}">${ch}</span>`
    );
  }

  function strategyLabel(strategyName, initiatorName = "") {
    const init = String(initiatorName || "").trim();
    if (init) return init;
    const s = String(strategyName || "").trim();
    if (!s) return "未识别策略";
    const info = lookupAsset("strategy", s);
    if (info && info.initiatorName) return info.initiatorName;
    return s;
  }

  function gameIcon(kind, key, size = 36, opts = {}) {
    const info = lookupAsset(kind, key, opts);
    const sz = Math.max(16, Number(size) || 36);
    const tipAttrs =
      opts.tooltip === false
        ? ""
        : ` data-tip-kind="${escapeHtml(kind)}" data-tip-key="${escapeHtml(key || info.displayName)}"`;
    const extraCls = opts.className ? ` ${opts.className}` : "";

    if (kind === "char") {
      const bannedCls = opts.banned ? " is-banned" : "";
      const upgradedCls = opts.upgraded ? " is-upgraded" : "";
      const slashHtml = opts.banned ? '<span class="gi-ban-slash" aria-hidden="true"></span>' : "";
      return `
        <span class="gi gi-char${bannedCls}${upgradedCls}${extraCls}" style="--gi-size:${sz}px"${tipAttrs}>
          ${_imgTag(info.local, info.remote, info.displayName)}
          ${slashHtml}
        </span>`;
    }

    if (kind === "boss") {
      return `<span class="gi gi-boss${extraCls}" style="--gi-size:${sz}px">${_imgTag(info.local, info.remote, info.displayName)}</span>`;
    }

    if (kind === "bond") {
      const inactiveCls = opts.active === false ? " is-inactive" : "";
      const bannedCls = opts.banned ? " is-banned" : "";
      const hasStack = opts.stack != null && opts.stack !== "";
      const stackCls = hasStack ? " has-stack" : "";
      const stackHtml = hasStack
        ? `<span class="gi-stack num">${escapeHtml(opts.stack)}</span>`
        : "";
      const slashHtml = opts.banned ? '<span class="gi-ban-slash" aria-hidden="true"></span>' : "";
      return `
        <span class="gi gi-bond${inactiveCls}${bannedCls}${stackCls}${extraCls}" style="--gi-size:${sz}px"${tipAttrs}>
          <span class="gi-bond-media">${_imgTag(info.local, info.remote, info.displayName)}${slashHtml}</span>
          ${stackHtml}
        </span>`;
    }

    if (kind === "strategy") {
      const altName = info.initiatorName || info.displayName;
      return `
        <span class="gi gi-strategy${extraCls}" style="--gi-size:${sz}px"${tipAttrs}>
          <span class="gi-strategy-main">${_imgTag(info.local, info.remote, altName)}</span>
        </span>`;
    }

    if (kind === "item") {
      const customTip =
        opts.effect && !info.meta
          ? ` data-tip-title="${escapeHtml(info.displayName)}" data-tip-rich="${escapeHtml(opts.effect)}"`
          : tipAttrs;
      return `
        <span class="gi gi-item${extraCls}" style="--gi-size:${sz}px"${customTip}>
          ${_imgTag(info.local, info.remote, info.displayName)}
        </span>`;
    }

    return `<span class="gi${extraCls}" style="--gi-size:${sz}px">${_imgTag(info.local, info.remote, info.displayName)}</span>`;
  }

  /* ============================================================
   * Unified floating tooltip #tip (Spec 2.4)
   * ============================================================ */
  let tipBound = false;

  function buildAssetTooltipHtml(kind, key) {
    const info = lookupAsset(kind, key);
    if (kind === "bond") {
      if (!info.meta && !info.displayName) return "";
      const sub = info.meta && info.meta.activeCount ? `激活需求 ${info.meta.activeCount} 人` : "";
      const body = info.effect ? parseRichText(info.effect) : '<div class="rt-gray">暂无效果说明</div>';
      return `<div class="tip-head"><b>${escapeHtml(info.displayName)}</b>${sub ? `<span class="tip-sub">${escapeHtml(sub)}</span>` : ""}</div><div class="tip-body">${body}</div>`;
    }
    if (kind === "strategy") {
      const title = info.initiatorName || info.displayName;
      const sub = info.hp ? `初始生命 ${info.hp}` : "";
      const body = info.effect ? parseRichText(info.effect) : '<div class="rt-gray">暂无策略效果说明</div>';
      return `<div class="tip-head"><b>${escapeHtml(title)}</b>${sub ? `<span class="tip-sub">${escapeHtml(sub)}</span>` : ""}</div><div class="tip-body">${body}</div>`;
    }
    if (kind === "item") {
      const sub = info.shopLevel ? `${info.shopLevel} 阶装备` : "";
      const body = info.effect ? parseRichText(info.effect) : '<div class="rt-gray">暂无装备效果说明</div>';
      return `<div class="tip-head"><b>${escapeHtml(info.displayName)}</b>${sub ? `<span class="tip-sub">${escapeHtml(sub)}</span>` : ""}</div><div class="tip-body">${body}</div>`;
    }
    if (kind === "char") {
      const sub = info.shopLevel ? `${info.shopLevel} 阶干员` : "";
      return `<div class="tip-head"><b>${escapeHtml(info.displayName)}</b>${sub ? `<span class="tip-sub">${escapeHtml(sub)}</span>` : ""}</div>`;
    }
    return "";
  }

  function positionTip(tipEl, clientX, clientY) {
    const pad = 12;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const rect = tipEl.getBoundingClientRect();
    let left = clientX + 14;
    let top = clientY + 14;
    if (left + rect.width + pad > vw) {
      left = Math.max(pad, clientX - rect.width - 14);
    }
    if (top + rect.height + pad > vh) {
      top = Math.max(pad, clientY - rect.height - 14);
    }
    tipEl.style.left = `${Math.round(left)}px`;
    tipEl.style.top = `${Math.round(top)}px`;
  }

  let tipEnabled = true;

  const tooltip = {
    isEnabled() {
      return tipEnabled;
    },
    setEnabled(flag) {
      tipEnabled = Boolean(flag);
      if (!tipEnabled) {
        tooltip.hide();
      }
      if (document.body) {
        document.body.classList.toggle("hover-tips-off", !tipEnabled);
      }
    },
    show(html, evt) {
      if (!tipEnabled) return;
      const tipEl = el("tip");
      if (!tipEl || !html) return;
      tipEl.innerHTML = html;
      tipEl.classList.remove("hidden");
      if (evt) positionTip(tipEl, evt.clientX, evt.clientY);
    },
    move(evt) {
      if (!tipEnabled) return;
      const tipEl = el("tip");
      if (!tipEl || tipEl.classList.contains("hidden") || !evt) return;
      positionTip(tipEl, evt.clientX, evt.clientY);
    },
    hide() {
      const tipEl = el("tip");
      if (tipEl) tipEl.classList.add("hidden");
    },
    init() {
      if (tipBound) return;
      tipBound = true;
      let activeTarget = null;

      document.addEventListener("mouseover", (e) => {
        if (!tipEnabled) {
          if (activeTarget) {
            activeTarget = null;
            tooltip.hide();
          }
          return;
        }
        const target = e.target.closest("[data-tip-html],[data-tip-rich],[data-tip-kind]");
        if (!target) {
          if (activeTarget) {
            activeTarget = null;
            tooltip.hide();
          }
          return;
        }
        if (target === activeTarget) return;
        activeTarget = target;

        let html = "";
        if (target.dataset.tipHtml) {
          html = target.dataset.tipHtml;
        } else if (target.dataset.tipRich) {
          const t = target.dataset.tipTitle || "";
          const sub = target.dataset.tipSub || "";
          html =
            (t
              ? `<div class="tip-head"><b>${escapeHtml(t)}</b>${sub ? `<span class="tip-sub">${escapeHtml(sub)}</span>` : ""}</div>`
              : "") + `<div class="tip-body">${parseRichText(target.dataset.tipRich)}</div>`;
        } else if (target.dataset.tipKind) {
          html = buildAssetTooltipHtml(target.dataset.tipKind, target.dataset.tipKey || "");
          if (target.dataset.tipExtra) {
            html += `<div class="tip-extra">${target.dataset.tipExtra}</div>`;
          }
        }
        if (html) tooltip.show(html, e);
        else tooltip.hide();
      });

      document.addEventListener("mousemove", (e) => {
        if (activeTarget) tooltip.move(e);
      });

      document.addEventListener("mouseout", (e) => {
        if (!activeTarget) return;
        const related = e.relatedTarget;
        if (related && activeTarget.contains(related)) return;
        const next = related && related.closest ? related.closest("[data-tip-html],[data-tip-rich],[data-tip-kind]") : null;
        if (next !== activeTarget) {
          activeTarget = null;
          tooltip.hide();
        }
      });

      window.addEventListener("scroll", () => {
        activeTarget = null;
        tooltip.hide();
      }, true);
    },
  };

  /* ============================================================
   * ECharts unified 'rhodes' theme & chart helpers (Spec 6)
   * ============================================================ */
  let rhodesThemeRegistered = false;

  function registerRhodesTheme() {
    if (rhodesThemeRegistered || typeof window.echarts === "undefined") return;
    syncThemeTokens();
    const fontFamily = `${FONTS.num}, ${FONTS.cn}`;
    window.echarts.registerTheme("rhodes", {
      backgroundColor: "transparent",
      color: [
        COLORS.accent,
        COLORS.base,
        COLORS.cover,
        COLORS.tier,
        COLORS.refresh,
        COLORS.waste,
        COLORS.win,
        COLORS.loss,
      ],
      textStyle: {
        fontFamily,
        color: COLORS.text2,
      },
      grid: {
        left: 12,
        right: 12,
        top: 24,
        bottom: 12,
        containLabel: true,
      },
      categoryAxis: {
        axisLine: { lineStyle: { color: COLORS.lineStrong } },
        axisTick: { show: false },
        axisLabel: { color: COLORS.muted, fontFamily: FONTS.num },
        splitLine: { show: false },
      },
      valueAxis: {
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: COLORS.muted, fontFamily: FONTS.num },
        splitLine: { lineStyle: { color: COLORS.line, type: "dashed" } },
      },
      bar: {
        itemStyle: { borderRadius: 0 },
        barMaxWidth: 14,
      },
      line: {
        symbol: "emptyCircle",
        symbolSize: 5,
        lineStyle: { width: 2 },
        smooth: false,
      },
      tooltip: {
        backgroundColor: COLORS.surface,
        borderColor: COLORS.lineStrong,
        borderWidth: 1,
        padding: [8, 12],
        textStyle: { color: COLORS.text, fontSize: 12 },
        extraCssText: `border-radius:2px;border-left:3px solid ${COLORS.accent};box-shadow:none;`,
      },
      axisPointer: {
        lineStyle: { color: COLORS.accent, opacity: 0.5, type: "solid" },
      },
    });
    rhodesThemeRegistered = true;
  }

  function hexOrCssWithAlpha(cssColor, alpha) {
    const c = String(cssColor || "").trim();
    if (c.startsWith("#")) {
      const hex = c.slice(1);
      const full = hex.length === 3 ? hex.split("").map((x) => x + x).join("") : hex;
      if (full.length === 6) {
        const r = parseInt(full.slice(0, 2), 16);
        const g = parseInt(full.slice(2, 4), 16);
        const b = parseInt(full.slice(4, 6), 16);
        return `rgba(${r},${g},${b},${alpha})`;
      }
    }
    const m = c.match(/^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)/i);
    if (m) return `rgba(${m[1]},${m[2]},${m[3]},${alpha})`;
    return c;
  }

  function growthCurveStyle() {
    return {
      smooth: 0.35,
      smoothMonotone: "x",
      symbol: "circle",
      symbolSize: 6,
      showSymbol: true,
      lineStyle: { color: COLORS.accent, width: 2.2, cap: "round" },
      itemStyle: {
        color: COLORS.accent,
        borderColor: COLORS.surface,
        borderWidth: 1.5,
      },
      emphasis: {
        scale: true,
        lineStyle: { width: 2.8 },
      },
      areaStyle: {
        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
          { offset: 0, color: hexOrCssWithAlpha(COLORS.accent, 0.22) },
          { offset: 1, color: hexOrCssWithAlpha(COLORS.accent, 0) },
        ]),
      },
    };
  }

  function chartTooltip(extra = {}) {
    return {
      trigger: "axis",
      backgroundColor: COLORS.surface,
      borderColor: COLORS.lineStrong,
      borderWidth: 1,
      padding: [8, 12],
      textStyle: { color: COLORS.text, fontSize: 12 },
      extraCssText: `border-radius:2px;border-left:3px solid ${COLORS.accent};box-shadow:none;`,
      axisPointer: {
        type: "shadow",
        shadowStyle: { color: COLORS.line },
      },
      ...extra,
    };
  }

  function chartTooltipHtml(title, rows, footer = "") {
    const body = rows
      .map(
        (r) => `
        <div style="display:flex;align-items:center;gap:8px;line-height:20px;">
          <span style="width:7px;height:7px;background:${r.color};display:inline-block;flex:none"></span>
          <span style="color:${COLORS.text2};flex:1">${r.name}</span>
          <b style="font-family:${FONTS.num};font-weight:600;margin-left:14px">${r.value}</b>
        </div>`
      )
      .join("");
    const foot = footer
      ? `<div style="margin-top:6px;padding-top:6px;border-top:1px solid ${COLORS.line};display:flex;justify-content:space-between;gap:14px;color:${COLORS.text2}">${footer}</div>`
      : "";
    return `<div style="min-width:150px"><div style="font-weight:600;margin-bottom:4px;color:${COLORS.text}">${title}</div>${body}${foot}</div>`;
  }

  function emptyBlockHtml(_unused, title, desc = "") {
    return `
      <div class="block-empty viewfinder">
        <div class="block-empty-title">${escapeHtml(title)}</div>
        ${desc ? `<div class="block-empty-desc">${escapeHtml(desc)}</div>` : ""}
      </div>
    `;
  }

  function replayStagger(container) {
    if (!container) return;
    container.classList.remove("stagger-in");
    void container.offsetWidth;
    container.classList.add("stagger-in");
  }

  /* ============================================================
   * Toast notification helper
   * ============================================================ */
  function toast(message, type = "info", duration = 3600) {
    const stack = el("toastStack");
    if (!stack || !message) return;
    const node = document.createElement("div");
    node.className = `toast ${type}`;
    node.textContent = String(message);
    stack.appendChild(node);
    setTimeout(() => {
      node.classList.add("leaving");
      setTimeout(() => node.remove(), 220);
    }, duration);
  }

  window.SH.core = {
    cssVar,
    COLORS,
    FONTS,
    syncThemeTokens,
    ICONS,
    el,
    getApi,
    escapeHtml,
    pct,
    modeShort,
    modeLong,
    resultLabel,
    rateColor,
    formatDuration,
    formatPercent,
    parseRichText,
    getAssets,
    lookupAsset,
    strategyLabel,
    handleImgError,
    gameIcon,
    tooltip,
    toast,
    registerRhodesTheme,
    hexOrCssWithAlpha,
    growthCurveStyle,
    chartTooltip,
    chartTooltipHtml,
    emptyBlockHtml,
    replayStagger,
  };
})();
