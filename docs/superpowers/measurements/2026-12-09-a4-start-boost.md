# a4 起步助推报告（2026-12-09）

- **Refs**：#4
- **用户批准**：2026-12-09 10:24 HKT 选择先做 a4。
- **Spec**：`docs/superpowers/specs/2026-12-09-a4-start-boost-spec.md`
  （`dd98aeb`，含 RED `tools/replay_a4.py`/`tools/test_a4_policy.py`，
  实施前 replay exit 1、policy 3 fail）
- **实施**：`33d0010`（V-only 有界 duty floor）
- **最终固件**：`64611a5a49efeb35026c37f0b83e2d2a8f64387a2cefae5b8d6ae2439b6cfc51`
  text 88212 / data 560 / bss 15880，bin 88776 字节，Geek SWD
  烧录 `flash_status` done，冒烟静止。POS32 校准变体固件
  `43e39827` 测后已回退并重烧最终固件（重建 SHA 一致核对）。
- **证据口径**：relay-first（AGENTS.md §10）；relay capture
  全查解析（全部 BM 与事件行，非抽查），TF 每轮 rotate 备份
  （段 1629–1637）、未拉 TF。Preliminary 不作验收 PASS。
  捕获：goals 工作区 `hidden_files/a4-start-boost-2026-12-09/`。

## 结论先行

- 助推按设计工作：静止起步 duty 从 t=0 抬到 floor
  （V+ 22 / V- 34），动后立即退出；panel down wp4 延迟
  基线 500 ms → 200/400 ms（两轮），panel 最高延迟
  501 → 401/400 ms；CV 0.265 → 0.233/0.249、jerk
  767.9 → 711.8/739.5，未恶化；无 FAULT/WARN，落点入容差。
- **「V 延迟稳定 ≤300 ms」未达成**：静止起步延迟聚类
  300/301/400/401 ms，与 duty 大小无关（长段 duty 已达
  53–94 仍平台 3–4 个 BM 行；POS32 变体 wp2 复刻
  401/400/401 不优于 POS22 的 401/300/400）。延迟下限是
  编码器读数平台（约 300 ms 不变后跳变），不是 duty 受限；
  继续加大助推只加大跳变。停步汇报，不扩围到编码器/oracle。

## 设计

V-only duty floor：段 elapsed ≤600 ms、gated 位移沿计划
方向 <3 counts、`gl_age[0]<=2` 时 duty 抬到方向别 floor
（`CC_A4_POS_DUTY` 22 / `CC_A4_NEG_DUTY` 34）；位移 ≥3 或
超时立即退出回现行 ramp/巡航。终端 cap 与 duty slew 在
助推之后照常施加（短段 cap 仍为上限，如 down rem150
cap 17 < floor 34）。H/T、V cruise/ramp/P、cap/cut/coast、
毛刺门、stall/redrive、SCORE 全部未动（a4/h/tilt/
terminal-degraded/i5/freeze policy 测试全过，replay GREEN）。

## 板上多样本（TF 段 1631，relay 全查，729 BM，最大间隔 157 ms）

长段 seg（H/T 保持，V 2300↔8000，延迟=段首 BM 行至
|位移|≥3，落点误差相对目标）：

| 方向/档 | 起步 duty | 延迟 ms | 落点误差 |
|---|---|---:|---:|
| down 50 | -34（floor） | 295 | +47 |
| up 50 | 24→53 | 301 | -17 |
| down 50 | -34（floor） | 401 | +24 |
| up 30 | 22（floor）→53 | 401 | -31 |
| down 30 | -34（floor） | 400 | +7 |
| up 100 | 22（floor）→94 | 301 | +24 |
| down 100 | -34（floor） | 301 | （终行 1671 毛刺，settle 入容差） |
| up 50 | 24→53 | 301 | -19 |

另首段 up 50（TF 1630，驱动 safety bounds 写错误发 stop、
捕获提前结束，归档）：duty 24→54，延迟 401，落点 7994
（-6，probe 确认）。stop 后旧 plan 继续为已知行为。

短段（TF 1632，222 BM，最大间隔 159 ms；±150 counts）：

| 方向 | 起步 duty | 延迟 ms | 落点误差 |
|---|---|---:|---:|
| down 50 | -17（cap 限） | 391 | +33 |
| up 50 | 22（floor） | 400 | -28 |
| down 50 | -16（cap 限） | 401 | +34 |
| up 50 | 22（floor） | 398 | -30 |

短段不过冲、无 WARN。wp2 复刻段（V 小位移+H 大行程，
TF 1634，848 BM）：POS22 up 延迟 401/300/400、落点
-29/-41/-44；down（cap 17）300/401/401。POS32 变体
（TF 1635，842 BM，cap 限至 28）：up 401/400/401、
跳变 63–75 counts（POS22 为 25–47），延迟无改善，
已回退 POS22。

## Panel preliminary（两轮，整轨完整跑到 repeat finish）

轨迹 `(1878,6086,154)->(2042,0,224)->(3391,0,375)->(8022,0,375)->(13958,5403,261)`，
50/50，repeat:1，stand 0 sec，H6086/T375 按钳制
H6023/T369。无 FAULT、无 TERMINAL WARN，host
`panel_score.py` score_mismatch 均为空，BM 缺口 >200 ms
为 0（panel1 TF 1633，732 BM，最大间隔 168 ms；
panel2 TF 1637，659 BM，最大间隔 157 ms）。

静止起步段延迟（raw BM 口径；host/SCORE 口径个别段因
毛刺清洗记 0，见 score json）：

| 段 | 基线（TF1586） | panel1 | panel2 |
|---|---:|---:|---:|
| up wp2 | 401（duty 10→12） | 401（duty 22） | 300（duty 22） |
| up wp3 | 300 | 301 | 300 |
| down wp4 | 500（duty -10→-24） | 200（duty -34） | 400（duty -34） |
| down wp3 | 301 | 301 | 300 |
| down wp1 终点 | 301 | 301 | 300 |

整轨指标对比基线（CV 0.265、jerk 767.9、pause 11/4030 ms、
H 顶点 +24/终点 +10、T 终点 +2、终点 spread 7008 ms）：

| 指标 | panel1 | panel2 |
|---|---:|---:|
| V CV | 0.233 | 0.249 |
| jerk RMS | 711.8 | 739.5 |
| pause（整轨/逐段） | 7/2510 ms，逐段 0 | 3/1002 ms，逐段 0 |
| H 顶点/终点误差 | +12 / +8 | +22 / -2 |
| T 终点误差 | +3 | -1 |
| V 终点误差 | +55 | +34 |
| 终点 traveled spread | 7109 ms | 6708 ms |

Preliminary 不作验收 PASS：CV 仍超冻结门 0.15（2b 结构
问题）、静止起步延迟仍有 400/401 ms 样本、spread 大。

## 机制判断（事实与推论分开）

事实：静止起步时 V 编码器读数不变 3–4 个 BM 行
（300–401 ms）后跳变，duty 17–94 均如此；已在动段
（look-ahead 推进）延迟 100 ms。推论：延迟下限由编码器
读数平台/更新节律决定，助推只能消除 duty 受限部分
（down wp4 基线 -24 仍不动 → floor -34 后 200/400 ms）。
物理运动是否早于读数跳变，本批无独立量测，不作断言。

## 中继健康与异常

- session open；ser_dropped/tap_timeout_dropped/
  queue_overflow_dropped/dropped_records 均为 0；各捕获
  BM 最大间隔 ≤168 ms，>200 ms 为 0，SCORE 行齐全。
- panic 记录仍为 2026-12-08 约 16:06 旧记录（seq 1，
  pc 0x40386bf8），本批无新 panic/brownout/重启。
- 驱动 safety bounds 写错一次（segs-long 首段误发 stop，
  归档披露）；其后 bounds 改绝对宽限重跑。
- V=1671 毛刺多次出现于静止行，gate 正确处理，无运动。

## 停步

板静止 V=1912/H=6021/T=153、输出 0、无 FAULT（终行
1671 为毛刺行）；固件 `64611a5a`；TF 段 1638 记录中，
relay session open。未进入 Batch 2b/L4/Phase 4，未改
H/T/终端参数。下一步待用户裁决：接受助推现状（延迟
最高 501→约 400、CV/jerk 不恶化），或另立项查编码器
平台/oracle 延迟口径；加大助推已被 POS32 变体证伪。
