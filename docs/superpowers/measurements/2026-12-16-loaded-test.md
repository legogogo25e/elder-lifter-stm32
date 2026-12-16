# 帶負載測試（spec §48）：默認配置 r01 即 kill 停報（2026-12-16）

**結論先行：帶載（重量未提供，勿假設）默認配置測試在 r01 第二輪 Chi home 腿觸發 kill 即停，未完成預註冊 36 腿，happ=3 探測未跑。不調參、不改參數、不燒錄，異常停報待用戶裁決。** r01-panel 整軌完成無 FAULT（WARN 1）；r01-chi home 腿 H 帶載 stall 未到目標（6045→4827、目標 4594、err_h=+233、duty −16.7 附近 stall、REDRIVE budget 耗盡、TERMINAL WARN H retry-exhausted），repeat 未能推進，err 超 kill 線（>100）按 §48.1 即停、置中性。板停 125/4826/133 輸出 0、BMS 47.12 V/67%、pid segplan=1 happ=0，未關機（未發 `pwr:`）。

- 預註冊：spec §48（commit bacdeb0，先 commit+push、遠端逐字節 diff OK 後上板）；用戶 2026-12-16 17:59 HKT 指示，負載已掛、重量未提供。
- 固件 SHA256：`49993ffb72c560bcc3d1da03e7cd8850ea438b8a35db41150f6f7597625672bf`（happ 檔存在默認 0、segplan=1、gate known-bad 出口在內）；配置純開機默認（kp_v=0.0028/ki_v=0.0074、kp_h/ki_h/kp_t/ki_t=0、mask=3、vff 0.945/0.915、destep=1、tcut=1、tff 0.72/0.64、htrim450/ttrim100/hadv450、hgtrim/tgtrim=−400、hdelay=−300、trimscale=1），pid:1 逐輪回讀核實。
- 數據鏈：中繼雙口徑（§44 修訂口徑主判＋舊口徑並列，host `tools/panel_score.py` 權威、板端 SCORE 交叉核對）；segment-per-test TF rotate（TF 備份鏈保持開、未全量拉取）；BM 運動缺口 >200 ms／缺 SCORE 作廢重跑規則照舊。
- 抽查/全查明示：**全查**——本輪僅 2 輪（r01-panel 全腿＋r01-chi home 腿），逐腿 host 計分＋捕獲關鍵行（PHASE/SCORE/WARN/FinishMotion/GLITCH）全查；kill 異常輪 r01-chi 另逐段抽 BM 軌跡核 stall 形態。TF 段未拉取（先問用戶），判分以中繼捕獲為據（§10 日常口徑，非 final test）。
- 適用範圍：帶載（重量未提供）、47.11–47.13 V、pct50；結論不外推至其他負載重量/電壓/速度檔。空載 happ 中間劑量 ABAB 未判定（b01a–b04b＋b05a 前四軌）與本項分開，本項不作 happ 判定。

## 開工確認

- 預計總時長約 1.5–2 小時（預註冊 ~10 min、只讀確認 ~10 min、默認 18 輪 ~45–60 min、條件探測 ~15 min、報告 ~30 min）；實際因 kill 提前結束。
- bridge active、3333/3335 listening；relay session open；TF 當前段 3125、dropped/queue_overflow 0。
- 只讀確認：靜止 1814/6052/153 輸出全 0（約 37 s 不變，`hidden_files/loaded-test-2026-12-16/captures/probe-pre.log`）、pid segplan=1 happ=0、BMS 47.13 V/67%、無 FAULT/WARN。

## 逐腿表（帶載默認，§44 修訂口徑主判＋舊口徑並列）

| 輪次 | TF 段 | 腿 | delay_rev/舊 (ms) | CV | jerk | pause_rev/舊 | spread_final/舊 (ms) | anch_h/t | hold_h/t | err V/H/T | REV | 舊 | WARN/FAULT |
|---|---|---|---:|---:|---:|---|---:|---|---|---|---|---|---|
| loaded-panel1（首跑，17:54 指示） | 3124 | panel up | 619/619 | 0.027 | 224.2 | 0/0 | 1352/1352 | 0.0/10.0 | 0.0/8.0 | −28/−4/+2 | FAIL（delay,spread_final） | FAIL | 無/無 |
| loaded-panel1 | 3124 | panel down | 384/384 | 0.060 | 930.5 | 0/0 | vacuous/7509 | 0.0/11.0 | 0.0/9.0 | −63/+28/0 | PASS | FAIL（spread 舊欄） | 無/無 |
| r01-panel | 3126 | panel up | 618/618 | 0.054 | 600.4 | 0/0 | 1948/1948 | 0.0/7.0 | 0.0/7.0 | +1/+30/+2 | FAIL（delay,spread_final） | FAIL | WARN 1/無 |
| r01-panel | 3126 | panel down | 382/382 | 0.027 | 254.8 | 0/1 | vacuous/7309 | 0.0/6.0 | 0.0/6.0 | −141/+21/0 | FAIL（landing） | FAIL | （同輪） |
| r01-chi | 3128 | chi home（未完成） | 未測（home 腿無 SCORE） | 未測 | 未測 | 未測 | 未測 | 未測 | 未測 | +36/+233/+5 | kill 停 | kill 停 | WARN 1/無 |

- r01-panel：valid、BM 913 行、max_gap 163 ms、運動缺口 >200 無、SCORE 2 行 mismatch 0；WARN `TERMINAL WARN V overshoot rem=142 tick=4633467 settle`；板端 SCORE seg95 up v_delay618 cv54 jerk600 err1/30/2 spread1947、seg96 down v_delay382 cv27 jerk254 err−141/21/0 spread7308，與 host 同口徑一致。BMS 行未落捕獲窗，電壓以開工 probe 47.13 V 為據（明示）。
- r01-chi：valid 捕獲 BM 1889 行、運動缺口 >200 無、SCORE 0 行（home 腿未完成 repeat，計分器無 up/down 腿）；BMS 47.12 V/67%（捕獲窗內 3 行）。home 腿形態（捕獲 `captures/r01-chi.log` 全查）：起點 1736/6045/152，run 後 V 1736→125（目標 89，err +36）、T 152→133（目標 128，err +5）先後 DONE；H 6045→4827 後停住（目標 4594），duty 由 −53.8 漸降至 −16.7 仍不動，`GLITCH REDRIVE H rem=-233 budget=1→0 stall` 後 `TERMINAL WARN H retry-exhausted rem=-233 tick=4771594 stall`，FinishMotion 125/4827/133；其後 `run:1` 未啟動上行、板靜止輸出 0。驅動腳本中止後發 `stop:1` 置中性，probe 核實靜止 125/4826/133 輸出 0、pid segplan=1 happ=0、BMS 47.12 V（`captures/probe-kill-stop.log`）。
- 作廢輪：r01-chi 首跑 TF 3127 輪中途服務重啟，捕獲停於 wp 載入未發 repeat、板靜止 1736/6045/152 輸出 0，作廢（`captures/r01-chi-void-service-restart.log`）；bridge unit 缺失由 canonical copy 恢復 active、3333/3335 listening，relay session closed 帶 token 新 epoch 重開（token 不入報告/commit），BM 流入＋pid 核實後以新段 TF 3128 重跑，即上表 kill 輪。

## 與空載同軌跡對照（h-approach-mid A 臂 happ0，47.12–47.21 V 空載，中位 n=3）

| 軌跡/方向 | delay_rev 空載→帶載 (ms) | CV 空載→帶載 | jerk 空載→帶載 | spread_final 空載→帶載 (ms) | anch_h/t 空載→帶載 | hold_h/t 空載→帶載 | err V/H/T 空載→帶載 |
|---|---|---|---|---|---|---|---|
| panel up | 269→618/619（兩輪一致超 500 門） | 0.021→0.054/0.027 | 131.7→600.4/224.2 | 1853→1948/1352（已知缺陷型，秒級） | 0.0/9.0→0.0/7.0–10.0 | 0.0/8.0→0.0/7.0–8.0 | −6/−1/+2→+1/+30/+2、−28/−4/+2 |
| panel down | 283→382/384 | 0.030→0.027/0.060 | 328.3→254.8/930.5（首跑貼 950 門、r01 回落） | vacuous→vacuous | 0.0/8.0→0.0/6.0–11.0 | 0.0/8.0→0.0/6.0–9.0 | −105/+13/+1→−141/+21/0、−63/+28/0 |
| chi（up/down 空載；帶載 home 腿未完成） | up 377／down 387→未測 | up 0.033／down 0.065→未測 | up 349.8／down 485.9→未測 | vacuous→未測 | up 24.5/35.0→未測 | up 23.0/16.0→未測 | up +4/−23/−17、down −89/+15/+16→home +36/+233/+5（kill） |

對照讀法（事實層，不作根因宣稱）：①panel up delay 帶載兩輪 618/619 ms 一致超門，空載中位 269 ms——帶載新見且可重複；CV/pause_rev 仍過門，jerk 兩輪 224–600 未超門。②panel down errV 帶載 −63/−141 散布大，空載已知缺陷中位 −105，帶載未見一致改善或惡化（n=2）。③chi home 腿 H stall 為帶載新見失敗型：空載 A 臂 chi 三輪 err_h up −23/down +4…+20 全入容差；帶載 home 腿 H 在 duty −16.7 附近 stall、err_h +233。H 最小啟動占空比空載標定 15（AGENTS §1，帶載門檻未測）——帶載下末段低 duty 驅不動與此相容，但本報告不作根因結論，待裁決後另行立項量測。④anch/hold 欄帶載 panel 與空載同量級，錨點保持語義帶載下未見惡化。

## 處置與未跑項目

- kill 後即停：其餘預註冊輪次（r01 siu/moon/revchi/small、r02、r03 共 16 輪）未跑；happ=3 探測（panel/Chi/Small 各×2）按 §48.2 前提（默認 36 腿全程安全完成）不成立，未跑，happ 保持 0 無需還原（pid 讀回 happ=0）。
- 未調參、未改參數、未燒錄、未關機（未發 `pwr:`）；TF 未全量拉取（先問用戶，經協調員）。legs.csv 追加 5 腿（來源 loaded-test：loaded-panel1 首跑 2 腿、r01-panel 2 腿、r01-chi home kill 腿 1 腿，notes 明註帶載重量未提供），總 1985 腿。
- 待用戶裁決：①是否在現負載下續跑其餘軌跡（siu/moon/revchi/small）摸清 stall 覆蓋面；②H 帶載低 duty stall 是否立項（帶載最小啟動占空比重標定／末段 duty 地板）；③panel up delay 帶載超門是否立項。本報告不預設答案。
- 證據：`hidden_files/loaded-test-2026-12-16/`（progress.md、captures/、r01-panel/r01-chi summary/hostscore/result JSON）；首跑證據 `hidden_files/loaded-panel-2026-12-16/progress.md`；空載對照 `hidden_files/h-approach-mid-2026-12-16/` A 臂 summary。TF 段：3124（首跑）、3126（r01-panel）、3127（作廢）、3128（r01-chi kill 輪）。

---

# 續跑摸 stall 覆蓋面（spec §49）：17 輪完成，stall 集中 chi home＋small 末段（2026-12-16 晚）

**結論先行：用戶 2026-12-16 18:11 HKT 批准現負載（重量未提供，勿假設）續跑餘下全 6 軌跡×3（r01-panel 已跑計入、Chi 重跑起，共 17 輪，TF 段 3131–3147），全程無整機 FAULT、無 V 失控、電壓 47.08–47.12 V，未觸 §49.1 全停條件；stall 輪按修訂語義記錄失敗、安全停輪、續下一軌跡。覆蓋面結論：H 帶載末段 stall 不是全軌跡普遍現象，而是幾何/方向特異——chi home 腿 3/3（連 §48 首跑 4/4，err_h +174…+233，repeat 未能推進）與 small 末段 5/6 腿（err_h +135…+172）必 stall；panel/siu/moon/revchi 各 3 輪零 stall 整軌完成。共同形態：H 需在末段以低 duty 向 −方向（減小 H counts）收尾、或過沖後需 −方向回拉時驅不動（duty −16.7 附近 stall、REDRIVE budget 耗盡）；H +方向到達（revchi up 到 4590–4626、siu/moon/panel home 到 ~6023）全部成功，過沖側 err_h 最大 +32。不調參、不改參數、不燒錄、未關機（未發 `pwr:`），板停 529/1016/197 輸出 0、BMS 47.09 V/66%、pid segplan=1 happ=0。**

- 預註冊：spec §49（commit 600a04c，先 commit+push、遠端逐字節 diff OK 後上板）；kill 語義修訂僅本續跑（stall/err 超 kill 記錄+停輪+續跑；整機 FAULT/V 失控/電壓 ≤42.0/異常形態 log 全停匯報）；happ=3 探測取消（§48.2 前提已被 kill 否定）。
- 固件 SHA256：`49993ffb72c560bcc3d1da03e7cd8850ea438b8a35db41150f6f7597625672bf`；配置純開機默認（同 §48 清單），pid:1 逐輪回讀 segplan=1 happ=0。
- 數據鏈：中繼雙口徑（§44 修訂口徑主判＋舊口徑並列，host `tools/panel_score.py` 權威、板端 SCORE 交叉核對 mismatch 全 0）；segment-per-test TF rotate（TF 備份鏈保持開、未全量拉取，段 3131–3147，dropped/queue_overflow 全程 0）；17 輪 valid 全 True、BM 運動缺口 >200 ms 無、max_gap 157–165 ms。
- 抽查/全查明示：**全查**——17 輪逐腿 host 計分＋捕獲關鍵行（PHASE/SCORE/WARN/FinishMotion/GLITCH）全查；stall 輪（chi×3、small×3）另核 BM 軌跡/duty 形態。TF 段未拉取（先問用戶），判分以中繼捕獲為據（§10 日常口徑，非 final test）。
- 適用範圍：帶載（重量未提供）、47.08–47.12 V、pct50；結論不外推至其他負載重量/電壓/速度檔。BMS 行未落捕獲窗的輪次（r01-siu/moon/revchi、r02-moon、r03-moon）電壓以相鄰輪為據並明示。

## 開工確認

- 預計總時長約 1.5–2 小時（預註冊 ~10 min、只讀確認 ~5 min、17 輪 ~60–85 min、報告 ~30 min）；實際運動段約 18:14–18:40 HKT 完成 17 輪。
- bridge active、3333/3335 listening；relay session open（BM 流入核實）；TF 當前段開工 3129、dropped/queue_overflow 0。
- 只讀確認：靜止 125/4826/133 輸出全 0（§48 kill 停點原位，`loaded-continue-2026-12-16/captures/probe-pre.log`）、pid segplan=1 happ=0 默認全項、BMS 47.12 V/67%、無 FAULT/WARN。

## Stall 覆蓋面矩陣（軌跡×輪次）

| 軌跡 | r01 | r02 | r03 | stall 形態 |
|---|---|---|---|---|
| panel | 無 stall（§48，TF3126） | 無 stall（TF3136） | 無 stall（TF3142） | —（up spread_final 秒級已知缺陷型） |
| chi | **home stall 未完成** err_h+232（TF3131） | **home stall 未完成** err_h+225（TF3137） | **home stall 未完成** err_h+174（TF3143） | H 6045→4594 末段 −方向 stall，停 H 4768–4827；連 §48 首跑（+233，TF3128）共 4/4 |
| siu | 無 stall（TF3132） | 無 stall（TF3138） | 無 stall（TF3144） | —（6/6 腿 REV PASS） |
| moon | 無 stall（TF3133） | 無 stall（TF3139） | 無 stall（TF3145） | —（up hold_t 26–31 超 25 門 3/3、cv 0.137–0.144 貼 0.15 門） |
| revchi | 無 stall（TF3134） | 無 stall（TF3140） | 無 stall（TF3146） | —（H +方向到 4590/4612/4626 成功；r03 err_h+32 過沖落點 FAIL） |
| small | **H 末段 stall 兩腿** err_h+169/+172（TF3135） | **H 末段 stall 兩腿** err_h+135/+139（TF3141） | **H 末段 stall up 腿** err_h+135，down +18 入容差（TF3147） | 整軌完成但末段 err_h +135…+172，retry-exhausted WARN |

覆蓋面讀法（事實層，不作根因宣稱）：①stall 只出現在 H 末段需 −方向低 duty 收尾的幾何：chi home（H 大行程 −1451 後末段收尾到 4594）與 small（末段 |dH|=1500、目標 500/1000，停在目標 +側 135–172）。②H +方向到達全成功：revchi up H 23→4594 三輪 err_h −4/+18/+32（同一個 4594 目標、反方向到達），siu/moon/panel home/down H→6023（鉗制）全到。③r01-chi 重跑起點即 §48 kill 停點（125/4826/133 靜止），H duty 僅 −16.7、位置全程未動即 retry-exhausted——靜止起步低 duty 驅不動與運動中末段 stall 同型。④其餘軸無 stall：V/T 全部到達，V 平滑門（delay_rev/pause_rev/CV/jerk）17 輪完成腿無系統性惡化（見逐腿表）；panel up delay 帶載四輪 619/618/468/369 散布大、僅前兩輪超 500 門，非一致超門（修正 §48「兩輪一致超門」的 n=2 讀法）。⑤H 最小啟動占空比空載標定 15（AGENTS §1，帶載門檻未測）；末段 cap duty −16.7 附近 stall 與帶載門檻高於空載相容，但本報告不作根因結論。

## 逐腿表（續跑 17 輪，§44 修訂口徑主判＋舊口徑並列）

| 輪次 | TF 段 | 腿 | delay_rev/舊 (ms) | CV | jerk | pause_rev/舊 | spread_final/舊 (ms) | anch_h/t | hold_h/t | err V/H/T | REV | WARN/FAULT | 電壓 |
|---|---|---|---:|---:|---:|---|---:|---|---|---|---|---|---|
| r01-chi | 3131 | chi home（未完成） | 未測 | 未測 | 未測 | 未測 | 未測 | 未測 | 未測 | +36/+232/+5 | stall 停輪 | WARN 1/無 | 47.12 |
| r01-siu | 3132 | siu up | 265/4149 | 0.056 | 567.2 | 0/0 | vacuous/5758 | 58.0/17.5 | 13.0/18.0 | +12/+14/−19 | PASS | 無/無 | 相鄰輪 |
| r01-siu | 3132 | siu down | 286/286 | 0.018 | 317.6 | 0/0 | vacuous/4906 | 11.5/23.5 | 11.5/18.0 | +3/+20/+16 | PASS | （同輪） | |
| r01-moon | 3133 | moon up | 384/5052 | 0.140 | 567.3 | 0/0 | vacuous/5257 | 49.0/26.5 | 6.5/31.0 | −34/+5/−20 | FAIL（hold_t） | 無/無 | 相鄰輪 |
| r01-moon | 3133 | moon down | 287/287 | 0.019 | 220.7 | 0/0 | vacuous/5307 | 5.0/32.5 | 5.0/18.0 | −21/−3/+16 | PASS | （同輪） | |
| r01-revchi | 3134 | revchi up | 287/287 | 0.066 | 524.1 | 0/0 | vacuous/6456 | 15.5/42.0 | 15.5/3.0 | −89/−4/+16 | PASS | 無/無 | 相鄰輪 |
| r01-revchi | 3134 | revchi down | 376/5452 | 0.042 | 332.3 | 0/0 | vacuous/8152 | 24.5/36.5 | 23.0/16.0 | −7/−23/−17 | PASS | （同輪） | |
| r01-small | 3135 | small up | 370/370 | 0.026 | 153.1 | 0/0 | 2303/2303 | 37.0/17.0 | vacuous | −3/+169/+3 | FAIL（landing,spread_final）stall | WARN 2/無 | 47.11 |
| r01-small | 3135 | small down | 275/275 | 0.105 | 421.4 | 0/0 | 2303/2303 | 119.0/19.0 | vacuous | +13/+172/−1 | FAIL（landing,spread_final,anch_h）stall | （同輪） | |
| r02-panel | 3136 | panel up | 468/468 | 0.050 | 576.4 | 0/0 | 1847/1847 | 0.0/7.0 | 0.0/7.0 | −40/+27/+4 | FAIL（spread_final） | WARN 1/無 | 47.10 |
| r02-panel | 3136 | panel down | 282/282 | 0.027 | 230.6 | 0/1 | vacuous/7109 | 0.0/5.0 | 0.0/5.0 | −140/+15/0 | FAIL（landing） | （同輪） | |
| r02-chi | 3137 | chi home（未完成） | 未測 | 未測 | 未測 | 未測 | 未測 | 未測 | 未測 | +37/+225/+5 | stall 停輪 | WARN 1/無 | 47.10 |
| r02-siu | 3138 | siu up | 67/3951 | 0.063 | 561.1 | 0/0 | vacuous/5858 | 70.5/24.0 | 1.0/17.0 | −16/0/−19 | PASS | 無/無 | 47.10 |
| r02-siu | 3138 | siu down | 286/286 | 0.016 | 303.0 | 0/0 | vacuous/4807 | 1.5/22.0 | 1.5/17.0 | −12/−21/+17 | PASS | （同輪） | |
| r02-moon | 3139 | moon up | 384/5052 | 0.144 | 496.5 | 0/0 | vacuous/5158 | 29.5/26.0 | 16.5/26.0 | −3/+17/−20 | FAIL（hold_t） | 無/無 | 相鄰輪 |
| r02-moon | 3139 | moon down | 387/387 | 0.016 | 203.7 | 0/0 | vacuous/5407 | 15.5/32.5 | 15.0/18.0 | −21/+6/+16 | PASS | （同輪） | |
| r02-revchi | 3140 | revchi up | 287/287 | 0.098 | 436.5 | 0/0 | vacuous/6556 | 16.0/42.5 | 16.5/3.0 | −89/+18/+16 | PASS | 無/無 | 47.10 |
| r02-revchi | 3140 | revchi down | 476/5452 | 0.035 | 275.7 | 0/0 | vacuous/8256 | 24.5/35.0 | 23.0/19.0 | +23/−23/−20 | PASS | （同輪） | |
| r02-small | 3141 | small up | 371/371 | 0.026 | 199.7 | 0/0 | 4402/4402 | 7.0/14.0 | vacuous | +12/+135/+6 | FAIL（landing,spread_final）stall | WARN 2/無 | 47.09 |
| r02-small | 3141 | small down | 275/275 | 0.092 | 381.2 | 0/0 | 3104/3104 | 96.0/17.0 | vacuous | +31/+139/+1 | FAIL（landing,spread_final,anch_h）stall | （同輪） | |
| r03-panel | 3142 | panel up | 369/369 | 0.028 | 133.3 | 0/0 | 1652/1652 | 0.0/11.0 | 0.0/7.0 | +25/−3/+3 | FAIL（spread_final） | 無/無 | 47.09 |
| r03-panel | 3142 | panel down | 382/382 | 0.035 | 414.4 | 0/0 | vacuous/7410 | 0.0/5.0 | 0.0/5.0 | −55/+11/−1 | PASS | （同輪） | |
| r03-chi | 3143 | chi home（未完成） | 未測 | 未測 | 未測 | 未測 | 未測 | 未測 | 未測 | +53/+174/+4 | stall 停輪 | WARN 1/無 | 47.09 |
| r03-siu | 3144 | siu up | 366/2799 | 0.050 | 528.8 | 0/0 | vacuous/6283 | 39.0/23.5 | 9.0/18.0 | −25/+10/−20 | PASS | 無/無 | 47.09 |
| r03-siu | 3144 | siu down | 287/287 | 0.034 | 731.9 | 0/0 | vacuous/4506 | 7.5/23.5 | 7.5/18.0 | −12/−7/+14 | PASS | （同輪） | |
| r03-moon | 3145 | moon up | 384/5052 | 0.137 | 564.3 | 0/0 | vacuous/5382 | 45.0/25.5 | 20.5/30.0 | −3/+21/−20 | FAIL（hold_t） | 無/無 | 相鄰輪 |
| r03-moon | 3145 | moon down | 286/286 | 0.016 | 207.6 | 0/0 | vacuous/4906 | 19.5/32.5 | 19.0/18.0 | +14/−5/+18 | PASS | （同輪） | |
| r03-revchi | 3146 | revchi up | 286/286 | 0.068 | 535.9 | 0/0 | vacuous/6656 | 4.5/42.0 | 4.5/2.0 | −89/+32/+14 | FAIL（landing） | WARN 1/無 | 47.09 |
| r03-revchi | 3146 | revchi down | 376/5452 | 0.038 | 282.1 | 0/0 | vacuous/8456 | 24.0/35.0 | 23.0/16.0 | +12/−22/−18 | PASS | （同輪） | |
| r03-small | 3147 | small up | 370/370 | 0.034 | 433.1 | 0/0 | 3504/3504 | 47.0/22.0 | vacuous | +13/+135/0 | FAIL（landing,spread_final）stall | WARN 1/無 | 47.08 |
| r03-small | 3147 | small down | 276/276 | 0.096 | 399.2 | 0/0 | 7409/7409 | 96.0/20.0 | vacuous | +30/+18/−1 | FAIL（spread_final,anch_h） | （同輪） | |

WARN 明細：chi×3 與 small×5 腿 `TERMINAL WARN H retry-exhausted`（stall）；r02-panel `TERMINAL WARN V overshoot rem=140 settle`；r03-revchi `TERMINAL WARN H overshoot rem=-32 settle`。FAULT 全程無。stall 輪均 `stop:1` 安全停輪並確認靜止輸出 0 後續下一軌跡。

## 與空載同軌跡對照（h-approach-mid A 臂 happ0，47.12–47.21 V 空載，中位）

| 軌跡/方向 | delay_rev 空載→帶載 (ms) | CV 空載→帶載 | jerk 空載→帶載 | err_h 空載→帶載 | err_v 空載→帶載 | REV PASS 空載→帶載 |
|---|---|---|---|---|---|---|
| panel up（n=3→4 含 §48） | 269→543（369–619） | 0.021→0.039 | 132→400 | −1→+12 | −6→−14 | 0/3→0/4（spread_final 已知型） |
| panel down（n=3→4） | 283→382 | 0.030→0.031 | 328→335 | +13→+18 | −105→−102 | 0/3→1/4 |
| chi up/down | 377/387→未測（home stall 未推進） | 0.033/0.065→未測 | 350/486→未測 | −23/+15→home +174…+233 stall | +4/−89→未測 | 3/3+3/3→0/3 輪完成 |
| siu up（n=3→3） | 67→265 | 0.065→0.056 | 387→561 | −6→+10 | −5→−16 | 2/3→3/3 |
| siu down | 287→286 | 0.016→0.016 | 314→318 | −1→−7 | −47→−12 | 3/3→3/3 |
| moon up | 88→384 | 0.120→0.140 | 593→564 | −8→+17 | +5→−3 | 2/3→0/3（hold_t 22.5→30.0） |
| moon down | 287→287 | 0.016→0.016 | 201→208 | +11→−3 | −33→−21 | 3/3→3/3 |
| revchi up（n=2→3） | 337→287 | 0.061→0.068 | 310→524 | +2→+18 | −89→−89 | 2/2→2/3 |
| revchi down | 176→376 | 0.045→0.038 | 364→282 | −23→−23 | +6→+12 | 2/2→3/3 |
| small up（n=2→3） | 373→370 | 0.018→0.026 | 146→200 | −17→**+135 stall** | +20→+12 | 0/2→0/3 |
| small down | 329→275 | 0.093→0.092 | 524→399 | −13→**+139 stall**（一腿 +18） | +28→+30 | 0/2→0/3 |

對照讀法（事實層）：①帶載新見且可重複的只有 H 末段 −方向 stall（chi home、small），空載同幾何 err_h 全入容差。②moon up hold_t 帶載 26–31 全超 25 門（空載中位 22.5）、cv 0.137–0.144 貼門（空載 0.107–0.131）——帶載下 T 保持/ V 平滑裕度收窄，3/3 一致，值得留意但未超 V 平滑安全門。③panel up delay 帶載中位 543、範圍 369–619（四輪兩超門兩入門），空載中位 269——帶載偏高但散布大，非一致超門。④siu/revchi/moon down/panel down 帶載與空載同量級，siu 甚至 6/6 REV PASS。⑤anch/hold 欄（除 moon up hold_t）帶載與空載同量級，錨點保持語義帶載下未見普遍惡化。

## 處置與待裁決

- 17 輪全跑完，未觸全停條件；未調參、未改參數、未燒錄、未關機（未發 `pwr:`）；TF 未全量拉取（先問用戶）。legs.csv 追加 31 腿（來源 loaded-test：完成腿 28＋chi home stall 3，notes 明註帶載重量未提供、stall 腿標 kill_flag），總 2016 腿。
- 板收尾狀態：靜止 529/1016/197 輸出 0（`captures/probe-post.log`）、BMS 47.09 V/66%、pid segplan=1 happ=0、TF 當前段 3147 dropped/queue_overflow 0，中性不關機。
- 待用戶裁決：①H 帶載末段 −方向 stall 是否立項（帶載最小啟動占空比重標定／末段 duty 地板／REDRIVE 劑量），覆蓋面已摸清：chi home＋small 幾何必現、其餘軌跡不現；②moon up hold_t/cv 裕度收窄是否立項；③panel up delay 帶載偏高散布是否立項。本報告不預設答案、不作參數採納/不採納結論。
- 證據：`hidden_files/loaded-continue-2026-12-16/`（progress.md、captures/、逐輪 summary/hostscore/result JSON、aggregate.py、append_legs.py）；空載對照 `hidden_files/h-approach-mid-2026-12-16/` A 臂（b01a/b03a/b05a）summary。TF 段：3131–3147（逐輪見逐腿表）。
