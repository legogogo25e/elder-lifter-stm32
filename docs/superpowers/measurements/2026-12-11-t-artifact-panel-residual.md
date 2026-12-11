# T 假早停稳诊断与 panel 上行残余：tgate＋hadv800 A/B 首批 kill 停步（2026-12-11，Refs #4）

**一句话结论：T 伪影主因是控制侧 T stall-done 误锁（6/10 腿），panel 上行未过门且本轮 A/B 在 B 首批触发 kill 停步——tgate 阻止误锁后走既有 REDRIVE boost 升级，T 破粘冲至 381 硬限位楔住、落点误差 +119；主判据未判定，等裁决修法。**

- **预注册**：spec §19/plan §16，commit `d602445`，push 后远端下载逐字节 diff 一致才实施。
- **固件**：新 `8f16ea65ffd276468ff0c4e7226432e903091406cfe6e3a0e72704538f0bb736`（104,528 B，Arm GNU 13.3.1，`Debug/` make all＋手动 objcopy）；回滚 `3fba199f…`（104,160 B）bin 保留于证据目录且 SHA 核对一致。新增运行时变量 `tgate:`（默认 0＝现行行为，钳制 0..1），PI 全关、voltage_scale=1.0 冻结、trim/hadv 不烧入默认。烧录 staging 首次失败，`flash_begin` 清 staging 后 `flash_file` 成功（stage=done，SHA 核对），`swd.disconnect`。
- **证据**：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/t-artifact-panel-residual-2026-12-11/`（诊断脚本/输出、captures、hostscore、progress.md、bin）；数据集 `voltage-bin-collection/legs.csv` 现 344 腿（本轮新增 12 腿，arm_class `tgate-a`/`tgate-b`/`smoke`，tgate 记入 notes，不计电压档覆盖）。TF 段范围 2271–2273，收尾 rotate 至当前段 2274；中继优先（§10），TF 全量未拉。
- **抽查/全查声明**：离线诊断全查（332 腿数据集 panel 上行 83 腿逐腿重算 T 序列＋伪影 10 腿原始捕获核对），理由是成因决定改控制还是改口径；板上每批 host 计分全查 4 计分腿、SCORE 交叉核对 mismatch=0；TF log 未逐段解析（中继为主链、TF 备份），标未测。

## 1. T 伪影逐腿诊断（全查）

伪影（spread>3000 ms）共 10 腿，全部在 panel 上行（10/83），其余三组 0/249。分两型：

| 型 | 腿 | T 序列事实 | 成因 |
|---|---|---|---|
| Y 早停锁 done（6/10） | trim1-b2-ht450、hadv1-b3/b6、vbin48-a5/b5/b7 | T 蠕至 255–280（终值 261±20 带内）后输出归零再未驱动，Tmax 255–280，中间锚点 375 从未到达；事件均为 `GLITCH DONE T rem=-8..-19 still`（约 7.5 s）；8–15 s 非零输出样本 0/70 | 控制侧：T stall 窗（1 s 进度 ≤2 counts）且对**最终**目标 \|rem\|≤容差即锁 `b1_done`，不看参考是否进终端腿；done 恢复只在 \|rem\|>容差时触发。正常腿同窗 rem 约 -36 走 REDRIVE 继续至 323–380 |
| X 计分口径（4/10） | kp1-b1、vki1-b1、hadv1-a6、vbin48-b6 | T 正常升至 352–376 再返回，途中慢速穿过终值±2 带持续 ≥500 ms | host 计分器「首次进入终值±2 持续 ≥500 ms」记停稳，之后 T 离开终值带约 10 s；按最后入带重算 spread 为 1096/296/396/200 ms |

- 编码器平台不是主因：Y 型输出归零后 T 真停，是真停被锁、不是读数骗过；X 型是慢速穿带被首次入带定义捕获。
- 伪影率随轮次/电压/臂别：PI 历史轮 2/42（全 X 型，49.35–49.7 V）、lead-trim 1/13、hadv 3/13、voltage-bin 4/15（48.61–48.65 V 及未测）；Y 型按臂 B 4/13、trim-only 1/12、A 1/14、PI 历史 0/42。电压下降与 trim/hadv 配置混杂，不单独归因；方向与 T 蠕速变慢、stall 窗在越过容差带上沿前触发一致。
- 修法选项：(i) 控制侧门控（本轮采用，见 §3，首批 kill）；(ii) 计分侧改最后入带停稳定义——**冻结 oracle 变更，须用户裁决，本轮未改计分器**；(iii) 提高 T 蠕速/boost，治标且改终端手感，不取。主因是控制侧，故未停步等口径裁决；X 型残余约 1/20 腿量级，报告双口径。

## 2. panel 上行残余分解（B 臂 hadv450）

- hadv 实际提前量：trim-only→B，H cap 区入口（H≥4003）11.086–11.186 s→10.685–10.789 s，提前约 500 ms（剂量 450、vH 900→约 933）；cap 区遍历 4.30–4.76 s 两臂同量级（cap 公式绑定）；H 停稳中位 15944→15642 ms，净提前 302 ms，剂量反应 0.67 ms/ms。trim 延长 phase 使 V 停稳约 15141→15447 ms，抵消部分 H 提前（§16 已知取舍）。
- 与 hadv 轮剔伪影中位 400.5 ms 对照：voltage-bin B 剔伪影中位 704 ms（n=4 对 n=4，剔除口径相同）；差异构成 T 停稳中位 15070 vs 15442 ms（T 早约 372 ms，T−V 中位 -460 vs -100）、H 晚约 100 ms、V 同量级；电压 48.61–48.70 vs 48.80–48.92 V。残余主项是 T 相对早到＋H 仍晚（H−V 剔伪影中位 +295 ms），spread 由 H−T 决定。
- 再压约 250 ms 剂量：按 0.67 ms/ms 需 hadv 再 +373，setter 上限 800，取 hadv=800（预计 H 再提前约 235 ms、spread 中位约 470 ms，裕量薄）。ttrim 负步进延后 T 无剂量反应数据，不取。

## 3. 实施与板上结果（kill 停步）

- TDD：`tools/test_t_done_gate_policy.py` RED 先行（新 API 缺失编译失败），实施 `t_done_gate` 变量＋`cc_t_done_allowed(terminal_eligible)` 门控 T stall-done（`Actuator_Control.c/.h`＋`Debug_Serial.c` 仅 `tgate:` 解析）后 GREEN 3/3；全量 host 25/27 过，`test_identify_stage0` 导入与 `test_replay_gated` 缺数据为既有失败。源码混合行尾改后核对：Actuator_Control.c CRLF 668 不变、LF 新增 19 行，未整档翻转。
- 上板前核实：Geek online；relay session idle closed，桥重启读新 token 文件后重开（token 不入报告/仓）；板静止 0/4590/120、输出 0、无 FAULT/WARN、变量中性；TF rotate 至段 2271。烧后 `tgate?/tgate:1/0` 回显正常、pid 打印含 `t_done_gate=0`。
- 冒烟 smoke-tg0（A 配置，不计分）：panel 上行 spread 847、Chi50 上行 605，落点入容差、无 WARN/FAULT、KILL none，BMS 48.61→48.59 V。
- A/B（ABAB 预注册 12 批，实际跑 A1/B1 即 kill）：

| 批 | 配置 | panel 上行 spread（V/H/T 停稳相对 ms） | panel 下行 | Chi50 上行 | Chi50 下行 | BMS | kill |
|---|---|---|---|---|---|---|---|
| tg1-a1 | hadv450/tgate0 | 852（15773/15773/14922，err 9/-4/6） | 201 | 396 | 190 | 48.59→48.57 V | none |
| tg1-b1 | hadv800/tgate1 | 5158（15573/15774/10617，err 12/-12/**+119**） | 952 | 605 | 95 | 48.55 V | **err_t +119＋TERMINAL WARN** |

逐腿全字段见数据集 legs.csv（本轮 12 腿）与证据 hostscore/progress.md；每批 valid=True、SCORE=4、mismatch=0、运动段 BM 缺口 ≤200 ms 为空。

- **Kill 机制（tg1-b1 panel 上行原始捕获全查）**：T 在 286 counts 粘滞（7.0–9.5 s），stall 窗两度 REDRIVE（rem=-25/-26，budget 2→0，boost 升至约 69 duty）；破粘后 T 冲至 381 硬限位（10.5 s），out -60..-80 持续约 3 s 仍楔住不动；budget 已耗尽，`TERMINAL WARN T retry-exhausted rem=-120 stall`（tick 350801），T 不再驱动返回，落点 +119。panel 下行 T 恢复（err +3），机器未损坏迹象。**结论：tgate 阻止误锁的方向成立（T 未在 261 带内锁 done、确实继续跟随参考），但「走既有 REDRIVE」把 budget 耗在非终端粘滞上且 boost 升级过冲楔限位——门控须同时改 stall 分支的 budget/boost 语义（如非终端 stall 不耗 budget、不升 boost、只保持驱动），属新方案，须重新预注册后实施。**
- 主判据（panel 上行 spread 中位对 500 ms 门，双口径）与次判据（Chi50 上行不恶化）**未判定**：每臂仅 1 腿，B 腿为 kill 腿。hadv800 的 H 提前量本批 H 停稳 15774 ms 与 A1 15773 ms 同刻，单样本不作剂量结论。

## 4. 收尾与未测项

- 板置中性回读：hadv=htrim=ttrim=tgate=0、Kp_v=Ki_v=0、mask=2、voltage_scale=1.000、piform 0；静止 0/4587/120、输出 0、无 FAULT/WARN（captures/final-state.log）；最后 BMS 48.55 V；TF 当前段 2274；固件 `8f16ea65…`（tgate 默认 0＝现行行为）；未关机。
- 未测：TF log 逐段解析（中继主链）；hadv800 剂量反应（kill 前仅 1 腿）；tgate 修订方案（budget/boost 语义）未实施；X 型计分口径修正待用户裁决；L4/final test/带载未跑。
- 待裁决：(1) tgate 修订方案是否立项（非终端 stall 不耗 budget/不升 boost）；(2) X 型停稳定义是否改最后入带（oracle 变更）；(3) hadv800 是否保留为后续剂量。
