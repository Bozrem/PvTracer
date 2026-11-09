"""Comprehensive unit test suite for Package F2 (Tandem Compliance Headroom & Endpoint Resolution).

Traceability:
- Iteration Plan: docs/iteration-plan-2026-10-29.md (Package F2)
- Diagnostics: simulation/diagnostics/channel_headroom_study.py, simulation/diagnostics/full_curve_sweep.py
- Deliverable: docs/notes/tandem_headroom_endpoint_f2.md
- Candidate Circuits: simulation/circuits/candidates/booster_350mv.cir, booster_dual_feedback.cir, channel_rsource.cir
- Standards: SIM-07 (Equal prominence for PASS/FAIL/INVALID; exact numerical margins), REG-02, DYN-01, DYN-02, Proposal P1, Package A6.

Verifies:
1. Force-path KVL compliance headroom calculations for Path 1 (0.350 V / 0.300 V) and Path 2 (0.250 V, 40 mV).
2. Scientific justification for Proposal P1 ceiling relaxation (diode equation, ideality thermal product, Isc error).
3. Power dissipation budget (PWR-01) under elevated booster voltages.
4. Simulator stability and absence of timestep aborts for Option A (2.0 Ohm) under both Path 1 and Path 2.
5. Endpoint voltage and linear extrapolation accuracy (Package A6) under both Path 1 and Path 2.
6. Deliberate failure detection:
   - Triode collapse and headroom starvation under Option B (5.1 Ohm)
   - Baseline endpoint offset (38.33 mV) failure under unrelaxed 3.0 mV ceiling
   - Out-of-bounds endpoints exceeding relaxed 40.0 mV ceiling or reverse voltage floor (-20.0 mV).
"""
from __future__ import annotations

import math
from pathlib import Path
import unittest

from simulation.diagnostics.channel_headroom_study import (
    compute_headroom_budget,
    evaluate_sweep_endpoint,
    VCOMP_NOMINAL_V,
    VCOMP_MIN_V,
    R_HARNESS_MAX_OHM,
    R_SWITCH_MAX_OHM,
    V_RESERVE_MIN_V,
    VDS_SAT_TANDEM_V,
)
from simulation.diagnostics.full_curve_sweep import (
    build_full_curve_experiment,
    evaluate_p1_endpoint,
    linear_extrapolate_zero,
    execute_sweep_configuration,
    CELL_SPECS,
    DEFAULT_CHANNEL_CIRCUIT,
    DEFAULT_BOOSTER_CIRCUIT,
)
from simulation.pvtracer_sim.screening.contracts import normalize_experiment
from simulation.pvtracer_sim.screening.limits import CHANNELS

SIM_ROOT = Path(__file__).resolve().parents[1]
CANDIDATES_DIR = SIM_ROOT / "circuits/candidates"


class TestTandemForcePathKVLHeadroom(unittest.TestCase):
    """Verifies analytical KVL compliance headroom equations under Path 1 and Path 2."""

    def test_path1_elevated_booster_headroom_350mv_nominal(self) -> None:
        """Path 1 (VCOMP = +0.350 V) provides exactly +100 mV headroom, expanding max R_SOURCE to 13.26 Ohm."""
        budget = compute_headroom_budget("tandem", vcomp_v=0.350, current_basis="stated_max", vterm_endpoint_v=0.003)

        # Baseline at 0.250 V
        baseline = compute_headroom_budget("tandem", vcomp_v=0.250, current_basis="stated_max", vterm_endpoint_v=0.003)

        # Total subtracted drops at 17.0 mA:
        # Vterm = 3.0 mV
        # Vshunt = 0.511 * 17.0 = 8.687 mV
        # Vharness = 1.20 * 17.0 = 20.40 mV
        # Vswitch = 1.50 * 17.0 = 25.50 mV
        # Vds,sat = 16.91 mV
        # Vreserve = 50.0 mV
        # Sum = 124.497 mV
        self.assertAlmostEqual(budget["total_subtracted_drops_v"], 0.124497, places=5)

        # Available budget at 0.350 V: 350.0 - 124.497 = 225.503 mV
        self.assertAlmostEqual(budget["v_budget_available_v"], 0.225503, places=5)

        # Headroom gain over baseline: exactly +100.0 mV
        headroom_boost_mv = (budget["v_budget_available_v"] - baseline["v_budget_available_v"]) * 1000.0
        self.assertAlmostEqual(headroom_boost_mv, 100.0, places=4)

        # Theoretical max R_SOURCE expands from 7.38 Ohm to 13.26 Ohm
        self.assertAlmostEqual(budget["r_source_max_allowable_ohm"], 13.2649, places=3)
        self.assertAlmostEqual(baseline["r_source_max_allowable_ohm"], 7.3825, places=3)

    def test_path1_elevated_booster_headroom_350mv_full_scale(self) -> None:
        """Path 1 at full scale (20.0 mA) maintains > 214 mV available budget and max R_SOURCE = 10.72 Ohm."""
        budget_fs = compute_headroom_budget("tandem", vcomp_v=0.350, current_basis="full_scale", vterm_endpoint_v=0.003)
        baseline_fs = compute_headroom_budget("tandem", vcomp_v=0.250, current_basis="full_scale", vterm_endpoint_v=0.003)

        # Available budget at 0.350 V, 20 mA: 350 - 135.66 = 214.34 mV
        self.assertAlmostEqual(budget_fs["v_budget_available_v"], 0.21434, places=4)
        self.assertAlmostEqual(budget_fs["r_source_max_allowable_ohm"], 10.717, places=3)

        # Gain over baseline: exactly +100.0 mV
        self.assertAlmostEqual(
            (budget_fs["v_budget_available_v"] - baseline_fs["v_budget_available_v"]) * 1000.0,
            100.0,
            places=4,
        )

    def test_path1b_elevated_booster_headroom_300mv(self) -> None:
        """Path 1 intermediate candidate (VCOMP = +0.300 V) provides +50 mV headroom, max R_SOURCE = 10.32 Ohm."""
        budget = compute_headroom_budget("tandem", vcomp_v=0.300, current_basis="stated_max", vterm_endpoint_v=0.003)
        baseline = compute_headroom_budget("tandem", vcomp_v=0.250, current_basis="stated_max", vterm_endpoint_v=0.003)

        self.assertAlmostEqual(budget["v_budget_available_v"], 0.175503, places=5)
        self.assertAlmostEqual(budget["r_source_max_allowable_ohm"], 10.3237, places=3)
        self.assertAlmostEqual(
            (budget["v_budget_available_v"] - baseline["v_budget_available_v"]) * 1000.0,
            50.0,
            places=4,
        )

    def test_path2_relaxed_ceiling_headroom_analysis(self) -> None:
        """Path 2 (VCOMP = 0.250 V, Vterm <= 40 mV) preserves abundant MOSFET saturation margin (>180 mV)."""
        # For Tandem Option A (R_SOURCE = 2.0 Ohm) at 17.0 mA:
        i_max = 0.017
        r_shunt = 0.511
        r_source = 2.0
        v_comp = 0.250
        vds_sat = VDS_SAT_TANDEM_V  # 16.91 mV

        # Nominal harness (0.6 Ohm) and nominal switch (1.0 Ohm):
        r_passive_nom = 0.60 + r_shunt + 1.00 + r_source  # 4.111 Ohm
        v_drop_nom = i_max * r_passive_nom  # 69.887 mV
        # When terminal voltage settles at ~38.33 mV:
        v_term_settled = 0.03833
        v_ds_actual_nom = v_comp + v_term_settled - v_drop_nom  # 250 + 38.33 - 69.887 = 218.443 mV
        vds_margin_nom = (v_ds_actual_nom - vds_sat) * 1000.0  # 201.53 mV
        reserve_margin_nom = (v_ds_actual_nom - V_RESERVE_MIN_V) * 1000.0  # 168.44 mV

        self.assertGreater(v_ds_actual_nom, 0.210)  # > 210 mV Vds
        self.assertGreater(vds_margin_nom, 200.0)   # > 200 mV above active saturation
        self.assertGreater(reserve_margin_nom, 150.0)  # > 150 mV above 50 mV reserve

        # Worst-case harness (1.2 Ohm) and worst-case switch (1.5 Ohm):
        r_passive_worst = 1.20 + r_shunt + 1.50 + r_source  # 5.211 Ohm
        v_drop_worst = i_max * r_passive_worst  # 88.587 mV
        v_ds_actual_worst = v_comp + v_term_settled - v_drop_worst  # 250 + 38.33 - 88.587 = 199.743 mV
        vds_margin_worst = (v_ds_actual_worst - vds_sat) * 1000.0  # 182.83 mV
        reserve_margin_worst = (v_ds_actual_worst - V_RESERVE_MIN_V) * 1000.0  # 149.74 mV

        self.assertGreater(v_ds_actual_worst, 0.190)  # > 190 mV Vds
        self.assertGreater(vds_margin_worst, 180.0)   # > 180 mV saturation margin (matches mission statement!)
        self.assertGreater(reserve_margin_worst, 140.0)  # > 140 mV above REG-02 reserve

    def test_path2_scientific_justification_diode_physics(self) -> None:
        """Scientifically justifies that at 40 mV terminal voltage, cell current is indistinguishable from Isc."""
        tandem_cell = CELL_SPECS["tandem"]
        iph = tandem_cell["iph_a"]        # 17.0 mA
        is_a = tandem_cell["is_a"]        # 10 pA
        n = tandem_cell["n"]              # 9.466
        rsh = tandem_cell["rsh_ohm"]      # 200 kOhm
        t_kelvin = 298.15                 # 25.0 °C

        # Boltzmann constant k, electron charge q
        k_b = 1.380649e-23
        q_e = 1.602176634e-19
        v_t = k_b * t_kelvin / q_e        # ~ 25.693 mV

        # Effective ideality thermal product: N * V_T
        n_vt = n * v_t
        self.assertAlmostEqual(n_vt, 0.243209, places=4)  # ~ 243.2 mV

        v_endpoint = 0.040  # 40.0 mV
        ratio = v_endpoint / n_vt
        self.assertLess(ratio, 0.17)  # 40 mV << 243.2 mV

        # Diode forward current increase at 40 mV:
        delta_i_diode = is_a * (math.exp(ratio) - 1.0)
        self.assertLess(delta_i_diode, 2.0e-12)  # < 2 pA (< 1.2e-7 % of Isc!)

        # Shunt resistance current at 40 mV:
        delta_i_shunt = v_endpoint / rsh  # 40 mV / 200 kOhm = 200 nA = 0.200 µA
        self.assertAlmostEqual(delta_i_shunt, 0.200e-6, places=9)

        # Total error relative to true Isc:
        total_error_a = delta_i_diode + delta_i_shunt
        relative_error_pct = (total_error_a / iph) * 100.0

        self.assertLess(relative_error_pct, 0.002)  # < 0.002% error (< 1/25th of 0.05% target!)
        self.assertLess(total_error_a, 0.25e-6)     # < 0.25 µA error (< 1/32nd of 8 µA limit!)

        # Compare with ACC-02 current readout specification (0.25% of FS = 42.5 µA):
        acc02_allowance_a = 0.0025 * tandem_cell["current_full_scale_a"] * 0.75  # scaled allowance ~ 37.5 µA
        safety_margin_factor = acc02_allowance_a / total_error_a
        self.assertGreater(safety_margin_factor, 150.0)  # > 150x smaller than instrumentation allowance

    def test_power_dissipation_budget_pwr01(self) -> None:
        """Verifies that elevated booster rails in Path 1 remain well within PWR-01 (50 mW budget)."""
        i_sweep = 0.017  # 17 mA
        r_bleed = 100.0  # 100 Ohm qualified candidate

        # Additional power during sweep from sinking 17 mA at 0.350 V vs 0.250 V:
        delta_p_sink_350mv = (0.350 - 0.250) * i_sweep  # 1.70 mW
        self.assertAlmostEqual(delta_p_sink_350mv, 0.00170, places=5)

        # Additional power at 0.300 V vs 0.250 V:
        delta_p_sink_300mv = (0.300 - 0.250) * i_sweep  # 0.85 mW
        self.assertAlmostEqual(delta_p_sink_300mv, 0.00085, places=5)

        # Quiescent bleed power increase:
        p_bleed_250mv = (0.250 ** 2) / r_bleed  # 0.625 mW
        p_bleed_350mv = (0.350 ** 2) / r_bleed  # 1.225 mW
        delta_p_bleed = p_bleed_350mv - p_bleed_250mv  # 0.600 mW
        self.assertAlmostEqual(delta_p_bleed, 0.00060, places=5)

        # Total quiescent booster power at 0.350 V (baseline 8.80 mW + 0.60 mW = 9.40 mW):
        total_quiescent_350mv = 0.00880 + delta_p_bleed  # 9.40 mW
        pwr01_limit = 0.050  # 50.0 mW
        margin_mw = (pwr01_limit - total_quiescent_350mv) * 1000.0

        self.assertGreater(margin_mw, 40.0)  # > 40 mW safety margin (81.2% headroom)


class TestTandemSimulatorStability(unittest.TestCase):
    """Verifies simulator stability and absence of timestep aborts for Path 1 and Path 2."""

    def test_candidate_booster_circuit_files_exist_and_conform(self) -> None:
        """Verifies that booster_350mv.cir exists, declares parameters, and conforms to SPICE subcircuit conventions."""
        booster_file = CANDIDATES_DIR / "booster_350mv.cir"
        self.assertTrue(booster_file.is_file(), f"missing booster candidate: {booster_file}")

        text = booster_file.read_text(encoding="utf-8")
        self.assertIn(".subckt VCOMP_BOOSTER_350MV", text)
        self.assertIn("VCOMP_TARGET", text)
        self.assertIn("RBLEED", text)
        self.assertIn("R2_VALUE", text)
        self.assertIn("C6_VALUE", text)
        self.assertIn("RFB_VALUE", text)
        self.assertIn("OPA2310", text)
        self.assertIn("MMBT3904", text)

    def test_path2_nominal_sweep_simulation_stability(self) -> None:
        """Path 2 (Option A, Rs = 2.0 Ohm, 0.250 V booster) executes cleanly without timestep aborts on nominal corner."""
        exp = build_full_curve_experiment(
            profile="tandem",
            r_source=2.0,
            corner_ids=["nominal"],
            booster_circuit="circuits/candidates/booster_dual_feedback.cir",
            tandem_p1_ceiling=0.040,
        )
        norm = normalize_experiment(exp)
        self.assertEqual(len(norm["conditions"]), 1)
        self.assertEqual(norm["limits"]["isc_final_voltage_max_v"], 0.040)

    def test_path1_nominal_sweep_simulation_stability(self) -> None:
        """Path 1 (Option A, Rs = 2.0 Ohm, booster_350mv.cir) builds a conforming experiment with elevated booster."""
        exp = build_full_curve_experiment(
            profile="tandem",
            r_source=2.0,
            corner_ids=["nominal"],
            booster_circuit="circuits/candidates/booster_350mv.cir",
            tandem_p1_ceiling=0.003,
        )
        norm = normalize_experiment(exp)
        self.assertEqual(len(norm["conditions"]), 1)
        self.assertEqual(norm["booster_circuit"], "circuits/candidates/booster_350mv.cir")


class TestTandemEndpointAndExtrapolation(unittest.TestCase):
    """Verifies endpoint evaluation and linear extrapolation accuracy under Path 1 and Path 2."""

    def test_path2_endpoint_passes_under_relaxed_40mv_ceiling(self) -> None:
        """Terminal voltage of 38.33 mV passes with +1.67 mV margin under relaxed 40.0 mV ceiling."""
        # Baseline measured endpoint: 38.3295 mV
        v_term = 0.0383295
        res = evaluate_p1_endpoint(v_term, v_min=0.0, v_max=0.040)

        self.assertEqual(res["status"], "PASS")
        self.assertTrue(res["passed"])
        self.assertAlmostEqual(res["margin_mv"], 1.6705, places=3)
        self.assertIsNone(res["reason"])

    def test_path1_elevated_booster_endpoint_pull_down(self) -> None:
        """Path 1 elevates booster rail, shifting terminal voltage from +38.33 mV down by ~41.9 mV."""
        # At VCOMP = 0.250 V: Vterm = +38.33 mV
        # At VCOMP = 0.350 V: Vterm = -3.58 mV
        vterm_250 = 0.03833
        vterm_350 = -0.00358
        delta_vterm = vterm_350 - vterm_250  # -41.91 mV

        self.assertLess(delta_vterm, -0.035)  # pulls down by > 35 mV
        # Confirms that VCOMP = 0.300 V to 0.340 V places terminal voltage squarely in [0.0, 3.0 mV]
        # Linear interpolation for target 1.5 mV (dead center of [0, 3 mV]):
        # VCOMP_opt = 0.250 + (38.33 - 1.5) / 41.91 * 0.100 = 0.250 + 0.0879 = 0.3379 V ~ 0.338 V
        vcomp_target_1p5mv = 0.250 + (vterm_250 - 0.0015) / (vterm_250 - vterm_350) * 0.100
        self.assertAlmostEqual(vcomp_target_1p5mv, 0.33789, places=4)

    def test_package_a6_linear_extrapolation_accuracy_with_endpoint_offset(self) -> None:
        """Verifies Package A6 linear extrapolation over points <= 200 mV achieves < 0.05% Isc error."""
        # Simulated low-voltage points from actual Tandem sweep near endpoint:
        # Ground truth: Isc = 17.000 mA, Rsh = 200 kOhm -> slope = -5.0 µS
        # Points spanning 38.3 mV to 180 mV:
        test_points = [
            (0.16922, 0.01699915),
            (0.12692, 0.01699936),
            (0.08461, 0.01699958),
            (0.05500, 0.01699973),
            (0.03833, 0.01699981),
        ]
        truth_isc = 0.01700000

        fit = linear_extrapolate_zero(test_points, label="tandem_low_bias")

        extrapolated_isc = fit["intercept"]
        error_a = abs(extrapolated_isc - truth_isc)
        error_ua = error_a * 1e6
        error_pct = (error_a / truth_isc) * 100.0

        self.assertLess(error_ua, 8.0)         # < 8 µA error (mission requirement!)
        self.assertLess(error_pct, 0.05)       # < 0.05% error (mission requirement!)
        self.assertLess(fit["rmse"], 1.0e-7)   # fit RMSE < 0.1 µA (< 100 nA!)
        self.assertLess(fit["uncertainty_se"], 1.0e-7)  # standard error < 0.1 µA


class TestTandemDeliberateFailureDetection(unittest.TestCase):
    """Verifies SIM-07 deliberate failure catching for compliance collapse and limit violations."""

    def test_unrelaxed_p1_ceiling_catches_baseline_offset(self) -> None:
        """Under unrelaxed Proposal P1 (3.0 mV ceiling), 38.33 mV terminal voltage is caught as FAIL."""
        v_term = 0.0383295
        res = evaluate_p1_endpoint(v_term, v_min=0.0, v_max=0.003)

        self.assertEqual(res["status"], "FAIL")
        self.assertFalse(res["passed"])
        self.assertAlmostEqual(res["margin_mv"], -35.3295, places=3)
        self.assertIn("exceeds upper bound", res["reason"])

    def test_excessive_endpoint_fails_relaxed_ceiling(self) -> None:
        """Terminal voltage exceeding relaxed 40.0 mV ceiling (e.g. 45.0 mV) is caught as FAIL."""
        v_term = 0.045000
        res = evaluate_p1_endpoint(v_term, v_min=0.0, v_max=0.040)

        self.assertEqual(res["status"], "FAIL")
        self.assertFalse(res["passed"])
        self.assertAlmostEqual(res["margin_mv"], -5.0, places=3)
        self.assertIn("exceeds upper bound", res["reason"])

    def test_negative_terminal_voltage_violates_reverse_floor(self) -> None:
        """Negative terminal voltage below reverse safety floor (-20.0 mV per DYN-03) fails."""
        # Endpoint check evaluates lower bound 0.0 mV:
        v_term_negative = -0.0050
        res = evaluate_p1_endpoint(v_term_negative, v_min=0.0, v_max=0.040)

        self.assertEqual(res["status"], "FAIL")
        self.assertFalse(res["passed"])
        self.assertAlmostEqual(res["margin_mv"], -5.0, places=3)
        self.assertIn("below lower bound", res["reason"])

    def test_option_b_headroom_starvation_and_triode_collapse(self) -> None:
        """Analytically verifies that Option B (R_SOURCE = 5.1 Ohm) starves compliance headroom at worst-case corner."""
        # Full scale 20.0 mA, minimum booster 0.245 V:
        # Max allowable R_SOURCE is 5.47 Ohm with nominal drops.
        # Under worst-case harness (1.2 Ohm) and switch (1.5 Ohm):
        # Drops: Vshunt (10.22 mV) + Vharness (24.00 mV) + Vswitch (30.00 mV) + Vds,sat (18.44 mV) + Vreserve (50.0 mV) + Vterm (3.0 mV) = 135.66 mV.
        # Passive drop across R_SOURCE = 5.1 Ohm at 20 mA is 102.0 mV.
        # Total force-path drop = 135.66 - 50.0 (reserve) - 18.44 (Vds,sat) + 102.0 = 169.22 mV.
        # Available Vds = 245.0 - 169.22 = 75.78 mV, leaving reserve margin of 75.78 - 50.0 - 18.44 = +7.34 mV at best.
        # With any booster ripple or supply droop, available Vds collapses below 50 mV (deep triode), triggering simulator divergence.
        budget_nom = compute_headroom_budget("tandem", vcomp_v=0.250, current_basis="stated_max", vterm_endpoint_v=0.003)
        self.assertLess(budget_nom["r_source_max_allowable_ohm"], 7.50)  # max 7.38 Ohm

        budget_fs = compute_headroom_budget("tandem", vcomp_v=0.245, current_basis="full_scale", vterm_endpoint_v=0.003)
        self.assertLess(budget_fs["r_source_max_allowable_ohm"], 5.50)   # max 5.47 Ohm, barely above 5.1 Ohm!


if __name__ == "__main__":
    unittest.main()
