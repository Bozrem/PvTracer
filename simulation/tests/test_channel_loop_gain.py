"""Unit and verification tests for Channel AC Loop Gain and Dual Injection (DYN-01)."""
from __future__ import annotations

import math
from pathlib import Path
import unittest

from simulation.diagnostics.channel_loop_gain import (
    CJ_ENVELOPE,
    analyze_loop,
    compute_step_damping,
    dual_injection_loop_gain,
    dynamic_cell_impedance,
    dynamic_cell_resistance,
    evaluate_channel_cj_sweep,
    run_analytical_fixture,
    run_booster_validation,
    run_channel_loop_gain,
    run_transient_step_damping,
    thermal_voltage_v,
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
        self.assertLessEqual(res_25["max_rel_error_tgt0p1"], 0.0009)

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
        # Baseline uncompensated channel without source degeneration fails transient hold / times out
        res = run_channel_loop_gain(
            channel_circuit="circuits/candidates/channel_original.cir",
            profile="perovskite",
            cmd_v=0.4,
            stop_s=0.02,
            timeout_s=5.0,
        )
        self.assertEqual("INVALID", res["status"])
        self.assertGreater(len(res["reasons"]), 0)
        # Reason must explain the identified failure cause
        self.assertTrue(any("transient hold" in r or "timed out" in r or "Vcell error" in r for r in res["reasons"]))

    def test_dynamic_cell_resistance_and_impedance(self):
        # 1. Thermal voltage at 25 C is ~25.69 mV (k*T/q)
        vt = thermal_voltage_v(25.0)
        self.assertAlmostEqual(0.02569, vt, places=4)

        # 2. Operating at flat photocurrent plateau (cmd_v = 0.4V, Icell ~ 2.996 mA, Iph = 3.0 mA)
        # r_diode is very large (> 100 MOhm), so dynamic resistance is dominated by Rsh (100k) + Rs (0.5)
        r_flat = dynamic_cell_resistance(
            iph_a=3.0e-3, i_cell_a=2.996e-3, n=1.757, is_a=1e-14, temperature_c=25.0, rsh_ohm=100e3, rs_ohm=0.5, v_cell_v=0.4
        )
        self.assertAlmostEqual(100e3, r_flat, delta=100.0)

        # 3. Operating near Voc (open circuit, Icell = 0 A)
        # r_diode = n * Vt / Iph = 1.757 * 0.02569 / 3e-3 = ~15.05 Ohm
        r_voc = dynamic_cell_resistance(
            iph_a=3.0e-3, i_cell_a=0.0, n=1.757, is_a=1e-14, temperature_c=25.0, rsh_ohm=100e3, rs_ohm=0.5
        )
        self.assertAlmostEqual(15.55, r_voc, delta=0.5)

        # 4. Small-signal AC dynamic impedance across frequency
        # At DC (f = 0), Z_cell matches r_cell
        z_dc = dynamic_cell_impedance(
            freq_hz=0.0, iph_a=3.0e-3, i_cell_a=2.996e-3, n=1.757, cj_f=1e-6, is_a=1e-14, rsh_ohm=100e3, rs_ohm=0.5, v_cell_v=0.4
        )
        self.assertAlmostEqual(r_flat, z_dc.real, delta=1.0)
        self.assertAlmostEqual(0.0, z_dc.imag, delta=1.0)

        # At high frequency (10 MHz), Cj shorts junction, |Z_cell| -> Rs = 0.5 Ohm
        z_hf = dynamic_cell_impedance(
            freq_hz=10e6, iph_a=3.0e-3, i_cell_a=2.996e-3, n=1.757, cj_f=1e-6, is_a=1e-14, rsh_ohm=100e3, rs_ohm=0.5, v_cell_v=0.4
        )
        self.assertAlmostEqual(0.5, abs(z_hf), delta=0.05)

        # Plant pole frequency: f_p = 1 / (2*pi*Rsh*Cj) = 1.5915 Hz
        f_p = 1.0 / (2.0 * math.pi * 100e3 * 1e-6)
        z_pole = dynamic_cell_impedance(
            freq_hz=f_p, iph_a=3.0e-3, i_cell_a=2.996e-3, n=1.757, cj_f=1e-6, is_a=1e-14, rsh_ohm=100e3, rs_ohm=0.5, v_cell_v=0.4
        )
        # At pole frequency, junction phase angle is -45 degrees
        junc_z = z_pole - 0.5
        phase_deg = math.degrees(math.atan2(junc_z.imag, junc_z.real))
        self.assertAlmostEqual(-45.0, phase_deg, delta=0.5)

    def test_step_damping_log_decrement_analytical(self):
        # 1. Canonical 2nd-order response with zeta = 0.5
        # Expected overshoot: M_p = exp(-pi*zeta/sqrt(1-zeta^2)) = exp(-pi*0.5/sqrt(0.75)) = 16.30%
        # Equivalent PM: arctan(2*zeta/sqrt(sqrt(4*zeta^4+1)-2*zeta^2)) = ~51.8 deg >= 50 deg
        t = [i * 1e-5 for i in range(2000)]
        wn = 2.0 * math.pi * 500.0
        zeta_target = 0.5
        wd = wn * math.sqrt(1.0 - zeta_target**2)
        phi = math.acos(zeta_target)
        y_0p5 = [1.0 - math.exp(-zeta_target * wn * time) / math.sqrt(1.0 - zeta_target**2) * math.sin(wd * time + phi) for time in t]

        res_0p5 = compute_step_damping(t, y_0p5, y_initial=0.0, y_final=1.0)
        self.assertEqual("OK", res_0p5["status"])
        self.assertAlmostEqual(16.3, res_0p5["overshoot_pct"], delta=0.5)
        self.assertAlmostEqual(0.50, res_0p5["damping_ratio_zeta"], delta=0.02)
        self.assertGreaterEqual(res_0p5["pm_equivalent_deg"], 50.0)
        self.assertTrue(res_0p5["damping_pass"])

        # 2. Monotonic response (critically damped or overdamped, zeta >= 1.0)
        y_mono = [1.0 - math.exp(-time * 1000.0) for time in t]
        res_mono = compute_step_damping(t, y_mono, y_initial=0.0, y_final=1.0)
        self.assertEqual("OK", res_mono["status"])
        self.assertEqual(0.0, res_mono["overshoot_pct"])
        self.assertEqual(1.0, res_mono["damping_ratio_zeta"])
        self.assertEqual(90.0, res_mono["pm_equivalent_deg"])
        self.assertTrue(res_mono["damping_pass"])

        # 3. Severely underdamped response (M_p = 72.8%, as reported in audit for baseline perovskite)
        y_under = [1.0 - math.exp(-0.1 * wn * time) / math.sqrt(1.0 - 0.01) * math.sin(wn * math.sqrt(0.99) * time + math.acos(0.1)) for time in t]
        res_under = compute_step_damping(t, y_under, y_initial=0.0, y_final=1.0)
        self.assertEqual("OK", res_under["status"])
        self.assertAlmostEqual(72.9, res_under["overshoot_pct"], delta=1.0)
        self.assertAlmostEqual(0.10, res_under["damping_ratio_zeta"], delta=0.02)
        self.assertLess(res_under["pm_equivalent_deg"], 20.0)
        self.assertFalse(res_under["damping_pass"])

    def test_realistic_dynamic_cell_loop_gain_flags_underdamped_baseline(self):
        # Evaluating realistic perovskite cell at C_J = 1 uF on uncompensated baseline
        # Phase margin collapses to ~14.6 deg (violating authoritative DYN-01 target >= 60.0 deg)
        res = run_channel_loop_gain(
            profile="perovskite",
            cmd_v=0.4,
            cell_model="realistic",
            cj=1.0e-6,
            target_pm_deg=60.0,
            max_fc_hz=1000.0,
        )
        self.assertEqual("FAIL", res["status"])
        self.assertTrue(res["bias_valid"])
        pm = res["dual"]["phase_margin_deg"]
        fc = res["dual"]["crossover_hz"]
        self.assertIsNotNone(pm)
        self.assertLess(pm, 60.0)
        self.assertAlmostEqual(14.6, pm, delta=3.0)
        self.assertAlmostEqual(513.0, fc, delta=50.0)
        self.assertTrue(any("phase margin" in r for r in res["reasons"]))

    def test_realistic_dynamic_cell_loop_gain_flags_crossover_explosion_at_1nf(self):
        # At small coupon capacitance (C_J = 1 nF), crossover explodes to ~4891 Hz
        # (violating authoritative DYN-01 ceiling fc <= 1000 Hz)
        res = run_channel_loop_gain(
            profile="perovskite",
            cmd_v=0.4,
            cell_model="realistic",
            cj=1.0e-9,
            target_pm_deg=60.0,
            max_fc_hz=1000.0,
        )
        self.assertEqual("FAIL", res["status"])
        self.assertTrue(res["bias_valid"])
        fc = res["dual"]["crossover_hz"]
        self.assertIsNotNone(fc)
        self.assertGreater(fc, 1000.0)
        self.assertAlmostEqual(4891.3, fc, delta=200.0)
        self.assertTrue(any("crossover frequency" in r for r in res["reasons"]))

    def test_subcircuit_pv_cell_instantiation(self):
        # Instantiate actual subcircuit PV_CELL_PEROVSKITE from pv_cell.cir
        res = run_channel_loop_gain(
            profile="perovskite",
            cmd_v=0.4,
            cell_model="subcircuit",
            cj=1.0e-6,
            target_pm_deg=60.0,
            max_fc_hz=1000.0,
        )
        self.assertEqual("FAIL", res["status"])
        self.assertTrue(res["bias_valid"])
        self.assertAlmostEqual(0.400, res["bias"]["vcell_v"], places=3)
        pm = res["dual"]["phase_margin_deg"]
        self.assertAlmostEqual(14.6, pm, delta=3.0)

    def test_time_domain_damping_verification_cross_check(self):
        # Physical time-domain transient step response cross-check
        # +10 mV step from 0.400 V to 0.410 V with C_J = 1 uF
        res = run_transient_step_damping(
            profile="perovskite",
            base_v=0.400,
            step_v=0.010,
            cj=1.0e-6,
            cell_model="realistic",
            step_time_s=0.05,
        )
        self.assertEqual("OK", res["status"])
        # Severe underdamped overshoot (~73%, zeta ~0.10)
        self.assertGreater(res["overshoot_pct"], 60.0)
        self.assertLess(res["damping_ratio_zeta"], 0.2)
        self.assertFalse(res["damping_pass"])

    def test_cj_envelope_sweep_evaluates_full_matrix(self):
        # Sweep all 4 corners: 1 nF, 100 nF, 1 uF, 10 uF
        res_sweep = evaluate_channel_cj_sweep(
            profile="perovskite",
            cmd_v=0.4,
            cj_list=CJ_ENVELOPE,
            cell_model="realistic",
            target_pm_deg=60.0,
            max_fc_hz=1000.0,
        )
        self.assertEqual("FAIL", res_sweep["status"])
        self.assertEqual(4, len(res_sweep["runs"]))
        for cj_val in CJ_ENVELOPE:
            self.assertIn(cj_val, res_sweep["runs"])
            run_res = res_sweep["runs"][cj_val]
            self.assertTrue(run_res["bias_valid"])
            # All uncompensated baseline corners fail DYN-01
            self.assertEqual("FAIL", run_res["status"])


if __name__ == "__main__":
    unittest.main()
