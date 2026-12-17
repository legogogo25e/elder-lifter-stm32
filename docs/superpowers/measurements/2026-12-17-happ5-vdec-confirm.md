# happ5+vdec 確認跑報告：jerk 歸因口徑預註冊＋原參 ABAB（spec §60，2026-12-17）

## 結論先行：組合包採納，happ=5＋vdec=1 已燒為開機默認

- 用戶 2026-12-17 17:08 HKT 拍板。預註冊 §60 commit 2154951（push＋遠端 byte-diff OK、issue #4 留言 7801009836）；host 歸因工具 commit b9dccae（TDD RED→GREEN 6 測試、discover 536 OK）；默認改動 commit 6e8c4f2＋行尾修復 b559fd6（discover 537 OK）。§59 不採納判定維持，歸因口徑唔回溯。
- ABAB 交錯 3 block、18 輪 36 腿 TF3480–3497、30 kg、50/50、46.33–46.38 V（BMS UNTRUSTED_NO_CRC，部分輪 BMS 未落捕獲窗以同批他輪為準），wp 回顯全符（panel 5/chi 4/small 3）、PHASE n 全符（4/3/2）、valid 全 True、SCORE mismatch 0、BM 運動缺口>200 ms 零。A＝happ:0＋vdec:0、B＝happ:5＋vdec:1，同 bin `387164d6`（126488 B，ceiling OK 餘量 3560 B）runtime 切換。vd2-a1-small／vd2-a3-panel setup 首試 refused/wp-mismatch 後重試 complete（attempts=2，捕獲保留）。
- **H 門全過**：B err_h 超 ±30 0/18、max23、median|err|8.5、panel+Small spread_final 中位 2303 ms vs A 4/18、max63、median23.0、spread4202；reverse 兩臂全過；WARN B1／A8 均 H overshoot 同型（無新增型）、FAULT 0。
- **V 門全過**：B point-FAIL（delay_rev>500）0、definite-over（>600）0（A 亦 0，判定式 B0 ≤ A0+1）；cell delay 中位移 B−A：panel up −5、panel down +1、chi up +3、chi down +1、small up +2、small down −1，全 ≤100 ms 守衛；pause_rev 兩臂全 0、CV B ≤0.092／A ≤0.085；**jerk B 全腿 ≤950（max 943.6，vd2-b2-panel down）、A max 548.5，無超門腿，§60.1 歸因名額用 0/2**——歸因口徑本批未被觸發，唔構成放寬證據；主門 950 數值不變。
- **運動中 STOP PASS**（TF3498，B happ5+vdec1 Small up，V1317/H2205 輸出 36.6/−74.5/−46.8 時 stop:1）：stop 後首零輸出 BM 喺 send 後約 394 ms（含 relay 傳遞約 0.44–0.51 s 量級，LATCH 無 BM 欄、遲到 lat:50 被拒作契約證據）；8 s 零復活（nz_bm=0、位置 1699/1450/221 不變）；遲到 ver:50/lat:50/hor:-50 全拒（manual output refused: stop contract）；合法新計劃重啟 complete、靜止 501/1007/205 輸出 0、無 FAULT。停車契約未破壞。
- **採納燒默認**：cc_h_app 默認 0→5、cc_v_dec 默認 0→1（runtime happ:/vdec: 覆寫不變）。採納 bin 由 A 基底 3ce23c6＋happ4/happ5/vdec patch 重構建（改默認前重構 bin 與候選 387164d6 逐字節一致，main 樹未採納 freshness 觀測鏈唔入默認），Arm GNU 13.3.1，126496 B SHA256 `8c13144710e0cd29fcfe7839c5dffe8f0214ee59778f71b01ab41d1e82d420dc`，ceiling OK 餘量 3552 B；燒錄 stage=done，pid 回讀 segplan=1 happ=5 hfloor=24 vdec=1、kp_v=0.0028/ki_v=0.0074 無漂移。
- **純默認複核**（唔發 happ:/vdec: 命令，捕獲 #SEND 核實 0 次）：panel TF3501 err_h −17/−14、Chi TF3502 err_h −23/−21、Small TF3503 err_h +4/0，全入 ±30、stall 零、WARN/FAULT 0、valid 全 True。def-panel 首試 TF3500 喺 setup 期間因服務重啟中斷（未運動、板靜止 501/1007/205 輸出 0）作廢重跑，作廢捕獲保留；bridge systemd unit 隨重啟消失，按 canonical copy 恢復並驗證 127.0.0.1:3333/3335 listening（單 bridge），relay session 新 epoch 重開（token 唔入報告/commit）。
- 板終態：採納固件 8c131447 靜止 523/1000/199、輸出 0、默認 segplan=1 happ=5 hfloor=24 vdec=1、約 46.32 V、30 kg 未卸、未關機（等用戶指示）、TF 當前段 3503。

## 判定細節與證據

- jerk 歸因口徑（§60.1，逐字參 §54.1.2）：A 同 cell 基線乾淨＋cruise≤25＋duty 等效（mean 差≤1.0／sd 中位+1.0／step p95 中位+0.5）＋robust 300 ms-lag jerk≤950＋同腿 delay/pause/CV/reverse 全過＋全場上限 2 腿；工具 `tools/jerk_attribution.py` 逐腿全查輸出 new_fail_type_legs=0、attributed=0。非擬合明示維持：§59 死因腿 vd-b2-small up 離線套本口徑 step p95 1.1>0.7 唔獲歸因，本批 B jerk max 943.6 貼門但未超門，後續批次若超門照 §60.1 判定，唔事後改界。
- 已知缺陷不變（唔喺本項判定範圍）：panel up／Small spread_final 秒級超 500 ms（B 中位已改善至 1052／約 2600 量級仍超門）、Chi down err_v −89 貼容差、panel down delay 平移成因（§59 +99）本批 +1 未再現但成因仍未直測。
- 抽查/全查明示：**全查**——18 輪逐腿 host scorer（§44 修訂主判＋舊口徑並列）＋jerk 歸因逐腿 duty/robust 計算＋純默認複核 3 輪。TF segment-per-test rotate 記段號、未全量拉取（先問用戶規則），判分以 relay capture 為準，屬抽查級 TF 證據。
- 未測：80 kg、掛點/姿態、電壓回落 42–46 V、其他速度檔/軌跡（Siu/Moon/revchi 未跑）、E-stop 物理按鍵、panel opcode2/6、自動鎖腳 IR、FAULT→faultack→RUN 真機、負向蠕行破靜摩擦。結論限 30 kg、46.33–46.38 V、50/50、panel/Chi/Small。

## ABAB 逐腿表（候選 bin 387164d6，A happ0+vdec0 vs B happ5+vdec1，host scorer REV 口徑）
| 輪次 | TF | 腿 | delay_rev | CV | jerk | pause_rev | spread_final | err V/H/T | REV fails |
|---|---:|---|---:|---:|---:|---:|---:|---|---|
| vd2-a1-panel | 3480 | up | 401 | 0.029 | 130 | 0 | 1553 | [1.0, 21.0, 1.0] | spread_final |
| vd2-a1-panel | 3480 | down | 300 | 0.030 | 367 | 0 | vacuous | [11.0, -9.0, 0.0] | PASS |
| vd2-a1-chi | 3481 | up | 277 | 0.044 | 314 | 0 | vacuous | [-32.0, -23.0, -20.0] | PASS |
| vd2-a1-chi | 3481 | down | 300 | 0.068 | 548 | 0 | vacuous | [-89.0, 3.0, 16.0] | PASS |
| vd2-a1-small | 3482 | up | 295 | 0.025 | 180 | 0 | 5403 | [6.0, -25.0, 6.0] | spread_final |
| vd2-a1-small | 3482 | down | 300 | 0.081 | 393 | 0 | 4105 | [22.0, -55.0, 1.0] | landing,spread_final |
| vd2-b1-panel | 3483 | up | 396 | 0.036 | 128 | 0 | 1046 | [-13.0, -3.0, 2.0] | spread_final |
| vd2-b1-panel | 3483 | down | 401 | 0.032 | 287 | 0 | vacuous | [-20.0, 6.0, 3.0] | PASS |
| vd2-b1-chi | 3484 | up | 279 | 0.043 | 262 | 0 | vacuous | [-7.0, -23.0, -20.0] | PASS |
| vd2-b1-chi | 3484 | down | 301 | 0.092 | 436 | 0 | vacuous | [-89.0, -16.0, 16.0] | PASS |
| vd2-b1-small | 3485 | up | 296 | 0.027 | 177 | 0 | 2703 | [16.0, 3.0, 2.0] | spread_final |
| vd2-b1-small | 3485 | down | 301 | 0.090 | 384 | 0 | 2703 | [12.0, 12.0, 0.0] | spread_final |
| vd2-a2-panel | 3486 | up | 396 | 0.028 | 137 | 0 | 1547 | [-31.0, 1.0, 2.0] | spread_final |
| vd2-a2-panel | 3486 | down | 300 | 0.030 | 340 | 0 | vacuous | [-16.0, 9.0, -1.0] | PASS |
| vd2-a2-chi | 3487 | up | 179 | 0.042 | 309 | 0 | vacuous | [-16.0, -23.0, -20.0] | PASS |
| vd2-a2-chi | 3487 | down | 300 | 0.054 | 381 | 0 | vacuous | [-89.0, 26.0, 15.0] | PASS |
| vd2-a2-small | 3488 | up | 295 | 0.027 | 182 | 0 | 4202 | [14.0, -52.0, -1.0] | landing,spread_final |
| vd2-a2-small | 3488 | down | 301 | 0.075 | 375 | 0 | 6613 | [35.0, -28.0, 2.0] | spread_final |
| vd2-b2-panel | 3489 | up | 400 | 0.037 | 149 | 0 | 1052 | [-17.0, -7.0, 2.0] | spread_final |
| vd2-b2-panel | 3489 | down | 300 | 0.061 | 944 | 0 | vacuous | [-17.0, -11.0, -1.0] | PASS |
| vd2-b2-chi | 3490 | up | 80 | 0.045 | 298 | 0 | vacuous | [-2.0, -23.0, -18.0] | PASS |
| vd2-b2-chi | 3490 | down | 301 | 0.092 | 435 | 0 | vacuous | [-89.0, -16.0, 14.0] | PASS |
| vd2-b2-small | 3491 | up | 297 | 0.037 | 231 | 0 | 2303 | [25.0, 7.0, 3.0] | spread_final |
| vd2-b2-small | 3491 | down | 300 | 0.091 | 390 | 0 | 2700 | [23.0, 4.0, 1.0] | spread_final |
| vd2-a3-panel | 3492 | up | 401 | 0.029 | 136 | 0 | 1747 | [3.0, 12.0, 3.0] | spread_final |
| vd2-a3-panel | 3492 | down | 301 | 0.031 | 275 | 0 | vacuous | [6.0, 40.0, 3.0] | landing |
| vd2-a3-chi | 3493 | up | 276 | 0.025 | 261 | 0 | vacuous | [20.0, -23.0, -18.0] | PASS |
| vd2-a3-chi | 3493 | down | 301 | 0.062 | 512 | 0 | vacuous | [-89.0, 20.0, 17.0] | PASS |
| vd2-a3-small | 3494 | up | 295 | 0.024 | 187 | 0 | 5307 | [15.0, -28.0, 6.0] | spread_final |
| vd2-a3-small | 3494 | down | 301 | 0.085 | 407 | 0 | 5908 | [23.0, -63.0, 1.0] | landing,spread_final |
| vd2-b3-panel | 3495 | up | 396 | 0.034 | 126 | 0 | 1547 | [8.0, -10.0, 3.0] | spread_final |
| vd2-b3-panel | 3495 | down | 301 | 0.033 | 367 | 0 | vacuous | [-9.0, 6.0, 1.0] | PASS |
| vd2-b3-chi | 3496 | up | 279 | 0.048 | 276 | 0 | vacuous | [-11.0, -23.0, -19.0] | PASS |
| vd2-b3-chi | 3496 | down | 301 | 0.051 | 365 | 0 | vacuous | [-89.0, -15.0, 15.0] | PASS |
| vd2-b3-small | 3497 | up | 297 | 0.037 | 234 | 0 | 2103 | [23.0, 1.0, 5.0] | spread_final |
| vd2-b3-small | 3497 | down | 300 | 0.089 | 386 | 0 | 2904 | [27.0, 6.0, 1.0] | spread_final |
