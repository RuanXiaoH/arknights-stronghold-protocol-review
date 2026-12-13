(() => {
  "use strict";

  window.SH = window.SH || {};
  const {
    COLORS,
    FONTS,
    el,
    getApi,
    escapeHtml,
    modeShort,
    resultLabel,
    rateColor,
    formatDuration,
    formatPercent,
    getAssets,
    lookupAsset,
    strategyLabel,
    gameIcon,
    chartTooltip,
    chartTooltipHtml,
    hexOrCssWithAlpha,
    emptyBlockHtml,
    replayStagger,
  } = window.SH.core;

  // 森空岛官方六维雷达轴配置（标签文字与顺序可对照森空岛 App 六维图调整）
  const PROFILE_AXES = [
    { key: "BOND", label: "盟约" },
    { key: "CHAR", label: "干员" },
    { key: "COIN", label: "经济" },
    { key: "DAMAGE", label: "伤害" },
    { key: "EQUIP", label: "装备" },
    { key: "KILL", label: "击杀" },
  ];

  let lastData = null;
  const charts = {
    trend: null,
    profile: null,
    elimination: null,
    tierTiming: null,
  };
  let bound = false;
  let stratSort = { key: "total", dir: "desc" };
  // Long rankings show the top 10 and bottom 5; the middle is folded until expanded.
  const FOLD_TOP = 10;
  const FOLD_BOTTOM = 5;
  const expanded = { op: false, strat: false };

  function foldList(list, key) {
    if (expanded[key] || list.length <= FOLD_TOP + FOLD_BOTTOM) {
      return { head: list, middle: [], tail: [] };
    }
    return {
      head: list.slice(0, FOLD_TOP),
      middle: list.slice(FOLD_TOP, list.length - FOLD_BOTTOM),
      tail: list.slice(list.length - FOLD_BOTTOM),
    };
  }

  function foldButton(key, hidden, total) {
    if (hidden > 0) return `<button type="button" class="fold-btn" data-fold="${key}">展开其余 ${hidden} 项</button>`;
    if (expanded[key] && total > FOLD_TOP + FOLD_BOTTOM) {
      return `<button type="button" class="fold-btn" data-fold="${key}">收起</button>`;
    }
    return "";
  }
  let covTab = "primary";
  let trendCov = "";
  let trendMenuOpen = false;
  const TREND_MAX_POINTS = 20;
  const bondImgCache = new Map();

  function disposeCharts() {
    for (const k of Object.keys(charts)) {
      if (charts[k]) {
        charts[k].dispose();
        charts[k] = null;
      }
    }
  }

  /* ============================================================
   * A. Career Banner (v2.1 B1: no coop/solo bars; Boss kill summary)
   * ============================================================ */
  function renderCareerBanner(data) {
    const career = data.career || null;
    const t = data.totals || {};
    const season = getAssets().season || {};
    const bgLocal = season.background || "";
    const bgRemote = season.backgroundRemote || "";
    const bgPrimary = bgLocal || bgRemote;
    const bgFallbackAttr =
      bgLocal && bgRemote && bgLocal !== bgRemote
        ? ` data-fallback-remote="${escapeHtml(bgRemote)}"`
        : "";

    const hasDemo = Boolean(
      data.filters &&
        data.filters.include_demo &&
        (data.recent_trend || []).some((m) => String(m.match_id || "").startsWith("demo_"))
    );

    const winRate = Number(t.win_rate || 0);
    const totalMatches = Number(t.total_matches || 0);
    const ringColor = rateColor(winRate, totalMatches);
    const r = 32;
    const circ = 2 * Math.PI * r;
    const dashOffset = circ * (1 - Math.max(0, Math.min(1, winRate)));
    const rateTitle = totalMatches < 3 ? ' title="样本不足"' : "";

    const hasBossKillsField = typeof t.boss_kill_matches === "number";
    const secretKills = Number(t.secret_boss_kills || 0);
    const bossSummaryHtml = hasBossKillsField
      ? `<span>击杀 Boss <b>${t.boss_kill_matches}</b> 局（隐藏 <b class="boss-secret-hi">${secretKills}</b>）</span>`
      : `<span>隐藏首领 <b class="boss-secret-hi">${secretKills}</b> 次</span>`;

    let leftIdentityHtml = "";
    let extraActionHtml = "";

    if (career) {
      const pname = career.player_name || "博士";
      const avatarHtml = career.avatar_url
        ? `<img src="${escapeHtml(career.avatar_url)}" alt="${escapeHtml(pname)}" onerror="this.classList.add('hidden');this.nextElementSibling.classList.remove('hidden');" /><span class="career-avatar-fb hidden">${escapeHtml(pname.slice(0, 1))}</span>`
        : `<span class="career-avatar-fb">${escapeHtml(pname.slice(0, 1))}</span>`;
      const modeText = career.max_mode || career.mode || "";
      const seasonText = season.name ? `赛季「${season.name}」` : "";
      const tagParts = [modeText, seasonText].filter(Boolean).join(" · ");

      leftIdentityHtml = `
        <div class="career-avatar">${avatarHtml}</div>
        <div class="career-identity">
          <div class="career-title-row">
            <h1 class="career-name">${escapeHtml(pname)}</h1>
            ${career.player_level ? `<span class="career-lv">Lv.${career.player_level}</span>` : ""}
            ${tagParts ? `<span class="career-season-tag">${escapeHtml(tagParts)}</span>` : ""}
          </div>
          <div class="career-meta-row">
            <span>奖杯 <b>${Number(career.total_trophy || 0).toLocaleString()}</b></span>
            <span>获赞 <b>${Number(career.total_be_like || 0).toLocaleString()}</b></span>
            ${bossSummaryHtml}
          </div>
        </div>
      `;
    } else {
      leftIdentityHtml = `
        <div class="career-avatar"><span class="career-avatar-fb">卫</span></div>
        <div class="career-identity">
          <div class="career-title-row">
            <h1 class="career-name">本地复盘档案</h1>
            <span class="career-season-tag">${escapeHtml(season.name ? `赛季「${season.name}」` : "未同步森空岛生涯")}</span>
          </div>
          <div class="career-meta-row">
            <span>本地逐回合 <b>${t.local_recorded_matches ?? 0}</b> 局</span>
            ${bossSummaryHtml}
          </div>
        </div>
      `;
      extraActionHtml = `<button id="connectSklandBtn" class="btn-ghost" type="button">连接森空岛</button>`;
    }

    return `
      <header class="career-banner">
        ${
          bgPrimary
            ? `<div class="career-bg" aria-hidden="true">
                 <img class="career-bg-img" src="${escapeHtml(bgPrimary)}" alt=""${bgFallbackAttr} onerror="window.SH.core.handleImgError(this)" />
                 <div class="career-bg-mask"></div>
               </div>`
            : ""
        }
        ${hasDemo ? '<div class="career-demo-corner"><span class="tag tag-warn">演示数据</span></div>' : ""}
        <div class="career-inner">
          <div class="career-left">${leftIdentityHtml}</div>
          <div class="career-right">
            ${extraActionHtml}
            <div class="career-ring-wrap"${rateTitle}>
              <div class="career-ring">
                <svg viewBox="0 0 78 78" aria-hidden="true">
                  <circle cx="39" cy="39" r="${r}" stroke="${COLORS.surface3}" stroke-width="5" />
                  <circle cx="39" cy="39" r="${r}" stroke="${ringColor}" stroke-width="5"
                    stroke-dasharray="${circ.toFixed(2)}" stroke-dashoffset="${dashOffset.toFixed(2)}" />
                </svg>
                <div class="career-ring-center">
                  <span class="career-ring-val" style="color:${ringColor}">${formatPercent(winRate, 1)}</span>
                  <span class="career-ring-cap">胜率</span>
                </div>
              </div>
              <div class="career-wl">
                <div class="career-wl-total">${totalMatches}<small>局</small></div>
                <div class="career-wl-split">
                  <span class="w num">${t.wins ?? 0} 胜</span>
                  <span class="l num">${t.losses ?? 0} 负</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </header>
    `;
  }

  /* ============================================================
   * B. KPI Strip (v2.1 B1: 5 items, SECRET BOSS removed)
   * ============================================================ */
  function renderKpiStrip(data) {
    const t = data.totals || {};
    const ms = t.max_primary_stack || { covenant: "", stack: 0, match_id: "" };
    const maxIcon = ms.covenant ? gameIcon("bond", ms.covenant, 24, { tooltip: true }) : "";
    const maxClickAttr = ms.match_id
      ? ` data-go-match="${escapeHtml(ms.match_id)}" title="点击查看该局详情"`
      : "";

    return `
      <section class="card ov-kpi-card" aria-label="关键指标">
        <div class="ov-kpi-strip">
          <div class="ov-kpi-item">
            <div class="ov-kpi-label">场均回合</div>
            <div class="ov-kpi-val">${t.avg_final_round ? Number(t.avg_final_round).toFixed(1) : "—"}</div>
          </div>
          <div class="ov-kpi-item">
            <div class="ov-kpi-label">场均时长</div>
            <div class="ov-kpi-val">${formatDuration(t.avg_duration_sec)}</div>
          </div>
          <div class="ov-kpi-item">
            <div class="ov-kpi-label">场均消费</div>
            <div class="ov-kpi-val">${t.avg_gold_spent ? `${Math.round(t.avg_gold_spent)}<small>G</small>` : "—"}</div>
          </div>
          <div class="ov-kpi-item">
            <div class="ov-kpi-label">场均击杀</div>
            <div class="ov-kpi-val">${t.avg_kill_count ? Math.round(t.avg_kill_count) : "—"}</div>
          </div>
          <div class="ov-kpi-item${ms.match_id ? " clickable" : ""}"${maxClickAttr}>
            <div class="ov-kpi-label">${ms.covenant ? `最高叠层 · ${escapeHtml(ms.covenant)}` : "最高叠层"}</div>
            <div class="ov-kpi-val">
              ${maxIcon}
              <span>${ms.stack > 0 ? `${ms.stack}<small>层</small>` : "—"}</span>
            </div>
          </div>
        </div>
      </section>
    `;
  }

  /* ============================================================
   * C. Recent Trend (2/3) + D. Official 6-Axis Profile (1/3)
   * ============================================================ */
  function buildTitleLookup(career) {
    const map = {};
    if (!career) return map;
    for (const grp of [career.normal_titles, career.special_titles]) {
      for (const item of grp || []) {
        if (item && item.id && item.name) map[item.id] = item.name;
      }
    }
    return map;
  }

  function getTrendSource(data) {
    if (Array.isArray(data.covenant_trend)) {
      return data.covenant_trend;
    }
    const fallback = Array.isArray(data.recent_trend) ? data.recent_trend : [];
    return fallback.filter(
      (m) => m && m.skland_synced && m.final_covenants && Object.keys(m.final_covenants).length > 0
    );
  }

  function getTrendCovenantOptions(source) {
    const map = new Map();
    for (const m of source) {
      const covs = m.final_covenants || {};
      for (const [name, rawVal] of Object.entries(covs)) {
        const val = Number(rawVal || 0);
        if (!name || val <= 0) continue;
        const cur = map.get(name);
        if (!cur) {
          map.set(name, { name, count: 1, maxStack: val });
        } else {
          cur.count += 1;
          if (val > cur.maxStack) cur.maxStack = val;
        }
      }
    }
    return Array.from(map.values()).sort((a, b) => {
      if (b.count !== a.count) return b.count - a.count;
      if (b.maxStack !== a.maxStack) return b.maxStack - a.maxStack;
      return a.name.localeCompare(b.name, "zh-CN");
    });
  }

  function resolveTrendPoints(source, selectedCov) {
    const matched = [];
    for (const m of source) {
      const covs = m.final_covenants || {};
      if (selectedCov) {
        const val = Number(covs[selectedCov] || 0);
        if (val > 0) {
          matched.push({ match: m, covenant: selectedCov, stack: val });
        }
      } else {
        let bestName = "";
        let bestVal = 0;
        for (const [name, rawVal] of Object.entries(covs)) {
          const val = Number(rawVal || 0);
          if (val > bestVal) {
            bestVal = val;
            bestName = name;
          }
        }
        if (bestName && bestVal > 0) {
          matched.push({ match: m, covenant: bestName, stack: bestVal });
        }
      }
    }
    return {
      points: matched.slice(-TREND_MAX_POINTS),
      totalMatched: matched.length,
    };
  }

  function renderTrendCardInner(data) {
    const source = getTrendSource(data);
    const covOptions = getTrendCovenantOptions(source);
    if (trendCov && !covOptions.some((o) => o.name === trendCov)) {
      trendCov = "";
    }
    const { points, totalMatched } = resolveTrendPoints(source, trendCov);
    const wins = points.filter((p) => p.match.result === "win").length;
    const losses = points.filter((p) => p.match.result === "loss").length;

    const summaryText =
      points.length > 0
        ? totalMatched > points.length
          ? `近 ${points.length} / ${totalMatched} 局 · <b class="w">${wins}胜</b> <b class="l">${losses}负</b>`
          : `近 ${points.length} 局 · <b class="w">${wins}胜</b> <b class="l">${losses}负</b>`
        : "";

    const activeOpt = trendCov ? covOptions.find((o) => o.name === trendCov) : null;
    const triggerLabel = activeOpt
      ? `${gameIcon("bond", activeOpt.name, 16, { tooltip: false })}<span>${escapeHtml(activeOpt.name)}</span><small>${activeOpt.count}局</small>`
      : `<span>每局最高</span>`;

    const chevronSvg =
      '<svg class="trend-cov-caret" viewBox="0 0 16 16" aria-hidden="true"><path d="M4 6l4 4 4-4"/></svg>';

    const pickerHtml =
      covOptions.length > 0
        ? `
          <div class="trend-cov-dropdown${trendMenuOpen ? " open" : ""}" id="trendCovDropdown">
            <button type="button" class="trend-cov-trigger${trendCov ? " is-filtered" : ""}" id="trendCovTrigger" aria-expanded="${trendMenuOpen ? "true" : "false"}">
              ${triggerLabel}
              ${chevronSvg}
            </button>
            <div class="trend-cov-menu${trendMenuOpen ? "" : " hidden"}" id="trendCovMenu">
              <button type="button" class="trend-cov-item is-all${!trendCov ? " active" : ""}" data-trend-cov="">
                <span class="tci-label">每局最高</span>
                <span class="tci-count num">${source.length}局</span>
              </button>
              <div class="trend-cov-grid">
                ${covOptions
                  .map(
                    (o) => `
                  <button type="button" class="trend-cov-item${trendCov === o.name ? " active" : ""}" data-trend-cov="${escapeHtml(o.name)}">
                    ${gameIcon("bond", o.name, 16, { tooltip: false })}
                    <span class="tci-label">${escapeHtml(o.name)}</span>
                    <span class="tci-count num">${o.count}</span>
                  </button>`
                  )
                  .join("")}
              </div>
            </div>
          </div>
        `
        : "";

    const recentBody =
      points.length > 0
        ? `<div id="chartOverviewTrend" class="ov-trend-chart"></div>`
        : emptyBlockHtml(
            "NO STACK RECORD",
            "暂无森空岛最终叠层记录",
            "同步森空岛战绩或调整筛选条件后展示每局叠层走势"
          );

    return `
      <div class="card-head">
        <div class="card-title-group">
          <h2>近期走势</h2>
          ${summaryText ? `<span class="recent-wl-summary">${summaryText}</span>` : ""}
        </div>
        <div class="trend-head-right">
          ${pickerHtml}
        </div>
      </div>
      ${recentBody}
    `;
  }

  function renderRecentAndProfile(data) {
    const career = data.career || null;

    // D. Official 6-axis profile radar + Top 5 titles
    const cntMap = career && career.title_type_cnt && typeof career.title_type_cnt === "object"
      ? career.title_type_cnt
      : null;
    const hasProfile = Boolean(
      cntMap && PROFILE_AXES.some((a) => Number(cntMap[a.key] || 0) > 0)
    );

    let profileBody = "";
    if (!career || !hasProfile) {
      profileBody = emptyBlockHtml(
        "NO PROFILE DATA",
        "同步森空岛后显示",
        "连接并同步森空岛生涯数据以生成官方六维能力与称号统计"
      );
    } else {
      const mergedTitles = [
        ...(Array.isArray(career.normal_titles) ? career.normal_titles.map((x) => ({ ...x, special: false })) : []),
        ...(Array.isArray(career.special_titles) ? career.special_titles.map((x) => ({ ...x, special: true })) : []),
      ]
        .filter((x) => x && x.name && Number(x.count || 0) > 0)
        .sort((a, b) => Number(b.count || 0) - Number(a.count || 0))
        .slice(0, 5);

      const titlesHtml =
        mergedTitles.length > 0
          ? `
            <div class="profile-titles-block">
              <div class="profile-titles-head">
                <span>最常获得的称号</span>
              </div>
              <div class="profile-titles-chips">
                ${mergedTitles
                  .map(
                    (it) =>
                      `<span class="title-chip${it.special ? " special" : ""}" title="${it.special ? "特殊称号" : "常规称号"}">${escapeHtml(it.name)}<b>×${Number(it.count)}</b></span>`
                  )
                  .join("")}
              </div>
            </div>
          `
          : "";

      profileBody = `
        <div class="profile-chart-wrap viewfinder">
          <div id="chartOverviewProfile" class="ov-profile-chart"></div>
        </div>
        ${titlesHtml}
      `;
    }

    return `
      <section class="ov-grid-2-1">
        <div class="card trend-card" id="ovTrendCard">
          ${renderTrendCardInner(data)}
        </div>
        <div class="card profile-card">
          <div class="card-head">
            <div class="card-title-group">
              <h2>六维评价</h2>
            </div>
          </div>
          ${profileBody}
        </div>
      </section>
    `;
  }

  /* ============================================================
   * E. Elimination Round Distribution (1/2) + F. Tier Timing (1/2)
   * ============================================================ */
  function analyzeEliminationPeak(dist) {
    const lossesOnly = dist.filter((d) => Number(d.losses || 0) > 0);
    if (lossesOnly.length === 0) {
      return { hasLoss: false, start: null, end: null, sum: 0, peakRounds: [] };
    }
    const maxLoss = Math.max(...lossesOnly.map((d) => Number(d.losses || 0)));
    const peakIdx = dist.findIndex((d) => Number(d.losses || 0) === maxLoss);
    const threshold = Math.max(1, Math.ceil(maxLoss * 0.6));
    let left = peakIdx;
    let right = peakIdx;
    while (left > 0 && Number(dist[left - 1].losses || 0) >= threshold) left--;
    while (right < dist.length - 1 && Number(dist[right + 1].losses || 0) >= threshold) right++;

    const slice = dist.slice(left, right + 1);
    const sum = slice.reduce((acc, d) => acc + Number(d.losses || 0), 0);
    return {
      hasLoss: true,
      leftIdx: left,
      rightIdx: right,
      start: dist[left].round,
      end: dist[right].round,
      sum,
      peakRounds: slice.map((d) => d.round),
    };
  }

  function renderEliminationAndTierTiming(data) {
    const dist = Array.isArray(data.round_distribution) ? data.round_distribution : [];
    const hasDist = dist.some((d) => Number(d.wins || 0) + Number(d.losses || 0) > 0);
    let elimBody = "";
    if (!hasDist) {
      elimBody = emptyBlockHtml(
        "NO DISTRIBUTION DATA",
        "暂无止步回合分布",
        "筛选范围内暂无已结束的对局统计"
      );
    } else {
      const peak = analyzeEliminationPeak(dist);
      const conclusionHtml = peak.hasLoss
        ? peak.start === peak.end
          ? `<div class="elim-takeaway">你最常在第 <b>${peak.start}</b> 回合止步（共 <b>${peak.sum}</b> 局失败）</div>`
          : `<div class="elim-takeaway">你最常在第 <b>${peak.start}–${peak.end}</b> 回合止步（共 <b>${peak.sum}</b> 局失败）</div>`
        : `<div class="elim-takeaway clean">当前筛选下暂无失败止步记录，保持全胜</div>`;

      elimBody = `
        ${conclusionHtml}
        <div id="chartOverviewElimination" class="ov-elim-chart"></div>
      `;
    }

    const tt = data.tier_timing && typeof data.tier_timing === "object" ? data.tier_timing : null;
    const winSample = Number((tt && tt.sample && tt.sample.wins) || 0);
    const lossSample = Number((tt && tt.sample && tt.sample.losses) || 0);
    const totalSample = winSample + lossSample;
    const sampleBadge =
      totalSample > 0
        ? `<span class="tag" title="胜局 ${winSample} 局 · 败局 ${lossSample} 局">本地 ${totalSample} 局</span>`
        : '<span class="tag">本地 0 局</span>';

    let tierBody = "";
    if (!tt || totalSample === 0 || !Array.isArray(tt.curve) || tt.curve.length === 0) {
      tierBody = emptyBlockHtml(
        "NO TIER TIMING DATA",
        "暂无本地升本节奏数据",
        "本地采集逐回合商店等级后展示胜局与败局的升本曲线对比"
      );
    } else {
      const lowSample = totalSample < 3;
      const reachRows = (Array.isArray(tt.reach) ? tt.reach : [])
        .map((r) => {
          const wVal = r.win_avg_round != null ? `R${Number(r.win_avg_round).toFixed(1)}` : "—";
          const lVal = r.loss_avg_round != null ? `R${Number(r.loss_avg_round).toFixed(1)}` : "—";
          let deltaHtml = '<span class="reach-muted">—</span>';
          if (r.win_avg_round != null && r.loss_avg_round != null) {
            const diff = Number(r.loss_avg_round) - Number(r.win_avg_round);
            if (Math.abs(diff) < 0.05) {
              deltaHtml = '<span class="reach-muted">持平</span>';
            } else if (diff > 0) {
              deltaHtml = `<span class="reach-win">快 ${diff.toFixed(1)} 回合</span>`;
            } else {
              deltaHtml = `<span class="reach-loss">慢 ${Math.abs(diff).toFixed(1)} 回合</span>`;
            }
          }
          return `
            <tr>
              <td>${r.tier} 本</td>
              <td class="${r.win_avg_round != null ? "reach-win" : "reach-muted"}">${wVal}</td>
              <td class="${r.loss_avg_round != null ? "reach-loss" : "reach-muted"}">${lVal}</td>
              <td>${deltaHtml}</td>
            </tr>
          `;
        })
        .join("");

      tierBody = `
        <div class="tier-timing-body${lowSample ? " is-low-sample" : ""}">
          ${
            lowSample
              ? `<div class="tier-low-banner">本地样本少于 3 局（当前 ${totalSample} 局：${winSample}胜 ${lossSample}负），数据仅供参考</div>`
              : ""
          }
          <div id="chartOverviewTierTiming" class="ov-tier-chart"></div>
          ${
            reachRows
              ? `<table class="reach-table">
                   <thead>
                     <tr>
                       <th>目标等级</th>
                       <th>胜局均到达</th>
                       <th>败局均到达</th>
                       <th>节奏差</th>
                     </tr>
                   </thead>
                   <tbody>${reachRows}</tbody>
                 </table>`
              : ""
          }
        </div>
      `;
    }

    return `
      <section class="ov-grid-1-1">
        <div class="card">
          <div class="card-head">
            <div class="card-title-group">
              <h2>止步回合分布</h2>
            </div>
            <div class="legend-inline">
              <span><i style="background:var(--loss)"></i>败局</span>
              <span><i style="background:var(--win)"></i>胜局</span>
            </div>
          </div>
          ${elimBody}
        </div>
        <div class="card">
          <div class="card-head">
            <div class="card-title-group">
              <h2>升本节奏对比</h2>
            </div>
            ${sampleBadge}
          </div>
          ${tierBody}
        </div>
      </section>
    `;
  }

  /* ============================================================
   * G. Strategy Sortable Table (same as v2)
   * ============================================================ */
  function renderStrategySection(data) {
    const raw = Array.isArray(data.by_strategy) ? data.by_strategy.filter((r) => r && r.strategy) : [];
    const currentStrat = window.SH.store.state.filters.strategy || "";

    if (raw.length === 0) {
      return `
        <section class="section">
          <div class="section-title">
            <div class="section-title-main">
              <h2>策略表现</h2>
              <span class="section-rule" aria-hidden="true"></span>
            </div>
          </div>
          <div class="card">${emptyBlockHtml("", "暂无策略统计", "当前筛选条件下暂无对局记录")}</div>
        </section>
      `;
    }

    const dir = stratSort.dir === "asc" ? 1 : -1;
    raw.sort((a, b) => {
      if (stratSort.key === "strategy") {
        const na = strategyLabel(a.strategy, a.initiator);
        const nb = strategyLabel(b.strategy, b.initiator);
        return dir * na.localeCompare(nb, "zh-CN");
      }
      const va = Number(a[stratSort.key] ?? 0);
      const vb = Number(b[stratSort.key] ?? 0);
      if (va !== vb) return dir * (va - vb);
      return (b.total || 0) - (a.total || 0);
    });

    const th = (key, label) => {
      const active = stratSort.key === key;
      const arrow = active ? (stratSort.dir === "asc" ? "▲" : "▼") : "";
      return `<th data-sort-key="${key}" class="${active ? "sort-active" : ""}">${label}${arrow ? `<span class="strat-sort-arrow">${arrow}</span>` : ""}</th>`;
    };

    const stratRow = (r) => {
        const c = rateColor(r.win_rate, r.total);
        const sampleAttr = r.total < 3 ? ' title="样本不足"' : "";
        const isFiltered = currentStrat && currentStrat === r.strategy;
        const iconHtml = gameIcon("strategy", r.strategy, 36, { initiator: r.initiator });
        const stratName = strategyLabel(r.strategy, r.initiator);
        return `
          <tr data-select-strategy="${escapeHtml(r.strategy)}" class="${isFiltered ? "is-filtered" : ""}">
            <td>
              <div class="strat-cell">
                ${iconHtml}
                <span class="strat-name">${escapeHtml(stratName)}</span>
              </div>
            </td>
            <td>
              <b>${r.total}</b><span class="strat-wl">${r.wins}胜 ${r.losses}负</span>
            </td>
            <td${sampleAttr}>
              <div class="strat-rate-cell">
                <span class="strat-rate-num" style="color:${c}">${formatPercent(r.win_rate, 1)}</span>
                <div class="strat-rate-track"><div class="strat-rate-fill" style="width:${Math.round(r.win_rate * 100)}%;background:${c}"></div></div>
              </div>
            </td>
            <td>${r.avg_gold_spent > 0 ? `${Math.round(r.avg_gold_spent)}G` : "—"}</td>
            <td>${formatDuration(r.avg_duration_sec)}</td>
          </tr>
        `;
    };
    const fold = foldList(raw, "strat");
    const stratFold = foldButton("strat", fold.middle.length, raw.length);
    const rowsHtml =
      fold.head.map(stratRow).join("") +
      (stratFold ? `<tr class="fold-row"><td colspan="5">${stratFold}</td></tr>` : "") +
      fold.tail.map(stratRow).join("");

    return `
      <section class="section">
        <div class="section-title">
          <div class="section-title-main">
            <h2>策略表现</h2>
            <span class="section-rule" aria-hidden="true"></span>
          </div>
        </div>
        <div class="card">
          <div class="strat-table-wrap">
            <table class="strat-table">
              <thead>
                <tr>
                  ${th("strategy", "策略")}
                  ${th("total", "场次")}
                  ${th("win_rate", "胜率")}
                  ${th("avg_gold_spent", "均消费")}
                  ${th("avg_duration_sec", "均时长")}
                </tr>
              </thead>
              <tbody>${rowsHtml}</tbody>
            </table>
          </div>
        </div>
      </section>
    `;
  }

  /* ============================================================
   * H. Covenant Grid (same as v2)
   * ============================================================ */
  function renderCovenantSection(data) {
    const totalMatches = Number((data.totals && data.totals.total_matches) || 0);
    const primList = Array.isArray(data.by_primary_covenant) ? data.by_primary_covenant : [];
    const appList = Array.isArray(data.by_covenant_appearance) ? data.by_covenant_appearance : [];
    const nonStackList = Array.isArray(data.by_non_stack_covenant) ? data.by_non_stack_covenant : [];

    let bodyHtml = "";
    if (covTab === "primary") {
      if (primList.length === 0) {
        bodyHtml = emptyBlockHtml("NO PRIMARY COVENANT", "暂无核心盟约记录", "对局完成并识别主盟约后展示");
      } else {
        bodyHtml = `<div class="cov-grid">${primList
          .map((c) => {
            const col = rateColor(c.win_rate, c.total);
            return `
              <div class="cov-tile" data-tip-kind="bond" data-tip-key="${escapeHtml(c.covenant)}">
                ${gameIcon("bond", c.covenant, 48, { tooltip: false })}
                <div class="cov-tile-info">
                  <div class="cov-tile-head">
                    <span class="cov-tile-name">${escapeHtml(c.covenant)}</span>
                    <span class="cov-tile-cnt">${c.total}局</span>
                  </div>
                  <div class="cov-tile-rate-row">
                    <span class="cov-tile-rate" style="color:${col}">${formatPercent(c.win_rate, 0)}</span>
                    <div class="cov-tile-bar"><div class="cov-tile-bar-fill" style="width:${Math.round(c.win_rate * 100)}%;background:${col}"></div></div>
                  </div>
                  <div class="cov-tile-meta">均 <b>${Math.round(c.avg_stack || 0)}</b> 层 · 最高 <b>${c.max_stack || 0}</b> 层</div>
                </div>
              </div>
            `;
          })
          .join("")}</div>`;
      }
    } else if (covTab === "appearance") {
      if (appList.length === 0) {
        bodyHtml = emptyBlockHtml("NO COVENANT APPEARANCE", "暂无盟约出场统计", "同步森空岛终局盟约后展示");
      } else {
        const maxCnt = Math.max(1, ...appList.map((c) => c.count || 0));
        bodyHtml = `<div class="cov-grid">${appList
          .map((c) => {
            const share = totalMatches > 0 ? c.count / totalMatches : 0;
            const barW = Math.round(((c.count || 0) / maxCnt) * 100);
            return `
              <div class="cov-tile" data-tip-kind="bond" data-tip-key="${escapeHtml(c.covenant)}">
                ${gameIcon("bond", c.covenant, 48, { tooltip: false })}
                <div class="cov-tile-info">
                  <div class="cov-tile-head">
                    <span class="cov-tile-name">${escapeHtml(c.covenant)}</span>
                    <span class="cov-tile-cnt">${c.count}局</span>
                  </div>
                  <div class="cov-tile-rate-row">
                    <span class="cov-tile-rate" style="color:var(--text-2)">${formatPercent(share, 0)}</span>
                    <div class="cov-tile-bar"><div class="cov-tile-bar-fill" style="width:${barW}%;background:var(--rhodes)"></div></div>
                  </div>
                  <div class="cov-tile-meta">均 <b>${Math.round(c.avg_stack || 0)}</b> 层 · 最高 <b>${c.max_stack || 0}</b> 层</div>
                </div>
              </div>
            `;
          })
          .join("")}</div>`;
      }
    } else {
      if (nonStackList.length === 0) {
        bodyHtml = emptyBlockHtml("NO EXTRA COVENANT", "暂无非叠层盟约记录", "对局激活「绝技」「调和」等非叠层盟约后展示");
      } else {
        const maxCnt = Math.max(1, ...nonStackList.map((c) => c.count || 0));
        bodyHtml = `<div class="cov-grid">${nonStackList
          .map((c) => {
            const share = totalMatches > 0 ? c.count / totalMatches : 0;
            const barW = Math.round(((c.count || 0) / maxCnt) * 100);
            return `
              <div class="cov-tile" data-tip-kind="bond" data-tip-key="${escapeHtml(c.covenant)}">
                ${gameIcon("bond", c.covenant, 48, { tooltip: false })}
                <div class="cov-tile-info">
                  <div class="cov-tile-head">
                    <span class="cov-tile-name">${escapeHtml(c.covenant)}</span>
                    <span class="cov-tile-cnt">${c.count}局</span>
                  </div>
                  <div class="cov-tile-rate-row">
                    <span class="cov-tile-rate" style="color:var(--text-2)">${formatPercent(share, 0)}</span>
                    <div class="cov-tile-bar"><div class="cov-tile-bar-fill" style="width:${barW}%;background:var(--cover)"></div></div>
                  </div>
                  <div class="cov-tile-meta">出场占比 <b>${formatPercent(share, 1)}</b></div>
                </div>
              </div>
            `;
          })
          .join("")}</div>`;
      }
    }

    return `
      <section class="section">
        <div class="section-title">
          <div class="section-title-main">
            <h2>盟约表现</h2>
            <span class="section-rule" aria-hidden="true"></span>
          </div>
        </div>
        <div class="card">
          <div class="card-head">
            <div class="card-title-group">
              <h3>盟约分布</h3>
            </div>
            <div class="segmented small" id="ovCovenantTabs">
              <button type="button" data-cov-tab="primary" class="${covTab === "primary" ? "active" : ""}">核心盟约</button>
              <button type="button" data-cov-tab="appearance" class="${covTab === "appearance" ? "active" : ""}">出场频率</button>
              <button type="button" data-cov-tab="non_stack" class="${covTab === "non_stack" ? "active" : ""}">非叠层盟约</button>
            </div>
          </div>
          ${bodyHtml}
        </div>
      </section>
    `;
  }

  /* ============================================================
   * I. Operator Winrates 2-Column Bar List (v2.1 B1)
   * ============================================================ */
  function renderOperatorWinratesSection(data) {
    const hasWinratesField = Array.isArray(data.operator_winrates);
    const list = hasWinratesField
      ? data.operator_winrates
      : Array.isArray(data.top_operators)
      ? data.top_operators
      : [];
    const opRow = (op) => {
              const picks = Number(op.picks || 0);
              const wins = Number(op.wins || 0);
              const wr = Number(op.win_rate || 0);
              const upRate = Number(op.upgrade_rate || 0);
              const col = rateColor(wr, picks);
              const tipHtml =
                `<div class="tip-head"><b>${escapeHtml(op.name)}</b><span class="tip-sub">出场 ${picks} 场</span></div>` +
                `<div class="tip-body">` +
                `胜场 ${wins}/${picks} · 胜率 <b style="color:${col}">${formatPercent(wr, 1)}</b>${picks < 3 ? ' <span class="rt-gray">(样本不足)</span>' : ""}<br>` +
                `精锐率 <b style="color:${COLORS.accent}">${formatPercent(upRate, 1)}</b>` +
                `</div>`;

              return `
                <div class="op-wr-row" data-tip-html="${escapeHtml(tipHtml)}">
                  ${gameIcon("char", op.char_id || op.name, 34, {
                    name: op.name,
                    remote: op.avatar_url,
                    tooltip: false,
                  })}
                  <span class="op-wr-name">${escapeHtml(op.name)}</span>
                  <div class="op-wr-track">
                    <div class="op-wr-fill" style="width:${Math.round(wr * 100)}%;background:${col}"></div>
                  </div>
                  <span class="op-wr-stat"><b style="color:${col}">${formatPercent(wr, 0)}</b> · ${picks} 场</span>
                </div>
              `;
    };
    const fold = foldList(list, "op");
    const opFold = foldButton("op", fold.middle.length, list.length);
    const bodyHtml =
      list.length > 0
        ? `<div class="op-wr-list">${fold.head.map(opRow).join("")}</div>` +
          (opFold ? `<div class="fold-bar">${opFold}</div>` : "") +
          (fold.tail.length ? `<div class="op-wr-list">${fold.tail.map(opRow).join("")}</div>` : "")
        : emptyBlockHtml(
            "NO OPERATOR WINRATES",
            hasWinratesField ? "暂无满 3 场的干员记录" : "暂无常用干员数据",
            hasWinratesField
              ? "筛选范围内上场至少 3 场的干员将按胜率降序展示"
              : "同步终局阵容后统计干员胜率"
          );

    return `
      <section class="section">
        <div class="section-title">
          <div class="section-title-main">
            <h2>干员胜率</h2>
            <span class="section-rule" aria-hidden="true"></span>
          </div>
        </div>
        <div class="card">
          ${bodyHtml}
        </div>
      </section>
    `;
  }

  /* ============================================================
   * Charts Rendering (C, D, E, F)
   * ============================================================ */
  function ensureBondImageLoaded(url, onReady) {
    if (!url) return null;
    let img = bondImgCache.get(url);
    if (!img) {
      img = new Image();
      img.src = url;
      bondImgCache.set(url, img);
    }
    if (!img.complete && typeof onReady === "function") {
      img.addEventListener("load", onReady, { once: true });
    }
    return img;
  }

  function renderTrendChart(data) {
    if (charts.trend) {
      charts.trend.dispose();
      charts.trend = null;
    }
    const dom = el("chartOverviewTrend");
    const source = getTrendSource(data);
    const { points } = resolveTrendPoints(source, trendCov);
    if (!dom || points.length === 0) return;

    const chart = echarts.init(dom, "rhodes", { renderer: "canvas" });
    charts.trend = chart;

    // Build rich icon definitions for covenants present in current points
    const iconKeyMap = new Map();
    const labelRich = {
      val: {
        color: COLORS.text,
        fontFamily: FONTS.num,
        fontSize: 10.5,
        fontWeight: 600,
        lineHeight: 13,
        align: "center",
        padding: [1, 0, 0, 0],
      },
      fb: {
        color: COLORS.text2,
        fontFamily: FONTS.cn,
        fontSize: 10,
        lineHeight: 12,
        align: "center",
      },
    };
    let refreshScheduled = false;
    const scheduleRefresh = () => {
      if (refreshScheduled || charts.trend !== chart) return;
      refreshScheduled = true;
      requestAnimationFrame(() => {
        refreshScheduled = false;
        if (charts.trend === chart && !chart.isDisposed()) {
          chart.getZr().refresh();
        }
      });
    };

    let iconIdx = 0;
    for (const p of points) {
      if (!p.covenant || iconKeyMap.has(p.covenant)) continue;
      const info = lookupAsset("bond", p.covenant);
      const url = (info && (info.local || info.remote)) || "";
      if (url) {
        const key = `b${iconIdx++}`;
        iconKeyMap.set(p.covenant, key);
        const imgObj = ensureBondImageLoaded(url, scheduleRefresh);
        labelRich[key] = {
          width: 15,
          height: 15,
          align: "center",
          backgroundColor: { image: imgObj || url },
        };
      }
    }

    const seriesData = points.map((p) => ({
      value: p.stack,
      covenant: p.covenant,
      richIconKey: iconKeyMap.get(p.covenant) || "",
    }));

    const titleLookup = buildTitleLookup(data.career);

    chart.setOption({
      tooltip: chartTooltip({
        formatter: (ps) => {
          if (!ps || !ps.length) return "";
          const idx = ps[0].dataIndex;
          const pt = points[idx];
          if (!pt) return "";
          const m = pt.match;
          const rows = [
            {
              name: "结果与回合",
              value: `${resultLabel(m.result)} · R${m.final_round ?? 0}`,
              color: m.result === "win" ? COLORS.win : m.result === "loss" ? COLORS.loss : COLORS.muted,
            },
            {
              name: trendCov ? `${pt.covenant} 层数` : `最高盟约 · ${pt.covenant}`,
              value: `${pt.stack} 层`,
              color: COLORS.accent,
            },
          ];
          const otherCovs = Object.entries(m.final_covenants || {})
            .filter(([k, v]) => k !== pt.covenant && Number(v || 0) > 0)
            .sort((a, b) => Number(b[1]) - Number(a[1]))
            .slice(0, 4);
          if (otherCovs.length > 0) {
            rows.push({
              name: "其他盟约",
              value: otherCovs.map(([k, v]) => `${escapeHtml(k)} ${v}`).join(" · "),
              color: COLORS.cover,
            });
          }
          if (m.title_id) {
            rows.push({
              name: "获得称号",
              value: escapeHtml(titleLookup[m.title_id] || m.title_id),
              color: COLORS.text2,
            });
          }
          const foot = `<span>${modeShort(m.mode)} · ${escapeHtml(m.difficulty || "")}</span><b>点击查看详情</b>`;
          return chartTooltipHtml(
            `${escapeHtml(strategyLabel(m.strategy, m.strategy_initiator))} · ${escapeHtml((m.started_at || "").slice(5, 16))}`,
            rows,
            foot
          );
        },
      }),
      grid: { left: 10, right: 16, top: 44, bottom: 8, containLabel: true },
      xAxis: {
        type: "category",
        triggerEvent: true,
        data: points.map((_, i) => String(i)),
        axisLine: { lineStyle: { color: COLORS.lineStrong } },
        axisTick: { show: false },
        axisLabel: {
          interval: 0,
          margin: 10,
          formatter: (val) => {
            const p = points[Number(val)];
            if (!p) return "";
            if (p.match.result === "win") return "{win|}";
            if (p.match.result === "loss") return "{loss|}";
            return "{unk|}";
          },
          rich: {
            win: {
              width: 11,
              height: 11,
              backgroundColor: COLORS.win,
              borderRadius: 1,
            },
            loss: {
              width: 11,
              height: 11,
              backgroundColor: COLORS.loss,
              borderRadius: 1,
            },
            unk: {
              width: 11,
              height: 11,
              backgroundColor: COLORS.muted,
              borderRadius: 1,
            },
          },
        },
      },
      yAxis: {
        type: "value",
        min: 0,
        minInterval: 1,
        axisLabel: { color: COLORS.muted, fontFamily: FONTS.num },
        splitLine: { lineStyle: { color: COLORS.line, type: "dashed" } },
      },
      series: [
        {
          name: trendCov ? `${trendCov} 叠层` : "最高叠层",
          type: "line",
          ...window.SH.core.growthCurveStyle(),
          label: {
            show: true,
            position: "top",
            distance: 4,
            formatter: (params) => {
              const d = params.data || {};
              if (d.richIconKey) {
                return `{${d.richIconKey}|}\n{val|${d.value}}`;
              }
              return `{fb|${d.covenant || ""}}\n{val|${d.value}}`;
            },
            rich: labelRich,
          },
          labelLayout: {
            hideOverlap: true,
          },
          data: seriesData,
        },
      ],
    });

    const navigateByIdx = (idx) => {
      const pt = points[idx];
      if (pt && pt.match && pt.match.match_id) {
        window.SH.router.go(`#/matches/${encodeURIComponent(pt.match.match_id)}`);
      }
    };

    chart.off("click");
    chart.on("click", (p) => {
      if (p.componentType === "xAxis") {
        const idx = Number(p.value);
        if (Number.isInteger(idx)) navigateByIdx(idx);
        return;
      }
      if (typeof p.dataIndex === "number") {
        navigateByIdx(p.dataIndex);
      }
    });

    const zr = chart.getZr();
    zr.off("click");
    zr.on("click", (e) => {
      if (e.target || !points.length) return;
      const pt = [e.offsetX, e.offsetY];
      if (!chart.containPixel("grid", pt)) return;
      const coord = chart.convertFromPixel({ gridIndex: 0 }, pt);
      const rawIdx = Array.isArray(coord) ? coord[0] : coord;
      const idx = typeof rawIdx === "number" ? Math.round(rawIdx) : -1;
      navigateByIdx(idx);
    });
  }

  function renderProfileChart(data) {
    const dom = el("chartOverviewProfile");
    const cntMap = data.career && data.career.title_type_cnt;
    if (!dom || !cntMap || typeof cntMap !== "object") return;

    const values = PROFILE_AXES.map((a) => Number(cntMap[a.key] || 0));
    const maxVal = Math.max(1, ...values);
    const valByLabel = Object.fromEntries(PROFILE_AXES.map((a, idx) => [a.label, values[idx]]));

    const chart = echarts.init(dom, "rhodes", { renderer: "canvas" });
    charts.profile = chart;

    chart.setOption({
      tooltip: chartTooltip({
        trigger: "item",
        axisPointer: undefined,
        formatter: () => {
          const rows = PROFILE_AXES.map((a, idx) => ({
            name: a.label,
            value: `${values[idx]} 次`,
            color: values[idx] === maxVal ? COLORS.accent : COLORS.text2,
          }));
          return chartTooltipHtml("森空岛六维称号分布", rows);
        },
      }),
      radar: {
        shape: "polygon",
        splitNumber: 4,
        startAngle: 90,
        center: ["50%", "52%"],
        radius: "58%",
        axisNameGap: 9,
        indicator: PROFILE_AXES.map((a) => ({ name: a.label, max: maxVal })),
        axisLine: { lineStyle: { color: COLORS.line, width: 1 } },
        splitLine: { lineStyle: { color: COLORS.line, width: 1 } },
        splitArea: {
          show: true,
          areaStyle: { color: ["rgba(255,255,255,0.02)", "transparent"] },
        },
        axisName: {
          formatter: (name) => `{lbl|${name}}\n{val|${valByLabel[name] ?? 0}}`,
          rich: {
            lbl: {
              color: COLORS.text2,
              fontSize: 11,
              lineHeight: 15,
              align: "center",
            },
            val: {
              color: COLORS.accent,
              fontFamily: FONTS.num,
              fontSize: 12,
              fontWeight: 700,
              lineHeight: 15,
              align: "center",
            },
          },
        },
      },
      series: [
        {
          name: "六维评价",
          type: "radar",
          symbol: "rect",
          symbolSize: 4,
          itemStyle: { color: COLORS.accent, borderColor: COLORS.surface, borderWidth: 1 },
          lineStyle: { color: COLORS.accent, width: 2 },
          areaStyle: { color: COLORS.accentDim },
          data: [{ name: "官方六维", value: values }],
        },
      ],
    });
  }

  function renderEliminationChart(data) {
    const dom = el("chartOverviewElimination");
    const dist = Array.isArray(data.round_distribution) ? data.round_distribution : [];
    if (!dom || dist.length === 0) return;

    const chart = echarts.init(dom, "rhodes", { renderer: "canvas" });
    charts.elimination = chart;

    const labels = dist.map((d) => `R${d.round}`);
    const peak = analyzeEliminationPeak(dist);

    const series = [
      {
        name: "败局",
        type: "bar",
        stack: "dist",
        barMaxWidth: 14,
        itemStyle: { color: COLORS.loss, borderRadius: 0 },
        data: dist.map((d) => Number(d.losses || 0)),
      },
      {
        name: "胜局",
        type: "bar",
        stack: "dist",
        barMaxWidth: 14,
        itemStyle: { color: COLORS.win, borderRadius: 0 },
        data: dist.map((d) => Number(d.wins || 0)),
      },
    ];

    if (peak.hasLoss) {
      series.push({
        id: "elim-mode-band",
        type: "line",
        data: [],
        silent: true,
        tooltip: { show: false },
        animation: false,
        markArea: {
          silent: true,
          itemStyle: { color: hexOrCssWithAlpha(COLORS.loss, 0.12) },
          data: [[{ xAxis: peak.leftIdx - 0.45 }, { xAxis: peak.rightIdx + 0.45 }]],
        },
      });
    }

    chart.setOption({
      tooltip: chartTooltip({
        formatter: (ps) => {
          if (!ps || !ps.length) return "";
          const d = dist[ps[0].dataIndex];
          if (!d) return "";
          const tot = Number(d.wins || 0) + Number(d.losses || 0);
          return chartTooltipHtml(
            `第 ${d.round} 回合结束`,
            [
              { name: "败局止步", value: `${d.losses || 0} 局`, color: COLORS.loss },
              { name: "胜局通关", value: `${d.wins || 0} 局`, color: COLORS.win },
            ],
            `<span>合计</span><b>${tot} 局</b>`
          );
        },
      }),
      grid: { left: 8, right: 8, top: 14, bottom: 4, containLabel: true },
      xAxis: {
        type: "category",
        data: labels,
        axisLine: { lineStyle: { color: COLORS.lineStrong } },
        axisTick: { show: false },
        axisLabel: { color: COLORS.muted, fontFamily: FONTS.num, fontSize: 11 },
      },
      yAxis: {
        type: "value",
        min: 0,
        minInterval: 1,
        axisLabel: { color: COLORS.muted, fontFamily: FONTS.num },
        splitLine: { lineStyle: { color: COLORS.line, type: "dashed" } },
      },
      series,
    });
  }

  function renderTierTimingChart(data) {
    const dom = el("chartOverviewTierTiming");
    const tt = data.tier_timing;
    if (!dom || !tt || !Array.isArray(tt.curve) || tt.curve.length === 0) return;

    const chart = echarts.init(dom, "rhodes", { renderer: "canvas" });
    charts.tierTiming = chart;

    const curve = tt.curve;
    const labels = curve.map((c) => `R${c.round}`);

    chart.setOption({
      tooltip: chartTooltip({
        axisPointer: { type: "line", lineStyle: { color: hexOrCssWithAlpha(COLORS.accent, 0.5) } },
        formatter: (ps) => {
          if (!ps || !ps.length) return "";
          const c = curve[ps[0].dataIndex];
          if (!c) return "";
          const rows = [];
          if (c.win_avg_tier != null) {
            rows.push({
              name: `胜局均本 (${c.win_n}局)`,
              value: `${Number(c.win_avg_tier).toFixed(2)} 本`,
              color: COLORS.win,
            });
          }
          if (c.loss_avg_tier != null) {
            rows.push({
              name: `败局均本 (${c.loss_n}局)`,
              value: `${Number(c.loss_avg_tier).toFixed(2)} 本`,
              color: COLORS.loss,
            });
          }
          return chartTooltipHtml(`第 ${c.round} 回合平均商店等级`, rows);
        },
      }),
      grid: { left: 8, right: 10, top: 14, bottom: 4, containLabel: true },
      xAxis: {
        type: "category",
        data: labels,
        axisLine: { lineStyle: { color: COLORS.lineStrong } },
        axisTick: { show: false },
        axisLabel: { color: COLORS.muted, fontFamily: FONTS.num, fontSize: 11 },
      },
      yAxis: {
        type: "value",
        min: 1,
        max: 6,
        interval: 1,
        axisLabel: { color: COLORS.muted, fontFamily: FONTS.num, formatter: "{value}本" },
        splitLine: { lineStyle: { color: COLORS.line, type: "dashed" } },
      },
      series: [
        {
          name: "胜局",
          type: "line",
          smooth: false,
          connectNulls: true,
          symbol: "emptyCircle",
          symbolSize: 5,
          lineStyle: { color: COLORS.win, width: 2 },
          itemStyle: { color: COLORS.win },
          data: curve.map((c) => (c.win_avg_tier != null ? Number(c.win_avg_tier) : null)),
        },
        {
          name: "败局",
          type: "line",
          smooth: false,
          connectNulls: true,
          symbol: "emptyCircle",
          symbolSize: 5,
          lineStyle: { color: COLORS.loss, width: 2 },
          itemStyle: { color: COLORS.loss },
          data: curve.map((c) => (c.loss_avg_tier != null ? Number(c.loss_avg_tier) : null)),
        },
      ],
    });
  }

  /* ============================================================
   * Render orchestration & events
   * ============================================================ */
  function rerenderTrendOnly() {
    if (!lastData) return;
    const card = el("ovTrendCard");
    if (!card) return;
    card.innerHTML = renderTrendCardInner(lastData);
    renderTrendChart(lastData);
  }

  function closeTrendMenu() {
    if (!trendMenuOpen) return;
    trendMenuOpen = false;
    const dd = el("trendCovDropdown");
    const menu = el("trendCovMenu");
    const trigger = el("trendCovTrigger");
    if (dd) dd.classList.remove("open");
    if (menu) menu.classList.add("hidden");
    if (trigger) trigger.setAttribute("aria-expanded", "false");
  }

  function renderLowerOnly() {
    if (!lastData) return;
    const slot = el("overviewLowerSlot");
    if (!slot) return;
    slot.innerHTML = [
      renderStrategySection(lastData),
      renderCovenantSection(lastData),
      renderOperatorWinratesSection(lastData),
    ].join("");
  }

  function renderOverview(data) {
    disposeCharts();
    const root = el("overviewRoot");
    if (!root) return;
    root.innerHTML = [
      renderCareerBanner(data),
      renderKpiStrip(data),
      renderRecentAndProfile(data),
      renderEliminationAndTierTiming(data),
      '<div id="overviewLowerSlot" class="overview-lower-slot"></div>',
    ].join("");

    renderLowerOnly();
    renderTrendChart(data);
    renderProfileChart(data);
    renderEliminationChart(data);
    renderTierTimingChart(data);
    replayStagger(root);
  }

  async function refresh() {
    const api = getApi();
    if (!api) return;
    const f = window.SH.store.state.filters;
    const data = await api.get_overview_stats(f.mode, f.difficulty, f.strategy, f.include_demo);
    if (!data) return;
    lastData = data;
    if (data.filter_options) {
      window.SH.store.setFilterOptions(data.filter_options);
    }
    renderOverview(data);
  }

  function bindEvents() {
    if (bound) return;
    bound = true;

    const root = el("overviewRoot");
    if (root) {
      root.addEventListener("click", (e) => {
        const triggerBtn = e.target.closest("#trendCovTrigger");
        if (triggerBtn) {
          e.stopPropagation();
          trendMenuOpen = !trendMenuOpen;
          const dd = el("trendCovDropdown");
          const menu = el("trendCovMenu");
          if (dd) dd.classList.toggle("open", trendMenuOpen);
          if (menu) menu.classList.toggle("hidden", !trendMenuOpen);
          triggerBtn.setAttribute("aria-expanded", trendMenuOpen ? "true" : "false");
          return;
        }
        const covOptBtn = e.target.closest("button[data-trend-cov]");
        if (covOptBtn) {
          e.stopPropagation();
          const nextCov = covOptBtn.dataset.trendCov || "";
          trendMenuOpen = false;
          if (nextCov !== trendCov) {
            trendCov = nextCov;
            rerenderTrendOnly();
          } else {
            closeTrendMenu();
          }
          return;
        }
        if (trendMenuOpen && !e.target.closest("#trendCovDropdown")) {
          closeTrendMenu();
        }
        const goEl = e.target.closest("[data-go-match]");
        if (goEl && goEl.dataset.goMatch) {
          window.SH.router.go(`#/matches/${encodeURIComponent(goEl.dataset.goMatch)}`);
          return;
        }
        if (e.target.closest("#connectSklandBtn")) {
          window.SH.store.syncSkland();
          return;
        }
        const foldBtn = e.target.closest("button[data-fold]");
        if (foldBtn) {
          expanded[foldBtn.dataset.fold] = !expanded[foldBtn.dataset.fold];
          renderLowerOnly();
          return;
        }
        const sortTh = e.target.closest("th[data-sort-key]");
        if (sortTh) {
          const k = sortTh.dataset.sortKey;
          if (stratSort.key === k) {
            stratSort.dir = stratSort.dir === "desc" ? "asc" : "desc";
          } else {
            stratSort = { key: k, dir: k === "strategy" ? "asc" : "desc" };
          }
          renderLowerOnly();
          return;
        }
        const stratTr = e.target.closest("tr[data-select-strategy]");
        if (stratTr) {
          const name = stratTr.dataset.selectStrategy || "";
          const cur = window.SH.store.state.filters.strategy || "";
          window.SH.store.setFilter({ strategy: cur === name ? "" : name });
          return;
        }
        const covBtn = e.target.closest("button[data-cov-tab]");
        if (covBtn && covBtn.dataset.covTab !== covTab) {
          covTab = covBtn.dataset.covTab;
          renderLowerOnly();
        }
      });
    }

    document.addEventListener("click", (e) => {
      if (trendMenuOpen && !e.target.closest("#trendCovDropdown")) {
        closeTrendMenu();
      }
    });

    window.SH.store.subscribe((_st, ev) => {
      if ((ev === "filters" || ev === "synced") && window.SH.router.current().view === "overview") {
        refresh();
      }
    });
  }

  function onEnter() {
    refresh();
  }

  function resize() {
    for (const c of Object.values(charts)) {
      if (c) c.resize();
    }
  }

  function init() {
    bindEvents();
  }

  window.SH.overview = {
    init,
    refresh,
    onEnter,
    resize,
    getData: () => lastData,
  };
})();
