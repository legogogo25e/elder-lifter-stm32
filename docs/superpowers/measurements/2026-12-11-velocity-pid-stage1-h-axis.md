# Stage 1 测量报告：H 轴速度 PI 整定（Kp=0.004 止步于 V 平滑 kill）

日期：2026-12-11（HKT）｜固件 SHA-256：`7a95c667cbb1d20b6dc58c43c589b3a4d0c38cf1ab28c4c3de1651760709346e`（102,168 B，`Kp_v=0.004`、`Ki_v=0.0`、`pi_en` mask 2、H 开／V／T 关、`voltage_scale=1.0`）
报告路径：`docs/superpowers/measurements/2026-12-11-velocity-pid-stage1-h-axis.md`
逐腿原始数据：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/velocity-pid-stage0/stage1_legs.csv`（7 行）
板上捕获与分析：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/velocity-pid-stage1/captures/`（`base-*`、`kp0-*`、`kp0004-*`、`verify-*`、`set-kp0004.log`、`final-state.log`）与 `analysis-*.json`
辨识工具：仓库 `tools/test_velocity_pi_enable.py`（20/20 通过，全量 host 套件 227/227 通过）

## 结论（一句话）

**H 轴 PI 未能证明改善、亦未过门：Kp=0.004 时 H 仍为最晚停稳轴、巡航速度与 duty 波动与基线无异；整定在第一步即因 V 平滑 kill 停止——Kp=0.004 Chi50 重跑腿上行 V 启动延迟 601 ms（>500 ms 门）且 jerk 1427（>950 门），已按 kill 规则停步，未上调至 0.008，未引入 Ki；当前板上固件保持为 `7a95c667…`（Kp=0.004 存于 RAM，重启后回 0.0），等候裁决。**

- **分轴使能已落地并验证**：`pi_en` 默认 mask 2（V 关、H 开、T 关），命令 `pien:<mask>`／`pien?`／`pid:1`；V／T 使能关时其 PI 输出恒为 0，0.0 增益基线行为与旧固件一致。
- **切断期 `prev_out` 残留已复核并修复**：切断期间 PI 不被调用、`prev_out` 保持切断前值的问题属实（读代码确认）；本次改动在切断块与 done-redrive 路径置 `prev_out` 为 0（积分器保持），host 测试覆盖，Kp=0 对照腿未见异常。
- **H 收敛未证实**：Chi50 上行腿 H 巡航中位速度（-748.3 → -740.0 → -738.8／-736.7 counts/s）、巡航 duty 标准差（19.9 → 19.96 → 19.85／20.31 duty）、H 停稳时刻（6296 → 6296 → 6200／6300 tick）三臂均无变化；H 在全部 7 条腿中均为最晚停稳轴。Kp=0.004 的理论修正量仅约 0.1–0.4 duty，低于 H duty 锯齿（±3 duty）与 `v_est` ±50% 振荡的噪声本底。
- **主端点（Chi50 上行 spread）无改善可言**：基线 309 ms → Kp=0 时 508 ms → Kp=0.004 时 514／513 ms（各 n=1，单腿噪声主导，不 claim 改善或恶化；基线 309 ms 本身为偏好的单腿值）。
- **Kill 触发经过 host 交叉核对**：重跑腿上行 V 延迟板端 601 ms／host 601 ms、jerk 板端 1427／host 1437、CV 0.121／0.122，V 前 6 个 tick 位置恒为 0、随后 0→81→164→289 counts 跳变，属真实的起步粘滞后脱粘突发，非量测伪影。
- **Kill 归因（推论，非定论）**：V 轴 PI 全程关闭（`pi_en` V=0，板上核实），H 的 PI 权限在 Kp=0.004 时仅约 0.1–0.4 duty，且同增益的首跑腿干净（延迟 399 ms、jerk 139），而同类 600 ms V 延迟尾事件在旧固件 L4（Chi50-2 上行 600 ms）与 Stage 0 warm-up 腿（501 ms）已有先例；综合判断为起步粘滞散布的尾事件、而非 PI 致因——但按 kill 规则任一出现即停，不以此推论继续整定，留待裁决。

## 1. 条件与基线

- 板子：Geek `homelink-6dec20` 在线；中继会话开着；中继桥进程监听 127.0.0.1:3333/3335（pid 2093，自 05:35 运行）；TF logger 运行中。
- 开工前核实（15:04，中继探针）：`pid:1` 打印 `Kp_v=0.000, Ki_v=0.000`，`voltage_scale=1.000`；BM 静止坐标 V=0、H=4586、T=124（任务书所记 T=125，相差 1 count，为编码器读数抖动），输出全 0，无 FAULT/WARN；板上固件 bin 与 SHA-256 `1a90d9ed…` 一致（任务书给定的基线固件）。**直接 flash 回读未测**（会干扰 live 中继／SWD 会话，故未做；与 Stage 0 同口径）。
- 中继健康：每批 BM 缺口最大值 156–162 ms（≤200 ms 门），0 FAULT；TF `queue_overflow_dropped` 累计 68，开工前与收尾时同值（Stage 1 期间无新增）；`dropped_records` 0。唯一例外见 §4（Kp=0.004 Chi50 首跑腿 301 ms 缺口，已按 §10 重跑）。
- 电池：BMS 打印值 50.12 V、0.00 A、79% SOC（15:10 空闲等待捕获所得；各腿捕获内无 BMS 行，故 CSV 记 `~nearest`，与 Stage 0 同口径）。电压全日仍在单一 50–51 V 档，Stage 1 电压前馈继续冻结为 1.0（数据集未够，见 Stage 0 §6）。
- 冻结门（AGENTS.md §3）：V 启动延迟 ≤500 ms、停顿 0、CV ≤0.15、jerk ≤950、落点 V±100／H±30／T±20、spread ≤500 ms；V 平滑第一位。

## 2. 改动：分轴使能与切断期 prev_out 复位（TDD RED→GREEN）

### 2.1 设计决定（读代码后定）

- **分轴使能，不拆分增益**：共用一对 `Kp_v`／`Ki_v` 保留，新增 `cc_vel_pi_en[3]`，默认 `{0,1,0}`（V 关、H 开、T 关），即 mask 2（bit0 V、bit1 H、bit2 T）。默认即 Stage 1 批准的配置；增益为 0 时使能状态行为上无影响，故默认安全、重启后无需命令即可恢复。
- **命令**（沿用既有风格）：`pien:<mask>` 写（setter 钳制 0–7，`Extract_Keyword` 的 `atof` 解析，`pien:0` 可写）、`pien?` 读（打印 `pi_en V=0 H=1 T=0 (mask=2)`）、`pid:1` 打印含 `pi_en` 行。`Show_PID()` 本体位于 `Actuator_Control.c` 的 CRLF 区，故 `pi_en` 行印在 `Debug_Serial.c` 的 `pid:` 处理分支内，不动 CRLF 行。
- **使能关的语义**：该轴 PI 输出恒为 0，积分器保持（不清零），`prev_out` 置 0，日后重开时从 0 slew。
- **T 位即使打开仍恒为 0**：`if(i==2) return 0.0f` 保留（T 无窗口速度估计，§2.1 禁 `b1_vel` 入环），直至 Stage 2 估计器落地。

### 2.2 切断期 prev_out 路径复核（任务点 ②，读代码确认属实）

- **确认的行为**：`b1_cut[i]` 置位时，`b1_axis_duty` 在切断块内提前 `return 0`，根本到不了 `cc_vel_pi_output()` 调用点（约 1874 行）；`pi_frozen` 中的 `b1_cut[i]` 项因此在该路径上是死代码。`cc_vel_pi_prev[i]` 在整个切断期间保持切断前值，首个 redrive tick 从该值 slew。零增益时亦然：u=0 经 slew 后首 tick 输出为 `prev-1`（如 prev=6 则输出 5），即切断后数 tick 内存在无指令来源的衰减 phantom trim。
- **修复**：新增 `cc_vel_pi_cut_reset(i)`（`prev_out` → 0，积分器保持，与 frozen 分支同语义），在切断块顶与 done 轴 redrive fall-through 处调用。done 轴路径同理：done 期间 PI 不被调用，redrive 当 tick 即恢复 PI 计算，故亦须复位。
- **测试**：`tools/test_velocity_pi_enable.py`——模型测试覆盖使能开关、切断／done-redrive 后积分器保持且首 tick 从 0 slew（Kp=0.05／Ki=0.5／e_v=10 的非饱和工况，4 tick 后 prev=2.5、int=2.0）；源码测试覆盖 `cc_vel_pi_en` 默认值、mask 存取器声明与定义、PI 函数使能检查、切断块与 done-redrive 的复位调用、`pien:`／`pien?` 命令、`pid:1` 含 `pi_en`、T 轴仍恒 0、无死代码 PID 复活。RED 时 9 项源码测试失败；改动后 20/20 通过，全量 host 套件 227/227 通过。

### 2.3 改动清单（只动 `Actuator_Control.c`／`.h`、`Debug_Serial.c`）

| 文件 | 改动 |
|---|---|
| `Core/Src/Actuator_Control.c` | 新增 `cc_vel_pi_en[3]={0,1,0}` 与 `Actuator_Get/Set_Vel_PI_En_Mask`；`cc_vel_pi_output` 首行使能门；新增 `cc_vel_pi_cut_reset`，切断块顶与 done-redrive 调用；更新共用增益注释中“须先决定”一句为已决定 |
| `Core/Inc/Actuator_Control.h` | 声明 mask 存取器（CRLF 行尾保留，新行同为 CRLF） |
| `Core/Src/Debug_Serial.c` | 新增 `pien?`／`pien:` 命令；`pid:` 分支追加 `pi_en` 打印 |
| `tools/test_velocity_pi_enable.py` | 新增（20 测试） |

行尾核对：`Actuator_Control.c` CR 行数改动前后同为 668（改动区为 LF）；`Actuator_Control.h` 43→49（新增 6 行 CRLF）；`Debug_Serial.c` 0。

## 3. 编译与烧录

- 构建：Arm GNU Toolchain 13.3.1（`~/workspace/toolchains/arm-gnu-13.3/bin`），`Debug/` 下 `make all`（2–3 秒），手动 `arm-none-eabi-objcopy -O binary` 生成 `.bin`。
- 新固件：SHA-256 `7a95c667cbb1d20b6dc58c43c589b3a4d0c38cf1ab28c4c3de1651760709346e`，102,168 B（基线 101,508 B，+660 B）。bin 副本存于 `hidden_files/velocity-pid-stage1/Elder_Lifter_STM32-stage1-h-pi.bin`（SHA 一致）。
- 烧录：`swd.connect`（profile_ok，flash 128 KB）→ `stm32.flash_file` 首次报 staging-buffer 分配失败，按任务指引先 `flash_begin`（sha256＋total_size 102168）清 staging 再试；第二次调用 30 秒超时（属正常），轮询 `stm32.flash_status` 至 stage=done（51084/51084）→ `swd.disconnect` → 重发 `debug:1` 与 `actuator_debug:1`。
- 烧后核对（中继探针）：`Kp_v=0.000, Ki_v=0.000`，`pi_en V=0 H=1 T=0 (mask=2)`，`voltage_scale=1.000`；静止坐标 V=0、H=4593、T=124，输出 0，无 FAULT/WARN。

## 4. 整定步进与每步判据

步长按 plan §2.2（单参数步进，×2 档）；Ki 保持 0.0 直至 Kp 稳定后再引入。**H 的 `v_est` 窗口未加长**：先不改窗口跑基线整定，Kp=0.004 未见窗口所致的异常模式（H duty 波动与基线同级），无数据支持改窗口，故不改。

| 步 | 增益（Kp／Ki／使能） | 判据 | 结果 | 决定 |
|---|---|---|---|---|
| 0 | 0.000／0.000／mask 2（新固件） | 与旧固件基线同级、无恶化 | panel＋Chi50 各 n=1 全过 V 平滑门（见 §5），0 FAULT/WARN | 进入 Kp 步进 |
| 1 | **0.004**／0.000／mask 2（MO 下限，Stage 0 重算 H Kp≈0.004–0.017） | V 平滑无恶化、落点入容差、H 向规划速度收敛、无振荡 | panel＋Chi50 各 n=1：V 平滑门全过（r1）；Chi50 首跑腿 BM 缺口 301 ms，按 §10 重跑 | 重跑 Chi50 |
| 1r | 0.004／0.000／mask 2（重跑） | 同上 | **上行腿 V 延迟 601 ms、jerk 1427，双双超门**（host 交叉核对一致，见 §6） | **Kill：立即停止整定** |
| 2（未跑） | 0.008 | — | 未跑 | — |
| 3（未跑） | 0.016 | — | 未跑 | — |
| 4（未跑） | Ki=0.011–0.014 首次引入 | — | 未跑（Kp 未稳） | — |

## 5. 每批运行数据列表（板端 SCORE 为主，host 交叉核对）

口径：SCORE 行为板端打印（`v_cv` 为 ×1000 的 CV 值，下表已换算；`err` 为停稳误差，`fin_err` 为 FinishMotion 读数误差；落点按冻结 oracle 以停稳位置（`err`）计分，`fin_err` 并列报告）。每腿 home＋stand＋finish 全 true、1 次尝试。0 FAULT 全程；0 TERMINAL WARN 全程（r1／r2 亦然）。中继 BM 缺口除注明外最大值 156–162 ms（≤200 ms 门）。

### 5.1 基线臂：旧固件 `1a90d9ed…`（Kp=Ki=0），TF 2154

| 腿 | SCORE seg | V 延迟 ms | V CV | V jerk | 停顿 | spread ms | 落点 err V/H/T | 落点 fin_err V/H/T |
|---|---|---|---|---|---|---|---|---|
| panel 上行 | 49 | 274 | 0.029 | 194 | 0 | 800 | 19/3/2 | 18/3/0 |
| panel 下行 | 50 | 286 | 0.055 | 297 | 0 | 504 | 55/2/-1 | 55/2/-2 |
| Chi50 上行 | 52 | 299 | 0.017 | 69 | 0 | 309 | 45/-23/-10 | 45/-23/-8 |
| Chi50 下行 | 53 | 391 | 0.065 | 242 | 0 | 547 | -89/-1/-3 | -89/-1/-4 |

### 5.2 Kp=0 确认臂：新固件 `7a95c667…`（Kp=Ki=0，mask 2），TF 2155

| 腿 | SCORE seg | V 延迟 ms | V CV | V jerk | 停顿 | spread ms | 落点 err V/H/T | 落点 fin_err V/H/T |
|---|---|---|---|---|---|---|---|---|
| panel 上行 | 2 | 273 | 0.029 | 204 | 0 | 604 | 10/1/0 | 10/2/-1 |
| panel 下行 | 3 | 387 | 0.052 | 284 | 0 | 599 | 12/1/2 | 10/2/0 |
| Chi50 上行 | 5 | 300 | 0.017 | 70 | 0 | 508 | 5/-23/-6 | 4/-23/-5 |
| Chi50 下行 | 6 | 290 | 0.060 | 124 | 0 | 542 | -89/1/-6 | -89/2/-7 |

结论：使能＋切断复位改动在零增益下未破坏 V 平滑（全部在门内），与旧固件同级；单腿 spread 差异（panel 上行 800→604、Chi50 上行 309→508）方向不一，属单腿噪声，不 claim 改善或恶化。

### 5.3 Kp=0.004 臂：新固件 `7a95c667…`（Kp=0.004，Ki=0，mask 2），TF 2155／2156

| 腿 | SCORE seg | V 延迟 ms | V CV | V jerk | 停顿 | spread ms | 落点 err V/H/T | 落点 fin_err V/H/T |
|---|---|---|---|---|---|---|---|---|
| panel 上行 | 8 | 271 | 0.031 | 210 | 0 | 695 | 16/-10/8 | 16/-10/7 |
| panel 下行 | 9 | 386 | 0.051 | 253 | 0 | 695 | 2/1/7 | 0/1/6 |
| Chi50 上行 r1 | 11 | 399 | 0.021 | 139 | 0 | 514 | 17/-22/-6 | **17/94/-5** |
| Chi50 下行 r1 | 12 | 391 | 0.086 | 682 | 0 | 445 | -89/-6/0 | -89/-4/-1 |
| Chi50 上行 r2（重跑） | 14 | **601** | 0.121 | **1427** | 0 | 513 | 3/-23/-4 | 3/57/-2 |
| Chi50 下行 r2 | 15 | 291 | 0.062 | 126 | 0 | 448 | -89/-5/-2 | -89/-4/-4 |

- r1 Chi50 捕获 BM 缺口 301 ms（ticks 190947→191248，位于计分腿之前的 home 定位腿内），按 AGENTS.md §10 重跑；r1 的计分腿 SCORE 本身完整，但该臂以 r2 为准，r1 数据保留作参考（见 §6 fin_err 异常的双样本证据）。
- r2 上行腿为 kill 腿：V 延迟 601 ms（>500）、jerk 1427（>950）、CV 0.121（门内）、停顿 0。host 交叉核对：V 延迟 601 ms、jerk 1437、CV 0.122，一致。
- 落点（停稳口径 `err`）：全部 6 腿三轴入容差；Chi50 下行 V -89 贴近 V ±100 边（基线臂同为 -89，属已知 Chi 下行系统性贴边，spec §6）。

### 5.4 H 收敛证据（首要验收指标，Chi50 上行腿为 H 主探针）

| 臂 | H 巡航中位 counts/s（host 窗口速度） | H 巡航 duty 标准差（BM out，巡航段） | H 停稳 tick（Chi50 上行） | H 是否最晚停稳 |
|---|---|---|---|---|
| 基线 | -748.3 | 19.90 | 6296（V 5987／T 6087） | 是 |
| Kp=0 | -740.0 | 19.96 | 6296（V 5788／T 6296） | 是 |
| Kp=0.004 r1 | -738.8 | 19.85 | 6200（V 5686／T 5686） | 是 |
| Kp=0.004 r2 | -736.7 | 20.31 | 6300（V 5987／T 5787） | 是 |

panel 上行腿 H 停稳 tick：基线 15771、Kp=0 时 15776、Kp=0.004 时 15471，H 亦均为最晚。三臂 H 巡航速度、duty 波动、停稳顺序均无变化；无振荡迹象（duty 标准差未增大，抖振 kill 未触发）。

## 6. Kill 判定逐项与两处异常的分析

### 6.1 Kill 判定（任务 kill 规则与 plan §2.4）

| Kill 条件 | 结果 |
|---|---|
| V CV >0.15 | 未触发（最大值 0.121，r2 上行） |
| V jerk >950 | **触发（r2 上行 1427，host 1437）** |
| V 停顿 >0 | 未触发（全部 0） |
| V 启动延迟 >500 ms | **触发（r2 上行 601 ms，host 601 ms）** |
| 落点出容差（停稳口径） | 未触发（全部 `err` 入容差） |
| H 轴 PI 振荡／发散 | 未触发（duty 标准差与基线同级，无发散） |
| 主端点合并中位改善 <100 ms | 未能判定（n=1 各臂，Chi50 上行 spread 309→508→514／513，单腿噪声主导；整定已因子项 kill 停止，本项不再单独裁决） |

**处置**：r2 腿结束后立即停止整定，未上调 Kp、未引入 Ki、未跑更多腿；板上固件保持 `7a95c667…`，增益保持 RAM 值 Kp=0.004／Ki=0.0（重启后回 0.0 默认值），等候裁决。

### 6.2 r2 上行腿 V 尾事件的事实（全查）

- host 分析（`tools/analyze_bm._segment_smoothness`，V 轴，上行腿 108 行 BM）：V 延迟 601 ms、CV 0.122、jerk 1437、停顿 0、巡航中位 797 counts/s。
- V 位置前 15 tick（100 ms 格）：`0, 0, 0, 0, 0, 0, 81, 164, 289, 353, 416, 538, 599, 664, 788`——前 6 tick 纹丝不动，随后 0→81→164→289 counts 的脱粘突发；该突发即 jerk 超门的来源。对照三臂同腿前 15 tick：基线 `96, 96, 96, 110, 157, 214, …`、Kp=0 `122, 122, 122, 134, 179, 236, …`、r1 `121, 121, 121, 121, 157, 302, …`，均在 300–400 ms 内起步且逐 tick 平滑爬升。
- 归因（推论）：V 轴 PI 全程关闭（`pi_en` V=0，板上核实）；H 的 PI 在 Kp=0.004 时的最大修正量约为 0.4 duty（典型巡航误差下约 0.1–0.2 duty）；同增益 r1 腿干净（延迟 399 ms、jerk 139）；同类 600 ms V 延迟尾事件在旧固件 L4（Chi50-2 上行 600 ms）与 Stage 0 warm-up 腿（501 ms）已有先例。综合判断为起步粘滞散布的尾事件、而非 PI 致因。**此推论不改变 kill 处置**：规则是任一出现即停，不以归因推论继续整定。

### 6.3 SCORE `fin_err` H 异常（+94／+57）：板端中位锚点伪影，非物理落点超差（全查）

- 现象：Kp=0.004 Chi50 上行腿 `fin_err` H 为 +94（r1）与 +57（r2），超出 H ±30；但同一腿的停稳误差 `err` H 为 -22／-23（入容差），且基线臂与 Kp=0 臂同腿 `fin_err` H 均为 -23。
- 物理事实（三重独立读数一致）：BM 逐行全查——H 切断时 `GLITCH CUT H rem_along=-22 v_along=600`（r1）／`-23／526`（r2），随后滑行至 0，`GLITCH DONE H rem=23 settled`，此后 H 位置恒为 0、输出恒为 0；FinishMotion 打印 `hor:0`（误差 -23）。H 在停稳后无任何运动，不存在停后漂移。
- 机制（板端代码 `Actuator_Control.c` 约 1349–1374 行）：SCORE 的 `fin_err` 取自 `sc_fin_pos`，经中位锚点修正——若终值与前后 ±10 样本历史中位相差 >50 counts，即以中位替代终值。该修正是为防 1671 毛刺锚点而设；但本腿 H 以约 600 counts/s 滑行过靶、且 H 编码器每 300 ms 才更新一次，±10 样本窗口横跨高速滑行段，中位落在滑行途中（约 117／80），遂把真实的停稳锚点 0 替换为滑行途中值，`fin_err` 被算成 +94／+57。基线臂与 Kp=0 臂同腿滑行速度相近（566／600 counts/s）但采样相位不同，未触发替换（中位与终值差 ≤50），故 `fin_err` 保持 -23。
- 判定口径：冻结 oracle（AGENTS.md §3）规定落点以停稳位置计分，FinishMotion 读数并列报告；停稳误差与 FinishMotion 打印读数均为 -22／-23（入容差），故**不构成落点 kill**。`fin_err` 字段的此异常记为板端 SCORE 已知伪影（中位修正与高速滑行＋300 ms 更新的交互），供后续复核；本报告的落点判定以 `err` 为准，`fin_err` 全数列出、不隐瞒。

## 7. 电压被动收集（Stage 1 前馈继续冻结）

- 本阶段全部 7 腿均在 50.12 V（打印值，整数伏特精度、未经 CRC 校验，电流 0.00 A、SOC 79%）；44–53 V 覆盖仍为 1/10 档，Stage 1 电压前馈不得启动（spec §5.1），`voltage_scale` 全程保持 1.0。
- 逐腿电压记录见 `stage1_legs.csv`（`~nearest` 口径：各腿捕获内无 BMS 行，取 15:10 空闲等待捕获的最近打印值）。

## 8. 未测／未解项（标明抽查或未测）

- **抽查**：除 §6.2／§6.3 注明的全查段外，BM 行按常规轮次抽查（段首／段尾、FinishMotion 前后、SCORE 行）；SCORE 行每腿 2 行全部列出并与 host 交叉核对（V 延迟／CV／jerk 三项，r2 腿另做逐 tick 全查）。
- **未测**：直接 flash 回读未测（会干扰 live 中继／SWD 会话）；TF 全量拉取未做（AGENTS.md §10：拉取前先问用户；本报告证据链为中继捕获＋板端 SCORE，TF 仅作备份链，段号见 §9）；L4／final test／带载未跑（不在本任务内）；Kp=0.008／0.016 与 Ki 引入未跑（kill 停步）。
- TF 段 2156 的成因未查：logger 于 15:15:35 自 2155 进至 2156（位于 Kp=0.004 panel 腿与 Chi50 r2 腿之间），成因未究（未拉 TF）；r2 腿归属 2156，其余新固件腿归属 2155，基线腿归属 2154。
- H 的 `v_est` 窗口是否加长：未试验（无数据支持改窗口；Kp=0.004 未见窗口所致的异常模式）。窗口加长仍为开放问题，留待后续裁决。

## 9. 证据与文件清单

- 本报告：`docs/superpowers/measurements/2026-12-11-velocity-pid-stage1-h-axis.md`
- 逐腿 CSV：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/velocity-pid-stage0/stage1_legs.csv`（7 行）
- 板上捕获：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/velocity-pid-stage1/captures/`（`base-panel.log`、`base-chi50.log`、`kp0-panel.log`、`kp0-chi50.log`、`kp0004-panel.log`、`kp0004-chi50.log`、`kp0004-chi50-r2.log`、`verify-7a95c667.log`、`set-kp0004.log`、`final-state.log`、`bms-wait-1.log`、`precheck-1504.log`）与 `analysis-*.json`、`*-result.json`
- 固件：`hidden_files/velocity-pid-stage1/Elder_Lifter_STM32-stage1-h-pi.bin`（SHA-256 `7a95c667…`，102,168 B）；对照基线固件 `1a90d9ed…`（101,508 B）
- TF 备份链：段 2154（基线）、2155（新固件至 Kp=0.004 r1）、2156（r2），未拉取
- 板上最终状态（收尾探针）：静止 V=0、H=4590、T=124，输出 0，`Kp_v=0.004, Ki_v=0.000`，`pi_en V=0 H=1 T=0 (mask=2)`，`voltage_scale=1.000`，无 FAULT/WARN；未关机（等候裁决）

## 10. 需裁决事项（本次停步点）

1. **是否回滚**：板上现为试验固件 `7a95c667…`（Kp=0.004 存于 RAM）。回滚至基线 `1a90d9ed…`、或将 Kp 置 0 后保留新固件（含分轴使能与切断复位）、或保留 Kp=0.004，请裁决。
2. **V 尾事件是否复测**：r2 腿的 601 ms／jerk 1427 是否以 n=3 复测确认其为散布尾事件（仍用 Kp=0.004 或先回 0.0 对照），抑或直接接受 kill 结论、不再追查。
3. **H 整定是否继续**：Kp=0.004 未见 H 收益；是否批准在 kill 复核后继续 Kp=0.008／0.016  ladder 与 Ki 引入，或先改方案（如加长 H `v_est` 窗口后再整定）。
4. **`fin_err` 中位修正是否修**：SCORE 的 `fin_err` 在 H 高速滑行腿上可被中位修正带偏（+94／+57），是否立项修正锚点逻辑（不影响控制，只影响报告字段）。
