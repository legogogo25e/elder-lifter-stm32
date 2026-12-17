#!/usr/bin/env python3
"""Default config test (2026-12-14, Refs #4; spec Sec.35).

User-approved 2026-12-14 23:26 HKT: burn the experiment common
config htrim=450/ttrim=100/hadv=450/tgate=1 as power-on defaults,
eliminating the experiment-vs-default mismatch hazard (defaults
were 0, config only via runtime commands). Dose basis: trim
calibrated 49.15-49.75 V (Sec.15/16 ABAB), hadv450 Sec.17,
tgate=1 revised Sec.21; common config across all ABAB since
Sec.22 at ~48.8-54 V no-load. Voltage-fall/load recheck required.

Source-parse assertions on the static initializers in
Actuator_Control.c, plus hgtrim/tgtrim adopted defaults (-400)
must not regress. Runtime setters/clamps unchanged (ABAB override
still available).
"""
import pathlib, re, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")


def default_of(var):
    m = re.search(r"static float %s = (-?[\d.]+)f;" % re.escape(var), SRC)
    assert m, f"initializer for {var} not found"
    return float(m.group(1))


class DefaultConfigTest(unittest.TestCase):
    def test_lead_trim_defaults(self):
        self.assertEqual(default_of("cc_lead_trim_h_ms"), 450.0)
        self.assertEqual(default_of("cc_lead_trim_t_ms"), 100.0)

    def test_h_advance_default(self):
        self.assertEqual(default_of("cc_h_advance_ms"), 450.0)

    def test_t_done_gate_default(self):
        self.assertEqual(default_of("cc_t_done_gate"), 1.0)

    def test_gated_trim_defaults_not_regressed(self):
        self.assertEqual(default_of("cc_t_gated_trim_ms"), -400.0)
        self.assertEqual(default_of("cc_h_gated_trim_ms"), -400.0)

    def test_happ5_vdec_adopted_defaults(self):
        # Spec Sec.60 (2026-12-17): happ5+vdec confirmation ABAB adopted;
        # power-on defaults happ=5, vdec=1. Runtime override unchanged.
        self.assertEqual(default_of("cc_h_app"), 5.0)
        self.assertEqual(default_of("cc_v_dec"), 1.0)

    def test_no_stale_default_zero_comments(self):
        # Comments must not claim these defaults are 0 (Sec.35).
        for stale in ("Default 0/0 = current behaviour",
                      "Default 0 = current behaviour exactly;\n   setter clamp 0..800",
                      "Default 0 = current behaviour exactly;\n   setter clamp 0..1"):
            self.assertNotIn(stale, SRC)
        self.assertNotIn("default 0/0 = current behaviour", HDR)
        self.assertNotIn("default 0 = current behaviour;\n   setter clamps 0..800", HDR)
        self.assertNotIn("default 0\n   = current behaviour; setter clamps 0..1", HDR)


if __name__ == "__main__":
    unittest.main(verbosity=2)
