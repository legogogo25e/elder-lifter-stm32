# Elder Lifter 實測：面板＋Chi 軌跡（中繼雙收）— 2026-12-08

> 固件：lifter score8，SHA-256 `f493399dd57cf83eb53a063277ae0856adf3d0616143017cff48b739781d16e3`
> （78,360 B）；Geek `1.0.3-beta.d14f6c1`。判分口徑：2026-12-04 凍結驗收
> （commit `981f15a`）。TF log 為主鏈；中繼只作實時對照。
> 進度記錄：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/relay-live-test-2026-12-08.md`。
> Refs #5（中繼／SCORE）、#4（issue 19 down V 不下降）。

## 結論先行

- **面板軌跡：FAIL。Chi 軌跡（Chi50）：FAIL。** Batch 1 仍未通過驗收。
- **中繼兩次全程零丟失**（面板最大跳變 159 ms；Chi 唯一 202 ms 為源頭 BMS
  交錯，TF 同 capture 雙流一致），但按專案規則，實測未通過前不宣稱中繼
  可用作驗收。
- **SCORE／host 交叉核對第 7／8 輪：4／5 mismatch**，三連續零 mismatch 門
  仍未過，SCORE-first 仍不啟用。
- 實測前發生兩次 brownout／code 9 重啟（09:42:03、09:48:39，相隔約 6.5 分鐘）；
  用戶重插電源後，面板＋Chi 兩輪全程無第三次重啟／panic。

## 1. 面板軌跡 — 2026-12-08 09:55–09:58 HKT

軌跡 `(1878,6086,154)→(2042,0,224)→(3391,0,375)→(8022,0,375)→(13958,5403,261)`，
速度 50/50，repeat:1。TF 段 1442（134,245 B）＋1443（239,542 B）；
捕獲 `panel3-capture.log`（2,378 行＝1 header＋2,280 BM＋97 non-BM）；
會話 `live-test-2026-12-08-panel3`。

| 階段 | 時間 | 結果 |
|---|---|---|
| run:1 #1 → home | 09:55:11 → 09:55:21（~10 s） | 停穩 V=1898（+20 ✓）、H=5951（−72，home 段不計分）、T=156（+2 ✓）；V 由 fin 2082 coast 回 1898（−184） |
| run:1 #2 → up | 09:55:46 → 09:56:09（~23 s） | 頂點停穩 V=13963（+5 ✓）、**H=5458（+55 ✗）**、T=265（+4 ✓） |
| 中途 rotate | 09:56:10 | 段 1442 關、1443 開 |
| run:1 #3 → down | 09:57:31 → 09:57:58（~26 s） | 終點停穩 V=1903（+25 ✓）、**H=6061（+38 ✗）**、T=154（0 ✓） |

- home dwell ~25 s、top dwell ~82 s 為協調員輪詢延遲，唔係機器行為。
- down wp4 出現 V 啟動延遲 ~1 s（set target 後 V 輸出 0 約 1 秒，tick 343391
  先開始下降；板端 SCORE seg=8 v_delay=1002）——即 open issue 19 模式。
- down wp2：V 到 2133 後 coast 落 2042 再到 2007（超調 35，輸出 0，無 re-drive）；
  T 喺 wp2 reach 時滯後（T=270 vs 224，+46）。

### 判分（凍結口徑）

| 閘門 | 結果 |
|---|---|
| V 平滑 — 啟動延遲 ≤300 ms | **FAIL**：up wp2 550 ms、down wp4 1002 ms、home 450 ms、final home 301 ms |
| V 平滑 — 停頓 0 | ✓（逐段 pauses 全部 0，panel_score／板端一致） |
| V 平滑 — 整軌 CV ≤0.15 | **FAIL**：analyze_bm overall 0.225（凍結方法；段內 CV 全部 ≤0.033，失敗由跨段速度差異＋段 0 捕獲前靜止期拉高，見附註） |
| V 平滑 — jerk RMS ≤950 | ✓（281.3） |
| 停後無反向 | ✓（host seg 5 旗標為 1671 毛刺 artefact，清毛刺後 V 13963→13962） |
| 落點（V ±100、H ±30、T ±20） | **FAIL**：頂點 H +55、終點 H +38 |
| 同步（最終錨點停穩差 ≤500 ms） | **FAIL**：頂點 spread 1101 ms、終點 spread 3905 ms（host）／3603 ms（板端） |

中間錨點 advance 誤差（host）：up wp2 −26/+27/−2 ✓；up wp3 −358/+1/−48；
up wp4 −534/0/−1；down wp5 +4/+57/+2（H ✗）；down wp4 +239/+80/−16；
down wp3 +565/+3/−8；down wp2 −35/+3/+46（T 滯後）；down wp1 +25/−89/0。

### SCORE／host 交叉核對 — 4 mismatch

1. seg 1「score missing」——已知 host 空段 bug（單行退化段；計劃修復 (a)）。
2. seg 3 err[0]：板端 −358 vs host −410——窗口邊界差 1 行（板端取 reach 當刻
   BM 行 V=3033，host 窗口排除 end_up 當刻行 V=2981）。
3. seg 10 err[1]：板端 +6 vs host +38——板端取 FinishMotion 錨點（H=6029），
   host 取停穩誤差（H=6061）；差值＝FinishMotion 後 H coast +32。
4. seg 10 spread：板端 3603 vs host 3905（Δ302 ms）——H 喺停穩帶邊緣緩慢爬行，
   停穩時刻估計對方法敏感。

其餘逐段數字高度一致：CV 差 ≤0.001、jerk 差 ≤5%、延遲除 seg 2 外完全一致
（seg 2：host 550 vs 板端 500，50 ms＝1 個 BM 採樣量化差，未列入 mismatch）。
另：host seg 2 fin H=265 為 ±10 行中位數窗口 artefact（真實 fin H=27，誤差
−26/+27/−2，容差內）。

### Relay vs TF 對照

- 捕獲 tick 165414→393606；跳變 100: 1948、101: 287（98.1%）；最大 159 ms；
  **零丟失、零非單調**。204 行 V=1671 毛刺。
- TF 1442／1443 **逐頁全讀**；1441 尾部讀兩頁（tick 163512→174426，靜止）；
  14 個錨點抽查逐字節一致；97 條 non-BM 全部對上；BMS 交錯雙流驗證
  （46.57V／46.56V，86%）。
- 評分用 capture-derived 重建檔（`panel3-tf-reconstructed.jsonl`，三錨點映射；
  交叉核對誤差 ≤86 ms），須標明非原生 TF。

## 2. Chi 軌跡（Chi50）— 2026-12-08 10:17–10:19 HKT

軌跡 `(89,4594,128)→(88,26,128)→(863,23,336)→(4010,23,336)`，速度 50/50，
repeat:1。TF 段 1446（108,818 B）＋1447；捕獲 `chi-capture.log`
（1,283 行＝1 header＋1,281 數據行：1,202 BM＋79 non-BM）；
會話 `live-test-2026-12-08-chi1`。

| 階段 | 時間 | 結果 |
|---|---|---|
| run:1 #1 → home | ~10:17:35 → 10:17:45（~10 s） | FinishMotion ver:0, hor:4587, tilt:133；**V 落到 0**（目標 89，誤差 −89，容差內但觸及下限）；H 4587（−7 ✓）、T 133（+5 ✓）；其後 H 漂回 4544（coast −43） |
| run:1 #2 → up | ~10:17:47 → 10:18:16（~29 s） | FinishMotion ver:3954, hor:4, tilt:336；V 其後 creep 至 3993（+39） |
| 中途 rotate | 10:18:28 | 段 1446 關、1447 開 |
| run:1 #3 → down | ~10:18:31 → 10:18:50（~19 s） | FinishMotion ver:95, hor:4568, tilt:126；終點停穩 V=95（+6 ✓）、**H=4703（+108 ✗）**、T=126（−2 ✓） |

### 判分（凍結口徑）

| 閘門 | 結果 |
|---|---|
| V 平滑 — 啟動延遲 ≤300 ms | **FAIL**：up wp3 996／1031 ms（板端／host）、down wp3 400／401 ms；up wp4 板端 300 ms 恰達標（host 650 為窗口 artefact，見下） |
| V 平滑 — 停頓 0 | ✓（逐段 pauses 全部 0） |
| V 平滑 — 段內 CV ≤0.15 | down wp2 0.156（板端）／0.200（host），但巡航樣本僅 11（<20），按 §3 CV 門判 **INCONCLUSIVE**（低置信度）；其餘段 ≤0.033 ✓。V 平滑門整體仍 FAIL（啟動延遲） |
| V 平滑 — jerk RMS ≤950 | ✓（最大 537.6） |
| 停後無反向 | ✓（host 旗標全部為 1671 毛刺 artefact） |
| 落點 | **FAIL**：最終 H +108（FinishMotion 當刻 −26 ✓，其後 coast +134 至 4702） |
| 同步 | **FAIL**：最終 spread 6007 ms（host）；板端 SCORE seg=20 spread 印 −1（settled=111 但 spread −1，板端計算異常，待查） |

中間錨點 advance 誤差：up wp1 −89/−51/+5；up wp2 −88/+9/+5；up wp3
−28/−18/−46（T look-ahead）；down wp4 −17/−19/0；down wp3 +433/−19/0
（V look-ahead）；down wp2 +7/−22/+46（T look-ahead）；down wp1 +6/−26/−2
（reach 當刻 H ✓，+108 係之後 coast）。

**整軌 overall CV／jerk（analyze_bm：CV 2.177、jerk 12869.2）為重建 artefact，
唔係機器量度**：Chi capture 有 143 個重複 mono 時間戳（最多 6 行同一 mono），
重建 uptime 映射將多行壓成同一 uptime，analyze_bm 以 uptime 計速度時分母趨近
0 而爆炸。逐段 panel_score 用 BM tick 為時間，不受影響。

### SCORE／host 交叉核對 — 5 mismatch

1. seg 3 err[2]：板端 −46 vs host −62——T 快速上升時板端內部讀數比 BM 行新
   （同面板 seg 3 同類邊界 artefact）。
2. seg 4 v_delay：板端 300 vs host 650——**窗口起點 artefact（已查明）**：
   mono 528.320 plateau 有 5 行，set-target-4010 行係第 5 行（tick 1583173）；
   host 窗口由 plateau 首行起計，多算 ~350 ms；板端 300＝set-target 行→
   首次 V 位移（tick 1583474，V=894）＝301 ms，板端正確。
3. seg 5「score missing」——已知 host 空段 bug。
4. seg 6 err[0]：板端 +433 vs host +652——mono plateau 邊界 artefact（reach／
   SCORE／下一 set-target 同 mono 549.632；真實最接近誤差為板端 +433）。
5. seg 7 v_cv：板端 0.156 vs host 0.200（Δ0.044 > ±0.02）——CV 估計器真實分歧，
   待查；兩邊都 >0.15，但巡航樣本僅 11（<20），按 §3 此門判 INCONCLUSIVE。

另：host seg 4 fin V=3818 為中位數窗口 artefact（真實 fin 3954，誤差
−56/−19/0）；seg 3 fin 誤用上一段 FinishMotion（mono plateau 所致；wp3 實際
無 FinishMotion）。

### Relay vs TF 對照

- 捕獲 tick 1519042→1639396；跳變 100: 1016、101: 150（97.0%）；**唯一
  202 ms 跳變一次**（tick 1561897→1562099，見下）；其餘最大 168 ms；
  **零非單調**。151 行 V=1671 毛刺（12.6%）。
- 202 ms 跳變為**源頭側 BMS 交錯**：BMS #1（46.53V／85%）夾喺兩行之間，
  lifter 自身 BM 計數跳 202 ms；機器當時靜止喺 home（前後行完全相同），
  無運動數據丟失。TF 1446 兩行逐字節相同（TF 記錄間隔 233 ms；relay 送達
  間隔 168 ms）。中繼無丟失。
- 錨點抽查（TF log.search 逐字節對 capture）：top BM 1585827（V=3954）、
  最終 BM 1639396（V=95/H=4703/T=126）、home／down FinishMotion、202 ms
  缺口兩行、run:1 #3 rx、up finish、repeat finish——**全部一致**；
  6 條 SCORE 行同 capture 逐字節相同。
- 評分用 capture-derived 重建檔（`chi-tf-reconstructed.jsonl`，三錨點映射；
  交叉核對誤差 ≤42 ms），須標明非原生 TF。

## 3. 有效性附註（留待裁決）

Chi 的 202 ms tick 缺口位於 home 段 FinishMotion 後靜止 dwell。
panel_score 實施嘅檢查（tick 差、只計至 fin／repeat finish 嘅運動窗口）
唔納入 dwell 期缺口，判 valid=true；按字面「TF log 內 BM gap >200 ms」
讀法，TF 兩記錄間隔 233 ms 會觸發 INCONCLUSIVE。機器靜止、無運動數據
丟失、評分本身已 FAIL，判分結論不受影響；口徑問題（dwell 期源頭缺口
是否納入有效性）留待用戶裁決。

## 4. 下一步（待用戶排序）

1. done-latch Phase 1 RED（由 WIP commit `0a48fe5` 續跑，先 L1 replay R1–R9）。
2. SCORE 修復 (a) host 跳過空段、(b) 板端 anchor 用清毛刺值；下一輪驗證
   （jerk ±10% 不放寬）。
3. Batch 1 調校：V 啟動延遲（up wp2/wp3、down wp3/wp4）、down wp2 慢速 CV、
   FinishMotion 後 H/V coast（面板 home V −184、終點 H +32；Chi 終點 H +134、
   home H −43）。

## 附註：面板整軌 CV 0.225 成因

凍結方法（analyze_bm overall，同 round 1–6）計 0.225 >0.15，判 FAIL。
成因：(a) 各段 cruise 中位速度差異大（363–1650 counts/s），跨段合併拉高 CV；
(b) 段 0 含 capture 開始前 35 秒靜止期（V=13970、目標 0），1671 burst 令
pause 偵測器 `started` 閂住，計出 21.7 秒假 pause；(c) analyze_bm 清毛刺
上限 4 樣本，5–9 樣本 burst 未清，段內 31 個 ~300–700 ms 假 pause。
panel_score（清毛刺上限 16 樣本，同板端方法）逐段 pauses 全部 0。
