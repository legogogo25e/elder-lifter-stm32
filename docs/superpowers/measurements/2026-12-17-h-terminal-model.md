# H 末段模型量測＋happ4 候選 ABAB 報告（spec §56，2026-12-17）

## 結論先行：happ4 不採納（嚴格按 §56.5 預註冊門），板已回滾 a4784c2e

- 用戶 2026-12-17 13:03 HKT 拍板路線 (b)：B 固件（freshness v3 候選 SHA256 `36ff76044a618101b4a893d1a3f633a9ab262e5433d113709903a4b792d4fc2a`，129816 B）臨時上板量測、唔燒默認；freshness v1/v2/v3 不採納判定延後（桶邊界/age 雙峰，唔係節律惡化）。預註冊 §56 commit aebfe04、分析器 6f8e486、候選 0a0eb9d，均 push＋遠端逐字節 diff OK、issue #4 留言（7795786296／7796399896／7796417901）。
- 量測（B 上板，M0 happ0 vs M3 happ3 交錯 panel/Chi/Small 18 輪，TF3341–3359，30 kg、46.60–46.70 V、50/50）：M0 腿 err_h 超 ±30 1/18、max33、median|err|11.5、panel+Small spread_final 中位 5006 ms；M3 超差 2/18、max55、median|err|17、spread 中位 1398 ms。決策樹分支 2：入錨大幅改善、落點散布惡化，happ3 唔直接燒默認、一併結案（中間劑量已判定：唔採納為默認）。
- 模型（53 次 H 接近全查，`tools/h_terminal.py`）：cut 時樣本 age 三峰約 60/160/260 ms；coast/v≈age+0.13–0.18（老化行程＋斷 PWM 真滑行各計一次，唔重複計）；BM 位置凍結 run 係 age 強代理（run1/2/3 age 中位 35/159/259 ms，n=4061 運動樣本）。Rescue 負向 M0 Chi home err −46/−73/−33，M3 無 stall err −3/+1/−15（floor16 消除帶載 stall 接近）。
- 候選 happ=4（A 基底 3ce23c6 worktree 構建，唔含 freshness；cap low14/k0.021/floor16/zone1200＋age-aware cut thresh=v_capped320×(age_est+coast_true)+bias，age_est 由 gl_frozen_run 推 cap 0.30 s，coast_true 正0.17/負0.13；bin 125688 B SHA256 `a1f32844e116a28410ba1ea4e73ddeb220a1297b46d3bf00b28a4b95a09d2715`，硬檢查 <130048 餘量 4360 B；TDD RED 3→GREEN，host discover 509 ran、1 個既有 identify_stage0 import error（HEAD 同樣）、stop-contract/scorer/h-terminal 33 OK，test_replay_gated 缺 fixture 明列未覆蓋）。
- ABAB（A happ0 vs B happ4 同 bin runtime，18 輪 TF3363–3380，30 kg、46.60–46.64 V）：A err_h 超差 1/18、max31、median|err|11.5、spread 中位 5007 ms；B 超差 1/18、max55、median|err|11.0、spread 中位 2103 ms。採納門逐項：超差 B<A ✗（1=1）、max B≤A ✗（55>31）、median B≤A ✓、spread 改善 ✓、V 平滑 B 無新增 FAIL ✓（delay≤401/pause0/CV≤0.099/jerk≤562）、停後無反向 ✗（ab-b3-chi up reverse 1 腿，A 無此型）、運動中 STOP PASS ✓（TF3381，解析後首 BM 四路 0、8 s 零復活、遲到 ver/lat/hor 全拒、合法重啟 complete）。**唔合格即不採納**，唔事後放寬門。
- 失敗形態：ab-b3-chi down age-aware cut 喺 rem141/v373（估速尖峰）過早 cut、undershoot −38 後 settle redrive，二次接近 v50/cut rem23/coast79 過沖 err_h +55。Age 項喺估速尖峰時放大 thresh 係殘餘缺陷；下一步如再立項，須先預註冊 v 估計可信門/age 項上限收緊，唔喺本項改參再跑。
- 板終態：回滾 a4784c2e 燒錄 stage=done，靜止 493/1008/205、輸出 0、默認 segplan=1 happ=0 hfloor=24、kp_v=0.0028/ki_v=0.0074、約 46.60 V、30 kg 未卸、未關機（等用戶指示）。happ4 代碼留喺 repo（runtime happ:4 可用，默認 0），唔燒默認。

## 實施記錄與證據

- 第 0 步開工核實：Geek homelink-6dec20 在線、relay bridge 3333/3335 listening（單 bridge；session idle 以新 epoch 重開，token 唔入報告/commit）、靜止 547/992/198 輸出 0、pid 默認無漂移。每次燒錄前 `tools/check_bin_ceiling.py` 硬檢查（B 129816<130048 餘量 232；A 125280 餘量 4768；happ4 125688 餘量 4360），燒後靜止帶內＋輸出 0＋pid 無漂移先運動。
- b2-chi plan n=2 調查結論：該輪 wp 回顯 3/4（`wp:50,863,23,336` 無回顯，其餘 chi 輪 4/4），計劃器按實際 3 wp 正確出 n=2，anch/hold FAIL 係 setup 完整性（wp 遺失 relay/UART）非計劃器合併段；唔回溯改 v3 判定。本項起 wp 回顯門生效：18+18 輪回顯全符（ab-b1-small 首 attempt PLAN REFUSED 後重試成功，捕獲保留）。
- 作廢輪：m03-panel 首跑（TF3353）服務重啟捕獲截斷、板自行完成靜止 1798/6024/153，作廢重跑 TF3354 有效；bridge unit 因 /etc 被清缺失、由 canonical copy 恢復 active 驗 3333/3335，唔開第二 bridge。Geek staging buffer 分配失敗兩次（回滾 A 時），重啟 Geek 後燒錄成功；其後每次燒錄前重啟 Geek。
- 抽查/全查明示：**全查**——量測 18 輪＋ABAB 18 輪逐腿 host scorer（§44 修訂主判＋舊口徑並列，SCORE mismatch 除 ab-b3-small 1 處外全 0，該處已知 jerk 估計器分歧型）＋53 次接近逐項記錄（方向/rem/age/估速/duty/PWM 歸零 BM tick/首末入帶/滑行/重驅原因，正常/rescue、正/負向、靜止啟動/已運動分類喺 approaches.json）。TF segment-per-test rotate 記段號、未全量拉取（先問用戶規則），判分以 relay capture 為準，屬抽查級 TF 證據。
- 量測異常明列：m01-small down jerk 1449（M0 基線型）、m03-panel up delay_rev 6758（scorer 首移動段偵測異常，該腿 CV/jerk/pause 正常、err 正常，唔歸因 happ）；BMS 部分輪未落捕獲窗，電壓以同批他輪/FR volt 為準（46.60–46.70 V，UNTRUSTED_NO_CRC）。
- 未測：80 kg、掛點/姿態、電壓回落 42–46 V、其他速度檔/軌跡（Siu/Moon/revchi 保護輪未跑）、E-stop 物理按鍵、panel opcode2/6、自動鎖腳 IR、FAULT→faultack→RUN 真機、逐接近 PWM 電氣邊沿（BM 100 ms 量子＋FPWM 最後邊沿，H CCR 延遲 v3 實測 3–4 us）。結論限 30 kg、46.60–46.70 V、50/50、panel/Chi/Small。

## 量測逐腿表（host scorer REV 口徑，B 固件 36ff7604）
| 輪次 | TF | 腿 | delay_rev | CV | jerk | pause | spread_final | err V/H/T | REV |
|---|---:|---|---:|---:|---:|---:|---:|---|---|
| m01-panel | 3341 | up | 401 | 0.030 | 128 | 0 | 1957 | [20.0, 13.0, 0.0] | FAIL:spread_final |
| m01-panel | 3341 | down | 300 | 0.061 | 724 | 0 | vacuous | [-29.0, 1.0, 0.0] | PASS |
| m01-chi | 3342 | up | 280 | 0.048 | 306 | 0 | vacuous | [-21.0, -23.0, -19.0] | PASS |
| m01-chi | 3342 | down | 300 | 0.071 | 561 | 0 | vacuous | [-89.0, 23.0, 16.0] | PASS |
| m01-small | 3343 | up | 300 | 0.023 | 188 | 0 | 5707 | [9.0, -10.0, 2.0] | FAIL:spread_final |
| m01-small | 3343 | down | 301 | 0.144 | 1449 | 0 | 5507 | [5.0, 2.0, 6.0] | FAIL:jerk,spread_final |
| m31-panel | 3344 | up | 400 | 0.028 | 146 | 0 | 1622 | [-18.0, -2.0, 2.0] | FAIL:spread_final |
| m31-panel | 3344 | down | 300 | 0.069 | 916 | 0 | vacuous | [-62.0, 32.0, 5.0] | FAIL:landing |
| m31-chi | 3345 | up | 380 | 0.040 | 158 | 0 | vacuous | [-41.0, -23.0, -19.0] | PASS |
| m31-chi | 3345 | down | 301 | 0.063 | 363 | 0 | vacuous | [-89.0, 28.0, 16.0] | PASS |
| m31-small | 3346 | up | 300 | 0.027 | 156 | 0 | 1402 | [-21.0, -21.0, 1.0] | FAIL:spread_final |
| m31-small | 3346 | down | 301 | 0.083 | 392 | 0 | 1297 | [14.0, -2.0, 0.0] | FAIL:spread_final |
| m02-panel | 3347 | up | 401 | 0.028 | 119 | 0 | 1847 | [-22.0, 33.0, 3.0] | FAIL:landing,spread_final |
| m02-panel | 3347 | down | 300 | 0.031 | 331 | 0 | vacuous | [-24.0, 29.0, 0.0] | PASS |
| m02-chi | 3348 | up | 180 | 0.039 | 252 | 0 | vacuous | [6.0, -23.0, -19.0] | PASS |
| m02-chi | 3348 | down | 300 | 0.069 | 558 | 0 | vacuous | [-89.0, 26.0, 16.0] | PASS |
| m02-small | 3349 | up | 301 | 0.022 | 176 | 0 | 5406 | [8.0, -7.0, 1.0] | FAIL:spread_final |
| m02-small | 3349 | down | 301 | 0.098 | 436 | 0 | 4706 | [5.0, -1.0, 9.0] | FAIL:spread_final |
| m32-panel | 3350 | up | 400 | 0.029 | 120 | 0 | 1347 | [-26.0, -11.0, 1.0] | FAIL:spread_final |
| m32-panel | 3350 | down | 300 | 0.030 | 341 | 0 | vacuous | [-61.0, 29.0, 0.0] | PASS |
| m32-chi | 3351 | up | 380 | 0.045 | 245 | 0 | vacuous | [-16.0, -23.0, -19.0] | PASS |
| m32-chi | 3351 | down | 301 | 0.070 | 556 | 0 | vacuous | [-89.0, 55.0, 15.0] | FAIL:landing |
| m32-small | 3352 | up | 300 | 0.027 | 172 | 0 | 801 | [-29.0, -15.0, 7.0] | FAIL:spread_final |
| m32-small | 3352 | down | 301 | 0.087 | 412 | 0 | 1402 | [4.0, -3.0, 4.0] | FAIL:spread_final |
| m03-panel | 3354 | up | 6758 | 0.026 | 131 | 0 | 2052 | [-13.0, 7.0, 2.0] | FAIL:delay,spread_final |
| m03-panel | 3354 | down | 301 | 0.029 | 249 | 0 | vacuous | [-38.0, 14.0, 0.0] | PASS |
| m03-chi | 3355 | up | 280 | 0.041 | 141 | 0 | vacuous | [-22.0, -23.0, -20.0] | PASS |
| m03-chi | 3355 | down | 300 | 0.055 | 362 | 0 | vacuous | [-89.0, -5.0, 13.0] | PASS |
| m03-small | 3356 | up | 300 | 0.026 | 187 | 0 | 5403 | [-30.0, -5.0, 4.0] | FAIL:spread_final |
| m03-small | 3356 | down | 300 | 0.092 | 446 | 0 | 5006 | [1.0, 3.0, 6.0] | FAIL:spread_final |
| m33-panel | 3357 | up | 400 | 0.029 | 237 | 0 | 1623 | [-36.0, -10.0, 3.0] | FAIL:spread_final |
| m33-panel | 3357 | down | 300 | 0.027 | 241 | 0 | vacuous | [-67.0, 5.0, 1.0] | PASS |
| m33-chi | 3358 | up | 280 | 0.034 | 164 | 0 | vacuous | [-27.0, -23.0, -20.0] | PASS |
| m33-chi | 3358 | down | 300 | 0.072 | 572 | 0 | vacuous | [-89.0, 19.0, 18.0] | PASS |
| m33-small | 3359 | up | 301 | 0.029 | 201 | 0 | 1201 | [-31.0, 1.0, 7.0] | FAIL:spread_final |
| m33-small | 3359 | down | 301 | 0.095 | 431 | 0 | 1398 | [1.0, -5.0, 9.0] | FAIL:spread_final |

## ABAB 逐腿表（候選 bin a1f32844，A happ0 vs B happ4）
| 輪次 | TF | 腿 | delay_rev | CV | jerk | pause | spread_final | err V/H/T | REV |
|---|---:|---|---:|---:|---:|---:|---:|---|---|
| ab-a1-panel | 3363 | up | 395 | 0.032 | 250 | 0 | 1647 | [-2.0, -6.0, 3.0] | FAIL:spread_final |
| ab-a1-panel | 3363 | down | 301 | 0.030 | 334 | 0 | vacuous | [-68.0, 13.0, 1.0] | PASS |
| ab-a1-chi | 3364 | up | 277 | 0.034 | 158 | 0 | vacuous | [-12.0, -23.0, -19.0] | PASS |
| ab-a1-chi | 3364 | down | 300 | 0.068 | 550 | 0 | vacuous | [-89.0, -2.0, 14.0] | PASS |
| ab-a1-small | 3365 | up | 311 | 0.028 | 170 | 0 | 6208 | [-28.0, 1.0, 7.0] | FAIL:spread_final |
| ab-a1-small | 3365 | down | 300 | 0.092 | 397 | 0 | 5803 | [36.0, -7.0, 2.0] | FAIL:spread_final |
| ab-b1-panel | 3366 | up | 396 | 0.030 | 126 | 0 | 1247 | [-12.0, 3.0, 4.0] | FAIL:spread_final |
| ab-b1-panel | 3366 | down | 301 | 0.027 | 248 | 0 | vacuous | [-59.0, -18.0, 0.0] | PASS |
| ab-b1-chi | 3367 | up | 277 | 0.043 | 304 | 0 | vacuous | [-31.0, -23.0, -19.0] | PASS |
| ab-b1-chi | 3367 | down | 300 | 0.069 | 556 | 0 | vacuous | [-89.0, -13.0, 14.0] | PASS |
| ab-b1-small | 3368 | up | 300 | 0.037 | 232 | 0 | 1802 | [29.0, 4.0, 6.0] | FAIL:spread_final |
| ab-b1-small | 3368 | down | 301 | 0.092 | 390 | 0 | 2704 | [8.0, 3.0, 2.0] | FAIL:spread_final |
| ab-a2-panel | 3369 | up | 401 | 0.028 | 236 | 0 | 1647 | [-13.0, 10.0, 4.0] | FAIL:spread_final |
| ab-a2-panel | 3369 | down | 301 | 0.030 | 345 | 0 | vacuous | [-41.0, 13.0, -1.0] | PASS |
| ab-a2-chi | 3370 | up | 279 | 0.035 | 260 | 0 | vacuous | [-9.0, -23.0, -19.0] | PASS |
| ab-a2-chi | 3370 | down | 301 | 0.052 | 360 | 0 | vacuous | [-89.0, -4.0, 16.0] | PASS |
| ab-a2-small | 3371 | up | 298 | 0.038 | 221 | 0 | 5006 | [28.0, 3.0, 5.0] | FAIL:spread_final |
| ab-a2-small | 3371 | down | 301 | 0.092 | 392 | 0 | 5608 | [8.0, -13.0, 2.0] | FAIL:spread_final |
| ab-b2-panel | 3372 | up | 400 | 0.031 | 130 | 0 | 1552 | [0.0, -1.0, 1.0] | FAIL:spread_final |
| ab-b2-panel | 3372 | down | 301 | 0.029 | 333 | 0 | vacuous | [-42.0, -18.0, 0.0] | PASS |
| ab-b2-chi | 3373 | up | 379 | 0.040 | 232 | 0 | vacuous | [-17.0, -23.0, -19.0] | PASS |
| ab-b2-chi | 3373 | down | 301 | 0.070 | 562 | 0 | vacuous | [-89.0, -18.0, 16.0] | PASS |
| ab-b2-small | 3374 | up | 298 | 0.036 | 219 | 0 | 2103 | [28.0, 4.0, 6.0] | FAIL:spread_final |
| ab-b2-small | 3374 | down | 301 | 0.097 | 412 | 0 | 2403 | [13.0, 2.0, 7.0] | FAIL:spread_final |
| ab-a3-panel | 3375 | up | 397 | 0.028 | 137 | 0 | 1553 | [-14.0, 16.0, 0.0] | FAIL:spread_final |
| ab-a3-panel | 3375 | down | 300 | 0.030 | 333 | 0 | vacuous | [-39.0, 8.0, 0.0] | PASS |
| ab-a3-chi | 3376 | up | 279 | 0.031 | 312 | 0 | vacuous | [-15.0, -23.0, -19.0] | PASS |
| ab-a3-chi | 3376 | down | 300 | 0.060 | 365 | 0 | vacuous | [-89.0, 31.0, 14.0] | FAIL:landing |
| ab-a3-small | 3377 | up | 298 | 0.032 | 444 | 0 | 5007 | [14.0, -26.0, 0.0] | FAIL:spread_final |
| ab-a3-small | 3377 | down | 300 | 0.086 | 412 | 0 | 6008 | [8.0, -7.0, 8.0] | FAIL:spread_final |
| ab-b3-panel | 3378 | up | 401 | 0.026 | 116 | 0 | 1347 | [-26.0, -21.0, 3.0] | FAIL:spread_final |
| ab-b3-panel | 3378 | down | 301 | 0.031 | 332 | 0 | vacuous | [-99.0, -4.0, 5.0] | PASS |
| ab-b3-chi | 3379 | up | 378 | 0.045 | 316 | 0 | vacuous | [-36.0, -23.0, -18.0] | FAIL:reverse |
| ab-b3-chi | 3379 | down | 300 | 0.056 | 369 | 0 | vacuous | [-89.0, 55.0, 16.0] | FAIL:landing |
| ab-b3-small | 3380 | up | 296 | 0.021 | 192 | 0 | 2399 | [12.0, 9.0, 2.0] | FAIL:spread_final |
| ab-b3-small | 3380 | down | 300 | 0.099 | 398 | 0 | 2299 | [47.0, 6.0, 0.0] | FAIL:spread_final |
