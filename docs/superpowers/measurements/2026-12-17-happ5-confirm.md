# happ5 確認跑報告：V delay 歸因＋量子口徑＋原參再 ABAB（spec §58，2026-12-17）

## 結論先行：happ5 不採納（嚴格按 §58.3 預註冊判定），板已回滾 a4784c2e

- 用戶 2026-12-17 14:53 HKT 拍板預註冊確認跑。預註冊 §58 commit 5b6bab9（push＋遠端 byte diff OK、issue #4 留言 7797907736）。happ5 原參不變（cap low14/k0.021/floor16/zone1200、thresh=min(v,260)×age_eff+min(v,320)×coast_true+bias、age 上限 0.22 s），候選 bin 125848 B SHA256 `6c676c4178590435dd58c014b4a67285a03c6eda42c5f41b369e09fa4379c6c8`（ceiling OK 餘量 4200 B），500 ms 門值不動。
- 確認 ABAB（B 先行交錯 3 block、18 輪 36 腿 TF3409–3427、30 kg、50/50、46.50–46.54 V，wp 回顯全符、PHASE n 全符）：H 門全勝——B err_h 超 ±30 0/18、max27、median|err|13.0、panel+Small spread_final 中位 2403 ms vs A 1/18、max34、median19.0、spread5407；reverse 兩臂全過；B WARN 0（A WARN 5 均 H overshoot）、FAULT 0；運動中 STOP PASS（TF3428，見下）；V pause/CV/jerk B 無 FAIL（pause0、CV≤0.097、jerk≤592）。
- **V delay 門唔過（三項）**：B cf-b2-panel up delay_rev=601 ms，§58.2 分類 definite-over（>600，量子區間 I_BM=(501,601] 全超 500）；合併兩批 36 輪 B point-FAIL 2/36 腿（§57 501＋確認 601）> A 0＋1 容許；Chi up cell 合併中位平移 B−A=101.0 ms >100 ms 守衛（其餘 cell ≤49.5）。確認批 B point-FAIL=1 腿本身合規，但 definite-over＋合併率＋平移守衛任一已判唔過。唔事後改門/改參再跑，唔燒默認。
- 板終態：回滾 a4784c2e（125280 B，SHA256 `a4784c2e310ea0e1d530b174de5eac7ab416059121d7abd0523648cfb5397f2d`，ceiling OK 餘量 4768 B）燒錄 stage=done，靜止 508/1002/199、輸出 0、默認 segplan=1 happ=0 hfloor=24、kp_v=0.0028/ki_v=0.0074 無漂移、30 kg 未卸、未關機（等用戶指示）、TF 當前段 3430。happ5 代碼留 repo（runtime happ:5 可用，默認 0）。

## 實施記錄與證據

- 開工核實：Geek homelink-6dec20 在線、relay bridge 3333/3335 listening（單 bridge）、板靜止 496/1005/206 輸出 0、pid 默認無漂移、TF 當前段 3408。燒 happ5 bin 後靜止 496/1005/206、輸出 0、默認 happ=0 先運動。
- 作廢輪：cf-b3-chi 首跑（TF3422）服務重啟打斷、捕獲截斷（up 途中），板自行完成 up 靜止 4002/0/319 輸出 0；relay bridge unit 被清、由 canonical copy 恢復（單 bridge，3333/3335 listening）、session 新 epoch 重開（token 唔入報告/commit）、作廢捕獲保留（captures/cf-b3-chi-void-service-restart.log）、重跑 TF3423 有效。definite-over 喺 cf-b2-panel 出現後，§58 kill 清單唔含 delay，按預註冊跑完 18 輪取完整歸因/合併樣本，判定唔受影響。
- 回滾燒錄首次兩次 `failed to allocate the staging buffer`（Geek staging 殘留），板全程靜止輸出 0；Geek reboot 後燒錄 stage=done、relay session 重開核實終態。TF 段因 reboot 由 3429 跳 3430。
- 運動中 STOP（TF3428，B happ5 Small up，V1312/H2218 輸出 36.9/−74.5/−46.2 時 stop:1）：stop 解析後首 BM 三軸 OUT=0（send→零輸出 BM 約 605 ms 含 relay 傳遞，LATCH 無 BM 欄、遲到 lat:50 被拒作契約證據）；8 s 零復活（nz_bm=0、位置 1799/1364/212 不變）；遲到 ver:50/lat:50/hor:-50 全拒（manual output refused: stop contract）；合法新計劃重啟 complete、final 靜止 508/1002/200 輸出 0、無 FAULT。
- 抽查/全查明示：**全查**——確認批 18 輪逐腿 host scorer（§44 修訂主判＋舊口徑並列，SCORE mismatch 全 0、valid 全 True、BM 運動缺口>200 ms 零）＋歸因腳本兩批 72 腿同算（delay 重算與 host scorer 逐腿差 ≤1.5 ms assert 全過）。TF segment-per-test rotate 記段號、未全量拉取（先問用戶規則），判分以 relay capture 為準，屬抽查級 TF 證據。BMS 部分輪未落捕獲窗，電壓以同批他輪為準（46.50–46.54 V，UNTRUSTED_NO_CRC）。
- 未測：80 kg、掛點/姿態、電壓回落 42–46 V、其他速度檔/軌跡（Siu/Moon/revchi 未跑）、E-stop 物理按鍵、panel opcode2/6、自動鎖腳 IR、FAULT→faultack→RUN 真機、真機械起步時刻、gated 樣本真 age、PWM 電氣邊沿、固件內部 seg 推進 tick。結論限 30 kg、46.50–46.54 V（確認批）／46.55–46.60 V（§57 批）、50/50、panel/Chi/Small。

## 合併 36 輪 V delay 分析（§58.2/58.3 口徑）

| 批 | 臂 | 腿數 | point-FAIL（>500） | marginal（500–600） | definite-over（>600） | delay max |
|---|---|---:|---:|---:|---:|---:|
| §57 | A happ0 | 18 | 0 | 0 | 0 | 401 |
| §57 | B happ5 | 18 | 1（ab5-b2-panel up 501） | 1 | 0 | 501 |
| 確認 | A happ0 | 18 | 0 | 0 | 0 | 496 |
| 確認 | B happ5 | 18 | 1（cf-b2-panel up 601） | 0 | 1 | 601 |
| 合併 | A | 36 | 0 | 0 | 0 | 496 |
| 合併 | B | 36 | 2 | 1 | 1 | 601 |

- 判定式：B 合併 point-FAIL 2 ≤ A 0＋1？**否**；B 全 marginal？**否**（601 definite）；確認批 B≤1？是（1）；definite=0？**否**；cell 中位平移守衛見下，Chi up 101.0>100 **否**。V 門唔過，happ5 不採納。
- H 合併統計（並列，唔取代確認批門）：A err_h 超差 3/36、max69、median17.0、spread 中位 4906.5；B 超差 0/36、max27、median10.5、spread 中位 2353。H 改善兩批一致，但 §12 安全門（V delay≤500）優先，唔以 H 改善抵銷。

## V delay 歸因（§58.1 分解，實測/推斷分列）

逐 cell 合併中位（A/B，72 腿同腳本）：

| cell | delay 中位 A→B（diff） | onset_rel 中位 A→B | mech 項中位 A→B | frozen-run 中位 A/B |
|---|---|---|---|---|
| panel up | 400.5→450.0（+49.5） | 0→0 | 400.5→450.0 | 9.5/2 |
| panel down | 300.5→300.0（−0.5） | 0→0 | 300.5→300.0 | 17/17.5 |
| chi up | 278.4→379.4（+101.0） | −116.6→−14.6 | 278.4→379.4 | 46/44 |
| chi down | 301→300（−1） | 0→0 | 301→300 | 17/17.5 |
| small up | 297→301（+4） | 0→0 | 297→301 | 18/18 |
| small down | 300→301（+1） | 0→0 | 300→301 | 17.5/17 |

實測：
- Panel up 兩臂 onset_rel 恒 0、bound 時刻 outV 13.6–13.8 兩臂相同、H 位/outH 相同量級——命令項零差異，delay 全屬 mech/encoder 項。首移動段 v_seg_speed 約 24.5 counts/s 蠕行，≥3 counts 門檻穿越呈量子化取值（400/496/500/501/601），A 亦有 496 一腿貼門；601 腿 jump=1 count、frozen-run=2、sample-age 代理 19 ms，POLL V 回覆間隔中位約 75 ms。兩批 B panel up delay 分布（400,501,500／400,601,400）尾部重於 A（401,400,401／400,496,400）。
- Chi up onset_rel 中位 A −116.6→B −14.6 ms（+102，一量子）：V 輸出 onset 相對 bound 系統性遲一 BM 量子，delay 中位同步 +101。確認批 B chi up 有 79/279 兩腿低值（onset −222/−116），分佈雙峰，唔係每腿必遲。
- Down/small 各 cell delay 中位差 ≤4 ms，onset 恒 0，無系統性平移。send→echo relay 往返代理逐腿記錄於 attribution.json，兩臂同量級，唔解釋 cell 差異。

推斷（標明，唔作判定依據）：
- Panel up：蠕行速度低＋encoder 75 ms 回覆間隔＋BM 100 ms 量子＋≥3 counts 門檻，令 delay 天然貼近 400–600 區間；happ5 只改 H cap/cut、panel seg0 V 命令兩臂逐字相同，601 尾部更似蠕行/編碼器穿越方差而非 V 命令延遲，但 B 兩批各一腿超門、A 零腿，按預註冊率判定照計，唔以機制推斷豁免。
- Chi up：V onset 隨 H 末段進度耦合（seg 推進/參考進度），happ5 H 末段 cap 令 H 進度尾段變慢、V onset 遲一量子，屬 H 改善換 V 延遲嘅系統性代價（仍在 500 門內，379 中位）；中位平移守衛 101>100 判唔過。耦合路徑未直測（固件 seg 推進 tick 無 log），屬推斷。
- 下一步如再立項，須先預註冊：例 panel seg0 V 蠕行參考/門檻穿越改善（幾何特徵門控、唔綁軌跡名）、Chi V onset 與 H 進度解耦、或 happ 劑量/cap 形狀再設計；唔喺本項改門重判。

## 確認批 ABAB 逐腿表（候選 bin 6c676c41，A happ0 vs B happ5，host scorer REV 口徑＋§58.1 分解）
| 輪次 | TF | 腿 | delay_rev | onset_rel | mech | jump | frozen | age代理 | CV | jerk | pause | spread_final | err V/H/T | REV |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| cf-b1-panel | 3409 | up | 400 | 0 | 400 | 2 | 1 | 44 | 0.027 | 119 | 0 | 1547 | [-44, -17, 2] | FAIL:spread_final |
| cf-b1-panel | 3409 | down | 401 | 0 | 401 | -154 | 18 | 19 | 0.028 | 254 | 0 | vacuous | [-78, -27, -2] | PASS |
| cf-b1-chi | 3410 | up | 379 | -12 | 379 | 4 | 21 | 66 | 0.039 | 242 | 0 | vacuous | [-20, -23, -20] | PASS |
| cf-b1-chi | 3410 | down | 300 | 0 | 300 | -30 | 17 | 62 | 0.069 | 544 | 0 | vacuous | [-89, -15, 15] | PASS |
| cf-b1-small | 3411 | up | 295 | 0 | 295 | 24 | 18 | 34 | 0.028 | 202 | 0 | 2503 | [-25, 2, 1] | FAIL:spread_final |
| cf-b1-small | 3411 | down | 301 | 0 | 301 | -23 | 18 | 57 | 0.091 | 399 | 0 | 2403 | [41, 6, 0] | FAIL:spread_final |
| cf-a1-panel | 3412 | up | 400 | 0 | 400 | 3 | 19 | 10 | 0.028 | 143 | 0 | 1748 | [-2, -2, 3] | FAIL:spread_final |
| cf-a1-panel | 3412 | down | 301 | 0 | 301 | -25 | 17 | 44 | 0.028 | 240 | 0 | vacuous | [-65, 23, 1] | PASS |
| cf-a1-chi | 3413 | up | 277 | -118 | 277 | 28 | 22 | 17 | 0.023 | 141 | 0 | vacuous | [-21, -23, -20] | PASS |
| cf-a1-chi | 3413 | down | 301 | 0 | 301 | -31 | 17 | 63 | 0.068 | 554 | 0 | vacuous | [-89, 17, 13] | PASS |
| cf-a1-small | 3414 | up | 298 | 0 | 298 | 6 | 18 | 60 | 0.031 | 431 | 0 | 4706 | [10, -26, 2] | FAIL:spread_final |
| cf-a1-small | 3414 | down | 301 | 0 | 301 | -19 | 17 | 57 | 0.084 | 379 | 0 | 6208 | [12, -2, 9] | FAIL:spread_final |
| cf-b2-panel | 3415 | up | 601 | 0 | 601 | 1 | 2 | 19 | 0.029 | 231 | 0 | 1447 | [-11, -19, 3] | FAIL:delay,spread_final |
| cf-b2-panel | 3415 | down | 294 | 0 | 294 | -34 | 17 | 31 | 0.031 | 350 | 0 | vacuous | [-23, 0, -2] | PASS |
| cf-b2-chi | 3416 | up | 79 | -222 | 79 | -9 | 66 | 62 | 0.044 | 265 | 0 | vacuous | [1, -23, -20] | PASS |
| cf-b2-chi | 3416 | down | 301 | 0 | 301 | -33 | 18 | 57 | 0.067 | 556 | 0 | vacuous | [-89, -13, 17] | PASS |
| cf-b2-small | 3417 | up | 301 | 0 | 301 | 10 | 18 | 60 | 0.036 | 230 | 0 | 2303 | [24, 1, 2] | FAIL:spread_final |
| cf-b2-small | 3417 | down | 300 | 0 | 300 | -36 | 17 | 39 | 0.097 | 423 | 0 | 2403 | [12, 12, 6] | FAIL:spread_final |
| cf-a2-panel | 3418 | up | 496 | 0 | 496 | 1 | 1 | 38 | 0.030 | 127 | 0 | 1452 | [9, 9, 2] | FAIL:spread_final |
| cf-a2-panel | 3418 | down | 300 | 0 | 300 | -26 | 18 | 44 | 0.031 | 356 | 0 | vacuous | [-41, 11, 5] | PASS |
| cf-a2-chi | 3419 | up | 277 | -118 | 277 | 32 | 68 | 11 | 0.048 | 323 | 0 | vacuous | [-23, -23, -19] | PASS |
| cf-a2-chi | 3419 | down | 301 | 0 | 301 | -80 | 17 | 15 | 0.061 | 372 | 0 | vacuous | [-89, 4, 14] | PASS |
| cf-a2-small | 3420 | up | 296 | 0 | 296 | 21 | 18 | 34 | 0.026 | 155 | 0 | 6608 | [15, 3, 4] | FAIL:spread_final |
| cf-a2-small | 3420 | down | 300 | 0 | 300 | -35 | 17 | 39 | 0.099 | 438 | 0 | 5407 | [9, 2, 6] | FAIL:spread_final |
| cf-b3-panel | 3421 | up | 400 | 0 | 400 | 3 | 19 | 10 | 0.063 | 592 | 0 | 1848 | [18, -6, 4] | FAIL:spread_final |
| cf-b3-panel | 3421 | down | 300 | 0 | 300 | -29 | 17 | 43 | 0.029 | 339 | 0 | vacuous | [-35, -13, 2] | PASS |
| cf-b3-chi | 3423 | up | 279 | -116 | 279 | 29 | 68 | 17 | 0.048 | 321 | 0 | vacuous | [-36, -23, -20] | PASS |
| cf-b3-chi | 3423 | down | 300 | 0 | 300 | -57 | 17 | 39 | 0.056 | 374 | 0 | vacuous | [-89, -21, 16] | PASS |
| cf-b3-small | 3424 | up | 301 | 0 | 301 | 9 | 18 | 60 | 0.036 | 220 | 0 | 2403 | [27, 3, 5] | FAIL:spread_final |
| cf-b3-small | 3424 | down | 301 | 0 | 301 | -35 | 17 | 40 | 0.097 | 420 | 0 | 2503 | [11, 0, 8] | FAIL:spread_final |
| cf-a3-panel | 3425 | up | 400 | 0 | 400 | 2 | 1 | 44 | 0.029 | 237 | 0 | 1653 | [-17, 34, 1] | FAIL:landing,spread_final |
| cf-a3-panel | 3425 | down | 300 | 0 | 300 | -26 | 18 | 44 | 0.030 | 343 | 0 | vacuous | [-24, 21, 4] | PASS |
| cf-a3-chi | 3426 | up | 279 | -116 | 279 | 31 | 68 | 10 | 0.031 | 309 | 0 | vacuous | [20, -23, -18] | PASS |
| cf-a3-chi | 3426 | down | 301 | 0 | 301 | -76 | 18 | 14 | 0.059 | 383 | 0 | vacuous | [-89, 23, 14] | PASS |
| cf-a3-small | 3427 | up | 295 | 0 | 295 | 22 | 17 | 33 | 0.027 | 184 | 0 | 5407 | [-34, -25, 1] | FAIL:spread_final |
| cf-a3-small | 3427 | down | 300 | 0 | 300 | -43 | 18 | 39 | 0.086 | 431 | 0 | 6509 | [1, 17, 1] | FAIL:spread_final |
