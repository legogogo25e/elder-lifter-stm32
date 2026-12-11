# 电压缩放变量 voltage_scale 实施报告（2026-12-11）

- **Refs**：#4
- **Spec**：`docs/superpowers/specs/2026-12-11-velocity-pid-spec.md` §2.5、§2.6（本次同步新增变量表）
- **Plan**：`docs/superpowers/plans/2026-12-11-velocity-pid-plan.md` §2.1 第 4 项（本次同步修订）
- **状态**：变量＋起步窗口缩放逻辑已实施、上板、preliminary 完成。**不是验收通过**：本轮 panel＋Chi50 各 n=1 preliminary，只确认行为未变；L4／final test／带载均未跑。
- **冻结门未动、trim 未动、其他命令未动**。

## 1. 变量与命令

| 项目 | 内容 |
|---|---|
| 变量名 | `voltage_scale`（C：`cc_voltage_scale`，`Core/Src/Actuator_Control.c`） |
| 默认值 | **1.0** |
| 范围 | **0.85–1.20**，setter 钳制（越界钳制，不拒绝） |
| 写命令 | `vscale:<值>`（debug 串口，需先 `debug:1`；例 `vscale:1.10`） |
| 读命令 | `vscale?`（只读，打印 `voltage_scale %.3f`）；`pid:1` 打印含 `voltage_scale=%.3f`（裸 `pid:` 不匹配是既存 `Extract_Keyword` 行为，未动） |
| 读写接口 | `Actuator_Get_Voltage_Scale()`／`Actuator_Set_Voltage_Scale(float)`（`Core/Inc/Actuator_Control.h`） |

## 2. 公式（固定，调参只改变量值）

- **起步窗口**：每段／每腿开始起，至首动 ≥3 counts 或 600 ms 超时先到者结束，且门新鲜（`gl_age ≤ 2`）。V 用 a4 原条件逐字（段开始计时、沿计划位移）；T 用同一口径的腿开始计时／腿开始位置谓词 `cc_startup_window_active()`；**H 轴缩放关闭**（spec §6.2，恒为 1.0）。
- **窗口内**：`duty_ff × voltage_scale`，a4 起步下限（V+ 22／V− 34）× 同一系数。V 在 a4 块内先乘 duty 再与缩放后的下限取大；T 在 min-duty 钳制后、95 钳制前乘缩放。
- **窗口退出瞬间**：有效缩放回到 **1.0**，巡航段 `duty_ff` 不再乘缩放。
- **速度 PI 在窗口内冻结**：输出恒为 **0**、积分器冻结；窗口退出时积分器从 **0** 起步，不预装前馈补偿量。**完整速度 PI 本次未实现**（Stage 1 才做）：`cc_vel_pi_output()` 在窗口内外目前均返回 0，死代码 `PositionPID`／`IncrementalPID`／`UpdateActuator` 未复活；积分器在 `b1_plan()` 两处调用点清零。
- **BMS 电压未接入**：spec §3 的 BMS float 取值须用户单独批准、`BMS.c` 属约束代码，本次未动。变量目前只由显式命令设定；Stage 0 被动数据收集期间保持 **1.0**。`b1_axis_duty` 内无任何 `BMS_Read_Voltage`／`bms.voltage` 调用（单测覆盖）。

## 3. 测试结果

### 3.1 TDD RED → GREEN（`tools/test_voltage_scale.py`，16 项）

- **RED**（HEAD `482e3c2`，改动前）：16 项中 **8 项失败**，全部为 C 源码断言（变量默认 1.0、钳制 0.85／1.20、getter/setter、`vscale:`／`vscale?`、窗口谓词＋H 关闭、V a4 下限缩放、T 轴缩放、PI 冻结点）；7 项 Python 模型测试通过（公式的 executable mirror），1 项 BMS 未接入断言空真通过。RED 输出存证据目录 `red-output.txt`。
- **GREEN**（改动后）：**16/16 通过**。模型覆盖：默认值 1.0 时起步 duty 与现行一致；缩放 0.85 时 V duty_ff 12→10.2（a4 下限 22→18.7）、1.20 时 12→14.4（下限 22→26.4、34→40.8）；窗口退出（601 ms 或位移 ≥3）后缩放恒为 1.0；窗口内 PI 输出恒为 0、积分器保持 0；同一电压下开关缩放巡航 duty 不变（55→55）；setter 越界钳制（0.5→0.85、2.0→1.20）。
- **全量 host 测试**：`python3 -m unittest discover -s tools`，**163 项全部通过**（含新增 16 项）。
- **既存失败说明**：`tools/test_replay_gated.py` 是独立 assert 脚本（discover 计 0 项），直接跑 **5 项失败**，均为 `FileNotFoundError`（依赖已不存在的 `/tmp/score8_run1.log`），与本次无关；**干净树对照**：stash 本次改动后直接跑同样 5 项同样失败。`ls /tmp/score8_run1.log` 确认文件不存在。

### 3.2 构建（Arm GNU Toolchain 13.3.1，`Debug/` 下 `make all`＋手动 objcopy）

- 构建成功；改动文件重编的警告为**既存**（`Actuator_Control.c:2163/2186` misleading-indentation、`UpdateActuator`／`ph_anchor_tau_ms`／死代码 `PositionPID`／`IncrementalPID` unused），新增代码零警告。
- 新固件：`Elder_Lifter_STM32-voltage-scale-2026-12-11.bin`，**99,948 B**，**SHA256 `946d8a1082f29bd1782812f6c35d235754c0c59c42cb0ed6a72fd88c241a2e49`**，ELF SHA256 `a8d5d53045e9b1b615c562094ea5652731df72e58a36254b88550a292767f293`。
- 对照固件（板上原 debugpwr）：`9e339bad8cdbcbc0c5456687b11723e5bda27c4d79b9dee2ed6725bdc1a3249f`（99,240 B），已核对一致。
- 换行处理：初版编辑把 `Actuator_Control.c` 全文件归一化为 LF（原始 diff 1,405 行）；已按行恢复 HEAD 原有换行（CRLF 行保留 CRLF），最终 diff 仅 **71 行**。恢复后重建，**bin SHA 与已烧录完全一致**（`946d8a10…`），证明提交源码即烧录源码。

## 4. 烧录验证

- 开工前置（13:27–13:29 HKT）：Geek `homelink-6dec20` 在线；TF 当前段 2128（running、dropped 0）；机器静止 V=0、H=4591、T=121（Chi 起点）、输出全 0、无 FAULT/WARN；中继会话已开（token 经 device.invoke 参数即时传递，未写入对话／文件／记忆）。电池 50.45 V／80%（段 2129，13:33–13:36）。
- 烧录经过：`swd.connect`（profile_ok、flash 128 KB）→ `stm32.flash_file` 两次报 `failed to allocate the staging buffer`（Geek 堆碎片，`dma_largest=15360`，与 2026-12-07 既存现象一致）；按既存先例关中继会话、`swd.disconnect`、**`device.reboot` 重启 Geek** 后重试，`flash_status` stage=**done**、49974/49974 half-words、staged 99,948 B；`swd.disconnect` 让目标运行。Geek 重启后 TF 开新段 2129→2130。重启导致本机手动桥进程退出，已手动重启（pid 2091，`peer joined epoch=323`，Noise 握手完成，3333／3335 恢复监听）；桥为手动进程非 systemd 服务，记为观察项。
- 烧录后验证（中继，`debug:1` 与 `actuator_debug:1` 分开发送）：
  - `vscale?` → `voltage_scale 1.000`（默认值正确）
  - `vscale:1.10` → `set voltage_scale 1.100`，查询确认 1.100
  - `vscale:0.5` → `set voltage_scale 0.850`（钳制下限），查询确认 0.850
  - `vscale:1.0` → `set voltage_scale 1.000`，查询确认 1.000（**测试后已恢复 1.0**）
  - `pid:1` → `Vkp=1.000, Vki=0.000, Vkd=0.000`＋`voltage_scale=1.000`
  - 静止 BM：V=0、H=4591、T=121，输出全 0，无 FAULT/WARN。

## 5. Preliminary：panel＋Chi50 各 n=1（中继数据计分，`panel_score.py` 主机计分为准）

判分口径：冻结 oracle（`AGENTS.md` §3），V 启动延迟 ≤500 ms、停顿 0、CV ≤0.15、jerk ≤950、落点 V±100／H±30／T±20、spread ≤500 ms。Home 段不纳入测试范围。以下每轮均为 **preliminary（n=1），不是验收 PASS**。

### 5.1 Panel r1（TF 段 2130，`20261211-133626-00002130.LOG`，13:36:26–13:37:31 HKT）

- 捕获 593 BM 行，BM 缺口 >200 ms：**无**；valid：true；无 FAULT/WARN。整轨 V 平滑：CV **0.056**、jerk **495.5**、停顿 **0**、毛刺 0。

| 段 | 目标 | V 启动延迟 | 落点误差 V/H/T | spread | 停顿 | 备注 |
|---|---|---|---|---|---|---|
| seg0 home | 1878/6086/154 | 601 ms（超门，home 不计） | −27/−3/−6 | 2303 | 0 | home 段不纳入测试范围 |
| seg1 上行 | 13958/5403/261 | **273 ms ✓** | **−4/−5/+1 ✓** | 主机 10664（见下注） | 0 | 板端 SCORE 同报 spread 10663 |
| seg2 下行 | 1878/6023/154 | **387 ms ✓** | **+25/−6/0 ✓** | **500** | 0 | 板端 SCORE 同报 spread 499 |

- **上行 spread 10664 注**：不是真实同步恶化，是主机计分器 settle 口径在 T 慢爬上的**假 settle**。证据（已复现 `settle()` 并逐行核对 T 在 103885–104586 段）：T 以约 10 counts/s 慢爬，中途多次输出为 0 的 stall 窗；在 tick 103885–104586 段 T 停在 261–265（与最终位置 262 差 ≤2）达 500 ms，触发 settle 判定（104086）；随后 T 继续爬升至 **371**（超目标 261 共 +110）再回落至 262。先前两轮 panel 上行 T 同样冲到 378／374（目标 261），属已知 panel T 行为，非本次新增；先前轮 T 的最终 settle 靠近 V/H（spread 901–1101），本轮只是假 settle 提前触发。以 T 最终回落时刻（tick 113498 首次回 ≤281）估算，真 spread 约 **1,250 ms**，与先前轮 901–1101 ms 同级。**此估算为抽查**：以 `settle()` 复现＋T 103885–104586 段逐行核对，未全查整段每行。
- 对照（同轨迹先前轮）：panel-new-r1（trim）：上行延迟 278、spread 1101、落点 −8/−2/+3；下行延迟 292、spread 905、落点 +11/−1/+3；整轨 CV 0.026、jerk 74.5。panel-formal-r1（debugpwr）：上行延迟 279、spread 901、落点 +23/−9/+5；下行延迟 0（毛刺假值）、spread 599、落点 +20/−6/0；整轨 CV 0.055、jerk 273.8、停顿 2。本轮 V 延迟、落点、停顿与先前轮同级；整轨 jerk 495.5 高于先前轮但仍在 950 门内（n=1，不作趋势结论）。

### 5.2 Chi50 r1（TF 段 2131，`20261211-133851-00002131.LOG`，13:38:51–13:39:35 HKT）

- 捕获 407 BM 行，BM 缺口 >200 ms：**无**；valid：true；无 FAULT/WARN。整轨 V 平滑：CV **0.097**、jerk **385.7**、停顿 **0**、毛刺 0。

| 段 | 目标 | V 启动延迟 | 落点误差 V/H/T | spread | 停顿 | 备注 |
|---|---|---|---|---|---|---|
| seg0 home | 89/4594/128 | 300 ms ✓ | +40/−24/+2 | 3204 | 0 | home 段不纳入测试范围 |
| seg1 上行 | 4010/23/336 | **392 ms ✓** | **+48/−23/+1 ✓** | **105** | 0 | 板端 SCORE 同报 spread 105 |
| seg2 下行 | 89/4594/128 | **290 ms ✓** | **−89/+2/−8 ✓** | **752** | 0 | V −89 贴近容差边（已知 Chi 下行系统性贴边，spec §6） |

- 对照（Chi50 先前轮，上行／下行）：formal-r1：401/910、297/852；formal-r2：501/901、296/1149；formal-r3：601/906、296/852；new-r1：401/615、0（假值）/1049；new-r2：0（假值）/710、295/952；new-r3：601/706、0（假值）/949。落点先前轮：上行 V +12..+48、H −23、T +7..+14；下行 V −89（各轮一致）、H +5..+31、T −4..−10。本轮上行 spread **105** 远好于先前轮 615–910，但 **n=1，不认作改善**：scale=1.0 时代码数学上等同原行为（乘 1.0、加 0），无改善机制，属腿级方差；下行 spread 752、V 延迟、落点均与先前轮同级，无恶化。
- 板端／主机分歧（已记录，按 `AGENTS.md` §10 主机为准）：上行板端 SCORE `fin_err=48/61/1`（H +61 超容差） vs 主机 `+48/−23/+1`（H −23 入容差），属板端／主机落点锚点口径差异，不作故障结论。

### 5.3 轮后状态

- 中继健康：会话 open、无 panic（valid=false）、`ser_dropped` 0、`tap_timeout_dropped` 0、`pump_dropped_no_consumer` 0、TF dropped 0；`reset_reason` software／code 3 为本次有意的 Geek 重启（staging buffer 修复），非故障。两轮捕获 BM 缺口均 ≤200 ms，无重跑触发条件。
- 轮后静止（13:40 HKT，中继探板）：V=0、H=4596、T=120，输出全 0，无 FAULT/WARN。电池 50.43 V／80%（段 2131，13:39:11）。
- **注意**：复用探板脚本时覆盖了开工前探板捕获文件 `captures/probe-pre.log`（该文件现为轮后探板内容，已改名 `probe-post-runs.log`）；开工前探板数值见 §4（V=0、H=4591、T=121、输出 0、无 FAULT/WARN，101 行），以本报告文字记录为准。

## 6. 结论

- `voltage_scale` 变量已实施（默认值 1.0、范围 0.85–1.20、命令 `vscale:`／`vscale?`／`pid:1`），公式固定、窗口退出回 1.0、窗口内 PI 输出 0 且积分器冻结，完整 PI 未实现，BMS 未接入。
- RED→GREEN、全量 163 项通过、构建＋烧录＋命令验证通过；scale=1.0 时 panel＋Chi50 preliminary 各 n=1，V 延迟／落点／停顿与现行 debugpwr 同级、无恶化（panel 上行 spread 主机值 10664 为 T 假 settle 伪影，真值约 1,250 ms，同级；Chi50 上行 spread 105 单腿好值不认作改善）。
- **未做**：L4／final test／带载测试；TF 全量拉取（只 rotate 备份，段 2130／2131）；Stage 0 数据集未够，变量保持 1.0；BMS float 采样待单独批准。

## 7. 证据

`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/voltage-scale-2026-12-11/`：`captures/`（panel-r1、chi50-r1、probe-post-flash、probe-pid1、probe-post-runs）、`recon/`（两轮 recon jsonl）、`score/`（两轮主机计分 json）、`bin/`（新固件 `Elder_Lifter_STM32-voltage-scale-2026-12-11.bin` SHA `946d8a10…`、对照 debugpwr bin SHA `9e339bad…`）、`red-output.txt`、`green-output.txt`、`full-tests-new.txt`、`bridge-restart.log`、`driver.py`、`recon.py`、`probe2.py`、`probe3.py`。

## 8. 未解析／未测项目

- TF 全量未拉（按 `AGENTS.md` §10，拉取前须先问用户）；本报告数字以中继捕获＋主机计分为准，TF 只作 rotate 备份。
- panel 上行真 spread 约 1,250 ms 为抽查估算（T 最终回落时刻），未全查整段每行；Chi50 上行 spread 105 单腿未复测。
- 板端 SCORE 与主机落点锚点分歧（Chi50 上行 H +61 vs −23）未定位根因，只记录分歧、主机为准。
- 桥进程为手动重启（非 systemd），Geek 重启后曾退出；systemd 接管状态未核实。
