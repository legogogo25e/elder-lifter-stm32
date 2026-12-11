# 速度 PI 并联型 H 轴整定 ladder 报告（2026-12-11）

日期：2026-12-11（HKT）｜固件 SHA-256：`35fedca2dc82b009c0d41d4e54a42e03d615cce1cce5cf325cc4f9a80fc0ca08`（103,184 B，未改代码、未烧录）
Spec：`docs/superpowers/specs/2026-12-11-velocity-pid-spec.md` §12（定案＋ladder 预注册，commit `f40485c`，Refs #4）；plan §9
逐腿数据：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/velocity-pi-parallel-ladder-2026-12-11/legs.csv`（16 腿）＋ `captures/*.log`（中继捕获）＋ `*-result.json`／`*-hostscore.json`
计分口径：host 计分权威（`tools/panel_score.py` 于中继捕获重建，BM 缺口／SCORE 交叉核对），板端 SCORE 参考；home 段不计入计分腿（与既有口径一致）。

## 结论（一句话）

**Ladder 停在 Kp-1 档（Kp_v=0.008）：16 腿 V 平滑门全过、落点全入容差，但 B2 批 chi home 段出现 1 次 `TERMINAL WARN H overshoot rem=31`，按预注册 kill 规则（FAULT／WARN 即停）停步，Kp_v=0.016 与 Ki_v=0.012 未跑；主判据 Chi50 上行 spread 中位 A 臂（0.004）459 ms、B 臂（0.008）607 ms，未证明过 500 ms 门，也未见 Kp 上调的收益证据。**

- **工作形式定案已写入 spec §12／plan §9 并先行 commit＋push＋远端逐字节 diff 核对**（`f40485c`）：并联型为工作形式，标准型保留可切换，取代两形式对比报告的待裁决状态。
- **停步原因不是 V 平滑**：16 腿 V 延迟最大 400 ms、CV 最大 0.064、jerk 最大 308 counts/s²、停顿全 0；停稳落点三轴全入容差（V±100／H±30／T±20）。WARN 发生在不计分 home 段（chi 回位，H 停在误差 31 counts，容差 ±30 外 1 count），但规则写明 WARN 即停，不以「home 段不计分」为由继续，等用户裁决。
- **Kp 0.004→0.008 无可测收益**：Chi50 上行 spread A 400／517、B 509／705 ms；panel 下行 A 605／605、B 601／701 ms；Chi50 下行 A 548／548、B 546／304 ms。差在腿间散布内，方向不一致，不宣称改善或恶化。H 在 Chi50 上行仍是最晚停稳轴之一（settle 相对时刻见 legs.csv），与既有结论一致（T／H 系统偏移未被 H PI 增益翻倍消除）。

## 1. 开工核实

- Geek `homelink-6dec20` 在线；中继 session 开（`relay.config` session=open，idle 600 s），未需带 token 重开；静止 V=0、H=4597、T=123，输出全 0，无 FAULT／WARN；`pi_form 0`、`Kp_v=Ki_v=0.000`、`Kp_ISA=0.000`、`Ti=0.000`、`pi_en` mask 2（V 关 H 开 T 关）、`voltage_scale=1.000`，与上一轮收尾中性状态一致。TF 段当时 2176，rotate 后 2177 开跑；运行中自进至 2179（备份链，未拉 TF 全量）。
- 中继健康：开工 `dropped_records=0`、`queue_overflow_dropped=68`；收尾同值（0／68），0 重启／panic。每批 BM 最大缺口：A1 165、B1 165、A2 230、B2 207 ms；A2／B2 的 >200 ms 缺口均定位在静止段（A2：panel 上行停稳后、输出全 0 时的 BMS 打印间隙；B2：chi home 停稳后静止），host 计分 `motion_gaps_gt200` 四批皆空、SCORE 每腿齐全，故不按断流重跑；缺口位置已逐批核对并记录于此。
- 冻结门（AGENTS.md §3）：V 启动延迟 ≤500 ms、停顿 0、CV ≤0.15、jerk ≤950、落点 V±100／H±30／T±20、spread 主判据 Chi50 上行中位（≤500 ms 门），panel 并列报告。电压全程 49.75→49.67 V（单一电压档，被动记录；`voltage_scale` 全程 1.0）。

## 2. 执行（Kp-1 档，ABAB 交错）

每批 panel 上／下＋Chi50 上／下共 4 腿；配置命令逐条验回显（`piform:0`、`kpv:`、`kiv:0`、`pien:2`、`vscale:1.0`），`pid:1` 复核。A 臂 Kp_v=0.004、Ki_v=0；B 臂 Kp_v=0.008、Ki_v=0。

### A1（Kp_v=0.004，BMS 49.75 V，BM 缺口 ≤165 ms）

| 腿 | SCORE seg | V 延迟 ms | V CV | V jerk | 停顿 | spread ms | err V/H/T | fin_err V/H/T |
|---|---|---|---|---|---|---|---|---|
| panel 上行 | 56 | 272 | 0.026 | 120 | 0 | 1000 | 25/-7/4 | 25/-7/3 |
| panel 下行 | 57 | 385 | 0.051 | 187 | 0 | 605 | 11/-8/3 | 9/-8/2 |
| Chi50 上行 | 59 | 400 | 0.015 | 75 | 0 | 400 | 6/-23/-10 | 6/-23/-8 |
| Chi50 下行 | 60 | 289 | 0.062 | 151 | 0 | 548 | -89/3/-5 | -89/4/-7 |

### B1（Kp_v=0.008，BMS 49.70 V，BM 缺口 ≤165 ms）

| 腿 | SCORE seg | V 延迟 ms | V CV | V jerk | 停顿 | spread ms | err V/H/T | fin_err V/H/T |
|---|---|---|---|---|---|---|---|---|
| panel 上行 | 62 | 272 | 0.029 | 143 | 0 | 11265 | 19/6/3 | 19/6/5 |
| panel 下行 | 63 | 286 | 0.053 | 202 | 0 | 601 | 30/9/-2 | 30/9/-3 |
| Chi50 上行 | 65 | 300 | 0.015 | 55 | 0 | 509 | 2/-23/-8 | 2/-23/-6 |
| Chi50 下行 | 66 | 289 | 0.062 | 135 | 0 | 546 | -89/5/-5 | -89/5/-7 |

注：B1 panel 上行 spread 11265 ms 为 T 轴小距离段（计划 101 counts）提前停稳的真实停稳差（T 相对停稳 4578 ms，V／H 约 15242／15843 ms；捕获 BM 逐行核对 T 在段初约 4.6 s 已到 264 counts），不是量测伪影；panel spread 并列报告、不作主判据，单腿不宣称恶化。host／SCORE jerk 一处小分歧（Chi50 上行 SCORE 46 vs host 55，已知估计器分歧口径，host 为准）。

### A2（Kp_v=0.004，BMS 49.69 V，BM 缺口 230 ms 在静止段）

| 腿 | SCORE seg | V 延迟 ms | V CV | V jerk | 停顿 | spread ms | err V/H/T | fin_err V/H/T |
|---|---|---|---|---|---|---|---|---|
| panel 上行 | 68 | 272 | 0.028 | 205 | 0 | 895 | 3/-14/6 | 3/-14/5 |
| panel 下行 | 69 | 285 | 0.057 | 308 | 0 | 605 | 55/8/4 | 55/8/3 |
| Chi50 上行 | 71 | 399 | 0.012 | 72 | 0 | 517 | 7/-23/-6 | 6/-23/-5 |
| Chi50 下行 | 72 | 290 | 0.063 | 134 | 0 | 548 | -89/4/-3 | -89/4/-4 |

### B2（Kp_v=0.008，BMS 49.67 V，BM 缺口 207 ms 在静止段；chi home 段 1 次 TERMINAL WARN）

| 腿 | SCORE seg | V 延迟 ms | V CV | V jerk | 停顿 | spread ms | err V/H/T | fin_err V/H/T |
|---|---|---|---|---|---|---|---|---|
| panel 上行 | 74 | 272 | 0.028 | 121 | 0 | 1000 | 11/-5/7 | 11/-5/6 |
| panel 下行 | 75 | 286 | 0.052 | 197 | 0 | 701 | 59/10/1 | 58/10/0 |
| Chi50 上行 | 77 | 400 | 0.015 | 64 | 0 | 705 | 9/-23/1 | 9/-23/3 |
| Chi50 下行 | 78 | 290 | 0.064 | 134 | 0 | 304 | -89/-9/-3 | -89/-9/-4 |

WARN 证据（`captures/kp1-b2-kp0008.log`）：chi home 段目标 89／4594／128，BM tick 2030295 时 H=4563（误差 31）、输出全 0，随后 `TERMINAL WARN H overshoot rem=31 tick=2030395 settle`，FinishMotion hor=4563。该段为回位 home 段、不计入上表计分腿，但按 kill 规则停步。Chi50 下行 V err 全程 -89 为已知系统性贴边（spec §6），两臂无异。

## 3. 判定

| 项 | 结果 |
|---|---|
| V 平滑 kill | 未触发：16 腿延迟 ≤400 ms、CV ≤0.064、jerk ≤308、停顿全 0 |
| 落点 | 16 腿停稳 err 三轴全入容差 |
| FAULT／WARN kill | **触发**：B2 chi home 段 1 次 TERMINAL WARN（H rem=31）→ 停该档及后续，Kp-2／Ki-1 未跑 |
| 主判据 Chi50 上行 spread 中位 | A（0.004）459 ms／B（0.008）607 ms（各 2 腿）；B 未过 500 ms 门，A 中位过门但单腿 400／517 不构成证明 |
| panel spread（并列） | 上行 A 1000／895、B 11265／1000 ms；下行 A 605／605、B 601／701 ms |
| Kp 上调收益 | 无可测收益证据；差在散布内 |

## 4. 未测／抽查声明

- **抽查**：BM 行按常规轮次抽查（配置回显、SCORE 16 行全列、缺口位置、WARN 上下文、B1 T 提前停稳逐行核对）；host 计分全批计算。理由：除 WARN 与 B1 spread 异常已定向全查外，无 mismatch 需全查（AGENTS.md §9.8）。host／SCORE jerk 两处小分歧（B1、A2 Chi50 上行）按已知估计器分歧记录，host 为准。
- **未测**：Kp_v=0.016、Ki_v=0.012（kill 停步，未跑）；TF 全量拉取未做（§10，拉取前先问用户；TF 段 2177–2179 为备份链）；H 巡航收敛 host 分析未做；L4／final test／带载未跑；V 轴 PI 未开、T PI 保持关。

## 5. 板上最终状态

停步后已置中性并回读确认：静止 V=0、H=4585、T=124，输出全 0，无 FAULT／WARN；固件 `35fedca2…`（未改代码）；`pi_form 0`（并联）、`Kp_v=Ki_v=0.000`、`Kp_ISA=0.000`、`Ti=0.000`、`pi_en` mask 2、`voltage_scale=1.000`（均为 RAM 值，重启回默认）；BMS 约 49.67 V、78% SOC；TF 段 2179 记录中；中继 session 开；未关机。

## 6. 需裁决事项

1. **WARN 后是否续跑 ladder**：WARN 在不计分 home 段、H 误差仅超容差 1 count；是按原规则就此停（Kp 停在 0.008 已测档），还是批准续跑 Kp_v=0.016→Ki_v=0.012（并明确 home 段 WARN 的处置口径）？
2. **Kp 上调无收益的下一步**：0.004→0.008 主判据中位不降反升（散布内）；是否先做 H 巡航收敛分析（H PI 是否有 authority）再决定是否继续加增益，还是直接以 Ki 为主线？
