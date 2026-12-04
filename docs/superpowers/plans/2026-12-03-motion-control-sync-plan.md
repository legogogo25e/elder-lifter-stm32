# Motion Control Sync Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 三轴经 `ActuatorSystem_SetTarget` 同步到达锚点（肉眼无先后）、入容差停稳不回摆，只改 `Actuator_Control.c/.h`。

**Architecture:** 主从轨迹——`CalculateSyncFactor` 做段规划（选主轴、含终端速度 v30 的梯形进度曲线、从轴参考、逐段前瞻），`UpdateActuator` 内位置 PI＋前馈表跟随参考；终端靠预测断电＋滑行模型落点与容差锁存。先 benchmark 当前同步情况作基线并实测三轴最大速度、占空比-速度表、v30 与滑行离散，再定参数，验收时与基线同口径对比。

**Tech Stack:** STM32F103CBT6 固件（C，Arm GNU 13.3.1，CubeIDE Debug makefile 构建）；muse-geek 调试器（SWD 烧录＋UART 日志）；GitHub 仓 legogogo25e/elder-lifter-stm32。

**Spec:** `docs/superpowers/specs/2026-12-03-motion-control-sync-spec.md`

## Global Constraints

- 只改 `Core/Src/Actuator_Control.c` 与 `Core/Inc/Actuator_Control.h`；其余源文件不动。
- 对外接口不变：`ActuatorSystem_SetTarget`、`ActuatorSystem_SetTarget_withoutInit`、`ActuatorSystem_ToggleTarget`、`ActuatorSystem_Stop`、`Actuator_Set_Total_Speed`、`Actuator_Reach_Look_Ahead_Distance`、`Actuator_Set_Look_Ahead_Distance`、`ActuatorSystem_GetState`、手动输出与调试接口签名不变。
- 容差不变：垂直 ±100、水平 ±30、倾斜 ±20 counts。
- 控制周期 10Hz、编码器约 6.7Hz/轴、`Motor.c` 占空比钳制 30%–95%、输出限幅器（±20/周期与位置限位）均按现状适应，不改。
- 调校与验收：空载；速度 30% / 50% / 100%；双向。
- 构建命令：`cd Debug && make all`（必须显式 `all`，裸 `make` 会跑 clean）。
- 文件名与提交信息用英文；代码注释沿用文件现有风格。

## Review Focus

- 全轴距离为零的段（已在目标）：应立即完成、无输出抖动——Task 3 的测试覆盖。
- 垂直距离为零、倾斜单独运动段：主轴改选倾斜，垂直保持静止——Task 1、5 覆盖。
- 100% 速度下倾斜轴跟随饱和：段时长由实测名义时间定，倾斜不应落后出肉眼可见——Task 5 覆盖。
- 运动中途 Stop 后再下新目标：段规划与锁存状态须干净重置——Task 3 覆盖。
- 目标超出位置限位：限幅器挡住后须由兜底结束运动，不挂死状态机——Task 3 覆盖。

---

### Task 0: Benchmark 当前同步基线＋实测三轴最大速度与滑行距离（决策门 G1）

**Files:**
- Modify: `Core/Src/Actuator_Control.c`（仅扩展 `Actuator_debug` 打印：tick、三轴位置、输出、误差；控制律不变）
- Create: `docs/superpowers/measurements/2026-12-03-baseline-sync-benchmark.md`（优化前同步基线）
- Create: `docs/superpowers/measurements/2026-12-03-axis-speed-measurement.md`（测量结果与估算）

**Interfaces:**
- Consumes: 现有固件 bin（67,940 B，sha256 `f6f00828…`）与 Geek SWD/UART 链路
- Produces: 基线指标表（到达时间差、最终误差、过冲量、停后反向位移、段时长，含原始日志索引）；`vmax_v / vmax_h / vmax_t`（counts/s，双向）、滑行模型 `coast_i(v)`、默认轨迹各段时长估算表（30/50/100%）

- [ ] **Step 1: 扩展调试打印并编译**

在 `ActuatorSystem_Update` 的 `Actuator_debug` 打印中加入 `HAL_GetTick()`、三轴 `current_position` 与 `prev_output`，一行一条。运行 `cd Debug && make all`，Expected: 编译通过，bin 生成。

- [ ] **Step 2: 验证 Geek 烧录 CBT6 并烧入**

Geek SWD 连接机器，确认识别 STM32F103、RDP 关；烧录 Step 1 的 bin 并读回校验。Expected: 烧录 verified，UART 115200 收到 `Actuator_debug` 打印行。

- [ ] **Step 3: Benchmark 当前同步情况（优化前基线）**

控制律保持原样（仅 Step 1 的打印扩展），空载跑与 Task 5 相同的矩阵：默认轨迹双向＋含水平轴锚点段，速度 30/50/100%，每组合 3 次。由日志逐运行计算：三轴到达时刻差、最终误差、过冲量、停后反向位移、段时长；按组合汇总中位与最大值，写入 `2026-12-03-baseline-sync-benchmark.md`，原始日志按运行编号归档并在文档中索引。Expected: 基线表齐全，后续 Task 2 初验与 Task 5 验收用同一口径与基线对比。

- [ ] **Step 4: 逐轴测最大速度**

空载，每轴单独下远端目标（其余轴距离 0）、速度 100%，双向各 3 次；由日志位置-时间稳态段斜率得 `vmax_i`。Expected: 每轴双向各 3 条曲线，中位值写入测量文档。

- [ ] **Step 5: 测滑行距离与停点离散**

每轴巡航中途 Stop，多档速度、双向，每组合 ≥20 次停稳，记录断电前速度、滑行距离与停点，拟合 `coast_i(v)` 并算停点离散 σ_i（判据 σ ≤ 容差/3）；断电后 2 秒回滑位移一并记录（重力轴 V、T 单独）。Expected: 滑行模型、σ 表与原始数据写入测量文档，终端策略分级据此定版。

- [ ] **Step 5b: 测占空比-速度表、v30 与相位锁定**

每轴双向 30–95% 共 7 点稳速，拟合 `v = k(d − d0)` 得前馈表与 v30；30% 单周期脉冲位移、离散与起动失败率各测 ≥20 次；恒速下记录每周期新样本标志序列验证 3 周期数据年龄表。Expected: 前馈表、v30、脉冲统计与相位锁定结论写入测量文档。

- [ ] **Step 6: 时长估算并报用户（G1）**

用实测值估算默认轨迹两段（倾斜段、垂直段）在 30/50/100% 下的时长与现固件对比，写入测量文档并报用户决定时长度取舍。Expected: 用户给出 G1 决定，记录在测量文档。

- [ ] **Step 7: Commit**

```bash
git add Core/Src/Actuator_Control.c docs/superpowers/measurements/2026-12-03-baseline-sync-benchmark.md docs/superpowers/measurements/2026-12-03-axis-speed-measurement.md
git commit -m "docs: baseline sync benchmark and axis speed measurements"
```

### Task 1: 段规划——主轴选择与梯形进度曲线（CalculateSyncFactor）

**Files:**
- Modify: `Core/Src/Actuator_Control.c`（`CalculateSyncFactor`、`Actuator` 结构体、`ActuatorSystem_Init` 中的 `max_speed`）
- Modify: `Core/Inc/Actuator_Control.h`（仅当需新增对外声明时；预期不改）

**Interfaces:**
- Consumes: Task 0 的 `vmax_i`、前馈表、v30 与 G1 时长决定
- Produces: 段状态 `seg_start_pos[3]`、`seg_dist[3]`、`seg_dir[3]`（int8）、`seg_master`、`seg_T`、`seg_s`、`seg_s_vel`；函数 `static void PlanSegment(void)` 由 `SetTarget` 与 `SetTarget_withoutInit` 共同调用（每段都按停稳规划，终端速度 v_e=v30）；逐段逐轴前瞻 `L_i=v_i²/(2d_i)+v_i·t_lat` 封顶 0.5·D_i 写入 `look_ahead_distance`

- [ ] **Step 1: 写曲线自检（主机侧）**

用 Python 复算梯形/三角形曲线：`s(0)=0`、`s(T)=1`、`s` 单调不减、终端速度等于 v30、重规划初速等于规划速度、短距离段走三角形分支。Expected: 断言全过后才写 C 代码。

- [ ] **Step 2: 实现 PlanSegment 与曲线推进**

`CalculateSyncFactor` 改为段规划：捕获起始位置、按含 v_s/v_e 的梯形/三角形公式算各轴最小段时长（巡航速度 κ=0.85×vmax×速度因子、加速度取实测 0.7 倍）、选主轴（并列垂直优先）、定 `T` 与曲线参数、逐轴算前瞻距离；重规划以规划状态为初值原子提交、方向反转轴先停稳再共同提交。`ActuatorSystem_Update` 每周期推进 `seg_s / seg_s_vel`。`max_speed` 换为 Task 0 实测值。Expected: 编译通过。

- [ ] **Step 3: 台架验证主轴选择**

日志核对：默认轨迹第一段（仅倾斜动）主轴=倾斜；第二段主轴=垂直；`seg_s` 单调 0→1。Expected: 三项均与日志一致。

- [ ] **Step 4: Commit**

```bash
git add Core/Src/Actuator_Control.c
git commit -m "feat: master-axis segment planning with trapezoid progress"
```

### Task 2: UpdateActuator 位置 PI＋前馈跟随参考

**Files:**
- Modify: `Core/Src/Actuator_Control.c`（`UpdateActuator`、`ActuatorSystem_Update` 去水平 1.8 倍、PID 初值）

**Interfaces:**
- Consumes: Task 1 的 `seg_s / seg_s_vel / seg_dist / seg_start_pos`
- Produces: 每轴 `ref_pos_i`、`ref_vel_i`、新样本时间戳与 3 周期差分速度 `vel_est_i`、前馈增益修正 `ff_trim_i`；`UpdateActuator(Actuator* actuator, float speed_factor)` 签名不变

- [ ] **Step 1: 实现位置 PI＋前馈表**

`err = ref_pos − pos`；`vel_cmd = clamp(ref_vel + kp×err + integral, ±κ·vmax×speed_factor)`（kp≈1.0–1.5/s；ki≈0.3–0.4/s²，仅占空比≥35%、未饱和、新样本周期积分，钳制 ±8% 速度量，终端冻结、变号清零）；占空比由 vel_cmd 经前馈表 `v=k(d−d0)` 反解；从轴 ref_vel<v30 时误差扩散脉冲输出；段末积分折入 `ff_trim`（钳制 ±10%、半步更新）；输出走现有 `Actuator_Set_Output`。删除水平轴 1.8 倍因子。Expected: 编译通过，无新增警告。

- [ ] **Step 2: 单轴跟随验证**

单轴段（其余轴距离 0）50% 速度跑双向，日志核对位置跟随 `ref_pos`、无持续振荡。Expected: 跟随误差峰值与稳态误差记录在案，振荡为零。

- [ ] **Step 3: 三轴同步初验**

默认轨迹 50% 速度跑一遍，日志算三轴进入容差时刻差。Expected: 时间差较 Task 0 基线（`2026-12-03-baseline-sync-benchmark.md` 同组合数值）明显缩小，数值记录。

- [ ] **Step 4: Commit**

```bash
git add Core/Src/Actuator_Control.c
git commit -m "feat: cascaded PID tracking master progress in UpdateActuator"
```

### Task 3: 制动、到达锁存与完成条件

**Files:**
- Modify: `Core/Src/Actuator_Control.c`（`IsTargetReached` 重写、`UpdateActuator` 滑行守卫、`ActuatorSystem_Stop` 清状态）

**Interfaces:**
- Consumes: Task 0 的 `coast_i(v)`、σ_i、v30 与终端分级，Task 1 的 `seg_dir`
- Produces: 每轴 `settled` 标志与 `t_cut/t_stop/t_enter`；`IsTargetReached` 新语义：三轴全锁存或兜底（全输出 0 持续 10 周期）返回 1

- [ ] **Step 1: 实现预测断电、短侧修正与锁存**

外推位置（位置＋vel_est×数据年龄）加滑行模型到达瞄准点（目标−dir×max(0,3σ−容差)）时，经 `SetActuatorSpeed` 直达电机输出断电（绕过限幅器）；停稳判定为编码器值连续 ≥2 个轮询周期不变；停在容差外接近侧允许 ≤2 次同向微调脉冲（待用户 D1 确认，未确认前以开关关闭）；停稳且入容差则锁存、输出保持 0；过冲超容差立即停并锁存、日志标过冲量；堵转保护（占空比≥30% 而位置 N 周期不变则断电记事件）。Expected: 编译通过。

- [ ] **Step 2: 重写 IsTargetReached 与 Stop 清理**

到达判断改用 `seg_dir` 符号逻辑；完成条件为三轴锁存或兜底；`Stop` 清段状态与锁存。Expected: 编译通过。

- [ ] **Step 3: 边界用例台架验证**

逐项跑并核对日志：全轴零距离段立即完成；中途 Stop 后新目标正常运动；目标超限位时兜底结束不挂死；中间锚点不停顿衔接、最后锚点停稳。Expected: 四项均符合 spec §3.3/§3.4。

- [ ] **Step 4: Commit**

```bash
git add Core/Src/Actuator_Control.c
git commit -m "feat: coast braking and arrival latch for no-rebound stop"
```

### Task 4: 日志分析与增益整定

**Files:**
- Create: `tools/analyze_motion_log.py`（仓库外工具亦可，默认放仓库 `tools/`，不进固件构建）
- Modify: `Core/Src/Actuator_Control.c`（仅增益与阈值常数）

**Interfaces:**
- Consumes: Geek UART 日志文件（Task 0 的打印格式）
- Produces: 每运行指标表：`t_stop` 差、最终误差、过冲量、停后反向位移、修正次数、迟到重规划事件、中间锚点穿越与规划速度下限比、主轴速度曲线单调性

- [ ] **Step 1: 写分析脚本并用 Task 2/3 日志验证**

脚本解析打印行，输出指标表。Expected: 对已知日志算出的时间差与人工核对一致。

- [ ] **Step 2: 整定循环**

按指标调 `kp / ki / 前馈表 / 瞄准偏置 / 停稳判定`：过冲大先加断电提前量，时间差大先查从轴前馈精度与段间修正收敛，主轴抖先查规划曲线参数。每轮改一类参数、重跑默认轨迹 50%。Expected: 50% 档指标达 spec §5。

- [ ] **Step 3: Commit**

```bash
git add Core/Src/Actuator_Control.c tools/analyze_motion_log.py
git commit -m "feat: tune PID gains and braking from motion logs"
```

### Task 5: 验收矩阵与交付

**Files:**
- Create: `docs/superpowers/measurements/2026-12-03-motion-acceptance.md`
- Modify: `README.md`（记录运动控制变更与实测参数）

**Interfaces:**
- Consumes: Task 4 的分析脚本与整定后固件
- Produces: 验收报告（每组合 3 次的指标表与结论）

- [ ] **Step 1: 跑验收矩阵**

默认轨迹双向＋含水平轴锚点段，速度 30/50/100%，每组合 3 次，空载。Expected: 全部运行日志齐全。

- [ ] **Step 2: 判定与报告**

逐项按 spec §5 判定（`t_stop` 差 ≤500ms 且肉眼无先后、最终误差入容差、过冲不超容差、反向输出计数为 0、中间锚点穿越门、主轴曲线单调），修正运行单独标记，并与 Task 0 基线同组合逐项对比（时间差、过冲、回摆、段时长的变化量）。Expected: 报告给出每组合结论与基线对比表；未达标项回 Task 4 继续整定。

- [ ] **Step 3: 用户肉眼确认**

用户现场看一遍默认轨迹三档速度，确认无先后、无回摆。Expected: 用户确认或指出问题轴。

- [ ] **Step 4: Commit 并推送**

```bash
git add -A
git commit -m "docs: motion control acceptance results"
git push
```

Expected: 远端读回核对文件齐全；向用户交付验收结论与 bin。
