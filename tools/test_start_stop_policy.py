#!/usr/bin/env python3
"""Start/stop compensation policy test (2026-12-09, Refs #4).

RED-first: extracts the PHASE BLOCK from Actuator_Control.c and
checks the measured start-delay + coast lead compensation
(docs/superpowers/measurements/2026-12-09-start-delay-measurement.md
e5d2bdc and 2026-12-09-stop-coast-measurement.md 807d487).

Rule under test (generic, no trajectory-name branch): when an
H/T axis has a zero terminal leg (legdist <= axis tolerance, so
the cap-approach offset model degenerates with zone_eff=0) AND
its reference speed is saturated (>=65% of the axis soft cap, so
start/coast delay cannot be absorbed by catch-up slack), its
predicted settle offset gains
  comp = (start_delay_i - start_delay_V)
       + (coast_time_equiv_i - coast_time_equiv_V)
per direction/tier from the measured tables, clamped to
[0, 800] ms (cap absorbs lead->vT feedback) (never delays an axis; V is master, V smooth first).
T start delay is bimodal (stall-boost wait); the median is used
only inside this gated branch, never as a general phase shift.

Expected (L4 needed-lead evidence): Chi up 50 leadT rises by
~1093 ms from -736, leadH by ~202 from -1216; Chi up 100 leadT
rises ~662; panel and Chi down plans unchanged (nonzero terminal
legs / unsaturated T); Chi up 30 leadT unchanged (vT unsaturated,
its L4 spread was V-offset model error, not T).
"""
import pathlib, re, subprocess, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
# Reuse the phase-policy harness verbatim.
import importlib.util
spec = importlib.util.spec_from_file_location(
    "tpp", ROOT / "tools/test_phase_policy.py")
tpp = importlib.util.module_from_spec(spec)
# Avoid running its tests on import: only take HARNESS/run_harness.
spec.loader.exec_module(tpp)


class StartStopPolicyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = tpp.run_harness()

    def near(self, row, key, want, tol):
        got = float(self.r[row][key])
        self.assertTrue(abs(got - want) <= tol,
                        f"{row}.{key}={got} want {want}+-{tol}")

    def test_chi_up50_compensated(self):
        self.near("chiUp50", "leadT", 357, 120)
        self.near("chiUp50", "leadH", -1014, 120)
        self.near("chiUp50", "t_phase", 5079, 80)  # no extension

    def test_chi_up100_and_30(self):
        self.near("chiUp100", "leadT", 645, 150)
        self.near("chiUp30", "leadT", -1538, 120)  # unsaturated: no comp
        self.near("chiUp30", "leadH", -1473, 150)

    def test_panel_and_chi_down_unchanged(self):
        self.near("panelUp50", "leadH", 2126, 80)
        self.near("panelUp50", "leadT", -291, 80)
        self.near("panelDn50", "leadH", 3494, 80)
        self.near("chiDn50", "leadH", 3455, 80)
        self.near("chiDn50", "leadT", 1169, 80)

    def test_t_breakaway_escalation_present(self):
        # Bimodal T: duty-60 leg floor creeps, stall boost at
        # ~1.5-2.5 s breaks stiction; lead alone cannot move a
        # duty-saturated axis. Escalation floor 80@400ms /
        # 95@800ms while displacement <3 and rem>90.
        for token in ("CC_T_BREAK1_MS 400", "CC_T_BREAK1_DUTY 80.0f",
                      "CC_T_BREAK2_MS 800", "CC_T_BREAK2_DUTY 95.0f"):
            self.assertTrue(token in SRC, token)

    def test_tables_present(self):
        for token in ("346", "1302", "2200", "coast"):
            self.assertTrue(token in SRC, token)


if __name__ == "__main__":
    unittest.main(verbosity=2)
