# Elder Lifter 起停补偿实施报告（2026-12-09）

Refs #4。用户批准（2026-12-09 15:32 HKT）按起停表实施补偿。
Preliminary，不是验收 PASS：未跑 L4/final test、带载未测、
冻结 oracle 零改动、V 平滑连贯第一位。§10 中继优先：relay
捕获全查，TF 每轮 rotate 备份、未拉取（全量拉取须先问用户）。

## 结论摘要

- 补偿已实施并烧录（最终固件见下）。Chi50 上行 spread
  643 ms，低于 L4 的 792–1201 ms，但仍超 500 ms 门。
- panel（n=2，最终固件）/Chi30/Chi100 spread 999–2353 ms，
  差于 L4；但正式固件 A/B 同场 panel spread 1647/2047 ms，
  证明主因是机器状态变化（V 巡航速度下降、duty 饱和仍
  追不上参考，V 停稳 offset 较 L4 增加约 800–1100 ms），
  不是本批补偿回退。**不能宣称 spread 不回退**：与 L4
  基线比全部变差，与同场正式固件比 panel 相当量级。
  疑似供电/电池状态变化（未证实，Geek 无 lifter 电量
  读数），建议充电/查供电后重跑 panel+Chi50 再判。
- 落点全部入容差（V ±100／H ±30／T ±20），无 FAULT、
  无 TERMINAL WARN，段 pause 0，BM 缺口 >200 ms 全 0，
  SCORE mismatch 全空。干净段 CV 0.024–0.054（门 0.15）；
  毛刺污染 CV 记 INCONCLUSIVE（见下），不宣称通过。
- V 启动延迟干净相 168–589 ms，多相超 300 ms 门
  （编码器平台下限，本批未解决，如实记录）。

## 实施内容（RED 离线先行）

RED：`tools/test_start_stop_policy.py` 先红（chiUp50
leadT=-736 vs 期望 357、起停表不存在），后绿；T 升压
token 测试先红后绿。全部 tools/test_*.py 通过，例外
`test_replay_gated.py` 5 项 FileNotFound 在干净树上同样
失败（既有问题，与本批无关，已 stash 对照验证）。

1. **零终端 leg 起停补偿**（`ph_start_stop_comp_ms`）：
   起步延迟表（e5d2bdc 逐轴/方向/档中位）+ 滑行时间
   等效表（807d487 coast/巡航）喂回 phase offset 模型，
   但只在模型退化处作残差修正：H/T 终端 leg ≤容差
   （zone_eff=0、无 cap 接近项）且参考速度 ≥65% 软上限
   （无追赶余量吸收延迟）。comp=(start_i−start_V)+
   (coast_i−coast_V)，钳制 [0,800] ms（上限吸收
   lead→vT→offset 反馈增益约 1.36 与双峰中位方差）。
   只提前 H/T，永不延后任何轴、不动 V（V 主轴，a4
   助推保留，V 延迟为编码器平台下限）。理由：拟合
   模型已吸收有余量时的平均起停延迟（L4 panel/Chi
   下行 needed-lead 误差约 0），全量叠加会重复计入；
   L4 证据显示只有 Chi 上行 T offset 被低估约
   700–900 ms、H 低估 0–500 ms。效果：Chi 上 50%
   leadH −1216→约 −1000、leadT −736→约 +335；Chi 上
   100% leadT −17→+608；Chi 上 30% leadH −1701→−1481、
   leadT 不变（vT 未饱和）；panel/Chi 下行计划不变。
2. **T 双峰单独处理**（破静摩擦升压）：T 中位延迟不作
   一般 phase 平移（seg duty 构成与 phase 不同，报告
   已警告）。板上实证 lead 单独无效：v1 固件 Chi50
   leadT −724→+328，T 仍在 duty 60 蠕动至 2.5 s 才
   破静摩擦（TF1738，spread 995）。故加 leg/段起步
   升压：位移 <20 counts 且 rem>90（cap 区外）时 duty
   地板 400 ms 后 80、800 ms 后 95。v2 位移门槛 3
   counts 时蠕动 5 counts 即退出升压、回落 duty 60
   再粘住（TF1740，spread 1247），改 20 counts 后
   Chi50 上行 spread 643（TF1742）。快破静摩擦者以
   位移退出、不见升压；ahead-wait（duty=0）不覆盖。
3. 停机 lead 以滑行时间等效进入上式；cut 阈值未改
   （单点 coast 无法辨识速度非线性，改 cut 有停短
   风险，落点本批全入容差）。

## 固件与证据链

- v1（仅零 leg 补偿）`5cf1b5b1bfd08977cf260ce84f24c634d95e6157276594e3171356f3d7129ac2`
- v2（+T 升压，位移门槛 3）`6c7ccc4b721213fc88de37238e75db90f5b63ad4b9710b0bfe5b6862d86e4be4`
- v3 最终（位移门槛 20）`07e701932a167178f892c2dbadfaa8fd6bc6b972afcdfae12b9d0c0dfb32ef53`
  （Arm GNU 13.3.1，text/data/bss 96636/560/16176，
  Geek SWD 烧录 flash_status stage=done，swd.disconnect）
- 正式 A/B `20bcb4ac521a0bef0e3b8cd51ef666fc098029243e9f22be110c35cdae4d7d14`
- 捕获目录 `~/workspace/goals/elder-lifter-stm32-controller/hidden_files/start-stop-comp-2026-12-09/`
  （captures/*.log、*-driver.json、*-recon.jsonl、*-score.json、
  comp.bin/comp2.bin/comp3.bin/formal.bin）。主机
  `tools/panel_score.py` 为准，板端 SCORE 参考。
- 中继健康：开跑前 session 已 idle 关闭，按既有流程
  重开（token 不入报告）；收尾 session open、TF 段
  1749、dropped/queue_overflow/ser_dropped/
  tap_timeout_dropped 全 0、panic 仍 seq=1 旧记录。
  TF 内容未查（未拉取，§10），抽查/全查口径：relay
  捕获全查。

## 逐轮数据（主机 panel_score，err 为停稳有效误差 V/H/T）

| 轮 | 固件 | TF | 上 CV/jerk/pause/delay/spread/err | 下 CV/jerk/pause/delay/spread/err | 整轨CV |
|---|---|---|---|---|---|
| panel-1 | v1 | 1736 | 0.026/96/0/377/1253/1,-10,6 | 0.032/233/0/0†/1252/60,-8,4 | 0.031 |
| panel-2 | v1 | 1737 | 0.030/193/0/379/1948/-20,-12,4 | 0.041/289/0/292/1247/43,-6,3 | 0.036 |
| chi50-1 | v1 | 1738 | 0.031/112/0/400/995/-7,-23,-5 | 0.045/117/0/397/505/-89,-3,1 | 0.084 |
| chi50-2 | v2 | 1740 | 0.026/100/0/500/1247/-20,-23,-4 | 0.047/110/0/397/699/-89,-10,1 | 污染† |
| chi50-3 | v3 | 1742 | 0.024/58/0/500/643/-19,-23,-2 | 污染†/117/0/0†/695/-89,-4,2 | 污染† |
| panel-3 | v3 | 1743 | 0.033/304/0/279/1748/-7,-5,4 | 0.034/266/0/291/1453/46,-11,3 | 0.041 |
| chi30-1 | v3 | 1744 | 污染†/47/0/0†/1247/-19,-23,2 | 污染†/150/0/0†/999/-89,-14,-4 | 0.217† |
| chi100-1 | v3 | 1745 | 0.025/73/0/589/1046/56,-23,-5 | 0.035/156/0/168/1247/-86,-9,7 | 0.036 |
| panel-formal-ab | 正式 | 1747 | 板端SCORE spread1647 err3,-3,8 CV0.026 delay278 | spread2048 err28,-6,5 CV0.030 delay0† | 0.041 |
| panel-4 | v3 | 1749 | 0.032/309/0/0†/2353/12,-2,3 | 0.054/616/0/391/1848/43,-9,4 | 0.044 |

† 毛刺污染：chi50-2/chi50-3 整轨 CV 7.162/7.836、
chi50-3 下 CV 3.616、chi30 上/下 CV 2.228/4.057
（V=1671 进入巡航样本），记 INCONCLUSIVE；delay=0
各相同为段首毛刺触发，不作延迟通过证据。panel-formal-ab
主机分段因 refused 重试错位，上行数字以板端 SCORE 为准
并列明示。中间锚点最接近误差见各 *-score.json
closest_err，未逐项抄录（抽查口径如上）。

对比 L4（正式固件，2026-12-09 上午）：panel spread
上 295/200/100、下 351/752/395；Chi50 上 1101/1201/792、
下 0/95/94；Chi30 上 902/下 100；Chi100 上 801/下 405。
本批同场正式 A/B panel 已达 1647/2047，V 巡航约
760 counts/s（L4 约 815）、duty 38.3 饱和仍落后参考，
H/T offset 与 L4 相当——V 变慢为跨固件现象，随时间
继续恶化（panel-4 上 spread 2353）。根因未证实，
不作电池/摩擦定论。

## 异常记录

- panel 首跑两次 home plan 被拒（TF1734/1735）：
  `PLAN REFUSED: stale gated start age=5`，V=1671 成串
  3 样本恰在 plan 时刻令 gate age>2，repeat 状态卡住。
  driver 改为快速失败+变时延重试（仅捕获 driver，
  不改固件）；其后 panel-formal-ab 亦 refused 一次后
  重试成功。两次 refused 捕获保留
  （panel-1-refused.log / panel-1-refused2.log），
  不计入结果。
- 烧录 invoke 每次 30 s 超时属正常，以 flash_status
  stage=done 确认，未重复烧录。TF 段 1733/1739/1741/
  1746/1748 为烧录/探板段。
- 未解析项：V 变慢根因（供电/电池/摩擦/温度均未测）；
  T 升压在带载/小 leg 的过冲风险未测；Chi30 spread
  主因 V offset 模型误差未修（leadT 未饱和不补偿）。

## 板末态

最终固件 v3 `07e70193`，静止于 (1921,6015,156)、
输出 0、无 FAULT/WARN，relay session open，TF 当前
段 1749 未 rotate 拉取。停步汇报，等用户决定是否
查供电后重跑或调整补偿量。
