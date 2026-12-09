# a4 起步助推 spec（2026-12-09）

- **Refs**：#4
- **用户批准**：2026-12-09 10:24 HKT 选择先做 a4。
- **范围**：只修 V 轴段起步延迟（限距离/限时起步助推）；不改
  H/T 控制参数或行为，不动 V 落点/终端 cap/毛刺门，不进入
  Batch 2b/L4/Phase 4。CV 0.265 结构问题属 2b，本批只要求
  不恶化。
- **优先级**：V 平滑连贯第一位；不得延迟 H/T 或停顿换同步。
- **证据口径**：relay-first（AGENTS.md §10）；relay capture 全查，
  TF 每轮 rotate 备份、不拉 TF（全量拉取前先问用户）。
  Preliminary 不作验收 PASS。

## 1. 已确诊机制（基线 panel，TF 段 1586，固件 2bd8e6b0）

现行 V 起步：duty ramp 300 ms（上）/600 ms（下），继承同向旧
duty 为 ramp 起点，进度 P 修正 clamp ±6；cruise duty =
clamp(8+vv*0.03, 12, 95)，vv=|dist|/段时长。段时长由三轴最慢
决定，H/T 主导时 vv 很小、cruise duty 贴最小值 12。

基线 panel 各段起步（relay capture 全查，BM tick 相对段首行，
V 位置/输出）：

| 段 | V 距离 | 起步 duty 序列 | 首次位移≥3 |
|---|---:|---|---:|
| up wp2 | +132 | 10,10,12,12 | 401 ms |
| up wp3 | +1382 | 14,22,29,34 | 300 ms |
| up wp4 | +4896 | 39,45（已在动） | 100 ms |
| up wp5 | +6346 | 41（已在动） | 100 ms |
| down wp4 | -5936 | -10,-10,-13,-18,-24 | 500 ms（-30 时动） |
| down wp3 | -4648 | -18,-24,-29 | 301 ms |
| down wp2 | -1810 | -26（已在动） | 100 ms |
| down wp1 终点 | -184 | -16,-15,-15 | 301 ms |

结论：静止起步时 duty 长时间停留在实机破静摩擦带以下
（V+ 约 12、V- 约 24–30；空载最小启动标定 V+ 8–10/V- 3–5
是持续蠕动门槛，不等于段起步破静摩擦所需 duty）。延迟有
黏滞随机性，单样本不作趋势；结构性原因是 ramp+低 cruise
使 duty 穿越破静摩擦带太晚。冻结门 V 启动延迟 ≤300 ms，
基线最高 501 ms（host 口径）。

## 2. 设计：限时/限距离 duty floor

只在 V 段起步且未动时把 duty 抬到方向别 floor，动后立即
退出回现行 ramp/巡航：

- 触发条件（全部满足）：V 轴（i==0）；段内 elapsed ≤
  `CC_A4_WINDOW_MS`（600 ms）；gated 位移沿计划方向
  < `CC_A4_MOVE_COUNTS`（3 counts）；`gl_age[0]<=2`
  （毛刺盲区不助推）；未 done/cut/degraded/fault（由
  b1_axis_duty 既有路径保证，助推在 duty 计算处）。
- 幅度：`duty = max(duty, floor)`，floor 方向别：
  V+ `CC_A4_POS_DUTY`、V- `CC_A4_NEG_DUTY`，初值 22/34
  （高于实测破静摩擦带、低于巡航 duty 量级），板上标定
  可调（编译期 -D 覆盖，与 CC_V_*/CC_H_* 同例）。
- 退出：位移 ≥3 counts 或 elapsed >600 ms，任一即回现行
  ramp（ramp 按段首计时，退出时已推进，不回跳到低 duty
  起点）。终端 cap 与 duty slew 在助推之后照常施加：
  短段/近目标时 cap 仍是上限，助推不得越过终端 cap；
  zone 内退出落差被 slew（8/tick）平滑。
- 不改：H/T 全部路径、V cruise/ramp/P 修正、终端 cap
  公式与参数、cut/coast/bias、毛刺门、stall/redrive、
  SCORE。助推只抬高起步未动期间的 duty 下限。

## 3. RED（先行）

`tools/replay_a4.py`：以基线 panel 起步 duty 序列与破静摩擦
带重放，证明现行 duty 穿越破静摩擦带时刻 >200 ms（wp2/
down wp4），且助推 floor 从 t=0 高于带、触发/退出条件在
模拟序列（未动→动、超时、短段 cap 钳制、盲区 age>2）下
正确。`tools/test_a4_policy.py` 静态检查助推宏与有界条件
存在、H/T 与终端参数未动。RED 在实施前须失败（无助推）。

## 4. 板上验证

- 多样本延迟分布：seg 定向起步（V+/V-、代表速度档
  30/50/100、短段小位移不过冲），每案记录延迟/落点。
- panel preliminary 整轨完整跑：延迟/CV/jerk/停顿/落点/
  spread 对比基线（CV 0.265、延迟最高 501、spread
  7008、H 顶点 +24/终点 +10、T +2）。
- 中继健康每轮检查；BM 缺口 >200 ms/缺 BM >1%/缺 SCORE
  行即重跑。任一 FAIL 或需改 H/T/终端参数即停步汇报。
