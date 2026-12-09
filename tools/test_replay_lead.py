#!/usr/bin/env python3
"""RED/green tests for the generic lead formula (Refs #4)."""
import pathlib, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import replay_lead as rl


class LeadReplayTest(unittest.TestCase):
    def test_fixed_trim_overleads_chi_up(self):
        # RED evidence: needed leadH for Chi up is negative at every
        # tier while the panel-calibrated trim gave +1333..+3515.
        for name, traj, pct, t_phase, lead_h, lead_t, settle in rl.ROWS:
            if traj != "chiUp":
                continue
            axis = [t_phase, t_phase - lead_h, t_phase - lead_t]
            need = (settle[1] - axis[1]) - (settle[0] - axis[0])
            self.assertLess(need, 0, name)
            self.assertGreater(lead_h - need, 2000, name)

    def test_new_formula_lead_error(self):
        errs_h, errs_t = [], []
        for name, traj, pct, t_phase, lead_h, lead_t, settle in rl.ROWS:
            path, leg, dirs = rl.feats(traj)
            axis = [t_phase, t_phase - lead_h, t_phase - lead_t]
            off = [settle[i] - axis[i] for i in range(3)]
            v = [path[i] / (axis[i] / 1000) for i in range(3)]
            pred = [rl.offset(i, dirs[i], path[i], abs(leg[i]), v[i], pct)
                    for i in range(3)]
            errs_h.append(abs((pred[1] - pred[0]) - (off[1] - off[0])))
            if name != "small-dn":
                errs_t.append(abs((pred[2] - pred[0]) - (off[2] - off[0])))
        self.assertLess(sum(errs_h) / len(errs_h), 400)
        self.assertLess(max(errs_h), 600)
        self.assertLess(sum(errs_t) / len(errs_t), 500)

    def test_new_plans(self):
        p = rl.plan("panelUp", 50)
        self.assertAlmostEqual(p["lead"][1], 2126, delta=80)
        self.assertAlmostEqual(p["t_phase"], 14821, delta=120)
        p = rl.plan("chiUp", 50)
        self.assertLess(p["lead"][1], -900)   # H delayed, not led
        self.assertAlmostEqual(p["t_phase"], p["t_raw"], delta=1)
        self.assertLess(p["v"][0], 1400)      # V within tier cap
        p = rl.plan("chiUp", 100)
        self.assertLessEqual(p["v"][2], 51)   # T soft cap via extend
        p = rl.plan("chiDn", 100)
        self.assertGreater(p["lead"][1], 4500)


if __name__ == "__main__":
    unittest.main(verbosity=2)
