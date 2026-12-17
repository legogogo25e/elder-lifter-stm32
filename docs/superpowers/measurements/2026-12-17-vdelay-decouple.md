# V delay 解耦＋happ5 組合報告：Chi onset 直測＋段轉換 boost／蠕行地板 ABAB（spec §59，2026-12-17）

## 結論先行：組合包不採納（嚴格按 §59.3 預註冊判定），板已回滾 a4784c2e

- 用戶 2026-12-17 16:09 HKT 拍板立項。預註冊 §59 commit a293fea（push＋遠端 byte-diff OK、issue #4 留言 7799637884）；候選 commit 6c32b9a（TDD RED 3→GREEN test_vdelay_decouple 4、host 全量 530 OK、test_replay_gated 缺 fixture 未覆蓋明列）。候選 bin 126488 B SHA256 `387164d6eb5b5f8b8368d93e6b459ab6a9a68e9acef22a537b24de4f7949c41e`（A 基底 3ce23c6＋happ4/happ5 patch，ceiling OK 餘量 3560 B，默認 happ=0 vdec=0）。
- ABAB 交錯 3 block、18 輪 36 腿 TF3448–3466、30 kg、50/50、46.41–46.46 V，wp 回顯全符、PHASE n 全符、valid 全 True、BM 運動缺口>200 ms 零。A＝happ:0＋vdec:0、B＝happ:5＋vdec:1，同 bin runtime 切換。
- **H 門全勝**：B err_h 超 ±30 0/18、max23、median|err|5.0、panel+Small spread_final 中位 2603 ms vs A 6/18、max76、median23.0、spread5106；reverse 兩臂全過；B WARN 0（A WARN 8 均 H overshoot）、FAULT 0；運動中 STOP PASS（TF3468，見下）。
- **V delay 門過**：B point-FAIL（>500）0 腿、definite-over（>600）0，A point-FAIL 1 腿（vd-a3-panel up 4502，蠕行全段 stuck 基線尾部）；判定式 B0 ≤ A1+1 成立。Cell delay 中位平移 B−A：panel up +4、panel down +99、chi up 0.0、chi down 0、small up −1、small down 0，全 ≤100 ms 守衛（panel down 貼線，見歸因）。Chi up 中位平移由 §58 合併 +101 降至 0；panel up B delay 300/401/401、無超門。
- **V 平滑門唔過（一項）**：B vd-b2-small up jerk RMS 1063 >950，A 全部腿 jerk ≤749、無 jerk FAIL 型，屬 B 新增 FAIL 型（pause_rev 兩臂全 0、CV B ≤0.110／A ≤0.120 均 ≤0.15）。按 §59.3「B 無新增 FAIL 型」判定唔過，唔事後改門/改參再跑，唔燒默認 happ=5/vdec=1。
- 板終態：回滾 a4784c2e（125280 B，SHA256 `a4784c2e310ea0e1d530b174de5eac7ab416059121d7abd0523648cfb5397f2d`，ceiling OK 餘量 4768 B）燒錄 stage=done，靜止 510/1001/200、輸出 0、默認 segplan=1 happ=0 hfloor=24、kp_v=0.0028/ki_v=0.0074 無漂移、30 kg 未卸、未關機（等用戶指示）、TF 當前段 3468。happ5＋vdec 代碼留 repo（runtime happ:5/vdec:1 可用，默認 0）。

## 耦合直測結論（§59.1，既有 36 輪離線分解，實測）

- 代碼路徑：segplan elapsed wall-clock、ref 純時間函數；happ cap/cut 只 final segment 生效。Chi up seg0 至 seg1 V onset 前 happ 段內零作用，§58「H 末段進度耦合」段內推斷推翻。
- Chi up onset＝固件 SEG k=1 轉換（outV 0→16.0–16.2），相對 host 名義 bound 中位 A −117／B −15 ms；onset→首≥3 兩臂同約 390 ms（duty16 三 still tick→stall boost 26.5→移動）。成因鏈：happ5 home H 落點更貼（up 起點 H 中位 B4597 vs A4571）→seg0 H 距離長→固件邊界遲過 host 名義 bound 一量子。幾何/量測口徑耦合，唔係 V 命令變慢。
- Panel up 蠕行：creep duty 13.6→7.3 低於破靜摩擦約 12，V 移動約 3 counts 後全 seg0 stuck（ref 升至 2042、err 約 184）。本批 A vd-a3-panel up 更極端：首≥3 穿越 4502 ms（seg1 先移動），證基線蠕行尾部可達秒級。
- 候選機制驗證（本批 B）：段轉換 boost 令 chi up delay 中位與 A 齊平（279.4 vs 279.4，三腿 279/379/78）；蠕行地板令 panel up B delay ≤401、spread_final 中位改善（panel up spread B 1046–1552 vs A 1547–1748）。Panel down B delay 中位 400 vs A 301（+99 貼守衛線）：down 首移動段係高段速段，vdec boost 地板 34 低於 cruise duty 無作用，差異屬 mech/量子方差定系統性未直測，明列未結案。

## 實施記錄與證據

- 開工核實：Geek homelink-6dec20 在線、relay bridge 3333/3335 listening（單 bridge）、板靜止 507/1001/200 輸出 0、pid 默認無漂移、46.48 V。Relay session idle 關閉三次（開工、vd-b2-small setup 前、motion-stop setup 前），均新 epoch 重開（token 唔入報告/commit）；vd-b2-small 首跑 TF3459 作廢（捕獲截斷、板靜止 0/4579/142 輸出 0）重跑 TF3460 有效；motion-stop 首試 TF3467 未運動作廢、重跑 TF3468 有效。作廢捕獲保留。
- 運動中 STOP（TF3468，B happ5+vdec1 Small up，V1430/H2151 輸出 36.5/−74.5/−46.5 時 stop:1）：stop 後 BM 輸出歸零（send→零輸出 BM 約 908 ms 含 relay 傳遞，LATCH 無 BM 欄、遲到 lat:50 被拒作契約證據）；8 s 零復活（nz_bm=0、位置 1957/1302/207 不變）；遲到 ver:50/lat:50/hor:-50 全拒（manual output refused: stop contract，hor 行捕獲截斷但 nz_bm=0）；合法新計劃重啟 complete、final 靜止 510/1001/200 輸出 0、無 FAULT。
- jerk 歸因（記錄，唔作豁免）：vd-b2-small up V 序列與同臂他輪同形（cruise duty 約 37、段速 900，vdec boost 地板 22 無作用、蠕行地板唔命中），jerk 尖峰疑編碼器階梯採樣相位（300 ms 窗位移 337 vs 典型約 250 counts）；路徑未直測，屬推斷。按預註冊新增型判定照計。
- 抽查/全查明示：**全查**——18 輪逐腿 host scorer（§44 修訂主判＋舊口徑並列，SCORE mismatch 僅 vd-b3-small 1 處、valid 全 True、BM 運動缺口>200 ms 零）＋耦合離線分解 36 輪。TF segment-per-test rotate 記段號、未全量拉取（先問用戶規則），判分以 relay capture 為準，屬抽查級 TF 證據。BMS 部分輪未落捕獲窗，電壓以同批他輪為準（46.41–46.46 V，UNTRUSTED_NO_CRC）。
- 未測：80 kg、掛點/姿態、電壓回落 42–46 V、其他速度檔/軌跡（Siu/Moon/revchi 未跑）、E-stop 物理按鍵、panel opcode2/6、自動鎖腳 IR、FAULT→faultack→RUN 真機、負向蠕行破靜摩擦、panel down delay +99 成因、jerk 尖峰路徑。結論限 30 kg、46.41–46.46 V、50/50、panel/Chi/Small。
- 下一步如再立項須先預註冊：例 jerk 採樣相位歸因口徑（freshness §54 曾預註冊 robust jerk 歸因上限 2 腿，可參照但唔回溯本批）、或 vdec 劑量/門控再設計；唔喺本項改門重判。

## ABAB 逐腿表（候選 bin 387164d6，A happ0+vdec0 vs B happ5+vdec1，host scorer REV 口徑）
| 輪次 | TF | 腿 | delay_rev | CV | jerk | pause_rev | spread_final | err V/H/T | REV fails |
|---|---:|---|---:|---:|---:|---:|---:|---|---|
| vd-a1-panel | 3448 | up | 397 | 0.029 | 130 | 0 | 1553 | [1.0, 9.0, 0.0] | spread_final |
| vd-a1-panel | 3448 | down | 400 | 0.026 | 227 | 0 | vacuous | [-19.0, 8.0, -1.0] | PASS |
| vd-a1-chi | 3449 | up | 279 | 0.038 | 235 | 0 | vacuous | [-35.0, -23.0, -17.0] | PASS |
| vd-a1-chi | 3449 | down | 301 | 0.058 | 356 | 0 | vacuous | [-89.0, 19.0, 14.0] | PASS |
| vd-a1-small | 3450 | up | 300 | 0.038 | 222 | 0 | 5006 | [24.0, -76.0, 6.0] | landing,spread_final |
| vd-a1-small | 3450 | down | 300 | 0.086 | 344 | 0 | 5808 | [33.0, -17.0, 0.0] | spread_final |
| vd-b1-panel | 3451 | up | 300 | 0.031 | 126 | 0 | 1552 | [-5.0, -6.0, 1.0] | spread_final |
| vd-b1-panel | 3451 | down | 301 | 0.027 | 248 | 0 | vacuous | [-30.0, -9.0, -2.0] | PASS |
| vd-b1-chi | 3452 | up | 279 | 0.045 | 258 | 0 | vacuous | [-6.0, -23.0, -20.0] | PASS |
| vd-b1-chi | 3452 | down | 300 | 0.092 | 438 | 0 | vacuous | [-89.0, 14.0, 15.0] | PASS |
| vd-b1-small | 3453 | up | 301 | 0.028 | 203 | 0 | 2803 | [-32.0, 0.0, 0.0] | spread_final |
| vd-b1-small | 3453 | down | 301 | 0.091 | 385 | 0 | 3104 | [47.0, 1.0, 0.0] | spread_final |
| vd-a2-panel | 3454 | up | 397 | 0.029 | 238 | 0 | 1547 | [9.0, 11.0, 3.0] | spread_final |
| vd-a2-panel | 3454 | down | 301 | 0.032 | 331 | 0 | vacuous | [-32.0, -7.0, 5.0] | PASS |
| vd-a2-chi | 3455 | up | 279 | 0.035 | 173 | 0 | vacuous | [17.0, -23.0, -17.0] | PASS |
| vd-a2-chi | 3455 | down | 301 | 0.049 | 367 | 0 | vacuous | [-89.0, 47.0, 14.0] | landing |
| vd-a2-small | 3456 | up | 295 | 0.038 | 232 | 0 | 7409 | [19.0, -65.0, 3.0] | landing,spread_final |
| vd-a2-small | 3456 | down | 301 | 0.120 | 604 | 0 | 6408 | [-7.0, -28.0, 6.0] | spread_final |
| vd-b2-panel | 3457 | up | 401 | 0.036 | 123 | 0 | 1046 | [-15.0, -3.0, 2.0] | spread_final |
| vd-b2-panel | 3457 | down | 401 | 0.026 | 239 | 0 | vacuous | [-41.0, -18.0, -2.0] | PASS |
| vd-b2-chi | 3458 | up | 379 | 0.041 | 317 | 0 | vacuous | [-18.0, -23.0, -20.0] | PASS |
| vd-b2-chi | 3458 | down | 301 | 0.067 | 538 | 0 | vacuous | [-89.0, -16.0, 15.0] | PASS |
| vd-b2-small | 3460 | up | 296 | 0.091 | 1063 | 0 | 2503 | [0.0, 8.0, 0.0] | jerk,spread_final |
| vd-b2-small | 3460 | down | 301 | 0.110 | 888 | 0 | 2703 | [8.0, 2.0, 6.0] | spread_final |
| vd-a3-panel | 3461 | up | 4502 | 0.063 | 749 | 0 | 1748 | [-31.0, 29.0, 2.0] | delay,spread_final |
| vd-a3-panel | 3461 | down | 301 | 0.031 | 361 | 0 | vacuous | [-11.0, 16.0, -1.0] | PASS |
| vd-a3-chi | 3462 | up | 277 | 0.032 | 162 | 0 | vacuous | [-36.0, -23.0, -17.0] | PASS |
| vd-a3-chi | 3462 | down | 301 | 0.099 | 443 | 0 | vacuous | [-89.0, 37.0, 14.0] | landing |
| vd-a3-small | 3463 | up | 297 | 0.037 | 231 | 0 | 5106 | [14.0, -46.0, 6.0] | landing,spread_final |
| vd-a3-small | 3463 | down | 301 | 0.076 | 374 | 0 | 5607 | [29.0, -45.0, 1.0] | landing,spread_final |
| vd-b3-panel | 3464 | up | 401 | 0.038 | 128 | 0 | 1052 | [9.0, 1.0, 1.0] | spread_final |
| vd-b3-panel | 3464 | down | 400 | 0.028 | 254 | 0 | vacuous | [-18.0, -2.0, -1.0] | PASS |
| vd-b3-chi | 3465 | up | 78 | 0.041 | 273 | 0 | vacuous | [-27.0, -23.0, -20.0] | PASS |
| vd-b3-chi | 3465 | down | 301 | 0.060 | 362 | 0 | vacuous | [-89.0, -2.0, 16.0] | PASS |
| vd-b3-small | 3466 | up | 295 | 0.028 | 199 | 0 | 2603 | [-31.0, 4.0, 1.0] | spread_final |
| vd-b3-small | 3466 | down | 301 | 0.091 | 403 | 0 | 2804 | [46.0, 4.0, 0.0] | spread_final |
