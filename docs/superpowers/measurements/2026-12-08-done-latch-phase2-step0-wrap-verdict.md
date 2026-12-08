# Phase 2 Step 0：E4 包卷裁决 + 行号复核（done-latch）

日期：2026-12-08。基线：HEAD `79820fe`（Phase 1 RED 已过）。
Refs #4。plan：`docs/superpowers/plans/2026-12-07-done-latch-glitch-plan.md` §Phase 2 Step 0。

## 行号复核（HEAD 79820fe，`Core/Src/Actuator_Control.c`，共 990 行）

| 函数 | plan 所载行号 | 实测行号 | 结论 |
|---|---|---|---|
| `b1_plan` | :533–546 | :563 | 定义上移，体内容一致（clamp、raw 采样、`b1_dist`、段长 `T=max(Tv,Th,Tt)`、巡航占空比、`sc_open()`） |
| `b1_axis_duty` | :549–575 | :577 | 内容一致（cut 条件、`b1_still`、`b1_done`／`b1_redrive`、V 斜坡＋P 修正、趋近帽、最小占空比） |
| `IsTargetReached` | :657 | :687 | 内容一致（逐轴容差／越线判停、`prev_output` 全 0 条款） |
| `ActuatorSystem_Update` | :898–900 | :923 | 内容一致；`b1_vel` 更新在 :928（`dv*10`，`|dv|<600` 才接受） |
| `FinishMotion` | — | :944 | 内容一致 |
| `ReadPositionSensor` | — | :201–204 | `return (float)Encoder_Read(actuator->id)` |

plan 的行号是 score8 时期的，函数体内容未变；实施按实测行号（:563／:577／:687／:923／:928）下手。

## E4 裁决：编码器原始值在工作行程内不包卷，门限差分用线性算术

**结论：无 wrap。** 门限的 `|raw − last_good|` 直接算线性差，不做模运算。

### 证据

1. **类型链**（`Core/Inc/Encoder.h`）：`encoder.Value[3]`、`Zero_Offset[3]`、
   `Raw_Value[3]` 均为 `uint16_t`；`Encoder_Read(id)` 返回 `uint16_t`
   （`Core/Src/Encoder.c:47–50`）。
2. **数值装配**（`Encoder.c:103–137`）：`value` 为 `uint32_t`，
   从 Modbus 回复按大端拼装（V/H 读 2 个寄存器＝4 字节，T 读 1 个寄存器＝2 字节）；
   T 在 `INVERT_TILT_ENCODER` 下取 `4096 − value`（12 位取反）；
   再 `value − Zero_Offset`（`value ≤ Zero_Offset` 时钳制为 0，不下溢），
   存入 `uint16_t Value`。
3. **V/H 算术界**：`raw32 − offset` 在 `uint32_t` 下等于自校准零点起的行走距离，
   V 全行程 ≤14833、H ≤6068，均远小于 65536；截断到 `uint16_t` 是精确的，
   与 offset 具体值无关（记录的开机 offset：V 2479、H 32、T 2274）。
   因此 V/H 的存储值在行程内不可能跨越 65536 边界。
4. **T 算术界**：12 位原始值窗口按记录的 offset 算为 [1443, 1747]，
   离 0／4095 边界各有 1400+ counts；物理硬停在 379 counts，
   行程跨度仅约 312 counts，不可能走到包卷点。
5. **经验**：全部 BM log 中 V 0→14833、H 0→6068、T 67→379 均单调，
   无 ~4096／~65536 量级的跳变；若包卷存在，多次全行程实测中必然出现。

### 对实施的影响

- `gated_position()` 的 slew 门限直接用 `fabsf(raw − last_good) ≤ D0`，
  不引入模差分。
- 若将来行程或 offset 改变使上述界失效（V 行走距离逼近 65536），
  须重做本裁决；当前固件不存在该情形。
