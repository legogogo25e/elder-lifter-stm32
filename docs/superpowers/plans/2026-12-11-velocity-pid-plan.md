# 速度环 PI plan：Stage 0 辨识 → H → T → V（2026-12-11）

- **Refs**：#4
- **Spec**：`docs/superpowers/specs/2026-12-11-velocity-pid-spec.md`
- **状态**：plan 待执行。**本次任务只写 spec + plan，到此停步；不进 RED 测试、不改固件、不烧录、不跑板上测试。**
- **状态（2026-12-11 16:05 HKT 修订，标准型推导）**：标准型等价性推导未通过诚实关口（spec §10），§2.2 的 H 步进表（从 Kp=1.0 起步）**暂停未写**，待用户裁决 spec §10.4 三个选项后重写；本次任务停在 spec 阶段，未改固件、未烧录、未跑板上测试。
- **前置依据**：同 spec（review commit `9566bdd`；漂移诊断 commit `2a106a9`；Perplexity 3 轮 review 会话 https://www.perplexity.ai/session/06ade028-6ebe-4c9a-bbf5-852660a17f53 结论摘要由父级转述；Perplexity 第二次 3 轮 review 会话 https://www.perplexity.ai/session/31cf864e-5a1b-4274-95de-fb1777be5c45，核对报告见 `docs/superpowers/measurements/2026-12-11-velocity-pid-perplexity-review-2.md`；冻结验收 `AGENTS.md` §3）。
- **用户已拍板方向**：速度环 PI 才是正途；电压前馈不能代替 PID；不要再绕开 PID。
- **用户关键澄清（2026-12-11 13:16，修订版新增）**：电压前馈缩放**主要是用作启动延迟的补偿**，整体运行时有速度环。分工一句话：**起步靠前馈补电压差，巡航靠速度 PI 保速度，两者不得互相替代。** 详见 spec §2.5（起步窗口定义、退出条件、防双重补偿）；本 plan 凡与此分工不一致的旧表述均以 spec §2.5 为准，修订处见 §1.1（0-2、0-3）、§2.1 第 4 项。
- **用户约束（2026-12-11 13:20，修订版新增）**：**当前电池电压不能调，只能先一直记录数据，做电压前馈的数据收集。** Stage 0 全部改为被动数据收集：不调电压、不深放电池、不做充放电操作、不做同日交错低压 vs 高压对照、不做 V 电压扫描。详见 spec §5.1 与本 plan §1 修订版；凡要求主动调电压的旧表述（0-2／0-3 的分电压两组、0-5 的同日交错、§1.2“先确认，再放电”）均作废。
- **用户拍板（2026-12-11 14:17，调参决定）**：**Kp 不强制为 1.0；Ki 从 0 起步。** Kp 无统一定值，起步值待 Stage 0 实测 τm、K 后按量程比例法（期望初始修正量／典型最大误差，量级约 0.05，安全起步可再对折）或 IMC 定；调参顺序为先调 Kp（从 0 起步小步上调至响应合适）再引入 Ki 消除稳态误差；Kd 不用。该决定与已落地的固件一致：当前板上固件 `Kp_v=Ki_v=0.0`（commit `8a7a339`），无需改动。详见 spec §2.6、§4 与本 plan §2.2。

## 0. 总则

- **顺序铁律**：Stage 0 → Stage 1 → Stage 2 → Stage 3，**不许跳阶段**；V 轴永远最后动；任何阶段都不许动 trim 数值、门限、规划器、终端逻辑。
- **TDD 流程（`AGENTS.md` §2）**：每阶段先写／跑失败的验收（RED），再改固件使其通过（GREEN），最后才重构；重构后复测同一矩阵。每批测试、每次固件改动、每个关键决策点后向用户汇报；调试无结论时也要先报中间状态与卡点。实施者自测通过不等于验收通过；未跑独立验收前，禁止宣称 green／通过／已修复。
- **每阶段出口**：该阶段 preliminary A/B 完成 → 汇报 → **用户拍板才进入下一阶段**。任一 kill 条件触发即停、回滚、汇报，不自行进入下一阶段。
- **代码范围（`AGENTS.md` §1）**：运动控制只改 `Core/Src/Actuator_Control.c`／`Core/Inc/Actuator_Control.h`；`Debug_Serial.c` 仅限已授权的 UART 动作触发扩展；其他代码（Motor、Encoder、Lifter_Task、Panel、BMS）视为约束，不动。**例外申请**：BMS float 电压取值（spec §3）须用户单独批准，批之前 Stage 1 的 H 轴速度 PI 可先行（H 缩放先关闭，不依赖电压前馈）。
- **证据口径（`AGENTS.md` §10）**：日常调校与中间验收全部用中继数据；TF log 保持开启作备份链，每轮 `log.rotate` 开新段、不拉 TF 全量（全量拉取前先问用户）；每轮做中继健康检查（会话开着、计数器全 0、零重启／panic／brownout、捕获内 BM 缺口 ≤200 ms），任一异常停步汇报。
- **板上对照固件**：debugpwr `9e339bad8cdbcbc0c5456687b11723e5bda27c4d79b9dee2ed6725bdc1a3249f`（99,240 B，HEAD `acc28b0`，含 trim＋M1+M3 门控＋`pwr:`）；每阶段试验固件烧录前保留 bin 副本与 SHA256，kill 即回滚到 debugpwr。
- **关机**：用户说“关机”一律用 debug 串口 `pwr:`（`AGENTS.md` §11），不得只关 relay 会话、不得只等自动关机。

## 1. Stage 0：辨识（不改控制，先测）

**目标**：拿到整定必需的 `τm`、`K`、死区／breakaway、延迟与速度估计噪声；**被动收集**电压前馈所需的数据集（巡航 `K(V)` 与 breakaway duty—电压关系）。**本阶段不改任何控制代码**，只做测量（`seg:` 单轴阶跃＋日常运行记录）。

**用户约束（2026-12-11 13:20）**：**当前电池电压不能调，只能先一直记录数据，做电压前馈的数据收集。** 不调电压、不深放电池、不做充放电操作、不做同日交错低压 vs 高压对照、不做 V 电压扫描。原 plan 中要求主动调电压的实验（0-2／0-3 的分电压两组、0-5 的同日交错 44 V vs 52 V、§1.2“先确认，再放电”）**全部作废**，改为本节的被动收集。

### 1.1 辨识实验

| 序号 | 实验 | 方法 | 产出 |
|---|---|---|---|
| 0-1 | 单轴恒定 duty 阶跃 | 每轴单独 `seg:` 恒定占空比阶跃（取巡航附近 2–3 档 duty），记录速度上升曲线（门控位置差分），拟合一阶模型 `v = K·(duty − duty0)`、机械时间常数 `τm` | 每轴 `τm`、`K`、`duty0`；**`τm` 是全部参数的前提缺口** |
| 0-2 | 速度—电压规律（巡航段，速度 PI 用）【被动收集】 | **不调电压**：0-1 与后续各阶段的 panel／Chi50 运行在电池自然充放电过程中持续记录，按自然出现的电压分档（1 V 一档，44–53 V），拟合巡航 `K(V)`；同时记录 BMS 电压（float 取值，见 spec §3，若未批准则用 `bms.voltage` 打印值并注明精度） | 巡航 `K(V)` 曲线；**不作为前馈缩放的依据**——前馈只在起步窗口内生效，其依据见 0-3 |
| 0-3 | breakaway／死区（起步段，前馈用）【被动收集】 | 单轴由 0 逐步加 duty，记录持续运动的最小占空比（与 2026-12-04 空载标定 VER 10／HOR 15／TILT 20 对照，带载门槛未测、不测）；**不分电压做两组交错**：在日常运行与自然充放电过程中按自然出现的电压分档记录，得到 breakaway duty—电压关系 | 每轴死区／breakaway duty；a4 起步下限的核对依据；**电压前馈缩放系数（起步窗口内）的方向与量级依据**——若实测方向与 `Vnom/Vbat` 相反（电压低→breakaway duty 不升反降），缩放公式即错，停步复核 |
| 0-4 | 延迟与速度估计噪声 | 静止段＋巡航段 `v_est` 标准差；记录编码器每轴更新间隔（约 250 ms）、BM 100 ms 量子、控制 10 Hz 下的速度估计刷新率；阶跃响应中指令到速度开始上升的滞后 θ（MO 的 TΣ 输入） | 速度估计噪声水平（定积分冻结死区：V／H 约 5、T 约 8 counts/s 的核对依据）；T 轴差分窗口长度；θ（纯滞后／等效滞后） |
| 0-5 | 电压前馈数据集被动收集（取代旧 0-5 电压对照确认实验） | **不做同日交错 44 V vs 52 V、不做 V 电压扫描、不做充放电操作**：利用 Stage 0 辨识、后续各阶段 preliminary A/B 与日常运行，在电池自然充放电过程中持续记录数据；每腿记录字段、记录位置、覆盖目标与够用标准见 spec §5.1（每电压档、每轴、每方向 n≥3；覆盖 44–53 V；拟合残差 RMSE < 均值 10% 且方向与 `Vnom/Vbat` 一致；同档散布 std < 档间电压效应的 1/2） | 电压前馈数据集（CSV，见 spec §5.1）；巡航 `K(V)` 与 breakaway duty—电压关系两条拟合曲线；**数据未够之前 Stage 1 电压前馈不得启动** |

### 1.2 安全门（不调压、不放电）

- **电压不能调**：不做任何充放电操作，不为降压而跑轨迹耗电，不深放电池；44 V 近电池低端，只记录自然出现的低电压，不主动追求低电压档。
- T 轴单轴阶跃注意安全最大 80 counts/s，不随速度档缩放；阶跃 duty 不得使 T 超速。

### 1.3 产出与参数重算

- 产出测量报告（`docs/superpowers/measurements/2026-12-11-velocity-pid-stage0-identification.md`），含逐轴 `τm`、`K(V)`、死区、噪声表。
- 按实测 `τm` 与 `θ` 重算 spec §4 参数：MO 公式 `Kp_v = τm/(2·K·TΣ)`（TΣ 为实测等效小时间常数和，含 θ；旧系数 2.5 对应 TΣ=0.2 s，与实测滞后 0.3–0.5 s 矛盾，已作废；TΣ≈0.4–0.6 s 时 `Kp_v ≈ 0.8–1.25·τm/K`；来源 Cvejn 2016）；起步值按 IMC 保守起步 `Kp_v = 0`、`Ki_v = 0.25/K`。**重算后的参数仍是 RED 起点，不是已验证值。**

### 1.4 Kill 条件（任一成立即停）

- `τm` 无法辨识（速度曲线非一阶／噪声淹没信号）→ 停，复核辨识方法，不进 Stage 1。
- 电压前馈数据集未达 spec §5.1 够用标准 → **Stage 1 电压前馈不得启动**（H 轴速度 PI 不依赖该数据集，可先行）；继续被动收集、停步汇报，不自行启动前馈。
- 被动收集覆盖完成后拟合仍不成立（残差超门或方向与 `Vnom/Vbat` 相反）→ 触发源结论推翻，停，汇报用户复议。
- 辨识中出现 V 平滑恶化（CV >0.15、jerk >950、停顿 >0、V 启动延迟 >500 ms）→ 停（辨识实验本身不应改控制，若恶化说明实验方法有问题）。

## 2. Stage 1：速度 PI，H 轴先行

**为什么 H 先行**：H 是最晚轴、漂移主角；H 的外环等效增益已高达 1.10 /s，叠加内环后分离不足、抖振风险最高——先在风险最高的轴上验证速度环本身，V 轴（平滑第一位）最后动。

### 2.1 改动清单（只动 `b1_axis_duty` 相关，`Actuator_Control.c`／`.h`）

1. 新写速度 PI 函数与逐轴状态（新函数、新状态；**不得复活** `PositionPID`／`IncrementalPID`／`UpdateActuator`，spec §2.4；实施时旧死代码删除或明确标注废弃）。
2. H 轴：加速度 PI（参数为 Stage 0 重算值）＋该轴位置 P 迁移到速度指令域（数值等效，`Kp_pos = 1.10 /s`，`Δv_max = ±200 counts/s`）；V／T 轴不动。
3. 速度估计：门控位置固定窗口差分扩展到 T（H 沿用 `cc_h_vel` 结构）；仅 `gl_accepted` 新鲜样本参与，`gl_age > 0` 时保持上一值；单 tick 差分 `b1_vel` 禁止进入速度环；**不叠加 EWMA／二阶滤波**（spec §0）。
4. 电压前馈缩放随同进入（**仅起步窗口内**，spec §2.5）：V／T 开、**H 关**（spec §6.2，H 电压免疫机制未明）；缩放钳制 0.85–1.20，作用于起步窗口内的 duty_ff 与 a4 起步下限；窗口退出后缩放恒为 1.0，巡航段不参与。速度 PI 在起步窗口内冻结（输出 0、积分器冻结），窗口退出时从 0 起步；单测须覆盖：起步窗口内 PI 输出恒为 0、窗口退出后缩放恒为 1.0、同一电压下开关前馈巡航速度不变。**前置条件**：BMS float 电压取值（spec §3）须用户单独批准；未批准则缩放冻结为 1.0，只做速度 PI。**变量管理**：`voltage_scale` 已实现为可调变量（默认值 1.0、范围 0.85–1.20，见 spec §2.6 变量表；实现见 `tools/test_voltage_scale.py` 与测量报告 `docs/superpowers/measurements/2026-12-11-voltage-scale-variable.md`）；**`Kp_v`／`Ki_v` 已于 2026-12-11 落地为可调变量（共用一对，默认值 0.0、setter 钳制 0–0.5，命令 `kpv:`／`kiv:`／`kpv?`／`kiv?`／`pid:1`；实现见 `tools/test_velocity_pi_gains.py` 与测量报告 `docs/superpowers/measurements/2026-12-11-velocity-pi-gains-zero.md`，固件 `1a90d9ed…`）**；后续 PID 各变量同样以变量表形式管理，调参只改变量值、不改公式。**已决定（2026-12-11 Stage 1）：分轴使能、不拆分增益**——`pi_en_mask` 默认 2（H 开、V／T 关），命令 `pien:<mask>`／`pien?`／`pid:1`（spec §2.6 变量表；实现见 `tools/test_velocity_pi_enable.py`，固件 `7a95c667…`）。**整定记录**：Kp=0 确认 → Kp=0.004，因 Chi50 重跑腿 V 延迟 601 ms／jerk 1427 触发 kill 而停步；未上 0.008，未引入 Ki；H 未见收敛收益。详见 `docs/superpowers/measurements/2026-12-11-velocity-pid-stage1-h-axis.md`。
5. 抗饱和：条件积分＋积分项硬钳制 ±5 duty（spec §2.2）；终端 cap／cut 激活时冻结积分器；duty 饱和、堵转／redrive、`gl_age > 0`、a4 起步窗、反转窗内全部冻结；误差反向时清零；\|e_v\| < 5 counts/s（H）时停积。
6. 输出钳制：速度 PI 输出钳制 H ±10 duty（沿用现有修正权限）；终端 cap／cut／coast／redrive 保持最下游、只减不加，不动。

### 2.2 整定方法（模型辨识 → MO 重算 → 离线 RED → 上板 A/B）

0. **0.0 基线先行（2026-12-11 新增）**：任何非零增益上板前，先以 `Kp_v = Ki_v = 0.0` 采集纯前馈基准数据（panel＋Chi50 preliminary 各 n=1 起步，行为须与对照固件同级、无恶化）。**`Kp_v = 1.0` 不是中性值、不是小增益起步**：原始单位制下 K 约 13–16 counts/s 每 duty、模值最优 `Kp_v` 约 0.05，1.0 约为最优值的 20 倍（见 spec §2.6 落地注）；只有归一化误差公式下 1.0 才算小起始值，本 spec 不用该公式。整定一律从 0.0 起步，不得以 1.0 作为“PI 已开但影响很小”的起点。**2026-12-11 用户拍板（调参决定）**：**Kp 不强制为 1.0**——Kp 无统一定值，起步值待 Stage 0 实测 τm、K 后按量程比例法（期望初始修正量／典型最大误差，量级约 0.05，安全起步可再对折）或 IMC 定；**Ki 从 0 起步**；调参顺序先调 Kp 再引入 Ki；Kd 不用。

1. **MO 重算（解析初值）**：起步值 `Kp_v = 0`、`Ki_v = 0.25/K`（IMC 保守起步）；Stage 0 实测 `τm` 与 `θ` 后按 MO 公式 `Kp_v = τm/(2·K·TΣ)` 重算（来源 Cvejn 2016；旧 `ωc = 2.5 rad/s`／系数 2.5 已作废，见 spec §4）。**`Ki_v = 0.25/K` 是 Kp 调好后首次引入 Ki 的候选值，不是初值——Ki 初值为 0.0。**
2. **离线 RED**：用已录 BM 数据重放新控制律（`tools/replay_*.py` 模式），先验抖振与落点；**RED 须覆盖终端场景**（cut／coast／redrive）：任一终端场景行为改变即停，不上板。
3. **上板整定**：同 session 交错跑序，先 `Kp` 后 `Ki`，单参数步进（每次只动一个参数，步进为当前值 ×0.5／×2 档）；每步 n=1 筛选（panel＋Chi50 各 1 腿），监视 duty 标准差（抖振信号）与 V 平滑；单步通过后再 n=3 确认。**`Kd` 不用**（4 Hz 量化信号微分放大噪声，spec §2.3）。**MO 公式（Cvejn 2016）只给重算起点，全部参数仍须上机整定；整定中任何 V 平滑恶化即停、回滚。**

### 2.3 验收矩阵（preliminary A/B，非 final test）

- **对照**：panel＋Chi50 同场 A/B，速度 PI 固件 vs 现行 debugpwr `9e339bad…`，各 n=3，同 session 交错跑序（正式→试验→正式→试验）。
- **主端点**：Chi50 上行 spread 合并中位；**附**：V 启动延迟、CV、jerk、停顿、落点（V±100／H±30／T±20）、毛刺（1671 单样本毛刺计数）。
- **首要验收指标（H 轴）**：H 巡航速度是否向规划速度收敛——不收敛即停（H 电压免疫机制未明，速度环可能无 authority）。
- **判定**：主端点合并中位改善 ≥100 ms 且 V 平滑无恶化且落点全入容差 → 该阶段通过，可报用户拍板下一阶段；否则按 §2.4 处理。

### 2.4 Kill 条件（任一成立即停，回滚到 debugpwr，汇报）

- **V 平滑第一位**：V CV >0.15、jerk >950、停顿 >0、V 启动延迟 >500 ms 的腿数较对照增加——任一成立即停。
- duty 标准差较对照增大超 50%（抖振）即停。
- 落点出容差（任一轴）即停。
- 主端点合并中位改善 <100 ms 即停（速度环无收益，不继续调参硬凑）。
- H 巡航速度未向规划速度收敛即停。
- 离线 RED 显示任一终端场景（cut／coast／redrive）行为改变即停（不上板）。
- 仅开前馈（PI 关闭）即达标、而开 PI 无增益 → 判为结论异常、停步复核，**不判通过**（spec §1.1）。

## 3. Stage 2：速度 PI 扩展到 T

- 改动：T 轴同 Stage 1（速度 PI＋位置 P 迁到速度指令域，`Kp_pos = 0.07 /s`，`Δv_max = ±20 counts/s`）；速度估计窗口更长（Stage 0 定）；积分冻结死区 \|e_v\| < 8 counts/s；输出钳制 ±10 duty、积分钳制 ±5 duty。
- 整定：同 §2.2（MO 重算 → 离线 RED → 上板 A/B，单参数步进）。
- 验收：同 §2.3 矩阵（panel＋Chi50 各 n=3，同场 A/B vs debugpwr）。
- Kill：同 §2.4，另加 **T 堵转／redrive 次数较对照增加即停**（T 静摩擦大、起步双峰，环只在运动后起作用，redrive 增加说明环在终端附近帮倒忙）。

## 4. Stage 3：速度 PI 扩展到 V（最后动）

- 改动：V 轴同 Stage 1（速度 PI＋位置 P 迁到速度指令域，`Kp_pos = 0.20 /s`，`Δv_max = ±150 counts/s`）；积分冻结死区 \|e_v\| < 5 counts/s；**输出钳制 ±6 duty 不动**（V 权限最小，速度环抖动直接打在 V 平滑门上）。
- 整定：同 §2.2；V 轴整定步进更保守（Kp 初值 ×0.5 起步，确认无抖振再向解析值靠）。
- 验收：同 §2.3 矩阵（panel＋Chi50 各 n=3，同场 A/B vs debugpwr）。
- Kill：同 §2.4，另加 **V CV 或 jerk 恶化超 20% 即停**（V 轴风险最高）。

## 5. 三轴全上后的收尾判定

- 三阶段全部通过后，跑一次 panel＋Chi50 各 n=3 的三轴全 PI 固件 vs debugpwr 同场 A/B（主端点 Chi50 上行 spread 合并中位＋V 平滑＋落点＋毛刺），汇总报告后报用户拍板：是否进入 L4／final test（均须用户另行批准，§7）。
- 诚实预期（spec §6）：spread 可能落在 450–650 ms，**不保证过 500 ms 门**；**450–650 ms 与过门概率约 50% 均为合理但未证实的估计、非预测**，缺机上 A/B 实测；若三轴全 PI 后 spread 仍超门，停步汇报、由用户裁决下一步（不得自行放宽 spread 门、不得自行加 CCC、不得自行启动带载测试）。
- **第三次 Perplexity review 核对批注（2026-12-11，报告 §2.5／§2.10）：** 12 腿／臂不是已建立的样本量——样本量公式 n≈15.7σ²/δ² 本身证实（两独立组均值比较、σ 已知），但 σ=δ=250 时应为约 16 腿／臂；中位数门＋kill 规则的判定须另行设计样本量，不可直接套用。ABAB 试验须报告每段中位数、段间趋势与尾部指标（超门腿数、占比、最大值），中位数通过不得掩盖尾部恶化。

## 6. 报告要求（每阶段）

- 中文报告；含每次运行的数据列表（锚点误差表、统计表、门结果明细），不得只有总结。
- 每个数字可追溯：TF log 段号与文件名（备份链）、运行时间窗、固件 SHA256、判分口径；无 log 证据的数字禁止写入；未逐段解析的项目明确标注抽查或未测。
- 对比报告须并列两边的数据表与口径差异；须写明抽查定全查及理由（`AGENTS.md` §5、§9.8）。
- 每阶段报告须含：参数重算表（Stage 0 实测 `τm` → `Kp_v`／`Ki_v`）、整定步进记录、kill 条件逐项判定、回滚点（bin＋SHA）。

## 7. 不做清单（本 plan 范围外，须用户另行批准或另立项）

- 带载测试（空载先行；带载须用户另行批准——带载门槛未测、负载变化是速度环的第二类任务，但须先在空载上证明环本身有效）
- L4 全矩阵（n=20 关键 cell）、final test（TF 主链按 §3 冻结 oracle 重跑）
- 复活死代码 PID、dither、放宽 spread 门、动 trim／门限／规划器／终端逻辑
- 交叉耦合控制 CCC（残差若仍以轴间到达差为主，另立项考虑；*Appl. Sci.* 2025, 15, 1915 不得作为本系统交叉耦合的支持证据，见 spec §8）
- 引用口径：HTWG 2019 级联环笔记、Enrique del Sol 2017、Scribd 2025 三处引用无法核实，本 spec／plan 不引用，不得再引入
- 100% 速度档治 spread（已否决）

## 8. 回滚与停步点

- 每阶段保留试验固件 bin 副本与 SHA256；kill 即回滚到 debugpwr `9e339bad…` 并在报告中注明。
- **本次任务的停步点**：写完 spec＋plan、commit、push、远端 diff 核对、issue #4 留言后即停步汇报；不进 RED、不改固件、不烧录、不跑板上测试。Stage 0 的启动须用户在收到本 plan 后另行拍板（尤其 BMS float 电压取值的单独批准，spec §3）。

## 9. 并联型 H 轴整定 ladder（2026-12-11，用户拍板后新增）

工作形式定案见 spec §12：并联型为工作形式，标准型保留可切换。Stage 1 整定按以下 ladder 执行（预注册，判据与 kill 规则见 spec §12，不重复）：

1. **Kp-1 档**：Kp_v 0.008、Ki_v=0，A 臂 Kp_v=0.004 对照，panel＋Chi50 ABAB 交错（4 批 16 腿）。过门（无 kill、落点全入容差）才进下一档；该档结果先记录再继续。
2. **Kp-2 档**：Kp_v 0.016、Ki_v=0，A 臂 Kp_v=0.008 对照，同跑序。
3. **Ki-1 档**：最高过门 Kp 上引入 Ki_v=0.012，A 臂同 Kp、Ki_v=0 对照，同跑序。
4. 每批核中继健康（session 开、dropped／queue 计数、BM 缺口 ≤200 ms、0 重启／panic）；异常停步汇报，不自行拉 TF 全量。逐腿 CSV 存本轮证据目录，不覆盖 stage0／stage1／两形式对比的 CSV。
5. 交付中文报告（每档每次运行数据列表、log／TF 段／固件 SHA 引用、抽查或全查声明、未测项），commit＋push＋远端逐字节 diff 核对＋issue #4 留言；完成后停步汇报等裁决，不自行进 Stage 2（T）／Stage 3（V）。

### 9.1 Kp-1 停步后续跑（2026-12-11 17:00 HKT，用户批准）

Kp-1 因 B2 批 chi home 段 TERMINAL WARN 停步后，用户批准续跑 Kp-2（Kp_v=0.016，A=0.008）→ Ki-1（最高过门 Kp 上 Ki_v=0.012，A=同 Kp Ki_v=0），判据与跑序照 spec §12，home 段 WARN 口径照 spec §12.1（记录并继续；计分段 WARN／FAULT／V 平滑恶化／落点超容差仍停）。Kp-2 触发 kill 则不引入 Ki、停步汇报。交付中文报告（每批每腿数据、log／TF 段／固件 SHA、抽查或全查声明、未测项），commit＋push＋远端逐字节 diff 核对＋issue #4 留言；完成后板置中性回读确认、停步汇报等裁决，不自行进 Stage 2（T）／Stage 3（V）。

## 10. 转 V 轴 PI 执行（2026-12-11，用户批准；预注册见 spec §13）

1. **V-Kp-1 档**：`piform:0`、`pien:1`（bit0=V，仅 V 使能，H／T 关）；A 臂 Kp_v=0／Ki_v=0，B 臂 Kp_v=0.0014（MO 下限）／Ki_v=0；panel＋Chi50 ABABAB 交错 6 批（每臂 12 计分腿、Chi50 上行每臂 3 腿中位对 500 ms 门）。逐命令验回显、逐腿记电压（BMS 缺失标未测）、每批核中继健康（运动段 BM 缺口 >200 ms 整批重跑）。
2. **V-Kp-2 档（条件步进）**：V-Kp-1 无 kill／计分段 WARN／FAULT、落点全入容差且 B 臂 Chi50 上行中位不劣于 A 臂 +100 ms，才上调 Kp_v=0.0028（A=0.0014 对照，Ki_v=0），同跑序 6 批；否则不步进、停步汇报或结案说明。
3. **V-Ki-1 档（条件引入）**：最高一档 Kp 对比完成且无 kill、落点全入容差、V 平滑全过门（Kp 先稳），才引入 Ki_v=0.0074（≈0.25/K_V；A=同 Kp Ki_v=0 对照），同跑序 6 批；Kp 档 kill／V 平滑恶化则不引入 Ki。
4. **kill／尾事件**：照 spec §13.3——V 平滑任一恶化、计分段 WARN／FAULT、落点超容差即停；home 段 WARN 记录并继续（spec §12.1）；V 起步粘滞尾事件（延迟 >500 ms 起步相）单独计数、不混进 PI 效果判定，但仍停步汇报。逐腿检查三轴停稳时间齐全，缺失腿 spread 标 INCONCLUSIVE 不采信。
5. **离线 H 分析**：用 ladder／resume 两轮捕获做 H 巡航收敛分析（spec §13.5），不跑板，结论结案 H 线。
6. **不变项与收尾**：权限帽 V ±6、积分器钳制 ±5、slew 1 duty/tick、起步窗冻结、`voltage_scale=1.0`、T PI 关、不改固件代码（必须改的 bug 先停步汇报）、不跑 L4／final test／带载、不关机。收尾板置中性（增益 0、mask 回安全默认 2 并回读确认）、静止、输出 0、无 FAULT／WARN，记录坐标／电压／TF 段。交付中文报告（每档每腿数据、log／TF 段／固件 SHA、抽查或全查声明、未测项），commit＋push＋远端逐字节 diff 核对＋issue #4 留言；停步汇报等裁决。

## 11. Ki 加样本续测执行（2026-12-11，用户批准；预注册见 spec §14）

1. **配置**：`piform:0`、`pien:1`（仅 V，H／T 关）、`voltage_scale=1.0` 冻结；A 臂 Kp_v=0.0028／Ki_v=0，B 臂 Kp_v=0.0028／Ki_v=0.0074，只差 Ki 隔离效应。固件代码不改（增益／mask 均为 RAM 命令）；发现必须改代码停步汇报。
2. **跑序**：panel＋Chi50 ABAB 交错共 12 批（A1 B1 … A6 B6），每批 panel 上／下＋Chi50 上／下 4 计分腿，每臂 Chi50 上行 6 腿（主判据）、panel 同步记录为次判据。逐命令验回显、逐腿记电压（BMS 缺失批标未测）、每批核中继健康（运动段 BM 缺口 >200 ms／缺 BM 超 1%／缺 SCORE 行整批重跑），TF rotate 备份、不拉 TF 全量；每批完成后留中文进度记录（运行数据与 log 引用），不静默连跑。
3. **判据**：主判据 Chi50 上行 spread 中位对 500 ms 门，附每臂全腿分布与巡航速度差；判清须中位过门且分布支持，中位未过门判无；写清证据强度与剩余散布，不宣称单批信号，巡航差与 spread 差分开报告（spec §14.3）。
4. **kill／尾事件**：照 spec §14.4——V 延迟 ≤500 ms、停顿 0、CV ≤0.15、jerk ≤950 任一恶化即停，计分段 WARN／FAULT 即停，home 段 WARN 记录并继续，落点超容差停步；V 起步粘滞尾事件单独计数但仍停步汇报。逐腿检查三轴停稳时间齐全，缺失腿 spread 标 INCONCLUSIVE 并补跑至主判据每臂 ≥6 有效腿。
5. **不变项与收尾**：权限帽 V ±6、积分器钳制 ±5、slew 1 duty/tick、起步窗冻结、T/H PI 关、不跑 L4／final test／带载、不关机。收尾板置中性回读确认（Kp_v=Ki_v=0、mask 回 2、voltage_scale=1.0）、静止、输出 0、无 FAULT／WARN，记录坐标／电压／TF 段。交付中文报告（每批每腿数据、log／TF 段／固件 SHA、抽查或全查声明、未测项），逐腿 CSV 与捕获存新建英文名证据目录，commit＋push＋远端逐字节 diff 核对＋issue #4 留言；停步汇报等裁决。

### 11.1 Kill 停步后批准续跑补满（2026-12-11 19:01 HKT，用户批准）

首轮跑到第 9 批 A5（Ki_v=0 对照臂）chi50_up jerk=995.3 >950 触发 kill 停步（commit `5edd282`，样本未满：Chi50 上行 A 5 腿、B 4 腿）。**用户于 2026-12-11 19:01 HKT 批准续跑剩余 B5／A6／B6 三批**，补满每臂 Chi50 上行 ≥6 腿；配置、判据、kill 规则照 §11 与 spec §14 不变，证据同目录续写、legs.csv 追加、每批中文进度写入 progress.md。续跑中再触发 kill 立即停步、不自行再续，汇报等裁决。合并全样本判读，交付中文报告（更新或新增续跑报告，注明与上一轮关系），commit＋push＋远端逐字节 diff 核对＋issue #4 留言；收尾板置中性回读确认、不关机，停步汇报等裁决。

## 12. 停稳分解诊断执行记录（2026-12-11，离线，不跑板）

1. 合并四轮 legs.csv 共 168 计分腿逐腿分解三轴停稳时刻（全查：三轴齐全 168/168，spread 复算 167/168 与 host 一致，1 腿 traveled 口径差异标注；2 腿 panel 上行 T 假早停稳伪影标注并做剔除敏感性）。脚本与逐腿表存证据目录 `settle-decomposition-2026-12-11/`。
2. 结论（spec §15）：最晚轴为 H（四组 26–39/42），H−V 中位 +302 至 +601 ms；T 完美对齐预算 Chi50 上行仅 −88 ms（600→512，仍超门），固定偏移对齐预算 −294 ms（→306，留一 308）。裁决固定偏移主导，T 估计器路线不启动。
3. 开工板状态核实（2026-12-11 19:23 HKT 前后）：Geek `homelink-6dec20` online；中继 session 初查 closed（idle），经既有 token 文件 `relay.session` 重开至 open（token 值不入任何文件/报告）；TF 当前段 2221（`20261211-192345-00002221.LOG`，dropped_records=0，queue_overflow_dropped=68 累计）；板静止 0/4590/121、输出全 0、无 FAULT/WARN（证据 `captures/precheck.log`）；piform 0、Kp_v=Ki_v=0、mask=2、voltage_scale=1.000；预检窗 BMS 未出现，电压未测（最后实测 49.15 V，Ki 轮 b6 批）。
4. 下一步按 spec §16 预注册实施固定偏移对齐；诊断结论先行 commit+push+远端逐字节 diff 核对，预注册再 commit 后才上板。

## 13. 固定偏移对齐实施与 A/B 执行（2026-12-11，预注册见 spec §16）

1. **TDD RED**：写 `tools/test_lead_trim_policy.py`（trim=0 等价现行 plan；450/100 叠加数值与 extend 行为；setter 钳制），先跑确认 RED，再实施变量＋命令＋plan 叠加至 GREEN；跑受影响 host 测试与全量（除慢速项），全过才编译。
2. **编译烧录**：`Debug/` 下 `make all`（裸 make 是 clean 不用）后手动 objcopy 生成 .bin，记录 SHA256 与大小；保留旧固件 bin（`35fedca2…`）作回滚；经 Geek `swd.connect`→`stm32.flash_file`（workspace 相对路径带 sha256，staging 失败先 `flash_begin` 清 staging）→轮询 `flash_status` stage=done→`swd.disconnect`；烧后重发 `debug:1`/`actuator_debug:1`，核命令集（htrim/ttrim 回显、pid 打印）。
3. **冒烟**：trim=0 panel+Chi50 各 1 轮不计分，与基线同级才进 A/B；异常停步回滚旧固件汇报。
4. **A/B**：ABAB 12 批（A htrim/ttrim=0/0，B 450/100；PI 关、vscale=1.0），每批 panel+Chi50 4 计分腿，逐腿记电压、每批中继健康与 TF rotate、中文进度写证据 `progress.md`；kill 规则照 spec §16.3，触发即 trim 置 0 停步。
5. **条件步进**：首档过判据（spec §16.2）才跑 htrim=600 档 ABAB 8 批（A=450/100）；否则停步汇报等裁决。
6. **交付**：中文报告（诊断＋实施＋逐批逐腿数据列表、log/TF 段/固件 SHA 引用、抽查/全查声明及理由、未测项），证据存 `settle-decomposition-2026-12-11/`，commit+push+远端逐字节 diff 核对＋issue #4 留言；收尾板置中性回读确认、不关机，停步汇报。

## 14. panel 上行 H 参考提前实施与 A/B 执行（2026-12-11，预注册见 spec §17）

1. **离线量化**：168 腿＋lead-trim 48 腿 panel 上行 H 终端构成（cap 区遍历 4.36–4.66 s 全绑定、zone 入口 A/B 同刻约 11.186 s），剂量 hadv=450 ms 预计实际提前约 390 ms、spread 中位约 311 ms；脚本与输出存证据目录 `panel-up-h-advance-2026-12-11/`。
2. **预注册先行**：spec §17＋本节 commit+push+远端下载逐字节 diff 核对一致后才改固件。
3. **TDD RED**：写 `tools/test_h_advance_policy.py`（hadv=0 等价现行；450 时仅 panel 上行 axisH −450/vH 约 933、其余几何逐数值不变；钳制 0..800），先跑确认 RED，再实施变量＋命令＋plan 叠加（hadv 不进 extend、几何门控 V 上行且 H 终端腿 ≥1400）至 GREEN；跑受影响与全量 host 测试（慢速/缺数据项标注），全过才编译。改后核对 diff 行数与 CRLF/LF 行尾计数，不整档翻转。
4. **编译烧录**：`Debug/` 下 `make all` 后手动 objcopy 生成 .bin，记录 SHA256 与大小；保留现行 bin（`b1af9a8b…`）与旧回滚（`35fedca2…`）；经 Geek `swd.connect`→`stm32.flash_file`（workspace 相对路径带 sha256，staging 失败先 `flash_begin` 清 staging）→轮询 `flash_status` stage=done→`swd.disconnect`；烧后重发 `debug:1`/`actuator_debug:1`，核 hadv 回显与 pid 打印。
5. **冒烟**：hadv=0、trim 450/100 panel+Chi50 各 1 轮不计分，与 §16 B 臂同级才进 A/B；异常停步回滚汇报。
6. **A/B**：ABAB 12 批（A hadv=0，B hadv=450；两臂 trim 450/100、PI 关、vscale=1.0），每批 panel+Chi50 4 计分腿，每臂 panel 上行 ≥6 有效腿；逐腿记电压、每批中继健康与 TF rotate、中文进度写证据 `progress.md`；主判据 panel 上行中位对 500 ms 门，次判据 Chi50 上行保持过门不恶化；kill 照 spec §17.3，触发即变量置 0 停步。
7. **交付**：中文报告（离线量化＋实施＋逐批逐腿数据列表、log/TF 段/固件 SHA 引用、抽查/全查声明及理由、未测项），证据存 `panel-up-h-advance-2026-12-11/`，commit+push+远端逐字节 diff 核对＋issue #4 留言（Refs #4）；收尾板置中性回读确认、不关机，停步汇报等裁决。

## 15. 电压分档采集执行（2026-12-11，用户拍板；预注册见 spec §18）

1. **预注册先行**：spec §18＋本节 commit+push＋远端下载逐字节 diff 核对一致后才上板跑运动。电池只被动记录、不调整电压；trim/hadv 运行时变量不烧入默认；不改固件代码。
2. **数据集构建（离线）**：证据目录 `voltage-bin-collection/`（`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/` 下）；脚本把六轮历史腿（H ladder 16、续跑 32、V 轴 72、Ki 48、lead-trim 52、hadv 52）按 spec §18.3 全字段格式并入 `legs.csv`，标注来源轮次与臂别分类，缺失标未测；生成 `coverage.json` 逐档覆盖表。全查理由：覆盖判定决定是否触发采集，须逐腿核 BMS 入档。
3. **当前档采集**：开工重新核实板状态与中继健康、TF rotate 备份；当前约 48.8 V（48 档）ABAB 跑 panel＋Chi50（A 全关 vs B htrim450/ttrim100/hadv450，PI 关、vscale=1.0），至两臂主判据（Chi50 上行、panel 上行）48 档实测有效腿均 ≥3 或 8 批上限；逐腿记 BMS（缺失标未测）、每批中文进度写 `progress.md`、kill 照 spec §18.2。
4. **后续触发机制**：写判定脚本（读 `coverage.json`＋当前电压/板状态 → 触发/不触发），dry-run 验证（已覆盖档不触发、模拟未覆盖电压触发）后，经现有 cron 机制建 goal 排程（约 15 分钟一查、无触发静默、触发后按 spec §18.5 采集并中性恢复、失败/kill 停步汇报不重试）；需批准而未获批时如实汇报未启用。
5. **交付**：中文报告（计划＋当前档逐腿数据列表＋数据集覆盖＋机制状态、log/TF 段/固件 SHA 引用、抽查/全查声明、未测项），commit+push＋远端逐字节 diff 核对＋issue #4 留言（Refs #4）；收尾板置中性回读确认、不关机；L4/final test/带载不跑，TF 全量不拉。停步汇报等裁决。

### 15.1 口径纠正执行（2026-12-11 21:42 HKT，用户纠正；预注册修订见 spec §18.6）

1. 连续跑 panel＋Chi50、A/B 批次交替，电压随运行自然下降逐腿记 BMS 归档；原被动等待与排程触发机制（§15 第 4 项）作废不建。已跑批次保留，编号连续。
2. 上限：总批数 ≤30（含已跑）或连续 ≤75 分钟先到者停；电压 ≤42.0 V 即停；kill 照 spec §18.2；每批板状态/电压/中继健康写 `progress.md`。
3. 到限或 kill 后：重建全字段数据集与覆盖表，中文报告（修订＋逐腿数据＋覆盖档位＋偏移/巡航随电压趋势），commit+push＋远端逐字节 diff＋issue #4 留言；板置中性回读、不关机，停步汇报等裁决是否续跑。

## 16. T done 门控＋hadv 步进实施与 A/B 执行（2026-12-11，预注册见 spec §19）

1. **离线诊断先行**：332 腿数据集全查 panel 上行 83 腿＋伪影 10 腿原始捕获 T 序列分型（Y 型控制侧早停锁 done 6/10、X 型计分口径 4/10）；panel 残余分解（hadv 剂量反应 0.67 ms/ms、cap 遍历不变、T 早到主项）；脚本与输出存证据 `t-artifact-panel-residual-2026-12-11/`。X 型口径修正属 oracle 变更、待用户裁决，本轮不改计分器。
2. **预注册先行**：spec §19＋本节 commit+push+远端下载逐字节 diff 核对一致后才改固件。
3. **TDD RED**：写 `tools/test_t_done_gate_policy.py`（tgate=0 现行等价；tgate=1 非终端腿 stall 不锁 done 走 redrive、终端腿仍锁；钳制 0..1），先跑确认 RED，再实施变量＋命令＋门控至 GREEN；跑受影响与全量 host 测试（慢速/缺数据项标注），全过才编译。改后核 diff 行数与 CRLF/LF 计数。
4. **编译烧录**：`Debug/` 下 `make all` 后手动 objcopy，记 SHA256/大小；保留现行 bin `3fba199f…` 回滚；Geek `swd.connect`→`stm32.flash_file`（workspace 相对路径带 sha256）→轮询 `flash_status` done→`swd.disconnect`；烧后重发 `debug:1`/`actuator_debug:1`，核 tgate 回显与 pid 打印；上板前核 Geek/relay/TF 段/坐标/电压/变量回读。
5. **冒烟**：A 配置（htrim450/ttrim100/hadv450/tgate0）panel+Chi50 各 1 轮不计分，同级才进 A/B；异常回滚停步。
6. **A/B**：ABAB 12 批（A hadv450/tgate0，B hadv800/tgate1；两臂 trim 450/100、PI 关、vscale=1.0），每批 panel+Chi50 4 计分腿，逐腿记电压入 `legs.csv`、每批中继健康与 TF rotate、中文进度写证据 `progress.md`；主判据 panel 上行 spread 中位对 500 ms 门（双口径），次判据 Chi50 上行不恶化；kill 照 spec §19.4，触发即变量置中性停步。电压 ≤42.0 V 即停。
7. **交付**：中文报告（诊断分型＋残余分解＋逐批逐腿数据列表、log/TF 段/固件 SHA、抽查/全查声明、未测项），证据存 `t-artifact-panel-residual-2026-12-11/`，commit+push+远端逐字节 diff 核对＋issue #4 留言（Refs #4）；收尾板置中性回读、不关机，停步汇报。

## 17. 停稳最后入带 oracle 变更＋tgate 修订实施与 A/B 执行（2026-12-11 22:44 HKT，用户批准两项；预注册见 spec §20/§21）

1. **oracle 变更先行落档**：AGENTS §3＋spec §20 写明用户 2026-12-11 22:44 HKT 批准、生效日期与历史双口径规则；计分器 TDD RED 先行（`tools/test_settle_last_entry.py`：旧口径捕获 X 型穿带、新口径取最后入带、终窗 <500 ms 未停稳、正常腿双口径一致），实施 `panel_score.py`/`analyze_bm.py` 双口径输出，SCORE 交叉核对按旧口径同口径比较。
2. **数据集重算**：344 腿逐批原始 capture 以新计分器重算，新口径列入 `legs.csv`、旧列逐格不变；首次入带重算与旧列一致性核对、改变腿清单、不可重算腿标未测（脚本与摘要存证据 `tgate-revision-2026-12-11/`）。
3. **预注册先行**：spec §21＋本节 commit+push＋远端下载逐字节 diff 核对一致后才改固件。开工前重新核实板状态（Geek/relay/TF 段/坐标/输出/变量/BMS），不假设上一轮收尾状态。
4. **TDD RED（tgate 修订）**：扩展 `tools/test_t_done_gate_policy.py`（`cc_t_stall_action`：tgate=1 非终端恒 HOLD 不耗 budget 不升 boost、终端 DONE/REDRIVE 不变、tgate=0 现行等价、boost 施加门控），先跑确认 RED，再实施至 GREEN；跑受影响与全量 host 测试（既有失败标注），全过才编译。改后核 diff 行数与 CRLF/LF 计数。
5. **编译烧录**：`Debug/` make all 后手动 objcopy，记 SHA256/大小；保留 rollback bin `8f16ea65…`（tgate 默认 0）核 SHA；Geek `swd.connect`→`stm32.flash_file`（workspace 相对路径带 sha256，staging 失败先 `flash_begin`）→轮询 `flash_status` done→`swd.disconnect`；烧后重发 `debug:1`/`actuator_debug:1`，核 tgate 回显与 pid 打印。
6. **冒烟＋A/B**：冒烟 A 配置 panel+Chi50 各 1 轮不计分；ABAB 12 批（A hadv450/tgate0，B hadv800/tgate1 修订；两臂 htrim450/ttrim100、PI 关、vscale=1.0），每批 panel+Chi50 4 计分腿，逐腿记 BMS 入 `legs.csv` 全字段（含新口径列）、每批中继健康与 TF rotate、中文进度写证据 `progress.md`；主判据 panel 上行 spread 中位对 500 ms 门（新口径为主、旧口径并列），次判据 Chi50 上行不恶化，T 伪影逐臂分型计数；kill 照 spec §21.2，触发即变量置中性停步。电压 ≤42.0 V 即停。
7. **交付**：中文报告入 `docs/superpowers/measurements/`（逐批逐腿数据列表、log/TF 段/固件 SHA、抽查或全查声明及理由、未测项），证据存 `tgate-revision-2026-12-11/`，commit+push＋远端逐字节 diff 核对＋issue #4 留言（Refs #4）；收尾板置中性回读、不关机，停步汇报。L4/final test/带载不跑，TF 全量不拉。

## 18. 每軸獨立 Kp／Ki 實施執行（2026-12-14，用戶批准；預註冊見 spec §22）

1. **預註冊先行**：spec §22＋本節 commit+push+遠端下載逐字節 diff 核對一致後才改代碼。開工核板狀態（Geek 在線與否、TF 段、靜止／輸出），不假設上一輪關機狀態延續。
2. **TDD RED**：寫 `tools/test_velocity_pi_per_axis_gains.py`（spec §22.2 判據全覆蓋：陣列默認全 0、逐軸鉗制、廣播、逐軸命令不串軸（kp_v 只改 V）、舊 kpv: 等廢止不識別、pid:1 逐軸打印、計算路徑源碼斷言、標準型逐軸換算、默認全 0 等價模型、單軸隔離、T 強制 0），先跑確認 RED 並存證據，再實施 `Actuator_Control.c/.h`＋`Debug_Serial.c` 至 GREEN；同步更新既有 `tools/test_velocity_pi_gains.py`／`test_velocity_pi_form.py` 中共用一對斷言為新結構（不削弱，報告逐項說明）。
3. **全量 host 測試**：跑全部 `tools/test_*.py`，報總數／通過／預存失敗清單（以實測為準）；新增失敗停修。改後核 diff 與行尾，不整檔翻轉。
4. **編譯**：`Debug/` make all（裸 make 是 clean 不用）後手動 objcopy，記 SHA-256／大小；回滾固件 `6c7bbda2…` 身份說明保留。
5. **板上 smoke（條件式）**：Geek 離線→不燒錄，報告寫明固件待用戶開機後燒錄+smoke。在線且靜止、輸出 0→燒錄（swd.connect→stm32.flash_file 帶 sha256，staging 失敗先 flash_begin，輪詢 flash_status done，swd.disconnect），重發 debug:1／actuator_debug:1，smoke 只讀回：默認三軸全 0→逐軸寫不同值讀回不串軸→廣播三軸一致→全恢復 0＋中性變量核對；不跑軌跡；TF 段號入報告。非靜止／輸出非零／FAULT/WARN 即停步不燒。
6. **交付**：中文報告 `docs/superpowers/measurements/2026-12-14-velocity-pi-per-axis-gains.md`（命令表、RED/GREEN、全量數字、固件 SHA/大小、板上狀態、抽查/全查聲明、未測項），證據存 `velocity-pi-per-axis-gains-2026-12-14/`，commit（Refs #4）+push+遠端逐字節 diff＋issue #4 留言；`tools/__pycache__/` 不入庫。停步匯報，不調增益、不跑 ladder。

## 19. 逐軸 PI 同場整定執行（2026-12-14，用戶批准；預註冊與預算見 spec §23）

1. **離線預算先行**：396 腿數據集全查，基線配置偏移分解＋單軸 authority 平移＋劑量網格模擬（腳本/輸出存證據 `velocity-pi-per-axis-simultaneous-2026-12-14/`）；預測改善 <50 ms 即停、不上板（spec §23.1 停止規則）。
2. **預算結果（2026-12-14）**：觸發停止規則——合併基線最佳劑量為零、敏感性最佳為零、最近 A 臂過擬合最佳 +58 ms < 採納門 100 ms；綁定項 T 早到不可由 V/H PI 移動。ABAB 板測不執行，逐軸 PI 同場整定不立項，PI 線結案（設施保留）。
3. **交付**：中文報告 `docs/superpowers/measurements/2026-12-14-velocity-pi-per-axis-simultaneous.md`（預算數字、劑量模擬表、板探測狀態、未測項），commit（Refs #4）+push+遠端逐字節 diff＋issue #4 留言；板置中性不關機，增益全 0、mask=2。後續 T 延後方向另行立項裁決。

## 20. T 參考延後（ttrim 負步進）執行（2026-12-14，用戶批准；預註冊見 spec §24）

1. **離線預算先行**：396 腿全查，T 停穩延後 Δ 模擬兩口徑（合併基線/最近 A 臂）四腿型（腳本/輸出存證據 `t-reference-delay-2026-12-14/`）；停跑規則：最佳預測改善 <50 ms 或下行預測惡化 >100 ms 不硬跑。預算結果：Δ=100（ttrim 100→0）不觸發停跑，Δ=200 觸發下行規則，B 臂劑量定 ttrim=0。
2. **預註冊先行**：spec §24＋本節 commit+push+遠端下載逐字節 diff 核對一致後才上板。開工核板狀態（Geek/中繼/TF 段/座標/輸出/變量/電壓），不假設上一輪狀態。
3. **A/B**：ABAB 12 批（A ttrim100，B ttrim0；兩臂 htrim450/hadv450/tgate1、增益全 0、mask=2、vscale=1.0、piform=0），每批 panel+Chi50 4 計分腿，逐腿 BMS 入 `legs.csv` 全字段（來源 `t-ref-delay`）、每批中繼健康與 TF rotate、中文進度寫證據 `progress.md`；主判據 panel/Chi50 上行 spread 中位（最後入帶）對 500 門及 B−A，採納規則與 kill 照 spec §24.3。電壓 ≤42.0 V 即停。
4. **交付**：中文報告 `docs/superpowers/measurements/2026-12-14-t-reference-delay-ttrim.md`（符號語義、預算、逐批逐腿表雙口徑、劑量反應、裁決、未測項），證據存 `t-reference-delay-2026-12-14/`，commit（Refs #4）+push+遠端逐字節 diff＋issue #4 留言；收尾板置中性回讀、不關機，停步匯報。L4/final/帶載不跑，TF 全量不拉。

## 21. 速度精度校正執行（2026-12-14，用戶批准；預註冊見 spec §25）

1. **離線基線先行**：t-ref-delay 12 批捕獲以 PHASE vV/vH 為參考、V 進度 25–75% 巡航窗量化 V/H 巡航誤差（腳本/輸出存證據 `speed-accuracy-calibration-2026-12-14/`）；基線 |誤差| 中位 <2% 且散布 <2% 即停。結果：V +4.5%～+31.0% 系統性偏快、H −1.38%～+3.15%，進板測。
2. **預註冊先行**：spec §25＋本節 commit+push+遠端下載逐字節 diff 核對一致後才上板。開工核板狀態（Geek/中繼/TF 段/座標/輸出/變量/電壓）。
3. **Step 1 A/B**：ABAB 12 批（A 增益全 0，B kp_v0.0028/ki_v0.0074、kp_h0.016/ki_h0.012；兩臂 htrim450/ttrim100/hadv450/tgate1、pien=3、vscale=1.0、piform=0），每批 panel+Chi50 4 計分腿，逐腿 BMS＋巡航誤差入 `legs.csv`（來源 `speed-acc`）、每批中繼健康與 TF rotate、中文進度寫證據 `progress.md`；主判據逐軸巡航 |誤差%| 中位，採納規則與 kill 照 spec §25.3。電壓 ≤42.0 V 即停。
4. **Step 2 條件式**：觸發條件照 spec §25.3 寫死（有效未達標或欠/過補償才跑，Ki ×1.5/×0.5，ABAB 8 批對 Step 1 B）；kill 即停不進 Step 2。
5. **交付**：中文報告 `docs/superpowers/measurements/2026-12-14-speed-accuracy-calibration.md`（量測定義、基線、逐批逐腿巡航誤差表、V 平滑/落點/spread、劑量反應、推薦增益或結案理由、帶載重校明標），證據存 `speed-accuracy-calibration-2026-12-14/`，commit（Refs #4）+push+遠端逐字節 diff＋issue #4 留言；收尾板置中性回讀、不關機，停步匯報。L4/final/帶載不跑，TF 全量不拉。

## 22. H 速度估計器修復執行（2026-12-14，用戶批准；預註冊見 spec §26）

1. **離線診斷先行**：speed-acc 12 批捕獲重放板上估計器＋`CC_H_CUT_VMAX=600` 鉗制（腳本/輸出存證據 `h-velocity-estimator-2026-12-14/`）；結論估計器無偏、PI 共用鉗制後 `v_along` 致偏差 −27%～−39%。
2. **預註冊先行**：spec §26＋本節 commit+push+遠端下載逐字節 diff 核對一致後才改代碼。回滾 bin（d22e0917…）先留備份。
3. **TDD**：`tools/test_h_velocity_estimator.py` RED（PI 誤差經鉗制）→ 修 `b1_axis_duty` PI 改用未鉗制 `v_pi_along`、cut 鉗制不動 → GREEN（重放偏差 ±2% 門、V 不變）；全量主機測試零新失敗；編譯記 SHA、SWD 燒錄、smoke 讀回默認。
4. **ABAB 板測**：12 批 panel+Chi50（A kp_h/ki_h=0，B 0.016/0.012；兩臂 htrim450/ttrim100/hadv450/tgate1/vscale1.0/piform0/pien3、V 默認增益），逐腿巡航誤差入 `legs.csv`（來源 `h-est`）、中繼健康與 TF rotate、中文進度寫證據 `progress.md`；採納判定與 kill 照 spec §26.4（§12 有改善即採納，採納即改默認重燒 smoke）。
5. **交付**：中文報告 `docs/superpowers/measurements/2026-12-14-h-velocity-estimator.md`（診斷機制、修法、重放、逐批逐腿表、採納判定、適用條件），證據存 `h-velocity-estimator-2026-12-14/`，commit（Refs #4）+push+遠端逐字節 diff＋issue #4 留言；收尾板置中性回讀、不關機。L4/final/帶載不跑，TF 全量不拉。

## 23. V 前饋重標定執行（2026-12-14，用戶批准；預註冊見 spec §27）

1. **離線辨識先行**：前饋 `8+0.03·v_cmd` 無方向項；現行增益殘差所需縮放上行 0.952–0.970、下行 0.927–0.944，候選 vff_up=0.960／vff_down=0.935。
2. **預註冊先行**：spec §27＋本節 commit+push+遠端逐字節 diff 後才改代碼。回滾 bin 54d068c4… 保留。
3. **TDD**：runtime 變量 vff_up/vff_down 默認 1.000、鉗制 0.70–1.10、作用於兩處 cruise duty 賦值；全量主機零新失敗；編譯燒錄 smoke。
4. **ABAB**：12 批 panel+Chi50（A 1.000/1.000，B 0.960/0.935；共同配置同 spec §27.3），逐腿入 legs.csv 來源 `v-ff`；Step 2 條件式照 spec；採納即燒默認 smoke 複核。
5. **交付**：中文報告 `docs/superpowers/measurements/2026-12-14-v-feedforward-recalibration.md`，證據 `v-feedforward-recalibration-2026-12-14/`，commit Refs #4+push+遠端逐字節 diff＋issue #4 留言；置中性不關機。L4/final/帶載不跑，TF 全量不拉。

## 24. 卡頓修復第 1 項 T duty 斜率限制執行（2026-12-14，用戶批准四項全套；預註冊見 spec §28）

1. **機制定位先行**：phase 路徑 err_along<-5→duty=0（panelE 防壓硬端保護）被編碼器階梯（單 tick 跳 8–9 counts）反覆觸發，現行 signed slew 上限 0.8×cruise 約 32/tick 容許 40→8 塌陷；32 批捕獲驗證 duty 大跌 tick 位置增量中位 6.0 vs 其他 3.0（證據 `stutter-fixes-2026-12-14/item1-t-smooth/`）。保護邏輯不刪，修法為下降速率限制。
2. **預註冊先行**：spec §28＋本節 commit+push+遠端逐字節 diff 後才改代碼。回滾 bin 2ba3d828… 保留。
3. **TDD**：runtime 變量 tslew 默認 0（關=現行）、鉗制 0–20，僅 phase 路徑 T duty 幅值下降鉗制，上升/換向/H/seg/cut 不動；`tools/test_t_duty_slew.py` RED→GREEN，全量主機零新失敗；編譯記 SHA、SWD 燒錄 smoke 讀回默認。
4. **ABAB**：12 批 panel+Chi50（A tslew0，B tslew8；共同配置 htrim450/ttrim100/hadv450/tgate1/vscale1.0/piform0、V 默認增益、H 增益 0、vff 默認），逐腿 T 紋波/零增量/duty 低谷（診斷口徑）+V 平滑/落點/spread/電壓入 legs.csv 來源 `t-smooth`；採納判定與 kill 照 spec §28.3（§12 有改善即燒默認 smoke 複核）。
5. **交付**：報告小節入 `docs/superpowers/measurements/2026-12-14-stutter-fixes.md`（新建四項總標題＋第 1 項完整小節），commit Refs #4+push+遠端逐字節 diff＋issue #4 留言；置中性不關機。L4/final/帶載不跑，TF 全量不拉。

## 25. 卡頓修復第 2 項 反饋去階梯估計執行（2026-12-14，用戶批准四項全套；預註冊見 spec §29）

1. **路徑定位＋重放先行**：H 鋸齒源為位置 P（0.05）吃階梯 gated 位置，速度估計已 300 ms 端點差分；44 批 176 腿重放 alpha-beta α=0.4/β=0.1，H Chi 鋸齒 2.90/3.40→0.62/0.75、偏差 ±2% 內、V 不回退（證據 `stutter-fixes-2026-12-14/item2-de-step/`）。
2. **預註冊先行**：spec §29＋本節 commit+push+遠端逐字節 diff 後才改代碼。回滾 bin e747fcef… 保留。
3. **TDD**：runtime 變量 destep 默認 0（關=現行）、鉗制 0–1，僅 V/H 位置 P 項 pos 輸入混合 alpha-beta 濾波位置，cut/cap/done/stall/T 不動；`tools/test_destep_filter.py` RED→GREEN＋重放門，全量主機零新失敗；編譯記 SHA、SWD 燒錄 smoke 讀回默認。
4. **ABAB**：12 批 panel+Chi50（A destep0，B destep1；共同配置 htrim450/ttrim100/hadv450/tgate1/vscale1.0/piform0、V 默認增益、H 增益 0、vff 默認、tslew=0），逐腿 H 鋸齒/紋波、V/H 巡航誤差、V 平滑/落點/spread/電壓入 legs.csv 來源 `de-step`；採納判定與 kill 照 spec §29.3（§12 有改善即燒默認 smoke 複核）。
5. **交付**：報告小節入 `docs/superpowers/measurements/2026-12-14-stutter-fixes.md` 第 2 項，commit Refs #4+push+遠端逐字節 diff＋issue #4 留言；置中性不關機。L4/final/帶載不跑，TF 全量不拉。

## 26. 卡頓修復第 3 項 V/H 輸出低通執行（2026-12-14，用戶批准四項全套；預註冊見 spec §30）

1. **差異與重放先行**：tslew 為 T 專用下降斜率限制（不採納、默認關），本項為 V/H 最終 signed duty 一階低通、T 不納入（與 tslew/硬端保護截止互斥）；7 批 destep=1 捕獲重放 a=0.5 使 V/H Chi duty 幅降約 16%/22%、步進減半、延遲 1 tick，a=0.7 rise +4 tick 威脅 V 延遲門不取（證據 `stutter-fixes-2026-12-14/item3-out-lp/`）。
2. **預註冊先行**：spec §30＋本節 commit+push+遠端逐字節 diff 後才改代碼。回滾 bin 99d8fca5… 保留。
3. **TDD**：runtime 變量 outlp 默認 0（關=現行）、鉗制 0–0.9，僅 V/H 最終輸出低通，cut/done 清零不拖尾（x=0 即時 0、上 tick 0/換向/段首狀態重置），T 不動；`tools/test_outlp_filter.py` RED→GREEN，全量主機零新失敗；編譯記 SHA、SWD 燒錄 smoke 讀回默認（destep=1、tslew=0 不變）。
4. **ABAB**：12 批 panel+Chi50（A outlp0，B outlp0.5；共同配置 htrim450/ttrim100/hadv450/tgate1/vscale1.0/piform0、V 默認增益、H 增益 0、vff 默認、tslew=0、destep=1），逐腿 V/H duty 紋波（p5–p95 幅＋去趨勢鋸齒）/300 ms 速度紋波/巡航誤差/V 平滑/落點/spread/電壓入 legs.csv 來源 `out-lp`；採納判定與 kill 照 spec §30.3（§12 有改善即燒默認 smoke 複核）。
5. **交付**：報告小節入 `docs/superpowers/measurements/2026-12-14-stutter-fixes.md` 第 3 項，commit Refs #4+push+遠端逐字節 diff＋issue #4 留言；置中性不關機。L4/final/帶載不跑，TF 全量不拉。

## 27. 卡頓修復第 4 項 卡頓指標入計分執行（2026-12-14，用戶批准四項全套；預註冊見 spec §31）

1. **預註冊先行**：spec §31＋本節 commit+push+遠端逐字節 diff 後才改工具。只改 `tools/panel_score.py`＋新測試，不改固件、不上板、不動板狀態。
2. **TDD**：`tools/test_stutter_metrics.py` 合成序列已知值（零增量 %／300 ms 紋波 %／duty 低谷 %、短行程與樣本不足 `None`、階段劃分、負方向）RED→GREEN；全量主機零新失敗；舊計分回歸抽查既有捕獲新舊輸出除新增 `stutter` 外逐鍵／逐行一致。
3. **歷史回算**：v-ff／h-est／t-smooth／de-step（＋ds-adopt）／out-lp 五輪 69 批逐軸逐腿型巡航三指標中位/p90/max，destep 前後對照＋T 卡頓靈敏度驗證，參考門檻建議（記錄用、非硬門）；證據 `hidden_files/stutter-fixes-2026-12-14/item4-metrics/`。
4. **交付**：總報告第 4 項小節＋四項總結節（採納默認 destep=1/tslew=0/outlp=0、固件 43f8e192、板狀態、殘余 T 卡頓與後續建議），commit Refs #4+push+遠端逐字節 diff＋issue #4 留言；`tools/__pycache__/` 不入庫。L4/final/帶載不跑，TF 全量不拉。

## 28. T 截止條件階梯免疫改造執行（2026-12-14 17:24 HKT 用戶批准立項；預註冊見 spec §32）

1. **離線重放先行**：25 批 Chi 腿重建 err_along（低谷 tick 100% err<−5、duty 殘差中位 +0.02 驗證重建）；err 中位 −4.9、閾值 −5 落分佈中位，所需平均 duty 上 28.9／下 20.1 低於前饋−P 下限，單改閾值/濾波/持續性閉環必回 bang-bang（證據 `t-cutoff-destep-2026-12-14/replay_tcut.py`＋`replay.txt`）。
2. **預註冊先行**：spec §32＋本節 commit+push+遠端逐字節 diff 後才改代碼。回滾 bin 43f8e192… 保留。
3. **TDD**：runtime `tcut` 默認 0（關=現行）＋`tff_up`/`tff_down` 默認 1.000；tcut=1 時 T err_along 吃 alpha-beta 濾波位置、截止閾值 −8、phase T 前饋逐方向縮放（候選 0.72/0.64），終端 cap/cut/done/stall 原始 gated 不動；`tools/test_t_cutoff_destep.py` RED→GREEN（含保護合成測試），全量主機零新失敗；編譯記 SHA、SWD 燒錄 smoke 讀回默認。
4. **ABAB**：12 批 panel+Chi50（A tcut0，B tcut1＋tff 0.72/0.64；共同配置 htrim450/ttrim100/hadv450/tgate1/vscale1.0/piform0、V 默認增益、H 增益 0、vff 默認、destep=1、tslew=0、outlp=0），逐腿 T 卡頓三指標/V 平滑/落點/spread/電壓入 legs.csv 來源 `t-cut`；Step 2 條件式 tff ∓0.05 ABAB 8 批（觸發照 spec §32.2 寫死）；採納判定與 kill 照 spec §32.2（§12 有改善即燒默認 smoke 複核）。
5. **交付**：報告 `docs/superpowers/measurements/2026-12-14-t-cutoff-destep.md`，commit Refs #4+push+遠端逐字節 diff＋issue #4 留言；置中性不關機。L4/final/帶載不跑，TF 全量不拉。
## 29. 方向/軌跡門控 T 參考延後執行（2026-12-14 21:36 HKT 用戶批准立項；預註冊見 spec §33）

1. **離線劑量設計先行**：legs.csv 分腿型 T−V/H−V 分佈＋完美預算（panel 中位 799→624 封頂、Chi 無門控惡化 350→595）；門控 dv≥8000 且 t_raw≥9000 只中 panel 類，劑量 tgtrim=−400（證據 `t-gated-trim-2026-12-14/budget.py`＋`budget.txt`）。
2. **預註冊先行**：spec §33＋本節 commit+push+遠端逐字節 diff 後才改代碼。回滾 bin ad9d239d… 保留。
3. **TDD**：runtime `tgtrim` 默認 0（關=現行，鉗制 −800..0），長相位門控加到 T eff lead；`tools/test_t_gated_trim.py` RED→GREEN（門控邊界合成），全量主機零新失敗；編譯記 SHA、SWD 燒錄 smoke 讀回默認。
4. **ABAB**：12 批 panel+Chi50（A tgtrim0，B tgtrim−400；共同配置 htrim450/ttrim100/hadv450/tgate1＋採納默認），逐腿 spread/T−V/H−V/V 平滑/落點/卡頓/電壓入 legs.csv 來源 `t-gtrim`；Step 2 條件式 tgtrim−650 ABAB 8 批（觸發照 spec §33.2）；採納判定與 kill 照 spec §33.2（§12 panel 改善且 Chi 惡化≤100 ms 即燒默認 smoke 複核）。
5. **交付**：報告 `docs/superpowers/measurements/2026-12-14-t-gated-trim.md`，commit Refs #4+push+遠端逐字節 diff＋issue #4 留言；置中性不關機。L4/final/帶載不跑，TF 全量不拉。

## 30. 幾何門控 H 延後（與 T 門控聯判）執行（2026-12-14 22:24 HKT 用戶批准立項；預註冊見 spec §34）

1. **離線聯合預算先行**：t-gtrim B 臂 panel H 延後預算最優約 550 ms（spread 中位 701.5→201）；hgtrim 劑量 −400 與 tgtrim −400 聯合（證據 `h-gated-trim-2026-12-14/budget.py`＋`budget.txt`）。
2. **預註冊先行**：spec §34＋本節 commit+push+遠端逐字節 diff 後才改代碼。回滾 bin 923ddb67… 保留。
3. **TDD**：runtime `hgtrim` 默認 0（關=現行，鉗制 −800..0），同 §33 長相位門加到 H eff lead；`tools/test_h_gated_trim.py` RED→GREEN（門控邊界合成），全量主機零新失敗；編譯記 SHA、SWD 燒錄 smoke 讀回默認。
4. **ABAB**：12 批 panel+Chi50（A hgtrim0+tgtrim0 雙關，B hgtrim−400+tgtrim−400 雙開；共同配置 htrim450/ttrim100/hadv450/tgate1＋採納默認），逐腿 spread/H−V/T−V/V 平滑/落點/卡頓/電壓入 legs.csv 來源 `h-gtrim`；Step 2 條件式 hgtrim−550 ABAB 8 批（觸發照 spec §34.2）；採納判定與 kill 照 spec §34.2（§12 panel 改善且 Chi 惡化≤100 ms 即聯合燒默認 smoke 複核）。
5. **交付**：報告 `docs/superpowers/measurements/2026-12-14-h-gated-trim.md`，commit Refs #4+push+遠端逐字節 diff＋issue #4 留言；置中性不關機。L4/final/帶載不跑，TF 全量不拉。

## 31. 定默認配置執行（2026-12-14 23:26 HKT 用戶批准；預註冊見 spec §35）

1. **預註冊先行**：spec §35＋本節 commit+push+遠端下載逐字節 diff 核對一致後才改代碼。回滾 bin 1e49cd12…（112,624 B）保留證據 `default-config-2026-12-14/`。
2. **TDD**：新增 `tools/test_default_config.py` 源碼解析斷言四默認（htrim450/ttrim100/hadv450/tgate1）＋hg/tg −400 不回退，RED→改 `cc_lead_trim_h_ms/cc_lead_trim_t_ms/cc_h_advance_ms/cc_t_done_gate` 初值＋註釋更正→GREEN；既有默認 0 斷言測試（lead_trim/h_advance/t_done_gate/phase_policy）按新默認更新（機制測試先斷言默認再顯式歸零基線，plan 斷言改開機默認數值）；全量主機零新失敗。
3. **編譯燒錄 smoke**：Debug/ make all＋手動 objcopy 記 SHA/大小；Geek SWD 燒錄 stage=done，燒後 debug:1/actuator_debug:1 兩次獨立發送，pid:1 讀回全部默認，不下 runtime 配置。
4. **複核**：純開機默認 panel＋Chi50 各 1 批 repeat 50/50，中繼計分逐腿入 legs.csv 來源 `default-config`，TF rotate segment-per-test；安全門/kill 照 spec §35.3。
5. **交付**：報告草稿段落 `default-config-2026-12-14/report-section.md`（中文逐腿表），commit 代碼+測試 Refs #4+push+遠端逐字節 diff＋issue #4 留言；置中性不關機、配置不歸零（默認即實驗值）。

## 32. panel T 停穩散布小改（幾何門控固定 rem cut）執行（2026-12-14 23:26 HKT 用戶批准立項；預註冊見 spec §36）

1. **離線分解先行**：56 腿捕獲重構定位早 cut 子群（cut rem≥7 且 Tlag≤10，T−V −546..−847）與單 tick 速度閾值抽籤機制；固定 rem=4 反事實 IQR 寬 346→298、sd 288→219（證據 `t-scatter-2026-12-14/analysis.py`＋`analysis.txt`）。實碼核 cut 條件在 `b1_axis_duty`（T coast_t=0.15/bias=3），門量 `ph_plan.dv/t_raw_ms` 可用。
2. **預註冊先行**：spec §36＋本節 commit+push+遠端逐字節 diff 後才改代碼。回滾 bin e9f1b314… 保留。
3. **TDD**：runtime `tcutrem` 默認 0（關=現行公式，鉗制 0..8），長相位門（dv≥8000 且 t_raw≥9000）內 T cut 閾值改固定 rem，門外不變；`tools/test_t_cutrem.py` RED→GREEN（門內/門外/默認等效/鉗制/命令 pid），全量主機零新失敗；編譯記 SHA（Arm 13.3.1 入 PATH，大小異常即停）、SWD 燒錄 smoke 讀回 tcutrem=0＋全部開機默認。
4. **ABAB**：12 批 panel+Chi50 交替（A tcutrem0，B tcutrem4；純開機默認共同配置），逐腿 spread/T−V/H−V/cut rem/err_t/V 平滑/落點/卡頓/電壓入 legs.csv 來源 `t-cutrem`；主判 panel T−V IQR 收窄≥20%＋左尾 min≥−650＋|中位|不增且不越+200＋B 早 cut 子群 0 腿，保護 Chi 惡化≤100 ms＋安全門＋無新增 HOLD/REDRIVE/WARN/FAULT；採納與 kill 照 spec §36.2（§12 全過燒默認 4 複核 1 批，否則保持 0；n=6/臂邊界標不確定性）。
5. **交付**：證據續加 `t-scatter-2026-12-14/`，報告草稿段落更新 report-section.md（中文逐腿表＋判定），commit 代碼+測試+spec/plan Refs #4+push+遠端逐字節 diff＋issue #4 留言；tools/__pycache__/ 不入庫；置中性不關機，tcutrem 保持判定後默認。L4/final/帶載不跑，TF 全量不拉。

## 33. Chi50 上行起步延遲修復執行（2026-12-15 用戶批准立項；預註冊見 spec §37）

1. **離線診斷＋實碼核查先行**：起點 V=0⇔delay 500–601（9/9）、80–153⇔≤400（251/251）；實碼核 Chi 下行最終腿 88→89 方向反轉令 terminal cap/cut 不合資格、V 驅到硬底 stall DONE，單調 bias 無效，修復須門控授予資格＋bias（證據 `chi50-start-delay-2026-12-15/diagnosis.md`）。
2. **預註冊先行**：spec §37＋本節 commit+push+遠端逐字節 diff 後才改代碼。回滾 bin 38fa5005…（113,012 B）保留。
3. **TDD**：runtime `vdownbias` 默認 0（關=tick 等效，鉗制 0..120），門控相位內 V 下行且 dv<6000 授予 terminal 資格、cut 閾值加 bias；`tools/test_v_down_bias.py` RED→GREEN，全量主機零新失敗；編譯記 SHA、SWD 燒錄 smoke 讀回默認＋clamp。
4. **ABAB**：12 批交替（A vdownbias0，B vdownbias10；純開機默認共同配置），每批 Chi50 連跑兩輪（計分第二輪上行）＋panel 一輪保護，segment-per-test、中繼計分、BM 缺口作廢重跑；逐腿入 legs.csv 來源 `chi50-start-delay` 標第二輪口徑；Step 2 條件劑量（5 或 40，觸發照 spec §37.2 寫死，8 批）；採納判定與 kill 照 spec §37.2（§12 主判＋中介量＋保護全過燒默認複核，否則還原默認固件）。
5. **交付**：報告 `docs/superpowers/measurements/2026-12-15-chi50-start-delay.md`（中文逐批逐腿表、log 段號、固件 SHA、抽查/全查、未測項），commit Refs #4+push+遠端逐字節 diff＋issue #4 留言；tools/__pycache__/ 不入庫；置中性不關機。L4/final/帶載不跑，TF 全量不拉。

## 34. Small/Chi H 對齊執行（2026-12-15 用戶拍板三項全做之②；預註冊見 spec §38）
- 離線：1162 腿分解（offline1-4.py）→Chi50 系統性早到入門、Small 散布證偽門外、panel 電壓漂移門外、Chi30 pct 門外；劑量預算 d≈200 停穩移位、B 劑量 hdelay=−300（extend 後）。
- 預註冊 spec §38/plan §34 先 commit+push+issue #4 留言，再 TDD `tools/test_h_delay.py` RED→GREEN、全量主機、編譯記 SHA、SWD 燒錄 smoke（clamp/默認讀回）。
- ABAB 12 批（6/臂）Chi50+panel+Small 各一輪/批，A hdelay:0/B −300，中繼計分、TF rotate/輪、BMS/批、legs.csv 來源 `small-chi-h-align`；Step 2 條件劑量 −150/−450 觸發寫死於 spec §38.2。
- 判定 §12：主判 Chi50 spread/|H−V| 中位改善＋保護 panel/Small/V 平滑全過→燒默認+複核批；否則保持 0 還原。報告中文逐腿/段號/固件 SHA，commit+issue #4+push+遠端逐字節核對，板中性不關機。

## 35. Chi100 提前量縮放執行（2026-12-15 用戶拍板三項全做之③；預註冊見 spec §39）
- 離線：1240 腿速度分檔（offline.py）→Chi100 上行 T−V −852 系統性、計劃器複算 leadT +567/vT 57.9 機制、預算 B tdelay=−600（extend 後、門控 V 上行+dv<6000+H 路徑≥4000+T 路徑≥150+pct>50）。
- 預註冊 spec §39/plan §35 先 commit+push+issue #4 留言，再 TDD `tools/test_t_delay.py` RED→GREEN、全量主機、編譯記 SHA、SWD 燒錄 smoke（clamp/默認讀回，回滾 f1ee76a5…）。
- ABAB 12 批（6/臂）Chi100+Chi50+panel 各一輪/批，A tdelay:0/B −600，中繼計分、TF rotate/批、BMS/批、legs.csv 來源 `chi100-lead-scale`；Step 2 條件劑量 −900/−300 觸發寫死於 spec §39.2。
- 判定 §12：主判 Chi100 上行 spread/T−V 中位改善＋保護 Chi50/panel/V 平滑全過→燒默認+複核批；否則保持 0 還原。報告中文逐腿/段號/固件 SHA＋三項總報告，commit+issue #4+push+遠端逐字節核對，板中性不關機。

## 36. vdownbias 機制門泛化修復執行（2026-12-15 用戶拍板泛化修復三項全做之①；預註冊見 spec §40）

- 離線：1330 腿＋留出捕獲，機制門（V 下行∧終端腿 delta≥−100）命中矩陣新增 Siu/Moon 下、只放棄 small 下（正常資格覆蓋），panel 兩門皆外。
- 實施：runtime `vdownmech` 默認 0=舊 dv 門等效現行，1=機制門；TDD RED→GREEN、全量主機、燒錄 smoke（默認/clamp/pid 讀回）。
- ABAB 12 批：每批 Chi50×2＋Moon＋Siu＋panel，A 舊門 B 機制門，劑量同為 10；主判 Moon/Siu 下 err_v 向 0＋Chi50 非劣，保護 V 平滑/落點/panel；Step 2 劑量觸發寫死 spec §40.2。
- 判定：§12 採納燒默認 vdownmech=1＋純默認複核，或不採納還原 f1ee76a5…；報告 measurements/2026-12-15-vdownbias-mechanism-gate.md，legs.csv 來源 `vdownbias-mechanism-gate`，commit Refs #4＋push＋遠端逐字節 diff＋issue #4 留言，板置中性不關機。
## 37. hdelay 去懸崖連續化泛化修復執行（2026-12-15 用戶拍板泛化修復三項全做之②；預註冊見 spec §41）

- 離線：1460 腿，①後現行默認基線 Moon H−V 上 −500／下 −1052、Siu 上 −652／下 −1753（懸崖門劑量 0），H 早到隨 dv 加深、方向不對稱，劑量增益 0.85 預算；連續函數 dose=clamp(hdelay×scale(dv,方向)×ramp(pathH)×長相位退坡×ramp(pct),−1500,0)，Chi/panel/revchi/Chi30 劑量等同現行。
- 實施：runtime `hdelaycont` 默認 0=懸崖門等效現行，1=連續化；TDD RED→GREEN、全量主機、燒錄 smoke（默認/clamp/pid 讀回）。
- ABAB 12 批：每批 Chi50＋Moon＋Siu＋panel＋Small，A 懸崖門 B 連續化；主判 Moon/Siu |H−V| 改善＋Chi50 非劣，保護 panel/Small/V 平滑，Step 2 斜率觸發寫死 spec §41.2。
- 判定：§12 採納燒默認 hdelaycont=1＋純默認複核，或不採納還原 e85ba863…；報告 measurements/2026-12-15-hdelay-continuous.md，legs.csv 來源 `hdelay-continuous`，commit Refs #4＋push＋遠端逐字節 diff＋issue #4 留言，板置中性不關機。
## 38. axis_trim 劑量縮放泛化修復執行（2026-12-15 用戶拍板泛化修復三項全做之③；預註冊見 spec §42）

- 離線：1660 腿，現行默認基線（①B+複核＋②A，n=170）panel H−V 上 -295/下 -346、Moon 上 -500/-500、Siu 上 -652/-1652、Chi50 劑量等同；縮放 f=clamp(3921/dv,0.30,1)×clamp(50/pct,0.5,1)，extend 後 delta 作用 H/T trim（V trim 不縮放），預測 panel H+304/T+68、Moon 上 +141/+216、Siu 上 +190/+290；err_h 協變量預測惡化 8–11 counts（②耦合 0.06/ms）。
- 實施：runtime `trimscale` 默認 0=固定劑量等效現行，1=f、2=f²（Step 2）；TDD RED→GREEN、全量主機、燒錄 smoke（默認/clamp/pid 讀回）。
- ABAB 12 批：每批 panel＋Chi50＋Moon＋Siu，A trimscale:0 B trimscale:1；主判 panel 合併 |H−V| 改善 ≥100＋Chi50 非劣（劑量等同），留出保護 Moon/Siu |H−V|/|T−V| 改善 ≥50＋err_h 惡化 ≤30，Step 2 觸發寫死 spec §42.2。
- 判定：§12 採納燒默認＋純默認複核，或不採納還原 e85ba863…；③報告 measurements/2026-12-15-axis-trim-scaling.md＋三項總報告 measurements/2026-12-15-generalization-fixes-summary.md＋留出複跑 Siu/Moon/revchi 各 2 輪純默認對照審計期，legs.csv 來源 `axis-trim-scaling`，commit Refs #4＋push＋遠端逐字節 diff＋issue #4 留言，板置中性不關機。
## 39. 計劃器錨點逐段同步／分段保持執行（2026-12-16 用戶拍板，H/T 同等、所有軌跡通用；預註冊見 spec §43）

- 離線：1776 腿＋近期捕獲錨點複算，現行 anchDevH 千 counts 量級（panel 上 4092、Chi 上 3556、Siu 上 1918、Moon 上 837、revchi 上 4432）、holdH/holdT 同量級偏差；分段 Dk=max(|dV|/vVplan,|dH|/Hcap,|dT|/80) 段末三軸同時到錨點、零增量軸保持，時長 panel ×1.54、Chi/revchi ×2.31、Siu ×1.70、Moon ×2.00、Small ×1.00，預測巡航 CV≈0；凍結 spread/delay 與保持語義結構性衝突雙口徑明示（spec §43.1）。
- 實施：runtime `segplan` 默認 0=現行折線、1=分段、2=Step 2 中間段 H/T 提前量；TDD RED→GREEN、全量主機、燒錄 smoke（默認/clamp/pid 讀回＋panel B 冒煙）。
- ABAB 12 批：每批 panel＋Chi50＋Siu＋Moon＋revchi＋Small 全軌跡，A segplan:0 B segplan:1；主判 panel holdH/T＋anchDevH/T 改善、Chi/Siu/Moon/revchi 保護、Small 非劣，V 平滑/落點保護，凍結 spread/delay 雙口徑，Step 2/kill 寫死 spec §43.2。
- 判定：§12 採納燒默認＋純默認複核，或機制成立但凍結門語義衝突不燒默認待 oracle 修訂批准，或不採納還原 582fa7d7…；報告 measurements/2026-12-16-segment-planner.md，legs.csv 來源 `segment-planner`，commit Refs #4＋push＋遠端逐字節 diff＋issue #4 留言，板置中性不關機。

## 40. Oracle 修訂＋segplan 燒默認執行（2026-12-16 13:09 HKT 用戶批准；預註冊見 spec §44）

- 預註冊先 commit：新口徑定義（spread_final 末段 traveled ≤500 ms、anch_dev_h/t ≤90/60、hold_h/t ≤30/25、delay 首移動段起算 ≤500 ms、pause 豁免 V 段速<100）＋B 臂分佈推導表＋已知缺陷明示（panel 下 errV −214、panel 上/Small spread_final 秒級不放寬門）；AGENTS §3 同步修訂條款（批准日期 2026-12-16）。
- panel_score.py TDD 紅→綠（tools/test_oracle_revision.py），舊欄保留雙口徑；ABAB 144 腿捕獲回算新口徑通過率逐軌跡全查。
- segplan 默認 1 燒入（其餘採納參數不變），SHA256 記錄，SWD 燒錄＋pid:1 讀回；純默認複核 panel/Chi/Siu/Moon/revchi/Small 各一輪（中繼、segment-per-test TF rotate、缺口/SCORE 重跑），雙口徑判分，legs.csv 來源 `oracle-revision`。
- 報告 measurements/2026-12-16-oracle-revision-segplan-default.md，commit Refs #4＋push＋遠端逐字節 diff＋issue #4 留言；板中性不關機，TF 不全量拉取。

## 41. H 接近錨點末段速度執行（2026-12-16 14:25 HKT 用戶觀察；預註冊見 spec §45）
- 離線量化先行（B 臂+純默認 112 H 段）：末段 cap 爬行主導（spd500 中位 204 vs 巡航 1110、到錨晚 +2459ms、duty 對應 cap 公式）；中間段唔慢，Moon/Siu 過沖回爬另案。
- happ runtime 0/1/2（cap 曲線 low/k/floor/zone 三檔），TDD 紅→綠、全量主機、編譯記 SHA、Geek SWD 燒錄（staging 失敗先 flash_begin）、pid 讀回。
- ABAB 8 批×全六軌跡（A happ0/B happ1，segment-per-test，中繼雙口徑）；Step 2 happ2 條件觸發寫死 spec §45.2。
- 採納按 §12 燒默認＋純默認複核全軌跡；報告 measurements/2026-12-16-h-approach-speed.md，commit+push 逐字節 diff，issue #4，legs.csv 來源 h-approach。板中性不關機，TF 不全量拉取。

## 42. Gate known-bad 常值出口＋續跑 happ ABAB 執行（2026-12-16 15:34 HKT 用戶批准；預註冊見 spec §46）

- 預註冊先 commit：出口僅 reason=1 known-bad 路徑，duty=0＋常值 ±2＋slew 可信持續 10 tick 重錨 last_good（<N_FAULT 15、>INIT 5），運動中/遠跳/短 burst 不變，M1/M3 分工不動；clear fault 清 run、duty=0 重錨不再 fault。
- TDD tools/test_gate_known_bad_resync.py 紅→綠（C gate block host 編譯＋Python 鏡像逐 tick 對照：真落點/垃圾遠跳/短 burst/運動中/clear 後/H 穿越/slew 邊界），全量 host 零新失敗；replay_gated.py 鏡像同步、check_c_gate 跳過 KBRESYNC 行。
- 編譯記 SHA、Geek SWD 燒錄（happ 默認 0、segplan=1）、pid:1 讀回；冒煙 seg V→1671 靜止無 FAULT＋離區跟隨，kill 不變。
- 續跑 §45 ABAB 8 批×6 軌跡（作廢輪 b01a-panel 重跑，segment-per-test，中繼雙口徑）；Step 2/採納/還原照 §45.2＋§12。
- 報告 measurements/2026-12-16-h-approach-cap.md（gate 分節），commit+push 逐字節 diff，issue #4，legs.csv 來源 h-approach。板中性不關機，TF 不全量拉取。

## 43. H 接近中間劑量 happ=3 執行（2026-12-16 16:41 HKT 用戶批准；預註冊見 spec §47）

- 劑量：happ=3 low15/k0.027/floor16/zone1050，逐 rem 介乎 happ0/1 之間，抬升分數 rem500/200/100/30＝0.58/0.45/0.35/0.17（遠段保主判、近端壓 cut 入速過沖）；happ1 超差分佈與預期收窄、Small/revchi 殘餘風險寫死 spec §47.1。單變量：cut/保持 0.15 鉗 30 死區 30/計劃器不動。
- TDD test_h_approach 擴 happ3 紅→綠、全量 host、編譯記 SHA、Geek SWD 燒錄（staging 失敗先 flash_begin）、pid:1 讀回 segplan=1 happ 默認 0、clamp 4→3/−1→0。
- ABAB 8 批×全六軌跡（A happ0/B happ3 交錯，segment-per-test TF rotate，中繼雙口徑，kill err_h>100 等同前）；主判/保護門同 §45.2 不放寬。
- 採納按 §12 燒默認 happ=3＋純默認複核全軌跡；不採納 runtime 歸 0 明示、固件留板講清。報告 measurements/2026-12-16-h-approach-mid-dose.md，commit+push 逐字節 diff，issue #4，legs.csv 來源 h-approach-mid。板中性不關機，TF 不全量拉取。

## 44. H 帶載末段負向 stall 修復執行（2026-12-16 用戶 18:56 HKT 批准；預註冊見 spec §50）

1. TDD 紅：tools/test_h_loaded_stall.py（runtime knob 默認 0/clamp、Debug_Serial hfloor:/hfloor?、pid 回讀、鎖存門控純函數真值表、cap/hold/cut 常數不變）先跑紅。
2. 實施：Actuator_Control.c 加 cc_h_floor runtime＋b1_h_stall_rescue 鎖存（stall/settle redrive 分支置位，plan/段切換清零，cap clamp 後地板抬升）；Debug_Serial.c 加 hfloor:/hfloor?；header 加 getter/setter。happ/segplan 默認不動。
3. 全量 host 測試→Debug/ make all＋手動 objcopy 記 SHA256→Geek SWD 燒錄（flash_status stage=done）→pid 讀回 hfloor=0 happ=0 segplan=1 默認不變。
4. 帶載 ABAB 36 輪（§50.3）：A hfloor0/B hfloor24 交替，Chi+Small 主判、panel/siu/moon/revchi 保護，segment-per-test、雙口徑、progress.md 批次更新。
5. §12 判定：採納燒默認 24＋純默認複核；不採納 runtime 歸 0。報告/commit/push 逐字節 diff/issue #4/legs.csv loaded；板中性輸出 0 不關機。
