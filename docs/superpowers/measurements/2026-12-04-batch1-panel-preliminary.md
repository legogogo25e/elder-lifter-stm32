# Batch1 Panel Preliminary Test

- Firmware 24daa17d26c79a057f7c7597f25eb685490abe02d3f76c9b4192c429370af468
  (BUILD elder-batch1-vmaster, TF 1166 bytes 591404-821412, BM 1348 rows).
- Panel test trajectory repeat once, 50/50, stand simulated 10 s. Completed.

| Metric | Red (3 runs) | Batch1 |
|---|---|---|
| V whole CV | 0.351-0.360 | 0.154 |
| V jerk RMS | 620-741 | 1118.9 |
| Up segment V CV/jerk/pauses | - | 0.083 / 603.2 / 0 |
| Down segment V CV/jerk/pauses | - | 0.207 / 1494.2 / 2 |
| Up final settle err V/H/T | -97..-102 / +564..+569 / +16..+19 | +5 / -118 / -17 |
| Down final settle err V/H/T | +222..+238 / +61 eff / +13 | +61 / -50 eff / -4 |
| Settle spread up/down | 0-100 / 584-1551 ms | ~1001 / ~2403 ms |

Conclusion: V smoothness and landing improved decisively vs red, gates not
met: down-segment V smoothness, H landing both finals, settle spread.
Next tuning: down-segment V ramp/terminal, H coast cut earlier.
