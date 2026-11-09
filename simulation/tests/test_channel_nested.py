"""Unit tests for Nested Local Current-Loop Alternative (Track B Package B3).

Verifies:
- Circuit syntax and subcircuit pin/parameter interface (PVTRACER_CHANNEL, 14 pins).
- Analytical compliance headroom budget formulas against manual derivations.
- Compliance headroom recovery (>90 mV savings vs B2 passive degeneration).
- Parameter validation (rejecting negative, zero, non-numeric, or unsupported inputs).
- SIM-07 deliberate failure case: excessive inner sense resistance (R_S_INNER >= 12 ohm)
  collapses compliance headroom reserve and is scored FAIL.
- SIM-07 verdict handling: reports PASS, FAIL, and INVALID with equal prominence and reason messages.
- Bill of Materials (BOM) and power dissipation budget (<1.0 mW allocation).
- Closed-loop transfer function mathematical fixture (Gm, loop gain, crossover).
- Markdown comparison report formatting.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

from simulation.diagnostics.channel_nested import (
    compute_nested_headroom_budget,
    compute_nested_bom_and_power,
    compute_nested_closed_loop_model,
    evaluate_nested_sweep_endpoint,
    run_cross_architecture_comparison,
    format_nested_comparison_report,
    DEFAULT_R_S_INNER_OHM,
    DEFAULT_R_DIV1_OHM,
    DEFAULT_R_DIV2_OHM,
    DEFAULT_C_DIV_F,
    VCOMP_NOMINAL_V,
    VCOMP_MIN_V,
    R_HARNESS_MAX_OHM,
    R_SWITCH_MAX_OHM,
    V_RESERVE_MIN_V,
    VDS_SAT_PEROVSKITE_V,
    VDS_SAT_TANDEM_V,
    SIM_ROOT,
)

CANDIDATE_CIRCUIT = SIM_ROOT / "circuits" / "candidates" / "channel_nested.cir"

EXPECTED_PINS = [
    "FORCE_P", "VCOMP", "SENSE_P", "SENSE_N", "VSET", "SWEEP_EN",
    "3V3", "VBIAS", "VMEAS", "SERVO_OUT", "GATE_INJ", "GATE", "SOURCE", "DRAIN",
]


class TestChannelNestedSubcircuit(unittest.TestCase):
    """Subcircuit pinout, parameter interface, and syntax validation."""

    def test_subcircuit_file_exists(self):
        """Candidate circuit file channel_nested.cir exists in circuits/candidates/."""
        self.assertTrue(CANDIDATE_CIRCUIT.is_file(), f"Missing {CANDIDATE_CIRCUIT}")

    def test_subcircuit_14_pin_interface(self):
        """Candidate circuit matches the standard PVTRACER_CHANNEL 14-pin interface."""
        text = CANDIDATE_CIRCUIT.read_text(encoding="utf-8")
        subckt_match = re.search(r"^\.subckt\s+PVTRACER_CHANNEL\s+([^\n\r]+)", text, re.IGNORECASE | re.MULTILINE)
        self.assertIsNotNone(subckt_match, "PVTRACER_CHANNEL .subckt definition not found")
        tokens = subckt_match.group(1).split()

        pins = []
        for tok in tokens:
            if tok.upper().startswith("PARAMS:"):
                break
            pins.append(tok)

        self.assertEqual(len(pins), 14, f"Expected 14 pins, got {len(pins)}: {pins}")
        self.assertEqual(pins, EXPECTED_PINS, f"Pin sequence mismatch:\nGot:  {pins}\nWant: {EXPECTED_PINS}")

    def test_candidate_params_exposed(self):
        """Candidate parameters R_S_INNER and R_SOURCE alias are declared in PARAMS."""
        text = CANDIDATE_CIRCUIT.read_text(encoding="utf-8")
        self.assertIn("R_S_INNER", text)
        self.assertIn("R_SOURCE", text)
        self.assertIn("R_DIV1", text)
        self.assertIn("R_DIV2", text)
        self.assertIn("C_DIV", text)


class TestChannelNestedHeadroomBudget(unittest.TestCase):
    """Analytical compliance headroom calculations and savings vs B2 passive degeneration."""

    def test_analytical_budget_tandem_stated_max(self):
        """Analytical headroom budget matches manual derivation for Tandem stated max (17 mA)."""
        res = compute_nested_headroom_budget("tandem", r_s_inner=0.5, vcomp_v=0.250, current_basis="stated_max")
        # Manual calculation:
        # Vcomp = 0.250 V
        # I = 17.0 mA
        # Vterm = 3.0 mV
        # Vshunt = 0.511 * 17 mA = 8.687 mV
        # Vharness = 1.2 * 17 mA = 20.40 mV
        # Vswitch = 1.5 * 17 mA = 25.50 mV
        # Vds,sat = 16.91 mV
        # Vreserve = 50.0 mV
        # Total fixed drops = 3.0 + 8.687 + 20.40 + 25.50 + 16.91 + 50.0 = 124.497 mV
        # Available = 250.0 - 124.497 = 125.503 mV
        # R_s_max = 125.503 / 17.0 = 7.3825 ohm
        # V_inner_drop = 17 mA * 0.5 ohm = 8.5 mV
        # Margin = 125.503 - 8.5 = 117.003 mV
        # B2 drop (5.1 ohm) = 17 * 5.1 = 86.7 mV
        # Headroom savings = 86.7 - 8.5 = 78.2 mV
        self.assertAlmostEqual(res["total_fixed_drops_v"], 0.124497, places=5)
        self.assertAlmostEqual(res["v_budget_available_v"], 0.125503, places=5)
        self.assertAlmostEqual(res["r_s_max_allowable_ohm"], 7.3825, places=3)
        self.assertAlmostEqual(res["v_inner_drop_v"], 0.0085, places=5)
        self.assertAlmostEqual(res["compliance_reserve_margin_v"], 0.117003, places=5)
        self.assertAlmostEqual(res["headroom_savings_v"], 0.0782, places=4)
        self.assertTrue(res["passes_compliance_reserve"])

    def test_analytical_budget_tandem_full_scale_headroom_recovery(self):
        """Nested loop achieves >90 mV compliance headroom recovery at full scale (20 mA)."""
        res = compute_nested_headroom_budget("tandem", r_s_inner=0.5, vcomp_v=0.245, current_basis="full_scale")
        # Manual calculation:
        # Vcomp = 0.245 V (min booster corner)
        # I = 20.0 mA
        # Vterm = 3.0 mV
        # Vshunt = 0.511 * 20 mA = 10.22 mV
        # Vharness = 1.2 * 20 mA = 24.0 mV
        # Vswitch = 1.5 * 20 mA = 30.0 mV
        # Vds,sat = 18.44 mV
        # Vreserve = 50.0 mV
        # Total fixed drops = 3.0 + 10.22 + 24.0 + 30.0 + 18.44 + 50.0 = 135.66 mV
        # Available = 245.0 - 135.66 = 109.34 mV
        # R_s_max = 109.34 / 20.0 = 5.4670 ohm
        # V_inner_drop = 20 mA * 0.5 ohm = 10.0 mV
        # Margin = 109.34 - 10.0 = 99.34 mV
        # B2 drop (5.1 ohm) = 20 * 5.1 = 102.0 mV
        # Headroom savings = 102.0 - 10.0 = 92.0 mV (0.092 V)
        self.assertAlmostEqual(res["total_fixed_drops_v"], 0.13566, places=5)
        self.assertAlmostEqual(res["v_budget_available_v"], 0.10934, places=5)
        self.assertAlmostEqual(res["r_s_max_allowable_ohm"], 5.4670, places=3)
        self.assertAlmostEqual(res["compliance_reserve_margin_v"], 0.09934, places=5)
        self.assertAlmostEqual(res["headroom_savings_v"], 0.0920, places=4)
        # Must exceed 90 mV savings target per Package B3 specification
        self.assertGreater(res["headroom_savings_v"], 0.090)
        self.assertTrue(res["passes_compliance_reserve"])

    def test_analytical_budget_perovskite(self):
        """Analytical headroom budget matches manual derivation for Perovskite."""
        res = compute_nested_headroom_budget("perovskite", r_s_inner=0.5, vcomp_v=0.245, current_basis="stated_max")
        # I = 3.0 mA, Vcomp = 0.245 V, Vds,sat = 6.93 mV
        # Total drops = 3.0 + 3.01*3 (9.03) + 1.2*3 (3.6) + 1.5*3 (4.5) + 6.93 + 50.0 = 77.06 mV
        # Available = 245 - 77.06 = 167.94 mV
        # Inner drop = 3 mA * 0.5 = 1.5 mV
        # Margin = 167.94 - 1.5 = 166.44 mV
        # B2 drop (30 ohm) = 3 mA * 30 = 90.0 mV
        # Savings = 90.0 - 1.5 = 88.5 mV
        self.assertAlmostEqual(res["v_budget_available_v"], 0.16794, places=5)
        self.assertAlmostEqual(res["compliance_reserve_margin_v"], 0.16644, places=5)
        self.assertAlmostEqual(res["headroom_savings_v"], 0.0885, places=4)
        self.assertTrue(res["passes_compliance_reserve"])


class TestChannelNestedValidationAndSim07(unittest.TestCase):
    """Parameter validation and SIM-07 deliberate failure assertions."""

    def test_parameter_validation_rejects_invalid_inputs(self):
        """Rejects negative, non-numeric, or out-of-range parameters with ValueError."""
        with self.assertRaises(ValueError):
            compute_nested_headroom_budget("tandem", r_s_inner=-0.5)
        with self.assertRaises(ValueError):
            compute_nested_headroom_budget("tandem", r_s_inner=0.0)
        with self.assertRaises(ValueError):
            compute_nested_headroom_budget("tandem", r_s_inner="half")  # type: ignore
        with self.assertRaises(ValueError):
            compute_nested_headroom_budget("tandem", vcomp_v=-0.25)
        with self.assertRaises(ValueError):
            compute_nested_headroom_budget("unknown_channel")
        with self.assertRaises(ValueError):
            compute_nested_headroom_budget("tandem", current_basis="invalid_basis")
        with self.assertRaises(ValueError):
            compute_nested_closed_loop_model("tandem", r_cell=-100.0)
        with self.assertRaises(ValueError):
            compute_nested_closed_loop_model("tandem", r_cell=100.0, r_s_inner=-1.0)

    def test_sim07_deliberate_failure_tandem_excessive_rs_inner(self):
        """SIM-07 requirement: excessive R_S_INNER (12.0 ohm) collapses headroom and fails reserve."""
        # For Tandem at min booster corner, max allowable Rs is ~5.47 ohm.
        # Rs = 12.0 ohm causes compliance reserve margin < 0.
        res = compute_nested_headroom_budget("tandem", r_s_inner=12.0, vcomp_v=0.245, current_basis="full_scale")
        self.assertFalse(res["passes_compliance_reserve"])
        self.assertLess(res["compliance_reserve_margin_v"], 0.0)
        self.assertLess(res["mosfet_vds_v"], 0.050)

    def test_sim07_deliberate_failure_perovskite_excessive_rs_inner(self):
        """SIM-07 requirement: excessive R_S_INNER (75.0 ohm) collapses perovskite headroom."""
        # For Perovskite at min booster corner, max allowable Rs is ~56.0 ohm.
        # Rs = 75.0 ohm causes compliance reserve margin < 0.
        res = compute_nested_headroom_budget("perovskite", r_s_inner=75.0, vcomp_v=0.245, current_basis="stated_max")
        self.assertFalse(res["passes_compliance_reserve"])
        self.assertLess(res["compliance_reserve_margin_v"], 0.0)

    def test_sim07_verdict_reporting_prominence(self):
        """SIM-07 requirement: SPICE evaluations report status and reasons structure."""
        # Calling evaluate_nested_sweep_endpoint should return dict with 'status' and 'reasons'
        res = evaluate_nested_sweep_endpoint("tandem", r_s_inner=0.5)
        self.assertIn("status", res)
        self.assertIn(res["status"], ("PASS", "FAIL", "INVALID"))
        self.assertIn("reasons", res)
        self.assertIsInstance(res["reasons"], list)
        if res["status"] in ("FAIL", "INVALID"):
            self.assertGreater(len(res["reasons"]), 0, "Non-PASS status must provide explanatory reasons")


class TestChannelNestedBomAndPower(unittest.TestCase):
    """BOM component count and power dissipation budget assertions."""

    def test_bom_count_delta(self):
        """Nested loop adds exactly 1 active op-amp section and 7 passive components."""
        res = compute_nested_bom_and_power("tandem", r_s_inner=0.5)
        self.assertEqual(res["added_active_count"], 1)
        self.assertEqual(res["added_passive_count"], 7)
        self.assertEqual(len(res["added_passives"]), 7)

    def test_power_dissipation_within_spec_allocation(self):
        """Total added power is well below 1.0 mW specification allocation (<0.30 mW typ)."""
        res = compute_nested_bom_and_power("tandem", r_s_inner=0.5, current_basis="full_scale")
        # Added power breakdown:
        # Op-amp quiescent: 3.3 V * 17 uA = 0.056 mW typ (0.083 mW max)
        # R_S_INNER: (20 mA)^2 * 0.5 ohm = 0.200 mW
        # Command divider: (3.0 V)^2 / 101k = 0.089 mW
        # Total typ = 0.056 + 0.200 + 0.089 = 0.345 mW
        self.assertLess(res["total_added_power_max_mw"], 1.0)
        self.assertTrue(res["passes_power_budget"])
        self.assertLess(res["p_rsense_mw"], 0.25)


class TestChannelNestedDynamicModelAndReport(unittest.TestCase):
    """Closed-loop mathematical transfer function model and reporting."""

    def test_closed_loop_model_tandem(self):
        """Mathematical model verifies alpha, Gm, loop gain factor, and crossover."""
        model = compute_nested_closed_loop_model(
            profile="tandem",
            r_cell=300.0,
            r_s_inner=0.5,
            r_div1=100000.0,
            r_div2=1000.0,
            r_int=100000.0,
            c_int=4.7e-8,
        )
        # alpha = 1000 / 101000 = 0.00990099
        # Gm = alpha / 0.5 = 0.01980198 A/V
        # A_diff = 174000 / 499000 = 0.348697
        # Loop gain DC factor = 0.348697 * 0.01980198 * 300 = 2.07148
        # tau_int = 100k * 47n = 0.0047 s
        # omega_c = 2.07148 / 0.0047 = 440.74 rad/s
        # fc = 440.74 / (2 * pi) = 70.15 Hz
        self.assertAlmostEqual(model["alpha"], 1000.0 / 101000.0, places=6)
        self.assertAlmostEqual(model["gm_a_per_v"], (1000.0 / 101000.0) / 0.5, places=5)
        self.assertAlmostEqual(model["a_diff"], 174000.0 / 499000.0, places=5)
        self.assertAlmostEqual(model["tau_int_s"], 0.0047, places=5)
        self.assertAlmostEqual(model["crossover_hz"], 70.15, places=1)

    def test_cross_architecture_comparison_and_format_report(self):
        """Cross-architecture comparison runs and report formatting generates Markdown."""
        data = run_cross_architecture_comparison("tandem")
        self.assertEqual(data["profile"], "tandem")
        self.assertEqual(data["b2_r_source_ohm"], 5.1)
        self.assertEqual(data["nested_r_s_inner_ohm"], 0.5)

        report = format_nested_comparison_report(data)
        self.assertIn("# Local Current-Loop Alternative Evaluation", report)
        self.assertIn("Compliance Headroom & Savings Comparison", report)
        self.assertIn("Bill of Materials (BOM) & Power Impact", report)
        self.assertIn("Dynamic Modeling & Trade-Off Analysis", report)
        self.assertIn("Final Recommendation", report)
        self.assertIn("channel_nested.cir", report)
        self.assertIn("channel_rsource.cir", report)


if __name__ == "__main__":
    unittest.main()
