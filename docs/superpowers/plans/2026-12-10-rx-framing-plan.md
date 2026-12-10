# RX 成帧修复＋反转实验重跑 plan（2026-12-10）

- **Refs**：#4
- **Spec**：`docs/superpowers/specs/2026-12-10-rx-framing-spec.md`
- **基线**：HEAD `0fa6b28`；板上 TEMP diag 固件 `ff9e4ede…3645`
  （97,600 B）；正式固件 `20bcb4ac`；trim 固件 `c65b1046`。
- **工作目录**：`~/workspace/elder-lifter-stm32/github-repo`
  （构建在 `Debug/` 下显式 `make all`；裸 `make` 是 clean）。
- **实验证据目录**：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/rx-framing-2026-12-10/`
  （沿用 poll-order-2026-12-10 的 driver／analyzer 脚本，复制后改路径）。

## 步骤

### Step 0. Spec/plan 落盘＋commit（不改代码）

1. 写 spec（§见上）与本 plan，commit＋push（Refs #4），远端下载 diff 核对，
   issue #4 留言。

### Step 1. TDD RED：新测试先败

1. 新建 `tools/test_rx_framing_policy.py`：
   - (a) 源码断言：`CheckPacket` 含按轴 byte-count 期望（T=2、V/H=4）、
     `len < packet_len + 2` 截断拒绝、RXRAW 两类打印与计数器、
     `Actuator_Control.c` 不含 POLL/RXRAW/DWT（控制未动）、T 命令字节仍
     `{0x03,0x03,0x00,0x00,0x00,0x01,0x85,0xE8}`。
   - (b) Python 参考模型 `check_packet_fixed(frame, len, addr)`（含 Modbus
     CRC16 实现）：valid V/H（bc=4）／T（bc=2）帧通过；V 帧 bc=2、T 帧
     bc=4 拒绝；截断帧（len < packet_len+2）拒绝；len<3 拒绝；
     旧逻辑对照：同一错 bc 帧在旧模型下通过（证明测试能抓住旧缺陷）。
   - (c) `poll_analyze.parse_rxraw`／`rxraw_stats` fixture 测试：
     rej／accbad 行解析、按轴计数、hex 模式分组。
2. 运行：须失败（新断言在现行源码上不存在；参考模型对照须显示旧逻辑
   通过错 bc 帧）。记录失败输出。

### Step 2. GREEN：修 Encoder.c＋分析器

1. `Core/Src/Encoder.c`（只动 `Encoder_Serial_CheckPacket` 与
   `Encoder_Serial_Handler` 的 TEMP 诊断段）：
   - CheckPacket：按 spec §3 实现（len<3 拒、按轴 bc、截断拒、CRC 不变）。
   - Handler：CheckPacket 返回 0 且 `rx_data[0] ∈ {1,2,3}` 时记 rej 计数
     并（100 ms 限流内）打 `RXRAW,rej,...` 行；接受帧 `raw > 65535` 时
     记 accbad 计数并（限流内）打 `RXRAW,accbad,...` 行；两类共用限流
     与 `rxraw_dropped` 计数。打印发生在 POLL 行之前（同一响应内），
     不动 POLL 行格式与打印位置（POLL 仍在链式下一请求之后）。
   - `User_Uart.c` 不改（§5 只复核）。
2. `tools/poll_analyze.py`：加 `parse_rxraw`／`rxraw_stats`
   （spec §6）；`analyze_leg.py`／`summarize.py`（复制到新证据目录后改）
   输出每腿 RXRAW 统计。
3. 运行全部相关测试：`test_rx_framing_policy.py`、
   `test_poll_diag_policy.py`（回归）、`test_replay_gated.py`
   （基线既有失败除外，须与基线一致）须通过。
4. 构建：`Debug/` 下 `make all`（PATH 加
   `~/workspace/toolchains/arm-gnu-13.3/bin`），手动
   `arm-none-eabi-objcopy -O binary` 生成 `.bin`，记 SHA256 与大小。
   构建失败即停，不烧录。

### Step 3. 烧录＋冒烟

1. 经 Geek SWD（`homelink-6dec20`，本任务已授权）：`swd.connect` →
   `stm32.flash_file`（`workspace/...` 相对路径＋sha256）→
   `stm32.flash_status` 轮询至 stage=done → `swd.disconnect`。
   invoke 30 s 超时属正常，不重复烧录。
2. 冒烟：relay 连通、debug 标志（两次独立 `serial.write`：
   `debug:1`、`actuator_debug:1`）、`encoder:` 读数合理、静止 home、
   POLL 行正常、发一条 `pollrev:0` 确认 `POLLORD ord=0`。
   冒烟只作自测，不作验收结论。
3. 板上固件 SHA256／大小记入报告；旧 TEMP diag 固件 `ff9e4ede` 的
   `.bin` 保留作回退（仓库外备份路径记入报告）。

### Step 4. 重跑 A/B/A（Chi50，各 5 腿）

1. 每块前 `log.rotate` 开新段（TF 只备份、不拉取）；块顺序 A1（ord=0）→
   B（ord=1）→ A2（ord=0）；每块用 `run_block.py <块> <ord> 5 <段号>`；
   每腿记 BMS 电压（目标窗 51.6–52.5 V，出范围只标注、不重跑）。
2. 每块后跑 `analyze_leg.py`＋`summarize.py`，核对：V 垃圾率、N_FAULT 数、
   T−V、spread、RXRAW 统计、BM 缺口（>200 ms 或缺 BM 超 1% 或缺 SCORE
   即重跑该腿）。
3. 通用护栏（spec §7）任一成立即停步汇报，不继续下一块。
4. 中继健康检查每块做：会话开着、计数器全 0、零重启／panic／brownout
   （AGENTS.md §10）；异常停步汇报。

### Step 5. 报告＋commit＋push

1. 写中文报告 `docs/superpowers/measurements/2026-12-10-rx-framing-recheck.md`
   （逐腿数字、V 垃圾率、N_FAULT 数、Δ 是否复现、RXRAW 帧字节模式与
   机制裁决、结论、板末态与回退建议）。
2. 每步 commit＋push（Refs #4）：spec/plan、测试 RED、修复 GREEN、
   分析器、报告各独立 commit；推送后下载远端内容 diff 核对；
   issue #4 留言同步进展。
3. 向协调员汇报：文件路径、commit、关键数字、结论、板末态。

## 不做

- 不动 `Actuator_Control.c`、trim、T 读法、冻结 oracle。
- 不拉 TF 全量（rotate 备份即可；全量拉取前先问用户）。
- 不跑带载／L4／final test。
- 不加原始值范围门（见 spec §3）。
