# 停車契約＋scorer 證據門實施報告（2026-12-16 晚，host 驗證）

結論先行：用戶 2026-12-16 21:42 HKT 拍板嚴格版兩格已落實到代碼＋host 測試——①LATCH 納入四路斷輸出，STOP/FAULT/E-stop/Pause 後自動鎖腳不得自行通電；②FAULT 確認（`faultack:1`）與下一次 RUN 分成兩個事件，確認只解鎖、不起動。Scorer 三態證據門已實施，假 PASS 路徑（缺 FinishMotion reverse 零值預設通過）已封。**本階段未燒錄、未上板、未跑運動、未動負載、未關機**；板上仍為舊固件 ab625102（基線 4e60db0），其 STOP 缺口已知，只作離線對照、**不作可運動回滾**。新代碼須經用戶批准板上靜止驗證（§5）後才可燒錄使用。

- 基線：HEAD ad32155（review brief），固件 ab625102，默認 segplan=1 happ=0 hfloor=24（本次未動控制參數/計劃器/lead-trim/默認）。
- 預註冊：spec §51 停車契約＋§52 scorer 三態（commit dae174e，實施前寫死）。
- 實施 commits：86c36b6（停車授權門）、ad44ac0（CRLF/LF 換行恢復，內容不變）、bcf5b7c（scorer 三態）、cc70860（Motor_PWM_output 直寫 CCR 受閘）。全部 push 後遠端逐字節 diff 核對一致。
- 抽查/全查：host 測試全查（全量 discover）；代碼寫入口全查（grep 全部 Motor_Set_Output/Motor_Stop/TIM3 CCR 呼叫點逐一歸類，見 §2 表）；板上數據未測（未上板），無 TF 段號可引，不補造。

## 1. 停車契約落實清單（spec §51）

授權門純邏輯狀態機（Actuator_Control.c marker block，host 逐字抽取測試）：狀態 IDLE/RUNNING/PAUSED/STOPPED/FAULT/ESTOP × 來源 plan/manual/debug/auto-lock。不變式：STOP/Pause/FAULT/E-stop 生效至下一個獲准且成功建新計劃的新運動之間，V/H/T/LATCH 不得收到非零寫入；零寫入永遠允許。

| 項目 | 落實 |
|---|---|
| STOP 撤銷活動計劃 | `ActuatorSystem_Stop()` 清 `b1_plan_ok`/phase/segplan/CUT-重驅-hold 殘留/redrive budget/stall 鎖存，四路寫 0（含 LATCH）；10 Hz Update 只在 RUNNING＋有計劃時寫 duty，否則只感測不寫 |
| Motor 最後防線 | `Motor_Set_Output` 未授權非零鉗 0；死代碼 `Motor_PWM_output` 直寫 CCR 逐通道受閘 |
| Panel opcode 6 | 改接入真正 STOP（Task_Move_Stop），不再只 Motor_Stop |
| Panel opcode 2 手動（含 LATCH） | 經受閘 `Actuator_Manual_Output`；RUNNING/PAUSED/STOPPED/FAULT/ESTOP 非零拒絕 |
| Debug ver:/hor:/til:/lat: 直寫 | 同上受閘入口，無直寫 Motor |
| 自動鎖腳（1 Hz，LATCH −100 五秒） | 經 `Actuator_Auto_Lock_Output`，只 IDLE 可通電；停車後不得自行通電（嚴格格①） |
| FAULT 鎖存與確認分離 | STOP 不再清 FAULT；`faultack:1` 只解鎖至 STOPPED、零輸出；之後須另行 RUN＋新計劃成功（嚴格格②） |
| E-stop | 按鍵事件＋Update 電平輪詢；按住撤銷計劃四路 0，按住期間全拒；放開只到 STOPPED，不自動恢復 |
| Pause/resume | 撤銷活動計劃、保留任務資料（pointer/repeat/stand/timer 凍結）；home/up/down/stand 皆可 pause；stand resume 回等待、計時走完只到 stand-finish，不自動起動 down；resume 以新鮮位置重規劃（一次性 arm，未 arm 的遲到命令在 PAUSED 被拒） |
| SOS | STOP＋退出 task 至 IDLE、repeat 清除，聲光保留 |
| Repeat timer | pause 凍結、STOP/FAULT 清除，只推進仍有效任務；到期不推進已撤銷任務 |
| 規劃拒絕 | SetTarget/SetPhase 成功建計劃後才入 MOVING；拒絕撤銷舊計劃/舊狀態、輸出 0，task 退出（phase 有界重試期間輸出恒 0、pause 保留） |
| 合法新命令正例 | STOP/ack/estop 放開後新計劃成功→RUNNING，計劃 duty 放行（測試覆蓋） |
| 停車預算定義 | 命令接收至四路 PWM 全 0，含約 50 ms V 阻塞段不扣除；板上判讀生效後第一個 BM tick（≤100 ms）四路 OUT=0 且恒 0（spec §51.4，待板上量測） |

## 2. 寫入口全查（grep 歸類）

全部 `Motor_Set_Output` 呼叫點：Actuator_Control 計劃 duty（Update 受閘）、sg_zero_all 四路零、manual 受閘入口、auto-lock 受閘入口、HandleSystemError LATCH 零。Panel/Debug/Lifter_Main 無直寫 Motor。`Motor_Stop` 只清零。`Motor_Position_Limiter` 只清零 CCR。`Motor_PWM_output` 無呼叫者、已受閘。UART 排隊命令在 STOP 後才被解析者，固件無法分辨其發出時刻——若為新計劃命令會被當作新命令處理（見殘餘風險）。

## 3. Host 測試數字

| 測試 | 結果 |
|---|---|
| tools/test_stop_contract.py（新增） | RED 8 fail＋1 error → GREEN 11 tests OK；擷取每次 motor 寫入次序，覆蓋運動中 STOP→timer/遲到命令→後續 ticks、重複 STOP、規劃拒絕、合法新計劃、pause 未 arm 拒絕/resume、FAULT 後 STOP 不清/ack 不起動/RUN 分離、E-stop 按住/放開、finish、stand pause/resume 不自動起動、零寫入；接線斷言跨 task→actuator→Motor/Panel/Debug/Main |
| tools/test_scorer_evidence.py（新增） | RED 11 errors → GREEN 11 tests OK（見 §4） |
| 全量 unittest discover tools/test_*.py | **483 tests OK**（基線 461＋新增 22） |
| tools/test_replay_gated.py（獨立腳本，非 unittest） | 8 PASS／**5 FAIL 缺 fixture**（test_old_reproduces_failure、test_old_duty_agreement、test_new_R1_R9、test_new_no_fault_on_round6、test_retention_log_gate，FileNotFoundError）；此 5 項未覆蓋、明列不吞，腳本 exit 0 假綠為既有問題未改 |
| 交叉編譯 | Arm GNU 13.3.1 Debug `make all` 成功（text 124600），僅構建驗證，未生成/未燒錄 bin 入板 |

## 4. Scorer 三態回歸結果（spec §52）

輸出新增 `scorer_version=panel-score-2026-12-16-evidence-v1`、逐腿 `verdict`＋逐門 `gate_evidence`、`home_result`、`run_verdict`；舊 oracle_old/oracle_rev pass 布林過渡期並排。門值/判分順序不變，向前生效，2121 腿歷史不回溯改判，揀選重算須標 scorer_version。

| 回歸項 | 結果 |
|---|---|
| 完整 PASS | PASS（anch vacuous 明示，舊 pass 並排） |
| 已知 FAIL（落點超容差） | FAIL |
| 只有截斷（無 FinishMotion） | INCONCLUSIVE（reverse 不再零值預設通過） |
| 先硬違規（delay 2000 ms）再截斷 | FAIL 保留（reverse INCONCLUSIVE 不降級） |
| 缺第三軸 settle | landing/spread_final INCONCLUSIVE（非 vacuous） |
| 真單軸 | spread_final VACUOUS 明示，可 PASS |
| CV 巡航樣本 19／20 | 19 INCONCLUSIVE／20 可判（超門 FAIL、未行 VACUOUS） |
| 跨窗 pause（跨計劃段界） | pause FAIL |
| Hold 有段缺樣本 | hold_h INCONCLUSIVE（非 vacuous） |
| Home 卡停未開始 up | home_result INCONCLUSIVE＋run INCONCLUSIVE |
| Home 正常＋up PASS | home_result PASS（獨立）、run PASS |

## 5. 待批板上靜止驗證步驟（未執行，須用戶批准後）

前置：負載處理/支撐由用戶現場決定；先只讀確認板靜止輸出 0、電壓、無 FAULT；燒錄新固件後 pid 回讀默認 segplan=1 happ=0 hfloor=24。靜止驗證（不跑軌跡）：①debug `stop:1` 後 ver:/lat: 非零命令應被拒、BM OUT 恒 0；②panel opcode 6 後 opcode 2 手動應被拒；③自動鎖腳在 STOP 後不通電（IR 觸發觀察 LATCH OUT=0）；④E-stop 按住/放開後不自動運動；⑤FAULT 路徑只在可控條件下驗（不人為斷編碼器，除非用戶批准），驗 faultack 只解鎖不起動、其後 RUN 才動。運動驗證（pause/resume、stand、CUT/hold 中 STOP、停車預算 BM 量測）另行批准、分批匯報。舊固件 ab625102 不作可運動回滾；如需回退只能停機處理。

## 6. 殘餘風險與未測項

- 未上板：授權門與真機時序（UART/panel 按鍵事件次序、E-stop 輪詢、printf 阻塞）未實測；停車預算 50 ms 阻塞只定量測口徑，未量測。
- UART 排隊命令時刻不可分辨：STOP 前已入緩衝、STOP 後才解析的新計劃命令會被當新命令；task 層排隊推進已撤銷，串口層靠操作者紀律。
- Panel 無 FAULT 確認 opcode：確認目前只有 debug `faultack:1`；panel 用家遇 FAULT 須經 debug 通道確認，是否加 panel opcode 待用戶拍板。
- 手動 jog 在 IDLE 現在會保持輸出（Update 不再每 tick 寫 0 覆蓋），與舊行為不同；板上靜止驗證須確認手動語義符合預期，位置限位器仍在。
- 自動鎖腳被拒後 flag 已置位，IR 未清除前不重試鎖腳（嚴格契約的預期行為，現場須知）。
- Scorer：hold/anch 部分覆蓋窗判 INCONCLUSIVE（不以部分中位判 FAIL）；板端 SCORE 仍舊口徑，host 為權威不變。
- test_replay_gated 5 項缺 fixture 未覆蓋（既有債，非本次引入）。
