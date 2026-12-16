# Freshness 量測鏈報告（全修第 1 項，spec §53）

日期：2026-12-16 晚（HKT）。負載 30 kg、掛點/姿態未記錄、最高 80 kg 未測。速度 50/50，pid 默認 segplan=1 happ=0 hfloor=24。電壓實測 46.82–46.90 V。

## 結論：不採納（按預註冊嚴格判定），板已回滾 a4784c2e

- A 基線固件 SHA256 `a4784c2e310ea0e1d530b174de5eac7ab416059121d7abd0523648cfb5397f2d`（125280 B）。
- B 候選固件 SHA256 `6c2af45a7c930c65ef4be2a2b2e41cc619f5c1997bed9a8bb52e68e94a8ae035`（129752 B，fresh:1 默認開、POLL 抑制、10 Hz FR）。
- 不採納理由（預註冊 §53.5 寫死，唔事後改口徑）：
  1. B frame interval p95（hist 桶上界，整輪聚合）Chi/Small 三輪均 V/H=500 ms、T=250 ms，超 A 鎖定界（Chi 311/311/187、Small 327/311/189）；Panel B 100–150 ms 入界。
  2. B Small down jerk 1110（b1）、1084（b2）超 950 門，A 同軌跡三輪 375/385/399、B-off 380，屬新增 V 平滑 FAIL 型；b3 為 393。
- 同時明列歸因證據（唔推翻判定，供重新預註冊參考）：B hist 整輪聚合包含 setup/home 與 BMS 查詢前 0.5 s 編碼器 pause，A frame p95 只計運動窗 POLL，口徑差係預註冊設計缺陷；B tick p95/max、reply-age p95、BM 缺口全部入界（見下），Small down 輸出 duty 序列 A/B/B-off 形態一致（mean 約 −30、sd 約 4.1），jerk 尖峰與位置雙步採樣相位一致，未見 duty 抖動證據。修口徑（運動窗聚合/重置時點）同 jerk 指標穩健性須新預註冊，唔喺本項放寬。
- 板終態：回滾 a4784c2e 燒錄 stage=done，靜止 528/1002/206、輸出 0、pid 默認無漂移、30 kg 未卸、未關機（關機按用戶 02:00 指示另行確認執行）。

## 實施與事故記錄

- 預註冊 §53 commit 9332ed6；RED 4101da4（failures=5 errors=2）；GREEN a903080；host 全量 498 OK（freshness 15、stop-contract 11、scorer-evidence 11）；`test_replay_gated.py` 5 項缺 fixture FAIL 明列未覆蓋。
- 首版候選 bin 131000 B（c76971a2）覆寫 setting 頁 0x0801FC00（offset 130048）致零點偏移遺失（靜止讀數 2987/982/2473、輸出 0，即停運動）；§53.6 修訂 4d0b784＋縮減 bdd2191：loop 化打印、RXRAW printf 移除（fr_reject 分型計數取代）、bin 129752 B（距 setting 頁 296 B）、新增 `zoff:` 恢復偏移 2479/31/2274，靜止位回 508/951/199；offset 跳變曾觸發 gate N_FAULT，reset 後 gate 以恢復偏移初始化、無 FAULT。Flash 餘量極緊係殘餘風險：任何後續功能須先計 bin 上限 130048。
- 觀測鏈本身功能驗證：FR 10 Hz 流入、POLL 抑制（B 輪 POLL=0）、分類/拒收分型/聚合/dump 欄位合理；ring 32 溢位計數 91–246/輪（事件量大，溢位有計數唔靜默）；PWM 邊沿 V cmd→CCR 約 50.0–50.6 ms（HAL_Delay(50)）、H/T 3–4 us、LATCH count=0（未曾非零）；電壓 FVOLT age 14–58 s、品質一律 UNTRUSTED_NO_CRC（BMS CRC stub 未實施，唔標可信）。

## Freshness 發現（量測結論，限 30 kg/46.82–46.90 V/50-50/panel-Chi-Small）

- 名義每軸約 66 ms 輪詢與實測不符：運動窗 reply-age p95 V 185–391 ms、H 161–269 ms、T 161–175 ms；位置更新間距 p95 多為 100–301 ms。控制 tick 10 Hz 經常重讀同幀或用 >250 ms 舊幀：B 分類 STALE 佔比 V/H 約 5–21% tick，snapshot-missed 每輪每軸 120–229 幀。
- 拒收分型（B 整輪）：framing 拒收 V 3–82、H 0–13、T 2–63；M1 range V 5–17；M3 slew 0。Gate 拒收以 H reason4 為主（2–11/輪），V/T 近零。A RXRAW 行數同量級，唔係 B 新增。
- Tick 節律：A/B tick p95 101–105 ms、max 156–173 ms、BM gap>200 全零，B 全部入 A 鎖定界；reply-age p95 B 全部入界。B-off tick/age/frame 與 A 同量級，固定成本未見節律惡化。
- 最差腿：b1-small down jerk 1110（FAIL jerk,spread_final）；spread_final 已知缺陷全臂同型（panel up 1351–1952、Small 4206–7710），Chi down landing err_h 散布 A/B 同型。

## STOP 回歸（B 臂，TF3273）

Small up 運動中 stop:1：host 發送至首個全零 BM 477 ms（含 relay 傳遞約 363 ms，板解析 uart stop 後首全零 BM 約 114 ms host 觀測、BM 週期 100 ms）；8 s 零復活、靜止位不變；遲到 ver:50/lat:50/hor:-50 全被拒（manual output refused: stop contract）；合法新計劃重啟 home/stand/finish complete；final 靜止輸出 0、無 FAULT。FPWM 三軸邊沿 age 一致、LATCH count=0。STOP PASS。

## A/B 設計執行

A-B 交錯各 3 block、每 block panel/Chi/Small 各一輪（A/B 各 9 輪），B-off 每軌跡 1 輪；每輪 TF rotate segment-per-test、relay 雙口徑 host scorer＋SCORE 交叉核對（mismatch 全零，boff-small 首跑除外）。A 界喺 A 三輪齊後鎖定寫入 progress，先於 B 判定分析。boff-small 首跑（TF3271）relay 中途關閉、證據不完整判 INCONCLUSIVE，機器自主完成該腿、重開 session 後靜止 519/995/198 輸出 0 46.83 V，重跑 boff-small2（TF3272）完整。抽查/全查：逐輪逐腿全查（21 輪 42 腿 host score＋freshness analyzer）；TF 段只 rotate 記段號、未全量拉取（按規則先問用戶），判分以 relay capture 為準，屬抽查級 TF 證據。

## 逐腿表（host scorer REV 口徑）
| 輪次 | TF | 腿 | delay_rev ms | CV | jerk | pause | spread_final ms | err V/H/T | REV |
|---|---|---|---|---|---|---|---|---|---|
| a1-panel | 3250 | up | 397 | 0.028 | 127 | 0 | 1552 | [7.0, 8.0, 1.0] | FAIL:spread_final |
| a1-panel | 3250 | down | 401 | 0.028 | 334 | 0 | vacuous | [-74.0, 7.0, -2.0] | PASS |
| b1-panel | 3254 | up | 401 | 0.030 | 238 | 0 | 1747 | [-8.0, 7.0, 4.0] | FAIL:spread_final |
| b1-panel | 3254 | down | 300 | 0.029 | 326 | 0 | vacuous | [-60.0, -5.0, -1.0] | PASS |
| a1-chi | 3251 | up | 279 | 0.033 | 174 | 0 | vacuous | [-9.0, -23.0, -16.0] | PASS |
| a1-chi | 3251 | down | 301 | 0.067 | 531 | 0 | vacuous | [-89.0, -3.0, 17.0] | PASS |
| b1-chi | 3255 | up | 280 | 0.042 | 238 | 0 | vacuous | [2.0, -23.0, -18.0] | PASS |
| b1-chi | 3255 | down | 301 | 0.053 | 359 | 0 | vacuous | [-87.0, 19.0, 16.0] | PASS |
| a1-small | 3252 | up | 296 | 0.029 | 180 | 0 | 4405 | [-19.0, -74.0, 0.0] | FAIL:landing,spread_final |
| a1-small | 3252 | down | 301 | 0.066 | 375 | 0 | 5006 | [8.0, -49.0, 1.0] | FAIL:landing,spread_final |
| b1-small | 3256 | up | 300 | 0.026 | 163 | 0 | 7710 | [-24.0, -62.0, 3.0] | FAIL:landing,spread_final |
| b1-small | 3256 | down | 300 | 0.105 | 1110 | 0 | 6405 | [24.0, 0.0, 6.0] | FAIL:jerk,spread_final |
| a2-panel | 3257 | up | 401 | 0.030 | 130 | 0 | 1351 | [-27.0, 4.0, 1.0] | FAIL:spread_final |
| a2-panel | 3257 | down | 300 | 0.027 | 239 | 0 | vacuous | [-82.0, 16.0, 1.0] | PASS |
| b2-panel | 3260 | up | 400 | 0.030 | 135 | 0 | 1552 | [-23.0, 22.0, 1.0] | FAIL:spread_final |
| b2-panel | 3260 | down | 301 | 0.031 | 294 | 0 | vacuous | [-41.0, 18.0, 0.0] | PASS |
| a2-chi | 3258 | up | 279 | 0.037 | 254 | 0 | vacuous | [-5.0, -23.0, -18.0] | PASS |
| a2-chi | 3258 | down | 300 | 0.068 | 545 | 0 | vacuous | [-89.0, 39.0, 16.0] | FAIL:landing |
| b2-chi | 3261 | up | 280 | 0.045 | 250 | 0 | vacuous | [-24.0, -23.0, -18.0] | PASS |
| b2-chi | 3261 | down | 301 | 0.065 | 378 | 0 | vacuous | [-89.0, 18.0, 15.0] | PASS |
| a2-small | 3259 | up | 298 | 0.080 | 414 | 0 | 4206 | [-9.0, -50.0, 5.0] | FAIL:landing,spread_final,anch_dev_h |
| a2-small | 3259 | down | 300 | 0.074 | 385 | 0 | 6208 | [9.0, 3.0, 1.0] | FAIL:spread_final |
| b2-small | 3262 | up | 267 | 0.027 | 179 | 0 | 6809 | [4.0, -65.0, 3.0] | FAIL:landing,spread_final |
| b2-small | 3262 | down | 300 | 0.107 | 1084 | 0 | 5607 | [-12.0, -8.0, 6.0] | FAIL:jerk,spread_final |
| a3-panel | 3263 | up | 401 | 0.028 | 241 | 0 | 1853 | [-21.0, 15.0, 6.0] | FAIL:spread_final |
| a3-panel | 3263 | down | 300 | 0.028 | 256 | 0 | vacuous | [-73.0, 1.0, -2.0] | PASS |
| b3-panel | 3266 | up | 400 | 0.027 | 125 | 0 | 1952 | [-20.0, -4.0, 3.0] | FAIL:spread_final |
| b3-panel | 3266 | down | 301 | 0.032 | 343 | 0 | vacuous | [-60.0, 28.0, 1.0] | PASS |
| a3-chi | 3264 | up | 279 | 0.034 | 173 | 0 | vacuous | [-18.0, -23.0, -20.0] | PASS |
| a3-chi | 3264 | down | 300 | 0.054 | 368 | 0 | vacuous | [-89.0, 33.0, 15.0] | FAIL:landing |
| b3-chi | 3267 | up | 280 | 0.046 | 253 | 0 | vacuous | [12.0, -23.0, -20.0] | PASS |
| b3-chi | 3267 | down | 300 | 0.056 | 387 | 0 | vacuous | [-89.0, 11.0, 15.0] | PASS |
| a3-small | 3265 | up | 371 | 0.049 | 488 | 0 | 5907 | [12.0, -2.0, 8.0] | FAIL:spread_final |
| a3-small | 3265 | down | 301 | 0.095 | 399 | 0 | 5708 | [8.0, -3.0, 2.0] | FAIL:spread_final |
| b3-small | 3268 | up | 300 | 0.022 | 191 | 0 | 6208 | [10.0, -4.0, 7.0] | FAIL:spread_final |
| b3-small | 3268 | down | 300 | 0.090 | 393 | 0 | 6405 | [12.0, -60.0, 2.0] | FAIL:landing,spread_final |
| boff-panel | 3269 | up | 401 | 0.028 | 243 | 0 | 1553 | [-31.0, 15.0, 2.0] | FAIL:spread_final |
| boff-panel | 3269 | down | 300 | 0.029 | 265 | 0 | vacuous | [-65.0, -3.0, -1.0] | PASS |
| boff-chi | 3270 | up | 279 | 0.044 | 327 | 0 | vacuous | [-8.0, -23.0, -18.0] | PASS |
| boff-chi | 3270 | down | 301 | 0.069 | 554 | 0 | vacuous | [-89.0, 35.0, 15.0] | FAIL:landing |
| boff-small2 | 3272 | up | 397 | 0.038 | 209 | 0 | 7105 | [-10.0, -65.0, 3.0] | FAIL:landing,spread_final |
| boff-small2 | 3272 | down | 300 | 0.067 | 380 | 0 | 6008 | [18.0, 0.0, 0.0] | FAIL:spread_final |


## 逐輪 freshness 表（age：A/B-off 為 POLL proxy、B 為 FR age；frame：A/B-off 為運動窗 POLL p95、B 為整輪 hist 桶上界）
| 輪次 | tick p95/max ms | BM gap>200 | V/H/T age p95 ms | V/H/T frame p95 ms | posupd p95 V/H/T | WARN | FAULT |
|---|---|---|---|---|---|---|---|
| a1-panel | 101/163 | 0 | [293, 268, 167] | [175, 200, 173] | [103, 300, 201] | 0 | 0 |
| b1-panel | 101/163 | 0 | [285, 217, 161] | [100, 150, 150] | [101, 300, 201] | 0 | 0 |
| a1-chi | 104/162 | 0 | [389, 269, 168] | [301, 301, 177] | [106, 304, 200] | 1 | 0 |
| b1-chi | 104/162 | 0 | [286, 260, 162] | [500, 500, 250] | [105, 301, 201] | 0 | 0 |
| a1-small | 105/157 | 0 | [294, 269, 170] | [301, 301, 177] | [194, 301, 107] | 2 | 0 |
| b1-small | 104/157 | 0 | [285, 260, 163] | [500, 500, 250] | [156, 301, 106] | 1 | 0 |
| a2-panel | 101/163 | 0 | [294, 268, 167] | [176, 200, 173] | [101, 300, 201] | 0 | 0 |
| b2-panel | 101/162 | 0 | [284, 161, 161] | [150, 150, 150] | [101, 300, 201] | 0 | 0 |
| a2-chi | 104/162 | 0 | [294, 269, 170] | [300, 301, 177] | [106, 301, 201] | 2 | 0 |
| b2-chi | 104/173 | 0 | [389, 260, 165] | [500, 500, 250] | [106, 304, 201] | 0 | 0 |
| a2-small | 105/156 | 0 | [391, 269, 171] | [314, 301, 179] | [156, 301, 195] | 3 | 0 |
| b2-small | 105/160 | 0 | [385, 260, 167] | [500, 500, 250] | [195, 301, 106] | 1 | 0 |
| a3-panel | 101/163 | 0 | [195, 268, 166] | [175, 235, 174] | [101, 300, 201] | 0 | 0 |
| b3-panel | 101/163 | 0 | [185, 256, 161] | [150, 150, 150] | [104, 300, 200] | 0 | 0 |
| a3-chi | 104/162 | 0 | [294, 269, 170] | [301, 301, 177] | [105, 301, 201] | 2 | 0 |
| b3-chi | 104/162 | 0 | [386, 260, 163] | [500, 500, 250] | [106, 301, 200] | 0 | 0 |
| a3-small | 104/157 | 0 | [294, 269, 170] | [301, 301, 177] | [157, 301, 157] | 0 | 0 |
| b3-small | 105/161 | 0 | [385, 260, 166] | [500, 500, 250] | [156, 301, 107] | 2 | 0 |
| boff-panel | 101/163 | 0 | [193, 268, 170] | [175, 175, 177] | [101, 300, 201] | 0 | 0 |
| boff-chi | 104/162 | 0 | [295, 269, 171] | [301, 301, 178] | [106, 304, 200] | 1 | 0 |
| boff-small2 | 104/156 | 0 | [297, 269, 175] | [301, 301, 182] | [156, 301, 156] | 1 | 0 |

## 未測/殘餘風險

- 80 kg、掛點/姿態、其他速度/軌跡、電壓回落（42–46 V）未測；電氣停止未量引腳（PWM 邊沿只係 CCR 軟件寫零）；UART 硬件到達時刻未取得（handler accept proxy）；E-stop 物理按鍵、panel opcode2/6、自動鎖腳 IR、FAULT→faultack→RUN 真機未測（沿停車契約未測項）。
- 候選 bin 距 setting 頁僅 296 B、RAM 餘約 688 B；ring 32 經常溢位（有計數）；RXRAW printf 已移除，原始拒收幀內容唔再捕獲。
- 重新預註冊建議（待協調員/用戶拍板，唔自動帶入第 2 項）：frame 聚合改運動窗（fresh:3 時點移至運動開始或雙聚合）、jerk 指標改穩健定義或以 duty 序列並列、bin 上限 130048 寫入構建檢查。
