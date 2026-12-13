(() => {
  "use strict";
  // Round review for network captures: one panel per round with the battle-start lineup,
  // the round's numbers, shop operations as icons, covenant changes and events.
  // Only the formation at fight start is shown, never a movement replay.
  const {escapeHtml, gameIcon} = window.SH.core;
  let api = null;

  function names(report) {
    const cat = report?.catalog || {};
    const products = cat.products || {};
    const product = code => products[code] ?? (code >= 312 ? "装备 #" : "干员 #") + code;
    return {product, units: cat.units || {}, events: cat.events || {}, bonds: cat.bonds || {}};
  }

  const baseItem = name => name.replace(/^精锐/, "");
  // Elite equipment is marked with the accent frame instead of the "精锐" prefix.
  const isElite = name => /^精锐/.test(name);
  const equipIcon = (name, size = 18) => gameIcon("item", baseItem(name), size,
    {name, tooltip: true, className: isElite(name) ? "is-elite" : ""});

  function unitIcon(code, n, size) {
    const info = n.units[code];
    const name = info?.name ?? n.product(code);
    return gameIcon("char", info?.char_id || name, size, {name, upgraded: !!info?.elite, tooltip: true});
  }

  function unitHtml(u, n, compact) {
    const info = n.units[u.code];
    const name = info?.name ?? n.product(u.code);
    const elite = !!info?.elite;
    const equips = u.equipment.map(n.product);
    const tip = `<div class="tip-head"><b>${escapeHtml(name)}</b>${elite ? '<span class="tip-sub">精锐</span>' : ""}</div>` +
      (equips.length ? `<div class="tip-body">装备：${equips.map(escapeHtml).join(" / ")}</div>` : "");
    return `<div class="squad-unit lineup-unit${elite ? " is-upgraded" : ""}${compact ? " is-compact" : ""}" data-tip-html="${escapeHtml(tip)}">
      ${gameIcon("char", info?.char_id || name, compact ? 34 : 46, {name, upgraded: elite, tooltip: false})}
      <div class="squad-unit-name">${escapeHtml(name)}</div>
      ${equips.length ? `<div class="squad-equips">${equips.map(e => equipIcon(e)).join("")}</div>` : ""}
    </div>`;
  }

  function boardHtml(board, n) {
    if (!board.length) return '<div class="rr-empty">开战时场上没有干员</div>';
    const rows = board.map(u => u.row), cols = board.map(u => u.col);
    const r0 = Math.min(...rows), r1 = Math.max(...rows);
    const c0 = Math.min(...cols), c1 = Math.max(...cols);
    const at = new Map(board.map(u => [u.row + ":" + u.col, u]));
    const cells = [];
    for (let r = r0; r <= r1; r++) {
      for (let c = c0; c <= c1; c++) {
        const u = at.get(r + ":" + c);
        cells.push(u ? unitHtml(u, n, false) : '<div class="lineup-empty"></div>');
      }
    }
    return `<div class="lineup-board" style="grid-template-columns:repeat(${c1 - c0 + 1},72px)">${cells.join("")}</div>`;
  }

  function tile(label, value, cls = "") {
    const dim = value == null || value === "";
    return `<div class="rr-tile${dim ? " dim" : ""}${cls ? " " + cls : ""}"><span>${label}</span><b>${dim ? "—" : value}</b></div>`;
  }

  function numbersHtml(row, coop) {
    const s = row.shop || {};
    const tier = s.opening_tier != null && s.tier != null && s.tier !== s.opening_tier
      ? `${s.opening_tier}<i>→</i>${s.tier}` : s.tier ?? s.opening_tier;
    const tiles = [
      tile("开场资金", s.opening != null ? s.opening + "<em>G</em>" : null),
      tile("商店等级", tier != null ? tier + "<em>本</em>" : null, "is-tier"),
    ];
    if (!row.boss) {
      // Leaking and covering for the teammate are mutually exclusive in a round: show whichever happened.
      if (coop && !(row.leaked > 0) && row.assist_kills > 0) {
        tiles.push(tile("兜怪", row.assist_kills, "is-cover"));
      } else {
        tiles.push(tile("漏怪", row.leaked, row.leaked > 0 ? "is-leak" : ""));
      }
      tiles.push(tile("扣血", row.hp_cost, row.hp_cost > 0 ? "is-leak" : ""));
    }
    tiles.push(tile("剩余生命", row.hp_after));
    return `<div class="rr-tiles">${tiles.join("")}</div>`;
  }

  function shopHtml(row, n) {
    const actions = row.shop?.actions || [];
    if (!actions.length) return '<div class="rr-empty">没有记录到商店操作</div>';
    const groups = new Map();
    const refresh = {paid: 0, free: 0};
    let upgrade = 0;
    for (const a of actions) {
      if (a.kind === "refresh") { refresh.paid++; continue; }
      if (a.kind === "free") { refresh.free++; continue; }
      if (a.kind === "upgrade") { upgrade -= a.delta ?? 0; continue; }
      if (a.code == null || !["buy", "sell", "pick"].includes(a.kind)) continue;
      const key = a.kind + ":" + a.code;
      if (groups.has(key)) groups.get(key).count++;
      else groups.set(key, {kind: a.kind, code: a.code, count: 1});
    }
    // Same operation on the same piece is merged; buys first, then picks, then sells.
    const order = {buy: 0, pick: 1, sell: 2};
    const items = [...groups.values()].sort((x, y) => order[x.kind] - order[y.kind]).map(g => {
      const label = {buy: "买", sell: "卖", pick: "选"}[g.kind];
      const icon = g.code >= 312 ? equipIcon(n.product(g.code), 30) : unitIcon(g.code, n, 30);
      return `<span class="rr-op is-${g.kind}">${icon}<i>${label}</i>${g.count > 1 ? `<small>×${g.count}</small>` : ""}</span>`;
    });
    const seen = shelfHtml(row, n, groups);
    const chips = [];
    if (refresh.paid) chips.push(`<span class="rr-chip">付费刷新 ×${refresh.paid}</span>`);
    if (refresh.free) chips.push(`<span class="rr-chip">免费刷新 ×${refresh.free}</span>`);
    if (upgrade) chips.push(`<span class="rr-chip is-tier">升本<small>${upgrade}G</small></span>`);
    const unknown = actions.filter(a => a.kind === "unknown").length;
    if (unknown) chips.push(`<span class="rr-chip is-dim">${unknown} 笔待核对</span>`);
    return (items.length ? `<div class="rr-ops">${items.join("")}</div>` : "") +
      (chips.length ? `<div class="rr-chips">${chips.join("")}</div>` : "") + seen;
  }

  // Everything the shop offered this round, de-duplicated; folded by default to keep the panel short.
  function shelfHtml(row, n, groups) {
    const seen = new Map();
    for (const shelf of row.shop?.shelves || []) {
      for (const g of shelf.goods || []) {
        if (g.code == null) continue;
        seen.set(g.code, (seen.get(g.code) || 0) + 1);
      }
    }
    if (!seen.size) return "";
    const taken = code => groups.has("buy:" + code) || groups.has("pick:" + code);
    const list = [...seen.entries()].sort(([a], [b]) => Number(taken(b)) - Number(taken(a)) || (a >= 312) - (b >= 312) || a - b);
    const shelves = (row.shop?.shelves || []).length;
    return `<details class="rr-seen"><summary>本回合刷到的商品 <small>${seen.size} 种 · ${shelves} 次货架</small></summary>
      <div class="rr-ops">${list.map(([code, count]) => {
        const icon = code >= 312 ? equipIcon(n.product(code), 30) : unitIcon(code, n, 30);
        return `<span class="rr-op${taken(code) ? " is-taken" : " is-passed"}">${icon}${count > 1 ? `<small>×${count}</small>` : ""}</span>`;
      }).join("")}</div></details>`;
  }

  // Battle-start covenants only; per-round growth lives in the trend chart above.
  function bondsHtml(row, n) {
    const now = row.shop?.battle_bonds || {};
    const list = Object.entries(now)
      .filter(([, b]) => b.permanent > 0 || b.active)
      .sort(([, x], [, y]) => Number(y.active) - Number(x.active) || y.permanent - x.permanent);
    if (!list.length) return "";
    return `<div class="rr-bonds">${list.map(([id, b]) => {
      const name = n.bonds[id] || "盟约 #" + id;
      return `<span class="rr-bond${b.active ? "" : " is-off"}" title="${escapeHtml(name)}${b.active ? "" : "（未激活）"}">
        ${gameIcon("bond", name, 24, {active: b.active, tooltip: true})}
        <b>${b.permanent || ""}</b><small>${escapeHtml(name)}</small></span>`;
    }).join("")}</div>`;
  }

  function eventHtml(row, n) {
    const parts = [];
    const ev = row.shop?.event;
    if (ev) {
      const title = n.events[ev.id] || "特殊事件";
      const label = key => escapeHtml(n.events[key] || key);
      const choice = ev.choice ? `<b>${label(ev.choice)}</b>` : "未记录到选择";
      const rest = ev.options.filter(k => k !== ev.choice).map(label);
      parts.push(`<div class="lineup-line"><span class="rr-key">${escapeHtml(title)}</span>${choice}` +
        (rest.length ? `<small>未选：${rest.join("、")}</small>` : "") + "</div>");
    }
    const picks = (row.shop?.actions || []).filter(a => a.kind === "pick").length;
    if (picks) parts.push(`<div class="lineup-line"><span class="rr-key">免费三选一</span><b>${picks} 次</b>` +
      "<small>精锐后触发，二重奏可能连选两次，不等于精锐次数</small></div>");
    if (row.shop?.expected_bounty) parts.push(`<div class="lineup-line"><span class="rr-key">悬赏奖励</span>` +
      `<b>+${row.shop.expected_bounty} G</b><small>上回合击倒悬赏目标，按规则推算，已含在本回合开场资金</small></div>`);
    return parts.join("");
  }

  function group(title, body) {
    return body ? `<div class="rr-group"><div class="rd-group-title"><span>${title}</span></div>${body}</div>` : "";
  }

  function roundHtml(rows, index, n, coop) {
    const row = rows[index];
    const L = row.shop?.lineup;
    const left = L ? `
        <div class="lineup-field">${boardHtml(L.board, n)}</div>
        ${group("备战席", L.bench.length ? `<div class="lineup-bench">${L.bench.map(u => unitHtml(u, n, true)).join("")}</div>` : "")}
        ${group("未装备的道具", L.spare.length ? `<div class="lineup-spare">${L.spare.map(e => {
          const name = n.product(e.code);
          return `<span class="lineup-item${isElite(name) ? " is-elite" : ""}">${equipIcon(name)}${escapeHtml(baseItem(name))}</span>`;
        }).join("")}</div>` : "")}`
      : '<div class="rr-empty">本回合没有开战阵容数据，重新导入录制文件后显示</div>';
    const elites = L ? L.board.filter(u => n.units[u.code]?.elite).length : null;
    const tags = [
      row.boss ? '<span class="tag">Boss 回合</span>' : "",
      L ? `<span class="tag">上场 ${L.board.length} · 精锐 ${elites}</span>` : "",
      row.shop?.event ? `<span class="tag ok">${escapeHtml(n.events[row.shop.event.id] || "特殊事件")}</span>` : "",
      row.shop && row.shop.difference !== 0 ? '<span class="tag tag-warn">资金待核对</span>' : "",
    ].join("");
    return `<div class="rr-head"><h3>第 ${row.number} 回合</h3>${tags}</div>
      <div class="rr-body">
        <div class="rr-left">${group("开战阵容", left)}</div>
        <div class="rr-right">
          ${group("开战盟约", bondsHtml(row, n))}
          ${numbersHtml(row, coop)}
          ${group("商店操作", row.shop ? shopHtml(row, n) : "")}
          ${group("事件与奖励", eventHtml(row, n))}
        </div>
      </div>`;
  }

  function marks(row) {
    const s = row.shop || {};
    const m = [];
    if (s.tier != null && s.opening_tier != null && s.tier > s.opening_tier) m.push("var(--tier)");
    if (row.leaked > 0) m.push("var(--leak)");
    if (s.event) m.push("var(--accent)");
    return m.length ? `<span class="rc-marks">${m.map(c => `<i style="background:${c}"></i>`).join("")}</span>` : "";
  }

  function render(root, match) {
    const report = match?.network;
    const rows = report?.rows || [];
    root.classList.toggle("hidden", !rows.length);
    root.replaceChildren();
    api = null;
    if (!rows.length) return;
    const n = names(report);
    const coop = match.mode === "coop";
    root.innerHTML = `<div class="section-title-main"><h2>回合细节复盘</h2><span class="section-rule"></span>
        <small>开战瞬间的站位与装备，不回放过程</small></div>
      <div class="card rr-card">
        <div class="round-strip-wrap">
          <button class="icon-btn rr-prev" type="button" aria-label="上一回合"><svg viewBox="0 0 24 24"><path d="m15 18-6-6 6-6"/></svg></button>
          <div class="round-strip rr-strip">${rows.map(r =>
            `<button type="button" class="round-chip" data-round="${r.number}"><span class="rc-num">${r.number}</span>${marks(r)}</button>`).join("")}</div>
          <button class="icon-btn rr-next" type="button" aria-label="下一回合"><svg viewBox="0 0 24 24"><path d="m9 18 6-6-6-6"/></svg></button>
        </div>
        <div class="round-legend">
          <span><i style="background:var(--tier)"></i>升本</span>
          <span><i style="background:var(--leak)"></i>有漏怪</span>
          <span><i style="background:var(--accent)"></i>特殊事件</span>
        </div>
        <div class="rr-round"></div>
        <p class="ledger-note">格子按协议里的行列坐标排列，方向尚未与游戏画面逐一核对。</p>
      </div>`;
    const body = root.querySelector(".rr-round");
    const strip = root.querySelector(".rr-strip");
    let index = rows.length - 1;
    const select = (i, scroll) => {
      index = Math.max(0, Math.min(rows.length - 1, i));
      strip.querySelectorAll(".round-chip").forEach((b, k) => b.classList.toggle("active", k === index));
      const chip = strip.children[index];
      strip.scrollLeft = chip.offsetLeft - strip.offsetLeft - (strip.clientWidth - chip.offsetWidth) / 2;
      body.innerHTML = roundHtml(rows, index, n, coop);
      if (scroll) root.scrollIntoView({behavior: "smooth", block: "start"});
    };
    strip.addEventListener("click", e => {
      const btn = e.target.closest(".round-chip");
      if (btn) select([...strip.children].indexOf(btn));
    });
    root.querySelector(".rr-prev").addEventListener("click", () => select(index - 1));
    root.querySelector(".rr-next").addEventListener("click", () => select(index + 1));
    select(index);
    api = {select: number => {
      const i = rows.findIndex(r => r.number === number);
      if (i >= 0) select(i, true);
    }};
  }

  window.SH.lineup = {render, select: number => api?.select(number)};
})();
