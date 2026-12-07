# 中继恢复步骤 1+2 中期报告：状态确认与重启根因调查

日期：2026-12-07（约 17:00 HKT）。任务：恢复 Geek 中继实时分流（Elder Lifter TF log 实时快取）。
依据：`docs/superpowers/specs/2026-12-07-relay-recovery-design.md`（commit d634a68）、AGENTS.md §9。
结论先行：**步骤 1 全部确认通过；步骤 2 根因无法从现存证据确定（UNDETERMINED），未修复、未恢复中继使用。**
按任务要求，步骤 3 不启动，待用户裁决最小诊断步骤。

## 步骤 1：状态确认（2026-12-07 约 16:58–17:00 HKT，全部通过）

- 桥接文件存在：`~/workspace/esp32-muse-geek-work/repos/esp32-muse-geek/tools/rsp_bridge.py`（2026-12-02），
  venv python `~/workspace/esp32-muse-geek-work/tmp/venv/bin/python` 存在，
  密钥 `~/.config/geek-relay/bridge.json` 存在（2026-12-03 09:12）。
- Geek 在线：`homelink-6dec20`（MuseGadget-Geek-6DEC20），固件 `1.0.3-beta.4e3b554`（live 核实，与任务所述一致）。
- 中继命令齐全：`relay.config`、`relay.session`；TF 命令齐全：`log.list/read/rotate/status/sync/search`。
- TF log 仍是验收主链：`log.status` 显示 logger running、已挂载、当前段 1252
  （`20261207-163446-00001252.LOG`）、`dropped_records: 0`、`watchdog_enabled: false`。
- 中继会话当前关闭：`serial.stats` 显示 `relay_session: closed`，`rx_paths: ["tf_log"]`，
  `rx_bytes_total: 2114`（自本次 Geek 启动）。
- 目标板保活：已发两次 `debug:1`（约 16:59、17:01），3600 秒空闲关机计时器续至约 18:01；
  此后每约 30 分钟须再发一次（下次约 17:30）。目标板未烧录、控制代码未动。

## 步骤 2：2026-12-03 两次重启根因调查

### 已确认的事实（TF 卡段证据，段文件仍在卡上）

- 重启 #1：段 1153（`20261203-163105-00001153.LOG`，boot `bfa724a1`，Geek 启动 16:31:05）
  → 段 1154（`20261203-170749-00001154.LOG`，新 boot `f271b539`，启动 17:07:49）。
- 重启 #2：段 1154 → 段 1155（`20261203-171113-00001155.LOG`，新 boot `5b200564`，启动 17:11:13）。
- 重启 #1 发生在运动中：段 1153 末条 BM（tick 1078730，V 4142→1606 下降途中，目标 94）与
  段 1154 首条 BM（tick 1081032，V 322→0 后 STOP、SPREAD 2452）之间 BM tick 缺口约 2302（约 2.3 秒 BM 丢失）。
  目标板未重启，运动继续完成，FinishMotion 在新段内捕获。
- 重启 #2 发生在 FinishMotion（17:11:03，段 1154 末条）后约 10 秒静默期；下一段运动（目标 V 4010）
  的 `seg:` 指令与最初约 5 秒 BM 在 TF 卡上缺失——TF writer 为 2 秒 `fflush` 节奏
  （`main/geek_tflog.c` writer_task，`last_sync_ms` 每 2000 ms），突发重启会丢失缓冲中的至多约 2 秒记录。
- 段间 wall_time 有约 3–6 秒表观重叠／错位：旧启动的 wall 时钟在数分钟内漂移数秒
  （ESP32 内部 RC RTC 自由运行），属时钟漂移，不属数据矛盾。
- 中继捕获停滞机制已确认：桥接 `rsp_bridge.py run_forever` 会在会话结束后循环重连等待，
  但 Geek 重启后中继会话保持关闭，直到有人重发 `relay.session open`；无人重开，故捕获停在 21/28，
  其余靠 TF 回退。此为重启后的二次损失，非重启本身的原因。

### 已排除的候选原因

- 任务看门狗：`CONFIG_ESP_TASK_WDT_EN=n`，未启用。
- 中继代码显式 abort／断言：`geek_relay.c`、`tunnel_relay.c`、`noise_tunnel.cpp`、`tunnel_netif.c`
  中无 `ESP_ERROR_CHECK`／`assert`／`abort()` 致 panic 的路径。
- 全部 `esp_restart()` 调用点均为有意操作：BLE 配对后重启、功能配置变更重启、setup 复位重启、
  `device.reboot` 命令；无一会在中继矩阵运行中自发触发。
- NAPT 启动竞态（`tunnel_netif.c` 注释：无锁时约 3/20 启动 panic）：已在 2026-12-03 前加锁修复，
  且为启动时 panic，非运行中重启。
- 2026-12-03 后无中继相关修复：`git log --since=2026-12-03` 对 `main/geek_relay.c`、
  `geek_relay_mux.*`、`tunnel_relay.c`、`noise_tunnel.cpp`、`tools/rsp_bridge.py` 为空；
  12-03 后提交仅为 TF 图标、`log.rotate`、RTT Serial。今日运行的中继代码与 12-03 当天相同，
  疑似缺陷（如存在）仍在代码中，未被修复。

### 已灭失／不可用的证据（逐项核对）

- 2026-12-03 的桥接日志不存在：`~/workspace/esp32-muse-geek-work/tmp/relay-bridge.log` 最后记录为
  2026-12-02 21:44（`WSClosed peer-left`／`eof` 会话结束）；12-03 当天无桥接日志留存。
- Geek 控制台日志不存在：console 为 16 KiB RAM 环，重启即失；当前启动的环内只有本次启动记录，
  无 panic 行。`console.read` 已核对，无异常。
- 无 coredump 分区：`partitions.csv` 无 coredump 分区，`sdkconfig.defaults` 无 coredump 配置——
  panic 无持久化记录可读。
- RTC crash breadcrumb 已灭失：`main/geek_relay.c` 有 `s_crumb`（RTC 内存，重启后下一启动打印
  `boot crumb %lu rsp stack hwm %lu`），但自 12-03 以来数十次启动已覆盖；当前值只反映最近一次启动，
  与 12-03 无关。且无 Link 命令可远程读取 crumb，只能在启动后短暂窗口内从 console 环读到。
- 仓库与记忆中无更细记录：green #5 本身无独立测量报告文件；`memory/2026-12-03.md` 只有一行结论
  （两次重启致 2 段 INCONCLUSIVE，捕获 21/28）；open-issues 与其他测量报告无重启细节。

### 结论：根因 UNDETERMINED

现有证据能证明“何时、何种状态下重启、丢了多少数据、为何捕获不再恢复”，但不能证明“为何重启”。
可能类别仍全部开放：固件 panic（中继／TLS／WSS／堆内存路径）、中断看门狗、电源跌落（brownout）、
或人为 `device.reboot`（无操作记录可证实或排除）。按任务要求不猜测、不进入步骤 3。

### 提请批准的最小诊断步骤（不猜测、可执行）

1. **Geek 固件只加诊断、不改中继行为**（Geek 仓，`gh` 推 → 构建 → OTA；不动 lifter 仓）：
   - 新增只读诊断命令（如 `relay.diag`），返回上次启动的 RTC crumb（`s_crumb`／`s_crumb_stack`）、
     `esp_reset_reason()`、堆最大空闲块与 relay 会话状态；crumb 在启动时读入普通变量保存，
     避免被后续 relay 任务覆盖；重启后任何时间均可远程读取。
   - 另将启动时的 `boot crumb` 行同时写入 TF log（`segment_start` 附近一条记录），使 crumb 随段文件持久化，
     不再依赖易失 console 环。
   - 不启用 coredump-to-flash（需改分区表，动静较大）；如 `relay.diag` 仍无法定位，再议。
2. **受控复现**（诊断固件上板后）：开中继会话＋串口通道，跑一段与 green #5 相同负载的运动段
   （连续 BM 流＋`seg:` 推进），全程记录；一旦复现重启，立即读 `relay.diag` 并封存当事 TF 段；
   连续多段零重启、零丢包才算复现阴性。
3. 复现前不恢复中继作任何用途；TF 卡仍是唯一验收链。

### 对设计步骤 4(b) 的附带发现（供步骤 3 前参考）

TF writer 2 秒 flush 节奏意味着：任何突发 Geek 重启都会在 TF 卡上留下一个至多约 2 秒的空洞，
中继流在同一窗口也中断——该窗口的字节两边都没有，无法用 TF 补齐，只能计入重测阈值。
设计中的“缺口补齐”只适用于 TF 侧已落盘、仅中继侧缺失的窗口；重启边界缺口须按“补后仍有缺口”处理。

## 待用户裁决

- 是否批准上述最小诊断步骤（Geek 诊断固件＋受控复现）？
- 诊断期间目标板保活仍按 AGENTS.md §9 第 9 项每约 30 分钟发 `debug:1`。

Refs #5
