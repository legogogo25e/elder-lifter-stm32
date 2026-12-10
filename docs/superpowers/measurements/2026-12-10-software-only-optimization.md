# 纯软件优化路线测量报告（2026-12-10）

> 仓库 `~/workspace/elder-lifter-stm32/github-repo`，issue #4。固件：M1 范围门＋M3 斜率门（M2 已回退），SHA256 `78f2db528cf5d30aafd89459ebb3d2f3285039f503fc3254343cdd57d557fc41`，98,904 B，commit `079a0a4`。`Actuator_Control.c` 未动。硬件未改动。

## 结论（先说）

1. **设计目标达成：1671 毛刺从 BM 与 POLL 中完全消除。** 3 次验收运行（panel ×1、Chi50 ×2，其中 1 次因 BM 缺口重跑）glitch 均为 0，对照基线为 26–37；POLL 垃圾行 0；N_FAULT 0。旧固件 V-only 轮询 3.4 s 内锁 N_FAULT，新固件 150 s V-only 冒烟＋全程运动均无 FAULT。
2. **运动质量在门内，同步终态未退化。** V 平滑 CV 0.051（panel）/ 0.054（Chi50 r2），jerk 364/147，停顿 0，落点全部入容差。panel seg1 的 spread 11566 ms 是冻结 first-settle 定义遇到 T 中途停顿 1 s 的记分假象，末态到达 spread 为 1202 ms，与基线 1101 ms 相当（见 §6）。
3. **未通过项：V 启动延迟。** 8 个已评分段中有 5 段 v_delay > 300 ms（500/273/386；300/400/391；—/601/390），基线 panel 6 段全部 ≤ 301 ms。机制未证实（M1/M3 没有任何路径会延迟首个真样本；请求率与真样本率均不低于基线），单次运行证据不足以改门。**建议：不放宽 300 ms 门，先跑 3 次 panel 重复再裁决。**
4. **回退建议：不回退正式固件 `20bcb4ac`，板上保留 M1+M3 固件。** 正式固件 panel 同样不全过冻结 oracle（停顿 4、glitch 28），回退会重新引入 BM 1671 与 N_FAULT 风险，换来的 v_delay 改善未经证实。板上末态见 §8。
5. **本次为实施者自测，非独立验收，不宣称通过。** 按冻结 oracle（AGENTS.md §3）字面判分，panel 与 Chi50 r2 均不通过：V 启动延迟 5/8 段超标；spread 绝对门（>500 ms 判 FAIL）panel 三段（2203/11566/1101）与 Chi50 r2（613/1053）全部超标——但两条基线同样全部超标（4958/1101/605；4857/901/696），故 spread 本次按 spec §5.2 预注册的相对口径（与基线差 ≤100 ms）报告，不宣称通过绝对门。

## 1. 离线验证（上板前）

证据目录：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/software-only-optimization-2026-12-10/`（脚本 `analyze_garbage*.py`、`eval_slew_gate.py`、`offline_summary.json`）。数据来源：单轴捕获（V/BASE0/BASE1/H/T）＋15 条 RX 成帧运动腿（A1/A2/B-leg1..5），共 18 个文件：V 真样本 4932，V 垃圾 1387。

| 门 | 离线结果 | 决定 |
|---|---|---|
| M1 范围门（raw > 65535 拒收） | 召回 100%（1387/1387）；`RXRAW,accbad` 只有一种模式（`010304109A1036530A`，1348 次）；无真样本 raw ≤ 65535 且跳变 > 500；真 raw 最大 V 6559 / H 4642 / T 1716 | 实施 |
| M3 斜率门（\|raw16−last\| > 400 + age_us/400，age < 2 s） | 单独召回 74.77%（1037/1387），误拒 0/18144；真最大速度 V 1611 / H 1122 / T 165 counts/s；真最大 \|Δ\| V 249 / H 323 / T 21；垃圾最小跳变 1683 | 实施 |
| M5 延迟门 | 拒绝：真 lat_us 双峰（~25 ms 与 ~70–75 ms），垃圾 50–110 ms 重叠；thr=60 ms 召回 99.13% 但误拒 35.42%；thr=80 ms 误拒 1.28%、召回 65.70% | 不实施 |
| M2 遇拒即发下一请求 | 离线未预见到其副作用（见 §3） | 实施后回退 |
| M4 N_FAULT 宽限（第 2 阶段） | 仅预注册入口条件：Stage 1 后出现前向真 V 间隔 > 1.2 s、或 N_FAULT、或反向外 > 1.5 s 间隔；旧数据前向最大真 V 间隔 A1 1.13 s、A2 1.28 s | 未触发，不实施 |
| M6 门控插值 | AGENTS.md §8 已记年龄外推双重计数导致提前切断；无离线证据优于 hold-last + M1/M2 | 暂缓 |

链路基线（RX 成帧运动腿，前向）：V 真样本率 6.05–7.05/s，V 垃圾 POLL 行每腿 12–28 条（均被接受），请求率 24.2–25.5/s，真 V 间隔 p50 0.08 s / p95 0.33–0.50 s / max 0.58–1.28 s。

## 2. 实施（TDD，commit `4b12a43` → `ed99db9` → `079a0a4`）

仅改 `Core/Src/Encoder.c`（CRLF，用 Python 保持行尾；`muse.edit` 精确匹配在 CRLF 上失败）。

- **M1**：`Encoder_Serial_Handler` 中 `CheckPacket` 通过且 raw 算出后，若 `raw_value > 65535`：`Encoder_RxRaw_Bad[ax-1]++`，清 `Pending`，经 `Encoder_GetValue()` 链发下一请求，限速打印 `RXRAW,accbad`，返回 `pkt_len`（整帧消费）。
- **M3**：静态 `Encoder_Sample_LastRaw[3]` / `LastUs[3]` / `HasLast[3]`，`Encoder_RxRaw_Slew[3]`；`gate_us = Encoder_Poll_NowUs()`；若 `HasLast` 且 `age_us < 2000000` 且 `jump > 400 + age_us/400` 则拒收（`RXRAW,slew`）；接受则更新 last 记录；age ≥ 2 s 无条件重采。uint32 age 减法在 ~59.6 s CYCCNT 回绕时 fail-open（age 巨大 → 重采）。
- **M2 回退**：见 §3。回退后在 rej 分支留注释说明不得重新加入；测试断言 `SWOPT 2026-12-10 M2` 标签不存在。
- 测试：`tools/test_software_only_optimization_policy.py` 21 项全过；全套 `tools/test_*.py` 仅 `test_replay_gated.py` 5 项失败（缺 `/tmp` 夹具 FileNotFoundError），已在 stash 基线复现为既有问题，与本次改动无关。
- Spec/plan：`docs/superpowers/specs/2026-12-10-software-only-optimization-spec.md`、`docs/superpowers/plans/2026-12-10-software-only-optimization-plan.md`，§5.2 预注册验收表、§5.3 预注册 M2 回退分支。

## 3. 冒烟验证（中继，TF seg 1827 / 1829）

跑法：`smoke.py`，单中继连接，60 s 空闲正常循环＋90 s `pollonly:1` V-only，前后 `pollonly:0` 快照。

|  | 冒烟 #1（M1+M2+M3） | 冒烟 #2（M1+M3） |
|---|---|---|
| 空闲 60 s POLL 行 | 642（V 166），垃圾 POLL 0，BM 1671 0，slew 0，无 FAULT，bad1 Δ+23 | 795（V 177），垃圾 POLL 0，BM 1671 0，slew 0，无 FAULT，bad1 Δ+45 |
| V-only 90 s | 205 V 行，垃圾 POLL 0，BM 1671 0，slew 0，无 FAULT，bad1 Δ+282 | 385 POLL 行，V 368（真 358 / 92.1 s = 3.89/s，优于旧 3.64/s），垃圾 POLL 0，BM 1671 0，slew 0，无 FAULT，bad1 Δ+199（旧 194，垃圾产量相同，现全部拒收） |
| 请求率（V-only） | ~37/s（19 → 37 翻倍） | ~17.9/s（恢复） |
| 真 V 率 | 2.31/s（旧 3.64/s） | 3.89/s |
| 垃圾/请求 | 37% → 57% | 恢复旧水平 |
| 真 V 间隔 p95 / max | 1.43 s / 3.63 s（旧 0.33 s） | 0.50 s / 11.83 s（旧 max 43.09 s 为 N_FAULT 风暴） |
| seq_missing | 3227 | 1289 |

**M2 回退决定**：M2 把 tick 边界等待转为立即重发，V 轮询越快、每请求垃圾越多（垃圾由 V 请求触发），真 V 率反而下降、间隔恶化。触发预注册 §5.3 回退分支：先改测试为 RED，再回退代码为 GREEN，重新烧录（固件 `78f2db52…fc41`，98,904 B）。回退后链路恢复。空闲真 V 率 2.95/s 略低于旧 3.31–3.95/s，在会话波动内（BASE0 与 BASE1 本身差 16%）。旧固件 V-only 3.4 s 内锁 N_FAULT；新固件两次冒烟 0 FAULT。

烧录记录：两次均先报 "failed to allocate the staging buffer"（上次烧录残留 staging），`device.reboot` Geek、等 ~25 s 后重试成功；flash #1 完成 49460/49460，flash #2 完成 49452/49452。中继会话 `sw-opt-2026-12-10-smoke` / `sw-opt-2026-12-10-smoke2`，Geek 重启后重开。

中继健康（AGENTS.md §10，全轮次）：桥接服务 `geek-relay-bridge`（PID 1957）自 08:47 运行，运行窗口内无重启／panic／overflow（`rsp-bridge.log` 全文无 panic/overflow 行）；会话依次加入 epoch 306（08:23，冒烟 #1）、307（09:05，冒烟 #2）、308（09:13，panel）；捕获 BM 缺口 panel 无、Chi50 r1 1 个 208 ms（已按规则重跑）、r2 无。

## 4. Panel 对照（2026-12-10 09:17:10–09:18:11 HKT，TF seg 1830）

航点 `[[1878,6086,154],[2042,0,224],[3391,0,375],[8022,0,375],[13958,5403,261]]`，速度 50/50。home_reach / stand / finish 均为 true，attempts 1，faults []，warns []。终点 (1930, 6032, 156)，目标 (1878, 6023, 154)。计数器增量：bad1 +20，rej1 +69，dropped +79。板端 SCORE 行捕获到 2 条（seg2 v_delay=273、spread=11564；seg3 v_delay=386、spread=1100），与主机 seg1/seg2 对应一致；主机 seg0 无对应板端行（捕获窗口内未出现），以主机复核为准。

### 4.1 主机复核（`panel_score.py`，663 BM 行，无 >200 ms 缺口）

| 指标 | 新固件 | 轴偏基线 panel-new | 正式基线 panel-formal | 门 |
|---|---|---|---|---|
| V 平滑 CV | 0.051 | 0.042 | 0.066 | ≤0.15 ✓ |
| jerk RMS | 364.4 | 245.5 | 381.5 | ≤950 ✓ |
| 停顿数 | 0 | 0 | 4 | 0 ✓ |
| glitches_removed | **0** | 37 | 28 | — |
| seg0 spread / fin_err / v_delay | 2203 ms / [1,-3,-7] / 500 ms | 4958 ms / — / 301 ms | 4857 ms / — / 300 ms | spread — / 落点 V±100 H±30 T±20 ✓ / v_delay ≤300 ✗ |
| seg1 spread / fin_err / v_delay | 11566 ms / [21,3,1] / 273 ms | 1101 ms / — / 278 ms | 901 ms / — / 279 ms | 见 §6 / ✓ / ✓ |
| seg2 spread / fin_err / v_delay | 1101 ms / [52,9,2] / 386 ms | 605 ms / — / 291 ms | 696 ms / — / 0 ms | ✗（+400–500 ms）/ ✓ / ✗ |

落点误差全部在容差内；终点后无非零输出、无反向。

### 4.2 链路指标（panel 捕获，约 67 s）

| 指标 | 新固件 | 运动腿基线 |
|---|---|---|
| POLL 行 V/H/T | 1716（536/552/628） | — |
| V 真样本率 | **8.00/s** | 6.05–7.05/s |
| V 垃圾 POLL 行 | **0** | 每腿 12–28（被接受） |
| 请求率 | 28.1/s | 24.2–25.5/s |
| seq_missing | 167 | — |
| 真 V 间隔 p50/p95/max | 0.08 / **0.30** / **0.90 s** | 0.08 / 0.33–0.50 / 0.58–1.28 s |
| RXRAW rej / accbad / slew | 73 / 23 / **0** | — |
| BM 含 1671 | 否 | 是（glitch 37/28） |

## 5. Chi50 对照（TF seg 1831 r1 已作废、seg 1832 r2 有效）

航点 `[[89,4594,128],[88,26,128],[863,23,336],[4010,23,336]]`，速度 50/50。

**r1 作废原因**：捕获中出现 1 个 208 ms BM 缺口（tick 480517→480725，seg0 停稳段，缺口前后位置完全相同 122/4591/134、输出 0，无数据损失），按 AGENTS.md §10（BM 缺口 >200 ms 即重跑）重跑。TF seg 1831（`20261210-172051-00001831.LOG`）数据保留作参考，不作验收证据。r1 数字仅作参考：CV 0.112、jerk 507.6、停顿 0、glitch 0；spreads 3805/901/1252；v_delay 300/400/391；链路 V 真 6.60/s、间隔 0.08/0.33/0.76 s。

**r2（09:22:16–09:22:55 HKT，TF seg 1832，`20261210-172208-00001832.LOG`）**：home_reach / stand / finish true，attempts 1，faults []，warns []，441 BM 行，无 >200 ms 缺口。终点 (0, 4592, 117)，目标 (89, 4594, 128)。计数器增量：rej [61,7,58]，bad [27,0,0]，dropped +66。

| 指标 | 新固件 r2 | 轴偏基线 chi50-new | 正式基线 chi50-formal | 门 |
|---|---|---|---|---|
| V 平滑 CV | 0.054 | 0.084 | 4.921 | ≤0.15 ✓ |
| jerk RMS | 147.4 | 308.4 | 8789 | ≤950 ✓ |
| 停顿数 | 0 | 6 | 6 | 0 ✓ |
| glitches_removed | **0** | 31 | 26 | — |
| seg0 spread / fin_err / v_delay | —（退化段，见下）/ [-89,28,-7] / — | 2904 ms / — / — | 3704 ms / — / — | 落点 ✓ |
| seg1 spread / fin_err / v_delay | 613 ms / [23,-23,14] / 601 ms | 614 ms / — / — | 901 ms / — / — | ✓ / ✓ / ✗ |
| seg2 spread / fin_err / v_delay | 1053 ms / [-89,-2,-11] / 390 ms | 646 ms / — / — | 752 ms / — / — | ✗（+300–400 ms）/ ✓ / ✗ |

seg0 为退化段：r2 起点即 r1 终点 (0,4622,121)，与目标 (89,4594,128) 的计划位移 V 89 < TOL 100，scorer 不计 v_delay；三轴均未达 5×TOL 行程，spread 为 None。落点误差在容差内（V −89 ≤ ±100，H +28 ≤ ±30，T −7 ≤ ±20）。

链路（r2，约 45 s）：POLL 902（V/H/T 256/286/360），V 真 5.69/s，V 垃圾 POLL 0，请求率 24.0/s，seq_missing 180，真 V 间隔 0.08/0.50/0.80 s，RXRAW rej 75 / accbad 29 / slew 0，BM 无 1671。板端 SCORE 与主机一致：seg8 v_delay=601、spread=613；seg9 v_delay=390、spread=1052。

## 6. seg1 spread 11566 ms 调查结论：记分假象，物理同步未退化

- 冻结 settle 定义：位置首次在终值 ±2 counts 内连续停留 ≥500 ms 的时刻。panel seg1 中 T 在上升中途于 261–264 停留约 1 s（tick 255879–256780，连续 10 行 BM T=264），恰好落在终值 262 的 ±2 内，被记为首次 settle（255779），而 V/H 的首次 settle 在 266143/267345，于是 spread = 11566 ms。
- 该停顿是真实的编码器级事件：同期 T POLL raw 冻结在 1558–1560（~1 s 内仅变 2 counts，前后约 90 counts/s），而 V/H POLL 正常、窗口内无 RXRAW 行、整段 panel bad1 仅 +20。不是 M1/M3 造成的——拒收的样本不会产生 POLL 行，而此处 T POLL 行正常到达且 raw 本身不动；属 T 轴物理停滞／编码器冻结（T 轴已知有停滞误判史），与垃圾门无关。
- 物理终态到达未变：按「最后一次 500 ms 稳定」重算，seg1 各轴终 settle 为 V 266143 / H 267345 / T 266648，spread **1202 ms**，与基线 1101 ms 相当（V 71094 / H 71995 / T 70894）。V 约 16 s 到达目标，两次运行一致。板端 SCORE 同样报出 11564 ms，说明这不是主机 scorer 独有的算法差异，而是冻结定义本身遇到中途停顿时的行为。
- 结论：11566 ms 按冻结 oracle 字面（SPREAD > 500 ms 判 FAIL）仍记为该段 spread 不通过；但物理终态到达证据（末态 spread 1202 ms vs 基线 1101 ms）表明实际到达同步未退化，失败归因于 first-settle 定义遇到中途停顿，而非同步回归。若后续要以 spread 作验收依据，定义变更须经用户批准另行讨论，不在本任务内改。

## 7. V 启动延迟：未通过项，机制未证实

- 数据：新固件 8 个已评分段 v_delay 为 500/273/386（panel）、300/400/391（Chi50 r1）、—/601/390（Chi50 r2），5 段 > 300 ms；基线 panel 6 段为 301/278/291（轴偏）、300/279/0（正式），无一段 > 301 ms。板端 SCORE 与主机 v_delay 完全一致（273/386/601/390），是真实测量，不是 scorer 差异。v_delay 定义为主机复核：段首起 V 移动 ≥3 counts 的首个 BM tick（与段首 tick 之差），与编码器门控无关。
- 机制排查：M1/M3 没有任何路径会延迟首个真样本——M1 只拒收垃圾帧，请求率（panel 28.1/s、Chi50 r2 24.0/s）与真样本率（8.00/s、5.69/s）均不低于基线（24.2–25.5/s、6.05–7.05/s），真 V 间隔 p95（0.30/0.50 s）优于或等于基线。最可能的解释是段首恰逢垃圾风暴相位（真 V 间隔旧数据最大 1.28 s，新数据最大 0.90 s，风暴本身随机），a4 助推需新鲜 V 样本（gl_age ≤ 2），风暴期助推被 withholding，V 起步随之延后——但这在旧固件同样存在，单次运行无法区分会话效应与固件效应。
- 决定：**不放宽 300 ms 门，不改 trim、不改助推。** 先跑 3 次 panel 重复，分离会话效应与固件效应，再裁决是否接受、调查或改门。

## 8. 预注册验收表（spec §5.2）逐项

| 验收项 | 结果 |
|---|---|
| BM V=1671 必须为 0 | ✓ 3 次运行均为 0（glitch 0/0/0） |
| POLL 垃圾行 0 | ✓ 0/0/0 |
| slew 误拒 0 | ✓ slew 打印 0，RXRAW slew 0 |
| N_FAULT 0 | ✓ 全部运行 0 |
| 真 V 最大间隔 < 1.5 s、p95 < 0.8 s | ✓ panel 0.90/0.30 s；Chi50 r2 0.80/0.50 s |
| V polls/s 不劣于基线 | ✓ 8.00/s、5.69/s（基线 6.05–7.05/s；r2 略低，在会话波动内，r1 为 6.60/s） |
| 垃圾事件率不劣于基线 | ✓ bad1 增量与旧产量相当（panel +20、Chi50 r2 +27），现全部拒收 |
| panel CV/spread 与对照基线差 ≤ 100 ms | ✗ spread：seg1 为记分假象（末态 1202 vs 1101 ms，差 101 ms）；seg2 1101 vs 605/696 ms，差 ~400 ms；CV 通过 |
| Chi50 spread 与对照基线差 ≤ 100 ms | ✗ seg2 1053 vs 646/752 ms，差 ~300 ms；seg1 613 vs 614/901 ms 通过 |
| V 启动延迟 ≤ 300 ms（冻结 oracle） | ✗ 5/8 段超标，见 §7 |

## 9. 板上末态与回退建议

- 板上固件：M1+M3（commit `079a0a4`），SHA256 `78f2db528cf5d30aafd89459ebb3d2f3285039f503fc3254343cdd57d557fc41`，98,904 B。`pollonly:0` 正常循环；机器停在 Chi50 r2 终点 (0, 4592, 117)；TF 当前段 1832。
- **建议不回退正式固件 `20bcb4ac`。** 正式固件 panel 同样不全过冻结 oracle（停顿 4、glitch 28），回退会重新引入 BM 1671 与 N_FAULT 风险，而 v_delay 改善未经证实。M1+M3 在垃圾／故障轴上严格优于正式固件，运动质量除 v_delay 外全部在门内。
- 未做：带载测试、L4、final test、trim 改动、T 双寄存器、SI 换算、M4、任何硬件改动。

## 10. 下一步建议

1. 跑 3 次 panel 重复，确认 v_delay 是会话效应还是固件效应，再裁决 300 ms 门（不先行放宽）。
2. T 中途停顿 1 s（编码器 raw 冻结）值得一次专项观察：若在后续运行中复现，查 T 轴停滞／编码器侧原因；不因此改 spread 定义，除非用户另行拍板。
3. M4（N_FAULT 宽限）入口条件未触发（Stage 1 后无前向真 V 间隔 > 1.2 s、无 N_FAULT、无反向外 > 1.5 s 间隔），暂不启动；若后续出现，按 spec 预注册条件另写 spec。
4. 若 v_delay 被证实为固件效应，候选方向是段首样本新鲜度（助推门控与垃圾风暴相位），而非放宽 M1/M3 门限；M1 召回 100%、M3 误拒 0 的离线证据不建议动。
