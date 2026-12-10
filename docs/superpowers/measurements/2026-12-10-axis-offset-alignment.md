# 三轴固定到达偏移对齐：实施＋panel/Chi50 同场 A/B preliminary（2026-12-10）

Refs #4。Spec：`docs/superpowers/specs/2026-12-10-axis-offset-alignment-spec.md`；
Plan：`docs/superpowers/plans/2026-12-10-axis-offset-alignment-plan.md`。
用户 2026-12-10 拍板：先把三轴固定到达偏移对齐，不先把测量做得更精。
Preliminary，不是验收 PASS：每 cell 仅 n=1（正式 Chi50 上行 n=2，见 §4）、未跑 L4/final test、
带载未测、冻结 oracle 零改动、V 平滑连贯第一位。§10 中继优先：
relay 捕获全查，TF 每轮 rotate 备份、内容未拉取（全量拉取须先问用户）。
报告中文；每个数字注明来源与口径；未测项目标明（AGENTS.md §5）。

## 结论摘要

- **方向成立（preliminary，n=1，不作验收 PASS）**：主端点 Chi50 上行 spread，
  新固件 614 ms vs 同场正式固件 900／806 ms（均值 853 ms），好 239–286 ms；
  仍超 500 ms 门，未达 Pass。离线 in-sample 预测 309 ms 未在首腿复现
  （首腿残差以 H 晚到 +376 ms 为主，见 §5）。
- **护栏未触发**：无安全事件；Chi50 上行优于正式；panel 上行新 1100 vs 正式 900
  （差 +200 ms，<300 ms 护栏，未触发，但方向为负，见 §5）；panel 下行新 605 vs 正式 695
  （好 90 ms）；8 条计分腿落点全部入容差；运动窗停顿全 0；计分腿无 FAULT/WARN。
- **H 是今日两固件共有的最晚轴**：新固件腿 H 偏差 +376 ms、正式腿 +367／+304 ms，
  而离线正式组均值 H 仅 −68 ms。会话级 H 晚到（约 +370 ms）主导了今日 spread，
  trim 未覆盖该项（见 §5 分析，不据此改 trim，须多腿复核）。
- **V 启动延迟门仍未过**：干净相 panel 两固件 278–291 ms 进门，Chi 上行新固件
  delay=0 为毛刺触发（INCONCLUSIVE），正式腿 401／601 ms 超门。
- **板末态**：新固件 `c65b1046…` 已恢复并冒烟通过（重试段 V +26／H −15／T −6），
  静止于约 (889,8,330)，relay session 已请求关闭（见异常记录），TF 当前段 1759。

## 1. RED（实施前须失败）

### 1.1 离线 RED：现固件在新口径下 FAIL

来源：`docs/superpowers/measurements/2026-12-10-measurement-path-offline-recalc.json`
（commit `a077642`；正式组 Chi50 上行 n=5 腿）。

| 判据 | 现固件（正式组） | 结果 |
|---|---|---|
| Chi50 上行 spread ≤500 ms | 701／792／1101／1201／704 ms（均值 900） | FAIL，5/5 腿超门 |
| 逐轴到达偏差均值 \|均值\| ≤150 ms | V −415.7／H −68.3／T +484.1 ms | FAIL（V、T 超标） |
| 扣除逐轴均值后残差 std | 142.4 ms（bootstrap 95% CI 96.8–172.1） | trim 后 spread 预测 196–461 ms（均值 309） |

全局 trim 反例（同一 JSON 重算，`dev − trim`）：panel 上行正式 399→1090 ms、
panel 下行正式 475→1288 ms → 全局方案否决，几何门必需（spec §1.3）。
v3＋trim 双计预测：v3 腿 `dev − trim` 后 spread 均值约 926 ms（643–1265）；
v3 腿均值重导 trim 再叠 v3 约 684 ms（326–1257）→ v3 必须移除、不能叠加（spec §1.4）。

### 1.2 Host RED：新测试在现行（v3）代码上失败

新测试 `tools/test_axis_offset_policy.py`（复用 `test_phase_policy.py` 的
phase-block 抽取 harness；打印行加 `leadV`／`axisV`／`axisT`），
实施前运行：5 测 4 败（仅门外不变锁通过），失败项：

- `test_v3_compensation_removed`：`ph_start_stop_comp_ms` 仍在源码中；
- `test_trim_constants_present`：`-416` 不在源码中；
- `test_chi_up50_trim_applied`：`leadV=0`（要 −416），`leadH=-1005`（要约 −1284），
  `leadT=318`（要约 −252）；
- `test_chi_up100_and_30_trim_applied`：`leadV=0`（要 −416）。

实施前 harness 基线（v3 代码）：chiUp50 leadV=0／leadH=−1005／leadT=318／
t_phase=5079／vV=772；chiUp100 leadH=−897／leadT=651；chiUp30 leadH=−1463／leadT=−1538；
panelUp50 leadH=2126／t_phase=14821；panelDn50 leadH=3494；chiDn50 leadH=3455。

## 2. 实施（最小改动，仅 `Core/Src/Actuator_Control.c`）

改动清单（spec §4；Lifter_Task 未动——相位求解与交接均在 `Actuator_Control.c` 内，
task 层无 lead 逻辑，无需交接改动；`.h` 无需改动）：

1. 删除 `ph_start_stop_comp_ms` 函数及其在 lead 迭代内的调用（v3 lead 补偿移除）。
2. 删除 `CC_T_BREAK*` 定义与 `b1_axis_duty` 内 T 起步 duty 阶梯块（v3 移除）。
3. 相位块内新增纯加性后处理（迭代之后、输出之前）：`trim_ms[3] = {-416, -68, +484}`，
   门条件 V 上行且 H 终端腿 ≤30、T 终端腿 ≤20；`eff_lead[0]` 门内 −416、
   `eff_lead[1] = clamp(lead[1] − 68, −2000, 5200)`、
   `eff_lead[2] = clamp(lead[2] + 484, −1700, 1700)`；extend 按 eff_lead 以现行 D3 规则重算；
   off[] 不重算（避免约 1.36 反馈增益放大 trim）。
4. PHASE `printf` 加 `leadV` 字段（relay 捕获可核对门生效）。
5. 测试：新增 `tools/test_axis_offset_policy.py`；`tools/test_start_stop_policy.py` 退役
   （规则 supersede，`git rm`）；`tools/test_phase_policy.py` 的 chiUp50 期望值更新
   （leadH −1005→−1284、vV 772→714，harness 实测值；其余期望值不变作回归锁）。

实施后 host 测试：新测试 5/5 通过；`test_phase_policy.py` 5/5 通过；
全量 `python3 -m unittest discover -s tools -p "test_*.py"`：**57 测全过**。
实施后 harness 值：chiUp50 leadV=−416／leadH=−1284／leadT=−252／t_phase=5079／
axisV=5495／vV=714；chiUp30 leadV=−416／leadH=−1769／leadT=−1054；
chiUp100 leadV=−416／leadT=467；panelUp50／panelDn50／chiDn50／smallUp50
leadV=0 且 lead 与正式底一致（门外不变锁）。
注：chiUp30 leadH −1769 与初稿预测 −1541 的差（−228）已核对：30% 档 H− 的 v3 补偿
为 +228（tier 0 表值），无补偿求解 −1691，减 trim 68、加约 −10 off 反馈即 −1769，
与设计一致，非测试放宽。

## 3. 构建与烧录

- 构建：Arm GNU 13.3.1（`~/workspace/toolchains/arm-gnu-13.3/bin`），`Debug/` 下 `make all`，
  手动 `arm-none-eabi-objcopy -O binary`，零新增警告（既有警告：`PositionPID`／
  `IncrementalPID`／`UpdateActuator`／`ph_anchor_tau_ms` 未引用、两处 misleading-indentation，
  均在未改动代码处，与本次改动无关）。
- 新固件（axis-offset）：SHA256 `c65b1046263a191b736155f00c747b0910a214b8cf6d1539107f9e13f03bcea9`，
  97,096 字节；bin 副本 `hidden_files/axis-offset-2026-12-10/axis-offset.bin`（SHA 已核对一致）。
- 正式固件：SHA256 `20bcb4ac521a0bef0e3b8cd51ef666fc098029243e9f22be110c35cdae4d7d14`，
  96,360 字节（`hidden_files/start-stop-comp-2026-12-09/formal.bin`，烧录前核 SHA）。
- 烧录：Geek `homelink-6dec20`（固件 1.0.3-beta.cd6d33a），`swd.connect` →
  `stm32.flash_file`（SHA 验过）→ 轮询 `stm32.flash_status` 至 stage=done
  （invoke 30 s 超时属正常，未重复烧录）→ 复读 0x0800D017 窗 128B 核对 →
  `swd.disconnect`。三次烧录（新→正式→恢复新）均 stage=done、窗指纹一致；
  每次烧后首读均出现全零瞬态（除首尾数字节外全 0），复读即正常，判已知现象（见复核报告）。
- 烧录前板上确认为 v3 固件 `07e70193…`（窗指纹与 `comp3.bin` 一致、与 `formal.bin` 不一致）。
- TF 段：1757（新固件轮）、1758（正式 A/B 轮）、1759（恢复后当前段），每轮 rotate 备份，
  内容未拉取（§10）。

## 4. 逐轮数据（主机 `panel_score.py` 为准，板端 SCORE 参考；mismatch 全空）

供电／BMS（STM32 UART2 读数，约 60 s 轮询；relay 捕获内无 BMS 行，另以 75 s 窗口守候取得）：
A/B 全程充电：约 10:26 50.23V／4.78A／76% → 约 10:47 50.61V／4.78A／79%。
电压高于复核日（47.16–48.50V），V 巡航 panel 上行新 817 vs 正式 815 counts/s（PHASE 行），
同场状态一致。V=1671 毛刺本日仍密：glitches_removed panel 新 37／正式 28、
Chi 新 31／正式 r1 26／r2 21。

中继健康：每轮前 `relay.diag`：session open、panic valid=false、dropped／
queue_overflow／ser_dropped／tap_timeout_dropped 全 0、零重启／brownout 新增
（reset_reason 仍为 09:02 开机那次 brownout／9）；`snoop_dropped` 累计约 207 万，
已知良性（无人调用 `serial.read` 时 snoop 环掉旧字节，不影响 TF／relay 分支）。
捕获内 BM 缺口 >200 ms：除 chi50-formal 首轮 202 ms（见下）外全 0；tick 单调。
证据目录 `~/workspace/goals/elder-lifter-stm32-controller/hidden_files/axis-offset-2026-12-10/`
（captures／recon／score／driver.py／recon.py／axis-offset.bin）。

### 4.1 冒烟

| 冒烟 | 固件 | 结果 |
|---|---|---|
| 新固件首烧 | 新 | `seg:863,23,336,50`，3 attempts（2× PLAN REFUSED: stale gated start，已知异常），终 (848,7,328)，误差 −15/−16/−8，输出 0，无 FAULT/WARN |
| 正式 A/B 前 | 正式 | 1 attempt，终 (849,14,332)，误差 −14/−9/−4，输出 0，无 FAULT/WARN（FinishMotion 瞬时读数 V=1671 为毛刺，1.5 s 后复读 849） |
| 恢复新固件后 | 新 | 首段 V 堵转瞬态（见异常记录），立即重发：1 attempt，终 (889,8,330)，误差 +26/−15/−6，输出 0，无 FAULT/WARN |

### 4.2 新固件 panel（TF 1757，relay 全查）

1 attempt，home／stand／finish 全 true，无 FAULT/WARN。
PHASE 行确认门关闭：上行 leadV=0／leadH=2128／leadT=−302／vV=817；
下行 leadV=0／leadH=3497／leadT=578／vV=748。

| 腿 | spread（板端／主机） | 落点 err（停稳有效） | V 延迟 | 段 CV／jerk | pause |
|---|---|---|---|---|---|
| 上行 | 1100／1101 ms | 27/−6/3 | 278／277 ms | 0.026／191 | 0 |
| 下行 | 605／605 ms | 34/−1/2 | 291 ms | 0.051／290 | 0 |

整轨主机：CV 0.042、jerk 245.5、pause 0、glitches_removed 37。
逐轴到达偏差（上行，settle V 71094／H 71995／T 70894，腿均值 71328）：
V −234／H +667／T −434 ms。home 段（ excluded）spread 4958 ms（H 晚到为主，
home 为退化 sub-segment 路径，不受本次改动影响，几何与复核日不同，不可比）。

### 4.3 新固件 Chi50（TF 1757，relay 全查）

1 attempt，home／stand／finish 全 true，无 FAULT/WARN。
PHASE 行确认门生效：上行 leadV=−416／leadH=−1276／leadT=−256／vV=725
（harness 值 −1284／−252，固件巡航表差在容差内）；下行 leadV=0／leadH=3443／leadT=1147。

| 腿 | spread（板端／主机） | 落点 err（停稳有效） | V 延迟 | 段 CV／jerk | pause |
|---|---|---|---|---|---|
| 上行 | 614／614 ms | 36/−23/−3 | 0† ms | 1.818†／122 | 0 |
| 下行 | 646／646 ms | −89/−6/−4 | 295／296 ms | 0.062／124 | 0 |

† 上行 delay=0 与 CV 1.818 为段首 V=1671 毛刺触发／污染（glitch=2），
不作延迟通过证据，整轨 CV 亦因此只列参考值：主机整轨 CV 0.084、jerk 308.4、
pause 6（整轨计数，见 §4.5 口径说明）。
逐轴到达偏差（上行，settle V 5785／H 6399／T 5885，腿均值 6023）：
V −238／H +376／T −138 ms。Chi 下行 V 停在 0（目标 89，误差 −89），
与复核日一致，系统性、入容差。

### 4.4 正式固件 A/B（TF 1758，同场背靠背）

Panel（1 attempt，全 true，无 FAULT/WARN；PHASE 行无 leadV 字段，属正式固件旧格式）：

| 腿 | spread（板端／主机） | 落点 err | V 延迟 | 段 CV／jerk | pause |
|---|---|---|---|---|---|
| 上行 | 900／901 ms | 4/−6/−4 | 279 ms | 0.025／195 | 0 |
| 下行 | 695／696 ms | 13/13/7 | 0† ms | 0.072／546 | 0 |

整轨主机：CV 0.066、jerk 381.5、pause 4†。
逐轴到达偏差（上行，settle V 64486／H 65287／T 64386，腿均值 64720）：
V −234／H +567／T −334 ms。

Chi50 首轮（1 attempt，全 true，无 FAULT/WARN）：

| 腿 | spread（板端／主机） | 落点 err | V 延迟 | 段 CV／jerk | pause |
|---|---|---|---|---|---|
| 上行 | 900／901 ms | 9/−23/5 | 401／400 ms | 0.018／152 | 0 |
| 下行 | 751／752 ms | −89/2/−7 | 296／297 ms | 0.060／117 | 0 |

逐轴到达偏差（上行，settle V 5387／H 6287／T 6087，腿均值 5920）：
V −533／H +367／T +167 ms。
**但本轮捕获含一处 BM 缺口 202 ms**（tick 120057→120259，位于上行段停稳尾段，
V 已到位、输出 0，全部 settle 时刻均在缺口之前，不影响计分数字），
按 AGENTS.md §10（缺口 >200 ms 即重跑）重跑本轮（见下）。

Chi50 重跑 r2（1 attempt，全 true，无 FAULT/WARN；BM 缺口 >200 ms 全 0，tick 单调）：

| 腿 | spread（板端／主机） | 落点 err | V 延迟 | 段 CV／jerk | pause |
|---|---|---|---|---|---|
| 上行 | 806／806 ms | 10/−23/7 | 601 ms | 0.028／344 | 0 |
| 下行 | 650／651 ms | −89/8/−4 | 396 ms | 0.065／147 | 0 |

逐轴到达偏差（上行，settle V 5485／H 6291／T 6185，腿均值 5987）：
V −502／H +304／T +198 ms。
PHASE 上行 leadH=−1204／leadT=−757（与 harness 无补偿求解 −1216／−736 一致，
证实正式底）；下行 leadH=3457／leadT=1122。
主机整轨 CV／jerk（Chi50 正式两轮：4.921／8789.0 与 1.956／6667.5）均为毛刺污染，
判 INCONCLUSIVE（与复核日 chi50-comp 整轨 null 同类），以分段板端 CV／jerk 为准。

### 4.5 V 平滑门逐项（冻结 oracle §3，运动窗口径）

- 启动延迟 ≤300 ms：干净相 panel 新 278／291、正式 279（下行 0† 毛刺不计），
  Chi 下行新 295、正式 296／396；Chi 上行新 0† 不计、正式 401／601 超门。
  门整体未过（Chi 上行 V 延迟仍是瓶颈）。
- 停顿 0 次（运动窗，板端 SCORE 与主机分段一致）：8 条计分腿全 0。
  主机整轨 analyze_bm 计数（panel 新 0、panel 正式 4、Chi 新 6、Chi 正式 6／2）
  已逐项核对：全部为 V=1671 毛刺串落在 stand dwell 或停稳尾段所致
  （已实查 Chi 新：停稳后 V 输出 0、位置 0／127，1671 串持续 300–700 ms；
  panel 正式捕获同见 V=1671 且输出 0 的 BM 行），非巡航中停滞；
  与复核日口径一致，并列两种口径，不以任一单口径宣称通过。
- 整轨 CV ≤0.15：panel 新 0.042、panel 正式 0.066 通过；Chi 新 0.084 通过；
  Chi 正式两轮整轨 CV 毛刺污染，INCONCLUSIVE（分段 CV 0.018–0.065 通过）。
- jerk RMS ≤950：panel 新 245.5、panel 正式 381.5、Chi 新 308.4 通过；
  Chi 正式整轨 jerk 毛刺污染，INCONCLUSIVE（分段 jerk 117–344 通过）。
- 落点：停稳有效误差 8 条计分腿全部入容差（见 §4.2–4.4 各表）。
- 同步 spread >500 ms 判 FAIL：8 条计分腿中仅 panel 下行新 605／正式 695、
  Chi 上行新 614 等全部超门（panel 下行亦超 500）；整体仍 FAIL，与复核日结论一致。

## 5. 对比与分析

### 5.1 同场 A/B 对照（板端 SCORE，主机确认差 ≤1 ms）

| 口径 | panel 上 spread | panel 下 spread | Chi50 上 spread | Chi50 下 spread |
|---|---|---|---|---|
| 新固件（本轮 n=1） | 1100 | 605 | 614 | 646 |
| 正式同场（本轮） | 900 | 695 | 900／806（均值 853） | 751／650（均值 701） |
| 差（新 − 正式） | +200 | −90 | −239／−286 | −105／−4 |
| 复核日（2026-12-10，正式） | 1001 | 401 | 701 | 647 |
| L4（2026-12-09，正式） | 295／200／100 | 351／752／395 | 1101／1201／792 | 0／95／94 |

- 主端点 Chi50 上行：新 614 优于同场正式两腿（900、806），且优于复核日正式 701、
  优于 L4 全部 5 腿（701–1201）；是除 lead-fix 腿 610 外有记录以来最优 Chi50 上行 spread。
  但未进 500 ms 门，离线 in-sample 预测 309 ms 未复现（首腿残差见 §5.2）。
- Panel 上行新比正式差 200 ms：护栏（>300 ms）未触发，但方向为负；
  panel spread 本身方差极大（正式 panel 上行跨会话 100–1100 ms），n=1 不能区分
  固件效应与噪声，不作回退定论。
- Panel 下行、Chi50 下行：门外几何，行为应与正式一致；实测差 −90／−105／−4 ms，
  在轮次噪声范围内，与设计一致。

### 5.2 为什么首腿 spread 是 614 而不是预测的 309

新腿逐轴偏差 V −238／H +376／T −138（腿均值 6023）。相对正式组均值
（V −416／H −68／T +484）的位移：V +178（trim 预期 +416，兑现约 43%）、
H +444（trim 预期 −68，方向相反）、T −622（trim 预期 −484，超调 −138）。
正式同场腿的偏差 V −533／H +367／T +167 与 V −502／H +304／T +198：
**H 在今日三腿中均为最晚轴（+304～+376），而离线正式组 H 均值仅 −68**。
即今日存在会话级 H 晚到约 +370 ms，两固件共有、与 trim 无关。
可能机制（假说，未证实）：电池电压今日 50.2–50.6V（复核日 47.2–48.5V、
L4 约 44.4V），V 巡航随电压上升而 H 参考速度钳制在 900 counts/s 不变，
V 越快、H 相对越晚；PHASE 行 vV：panel 上行新 817／正式 815（同场一致），
Chi 上行新 725（trim 延长 V 参考所致）／正式 779／789。
此假说须多腿＋电压分层数据验证，**不据此单腿改 trim**（H trim 若按今日腿重导，
会把离线 5 腿的 H 均值从 −68 拉到 +370 附近，属于单腿过拟合）。
残差 std 142 ms 的口径下，单腿 spread 614 仍在合理波动内
（in-sample 5 腿残差 spread 为 196–461 ms；今日腿的残差 spread，
以新腿偏差计为 614，已是该分布的上尾，但 n=1 不能区分分布漂移与抽样波动）。

### 5.3 判定（spec §5 预注册）

- 主端点：Chi50 上行新 614 ms，未 ≤500 ms，但优于同场正式（900／806）→ **方向成立**。
- Kill 检查：无安全事件；Chi50 上行未差于正式；panel 差 +200／−90 ms，未超 300 ms 护栏；
  落点全入容差；无新固件独有的运动窗停顿或 CV／jerk 超门 → **Kill 未触发**。
- 结论：方向成立（preliminary），不作验收 PASS；不回滚（板留新固件）。

## 6. 异常记录

- PLAN REFUSED 2 次（新固件冒烟，首轮 home plan 被拒）：`PLAN REFUSED: stale gated start
  age=3`，与复核日同因（V=1671 成串恰在 plan 时刻令 gate age>2）；driver 变时延重试后成功，
  不计入结果。正式 A/B 四轮一次通过。
- V=1671 毛刺串：glitches_removed panel 新 37／正式 28、Chi 新 31／正式 26／21；
  段首毛刺触发 Chi 上行新固件 delay=0 与 panel 正式下行 delay=0（均不作延迟证据）；
  FinishMotion 读数在正式冒烟瞬时为 V=1671（1.5 s 后复读 849），停稳误差一律以 settles 为准。
- 恢复冒烟首段 V 堵转瞬态（已知现象，与复核日恢复冒烟同签名）：
  恢复新固件＋重启后首个 `seg:863,23,336,50`，V 输出 22 后归 0、位置全程 0，
  `TERMINAL WARN V retry-exhausted rem=863 tick=13770 stall`，H/T 正常到位（8／330），
  FinishMotion 时 V=0。立即重发同一指令：V 0→889（目标 863，误差 +26），无 WARN、outcome finish。
  判为重启后首规划瞬态，重试即恢复；机制未定位，列为待观察项，下次烧录后冒烟须复核。
- 烧录后首读全零瞬态三次（见 §3），复读正常，判已知现象。
- chi50-formal 首轮 BM 缺口 202 ms（§4.4），按 §10 已重跑；重跑轮缺口 0。
- Relay session 关闭：close 请求两次后 `relay.diag` 仍显示 session open；
  闲置超時 600 s 会自动拆除，无后续操作受影响，列为待观察项（桥接 teardown 需 2–7 s 的
  已知特性，见 alignment 合成；本次未见异常断开）。
- TF 段 1757／1758 内容未拉取（§10）；1759 为恢复后当前段。

## 7. 板末态与建议（待用户拍板，不自行执行）

- 板末态：新固件 `c65b1046…` 已恢复并冒烟通过（重试段 V +26／H −15／T −6，
  输出 0、无 FAULT），静止于约 (889,8,330)，TF 当前段 1759 未 rotate 拉取。
  停步汇报，等用户决定。
- 建议：
  1. **先多腿复核，不改 trim**：Chi50 上行每固件 n≥3 背靠背复跑，看 614 是否复现、
     H 会话级晚到（约 +370 ms）是否持续、panel 上行 +200 ms 是否为噪声。
     单腿结论不足以修订 trim（H trim 重导属过拟合风险）。
  2. 若 H 晚到持续且与电压相关：定向查 V 巡航 vs H 参考速度的电压分层
     （今日 50.2–50.6V 是迄今最高电压段），再决定 trim 是否须按电压分层，
     而非改固定值。
  3. V 启动延迟门（Chi 上行 401／601 ms）仍未解决，且与 spread 修正无关；
     若下一步要动 V 延迟，须另立 spec（编码器平台下限假说仍待独立真值验证，
     见测量路径 spec §1.3 的 Perplexity 结论）。
  4. Chi30／Chi100 同几何外推未测：trim 门在该档同样生效（harness 值已锁定），
     上板行为待后续轮次观察；本轮不跑。

## 8. 可追溯性

- Spec：`docs/superpowers/specs/2026-12-10-axis-offset-alignment-spec.md`；
  Plan：`docs/superpowers/plans/2026-12-10-axis-offset-alignment-plan.md`。
- 离线重算：`docs/superpowers/measurements/2026-12-10-measurement-path-offline-recalc.md`
  （commit `a077642`）。
- 补偿复核：`docs/superpowers/measurements/2026-12-10-compensation-recheck.md`
  （commit `f6cf5b3`）；补偿实施（本次 supersede）：`docs/superpowers/measurements/2026-12-09-start-stop-compensation.md`
  （commit `204e4c8`）。
- L4：`docs/superpowers/measurements/2026-12-09-l4-screening.md`。
- 证据：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/axis-offset-2026-12-10/`
  （captures／recon／score／driver.py／recon.py／axis-offset.bin）。
- 固件：新 `c65b1046263a191b736155f00c747b0910a214b8cf6d1539107f9e13f03bcea9`；
  正式 `20bcb4ac521a0bef0e3b8cd51ef666fc098029243e9f22be110c35cdae4d7d14`。
