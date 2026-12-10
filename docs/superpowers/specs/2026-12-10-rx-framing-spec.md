# RX 成帧修复 spec：按轴校验 byte-count＋原始 RX 字节捕获（2026-12-10）

- **Refs**：#4
- **状态**：spec 待实施。基线 commit `0fa6b28`，板上 TEMP diag 固件
  `ff9e4ede…3645`（97,600 B）；正式固件 `20bcb4ac`；新固件（trim）`c65b1046`。
- **范围**：只改 `Core/Src/Encoder.c` 的 `Encoder_Serial_CheckPacket` 与
  TEMP 诊断打印（RXRAW 捕获）；主机分析器 `tools/poll_analyze.py` 扩展
  RXRAW 解析。**不改**：控制逻辑（`Actuator_Control.c` 不动）、trim
  值、T 读法（仍 1 寄存器）、轮询顺序默认正向、冻结 oracle、BM 格式、
  POLL 行格式。
- **授权**：AGENTS.md §1 视 Encoder 为约束、确需改动先经用户批准；
  本次改动由 2026-12-10 协调员任务明确授权（RX 成帧修复＋反转实验重跑），
  另 SI spec §0.3 已授权 Encoder.c 的 TEMP 诊断改动。改动以
  `TEMP diag 2026-12-10` 标注，还原方式为 revert 本 commit 并重烧基线固件。
- **证据口径**：relay-first（AGENTS.md §10）；relay capture 全查，
  TF 每轮 rotate 备份、不拉 TF（全量拉取前先问用户）。

## 1. 背景与问题陈述

2026-12-10 Step 2 轮询顺序反转 A/B/A 实验（报告
`docs/superpowers/measurements/2026-12-10-poll-order-reversal.md`，
commit `0fa6b28`）结论：偏移不是轮询假象（Δ=+79.1 ms，判据 FAIL）；
但反向 B 块中 V 轴垃圾响应率从约 6% 飙至 **47.2%**，5 腿全部出现
N_FAULT。垃圾原始值恒为 `0x109A1036`（B-leg3 共 387 次重复同一值），
偶见 `0xF000121B`（其低 16 位 `0x121B` 恰为 H 轴静止原始值，提示帧边界
错位而非随机噪声）。H、T 轴 15 腿全部 0%。

垃圾值被门控拒绝 → V 样本龄 `gl_age` 增长 → `gl_age>2` 时 plan 起点被拒
（`PLAN REFUSED: stale gated start`）→ `gl_age≥15`（`GL_N_FAULT`）时
整机 N_FAULT（`Actuator_Control.c:2096`）。重跑反转实验前须先修 RX 成帧，
否则重跑只会复现同一失效。

## 2. 已确立的校验偏弱点（代码事实）

`Encoder_Serial_CheckPacket`（`Core/Src/Encoder.c:187`，现行）：

```c
if((rx_data[0]==addr) && (rx_data[1]==0x03))	//match address and read command
{
	packet_len=(rx_data[2]+3);
	if(Modbus_CheckCRC(rx_data,packet_len))
		return packet_len+2;
}
return 0;
```

只核对地址、功能码 `0x03` 与 CRC，**三处偏弱**：

1. **不核长度**：`rx_data[2]` 在 `len<3` 时读的是快照残留字节；
   `packet_len+2` 可能超过 `len`，此时 `Modbus_CheckCRC` 读
   `rx_data[packet_len]`、`rx_data[packet_len+1]`（`Modbus.c`）已越出
   本次 IDLE 快照，读到的是 `RX_Data` 上一包的残留字节——截断帧可能
   凭残留字节通过 CRC。
2. **不核 byte-count**：V/H 读 2 寄存器、应为 4 字节，T 读 1 寄存器、
   应为 2 字节（`Encoder_GetValue_CMD`：V/H 数量 `0x0002`，T 数量
   `0x0001`）。错位切片只要 byte-count 字节恰为 4（V）就进入解析。
3. **解析循环无界**：`Encoder_Serial_Handler` 内
   `for(i=0;i<rx_data[2];i++) value=(value<<8)|rx_data[i+3]`，
   byte-count 大（如 `0x26`=38，恰为 BMS 帧数据长度）时越过帧边界读
   38 字节，`value` 只剩低 32 位——打印出的 `0x109A1036` 可能是这种
   长窗口的低 32 位，而非 4 字节数据的原值。**字节级机制未确立**，
   候选有三（§4），须以原始 RX 字节捕获裁决，不得先定论。

另：UART2 上编码器与 BMS 共用同一 RX 缓冲
（`User_Uart.c`：`User_UART_Rx_Handler` 先试 Encoder、再试 BMS；
BMS 帧头 `DD 03 00 26`，45 字节，`BMS_CheckCRC` 为恒真 stub）。
BMS 帧字节进入编码器解析路径是已知的交叉污染面，但 BMS 约 60 s
轮询一次，解释不了 47% 的 V 垃圾率；只作为候选，不作定论。

## 3. 修复（CheckPacket）

```c
uint8_t Encoder_Serial_CheckPacket(uint8_t *rx_data, uint8_t len, uint8_t addr)
{
	uint8_t packet_len = 0;
	uint8_t expect_bc;
	if (len < 3)
		return 0;                       /* 连 byte-count 都没有：不读 */
	if ((rx_data[0] == addr) && (rx_data[1] == 0x03))
	{
		expect_bc = (addr == 3) ? 2 : 4; /* T 读 1 寄存器，V/H 读 2 个 */
		if (rx_data[2] != expect_bc)
			return 0;                   /* byte-count 与本轴期望不符 */
		packet_len = rx_data[2] + 3;    /* 7（T）或 9（V/H） */
		if (len < packet_len + 2)
			return 0;                   /* 截断帧：不等残留字节做 CRC */
		if (Modbus_CheckCRC(rx_data, packet_len))
			return packet_len + 2;
	}
	return 0;
}
```

- 修复后解析循环的 `rx_data[2]` 恒为 4（V/H）或 2（T），读数不出帧；
  `value` 恒为 32 位（V/H）或 16 位（T）真值。
- 截断帧返回 0、由 1 字节重同步丢弃（现行行为不变，见 §5）；
  30 ms deadline 与 20 Hz 回退重发补回该次采样（现行机制）。
- **不加原始值范围门**：`0x109A1036` 这类超范围值仍由下游门控
  （`GLITCH_VALUE`／跳变门，`Actuator_Control.c:454–552`）拒绝；
  值域门是另一层防御，不在本修复内，避免一次改两处归因不清。
  若重跑后 byte-count=4 的垃圾仍通过 CRC，RXRAW 捕获（§4）将给出
  帧字节，届时另议事务匹配（请求／响应序号绑定）。

## 4. 垃圾值字节级机制定位（RXRAW 捕获，TEMP 诊断）

在 `Encoder_Serial_Handler` 内加两类 `RXRAW` 行（UART1，与 POLL 同录，
relay＋TF 同录；POLL 行格式不动）：

- **拒绝捕获**：`CheckPacket` 返回 0 且 `rx_data[0] ∈ {1,2,3}`
  （像帧开头、但 CRC／长度／byte-count 不过）时打印
  `RXRAW,rej,<期望轴 Last_Addr>,<首字节轴 rx_data[0]>,<len>,<拒收计数>,<前 min(len,16) 字节 hex>,<限流丢弃计数>`。
- **可疑接受捕获**：接受的帧原始值超合理范围（任一轴 `raw > 65535`；
  合法原始值 V/H < ~20000、T < 4096）时打印
  `RXRAW,accbad,<轴>,<raw>,<接受计数>,<整帧 hex>,<限流丢弃计数>`。
- **限流**：两类共用 100 ms 最小打印间隔（`HAL_GetTick`），超限的打印
  计入 `rxraw_dropped` 计数并随下一条 RXRAW 行带出；
  计数器按轴分别累计（拒收／可疑接受各 3 轴）。
  打印负载上限约 10 行／s × ~70 字符 ≈ 700 B/s，占 UART1 约 6%，
  与 POLL 行同量级；反向 B 块是唯一可能打满限流的场景。
- **判别表**（重跑后按捕获裁决，三选一）：
  | 捕获形态 | 机制结论 |
  |---|---|
  | `rej` 行以 byte-count≠4/2 的切片为主，可疑接受消失 | 错位切片被 byte-count 门挡掉；机制为帧边界错位＋弱校验 |
  | `rej` 行为截断帧（len < packet_len+2） | IDLE 快照切分／迟到响应重叠；须另议快照保留 |
  | `accbad` 行仍出现且 byte-count=4、CRC 真通过 | 切片本身就是合法 Modbus 帧（源头在总线对端，如 BMS／回显）；须查源头设备，不再是校验问题 |

## 5. 1 字节重同步路径复核（`User_Uart.c`，只复核、不改）

- `User_UART_Rx_Handler`（UART2 分支）：Encoder 试解析 → BMS 试解析 →
  两者皆 0 则 `Shift_Buffer(...,1)` 丢 1 字节、循环重试。路径本身正确：
  错位帧逐字节滑过直至真帧头；真帧消费后剩余字节继续由同一循环处理。
- 已确认的边界行为（不改，写入报告作已知项）：
  - 截断真帧返回 0 后会被逐字节丢弃（本次 IDLE 快照内无「等下一包」
    语义；`RX_Data` 是快照，下一次 IDLE 会覆盖）。代价是一次采样丢失，
    由 30 ms deadline／20 Hz 回退补发；不改快照语义，避免扩大范围。
  - 迟到响应（`Last_Addr` 已前进）地址不匹配，同样逐字节丢弃；
    这是既有「迟到响应丢弃」路径，与 27% 请求无可用响应的 Step 1
    观测一致。
  - `CheckPacket` 修复后不再读快照外字节，`Shift_Buffer` 的
    `len > tail` 钳制不再是唯一防线。

## 6. 主机分析器扩展（`tools/poll_analyze.py`）

- `parse_rxraw(text)`：解析 `RXRAW,rej,...`／`RXRAW,accbad,...` 行，
  返回记录（含轴、长度、计数、hex 字节）。
- `rxraw_stats(records)`：每轴拒收数、可疑接受数、去重后的不同帧字节
  模式（hex 前 16 字节分组计数）、限流丢弃总数。
- `analyze_leg.py`／`summarize.py`：每腿输出 RXRAW 统计，与 V 垃圾率
  并列；`accbad` 帧的 hex 模式写入测量报告附录，作机制裁决证据。

## 7. 验收判据（重跑 A/B/A 前冻结）

矩阵与 Step 2 相同：Chi50 上行，A1 正向 5 腿 → B 反向 5 腿 → A2
正向 5 腿；relay 全查，TF 每轮 rotate 备份、不拉 TF；每腿记 BMS 电压，
目标窗 51.6–52.5 V（出范围不重跑、只标注；上次全程 54.0–54.2 V 充电态）。

- **RX 成帧修好（主判据）**：B 块 V 垃圾率（POLL 原始值 ∈
  `{0x109A1036, 0xF000121B}` 或 `raw > 65535` 的占比）回落至正向基线
  水平（< 10%，基线 A1 5.7%／A2 6.8%），且 B 块 N_FAULT 腿 0/5。
  满足即判「RX 成帧修好」。
- **机制定位（副判据）**：若 B 块垃圾仍 > 10%，须以 RXRAW 捕获的帧字节
  按 §4 判别表定出三类机制之一；定不出则判 INCONCLUSIVE，不猜测。
- **偏移复核（沿用 Step 2 判据）**：Δ = mean(T−V)_B − mean(T−V)_A pooled；
  |Δ| ≥ 700 ms 且 |A1−A2| ≤ 100 ms 为 pass（轮询假象）；|Δ| < 100 ms
  为 fail（偏移与顺序无关）；其余区间按 Step 2 partial 口径。
  预期仍为 fail（Step 2 已判 FAIL，Δ=+79.1 ms）；本次重跑的首要问题
  是 RX 成帧，偏移复核为次要确认。
- **通用护栏**（任一成立即停步汇报，不继续下一块）：安全事件（超调／
  限位／STOP 后输出不消／段 >40 s／日志中断／过冲 >300 counts）；
  任一腿落点出容差；V 平滑门恶化（新固件出现基线同场没有的停顿，
  或整轨 CV／jerk 超门）；捕获内 BM 缺口 >200 ms 或缺 BM 超 1% 或
  缺 SCORE 行即重跑该腿（AGENTS.md §10）。
- **板末态**：重跑后板上留修复后固件（TEMP diag＋RX 成帧修复），
  静止 home；是否回退正式固件 `20bcb4ac` 由用户裁决，默认不动。
  报告须写明板上固件 SHA256、大小与回退建议。

## 8. 输出

- 中文报告 `docs/superpowers/measurements/2026-12-10-rx-framing-recheck.md`：
  逐腿数字、V 垃圾率、N_FAULT 数、V–T 偏移差 Δ 是否复现、RXRAW 捕获的
  帧字节模式与机制裁决；结论：偏移是否轮询假象、RX 成帧是否修好；
  板上固件末态与回退建议。
- commit＋push（Refs #4），推送后下载远端内容 diff 核对，issue #4 留言。
- 带载／L4／final test 不跑。
