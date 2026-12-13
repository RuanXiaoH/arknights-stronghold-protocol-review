# 商店编号与当局名单（act3autochess V3_1_1）

## 如何定名

- 300 下行中本人座位的 squad 每行前两个字符串依次是 chess_id、char_id。用 charChessDataDict 的 identifier 找到棋子键，通过 chessNormalIdLookupDict 取得普通形态，查本人本局名单，再按 isGolden 添加精锐前缀。编号 0 有效。预备干员、替补和助战会改变实际人选，禁止直接套用默认干员。288–311 为自选槽位，普通和精锐编号相差 12。
- trapChessDataDict 给出装备编号和精锐标志，普通形态键对应森空岛 itemId。bondInfoDict 直接给出 26 个盟约的 identifier 和名称。货架、免费选牌和购买读取槽位编号，出售与消耗按操作前实例查询。报告只保存用到的商品名称与盟约表，不写入账号、昵称或完整名单。
- 当前按 act3autochess 关卡前缀使用 V3_1_1 表，未从协议独立确认小版本。换版本时需复核编号。未知商品保留编号，旧报告可重新导入。相同名字的不同编号仍分别统计，悬停可查编号。

## 验收

两份录制共 41 回合。含三选一的商品展示数依次为 312、800、345，全部匹配名称。覆盖率只说明查到了名字。单人 R1 摆渡人 168、坚守盾牌 319，R2 出售摆渡人并购买慕斯 116，R6 先选仇白 228 再选霍尔海雅 152，和玩家实测一致。

合作第二局 R11 一次、R12 两次购买 42 号黍，货架标价均为 2，余额分别保持 9、19、19。版本表 chess_char_5_05_a 的获得效果含远见 +4。三次均符合跨 10 层返 2 的规则，按合计支出 6、推算收入 6 记录。标价取实际货架，资源基础价不参与对账。此证据不能确定 R14 战斗与休整的跨层时刻。

两局合作的 18 笔道具净入账共 52 G，由使用实例消失和余额变化匹配。驮兽储蓄罐 31、精锐盟约之币 16、盟约之币 3、定期存折 2。若同时触发其他收入，净额仍可能含其他来源。

## 离线重建

将 [ArknightsGameData 国服 excel](https://github.com/Kengxxiao/ArknightsGameData/tree/master/zh_CN/gamedata/excel) 的 activity_table.json 和 character_table.json 放在 data 目录，配合同版本 skland_resource_cache.json 执行 .venv/Scripts/python tools/build_catalog.py。两份公开表的 Git blob 分别为 725a23e8879e2b201f88b0a629f0d1a43bd806e1 和 24cab36856b664c65bff64551254dfb65193a8ce。运行应用只需要生成的 catalog_data.py，无需联网。执行 .venv/Scripts/python -m pytest -q tests/test_ledger.py 复验，缺少本地录制时会跳过样本测试。
