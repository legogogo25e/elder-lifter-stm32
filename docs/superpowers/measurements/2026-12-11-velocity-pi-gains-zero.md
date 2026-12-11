# 速度 PI 增益变量 Kp_v／Ki_v 落地报告（默认值 0.0，纯前馈基准）（2026-12-11）

- **Refs**：#4
- **Spec**：`docs/superpowers/specs/2026-12-11-velocity-pid-spec.md` §2.1／§2.2／§2.6（本次同步修订变量表与落地注）
- **Plan**：`docs/superpowers/plans/2026-12-11-velocity-pid-plan.md` §2.1 第 4 项、§2.2（本次同步修订：0.0 基线先行）
- **状态**：增益变量＋固定 PI 公式已实施、上板、preliminary 完成。**不是验收通过**：本轮 panel＋Chi50 各 n=1 preliminary，只确认 0.0 时行为与基线一致；未做增益调参（增益全程保持 0.0）、未跑 L4／final test、未做带载测试。
- **冻结门未动、trim 未动、voltage_scale 未动（保持 1.0）、其他命令未动**。

## 1. 变量与命令

| 项目 | 内容 |
|---|---|
| 变量名 | `Kp_v`、`Ki_v`（C：`cc_kp_v`、`cc_ki_v`，`Core/Src/Actuator_Control.c`；共用一对，非分轴三对，见 §2 末） |
| 默认值 | **0.0、0.0**（纯前馈基准；PI 输出恒为 0） |
| 单位 | 原始单位制：`Kp_v` duty/(counts/s)，`Ki_v` duty/(counts/s·s)；**不是归一化单位** |
| 范围 | **0–0.5**，setter 钳制（越界钳制，不拒绝；负值钳制为 0） |
| 写命令 | `kpv:<值>`、`kiv:<值>`（debug 串口，需先 `debug:1`；例 `kpv:0.05`） |
| 读命令 | `kpv?`、`kiv?`（只读，打印 `Kp_v %.3f`／`Ki_v %.3f`）；`pid:1` 打印新增一行 `Kp_v=%.3f, Ki_v=%.3f` |
| 读写接口 | `Actuator_Get_Kp_V()`／`Actuator_Set_Kp_V(float)`、`Actuator_Get_Ki_V()`／`Actuator_Set_Ki_V(float)`（`Core/Inc/Actuator_Control.h`） |

### “1.0 不是中性值”（单位换算，本次修订的核心纠正）

- 实测直流增益 K 约 **13–16 counts/s 每 duty**，模值最优 `Kp_v` 约 **0.05**。
- `Kp_v = 1.0` 是最优值的约 **20 倍**：10 counts/s 误差就打出 10 duty、顶满权限帽，根本不是“没有 PI 影响”。
- 真正的中性值是 **0.0**（PI 输出恒为 0，等同纯前馈基准）。
- 只有归一化误差公式（误差除以 `v_ref`、无量纲）下 1.0 才算小起始值；现有 spec 用原始单位制，所以不用 1.0。任何把 1.0 当作“小增益起步”或“中性初值”的表述均作废（spec §2.6 落地注、plan §2.2 第 0 步已写明）。

## 2. 公式（固定，调参只改变量值）

- **速度误差**：`e_v = v_cmd − v_est_along`（counts/s）。`v_cmd` 为规划速度（phase 模式取 `ph_plan.speed[i]`，seg 模式取 `|dist|/T_seg`，与门控进给用的 `vplan` 同一口径）；`v_est_along` 为沿计划方向的窗口速度（V：`cc_v_vel`，H：`cc_h_vel`，均为 4 样本固定窗口差分）。
- **PI 律**：`u = Kp_v·e_v + I_v`，位置式、无 D，10 Hz tick（`dt = gl_dt_ms ≈ 0.1 s`）。
- **起步窗口**：窗口内 PI 输出恒为 **0**、积分器保持不动；窗口退出瞬间积分器从 **0** 起步，不预装前馈补偿量（窗口进出由 `cc_vel_pi_prev_window` 转移检测）。
- **冻结**（输出 0、积分器保持、输出状态复位为 0，恢复后自 0 slew 起步）：终端 cut 激活、门控陈旧（`gl_age > 0`）、反转窗口（250 ms 内）、终端容差带内（V ±100／H ±30／T ±20 counts）、stall／redrive 待处理。
- **误差反向清零**：`e_v` 符号与已累积积分相反时积分器清零。
- **积分死区**：`|e_v| < 5`（V／H）、`< 8`（T）counts/s 时停积，P 项仍生效。
- **积分钳制**：积分项单独钳制 **±5 duty**。
- **条件积分（饱和回退）**：输出触及权限帽且误差同向推动、或 duty_ff 已在 95 仍要求加速、或 duty_ff 已在 0 仍要求减速时，当 tick 的积分步进被撤销重算。
- **权限帽**：PI 输出总钳制 V **±6**、H／T **±10 duty**（沿用现有修正权限）。
- **输出 slew**：PI 输出每 tick 变化限 **±1 duty**。
- **终端在最下游**：`duty += PI` 之后仍过终端 cap／cut／coast／redrive、min-duty、95 钳制，只减不加。
- **T 轴 PI 暂持 0**：T 尚无窗口差分速度估计，`b1_vel` 单 tick 差分按 spec §2.1 禁止进入速度环，故 `cc_vel_pi_output()` 对 T 恒返 0，与增益值无关；T 的窗口估计器在 Stage 2 落地后 T 的 PI 才生效。
- **共用增益对（决定点）**：`cc_kp_v`／`cc_ki_v` 单一变量同时作用于三轴的 PI 计算（每轴积分器、上一输出、窗口状态仍分轴保存）。Stage 1 H 轴先行整定前须先决定是否拆分为分轴增益或加分轴使能：非零共用增益会同时激活 V／T 的 PI 路径，与“H 先行、T 次之、V 最后”的顺序冲突。本次增益保持 0.0，不受影响。
- **死代码未复活**：`PositionPID`／`IncrementalPID`／`UpdateActuator` 未被新 PI 函数调用（单测覆盖）；`Set_vkp/vki/vkd` 与 `Show_PID` 首行（死代码 `speed_pid` 参数打印）未动，只在 `pid:1` 追加 `Kp_v`／`Ki_v` 一行。

## 3. 测试结果

### 3.1 TDD RED → GREEN（`tools/test_velocity_pi_gains.py`，27 项）

- **RED**（HEAD `081610a`，改动前）：25 项中 **10 项失败**，全部为 C 源码断言（增益变量默认 0.0、getter/setter、`kpv:`／`kiv:`／`kpv?`／`kiv?` 命令、`pid:1` 打印、PI 律、窗口冻结与退出归零、积分钳制与权限帽、slew、T 轴持 0、调用点误差与终端下游）；12 项 Python 模型测试通过（公式的 executable mirror），其余 3 项源码断言通过（setter 钳制字面量 `0.5f` 在旧源码他处已存在、voltage_scale 默认 1.0 未动、死代码未复活——后两项在改动前即成立）。失败清单见证据 `red-output.txt`。
- **GREEN**（改动后）：**27/27 通过**。模型覆盖：0.0 时 PI 输出恒为 0 且整机 duty 等于纯前馈；`Kp=0.05` 时修正量与误差成正比（10→0.5 duty、20→1.0 duty）；积分线性累积后钳制 ±5；权限帽 V ±6／H ±10 且 slew 1 duty/tick 逐级爬升；饱和时积分回退（权限帽饱和与 duty_ff 95／0 饱和均覆盖）；窗口内输出恒为 0、积分器冻结、退出后积分器恰为单步增量（从 0 起步）；cut／陈旧冻结时输出 0、积分器保持、恢复后自 0 slew；死区内只停积不停 P；误差反向清零积分器；T 轴恒为 0；setter 钳制 0–0.5（2.0→0.5、负值→0）。
- **RED→GREEN 过程中的一次测试修正**：`test_call_site_error_and_downstream_terminal` 初版锚点取错——`ph_terminal_eligible` 在 PI 调用点之前已有 cut 门调用；修正为断言终端 cap 块（`if(i==0 && ph_terminal_eligible`）位于 PI 求和之后。修正的是测试锚点，不是代码；cut 门在 PI 之前返回 0 本就是冻结设计。
- **全量 host 测试**：`python3 -m unittest discover -s tools`，**190 项全部通过**（含新增 27 项）。
- **既存失败说明**：`tools/test_replay_gated.py` 是独立 assert 脚本（discover 计 0 项），直接跑 **5 项失败**，均为 `FileNotFoundError`（依赖已不存在的 `/tmp/score8_run1.log`），与本次无关；**干净树对照**：stash 本次改动后直接跑同样 5 项同样失败。`ls /tmp/score8_run1.log` 确认文件不存在。

### 3.2 构建（Arm GNU Toolchain 13.3.1，`Debug/` 下 `make all`＋手动 objcopy）

- 构建成功；改动文件重编的警告为**既存**（`Actuator_Control.c:2163/2186` misleading-indentation、`UpdateActuator`／`ph_anchor_tau_ms`／死代码 `PositionPID`／`IncrementalPID` unused），新增代码零警告、无错误。
- 新固件：`Elder_Lifter_STM32-velocity-pi-gains-2026-12-11.bin`，**101,508 B**，**SHA256 `1a90d9edc6698ad9eafe1b24219e782c4aac7265815288f63437e0d4ee75c6a7`**，ELF SHA256 `03f768015af718849e4bb3e8e8d89f3bb27e8eb834843533188433b433c4b7b1`。bin 内已核对含 `Kp_v=%.3f, Ki_v=%.3f`／`set Kp_v`／`set Ki_v` 字串。
- 对照固件（板上原 voltage-scale 版）：`946d8a1082f29bd1782812f6c35d235754c0c59c42cb0ed6a72fd88c241a2e49`（99,948 B）。
- 换行处理：三处源码编辑均按字节锚点替换、保留原有换行（`Actuator_Control.c` CR 数 667→668、仅新增 CRLF 行 `Kp_v` 打印；`Actuator_Control.h` 35→43、仅新增声明行；`Debug_Serial.c` 0→0）。最终 diff：`Actuator_Control.c` +118/−16、`Actuator_Control.h` +8、`Debug_Serial.c` +30，另新增 `tools/test_velocity_pi_gains.py`、spec／plan 修订与本报告。

## 4. 烧录验证

- 开工前置（14:06 HKT）：Geek `homelink-6dec20` 在线（固件 1.0.3-beta.cd6d33a）；TF 当前段 **2136**（running、dropped 0、queue_overflow 0）；机器静止 V=0、H=4596、T=119（Chi 起点）、输出全 0、无 FAULT/WARN；中继会话已开（见下条说明）。电池 50.32 V／80%（段 2137，14:10:28）。
- 中继会话说明：开工时中继会话为 **closed**（600 s 空闲超时自动拆除；桥进程 pid 2093 仍在监听 3333／3335，`peer-left` 05:50 UTC）。首次探板 26 行 BM 为 0 行（`bm: null`），随后用 `tmp/relay-token.txt` 的 token 经 `relay.session` open 即时传递重开会话（token 只进 device.invoke 参数，未写入对话／文件／报告），重探 26 行 BM 恢复。`relay.diag`：session open、无 panic、`ser_dropped` 0、`tap_timeout_dropped` 0、`pump_dropped_no_consumer` 0；`reset_reason` software／code 3 与 `boot_crumb` 31 为本轮开工前既存状态（本轮未重启 Geek），非故障。另 `snoop_dropped` 由 2,901,796 升至 3,279,724——该计数器不在 `AGENTS.md` §10 健康检查清单内（清单四项全 0），只记录为观察项，未作故障结论。
- 烧录经过：`swd.connect`（profile_ok、flash 128 KB）→ `stm32.flash_file` 首报 `failed to allocate the staging buffer`（与 2026-12-11 上轮既存现象一致，`dma_largest=15360`）；按任务指令先 `stm32.flash_begin` 清 staging（`staged: 0, total_size: 101508` 成功，**未重启 Geek**）后重试，`flash_file` 30 s 超时（正常）；轮询 `stm32.flash_status`：program 34886/50754 → 50627/50754 → stage=**done**、50754/50754 half-words、staged 101,508 B；`swd.disconnect` 让目标运行。TF 未因烧录换段（2136 仍为当前段，烧录后 rotate 见 §5）。
- 烧录后命令验证（中继，`debug:1` 与 `actuator_debug:1` 分开发送；目标重启后 BM tick 归零重计，坐标未动）：
  - `kpv?` → `Kp_v 0.000`（默认值正确）
  - `kiv?` → `Ki_v 0.000`（默认值正确）
  - `vscale?` → `voltage_scale 1.000`（保持 1.0 未动）
  - `pid:1` → `Vkp=1.000, Vki=0.000, Vkd=0.000`＋`voltage_scale=1.000`＋`Kp_v=0.000, Ki_v=0.000`
  - setter 板上验证：`kpv:0.05` → `set Kp_v 0.050`，查询确认 0.050；`kpv:2.0` → `set Kp_v 0.500`（钳制上限），查询确认 0.500；`kiv:0.01` → `set Ki_v 0.010`，查询确认 0.010；`kiv:-1` → `set Ki_v 0.000`（钳制下限），查询确认 0.000；随后 `kpv:0`＋`kiv:0` → 查询确认 **0.000／0.000（测试后已恢复 0.0）**
  - 静止 BM：V=0、H=4596、T=119，输出全 0，无 FAULT/WARN。

## 5. Preliminary：panel＋Chi50 各 n=1（中继数据计分，`panel_score.py` 主机计分为准）

判分口径：冻结 oracle（`AGENTS.md` §3），V 启动延迟 ≤500 ms、停顿 0、CV ≤0.15、jerk ≤950、落点 V±100／H±30／T±20、spread ≤500 ms。Home 段不纳入测试范围。TF：冒烟前 `log.rotate` 关闭 2136（992,766 B）、开新段 **2137**（`20261211-140809-00002137.LOG`）；两轮均在段 2137 内，未拉 TF 全量。以下每轮均为 **preliminary（n=1），不是验收 PASS**。

### 5.1 Panel r1（TF 段 2137，约 14:08–14:09 HKT）

- 捕获 584 BM 行，BM 缺口 >200 ms：**无**；valid：true；无 FAULT/WARN。整轨 V 平滑：CV **0.048**、jerk **250.0**、停顿 **0**、毛刺 0。

| 段 | 目标 | V 启动延迟 | 落点误差 V/H/T（主机 fin_err_eff） | spread（主机 settle_spread_traveled） | 停顿 | 备注 |
|---|---|---|---|---|---|---|
| seg0 home | 1878/6086/154 | 500 ms（home 不计） | −9/+9/−5 | 2303 | 0 | home 段不纳入测试范围 |
| seg1 上行 | 13958/5403/261 | **273 ms ✓** | **+27/−15/+3 ✓** | 795 | 0 | 板端 SCORE 同报 spread 794、v_delay 273 |
| seg2 下行 | 1878/6023/154 | **285 ms ✓** | **+51/−10/+1 ✓** | **296** | 0 | 板端 SCORE 同报 spread 295、v_delay 285 |

- 对照（`946d8a10` 基线，同轨迹）：上行延迟 273、落点 −4/−5/+1、上行 spread 主机 10664（T 假 settle 伪影，真值约 1,250）、下行延迟 387、落点 +25/−6/0、spread 500；整轨 CV 0.056、jerk 495.5、停顿 0。本轮 V 延迟、落点、停顿与基线同级；整轨 jerk 250.0 低于基线 495.5 但仍为 n=1，不认作改善。本轮上行 spread 主机 795 与板端 794 一致，未再现上轮假 settle 伪影（T 本轮 settle 行为正常）。

### 5.2 Chi50 r1（TF 段 2137，约 14:09–14:10 HKT）

- 捕获 414 BM 行，BM 缺口 >200 ms：**无**；valid：true；无 FAULT/WARN。整轨 V 平滑：CV **0.093**、jerk **395.6**、停顿 **0**、毛刺 0。

| 段 | 目标 | V 启动延迟 | 落点误差 V/H/T（主机 fin_err_eff） | spread（主机 settle_spread_traveled） | 停顿 | 备注 |
|---|---|---|---|---|---|---|
| seg0 home | 89/4594/128 | 300 ms ✓ | +35/−18/+5 | 3405 | 0 | home 段不纳入测试范围 |
| seg1 上行 | 4010/23/336 | **400 ms ✓** | **+35/−23/+2 ✓** | **605** | 0 | 板端 SCORE 同报 spread 605、v_delay 399 |
| seg2 下行 | 89/4594/128 | **391 ms ✓** | **−89/+9/−8 ✓** | **856** | 0 | V −89 贴近容差边（已知 Chi 下行系统性贴边，spec §6） |

- 对照（`946d8a10` 基线，同轨迹）：上行延迟 392、落点 +48/−23/+1、spread 105；下行延迟 290、落点 −89/+2/−8、spread 752；整轨 CV 0.097、jerk 385.7、停顿 0。本轮上行 spread 605 高于基线单腿 105，但 **n=1，不认作恶化**：增益 0.0 时代码数学上等同纯前馈（PI 输出恒 0），无恶化机制，属腿级方差；下行 spread 856、V 延迟、落点均与基线同级。

### 5.3 轮后状态

- 中继健康：会话 open、无 panic（valid=false）、`ser_dropped` 0、`tap_timeout_dropped` 0、`pump_dropped_no_consumer` 0；两轮捕获 BM 缺口均 ≤200 ms，无重跑触发条件。
- 轮后静止（约 14:10–14:11 HKT，中继探板）：V=0、H=4603、T=120，输出全 0，无 FAULT/WARN；`kpv?`／`kiv?`／`vscale?` 复核 **0.000／0.000／1.000**。
- TF 段 2137 仍在 running（dropped 0、queue_overflow 0），两轮捕获 0 FAULT／WARN 行。

## 6. 结论

- `Kp_v`／`Ki_v` 变量已实施（默认值 0.0、范围 0–0.5、命令 `kpv:`／`kiv:`／`kpv?`／`kiv?`／`pid:1`），公式固定（PI 律、窗口冻结与退出归零、条件积分、积分钳制 ±5、权限帽 V ±6／H、T ±10、slew 1 duty/tick、终端最下游只减不加），T 轴 PI 暂持 0，死代码未复活，`voltage_scale` 保持 1.0。
- RED→GREEN（27/27）、全量 190 项通过、构建＋烧录＋命令验证通过；增益 0.0 时 panel＋Chi50 preliminary 各 n=1，V 延迟／落点／停顿／CV／jerk 与 `946d8a10` 基线同级、无恶化（Chi50 上行 spread 单腿 605 vs 基线 105 为腿级方差，不认作恶化；panel 上行 spread 795 vs 基线真值约 1,250 同级，不认作改善）。
- **未做**：增益调参（全程 0.0）；L4／final test／带载测试；TF 全量拉取（只 rotate 备份，段 2136／2137）；Stage 0 数据集未够，变量保持 0.0；分轴增益拆分／分轴使能未定（Stage 1 决定点，见 §2）。

## 7. 证据

`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/velocity-pi-gains-2026-12-11/`：`captures/`（probe-pre、probe-post-flash、probe-setters、panel-r1、chi50-r1、probe-post-runs）、`recon/`（两轮 recon jsonl）、`score/`（两轮主机计分 json）、`bin/`（新固件 `Elder_Lifter_STM32-velocity-pi-gains-2026-12-11.bin` SHA `1a90d9ed…`）、`red-output.txt`、`green-output.txt`、`full-tests-new.txt`、`driver.py`、`recon.py`、`probe_cmds.py`。

## 8. 未解析／未测项目

- TF 全量未拉（按 `AGENTS.md` §10，拉取前须先问用户）；本报告数字以中继捕获＋主机计分为准，TF 只作 rotate 备份。
- Chi50 上行 spread 605 单腿未复测；panel／Chi50 下行 spread 与基线差值在单腿方差内，未作趋势结论。
- 板端 SCORE 与主机计分本轮一致（panel 上行 794 vs 795、Chi50 上行 605 vs 605），无分歧。
- 已知局限（非零增益前须复核）：cut 期间 PI 不被调用（提前返回 0），`prev_out` 保持切前值；redrive 恢复后首 tick 输出以切前值为起点 slew（±1/tick），而非从 0 起步。增益为 0 时无影响。
- `snoop_dropped` 计数器上升（§5 开工说明），不在 §10 健康清单内，未定位、未作故障结论。
- 桥进程仍为手动进程 pid 2093（非 systemd），与上轮一致；Geek 本轮未重启。
