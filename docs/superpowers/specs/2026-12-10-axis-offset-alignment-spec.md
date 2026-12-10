# 三轴固定到达偏移对齐 spec：逐轴均值 lead 修正（2026-12-10）

- **Refs**：#4
- **状态**：spec 待实施（用户 2026-12-10 已拍板：先把三轴固定到达偏移对齐，不先把测量做得更精）。
- **范围**：唯一改动——相位规划 lead 求解后的逐轴固定修正（trim）。不碰测量路径（无时间戳、无创新门）、不改控制 tick（100 ms）、不改编码器／Modbus、不改冻结 oracle、不改 Lifter_Task 相位交接（相位在 `Actuator_Control.c` 内求解，交接层不动）。
- **优先级**：V 平滑连贯第一位（AGENTS.md §3 冻结 oracle）；修正不得以 V 延迟启动、停顿等待或 V 速度忽快忽慢换取落点或 spread 改善。V 的修正是参考时长延长（恒速变慢约 8%，Chi-up-50 档），不是起步延迟或停顿。
- **证据口径**：relay-first（AGENTS.md §10）；relay capture 全查，TF 每轮 rotate 备份、不拉 TF（全量拉取前先问用户）。Preliminary 不作验收 PASS；冻结 oracle 零改动。

## 1. 背景与问题陈述

### 1.1 正式固件 Chi50 上行的系统性轴间偏移（已实测，非推测）

离线重算报告 `docs/superpowers/measurements/2026-12-10-measurement-path-offline-recalc.md`
（commit `a077642`，Refs #4），正式组（固件 `20bcb4ac…`）Chi50 上行 n=5 腿：

| 轴 | 到达偏差均值 | 轴内 std |
|---|---|---|
| V | −415.7 ms（最早到） | 113.9 ms |
| H | −68.3 ms | 170.0 ms |
| T | +484.1 ms（最晚到） | 170.5 ms |

- spread 三轴均值 899.8 ms（中位 792 ms，范围 701–1201 ms），全部 5 腿 >500 ms 门。
- 10 腿中 8 腿 T 最晚到达；扣除逐轴均值后残差 std 仅 142.4 ms（bootstrap 95% CI 96.8–172.1 ms）。
  spread 的主体是系统性轴间偏移，不是随机散布。
- 补偿 v3（commit `204e4c8`，固件 `07e70193…`）只提前 H/T、不动 V，未对准：
  复核（commit `f6cf5b3`）Chi50 上行 spread 补偿 713 ms vs 正式 701 ms，无改善；
  panel 上／下行补偿 1653/1096 ms vs 正式 1001/401 ms，补偿不优。

### 1.2 修正量：逐轴均值偏移（取整）

修正量 trim（ms）= 逐轴到达偏差均值（正式组，§1.1），四舍五入到整数（取整误差 <1 ms，
相对残差 std 142 ms 可忽略）：

| 轴 | trim（加到已求解 lead 上） | 物理意义 |
|---|---|---|
| V | −416 | lead_V 由 0 变 −416：V 参考时长延长 416 ms，V 晚到 |
| H | −68 | lead_H 减 68：H 参考时长延长 68 ms，H 晚到 |
| T | +484 | lead_T 加 484：T 参考时长缩短 484 ms，T 早到 |

符号约定：lead 增大 → 该轴参考时长 `axis_ms = t_phase − lead` 缩短 → 到达提前；
lead 减小（V 的 −416）→ 参考时长延长 → 到达延后。trim_i = dev_i 的推导：
设实际停稳时刻 `s_i = t_phase − lead_i + off_i + r_i`（off 为模型预测偏移，
r 为模型逐轴残差；已求解 lead 满足 `off_i − lead_i` 各轴相等，故 `dev_i = r_i − mean(r)`），
取 `lead'_i = lead_i + dev_i` 则 `s'_i` 各轴相等（公共的 `t_phase` 平移不影响 spread）。
离线预测（对正式组 5 腿逐腿 `dev − trim` 重算 spread）：196／340／196／347／461 ms，
均值 309 ms——若残差分布不变，Chi50 上行 spread 有望进 500 ms 门。
该预测是 in-sample（trim 即由此 5 腿均值导出），上板 preliminary 是 out-of-sample 检验，
n=1 不能作定论，只作方向信号。

### 1.3 为什么不能全局加 trim（已算出反例，必须设门）

同一口径对正式组 panel 腿做全局 trim 预测（`dev − trim` 重算 spread）：

| 组 | 全局 trim 前 spread 均值 | 全局 trim 后 spread 均值（预测） |
|---|---|---|
| panel 上行正式（n=4） | 399 ms | 1090 ms（705–1553） |
| panel 下行正式（n=4） | 475 ms | 1288 ms（953–1652） |

panel 的逐轴均值偏移与 Chi50 上行符号相反（panel 上行正式 V −99／H +225／T −126；
panel 下行正式 V +187／H +2／T −188）。偏移不是固定于轴的全局常数，而是随几何／方向变化。
因此 trim 必须设几何门，只在测出该偏移的几何上生效（§4.1）。全局 trim 列为已否决方案。

### 1.4 为什么新固件以正式固件为底（v3 整体 supersede）

trim 由正式固件腿导出，叠加在 v3 固件上会双计同一残差：

| 基底 + trim | Chi50 上行 spread 预测（离线，逐腿 `dev − trim`） |
|---|---|
| 正式 + trim（§1.2） | 均值 309 ms（196–461） |
| v3 + trim（v3 腿 n=4，`dev − trim`） | 均值约 926 ms（643–1265） |
| v3 腿均值重导 trim 再叠 v3 | 均值约 684 ms（326–1257，含 recheck-comp 腿 T 最早的离群） |

v3 的零 leg lead 补偿（`ph_start_stop_comp_ms`）与 trim 修正的是同一项残差，
且 v3 复核已证无收益（713 vs 701 ms），panel 更差。决定：**新固件 = 正式固件底 +
轴偏移 trim；v3 整批 supersede**——移除零 leg lead 补偿（`ph_start_stop_comp_ms` 及其调用）
与 T 起步 duty 阶梯（`CC_T_BREAK*` 及其 duty 路径），两者同属 commit `204e4c8`。
T 双峰起步因此回到正式固件行为（残差 std 142 ms 的预测已包含该双峰方差）。
若日后证明 T 阶梯仍需，须另立 RED、另行拍板，不在本 spec 内顺带保留。
板上当前为 v3 固件 `07e70193…`；回滚点为正式固件 `20bcb4ac521a0bef0e3b8cd51ef666fc098029243e9f22be110c35cdae4d7d14`
（bin：`hidden_files/start-stop-comp-2026-12-09/formal.bin`，烧录前核 SHA）。

## 2. 目标

1. Chi50 上行（50% 档）三轴到达时刻对齐：spread 目标 ≤500 ms（冻结门），
   逐轴到达偏差均值目标 |均值| ≤150 ms（多腿复核时考核，preliminary n=1 只报告单腿偏差）。
2. Panel 上／下行不回退：同场 A/B 对照，panel spread 不比正式固件差（护栏见 §5）。
3. 落点、V 平滑、停顿、FAULT/WARN 全项维持冻结 oracle 要求（§5）。
4. 修正可复算、可回滚：lead 修正量与门条件以常数写死在相位块内，PHASE 日志行打印
   leadV，离线 host 测试可逐数复核。

## 3. 非目标（明确不做）

- 不做测量路径改动（硬件时间戳、创新门——spec `2026-12-10-measurement-path-spec.md`
  已 kill 停步，不重启）。
- 不改控制 tick、不改静态起步／滑行表（v3 的起步／滑行表随 `ph_start_stop_comp_ms`
  一并移除，不保留、不复用）。
- 不改 T boost／stall 逻辑其余部分、不改终端 cap/cut/coast、不改相级规划结构、
  不改 V/H/T 落点参数、不改 SCORE 口径。
- 不做带载测试、不跑 L4、不跑 final test（须用户另行批准）。
- 不碰 Encoder/Modbus 帧校验根因诊断（用户 2026-12-08 定：暂不排期）。
- 不改冻结 oracle 任何门限。

## 4. 设计：几何门控的纯加性 lead 修正

### 4.1 修正门（几何门，非轨迹名分支）

trim 仅在以下几何成立时生效（`ph_plan_compute` 内，terminal-leg 方向／距离已算出）：

- V 方向为上行（`term_dir[0] > 0`）；
- H 终端腿 ≤ H 容差（`legdist[1] ≤ 30 counts`）；
- T 终端腿 ≤ T 容差（`legdist[2] ≤ 20 counts`）。

即 H/T 终端腿均为零／可忽略的退化几何——拟合偏移模型在该几何下无 cap-approach 项，
起步延迟 1:1 传播（与 v3 补偿同一门逻辑的几何部分，但去掉速度饱和条件：
修正量是固定偏移假设，与速度档无关；Chi30/Chi100 同几何属于未实测外推，
见 §6 风险）。panel（H 终端腿 5403、T 终端腿 −108 等）、Chi 下行（H 终端腿 4568）、
small-step 均不满足门，lead 与正式固件完全一致（host 测试锁定，§4.4）。

### 4.2 修正算法（纯加性，迭代求解之后）

```
trim = {V: -416, H: -68, T: +484} ms        # §1.2，门内有效，门外全 0
求解 lead[1..2]（现行迭代，含 off 模型，不变；lead[0] 求解值恒为 0）
eff_lead[0] = trim_V                       # 门内 -416，门外 0
eff_lead[1] = clamp(lead[1] + trim_H, -2000, 5200)
eff_lead[2] = clamp(lead[2] + trim_T, -1700, 1700)
# extend 按 eff_lead 重算（与现行 extend 规则一致：T path/50 项 + max(eff_lead[i]-slack_i)）
t_phase = t_raw + extend
axis_ms[i] = max(t_phase - eff_lead[i], 100)
speed[i] = path[i] / (axis_ms[i]/1000)
out->lead_ms[i] = eff_lead[i]
```

关键约束（逐条有依据）：

- **纯加性、迭代之后**：off[] 不在 trim 后重算。lead→速度→off 的反馈增益在
  Chi-up-50 几何约 1.36（v3 报告），若把 trim 放进迭代会被放大而过修正；
  离线预测（§1.2）假设的正是纯平移。迭代求解本身零改动。
- **extend 按 eff_lead 重算**：正 trim（T +484）须按现行 D3 机制延长 phase，
  否则 T 参考速度会超 cap；负 trim（V −416）只延长 V 参考时长，不产生 extend 需求。
- **clamp 沿用求解钳制界**：eff_lead 落在与现行 lead 相同的绝对界内，不引入新界。
- **V 参考恒速变慢**：Chi-up-50 的 V 参考速度由约 772 降至约 713 counts/s
  （host harness 实测值为准，见 RED 报告）；这是整段恒速变化，不触起步延迟门、
  不引入停顿，V 平滑门照常考核。
- **PHASE 日志行加 leadV**：`PHASE plan ... leadV=%.0f leadH=%.0f leadT=%.0f ...`，
  使 relay 捕获可直接核对 trim 是否生效（门内 leadV −416，门外 0）。
- **Lifter_Task 不改**：相位求解与交接均在 `Actuator_Control.c` 内
  （`ph_plan_compute` → `ActuatorSystem_SetPhase` 调用点不变）；task 层无 lead 逻辑，
  无需交接改动。

### 4.3 代码改动清单（最小改动）

仅 `Core/Src/Actuator_Control.c`（`.h` 无需改动；无新增对外接口）：

1. 删除 `ph_start_stop_comp_ms` 函数及其在 lead 迭代内的调用（v3 lead 补偿移除）。
2. 删除 T 起步 duty 阶梯：`CC_T_BREAK1_MS/DUTY`、`CC_T_BREAK2_MS/DUTY` 定义
   与 `b1_axis_duty` 内对应的 `disp_along < 20` 阶梯块（v3 移除）。
3. 相位块内新增 `AXIS_TRIM_MS[3] = {-416, -68, +484}` 常数与 §4.1 门条件、
   §4.2 纯加性后处理（迭代循环之后、输出之前）。
4. PHASE `printf` 加 `leadV` 字段。
5. 其余文件不动；`tools/test_start_stop_policy.py` 随规则 supersede 而退役，
   由新测试 `tools/test_axis_offset_policy.py` 接替（见 §4.4）。

### 4.4 RED（先行，实施前须失败）

新 host 测试 `tools/test_axis_offset_policy.py`（复用 `test_phase_policy.py` 的
phase-block 抽取 harness；harness 打印行加 `leadV` 与 `axisV/axisT`）：

- 门内（chiUp50，50%）：`leadV == -416`、`leadH ≈ 求解值 − 68`、
  `leadT ≈ 求解值 + 484`（容差 ±30 ms，取整＋迭代收敛余量）；
  `t_phase` 与正式底一致（extend 不变，Chi-up-50 几何）；
  `vV` 相对正式底下降（恒速变慢，下降约 8%）。
- 门外不变：panelUp50／panelDn50／chiDn50／smallUp50 的 leadH／leadT／t_phase／vV
  与正式底（v3 移除后）数值一致——panelUp50 leadH 约 2126（以 harness 实测为准，
  v3 移除不影响 panel，门外无 trim）。
- v3 移除断言：`ph_start_stop_comp_ms` 与 `CC_T_BREAK` 在源码中不存在。
- RED 在实施前须失败（现行代码：leadV 恒 0、无 trim、v3 函数仍在），
  实施后同一测试须通过。旧测试 `test_phase_policy.py` 的 chiUp50 期望值
  随规则改变而更新（leadH／vV 新值以实施后 harness 实测为准并在 RED 报告中记录理由）；
  其余期望值（panel／chiDn／degenerate）不变，作为回归锁。
  旧测试 `test_start_stop_policy.py` 退役（规则已 supersede，见 §1.4）。

## 5. 验收判据（预注册，实验前冻结）

Preliminary（本 spec 范围）：panel＋Chi50 各至少 1 轮／固件，relay 全查，
新固件 vs 正式固件同场 A/B（同 session、同充电状态，每轮记 BMS）。

- **主端点**：Chi50 上行 spread。新固件 spread ≤500 ms 且优于同场正式固件，
  判方向成立（preliminary，不作验收 PASS；n=1 只作方向信号）。
- **护栏（任一成立即 kill，回滚正式固件，停步汇报）**：
  - 安全事件：超调／限位／STOP 后输出不消／段 >40 s／日志中断／过冲 >300 counts；
  - Chi50 上行 spread 差于同场正式固件；
  - panel 上／下行 spread 任一比同场正式固件差 >300 ms；
  - 任一腿落点出容差（V ±100／H ±30／T ±20）；
  - V 平滑门恶化：新固件出现正式固件同场没有的停顿（运动窗 pause>0），
    或整轨 CV／jerk 超门而正式固件同场不超。
- **并列报告（不单独判）**：逐轴到达偏差（单腿值与均值）、V 启动延迟、
  CV／jerk／pause、落点、FAULT/WARN、BMS（电压／电流／SOC）、V 巡航速度、
  PHASE 行 leadV/leadH/leadT（核对门生效）。
- 冻结门现状（NO-GO，今日不通过）：V 启动延迟多相超 300 ms、spread 超 500 ms；
  本 spec 只解决 spread 的系统性偏移部分，V 延迟门不在本 spec 范围内，不放宽门限。

## 6. 回滚与安全

- 回滚：恢复正式固件 `20bcb4ac…`（`formal.bin`，烧录前核 SHA256；
  flash_file 自带 verify，stage=done 确认），烧录后冒烟通过并注明 SHA。
  板上固件末态以实验记录为准；实验结束无论结论，板上留新固件或正式固件须经用户拍板，
  默认留新固件并冒烟通过（同 2026-12-10 复核的收尾做法）。
- 安全：实验中任何异常运动、STOP 后输出不消、段 >40 s、日志中断或过冲 >300 counts，
  立即 `stop:1`（AGENTS.md §4）。
- 异常记录：烧录后首读全零瞬态、重启后首规划 V 堵转瞬态、PLAN REFUSED
  （stale gated start）等既有已知异常，实验报告中须逐项复核是否重现。

## 7. 风险与限制

- **In-sample 导出**：trim 由正式组 5 腿均值导出，预测 309 ms 是 in-sample；
  上板 preliminary 是首次 out-of-sample 检验，n=1 只能看方向，不能定论。
- **Chi30/Chi100 外推**：同几何不同速度档，trim 未在该档实测；本 spec 不跑
  Chi30/100 preliminary，外推风险待后续轮次。
- **T 双峰**：T 起步双峰方差仍在（残差 std 142 ms 已包含）；单腿 spread 仍可能
  因某腿 T 慢起步而超 500 ms，不代表 trim 失效，须多腿看均值。
- **供电漂移**：V 巡航随充电状态变化（昨日 760→今日 830 counts/s），
  A/B 须同场背靠背跑并记 BMS，否则固件间比较不可信。
- **V 恒速变慢**：Chi-up-50 的 V 参考速度降约 8%，整段时长延长约 0.4 s；
  G1（放慢换稳同步）已拍板，属可接受代价；若用户觉得体感变慢明显，须另行裁决。

## 8. 可追溯性

- 离线重算报告：`docs/superpowers/measurements/2026-12-10-measurement-path-offline-recalc.md`
  （commit `a077642`）与数值 JSON（正式组逐轴均值 V −415.7／H −68.3／T +484.1；
  残差 std 142.4 ms；panel 全局 trim 反例由该 JSON 重算）。
- 补偿复核报告：`docs/superpowers/measurements/2026-12-10-compensation-recheck.md`
  （commit `f6cf5b3`；Chi50 上行 713 vs 701 ms）。
- 补偿实施报告：`docs/superpowers/measurements/2026-12-09-start-stop-compensation.md`
  （commit `204e4c8`；本次 supersede 的 v3 整批）。
- L4 报告：`docs/superpowers/measurements/2026-12-09-l4-screening.md`。
- 测量路径 spec／plan（已 kill，不重启）：
  `docs/superpowers/specs/2026-12-10-measurement-path-spec.md`、
  `docs/superpowers/plans/2026-12-10-measurement-path-plan.md`。
- 执行计划：`docs/superpowers/plans/2026-12-10-axis-offset-alignment-plan.md`。
- 本 spec 不改 AGENTS.md。
