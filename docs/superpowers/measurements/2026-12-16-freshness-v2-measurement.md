# Freshness v2 量測報告（spec §54 重新預註冊）

日期：2026-12-16 晚至 12-17 凌晨（HKT）。負載 30 kg、掛點/姿態未記錄、最高 80 kg 未測。速度 50/50，pid 默認 segplan=1 happ=0 hfloor=24。電壓實測 46.76–46.82 V。

## 結論：不採納（嚴格按 §54.4 預註冊判定），板已回滾 a4784c2e

- A 基線 SHA256 `a4784c2e310ea0e1d530b174de5eac7ab416059121d7abd0523648cfb5397f2d`（125280 B）；B 候選 SHA256 `6c2af45a7c930c65ef4be2a2b2e41cc619f5c1997bed9a8bb52e68e94a8ae035`（129752 B，距 setting 頁 offset 130048 餘量 296 B；重建 bit-identical，零固件改動）。
- 不採納唯一理由：B frame interval p95（運動窗 hist 桶上界）25/27 軸輪超 A 鎖定界。Panel B 150/250/250（b2/b3 V 軸 150 入界，H/T 250 超界 211/184；b1 三軸 250 全超）；Chi/Small B 三輪均 V/H=500、T=250，超界（Chi 311/311/187、Small 314/311/188）。
- 歸因證據（唔推翻判定）：運動窗修訂已生效（fresh:3 喺 home run 前、dump 喺 BMS 等待前），但尾部喺運動窗內、唔係 setup/BMS-pause 造成——B frame mean/max 與 A 逐數同量級（例 b1-chi V mean 108.9/max 700.3 ms vs a1-chi 109.8/700.8；panel V mean 約 87.5–88.4 vs A 約 87.6），hist 主體 60–80 ms 桶（約 82–92%），p95 落入 150–250 或 250–500 桶，桶上界比 A 精確 p95（131–304 ms）系統性高 70–200 ms。**殘餘口徑缺陷係 hist 桶粒度（250–500 桶寬 250 ms）對精確 p95 嘅不對稱比較，唔係節律惡化證據**；v2 預註冊沿用桶上界係設計錯誤，須 v3 預註冊修（細桶/精確分位數導出，或界公式計入桶寬），唔喺本項放寬。
- 其餘全部入界/不惡化：tick p95/max、B reply-age p95、BM 缺口>200 全零，全部入 A 鎖定界；B jerk 全腿 ≤620（Small down 563/620/374，A 394–406、B-off 432），**無 jerk 超門，§54.1.2 採樣相位歸因規則未動用**（穩健 jerk B Small down 263–352、duty mean −30.1…−30.5 與 A/B-off 同量級，作記錄）；無新增 FAIL 門型（landing/spread_final 已知缺陷 A/B/B-off 同型）、無 FAULT、WARN A/B 同量級（0–1/輪）；運動中 STOP 回歸 PASS（見下）。
- 板終態：回滾 a4784c2e 燒錄 stage=done，靜止 532/990/206、輸出 0、pid 默認無漂移、30 kg 未卸；其後按時間硬限 `pwr:` 關機（結果見報告末段補記/issue 留言）。

## 實施記錄

- 預註冊 §54 commit 1916a69（push＋遠端 blob 核對＋issue 留言 7776594696）；TDD RED（ModuleNotFound）→ GREEN `tools/test_freshness_v2.py` 13 項，host 全量 511 OK（freshness 15、stop-contract 11、scorer-evidence 11、freshness-v2 13）；`test_replay_gated.py` 5 項缺 fixture 明列未覆蓋。實施 commit 10ca81f（`tools/freshness_v2.py`：運動窗 hist p95、穩健 300 ms-lag jerk、cruise duty 統計、歸因規則、鎖界公式、bin 上限檢查）。
- 板上 A/B 交錯 3 block、每臂每軌跡 3 輪、B-off 每軌跡 1 輪（21 輪 42 腿全查 host scorer＋freshness analyzer，SCORE mismatch 全零）；每輪 TF rotate segment-per-test（TF3276–3297，STOP TF3298），TF 段只 rotate 記段號、未全量拉取（按規則先問用戶），判分以 relay capture 為準，屬抽查級 TF 證據。A 界喺 A 九輪齊後鎖定寫入 progress（panel frame 界 219/211/184、Chi 311/311/187、Small 314/311/188；tick/age 界見 progress），先於 B3 判定分析（B1/B2 原始數字跑動中已見，明示）。
- 事故：b2-chi（TF3286）中途 VM service restart、relay bridge unit 消失（/etc 被清既有模式），capture 中斷判 INCONCLUSIVE；canonical copy 恢復 unit、relay session 以新 epoch 重開（token 唔入報告/commit），板靜止 145/4570/135 輸出 0 無 FAULT，機器自主完成該腿；按 §53.4 重跑 1 次 b2-chi2（TF3287）完整入判。b2-chi 原始 capture 保留唔入判。
- Freshness 發現（限 30 kg/46.76–46.82 V/50-50）：reply-age p95 B V 284–484/H 256–260/T 161–168 ms，全部入界；STALE 分類佔比 V/H 約 8–22% tick（cls 計數逐輪見 capture dump）；snapshot-missed 每輪每軸 62–165 幀；拒收 framing V 0–69、H 0–2、T 0–45，M1 range V 5–18；PWM V cmd→CCR 約 50.0–50.9 ms、H/T 3–4 us、LATCH count=0；電壓 FVOLT age 1–58 s、品質一律 UNTRUSTED_NO_CRC。最差腿：b2-small down jerk 620（入門）＋spread_final 6008 已知缺陷；spread_final 全臂同型（panel up 1447–1852、Small 5407–6609）。

## STOP 回歸（B 臂，TF3298）

Small up 運動中 stop:1：host 發送至首個全零 BM 446 ms（含 relay 傳遞，板解析 `uart stop` 後首全零 BM 約 113 ms host 觀測）；8 s 零復活、靜止位 1764/1559/221 不變；遲到 ver:50/lat:50/hor:-50 全被拒（manual output refused: stop contract）；合法新計劃重啟 home/stand/finish complete；final 靜止 532/990/206 輸出 0、無 FAULT。STOP PASS，停車契約唔破壞。

## 第 2 項（H 末段）前置缺口

v2 不採納，freshness 證據**唔自動帶入**第 2 項。前置缺口明列：(1) frame interval 量測口徑未達採納門——須 v3 預註冊先修 hist 桶粒度（建議：固件細桶如 200/250/300/400 分界或導出精確 p95，bin 餘量僅 296 B 須先計；或界公式事前計入桶寬），再跑 A/B 非劣判定；(2) reply-age/STALE/PWM 邊沿/電壓品質數字本身完整可用作第 2 項設計參考（量測事實），但「觀測鏈已採納燒默認」結論唔成立，板現行 a4784c2e 無 FR 流；第 2 項若需板上 freshness 數據，須先完成 v3 採納或另行預註冊授權 B 固件臨時上板量測。

## 未測/殘餘風險

- 80 kg、掛點/姿態、其他速度/軌跡、電壓回落（42–46 V）未測；電氣停止未量引腳（PWM 邊沿只係 CCR 軟件寫零）；UART 硬件到達時刻未取得（handler accept proxy）；E-stop 物理按鍵、panel opcode2/6、自動鎖腳 IR、FAULT→faultack→RUN 真機未測（沿停車契約未測項）。
- 候選 bin 距 setting 頁僅 296 B；ring 32 溢位有計數；jerk 歸因規則今次未被觸發，其實戰有效性未驗證（v1 尖峰今次無重現，B Small down jerk 374–620）。
- relay bridge unit 會因 VM restart//etc 清除消失，須 canonical copy 恢復；session 須新 epoch 重開。

## 逐腿表（host scorer REV 口徑）
| 輪次 | TF | 腿 | delay_rev ms | CV | jerk | pause | spread_final ms | err V/H/T | REV |
|---|---|---|---|---|---|---|---|---|---|
| a1-panel | 3276 | up | 400 | 0.027 | 124 | 0 | 1547 | [-17.0, -11.0, 2.0] | FAIL:spread_final |
| a1-panel | 3276 | down | 300 | 0.031 | 346 | 0 | vacuous | [-81.0, 26.0, -1.0] | PASS |
| b1-panel | 3279 | up | 400 | 0.026 | 133 | 0 | 1748 | [-46.0, -7.0, 3.0] | FAIL:spread_final |
| b1-panel | 3279 | down | 300 | 0.027 | 232 | 0 | vacuous | [-81.0, 20.0, 3.0] | PASS |
| a1-chi | 3277 | up | 279 | 0.035 | 228 | 0 | vacuous | [-5.0, -23.0, -18.0] | PASS |
| a1-chi | 3277 | down | 301 | 0.07 | 559 | 0 | vacuous | [-89.0, 12.0, 17.0] | PASS |
| b1-chi | 3280 | up | 280 | 0.038 | 253 | 0 | vacuous | [-22.0, -23.0, -19.0] | PASS |
| b1-chi | 3280 | down | 300 | 0.073 | 560 | 0 | vacuous | [-89.0, 19.0, 15.0] | PASS |
| a1-small | 3278 | up | 309 | 0.025 | 213 | 0 | 6204 | [18.0, -5.0, 5.0] | FAIL:spread_final |
| a1-small | 3278 | down | 300 | 0.089 | 406 | 0 | 5707 | [8.0, 17.0, 0.0] | FAIL:spread_final |
| b1-small | 3281 | up | 300 | 0.026 | 159 | 0 | 6608 | [-26.0, -67.0, 3.0] | FAIL:landing,spread_final |
| b1-small | 3281 | down | 300 | 0.092 | 563 | 0 | 5903 | [29.0, 17.0, 7.0] | FAIL:spread_final |
| a2-panel | 3282 | up | 395 | 0.032 | 246 | 0 | 1647 | [11.0, -2.0, 4.0] | FAIL:spread_final |
| a2-panel | 3282 | down | 300 | 0.03 | 330 | 0 | vacuous | [-78.0, 34.0, 1.0] | FAIL:landing |
| b2-panel | 3285 | up | 401 | 0.027 | 126 | 0 | 1753 | [16.0, 10.0, 5.0] | FAIL:spread_final |
| b2-panel | 3285 | down | 300 | 0.03 | 341 | 0 | vacuous | [-51.0, -4.0, 2.0] | PASS |
| a2-chi | 3283 | up | 277 | 0.033 | 158 | 0 | vacuous | [-11.0, -23.0, -17.0] | PASS |
| a2-chi | 3283 | down | 300 | 0.069 | 554 | 0 | vacuous | [-89.0, 42.0, 13.0] | FAIL:landing |
| b2-chi2 | 3287 | up | 280 | 0.037 | 243 | 0 | vacuous | [-18.0, -23.0, -19.0] | PASS |
| b2-chi2 | 3287 | down | 301 | 0.054 | 354 | 0 | vacuous | [-89.0, 4.0, 14.0] | PASS |
| a2-small | 3284 | up | 368 | 0.03 | 177 | 0 | 5407 | [-2.0, -52.0, 7.0] | FAIL:landing,spread_final |
| a2-small | 3284 | down | 300 | 0.077 | 400 | 0 | 6208 | [9.0, -7.0, 2.0] | FAIL:spread_final |
| b2-small | 3288 | up | 264 | 0.028 | 195 | 0 | 6508 | [-39.0, -39.0, 5.0] | FAIL:landing,spread_final |
| b2-small | 3288 | down | 301 | 0.093 | 620 | 0 | 6008 | [7.0, -8.0, 4.0] | FAIL:spread_final |
| a3-panel | 3289 | up | 395 | 0.03 | 241 | 0 | 1452 | [10.0, 11.0, 2.0] | FAIL:spread_final |
| a3-panel | 3289 | down | 401 | 0.029 | 265 | 0 | vacuous | [-73.0, 19.0, -1.0] | PASS |
| b3-panel | 3292 | up | 400 | 0.03 | 238 | 0 | 1852 | [-26.0, -8.0, 5.0] | FAIL:spread_final |
| b3-panel | 3292 | down | 300 | 0.028 | 265 | 0 | vacuous | [-77.0, 9.0, 5.0] | PASS |
| a3-chi | 3290 | up | 277 | 0.043 | 312 | 0 | vacuous | [-7.0, -23.0, -18.0] | PASS |
| a3-chi | 3290 | down | 300 | 0.061 | 380 | 0 | vacuous | [-89.0, -3.0, 15.0] | PASS |
| b3-chi | 3293 | up | 280 | 0.039 | 264 | 0 | vacuous | [-14.0, -23.0, -19.0] | PASS |
| b3-chi | 3293 | down | 301 | 0.072 | 555 | 0 | vacuous | [-89.0, -2.0, 15.0] | PASS |
| a3-small | 3291 | up | 301 | 0.032 | 431 | 0 | 5407 | [-10.0, -26.0, 2.0] | FAIL:spread_final |
| a3-small | 3291 | down | 301 | 0.086 | 394 | 0 | 6204 | [44.0, -3.0, 0.0] | FAIL:spread_final |
| b3-small | 3294 | up | 300 | 0.026 | 155 | 0 | 6609 | [-32.0, -72.0, 1.0] | FAIL:landing,spread_final |
| b3-small | 3294 | down | 300 | 0.082 | 374 | 0 | 6008 | [37.0, -8.0, 1.0] | FAIL:spread_final |
| boff-panel | 3295 | up | 400 | 0.029 | 238 | 0 | 1447 | [-2.0, -6.0, 3.0] | FAIL:spread_final |
| boff-panel | 3295 | down | 301 | 0.027 | 238 | 0 | vacuous | [-78.0, 13.0, -4.0] | PASS |
| boff-chi | 3296 | up | 277 | 0.035 | 159 | 0 | vacuous | [-5.0, -23.0, -18.0] | PASS |
| boff-chi | 3296 | down | 301 | 0.058 | 362 | 0 | vacuous | [-89.0, 17.0, 15.0] | PASS |
| boff-small | 3297 | up | 300 | 0.035 | 205 | 0 | 5907 | [28.0, -1.0, 5.0] | FAIL:spread_final |
| boff-small | 3297 | down | 301 | 0.098 | 432 | 0 | 5603 | [8.0, -6.0, 8.0] | FAIL:spread_final |

## 逐輪 freshness 表（age：A/B-off 為 POLL proxy、B 為 FR age；frame：A/B-off 為運動窗 POLL p95 精確值、B 為運動窗 hist 桶上界）
| 輪次 | tick p95/max ms | BM gap>200 | V/H/T age p95 ms | V/H/T frame p95 ms | posupd p95 V/H/T | WARN | FAULT |
|---|---|---|---|---|---|---|---|
| a1-panel | 101/163 | 0 | [293, 268, 167] | [175, 200, 174] | [101, 300, 201] | 0 | 0 |
| b1-panel | 101/173 | 0 | [285, 259, 162] | [250, 250, 250] | [104, 300, 201] | 0 | 0 |
| a1-chi | 104/162 | 0 | [295, 269, 169] | [301, 301, 175] | [112, 301, 200] | 1 | 0 |
| b1-chi | 104/162 | 0 | [290, 259, 162] | [500, 500, 250] | [106, 301, 201] | 0 | 0 |
| a1-small | 104/157 | 0 | [294, 269, 171] | [301, 301, 178] | [107, 301, 156] | 1 | 0 |
| b1-small | 104/174 | 0 | [484, 260, 168] | [500, 500, 250] | [156, 301, 107] | 1 | 0 |
| a2-panel | 101/163 | 0 | [294, 268, 166] | [131, 200, 173] | [102, 300, 200] | 1 | 0 |
| b2-panel | 101/163 | 0 | [284, 256, 161] | [150, 250, 250] | [104, 300, 201] | 0 | 0 |
| a2-chi | 105/162 | 0 | [295, 269, 170] | [301, 301, 177] | [105, 301, 201] | 1 | 0 |
| b2-chi2 | 104/162 | 0 | [289, 259, 162] | [500, 500, 250] | [106, 301, 201] | 0 | 0 |
| a2-small | 105/161 | 0 | [395, 269, 171] | [301, 301, 178] | [106, 301, 107] | 1 | 0 |
| b2-small | 104/157 | 0 | [484, 260, 167] | [500, 500, 250] | [107, 301, 107] | 1 | 0 |
| a3-panel | 101/162 | 0 | [294, 263, 167] | [137, 201, 173] | [101, 300, 201] | 0 | 0 |
| b3-panel | 101/162 | 0 | [285, 259, 162] | [150, 250, 250] | [101, 300, 201] | 0 | 0 |
| a3-chi | 104/162 | 0 | [298, 269, 170] | [301, 301, 177] | [106, 301, 200] | 1 | 0 |
| b3-chi | 104/162 | 0 | [285, 260, 162] | [500, 500, 250] | [105, 301, 200] | 1 | 0 |
| a3-small | 104/157 | 0 | [394, 269, 169] | [304, 301, 178] | [157, 301, 151] | 1 | 0 |
| b3-small | 104/156 | 0 | [385, 260, 162] | [500, 500, 250] | [156, 301, 151] | 1 | 0 |
| boff-panel | 101/162 | 0 | [293, 268, 170] | [131, 201, 177] | [101, 300, 201] | 0 | 0 |
| boff-chi | 104/162 | 0 | [296, 269, 171] | [301, 301, 177] | [156, 301, 201] | 1 | 0 |
| boff-small | 104/157 | 0 | [393, 269, 171] | [301, 301, 178] | [157, 301, 106] | 0 | 0 |
