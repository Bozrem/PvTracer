"""Unit tests for Channel Degeneration Value and Headroom Study (Track B Package B2).

Verifies:
- Analytical headroom formula precision against manual derivation.
- Parameter validation (rejecting negative or non-numeric R_SOURCE, invalid profile).
- SIM-07 deliberate failure case: excessive R_SOURCE causing compliance headroom collapse
  (Vds < 50 mV) is caught and scored FAIL.
- Recommended operating values satisfy compliance and stability criteria.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from simulation.diagnostics.channel_headroom_study import (
    compute_headroom_budget,
    evaluate_ac_stability,
    evaluate_step_settling,
    evaluate_sweep_endpoint,
    run_headroom_study,
    format_study_report,
    VCOMP_NOMINAL_V,
    VCOMP_MIN_V,
    R_HARNESS_MAX_OHM,
    R_SWITCH_MAX_OHM,
    V_RESERVE_MIN_V,
)


class TestChannelHeadroomStudy(unittest.TestCase):
    """Test suite for analytical headroom calculations, validations, and SIM-07 compliance."""

    def test_analytical_headroom_budget_perovskite_stated_max(self):
        """Analytical headroom formula matches manual derivation for Perovskite (stated max 3.0 mA)."""
        res_nom = compute_headroom_budget("perovskite", vcomp_v=0.250, current_basis="stated_max")
        # Manual calculation:
        # Vcomp = 0.250 V
        # I = 3.0 mA = 0.003 A
        # Vterm = 3.0 mV
        # Vshunt = 3.01 ohm * 3.0 mA = 9.03 mV
        # Vharness = 1.2 ohm * 3.0 mA = 3.60 mV
        # Vswitch = 1.5 ohm * 3.0 mA = 4.50 mV
        # Vds,sat = 6.93 mV
        # Vreserve = 50.0 mV
        # Total drops = 3.0 + 9.03 + 3.60 + 4.50 + 6.93 + 50.0 = 77.06 mV
        # Available = 250 - 77.06 = 172.94 mV
        # R_source,max = 172.94 mV / 3.0 mA = 57.6467 ohm
        self.assertAlmostEqual(res_nom["total_subtracted_drops_v"], 0.07706, places=5)
        self.assertAlmostEqual(res_nom["v_budget_available_v"], 0.17294, places=5)
        self.assertAlmostEqual(res_nom["r_source_max_allowable_ohm"], 57.6467, places=3)

        # Minimum booster corner Vcomp = 0.245 V:
        # Available = 245 - 77.06 = 167.94 mV
        # R_source,max = 167.94 / 3.0 = 55.98 ohm
        res_min = compute_headroom_budget("perovskite", vcomp_v=0.245, current_basis="stated_max")
        self.assertAlmostEqual(res_min["v_budget_available_v"], 0.16794, places=5)
        self.assertAlmostEqual(res_min["r_source_max_allowable_ohm"], 55.9800, places=3)

    def test_analytical_headroom_budget_perovskite_full_scale(self):
        """Analytical headroom formula matches manual derivation for Perovskite (full scale 3.5 mA)."""
        # I = 3.5 mA = 0.0035 A, Vcomp = 0.245 V, Vds,sat = 7.70 mV
        # Total drops = 3.0 + 3.01*3.5 (10.535) + 1.2*3.5 (4.20) + 1.5*3.5 (5.25) + 7.70 + 50.0 = 80.685 mV
        # Available = 245 - 80.685 = 164.315 mV
        # R_source,max = 164.315 / 3.5 = 46.947 ohm
        res = compute_headroom_budget("perovskite", vcomp_v=0.245, current_basis="full_scale")
        self.assertAlmostEqual(res["total_subtracted_drops_v"], 0.080685, places=5)
        self.assertAlmostEqual(res["v_budget_available_v"], 0.164315, places=5)
        self.assertAlmostEqual(res["r_source_max_allowable_ohm"], 46.9471, places=3)

    def test_analytical_headroom_budget_tandem_stated_max(self):
        """Analytical headroom formula matches manual derivation for Tandem (stated max 17.0 mA)."""
        res_nom = compute_headroom_budget("tandem", vcomp_v=0.250, current_basis="stated_max")
        # Manual calculation:
        # Vcomp = 0.250 V
        # I = 17.0 mA = 0.017 A
        # Vterm = 3.0 mV
        # Vshunt = 0.511 ohm * 17.0 mA = 8.687 mV
        # Vharness = 1.2 ohm * 17.0 mA = 20.40 mV
        # Vswitch = 1.5 ohm * 17.0 mA = 25.50 mV
        # Vds,sat = 16.91 mV
        # Vreserve = 50.0 mV
        # Total drops = 3.0 + 8.687 + 20.40 + 25.50 + 16.91 + 50.0 = 124.497 mV
        # Available = 250 - 124.497 = 125.503 mV
        # R_source,max = 125.503 mV / 17.0 mA = 7.3825 ohm
        self.assertAlmostEqual(res_nom["total_subtracted_drops_v"], 0.124497, places=5)
        self.assertAlmostEqual(res_nom["v_budget_available_v"], 0.125503, places=5)
        self.assertAlmostEqual(res_nom["r_source_max_allowable_ohm"], 7.3825, places=3)

        # Minimum booster corner Vcomp = 0.245 V:
        # Available = 245 - 124.497 = 120.503 mV
        # R_source,max = 120.503 / 17.0 = 7.0884 ohm
        res_min = compute_headroom_budget("tandem", vcomp_v=0.245, current_basis="stated_max")
        self.assertAlmostEqual(res_min["v_budget_available_v"], 0.120503, places=5)
        self.assertAlmostEqual(res_min["r_source_max_allowable_ohm"], 7.0884, places=3)

    def test_analytical_headroom_budget_tandem_full_scale(self):
        """Analytical headroom formula matches manual derivation for Tandem (full scale 20.0 mA)."""
        # I = 20.0 mA = 0.020 A, Vcomp = 0.245 V, Vds,sat = 18.44 mV
        # Total drops = 3.0 + 0.511*20 (10.22) + 1.2*20 (24.0) + 1.5*20 (30.0) + 18.44 + 50.0 = 135.66 mV
        # Available = 245 - 135.66 = 109.34 mV
        # R_source,max = 109.34 / 20.0 = 5.467 ohm
        res = compute_headroom_budget("tandem", vcomp_v=0.245, current_basis="full_scale")
        self.assertAlmostEqual(res["total_subtracted_drops_v"], 0.13566, places=5)
        self.assertAlmostEqual(res["v_budget_available_v"], 0.10934, places=5)
        self.assertAlmostEqual(res["r_source_max_allowable_ohm"], 5.4670, places=3)

    def test_parameter_validation_rejects_invalid_inputs(self):
        """Validates that negative, non-numeric, or invalid parameters are rejected with ValueError."""
        # Negative R_SOURCE
        with self.assertRaises(ValueError):
            evaluate_ac_stability("perovskite", -10.0)
        with self.assertRaises(ValueError):
            evaluate_step_settling("perovskite", -5.0)
        with self.assertRaises(ValueError):
            evaluate_sweep_endpoint("perovskite", -20.0)

        # Zero R_SOURCE
        with self.assertRaises(ValueError):
            evaluate_ac_stability("tandem", 0.0)

        # Non-numeric R_SOURCE
        with self.assertRaises(ValueError):
            evaluate_ac_stability("perovskite", "thirty")  # type: ignore

        # Invalid profile
        with self.assertRaises(ValueError):
            compute_headroom_budget("unsupported_channel")
        with self.assertRaises(ValueError):
            evaluate_ac_stability("unsupported_channel", 30.0)

        # Invalid Vcomp
        with self.assertRaises(ValueError):
            compute_headroom_budget("perovskite", vcomp_v=-0.25)

    def test_sim07_deliberate_failure_perovskite_excessive_rsource(self):
        """SIM-07 requirement: excessive R_SOURCE (75 ohm) collapses headroom and is scored FAIL."""
        # Perovskite theoretical max is ~56 ohm. Rs = 75 ohm steals compliance headroom,
        # forcing MOSFET Vds < 50 mV (violating REG-02 reserve).
        res = evaluate_sweep_endpoint("perovskite", r_source=75.0)
        self.assertEqual("FAIL", res["status"])
        self.assertLess(res["compliance_reserve_margin_v"], 0.0)
        self.assertLess(res["vds_v"], 0.050)
        # Verify reason identifies headroom reserve violation
        self.assertTrue(any("compliance reserve" in r or "fails 50 mV" in r for r in res["reasons"]))

    def test_sim07_deliberate_failure_tandem_excessive_rsource(self):
        """SIM-07 requirement: excessive R_SOURCE (12 ohm) collapses tandem headroom and is scored FAIL."""
        # Tandem theoretical max is ~7.1 ohm. Rs = 12 ohm causes severe compliance failure.
        res = evaluate_sweep_endpoint("tandem", r_source=12.0)
        self.assertEqual("FAIL", res["status"])
        self.assertLess(res["compliance_reserve_margin_v"], 0.0)
        self.assertLess(res["vds_v"], 0.050)
        self.assertTrue(any("compliance reserve" in r or "fails 50 mV" in r for r in res["reasons"]))

    def test_perovskite_recommended_candidate_30_ohm(self):
        """Candidate R_SOURCE = 30 ohm for Perovskite satisfies stability, settling, and headroom."""
        # 1. AC Stability
        ac = evaluate_ac_stability("perovskite", r_source=30.0)
        self.assertEqual("PASS", ac["status"])
        self.assertGreaterEqual(ac["phase_margin_deg"], 60.0)
        self.assertLessEqual(ac["crossover_hz"], 1000.0)
        self.assertFalse(ac["has_high_frequency_artifact"])

        # 2. Step settling
        step = evaluate_step_settling("perovskite", r_source=30.0)
        self.assertEqual("PASS", step["status"])
        self.assertLessEqual(step["settling_time_s"], 0.001)

        # 3. Sweep endpoint
        ep = evaluate_sweep_endpoint("perovskite", r_source=30.0)
        self.assertEqual("PASS", ep["status"])
        self.assertGreaterEqual(ep["compliance_reserve_margin_v"], 0.0)
        self.assertGreaterEqual(ep["vds_v"], 0.050)
        self.assertLessEqual(ep["terminal_v"], 0.003)

    def test_format_study_report_generates_markdown(self):
        """Format report generates non-empty markdown table containing required sections."""
        res = run_headroom_study(
            profile="both",
            perovskite_rs_list=[30.0],
            tandem_rs_list=[5.1],
        )
        report = format_study_report(res)
        self.assertIn("# Channel Degeneration Value and Headroom Study", report)
        self.assertIn("Analytical Compliance Headroom Budget Derivation", report)
        self.assertIn("Trade-off Curve Analysis", report)
        self.assertIn("Perovskite", report)
        self.assertIn("Tandem", report)


if __name__ == "__main__":
    unittest.main()
