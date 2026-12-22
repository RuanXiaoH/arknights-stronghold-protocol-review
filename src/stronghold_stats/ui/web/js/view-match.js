(() => {
  "use strict";

  window.SH = window.SH || {};
  const {
    COLORS,
    FONTS,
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
    strategyLabel,
    gameIcon,
    chartTooltip,
    chartTooltipHtml,
    hexOrCssWithAlpha,
    emptyBlockHtml,
    replayStagger,
  } = window.SH.core;

  /* ============================================================
   * State & timeline chart constants
   * ============================================================ */
  const TIMELINE_GROUP = "match-timeline";
  const TIMELINE_GRID = { left: 48, right: 44, top: 30, bottom: 24, containLabel: false };

  const state = {
    matches: [],
    detailCache: {},
    currentMatch: null,
    selectedRound: null,
    growthSelectedCovs: [],
    listDirty: true,
    charts: { economy: null, defense: null, growth: null },
  };

  /* ============================================================
   * Match list
   * ============================================================ */
  function renderEmptyState(filtered) {
    const empty = el("emptyState");
    const title = empty.querySelector("h2");
    const desc = empty.querySelector("p");
    if (filtered) {
      title.textContent = "未找到匹配的对局";
      desc.textContent = "清空搜索条件或切换模式筛选后重试。";
    } else {
      title.textContent = "暂无对局记录";
      desc.textContent = "完成一局卫戍协议后，赛后总结会自动出现在这里。";
    }
    empty.classList.remove("hidden");
    el("detailView").classList.add("hidden");
  }

  async function loadMatchList(preferredMatchId = null) {
    const api = getApi();
    if (!api) return;
    const f = window.SH.store.state.filters;
    const items = await api.list_matches(
      f.strategy,
      f.mode,
      f.include_demo,
      f.difficulty,
      "",
      false
    );
    state.listDirty = false;
    state.matches = items || [];
    renderMatchList();

    if (state.matches.length === 0) {
      state.currentMatch = null;
      renderEmptyState(Boolean(f.strategy.trim() || f.mode || f.difficulty));
      return;
    }

    let targetId = null;
    if (preferredMatchId && state.matches.some((m) => m.match_id === preferredMatchId)) {
      targetId = preferredMatchId;
    } else if (preferredMatchId) {
      // Allow opening a specific match_id from overview even if current filter excludes it
      const direct = await api.get_match_detail(preferredMatchId);
      if (direct) {
        await applyMatchDetail(direct);
        return;
      }
    }
    if (!targetId) {
      const stillExists =
        state.currentMatch &&
        state.matches.some((m) => m.match_id === state.currentMatch.match_id);
      targetId = stillExists ? state.currentMatch.match_id : state.matches[0].match_id;
    }
    await selectMatch(targetId);
  }

  function localDateKey(d) {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  function formatDateGroupLabel(dateStr, todayKey, yesterdayKey) {
    if (!dateStr) return "未知日期";
    if (dateStr === todayKey) return `今天 · ${dateStr.slice(5)}`;
    if (dateStr === yesterdayKey) return `昨天 · ${dateStr.slice(5)}`;
    return dateStr;
  }

  function buildMatchCardCovenants(item) {
    const cached = state.detailCache[item.match_id];
    const entries = [];
    const seen = new Set();

    if (cached && cached.final_covenants && Object.keys(cached.final_covenants).length > 0) {
      const sorted = Object.entries(cached.final_covenants).sort((a, b) => {
        if (a[0] === item.primary_covenant) return -1;
        if (b[0] === item.primary_covenant) return 1;
        return b[1] - a[1];
      });
      for (const [name, stack] of sorted) {
        if (!name || seen.has(name)) continue;
        seen.add(name);
        entries.push({
          name,
          stack: stack > 0 ? stack : null,
          primary: name === item.primary_covenant,
          active: true,
        });
      }
    } else if (item.primary_covenant) {
      const pStack = item.summary && item.summary.final_primary_stack ? item.summary.final_primary_stack : null;
      seen.add(item.primary_covenant);
      entries.push({
        name: item.primary_covenant,
        stack: pStack,
        primary: true,
        active: true,
      });
    }

    for (const extra of item.active_non_stack_covenants || []) {
      if (!extra || seen.has(extra)) continue;
      seen.add(extra);
      entries.push({ name: extra, stack: null, primary: false, active: true });
    }
    return entries;
  }

  function renderMatchList() {
    const listEl = el("matchList");
    const total = state.matches.length;
    const wins = state.matches.filter((m) => m.result === "win").length;
    const wr = total > 0 ? wins / total : 0;
    const wrColor = rateColor(wr, total);

    const summaryEl = el("matchListSummary");
    if (summaryEl) {
      summaryEl.innerHTML = `共 <b>${total}</b> 局 · 胜率 <b style="color:${wrColor}"${total < 3 ? ' title="样本不足"' : ""}>${formatPercent(wr, 0)}</b>`;
    }
    const badgeEl = el("matchCountBadge");
    if (badgeEl) badgeEl.textContent = `${wins}胜 ${total - wins}负`;

    listEl.innerHTML = "";
    if (total === 0) {
      listEl.innerHTML = `
        <div class="match-list-empty">
          <span>当前筛选下暂无对局</span>
        </div>
      `;
      return;
    }

    const now = new Date();
    const todayKey = localDateKey(now);
    const yest = new Date(now.getTime() - 86400000);
    const yesterdayKey = localDateKey(yest);

    // Group preserving existing reverse-chronological order
    const groups = [];
    const byDate = new Map();
    for (const item of state.matches) {
      const dk = (item.started_at || "").slice(0, 10);
      if (!byDate.has(dk)) {
        const grp = { dateKey: dk, items: [] };
        byDate.set(dk, grp);
        groups.push(grp);
      }
      byDate.get(dk).items.push(item);
    }

    for (const grp of groups) {
      const header = document.createElement("div");
      header.className = "match-date-group";
      header.innerHTML = `
        <span class="match-date-label">${escapeHtml(formatDateGroupLabel(grp.dateKey, todayKey, yesterdayKey))}</span>
      `;
      listEl.appendChild(header);

      for (const item of grp.items) {
        const active = state.currentMatch && state.currentMatch.match_id === item.match_id;
        const resCls = item.result === "win" ? "win" : item.result === "loss" ? "loss" : "";
        const stratDisplay = strategyLabel(item.strategy, item.strategy_initiator);
        const card = document.createElement("div");
        card.className = `match-item${resCls ? ` ${resCls}` : ""}${active ? " active" : ""}`;

        const timeShort = (item.started_at || "").slice(5, 16);
        const metaParts = [
          modeShort(item.mode),
          item.difficulty || (item.has_network ? "" : "常规模拟"),
          timeShort,
        ].filter(Boolean);

        const stratIconHtml = gameIcon("strategy", item.strategy || "", 36, {
          initiator: item.strategy_initiator || "",
          tooltip: true,
        });

        const covs = buildMatchCardCovenants(item);
        const shownCovs = covs.slice(0, 4);
        const overflowCnt = Math.max(0, covs.length - 4);
        const covIconsHtml = shownCovs
          .map((c) =>
            gameIcon("bond", c.name, 22, {
              stack: c.stack,
              primary: c.primary,
              active: c.active,
              tooltip: true,
            })
          )
          .join("");

        const badgesHtml = [
          item.has_network ? '<span class="tag ok">抓包</span>' : "",
          item.is_demo ? '<span class="match-demo-mini">演示</span>' : "",
          !item.has_local_rounds ? '<span class="match-summary-only">仅概要</span>' : "",
        ].join("");

        const hasBottomRow = Boolean(covIconsHtml || badgesHtml);

        card.innerHTML = `
          <div class="match-card-main">
            ${stratIconHtml}
            <div class="match-card-body">
              <div class="match-row-top">
                <div class="match-title">${escapeHtml(stratDisplay)}</div>
                <div class="match-right-status">
                  <span class="match-result ${resCls}">${resultLabel(item.result)}</span>
                  <span class="match-round num">R${item.final_round ?? 0}</span>
                </div>
              </div>
              <div class="match-meta">${metaParts
                .map((part) => `<span class="match-meta-item">${escapeHtml(part)}</span>`)
                .join("")}</div>
            </div>
          </div>
          ${
            hasBottomRow
              ? `<div class="match-row-covs">
                   <div class="match-cov-icons">
                     ${covIconsHtml}
                     ${overflowCnt > 0 ? `<span class="match-cov-more">+${overflowCnt}</span>` : ""}
                   </div>
                   <div class="match-card-badges">${badgesHtml}</div>
                 </div>`
              : ""
          }
        `;
        card.addEventListener("click", () => {
          window.SH.router.go(`#/matches/${encodeURIComponent(item.match_id)}`);
        });
        listEl.appendChild(card);
      }
    }
  }

  function clearRoundPanel() {
    snapshotToken++;
    el("roundDetail").innerHTML = '<div class="snapshot-placeholder">暂无回合数据</div>';
    const img = el("snapshotImg");
    img.classList.add("hidden");
    img.classList.remove("snap-fade");
    img.removeAttribute("src");
    const badge = el("snapshotBadge");
    if (badge) badge.classList.add("hidden");
    const placeholder = el("snapshotPlaceholder");
    placeholder.textContent = "暂无回合数据";
    placeholder.classList.remove("hidden");
  }

  async function applyMatchDetail(detail) {
    if (detail && detail.match_id) {
      state.detailCache[detail.match_id] = detail;
    }
    state.currentMatch = detail;
    const rounds = detail.rounds || [];
    state.selectedRound = rounds.length > 0 ? rounds[rounds.length - 1].round_num : null;
    const availCovs = getMatchGrowthCovenants(detail);
    state.growthSelectedCovs = availCovs.length > 0 ? [availCovs[0].name] : [];
    renderMatchList();
    renderMatchDetail(detail);

    if (state.selectedRound != null) {
      await selectRound(state.selectedRound, { scroll: false, skipCharts: true });
    } else {
      clearRoundPanel();
    }
  }

  async function selectMatch(matchId) {
    const api = getApi();
    if (!api) return;
    const detail = await api.get_match_detail(matchId);
    if (!detail) return;
    await applyMatchDetail(detail);
  }

  /* ============================================================
   * Match detail
   * ============================================================ */
  function renderMatchDetail(match) {
    el("emptyState").classList.add("hidden");
    el("detailView").classList.remove("hidden");

    const hasRounds = Array.isArray(match.rounds) && match.rounds.length > 0;

    const summary = window.SH.networkTrends.render(el("networkTrends"), match);
    window.SH.lineup.render(el("networkRounds"), match);
    renderHero(match, summary);
    renderFinalSquad(match);
    renderConfig(match);
    el("matchConfig").classList.toggle("hidden", !!match.network &&
      ![match.opening_covenants, match.banned_core_covenants, match.banned_extra_covenants].some(x => x?.length));
    el("snapshotTrends").classList.toggle("hidden", !hasRounds || !!match.network);

    const bundleEl = el("localRoundsBundle");
    const noticeEl = el("noRoundsNotice");
    // Captured matches use the network round review instead of the screenshot rounds.
    if (bundleEl) bundleEl.classList.toggle("hidden", !hasRounds || !!match.network);
    if (noticeEl) {
      noticeEl.classList.toggle("hidden", hasRounds || !!match.network);
      if (!hasRounds) {
        noticeEl.innerHTML = `
          <div class="no-rounds-icon viewfinder">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 3v18h18"/><path d="m7 15 4-4 3 3 5-6"/></svg>
          </div>
          <div class="no-rounds-title">本局仅有森空岛概要数据，无本地逐回合记录</div>
        `;
      }
    }

    if (hasRounds && !match.network) {
      renderCharts(match);
      renderRoundStrip(match);
      renderRoundTable(match);
    }

    replayStagger(el("detailView"));
  }

  const defenseFields = ["leaked", "assist_kills", "rescued", "remaining", "hp_cost"];

  function defenseTotals(report) {
    const regular = report.rows.filter(r => !r.boss);
    return defenseFields.map(k => regular.length && regular.every(r => r[k] != null)
      ? regular.reduce((sum, r) => sum + r[k], 0) : null);
  }

  /* ============================================================
   * Final squad + Boss damage (damage bars sit under each operator)
   * ============================================================ */
  function damageRows(match) {
    const raw = Array.isArray(match && match.damage_stats) ? match.damage_stats : [];
    return raw
      .filter((r) => r && typeof r === "object" && Number.isFinite(Number(r.damage)))
      .map((r) => ({
        char_id: String(r.char_id || ""),
        name: String(r.name || r.char_id || "未知"),
        damage: Math.max(0, Number(r.damage || 0)),
        dps: r.dps != null && Number.isFinite(Number(r.dps)) ? Number(r.dps) : null,
      }));
  }

  // Captured boss rounds, each with its own damage list (R14 and R15 are fought separately).
  function damageByRound(match) {
    const raw = (match && match.network && match.network.damage) || {};
    return Object.keys(raw)
      .map(Number)
      .filter(Number.isFinite)
      .sort((a, b) => a - b)
      .map((round) => ({
        round,
        // Own total (operators + unattributed) and the teammates' totals by seat.
        own: Math.max(0, Number(raw[round].total || 0)),
        team: Object.values(raw[round].teammates || {}).reduce((a, v) => a + Math.max(0, Number(v) || 0), 0),
        rows: (raw[round].units || []).map((u) => ({
          char_id: String(u.char_id || ""),
          name: String(u.name || u.char_id || "未知"),
          damage: Math.max(0, Number(u.damage || 0)),
          dps: u.dps != null && Number.isFinite(Number(u.dps)) ? Number(u.dps) : null,
        })),
      }))
      .filter((r) => r.rows.length);
  }

  function covenantsAtRound(match, round) {
    const row = (match.network?.rows || []).find((r) => r.number === round);
    const names = match.network?.catalog?.bonds || {};
    const stacked = {};
    const plain = [];
    for (const [id, b] of Object.entries(row?.shop?.battle_bonds || {})) {
      if (!b.active) continue;
      const name = names[id] || `盟约 #${id}`;
      if (b.permanent > 0) stacked[name] = b.permanent;
      else plain.push(name);
    }
    return { stacked, plain };
  }

  function shortNumber(v) {
    const n = Number(v) || 0;
    if (n >= 1e8) return `${(n / 1e8).toFixed(2)}<small>亿</small>`;
    if (n >= 1e4) return `${(n / 1e4).toFixed(n >= 1e6 ? 0 : 1)}<small>万</small>`;
    return Math.round(n).toLocaleString();
  }

  // Rebuild a squad from a battle-start lineup: the given round, or the last one recorded.
  function squadFromCapture(match, round) {
    const rows = match.network?.rows || [];
    const last = [...rows].reverse().find((r) => r.shop?.lineup?.board?.length && (round == null || r.number === round));
    if (!last) return [];
    const cat = match.network.catalog || {};
    const units = cat.units || {}, products = cat.products || {};
    return last.shop.lineup.board.map((u) => {
      const info = units[u.code] || {};
      return {
        char_id: info.char_id || "",
        name: info.name || products[u.code] || `干员 #${u.code}`,
        is_upgraded: !!info.elite,
        equips: u.equipment.map((code) => ({ name: products[code] || `装备 #${code}` })),
      };
    });
  }

  // Older Skland syncs filed 0-layer stacking covenants as non-stacking; only these four really are.
  const NON_STACKING_COVENANTS = new Set(["绝技", "协防干员", "调和", "独行"]);

  function renderFinalSquad(match, pickRound) {
    const sec = el("finalSquadSection");
    if (!sec) return;
    sec.classList.remove("hidden");

    // Per boss round when the capture has it; the last boss round is shown first.
    const rounds = damageByRound(match);
    const current = rounds.find((r) => r.round === pickRound) || rounds[rounds.length - 1] || null;
    const capturedRound = current?.round ?? match.final_round;
    const battleSquad = squadFromCapture(match, capturedRound);
    const useBattle = battleSquad.length > 0 && (current || !match.capture_final_squad);
    // An earlier boss round shows the lineup it was fought with, so the title names that round.
    const earlier = useBattle && current && current !== rounds[rounds.length - 1];
    const finalSquad = match.final_squad || [];
    const squad = useBattle ? battleSquad : finalSquad.length ? finalSquad : squadFromCapture(match);
    const roundCovs = useBattle && current && match.network?.rows
      .some((r) => r.number === current.round && r.shop?.battle_bonds)
      ? covenantsAtRound(match, current.round)
      : null;
    const finalCovs = Object.entries(roundCovs ? roundCovs.stacked : match.final_covenants || {}).sort((a, b) => {
      if (a[0] === match.primary_covenant) return -1;
      if (b[0] === match.primary_covenant) return 1;
      return b[1] - a[1];
    });
    const nonStack = roundCovs
      ? roundCovs.plain
      : Array.isArray(match.active_non_stack_covenants)
        ? match.active_non_stack_covenants.filter((name) => NON_STACKING_COVENANTS.has(name))
        : [];
    const boss = (match.boss_name || "").trim();
    const secretBoss = (match.secret_boss_name || "").trim();

    // Damage, matched to squad members by char_id; the rest is listed apart.
    const damage = current ? current.rows : damageRows(match);
    const totalDmg = damage.reduce((acc, r) => acc + r.damage, 0);
    const maxDmg = Math.max(1, ...damage.map((r) => r.damage));
    const used = new Set();
    const members = squad
      .filter((u) => u && typeof u === "object")
      .map((u) => {
        // Each damage row goes to one member, so two copies of an operator get one row each.
        // Some operators (e.g. 阿米娅) have a different char_id in the capture, so fall back to the name.
        const d =
          (u.char_id && damage.find((r) => !used.has(r) && r.char_id === u.char_id)) ||
          damage.find((r) => !used.has(r) && r.name.replace(/^精锐/, "") === String(u.name || "").replace(/^精锐/, ""));
        if (d) used.add(d);
        return { u, d };
      });
    if (damage.length) members.sort((a, b) => (b.d?.damage ?? -1) - (a.d?.damage ?? -1));
    const extra = damage.filter((r) => !used.has(r));

    // Share of the team's boss damage dealt by this player (co-op only; solo is always 100%).
    const teamTotal = current ? current.own + current.team : 0;
    const share = current && current.team > 0 && teamTotal > 0 ? current.own / teamTotal : null;
    const headTags = [
      share != null
        ? `<span class="tag tag-share" title="本方 ${Math.round(current.own).toLocaleString()} / 全队 ${Math.round(teamTotal).toLocaleString()}">本方伤害占全队 <b>${(share * 100).toFixed(1)}%</b></span>`
        : "",
      !useBattle && !finalSquad.length && squad.length ? '<span class="tag">最近一次开战阵容</span>' : "",
      totalDmg > 0
        ? `<span class="tag ok">${current ? `第 ${current.round} 回合伤害` : "Boss 总伤害"} ${Math.round(totalDmg).toLocaleString()}</span>`
        : "",
    ].join("");

    const hasAny = Boolean(squad.length || finalCovs.length || nonStack.length || boss || secretBoss || damage.length);
    if (!hasAny) {
      if (match.network) {
        sec.classList.add("hidden");
        return;
      }
      sec.innerHTML = `
        <div class="card-head"><div class="card-title-group"><h2>最终阵容</h2></div></div>
        ${emptyBlockHtml("", "暂无终局阵容与盟约数据", "同步森空岛记录后显示")}
      `;
      return;
    }

    const unitHtml = ({ u, d }) => {
      const name = u.name || u.char_id || "未知";
      const cid = u.char_id || name;
      const tier = Number(u.chess_level || u.tier || 0);
      const upgraded = Boolean(u.is_upgraded || u.elite);
      const equips = Array.isArray(u.equips) ? u.equips : [];
      const tipRows = [];
      if (tier > 0) tipRows.push(`${tier} 阶干员${upgraded ? " · 精锐" : ""}`);
      else if (upgraded) tipRows.push("精锐");
      if (u.skill_name) tipRows.push(`技能：${escapeHtml(u.skill_name)}`);
      if (u.module_name) tipRows.push(`模组：${escapeHtml(u.module_name)}`);
      if (equips.length > 0) {
        tipRows.push(`装备：${equips.map((e) => escapeHtml(e.name || "")).filter(Boolean).join(" / ")}`);
      }
      if (d) {
        tipRows.push(`Boss 伤害：${Math.round(d.damage).toLocaleString()}（${((d.damage / totalDmg) * 100).toFixed(1)}%）`);
        if (d.dps != null) tipRows.push(`DPS：${Math.round(d.dps).toLocaleString()}`);
      }
      const tipHtml =
        `<div class="tip-head"><b>${escapeHtml(name)}</b>${upgraded ? `<span class="tip-sub" style="color:${COLORS.accent}">精锐</span>` : ""}</div>` +
        (tipRows.length ? `<div class="tip-body">${tipRows.join("<br>")}</div>` : "");
      const equipIcons = equips
        .slice(0, 3)
        .map((eq) =>
          gameIcon("item", (eq.name || eq.item_id || "").replace(/^精锐/, ""), 18, {
            name: eq.name || "",
            remote: eq.icon_url || "",
            effect: eq.effect_desc || "",
            tooltip: true,
            className: /^精锐/.test(eq.name || "") || eq.is_golden || eq.elite ? "is-elite" : "",
          })
        )
        .join("");
      const dmgHtml = damage.length
        ? `<div class="squad-dmg${d && d.damage === maxDmg ? " is-top" : ""}">
             <div class="squad-dmg-bar"><i style="width:${d ? ((d.damage / maxDmg) * 100).toFixed(1) : 0}%"></i></div>
             <div class="squad-dmg-val">${d ? shortNumber(d.damage) : "—"}</div>
             ${d && d.dps != null ? `<div class="squad-dmg-dps">DPS ${Math.round(d.dps).toLocaleString()}</div>` : ""}
           </div>`
        : "";
      return `
        <div class="squad-unit${upgraded ? " is-upgraded" : ""}${damage.length ? " has-dmg" : ""}" data-tip-html="${escapeHtml(tipHtml)}">
          ${gameIcon("char", cid, 54, { name, remote: u.avatar_url || "", shopLevel: tier, upgraded, tooltip: false })}
          <div class="squad-unit-name">${escapeHtml(name)}</div>
          <div class="squad-equips">${equipIcons}</div>
          ${dmgHtml}
        </div>
      `;
    };

    const squadHtml = members.length ? `<div class="squad-operators">${members.map(unitHtml).join("")}</div>` : "";
    const extraHtml = extra.length
      ? `<div class="squad-dmg-extra">另计伤害：${extra
          .map((r) => `${escapeHtml(r.name)} ${Math.round(r.damage).toLocaleString()}`)
          .join("　·　")}</div>`
      : "";

    const covsHtml =
      finalCovs.length > 0 || nonStack.length > 0
        ? `<div class="squad-cov-group">
            ${finalCovs
              .map(([name, stk]) => {
                const isPrim = name === match.primary_covenant;
                return `<div class="squad-cov-item${isPrim ? " is-primary" : ""}">
                    ${gameIcon("bond", name, 34, { stack: stk, primary: isPrim, active: true })}
                    <span class="squad-cov-name">${escapeHtml(name)}</span></div>`;
              })
              .join("")}
            ${nonStack
              .map((name) => `<div class="squad-cov-item">${gameIcon("bond", name, 34, { active: true })}
                  <span class="squad-cov-name">${escapeHtml(name)}</span></div>`)
              .join("")}
          </div>`
        : "";
    // The first captured boss round belongs to the boss, the second to the secret boss.
    const switchable = rounds.length > 1;
    const pill = (name, tag, cls, idx) => {
      const r = switchable ? rounds[idx] : null;
      const attrs = r
        ? ` data-dmg-round="${r.round}" role="button" tabindex="0" title="查看第 ${r.round} 回合伤害"`
        : "";
      const state = r ? ` is-switch${r === current ? " is-active" : ""}` : "";
      return `<div class="boss-pill${cls} has-icon${state}"${attrs}>${gameIcon("boss", name, 40, { tooltip: false })}<span class="boss-pill-tag">${tag}</span><span>${escapeHtml(name)}</span></div>`;
    };
    const bossHtml =
      boss || secretBoss
        ? `<div class="squad-boss-row">
            ${boss ? pill(boss, "首领", "", 0) : ""}
            ${secretBoss ? pill(secretBoss, "隐藏首领", " secret", 1) : ""}
          </div>`
        : "";
    const subBar = covsHtml || bossHtml ? `<div class="squad-sub-bar">${covsHtml}${bossHtml}</div>` : "";

    sec.innerHTML = `
      <div class="card-head">
        <div class="card-title-group"><h2>${earlier ? `第 ${current.round} 回合阵容` : "最终阵容"}</h2></div>
        <div class="squad-head-tags">${headTags}</div>
      </div>
      ${squadHtml}
      ${extraHtml}
      ${subBar}
    `;
    sec.onclick = switchable
      ? (event) => {
          const target = event.target.closest("[data-dmg-round]");
          if (target) renderFinalSquad(match, Number(target.dataset.dmgRound));
        }
      : null;
  }

  function resolveTitleLabel(match) {
    const direct = String((match && match.title_name) || "").trim();
    if (direct) return direct;
    const tid = String((match && match.title_id) || "").trim();
    if (!tid) return "";
    const career =
      window.SH.overview && typeof window.SH.overview.getData === "function"
        ? (window.SH.overview.getData() || {}).career
        : null;
    if (career) {
      for (const list of [career.special_titles, career.normal_titles]) {
        if (!Array.isArray(list)) continue;
        const hit = list.find((it) => it && String(it.id || "") === tid && it.name);
        if (hit) return String(hit.name).trim();
      }
    }
    return tid;
  }

  function computeRelativeCover(match) {
    if (!match || match.kill_count == null || !Number.isFinite(Number(match.kill_count))) {
      return null;
    }
    const s = match.summary || {};
    const rounds = Array.isArray(match.rounds) ? match.rounds : [];
    const r1To13 = rounds.filter((r) => Number(r.round_num) >= 1 && Number(r.round_num) <= 13);

    let normalEnemyTotal = null;
    for (const candidate of [
      match.normal_enemy_total,
      s.normal_enemy_total,
      match.enemy_total_r1_13,
      s.enemy_total_r1_13,
    ]) {
      if (candidate != null && Number.isFinite(Number(candidate)) && Number(candidate) > 0) {
        normalEnemyTotal = Number(candidate);
        break;
      }
    }
    if (normalEnemyTotal == null && r1To13.length > 0) {
      const perRoundTotals = r1To13
        .map((r) => r.enemy_total ?? r.enemy_count ?? r.normal_enemy_count ?? null)
        .filter((v) => v != null && Number.isFinite(Number(v)));
      if (perRoundTotals.length > 0) {
        normalEnemyTotal = perRoundTotals.reduce((acc, v) => acc + Number(v), 0);
      }
    }
    if (normalEnemyTotal == null) return null;

    const leakedR1To13 = r1To13.reduce((acc, r) => acc + Number(r.leaked_count || 0), 0);
    return Number(match.kill_count) - (normalEnemyTotal - leakedR1To13);
  }

  function renderHero(match, summary) {
    const s = match.summary || {};
    const rounds = match.rounds || [];
    const hasRounds = rounds.length > 0;
    const isCoop = match.mode === "coop";

    const hero = el("hero");
    hero.className = `hero ${match.result === "win" ? "win" : match.result === "loss" ? "loss" : ""}`;
    el("resultText").textContent =
      match.result === "win" ? "通关" : match.result === "loss" ? "失败" : match.network ? "胜负未知" : "记录中";
    const finalRound = match.final_round || match.network?.rows.at(-1)?.number || 0;
    const watermarkEl = el("heroWatermark");
    if (watermarkEl) {
      watermarkEl.textContent = `R${finalRound}`;
    }
    el("resultRound").innerHTML = `第 <b>${finalRound}</b> 回合`;

    const stratIconEl = el("heroStrategyIcon");
    if (stratIconEl) {
      stratIconEl.innerHTML = match.strategy
        ? gameIcon("strategy", match.strategy, 48, { initiator: match.strategy_initiator || "" })
        : "";
    }

    el("strategyTitle").textContent = strategyLabel(match.strategy, match.strategy_initiator);

    // Only what identifies the match; spending and damage live in the stats row below.
    const metaParts = [
      modeShort(match.mode),
      match.difficulty || (match.network ? "" : "常规模拟"),
      match.network && match.duration_sec > 0 ? formatDuration(match.duration_sec) : "",
      String(match.started_at || "").replace(/(\d{1,2}:\d{2}):\d{2}$/, "$1"),
    ];
    el("heroMeta").innerHTML = metaParts
      .filter(Boolean)
      .map((t) => `<span>${escapeHtml(t)}</span>`)
      .join("");

    const titleBadge = el("titleBadge");
    if (titleBadge) {
      const titleText = resolveTitleLabel(match);
      if (titleText) {
        titleBadge.textContent = titleText;
        titleBadge.classList.remove("hidden");
      } else {
        titleBadge.classList.add("hidden");
      }
    }

    el("demoBadge").classList.toggle("hidden", !match.is_demo);
    const sk = el("sklandBadge");
    sk.className = `tag ${match.skland_synced ? "ok" : ""}`;
    sk.textContent = match.skland_synced ? "森空岛已同步" : "森空岛未同步";

    let stats = [];
    const goldSpent = match.total_gold_spent ?? match.skland_total_gold_spent;
    if (hasRounds) {
      const startGoldSum = rounds.reduce(
        (acc, r) => acc + Number(r.starting_gold || r.gold_base_earned || 0),
        0
      );
      const relCover = computeRelativeCover(match);
      const relCoverTip =
        `<div class="tip-head"><b>相对兜怪</b></div>` +
        `<div class="tip-body">此数据统计为联防兜怪数量与 Boss 回合击杀数量之和。<br>计算方式：总击杀数 − (1~13 回合总出怪数 − 1~13 回合总漏怪数)</div>`;

      stats = [
        goldSpent != null
          ? {
              label: "整局消费",
              color: COLORS.gold,
              value: `${goldSpent}<small>G</small>`,
            }
          : {
              label: "起始资金",
              color: COLORS.gold,
              value: `${startGoldSum}<small>G</small>`,
            },
        {
          label: "总击杀",
          color: COLORS.win,
          value: match.kill_count != null ? `${match.kill_count}` : "—",
          dim: match.kill_count == null,
        },
        {
          label: "漏怪",
          color: COLORS.leak,
          value: `${s.total_leaked ?? 0}<small>只</small>`,
        },
        relCover != null
          ? {
              label: "相对兜怪",
              color: COLORS.cover,
              value: `${relCover}<small>只</small>`,
              helpTip: relCoverTip,
            }
          : {
              label: "相对兜怪",
              color: COLORS.muted,
              value: "—",
              dim: true,
              helpTip: relCoverTip,
            },
        {
          label: "商店等级",
          color: COLORS.tier,
          value: `${s.max_shop_tier ?? 1}<small>本</small>`,
        },
      ];
    } else {
      const squad = match.final_squad || [];
      stats = [
        {
          label: "整局消费",
          color: COLORS.gold,
          value:
            goldSpent != null
              ? `${goldSpent}<small>G</small>`
              : "—",
          dim: goldSpent == null,
        },
        {
          label: "总击杀",
          color: COLORS.win,
          value: match.kill_count != null ? `${match.kill_count}` : "—",
          dim: match.kill_count == null,
        },
        {
          label: match.primary_covenant || "主盟约",
          color: COLORS.accent,
          value:
            s.final_primary_stack > 0 ? `${s.final_primary_stack}<small>层</small>` : "—",
          dim: !(s.final_primary_stack > 0),
        },
        {
          label: "终局干员",
          color: COLORS.cover,
          value: `${squad.length}<small>人</small>`,
          dim: squad.length === 0,
        },
        {
          label: "对局时长",
          color: COLORS.base,
          value: formatDuration(match.duration_sec),
          dim: !(match.duration_sec > 0),
        },
      ];
    }

    if (match.network && summary) {
      const [leaks, assists] = defenseTotals(match.network);
      const metric = (label, value, color) => ({label, value: value ?? "—", color, dim: value == null});
      // Boss damage per boss round (R14 / R15); a round that was not fought shows "—".
      const fights = (match.network && match.network.damage) || {};
      const bossDamage = (n) => {
        const total = fights[n] && Number(fights[n].total);
        return total > 0 ? shortNumber(total) : null;
      };
      stats = [
        metric("漏怪", leaks, COLORS.leak),
        ...(match.mode === "coop" ? [metric("兜怪", assists, COLORS.cover)] : []),
        metric(goldSpent == null && summary.spent != null ? "已记录消费 · G" : "整局消费 · G",
          goldSpent ?? summary.spent, COLORS.gold),
        metric("最终商店等级", match.network.rows.at(-1)?.shop?.tier, COLORS.tier),
        metric("R14 Boss 伤害", bossDamage(14), COLORS.accent),
        metric("R15 Boss 伤害", bossDamage(15), COLORS.accent),
      ];
    }
    el("heroStats").classList.toggle("solo-stats", stats.length === 4);
    el("heroStats").style.gridTemplateColumns = stats.length > 5 ? `repeat(${stats.length}, minmax(0, 1fr))` : "";
    el("heroStats").innerHTML = stats
      .map(
        (st) => `
        <div class="stat${st.dim ? " dim" : ""}">
          <div class="stat-label">
            <i style="background:${st.color}"></i>
            <span>${escapeHtml(st.label)}</span>
            ${
              st.helpTip
                ? `<span class="stat-help" data-tip-html="${escapeHtml(st.helpTip)}" aria-label="说明">?</span>`
                : ""
            }
          </div>
          <div class="stat-value">${st.value}</div>
        </div>`
      )
      .join("");
  }

  function renderIconRow(container, items, kind, opts = {}) {
    if (!container) return;
    if (!items || items.length === 0) {
      container.innerHTML = `<span class="chip empty">${escapeHtml(opts.emptyText || "未录入")}</span>`;
      return;
    }
    const banned = Boolean(opts.banned);
    const size = opts.size || 28;
    container.innerHTML = items
      .map(
        (name) => `
        <span class="icon-chip${banned ? " ban" : ""}${opts.iconsOnly ? " icon-only" : ""}">
          ${gameIcon(kind, name, size, { name, banned: false, active: true, tooltip: true })}
          <span class="${opts.iconsOnly ? "icon-chip-cap" : "icon-chip-name"}">${escapeHtml(name)}</span>
        </span>`
      )
      .join("");
  }

  function renderConfig(match) {
    renderIconRow(el("openingCovenants"), match.opening_covenants, "bond", {
      size: 28,
      banned: false,
      iconsOnly: true,
      emptyText: "未录入",
    });
    const bannedCovs = [
      ...(match.banned_core_covenants || []),
      ...(match.banned_extra_covenants || []),
    ].filter(Boolean);
    renderIconRow(el("bannedCovenants"), bannedCovs, "bond", {
      size: 28,
      banned: true,
      iconsOnly: true,
      emptyText: "无",
    });
  }

  /* ============================================================
   * Charts (Unified 'rhodes' theme + 3-track vertical timeline sync)
   * ============================================================ */
  function ensureChart(key, domId) {
    window.SH.core.registerRhodesTheme();
    if (!state.charts[key]) {
      const chart = echarts.init(el(domId), "rhodes", { renderer: "canvas" });
      chart.group = TIMELINE_GROUP;
      state.charts[key] = chart;
      echarts.connect(TIMELINE_GROUP);
    }
    return state.charts[key];
  }

  function timelineAxisPointer() {
    return {
      type: "line",
      lineStyle: {
        color: hexOrCssWithAlpha(COLORS.accent, 0.55),
        width: 1,
        type: "solid",
      },
    };
  }

  function baseTooltip(extra = {}) {
    return chartTooltip({
      axisPointer: timelineAxisPointer(),
      ...extra,
    });
  }

  function tooltipHtml(title, rows, footer) {
    return chartTooltipHtml(title, rows, footer);
  }

  function categoryAxis(labels, selectedIdx = -1) {
    const selectedLabel = selectedIdx >= 0 ? labels[selectedIdx] : null;
    return {
      type: "category",
      data: labels,
      axisLine: { lineStyle: { color: COLORS.lineStrong } },
      axisTick: { show: false },
      axisLabel: {
        color: (val) => (val === selectedLabel ? COLORS.accent : COLORS.muted),
        fontFamily: FONTS.num,
      },
    };
  }

  function emptyChartGraphic(text) {
    return [
      {
        type: "text",
        left: "center",
        top: "middle",
        style: {
          text,
          fill: COLORS.muted,
          fontSize: 13,
          fontFamily: FONTS.cn,
        },
      },
    ];
  }

  function selectedBandSeries(selectedIdx) {
    return {
      id: "selected-round-mark",
      type: "line",
      data: [],
      silent: true,
      tooltip: { show: false },
      animation: false,
      markArea: {
        silent: true,
        itemStyle: { color: hexOrCssWithAlpha(COLORS.accent, 0.08) },
        data: selectedIdx >= 0 ? [[{ xAxis: selectedIdx - 0.45 }, { xAxis: selectedIdx + 0.45 }]] : [],
      },
    };
  }

  function updateChartSelection(match, roundNum) {
    const rounds = match.rounds || [];
    if (!rounds.length) return;
    const labels = rounds.map((r) => `R${r.round_num}`);
    const idx = rounds.findIndex((r) => r.round_num === roundNum);

    if (state.charts.economy) {
      state.charts.economy.setOption({
        xAxis: categoryAxis(labels, idx),
        series: [selectedBandSeries(idx)],
      });
    }
    if (state.charts.defense) {
      state.charts.defense.setOption({
        xAxis: categoryAxis(labels, idx),
        series: [selectedBandSeries(idx)],
      });
    }
    if (state.charts.growth) {
      state.charts.growth.setOption({
        xAxis: categoryAxis(labels, idx),
        series: [selectedBandSeries(idx)],
      });
    }
  }

  function valueAxis(extra = {}) {
    return {
      type: "value",
      splitLine: { lineStyle: { color: COLORS.line, type: "dashed" } },
      axisLabel: { color: COLORS.muted, fontFamily: FONTS.num },
      nameTextStyle: { color: COLORS.muted, fontSize: 11, padding: [0, 0, 0, 0] },
      ...extra,
    };
  }

  function bindRoundClick(chart, rounds) {
    chart.off("click");
    chart.on("click", (p) => {
      if (typeof p.dataIndex === "number" && rounds[p.dataIndex]) {
        selectRound(rounds[p.dataIndex].round_num, { scroll: true });
      }
    });
    const zr = chart.getZr();
    zr.off("click");
    zr.on("click", (e) => {
      if (e.target || !rounds.length) return;
      const pt = [e.offsetX, e.offsetY];
      if (!chart.containPixel("grid", pt)) return;
      const coord = chart.convertFromPixel({ gridIndex: 0 }, pt);
      const rawIdx = Array.isArray(coord) ? coord[0] : coord;
      const idx = typeof rawIdx === "number" ? Math.round(rawIdx) : -1;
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
    const selectedIdx = rounds.findIndex((r) => r.round_num === state.selectedRound);
    const chart = ensureChart("economy", "chartEconomy");

    if (rounds.length === 0) {
      chart.setOption({ graphic: emptyChartGraphic("暂无回合数据") }, true);
      bindRoundClick(chart, rounds);
      return;
    }

    const goldData = rounds.map((r) => Number(r.starting_gold || r.gold_base_earned || 0));
    const upgradeMarks = rounds
      .map((r, idx) =>
        r.upgraded_to_tier != null
          ? { coord: [`R${r.round_num}`, goldData[idx]], value: `${r.upgraded_to_tier}本` }
          : null
      )
      .filter(Boolean);

    chart.setOption(
      {
        tooltip: baseTooltip({
          formatter: (ps) => {
            if (!ps || !ps.length) return "";
            const idx = ps[0].dataIndex;
            const r = rounds[idx];
            if (!r) return "";
            const rows = [{ name: "起始资金", value: `${goldData[idx]}G`, color: COLORS.base }];
            const foot =
              r.upgraded_to_tier != null
                ? `<span>本回合升至 ${r.upgraded_to_tier} 本</span><b>商店 ${r.shop_tier} 本</b>`
                : `<span>商店 ${r.shop_tier} 本</span>`;
            return tooltipHtml(`第 ${r.round_num} 回合`, rows, foot);
          },
        }),
        grid: TIMELINE_GRID,
        xAxis: categoryAxis(labels, selectedIdx),
        yAxis: valueAxis({
          min: 0,
          minInterval: 1,
          axisLabel: { color: COLORS.muted, fontFamily: FONTS.num, formatter: "{value}G" },
        }),
        series: [
          {
            name: "起始资金",
            type: "bar",
            barMaxWidth: 20,
            itemStyle: { color: COLORS.base, borderRadius: 0 },
            data: goldData,
            markPoint: {
              symbol: "rect",
              symbolSize: [34, 18],
              symbolOffset: [0, -14],
              itemStyle: { color: COLORS.surface2, borderColor: COLORS.tier, borderWidth: 1 },
              label: { color: COLORS.tier, fontSize: 10.5, fontWeight: 600, formatter: "↑{c}" },
              data: upgradeMarks,
            },
          },
          selectedBandSeries(selectedIdx),
        ],
      },
      true
    );
    bindRoundClick(chart, rounds);
  }

  function renderDefenseChart(match) {
    const rounds = match.rounds || [];
    const labels = rounds.map((r) => `R${r.round_num}`);
    const selectedIdx = rounds.findIndex((r) => r.round_num === state.selectedRound);
    const chart = ensureChart("defense", "chartDefense");
    const statusTag = el("defenseStatusTag");

    if (rounds.length === 0) {
      if (statusTag) statusTag.classList.add("hidden");
      chart.setOption({ graphic: emptyChartGraphic("暂无回合数据") }, true);
      bindRoundClick(chart, rounds);
      return;
    }

    const totalLeaked = rounds.reduce((acc, r) => acc + Number(r.leaked_count || 0), 0);
    if (statusTag) {
      statusTag.classList.remove("hidden");
      if (totalLeaked === 0) {
        statusTag.className = "tag ok";
        statusTag.textContent = "全程零漏怪";
      } else {
        statusTag.className = "tag";
        statusTag.textContent = `共漏 ${totalLeaked} 只`;
      }
    }

    const maxLeak = Math.max(1, ...rounds.map((r) => Number(r.leaked_count || 0)));
    const step = Math.max(1, Math.ceil(maxLeak / 4));
    const axisMax = Math.ceil((maxLeak + 0.5) / step) * step;

    chart.setOption(
      {
        tooltip: baseTooltip({
          formatter: (ps) => {
            if (!ps || !ps.length) return "";
            const r = rounds[ps[0].dataIndex];
            if (!r) return "";
            return tooltipHtml(`第 ${r.round_num} 回合`, [
              { name: "漏怪", value: `${r.leaked_count || 0} 只`, color: COLORS.leak },
            ]);
          },
        }),
        grid: TIMELINE_GRID,
        xAxis: categoryAxis(labels, selectedIdx),
        yAxis: valueAxis({
          min: 0,
          max: axisMax,
          interval: step,
          axisLabel: { color: COLORS.muted, fontFamily: FONTS.num },
          splitLine: { lineStyle: { color: COLORS.line, type: "dashed" } },
        }),
        series: [
          {
            name: "漏怪",
            type: "bar",
            barMaxWidth: 20,
            itemStyle: { color: COLORS.leak, borderRadius: 0 },
            label: {
              show: true,
              position: "top",
              color: COLORS.leak,
              fontFamily: FONTS.num,
              fontSize: 11,
              formatter: (p) => (p.value > 0 ? String(p.value) : ""),
            },
            data: rounds.map((r) => Number(r.leaked_count || 0)),
          },
          selectedBandSeries(selectedIdx),
        ],
      },
      true
    );
    bindRoundClick(chart, rounds);
  }

  function getMatchGrowthCovenants(match) {
    const rounds = (match && match.rounds) || [];
    const statsMap = new Map();
    for (const r of rounds) {
      const stacks = (r && r.covenant_stacks) || {};
      for (const [name, rawVal] of Object.entries(stacks)) {
        if (!name) continue;
        const val = Number(rawVal || 0);
        if (!statsMap.has(name)) {
          statsMap.set(name, { name, maxStack: val, lastStack: val });
        } else {
          const entry = statsMap.get(name);
          if (val > entry.maxStack) entry.maxStack = val;
          entry.lastStack = val;
        }
      }
    }
    const palette = [
      COLORS.accent,
      COLORS.cover,
      COLORS.base,
      COLORS.win,
      COLORS.refresh,
      COLORS.waste,
      COLORS.tier,
      COLORS.leak,
    ];
    return Array.from(statsMap.values())
      .filter((x) => x.maxStack > 0)
      .sort((a, b) => {
        if (b.maxStack !== a.maxStack) return b.maxStack - a.maxStack;
        return b.lastStack - a.lastStack;
      })
      .map((item, idx) => ({
        ...item,
        color: palette[idx % palette.length],
      }));
  }

  function renderGrowthCovPicker(availCovs) {
    const picker = el("growthCovPicker");
    if (!picker) return;
    if (!availCovs.length) {
      picker.innerHTML = "";
      return;
    }
    const activeSet = new Set(state.growthSelectedCovs);
    const allSelected = availCovs.length > 1 && availCovs.every((c) => activeSet.has(c.name));

    const chipsHtml = availCovs
      .map((c) => {
        const active = activeSet.has(c.name);
        return `
          <button type="button" class="growth-cov-btn${active ? " active" : ""}" data-growth-cov="${escapeHtml(c.name)}" style="--cov-color:${c.color}" title="${escapeHtml(c.name)}（最高 ${c.maxStack} 层）">
            <i class="growth-cov-dot"></i>
            ${gameIcon("bond", c.name, 16, { tooltip: false })}
            <span>${escapeHtml(c.name)}</span>
          </button>`;
      })
      .join("");

    const allBtnHtml =
      availCovs.length > 1
        ? `<button type="button" class="growth-cov-all${allSelected ? " active" : ""}" data-growth-all="1">${allSelected ? "清空" : "全部"}</button>`
        : "";

    picker.innerHTML = chipsHtml + allBtnHtml;
  }

  function renderGrowthChart(match) {
    const rounds = match.rounds || [];
    const labels = rounds.map((r) => `R${r.round_num}`);
    const selectedIdx = rounds.findIndex((r) => r.round_num === state.selectedRound);
    const chart = ensureChart("growth", "chartGrowth");
    const availCovs = getMatchGrowthCovenants(match);

    const availNames = new Set(availCovs.map((c) => c.name));
    state.growthSelectedCovs = state.growthSelectedCovs.filter((n) => availNames.has(n));

    renderGrowthCovPicker(availCovs);

    if (rounds.length === 0) {
      chart.setOption({ graphic: emptyChartGraphic("暂无回合数据") }, true);
      bindRoundClick(chart, rounds);
      return;
    }

    if (availCovs.length === 0) {
      chart.setOption({ graphic: emptyChartGraphic("暂无盟约叠层数据") }, true);
      bindRoundClick(chart, rounds);
      return;
    }

    const activeCovs = availCovs.filter((c) => state.growthSelectedCovs.includes(c.name));
    const single = activeCovs.length === 1;
    const areaTopAlpha = single ? 0.24 : 0.08;
    const series = activeCovs.map((cov) => {
      const data = rounds.map((r) => Number(r.covenant_stacks?.[cov.name] ?? 0));
      return {
        name: cov.name,
        type: "line",
        smooth: 0.35,
        smoothMonotone: "x",
        symbol: "circle",
        symbolSize: 6,
        showSymbol: false,
        lineStyle: { color: cov.color, width: 2.2, cap: "round" },
        itemStyle: {
          color: cov.color,
          borderColor: COLORS.surface,
          borderWidth: 1.5,
        },
        emphasis: {
          focus: "series",
          scale: true,
          lineStyle: { width: 2.8 },
        },
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: hexOrCssWithAlpha(cov.color, areaTopAlpha) },
            { offset: 1, color: hexOrCssWithAlpha(cov.color, 0) },
          ]),
        },
        data,
      };
    });

    chart.setOption(
      {
        tooltip: baseTooltip({
          formatter: (ps) => {
            if (!ps || !ps.length || activeCovs.length === 0) return "";
            const idx = ps[0].dataIndex;
            const r = rounds[idx];
            if (!r) return "";
            const rows = activeCovs
              .map((cov) => ({
                name: `${cov.name} 层数`,
                raw: Number(r.covenant_stacks?.[cov.name] ?? 0),
                value: `${Number(r.covenant_stacks?.[cov.name] ?? 0)}`,
                color: cov.color,
              }))
              .sort((a, b) => b.raw - a.raw);
            return tooltipHtml(`第 ${r.round_num} 回合`, rows);
          },
        }),
        grid: TIMELINE_GRID,
        xAxis: categoryAxis(labels, selectedIdx),
        yAxis: valueAxis({
          min: 0,
          max: activeCovs.length === 0 ? 10 : undefined,
          minInterval: 1,
        }),
        series: [...series, selectedBandSeries(selectedIdx)],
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
    strip.innerHTML = "";
    for (const r of match.rounds || []) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "round-chip";
      btn.dataset.round = String(r.round_num);
      btn.title = `第 ${r.round_num} 回合`;
      const marks = [
        r.upgraded_to_tier != null ? '<i class="m-tier"></i>' : "",
        r.leaked_count > 0 ? '<i class="m-leak"></i>' : "",
      ].join("");
      const numStr = String(r.round_num).padStart(2, "0");
      btn.innerHTML = `<div class="rc-num">${numStr}</div><div class="rc-marks">${marks}</div>`;
      btn.addEventListener("click", () => selectRound(r.round_num));
      strip.appendChild(btn);
    }
  }

  function renderRoundTable(match) {
    const tbody = el("roundTableBody");
    const primary = match.primary_covenant || "";
    const dash = '<span class="dash">—</span>';
    el("thPrimaryStack").textContent = primary ? `${primary}层数` : "主盟约层数";

    tbody.innerHTML = "";
    const rounds = match.rounds || [];
    if (rounds.length === 0) {
      tbody.innerHTML = '<tr><td colspan="5" style="text-align:center;color:var(--muted)">暂无回合数据</td></tr>';
      return;
    }
    for (const r of rounds) {
      const tr = document.createElement("tr");
      tr.dataset.round = String(r.round_num);
      const tierText =
        r.upgraded_to_tier != null
          ? `<span class="tier-up">${r.shop_tier}本 ↑</span>`
          : `${r.shop_tier}本`;
      const gold = Number(r.starting_gold || r.gold_base_earned || 0);
      const stackVal = primary ? r.covenant_stacks?.[primary] ?? dash : dash;

      tr.innerHTML = `
        <td>R${r.round_num}</td>
        <td>${tierText}</td>
        <td>${gold}G</td>
        <td class="${r.leaked_count > 0 ? "num-leak" : ""}">${r.leaked_count > 0 ? r.leaked_count : dash}</td>
        <td>${stackVal}</td>
      `;
      tr.addEventListener("click", () => selectRound(r.round_num, { scroll: true }));
      tbody.appendChild(tr);
    }
  }

  function renderRoundDetail(_match, rnd) {
    const startGold = Number(rnd.starting_gold || rnd.gold_base_earned || 0);

    const metrics = [
      `<div class="rd-metric"><span class="num" style="color:${COLORS.base}">${startGold}G</span><span>起始资金</span></div>`,
      `<div class="rd-metric"><span class="num" style="color:${rnd.leaked_count > 0 ? COLORS.leak : COLORS.text}">${rnd.leaked_count}</span><span>漏怪</span></div>`,
    ].join("");

    const covEntries = Object.entries(rnd.covenant_stacks || {})
      .filter(([name, v]) => name && Number(v || 0) > 0)
      .sort((a, b) => Number(b[1]) - Number(a[1]));

    const covHtml =
      covEntries.length > 0
        ? `<div class="rd-cov-list">${covEntries
            .map(
              ([name, val]) => `
                <div class="rd-cov-row">
                  <span class="rd-cov-left">
                    ${gameIcon("bond", name, 20, { tooltip: true })}
                    <span>${escapeHtml(name)}</span>
                  </span>
                  <span class="num">${val}</span>
                </div>`
            )
            .join("")}</div>`
        : '<div class="rd-cov-empty">本回合暂无激活叠层</div>';

    el("roundDetail").innerHTML = `
      <div class="rd-head">
        <div class="rd-title">第 <span class="num">${String(rnd.round_num).padStart(2, "0")}</span> 回合</div>
        <div class="rd-tier${rnd.upgraded_to_tier != null ? " up" : ""}">
          ${rnd.upgraded_to_tier != null ? `本回合升至 ${rnd.shop_tier} 本 ↑` : `商店 ${rnd.shop_tier} 本`}
        </div>
      </div>
      <div class="rd-group">
        <div class="rd-group-title"><span>本回合概览</span></div>
        <div class="rd-defense" style="grid-template-columns:repeat(${(metrics.match(/rd-metric/g) || []).length},1fr)">${metrics}</div>
      </div>
      <div class="rd-group">
        <div class="rd-group-title"><span>当回合盟约叠层</span></div>
        ${covHtml}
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
        const strip = chip.parentElement;
        const left = chip.offsetLeft - strip.offsetLeft;
        if (left < strip.scrollLeft || left + chip.offsetWidth > strip.scrollLeft + strip.clientWidth) {
          strip.scrollLeft = left - (strip.clientWidth - chip.offsetWidth) / 2;
        }
      }
    }

    renderRoundDetail(match, rnd);
    if (!opts.skipCharts && !match.network) updateChartSelection(match, roundNum);

    if (opts.scroll) {
      document.querySelector(".round-card").scrollIntoView({ behavior: "smooth", block: "nearest" });
    }

    const badge = el("snapshotBadge");
    if (badge) {
      badge.textContent = `第 ${String(roundNum).padStart(2, "0")} 回合 · 战前`;
      badge.classList.remove("hidden");
    }

    const img = el("snapshotImg");
    const placeholder = el("snapshotPlaceholder");
    const api = getApi();
    if (!api) return;

    const token = ++snapshotToken;
    const dataUrl = await api.get_snapshot_data_url(match.match_id, roundNum);
    if (token !== snapshotToken) return;
    if (dataUrl) {
      img.classList.remove("snap-fade");
      img.src = dataUrl;
      img.classList.remove("hidden");
      void img.offsetWidth;
      img.classList.add("snap-fade");
      placeholder.classList.add("hidden");
    } else {
      img.classList.add("hidden");
      img.classList.remove("snap-fade");
      img.removeAttribute("src");
      placeholder.textContent = `第 ${roundNum} 回合暂无战前阵型快照`;
      placeholder.classList.remove("hidden");
    }
  }

  function stepRound(delta) {
    if (!state.currentMatch || !(state.currentMatch.rounds || []).length) return;
    if (el("detailView").classList.contains("hidden")) return;
    const rounds = state.currentMatch.rounds;
    const idx = rounds.findIndex((r) => r.round_num === state.selectedRound);
    const nextIdx = Math.max(0, Math.min(rounds.length - 1, (idx === -1 ? 0 : idx) + delta));
    selectRound(rounds[nextIdx].round_num);
  }

  /* ============================================================
   * Events & lifecycle
   * ============================================================ */
  function bindEvents() {
    let searchTimer = null;
    const stratInput = el("strategyFilter");
    if (stratInput) {
      stratInput.addEventListener("input", () => {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(() => {
          window.SH.store.setFilter({ strategy: stratInput.value.trim() });
        }, 200);
      });
    }

    el("prevRoundBtn").addEventListener("click", () => stepRound(-1));
    el("nextRoundBtn").addEventListener("click", () => stepRound(1));

    const covPicker = el("growthCovPicker");
    if (covPicker) {
      covPicker.addEventListener("click", (e) => {
        if (!state.currentMatch) return;
        const allBtn = e.target.closest("button[data-growth-all]");
        if (allBtn) {
          const avail = getMatchGrowthCovenants(state.currentMatch);
          if (!avail.length) return;
          const allSelected = avail.every((c) => state.growthSelectedCovs.includes(c.name));
          state.growthSelectedCovs = allSelected ? [] : avail.map((c) => c.name);
          renderGrowthChart(state.currentMatch);
          return;
        }
        const covBtn = e.target.closest("button[data-growth-cov]");
        if (!covBtn) return;
        const name = covBtn.dataset.growthCov;
        if (!name) return;
        const idx = state.growthSelectedCovs.indexOf(name);
        if (idx >= 0) {
          state.growthSelectedCovs.splice(idx, 1);
        } else {
          state.growthSelectedCovs.push(name);
        }
        renderGrowthChart(state.currentMatch);
      });
    }

    document.addEventListener("keydown", (e) => {
      if (window.SH.router.current().view !== "matches") return;
      if (
        e.target instanceof HTMLInputElement ||
        e.target instanceof HTMLTextAreaElement ||
        e.target instanceof HTMLSelectElement
      ) {
        return;
      }
      if (e.key === "ArrowLeft") stepRound(-1);
      else if (e.key === "ArrowRight") stepRound(1);
    });

    window.SH.store.subscribe((_st, ev) => {
      if (ev === "filters" || ev === "synced") {
        if (ev === "synced") state.detailCache = {};
        if (window.SH.router.current().view === "matches") {
          loadMatchList(window.SH.router.current().matchId);
        } else {
          state.listDirty = true;
        }
      }
    });
  }

  function resize() {
    window.SH.networkTrends.resize();
    Object.values(state.charts).forEach((c) => c && c.resize());
  }

  async function onEnter(matchId = null) {
    if (
      !state.listDirty &&
      state.matches.length > 0 &&
      matchId &&
      state.currentMatch &&
      state.currentMatch.match_id === matchId
    ) {
      resize();
      return;
    }
    if (
      !state.listDirty &&
      state.matches.length > 0 &&
      matchId &&
      state.matches.some((m) => m.match_id === matchId)
    ) {
      await selectMatch(matchId);
      requestAnimationFrame(resize);
      return;
    }
    await loadMatchList(matchId);
    requestAnimationFrame(resize);
  }

  function init() {
    bindEvents();
  }

  window.SH.match = {
    state,
    init,
    onEnter,
    loadMatchList,
    selectMatch,
    selectRound,
    renderFinalSquad,
    resize,
  };
})();
