# V 启动延迟专项诊断 spec（2026-12-10）

- **Refs**：#4
- **范围**：只做诊断，不改硬件、不改 300 ms 门、不改 trim、不改代码。
  诊断对象是 M1+M3 固件（SHA256
  `78f2db528cf5d30aafd89459ebb3d2f3285039f503fc3254343cdd57d557fc41`，
  commit `079a0a4`）下 V 启动延迟超标的机制。
- **背景**：3 次 panel 重复（报告
  `docs/superpowers/measurements/2026-12-10-panel-repeat-3x.md`，
  commit `8b528f3`）12 个已评分段中 8 段 v_delay > 300 ms，
  中位 372 ms；分布双峰（272–285 ms 簇与 372–601 ms 簇，
  286–371 ms 区间空白）；300 ms 门维持，不放宽。
- **待检验假说（H1）**：段首垃圾风暴相位 → a4 助推被 withholding。
  即段首恰逢 V 样本拒收／迟到，`gl_age[0] > 2` 使 a4 duty floor
  不生效，V duty 长时间停在破静摩擦带以下，首个真位移迟到。
- **证据口径**：relay-first（AGENTS.md §10）；用已有两轮中继
  捕获重建数据（上一轮 panel-new／Chi50 r1／r2＋本轮 panel r1–r3，
  共 13 个段首）做离线取证；TF 只 rotate 备份、不拉 TF 全量。

## 1. 机制链（代码事实，`Core/Src/Actuator_Control.c`）

- a4 助推（spec 2026-12-09）：V 段起步，段内 elapsed ≤ 600 ms、
  gated 位移 < 3 counts 且 `gl_age[0] <= 2` 时，duty 下限为方向别
  floor（V+ 22／V− 34）；位移 ≥ 3 counts 或超时即退出。
- `gl_age[i]` 只在门控拒收样本时 +1（`gl_update`），接受样本即
  清零；**样本迟到／轮询变慢本身不使 gl_age 上升**。连续相同
  raw 被接受（`|raw − last_good| ≤ allowance`），gl_age 保持 0。
- `gl_update` 每 100 ms Update tick 喂一次当前编码器值，
  `expected_motion = v_plan × dt_s`；reason 4（冻结拒收）要求
  `expected_motion > tol`，V 的 tol = 100 counts，panel 上行腿
  `v_plan × 0.1 s ≈ 58 < 100`，故 panel 腿 reason 4 不触发。
- BM 行的 V OUT 即当 tick 的实际输出 duty：若 a4 floor 生效且
  计算 duty 低于 floor，OUT 被精确钳在 22.0（上）／−34.0（下）；
  **OUT 精确等于 floor 值是 floor 生效的直接证据**，OUT 高于
  floor 则 floor 未起约束作用（ramp＋P 已更高）。

## 2. 诊断结论（已取证，见 §3）

1. **H1 证伪：a4 助推在段首没有被 withholding。** 13 个段首中，
   10 个在首个 BM tick 即见 OUT 精确钳在 floor（上行 22.0／
   下行 −34.0，连续 3 tick）；2 个 panel 上行段首 tick duty
   29–33，高于 floor，floor 未起约束但 duty 本就不低于 floor；
   1 个（Chi50 r1 上行）首 tick −34.0 为上一段下行方向残留，
   次 tick 即 22.0。**没有任何一段在段首出现 duty
   低于 floor 的 withholding 形态。**
2. **段首没有 V 专属垃圾风暴。** 段首 ±600 ms 窗口内 RXRAW
   rej／bad 仅 1–3 行／段；V POLL（只在编码器层接受时打印）
   在段首后 ~70 ms 内恢复稳态 ~73 ms 间隔（中位 73,122–
   75,177 µs），段首前后样本流连续。
3. **段首前存在全轴轮询变慢（新发现，非 V 专属）。** 段首前
   约 700 ms 内三轴 POLL age 普遍 120–532 ms、seq 缺号
   （拒收／超时），段首后约 100 ms 内恢复 73 ms 稳态。
   这是段间 stand／settle 期的全局现象，不是 V 垃圾风暴；
   它不抬高 gl_age（见 §1），也不影响段首 floor 生效。
4. **超标的真实形态：duty 已给足、编码器 raw 原地冻结。**
   段首起 V duty ≥ floor，但 V 编码器 raw 在连续 2–4 个已接受
   样本（~200–340 ms）内**数值完全不变**，然后一次跳变
   19–185 counts；BM 首动时刻 272／273 ms（4 段）或
   372／386／389 ms（4 段），即破静摩擦落在第 3 还是第 4 个
   BM tick。首跳幅度小（7–87 counts），随后约 70–190
   counts／73 ms 样本（约 1000–2500 counts/s），**不符合
   「300 ms 隐藏巡航运动后一次跳变 300+ counts」的形态**，
   更符合静摩擦破开后加速，而非编码器漏报已发生的运动。
   但 BM＋POLL 只有位置证据，**「电机真不动（静摩擦）」与
   「电机在动但编码器不报（拉绳／Modbus 量化平台）」两者
   在现有数据下不可区分**，须独立真值（电流／视频／边沿
   时间戳）才能分开——本诊断不宣称已区分。
5. **Duty 水平不是决定因素（n 小，仅作提示）。** 上行段首
   duty 29–33 的两段首动 272／273 ms，钳在 22.0 的两段首动
   372 ms；但下行段首 duty 全为 −34.0，首动却分 285 ms
   （r1／r2）与 386／389 ms（上一轮／r3）两档。同一 duty
   下结果分叉，说明随机性（静摩擦变异）占主导，单靠抬高
   floor 不能稳定把首动压进 300 ms。

## 3. 取证方法与证据

- 脚本（证据目录
  `~/workspace/goals/elder-lifter-stm32-controller/hidden_files/v-delay-diagnosis-ab-2026-12-10/`）：
  `segstart_diag.py`（段首 10 个 BM 行：tick／Vpos／Vout＋
  ±600 ms 窗口 V POLL 数／age 中位／最大／RXRAW 数）、
  `segstart_poll.py`（段首前后 V POLL raw 逐样本）、
  `segstart_pollseq.py`（段首前后全轴 POLL seq／age／RXRAW）、
  `segstart_chi50.py`（Chi50 段首 OUT 与首动）。
- 输入：上一轮 `panel-new-recon.jsonl`、`chi50-new-recon.jsonl`、
  `chi50-new-recon-r1.jsonl`；本轮 `panel-r1/r2/r3-recon.jsonl`
  （均已在 3 次重复报告中归档）。
- 输出：`segstart_diag_out.txt`、`segstart_poll_out.txt`、
  `segstart_pollseq_out.txt`（本 spec §2 的全部数字均出自
  这三份输出，逐行可复核）。
- 局限：(a) BM 100 ms tick 量化，首动时刻 ±1 tick；
  (b) BMS 电压全 corpus 仅 4 个样本（53.37–53.51 V、
  97–98%、0.00 A，充电浮压），**电压协变量无法检验**；
  (c) 无电流／视频独立真值，静摩擦 vs 编码器平台未区分；
  (d) 上行 duty 协变量每档 n=2，仅提示不作结论。

## 4. 对 300 ms 门与后续工作的含义

- 门维持：诊断未发现测量假象或门控误判，超标是真实的
  段首位移迟到，不是 scorer／中继／a4 门控的伪影。
- H1 方向已死：不要再以「段首垃圾 → a4 withholding」为由
  动门控／放宽 floor 触发条件；floor 在段首本来就生效。
- 下一步（须用户另行拍板，不在本任务内）：(a) 正式固件
  3 次 panel 重复干净 A/B 对照，定量 M1+M3 是否引入延迟
  （本任务任务 2）；(b) 独立真值区分静摩擦 vs 编码器平台
  （硬件时间戳编码器路径，见 measurement-path spec）；
  (c) 若证实静摩擦主导，a4 floor／P 项抬升须按破静摩擦
  带的随机分布设计，不再假设单一固定 floor 能稳定过门。
