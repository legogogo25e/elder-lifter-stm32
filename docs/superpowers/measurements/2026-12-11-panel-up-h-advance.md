# panel 上行 H 参考提前 A/B（2026-12-11）

- **Refs**：#4
- **预注册**：spec §17（commit `0621e7a`）/ plan §14，先 commit+push+远端下载逐字节 diff 核对一致才改固件；实施 commit `b84f4dd` 同样远端核对一致。
- **固件**：新 `3fba199f1a3a00fffcf653d869bb8c4dd52f741adf6ca30f71b3f7db3808b7ca`（104,160 B，Arm GNU 13.3.1 全量重编，`Debug/` make all＋手动 objcopy）；回滚 `b1af9a8b…`（103,808 B）与 `35fedca2…` bin 保留于证据目录且 SHA 核对一致。新增运行时变量 `hadv:`（默认 0＝旧行为，钳制 0..800，几何门控 V 上行且 H 终端腿 ≥1400 counts，hadv 不进 extend），PI 全关、voltage_scale=1.0 冻结。
- **证据**：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/panel-up-h-advance-2026-12-11/`（`offline_quantify.py`/`offline-quantify.txt`、`red-output.txt`/`green-output.txt`/`host-tests.txt`、captures/、legs.csv 52 腿含冒烟、progress.md 逐批中文进度）。中继优先（AGENTS.md §10），host 计分权威、板端 SCORE 参考；TF 段 2239（冒烟/A/B 开始，rotate 前段 2238）→运行中自动 rotate→收尾 rotate 至 2248（`20261211-210254-00002248.LOG`），未拉 TF 全量。
- **抽查/全查声明**：离线量化全查（168 腿＋lead-trim 48 腿 panel 上行构成、12 批 BM 终端遍历逐样本 cap 对照，理由：剂量由分布决定）；A/B 48 计分腿 host 计分全查（逐腿三轴停稳齐全、无 INCONCLUSIVE、delay/CV/jerk/停顿/落点全查，理由：主判据分布判读）；原始 BM 行抽查（每批 config 回显、PHASE 行、SCORE 行、WARN/FAULT 全文 grep）；TF 段未逐段解析（备份链，标未测）。

## 1. 一句话结论

**hadv=450 使 panel 上行 H−V 中位由 A 臂 300 ms 压至 B 臂 100 ms，剔除 T 假早停稳伪影后 spread 中位 695→400.5 ms 过 500 ms 门，但含伪影口径中位 676 ms 未过门（B 臂 6 腿中 2 腿伪影，伪影率高于历史 2/42），故 panel 上行只能判「剔伪影口径过门、含伪影口径未过门」，不宣称无条件过门；Chi50 上行 B 中位 399.5 ms 保持过门且不劣于 A（444 ms）。**

## 2. 离线量化（详见 spec §17.1）

- panel 上行 H 终端构成（trim 12 批 BM 全查）：axisH=t_raw 约 12700 ms 恒定、vH=900 counts/s，H 进入 cap 区（rem≤1400）时刻 A/B 同约 11.186 s，cap 区遍历 4.36–4.66 s 且区内 duty 逐样本全绑定 cap 公式 `13+rem×0.016`；trim 不移动 zone 入口，须 H 参考本身提前。
- 剂量：hadv=450 不进 extend→axisH −450、vH 900→933（板上 PHASE 行核对：B 臂 leadH 3025、extend 2575、vH=933、vV=790，与 A 臂 extend/t_phase/vV 同级），预计 zone 入口提前约 390 ms；离线平移预测 B 口径 spread 中位约 311 ms。实测 H−V 中位改善 200 ms（均值改善约 217 ms），小于预测——当日 A 臂 H−V 中位仅 300 ms（§16 B 臂 600 ms），基线偏移随电压漂移（当日 48.78–48.94 V，已低于 trim 导出 bin 49.15–49.75 V），结论只对当前电压附近成立、不得外推。

## 3. 实施与冒烟

- TDD：`tools/test_h_advance_policy.py` RED 先行（函数不存在编译失败）→GREEN 4/4（hadv=0 等价现行；450 时仅 panel 上行 axisH −450/vH 933，其余三几何逐数值不变；钳制 0..800）；全量 26 个 `tools/test_*.py` 中 24 过，`test_identify_stage0` 以 `PYTHONPATH=.` 17/17 过，`test_replay_gated` 缺数据文件失败（既有，未触 Actuator 代码，标未测）。行尾：Actuator_Control.c CRLF 668 不变/LF 1781→1806、.h CRLF 60 不变、Debug_Serial.c 全 LF；diff 45 插入 1 删除，无整档翻转。
- 烧录：`swd.connect` profile_ok；`flash_file` 首次 staging 分配失败，`flash_begin` 清 staging 后重烧，invoke 超时后轮询 `flash_status` program→done；`swd.disconnect`。烧后探板 hadv=0/trim 0/增益 0/mask=2、静止 0/4594/124、输出 0、无 FAULT/WARN。
- 冒烟 hadv=0、trim 450/100（不计分）：panel 上/下 1453/495、Chi50 上/下 295/197 ms；panel 上行 H−V 296 ms、T 早 V 1157 ms 为 spread 主因；delay ≤400、CV ≤0.062、jerk ≤293、停顿 0、落点全入容差、无 WARN/FAULT、BMS 未测。无 kill，进 A/B。

## 4. A/B 结果（ABAB 12 批 48 腿，无 kill/WARN/FAULT）

逐批 spread（ms，host 口径；两臂 trim 450/100，A hadv=0、B hadv=450）：

| 批 | panel 上 | panel 下 | Chi50 上 | Chi50 下 | BMS V |
|---|---|---|---|---|---|
| smoke-hadv0（不计分） | 1453 | 495 | 295 | 197 | 未测 |
| hadv1-a1-hadv0 | 1095 | 295 | 396 | 304 | 48.94/48.92 |
| hadv1-b1-hadv450 | 751 | 596 | 399 | 0 | 48.92/48.90 |
| hadv1-a2-hadv0 | 505 | 301 | 92 | 94 | 48.90/48.88 |
| hadv1-b2-hadv450 | 601 | 400 | 400 | 95 | 48.89 |
| hadv1-a3-hadv0 | 695 | 195 | 396 | 89 | 48.86 |
| hadv1-b3-hadv450 | 9563（T 伪影） | 94 | 492 | 95 | 48.85 |
| hadv1-a4-hadv0 | 505 | 100 | 693 | 189 | 未测 |
| hadv1-b4-hadv450 | 100 | 195 | 396 | 86 | 未测 |
| hadv1-a5-hadv0 | 1156 | 195 | 492 | 101 | 48.80 |
| hadv1-b5-hadv450 | 200 | 194 | 488 | 95 | 未测 |
| hadv1-a6-hadv0 | 11165（T 伪影） | 189 | 605 | 0 | 未测 |
| hadv1-b6-hadv450 | 10464（T 伪影） | 501 | 399 | 452 | 48.80/48.78 |

分组判读（每臂 n=6；伪影＝spread >3000 ms 的 T 假早停稳量测伪影）：

| 组 | A 中位（含/剔伪影）/超门（剔） | B 中位（含/剔伪影）/超门（剔） | H−V 中位 A→B |
|---|---|---|---|
| panel 上行（主判据） | 895/695，5/5 | 676/**400.5**，2/4 | 300→100 |
| Chi50 上行（次判据） | 444/444，2/6 | **399.5**/399.5，0/6 | 0→0 |
| panel 下行 | 195，0/6 | 297.5，2/6 | 0→−97.5 |
| Chi50 下行 | 97.5，0/6 | 95，0/6 | 97→43 |

- **主判据双口径**：剔伪影 B 中位 400.5 ms 过门、均值 413 对 A 791、超门 2/4 对 5/5，分布支持；含伪影 B 中位 676 ms 未过门。伪影 3/12 腿（A 1、B 2）远高于历史 panel 上行 2/42＋trim 轮 1/12，当日 T 停稳散布异常大（非伪影腿 T−V 亦见 −656..+601 ms），spread 剩余绑定已转为 T 散布而非 H 晚到（B 臂 H−V 中位 100 ms、6 腿 −100..+296）。按预注册双口径报告，不宣称无条件过门；是否补样本或处理 T 伪影口径待用户裁决。
- **次判据通过**：Chi50 上行 B 中位 399.5 ms 过门、0/6 超门，不劣于 A（444 ms、2/6 超门）；门控使 Chi plan 不变，符合预期。
- V 平滑两臂同级：delay A 271–400/B 271–400 ms，CV 最大 0.088/0.068，jerk 最大 645/677，停顿 0；无 V 平滑恶化、无起步粘滞尾事件。落点全入容差（panel 上行 H err A −7..+22、B −11..+13，容差 ±30；Chi 上行 H err 恒 −23、Chi 下行 V err 恒 −89，均为既有贴边、两臂相同）。
- 中继健康：每批运动段 BM 缺口 >200 ms 为 0 批（b5 批 max_gap 501 ms 为静止段缺口，host valid=True、SCORE mismatch=0），0 重启/panic，0 WARN（home 与计分段均无），0 FAULT。电压逐批记录 8/12 批（48.78–48.94 V），4 批 BMS 未出现标未测。

## 5. 收尾与未决

- 板置中性回读确认（captures/final-state.log）：hadv=htrim=ttrim=0、Kp_v=Ki_v=0、mask=2、voltage_scale=1.000、piform 0；静止 0/4593/122、输出全 0、无 FAULT/WARN；中继 session open；TF 当前段 2248；最后实测电压 48.79 V；未关机。板上固件为新 `3fba199f…`，hadv/trim 默认 0 行为等同旧固件。
- 待裁决：(i) panel 上行含伪影口径未过门——补样本、T 散布/伪影专项、或接受剔伪影口径；(ii) hadv=450/htrim=450/ttrim=100 是否改烧入默认值（当前电压 48.78–48.94 V 已低于导出 bin，改默认前建议充电回 bin 内复核）；(iii) bin 外电压、带载、L4、final test 均未跑。
- 未测/未做：TF 逐段解析、test_replay_gated 数据文件缺失项、hadv 其他剂量（单剂量预注册，不步进）。
