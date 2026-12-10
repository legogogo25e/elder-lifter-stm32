# V 启动延迟门重新评估 plan（2026-12-10）

> Spec：`docs/superpowers/specs/2026-12-10-v-delay-gate-reevaluation-spec.md`。
> 纯离线评估：不改代码、不改门、不改 trim、不烧录、不跑板、
> 不跑带载／L4／final test、不拉 TF 全量。
> 工作目录与证据目录：
> `~/workspace/goals/elder-lifter-stm32-controller/hidden_files/v-delay-gate-reevaluation-2026-12-10/`。

## 步骤

### 1. 提取全部历史已评分段（已完成，见证据目录）

- 脚本 `extract_v_delay.py` 遍历 hidden_files 全部 `*score*.json`，
  提取每段 `v_start_delay_ms`、home 标志、方向（由上一段终点位置
  与本段目标位置推断）、来源文件。
- 结果：340 段含 v_delay 值，其中非 home 已评分段 273 段。

### 2. 按预注册规则清洗与分层（已完成）

- 排除 v_delay = 0 的 86 腿（毛刺触发，见 spec §2.2 规则 2）。
- 排除 home 段（67 段）、TF／recon 重复计分与多航点 8 段格式
  （Tier 0，共 43 腿干净值，另作记录不入统计）。
- 排除 aborted 运行 1 个文件。
- 正式臂 r1 上行 378 ms 按 A/B 报告 §3.1／§4.1 由 home 误标
  更正为已评分腿。
- 分层：Tier 1（20 腿）／Tier 2（124 腿）／合并（144 腿）；
  输出 `v_delay_tier1.csv`、`v_delay_tier2.csv`。

### 3. 分层分布统计（已完成）

- 脚本 `analyze.py`：每层 n、排序值、最小／p5／p25／中位／p75／
  p95／最大、均值、标准差；分方向中位与超标率；
  候选门 300／350／400／450／500／600 下逐腿通过率与轮级全过率；
  输出 `analyze_out.txt`。

### 4. 候选方案逐项评估（已完成）

- 对 G0–G6（维持 300、放宽 400、放宽 500、按方向分设、
  统计口径、改量测口径、放宽 600）计算覆盖率（逐腿＋轮级），
  评估误判风险与对验收结论的影响，写入报告 §4。

### 5. 口径溯源（已完成）

- 核对 `2026-12-04-original-chi-smoothness-benchmark.md`：
  原始版输出延迟 0 ms、位置延迟 397／497 ms。
- 核对 `tools/panel_score.py`（约 442 行）：
  `v_start_delay_ms` 为去毛刺后位置变化 ≥3 counts 的首个
  BM tick，属位置延迟量测。
- 结论写入报告 §1：标定量测与执行量测不是同一量。

### 6. 机制证据并列（已完成）

- A/B 对照：正式臂中位 377.5 ms vs M1+M3 臂中位 372.5 ms
  （Tier 1 分固件），超标 4/6 vs 9/14，无固件效应。
- 段首形态：duty 首 tick 即达 a4 floor、编码器 raw 冻结
  200–340 ms（A/B 报告 §1–§2）。
- 单轴起步测量（2026-12-09）：V+ 中位 350 ms、V− 393 ms；
  单读对照 V+ 501／V− 401 ms；编码器约 250 ms 更新一次。
- 分会话／分目录中位漂移：284.5–500 ms（报告 §3.4）。

### 7. Oracle 变更自测（已完成，AGENTS.md §3 要求）

- 把推荐门 retrospectively 用于 10 轮 Tier 1 运行：
  逐腿通过率与轮级全过率见报告 §6；
  检查已知失败是否仍判 FAIL（spread 门独立存在）。
- 说明 PASS 侧自测：全库无已知全过运行，PASS 侧无法从历史证明。

### 8. 写中文测量报告（本任务交付）

- `docs/superpowers/measurements/2026-12-10-v-delay-gate-reevaluation.md`：
  明确推荐值与理由、不推荐的方案与原因、逐段数据与来源、
  待用户裁决事项。报告须如实标注一处既往中位值更正
  （12 腿诊断集 proper 中位 379 ms，既往报告写的 372 ms
  为下中位值，见报告 §2.4）。

### 9. 提交与同步（本任务收尾）

- commit（Refs #4）＋ `gh` push；推送后下载远端内容与本地
  diff 核对（只看 commit sha 或 size 不够）。
- issue #4 留言同步进展与待裁决事项。
- 完成后停步汇报，等待用户裁决是否改门；不自行改门、
  不改 AGENTS.md、不改 scorer。
