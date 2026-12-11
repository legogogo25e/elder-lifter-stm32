# tgate 修订＋停稳最后入带：ABAB 12 批完成，panel 上行未过门、T 伪影本轮消除（2026-12-11，Refs #4）

**一句话结论：panel 上行新口径（最后入带）未过门——B 臂（hadv800＋tgate 修订）spread 中位 801 ms、5/6 超 500 ms 门，且劣于 A 臂中位 550.5 ms；T 伪影本轮消除——B 臂 Y 型 0/6、X 型 0/6、无楔限位、T 落点误差 −3..+8（容差 ±20），tgate 修订的 HOLD 语义成立，但 hadv800 剂量过头（H−V 中位 −754 ms）叠加 V 晚停稳，spread 反而恶化。**

- **批准与预注册**：用户 2026-12-11 22:44 HKT 批准两项：(1) tgate 修订立项；(2) 停稳定义改最后入带（oracle 变更）。落档 AGENTS §3＋spec §20（oracle）/§21（tgate 修订）＋plan §17，commit `94d321a` push 后远端下载逐字节 diff 6 档全一致，才改固件。
- **固件**：`6c7bbda2d3d3ecc49ba47657be1d5253b1b49ab74470fb4465fdadcf5830c63d`（104,760 B，Arm GNU 13.3.1，`Debug/` make all＋手动 objcopy）；rollback `8f16ea65…`（104,528 B，tgate 默认 0）bin 保留于证据目录且 SHA 核对一致。烧录 staging 首次失败（failed to allocate staging buffer），`flash_begin` 清 staging 后 `flash_file` 成功 stage=done，`swd.disconnect`。PI 全关、voltage_scale=1.0 冻结、trim/hadv/tgate 不烧入默认值（默认全 0）。
- **证据**：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/tgate-revision-2026-12-11/`（captures、hostscore、progress.md、重算/跑批脚本、bin）；数据集 `voltage-bin-collection/legs.csv` 现 396 腿（本轮新增 52 腿：冒烟 4＋ABAB 48，arm_class `tgate-rev-a`/`tgate-rev-b`/`smoke`，tgate 记入 notes，新口径列同步填）。TF 段范围约 2277–2287，收尾 rotate 至当前段 2288；中继优先（§10），TF 全量未拉。
- **抽查/全查声明**：历史重算全查（344 腿逐批原始 capture 重跑计分器），理由是 oracle 变更须证明已知失败仍失败、已知通过仍通过；板上每批 host 计分全查 4 计分腿、SCORE 交叉核对（mismatch 仅 v_jerk 估计器分歧 5 批各 1 处，host 为准，属 §10 已知分歧）；TF log 未逐段解析（中继为主链、TF 备份），标未测。

## 1. Oracle 变更：停稳改最后入带（spec §20）

- 新定义：停稳时刻＝最后一次进入终值 ±2 counts 带且持续 ≥500 ms 的入带时刻；窗口末最后入带 <500 ms 判未停稳。2026-12-11 22:44 HKT 起为主口径，首次入带（first-dwell）并列报告；历史报告结论不回溯改写。
- 计分器 TDD RED 先行：`tools/test_settle_last_entry.py` 旧口径捕获 X 型穿带（index 5）失败，实施 `panel_score.py` `settle()`＝最后入带＋`settle_first_dwell()` 旧口径双字段、`analyze_bm.py` 同步后 GREEN 5/5。板端 SCORE 仍输出首次入带，host 交叉核对按旧口径同口径比较，host 最后入带为权威。
- 数据集重算（全查）：344/344 腿有原始 capture 可重算，缺原始序列 0 腿；新列 `settle_v/h/t_last_ms`、`spread_last_ms`、`spread_all_last_ms`、`settle_recalc_source` 入 `legs.csv`，旧列逐格零改动（与重算前备份逐格比对 diff=0）；重算首次入带 spread 与旧列 `spread_ms` 344/344 一致（≤1 ms）；新口径仅 4 条 X 型腿 spread 改变（kp1-b1 11265→1096、hadv1-a6 11165→396、vki1-b1 10865→296、vbin48-b6 10864→200，与 §19.1 离线重算一致），其余 340 腿不变，Y 型 6 腿与 tg1-b1 kill 腿新口径仍 >3000 ms——oracle 自测成立。

## 2. tgate 修订实施（spec §21）

- 语义：tgate=1 且 T stall 窗（1 s 进度 ≤2 counts）非终端资格时恒 HOLD——不锁 done、不扣 REDRIVE budget、不升/不施加 boost、不判 retry-exhausted，保持巡航＋P duty 跟随参考；终端资格成立或 tgate=0 时与现行逐 tick 等价（终端 DONE/REDRIVE/retry-exhausted 不变）。policy helper `cc_t_stall_action`/`cc_t_boost_allowed`，代码范围 `Actuator_Control.c/.h`。
- TDD：扩展 `tools/test_t_done_gate_policy.py` RED（新 API 缺失编译失败）→GREEN 6/6；全量 host 26/28 过，`test_identify_stage0` 导入与 `test_replay_gated` 缺数据为既有失败。`Actuator_Control.c` CRLF 668 不变、未整档翻转。
- 开工核实（不假设）：Geek online、relay session open、TF 段 2275、板静止 0/4587/120、输出 0、变量全中性、无 FAULT/WARN（captures/precheck.log，探測窗内 BMS 未测）。烧后 tgate 回显与 pid 打印正常（captures/postflash.log）。
- 冒烟 smoke-tg2（A 配置，不计分）：panel 上行 spread 新/旧 695/695、Chi50 上行 692/692，落点入容差、无 WARN/FAULT、KILL none，BMS 48.56→48.54 V。

## 3. ABAB 12 批逐批数据（新口径为主、旧口径并列；本轮双口径逐腿相等）

配置：两臂 htrim450/ttrim100、PI 关、vscale=1.0；A hadv450/tgate0，B hadv800/tgate1（修订）。每批 valid=True、SCORE=4、运动段 BM 缺口 >200 ms 为空；BMS 为批内读数（缺失标未测，逐腿入数据集）。

| 批 | panel 上行 spread 新/旧（err V/H/T，Tmax） | panel 下行 | Chi50 上行 | Chi50 下行 | BMS | HOLD/DONE-still/REDRIVE（T） | kill |
|---|---|---|---|---|---|---|---|
| tg2-a1 | 946/946（-37/7/10，344） | 190 | 751 | 94 | 48.54→48.52 | 0/0/2 | none |
| tg2-b1 | 750/750（1/-12/8，371） | 395 | 752 | 192 | 48.53 | 3/0/0 | none |
| tg2-a2 | 656/656（15/-8/8，373） | 100 | 752 | 442 | 48.51→48.50 | 0/0/3 | none |
| tg2-b2 | 451/451（15/-5/1，374） | 695 | 855 | 200 | 48.49 | 3/0/0 | none |
| tg2-a3 | 394/394（-11/-6/2，371） | 100 | 855 | 94 | 48.48 | 0/0/1 | none |
| tg2-b3 | 1352/1352（0/-12/4，377） | 495 | 503 | 94 | 48.47 | 2/0/0 | none（home 段 WARN H overshoot，记录继续） |
| tg2-a4 | 445/445（-8/-9/2，374） | 340 | 660 | 100 | 48.46→48.45 | 0/0/2 | none |
| tg2-b4 | 646/646（-16/-14/6，375） | 652 | 656 | 197 | 未测 | 3/0/0 | none |
| tg2-a5 | 752/752（20/5/7，376） | 100 | 495 | 443 | 未测 | 0/0/0 | none（首跑服务重啟中斷，整批重跑） |
| tg2-b5 | 1153/1153（8/-7/2，375） | 505 | 752 | 200 | 48.42 | 0/0/0 | none |
| tg2-a6 | 445/445（0/-5/3，376） | 190 | 760 | 100 | 未测 | 0/0/0 | none |
| tg2-b6 | 852/852（-19/-3/-3，377） | 646 | 952 | 100 | 48.41 | 0/0/0 | none |

逐腿全字段（V 延迟/CV/jerk/停顿、停稳时刻、落点、巡航、BMS）见数据集 legs.csv 本轮 52 腿与证据 hostscore/progress.md。V 平滑全批过门（延迟 ≤400 ms、CV ≤0.052、jerk ≤659、停顿 0）；落点全批入容差（T err −7..+10）。

## 4. 判据判定

- **主判据（panel 上行 spread 中位对 500 ms 门，新口径）未过**：A 中位 550.5 ms（946/656/394/445/752/445，均值 606.3，超门 3/6）；B 中位 801 ms（750/451/1352/646/1153/852，均值 867.3，超门 5/6）。旧口径逐腿与新口径相等，中位同值。B 中位、均值、超门占比三项均劣于 A——hadv800 组合干预在本轮样本判失败，不宣称改善。构成：B 臂 H−V 中位 −754 ms（A −294 ms），hadv800 使 H 相对 V 过早；T−V 中位 B −698 ms（A −550.5 ms）；spread 由 V 晚停稳决定（b3/b5/b6 V 停稳最晚，b5 CV 0.052/jerk 659、b6 CV 0.044/jerk 455，V 终端蠕行变异）。§19.2 剂量反应预测（hadv800 再提前约 235 ms、spread 约 470 ms）未复现——当时 H 仍晚（H−V +295 ms），本轮 A 臂 H−V 已为 −294 ms，基线漂移（电压 48.8→48.4 V 量级与轮次差异）使剂量方向反转，如实记录、不单独归因。
- **次判据（Chi50 上行不恶化）部分成立**：A 中位 751.5 ms、B 中位 752 ms，B 不劣于 A+100 ms 成立；但 B 中位 ≤500 ms 不成立（两臂均约 750 ms，T−V 中位约 −560..−650 ms，T 早到主导，与 hadv/tgate 几何门控预期同分布一致）。Chi50 上行今晚整体劣于历史轮次（约 400–600 ms 量级），原因未测、不归因。
- **T 伪影消除（本轮样本）**：B 臂 panel 上行 Y 型 0/6（Tmax 371–377 全达中间锚点区、非终端 DONE-still 0、HOLD 事件 b1/b2/b4 各 3 次、b3 2 次后正常跟随）、X 型 0/6（双口径差 0）、新口径 spread 无 >3000 ms 腿、无楔限位（对照首版 b1 err_t +119 kill）。A 臂本轮亦 Y/X 均 0/6，故伪影消除不能单独归因 tgate 修订；但 HOLD 机制在 B 臂 4/6 批实际触发且无 budget/boost 升级副作用，修订语义上板成立。
- Kill 全程未触发（tg2-b3 的 TERMINAL WARN H overshoot rem=32 发生在 Chi home 段，按 spec home WARN 记录继续；计分段 WARN/FAULT 0）。

## 5. 收尾与未测项

- 板置中性回读：hadv=htrim=ttrim=tgate=0、Kp_v=Ki_v=0、mask=2、voltage_scale=1.000、piform 0；静止 0/4584/122、输出 0、无 FAULT/WARN（captures/final-state.log、pre-shutdown.log）；最后实测 BMS 48.41 V（tg2-b6，收尾/关机前探測窗内无 BMS 行）；固件 `6c7bbda2…`（tgate 默认 0＝现行行为）。
- **关机已执行**（用户 2026-12-11 23:25 HKT 追加安排，取代原「未关机」收尾；AGENTS §11）：TF rotate 备份至段 2289（不拉全量）后，静止 0/4584/122、输出 0 前提下经 debug 串口发 `pwr:`，固件打印 `trigger power switch`／`Lifter power off` 后 BM 停止（captures/shutdown.log），关机后 relay 探測无 BM，与断电预期一致。恢复需用户手动开机；TF 段 2289 尾部关机打印待开机后补核。
- 未测：TF log 逐段解析（中继主链）；tg2-b4/a5/a6 批 BMS（批内无 BMS 行，逐腿标未测）；Chi50 上行今晚劣化原因；V 终端晚停稳（b3/b5/b6）机制；L4/final test/带载未跑。
- 待裁决：(1) hadv 剂量回退/重标定（800 判过头，450 基线亦漂移，是否以 H−V 中位归零为目标重扫剂量）；(2) tgate 修订是否保留为默认开（本轮机制成立、无副作用，但伪影消除未单独归因）；(3) Chi50 上行 T 早到（T−V 约 −600 ms）是否另立项；(4) V 晚停稳变异是否诊断。
