# I5 近切点盲区修复 spec（2026-12-08）

- **Refs**：#4
- **用户批准**：2026-12-08 20:41 HKT「确认继续处理仓库并烧录验证」；
  21:03 HKT「继续 I3 和 L2」；21:11 HKT「立项修 I5 近切点盲区」。
- **范围**：只修 V 轴近切点 gated 盲区保护，并续跑 L2 至 I9；
  不运行 I10/I11，不跳 I12–I14，不进入 L3/L4/Phase 4。
- **证据口径**：relay-first（AGENTS.md §10）；中继捕获逐案全查，
  TF 每案 rotate 备份、不拉 TF。
- **优先级**：V 平滑连贯第一位。盲区保护只允许在预测停点附近
  动作，不得让 I1–I3 巡航 burst 误切或停顿，不得以巡航停顿/
  延迟启动换落点。

## 1. 已确诊机制

L2 复跑报告
`docs/superpowers/measurements/2026-12-08-l2-i3-i5-rerun.md`
（固件 `2bd8e6b0`）逐案结果：I3/I1/I2/I4 PASS，落点
+42/+40/+42/+15；I5 FAIL，I6–I9 未跑。

I5（TF 段 1592，中继捕获 `i5.log`）关键样本：

- burst 前最后可信 BM 为 V=2517、目标 2300、冻结
  `rem_along=217`、vout=-18.3；报告按 arm 触发点记 V=2597/
  rem=297，两者相差 arm 命令处理延迟，控制实际冻结位置以
  最后可信样本 2517 为准。
- 5 样本 1671 burst 期间 gated 位置冻结，正常 cut 要求
  `gl_age<=2` 被挡住；接近帽按冻结 rem 继续给出 -18.3 占空比
  约 0.5 s。
- burst 后真位置已越过目标，切点 `rem_along=-78`、
  `v_along=526`，停稳误差 -126，超 V 容差 ±100，
  `TERMINAL WARN V overshoot`，无 FAULT。

机制是「终端盲区内冻结位置 + 继续驱动」：巡航 burst 盲区远离
目标时继续驱动正确（I1–I4 已证明），但预测停点已进入终端区时，
继续按冻结 rem 驱动必然把真位置推过目标。正常 cut 的
`gl_age<=2` 新鲜度门不得简单放宽，否则会用冻结位置误切。

## 2. 选项评估（RED 定案）

- (i) **盲区预测停点切断**：`gl_age>2` 后，用最后可信位置、
  可信 gated 速度与盲区已历时外推当前 rem；预测 rem 进入
  正常预测停点阈值时停驱进入 settle。只在终端预测区动作，
  巡航 burst 的预测 rem 仍远大于阈值，不误切。
- (ii) **终端盲区停驱**：`gl_age>2` 且冻结 rem 进入固定终端区
  即 duty 归零。简单，但与真实速度无关：高速时可能仍晚，
  低速/停短时可能过早；且若直接置 cut，settle 判定必须等
  真值恢复，不能用冻结位置判 done/warn。
- (iii) **盲区减速**：`gl_age>2` 时接近帽按外推 rem 收紧。
  仍继续驱动，落点取决于外推与摩擦，保护不如停驱确定；
  且占空比在盲区内变化可能引入终端速度不连续。

候选定案为 (i) 为主、(ii) 的 settle 冻结为配套：预测停点
切断只负责停驱，settle 计时在 `gl_age>2` 时冻结，真值恢复
（age 回到 <=2）后才用 gated 真位置判 done/redrive/warn。
(iii) 只在 RED 中作对照，不采用。

## 3. 修复设计

### 3.1 V 单独盲区预测停点切断

仅 `i==0`、未 cut、未 done/degraded/fault 时评估：

- 触发新鲜度：`gl_age[0] > 2`。age<=2 完全走现行正常 cut，
  不改变 I1/I2 短 burst 与正常终端行为。
- 终端区门：冻结 `rem_along <= 1000` counts。巡航 burst
  （I1–I4 冻结 rem 数千 counts）永不进入；burst 在终端区外
  开始、盲区内真位置进入终端区时，冻结 rem 本身已在
  1000 内才保护，避免巡航误切。
- 可信速度：沿用 V gated 3 区间估计器 `cc_v_vel`（age>0
  保持最后可信值，held 样本不进历史）；`v_along` 钳制到
  `700 * cc_v_scale()` counts/s（50% 档 700、100% 档 1400、
  30% 档 420），防估计器尖峰把预测 rem 压低误切。
- 盲区已历时：最后可信样本 tick 到当前 tick 的实测间隔，
  不用 age×名义 tick 猜测；外推只用于盲区保护判定，
  不写回 gated 位置、不进正常 cut、不进 plan/done 判定。
  这与 AGENTS.md §8「年龄外推双计」坑的区别：正常 cut
  仍用原始 rem 与滑行模型；盲区外推估计的是「当前真 rem」，
  再与同一滑行阈值比较，滑行只计一次。
- 触发条件：
  `rem_pred = rem_along - v_clamped * blind_elapsed_s`，
  当 `rem_pred <= v_clamped * coast_t + bias` 时置
  `b1_cut[0]=1`、输出归零，并打印独立
  `GLITCH BLIND CUT V ...` 行（含冻结 rem、预测 rem、
  钳制速度、age），与正常 `GLITCH CUT` 区分证据。
- 低速后备：估计速度为 0/不可用时，若冻结 rem 已在
  150 counts 内且 age>2，同样停驱等待真值；停短由
  settle 后既有 redrive 路径处理，不自动反向。
- age 上限关系：盲区保护在 age 3..14 评估；age 达到
  `GL_N_FAULT=15` 仍由 gate 触发 N_FAULT 整机 FAULT，
  保护不重置 age、不清 gate fault、不削弱 N_FAULT。
  NO_SYNC、终端口差 degraded、glitch 门规则不变。

### 3.2 Settle 冻结

`b1_cut` 分支中 `gl_age>2` 时输出保持 0，但 settle 计时
不累积、不重置，done/redrive/warn 判定全部等 age<=2。
这同时覆盖 I6（真 cut 后 coast 中 burst）：settle 只能在
burst 后用 gated 真位置判定，不得用冻结位置误判 still。
H/T 的 cut/settle 路径逐字不变（轴隔离 `i==0`）。

### 3.3 不变项

- 代码范围只改 `Core/Src/Actuator_Control.c`（及必要 `.h`）、
  `tools/` 测试、`docs/` spec/报告。
- H/T 参数与行为不变；V 正常 approach cap、coast/bias、
  巡航 duty、ramp 不变。
- TEMP glitch hook 保留；终端口差仍 TERMINAL WARN +
  degraded，不恢复 FAULT 锁存。

## 4. RED（改代码前）

离线重放 L2 捕获 I5（TF1592）与 I1–I4（TF1588/1589/1587/1590）：

- 现行逻辑复现 I5 burst 内无 cut、burst 后切点 rem=-78、
  落点 -126；I1–I4 burst 内无 cut。
- 候选 (i)：I5 应在 age>2 后、burst 结束前触发盲区切断，
  预测停点入容差量级；I1–I4 不得触发。
- 对照 (ii) 固定终端区停驱与 (iii) 盲区减速的触发时刻/
  占空比轨迹，说明不采用理由。
- 自然 1671 与平台 tick：age<=2 或冻结 rem>1000 时
  候选逻辑不动作；重放中单独计数。
RED 报告入 `docs/superpowers/measurements/`，脚本入 `tools/`。

## 5. 验证门

1. I5 板上复测（同注入条件）：落点入 V ±100、无 FAULT、
   burst 期间无 spurious done；WARN 若出现如实记录。
2. I5 过后回归 I3、I1、I2、I4；任一失败停步，不续 I6。
3. 全过后续 I6（coast 5 样本）、I7（9 样本）、I8（10 样本
   预期恢复）、I9（15 样本预期 N_FAULT FAULT），判据按
   done-latch plan L2 表与 I8 修订；I9 后安全恢复板状态。
4. 每案记录注入证据、burst 期间输出/gated/raw、切点 rem/v、
   FinishMotion/settle 误差、WARN/FAULT、BM 最大间隔、
   中继健康、TF 段号；自然 1671 单独标注。
5. 构建 `Debug/` 下 `make all` + 手动 objcopy，记录
   text/bss/SHA256，烧录冒烟。每个改动 commit（Refs #4）、
   push、读回远端 diff、issue #4 留言。
   `tools/__pycache__/` 不入仓。

## 6. 安全

空载；异常运动、STOP 后输出不消、段超时、过冲 >300
立即 `stop:1`。Geek panic/brownout/restart 或中继健康异常
停步。完成后停在 I10 前，请用户裁决 I10/I11 堵转方法及
degraded 后期望。
