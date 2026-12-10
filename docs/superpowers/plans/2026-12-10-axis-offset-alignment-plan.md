# 执行计划：三轴固定到达偏移对齐（2026-12-10）

- **Refs**：#4
- **Spec**：`docs/superpowers/specs/2026-12-10-axis-offset-alignment-spec.md`
- **状态**：用户 2026-12-10 已拍板执行（先对齐三轴固定到达偏移，不先把测量做得更精）。
- **负责人约定**：每阶段负责人写为 agent 角色（实施者），不写人名；
  本计划内 preliminary 由实施者自测＋同场 A/B，不作验收 PASS（AGENTS.md §2）。
- **证据口径**：relay-first（AGENTS.md §10）；relay capture 全查，
  TF 每轮 rotate 备份、不拉 TF（全量拉取前先问用户）。
  报告中文，含逐轮数据表、TF 段号／文件名／固件 SHA256，
  未解析项标抽查或未测（AGENTS.md §5）。
- **不做的事**：带载、L4、final test 不跑；测量路径不碰；冻结 oracle 零改动。

## 0. 总览与阶段门

| 阶段 | 内容 | 门（通过才进下一阶段） |
|---|---|---|
| 1 | RED：新 host 测试先失败＋离线 RED 报告 | RED 测试在现行代码上失败；离线数据证明现固件在新口径下 FAIL |
| 2 | 实施：v3 移除＋trim（仅 `Actuator_Control.c`） | host 测试全过；构建通过；SHA 记录 |
| 3 | 烧录＋冒烟 | flash stage=done；flash 复读一致；冒烟通过 |
| 4 | Preliminary 新固件 panel+Chi50（各 ≥1 轮） | 无安全事件；数据齐全（spread／逐轴偏差／CV／落点／FAULT/WARN／V 延迟） |
| 5 | 同场 A/B 正式固件 panel+Chi50（各 ≥1 轮）＋恢复新固件 | A/B 同 session 完成；按 §5 判据判方向成立／kill |
| 6 | 报告＋commit+push＋issue #4 留言，停步汇报 | 报告含 RED／实施／A/B 数字／结论；推送后远端 diff 核对通过 |

- 冻结 oracle §3 全程不动；V 平滑连贯第一位；任何阶段出现安全事件
  （超调／限位／STOP 后输出不消／段 >40 s／日志中断）立即 `stop:1` 并停步汇报。
- 任一阶段门不过 → 回滚正式固件 `20bcb4ac…`，冒烟通过，停步汇报。

## 1. 输入与基线（各阶段共用）

- Spec（见上）；离线重算报告 commit `a077642` 与数值 JSON
  `docs/superpowers/measurements/2026-12-10-measurement-path-offline-recalc.json`。
- 补偿复核报告 commit `f6cf5b3`；补偿实施报告 commit `204e4c8`（本次 supersede）。
- 基线固件：正式 `20bcb4ac521a0bef0e3b8cd51ef666fc098029243e9f22be110c35cdae4d7d14`
  （bin `~/workspace/goals/elder-lifter-stm32-controller/hidden_files/start-stop-comp-2026-12-09/formal.bin`，
  烧录前核 SHA256）；板上现态：补偿 v3 `07e70193…`。
- 基线数字（冻结门 NO-GO 现状）：正式组 Chi50 上行 spread 均值 900 ms（701–1201）；
  逐轴均值 V −416／H −68／T +484 ms；残差 std 142.4 ms；
  V 启动延迟干净相 278–379 ms，多相超 300 ms 门。
- 轨迹坐标（AGENTS.md §3／验收 TDD 计划）：
  panel `(1878,6086,154)→(2042,0,224)→(3391,0,375)→(8022,0,375)→(13958,5403,261)`，
  Chi50 `(89,4594,128)→(88,26,128)→(863,23,336)→(4010,23,336)`，
  速度 50/50、stand 10。
- Relay 驱动：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/comp-recheck-2026-12-10/driver.py`
  （TCP 127.0.0.1:3335，`repeat` case）；主机计分 `tools/panel_score.py` 为准，板端 SCORE 参考。
  证据目录（本计划）：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/axis-offset-2026-12-10/`。

## 2. 阶段 1：RED（实施前须失败）

- **负责人**：实施者。
- **输出**：
  - 新测试 `tools/test_axis_offset_policy.py`（复用 `test_phase_policy.py` 的
    phase-block 抽取 harness；打印行加 `leadV` 与 `axisV/axisT`）。
  - RED 证据写入最终测量报告（阶段 6），含两部分：
    (a) 离线 RED：正式组 Chi50 上行 5 腿 spread 701–1201 ms 全超 500 ms 门、
    逐轴均值 |V| 416／|T| 484 ms 超 150 ms 目标 → FAIL；
    全局 trim 反例：panel 上行正式预测 399→1090 ms、 panel 下行正式 475→1288 ms
    → 全局方案否决、几何门必需；
    v3＋trim 双计预测约 926 ms → v3 必须移除、不能叠加。
    (b) Host RED：新测试在现行代码（v3 版）上运行失败
    （leadV 恒 0、无 trim、v3 函数仍在），贴失败输出。
- **门**：RED 测试失败输出已记录；离线 RED 数字已核对（以重算 JSON 为准）。
  RED 通过（即测试意外通过）→ 停步检查测试本身是否写错，不进实施。

## 3. 阶段 2：实施（最小改动）

- **负责人**：实施者。
- **输入**：spec §4、阶段 1 RED 测试、现行代码。
- **改动**（仅 `Core/Src/Actuator_Control.c`）：
  1. 删除 `ph_start_stop_comp_ms` 函数及其调用（v3 lead 补偿移除）。
  2. 删除 `CC_T_BREAK*` 定义与 `b1_axis_duty` 内 T 起步 duty 阶梯块（v3 移除）。
  3. 相位块内新增 `AXIS_TRIM_MS[3] = {-416, -68, +484}`、§4.1 几何门、
     §4.2 纯加性后处理（迭代之后、输出之前；off 不重算；extend 按 eff_lead 重算；
     clamp 沿用现行界）。
  4. PHASE `printf` 加 `leadV` 字段。
  5. `tools/test_start_stop_policy.py` 退役（规则 supersede，commit message 注明）；
     `tools/test_phase_policy.py` 的 chiUp50 期望值按实施后 harness 实测更新
     （leadH／vV；其余期望值不变作回归锁）。
- **验证**：
  - 新测试＋`test_phase_policy.py`＋其余相关 host 测试全过
    （`python3 -m unittest discover -s tools -p "test_*.py"` 或逐个跑，记录结果）。
  - 本地构建：Arm GNU 13.3.1（`~/workspace/toolchains/arm-gnu-13.3/bin`），
    `Debug/` 下 `make all`，手动 `arm-none-eabi-objcopy -O binary`，记 SHA256；
    bin 副本存证据目录（构建产物不入库）。
  - 构建警告：零新增警告（尤其 `-Werror` 未引用静态符号——v3 函数删除后
    须确认无残留引用）。
- **门**：host 测试全过；构建通过；SHA 已记录。任一不过 → 不烧录，停步排查。
- **回滚**：本阶段无板上改动；代码回滚即 `git checkout` 对应文件（commit 前）。

## 4. 阶段 3：烧录＋冒烟

- **负责人**：实施者。
- **前置检查**：Geek `homelink-6dec20` online；`device.health`／`relay.diag` 健康；
  板子已开机（3600 s 空闲自动关机——若已关机，须用户开机，实施者不代开）；
  TF 当前段可读（`log.rotate` 开新段备份，内容不拉）。
- **步骤**（AGENTS.md §6）：
  1. 烧录前读板上 flash 指纹，确认当前为 v3 固件 `07e70193…`（记录）。
  2. `swd.connect` → `stm32.flash_file`（新固件 bin，workspace 相对路径＋sha256）
     → 轮询 `stm32.flash_status` 至 stage=done（invoke 30 s 超时属正常，不重复烧录）
     → `swd.disconnect`。
  3. 复读 flash 指纹核对新固件；烧后首读全零瞬态属已知现象，复读确认。
  4. 冒烟：`seg:` 定向起步（V+/V-、H、T 各一），确认位置到位、输出归零、无 FAULT/WARN；
     复核已知异常是否重现（重启后首规划 V 堵转瞬态、PLAN REFUSED）。
  5. 两次独立 `serial.write` 重发 `debug:1` 与 `actuator_debug:1`（复位后标志清零）。
- **门**：stage=done；复读一致；冒烟通过。任一不过 → 恢复正式固件，冒烟，停步汇报。

## 5. 阶段 4：Preliminary 新固件 panel+Chi50

- **负责人**：实施者自测（只作冒烟＋方向信号，不作验收结论）。
- **任务**：relay 驱动 `repeat` case，panel 与 Chi50 各 ≥1 轮（50/50、stand 10）；
  每轮前 `relay.diag` 健康检查（session open、计数器全 0、零重启／panic／brownout、
  BM 缺口 ≤200 ms；异常即重跑该轮并注明）；每轮记 BMS（电压／电流／SOC）；
  TF 每轮 rotate 备份（内容不拉）。
- **记录**（每轮，主机 `panel_score.py`）：上／下行 spread、逐轴到达偏差、
  段 CV／jerk／pause、V 启动延迟、落点（停稳有效误差）、FAULT/WARN、
  PHASE 行 leadV/leadH/leadT（核对门生效：Chi 上行 leadV −416，panel leadV 0）、
  V 巡航速度、BMS。
- **门**：两轮完成、无安全事件、数据齐全。安全事件 → `stop:1`、回滚、停步汇报。

## 6. 阶段 5：同场 A/B 正式固件＋恢复新固件

- **负责人**：实施者。
- **任务**：
  1. 烧录正式固件 `20bcb4ac…`（`formal.bin`，核 SHA；stage=done；复读核对；冒烟）。
  2. 同 session 背靠背跑 panel＋Chi50 各 ≥1 轮（与阶段 4 同口径记录；BMS 每轮记，
     充电状态变化须在报告中分层注明）。
  3. 烧录恢复新固件（stage=done；复读核对；冒烟通过；板末态留新固件）。
- **判定**（spec §5 预注册）：
  - 方向成立：Chi50 上行新固件 spread ≤500 ms 且优于同场正式；
    且 panel 护栏未触发（panel 任一方向 spread 比正式差 ≤300 ms）。
  - Kill（任一成立）：安全事件；Chi50 上行新固件差于正式；panel 差 >300 ms；
    任一腿落点出容差；新固件独有的运动窗停顿或 CV／jerk 超门。
    Kill → 回滚正式固件、冒烟、停步汇报，不自行重试调参。
- **门**：A/B 完成、判定已作、板末态已冒烟确认。板末态以报告为准。

## 7. 阶段 6：报告＋commit+push＋issue，停步汇报

- **负责人**：实施者。
- **输出**：
  - 中文报告 `docs/superpowers/measurements/2026-12-10-axis-offset-alignment.md`
    （commit + push，issue #4 留言），含：RED（离线＋host）、实施改动清单、
    固件 SHA（新／正式）、逐轮数据表（阶段 4／5 全量：spread／逐轴偏差／CV／
    jerk／pause／V 延迟／落点／FAULT/WARN／BMS／PHASE lead）、A/B 对比表、
    判定结论（方向成立／kill）、限制与下一步建议。
  - 证据目录 `hidden_files/axis-offset-2026-12-10/`（captures／recon／score／
    driver.py／bin 副本 SHA 记录）。
  - spec＋plan＋测试＋报告 commit（Refs #4，message 写清改动内容、依据与 issue 引用；
    退役测试与 v3 移除须在 message 中注明）。
  - 推送后下载远端内容 diff 核对（AGENTS.md §7：只看 commit sha 或 size 不够）。
  - issue #4 留言同步进展。
- **收尾汇报**（停步，不自行进入下一步）：文件路径、commit、关键数字、
  是否建议继续（如下一步：多腿复核／Chi30-100／V 延迟门等，须用户拍板）。

## 8. 风险与缓解

| 风险 | 缓解 |
|---|---|
| 板子空闲超 3600 s 自动关机 | 每约 15 分钟发一次无害 UART 指令续期（AGENTS.md §9.8）；若已关机请用户开机 |
| 充电状态漂移污染 A/B | 同 session 背靠背跑；BMS 每轮记；跳变轮次注明不剔除 |
| T 双峰致单腿 spread 超门 | 单腿不作定论，看均值与多腿；报告须写明 |
| 烧录后首读全零瞬态 | 已知现象，复读确认，不重复烧录 |
| TF 段不可读 | 验收前确认当前段可读；以 relay 捕获判分，TF 只备份 |
| v3 移除后 Chi30/100 行为变化 | 本计划不跑 Chi30/100；panel+Chi50 preliminary 先行，异常即停 |

## 9. 可追溯性

- Spec：`docs/superpowers/specs/2026-12-10-axis-offset-alignment-spec.md`。
- 离线重算：`docs/superpowers/measurements/2026-12-10-measurement-path-offline-recalc.md`
  （commit `a077642`）。
- 补偿复核：`docs/superpowers/measurements/2026-12-10-compensation-recheck.md`
  （commit `f6cf5b3`）；补偿实施：`docs/superpowers/measurements/2026-12-09-start-stop-compensation.md`
  （commit `204e4c8`）。
- 本 plan 不改 AGENTS.md；各阶段启动按本计划执行，阶段门不过即停步汇报。
