# H 接近錨點末段速度（happ）＋ Gate known-bad 常值出口：測量報告（2026-12-16）

## 結論先行

1. **Gate 修復成立，板上實證。** known-bad 常值出口（spec §46：reason=1 拒收、duty=0、常值 ±2、|raw−last_good|≤D0 持續 10 tick 重錨）TDD 紅→綠、全量 host 457 OK、燒錄後冒煙落點 1672 靜止無 FAULT；ABAB 中 b04b-panel down 腿 V 真實落入 1671±10 區觸發 `GLITCH KBRESYNC V tick=1633437 from=1801 to=1676`，整腿完成無 N_FAULT——正是 b01a-panel 作廢輪（TF3038）的同型落點，修復前必整機 fault。出口保留為默認行為（故障修復，非劑量）。
2. **happ=1 主判大幅改善，但保護失敗，不採納。** 末段 spd500 中位 204→520 counts/s（×2.55）、最後 500 耗時 2308→904 ms、入錨誤差中位 +2439→+582 ms、panel+Small spread_final 中位 3004→500 ms；但 err_h 超 ±30 容差 10/24 腿（A 臂 0/24）、最大 −101 觸 kill（err_h 過沖 >100，b04b-small up），B 臂按 §45.2 kill 停臂，ABAB 於 4/8 批終止。按 AGENTS §12 安全門（落點容差）惡化即不採納：**happ 默認保持 0**（固件默認本為 0，runtime 已歸 0 讀回），Step 2 happ=2 按預註冊過沖系統性不跑。cap 抬升方向有效、劑量過強且 cut/coast 未配合重標定——下一步建議另行立項中間劑量（如 low16–17/k0.022）或 happ=1＋H cut coast/bias 重標定，先預註冊再 ABAB。
3. 板中性 517/926/200 輸出 0 不關機，happ=0、segplan=1 讀回確認；TF 未全量拉取。結論限 47.25–47.31 V 空載、pct50。

## 1. Gate known-bad 常值出口（spec §46，commit 10c3f71 預註冊、5819167 實施）

### 1.1 機制回顧

b01a-panel（TF3038，固件 13b54d81）down 腿 V 滑行落點入 1671±10：last_good=1802，genuine 1672/1671（POLL raw 4151/4150 genuine 形式幀）跳變 130/131 本可過 slew 門，卻被 known-bad 規則（|raw−1671|≤10 且 |last_good−1671|>100）逐 tick 拒收；candidate resync 要求移動步進，常值無出口，age 15 tick N_FAULT；stop:1 清 fault 不重置 last_good，約 1.4 s 再 fault。15:31 seg 小步 V 1671→2184 跟隨驗證證實編碼器正常。歷史垃圾幀 [01 03 04 10 9A 10 36 53 0A] 由 M1（Encoder.c raw>65535 拒收、不寫 Value、不打 POLL）擋在 gate 之外，M3 slew 門對 genuine 跳變放行；本修復不動 Encoder.c，M1/M3 分工不變。

### 1.2 設計

僅 gl_update reason=1（known-bad，V 專屬）路徑：duty_prev=0、raw 常值（|raw−run 首值|≤2）、|raw−last_good|≤D0（100 ms tick D0=580，固定界）三條件同時成立計入 run，達 GL_KB_CONST_N=10 tick（約 1.0 s，<N_FAULT 15、>INIT 5）重錨 prev_good=last_good=raw、age=0、打印 `GLITCH KBRESYNC V tick=… from=… to=…`；重錨判定在 N_FAULT latch 之前。gl_clear_fault 同步清 run：清後 duty=0 常值 10 tick 重錨不再 fault，duty≠0 仍 15 tick 再 fault。Host 鏡像 tools/replay_gated.py Gate 同步同邏輯，check_c_gate 解析跳過 KBRESYNC 行。

不削弱防護論證：①已知垃圾幀恆由 M1 擋在 Value 之外，出口見不到它；②短 burst（<10 tick）逐 tick 拒收不變；③運動中（duty≠0）常值 1671 拒收→N_FAULT 不變；④遠跳（>D0=580）不重錨、照 fault，假重錨誤差有界 ≤580；⑤重錨窗 duty=0 無向錯誤位置驅動，假重錨後 genuine 遠值回歸 slew 拒收→fault（fail-safe），段首 start-jump 門另擋；⑥重錨後 rule 6 frozen-under-duty 保留，卡死 1671 的編碼器一命令運動即再拒收→N_FAULT。殘餘風險：in-range genuine 形式常值 1671±10 持續 ≥1 s、duty=0 且 ≤D0 者與 genuine 靜止軸不可區分（INIT 5 樣本已同此錨定，本出口更嚴），接受此有界風險。

**實施前修訂明示**：預註冊初版 slew 可信界寫 allowance（隨 age 增長、上限 2·D0），TDD 邊界測試捉到 diff=729 的遠跳靠 age 增長在第 12 tick 重錨——持續本身製造空間可信度，且 D0 實值 580 非初版誤寫 352.5。遂收緊為固定 |diff|≤D0 並修訂 spec §46.2（隨實施 commit 入庫），保護型測試全過後才燒錄。

### 1.3 TDD 與冒煙

tools/test_gate_known_bad_resync.py 合成序列同時驅動 C gate block（host 編譯抽取）與 Python 鏡像逐 tick 對照（gated/accepted/age/fault）：先紅 3（真落點 1671 靜止、clear 後靜止、源碼契約；垃圾遠跳/短 burst/運動中/H 穿越保護型先過）→ 修訂界後綠 11/11（加 within-D0 重錨、滑行沉降重錨）；全量 host **457 OK**（此前 446＋新 11），replay_gated 既有斷言零改動。

固件 **2b69faba56818dc424b74e2ca16c621b099e3321d9dff42a052e5fd40545831a**（129336 B，Arm GNU 13.2.1，Debug/ make all＋手動 objcopy；回滾 bin 13b54d81 保留）。Geek SWD 燒錄（flash_begin 預分配＋flash_file，stage=done），pid:1 讀回 segplan=1、happ=0、kp_v=0.0028/ki_v=0.0074、mask=3 及全部採納默認。冒煙 gate-smoke1：seg V 2184→1671（H/T 保持 5249/216，30%）落點 **1672**、靜止 3.5 s 輸出 0 無 FAULT，其後 seg→2200 落點 2173 離區跟隨正常；入區為漸進型（1734→1693→1672，last_good 已在 100 內）未觸發 KBRESYNC，如實記錄——出口主證據為合成測試，板上觸發證據見下 ABAB b04b-panel。

## 2. happ ABAB（spec §45.2/§46.3）

方法：8 批交替 A happ:0／B happ:1（4/臂）計劃，實際跑 **4 批**（b01a/b02b/b03a/b04b，每批 panel/Chi/Siu/Moon/revchi/Small 各一輪 50/50 整軌 repeat，作廢輪 b01a-panel 重跑起），B 臂 kill 後終止（偏差明示，見 §4）。共同配置純開機默認 segplan=1，逐輪 happ 命令回顯＋pid:1 讀回；segment-per-test 每輪 TF log.rotate（TF3054–3079，逐腿表列段號）；中繼計分 §44 新口徑主判＋舊口徑並列（host panel_score 權威，板端 SCORE 交叉 mismatch=0 全輪）；BM 運動缺口 >200 ms／缺 SCORE 作廢重跑（實際全輪 valid、SCORE=2、運動缺口 0）；BMS 47.25–47.31 V 空載（逐批記錄，部分輪 BMS 週期行未落入捕獲窗，legs.csv 該輪標未測，批次電壓以同批他輪為準）。固件 2b69faba（happ 默認 0、gate 出口含），A/B 同固件 runtime 切換。

### 2.1 主判（末段接近速度，合併全軌跡末段 n=24/臂）

| 指標 | A happ0 中位 | B happ1 中位 | 預註冊門 | 判定 |
|---|---:|---:|---|---|
| 末段 spd_500_30 (counts/s) | 204 | 520（×2.55） | B≥A×1.5 | 過 |
| 最後 500 耗時 (ms) | 2308 | 904（×0.39） | B≤A×0.7 | 過 |
| 入錨誤差 arr_err (ms) | +2439 | +582（改善 1857） | 改善 ≥800 | 過 |
| panel+Small spread_final 中位 (ms, n=6/臂) | 3004 | 500 | B<A（500 門不放寬） | 方向過，中位恰達 500 門 |
| 末段 duty 中位 rem500–200/200–100/100–30 | 18.1/15.4/15.0 | 29.3/24.1/0（cut 提前） | 記錄 | cap 曲線按設計抬升 |

逐軌跡 spd500 中位 A→B：panel 199→470、Chi 204→594、Siu 215→522、Moon 214→550、revchi 235→521、Small 671→140（Small 末段 dH=1500，B 過沖穿越 ±30 帶後回爬，首入帶口徑 spd 失真，arr_err 中位 878→1010 同因；Small 主改善在 spread_final 2904/3304/3104/3205→292/701/296/299）。panel up spread_final A 1953/1396→B 1254/1653。A 臂數字與 §45 離線基線（spd500 204、末 500 耗時 2308、入錨晚 +2459）吻合，量測鏈一致。

### 2.2 保護判據

| 判據 | A | B | 判定 |
|---|---|---|---|
| err_h 超 ±30 | 0/24，max\|err_h\|=29 | **10/24，max 101**（panel下+36、Chi下+54、Siu下+32、Moon下+38/+36、revchi上+88、Small −66/−74/−101/−74） | **失敗（系統性過沖）** |
| kill err_h>100 | 無 | b04b-small up −101 | **觸發，停 B 臂** |
| panel 下 errV | −108/−109 | −107/**−202**（中位惡化 46>30） | 失敗（單腿，見下） |
| V 平滑 delay_rev≤500/pause_rev=0/CV≤0.15/jerk≤950 | delay max 518（b01a-panel up，既有型）/pause 0/CV max 0.115/jerk max 829 | delay max 389/pause 0/CV max 0.132/jerk max 737 | B 非劣（A 一腿 delay 超門為背景型） |
| anch_dev_h≤90/t≤60、hold_h≤30/t≤25 | max 86.5/46.5、24.5/21.5 | max 77/47、24.5/**26**（b02b-moon up hold_t） | hold_t 一腿微超，其餘非劣 |
| 保持段 H duty 正負交替 | 逐腿 0 | 逐腿 0 | 過（無抖動復發） |
| 停後無反向／FAULT | 無 | 無（WARN H overshoot 多次，屬過沖記錄） | 過 |
| 新口徑 PASS | 16/24 | 10/24 | B 落點門拖累 |
| 舊口徑 PASS | 0/24 | 0/24 | 雙口徑並列（保持語義下舊 spread/delay 結構性 FAIL，§44） |

panel 下 errV −202 腿（b04b-panel，TF3073）即 KBRESYNC 觸發腿：V 滑行停在 1676（目標 1878），gate 重錨後 H 續行完成整腿。happ 只改 H cap，V 落點短停與 H 末段加速的耦合未證實（n=1，A 臂同型 −108/−109、§44 已知缺陷中位 −214）；如實列保護失敗一項，不歸因 happ 劑量本身。err_h 過沖機制與預註冊風險一致：cap 抬升令入 cut 區速度約 ×2.5，cut rem 隨 v 線性放大但 coast 模型（H+ 0.12 s/bias 12、H− 0.05 s/bias 5）按舊速標定，滑行距離超出模型 → 過沖 30–100 counts，Small 末段短（dH=1500）最重。

### 2.3 逐腿表（48 腿全查，relay 口徑，最後入帶主口徑）

| 輪次 | TF | 腿 | delay_rev | CV | jerk | pause_rev | spread_final | anch H/T | hold H/T | err V/H/T | spd500 | arr_err | 新判 | 舊判 |
|---|---:|---|---:|---:|---:|---:|---:|---|---|---|---:|---:|---|---|
| b01a-panel | 3054 | up | 518 | 0.018 | 124 | 0 | 1953 | 0.0/6.0 | 0.0/6.0 | -4/-1/5 | 199 | 2714 | FAIL | FAIL |
| b01a-panel | 3054 | down | 383 | 0.033 | 344 | 0 | — | 0.0/8.0 | 0.0/8.0 | -108/13/0 | 213 | 2273 | FAIL | FAIL |
| b01a-chi | 3055 | up | 377 | 0.025 | 262 | 0 | — | 24.5/34.5 | 23.0/17.0 | -5/-23/-19 | — | — | PASS | FAIL |
| b01a-chi | 3055 | down | 387 | 0.033 | 208 | 0 | — | 24.5/42.5 | 24.5/17.0 | -89/29/14 | 204 | 2312 | PASS | FAIL |
| b01a-siu | 3057 | up | 267 | 0.057 | 556 | 0 | — | 24.5/17.5 | 6.5/18.0 | 9/-1/-19 | — | — | PASS | FAIL |
| b01a-siu | 3057 | down | 287 | 0.016 | 312 | 0 | — | 3.5/25.0 | 3.5/17.0 | -59/11/14 | 195 | 2609 | PASS | FAIL |
| b01a-moon | 3058 | up | 184 | 0.115 | 625 | 0 | — | 69.0/22.5 | 2.5/21.0 | 15/-4/-18 | — | — | PASS | FAIL |
| b01a-moon | 3058 | down | 386 | 0.019 | 214 | 0 | — | 3.5/34.0 | 3.5/17.0 | -41/12/16 | 223 | 2465 | PASS | FAIL |
| b01a-revchi | 3059 | up | 387 | 0.030 | 190 | 0 | — | 3.5/46.5 | 3.5/1.0 | -89/1/17 | 246 | 2131 | PASS | FAIL |
| b01a-revchi | 3059 | down | 76 | 0.057 | 394 | 0 | — | 24.5/33.5 | 23.0/15.0 | -7/-23/-17 | — | — | PASS | FAIL |
| b01a-small | 3060 | up | 370 | 0.023 | 156 | 0 | 2904 | 14.0/18.0 | —/— | 31/-7/7 | 162 | 3958 | FAIL | FAIL |
| b01a-small | 3060 | down | 275 | 0.095 | 626 | 0 | 3304 | 17.0/17.0 | —/— | 12/-23/0 | 1175 | -2006 | FAIL | FAIL |
| b02b-panel | 3061 | up | 369 | 0.023 | 242 | 0 | 1254 | 0.0/7.0 | 0.0/7.0 | -1/-6/5 | 469 | 794 | FAIL | FAIL |
| b02b-panel | 3061 | down | 283 | 0.027 | 222 | 0 | — | 0.0/8.0 | 0.0/8.0 | -107/36/4 | 662 | 478 | FAIL | FAIL |
| b02b-chi | 3062 | up | 376 | 0.036 | 279 | 0 | — | 24.5/35.0 | 23.0/18.0 | 44/-23/-20 | — | — | PASS | FAIL |
| b02b-chi | 3062 | down | 387 | 0.064 | 499 | 0 | — | 24.5/46.0 | 24.5/18.0 | -89/54/15 | 666 | 410 | FAIL | FAIL |
| b02b-siu | 3063 | up | 167 | 0.061 | 666 | 0 | — | 76.0/13.5 | 10.0/16.0 | 45/-9/-17 | — | — | PASS | FAIL |
| b02b-siu | 3063 | down | 389 | 0.034 | 737 | 0 | — | 11.5/25.5 | 11.5/16.0 | -46/32/14 | — | — | FAIL | FAIL |
| b02b-moon | 3064 | up | 83 | 0.132 | 486 | 0 | — | 10.0/22.0 | 8.5/26.0 | -35/-9/-20 | — | — | FAIL | FAIL |
| b02b-moon | 3064 | down | 387 | 0.014 | 204 | 0 | — | 9.5/34.5 | 9.5/18.0 | -44/38/14 | 516 | 560 | FAIL | FAIL |
| b02b-revchi | 3065 | up | 387 | 0.065 | 487 | 0 | — | 23.5/45.5 | 23.5/0.0 | -89/29/16 | 522 | 606 | PASS | FAIL |
| b02b-revchi | 3065 | down | 76 | 0.036 | 295 | 0 | — | 31.5/36.0 | 23.0/16.0 | -7/-23/-17 | — | — | PASS | FAIL |
| b02b-small | 3066 | up | 370 | 0.036 | 466 | 0 | 292 | 29.0/21.0 | —/— | -9/-66/3 | 129 | 1158 | FAIL | FAIL |
| b02b-small | 3066 | down | 275 | 0.067 | 433 | 0 | 701 | 4.0/16.0 | —/— | 28/-74/1 | 140 | 1010 | FAIL | FAIL |
| b03a-panel | 3067 | up | 268 | 0.049 | 742 | 0 | 1396 | 0.0/11.0 | 0.0/7.0 | -18/1/2 | 199 | 2862 | FAIL | FAIL |
| b03a-panel | 3067 | down | 282 | 0.064 | 829 | 0 | — | 0.0/5.0 | 0.0/5.0 | -109/14/4 | 187 | 2672 | FAIL | FAIL |
| b03a-chi | 3068 | up | 377 | 0.039 | 353 | 0 | — | 24.5/35.5 | 23.0/16.0 | 2/-23/-17 | — | — | PASS | FAIL |
| b03a-chi | 3068 | down | 387 | 0.033 | 214 | 0 | — | 24.5/45.0 | 24.5/16.0 | -89/23/17 | 204 | 2412 | PASS | FAIL |
| b03a-siu | 3069 | up | 66 | 0.053 | 692 | 0 | — | 86.5/15.5 | 2.0/18.0 | 4/1/-19 | — | — | PASS | FAIL |
| b03a-siu | 3069 | down | 286 | 0.016 | 310 | 0 | — | 0.5/24.5 | 0.5/18.0 | -47/-2/16 | 234 | 2307 | PASS | FAIL |
| b03a-moon | 3070 | up | 84 | 0.109 | 630 | 0 | — | 55.0/22.5 | 2.5/21.5 | -9/-4/-18 | — | — | PASS | FAIL |
| b03a-moon | 3070 | down | 387 | 0.014 | 207 | 0 | — | 3.5/34.0 | 3.5/16.0 | -44/4/17 | 204 | 2465 | PASS | FAIL |
| b03a-revchi | 3071 | up | 387 | 0.033 | 211 | 0 | — | 15.5/45.5 | 15.5/8.0 | -89/6/17 | 223 | 2320 | PASS | FAIL |
| b03a-revchi | 3071 | down | 76 | 0.058 | 349 | 0 | — | 24.5/36.5 | 23.0/18.0 | -19/-23/-20 | — | — | PASS | FAIL |
| b03a-small | 3072 | up | 369 | 0.025 | 190 | 0 | 3104 | 19.0/16.0 | —/— | -19/-3/6 | 167 | 3757 | FAIL | FAIL |
| b03a-small | 3072 | down | 376 | 0.086 | 426 | 0 | 3205 | 47.0/21.0 | —/— | 13/-5/7 | 1190 | -2002 | FAIL | FAIL |
| b04b-panel | 3073 | up | 268 | 0.022 | 234 | 0 | 1653 | 0.0/8.0 | 0.0/6.0 | 37/5/3 | 470 | 693 | FAIL | FAIL |
| b04b-panel | 3073 | down | 282 | 0.029 | 292 | 0 | — | 0.0/6.0 | 0.0/6.0 | -202/23/4 | 427 | 657 | FAIL | FAIL |
| b04b-chi | 3074 | up | 276 | 0.038 | 360 | 0 | — | 24.5/32.5 | 23.0/17.0 | 46/-23/-18 | — | — | PASS | FAIL |
| b04b-chi | 3074 | down | 286 | 0.092 | 429 | 0 | — | 24.5/47.0 | 24.5/17.0 | -89/29/15 | 521 | 604 | PASS | FAIL |
| b04b-siu | 3075 | up | 71 | 0.070 | 553 | 0 | — | 17.0/15.0 | 1.0/19.0 | 3/1/-20 | — | — | PASS | FAIL |
| b04b-siu | 3075 | down | 285 | 0.016 | 302 | 0 | — | 0.5/23.5 | 0.5/18.0 | -46/26/14 | 522 | 500 | PASS | FAIL |
| b04b-moon | 3076 | up | 83 | 0.121 | 517 | 0 | — | 77.0/23.0 | 10.5/18.0 | -28/-10/-19 | — | — | PASS | FAIL |
| b04b-moon | 3076 | down | 286 | 0.020 | 224 | 0 | — | 11.5/34.5 | 11.5/17.0 | -63/36/14 | 583 | 452 | FAIL | FAIL |
| b04b-revchi | 3078 | up | 287 | 0.092 | 403 | 0 | — | 24.5/46.0 | 24.5/6.0 | -89/88/16 | 519 | 410 | FAIL | FAIL |
| b04b-revchi | 3078 | down | 176 | 0.057 | 326 | 0 | — | 18.0/39.0 | 23.0/18.0 | -1/-23/-20 | — | — | PASS | FAIL |
| b04b-small | 3079 | up | 372 | 0.023 | 173 | 0 | 296 | 7.0/23.0 | —/— | 45/-101/1 | — | — | FAIL | FAIL |
| b04b-small | 3079 | down | 376 | 0.073 | 562 | 0 | 299 | 9.0/22.0 | —/— | 17/-74/0 | 1175 | -1967 | FAIL | FAIL |

註：spread_final「—」為末段單 traveled 軸 vacuous（§44，靠錨點欄＋落點判）；spd500/arr_err 為末段 H 首入 ±30 帶口徑（offline.py 同法）；err 為停穩落點誤差（pos−tgt 鉗制有效口徑）。

## 3. 判定與收尾狀態

- **happ=1 不採納**（§12：主判全過但落點安全門系統性惡化＋kill 觸發）。happ 默認保持 0，runtime 已發 happ:0 並 pid 讀回 happ=0、segplan=1；固件 2b69faba 留板（gate 出口＋happ runtime 工具，默認行為等同修復前＋gate 出口）。不還原 13b54d81——gate 出口屬故障修復，不隨 happ 不採納回滾（§46.3 寫死）。
- Step 2 happ=2 不跑（§45.2：B err_h 過沖系統性）。純默認複核不跑（採納才複核；A 臂 24 腿即 happ0 純默認行為證據）。
- 板中性 517/926/200 輸出 0 不關機（嚴禁 pwr: 未發）；TF 當前段 3079 後未 rotate，TF 未全量拉取（先問用戶規則）。
- legs.csv 追加 48 腿來源 h-approach（1932→1980，kill 腿標 kill_flag）。
- 下一步建議（待用戶拍板，未自動啟動）：①中間劑量 happ 檔（如 low16/k0.022/floor16/zone1100，預測 spd500 約 350、過沖約減半）預註冊 ABAB；或 ②happ=1＋H cut coast/bias 按新入速重標定（離線先算 cut rem–滑行散布）後 ABAB。兩者皆須先預註冊，kill/保護門不變。

## 4. 偏差與未證實明示

- ABAB 計劃 8 批，實際 4 批（48/96 腿）因 B 臂 kill（err_h −101>100）按 §45.2 停臂終止；判定證據已足（保護失敗系統性 10/24），續跑 A 批不改變判定。
- 作廢輪兩輪：b01a-siu 首跑（TF3056）服務重啟捕獲截斷（bridge /etc 被清、由 canonical copy 恢復 3333/3335、relay session 重開，token 不入報告；板自行完成 up 腿靜止）重跑 TF3057 有效，作廢捕獲 captures/b01a-siu-void-restart.log 保留；b04b-revchi 首跑（TF3077）relay 延遲約 3 s 令 wpclear 回顯丟失、舊 Moon waypoint 未清致 8 waypoint 污染軌跡，作廢重跑 TF3078 有效，作廢捕獲 captures/b04b-revchi-void-wpclear.log 保留。§45 首輪作廢 b01a-panel（TF3038，N_FAULT）證據改名 b01a-panel-void.* 保留，本輪 b01a-panel 為重跑。
- BMS 部分輪（b01a-panel/small、b02b-chi/siu、b03a-moon/revchi、b04b-panel）週期行未落入捕獲窗，該輪 legs.csv 電壓標未測；批次電壓以同批他輪 47.25–47.31 V 為準。b02b-panel 一行 BMS 電流 654.92A 為讀數毛刺，電壓 47.30 V 正常，legs.csv 電流標未測。
- 抽查/全查：48 腿 hostscore/逐腿表全查（panel_score 全量解析、SCORE 交叉 mismatch=0）；happ 末段指標全查（happ_metrics.py）；KBRESYNC 上下文、作廢輪成因抽查原始捕獲行。TF log 未拉取（relay 口徑 §10，final test 才以 TF 為準），TF 段號逐輪記錄備查。
- 未證實：gate 出口對帶載/電壓回落/pct30/100 的落點入區型（合成測試＋47.3 V 空載 pct50 實證為限）；happ 中間劑量過沖預測（未測）；panel 下 errV −202 與 happ 耦合（n=1，未歸因）。
- 報告檔名按 §46.3/任務定為 2026-12-16-h-approach-cap.md（§45.2 原寫 h-approach-speed.md，§46 修訂時改 cap，本報告從 §46）。

## 5. 證據索引

- 預註冊 spec §46/plan §42 commit 10c3f71；實施 commit 5819167（gate＋TDD＋鏡像）；固件 SHA256 2b69faba56818dc424b74e2ca16c621b099e3321d9dff42a052e5fd40545831a（129336 B），回滾 13b54d81b7984a0a21eb2d80cf3f28f1b5c4776c37b0675953a7f716df240908。
- 捕獲 hidden_files/h-approach-2026-12-16/captures/（b01a–b04b 逐輪 .log/.jsonl、gate-smoke1.log、happ-restore0.log、作廢輪 void 檔）；逐輪 *-result/-hostscore/-summary.json；分析 happ_metrics.py/abab-rounds.json/leg-table.md；progress.md 全程記錄。
- TF 段：b01a 3054–3060（siu 重跑 3057，作廢 3056）、b02b 3061–3066、b03a 3067–3072、b04b 3073–3079（revchi 重跑 3078，作廢 3077）。
