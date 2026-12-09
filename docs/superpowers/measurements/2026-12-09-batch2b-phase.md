# Batch 2b 相级规划实施报告（2026-12-09）

Preliminary，不是验收 PASS。用户 11:02 HKT 批准延长 Tphase 对齐
spread、其余按报批；执行步骤 2–7。L4 独立筛选与 Phase 4 拆
TEMP 钩子不在本批，未做。带载未测。

口径：relay 全查（§10 中继优先），TF 每轮 rotate 备份、未拉取
（拉取前须问用户）；主机 panel_score 为准、板端 SCORE 参考；
BM 缺口 >200ms 各轮均为 0。冻结 oracle 零改动。spec 两处口径
修正已写入 spec §9：Chi 红只在子段池化口径成立；lead 敏感度
=1.0 修正 spec §1.2 公式。盲区长 burst 残余风险维持现行参数。

## 实施与 commit

- `5a1afe4` 步骤2 纯函数 ph_plan_compute/ph_anchor_tau_ms/
  ph_ref_pos/ph_approach_offset_ms + policy 测试 + spec §9；
  `7b4918e` 行尾恢复。未接 Task 时构建与 a4 基线逐字节一致。
- 步骤3 T 低速标定（TF1643，临时固件 bf8fedd7）：T duty≈30
  静止不能破限（vt25/15/28.5 各两次 stall boost 至 53–73 才
  动），动后 duty 30–32 维持 36–41 counts/s。stick-slip 情景
  =破限 duty≥44 量级。相内 T：leg 起步 floor、stall boost、
  cruise FF+P、超前 duty=0 等待不反向。
- `72062de` 步骤4 相执行 + Lifter_Task 最小交接（D1）；
  `6fd519c` I5 policy 字符串；`36282e9` panel1 后修复
  （terminal eligibility、boost 一动清零、T leg floor 60、
  leg 换向重置 redrive budget）。
- `9c5e4c0` 步骤5 panel_score 相锚点最近接近表；a4 旧捕获
  回归 JSON 逐字一致；analyze_bm.py 未改。
- `d3f0ea4` lead trim（panel A/B 两轮标定，见下）。
- `afa4544` 相计划 stale gate 可重试（-2，Task 重试≤5s）+
  V 相内 along-track P（子段公式方向盲，下行越超前 duty
  越大）。
- `52079ad` T 超前 >5 counts 即 duty=0 等待。
- `105db40` 相路径补设 total speed factor；`6dbef26` 速度档
  阈值浮点容差（0.3f*100>30）。
- 最终固件 39c1db27b270ebd7753205fe34c66e5a283bf6d14342a20
  ba85b23719d7c0841，text/data/bss 96148/560/16200。

Lead trim 定值：leadH 上 +650ms、下 +1950ms；leadT 上
+250ms、下 0（叠加模型 lead）。panel 50% 相时长上约
14.88s（vV≈810）、下约 16.0s（vV≈755），长于报批模型
14.23s，系 H+ 实速约 485 counts/s（前馈假设 900）与终端
cap 蠕行所致，靠 lead 补偿、未改 H cap。

## Panel preliminary（50/50，轨迹 1878,6086,154 → 2042,0,224
→ 3391,0,375 → 8022,0,375 → 13958,5403,261）

基线 a4：整轨 CV 0.233/0.249、spread 7109/6708ms。

| 轮 | TF | 固件 | 上 CV/jerk/spread | 下 CV/jerk/spread | 整轨 CV | 落点 err 上/下 | mismatch |
|---|---|---|---|---|---|---|---|
| A | 1647 | 569f712d | 0.022/163/600 | 0.034/262/2102 | 0.030 | -20,-2,2 / -22,13,3 | 空 |
| B | 1648 | 569f712d | 0.017/99/700 | 0.036/269/2002 | 0.028 | -18,-15,4 / -27,-8,3 | 空 |
| C | 1650 | 9474a566 | 0.016/101/503 | 0.070/191/1501 | 0.050 | -33,21,2 / -56,-11,-1 | 空 |
| F | 1656 | 29407db0 | 0.024/152/750 | 0.040/236/400 | 0.040 | 0,22,7 / 20,2,3 | 空 |
| G | 1657 | 29407db0 | 0.015/96/294 | 0.036/184/299 | 0.028 | 4,17,3 / 14,-6,5 | 空 |
| H | 1667 | 39c1db27 | 0.022/200/300 | 0.039/319/508 | 0.032 | 4,-7,-1 / 25,0,2 | 空 |

F/G 为同固件确认 n=2，H 为最终固件确认。V 延迟最高 400ms
（编码器平台下限，接受现状），pause 0（板端相 SCORE），
落点全入容差，无 FAULT/WARN（F/G/H）。锚点 closest err
入容差量级，H 到 0 时 V≈6800（空间路径改变，D2 已批准
空载 preliminary；带载/手动 repeat 前再确认）。

## Chi / Small-step preliminary（最终固件 39c1db27，
Chi50 为 29407db0）

| 轨迹 | TF | 上 CV/spread/err | 下 CV/spread/err | 备注 |
|---|---|---|---|---|
| Chi50 | 1658 | 0.041/2844/-10,-23,1 | 0.052/1051/-89,-15,-7 | 整轨 CV 0.096，mismatch 空 |
| Chi30 | 1664 | 污染/2654/-35,-23,0 | 污染/1451/-89,-1,-23 | T 下 overshoot WARN；CV 毛刺污染 INCONCLUSIVE |
| Chi100 | 1665 | 0.032/4346/22,-23,6 | 污染/645/-89,-9,-2 | 上延迟 583ms；CV 下污染 |
| Small50 | 1666 | 污染/294/23,-16,4 | 污染/1201/30,-12,-17 | 双向走相（t_raw 2.79s）；home V WARN |

Chi spread 大：H 终段方向与 panel 相反（Chi 上 H- 快、
panel 双向 H+ 慢），panel 标定 trim 对 Chi 过 lead，H 提前
约 2.8–4.3s 停稳。落点除 Chi30 T-23 外入容差。Small-step
50% 未触发 D4 退化（退化格为下行 50% 的 RED 模型与本机
轨迹不同，如实记录未实测退化回退）。

## 异常披露

- panel1（TF1645，31e24515）：T 终段 retry-exhausted
  err+111、V 下行冲 0 限位 err-1878。已修复（36282e9）。
- panelA home 段 V retry-exhausted（起始 V=0 后果），上相
  从 V0 起跑完。
- panelD（TF1651）：V 毛刺 burst gate age=10 相计划被拒、
  整轮中止。已修复可重试（afa4544）。
- panelD2：wp2 推送丢失 n=3，不计干净轮（driver 已放慢）。
- panelE（TF1654）：T 压进 379 硬端后 -80 不能反向，
  err+117。已修复超前等待（52079ad），F/G/H 未复现。
- Chi30 首跑按 50% caps 规划（speed factor 漏设+浮点档位），
  已修复（105db40/6dbef26）后重跑。
- Chi30c（TF1663）：home 段 plan refused stale age=3 整轮
  未启动，重跑正常。home 段无重试，残余风险记录。
- 板端 SCORE v_cv 在毛刺样本下溢出（2092–3713），主机
  panel_score 同样污染，相关 CV 记 INCONCLUSIVE 不宣称。
- Geek 为烧录多次主动 reboot（PSRAM staging buffer 不释放），
  无新 panic/brownout；TF dropped/queue_overflow 全程 0。

## 板最终状态

V1901/H6024/T155 静止、输出 0、无 FAULT，固件 39c1db27。
Relay session 开，TF 段 1667 已 rotate 备份未拉取。
