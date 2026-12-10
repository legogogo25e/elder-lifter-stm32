# 单轴轮询定位垃圾源 plan（2026-12-10）

- **Refs**：#4
- **Spec**：`docs/superpowers/specs/2026-12-10-single-axis-polling-spec.md`
- **基线**：commit `8b146db`，板上固件 `ccf58784…d5b401`（98,080 B）
- **证据目录**：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/single-axis-polling-2026-12-10/`
  （`captures/`、分析脚本与窗口 JSON）
- **工作流**：relay-first（AGENTS.md §10）；TF 每轮 rotate 备份、不拉 TF；
  全量拉取前先问用户。报告中文，附每次运行数据、TF 段号／文件名／固件 SHA-256，
  未解析项标明抽查／未测。

## 0. 前置检查（开始前一次）

1. 读 AGENTS.md（已读，§10 中继优先、§3 冻结 oracle 不动）与
   `2026-12-10-rx-framing-recheck.md`（已读）。
2. 确认 Geek `homelink-6dec20` 在线、固件 `1.0.3-beta.cd6d33a`、
   桥接进程在跑、relay TCP `127.0.0.1:3335` 可连。
3. 确认板上固件 SHA 与 `Debug/Elder_Lifter_STM32-rxframing-2026-12-10.bin`
   一致（`ccf58784…d5b401`）；确认机器静止 home、无 plan 在跑
   （接 relay 后先看 BM 位置与 FAULT 行）。
4. 证据目录新建 `captures/`。

## 1. TDD RED：新测试先失败

- 新增 `tools/test_single_axis_polling_policy.py`，三部分：
  - (a) 源码断言：`Encoder.h`／`Encoder.c` 有 `Encoder_Set_Poll_Only`；
    `Debug_Serial.c` 有 `pollonly:`；`Encoder_GetValue` 按 `Poll_Only`
    分支（单轴固定 `Last_Addr`、静默直接返回）；静默切入置 `Last_Addr=0`；
    `CheckPacket` 有 `addr < 1 || addr > MAX_ENCODER` 守卫；
    `POLLONLY` 快照行含 7 个累计计数器；`Actuator_Control.c` 无
    `POLL,`／`RXRAW`／`pollonly`；T 读命令仍为 1 寄存器。
  - (b) 轮询选择参考模型：mode 1→恒 1、mode 2→恒 2、mode 3→恒 3、
    mode 9→无请求、mode 0 正向循环 1,2,3,1、mode 0 反向循环 3,2,1,3；
    非法 mode（如 5）保持原状态。
  - (c) 主机分析器夹具：`parse_pollonly` 解析快照行；
    `window_garbage_stats` 对合成窗口算出正确的按轴垃圾率、
    rej／bad 计数器差值、`010304109A1036` 模式分组。
- 先跑新测试，确认与单轴相关的断言失败（RED），旧测试仍通过。
  记录 RED 输出。

## 2. GREEN：最小改动实施

只改三处（spec §3）：

1. `Core/Src/Encoder.c`：
   - `Encoder_Poll_Only` 静态变量＋`Encoder_Set_Poll_Only`
     （0／1／2／3／9，非法值忽略；切入 9 置 `Last_Addr=0`＋`Pending=0`；
     切入 1..3 置 `Last_Addr=mode`＋`Pending=0`；切回 0 置 `Pending=0`；
     每次切换打印 `POLLONLY` 边界快照行）；
   - `Encoder_GetValue` 按 mode 分支（9 直接返回；1..3 固定 `Last_Addr`；
     0 沿用现有循环）；
   - `Encoder_Serial_CheckPacket` 入口地址守卫
     `if (addr < 1 || addr > MAX_ENCODER) return 0;`。
   全部以 `TEMP diag 2026-12-10` 标注。
2. `Core/Inc/Encoder.h`：声明 `Encoder_Set_Poll_Only`。
3. `Core/Src/Debug_Serial.c`：`pollrev:` 旁加 `pollonly:` 命令。
4. `tools/poll_analyze.py`：加 `parse_pollonly` 与
   `window_garbage_stats`（spec §4），POLL／RXRAW 既有解析不动。

## 3. 测试与构建

1. 跑新测试至通过（GREEN），再跑全量 `tools/test_*.py`（去掉慢项不适用；
   全量约数分钟，后台跑亦可），全部通过才继续。
2. `Debug/` 下 `make all`（显式，不用裸 `make`），再手动
   `arm-none-eabi-objcopy -O binary` 生成 `.bin`，记 SHA-256 与大小，
   另存一份 `Debug/Elder_Lifter_STM32-singleaxis-2026-12-10.bin`。
3. 若构建失败：只修构建问题，不扩大范围；修后重跑相关测试。

## 4. 烧录与冒烟

1. `swd.connect` → `stm32.flash_file`（`workspace/...` 相对路径＋SHA-256）
   → 每 10 s 查 `stm32.flash_status` 至 stage=done → `swd.disconnect`
   让目标运行。invoke 30 s 超时属正常，不重复烧录。
   若遇 flash staging-buffer 分配失败：先查 `flash_status`，Geek 重启可清。
2. 冒烟（relay 直连，不跑运动）：
   - `debug:1`＋`actuator_debug:1`（两条独立发送）；
   - 看 BM 行位置在 home、POLL 行正常循环（ax 1,2,3 交替）、无 FAULT；
   - 发 `pollonly:1`，核对 `POLLONLY mode=1` 行＋随后 POLL 行 ax 全为 1；
     发 `pollonly:9`，核对 `POLLONLY mode=9` 行＋5 s 内无 POLL 行；
     发 `pollonly:0` 恢复正常循环，核对 ax 重新交替。
   - 冒烟不过即停步排查，不进实验。

## 5. 单轴实验（六窗口，静止 home，不发运动命令）

- 顺序与时长（spec §5）：BASE0 60 s → V 90 s → H 90 s → T 90 s →
  SILENT 90 s → BASE1 60 s，窗口间隔 5 s。
- 驱动脚本：证据目录新增 `run_window.py`（复用 rx-framing 的 `driver.Link`，
  每窗口独立 relay 连接＋独立捕获文件 `captures/<窗口>.log`）：
  每窗口发 `pollrev:0` → `pollonly:<mode>` → 核对 `POLLONLY` 行＋POLL ax
  字段（静默窗口核对无 POLL）→ 捕获指定秒数 → 记窗口起止 host 时间、
  TF 段号（窗口前 `log.rotate`，`log.status` 确认）。
- 每窗口前后中继健康检查：`serial.stats`（rx_paths 含 relay_tcp、session 正常）、
  `relay.diag`（无重启／panic／brownout）、`log.status`（TF logger 运行中）；
  捕获内 BM 缺口 ≤200 ms。任一异常停步汇报。
- 监视 FAULT 行：出现即记入报告、`stop:1` 清除后继续下一窗口
  （无 plan 在跑，无续跑风险）；机器离位（BM 离开 home 容差）即停步汇报。
- 每窗口分析脚本 `analyze_window.py`：`poll_analyze.window_garbage_stats`
  ＋ BM 缺口检查 ＋ BMS 行对齐（`BMS get value` ±2 s 内垃圾簇占比）＋
  hex 模式分组；每窗口写 `<窗口>-analysis.json`。
- 预注册判定：spec §6 的 D1／D2／D3a／D3b／D4 与漂移控制
  （`g1/g0` 或 `g0/g1` > 2 即跨窗口比较失效，判 INCONCLUSIVE）。
  判定只按冻结标准执行，不临场改口径。

## 6. 报告与提交

1. 中文报告 `docs/superpowers/measurements/2026-12-10-single-axis-polling.md`：
   逐窗口数字表（poll 总数、垃圾数／率、rej／bad 计数器差值、rej1 率／s、
   seq_missing、dropped、BM 缺口、BMS 行与电压）、垃圾帧 hex 证据、
   BMS 对齐分析、结论（D1／D2／D3a／D3b／D4）、下一步修复建议、未确立项；
   每次运行附 TF 段号／文件名／固件 SHA-256；板末态与回退建议。
2. commit＋push（Refs #4），推送后下载远端内容 diff 核对（只看 sha／size 不够），
   issue #4 留言。
3. 板末态：新固件在板，`pollonly:0` 正常循环，静止 home；
   是否回退正式固件 `20bcb4ac` 由用户裁决，默认不动。
4. 完成后停步汇报：结论、关键数字、板上固件末态（SHA、保留／回退建议）。

## 7. 不做项

- 带载、L4、final test、trim 修改、T 2 寄存器、SI 换算、控制逻辑改动、
  冻结 oracle 改动、TF 全量拉取（须先问用户）。
- 实验中不发任何运动命令；不因单窗口结果临场加窗口（加窗口须先报批）。
