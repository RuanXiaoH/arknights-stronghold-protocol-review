# 卫戍协议复盘 · 前端重构规范 v2

> 本文件取代 v1，是实现者的**唯一审美与结构依据**。规范未覆盖的细节，按「克制、硬朗、信息优先」自行判断。
> 参考对象：**tactics.tools / MetaTFT**（自走棋统计的信息密度与对局卡片）、**OP.GG**（生涯总览与近期战绩条）、**明日方舟本体 UI**（视觉语言）。

---

## 0. 硬性约束

1. **后端 API 不改**：`StatsApi` 现有方法签名和返回结构保持不变。唯一允许的新增见第 3 节（资源下载脚本，不改 API）。
2. **纯原生**：HTML / CSS / JS + 本地 `vendor/echarts.min.js`。不用框架，不用构建工具，不引外部 CSS/字体 CDN。
3. **页面通过 `file://` 加载**（`app.py` 中 `index_html.as_uri()`），所以**不能用 `fetch()` 读本地 JSON**。本地数据一律用 `<script>` 加载 JS 文件。
4. 每个阶段完成后运行 `.\.venv\Scripts\python.exe -m pytest -q` 并全部通过，然后用 `.\.venv\Scripts\python.exe tools\preview_ui.py` 目视检查。
5. 窗口默认 1380×860，最小 1080×700。两种尺寸下都不能横向溢出。

---

## 1. 信息架构

```
┌ 顶栏 TopBar（全局固定）──────────────────────────────────────────────┐
│ [卫] 卫戍协议复盘   [ 总览 OVERVIEW ] [ 对局 MATCHES ]      全局筛选 ▾  ● 森空岛 已同步 12-07 15:20 ⟳ │
└──────────────────────────────────────────────────────────────────────┘
  #/overview              → 总览页（生涯 / 历史聚合）
  #/matches               → 对局页，默认选中最新一局
  #/matches/<match_id>    → 对局页 + 指定单局详情
```

- **用 hash 做路由**：`hashchange` 时切换视图；浏览器后退键可用。
- **全局筛选**（模式 / 难度 / 策略 / 是否包含演示数据）放在顶栏，**两个视图共用一个筛选状态**：总览传给 `get_overview_stats(include_demo, mode, difficulty, strategy)`，对局列表传给 `list_matches(...)`。下拉选项取自 `overview.filter_options`。
- **森空岛状态胶囊**：调用 `get_skland_status()`；点击 ⟳ 调用 `sync_skland()`，同步过程中按钮转圈并禁用，结束后刷新当前视图，并用 toast 提示结果。
- 总览页里任何「某一局」的元素（走势图的柱、近期战绩点）都可以点击，跳转到 `#/matches/<id>`。

---

## 2. 视觉语言：「罗德岛战术终端」

**要**：直角或切角、1px 细线、大号窄体数字、英文小标签做层级装饰、斜纹警示条、取景框角标、**官方游戏图标作为主要视觉元素**。
**不要**：大圆角、毛玻璃、彩色渐变背景、霓虹发光、多层阴影、emoji、弹跳动画。

### 2.1 Design Tokens（替换 `:root`；保留现有变量名，因为 app.js 在用）

```css
:root {
  --bg:#0a0b0d; --sidebar:#0e1012; --surface:#131518; --surface-2:#191c20; --surface-3:#22262b;
  --line:rgba(255,255,255,.07); --line-strong:rgba(255,255,255,.14); --grid-dot:rgba(255,255,255,.035);
  --text:#eceef0; --text-2:#a9aeb5; --muted:#6b717a;

  --accent:#ffcc00; --accent-dim:rgba(255,204,0,.14); --accent-ink:#111;   /* 警示黄，面积 < 5% */
  --rhodes:#0098dc;                                                        /* 游戏内 ba.vup 蓝 */

  --win:#4fd18b; --loss:#f0524f; --leak:#f0524f; --cover:#2ec5d3; --gold:#ffcc00;
  --base:#3a9be6; --tier:#7fa8ff; --refresh:#a98bf5; --equip:#2ec5d3; --other:#5d646e; --waste:#ff7a45;

  --radius:2px; --radius-sm:1px; --chamfer:10px;
  --font-cn:"HarmonyOS Sans SC","Microsoft YaHei UI","PingFang SC",system-ui,sans-serif;
  --num-font:"Bahnschrift","DIN Alternate","Segoe UI",sans-serif;
  --label-font:"Bahnschrift SemiCondensed","Bahnschrift","Consolas",monospace;
  --ease:cubic-bezier(.2,.7,.2,1); --dur:180ms;
}
```
ECharts 等 JS 内的颜色一律通过 `cssVar('--xxx')` 读取，**不允许写死十六进制颜色**。

### 2.2 胜率色阶（全局统一，封装成 `rateColor(r)`）
| 胜率 | 颜色 |
|---|---|
| ≥ 65% | `--accent` |
| 55–65% | `--win` |
| 45–55% | `--text` |
| 35–45% | `--text-2` |
| < 35% | `--loss` |
样本量 < 3 局时整体降为 `--muted`，并加 `title="样本不足"`。

### 2.3 排版
| 层级 | 规格 |
|---|---|
| Display（结果字、大胜率） | `--num-font` 56–72px / 700 / -0.02em |
| KPI 数字 | `--num-font` 24–28px / 600 / tabular-nums |
| H2 区块标题 | 16px / 600 |
| H3 卡片标题 | 13px / 600 / `--text-2` |
| 英文标签 `.label-en` | `--label-font` 10–11px / uppercase / letter-spacing .18em / `--muted`，加 `aria-hidden` |
| 正文 | 13px / 1.6 |

### 2.4 标志性组件（全局复用）
- **切角卡片 `.card`**：右上角用 `clip-path` 切出 `--chamfer`，切口补一条 1px 斜线。
- **区块标题 `.section-title`**：左侧 3×16px 黄色竖条 + 中文标题 + 英文标签（如 `STRATEGY / 03`）+ 一条延伸到行尾的 hairline。
- **斜纹警示条 `.stripe-warn`**：`repeating-linear-gradient(-45deg, var(--accent) 0 6px, #111 6px 12px)`。用于「演示数据」标记和失败结果的顶边（失败时用红黑配色）。
- **取景框角标 `.viewfinder`**：四角各一个 12px 的 L 形角标，**不画完整边框**。用于阵型快照、雷达图、空状态。
- **背景点阵**：主内容区背景 `radial-gradient(var(--grid-dot) 1px, transparent 1px) 0 0/20px 20px`。
- **游戏图标 `<GameIcon>`**（JS 函数 `gameIcon(kind, key, size)`，见第 3 节）：
  - 干员头像：方形，1px `--line-strong` 边框，底部 2px 条按商店等级上色（1–6 级用 灰/绿/蓝/紫/黄/橙）。
  - 盟约图标：不加底框，右下角叠加层数徽章（黑底、`--num-font` 11px）；已激活的盟约图标全彩，未激活的灰度 + 50% 透明度。
  - 策略图标：40px，旁边放发起人头像（24px，左下角压住策略图标一部分）。
  - 加载失败时：退回到文字方块（取名字第一个字，`--surface-3` 底）。
- **Tooltip**（统一一个 `#tip` 浮层）：盟约、策略、道具的 `effect` 字段带游戏富文本标签，要解析着色：
  `<@ba.vup>…</>` → `--rhodes`；`<@autochess.dgreen>…</>` → `--win`；`<@autochess.gray>…</>` → `--muted`；其他 `<@xxx>…</>` → 只保留文字；`\n` 和字面量 `\\n` → 换行；形如 `<在场…>` 的条件段落 → 以 `--text-2` 小标题样式显示。

---

## 3. 游戏素材方案（官方 CDN → 本地缓存）

**数据源**：`data/skland_resource_cache.json`，内含官方 CDN（web.hycdn.cn / bbs.hycdn.cn）的素材链接：

| 键 | 主键 | 可用字段 |
|---|---|---|
| `chars[]` | `charId` / `name` | `avatarUrl`、`halfBodyUrl`（立绘）、`professionIconUrl`、`subProfessionIconUrl` |
| `bonds[]`（盟约） | `bondId` / `name` | `iconUrl`、`activeCount`、`effect`、`chars[]` |
| `strategies[]` | `strategyId` / `name` | `iconUrl`、`initiatorName`、`initiatorIconUrl`、`effect`、`hp` |
| `items[]`（装备/道具） | `itemId` / `name` | `iconUrl`、`effectDesc`、`shopLevel` |
| `image[0]` | — | `backgroundPc`（赛季主视觉）、`logoPc`、`iconPc` |

**新增 `tools/fetch_assets.py`**（新增脚本，不改 API）：
1. 读取上面的缓存文件，把全部素材下载到 `src/stronghold_stats/ui/web/assets/game/{chars,portraits,bonds,strategies,items,season}/<id>.png`。已存在的文件跳过；失败的记录下来，不中断整体流程。
2. 生成 `src/stronghold_stats/ui/web/assets/game/manifest.js`：
   ```js
   window.GAME_ASSETS = {
     chars:      { "<charId>": { name, avatar:"assets/game/chars/<id>.png", portrait:"...", remote:"https://..." } },
     charByName: { "艾丝黛尔": "<charId>" },
     bonds:      { "<名称>": { id, icon, activeCount, effect } },
     strategies: { "<名称>": { id, icon, initiator, initiatorIcon, effect, hp } },
     items:      { "<名称>": { id, icon, effect, shopLevel } },
     season:     { background, logo, icon, name }
   };
   ```
   业务数据（`by_strategy`、`by_primary_covenant`、`final_covenants`）**按中文名索引**，所以 bonds/strategies/items 以名称为 key。干员优先用 `char_id`，没有时用 `charByName` 兜底。
3. `index.html` 用 `<script src="assets/game/manifest.js" onerror="window.GAME_ASSETS={}">` 引入。**文件缺失时界面也必须正常工作**（退回到远程 URL，再退回到文字方块）。
4. 在 `.gitignore` 中加入 `src/stronghold_stats/ui/web/assets/game/`；README 补一句「首次运行 `python tools/fetch_assets.py`」。
5. 附带一个测试：用一个迷你缓存 JSON 加上 mock 掉的下载函数，验证 manifest 结构正确。

**PRTS（prts.wiki）只作补充**：Boss 头像、赛季 UI 纹理等不在缓存里的素材，可以手动从 PRTS 取，放到 `assets/game/extra/`，并在 README 注明来源（PRTS 内容采用 CC BY-NC-SA 许可）。**不要写爬虫批量抓取 PRTS。**

---

## 4. 总览页 `#/overview`

数据：`get_overview_stats(...)` 和 `get_career()`。从上到下：

```
┌ A. 生涯横幅 CAREER ─────────────────────────────────────────────────┐
│ [赛季主视觉 backgroundPc 作背景，从左到右叠 bg→透明 的遮罩]           │
│ [头像] 博士名  Lv.120   赛季「规程」序列I         [ 胜率圆环 58.3% ]  │
│        奖杯 1,240 · 获赞 88                       总 48 局 28胜 20负 │
│        联机 30局 63% ███████░░   单人 18局 50% █████░░░░              │
└──────────────────────────────────────────────────────────────────┘
┌ B. KPI 条（一张横向卡片，各项用竖线分隔，不拆成小卡片）──────────────┐
│ AVG ROUND 11.4 │ AVG TIME 24:10 │ AVG SPEND 312 │ AVG KILLS 186 │    │
│ SECRET BOSS 6 │ MAX STACK [盟约图标] 9层                              │
└──────────────────────────────────────────────────────────────────┘
┌ C1. 近期走势 RECENT · 2/3 宽 ──────────────┐┌ C2. 难度 DIFFICULTY · 1/3 ┐
│ 近期战绩条：● ● ○ ● ●……（最近 20 局，胜绿 ││ 每个 模式×难度 一行：     │
│   负红，hover 显示策略，点击跳转）          ││ 名称   场次  胜率条  均回合│
│ ECharts：柱 = final_round（胜负着色），    ││                           │
│   折线 = kill_count（右轴），点击柱跳转     ││                           │
└────────────────────────────────────────────┘└───────────────────────────┘
┌ D. 策略表现 STRATEGY（tactics.tools 风格的可排序表）──────────────────┐
│ [策略图标+发起人] 名称 │ 场次 │ 胜率（数字+细条，胜率色阶）│ 均消费 │ 均时长 │
│ 点击表头排序；点击行 → 把全局筛选设为该策略                           │
└──────────────────────────────────────────────────────────────────┘
┌ E. 盟约 COVENANT（标签页：核心盟约 │ 出场频率 │ 非叠层盟约）───────────┐
│ 图标卡片网格，每张：[图标 48px] 名称 / 场次 / 胜率 / 平均·最高层数     │
│ 按场次排序；hover 显示 effect 富文本                                  │
└──────────────────────────────────────────────────────────────────┘
┌ F. 常用干员 OPERATORS · 2/3 ───────────────┐┌ G. 首领 BOSS · 1/3 ────────┐
│ 头像网格（top 20），每格：头像 + 右上角上场 ││ Boss 名  普通击杀 │ 隐藏击杀 │
│ 次数徽章 + 底部胜率条；hover 显示精英化率   ││ 隐藏击杀用 --accent       │
└────────────────────────────────────────────┘└───────────────────────────┘
```

- `get_career()` 返回 null 时：横幅只显示本地统计，右侧放一个「连接森空岛」的次要按钮。
- 任何区块的数据为空时：区块不隐藏，改为显示取景框角标风格的空状态 + 一行说明。
- 数据有 `is_demo` 时，横幅左上角显示斜纹「演示数据」标签。

---

## 5. 对局页 `#/matches/<id>`

### 5.1 布局
左侧列表 320px + 右侧详情，各自独立滚动（替代现有 264px 侧栏）。

### 5.2 对局卡片（MetaTFT 风格，列表核心）
```
┃[策略图标]  众志合一            通关  R14 │
┃  +发起人   联机·高难 · 12-07 15:15 · 24:10│
┃  [盟约][盟约][盟约] ⁹ ⁶ ³   +2            │  ← 最终盟约图标 + 层数，最多 4 个
```
- 左侧 3px 结果条（胜 `--win` / 负 `--loss`）；选中时变 `--accent`，背景 `--surface-3`，右上角切角。
- 只有森空岛记录、没有本地回合数据的局（`rounds` 为空）：右下角显示一个小标签「仅概要」。
- 列表顶部：筛选结果统计（`共 48 局 · 胜率 58%`），按日期分组（今天 / 昨天 / 更早的显示日期），组标题用英文标签样式。

### 5.3 单局详情（从上到下）
1. **Hero**：超大结果字（`通关` / `失败`）配英文 `MISSION CLEAR` / `MISSION FAILED`；右侧放描边大字回合号 `R14` 作为水印（`-webkit-text-stroke`）；策略图标 + 名称 + 元信息；KPI 横条。失败时顶部加红黑斜纹条。
2. **最终阵容 FINAL SQUAD（新增区块）**：`final_squad` 显示为头像行（精英化的加一颗 ★），`final_covenants` 显示为盟约图标行（带层数，`primary_covenant` 放第一个并加黄色下划线），`active_non_stack_covenants` 显示为灰色小图标。另有 Boss / 隐藏 Boss 行。
3. **六维能力评估**：沿用现有逻辑，只改样式（本局：`--accent` 实线 + `--accent-dim` 面；历史平均：`--text-2` 虚线）。
4. **对局配置**：开局盟约 / Ban 位 / 被 Ban 盟约，**全部用图标**展示（Ban 掉的用灰度图标加红色斜杠），可以和「本局要点」并排。
5. **经济 / 防守与成长 / 回合复盘 / 明细表**：沿用现有数据逻辑，按第 6 节统一 ECharts 主题。
6. **`rounds` 为空时**：第 5 项整块替换为一张说明卡：「本局仅有森空岛概要数据，没有本地逐回合记录」。前 1–4 项照常显示。

### 5.4 回合复盘细节
- 回合条：每个回合一个 36×44 直角格，显示 `01…14`；底部是 3px 分段指示（升本 `--tier`，漏怪 `--leak`，兜怪 `--cover`）。选中态：黄色外框 + 上方一个小三角。
- 快照：16:9 + 取景框角标 + 左上角 `ROUND 07 · PRE-BATTLE` 标签；切换回合时淡入 120ms。
- 键盘 ← → 必须继续可用（只在对局页生效）。

---

## 6. ECharts 统一主题 `rhodes`
在 core 中执行 `echarts.registerTheme('rhodes', …)`，所有图表都用 `echarts.init(el, 'rhodes')`：
- 背景透明；字体 `Bahnschrift, Microsoft YaHei UI`；轴文字 `--muted`；坐标轴线 `--line-strong`；分隔线 `--line` 虚线。
- 柱子直角，`barMaxWidth: 14`；折线 `width: 2`，`symbol: 'emptyCircle'`，不平滑；面积用纵向渐变（顶部 20% 透明度 → 底部 0）。
- Tooltip：`--surface` 底，1px `--line-strong` 边，左侧 3px `--accent` 条，直角，无阴影。
- 选中回合：用 `markArea` 画一条 `rgba(255,204,0,.08)` 的竖带（与回合复盘联动）。
- 窗口 resize 时对所有实例调用 `chart.resize()`（用一个防抖的 ResizeObserver）。

---

## 7. 代码组织（拆分 68KB 的 app.js，不引入构建工具）

```
web/
  index.html
  style.css               → 拆为 css/tokens.css, css/base.css, css/components.css, css/overview.css, css/match.css
  js/core.js              → api 封装、cssVar、rateColor、escapeHtml、格式化、ECharts 主题、tooltip、richText、gameIcon
  js/store.js             → 全局筛选状态 + 订阅；森空岛状态
  js/router.js            → hash 路由，切换视图
  js/view-overview.js     → 总览页
  js/view-match.js        → 对局列表 + 单局详情（从现有 app.js 迁移，逻辑尽量原样搬）
  js/main.js              → 启动入口
  assets/game/manifest.js → 由 fetch_assets.py 生成
```
- 全部是普通 `<script>`，按依赖顺序引入，共享一个命名空间 `window.SH = {}`。不用 ES module（`file://` 下有限制）。
- 迁移现有逻辑时**先搬再改**：第一步只做拆分，行为完全不变，测试通过后再改样式。

---

## 8. 动效
- 只对 `background / color / border-color / opacity / transform` 做过渡，时长 `var(--dur) var(--ease)`。
- 切换视图 / 切换对局：各区块依次做 `opacity 0→1 + translateY(6px→0)`，间隔 40ms，总时长 ≤ 400ms。
- 必须加：`@media (prefers-reduced-motion: reduce) { *,*::before,*::after { animation:none!important; transition:none!important; } }`

---

## 9. 实施阶段（按顺序；每个阶段独立可验收）

| # | 阶段 | 内容 | 验收 |
|---|---|---|---|
| P0 | 拆分 | 按第 7 节拆分 js/css，行为零变化 | 测试通过，界面与改前一致 |
| P1 | 素材管线 | `tools/fetch_assets.py` + manifest + `gameIcon()` + 兜底 + 测试 | 执行一次后图标能显示；删掉 manifest 界面不报错 |
| P2 | 框架 | tokens、顶栏、hash 路由、全局筛选、森空岛状态胶囊、toast | 两个视图可以切换，筛选在两边同步 |
| P3 | 总览上半 | A 生涯横幅、B KPI、C 走势与难度 | 点击走势柱能跳转到对应单局 |
| P4 | 总览下半 | D 策略表、E 盟约网格、F 干员、G Boss、tooltip 富文本 | 图标齐全，富文本着色正确 |
| P5 | 对局列表 | 新的对局卡片、日期分组、「仅概要」标签 | 320px 宽内不溢出 |
| P6 | 单局详情 | Hero、最终阵容、配置图标化、无回合数据时的状态 | demo 局和仅森空岛局都显示正常 |
| P7 | 图表与复盘 | rhodes 主题、选中联动、回合条、快照取景框 | ← → 可用，图表随窗口 resize |
| P8 | 收尾 | 空状态、动效、reduced-motion、1080×700 检查、README | 无溢出、无控制台报错 |

每个阶段结束：跑测试 → 目视检查 → 简要汇报（改了什么、偏离规范的地方及原因）→ 进入下一阶段。
