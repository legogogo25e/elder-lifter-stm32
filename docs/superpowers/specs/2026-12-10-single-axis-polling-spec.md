# 单轴轮询定位垃圾源 spec（2026-12-10）

- **Refs**：#4
- **状态**：spec 待实施。基线 commit `8b146db`，板上 RX 成帧修复固件
  `ccf58784…d5b401`（98,080 B，`Debug/Elder_Lifter_STM32-rxframing-2026-12-10.bin`）；
  正式固件 `20bcb4ac` 未恢复。
- **范围**：只改 `Core/Src/Encoder.c`（单轴轮询模式＋`CheckPacket` 地址守卫）
  与 `Core/Src/Debug_Serial.c`（新增 `pollonly:` 命令）；主机分析器
  `tools/poll_analyze.py` 扩展单轴窗口统计。**不改**：控制逻辑
  （`Actuator_Control.c` 不动）、trim 值、T 读法（仍 1 寄存器）、轮询顺序默认
  正向（`pollrev:0`）、冻结 oracle、BM 格式、POLL／RXRAW 行格式。
- **授权**：2026-12-10 协调员任务明确授权（单轴轮询定位垃圾源）；
  AGENTS.md §1 视 Encoder 为约束、确需改动先经用户批准，本次改动即属该授权。
  改动以 `TEMP diag 2026-12-10` 标注，还原方式为 revert 本 commit 并重烧基线固件。
- **证据口径**：relay-first（AGENTS.md §10）；relay capture 全查，
  TF 每轮 rotate 备份、不拉 TF（全量拉取前先问用户）。

## 1. 背景与问题陈述

RX 成帧修复后重跑报告
（`docs/superpowers/measurements/2026-12-10-rx-framing-recheck.md`，
commit `8b146db`）裁决：垃圾帧是总线上真实存在的完整 9 字节帧
`[01 03 04 10 9A 10 36 53 0A]`，CRC16-Modbus `0x0A53` 真有效，
byte-count 门设计上即拦不住；1671 毛刺即此帧
（`(278532150−2479) mod 65536 = 1671`）；发射率强顺序依赖
（正向 ~7%／反向完成腿 ~20%／反向崩溃腿 56–60%）；发射源未识别。
另有一高频未识别 rej 前缀 `0101031061`（每腿 15–23 行），来源未定。

本次任务：逐个只轮询一个轴（另两轴静默／不发请求），用既有 RXRAW
通道捕获原始字节，定位垃圾发射是否跟某次轮询请求走、跟某轴／某设备走，
还是与轮询无关（总线共性／自发发射）。

## 2. 已确立的代码事实（定位设计的依据）

- 轮询链：`Encoder_GetValue`（`Encoder.c`）按 `encoder.Last_Addr` 循环
  1→2→3 发 8 字节 Modbus 读请求（V/H 读 2 寄存器、T 读 1 寄存器）；
  响应处理后立即链式下一请求；30 ms deadline 由 20 Hz 处理器兜底重试。
- RX 分发：USART2 上编码器与 BMS 共用同一 RX 缓冲（`User_Uart.c`：
  `User_UART_Rx_Handler` 先试 Encoder、再试 BMS，两者皆 0 则丢 1 字节重同步）。
  BMS 帧头 `DD 03 00 26`、45 字节，`BMS_CheckCRC` 为恒真 stub。
- BMS 轮询节律（`Lifter_Main.c`）：开机一次；电压为 0 时 1 Hz 补 poll；
  此后每 1 分钟一次、仅当 `ActuatorSystem_GetState()!=SYSTEM_MOVING` 时，
  每次先 `Encoder_Set_Pause(5)` 暂停编码器轮询再发 7 字节 BMS 请求
  `DD A5 03 00 FF FD 77`。BMS 约 1 次／分钟，解释不了 ~7% 的 V 垃圾率，
  只作为候选，不作定论。
- RXRAW 通道（既有，修复固件已带）：拒绝捕获 `RXRAW,rej,<期望轴>,<首字节轴>,
  <len>,<拒收计数>,<前 min(len,16) 字节 hex>,<限流丢弃计数>`（仅首字节 1..3 时
  打印）；可疑接受捕获 `RXRAW,accbad,<轴>,<raw>,<接受计数>,<整帧 hex>,<丢弃计数>`
  （接受帧 `raw > 65535` 时打印）。两类共用 100 ms 打印限流，计数器为累计值、
  按轴分别累计——跨窗口比较必须用计数器差值，不可用打印行数求和。
  垃圾帧在期望轴为 V 时被接受（accbad），在期望轴为 H/T 时地址不匹配被拒绝
  （rej，首字节轴=1）——这正是单轴定位的观测基础。
- POLL 行（既有）：每个被接受的响应打印一行
  `POLL,seq,ord,ax,req_us,resp_us,lat_us,age_us,raw,tick`，含 accbad 帧；
  `seq` 连续即无丢响应，`seq_missing` 作丢响应检查。
- 空闲安全性（已核代码）：`Actuator_Control_Handler` 每 100 ms 无条件调
  `ActuatorSystem_Update` → `gl_update`；但空闲时 `duty_prev==0`，恒定 raw
  不触发冻结拒收（reason 4 要求 `duty_prev!=0`），恒定 raw 本身被接受，
  `gl_age` 不增长。唯一空闲风险：V 单 poll 窗口内若出现 ≥1.5 s 连续 1671
  簇（15 tick 无有效样本）将锁存 `gl_gate_fault` → N_FAULT；既有观测的静止簇
  约 400 ms+，未达 1.5 s。缓解：捕获中监视 FAULT 行，出现即记入报告、
  以 `stop:1` 清除（无 plan 在跑，无续跑风险），窗口的 POLL／RXRAW 数据仍有效。
  H/T 单 poll 与静默窗口无此风险（V 垃圾帧不被接受为 V 值）。
- `encoder.Last_Addr` 仅在 `Encoder.c` 内读写（`Encoder_GetValue`、
  `Encoder_Serial_Handler`、`Encoder_Init`），无其他模块依赖。

## 3. 改动（Encoder.c＋Debug_Serial.c，TEMP 诊断）

### 3.1 单轴模式 `Encoder_Set_Poll_Only(uint8_t mode)`

新增静态变量 `Encoder_Poll_Only`，取值：

| mode | 含义 |
|---|---|
| 0 | 正常循环（默认；`pollrev` 生效） |
| 1／2／3 | 只轮询 V／H／T（`pollrev` 在此模式下忽略） |
| 9 | 静默：不发任何编码器请求（基线，测自发发射） |

- `Encoder_GetValue`：`mode==9` 时直接返回（不发请求、不置 `Pending`）；
  `mode` 为 1..3 时 `encoder.Last_Addr = mode`（固定，不递增／递减）；
  `mode==0` 时沿用现有正向／反向循环逻辑，一字不动。
- `Encoder_Set_Poll_Only`：只接受 0／1／2／3／9，其余值打印忽略、不改状态；
  切入 9 时置 `encoder.Last_Addr = 0` 且 `Encoder_Poll_Pending = 0`
  （使任何编码器地址帧都无法被接受为响应，全部落入 rej 观测）；
  切入 1..3 时置 `encoder.Last_Addr = mode` 且 `Encoder_Poll_Pending = 0`
  （丢弃旧轴在途请求，其迟到响应按地址不匹配 rej，不影响新轴）；
  切回 0 时置 `Encoder_Poll_Pending = 0`，循环自当前 `Last_Addr` 恢复
  （静默后 `Last_Addr==0`，`++Last_Addr` 得 1，确定性回到 V）。
- 每次切换打印一行边界快照（含 RXRAW 累计计数器，主机据此算窗口差值，
  不依赖打印行数）：
  `POLLONLY mode=%d rej1=%lu rej2=%lu rej3=%lu bad1=%lu bad2=%lu bad3=%lu dropped=%lu`
  其中 rejN／badN 即 `Encoder_RxRaw_Rej[N-1]`／`Encoder_RxRaw_Bad[N-1]`，
  dropped 即 `Encoder_RxRaw_Dropped`。
- `Encoder.h` 声明 `void Encoder_Set_Poll_Only(uint8_t mode);`
  （TEMP diag 2026-12-10 标注）。

### 3.2 `CheckPacket` 地址守卫（本次改动必需，非顺手优化）

静默模式使 `Last_Addr==0` 长期存在：`CheckPacket(rx_data, len, 0)` 要求
`rx_data[0]==0`，若某 IDLE 快照恰以 `[00 03 04 …]` 开头且 CRC 通过，
将被接受，而后 `Encoder_RxRaw_Bad[Last_Addr-1]` 与
`encoder.Raw_Value[Last_Addr-1]` 会以索引 -1 越界读写。
现行代码因 `Last_Addr` 只在启动瞬间为 0 而未暴露此路径。
修复：在 `Encoder_Serial_CheckPacket` 入口加
`if (addr < 1 || addr > MAX_ENCODER) return 0;`
（`addr==0` 永不是合法期望地址）。其余校验（长度、按轴 byte-count、CRC）
一字不动。

### 3.3 `pollonly:` 命令（Debug_Serial.c）

在 `Debug_Enable` 分支内、`pollrev:` 旁加：

```c
if(Extract_Keyword("pollonly:",&temp_float, rx_data)) /* TEMP diag 2026-12-10 */
{
    Encoder_Set_Poll_Only((uint8_t)temp_float);
    return len;
}
```

`pollonly:0` 经 `Extract_Keyword` 的 `'0'` 检查可正常解析。
命令只在 `debug:1` 后生效，与 `pollrev:` 一致。

### 3.4 不改项

- `Actuator_Control.c`、trim、T 读法（仍 1 寄存器）、冻结 oracle、BM 格式、
  POLL／RXRAW 行格式、`Encoder_GetValue_CMD`、`pollrev` 默认值（0，正向）。
- POLL 行在单轴模式下仍逐响应打印：单轴链速受 printf 阻塞（~5 ms／行，
  UART1 115200）限制在约 150–200 行／s，90 s 窗口约 1.3 万行，relay＋TF
  负载在既有量级内；以 `seq_missing` 核对丢响应。

## 4. 主机分析器扩展（tools/poll_analyze.py）

- `parse_pollonly(text)`：解析 `POLLONLY mode=… rej1=… rej2=… rej3=…
  bad1=… bad2=… bad3=… dropped=…` 边界快照行，返回记录
  （含 mode 与 7 个累计计数器）。
- `window_garbage_stats(poll_recs, rxraw_recs, start_snap, end_snap)`：
  对一个窗口返回：
  - `polls_by_ax`／`garb_by_ax`／`garb_rate_by_ax`：POLL 行按轴计数，
    垃圾定义为 `raw ∈ {0x109A1036, 0xF000121B}` 或 `raw > 65535`
    （与 RX 成帧测试同一口径）；
  - `rej_delta_by_first_ax`／`bad_delta_by_ax`：起止快照计数器差值
    （rej 按首字节轴、bad 按期望轴）；
  - `rej1_rate_per_s`：`rej_delta[1] / 窗口秒数`；
  - `patterns`：窗口内 RXRAW 打印行的去重 hex 模式分组计数
    （打印行受 100 ms 限流，只作模式证据，不作数量证据）；
  - `seq_missing`（`poll_stats` 已有）与 `dropped_delta`。
- 计数器差值优先于打印行数；打印行只用于帧字节模式（是否含 `010304109A1036`、
  是否含 `0101031061`、其他异常帧）。

## 5. 实验设计（静止 home，不发任何运动命令）

机器全程静止 home 位（不发 `run:`／`seg:`／`up:`／`down:`），只切换轮询模式。
每窗口先 `debug:1`＋`actuator_debug:1`（每次重连后重发，两条独立
`serial.write`），发 `pollrev:0` 确保正向基线，再发 `pollonly:<mode>`，
以 `POLLONLY` 行＋随后 POLL 行的 `ax` 字段全量核对模式生效
（静默窗口核对 5 s 内无 POLL 行）。

| 窗口 | mode | 时长 | 目的 |
|---|---|---|---|
| BASE0 | 0（正常循环） | 60 s | 正向空闲基线（与运动腿 ~7% 对照） |
| V | 1 | 90 s | 只 poll V 时垃圾率 |
| H | 2 | 90 s | 只 poll H 时垃圾是否出现（rej 形态） |
| T | 3 | 90 s | 只 poll T 时垃圾是否出现（rej 形态） |
| SILENT | 9 | 90 s | 无任何编码器请求时垃圾是否自发出现 |
| BASE1 | 0（正常循环） | 60 s | 重复基线，控制漂移 |

- 样本量：单轴窗口按 ~150 polls／s 计约 1.3 万 polls／轴；正常循环窗口
  每轴 ≥900 polls；均远超“每轴 ≥200 polls 或 ≥60 s 连续捕获，取多者”。
  静默窗口无 POLL，以 90 s 内 rej 事件数计。
- 窗口间隔 5 s  settling；每窗口独立 relay 捕获文件（`captures/<窗口>.log`，
  含 host 单调时间戳前缀）；窗口结束发下一个 `pollonly:` 即得本窗口的
  结束快照；BASE1 结束后补发 `pollonly:0`（无实际切换）取最终快照后恢复
  正常循环。
- 每窗口记录 BMS 行（`BMS get value` 与 `BMS Data`，host 时间戳对齐，
  每窗口预期 1–2 次 BMS poll）与电压；检查垃圾簇是否对齐 BMS poll（±2 s）。
- 中继健康（AGENTS.md §10，每窗口前后）：`serial.stats`（rx_paths 含
  relay_tcp、relay session 正常）、`relay.diag`（无重启／panic／brownout）、
  `log.status`（TF logger 运行中）；捕获内 BM 缺口 ≤200 ms（空闲 BM 10 Hz，
  缺口以 BM tick 单调差计）；任一异常停步汇报，不自行处理。
- TF：每窗口前 `log.rotate` 开新段（备份，不拉取）；全量拉取前先问用户。
- 安全护栏（任一成立即停步汇报）：FAULT 行出现（记入报告、`stop:1` 清除
  后继续下一窗口）、机器离位（BM 位置离开 home 容差）、捕获中断、
  BM 缺口 >200 ms 或缺 BM >1% 即重跑该窗口。

## 6. 预注册判定标准（实验前冻结，见 plan §5）

记：`gV`＝V 窗口 accbad 接受垃圾率（POLL ax=1 垃圾占比）；
`rH`、`rT`、`rS`＝H／T／静默窗口的 rej1 事件率（次／s，计数器差值／窗口秒数）；
`rV`＝V 窗口的 rej1 事件率（期望≈0，因垃圾帧在 V 窗口被接受而非拒绝）；
`g0`、`g1`＝BASE0／BASE1 的 V 垃圾率（POLL ax=1 垃圾占比）。

- **D1（V 请求触发）**：`gV ≥ 5%` 且 `rH < 0.1/s`、`rT < 0.1/s`、`rS < 0.1/s`
  （且三者均 < V 窗口垃圾事件率／s 的 1%）→ 垃圾发射由 V 轮询请求触发
  （或由 V 编码器本体发出）。
- **D2（H 或 T 请求触发）**：对称——某轴单 poll 窗口的接受垃圾率 ≥5%，
  且其余窗口（含 V 窗口的 rej1 率）均 < 0.1/s → 由该轴请求触发。
  （注：H／T 窗口的接受垃圾须以该轴 accbad 计；地址为 01 的垃圾帧在 H／T
  窗口只会以 rej 形态出现，不计入接受率。）
- **D3（自发／总线共性）**：`rS` 与 V 窗口垃圾事件率／s 在 3 倍以内
  （`rS ≥ (gV×V polls/s)/3`），且 `rH`、`rT` 同量级 → 发射与轮询请求无关，
  为自发发射或总线共性问题；再分两支：
  - D3a（BMS 相关）：垃圾簇与 `BMS get value` 行在 ±2 s 内对齐的占比 ≥50%
    → BMS 嫌疑最大；
  - D3b（非 BMS 自发）：对齐占比 <50% → 自发源未识别（不猜测设备）。
- **D4（混合／无法单一定位）**：以上皆不满足 → 按窗口逐项报告数字，
  不强行归因，判 INCONCLUSIVE（定位未完成），并列下一步区分实验。
- **漂移控制**：若 `g1/g0` 或 `g0/g1` > 2（基线漂移超 2 倍），跨窗口比较
  失效，归因判 INCONCLUSIVE，只报告窗口内证据。
- **0101031061 前缀**：按窗口统计其 rej 模式数；若其出现模式与
  `010304109A1036` 一致（同窗口出现／消失），记为同一源的旁证；
  若在静默窗口出现而垃圾帧不出现（或反之），分别报告，不合并结论。

## 7. 验收判据（本任务的完成标准）

- 六个窗口全部完成有效捕获（模式核对通过、样本量达标、中继健康通过、
  BM 缺口 ≤200 ms），任一窗口无效即重跑该窗口（不重跑全部）。
- 报告给出逐窗口数字表与 §6 判定之一（D1／D2／D3a／D3b／D4），
  含垃圾帧字节证据（hex 模式分组）与 BMS 对齐分析。
- 板末态：新固件（单轴模式＋地址守卫）在板，`pollonly:0` 正常循环，
  静止 home；是否回退正式固件 `20bcb4ac` 由用户裁决，默认不动。
  报告须写明板上固件 SHA256、大小与回退建议。

## 8. 输出

- 中文报告 `docs/superpowers/measurements/2026-12-10-single-axis-polling.md`：
  逐窗口数字表、垃圾帧证据、结论（D1／D2／D3a／D3b／D4）、下一步修复建议、
  未确立项；每次运行附 TF 段号／文件名／固件 SHA-256。
- commit＋push（Refs #4），推送后下载远端内容 diff 核对，issue #4 留言。
- 带载／L4／final test 不跑；不改 trim、不改 T 2 寄存器、不改 SI 换算。
