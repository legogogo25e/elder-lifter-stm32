# T 落点修复 spec（2026-12-08）

- **Refs**：#4、#6
- **用户批准**：2026-12-08 17:50 HKT「立项修 T 落点」；
  17:57 HKT 纠正 T 速度原则（见 §2.1）：T 是最慢推杆，
  速度不按整体 speed% 比例减慢，而是追其它推杆达至同步。
- **范围**：只修 T 轴 approach/terminal cap 与 stall 判定；不改 V/H 控制参数或行为，不进入 I3/L2/L3/L4/Phase 4。
- **证据口径**：relay-first（AGENTS.md §10）；relay capture 全查解析，TF 每轮 rotate 备份、不拉 TF。

## 1. 已确诊机制

Panel preliminary（TF 段 1560，固件 `1520d876`，报告
`docs/superpowers/measurements/2026-12-08-terminal-degraded.md`）整轨完整跑完、
无 FAULT，但 T 多段落点远超 ±20 容差：目标 369 时实际只到 193–220，
终点目标 154 实际 216；共 7 条 `TERMINAL WARN T retry-exhausted ... stall`。

两个叠加机制：

1. **H/T 共用 approach cap 对 T 永远生效。** 现行代码
   `rem_along<700` 时 `cap=low+rem_along*0.03`，T `low=28`。
   T 全行程约 312 counts（75–369，硬停约 379），剩余距离最大约 183，
   cap 最高约 33.5。Panel 中 T 输出约 27–33.5，实际速度约 8–11 counts/s，
   低于规划 50% 档 35 counts/s。
2. **Stall 检测把 T 慢行误判为堵转。** 现行判定：duty 非零且 gated 位置
   每 100 ms tick 变化 ≤2 counts 记 still，连续 3 次触发 redrive；
   T 每 tick 约动 1 count，明明在动也被记 still，2 次 redrive budget
   约 0.6 s 耗尽后 degraded 切断驱动。典型驱动区间：
   up wp3 T186→192/0.70 s、up wp4 193→198/0.69 s、
   down wp3 218→219/0.69 s、终点 220→219/0.70 s。

目标 375 钳制到 369 不是主因（实际 193 与钳制目标差 176）；
取消终端口差 FAULT 锁存只是让整轨继续并暴露问题，不是根因。

## 2. 修复设计

### 2.1 T 速度规划原则（用户 2026-12-08 17:57 纠正）

- 整体 speed% 主要决定 V/H 节奏；T 不再用 20/35/60 counts/s
  随 speed% 比例缩放作为规划上限。
- T 规划上限改用标定的安全最大速度（正/反向可不同），与 speed% 无关；
  段时长 `T=max(Tv,Th,|Tdist|/Tmax_safe)`。只有 T 全力也追不上时
  才延长段时长。
- T 实际所需平均速度 `vt=|Tdist|/段时长`，占空比按标定 feedforward
  追这个 vt（可低于最大值以同步到达，不必提前到达等待）；
  终端 cap 只在接近目标时限速防过冲/撞 379 硬停。
- 低速档 T 只按同步所需降占空比，不按比例降规划上限；
  高速档 T 追赶至安全上限，追不上则段时长由 T 决定。
- 安全最大速度由标定实测，不假设现行 60 counts/s 就是上限。

### 2.2 T 单独 approach/terminal cap

- T 使用独立参数（方向可分开），只在接近目标的终端区限速；
  远离目标时允许标定巡航占空比。不得把 H 的 700-count zone 套到 T。
- Cap 随剩余距离单调减速、无等待；保留 anti-stiction floor，
  终端不得因 cap 过低而爬行到 stall 误判区。
- 参数由板上 T 正/反向占空比-速度与终端滑行标定决定（见 §3），
  以宏形式放在 `Actuator_Control.c`，标定 variant 用编译期覆盖，
  标注 TEMP 与还原方式（默认参数重建）。
- T 硬停约 379、代码上限 369：正向终端必须防过冲撞硬停；
  必要时按标定滑行量调整 T cut bias/coast，仍只改 T 路径。
- H cap 公式与参数逐字不变；V cut/coast 不动。

### 2.3 Stall 检测按轴参数化

- T 以窗口净位移/朝目标净进展判真堵转：窗口内净进展超过阈值即清零
  stall 计时，慢行不得误判、redrive budget 不得被慢行耗尽。
- 真堵转仍须在有界时间内 degraded 并记录 `TERMINAL WARN`；
  不恢复终端口差 FAULT 锁存。`NO_SYNC`/`N_FAULT` 保留整机 FAULT。
- V/H 现行 stall 行为不得回归：优先 T 分支隔离实现；
  若改共享 helper，须有静态/回放证据证明 V/H 判定不变或只按预期变化。
- 窗口/阈值由标定速度决定：阈值须低于 T 终端合法慢行速度对应的
  窗口净位移，又高于编码器噪声/陈旧读数抖动。

### 2.4 不变项

- 代码范围只改 `Core/Src/Actuator_Control.c`（及必要 `.h`）、
  `tools/` 测试、`docs/` spec/报告。
- TEMP glitch hook、SCORE、V cut/coast、H 参数不动。
- Overshoot/retry-exhausted 继续 `TERMINAL WARN` + degraded；
  不自动反向。

## 3. 标定计划

- 空载、中段安全区起步，避免反复撞 379 硬停。
- T 正/反向安全最大速度及占空比-速度关系：覆盖至安全上限的
  占空比范围，逐档记录速度、启动延迟；不假设 60 counts/s 为上限。
- 终端滑行：记录各速度档断电后滑行量与停稳位置，
  定 terminal cap 与 cut bias/coast。
- 每轮 TF rotate 备份、relay 健康检查；异常运动或 T 冲向硬停不停
  立即 `stop:1`。

## 4. 验证门

1. **RED（改代码前）**：离线重放 panel capture（TF 段 1560）复现
   T 驱动区间、cap 占空比、stall 误判时序；静态测试证明现行
   T cap/stall 问题。RED 后才改代码。
2. **Seg 验证**：T 目标至少覆盖 154/224/261/369 正反向到达
   （V/H 静止或安全位置），50% 为主，另查 30%/100% 代表档。
   门：T 落点入 ±20、无 T retry-exhausted 误判、无撞硬停、无 FAULT；
   且 30%/50%/100% 下 T 规划不再按比例降速（低速档只按同步所需
   降占空比，高速档追赶至安全上限，追不上段时长由 T 决定）。
   逐运行列表。
3. **Panel preliminary 整轨一次**：
   `(1878,6086,154)->(2042,0,224)->(3391,0,375)->(8022,0,375)->(13958,5403,261)`，
   50/50。报告完整跑完与否、V CV/jerk/pause/start delay、
   各锚点 V/H/T 误差、spread、全部 warning。
   Preliminary 不作验收 PASS；H 超容差如实记录，不在本批修 H。
4. 构建 `Debug/` 下 `make all` + 手动 objcopy，记录 text/bss/SHA，
   烧录冒烟。每个改动 commit（改动+依据+Refs #4, #6）、push、
   读回远端 diff、issue #4 留言（必要时 #6 同步）。
   `tools/__pycache__/` 不入仓。

## 5. 停步边界

完成后停步汇报，等用户决定 I3/L2 与 I10/I11。
Geek panic/brownout/restart 或中继健康异常停步汇报，不自行处理。
