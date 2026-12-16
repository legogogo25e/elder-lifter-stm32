# Oracle 修訂＋segplan 燒默認量測報告 2026-12-16

## 結論先行

**Oracle 修訂已實施、segplan=1 已燒為開機默認，帶已知缺陷明示。**
用戶 2026-12-16 13:09 HKT 批准；預註冊 spec §44／plan §40／AGENTS §3 先 commit（`7d1c8ca`）後實施。
新口徑判別力成立（ABAB 144 腿回算：B 臂新口徑 45/72 PASS、舊口徑 0/72；A 臂新口徑 7/72、舊口徑 26/72），
門檻未放寬到必然過：spread/delay 數值維持 500 ms，B 臂仍有 27 腿新口徑 FAIL，集中於預註冊明示的已知缺陷。

- 燒入固件：`d28589d02785d7e815d324d1b5ef774e970874cc84666d60f7e88a12dcfd4746`（128536 B），
  segplan 默認 1，其餘採納參數不變，pid:1 讀回全對（kp_v=0.0028/ki_v=0.0074、mask=3、
  vff 0.945/0.915、destep=1、tcut=1＋tff 0.72/0.64、hgtrim/tgtrim=−400、htrim=450、ttrim=100、
  hadv=450、tgate=1、tcutrem=4、vdownbias=10＋vdownmech=1、hdelay=−300、trimscale=1、segplan=1）。
- 純默認複核（panel/Chi/Siu/Moon/revchi/Small 各一輪、12 腿、全 valid、無運動 BM 缺口>200 ms、
  SCORE 2/輪、host mismatch 0）：新口徑 **7/12 PASS**（Chi 2/2、Siu 2/2、revchi 2/2、Moon 1/2、
  panel 0/2、Small 0/2），舊口徑 0/12。BMS 47.52–47.54 V（Moon 輪未捕獲 BMS 行，鄰輪 47.53/47.52），空載 50/50。
- **已知缺陷（默認燒入帶此缺陷，另行立項修，本項未順手修）**：
  ① panel 下 errV 複核實測 **−148**（超 V 容差 −100；ABAB B 中位 −214），landing FAIL；
  ② spread_final panel 上 **2148 ms**、Small 上 **3605 ms**／下 **3304 ms**（門 500 ms，末段 H 終端晚到）；
  ③ Moon 上 anch_dev_h **103.5** 超門 90（ABAB B 亦有 2 腿此型失敗，非新惡化型態）。
- 板收尾中性 494/997/198、輸出 0、segplan=1、TF 段 3023，**不關機**（未發 pwr:）；TF 未全量拉取。
- legs.csv 追加複核 12 腿（1920→1932），來源 `oracle-revision`。
- 結論適用範圍：47.5 V 附近空載、pct50；帶載／電壓回落／pct30/100 未測，複核另排。

## 新口徑門檻與推導（spec §44.2，ABAB B 臂 72 腿計劃段窗重算）

| 指標 | B 中位 | B p90 | B p95 | B max | 門檻 | 關係 |
|---|---:|---:|---:|---:|---:|---|
| anch_dev_h (counts) | 20.0 | 60.0 | 76.5 | 94.5 | ≤90 | 3×H 容差；p90+50%，低於 max |
| anch_dev_t (counts) | 24.8 | 45.0 | 45.0 | 48.5 | ≤60 | 3×T 容差；p90+33%，高於 max（明示） |
| hold_h (counts) | 13.5 | 24.5 | 24.5 | 24.5 | ≤30 | =H 容差；p90+22%，高於 max（明示） |
| hold_t (counts) | 16.0 | 18.0 | 23.0 | 27.0 | ≤25 | 1.25×T 容差；p90+39%，低於 max |
| delay 首移動段起算 (ms) | 286 | 384 | 387 | 518 | ≤500 | 凍結數值不變，低於 max |
| pause 豁免蠕行段 | 0 | 0 | 0 | 0 | =0 | B 41 次停頓全在計劃 V 段速<100 段 |
| spread_final (ms) | 2954* | 3504* | 3505* | 3505* | ≤500 | 凍結數值不變；*僅 18 腿 ≥2 末段 traveled 軸，其餘 54 腿單軸 vacuous |

定義（panel_score.py 權威，舊欄保留雙口徑，歷史結論不改寫）：段計劃由幾何重建
（Dk=max(300,|dV|/vVplan,|dH|/Hcap,|dT|/80) ms，vVplan=Σ|dV|/t_raw，Hcap 同固件）；
anch_dev 為中間錨點計劃段末 |pos−錨點| 中位；hold 為保持段窗 [段始+500 ms,段末] 中位；
delay 自 V 首個 |dV|>100 段的計劃段始起算；pause 區間起點在計劃 V 段速<100 counts/s 段者豁免；
spread_final 為末段 traveled（|d|≥5×容差）軸最後入帶停穩差，<2 軸 vacuous 明示。
CV/jerk/落點/停後無反向/有效性門不變。TDD `tools/test_oracle_revision.py` 7 tests 紅→綠
（含已知通過判 PASS／已知失敗判 FAIL 自測），全量主機 443 tests OK。

## ABAB 144 腿回算（全查，逐軌跡新舊通過率）

| 軌跡 | A 新 | A 舊 | B 新 | B 舊 |
|---|---:|---:|---:|---:|
| panel | 0/12 | 8/12 | 0/12 | 0/12 |
| Chi | 0/12 | 6/12 | 12/12 | 0/12 |
| Siu | 0/12 | 0/12 | 10/12 | 0/12 |
| Moon | 0/12 | 0/12 | 11/12 | 0/12 |
| revchi | 0/12 | 5/12 | 12/12 | 0/12 |
| Small | 7/12 | 7/12 | 0/12 | 0/12 |
| 合計 | 7/72 | 26/72 | 45/72 | 0/72 |

B 新口徑失敗門計數：spread_final 18 腿（panel 上 6＋Small 12）、landing 6 腿（panel 下 errV）、
anch_dev_h 2 腿、hold_t 1 腿、delay 1 腿（518 ms）。A 新口徑失敗以 anch_dev_h 65 腿、hold_h 48 腿為主，
證明錨點欄能判別舊計劃器的錨點不同步。回算證據：
`hidden_files/oracle-revision-2026-12-16/recalc144.py/.json`（捕獲源 segment-planner-2026-12-16/captures/）。

## 純默認複核逐腿（中繼口徑，segment-per-test TF rotate）

| 輪 | TF 段 | 腿 | delay 舊→新 ms | CV | jerk | pause 舊→新 | spread 舊→final ms | anch H/T | hold H/T | err V/H/T | 新判 | 舊判 |
|---|---|---|---|---:|---:|---|---|---|---|---|---|---|
| r01-panel | 3016 | panel-up | 269→269 | 0.02 | 239 | 5→0 | 2148→2148 | 0/10 | 0/6 | 14/0/4 | FAIL | FAIL |
| r01-panel | 3016 | panel-down | 282→282 | 0.03 | 316 | 1→0 | 7409→— | 0/7 | 0/7 | -148/-7/-2 | FAIL | FAIL |
| r02-chi | 3018 | chi-up | 5453→377 | 0.03 | 273 | 0→0 | 7706→— | 24/35 | 23/17 | 5/-23/-17 | PASS | FAIL |
| r02-chi | 3018 | chi-down | 287→287 | 0.101 | 423 | 0→0 | 6859→— | 24/46 | 24/17 | -89/-6/14 | PASS | FAIL |
| r03-siu | 3019 | siu-up | 2849→267 | 0.056 | 570 | 0→0 | 5458→— | 8/14 | 9/18 | -23/-9/-18 | PASS | FAIL |
| r03-siu | 3019 | siu-down | 387→387 | 0.035 | 771 | 0→0 | 5206→— | 10/24 | 10/17 | -53/-21/14 | PASS | FAIL |
| r04-moon | 3020 | moon-up | 3301→84 | 0.12 | 537 | 0→0 | 4557→— | 104/24 | 12/20 | 13/-13/-18 | FAIL | FAIL |
| r04-moon | 3020 | moon-down | 286→286 | 0.014 | 199 | 0→0 | 5808→— | 12/34 | 12/17 | -65/8/15 | PASS | FAIL |
| r05-revchi | 3021 | revchi-up | 387→387 | 0.034 | 217 | 0→0 | 7056→— | 12/44 | 12/1 | -89/9/15 | PASS | FAIL |
| r05-revchi | 3021 | revchi-down | 3350→77 | 0.057 | 332 | 1→0 | 7557→— | 24/36 | 23/17 | -7/-23/-19 | PASS | FAIL |
| r06-small | 3022 | small-up | 370→370 | 0.019 | 178 | 0→0 | 3605→3605 | 1/16 | —/— | -18/-26/5 | FAIL | FAIL |
| r06-small | 3022 | small-down | 275→275 | 0.09 | 652 | 0→0 | 3304→3304 | 38/13 | —/— | -6/-2/-1 | FAIL | FAIL |

— = vacuous（spread_final 單末段 traveled 軸／Small 無保持段）。失敗門：panel 上 spread_final、
panel 下 landing（errV −148，另 TERMINAL WARN V overshoot 1 次）、Moon 上 anch_dev_h、Small spread_final×2。
V 平滑新口徑全過（delay_rev ≤387、pause_rev 0、CV ≤0.12、jerk ≤771），無 FAULT、無反向，
kill 未觸發。捕獲檔 `oracle-revision-2026-12-16/captures/r0*.log/.jsonl`，計分 `r0*-summary.json`。
抽查/全查：複核 12 腿全查（中繼計分＋SCORE 交叉核對 mismatch 0）；TF 為備份鏈逐輪 rotate，
未拉 TF 全量（用戶規則），TF 段號如表。

## 實施紀錄與異常

- 構建：Debug/ `make clean && make all`＋手動 objcopy，系統 arm-none-eabi-gcc 13.2.1
  （AGENTS 記載 13.3.1，本機 PATH 只有 13.2.1；clean 重建 SHA 一致，bin 128536 B，
  大於 ABAB B 臂 121624 B——源碼與工具鏈差異未逐項歸因，明示）。回滾 bin 582fa7d7… 保留於 segment-planner 證據目錄。
- 燒錄：Geek SWD，板中性輸出 0 確認後 swd.connect；`stm32.flash_file` 首兩次報
  `failed to allocate the staging buffer`（目標未被擦寫，disconnect 後板仍中性運行舊固件驗證），
  先 `stm32.flash_begin` 預分配 staging 後再 flash_file 成功（invoke 30 s 超時，flash_status 輪詢至 stage=done），
  disconnect 後 debug/actuator_debug 旗標獨立重發，pid:1 讀回 segplan=1 全默認。
- 中繼：panel 輪後 relay session idle closed（橋 3333/3335 仍 listening、單一 bridge 未重啟），
  以既有 token 檔 relay.session 重開（token 不入報告/倉），Chi 輪重跑（中斷嘗試無運動，TF 段 3017 作廢、3018 正式）。
- Small 輪 BMS 電流欄 654.92 A 為讀數毛刺（電壓 47.52 V 正常），legs.csv 電流欄記未測。

## 下一步建議（待用戶拍板，未自動啟動）

1. panel 下 V 末段蠕行過沖專項（errV −148/中位 −214）與末段 H 終端晚到專項
   （spread_final panel/Small 秒級；末段 lead 延伸 axis_ms=dk−leadH 使 H 參考時長過長嫌疑）。
2. Moon/Siu anch_dev_h 尾部（>90 約 1/6 腿）跟蹤改善。
3. 帶載／電壓回落（42–52 V）／pct30/100 複核。
