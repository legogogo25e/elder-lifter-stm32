# Debug 串口 pwr: 命令恢复 spec（2026-12-11）

> 仓库 `~/workspace/elder-lifter-stm32/github-repo`，issue #4。
> 本次只恢复一条已存在的 debug 串口命令，不改运动控制、不改冻结
> oracle（AGENTS.md §3）、不改 trim、不改 V 启动延迟门（500 ms，
> 2026-12-10 用户批准）。

## 1. 背景与问题陈述

- `Core/Src/Debug_Serial.c` 约 307 行处，`pwr:` 解析被注释掉
  （原代码：`printf("trigger power switch %d \n", ...)` ＋
  `GPIO_Trigger_Power_Switch()`）。
- `Core/Src/GPIO.c` 的 `GPIO_Trigger_Power_Switch()` 将 PA15
  （`PWR_SW_PORT GPIOA`，`PWR_SW_PIN GPIO_PIN_15`）拉高 100 ms
  再拉低，模拟按电源键，目标板随即断电。
- 板上现行固件为 M1+M3，commit `079a0a4`，
  SHA256 `78f2db528cf5d30aafd89459ebb3d2f3285039f503fc3254343cdd57d557fc41`，
  98,904 B；昨晚软件关机后机器静止在 (89, 4618, 120)，输出 0。
- 现状缺口：没有可用的 UART 立即关机命令；关机只能等 3600 s
  自动关机，或走面板协议 opcode 11 延时关机。

## 2. 语义（冻结）

- `pwr:` 为**立即关机**命令：收到即触发一次
  `GPIO_Trigger_Power_Switch()`（PA15 脉冲 100 ms），目标板断电。
- 接受 `pwr:` 与 `pwr:1` 两种写法，冒号后的数值（如有）忽略。
  原因：原注释代码用 `Extract_Keyword("pwr:", ...)` 解析，该函数
  要求冒号后必须有数字，裸 `pwr:` 会被静默丢弃；本次恢复必须
  接受裸 `pwr:`，否则验证时发送 `pwr:` 将无任何反应。
- 本命令只在 `Debug_Enable != 0` 时有效（须先发 `debug:1`），
  与 `ver:`／`hor:`／`seg:` 等其他 debug 命令同一门控。
- 执行前打印两行（顺序固定，先打印、再触发，保证字符在断电前
  发出并进入 TF log）：
  1. `trigger power switch`
  2. `Lifter power off`（与延时关机路径 `Lifter_Main.c` 的同一
     字符串，便于 TF 检索验证）

## 3. 安全条件（冻结）

仅当以下两条同时成立时执行触发；任一不成立则拒绝并打印原因，
不触发、不改任何输出：

1. **静止**：`ActuatorSystem_GetState() != SYSTEM_MOVING`
   （`Core/Inc/Actuator_Control.h` 已声明的读状态接口）。
   运动中拒绝，打印 `pwr refused: moving`。
2. **输出为 0**：四路电机输出全为 0，打印
   `pwr refused: output nonzero` 时拒绝。
   只查状态不够：`ver:`／`hor:`／`til:`／`lat:` 直驱命令绕过
   Actuator 状态机，直接写 `Motor_Set_Output`，此时状态仍为
   `SYSTEM_IDLE` 但电机有输出。为此新增一个**唯读**查询接口
   `Motor_Get_Output(uint8_t motor)`（`Core/Inc/Motor.h` 声明、
   `Core/Src/Motor.c` 实现，返回该路 `motor.pwmN` 的当前值），
   除此之外不碰 `Motor.c` 的任何行为。

- 拒绝不自动 `stop:`：操作者看到拒绝原因后自行 `stop:1` 再重发。
- 本命令不检查急停键：关机本身即为停机动作；运动中拒绝已由
  上述两条覆盖。

## 4. 与既有关机路径的关系（不改）

| 路径 | 触发 | 本次改动 |
|---|---|---|
| 3600 s 自动关机（`Lifter_Auto_Off_Handler`） | 空闲计时到零 | 不改 |
| 面板协议 opcode 11 延时关机（`Lifter_Set_Delay_Off`） | 面板下发延时 | 不改 |
| `pwr:`（本次恢复） | debug 串口立即触发 | 恢复解析＋安全门 |
| `GPIO_Trigger_Power_Switch()` 本体（PA15 脉冲 100 ms，内含 `HAL_Delay(100)` 阻塞主循环 100 ms） | 三路共用 | 不改 |

## 5. 不改清单

- 不改 `Actuator_Control.c`／`.h`（运动控制）。
- 不改冻结 oracle（AGENTS.md §3）、trim、V 启动延迟门。
- 不改其他任何串口命令的解析与行为。
- 不改自动关机计时、面板 opcode 11、编码器、面板、BMS。
- 构建产物不入库；`Motor.c` 只加唯读 getter，不改任何写路径。

## 6. 验收标准

1. 源码断言测试 `tools/test_debug_pwr_policy.py`：先 RED 后 GREEN。
2. 构建通过（Arm GNU 13.3.1，`Debug/` 下显式 `make all`，
   手动 objcopy 生成 `.bin` 并记录 SHA256）。
3. 全量 `tools/test_*.py` 通过。
4. 烧录上板后冒烟验证（见 plan §4）：先确认静止、输出 0、
   无 FAULT/WARN，再发 `pwr:`；TF 出现 `Lifter power off`、
   BM 停止、Geek／目标离线。断电即为预期结果，不当作故障；
   验证后板子已关机，需手动开机才能继续。
