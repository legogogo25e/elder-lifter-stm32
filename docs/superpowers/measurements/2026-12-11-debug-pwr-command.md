# Debug 串口 pwr: 命令恢复测量报告（2026-12-11）

> 仓库 `~/workspace/elder-lifter-stm32/github-repo`，issue #4。
> 报告用中文；每个数字注明来源；未验证项明示为未验证，禁止推测填充。
> V 启动延迟门（500 ms）与冻结 oracle 本次一字未动；不跑带载／L4／final test。

## 1. 结论（先说结果）

- `pwr:` 已恢复并烧录上板；冒烟验证发送裸 `pwr:` 后，Geek 与目标
  同时失联（5 次调用连续 30 s 超时，09:48–09:52 HKT），与“断电”
  的预期一致。
- **TF 段内的 `Lifter power off` 行尚未亲眼看到**：Geek 离线后
  无法读 TF 卡，该行只能在手动开机后从段 2054 尾部补核。
  本报告不把“Geek 失联”写成“TF 已见关机行”，两者分开记录（见 §5）。
- 板子当前状态：**已断电（Geek 与目标均无响应），需用户手动开机
  才能继续**（开机方式按现场实际电源开关操作）。

## 2. 改动

- `Core/Src/Debug_Serial.c`：原注释掉的 `pwr:` 解析恢复为活动代码。
  裸 `pwr:` 与 `pwr:1` 均接受（前缀匹配，不用要求数字的
  `Extract_Keyword`，否则裸 `pwr:` 会被静默丢弃）；位于
  `Debug_Enable` 门内（须先 `debug:1`）。
  安全门：`ActuatorSystem_GetState()==SYSTEM_MOVING` 时打印
  `pwr refused: moving` 拒绝；四路 `Motor_Get_Output` 任一非零时
  打印 `pwr refused: output nonzero` 拒绝；通过才依次打印
  `trigger power switch` 与 `Lifter power off`，再调
  `GPIO_Trigger_Power_Switch()`（PA15 脉冲 100 ms）。
- `Core/Inc/Motor.h`／`Core/Src/Motor.c`：新增唯读
  `Motor_Get_Output(uint8_t motor)`（1 VER→pwm2、2 HOR→pwm4、
  3 TILT→pwm1、4 LATCH→pwm3，未知 id 返回 0）；Motor 写路径、
  `Actuator_Control.c`、`Lifter_Main.c`、`GPIO.c` 零改动。
- 换行符教训：`Motor.c`／`Motor.h` 原文件为 CRLF，首次写入曾整
  文件转 LF（diff 610 行），已还原并以 bytes 模式重做，
  最终 diff 为 Motor.h +1、Debug_Serial.c +29/−7、Motor.c +20，
  换行符与原文件一致。
- spec：`docs/superpowers/specs/2026-12-11-debug-pwr-command-spec.md`；
  plan：`docs/superpowers/plans/2026-12-11-debug-pwr-command-plan.md`；
  commit `fc4883a`，远端下载 diff 核对一致。

## 3. 测试结果

### 3.1 新测试（TDD）

- 新建 `tools/test_debug_pwr_policy.py`，11 项源码断言：
  `pwr:` 解析为活动代码、裸 `pwr:` 前缀匹配、`Debug_Enable` 门内、
  打印在触发之前、运动中拒绝、输出非零拒绝、四路全查、
  getter 声明与实现、触发函数本体未变、邻近命令未被删。
- 先 RED：9 失败（另 2 项未动路径保护通过），再 GREEN：**11/11 通过**。

### 3.2 全量测试

- 其余 18 个 `tools/test_*.py` 文件全部通过。
- 唯一失败：`tools/test_replay_gated.py` 5 项
  （`test_old_reproduces_failure`、`test_old_duty_agreement`、
  `test_new_R1_R9`、`test_new_no_fault_on_round6`、
  `test_retention_log_gate`），均为 `FileNotFoundError`，
  依赖已不存在的 `/tmp/score8_run1.log` 等临时文件。
  在干净树（`git stash` 后）重跑同样 5 项失败，
  **为既存问题，与本次改动无关**。

### 3.3 构建

- Arm GNU 13.3.1（`~/workspace/toolchains/arm-gnu-13.3/bin`，
  `arm-none-eabi-gcc 13.3.1`），`Debug/` 下显式 `make all` 通过，
  手动 objcopy 生成 `.bin`。
- 新固件：`Debug/Elder_Lifter_STM32-debugpwr-2026-12-11.bin`，
  **99,240 B，SHA256
  `9e339bad8cdbcbc0c5456687b11723e5bda27c4d79b9dee2ed6725bdc1a3249f`**。
- 代码 commit `01f8ffc`，4 文件，远端下载 diff 逐文件核对一致。

## 4. 烧录与重启证据

- 开工前核对（09:41–09:43 HKT）：Geek `homelink-6dec20` 在线，
  固件 1.0.3-beta.cd6d33a；systemd bridge PID 1977 监听 3333／3335；
  relay 会话已关闭；TF 段 2054（`20261211-094150-00002054.LOG`）
  持续出 BM；位置 (89, 4618, 120)、输出全 0、机器静止。
- 烧录：`swd.connect` 指纹 `profile_ok:true`、flash 128 KB；
  `stm32.flash_file`（带 sha256）首次调用 30 s 超时（属正常，
  AGENTS.md §6），轮询 `stm32.flash_status`：
  先 `stage:program 35119/49620`，再 `stage:done 49620/49620`，
  `staged:99240`；`swd.disconnect` 释放目标运行。
- 重启证据（新固件在跑）：BM tick 由 46,610,xxx 复位至约 22,933
  起、POLL 序号由 895,xxx 复位至 444 起；复位后以两条独立
  `serial.write` 重发 `debug:1` 与 `actuator_debug:1`，BM 恢复流动；
  `serial.stats` `rx_bytes_total` 由烧录前 74,434,763 升至
  74,462,421；TF 段仍为 2054，`lines_written` 1,263,001，
  `tx_records` 300。

## 5. 冒烟验证（发 pwr: 前后）

### 5.1 发 pwr: 前的静止确认（TF 段 2054，09:46:50–09:46:52 HKT）

- BM 行（抽查该窗口全部行）：三路输出全为 0.0，
  例 `BM,25135,0,0,0.0,0.0,4618,0,0.0,-4618.0,120,0,0.0,-120.0`；
  目标位置三轴目标全为 0，无活动运动命令。
- 编码器 POLL 行：V raw 2216、H raw 4650、T raw 1702，
  在窗口内恒定不变，机器静止。
- 该窗口无 FAULT／WARN 行；零星 `RXRAW,rej／accbad` 为既有
  Modbus 拒收噪声，烧录前窗口同样存在，非本次引入。
- 安全门条件满足（静止、输出 0），随后发送裸 `pwr:`（约 09:47 HKT）。

### 5.2 发 pwr: 后的观测（已验证部分）

| 时间（HKT） | 调用 | 结果 |
|---|---|---|
| 约 09:47 | `serial.write "pwr:\n"` | `bytes_written:5`，`ok:true` |
| 约 09:48 | `serial.stats` | 30 s 超时 |
| 约 09:48 | `log.status` | 30 s 超时 |
| 约 09:49 | `serial.stats`（重试） | 30 s 超时 |
| 约 09:50 | `log.status`（重试） | 30 s 超时 |
| 约 09:52 | `device.health`（重试） | 30 s 超时 |

- 发 `pwr:` 前全部 Geek 调用均在数秒内返回；发后连续 5 次
  30 s 超时，持续约 5 分钟无恢复。
- VM 侧 systemd bridge（PID 1977）仍在运行并监听 3333／3335，
  断点不在 VM 侧 bridge 进程。
- `device.list` 仍显示 Geek `connection_state:online`，但其
  `last_seen_at` 为缓存值（开工前已是 01:12:58 UTC，之后未更新），
  不作为在线证据。

### 5.3 未验证项（明示，非推测填充）

1. **TF 段 2054 尾部的 `trigger power switch` 与 `Lifter power off`
   两行尚未亲眼看到**：Geek 离线后 TF 卡不可读。
   待手动开机、Geek 恢复后，从段 2054 尾部（发 `pwr:` 前文件约
   968,638 字节）补核这两行及此后无新 BM 行。
2. **BM 停止目前为间接推断**（Geek／目标同时无响应），
   未直接读到“关机行之后无 BM”的段尾记录；补核时一并确认。
3. **拒绝分支（运动中／输出非零）未真机验证**：运动中发关机指令
   本身即为不安全操作，故不以真机运动验证；拒绝逻辑以
   `tools/test_debug_pwr_policy.py` 源码断言覆盖。
4. 本次只验证关机方向；`pwr:` 的 `pwr:1` 写法未单独真机验证
   （与裸 `pwr:` 走同一前缀分支，源码断言覆盖）。

## 6. 板子当前状态与后续操作

- **板子当前状态：已断电——Geek 与目标均无响应。**
  发 `pwr:` 前 Geek 与目标均正常；发后同时失联，符合触发
  `GPIO_Trigger_Power_Switch()` 后整机断电的预期；
  结合 §5.3，断电的直接 TF 行证据待开机后补核。
- **用户需手动开机才能继续**：按现场实际电源开关操作，
  重新上电目标板（Geek 疑似同断电，如 Geek 未随之恢复，
  一并检查 Geek 供电）。
- 开机后补核清单（供下一轮执行者）：
  1. Geek 恢复在线，`log.status` 确认段 2054 仍为当前段或已轮转；
  2. 读段 2054 尾部，确认 `trigger power switch` 与
     `Lifter power off` 两行及此后无新 BM 行；
  3. 确认 `serial.stats` `rx_bytes_total` 在关机行后不再增长；
  4. 确认开机后位置与输出状态正常，再继续其他工作。
- 拒绝分支与 `pwr:1` 写法如需真机验证，另立安全方案，
  不在本报告结论内冒认。

## 7. 数据来源一览

- TF 段：2054，`20261211-094150-00002054.LOG`，Geek TF 卡。
- 烧录前 BM 基线：段 2054，09:42:42–09:42:44 HKT
  （`BM,46612105,0,89,0.0,89.0,4618,4594,0.0,-24.0,120,128,0.0,8.0`
  等行，位置 (89, 4618, 120)、输出全 0）。
- 烧录后 BM 窗口：段 2054，09:46:50–09:46:52 HKT（§5.1）。
- 固件 SHA 以烧录记录为准（§3.3）；板上现行固件为本次新烧录
  的 `9e339bad…3249f`，已覆盖烧录前的 M1+M3 固件
  （烧录前 SHA `78f2db52…`，见任务交接记录）。
  旧固件的 `.bin` 副本本次未逐一核对 SHA，未在本报告中冒认其位置；
  如需回滚，须先核对 `Debug/` 内各 dated `.bin` 的 SHA 再烧录。
