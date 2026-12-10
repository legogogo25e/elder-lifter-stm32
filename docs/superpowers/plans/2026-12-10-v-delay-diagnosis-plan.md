# V 启动延迟诊断与正式固件 A/B 对照计划（2026-12-10）

- **Refs**：#4；spec 见 `docs/superpowers/specs/2026-12-10-v-delay-diagnosis-spec.md`。
- **用户已批准**：本任务三项（诊断 spec/plan、正式固件 3 次 panel
  重复 A/B、中文报告）；不改硬件、不改 300 ms 门、不改 trim、
  不跑带载／L4／final test；TF 只 rotate、不拉全量。
- **板上起点**：M1+M3 固件 SHA256
  `78f2db52…fc41`（98,904 B，commit `079a0a4`），机器停在
  panel 终点附近，中继会话 epoch 309 已因 600 s 空闲超时关闭
  （预期行为）。

## 任务 1 — 段首诊断（已完成，见 spec §2–§3）

1. 离线取证：对上一轮 panel-new／Chi50 r1／r2 与本轮 panel
   r1–r3 的 13 个段首，跑 `segstart_diag.py`（段首 BM OUT＋
   POLL／RXRAW 窗口）、`segstart_poll.py`（V POLL raw 逐样本）、
   `segstart_pollseq.py`（全轴 POLL seq／age）、
   `segstart_chi50.py`（Chi50 段首 OUT／首动）。
2. 判定标准（预注册）：若任一段首出现 V OUT 低于 a4 floor
   （上行 <22／下行 >−34）且 V 位置冻结，则 H1（withholding）
   得分；若全部段首 OUT ≥ floor，则 H1 证伪。
   结果：10 段精确钳 floor、2 段高于 floor、1 段次 tick 入
   floor——H1 证伪（spec §2）。
3. spec／plan 写完即 commit＋push（本计划步骤 0），再做任务 2。

## 任务 2 — 正式固件 3 次 panel 重复 A/B 对照

跑法与 3 次重复报告完全一致（航点
`[[1878,6086,154],[2042,0,224],[3391,0,375],[8022,0,375],[13958,5403,261]]`，
速度 50/50；H6086／T375 超限按有效钳制 H6023／T369 计分并标注；
`tools/panel_score.py` 主机复核为准，板端 SCORE 交叉核对；
每轮前后 `pollonly:0` 快照取 rej／bad／dropped 增量；home 段
只列数据不计分）。

1. **正式固件重建与核对**：`Debug/` 无正式固件 bin 留存。
   在 worktree 从 commit `402833f` 重建（Arm GNU 13.3.1，
   `Debug/` 下 `make all`＋手动 objcopy），SHA256 须等于
   `20bcb4ac521a0bef0e3b8cd51ef666fc098029243e9f22be110c35cdae4d7d14`；
   不等即停步汇报，不烧录。bin 拷入证据目录留存（不入库）。
2. **烧录前核对**：`swd.connect` 后读回板上 flash 抽查区段，
   确认当前确为 M1+M3（与本地 `Debug/Elder_Lifter_STM32-softwareopt-2026-12-10.bin`
   头尾一致）；`swd.disconnect` 恢复运行。
3. **开中继会话**：桥 `geek-relay-bridge` 须在运行、端口 3335
   监听；`relay.diag` session 须为 open 才启动驱动（教训：
   2026-12-10 第 1 轮作废尝试，会话关闭时驱动 8 分钟 0 行 BM）。
   会话用 `relay.session open`＋token（经 device.invoke 参数
   即时传递，不写入文件／对话／记忆）、session_id
   `v-delay-diagnosis-ab-2026-12-10-formal`；开后约 10 秒
   `relay.diag` 确认 session=open、panic valid=false、
   ser_dropped=0、tap_timeout_dropped=0。**启动后 30 秒内确认
   捕获有 BM 流入**，否则停步。
4. **烧录正式固件**：`stm32.flash_file`（路径
   `workspace/...` 相对路径＋sha256）；invoke 30 s 超时属正常，
   每 10 秒查 `stm32.flash_status` 至 stage=done，禁止重复烧录；
   烧后 `swd.disconnect`。烧后读回抽查区段核对。
   每轮前 `log.rotate` 开新段（TF 只作备份，不拉全量）。
5. **跑 3 次 panel**：复用 `run_panel_repeat.py`（改证据目录
   为 `formal/`、RUN 名 `formal-r{1,2,3}`）；每轮记录
   home／stand／finish、attempts、N_FAULT、WARN、BM 缺口、
   板端 SCORE 与主机 mismatch；每腿记录 v_delay、spread、CV、
   jerk、停顿、落点、glitch、N_FAULT。
   断流规则（AGENTS.md §10）：BM 缺口 >200 ms、缺 BM 超 1%、
   缺 SCORE 行，任一成立即重跑该轮。
6. **烧回 M1+M3**：同一流程烧回本地
   `Debug/Elder_Lifter_STM32-softwareopt-2026-12-10.bin`
   （SHA256 `78f2db52…fc41`），烧后读回抽查核对。
7. **恢复验证（relay 全查）**：`relay.diag` 全项检查＋跑 1 次
   panel 作恢复验证轮（只验证烧回后机器正常，不计入 A/B
   两臂）；确认板端 SCORE 与主机复核一致、无 N_FAULT／WARN。
8. **板上末态**：M1+M3 固件，机器停稳，中继会话可按 600 s
   空闲超时自然关闭（不主动关会话外的任何东西）。

## 任务 3 — 中文报告

`docs/superpowers/measurements/2026-12-10-v-delay-diagnosis-ab.md`：
诊断结论（spec §2）＋A/B 每轮逐腿数字表＋超标归因
（固件效应 vs 会话效应）＋300 ms 门维持与否＋板上末态。
证据放
`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/v-delay-diagnosis-ab-2026-12-10/`。
commit＋push，远端下载 diff 核对，issue #4 留言。

## 步骤 0 — commit 清单（任务 1 交付）

- `docs/superpowers/specs/2026-12-10-v-delay-diagnosis-spec.md`
- `docs/superpowers/plans/2026-12-10-v-delay-diagnosis-plan.md`（本文件）
- commit message 含依据（13 段首取证、H1 证伪）与 `Refs #4`；
  推送后下载远端内容与本地 diff 核对。
