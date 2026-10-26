"""Unit and verification tests for Channel AC Loop Gain and Dual Injection (DYN-01)."""
from __future__ import annotations

import math
from pathlib import Path
import unittest

from simulation.diagnostics.channel_loop_gain import (
    analyze_loop,
    dual_injection_loop_gain,
    run_analytical_fixture,
    run_booster_validation,
    run_channel_loop_gain,
    validate_bias,
)

SIM_ROOT = Path(__file__).resolve().parents[1]


class ChannelLoopGainTests(unittest.TestCase):
    def test_dual_injection_formula_algebraic_precision(self):
        # Verify algebraic equivalence to exact loop gain T = T0 * ZB / (ZA + ZB)
        ra = 1000.0
        rb = 100.0
        cb = 1e-9
        freq = 1e3
        s = 2j * math.pi * freq
        T0 = 1000.0 / (1.0 + s / (2.0 * math.pi * 100.0))
        ZB = 1.0 / (1.0 / rb + s * cb)
        T_exact = T0 * ZB / (ra + ZB)

        # Theoretical single-V and current injection responses:
        Tv = T0 + ra / ZB
        ip = -(1.0 + T0) * ZB / (ra + (1.0 + T0) * ZB)

        T_dual_list, Ti_list, z_ratio = dual_injection_loop_gain([Tv], [ip])
        T_dual = T_dual_list[0]

        self.assertAlmostEqual(T_exact.real, T_dual.real, places=12)
        self.assertAlmostEqual(T_exact.imag, T_dual.imag, places=12)
        rel_err = abs(T_dual - T_exact) / abs(T_exact)
        self.assertLess(rel_err, 1e-14)

    def test_analytical_fixture_dual_injection_matches_theory(self):
        # Run ngspice simulation of the analytical loop fixture
        res = run_analytical_fixture(ra=1000.0, rb=1000.0, cb=1e-9)
        self.assertEqual("PASS", res["status"])

        # Dual injection relative error must be well below 1e-4 (< 1e-6 typical)
        self.assertLess(res["worst_dual_rel_error"], 1e-5)

        # Single-V injection must exhibit massive error due to ZA ~ ZB
        self.assertGreater(res["worst_single_v_rel_error"], 100.0)

        # Loop analysis results must match exact analytical model
        exact = res["exact"]
        dual = res["dual"]
        self.assertEqual(len(exact["crossings"]), 1)
        self.assertEqual(len(dual["crossings"]), 1)
        self.assertAlmostEqual(exact["crossings"][0]["f_hz"], dual["crossings"][0]["f_hz"], delta=100.0)
        self.assertAlmostEqual(exact["phase_margin_deg"], dual["phase_margin_deg"], delta=0.5)

    def test_bias_validation_gating(self):
        # 1. Nominal regulated bias: passes
        nominal_op = {
            "v(dut_plus)": 0.40008,
            "v(cell_n)": 0.0,
            "v(vset)": 0.500,
            "v(vmeas)": 0.50001,
            "v(servo_out)": 1.191,
            "v(gate)": 1.190,
            "v(drain)": 0.408,
            "v(source)": 0.250,
            "i(v_truth)": 0.002,
        }
        ok, reasons, metrics = validate_bias(nominal_op, cmd_v=0.400)
        self.assertTrue(ok)
        self.assertEqual([], reasons)
        self.assertAlmostEqual(0.40008, metrics["vcell_v"], places=4)

        # 2. Railed servo output low (< 0.3 V): fails
        railed_servo_low = {**nominal_op, "v(servo_out)": 0.150}
        ok, reasons, _ = validate_bias(railed_servo_low, cmd_v=0.400)
        self.assertFalse(ok)
        self.assertTrue(any("SERVO_OUT is railed" in r for r in reasons))

        # 3. Railed servo output high (> 3.0 V): fails
        railed_servo_high = {**nominal_op, "v(servo_out)": 3.250}
        ok, reasons, _ = validate_bias(railed_servo_high, cmd_v=0.400)
        self.assertFalse(ok)
        self.assertTrue(any("SERVO_OUT is railed" in r for r in reasons))

        # 4. Railed gate voltage: fails
        railed_gate = {**nominal_op, "v(gate)": 0.120}
        ok, reasons, _ = validate_bias(railed_gate, cmd_v=0.400)
        self.assertFalse(ok)
        self.assertTrue(any("GATE is railed" in r for r in reasons))

        # 5. Terminal voltage error exceeding allowance: fails
        vcell_error_op = {**nominal_op, "v(dut_plus)": 1.200}
        ok, reasons, _ = validate_bias(vcell_error_op, cmd_v=0.400)
        self.assertFalse(ok)
        self.assertTrue(any("Vcell error" in r for r in reasons))

        # 6. Loop tracking error (VMEAS - VSET) exceeding allowance: fails
        loop_error_op = {**nominal_op, "v(vmeas)": 0.865}
        ok, reasons, _ = validate_bias(loop_error_op, cmd_v=0.400)
        self.assertFalse(ok)
        self.assertTrue(any("VMEAS-VSET loop error" in r for r in reasons))

    def test_booster_dual_vs_single_injection_agreement(self):
        # On booster circuit at FB_SENSE (op-amp input), single-V and dual injection agree <= 0.083%
        res_0 = run_booster_validation(load_ma=0.0)
        self.assertEqual("PASS", res_0["status"])
        self.assertLessEqual(res_0["max_rel_error_tgt0p1"], 0.0009)
        self.assertTrue(res_0["agrees_within_0p08_pct"])

        res_25 = run_booster_validation(load_ma=25.0)
        self.assertEqual("PASS", res_25["status"])
        self.assertLessEqual(res_25["max_rel_error_tgt0p1"], 0.0008)

    def test_channel_candidate_dual_injection_eliminates_high_frequency_artifact(self):
        # Run candidate channel with R_SOURCE=30 and C_PLUS=47n
        cand_params = {"RMEAS_IN": 1e5, "RINT": 1e5, "CINT": 4.7e-8, "RGATE": 100}
        res = run_channel_loop_gain(
            channel_circuit="circuits/candidates/channel_rsource.cir",
            parameters=cand_params,
            profile="perovskite",
            cmd_v=0.4,
            stop_s=0.02,
        )
        self.assertEqual("PASS", res["status"])
        self.assertTrue(res["bias_valid"])
        self.assertTrue(res["high_frequency_artifact_resolved"])

        # Single-V injection exhibits fake high-frequency crossings (> 100 kHz)
        single_crossings = res["single_v"]["all_unity_crossings"]
        self.assertGreater(len(single_crossings), 1)
        self.assertTrue(any(c["f_hz"] > 1e5 for c in single_crossings))

        # Dual injection eliminates the artifact: exactly 1 unity crossing
        dual_crossings = res["dual"]["all_unity_crossings"]
        self.assertEqual(len(dual_crossings), 1)
        fc = res["dual"]["crossover_hz"]
        pm = res["dual"]["phase_margin_deg"]
        self.assertAlmostEqual(581.6, fc, delta=50.0)
        self.assertGreaterEqual(pm, 70.0)

    def test_baseline_channel_fails_or_invalid_with_identified_cause(self):
        # Baseline channel.cir without source degeneration fails transient hold / times out
        res = run_channel_loop_gain(
            channel_circuit="circuits/channel.cir",
            profile="perovskite",
            cmd_v=0.4,
            stop_s=0.02,
            timeout_s=5.0,
        )
        self.assertEqual("INVALID", res["status"])
        self.assertGreater(len(res["reasons"]), 0)
        # Reason must explain the identified failure cause
        self.assertTrue(any("transient hold" in r or "timed out" in r or "Vcell error" in r for r in res["reasons"]))


if __name__ == "__main__":
    unittest.main()
