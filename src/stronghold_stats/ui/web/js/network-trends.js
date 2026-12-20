(() => {
  "use strict";
  const {COLORS: c, FONTS, chartTooltip, chartTooltipHtml, escapeHtml, registerRhodesTheme} = window.SH.core;
  const charts = [];
  let listeners;
  const group = "network-rounds";
  const sum = values => values.reduce((a,b) => a+b, 0);

  function expenses(shop) {
    if (!shop?.actions) return null;
    const parts = {unit:0, gear:0, refresh:0, upgrade:0};
    for (const a of shop.actions) {
      if (a.kind === "buy") {
        if (a.code == null || a.cost == null) return null;
        parts[a.code >= 312 ? "gear" : "unit"] += a.cost;
      } else if (a.kind === "refresh" || a.kind === "upgrade") {
        if (a.delta == null) return null;
        parts[a.kind] -= a.delta;
      }
    }
    return {...parts, total:sum(Object.values(parts))};
  }

  function receipts(row, previous, strategy) {
    const {shop,number} = row;
    if (shop?.opening == null || !shop.actions) return null;
    const saves = /坎诺特|利滚利|band_cannot/.test(strategy);
    if (saves && number > 1 && previous?.closing == null) return null;
    const opening = Math.max(0,shop.opening - (saves ? previous?.closing ?? 0 : 0));
    // Provisional schedule inferred from opening snapshots. Deferred funds arrive in R3.
    const deferred = /得闲饮茶|band_lmlee|^老鲤/.test(strategy);
    const base = Math.min(opening, deferred && number <= 3 ? (number === 3 ? 15 : 0) : Math.min(number+3,11));
    // Attribute only within the opening balance. R15 needs the R14 battle / after-battle split.
    const expected = number === 15 && !previous?.vision_split ? 0 : previous?.expected_vision ?? 0;
    const reward = shop.expected_bounty ?? 0;
    const bounty = reward <= opening-base ? reward : 0;
    const vision = expected <= opening-base-bounty ? expected : 0;
    const parts = {base,vision,gear:0,sell:0,bounty,other:opening-base-vision-bounty};
    for (const a of shop.actions) {
      if (a.kind === "sell") parts.sell += a.delta ?? 0;
      else if (a.kind === "unknown") parts.other += Math.max(0,(a.after ?? 0)-(a.before ?? a.after ?? 0));
      else if (a.kind === "consume") parts.gear += a.income;
      else if (a.income > 0) {
        parts.vision += a.vision ?? 0;
        parts.other += a.income - (a.vision ?? 0);
      }
    }
    return parts;
  }

  function renderFinance(grid, rows, costs, pending, strategy) {
    const income = rows.map((r,i) => receipts(r,rows[i-1]?.number === r.number-1 ? rows[i-1].shop : null,strategy));
    const card = document.createElement("div");
    card.className = "card finance-card";
    card.innerHTML = `<div class="card-head"><h3>资金收支</h3>
      <select class="gf-select" aria-label="资金统计回合"><option value="">全部回合</option>
      ${rows.map((r,i)=>`<option value="${i}" data-round="${r.number}">第 ${r.number} 回合</option>`).join("")}</select></div>
      <div class="finance-pair"></div><small></small>`;
    grid.append(card);
    function donut(title, data, categories) {
      const box = document.createElement("div");
      box.className = "finance-box";
      box.innerHTML = `<div class="finance-ring"><div class="chart-box"></div>
        <div class="finance-center">${title}<strong></strong></div></div><div class="finance-key"></div>`;
      card.querySelector(".finance-pair").append(box);
      const chart = echarts.init(box.querySelector(".chart-box"),"rhodes");
      charts.push(chart);
      // Link the legend rows and the ring: hovering either side highlights both.
      const key = box.querySelector(".finance-key");
      const mark = name => key.querySelectorAll("[data-name]").forEach(row =>
        row.classList.toggle("active", row.dataset.name === name));
      let hovered = null;
      key.addEventListener("mouseover", event => {
        const row = event.target.closest("[data-name]");
        const name = row && !row.classList.contains("empty") ? row.dataset.name : null;
        if (name === hovered) return;
        if (hovered) chart.dispatchAction({type:"downplay",seriesIndex:0,name:hovered});
        hovered = name;
        mark(name);
        if (name) {
          chart.dispatchAction({type:"highlight",seriesIndex:0,name});
          chart.dispatchAction({type:"showTip",seriesIndex:0,name});
        } else chart.dispatchAction({type:"hideTip"});
      });
      key.addEventListener("mouseleave", () => {
        if (hovered) chart.dispatchAction({type:"downplay",seriesIndex:0,name:hovered});
        hovered = null;
        mark(null);
        chart.dispatchAction({type:"hideTip"});
      });
      chart.on("mouseover", p => mark(p.name));
      chart.on("mouseout", () => mark(null));
      return indices => {
        const available = indices.map(i=>data[i]).filter(Boolean);
        const slices = categories.map(([key,name,color])=>({
          name,value:sum(available.map(x=>x[key])),itemStyle:{color},
        }));
        const total = sum(slices.map(x=>x.value));
        // Largest first; categories with nothing in them are left out.
        const shown = slices.filter(s=>s.value>0).sort((a,b)=>b.value-a.value);
        box.querySelector("strong").textContent = available.length ? total+" G" : "暂无数据";
        key.innerHTML = shown.map(({name,value,itemStyle}) =>
          `<div data-name="${name}"><i style="background:${itemStyle.color}"></i>${name}<b>${value} G</b>
          <span>${(100*value/total).toFixed(1)}%</span></div>`).join("");
        chart.setOption({animationDuration:800,animationDurationUpdate:400,tooltip:chartTooltip({trigger:"item",confine:true,
          formatter:p=>p.name+"　"+p.value+" G"}),
          series:[{type:"pie",radius:["66%","88%"],label:{show:false},stillShowZeroSum:false,
            emphasis:{scale:true,scaleSize:6},
            emptyCircleStyle:{color:c.line},itemStyle:{borderColor:c.surface,borderWidth:2},
            data:shown}]});
      };
    }
    const drawIncome = donut("资金获取",income,[
      ["base","基础发放",c.base],["vision","远见",c.refresh],["gear","装备",c.equip],
      ["sell","出售收入",c.gold],["bounty","悬赏收入",c.waste],["other","其他",c.text2]]);
    const drawCosts = donut("资金花费",costs,[
      ["unit","干员",c.base],["gear","装备",c.equip],["refresh","刷新",c.refresh],["upgrade","升本",c.gold]]);
    const select = card.querySelector("select");
    const update = () => {
      const indices = select.value === "" ? rows.map((_,i)=>i) : [Number(select.value)];
      drawIncome(indices);
      drawCosts(indices);
      const missing = indices.filter(i=>pending.includes(rows[i]) || !income[i]);
      card.querySelector("small").textContent =
        missing.length ? missing.map(i=>"R"+rows[i].number).join("、")+" 收支待核对" : "";
    };
    select.addEventListener("change",update);
    update();
  }

  // Point the finance card at one round (used when a round is picked in the review panel).
  function financeRound(round) {
    const select = document.querySelector(".finance-card select");
    const option = select && [...select.options].find(o => o.dataset.round === String(round));
    if (option && select.value !== option.value) {
      select.value = option.value;
      select.dispatchEvent(new Event("change"));
    }
  }

  // Charts jump to the round review panel below, which also syncs the finance card.
  function jump(_target, number) {
    window.SH.lineup?.select(number.round);
  }

  function render(root, match) {
    listeners?.abort();
    for (const chart of charts.splice(0)) chart.dispose();
    root.replaceChildren();
    const rows = match.network?.rows || [];
    root.classList.toggle("hidden", !rows.length);
    if (!rows.length) return null;
    listeners = new AbortController();
    registerRhodesTheme();
    const coop = match.mode === "coop";
    const labels = rows.map(r => "R" + r.number);
    const costs = rows.map(r => expenses(r.shop));
    const pending = rows.filter((r,i) => !costs[i] || r.shop.difference !== 0 || r.shop.partial);
    const spent = costs.some(Boolean) ? sum(costs.map(x => x?.total ?? 0)) : null;
    const count = kind => sum(rows.map(r => r.shop?.actions?.filter(a => a.kind === kind).length ?? 0));
    const refresh = spent == null ? null : count("refresh") + " / " + count("free");
    root.innerHTML = `<div class="section-title-main"><h2>逐回合走势</h2>
      <span class="tag ok">抓包 · ${rows.length} 回合</span><span class="section-rule"></span></div><div class="trend-grid"></div>`;
    const grid = root.lastElementChild;
    const series = (name, color, values, type="line", stack) => ({
      name, type, stack, data:values, color, symbol:"circle", symbolSize:6,
      barMaxWidth:22, lineStyle:{width:2.4}, emphasis:{focus:"series"},
    });
    function plot(title, target, tracks, {note="", extra, growth=false}={}) {
      if (!tracks.some(t => t.data.some(v => v != null))) return;
      const card = document.createElement("div");
      card.className = "card timeline-card" + (growth ? " trend-wide" : "");
      const keys = tracks.map(t => `<span><i style="background:${t.color}"></i>${escapeHtml(t.name)}</span>`).join("");
      card.innerHTML = `<div class="card-head"><h3>${title}</h3>
        <div class="legend-inline">${keys}${growth && quiet.length
          ? `<span><i class="zero-ring"></i>${coop ? "零漏零兜" : "零漏怪"}</span>` : ""}</div></div>
        <div class="chart-box"></div>${note ? '<small>'+note+'</small>' : ""}`;
      grid.append(card);
      const chart = echarts.init(card.querySelector(".chart-box"),"rhodes");
      charts.push(chart);
      chart.group = group;
      const axis = {type:"value",min:0,minInterval:1,splitNumber:4,axisLabel:{color:c.muted,fontFamily:FONTS.num},
        splitLine:{lineStyle:{color:c.line,type:"dashed"}}};
      const dual = growth && tracks.some(t => t.yAxisIndex === 1);
      const ticks = dual ? [...labels,"结算"] : labels;
      if (dual) {
        const curve = tracks.find(t => t.id === "growth");
        for (const bar of tracks.filter(t => t.type === "bar")) {
          bar.labelLayout = ({dataIndex,rect}) => {
            const layers = curve.data[dataIndex];
            if (!layers || !bar.data[dataIndex]) return {};
            const lineY = chart.convertToPixel({yAxisIndex:1},layers);
            const gap = rect.y - lineY;
            return gap > -16 && gap < 16 ? {dy:-16-gap} : {};
          };
        }
      }
      // Same draw-in animation as the overview trend chart.
      chart.setOption({
        animationDuration:1000, animationEasing:"cubicOut",
        grid:{left:36, right:dual ? 48 : 12, top:dual ? 34 : 14, bottom:28},
        tooltip:chartTooltip({confine:true, formatter:params => {
          if (!params.length) return "";
          const i = params[0].dataIndex, r = rows[i];
          if (!r && !dual) return "";
          const values = params.filter(p => p.seriesType !== "bar" || !growth || (r && !r.boss));
          return chartTooltipHtml(ticks[i] + (r?.boss ? " · Boss" : ""),
            values.map(p => ({name:escapeHtml(p.seriesName), color:p.color, value:p.value ?? "—"})),
            !r ? (values.some(p => p.value != null)
              ? (match.capture_final_covenants ? "抓包最终结算" : "森空岛最终结算")
              : "未记录结算层数") : extra?.(r,i) || "");
        }}),
        xAxis:{type:"category",data:ticks,axisTick:{show:false},axisLine:{lineStyle:{color:c.lineStrong}},
          axisLabel:{fontFamily:FONTS.num,color:c.muted,fontSize:11,hideOverlap:true}},
        yAxis:dual ? [{...axis,name:"只"}, {...axis,name:"层",position:"right",splitLine:{show:false}}] : axis,
        series:tracks,
      });
      chart.getZr().on("click", e => {
        const point = [e.offsetX,e.offsetY];
        if (!chart.containPixel("grid",point)) return;
        const i = chart.convertFromPixel({xAxisIndex:0},point[0]);
        if (!rows[i]) return;
        const line = dual && chart.getOption().series.at(-1).data[i];
        const onLine = dual && line != null && Math.abs(chart.convertToPixel({yAxisIndex:1},line)-point[1]) < 10;
        jump(onLine ? "bond" : target,{index:i,round:rows[i].number});
      });
      return {chart,card};
    }

    const names = match.network.catalog?.bonds ?? {11:"精准",13:"灵巧",16:"远见"};
    const final = match.skland_synced || match.capture_final_covenants ? match.final_covenants || {} : {};
    const ids = new Set(rows.flatMap(r => Object.keys(r.shop?.battle_bonds || {})));
    for (const id of Object.keys(names)) if (final[names[id]] != null) ids.add(id);
    const bonds = [...ids].map(id => {
      const name = names[id] || "盟约 #"+Number(id);
      const end = final[name] ?? null;
      const values = rows.map(r => r.shop?.battle_bonds?.[id]?.permanent ?? null);
      return {name,end,values:[...values,end],peak:Math.max(0,...values)};
    }).filter(b => b.peak > 0 || b.end > 0)
      .sort((a,b) => (b.end ?? -1)-(a.end ?? -1) || b.peak-a.peak);
    const quantityLabel = {
      show:true, position:"top", distance:4, fontFamily:FONTS.num,
      fontWeight:600, fontSize:11, textBorderColor:c.surface, textBorderWidth:2,
      formatter:p => p.value > 0 ? String(p.value) : "",
    };
    const bars = (name,color,key) => {
      const values = rows.map(r => r.boss ? null : r[key] ?? null);
      if (bonds.length) values.push(null);
      return {
        ...series(name,color,values,"bar","defense"),
        label:{...quantityLabel,color},
      };
    };
    // Only confirmed zero counts get a marker. Boss rounds and missing reports stay blank.
    const quiet = rows.flatMap((r,i) => !r.boss && r.leaked === 0 && (!coop || r.assist_kills === 0)
      ? [{coord:[i,0]}] : []);
    const tracks = [bars("漏怪",c.leak,"leaked")];
    if (coop) tracks.push(bars("兜怪",c.cover,"assist_kills"));
    tracks[0].markPoint = {
      silent:true, symbol:"circle", symbolSize:11, label:{show:false},
      itemStyle:{color:"transparent",borderColor:c.text2,borderWidth:1.5},
      data:quiet,
    };
    if (bonds.length) tracks.push({
      ...series("盟约层数",c.accent,bonds[0].values),
      ...window.SH.core.growthCurveStyle(),
      yAxisIndex:1, id:"growth", z:4,
      label:{...quantityLabel,color:c.text},
    });
    const combined = plot(bonds.length ? "盟约成长" : "防守表现","defense",tracks,{growth:true,
      extra:r => r.boss ? "Boss 回合不统计漏怪与兜怪"
        : [r.hp_cost != null ? "扣血 "+r.hp_cost : "", r.hp_after != null ? "剩余生命 "+r.hp_after : ""]
          .filter(Boolean).join(" · ")});
    if (combined && bonds.length) {
      const {card,chart} = combined;
      const picker = document.createElement("details");
      picker.className = "trend-cov-dropdown";
      picker.innerHTML = `<summary class="trend-cov-trigger is-filtered" aria-label="选择盟约"></summary>
        <div class="trend-cov-menu"><small>选择盟约</small><div class="trend-cov-grid">
          ${bonds.map((b,i) => `<button class="trend-cov-item" type="button" data-index="${i}">
          ${window.SH.core.gameIcon("bond",b.name,16,{tooltip:false})}
          <span class="tci-label">${escapeHtml(b.name)}</span></button>`).join("")}
        </div></div>`;
      card.querySelector(".card-head").append(picker);
      const trigger = picker.querySelector("summary");
      const select = index => {
        const b = bonds[index];
        trigger.innerHTML = `${window.SH.core.gameIcon("bond",b.name,16,{tooltip:false})}
          ${escapeHtml(b.name)}
          <svg class="trend-cov-caret" viewBox="0 0 16 16"><path d="M4 6l4 4 4-4"/></svg>`;
        picker.querySelectorAll("button").forEach((btn,i) => btn.classList.toggle("active",i===index));
        tracks.find(t => t.id === "growth").data = b.values;
        chart.setOption({series:[{id:"growth",name:b.name+" · 层数",data:b.values}]});
        picker.open = false;
      };
      select(0);
      picker.addEventListener("click",event => {
        const button = event.target.closest("button[data-index]");
        if (button) { select(Number(button.dataset.index)); trigger.focus(); }
      });
      document.addEventListener("click",event => {
        if (!picker.contains(event.target)) picker.open = false;
      },{signal:listeners.signal});
      picker.addEventListener("keydown",event => {
        if (event.key === "Escape") { picker.open = false; trigger.focus(); }
      });
    }
    if (rows.some(r => r.shop)) renderFinance(grid, rows, costs, pending, match.strategy);
    echarts.connect(group);
    return {spent,refresh};
  }

  window.SH.networkTrends = {render,financeRound,resize:() => charts.forEach(chart => chart.resize())};
})();
