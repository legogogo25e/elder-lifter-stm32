# 採納 V 軸 PI 增益為固件默認＋採納哲學入規（2026-12-14）

Refs #4。用戶裁決 2026-12-14 12:51 HKT：「每條軸都是獨立的 kp，ki，不應該一軸惡化就兩軸都不採納，反而是先採納 V，再繼續優化 H。」「到項目後期，每個優化其實都很少，但都是正回報，採納門檻要降低到有改善就采納。」

## 1. 裁決依據

速度精度校正（`2026-12-14-speed-accuracy-calibration.md`，53.46–53.87 V 空載，Step 1 ABAB 12 批）：V 巡航合併 |誤差| 中位 11.82→7.64%（相對改善 35.4%），劑量 kp_v=0.0028／ki_v=0.0074；原採納門要求絕對誤差 ≤3% 且兩軸同過，V 卡在絕對門、H 全面惡化（1.50→7.85%，判 H 速度估計器系統性低估綁定），兩軸均未採納。用戶裁決推翻該門檻設計：逐軸獨立判定、有實測改善即採納。V 改善為實測正回報，先採納；H 不採納、續優化（先修估計器）。

## 2. 規則變更（項目 AGENTS.md §12，新增）

- 逐軸獨立判定採納：一軸惡化或不採納不影響其他軸；先採納有改善的軸，再繼續優化其餘軸。
- 有實測改善即採納：相對改善門檻取消，絕對目標（如巡航誤差 ≤3%）只作記錄與後續優化方向，不作採納門。
- 安全門不變：V 平滑（延遲 ≤500 ms、停頓 0、CV ≤0.15、jerk RMS ≤950 counts/s²）、落點容差（V ±100／H ±30／T ±20）、kill 規則照舊；任一安全門惡化即不採納。§3 凍結 oracle 與判分順序不變。
- 採納結論限實測條件（電壓 bin、空載／帶載明標）；條件外須複核，但不阻塞已實測條件下的採納。

## 3. 固件默認值與 mask 選擇

`Core/Src/Actuator_Control.c`：

| 變量 | 舊默認 | 新默認 |
|---|---|---|
| cc_kp_axis[3]（V/H/T） | {0, 0, 0} | **{0.0028, 0, 0}** |
| cc_ki_axis[3]（V/H/T） | {0, 0, 0} | **{0.0074, 0, 0}** |
| cc_vel_pi_en[3]（mask） | {0,1,0} = 2（只開 H） | **{1,1,0} = 3（V＋H）** |
| cc_kp_isa_axis／cc_ti_axis／cc_vel_pi_form | 全 0／0 | 不變 |

mask 語義查代碼確認：bit0=V、bit1=H、bit2=T，軸只在 enable 且自身增益非零時作用；舊默認 mask 2 只開 H，V 增益即使非零亦不生效，故必須加 bit0。選 mask 3 而非 1 的理由：最小行為改動——bit1 H 原本就開着，H 增益為 0 時輸出恆 0、行為惰性；保留 H enable 使日後 H 優化只需設增益、不必再改 mask 默認。T bit 保持 0，且 T PI 輸出在代碼內強制 0（無速度估計器），不變。authority（V ±6／H,T ±10 duty）、slew 1/tick、積分鉗制 ±5、起步窗／終端 cap 凍結邏輯均不變。

## 4. TDD 與主機測試

- 新增 `tools/test_adopt_v_pi_gains.py`（8 tests）：默認 kp_v/ki_v、mask 含 V 不含 T、H/T 默認輸出恆 0、標準型默認全 0、T 強制 0、AGENTS.md 採納規則。RED（HEAD 8de480d）：3 failures（增益默認、mask、規則缺失）。
- 同步舊測試默認斷言：`test_velocity_pi_per_axis_gains.py`、`test_velocity_pi_enable.py`、`test_velocity_pi_gains.py` 的默認值／mask 斷言更新為採納後默認（模型默認同步），其餘語義測試不變。
- GREEN：定向 92 tests OK；全量 `python3 -m unittest discover -s tools -p 'test_*.py'` **292 tests OK**，零失敗（本次全量未見預存 test_replay_gated 失敗，如實記錄）。
- 證據：`hidden_files/adopt-v-pi-gains-2026-12-14/`（red.txt、host_suite.txt）。

## 5. 編譯與燒錄

- 本地編譯 Arm GNU 13.3.1，`Debug/` 顯式 `make all`＋手動 objcopy。
- 固件 `Elder_Lifter_STM32-adopt-v-pi-2026-12-14.bin`，SHA-256 `d22e0917903e84f412b43cd6e7782915c04397b2fd36f361f0dada6c0e0bec47`，108,176 B。回滾固件 302772f6…（per-axis gains 版）保留於 Debug/。
- 燒錄經 Geek（homelink-6dec20）SWD：`swd.connect` profile_ok，`stm32.flash_file` 首次 staging 分配失敗，先 `stm32.flash_begin` 後重發，`flash_status` stage=done（54088/54088），`swd.disconnect`。TF 段：燒錄前 rotate 至 2359，smoke 在 2359，測試批在 2360，跑完 rotate 至 2361。
- 中繼：session 因 idle 關閉且 bridge 主線程卡死（04:13 UTC 後無日誌、accept 停滯），重啟 bridge＋新 token 重開 session 後恢復（token 值不入報告）；燒錄前探測板中性 0/4600/120、53.28 V。

## 6. Smoke 與運行確認（實施者自測，非獨立驗收）

燒錄後重發 `debug:1`／`actuator_debug:1`，讀回（TF 段 2359，中繼捕獲 captures/smoke1.log）：

```
kp_v=0.0028 ki_v=0.0074 kp_h=0.0000 ki_h=0.0000 kp_t=0.0000 ki_t=0.0000
lead_trim_h=0 lead_trim_t=0 h_advance=0 t_done_gate=0
pi_en V=1 H=1 T=0 (mask=3)
pi_form 0 (0=parallel 1=standard)
voltage_scale=1.000
```

舊命令 `kpv:0.5` 發送後再讀 `pid:1`，增益不變（廢止仍廢止）。

運行確認 1 批（panel＋Chi50 repeat 50/50，共同配置 htrim450/ttrim100/hadv450/tgate1 同校正 B 臂，增益用新默認、未下任何增益命令，TF 段 2360，BMS 53.25 V，中繼捕獲 captures/adopt1.log，主機計分權威）：

| 腿 | V 延遲 ms | CV | jerk | 停頓 | 落點誤差 V/H/T | spread（最後入帶）ms | V 巡航誤差 % |
|---|---|---|---|---|---|---|---|
| panel 上 | 273 | 0.024 | 109.3 | 0 | +13/+23/+3 | 301 | +3.80 |
| panel 下 | 286 | 0.049 | 252.4 | 0 | +15/−7/0 | 400 | +8.86 |
| Chi50 上 | 400 | 0.020 | 71.4 | 0 | +13/−23/+15 | 406 | +6.17 |
| Chi50 下 | 289 | 0.082 | 410.5 | 0 | −89/−2/−7 | 0（三軸停穩 tick 相同，計分器輸出如實記錄） | +21.28 |

- 無 kill／WARN／FAULT，BM 1244 行、max gap 165 ms、SCORE mismatch 0，valid=True。V 平滑四門全過、落點全入容差。
- V 巡航誤差對照校正中位：A 臂（增益 0）+4.85/+10.32/+13.53/+30.91%，B 臂（同劑量）+3.23/+8.70/+6.37/+12.93%，本批 +3.80/+8.86/+6.17/+21.28%——方向與 B 臂一致（四腿均低於 A 中位），panel／Chi 上接近 B 中位，Chi 下單批偏高（n=1，只記錄不作門）。
- H 巡航誤差本批 +1.46/+1.87/+3.36/−6.24%（H 增益 0，未受影響）。

跑完恢復中性：htrim/ttrim/hadv/tgate 置 0 讀回確認，增益保持新默認不清零（kp_v=0.0028/ki_v=0.0074、mask=3），靜止 0/4594/120、輸出 0，未關機。抽查範圍：中繼捕獲全量主機計分＋巡航分析，TF 段未全量拉取（§10 中繼優先，TF 作備份）。

## 7. 適用條件與後續

- 採納依據限 53–54 V 空載實測。電壓回落至 42–52 V 工作區間、以及帶載運行時，V 增益須複核（巡航誤差方向與 V 平滑），複核不阻塞本次採納；如複核發現安全門惡化，按 §12 撤銷或調整。
- H 優化後續（不在本任務）：先修 H 速度估計器系統性低估，再談 kp_h/ki_h；T 待速度估計器。
- 絕對目標巡航誤差 ≤3% 保留為記錄與後續方向（前饋 duty 表重標定／電壓補償另議）。
