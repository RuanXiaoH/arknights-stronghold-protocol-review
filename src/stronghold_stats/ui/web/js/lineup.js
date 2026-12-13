(() => {
  "use strict";
  // Battle-start lineup from network captures: board cells, bench, loose equipment,
  // plus the round's special event. Only the formation at fight start, no movement replay.
  const {escapeHtml, gameIcon} = window.SH.core;

  function names(report) {
    const cat = report?.catalog || {};
    const products = cat.products || {};
    const units = cat.units || {};
    const events = cat.events || {};
    const product = code => products[code] ?? (code >= 312 ? "装备 #" : "干员 #") + code;
    return {product, units, events};
  }

  function equipIcon(name) {
    const base = name.replace(/^精锐/, "");
    return gameIcon("item", base, 18, {name, tooltip: true});
  }

  function unitHtml(u, n, compact) {
    const info = n.units[u.code];
    const name = info?.name ?? n.product(u.code);
    const elite = !!info?.elite;
    const equips = u.equipment.map(n.product);
    const tip = `<div class="tip-head"><b>${escapeHtml(name)}</b>${elite ? '<span class="tip-sub">精锐</span>' : ""}</div>` +
      (equips.length ? `<div class="tip-body">装备：${equips.map(escapeHtml).join(" / ")}</div>` : "");
    return `<div class="squad-unit lineup-unit${elite ? " is-upgraded" : ""}${compact ? " is-compact" : ""}" data-tip-html="${escapeHtml(tip)}">
      ${gameIcon("char", info?.char_id || name, compact ? 36 : 46, {name, upgraded: elite, tooltip: false})}
      <div class="squad-unit-name">${escapeHtml(name)}</div>
      ${equips.length ? `<div class="squad-equips">${equips.map(equipIcon).join("")}</div>` : ""}
    </div>`;
  }

  function boardHtml(board, n) {
    if (!board.length) return '<div class="snapshot-placeholder">开战时场上没有干员</div>';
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

  function eventHtml(row, n) {
    const parts = [];
    const ev = row.shop?.event;
    if (ev) {
      const title = n.events[ev.id] || "特殊事件";
      const label = key => escapeHtml(n.events[key] || key);
      const choice = ev.choice ? `<b class="num-cover">${label(ev.choice)}</b>` : "未记录到选择";
      const rest = ev.options.filter(k => k !== ev.choice).map(label);
      parts.push(`<div class="lineup-line"><span>${escapeHtml(title)}</span>${choice}` +
        (rest.length ? `<small>其他选项：${rest.join("、")}</small>` : "") + "</div>");
    }
    const picks = (row.shop?.actions || []).filter(a => a.kind === "pick").length;
    if (picks) parts.push(`<div class="lineup-line"><span>免费三选一</span><b>${picks} 次</b>` +
      "<small>精锐后触发，二重奏可能连选两次，不等于精锐次数</small></div>");
    if (row.shop?.expected_bounty) parts.push(`<div class="lineup-line"><span>悬赏奖励</span>` +
      `<b>+${row.shop.expected_bounty} G</b><small>上回合击倒悬赏目标，按规则推算，已含在本回合开场资金</small></div>`);
    return parts.join("");
  }

  function roundHtml(row, n) {
    const L = row.shop.lineup;
    const elites = L.board.filter(u => n.units[u.code]?.elite).length;
    const equipped = L.board.reduce((s, u) => s + u.equipment.length, 0);
    const bench = L.bench.length
      ? `<div class="lineup-bench">${L.bench.map(u => unitHtml(u, n, true)).join("")}</div>`
      : '<small class="lineup-muted">备战席为空或本回合未下发</small>';
    const spare = L.spare.length
      ? `<div class="lineup-spare">${L.spare.map(e => {
          const name = n.product(e.code);
          return `<span class="lineup-item">${equipIcon(name)}${escapeHtml(name)}</span>`;
        }).join("")}</div>`
      : '<small class="lineup-muted">无</small>';
    const events = eventHtml(row, n);
    return `<div class="lineup-summary">
        <span>上场 <b>${L.board.length}</b></span><span>精锐 <b>${elites}</b></span>
        <span>携带装备 <b>${equipped}</b></span>${row.boss ? '<span class="tag">Boss 回合</span>' : ""}
      </div>
      <div class="lineup-body">
        <div class="lineup-field">${boardHtml(L.board, n)}</div>
        <div class="lineup-side">
          <div class="rd-group-title"><span>备战席</span></div>${bench}
          <div class="rd-group-title"><span>未装备的道具</span></div>${spare}
          ${events ? `<div class="rd-group-title"><span>事件与奖励</span></div>${events}` : ""}
        </div>
      </div>`;
  }

  function render(root, report) {
    const rows = (report?.rows || []).filter(r => r.shop?.lineup);
    root.classList.toggle("hidden", !rows.length);
    root.replaceChildren();
    if (!rows.length) return;
    const n = names(report);
    let current = rows.at(-1).number;
    root.innerHTML = `<div class="card-head"><div class="card-title-group">
        <h2>开战阵容</h2><span class="tag ok">抓包 · 开战瞬间</span></div>
        <small>只记录每回合开战时的站位与装备，不回放过程</small></div>
      <div class="round-strip lineup-strip">${rows.map(r => {
        const ev = r.shop.event ? '<span class="rc-marks"><i style="background:var(--accent)"></i></span>' : "";
        return `<button type="button" class="round-chip" data-round="${r.number}"><span class="rc-num">${r.number}</span>${ev}</button>`;
      }).join("")}</div>
      <div class="lineup-round"></div>
      <p class="ledger-note">格子按协议里的行列坐标排列，方向尚未与游戏画面逐一核对。带色条的回合有特殊事件。</p>`;
    const body = root.querySelector(".lineup-round");
    const select = number => {
      current = number;
      root.querySelectorAll(".lineup-strip .round-chip").forEach(b =>
        b.classList.toggle("active", Number(b.dataset.round) === number));
      body.innerHTML = roundHtml(rows.find(r => r.number === number), n);
    };
    root.querySelector(".lineup-strip").addEventListener("click", e => {
      const btn = e.target.closest(".round-chip");
      if (btn) select(Number(btn.dataset.round));
    });
    select(current);
  }

  window.SH.lineup = {render};
})();
