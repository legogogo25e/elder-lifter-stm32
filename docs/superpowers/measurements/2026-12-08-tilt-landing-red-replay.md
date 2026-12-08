# T 落点 RED 重放（2026-12-08）

- **Refs**：#4、#6
- **Spec**：`docs/superpowers/specs/2026-12-08-tilt-landing-fix-spec.md`（commit `0d47651`）
- **工具**：`tools/replay_tilt.py`、`tools/test_tilt_landing_policy.py`
- **证据**：panel relay capture（TF 段 1560，固件 `1520d876`），
  `terminal-degraded-2026-12-08/panel.txt`；relay capture 全查解析，未拉 TF。
  BM 1,116 行，最大间隔 202 ms（1 个 >200 ms，顶点静止 dwell BMS 交错）。

## 重放结果

T 驱动区间（Tout≠0）与共享 cap 预测 `28+rem_along*0.03` 对照：

| 区间 tick | 时长 s | T 起→止 | 目标 | 速度 counts/s | Tout 起→止 | cap 预测最大误差 |
|---|---:|---|---:|---:|---|---:|
| 131420–132325 | 0.905 | 180→171 | 154 | 9.9 | -24.5→-24.7 | 4.38 |
| 144337–145595 | 1.258 | 167→181 | 224 | 11.1 | 26.8→26.6 | 2.91 |
| 152748–153448 | 0.700 | 186→192 | 369 | 8.6 | 33.5→33.3 | 0.04 |
| 158765–159456 | 0.691 | 193→198 | 369 | 7.2 | 33.3→33.1 | 0.05 |
| 165273–165964 | 0.691 | 199→203 | 261 | 5.8 | 28.3→28.4 | 1.56 |
| 180634–182285 | 1.651 | 204→217 | 369 | 7.9 | 29.7→32.6 | 0.05 |
| 190010–190696 | 0.686 | 218→219 | 369 | 1.5 | 32.5→32.5 | 0.03 |
| 197204–197905 | 0.701 | 220→219 | 154 | 1.4 | -27.8→-27.6 | 2.38 |

目标 369 的区间 cap 预测误差 ≤0.05，证明输出被共享 cap 精确钳制；
其余区间输出低于 cap（巡航+误差修正本身更低），同样远低于
达到规划 35 counts/s 所需占空比。全部区间速度 1.4–11.1 counts/s。

Still 检测模拟（每 tick |ΔT|≤2 记 still、连续 3 次触发）：
每个驱动区间模拟触发 2 次（180634 区间跨两段共 4 次），与板上
`GLITCH REDRIVE T ... stall` 时序一致：redrive 间隔约 295–300 ms，
第三次触发即 `TERMINAL WARN T retry-exhausted ... stall` 切断驱动。
板上共 7 条 T retry-exhausted warning，rem 分别为
42/177/171/57/152/150/-65。

## 静态测试 RED

`tools/test_tilt_landing_policy.py` 在 HEAD `0d47651`（代码未改）结果 2/4 FAIL：

- `test_t_cap_not_shared_h_700_zone` FAIL：T 仍共享 H 700-count cap；
- `test_t_stall_uses_window_net_progress` FAIL：无 T 窗口净进展 stall 检测；
- V/H still 检测保留、TERMINAL WARN 与 NO_SYNC/N_FAULT 保留两项 PASS。

RED 成立：机制复现，下一步板上 T 占空比-速度与终端滑行标定，
标定后才改控制代码。
