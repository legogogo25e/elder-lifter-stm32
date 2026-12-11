# 停稳时刻分解诊断＋轴间固定偏移对齐 A/B（2026-12-11）

- **Refs**：#4
- **诊断与预注册**：spec §15（诊断，commit `1529a53`）/ §16（预注册，commit `bf3a70a`），plan §12/§13；均先 commit+push+远端下载逐字节 diff 核对一致才上板。
- **固件**：新 `b1af9a8ba37a8960d1845acc68f62cf1579c77a9ed8203a28e2a69f1eb2f1b4f`（103,808 B，commit `6c5cca7`＋换行恢复 `9c9d9ca`，复编译 SHA 不变）；回滚 bin `35fedca2…`（103,184 B）保留于证据目录且 SHA 核对一致。新增运行时变量 `htrim:`/`ttrim:`（默认 0/0＝旧行为），PI 全关（Kp_v=Ki_v=0、mask=2、piform 0）、`voltage_scale=1.0` 冻结。
- **证据**：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/settle-decomposition-2026-12-11/`（`diagnose.py`/`diagnosis.json`/`legs_decomposed.csv` 168 腿、`sensitivity.txt`、`red-output.txt`、captures/、legs.csv 52 腿含冒烟、progress.md 逐批中文进度）。中继优先（AGENTS.md §10），host 计分权威、板端 SCORE 参考；TF 段 2221→2223（冒烟）→2224（A/B 开始）→运行中自动 rotate→收尾 rotate 至 2232（`20261211-200023-00002232.LOG`，dropped_records=0），未拉 TF 全量。
- **抽查/全查声明**：诊断 168 腿全查（理由：路线裁决须全样本；三轴停稳齐全 168/168，spread 复算 167/168 与 host 一致，1 腿 traveled 口径差异与 2 腿 T 假早停稳伪影逐项标注）；A/B 48 计分腿 host 计分全查（逐腿三轴停稳齐全、无 INCONCLUSIVE、delay/CV/jerk/停顿/落点全查，理由：主判据分布判读）；原始 BM 行抽查（每批 config 回显、SCORE 行、WARN/FAULT 全文 grep）；TF 段未逐段解析（备份链，标未测）。

## 1. 一句话结论

**诊断指向固定偏移对齐（H 系统性晚到、T 完美对齐预算补不上门）；htrim=450/ttrim=100 的 B 臂 Chi50 上行 spread 中位 346 ms 过 500 ms 门（A 臂 404 ms 同日亦过门，中位改善 58 ms 未达预注册 100 ms 步进门槛，故不步进 600 档），Chi 下行与 panel 下行改善约 300–430 ms，panel 上行仍 701 ms 未过门——偏移对齐方向成立但 panel 上行 H 终端 cap 遍历是剩余绑定约束。**

## 2. 离线诊断（168 腿，不跑板；详见 spec §15）

| 组（n=42/组） | spread 中位，超门 | 最晚轴 V/H/T | H−V 中位 | T−V 中位 | T 完美对齐中位 | 固定偏移对齐中位（留一） |
|---|---|---|---|---|---|---|
| Chi50 上行 | 600，32/42 | 0/26/16 | +512 | +101 | 512（−88） | 306（308） |
| Chi50 下行 | 304，6/42 | 8/34/0 | +302 | 0 | 302（−2） | 202（202） |
| panel 上行 | 801（剔 2 伪影 753），38/42 | 1/39/2 | +601 | −98 | 601（−200） | 398（400） |
| panel 下行 | 505，24/42 | 2/35/5 | +505 | +100 | 505（0） | 216（218） |

- T 方差份额最大但中位位置居中，完美对齐预算 −88 ms 补不上主判据缺口，T 估计器路线不启动；固定偏移预算 −294 ms 足够，裁决走偏移对齐。
- Trim 数值源于 49.15–49.75 V 单 bin 残余偏移；bin 外未测。旧门控 trim（V−416/H−68/T+484）数值不复用，新变量修正其生效后的残余。

## 3. 实施与冒烟

- TDD：`tools/test_lead_trim_policy.py` RED 先行（函数不存在编译失败，`red-output.txt`）→实施至 GREEN 5/5；受影响 host 测试（phase/axis-offset/velocity-pi 系列/voltage-scale）全过；全量 25 个 `tools/test_*.py` 中 23 过，`test_identify_stage0` 以 `PYTHONPATH=.` 跑 17/17 过，`test_replay_gated` 因缺数据文件失败（未触 Actuator 代码，与本次改动无关，标未测项）。
- 编译：`Debug/` 下 `make all`＋手动 objcopy，103,808 B。烧录：`swd.connect` profile_ok；`flash_file` 首次 staging 分配失败，`flash_begin` 清 staging 后重烧，invoke 超时后轮询 `flash_status` program→verify→done；`swd.disconnect`。烧后探板 trim=0/0、增益 0、mask=2、静止 0/4590/121、输出 0、无 FAULT/WARN。
- 冒烟 trim=0（不计分）：panel 上/下 700/701、Chi50 上/下 796/404 ms，delay ≤400、CV ≤0.065、jerk ≤299、停顿 0、落点全入容差、无 WARN/FAULT，与基线同级。

## 4. A/B 结果（ABAB 12 批 48 腿，无 kill/WARN/FAULT）

逐批 spread（ms，host 口径）：

| 批 | panel 上 | panel 下 | Chi50 上（主判据） | Chi50 下 | BMS V |
|---|---|---|---|---|---|
| smoke-trim0（不计分） | 700 | 701 | 796 | 404 | 未测 |
| trim1-a1-ht0 | 1101 | 601 | 406 | 742 | 49.12 |
| trim1-a2-ht0 | 700 | 806 | 701 | 555 | 49.07 |
| trim1-a3-ht0 | 1001 | 805 | 400 | 443 | 未测 |
| trim1-a4-ht0 | 200 | 699 | 510 | 452 | 未测 |
| trim1-a5-ht0 | 1095 | 752 | 401 | 451 | 未测 |
| trim1-a6-ht0 | 1096 | 601 | 401 | 748 | 49.01/48.99 |
| trim1-b1-ht450 | 701 | 296 | 296 | 189 | 49.10 |
| trim1-b2-ht450 | 10464（T 假早停稳伪影） | 100 | 95 | 301 | 49.06 |
| trim1-b3-ht450 | 795 | 605 | 395 | 195 | 49.04 |
| trim1-b4-ht450 | 396 | 300 | 596 | 197 | 未测 |
| trim1-b5-ht450 | 701 | 346 | 400 | 195 | 49.01/49.00 |
| trim1-b6-ht450 | 701 | 201 | 101 | 100 | 49.00/48.98 |

分组判读（每臂 n=6）：

| 组 | A 中位/均值/超门 | B 中位/均值/超门 | 中位差 |
|---|---|---|---|
| Chi50 上行（主判据） | 404/470/2/6 | **346/314/1/6** | −58 |
| Chi50 下行 | 504/565/3/6 | **195/196/0/6** | −309 |
| panel 上行 | 1048/866/5/6 | 701/2293（剔伪影均值 659）/5/6 | −347 |
| panel 下行 | 726/711/6/6 | **298/308/1/6** | −428 |

- **主判据过门但步进条件未满足**：B 中位 346 ≤500 且超门占比、均值均优于 A；但中位改善 58 ms < 预注册 100 ms 步进门槛，按 spec §16.2 **不步进 htrim=600 档**，停步汇报等裁决。A 臂同日中位 404 亦过门——当日电压 48.98–49.12 V 已漂移出 trim 导出 bin（49.15–49.75 V）下限约 0.1 V，且 A 臂 Chi 上行 H−V 中位仅 +310 ms（导出数据 +512），偏移格局随电压/时间漂移，结论按预注册降级为「当前电压附近成立」，不得外推至 bin 外。
- **panel 上行未过门**：B 中位 701 ms、5/6 超门。机制（PHASE 日志核对）：panel 上行 extend 由 leadH 决定，htrim+450 使 phase 延长 450 ms、V 参考变慢（vV 约 815→789），但 H 的 axis_ms 与参考速度不变，H 终端 cap 区（1400 counts）遍历时刻基本不变，H−V 中位仅 650→600 ms。Chi 下行/panel 下行同为 extend 机制却改善大，差异在 H 终端腿方向与 cap 参数；panel 上行要再压须让 H 参考本身提前/加速（trim 不进 extend、或 H 终端 cap 调整），属新方案，须另行预注册与用户裁决，本轮不扩大范围。
- V 平滑两臂同级：delay A 271–400 / B 272–400 ms，CV 最大 0.092/0.085，jerk 最大 625/662，停顿 0；无 V 平滑恶化、无起步粘滞尾事件。落点全入容差（Chi 上行 H err 恒 −23，容差 ±30 内；Chi 下行 V err 恒 −89，容差 ±100 内，均为既有贴边、两臂相同）。
- 中继健康：每批 BM 缺口 ≤165 ms（b6 批 max_gap 501 ms 为静止段缺口，运动段缺口 >200 为 0 批，host valid=True、SCORE mismatch=0），0 重启/panic，0 WARN（home 与计分段均无），0 FAULT。电压逐批记录 8/12 批，4 批 BMS 未出现标未测。

## 5. 收尾与未决

- 板置中性回读确认（captures/final-state.log）：htrim=ttrim=0、Kp_v=Ki_v=0、mask=2、voltage_scale=1.000、piform 0；静止 0/4594/124、输出全 0、无 FAULT/WARN；中继 session open；TF 当前段 2232；最后实测电压 48.98 V；未关机。板上固件为新 `b1af9a8b…`，trim 默认 0 行为等同旧固件；是否把 htrim=450/ttrim=100 改为烧入默认值、或先做 panel 上行机制方案，待用户裁决。
- 未测/未做：600 步进档（步进条件未满足）、bin 外电压、带载、L4、final test、TF 逐段解析、test_replay_gated 数据文件缺失项。
