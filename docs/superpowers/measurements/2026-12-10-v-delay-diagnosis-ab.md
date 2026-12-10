# V 启动延迟诊断与正式固件 A/B 对照报告（2026-12-10）

> 仓库 `~/workspace/elder-lifter-stm32/github-repo`，issue #4。spec／plan：
> `docs/superpowers/specs/2026-12-10-v-delay-diagnosis-spec.md`、
> `docs/superpowers/plans/2026-12-10-v-delay-diagnosis-plan.md`
>（commit `01768ef`）。本报告为实施者自测＋诊断，非独立验收，
> 不宣称通过。无代码改动、无 trim 改动、无改门、无硬件改动、
> 未跑带载／L4／final test；TF 只 rotate 备份，未拉全量。

## 结论（先说）

1. **诊断结论：a4 助推被 withholding 的假说证伪。** 13 个段首取证
   （上一轮 panel-new／Chi50 r1／r2＋本轮 panel r1–r3）中，10 段
   首个 BM tick 即见 V OUT 精确钳在 a4 floor（上行 22.0／下行
   −34.0，连续 3 tick），2 段 duty 高于 floor，1 段次 tick 入
   floor；没有任何一段在段首出现 duty 低于 floor 的形态。
   段首也没有 V 专属垃圾风暴（±600 ms 窗口 RXRAW 仅 1–3 行／段，
   V POLL 段首后 ~70 ms 恢复 ~73 ms 稳态）。
2. **超标的真实形态（两臂共有）：duty 已给足、编码器 raw 原地
   冻结。** 段首起 V duty ≥ floor，但 V 编码器 raw 在连续 2–4 个
   已接受样本（~200–340 ms）内数值完全不变，然后一次跳变
   19–185 counts；首动落在第 3 还是第 4 个 BM tick，决定过门
   还是超标。静摩擦 vs 编码器平台在 BM＋POLL 数据下不可区分，
   须独立真值（电流／视频／边沿时间戳）。
3. **A/B 对照结论：超标不是 M1+M3 固件效应，也不是单次会话
   效应。** 正式固件臂 6 腿中 4 腿超标（378／292／379／292／
   377／391，中位 377.5 ms），M1+M3 臂 6 腿中 3 腿超标（272／285／
   372／285／372／389，中位 328.5 ms）；超标占比 4/6 vs 3/6，
   Fisher 精确检验 p=1.0，无统计显著差异。两臂在不同中继会话
   （epoch 309 vs 311）、相隔约 2.5 小时跑出同一分布，单次
   会话偶发的解释亦排除。
4. **300 ms 门维持，不放宽。** 两臂各 3 轮均不通过（V 延迟＋
   spread 绝对门皆不过，见 §6）；本次数据不支持放宽。
5. **板上末态：M1+M3 固件已烧回并读回核对。** 不建议回退正式
   固件（正式臂毛刺复现：主机去毛刺 31／53／29 行，见 §4）。

## 1. 对照设计与两臂定义

| 项目 | A 臂：M1+M3 | B 臂：正式固件 |
|---|---|---|
| 固件 SHA256 | `78f2db52…fc41`（98,904 B，commit `079a0a4`） | `20bcb4ac…d7d14`（96,360 B，commit `402833f` 重建，SHA 与记录值逐字一致） |
| 控制代码差异 | 含 M1 值域门＋M3 斜率门＋POLL／RXRAW 打印＋pollonly | 无 M1/M3 门控与上述诊断打印 |
| 共有 | a4 起步助推（22／34 floor）——**两臂都有**，A/B 只隔离 M1+M3 门控，不隔离 a4 |
| 跑法 | panel 航点，速度 50/50，`panel_score.py` 主机复核为准，板端 SCORE 交叉核对 | 同左 |
| 中继会话 | epoch 309（2026-12-10 上午 3 次重复，报告 `2026-12-10-panel-repeat-3x.md`） | epoch 311（本任务，TF 段 1874／1875／1876） |
| 轮数 | 3 轮（6 已评分腿） | 3 轮（6 已评分腿） |

正式固件重建：worktree `/tmp/formal-fw` 从 commit `402833f`，
Arm GNU 13.3.1（`~/workspace/toolchains/arm-gnu-13.3/bin`），
`Debug/` 下 `make all`＋手动 objcopy，SHA256
`20bcb4ac521a0bef0e3b8cd51ef666fc098029243e9f22be110c35cdae4d7d14`
与 commit message 记录值逐字一致；bin 留存于证据目录
（构建产物不入库）。

## 2. 跑前核对与烧录过程

- **烧录前板上确认**：SWD 读回 5 个区段（0x0000／0x8000／
  0x10000／0x14000／0x18000，各 600 B）头尾与本地 M1+M3 bin
  完全一致，确认板上确为 M1+M3。
- **烧录故障与处理（已解决，过程记录）**：`stm32.flash_file`
  首三次均报 `failed to allocate the staging buffer`（会话开着
  两次、关着一次）；`stm32.flash_status` 显示残留 staging
  镜像（98,904 B，state working，系上一次烧录遗留）。Geek
  重启后 staging 清零（staged=0，idle），烧录成功，板端自校验
  通过（console：`programmed 96360 bytes, verified 1`；
  stage=done，48180/48180）。
- **读回核对注意事项（两次复现）**：`flash_file` 后第一次
  `stm32.read_flash` 返回零值前缀（SP  intact、向量表为零），
  立即重读即正确；正式固件与烧回 M1+M3 时各出现一次。
  `flash_file` 自带全像校验（stage=done）为准据；抽查读回
  遇零前缀时必须重读，不可直接判烧录失败。建议补入
  AGENTS.md §8（本次未改 AGENTS.md）。
- **烧后读回核对（正式固件）**：16 B／64 B 重读与本地 bin
  一致（0x0000 头 `00 50 00 20 a9 d7 00 08…`、0x0040、
  0x17800 区段均一致）。
- **烧回 M1+M3**：同一流程，stage=done，98,904 B，console
  `programmed 98904 bytes, verified 1`；读回重读确认
  （0x0000 头 `00 50 00 20 5d e0 00 08…`、0x18000 区段一致）。
- **中继会话**：epoch 310（烧录前开、为烧录关闭）、epoch 311
  （正式 3 轮）、epoch 312（恢复验证轮）。桥
  `geek-relay-bridge` PID 2608 全程运行，无重启。每次驱动
  启动前确认 `relay.diag` session=open，启动后 30 秒内确认
  BM 流入（吸取 3 次重复报告 §1.1 教训）。

## 3. 正式固件臂逐轮结果（B 臂）

跑法与 3 次重复报告完全一致；home 段只列数据不计分；
每轮板端 SCORE 与主机复核 0 mismatch。

### 3.1 第 1 轮（12:23:17–12:24:24 HKT，TF 段 1874）

attempts 2（首轮 repeat 遇 PLAN REFUSED，驱动按既有逻辑自动
重试一次后成功）、home／stand／finish 均为 true，faults []，
warns []。主机复核：valid=true，713 BM 行（驱动 live 计 693，
见 §5.4），BM 缺口 >200 ms 0 个，tick 单调，SCORE 行 2 条，
mismatch 0。

| 段 | 目标（有效） | v_delay | spread（首次／末次） | 落点误差 V/H/T | V 段 CV | V 段 jerk | 停顿 |
|---|---|---|---|---|---|---|---|
| seg0 home（不计分） | 1878/6023/154 | —（退化段） | — | 15/-11/2 | — | — | 0 |
| seg1 上行 | 13958/5403/261 | **378 ✗** | 1502 / 1502 | -8/3/3 ✓ | 0.034 | 226 | 0 |
| seg2 下行 | 1878/6023/154 | **292 ✓** | 1201 / 1202 | 10/-1/4 ✓ | 0.058 | 286 | 0 |

整轨 V：CV 0.048 ✓、jerk 258.2 ✓、停顿 0 ✓（panel_score
口径；整轮 analyze_bm pause_count 0）。主机去毛刺 31 行；
板端 SCORE glitch 0／0（口径差异见 §5.2）。停后非零输出 0 行；
上行段 post_fin_reverse_axes V=1，系 FinishMotion 后两行
V=1671 毛刺所致（见 §5.1），真实位置恒定 13950、OUT 全 0，
非真实反向。
注：主机 seg1 被标 `home: true`，系首轮 PLAN REFUSED 后重试
产生两个 `repeat run start` 事件、scorer 把重试后的首个
set-target 也标为 home 段所致；该腿仍正常计分与比对
（mismatch 0），只影响 `last_settle.py` 的跳过逻辑（已手工
补算末次 spread，见下）。

### 3.2 第 2 轮（12:25:44–12:26:41 HKT，TF 段 1875）

attempts 1，home／stand／finish 均为 true，faults []，warns []。
主机复核：valid=true，627 BM 行（驱动 live 计 607），BM 缺口
>200 ms 0 个，tick 单调，SCORE 行 2 条，mismatch 0。

| 段 | 目标（有效） | v_delay | spread（首次／末次） | 落点误差 V/H/T | V 段 CV | V 段 jerk | 停顿 |
|---|---|---|---|---|---|---|---|
| seg0 home（不计分） | 1878/6023/154 | —（退化段） | — | 10/0/4 | — | — | 0 |
| seg1 上行 | 13958/5403/261 | **379 ✗** | 1402 / 1402 | -12/14/7 ✓ | 0.032 | 196 | 0 |
| seg2 下行 | 1878/6023/154 | **292 ✓** | 1201 / 1202 | 16/-1/-4 ✓ | 0.057 | 177 | 0 |

整轨 V：CV 0.047 ✓、jerk 186.4 ✓、停顿 0 ✓（panel_score
口径；整轮 analyze_bm pause_count 1 为 1671 假象，见 §5.1）。
主机去毛刺 53 行；板端 SCORE glitch 4／0（口径差异见 §5.2）。
停后非零输出 0 行；上行段 post_fin_reverse_axes V=1，同为
1671 假象。

### 3.3 第 3 轮（12:28:22–12:29:22 HKT，TF 段 1876）

attempts 1，home／stand／finish 均为 true，faults []，warns []。
主机复核：valid=true，652 BM 行（驱动 live 计 632），BM 缺口
>200 ms 0 个，tick 单调，SCORE 行 2 条，mismatch 0。

| 段 | 目标（有效） | v_delay | spread（首次／末次） | 落点误差 V/H/T | V 段 CV | V 段 jerk | 停顿 |
|---|---|---|---|---|---|---|---|
| seg0 home（不计分） | 1878/6023/154 | 300（仅参考） | — | 16/0/-4 | — | — | 0 |
| seg1 上行 | 13958/5403/261 | **377 ✗** | 1302 / 1302 | 42/20/4 ✓ | 0.031 | 118 | 0 |
| seg2 下行 | 1878/6023/154 | **391 ✗** | 1105 / 1105 | 28/-7/0 ✓ | 0.054 | 185 | 0 |

整轨 V：CV 0.032 ✓、jerk 115.0 ✓、停顿 0 ✓（panel_score
口径；整轮 analyze_bm pause_count 2 为 1671 假象，见 §5.1）。
主机去毛刺 29 行；板端 SCORE glitch 4／0。停后非零输出 0 行；
上行段 post_fin_reverse_axes V=1，同为 1671 假象。
注：下行段首 V0=14000（上行落点 +42 所致），首动仍按去毛刺
后 ≥3 counts 计为 391 ms。

### 3.4 正式臂段首 duty 形态（与 M1+M3 臂同形）

对正式臂 6 腿跑段首诊断（`formal-segstart_diag_out.txt`）：
上行段首 V OUT 均为 22.0×3 tick 后升至 ~33–34，下行均为
−34.0×3 tick——与 M1+M3 臂完全同形（两臂都有 a4，与 §1
的源码核对一致）。正式臂亦有段首 V=1671 行（如 r1 上行
+78 ms、r2 上行 +79 ms、r3 上行 +182 ms），panel_score
去毛刺后首动时刻不受其影响。正式固件不打印 POLL／RXRAW
行（该诊断打印系 12-10 单轴轮询工作后加入，晚于
402833f），故正式臂无段首 POLL 新鲜度数据；另见 §5.3。

## 4. A/B 对照表

### 4.1 v_delay（已评分腿，ms）

| 腿 | M1+M3 臂（epoch 309） | 正式臂（epoch 311） |
|---|---|---|
| R1 上行 | 272 ✓ | 378 ✗ |
| R1 下行 | 285 ✓ | 292 ✓ |
| R2 上行 | 372 ✗ | 379 ✗ |
| R2 下行 | 285 ✓ | 292 ✓ |
| R3 上行 | 372 ✗ | 377 ✗ |
| R3 下行 | 389 ✗ | 391 ✗ |
| **超标腿数** | **3/6** | **4/6** |
| 中位／均值／范围 | 328.5／329.2／272–389 | 377.5／351.5／292–391 |

分方向：上行——正式 377／378／379（3/3 超标，均值 378.0），
M1+M3 272／372／372（2/3 超标，均值 338.7）；下行——正式
292／292／391（1/3 超标，均值 325.0），M1+M3 285／285／389
（1/3 超标，均值 319.7）。下行两臂几乎同一分布；上行两臂
的唯一分离是 M1+M3 R1 的一个 272 ms 值，其余 5 个上行值
全部落在 372–379 ms（±1 BM tick 内）。n=3＋3 时上行差异
未达统计显著（Mann-Whitney 最小双侧 p=0.10），不作固件
效应结论；正式臂上行 377–379 的 tight cluster 只记为
待观察现象，不作结论。

### 4.2 其余门（6 腿合计）

| 门 | M1+M3 臂 | 正式臂 |
|---|---|---|
| 整轨 CV ≤0.15 | 0.066／0.047／0.056，3/3 ✓ | 0.048／0.047／0.032，3/3 ✓ |
| 整轨 jerk ≤950 | 591.7／215.5／394.9，3/3 ✓ | 258.2／186.4／115.0，3/3 ✓ |
| 平滑停顿 0（panel_score 口径） | 0／0／0 | 0／0／0 |
| 落点 V±100／H±30／T±20 | 6/6 腿全入 | 6/6 腿全入 |
| 停后无反向／无非零输出（真实） | ✓ | ✓（V=1 标志均为 1671 假象，见 §5.1） |
| spread ≤500 ms（绝对门） | 1502／1206、1402／1405、1306／901，0/6 ✗ | 1501／1201、1402／1201、1302／1105，0/6 ✗ |
| 主机去毛刺（1671 行） | 0／0／0 | 31／53／29 |
| 板端 SCORE glitch | 0 | 0／4／4（口径差异见 §5.2） |
| N_FAULT／WARN | 0／0 | 0／0 |
| 板端 SCORE 与主机 mismatch | 0（三轮） | 0（三轮） |

首次 spread 与末次 spread 在正式臂 6 腿全部一致（无上一轮
T 中途停顿类记分假象）；spread 两臂同一水平，未改善、亦无
断崖式退化。

## 5. 口径、假象与局限（逐条交代）

### 5.1 整轮 pause_count 与 post_fin_reverse 的 1671 假象

- 正式 r2 整轮 analyze_bm pause_count=1（300 ms）、r3 为 2
  （803 ms，总最长 503 ms）：已定位，**不是段中停顿**。
  analyze_bm 的段窗口延伸过 FinishMotion 直到下一 set-target，
  覆盖段间 stand 期；stand 期出现 V=1671 行时，原始 err
  巨大（如 r2 tick 285668 行：V=1671、err=12287、OUT=0），
  而去毛刺后速度 ~0，遂被计为 low 段。r2 的 low 段
  （285668–285868 等）与 r3 的 stale signature
  （jump=12329，起于 settle tick 444971／446073）均为同一
  形态。panel_score 分段口径（SetTarget 窗口、去毛刺后）
  6 腿停顿全部为 0；冻结 oracle 读数以此为准。
- post_fin_reverse_axes V=1（三轮上行段）：同一原因——
  FinishMotion 后的 V=1671 行使未去毛刺的位置检查触发；
  r1 已逐行核对（FinishMotion 后 150295／150395 两行
  V=1671，其余行恒定 13950、OUT 全 0）。非真实反向。
- 段间 stand 期 V=1671 行在正式臂高频出现（整轮去毛刺
  31／53／29 行），M1+M3 臂为 0——这正是 M1 门的收益，
  与上一轮报告一致。

### 5.2 板端 SCORE glitch 与主机去毛刺数口径不同

板端 `sc_glitch`（`Actuator_Control.c:1369`）计的是段窗口内
相邻样本 ≥600 counts 的跳变次数；主机 `glitches_removed`
计的是整轮去毛刺的 1671 值样本行数。V≈1893 附近时 1671
只差 222 counts，低于板端 600 门槛，故两数不可直接比较；
r1 板端 0 vs 主机 31、r2 板端 4 vs 主机 53、r3 板端 4 vs
主机 29，均按各自口径如实记录。

### 5.3 正式臂缺失的数据

- **POLLONLY 快照**：三轮 `snap_start`／`snap_end` 均为 null——
  正式固件不输出 POLLONLY 行（pollonly 模式系 12-10 单轴轮询
  工作后加入，晚于 402833f）。rej／bad／dropped 增量在正式
  臂无数据；中继健康改以 `relay.diag` 计数器（全程
  ser_dropped=0、tap_timeout_dropped=0、panic valid=false）
  ＋BM 缺口 0 判定，三轮均通过。
- **段首 POLL 新鲜度**：正式固件不打印 POLL／RXRAW 行，
  正式臂无此数据；段首 duty 形态仍可由 BM OUT 直接读取
  （§3.4）。
- **BMS 电压**：全 corpus 仅 4 个样本（M1+M3 臂 53.37 V／97%、
  正式臂 53.04 V／95%，均为 0.00 A 充电浮压），电压协变量
  无法检验；两臂电压水平相近，未见系统差异。
- **snoop_dropped 计数器**：日内由 0 增至 648,791（含会话
  关闭期间也在增长），应为无消费者的 snoop tap 计数，非
  中继捕获健康指标——三轮 BM 捕获完整（缺口 0），未见
  其影响；记为待观察项，不作门判定。

### 5.4 驱动 live 计 BM 行数与重建 BM 行数差 20 行

四轮（正式 r1–r3＋恢复轮）驱动 live 计 BM 行数比重建
recon 行数恒少 20 行（693/713、607/627、632/652、
587/607）。系统性、两臂一致；计分以 recon 为准，四轮
valid 均为 true、缺口均为 0，不影响结论。原因未查（疑为
驱动启动泵送期的计数边界），记为待查小项。

### 5.5 诊断局限（沿用 spec §3）

BM 100 ms tick 量化使首动时刻 ±1 tick；静摩擦 vs 编码器
平台未区分（须独立真值）；上行 duty 协变量每档 n=2，仅
提示。

## 6. 冻结 oracle 逐门汇总（正式臂 3 轮，6 已评分腿）

| 门 | R1 | R2 | R3 | 合计 |
|---|---|---|---|---|
| V 启动延迟 ≤300 ms | 1/2 | 1/2 | 0/2 | 2/6 通过 |
| 整轨 CV ≤0.15 | 0.048 ✓ | 0.047 ✓ | 0.032 ✓ | 3/3 |
| 整轨 jerk ≤950 | 258.2 ✓ | 186.4 ✓ | 115.0 ✓ | 3/3 |
| 平滑停顿 0 | 0 ✓ | 0 ✓ | 0 ✓ | 3/3 |
| 落点 V±100／H±30／T±20 | 全入 ✓ | 全入 ✓ | 全入 ✓ | 6/6 腿 |
| 停后无反向／无非零输出（真实） | ✓ | ✓ | ✓ | 3/3 |
| spread ≤500 ms（绝对门） | 1501／1201 ✗ | 1402／1201 ✗ | 1302／1105 ✗ | 0/6 |
| 主机去毛刺（1671） | 31 | 53 | 29 | 113 |
| N_FAULT／WARN | 0／0 | 0／0 | 0／0 | 0 |

按冻结 oracle 字面，正式臂 3 轮均不通过（V 延迟 4/6 腿
超标＋spread 6/6 腿超标）；M1+M3 臂同样 3 轮不通过。
**本次不宣称验收通过。**

## 7. 恢复验证轮（M1+M3，烧回后）

TF 段 1877，12:31:30–12:32:27 HKT，中继会话 epoch 312，
attempts 1，home／stand／finish 均为 true，faults []，
warns []。主机复核：valid=true，607 BM 行（驱动 live 计
587），BM 缺口 >200 ms 0 个，tick 单调，mismatch 0。
POLLONLY 快照恢复（正式臂缺失的功能回来，佐证烧回成功）：
delta rej [71,2,61]、bad [23,0,0]、dropped +71。

| 段 | 目标（有效） | v_delay | spread（首次／末次） | 落点误差 V/H/T | V 段 CV | V 段 jerk | 停顿 |
|---|---|---|---|---|---|---|---|
| seg0 home（不计分） | 1878/6023/154 | —（退化段） | — | 28/-7/0 | — | — | 0 |
| seg1 上行 | 13958/5403/261 | **372 ✗**（主机 373） | 1501 / 1501 | 29/18/1 ✓ | 0.032 | 117 | 0 |
| seg2 下行 | 1878/6023/154 | **286 ✓** | 695 / 696 | -20/-14/0 ✓ | 0.057 | 235 | 0 |

整轨 V：CV 0.048 ✓、jerk 185.6 ✓、停顿 0 ✓、主机去毛刺 0、
板端 SCORE glitch 0／0。**恢复轮只验证烧回后机器正常，
不计入 A/B 两臂。** 下行 spread 695／696 ms 为当日最佳，
单轮 n=1，不作结论。

## 8. 板上末态与未做事项

- 板上固件：M1+M3（commit `079a0a4`），SHA256
  `78f2db528cf5d30aafd89459ebb3d2f3285039f503fc3254343cdd57d557fc41`，
  98,904 B，已读回核对。机器停在 panel 终点附近
  (1857, 6010, 154)，目标 (1878, 6023, 154)，`pollonly:0`
  正常循环；中继会话 epoch 312 仍开（末态 diag：
  session=open、panic valid=false、ser_dropped=0、
  tap_timeout_dropped=0）；TF 当前段 1877；Geek 固件
  `1.0.3-beta.cd6d33a`。
- **建议不回退正式固件 `20bcb4ac`。** 正式臂 V 延迟未见
  改善（4/6 腿超标 vs M1+M3 臂 3/6），且毛刺复现
  （主机去毛刺 31／53／29 行，M1+M3 臂为 0）。
- 未做：带载测试、L4、final test、任何代码／trim／门改动、
  TF 全量拉取（按 §10 须用户先开口）、AGENTS.md 更新
  （§2 末两条建议待用户／parent 裁决是否写入）。

## 9. 证据目录

`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/v-delay-diagnosis-ab-2026-12-10/`
（诊断脚本与输出：`segstart_diag.py`、`segstart_poll.py`、
`segstart_pollseq.py`、`segstart_chi50.py` 及其 `*_out.txt`；
正式固件 bin `Elder_Lifter_STM32-formal-2026-12-10.bin`
SHA256 `20bcb4ac…d7d14`；`formal-segstart_diag_out.txt`；
`formal/`：`captures/formal-r{1,2,3}.log`、
`formal-r{1,2,3}-recon.jsonl`、`formal-r{1,2,3}-score.json`、
`formal-r{1,2,3}-driver.json`、`formal-r{1,2,3}-lastsettle.json`、
`run_panel_repeat.py`；`restore/`：同结构恢复轮文件）。
