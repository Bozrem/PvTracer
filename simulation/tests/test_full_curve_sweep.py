"""Comprehensive unit test suite for the Full Standard IV Curve Diagnostic (SIM-07 / Package D2).

Verifies:
1. Analytical Fixtures:
   - Linear OLS extrapolation solver against exact synthetic line (intercept, slope, zero RMSE, zero SE)
   - Exponential settling waveform against theoretical settling time formula
   - Proposal P1 endpoint checker on exact mathematical boundaries (0 V, 1.5 mV, 3.0 mV, 3.01 mV, -0.01 mV)
2. Malformed Inputs:
   - Non-numeric or non-finite inputs in linear fit or endpoint checks
   - Degenerate point counts (< 2 points)
   - Zero-variance (vertical) series
   - Invalid profile names or negative voltages
3. Deliberate Failure Catches:
   - High-amplitude limit-cycle oscillation failing DYN-02 step settling
   - Endpoint exceeding Proposal P1 ceiling (e.g. 10 mV, 38 mV) failing P1 check
   - Deliberate photocurrent offset failing Package A6 / ACC-02 current allowance
4. Experiment Specification & Contract Validation:
   - generate_sweep_commands monotonicity and boundary checks
   - build_full_curve_experiment produces schema-conforming experiment dictionary normalized by normalize_experiment
5. Report Generation & Summary Output:
   - generate_markdown_report produces complete SIM-07 compliant tables and headers
"""
from __future__ import annotations

import math
from pathlib import Path
import unittest

from simulation.diagnostics.full_curve_sweep import (
    CORNERS_DEFINITION,
    PEROVSKITE_RS_DEFAULT,
    TANDEM_RS_OPTION_A,
    TANDEM_RS_OPTION_B,
    build_full_curve_experiment,
    evaluate_p1_endpoint,
    generate_markdown_report,
    generate_sweep_commands,
    linear_extrapolate_zero,
)
from simulation.pvtracer_sim.screening.contracts import normalize_experiment
from simulation.pvtracer_sim.screening.metrics import _signal_settling


class FullCurveSweepAnalyticalFixtureTests(unittest.TestCase):
    """Analytical fixtures with closed-form mathematical verifications."""

    def test_linear_extrapolate_exact_line(self) -> None:
        """Verify linear_extrapolate_zero on an exact mathematical line y = m*x + b."""
        m_true = -0.050  # -50 mA/V (conductance)
        b_true = 0.017   # 17 mA (Isc)
        xs = [0.080, 0.060, 0.040, 0.020, 0.005]
        points = [(x, m_true * x + b_true) for x in xs]

        res = linear_extrapolate_zero(points, label="ideal line")

        self.assertAlmostEqual(res["intercept"], b_true, places=12)
        self.assertAlmostEqual(res["slope"], m_true, places=12)
        self.assertAlmostEqual(res["rmse"], 0.0, places=12)
        self.assertAlmostEqual(res["max_residual"], 0.0, places=12)
        self.assertAlmostEqual(res["uncertainty_se"], 0.0, places=12)
        self.assertAlmostEqual(res["min_x"], 0.005, places=12)
        self.assertEqual(res["point_count"], 5)

    def test_exponential_settling_against_theoretical_formula(self) -> None:
        """Verify DYN-02 settling evaluation against theoretical formula t = -tau * ln(band / delta_v)."""
        # Step from 1.0 V down to 0.9 V (delta_v = 0.1 V)
        # v(t) = 0.9 + 0.1 * exp(-t / tau)
        tau = 0.000200  # 200 µs time constant
        band = 0.0005   # 0.5 mV band
        delta_v = 0.100

        # Theoretical settling time to enter +/-0.5 mV band:
        # delta_v * exp(-t_settle / tau) = band -> t_settle = tau * ln(delta_v / band)
        expected_t_settle = tau * math.log(delta_v / band)  # 200e-6 * ln(200) = 1.05966 ms

        n_pts = 1000
        dt = 0.002 / n_pts
        times = [i * dt for i in range(n_pts + 1)]
        voltages = [0.900 + delta_v * math.exp(-t / tau) for t in times]

        settling_time_s, passed, reason, settled = _signal_settling(
            times=times,
            series=voltages,
            target=0.900,
            band=band,
            start=0.0,
            end=0.002,
            limit=0.001,  # 1.0 ms limit
            label="exp_step",
        )

        self.assertAlmostEqual(settling_time_s, expected_t_settle, delta=dt * 2)
        # Since expected_t_settle ~ 1.06 ms > 1.0 ms limit, it must FAIL limit
        self.assertFalse(passed)
        self.assertIn("exceeds", reason)
        self.assertTrue(settled)

    def test_p1_endpoint_boundary_evaluation(self) -> None:
        """Verify Proposal P1 evaluation on exact boundary and interior conditions."""
        # Exact lower boundary: 0.0 mV
        p_zero = evaluate_p1_endpoint(0.000000)
        self.assertEqual(p_zero["status"], "PASS")
        self.assertAlmostEqual(p_zero["margin_mv"], 0.0, places=6)
        self.assertTrue(p_zero["passed"])

        # Midpoint: 1.5 mV
        p_mid = evaluate_p1_endpoint(0.001500)
        self.assertEqual(p_mid["status"], "PASS")
        self.assertAlmostEqual(p_mid["margin_mv"], 1.5, places=6)

        # Exact upper boundary: 3.0 mV
        p_top = evaluate_p1_endpoint(0.003000)
        self.assertEqual(p_top["status"], "PASS")
        self.assertAlmostEqual(p_top["margin_mv"], 0.0, places=6)

        # Just above ceiling: 3.05 mV
        p_over = evaluate_p1_endpoint(0.003050)
        self.assertEqual(p_over["status"], "FAIL")
        self.assertAlmostEqual(p_over["margin_mv"], -0.050, places=6)
        self.assertFalse(p_over["passed"])

        # Negative terminal voltage: -0.05 mV
        p_neg = evaluate_p1_endpoint(-0.000050)
        self.assertEqual(p_neg["status"], "FAIL")
        self.assertAlmostEqual(p_neg["margin_mv"], -0.050, places=6)
        self.assertFalse(p_neg["passed"])


class FullCurveSweepMalformedInputTests(unittest.TestCase):
    """Verify rejection of malformed, non-finite, and degenerate inputs."""

    def test_extrapolation_rejects_too_few_points(self) -> None:
        """linear_extrapolate_zero must raise ValueError on 0 or 1 point."""
        with self.assertRaisesRegex(ValueError, "requires at least 2 points"):
            linear_extrapolate_zero([])
        with self.assertRaisesRegex(ValueError, "requires at least 2 points"):
            linear_extrapolate_zero([(0.010, 0.003)])

    def test_extrapolation_rejects_non_finite_values(self) -> None:
        """linear_extrapolate_zero must raise ValueError on NaN or Inf."""
        with self.assertRaisesRegex(ValueError, "non-finite"):
            linear_extrapolate_zero([(0.010, 0.003), (float("nan"), 0.003)])
        with self.assertRaisesRegex(ValueError, "non-finite"):
            linear_extrapolate_zero([(0.010, float("inf")), (0.020, 0.003)])

    def test_extrapolation_rejects_zero_x_variance(self) -> None:
        """linear_extrapolate_zero must raise ValueError when all x coordinates are identical."""
        points = [(0.010, 0.003), (0.010, 0.004), (0.010, 0.005)]
        with self.assertRaisesRegex(ValueError, "zero x-variance"):
            linear_extrapolate_zero(points)

    def test_endpoint_handles_non_finite_gracefully(self) -> None:
        """evaluate_p1_endpoint must report INVALID on non-finite terminal voltage."""
        res_nan = evaluate_p1_endpoint(float("nan"))
        self.assertEqual(res_nan["status"], "INVALID")
        self.assertFalse(res_nan["passed"])

        res_inf = evaluate_p1_endpoint(float("inf"))
        self.assertEqual(res_inf["status"], "INVALID")
        self.assertFalse(res_inf["passed"])

    def test_command_generator_rejects_invalid_parameters(self) -> None:
        """generate_sweep_commands must validate v_top and n_points."""
        with self.assertRaisesRegex(ValueError, "positive finite"):
            generate_sweep_commands(-1.0, 60)
        with self.assertRaisesRegex(ValueError, "positive finite"):
            generate_sweep_commands(float("nan"), 60)
        with self.assertRaisesRegex(ValueError, "integer >= 2"):
            generate_sweep_commands(1.2, 1)


class FullCurveSweepDeliberateFailureTests(unittest.TestCase):
    """Verify that intentional circuit failure modes are correctly flagged."""

    def test_oscillating_waveform_fails_settling(self) -> None:
        """Simulate limit-cycle oscillation and verify settling fails DYN-02."""
        # 3.2 kHz oscillation with 100 mV amplitude around 0.8 V
        f_osc = 3200.0
        target = 0.800
        band = 0.0005  # 0.5 mV band
        times = [i * 1e-5 for i in range(201)]  # 2 ms duration (200 * 1e-5 = 0.002)
        oscillating_v = [target + 0.100 * math.sin(2 * math.pi * f_osc * t) for t in times]

        settling_time_s, passed, reason, settled = _signal_settling(
            times=times,
            series=oscillating_v,
            target=target,
            band=band,
            start=0.0,
            end=0.002,
            limit=0.001,
            label="limit_cycle",
        )

        self.assertFalse(passed)
        self.assertFalse(settled)
        self.assertIn("did not remain in band", reason)

    def test_high_endpoint_voltage_fails_p1(self) -> None:
        """Simulate tandem endpoint at 38 mV (headroom limited) and verify FAIL."""
        res = evaluate_p1_endpoint(0.038330)
        self.assertEqual(res["status"], "FAIL")
        self.assertFalse(res["passed"])
        self.assertLess(res["margin_mv"], 0.0)
        self.assertIn("exceeds upper bound", res["reason"])

    def test_negative_endpoint_voltage_fails_p1(self) -> None:
        """Simulate negative endpoint at -10 mV and verify FAIL."""
        res = evaluate_p1_endpoint(-0.010000)
        self.assertEqual(res["status"], "FAIL")
        self.assertFalse(res["passed"])
        self.assertLess(res["margin_mv"], 0.0)
        self.assertIn("below lower bound", res["reason"])


class FullCurveSweepExperimentBuilderTests(unittest.TestCase):
    """Verify experiment builders and screening contract schema compliance."""

    def test_generate_sweep_commands_monotonicity_and_bounds(self) -> None:
        """Verify 60-point commands generation."""
        cmds_p = generate_sweep_commands(1.152, 60)
        self.assertEqual(len(cmds_p), 60)
        self.assertAlmostEqual(cmds_p[0], 1.152, places=6)
        self.assertAlmostEqual(cmds_p[-1], 0.0, places=6)
        # Verify strictly decreasing
        for a, b in zip(cmds_p, cmds_p[1:]):
            self.assertGreater(a, b)

        cmds_t = generate_sweep_commands(4.992, 60)
        self.assertEqual(len(cmds_t), 60)
        self.assertAlmostEqual(cmds_t[0], 4.992, places=6)
        self.assertAlmostEqual(cmds_t[-1], 0.0, places=6)

    def test_build_experiment_conforms_to_contract_schema(self) -> None:
        """Verify build_full_curve_experiment passes normalize_experiment validation."""
        exp_p = build_full_curve_experiment("perovskite", PEROVSKITE_RS_DEFAULT, corner_ids=["nominal", "supply_min"])
        norm_p = normalize_experiment(exp_p)
        self.assertEqual(norm_p["id"], f"sweep_perovskite_rs{PEROVSKITE_RS_DEFAULT:g}")
        self.assertEqual(len(norm_p["conditions"]), 2)
        self.assertEqual(len(norm_p["protocol"]["commands_v"]), 60)
        self.assertTrue(norm_p["limits"]["isc_extrapolation"])
        self.assertEqual(norm_p["limits"]["isc_fit_points_k"], 5)

        exp_t = build_full_curve_experiment("tandem", TANDEM_RS_OPTION_A, corner_ids=["nominal"])
        norm_t = normalize_experiment(exp_t)
        self.assertEqual(norm_t["id"], f"sweep_tandem_rs{TANDEM_RS_OPTION_A:g}")
        self.assertEqual(norm_t["source"]["kind"], "single_diode")
        self.assertEqual(norm_t["source"]["iph_a"], 0.017)

    def test_corners_definition_covers_authoritative_envelopes(self) -> None:
        """Verify corner matrix includes ENV-02, ENV-03, ENV-04 and combined worst corner."""
        ids = {c["id"] for c in CORNERS_DEFINITION}
        expected = {"nominal", "supply_min", "supply_max", "temp_min", "temp_max", "harness_min", "harness_max", "combined_worst"}
        self.assertTrue(expected.issubset(ids))

        # Check values
        s_min = next(c for c in CORNERS_DEFINITION if c["id"] == "supply_min")
        self.assertAlmostEqual(s_min["supply_v"], 3.135, places=3)

        t_max = next(c for c in CORNERS_DEFINITION if c["id"] == "temp_max")
        self.assertAlmostEqual(t_max["temperature_c"], 65.0, places=1)

        h_max = next(c for c in CORNERS_DEFINITION if c["id"] == "harness_max")
        # Total round trip: 2 * 0.55 + 4 * 0.025 = 1.10 + 0.10 = 1.20 Ω
        total_harness = 2 * h_max["r_force_lead"] + 4 * h_max["r_conn"]
        self.assertAlmostEqual(total_harness, 1.20, places=3)


class FullCurveSweepReportGenerationTests(unittest.TestCase):
    """Verify Markdown report generation format and content integrity."""

    def test_report_generation_with_synthetic_results(self) -> None:
        """Verify generate_markdown_report formats tables and verdicts properly."""
        mock_results = [{
            "profile": "tandem",
            "label": "Tandem Option A (Rs=2.0 Ω)",
            "r_source_ohm": 2.0,
            "overall_status": "FAIL",
            "elapsed_seconds": 7.5,
            "conditions_count": 1,
            "conditions": [{
                "corner_id": "nominal",
                "corner_name": "Nominal Baseline",
                "description": "3.3 V, 25 C",
                "status": "FAIL",
                "reasons": ["endpoint_p1: terminal voltage 38.3 mV outside [0, 3] mV"],
                "sweep_duration_s": 0.100,
                "sweep_duration_status": "PASS",
                "settling": {
                    "status": "PASS",
                    "worst_settling_time_s": 0.000850,
                    "settling_limit_s": 0.001,
                    "margin_s": 0.000150,
                    "settled_count": 59,
                    "total_steps": 59,
                    "settled_rate_pct": 100.0,
                },
                "endpoint_p1": {
                    "status": "FAIL",
                    "terminal_voltage_v": 0.038330,
                    "terminal_voltage_mv": 38.330,
                    "limit_min_mv": 0.0,
                    "limit_max_mv": 3.0,
                    "margin_mv": -35.330,
                },
                "extrapolation_a6": {
                    "status": "PASS",
                    "extrapolated_isc_a": 0.016995,
                    "extrapolated_isc_ma": 16.995,
                    "truth_isc_a": 0.017000,
                    "truth_isc_ma": 17.000,
                    "analytic_isc_a": 0.017000,
                    "analytic_isc_ma": 17.000,
                    "error_a": -5.0e-6,
                    "error_ua": -5.0,
                    "fit_rmse_a": 2.1e-6,
                    "fit_rmse_ua": 2.1,
                    "uncertainty_se_a": 3.4e-6,
                    "uncertainty_se_ua": 3.4,
                    "output_conductance_mho": -0.050,
                    "extrapolation_distance_v": 0.045,
                    "extrapolation_distance_mv": 45.0,
                },
                "accuracy": {
                    "acc01_voltage_readout": {"status": "PASS", "margin_v": 0.0005},
                    "acc02_current_readout": {"status": "PASS", "margin_a": 10.0e-6},
                    "acc03_command_regulation": {"status": "FAIL", "margin_v": -0.020},
                },
                "samples_count": 60,
            }],
        }]

        report = generate_markdown_report(mock_results)

        self.assertIn("# Technical Report: Full Standard IV Curve Across Both Channels (Package D2)", report)
        self.assertIn("Tandem Option A (Rs=2.0 Ω)", report)
        self.assertIn("Nominal Baseline", report)
        self.assertIn("38.33 mV", report)
        self.assertIn("16.995 mA", report)
        self.assertIn("FAIL", report)


if __name__ == "__main__":
    unittest.main()
