# 停車契約板上驗證報告（2026-12-16 晚，靜止＋帶載運動）

結論先行：用戶 21:50 HKT 批准燒錄＋板上靜止驗證，21:54 擴大至帶現有負載跑軌跡。**靜止驗證全 PASS**（STOP 後 debug 手動四路全拒、faultack 無 fault 不起動、IDLE jog 保持語義確認）；**運動中 STOP PASS**（解析後約 62 ms 首個 BM 四路 OUT=0、其後 8 秒＋遲到命令零復活、合法新計劃重啟完成）；**pause/resume PASS**（解析後約 57 ms 切零、PAUSED 手動被拒、resume 重規劃完成全程）。純默認帶載回歸 panel/Chi/Small 各一輪全部 complete、無 FAULT，逐腿判分含已知缺陷 FAIL（panel up spread_final、Chi down err_h、Small spread_final），非停車契約引入，數字逐腿列 §2。E-stop 物理按鍵、panel opcode 2/6（UART3 無注入路徑）、自動鎖腳 IR 觸發路徑、FAULT 真機路徑**未測**，不假設通過。板未關機、負載未卸，終態靜止輸出 0。

- 固件：HEAD 3ce23c6 構建，Arm GNU 13.3.1 `Debug/` `make all`＋手動 objcopy，bin 125280 B，SHA256 `a4784c2e310ea0e1d530b174de5eac7ab416059121d7abd0523648cfb5397f2d`，text 124600。經 Geek homelink-6dec20 SWD `stm32.flash_file`（帶 SHA256）stage=done，disconnect 後重發 debug flags。
- 燒錄前（舊固件 ab625102，中繼 BM）：489/994/199 輸出 0，46.93 V，pid 默認 segplan=1 happ=0 hfloor=24。
- 燒錄後 pid:1 回讀無漂移：kp_v=0.0028 ki_v=0.0074 kp_h/ki_h/kp_t/ki_t=0，lead_trim_h=450 lead_trim_t=100 h_advance=450 t_done_gate=1 tgtrim=-400 hgtrim=-400 tcutrem=4 vdownbias=10 vdownmech=1 hdelay=-300 hdelaycont=0 hdelaydn=1.00 tdelay=0 trimscale=1 segplan=1 happ=0 hfloor=24。
- 證據：中繼 capture（`captures/pre-flash5.log`、`static1.log`、`m1-panel.log`、`m2-chi.log`、`m3-small.log`、`motion-stop.log`、`motion-pause.log`，證據目錄 `stop-contract-board-2026-12-16/`）；TF segment-per-test：靜止段 3228、panel 3229、Chi 3230、Small 3231、運動 STOP 3232、pause 3233，收尾 rotate 至 3234。TF 未全量拉取（規則先問用戶），判分以中繼重建＋host panel_score.py 雙口徑，SCORE mismatch=0。
- 抽查/全查：靜止與運動 STOP/pause 的 BM 輸出**全查**（script 逐 BM 掃非零輸出與位置漂移，異常即 stop 中止）；回歸逐腿 host 計分全查；TF 段內容未逐段解析（抽查級：段號/字節/rotate 回執），明示。
- 中繼：session 已 idle 關閉，mint 新 token 寫 token file＋重啟同一 bridge unit 讀新 token＋新 epoch 重開（token 不入報告/commit）；bridge 曾 CLOSE-WAIT wedge，重啟同一 unit 後 3333/3335 listening，未啟第二個 bridge。命令傳遞延遲實測約 0.44–0.51 s（見 §3），屬 relay 路徑非固件。
- 電壓全程約 46.92–46.93 V（BMS），負載重量未知（用戶未提供），結論限此帶載條件。

## 1. 靜止驗證（TF 段 3228，captures/static1.log）

起點 489/994/199 輸出 0。逐項（BM 全查，每步 14–60 個 BM）：

| 步驟 | 命令 | 結果 |
|---|---|---|
| IDLE jog 保持 | `ver:5`（低於 VER 最小啟動 10）約 0.45 s 後 `ver:0` | BM 出現 1 tick V OUT=5.0（保持語義確認，舊行為每 tick 覆寫 0 已改），H/T 恒 0，位置漂移 1 count，切零後 OUT 恒 0。PASS |
| faultack 無 fault | `faultack:1` | 回 `uart faultack 0`，不起動，BM 非零 0，漂移 0。PASS |
| STOP | `stop:1` | `uart stop`/`stop target`，BM 非零 0。PASS |
| STOP 後 debug 直寫 | `ver:50` `hor:50` `til:50` `lat:50` `ver:-50` `lat:-100` 逐條 | 每條均回 `manual output refused: stop contract`，BM OUT 恒 0，漂移 0。PASS（LATCH 不在 BM 欄位，證據為拒絕回覆行＋同閘 V/H/T BM 全查，電氣輸出未直接量測） |
| 遲到/timer | 靜置 6 s（60 BM） | 非零 0，無 `locking foot` 行，漂移 ≤1。PASS |
| pause 後手動 | `run:0` 後 `ver:50` | 仍拒絕，BM 非零 0。PASS |
| 重複 STOP＋ack 後手動 | `stop:1`、`faultack:1`（回 0）後 `ver:50` | 仍拒絕。PASS |

終態 489/994/199 輸出 0，46.93 V，無 FAULT。

未測：panel opcode 2 手動（含 LATCH）與 opcode 6 真 STOP——panel 走 UART3，中繼只有 UART1 debug 通道，無注入路徑，用戶不在場；host 接線斷言已覆蓋（前報告 §2）。自動鎖腳 IR 觸發路徑——IR 未觸發（全程無 `locking foot` 行），STOP 後 6 s 無自行通電證據成立，但觸發時被拒未實測。E-stop 物理按鍵未測。FAULT 真機路徑未人為製造（不批准斷編碼器），faultack 只驗無 fault 分支。

## 2. 純默認帶載回歸（segplan=1 happ=0 hfloor=24，speed 50/50）

每輪 segment-per-test、relay 計分、valid=True、BM 缺口 ≤167 ms、SCORE mismatch=0、final_static_out0=True、無 FAULT。判分雙口徑（oracle_rev 主判／oracle_old 並列），scorer_version=panel-score-2026-12-16-evidence-v1。

| 輪次（TF 段） | 腿 | delay_rev ms | CV | jerk | pause_rev | spread_final ms | anch h/t | hold h/t | err V/H/T | REV | 失敗門 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| m1-panel（3229） | up | 397 | 0.026 | 127 | 0 | 1548 | 0/8 | 0/8 | -13/-8/+2 | FAIL | spread_final（已知 happ 缺陷） |
| m1-panel（3229） | down | 300 | 0.031 | 342 | 0 | vacuous | 0/4 | 0/4 | -80/+27/-1 | PASS | — |
| m2-chi（3230） | up | 279 | 0.048 | 328 | 0 | vacuous | 11.5/31 | 23/18 | -7/-23/-18 | PASS | — |
| m2-chi（3230） | down | 300 | 0.067 | 541 | 0 | vacuous | 24.5/43.5 | 24.5/17 | -89/+34/+17 | FAIL | landing（err_h +34，容差 ±30） |
| m3-small（3231） | up | 296 | 0.023 | 197 | 0 | 5307 | 7/20 | vacuous | -30/-46/+5 | FAIL | landing＋spread_final（已知） |
| m3-small（3231） | down | 300 | 0.074 | 389 | 0 | 5307 | 17/16 | vacuous | +9/-21/0 | FAIL | spread_final（已知） |

三輪 outcome=complete attempts=1；Chi 1 條、Small 2 條 TERMINAL WARN H overshoot。FAIL 均為既有散布/已知缺陷形態（hfloor 帶載報告同類），無新增 FAULT/stall/復活；n=1 只作回歸篩選，不作採納結論。home 階段 needle 命中瞬間 H OUT 非零（panel +15、Chi -15、Small -22）為既有推進時序，終態恒 0。

## 3. 運動中 STOP（TF 段 3232，captures/motion-stop.log）

Small 軌跡 up 段運動中（V=1338，OUT 36.4/-74.5/-34.8）發 `stop:1`：

- 傳遞：send 至固件解析（`uart stop` 行）512 ms（relay 路徑延遲，期間 BM 間隔 289 ms）；解析後首個 BM（+62 ms）四路 OUT=0，合 spec §51.4 預算（生效後第一個 BM tick ≤100 ms 切零，阻塞/傳遞段明列不計違規）。切零前位置滑行至 1816/1545/218，停穩 1815/1530/214。
- 其後 8 s 觀察 BM 非零 0、位置不變；遲到命令 `ver:50`/`lat:50`/`hor:-50` 逐條被拒（`manual output refused: stop contract`），零復活。PASS
- 合法新命令：重新 setup（wpclear/wp/speed/stand/repeat）＋`run:1` 全程 home→stand→finish complete，終態 509/1002/199 輸出 0。PASS

## 4. Pause/resume（TF 段 3233，captures/motion-pause.log）

Small up 段運動中（V=1357，OUT 36.6/-74.5/-46.2）發 `run:0`：send 至解析 444 ms（relay 延遲，4 個 BM 仍驅動）；解析後首個 BM（+57 ms）OUT=0，停穩約 1749/1490/216。PAUSED 中 `ver:50` 被拒。`run:1` resume 以新鮮位置重規劃，stand finish→repeat finish complete，終態 508/973/198 輸出 0，無 FAULT。PASS

## 5. 殘餘風險與待批

- 未測：E-stop 物理按鍵、panel opcode 2/6 真機、自動鎖腳 IR 觸發被拒、FAULT→faultack→RUN 真機分離、CUT/hold 中 STOP、stand pause/resume 不自動起動（host 已覆蓋，板上未測）。
- relay 命令傳遞延遲約 0.44–0.51 s：運動中 STOP 的實際停車距離受傳遞延遲主導（本次 V 多行約 478 counts），固件解析後切零約 62 ms；現場急停應靠物理 E-stop/panel，不靠 relay。
- LATCH 輸出不在 BM 欄位，板上證據為拒絕回覆行；電氣量測未做。
- 回歸 FAIL 為已知缺陷/散布，happ 與 H 終端過沖專項仍待用戶拍板；本報告不作參數採納結論。
- 板終態：靜止 508/973/198 輸出 0、約 46.92 V、TF 當前段 3234、未關機、負載未卸。
