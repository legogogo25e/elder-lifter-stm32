# 2026-12-10 轮询顺序反转诊断（A/B/A）测量报告

- 日期：2026-12-10（HKT 07:00–07:22）
- 任务：Elder Lifter 轮询诊断 Step 2（spec §0.4 预注册判据，实验前冻结）
- 固件：TEMP diag 2026-12-10 仪表化固件，SHA256 `ff9e4ede…3645`（97,600 B，commit `44029c4`，板上 formal 固件 `20bcb4ac` 之上加诊断；`Actuator_Control.c` 未动）
- 轨迹：Chi 50/50，`(89,4594,128)→(88,26,128)→(863,23,336)→(4010,23,336)`；上行段为 `cmd [4010,23,336]`，home 段不计（复核惯例）
- 方式：中继全查；TF 只 rotate 备份、未拉取（A1=1791，B=1793，A2=1796；B 块期间自动产生 1794）
- 背景：Perplexity 线程 `5493fff8-881a-4ef3-b894-7ffb4518cb1a` 称轴间固定偏移（V −416 / H −68 / T +484 ms）可能为轮询顺序假象（V→H→T，步长约 348 ms）。第 1 轮后有配额横幅，第 2/3 轮模型无法核实，结论须实测验证；该线程 URL 文本抓取无内容（登录墙），未重试。

## 结论（先说）

**判据结论：FAIL——偏移不是轮询顺序造成的良性检测假象。**

- 预注册预测：若正式复核的 T−V 偏移 +701 ms 全是轮询假象，反转顺序后测得 T−V 应变化约 −1400 ms；pass 须 |Δ| ≥ 700 ms 且两 A 块均值差 ≤ 100 ms；|Δ| < 100 ms 为 fail。
- 实测：A  pooled（A1+A2，n=10）T−V 均值 **+119.6 ms**；B 打捞均值（n=3，见下）**+198.7 ms**；**Δ = +79.1 ms**，绝对值 < 100 ms，且符号与预测相反。A1/A2 均值差 41.6 ms ≤ 100 ms，A 块一致。
- 预测的 −1400 ms 移动被排除：settle tick 以约 100 ms 为量子（T−V 取值 100/101/200/201/295/−101），−1400 ms 相当于 14 个量子，实测移动不到 1 个量子。
- **但 B 块本身未能按设计执行**（5 腿中 2 腿无上行段数据，5 腿全部出现 N_FAULT），所以 Δ 估计是打捞值而非干净的 A/B 对比。真正的头号发现是另一个：**反转轮询顺序会摧毁 V 轴采样完整性**（见第 4 节），而不是产生良性的检测时移。

**第二发现（实测确立）：轮询顺序强烈影响 V 轴采样完整性。**

- V 轴垃圾响应率（原始值恒为 `0x109A1036`，偶见 `0xF000121B`）：A1 均值 **5.7%**（3.5–8.5%）、B **47.2%**（24.2–66.0%）、A2 **6.8%**（4.6–8.4%）。H、T 轴在全部 15 腿中均为 **0%**。
- 垃圾值被门控拒绝 → V 轴样本龄 `gl_age` 增长 → 超过 2 tick 时 plan 起点被拒（`PLAN REFUSED: stale gated start`，B-leg1 共 51 次，age 6–9；B-leg3 age=13）→ 达 15 tick 时整机 N_FAULT（`GL_N_FAULT=15`）。B 块 5 腿全部出现 N_FAULT，A1 0/5、A2 0/5（A2-leg1 的 1 条 `FAULT CLEARED by stop` 是 `wpclear:1` 的伴生打印，无前置 FAULT，腿未受影响）。
- A/B/A  bracketing 已排除时间漂移：正向→干净、反向→风暴、正向→干净。

## 1. 预注册判据与方法（实验前冻结，spec §0.4）

- 人为因素 A = +701 ms（正式复核 T−V，未补偿基线）；反转预测 Δ_pred ≈ −1400 ms。
- pass：|Δ| ≥ 700 ms 且 |A1−A2| ≤ 100 ms；fail：|Δ| < 100 ms；partial：100–300 ms；300–700 ms 为 partial-high，须结合 Step 1 时间戳数据裁决；A1/A2 差 > 100 ms 为 INCONCLUSIVE。
- 电压目标 51.6–52.5 V：实测全程 54.0–54.2 V，超出目标窗，按预注册规则继续并逐腿标注（不重跑）；三块间漂移 ≤ 0.14 V，A/B/A bracketing 兜底。
- 评分以主机 `panel_score.py` 为权威（板端 SCORE 只作参考）；settle 以主机 recon 为准。
- 说明：三块均在 trim 固件（phase lead 生效：leadV=−416、leadH≈−1273、leadT≈−258…−290）上跑，测得 T−V 是 trim 后残差；但 trim 的 lead 是固定常数，在块间差分中抵消，不影响 Δ_pred ≈ −1400 ms 的推导。绝对 T−V 数值（约 +120 ms）是 trim 后残差，不是 +701 ms 的正式偏移。

## 2. Step 1 仪表化实测（正向基线，smoke 捕获，69 s，947 行 POLL）

- 请求→响应延迟双峰约 24 / 76 ms，中位约 74 ms（非约 1.5 ms 线上时间）；响应时间簇在约 50 ms 网格（龄簇在 200,000 / 300,000 µs），即 RX 处理被 20 Hz handler 网格量化。
- 约 27% 的轮询请求无可用响应（353/1300 seq 缺失）：延迟常超 30 ms 轮询 deadline，20 Hz 回退先发下一轴，迟到响应地址校验失败被丢弃。
- 轮转不均匀：T 采样约 1.7 倍于 V/H（V=257、H=256、T=434）；每轴中位更新间隔 V/H 300,000 µs、T 约 177,000 µs。
- DWT µs 在 59,652,324 µs（约 59.65 s）处回绕（非 2³² µs，因值为 CYCCNT//72）；跨回绕的请求板上打印 lat/age 约 4.2e9，分析器按 59,652,324 取模并丢弃 ≥1 s 的打印值（每腿 wrap 离群 0–3 个）。

## 3. A/B/A 逐腿数据（主机 recon，Chi 50/50 上行段）

T−V = T settle tick − V settle tick（ms）；dev = 各轴 settle 相对三轴均值的偏差（V/H/T，ms）；龄 = settle 时刻各轴最新样本龄（ms）；V 垃圾 = POLL 原始值 ∈ {`0x109A1036`, `0xF000121B`} 的占比。

### A1（正向 ord=0，TF 1791，07:00:03–07:03:50，5 腿全完成，无 FAULT/WARN）

| 腿 | T−V | 上行 spread | dev V/H/T | settle 龄 V/H/T | V 垃圾 | 电压 |
|---|---|---|---|---|---|---|
| A1-leg1 | 101 | 614 | −238/+376/−137 | 93/78/95 | 8.5% | —（块后闲置观测 54.13 V） |
| A1-leg2 | 200 | 909 | −370/+539/−170 | 89/77/70 | 4.4% | — |
| A1-leg3 | 100 | 610 | −237/+373/−137 | 93/74/93 | 7.8% | — |
| A1-leg4 | 100 | 810 | −303/+507/−203 | 69/77/70 | 3.5% | 54.15 V |
| A1-leg5 | 201 | 906 | −369/+537/−168 | 88/73/71 | 4.0% | 54.15 V |

均值：T−V **140.4 ms**，spread **769.8 ms**，V 垃圾 5.7%。A1-leg4 曾 PLAN REFUSED 一次后重试成功（attempts=2），无 FAULT。

### B（反向 ord=1，TF 1793，07:07:31–07:14:34，5 腿全部出现 N_FAULT）

| 腿 | 完成 | T−V | 上行 spread | dev V/H/T | settle 龄 V/H/T | V 垃圾 | 电压 |
|---|---|---|---|---|---|---|---|
| B-leg1 | finish=T 但无运动 | — | — | — | — | 54.3% | —（最近行 54.11 V） |
| B-leg2 | finish=F，refused，attempts=2 | 195（打捞） | 901（打捞） | −365/+536/−170 | 73/99/71 | 52.8% | 54.11 V |
| B-leg3 | finish=F，refused，attempts=2 | — | — | — | — | 66.0% | 54.10 V |
| B-leg4 | finish=T | 0（打捞） | 801（打捞） | −267/+534/−267 | 90/94/67 | 38.7% | 54.09 V |
| B-leg5 | finish=T | 401（打捞） | 614 | −338/+276/+63 | **293**/81/71 | 24.2% | —（最近行 54.09 V） |

- B-leg1：`pollrev:1` 后 0.39 s 即见 `POLLORD ord=1`，其后 POLL 的 ord 全为 1（`order_ok=false` 是 runner 校验窗含切换前闲置行的假象，非真实顺序失败）；`run:1` 后 51 次 `PLAN REFUSED: stale gated start age=6–9`，`FAULT V N_FAULT 89` ×2，全程无运动、无 SCORE/PHASE；轮询本身亦劣化（sweep 中位 299,995 µs、median lat 57,855 µs、seq 缺失 160）。
- B-leg2/leg3：各拒绝重试 1 次，`finish=false`，N_FAULT 89 各 1–2 次；seq 缺失各 803。
- B-leg4/leg5：完成，但各有 N_FAULT（89/29）2–5 次，均经 `stop:1` 清除后旧 plan 续跑。
- 打捞均值（n=3）：T−V **198.7 ms**，spread **772.0 ms**。
- 打捞值可信度注记：B-leg4 的 V 与 T settle tick 完全相同（1,211,950），疑为陈旧样本同时释放所致；B-leg5 的 V settle 样本龄达 293 ms（其余腿 69–95 ms），即 settle 判定所用的 V 样本已陈旧近 0.3 s；三腿均在 N_FAULT 清除循环中跑完。因此 Δ=+79.1 ms 是指示性估计，不是干净对比。

### A2（正向 ord=0，TF 1796，07:18:35–07:22:14，5 腿全完成）

| 腿 | T−V | 上行 spread | dev V/H/T | settle 龄 V/H/T | V 垃圾 | 电压 |
|---|---|---|---|---|---|---|
| A2-leg1 | 295 | 810 | −368/+442/−73 | 73/82/93 | 4.6% | —（块后闲置观测 54.01 V） |
| A2-leg2 | 100 | 614 | −238/+376/−138 | 94/78/93 | 7.8% | 54.04 V |
| A2-leg3 | −101 | 902 | −233/+568/−334 | 94/70/70 | 5.2% | — |
| A2-leg4 | 100 | 614 | −238/+376/−138 | 94/78/93 | 8.1% | — |
| A2-leg5 | 100 | 614 | −238/+376/−138 | 93/77/93 | 8.4% | — |

均值：T−V **98.8 ms**，spread **710.8 ms**，V 垃圾 6.8%。A2-leg1 的 `order_ok=false` 同为切换窗假象（POLLORD ord=0 后 ord=1 的 POLL 为 0）；A2-leg5 曾拒绝重试 1 次后成功，无 FAULT。A2-leg1/leg3 的 T−V（295/−101）偏离 100 ms 量子整数，属 settle tick 量化抖动（±1 量子），见第 5 节。

### 块汇总

| 块 | 顺序 | 有效上行腿 | T−V 均值 | spread 均值 | V 垃圾均值 | 有 FAULT 的腿 |
|---|---|---|---|---|---|---|
| A1 | V→H→T | 5/5 | 140.4 ms | 769.8 ms | 5.7% | 0/5 |
| B | T→H→V | 3/5（打捞） | 198.7 ms | 772.0 ms | 47.2% | 5/5 |
| A2 | V→H→T | 5/5 | 98.8 ms | 710.8 ms | 6.8% | 0/5（1 条 wpclear 伴生清除行除外） |

**Δ = B − A pooled = 198.7 − 119.6 = +79.1 ms；|A1−A2| = 41.6 ms。判据：FAIL。**

## 4. B 块失效链（实测证据）

1. **V 轴垃圾响应（仅 V 轴、仅反向）。** POLL 原始值恒为 `0x109A1036`（387 次重复同一值，B-leg3），偶见 `0xF000121B`（其低 16 位 `0x121B` 恰为 H 轴静止原始值，提示帧边界错位而非随机噪声，但字节级机制未确立，见第 7 节）。V 轴正常原始值范围约 2241（home）至约 6522（上行顶），278,532,150 超出 4 个数量级，且与位置无关（静止与运动中均出现），定性为解析假象。H、T 轴 15 腿全部 0%。
2. **门控拒收 → 样本龄增长。** 垃圾值被门控（`GL_GLITCH_VALUE=1671` 相关规则及跳变门）拒绝，不更新 `last_good`；`gl_age[V]` 逐 tick 累加。`gl_age>2` 时 `b1_plan`/`SetPhase` 拒绝 plan 起点；`gl_age≥15`（`GL_N_FAULT`）时锁存门故障，整机 FAULT（`Actuator_Control.c:2096`，NO_SYNC/N_FAULT 保留整机 FAULT 的既有决定）。
3. **执行后果。** B-leg1 全程无法起 plan（51 次拒绝）；B-leg2/3 拒绝重试后仍未完成；B-leg4/5 在 N_FAULT→`stop:1` 清除→旧 plan 续跑的循环中完成。另：BM 行的 V=1671（静止时 0/1671 交替，如 B-leg1 257 行中 144 行为 1671）是门控位置的已知毛刺表现，与 POLL 垃圾值不是同一层面——POLL 原始值从未出现 1671（0/全部腿），1671 是门控/执行层的值，勿混淆。
4. **轮询节律。** 三块 sweep 中位均为约 77 ms、median lat 约 25.1 ms；B-leg1/2/3 的 sweep/lat/seq 缺失显著恶化（B-leg2/3 seq 缺失各 803），与 V 垃圾风暴同期。

## 5. 逐轴到达偏差（主机 settle，相对三轴均值）

- 全部 13 条有效上行腿：**V 最早**（−233…−370 ms）、**H 最晚**（+276…+568 ms）、T 居中（−334…+63 ms）。H 最晚在 A、B 打捞腿中一致，与顺序无关。
- 正式复核的 T 晚 +701 ms 在 trim 后残差中不复现（A pooled T−V 仅 +119.6 ms），因 trim lead 已把测得偏移补偿进 plan；残差 spread 仍约 710–770 ms，主因是 H 晚到，不是 T。
- **Settle tick 量化约 100 ms**：全部 T−V 取值落在 100 ms 量子附近（100/101/200/201/295/−101），故小于 100 ms 的差分在分辨率极限内；判据的 fail 门（<100 ms）与此分辨率一致，而预测的 −1400 ms 移动（14 量子）已被排除。
- Settle 样本龄：A1/A2 各轴 69–95 ms，无系统性轴间偏斜（V 69–94、H 70–82、T 67–95）；B-leg5 的 V 龄 293 ms 是唯一的轴间异常，与其 24.2% V 垃圾率对应。

## 6. 电压

- A1：54.15 V（腿 4/5 行内）、54.13 V（块后闲置）；B：54.11/54.10/54.09 V（腿 2/3/4 行内）；A2：54.04 V（腿 2 行内）、54.01 V（块后闲置）。全程 0.00 A、99%。
- 全部高于预注册目标窗 51.6–52.5 V，按规则继续并标注；三块漂移 ≤0.14 V，未见电压解释块间差异的迹象。

## 7. 未确立项与观察（勿当结论）

1. **垃圾值的字节级机制未确立。** 已排除随机噪声（恒值、V 专属、顺序依赖）；候选为迟到 V 响应与下一请求（T）在 30 ms deadline 与约 50 ms handler 网格下重叠，致 RX 缓冲帧边界错位后 1 字节重同步解析落到恰好通过地址+功能码+CRC 的切片——但本次未捕获原始 RX 字节，无法证明。`Encoder_Serial_CheckPacket` 只核对地址、功能码 0x03 与 CRC，不核对 byte-count（V/H 应 4、T 应 2），是已知的校验偏弱点（与 1671 毛刺查核一致）。
2. **板端 SCORE 与主机分歧（观察，未查因）。** A2-leg1/3/4 板端上行 SCORE 出现 `v_delay=0, v_cv≈1800, jerk≈343`，而主机同腿正常（spread 810/902/614、CV 约 0.02）；B-leg5 板端亦有 `v_delay=0, v_cv=1203`。上行窗内 BM V=1671 行数（A1 0–3、A2 1–6）不能解释此分歧。按 AGENTS.md 以主机计分为准；板端分歧原因未确立，不作结论。
3. **B 打捞 Δ 的可信度**（第 3 节注记）：3 腿均带 N_FAULT 清除循环，V settle 样本龄最高 293 ms；Δ=+79.1 ms 应读作「无大幅移动」，而非精确估计。
4. **B-leg1/A2-leg1 的 `order_ok=false`** 是 runner 校验窗含切换前闲置 POLL 行的假象（切换后运动期 ord 全为目标值，0 行例外），已逐行核对。

## 8. 结论与建议

1. **Perplexity 的简单假象假说不成立。** 固定偏移不是「V 先轮询故 V 先被检测到」这类良性时移；反转顺序没有把 T−V 移动 −1400 ms，反而破坏了 V 采样。正式偏移（+701 ms）仍是真实机器特性（或 trim 后残差形态），须按原计划继续查——下一优先仍是 spec §0 排定的 **T 读 2 寄存器**（须先有带时间戳基线；本实验已提供，Step 1 数据可用），SI 单位换算与角速度寄存器继续暂缓。
2. **重跑反转实验前须先修 RX 成帧。** 建议：`CheckPacket` 按轴校验 byte-count（V/H=4、T=2）；复核 `User_UART_Shift_Buffer` 的 1 字节重同步与迟到响应丢弃路径；考虑把 30 ms deadline 与 20 Hz handler 网格的关系显式化。修后先以正向 5 腿确认 V 垃圾率回落至约 5% 再重跑 B 块，否则重跑只会复现同一失效。
3. **板端固件状态（待用户决定）。** 板上仍为 TEMP diag 2026-12-10 仪表化固件 `ff9e4ede…3645`（97,600 B），已 smoke 验证，静止于 home（0, ~4597, 115）。是否回退至 formal 固件 `20bcb4ac`，请用户裁决；默认不动。
4. **不建议的解读。** 勿把 B 打捞 T−V（198.7 ms）当作反向顺序下的真实偏移；勿把板端 SCORE 的 `v_cv≈1800` 当作 V 平滑恶化（主机 CV 正常）；勿把电压 54 V 当作异常（全程充电态，0.00 A）。

## 附录：证据索引

- Spec/plan（Step 0–2 重排与预注册判据）：`docs/superpowers/specs/2026-12-10-si-units-spec.md` §0、`docs/superpowers/plans/2026-12-10-si-units-plan.md` §0（commit `d30c1e1`）
- Step 0 离线重算：`tools/poll_order_step0_recalc.py`、`docs/superpowers/measurements/2026-12-10-poll-order-step0.json`（trim 腿扣偏移后残差标准差 42.1 ms n=4 / 46.6 ms n=3；正式复核腿 1.9 ms；142 ms 为跨 session  pooled 值）
- Step 1 仪表化：`Core/Src/Encoder.c`、`Core/Inc/Encoder.h`、`Core/Src/Debug_Serial.c`（TEMP diag 2026-12-10）、`tools/poll_analyze.py`、`tools/test_poll_diag_policy.py`（16 tests pass；`test_replay_gated.py` 5 项失败为基线既有缺失证据文件，与本次无关）（commit `44029c4`、`f29f11c`）
- 本次运行证据：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/poll-order-2026-12-10/`——`run-A1.json`、`run-B.json`、`run-A2.json`、`captures/{A1,B,A2}-leg{1..5}.log`、`{leg}-analysis.json`、`score/{leg}-score.json`、`summarize.py`、`aggregate.py`、`bms_watch.py`
- 门控与 FAULT 代码位置：`Core/Src/Actuator_Control.c:454–552`（门规则、`GL_N_FAULT=15`）、`:1425–1503`（plan 起点 age>2 拒绝）、`:2096`（N_FAULT 整机 FAULT）
- 轮询链代码位置：`Core/Src/Encoder.c:104–187`（`Encoder_GetValue` 30 ms deadline、`Encoder_Serial_Handler` POLL 行、`Encoder_Serial_CheckPacket` 只核地址/功能码/CRC）、`Core/Src/User_Uart.c:86–102`（UART2 1 字节重同步循环）
