# SCORE 口徑驗證第 5 輪報告（2026-12-07）

- 固件：`/tmp/score7.bin`，commit `ee7b4bc`（「Fix SCORE/host caliber residuals from validation round 4」），SHA-256 `746e86311ec685187030bc7bf27b8897d34f97fd9cc8b652c3c5c5d9c55314a0`，78,296 bytes，text 77740（+264），bss 15496（不變）
- 方法：面板軌跡（wp 60,1878,6086,154 / 30,2042,0,224 / 30,3391,0,375 / 30,8022,0,375 / 30,13958,5403,261；speed 50,50；repeat:1），每輪 `log.rotate` 切新段，運行中不讀當前段，完成後 `log.rotate` 關段再提取，`panel_score.py --json` 評分；host 側由我用 `panel_score.py` 獨立重跑（`/tmp/score7_runN_recheck.json`），mismatch 清單與執行子代理報告完全一致
- 完成判定：三輪均無 `stop:1`；無字面 `repeat finish` 行，以 `repeat move up finish` + `repeat stand finish` + FinishMotion + 終端 SCORE 判定完成；`run:1` 每輪發送 3 / 2 / 2 次
- **門檻未達成：mismatch 1 / 3 / 1，連續 3 輪零 mismatch 的採用門仍未達成，SCORE-first 調參不啟用。**（第 4 輪為 3 / 4 / 3，有改善，但未過門）

## 逐輪數據

### Run 1 — TF 段 1223（184,318 B，11:56–11:58 HKT）

- BM 行數 1,184；SCORE 行 6 條（device seg 1–6）；tick 單調、motion gap >200 ms 無；BMS 46.96 V / 0.00 A / 87%
- V 全軌 CV 0.144、jerk 247.5、pauses 2（600 ms）
- 終端錨點 settle err V −45 / H −58 / T −3（V 14003，H 5461，T 264）
- **mismatch 1 項：seg 1，field `segment`，score present，host missing**

Device SCORE 行（run 1）：

```
SCORE,seg=1,tgt=1878/6023/154,v_delay=-1,v_cv=0,v_jerk=0,v_pauses=0,v_pause_ms=0,v_n=0,err=81/14/-2,settle=95/696/95,spread=-1,fin_err=81/33/-2,settled=111,glitch=0
SCORE,seg=2,tgt=1878/6023/154,v_delay=-1,v_cv=0,v_jerk=0,v_pauses=0,v_pause_ms=0,v_n=0,err=81/14/-2,settle=-1/-1/-1,spread=-1,fin_err=9999/9999/9999,settled=000,glitch=0
SCORE,seg=3,tgt=2042/0/224,v_delay=-1,v_cv=0,v_jerk=0,v_pauses=0,v_pause_ms=0,v_n=0,err=-83/85/0,settle=63/-1/7054,spread=-1,fin_err=9999/9999/9999,settled=101,glitch=0
SCORE,seg=4,tgt=3391/0/369,v_delay=400,v_cv=34,v_jerk=58,v_pauses=0,v_pause_ms=0,v_n=16,err=-450/7/-47,settle=-1/222/-1,spread=-1,fin_err=9999/9999/9999,settled=010,glitch=0
SCORE,seg=5,tgt=8022/0/369,v_delay=0,v_cv=14,v_jerk=116,v_pauses=0,v_pause_ms=0,v_n=22,err=-538/6/-8,settle=-1/73/1274,spread=-1,fin_err=9999/9999/9999,settled=011,glitch=0
SCORE,seg=6,tgt=13958/5403/261,v_delay=0,v_cv=15,v_jerk=87,v_pauses=0,v_pause_ms=0,v_n=35,err=47/57/4,settle=6433/7134/7534,spread=1101,fin_err=45/40/18,settled=111,glitch=1
```

### Run 2 — TF 段 1226（157,464 B，12:13–12:15 HKT）

- BM 行數 979；SCORE 行 6 條（device seg 7–12）；tick 單調、motion gap >200 ms 無；BMS 46.94 V / 0.00 A / 87%
- V 全軌 CV 0.122、jerk 440.2、pauses 14（5,254 ms）
- 終端錨點 V 14015，H 5448，T 268
- **mismatch 3 項：seg 0 `v_delay` score 0 / host 951；seg 0 `v_pauses` score 2 / host 7；seg 4 `v_jerk` score 89 / host 104.1**

Device SCORE 行（run 2）：

```
SCORE,seg=7,tgt=1878/6023/154,v_delay=0,v_cv=35,v_jerk=605,v_pauses=2,v_pause_ms=750,v_n=48,err=-143/-70/6,settle=9206/4751/3650,spread=5556,fin_err=7/-70/4,settled=111,glitch=2
SCORE,seg=8,tgt=1878/6023/154,v_delay=-1,v_cv=0,v_jerk=0,v_pauses=0,v_pause_ms=0,v_n=0,err=-145/-70/4,settle=-1/-1/-1,spread=-1,fin_err=9999/9999/9999,settled=000,glitch=0
SCORE,seg=9,tgt=2042/0/224,v_delay=400,v_cv=0,v_jerk=0,v_pauses=0,v_pause_ms=0,v_n=0,err=-40/5/-10,settle=2930/-1/6434,spread=-1,fin_err=-40/5/-8,settled=101,glitch=0
SCORE,seg=10,tgt=3391/0/369,v_delay=0,v_cv=13,v_jerk=29,v_pauses=0,v_pause_ms=0,v_n=20,err=-362/2/-46,settle=-1/103/-1,spread=-1,fin_err=9999/9999/9999,settled=010,glitch=0
SCORE,seg=11,tgt=8022/0/369,v_delay=0,v_cv=11,v_jerk=89,v_pauses=0,v_pause_ms=0,v_n=21,err=-553/2/-7,settle=-1/72/1273,spread=-1,fin_err=9999/9999/9999,settled=011,glitch=0
SCORE,seg=12,tgt=13958/5403/261,v_delay=0,v_cv=16,v_jerk=94,v_pauses=0,v_pause_ms=0,v_n=36,err=57/44/8,settle=6632/6932/7433,spread=801,fin_err=57/44/18,settled=111,glitch=1
```

### Run 3 — TF 段 1229（237,579 B，12:32–12:33:56 HKT）

- BM 行數 1,512；SCORE 行 6 條（device seg 13–18）；tick 單調、motion gap >200 ms 無；BMS 46.91 V / 0.00 A / 86%
- V 全軌 CV / jerk 為 null（見下「Run 3 回位異常」：V 全程幾乎未移動，`analyze_bm` cruise 樣本為 0）；V pauses 0（0 ms）
- 終端錨點 settle err V +36 / H −59 / T +2（V 13922，H 5462，T 259），輸出全 0.0
- **mismatch 1 項：seg 0 `spread` score 1301 / host 5207**
- 提取頁 p01–p30 已核對（closed_bytes 一致、bad_json 0、uptime/tick 回退 0；V=1671 共 223 行，含 3–5 樣本連續串）

Device SCORE 行（run 3）：

```
SCORE,seg=13,tgt=1878/6023/154,v_delay=802,v_cv=0,v_jerk=0,v_pauses=0,v_pause_ms=0,v_n=0,err=12137/8/5,settle=897/5201/3900,spread=1301,fin_err=12137/-22/3,settled=111,glitch=9
SCORE,seg=14,tgt=1878/6023/154,v_delay=401,v_cv=13,v_jerk=191,v_pauses=0,v_pause_ms=0,v_n=48,err=494/8/3,settle=-1/45/45,spread=-1,fin_err=9999/9999/9999,settled=011,glitch=0
SCORE,seg=15,tgt=2042/0/224,v_delay=-1,v_cv=0,v_jerk=0,v_pauses=0,v_pause_ms=0,v_n=0,err=-98/71/-4,settle=519/-1/6826,spread=-1,fin_err=9999/9999/9999,settled=101,glitch=0
SCORE,seg=16,tgt=3391/0/369,v_delay=400,v_cv=12,v_jerk=40,v_pauses=0,v_pause_ms=0,v_n=17,err=-429/5/-48,settle=-1/222/-1,spread=-1,fin_err=9999/9999/9999,settled=010,glitch=0
SCORE,seg=17,tgt=8022/0/369,v_delay=0,v_cv=13,v_jerk=118,v_pauses=0,v_pause_ms=0,v_n=22,err=-576/5/-2,settle=-1/73/1474,spread=-1,fin_err=9999/9999/9999,settled=011,glitch=0
SCORE,seg=18,tgt=13958/5403/261,v_delay=0,v_cv=12,v_jerk=74,v_pauses=0,v_pause_ms=0,v_n=36,err=-35/57/0,settle=6540/6933/7733,spread=1193,fin_err=-35/57/17,settled=111,glitch=0
```

## 逐段 device/host jerk 對照（18 段）

| run | seg 0 | seg 1 | seg 2 | seg 3 | seg 4 | seg 5 |
|---|---|---|---|---|---|---|
| 1 | 0 / None | 0 / None | 0 / None | 58 / 59.5 | 116 / 111.4 | 87 / 86.9 |
| 2 | 605 / 581.7 | 0 / None | 0 / None | 29 / 30.0 | **89 / 104.1** | 94 / 99.3 |
| 3 | 0 / None | 191 / 181.2 | 0 / None | 40 / 42.6 | 118 / 107.7 | 74 / 75.6 |

17 / 18 段在 ±10% 內；例外為 run 2 seg 4（−14.5%）與 run 3 seg 4（+9.6%，剛在門內）。Cruise 計數（v_n）全部一致；CV 全部在 0.02 內一致。

## 殘留 mismatch 根因分析

### 1. Run 1 seg 1「segment present / host missing」——機制已確認

- Host 段表：[0] home（1878/6023/154）、[1] **重複 home 目標**（1878/6023/154）、[2] 2042、[3] 3391、[4] 8022、[5] 13958。重複 home set-target 來自 repeat 邏輯設定 WP1 兩次（回位階段一次、上行階段起點一次）。
- Device seg 2（重複 home 段）發出 SCORE（`err=81/14/-2`，`settled=000`，`v_n=0`），但 host 在兩次相同 set-target 事件之間完全沒有 BM 行，無法評分。Device 從零歷史樣本發出（err 為瞬時位置）。
- 擬議修復（未決定、未實施）：device 在 `sc_hist_n==0` 時跳過 `sc_emit()`；或 host 在比對中跳過零 BM 行段。現建議 device 側跳過（零樣本的 SCORE 行不帶任何信息）。

### 2. Run 2 seg 0（v_delay 0 vs 951；v_pauses 2 vs 7；jerk 605 vs 581.7）——部分已解釋

Device seg 7：`v_delay=0, v_cv=0.035, v_jerk=605, v_pauses=2 (750 ms), err=[-143,-70,6], settled=111, settle=[9206,4751,3650], spread=5556, fin_err=[7,-70,4], glitch=2`。
Host seg 0：planned [12125,561,110]，三軸均 traveled，start_tick 1155478；settle V tick 1164690 err −143、H tick 1160233 err −70、T tick 1159132 err +6；spread_traveled 5558；`v_start_delay_ms=951`；cv 0.034；jerk 581.7；pauses 7（13,616 ms）；cruise n 48；median vel 1523.3。
Device 算法在 host 窗口上的仿真（`/tmp/repro_device.py`）得 v_delay 951、jerk 581.3、pauses 7、err [−145,−70,6]——與 host 一致，不與 device 一致。故 device 歷史與 host 窗口在此段不同。

- **Pauses（2 vs 7）：已由 emit 截斷解釋（已驗證）。**Host 窗口截斷於 +10500 ms 得 pauses 2；截斷於 +11000 ms 得 settled [1,1,1] 且 pauses 2。多出的 5 個 host pause 發生於 device 已在 trailing settle（約 9.7 s）emit 之後的 post-settle stand 期間（V 靜止於 err −143，超出 ±100 容差，間歇 1671 glitch 把低速段切碎）。Host 窗口延至下一 plan（約 25 s 窗口，249 行）。
- **v_delay（0 vs 951）：前緣 glitch 假說，未能復現。**Device v_delay=0 要求其首個 cleaned 歷史樣本偏離 median-of-3 起點 ≥3 counts，而起點中位數約 14003——即首樣本為 1671 前緣。測試：窗口前加 1× 或 2× 1671 樣本得 v_delay 300/400（2× 時 med3 變 1671、cruise 消失）；前加 1×14003 得 1051；窗口 ±1 樣本平移得 1051 或 951。均未復現 0。代碼事實：`sc_open()` 在 `b1_plan()` 末尾（line 526）調用，與同一 `SetTarget` 調用內的 set-target printf（lines 548–590）相隔微秒級，不是 500 ms——故調用順序解釋不了約 500 ms 的歷史/窗口偏移。Set-target printf 的 uptime 等於 BM 行 423 的 uptime（1858570）；其前行 417–418 讀 V=1671，行 419–422 讀 V=14003。Device V settle_ms 9206 vs host 9212（僅差 6 ms），亦不支持 500 ms 歷史偏移。餘下候選為競態：同一 Update 內 BM printf 與 `sc_update()` 歷史存儲（line 841）之間，編碼器輪詢可能更新 `current_position`，使存入的首樣本成為 BM 行未顯示的 1671。**此為假說，未證實。**
- **Jerk（605 vs 581.7）：未能復現。**+10500/+11000 ms 截斷仿真得 jerk 581.3，不是 605。
- 曾考慮的原則性修復（僅提案）：v_delay 雙側改用「連續兩樣本偏離 ≥3」規則——單樣本偏離與 glitch 無法區分，真正運動會持續。

### 3. Run 2 seg 4（v_jerk 89 vs 104.1）——未解

Device seg 11：`v_delay=0, v_cv=0.011, v_jerk=89, v_pauses=0, v_n=21, err=[-553,2,-7], settled=[0,1,1], fin_err=9999/9999/9999`（無 FinishMotion——look-ahead 提前推進），glitch 0。
Host seg 4：planned [4903,2,41]，traveled [True,False,False]；v_start_delay 0；cv 0.012；jerk 104.1；pauses 0；cruise n 21；median vel 1380.0；V settle None。Host 窗口仿真：jerk 104.0、cv 0.013、n 21——與 host 一致。窗口 34 行（i0=792–825），V 3084→7469，tick 差全為 100/101 ms，零 1671 樣本。
已測試並排除：窗口兩端 ±1 樣本平移（均得 104.0）；任意位置單樣本刪除或複製（無一復現 jerk ≈89 且 n=21）；系統性 device-dt 偏差（dt+17 ms/step 擬合得 88.9，但 17/18 段在 ±10% 內，故無系統偏差；翻轉全部 tick 取整的仿真爆至 jerk 1217–1685，不合物理）；隨機單樣本 ±50–120 counts 擾動（300 次試驗：282 有效試驗中 0 次落入 [85,93]，擾動後 jerk 中位 1282.8——擾動多使 jerk 暴增，故該模型被否決）。
**結論：device 歷史必定在數值上與 BM 行不同，但差異方式無法僅從 log 復現。**任何此處修復必須以新固件實跑驗證，不能靠離線擬合。

### 4. Run 3 seg 0（spread 1301 vs 5207）——機制已識別

Device seg 13：`settle=[897,5201,3900]`，spread 1301 = 5201−3900（僅 H、T）。Host seg 0：settles V tick 2262591（pos 14015，err +12137）、H tick 2267798（pos 6031，err +8）、T tick 2266496（pos 159，err +5）；spread_traveled 5207（V、H、T 均 traveled；planned [12137,575,113]）；start_tick 2262591；v_start_delay None。Host 窗口仿真：v_delay None、jerk None、pauses 0、err [12137,8,5]、settled [1,1,1]、settle_ms [0,5207,3905]——與 host 一致。
Device spread 排除 V，意味 device 的 V median-of-3 起點為 1671（|1878−1671|=207 < 500，故 V 判不 traveled），而 host 的 seg_start 為 14015（窗口 index 1 的 1671 被當作 interior 清除）。Device 歷史顯然以 ≥2 個前緣 1671 樣本開頭（跨段起點的 burst；seg 13 glitch=9），使其 med3 被污染而 host 未被污染。與 run 2 seg 0 同屬「段起點前緣 glitch」類。另 device V settle_ms=897（首個 14015 處的 clean 500 ms 段約 897 ms 後才出現，與段初頻繁 1671 burst 一致）。
擬議修復方向（未決定、未實施）：強化段起點估計以抵抗前緣 1671 burst——候選為前緣 glitch 規則（雙側一致：短首 run（≤4）後接長穩定 run（≥10）時以其值取代）與/或 v_delay 雙連續樣本規則；另候選為 host 在 simulated emit 點截斷 smoothness 窗口（見下）。

## Run 3 回位異常（控制/任務問題，非 SCORE 口徑）

- 回位階段 V 從未下降，全程停在 14015（輸出 0.0，誤差 −12137）；H/T 正常回位。FinishMotion `ver:14015, hor:6001, tilt:157`。
- 後果：上行階段 V 已在全部目標之上（僅 13958 目標略高於 14015），V 全程只移動約 92 counts（14015→13922），故全軌 V CV/jerk 為 null——`analyze_bm` 在 axis 1 三個段中 cruise 樣本均為 0，非分析器缺陷。
- 另：host seg 5 `post_fin_nonzero_out_rows=4`，`post_fin_reverse_axes=[1,0,0]`（V 在 FinishMotion 後反向）；host seg 1（device seg 14）有 BM 行（i0=486–568），與 run 1–2 不同，其 v_start_delay 449 vs device v_delay 401（差 48 ms，低於 200 ms 門檻，無 mismatch）；host seg 5 settle spread 1194 vs device 1193（差 1 ms，無 mismatch）。
- **此異常待另行調查（控制/任務），不屬本輪 SCORE 口徑修復範圍。**

## 擬議下一輪修復集（提案，未決定、未實施）

1. **Device 跳過零歷史 emit**：`sc_hist_n==0` 時跳過 `sc_emit()`（run 1 seg 1 重複 home 零長段）。
2. **Host 在 simulated emit 點截斷 smoothness 窗口**：按 device 的 trailing-settle（或 fin+3000 ms）規則在 host 窗口上仿真 emit 行，`v_seg_smoothness`（cv/jerk/pauses）只評至該行，post-settle stand 樣本不再計 pause（run 2 seg 0：截斷仿真已驗證 pauses 2 與 settled 111 一致）。err/settle 不受影響（settle 先於 emit）。
3. **前緣 glitch 規則（雙側一致）**：`sc_clean` 與 host `despiked` 同步加入——首 run 短（≤4）且次 run 長而穩定（≥10）時以次 run 值取代首 run。修復 med3 起點（run 3 seg 0 spread）與 v_delay 前緣觸發（run 2 seg 0）；運動中段不觸發（次 run 不長）。
4. **v_delay 雙連續樣本規則（雙側，作為 3 的替代或補充）**：要求連續兩樣本偏離 ≥3 才計 v_delay；單樣本偏離與 glitch 無法區分。
5. **Seg-4 jerk 抖動**：17/18 段在門內、1 段 −14.5%、1 段 +9.6%（反向），呈隨機估計抖動而非系統偏差。原則性候選為**每 Update 單一位置/時刻快照**，由 BM printf 與歷史存儲共用，使 device 歷史與 BM log 嚴格一致——但這會改動 BM 採樣時刻（約 ≤9 ms），觸及凍結 oracle 的 BM 輸入，需另行裁決，**不應**以放寬 jerk ±10% 門檻來過門。

## 下一步

1. 裁決並實施上述修復集（只改 SCORE 統計與 `panel_score.py` 口徑，不改控制行為；RAM：bss 15496/20KB，新增緩衝須靜態並複核）。
2. 重建（記錄 text/bss）、commit（`Refs #5` + issue comment）、push 後遠端 diff 核對、燒錄、冒煙測試。
3. 重跑 3 輪驗證（面板軌跡，`log.rotate` 每輪切段，`/tmp/score8_runN.log`）；門檻為連續 3 輪零 mismatch，方可採用 SCORE-first 調參。
4. 另行調查 run 3 回位 V 不下降（停 14015、輸出 0.0）與 seg 5 FinishMotion 後 V 反向。

## 證據文件

- `/tmp/score7_run1.log`（TF 1223）、`/tmp/score7_run2.log`（TF 1226）、`/tmp/score7_run3.log`（TF 1229）
- `/tmp/score7_runN_recheck.json`（獨立重跑，與執行報告 mismatch 清單一致）
- `/tmp/score7_run3_p01.txt`–`p30.txt`（run 3 提取頁）
- `/tmp/repro_device.py`（device 算法仿真：cap-16 清洗、trailing anchor、median-of-3 起點、settle-based err）
- 固件 `/tmp/score7.bin`（SHA-256 `746e86311ec685187030bc7bf27b8897d34f97fd9cc8b652c3c5c5d9c55314a0`）

Refs #5
