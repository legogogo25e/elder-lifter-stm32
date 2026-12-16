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
