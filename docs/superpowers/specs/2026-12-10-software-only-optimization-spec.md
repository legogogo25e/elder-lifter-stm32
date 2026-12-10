# 纯软件优化路线 spec（2026-12-10）

- **Refs**：#4
- **状态**：spec 待实施。基线 commit `098ea25`，板上单轴固件
  `a5984e065d0861dd785ea5f506d8a2754b08c6db8036c7b068dcb495cb8306ee`
  （98,512 B，`Debug/Elder_Lifter_STM32-singleaxis-2026-12-10.bin`）；
  正式固件 `20bcb4ac` 未恢复。
- **范围**：只改 `Core/Src/Encoder.c`（值域门、斜率门、拒收即进下一轴）
  与 `Core/Inc/Encoder.h`（如需新增声明则无——本次改动全部为
  `Encoder.c` 内部静态逻辑，不新增对外接口）；
  `tools/poll_analyze.py` 扩展 `RXRAW,slew` 解析；
  `tools/test_software_only_optimization_policy.py` 新增 TDD 测试。
  **不改**：控制逻辑（`Actuator_Control.c` 不动，gl 门与 N_FAULT 1.5 s
  锁存不动）、接线、硬件、传感器、trim、T 读法（仍 1 寄存器）、
  轮询顺序默认正向、冻结 oracle、BM 格式、POLL／RXRAW 行格式、
  `Encoder_GetValue_CMD`、`pollrev`／`pollonly` 诊断命令。
  M4（N_FAULT 宽限）为第二阶段，不在本 spec 的实施范围内，只预注册
  准入条件（见 §6）。
- **授权**：2026-12-10 协调员任务明确授权（纯软件优化路线，硬件不得改动）；
  AGENTS.md §1 视 Encoder 为约束、确需改动先经用户批准，本次改动即属该授权。
  V/H 接线对调、示波器抓波形等硬件方案全部取消，不做。
- **证据口径**：relay-first（AGENTS.md §10）；relay capture 全查，
  TF 每轮 rotate 备份、不拉 TF（全量拉取前先问用户）。

## 1. 背景与问题陈述

单轴定位报告（`docs/superpowers/measurements/2026-12-10-single-axis-polling.md`，
commit `098ea25`）裁决 D1：垃圾发射由 V 轮询请求触发。
垃圾帧为总线上真实存在的完整 9 字节帧
`[01 03 04 10 9A 10 36 53 0A]`，CRC16-Modbus `0x0A53` 真有效，
byte-count 门设计上即拦不住；1671 毛刺即此帧
（raw `0x109A1036`=278532150，截断为 uint16 `4150`，减零偏 `2479` 得 `1671`）。

现行固件对此帧的行为（已核代码，`Encoder.c`）：

- `CheckPacket` 通过（地址 01／功能 03／byte-count 4／CRC 有效），
  帧被接受，`Raw_Value[V]=4150`、`Value[V]=1671` 写入控制路径；
- gl 门（`Actuator_Control.c`，`GL_N_FAULT=15` tick＝1.5 s 无有效样本即锁存）
  连续拒收 1671，`gl_age` 增长，风暴持续超 1.5 s 即锁存 N_FAULT、
  整机 FAULT（V-only 窗口开局 3.4 s 即锁存一次；反向 B 块 5 腿全出 N_FAULT）；
- 拒收／截断响应走 30 ms deadline 等待＋1 字节重同步，链速塌陷：
  V-only 链速仅 5.57 polls/s（H/T-only 约 20/s），seq_missing 69%
  （H/T-only 为 0）；正常循环 V 垃圾率 11.7%／15.3%，V-only 37.9%。

## 2. 离线证据（本次任务新算，全部基于已有捕获数据）

证据目录：
`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/software-only-optimization-2026-12-10/`
（`analyze_garbage.py`、`analyze_garbage2.py`、`analyze_garbage3.py`、
`eval_slew_gate.py`）。
数据源：单轴六窗口捕获（`single-axis-polling-2026-12-10/captures/`：
`V.log`、`BASE0.log`、`BASE1.log`、`H.log`、`T.log`）＋RX 成帧 15 条运动腿
（`rx-framing-2026-12-10/captures/`：`A1/A2/B-leg1..5.log`）。
合并口径：POLL 行 18 文件；V genuine n=4932、V garbage n=1387（合并）。

### 2.1 垃圾帧只有一种形态（M1 的依据）

- `RXRAW,accbad` 去重后**只有 1 种** hex 模式：
  `010304109A1036530A`（1348 行打印，全部相同）。
- 18 文件内**零**已接受行 raw≤65535 且相对上一 genuine 跳变 >500 counts
  （第二类垃圾扫描，见 `analyze_garbage3.py`）：即除 `0x109A1036`／
  `0xF000121B` 类外，无任何在值域内但跳变异常的已接受样本。
- Genuine raw 范围：V 2222..6559（运动腿）、H 23..4642、T 1471..1716，
  全部 < 20000。V/H 读 2 寄存器＝32 位值， genuine 高字恒为 0
  （BRT38 量程 500 mm、0.0244 mm/count，满量程约 20000 counts）；
  T 读 1 寄存器，raw 恒 ≤65535。

### 2.2 延迟门不可用（M5 否决的依据）

- Genuine V lat_us 双峰：约 25 ms（3150 行）与约 70–75 ms（1611 行），
  间隔 50 ms＝20 Hz 处理器周期，主循环调度相位主导 lat_us，不是总线时序。
- Garbage V lat_us：50–110 ms 弥散，众数约 100 ms（549 行）与 70 ms（408 行），
  与 genuine 第二峰重叠。
- 门扫掠（合并数据，reject lat > thr）：
  thr=60 ms 时召回 99.13% 但 genuine 误拒 35.42%；
  thr=80 ms 时误拒 1.28% 但召回仅 65.70%；
  thr=100 ms 时误拒 0.83%、召回 41.23%。
  **结论：延迟门不能作为主判据，否决。**

### 2.3 斜率门可作纵深（M3 的依据）

- Genuine 逐样本 |Δ| 最大值：V 249、H 323、T 21 counts（运动腿）；
  genuine 最大速度：V 1611、H 1122、T 165 counts/s。
- Garbage 相对上一 genuine 的截断跳变最小值：1683 counts（V）。
- 候选规则 `|raw16-last_accepted| > 400 + 2500·age_s`（age<2 s 才启用，
  否则无条件重采）：单独使用时召回 74.77%（1037/1387）、
  genuine 误拒 **0**（0/18144）。见 `eval_slew_gate.py`。

### 2.4 链速塌陷与风暴结构（M2 的依据）

- V-only 5.57 polls/s、seq_missing 69%；H/T-only 约 20 polls/s、seq_missing 0。
- 垃圾连续行程：764 个行程，p50=1、p95=5，最大 113 行（V-only 风暴）。
- 正向运动腿 genuine-V 最大间隔 1.13 s（A1-leg2）／1.28 s（A2-leg1），
  距 1.5 s N_FAULT 线余量薄；反向 B-leg4 有 39 个 >1.5 s 间隔、
  最长 3.20 s（反向本就不是生产方向，但说明风暴可越线）。
- V 垃圾率随“距上一 V 响应时间”分层（正向 A1 腿）：
  <150 ms 时 0.1%、150–250 ms 时 43.1%、250–400 ms 时 3.2%；
  静态 BASE0/BASE1：150–250 ms 时 45.8%，其余分层 0%。
  该分层与风暴聚簇混杂（风暴内链速慢、间隔长），离线不能定因果，
  只作为 M2 上板 A/B 的观测指标，不作为 M2 的立论依据。

### 2.5 `0101031061` 前缀

- rej 打印第二高频模式（393 行），只在 V 轮询窗口出现，与垃圾帧同一出现模式，
  完整帧结构仍未确立；现行 func≠03 已拒收，只造成重同步 churn，不污染控制值。
  本次不做针对处理，只保留计数观测。

## 3. 方案（按实施顺序）

### M1 值域门（核心，Stage 1 必做）

- 位置：`Encoder_Serial_Handler`，`CheckPacket` 通过、算出 `raw_value` 之后、
  写 `Raw_Value`／`Value` 之前。
- 规则：`raw_value > 65535` 即拒收（V/H 高字非零；T 不可能触发）。
  拒收动作：`Encoder_RxRaw_Bad[ax]++`＋既有 `RXRAW,accbad` 限流打印
  （行格式不动）→ `Encoder_Poll_Pending=0` → `Encoder_GetValue()` 链下一请求
  → 返回 `pkt_len`（整帧消费，不再逐字节重同步）。
  不写 `Raw_Value`／`Value`，不更新 per-axis 上次接受记录（M3 用），不打印 POLL 行。
- 预期收益：1671 永不进入控制路径与 BM 位置行；gl 门不再为垃圾帧消耗
  `gl_age`；离线召回 100%（1387/1387）、误拒 0。
- 风险：低。 genuine 高字恒 0 是编码器量程决定的结构性事实，
  不是统计拟合；即使未来出现新型垃圾帧，M1 只是不拦截它（漏过），
  不会误杀 genuine。

### M2 拒收即进下一轴（核心，Stage 1 必做，带回退分支）

- 位置：`Encoder_Serial_Handler` 的 `CheckPacket==0` 且首字节为 1..3 的
  rej 分支（既有 RXRAW 打印处）。
- 规则：计数＋打印后，`Encoder_Poll_Pending=0`，调 `Encoder_GetValue()`
  立即发下一轴请求，不再等 30 ms deadline。`GetValue` 内既有守卫
  （Pending 且 deadline 未到即返回）保证同一快照内多次 rej 不重复发请求。
- 预期收益：每次拒收省至多 30 ms 等待，链速与 H/T 新鲜度恢复；
  V 请求永不连续重发（总走整轮循环），不加剧 V-only 观测到的连续 V 劣化。
- 风险：中——离线无法反事实模拟，存在两种对冲可能：
  （a）快照内尚有旧请求在途响应时提前换轴，该响应将地址失配被拒，
  损失一个样本（与现行 deadline 到期行为相同，有界、下一轮恢复）；
  （b）风暴中扫速加快可能抬高单位 V 请求垃圾概率（V-only 38% vs 循环 12%
  的观测提示连续 V 更差，但 M2 不发连续 V，只缩短整轮周期）。
  回退分支（预注册，见 §5）：若上板 A/B 显示 M2 恶化任一主指标，
  只保留 M1+M3，M2 用 revert 撤掉，不争辩。

### M3 斜率门（纵深，Stage 1 必做）

- 位置：与 M1 同处，M1 通过后、写值之前。
- 状态：每轴静态 `Encoder_Sample_LastRaw[3]`（uint16 截断值）、
  `Encoder_Sample_LastUs[3]`、`Encoder_Sample_HasLast[3]`。
- 规则：有上次接受记录且 `0 < age_us < 2,000,000`（age＝resp_us－last_us，
  uint32 减法，CYCCNT 约 59.6 s 回绕内安全）时，
  `|raw16 - last_raw| > 400 + age_us/400`（即 400＋2500 counts/s·age_s，
  整数运算）即拒收；拒收动作同 M1，另计 `Encoder_RxRaw_Slew[3]`、
  限流打印 `RXRAW,slew,<ax>,<raw>,<count>,<hex>,<dropped>`（与 accbad 同格式）。
  age≥2 s 时无条件接受（重采）；接受时更新上次记录。
  `pollonly` 切换与 `Encoder_Init` 不重置记录（raw 是零偏前值，与模式无关）。
- 预期收益：对值域内新型垃圾帧的纵深拦截；离线单独召回 74.77%、误拒 0。
- 风险：低——阈值相对实测 genuine 最大速度（1611 counts/s）留约 1.55 倍余量
  加 400 counts 基座；但 genuine 高速段样本有限（本数据最高 100% 档未必覆盖
  全速＋长间隔组合），上板后以 panel/Chi50 的误拒计数（slew 计数器增量）
  为准，若误拒 >0 即评估放宽或撤掉（见 §5）。

### M4 N_FAULT 宽限（第二阶段，本次不实施）

- 想法：gl 门 1.5 s 无有效样本即锁存 N_FAULT；垃圾风暴期间总线其实活着
  （垃圾帧持续到达即存活证明），可把“持续收到垃圾帧”与“编码器无声”
  区分开，前者宽限至 3 s、后者维持 1.5 s。
- 不实施的理由：改 `Actuator_Control.c` 的安全锁存行为，风险高于收益；
  正向运动腿 genuine-V 最大间隔 1.28 s 尚未越线（§2.4），Stage 1 实施后
  间隔有望进一步缩短，M4 未必需要。
- 准入条件（预注册，任一成立才启动 M4 的 spec）：Stage 1 上板后，
  正向 panel/Chi50 中 genuine-V 间隔 >1.2 s，或出现 N_FAULT，
  或反向以外方向出现 >1.5 s 间隔。否则 M4 永久不做。

### M5 延迟门（已评估，否决）

- 见 §2.2：误拒与召回无法同时达标，不实施。POLL 行 lat_us 继续只作观测。

### M6 门控插值（已评估，暂缓）

- 想法：拒收样本时向控制喂短时外推值，代替 hold-last，延缓 gl_age。
- 暂缓理由：AGENTS.md §8 已载明年龄外推双计曾致提前数百 counts 断电；
  外推值进入控制输入会改变断电／停稳判定，且无离线证据表明它优于
  hold-last＋M1/M2 的组合。M4 之前不考虑 M6。

## 4. 不变量与护栏

- POLL 行只在接受时打印：M1/M3 拒收后 POLL 行消失，`seq_missing`
  口径变为“请求无 POLL 行＝被拒／超时／丢失”，分析时按此口径。
- RXRAW 行格式不动（`rej`／`accbad` 原样），新增 `slew` 一种，
  `poll_analyze.py` 的 `parse_rxraw` 扩展解析。
- `pollonly:`／`pollrev:`／POLLONLY 快照行不动；`POLLONLY` 计数器行
  不新增字段（slew 计数器只在 `RXRAW,slew` 行内累计可见）。
- 控制逻辑、trim、T 读法、冻结 oracle、BM 格式全部不动。
- 安全护栏（任一成立即停步汇报）：运动中 FAULT 行出现（记入报告、
  `stop:1` 清除后评估是否继续）、机器离位（BM 位置离开 home／轨迹容差）、
  捕获中断、BM 缺口 >200 ms 或缺 BM >1% 即重跑该轮。

## 5. 验收判据（预注册，上板前冻结）

### 5.1 离线门（已通过，见 §2）

- M1：合并数据召回 100%、误拒 0。✓（1387/1387；genuine raw 全 <20000）
- M3：合并数据误拒 0；单独召回 74.77%。✓（0/18144）
- M5：否决（§2.2 数字）。✓ 已记录

### 5.2 上板 A/B 门（panel＋Chi50 各 1 轮，与 §6 对照基线比）

记新固件为 NEW；对照基线：panel 取三轴对齐报告
（`2026-12-10-axis-offset-alignment.md`：panel CV 0.024、spread 100/490 ms）
与正式固件 panel 历史；Chi50 取同报告（Chi50 上行 615/710/706 ms，
均值 677 ms）。另以单轴静态窗口为链速基线（V-only 5.57/s、循环 V 垃圾 12–15%）。

主指标（任一不过即判 Stage 1 未达标，按 §5.3 分支处理）：

| 指标 | 门 | 依据 |
|---|---|---|
| BM 位置行出现 V=1671 | 0 次 | M1 生效的直接证据 |
| POLL 行出现 garbage raw（>65535） | 0 行 | M1 生效的直接证据 |
| slew 误拒计数增量（RXRAW,slew 行） | 0 | M3 无误杀 |
| N_FAULT 次数（panel＋Chi50 全程） | 0 | 风暴不再锁存 |
| genuine-V 间隔最大值 | <1.5 s，且 p95 <0.8 s | 距锁存线留余量 |
| V polls/s（panel 运动段） | ≥ 基线（正式固件同段） | M2 未劣化链速 |
| V 垃圾事件率（bad1＋rej1 计数器差值／s） | ≤ 基线（同段正式固件） | M2 未抬高垃圾率 |
| panel CV／spread、Chi50 spread | 不劣于对照基线（CV≤0.15 门内、spread 方向不恶化超 100 ms） | 无回归 |

### 5.3 M2 回退分支（预注册）

若 V 垃圾事件率或 genuine-V 间隔 p95／最大值劣于基线，或 panel/Chi50
任一主指标因 M2 恶化：revert M2（保留 M1+M3），重烧、重跑 panel＋Chi50，
报告中明写 M2 回退及数字。M1/M3 各自的回退亦独立：M1 若出现 BM 1671
（即 M1 失效）或 M3 若 slew 误拒 >0，分别评估撤掉该门，不连坐。

## 6. 输出

- 中文报告 `docs/superpowers/measurements/2026-12-10-software-only-optimization.md`：
  逐项数字（离线门、上板 A/B 对照表、计数器差值）、结论与下一步建议、
  板末态与回退建议；每次运行附 TF 段号／文件名／固件 SHA-256。
- commit＋push（Refs #4），推送后下载远端内容 diff 核对，issue #4 留言。
- 带载／L4／final test 不跑；不改 trim、不改 T 2 寄存器、不改 SI 换算。
