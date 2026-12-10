# SI 单位优化 plan：分阶段实施、A/B 对照、可回滚（2026-12-10）

- **Refs**：#4
- **Spec**：`docs/superpowers/specs/2026-12-10-si-units-spec.md`
- **基线**：commit `0c54a5c`，
  基线记录 `docs/superpowers/measurements/2026-12-10-baseline-0c54a5c.md`。
- **原则**：每阶段逐阶段批准；每阶段先 RED、再实施、再验证；
  任一阶段 kill 即停步回滚，不进入下一阶段；带载、L4、final test 一律不跑；
  不改冻结 oracle、不改 trim 值（除非另批）。

## 0. 2026-12-10 修订：顺序重排——轮询诊断第一（Refs #4）

本次修订取代下文原阶段顺序。新顺序与原阶段的映射：

| 新阶段 | 内容 | 对应原阶段 | 状态 |
|---|---|---|---|
| 新阶段 1：轮询诊断（§0.1） | Step 0 离线 → Step 1 仪表化 → Step 2 A/B/A 反转 | 原阶段 4（轮询诊断）提为第一 | **本任务实施中** |
| 新阶段 2：T 读 2 寄存器＋字节数检查 | 须先有新阶段 1 的带时间戳基线；实验期间不改 | 原阶段 3 | 暂缓，待新阶段 1 完成 |
| 新阶段 3：SI 单位换算 | 控制层内部改用 mm／度 | 原阶段 1 | **暂缓** |
| 新阶段 4：角速度寄存器验证 | 只记 log-only 候选，不立验证实验 | 原阶段 2 | **暂缓** |

下文原阶段 0–5 正文保留作参考（原阶段 0 基线冻结已完成；原阶段 5 A/B 对照方法
并入新阶段 1 的 Step 2）；与本节冲突处以本节为准。Spec 修订见
`docs/superpowers/specs/2026-12-10-si-units-spec.md` §0
（Perplexity 线程 https://www.perplexity.ai/session/5493fff8-881a-4ef3-b894-7ffb4518cb1a，
第 1 轮后有配额横幅，第 2／3 轮模型无法核实，结论须实测验证）。

### 0.1 新阶段 1：轮询诊断（Step 0 → Step 1 → Step 2）

- **Step 0 离线（已完成）**：脚本 `tools/poll_order_step0_recalc.py`，输出
  `docs/superpowers/measurements/2026-12-10-poll-order-step0.json`。
  trim 腿扣偏移后残差 std 42.1 ms（n=4，含中断补充腿）、46.6 ms（n=3），
  不近离线 142 ms；正式复核腿残差 std 仅 1.9 ms。结论见 spec §0.2。
- **Step 1 仪表化（TEMP 诊断，测后可 revert）**：
  DWT CYCCNT µs 时间戳；每响应一条 POLL 行
  （`POLL,seq,ord,ax,req_us,resp_us,lat_us,age_us,raw,tick`）；
  `pollrev:1/0` 切换轮询顺序（默认正向 V→H→T）；
  T 仍读 1 个寄存器，BM 格式、控制决策、`Actuator_Control.c` 全部不动。
  TDD：先写 RED 测试 `tools/test_poll_diag_policy.py`（源码断言＋
  POLL/BM 合并分析器 fixture 测试），实施前须失败；再改代码；
  构建零新增警告，烧录后核 SHA，冒烟通过并注明 SHA。
  详细设计与负载见 spec §0.3。
- **Step 2 A/B/A 反转**：Chi50 上行，A1 正向 5 腿 → B 反向 5 腿 → A2 正向 5 腿，
  单一仪表化固件、运行中切换；relay 全查，TF 每轮 rotate 备份、不拉 TF；
  每腿记 BMS 电压，目标 51.6–52.5V。判据见 spec §0.4（预注册、实验前冻结）：
  预测变化量 Δ_pred ≈ −1400 ms；Pass 须 |Δ| ≥ 700 ms 且两 A 块一致 ≤100 ms；
  Fail |Δ| < 100 ms；Partial 100–300 ms；300–700 ms 记 partial-high，
  不判 pass，以 Step 1 时间戳辅助裁决。
- **输出**：中文报告
  `docs/superpowers/measurements/2026-12-10-poll-order-reversal.md`；
  commit＋push，远端下载 diff 核对，issue #4 留言。
- **Kill／停步**：通用护栏见 spec §0.4；任一成立即停步汇报，不继续下一块。
  板末态：实验结束板上留仪表化固件或回滚固件须经用户拍板，
  默认留仪表化固件并冒烟通过，报告中注明 SHA 与静止位置。

### 0.2 新阶段 2：T 读 2 寄存器（暂缓）

- **前置条件**：新阶段 1 完成且有带时间戳基线（Step 1/2 的 POLL＋BM 数据）；
  实验期间不改 T 读法（Step 2 的对照基线依赖读法不变）。
- 其余按原阶段 3（RED、实施、验证、Kill、报告 `2026-12-10-t-read-2regs.md`）。
  批准门不变：开始前须用户另行批准（Encoder.c 属 AGENTS.md §1 范围外）。

### 0.3 新阶段 3／4：SI 换算与角速度验证（暂缓）

- SI 单位换算（原阶段 1）：暂缓，不实施、不跑实验；RED 测试不写。
- 角速度寄存器验证（原阶段 2）：暂缓；只记为 log-only 候选——
  若将来仪表化固件要顺带记角速度寄存器，只作日志字段候选，接入控制另立 spec、另批。

## 阶段 0：基线冻结（本任务，已完成）

- **输入**：HEAD `0c54a5c`，`git status` 干净（2026-12-10 14:27 HKT 确认），
  板上新固件 `c65b1046…`。
- **输出**：基线记录（§基线记录）、本 spec、本 plan；commit＋push，
  远端下载 diff 核对，issue #4 留言。
- **负责人**：协调员（本任务）。
- **判据**：三文件齐全、commit 已 push 且远端一致、issue 已留言。
- **回滚**：不适用（只写文档，未改代码）。

## 阶段 1：SI 单位换算（范围内，可实施）

- **目标**：控制层内部改用标准单位（V/H mm 与 mm/s、T 度与度/s），
  换算系数单点常量；行为与基线逐数等价（spec §2）。
- **RED（先行，实施前须失败）**：新增 host 测试 `tools/test_si_units_policy.py`
  （复用现有 phase-block 抽取 harness）：
  - counts↔SI 往返：14733 counts ↔ 359.5 mm、6023 counts ↔ 147.0 mm、
    369 counts ↔ 32.44°，误差 <0.01（单位换算精度）；
  - 相位输出等价：同一输入（Chi50 上行、panel 上／下行、Chi 下行、small-step），
    换算后 lead、t_phase、速度、duty 在 counts 口径下与基线逐数一致
    （浮点取整误差 ≤1 count 或 ≤1 ms，须在 RED 报告中注明口径）；
  - 常量单点：全仓只一处定义 `MM_PER_COUNT`／`DEG_PER_COUNT`（grep 断言）。
  - RED 在实施前须失败（现行代码无换算函数、无 SI 增益）。
- **实施**：仅 `Core/Src/Actuator_Control.c`／`Core/Inc/Actuator_Control.h`
  （spec §2.2 清单）；驱动层、轨迹存储、TF log、panel_score 不动。
- **验证**：RED 测试实施后通过；全量 host 测试通过（基线全量 57 项，须全过，
  零新增编译警告）；报告 `docs/superpowers/measurements/2026-12-10-si-units-stage1.md`。
- **上板**：烧录后冒烟通过（注明 SHA）；再进阶段 5 的 A/B 对照
  （Chi50 上行 n≥3＋panel 护栏，与基线固件同场背靠背）。
- **Kill**：任一 host 测试失败；或上板后出现 spec §6.1 的 kill 条件。
  回滚到基线 commit `0c54a5c`（spec §7），停步汇报。

## 阶段 2：角速度寄存器验证（只读探测，须用户批准探测方案）

- **目标**：验证 0x0020–0x0021 角速度寄存器（单位／符号／噪声／静止零点／
  更新率／与位置的一致性），验证通过才允许另立 spec 接入控制（spec §3）。
- **批准门**：本阶段开始前，须用户批准探测方案（探测本身须发 Modbus 读命令，
  涉及 Encoder 读取路径，属 AGENTS.md §1 范围外改动——即使是 TEMP 诊断代码，
  也须先批后做）。未批之前只做探测方案文档，不动代码。
- **RED／验证设计**：探测方案须预注册 §3.2 六项的判定阈值（spec §3.3），
  并写明探测方法（TEMP 诊断代码、测后 revert；或不改固件的外部观测方法，
  若可行优先）；探测数据须与位置差分速度同段对照。
- **输出**：验证报告 `docs/superpowers/measurements/2026-12-10-angular-velocity-verify.md`，
  逐项数字结论；通过／不通过的明确判定。
- **Kill**：任一阈值不满足 → 只记录，不接入，不产生控制改动；不进入接入 spec。
  验证通过 → 接入另立 spec、另批，本 plan 不覆盖接入实施。

## 阶段 3：T 改读 2 个寄存器＋帧校验补字节数检查（须用户另行批准）

- **目标**：T 由读 1 个寄存器改为读 2 个寄存器；帧校验补期望 byte-count 检查
  （spec §4）。
- **批准门**：本阶段开始前须用户另行批准（Encoder.c 属 AGENTS.md §1 范围外）。
  未批之前只写 spec（已在 spec §4），不动代码、不跑实验。
- **RED（批准后，实施前须失败）**：新增／更新 host 测试：
  - T 读 2 寄存器：行程内读数与改前逐数一致（除越圈修正外）；
  - byte-count 注入测试：V/H 期望 4 字节、T 期望 4 字节，不符即整帧丢弃；
  - 越圈行为锁定：T 越过单圈边界时读数连续（host 模拟）。
  - RED 在实施前须失败（现行 T 命令为读 1 寄存器、无 byte-count 检查）。
- **实施**：仅 `Core/Src/Encoder.c`（spec §4.2 清单）；其余文件不动。
- **验证**：RED 测试实施后通过；L2 glitch 测试不劣化；全量 host 测试通过；
  报告 `docs/superpowers/measurements/2026-12-10-t-read-2regs.md`；
  上板后进阶段 5 的 A/B 对照。
- **Kill**：T 行程内读数与改前不一致；或出现 spec §6.3 的 kill 条件。
  回滚到基线 commit `0c54a5c`，停步汇报。

## 阶段 4：轮询延迟诊断（先离线，后插桩）

- **目标**：查清轮询约 250 ms/轴 vs 代码注释 66 ms 的原因（spec §5）。
- **4a 离线分析（本 spec 覆盖，不动代码）**：
  - 输入：已有 relay 捕获与 BM 时间戳（复核、对齐、起步延迟、停机滑行各轮）。
  - 方法：统计每轴实际更新间隔分布（中位／p90／最大）；对照 BMS 轮询、
    20 Hz 处理器超时（30 ms deadline）、链式下一请求时序，定位延迟环节
    （主循环处理／UART DMA／BMS 共用 USART2／超时重发／编码器自身响应）。
  - 输出：诊断报告 `docs/superpowers/measurements/2026-12-10-polling-diagnosis.md`，
    每轴更新间隔分布表＋延迟环节定位（有数字、有环节名），
    或明确判定离线无法定位、须插桩（附插桩方案）。
  - 判据：报告齐全即通过；诊断不清只记录，不据此改轮询结构。
- **4b 插桩测量（须另批）**：若 4a 判定须插桩，插桩方案另写、另批；
  TEMP 诊断代码测后 revert。本 plan 不覆盖 4b 的实施。
- **Kill**：无（诊断项不产生控制改动）。

## 阶段 5：A/B 对照验证（每批改动后各跑一次）

- **适用**：阶段 1、阶段 3 各一批改动后分别跑一次；阶段 2、阶段 4 不产生
  控制改动，不跑本阶段。
- **方法**：同场背靠背，relay 全查，TF 每轮 rotate 备份、不拉 TF；
  每轮记 BMS（电压／电流／SOC）；新固件 vs 基线固件（`0c54a5c`，`c65b1046…`）
  ——阶段 3 的对照基线仍为 `0c54a5c`（T 读数改动前的状态），
  若阶段 1 已合入，则对照为“阶段 1 后固件”与“阶段 1 前固件”的差分，
  须在报告中注明对照基线。
- **矩阵**：Chi50 上行 n≥3／固件；panel 上／下行各 1 轮／固件作护栏。
  带载、L4、final test 不跑。
- **计分**：主机 `tools/panel_score.py` 为准；板端 SCORE 只作参考。
  逐轮报告：spread、逐轴到达偏差、V 延迟、落点、CV/jerk、停顿、FAULT/WARN、
  BMS、PHASE 行 lead（核对门生效）。
- **判据**：spec §6 对应小节（阶段 1 用 §6.1，阶段 3 用 §6.3，通用护栏 §6.5）。
  任一 kill 条件成立即停步回滚（spec §7），不进入下一阶段。
- **输出**：对照报告
  `docs/superpowers/measurements/2026-12-10-si-units-ab-<stage>.md`；
  commit＋push，远端下载 diff 核对，issue #4 留言。

## 阶段 6：汇报决策（每批改动后）

- **输出**：向用户汇报该批结果（数字、结论、是否继续下一阶段），停步等拍板。
- **不自行进入下一阶段**：阶段 1 完成后等用户拍板再进阶段 2 的批准申请；
  阶段 2 验证通过后接入另立 spec；阶段 3 须用户另批；阶段 4b 须另批。
- **板末态**：每批实验结束，板上留新固件或回滚固件须经用户拍板，
  默认留新固件并冒烟通过（同复核的收尾做法），报告中注明 SHA 与静止位置。

## 回滚步骤（任一阶段 kill 时执行）

1. 停步汇报 kill 原因与数据（不停步、不自行重跑）。
2. 用户拍板回滚目标（默认：基线 commit `0c54a5c`，固件 `c65b1046…`；
   备选：正式固件 `20bcb4ac…`，`formal.bin`）。
3. `git checkout <目标 commit>` 重建（`Debug/` 下 `make all`＋手动 objcopy，
   记录 SHA256）或取对应 bin；烧录前核 SHA256。
4. 烧录（Geek `swd.connect` → `stm32.flash_file` 带 sha256 →
   `stm32.flash_status` stage=done 确认 → `swd.disconnect`）。
5. 冒烟通过（`seg:` 1 attempt，终点误差、输出 0、无 FAULT/WARN），注明 SHA 与静止位置。
6. 回滚报告写入对照报告附录，commit＋push，远端核对，issue #4 留言。

## 风险与限制

- SI 单位换算是行为等价重构，但浮点取整可能引入 ≤1 count／≤1 ms 的抖动；
  RED 须锁定该口径，不得以取整抖动冒充行为改变。
- 角速度寄存器验证须发新 Modbus 读命令，探测方案本身须批；验证期间
  不得影响正常轮询时序，探测代码须为 TEMP、测后 revert。
- T 改读 2 寄存器会改变 Modbus 帧长与时序，轮询间隔可能微变；
  阶段 3 的 A/B 须同时报告每轴更新间隔，确认无退化。
- 供电漂移仍是混淆变量：A/B 须同场背靠背跑并记 BMS，否则固件间比较不可信。
- V 启动延迟门（Chi 上行 401–601 ms）不在本 plan 范围内；本 plan 不解决、
  不放宽该门。
