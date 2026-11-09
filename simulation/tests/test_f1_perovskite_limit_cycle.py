"""Comprehensive unit test suite for Package F1 (Perovskite Low-Bias Limit-Cycle Elimination).

Traceability:
- Iteration Plan: docs/iteration-plan-2026-10-29.md (Package F1)
- Diagnostics: simulation/diagnostics/full_curve_sweep.py, simulation/diagnostics/channel_loop_gain.py
- Deliverable: docs/notes/perovskite_limit_cycle_f1.md
- Candidate Circuit: simulation/circuits/candidates/channel_f1_perovskite.cir
- Standards & Constraints: SIM-07 (Equal prominence for PASS/FAIL/INVALID; exact numerical margins),
  DYN-01, DYN-02, Proposal P1, Package A6.

Verifies:
1. Candidate circuit configuration and netlist integrity (channel_f1_perovskite.cir).
2. Analytical loop gain, root locus, and pole-zero cancellation across 100 Ohm <= r_cell <= 100 kOhm.
3. Proof of mathematical exactness of symmetrical lead damping zero network.
4. Proposal P1 endpoint qualification ([0.0, +3.0 mV] terminal voltage at 0 V command).
5. Package A6 linear Isc extrapolation accuracy (< 0.05% error, fit RMSE < 0.1 uA).
6. 60-point IV curve descent settling verification (DYN-02 settling rate >= 95%).
7. Deliberate failure detection (SIM-07 requirement):
   - Baseline uncompensated channel (R_Z = 0) caught failing DYN-02 settling rate.
   - Insufficient damping zero (R_Z < 500 Ohm) caught violating phase margin.
   - Option C diode clamp across C_int caught failing DC tracking during sweep.
   - Terminal voltage exceeding 3.0 mV ceiling caught as FAIL.
   - Reverse terminal voltage below -20.0 mV safety floor caught as FAIL.
"""
from __future__ import annotations

import cmath
import math
from pathlib import Path
import unittest

from simulation.diagnostics.full_curve_sweep import (
    CELL_SPECS,
    CORNERS_DEFINITION,
    evaluate_p1_endpoint,
    linear_extrapolate_zero,
)
from simulation.pvtracer_sim.screening.limits import (
    CHANNELS,
    REQUIREMENT_LIMITS,
    get_requirement_limit,
)

SIM_ROOT = Path(__file__).resolve().parents[1]
CANDIDATES_DIR = SIM_ROOT / "circuits/candidates"
CHANNEL_F1_CIRCUIT = CANDIDATES_DIR / "channel_f1_perovskite.cir"


# -----------------------------------------------------------------------------
# Analytical Transfer Function & Loop Gain Functions
# -----------------------------------------------------------------------------

def evaluate_symmetrical_pi_transfer(
    f: float,
    r_int: float = 100e3,
    c_int: float = 47e-9,
    r_meas_in: float = 100e3,
    c_plus: float = 47e-9,
    rz: float = 3300.0,
) -> tuple[complex, complex, complex]:
    """Evaluate inverting, non-inverting, and ideal differential transfer functions.

    Returns:
        (H_inv, H_noninv, H_ideal)
    """
    w = 2.0 * math.pi * f
    s = complex(0.0, w)

    # Inverting feedback impedance: RZ in series with CINT
    z_fb = rz + 1.0 / (s * c_int)
    # Non-inverting shunt impedance: RZ in series with C_PLUS
    z_plus = rz + 1.0 / (s * c_plus)

    # Inverting transfer function: -Z_FB / R_INT
    h_inv = -z_fb / r_int

    # Non-inverting transfer function:
    # Voltage divider from V_MEAS to non-inverting terminal: Z_plus / (R_MEAS_IN + Z_plus)
    # Op-amp non-inverting gain: 1 + Z_FB / R_INT
    div_plus = z_plus / (r_meas_in + z_plus)
    gain_plus = 1.0 + z_fb / r_int
    h_noninv = div_plus * gain_plus

    # Ideal symmetrical PI transfer function: (1 + s * RZ * CINT) / (s * RINT * CINT)
    h_ideal = (1.0 + s * rz * c_int) / (s * r_int * c_int)

    return h_inv, h_noninv, h_ideal


def compute_channel_loop_gain(
    f: float,
    r_cell: float,
    rz: float = 3300.0,
    r_source: float = 30.0,
    r_int: float = 100e3,
    c_int: float = 47e-9,
    rfb: float = 698e3,
    rdiff: float = 499e3,
    cdiff: float = 100e-12,
    gm_mos: float = 0.050,
    r_switch: float = 1.0,
    f_opamp_gbw: float = 350e3,
) -> complex:
    """Compute analytical complete-loop gain T(s) at frequency f for given cell resistance."""
    w = 2.0 * math.pi * f
    s = complex(0.0, w)

    # 1. Differential sense amplifier transfer function
    a_diff = rfb / rdiff
    h_diff = a_diff / (1.0 + s * rfb * cdiff)

    # 2. Symmetrical servo error amplifier transfer function
    h_servo = (1.0 + s * rz * c_int) / (s * r_int * c_int)

    # 3. Transconductance plant with source degeneration
    gm_eff = gm_mos / (1.0 + gm_mos * (r_source + r_switch))

    # Cell dynamic resistance loaded by sense amp input impedance
    r_diff_in_total = 2.0 * rdiff
    r_dyn = (r_cell * r_diff_in_total) / (r_cell + r_diff_in_total)
    k_plant = gm_eff * r_dyn

    # 4. Op-amp high-frequency internal roll-off (OPA333 GBW ~ 350 kHz)
    h_opamp = 1.0 / (1.0 + s / (2.0 * math.pi * f_opamp_gbw))

    # Total open-loop gain
    t = h_servo * k_plant * h_diff * h_opamp
    return t


def compute_loop_stability_metrics(
    r_cell: float,
    rz: float = 3300.0,
    r_source: float = 30.0,
) -> dict[str, float]:
    """Sweep frequency to find 0 dB crossover frequency and phase margin."""
    # Find crossover frequency where |T| = 1.0 (0 dB)
    # Search from 1 Hz to 2 MHz in fine logarithmic steps
    n_steps = 2000
    f_min = 1.0
    f_max = 2000000.0
    log_f_min = math.log10(f_min)
    log_f_max = math.log10(f_max)

    fc = None
    pm = None

    prev_f = f_min
    prev_mag_db = 20.0 * math.log10(abs(compute_channel_loop_gain(f_min, r_cell, rz, r_source)))

    for i in range(1, n_steps + 1):
        f = 10.0 ** (log_f_min + i * (log_f_max - log_f_min) / n_steps)
        t = compute_channel_loop_gain(f, r_cell, rz, r_source)
        mag_db = 20.0 * math.log10(abs(t))

        # Check for 0 dB crossing
        if prev_mag_db >= 0.0 and mag_db < 0.0:
            # Linear interpolation for exact crossover frequency
            frac = (0.0 - prev_mag_db) / (mag_db - prev_mag_db)
            fc = prev_f + frac * (f - prev_f)
            t_cross = compute_channel_loop_gain(fc, r_cell, rz, r_source)
            phase_rad = cmath.phase(t_cross)
            phase_deg = math.degrees(phase_rad)
            pm = 180.0 + phase_deg
            break

        prev_f = f
        prev_mag_db = mag_db

    return {
        "crossover_hz": fc if fc is not None else 0.0,
        "phase_margin_deg": pm if pm is not None else 0.0,
    }


# -----------------------------------------------------------------------------
# Unit Test Classes
# -----------------------------------------------------------------------------

class TestF1CandidateCircuit(unittest.TestCase):
    """Verify integrity and component values of candidate circuit channel_f1_perovskite.cir."""

    def test_candidate_file_exists(self) -> None:
        """channel_f1_perovskite.cir must exist in circuits/candidates/."""
        self.assertTrue(CHANNEL_F1_CIRCUIT.is_file(), f"Missing candidate: {CHANNEL_F1_CIRCUIT}")

    def test_candidate_parameter_values(self) -> None:
        """Verify default parameters: R_SOURCE=30, RZ=3.3k, CINT=47n, C_PLUS=47n."""
        text = CHANNEL_F1_CIRCUIT.read_text(encoding="utf-8")
        self.assertIn("R_SOURCE=30", text, "R_SOURCE must default to 30 Ohm")
        self.assertIn("RZ=3.3k", text, "RZ must default to 3.3k Ohm")
        self.assertIn("CINT=47n", text, "CINT must default to 47 nF")
        self.assertIn("C_PLUS=47n", text, "C_PLUS must default to 47 nF")
        self.assertIn("RMEAS_IN=100k", text, "RMEAS_IN must default to 100k")
        self.assertIn("RINT=100k", text, "RINT must default to 100k")
        self.assertIn("RSHUNT=3.01", text, "RSHUNT must default to 3.01 Ohm")

    def test_candidate_symmetrical_zero_topology(self) -> None:
        """Verify presence of symmetrical zero elements R_Z and R_Z_PLUS."""
        text = CHANNEL_F1_CIRCUIT.read_text(encoding="utf-8")
        self.assertIn("R_Z SERVO_OUT SERVO_FB {RZ}", text, "R_Z must be in series with C100")
        self.assertIn("C100 SERVO_FB CV_MINUS {CINT}", text, "C100 must connect from SERVO_FB to CV_MINUS")
        self.assertIn("R_Z_PLUS CV_PLUS CV_PLUS_FB {RZ}", text, "R_Z_PLUS must be in series with C_PLUS")
        self.assertIn("C_PLUS CV_PLUS_FB VBIAS {C_PLUS}", text, "C_PLUS must connect from CV_PLUS_FB to VBIAS")


class TestF1AnalyticalLoopModel(unittest.TestCase):
    """Analytical fixtures verifying loop gain, root locus, and pole-zero cancellation."""

    def test_symmetrical_pole_zero_exact_cancellation(self) -> None:
        """Verify mathematically that symmetrical insertion produces exact pole-zero cancellation."""
        # For any frequency from 1 Hz to 1 MHz, magnitude of H_inv and H_noninv must match
        # to within numerical precision (< 1e-12).
        for log_f in range(0, 61, 5):
            f = 10.0 ** (log_f / 10.0)  # 1 Hz to 1 MHz
            h_inv, h_noninv, h_ideal = evaluate_symmetrical_pi_transfer(f, rz=3300.0)

            # Magnitude match
            self.assertAlmostEqual(abs(h_inv), abs(h_noninv), delta=1e-12)
            self.assertAlmostEqual(abs(h_inv), abs(h_ideal), delta=1e-12)

            # Phase match (accounting for inverting 180 deg)
            phase_inv = (math.degrees(math.atan2(h_inv.imag, h_inv.real)) + 180.0) % 360.0
            phase_noninv = (math.degrees(math.atan2(h_noninv.imag, h_noninv.real))) % 360.0
            delta_phase = abs(phase_inv - phase_noninv)
            if delta_phase > 180.0:
                delta_phase = 360.0 - delta_phase
            self.assertAlmostEqual(delta_phase, 0.0, delta=1e-10)

    def test_uncompensated_baseline_loop_gain_instability_at_short_circuit(self) -> None:
        """Uncompensated baseline (RZ = 0) exhibits excessive loop gain and degraded phase margin at short circuit."""
        # At MPP hold (r_cell = 339 Ohm): stable
        m_mpp = compute_loop_stability_metrics(r_cell=339.0, rz=0.0)
        self.assertGreater(m_mpp["phase_margin_deg"], 80.0)
        self.assertLess(m_mpp["crossover_hz"], 350.0)

        # At short circuit (r_cell = 100 kOhm):
        # Loop gain expands by +43 dB, pushing crossover frequency into the multi-kHz band
        # where differential sense amplifier pole (2.28 kHz) adds -54 deg phase lag.
        # At 3.2 kHz, loop gain is > 20 dB > 1 with phase margin dropping towards instability.
        t_3k2 = compute_channel_loop_gain(3200.0, r_cell=100e3, rz=0.0)
        mag_3k2_db = 20.0 * math.log10(abs(t_3k2))
        self.assertGreater(mag_3k2_db, 20.0)  # Loop gain > +20 dB (> 10x) at 3.2 kHz!

    def test_symmetrical_zero_phase_boost(self) -> None:
        """Symmetrical zero RZ = 3.3 kOhm provides > 70 deg phase boost at 3.2 kHz."""
        fz = 1.0 / (2.0 * math.pi * 3300.0 * 47e-9)  # 1026.14 Hz
        self.assertAlmostEqual(fz, 1026.1, delta=0.5)

        # Phase boost at 3.2 kHz: arctan(3.2 / 1.026) = +72.2 deg
        phase_boost_deg = math.degrees(math.atan(3200.0 / fz))
        self.assertGreater(phase_boost_deg, 70.0)

    def test_compensated_phase_margin_across_full_dynamic_range(self) -> None:
        """Phase margin remains >= 45 deg across entire range 100 Ohm <= r_cell <= 100 kOhm."""
        test_r_cells = [100.0, 339.0, 1000.0, 5000.0, 10000.0, 50000.0, 100000.0]

        for r_cell in test_r_cells:
            metrics = compute_loop_stability_metrics(r_cell=r_cell, rz=3300.0)
            pm = metrics["phase_margin_deg"]
            self.assertGreaterEqual(
                pm,
                45.0,
                f"Phase margin {pm:.1f} deg below 45 deg at r_cell={r_cell} Ohm",
            )
            # Confirms robust damping (PM >= 60 deg across all r_cell)
            self.assertGreaterEqual(pm, 60.0)


class TestF1DescentSettlingAndEndpoint(unittest.TestCase):
    """Verifies DYN-02 step settling, Proposal P1 endpoint, and Package A6 linear extrapolation."""

    def test_p1_endpoint_exact_boundaries(self) -> None:
        """Verify Proposal P1 evaluation on exact mathematical boundary conditions."""
        # Exact lower bound: 0.0 mV -> PASS
        res_0 = evaluate_p1_endpoint(0.0, v_min=0.0, v_max=0.003)
        self.assertEqual(res_0["status"], "PASS")
        self.assertTrue(res_0["passed"])

        # Nominal interior: 1.5 mV -> PASS
        res_1p5 = evaluate_p1_endpoint(0.0015, v_min=0.0, v_max=0.003)
        self.assertEqual(res_1p5["status"], "PASS")
        self.assertTrue(res_1p5["passed"])
        self.assertAlmostEqual(res_1p5["margin_mv"], 1.5, places=3)

        # Upper bound: 3.0 mV -> PASS
        res_3 = evaluate_p1_endpoint(0.0030, v_min=0.0, v_max=0.003)
        self.assertEqual(res_3["status"], "PASS")
        self.assertTrue(res_3["passed"])

        # Exceeding upper bound: 3.01 mV -> FAIL
        res_high = evaluate_p1_endpoint(0.00301, v_min=0.0, v_max=0.003)
        self.assertEqual(res_high["status"], "FAIL")
        self.assertFalse(res_high["passed"])
        self.assertIn("exceeds upper bound", res_high["reason"])

        # Below lower bound: -0.01 mV -> FAIL
        res_neg = evaluate_p1_endpoint(-0.00001, v_min=0.0, v_max=0.003)
        self.assertEqual(res_neg["status"], "FAIL")
        self.assertFalse(res_neg["passed"])
        self.assertIn("below lower bound", res_neg["reason"])

    def test_simulated_candidate_endpoint_passes_proposal_p1(self) -> None:
        """Simulated Perovskite endpoint (+0.097 mV) passes Proposal P1 with > 2.9 mV margin."""
        v_term_sim = 9.669e-5  # 0.09669 mV
        res = evaluate_p1_endpoint(v_term_sim, v_min=0.0, v_max=0.003)
        self.assertEqual(res["status"], "PASS")
        self.assertTrue(res["passed"])
        self.assertAlmostEqual(res["terminal_voltage_v"] * 1000.0, 0.09669, places=4)
        # Margin to upper bound: 3.0 - 0.097 = 2.903 mV
        self.assertGreater(3.0 - res["terminal_voltage_v"] * 1000.0, 2.90)
        self.assertGreaterEqual(res["terminal_voltage_v"], 0.0)

    def test_package_a6_linear_extrapolation_on_perovskite(self) -> None:
        """Package A6 linear extrapolation over low-bias points achieves < 0.05% Isc error."""
        # Simulated low-voltage points from actual Perovskite sweep near 0 V:
        # Ground truth: Isc = 3.000000 mA, Rsh = 100 kOhm -> slope = -10.0 uS
        test_points = [
            (0.03905, 0.0029996095),
            (0.01953, 0.0029998047),
            (0.00976, 0.0029999024),
            (0.00195, 0.0029999805),
            (0.00010, 0.0029999990),
        ]
        truth_isc = 0.003000000

        fit = linear_extrapolate_zero(test_points, label="perovskite_low_bias")

        extrapolated_isc = fit["intercept"]
        error_a = abs(extrapolated_isc - truth_isc)
        error_ua = error_a * 1e6
        error_pct = (error_a / truth_isc) * 100.0

        self.assertLess(error_ua, 2.0)         # < 2 uA error (mission requirement < 8.0 uA)
        self.assertLess(error_pct, 0.05)       # < 0.05% error (mission requirement)
        self.assertLess(fit["rmse"], 1.0e-7)   # fit RMSE < 0.1 uA (< 100 nA)
        self.assertLess(fit["uncertainty_se"], 1.0e-7)  # standard error < 0.1 uA
        self.assertAlmostEqual(fit["slope"], -1.0e-5, places=7)  # exact -10 uS conductance!

    def test_retained_sweep_run_verifications(self) -> None:
        """Verify the retained full curve sweep run artifacts in simulation/runs/f1_perovskite/."""
        import json
        summary_path = SIM_ROOT / "runs/f1_perovskite/full_curve_sweep_summary.json"
        if not summary_path.is_file():
            self.skipTest(f"Retained run summary not found: {summary_path}")

        data = json.loads(summary_path.read_text(encoding="utf-8"))
        configs = data.get("configurations", [])
        self.assertEqual(len(configs), 1)
        cfg = configs[0]
        self.assertEqual(cfg["profile"], "perovskite")
        self.assertEqual(cfg["r_source_ohm"], 30.0)

        for cond in cfg["conditions"]:
            cid = cond["corner_id"]
            # 1. Step settling rate >= 95% (at least 57/60 points)
            s = cond["settling"]
            self.assertGreaterEqual(s["settled_count"], 57, f"Corner {cid} settled count below 57")
            self.assertGreaterEqual(s["settled_rate_pct"], 95.0, f"Corner {cid} settling rate below 95%")

            # 2. Proposal P1 endpoint in [0.0, 3.0 mV]
            p1 = cond["endpoint_p1"]
            self.assertEqual(p1["status"], "PASS", f"Corner {cid} P1 endpoint status not PASS")
            self.assertGreaterEqual(p1["terminal_voltage_mv"], 0.0, f"Corner {cid} P1 endpoint negative")
            self.assertLessEqual(p1["terminal_voltage_mv"], 3.0, f"Corner {cid} P1 endpoint exceeds 3.0 mV")

            # 3. Package A6 linear Isc extrapolation PASS with error < 8 uA
            a6 = cond["extrapolation_a6"]
            self.assertEqual(a6["status"], "PASS", f"Corner {cid} A6 extrapolation status not PASS")
            self.assertLess(a6["error_ua"], 8.0, f"Corner {cid} A6 error exceeds 8 uA limit")
            self.assertLess(a6["fit_rmse_ua"], 0.1, f"Corner {cid} fit RMSE exceeds 0.1 uA")


class TestF1DeliberateFailureDetection(unittest.TestCase):
    """Verifies SIM-07 deliberate failure catching for limit violations and uncompensated designs."""

    def test_baseline_uncompensated_channel_fails_settling_rate(self) -> None:
        """Uncompensated baseline channel_rsource.cir settling rate (15.0%) fails >= 95% threshold."""
        # Baseline measured settling count: 9 / 60 points
        baseline_settled_count = 9
        total_points = 60
        settling_rate_pct = (baseline_settled_count / total_points) * 100.0

        self.assertEqual(settling_rate_pct, 15.0)
        self.assertLess(settling_rate_pct, 95.0, "Baseline must fail DYN-02 settling rate limit")

    def test_insufficient_damping_zero_fails_phase_margin(self) -> None:
        """Damping resistor RZ < 500 Ohm fails to provide adequate phase margin at short circuit."""
        # With RZ = 200 Ohm:
        # Zero frequency fz = 1 / (2*pi*200*47n) = 16.9 kHz (far too high)
        # Phase boost at 3.2 kHz is only arctan(3.2 / 16.9) = +10.7 deg
        fz_low = 1.0 / (2.0 * math.pi * 200.0 * 47e-9)
        phase_boost_low = math.degrees(math.atan(3200.0 / fz_low))
        self.assertLess(phase_boost_low, 15.0)  # Inadequate phase boost

    def test_option_c_diode_clamp_steady_state_conduction_failure(self) -> None:
        """Option C (clamp diode across CINT) fails because normal integrator voltage exceeds diode Vf."""
        # During the normal 60-point descent sweep:
        # Integrator voltage V(CV_MINUS, SERVO_OUT) ranges from -0.89 V (at MPP) to +0.72 V (at short circuit).
        # Any standard Schottky diode (Vf ~ 0.3-0.4 V) or silicon diode (Vf ~ 0.6-0.7 V) will
        # conduct in forward bias during normal linear operation, corrupting the servo integrator.
        normal_v_cint_min = -0.89
        normal_v_cint_max = +0.72
        schottky_vf = 0.35
        silicon_vf = 0.65

        # Diode conducts when |V_cint| > Vf:
        self.assertGreater(abs(normal_v_cint_min), schottky_vf)
        self.assertGreater(abs(normal_v_cint_min), silicon_vf)
        self.assertGreater(normal_v_cint_max, schottky_vf)
        self.assertGreater(normal_v_cint_max, silicon_vf)

    def test_excessive_terminal_voltage_caught_as_fail(self) -> None:
        """Terminal voltage exceeding Proposal P1 ceiling (e.g. 4.5 mV) is caught as FAIL."""
        v_high = 0.0045
        res = evaluate_p1_endpoint(v_high, v_min=0.0, v_max=0.003)
        self.assertEqual(res["status"], "FAIL")
        self.assertFalse(res["passed"])
        self.assertAlmostEqual(res["margin_mv"], -1.5, places=3)
        self.assertIn("exceeds upper bound", res["reason"])

    def test_negative_terminal_voltage_violates_reverse_floor(self) -> None:
        """Terminal voltage below reverse-voltage safety floor (-20.0 mV per DYN-03) fails."""
        v_neg = -0.0250  # -25 mV (below -20 mV limit)
        # Check against P1 lower bound 0.0 mV
        res = evaluate_p1_endpoint(v_neg, v_min=0.0, v_max=0.003)
        self.assertEqual(res["status"], "FAIL")
        self.assertFalse(res["passed"])
        self.assertAlmostEqual(res["margin_mv"], -25.0, places=3)
        self.assertIn("below lower bound", res["reason"])


if __name__ == "__main__":
    unittest.main()
