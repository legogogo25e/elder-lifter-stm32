# H 落点修复 spec（2026-12-08）

- **Refs**：#1、#4
- **用户批准**：2026-12-08 20:08 HKT「立项修 H 落点」；
  20:41 HKT「确认继续处理仓库并烧录验证」（含处理现有仓库、
  运行 Git/构建/测试/标定脚本并烧录验证）。
- **范围**：只修 H 轴终端接近速度管理、cut 判定与 coast/bias 标定；
  不改 V/T 控制参数或行为，不进入 I3/L2/L3/L4/Phase 4。
- **证据口径**：relay-first（AGENTS.md §10）；relay capture 全查解析，
  TF 每轮 rotate 备份、不拉 TF。Preliminary 不作验收 PASS。
- **优先级**：V 平滑连贯第一位；不得以 V 延迟启动、停顿等待或
  速度忽快忽慢换 H 落点。

## 1. 已确诊机制

H 容差 ±30 counts。最近三轮 panel 证据：

| 轮次 | TF 段 | H 顶点误差 | H 终点误差 | 备注 |
|---|---:|---:|---:|---|
| 中继演示轮 seg40 | —（中继重建） | — | +33 | 切点 H=6056，目标钳制 6023 |
| terminal-degraded panel | 1560 | +76 | +31（钳制口径） | H overshoot warn 2 条 |
| tilt-landing panel | 1567 | +81 | +37 | H overshoot warn 2 条，T 已入 ±20 |

a2 RED 阴性报告
`docs/superpowers/measurements/2026-12-08-velocity-window-red-negative.md`
已证明三点叠加机制：

1. **编码器终端更新约 300 ms 平台/跳变**：seg40 终段位置
   5502→5742→5886→5998→6052，5998（rem=25）到 6052（rem=-29）
   之间没有一个 tick 同时处于容差内且慢速。
2. **`v≤220` 门挡住切断**：5998 时真实 300 ms 平均速度 372 counts/s，
   rem 条件（25 ≤ 372×0.70+20）早已满足，门是瓶颈、阈值不是。
3. **滑行模型高估**：`coast_t=0.70` 预测滑行 126–260 counts，
   实测切断后滑行仅 +4 counts（趋近帽下占空比已低、摩擦近乎立即停住）。

300 ms 后向速度窗单独用不能提前切断（RED 阴性、已 BLOCKED），
不复活为唯一修复。现行 H 路径（`Actuator_Control.c`）：

- approach cap：`rem_along<700` 时 `cap=18+rem_along*0.03`；
- cut：`rem_along ≤ v_along*0.70+20` 且 `v_along≤220` 且 `gl_age≤2`，
  `v_along` 来自 raw 单 tick 差分 `b1_vel[1]`；
- H 限位 0–6023（实测端点约 6053–6068），目标 6086 按钳制 6023 标记。

## 2. 选项评估（RED 中用多轮捕获离线重放定案）

a2 后续选项与本批组合原则：

- (i) **外推预测切断**：用 gated 位置 + 可信速度估计的预测停点切断。
  采用为 cut 主规则候选；须证明平台 tick 不误切、跳变 tick 不晚切。
- (ii) **放宽 v 门**：单独放宽会在 rem 大、真实滑行短时早切停短；
  只作为消除瓶颈的组成部分评估，不单独采用。
- (iii) **趋近帽调参**：H 单独终端接近速度管理，让终端真实速度
  先降到可控量级，是组合修复的必要组成部分。
- (iv) **bias 调参**：只平移切点、不收窄分布；只在新终端工作点
  与 coast 一起重标定，不单独采用。

组合方向与 V/T 一致：终端接近速度管理 + gated 多 tick 速度估计/
预测停点 + 新工作点 coast/bias 重标定。参数以 RED 重放与板上标定
证据决定，不预设。

## 3. 修复设计

### 3.1 H 单独终端接近速度管理

- H 使用独立 approach cap 参数（方向可分开、正/反向分别标定），
  远离目标保持同步所需速度，接近目标单调减速到标定终端速度；
  无等待/停顿方案。
- Cap 保留 anti-stiction floor（按标定），终端不得因 cap 过低
  爬行到 stall 误判区；必要时 duty slew 限制防占空比跳变。
- 参数以宏形式放在 `Actuator_Control.c`，标定 variant 用编译期
  覆盖，标注 TEMP 与还原方式（默认参数重建）。

### 3.2 H cut 改预测停点

- H cut 基于 gated 位置与可信速度估计（gated 多 tick 平均，
  age>0 保持最后可信值、held 样本不进历史，与 V 估计器同原则、
  H 分支隔离实现）。
- 消除 `v≤220` 门瓶颈或以证据重设；编码器平台 tick 不得误切，
  跳变 tick 不得晚切过容差；glitch/gated age 规则（`gl_age≤2`）
  不得削弱。
- Coast/bias 在新终端工作点重标定，落点均值瞄准容差内偏停短侧，
  避免过冲；正向（到 5403/6023）与反向（到 0 附近）分别标定。

### 3.3 不变项

- 代码范围只改 `Core/Src/Actuator_Control.c`（及必要 `.h`）、
  `tools/` 测试、`docs/` spec/报告；H 改动以轴条件隔离，
  静态/重放证据证明 V/T 路径不变。
- 不恢复终端口差 FAULT 锁存；overshoot/retry-exhausted 继续
  `TERMINAL WARN` + degraded，不自动反向；`NO_SYNC`/`N_FAULT` 保留。
- T sync-chase、V cut/coast、SCORE、TEMP glitch hook 不动。

## 4. RED（改代码前）

离线重放至少 seg40（中继演示轮重建 log）、TF1560、TF1567 三轮
H 终端：复现现行 cut 时刻/位置与落点误差（须证明超 ±30），
并评估选项 (i)–(iv) 及组合在同一捕获上的切点提前量与停短风险。
RED 报告入 `docs/superpowers/measurements/`，重放脚本入 `tools/`。

## 5. 标定与验证门

- 板上标定 H 正/反向占空比-速度、终端接近速度、切后滑行；
  空载，覆盖 30%/50%/100% 代表档。临时 variant 标注 TEMP 与
  还原方式，最终默认参数重建。
- Seg 验证：H 目标至少覆盖 0、5403、6023 正反向到达，
  50% 为主、关键方向 n≥3，另查 30%/100%；
  门：H 落点入 ±30、报告分布宽度与均值、无 H warning、
  无撞端点、无 FAULT。逐运行列表。
- Panel preliminary 整轨一次：
  `(1878,6086,154)->(2042,0,224)->(3391,0,375)->(8022,0,375)->(13958,5403,261)`，
  50/50。报告完整跑完、V CV/jerk/pause/start delay、
  各锚点 V/H/T 误差、spread、全部 warning；
  V 既有 CV/启动延迟问题如实记录，不在本批修 V。
- 构建 `Debug/` 下 `make all` + 手动 objcopy，记录 text/bss/SHA256，
  烧录冒烟。每个改动 commit（改动+依据+Refs #1, #4）、push、
  读回远端 diff 核对、issue #1 与 #4 留言。`tools/__pycache__/` 不入仓。

## 6. 安全

空载；异常运动、STOP 后输出不消、段超时、H 冲向端点不停
立即 `stop:1` 汇报。Geek panic/brownout/restart 或中继健康异常停步。
完成后停步，等用户决定 I3/L2 与 I10/I11。
