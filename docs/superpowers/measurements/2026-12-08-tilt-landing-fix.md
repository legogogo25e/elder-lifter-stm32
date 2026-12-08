# T 落点修复报告（2026-12-08）

- **Refs**：#4、#6
- **用户批准**：17:50 HKT「立项修 T 落点」；17:57 HKT 纠正 T 速度原则：
  T 是最慢推杆，速度不按整体 speed% 比例减慢，而是追其它推杆达至同步。
- **Spec**：`docs/superpowers/specs/2026-12-08-tilt-landing-fix-spec.md`
  （`0d47651`，纠正纳入 `3054857`）
- **RED**：`bf2b7a7`，报告
  `docs/superpowers/measurements/2026-12-08-tilt-landing-red-replay.md`
- **实施**：`cfcf077`（同步追赶规划+终端 cap+窗口 stall）、
  `6937003`（anti-stiction duty floor 44）、
  `99c8593`（stall redrive duty boost +20/次）
- **最终固件**：`b2187ddfd9766c9064f076a7722fa258b3c26cef6c20fdf4f75c8a36d4fc8a74`
  text 85756 / data 560 / bss 15816，bin 86320 字节，烧录冒烟通过。
- **证据口径**：relay-first（AGENTS.md §10）；relay capture 全查解析，
  TF 每轮 rotate 备份、未拉 TF。Preliminary 不作验收 PASS。

## 设计

- T 规划上限 = 标定安全最大速度 80 counts/s（正/反向相同），与 speed% 无关；
  段时长 `T=max(Tv,Th,|Tdist|/80)`，只有 T 全力追不上才延长段时长。
- 占空比 feedforward `12+0.7*vt` 追所需 `vt=|Tdist|/段时长`，
  anti-stiction floor 44，进度误差修正 ±10。
- T 终端 cap：zone 90、low 30、k 0.25、floor 26（正/反向相同），
  单调减速；H cap 公式逐字不变，V cut/coast 不动。
- T stall：1 s 窗口朝目标净进展 ≤2 counts 判堵转；
  redrive 时 duty boost +20/次，窗口进展通过即清 boost；
  V/H 每 tick still 检测不变。终端口差仍 TERMINAL WARN + degraded，
  `NO_SYNC`/`N_FAULT` 保留。

## 标定（TF 段 1562，relay capture 全查）

直接 `til:` 占空比会被 Update 每 tick 覆盖，标定走 seg + 编译期宏 variant
（TEMP variant：max80 `322d0cbd` 等；还原 = 默认参数重建 final3）。

| 固件/规划 | 目标 | 起点→落点 | 误差 | 最大 duty | 1s 最大速度 | redrive |
|---|---:|---|---:|---:|---:|---:|
| 旧规划 50% | 369 | 216→369 | 0 | 49.4 | 57.9 | 0 |
| 旧规划 50% | 154 | 369→154 | 0 | 47.9 | 51.9 | 2 |
| 旧规划 50% | 224 | 154→220 | -4 | 47.5 | 48.7 | 2 |
| max60 100% | 369 | 220→367 | -2 | 69.3 | 77.9 | 0 |
| max60 100% | 154 | 367→154 | 0 | 68.0 | 78.9 | 2 |
| max60 30% | 369 | 154→367 | -2 | 74.1 | 91.9 | 1 |
| max60 50% | 154 | 367→160 | +6 | 67.9 | 72.9 | 2 |
| TEMP max80 50% | 369 | 160→363 | -6 | 91.2 | 109.8 | 0 |
| TEMP max80 50% | 154 | 363→160 | +6 | 83.8 | 92.9 | 1 |

占空比-速度：48–49→49–58、68–74→73–92、84–91→93–110 counts/s；
终端 cut rem 5–13、滑行后落点误差 ±6 内。安全规划上限取 80。
30% 档 T 仍追赶至上限（duty 74、速度 92），不按比例降速。

## Seg 验证（TF 段 1564，固件 `8cc9be90`，relay 全查）

V/H 静止 1893/6033。全部落点入 ±20、无 T retry-exhausted、
无撞硬停（T 最大 368）、无 FAULT；BM 最大间隔 202 ms（首轮 1 个，
其余 ≤114 ms）。

| 目标 | speed% | 起点→落点 | 误差 | 最大 duty | 1s 最大速度 | redrive |
|---:|---:|---|---:|---:|---:|---:|
| 224 | 50 | 160→222 | -2 | 46.0 | 43.7 | 2 |
| 154 | 50 | 222→158 | +4 | 47.0 | 48.7 | 2 |
| 261 | 50 | 158→261 | 0 | 72.8 | 59.9 | 1 |
| 224 | 50 | 261→228 | +4 | 39.2 | 27.0 | 2 |
| 369 | 50 | 228→368 | -1 | 74.8 | 76.9 | 1 |
| 261 | 50 | 368→267 | +6 | 68.0 | 58.9 | 1 |
| 120 | 50 | 267→118 | -2 | 67.9 | 76.9 | 0 |
| 154 | 50 | 118→156 | +2 | 39.0 | 32.0 | 2 |
| 369 | 30 | 156→362 | -7 | 69.8 | 84.9 | 0 |
| 154 | 100 | 362→157 | +3 | 67.9 | 75.8 | 1 |

369 反向到达无法测（起点上限即 369，硬停约 379 不主动撞）；
其余目标正反向均覆盖。起步静摩擦 redrive 仍常见（1–2 次），
但 budget 未被慢行耗尽、无 degraded。

## Panel preliminary

轨迹 `(1878,6086,154)->(2042,0,224)->(3391,0,375)->(8022,0,375)->(13958,5403,261)`，
50/50，repeat:1，stand 0 sec。H6086/T375 按钳制口径 H6023/T369。

前两轮暴露低 vt 静摩擦问题并已修复：
TF 段 1565（`8cc9be90`）wp2 T retry-exhausted rem=61、wp5 rem=-104；
TF 段 1566（`a7017caa`，floor 44）wp5 反向 duty-44 仍破不了静摩擦
rem=-105；加 redrive boost 后重跑。

最终轮 TF 段 1567，固件 `b2187ddf`：**整轨完整跑完到 `repeat finish`，
无 FAULT、无 T warning**。Relay capture 全查：922 BM，tick 单调，
最大间隔 157 ms，>200 ms 为 0；host `panel_score.py` 计分
score_mismatch 为空。整轨 V CV 0.235、jerk RMS 802、pause 7
（总 14268 ms，含 home/up/down 阶段间等待；逐 scored segment pause 均为 0）。
V 启动延迟 home 400 ms、up wp2 501 ms、down wp3 400 ms，其余段 0
（look-ahead 推进时 V 已在动）。

| 锚点 | V/H/T 误差（钳制口径） | 备注 |
|---|---|---|
| home wp1 | +36 / -56 / +3 | H retry-exhausted rem=57；home 不计分 |
| up wp2 推进 | -371 / +52 / -2 | T settle 220（-4） |
| up wp3 推进 | -312 / +4 / -49 | T 仍在追赶，wp4 段内 settle 367（-2） |
| up wp4 推进 | -470 / +3 / -1 | |
| 顶点 wp5 | -2 / +81 / +8（fin） | H overshoot rem=-81；spread 3155 ms |
| down wp4 推进 | +5 / +86 / -5 | T settle 363（-6） |
| down wp3 推进 | +519 / +5 / -5 | |
| down wp2 推进 | -371 / +4 / +43 | T 仍在追赶，终点段 settle 155（+1） |
| 终点 wp1 | +33 / +37 / 0（fin） | H overshoot rem=-37；traveled spread 4907 ms |

T 各锚点 settle 误差均入 ±20；H 顶点 +81、终点 +37 超 ±30 容差，
如实记录，不在本批修 H。Preliminary 不作验收 PASS：
V CV 0.235 超冻结门 0.15、启动延迟超 300 ms，属既有 Batch 2b/a4 议题。

## 异常记录

- VM 重启中断 relay capture 与 bridge 一次；bridge 手动恢复、
  relay session 重开，板状态核对无误后继续。Geek panic 记录仍为
  2026-12-08 约 16:06 旧记录（task restart），本批无新 panic/brownout。
- Geek `stm32.flash_file` staging buffer 分配失败多次，
  关 relay session 后仍失败；`device.reboot` 后恢复，
  TF 段因此由 1563 跳至 1564。最终固件烧录 flash_status done。

## 停步

板静止 V=1911/H=6060/T=154、输出 0、无 FAULT。
停步等用户决定 I3/L2 与 I10/I11；未进入 I3/L2/L3/L4/Phase 4。
