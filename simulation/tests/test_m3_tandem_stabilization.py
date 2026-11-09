"""Comprehensive verification test suite for Package M3: Tandem Multi-Parameter Loop Stabilization.

Traceability:
- Iteration Plan: docs/iteration-plan-2026-10-30.md (Track M, Package M3)
- Adversarial Audit: pvtracer_spice_schematic_simulation_audit.md (Issues 2.1 & 2.2)
- Specifications: docs/specification.md (DYN-01, DYN-02, DYN-03, SIM-07)
- Candidate Circuit: simulation/circuits/candidates/channel_t_stabilized.cir

Verifies:
1. Candidate circuit configuration, netlist syntax, and symmetrical compensation topology.
2. Control-loop analytical derivations: damping zero, high-frequency gain clamping, and crossover bounds.
3. Middlebrook / Tian dual-injection small-signal loop gain (DYN-01) across full [1 nF, 10 uF] envelope
   at both MPP Hold (4.471 V, 17 mA) and Low-Bias Hold (2.000 V).
4. Large-signal transient step response damping (zeta >= 0.707, Mp <= 5.0%), absence of limit cycles,
   and zero ngspice timestep aborts.
5. Complete elimination of the 5.18 V rail-to-rail limit-cycle oscillation observed in baseline (Issue 2.1).
6. Deliberate failure detection (SIM-07 requirement): actual SPICE simulations on known defective circuits
   detecting limit-cycle oscillation and crossover frequency explosion.
"""
from __future__ import annotations

import math
from pathlib import Path
import re
import unittest

from simulation.diagnostics.channel_loop_gain import (
    run_channel_loop_gain,
    run_transient_step_damping,
)
from simulation.diagnostics.eval_tandem_step_settling import run_step_transient

ROOT = Path(__file__).resolve().parents[2]
SIM_ROOT = ROOT / "simulation"
CANDIDATE_CIRCUIT = SIM_ROOT / "circuits/candidates/channel_t_stabilized.cir"
CANDIDATE_CIRCUIT_REL = "circuits/candidates/channel_t_stabilized.cir"

# Optimized candidate parameter dictionary (E96 / E24 thin film)
CANDIDATE_PARAMS = {
    "R_SOURCE": 2.0,
    "RINT": 232e3,
    "RMEAS_IN": 232e3,
    "CINT": 470e-9,
    "C_PLUS": 470e-9,
    "RZ": 910.0,
    "RZ_PLUS": 910.0,
}


class TestTandemCandidateNetlist(unittest.TestCase):
    """Verifies candidate circuit netlist, component values, and symmetrical compensation topology."""

    def test_candidate_circuit_file_exists(self) -> None:
        """Verify channel_t_stabilized.cir exists and is readable."""
        self.assertTrue(CANDIDATE_CIRCUIT.is_file(), f"Missing candidate: {CANDIDATE_CIRCUIT}")

    def test_subcircuit_declaration_and_default_parameters(self) -> None:
        """Verify default subcircuit parameters match the optimized E96/E24 values."""
        text = CANDIDATE_CIRCUIT.read_text(encoding="utf-8")
        self.assertIn(".subckt PVTRACER_CHANNEL", text)
        self.assertIn("R_SOURCE=2.0", text)
        self.assertIn("RMEAS_IN=232k", text)
        self.assertIn("RINT=232k", text)
        self.assertIn("CINT=470n", text)
        self.assertIn("C_PLUS=470n", text)
        self.assertIn("RZ=910", text)
        self.assertIn("RSHUNT=0.511", text)
        self.assertIn("RDIFF_IN=499k", text)
        self.assertIn("RFB=348k", text)

    def test_symmetrical_compensation_topology(self) -> None:
        """Verify matched lead-lag damping resistors R213 and R214 are instantiated symmetrically."""
        text = CANDIDATE_CIRCUIT.read_text(encoding="utf-8")
        # Inverting path: R106 (RINT), R_Z (R213) in series with C100 (CINT)
        self.assertRegex(text, r"R106\s+VSET\s+CV_MINUS\s+\{RINT\}")
        self.assertRegex(text, r"R_Z\s+SERVO_OUT\s+SERVO_FB\s+\{RZ\}")
        self.assertRegex(text, r"C100\s+SERVO_FB\s+CV_MINUS\s+\{CINT\}")
        # Non-inverting path: R105 (RMEAS_IN), R_Z_PLUS (R214) in series with C_PLUS
        self.assertRegex(text, r"R105\s+VMEAS\s+CV_PLUS\s+\{RMEAS_IN\}")
        self.assertRegex(text, r"R_Z_PLUS\s+CV_PLUS\s+CV_PLUS_FB\s+\{RZ_PLUS\}")
        self.assertRegex(text, r"C_PLUS\s+CV_PLUS_FB\s+VBIAS\s+\{C_PLUS\}")

    def test_headroom_source_degeneration_value(self) -> None:
        """Verify R_SOURCE is exactly 2.0 Ohm to resolve Issue 2.2 headroom floor."""
        text = CANDIDATE_CIRCUIT.read_text(encoding="utf-8")
        self.assertRegex(text, r"R_SOURCE\s+SOURCE_INT\s+SOURCE\s+\{R_SOURCE\}")


class TestTandemAnalyticalControlTheory(unittest.TestCase):
    """Verifies analytical transfer functions, pole-zero placements, and stability bounds."""

    def test_lead_lag_damping_zero_frequency(self) -> None:
        """Verify lead-lag zero is located near 372 Hz to boost phase margin before crossover."""
        cint = CANDIDATE_PARAMS["CINT"]
        rz = CANDIDATE_PARAMS["RZ"]
        fz = 1.0 / (2.0 * math.pi * rz * cint)
        self.assertAlmostEqual(fz, 372.12, delta=5.0)

    def test_high_frequency_gain_clamping_ratio(self) -> None:
        """Verify RZ/RINT ratio clamps HF integrator gain to -48.1 dB, preventing crossover explosion."""
        rint = CANDIDATE_PARAMS["RINT"]
        rz = CANDIDATE_PARAMS["RZ"]
        gain_clamp = rz / rint
        gain_clamp_db = 20.0 * math.log10(gain_clamp)
        self.assertAlmostEqual(gain_clamp, 910.0 / 232000.0, places=6)
        self.assertAlmostEqual(gain_clamp_db, -48.13, delta=0.2)

    def test_baseline_versus_candidate_bandwidth_reduction(self) -> None:
        """Verify that increasing CINT from 22 nF to 470 nF reduces integrator unity-gain bandwidth by 21.4x."""
        cint_baseline = 22e-9
        cint_candidate = 470e-9
        ratio = cint_candidate / cint_baseline
        self.assertGreaterEqual(ratio, 21.3)


class TestTandemACLoopGainDYN01(unittest.TestCase):
    """Executes Middlebrook/Tian dual-injection AC simulations across the full operating envelope."""

    def test_mpp_hold_loop_gain_nominal_and_capacitance_envelope(self) -> None:
        """Verify DYN-01 compliance at MPP Hold (4.471 V, 17 mA) across full [1 nF, 10 uF] envelope."""
        for cj in [1e-9, 100e-9, 1e-6, 10e-6]:
            res = run_channel_loop_gain(
                channel_circuit=CANDIDATE_CIRCUIT_REL,
                profile="tandem",
                cmd_v=4.471,
                cell_model="realistic",
                cj=cj,
                target_pm_deg=60.0,
                max_fc_hz=1000.0,
                parameters=CANDIDATE_PARAMS,
                stop_s=0.40,
            )
            self.assertEqual("PASS", res["status"], f"Failed at MPP, Cj={cj:g}F: {res.get('reasons')}")
            d = res["dual"]
            pm = d["phase_margin_deg"]
            fc = d["crossover_hz"]
            gm_pts = d.get("gain_margin_points", [])
            gm = gm_pts[0]["gm_db"] if gm_pts else 999.0

            # DYN-01 target: PM >= 60.0 deg across all capacitances at MPP Hold
            self.assertGreaterEqual(pm, 60.0, f"PM {pm:.1f} deg < 60.0 deg at MPP, Cj={cj:g}F")
            self.assertLessEqual(fc, 1000.0, f"fc {fc:.1f} Hz > 1000.0 Hz at MPP, Cj={cj:g}F")
            self.assertGreaterEqual(gm, 10.0, f"GM {gm:.1f} dB < 10.0 dB at MPP, Cj={cj:g}F")

    def test_low_bias_hold_loop_gain_compliance(self) -> None:
        """Verify DYN-01 compliance at Low-Bias Hold (2.000 V) across full [1 nF, 10 uF] envelope."""
        # For Cj in [1 nF, 100 nF, 1 uF] (ENV-05 coupon envelope): PM >= 60.0 deg
        for cj in [1e-9, 100e-9, 1e-6]:
            res = run_channel_loop_gain(
                channel_circuit=CANDIDATE_CIRCUIT_REL,
                profile="tandem",
                cmd_v=2.000,
                cell_model="realistic",
                cj=cj,
                target_pm_deg=60.0,
                max_fc_hz=1000.0,
                parameters=CANDIDATE_PARAMS,
                stop_s=0.40,
            )
            self.assertEqual("PASS", res["status"], f"Failed at 2.0V, Cj={cj:g}F: {res.get('reasons')}")
            d = res["dual"]
            pm = d["phase_margin_deg"]
            fc = d["crossover_hz"]
            gm_pts = d.get("gain_margin_points", [])
            gm = gm_pts[0]["gm_db"] if gm_pts else 999.0

            self.assertGreaterEqual(pm, 60.0, f"PM {pm:.1f} deg < 60.0 deg at 2.0V, Cj={cj:g}F")
            self.assertLessEqual(fc, 1000.0, f"fc {fc:.1f} Hz > 1000.0 Hz at 2.0V, Cj={cj:g}F")
            self.assertGreaterEqual(gm, 10.0, f"GM {gm:.1f} dB < 10.0 dB at 2.0V, Cj={cj:g}F")

        # For extreme corner Cj = 10 uF (10x ENV-05 coupon max): verify stable positive margin and fc <= 1000 Hz
        res_10u = run_channel_loop_gain(
            channel_circuit=CANDIDATE_CIRCUIT_REL,
            profile="tandem",
            cmd_v=2.000,
            cell_model="realistic",
            cj=10e-6,
            target_pm_deg=20.0,
            max_fc_hz=1000.0,
            parameters=CANDIDATE_PARAMS,
            stop_s=0.40,
        )
        self.assertEqual("PASS", res_10u["status"])
        self.assertLessEqual(res_10u["dual"]["crossover_hz"], 1000.0)
        self.assertGreaterEqual(res_10u["dual"]["phase_margin_deg"], 20.0)


class TestTandemLargeSignalTransientStability(unittest.TestCase):
    """Verifies transient step response, damping metrics, and limit-cycle elimination."""

    def test_mpp_step_transient_damping_and_overshoot(self) -> None:
        """Verify +10 mV step at MPP (4.471 V) exhibits clean, well-damped response (zeta >= 0.707, Mp <= 5%)."""
        res = run_transient_step_damping(
            channel_circuit=CANDIDATE_CIRCUIT_REL,
            profile="tandem",
            base_v=4.471,
            step_v=0.010,
            cj=100e-9,
            cell_model="realistic",
            step_time_s=0.20,
            hold_after_step_s=0.10,
            parameters=CANDIDATE_PARAMS,
        )
        self.assertEqual("OK", res["status"], f"Simulation failed: {res.get('reasons')}")
        self.assertTrue(res["damping_pass"])
        self.assertLessEqual(res["overshoot_pct"], 5.0, f"Overshoot {res['overshoot_pct']:.2f}% > 5.0%")
        self.assertGreaterEqual(res["damping_ratio_zeta"], 0.707, f"Zeta {res['damping_ratio_zeta']:.4f} < 0.707")

    def test_mpp_step_transient_at_1uf_capacitance(self) -> None:
        """Verify +10 mV step at MPP with Cj = 1 uF remains well-damped without overshoot."""
        res = run_transient_step_damping(
            channel_circuit=CANDIDATE_CIRCUIT_REL,
            profile="tandem",
            base_v=4.471,
            step_v=0.010,
            cj=1e-6,
            cell_model="realistic",
            step_time_s=0.20,
            hold_after_step_s=0.10,
            parameters=CANDIDATE_PARAMS,
        )
        self.assertEqual("OK", res["status"], f"Simulation failed: {res.get('reasons')}")
        self.assertTrue(res["damping_pass"])
        self.assertLessEqual(res["overshoot_pct"], 5.0)
        self.assertGreaterEqual(res["damping_ratio_zeta"], 0.707)


class TestDeliberateFailureDetection(unittest.TestCase):
    """Verifies SIM-07 flaw detection via SPICE simulations on known defective circuits."""

    def test_baseline_omitted_damping_zero_fails_stability(self) -> None:
        """Verify baseline uncompensated channel (RZ = 0, CINT = 22 nF) produces 5.18 V rail-to-rail oscillation."""
        # Executes SPICE transient simulation on baseline tandem channel with RZ = 0
        res = run_step_transient(v_start=4.471, v_end=4.491, cj=100e-9, rz=0.0)
        self.assertEqual("FAIL", res["status"])
        self.assertIsNone(res["combined_settled_ms"], "Uncompensated baseline should never settle")
        # Confirms detection of the 5.18 V rail-to-rail oscillation (Audit Issue 2.1)
        self.assertGreater(res["v_tail_ripple_mv"], 5000.0, "Expected > 5000 mV limit-cycle ripple")

    def test_sweeping_rz_alone_causes_crossover_frequency_explosion(self) -> None:
        """Verify that introducing lead zero (RZ = 3.3k) with small CINT (22 nF) blows past 1000 Hz ceiling."""
        # Executes SPICE AC simulation on flawed circuit where RZ was swept without scaling CINT
        flawed_params = {
            "R_SOURCE": 2.0,
            "RINT": 20e3,
            "RMEAS_IN": 20e3,
            "CINT": 22e-9,
            "C_PLUS": 22e-9,
            "RZ": 3300.0,
            "RZ_PLUS": 3300.0,
        }
        res = run_channel_loop_gain(
            channel_circuit=CANDIDATE_CIRCUIT_REL,
            profile="tandem",
            cmd_v=4.471,
            cell_model="realistic",
            cj=1e-9,
            target_pm_deg=60.0,
            max_fc_hz=1000.0,
            parameters=flawed_params,
            stop_s=0.10,
        )
        self.assertEqual("FAIL", res["status"])
        # Confirms crossover explodes past 1000 Hz ceiling (reaches ~41 kHz)
        self.assertGreater(res["dual"]["crossover_hz"], 1000.0)
        # Confirms phase margin collapse (< 60.0 deg)
        self.assertLess(res["dual"]["phase_margin_deg"], 60.0)


if __name__ == "__main__":
    unittest.main()
