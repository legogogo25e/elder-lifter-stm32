# H 落点修复报告（2026-12-08）

- **Refs**：#1、#4
- **用户批准**：20:08 HKT「立项修 H 落点」；20:41 HKT
  「确认继续处理仓库并烧录验证」。
- **Spec**：`docs/superpowers/specs/2026-12-08-h-landing-fix-spec.md`
  （`47d0e6c`）
- **RED**：`8af0a46`，报告
  `docs/superpowers/measurements/2026-12-08-h-landing-red-replay.md`
- **实施**：`9425cda`（H cap+估计器+预测 cut）、
  `fe12e9b`（tier 加宽 zone+cut 速度钳制）、
  `6346938`（H- cap 加强）
- **最终固件**：`2bd8e6b0acc1920e637d710e0eaee20175cb72279fe5e48c53c4f26f34deed9b`
  text 86372 / data 560 / bss 15856，bin 86936 字节，烧录冒烟通过。
- **证据口径**：relay-first（AGENTS.md §10）；relay capture 全查解析，
  TF 每轮 rotate 备份、未拉 TF。Preliminary 不作验收 PASS。

## 设计

- H 单独方向终端接近 cap：正/反向 low 13、k 0.016、zone 1400、
  floor 15；zone 随 speed tier 在 50% 以上加宽（100% 时 ×2），
  cap 公式与终端占空比不变，30/50% 路径不变。
- H cut：gated 位置 3 区间平均速度估计（age>0 保持最后可信值），
  预测停点 `rem_along ≤ v*coast_t+bias`，H+ coast 0.12/bias 12、
  H- coast 0.05/bias 5；v≤220 门只保留 T，`gl_age≤2` 不变；
  cut 速度钳制上限 600 防估计器尖峰早切。
- V/T 参数与路径不变（静态测试 `tools/test_h_landing_policy.py`
  及 tilt/terminal-degraded policy 全过）；终端口差仍
  TERMINAL WARN + degraded，`NO_SYNC`/`N_FAULT` 保留。

## 标定（TF 段 1582/1583，relay capture 全查）

占空比-速度（1 s 窗口中位，平台/跳变读数下为量级参考）：
duty 10–19→约 260、20–29→约 570–650、30–39→约 790–850、
50–59→约 910、90–95→约 1480–1640 counts/s。
终端 cut 速度 H+ 113–229、H- 76–427 counts/s。

第一轮（固件 `685307e9`，TF 段 1582）：

| 目标 | speed% | 落点误差 | cut rem/v | 备注 |
|---:|---:|---:|---|---|
| 0 | 50 | +5 | 20/326 | |
| 6023 | 50 | -7 | 21/173 | 首次 seg 因 V=1671 毛刺 PLAN REFUSED，重发 |
| 0 | 50 | +5 | 5/90 | |
| 5403 | 50 | +18 | -1/133 | |
| 0 | 50 | +4 | 4/80 | |
| 6023 | 30 | -10 | 24/193 | |
| 0 | 100 | 0 | 0/1118 | 估计器尖峰 |
| 6023 | 100 | -66 | 174/1903 | **失败**：zone 太晚+尖峰早切，stall warn |

100% 失败后修正（`fe12e9b`：zone tier 加宽 + cut 速度钳制 600），
第二轮（固件 `eddb3110`，TF 段 1583）：

| 目标 | speed% | 落点误差 | cut rem/v | 备注 |
|---:|---:|---:|---|---|
| 0 | 100 | +4 | 4/76 | |
| 6023 | 100 | +5 | 9/207 | 起步 stall redrive 1 次，无 warn |
| 0 | 50 | +4 | 5/427 | 两次 PLAN REFUSED（V 毛刺）后重发 |
| 5403 | 50 | +8 | 10/137 | |

## Seg 验证

第一轮（固件 `eddb3110`，TF 段 1584）：0@50 落点 +6、
6023@50 落点 +4，短 H- 6027→5403 **过冲 -86 并 TERMINAL WARN**
（cut rem_along=-52、v290）。H- cap 加强至与 H+ 同量级
（`6346938`）后重跑矩阵。

最终矩阵（固件 `2bd8e6b0`，TF 段 1585，relay 全查：
2096 BM，最大间隔 159 ms，>200 ms 为 0）：

| 目标 | speed% | 起点→落点 | 误差 | cut rem/v |
|---:|---:|---|---:|---|
| 6023 | 50 | 5317→6040 | +17 | -3/113 |
| 5403 | 50 | 6040→5379 | -24 | -13/100 |
| 6023 | 50 | 5379→6034 | +11 | 3/116 |
| 0 | 50 | 6034→12 | +12 | —（still done） |
| 5403 | 50 | 12→5396 | -7 | 24/136 |
| 0 | 50 | 5396→11 | +11 | — |
| 6023 | 50 | 11→6024 | +1 | 15/120 |
| 0 | 50 | 6024→11 | +11 | — |
| 5403 | 30 | 11→5399 | -4 | 20/229 |
| 6023 | 100 | 5399→6031 | +8 | 0/118 |
| 0 | 100 | 6031→11 | +11 | 11/120 |

全部落点入 ±30、无 H warning、无撞端点（H 最大 6040，
实测端点约 6053–6068）、无 FAULT。50% 关键方向：
H+ 6023 n=3 误差 +17/+11/+1（均值 +9.7、宽 16）；
H- 0 n=3 误差 +12/+11/+11（均值 +11.3、宽 1）；
5403 正向 -7、反向 -24。30%/100% 代表档均入容差。

## Panel preliminary

轨迹 `(1878,6086,154)->(2042,0,224)->(3391,0,375)->(8022,0,375)->(13958,5403,261)`，
50/50，repeat:1，stand 0 sec，TF 段 1586，固件 `2bd8e6b0`。
H6086/T375 按钳制口径 H6023/T369。

**整轨完整跑完到 `repeat finish`，无 FAULT、无 TERMINAL WARN。**
Relay capture 全查：1042 BM，tick 单调，最大间隔 159 ms，
>200 ms 为 0；host `panel_score.py` 计分 score_mismatch 为空。
整轨 V CV 0.265、jerk RMS 767.9、pause 11（总 4030 ms，
含阶段间等待；逐 scored segment pause 均为 0）。
V 启动延迟 up wp3 300 ms、down wp4 501 ms、down wp3 301 ms、
终点段 300 ms。

| 锚点 | V/H/T 误差（钳制口径） | 备注 |
|---|---|---|
| home wp1 | +32 / +16 / -1 | home 不计分 |
| up wp2 推进 | -33 / +67 / +6 | H 仍在途，wp3 段内 settle |
| up wp3 推进 | -332 / +9 / -49 | |
| up wp4 推进 | -576 / +8 / 0 | |
| 顶点 wp5 | -17 / +24 / +8（fin） | spread 5356 ms |
| down wp4 推进 | +17 / +72 / -5 | H 仍在途，wp3 段内 settle |
| down wp3 推进 | +521 / +8 / -4 | |
| down wp2 推进 | +20 / +8 / +46 | |
| 终点 wp1 | +37 / +10 / +2（fin） | traveled spread 7008 ms |

H 顶点 +24（修复前 +81）、终点 +10（修复前 +37），均入 ±30；
T 终点 +2。Preliminary 不作验收 PASS：V CV 0.265 超冻结门
0.15、启动延迟超 300 ms、spread 大，属既有 Batch 2b/a4 议题，
不在本批修 V。

## 异常记录

- Geek `stm32.flash_file` staging buffer 分配失败一次，
  `device.reboot` 后恢复（TF 段 1580→1581）；panic 记录仍为
  2026-12-08 约 16:06 旧记录（task restart、seq 1），
  本批无新 panic/brownout，reset_reason software。
- V=1671 毛刺多次导致 PLAN REFUSED（stale gated start），
  重发 seg 后正常；属既有毛刺现象，gate 正确拒绝。
- 中继健康：session open，ser_dropped/tap_timeout_dropped/
  queue_overflow_dropped/dropped_records 均为 0。

## 停步

板静止 V=1915/H=6033/T=156、输出 0、无 FAULT；
relay session open，TF 段 1586 记录中。
停步等用户决定 I3/L2 与 I10/I11；未进入 I3/L2/L3/L4/Phase 4。
