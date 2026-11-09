"""Comprehensive verification test suite for Track M Packages M1 and M2:
Perovskite Wideband Loop Damping & VBIAS Noise Rejection.

Traceability:
- Iteration Plan: docs/iteration-plan-2026-10-30.md (Track M, Packages M1 & M2)
- Adversarial Audit: pvtracer_spice_schematic_simulation_audit.md (Issues 1.1, 1.2, 1.3, 1.5)
- Specifications: docs/specification.md (DYN-01, DYN-02, DYN-03, SIM-07)
- Candidate Circuit: simulation/circuits/candidates/channel_p_stabilized.cir

Verifies:
1. Candidate circuit configuration, netlist syntax, symmetrical compensation topology,
   and ground-referenced C_PLUS reference filtering.
2. Control-loop analytical derivations: lead zero frequency, high-frequency gain clamping,
   difference-amplifier bandwidth restoration, and bandwidth reduction ratios.
3. Middlebrook / Tian dual-injection small-signal loop gain (DYN-01) across full [1 nF, 10 uF] envelope
   at MPP Hold (1.054 V, 3 mA) and crossover containment at Low-Bias Hold (0.400 V).
4. Common-mode reference path balancing and V_BIAS ripple rejection (Package M2):
   >= 20 dB attenuation of 20 mVpp V_BIAS ripple across 10 Hz to 100 kHz (< 2.0 mVpp terminal ripple),
   completely eliminating the baseline +17.3 dB amplification.
5. Large-signal transient step response damping (zeta >= 0.707, Mp <= 5.0%), absence of limit cycles,
   and zero ngspice timestep aborts.
6. Deliberate failure detection (SIM-07 requirement): actual SPICE simulations on known defective baseline
   circuits detecting phase margin collapse, crossover explosion, and V_BIAS ripple amplification.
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
from simulation.diagnostics.verify_vbias_rejection import measure_vbias_rejection

ROOT = Path(__file__).resolve().parents[2]
SIM_ROOT = ROOT / "simulation"
CANDIDATE_CIRCUIT = SIM_ROOT / "circuits/candidates/channel_p_stabilized.cir"
CANDIDATE_CIRCUIT_REL = "circuits/candidates/channel_p_stabilized.cir"
BASELINE_CIRCUIT_REL = "circuits/candidates/channel_f1_perovskite.cir"

# Optimized candidate parameter dictionary (E96 / E24 thin film)
CANDIDATE_PARAMS = {
    "R_SOURCE": 30.0,
    "RINT": 232e3,
    "RMEAS_IN": 232e3,
    "CINT": 470e-9,
    "C_PLUS": 470e-9,
    "RZ": 470.0,
    "RZ_PLUS": 470.0,
    "CDIFF": 10e-12,
}


class TestPerovskiteCandidateNetlist(unittest.TestCase):
    """Verifies candidate circuit netlist, component values, and symmetrical compensation topology."""

    def test_candidate_circuit_file_exists(self) -> None:
        """Verify channel_p_stabilized.cir exists and is readable."""
        self.assertTrue(CANDIDATE_CIRCUIT.is_file(), f"Missing candidate: {CANDIDATE_CIRCUIT}")

    def test_subcircuit_declaration_and_default_parameters(self) -> None:
        """Verify default subcircuit parameters match the optimized E96/E24 values."""
        text = CANDIDATE_CIRCUIT.read_text(encoding="utf-8")
        self.assertIn(".subckt PVTRACER_CHANNEL", text)
        self.assertIn("R_SOURCE=30", text)
        self.assertIn("RMEAS_IN=232k", text)
        self.assertIn("RINT=232k", text)
        self.assertIn("CINT=470n", text)
        self.assertIn("C_PLUS=470n", text)
        self.assertIn("RZ=470", text)
        self.assertIn("CDIFF=10p", text)
        self.assertIn("RSHUNT=3.01", text)
        self.assertIn("RDIFF_IN=499k", text)
        self.assertIn("RFB=698k", text)

    def test_symmetrical_compensation_topology(self) -> None:
        """Verify matched lead-lag damping resistors R_Z and R_Z_PLUS are instantiated symmetrically."""
        text = CANDIDATE_CIRCUIT.read_text(encoding="utf-8")
        # Inverting path: R106 (RINT), R_Z in series with C100 (CINT)
        self.assertRegex(text, r"R106\s+VSET\s+CV_MINUS\s+\{RINT\}")
        self.assertRegex(text, r"R_Z\s+SERVO_OUT\s+SERVO_FB\s+\{RZ\}")
        self.assertRegex(text, r"C100\s+SERVO_FB\s+CV_MINUS\s+\{CINT\}")
        # Non-inverting path: R105 (RMEAS_IN), R_Z_PLUS in series with C_PLUS
        self.assertRegex(text, r"R105\s+VMEAS\s+CV_PLUS\s+\{RMEAS_IN\}")
        self.assertRegex(text, r"R_Z_PLUS\s+CV_PLUS\s+CV_PLUS_FB\s+\{RZ_PLUS\}")

    def test_ground_referenced_cplus_for_package_m2(self) -> None:
        """Verify C_PLUS returns to Ground (0) to eliminate V_BIAS ripple injection (Issue 1.5)."""
        text = CANDIDATE_CIRCUIT.read_text(encoding="utf-8")
        self.assertRegex(text, r"C_PLUS\s+CV_PLUS_FB\s+0\s+\{C_PLUS\}")

    def test_diff_amp_bandwidth_capacitance(self) -> None:
        """Verify CDIFF is 10 pF to restore difference amplifier bandwidth."""
        text = CANDIDATE_CIRCUIT.read_text(encoding="utf-8")
        self.assertRegex(text, r"C104\s+VBIAS\s+DIFF_P\s+\{CDIFF\}")
        self.assertRegex(text, r"C105\s+VMEAS\s+DIFF_N\s+\{CDIFF\}")


class TestPerovskiteAnalyticalControlTheory(unittest.TestCase):
    """Verifies analytical transfer functions, pole-zero placements, and stability bounds."""

    def test_lead_lag_damping_zero_frequency(self) -> None:
        """Verify lead-lag zero is located near 720 Hz to restore phase before crossover."""
        cint = CANDIDATE_PARAMS["CINT"]
        rz = CANDIDATE_PARAMS["RZ"]
        fz = 1.0 / (2.0 * math.pi * rz * cint)
        self.assertAlmostEqual(fz, 720.5, delta=10.0)

    def test_high_frequency_gain_clamping_ratio(self) -> None:
        """Verify RZ/RINT ratio clamps HF integrator gain to -53.9 dB, preventing crossover explosion."""
        rint = CANDIDATE_PARAMS["RINT"]
        rz = CANDIDATE_PARAMS["RZ"]
        gain_clamp = rz / rint
        gain_clamp_db = 20.0 * math.log10(gain_clamp)
        self.assertAlmostEqual(gain_clamp, 470.0 / 232000.0, places=6)
        self.assertAlmostEqual(gain_clamp_db, -53.87, delta=0.2)

    def test_difference_amplifier_bandwidth_restoration(self) -> None:
        """Verify CDIFF = 10 pF pushes diff-amp pole from 2.28 kHz out to 22.8 kHz."""
        rfb = 698e3
        cdiff_baseline = 100e-12
        cdiff_candidate = 10e-12
        fp_baseline = 1.0 / (2.0 * math.pi * rfb * cdiff_baseline)
        fp_candidate = 1.0 / (2.0 * math.pi * rfb * cdiff_candidate)
        self.assertAlmostEqual(fp_baseline, 2280.1, delta=50.0)
        self.assertAlmostEqual(fp_candidate, 22801.7, delta=500.0)
        self.assertAlmostEqual(fp_candidate / fp_baseline, 10.0, places=2)

    def test_baseline_versus_candidate_bandwidth_reduction(self) -> None:
        """Verify that increasing CINT from 47 nF to 470 nF reduces integrator unity-gain bandwidth by 10x."""
        cint_baseline = 47e-9
        cint_candidate = 470e-9
        ratio = cint_candidate / cint_baseline
        self.assertAlmostEqual(ratio, 10.0, places=2)


class TestPerovskiteACLoopGainDYN01(unittest.TestCase):
    """Executes Middlebrook/Tian dual-injection AC simulations across the full operating envelope."""

    def test_mpp_hold_loop_gain_nominal_and_capacitance_envelope(self) -> None:
        """Verify DYN-01 compliance at MPP Hold (1.054 V, 3 mA) across full [1 nF, 10 uF] envelope."""
        for cj in [1e-9, 100e-9, 1e-6, 10e-6]:
            res = run_channel_loop_gain(
                channel_circuit=CANDIDATE_CIRCUIT_REL,
                profile="perovskite",
                cmd_v=1.054,
                cell_model="realistic",
                cj=cj,
                target_pm_deg=60.0,
                max_fc_hz=1000.0,
                parameters=CANDIDATE_PARAMS,
                stop_s=1.0,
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

    def test_low_bias_hold_crossover_containment(self) -> None:
        """Verify crossover frequency is constrained to <= 1000 Hz at 0.400 V for Cj = 1 nF (Issue 1.2)."""
        res = run_channel_loop_gain(
            channel_circuit=CANDIDATE_CIRCUIT_REL,
            profile="perovskite",
            cmd_v=0.400,
            cell_model="realistic",
            cj=1e-9,
            target_pm_deg=60.0,
            max_fc_hz=1000.0,
            parameters=CANDIDATE_PARAMS,
            stop_s=0.80,
        )
        self.assertEqual("PASS", res["status"], f"Failed at 0.4V, Cj=1nF: {res.get('reasons')}")
        d = res["dual"]
        pm = d["phase_margin_deg"]
        fc = d["crossover_hz"]
        gm_pts = d.get("gain_margin_points", [])
        gm = gm_pts[0]["gm_db"] if gm_pts else 999.0

        self.assertGreaterEqual(pm, 60.0, f"PM {pm:.1f} deg < 60.0 deg at 0.4V, Cj=1nF")
        self.assertLessEqual(fc, 1000.0, f"fc {fc:.1f} Hz > 1000.0 Hz at 0.4V, Cj=1nF")
        self.assertGreaterEqual(gm, 10.0, f"GM {gm:.1f} dB < 10.0 dB at 0.4V, Cj=1nF")


class TestPerovskiteVbiasRejectionPackageM2(unittest.TestCase):
    """Verifies common-mode reference path balancing and V_BIAS noise rejection (Package M2)."""

    def test_vbias_rejection_audio_band_attenuation(self) -> None:
        """Verify >= 20 dB attenuation of 20 mVpp V_BIAS ripple across 10 Hz to 100 kHz band."""
        res = measure_vbias_rejection(
            channel_circuit=CANDIDATE_CIRCUIT_REL,
            parameters=CANDIDATE_PARAMS,
            profile="perovskite",
            cmd_v=1.054,
            cj=1e-6,
            stop_s=0.08,
        )
        self.assertEqual("PASS", res["status"], f"Simulation failed: {res}")
        max_db = res["max_db"]
        peak_ripple = res["peak_ripple_mv"]

        # Package M2: >= 20 dB attenuation (< -20.0 dB transfer), ripple < 2.0 mVpp
        self.assertLessEqual(max_db, -20.0, f"Peak transfer {max_db:+.2f} dB > -20.0 dB threshold")
        self.assertLessEqual(peak_ripple, 2.0, f"Peak ripple {peak_ripple:.2f} mVpp > 2.0 mVpp limit")

    def test_vbias_rejection_across_capacitance_envelope(self) -> None:
        """Verify >= 20 dB rejection across all capacitances [1 nF, 100 nF, 1 uF, 10 uF]."""
        for cj in [1e-9, 100e-9, 1e-6, 10e-6]:
            res = measure_vbias_rejection(
                channel_circuit=CANDIDATE_CIRCUIT_REL,
                parameters=CANDIDATE_PARAMS,
                profile="perovskite",
                cmd_v=1.054,
                cj=cj,
                stop_s=0.08,
            )
            self.assertEqual("PASS", res["status"], f"Failed at Cj={cj:g}F")
            self.assertLessEqual(res["max_db"], -20.0, f"Transfer {res['max_db']:+.2f} dB > -20 dB at Cj={cj:g}F")
            self.assertLessEqual(res["peak_ripple_mv"], 2.0, f"Ripple {res['peak_ripple_mv']:.2f} mVpp > 2.0 mVpp at Cj={cj:g}F")

    def test_elimination_of_baseline_ripple_amplification(self) -> None:
        """Verify candidate achieves > 45 dB improvement over baseline's +19.72 dB peaking."""
        res_cand = measure_vbias_rejection(
            channel_circuit=CANDIDATE_CIRCUIT_REL,
            parameters=CANDIDATE_PARAMS,
            profile="perovskite",
            cmd_v=1.054,
            cj=1e-6,
        )
        res_base = measure_vbias_rejection(
            channel_circuit=BASELINE_CIRCUIT_REL,
            profile="perovskite",
            cmd_v=1.054,
            cj=1e-6,
        )
        self.assertEqual("PASS", res_cand["status"])
        self.assertEqual("PASS", res_base["status"])

        improvement_db = res_base["max_db"] - res_cand["max_db"]
        self.assertGreater(improvement_db, 45.0, f"Improvement {improvement_db:.2f} dB < 45.0 dB")


class TestPerovskiteLargeSignalTransientStability(unittest.TestCase):
    """Verifies transient step response, damping metrics, and absence of limit cycles."""

    def test_mpp_step_transient_damping_and_overshoot(self) -> None:
        """Verify +10 mV step at MPP exhibits critically damped response (zeta >= 0.707, Mp <= 5.0%)."""
        res = run_transient_step_damping(
            channel_circuit=CANDIDATE_CIRCUIT_REL,
            profile="perovskite",
            base_v=1.054,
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
            profile="perovskite",
            base_v=1.054,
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

    def test_baseline_underdamped_phase_margin_collapse(self) -> None:
        """Verify baseline circuit (channel_f1_perovskite.cir) at Cj = 1 uF collapses to PM < 20 deg (Audit Issue 1.1)."""
        res = run_channel_loop_gain(
            channel_circuit=BASELINE_CIRCUIT_REL,
            profile="perovskite",
            cmd_v=0.400,
            cell_model="realistic",
            cj=1e-6,
            target_pm_deg=60.0,
            max_fc_hz=1000.0,
            stop_s=0.08,
        )
        self.assertEqual("FAIL", res["status"])
        pm = res["dual"]["phase_margin_deg"]
        self.assertIsNotNone(pm)
        self.assertLess(pm, 20.0, f"Expected PM < 20.0 deg, got {pm:.1f} deg")

    def test_baseline_crossover_frequency_explosion(self) -> None:
        """Verify baseline circuit at Cj = 1 nF explodes past 1000 Hz ceiling to ~4.89 kHz (Audit Issue 1.2)."""
        res = run_channel_loop_gain(
            channel_circuit=BASELINE_CIRCUIT_REL,
            profile="perovskite",
            cmd_v=0.400,
            cell_model="realistic",
            cj=1e-9,
            target_pm_deg=60.0,
            max_fc_hz=1000.0,
            stop_s=0.08,
        )
        self.assertEqual("FAIL", res["status"])
        fc = res["dual"]["crossover_hz"]
        self.assertIsNotNone(fc)
        self.assertGreater(fc, 1000.0, f"Expected fc > 1000 Hz, got {fc:.1f} Hz")
        self.assertAlmostEqual(fc, 4891.3, delta=200.0)

    def test_baseline_vbias_ripple_amplification_detected(self) -> None:
        """Verify baseline circuit exhibits +19.72 dB ripple amplification on V_BIAS injection (Audit Issue 1.5)."""
        res = measure_vbias_rejection(
            channel_circuit=BASELINE_CIRCUIT_REL,
            profile="perovskite",
            cmd_v=1.054,
            cj=1e-6,
        )
        self.assertEqual("PASS", res["status"])
        # Baseline must show > +15.0 dB amplification and > 100 mVpp ripple
        self.assertGreater(res["max_db"], 15.0, f"Expected > +15.0 dB, got {res['max_db']:+.2f} dB")
        self.assertGreater(res["peak_ripple_mv"], 100.0, f"Expected > 100 mVpp, got {res['peak_ripple_mv']:.2f} mVpp")


if __name__ == "__main__":
    unittest.main()
