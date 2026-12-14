# 速度 PI 每軸獨立 Kp／Ki 實施報告（2026-12-14，Refs #4）

**一句话结论：並聯型與標準型增益已改為每軸獨立（kp_v/kp_h/kp_t、ki_v/ki_h/ki_t、kpisa_*/ti_*），默認全 0 與舊固件等價；新固件 `302772f6…`（108,152 B）已燒錄上板，smoke 讀回全過（TF 段 2298），板置中性、未跑軌跡。**

- 批准：用戶 2026-12-14 09:29 HKT「改成每轴独立 Kp／Ki」；命名修訂 09:31 HKT「为什么不是kp_v, ki_v, kp_h, ki_h, kp_t, ki_t?这样更直观吧」。
- 預註冊：spec §22／plan §18（commit `e3f5ca5`，push 後遠端逐字節 diff 一致才寫代碼）；命名修訂同步改 spec §22.1（本報告同批 commit）。
- 證據目錄：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/velocity-pi-per-axis-gains-2026-12-14/`（`red.txt`、`host_suite.txt`、`smoke.txt`）。抽查/全查：host 測試全量全查（決定新增失敗與否）；板上 smoke 為逐命令讀回全查（命令集本身即驗收對象）；TF log 只抽查關鍵行（pid/讀回行，理由：無運動、無計分，BM 全查無增量信息）。

## 1. 設計與命令表

內部陣列（計算路徑逐軸通用函數，避免三份重複邏輯）：`cc_kp_axis[3]`／`cc_ki_axis[3]`／`cc_kp_isa_axis[3]`／`cc_ti_axis[3]`，軸常數 `AXIS_V=0`／`AXIS_H=1`／`AXIS_T=2`（與 Motor id VER=1/HOR=2/TILT=3 區分，`Actuator_Control.h`）。`cc_vel_pi_output(i,...)` 用該軸自己的增益；標準型用該軸自己的 kpisa/ti 與 K_axis（K_V=34、K_H=21）換算，兩型逐軸等價關係保持。

| 用途 | 命令（寫） | 命令（讀） | 鉗制 |
|---|---|---|---|
| 並聯 Kp 逐軸 | `kp_v:` `kp_h:` `kp_t:` | `kp_v?` 等 | 0–0.5 |
| 並聯 Ki 逐軸 | `ki_v:` `ki_h:` `ki_t:` | `ki_v?` 等 | 0–0.5 |
| 標準 Kp_ISA 逐軸 | `kpisa_v:` `kpisa_h:` `kpisa_t:` | `kpisa_v?` 等 | 0–2.0 |
| 標準 Ti 逐軸 | `ti_v:` `ti_h:` `ti_t:` | `ti_v?` 等 | 0–60 s（0=積分關） |
| 廣播寫三軸 | `kp_all:` `ki_all:` `kpisa_all:` `ti_all:` | `kp_all?` 等打印三軸 | 同上 |
| 總覽 | `pid:1` | 打印 `kp_v/ki_v/kp_h/ki_h/kp_t/ki_t`、`kpisa_*/ti_*`、form、mask、voltage_scale、trim/hadv/tgate | — |

**舊命令 `kpv:`／`kiv:`／`kpisa:`／`piti:` 廢止**（含 `?` 讀）：`kp_v` 的 v 現在指 V 軸（舊 Kp_v 的 v 指 velocity），保留 `kpv:` 廣播會混淆、靜默改義最危險。舊腳本發 `kpv:` 不被識別、不改任何增益（host 測試斷言＋板上實測 §4）。repo 內 tools/ 引用已更新；docs 歷史報告不改。

不變項：enable mask 語義與默認（2，只開 H）、authority（V ±6、H/T ±10 duty）、slew 1 duty/tick、積分器鉗制 ±5、起步窗凍結、終端 cap/cut 凍結、條件積分、T 強制 0（T 增益可存可讀、PI 輸出恆 0，無速度估計器）、`voltage_scale=1.0`、htrim/ttrim/hadv/tgate 默認 0、兩型增益獨立儲存。增益打印改 `%.4f`（0.0014 量級增益讀回可辨）。

## 2. TDD 證據

- RED（`red.txt`）：新增 `tools/test_velocity_pi_per_axis_gains.py` 先跑，18 測試 7 FAIL＋1 ERROR（源碼斷言：無陣列/逐軸 accessor/命令），模型層通過——證明測試先於實施。
- GREEN：實施後新測試 20/20（含 smoke 發現的 strncmp 長度回歸測試，見 §4）。
- 模型層判據：默認全 0 兩型三軸輸出恆 0；只給一軸增益他軸輸出恆 0；逐軸鉗制；廣播三軸一致；標準型逐軸換算 tick-identical；T 增益存而輸出強制 0。
- 既有測試更新（不削弱，逐項）：`test_velocity_pi_gains.py`——默認值斷言由共用標量 `cc_kp_v=0.0f` 改陣列全零；accessor 斷言改逐軸 API＋廣播 setter；命令斷言改 kp_v/kp_all 等並新增舊命令不存在斷言；pid 打印斷言改 `kp_v=%.4f ki_v=…`；計算路徑斷言改 `cc_kp_axis[i]`。`test_velocity_pi_form.py`——換算斷言改 `cc_kp_isa_axis[i]/k_axis`、`cc_ti_axis[i]`；默認改陣列全零；命令改 kpisa_v/ti_all 等並新增舊命令不存在斷言；accessor 改 `_Axis`/`_All` 名。

## 3. 全量 host 測試（實測，`host_suite.txt`）

29 組：27 組 unittest 共 **284 測試全過**；script 型 `test_analyze_bm_smoothness.py` 直接跑 ALL PASS；**預存失敗 1 組** `test_replay_gated.py`（5 子測試 FileNotFoundError 缺 round-6 log 數據，與本改動無關，改前改後同狀）。identify 測試本輪通過（17/17）。新增失敗 0。

## 4. 固件與板上 smoke（實測）

- 編譯：Arm GNU 13.3.1，`Debug/` make all＋手動 objcopy。警告均預存（misleading-indentation、未用函數），改動代碼無新增警告。
- 首版固件 `bb1e0f97…`（108,160 B）燒錄後 smoke 發現 bug：`kpisa_t:0.333` 讀回 0.0000——改名後讀取 handler 的 strncmp 長度未跟上（`kpisa_t?` 只比 7/8 字元），寫入被讀取 handler 吃掉；同類 `kp_all?`／`ki_all?`／`kpisa_all?`／`ti_all?`／`ti_v?` 長度亦錯。修全部 `?` 讀取為全長比較，加回歸測試 `test_read_strncmp_lengths_exact`，板上增益先恢復 0 再重燒。
- **現行板上固件 `302772f636468d715ad4b9338e4d928b782cb0fcfb967afc5f4c77f3f92d2b9c`（108,152 B）**，`stm32.flash_file` 帶 SHA 核對、stage=done。回滾固件保留 `Debug/Elder_Lifter_STM32-rollback-6c7bbda2-2026-12-11.bin`（`6c7bbda2…`，104,760 B）。
- 開工板狀態：Geek `homelink-6dec20` 在線（用戶已手動開機），靜止 V=0／H=4584／T=122（與 2026-12-11 關機記錄一致），BM 輸出全 0.0，TF 段 2296；smoke 段 2298（`20261214-093707-00002298.LOG`），首版 smoke 段 2297。
- smoke 逐項（段 2298，時間 HKT）：09:38:24 `pid:1` 三軸 kp/ki/kpisa/ti 全 0.0000、mask=2、pi_form 0、voltage_scale=1.000、lead_trim_h/t=0、h_advance=0、t_done_gate=0；`kp_v:0.011` 後 `kp_all?` = kp_v=0.0110 kp_h=0.0000 kp_t=0.0000（只改 V）；`ki_h:0.022` 後 ki_v=0.0000 ki_h=0.0220 ki_t=0.0000（只改 H）；`kpisa_t:0.333` 後 kpisa_t=0.3330、他軸 0（只改 T）；`ti_v:1.5` 後 ti_v=1.5000、他軸 0；`kp_all:0.004` 三軸一致 0.0040；舊命令 `kpv:0.5` 後 `kp_all?` 仍三軸 0.0040（廢止實證）；`kp_all:0`／`ki_all:0`／`kpisa_all:0`／`ti_all:0` 全恢復 0；09:39:14 `pid:1` 全 0、中性變量核對一致（htrim/ttrim/hadv/tgate=0、voltage_scale=1.000、mask=2、piform=0）。
- 未跑任何軌跡；全程靜止、輸出 0、無 FAULT/WARN。收尾板置中性、未關機。

## 5. 未測項（明標）

- 非零逐軸增益下的運動行為未測（本輪不調增益、不跑 ladder；默認全 0 等價由模型層＋源碼斷言＋默認讀回證明，非軌跡實測）。
- 標準型 `piform:1` 板上切換未測（host 模型等價已測；板上只驗增益存取）。
- T 軸增益生效未測且不應生效（無估計器，強制 0；只驗存取）。
- L4／final test／帶載未跑；獨立驗收 agent 未跑（實施者 smoke 不作驗收結論）。

## 6. 下一步（待用戶裁決）

逐軸增益已就緒但全 0。後續調參（如 V/H 分別給增益再跑 ABAB）須另行預註冊；hadv 劑量、tgate 默認、Chi50 T 早到等既有待裁決項不變。
