# 三轴固定到达偏移对齐复跑（2026-12-11）：debugpwr 固件 vs 正式固件同场 A/B

- **Refs**：#4
- **Spec**：`docs/superpowers/specs/2026-12-10-axis-offset-alignment-spec.md`（§5 预注册判据）
- **Plan**：`docs/superpowers/plans/2026-12-10-axis-offset-alignment-plan.md`（阶段 3–6；阶段 1–2 只核对不重做）
- **日期**：2026-12-11 10:18–10:34（HKT）
- **结论：KILL**——panel 上行护栏触发（debugpwr 1402 ms vs 同场正式 801 ms，差 +601 ms > 300 ms 预注册护栏）；主端点亦未达标（Chi50 上行 debugpwr 800 ms，>500 ms 门，虽优于正式 910 ms）。按 spec §5，**板上留正式固件**，停步汇报，不自行重试调参。
- **板末态**：正式固件 `20bcb4ac521a0bef0e3b8cd51ef666fc098029243e9f22be110c35cdae4d7d14`，最终冒烟通过，静止于 (843, 8, 333)，输出全 0，无 FAULT/WARN。

## 1. 阶段 1–2 核对（已完成项，不重做）

- RED 测试与固件实施确为 2026-12-10 已完成（commit `e9a4f41`）：`tools/test_axis_offset_policy.py` 5 个测试，本次复跑全部通过；`Core/Src/Actuator_Control.c` 约 1002–1023 行仍含 trim 代码（`AXIS trim -416/-68/+484`，几何门控）；`ph_start_stop_comp_ms` 与 `CC_T_BREAK*` 在源码中计数均为 0（v3 已移除）。
- 全量 host 测试：`python3 -m unittest discover -s tools -p "test_*.py"` → **147/147 通过**（套件自 e9a4f41 的 57 个测试增长至 147 个，全部通过）。
- 计分口径核对：用同一命令重算 2026-12-10 旧 `panel-new-recon.jsonl`，复现 spread 1100/605 ms、mismatch 空，与旧报告一致，确认本次计分命令无误。

## 2. 基线变化（与 spec 所述不同，必须明示）

spec 写板上为 v3 固件 `07e70193…`，**现板上已不是 v3**：

| 项目 | spec 所述 | 本次实测 |
|---|---|---|
| 板上固件（跑前） | v3 `07e70193…` | **debugpwr** `9e339bad8cdbcbc0c5456687b11723e5bda27c4d79b9dee2ed6725bdc1a3249f`（99,240 B），2026-12-11 09:47 `pwr:` 验证后断电、09:54 手动开机后上板；由含 trim 的 HEAD（`acc28b0`）构建，含 trim＋M1+M3 门控＋`pwr:` 恢复 |
| 板上确认方式 | — | SWD 读窗指纹：`swd.connect`（profile_ok，flash 128 KB）→ `stm32.read_flash 0x0800D017` 128 B，SHA256 前 32 位 `b18edd8c…`，与 `Debug/Elder_Lifter_STM32-debugpwr-2026-12-11.bin` 同窗**一致**，与 formal／axis-offset 均不一致 |
| A/B 对照正式固件 | `20bcb4ac…` | 同左；`formal.bin` 烧录前核 SHA256 一致（`20bcb4ac521a…`，96,360 B） |
| V 启动延迟门 | 300 ms（spec 成文时） | **500 ms**（commit `c38a722`，AGENTS.md §3 与 `panel_score.py` 已同步，量测口径不变）；本报告一律用 500 ms 门评分 |
| L4 新基线（对照用） | — | commit `cbe3b7a`：500 ms 门下整体 FAIL，spread 唯一瓶颈，中位 1102 ms，Chi50 上行 901/915/609 ms |

因此本次 A/B 的真实对照是 **debugpwr（含 trim）vs 正式**，不是 spec 原定的 axis-offset `c65b1046` vs 正式。两者 trim 相同，但 debugpwr 多了 M1+M3 门控（见 §6.4）与 `pwr:` 命令；结论只对本次上板的两固件负责，不可直接套回 `c65b1046`。

## 3. 跑前异常核对（已查清，均非安全阻断）

### 3.1 段 2059/2060 无 BM 行

TF 段 2059（20261211-101207-00002059.LOG，10:12:07–10:17:49）与 2060 开头只有 POLL／RXRAW／BMS 行，**全段无 BM 行**（`log.search "BM"` 只命中 BMS 行）。原因：09:54 开机复位后 debug 标志清零，BM 打印依赖 `debug:1`，无人重发即无 BM；POLL 行（编码器轮询诊断）与 BMS 60 s 轮询不受影响。处理：探针时两次独立 `serial.write` 重发 `debug:1` 与 `actuator_debug:1`，捕获见 `set debug= 1`／`set actuator_debug 1`，BM 随即恢复流动（16 行／约 2.5 s）。另：Geek console 显示启动后有两次 `serial.write` 调用（uptime 约 233 s 与 1135 s），与本次探针的两次发送在 `serial.stats` 的 `tx_bytes_total`（首查 16 B）上对不上——前人两次调用的内容无法从现有记录确认；本次以自己重发的两次为准，BM 已恢复，不再追查。

### 3.2 段 2054 尾部 BM 与关机记录不一致

段 2054 尾部（09:47:16–18，`pwr:` 前）BM：`V=0/H=4618/T=120、目标全 0、输出全 0`；关机记录写的是 (89, 4618, 120)。核对结果：**BM 自洽，关机记录的 89 是 home 目标值、不是实际位置**。09:41:50 的 BM 同样是 V=0、目标 89（误差 89，在 V ±100 容差内，输出 0 静止）；本次探针 live BM 亦为 (0, 4618, 120)、目标 (0,0,0)、输出全 0，与 2054 尾部完全一致。目标全 0 是静止态下目标寄存器已清零（`wpclear`/stop 后状态），非故障。机器静止、无 FAULT/WARN，满足开跑前置条件。

### 3.3 中继会话三次 open 失败（已定位并解决）

`relay.session` 无 token 连开三次均 `connect failed`（板端日志：`session open requested` 约 2.7 s 后 `connect failed`，`session closed`）。根因：**open 调用未带 token**。查板端源码 `geek_relay.c`（`ws_connect`）与 worker（`relay-worker/src/index.js`）：worker 以 bridge 设定的 token 哈希为准绳，board 的 token 不匹配即拒绝（非 101 → 板端报 `connect failed`）；token 由每次 `relay.session` open 调用传入（`geek_relay_session_open` 的 `token` 参数），不存 NVS。处理：用 `~/workspace/esp32-muse-geek-work/tmp/relay-token.txt` 的 token 重新 open，立即成功（`relay.diag` session open）。VM 侧 bridge（systemd `geek-relay-bridge.service`，3333/3335）全程 `waiting`、namespace 一致，worker 本身正常。本次全部四轮均在带 token 的同一会话（后为 formal 轮新建 session）下跑完；每次 open 失败均未触及板子，只耗时间。

## 4. 逐轮数据（主机 `panel_score.py` 为准，板端 SCORE 参考；mismatch 全空）

供电／BMS（TF 段内 BMS 行；本时段**未充电**，与 2026-12-10 A/B 全程充电 4.78 A 不同）：51.18 V（10:12）→ 51.14 V（10:24:43）→ 51.13 V（10:26:44）→ 51.12 V（10:27:44）→ 51.09 V（10:31:14、10:33:14），电流恒 0.00 A，SOC 恒 83%。电压全程仅跌 0.09 V，debugpwr 轮与 formal 轮之间漂移 ≤0.05 V，可比性不受供电漂移污染。另：panel-debugpwr 段 2062 内缺一次 BMS 轮询（约 10:25:43 的周期未出现，前后周期正常），原因未定位，记为观察项（见 §6.5）。

中继健康：每轮前／后 `relay.diag`：session open、panic valid=false、dropped／queue_overflow／ser_dropped／tap_timeout_dropped 全 0、零重启／新增 brownout（reset_reason 仍为 09:54 开机那次 brownout／9）；`snoop_dropped` 累计约 220–283 万，系已知良性（无人调用 `serial.read` 时 snoop 环掉旧字节，不影响 TF／relay 分支，2026-12-10 报告同口径）。四轮捕获内 BM 缺口 >200 ms 全 0，tick 单调。

TF 段（每轮 rotate 备份，内容不拉取）：panel-debugpwr 2062、chi50-debugpwr 2063、冒烟＋正式 A/B 2064、panel-formal 2065、chi50-formal 2066、最终冒烟 2067。

### 4.1 冒烟

| 冒烟 | 固件 | 结果 |
|---|---|---|
| 正式 A/B 前首烧 | 正式 | `seg:863,23,336,50`，1 attempt 即 FinishMotion，但 **V 全程未动**（终 (0,8,331)，V 目标 863），`TERMINAL WARN V retry-exhausted rem=863 tick=32995 stall`，H/T 到位、输出 0、无 FAULT。判**已知异常「重启后首规划 V 堵转瞬态」重现**（spec §6 列明须复核项；2026-12-10 恢复新固件后亦出现过）。立即重发：1 attempt，终 (891,8,330)，误差 +28/−15/−5，输出 0，无 FAULT/WARN，**冒烟通过** |
| Kill 后最终（板留正式） | 正式 | `seg:863,23,336,50`，1 attempt，终 (843,8,333)，误差 −20/−15/−3，输出 0，无 FAULT/WARN，**通过** |

### 4.2 debugpwr panel（TF 2062，relay 全查）

1 attempt，home／stand／finish 全 true，无 FAULT/WARN。PHASE 行确认门关闭：上行 leadV=0／leadH=2126／leadT=−289／vV=816；下行 leadV=0／leadH=3491／leadT=584／vV=744。

| 腿 | spread（板端／主机） | 落点 err（停稳有效） | V 延迟 | 段 CV／jerk | pause |
|---|---|---|---|---|---|
| 上行（→13958/5403/261） | 1402／1402 ms | −34/12/5 | 272／272 ms | 0.029／202 | 0 |
| 下行（→1878/6023/154） | 505／505 ms | 4/−3/−1 | 285／285 ms | 0.058／250 | 0 |

整轨 CV 0.059、jerk 522、pause 0；逐轴到达偏差（相对均值）：上行 V −868／H +334／T +534 ms，下行 V −202／H +303／T −102 ms。

### 4.3 debugpwr Chi50（TF 2063，relay 全查）

1 attempt，home／stand／finish 全 true，无 FAULT/WARN。PHASE 行确认门生效：**上行 leadV=−416**／leadH=−1280／leadT=−257／vV=720；下行 leadV=0／leadH=3460／leadT=1160／vV=459。

| 腿 | spread（板端／主机） | 落点 err（停稳有效） | V 延迟 | 段 CV／jerk | pause |
|---|---|---|---|---|---|
| 上行（→4010/23/336） | 800／800 ms | 4/−23/−3 | 399／399 ms | 0.015／70 | 0 |
| 下行（→89/4594/128） | 1147／1147 ms | −89/29/−2 | 390／390 ms | 0.067／146 | 0 |

整轨 CV 0.091、jerk 364、pause 0；逐轴到达偏差（相对均值）：上行 V −467／H +333／T +133 ms，下行 V −448／H +699／T −252 ms。V 延迟两腿均 ≤500 ms 门。

### 4.4 正式 panel（TF 2065，relay 全查）

2 attempts（首 attempt `PLAN REFUSED: stale gated start`，已知异常，重试 shifted timing 后成功），home／stand／finish 全 true，无 FAULT/WARN。PHASE 行（正式固件无 leadV 字段）：上行 leadH=2128／leadT=−256／vV=816；下行 leadH=3494／leadT=587／vV=746。

| 腿 | spread（板端／主机） | 落点 err（停稳有效） | V 延迟 | 段 CV／jerk | pause |
|---|---|---|---|---|---|
| 上行（→13958/5403/261） | 801／801 ms | 4/13/5 | 279／279 ms | 0.030／208 | 0 |
| 下行（→1878/6023/154） | 395／395 ms | 15/1/4 | 291／291 ms | 0.056／189 | 0 |

注：上行 FinishMotion 瞬时读数 V=1671（毛刺），`fin_err` −12287 已标 glitch=2；落点按停稳有效误差 4/13/5 计分，入容差。整轨 CV／jerk 因首 attempt 拒绝＋1671 burst 而失真（CV 2.189、jerk 1819.5、pause 9，均非运动窗内数值），不作整轨口径引用，以上按腿数值为准。

### 4.5 正式 Chi50（TF 2066，relay 全查）

1 attempt，home／stand／finish 全 true，无 FAULT/WARN。PHASE 行：上行 leadH=−1212／leadT=−744／vV=780；下行 leadH=3480／leadT=1189／vV=453。

| 腿 | spread（板端／主机） | 落点 err（停稳有效） | V 延迟 | 段 CV／jerk | pause |
|---|---|---|---|---|---|
| 上行（→4010/23/336） | 910／910 ms | −31/−23/0 | 0*／0* ms | 1.709*／143 | 0 |
| 下行（→89/4594/128） | 1051／1051 ms | −89/14/−6 | 0*／0* ms | 3.341*／142 | 0 |

\*号数值为 **1671 毛刺伪影，不可作 V 平滑证据**（见 §6.4）：上行腿起步处即有 V=1671 burst（tick 167370–167517），位置延迟检测被毛刺触发为 0，段 CV 被毛刺跳变撑大。2026-12-10 正式 panel 下行腿亦出现过 v_delay=0（同类伪影）。落点与 spread（停稳时刻口径、去毛刺）不受影响。上行逐轴到达偏差：V −571／H +339／T +233 ms；下行：V −417／H +634／T −217 ms。

## 5. A/B 对比与判定（spec §5 预注册判据）

| 端点 | debugpwr（含 trim） | 正式（同场） | 差值 | 判据 |
|---|---|---|---|---|
| **Chi50 上行 spread（主端点）** | **800 ms** | 910 ms | −110 ms（优） | 须 ≤500 ms **且**优于正式 → **未达标**（800 > 500） |
| panel 上行 spread | 1402 ms | 801 ms | **+601 ms（差）** | 差 >300 ms 即 kill → **KILL 触发** |
| panel 下行 spread | 505 ms | 395 ms | +110 ms（差） | 在 300 ms 内，未触发 |
| Chi50 下行 spread | 1147 ms | 1051 ms | +96 ms（差） | 非判据腿，并列报告 |
| 落点 | 全腿入容差 | 全腿入容差 | — | 未触发 |
| V 平滑 | pause 全 0；CV ≤0.067、jerk ≤250、V 延迟 ≤399 ms | pause 全 0；per-leg jerk ≤208；V 延迟／CV 为毛刺伪影（§6.4） | — | 无新固件独有的停顿或超门，未触发 |
| 安全事件 | 无 | 无（首烧 V 堵转瞬态为已知异常，重发即过，见 §4.1） | — | 未触发 |

**判定：KILL。** 任一 kill 条件成立即 kill：panel 上行差 +601 ms 超过 300 ms 护栏。主端点亦未成立（800 ms 仍超 500 ms 门）。按 spec §5／plan 阶段 5：**回滚正式固件、冒烟、停步汇报，不自行重试调参**。板上当时已是正式固件，无需重烧；最终冒烟（§4.1）通过，板留正式固件。

与 L4 新基线（500 ms 门）对照：正式 Chi50 上行 910 ms 与 L4 的 901/915/609 ms 同分布，正式固件行为未变；debugpwr 800 ms 优于 L4 中位 1102 ms 的整轮水平，但单腿 n=1，不能作多腿结论。2026-12-10 trim 初跑 Chi50 上行 614 ms vs 正式 900/806 ms——今日 debugpwr 800 ms 比当日 trim 614 ms 差 186 ms，固件底不同（当日为纯 trim `c65b1046`，今日为 trim＋M1+M3＋pwr）且 n=1，不可直接归因为 M1+M3；只记录差异。

Trim 效果的逐轴复核（Chi50 上行，相对均值）：正式 V −571／H +339／T +233 → debugpwr V −467／H +333／T +133。离线预测的修正量（V +416、H −68、T −484 的到达平移）**基本未兑现**：V 只 +104、H 基本不动（−6）、T 只 −100。单腿噪声（残差 std 142 ms 的 in-sample 估计，单腿偏差本身就有数百 ms 量级）可解释大部分落差，但方向上 trim 未把三轴拉到一起——panel 上行 V 反而 −868 ms 最早到（门关闭、leadV=0，非 trim 所致，属 panel 几何自身行为）。

## 6. 限制与观察

1. **n=1**：每固件每轨迹各 1 轮。panel 上行 spread 在既往同口径轮次中波动极大（正式：2026-12-10 的 900、本次 801；trim 侧：2026-12-10 的 1100、本次 1402），单轮触发 kill 符合预注册规则，但不能证明 trim 在 panel 上系统性差 600 ms。是否多腿复核（n=3）再定 trim 去留，须用户拍板。
2. **V 延迟门**：500 ms 门下，debugpwr 两腿 V 延迟 399/390 ms 通过；正式两腿因 1671 伪影读数为 0，不可判通过／不通过（§4.5）。Chi50 上行 V 延迟未再现 L4 的 600 ms 超门腿。
3. **落点**：全部 8 条 scored 腿入容差；最接近容差的是 debugpwr Chi 下行 V −89（容差 ±100）与 H +29（容差 ±30），正式 Chi 下行 V −89 同为临界。无一腿出容差。
4. **M1+M3 门控的副效应（数据质量）**：debugpwr 捕获内 **V=1671 毛刺 BM 行为 0 行**（两次运行仅有的 3 行含 "1671" 均为 POLL 诊断行的计数器数字）；正式捕获内 V=1671 BM 行 58（Chi）／92（panel）行，含腿起步与运动中 burst。M1+M3 把毛刺挡在源头，使 debugpwr 侧的 V 延迟／CV 干净可读、正式侧不可比。这是本次 A/B 的一个口径不对称：V 平滑护栏只能按 pause（双方全 0）与 jerk（双方均远低于 950 门）比较，CV／V 延迟跨固件不可比。正式侧的毛刺量与 2026-12-10 相当（panel 28→本次 host 去毛刺 50 含拒绝 attempt；Chi 26→23）。
5. **BMS**：全程未充电（电压 51.18→51.09 V 缓跌、电流恒 0.00 A、SOC 83%），与 2026-12-10 充电态不同；但 V 巡航 panel 上行双方均为 816 counts/s，与 2026-12-10 的 817/815 一致，供电不是本次差异的解释。panel-debugpwr 段缺一次 BMS 轮询（§4 前言），原因未定位。
6. **已知异常复核**：`PLAN REFUSED: stale gated start`（正式 panel 首 attempt）重现 1 次，重试即过；重启后首规划 V 堵转瞬态（正式首烧）重现 1 次，重发即过；烧后首读全零瞬态重现 1 次（正式烧录后首读全零，复读即与 formal 窗一致）。三项均与既往记录一致，无新异常。
7. **未做的事**：带载、L4、final test 未跑；冻结 oracle、trim、门限零改动；TF 全量未拉取（只 rotate 备份＋按需读段首／段尾／BMS 行）。

## 7. 证据与可追溯性

- 证据目录：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/axis-offset-2026-12-10/2026-12-11-rerun/`（captures／recon／score／driver.py／recon.py／debugpwr.bin／formal.bin；两 bin SHA 已核对与板上／烧录记录一致）。
- 逐轮文件：`panel-debugpwr`、`chi50-debugpwr`、`panel-formal`、`chi50-formal` 各含 capture log、recon jsonl、score json＋计分表；`probe-debugpwr`、`probe-formal`、`smoke-formal`、`smoke-formal-retry`、`smoke-final-formal`。
- 固件 SHA：debugpwr `9e339bad8cdbcbc0c5456687b11723e5bda27c4d79b9dee2ed6725bdc1a3249f`（99,240 B）；正式 `20bcb4ac521a0bef0e3b8cd51ef666fc098029243e9f22be110c35cdae4d7d14`（96,360 B）；旧 trim `c65b1046263a191b736155f00c747b0910a214b8cf6d1539107f9e13f03bcea9`（未上板，仅对照）。
- TF 段：2062（panel-debugpwr）、2063（chi50-debugpwr）、2064（冒烟）、2065（panel-formal）、2066（chi50-formal）、2067（最终冒烟）。

## 8. 下一步建议（须用户拍板，不自行进入）

1. **trim 去留未定**：本次 kill 按预注册规则执行，但 panel 上行 n=1 波动大、Chi50 上行 trim 方向仍为正（800 vs 910 ms）。建议由用户决定是否以**多腿复核（panel＋Chi50 各 n=3）**再判一次，还是直接接受 kill、回退 trim（即板留正式固件现状）。
2. **若复核**：须先解决正式侧 V 延迟／CV 的 1671 污染（否则 V 平滑护栏无法跨固件比较），或明确定以 pause＋jerk＋落点＋spread 作复核口径；BMS 轮询缺失一并观察。
3. **若不复核**：trim 代码留于 HEAD（`acc28b0`，含 M1+M3 与 `pwr:`），板留正式固件；后续任何 trim 重上板须另立 RED／验证，不可直接烧 HEAD。
