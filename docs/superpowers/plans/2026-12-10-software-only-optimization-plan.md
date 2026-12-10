# 纯软件优化路线 plan（2026-12-10）

- **Refs**：#4
- **Spec**：`docs/superpowers/specs/2026-12-10-software-only-optimization-spec.md`
- **基线**：commit `098ea25`，板上单轴固件 `a5984e06…306ee`（98,512 B）
- **证据目录**：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/software-only-optimization-2026-12-10/`
  （`analyze_garbage*.py`、`eval_slew_gate.py`、捕获对照与运行 JSON）
- **工作流**：relay-first（AGENTS.md §10）；TF 每轮 rotate 备份、不拉 TF；
  全量拉取前先问用户。报告中文，附每次运行数据、TF 段号／文件名／固件 SHA-256，
  未解析项标明抽查／未测。带载／L4／final test 不跑。

## 0. 前置检查（开始前一次）

1. 读 AGENTS.md（已读，§10 中继优先、§3 冻结 oracle 不动）与
   `2026-12-10-single-axis-polling.md`（已读）、`Encoder.c`／`User_Uart.c`（已读）。
2. 离线验证已完成（spec §2）：M1 召回 100%／误拒 0、M3 误拒 0／召回 74.77%、
   M5 否决、M4/M6 暂缓。离线脚本与输出在证据目录。
3. 确认 Geek `homelink-6dec20` 在线、桥接进程在跑、relay TCP `127.0.0.1:3335` 可连。
4. 确认板上固件 SHA 与单轴固件一致；确认机器静止 home、无 plan 在跑
   （接 relay 后先看 BM 位置与 FAULT 行）。
5. 证据目录新建 `captures/`。

## 1. TDD RED：新测试先失败

- 新增 `tools/test_software_only_optimization_policy.py`，三部分：
  - (a) 源码断言：`Encoder.c` 有值域门（`raw_value > 65535` 拒收分支）、
    斜率门（`Encoder_Sample_LastRaw`／`Encoder_Sample_LastUs`／阈值
    `400 + age_us/400`）、拒收即进下一轴（rej 分支内 `Encoder_Poll_Pending = 0`
    ＋调 `Encoder_GetValue()`）、`RXRAW,slew` 打印与 `Encoder_RxRaw_Slew`
    计数器；`Actuator_Control.c` 无 `RXRAW`／`raw_value`／`Slew`（控制不动）；
    `pollonly:`／`pollrev:` 仍在；T 读命令仍为 1 寄存器。
  - (b) 参考模型：Python 镜像 M1+M3 判定（值域门＋斜率门＋2 s 重采），
    对夹具逐条断言：
    垃圾帧 `[01 03 04 10 9A 10 36 53 0A]`（raw 0x109A1036）M1 拒收；
    genuine V 帧（raw 2241）接受；genuine 帧跳变 5000 counts 且 age 75 ms 时
    M3 拒收；同一跳变 age 3 s 时接受（重采）；首样本（无上次记录）接受；
    H/T 帧同理（T raw 331、跳变门同公式）。
  - (c) 主机分析器夹具：`parse_rxraw` 解析新增 `RXRAW,slew` 行；
    对证据目录的合并捕获重算，断言 M1 召回 100%（1387/1387 垃圾 raw>65535）、
    M3 误拒 0、M5 延迟门在 thr=80 ms 时召回 ≤70%（否决依据可复现）。
- 先跑新测试，确认与本任务相关的断言失败（RED），旧测试仍通过。
  记录 RED 输出。

## 2. GREEN：最小改动实施

只改两处（spec §3）：

1. `Core/Src/Encoder.c`：
   - 新增静态 `Encoder_Sample_LastRaw[3]`／`Encoder_Sample_LastUs[3]`／
     `Encoder_Sample_HasLast[3]` 与 `Encoder_RxRaw_Slew[3]`；
   - `Encoder_Serial_Handler`：`CheckPacket` 通过后算出 `raw_value`，
     先过 M1（`raw_value > 65535` → Bad 计数＋既有 accbad 打印 → Pending=0
     → `Encoder_GetValue()` → 返回 `pkt_len`）；再过 M3
     （有上次记录且 age<2 s 且 `|raw16-last| > 400 + age_us/400` →
     Slew 计数＋`RXRAW,slew` 限流打印 → Pending=0 → `Encoder_GetValue()`
     → 返回 `pkt_len`）；通过后更新上次记录，再走既有写值＋POLL 打印路径；
     既有 accbad 打印代码复用（改为拒收分支内打印，不再继续接受）。
   - rej 分支（`CheckPacket==0` 且首字节 1..3）：计数＋打印后加 M2
     （`Encoder_Poll_Pending = 0`；调 `Encoder_GetValue()`）。
   - 全部新增逻辑以 `TEMP diag 2026-12-10` 风格注释标注为软件优化门，
     注明回退方式（revert 本 commit）。
2. `tools/poll_analyze.py`：`parse_rxraw` 增加 `RXRAW,slew` 解析
   （kind=`slew`，字段同 accbad）；`rxraw_stats` 计入 `slew_by_ax`。
   POLL／既有 RXRAW 解析不动。

## 3. 测试与构建

1. 跑新测试至通过（GREEN），再跑全量 `tools/test_*.py`（去掉慢项
   `test_avatar_install` 不适用——本仓无此项；全量约数分钟，后台跑亦可），
   全部通过才继续。
2. `Debug/` 下 `make all`（显式，不用裸 `make`），再手动
   `arm-none-eabi-objcopy -O binary` 生成 `.bin`，记 SHA-256 与大小，
   另存一份 `Debug/Elder_Lifter_STM32-softwareopt-2026-12-10.bin`。
3. 若构建失败：只修构建问题，不扩大范围；修后重跑相关测试。

## 4. 烧录与冒烟

1. `swd.connect` → `stm32.flash_file`（`workspace/...` 相对路径＋SHA-256）
   → 每 10 s 查 `stm32.flash_status` 至 stage=done → `swd.disconnect`
   让目标运行。invoke 30 s 超时属正常，不重复烧录。
   若遇 flash staging-buffer 分配失败：先查 `flash_status`，Geek 重启可清。
2. 冒烟（relay 直连，不跑运动，机器静止 home）：
   - `debug:1`＋`actuator_debug:1`（两条独立发送）；
   - 看 BM 行位置在 home、POLL 行正常循环（ax 1,2,3 交替）、无 FAULT；
   - 静置 60 s 捕获：核对 BM 位置行无 V=1671、POLL 行无 garbage raw、
     `POLLONLY` 起止快照 bad1/slew 计数器差值（bad1 应继续增长——
     垃圾帧仍在到达、只是被拒收；slew 增量应为 0；rej1 增量可对照单轴基线）；
   - 发 `pollonly:1` 90 s（V-only 对照）：核对 V 垃圾率口径变化——
     POLL 行 garbage 应为 0（M1 拦截），bad1 增量应与单轴 V 窗口同量级
     （194/90 s 量级，证明垃圾仍在产生、门在工作而非源头消失）；
     发 `pollonly:0` 恢复正常循环。
   - 冒烟任一核对不过即停步汇报，不进入 §5。

## 5. 对照运行：panel＋Chi50（relay 全查，TF rotate 不拉）

复用 `axis-offset-2026-12-10/driver.py`＋`recon.py`（relay TCP 3335，
`panel_score.py` 主机计分）：

1. 每轮前 `log.rotate` 开新段（备份，不拉取）；中继健康检查
   （`serial.stats`、无重启／panic、BM 缺口 ≤200 ms）。
2. panel repeat 全轨 1 轮（用户面板轨迹
   (1878,6086,154)→(2042,0,224)→(3391,0,375)→(8022,0,375)→(13958,5403,261)），
   再 Chi50 repeat 全轨 1 轮（Chi 50% 轨迹）。
   每轮取 `POLLONLY` 起止快照（发 `pollonly:0` 取快照——无实际切换，
   只取计数器）以算 bad1/rej1/slew 计数器差值与 V polls/s、
   genuine-V 间隔 p95／最大值、N_FAULT 次数。
3. 判分按 spec §5.2 主指标表；panel/Chi50 计分仍以 `panel_score.py`
   主机重建数据为准，板端 SCORE 只作参考。
4. M2 回退分支（spec §5.3）：若 V 垃圾事件率或 genuine-V 间隔 p95／最大值
   劣于基线，或 panel/Chi50 任一主指标因 M2 恶化，revert M2（保留 M1+M3），
   重烧、重跑 panel＋Chi50，报告明写回退及数字。
5. 安全护栏（任一成立即停步汇报）：FAULT 行出现、机器离位、捕获中断、
   BM 缺口 >200 ms 或缺 BM >1% 即重跑该轮。

## 6. 报告与提交

1. 中文报告 `docs/superpowers/measurements/2026-12-10-software-only-optimization.md`：
   离线门数字、上板 A/B 对照表（panel/Chi50 各轮：CV、spread、落点、
   N_FAULT、genuine-V 间隔、V polls/s、计数器差值）、结论与下一步建议、
   板末态与回退建议；每次运行附 TF 段号／文件名／固件 SHA-256。
2. commit＋push（Refs #4），推送后下载远端内容 diff 核对，issue #4 留言。
3. 带载／L4／final test 不跑。完成后停步汇报板上固件末态与是否建议回退正式固件。
