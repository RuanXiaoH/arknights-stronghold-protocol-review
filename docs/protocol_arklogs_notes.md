# ArkLogsBeta 卫戍协议（AutoChess）报文解析笔记

来源：ArkLogsBeta（Python 3.12）`arklog_beta/wire.py`、`session.py`、`stats.py`、`shop_watch.py`、`bond_rules.py`、`wave_power.py` 的字节码反汇编。
本文只描述布局与语义，用于编写独立解码器；不含原代码。wire.py 文档串称布局对应 "PC-CN V3_1"、GameAssembly 构建 `CF7956BF88A61986…` 的 IL2CPP 声明（ServerNetMsgSerializer / ByteArray）。

标注 **待验证** 的条目是从变量名/用法推断而来，未经抓包确认。

本项目后续用单人实机录制确认了金币余额、操作请求、战斗和事件字段，并留下了逐回合对账结果。见 [2026-12-10 单人抓包实测](protocol_solo_capture_20261210.md)。下文标明 ArkLogs 的历史行为与本项目新增的实测结果。

---

## 1. 分帧（framing）

- 每条消息：`!II` 大端头 = `(body_length: u32, message_id: u32)`，随后是 `body_length` 字节的 body。头本身 8 字节，不计入 length。
- 合法性：`body_length <= 131072`（`_MAX_BODY`），`0 < message_id < 65536`，否则视为未对齐，向前滑动 1 字节重试。
- 心跳：上行 id=1、下行 id=2，且 `body_length == 12` 时视为心跳，直接丢弃（不交给解码器）。
- **对齐策略**（每方向一个 `_Stream{pending, aligned}`）：
  - 未对齐时，只接受"锚点"消息：id 在最小长度表中且 `length >= 最小长度`，否则逐字节滑动。
    - 下行最小 body：300→52，302→33，306→4，310→2，344→2，348→10。
    - 上行最小 body：303→2，311→10，313→6，341→7，367→11。
  - 锚点候选必须能被 `decode_message` 完整解码（无 WireError）才置 `aligned=True`；之后所有消息无条件按长度切分。
  - 例外：id=300 解码失败但已读出 roster（含 `banned_units`）且场景回合为 0/1 时，跳过 1 字节继续（开局 300 版本差异容错）。
- **断流恢复** `find_downstream_phase(data, minimum_round)`：在下行缓冲中搜索 `00 00 01`（id 300/302 的高 3 字节），`start = pos-4` 为头起点；要求 id∈{300,302} 或长度满足最小表，能解码为 `kind=='phase'` 且 `max(1,min_round) <= round <= 15`，返回 `(offset, round, phase)`。session 在 TCP 丢包超过 2 秒（`DOWNSTREAM_GAP_WAIT`）后用它重新同步。

## 2. 基本读取原语（`_Reader`）

全部大端，无 varint。

| 原语 | 布局 |
|---|---|
| `read(fmt)` | `struct.unpack('!'+fmt)`，越界抛 WireError |
| `count()` | `u16` 元素个数；若 > 剩余字节数则报错（粗略合理性检查） |
| `string()` | `u16 长度 + UTF-8 字节`（errors=replace） |
| `ints()` | `u16 n + n × i32` |
| `boolean()` | `u8`，非零为真 |
| `take(n)` | 跳过/取原始 n 字节 |
| `finish()` | 要求 body 恰好读完，否则 WireError（所以每种消息布局必须完全吻合） |

`_skip(fields)` 通用跳过描述：整数 n = 跳 n 字节；`'str'` = 跳一个 u16 字符串；`('list', child)` = 读 u16 个数，child 是单个整数时跳 `count*child` 字节，否则对每个元素递归跳 child。

## 3. 公用子结构

### 3.1 runtime 列表（`_runtime`）
`count(u16, ≤4)` × 14 字节 `BBBBhBBBBi`：
| 偏移 | 类型 | 含义 |
|---|---|---|
| 0 | u8 | uid（座位 1–4） |
| 1 | u8 | finished（bool，本回合已结束/已淘汰？**待验证**） |
| 2 | u8 | connection（连线状态） |
| 3 | u8 | 未知 |
| 4 | i16 | hp（玩家生命） |
| 6 | u8 | state |
| 7–9 | 3×u8 | 未知 |
| 10 | i32 | boss 伤害累计（boss 回合用） |
返回 `damage{uid:boss}`、`status{uid:{hp,finished,connection,state}}`。

### 3.2 场景头（`_scene_header`）
`bBBq`（11 字节）：`i8 未知, u8 state, u8 round_number, i64 未知（疑为时间戳，**待验证**）`。state 必须在 {0..9, 100..104}，否则 WireError。

state → phase 映射（`_PHASES`，未列出的为 `'other'`）：
| state | phase | state | phase |
|---|---|---|---|
| 1 | loading | 8 | end |
| 2 | special_prep | 9 | pause |
| 3 | prep | 100 | battle_wait |
| 4 | self（自己防守） | 101 | boss_wait |
| 5 | assist（协防） | 102 | prep |
| 6 | boss | 103 | special_prep |
| 7 | settle（结算） | 104 | boss |

### 3.3 刷怪预告 `_spawn_preview`
`u8 enemy_type, str enemy_id, i8 action_index, u8 count, u8 round_number`。

### 3.4 刷怪组 `_spawn_group(player)`
`str enemy_id, i8 action_index, i32 effect_id, ints instances`（实例 id 列表）。
`_spawn_groups`：`count × { u8 player; count × _spawn_group }`。

### 3.5 漏怪 `_escaped_enemy`
`u8 owner, str enemy_id, i32 inst_id, bool is_token, bool is_special`。

### 3.6 特殊效果 `_special_effects`
`count × (str effect_id, i32 value)`。

### 3.7 站位 `_positions`
`count × iiBB`（10 字节）：`i32 instance, i32 position, u8, u8`。position < 0 表示不在棋盘上（备战区）。

### 3.8 羁绊行（7 字节，`_bond_rows` 解为 `!BhhBB`）
| 偏移 | 类型 | 含义 |
|---|---|---|
| 0 | u8 | active（0/1→bool，其他→None） |
| 1 | i16 | persistent（永久层数） |
| 3 | i16 | temporary（临时层数） |
| 5 | u8 | identifier（羁绊编号） |
| 6 | u8 | characters（人数） |
特例：identifier=17 且整行为 `00000000001100` 时标记 `miracle_inactive`。

### 3.9 部署状态 `_deployed_state`（= `_DEPLOYMENT[1:]`）
1. `count ×`：`i32 instance; ints attachments; HBBB`（取 u16 作为该实例的棋子数值 id `pieces[inst]`，后 3 字节未知）。
2. `count × iH`：装备 `(i32 instance, u16 equip_id)` → `equipment` 字典（**待验证** 键/值含义）。
3. `count × 6 字节`：跳过（装备或陷阱）。
4. `_positions`。
5. `count × 7 字节` 羁绊行。
返回 `{pieces, positions, attachments, equipment}` 与原始羁绊行。

### 3.10 备战/商店 `_preparation`（一名玩家一条）
按顺序：
1. `BhB`：`u8 player(座位), i16 hp, u8 round`。
2. `7B`：`[0]=shop_level`（商店等级），`[4]=goods_type`，`[6]=special`（特殊刷新状态）。本项目 2026-12-10 单人样本确认 `[1]` 是金币余额。`[2]`、`[3]`、`[5]` 的通用语义待验证。
3. 商店货架 `count × BBHB`：`slot, price, chess_id(u16), frozen`。
4. `u8 refresh_seq`（刷新序号，每次 D 刷新变化）。
5. `_deployed_state`。
6. 跳过 `('list', (('list', ('str', 2)), 'str'))` 和 1 字节。
7. 下回合敌人 `count ×`：`i32 effect, str enemy_id, u8 count, i32 未知, u8 未知`。
8. 跳过 `count × 3 字节`。
9. `u8 coin_cost`（仅被 bond_rules 中羁绊 184 用作 `min(cost//3, 9)*2*精英` 的计数，语义疑为"已花费金币计数"，**待验证**）。
10. 跳过 `count × (5 字节, str, count×4 字节)`。
11. `_special_effects` → effects。
12. `str skill_id`（玩家策略/指挥官技能）。
13. 跳过 13 字节。

生成的 shop 字典：`seat, round, shop_level, refresh_seq, shop, effects, pieces, positions, attachments, equipment, coin_cost, goods_type, special_refresh, skill_id, bonds, miracle_inactive`；返回元组 `(player, hp, round, enemies, effects)`。

## 4. 下行消息

### 300 全量状态 / 开局名单（`_full_state`）
`roster` + `scene_header` + `scene(header)` + `count × str enemy_types` + finish。
**roster 布局**：
1. `str mode_id, str stage_id, str boss_id, str hidden_boss_id, i32 stage_seed, u8 self_uid`。
2. `count × str` banned_bonds。
3. 玩家 `count (≤4) ×`：
   - `u16 长度 + 原始字节` account（账号标识，原样保存）；
   - `i8 uid`（1–4，不可重复）；
   - 阵容 `count ×`：`str chess_id, str char_id（顺序已由三局实测修正）`，跳过 4 个 str + 3 字节，`count × str` 羁绊，`bool is_banned`；
   - 跳过 1 个 str；`str` 昵称 → `players[uid]`；
   - 跳过 5 个 str、5 字节、str、1 字节、str；
   - 禁用单位 `count × (str bond_id, count × i16 chess_identifiers)`。
返回 `players, accounts, self_uid, stage_id, stage_seed, mode_id, boss_id, hidden_boss_id, banned_bonds, squads, banned_units` 与 scene 字段合并。解码失败时把 roster 与场景回合挂在异常上供会话使用。

### 302 场景（`_scene`，kind=`phase`）
读序：
1. 场景头（state, round）。
2. `_runtime` → runtime、player_status。
3. `count × _spawn_preview`。
4. 特殊选项 `count ×`：`{count × (str option, u8 slot, u8 _)}`, `count × BB`（choices 字典）, `str choice_id`, 跳 10 字节。
5. `count × _preparation`（同时收集 shops）。
6. `count × _boss_round`：`bool hidden, str boss_id, 跳 2 字节, count × (u8 group, u16 长度原始字节 players)`。
7. `_spawn_groups`。
8. 漏怪块 `count ×`：`count × _escaped_enemy`（多次时后者覆盖），再 `count × (u8 seat, _deployed_state, 跳 count×7 字节)`。外层 count=0 时 escaped=None。
9. Boss 块 `count ×`：`Bih`（_, i32 boss_hp, _），`count × (u8 player + _spawn_group)` 计入 boss_spawns，`count × (u8 seat, _deployed_state)`。
10. `count × Bh` → `last_hp_cost{uid: 本回合扣血}`。
11. Boss 记录 `count × (跳 1 字节, count × (跳 str, bool defeated, bool is15))`：is15 真→回合 15，否则 14；defeated 的进入 `defeated_boss_rounds`。
12. `_special_effects` → global_effects。

输出关键字段：`round, state, phase, runtime, player_status, special_options, last_hp_cost, boss_record_rounds, defeated_boss_rounds, boss_hp, spawn_preview, preparations, global_effects, shops, bond_deployments, boss_plan, spawn_groups, boss_spawns, escaped_details[(owner,instance,is_token)], escaped_enemies, escaped_players[owner...]`。

### 306 备战（kind=`preparation`）
body = 单个 `_preparation`。

### 354 购买结果（kind=`shop_purchase_result`）
仅当 `body[4:7] == 00 00 01` 时识别：`u32 request`，跳 3 字节，再一个 `_preparation`。

### 310 运行时
body = `_runtime`（hp/finished/boss 伤害）。

### 328 羁绊盘更新（`bond_board_update`）
`u8 seat, _positions, count × 7 字节羁绊行`。

### 332 特殊选择结果（`special_choice`）
`BBqB`：`u8 uid, u8 slot, i64 _, u8 _`。

### 366 羁绊效果 / Boss 比例
`u8 uid, i16 code`：
- code ∈ {13,15}：`count × str, ints params`；仅当无字符串、params 恰一个且 >0、uid∈1..4 时生效 → `bond_effect{uid, source=params[0], trait_execution=(code==15)}`，并要求 finish。
- code ∈ {7,8,9}：跳过 `(list str, list 4 字节)` → `boss_ratio{uid, ratio=0.2/0.5/0.8}`。
- 其他 code：忽略。

### 344 / 348 锁步步进（kind=`step`）
- `_down_step`：`ii`（i32 seq, i32 _）+ `_actions`。
- `_actions`：`count × (u8 op, ints params)`。
- 344 = `count × _down_step`；348 = 单个 `_down_step`。
- stats 只在 boss 回合（14/15）使用：op=20 且 params 长度为 3 的倍数 → 官方伤害榜 `(player, identifier, damage)` 三元组。

### 未处理的下行
320、362、364、379、110、6 等 → `decode_message` 返回 None，计入 `unknown["down N"]`（id>2 时）。

## 5. 上行消息

| id | kind | 布局 |
|---|---|---|
| 315 | shop_refresh（D 刷新） | 空 body（finish 要求无字节） |
| 317 | shop_purchase | ArkLogs 读取 6 字节体前 4 字节请求号。本项目单人样本确认全体为 `u32 request, u8 slot, u8 type`，其中 `0` 为普通购买，`1` 为免费三选一 |
| 323 | shop_equip | 整体跳过 |
| 376 | shop_skill | 整体跳过 |
| 331 / 333 | special_choice_request | `u8 slot`；shared = (id==331) |
| 303 | spawn_plan | `count × _spawn_preview` |
| 311 | self_finish（自己防守结束） | `u8 round, bool rejoin, ints escaped_ids, ints token_ids`, 跳 `count×9 字节`, `count × iBBB`(instance, hp, _, respawn) |
| 313 | help_finish（协防结束） | `u8 round, bool rejoin`, 跳 `count × _escaped_enemy`；击杀 `count × (u8 player, _escaped_enemy, 跳 5 字节)` → `(instance, is_token, player=得分者, owner)` |
| 339 | bond_add | `i32 source, u16 sequence`, `count × (bool temporary, u8 identifier, i16 delta, i16 total)` |
| 341 | step（上行） | `i32 seq, u8 uid` + `_actions`；op=3 且 4 参数 = `(damage, attacker, source, player)` boss 伤害 |
| 367 | help_kill | `i32 enemy_inst_id, bool is_token, u8 credited_uid, i32 _, u8 _` |

ArkLogs 未处理 307、319、321、325、327、335、337、357、361、363、369、371、378 等。本项目 2026-12-10 单人实测确认 `307` 对应准备就绪，`321` 对应升本，`325` 对应出售，`327` 对应站位更新，并用 `335`、`337` 对齐了敌人击倒与漏出。`319` 语义待验证。见 [单人实测](protocol_solo_capture_20261210.md)。

## 6. session / stats 如何使用

### 6.1 回合号
- 唯一来源：300/302 场景头的 `u8 round_number`（1–15；0 为开局/大厅）。`MatchStats.set_phase(round, phase)` 在 round>0 时更新 `current_round` 并为该回合建 `RoundStats`。
- 311/313/306 自带的 round 字节用于交叉校验：306 的 `round` 必须等于当前 phase 回合才记 prep 数据。
- 313：若 round 对应的当前回合已是 prep 而上一回合是 assist，则把协防结果归到 round-1。
- `last_hp_cost`：phase 为 prep/special_prep 时归入 round-1，否则归入当前回合。
- Boss 回合常量 `BOSS_ROUNDS = (14, 15)`。

### 6.2 对局开始 / 结束 / 胜负
- 对局指纹：`(stage_id, stage_seed, self_uid, sorted(identity))`，identity 为账号字节（若四人账号都存在且互不相同），否则用昵称。指纹变化 = 新对局（重置模型）；相同指纹 = 断线重连，合并已有回合。
- 场景回合为 0/1 的 300 → 递增 match_serial，记录卡池设置。
- 结束：phase `'end'`（state 8）与 `'settle'` 用于结束 boss 回合（`finish_boss_round`）。**ArkLogs 没有显式胜负/名次字段**。
- 淘汰：`set_player_status` 中 `hp <= 0` 且 `finished` 不为 False → `eliminated[player] = 首次回合`；hp>0 则撤销。UI 以 `eliminated.get(p, 99) >= round` 判断某回合是否存活。胜负/名次只能由淘汰顺序与最终 hp 推断（**待验证**）。

### 6.3 自身玩家识别（conn.player，座位 1–4）
按优先级/时机：
1. 300 roster 的 `self_uid`（最直接）。
2. 上行 341 step 的 `uid`（1–4）直接覆盖。
3. 尚未知时，在 prep 阶段：上行 317 的 `request` 与下行 354 的 `request` 配对，且 354 中只有一条 shop → 取其 `seat`。
4. 311 self_finish：用 `escaped_ids` 与当回合 302 `spawn_groups` 的 instance→player 映射求交集，唯一时即为自己（`player_for_escapes`）。
其他三名玩家来自 roster/runtime 的 uid 集合。

### 6.4 漏怪（leak）与协防
- 全员漏怪：302 的 `escaped_players` 非 None 时，`leaks = Counter(owner)`（每名玩家本回合漏怪数），`owners[(instance,is_token)] = owner`（冲突置 None）。
- 自己漏怪：311（非 rejoin）→ `local_leaks[player] = len(escaped)+len(tokens)` 及 `local_escaped`。phase 必须是 `(round,'self')`。
- 协防：367 help_kill 在 phase=assist 时记 `help_kills[(inst, is_token, credited_uid)]`；313 help_finish 记整轮击杀列表 `(instance, is_token, player, owner)`。
- 跳过协防：上一 phase 为 `(round-1,'self')` 且进入 prep，或 `(round,'self')` 直接进 settle 时，把 `last_hp_cost` 记为 `skipped_hp_costs`。

### 6.5 商店 / D 刷新 / 金币 / 升级
- ArkLogs 通过 `315` 及自身商店的 `refresh_seq` 跟踪刷新，按同一请求号配对 `317 → 354`，并从备战状态记录 `shop_level`。其统计中没有金币余额和刷新花费。
- 本项目单人实测可从备战状态读金币余额，确认手动刷新 `315 → 306`，用余额变化区分免费刷新和付费刷新。升本 `321 → 306` 以本数和金币变化确认，出售 `325 → 306` 以实例移除和金币变化确认。详见 [单人实测](protocol_solo_capture_20261210.md)。

### 6.6 Boss
- 302 phase=boss 且回合 ∈ {14,15}：记录 `boss_hp`；runtime 的 i32 为各玩家 boss 伤害累计。
- 366 code 7/8/9 → 打到 20%/50%/80% 比例阈值。
- 341 上行 op=3 → 本端伤害明细；344/348 op=20 → 官方榜单。
- 本项目实测（2026-12-13 核对 12-08、12-10 录包）：341 op=3 的 attacker 是本方备战数据 pieces 的**实例号**，经 `pieces[instance] → 棋子编码 → SLOTS → squad` 得到干员；attacker=-1、source=0 为非干员伤害。联机时本端上传里也有少量记在队友座位下的伤害，无法对应到队友干员。344/348 op=20 榜单只含**本方**前 3 名，标识为**棋子编码**，累计值与 341 逐次加总一致。逐次伤害只在 Boss 回合出现；Boss 回合结束后的下一个场景里仍可能有一批迟到的 341，应归入刚结束的 Boss 回合。实现见 `net/damage.py`，DPS = 伤害 ÷（该回合首条到末条伤害的时长）。
- settle 时写入 `boss_settlement` 并结束 boss 回合；`defeated_boss_rounds` 来自 302 的 boss 记录。

## 7. 实现建议
- 解码器必须严格按 finish 校验；任何字段错位会导致整条丢弃——ArkLogs 依赖此特性做对齐检测。
- 302 是信息最全的消息，单靠 302 + 311 + 300 即可得到回合、hp、漏怪、自身座位。
- 尚需抓包确认：`7B` 中其余未知字节、runtime 的 state 取值和对局名次来源。金币余额及升本、出售上行已在 [单人实测](protocol_solo_capture_20261210.md) 中确认。

## 7. 实测核对（2026-12-08 录制的两局，`20261208_183101.pcap`）

游戏机制（用户口述）：休整期 → 自己的常规战斗（打不过就漏怪） → 有人漏怪且有人没漏时进入协防，没漏的人帮忙击杀漏怪的人漏的怪；协防阶段没击杀的怪才算该玩家漏的怪并扣血。全员漏或全员没漏时没有协防阶段。每次漏怪扣血上限 10。

用两局数据逐回合核对，以下对应关系全部吻合：
- 302 场景 state=5（协防）里的漏怪列表 = 各玩家**自战阶段**漏的怪（协防前），`owner` 为漏怪的玩家。
- 上行 313 的第一个列表 = **协防后仍未被击杀**的怪（真正扣血的那部分）；第二个列表的 `u8` = 击杀者座位，`_escaped_enemy.owner` = 被帮的人。367 的 `credited_uid` 与 313 的击杀者一致。
- 扣血 = min(协防后剩余漏怪数, 10)，每只怪 1 血（这两局里没有见到一只扣多血的怪）。扣血在**下一回合进入休整期**时生效：下一回合 302 的 `last_hp_cost` 与 310 的 hp 同时变化。
- 没有协防阶段的回合（全员漏怪），扣血 = min(311 自己漏怪数 `len(escaped)+len(tokens)`, 10)。
- 302 `spawn_groups` 里不再出现的座位不参与战斗：第一局 3 号位从第 6 回合起没有刷怪，310 的 connection 字节为 3（疑为已离开/托管，待验证），血量冻结在 20，其余三人归零后对局在第 12 回合结算。
- 310 connection 取值：1 = 正常；2、3 含义待验证。
