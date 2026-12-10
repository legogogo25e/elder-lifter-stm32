# 执行计划：测量路径（硬件时间戳 + 毛刺创新门）（2026-12-10）

- **Refs**：#4
- **Spec**：`docs/superpowers/specs/2026-12-10-measurement-path-spec.md`
- **状态**：plan 待用户拍板。只写文档，不改代码、不烧录、不跑实验；
  各阶段启动均须用户批准（阶段 0 离线重算不碰板子，仍须用户
  批准后执行；阶段 1 起涉及烧录与上板实验，必须逐阶段批准）。
- **负责人约定**：每阶段负责人写为 agent 角色（协调员／实施者／
  独立验收），不写人名；独立验收只测不改（AGENTS.md §4）。
- **证据口径**：relay-first（AGENTS.md §10）；relay capture 全查，
  TF 每轮 rotate 备份、不拉 TF（全量拉取前先问用户）。
  报告中文，含逐轮数据表、TF 段号／文件名／固件 SHA256，
  未解析项标抽查或未测（AGENTS.md §5）。

## 0. 总览与阶段门

| 阶段 | 内容 | 门（通过才进下一阶段） |
|---|---|---|
| 0 | 离线重算（不碰板子） | 产出重算报告；任一 kill 预判成立即停步汇报，不进阶段 1 |
| 1 | RED + 实施测量路径 | RED 先失败、实施后通过；冒烟通过 |
| 2 | 冒烟 + 小样本定向验证 | 无安全事件、字段齐全、误拒 ≤1% |
| 3 | AB/BA 判定实验 n=30/组 | 按预注册判据判 Pass / Inconclusive / Kill |
| 4 | （仅 Inconclusive 时）扩展至 n=60/组 | 再判 Pass / Kill，不再扩展 |
| 5 | 判定后汇报与决策 | 用户拍板下一步（控制改动／回滚／冻结门讨论），不自行进入 |

- 冻结 oracle §3 全程不动；V 平滑连贯第一位；任何阶段出现
  安全事件（超调／限位／STOP 后输出不消／段 >40 s／日志中断）
  立即 `stop:1` 并停步汇报。
- 带载、L4、final test 不在本计划内，须用户另行批准。

## 1. 输入与基线（各阶段共用）

- 输入文件：
  - 本 plan 的 spec（见上）。
  - 补偿复核报告 `docs/superpowers/measurements/2026-12-10-compensation-recheck.md`
    （commit `f6cf5b3`）；证据目录
    `~/workspace/goals/elder-lifter-stm32-controller/hidden_files/comp-recheck-2026-12-10/`。
  - L4 报告与捕获 `~/workspace/goals/elder-lifter-stm32-controller/hidden_files/l4-2026-12-09/`
    （TF 段 1679–1690，rotate 备份，未拉取）。
  - 起步延迟报告与捕获 `hidden_files/start-delay-2026-12-09/`；
    滑行报告与捕获 `hidden_files/stop-coast-2026-12-09/`。
  - Perplexity 线程 https://www.perplexity.ai/session/13f75dfd-6342-4d0f-984a-74fe01258380
    （2026-12-10，三轮，Pro+隐私+标准 Search+Sonnet 5.5，无配额横幅；
    第 2 轮纠正见 spec §1.3：230 ms SOC、×8、20%、(c)>(a)>(b)
    排序不可采信；713 vs 701 ms 单对比较无信息量）。
- 基线固件：正式 `20bcb4ac…`（A 组对照）与补偿 `07e70193…`
  （板上现态，实验前须在报告中注明板上固件与回滚目标；
  2026-12-10 复核末态板上为补偿固件，恢复并冒烟通过）。
- 基线数字（冻结门 NO-GO 现状）：V 启动延迟 350/393 ms vs ≤300 ms；
  spread 最佳实测 643 ms vs ≤500 ms；Chi50 上行补偿 713 vs 正式
  701 ms（n=1/轮，单对比较无信息量）；V 巡航约 830 counts/s
  （充电态），昨日约 760 counts/s。

## 2. 阶段 0：离线重算（不碰板子）

- **负责人**：协调员（离线分析 agent）。
- **输入**：§1 全部既有捕获与报告；不烧录、不上板、不拉 TF 全量
  （TF 段只用已 rotate 备份的段号记录，不新拉）。
- **输出**：`docs/superpowers/measurements/2026-12-10-measurement-path-offline-recalc.md`
  （commit + push，issue #4 留言），含逐项数据表与脚本
  （`tools/` 下新增重算脚本，命名英文，附用法）。
- **逐项任务与判据**：
  1. **逐轴 spread**：Chi50 上行 spread 分别排除 T 轴、排除 V 轴
     重算。输出三轴／排除 T／排除 V 三列 spread 表。
     目的：分离各轴对 spread 的贡献（第 1 轮 T 主导排序未经
     消融，不采信，此项补做分离）。
  2. **去毛刺 spread**：300-count 创新门（spec §4.2 初值）重算
     spread、CV、jerk、起步延迟。输出门前／门后对照表与
     检出数／误拒数。
     **Kill 预判**：去毛刺后 spread 变化 <30 ms → 创新门收益
     存疑，停步汇报，不进阶段 1。
  3. **lag-1 自相关**：逐轴到达时间误差、起步延迟的 lag-1
     自相关系数。输出系数值与 95% CI。目的：判断延迟是
     逐次随机（自相关≈0）还是漂移型（自相关显著>0， adaptive
     lead 才可能有效）。
  4. **与供电／运行顺序的相关性**：到达误差、起步延迟、V 巡航
     分别与 BMS 电压／SOC／充电电流、运行顺序号做相关
     （Pearson + Spearman，并列报告）。输出相关系数与 p 值。
     注意：230 ms SOC 数字已证伪，不引用；只报告本次重算
     的实测相关系数。
  5. **std/IQR/bootstrap CI**：主端点（Chi50 上行到达时间误差）
     不再只报 range，改报 std、IQR、bootstrap 95% CI
     （B≥2000）。输出 A 组（正式）基线 std/IQR/CI，作为
     阶段 3 样本量假设的复核（spec §5 假设 σ≈185 ms 由
     643 ms range/3.5 估算，若重算 σ 显著不同，须在报告中
     更新 n=30 的可检效应并请用户裁决是否改样本量）。
  6. **误差 vs tick 相位**：到达误差、起步延迟 vs tick_phase
     散点＋分箱均值。输出相关系数与分箱表。目的：验证
     采样同步方向（Perplexity 候选 (5)）是否值得排队。
- **回滚**：离线阶段无板上改动，无回滚；重算脚本与报告入仓即可。
- **门**：重算报告完成 + 任一 kill 预判未成立 → 请用户批准进阶段 1；
  kill 预判成立 → 停步汇报，等用户裁决（不自行进阶段 1）。

## 3. 阶段 1：RED + 实施测量路径

- **负责人**：实施者（改代码＋构建＋烧录）；独立验收不参与实施。
- **输入**：spec §4、阶段 0 重算报告（门限 300 counts 的检出率／
  误拒率实测值）、现行代码（实施前读 AGENTS.md §1 代码范围；
  若实现确需触及 `Actuator_Control.c/.h` 以外文件，须先经用户批准）。
- **输出**：
  - RED 脚本与结果（实施前须失败：无时间戳字段、无 spike_flag）。
  - 实施 commit（Refs #4，commit message 写清改动内容、依据与
    issue 引用；推送后下载远端内容 diff 核对，AGENTS.md §7）。
  - 固件 bin + SHA256 记录（构建产物不入库，SHA 记入报告）。
  - 实施报告 `docs/superpowers/measurements/2026-12-10-measurement-path-implementation.md`。
- **实施内容**（只做 spec §4）：
  1. 时间戳路径：`enc_raw_ts`（tick 序号 + 亚毫秒偏移，或单调
     硬件计时器，二选一，RED 报告中定口径并冻结）、`cmd_ts`/
     `cmd_tick`、`tick_idx`/`tick_phase`。
  2. 创新门：300-count 初值（阶段 0 实测值若建议调整，以重算
     报告值为准并在实施报告中注明理由）、`spike_flag` 保留原始值。
  3. 日志字段：spec §4.3 全表（`supply_v`/`supply_i`/`soc_pct`、
     `cruise_cps`、`start_delay_ms`、`t_boost_ts`、
     `firmware_sha`/`tf_segment`/`relay_capture`）。
  4. 控制决策仍只读现行 gated 值，不得因时间戳改变控制时序。
- **判据**：RED 实施后通过（字段齐全、门限行为正确、时间戳单调）；
  构建通过；烧录 stage=done；冒烟通过（见阶段 2）。
- **回滚**：任一判据不过 → 恢复正式固件 `20bcb4ac…`，烧录后
  冒烟通过并注明 SHA；实施 commit 保留记录，issue #4 注明回滚原因。

## 4. 阶段 2：冒烟 + 小样本定向验证

- **负责人**：实施者自测（只作冒烟，不作验收结论，AGENTS.md §2）。
- **输入**：阶段 1 固件、Chi50 与 panel 轨迹（坐标见 AGENTS.md
  §3／验收 TDD 计划）。
- **输出**：冒烟记录并入实施报告；字段齐全性检查表。
- **任务**：
  1. 烧录后冒烟：`seg:` 定向起步（V+/V-、H、T 各一），确认
     位置到位、输出归零、无 FAULT/WARN。
  2. Chi50 与 panel 各一轮 preliminary（relay 全查，TF rotate 备份）：
     确认 §4.3 字段逐行齐全、时间戳单调、spike_flag 行为与
     阶段 0 离线值一致。
  3. 误拒率初算：被判 spike 的有效样本占比，>1% 即停（kill 门预演）。
  4. 复核已知异常是否重现：烧录后首读全零瞬态、重启后首规划
     V 堵转瞬态、PLAN REFUSED（stale gated start），逐项记录
     重现／未重现。
- **判据**：无安全事件、字段齐全、误拒 ≤1%、冒烟通过 →
  请用户批准进阶段 3；任一不过 → 回滚（阶段 1 回滚路径），
  停步汇报。
- **回滚**：恢复正式固件 `20bcb4ac…`，冒烟通过并注明 SHA。

## 5. 阶段 3：AB/BA 判定实验（n=30/组）

- **负责人**：独立验收 agent（只测不改、不烧录、不 commit、
  不提代码修复建议，AGENTS.md §4）；实施者只负责烧录切换
  与冒烟，不参与判分。
- **输入**：阶段 2 通过的 B 组固件（测量路径版）与 A 组固件
  （正式 `20bcb4ac…`）；Chi50 轨迹（上行主端点）；
  独立参考：逻辑分析仪接驱动使能边沿 + 限位／标记边沿。
- **设计**（预注册，实验前冻结，不中途改口径）：
  - 30 对 AB/BA 随机配对，同 session、同场地、同充电状态
    （BMS 电压／SOC 每轮记录；若充电状态中途跳变，记录并
    在报告中分层报告，不事后剔除）。
  - 盲标：A/B 标签对判分者盲（烧录切换者与判分者分离；
    标签密钥封存在实验记录中，判分后再揭盲）。
  - 每轮日志字段按 spec §4.3 全量记录；每轮 relay 健康检查
    （session open、计数器全 0、零重启／panic／brownout、
    BM 缺口 ≤200 ms，任一异常该轮重跑并注明）。
  - 主端点：Chi50 上行到达时间误差 std；次要端点见 spec §5。
- **输出**：判定实验报告
  `docs/superpowers/measurements/2026-12-10-measurement-path-ab-test.md`
  （commit + push，issue #4 留言），含 60 轮逐轮数据表、
  主／次端点统计、揭盲记录、独立参考对照表。
- **判据**（spec §5 预注册）：
  - **Pass**：F-test p<0.05（单侧，α=0.05），std 降 ≥25%，
    且 IQR 不更差 → 汇报用户，讨论下一步（控制改动／冻结门）。
  - **Inconclusive**：std 降 10–25%，或不显著 → 进阶段 4
    （一次扩展至 n=60/组）。
  - **Kill**（任一成立即停）：std 降 <10%；误拒 >1% 有效样本；
    去毛刺重算 spread 变化 <30 ms；B 组出现超调／限位事件
    （安全停）。
  - 样本量口径：n=30/组假设 σ≈185 ms（643 ms range/3.5），
    可检约 37% std 下降（185→约 117 ms），power 0.8；
    25% 下降需约 76/组。若阶段 0 重算 σ 显著不同，以重算
    报告更新的可检效应为准并请用户裁决。
- **回滚**：实验结束（无论 Pass/Kill）恢复用户指定的板上固件
  （默认正式 `20bcb4ac…`，以用户拍板为准），烧录后冒烟通过
  并注明 SHA；实验固件 bin + SHA 保留记录。

## 6. 阶段 4：（仅 Inconclusive 时）扩展至 n=60/组

- **负责人**：独立验收 agent（同阶段 3）。
- **输入**：阶段 3 全部 60 轮数据与报告；同设计、同盲标、
  同判据再跑 30 对（累计 n=60/组）。
- **输出**：扩展报告（并入或续写阶段 3 报告，注明扩展轮次
  与累计 n；commit + push，issue #4 留言）。
- **判据**：Pass（std 降 ≥25% + F-test p<0.05 + IQR 不更差）
  或 Kill（std 降 <10%、或 B 差于 A、或误拒 >1%、或安全事件）。
  **只扩展一次**，不再扩展至 n=76 或更多；若用户想改样本量，
  须另行拍板并重写预注册。
- **回滚**：同阶段 3。

## 7. 阶段 5：判定后汇报与决策（不自行进入下一步）

- **负责人**：协调员汇总汇报。
- **输入**：阶段 3 或 4 的判定报告。
- **输出**：向用户汇报判定结果 + 下一步选项（不代拍板）：
  - Pass 时：讨论控制改动排队（SOC 前馈／自适应 lead／采样同步／
    DOB，按 Perplexity 第 2 轮短名单顺序），或冻结门讨论。
  - Kill 时：回滚正式固件，讨论是否放弃测量路径方向，
    或回到离线重算找新线索。
  - Inconclusive 扩展后仍不显著时：同 Kill 处理，不再加样本。
- **明确不做的事**：不自行启动控制改动、不自行跑 L4、
  不跑 final test、不做带载、不改冻结门。以上均须用户另行拍板。

## 8. 不可重试清单（Perplexity 第 3 轮 + 本计划共识）

以下内容**不作为证据重试**，再跑同样设计只会重复噪声：

- 713 vs 701 ms 的单对比较、panel vs 正式的单对比较
  （单对 range 统计，无信息量）。
- 静态起步／滑行表原样、T boost 原样（无 on/off 直方图，
  未证明有效也未证伪，不可当作已验证）。
- (c)>(a)>(b) 贡献排序（未经消融分离）。
- 任何基于 2000-count 位移／230 ms SOC、第 1 轮量化 ±250 ms、
  ×8、20% 的推算。
- v3 的 delay-plus-coast lead（V 不动）原样。

## 9. 风险与缓解

| 风险 | 缓解 |
|---|---|
| 时间戳口径实现触及控制时序 | 控制决策只读现行 gated 值；实施报告逐项核对时序未变 |
| 创新门误拒有效样本 | 误拒率每轮统计，>1% 即 kill；原始值保留可复算 |
| 充电状态中途跳变污染 AB 对照 | BMS 每轮记录，报告分层；跳变轮次注明不剔除 |
| 样本量不足（σ 假设偏差） | 阶段 0 重算 σ 后更新可检效应，请用户裁决 |
| TF 全量拉取 | 须先问用户（AGENTS.md §10）；本计划默认不拉 |
| 板上固件末态不清 | 每阶段收尾注明板上固件 SHA 与冒烟结果 |

## 10. 可追溯性

- Spec：`docs/superpowers/specs/2026-12-10-measurement-path-spec.md`。
- Perplexity 线程：https://www.perplexity.ai/session/13f75dfd-6342-4d0f-984a-74fe01258380
  （2026-12-10，三轮，Pro+隐私+标准 Search+Sonnet 5.5，无配额横幅）。
- 补偿复核报告：`docs/superpowers/measurements/2026-12-10-compensation-recheck.md`
  （commit `f6cf5b3`）。
- 补偿实施报告：`docs/superpowers/measurements/2026-12-09-start-stop-compensation.md`
  （commit `204e4c8`，固件 `07e70193…`）。
- L4／起步延迟／滑行报告见 spec §7。
- 本 plan 不改 AGENTS.md；阶段启动须用户逐阶段批准。
