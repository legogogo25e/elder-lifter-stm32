# Elder Lifter STM32

老人坐站训练器（Elder Lifter）的 STM32 控制器固件，版本 V1.40。

## 硬件

- MCU：STM32F103CBT6（Cortex-M3，128 KB Flash / 20 KB RAM，72 MHz）
- 电机：垂直、水平、倾斜三轴执行器 + 锁脚电机，TIM3 四路 20 kHz PWM
- 位置反馈：3 个 Modbus RS485 编码器（USART2，9600 bps）
- 面板通信：USART3（115200 bps），LSCM 协议；同总线挂 LED 灯带与语音模块
- 调试串口：USART1（115200 bps）
- 电池：BMS 经 USART2 读取电压/电流/电量
- 传感器：左右 IR、底部 IR、UP/DOWN/RUN/SOS 按键与急停输入

## 目录结构

- `Core/`：应用代码（`Lifter_Main`、`Lifter_Task` 轨迹状态机、`Actuator_Control` 三轴同步控制、`Motor`、`Encoder`、`Panel_Serial`、`BMS` 等）
- `Drivers/`：STM32F1xx HAL 与 CMSIS
- `Elder_Lifter_STM32.ioc`：STM32CubeMX 工程配置
- `STM32F103CBTX_FLASH.ld`：链接脚本

## 编译

用 STM32CubeIDE 打开工程直接编译，或命令行：

```bash
export PATH=<arm-gnu-toolchain>/bin:$PATH
cd Debug
make all
arm-none-eabi-objcopy -O binary Elder_Lifter_STM32.elf Elder_Lifter_STM32.bin
```

## 导入说明

本仓库由 `Elder_Lifter_STM32_V1.40.zip` 导入。相对原始包只做了三处构建适配，不改控制逻辑：

1. `Debug/makefile` 中链接脚本的 Windows 绝对路径改为相对路径 `../STM32F103CBTX_FLASH.ld`。
2. 去掉 ST 定制 GCC 的 `-fcyclomatic-complexity` 选项（标准 Arm GNU 工具链不支持）。
3. `Core/Src/Modbus.c` 的 `#include "Lifter_main.h"` 改为与文件名一致的 `"Lifter_Main.h"`。

构建产物（`.elf`、`.bin`、`.o` 等）不入库，见 `.gitignore`。
