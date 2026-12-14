(() => {
  "use strict";
  const legacyBonds = {11: "精准", 13: "灵巧", 16: "远见"};
  const kinds = {buy:"购买", sell:"出售净入账", refresh:"付费刷新", free:"免费刷新",
    vision:"远见（推算）", consume:"道具净入账", upgrade:"升本", pick:"免费选牌", unknown:"来源待确认"};
  const value = n => n ?? "—";
  const signed = n => n == null ? "—" : n > 0 ? "+" + n : String(n);
  const sum = (arr, fn) => arr.reduce((acc, a) => acc + fn(a), 0);
  const amount = (actions, kind) => sum(actions, a => a.kind === kind ? (kind === "buy" ? a.cost ?? Math.abs(a.delta) : Math.abs(a.delta)) : 0);
  const count = (actions, kind) => actions.filter(a => a.kind === kind).length;

  function table(head, rows) {
    return `<div class="table-wrap"><table><thead><tr>${head.map(h => `<th>${h}</th>`).join("")}</tr></thead>
      <tbody>${rows.map(cells => `<tr>${cells.map(c => `<td>${value(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }

  function panel(title, hint, content) {
    return `<details class="card table-card" open><summary>${title}
      <span class="summary-hint">${hint}<span class="summary-toggle-label"></span></span></summary>${content}</details>`;
  }

  function selectRound(n, type) {
    return `<button class="ledger-round" data-round="${n}" data-type="${type}" aria-expanded="false">R${n} ＋</button>`;
  }

  function shopTable(rows) {
    const actions = rows.flatMap(r => r.shop?.actions || []);
    const paid = count(actions, "refresh"), free = count(actions, "free");
    const spent = amount(actions, "buy") + amount(actions, "refresh") + amount(actions, "upgrade");
    const partial = rows.filter(r => r.shop?.difference !== 0).length;
    const hint = `已确认消费 ${spent} G · 付费刷新 ${paid} 次 · 免费刷新 ${free} 次 · ${partial ? partial + " 回合待核对" : "逐轮对账相符"}`;
    const body = rows.map(({number, shop:s}) => {
      if (!s) return ["R"+number, ...Array(10).fill(null)];
      const a = s.actions;
      const stat = k => count(a,k) + " / " + amount(a,k);
      return [selectRound(number,"shop") + (s.difference === 0 ? "" : " 待核"), value(s.opening_tier)+" → "+value(s.tier),
        s.opening, stat("buy"), stat("sell"), stat("refresh"), count(a,"free"), count(a,"pick"),
        amount(a,"upgrade"), sum(a,x => x.income || 0), s.closing];
    });
    const stat = k => count(actions,k) + " / " + amount(actions,k);
    const total = k => rows.every(r => r.shop?.[k] != null) ? sum(rows,r => r.shop[k]) : null;
    body.push(["合计", null, total("opening"), stat("buy"), stat("sell"), stat("refresh"),
      free, count(actions,"pick"), amount(actions,"upgrade"), sum(actions,x => x.income || 0), total("closing")]);
    return panel("商店与资金流水", hint, table(["回合","商店","开场 G","购买","出售净入","付费刷新","免费刷新","免费选牌","升本 G","另入 G","开战 G"], body)
      + '<p class="ledger-note">点击回合查看流水。购买、出售、付费刷新按「次数 / 金币」列出，仅统计已确认操作。另入含道具和同笔交易中的奖励。远见按跨层和余额推算，跨回合理论奖励不重复入账。</p>');
  }

  const legacyProducts = {116:"慕斯",168:"摆渡人",240:"陨星",228:"仇白",152:"霍尔海雅",
    319:"坚守盾牌",388:"乌萨斯呼吸器",400:"驱逐者警棍"};
  function displayName(map, id, fallback) {
    const code = Number(id);
    if (!Object.hasOwn(map, code)) return fallback + " #" + code;
    return `<span title="编号 #${code}">${window.SH.core.escapeHtml(map[code])}</span>`;
  }
  const sources = {opening:"开局", refresh:"付费刷新", free:"免费刷新", pick:"免费三选一", other:"额外换架"};
  function market(s, product) {
    if (!s.shelves?.length) return "缺少货架快照";
    const counts = new Map();
    const offers = s.shelves.map((shelf,i) => {
      const pick = shelf.source === "pick";
      const cells = shelf.goods.map(g => {
        const c = counts.get(g.code) || [0,0,0,0];
        const index = pick ? 2 : 0;
        c[index]++;
        if (g.selected) c[index+1]++;
        counts.set(g.code,c);
        const title = product(g.code) + (pick ? "" : " " + g.price + "G");
        return g.selected ? `<b class="num-cover">✓ ${title}</b>` : title;
      });
      return [i+1, sources[shelf.source], cells.join("　·　")];
    });
    const stats = [...counts].sort((a,b) => b[1][0]-a[1][0]).map(([id,c]) => [product(id), ...c]);
    return table(["顺序","来源","货架（✓ 已选）"],offers) +
      table(["商品","普通出现","购买","三选一出现","免费选中"],stats);
  }

  function transactions(s, product) {
    const lines = s.actions.map((a,i) => {
      const paid = a.kind === "buy" ? a.cost ?? -a.delta :
        ["refresh","upgrade"].includes(a.kind) ? -a.delta : null;
      const income = a.kind === "sell" ? a.delta : a.income;
      const source = a.vision ? "（远见推算）" : a.kind === "buy" || a.kind === "pick" ? "（待核）" : "";
      return [i+1, kinds[a.kind], a.code == null ? null : product(a.code), a.slot, paid,
        income ? signed(income)+source : null, signed(a.delta), a.before+" → "+a.after, a.tier];
    });
    const status = s.difference === 0 ? "收支相符" : "部分记录缺失或变动来源待确认";
    return `<p class="ledger-note">${status} · 普通货架槽位从右往左，自 0 起算。</p>` +
      (lines.length ? table(["顺序","操作","商品","槽位","支出","收入","净变化","余额","本数"],lines) : "没有记录到商店操作");
  }

  function marketTable(rows, product) {
    const body = rows.filter(r => r.shop?.shelves?.length).map(({number,shop}) => {
      const choices = shop.shelves.filter(s => s.source === "pick");
      const goods = shop.shelves.filter(s => s.source !== "pick").flatMap(s => s.goods);
      const stats = equipment => {
        const items = goods.filter(g => (g.code >= 312) === equipment);
        return items.length + " / " + items.filter(g => g.selected).length;
      };
      return [selectRound(number,"market"),shop.shelves.length-choices.length,stats(false),stats(true),
        choices.length,choices.flatMap(s => s.goods.filter(g => g.selected).map(g => product(g.code))).join("、") || "—"];
    });
    if (!body.length) return "";
    return panel("货架与免费三选一","普通商品按出现次数 / 购买次数统计",
      table(["回合","普通货架","干员","装备","三选一","免费选中"],body) +
      '<p class="ledger-note">点击回合查看每次货架与商品统计。开局、刷新和额外换架均计入，三选一单列。悬停名称可查看编号。未确认名称保留编号。</p>');
  }

  function bondTable(rows, ids, label) {
    const body = rows.map(({number,shop}) => [
      shop ? selectRound(number,"bond") : "R"+number,
      ...ids.map(id => shop?.battle_bonds?.[id]?.permanent)
    ]);
    return panel("盟约层数", "开战时的永久层数", table(["回合", ...ids.map(label)], body)
      + '<p class="ledger-note">点击回合查看开战状态和战斗增量。尚未确认名称的盟约保留编号。</p>');
  }

  function bonds(s, ids, round, label) {
    const body = ids.map(id => {
      const b = s.battle_bonds?.[id];
      const changes = s.changes.filter(c => c.id === id && !c.temporary);
      return [label(id), b?.permanent,
        b ? (b.active ? "已激活" : "未激活") : null, b?.units,
        changes.length ? signed(sum(changes,c => c.delta)) : null];
    });
    const split = s.vision_split;
    const note = split
      ? `<p class="ledger-note">远见：战斗中叠 ${split.battle} 层（不给钱），战斗结束后叠 ${split.rest} 层，按跨层应得 ${s.expected_vision ?? 0} G。</p>`
      : round === 14 && s.expected_vision
      ? '<p class="ledger-note">远见跨层发生在战斗还是休整期尚未确认，未计入额外收入。</p>'
      : s.expected_vision ? `<p class="ledger-note">开战至下一回合备战，远见按层数应得 ${s.expected_vision} G，实际到账未确认。</p>` : "";
    return table(["盟约","开战永久","开战状态","人数","战斗上报永久增量"], body) + note;
  }

  function render(root, report) {
    const rows = report?.rows || [];
    root.hidden = !rows.some(r => r.shop);
    root.replaceChildren();
    if (root.hidden) return;
    const {products = {}, bonds: names = {}} = report.catalog ?? {products: legacyProducts, bonds: legacyBonds};
    const product = code => displayName(products, code, code >= 312 ? "装备" : "干员");
    const label = id => displayName(names, id, "盟约");
    const ids = new Set();
    for (const {shop} of rows) {
      if (!shop) continue;
      for (const [id,b] of Object.entries(shop.battle_bonds || {})) {
        if (b.permanent || b.active) ids.add(id);
      }
      for (const c of shop.changes) if (!c.temporary) ids.add(c.id);
    }
    const keys = [...ids].sort((a,b) => Number(!!names[b])-Number(!!names[a]) || a-b);
    root.innerHTML = shopTable(rows) + marketTable(rows, product) + (keys.length ? bondTable(rows, keys, label) : "");
    root.onclick = event => {
      const btn = event.target.closest(".ledger-round");
      if (!btn) return;
      const tr = btn.closest("tr"), n = Number(btn.dataset.round);
      const open = btn.getAttribute("aria-expanded") === "true";
      btn.setAttribute("aria-expanded", String(!open));
      btn.textContent = "R" + n + (open ? " ＋" : " −");
      if (open) return tr.nextElementSibling.remove();
      const s = rows.find(r => r.number === n).shop;
      const line = document.createElement("tr");
      const cell = line.insertCell();
      cell.colSpan = tr.cells.length;
      cell.className = "ledger-detail";
      cell.innerHTML = btn.dataset.type === "shop" ? transactions(s, product) : btn.dataset.type === "market" ? market(s, product) : bonds(s,keys,n, label);
      tr.after(line);
    };
  }
  window.SH.ledger = {render};
})();
