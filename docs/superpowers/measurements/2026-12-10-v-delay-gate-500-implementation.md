# V 启动延迟门 300 ms → 500 ms 实施报告（2026-12-10）

> 仓库 `~/workspace/elder-lifter-stm32/github-repo`，issue #4。
> 依据：重评报告
> `docs/superpowers/measurements/2026-12-10-v-delay-gate-reevaluation.md`
>（commit 1debb09），用户已批准改门。
> 本任务为纯离线实施：**不改固件、不改 trim、不烧录、不跑板、不跑
> 带载／L4／final test、不拉 TF 全量**。板上仍为 M1+M3 固件。

## 结论（先说）

1. 门已由 300 ms 改为 500 ms（逐腿），量测口径不变。
2. 新门测试 5/5 通过，全量测试 136/136 通过。
3. 历史 10 轮 Tier 1 运行用新门重评：V 延迟逐腿 19/20 通过、
   轮级 9/10 全过，但 **10 轮整体仍全部 FAIL**（spread 门），
   未制造任何一次通过。

## 1. 改动文件

| 文件 | 改动 |
|---|---|
| `AGENTS.md` §3 | 「V 启动延迟 ≤300 ms」→「≤500 ms」；标定句补「启动延迟 0（输出延迟口径；同固件位置变化延迟 397／497 ms）」；加一段口径说明：量测口径不变（位置变化延迟，去毛刺后 V 首次移动 ≥3 counts，BM 100 ms 量子）；门值 2026-12-10 由 300 ms 改为 500 ms（用户批准，依据重评报告；其余各门、判分顺序、spread 门均不动） |
| `tools/panel_score.py` | 新增 `V_START_DELAY_GATE_MS = 500`（附标定依据与口径注释）与 `v_start_delay_pass(delay_ms)`（≤500 为 True、>500 为 False、无量测为 None）；每段 `rep` 新增 `v_start_delay_pass`；JSON 顶层新增 `v_start_delay_gate_ms`；文本输出新增门值行。**量测代码本身未动**：`v_start_delay_ms` 仍按去毛刺后首次 ≥3 counts 计算。此前 scorer 只报数值、不判门，门只存在于 AGENTS.md 文字中；本次把门落实为 scorer 中的具名常量与逐腿判门结果 |
| `tools/test_v_delay_gate.py`（新增） | TDD 失败测试（§2）：常量、边界判门、oracle 文本、scorer 端到端合成 log 判门 |
| 本报告 | `docs/superpowers/measurements/2026-12-10-v-delay-gate-500-implementation.md` |

## 2. TDD 过程

先写失败测试，再改代码（AGENTS.md §2 强制流程）。

RED（改代码前，`python3 tools/test_v_delay_gate.py`）：5 个测试
4 error＋1 failure——`V_START_DELAY_GATE_MS`／`v_start_delay_pass`
不存在，两个 scorer 端到端测试因子进程退出失败而 error，
oracle 文本测试因 AGENTS.md 仍为 ≤300 ms 而 failure。
（RED 过程中发现并修正一处测试自身问题：合成 log 初版用裸文本行，
`uptime_ms` 为 None 致 panel_score 后处理段崩溃；改为与真实 TF log
一致的 JSON 行后，合成 log 在旧代码上亦可正确算出
`v_start_delay_ms`＝500，确认 RED 失败只源于门未改、而非 log 无效。）

GREEN（改代码后）：新测试 5/5 通过。边界覆盖：
400 ms 通过、500 ms 通过（含边界）、501 ms 失败、584 ms 失败
（Tier 2 尾部 Chi100 上行腿）、601 ms 失败（Tier 1 唯一 excursion，
epoch 308 Chi50 r2 上行）、None 无判门。

## 3. 全量测试

`python3 -m unittest discover -s tools`：**136 个测试全部通过，
用时 7.3 秒**（复核一轮同为 136/136）。
说明：任务简报所称「去掉慢的 test_avatar_install、全量约 4 分钟」
在本仓不适用——本仓无 `test_avatar_install`（属另一仓的测试），
全量即上述 136 个 unittest，实测 7.3 秒；`tools/check_c_gate.py`
为需 `/tmp/score8_run*.log` 的独立 host 检查，非 unittest 套件
成员，本次未跑（与本次改动无关，门改动不触及 C gate block）。

## 4. 历史重评（新门，离线）

方法：取重评报告 Tier 1 的 20 条已评分腿（`v_delay_tier1.csv`，
含 formal-r1 上行 378 ms 更正——该段 score JSON 误标 home，
值取 A/B 报告）逐腿判 ≤500 ms；spread 取各轮 `*score*.json`
的 `settle_spread_traveled_ms`，spread 门不变（≤500 ms）。
脚本与输出见证据目录（`reeval_tier1.py`、`reeval_out.txt`）。
Home 段不入计分（2026-12-07 用户决定），即使其 JSON 中亦有
`v_start_delay_ms` 值（如 panel-new seg0 500 ms）。

| 运行 | 上行 v_delay | 下行 v_delay | V 延迟轮级 | 每轮最小 spread | 整体 |
|---|---|---|---|---|---|
| 软件优化 panel-new（ep308） | 273 ✓ | 386 ✓ | 全过 | 1101 | FAIL |
| 软件优化 chi50-new r1（ep308） | 400 ✓ | 391 ✓ | 全过 | 901 | FAIL |
| 软件优化 chi50-new r2（ep308） | 601 ✗ | 390 ✓ | 不过 | 613 | FAIL |
| panel-repeat r1（ep309） | 272 ✓ | 285 ✓ | 全过 | 1206 | FAIL |
| panel-repeat r2（ep309） | 372 ✓ | 285 ✓ | 全过 | 1402 | FAIL |
| panel-repeat r3（ep309） | 372 ✓ | 389 ✓ | 全过 | 901 | FAIL |
| 正式 formal r1（ep311） | 378 ✓ | 292 ✓ | 全过 | 1202 | FAIL |
| 正式 formal r2（ep311） | 379 ✓ | 292 ✓ | 全过 | 1202 | FAIL |
| 正式 formal r3（ep311） | 377 ✓ | 391 ✓ | 全过 | 1105 | FAIL |
| 恢复 restore r1（ep312） | 373 ✓ | 286 ✓ | 全过 | 696 | FAIL |

汇总：

- V 延迟逐腿：**19/20 通过**（300 ms 门下为 7/20）。
- V 延迟轮级全过：**9/10 轮**（300 ms 门下为 1/10）。
  唯一仍不过的是软件优化 epoch 308 Chi50 r2 上行 601 ms 腿。
- Spread：每轮最小 spread 613／696／901／901／1101／1105／
  1202／1202／1206／1402 ms，**全部 >500 ms**，与重评报告 §5
  的逐轮最小 spread 清单逐项一致。
- 整体验收：**10 轮仍全部 FAIL**。改门不制造任何一次通过，
  只把 V 延迟这一项从「恒红」恢复为「有条件通过」的有效哨兵。

一处口径差异说明：panel-new seg1 的 spread 在 JSON 中为
11566 ms，是已知的 T 中途停顿记分假象；重评报告 §5 写其末次口径
为 1101 ms，panel-repeat-3x 报告 §5 写为 1202 ms。本重评采用
1202 ms（panel-repeat-3x 报告为该假象的原始出处）；该轮最小值
仍为 seg2 的 1101 ms，两种读法下该轮与全部结论均不受影响。

## 5. Oracle 变更自测（AGENTS.md §3 要求）

- **已知失败仍判 FAIL**：10 轮 Tier 1 运行在 500 ms V 延迟门下，
  因 spread 门仍超，整体仍判 FAIL（§4）。通过。
- **已知通过须判 PASS**：全库 144 腿中不存在已知全过运行
  （没有任何一轮同时通过全部冻结门），PASS 侧自测无法从历史
  证明。第一轮全过的运行出现时，须以它作为 PASS 侧自测补记。
  与重评报告 §6 结论相同。

## 6. 未改动（有意保留）

- 固件 `Core/Src/Actuator_Control.c`：未动。门是主机判分口径，
  不进控制代码；板端 SCORE 的 `v_delay` 只报数值，不判门。
- `tools/replay_a4.py`、`tools/test_a4_policy.py` 及 C 代码注释中
  的「≤300 ms」：未动。那是 a4 起步助推设计时（2026-12-09）的
  历史 RED 证据——当时基线延迟 401／500 ms 对照当时的 300 ms 门；
  改写它们等于改写历史。a4 助推本身的行为与参数亦未动。
- 其余各门（CV ≤0.15、jerk ≤950、停顿 0、spread ≤500 ms、
  落点容差、停后无反向）与判分顺序：未动。
- 未烧录、未跑板、未改 trim；未跑带载／L4／final test；
  未拉 TF 全量（重评只用已存档的 `*score*.json` 与 Tier 1 CSV）。

## 7. 待办（不在本次范围）

1. PASS 侧自测补验：首个全过运行出现时补记（§5）。
2. 601 ms 腿（epoch 308 Chi50 r2 上行）仍超 500 ms 门，原因未定位
   （A/B 对照已证非固件效应）；是否立项追踪，待用户决定
   （重评报告 §7 第 3 项）。

## 8. 证据目录

- 实施证据：
  `~/workspace/goals/elder-lifter-stm32-controller/hidden_files/v-delay-gate-500-implementation-2026-12-10/`
  （`reeval_tier1.py`、`reeval_out.txt`）。
- 重评证据（既有）：
  `~/workspace/goals/elder-lifter-stm32-controller/hidden_files/v-delay-gate-reevaluation-2026-12-10/`
  （`v_delay_tier1.csv` 等）。
- 历史评分 JSON：各轮 `*score*.json`（见 §4 脚本中的路径表）。
