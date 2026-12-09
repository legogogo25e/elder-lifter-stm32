# Phase 4 TEMP 钩子拆除报告（2026-12-09）

Preliminary，不是验收 PASS。用户批准 Phase 4 拆 TEMP 钩子后跑
L4，并确认继续处理仓库并烧录验证。本批只拆钩子＋panel 一轮
确认不回退；L4 由独立 reviewer 另行执行，未跑。带载未测。
冻结 oracle 零改动，V 平滑连贯第一位。

口径：relay 全查（§10 中继优先），TF 每轮 rotate 备份、未
拉取（全量拉取前须问用户）；主机 panel_score 为准、板端
SCORE 参考。固件
`20bcb4ac521a0bef0e3b8cd51ef666fc098029243e9f22be110c35cdae4d7d14`
（Arm GNU 13.3.1，Debug/ make all 后手动 objcopy，96360
bytes，text/data/bss 95796/560/16176；基线 ca8fb26b 为
97452/560/16200，text −1656、bss −24）。Geek SWD 烧录
flash_status stage=done。

## 拆除内容（全仓 grep 先行）

- TEMP glitch 钩子：`Actuator_Glitch_Arm/Disarm`、gl_hook
  状态、read-loop RAW 替换分支、Debug_Serial `glitch:`/
  `glitch:off` handler、header 原型，全部删除。
- TEMP freeze 钩子：`Actuator_Freeze_Arm/Disarm`、gl_freeze
  状态、read-loop freeze/resync 分支、Debug_Serial
  `freeze:`/`freeze:off` handler、header 原型，全部删除。
- 不留 #ifdef。删除后 Core/ 内 grep
  `TEMP|gl_hook|gl_freeze|Glitch_Arm|Freeze_Arm|"glitch|"freeze`
  零命中。
- 正常毛刺门逻辑保留未动：gl_update、gl_last_good/gl_gated
  等 gate 状态与 feed 路径原样（新 policy 测试断言保留）。
- 测试同步：删除 tools/test_freeze_hook_policy.py，新增
  tools/test_temp_hook_removal_policy.py（钩子 token 全缺席＋
  gate 保留）。全量 policy/replay 测试 52 个全过
  （python3 -m unittest discover -s tools）。

## 烧录与冒烟

- 首次 flash_file 报 staging buffer 分配失败（已知 PSRAM
  staging 不释放）；Geek 主动 reboot 后重烧成功，
  flash_status done，swd.disconnect。
- Geek reboot 后 relay session 关闭；bridge 重启＋新
  session（epoch 242）恢复，计数器 ser_dropped/
  tap_timeout_dropped/pump_dropped_no_consumer 全 0，
  panic 记录仍 seq=1 旧记录（pc 0x40386bf8），无新
  panic/brownout 证据。
- 冒烟：V504/H989/T195 静止、输出 0、无 FAULT/WARN
  （TF 段 1676，rotate 备份未拉取）。

## Panel preliminary 一轮（50/50，TF 段 1677，relay 全查）

轨迹 1878,6086,154 → 2042,0,224 → 3391,0,375 →
8022,0,375 → 13958,5403,261。BM 623 行，tick 单调，
最大缺口 156 ms、>200 ms 缺口 0，SCORE 2 行齐全，
score_mismatch 空，valid=true。home/stand/finish 全到达，
无 FAULT/WARN。

| 段 | CV | jerk | spread | 落点 err V/H/T | v_delay | pause |
|---|---|---|---|---|---|---|
| 上 | 0.024 | 189 | 100 | −22/−7/+2 | 277 | 0 |
| 下 | 0.042 | 280 | 490 | +40/+6/+2 | 292 | 0 |
| 整轨 | 0.024 | 189 | — | — | — | 0 |

对比 Chi spread 报告 panel 两轮（ca8fb26b）：整轨 CV
0.037/0.030 → 0.024；上 spread 200/100 → 100；下 spread
546/551 → 490；落点全入容差（V ±100/H ±30/T ±20）。
不回退。leadH 上 2127/下 3493，与基线 2124/3496 量级
一致（公式未动）。主机 post-FinishMotion 反向标记上行
V=1、coast_after_fin ≤2 counts、输出 0，为读数抖动量级
（同基线披露口径）。

## 板最终状态

H6029/T156 静止、输出 0、无 FAULT（V 末采样为 1671
毛刺值，停稳 err +40 对应 V≈1918），固件 20bcb4ac。
Relay session 开，TF 段 1677 已 rotate 备份（130239
bytes）未拉取，现段 1678。L4 未跑，待独立 reviewer。
