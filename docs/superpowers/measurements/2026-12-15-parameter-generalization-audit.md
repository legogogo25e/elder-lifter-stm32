# 參數泛化審計＋留出軌跡驗證（2026-12-15，Refs #4）

**一句話：控制路徑無軌跡名／ID 硬編碼（名字只在註釋），全部門控都是幾何／速度謂詞——形式上合規；但劑量泛化不成立：留出軌跡 Siu／Moon 各 2 輪全 FAIL（spread 301–2146 ms、H 落點過沖 −90..−190、V 下行落底 −90/−94），reverse Chi 1/2 輪 PASS。兩個 dv<6000 懸崖門（hdelay、vdownbias）恰好把 Moon（dv=6224，只超門 224）同 Siu（dv=7788）排除在它們本應治療的機制之外；axis_trim 固定劑量（Chi50 上行標定）命中 Siu/Moon 上行但劑量不隨幾何縮放，Siu T 仍早到 1.55–1.75 s。V 平滑 12/12 腿全過、無 FAULT、落點 T 全入容差——安全層泛化成立，同步劑量層不成立。本輪只審計＋量測，未改任何控制參數。**

用戶拍板（2026-12-15 17:37 HKT）：「因为以后有不同的轨迹要跑，参数不能绑死某一条轨迹」。規則已入項目 `AGENTS.md` §13（commit `5ad27ce`）。

## 條件與證據

- 固件：開機默認 `f1ee76a5d4288af600cb984872f570caa5e0defe3993d7620754a1beaabc0c15`，repo HEAD 審計起點 `ef01346`。開跑前 `pid:1` 讀回核對：kp_v=0.0028/ki_v=0.0074、kp_h=ki_h=kp_t=ki_t=0、mask=3、piform=0、voltage_scale=1.000、vff_up=0.945/vff_down=0.915、destep=1、tcut=1、tff_up=0.720/tff_down=0.640、tslew=0、outlp=0、htrim=450、ttrim=100、hadv=450、tgate=1、hgtrim=−400、tgtrim=−400、tcutrem=4、vdownbias=10、hdelay=−300（tdelay 默認 0，代碼核對；pid 行未印 tdelay 欄）。零 runtime 配置。
- 中繼優先（§10）：bridge unit 缺失，按 canonical copy（`workspace/esp32-muse-geek-work/systemd/`）恢復、daemon-reload＋enable，驗證 127.0.0.1:3333/3335 listening（單一 bridge）；relay session closed，按流程帶 token 重開（值不記錄），BM 流入確認（探板 6 BM/s、板中性 185/4558/127 輸出 0）。TF 備份不拉全量；segment-per-test：每輪前 `log.rotate`，TF 段 2710–2715（中性回位後 rotate 至 2716）。
- 電壓：BMS 49.51→49.46 V、SOC 80%、空載（逐輪見下表）。結論限約 49.5 V 空載；帶載／電壓回落未測。
- 計分：主機 `tools/panel_score.py` 權威（last-entry 停穩口徑），凍結門 delay≤500 ms、停頓 0、CV≤0.15、jerk≤950、停後無反向、落點 V±100/H±30/T±20、spread≤500 ms。6 輪 valid=True、BM 缺口（運動中）>200 ms 均無、tick 單調、SCORE mismatch 0——**全查**（12 腿逐腿主機計分＋板端 SCORE 交叉核對；TF 段未拉取，按 §10 中繼口徑，非 final TF test）。
- 證據目錄：`~/workspace/goals/elder-lifter-stm32-controller/hidden_files/parameter-generalization-2026-12-15/`（captures/、*-summary.json、offline_audit.py、offline.txt、offline-matrix.json、append_legs.py）。legs.csv 已入 12 腿 source_round=`holdout`（總 1318→1330）。
- WARN 處置說明：Siu/Moon 上行各 1 次 TERMINAL WARN（H overshoot，degraded 記錄、輸出歸零、軌跡繼續），V 平滑無惡化、無 FAULT；按量測目的繼續跑完並在此標明，未觸發安全 kill。跑完置中性（seg 回 89/4594/128，停 111/4593/132 輸出 0）、不關機、默認保持。

## ① 規則入檔

`AGENTS.md` 新增 §13「參數泛化規則（2026-12-15 用戶拍板）」：參數只能綁幾何／速度／電壓特徵，不得綁軌跡身份（不硬編碼軌跡名／ID）；新參數須說明門控特徵、標定來源、預期覆蓋幾何範圍及門外行為；恰好只切出標定軌跡的門檻視為過擬合嫌疑，須留出驗證或連續化後才可採納默認。commit `5ad27ce`（本報告 commit 見文末）。

## ② 門控清單審計（離線讀 `Core/Src/Actuator_Control.c` HEAD ef01346）

硬編碼核查：`grep -iw "chi|siu|moon|panel|small" Core/` —— 軌跡名**只出現在註釋**（標定出處說明），控制邏輯無軌跡名／ID 分支、無軌跡定義表（軌跡由 wp: 下發）。形式合規。以下逐項（默認值、門控實碼、標定來源、預期覆蓋、門外行為）：

| 參數 | 默認 | 門控（實碼謂詞） | 標定來源 | 預期覆蓋／門外行為 |
|---|---|---|---|---|
| axis_trim {−416,−68,+484} ms（編譯常數） | 常開 | V 上行 且 終端腿 H≤30 且 T≤20 | Chi50 上行均值偏差（2026-12-10，spec axis-offset） | 「H/T 先到、V 終端獨行」幾何類；門外 0。劑量固定不縮放 |
| htrim / ttrim | 450 / 100 ms | **無門控**（全相位加性） | 49.15–49.75 V 多幾何殘差（spec §16/§35） | 全幾何；無門外 |
| hgtrim / tgtrim | −400 / −400 ms | dv≥8000 且 t_raw≥9000（長相位） | panel ABAB（spec §33/§34） | 長相位類；門外 0 |
| tcutrem | 4 counts | 同長相位門，T 終端 cut 固定 rem | panel T 尾部（spec §36） | 同上；門外回原 cut 公式 |
| hadv | 450 ms | V 上行 且 H 終端腿 ≥1400 | panel 上行 cap 區穿越（spec §17） | H 終端長腿上行；門外 0 |
| hdelay | −300 ms | dv<6000 且 H 路徑≥4000 且 pct≥50（extend 後） | Chi50 H 早到（spec §38，49.95–50.15 V） | 中 dv 長 H 路徑 ≥50% 類；門外 0 |
| tdelay | 0（未採納，工具保留） | V 上行 且 dv<6000 且 H 路徑≥4000 且 T 路徑≥150 且 pct>50 | Chi100 上行（spec §39，不採納） | 默認關閉，tick 等價 |
| vdownbias | 10 counts | 相位 V 下行 且 dv<6000 且 rem∈[−100,2000]（終端資格＋cut bias） | Chi 下行落底（spec §37） | 短 dv V 下行；門外 cap/cut 不合資格（原行為） |
| tgate | 1 | 運行時謂詞：T stall done 只在終端合資格時（非幾何門） | panel 上行 T 早 latch（spec §19/§21） | 全幾何；非終端 HOLD |
| kp_v/ki_v（mask=3） | 0.0028 / 0.0074 | 無門控（啟動窗／終端凍結等運行時規則） | 速度精度標定 53.5 V（§12 首例） | 全幾何 V 軸；H/T 增益 0 惰性 |
| vff_up/down | 0.945 / 0.915 | 方向分檔，無幾何門 | V 前饋重標定（spec §27） | 全幾何 |
| tcut＋tff_up/down | 1；0.72 / 0.64 | 相位 T 路徑（seg 路徑不縮放） | T 階梯免疫（spec §32，Chi 均值 duty） | 全相位幾何 |
| destep | 1.0 | V/H 位置 P 項（tcut 時含 T err_along）；cut/終端用原始值 | 編碼器階梯回放（spec §29） | 全幾何 |
| lead 模型 ph_approach_offset | 迴歸係數編譯常數 | 連續函數（方向／路徑／終端腿／v_ref／pct），lead 鉗制 H[−2000,5200] T[−1700,1700] | panel F/G/H＋Chi 30/50/100＋Small 50 擬合（replay_lead） | 全相位幾何；退化相位（t_raw<2000 或 dv<1000 或 vV<250 或 V 路徑>dv+200）回退 seg 路徑 |
| 終端 cap/cut 常數（V/H/T low/k/zone/coast/bias、a4 地板 22/34） | 編譯常數 | rem 區間＋方向＋速度檔縮放 | 2026-12-08 落點標定（Chi/panel 類） | 全幾何（終端合資格時） |
| voltage_scale / tslew / outlp | 1.0 / 0 / 0 | —（關閉） | 未採納工具 | tick 等價 |

數據集覆蓋事實：legs.csv 1318 腿（審計前）只有 panel 604、chi50 630、chi100 34、chi30 8、small 42——**Siu/Moon/reverse Chi 從未入集**，全部劑量標定宇宙 = 3 種幾何（panel/Chi/Small）。

### 命中矩陣（離線複算 ph_plan 幾何，24 條軌跡腿）

幾何特徵（dv／H 路徑／T 路徑／t_raw／H 終端腿）：panel50 12080/11426/323/12696/5403(上)；chi 3921/4571/208/5079(50%)/0(上)；small50 2500/2500/140/2778/1500(上)；siu50 7788/3499/120/5563/2(上)；moon50 6224/4203/191/4670/1(上)；revchi50 同 Chi 鏡像；tilt-heavy／H-long 為退化相位（dv=0）回退 seg 路徑，相位門全不適用。

| 門 | 命中（/24） | 命中者 | 門檻與相鄰幾何距離 |
|---|---|---|---|
| axis_trim | 7 | chi30/50/100 上、siu 上、moon 上、revchi 下（=Chi 上） | 終端腿≤容差：Chi 0/0、Siu 2/0、Moon 1/0——幾何類真共享，但劑量在 dv=3921 標定、命中 dv=6224/7788 未縮放 |
| hgtrim/tgtrim/tcutrem | 2 | 僅 panel 上/下 | dv≥8000：panel 12080，次高 Siu 7788（差 −212）；t_raw≥9000：panel 12696，次高 chi30 8311。**恰好只切出 panel 一條**，§13 過擬合嫌疑（設計意圖即長相位，但覆蓋未證） |
| hadv | 6 | panel 上、small 上、H-long（退化，不適用） | legH≥1400：small 上 1500（只超 100）、panel 5403；Siu/Moon 下行 legH 3496/4201 但 V 下行排除 |
| hdelay | 10 | chi50/100、revchi（雙腿）、H-long（退化） | dv<6000：Chi 3921，Moon 6224 **只超 224（3.7%）被排除**，Siu 7788 排除；H 路徑≥4000：Moon 4203（超 203）、Siu 3499（差 −501）、Small 2500 |
| tdelay（關） | 1 | 僅 chi100 上 | 未採納，無風險 |
| vdownbias（資格） | 16 | chi/small/revchi＋退化類 | dv<6000 同懸崖：Moon/Siu 下行被排除（見③落底實測） |
| htrim/ttrim、tgate、kp_v、vff、tff、destep | 全 | — | 無幾何門，劑量在 3 幾何標定、外推未證 |

## ③ 留出軌跡驗證（上板，純默認，50/50，空載）

軌跡定義（驗收計劃 `2026-12-03-acceptance-tdd-plan.md`）：Siu (94,6098,185)→(94,2527,185)→(3139,2526,305)→(7882,2524,305)（原 duty40，本輪以標準篩選 50/50 跑，pct=40 時 hdelay pct 門亦不命中、結論方向不變）；Moon (90,6103,109)→(90,1822,109)→(4758,1821,300)→(6314,1820,300)；reverse Chi 為計劃既有定義 (4010,23,336)→(863,23,336)→(88,26,128)→(89,4594,128)（Chi 路徑反向；其「上行腿」實為 V 下行方向，下表標 leg1/leg2）。H 起點 6098/6103 超 H 上限 6023，落點按鉗制有效口徑（tgt 6023）。下發走既有 wp:/speed:/stand:0/repeat:1/run:1 流程。revchi 第 2 輪 PHASE n=2（task pointer 狀態使相位錨點少一個，幾何略異，t_raw=5104），如實記錄。

逐腿數據（主機計分 last-entry；err=V/H/T；門：D=delay、P=停頓、CV、J=jerk、R=停後反向、L=落點、S=spread）：

| 輪/腿 | TF段 | BMS V | delay | CV | jerk | 停頓 | spread | H−V | T−V | err V/H/T | 失敗門 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| siu-1 上 | 2710 | 49.51 | 400 | 0.016 | 157 | 0 | 1553 | −652 | −1553 | −16/−107/−3 | L(H) S |
| siu-1 下 | 2710 | 49.51 | 389 | 0.033 | 353 | 0 | 1956 | −1461 | −1956 | −94/−6/−2 | S |
| siu-2 上 | 2711 | 49.49 | 500 | 0.017 | 162 | 0 | 1748 | −752 | −1748 | +33/−90/−5 | L(H) S |
| siu-2 下 | 2711 | 49.49 | 290 | 0.027 | 198 | 0 | 2053 | −1653 | −2053 | −94/−11/−1 | S |
| moon-1 上 | 2712 | 49.48 | 499 | 0.011 | 91 | 0 | 301 | −301 | −201 | +13/−189/+2 | L(H) |
| moon-2 上 | 2713 | 49.48 | 399 | 0.016 | 123 | 0 | 390 | −390 | −200 | +31/−190/0 | L(H) |
| moon-1 下 | 2712 | 49.48 | 290 | 0.041 | 196 | 0 | 1052 | −1052 | −552 | −90/−14/+3 | S |
| moon-2 下 | 2713 | 49.48 | 390 | 0.043 | 234 | 0 | 1052 | −1052 | −947 | −90/−3/+8 | S |
| revchi-1 leg1(V下) | 2714 | 49.46 | 390 | 0.063 | 151 | 0 | 452 | −452 | −452 | +43/−13/+4 | — PASS |
| revchi-1 leg2(V上) | 2714 | 49.46 | 399 | 0.016 | 95 | 0 | 400 | +309 | +400 | −6/−23/−5 | — PASS |
| revchi-2 leg1(V下) | 2715 | 49.46 | 376 | 0.058 | 177 | 0 | 1152 | +601 | −551 | +41/+10/+1 | S |
| revchi-2 leg2(V上) | 2715 | 49.46 | 399 | 0.018 | 73 | 0 | 209 | +209 | 0 | +17/−23/−4 | — PASS |

實際命中門控 vs ②預測：完全一致。Siu 上 PHASE leadV=−416（axis_trim 命中）leadH=−706 leadT=+338，t_raw=5498；Moon 上 leadV=−416 leadH=−649 leadT=+249；Siu/Moon 下 leadV=0、leadT 鉗制上限 1700/1500、extend 3465/4028（lead 模型把 T 提前到鉗制仍早到 0.55–1.96 s）；revchi leg2 leadV=−416（axis_trim＋hdelay 命中，同 Chi 上）。hdelay/hgtrim/tgtrim/tcutrem/hadv/vdownbias 在 Siu/Moon 均未命中，與矩陣預測同。

關鍵機制對照：
- **vdownbias 懸崖實證**：Siu/Moon 下行 V err −94/−94/−90/−90（落到 V=0 硬底）——正是 spec §37 在 Chi 修掉的「終端腿反向→cap/cut 不合資格→落底」機制，只因 dv≥6000 被門外。Moon dv 只超門 224。
- **hdelay 懸崖實證**：Moon 下行 H−V=−1052×2、上行 −301/−390，Siu H−V −652..−1653——H 早到系統性存在，門因 dv（Moon）／H 路徑（Siu 3499<4000）雙雙排除。
- **axis_trim 劑量不縮放**：Siu 上 T−V −1553/−1748（+484 劑量後仍早 1.6 s 級）；Moon 上 spread 過門（301/390）但 H 落點 −189/−190 過沖 FAIL。固定劑量在 dv 1.6–2.0 倍幾何上不成立。
- **H 終端過沖新失敗模式**：Siu/Moon 上行 H 終端腿≈0–2 counts（H 早已到終值附近），H 落點 −90..−190（越過目標）＋TERMINAL WARN overshoot 4/4 上行腿；Chi 同類幾何 H err 在容差內。H cap/cut 終端資格在 legH≈0 幾何下的行為未被標定覆蓋。
- 安全層：V delay/CV/jerk/停頓/停後反向 12/12 過；T 落點 12/12 入容差（|err|≤8）；無 FAULT。V 巡航誤差上行 −2.2..+2.0%、下行 +5.6..+10.9%（revchi leg1 V 下行 +10.3/+10.9%），vff_down/kp_v 在留出幾何下行偏快。

## ④ 逐參數判定與修復建議（只建議，不實施）

| 參數 | 判定 | 依據 |
|---|---|---|
| 硬編碼／門控形式 | **成立** | 無軌跡身份分支；謂詞全幾何/速度 |
| tgate、destep、tcut/tff、kp_v/ki_v、vff（上行） | 成立（限 49.5 V 空載） | V 平滑 12/12、T 落點 12/12、無 FAULT/WARN（T 側） |
| vff_down | 部分 | 留出下行巡航 +5.6..+10.9% 偏快 |
| htrim/ttrim（無門） | 部分 | 全幾何生效但留出 H/T 全面早到，劑量疑似對中 dv 幾何過提前 |
| axis_trim | **不成立**（劑量） | 命中類正確、固定劑量不隨 dv/t_phase 縮放，Siu 差 1.6 s 級 |
| hdelay | **不成立**（門） | dv<6000 懸崖排除 Moon（超 224）；H 路徑門排除 Siu；機制在門外實證存在 |
| vdownbias | **不成立**（門） | 同懸崖；落底機制在門外 4/4 復現 |
| hgtrim/tgtrim/tcutrem | 未證（過擬合嫌疑） | 只切出 panel；無留出命中，劑量對 dv>8000 其他幾何未量 |
| hadv | 未證 | 留出未命中（方向/腿長），small 上 1500 貼門 1400 |
| lead 模型 | 部分→不成立（外推） | Siu/Moon 下 leadT 鉗制 1500–1700 仍早到；擬合宇宙無此幾何類 |
| tdelay（關） | 不適用 | 未採納，保留工具 |

修復建議排序（連續化優先於放寬門檻）：
1. **vdownbias 改機制門**：資格條件改綁「V 終端腿方向與接近方向相反」（機制本身）而非 dv<6000；劑量 10 counts 與幾何無關，可先行。此為最乾淨的一項。
2. **hdelay 劑量連續化**：去掉 dv 懸崖，劑量按 H 路徑／pct 連續縮放（或併入 lead 模型 H offset 修正項），以 Siu/Moon/Chi/Small/panel 五幾何離線回放定形，再 ABAB＋留出保護腿。
3. **axis_trim 劑量縮放或併入 lead 模型**：劑量隨 t_phase／dv 縮放，或把「legH/legT≈0」類 offset 寫成 lead 模型特徵項重擬合（含 Siu/Moon 新數據）；固定三元組退役。
4. **H 終端過沖專項**：legH≈0 時 H cap/cut 資格與 cut 閾值診斷（捕獲級分解 rem/速度/滑行），先診斷後劑量——Moon −190 是落點安全門失敗，優先級高於 spread。
5. **長相位門連續化**：hg/tg/tcutrem 劑量在 dv 6000–9000／t_raw 區間斜坡接入，避免 panel 專屬階躍；新幾何（dv≈8000 類）量測後定形。
6. **流程**：往後每項採納 ABAB 固定加 1 條留出保護腿（Siu 或 Moon 輪換），§13 覆蓋聲明寫入 spec；legs.csv 已含 holdout 12 腿作基線。

下一步建議：先做第 1 項（機制門，改動最小、證據最硬）立項預註冊；第 4 項診斷可並行離線。板現中性靜止（111/4593/132、輸出 0）、未關機、默認保持、TF 段 2716。
