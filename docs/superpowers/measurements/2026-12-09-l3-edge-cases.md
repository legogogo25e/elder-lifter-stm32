# L3 邊界測試 E1–E5 報告（2026-12-09）

日期：2026-12-09 10:06–10:16 HKT。Refs #4。
用戶 10:06 選擇先做 L3。定義：plan
`docs/superpowers/plans/2026-12-07-done-latch-glitch-plan.md` §1.3/§3.3。
固件：默認 `ee68106d4b6eb2348403b07440834403175887357b57c3b1ae7c52958969a798`
（含 TEMP glitch 注入鉤子、不含 freeze 鉤子；本批未燒錄、未改代碼/參數，
E1 重啟後 BUILD 行 `elder-batch1-vmaster`）。
方法：中繼優先（AGENTS.md §10），逐案 relay 捕獲全查解析（全部 BM 與事件行），
非抽查；TF 每案 rotate 備份，未拉 TF。捕獲：
`hidden_files/l3-edge-2026-12-09/captures/`（goals 工作區）。

## 結論先行

- E1 power-up INIT **PASS**：重啟後 INIT 完成前 seg 被拒
  （`PLAN REFUSED: no gated start`），無運動；其後首次 seg 落點 3000。
- E3 ambiguous zone **PASS（可觀測口徑，限制見下）**：V dwell 1691
  注入 3×1671 輸出全程 0、位置回 1691；dwell 1537 注入同樣無運動。
  false-accept 可觀測值 0。字面 gate age 在 dwell 探針因中繼批量延遲
  未能直接量到，attempt1 接近段 `GLITCH BLIND CUT age=3` 證明
  D0 區內 3 樣本 burst 被拒（age 累至 3）。
- E2 genuine large displacement（軟件等效）**PASS**：巡航中注入
  真值+2000 常量 20 樣本 → `FAULT V N_FAULT`，probe seg 被拒
  （fault latched），stop 清除後續跑落點 2309。兩輪均在 FAULT 處
  出現一處 204 ms BM tick 缺口（見異常），已按 §10 重跑一輪，
  結果一致。
- E4 wrap：引用 Phase 2 step 0 verdict（commit `e6460b1`，無 wrap、
  線性差值），不重跑。
- E5 retention/power-loss：未 live 測運動中途斷電（無法遠程恢復
  通電，需用戶現場操作），引用昨晚靜止關電源觀察＋Phase 0
  retention＋代碼路徑，見下。
- 未進入 a4/Batch 2b/L4/Phase 4。測後冒煙 seg 落點 2590、無 FAULT，
  板靜止輸出 0（固件未更換，仍 ee68106d）。

## 逐案判定表

自然 1671 為捕獲內 V=1671 BM 行數（含注入行，單獨列出供參考）。

| 案 | TF | 關鍵證據 | BM/最大 tick 間隔 | 1671 行 | 判定 |
|---|---|---|---|---|---|
| E1 | 1621 | BUILD 後 debug:1+seg:3000 → `PLAN REFUSED: no gated start`；拒後 BM tick3007 V=2344/H=6008/T=373 輸出 0；再 seg 落點 ver:3000（DONE rem=0） | 137/156ms | 14 | **PASS** |
| E3 attempt1 | 1622 | driver bounds 寫錯觸發 safety stop（歸檔）；其後接近段注入 3×1671 → `GLITCH BLIND CUT V tick=26788 rem_along=238 rem_pred=65 v_along=573 age=3`；dwell1500 age probe 因中繼批量延遲錯過窗、probe 被接受 | 121/160ms | 20 | 歸檔（age 證據） |
| E3 | 1623 | seg→1691 dwell 注入 3×1671：3 行 BM V=1671 輸出 0、前後真值 1691；seg→1537 dwell 注入 3×1671 無運動；其後 seg:2300 落點 DONE rem=-31（真值 2331，Finish 行為自然 1671 行） | 172/157ms | 46 | **PASS**（可觀測） |
| E2 attempt1 | 1624 | 巡航 V≈6684 注入 8684×20 → `FAULT V N_FAULT -3517 104036`；probe `REFUSED: fault latched`；stop 清除續跑 2318。FAULT 處 204ms 缺口，按 §10 重跑 | 251/204ms | 41 | 歸檔（缺口重跑） |
| E2 | 1626 | 巡航 V=6589 注入 8589×20 → `FAULT V N_FAULT -3743 221386`；FAULT 後 BM 輸出 0；probe `REFUSED: fault latched`；stop 清除續跑 DONE rem=-9（2309） | 465/204ms | 58 | **PASS**（缺口披露） |
| 冒煙 | 1627 | seg:2600 落點 ver:2590、DONE rem=10、無 FAULT（首發 start-jump/stale 拒絕後重試成功，見異常） | 96/157ms | 23 | PASS |

TF 1625 為 bridge 中斷期間 rotate 的空段（無測試），1620 為開工前段。

## 逐案要點與等效性/限制

### E1
Geek SWD `swd.connect`→`swd.reset`（sysreset）→`swd.disconnect`
重啟 lifter 板（Geek 本身未斷）。driver 見 BUILD 行即發
`debug:1`，約 0.12 s 後 `seg:3000,6008,373,50`；板端解析後回
`PLAN REFUSED: no gated start`（INIT 5 樣本未完成、gate 未 armed），
無 set target、無輸出。開 `actuator_debug:1` 後 BM 位置與重啟前
真值一致（2344，注：重啟前最後 BM 行為自然 1671 毛刺行，真值以
拒後 BM 及開工 probe 2344 為準）。INIT 完成後同 seg 被接受，
plan start 為 gated 值（落點 3000、rem=0；b1_start 無打印，
以拒後靜止位置＋落點反推，±10 內）。

### E3
判定方法先行說明：dwell 真值在 1671 附近時注入值與真值接近，
BM 只顯示 raw，gate 是否接受字面不可分辨；故以三路證據判定
false-accept（gated 被拉到錯誤值/按毛刺運動）：
(1) dwell 1691（|1691-1671|=20）注入 3×1671，輸出全程 0、
注入前後真值同為 1691，無運動——即使接受，gated 偏差 ≤20；
(2) dwell 1537（|1537-1671|=134>100，known-bad 規則拒絕區，
且 ≤D0=580 屬 plan 定義 ambiguous zone）注入無運動、
其後 seg 正常落點；
(3) attempt1 接近段真值約 1909 下行中注入 3×1671，
`BLIND CUT age=3` 直接證明三樣本全被拒、age 累至 3 才盲切，
落點約 1715。
限制：dwell 1537 的 age probe（第 3 行注入 BM 後即發 seg，
期望 `PLAN REFUSED: stale age=3`）兩次均因中繼批量交付
（BM 行成批到達、probe 解析時真值樣本已恢復 age）被接受，
字面 age 未在 dwell 量到；±100 內靜止 dwell 的字面接受率
仍不可分辨（代碼分析：pred 與 1671 差 ≤100 時 consistency
規則接受，偏差有界 ≤100＝V 容差）。可觀測 false-accept=0，
據此判 PASS 並披露上述限制；若用戶要求字面接受率，須另設
可量測方法（如 TEMP age 打印，屬改代碼，另行批准）。

### E2（軟件等效，非手動移軸）
方法：V 下行巡航（6589，vout -50）注入常量 8589（真值+2000）
20 樣本。等效之處：gate 看到的 raw 輸入與「運行中軸被大位移
後編碼器讀數跳變 >D0 並持續」相同——跳變量 2000 > allowance
上限 2×D0=1160，常量軌跡不滿足 candidate resync 的方向運動
條件，age 累至 N_FAULT=15 觸發 FAULT，與 I9 的區別是非已知
壞值（非 1671）的大位移。不等效之處：真手動移軸（斷電移軸
再上電）走 INIT 路徑（新位置被 INIT 接受為 gated 起點，
不 FAULT），本測不覆蓋該路徑；注入期間真軸繼續下行，
FAULT 後真值約 3580，stop 清除後按舊 plan 續跑至 2309
（已知行為）。未撞機械限位、未物理堵轉。FAULT 時序：
ARM 後約 1.68 s（tick 219433 附近注入、221386 FAULT，
含 ARM 解析延遲），輸出歸零，probe seg 被拒證明 latch，
非無限靜默拒絕、未按移位讀數運動（注入行 vout 由 -50 轉 0）。

### E4
引用 `docs/superpowers/measurements/2026-12-08-done-latch-phase2-step0-wrap-verdict.md`
（commit `e6460b1`）：V/H 全行程遠小於 65536、T 12 位窗口
遠離邊界，gate 用線性差值。本批未重跑。

### E5
未 live 測運動中途斷電：斷電後無法遠程恢復通電（需用戶現場
操作），按任務約束不做。已有證據：(1) 昨晚靜止狀態 SWD
delay-off timer 關電源，BM 停、無異常運動（L2 報告
2026-12-08-l2-i10-i14.md，TF1615 前後）；(2) Phase 0 空載
retention：settle 後 60 s dwell 三軸漂移 0（報告
2026-12-07-retention-empty-load.md），輸出歸零後無重力下滑；
(3) 代碼路徑：零占空比為滑行（無動態制動，AGENTS.md §1），
斷電即輸出消失、軸靠摩擦/保持力停住，與 retention 觀察一致；
auto-off 定時器（3600 s）與 delay-off 為既有斷電路徑。
運動中途斷電的滑行距離未量測，記為未測項；如需 live 測，
須用戶現場可恢復通電時另行安排（空載）。

## 中繼健康與異常

- 開工：Geek `homelink-6dec20` online，lifter 已通電
  （V=2344/H=6008/T=373 輸出 0），relay session open，
  `ser_dropped=0`、`tap_timeout_dropped=0`、TF
  `dropped_records=0`、`queue_overflow_dropped=0`；
  panic 記錄仍為舊 seq=1（約 16:06），本批無新 panic/brownout。
- `snoop_dropped` 開工後由 0 增至 266533（無消費者期間的
  snoop 計數；ser/tap/TF 計數全程 0，捕獲 BM 連續性以
  tick 間隔為準，見判定表）。
- E2 兩輪各一處 204 ms BM tick 缺口，均在 FAULT 打印處
  （attempt1 tick103885→104089；重跑同類），無缺 BM 行
  （間隔為單一延遲 Update，非丟行）；已按 §10 重跑一輪，
  兩輪結論一致，不再無限重跑，缺口如實披露。
- E2 attempt1 執行中 VM 服務重啟，driver 結果行丟失但捕獲
  完整；其後 relay bridge 進程消失，已按既有 key/token 文件
  重啟 bridge 並重開 session（token 未寫入報告/文件）。
- 自然 1671 毛刺頻繁（各捕獲 14–58 行），曾致 seg 首發
  `PLAN REFUSED: stale gated start age=5`（E2 重定位、冒煙），
  重試即接受；冒煙首發另有 `start jump V gated=2309
  prev_end=6043`（FAULT 段 seg-end 快照為注入期 gated 值），
  重試接受。均為已知 gate 行為，非本批回歸。
- E3 attempt1 driver bounds 錯誤觸發 safety stop，已歸檔
  並修正後重跑；該輪 BLIND CUT age=3 用作 E3 age 證據。

## 最終狀態

板上固件 ee68106d（未燒錄更換），冒煙 seg 落點 2590、
輸出 0、無 FAULT；relay session open，TF 段 1627 記錄中。
L3 完成，停步等用戶決定（a4/Batch 2b/L4/Phase 4 未進入；
TEMP glitch 鉤子保留待 Phase 4 拆除）。
