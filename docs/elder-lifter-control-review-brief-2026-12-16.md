# Elder Lifter 當前控制方式與已知問題（Review Brief，2026-12-16）

用途：交其他 agent 獨立 review。請先讀 repo 根目錄 `AGENTS.md`（驗收 oracle §3、中繼 §10、關機 §11、採納 §12、參數泛化 §13），再對照本 brief 與代碼／報告核實，不要只信本 brief。

- Repo：`legogogo25e/elder-lifter-stm32`（public），基線 HEAD `4e60db0`，階段 tag `stage-2026-12-16-hfloor-default`
- 固件：`ab625102ea82e3ceeb761452a65e97a91b55fb7874ba0791be4858f29fd49fe6`（123064B，Arm GNU 13.3.1，Muse VM 本地編譯，Geek SWD 燒錄）
- 板狀態（2026-12-16 晚）：中性 490/995/199、輸出 0、46.97V、未關機；負載仍掛住，重量未提供

## 1. 硬件與邊界

- MCU STM32F103CBT6；三軸推杆 V（垂直）/H（水平）/T（傾斜）+ LATCH；TIM3 PWM 20kHz，max duty 95，零輸出 coast（無動態制動、無電機保護）。
- 每電機最小 duty：VER 10 / HOR 15 / TILT 20 / LATCH 30（空載標定）。
- 編碼器：BRT38-0.5M-R0M4096-RT1，RS485 Modbus RTU，USART2 115200 輪詢，地址 1=V、2=H、3=T；V/H 拉繩式（0.024414 mm/count），T 同芯旋轉（0.08789°/count，代碼內 4096 反向 + 軟件 zero offset）。角速度寄存器未用；T 只讀一寄存器（手冊 32-bit 值應讀兩寄存器，未核實，改動需用戶批准）。
- 限位：V 0–14733、H 0–6023、T 75–369（tilt 物理硬停約 379）；超限目標鉗制計分並標記。不要盲目重跑 `calibrate:`（會平移全部 tilt 目標）。
- 供電 48V 鋰電池，正常工況 42–52V 波動中連續跑軌跡；42.0V 即停不深放。目標是電壓波動中仍按設定速度精確運行。
- 硬件邊界（用戶 2026-12-10）：不可隨意改硬件，用現有 sensor 與數據純軟件優化。

## 2. 驗收口徑（oracle，2026-12-16 修訂）

優先級：**V 平滑連貫第一位**，任何以 V 延遲啟動／停頓／速度忽快忽慢換取落點或同步的方案不接受。

- V delay（自 V 首個移動段起）≤500ms；pause 0（計劃 V 爬行段速 <100 counts/s 豁免）；CV ≤0.15；jerk RMS ≤950 counts/s²
- `spread_final`（末段已行軸停穩差）≤500ms（數值門未放寬）
- 錨點門：`anch_dev_h≤90`、`anch_dev_t≤60`、`hold_h≤30`、`hold_t≤25`
- 落點容差：V ±100、H ±30、T ±20 counts；停穩定義 last-entry（位置變化 ≤2 counts 持續 ≥500ms 的最後入帶）
- 舊 spread/delay/pause 欄位雙口徑保留，歷史結論不靜默改寫
- 日常調校用中繼（relay）數據計分，板端 SCORE 只作參考；用戶明言「final test」才以 TF log 為準；TF 全量拉取前先問用戶
- 採納 §12：逐軸獨立判定、有實測改善即採納、絕對目標只記錄、安全門不變
- 泛化 §13：參數只綁幾何／速度／電壓特徵，控制路徑不得寫死軌跡名或 ID；只隔離標定軌跡的門檻視為過擬合嫌疑，須留出軌跡驗證或連續縮放才燒默認

已知軌跡（ver/hor/tilt counts）：panel、Chi（30/50/100）、Siu、Moon、reverse Chi、Small-step。速度覆蓋是離散點，未做系統掃速。

## 3. 當前控制架構

### 3.1 計劃器（`segplan=1` 默認，2026-12-16 燒入）
- 錨點逐段同步 + 到值保持：H、T 兩軸、所有軌跡一律適用（用戶明示的通用語義）。中間錨點不再只是穿越點；保持段由 hold servo 維持。
- 代價：時長倍率 panel ×1.54、Chi/revChi ×2.31、Siu ×1.70、Moon ×2.00、Small ×1.00。
- `segplan=0` 舊時間同步折線保留作回滾／工具。
- T 安全上限 80 counts/s（與 pct 無關）：T 按同步所需追趕其他推杆，追不上才延長段時間，不按整體速度比例減慢。

### 3.2 速度環與前饋（低權威慢速微調，非真級聯）
- 編碼器更新／BM tick 限制下真級聯不可行；速度 PI 是慢速低權威 trim。無微分、無位置積分、無電流環；舊 dead PID 不得復活。
- 逐軸獨立 PI（命令 `kp_v/ki_v`、`kp_h/ki_h`、`kp_t/ki_t`，ISA 形式 `kpisa_*`/`ti_*`，廣播 `*_all`）：僅 V 有增益 `kp_v=0.0028, ki_v=0.0074`；H/T 增益 0（H 試過 0.016/0.012 無改善；T 強制 0）。mask=3，caps V±6、H/T±10。啟動／末段／靜摩擦期凍結，條件積分，段間重置。
- H PI 用未鉗制 `v_pi_along`；cut 路徑才鉗 600（曾因共用鉗制值令 H PI 估計偏低 27–39%、積分飽和，已修）。
- V 巡航前饋 `clamp(8+0.03·v_cmd,12,95)` × `vff_up=0.945`/`vff_down=0.915`；殘餘偏快，更深劑量 0.930/0.895 未試。
- 電壓縮放只作用於啟動窗（duty_ff×voltage_scale，退出 1.0，巡航永不縮放，窗內 PI 凍結）；`voltage_scale=1.0` 默認，BMS 不自動設定。
- 啟動 boost floor V+22/V−34（≤600ms、位移 <3 退出）。
- Destep alpha-beta（alpha 0.4/beta 0.1）只作用 V/H 位置 P；cut/cap/done/stall/T 不受影響（T cutoff 濾波除外）。

### 3.3 同步補償（lead/trim 層，多個幾何門控劑量疊加）
- 通用 lead + 幾何門控 offset trim + `htrim=450`/`ttrim=100`（`trimscale=1` 按 `clamp(3921/dv,0.30,1)×clamp(50/pct,0.5,1)` 縮放）+ `hadv=450` + `tgate=1`（非終端 stall HOLD，不鎖 done／不耗 budget／不升 boost）。
- 長相位門（dv≥8000 且 t_raw≥9000ms）：`hgtrim=−400`、`tgtrim=−400`、`tcutrem=4`。
- 短相位／Chi 類：`vdownbias=10` + `cc_v_down_mech=1.0` 機制門（末腿 delta ≥−100）、`hdelay=−300`（門控 dv<6000、H 路徑 ≥4000、pct≥50）。
- T cutoff：`tcut=1`，濾波誤差門檻 −8，`tff_up=0.72`/`tff_down=0.64`。
- 未採納／默認關閉的工具：`tdelay=0`、`hdelaycont=0`、`tslew=0`、`outlp=0`、`piform=0`、`happ=0`（見 §4.2）。
- 長期方向：lead/offset 做成幾何／速度／電壓的連續函數，停止無限加門。

### 3.4 末段與落點
- 預測 cut + 有界 done retry；overshoot／retry-exhausted 記 WARN 降級續跑，不整機 FAULT；NO_SYNC／N_FAULT 才整機 FAULT。
- H 末段 cap：`max(15, 13+0.016·rem)`，zone 1400（`happ=0` 曲線）。
- Hold servo：增益 0.15、clamp 30、H 死區 30（曾因增益 0.8/clamp45 + 編碼器階梯延遲出現 ±300 counts、約 10s 週期的極限環抖動，已修）。
- `hfloor=24` taper 地板（2026-12-16 晚採納）：僅 H 負向、末段、stall/redrive 事件鎖存，有效下限 `min(hfloor, 21+0.02·rem)`；正常接近／cut／正向／hold 不受影響；`hfloor:0` 可回滾。

### 3.5 編碼器毛刺防護
- M1 範圍門 + M3 slew 門擋 1671 毛刺幀（歷史垃圾幀 CRC 有效，raw 截斷 4150 − zero offset 2479 = 1671）。
- Known-bad gate 已修（2026-12-16）：真實落點進入 1671±10 區且恆定時，reason=1、duty=0、±2 內恆定、slew 合理連續 10 tick 可重錨 last_good（`GL_KB_CONST_N=10`，介乎 INIT 5 與 N_FAULT 15 之間）；移動／遠跳／短爆發行為不變。
- 教訓（已入 stm32_debugging_skill §10.5）：讀數凍結在已知毛刺值 ≠ 編碼器死亡；下硬件結論前先查連續性中間值、POLL 接受、gate 誤拒真恆定值；用戶現場觀察是證據。

## 4. 已知問題（按影響排序）

### 4.1 帶載結論範圍窄
- 帶載測試只在單一未知重量負載、46.96–47.13V 完成；換負載、電壓回落（42–46V）、pct30/100 均未複核。`hfloor` 門檻 20–21 是該負載的實測值，負載變重可能不夠、變輕可能過沖加劇。
- 空載結論多在 47–54V；電壓檔採集未完成，低電壓檔靠正常運行機會採集。

### 4.2 H 末段速度／落點兩難（未解）
- `happ=0` cap 令末 500 counts 實速中位只有 204 counts/s、入錨遲 +2459ms（空載量化）；放寬 cap 的 `happ=1` 速度達標但 err_h 超 ±30 達 10/24 腿（max 101），不採納；中間劑量 `happ=3` ABAB 跑到一半被掛負載中斷，未判定（初步 B err_h 超差 3 腿 vs A 0，速度／spread 改善明顯）。
- `hfloor` taper 後過沖散布殘留：chi home −34/−39、small up −21/−45（純默認複核），ABAB 例外 chi down +35、small up −54。stall 已消除，但 H 落點散布仍是主要殘差。
- H 終端過沖未修，卡住 `hdelaycont` 連續化重測（原樣重測條件已預註冊）。

### 4.3 已知缺陷型（記錄在案、未立項或待立項）
- Panel 上行 `spread_final` 中位約 1450–1950ms 超門、delay 散布大（帶載 369–619ms）；panel 下行 errV 散布（−41~−145，時入時出容差）。
- Small `spread_final` 超門（帶載複核 6614/7014ms，屬同步問題非 stall）；Small 末段散布主導（terminal lottery）。
- Moon 上行 hold_t 26–31 超 25 門（帶載 3/3）、CV 0.137–0.144 貼近 0.15 門；Moon anch_dev_h 曾 103.5 超 90 門。
- Chi T 散布；panel 下行 H 早到／電壓漂移；jerk 尾部（帶載 panel 下行曾 930.5 貼近 950 門；vdownmech 採納時 jerk>950 共 3/120 腿的偏差待追認）。
- Repeat 狀態問題：chi repeat home 選點偶為 88/26、stall 後 timeout-static（作廢重跑記錄在案），非 hfloor 引入，未根治。

### 4.4 參數泛化風險
- 形式合規（無軌跡硬編碼）但劑量泛化曾不成立：2026-12-15 留出 Siu/Moon 大幅 FAIL，三項修正（機制門、trimscale、hdelay 連續化不採納）後改善但下行 spread／T 早到仍綁定。
- 多個門檻是懸崖式（dv<6000、dv≥8000、H 路徑 ≥4000 等），門外行為靠外推；長相位門連續化、lead T offset 重擬合未做。
- 速度覆蓋離散（Chi 30/50/100、其餘 50），同幾何多速度 offset 曲線未系統量測；V 爬行低速 duty 未標定。

### 4.5 工具／計分／流程債
- 板端 SCORE fin_err 中位錨點問題未修；host scorer 缺 settle 時可能靜默用其餘軸算 spread（None/INCONCLUSIVE 方案未批准）——信 spread 前先查 settle times。
- Stutter 指標只記錄、未設硬門；`test_replay_gated` 缺 fixture 假綠；H 電壓免疫未診斷。
- 中繼 session 閒置約 600s 自關、懶開啟（重啟 Geek 不自動重開，要 Elder 側帶 token 新 epoch 重開）；bridge systemd unit 會因 /etc 被清消失，須 canonical copy 恢復並驗證 3333/3335，勿啟動第二個 bridge。
- `serial.read` 回 0 不證明無數據（TF pump 消費 RX）；`serial.config` 查詢也會清 RX buffer。RTT 只作即時互動，TF log 才是驗收證據。
- TF segment 1MB 自動 rollover、flush 約 2s；segment-per-test rotate 是標準流程；paged log.read 約 8KB/頁有轉錄錯風險。

### 4.6 未啟動／待批准
- SI 單位轉換（存儲/UI/軌跡/log/計分 counts，runtime V/H mm、T 度，單一轉換邊界）：方向已批，實施未開始。
- T 角速度寄存器探測／T 兩寄存器讀取：需用戶批准編碼器範圍變更。
- BMS float 電壓接入：需另行批准。
- 第二階段驗收暫停；relay 第 4/5 輪以後補；Geek 直推 GitHub 先不做；final TF test 只在用戶明言時做。

## 5. 請 review 的問題

1. 控制架構是否過度疊加門控劑量？哪些補償可被連續函數（幾何／速度／電壓）取代，取代順序與驗證方法？
2. H 末段「慢爬 vs 過沖」兩難：cap 曲線、cut 預測、hfloor taper 三者如何聯合整定，才同時滿足入錨時間與 err_h ±30？需要哪些新增量測？
3. 帶載泛化：未知重量、單電壓點的結論如何外推？最低限度的負載×電壓×速度複核矩陣應如何設計（不深放電、不改硬件）？
4. V 平滑第一位之下，panel/Small spread_final 與 delay 散布的根因排序與修復路徑？
5. 編碼器鏈（輪詢節奏、階梯延遲、毛刺門、T 單寄存器）對控制帶寬的實際限制，是否有純軟件可回收的裕量？
6. 安全：coast 無制動、無電機保護、retry/WARN 降級續跑的邊界是否合理？哪些失效模式應升級為整機 FAULT？
7. 計分 oracle 是否有盲點（缺 settle、home 段不計分、雙口徑）？

## 6. 證據入口

- 報告：`docs/superpowers/measurements/2026-12-16-h-loaded-stall.md`（帶載 stall）、`2026-12-16-loaded-test.md`、`2026-12-16-segment-planner.md`、`2026-12-16-oracle-revision-segplan-default.md`、`2026-12-16-h-approach-cap.md`
- Spec：velocity-PID spec §43–§50；plan §39–§44
- 數據集：legs.csv 2121 腿（hidden_files/voltage-bin-collection/）
- Host tests：461 OK（TDD 紅→綠為強制流程；獨立中立驗收者不得改代碼／燒錄／調參）
