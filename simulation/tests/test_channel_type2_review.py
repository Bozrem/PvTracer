"""Unit tests for Type-2 servo compensator review (Package B5, SIM-07 compliant).

Tests:
1. Analytical zero/pole and phase boost formulas against exact mathematical fixtures.
2. Transfer function symmetry and non-inverting pole-zero mismatch.
3. Archive log parser validation across all historical test_t2_* run directories.
4. SIM-07 deliberate failure cases:
   - Undegenerated Type-2 circuits caught as FAIL / INVALID (never falsely PASS).
   - Degenerated Type-2 with degraded PM (<45 deg or negative) caught as FAIL.
   - Malformed/missing inputs caught as INVALID.
"""
from __future__ import annotations

import math
from pathlib import Path
import shutil
import tempfile
import unittest

from simulation.diagnostics.channel_type2_review import (
    calculate_type2_transfer_function,
    type2_feedback_impedance_complex,
    evaluate_error_amp_transfer_functions,
    parse_archive_run,
    load_all_archived_type2_runs,
    run_type2_transient_check,
    format_summary_markdown,
    ARCHIVED_RUN_DIRS,
    DEFAULT_NGSPICE,
    SIM_ROOT,
    RUNS_ROOT,
)


class TestType2AnalyticalFixtures(unittest.TestCase):
    """Analytical fixtures verifying Type-2 pole, zero, and phase boost calculations."""

    def test_known_parameter_fixture_10k_1n_100n(self):
        """Verify analytical calculations for RZERO=10k, CHF=1n, CINT=100n."""
        rzero = 10000.0
        chf = 1e-9
        cint = 100e-9
        rint = 100000.0

        res = calculate_type2_transfer_function(rzero, chf, cint, rint=rint)

        # fz = 1 / (2*pi*10k*100n) = 159.15494... Hz
        expected_fz = 1.0 / (2.0 * math.pi * 10e3 * 100e-9)
        self.assertAlmostEqual(res["fz_hz"], expected_fz, places=4)
        self.assertAlmostEqual(res["fz_hz"], 159.1549, places=2)

        # Ceq = 100n * 1n / (101n) = 0.990099... nF
        expected_ceq = (100e-9 * 1e-9) / (101e-9)
        self.assertAlmostEqual(res["ceq_f"], expected_ceq, places=15)

        # fp = 1 / (2*pi*10k*Ceq) = 16074.65... Hz
        expected_fp = 1.0 / (2.0 * math.pi * 10e3 * expected_ceq)
        self.assertAlmostEqual(res["fp_hz"], expected_fp, places=2)

        # Approximate fp = 1 / (2*pi*10k*1n) = 15915.49... Hz
        expected_fp_approx = 1.0 / (2.0 * math.pi * 10e3 * 1e-9)
        self.assertAlmostEqual(res["fp_approx_hz"], expected_fp_approx, places=2)

        # fm = sqrt(fz * fp)
        expected_fm = math.sqrt(expected_fz * expected_fp)
        self.assertAlmostEqual(res["fm_hz"], expected_fm, places=2)
        self.assertAlmostEqual(res["fm_hz"], 1599.47, places=1)

        # k = fp / fz = (CINT + CHF) / CHF = 101
        self.assertAlmostEqual(res["k_ratio"], 101.0, places=4)

        # phi_max = arcsin(100 / 102) = arcsin(0.980392) = 78.63 deg
        expected_phi_rad = math.asin(100.0 / 102.0)
        expected_phi_deg = math.degrees(expected_phi_rad)
        self.assertAlmostEqual(res["phi_max_deg"], expected_phi_deg, places=2)
        self.assertAlmostEqual(res["phi_max_deg"], 78.63, places=1)

        # Midband gain = RZERO / RINT = 10k / 100k = 0.1 (-20 dB)
        self.assertAlmostEqual(res["midband_gain_v_v"], 0.1, places=6)
        self.assertAlmostEqual(res["midband_gain_db"], -20.0, places=4)

    def test_known_parameter_fixture_47k_220p_47n(self):
        """Verify analytical calculations for RZERO=47k, CHF=220p, CINT=47n."""
        res = calculate_type2_transfer_function(47000.0, 220e-12, 47e-9, rint=100000.0)

        # fz = 1 / (2*pi*47k*47n) = 72.048 Hz
        expected_fz = 1.0 / (2.0 * math.pi * 47e3 * 47e-9)
        self.assertAlmostEqual(res["fz_hz"], expected_fz, places=4)
        self.assertAlmostEqual(res["fz_hz"], 72.048, places=2)

        # fp approx = 1 / (2*pi*47k*220p) = 15392 Hz
        self.assertAlmostEqual(res["fp_approx_hz"], 15392.1, places=0)

        # Phase boost should exceed 80 degrees
        self.assertGreater(res["phi_max_deg"], 80.0)
        self.assertLess(res["phi_max_deg"], 85.0)

    def test_invalid_parameters_raise_value_error(self):
        """Non-positive component values must raise ValueError."""
        with self.assertRaises(ValueError):
            calculate_type2_transfer_function(0.0, 1e-9, 100e-9)
        with self.assertRaises(ValueError):
            calculate_type2_transfer_function(10e3, -1e-9, 100e-9)
        with self.assertRaises(ValueError):
            calculate_type2_transfer_function(10e3, 1e-9, 0.0)
        with self.assertRaises(ValueError):
            calculate_type2_transfer_function(10e3, 1e-9, 100e-9, rint=-100)

    def test_complex_impedance_asymptotes(self):
        """Zf must act as 1/(s*CINT) at very low frequency and 1/(s*CHF) at very high frequency."""
        rzero = 10e3
        chf = 1e-9
        cint = 100e-9

        # Low frequency: 1 Hz (much below fz=159 Hz)
        z_1hz = type2_feedback_impedance_complex(1.0, rzero, chf, cint)
        expected_mag_low = 1.0 / (2.0 * math.pi * 1.0 * (cint + chf))
        self.assertAlmostEqual(abs(z_1hz) / expected_mag_low, 1.0, places=2)

        # Midband frequency: 1.6 kHz (around fm)
        z_mid = type2_feedback_impedance_complex(1600.0, rzero, chf, cint)
        self.assertAlmostEqual(abs(z_mid) / rzero, 1.0, places=0)

        # High frequency: 1 MHz (much above fp=16 kHz)
        z_high = type2_feedback_impedance_complex(1e6, rzero, chf, cint)
        expected_mag_high = 1.0 / (2.0 * math.pi * 1e6 * chf)
        self.assertAlmostEqual(abs(z_high) / expected_mag_high, 1.0, places=2)

    def test_non_inverting_pole_zero_mismatch(self):
        """Verify that Type-2 causes non-inverting path attenuation above fz."""
        freqs = [10.0, 100.0, 1000.0, 5000.0]
        # In pure integrator (RZERO=1e-6)
        pure_int = evaluate_error_amp_transfer_functions(
            freqs, rzero=1e-6, chf=1e-18, cint=47e-9, rint=100e3, rmeas_in=100e3, cplus=47e-9,
        )
        for i in range(len(freqs)):
            diff_db = abs(pure_int["noninv_mag_db"][i] - pure_int["inv_mag_db"][i])
            self.assertLess(diff_db, 0.5, f"Pure integrator should have matched gains at {freqs[i]} Hz")

        # In Type-2 (RZERO=47k, CHF=220p)
        t2 = evaluate_error_amp_transfer_functions(
            freqs, rzero=47e3, chf=220e-12, cint=47e-9, rint=100e3, rmeas_in=100e3, cplus=47e-9,
        )
        # At 5 kHz (above fz=72 Hz), non-inverting gain is attenuated by the uncancelled input pole
        self.assertLess(
            t2["noninv_mag_db"][-1],
            t2["inv_mag_db"][-1] - 5.0,
            "Type-2 should exhibit significant non-inverting attenuation at 5 kHz",
        )


class TestArchiveLogParser(unittest.TestCase):
    """Verify parser extraction and status evaluation on actual archive directories."""

    def test_load_all_archived_runs_discovers_known_runs(self):
        """All 5 historical runs must be loaded and parsed."""
        runs = load_all_archived_type2_runs(RUNS_ROOT)
        self.assertEqual(len(runs), len(ARCHIVED_RUN_DIRS))
        run_ids = [r["run_id"] for r in runs]
        for d in ARCHIVED_RUN_DIRS:
            self.assertIn(d, run_ids)

    def test_archive_type2_mwdc8oda_is_invalid(self):
        """Run test_type2-mwdc8oda must be INVALID due to unsupported parameters."""
        p = RUNS_ROOT / "test_type2-mwdc8oda"
        if not p.is_dir():
            self.skipTest(f"{p} not found")
        res = parse_archive_run(p)
        self.assertEqual(res["status"], "INVALID")
        self.assertTrue(any("unsupported parameters" in r for r in res["reasons"]))

    def test_archive_10k_timed_out_is_invalid(self):
        """Run test_t2_rzero_10k_chf_1n-pbjp2asq must be INVALID with timed_out=True."""
        p = RUNS_ROOT / "test_t2_rzero_10k_chf_1n-pbjp2asq"
        if not p.is_dir():
            self.skipTest(f"{p} not found")
        res = parse_archive_run(p)
        self.assertEqual(res["status"], "INVALID")
        self.assertTrue(res["timed_out"])
        self.assertTrue(any("timed out" in r.lower() for r in res["reasons"]))

    def test_archive_oscillating_runs_are_fail_with_metrics(self):
        """Runs 22k, 47k, and 100k must be FAIL with large peak-to-peak oscillation."""
        osc_runs = [
            ("test_t2_rzero_22k_chf_470p-dv393h86", 800.0),
            ("test_t2_rzero_47k_chf_220p-kpkrjape", 1000.0),
            ("test_t2_rzero_100k_chf_100p-dtm1smy_", 1000.0),
        ]
        for run_id, min_ptp_mv in osc_runs:
            p = RUNS_ROOT / run_id
            if not p.is_dir():
                continue
            res = parse_archive_run(p)
            self.assertEqual(res["status"], "FAIL", f"Expected {run_id} to be FAIL")
            self.assertIsNotNone(res["trace_metrics"])
            tm = res["trace_metrics"]
            self.assertTrue(tm["is_oscillating"])
            self.assertGreater(tm["v_ptp_mv"], min_ptp_mv)
            self.assertGreater(tm["f_osc_hz"], 1000.0)
            self.assertLess(tm["f_osc_hz"], 3000.0)

    def test_missing_directory_returns_invalid_per_sim07(self):
        """A nonexistent archive path must return INVALID, never throw unhandled error."""
        res = parse_archive_run(RUNS_ROOT / "definitely_nonexistent_run_directory_xyz")
        self.assertEqual(res["status"], "INVALID")
        self.assertTrue(len(res["reasons"]) > 0)


class TestType2SIM07Enforcement(unittest.TestCase):
    """Enforce SIM-07 requirements: tools must detect and reject unstable candidates."""

    def test_all_archived_undegenerated_runs_are_not_pass(self):
        """SIM-07 requirement: Undegenerated Type-2 candidates must never pass.

        Every single archived run of channel_type2 without R_SOURCE failed or was invalid.
        """
        runs = load_all_archived_type2_runs(RUNS_ROOT)
        for r in runs:
            self.assertIn(
                r["status"],
                ["FAIL", "INVALID"],
                f"Candidate run {r['run_id']} unexpectedly had status {r['status']}; must be FAIL/INVALID",
            )

    def test_markdown_report_generation(self):
        """Verify summary markdown report formats all verdicts with equal prominence per SIM-07."""
        runs = load_all_archived_type2_runs(RUNS_ROOT)
        md = format_summary_markdown(runs)
        self.assertIn("# Type-2 Servo Compensation Review", md)
        self.assertIn("ABANDON", md)
        self.assertIn("INVALID", md)
        self.assertIn("FAIL", md)
        self.assertIn("2.28", md)  # Sense amplifier pole mentioned


@unittest.skipUnless(shutil.which("ngspice") or Path(DEFAULT_NGSPICE).is_file(), "ngspice not installed")
class TestType2SpiceSimulations(unittest.TestCase):
    """SPICE end-to-end verification of Type-2 oscillation and comparison against R_SOURCE."""

    def test_transient_oscillation_detected_on_undegenerated_candidate(self):
        """Demonstrate that channel_type2.cir without R_SOURCE fails transient stability."""
        cand_path = SIM_ROOT / "circuits/candidates/channel_type2.cir"
        res = run_type2_transient_check(
            channel_circuit=cand_path,
            parameters={"RZERO": 47000.0, "CHF": 220e-12, "CINT": 47e-9},
            sim_time_s=0.005,
            ngspice_bin=DEFAULT_NGSPICE,
        )
        # Must detect oscillation and fail
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(res["is_oscillating"])
        self.assertGreater(res["late_ptp_mv"], 50.0)

    def test_transient_stability_passes_on_channel_rsource(self):
        """Demonstrate that channel_rsource.cir with pure integral + R_SOURCE passes transient stability."""
        rsource_path = SIM_ROOT / "circuits/candidates/channel_rsource.cir"
        res = run_type2_transient_check(
            channel_circuit=rsource_path,
            parameters={"R_SOURCE": 30.0, "C_PLUS": 47e-9, "CINT": 47e-9},
            sim_time_s=0.005,
            ngspice_bin=DEFAULT_NGSPICE,
        )
        self.assertFalse(res["is_oscillating"])
        self.assertLess(res["late_ptp_mv"], 1.0)


if __name__ == "__main__":
    unittest.main()
