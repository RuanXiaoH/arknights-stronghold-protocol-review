(() => {
  "use strict";

  /* ============================================================
   * State & helpers
   * ============================================================ */
  const state = {
    matches: [],
    currentMatch: null,
    selectedRound: null,
    mode: "",
    economyView: "income",
    charts: { economy: null, defense: null, growth: null },
  };

  const COLORS = {
    text: "#e7ecf3",
    text2: "#b4bfcd",
    muted: "#7d8a9c",
    grid: "rgba(255,255,255,0.05)",
    axis: "rgba(255,255,255,0.08)",
    accent: "#f4b740",
    gold: "#f4b740",
    base: "#4c8dff",
    tier: "#7aa7ff",
    cover: "#2dd4bf",
    leak: "#ff6b6b",
    refresh: "#a78bfa",
    equip: "#2dd4bf",
    other: "#64748b",
    waste: "#ff7a59",
    win: "#3ddc97",
  };

  const NUM_FONT = "Bahnschrift, 'Segoe UI', sans-serif";

  const ICONS = {
    shield: '<svg viewBox="0 0 24 24"><path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/></svg>',
    hand: '<svg viewBox="0 0 24 24"><path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/></svg>',
    coin: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M12 8v8M9.5 10h4a1.5 1.5 0 0 1 0 3h-3a1.5 1.5 0 0 0 0 3h4"/></svg>',
    up: '<svg viewBox="0 0 24 24"><path d="m6 15 6-6 6 6"/><path d="M6 20h12"/></svg>',
    gauge: '<svg viewBox="0 0 24 24"><path d="M4 18a8 8 0 1 1 16 0"/><path d="m12 18 4-6"/></svg>',
    refresh: '<svg viewBox="0 0 24 24"><path d="M20 11a8 8 0 0 0-14.5-4.5L4 8"/><path d="M4 4v4h4"/><path d="M4 13a8 8 0 0 0 14.5 4.5L20 16"/><path d="M20 20v-4h-4"/></svg>',
    check: '<svg viewBox="0 0 24 24" width="12" height="12"><path d="m5 12 5 5 9-10"/></svg>',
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
  const modeLong = (m) => (m === "coop" ? "同盟模拟 · 联机" : "独立模拟 · 单人");
  const resultLabel = (r) => (r === "win" ? "通关" : r === "loss" ? "失败" : "进行中");

  /* ============================================================
   * Match list
   * ============================================================ */
  async function loadMatchList() {
    const api = getApi();
    if (!api) return;
    const strategy = el("strategyFilter").value;
    const items = await api.list_matches(strategy, state.mode, true);
    state.matches = items || [];
    renderMatchList();

    if (state.matches.length === 0) {
      el("emptyState").classList.remove("hidden");
      el("detailView").classList.add("hidden");
      return;
    }

    const stillExists =
      state.currentMatch &&
      state.matches.some((m) => m.match_id === state.currentMatch.match_id);
    await selectMatch(stillExists ? state.currentMatch.match_id : state.matches[0].match_id);
  }

  function renderMatchList() {
    const listEl = el("matchList");
    el("matchCountBadge").textContent = String(state.matches.length);
    listEl.innerHTML = "";

    for (const item of state.matches) {
      const active = state.currentMatch && state.currentMatch.match_id === item.match_id;
      const resCls = item.result === "win" ? "win" : item.result === "loss" ? "loss" : "";
      const card = document.createElement("div");
      card.className = `match-item${active ? " active" : ""}`;
      card.title = `${item.strategy || "未命名策略"} · ${resultLabel(item.result)}`;
      card.innerHTML = `
        <div class="match-rank ${resCls}">
          <b>R${item.final_round}</b>
          <small>${resultLabel(item.result)}</small>
        </div>
        <div class="match-body">
          <div class="match-title">${escapeHtml(item.strategy || "未命名策略")}</div>
          <div class="match-meta">
            <span>${modeShort(item.mode)} · ${escapeHtml(item.difficulty)}</span>
          </div>
          <div class="match-meta">
            <span>${escapeHtml((item.started_at || "").slice(5, 16))}</span>
            ${item.is_demo ? '<span class="demo">演示</span>' : ""}
          </div>
        </div>
      `;
      card.addEventListener("click", () => selectMatch(item.match_id));
      listEl.appendChild(card);
    }
  }

  async function selectMatch(matchId) {
    const api = getApi();
    if (!api) return;
    const detail = await api.get_match_detail(matchId);
    if (!detail) return;
    state.currentMatch = detail;
    renderMatchList();
    renderMatchDetail(detail);

    if (detail.rounds && detail.rounds.length > 0) {
      await selectRound(detail.rounds[detail.rounds.length - 1].round_num, { scroll: false });
    } else {
      state.selectedRound = null;
    }
  }

  /* ============================================================
   * Match detail
   * ============================================================ */
  function renderMatchDetail(match) {
    el("emptyState").classList.add("hidden");
    el("detailView").classList.remove("hidden");

    renderHero(match);
    renderConfig(match);
    renderInsights(match);
    renderBreakdown(match);
    renderCharts(match);
    renderRoundStrip(match);
    renderRoundTable(match);

    el("roundLegendCover").classList.toggle("hidden", match.mode !== "coop");
    el("defenseLegendCover").classList.toggle("hidden", match.mode !== "coop");
  }

  function renderHero(match) {
    const s = match.summary;
    const rounds = match.rounds || [];
    const isCoop = match.mode === "coop";

    const hero = el("hero");
    hero.className = `hero ${match.result === "win" ? "win" : match.result === "loss" ? "loss" : ""}`;
    el("resultText").textContent =
      match.result === "win" ? "通关" : match.result === "loss" ? "失败" : "记录中";
    el("resultRound").innerHTML = `到达第 <b>${match.final_round}</b> 回合`;
    el("strategyTitle").textContent = match.strategy || "未识别策略";

    const metaParts = [modeLong(match.mode), match.difficulty || "常规模拟", match.started_at || ""];
    el("heroMeta").innerHTML = metaParts
      .filter(Boolean)
      .map((t) => `<span>${escapeHtml(t)}</span>`)
      .join("");

    el("demoBadge").classList.toggle("hidden", !match.is_demo);
    const sk = el("sklandBadge");
    sk.className = `tag ${match.skland_synced ? "ok" : ""}`;
    sk.textContent = match.skland_synced ? "森空岛已同步" : "森空岛未同步";

    const leakRounds = rounds.filter((r) => r.leaked_count > 0).length;
    const coverRounds = rounds.filter((r) => r.covered_count > 0).length;
    const lastUp = (s.upgrade_timeline || []).slice(-1)[0];
    const utilization = 100 - pct(s.total_gold_wasted, s.total_gold_earned);

    const stats = [
      {
        label: "总收入",
        color: COLORS.gold,
        value: `${s.total_gold_earned}<small>G</small>`,
        sub: `基础 ${s.total_gold_base} · 额外 ${s.total_gold_extra}`,
      },
      {
        label: "自己漏怪",
        color: COLORS.leak,
        value: `${s.total_leaked}<small>只</small>`,
        sub: s.total_leaked > 0 ? `${leakRounds} 个回合出现漏怪` : "全程零漏怪",
      },
      isCoop
        ? {
            label: "联防兜怪",
            color: COLORS.cover,
            value: `${s.total_covered}<small>只</small>`,
            sub: `覆盖 ${coverRounds} 个回合`,
          }
        : { label: "联防兜怪", color: COLORS.muted, value: "—", sub: "单人模式无联防", dim: true },
      {
        label: "商店等级",
        color: COLORS.tier,
        value: `${s.max_shop_tier}<small>本</small>`,
        sub: lastUp ? `R${lastUp.round} 达成 · 升本 ${s.total_gold_upgrade}G` : "未升本",
      },
      {
        label: "D 牌",
        color: COLORS.refresh,
        value: `${s.total_refresh_count}<small>次</small>`,
        sub: `花费 ${s.total_gold_refresh}G · 免费 ${s.total_free_refresh} 次`,
      },
      {
        label: "浪费资金",
        color: COLORS.waste,
        value: `${s.total_gold_wasted}<small>G</small>`,
        sub: `资金利用率 ${utilization}%`,
      },
    ];

    el("heroStats").innerHTML = stats
      .map(
        (st) => `
        <div class="stat${st.dim ? " dim" : ""}">
          <div class="stat-label"><i style="background:${st.color}"></i>${st.label}</div>
          <div class="stat-value">${st.value}</div>
          <div class="stat-sub" title="${escapeHtml(st.sub)}">${escapeHtml(st.sub)}</div>
        </div>`
      )
      .join("");
  }

  function renderChipList(container, items, cls, emptyText) {
    if (!items || items.length === 0) {
      container.innerHTML = `<span class="chip empty">${escapeHtml(emptyText)}</span>`;
      return;
    }
    container.innerHTML = items
      .map((t) => `<span class="chip ${cls}">${escapeHtml(t)}</span>`)
      .join("");
  }

  function renderConfig(match) {
    renderChipList(el("openingCovenants"), match.opening_covenants, "covenant", "未录入");
    renderChipList(el("bannedOperators"), match.banned_operators, "ban", "未录入");

    const entries = Object.entries(match.final_covenants || {}).sort((a, b) => b[1] - a[1]);
    const fc = el("finalCovenants");
    if (entries.length === 0) {
      fc.innerHTML = '<span class="chip empty">待森空岛同步</span>';
    } else {
      fc.innerHTML = entries
        .map(
          ([k, v]) =>
            `<span class="chip stack${k === match.primary_covenant ? " primary" : ""}">${escapeHtml(k)}<b>${v}</b>层</span>`
        )
        .join("");
    }
  }

  function renderInsights(match) {
    const s = match.summary;
    const rounds = match.rounds || [];
    const isCoop = match.mode === "coop";
    const items = [];

    // 防守
    if (rounds.length) {
      if (s.total_leaked === 0) {
        items.push({ icon: ICONS.shield, color: COLORS.win, html: "全程 <b>零漏怪</b>，防线稳固" });
      } else {
        const worst = rounds.reduce((a, b) => (b.leaked_count > a.leaked_count ? b : a));
        const leakRounds = rounds.filter((r) => r.leaked_count > 0).length;
        items.push({
          icon: ICONS.shield,
          color: COLORS.leak,
          html: `漏怪最多在 <b>R${worst.round_num}</b>（${worst.leaked_count} 只），共 <b>${leakRounds}</b> 个回合出现漏怪`,
        });
      }
    }

    // 联防
    if (isCoop && s.total_covered > 0) {
      const best = rounds.reduce((a, b) => (b.covered_count > a.covered_count ? b : a));
      items.push({
        icon: ICONS.hand,
        color: COLORS.cover,
        html: `为队友兜底 <b>${s.total_covered}</b> 只，单回合最多 <b>R${best.round_num}</b>（${best.covered_count} 只）`,
      });
    }

    // 经济来源
    if (s.total_gold_earned > 0) {
      items.push({
        icon: ICONS.coin,
        color: COLORS.gold,
        html: `局内额外收入 <b>${s.total_gold_extra}G</b>，占总收入的 <b>${pct(s.total_gold_extra, s.total_gold_earned)}%</b>`,
      });
    }

    // 升本节奏
    const tl = s.upgrade_timeline || [];
    if (tl.length) {
      const path = tl.map((u) => `R${u.round}`).join(" → ");
      items.push({
        icon: ICONS.up,
        color: COLORS.tier,
        html: `升本 <b>${tl.length}</b> 次（${path}），最终 <b>${s.max_shop_tier} 本</b>`,
      });
    } else {
      items.push({ icon: ICONS.up, color: COLORS.muted, html: "全程 <b>未升本</b>" });
    }

    // 资金利用
    if (s.total_gold_earned > 0) {
      const util = 100 - pct(s.total_gold_wasted, s.total_gold_earned);
      const good = util >= 95;
      items.push({
        icon: ICONS.gauge,
        color: good ? COLORS.win : COLORS.waste,
        html: s.total_gold_wasted === 0
          ? "每回合资金 <b>全部花完</b>，零浪费"
          : good
          ? `资金利用率 <b>${util}%</b>，仅浪费 ${s.total_gold_wasted}G`
          : `浪费 <b>${s.total_gold_wasted}G</b>，资金利用率仅 <b>${util}%</b>`,
      });
    }

    // D 牌
    if (rounds.length) {
      const avg = (s.total_refresh_count / rounds.length).toFixed(1);
      items.push({
        icon: ICONS.refresh,
        color: COLORS.refresh,
        html: `D 牌 <b>${s.total_refresh_count}</b> 次，平均每回合 <b>${avg}</b> 次`,
      });
    }

    el("insightList").innerHTML = items
      .slice(0, 5)
      .map(
        (it) => `
        <li class="insight">
          <span class="insight-icon" style="--c:${it.color}">${it.icon}</span>
          <span>${it.html}</span>
        </li>`
      )
      .join("");
  }

  function renderBreakdown(match) {
    const s = match.summary;
    const parts = [
      { name: "购买干员", value: s.total_gold_operator, color: COLORS.gold },
      { name: "购买装备", value: s.total_gold_equipment, color: COLORS.equip },
      { name: "升本", value: s.total_gold_upgrade, color: COLORS.base },
      { name: "D 牌", value: s.total_gold_refresh, color: COLORS.refresh },
      { name: "其他购置", value: s.total_gold_other_purchase, color: COLORS.other },
      { name: "未花完浪费", value: s.total_gold_wasted, color: COLORS.waste },
    ];
    const total = parts.reduce((a, p) => a + p.value, 0);
    const shown = parts
      .filter((p) => p.value > 0 || p.name !== "其他购置")
      .sort((a, b) => b.value - a.value);

    const bar = shown
      .filter((p) => p.value > 0)
      .map((p) => `<span style="width:${(p.value / Math.max(total, 1)) * 100}%;background:${p.color}" title="${p.name} ${p.value}G"></span>`)
      .join("");

    const rows = shown
      .map(
        (p) => `
        <div class="bd-row${p.value === 0 ? " zero" : ""}">
          <i style="background:${p.color}"></i>
          <span class="name">${p.name}</span>
          <span class="val">${p.value}G</span>
          <span class="pct">${pct(p.value, total)}%</span>
        </div>`
      )
      .join("");

    el("spendBreakdown").innerHTML = `
      <div class="breakdown-total">
        <span class="label">资金总流向</span>
        <span class="value">${total}<small>G</small></span>
      </div>
      <div class="stackbar">${bar}</div>
      ${rows}
    `;

    const badge = el("balanceCheckBadge");
    if (s.max_balance_discrepancy === 0) {
      badge.className = "check";
      badge.innerHTML = `${ICONS.check}收支已对平`;
    } else {
      badge.className = "check warn";
      badge.textContent = `收支偏差 ±${s.max_balance_discrepancy}G`;
    }
  }

  /* ============================================================
   * Charts
   * ============================================================ */
  function ensureChart(key, domId) {
    if (!state.charts[key]) {
      state.charts[key] = echarts.init(el(domId), null, { renderer: "canvas" });
    }
    return state.charts[key];
  }

  function baseTooltip(extra = {}) {
    return {
      trigger: "axis",
      backgroundColor: "rgba(17,23,32,0.97)",
      borderColor: "rgba(255,255,255,0.1)",
      borderWidth: 1,
      padding: [10, 12],
      textStyle: { color: COLORS.text, fontSize: 12 },
      extraCssText: "border-radius:10px;box-shadow:0 10px 28px rgba(0,0,0,.45);",
      axisPointer: { type: "shadow", shadowStyle: { color: "rgba(255,255,255,0.04)" } },
      ...extra,
    };
  }

  function tooltipHtml(title, rows, footer) {
    const body = rows
      .map(
        (r) => `
        <div style="display:flex;align-items:center;gap:8px;line-height:22px;">
          <span style="width:8px;height:8px;border-radius:2px;background:${r.color};display:inline-block"></span>
          <span style="color:${COLORS.text2};flex:1">${r.name}</span>
          <b style="font-family:${NUM_FONT};font-weight:600;margin-left:16px">${r.value}</b>
        </div>`
      )
      .join("");
    const foot = footer
      ? `<div style="margin-top:6px;padding-top:6px;border-top:1px solid rgba(255,255,255,.08);display:flex;justify-content:space-between;gap:16px;color:${COLORS.text2}">${footer}</div>`
      : "";
    return `<div style="min-width:150px"><div style="font-weight:600;margin-bottom:4px">${title}</div>${body}${foot}</div>`;
  }

  function categoryAxis(labels) {
    return {
      type: "category",
      data: labels,
      axisLine: { lineStyle: { color: COLORS.axis } },
      axisTick: { show: false },
      axisLabel: { color: COLORS.muted, fontFamily: NUM_FONT },
    };
  }

  function valueAxis(extra = {}) {
    return {
      type: "value",
      splitLine: { lineStyle: { color: COLORS.grid } },
      axisLabel: { color: COLORS.muted, fontFamily: NUM_FONT },
      nameTextStyle: { color: COLORS.muted, fontSize: 11, padding: [0, 0, 0, 0] },
      ...extra,
    };
  }

  const legendStyle = {
    top: 0,
    right: 0,
    icon: "roundRect",
    itemWidth: 10,
    itemHeight: 10,
    itemGap: 14,
    textStyle: { color: COLORS.muted, fontSize: 11.5 },
  };

  function bindRoundClick(chart, rounds) {
    chart.off("click");
    chart.on("click", (p) => {
      if (typeof p.dataIndex === "number" && rounds[p.dataIndex]) {
        selectRound(rounds[p.dataIndex].round_num, { scroll: true });
      }
    });
    // Clicking anywhere in the column (not just on bars) selects the round.
    const zr = chart.getZr();
    zr.off("click");
    zr.on("click", (e) => {
      if (e.target) return;
      const pt = [e.offsetX, e.offsetY];
      if (!chart.containPixel("grid", pt)) return;
      const idx = chart.convertFromPixel({ seriesIndex: 0 }, pt)[0];
      if (rounds[idx]) selectRound(rounds[idx].round_num, { scroll: true });
    });
  }

  function renderCharts(match) {
    renderEconomyChart(match);
    renderDefenseChart(match);
    renderGrowthChart(match);
  }

  function renderEconomyChart(match) {
    const rounds = match.rounds || [];
    const labels = rounds.map((r) => `R${r.round_num}`);
    const chart = ensureChart("economy", "chartEconomy");
    const radiusTop = [4, 4, 0, 0];
    let option;

    if (state.economyView === "income") {
      el("economyChartTitle").textContent = "每回合收入";
      const upgradeMarks = rounds
        .filter((r) => r.upgraded_to_tier != null)
        .map((r) => ({
          coord: [`R${r.round_num}`, r.gold_base_earned + r.gold_extra_earned],
          value: `${r.upgraded_to_tier}本`,
        }));

      option = {
        tooltip: baseTooltip({
          formatter: (ps) => {
            const r = rounds[ps[0].dataIndex];
            const rows = ps.map((p) => ({ name: p.seriesName, value: `${p.value}G`, color: p.color }));
            const tierNote = r.upgraded_to_tier != null ? `<span>本回合升至 ${r.upgraded_to_tier} 本</span>` : "<span></span>";
            return tooltipHtml(`第 ${r.round_num} 回合`, rows, `${tierNote}<b>合计 ${r.gold_earned_total}G</b>`);
          },
        }),
        legend: legendStyle,
        grid: { left: 8, right: 8, top: 36, bottom: 4, containLabel: true },
        xAxis: categoryAxis(labels),
        yAxis: valueAxis({ minInterval: 1, axisLabel: { color: COLORS.muted, fontFamily: NUM_FONT, formatter: "{value}G" } }),
        series: [
          {
            name: "回合基础资金",
            type: "bar",
            stack: "income",
            barMaxWidth: 26,
            itemStyle: { color: COLORS.base },
            data: rounds.map((r) => r.gold_base_earned),
          },
          {
            name: "局内额外收入",
            type: "bar",
            stack: "income",
            barMaxWidth: 26,
            itemStyle: { color: COLORS.gold, borderRadius: radiusTop },
            data: rounds.map((r) => r.gold_extra_earned),
            markPoint: {
              symbol: "roundRect",
              symbolSize: [34, 18],
              symbolOffset: [0, -14],
              itemStyle: { color: "rgba(122,167,255,0.18)", borderColor: COLORS.tier, borderWidth: 1 },
              label: { color: COLORS.tier, fontSize: 10.5, fontWeight: 600, formatter: "↑{c}" },
              data: upgradeMarks,
            },
          },
        ],
      };
    } else {
      el("economyChartTitle").textContent = "每回合支出";
      const defs = [
        ["升本", "gold_upgrade_spent", COLORS.base],
        ["D 牌", "gold_refresh_spent", COLORS.refresh],
        ["干员", "gold_operator_spent", COLORS.gold],
        ["装备", "gold_equipment_spent", COLORS.equip],
        ["其他", "gold_other_purchase_spent", COLORS.other],
        ["浪费", "gold_wasted", COLORS.waste],
      ].filter(([, key]) => rounds.some((r) => r[key] > 0));

      option = {
        tooltip: baseTooltip({
          formatter: (ps) => {
            const r = rounds[ps[0].dataIndex];
            const rows = ps
              .filter((p) => p.value > 0)
              .map((p) => ({ name: p.seriesName, value: `${p.value}G`, color: p.color }));
            const total = ps.reduce((a, p) => a + (p.value || 0), 0);
            return tooltipHtml(`第 ${r.round_num} 回合`, rows, `<span>D 牌 ${r.refresh_count} 次</span><b>合计 ${total}G</b>`);
          },
        }),
        legend: legendStyle,
        grid: { left: 8, right: 8, top: 36, bottom: 4, containLabel: true },
        xAxis: categoryAxis(labels),
        yAxis: valueAxis({ minInterval: 1, axisLabel: { color: COLORS.muted, fontFamily: NUM_FONT, formatter: "{value}G" } }),
        series: defs.map(([name, key, color], i) => ({
          name,
          type: "bar",
          stack: "spend",
          barMaxWidth: 26,
          itemStyle: { color, borderRadius: i === defs.length - 1 ? radiusTop : 0 },
          data: rounds.map((r) => r[key]),
        })),
      };
    }

    chart.setOption(option, true);
    bindRoundClick(chart, rounds);
  }

  function renderDefenseChart(match) {
    const rounds = match.rounds || [];
    const labels = rounds.map((r) => `R${r.round_num}`);
    const chart = ensureChart("defense", "chartDefense");
    const isCoop = match.mode === "coop";
    const maxLeak = Math.max(1, ...rounds.map((r) => r.leaked_count));
    const maxCover = isCoop ? Math.max(1, ...rounds.map((r) => r.covered_count)) : 0;
    // Use a shared step so both halves get evenly spaced grid lines.
    const step = Math.max(1, Math.ceil(Math.max(maxLeak, maxCover) / 4));
    const axisMin = isCoop ? -Math.ceil((maxLeak + 0.5) / step) * step : 0;
    const axisMax = Math.ceil(((isCoop ? maxCover : maxLeak) + 0.5) / step) * step;

    const series = [];
    if (isCoop) {
      series.push({
        name: "联防兜怪",
        type: "bar",
        stack: "def",
        barMaxWidth: 22,
        itemStyle: { color: COLORS.cover, borderRadius: [4, 4, 0, 0] },
        data: rounds.map((r) => r.covered_count),
      });
    }
    // 联机：兜怪向上、漏怪向下（发散柱）；单人：只有漏怪，直接向上展示。
    const sign = isCoop ? -1 : 1;
    series.push({
      name: "自己漏怪",
      type: "bar",
      stack: "def",
      barMaxWidth: 22,
      itemStyle: { color: COLORS.leak, borderRadius: isCoop ? [0, 0, 4, 4] : [4, 4, 0, 0] },
      label: {
        show: true,
        position: isCoop ? "bottom" : "top",
        color: COLORS.leak,
        fontFamily: NUM_FONT,
        fontSize: 11,
        formatter: (p) => (p.value !== 0 ? Math.abs(p.value) : ""),
      },
      data: rounds.map((r) => sign * r.leaked_count),
    });

    chart.setOption(
      {
        tooltip: baseTooltip({
          formatter: (ps) => {
            const r = rounds[ps[0].dataIndex];
            const rows = [{ name: "自己漏怪", value: `${r.leaked_count} 只`, color: COLORS.leak }];
            if (isCoop) rows.unshift({ name: "联防兜怪", value: `${r.covered_count} 只`, color: COLORS.cover });
            return tooltipHtml(`第 ${r.round_num} 回合`, rows);
          },
        }),
        grid: { left: 8, right: 8, top: 14, bottom: 4, containLabel: true },
        xAxis: { ...categoryAxis(labels), axisLine: { show: false } },
        yAxis: valueAxis({
          min: axisMin,
          max: axisMax,
          interval: step,
          axisLabel: { color: COLORS.muted, fontFamily: NUM_FONT, formatter: (v) => String(Math.abs(v)) },
          splitLine: {
            lineStyle: { color: COLORS.grid },
          },
        }),
        series: [
          ...series,
          {
            // zero baseline
            type: "line",
            data: [],
            markLine: {
              silent: true,
              symbol: "none",
              label: { show: false },
              lineStyle: { color: "rgba(255,255,255,0.22)", type: "solid", width: 1 },
              data: [{ yAxis: 0 }],
            },
          },
        ],
      },
      true
    );
    bindRoundClick(chart, rounds);
  }

  function renderGrowthChart(match) {
    const rounds = match.rounds || [];
    const labels = rounds.map((r) => `R${r.round_num}`);
    const chart = ensureChart("growth", "chartGrowth");
    const primary = match.primary_covenant || "";
    el("stackLegendText").textContent = primary ? `${primary} 层数` : "核心盟约层数";

    const stackData = rounds.map((r) => (primary ? r.covenant_stacks?.[primary] ?? 0 : 0));
    const tierData = rounds.map((r) => r.shop_tier);
    const maxTier = Math.max(6, ...tierData);

    chart.setOption(
      {
        tooltip: baseTooltip({
          axisPointer: { type: "line", lineStyle: { color: "rgba(255,255,255,0.15)" } },
          formatter: (ps) => {
            const r = rounds[ps[0].dataIndex];
            const rows = [
              { name: primary ? `${primary} 层数` : "核心层数", value: stackData[ps[0].dataIndex], color: COLORS.accent },
              { name: "商店等级", value: `${r.shop_tier} 本${r.upgraded_to_tier != null ? " ↑" : ""}`, color: COLORS.tier },
            ];
            return tooltipHtml(`第 ${r.round_num} 回合`, rows);
          },
        }),
        grid: { left: 8, right: 8, top: 14, bottom: 4, containLabel: true },
        xAxis: { ...categoryAxis(labels), boundaryGap: false },
        yAxis: [
          valueAxis({ minInterval: 1 }),
          valueAxis({
            min: 0,
            max: maxTier,
            interval: 1,
            splitLine: { show: false },
            axisLabel: { color: COLORS.tier, fontFamily: NUM_FONT, formatter: (v) => (v === 0 ? "" : `${v}本`) },
            nameTextStyle: { color: COLORS.tier, fontSize: 11 },
          }),
        ],
        series: [
          {
            name: "层数",
            type: "line",
            smooth: 0.3,
            symbol: "circle",
            symbolSize: 6,
            showSymbol: false,
            lineStyle: { color: COLORS.accent, width: 2.5 },
            itemStyle: { color: COLORS.accent },
            areaStyle: {
              color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                { offset: 0, color: "rgba(244,183,64,0.28)" },
                { offset: 1, color: "rgba(244,183,64,0)" },
              ]),
            },
            data: stackData,
          },
          {
            name: "商店等级",
            type: "line",
            yAxisIndex: 1,
            step: "middle",
            symbol: "none",
            lineStyle: { color: COLORS.tier, width: 2, type: [4, 3] },
            data: tierData,
            markPoint: {
              symbol: "circle",
              symbolSize: 8,
              itemStyle: { color: COLORS.tier, borderColor: "#131a24", borderWidth: 2 },
              label: { show: false },
              data: rounds
                .map((r, i) => (r.upgraded_to_tier != null ? { coord: [i, r.shop_tier] } : null))
                .filter(Boolean),
            },
          },
        ],
      },
      true
    );
    bindRoundClick(chart, rounds);
  }

  /* ============================================================
   * Round review
   * ============================================================ */
  function renderRoundStrip(match) {
    const strip = el("roundStrip");
    const isCoop = match.mode === "coop";
    strip.innerHTML = "";
    for (const r of match.rounds || []) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "round-chip";
      btn.dataset.round = String(r.round_num);
      const marks = [
        r.upgraded_to_tier != null ? '<i class="m-tier"></i>' : "",
        r.leaked_count > 0 ? '<i class="m-leak"></i>' : "",
        isCoop && r.covered_count > 0 ? '<i class="m-cover"></i>' : "",
      ].join("");
      btn.innerHTML = `<div class="rc-num">R${r.round_num}</div><div class="rc-marks">${marks}</div>`;
      btn.addEventListener("click", () => selectRound(r.round_num));
      strip.appendChild(btn);
    }
  }

  function renderRoundTable(match) {
    const tbody = el("roundTableBody");
    const primary = match.primary_covenant || "";
    const dash = '<span class="dash">–</span>';
    el("thPrimaryStack").textContent = primary ? `${primary}层数` : "叠层";

    tbody.innerHTML = "";
    for (const r of match.rounds || []) {
      const tr = document.createElement("tr");
      tr.dataset.round = String(r.round_num);
      const tierText =
        r.upgraded_to_tier != null
          ? `<span class="tier-up">${r.shop_tier}本 ↑</span>`
          : `${r.shop_tier}本`;
      const stackVal = primary ? r.covenant_stacks?.[primary] ?? dash : dash;
      const g = (v) => (v > 0 ? `${v}G` : dash);

      tr.innerHTML = `
        <td>R${r.round_num}</td>
        <td>${tierText}</td>
        <td>${r.gold_base_earned}G</td>
        <td>${g(r.gold_extra_earned)}</td>
        <td>${g(r.gold_upgrade_spent)}</td>
        <td>${r.refresh_count > 0 ? `${r.refresh_count}次 · ${r.gold_refresh_spent}G` : dash}</td>
        <td>${g(r.gold_operator_spent)}</td>
        <td>${g(r.gold_equipment_spent)}</td>
        <td class="${r.gold_wasted > 0 ? "num-waste" : ""}">${g(r.gold_wasted)}</td>
        <td class="${r.leaked_count > 0 ? "num-leak" : ""}">${r.leaked_count > 0 ? r.leaked_count : dash}</td>
        <td class="${r.covered_count > 0 ? "num-cover" : ""}">${r.covered_count > 0 ? r.covered_count : dash}</td>
        <td>${stackVal}</td>
      `;
      tr.addEventListener("click", () => selectRound(r.round_num, { scroll: true }));
      tbody.appendChild(tr);
    }
  }

  function renderRoundDetail(match, rnd) {
    const isCoop = match.mode === "coop";
    const primary = match.primary_covenant || "";
    const stackVal = primary ? rnd.covenant_stacks?.[primary] ?? 0 : null;
    const line = (name, val, cls = "") =>
      `<div class="rd-line"><span>${name}</span><span class="num ${cls}">${val}</span></div>`;

    const spendLines = [
      rnd.gold_upgrade_spent > 0 ? line("升本", `${rnd.gold_upgrade_spent}G`) : "",
      line(
        "D 牌",
        rnd.refresh_count > 0
          ? `${rnd.gold_refresh_spent}G <span style="color:var(--muted)">· ${rnd.refresh_count} 次</span>`
          : "0G"
      ),
      line("干员", `${rnd.gold_operator_spent}G`),
      line("装备", `${rnd.gold_equipment_spent}G`),
      rnd.gold_other_purchase_spent > 0 ? line("其他", `${rnd.gold_other_purchase_spent}G`) : "",
      rnd.gold_wasted > 0 ? line("未花完浪费", `${rnd.gold_wasted}G`, "waste") : "",
    ].join("");

    const metrics = [
      `<div class="rd-metric"><span class="num" style="color:${rnd.leaked_count > 0 ? COLORS.leak : COLORS.text}">${rnd.leaked_count}</span><span>漏怪</span></div>`,
      isCoop
        ? `<div class="rd-metric"><span class="num" style="color:${rnd.covered_count > 0 ? COLORS.cover : COLORS.text}">${rnd.covered_count}</span><span>兜怪</span></div>`
        : "",
      stackVal != null
        ? `<div class="rd-metric"><span class="num" style="color:${COLORS.accent}">${stackVal}</span><span>${escapeHtml(primary)}层数</span></div>`
        : "",
    ].join("");

    el("roundDetail").innerHTML = `
      <div class="rd-head">
        <div class="rd-title">第 <span class="num">${rnd.round_num}</span> 回合</div>
        <div class="rd-tier${rnd.upgraded_to_tier != null ? " up" : ""}">
          ${rnd.upgraded_to_tier != null ? `本回合升至 ${rnd.shop_tier} 本 ↑` : `商店 ${rnd.shop_tier} 本`}
        </div>
      </div>
      <div class="rd-group">
        <div class="rd-group-title"><span>收入</span><b style="color:var(--gold)">+${rnd.gold_earned_total}G</b></div>
        ${line("回合基础", `${rnd.gold_base_earned}G`)}
        ${line("局内额外", `${rnd.gold_extra_earned}G`)}
      </div>
      <div class="rd-group">
        <div class="rd-group-title"><span>支出</span><b>−${rnd.gold_spent_total}G</b></div>
        ${spendLines}
      </div>
      <div class="rd-group">
        <div class="rd-group-title"><span>战斗</span></div>
        <div class="rd-defense" style="grid-template-columns:repeat(${(metrics.match(/rd-metric/g) || []).length},1fr)">${metrics}</div>
      </div>
    `;
  }

  let snapshotToken = 0;

  async function selectRound(roundNum, opts = {}) {
    if (!state.currentMatch) return;
    const match = state.currentMatch;
    const rnd = (match.rounds || []).find((r) => r.round_num === roundNum);
    if (!rnd) return;
    state.selectedRound = roundNum;

    for (const tr of document.querySelectorAll("#roundTableBody tr")) {
      tr.classList.toggle("selected-row", Number(tr.dataset.round) === roundNum);
    }
    for (const chip of document.querySelectorAll("#roundStrip .round-chip")) {
      const on = Number(chip.dataset.round) === roundNum;
      chip.classList.toggle("active", on);
      if (on) {
        // Only scroll the strip horizontally; scrollIntoView would also scroll the main panel.
        const strip = chip.parentElement;
        const left = chip.offsetLeft - strip.offsetLeft;
        if (left < strip.scrollLeft || left + chip.offsetWidth > strip.scrollLeft + strip.clientWidth) {
          strip.scrollLeft = left - (strip.clientWidth - chip.offsetWidth) / 2;
        }
      }
    }

    renderRoundDetail(match, rnd);

    if (opts.scroll) {
      document.querySelector(".round-card").scrollIntoView({ behavior: "smooth", block: "nearest" });
    }

    const img = el("snapshotImg");
    const placeholder = el("snapshotPlaceholder");
    const api = getApi();
    if (!api) return;

    const token = ++snapshotToken;
    const dataUrl = await api.get_snapshot_data_url(match.match_id, roundNum);
    if (token !== snapshotToken) return; // a newer round was selected meanwhile
    if (dataUrl) {
      img.src = dataUrl;
      img.classList.remove("hidden");
      placeholder.classList.add("hidden");
    } else {
      img.classList.add("hidden");
      placeholder.textContent = `第 ${roundNum} 回合暂无战前阵型快照`;
      placeholder.classList.remove("hidden");
    }
  }

  function stepRound(delta) {
    if (!state.currentMatch || !state.currentMatch.rounds.length) return;
    const rounds = state.currentMatch.rounds;
    const idx = rounds.findIndex((r) => r.round_num === state.selectedRound);
    const nextIdx = Math.max(0, Math.min(rounds.length - 1, (idx === -1 ? 0 : idx) + delta));
    selectRound(rounds[nextIdx].round_num);
  }

  /* ============================================================
   * Events
   * ============================================================ */
  function bindEvents() {
    el("modeFilter").addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-mode]");
      if (!btn) return;
      state.mode = btn.dataset.mode;
      for (const b of el("modeFilter").querySelectorAll("button")) {
        b.classList.toggle("active", b === btn);
      }
      loadMatchList();
    });

    let searchTimer = null;
    el("strategyFilter").addEventListener("input", () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(loadMatchList, 200);
    });

    el("economyToggle").addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-view]");
      if (!btn || btn.dataset.view === state.economyView) return;
      state.economyView = btn.dataset.view;
      for (const b of el("economyToggle").querySelectorAll("button")) {
        b.classList.toggle("active", b === btn);
      }
      if (state.currentMatch) renderEconomyChart(state.currentMatch);
    });

    el("prevRoundBtn").addEventListener("click", () => stepRound(-1));
    el("nextRoundBtn").addEventListener("click", () => stepRound(1));

    document.addEventListener("keydown", (e) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
      if (e.key === "ArrowLeft") stepRound(-1);
      else if (e.key === "ArrowRight") stepRound(1);
    });

    let resizeTimer = null;
    window.addEventListener("resize", () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => {
        Object.values(state.charts).forEach((c) => c && c.resize());
      }, 60);
    });
  }

  function init() {
    bindEvents();
    if (getApi()) {
      loadMatchList();
    } else {
      window.addEventListener("pywebviewready", loadMatchList, { once: true });
    }
  }

  window.addEventListener("DOMContentLoaded", init);
})();
