# Chi spread 通用 lead 公式實施報告（2026-12-09）

Preliminary，不是验收 PASS。用户 11:56 HKT 确认继续处理仓库
并烧录验证。本批只改 lead 公式：不跑 L4、不拆 TEMP
glitch/freeze 钩子、带载未测。冻结 oracle 零改动，V 平滑
连贯第一位，T 规划安全最大 80 counts/s 不随 speed% 缩放。

口径：relay 全查（§10 中继优先），TF 每轮 rotate 备份、未
拉取（全量拉取前须问用户）；主机 panel_score 为准、板端
SCORE 参考；各轮 BM 缺口 >200 ms 均为 0、SCORE 行齐全。
固件 `ca8fb26b39d5a29c21192326b0ab2444381e1f2c921254ec98b2be6504039920`
（Arm GNU 13.3.1，text/data/bss 97452/560/16200，Geek SWD
烧录 flash_status stage=done）。基线固件 39c1db27。

## 根因与公式（离线 RED 先行）

`tools/replay_lead.py` 全查 Batch 2b 捕获（panel F/G/H、Chi
50/30/100、Small 50 共 14 相）：终端 cap/cut 只在 final leg
eligible，cap 延迟随 zone_eff=min(cap zone, 终端 leg 距离)
缩放。Panel H 终端 leg 5403/6023（全 zone，H 停稳 offset
+2796..+3398 ms）；Chi 上 H 终端 leg 0（最后非零 leg -3，
offset -158..+132 ms），panel 固定 trim 对 Chi 上过 lead
2654–4346 ms，即 spread 来源。V 同理（panel 下 leg 164、
Chi 下 leg 1 无 cap 减速、提前停稳）。

新公式 lead_i = off_i − off_V，off_i 为通用函数（终端 leg
方向/距离、整轴路径长、轴参考速度、速度档）：V/H 为 P 滞后
项＋zone_eff cap 穿越积分（方向别 cap low/k/floor，拟合
duty→速度仿射）＋const＋c·path；T 为方向/vT/终端 leg/path
回归（RMSE 约 300 ms，如实披露）。无每轨迹硬编码、无轨迹名
分支。离线 leadH 平均|误差| 187 ms、最大 401 ms；leadT
平均 336 ms。Plan 内迭代求解（阻尼 0.6、模型输入速度 clamp
至拟合范围、lead clamp、T 轴速软上限 50 以延长相实现，
规划 cap 仍 80）。Policy 测试先红（旧 leadH 3296 vs 新期望
3494 等）后绿；replay/phase/I5/H/T/terminal/a4 测试全过。

## 板上 preliminary（relay 全查）

| 轮 | TF | 上 CV/jerk/spread/err | 下 CV/jerk/spread/err | 整轨 CV | leadH 上/下 |
|---|---|---|---|---|---|
| panel1 | 1669 | 0.018/112/200/20,5,6 | 0.050/427/546/17,-13,1 | 0.037 | 2124/3496 |
| panel2 | 1670 | 0.017/98/100/-24,13,2 | 0.039/230/551/55,-8,4 | 0.030 | 2124/3492 |
| Chi50 | 1671 | 0.026/128/610/1,-23,11 | 污染/125/200/-89,0,3 | 0.100 | -1210/3463 |
| Chi30 | 1672 | 0.018/67/109/-33,-23,5 | 0.067/101/701/-89,-10,-4 | 0.056 | -1740/2887 |
| Chi100 | 1673 | 0.013/79/992/26,-23,-3 | 0.052/306/95/-89,4,8 | 污染 | -897/4899 |
| Small50 | 1675 | 0.022/87/295/-16,-1,-7 | 0.064/106/300/5,-11,-3 | 污染 | 3155/4979 |

对比基线（39c1db27）：panel 确认轮 CV 0.040/0.028、spread
上 750/294、下 400/299——本批 panel 整轨 CV 0.037/0.030
不回退，上 spread 改善至 200/100，下 spread 546/551 略高于
基线下行、仍在 500 ms 门附近。Chi50 spread 2844/1051 →
610/200；Chi30 2654/1451 → 109/701（T 下 err -23 WARN →
-4 无 WARN）；Chi100 4346/645 → 992/95（上行 T 晚停为残差）；
Small 294/1201 → 295/300。全部落点入容差（V ±100/H ±30/
T ±20），无 FAULT/WARN，段 pause 0，SCORE mismatch 除
Chi100 上 v_jerk 板端 70 vs 主机 78.7 外为空。

毛刺污染 CV 记 INCONCLUSIVE 不宣称：Chi50 下、Chi100 与
Small 整轨 CV（主机 3.5/5.8/3.8 量级，1671 毛刺）。V 启动
延迟最高 Chi30 上 701 ms、Chi100 上 589 ms（编码器平台/
毛刺，冻结门 ≤300 ms 本批未解决、如实记录）；panel 最高
391 ms。主机 post-FinishMotion 反向标记多轮 V=1，但
coast_after_fin ≤2 counts、输出 0，为读数抖动量级。

## 异常披露

- Small 首跑（TF1674）中途 VM 服务重启，driver 被杀、relay
  bridge unit 缺失、session 关闭；按既有恢复流程还原 bridge
  并重开 session，板静止输出 0 后重跑 Small（TF1675，上表）。
  首跑 home 段 V retry-exhausted WARN（V=0 目标 500，已知
  home 行为），不计入结果。
- Geek relay.diag panic 记录 seq=1（pc 0x40386bf8，与既往
  同类），本批无新 panic/brownout 证据；TF dropped/
  queue_overflow 全程 0，relay ser_dropped/tap_timeout 0。

## 板最终状态

V505/H989/T195 静止、输出 0、无 FAULT，固件 ca8fb26b。
Relay session 开，TF 段 1675 已 rotate 备份未拉取。
