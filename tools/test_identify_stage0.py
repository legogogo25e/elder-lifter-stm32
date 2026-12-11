#!/usr/bin/env python3
"""Stage 0 identification tool tests (spec 2026-12-11 §5/§5.1, plan §1.1).

TDD RED: these tests are written BEFORE tools/identify_stage0.py exists.
They pin the contract the offline identification tool must satisfy:

- windowed velocity mirrors the firmware estimator (4-sample fixed
  window diff over gated positions, cc_v_vel / cc_h_vel structure;
  stale / spike samples hold the last credible value, never enter the
  window; NO EWMA / second filter stacked on top, spec §0 item 2);
- a first-order step fit recovers known tau / K / duty0 / theta from
  synthetic step data within tolerance;
- K and duty0 come from a multi-duty regression v_ss = K*(duty-duty0);
- a noise-drowned or non-first-order curve is reported UNIDENTIFIABLE
  instead of returning fake fitted values (plan §1.4 kill condition);
- start delay uses the frozen-oracle口径: first de-spiked move >=3
  counts after the step, BM 100 ms quantum.

Run: python3 -m unittest tools.test_identify_stage0 -v
"""
import math
import random
import unittest

from tools.identify_stage0 import (
    fit_driven,
    fit_first_order_step,
    identify_axis,
    start_delay_ms,
    windowed_velocity,
)


def synth_step(*, tau, v_ss, theta, t0=1.0, dur=4.0, dt=0.1,
               noise=0.0, seed=7, v_init=0.0):
    """Synthetic first-order step: position series sampled at dt.

    v(t) = v_ss*(1-exp(-(t-t0-theta)/tau)) for t >= t0+theta else 0.
    Returns (times_s, positions_counts) with position integrated from v.
    Noise is added to the POSITION samples (counts), like encoder
    quantization / jitter, not to the velocity.
    """
    rng = random.Random(seed)
    n = int(dur / dt) + 1
    times, pos = [], []
    p = 0.0
    prev_t = 0.0
    for i in range(n):
        t = i * dt
        if t < t0 + theta:
            v = 0.0
        else:
            v = v_ss * (1.0 - math.exp(-(t - t0 - theta) / tau))
        p += v * (t - prev_t)
        prev_t = t
        times.append(t)
        pos.append(p + (rng.gauss(0.0, noise) if noise else 0.0))
    return times, pos


class TestWindowedVelocity(unittest.TestCase):
    def test_constant_velocity_recovered(self):
        # 800 counts/s for 2 s, 10 Hz samples.
        times = [i * 0.1 for i in range(21)]
        pos = [800.0 * t for t in times]
        vel = windowed_velocity(times, pos, window=4)
        # First velocity needs a full window; all reported values ~800.
        self.assertTrue(len(vel) > 0)
        for _, v in vel:
            self.assertAlmostEqual(v, 800.0, delta=1.0)

    def test_spike_sample_held_not_propagated(self):
        # Constant 500 counts/s, one sample replaced by the known
        # single-sample glitch value 1671 (AGENTS.md §8).
        times = [i * 0.1 for i in range(21)]
        pos = [500.0 * t for t in times]
        pos[10] = 1671.0
        vel = windowed_velocity(times, pos, window=4)
        for _, v in vel:
            self.assertLess(abs(v), 900.0,
                            "spike must not produce a huge velocity")
        # After the spike leaves the window, velocity is back at 500.
        self.assertAlmostEqual(vel[-1][1], 500.0, delta=1.0)

    def test_stale_jump_held(self):
        # Encoder stale-read signature: flat 300 ms then a jump of
        # several hundred counts (AGENTS.md §3). The jump tick must not
        # be read as an instantaneous huge velocity.
        times = [i * 0.1 for i in range(31)]
        pos = [100.0 * t for t in times]
        # Freeze samples 10..12, then jump to the trend line.
        for i in (10, 11, 12):
            pos[i] = pos[9]
        vel = windowed_velocity(times, pos, window=4)
        for _, v in vel:
            self.assertLess(abs(v), 600.0,
                            "stale jump must not inflate velocity")


class TestFirstOrderFit(unittest.TestCase):
    def test_recovers_known_tau_vss_theta(self):
        times, pos = synth_step(tau=0.45, v_ss=600.0, theta=0.30,
                                noise=1.0)
        vel = windowed_velocity(times, pos, window=4)
        fit = fit_first_order_step(vel, t0=1.0)
        self.assertEqual(fit["status"], "ok")
        self.assertAlmostEqual(fit["tau_s"], 0.45, delta=0.10)
        self.assertAlmostEqual(fit["v_ss"], 600.0, delta=30.0)
        self.assertAlmostEqual(fit["theta_s"], 0.30, delta=0.10)

    def test_recovers_fast_and_slow_tau(self):
        for tau, v_ss in ((0.15, 900.0), (1.20, 300.0)):
            times, pos = synth_step(tau=tau, v_ss=v_ss, theta=0.20,
                                    noise=1.0, seed=11)
            vel = windowed_velocity(times, pos, window=4)
            fit = fit_first_order_step(vel, t0=1.0)
            self.assertEqual(fit["status"], "ok", f"tau={tau}")
            self.assertAlmostEqual(fit["tau_s"], tau, delta=0.12,
                                   msg=f"tau={tau}")
            self.assertAlmostEqual(fit["v_ss"], v_ss, delta=0.06 * v_ss,
                                   msg=f"tau={tau}")

    def test_noise_drowned_signal_is_unidentifiable(self):
        # v_ss = 5 counts/s buried in position noise of std 50 counts:
        # the fit must say so, not invent a tau/K.
        times, pos = synth_step(tau=0.45, v_ss=5.0, theta=0.30,
                                noise=50.0, seed=3)
        vel = windowed_velocity(times, pos, window=4)
        fit = fit_first_order_step(vel, t0=1.0)
        self.assertEqual(fit["status"], "unidentifiable")
        self.assertNotIn("tau_s", fit)

    def test_non_first_order_is_unidentifiable(self):
        # Oscillatory rise: a first-order envelope modulated by a
        # +-80% 1.5 Hz ripple through the whole cruise. The rise
        # itself is not first-order, so the exponential fit's R^2
        # stays low (a terminal fall alone would NOT count: the tool
        # truncates the fit at the end of the cruise, so a clean rise
        # with a later fall still fits). Clean first-order rises fit
        # at R^2 ~ 0.997, so the 0.70 gate has wide margin either way.
        times = [i * 0.1 for i in range(41)]
        pos = []
        p = 0.0
        prev_t = 0.0
        for t in times:
            if t < 1.3:
                v = 0.0
            else:
                v = 600.0 * (1.0 - math.exp(-(t - 1.3) / 0.45)) * (
                    1.0 + 0.8 * math.sin(2 * math.pi * 1.5 * (t - 1.3)))
            p += v * (t - prev_t)
            prev_t = t
            pos.append(p)
        vel = windowed_velocity(times, pos, window=4)
        fit = fit_first_order_step(vel, t0=1.0)
        self.assertEqual(fit["status"], "unidentifiable")


class TestParseBm(unittest.TestCase):
    def test_parse_bm_line(self):
        from tools.identify_stage0 import parse_bm_lines
        text = (
            "1234.5 BM,750962,0,89,0.0,89.0,4603,4594,0.0,-9.0,"
            "120,128,0.0,8.0\n"
            "1234.6 not a BM line\n"
            "1234.7 BM,751062,10,89,5.0,79.0,4603,4594,0.0,-9.0,"
            "120,128,0.0,8.0\n"
        )
        rows = parse_bm_lines(text)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["tick_ms"], 750962)
        self.assertEqual(rows[0]["pos"], [0.0, 4603.0, 120.0])
        self.assertEqual(rows[0]["out"], [0.0, 0.0, 0.0])
        self.assertEqual(rows[1]["pos"][0], 10.0)


class TestMultiDutyIdentification(unittest.TestCase):
    def test_k_and_duty0_from_three_duties(self):
        # True plant: K = 15 counts/s per duty, duty0 = 10.
        # duties 30/50/70 -> v_ss 300/600/900.
        legs = []
        for duty, v_ss in ((30, 300.0), (50, 600.0), (70, 900.0)):
            times, pos = synth_step(tau=0.45, v_ss=v_ss, theta=0.30,
                                    noise=1.0, seed=duty)
            vel = windowed_velocity(times, pos, window=4)
            legs.append({"duty": duty, "vel": vel, "t0": 1.0})
        res = identify_axis(legs)
        self.assertEqual(res["status"], "ok")
        self.assertAlmostEqual(res["K"], 15.0, delta=1.5)
        self.assertAlmostEqual(res["duty0"], 10.0, delta=2.0)
        self.assertAlmostEqual(res["tau_s"], 0.45, delta=0.10)

    def test_single_duty_gives_vss_but_no_k(self):
        times, pos = synth_step(tau=0.45, v_ss=600.0, theta=0.30,
                                noise=1.0)
        vel = windowed_velocity(times, pos, window=4)
        res = identify_axis([{"duty": 50, "vel": vel, "t0": 1.0}])
        self.assertEqual(res["status"], "ok")
        self.assertAlmostEqual(res["tau_s"], 0.45, delta=0.10)
        self.assertNotIn("K", res)


class TestDrivenFit(unittest.TestCase):
    """Joint fit of (tau, K, duty0, theta) from seg: legs, where the
    input is the RECORDED duty waveform (BM out), not a clean step:
    the planner ramps duty (a4 boost + slew) and adds small P
    corrections, so the step-fit above cannot be used on real legs.
    The fit simulates a first-order plant driven by the recorded duty
    and least-squares the shared (K, duty0) across legs."""

    def _synth_driven_leg(self, duty_hold, *, tau=0.45, k=15.0,
                          duty0=10.0, theta=0.30, t0=1.0, dur=4.0,
                          noise=1.0, seed=7, sign=1):
        """Simulate a plant driven by a ramped duty waveform.

        Duty: 0 before t0, linear ramp t0 -> t0+0.4 up to duty_hold,
        hold until dur. Plant: dv/dt = (K*(u(t-theta)-duty0*sgn)-v)/tau.
        Returns {"t": [...tick s...], "u": [...duty...],
        "vel": [(t, windowed v)], "t0": t0, "sign": sign}.
        Position noise (counts) is added before windowing, like
        encoder quantization.
        """
        rng = random.Random(seed)
        dt = 0.01
        n = int(dur / dt) + 1
        v = 0.0
        p = 0.0
        times, pos, duty = [], [], []
        for i in range(n):
            t = i * dt
            if t < t0:
                u = 0.0
            elif t < t0 + 0.4:
                u = duty_hold * (t - t0) / 0.4
            else:
                u = duty_hold
            # Delayed input for the plant.
            td = t - theta
            if td < t0:
                ud = 0.0
            elif td < t0 + 0.4:
                ud = duty_hold * (td - t0) / 0.4
            else:
                ud = duty_hold
            if abs(ud) <= duty0:
                v_ss = 0.0
            else:
                v_ss = k * (ud - duty0 * (1 if ud > 0 else -1))
            v += (v_ss - v) / tau * dt
            p += v * dt
            if abs(t * 10 - round(t * 10)) < 1e-9:  # 10 Hz samples
                times.append(t)
                pos.append(p + (rng.gauss(0.0, noise) if noise else 0.0))
                duty.append(u)
        # Everything is returned in "along" coordinates (motion
        # direction made positive): the tool fits v_along against
        # u_along, so a negative-direction leg is the same fit with
        # sign-flipped inputs.
        vel = windowed_velocity(times, pos, window=4)
        return {"t": times, "u": duty, "pos": pos,
                "vel": vel, "t0": t0, "sign": sign}

    def test_recovers_tau_k_duty0_theta(self):
        legs = [self._synth_driven_leg(30.0, seed=7),
                self._synth_driven_leg(50.0, seed=8)]
        res = fit_driven(legs)
        self.assertEqual(res["status"], "ok")
        self.assertAlmostEqual(res["tau_s"], 0.45, delta=0.10)
        self.assertAlmostEqual(res["K"], 15.0, delta=1.5)
        self.assertAlmostEqual(res["duty0"], 10.0, delta=2.0)
        # theta is the LOOP-relevant lag: plant dead time (0.30) PLUS
        # the 4-sample windowed velocity's ~0.15 s group delay
        # (window spans 0.3 s). The speed loop acts on v_est, so the
        # loop sees this total lag; the tool reports it uncorrected
        # and states the convention.
        self.assertAlmostEqual(res["theta_s"], 0.45, delta=0.12)

    def test_negative_direction_leg(self):
        legs = [self._synth_driven_leg(50.0, seed=9, sign=-1)]
        res = fit_driven(legs)
        self.assertEqual(res["status"], "ok")
        self.assertAlmostEqual(res["K"], 15.0, delta=2.0)
        self.assertAlmostEqual(res["tau_s"], 0.45, delta=0.12)

    def test_noise_drowned_driven_is_unidentifiable(self):
        legs = [self._synth_driven_leg(12.0, noise=50.0, seed=3)]
        res = fit_driven(legs)
        self.assertEqual(res["status"], "unidentifiable")


class TestPositionFit(unittest.TestCase):
    """Window-free cross-check: fit the same first-order plant to the
    POSITION series (integrated model output vs measured positions).
    The velocity-domain fit smears the rise through the 4-sample
    window (apparent tau grows with window length -- verified: V
    tau 0.08 at window 4 vs 0.21-0.25 at window 8), so the
    position-domain tau is the unbiased plant tau. Both fits must
    agree on K; the velocity R^2 of the position fit still gates
    identifiability."""

    def test_recovers_tau_k_duty0_theta_from_position(self):
        from tools.identify_stage0 import fit_position
        legs = [TestDrivenFit()._synth_driven_leg(30.0, seed=7),
                TestDrivenFit()._synth_driven_leg(50.0, seed=8)]
        res = fit_position(legs)
        self.assertEqual(res["status"], "ok")
        self.assertAlmostEqual(res["tau_s"], 0.45, delta=0.10)
        self.assertAlmostEqual(res["K"], 15.0, delta=1.5)
        self.assertAlmostEqual(res["duty0"], 10.0, delta=2.0)
        self.assertAlmostEqual(res["theta_s"], 0.30, delta=0.12)

    def test_noise_drowned_position_is_unidentifiable(self):
        from tools.identify_stage0 import fit_position
        legs = [TestDrivenFit()._synth_driven_leg(12.0, noise=50.0,
                                                   seed=3)]
        res = fit_position(legs)
        self.assertEqual(res["status"], "unidentifiable")


class TestStartDelay(unittest.TestCase):
    def test_delay_matches_theta_within_one_quantum(self):
        times, pos = synth_step(tau=0.45, v_ss=600.0, theta=0.30,
                                noise=0.0)
        d = start_delay_ms(times, pos, t0=1.0)
        # First >=3-count move: theta (0.30 s) + rise to 3 counts.
        self.assertIsNotNone(d)
        self.assertGreaterEqual(d, 300)
        self.assertLessEqual(d, 500)  # one BM quantum (100 ms) slack

    def test_no_motion_returns_none(self):
        times = [i * 0.1 for i in range(21)]
        pos = [0.0] * 21
        self.assertIsNone(start_delay_ms(times, pos, t0=1.0))


if __name__ == "__main__":
    unittest.main()
