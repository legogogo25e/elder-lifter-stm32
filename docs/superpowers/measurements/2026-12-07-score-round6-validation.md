# 第 6 輪 SCORE 驗證報告（2026-12-07）

## 1. 驗證目標與固件

- 目標：驗證修復 A（自動關機保活）＋修復 B（home 段排除）後，SCORE／主機是否連續 3 輪零 mismatch（採用門）。
- 固件：score8，`/tmp/score8.bin`，SHA-256 `f493399dd57cf83eb53a063277ae0856adf3d0616143017cff48b739781d16e3`，78,360 字節，text 77,804（較 score7 +64），bss 15,496（不變）。
- Commit：`1c9c551`（修復 A）、`69675c7`（修復 B），均已 push 並遠端 diff 核對 SYNC_OK，issue #5 已留 comment。
- 燒錄：2026-12-07 約 13:35，`swd.connect → stm32.flash_file → flash_status 輪詢到 done → swd.disconnect`。冒煙通過：`debug:1` 有回應、無 assert、`BUILD elder-batch1-vmaster`。
- 控制邏輯與參數不動（tuning7 控制）。

### 修復 A — 自動關機保活（commit `1c9c551`）

- 根因：`LIFTER_AUTO_OFF_SEC=3600`，`Lifter_Auto_Off_Update()` 只在開機、按鍵、面板指令調用；UART debug 指令不重置，agent 長時間分析期間板靜止 1 小時即斷電（2026-12-07 已發生兩次）。
- 改法：`Core/Src/Debug_Serial.c` 的 `Debug_Serial_Handler` 入口調用 `Lifter_Auto_Off_Update()`，任何 UART 指令都重設計時器。關機時長與其他邏輯不變。

### 修復 B — home 段排除（commit `69675c7`）

- 板端：`Actuator_Control.c` 新增 `sc_suppress_next` 旗標，`ActuatorSystem_SetTarget`（init variant）開段前置位；`sc_open()` 發出上一段 SCORE、段號 +1 後，若旗標置位則不啟用該段（不 emit SCORE）。init variant 開的段為 repeat home 段及單步／`seg:` 診斷段，均在測試範圍外。`sc_emit()` 在 `sc_hist_n < 2` 時跳過（零歷史空段不 emit）。
- 主機：`tools/panel_score.py` 以每次 `repeat run start` 後的第一個 set-target 標記 home 段，段表照列（標 `home(excluded)`）但不計分／不比對。比對改為按有效目標順序走訪配對 SCORE 行，使舊固件 log（有 home SCORE）與新固件 log（無 home SCORE）都能對齊。全軌 V 平滑仍含 home，未改（凍結 oracle 變更須另行批准）。
- 離線重計（第 5 輪舊 log＋新主機）：mismatch 1/3/1 → 0/1/0，唯一剩項為 run 2 seg 4 v_jerk（89 vs 104.1）。

## 2. 執行

- 方法：面板軌跡全軌 repeat（home→up→stand→down，至字面 `repeat finish`），wp `60,1878,6086,154 / 30,2042,0,224 / 30,3391,0,375 / 30,8022,0,375 / 30,13958,5403,261`，speed 50,50，repeat:1；每輪 `log.rotate` 切段。
- 三輪皆全軌完成，無中途停止、無 `stop:1`。

| 輪 | TF 段 | 檔名 | 位元組 | 時段 | BM 行 | SCORE 行 | home 到達 | up 完成 | repeat finish |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1233 | 20261207-133630-00001233.LOG | 295,398 | 13:36:30–13:39:38 | 1,878 | 8 | 13:37:02 | 13:37:52 | 13:38:56 |
| 2 | 1235 | 20261207-134250-00001235.LOG | 317,600 | 13:42:50–13:46:13 | 2,023 | 8 | 13:43:30 | 13:44:27 | 13:45:35 |
| 3 | 1236 | 20261207-134613-00001236.LOG | 307,453 | 13:46:13–13:49:29 | 1,956 | 8 | 13:46:27 | 13:47:38 | 13:48:42 |

- 提取（AGENTS.md §9 第 8 項）：逐頁 `log.read` 合併為單一檔案後一次驗證——總位元組數 == closed_bytes、逐行 JSON 全部合法、tick 單調、無 >200 ms 運動缺口；驗證輪執行全查＋抽查關鍵行（段首／段尾、全部 FinishMotion 前後、全部 SCORE 行）。
- 提取事故與修正（已在評分前全部修妥）：
- run 1：第 26 頁重讀發現 12 個 BM 序號誤抄（以 `log.search` 仲裁修正）；第 32 頁 +18 字節誤植修正。修正後全檔 BM 序號嚴格遞增、無重複。
- run 2：提取中途 VM 重啟、/tmp 被清空，已在 `~/workspace/score8_run2.log` 逐頁重讀重建，位元組數核對一致。
- run 3：第 31 頁一處抄寫錯位修正；源頭重複行 `BM,603373`（兩行，uptime 3046373／3046476）屬源頭原貌，保留。
- 三段皆無 BUILD 行（BUILD 只在開機打印，段開始前已印出；固件歸屬以燒錄記錄為準）。段內 `segment_end` 行皆無，段尾為 repeat 結束後的靜止 BM。
- 證據：`/tmp/score8_runN.log`、`/tmp/score8_runN.json`，持久備份 `~/workspace/score8_runN.log`、`/tmp/score8_runN.json`。

## 3. 逐輪結果（主機 `panel_score.py --json`，主機值為準）

### 3.1 全軌 V 平滑與終錨

| 輪 | 全軌 V CV | jerk RMS | 停頓次數／總時長／最長 | 去毛刺 | 上行終錨 settle 誤差 V/H/T | 上行 spread | 下行終錨 settle 誤差 V/H/T | 下行 spread |
|---|---|---|---|---|---|---|---|---|
| 1 | 0.126 | 241.5 | 11／20,575 ms／15,620 ms | 154 | +40／+34／+7 | 993 ms | +6191／+39／+3 | 7,209 ms |
| 2 | 0.338 | 900.4 | 22／32,388 ms／10,562 ms | 118 | +56／+39／+7 | 801 ms | +134／+39／+10 | 4,205 ms（all 7,109） |
| 3 | 0.127 | 216.9 | 4／1,401 ms／500 ms | 161 | −52／+63／+5 | 1,302 ms | +86／+30／+6 | 6,408 ms（all；traveled null） |

- 門檻：V CV ≤0.15、jerk ≤950、停頓 0、V 啟動延遲 ≤300 ms、落點 V ±100／H ±30／T ±20、終錨 spread ≤500 ms。
- 三輪上行終錨 H 皆超容差（+34／+39／+63）；三輪上行終錨皆有 V 停後反向（`post_fin_reverse_axes [1,0,0]`）。
- 上行 wp2（2042）V 啟動延遲三輪皆約 500 ms（主機／板端：550/501、500/501、501/501），系統性超 300 ms 門。
- 下行 wp4（8022）V 啟動延遲 run 1／run 2 皆 400/400 ms；run 3 下行 wp2（2042）延遲 447/447 ms。
- 按凍結判分順序（V 平滑 → 停後無反向 → 落點 → 同步）：**三輪整軌皆 FAIL**（控制面，非 SCORE 口徑問題；控制仍為 tuning7）。

### 3.2 Mismatch 清單

**run 1：2 條**

| seg（主機段號） | field | SCORE 值 | host 值 |
|---|---|---|---|
| 1（重複 WP1 空段，i0=i1=603） | score | missing | present |
| 6（stand 空段，i0=i1=1228） | score | missing | present |

**run 2：3 條**

| seg | field | SCORE 值 | host 值 |
|---|---|---|---|
| 1（重複 WP1 空段，i0=i1=751） | score | missing | present |
| 4（上行 wp4，8022） | v_jerk | 112 | 100.1 |
| 6（下行 wp5 空段，i0=i1=1386） | score | missing | present |

**run 3：3 條**

| seg | field | SCORE 值 | host 值 |
|---|---|---|---|
| 1（重複 WP1 空段，i0=i1=632） | score | missing | present |
| 6（下行 wp5 空段，i0=i1=1251） | score | missing | present |
| 7（下行 wp4，8022） | err[0] | −6351 | 5882.0 |

- 門檻結論：**mismatch 2／3／3，連續 3 輪零 mismatch 未達成，SCORE-first 不啟用。**

## 4. Mismatch 根因分析

### 4.1 空段「score missing」——6／8 條，系統性，host 端缺口

- 機制：新固件依修復 B 對零歷史空段不 emit SCORE（`sc_hist_n < 2` 跳過）；但 `panel_score.py` 比對程式的「score missing」判斷只看 `"settles" in rep`（`tools/panel_score.py` 約第 468／511 行），空段的 `seg_reports` 仍帶 `settles=[None,None,None]`，故判 missing。程式註釋稱「無 BM 行的段雙邊排除」，實現與註釋不一致。
- 離線預測 0/1/0 未覆蓋此情形：第 5 輪舊 log 中板端對空段有 emit（零歷史 SCORE），新主機按目標配對能對齊；新固件不 emit 後極性翻轉為 missing。這不是板端回歸，是修復 B 實施時 host 端遺漏的半邊。
- 後續修復（host，不動板端）：比對時跳過 `i0==i1` 的主機段（與 home 段同等對待）。預期此修復後三輪的「score missing」6 條全消，mismatch 餘 run 2 seg 4 jerk 與 run 3 seg 7 err[0] 兩項。

### 4.2 seg 4（8022 上行）v_jerk——隨機抖動，非系統偏差

| 觀測 | SCORE | host | 偏差 |
|---|---|---|---|
| 第 5 輪 run 2 | 89 | 104.1 | −14.5% |
| 第 6 輪 run 1 | 103 | 98.8 | +4.3%（門內） |
| 第 6 輪 run 2 | 112 | 100.1 | +11.9%（mismatch） |
| 第 6 輪 run 3 | 118 | 111.9 | +5.5%（門內） |

- 四點符號翻轉（−、＋、＋、＋），均值約 +1.8%，範圍 −14.5%…+11.9%，標準差約 11%。確認為隨機抖動，與第 5 輪 seg-4 單段分析的結論一致（單樣本／多樣本擾動、窗口起點、首尾丟樣本皆無法從 log 復現板端值）。
- ±10% 門與抖動標準差（~11%）相當，校準完美的系統在此段仍會時常觸發。**不放寬門檻。** 每 Update 單一快照修法（BM 打印與 SCORE 歷史共用同一位置／時間快照）仍為另行裁決事項，未實施。

### 4.3 run 3 seg 7 err[0]——FinishMotion 行本身是毛刺

- 下行 wp4 的 FinishMotion 行（uptime 3177302）V 值即為 1671 毛刺：板端 err[0] = 1671−8022 = −6351；主機 fin_pos V=13904（經 anchor_clean），err = 13904−8022 = +5882。
- 板端缺與主機第 4 輪修復（fin 行 ±10 行中位數判毛刺）對等的 fin 錨檢查：`sc_emit` 的 err／fin_err 直接取 FinishMotion 值，未做中位數清理。
- 同類污染亦見於 run 1 seg 6（上行終錨）fin_err V −12287（1671−13958，主機 fin_err_eff −36）及 run 3 seg 28 fin_err −12287；但腳本不比對 `fin_err` 欄（只比 err／spread／v_delay／v_cv／v_jerk／v_pauses），故未列為 mismatch。另 run 2 seg 21 err V −371（到達瞬間 BM 為 1671）與主機 closest_err −30 的差異亦未觸發比對（主機 err 取 settle／anchor_clean 後值，雙方在容差內）。
- 後續修復候選（板端）：emit 時 fin 錨改用歷史中位數／清理後值，與主機第 4 輪修復對齊。須注意 run 3 seg 7 的板端 `settled=[0,0,0]`，err 取的是 emit 時前進誤差而非 settle 誤差，修復須覆蓋未 settle 軸的 emit 誤差錨。

## 5. 控制面觀測（凍結口徑外、獨立跟進）

### 5.1 下行段 V 不下降——三輪皆見，記為 open issue 19

- run 1：V 自下行 wp4 段起停在 8069（wp4 終值 8069，誤差 +47），其後 wp3／wp2／wp1 終值皆 8069 不動，直至段尾；期間 H 由 195 升至 6045、T 由 362 降至 155，正常回位。下行終錨 V 誤差 +6191。另 `Horizontal Motor reached limit, pos=6045`（uptime 2606361），H 終值 6062（有效目標 6023，+39）。
- run 3：V 在下行 wp4（8022）與 wp3（3391）兩段全程停在 13904（兩段 fin_pos 皆 13904），至 wp2（2042）段才開始下降（該段 delay 447 ms、CV 0.012、jerk 170.2、巡航 47 樣本），終錨 1964。
- run 2：V 有下降，但下行 wp4 段嚴重失穩——CV 0.484、jerk 1268.3、停頓 1 次 601 ms、啟動延遲 400 ms（板端 SCORE 1270／0.484／1 次，雙方一致）。
- 與第 5 輪 run 3 home 段 V 不下降（issue 18）同屬「指令向下、V 不動」症狀類，今次出現在測試範圍內的下行段。任務層以下行錨點的 H／T look-ahead 推進，V 不動亦能走完流程，終錨才暴露 +6191／+5882 級誤差。待另行調查控制／任務層原因，不阻塞 SCORE 口徑驗證。

### 5.2 其他控制數據（主機值）

- 全軌 V CV：run 1 0.126（門內）、run 2 0.338、run 3 0.127；jerk 241.5／900.4／216.9。
- 停頓：run 1 11 次（20,575 ms，最長 15,620 ms，含下行 V 停滯）、run 2 22 次（32,388 ms，最長 10,562 ms）、run 3 4 次（1,401 ms，最長 500 ms）。註：全軌統計含 stand 與 repeat 結束後靜止段。
- 下行 wp4（8022）段 V 平滑：run 1 CV 0.024／jerk 169.3；run 2 CV 0.484／jerk 1268.3／停頓 1 次；run 3 無巡航樣本（V 未動）。
- 中間錨點推進時刻誤差（V）：上行 wp3 −394／−420／（run 3 未列）、wp4 −482／−520／−527；下行 wp4 +47／+356／+5882、wp3 −1720（毛刺）／+535／+10513、wp2 −371／−371／+434。

## 6. 修復 A 驗證

- 燒錄後至本輪結束，板未斷電；三輪執行期間 UART 指令頻繁，計時器持續重置。
- 判別檢查：板開機約 13:36:13（首 BM tick 18427 對應），舊口徑下應於約 14:36:13 斷電；最後 UART 指令約 13:47:45，新口徑下應延至約 14:47:45。檢查安排在 14:36–14:47 窗口，以 Geek 側 `log.status`（不經 UART，不污染計時器）兩次讀取 `lines_written` 是否持續增長判定。
- 結果：**通過**。14:36:17 與 14:37:30 兩次 `log.status`（Geek 側指令，不經 UART，不污染計時器）：`lines_written` 36,471 → 37,185，73 秒增長 714 行（約 9.8 行／秒，即 100 ms BM 節奏），`running: true`，板在舊口徑斷電點（約 14:36:13）之後仍存活並持續輸出 BM。期間無按鍵、無面板指令、無 UART（最後 UART 約 13:47:45），唯一可能的計時器重置即修復 A 的 UART 保活。**修復 A 確認有效。**
- 附註：檢查後補發一條 `debug:1` 作保活（計時器延至約 15:38 後），免板在本輪收尾期間斷電。另觀測：三輪結束後 TF 段自行由 1237 輪轉至 1241（約每 12 分鐘一段，疑為 Geek 側按大小自動輪轉），運行段證據不受影響。

## 7. 結論與後續

1. **採用門未達成**：mismatch 2／3／3，SCORE-first 不啟用；`panel_score.py` 仍為權威，主機全量評分流程不變。
2. 後續修復（按優先序）：
a. Host：比對跳過 `i0==i1` 空段（預期消去 6 條 missing；註釋與實現對齊）。
b. 板端：emit 誤差錨改用中位數／清理後值（對齊主機第 4 輪修復），覆蓋未 settle 軸。
c. Seg 4 jerk 單一快照修法：仍待用戶另行裁決；不放寬 ±10% 門。
3. 控制面：下行段 V 不下降（issue 19）獨立調查；V 啟動延遲（上行 wp2 三輪皆 ~500 ms）、停頓、終錨 H 超差、spread 仍為 tuning 待解項；待 SCORE 口徑過門後恢復 batch-1 調參。
4. 下一輪：第 7 輪驗證（修復 a＋b 上板後，3 次全軌面板重複）。
