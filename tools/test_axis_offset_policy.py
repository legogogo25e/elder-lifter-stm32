#!/usr/bin/env python3
"""Axis-offset alignment policy test (2026-12-10, Refs #4).

RED-first: extracts the PHASE BLOCK from Actuator_Control.c and checks
the fixed per-axis arrival-offset trim
(spec docs/superpowers/specs/2026-12-10-axis-offset-alignment-spec.md).

Rule under test (generic geometry gate, no trajectory-name branch):
when a phase has V up AND zero terminal legs on H (legdist <= 30)
AND T (legdist <= 20) -- the degenerate geometry where the fitted
offset model has no cap-approach term -- the converged leads gain a
fixed additive trim AFTER the iterative solve (pure shift; off[] is
NOT recomputed, so the ~1.36 lead->vT->offset feedback gain cannot
amplify it):
  trim = {V: -416, H: -68, T: +484} ms
(trim = formal-group Chi50-up mean arrival deviations, offline
recalc a077642: V -415.7 / H -68.3 / T +484.1 ms, rounded).
lead_V becomes -416 (V reference lengthened, V arrives later);
lead_H decreases by 68; lead_T increases by 484. extend is
recomputed from the effective leads with the unchanged D3 rule.

Supersedes the v3 start/stop compensation (commit 204e4c8):
ph_start_stop_comp_ms and the CC_T_BREAK* T breakaway escalation
are removed (test_start_stop_policy.py retired with this change;
offline prediction: formal+trim Chi50-up spread ~309 ms vs
v3+trim ~926 ms -- the two corrections double-count the same
residual, so the trim must sit on the formal base).

Expected (host harness numbers; panel/Chi-down/small unchanged
because the gate is off there -- regression lock):
  chiUp50: leadV -416, leadH ~-1275 (no-comp solve ~-1207, minus 68),
    leadT ~-252 (no-comp solve ~-736, plus 484), t_phase 5079
    (extend stays 0), vV ~714 (V reference lengthened 416 ms).
  chiUp100: leadT ~+467 (no-comp ~-17, plus 484).
  chiUp30: leadT ~-1054 (no-comp -1538, plus 484),
    leadH ~-1541 (no-comp -1473, minus 68).
"""
import pathlib, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
import importlib.util
spec = importlib.util.spec_from_file_location(
    "tpp", ROOT / "tools/test_phase_policy.py")
tpp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tpp)


class AxisOffsetPolicyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = tpp.run_harness()

    def near(self, row, key, want, tol):
        got = float(self.r[row][key])
        self.assertTrue(abs(got - want) <= tol,
                        f"{row}.{key}={got} want {want}+-{tol}")

    def test_v3_compensation_removed(self):
        self.assertNotIn("ph_start_stop_comp_ms", SRC)
        self.assertNotIn("CC_T_BREAK1_MS", SRC)
        self.assertNotIn("CC_T_BREAK2_MS", SRC)

    def test_trim_constants_present(self):
        self.assertIn("-416", SRC)
        self.assertIn("484", SRC)

    def test_chi_up50_trim_applied(self):
        self.near("chiUp50", "leadV", -416, 1)
        self.near("chiUp50", "leadH", -1125, 100)  # -1275+450 htrim-300 hdelay defaults (Sec.35/38)
        self.near("chiUp50", "leadT", -152, 100)  # -252+100 ttrim default (Sec.35)
        self.near("chiUp50", "t_phase", 5079, 60)  # extend stays 0
        self.near("chiUp50", "axisV", 5495, 60)    # t_phase + 416
        self.near("chiUp50", "vV", 714, 25)        # V cruise ~8% slower

    def test_chi_up100_and_30_trim_applied(self):
        self.near("chiUp100", "leadV", -416, 1)
        self.near("chiUp100", "leadT", 275, 150)  # trimscale=1 adopted (Sec.42): pct100 f=0.5, T trim 584->292
        self.near("chiUp30", "leadV", -416, 1)
        self.near("chiUp30", "leadT", -954, 120)  # +100 ttrim default
        # leadH: pre-change -1463 included the v3 H comp (+228 at
        # 30% / H- tier 0); no-comp solve -1691, minus trim 68,
        # plus ~-10 off-feedback -> -1769.
        self.near("chiUp30", "leadH", -1319, 100)  # -1769+450 htrim default

    def test_gate_off_geometries_unchanged(self):
        # Gate off: leadV stays 0 and leads equal the formal base
        # (v3 removal does not touch these geometries: comp gate was
        # off there too). Values from test_phase_policy.py.
        self.near("panelUp50", "leadV", 0, 1)
        self.near("panelUp50", "leadH", 2322, 80)  # trimscale=1 (Sec.42): htrim 450->146, +450 hadv
        self.near("panelUp50", "t_phase", 14871, 120)  # extend +450 htrim
        self.near("panelDn50", "leadV", 0, 1)
        self.near("panelDn50", "leadH", 3240, 80)  # +146 scaled htrim (Sec.42)
        self.near("chiDn50", "leadV", 0, 1)
        self.near("chiDn50", "leadH", 3605, 80)  # +450 htrim-300 hdelay (Sec.38)
        self.near("smallUp50", "leadV", 0, 1)

if __name__ == "__main__":
    unittest.main(verbosity=2)
