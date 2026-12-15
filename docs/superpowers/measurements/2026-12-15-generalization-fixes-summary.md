# 參數泛化修復三項總報告（2026-12-15，中繼口徑，Refs #4）

**一句話：用戶 2026-12-15 拍板「参数不能绑死某一条轨迹」後審計判劑量泛化不成立，三項修復全做完——①vdownbias 機制門採納（vdownmech=1）、②hdelay 連續化不採納（主判強改善但 err_h 保護未過，代碼默認關留工具）、③axis_trim 劑量縮放採納（trimscale=1）。留出複跑（純默認採納版 582fa7d7…，48.48–48.50 V 空載）對照審計期（49.46–49.51 V）：Siu spread 上 1553–1748→1347–1357、下 1956–2053→2548–2549（下行 T 綁定未解且數字較審計期大，電壓/停穩口徑背景不同，見下）；Moon 上 spread 301/390→100/301、err_h -189/-190→-320/-163（過沖仍在、散布大），下 spread 1052×2→1247/1253；reverse Chi 1/2 輪 PASS→2/2 輪 PASS（spread 341/396、351/109）。V 落硬底機制已消除（Siu/Moon 下 err_v 審計 -90..-94→複跑 +23..+40），安全層（V 平滑/落點 V/T/停後反向）全程成立；同步劑量層部分修復，Moon/Siu 下行 T 早到（T−V 約 -1250/-2550）與 H 終端過沖仍為綁定失敗，屬 lead 模型/H 終端資格下一項。**

## 三項判定總覽

| 項 | 改造 | 主判數字 | 判定 | 現行默認 |
|---|---|---|---|---|
| ① vdownbias 機制門（spec §40） | dv<6000 懸崖→終端腿 delta≥-100 機制門，劑量 10 不變 | Moon+Siu 下 err_v 中位 -92→+43.5，落硬底 12/12→0/12，Chi/panel 非劣 | **採納**（jerk 偏差明示，見①報告） | vdownmech=1，固件 e85ba863… 起 |
| ② hdelay 連續化（spec §41） | 懸崖門→dv/方向/pathH/pct 連續劑量 | Moon+Siu \|H−V\| 852→556（Step2 1002→326），但 err_h 惡化 39/31>30 保護未過 | **不採納**（預註冊任一未過不採納，不事後改門） | hdelay=-300 懸崖門；hdelaycont=0/hdelaydn=1.0 留工具 |
| ③ axis_trim 劑量縮放（spec §42） | htrim/ttrim+門控 axis H/T trim × f(dv,pct) 連續縮放 | panel \|H−V\| 373→95，留出 \|H−V\| 902→726、\|T−V\| 1402→1152，err_h 反改善 | **採納** | trimscale=1，固件 582fa7d7… |

交互：①移位 Moon/Siu 下 V 停穩後，②③劑量預算均用①後基線重算，未沿用審計期數字。②證明 H 參考延後與 err_h 過沖耦合（延後 530–690 ms→惡化約 35 counts）；③H 延後劑量較小（141–304 ms）且同步延後 T，err_h 未惡化反改善——耦合是劑量/路徑相關，非無條件。③採納後 panel H/T 對齊大幅改善，②連續函數可在 H 終端過沖診斷後原樣重測（或上行斜率下調換 err_h 餘量）；③後 Moon/Siu 下 T−V 仍約 -1200/-2300，hdelay 連續化即使採納也不解下行 spread 綁定。

偏差明示彙總：①jerk>950 3/120 腿在門等效路徑、kill 字面觸發，按安全門實質判定採納待追認；②err_h 保護兩輪一致未過（39/31>30）＋Step2 Chi spread 保護未過（123>100，劑量等同路徑散布），不採納；③jerk>950 6/96 腿兩臂背景事件（V 參考等同）、A 臂 delay 501 邊際 1 腿。作廢重跑：①1 輪、②4 輪、③1 輪（航點命令丟失類），均保留 invalid 標記不入數據集。

## 留出複跑對照（純默認，Siu/Moon/reverse Chi 各 2 輪，50/50）

審計期固件 f1ee76a5…（49.46–49.51 V，TF 2710–2715）vs 複跑固件 582fa7d7…（vdownmech=1＋trimscale=1，48.48–48.50 V，TF 2948–2953）。電壓差約 1 V，H−V 對電壓斜率約 -150 ms/V（②離線），跨期數字對照含電壓背景，不作單變量歸因；同日 ABAB 數字為各項判定依據。

| 腿 | 審計期 spread / H−V / T−V / err V/H/T | 複跑 spread / H−V / T−V / err V/H/T |
|---|---|---|
| Siu 上 ×2 | 1553/1748、-652/-752、-1553/-1748、err_h -107/-90 | 1357/1347、-556/-452、-1357/-1347、err_h -87/-88 |
| Siu 下 ×2 | 1956/2053、-1461/-1653、-1956/-2053、err_v -94/-94 | 2548/2549、-1953/-1954、-2548/-2549、err_v +23/+27 |
| Moon 上 ×2 | 301/390、-301/-390、-201/-200、err_h -189/-190 | 100/301、-100/-301、0/-200、err_h -320/-163 |
| Moon 下 ×2 | 1052/1052、-1052/-1052、-552/-947、err_v -90/-90 | 1247/1253、-952/-1253、-1247/-1253、err_v +31/+40 |
| revchi leg1（V下）×2 | 452/1152（1/2 輪 PASS） | 341/351（2/2 PASS） |
| revchi leg2（V上）×2 | 400/209 | 396/109 |

讀法：V 落硬底消除（①）、Siu/Moon 上行同步與 err_h 中位改善（③，Moon 上單腿 err_h -320 極端仍在）、revchi 由 1/2→2/2 PASS；Moon/Siu 下行 spread 未改善（T 早到綁定，H 延後劑量②未採納、③下行 T 劑量僅 +37/+50），Siu 下數字較審計期大約 500 ms，含電壓低約 1 V 與①V 早停移位背景——下行同步是明確的下一項（lead 模型 T offset 重擬合含 Siu/Moon 數據，或 H 終端過沖診斷後重測②）。

## 現行默認與證據

現行固件 `582fa7d7a3d0d36689260e958b68ef04a8aa42285ccf1fb8e1e208eac3f2c037`（116496 B）：kp_v=0.0028/ki_v=0.0074、mask=3、vff 0.945/0.915、destep=1、tcut=1、tff 0.72/0.64、htrim=450、ttrim=100、hadv=450、tgate=1、hgtrim/tgtrim=-400、tcutrem=4、vdownbias=10、vdownmech=1、hdelay=-300、hdelaycont=0、tdelay=0、trimscale=1。數據集 legs.csv 1776 腿（審計 1330→①1460→②1660→③1776）。報告：審計 `2026-12-15-parameter-generalization-audit.md`、①`2026-12-15-vdownbias-mechanism-gate.md`、②`2026-12-15-hdelay-continuous.md`、③`2026-12-15-axis-trim-scaling.md`；證據目錄 hidden_files/ 下 parameter-generalization-/vdownbias-mechanism-gate-/hdelay-continuous-/axis-trim-scaling-2026-12-15/。板置中性靜止（1897/6024/158、輸出 0）、未關機。結論限實測電壓（48.5–49.5 V 三項 ABAB 區間）空載；帶載/電壓回落/pct≠50/中間 dv 幾何未測，複核另排。

下一步建議（按綁定項排序）：1) H 終端過沖專項診斷（legH≈0 cap/cut 資格，參考提前量作協變量）——解 err_h 後重測②連續化；2) lead 模型 T offset 含 Siu/Moon 數據重擬合，治下行 T 早到；3) 長相位門（hg/tg/tcutrem）連續化，panel 專屬階躍改斜坡；4) 每項採納 ABAB 固定加留出保護腿（本三項已實踐）。
