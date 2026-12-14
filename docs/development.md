# 开发说明

面向想从源码运行、调试或改代码的开发者。普通用户请直接到 [Releases](https://github.com/RuanXiaoH/arknights-stronghold-protocol-review/releases) 下载 exe，见 [README](../README.md)。

## 从源码运行

需要 Windows 和 Python 3.11 或更新版本。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m stronghold_stats      # 打开复盘窗口（含后台自动记录）
```

数据保存在仓库根目录的 `data/`（已加入 `.gitignore`）。

## 打包

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_exe.ps1              # 完整版 -> dist\卫戍协议复盘
powershell -ExecutionPolicy Bypass -File packaging\build_exe.ps1 -Edition lite # 精简版 -> dist\卫戍协议复盘-精简版
```

打包时会保留 dist 里已有的 `data/`。精简版不带 OpenCV、MAA、rapidocr、onnxruntime 和 numpy，应用通过 `stronghold_stats.edition` 判断并隐藏截图识别。

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

缺少本地抓包或截图样本时，相关测试会自动跳过。

## 交接文档

- [2026-12-13 交接与待办](handoff_20261213.md)
- [2026-12-12 交接](handoff_20261212.md)
- [商品与干员映射](catalog.md)
- [协议实测记录（联机）](protocol_arklogs_notes.md) · [单人抓包实测](protocol_solo_capture_20261210.md)
- [界面设计规范](ui-design-spec-v2.1.md)

## 三条数据来源的实现细节

### 1. 屏幕截图与识别

- **已接入桌面复盘。** `live_watch.py` 用 MaaFramework 后台抓图，识别回合和阶段、开局盟约与 Ban 位、起始金币、商店等级、漏怪、画面可见的盟约层数和结算。每回合保存一张开战前的 WebP 阵型快照，赛后将逐回合记录写入 SQLite。可以单独采样，再离线复跑识别。 [实机监看](../tools/live_watch.py) · [离线复跑](../tools/replay_session.py)
- **本地验收。** 当前数据库有 3 局实机对局带逐回合记录，各 15 回合，对应的 45 张阵型快照均存在。数值识别依赖画面布局、遮挡和采样时机，较适合显示快照与补充抓包缺失的回合字段。

### 2. 森空岛赛后同步

- **已接入桌面复盘。** 支持设置页手动同步、命令行同步或导入存档，以及实机监看结束后的自动同步。同步内容包括赛季生涯、历史战绩、策略、模式与难度、胜负、最终阵容和盟约、Boss、击杀总数和总消费。资源缓存用于解析干员、装备、盟约等名称并为界面提供素材。 [同步入口](../tools/skland_sync.py) · [字段映射和合并](../src/stronghold_stats/skland/mapper.py)
- **本地验收。** 当前 SQLite 有 103 局真实战绩已同步，其中 100 局只有赛后概要，另外 3 局已合并本机截图和逐回合记录。匹配到本机对局时，合并过程保留其回合数据和快照。桌面目前的「相对兜怪」是结合森空岛总击杀和本地观测得到的估算，包含 Boss 回合击杀。 [复盘页计算口径](../src/stronghold_stats/ui/web/js/view-match.js)

### 3. 网络抓包与协议解码

- **已接入桌面录制、历史导入和逐回合防守表。** 用两份抓包复验了 2 局联机和 1 局单人。离线报告逐回合输出自战漏怪、帮队友兜怪、队友救回、最终漏怪和扣血。 [录制与报告入口](../tools/net_record.py) · [联机实测](protocol_arklogs_notes.md)
- **逐回合走势。** 对局配置置顶。抓包对局用同一张图展示盟约成长、自己漏怪与帮队友兜怪，单人局省略兜怪。左轴为数量，右轴为开战永久层数，末尾单列森空岛结算值，缺失显示「—」。下拉框默认选择结算最高的盟约，缺少结算时按开战峰值选择。点击折线或柱子定位到对应明细。旧截图战绩保留原有三张图。
- **资金收支。** 抓包对局的两张环形图共用回合选择器，默认汇总整局。支出按干员、装备、刷新、升本统计，购买按实际价格记账。收入分为基础发放、远见、装备、出售收入、悬赏收入和其他。出售按已确认的卖出净入账统计。悬赏按选项规则、额外出怪实例和本人击杀推算，从次回合开场余额中拆分。无法归因的收入保留在其他。基础发放暂按 R1 至 R8 从 4 G 递增至 11 G，之后按 11 G 估算。远见按准备期流水及上一回合跨层推算，仅从开场超额资金中拆分跨回合奖励。R14 战斗中叠的远见层数不给钱，战斗结束后叠的层数照常给钱（玩家与社区实测）；战斗中的叠层按 Boss 回合上报的盟约层数（341 动作 12）区分。缺少或未确认的流水会标记待核对。
- **商店与资金流水。** 对局详情按回合列出开场余额、商店等级、购买、出售净入账、付费与免费刷新、免费选牌、升本和开战余额。点击回合展开操作顺序与余额变化。无法归因的变化保留前后余额，标为待核。单人样本 14 回合已逐轮对账，开场余额合计 130，出售净入账 35，消费 165。开场余额不等于当轮新增收入。
- **货架和免费选择。** 开局、手动刷新及额外换架分别记录，三选一恢复原货架不重复计数。干员按本人当局名单定名，装备按版本表定名。悬停查看编号，未匹配的保留编号。详见[编号映射与验证](catalog.md)。免费三选一单列候选与选择，不据此推断精锐次数。
- **同步收支。** 购买按确认前的槽位标价计支出，回包余额差加标价得到同笔收入。远见 16 号盟约在两局合作战结算分别为 52 和 610 层。备战期间按每跨 10 层获得 2 G 与余额变化匹配，收入属于推算。道具收入由实例消失和余额净增匹配。战斗跨层只列理论奖励，不追加到已观测的下轮资金。合作第二局 R14 开战 604 层，R15 开场 610 层、15 G，无法单独验证 2 G 是否到账。
- **盟约层数。** 总表展示开战永久层数，展开回合查看开战激活状态、参与人数和战斗期间上报的永久增量。已接入 V3_1_1 的 26 个盟约名称。旧战绩重新导入原始抓包即可补充字段。阵容、站位、穿戴、精锐过程、事件和悬赏尚未接入展示。[单人逐回合验收与字段记录](protocol_solo_capture_20261210.md)

### 三条来源的分工

抓包可以独立建局，也可以补入同模式、起止时间均相差不超过两分钟且唯一匹配的已有战绩。旧录制还会参考同名 .pcap.json 的录制时间校正时区。已同步的森空岛概要、截图和旧回合记录保留，防守表单独存入 SQLite 的 matches.network_report。Boss 回合不计常规漏怪，缺测显示「—」。抓包数据暂未计入统计页的逐轮指标。同一字段缺少可信证据时保留未知，供复盘时区分零值和缺测。

## V1 核心统计指标

* **对局档案**：策略、模式/难度、开局盟约池、开局 Ban 位、最终盟约层数与阵容
* **防守与联防**：分回合 & 总计 **自己漏怪数**、**联防兜怪数**
* **经济来源**：分回合 & 总计 **回合基础发放资金**、**局内额外收入（卖卡/理财/倒转/赏金）**
* **经济去向**：**升本节点 & 升本花费**、**D 牌次数（免费/付费）& D 牌花费**、**买干员 / 买装备花费**、**休整期未花完浪费资金**
* **战力成长线**：核心盟约分回合叠层曲线
* **复盘抓手**：每回合开战前轻量 WebP 阵型快照（在独立窗口点选任意回合直接回看当时站位）

---

## 命令行工具

### 1. 下载官方游戏素材并预览复盘窗口

首次使用建议先运行素材拉取脚本，从 `data/skland_resource_cache.json` 下载干员、盟约、策略、装备与赛季主视觉到本地缓存（仓库已附带一份，存放在 `src/stronghold_stats/ui/web/assets/game/`，赛季更新后可重新运行以补齐；若缺失，界面会降级显示远程 URL 或文字方块）：

```powershell
.\.venv\Scripts\python.exe tools\fetch_assets.py
```

如需补充缓存外的 Boss 头像或赛季装饰纹理，可手动放置到 `src/stronghold_stats/ui/web/assets/game/extra/`（若取材自 [PRTS Wiki](https://prts.wiki)，请遵守其 CC BY-NC-SA 许可协议）。

启动独立赛后复盘窗口（包含生涯总览与单局复盘）：

```powershell
.\.venv\Scripts\python.exe tools\preview_ui.py
```

首次启动且数据库为空时，会自动写入 2 局演示数据（1 局 14 回合联机谢拉格通关 + 1 局 10 回合单人存钱策略翻车）并生成示意阵型快照，方便直观验收界面与图表交互。

### 2. 验证 PC 端抓图连通性（需先启动游戏）

先将《明日方舟》PC 端设为 **无边框窗口** 或 **窗口化**（避免独占全屏黑屏），进入游戏后执行：

```powershell
.\.venv\Scripts\python.exe tools\capture_probe.py --test
```

工具会自动扫描桌面窗口、匹配 `明日方舟` 窗口句柄，依次测试 `FramePool (WGC)` / `PrintWindow` / `DXGI_DesktopDup_Window` 等抓图方式，检测是否黑屏，并将验证截图输出到 `samples\probe_test\`。

### 3. 采集截图样本并运行实机监看

```powershell
.\.venv\Scripts\python.exe tools\capture_probe.py --record
```

会弹出一个轻量独立的采样控制面板（无全局键盘钩子，安全兼容 ACE），在对应界面点击标签按钮（开局盟约/Ban 位、休整期商店、D 牌前后、升本前后、买干员/装备、常规作战、漏怪瞬间、联防兜怪等），或开启 `1 fps` 自动连拍，样本和 `manifest.json` 会自动保存到 `samples\session_<时间>\`。

直接监看一局并保存逐回合数据，可以运行：

```powershell
.\.venv\Scripts\python.exe tools\live_watch.py
```

### 4. 同步森空岛战绩

在复盘窗口的设置页配置森空岛凭据后可手动同步。已有本机凭据时，也可以用命令行同步并保存到 SQLite。

```powershell
.\.venv\Scripts\python.exe tools\skland_sync.py --save-db
```

### 5. 录制网络抓包样本（可选，需先在设置中开启「网络抓包」）

1. 安装 [Npcap](https://npcap.com/#download)，安装时**不要**勾选「Restrict Npcap driver's access to Administrators only」。
2. 在复盘窗口「设置 → 网络抓包（实验性）」阅读风险提示并开启。
3. 匹配前点击「开始录制」，保持复盘窗口打开。结算后点击「停止并导入」，会自动打开最近一局。退出窗口或关闭开关也会停止并导入。录制中可点「刷新状态」检查收包数。
4. 已有文件放在 `data/captures`，在设置页选择文件并点击「导入」即可，无需开启抓包或安装 Npcap。可重复导入同一文件。删除战绩不会删除原始录制。

也可使用命令行录制，打完后按 `Ctrl+C`，再从设置页导入。

```powershell
.\.venv\Scripts\python.exe tools\net_record.py record
```

录制文件保存在 `data\captures\<时间>.pcap`，旁边的 `.pcap.json` 记录了游戏连接。统计或导出消息帧（也支持 Wireshark 保存的 `.pcapng`）：

```powershell
.\.venv\Scripts\python.exe tools\net_record.py inspect data\captures\20261208_201500.pcap --dump data\captures\frames.jsonl
```

使用已有抓包生成离线逐回合报告：

```powershell
.\.venv\Scripts\python.exe tools\net_record.py inspect data\captures\20261208_183101.pcap --summary
```

报告逐局列出本方自战漏怪、帮队友兜怪、队友救回、协防后最终漏怪和扣血。`—` 表示缺少数据或该回合不适用，`0` 表示已知零值。

协议实测与逐轮验收数据见 [单人抓包实测记录](protocol_solo_capture_20261210.md)。

录制文件含同局玩家昵称与账号标识，请勿随意分享。

### 6. 运行自动化测试

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
