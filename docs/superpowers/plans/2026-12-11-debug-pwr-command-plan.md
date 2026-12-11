# Debug 串口 pwr: 命令恢复 plan（2026-12-11）

> Spec：`docs/superpowers/specs/2026-12-11-debug-pwr-command-spec.md`。
> 仓库 `~/workspace/elder-lifter-stm32/github-repo`，issue #4。
> 不改冻结 oracle、不改 trim／门、不跑带载／L4／final test、不拉 TF 全量。
> 板上现行固件 M1+M3，commit `079a0a4`，
> SHA256 `78f2db528cf5d30aafd89459ebb3d2f3285039f503fc3254343cdd57d557fc41`。
> Geek `homelink-6dec20`，固件 1.0.3-beta.cd6d33a；
> 开工前已核对：Geek 在线、systemd bridge（PID 1977）监听 3333／3335、
> relay 会话已关闭、TF 段 2054 持续出 BM、位置 (89, 4618, 120)
> 输出全 0、机器静止。

## 步骤

### 1. spec／plan 先行提交（本步骤）

- 写 spec 与本 plan，commit＋push，远端下载 diff 核对，
  issue #4 留言。代码一字未动时先冻结语义与安全门。

### 2. TDD：RED 测试

- 新建 `tools/test_debug_pwr_policy.py`（源码断言＋拒绝语义说明），
  覆盖：
  - `Debug_Serial.c` 含未注释的 `pwr:` 解析（裸 `pwr:` 可接受，
    不只依赖要求数字的 `Extract_Keyword`）；
  - 解析位于 `Debug_Enable` 门内；
  - 执行前打印 `trigger power switch` 与 `Lifter power off`，
    打印在 `GPIO_Trigger_Power_Switch()` 调用之前；
  - 安全门：`SYSTEM_MOVING` 时拒绝并打印 `pwr refused: moving`；
    电机输出非零时拒绝并打印 `pwr refused: output nonzero`；
  - `Motor.h`／`Motor.c` 含唯读 `Motor_Get_Output`，且
    `Motor_Set_Output`／`Motor_Stop` 行为行未被改动
    （以 `git diff --stat`／diff 人工核对）；
  - `Actuator_Control.c`、`Lifter_Main.c`、`GPIO.c`、
    冻结 oracle 相关判分文件零改动（`git diff --name-only` 核对）。
- 先跑测试，确认 RED（`pwr:` 相关断言失败），再进入步骤 3。

### 3. GREEN：恢复代码

- `Core/Src/Debug_Serial.c`：在原注释位置恢复 `pwr:` 处理，
  裸 `pwr:`／`pwr:1` 均接受，数值忽略；先判安全门（状态＋
  四路 `Motor_Get_Output` 全零），通过才打印两行并触发；
  拒绝打印原因并 `return len`。
- `Core/Inc/Motor.h`／`Core/Src/Motor.c`：加唯读
  `Motor_Get_Output(uint8_t motor)`，按 motor id 返回
  `motor.pwm1`／`pwm2`／`pwm3`／`pwm4`，未知 id 返回 0；
  不改任何写路径。
- 跑步骤 2 测试至 GREEN；再跑全量 `tools/test_*.py`。

### 4. 构建与烧录

- Arm GNU 13.3.1（`~/workspace/toolchains/arm-gnu-13.3/bin`），
  `Debug/` 下显式 `make all`；手动
  `arm-none-eabi-objcopy -O binary` 生成 `.bin`，记录 SHA256
  与字节数，留 bin 副本。
- 经 Geek SWD：`swd.connect` → `stm32.flash_file`（带 sha256）
  → `stm32.flash_status` 确认 done → `swd.disconnect`。
- 复位后以两条独立 `serial.write` 重发 `debug:1` 与
  `actuator_debug:1`。
- 烧录前发一次无害 UART 指令续期自动关机计时器（3600 s，
  AGENTS.md §9.8：每约 15 分钟一次）；烧录与验证全程注意计时。

### 5. 冒烟验证（断电即预期）

1. 确认机器静止、输出 0、无 FAULT／WARN：读 TF 段 2054 尾部
   BM 行（位置稳定、输出 0.0）与 `log.search` 查 FAULT／WARN。
2. 发 `pwr:`（裸写法，验证 spec §2 的裸命令接受）。
3. 验证真正断电，三项证据缺一不可：
   - TF 当前段出现 `Lifter power off`（及 `trigger power switch`）；
   - 此后 BM 停止（同一段内该行之后无新 BM 行；`serial.stats`
     `rx_bytes_total` 不再增长）；
   - Geek／目标离线（`device.list`／`serial.stats` 不再响应
     或目标无响应）。
4. **验证后板子将关机，无法再用同一会话验证；验证前确保
   报告素材已齐全，断电即为预期结果，不要当作故障。**
   拒绝分支（运动中／输出非零）本次不以真机运动验证——
   运动中发关机指令本身即为不安全操作；拒绝逻辑以源码断言
   测试覆盖，并在报告中明示为未真机验证项。

### 6. 报告与提交

- 中文报告 `docs/superpowers/measurements/2026-12-11-debug-pwr-command.md`：
  改动、测试结果、烧录 SHA、验证证据（TF 段号／时间、BM 停止证据）、
  明确说明用户需手动开机才能继续（开机方式按现场实际电源开关操作）。
- commit＋push，远端下载 diff 核对，issue #4 留言。
- 完成后停步汇报：spec／plan 与报告 commit、固件 SHA、验证结果、
  板子当前状态（已断电，需手动开机）。
