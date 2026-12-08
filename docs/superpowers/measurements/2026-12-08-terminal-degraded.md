# Terminal degraded：取消终端误差停机锁存（2026-12-08）

- **Refs**：#4
- **用户决定**：2026-12-08 17:38 HKT，当前 V overshoot 应已修复，直接取消终端误差停机保护；整轨测试要能完整运行，真实使用不因超出少许误差停在原地。
- **RED commit**：`c2b436a`
- **实施 commit**：`6d0cd4f`
- **固件**：SHA-256 `1520d87695bccdbb4efe79f11f84590a5c30b90da963552f0f645efd9e72c3f8`，85,640 bytes，text 85,076、data 560、bss 15,800，已烧录上板。
- **证据口径**：relay-first（AGENTS.md §10）；relay capture 全查解析，TF 每轮 rotate 备份、未拉 TF。冒烟 TF 段 1559，panel TF 段 1560；panel 后 rotate 到段 1561。

## 1. 行为定义

- Terminal overshoot 与 retry-exhausted（done/settle/stall 三条路径）不再调用整机 FAULT、不锁存、不拒绝下一段。
- 改为每轴每段记录一次 `TERMINAL WARN <axis> <reason> rem=<rem> tick=<tick> <path>`；该轴本段标记 done/degraded、输出 0、不自动反向，允许本段结束和 repeat 整轨继续推进。
- 新 plan 时重置 degraded 状态。
- `NO_SYNC` / `N_FAULT` 保留整机 FAULT：这不是少许终端误差，而是位置不可知，继续运动没有可信位置依据。
- `stop:1` 命令本身保留：仍停输出，并清除 NO_SYNC/N_FAULT 锁存。取消的是终端误差触发的停机锁存保护。
- 代码范围只改 `Core/Src/Actuator_Control.c`；H/T/V 控制参数、cut/coast 参数、SCORE、TEMP glitch hook 未动。

## 2. RED 与静态检查

新增 `tools/test_terminal_degraded_policy.py`。改代码前在 HEAD `64f525f` 上结果为 3/4 FAIL：

- overshoot/retry-exhausted 仍调用 `gl_enter_fault`；
- 无 degraded 状态；
- `IsTargetReached` 不能在容差外结束本段；
- NO_SYNC/N_FAULT 保留整机 FAULT 的测试 PASS。

实施后 policy test 4/4 PASS。`tools/test_analyze_bm_smoothness.py` ALL PASS。`tools/check_c_gate.py` 因既有 `/tmp/score8_run1.log` 缺失未能运行，未把该项写成通过。

## 3. 板上冒烟（TF 段 1559）

Relay capture：520 行、487 BM，BM tick 单调，最大 BM tick 间隔 202 ms（1 个 >200 ms，位于静止期 BMS 交错，非运动段）。无 FAULT、无 `REFUSED: fault latched`。

| # | 触发 | warning | 结果 |
|---|---|---|---|
| 1 | `seg:5308,1925,180,50` 后 TEMP hook 注入 H=1970 | `TERMINAL WARN H overshoot rem=-45 tick=37200 done` | FinishMotion V=5342/H=1925/T=180；下一条明确命令被接受 |
| 2 | `seg:2308,1925,180,50` 后 TEMP hook 注入 H=1880 | `TERMINAL WARN H retry-exhausted rem=45 tick=48715 stall` | FinishMotion V=2331/H=2063/T=180；无锁存 |
| 3 | 下一条 `seg:2331,1925,180,50`（首次因 V=1671 burst 致 gated age=3 被 PLAN REFUSED，重发后接受） | `TERMINAL WARN H overshoot rem=64 tick=72796 settle` | FinishMotion V=2331/H=1861/T=180 |

板上已触发 overshoot done、retry-exhausted stall、overshoot settle。Retry-exhausted done/settle 两条路径未在板上单独触发，只由同一 helper 与静态测试覆盖。NO_SYNC/N_FAULT 未在板上触发，只由静态测试确认保留。

## 4. Panel preliminary 整轨（TF 段 1560）

轨迹 `(1878,6086,154)->(2042,0,224)->(3391,0,375)->(8022,0,375)->(13958,5403,261)`，speed 50/50，repeat:1。H6086 按钳制口径 H6023 标记，T375 按钳制口径 T369 标记。本轮 stand 为 0 sec。

结论：**整轨完整跑完到 `repeat finish`，无 FAULT；这只是 preliminary，不作验收 PASS。** T 多段 retry-exhausted 后 degraded，落点误差仍大；H 顶点与终点也超容差。

Relay capture 全查：1,267 行、1,116 BM，BM tick 单调，最大 BM tick 间隔 202 ms（1 个 >200 ms，位于顶点静止 dwell 的 BMS 交错；host `panel_score.py` 的 motion_gaps_gt200 为空）。Host 计分：整轨 V CV 0.082、jerk RMS 208.3、pause_count 4（总 1,200 ms、最长 300 ms；逐 scored segment pause 均为 0）。V 启动延迟：home 301 ms，up wp3/wp4/wp5 为 300/291/291 ms，down wp4/wp3/wp2 为 401/285/290 ms。

| 阶段 | FinishMotion / 停稳结果 | 说明 |
|---|---|---|
| home wp1 | V=1902（+24）、H=6046（钳制 +23；指令 -40）、T=167（+13） | home 不计分；无 warning |
| up wp2 | advance 误差 V=-36/H=+43/T=-38 | T retry-exhausted rem=42 stall；look-ahead 推进 |
| up wp3 | V=3376（-15）、H=4（+4）、T=193（钳制 -176；指令 -182） | T retry-exhausted rem=177 stall；traveled spread 4,753 ms |
| up wp4 | V=8025（+3）、H=4（+4）、T=199（钳制 -170；指令 -176） | T retry-exhausted rem=171 stall；traveled spread 5,258 ms |
| up wp5 顶点 | V=13943（-15）、H=5479（+76）、T=204（-57） | T retry-exhausted rem=57 stall；H overshoot rem=-76 settle；traveled spread 300 ms，all-axis spread 6,554 ms |
| down wp5 | advance 误差 V=-15/H=+37/T=-48 | look-ahead 推进；无新 warning |
| down wp4 | V=8042（+20）、H=1（+1）、T=218（钳制 -151；指令 -157） | T retry-exhausted rem=152 stall；traveled spread 7,360 ms |
| down wp3 | V=3405（+14）、H=1（+1）、T=220（钳制 -149；指令 -155） | T retry-exhausted rem=150 stall；traveled spread 5,343 ms |
| down wp2 | advance 误差 V=+577/H=+1/T=-4 | look-ahead 推进，V 未到锚点即推进到 wp1 段 |
| down wp1 终点 | V=1893（+15）、H=6054（钳制 +31；指令 -32）、T=216（+62） | T retry-exhausted rem=-65 stall；H overshoot rem=-31 settle；traveled spread 5,707 ms，all-axis spread 6,459 ms；随后 `repeat finish` |

Panel warning 全清单（9 条）：

- `TERMINAL WARN T retry-exhausted rem=42 tick=145689 stall`
- `TERMINAL WARN T retry-exhausted rem=177 tick=153549 stall`
- `TERMINAL WARN T retry-exhausted rem=171 tick=159556 stall`
- `TERMINAL WARN T retry-exhausted rem=57 tick=166065 stall`
- `TERMINAL WARN H overshoot rem=-76 tick=172824 settle`
- `TERMINAL WARN T retry-exhausted rem=152 tick=182385 stall`
- `TERMINAL WARN T retry-exhausted rem=150 tick=190796 stall`
- `TERMINAL WARN T retry-exhausted rem=-65 tick=198005 stall`
- `TERMINAL WARN H overshoot rem=-31 tick=205065 settle`

## 5. 健康与最终状态

- Relay 会话已关闭；`ser_dropped=0`、`tap_timeout_dropped=0`、`pump_dropped_no_consumer=0`。Geek panic 记录仍为 2026-12-08 约 16:06 的既有记录，本任务期间无新 Geek panic、无目标板 brownout/panic/restart（计划内烧录复位除外）。
- TF logger 运行中，当前段 1561，`dropped_records=0`、`queue_overflow_dropped=0`。未拉 TF。
- 板最终静止 V=1893/H=6054/T=216，BM 输出 0，无 FAULT 锁存。
- 未进入 I3/L2/L3/L4/Phase 4。下一步等用户决定 I3/L2 sequencing 与 I10/I11。
