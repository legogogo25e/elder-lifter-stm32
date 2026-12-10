# 补偿复核：充电后重跑 panel+Chi50 与正式固件同场 A/B（2026-12-10）

Refs #4。用户 2026-12-10 09:30 HKT 开机，按 2026-12-09 补偿报告
建议先查供电／电池再重跑 panel+Chi50 判补偿量。
Preliminary，不是验收 PASS：每 cell 仅 n=1、未跑 L4/final test、
带载未测、冻结 oracle 零改动、V 平滑连贯第一位。§10 中继优先：
relay 捕获全查，TF 每轮 rotate 备份、未拉取（全量拉取须先问用户）。

## 结论摘要

- **补偿量不成立（未证明有效）**：补偿的目标 cell Chi50 上行，
  同场 A/B spread 补偿 713 ms vs 正式 701 ms，无改善；
  panel 上／下行补偿 1653/1096 ms vs 正式 1001/401 ms，
  补偿不优且方差大（昨日同固件 panel spread 曾达 1253–2353 ms，
  n=1 不能作固件间优劣定论）。昨日补偿 Chi50 上行 643 ms
  优于 L4 的 792–1201 ms，今日未能复现。
- **供电疑点：V 变慢已消失，且与固件无关**。今日 V 巡航速度
  panel 上行补偿 830.0／正式 830.6 counts/s、下行 797.0／804.0，
  回到 L4 水平（约 815），昨日补偿 panel 仅约 760。
  同期电池一直在充电：09:03 47.16V／44%／0.00A → 09:42
  48.50V／57%／4.86A，充电电流约 09:09–09:10 由 0.00A 跳变
  至约 4.9A 后维持。V 快慢随充电状态走、两固件同步变化，
  支持供电／SOC 假说，但温度／摩擦未排除，仍不作定论。
- 落点（停稳有效误差）四轮全部入容差（V ±100／H ±30／T ±20），
  无 FAULT、无 TERMINAL WARN（冒烟重试段除外，见异常记录），
  运动窗 pause 0，BM 缺口 >200 ms 全 0，SCORE mismatch 全空。
- V 启动延迟干净相 278–379 ms，多相仍超 300 ms 门
  （编码器平台下限，本批未解决，如实记录）。
- Chi 下行 V 系统性停在 0（目标 89，误差 −89），两固件、
  昨日今朝均如此，入容差但须记录（见下）。

## 供电／BMS（STM32 UART2 读数，Geek 自身无电池读数）

Geek `device.health` battery 全 null（Geek 本身无电池），以下为
lifter 电池包 BMS 读数（固件每约 60 s 打印 `BMS Data`，经 TF
段 1751 头部与 relay 捕获核对）：

| 时刻（HKT） | 电压 | 电流 | 电量 | 来源 |
|---|---|---|---|---|
| 09:03–09:08 | 47.16V | 0.00A | 44% | TF 1751 |
| 09:09 | 47.26V | 0.00A | 44% | TF 1751 |
| 09:10 | 47.67V | 4.90A | 45% | TF 1751 |
| 09:13 | 47.85V | 4.82A | 46% | TF 1751 |
| 09:20 | 48.01V | 4.78A | 49% | TF 1751 |
| 09:30 | 48.23V | 4.86A | 53% | TF 1751 |
| 约 09:34（panel-comp） | 48.31V | 4.86A | 54% | relay 捕获 |
| 约 09:40（panel-formal） | 48.47V | 4.86A | 57% | relay 捕获 |
| 约 09:42（chi50-formal） | 48.50V | 4.86A | 57% | relay 捕获 |

充电电流约 09:09–09:10 由 0.00A 跳变至约 4.9A，此后全程
维持 4.78–4.90A、电压单调上升 47.16→48.50V、电量 44%→57%。
Chi50-comp 捕获（约 57 s）内恰无 BMS 轮询行，最后已知
48.31V／54%。用户 09:30:23 面板操作（`Panel serial set total
speed up=50, down=50, repeat=0, stand=10`、`clear waypoint`）
见 TF 1751 尾部。47.16V 约 3.63V/节、48.50V 约 3.73V/节
（按 13 节计），与电量 44%→57% 一致。

## 固件核对

- 板上原固件：SWD 读 flash，首 24KB 块首与 4 个 128B 判别窗
  （0x0800D017、0x08010000、0x08012000、0x08017848）与
  `comp3.bin` 逐字节一致、与 `formal.bin` 不一致，
  判定为补偿固件 `07e70193`。说明：窗指纹核对，非整像
  SHA256 重算（整像重算须逐字节抄回，抄录风险高于收益；
  flash_file 烧录时板端已验 SHA）。
- 正式固件 A/B：`stm32.flash_file`（SHA 验过，stage=done，
  96,360 字节），复读 0x0800D017 与 `formal.bin` 一致。
- 恢复补偿固件：`stm32.flash_file`（stage=done，97,200 字节），
  复读 0x0800D017 与 `comp3.bin` 一致。
- 两次烧录后首读均出现全零瞬态（除首尾数字节外全 0），
  复读即正常且与目标一致：判为烧录后首读毛刺，非烧录失败。
  flash_file 自带 verify 且 stage=done，未重复烧录。
- 固件 SHA：补偿 `07e701932a167178f892c2dbadfaa8fd6bc6b972afcdfae12b9d0c0dfb32ef53`；
  正式 `20bcb4ac521a0bef0e3b8cd51ef666fc098029243e9f22be110c35cdae4d7d14`。

## 中继健康与证据链

- 会话三开三合（comp-check／formal-ab／comp-restore），
  每次开跑前 `relay.diag`：session open、panic valid=false、
  dropped／queue_overflow／ser_dropped／tap_timeout_dropped 全 0、
  零重启／brownout 新增（reset_reason 仍为 09:02 开机那次 brownout／9）。
- `snoop_dropped` 累计至 354,801：已查码定位（`geek_external.c`
  snoop_push），仅为无人调用 `serial.read` 时 snoop 副本环
  掉旧字节，不影响 TF／relay 分支；四轮捕获 BM 缺口 >200 ms
  全 0、tick 单调，捕获完整性以此为准。
- TF rotate 备份：1751（09:02–09:33，9,231 字节，含 BMS 时间线
  与用户面板操作）、1752（09:33–09:38，447,126 字节，含
  panel-comp＋chi50-comp）、1753（09:38 起当前段，5,772 行，
  含正式 A/B、恢复与冒烟）。内容未拉取（§10）。
- 捕获目录 `~/workspace/goals/elder-lifter-stm32-controller/hidden_files/comp-recheck-2026-12-10/`
  （captures/*.log、*-recon.jsonl、*-score.json、driver.py、recon.py）。
  主机 `tools/panel_score.py` 为准，板端 SCORE 参考。
- 板起始位置与 2026-12-09 末态一致：探板 (1920,6015,156)，
  昨日报 1921，差 1 count。

## 逐轮数据（主机 panel_score，err 为停稳有效误差 V/H/T）

| 轮 | 固件 | 上 CV/jerk/pause/delay/spread/err | 下 CV/jerk/pause/delay/spread/err | 整轨CV |
|---|---|---|---|---|
| panel-comp | 补偿 | 0.023/201/0/379/1653/-35,3,3 | 0.053/280/0/292/1096/-14,11,5 | 0.042 |
| chi50-comp | 补偿 | 1.764†/1133†/0/0†/713/11,-23,1 | 3.451†/129†/0/0†/743/-89,-10,-7 | null† |
| panel-formal | 正式 | 0.014/62/0/278/1001/-7,2,4* | 0.064/491/0/291/401/20,-5,0 | 0.054 |
| chi50-formal | 正式 | 0.017/140/0/301/701/36,-23,-2 | 0.095/597/0/294/647/-89,2,-1 | 0.098 |

† 毛刺污染：chi50-comp 上／下 CV 1.764／3.451、整轨 CV null、
jerk 1133／129，系 V=1671 进入巡航样本，记 INCONCLUSIVE；
delay=0 同为段首毛刺触发，不作延迟通过证据。
panel-formal 上行主机 fin_err_eff −12287 系 FinishMotion 读数
恰为 V=1671（13958−12287），停稳误差以 settles 的 −7/2/4 为准。
* panel-formal 上行板端 SCORE fin_err −6147 亦为毛刺，
停稳误差以 −7/2/4 为准。中间锚点最接近误差见各 *-score.json
closest_err，未逐项抄录（relay 捕获全查口径）。

分段补充（主机）：

- panel-comp：home 段 fin_err 42,-8,2，spread_all 1703
  （V 停稳滞后，home 段非计分运动段）；上行巡航中位速度
  830.0、下行 797.0；V 输出 max 上行 43.3、下行 34.0。
- chi50-comp：home 段 fin_err 21,-6,7，spread_all 4756
  （含一次 PLAN REFUSED 后重试等待，见异常记录）；上行巡航
  820.0、下行 560.0；PHASE 上行 leadH −1002／leadT +307。
- panel-formal：home 段 fin_err 6,10,0，spread_all 2703；
  上行巡航 830.6、下行 804.0；PHASE 上行 leadH 2125／
  leadT −292。V 输出 max 上行 33.8、下行 34.0。
- chi50-formal：home 段 fin_err 29,-22,6，spread_all 4757；
  上行巡航 820.0、下行 566.7；PHASE 上行 leadH −1210／
  leadT −744，下行 leadH 3443／leadT 1142。V 输出 max
  上行 34.0、下行 34.0。

板端 SCORE 与主机一致（mismatch 全空）：panel-comp 上行
spread 1651／下行 1095；chi50-comp 上行 714／下行 742；
panel-formal 上行 1001／下行 401；chi50-formal 上行 700／
下行 646。板端 v_pauses 四轮全 0。

## 对比：昨日、L4、同场正式

| 口径 | panel 上 spread | panel 下 spread | Chi50 上 spread | Chi50 下 spread | V 巡航（panel 上） |
|---|---|---|---|---|---|
| L4（2026-12-09 上午，正式） | 295/200/100 | 351/752/395 | 1101/1201/792 | 0/95/94 | 约 815 |
| 昨日补偿（v3，204e4c8） | 1748–2353 | 1453–1848 | 643 | 695 | 约 760 |
| 今日补偿（n=1） | 1653 | 1096 | 713 | 743 | 830.0 |
| 今日正式同场（n=1） | 1001 | 401 | 701 | 647 | 830.6 |

- V 巡航：昨日两固件同慢（约 760），今日两固件同快（约 830），
  与固件无关；唯一同步变化的量是电池由未知状态变为全程充电。
- spread：今日四轮仍超 500 ms 门，仅 panel-formal 下行 401
  通过。Chi50 上行补偿与正式同场只差 12 ms（713 vs 701），
  补偿的目标收益未复现；panel 补偿与正式差 652／695 ms，
  但 n=1 且昨日同固件 panel 上行 spread 本身波动 1253–2353 ms，
  不能定论为补偿回退，只能定论为未证明改善。
- V 启动延迟：干净相 panel-comp 上 379／下 292；
  panel-formal 上 278／下 291；chi50-formal 上 301／下 294。
  仅 panel-formal 上行进 300 ms 门，其余仍超，属编码器平台
  下限，未解决。
- V 输出：6/8 腿 max |Vout| 恰为 34.0（疑似 50% 档输出上限），
  panel-comp 上行一次 43.3（a4 助推段）。今日 V 不再落后参考，
  无昨日“duty 饱和仍追不上”签名。
- Chi 下行 V 停在 0（目标 89，误差 −89）：今日两固件、
  昨日补偿三轮（chi50-3／chi30／chi100 下行 −89／−89／−86）
  全部如此，系统性、与固件无关，入容差，机制未查
  （疑 cut／滑行模型在小目标段提前断电，待查）。

## V 平滑门逐项（冻结 oracle §3，运动窗口径）

- 启动延迟 ≤300 ms：仅 panel-formal 上行 278 通过；
  panel-comp 上 379、下 292（下行通过），chi50-formal
  上 301（边界超 1 ms）、下 294（通过）；chi50-comp
  delay=0 为毛刺触发，不计。门整体未过。
- 停顿 0 次（运动窗，panel_score＋板端 SCORE 一致）：
  四轮上／下行全 0。另：analyze_bm 整轨计数 panel-comp
  8 次／panel-formal 5 次／chi50-formal 2 次／chi50-comp
  14 次，已逐一定位，全部为 V=1671 毛刺串落在
  stand dwell 或停稳尾段所致（例 panel-comp 上行
  1881741 处与 stale 跳变 12252 同 tick；下行 7 次全在
  V 停于 13922 的 stand dwell 内，SetTarget 下行段之前），
  非巡航中停滞；原始 err 字段带毛刺值，清洗后速度不触发。
  如实并列两种口径，不以任一单口径宣称通过。
- 整轨 CV ≤0.15：panel-comp 0.042、panel-formal 0.054、
  chi50-formal 0.098 通过；chi50-comp 整轨 null
  （毛刺污染，INCONCLUSIVE）。分段 CV：panel 两轮
  0.014–0.064，chi50-formal 0.017／0.095；
  chi50-comp 1.764／3.451 污染，不作数。
- jerk RMS ≤950：panel-comp 整轨 244.6、panel-formal 374.8、
  chi50-formal 524.5 通过；chi50-comp 11597 污染。
  分段 jerk 最高 597（chi50-formal 下行），余 62–491。
- 落点：停稳有效误差四轮全部入容差（见上表）。
- 同步 spread >500 ms 判 FAIL：除 panel-formal 下行 401 外，
  其余七腿全超。整体仍 FAIL，与昨日结论一致。

## 异常记录

- PLAN REFUSED 两次（chi50-comp、chi50-formal 各一次，
  均为首轮 home plan 被拒）：与 2026-12-09 同因，
  `PLAN REFUSED: stale gated start`，V=1671 成串恰在 plan
  时刻令 gate age>2；driver 变时延重试后成功，不计入结果。
  panel 两轮一次通过。
- V=1671 毛刺串：四轮 glitches_removed 33／59／56／27
  （panel-comp／chi50-comp／panel-formal／chi50-formal），
  今日毛刺比昨日更密；FinishMotion 读数两次被污染
  （panel-formal 上行 fin_err −12287、chi50-comp 上行板端
  fin_err −2339），停稳误差一律以 settles／closest_err 为准，
  报告内 fin_err 凡带毛刺均已标注。
- 恢复冒烟首段 V 堵转瞬态（已解决，非持续故障）：
  恢复补偿固件＋重启后首个 `seg:863,23,336,50`，V 输出
  22→14→0、位置全程 0，`TERMINAL WARN V retry-exhausted
  rem=863 tick=28289 stall`，H/T 正常到位（8／328）。
  同一指令立即重发：V 0→849（目标 863，误差 −14），
  无 WARN、outcome finish。判为重启后首规划瞬态，
  重试即恢复；机制未定位（疑重启后首规划／编码器初态），
  列为待观察项，下次烧录后冒烟须复核。
- 烧录后首读全零瞬态两次（见固件核对节），复读正常。

## 板末态与建议

- 板末态：补偿固件 `07e70193` 已恢复并冒烟通过
  （重试段 V 849/863、H 8/23、T 328/336，输出 0、无 FAULT），
  静止于约 (849,8,328)，relay session open，TF 当前段 1753
  未 rotate 拉取。停步汇报，等用户决定。
- 建议（待用户拍板，不自行执行）：
  1. 补偿量当前证据不足以称为改善：Chi50 上行目标 cell
     同场无收益，panel 未优。是否保留补偿固件或回退正式
     固件，请用户定；仅从今日 n=1 数据看，正式固件
     panel 占优、Chi50 持平。
  2. 供电假说值得一次对照验证：待电池充满（或断开充电器）
     后再跑一轮 panel+Chi50，看 V 巡航与 spread 是否随
     SOC／充电状态变化；昨日慢、今日快若能复现为状态相关，
     则 spread 问题的根因不在补偿量。
  3. Chi 下行 V 系统性停 0（误差 −89）与 V 启动延迟
     （编码器平台下限）仍是 spread 的主要构成，
     补偿的零 leg lead 未触及这两项；下一步若修 spread，
     应先对这两项定向测量，而非继续调 lead。
  4. V=1671 毛刺今日更密，已两次污染 FinishMotion 读数；
     停稳误差须坚持以 settles 为准，fin_err 不可直引。
