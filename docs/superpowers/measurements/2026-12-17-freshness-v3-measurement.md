# Freshness v3 量測報告（spec §55 重新預註冊）

日期：2026-12-17（HKT）。負載 30 kg、掛點/姿態未記錄、最高 80 kg 未測。速度 50/50，pid 默認 segplan=1 happ=0 hfloor=24。電壓實測 46.70–46.78 V（BMS 行，UNTRUSTED_NO_CRC）。第 0 步核實 PASS：Geek homelink-6dec20 在線、relay session epoch 388 重開（bridge 重啟讀新 token 檔、單 bridge 3333/3335）、靜止 531/990/206 輸出 0、pid 默認無漂移、46.78 V、無 FAULT/WARN、TF 段 3310 運行中。

## 結論：不採納（嚴格按 §55.5 預註冊判定），板已回滾 a4784c2e，未入第 2 項

- A 基線 SHA256 `a4784c2e310ea0e1d530b174de5eac7ab416059121d7abd0523648cfb5397f2d`（125280 B）；B 候選 SHA256 `36ff76044a618101b4a893d1a3f633a9ab262e5433d113709903a4b792d4fc2a`（129816 B，距 setting 頁 offset 130048 餘量 232 B）。每次燒錄前 `tools/check_bin_ceiling.py` 硬檢查 OK（B 129816<130048、A 125280<130048），無覆寫 setting 頁；每次燒後靜止位在帶內、輸出 0、pid 默認無漂移先跑運動。
- 不採納理由（非劣界超界 5 項，A 界喺 A 九輪齊後鎖定、B1/B2 原始數字跑動中已見明示）：
  1. Panel T 軸 frame interval p95 桶上界 B 三輪均 200 ms，超 A 鎖定界 185 ms（A 三輪桶上界均 175、精確 p95 173.2/173.3/173.4 ms）。B-off panel T 桶上界同為 200（精確 176.9 ms），即真實 p95 只比 A 高約 4 ms 量級、跨過 175 ms 桶邊界後桶上界跳至 200，界公式餘量（max(10, 極差 0)=10）唔夠覆蓋一個桶寬（25 ms）——對稱量化仍有桶邊界效應，屬量測口徑殘餘缺陷，唔係節律惡化證據；但預註冊寫死超界即不採納，唔喺本項放寬。
  2. Reply-age V 軸 p95：b3-panel 384.8 ms 超界 304、b3-small 384.3 ms 超界 309（A panel 294/294/294、A small 298/294/299，極差細令界緊）。同型尖峰喺 A a1-chi（393）、B b2-chi（383.5，界 492 入界）、B-off boff-small（389）均出現，係雙峰系統現象（約 +90 ms 檔，疑 BMS 查詢 pause 相位），非 B 專屬；但按寫死界判定超界。
  3. 安全門新增型：b2-chi down anch_dev_h=875.5/anch_dev_t=74.0/hold_h=165.5/hold_t=81.5 FAIL，A chi 無此型。該輪 PHASE plan n=2（其餘 chi 輪 n=3，wp 四條全發出），seg_total 約 10.1 s（其餘約 12.1 s），計劃器合併段令錨點窗口徑唔同；控制代碼 B 與 A 零改動、成因未證實，唔推翻判定，列殘餘風險待查。
- 其餘入界/不惡化：tick p95/max、BM 缺口>200 全零、其餘 frame/age 全部入界；B jerk 全腿 ≤730（最差 b1-panel down 730），無 jerk 超門、§54.1.2 歸因未動用；A a2-small up jerk 1627/CV 0.141 係 A 基線 FAIL 型；landing/spread_final 已知缺陷 A/B/B-off 同型；無 FAULT，WARN A 0–2/輪、B 0–2/輪、B-off 0–1/輪；SCORE mismatch 全零、21 輪 valid 全 True、scorer 三態無假 PASS/FAIL 降級跡象（b2-chi down verdict=FAIL 明示）。
- 運動中 STOP 回歸 PASS（B 臂，TF3333）：Small up 運動中 stop:1，host 發送至首全零 BM 635 ms（含 relay 傳遞；板解析 `uart stop` 後零輸出），8 s 零復活、靜止位 1991/1441/206 不變；遲到 ver:50/lat:50/hor:-50 全被拒（manual output refused: stop contract）；合法新計劃重啟 home/stand/finish complete，final 547/992/198 輸出 0、無 FAULT。停車契約唔破壞。
- 板終態：回滾 a4784c2e 燒錄 stage=done，靜止 547/992/198、輸出 0、pid 默認 segplan=1 happ=0 hfloor=24 無漂移、30 kg 未卸、未關機（等用戶指示）。

## 實施記錄

- 預註冊 §55 commit 053efb2、實施 commit 3117c2b（fr_hist 18 桶、check_bin_ceiling 硬檢查、host 521 OK、test_replay_gated 5 項缺 fixture 明列未覆蓋）已於開工前入倉。
- 板上 A/B 交錯 3 block、每臂每軌跡 3 輪、B-off 每軌跡 1 輪（21 輪 42 腿全查 host scorer＋freshness analyzer）；每輪 TF rotate segment-per-test（TF3312–3332，STOP TF3333），TF 只 rotate 記段號、未全量拉取（按規則先問用戶），判分以 relay capture 為準，屬抽查級 TF 證據。A 界鎖定：panel frame 界 400/375/185、age 界 304/320/177；chi frame 350/335/225、age 492/279/181；small frame 335/335/210、age 309/279/181；tick p95 界 106/109/109、tick max 界 183/182/189（panel/chi/small）。
- Freshness 發現（限 30 kg/46.70–46.78 V/50-50）：B reply-age p95 V 284–385/H 162–260/T 161–162 ms；STALE 分類佔比 V/H 約 6–17% tick（cls 計數逐輪見 capture dump）；snapshot-missed 每輪每軸 62–165 幀；拒收 framing V 0–100、H 0–17、T 0–80，M1 range V 6–20；PWM V cmd→CCR 約 50.1–50.9 ms、H/T 3–4 us、LATCH count=0；電壓 FVOLT age 0–56 s、品質一律 UNTRUSTED_NO_CRC。最差腿：a2-small up jerk 1627（A 基線）；B 最差 b1-panel down jerk 730、b1-small up err_h −74。
- 證據缺口明列：b2-small capture pid 回讀行遺失（relay 掉行），同次燒錄 b2-panel/b2-chi 及燒後 probe 已核實默認無漂移；該輪 BM/SCORE 完整、valid=True。

## 第 2 項（H 末段）前置缺口

v3 不採納，freshness 證據唔自動帶入第 2 項，停低等確認。量測事實本身完整可用（reply-age/STALE/PWM 邊沿/電壓品質/拒收分型，21 輪全查），唔採納理由係量測口徑桶邊界效應＋age 雙峰尖峰超緊界＋b2-chi 計劃器 n=2 異常，唔係觀測鏈節律惡化證據（tick/BM 缺口/jerk/STOP 全過、B frame mean 與 A 同量級）。第 2 項若要入，須用戶/派工確認：或 v4 預註冊修界公式（桶寬計入餘量、age 界計入雙峰檔距）再跑 A/B，或另行預註冊授權 B 固件臨時上板量測供 H 末段設計。板現行 a4784c2e 無 FR 流。

## 未測/殘餘風險

- 80 kg、掛點/姿態、其他速度/軌跡、電壓回落（42–46 V）未測；電氣停止未量引腳（PWM 邊沿只係 CCR 軟件寫零）；UART 硬件到達時刻未取得（handler accept proxy）；E-stop 物理按鍵、panel opcode2/6、自動鎖腳 IR、FAULT→faultack→RUN 真機未測。
- b2-chi plan n=2 合併段成因未查（狀態依賴計劃器行為，A/B 控制代碼相同）；boff-chi up reverse FAIL 一腿（B-off，非 B 臂）；a1-panel frame p95 精確值 299.5/296.0 ms 異常高（其餘 panel A 177–203），令 panel V/H frame 界放寬至 400/375，成因未查。
- 候選 bin 距 setting 頁僅 232 B；jerk 歸因規則今次未被觸發，實戰有效性仍未驗證。

## 逐腿表（host scorer REV 口徑）
| 輪次 | TF | 腿 | delay_rev ms | CV | jerk | pause | spread_final ms | err V/H/T | REV |
|---|---|---|---|---|---|---|---|---|---|
| a1-panel | 3312 | up | 401 | 0.029 | 235 | 0 | 1847 | [-39.0, 24.0, 2.0] | FAIL:spread_final | verdict=FAIL |
| a1-panel | 3312 | down | 300 | 0.029 | 335 | 0 | vacuous | [-52.0, 37.0, 0.0] | FAIL:landing | verdict=FAIL |
| b1-panel | 3315 | up | 401 | 0.029 | 116 | 0 | 1748 | [-16.0, 16.0, 2.0] | FAIL:spread_final | verdict=FAIL |
| b1-panel | 3315 | down | 301 | 0.06 | 730 | 0 | vacuous | [-46.0, 19.0, -1.0] | PASS | verdict=PASS |
| a1-chi | 3313 | up | 279 | 0.04 | 247 | 0 | vacuous | [14.0, -23.0, -19.0] | PASS | verdict=PASS |
| a1-chi | 3313 | down | 300 | 0.051 | 369 | 0 | vacuous | [-87.0, 17.0, 14.0] | PASS | verdict=PASS |
| b1-chi | 3316 | up | 280 | 0.047 | 249 | 0 | vacuous | [-6.0, -23.0, -20.0] | PASS | verdict=PASS |
| b1-chi | 3316 | down | 300 | 0.051 | 355 | 0 | vacuous | [-89.0, 29.0, 15.0] | PASS | verdict=PASS |
| a1-small | 3314 | up | 300 | 0.027 | 173 | 0 | 6008 | [-22.0, -53.0, 1.0] | FAIL:landing,spread_final | verdict=FAIL |
| a1-small | 3314 | down | 300 | 0.069 | 359 | 0 | 6810 | [13.0, 1.0, 2.0] | FAIL:spread_final | verdict=FAIL |
| b1-small | 3317 | up | 301 | 0.024 | 200 | 0 | 4906 | [10.0, -74.0, 5.0] | FAIL:landing,spread_final | verdict=FAIL |
| b1-small | 3317 | down | 301 | 0.091 | 385 | 0 | 6508 | [33.0, -8.0, 3.0] | FAIL:spread_final | verdict=FAIL |
| a2-panel | 3318 | up | 395 | 0.029 | 126 | 0 | 1552 | [-31.0, 13.0, 2.0] | FAIL:spread_final | verdict=FAIL |
| a2-panel | 3318 | down | 300 | 0.029 | 350 | 0 | vacuous | [-67.0, 24.0, 0.0] | PASS | verdict=PASS |
| b2-panel | 3321 | up | 400 | 0.029 | 126 | 0 | 1748 | [-19.0, -9.0, 2.0] | FAIL:spread_final | verdict=FAIL |
| b2-panel | 3321 | down | 300 | 0.029 | 329 | 0 | vacuous | [-53.0, 2.0, -1.0] | PASS | verdict=PASS |
| a2-chi | 3319 | up | 279 | 0.04 | 236 | 0 | vacuous | [3.0, -23.0, -19.0] | PASS | verdict=PASS |
| a2-chi | 3319 | down | 301 | 0.065 | 537 | 0 | vacuous | [-89.0, 19.0, 15.0] | PASS | verdict=PASS |
| b2-chi | 3322 | up | 280 | 0.024 | 70 | 0 | vacuous | [-21.0, -23.0, -3.0] | PASS | verdict=PASS |
| b2-chi | 3322 | down | 300 | 0.035 | 217 | 0 | vacuous | [-89.0, 20.0, 16.0] | FAIL:anch_dev_h,anch_dev_t,hold_h,hold_t | verdict=FAIL |
| a2-small | 3320 | up | 300 | 0.141 | 1627 | 0 | 5807 | [-15.0, -54.0, 6.0] | FAIL:jerk,landing,spread_final | verdict=FAIL |
| a2-small | 3320 | down | 300 | 0.069 | 368 | 0 | 5908 | [13.0, 2.0, 0.0] | FAIL:spread_final | verdict=FAIL |
| b2-small | 3323 | up | 300 | 0.048 | 490 | 0 | 5106 | [-18.0, 1.0, 7.0] | FAIL:spread_final | verdict=FAIL |
| b2-small | 3323 | down | 301 | 0.083 | 600 | 0 | 5207 | [4.0, -3.0, 3.0] | FAIL:spread_final | verdict=FAIL |
| a3-panel | 3324 | up | 400 | 0.03 | 131 | 0 | 1552 | [18.0, 10.0, 1.0] | FAIL:spread_final | verdict=FAIL |
| a3-panel | 3324 | down | 301 | 0.027 | 330 | 0 | vacuous | [-43.0, 8.0, -2.0] | PASS | verdict=PASS |
| b3-panel | 3327 | up | 401 | 0.031 | 238 | 0 | 1857 | [-26.0, 1.0, 2.0] | FAIL:spread_final | verdict=FAIL |
| b3-panel | 3327 | down | 300 | 0.027 | 239 | 0 | vacuous | [-36.0, 14.0, 2.0] | PASS | verdict=PASS |
| a3-chi | 3325 | up | 277 | 0.034 | 176 | 0 | vacuous | [-10.0, -23.0, -17.0] | PASS | verdict=PASS |
| a3-chi | 3325 | down | 301 | 0.05 | 346 | 0 | vacuous | [-89.0, 36.0, 14.0] | FAIL:landing | verdict=FAIL |
| b3-chi | 3328 | up | 80 | 0.048 | 141 | 0 | vacuous | [-19.0, -23.0, -19.0] | PASS | verdict=PASS |
| b3-chi | 3328 | down | 300 | 0.055 | 366 | 0 | vacuous | [-89.0, 25.0, 12.0] | PASS | verdict=PASS |
| a3-small | 3326 | up | 310 | 0.029 | 180 | 0 | 6608 | [-31.0, 1.0, 7.0] | FAIL:spread_final | verdict=FAIL |
| a3-small | 3326 | down | 301 | 0.091 | 409 | 0 | 5006 | [-8.0, 1.0, 9.0] | FAIL:spread_final | verdict=FAIL |
| b3-small | 3329 | up | 300 | 0.022 | 188 | 0 | 6008 | [5.0, -6.0, 2.0] | FAIL:spread_final | verdict=FAIL |
| b3-small | 3329 | down | 300 | 0.096 | 397 | 0 | 5307 | [10.0, 2.0, 0.0] | FAIL:spread_final | verdict=FAIL |
| boff-panel | 3330 | up | 400 | 0.03 | 132 | 0 | 1652 | [8.0, 10.0, 3.0] | FAIL:spread_final | verdict=FAIL |
| boff-panel | 3330 | down | 301 | 0.03 | 350 | 0 | vacuous | [-46.0, 17.0, 0.0] | PASS | verdict=PASS |
| boff-chi | 3331 | up | 276 | 0.038 | 224 | 0 | vacuous | [-6.0, -23.0, -20.0] | FAIL:reverse | verdict=FAIL |
| boff-chi | 3331 | down | 301 | 0.056 | 346 | 0 | vacuous | [-89.0, 14.0, 16.0] | PASS | verdict=PASS |
| boff-small | 3332 | up | 300 | 0.037 | 218 | 0 | 5607 | [-20.0, -2.0, 4.0] | FAIL:spread_final | verdict=FAIL |
| boff-small | 3332 | down | 300 | 0.091 | 406 | 0 | 5103 | [37.0, -2.0, 1.0] | FAIL:spread_final | verdict=FAIL |

## 逐輪 freshness 表（age：A/B-off 為 POLL proxy、B 為 FR age；frame：A/B-off 桶上界 p95（精確值）、B 為 hist 桶上界）
| 輪次 | tick p95/max ms | BM gap>200 | V/H/T age p95 ms | V/H/T frame p95 ms | posupd p95 V/H/T | WARN | FAULT |
|---|---|---|---|---|---|---|---|
(frame: A bucketed p95 / B hist bucket p95; A exact in brackets)
| a1-panel | 101/163 | 0 | [294, 268, 166] | ['300(300)', '300(296)', '175(173)'] | [102, 300, 201] | 1 | 0 |
| b1-panel | 101/163 | 0 | [286, 214, 161] | [200, 225, 200] | [101, 300, 201] | 0 | 0 |
| a1-chi | 104/162 | 0 | [393, 269, 171] | ['325(301)', '325(300)', '200(177)'] | [106, 301, 200] | 0 | 0 |
| b1-chi | 104/161 | 0 | [284, 259, 162] | [325, 325, 200] | [112, 301, 201] | 1 | 0 |
| a1-small | 104/169 | 0 | [298, 269, 171] | ['325(301)', '325(301)', '200(175)'] | [156, 301, 107] | 1 | 0 |
| b1-small | 105/160 | 0 | [285, 260, 162] | [325, 325, 200] | [157, 301, 107] | 2 | 0 |
| a2-panel | 101/163 | 0 | [294, 268, 167] | ['200(186)', '225(202)', '175(173)'] | [101, 300, 201] | 0 | 0 |
| b2-panel | 101/163 | 0 | [289, 214, 161] | [125, 200, 200] | [101, 300, 201] | 0 | 0 |
| a2-chi | 104/162 | 0 | [294, 269, 168] | ['325(301)', '325(301)', '175(174)'] | [106, 305, 200] | 1 | 0 |
| b2-chi | 101/162 | 0 | [384, 259, 162] | [325, 325, 200] | [106, 301, 109] | 1 | 0 |
| a2-small | 104/157 | 0 | [294, 269, 171] | ['325(301)', '325(301)', '200(178)'] | [156, 301, 156] | 1 | 0 |
| b2-small | 104/161 | 0 | [284, 260, 162] | [325, 325, 200] | [156, 301, 106] | 0 | 0 |
| a3-panel | 101/162 | 0 | [294, 216, 167] | ['200(177)', '225(201)', '175(173)'] | [101, 300, 201] | 0 | 0 |
| b3-panel | 101/163 | 0 | [385, 162, 161] | [125, 225, 200] | [101, 300, 201] | 0 | 0 |
| a3-chi | 104/162 | 0 | [294, 269, 170] | ['300(300)', '325(300)', '200(177)'] | [105, 301, 200] | 2 | 0 |
| b3-chi | 104/162 | 0 | [288, 260, 162] | [325, 325, 200] | [104, 301, 200] | 1 | 0 |
| a3-small | 104/157 | 0 | [299, 269, 171] | ['325(301)', '325(301)', '200(177)'] | [195, 301, 106] | 0 | 0 |
| b3-small | 104/161 | 0 | [384, 260, 162] | [325, 325, 200] | [156, 301, 156] | 0 | 0 |
| boff-panel | 101/163 | 0 | [293, 268, 170] | ['200(178)', '225(203)', '200(177)'] | [101, 300, 201] | 0 | 0 |
| boff-chi | 104/162 | 0 | [295, 269, 171] | ['325(301)', '325(301)', '200(178)'] | [106, 301, 201] | 1 | 0 |
| boff-small | 104/160 | 0 | [389, 269, 171] | ['325(301)', '325(301)', '200(178)'] | [156, 301, 107] | 0 | 0 |
