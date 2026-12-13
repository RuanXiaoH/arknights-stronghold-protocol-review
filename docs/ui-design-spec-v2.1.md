# 卫戍协议复盘 · 规范 v2.1 增量（在 v2 基础上修改）

> v2 中与本文件冲突的地方，以本文件为准。v2 中没有被本文件提及的部分保持不变。
> 分为两部分：**A. 后端任务**（可以单独开一个对话并行做）和 **B. 前端调整**（发给正在做 v2 的对话）。

---

## A. 后端任务（只改 Python，不动 web/）

### A1. 每局记录补充字段
森空岛的 `history.records[]` 里有这些字段，目前没有存：

| 森空岛字段 | 新增 MatchRecord 字段 | 用途 |
|---|---|---|
| `title` | `title_id: str = ""` | 单局获得的称号（如 `comment_11`） |

- `mapper.py` 负责映射；`db.py` 建表时加列，**对已有数据库用 `ALTER TABLE ... ADD COLUMN` 做兼容迁移**（先检查列是否存在）。
- `to_dict()` 输出该字段。（奖杯只增不减，没有分析价值，**不需要**存 trophyBefore/After。）重新执行同步后旧记录能补全。
- 如果能从 `career.normalTitles` / `specialTitles` 建立 `id → name` 映射，就在 `get_match_detail` 结果中附加 `title_name`。

### A2. `compute_overview_stats` 新增字段（**只增不改**，现有字段原样保留）

```python
"round_distribution": [            # 全部筛选后的对局，按 final_round 统计
    {"round": 9, "wins": 0, "losses": 3}, ...   # 按 round 升序，round 从 1 到最大值，中间缺的轮次补 0
],
"tier_timing": {                   # 只统计有本地 rounds 的对局
    "sample": {"wins": 4, "losses": 2},
    "curve": [                     # 每回合的平均商店等级（shop_tier）
        {"round": 1, "win_avg_tier": 1.0, "loss_avg_tier": 1.0, "win_n": 4, "loss_n": 2}, ...
    ],
    "reach": [                     # 首次达到 N 本的平均回合（shop_tier >= N 的第一个回合）
        {"tier": 2, "win_avg_round": 3.2, "loss_avg_round": 4.0, "win_n": 4, "loss_n": 2}, ...
    ]                              # tier 从 2 到 6；没有样本的值为 None
},
"operator_winrates": [             # 所有上场次数 >= 3 的干员，按 win_rate 降序、picks 降序排列
    {"char_id", "name", "avatar_url", "picks", "wins", "win_rate", "upgrade_rate"}
],
```
- `recent_trend` 中每一项追加 `title_id`。
- `totals` 追加 `boss_kill_matches`（击杀过普通 Boss 的局数）；`secret_boss_kills` 保持不变。
- 「最低上场次数 3」写成模块常量 `MIN_OPERATOR_PICKS = 3`。

### A3. 预留：单局 DPS（只定义结构，暂不实现采集）
在 `MatchRecord` 上加 `damage_stats: list[dict] = []`，结构为 `{"char_id", "name", "damage": int, "dps": float | None}`。持久化方式自定（建议存成 JSON 列），由 `to_dict()` 输出。暂时没有数据来源，保持为空列表即可。

### A4. 测试
在 `tests/test_db.py` / `tests/test_skland.py` 中为以上每个新字段补测试：迁移旧库、round_distribution 补零、tier_timing 胜负分组、operator_winrates 阈值。`pytest -q` 必须全部通过。

---

## B. 前端调整

> 所有新字段都要**防御性读取**：字段不存在（后端还没合入）时，对应区块显示空状态，**不能报错**。

### B1. 总览页新布局（替换 v2 第 4 节的区块顺序）

```
┌ A. 生涯横幅 ──────────────────────────────────────────────────────┐
│ [头像] 博士名 Lv.86 · 规程等级16 · 赛季「规程」序列I    [胜率圆环]   │
│ 小字：奖杯 840 · 获赞 184 · 击杀 Boss 41 局（隐藏 6）    186 局 107胜 │
└──────────────────────────────────────────────────────────────────┘
  ↑ 删除联机/单人胜率条。career.mode 就是「规程等级16」

┌ B. KPI 条：AVG ROUND │ AVG TIME │ AVG SPEND │ AVG KILLS │ MAX STACK ┐   ← 删掉 SECRET BOSS 一项

┌ C. 近期走势 RECENT · 2/3 ─────────────────┐┌ D. 六维评价 PROFILE · 1/3 ┐
│ 战绩条（最近 20 局）                       ││ 森空岛官方六维雷达         │
│ ECharts 双轴：                            ││ （见 B2）                  │
│  · 柱：final_round（胜负着色，主角）       ││ 下方：最常获得的称号 Top 5 │
│  · 折线：kill_count（右轴，--text-2，次要） ││                           │
│  · 虚线：近 5 局滚动胜率（右轴，--accent）  ││                           │
│ 点击 → 跳转单局                            ││                           │
└──────────────────────────────────────────┘└──────────────────────────┘
┌ E. 止步回合 ELIMINATION · 1/2 ────────────┐┌ F. 升本节奏 TIER TIMING · 1/2 ┐
│ round_distribution 堆叠柱：                ││ 两条折线：胜局 / 败局 的每回合 │
│  败局 --loss 在下，胜局 --win 在上          ││ 平均商店等级（curve）          │
│ 标出败局最集中的回合（众数）+ 一句结论：     ││ 下方小表 reach：              │
│ 「你最常在第 9–11 回合止步」               ││ 4本：胜局 R6.2 / 败局 R8.0     │
│                                          ││ 右上角显示样本量「本地 6 局」   │
│                                          ││ 样本少于 3 局时整块降为灰色并提示│
└──────────────────────────────────────────┘└──────────────────────────────┘
┌ G. 策略表现 STRATEGY（同 v2，不变）────────────────────────────────┐
┌ H. 盟约 COVENANT（同 v2，不变）────────────────────────────────────┐
┌ I. 干员胜率 OPERATORS（替换 v2 的常用干员）─────────────────────────┐
│ 数据源 operator_winrates（≥3 场）。横向条形列表，两列排布：          │
│ [头像] 名称 ……… 胜率条（胜率色阶） 62% · 13 场                       │
│ 表头注明「至少 3 场」；没有字段时退回 top_operators 并标注「按场次」   │
└──────────────────────────────────────────────────────────────────┘
```
**删除**：v2 的 C2 难度表、G Boss 区块。全局筛选里的模式/难度下拉保留。

### B2. 六维雷达：从单局页移到总览，改用森空岛官方数据
- 数据源：`get_career().title_type_cnt`，共 6 个键：`BOND`、`CHAR`、`COIN`、`DAMAGE`、`EQUIP`、`KILL`。
- 轴标签暂定为：盟约 / 干员 / 经济 / 伤害 / 装备 / 击杀。⚠️ **标签文字和轴的顺序需要对照森空岛 App 的六维图确认**，写成一个常量 `PROFILE_AXES`，方便以后改。
- 雷达半径归一化：以 6 项中的最大值为满格；每个顶点标注原始数值。
- 下方「最常获得的称号 Top 5」：`normal_titles` 和 `special_titles` 合并，按 `count` 降序排列，显示为 chips（`名称 ×次数`），特殊称号用 `--accent` 边框。
- career 为 null 时：区块显示空状态，提示「同步森空岛后显示」。
- **单局页删除整个六维雷达卡片**（以及 `computeRadarProfile` 等只为它服务的代码）。单局 Hero 中，如果有 `title_name` / `title_id`，就显示一个称号徽章。

### B3. 单局页：预留 DPS 区块
位置：在「最终阵容」之后。只有 `match.damage_stats` 是非空数组时才渲染，否则整个区块不出现（不显示空状态）。
```
┌ 伤害统计 DAMAGE ───────────────────────────────────────────┐
│ [头像] 名称   ████████████████████  128,400   31.2%   DPS 412 │
│ [头像] 名称   ███████████           70,100    17.0%   DPS 230 │
└───────────────────────────────────────────────────────────┘
```
- 按 damage 降序；条长相对第一名；第一名的条用 `--accent`，其余用 `--text-2`；百分比为占全队伤害的比例；`dps` 为空时不显示该列。
- 请先在 demo 数据中造一份假的 `damage_stats` 验证样式，**不要提交到后端**（只在前端开发时临时注入）。

### B4. 单局页图表对齐（低成本的「时间轴」）
经济、防守、成长三张图：统一 `grid.left/right`，使相同回合在纵向上对齐；用 `echarts.connect()` 联动 axisPointer，在任意一张图上悬停，三张图同时显示该回合的指示线。

### B5. 富文本解析补充
`data/skland_resource_cache.json` 里的 `richText` 有完整的官方映射（如 `"ba.vup": "<color=#0098DC>{0}</color>"`）。请在 `tools/fetch_assets.py` 生成 manifest 时，把这份映射一并输出为 `window.GAME_ASSETS.richText = { "ba.vup": "#0098DC", ... }`（只提取颜色）。富文本解析器优先查这个表，查不到再用 v2 第 2.4 节的固定映射。
