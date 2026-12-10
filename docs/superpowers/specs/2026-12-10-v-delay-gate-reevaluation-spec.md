# V 启动延迟门重新评估 spec（2026-12-10）

> 仓库 `~/workspace/elder-lifter-stm32/github-repo`，issue #4。
> 本 spec 只定义评估任务本身：**评估不改代码、不改门、不改 trim**。
> 门的任何改动须用户最终拍板；拍板前冻结 oracle（AGENTS.md §3）一字不动。

## 1. 背景与问题陈述

- 冻结 oracle（AGENTS.md §3）规定 V 启动延迟 ≤300 ms（逐腿），
  与整轨 CV ≤0.15、jerk RMS ≤950、停顿 0 共同构成 V 平滑门第一关。
  门的标定依据写在 AGENTS.md §3：
  「以原始版 Chi 实测标定：归一化 CV 0.110、jerk RMS 895.5、
  启动延迟 0、停顿 0」。
- 现状（截至 2026-12-10 诊断与 A/B 对照，
  `docs/superpowers/measurements/2026-12-10-v-delay-diagnosis-ab.md`，
  commit `578b29e`）：
  - a4 助推被 withholding 的假说已证伪；
    超标形态为 duty 已给足、编码器 raw 原地冻结（2–4 个已接受样本，
    约 200–340 ms），首动落在第 3 还是第 4 个 BM tick 决定过门与否。
  - 正式固件臂 4/6 腿超标、M1+M3 臂 3/6 腿超标，
    Fisher 精确检验 p=1.0，无显著固件效应。
  - 12 腿诊断集 8 腿超标；300 ms 门维持至今，未放宽。
  - 板上为 M1+M3 固件 `78f2db52`。
- 本次任务回答的问题：**以现有全部已评分段数据为依据，
  300 ms 门是否仍是正确的门？若不是，改成什么、凭什么？**
  候选方向包括维持、放宽、按轴／方向分设、按分布分位设门、
  改量测口径等（见 §4）。每种方案须给出覆盖率、误判风险、
  对验收结论的影响、与冻结 oracle 的关系。

## 2. 评估范围与语料定义

### 2.1 语料分层（预注册，执行前定死）

| 层 | 定义 | 用途 |
|---|---|---|
| Tier 1（主层） | 2026-12-10 现行时代、现行 scorer 的 2 腿冷启动 panel/Chi 运行：软件优化 epoch 308（6 腿）＋panel 3 次重复 epoch 309（6 腿）＋正式固件 A/B epoch 311（6 腿）＋烧回恢复轮 epoch 312（2 腿），共 20 腿 | 决策主依据 |
| Tier 2（支撑层） | 2026-12-09／10 其余 panel/Chi 2 腿重复运行（batch2b、chi-spread、start-stop-comp、L4、axis-offset、axis-offset-recheck、comp-recheck、phase4、poll-order、rx-framing），清洗后 124 腿 | 稳健性检验：结论是否只在主层成立 |
| Tier 1+2 合并 | 144 腿 | 全库口径 |

### 2.2 清洗规则（预注册，逐条有出处）

1. **home 段排除**：2026-12-07 用户决定 home 段不入测试范围；
   panel_score.py 亦标注 home 段「只报告、不计分」。
   （panel-repeat-3x 报告 §6 已据此更正过一次计数。）
2. **v_delay = 0 排除**：0 值在既往报告中已一致定性为毛刺触发、
   不作证据（axis-offset §结论、axis-offset-recheck §4.4、
   comp-recheck §「delay=0 同为段首毛刺触发，不作延迟通过证据」）。
   机制上亦不成立：A/B 诊断证实冷启动时编码器至少冻结约 200 ms，
   0 ms 不可能是冷启动实测值，只能是段首毛刺越过 ≥3 counts 阈值、
   或 V 在段首已在运动（非冷启动）。
3. **重复计分排除**：同一运行的 TF／recon 两份计分只计一次
   （relay-stage1-prep 目录整批排除，另含 smallstep 矩阵格式）。
4. **多航点 8 段格式排除**：a4-start-boost、h-landing、
   terminal-degraded、tilt-landing 的 8 段 panel 计分文件为
   多航点分段格式，含 look-ahead 直通腿（V 在段首已在运动，
   v_delay 恒为 0 或 100 ms 量级），与 2 腿冷启动格式不可比；
   其报告自述的整理值（如 a4 的 401/300/400）另作定性旁证，不入统计。
5. **中断／不完整运行排除**：文件名标注 aborted 的运行
   （chi50-new-r2-aborted）排除；计分腿不足 2 腿的残缺文件
   在逐腿统计中只计其干净腿，轮级统计中标注。
6. **一件更正**：正式臂 r1 上行腿在 score JSON 中被误标 home
   （PLAN REFUSED 重试致 scorer 误标，A/B 报告 §3.1 已说明），
   按报告计为已评分腿，值 378 ms，来源标注为报告而非 JSON。

### 2.3 量测口径（评估的靶子，必须先讲清）

- `v_start_delay_ms`（`tools/panel_score.py`）：
  段首 BM tick 起，去毛刺后 V 位置首次偏离段首位置 ≥3 counts
  的时刻减段首 tick。**这是位置变化延迟，不是输出延迟**，
  以 100 ms BM tick 量子化（±1 tick 即翻转过门与否）。
- 标定值「启动延迟 0」的原始出处
  （`2026-12-04-original-chi-smoothness-benchmark.md`）：
  原始版固件 `1981197b` 的 V **首次输出延迟 0 ms**，
  但同表 **首次位置变化延迟 397／497 ms**（两 traveled 段），
  报告原文：「首次位置变化延迟约 400–500 ms 为 V 启动滞后与
  150 ms 轮询相位的叠加，输出延迟为 0」。
- 因此评估必须回答：300 ms 门是按哪种量测标定的？
  若按输出延迟标定、按位置延迟执行，则门从未有过标定依据——
  这是本次评估须检验的核心口径问题，不是数值微调问题。

## 3. 评估方法

1. 离线提取全部历史 `*score*.json` 的 `v_start_delay_ms`
   （脚本 `extract_v_delay.py`），按 §2.2 清洗，按 §2.1 分层。
2. 每层报告：n、排序值、最小／p5／p25／中位／p75／p95／最大、
   均值、标准差；分方向（上行／下行）中位与超标率；
   候选门 300／350／400／450／500／600 下的逐腿通过率与轮级
   全过率（轮级：同一运行的全部计分腿都过门才算该轮过门）。
3. 逐项评估候选方案（§4），每项给覆盖率、误判风险、
   对验收结论的影响、与冻结 oracle 的关系。
4. 口径溯源：核对原始 benchmark 报告与 `panel_score.py` 源码，
   确认标定量测与执行量测是否同一量。
5. 机制证据并列：A/B 对照（固件效应）、段首 duty／编码器冻结形态、
   单轴起步测量（2026-12-09 start-delay 报告：V+ 中位 350 ms、
   V− 中位 393 ms；单读对照 V+ 501／V− 401 ms；编码器约 250 ms
   更新一次）、分会话中位漂移。
6. Oracle 变更自测（AGENTS.md §3 要求）：把推荐门 retrospectively
   用于全部 Tier 1 运行，检查已知失败是否仍判 FAIL；
   并说明已知全过运行是否存在、PASS 侧自测能否成立。
7. 产出中文测量报告，给出明确推荐值与理由、
   以及不推荐的方案与原因；报告须附逐段数据与来源。

## 4. 候选方案（评估清单，逐项裁决）

| 编号 | 方案 | 定义 |
|---|---|---|
| G0 | 维持 300 ms | 现行 oracle 不动，逐腿 ≤300 ms |
| G1 | 放宽至 400 ms | 逐腿 ≤400 ms |
| G2 | 放宽至 500 ms | 逐腿 ≤500 ms |
| G3 | 按方向分设门 | 上行／下行不同门（如上 500／下 300，或上 500／下 400） |
| G4 | 统计口径 | 轮级中位 ≤300／400 ms，或每轮允许 ≤1 腿超 300 ms |
| G5 | 改量测口径 | 门改回输出延迟（如首个非零 OUT ≤300 ms），位置延迟降级为诊断指标 |
| G6 | 放宽至 600 ms | 逐腿 ≤600 ms（覆盖全部 Tier 1 观测） |

评估维度（每项必答）：逐腿覆盖率、轮级全过率、误判风险
（误放：把真实退化判通过；误杀：把正常波动判失败）、
对当前验收结论的影响（改门后有无运行变 PASS——注意 spread 门
仍独立存在）、与冻结 oracle 的关系（是否改判分顺序、是否动
V 平滑第一原则、是否须同步改 AGENTS.md §3 与 scorer 注释）。

## 5. 不做事项

- 不改代码、不改门、不改 trim、不烧录、不跑板。
- 不跑带载测试、L4、final test；不拉 TF 全量（按 AGENTS.md §10
  须用户先开口，本任务不拉）。
- 不启动硬件时间戳 Phase 1（已批准立项、未实施的部分不属本次）。
- 不把评估结论写成验收通过：即使推荐门下某轮逐腿全过，
  整体验收仍以冻结 oracle 全部门为准。

## 6. 交付物

- 本 spec、`docs/superpowers/plans/2026-12-10-v-delay-gate-reevaluation-plan.md`
- 中文测量报告 `docs/superpowers/measurements/2026-12-10-v-delay-gate-reevaluation.md`
- 证据目录 `~/workspace/goals/elder-lifter-stm32-controller/hidden_files/v-delay-gate-reevaluation-2026-12-10/`
  （提取脚本、分析脚本、输出、分层 CSV）
- commit＋push（远端下载 diff 核对）、issue #4 留言。
