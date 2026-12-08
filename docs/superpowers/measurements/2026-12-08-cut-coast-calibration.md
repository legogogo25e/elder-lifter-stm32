# Cut/coast fix 执行报告（2026-12-08）

- **Refs**：#4（主线）；交叉引用 #3（V 落点过冲）、#1（H 终端落点）
- **Spec**：`docs/superpowers/specs/2026-12-08-cut-coast-fix-spec.md`（commit `bbad051`，用户 2026-12-08 16:47 批准并授权板上标定）
- **代码 commits**：`5713ef6`（离线 RED）、`280031e`（V 终端 cap + gated estimator）、`f17f8f1`（down approach zone 700→1800）、`b99c4f8`（选中参数 + down100 tier scaling）
- **最终固件**：SHA-256 `f3f002b40c17d78e6299c0865a5fbdb4da0d7bdbab049b125c22017fbd8d2f0c`，已上板

结论：V 下行 cut/coast 主修复已完成离线 RED、板上标定、A/B、30%/100% 下行与上行检查；最终固件已上板。Panel preliminary 未能取得 CV/jerk：repeat 在 home/预定位阶段被未改动的 H/T 路径 FAULT 阻断，未进入 up/down 轨迹，因此不宣称 panel 平滑无回归，也不作验收结论。按任务边界停在此处，未进入 I3 重跑、L2/L3/L4 或 Phase 4 TEMP hook 删除。

证据口径：relay-first（AGENTS.md §10）；每轮 TF rotate 备份，未调用 `log.read`，未做 TF 全量拉取；下表为 relay capture 全查解析。TF 段号见 run-log；capture/JSON 在本机 workflow 目录 `cut-coast-2026-12-08/`。

### 1. 离线 RED

- Commit `5713ef6`，报告 `docs/superpowers/measurements/2026-12-08-cut-coast-red-replay.md`，工具 `tools/replay_cut.py`。
- 现行逻辑重放 7/7 复现 cut rem `191/182/135/56/164/175/71` 与落点误差 `-22/-29/-62/-114/-42/-27/-108`（宽 92、均值 -57.7、最大绝对值 114）。
- Estimator-alone（gated 多 tick、age>0 保持、held 样本不入历史、age<=2 门保留）W=2/3/4/5 均同一样本切断，分布不变：宽 92、均值 -57.7。证明 estimator 只是配套，主修复须降终端接近速度。
- H 隔离重放：未改 H 逻辑复现 Hout→0 于 tick `9681661`、H=`6056`、落点 `+33`。Spec 原写 6052 为 cut 前样本，已在实施 commit 更正。
- Sensitivity 为模型、非证据：速度缩放 1.0/0.75/0.5 预测宽 150/112.5/75。

### 2. 实施与选中参数

Commits：`280031e`（V 终端 cap + gated estimator）、`f17f8f1`（down approach zone 700→1800）、`b99c4f8`（选中参数 + down100 tier scaling）。只改 `Core/Src/Actuator_Control.c` 控制逻辑（另 spec H 数字更正）；H/T 常量与路径逐字未改，V 以 `i==0` 隔离；无 SCORE、a4、`stop:1` 语义或 I10/I11 改动。

- V down：low `14.0`、k `0.02`、zone `1800 × tier scale`、coast_t `0.12`、bias `35`（50% 档，按 tier 缩放：30%→21、100%→70）、cap floor duty `10`。
- V up：low `24.0`、k `0.03`、zone `900 × tier scale`、coast_t `0.05`、bias `30`、cap floor duty `16`。
- Cap：`cap_scale * (low + rem_along * k)`；tier scale `clamp(speed_pct/50, 0.6, 2.0)`；down 且 scale>1 时超出部分减半（down100 cap_scale 1.5）；approach zone 内 duty slew `8`/tick（tier scale>1 时 16/tick），同向才限幅，单调减速、无等待方案。
- V cut estimator：gated position 3-interval 平均（最近 4 个 accepted gated 样本）；age>0/拒收时保持上次可信速度、held 样本不入历史、分母跨 burst；cut 仍须 `gl_age<=2`。H/T 继续 raw 单 tick `b1_vel`。
- 临时标定 variant 以 `-DCC_V_*` 编译覆盖，恢复法为默认参数重建；最终固件 SHA-256 `f3f002b40c17d78e6299c0865a5fbdb4da0d7bdbab049b125c22017fbd8d2f0c`（85,808 bytes，text 85,244、bss 15,800）。

### 3. 板上标定（down 50%，V~14000→2300）

Zone 700 三档均未过 rem<=300 速度 <=700 门：

| 档 | low/k | TF 段 | speed@300 | 落点误差 | terminal stall | FAULT |
|---|---|---|---|---|---|---|
| T1 | 20/0.04 | 1509–1511 | 1450.0/1445.2/1275.7 | +12/-50/+25 | 0 | 0 |
| T2 | 14/0.04 | 1513–1515 | 1305.6/1196.0/1450.0 | +88/+52/+87 | 0 | 0 |
| T3 | 10/0.033 | 1517–1519 | 1453.3/1425.2/1309.0 | +92/+95/+27 | 0 | 0 |

T3 capture 有 1 个 215 ms BM gap，位于 sample2 reposition settle、非被测 down 段；T3 本已速度门失败，未选中。

Zone 1800 T4（low14/k0.02/bias35，固件 SHA-256 `dbe5d31cb5ade833423f14ff2c35afcc8317421e60babbd29d340fde309d3c1d`，TF 1521–1523）选中：

| # | start delay | speed@700/400/300/200 | cut rem/v | coast | 落点误差 |
|---|---|---|---|---|---|
| 1 | 400 ms | 936.9/763.3/651.2/576.7 | 80/467 | 53 | +27 |
| 2 | 400 ms | 953.3/784.1/653.3/540.0 | 32/440 | 39 | -7 |
| 3 | 401 ms | 943.3/776.7/690.0/613.3 | 79/470 | 61 | +18 |

门判定 PASS：speed@300 651/653/690 <=700；terminal stall 0；落点全在 ±100；均值 +12.7、宽 34。Capture BM 1053、max gap 157 ms、>200 ms gap 0。每样本有 1 次起步 REDRIVE（与基线 ~400 ms 静摩擦一致），terminal/approach stall 为 0。

### 4. A/B 确认（down 50%，n=5）

T4 variant（TF 1524–1528）：落点 `+25/+26/+14/+28/+30`，宽 16，均值 +24.6，speed@300 `653.3/653.3/673.3/653.3/650.0`，start delay 401 ms，terminal stall 0，FAULT 0。A/B 门 PASS。

最终固件复跑（TF 1543–1547）：

| # | start delay | speed@300 | cut rem/v | coast | 落点误差 |
|---|---|---|---|---|---|
| 1 | 401 ms | 703.3 | 67/463 | 53 | +14 |
| 2 | 400 ms | 706.7 | 93/485 | 43 | +50 |
| 3 | 401 ms | 660.0 | 67/455 | 62 | +5 |
| 4 | 400 ms | 674.4 | 74/470 | 61 | +13 |
| 5 | 400 ms | 687.7 | 75/467 | 61 | +14 |

落点全在 ±100，宽 45 <=80，均值 +19.2（0..+40 短侧），FAULT 0，start delay 不差于 ~400 ms 基线，A/B 落点门 PASS。注意 speed@300 有两样本 703.3/706.7，略高于 700 标定目标（最近 rem 样本口径）；T4 标定三样本均 <=700。此边际速度不改变落点门结论，但应记录为未完全复现标定速度余量。Capture BM 1622、max gap 159 ms、>200 ms gap 0。

### 5. 速度档与方向（最终固件）

Down 30%（TF 1556–1558；因 panel 预定位后位置，H/T 静止于 1925/180，V 动作同为 14000→2300）：speed@300 `336.7/333.3/336.7`（比例目标 <=420），cut rem/v `39/243、37/243、26/247`，coast `19/18/17`，落点 `+20/+19/+9`，宽 11，均值 +16.0，terminal stall 0，FAULT 0。Capture BM 1194、max gap 157 ms、>200 ms gap 0。最终 bias scaling（30% bias 21）已实测。

Down 100%（TF 1536–1538）：speed@300 `1206.0/1186.0/1180.0`（比例目标 <=1400），cut rem/v `167/987、95/884、94/880`，coast `131/105/104`，落点 `+36/-10/-10`，terminal stall 0，FAULT 0。Capture BM 1051、max gap 157 ms、>200 ms gap 0。对比 tier scaling 前 down100 speed@300 1780–1803、落点 -70/-95/-67，scaling 生效。

Up 50% 2300→14000（TF 1539–1542，n=4）：落点 `0/+1/+3/-1`，cut rem/v `51/753、46/730、43/743、48/757`，coast `51/47/46/47`，terminal stall 0，FAULT 0。前三样本 capture 有 1 个 202 ms BM gap，位于 sample1 前静止 dwell；补跑 sample4 capture BM 336、max gap 159 ms、>200 ms gap 0。

### 6. Panel preliminary：阻断，无 CV/jerk

Panel 轨迹 `(1878,6086,154)→(2042,0,224)→(3391,0,375)→(8022,0,375)→(13958,5403,261)`、50/50 多次尝试均未进入 up/down 轨迹：

- TF 1548：home 段 `FAULT H overshoot -32`。
- TF 1549：预定位 `seg:1878,5900,154,50`，`FAULT H overshoot 61`。
- TF 1550：home 段 `FAULT H overshoot -38`。
- TF 1551：远端预定位 `seg:500,1000,200,50`，`FAULT T retry-exhausted 27`。
- TF 1552：预定位 `seg:500,1000,177,50`，`FAULT H overshoot 63`。
- TF 1553：demo-like 起点 home 段 `FAULT T retry-exhausted -22`。
- TF 1554：T 预定位 `seg:602,1925,300,50`，`FAULT T retry-exhausted 121`。
- TF 1555：T 下预定位 `seg:602,1925,154,50`，`FAULT T retry-exhausted -27`。

因此 panel CV/jerk、pause、短 V 段减速窗效应均未测得，不能与 demo CV 0.194/jerk 590.0 比较。阻断来自未改动的 H/T 终端/stall 路径与 Batch 2a FAULT 逻辑，不是 V cut/coast 路径；本任务范围不修 H/T。每次 FAULT 后以 `swd.reset` 清除再继续，未改 `stop:1` 语义。

### 7. 健康与板状态

- Relay 会话已关闭；最终 `relay.diag` session closed，`ser_dropped=0`、`tap_timeout_dropped=0`、`pump_dropped_no_consumer=0`。Geek panic 记录仍为 2026-12-08 约 16:06 的既有记录（task `restart`、pc `0x40386bf8`），本任务期间无新 Geek panic、无 target brownout/panic/restart（计划内 `swd.reset` 除外）。
- TF logger 运行中，当前段 1558，`dropped_records=0`、`queue_overflow_dropped=0`。
- 板上最终固件 SHA-256 `f3f002b40c17d78e6299c0865a5fbdb4da0d7bdbab049b125c22017fbd8d2f0c`；板静止于 V=2309/H=1925/T=180，BM 输出 0，无 FAULT 锁存。
- 代码 HEAD（本报告 commit 前）`b99c4f8`；工作树仅既有未跟踪 `tools/__pycache__/`，不入仓。

未决接口（只记录、不在本任务决定）：I10/I11 真堵转方法、overshoot FAULT 的 `stop:1` 清除语义、H 终端 overshoot、T 小位移 retry-exhausted。下一步 sequencing（I3 重跑/L2/L3/L4/Phase 4）等用户放行。
